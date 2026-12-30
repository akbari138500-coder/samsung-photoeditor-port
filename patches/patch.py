#!/usr/bin/env python3
"""Samsung Photo Editor port patches for non-Samsung arm64 (CMF Phone 1).

- targetSdk 34 / minSdk 28 (apktool.yml)
- Samsung uses-library / uses-feature optional, sharedUserId/coreApp off
- extractNativeLibs=true (libs deflate-compressed at repack), largeHeap,
  requestLegacyExternalStorage, profileable for smoke dumps
- locale shrink: keep fa + en (+ defaults), drop other values-*/locale dirs
  only where a default fallback exists
- sem* methods/fields on android.* neutralised; SEM_PLATFORM_INT/SEM_INT
  pinned to 160000 (One UI 7 level; zeroing it broke Gallery's Ged path)
- content://secmedia queries KEPT: Photo Editor declares no
  secmedia/sectrash authority (all its authorities are
  photoretouching-namespaced), so no install clash with the Gallery
  port, which owns secmedia/sectrash and serves those queries.
  Install alongside Gallery (bundled) so the queries resolve.
- generated Samsung-framework stubs copied into the last smali dir

Usage: patch.py <decoded-dir> <stubs-dir>
"""
import os
import re
import shutil
import sys

root, stubs_src = sys.argv[1], sys.argv[2]
manifest = os.path.join(root, 'AndroidManifest.xml')
s = open(manifest).read()

# ALL uses-library / uses-native-library / uses-feature optional:
# saiv + samsungkeystoreutils libraries, libagifencoder/libimagecodec
# .quram.so native libs and android.hardware.npu are required=true
# (or default-true) in the original and block install on CMF.
for tag in ('uses-library', 'uses-native-library', 'uses-feature'):
    s = re.sub(r'(<' + tag + r' android:name="[^"]*")'
               r'(?: android:required="(?:true|false)")?/>',
               r'\1 android:required="false"/>', s)
s = re.sub(r'\s*android:sharedUserId="[^"]*"', '', s)
s = re.sub(r'\s*android:coreApp="[^"]*"', '', s)
s = re.sub(r'\s*android:sharedUserMaxSdkVersion="[^"]*"', '', s)
s = s.replace('android:extractNativeLibs="false"',
              'android:extractNativeLibs="true"')
if 'extractNativeLibs' not in s:
    s = s.replace('<application ',
                  '<application android:extractNativeLibs="true" ', 1)
if 'requestLegacyExternalStorage' not in s:
    s = s.replace('<application ',
                  '<application android:requestLegacyExternalStorage="true" ',
                  1)
if 'largeHeap' not in s:
    s = s.replace('<application ', '<application android:largeHeap="true" ', 1)
if 'profileable' not in s:
    s = s.replace('</application>',
                  '    <profileable android:shell="true"/>\n    </application>',
                  1)
# FGS types for services that may startForeground on targetSdk 34.
for svc in ('com.sec.android.mimage.photoretouching.service.CollageService',
            'com.sec.android.mimage.photoretouching.service.MyStickerService',
            'androidx.work.impl.foreground.SystemForegroundService'):
    s = re.sub(r'(<service(?![^>]*foregroundServiceType)[^>]*android:name="' + re.escape(svc) + r'")',
               r'\1 android:foregroundServiceType="dataSync"', s)
print('manifest patched; sharedUserId left:', 'sharedUserId' in s)
open(manifest, 'w').write(s)

# --- locale shrink -------------------------------------------------------
KEEP = {'fa', 'en'}
res_dir = os.path.join(root, 'res')
dropped_dirs = dropped_files = 0
if os.path.isdir(res_dir):
    for d in sorted(os.listdir(res_dir)):
        p = os.path.join(res_dir, d)
        if not os.path.isdir(p):
            continue
        drop = False
        m = re.match(r'values-(?:b\+)?([a-z]{2,3})(?:\+.*|-r[A-Z]{2})?'
                     r'(?:-v\d+)?$', d)
        if m and m.group(1) not in KEEP:
            drop = True
        if re.match(r'values-mcc\d+', d):
            drop = True
        m2 = re.match(r'(drawable|layout|menu|xml|color|anim|raw|mipmap)'
                      r'-([a-z]{2,3})(?:-.*)?$', d)
        if m2 and m2.group(2) not in KEEP:
            base = os.path.join(res_dir, m2.group(1))
            files = os.listdir(p)
            if files and all(os.path.exists(os.path.join(base, f))
                             for f in files):
                drop = True
        if drop:
            dropped_files += len(os.listdir(p))
            shutil.rmtree(p)
            dropped_dirs += 1
print(f'locale shrink: dropped {dropped_dirs} res dirs '
      f'({dropped_files} files), kept fa/en')

# --- sdk levels ----------------------------------------------------------
yml = os.path.join(root, 'apktool.yml')
y = open(yml).read()
y = re.sub(r'targetSdkVersion:.*', 'targetSdkVersion: 34', y)
y = re.sub(r'minSdkVersion:.*', 'minSdkVersion: 28', y)
open(yml, 'w').write(y)

# --- stubs ----------------------------------------------
smali_dirs = sorted(d for d in os.listdir(root) if d.startswith('smali'))
dest = os.path.join(root, smali_dirs[-1])
shutil.copytree(stubs_src, dest, dirs_exist_ok=True)

# --- sem* neutralisation -------------------------------------------------
SEM_FIELD = re.compile(
    r'(?P<indent>[ ]*)sget(?P<obj>-object)? (?P<reg>[vp]\d+), '
    r'Landroid/os/(?:Build\$VERSION|UserHandle);->(?P<field>SEM\w+):[\w/$;]+')


def sem_value(field):
    if field in ('SEM_PLATFORM_INT', 'SEM_INT'):
        return '0x27100'  # 160000
    if field == 'SEM_FIRST_SDK_INT':
        return '0x22'     # 34
    return '0x0'


SEM_CALL = re.compile(
    r'(?P<indent>[ ]*)invoke-(?:static|virtual|direct|super|interface)'
    r'(?P<range>/range)? \{(?P<regs>[^}]*)\}, '
    r'Landroid/[\w/$]+;->(?P<name>sem\w+)\((?P<params>[^)]*)\)'
    r'(?P<ret>[\w/\[;\]$]+)\n'
    r'(?P<mid>(?:[ ]*\.line \d+\n|[ ]*\n)*)'
    r'(?P<move>[ ]*move-result(?P<wide>-wide|-object)? (?P<mreg>[vp]\d+)\n)?')


def fix_sem_call(m):
    indent, name, ret = m.group('indent'), m.group('name'), m.group('ret')
    if name == 'semSetMarginsRelative':
        return m.group(0).replace('semSetMarginsRelative',
                                  'setMarginsRelative')
    if ret == 'V' or not m.group('mreg'):
        return f'{indent}nop\n'
    mreg = m.group('mreg')
    if ret.startswith('L') and name.startswith(('semSet', 'semAdd', 'semWith')):
        receiver = m.group('regs').split(',')[0].strip().split(' ')[0]
        if '..' in receiver:
            receiver = receiver.split('..')[0].strip()
        return f'{indent}move-object {mreg}, {receiver}\n'
    if ret in 'JD':
        return f'{indent}const-wide/16 {mreg}, 0x0\n'
    return f'{indent}const/4 {mreg}, 0x0\n'


SEM_FIELD_ACCESS = re.compile(
    r'(?P<indent>[ ]*)(?P<op>[is](?:get|put)(?P<kind>-boolean|-byte|-char'
    r'|-short|-object|-wide)?) (?P<reg>[vp]\d+)(?:, [vp]\d+)?, '
    r'Landroid/[\w/$]+;->sem[A-Z]\w*:[\w/\[;\]$]+')


def fix_sem_field(m):
    indent, op, reg = m.group('indent'), m.group('op'), m.group('reg')
    if 'put' in op:
        return f'{indent}nop'
    if m.group('kind') == '-wide':
        return f'{indent}const-wide/16 {reg}, 0x0'
    return f'{indent}const/4 {reg}, 0x0'


changed = secmedia = 0
for d in smali_dirs:
    for dp, _, fs in os.walk(os.path.join(root, d)):
        for f in fs:
            if not f.endswith('.smali'):
                continue
            p = os.path.join(dp, f)
            t = open(p, errors='ignore').read()
            orig = t
            secmedia += t.count('content://secmedia')  # kept: Gallery serves
            t = SEM_FIELD.sub(
                lambda m: (f"{m.group('indent')}const/4 {m.group('reg')}, 0x0"
                           if m.group('obj') else
                           f"{m.group('indent')}const {m.group('reg')}, "
                           f"{sem_value(m.group('field'))}"), t)
            t = SEM_CALL.sub(fix_sem_call, t)
            t = SEM_FIELD_ACCESS.sub(fix_sem_field, t)
            if t != orig:
                open(p, 'w').write(t)
                changed += 1
print(f'patched {changed} smali files; secmedia URIs kept (Gallery-owned): {secmedia}; '
      f'stubs into {dest}')

# TonePlus: liblightbalance needs Samsung-only libOpenCv.camera.samsung.so;
# wrap loadLibrary so missing native lib disables light-balance, not app.
for d in smali_dirs:
    p = os.path.join(root, d, 'com/samsung/android/lb/TonePlus.smali')
    if os.path.exists(p):
        t = open(p).read()
        old = '    invoke-static {v0}, Ljava/lang/System;->loadLibrary(Ljava/lang/String;)V'
        new = ('    :try_start_lb\n' + old + '\n    :try_end_lb\n'
               '    .catch Ljava/lang/UnsatisfiedLinkError; {:try_start_lb .. :try_end_lb} :catch_lb\n'
               '    goto :done_lb\n    :catch_lb\n    move-exception v0\n    :done_lb')
        if old in t and 'try_start_lb' not in t:
            open(p, 'w').write(t.replace(old, new)); print('TonePlus loadLibrary wrapped')

# TonePlus native methods -> stubs (liblightbalance unavailable)
import re as _re
for d in smali_dirs:
    p = os.path.join(root, d, 'com/samsung/android/lb/TonePlus.smali')
    if os.path.exists(p):
        t = open(p).read()
        def _stub(m):
            decl = m.group(1); ret = decl.rsplit(')',1)[1]
            body = {'V':'return-void','J':'const-wide/16 v0, 0x0\n    return-wide v0','[I':'const/4 v0, 0x0\n    return-object v0'}.get(ret,'const/4 v0, 0x0\n    return v0')
            return decl.replace(' native ',' ') + '\n    .locals 1\n    ' + body + '\n.end method'
        open(p,'w').write(_re.sub(r'(\.method [^\n]* native [^\n]+)\n\.end method', _stub, t))
