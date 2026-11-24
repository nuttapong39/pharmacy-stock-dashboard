"""ตัวช่วยของชุดทดสอบ (import ตรง ๆ ได้ — อย่าใส่ใน conftest.py เพราะมี conftest.py สองตัว)"""
import hashlib
from decimal import Decimal

import data as data_mod
from hosxp import HosxpError, assert_select_only

ORIGIN = {'Origin': 'http://localhost'}          # เบราว์เซอร์ส่ง Origin มากับ POST เสมอ (test client ไม่ส่งให้เอง)


def md5_upper(text):
    return hashlib.md5(text.encode('utf-8')).hexdigest().upper()


def plan_row(name='Acyclovir 400 mg', status='เพียงพอ', left=854, need=0, **kw):
    row = {
        'ลำดับ': 1, 'คลังย่อย': 'ห้องจ่ายยา', 'ชื่อรายการ': name, 'หน่วย': 'tablet', 'ชนิด': 'เวชภัณฑ์ยา',
        'ยอดใช้ 90 วัน': 699, 'ยอดคงเหลือปัจจุบัน': left, 'ยอดค้างเบิก': 0, 'ใช้เฉลี่ย/เดือน': Decimal('233.00'),
        'ใช้เฉลี่ย/สัปดาห์': Decimal('53.63'), 'Min stock': Decimal('233.00'), 'Max stock': Decimal('699.00'),
        'ควรเบิกเพิ่ม (หน่วย)': Decimal(need), 'ควรเบิกเพิ่ม (ปัดบรรจุ)': Decimal(need),
        'หน่วยบรรจุ': None, 'ใช้ได้อีก (เดือน)': Decimal('3.66'), 'สถานะสต็อก': status, 'หมายเหตุ': '',
        'มูลค่าคงเหลือ': Decimal('1366.40'),
    }
    row.update(kw)
    return row


def stock_row(name='Acyclovir 400 mg', **kw):
    row = {
        'ลำดับ': 1, 'คลังย่อย': 'ห้องจ่ายยา', 'ชื่อรายการ': name, 'หน่วย': 'tablet', 'ชนิด': 'เวชภัณฑ์ยา',
        'จำนวน Lot ที่เหลือ': 2, 'วันหมดอายุใกล้สุด': None, 'ยอดรับ': 1553, 'ยอดคงเหลือ': 854,
        'มูลค่า': Decimal('1366.40'), 'ยอดค้างเบิก': 0, 'Extra (Min เดือน)': Decimal('1.0'),
        'MaxCode (Max เดือน)': Decimal('3.0'), 'Avg (วัน)': 90, 'ใช้ได้อีก (เดือน)': Decimal('3.66'),
        'Max': Decimal('699.00'), 'Min': Decimal('233.00'), 'อัตราการใช้ (90 วัน)': 699,
        'เฉลี่ยต่อเดือน': Decimal('233.0000'),
    }
    row.update(kw)
    return row


class FakeHosxp:
    """แทน hosxp.Hosxp: ตอบตามข้อความ SQL ที่แอปส่งมา (ไม่ต่อ DB จริง)"""

    def __init__(self, queries, plan_rows=None, stock_rows=None, officers=None):
        self.plan_text = queries[data_mod.PLAN_QUERY].text
        self.stock_text = queries[data_mod.STOCK_QUERY].text
        self.plan_rows = plan_rows if plan_rows is not None else [plan_row()]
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
            return list(self.plan_rows)
        if sql == self.stock_text:
            return list(self.stock_rows)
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
