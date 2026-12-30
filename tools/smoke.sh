#!/usr/bin/env bash
# Emulator smoke: install Photo Editor alongside the Gallery port
# (Gallery owns secmedia/sectrash; Photo Editor declares neither, so
# coexistence is the install-conflict check), seed a sample photo,
# launch the editor on it via VIEW/EDIT intent, screenshot, no FATAL.
set -u
EDITOR_APK="${1:-photoeditor-port.apk}"
PKG=com.sec.android.mimage.photoretouching
ACT=$PKG/.SPEActivity

fail() { echo "SMOKE FAIL: $*"; adb logcat -d | grep -E 'FATAL|AndroidRuntime' | tail -50; exit 1; }

echo "== install Gallery port (fixture, if present)"
if [ -f gallery.apk ]; then
  adb install -r gallery.apk || fail "gallery install"
fi
echo "== install Photo Editor alongside Gallery"
adb install -r "$EDITOR_APK" || fail "photo editor install alongside gallery"
adb shell pm grant $PKG android.permission.READ_MEDIA_IMAGES || true
adb shell pm grant $PKG android.permission.READ_MEDIA_VIDEO || true
adb shell pm grant $PKG android.permission.POST_NOTIFICATIONS || true

echo "== seed sample photo"
python3 - <<'PY'
import base64, struct
base = base64.b64decode(
    '/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////'
    '2wBDAf//////////////////////////////////////////////////////////////////////////////////////wAARCAABAAEDASIAAhEBAxEB'
    '/8QAFAABAAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/xAAUAQEAAAAAAAAAAAAAAAAAAAAA/8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAwDAQACEQMRAD8AvwH/2Q==')
# upscale-ish: keep valid JPEG, XMP segment like real camera photos
xmp = (b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
       b'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
       b'<rdf:Description rdf:about="" '
       b'xmlns:xmp="http://ns.adobe.com/xap/1.0/" '
       b'xmp:CreateDate="2026-12-30T10:00:00"/></rdf:RDF></x:xmpmeta>')
seg = b'http://ns.adobe.com/xap/1.0/\x00' + xmp
app1 = b'\xff\xe1' + struct.pack('>H', len(seg) + 2) + seg
open('sample.jpg', 'wb').write(base[:2] + app1 + base[2:])
print('sample.jpg', len(base) + len(app1))
PY
adb shell mkdir -p /sdcard/DCIM/Camera /sdcard/Pictures
adb push sample.jpg /sdcard/DCIM/Camera/IMG_SMOKE.jpg
adb push sample.jpg /sdcard/Pictures/sample.jpg
adb shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE \
  -d file:///sdcard/DCIM/Camera/IMG_SMOKE.jpg || true
sleep 3

adb logcat -c
echo "== launch editor on sample photo (EDIT intent, explicit component)"
adb shell am start -W -a android.intent.action.EDIT \
  -d "file:///sdcard/DCIM/Camera/IMG_SMOKE.jpg" -t image/jpeg \
  -n "$ACT" --grant-read-uri-permission || \
adb shell am start -W -n "$ACT" || fail "launch"
sleep 25
adb shell pidof $PKG || fail "photo editor process not running after launch"
adb exec-out screencap -p > smoke-1.png || true
adb shell uiautomator dump /sdcard/ui.xml >/dev/null 2>&1 || true
adb pull /sdcard/ui.xml ui-1.xml >/dev/null 2>&1 || true
grep -oE 'text="[^"]+"' ui-1.xml 2>/dev/null | head -30 || true
if adb logcat -d | grep -A5 'FATAL EXCEPTION' | grep -q "$PKG"; then
  fail "FATAL EXCEPTION in photo editor"
fi

echo "== reopen"
adb shell am force-stop $PKG
sleep 2
adb shell am start -W -a android.intent.action.EDIT \
  -d "file:///sdcard/Pictures/sample.jpg" -t image/jpeg \
  -n "$ACT" --grant-read-uri-permission || \
adb shell am start -W -n "$ACT" || fail "relaunch"
sleep 20
adb shell pidof $PKG || fail "photo editor not running after reopen"
adb exec-out screencap -p > smoke-2.png || true
if adb logcat -d | grep -A5 'FATAL EXCEPTION' | grep -q "$PKG"; then
  fail "FATAL EXCEPTION in photo editor (reopen)"
fi

echo "SMOKE OK"
