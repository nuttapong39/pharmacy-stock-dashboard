"""SQLite ของแอปเอง (นับรหัสผิดต่อ IP) — แอปไม่เขียนอะไรลง HOSxP (ADR 0001)"""
import sqlite3
from pathlib import Path


def connect(path):
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    try:
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute("""CREATE TABLE IF NOT EXISTS login_attempts (
                            ip           TEXT PRIMARY KEY,
                            failures     INTEGER NOT NULL,
                            locked_until REAL    NOT NULL)""")
        conn.commit()
    finally:
        conn.close()
