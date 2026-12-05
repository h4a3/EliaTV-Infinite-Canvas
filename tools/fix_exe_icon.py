# -*- coding: utf-8 -*-
"""修正 exe 里 RT_GROUP_ICON 的 size 字段（rcedit 的 bug）。

⚠️ 背景（用户 2026-10-25 反馈「文件夹里图标纯白」「快捷方式只显示半个图标」）：
   rcedit 往 exe 写图标时，对 **≥128 的尺寸**会把 GROUP_ICON 条目里的
   size 字段算错（实测 128 写成 2088、256 写成 8232，实际分别是 67624 / 270376）。
   Windows 读资源时按这个 size 截断 → 图标显示成半张 / 纯白。

实测规律（tools 里跑过对照实验）：
    16 / 32 / 48 / 64  → rcedit 写的 size ✅ 正确
    128 / 256           → ❌ 错误

本脚本在 rcedit 之后运行，把 GROUP_ICON 每个条目的 size 改成对应
RT_ICON 资源的真实字节数。

用法：python tools/fix_exe_icon.py <exe路径>
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

import pefile


def main(path: str) -> int:
    exe = Path(path)
    data = bytearray(exe.read_bytes())
    pe = pefile.PE(data=bytes(data))
    img = pe.get_memory_mapped_image()

    # RT_ICON：id → 实际字节数
    icons: dict[int, int] = {}
    for e in pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if e.id == 3:
            for e2 in e.directory.entries:
                for e3 in e2.directory.entries:
                    d = e3.data.struct
                    icons[e2.id] = d.Size

    fixed = 0
    for e in pe.DIRECTORY_ENTRY_RESOURCE.entries:
        if e.id != 14:                     # RT_GROUP_ICON
            continue
        for e2 in e.directory.entries:
            for e3 in e2.directory.entries:
                d = e3.data.struct
                rva = d.OffsetToData
                off = pe.get_offset_from_rva(rva)
                _res, _typ, cnt = struct.unpack_from("<HHH", data, off)
                for i in range(cnt):
                    base = off + 6 + i * 14
                    w, h, _c, _r, _p, _b, size, icon_id = struct.unpack_from(
                        "<BBBBHHIH", data, base)
                    real = icons.get(icon_id)
                    if real is None:
                        print(f"  ✗ {w or 256}x{h or 256}: 指向不存在的 RT_ICON id={icon_id}")
                        continue
                    if size != real:
                        struct.pack_into("<I", data, base + 8, real)
                        fixed += 1
                        print(f"  🔧 {w or 256}x{h or 256}: size {size} → {real}")
                    else:
                        print(f"  ✅ {w or 256}x{h or 256}: size {size} 已正确")
    if fixed:
        exe.write_bytes(bytes(data))
        print(f"✅ 已修正 {fixed} 处，写回 {exe}")
    else:
        print("✅ 无需修正")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1
                  else "desktop/release/win-unpacked/EliaTV.exe"))
