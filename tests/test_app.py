import io
from decimal import Decimal

import pytest
from openpyxl import load_workbook

import data as data_mod
from helpers import login, plan_row, stock_row


@pytest.fixture
def logged(client):
    login(client)
    return client


# ── หน้าหลัก ──────────────────────────────────────────────────────
def test_dashboard_shows_cards_and_items(logged, fake):
    fake.plan_rows = [
        plan_row('Para 500', 'หมด', left=0, need=900),
        plan_row('Amox 500', 'ต่ำกว่า Min', left=10, need=300),
        plan_row('ORS', 'ใกล้ Min', left=120),
        plan_row('Vit C', 'เพียงพอ'),
        plan_row('NSS', 'เกิน Max'),
        plan_row('เซรุ่ม', 'ไม่มีการใช้'),
    ]
    html = logged.get('/').get_data(as_text=True)
    for s in data_mod.STATUS_ORDER:
        assert s in html
    assert 'Para 500' in html and 'เซรุ่ม' in html
    assert 'ข้อมูล ณ' in html and 'ห้องจ่ายยา' in html


def test_summarize_counts_and_urgent_order():
    rows = [plan_row('a', 'เพียงพอ'), plan_row('b', 'หมด', need=5), plan_row('c', 'ต่ำกว่า Min', need=2),
            plan_row('d', 'ใกล้ Min'), plan_row('e', 'เกิน Max')]
    s = data_mod.summarize(rows)
    assert s['total_items'] == 5 and s['counts']['หมด'] == 1 and s['counts']['เกิน Max'] == 1
    assert [r['ชื่อรายการ'] for r in s['urgent']] == ['b', 'c', 'd']          # คงลำดับจาก SQL
    assert s['need_items'] == 2
    assert s['total_value'] == Decimal('6832.00')


def test_item_names_are_html_escaped(logged, fake):
    fake.plan_rows = [plan_row('<script>alert(1)</script>')]
    html = logged.get('/').get_data(as_text=True)
    assert '<script>alert(1)</script>' not in html and '&lt;script&gt;' in html


def test_nulls_and_missing_values_do_not_crash(logged, fake):
    fake.plan_rows = [plan_row('X', 'เพียงพอ', **{'ใช้ได้อีก (เดือน)': None, 'Min stock': None,
                                                    'หน่วยบรรจุ': None, 'ชนิด': None})]
    fake.stock_rows = [stock_row('X', **{'วันหมดอายุใกล้สุด': None, 'ใช้ได้อีก (เดือน)': None, 'ชนิด': None})]
    assert logged.get('/').status_code == 200


def test_empty_result_renders(logged, fake):
    fake.plan_rows, fake.stock_rows = [], []
    r = logged.get('/')
    assert r.status_code == 200 and 'รายการเร่งด่วน' in r.get_data(as_text=True)


def test_department_column_is_hidden_for_a_single_department(logged):
    html = logged.get('/').get_data(as_text=True)
    assert '<th>คลังย่อย</th>' not in html


def test_department_column_appears_when_rows_span_several_departments(logged, fake):
    fake.plan_rows = [plan_row('Acyclovir 400 mg', **{'คลังย่อย': 'ห้องจ่ายยา'}),
                      plan_row('Acyclovir 400 mg', **{'คลังย่อย': 'กลุ่มงานการพยาบาล'})]
    fake.stock_rows = [stock_row('Acyclovir 400 mg', **{'คลังย่อย': 'ห้องจ่ายยา'}),
                       stock_row('Acyclovir 400 mg', **{'คลังย่อย': 'กลุ่มงานการพยาบาล'})]
    html = logged.get('/').get_data(as_text=True)
    assert html.count('<th>คลังย่อย</th>') == 2                        # ตารางวางแผน + ตารางยอดคงเหลือ
    assert 'กลุ่มงานการพยาบาล' in html


def test_partial_returns_fragment_not_full_page(logged):
    html = logged.get('/partials/live?bg=1').get_data(as_text=True)
    assert '<html' not in html and 'data-panel="plan"' in html


# ── แคช: ภาระของ DB คงที่ ─────────────────────────────────────────
def test_many_requests_hit_hosxp_once_per_cache_window(app, fake):
    clients = [app.test_client() for _ in range(5)]
    for c in clients:
        login(c)
        c.get('/')
        c.get('/partials/live?bg=1')
    assert fake.count(fake.plan_text) == 1 and fake.count(fake.stock_text) == 1


def test_cache_is_refreshed_after_ttl(app, logged, fake, monkeypatch):
    logged.get('/')
    cache = app.extensions['pharmacy']['data'].cache
    base = cache._clock()
    monkeypatch.setattr(cache, '_clock', lambda: base + 301)
    logged.get('/')
    assert fake.count(fake.plan_text) == 2


# ── HOSxP ล่ม ─────────────────────────────────────────────────────
def test_outage_without_cache_shows_message_not_500(app, logged, fake):
    fake.down = True
    r = logged.get('/')
    assert r.status_code == 200 and 'ติดต่อ HOSxP ไม่ได้' in r.get_data(as_text=True)


def test_outage_with_cache_shows_stale_banner_and_old_data(app, logged, fake, monkeypatch):
    fake.plan_rows = [plan_row('ยาเก่า')]
    logged.get('/')
    cache = app.extensions['pharmacy']['data'].cache
    base = cache._clock()
    monkeypatch.setattr(cache, '_clock', lambda: base + 400)
    fake.down = True
    html = logged.get('/').get_data(as_text=True)
    assert 'ยาเก่า' in html and 'กำลังแสดงข้อมูลล่าสุดที่มี' in html


# ── export ───────────────────────────────────────────────────────
def _sheet(client):
    r = client.get('/export/plan.xlsx')
    assert r.status_code == 200
    assert r.mimetype == 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    assert 'attachment' in r.headers['Content-Disposition']
    return load_workbook(io.BytesIO(r.data)).active


def test_export_lists_only_items_needing_restock_with_numeric_cells(logged, fake):
    fake.plan_rows = [plan_row('จ่ายครบ', 'เพียงพอ', need=0),
                      plan_row('ต้องเบิก', 'ต่ำกว่า Min', left=5, need=Decimal('1200'))]
    ws = _sheet(logged)
    names = [ws.cell(row=r, column=2).value for r in range(5, ws.max_row + 1)]
    assert names == ['ต้องเบิก']
    need_col = next(c for c in range(1, ws.max_column + 1) if ws.cell(row=4, column=c).value == 'ควรเบิกเพิ่ม (ปัดบรรจุ)')
    value = ws.cell(row=5, column=need_col).value
    assert isinstance(value, (int, float)) and value == 1200


def test_export_formula_injection_is_neutralised(logged, fake):
    fake.plan_rows = [plan_row('=HYPERLINK("http://evil","x")', 'หมด', left=0, need=10)]
    ws = _sheet(logged)
    cell = ws.cell(row=5, column=2)
    assert cell.data_type == 's' and cell.value.startswith('=')


def test_export_requires_login(client):
    assert client.get('/export/plan.xlsx').status_code == 302


def test_export_when_hosxp_down_is_503(logged, fake):
    fake.down = True
    assert logged.get('/export/plan.xlsx').status_code == 503


# ── ความปลอดภัยทั่วไป ────────────────────────────────────────────
def test_security_headers_and_no_store(logged):
    r = logged.get('/')
    assert r.headers['Cache-Control'] == 'no-store'
    assert r.headers['X-Content-Type-Options'] == 'nosniff' and r.headers['X-Frame-Options'] == 'DENY'
    assert "script-src 'self'" in r.headers['Content-Security-Policy']


def test_pages_contain_no_inline_scripts_or_styles(logged, client):
    for html in (logged.get('/').get_data(as_text=True),):
        assert '<style' not in html and ' style="' not in html
        assert '<script>' not in html            # ทุก <script> ต้องมี src (CSP)


def test_no_external_resources_are_referenced(logged, client):
    for html in (logged.get('/').get_data(as_text=True), client.get('/login').get_data(as_text=True)):
        assert 'http://' not in html.replace('http://localhost', '') and 'https://' not in html
        assert '//cdn' not in html and 'googleapis' not in html


def test_unknown_page_is_404_page(logged):
    r = logged.get('/nope')
    assert r.status_code == 404 and 'ไม่พบหน้า' in r.get_data(as_text=True)


def test_app_refuses_to_start_without_secret_key(tmp_path, fake, queries):
    import app as app_module
    import config
    s = config.load(env={'APP_DB_PATH': str(tmp_path / 'a.sqlite')})
    with pytest.raises(RuntimeError, match='SECRET_KEY'):
        app_module.create_app(s, hosxp=fake, queries=queries)


def test_app_only_ever_sends_select_to_hosxp(logged, fake):
    logged.get('/')
    logged.get('/export/plan.xlsx')
    login(logged, 'plain1', 'plainpw')
    assert fake.calls
    for sql, _ in fake.calls:
        head = sql.lstrip().upper()
        assert head.startswith(('SELECT', 'WITH', '--')), sql[:60]
