#!/usr/bin/env python3
import os, subprocess, sys, tempfile, pathlib
ROOT = pathlib.Path(__file__).resolve().parent.parent
R = [sys.executable, str(ROOT/'scripts/resolve-openwrt-version.py')]
def run(env, *a):
    e = dict(os.environ); e.update(env)
    return subprocess.run(R+list(a), capture_output=True, text=True, env=e)
with tempfile.TemporaryDirectory() as td:
    f = pathlib.Path(td)/'listing.html'
    f.write_text('<a href="25.12.7/">x</a><a href="25.12.8/">x</a>')
    r = run({'DZAWRT_VERSION_LISTING_FILE':str(f),'DZAWRT_SKIP_VERIFY':'1'},'25.12','25.12.7')
    assert r.stdout.strip()=='25.12.8', r.stdout+r.stderr
    print('PASS versi-baru-terdeteksi')
    f.write_text('<a href="25.12.6/">x</a>')
    r = run({'DZAWRT_VERSION_LISTING_FILE':str(f),'DZAWRT_SKIP_VERIFY':'1'},'25.12','25.12.7')
    assert r.returncode!=0 and 'GAGAL' in r.stderr and 'tidak memakai versi lama' in r.stderr
    print('PASS sumber-basi-gagal-jelas')
    r = run({'DZAWRT_VERSION_SOURCES':'https://invalid.example/releases/'},'25.12','25.12.7')
    assert r.returncode!=0 and 'invalid.example' in r.stderr and 'DZAWRT_VERSION_SOURCES' in r.stderr
    print('PASS sumber-mati-gagal-jelas-ada-jalan-perbaikan')
    f.write_text('<a href="25.12.6/">x</a>')
    r = run({'DZAWRT_VERSION_LISTING_FILE':str(f),'DZAWRT_SKIP_VERIFY':'1'},'25.12','25.12.6')
    assert r.returncode!=0 and '25.12.7' in r.stderr, r.stdout+r.stderr
    print('PASS lantai-minimum-25.12.7')
print('ALL PASS')
