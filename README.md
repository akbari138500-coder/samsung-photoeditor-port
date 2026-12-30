# Samsung Photo Editor port (4.0.12.0, Galaxy Store official)

Port for non-Samsung arm64 Android 16 (CMF Phone 1, Nothing A015).
Package `com.sec.android.mimage.photoretouching`, versionCode 401200100.

Source APK: 133 MB, SHA-256
`36aa2b83e8922133ee131bff8da98880787eb684ab867ec09eae30c0ff6bc446`,
signed by Samsung Corporation (cert SHA-256
`34:DF:0E:7A:9F:1C:F1:89:2E:45:C0:56:B4:97:3C:D8:1C:CF:14:8A:40:50:D1:1A:EA:4A:C5:A6:5F:90:0A:42`).
CI fetches it from the Galaxy Store stub API and fails on hash mismatch.

Patches (scaffold reused from samsung-notes-port): targetSdk 34 /
minSdk 28 (original 37/36), sharedUserId/sharedUserMaxSdkVersion
removed, ALL uses-library / uses-native-library / uses-feature made
optional (originally required: `saiv`, `samsungkeystoreutils`,
`libagifencoder.quram.so`, `libimagecodec.quram.so`,
`android.hardware.npu`), 128 generated stubs for missing Samsung
framework classes (exact call-site signatures, contract-safe
defaults), sem* methods/fields neutralised (119 smali files),
SEM=160000, extractNativeLibs + legacy storage + largeHeap, locale
shrink fa/en (120 res dirs dropped), dex/.so deflate-9 repack
(resources.arsc stored), v3 signing. Closure check: 38,153 defined
classes, 0 missing Samsung classes, 0 sem* leftovers.
Result: 67 MB (from 133 MB).

Provider authorities: Photo Editor declares no `secmedia`/`sectrash`
authority (all its authorities are photoretouching-namespaced), so it
installs alongside the Gallery port, which owns `secmedia;sectrash`.
Its 11 `content://secmedia` queries are kept so Gallery serves them —
install the bundled Gallery thumbfix first/alongside.

Galaxy AI / generative edit / object eraser cloud models, Samsung
Account/cloud, and Samsung-service features need Samsung
account/hardware/services and will not work on CMF. Core editing
(crop, filters, adjustments, drawing, stickers, collage) is kept
as-is from the original app.

Local build 2026-12-30 (no GitHub token available to the builder, no
local emulator): closure-verified and signed with the Notes-port key
(cert SHA-256 041ce621…9e7fdc, alias `notes`), NOT emulator- or
device-tested. CI workflow + smoke script (install alongside
Gallery, EDIT intent on a seeded sample photo, screenshot, FATAL
check) are ready in `.github/workflows/build.yml` / `tools/smoke.sh`;
push to `akbari138500-coder/samsung-photoeditor-port` with
KEYSTORE_B64/KEYSTORE_PASS secrets set to the Notes key for update
continuity, plus a `smoke-fixtures` release carrying `gallery.apk`.
