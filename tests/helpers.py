"""ตัวช่วยของชุดทดสอบ (import ตรง ๆ ได้ — อย่าใส่ใน conftest.py เพราะมี conftest.py สองตัว)"""
import hashlib
import zlib
from decimal import Decimal

import data as data_mod
from hosxp import HosxpError, assert_select_only

ORIGIN = {'Origin': 'http://localhost'}          # เบราว์เซอร์ส่ง Origin มากับ POST เสมอ (test client ไม่ส่งให้เอง)


def _unlike(pattern):
    """กลับ pattern ของ LIKE ที่แอปสร้าง (%คำค้น% โดย escape \\ % _ ด้วย \\) เป็นคำค้นตัวพิมพ์เล็ก"""
    text = pattern[1:] if pattern.startswith('%') else pattern
    if text.endswith('%') and not text.endswith('\\%'):
        text = text[:-1]
    out, i = '', 0
    while i < len(text):
        if text[i] == '\\' and i + 1 < len(text):
            out, i = out + text[i + 1], i + 2
        else:
            out, i = out + text[i], i + 1
    return out.lower()


def md5_upper(text):
    return hashlib.md5(text.encode('utf-8')).hexdigest().upper()


def item_id(name):
    """รหัสรายการคงที่ต่อชื่อ (ใช้สร้าง URL รายละเอียดในเทสต์)"""
    return zlib.crc32(name.encode('utf-8')) % 100000


def fact_row(name='Acyclovir 400 mg', left=854, used=699, days=90, pending=0, price=1.6, pack=None, **kw):
    """แถวข้อเท็จจริงที่ sql/02 ส่งมา (planning.py เป็นคนคำนวณสถานะ/ควรเบิก)"""
    row = {
        'คลังย่อย': 'ห้องจ่ายยา', 'ชื่อรายการ': name, 'หน่วย': 'tablet', 'ชนิด': 'เวชภัณฑ์ยา',
        'ยอดคงเหลือ': Decimal(left), 'ยอดค้างเบิก': Decimal(pending), 'ยอดใช้': Decimal(used), 'จำนวนวันที่มีข้อมูล': days,
        'ราคาต่อหน่วย': None if price is None else Decimal(str(price)), 'ขนาดบรรจุ': None if pack is None else Decimal(pack),
        'ชื่อแพ็ค': None, 'มียอดตั้งต้น': True, 'ยอดหมดอายุแล้ว': 0, 'วัสดุไม่ถือสต็อก': False,
        'รหัสรายการ': item_id(name), 'รหัสคลังย่อย': 1, 'ชื่อสามัญ': None,
    }
    row.update(kw)
    return row


# ใช้ 100/สัปดาห์ (400 ใน 28 วัน) → เป้าหมาย 300 ตามค่ามาตรฐาน (รอบ 2 + สำรอง 1)
def status_facts():
    return [fact_row('หมดของ', left=0, used=400, days=28),
            fact_row('วิกฤตมาก', left=50, used=400, days=28),
            fact_row('ควรเบิกนะ', left=200, used=400, days=28),
            fact_row('เพียงพอจ้า', left=500, used=400, days=28),
            fact_row('เกินคลังนี้', left=1500, used=400, days=28),
            fact_row('ไม่ได้ใช้เลย', left=40, used=0, days=28)]


def stock_row(name='Acyclovir 400 mg', **kw):
    row = {
        'ลำดับ': 1, 'คลังย่อย': 'ห้องจ่ายยา', 'ชื่อรายการ': name, 'หน่วย': 'tablet', 'ชนิด': 'เวชภัณฑ์ยา',
        'ยอดรับ': 1553, 'ยอดคงเหลือ': 854,
        'มูลค่า': Decimal('1366.40'), 'ยอดค้างเบิก': 0, 'Extra (Min เดือน)': Decimal('1.0'),
        'MaxCode (Max เดือน)': Decimal('3.0'), 'Avg (วัน)': 90, 'ใช้ได้อีก (เดือน)': Decimal('3.66'),
        'Max': Decimal('699.00'), 'Min': Decimal('233.00'), 'อัตราการใช้ (90 วัน)': 699,
        'เฉลี่ยต่อเดือน': Decimal('233.0000'),
    }
    row.update(kw)
    return row


class FakeHosxp:
    """แทน hosxp.Hosxp: ตอบตามข้อความ SQL ที่แอปส่งมา (ไม่ต่อ DB จริง)"""

    def __init__(self, queries, fact_rows=None, stock_rows=None, officers=None):
        self.plan_text = queries[data_mod.PLAN_QUERY].text
        self.stock_text = queries[data_mod.STOCK_QUERY].text
        self.detail_text = queries[data_mod.DETAIL_QUERY].text
        self.detail_rows = []
        self.expiry_text = queries[data_mod.EXPIRY_QUERY].text
        self.main_text = queries[data_mod.MAIN_QUERY].text
        self.expiry_rows = []                     # sql/05 ใกล้หมดอายุ
        self.main_rows = []                       # sql/06 ยอดที่คลังหลัก
        self.fact_rows = fact_rows if fact_rows is not None else [fact_row()]
        self.stock_rows = stock_rows if stock_rows is not None else [stock_row()]
        # login → {'name', 'password' (ไม่เข้ารหัส), 'md5', 'active'}
        self.officers = officers or {}
        self.down = False
        self.calls = []

    def count(self, text):
        return sum(1 for sql, _ in self.calls if sql == text)

    def fetch(self, sql, params=None):
        assert_select_only(sql)                  # FakeHosxp ก็ต้องไม่ยอมรับคำสั่งเขียน
        self.calls.append((sql, params))
        if self.down:
            raise HosxpError('down')
        if sql == self.plan_text:
            return list(self.fact_rows)
        if sql == self.stock_text:
            return list(self.stock_rows)
        if sql == self.detail_text:
            return list(self.detail_rows)
        if sql == self.expiry_text:
            return list(self.expiry_rows)
        if sql == self.main_text:
            return list(self.main_rows)
        if 'ILIKE' in sql:                                   # ค้นหา officer (หน้าสิทธิ์ผู้ใช้): pattern = %คำค้น% (escape \ % _)
            needle = _unlike((params or {}).get('q', ''))
            return [{'login': k, 'name': o['name']} for k, o in sorted(self.officers.items())
                    if o.get('active', True) and (needle in k.lower() or needle in o['name'].lower())]
        if 'FROM officer' in sql:
            o = self.officers.get((params or {}).get('login'))
            if not o or not o.get('active', True):
                return []
            if 'officer_login_password_md5' in sql:
                return [{'officer_login_name': params['login'], 'officer_name': o['name'],
                         'officer_login_password': o.get('password', ''),
                         'officer_login_password_md5': o.get('md5', '')}]
            return [{'login': params['login'], 'name': o['name']}]
        raise AssertionError(f'FakeHosxp ไม่รู้จัก SQL: {sql[:80]!r}')


def login(client, user='pharm1', password='s3cret!', follow=False):
    return client.post('/login', data={'username': user, 'password': password},
                       headers=ORIGIN, follow_redirects=follow)


EXPORT_HEADER = ['ลำดับ', 'ชื่อรายการ', 'หน่วย', 'ชนิด', 'ยอดรับ', 'ยอดคงเหลือ', 'มูลค่า', 'อัตราการใช้']


def xlsx_bytes(rows, header=EXPORT_HEADER, title_rows=0):
    """ไฟล์ .xlsx หน้าตาแบบ export คลังย่อยของ HOSxP (ใช้ทดสอบการอ่าน/อัปโหลด)"""
    import io
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    for _ in range(title_rows):
        ws.append(['รายงานคลังย่อย'])
    ws.append(header)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
