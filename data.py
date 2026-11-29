"""ข้อมูลของหน้าเว็บ: รัน SQL ผ่านแคช (ตอบเหมือนกันไม่ว่าผู้ใช้กรอกค่าอะไร) แล้วให้ planning.py คำนวณแผนตามค่านั้น

ชื่อคอลัมน์ภาษาไทยของ sql/02 อยู่ใน planning.FACT_COLUMNS และของ sql/01 อยู่ใน STOCK_COLUMNS ด้านล่าง
(ถ้าแก้ชื่อคอลัมน์ใน SQL ต้องแก้ที่นั่นด้วย — tests/test_sql_contract.py ตรวจให้)
"""
from decimal import Decimal

import opening
import planning

PLAN_QUERY = '02_คำนวณอัตราการใช้'
STOCK_QUERY = '01_THOSxPInventoryStockDepartmentI'
DETAIL_QUERY = '04_รายละเอียดรายการ'
# ค่าใน params ที่แอปใส่เองต่อคำขอ (ไม่ได้มาจาก .env) — รายการที่ผู้ใช้กดดูรายละเอียด
REQUEST_PARAMS = ('item_id',) + opening.PARAM_KEYS     # + ยอดยกมาจาก SQLite (ADR 0005)
DETAIL_COLUMNS = ('ส่วน', 'วันที่', 'จำนวน', 'ได้แล้ว', 'ค้าง')

PLAN_FACT_COLUMNS = planning.FACT_COLUMNS
C_DATA_DAYS = planning.F_DAYS

# 01 — ยอดคงเหลือแบบหน้าจอ HOSxP
STOCK_COLUMNS = ('ชื่อรายการ', 'หน่วย', 'ชนิด', 'ยอดรับ', 'ยอดคงเหลือ',
                 'มูลค่า', 'ยอดค้างเบิก', 'ใช้ได้อีก (เดือน)', 'Max', 'Min', 'อัตราการใช้ (90 วัน)', 'เฉลี่ยต่อเดือน')


def query_params(settings):
    """ค่าที่ส่งเข้าบล็อก params ของ sql/ = ค่าจาก .env + ยอดยกมาที่ตั้งไว้ในแอป"""
    return {**settings.sql_params(), **opening.params(settings.app_db_path)}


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
        params = query.bind({**query_params(self.settings), **override})
        return self.cache.get(key or name, lambda: self.hosxp.fetch(query.text, params))

    def facts(self):
        """ข้อเท็จจริงรายยาจาก sql/02 (คงเหลือ ค้างเบิก ยอดใช้ ราคา ขนาดบรรจุ)"""
        return self._run(PLAN_QUERY)

    def stock(self):
        return self._run(STOCK_QUERY)

    def item_detail(self, department_id, item_id):
        """sql/04 ของรายการเดียว (ยอดใช้รายสัปดาห์ ใบเบิกค้าง รับเข้าล่าสุด) — แคชแยกต่อรายการ 5 นาที ดึงเมื่อมีคนกดดูเท่านั้น"""
        return self._run(DETAIL_QUERY, f'{DETAIL_QUERY}:{department_id}:{item_id}',
                         department_id=department_id, item_id=item_id)

    def receipts(self, department_id):
        """sql/05 ยอดเบิกเข้า/รับเข้าอื่นสะสมต่อรายการ — ถามสดทุกครั้ง (ใช้ตั้งยอดยกมา ต้องเป็นค่าปัจจุบัน)"""
        query = self.queries[opening.RECEIPT_QUERY]
        return self.hosxp.fetch(query.text, query.bind({'department_id': department_id}))

    def invalidate(self):
        """ล้างแคชทั้งหมด (หลังตั้งยอดยกมา ยอดคงเหลือทุกแถวเปลี่ยน)"""
        self.cache.invalidate()
