#!/usr/bin/env python3
"""YT_STAGE4 v3 patch for Chromium content_shell (Android). Idempotent, fail loud.
Run in Chromium src root before gn gen.
Features: phone 50dp/portrait lock, tablet full height, m/www startup,
JS injection (ad skip/hide, background keep-playing, tablet comments right,
preload hints), brightness/volume edge gestures + capsule, system PiP
(onUserLeaveHint, remote actions play-pause/seek/expand/close),
manifest label=YouTube + supportsPictureInPicture + extractNativeLibs.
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

# ---- Manifest patch (all shell manifests; fail if none patched) ----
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
    # App label YouTube
    t = re.sub(r'android:label="[^"]*"', 'android:label="YouTube"', t, count=1)
    if 'android:label=' not in t:
        t = t.replace("<application", '<application android:label="YouTube"', 1)
    # PiP on the activity
    if "supportsPictureInPicture" not in t:
        t = t.replace("<activity", '<activity android:supportsPictureInPicture="true" android:resizeableActivity="true"', 1)
    if t != orig:
        mf.write_text(t); patched_mf += 1
        print(f"manifest patched {mf}")
if patched_mf == 0:
    # verify already-patched state, else fail loud
    ok = any("supportsPictureInPicture" in m.read_text(errors="ignore")
             for m in manifest_files if "shell_apk" in str(m))
    if not ok:
        sys.exit("FAIL: manifest not patched and PiP attr absent")

s = target.read_text()
if "YT_STAGE4_V3" in s:
    print("already applied"); sys.exit(0)
anchor = "setContentView(R.layout.content_shell_activity);"
if anchor not in s:
    sys.exit("FAIL: setContentView anchor not found")

JAVA = r'''
    // YT_STAGE4_V3
    private final android.os.Handler ytHandler = new android.os.Handler(android.os.Looper.getMainLooper());
    private android.widget.TextView ytCapsule;
    private float ytDownX, ytDownY; private boolean ytGesture; private int ytStartVal;
    private android.content.BroadcastReceiver ytPipReceiver;
    private static final String YT_PIP_ACTION = "org.chromium.content_shell_apk.YT_PIP";
    private static final String YT_JS =
        "(function(){if(window.__ytLite)return;window.__ytLite=1;"
        + "try{Object.defineProperty(document,'hidden',{get:function(){return false}});"
        + "Object.defineProperty(document,'visibilityState',{get:function(){return 'visible'}});}catch(e){}"
        + "var css=document.createElement('style');css.textContent="
        + "'.ytp-ad-module,.ytp-ad-overlay-container,ytd-ad-slot-renderer,ytd-in-feed-ad-layout-renderer,"
        + "ytd-promoted-sparkles-web-renderer,.ad-showing .ytp-ad-text{display:none!important}"
        + "@media(min-width:900px){#secondary{position:fixed!important;right:0;top:56px;width:360px;"
        + "max-height:calc(100vh - 56px);overflow-y:auto;background:#0f0f0f;z-index:2000}"
        + "#primary{max-width:calc(100vw - 380px)!important}}';"
        + "(document.head||document.documentElement).appendChild(css);"
        + "['dns-prefetch','preconnect'].forEach(function(r){var l=document.createElement('link');"
        + "l.rel=r;l.href='https://www.youtube.com';document.head&&document.head.appendChild(l)});"
        + "setInterval(function(){try{"
        + "var b=document.querySelector('.ytp-ad-skip-button,.ytp-skip-ad-button');if(b)b.click();"
        + "var ad=document.querySelector('.ad-showing video');"
        + "if(ad){ad.muted=true;ad.playbackRate=16;if(isFinite(ad.duration))ad.currentTime=ad.duration;}"
        + "var v=document.querySelector('video');"
        + "if(v&&document.hidden===false&&v.paused&&window.__ytBg){v.play().catch(function(){});}"
        + "}catch(e){}},500);})();";
    private void ytEval(String js) {
        try { WebContents wc = getActiveWebContents(); if (wc != null) wc.evaluateJavaScript(js, null); }
        catch (Throwable ignored) {}
    }
    private void ytShowCapsule(String text) {
        try {
            if (ytCapsule == null) {
                ytCapsule = new android.widget.TextView(this);
                ytCapsule.setTextColor(android.graphics.Color.WHITE);
                ytCapsule.setBackgroundColor(0x80000000);
                ytCapsule.setPadding(32, 12, 32, 12);
                android.widget.FrameLayout.LayoutParams lp = new android.widget.FrameLayout.LayoutParams(
                        android.view.ViewGroup.LayoutParams.WRAP_CONTENT,
                        android.view.ViewGroup.LayoutParams.WRAP_CONTENT,
                        android.view.Gravity.TOP | android.view.Gravity.CENTER_HORIZONTAL);
                lp.topMargin = (int) (50 * getResources().getDisplayMetrics().density);
                ((android.view.ViewGroup) findViewById(android.R.id.content)).addView(ytCapsule, lp);
            }
            ytCapsule.setText(text); ytCapsule.setVisibility(android.view.View.VISIBLE);
            ytHandler.removeCallbacksAndMessages("ytcap");
            ytHandler.postAtTime(() -> ytCapsule.setVisibility(android.view.View.GONE),
                    "ytcap", android.os.SystemClock.uptimeMillis() + 1200);
        } catch (Throwable ignored) {}
    }
    private void ytSetupImpl() {
        float density = getResources().getDisplayMetrics().density;
        int sw = getResources().getConfiguration().smallestScreenWidthDp;
        boolean tablet = sw >= 600;
        boolean portrait = getResources().getConfiguration().orientation
                == android.content.res.Configuration.ORIENTATION_PORTRAIT;
        if (!tablet) setRequestedOrientation(
                android.content.pm.ActivityInfo.SCREEN_ORIENTATION_PORTRAIT);
        android.view.View root = findViewById(android.R.id.content);
        if (root != null && !tablet && portrait) {
            root.setPadding(0, (int) (50 * density), 0, 0);
            root.setBackgroundColor(android.graphics.Color.BLACK);
        }
        ytPipReceiver = new android.content.BroadcastReceiver() {
            @Override public void onReceive(android.content.Context c, android.content.Intent i) {
              try {
                int a = i.getIntExtra("a", 0);
                if (a == 0) ytEval("var v=document.querySelector('video');if(v){v.paused?v.play():v.pause()}");
                else if (a == 1) ytEval("var v=document.querySelector('video');if(v)v.currentTime-=10");
                else if (a == 2) ytEval("var v=document.querySelector('video');if(v)v.currentTime+=10");
                else if (a == 3) { android.content.Intent f = new android.content.Intent(c, ContentShellActivity.class);
                    f.addFlags(android.content.Intent.FLAG_ACTIVITY_REORDER_TO_FRONT); c.startActivity(f); }
                else if (a == 4) finish();
              } catch (Throwable ignored) {}
            }
        };
        registerReceiver(ytPipReceiver, new android.content.IntentFilter(YT_PIP_ACTION),
                android.content.Context.RECEIVER_NOT_EXPORTED);
        ytHandler.postDelayed(new Runnable() {
            @Override public void run() { try { ytEval(YT_JS); } catch (Throwable ignored) {}
                ytHandler.postDelayed(this, 2000); }
        }, 1500);
    }
    private void ytSetup() {
        try { ytSetupImpl(); } catch (Throwable ignored) {}
    }
    @Override public void onUserLeaveHint() {
        super.onUserLeaveHint();
        try {
            ytEval("window.__ytBg=1;");
            java.util.List<android.app.RemoteAction> actions = new java.util.ArrayList<>();
            String[] labels = {"播放/暫停", "快退", "快進", "放大", "關閉"};
            int[] icons = {android.R.drawable.ic_media_pause, android.R.drawable.ic_media_rew,
                    android.R.drawable.ic_media_ff, android.R.drawable.ic_menu_crop,
                    android.R.drawable.ic_menu_close_clear_cancel};
            for (int i = 0; i < labels.length; i++) {
                android.content.Intent it = new android.content.Intent(YT_PIP_ACTION).putExtra("a", i)
                        .setPackage(getPackageName());
                android.app.PendingIntent pi = android.app.PendingIntent.getBroadcast(this, i, it,
                        android.app.PendingIntent.FLAG_UPDATE_CURRENT | android.app.PendingIntent.FLAG_IMMUTABLE);
                actions.add(new android.app.RemoteAction(
                        android.graphics.drawable.Icon.createWithResource(this, icons[i]),
                        labels[i], labels[i], pi));
            }
            android.app.PictureInPictureParams params = new android.app.PictureInPictureParams.Builder()
                    .setAspectRatio(new android.util.Rational(16, 9)).setActions(actions).build();
            enterPictureInPictureMode(params);
        } catch (Throwable ignored) {}
    }
    @Override public boolean dispatchTouchEvent(android.view.MotionEvent e) {
        try {
            int w = getResources().getDisplayMetrics().widthPixels;
            int h = getResources().getDisplayMetrics().heightPixels;
            switch (e.getActionMasked()) {
                case android.view.MotionEvent.ACTION_DOWN:
                    ytDownX = e.getX(); ytDownY = e.getY(); ytGesture = false;
                    if (ytDownX < w * 0.3f) {
                        float b = getWindow().getAttributes().screenBrightness;
                        ytStartVal = b < 0 ? 50 : (int) (b * 100);
                    } else if (ytDownX > w * 0.7f) {
                        android.media.AudioManager am = (android.media.AudioManager)
                                getSystemService(android.content.Context.AUDIO_SERVICE);
                        ytStartVal = am.getStreamVolume(android.media.AudioManager.STREAM_MUSIC);
                    }
                    break;
                case android.view.MotionEvent.ACTION_MOVE: {
                    float dy = ytDownY - e.getY();
                    if (!ytGesture && Math.abs(dy) > 60 && Math.abs(e.getX() - ytDownX) < 80
                            && (ytDownX < w * 0.3f || ytDownX > w * 0.7f)) ytGesture = true;
                    if (ytGesture) {
                        if (ytDownX < w * 0.3f) {
                            int v = Math.max(0, Math.min(100, ytStartVal + (int) (dy / h * 150)));
                            android.view.WindowManager.LayoutParams lp = getWindow().getAttributes();
                            lp.screenBrightness = v == 0 ? -1f : v / 100f;
                            getWindow().setAttributes(lp);
                            ytShowCapsule(v == 0 ? "亮度 自動" : "亮度 " + v + "%");
                        } else {
                            android.media.AudioManager am = (android.media.AudioManager)
                                    getSystemService(android.content.Context.AUDIO_SERVICE);
                            int max = am.getStreamMaxVolume(android.media.AudioManager.STREAM_MUSIC);
                            int v = Math.max(0, Math.min(max, ytStartVal + (int) (dy / h * max * 1.5f)));
                            am.setStreamVolume(android.media.AudioManager.STREAM_MUSIC, v, 0);
                            ytShowCapsule("音量 " + (max == 0 ? 0 : v * 100 / max) + "%");
                        }
                        return true;
                    }
                    break;
                }
                case android.view.MotionEvent.ACTION_UP:
                case android.view.MotionEvent.ACTION_CANCEL:
                    if (ytGesture) { ytGesture = false; return true; }
                    break;
            }
        } catch (Throwable ignored) {}
        return super.dispatchTouchEvent(e);
    }
'''
# insert methods before final closing brace of class
idx = s.rstrip().rfind("}")
s = s[:idx] + JAVA + s[idx:]
s = s.replace(anchor, anchor + "\n        ytSetup();", 1)
s = s.replace("ShellManager.DEFAULT_SHELL_URL",
    '(getResources().getConfiguration().smallestScreenWidthDp >= 600'
    ' ? "https://www.youtube.com/" : "https://m.youtube.com/")')
target.write_text(s)
print(f"patched {target}")
