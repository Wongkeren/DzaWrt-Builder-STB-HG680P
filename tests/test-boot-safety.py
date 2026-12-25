#!/usr/bin/env python3
"""Boot-safety: flock berbatas, exit jujur installer, guard AdGuard DNS.

Simulasi sandbox: path absolut script tertanam dialihkan ke rootfs
tiruan, apk/opkg/uci/dnsmasq/LuCI diganti stub, listener AdGuard
diganti server UDP DNS tiruan. Bukan bukti hardware.
"""
import fcntl, http.server, importlib.util, io, json, os, pathlib
import shutil, signal, socket, subprocess, tarfile
import tempfile, threading, time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


apps = load('inject_apps', 'scripts/inject-apps.py')
pkgs = load('inject_packages', 'scripts/inject-packages.py')

INITS = (pkgs.INIT, apps.INIT_APPS, apps.INIT_WWAND)
SCRIPTS = (pkgs.INSTALL_SCRIPT, apps.APPS_SCRIPT, apps.WWAND_SCRIPT,
           apps.ADGUARD_DNS_SCRIPT, apps.INIT_ADGUARD_DNS) + INITS


def localize(script, root):
    """Alihkan path absolut script tertanam ke rootfs tiruan."""
    root = str(root)
    for old in ('/tmp/dzawrt-firstboot.lock', '/usr/libexec/',
                '/etc/openclash', '/etc/init.d/wwand',
                '/etc/dzawrt-firstboot', '/root/'):
        script = script.replace(old, root + old)
    return script


def write_exec(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)
    return path


def run_init(init_text, root, env_extra=None):
    """Jalankan start() init S99; kembalikan (durasi, returncode)."""
    init = write_exec(root / 'init-under-test.sh',
                      localize(init_text, root))
    env = dict(os.environ, DZAWRT_INSTALL_DELAY='0')
    env.update(env_extra or {})
    t0 = time.time()
    proc = subprocess.run(
        ['sh', '-c', '. "$1"; start', '_', str(init)],
        env=env, capture_output=True, text=True, timeout=20)
    return time.time() - t0, proc.returncode


def wait_for(pred, timeout=10.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return True
        time.sleep(0.1)
    return pred()



class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def test_static():
    for script in SCRIPTS:
        check = subprocess.run(['sh', '-n'], input=script.encode(),
                               capture_output=True)
        assert check.returncode == 0, check.stderr
    for init in INITS:
        assert 'flock -w' in init, init
        assert '9>&-' in init, init
        assert 'flock 9 ' not in init.replace('flock -w', ''), init
        assert 'timeout "${DZAWRT_INSTALL_TIMEOUT:-900}"' in init
        assert 'return 0' in init  # start() tidak menahan boot
    # Installer apps/wwand tidak lagi selalu exit 0.
    for script in (apps.APPS_SCRIPT, apps.WWAND_SCRIPT):
        assert 'exit $rc' in script
        assert '\nexit 0' not in script
    # 5353 hanya muncul di jalur pelepasan guard, bukan pemasangan
    # membabi buta sejak boot pertama.
    assert '--force-non-repository' in apps.APPS_SCRIPT
    assert '--force-non-repository' in apps.WWAND_SCRIPT
    assert 'apk info -e' in apps.WWAND_SCRIPT
    assert 'port: 5353' in apps.ADGUARD_SEED
    assert '127.0.0.1#5353' in apps.ADGUARD_DNS_SCRIPT
    assert 'wizard_done' in apps.ADGUARD_DNS_SCRIPT
    print('PASS statis-flock-exit-jujur')


def stub_bin(root, apk_rc='0'):
    bindir = root / 'bin'
    bindir.mkdir(parents=True, exist_ok=True)
    for name in ('apk', 'opkg'):
        write_exec(bindir / name,
                   '#!/bin/sh\necho "%s $*"\nexit "${STUB_RC:-0}"\n'
                   % name)
    return dict(os.environ,
                PATH=f'{bindir}:/usr/bin:/bin', STUB_RC=apk_rc)


def test_installer_exit():
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        apps_dir = root / 'root/dzawrt-apps'
        apps_dir.mkdir(parents=True)
        script = write_exec(root / 'apps.sh',
                            localize(apps.APPS_SCRIPT, root))
        # Tidak ada file tertanam: gagal jujur.
        proc = subprocess.run(['sh', str(script)], env=stub_bin(root),
                              capture_output=True, text=True)
        assert proc.returncode == 1, proc
        (apps_dir / 'x.apk').write_bytes(b'apk')
        # apk gagal: exit 1 dan tercatat di log.
        proc = subprocess.run(['sh', str(script)],
                              env=stub_bin(root, '1'),
                              capture_output=True, text=True)
        assert proc.returncode == 1, proc
        log = (apps_dir / 'install.log').read_text()
        assert 'pasang .apk rc=1' in log and 'Selesai rc=1' in log, log
        # apk sukses: exit 0.
        proc = subprocess.run(['sh', str(script)], env=stub_bin(root),
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc

        wwand_dir = root / 'root/wwand-packages'
        wwand_dir.mkdir(parents=True)
        (wwand_dir / 'wwand.apk').write_bytes(b'apk')
        wscript = write_exec(root / 'wwand.sh',
                             localize(apps.WWAND_SCRIPT, root))
        # apk gagal: exit 1, enable/start tidak dijalankan.
        proc = subprocess.run(['sh', str(wscript)],
                              env=stub_bin(root, '1'),
                              capture_output=True, text=True)
        assert proc.returncode == 1, proc
        log = (root / 'root/wwand-install.log').read_text()
        assert 'pasang wwand rc=1' in log, log
        # Pasang sukses tetapi wwand start gagal: tetap exit 1.
        write_exec(root / 'etc/init.d/wwand',
                   '#!/bin/sh\n[ "$1" = start ] && exit 1\nexit 0\n')
        proc = subprocess.run(['sh', str(wscript)], env=stub_bin(root),
                              capture_output=True, text=True)
        assert proc.returncode == 1, proc
        log = (root / 'root/wwand-install.log').read_text()
        assert 'wwand start rc=1' in log, log
        # Semua sukses: exit 0.
        write_exec(root / 'etc/init.d/wwand', '#!/bin/sh\nexit 0\n')
        proc = subprocess.run(['sh', str(wscript)], env=stub_bin(root),
                              capture_output=True, text=True)
        assert proc.returncode == 0, proc
    print('PASS installer-gagal-exit-jujur')


def test_flock_bounded_and_retry():
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        marker = root / 'etc/dzawrt-firstboot/apps.installed'
        log = root / 'root/dzawrt-apps/install.log'
        ran = root / 'installer-ran'
        write_exec(root / 'usr/libexec/dzawrt-firstboot-apps',
                   f'#!/bin/sh\ntouch {ran}\nexit 3\n')
        lockpath = root / 'tmp/dzawrt-firstboot.lock'
        lockpath.parent.mkdir(parents=True)
        # Kunci ditahan pihak lain: start() kembali segera, subshell
        # menyerah berbatas waktu, penanda tidak ditulis.
        with open(lockpath, 'w') as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            dur, rc = run_init(apps.INIT_APPS, root,
                               {'DZAWRT_FLOCK_WAIT': '2'})
            assert rc == 0 and dur < 1.5, (dur, rc)
            assert wait_for(lambda: log.exists()
                            and 'GAGAL ambil flock' in log.read_text(),
                            timeout=6)
            assert not marker.exists() and not ran.exists()
        # Installer gagal: penanda tidak ditulis, log jujur.
        dur, rc = run_init(apps.INIT_APPS, root,
                           {'DZAWRT_FLOCK_WAIT': '5'})
        assert rc == 0 and dur < 1.5
        assert wait_for(lambda: 'GAGAL pasang aplikasi rc=3'
                        in log.read_text())
        assert not marker.exists()
        # Boot berikutnya dicoba lagi; kali ini sukses -> penanda.
        write_exec(root / 'usr/libexec/dzawrt-firstboot-apps',
                   '#!/bin/sh\nexit 0\n')
        (root / 'root/dzawrt-apps').mkdir(parents=True, exist_ok=True)
        (root / 'root/dzawrt.sh').write_text('sisa')
        run_init(apps.INIT_APPS, root, {'DZAWRT_FLOCK_WAIT': '5'})
        assert wait_for(lambda: marker.exists())
        # Sisa installer di /root dibersihkan sesudah sukses,
        # kecuali dzawrt.sh: penyelamat lewat SSH bila LuCI error.
        assert not (root / 'root/dzawrt-apps').exists()
        assert (root / 'root/dzawrt.sh').exists()
    print('PASS flock-berbatas-gagal-coba-lagi')


def test_fd_not_inherited():
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        (root / 'tmp').mkdir()
        pidfile = root / 'child.pid'
        # Installer meninggalkan daemon anak yang hidup lama; anak
        # itu tidak boleh mewarisi fd kunci flock (9>&-).
        write_exec(root / 'usr/libexec/dzawrt-firstboot-apps',
                   f'#!/bin/sh\nsleep 15 &\necho $! > {pidfile}\n'
                   'exit 0\n')
        write_exec(root / 'usr/libexec/dzawrt-firstboot-wwand',
                   '#!/bin/sh\nexit 0\n')
        try:
            run_init(apps.INIT_APPS, root, {'DZAWRT_FLOCK_WAIT': '5'})
            assert wait_for(
                lambda: (root / 'etc/dzawrt-firstboot/apps.installed').exists())
            assert wait_for(lambda: pidfile.exists())
            # Installer berikutnya langsung dapat kunci walau anak
            # installer pertama masih hidup.
            t0 = time.time()
            run_init(apps.INIT_WWAND, root, {'DZAWRT_FLOCK_WAIT': '3'})
            assert wait_for(
                lambda: (root / 'etc/dzawrt-firstboot/wwand.installed')
                .exists(), timeout=5)
            assert time.time() - t0 < 5
        finally:
            if pidfile.exists():
                try:
                    os.kill(int(pidfile.read_text()), 9)
                except (ProcessLookupError, ValueError):
                    pass
    print('PASS fd-flock-tidak-diwariskan')


def test_hanging_installer_luci_answers():
    handler = QuietHandler
    server = http.server.HTTPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{server.server_address[1]}/'
    try:
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td)
            (root / 'tmp').mkdir()
            write_exec(root / 'usr/libexec/dzawrt-firstboot-packages',
                       '#!/bin/sh\nsleep 30\n')
            marker = root / 'etc/dzawrt-firstboot/packages.installed'
            log = root / 'root/dzawrt-packages/install.log'
            # 5 siklus reboot simulasi: installer selalu menggantung,
            # start() selalu kembali segera, LuCI tiruan selalu
            # menjawab, penanda tidak pernah ditulis.
            for cycle in range(5):
                lock = root / 'tmp/dzawrt-firstboot.lock'
                if lock.exists():
                    lock.unlink()  # /tmp bersih tiap reboot
                dur, rc = run_init(
                    pkgs.INIT, root,
                    {'DZAWRT_FLOCK_WAIT': '5',
                     'DZAWRT_INSTALL_TIMEOUT': '1', 'DZAWRT_INSTALL_DELAY': '0'})
                assert rc == 0 and dur < 1.5, (cycle, dur, rc)
                with urllib.request.urlopen(url, timeout=3) as resp:
                    assert resp.status == 200, cycle
                assert wait_for(
                    lambda: log.exists()
                    and log.read_text().count('GAGAL pasang package')
                    >= cycle + 1, timeout=6), cycle
                assert not marker.exists(), cycle
                with urllib.request.urlopen(url, timeout=3) as resp:
                    assert resp.status == 200, cycle
    finally:
        server.shutdown()
    print('PASS 5-siklus-reboot-installer-menggantung-luci-menjawab')


UCI_STUB = '''#!/usr/bin/env python3
import json, os, sys
path = os.environ['UCI_STATE']
state = json.load(open(path)) if os.path.exists(path) else {}
args = [a for a in sys.argv[1:] if a != '-q']
cmd = args[0]
if cmd == 'get':
    val = state.get(args[1], '')
    if isinstance(val, list):
        print(' '.join(val))
    elif val != '':
        print(val)
    else:
        sys.exit(1)
elif cmd == 'set':
    key, val = args[1].split('=', 1)
    state[key] = val
elif cmd == 'add_list':
    key, val = args[1].split('=', 1)
    lst = state.setdefault(key, [])
    if val not in lst:
        lst.append(val)
elif cmd == 'del_list':
    key, val = args[1].split('=', 1)
    lst = state.get(key, [])
    if val in lst:
        lst.remove(val)
    state[key] = lst
elif cmd == 'commit':
    pass
else:
    sys.exit(2)
json.dump(state, open(path, 'w'))
'''

YAML_DONE = """users:
  - name: admin
    password: $2a$10$contohhashwizard
dns:
  bind_hosts:
    - 127.0.0.1
  port: {port}
"""

YAML_WIZARD_PENDING = """users: []
dns:
  bind_hosts:
    - 127.0.0.1
  port: {port}
"""


class FakeAdGuard:
    """Listener UDP yang menjawab query DNS (echo >=12 byte).

    socat dipakai bila ada (sandbox ini memblokir UDP dari Python);
    di mesin normal tanpa socat dipakai socket Python.
    """

    def __init__(self, port):
        self.port = port
        self.proc = None
        self.sock = None
        self.alive = False

    def start(self):
        if shutil.which('socat'):
            self.proc = subprocess.Popen(
                ['socat', f'UDP4-LISTEN:{self.port},reuseaddr,fork',
                 'EXEC:cat'],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True)
            time.sleep(0.5)
            assert self.proc.poll() is None, 'socat gagal jalan'
        else:
            self.sock = socket.socket(socket.AF_INET,
                                      socket.SOCK_DGRAM)
            self.sock.bind(('127.0.0.1', self.port))
            self.sock.settimeout(0.2)
            self.alive = True
            threading.Thread(target=self._serve, daemon=True).start()
        return self

    def _serve(self):
        while self.alive:
            try:
                data, addr = self.sock.recvfrom(512)
            except (socket.timeout, OSError):
                continue
            resp = data[:2] + bytes([0x81, 0x80]) + bytes(8)
            try:
                self.sock.sendto(resp, addr)
            except OSError:
                return

    def stop(self):
        if self.proc is not None:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            self.proc.wait(timeout=5)
            self.proc = None
        if self.sock is not None:
            self.alive = False
            self.sock.close()
            self.sock = None


def test_adguard_guard():
    port = 15353
    entry = f'127.0.0.1#{port}'
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        guard = write_exec(root / 'guard.sh', apps.ADGUARD_DNS_SCRIPT)
        uci = write_exec(root / 'uci-stub', UCI_STUB)
        reloads = root / 'dnsmasq-reloads'
        dnsmasq = write_exec(
            root / 'dnsmasq-stub',
            f'#!/bin/sh\necho reload >> {reloads}\nexit 0\n')
        state_path = root / 'uci-state.json'
        cfg = root / 'adguardhome.yaml'
        (root / 'sysupgrade.conf').write_text('')
        env = dict(os.environ, UCI_STATE=str(state_path),
                   DZAWRT_UCI=str(uci), DZAWRT_DNSMASQ_INIT=str(dnsmasq),
                   DZAWRT_AGH_TMP=str(root / 'tmp'),
                   DZAWRT_AGH_CONFIG=str(cfg),
                   DZAWRT_AGH_PROBE_TIMEOUT='1',
                   DZAWRT_SYSUPGRADE_CONF=str(root / 'sysupgrade.conf'))
        (root / 'tmp').mkdir()

        def set_state(server, noresolv=None):
            state = {'dhcp.@dnsmasq[0].server': list(server)}
            if noresolv is not None:
                state['dhcp.@dnsmasq[0].noresolv'] = noresolv
            state_path.write_text(json.dumps(state))

        def get_state():
            return json.loads(state_path.read_text())

        def once():
            proc = subprocess.run(['sh', str(guard), '--once'], env=env,
                                  capture_output=True, text=True,
                                  timeout=15)
            assert proc.returncode == 0, proc.stderr
            return proc.stdout

        def reboot():
            for name in ('dzawrt-adguard-dns.healthy',
                         'dzawrt-adguard-dns.fails'):
                p = root / 'tmp' / name
                if p.exists():
                    p.unlink()

        # 1. Boot pertama, wizard belum selesai, forwarding basi
        #    127.0.0.1#5353 sudah ada: dilepas, noresolv dibuka.
        set_state(['127.0.0.1#5353'], '1')
        once()
        state = get_state()
        assert state['dhcp.@dnsmasq[0].server'] == [], state
        assert state['dhcp.@dnsmasq[0].noresolv'] == '0', state
        assert reloads.exists()

        # 2. Config ada tetapi wizard belum selesai (tanpa user):
        #    DNS tidak diarahkan.
        cfg.write_text(YAML_WIZARD_PENDING.format(port=port))
        set_state([])
        once()
        assert get_state()['dhcp.@dnsmasq[0].server'] == []

        # 3. Wizard selesai tetapi listener tidak menjawab:
        #    DNS tetap tidak diarahkan.
        cfg.write_text(YAML_DONE.format(port=port))
        once()
        assert get_state()['dhcp.@dnsmasq[0].server'] == []

        # 4. Wizard selesai dan listener menjawab: diarahkan +
        #    noresolv=1; cek ulang idempotent tanpa reload lagi.
        fake = FakeAdGuard(port).start()
        try:
            once()
            state = get_state()
            assert state['dhcp.@dnsmasq[0].server'] == [entry], state
            assert state['dhcp.@dnsmasq[0].noresolv'] == '1', state
            count = len(reloads.read_text().splitlines())
            once()
            assert len(reloads.read_text().splitlines()) == count

            # 5. Server lain pilihan pengguna tidak disentuh dan
            #    noresolv tidak dikunci paksa.
            set_state(['8.8.8.8'], '0')
            once()
            state = get_state()
            assert state['dhcp.@dnsmasq[0].server'] == \
                ['8.8.8.8', entry], state
            assert state['dhcp.@dnsmasq[0].noresolv'] == '0', state
        finally:
            fake.stop()

        # 6. AdGuard mati: dua cek pertama masih ditahan
        #    (hysteresis restart), cek ketiga dilepas bersih,
        #    server pengguna tetap ada.
        set_state([entry], '1')
        (root / 'tmp/dzawrt-adguard-dns.healthy').write_text('')
        (root / 'tmp/dzawrt-adguard-dns.fails').write_text('0')
        once()
        once()
        assert get_state()['dhcp.@dnsmasq[0].server'] == [entry]
        once()
        state = get_state()
        assert state['dhcp.@dnsmasq[0].server'] == [], state
        assert state['dhcp.@dnsmasq[0].noresolv'] == '0', state

        # 7. AdGuard dihapus (config hilang) sesudah reboot:
        #    forwarding basi dilepas segera, server lain utuh.
        cfg.unlink()
        reboot()
        set_state(['8.8.8.8', '127.0.0.1#5353'], '1')
        once()
        state = get_state()
        assert state['dhcp.@dnsmasq[0].server'] == ['8.8.8.8'], state

        # 8. Port DNS 53 di config: forwarding tidak dipasang
        #    (AdGuard melayani DNS sendiri, bukan lewat dnsmasq).
        cfg.write_text(YAML_DONE.format(port=53))
        reboot()
        set_state(['127.0.0.1#5353'], '1')
        once()
        assert get_state()['dhcp.@dnsmasq[0].server'] == []
    print('PASS adguard-guard-wizard-listener-lepas-bersih')


def test_plant_gate_adguard():
    with tempfile.TemporaryDirectory() as td:
        rootfs = pathlib.Path(td) / 'rootfs.tar.gz'
        with tarfile.open(rootfs, 'w:gz') as tar:
            data = b'config interface\n'
            info = tarfile.TarInfo('etc/config/network')
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        apps.plant(rootfs, {}, {}, adguard=True)
        apps.gate(rootfs, {}, {}, adguard=True)
        with tarfile.open(rootfs, 'r:gz') as tar:
            names = {m.name.lstrip('./') for m in tar.getmembers()}
        assert 'etc/adguardhome/adguardhome.yaml' in names
        assert 'usr/libexec/dzawrt-adguard-dns' in names
        assert 'etc/rc.d/S99dzawrt-adguard-dns' in names
        # Pilihan AdGuard mati: guard hilang bersih.
        apps.plant(rootfs, {}, {}, adguard=False)
        apps.gate(rootfs, {}, {}, adguard=False)
        with tarfile.open(rootfs, 'r:gz') as tar:
            names = {m.name.lstrip('./') for m in tar.getmembers()}
        assert 'usr/libexec/dzawrt-adguard-dns' not in names
        assert 'etc/init.d/dzawrt-adguard-dns' not in names
        assert 'etc/rc.d/S99dzawrt-adguard-dns' not in names
    print('PASS tanam-guard-adguard-bersih')


def test_10_reboots():
    """10 siklus reboot simulasi, satu perangkat persisten.

    Disk (penanda, log, UCI, config AdGuard) bertahan antar-reboot;
    /tmp (lock flock, state guard) bersih tiap reboot. LuCI tiruan
    harus menjawab di tiap siklus dan keadaan akhir tiap siklus
    harus persis seperti yang diharapkan.
    """
    port = 15354
    entry = f'127.0.0.1#{port}'
    handler = QuietHandler
    server = http.server.HTTPServer(('127.0.0.1', 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{server.server_address[1]}/'

    def luci_ok():
        with urllib.request.urlopen(url, timeout=3) as resp:
            assert resp.status == 200

    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        (root / 'tmp').mkdir()
        guard = write_exec(root / 'guard.sh', apps.ADGUARD_DNS_SCRIPT)
        uci = write_exec(root / 'uci-stub', UCI_STUB)
        reloads = root / 'dnsmasq-reloads'
        dnsmasq = write_exec(
            root / 'dnsmasq-stub',
            f'#!/bin/sh\necho reload >> {reloads}\nexit 0\n')
        state_path = root / 'uci-state.json'
        cfg = root / 'adguardhome.yaml'
        (root / 'sysupgrade.conf').write_text('')
        env = dict(os.environ, UCI_STATE=str(state_path),
                   DZAWRT_UCI=str(uci),
                   DZAWRT_DNSMASQ_INIT=str(dnsmasq),
                   DZAWRT_AGH_TMP=str(root / 'tmp'),
                   DZAWRT_AGH_CONFIG=str(cfg),
                   DZAWRT_AGH_PROBE_TIMEOUT='1',
                   DZAWRT_SYSUPGRADE_CONF=str(root / 'sysupgrade.conf'))
        state_path.write_text(json.dumps(
            {'dhcp.@dnsmasq[0].server': [],
             'dhcp.@dnsmasq[0].noresolv': '0'}))
        runs = root / 'installer-runs'

        def set_installer(name, body):
            write_exec(root / f'usr/libexec/dzawrt-firstboot-{name}',
                       f'#!/bin/sh\necho {name} >> {runs}\n{body}\n')

        def marker(name):
            return root / f'etc/dzawrt-firstboot/{name}.installed'

        def run_count(name):
            if not runs.exists():
                return 0
            return runs.read_text().split().count(name)

        def uci_state():
            return json.loads(state_path.read_text())

        def set_uci(server, noresolv):
            state_path.write_text(json.dumps(
                {'dhcp.@dnsmasq[0].server': list(server),
                 'dhcp.@dnsmasq[0].noresolv': noresolv}))

        def guard_once():
            proc = subprocess.run(['sh', str(guard), '--once'],
                                  env=env, capture_output=True,
                                  text=True, timeout=15)
            assert proc.returncode == 0, proc.stderr

        def reboot_tmp():
            for p in (root / 'tmp').iterdir():
                p.unlink()

        inits = {'packages': pkgs.INIT, 'apps': apps.INIT_APPS,
                 'wwand': apps.INIT_WWAND}
        fake = None
        try:
            # 1. Semua off: tidak ada installer/guard jalan.
            reboot_tmp(); luci_ok()
            assert uci_state()['dhcp.@dnsmasq[0].server'] == []
            assert not any(marker(n).exists() for n in inits)
            print('REBOOT 1/10 semua-off: LuCI 200, DNS upstream WAN, '
                  'tidak ada penanda')

            # 2. Satu on: hanya installer apps, sukses.
            reboot_tmp()
            set_installer('apps', 'exit 0')
            dur, rc = run_init(inits['apps'], root,
                               {'DZAWRT_FLOCK_WAIT': '5'})
            assert rc == 0 and dur < 1.5
            assert wait_for(lambda: marker('apps').exists())
            luci_ok()
            assert not marker('packages').exists()
            assert not marker('wwand').exists()
            print('REBOOT 2/10 satu-on apps-sukses: LuCI 200, '
                  'penanda apps ada, packages/wwand tidak')

            # 3. Installer packages gagal; apps sudah terpasang
            #    tidak dijalankan ulang.
            reboot_tmp()
            set_installer('packages', 'exit 1')
            run_init(inits['packages'], root, {'DZAWRT_FLOCK_WAIT': '5'})
            run_init(inits['apps'], root, {'DZAWRT_FLOCK_WAIT': '5'})
            log = root / 'root/dzawrt-packages/install.log'
            assert wait_for(lambda: log.exists() and
                            'GAGAL pasang package rc=1'
                            in log.read_text())
            luci_ok()
            assert not marker('packages').exists()
            assert run_count('apps') == 1
            print('REBOOT 3/10 installer-gagal: LuCI 200, penanda '
                  'packages tidak ditulis, apps tidak diulang')

            # 4. Installer wwand menggantung: timeout keras memutus,
            #    LuCI tetap menjawab selama menggantung.
            reboot_tmp()
            set_installer('wwand', 'sleep 30')
            dur, rc = run_init(inits['wwand'], root,
                               {'DZAWRT_FLOCK_WAIT': '5',
                                'DZAWRT_INSTALL_TIMEOUT': '1', 'DZAWRT_INSTALL_DELAY': '0'})
            assert rc == 0 and dur < 1.5
            luci_ok()
            log = root / 'root/wwand-install.log'
            assert wait_for(lambda: log.exists() and
                            'GAGAL pasang wwand rc=124'
                            in log.read_text(), timeout=6)
            luci_ok()
            assert not marker('wwand').exists()
            print('REBOOT 4/10 installer-menggantung: LuCI 200 selama '
                  'menggantung, timeout rc=124, penanda tidak ada')

            # 5. flock terkunci pihak lain: menyerah berbatas waktu.
            reboot_tmp()
            set_installer('packages', 'exit 0')
            lockpath = root / 'tmp/dzawrt-firstboot.lock'
            with open(lockpath, 'w') as fh:
                fcntl.flock(fh, fcntl.LOCK_EX)
                dur, rc = run_init(inits['packages'], root,
                                   {'DZAWRT_FLOCK_WAIT': '2'})
                assert rc == 0 and dur < 1.5
                luci_ok()
                log = root / 'root/dzawrt-packages/install.log'
                assert wait_for(lambda: 'GAGAL ambil flock'
                                in log.read_text(), timeout=6)
            luci_ok()
            assert not marker('packages').exists()
            assert run_count('packages') == 1  # belum sempat jalan
            print('REBOOT 5/10 flock-terkunci: LuCI 200, menyerah '
                  'berbatas, installer tidak jalan, penanda tidak ada')

            # 6. AdGuard belum wizard + forwarding basi; packages
            #    dicoba lagi dan sukses.
            reboot_tmp()
            cfg.write_text(YAML_WIZARD_PENDING.format(port=port))
            set_uci(['127.0.0.1#5353'], '1')
            run_init(inits['packages'], root, {'DZAWRT_FLOCK_WAIT': '5'})
            assert wait_for(lambda: marker('packages').exists())
            guard_once()
            luci_ok()
            state = uci_state()
            assert state['dhcp.@dnsmasq[0].server'] == [], state
            assert state['dhcp.@dnsmasq[0].noresolv'] == '0', state
            print('REBOOT 6/10 adguard-belum-wizard: LuCI 200, '
                  'forwarding basi dilepas, noresolv=0, packages '
                  'akhirnya terpasang')

            # 7. Aktifkan fitur lalu reboot: wizard selesai,
            #    listener AdGuard hidup, wwand dicoba lagi sukses.
            reboot_tmp()
            cfg.write_text(YAML_DONE.format(port=port))
            fake = FakeAdGuard(port).start()
            set_installer('wwand', 'exit 0')
            run_init(inits['wwand'], root, {'DZAWRT_FLOCK_WAIT': '5'})
            assert wait_for(lambda: marker('wwand').exists())
            guard_once()
            luci_ok()
            state = uci_state()
            assert state['dhcp.@dnsmasq[0].server'] == [entry], state
            assert state['dhcp.@dnsmasq[0].noresolv'] == '1', state
            assert all(marker(n).exists() for n in inits)
            print('REBOOT 7/10 fitur-diaktifkan adguard-aktif: '
                  'LuCI 200, dnsmasq ke AdGuard, semua penanda ada')

            # 8. Reboot lagi, AdGuard tetap aktif: forwarding
            #    bertahan tanpa duplikat, installer tidak diulang.
            reboot_tmp()
            before = {n: run_count(n) for n in inits}
            for name in inits:
                run_init(inits[name], root, {'DZAWRT_FLOCK_WAIT': '5'})
            guard_once()
            luci_ok()
            state = uci_state()
            assert state['dhcp.@dnsmasq[0].server'] == [entry], state
            assert {n: run_count(n) for n in inits} == before
            print('REBOOT 8/10 adguard-aktif-reboot-lagi: LuCI 200, '
                  'forwarding tetap satu, installer tidak diulang')

            # 9. AdGuard mati sebelum reboot: forwarding dilepas
            #    pada cek pertama boot ini.
            reboot_tmp()
            fake.stop(); fake = None
            guard_once()
            luci_ok()
            state = uci_state()
            assert state['dhcp.@dnsmasq[0].server'] == [], state
            assert state['dhcp.@dnsmasq[0].noresolv'] == '0', state
            print('REBOOT 9/10 adguard-mati: LuCI 200, forwarding '
                  'dilepas, DNS kembali upstream WAN')

            # 10. AdGuard dihapus, forwarding basi tertinggal di
            #     config: dilepas bersih, penanda tetap, LuCI hidup.
            reboot_tmp()
            cfg.unlink()
            set_uci(['127.0.0.1#5353'], '1')
            guard_once()
            luci_ok()
            state = uci_state()
            assert state['dhcp.@dnsmasq[0].server'] == [], state
            assert state['dhcp.@dnsmasq[0].noresolv'] == '0', state
            assert all(marker(n).exists() for n in inits)
            print('REBOOT 10/10 adguard-dihapus: LuCI 200, '
                  'forwarding basi dilepas bersih, semua penanda '
                  'tetap ada')
        finally:
            if fake is not None:
                fake.stop()
            server.shutdown()
    print('PASS 10-reboot-semua-keadaan')


def main():
    test_static()
    test_installer_exit()
    test_flock_bounded_and_retry()
    test_fd_not_inherited()
    test_hanging_installer_luci_answers()
    test_adguard_guard()
    test_plant_gate_adguard()
    test_10_reboots()
    print('ALL PASS')


if __name__ == '__main__':
    main()
