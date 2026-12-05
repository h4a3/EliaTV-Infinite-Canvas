# -*- coding: utf-8 -*-
"""检查 exe 里的图标资源是否自洽（GROUP_ICON ↔ RT_ICON 一一对应）。

用户 2026-10-25 反馈过两个现象：
  「在文件夹显示异常纯白色」「桌面快捷方式只显示半个图标」
两者都指向 **RT_GROUP_ICON 的尺寸表与实际 RT_ICON 资源对不上**
（rcedit 写不进去 PNG 条目时就会这样）。
"""
import struct
import sys


def load(path):
    data = open(path, "rb").read()
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    nsec = struct.unpack_from("<H", data, pe + 6)[0]
    opt = struct.unpack_from("<H", data, pe + 20)[0]
    so = pe + 24 + opt
    secs = []
    for i in range(nsec):
        o = so + i * 40
        va, vs, ra, rs = struct.unpack_from("<IIII", data, o + 8)
        secs.append((va, vs, ra, rs))

    def r2o(rva):
        for va, vs, ra, rs in secs:
            if va <= rva < va + max(vs, rs):
                return ra + (rva - va)
        return None

    res_rva, _ = struct.unpack_from("<II", data, pe + 24 + 112 + 2 * 8)
    base = r2o(res_rva)

    def entries(off):
        named, ids = struct.unpack_from("<HH", data, off + 12)
        out = []
        for i in range(named + ids):
            eid, eo = struct.unpack_from("<II", data, off + 16 + i * 8)
            out.append((eid, eo))
        return out

    leaves = []

    def walk(off, path_ids, depth=0):
        if depth > 4:
            return
        for eid, eo in entries(off):
            if eo & 0x80000000:
                walk(base + (eo & 0x7FFFFFFF), path_ids + [eid], depth + 1)
            else:
                d = base + eo
                if d + 16 > len(data):
                    continue
                rva, size, _cp, _r = struct.unpack_from("<IIII", data, d)
                o = r2o(rva)
                if o is None or o + size > len(data):
                    continue
                leaves.append((path_ids + [eid], o, size))

    walk(base, [])
    return data, leaves


def main(path):
    data, leaves = load(path)
    icons = {p[-1]: (o, s) for p, o, s in leaves if len(p) >= 2 and p[1] == 3}
    groups = [(p, o, s) for p, o, s in leaves if len(p) >= 1 and p[0] == 14]
    print(f"RT_ICON 资源: {len(icons)} 个 | RT_GROUP_ICON: {len(groups)} 个")

    ok = True
    for _p, o, _s in groups:
        _res, _typ, cnt = struct.unpack_from("<HHH", data, o)
        print(f"  GROUP 条目数: {cnt}")
        for i in range(cnt):
            w, h, _cc, _rr, _pl, _bc, size, icon_id = struct.unpack_from(
                "<BBBBHHIH", data, o + 6 + i * 14)
            label = f"{w or 256}x{h or 256}"
            if icon_id not in icons:
                print(f"    ✗ {label}: 指向不存在的 RT_ICON id={icon_id}")
                ok = False
                continue
            io_, isz = icons[icon_id]
            blob = data[io_:io_ + isz]
            kind = "PNG" if blob[:8] == b"\x89PNG\r\n\x1a\n" else "BMP"
            real = ""
            if kind == "BMP":
                bw, bh, _pl, bpp = struct.unpack_from("<iiHH", blob, 0)
                real = f"实际 {bw}x{bh // 2} {bpp}bpp"
            else:
                pw, ph = struct.unpack_from(">II", blob, 16)
                real = f"实际 {pw}x{ph}"
            match = "✅" if isz == size else "⚠️大小不符"
            print(f"    {match} {label}: {kind} {isz}B  {real}  (GROUP声明 {size}B)")
            if isz != size:
                ok = False
    print("\n结论:", "✅ GROUP_ICON 与 RT_ICON 完全对应" if ok else "❌ 存在不匹配（Windows 会显示错乱）")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1
                  else "desktop/release/win-unpacked/EliaTV.exe"))
