#!/usr/bin/env python3
"""YT_STAGE4 v8 patch (2026-12-23).

Base = v7 (proven: orig APK + v7-build classes4.dex + manifest/icon opens
YouTube; classes3.dex from that build is the crash suspect, so delivery
merges ONLY classes4.dex into the original APK, keeping orig classes3).
v8 adds back, all inside ContentShellActivity (classes4):
  - phone (<600dp): 50dp black top padding + portrait lock
  - tablet (>=600dp): full height, no padding, no lock
  - startup YouTube Traditional Chinese (hl=zh-TW&gl=TW), www/m by tablet
  - ad-block JS, delayed injection (5s after setup, re-check every 3s;
    Handler created inside try, no field initializer)
No gestures/PiP/background/comments/preload. Manifest: label=YouTube,
extractNativeLibs=true only. Icon via repack_slim.py.
Ad JS is JS-layer only (skip click, mute+16x+seek, hide ad slots):
reduces ads, does NOT guarantee perfect blocking.
Run in src root before gn gen. Idempotent, fail loud.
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

# ---- Manifest patch: label + extractNativeLibs only (as v7) ----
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
if "YT_STAGE4_V8" in s:
    print("already applied"); sys.exit(0)
anchor = "setContentView(R.layout.content_shell_activity);"
if anchor not in s:
    sys.exit("FAIL: setContentView anchor not found")
if "ShellManager.DEFAULT_SHELL_URL" not in s:
    sys.exit("FAIL: ShellManager.DEFAULT_SHELL_URL not found (startup URL)")

JAVA = r'''
    // YT_STAGE4_V8: 50dp phone / tablet full + portrait lock + ad JS.
    private static final String YT_AD_JS =
        "(function(){if(window.__ytAd)return;window.__ytAd=1;"
        + "var css=document.createElement('style');css.textContent="
        + "'.ytp-ad-module,.ytp-ad-overlay-container,.ytp-ad-player-overlay,"
        + "ytd-ad-slot-renderer,ytd-in-feed-ad-layout-renderer,"
        + "ytd-promoted-sparkles-web-renderer,ytd-companion-slot-renderer,"
        + "ytd-banner-promo-renderer,#masthead-ad{display:none!important}';"
        + "(document.head||document.documentElement).appendChild(css);"
        + "setInterval(function(){try{"
        + "var b=document.querySelector("
        + "'.ytp-ad-skip-button,.ytp-skip-ad-button,.ytp-ad-skip-button-modern');"
        + "if(b)b.click();"
        + "var ad=document.querySelector('.ad-showing video');"
        + "if(ad){ad.muted=true;ad.playbackRate=16;"
        + "if(isFinite(ad.duration)&&ad.duration>0)ad.currentTime=ad.duration;}"
        + "}catch(e){}},500);})();";
    private void ytSetup() {
        boolean tablet = false;
        try {
            tablet = getResources().getConfiguration().smallestScreenWidthDp >= 600;
        } catch (Throwable ignored) {}
        if (!tablet) {
            try {
                setRequestedOrientation(
                        android.content.pm.ActivityInfo.SCREEN_ORIENTATION_PORTRAIT);
            } catch (Throwable ignored) {}
            try {
                boolean portrait = getResources().getConfiguration().orientation
                        == android.content.res.Configuration.ORIENTATION_PORTRAIT;
                android.view.View root = findViewById(android.R.id.content);
                if (root != null && portrait) {
                    float density = getResources().getDisplayMetrics().density;
                    root.setPadding(0, (int) (50 * density), 0, 0);
                    root.setBackgroundColor(android.graphics.Color.BLACK);
                }
            } catch (Throwable ignored) {}
        }
        // Delayed ad-JS injection; Handler created here, not a field.
        try {
            final android.os.Handler h =
                    new android.os.Handler(android.os.Looper.getMainLooper());
            h.postDelayed(new Runnable() {
                @Override public void run() {
                    try {
                        WebContents wc = getActiveWebContents();
                        if (wc != null) wc.evaluateJavaScript(YT_AD_JS, null);
                    } catch (Throwable ignored) {}
                    try { h.postDelayed(this, 3000); } catch (Throwable ignored) {}
                }
            }, 5000);
        } catch (Throwable ignored) {}
    }
'''
idx = s.rstrip().rfind("}")
s = s[:idx] + JAVA + s[idx:]
s = s.replace(anchor, anchor + "\n        ytSetup();", 1)
s = s.replace("ShellManager.DEFAULT_SHELL_URL",
    '(getResources().getConfiguration().smallestScreenWidthDp >= 600'
    ' ? "https://www.youtube.com/?hl=zh-TW&gl=TW"'
    ' : "https://m.youtube.com/?hl=zh-TW&gl=TW")')
target.write_text(s)
print(f"patched {target}")
