#!/usr/bin/env python3
"""Detect the latest OpenWrt patch release for a branch (24.10 / 25.12).

The workflow dropdown is static, so it names the latest exact patch known
when the workflow file was written (25.12.7 / 24.10.8). That value is a
minimum, not a pin: at Run time this resolver checks the official OpenWrt
release listing (the same releases shown on firmware-selector.openwrt.org)
and returns the newest patch in the branch, e.g. 25.12.8 once it exists.
Floors are enforced here too: branch 25.12 never resolves below 25.12.7
and branch 24.10 never below 24.10.8.

Detection failure is fatal and loud: every official source is retried,
and if none yields a verified-available version the build stops with a
clear error naming the sources tried. It never silently falls back to an
older pinned version. Fix path: check the official sources, or set
DZAWRT_VERSION_SOURCES to replacement listing URLs.
"""
import json, os, re, sys, time, urllib.request

DEFAULT_SOURCES = [
    'https://downloads.openwrt.org/releases/',
    'https://sysupgrade.openwrt.org/json/v1/overview.json',
]

def fetch(url):
    import subprocess
    try:
        out = subprocess.run(['curl', '-sf', '-m', '20', url],
                             capture_output=True, text=True, timeout=30)
        if out.returncode == 0 and out.stdout:
            return out.stdout
    except Exception:
        pass
    req = urllib.request.Request(url, headers={'User-Agent': 'DzaWrt-builder'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read().decode('utf-8', 'ignore')
    except Exception as e:
        partial = getattr(e, 'partial', None)
        if partial:
            return partial.decode('utf-8', 'ignore')
        raise

def head_ok(url):
    req = urllib.request.Request(url, method='HEAD',
                                 headers={'User-Agent': 'DzaWrt-builder'})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status == 200
    except Exception:
        import subprocess
        try:
            out = subprocess.run(['curl', '-sI', '-m', '20', url],
                                 capture_output=True, text=True, timeout=30)
            return ' 200 ' in out.stdout
        except Exception:
            return False

def parse_listing(branch, text):
    found = [int(m) for m in re.findall(
        r'href="' + re.escape(branch) + r'\.(\d+)/"', text)]
    if not found:  # ASU overview JSON
        try:
            data = json.loads(text)
            versions = list(data.get('latest', []))
            for b in data.get('branches', {}).values():
                versions += b.get('versions', [])
            found = [int(v.split('.')[2]) for v in versions
                     if re.fullmatch(re.escape(branch) + r'\.\d+', v)]
        except Exception:
            pass
    return f"{branch}.{max(found)}" if found else None

def available(version, kind, target):
    if os.environ.get('DZAWRT_SKIP_VERIFY'):
        return True
    if kind == 'asu':
        try:
            data = json.loads(fetch(DEFAULT_SOURCES[1]))
            versions = list(data.get('latest', []))
            for b in data.get('branches', {}).values():
                versions += b.get('versions', [])
            return version in versions
        except Exception:
            return False
    name = {'imagebuilder': f'openwrt-imagebuilder-{version}-{target}.Linux-x86_64.tar.zst',
            'sdk': f'openwrt-sdk-{version}-{target}_gcc-14.3.0_musl.Linux-x86_64.tar.zst'}[kind]
    t = target.replace('-', '/', 1)
    return head_ok(f'https://downloads.openwrt.org/releases/{version}/targets/{t}/{name}')

FLOORS = {'25.12': '25.12.7', '24.10': '24.10.8'}

def resolve(branch, minimum, kind='imagebuilder', target='rockchip-armv8'):
    floor = FLOORS.get(branch)
    if floor and int(minimum.split('.')[2]) < int(floor.split('.')[2]):
        minimum = floor
    sources = [s for s in os.environ.get(
        'DZAWRT_VERSION_SOURCES', ','.join(DEFAULT_SOURCES)).split(',') if s]
    listing_file = os.environ.get('DZAWRT_VERSION_LISTING_FILE')
    errors = []
    for attempt in range(3):
        candidates = []
        if listing_file:
            try:
                cand = parse_listing(branch, open(listing_file).read())
                if cand: candidates.append((listing_file, cand))
                else: errors.append(f"{listing_file}: cabang {branch} tidak ditemukan")
            except OSError as e:
                errors.append(f"{listing_file}: {e}")
        else:
            for src in sources:
                try:
                    cand = parse_listing(branch, fetch(src))
                    if cand: candidates.append((src, cand))
                    else: errors.append(f"{src}: cabang {branch} tidak ditemukan")
                except Exception as e:
                    errors.append(f"{src}: {e}")
        for src, cand in sorted(candidates, key=lambda x: int(x[1].split('.')[2]),
                                reverse=True):
            if int(cand.split('.')[2]) < int(minimum.split('.')[2]):
                errors.append(f"{src}: hasil {cand} lebih lama dari minimum {minimum} (sumber basi)")
                continue
            if available(cand, kind, target):
                print(f"Versi OpenWrt terdeteksi: {cand} (cabang {branch}, "
                      f"sumber {src})", file=sys.stderr)
                return cand
            errors.append(f"{cand}: {kind} {target} belum tersedia")
        if attempt < 2:
            time.sleep(2 * (attempt + 1))
    raise SystemExit(
        f"ERROR deteksi versi OpenWrt cabang {branch} GAGAL, build berhenti "
        f"(tidak memakai versi lama diam-diam). Dicari: patch terbaru >= {minimum}, "
        f"{kind} {target} tersedia. Sumber gagal: " + '; '.join(errors) +
        ". Perbaiki: cek koneksi/sumber resmi OpenWrt "
        "(firmware-selector.openwrt.org / downloads.openwrt.org), atau "
        "ganti sumber lewat DZAWRT_VERSION_SOURCES.")

if __name__ == '__main__':
    branch, minimum = sys.argv[1], sys.argv[2]
    kind = sys.argv[3] if len(sys.argv) > 3 else 'imagebuilder'
    target = sys.argv[4] if len(sys.argv) > 4 else 'rockchip-armv8'
    print(resolve(branch, minimum, kind, target))
