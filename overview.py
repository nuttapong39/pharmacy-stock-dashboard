"""ตัวเลขและกราฟของหน้าภาพรวม — ไม่มี I/O (รับผลที่คำนวณแล้วจาก planning.py / sql/05)

กราฟวาดด้วย SVG ในเทมเพลต (ไม่มีไลบรารีภายนอก ไม่มี inline style — CSP) โมดูลนี้คำนวณแค่สัดส่วน/ตำแหน่ง
"""
from datetime import date
from decimal import Decimal

THAI_MONTHS = ('ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.', 'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.')
RING = 100           # วง r = 15.915 → เส้นรอบวงยาว 100 หน่วย: ความยาวเส้น = เปอร์เซ็นต์ตรง ๆ
START = 25           # stroke-dashoffset 25 = เริ่มที่ตำแหน่ง 12 นาฬิกา


def donut(parts):
    """[(ป้าย, จำนวน, คลาสสี)] → ส่วนของกราฟวง (เฉพาะที่ > 0) พร้อม pct / offset สำหรับ stroke-dasharray"""
    total = sum(n for _, n, _ in parts)
    if not total:
        return []
    segs, used = [], 0.0
    for label, n, cls in parts:
        if not n:
            continue
        pct = round(n * RING / total, 1)
        segs.append({'label': label, 'count': n, 'cls': cls, 'pct': pct, 'offset': round(START - used, 1)})
        used += pct
    if segs:                                       # ปัดเศษแล้วรวมไม่ถึง 100 — เติมส่วนต่างให้ชิ้นสุดท้าย วงจะได้ปิดพอดี
        segs[-1]['pct'] = round(segs[-1]['pct'] + RING - used, 1)
    return segs


def _month_label(year, month):
    return f'{THAI_MONTHS[month - 1]} {(year + 543) % 100:02d}'


def expiry_by_month(rows, today, months=6):
    """lot ใกล้หมดอายุ (sql/05) → แท่ง: หมดแล้ว + รายเดือน months เดือนถัดจากเดือนนี้ (มูลค่ารวม) · None = ดึงไม่ได้"""
    if rows is None:
        return None
    buckets = [{'label': 'หมดแล้ว', 'value': Decimal(0), 'expired': True}]
    keys = []
    y, m = today.year, today.month
    for _ in range(months):
        m += 1
        if m > 12:
            y, m = y + 1, 1
        keys.append((y, m))
        buckets.append({'label': _month_label(y, m), 'value': Decimal(0), 'expired': False})
    current = (today.year, today.month)
    for r in rows:
        exp, value = r.get('วันหมดอายุ'), Decimal(r.get('มูลค่า') or 0)
        if not isinstance(exp, date):
            continue
        if (r.get('เหลือ (วัน)') or 0) < 0:
            buckets[0]['value'] += value
        elif (exp.year, exp.month) == current:     # หมดอายุภายในเดือนนี้ — นับรวมกับเดือนหน้า (ยังไม่หมด แต่ด่วนที่สุด)
            buckets[1]['value'] += value
        elif (exp.year, exp.month) in keys:
            buckets[1 + keys.index((exp.year, exp.month))]['value'] += value
    top = max((b['value'] for b in buckets), default=0)
    for b in buckets:
        b['pct'] = round(float(b['value']) * 100 / float(top), 1) if top else 0
    return buckets
