"""ตัวเลข/กราฟของหน้าภาพรวม (overview.py) — ไม่ต่อฐานข้อมูล"""
from datetime import date
from decimal import Decimal

import overview


def test_donut_segments_start_at_the_top_and_cover_the_whole_ring():
    segs = overview.donut([('หมด', 6, 'out'), ('เพียงพอ', 135, 'ok'), ('ไม่มีการใช้', 0, 'idle'), ('เกินคลัง', 59, 'over')])
    assert [s['label'] for s in segs] == ['หมด', 'เพียงพอ', 'เกินคลัง']              # สถานะที่เป็น 0 ไม่วาด
    assert [s['pct'] for s in segs] == [3.0, 67.5, 29.5]
    assert segs[0]['offset'] == 25                                                  # เริ่มที่ 12 นาฬิกา (วง r=15.915 ยาว 100)
    assert segs[1]['offset'] == 22.0 and segs[2]['offset'] == -45.5
    assert sum(s['pct'] for s in segs) == 100


def test_donut_of_nothing_is_empty():
    assert overview.donut([('หมด', 0, 'out')]) == []


def lot(expire, value, days_left=None):
    return {'วันหมดอายุ': expire, 'มูลค่า': Decimal(value), 'เหลือ (วัน)': days_left if days_left is not None else 1}


def test_expiry_value_by_month_puts_expired_lots_first_then_this_month_onwards():
    today = date(2026, 11, 30)
    rows = [lot(date(2026, 11, 16), '6757.92', -14), lot(date(2026, 11, 19), '10582.38', -11),
            lot(date(2026, 12, 13), '481.65'), lot(date(2026, 12, 24), '90'), lot(date(2027, 2, 1), '100'),
            lot(date(2027, 9, 1), '999')]                                              # เกิน 6 เดือน → ไม่นับ
    bars = overview.expiry_by_month(rows, today, months=6)
    assert [b['label'] for b in bars] == ['หมดแล้ว', 'พ.ย. 69', 'ธ.ค. 69', 'ม.ค. 70', 'ก.พ. 70', 'มี.ค. 70', 'เม.ย. 70']
    assert [b['value'] for b in bars] == [Decimal('17340.30'), 0, Decimal('571.65'), 0, Decimal(100), 0, 0]
    assert bars[0]['expired'] and not bars[1]['expired']
    assert bars[0]['pct'] == 100.0 and bars[1]['pct'] == 0


def test_expiry_by_month_without_data():
    assert overview.expiry_by_month(None, date(2026, 11, 30)) is None
    bars = overview.expiry_by_month([], date(2026, 11, 30), months=2)
    assert [b['value'] for b in bars] == [0, 0, 0] and all(b['pct'] == 0 for b in bars)
