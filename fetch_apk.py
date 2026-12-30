#!/usr/bin/env python3
"""Fetch Samsung Photo Editor from the official Galaxy Store stub API.

Pinned: 4.0.12.0 (versionCode 401200100), SHA-256
36aa2b83e8922133ee131bff8da98880787eb684ab867ec09eae30c0ff6bc446,
Samsung Corporation signing cert verified in CI. If Galaxy Store
serves a different build the hash check fails loudly instead of
silently porting something else.
"""
import hashlib
import re
import secrets
import sys
import urllib.parse
import urllib.request

EXPECTED_SHA256 = ('36aa2b83e8922133ee131bff8da98880787eb684ab867ec09e'
                   'ae30c0ff6bc446')
EXPECTED_VERSION = '4.0.12.0'

q = urllib.parse.urlencode(dict(
    appId='com.sec.android.mimage.photoretouching',
    callerId='com.sec.android.app.samsungapps', deviceId='SM-S948B',
    mcc='262', mnc='01', csc='DBT', sdkVer='37', systemId='0',
    oneUiVersion='90500', pd='0', abiType='64', cc='NONE',
    clientType='app', otfVersion='17000000', versionCode='-1',
    extraInfo='install', extuk=secrets.token_hex(16)))
xml = urllib.request.urlopen(
    'https://vas.samsungapps.com/stub/stubDownload.as?' + q,
    timeout=60).read().decode()
version = re.search(r'<versionName>([^<]*)', xml).group(1)
print('galaxy stub version:', version)
url = re.search(r'<downloadURI><!\[CDATA\[(https://[^\]]+)\]\]>', xml)
if not url:
    sys.exit('no download URI from Galaxy Store stub API')

h = hashlib.sha256()
n = 0
with urllib.request.urlopen(url.group(1), timeout=600) as r, \
        open('photoeditor.apk', 'wb') as f:
    while True:
        b = r.read(1 << 20)
        if not b:
            break
        f.write(b)
        h.update(b)
        n += len(b)
print('size', n, 'sha256', h.hexdigest())
open('source.txt', 'w').write(
    f'galaxy-store-official {version} sha256={h.hexdigest()}\n')
if version != EXPECTED_VERSION or h.hexdigest() != EXPECTED_SHA256:
    sys.exit(f'PIN MISMATCH: got {version} {h.hexdigest()}, '
             f'expected {EXPECTED_VERSION} {EXPECTED_SHA256}')
