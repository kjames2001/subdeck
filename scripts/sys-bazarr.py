#!/usr/bin/env python3
import sqlite3
c = sqlite3.connect("/config/db/bazarr.db")
print("system:", [r for r in c.execute("SELECT * FROM system")])
print("movies cols:", [r[1] for r in c.execute("PRAGMA table_info(table_movies)")])
print("episodes cols:", [r[1] for r in c.execute("PRAGMA table_info(table_episodes)")][:12])