"""ยอดยกมา — ยอดที่คลังย่อยมีอยู่ก่อนเริ่มบันทึกในระบบ (ADR 0005)

HOSxP ไม่ได้เก็บยอดยกมาไว้ในตารางใดที่ค้นเจอ จึงคิดครั้งเดียวจากไฟล์ export คลังย่อยของ HOSxP:
    ยอดยกมา = ยอดรับ (ในไฟล์) − เบิกเข้า − รับเข้าอื่น (ที่ฐานข้อมูลบันทึกไว้ ณ ตอนนั้น, sql/05)
แล้วเก็บใน SQLite ของแอป (ไม่เขียนลง HOSxP) และส่งเข้า sql/01–03 ทุกครั้งเป็น array พารามิเตอร์
"""
import sqlite3
import time
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal

import appdb

RECEIPT_QUERY = '05_ยอดรับสะสม'
R_ID, R_NAME, R_DRAW, R_OTHER = 'รหัสรายการ', 'ชื่อรายการ', 'เบิกเข้า', 'รับเข้าอื่น'
PARAM_KEYS = ('open_dept', 'open_item', 'open_qty')
EMPTY = dict.fromkeys(PARAM_KEYS)


class OpeningError(ValueError):
    """ไฟล์ใช้ตั้งยอดยกมาไม่ได้ (ข้อความภาษาไทยแสดงผู้ใช้ได้)"""


@dataclass(frozen=True)
class Calibration:
    rows: tuple          # (item_id, ชื่อรายการ, ยอดยกมา) — เฉพาะที่ไม่เป็น 0
    matched: int         # รายการในไฟล์ที่จับคู่กับ stock_item ได้
    unmatched: tuple     # ชื่อในไฟล์ที่ไม่มีใน stock_item
    ambiguous: tuple     # ชื่อที่ซ้ำกันหลาย item_id (ไม่ตั้งยอดให้ เดาไม่ได้)
    negative: tuple      # ยอดรับในไฟล์น้อยกว่าที่บันทึกแล้ว (ไฟล์เก่ากว่าใบเบิกล่าสุด?) — ยังบันทึกตามสูตร

    @property
    def total(self):
        return sum((q for _, _, q in self.rows), Decimal(0))


def calibrate(export_rows, receipt_rows):
    """ไฟล์ export (compare_export.ExportRow) + ผล sql/05 → Calibration (ไม่แตะฐานข้อมูล)

    ไฟล์ที่ไม่มีคอลัมน์ "ยอดรับ" (อ่านได้ 0 ทุกแถว) ถูกปฏิเสธ — ไม่อย่างนั้นจะได้ยอดยกมาติดลบทับยอดเดิมทั้งคลัง"""
    if not any(e.recv for e in export_rows):
        raise OpeningError('ไฟล์นี้ไม่มียอดรับ (คอลัมน์ "ยอดรับ" ว่างหรือไม่มี) — ตั้งยอดยกมาไม่ได้ ใช้ไฟล์ export หน้าจอคลังย่อยของ HOSxP')
    by_name = defaultdict(list)
    for r in receipt_rows:
        by_name[str(r[R_NAME] or '').strip()].append(r)
    seen = defaultdict(int)
    for e in export_rows:
        seen[e.name.strip()] += 1
    rows, unmatched, ambiguous, negative = [], [], [], []
    matched = 0
    for e in export_rows:
        name = e.name.strip()
        candidates = by_name.get(name, [])
        if len(candidates) > 1:                     # ชื่อซ้ำใน stock_item: ใช้ตัวที่เคยรับเข้าถ้ามีตัวเดียว
            received = [c for c in candidates if c[R_DRAW] or c[R_OTHER]]
            candidates = received if len(received) == 1 else candidates
        if not candidates:
            unmatched.append(name)
            continue
        if len(candidates) > 1 or seen[name] > 1:
            ambiguous.append(name)
            continue
        c = candidates[0]
        matched += 1
        qty = Decimal(e.recv) - Decimal(c[R_DRAW] or 0) - Decimal(c[R_OTHER] or 0)
        if qty < 0:
            negative.append(name)
        if qty:
            rows.append((int(c[R_ID]), name, qty))
    return Calibration(tuple(rows), matched, tuple(unmatched), tuple(dict.fromkeys(ambiguous)), tuple(negative))


def summary(cal):
    """ข้อความสรุปผลการตั้งยอดยกมา (manage.py และหน้าเทียบยอด)"""
    lines = [f'ตั้งยอดยกมา {len(cal.rows):,} รายการ (จับคู่ชื่อได้ {cal.matched:,}) รวม {cal.total:,.0f} หน่วย']
    if cal.unmatched:
        lines.append(f'ไม่พบชื่อใน HOSxP {len(cal.unmatched)} รายการ: ' + ', '.join(cal.unmatched[:10]))
    if cal.ambiguous:
        lines.append(f'ชื่อซ้ำ ไม่ตั้งยอดให้ {len(cal.ambiguous)} รายการ: ' + ', '.join(cal.ambiguous[:10]))
    if cal.negative:
        lines.append(f'ยอดยกมาติดลบ {len(cal.negative)} รายการ (ไฟล์อาจเก่ากว่าใบเบิกล่าสุด): ' + ', '.join(cal.negative[:10]))
    return lines


def save(db_path, department_id, calibration, source, login, now=None):
    """แทนยอดยกมาของคลังนี้ทั้งชุด + บันทึกประวัติ (ใคร เมื่อไร ไฟล์ไหน)"""
    conn = appdb.connect(db_path)
    try:
        with conn:
            conn.execute('DELETE FROM opening_stock WHERE department_id = ?', (department_id,))
            conn.executemany('INSERT INTO opening_stock (department_id, item_id, item_name, qty) VALUES (?, ?, ?, ?)',
                             [(department_id, i, n, str(q)) for i, n, q in calibration.rows])
            conn.execute('INSERT INTO opening_stock_log (department_id, source, items, total, set_by, set_at) '
                         'VALUES (?, ?, ?, ?, ?, ?)',
                         (department_id, source, len(calibration.rows), str(calibration.total), login,
                          now if now is not None else time.time()))
    finally:
        conn.close()


def params(db_path):
    """ยอดยกมาทุกคลัง → พารามิเตอร์ open_dept/open_item/open_qty ของ sql/ (ยังไม่เคยตั้ง = NULL)"""
    try:
        conn = appdb.connect(db_path)
        try:
            rows = conn.execute('SELECT department_id, item_id, qty FROM opening_stock '
                                'ORDER BY department_id, item_id').fetchall()
        finally:
            conn.close()
    except sqlite3.Error:                          # ยังไม่สร้างตาราง (เช่น manage.py ก่อนเปิดแอปครั้งแรก)
        return dict(EMPTY)
    if not rows:
        return dict(EMPTY)
    return {'open_dept': [r['department_id'] for r in rows],
            'open_item': [r['item_id'] for r in rows],
            'open_qty': [Decimal(r['qty']) for r in rows]}


def last_set(db_path, department_id):
    """ครั้งล่าสุดที่ตั้งยอดยกมาของคลังนี้ (dict) หรือ None"""
    try:
        conn = appdb.connect(db_path)
        try:
            row = conn.execute('SELECT source, items, total, set_by, set_at FROM opening_stock_log '
                               'WHERE department_id = ? ORDER BY id DESC LIMIT 1', (department_id,)).fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return None
    return dict(row) if row else None
