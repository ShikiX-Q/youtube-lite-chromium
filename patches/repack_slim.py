#!/usr/bin/env python3
"""Repack APK slim, correctly:
- resources.arsc ZIP_STORED (Android 11+ install requirement)
- .so deflate (needs extractNativeLibs=true; binary-patch manifest here)
- drop libtest_trace_processor + old signatures
Usage: repack_slim.py in.apk out.apk  (then zipalign + apksigner in CI)
"""
import os, struct, sys, zipfile

def patch_manifest(data: bytes) -> bytes:
    data = bytearray(data)
    off, strings, resmap = 8, [], []
    while off < len(data):
        typ, hsize, size = struct.unpack_from('<HHI', data, off)
        if typ == 0x0001:
            count, sc, flags, strstart, ss = struct.unpack_from('<IIIII', data, off + 8)
            offsets = [struct.unpack_from('<I', data, off + hsize + i * 4)[0] for i in range(count)]
            base = off + strstart
            for o in offsets:
                p = base + o
                l = struct.unpack_from('<H', data, p)[0]; p += 2
                if l & 0x8000:
                    l = ((l & 0x7fff) << 16) | struct.unpack_from('<H', data, p)[0]; p += 2
                strings.append(data[p:p + l * 2].decode('utf-16-le'))
        elif typ == 0x0180:
            resmap = [struct.unpack_from('<I', data, off + hsize + i * 4)[0]
                      for i in range((size - hsize) // 4)]
        elif typ == 0x0102:
            ns, name, astart, asize, acount = struct.unpack_from('<IIHHH', data, off + 16)
            for i in range(acount):
                aoff = off + 16 + astart + i * asize
                ans, aname, raw = struct.unpack_from('<III', data, aoff)
                rid = resmap[aname] if aname < len(resmap) else 0
                if rid == 0x010104ea:  # extractNativeLibs
                    struct.pack_into('<I', data, aoff + 16, 0xffffffff)
                    print("manifest extractNativeLibs=true (binary patch)")
        if size == 0:
            break
        off += size
    return bytes(data)

src, out = sys.argv[1], sys.argv[2]
zin = zipfile.ZipFile(src)
kept = dropped = 0
with zipfile.ZipFile(out, "w") as z:
    for i in zin.infolist():
        n = i.filename
        if "libtest_trace_processor" in n:
            dropped += 1; continue
        if n.startswith("META-INF/") and n.rsplit(".", 1)[-1] in ("SF", "RSA", "DSA", "MF"):
            dropped += 1; continue
        data = zin.read(n)
        if n == "AndroidManifest.xml":
            data = patch_manifest(data)
        if n == "resources.arsc":
            z.writestr(n, data, compress_type=zipfile.ZIP_STORED)
        else:
            z.writestr(n, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
        kept += 1
print(f"kept={kept} dropped={dropped} size={os.path.getsize(out)/1e6:.1f}MB")
