"""SQLite ของแอปเอง — แอปไม่เขียนอะไรลง HOSxP (ADR 0001)

เก็บ: นับรหัสผิดต่อ IP · ค่ามาตรฐานการวางแผนเบิก + ประวัติ · สิทธิ์ผู้ใช้ + ประวัติ (ADR 0004) · ยอดยกมา (ADR 0005)
"""
import sqlite3
from pathlib import Path


def connect(path):
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


SCHEMA = (
    """CREATE TABLE IF NOT EXISTS login_attempts (
           ip           TEXT PRIMARY KEY,
           failures     INTEGER NOT NULL,
           locked_until REAL    NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS app_settings (
           key        TEXT PRIMARY KEY,
           value      TEXT NOT NULL,
           updated_by TEXT NOT NULL,
           updated_at REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS settings_history (
           id         INTEGER PRIMARY KEY AUTOINCREMENT,
           key        TEXT NOT NULL,
           old_value  TEXT,
           new_value  TEXT NOT NULL,
           changed_by TEXT NOT NULL,
           changed_at REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS user_roles (
           login      TEXT PRIMARY KEY,
           role       TEXT NOT NULL,
           name       TEXT,
           granted_by TEXT NOT NULL,
           granted_at REAL NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS role_history (
           id         INTEGER PRIMARY KEY AUTOINCREMENT,
           login      TEXT NOT NULL,
           old_role   TEXT,
           new_role   TEXT,
           changed_by TEXT NOT NULL,
           changed_at REAL NOT NULL)""",
    # ยอดยกมาของคลังย่อย (ADR 0005) — qty เก็บเป็นข้อความเพื่อไม่ให้ทศนิยมเพี้ยน
    """CREATE TABLE IF NOT EXISTS opening_stock (
           department_id INTEGER NOT NULL,
           item_id       INTEGER NOT NULL,
           item_name     TEXT    NOT NULL,
           qty           TEXT    NOT NULL,
           PRIMARY KEY (department_id, item_id))""",
    """CREATE TABLE IF NOT EXISTS opening_stock_log (
           id            INTEGER PRIMARY KEY AUTOINCREMENT,
           department_id INTEGER NOT NULL,
           source        TEXT    NOT NULL,
           items         INTEGER NOT NULL,
           total         TEXT    NOT NULL,
           set_by        TEXT    NOT NULL,
           set_at        REAL    NOT NULL)""",
)


def init(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    try:
        conn.execute('PRAGMA journal_mode=WAL')
        for statement in SCHEMA:
            conn.execute(statement)
        conn.commit()
    finally:
        conn.close()
