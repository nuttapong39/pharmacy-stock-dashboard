"""แอปทั้งตัวกับ PostgreSQL 15 จริง: login ด้วยตาราง officer → หน้าเว็บ → Excel   รัน: pytest -m pgsql tests/sql

ต่างจาก tests/test_app.py ที่ใช้ HOSxP จำลอง — ที่นี่ SQL ทุกตัว (รวม query ของ officer) ถูกส่งไปยัง PostgreSQL จริง
ผ่านคลาส hosxp.Hosxp ตัวเดียวกับที่ใช้บน server
"""
import io
import re

import pytest
from openpyxl import load_workbook

from hashlib import md5

import app as app_module
import config
import opening
from pgdata import OPENING_ROWS

pytestmark = pytest.mark.pgsql
ORIGIN = {'Origin': 'http://localhost'}
PASSWORD = 's3cret!'


@pytest.fixture(scope='module')
def client(pg, pg_settings, db, psql, tmp_path_factory):
    md5_upper = md5(PASSWORD.encode('utf-8')).hexdigest().upper()
    psql(f"""INSERT INTO officer VALUES
        (1,'pharm1','ภก.ทดสอบ',NULL,'{md5_upper}','Y'),
        (2,'plain1','คุณธรรมดา','plainpw',NULL,'Y'),
        (3,'gone','ลาออกแล้ว',NULL,'{md5_upper}','N');""")
    tmp = tmp_path_factory.mktemp('e2e')
    s = config.load(env={
        'HOSXP_HOST': '127.0.0.1', 'HOSXP_PORT': str(pg['port']), 'HOSXP_DATABASE': 'postgres',
        'HOSXP_USERNAME': 'postgres', 'HOSXP_PASSWORD': 'test',
        'SECRET_KEY': 'e2e', 'APP_DB_PATH': str(tmp / 'app.sqlite')})
    application = app_module.create_app(s)              # Hosxp จริง + ไฟล์ sql/ จริง
    for dept in sorted({d for d, _, _ in OPENING_ROWS}):  # ยอดยกมา: ตั้งใน SQLite ของแอปเหมือนตั้งจากหน้าเทียบยอด
        rows = tuple((i, f'item {i}', q) for d, i, q in OPENING_ROWS if d == dept)
        opening.save(s.app_db_path, dept, opening.Calibration(rows, len(rows), (), (), ()), 'pgdata', 'e2e')
    return application.test_client()


def login(c, user='pharm1', password=PASSWORD):
    return c.post('/login', data={'username': user, 'password': password}, headers=ORIGIN)


def test_login_against_real_officer_table(client):
    assert login(client, 'pharm1', 'wrong').status_code == 401
    assert login(client, 'gone').status_code == 401                 # officer_active = 'N'
    assert login(client, 'nobody').status_code == 401
    assert login(client, 'plain1', 'plainpw').status_code == 302    # รหัสแบบไม่เข้ารหัส
    client.post('/logout', headers=ORIGIN)
    assert login(client).status_code == 302                         # MD5 ตัวพิมพ์ใหญ่


def test_dashboard_renders_real_query_results(client):
    login(client)
    html = client.get('/').get_data(as_text=True)
    for name in ('Acyclovir 400 mg', 'Ceftriaxone 1G', 'Para 500', 'Omeprazole 20mg', 'ORS', 'เซรุ่มงูเห่า', 'ยาจ่ายก่อนรับเข้า'):
        assert name in html, name
    assert 'รายการอื่นของคลัง 2' not in html and 'ติดต่อ HOSxP ไม่ได้' not in html
    assert 'ภก.ทดสอบ' in html


def _row(html, item):
    """แถวของตารางวางแผนเบิก (อยู่ก่อนตารางยอดคงเหลือใน HTML จึงถูกจับก่อน)"""
    m = re.search(rf'<tr[^>]*data-name="{re.escape(item.lower())}".*?</tr>', html, re.S)
    assert m, item
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', m.group(0))).strip()


def test_no_blank_cells_where_numbers_are_expected(client):
    """กันซ้ำกรณีชื่อคอลัมน์ถูก PostgreSQL ตัดทิ้ง (จะได้ '–' หรือค่าว่างแทนตัวเลข) — ค่าต้องปรากฏจริงในหน้าเว็บ"""
    login(client)
    html = client.get('/partials/live?bg=1').get_data(as_text=True)
    ceftriaxone = _row(html, 'Ceftriaxone 1G')
    assert 'ควรเบิก' in ceftriaxone and '75' in ceftriaxone and '3.00' in ceftriaxone      # เป้าหมาย 233 − 172 = 61 → 75 · ราคา 3.00
    para = _row(html, 'Para 500')
    assert 'หมด' in para and '100' in para and 'กล่อง ละ 100 tablet' in para
    acyclovir = _row(html, 'Acyclovir 400 mg')
    assert 'เกินคลัง' in acyclovir and '854' in acyclovir and '1.60' in acyclovir
    assert 'ย้อนหลัง 90 วัน' in html


def test_trial_values_change_the_real_data_instantly(client):
    login(client)
    html = client.get('/partials/live?cycle=8&reserve=1&overstock=13').get_data(as_text=True)
    assert 'ใช้/สัปดาห์ × 9 สัปดาห์' in html and _row(html, 'ORS')                     # เป้าหมาย 23.33 × 9 = 210 → ORS ต้องเบิกเพิ่ม
    assert 'ควรเบิก' in _row(html, 'ORS')


def test_export_has_the_items_to_restock_in_urgency_order(client):
    login(client)
    r = client.get('/export/plan.xlsx')
    assert r.status_code == 200
    book = load_workbook(io.BytesIO(r.data))
    assert book.sheetnames == ['สรุป', 'ต้องเบิกรอบนี้', 'ข้อมูลทั้งหมด']
    ws = book['ต้องเบิกรอบนี้']
    header = {ws.cell(row=4, column=c).value: c for c in range(1, ws.max_column + 1)}
    rows = [(ws.cell(row=r_, column=header['ชื่อรายการ']).value, ws.cell(row=r_, column=header['ควรเบิกเพิ่ม (ปัดบรรจุ)']).value)
            for r_ in range(5, ws.max_row + 1)]
    # หมด (ติดลบก่อน) → หมด → ควรเบิก ; ORS/Omeprazole เพียงพอ · Acyclovir เกินคลัง · เซรุ่ม ไม่มีการใช้ → ไม่ต้องเบิก
    assert rows == [('ยาจ่ายก่อนรับเข้า', 50), ('Para 500', 100), ('Ceftriaxone 1G', 75)]


def test_the_app_changed_nothing_in_hosxp(client, db):
    h, _ = db
    login(client)
    client.get('/')
    client.get('/export/plan.xlsx')
    assert h.fetch('SELECT count(*) AS n FROM stock_item')[0]['n'] == 10
    assert h.fetch('SELECT count(*) AS n FROM officer')[0]['n'] == 3
    assert h.fetch('SELECT count(*) AS n FROM stock_manual_item')[0]['n'] == 14
