"""把已有节点的 width/height 迁移到 LibTV 实测尺寸。

默认 dry-run：只报告会改什么，不写库。加 --apply 才真正执行。
用法：
    .venv/Scripts/python.exe tools/migrate_node_size.py           # 预览
    .venv/Scripts/python.exe tools/migrate_node_size.py --apply   # 执行
"""
import sys, sqlite3, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "workbench.db"

# 目标尺寸：以 LibTV 实测（348.67 / 620.67）为基准下调约 8% 后采用
TARGET = {
    "text":   (320, 320),
    "script": (320, 320),
    "audio":  (320, 320),
    "image":  (580, 320),
    "video":  (580, 320),
}
TOL = 1.0


def main() -> int:
    apply = "--apply" in sys.argv
    if not DB.exists():
        print("找不到数据库:", DB); return 1
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    rows = con.execute("SELECT id, type, width, height FROM nodes").fetchall()
    changes = []
    for r in rows:
        t = r["type"]
        if t not in TARGET:
            continue
        w, h = TARGET[t]
        cw, ch = r["width"], r["height"]
        if abs((cw if cw is not None else w) - w) > TOL or abs((ch if ch is not None else h) - h) > TOL:
            changes.append((r["id"], t, cw, ch, w, h))
    print(f"扫描 {len(rows)} 个节点，需调整 {len(changes)} 个\n")
    for nid, t, cw, ch, w, h in changes[:40]:
        print(f"  {nid:16} {t:7} {str(cw):>8} × {str(ch):<8} → {w} × {h}")
    if len(changes) > 40:
        print(f"  … 还有 {len(changes) - 40} 个")
    if not changes:
        print("无需调整。"); return 0
    if not apply:
        print("\n[dry-run] 未写入任何数据。确认无误后加 --apply 执行。")
        return 0
    for nid, t, cw, ch, w, h in changes:
        con.execute("UPDATE nodes SET width=?, height=? WHERE id=?", (w, h, nid))
    con.commit()
    # 读回复核
    bad = 0
    for nid, t, cw, ch, w, h in changes:
        row = con.execute("SELECT width, height FROM nodes WHERE id=?", (nid,)).fetchone()
        if row is None or abs(row["width"] - w) > 0.01 or abs(row["height"] - h) > 0.01:
            bad += 1
    print(f"\n已写入 {len(changes)} 个节点；读回复核失败 {bad} 个。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
