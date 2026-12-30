#!/usr/bin/env python3
import sqlite3
c = sqlite3.connect("/config/db/bazarr.db")
for row in c.execute("SELECT name FROM sqlite_master WHERE type='table'"):
    t = row[0]
    try:
        cols = [r[1] for r in c.execute(f"PRAGMA table_info({t})")]
        if "key" in cols and "value" in cols:
            for k, v in c.execute(f"SELECT key, value FROM {t} WHERE key LIKE '%api%'"):
                print(t, k, v)
    except Exception:
        pass