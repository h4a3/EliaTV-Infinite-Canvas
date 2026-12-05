# -*- coding: utf-8 -*-
import sqlite3, json, sys
sys.stdout.reconfigure(encoding='utf-8')
conn = sqlite3.connect('file:E:/EliaTV-Infinite-Canvas/data/workbench.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
rows = conn.execute("SELECT id, source_node_id, status, provider_task_id, params, result, error, created_at FROM tasks ORDER BY created_at DESC LIMIT 8").fetchall()
for r in rows:
    d = dict(r)
    print(json.dumps(d, ensure_ascii=False, indent=2, default=str))
    print('---')
