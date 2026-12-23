#!/usr/bin/env python3
"""YT_STAGE4 v9 patch (2026-12-23) - clean core for 8-shard rebuild.

Core only, NO JS injection, NO 50dp, NO gestures/PiP (helper classes6
shell added locally after the build owns all of that):
  1. Startup URL = YouTube, tablet www / phone m, NO hardcoded hl/gl
     (language follows system via GetShellLanguage below + server).
  2. ShellContentBrowserClient::GetShellLanguage() no longer returns
     hardcoded "en-us,en"; returns the Android system locale list
     (fallback "en-us,en" only if the system list is empty).
     API auto-detected from the checked-out 153 tree, fail loud if
     neither known API exists:
       a. base::android::GetDefaultLocaleListString()
          (base/android/locale_utils.h)
       b. base::i18n::GetAndroidDefaultLocale().tag_string()
          (base/i18n/android_locale.h)
  3. Manifest: label=YouTube, extractNativeLibs=true only.
Run in src root before gn gen. Idempotent, fail loud on missing anchor.
"""
import pathlib, re, sys
ROOT = pathlib.Path.cwd()
MARK = "YT_STAGE4_V9"

# ---- 1. Manifest patch: label + extractNativeLibs only ----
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
        mf.write_text(t)
        print(f"manifest patched {mf}")
if not any('android:label="YouTube"' in m.read_text(errors="ignore")
           for m in manifest_files if "shell_apk" in str(m)):
    sys.exit("FAIL: manifest label=YouTube not present after patch")

# ---- 2. Startup URL: YouTube, no hl/gl ----
JAVA_CANDIDATES = [
 "content/shell/android/shell_apk/src/org/chromium/content_shell_apk/ContentShellActivity.java",
 "content/shell/android/java/src/org/chromium/content_shell/ContentShellActivity.java",
]
target = next((ROOT/c for c in JAVA_CANDIDATES if (ROOT/c).exists()), None)
if target is None:
    sys.exit("FAIL: ContentShellActivity.java not found")
s = target.read_text()
if MARK in s:
    print("java already applied")
else:
    if "ShellManager.DEFAULT_SHELL_URL" not in s:
        sys.exit("FAIL: ShellManager.DEFAULT_SHELL_URL not found (startup URL)")
    s = s.replace("ShellManager.DEFAULT_SHELL_URL",
        '(getResources().getConfiguration().smallestScreenWidthDp >= 600'
        ' ? "https://www.youtube.com/" /* ' + MARK + ' */'
        ' : "https://m.youtube.com/")')
    target.write_text(s)
    print(f"java patched {target}")

# ---- 3. GetShellLanguage: follow Android system locale ----
cc = ROOT / "content/shell/browser/shell_content_browser_client.cc"
if not cc.exists():
    sys.exit("FAIL: shell_content_browser_client.cc not found")
t = cc.read_text()
if MARK in t:
    print("cc already applied")
    sys.exit(0)

locale_h = ROOT / "base/android/locale_utils.h"
android_locale_h = ROOT / "base/i18n/android_locale.h"
if locale_h.exists() and "GetDefaultLocaleListString" in locale_h.read_text(errors="ignore"):
    include = '#include "base/android/locale_utils.h"'
    call = "base::android::GetDefaultLocaleListString()"
elif android_locale_h.exists() and "GetAndroidDefaultLocale" in android_locale_h.read_text(errors="ignore"):
    include = '#include "base/i18n/android_locale.h"'
    call = "std::string(base::i18n::GetAndroidDefaultLocale().tag_string())"
else:
    sys.exit("FAIL: no known system-locale API in 153 tree "
             "(checked base/android/locale_utils.h, base/i18n/android_locale.h)")

pat = re.compile(
    r'(std::string GetShellLanguage\(\) \{)\s*return "en-us,en";\s*(\})')
if not pat.search(t):
    sys.exit('FAIL: GetShellLanguage() { return "en-us,en"; } anchor not found')
body = (r'\1  // ' + MARK + ': follow Android system locale, not hardcoded en-us.\n'
        '  std::string yt_lang = ' + call + ';\n'
        '  return yt_lang.empty() ? "en-us,en" : yt_lang;\n'
        r'\2')
t = pat.sub(body, t, count=1)
if include not in t:
    # Insert after the file's own header include (first #include line).
    t, n = re.subn(r'(#include "[^"]+"\n)', r'\1' + include + '\n', t, count=1)
    if n == 0:
        sys.exit("FAIL: no #include line to anchor locale include")
cc.write_text(t)
print(f"cc patched {cc} via {call}")
