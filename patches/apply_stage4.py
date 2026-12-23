#!/usr/bin/env python3
"""YT_STAGE4 v10 patch (2026-12-23) - v9 clean core + plan-B ad-block scriptlet.

Everything from v9, unchanged in intent:
  1. Startup URL = YouTube, tablet www / phone m, NO hardcoded hl/gl.
  2. ShellContentBrowserClient::GetShellLanguage() follows the Android
     system locale list (fallback "en-us,en" only if empty); locale API
     auto-detected from the checked-out 153 tree, fail loud if unknown.
  3. Manifest: label=YouTube, extractNativeLibs=true only.
Plus plan B (AD-BLOCK-RESEARCH.md):
  4. Renderer document-start scriptlet. ShellContentRendererClient
     overrides ContentRendererClient::RunScriptsAtDocumentStart (called
     when the document element is inserted, before page scripts run -
     the same point a RenderFrameObserver::DidCreateDocumentElement
     would fire, without observer lifetime handling). Only for
     youtube.com / *.youtube.com / youtu.be / youtube-nocookie.com
     (+subdomains), http/https, it ExecuteScript()s in the main world
     a small JS that recursively deletes adPlacements/playerAds/adSlots
     from JSON.parse results, Response.prototype.json() results, and
     ytInitialPlayerResponse assignments (inline player response does
     not pass through JSON.parse).
  5. The JS is replaceable from the helper shell without rebuilding the
     core: browser-process switch --yt-adblock-script=<value>, where
       absent/empty  -> built-in script below
       "off"         -> no injection (kill switch)
       "base64:<b64>"-> base64-decoded JS (preferred for custom scripts:
                        survives command-line quoting / non-ASCII)
       anything else -> used verbatim as JS
     Values over 256KiB, or base64 that fails to decode, fall back to
     the built-in script. Custom switches are NOT forwarded to child
     processes by default, so the switch name is also added to
     ShellContentBrowserClient::AppendExtraCommandLineSwitches'
     kForwardSwitches list; without that the renderer never sees it.

Run in src root before gn gen. Idempotent (also accepts a tree already
patched by v9 and adds only the new parts). All anchors/APIs are
validated before any file is written; a missing anchor exits non-zero
with no partial writes.
"""
import pathlib, re, sys
ROOT = pathlib.Path.cwd()
MARK = "YT_STAGE4_V10"
SWITCH = "yt-adblock-script"

def fail(msg):
    sys.exit("FAIL: " + msg)

# Pending writes: path -> new text. Nothing is written until every
# section below has validated, so a fail-loud exit leaves the tree
# untouched.
pending = {}
def stage(path, text):
    pending[path] = text
def current(path):
    if path in pending:
        return pending[path]
    return path.read_text(errors="ignore")

# ---- 1. Manifest patch: label + extractNativeLibs only (v9) ----
manifest_files = sorted(ROOT.glob("content/shell/android/**/AndroidManifest.xml*"))
if not any("shell_apk" in str(m) for m in manifest_files):
    fail("shell_apk AndroidManifest.xml.jinja2 not found")
for mf in manifest_files:
    t = current(mf)
    orig = t
    t = t.replace('extractNativeLibs="false"', 'extractNativeLibs="true"')
    if "extractNativeLibs" not in t:
        t = t.replace("<application", '<application android:extractNativeLibs="true"', 1)
    t = re.sub(r'android:label="[^"]*"', 'android:label="YouTube"', t, count=1)
    if 'android:label=' not in t:
        t = t.replace("<application", '<application android:label="YouTube"', 1)
    if t != orig:
        stage(mf, t)
if not any('android:label="YouTube"' in current(m)
           for m in manifest_files if "shell_apk" in str(m)):
    fail("manifest label=YouTube not present after patch")

# ---- 2. Startup URL: YouTube, no hl/gl (v9) ----
JAVA_CANDIDATES = [
 "content/shell/android/shell_apk/src/org/chromium/content_shell_apk/ContentShellActivity.java",
 "content/shell/android/java/src/org/chromium/content_shell/ContentShellActivity.java",
]
target = next((ROOT/c for c in JAVA_CANDIDATES if (ROOT/c).exists()), None)
if target is None:
    fail("ContentShellActivity.java not found")
s = current(target)
if MARK in s or "YT_STAGE4_V9" in s:
    print("java already applied")
else:
    if "ShellManager.DEFAULT_SHELL_URL" not in s:
        fail("ShellManager.DEFAULT_SHELL_URL not found (startup URL)")
    s = s.replace("ShellManager.DEFAULT_SHELL_URL",
        '(getResources().getConfiguration().smallestScreenWidthDp >= 600'
        ' ? "https://www.youtube.com/" /* ' + MARK + ' */'
        ' : "https://m.youtube.com/")')
    stage(target, s)

# ---- 3. Browser client: GetShellLanguage (v9) + switch forwarding ----
cc = ROOT / "content/shell/browser/shell_content_browser_client.cc"
if not cc.exists():
    fail("shell_content_browser_client.cc not found")
t = current(cc)

if "yt_lang" in t and ("YT_STAGE4_V9" in t or MARK in t):
    print("GetShellLanguage already applied")
else:
    locale_h = ROOT / "base/android/locale_utils.h"
    android_locale_h = ROOT / "base/i18n/android_locale.h"
    if locale_h.exists() and "GetDefaultLocaleListString" in locale_h.read_text(errors="ignore"):
        include = '#include "base/android/locale_utils.h"'
        call = "base::android::GetDefaultLocaleListString()"
    elif android_locale_h.exists() and "GetAndroidDefaultLocale" in android_locale_h.read_text(errors="ignore"):
        include = '#include "base/i18n/android_locale.h"'
        call = "std::string(base::i18n::GetAndroidDefaultLocale().tag_string())"
    else:
        fail("no known system-locale API in 153 tree "
             "(checked base/android/locale_utils.h, base/i18n/android_locale.h)")
    pat = re.compile(
        r'(std::string GetShellLanguage\(\) \{)\s*return "en-us,en";\s*(\})')
    if not pat.search(t):
        fail('GetShellLanguage() { return "en-us,en"; } anchor not found')
    body = (r'\1  // ' + MARK + ': follow Android system locale, not hardcoded en-us.\n'
            '  std::string yt_lang = ' + call + ';\n'
            '  return yt_lang.empty() ? "en-us,en" : yt_lang;\n'
            r'\2')
    t = pat.sub(body, t, count=1)
    if include not in t:
        t, n = re.subn(r'(#include "[^"]+"\n)', r'\1' + include + '\n', t, count=1)
        if n == 0:
            fail("no #include line to anchor locale include")
    print(f"GetShellLanguage patched via {call}")

if f'"{SWITCH}"' in t:
    print("switch forwarding already applied")
else:
    if "CopySwitchesFrom" not in t:
        fail("CopySwitchesFrom not found in shell_content_browser_client.cc "
             "(switch forwarding mechanism changed; refusing to guess)")
    pat = re.compile(r'(kForwardSwitches\[\] = \{)')
    if not pat.search(t):
        fail("kForwardSwitches[] = { anchor not found "
             "(AppendExtraCommandLineSwitches)")
    t = pat.sub(r'\1\n      "' + SWITCH + '",  // ' + MARK +
                ': forward ad-block script switch to renderer', t, count=1)
    print("switch forwarding patched")
stage(cc, t)

# ---- 4. Renderer scriptlet: header declaration ----
rh = ROOT / "content/shell/renderer/shell_content_renderer_client.h"
rcc = ROOT / "content/shell/renderer/shell_content_renderer_client.cc"
if not rh.exists():
    fail("content/shell/renderer/shell_content_renderer_client.h not found")
if not rcc.exists():
    fail("content/shell/renderer/shell_content_renderer_client.cc not found")

# Validate the APIs the injected C++ relies on, in this tree, before
# writing anything. Token checks, not guesses: if 153 renamed one of
# these, the build stops here with the file named instead of failing
# hours into compilation.
API_CHECKS = [
 ("content/public/renderer/content_renderer_client.h",
  ["RunScriptsAtDocumentStart"]),
 ("content/public/renderer/render_frame.h", ["GetWebFrame"]),
 ("base/command_line.h", ["GetSwitchValueASCII", "ForCurrentProcess"]),
 ("base/base64.h", ["Base64Decode"]),
 ("third_party/blink/public/web/web_local_frame.h",
  ["ExecuteScript", "GetDocument"]),
 ("third_party/blink/public/web/web_document.h", ["Url()", "IsNull"]),
 ("third_party/blink/public/web/web_script_source.h", ["WebScriptSource"]),
 ("url/gurl.h", ["SchemeIs", "host()"]),
]
for rel, tokens in API_CHECKS:
    p = ROOT / rel
    if not p.exists():
        fail(f"expected header missing: {rel}")
    text = p.read_text(errors="ignore")
    for tok in tokens:
        if tok not in text:
            fail(f"API token {tok!r} not found in {rel} (153 API drift?)")

web_string_h = ROOT / "third_party/blink/public/platform/web_string.h"
if not web_string_h.exists():
    fail("expected header missing: third_party/blink/public/platform/web_string.h")
ws = web_string_h.read_text(errors="ignore")
if "FromUTF8" in ws:
    from_utf8 = "FromUTF8"
elif "fromUTF8" in ws:
    from_utf8 = "fromUTF8"
else:
    fail("neither FromUTF8 nor fromUTF8 in web_string.h")

h = current(rh)
if "RunScriptsAtDocumentStart" in h:
    if MARK not in h and "YT_STAGE4" not in h:
        fail("shell_content_renderer_client.h already declares "
             "RunScriptsAtDocumentStart without our marker; refusing to "
             "stack a second override")
    print("renderer header already applied")
else:
    pat = re.compile(r'(void RenderFrameCreated\(RenderFrame\* render_frame\) override;)')
    if not pat.search(h):
        fail("RenderFrameCreated declaration anchor not found in "
             "shell_content_renderer_client.h")
    h = pat.sub(r'\1\n  void RunScriptsAtDocumentStart(RenderFrame* render_frame) override;'
                '  // ' + MARK, h, count=1)
    stage(rh, h)
    print("renderer header patched")

# ---- 5. Renderer scriptlet: implementation ----
RENDERER_INCLUDES = [
 "base/base64.h",
 "base/command_line.h",
 "content/public/renderer/render_frame.h",
 "third_party/blink/public/platform/web_string.h",
 "third_party/blink/public/web/web_document.h",
 "third_party/blink/public/web/web_local_frame.h",
 "third_party/blink/public/web/web_script_source.h",
 "url/gurl.h",
]

CPP_BLOCK = r'''
// YT_STAGE4_V10: plan-B ad-block scriptlet (see apply_stage4.py header).
namespace {

// Built-in document-start script. ASCII only. Deletes the player ad
// scheduling fields wherever they appear in parsed player/InnerTube
// JSON. Fail-open: any error leaves the page's data untouched.
const char kYtAdblockBuiltinScript[] = R"YTJS((function(){
'use strict';
try{
  if(window.__ytAdblockV10)return;
  Object.defineProperty(window,'__ytAdblockV10',{value:1,configurable:true});
}catch(e){return;}
var KEYS={adPlacements:1,playerAds:1,adSlots:1};
function prune(root){
  try{
    if(!root||typeof root!=='object')return root;
    var seen=new WeakSet(),stack=[root],n=0;
    while(stack.length){
      var o=stack.pop();
      if(!o||typeof o!=='object'||seen.has(o))continue;
      seen.add(o);
      if(++n>300000)break;
      if(Array.isArray(o)){
        for(var i=0;i<o.length;i++)stack.push(o[i]);
        continue;
      }
      for(var k in o){
        try{
          if(KEYS[k])delete o[k];
          else stack.push(o[k]);
        }catch(e){}
      }
    }
  }catch(e){}
  return root;
}
try{
  var origParse=JSON.parse;
  JSON.parse={parse:function(text,reviver){
    return prune(origParse.call(this,text,reviver));
  }}.parse;
}catch(e){}
try{
  if(window.Response&&Response.prototype&&Response.prototype.json){
    var origJson=Response.prototype.json;
    Response.prototype.json={json:function(){
      return origJson.call(this).then(function(v){return prune(v);});
    }}.json;
  }
}catch(e){}
try{
  var stored;
  Object.defineProperty(window,'ytInitialPlayerResponse',{
    configurable:true,enumerable:true,
    get:function(){return stored;},
    set:function(v){stored=prune(v);}
  });
}catch(e){}
})();)YTJS";

bool YtEndsWith(const std::string& value, const std::string& suffix) {
  return value.size() > suffix.size() &&
         value.compare(value.size() - suffix.size(), suffix.size(), suffix) == 0;
}

bool YtIsYouTubeHost(const std::string& host) {
  return host == "youtube.com" || host == "youtu.be" ||
         host == "youtube-nocookie.com" ||
         YtEndsWith(host, ".youtube.com") ||
         YtEndsWith(host, ".youtube-nocookie.com");
}

// Empty return = injection disabled ("off"). See apply_stage4.py
// header for the --yt-adblock-script value contract.
std::string YtAdblockScript() {
  const std::string value =
      base::CommandLine::ForCurrentProcess()->GetSwitchValueASCII(
          "yt-adblock-script");
  if (value.empty()) {
    return kYtAdblockBuiltinScript;
  }
  if (value == "off") {
    return std::string();
  }
  if (value.size() > 256 * 1024) {
    return kYtAdblockBuiltinScript;
  }
  const std::string kBase64Prefix = "base64:";
  if (value.compare(0, kBase64Prefix.size(), kBase64Prefix) == 0) {
    std::string decoded;
    if (base::Base64Decode(value.substr(kBase64Prefix.size()), &decoded) &&
        !decoded.empty()) {
      return decoded;
    }
    return kYtAdblockBuiltinScript;
  }
  return value;
}

}  // namespace

void ShellContentRendererClient::RunScriptsAtDocumentStart(
    RenderFrame* render_frame) {
  if (!render_frame || !render_frame->GetWebFrame()) {
    return;
  }
  blink::WebDocument document = render_frame->GetWebFrame()->GetDocument();
  if (document.IsNull()) {
    return;
  }
  const GURL url(document.Url());
  if (!url.is_valid() || !(url.SchemeIs("https") || url.SchemeIs("http")) ||
      !YtIsYouTubeHost(std::string(url.host()))) {
    return;
  }
  const std::string script = YtAdblockScript();
  if (script.empty()) {
    return;
  }
  // Main-world execution; the frame may be invalidated by the script,
  // so nothing may touch render_frame after this call.
  render_frame->GetWebFrame()->ExecuteScript(
      blink::WebScriptSource(blink::WebString::__FROM_UTF8__(script)));
}

'''

r = current(rcc)
if MARK in r:
    print("renderer cc already applied")
else:
    if "RunScriptsAtDocumentStart" in r:
        fail("shell_content_renderer_client.cc already defines "
             "RunScriptsAtDocumentStart without our marker; refusing to "
             "stack a second definition")
    ctor = re.compile(
        r'(?m)^(ShellContentRendererClient::ShellContentRendererClient\s*\([^)]*\)\s*(?::[^{]*)?\{)')
    m = ctor.search(r)
    if not m:
        fail("ShellContentRendererClient constructor anchor not found in "
             "shell_content_renderer_client.cc")
    block = CPP_BLOCK.replace("__FROM_UTF8__", from_utf8)
    r = r[:m.start()] + block.lstrip("\n") + r[m.start():]
    missing = [inc for inc in RENDERER_INCLUDES
               if f'#include "{inc}"' not in r]
    if missing or "#include <string>" not in r:
        add = ("" if "#include <string>" in r
               else f"#include <string>  // {MARK}\n")
        add += "".join(f'#include "{inc}"  // {MARK}\n' for inc in missing)
        r, n = re.subn(r'(#include "[^"]+"\n)', r'\1' + add, r, count=1)
        if n == 0:
            fail("no #include line to anchor renderer includes")
    stage(rcc, r)
    print(f"renderer cc patched (WebString::{from_utf8})")

# ---- Write everything, only after all validation passed ----
for path, text in pending.items():
    if path.read_text(errors="ignore") != text:
        path.write_text(text)
        print(f"patched {path.relative_to(ROOT)}")
print("YT_STAGE4_V10 applied")
