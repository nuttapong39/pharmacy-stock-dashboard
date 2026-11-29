"""ข้อมูลของหน้าเว็บ: รัน SQL ผ่านแคช (ตอบเหมือนกันไม่ว่าผู้ใช้กรอกค่าอะไร) แล้วให้ planning.py คำนวณแผนตามค่านั้น

ชื่อคอลัมน์ภาษาไทยของ sql/02 อยู่ใน planning.FACT_COLUMNS และของ sql/01 อยู่ใน STOCK_COLUMNS ด้านล่าง
(ถ้าแก้ชื่อคอลัมน์ใน SQL ต้องแก้ที่นั่นด้วย — tests/test_sql_contract.py ตรวจให้)
"""
from decimal import Decimal

import planning

PLAN_QUERY = '02_คำนวณอัตราการใช้'
STOCK_QUERY = '01_THOSxPInventoryStockDepartmentI'
DETAIL_QUERY = '04_รายละเอียดรายการ'
EXPIRY_QUERY = '05_ใกล้หมดอายุ'
MAIN_QUERY = '06_คลังหลัก'
# ค่าใน params ที่แอปใส่เองต่อคำขอ (ไม่ได้มาจาก .env) — รายการที่ผู้ใช้กดดูรายละเอียด · ช่วงใกล้หมดอายุจากหน้าตั้งค่า
REQUEST_PARAMS = ('item_id', 'expire_months')
DETAIL_COLUMNS = ('ส่วน', 'วันที่', 'จำนวน', 'ได้แล้ว', 'ค้าง', 'เลขที่ lot')
EXPIRY_COLUMNS = ('คลังย่อย', 'ชื่อรายการ', 'หน่วย', 'เลขที่ lot', 'วันหมดอายุ', 'เหลือ (วัน)', 'คงเหลือ', 'มูลค่า',
                  'รหัสรายการ', 'รหัสคลังย่อย')
MAIN_COLUMNS = ('รหัสคลังย่อย', 'รหัสรายการ', 'รหัสคลังหลัก', 'คลังหลัก', 'คลังหลักมี')

PLAN_FACT_COLUMNS = planning.FACT_COLUMNS
C_DATA_DAYS = planning.F_DAYS

# 01 — ยอดคงเหลือแบบหน้าจอ HOSxP
STOCK_COLUMNS = ('ชื่อรายการ', 'หน่วย', 'ชนิด', 'ยอดรับ', 'ยอดคงเหลือ',
                 'มูลค่า', 'ยอดค้างเบิก', 'ใช้ได้อีก (เดือน)', 'Max', 'Min', 'อัตราการใช้ (90 วัน)', 'เฉลี่ยต่อเดือน')


def data_days(fact_rows, default):
    """จำนวนวันที่มีข้อมูลการจ่ายจริง = ค่ามากสุดที่ SQL รายงาน (หลายคลังย่อยอาจเริ่มไม่พร้อมกัน) ไม่มีแถว → default"""
    days = [int(r[C_DATA_DAYS]) for r in fact_rows if isinstance(r.get(C_DATA_DAYS), (int, float, Decimal))]
    return max(days) if days else default


class Data:
    """รัน query ผ่านแคช — จำนวนครั้งที่ถาม HOSxP คงที่ไม่ว่ามีกี่จอหรือค่าทดลองกี่แบบ"""

    def __init__(self, settings, hosxp, queries, cache):
        self.settings = settings
        self.hosxp = hosxp
        self.queries = queries
        self.cache = cache

    def _run(self, name, key=None, **override):
        query = self.queries[name]
        params = query.bind({**self.settings.sql_params(), **override})
        return self.cache.get(key or name, lambda: self.hosxp.fetch(query.text, params))

    def facts(self):
        """ข้อเท็จจริงรายยาจาก sql/02 (คงเหลือ ค้างเบิก ยอดใช้ ราคา ขนาดบรรจุ)"""
        return self._run(PLAN_QUERY)

    def stock(self):
        return self._run(STOCK_QUERY)

    def expiry(self, months):
        """sql/05 lot ที่หมดอายุแล้ว/ภายใน months เดือน — แคชแยกตามจำนวนเดือน"""
        return self._run(EXPIRY_QUERY, f'{EXPIRY_QUERY}:{months}', expire_months=months)

    def main_store(self):
        """sql/06 ยอดที่คลังหลักต่อรายการ"""
        return self._run(MAIN_QUERY)

    def item_detail(self, department_id, item_id):
        """sql/04 ของรายการเดียว (ยอดใช้รายสัปดาห์ ใบเบิกค้าง รับเข้าล่าสุด) — แคชแยกต่อรายการ 5 นาที ดึงเมื่อมีคนกดดูเท่านั้น"""
        return self._run(DETAIL_QUERY, f'{DETAIL_QUERY}:{department_id}:{item_id}',
                         department_id=department_id, item_id=item_id)


def with_main_store(fact_rows, main_rows):
    """แนบยอดที่คลังหลัก (sql/06) เข้า fact ของ sql/02 ตาม (คลังย่อย, รายการ) — ไม่มีข้อมูล = ไม่ทราบ"""
    if main_rows is None:                  # ดึงไม่ได้ = ไม่ทราบยอดคลังหลัก (ไม่เตือน)
        return list(fact_rows)
    by_key = {(r['รหัสคลังย่อย'], r['รหัสรายการ']): r for r in main_rows}
    out = []
    for f in fact_rows:
        m = by_key.get((f.get(planning.F_DEPT_ID), f.get(planning.F_ITEM_ID)))
        out.append({**f, planning.F_MAIN_LEFT: m['คลังหลักมี'] if m else None,
                    planning.F_MAIN_NAME: m['คลังหลัก'] if m else None})
    return out
