# -*- coding: utf-8 -*-
"""把 PNG 图标转成**规范**的 BMP 格式 ICO（rcedit 能完整读进去）。

⚠️ 为什么不用 Pillow 的 `save(..., format='ICO', bitmap_format='bmp')`：
   Pillow 写出的 BMP 条目里**只有 BITMAPINFOHEADER + 像素，没有 AND 掩码**，
   但 biHeight 又声明成 2*h（表示含掩码）→ 数据不完整。
   rcedit 读这种条目会：
     · 尺寸解析错乱 → 把 64/128 两条**直接丢掉**（exe 里只剩 16/32/48/256）
     · 把 256 那条转成 PNG
   结果就是用户看到的「文件夹里纯白」「快捷方式只显示半个图标」
   （RT_GROUP_ICON 的尺寸表和实际资源对不上）。

   本实现严格按 ICO 规范来：
     BITMAPINFOHEADER(40B) + 像素(自下而上 BGRA, 32bpp) + AND 掩码(1bpp, 按 alpha 生成)
   并用 Pillow 逐尺寸回读校验。
"""
from __future__ import annotations

import struct
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOGO = ROOT / "assets" / "logo"
SIZES = [256, 128, 64, 48, 32, 16]


def decode_png(path: Path):
    """解 PNG → (w, h, RGBA bytes)。支持 8bit 的 0/2/3/4/6 颜色类型。"""
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "不是 PNG"
    pos, idat = 8, b""
    w = h = bitdepth = colortype = None
    palette, trns = b"", b""
    while pos < len(data):
        (ln,) = struct.unpack_from(">I", data, pos)
        typ = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + ln]
        if typ == b"IHDR":
            w, h, bitdepth, colortype, _c, _f, interlace = struct.unpack(">IIBBBBB", body)
            assert bitdepth == 8, f"只支持 8bit，实际 {bitdepth}"
            assert interlace == 0, "不支持隔行"
        elif typ == b"PLTE":
            palette = body
        elif typ == b"tRNS":
            trns = body
        elif typ == b"IDAT":
            idat += body
        elif typ == b"IEND":
            break
        pos += 12 + ln

    raw = zlib.decompress(idat)
    nch = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[colortype]
    stride = w * nch
    out = bytearray()
    prev = bytearray(stride)
    p = 0
    for _y in range(h):
        f = raw[p]; p += 1
        line = bytearray(raw[p:p + stride]); p += stride
        if f == 1:
            for i in range(nch, stride):
                line[i] = (line[i] + line[i - nch]) & 0xFF
        elif f == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif f == 3:
            for i in range(stride):
                a = line[i - nch] if i >= nch else 0
                line[i] = (line[i] + ((a + prev[i]) >> 1)) & 0xFF
        elif f == 4:
            for i in range(stride):
                a = line[i - nch] if i >= nch else 0
                b = prev[i]
                c = prev[i - nch] if i >= nch else 0
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pr) & 0xFF
        out += line
        prev = line

    rgba = bytearray(w * h * 4)
    for i in range(w * h):
        if colortype == 6:
            rgba[i * 4:i * 4 + 4] = out[i * 4:i * 4 + 4]
        elif colortype == 2:
            rgba[i * 4:i * 4 + 3] = out[i * 3:i * 3 + 3]
            rgba[i * 4 + 3] = 255
        elif colortype == 0:
            v = out[i]
            rgba[i * 4:i * 4 + 4] = bytes((v, v, v, 255))
        elif colortype == 4:
            v = out[i * 2]
            rgba[i * 4:i * 4 + 4] = bytes((v, v, v, out[i * 2 + 1]))
        elif colortype == 3:
            idx = out[i]
            rgba[i * 4:i * 4 + 3] = palette[idx * 3:idx * 3 + 3]
            rgba[i * 4 + 3] = trns[idx] if idx < len(trns) else 255
    return w, h, bytes(rgba)


def dib(w: int, h: int, rgba: bytes) -> bytes:
    """RGBA → ICO 的 DIB：头 + 像素(自下而上 BGRA) + AND 掩码(1bpp, 按 alpha)。"""
    xor = bytearray()
    mask_stride = ((w + 31) // 32) * 4
    and_rows = []
    for y in range(h - 1, -1, -1):          # 自下而上
        row = bytearray()
        base = y * w * 4
        for x in range(w):
            r, g, b, a = rgba[base + x * 4:base + x * 4 + 4]
            row += bytes((b, g, r, a))
        xor += row
        # AND 掩码：alpha < 128 视为透明 → 该位 = 1
        mrow = bytearray(mask_stride)
        for x in range(w):
            if rgba[base + x * 4 + 3] < 128:
                mrow[x // 8] |= 0x80 >> (x % 8)
        and_rows.append(bytes(mrow))
    and_mask = b"".join(and_rows)            # 同样是自下而上

    header = struct.pack("<IiiHHIIiiII",
                         40,                          # biSize
                         w,                           # biWidth
                         h * 2,                       # biHeight（图标格式 = 图像高 + 掩码高）
                         1,                           # biPlanes
                         32,                          # biBitCount
                         0,                           # biCompression = BI_RGB
                         len(xor) + len(and_mask),    # biSizeImage
                         0, 0, 0, 0)
    return header + bytes(xor) + and_mask


def build(srcs, out: Path):
    entries = []
    for p in srcs:
        w, h, rgba = decode_png(p)
        entries.append((w, h, dib(w, h, rgba)))
    header = struct.pack("<HHH", 0, 1, len(entries))
    offset = 6 + 16 * len(entries)
    dirb, body = bytearray(), bytearray()
    for w, h, blob in entries:
        dirb += struct.pack("<BBBBHHII", w % 256, h % 256, 0, 0, 1, 32, len(blob), offset)
        offset += len(blob)
        body += blob
    out.write_bytes(header + bytes(dirb) + bytes(body))
    return entries


def verify(ico: Path):
    """用 Pillow 回读，逐尺寸核对结构与像素。"""
    try:
        from PIL import Image
    except ImportError:
        print("    (没装 Pillow，跳过回读校验)")
        return True
    ok = True
    raw = ico.read_bytes()
    _, _, cnt = struct.unpack_from("<HHH", raw, 0)
    for i in range(cnt):
        w, h, _c, _r, _pl, bc, size, off = struct.unpack_from("<BBBBHHII", raw, 6 + i * 16)
        blob = raw[off:off + size]
        if blob[:8] == b"\x89PNG\r\n\x1a\n":
            print(f"    ✗ {w or 256}: 是 PNG 条目")
            ok = False
            continue
        bw, bh = struct.unpack_from("<ii", blob, 4)
        bpp = struct.unpack_from("<H", blob, 14)[0]
        imgsize = struct.unpack_from("<I", blob, 20)[0]   # biSizeImage 在偏移 20
        mask_stride = ((bw + 31) // 32) * 4
        # 总长 = 40(头) + 像素 + 掩码；biSizeImage **不含** 40 字节头
        expect = 40 + bw * (bh // 2) * 4 + mask_stride * (bh // 2)
        good = (bh == 2 * (h or 256) and bpp == 32
                and imgsize == expect - 40 and size == expect)
        print(f"    {'✅' if good else '✗'} {w or 256}x{h or 256}: BMP biW={bw} biH={bh} "
              f"bpp={bpp} biSizeImage={imgsize} 实长={size} 应长={expect}")
        if not good:
            ok = False
    try:
        im = Image.open(ico)
        for sz in (256, 48, 16):
            im.size = (sz, sz)
            r = im.convert("RGBA")
            alphas = r.getchannel("A").getextrema()
            colors = len(set(r.getdata()))
            print(f"    回读 {sz}px: alpha {alphas} 颜色数 {colors}")
            if colors < 5:
                print(f"    ✗ {sz}px 几乎是纯色")
                ok = False
    except Exception as e:
        print("    Pillow 回读失败:", e)
        ok = False
    return ok


def main():
    srcs = [LOGO / f"elia-{s}.png" for s in SIZES if (LOGO / f"elia-{s}.png").exists()]
    out = LOGO / "elia.ico"
    entries = build(srcs, out)
    print(f"✅ {out} —— {len(entries)} 个尺寸 "
          f"({', '.join(f'{w}x{h}' for w, h, _ in entries)})，{out.stat().st_size} 字节")
    print("   结构校验：")
    if verify(out):
        import shutil
        shutil.copyfile(out, ROOT / "desktop" / "build" / "icon.ico")
        print("   已同步 → desktop/build/icon.ico")
        return 0
    print("   ❌ 校验未通过，不同步")
    return 1


if __name__ == "__main__":
    sys.exit(main())
