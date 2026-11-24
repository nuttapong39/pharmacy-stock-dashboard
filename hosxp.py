"""ทางเดียวที่แอปคุยกับ HOSxP — อ่านอย่างเดียว (ADR 0001)

ป้องกัน 3 ชั้น: (1) role dash_ro ใน DB มีแค่ SELECT  (2) ทุก session ตั้ง read_only + statement_timeout
(3) fetch() ปฏิเสธทุกอย่างที่ไม่ใช่ SELECT/WITH ก่อนส่งออกไป
"""
import re
import threading

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

_COMMENT = re.compile(r'--[^\n]*')
_START = re.compile(r'^\s*(WITH|SELECT)\b', re.I)
# คำสั่งที่ไม่ควรโผล่ใน query อ่านอย่างเดียว (ตรวจเป็นคำเต็ม ไม่ตรวจในสตริง/ชื่อคอลัมน์)
_FORBIDDEN = re.compile(r'\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|TRUNCATE|GRANT|REVOKE|COPY|CALL|DO|VACUUM)\b', re.I)


class HosxpError(RuntimeError):
    """ถาม HOSxP ไม่ได้ (ต่อไม่ติด/timeout/SQL ผิด) — ผู้เรียกแสดงข้อความ ไม่ใช่ 500"""


class ReadOnlyViolation(HosxpError):
    pass


def assert_select_only(sql):
    code = _COMMENT.sub('', sql)
    if not _START.match(code):
        raise ReadOnlyViolation('อนุญาตเฉพาะคำสั่ง SELECT/WITH เท่านั้น')
    # ตัดข้อความในเครื่องหมาย ' ' ก่อนตรวจคำต้องห้าม (เช่น 'ต่ำกว่า Min' / 'DD/MM/YYYY')
    stripped = re.sub(r"'(?:[^']|'')*'", "''", code)
    stripped = re.sub(r'"(?:[^"]|"")*"', '""', stripped)
    bad = _FORBIDDEN.search(stripped)
    if bad:
        raise ReadOnlyViolation(f'พบคำสั่งที่ไม่อนุญาต: {bad.group(1).upper()}')


class Hosxp:
    def __init__(self, settings, pool=None):
        self._settings = settings
        self._pool = pool
        self._lock = threading.Lock()

    def _get_pool(self):
        if self._pool is None:
            with self._lock:
                if self._pool is None:
                    s = self._settings
                    options = (f'-c default_transaction_read_only=on '
                               f'-c statement_timeout={int(s.hosxp_query_timeout_ms)} '
                               f'-c application_name=pharmacy-stock-dashboard')
                    pool = ConnectionPool(
                        kwargs={**s.hosxp_conninfo(), 'options': options, 'row_factory': dict_row},
                        configure=self._configure, min_size=1, max_size=4,
                        check=ConnectionPool.check_connection, open=False, name='hosxp')
                    pool.open()
                    self._pool = pool
        return self._pool

    @staticmethod
    def _configure(conn):
        conn.read_only = True
        conn.commit()

    def fetch(self, sql, params=None):
        """รัน SELECT แล้วคืน list ของ dict (คอลัมน์ตามชื่อ alias ใน SQL)"""
        assert_select_only(sql)
        try:
            with self._get_pool().connection(timeout=8) as conn:
                with conn.cursor() as cur:
                    cur.execute(sql, params or {})
                    rows = cur.fetchall()
                conn.rollback()
                return rows
        except ReadOnlyViolation:
            raise
        except Exception as exc:           # ต่อไม่ติด / timeout / SQL ผิด → ข้อความเดียว ไม่รั่วรายละเอียด
            raise HosxpError(f'ถาม HOSxP ไม่ได้: {type(exc).__name__}') from exc

    def status(self):
        """ใช้ใน manage.py check-hosxp"""
        rows = self.fetch("SELECT current_setting('transaction_read_only') AS read_only, "
                          "pg_is_in_recovery() AS is_replica, version() AS version, "
                          "current_user AS db_user, now() AS server_time")
        return rows[0]

    def close(self):
        if self._pool is not None:
            self._pool.close()
