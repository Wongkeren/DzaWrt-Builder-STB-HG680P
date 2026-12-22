#!/usr/bin/env python3
"""Simulasi 403 rate limit, retry, fallback web, token, gagal jelas."""
import hashlib, importlib.util, io, json, os, pathlib, sys, tempfile
import urllib.error

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    'inject_packages', ROOT / 'scripts/inject-packages.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
mod.SLEEP = lambda s: None
fails = []
def check(name, ok):
    print(('PASS ' if ok else 'FAIL ') + name)
    if not ok:
        fails.append(name)

# 1. fetch retry sesudah 403 rate limit lalu sukses
calls = []
class Resp(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): self.close()
def flaky(req, timeout=0):
    calls.append(req)
    if len(calls) < 3:
        raise urllib.error.HTTPError(req.full_url, 403, 'rate limit',
                                     {'Retry-After': '0'}, None)
    return Resp(b'ok')
orig = mod.urllib.request.urlopen
mod.urllib.request.urlopen = flaky
try:
    check('fetch retry 403 lalu sukses',
          mod.fetch('https://github.com/x') == b'ok' and len(calls) == 3)
    # 2. token hanya ke API
    mod.TOKEN = 'uji-token'
    calls.clear()
    mod.fetch(mod.API + '/repos/a/b/releases')
    hdr = {k.lower(): v for k, v in calls[-1].header_items()}
    check('token Bearer ke API', hdr.get('authorization') == 'Bearer uji-token')
    calls.clear()
    mod.fetch('https://github.com/a/b/releases')
    hdr = {k.lower(): v for k, v in calls[-1].header_items()}
    check('token tidak bocor ke web', 'authorization' not in hdr)
    mod.TOKEN = ''
    # 3. 403 terus = gagal sesudah retry habis
    def always403(req, timeout=0):
        raise urllib.error.HTTPError(req.full_url, 403, 'rate limit',
                                     {'Retry-After': '0'}, None)
    mod.urllib.request.urlopen = always403
    try:
        mod.fetch('https://github.com/x')
        check('403 terus gagal jelas', False)
    except urllib.error.HTTPError as e:
        check('403 terus gagal jelas', e.code == 403)
finally:
    mod.urllib.request.urlopen = orig

# 4. fallback web: parse tag unik + expanded_assets, urutan terbaru dulu
PKG = b'package-uji'
SUM = hashlib.sha256(PKG).hexdigest()
def fake_fetch(url):
    if url.endswith('/releases'):
        return (b'package-25.12.6-20261222-090142-run2-1 '
                b'package-25.12.6-20261220-010101-run1-1 '
                b'latest-package-25.12.6 '
                b'package-24.10.8-20261222-085456-run2-1')
    if 'expanded_assets/package-25.12.6-20261222' in url:
        return (b'href="/Wongkeren/R/releases/download/'
                b'package-25.12.6-20261222-090142-run2-1/dzawrt-1.2.9-r4.apk" '
                b'href="/Wongkeren/R/releases/download/'
                b'package-25.12.6-20261222-090142-run2-1/SHA256SUMS.txt"')
    if 'expanded_assets/' in url:
        return b'href="/Wongkeren/R/releases/download/x/dzawrt-1.0-r1.apk"'
    if url.endswith('SHA256SUMS.txt'):
        return f'{SUM}  dzawrt-1.2.9-r4.apk\n'.encode()
    if url.endswith('.apk'):
        return PKG
    raise AssertionError(url)
real_fetch = mod.fetch
mod.fetch = fake_fetch
try:
    rels = mod.list_releases('25.12.6')
    cands = mod.release_candidates(rels, '25.12.6')
    check('web fallback tag unik terbaru dulu, latest terakhir',
          cands[0]['tag_name'].endswith('run2-1')
          and cands[-1]['tag_name'] == 'latest-package-25.12.6')
    rel, asset = mod.newest_asset(rels, '25.12.6', 'dzawrt', 'apk')
    check('asset 25 .apk dari release terbaru',
          asset['name'] == 'dzawrt-1.2.9-r4.apk'
          and asset['browser_download_url'].startswith('https://github.com/'))
    check('SHA256SUMS langsung tanpa API',
          mod.release_sums(rel)['dzawrt-1.2.9-r4.apk'] == SUM)
finally:
    mod.fetch = real_fetch

# 5. rencana package 24 .ipk / 25 .apk tidak tertukar
rel24 = {'tag_name': 'package-24.10.8-x', 'assets': [
    {'name': 'dzawrt-1.2.9-r4.ipk', 'browser_download_url': 'u1'},
    {'name': 'dzawrt-1.2.9-r4.apk', 'browser_download_url': 'u2'}]}
r, a = mod.newest_asset([rel24], '24.10.8', 'dzawrt', 'ipk')
check('rencana 24 .ipk', a['name'].endswith('.ipk'))
r, a = mod.newest_asset([rel24], '25.12.6', 'dzawrt', 'apk')
check('rencana 25 .apk', a is None or a['name'].endswith('.apk'))

# 6. package terpilih gagal unduh = main gagal (bukan sukses diam-diam)
mod.fetch = lambda url: (_ for _ in ()).throw(
    urllib.error.HTTPError(url, 403, 'rate limit exceeded', {}, None))
os.environ.pop('DZAWRT_PACKAGES', None)
try:
    with tempfile.TemporaryDirectory() as td:
        if hasattr(mod, 'CHOICES'):  # NanoPi
            rc = mod.main(['x', '25.12.6', td, 'panel_dzawrt'])
        else:  # STB: rootfs tar.gz minimal
            import tarfile
            rootfs = pathlib.Path(td) / 'rootfs.tar.gz'
            with tarfile.open(rootfs, 'w:gz') as t:
                info = tarfile.TarInfo('etc/banner')
                info.size = 1
                t.addfile(info, io.BytesIO(b'x'))
            rc = mod.main(['x', '25.12.6', str(rootfs),
                           '--pilih', 'panel_dzawrt'])
    check('gagal unduh package terpilih = build gagal', rc == 1)
finally:
    mod.fetch = real_fetch

print('ALL PASS' if not fails else f'GAGAL: {fails}')
sys.exit(1 if fails else 0)
