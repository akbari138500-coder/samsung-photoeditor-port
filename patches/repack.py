#!/usr/bin/env python3
"""Optimised repack: deflate-9 everything except resources.arsc and
assets/dexopt/* (stored; arsc mmap rule, baseline prof rule).
Usage: repack.py IN.apk OUT.apk"""
import sys
import zipfile

src, dst = sys.argv[1], sys.argv[2]
zin = zipfile.ZipFile(src)
zout = zipfile.ZipFile(dst, 'w')
stored = deflated = 0
for i in zin.infolist():
    if i.filename.startswith('META-INF/') and \
            i.filename.rsplit('.', 1)[-1] in ('SF', 'RSA', 'DSA', 'EC', 'MF'):
        continue
    # drop non-arm64 native libs if arm64 present
    if i.filename.startswith('lib/') and \
            not i.filename.startswith('lib/arm64-v8a/'):
        continue
    data = zin.read(i.filename)
    if i.filename == 'resources.arsc' or \
            i.filename.startswith('assets/dexopt/'):
        zout.writestr(i.filename, data, compress_type=zipfile.ZIP_STORED)
        stored += 1
    else:
        zout.writestr(i.filename, data,
                      compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        deflated += 1
zout.close()
print(f'repacked: {deflated} deflated, {stored} stored')
