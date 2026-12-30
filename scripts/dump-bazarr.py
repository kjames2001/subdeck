#!/usr/bin/env python3
import sqlite3
c = sqlite3.connect("/config/db/bazarr.db")
print([r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")])
for t in ["settings", "config"]:
    try:
        print(t, [r for r in c.execute(f"SELECT * FROM {t} LIMIT 8")])
    except Exception as e:
        print(t, "ERR", e)