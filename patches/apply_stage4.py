#!/usr/bin/env python3
"""YT_STAGE4 patch for Chromium content shell (Android).

- Phone (smallestScreenWidthDp < 600): lock portrait and add 50dp top
  padding after setContentView(R.layout.content_shell_activity);
- Startup URL: m.youtube.com on phone, www.youtube.com otherwise,
  replacing ShellManager.DEFAULT_SHELL_URL in ContentShellActivity.java.
Idempotent: re-running does not inject twice.
"""
import sys
from pathlib import Path

ANCHOR = "setContentView(R.layout.content_shell_activity);"
MARKER = "YT_STAGE4"
INJECT = """
        // YT_STAGE4: phone portrait lock + 50dp top padding.
        try {
            int ytStage4SmallestWidthDp =
                    getResources().getConfiguration().smallestScreenWidthDp;
            if (ytStage4SmallestWidthDp > 0 && ytStage4SmallestWidthDp < 600) {
                setRequestedOrientation(
                        android.content.pm.ActivityInfo.SCREEN_ORIENTATION_PORTRAIT);
                int ytStage4PadPx =
                        (int) (50 * getResources().getDisplayMetrics().density + 0.5f);
                android.view.View ytStage4Root = findViewById(android.R.id.content);
                if (ytStage4Root != null) {
                    ytStage4Root.setPadding(
                            ytStage4Root.getPaddingLeft(),
                            ytStage4PadPx,
                            ytStage4Root.getPaddingRight(),
                            ytStage4Root.getPaddingBottom());
                }
            }
        } catch (Exception ytStage4Error) {
            android.util.Log.w("YT_STAGE4", "padding/orientation failed", ytStage4Error);
        }
"""
STARTUP_URL = (
    '(getResources().getConfiguration().smallestScreenWidthDp < 600'
    ' ? "https://m.youtube.com/" : "https://www.youtube.com/")'
)


def find_activity():
    if len(sys.argv) > 1:
        roots = [Path(sys.argv[1])]
    else:
        roots = [Path.cwd(), Path.home() / "chromium" / "src", Path.home() / "chromium"]
    candidates = []
    for root in roots:
        if not root.exists():
            continue
        if root.is_file() and root.name == "ContentShellActivity.java":
            return root
        for path in root.rglob("ContentShellActivity.java"):
            candidates.append(path)
        if candidates:
            break
    if not candidates:
        raise SystemExit("YT_STAGE4: ContentShellActivity.java not found")
    candidates.sort(key=lambda p: ("content/shell" not in str(p), len(str(p))))
    return candidates[0]


def main():
    path = find_activity()
    text = path.read_text(encoding="utf-8")
    ROOT = next((p for p in [Path.cwd(), Path.home() / "chromium" / "src", *path.parents] if (p / "content" / "shell" / "android").is_dir()), Path.cwd())
    for mf in ROOT.glob("content/shell/android/**/AndroidManifest.xml"):
        t = mf.read_text(errors="ignore")
        if 'extractNativeLibs="false"' in t:
            mf.write_text(t.replace('extractNativeLibs="false"', 'extractNativeLibs="true"'))
            print(f"manifest extractNativeLibs=true {mf}")
    original = text
    if MARKER not in text:
        if ANCHOR not in text:
            raise SystemExit(f"YT_STAGE4: anchor not found in {path}: {ANCHOR}")
        text = text.replace(ANCHOR, ANCHOR + INJECT, 1)
    if "ShellManager.DEFAULT_SHELL_URL" in text:
        text = text.replace("ShellManager.DEFAULT_SHELL_URL", STARTUP_URL)
    elif "youtube.com" not in text:
        raise SystemExit(
            f"YT_STAGE4: ShellManager.DEFAULT_SHELL_URL not found in {path}")
    if text != original:
        path.write_text(text, encoding="utf-8")
        print(f"YT_STAGE4: patched {path}")
    else:
        print(f"YT_STAGE4: already patched {path}")


if __name__ == "__main__":
    main()
