#!/usr/bin/env python3
"""YT_STAGE4 v7 patch: Jia decision 2026-12-23.

From the working version, ONLY change startup page to YouTube.
No 50dp, no portrait lock, no JS/ad-block, no gestures, no PiP,
no background/comments/preload, no added methods/fields/handlers.
The only Java change is replacing ShellManager.DEFAULT_SHELL_URL with
an inline tablet/phone expression (www vs m). Manifest: label=YouTube
and extractNativeLibs=true only (no PiP/resizeable attrs added).
Icon handled by repack_slim.py. Run in src root before gn gen.
Idempotent, fail loud.
"""
import pathlib, re, sys
ROOT = pathlib.Path.cwd()
CANDIDATES = [
 "content/shell/android/shell_apk/src/org/chromium/content_shell_apk/ContentShellActivity.java",
 "content/shell/android/java/src/org/chromium/content_shell/ContentShellActivity.java",
]
target = next((ROOT/c for c in CANDIDATES if (ROOT/c).exists()), None)
if target is None:
    sys.exit("FAIL: ContentShellActivity.java not found")

# ---- Manifest patch: label + extractNativeLibs only ----
patched_mf = 0
manifest_files = sorted(ROOT.glob("content/shell/android/**/AndroidManifest.xml*"))
if not any("shell_apk" in str(m) for m in manifest_files):
    sys.exit("FAIL: shell_apk AndroidManifest.xml.jinja2 not found")
for mf in manifest_files:
    t = mf.read_text(errors="ignore")
    orig = t
    t = t.replace('extractNativeLibs="false"', 'extractNativeLibs="true"')
    if "extractNativeLibs" not in t:
        t = t.replace("<application", '<application android:extractNativeLibs="true"', 1)
    t = re.sub(r'android:label="[^"]*"', 'android:label="YouTube"', t, count=1)
    if 'android:label=' not in t:
        t = t.replace("<application", '<application android:label="YouTube"', 1)
    if t != orig:
        mf.write_text(t); patched_mf += 1
        print(f"manifest patched {mf}")
if patched_mf == 0:
    ok = any('android:label="YouTube"' in m.read_text(errors="ignore")
             for m in manifest_files if "shell_apk" in str(m))
    if not ok:
        sys.exit("FAIL: manifest not patched and label absent")

s = target.read_text()
if "YT_STAGE4_V7" in s:
    print("already applied"); sys.exit(0)
if "ShellManager.DEFAULT_SHELL_URL" not in s:
    sys.exit("FAIL: ShellManager.DEFAULT_SHELL_URL not found (startup URL)")

# Only Java change: startup URL expression. Marker comment for idempotence.
s = s.replace("ShellManager.DEFAULT_SHELL_URL",
    '(getResources().getConfiguration().smallestScreenWidthDp >= 600'
    ' ? "https://www.youtube.com/?hl=zh-TW&gl=TW"'
    ' : "https://m.youtube.com/?hl=zh-TW&gl=TW") /*YT_STAGE4_V7*/')
target.write_text(s)
print(f"patched {target}")
