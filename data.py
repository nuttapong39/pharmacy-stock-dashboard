"""ข้อมูลของหน้าเว็บ: รัน SQL ผ่านแคช แล้วสรุปเป็นการ์ด/รายการเร่งด่วน

ชื่อคอลัมน์ภาษาไทยด้านล่างต้องตรงกับ alias ของ SELECT สุดท้ายในไฟล์ sql/02 และ sql/01
(ถ้าแก้ชื่อคอลัมน์ใน SQL ต้องแก้ที่นี่ด้วย — tests/test_sql_contract.py ตรวจให้)
"""
from decimal import Decimal

PLAN_QUERY = '02_คำนวณอัตราการใช้'
STOCK_QUERY = '01_THOSxPInventoryStockDepartmentI'

# 02 — วางแผนเบิก
C_NAME = 'ชื่อรายการ'
C_UNIT = 'หน่วย'
C_TYPE = 'ชนิด'
C_STATUS = 'สถานะสต็อก'
C_LEFT = 'ยอดคงเหลือปัจจุบัน'
C_PENDING = 'ยอดค้างเบิก'
C_AVG_MONTH = 'ใช้เฉลี่ย/เดือน'
C_MAX = 'Max stock'
C_MIN = 'Min stock'
C_NEED = 'ควรเบิกเพิ่ม (หน่วย)'
C_NEED_PACK = 'ควรเบิกเพิ่ม (ปัดบรรจุ)'
C_PACK = 'หน่วยบรรจุ'
C_MONTHS_LEFT = 'ใช้ได้อีก (เดือน)'
C_USED = 'ยอดใช้ 90 วัน'
C_DATA_DAYS = 'จำนวนวันที่มีข้อมูล'
C_NOTE = 'หมายเหตุ'
C_VALUE = 'มูลค่าคงเหลือ'

PLAN_COLUMNS = (C_NAME, C_UNIT, C_TYPE, C_STATUS, C_LEFT, C_PENDING, C_AVG_MONTH, C_MIN, C_MAX,
                C_NEED, C_NEED_PACK, C_PACK, C_MONTHS_LEFT, C_USED, C_DATA_DAYS, C_NOTE, C_VALUE)
# 01 — ยอดคงเหลือแบบหน้าจอ HOSxP
STOCK_COLUMNS = ('ชื่อรายการ', 'หน่วย', 'ชนิด', 'ยอดรับ', 'ยอดคงเหลือ',
                 'มูลค่า', 'ยอดค้างเบิก', 'ใช้ได้อีก (เดือน)', 'Max', 'Min', 'อัตราการใช้ (90 วัน)', 'เฉลี่ยต่อเดือน')

STATUS_ORDER = ('หมด', 'ต่ำกว่า Min', 'ใกล้ Min', 'เพียงพอ', 'เกิน Max', 'ไม่มีการใช้')
STATUS_CLASS = {'หมด': 'out', 'ต่ำกว่า Min': 'low', 'ใกล้ Min': 'near',
                'เพียงพอ': 'ok', 'เกิน Max': 'over', 'ไม่มีการใช้': 'idle'}
URGENT = ('หมด', 'ต่ำกว่า Min', 'ใกล้ Min')


def _num(v):
    return v if isinstance(v, (int, float, Decimal)) else Decimal(0)


def data_days(plan_rows, default):
    """จำนวนวันที่มีข้อมูลการจ่ายจริง = ค่ามากสุดที่ SQL รายงาน (หลายคลังย่อยอาจเริ่มไม่พร้อมกัน) ไม่มีแถว → default"""
    days = [int(r[C_DATA_DAYS]) for r in plan_rows if isinstance(r.get(C_DATA_DAYS), (int, float, Decimal))]
    return max(days) if days else default


def summarize(plan_rows, urgent_limit=12):
    counts = {s: 0 for s in STATUS_ORDER}
    total_value = Decimal(0)
    need_items = 0
    negative = 0
    for r in plan_rows:
        status = r.get(C_STATUS)
        if status in counts:
            counts[status] += 1
        total_value += Decimal(str(_num(r.get(C_VALUE))))
        if _num(r.get(C_NEED_PACK)) > 0:
            need_items += 1
        if 'ยอดติดลบ' in (r.get(C_NOTE) or ''):
            negative += 1
    urgent = [r for r in plan_rows if r.get(C_STATUS) in URGENT]          # SQL เรียงตามความเร่งด่วนอยู่แล้ว
    return {
        'total_items': len(plan_rows),
        'counts': counts,
        'status_class': STATUS_CLASS,
        'total_value': total_value,
        'need_items': need_items,
        'negative_items': negative,
        'urgent': urgent[:urgent_limit],
        'urgent_total': len(urgent),
    }


class Data:
    """รัน query ผ่านแคช — จำนวนครั้งที่ถาม HOSxP คงที่ไม่ว่ามีกี่จอ"""

    def __init__(self, settings, hosxp, queries, cache):
        self.settings = settings
        self.hosxp = hosxp
        self.queries = queries
        self.cache = cache

    def _run(self, name):
        query = self.queries[name]
        params = query.bind(self.settings.sql_params())
        return self.cache.get(name, lambda: self.hosxp.fetch(query.text, params))

    def plan(self):
        return self._run(PLAN_QUERY)

    def stock(self):
        return self._run(STOCK_QUERY)
