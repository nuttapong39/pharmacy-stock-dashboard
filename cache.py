"""แคชผล query ต่อชุด — ลดภาระ Slave .119 ให้คงที่ไม่ว่ามีกี่จอ (single-flight)

- ข้อมูลสดภายใน ttl วินาที → ตอบจากแคช
- หมดอายุ → คนแรกที่มาถามไปที่ DB คนอื่นรอผลเดียวกัน (ไม่ยิงซ้ำ)
- DB ล่ม แต่มีข้อมูลเก่า → ตอบข้อมูลเก่าพร้อมธง stale/error และพักการลองใหม่ retry_after วินาที
"""
import threading
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class Result:
    rows: list
    fetched_at: float          # epoch วินาที
    stale: bool = False
    error: 'str | None' = None


class _Entry:
    __slots__ = ('rows', 'fetched_at', 'failed_until', 'error')

    def __init__(self):
        self.rows = None
        self.fetched_at = 0.0
        self.failed_until = 0.0
        self.error = None


class QueryCache:
    def __init__(self, ttl, retry_after=30, clock=time.time):
        self.ttl = ttl
        self.retry_after = retry_after
        self._clock = clock
        self._guard = threading.Lock()
        self._entries = {}
        self._locks = {}

    def get(self, key, loader):
        with self._guard:
            entry = self._entries.setdefault(key, _Entry())
            lock = self._locks.setdefault(key, threading.Lock())

        fresh = self._fresh(entry)
        if fresh:
            return fresh
        with lock:
            fresh = self._fresh(entry)            # คนอื่นอาจโหลดเสร็จระหว่างรอ lock
            if fresh:
                return fresh
            now = self._clock()
            if entry.rows is not None and now < entry.failed_until:
                return Result(entry.rows, entry.fetched_at, stale=True, error=entry.error)
            try:
                rows = loader()
            except Exception as exc:
                if entry.rows is None:
                    raise
                entry.failed_until = now + self.retry_after
                entry.error = str(exc)
                return Result(entry.rows, entry.fetched_at, stale=True, error=entry.error)
            entry.rows, entry.fetched_at = rows, self._clock()
            entry.failed_until, entry.error = 0.0, None
            return Result(rows, entry.fetched_at)

    def put(self, key, rows):
        """บันทึกค่าที่รู้อยู่แล้ว (เช่น เพิ่ง login ผ่าน) โดยไม่ต้องถามต้นทางอีกรอบ"""
        with self._guard:
            entry = self._entries.setdefault(key, _Entry())
            self._locks.setdefault(key, threading.Lock())
        entry.rows, entry.fetched_at = rows, self._clock()
        entry.failed_until, entry.error = 0.0, None

    def _fresh(self, entry):
        if entry.rows is not None and self._clock() - entry.fetched_at < self.ttl:
            return Result(entry.rows, entry.fetched_at)
        return None

    def invalidate(self):
        with self._guard:
            self._entries.clear()
