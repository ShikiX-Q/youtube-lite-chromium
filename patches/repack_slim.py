#!/usr/bin/env python3
import os, sys, zipfile
src, out = sys.argv[1], sys.argv[2]
zin = zipfile.ZipFile(src)
kept = dropped = 0
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for i in zin.infolist():
        n = i.filename
        if "libtest_trace_processor" in n:
            dropped += 1; continue
        if n.startswith("META-INF/") and n.rsplit(".", 1)[-1] in ("SF", "RSA", "DSA", "MF"):
            dropped += 1; continue
        z.writestr(n, zin.read(n)); kept += 1
print(f"kept={kept} dropped={dropped} size={os.path.getsize(out)/1e6:.1f}MB")
