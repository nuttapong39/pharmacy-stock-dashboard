import io
import re
from decimal import Decimal

import pytest
from openpyxl import load_workbook

import planning
from helpers import fact_row, item_id, login, status_facts, stock_row


@pytest.fixture
def logged(client):
    login(client)
    return client


# ── หน้าหลัก ──────────────────────────────────────────────────────
def test_dashboard_shows_all_statuses_kpis_and_items(logged, fake):
    fake.fact_rows = status_facts()
    html = logged.get('/need').get_data(as_text=True)
    for s in planning.STATUS_ORDER:
        assert s in html
    for name in ('หมดของ', 'วิกฤตมาก', 'ควรเบิกนะ', 'เกินคลังนี้', 'ไม่ได้ใช้เลย'):
        assert name in html
    assert 'ข้อมูล ณ' in html and 'ห้องจ่ายยา' in html
    for label in ('ต้องเบิกรอบนี้', 'มูลค่าเบิก', 'มูลค่าคงคลังรวม', 'สรุปตามสถานะ', 'สรุปตามชนิด', 'กลุ่ม ABC',
                  'รายการวิกฤต', 'รายการมูลค่าเบิกสูงสุด', 'จำนวนรายการตามสถานะ', 'มูลค่าคงคลังตามสถานะ'):
        assert label in html, label


def test_dashboard_has_three_bar_charts_without_inline_style(logged, fake):
    fake.fact_rows = status_facts()
    html = logged.get('/need').get_data(as_text=True)
    assert html.count('class="bars"') == 3 and '<rect' in html and ' style="' not in html


def test_plan_table_has_all_excel_columns(logged, fake):
    fake.fact_rows = status_facts()
    html = logged.get('/need').get_data(as_text=True)
    for col in ('คงเหลือ', 'ค้างเบิก', 'ใช้/เดือน', 'ใช้/สัปดาห์', 'เป้าหมายคงคลัง', 'ควรเบิกเพิ่ม', 'พอใช้ (สัปดาห์)', 'ราคา/หน่วย',
                'มูลค่าคงคลัง', 'มูลค่าเบิก', 'มูลค่าส่วนเกิน', 'มูลค่าการใช้/เดือน', 'ABC'):
        assert f'>{col}</th>' in html, col
    plan_table = html.split('id="plan-table"')[1].split('</table>')[0]
    assert '>Min</th>' not in plan_table                       # "ใช้ทั้งสองวิธี" ปิดเป็นค่าเริ่มต้น


def test_item_names_are_html_escaped(logged, fake):
    fake.fact_rows = [fact_row('<script>alert(1)</script>')]
    html = logged.get('/need').get_data(as_text=True)
    assert '<script>alert(1)</script>' not in html and '&lt;script&gt;' in html


def test_nulls_and_missing_values_do_not_crash(logged, fake):
    fake.fact_rows = [fact_row('X', price=None, pack=None, **{'ชนิด': None, 'ชื่อแพ็ค': None, 'คลังย่อย': None}),
                      fact_row('Y', left=0, used=0, price=None)]
    fake.stock_rows = [stock_row('X', **{'ใช้ได้อีก (เดือน)': None, 'ชนิด': None})]
    assert logged.get('/need').status_code == 200


def test_empty_result_renders(logged, fake):
    fake.fact_rows, fake.stock_rows = [], []
    r = logged.get('/need')
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and 'ไม่มีรายการวิกฤต' in html


def test_department_column_is_hidden_for_a_single_department(logged):
    html = logged.get('/need').get_data(as_text=True)
    assert '>คลังย่อย</th>' not in html


def test_department_column_appears_when_rows_span_several_departments(logged, fake):
    fake.fact_rows = [fact_row('Acyclovir 400 mg', **{'คลังย่อย': 'ห้องจ่ายยา'}),
                      fact_row('Acyclovir 400 mg', **{'คลังย่อย': 'กลุ่มงานการพยาบาล'})]
    fake.stock_rows = [stock_row('Acyclovir 400 mg', **{'คลังย่อย': 'ห้องจ่ายยา'}),
                       stock_row('Acyclovir 400 mg', **{'คลังย่อย': 'กลุ่มงานการพยาบาล'})]
    html = logged.get('/need').get_data(as_text=True)
    assert html.count('>คลังย่อย</th>') == 2                        # ตารางวางแผน + ตารางยอดคงเหลือ
    assert 'กลุ่มงานการพยาบาล' in html


def test_partial_returns_fragment_not_full_page(logged):
    html = logged.get('/partials/live?bg=1').get_data(as_text=True)
    assert '<html' not in html
    for panel in ('need', 'all', 'stock', 'summary'):
        assert f'data-panel="{panel}"' in html
    assert 'id="focus" hx-swap-oob="innerHTML"' in html                     # บล็อกเด่นด้านบนอัปเดตพร้อมกัน


def test_full_page_has_focus_block_once_and_no_oob_wrapper(logged):
    html = logged.get('/need').get_data(as_text=True)
    assert html.count('id="focus"') == 1 and 'hx-swap-oob' not in html


def test_headline_number_and_export_button_come_first(logged, fake):
    """จุดเด่นของหน้า: ต้องเบิก N รายการ · มูลค่า X บาท + ปุ่ม Excel อยู่ก่อนช่องกรอก ตัวเลขรอง และตาราง"""
    fake.fact_rows = status_facts()
    html = logged.get('/need').get_data(as_text=True)
    assert html.index('รอบนี้ต้องเบิก') < html.index('id="export-link"') < html.index('id="plan-params"') < html.index('id="live"')
    focus = html.split('id="focus"')[1].split('id="params-box"')[0]
    assert re.search(r'focus-n">3</span>', focus)                              # หมดของ · วิกฤตมาก · ควรเบิกนะ
    assert 'มูลค่าประมาณ' in focus and 'หมด / พอใช้ไม่ถึง 1 สัปดาห์' in focus and 'เบิกก่อน' in focus


def cards(html):
    return html.split('id="need-cards"')[1].split('<table')[0]


def test_need_tab_lists_only_items_to_restock_most_urgent_first(logged, fake):
    fake.fact_rows = status_facts()
    html = logged.get('/need').get_data(as_text=True)
    need = cards(html)
    assert need.index('หมดของ') < need.index('วิกฤตมาก') < need.index('ควรเบิกนะ')
    for name in ('เพียงพอจ้า', 'เกินคลังนี้', 'ไม่ได้ใช้เลย'):
        assert name not in need


def test_need_tab_shows_twelve_cards_then_a_show_all_button(logged, fake):
    fake.fact_rows = [fact_row(f'ยา{i:02d}', left=0, used=400, days=28) for i in range(14)]
    html = logged.get('/need').get_data(as_text=True)
    assert cards(html).count('<article class="need-card st-out extra"') == 2 and 'data-show-all="#need-cards"' in html


def test_need_tab_has_no_show_all_button_for_twelve_cards_or_fewer(logged, fake):
    fake.fact_rows = [fact_row(f'ยา{i:02d}', left=0, used=400, days=28) for i in range(12)]
    assert 'data-show-all' not in logged.get('/need').get_data(as_text=True)


def test_need_cards_are_grouped_by_status_with_counts(logged, fake):
    fake.fact_rows = status_facts() + [fact_row('หมดอีกตัว', left=0, used=400, days=28)]
    need = cards(logged.get('/need').get_data(as_text=True))
    heads = [h.split('</h3>')[0] for h in need.split('<h3 class="card-group')[1:]]
    assert len(heads) == 3 and 'หมด' in heads[0] and '>2<' in heads[0] and 'วิกฤต' in heads[1] and 'ควรเบิก' in heads[2]
    assert need.count('<article class="need-card st-out') == 2 and need.count('<article class="need-card st-near') == 1


def test_need_card_puts_the_amount_first_with_facts_and_a_faint_drug_icon(logged, fake):
    fake.fact_rows = [fact_row('ยาตัวอย่าง', left=100, used=400, days=28, pending=20)]            # เป้าหมาย 300 → เบิก 180
    card = cards(logged.get('/need').get_data(as_text=True)).split('<article')[1].split('</article>')[0]
    assert card.index('ยาตัวอย่าง') < card.index('card-need') and '>180<' in card
    for label in ('คงเหลือ', 'ค้างเบิก', 'พอใช้ (สัปดาห์)'):
        assert label in card
    assert 'card-bg' in card and '#i-pill' in card


def test_need_table_is_kept_for_printing_only(logged, fake):
    fake.fact_rows = status_facts()
    html = logged.get('/need').get_data(as_text=True)
    assert 'class="tablewrap print-only"' in html and 'id="need-table"' in html


def test_hidden_materials_are_listed_in_checks_not_in_the_plan(logged, fake):
    fake.fact_rows = status_facts() + [fact_row('ไม้ค้ำยัน No.46', left=-1, used=1, days=28, price=None, unit='คู่',
                                                **{'วัสดุไม่ถือสต็อก': True})]
    html = logged.get('/need').get_data(as_text=True)
    checks = html.split('class="checks"')[1].split('</details>')[0]
    assert 'ซ่อนวัสดุที่ไม่ได้ถือสต็อก 1 รายการ' in checks and 'ไม้ค้ำยัน No.46' in checks
    assert 'ไม้ค้ำยัน' not in cards(html) and 'ไม้ค้ำยัน' not in html.split('id="plan-table"')[1].split('</table>')[0]
    assert re.search(r'focus-n">3</span>', html)                      # ไม่ถูกนับเป็นรายการต้องเบิก


def test_export_summary_lists_hidden_materials(logged, fake):
    fake.fact_rows = status_facts() + [fact_row('ไม้ค้ำยัน No.46', left=-1, used=1, days=28, **{'วัสดุไม่ถือสต็อก': True})]
    book = _book(logged)
    assert 'วัสดุที่ไม่ได้ถือสต็อก (ซ่อนจากแผน)' in _all_text(book['สรุป']) and 'ไม้ค้ำยัน No.46' in _all_text(book['สรุป'])
    assert 'ไม้ค้ำยัน No.46' not in _all_text(book['ข้อมูลทั้งหมด'])


def test_need_tab_has_a_calm_message_when_nothing_to_restock(logged, fake):
    fake.fact_rows = [fact_row('พอแล้ว', left=500, used=400, days=28)]
    html = logged.get('/need').get_data(as_text=True)
    assert 'ไม่มีรายการที่ต้องเบิกรอบนี้' in html and 'focus focus-calm' in html


def test_all_tab_defaults_to_core_columns_and_hides_the_extra_ones(logged, fake):
    fake.fact_rows = status_facts()
    html = logged.get('/need').get_data(as_text=True)
    table = html.split('id="plan-table"')[1].split('</table>')[0]
    head = table.split('</thead>')[0]
    assert head.count('x-col') == 8 and 'data-toggle-cols="#plan-table"' in html           # คลังหลักมี ใช้/เดือน เป้าหมาย ราคา 3 มูลค่า ABC
    assert 'show-extra' not in html.split('id="plan-table"')[0][-200:]


def test_all_tab_has_status_chips_with_counts(logged, fake):
    fake.fact_rows = status_facts()
    html = logged.get('/need').get_data(as_text=True)
    chips = html.split('aria-label="กรองตามสถานะ"')[1].split('</div>')[0]
    assert 'data-filter-status=""' in chips and chips.count('data-filter-status') == 7
    assert 'หมด <b>1</b>' in chips and 'ไม่มีการใช้ <b>1</b>' in chips


def test_checks_line_folds_price_and_negative_warnings(logged, fake):
    fake.fact_rows = [fact_row('ไม่มีราคา', left=0, used=400, days=28, price=None),
                      fact_row('ติดลบ', left=-5, used=400, days=28)]
    html = logged.get('/need').get_data(as_text=True)
    assert 'ข้อควรตรวจ' in html and 'ไม่ทราบราคา 1 รายการ' in html and 'ยอดติดลบ 1 รายการ' in html


def test_no_checks_line_when_nothing_to_check(logged, fake):
    fake.fact_rows = [fact_row('ปกติ', left=500, used=400, days=28)]
    assert 'ข้อควรตรวจ' not in logged.get('/need').get_data(as_text=True)


def test_params_line_is_collapsed_by_default_and_shows_the_current_values(logged):
    html = logged.get('/need').get_data(as_text=True)
    assert '<details class="params" id="params-box">' in html
    assert 'เบิกทุก 2 สัปดาห์ · สำรอง 1 สัปดาห์ · เกินคลังเมื่อพอใช้เกิน 13 สัปดาห์' in html
    assert 'class="params is-trial"' in logged.get('/need?cycle=4').get_data(as_text=True)


def test_summary_tab_keeps_secondary_numbers_and_charts(logged, fake):
    fake.fact_rows = status_facts()
    summary = logged.get('/need').get_data(as_text=True).split('data-panel="summary"')[1]
    for label in ('มูลค่าคงคลังรวม', 'เกินคลัง (รายการ)', 'สรุปตามสถานะ', 'กลุ่ม ABC', 'หมายเหตุ'):
        assert label in summary
    assert summary.count('class="bars"') == 3


def test_banner_shows_days_with_data_not_the_window(logged, fake):
    fake.fact_rows = [fact_row('A', days=40)]
    assert 'ย้อนหลัง 40 วัน' in logged.get('/need').get_data(as_text=True)


# ── ค่าทดลอง (กรอกบนหน้าจอ ไม่บันทึก) ─────────────────────────────
def test_default_values_are_shown_and_not_marked_as_trial(logged):
    html = logged.get('/need').get_data(as_text=True)
    assert 'name="cycle"' in html and 'value="2"' in html and 'value="13"' in html
    assert 'class="params is-trial"' not in html


def test_trial_values_recalculate_and_are_flagged(logged, fake):
    fake.fact_rows = [fact_row('ยาทดลอง', left=0, used=400, days=28)]                  # 100/สัปดาห์
    base = logged.get('/partials/live').get_data(as_text=True)
    assert 'เป้าหมายคงคลัง = ใช้/สัปดาห์ × 3 สัปดาห์' in base
    html = logged.get('/partials/live?cycle=4&reserve=1&overstock=20').get_data(as_text=True)
    assert 'เป้าหมายคงคลัง = ใช้/สัปดาห์ × 5 สัปดาห์' in html
    assert 'data-v="500"' in html and 'data-v="300"' not in html                         # เป้าหมาย 500 แทน 300


def test_trial_values_are_not_saved_for_other_requests(logged, fake):
    logged.get('/need?cycle=6&reserve=2&overstock=30')
    html = logged.get('/need').get_data(as_text=True)
    assert 'class="params is-trial"' not in html and 'value="6"' not in html


def test_full_page_keeps_trial_values_from_url(logged):
    html = logged.get('/need?cycle=4&reserve=0.5&overstock=20').get_data(as_text=True)
    assert 'value="4"' in html and 'value="0.5"' in html and 'value="20"' in html and 'class="params is-trial"' in html


def test_bad_trial_values_show_error_and_fall_back(logged):
    html = logged.get('/need?cycle=abc&overstock=999').get_data(as_text=True)
    assert 'ต้องเป็นตัวเลข' in html and 'ต้องอยู่ระหว่าง' in html and 'class="params is-trial"' not in html


def test_overstock_below_horizon_shows_warning(logged):
    html = logged.get('/partials/live?cycle=8&reserve=8&overstock=10').get_data(as_text=True)
    assert 'เกณฑ์เกินคลังน้อยกว่า' in html


def test_polling_and_refresh_include_the_trial_form(logged):
    html = logged.get('/need').get_data(as_text=True)
    assert html.count('hx-include="#plan-params"') == 2 and 'id="plan-params"' in html


def test_minmax_columns_follow_the_saved_setting(app, logged, fake):
    fake.fact_rows = status_facts()
    assert 'ควรเบิก (Min/Max)' not in logged.get('/need').get_data(as_text=True)
    app.extensions['pharmacy']['plan_settings'].save(planning.PlanParams(show_minmax=True), 'admin1')
    html = logged.get('/need').get_data(as_text=True)
    assert 'ควรเบิก (Min/Max)' in html and '>Min</th>' in html and '>Max</th>' in html


# ── แคช: ภาระของ DB คงที่ ─────────────────────────────────────────
def test_many_requests_hit_hosxp_once_per_cache_window(app, fake):
    clients = [app.test_client() for _ in range(5)]
    for c in clients:
        login(c)
        c.get('/need')
        c.get('/partials/live?bg=1')
    assert fake.count(fake.plan_text) == 1 and fake.count(fake.stock_text) == 1


def test_changing_trial_values_never_asks_hosxp_again(logged, fake):
    """ค่าทดลองคำนวณใน Python — จะลองกี่ค่าก็ไม่เพิ่มภาระ HOSxP"""
    logged.get('/need')
    for cycle in (1, 2, 3, 4):
        logged.get(f'/partials/live?cycle={cycle}')
    assert fake.count(fake.plan_text) == 1


def test_cache_is_refreshed_after_ttl(app, logged, fake, monkeypatch):
    logged.get('/need')
    cache = app.extensions['pharmacy']['data'].cache
    base = cache._clock()
    monkeypatch.setattr(cache, '_clock', lambda: base + 301)
    logged.get('/need')
    assert fake.count(fake.plan_text) == 2


# ── HOSxP ล่ม ─────────────────────────────────────────────────────
def test_outage_without_cache_shows_message_not_500(app, logged, fake):
    fake.down = True
    r = logged.get('/need')
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and 'ติดต่อ HOSxP ไม่ได้' in html and 'name="cycle"' in html      # ฟอร์มค่าทดลองยังอยู่


def test_outage_with_cache_shows_stale_banner_and_old_data(app, logged, fake, monkeypatch):
    fake.fact_rows = [fact_row('ยาเก่า')]
    logged.get('/need')
    cache = app.extensions['pharmacy']['data'].cache
    base = cache._clock()
    monkeypatch.setattr(cache, '_clock', lambda: base + 400)
    fake.down = True
    html = logged.get('/need').get_data(as_text=True)
    assert 'ยาเก่า' in html and 'กำลังแสดงข้อมูลล่าสุดที่มี' in html


# ── export ───────────────────────────────────────────────────────
def _book(client, query=''):
    r = client.get('/export/plan.xlsx' + query)
    assert r.status_code == 200
    assert r.mimetype == 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    assert 'attachment' in r.headers['Content-Disposition']
    return load_workbook(io.BytesIO(r.data))


def _header(ws, row=4):
    return {ws.cell(row=row, column=c).value: c for c in range(1, ws.max_column + 1)}


def _all_text(ws):
    return ' '.join(str(c.value) for row in ws.iter_rows() for c in row if c.value is not None)


def test_export_has_three_sheets(logged, fake):
    fake.fact_rows = status_facts()
    assert _book(logged).sheetnames == ['สรุป', 'ต้องเบิกรอบนี้', 'ข้อมูลทั้งหมด']


def test_export_need_sheet_lists_only_items_to_restock_in_urgency_order(logged, fake):
    fake.fact_rows = status_facts()
    ws = _book(logged)['ต้องเบิกรอบนี้']
    cols = _header(ws)
    names = [ws.cell(row=r, column=cols['ชื่อรายการ']).value for r in range(5, ws.max_row + 1)]
    assert names == ['หมดของ', 'วิกฤตมาก', 'ควรเบิกนะ']                       # เพียงพอ/เกินคลัง/ไม่ใช้ ไม่ต้องเบิก
    need = [ws.cell(row=r, column=cols['ควรเบิกเพิ่ม (ปัดบรรจุ)']).value for r in range(5, 8)]
    assert need == [300, 250, 100] and all(isinstance(v, (int, float)) for v in need)
    assert ws.cell(row=5, column=cols['ลำดับ']).value == 1


def test_export_all_sheet_has_every_item_and_numeric_money_cells(logged, fake):
    fake.fact_rows = status_facts()
    ws = _book(logged)['ข้อมูลทั้งหมด']
    cols = _header(ws)
    assert ws.max_row - 4 == 6
    value = ws.cell(row=5, column=cols['มูลค่าเบิก (บาท)']).value
    assert isinstance(value, (int, float)) and value == pytest.approx(300 * 1.6)


def test_export_summary_sheet_prints_parameters_and_kpis(logged, fake):
    fake.fact_rows = status_facts()
    text = _all_text(_book(logged)['สรุป'])
    assert 'ค่ามาตรฐาน' in text and 'รอบการเบิก 2 สัปดาห์' in text and 'ต้องเบิกรอบนี้' in text and 'สรุปตามสถานะ' in text
    assert 'ค่าทดลอง' not in text


def test_export_uses_trial_values_from_the_query_string(logged, fake):
    fake.fact_rows = status_facts()
    book = _book(logged, '?cycle=4&reserve=1&overstock=20')
    text = _all_text(book['สรุป'])
    assert 'ค่าทดลอง' in text and 'รอบการเบิก 4 สัปดาห์' in text
    ws = book['ต้องเบิกรอบนี้']
    cols = _header(ws)
    assert ws.cell(row=5, column=cols['ควรเบิกเพิ่ม (ปัดบรรจุ)']).value == 500          # เป้าหมาย 100 × 5 สัปดาห์


def test_export_with_bad_trial_values_is_400(logged):
    assert logged.get('/export/plan.xlsx?cycle=0').status_code == 400


def test_export_includes_minmax_columns_when_enabled(app, logged, fake):
    fake.fact_rows = status_facts()
    app.extensions['pharmacy']['plan_settings'].save(planning.PlanParams(show_minmax=True), 'admin1')
    cols = _header(_book(logged)['ข้อมูลทั้งหมด'])
    assert {'Min stock', 'Max stock', 'ควรเบิกเพิ่ม (Min/Max)'} <= set(cols)


def test_export_formula_injection_is_neutralised(logged, fake):
    fake.fact_rows = [fact_row('=HYPERLINK("http://evil","x")', left=0, used=400, days=28)]
    ws = _book(logged)['ต้องเบิกรอบนี้']
    cell = ws.cell(row=5, column=_header(ws)['ชื่อรายการ'])
    assert cell.data_type == 's' and cell.value.startswith('=')


def test_export_requires_login(client):
    assert client.get('/export/plan.xlsx').status_code == 302


def test_export_when_hosxp_down_is_503(logged, fake):
    fake.down = True
    assert logged.get('/export/plan.xlsx').status_code == 503


# ── ความปลอดภัยทั่วไป ────────────────────────────────────────────
def test_security_headers_and_no_store(logged):
    r = logged.get('/need')
    assert r.headers['Cache-Control'] == 'no-store'
    assert r.headers['X-Content-Type-Options'] == 'nosniff' and r.headers['X-Frame-Options'] == 'DENY'
    assert "script-src 'self'" in r.headers['Content-Security-Policy']


def test_pages_contain_no_inline_scripts_or_styles(logged, client):
    for url in ('/', '/settings'):
        html = logged.get(url).get_data(as_text=True)
        assert '<style' not in html and ' style="' not in html
        assert '<script>' not in html            # ทุก <script> ต้องมี src (CSP)


def test_no_external_resources_are_referenced(logged, client):
    pages = (logged.get('/need').get_data(as_text=True), logged.get('/settings').get_data(as_text=True),
             client.get('/login').get_data(as_text=True))
    for html in pages:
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
    logged.get('/need')
    logged.get('/export/plan.xlsx')
    logged.get('/settings')
    login(logged, 'plain1', 'plainpw')
    assert fake.calls
    for sql, _ in fake.calls:
        head = sql.lstrip().upper()
        assert head.startswith(('SELECT', 'WITH', '--')), sql[:60]


# ── ส่วนเสริมของ UI ──────────────────────────────────────────────
def test_need_card_is_short_and_the_formula_stays_in_the_print_table(logged, fake):
    fake.fact_rows = [fact_row('ยาตัวอย่าง', left=100, used=400, days=28, pending=20)]            # เป้าหมาย 300
    html = logged.get('/need').get_data(as_text=True)
    assert '>180<' in cards(html) and 'เป้าหมาย 300 − คงเหลือ' not in cards(html)               # ที่มาของตัวเลขดูใน modal
    assert 'เป้าหมาย 300 − คงเหลือ 100 − ค้างเบิก 20' in html.split('id="need-table"')[1]


def test_need_card_shows_notes_as_tags_and_unknown_price_once(logged, fake):
    fake.fact_rows = [fact_row('ติดลบไม่มีราคา', left=-5, used=400, days=28, price=None)]
    card = cards(logged.get('/need').get_data(as_text=True))
    assert '<li class="tag tag-warn" title="ยอดติดลบ (อาจจ่ายก่อนรับเข้าระบบ)">ยอดติดลบ</li>' in card
    assert card.count('ไม่ทราบราคา') == 1 and 'มูลค่า – บาท' not in card


def test_need_cards_carry_the_lowercase_name_for_the_search_box(logged, fake):
    fake.fact_rows = [fact_row('Amoxicillin 500 MG', left=0, used=400, days=28, price=1)]
    html = logged.get('/need').get_data(as_text=True)
    assert 'data-name="amoxicillin 500 mg"' in cards(html)
    assert 'id="f-q"' in html


def test_summary_box_shows_urgent_stock_and_excess_numbers(logged, fake):
    fake.fact_rows = status_facts()
    focus = logged.get('/need').get_data(as_text=True).split('class="focus-stats"')[1].split('</ul>')[0]
    for label in ('หมด / พอใช้ไม่ถึง 1 สัปดาห์', 'มูลค่าคงคลังรวม (บาท)', 'มูลค่าส่วนเกินคลัง (บาท)'):
        assert label in focus


def test_checks_chip_sits_next_to_params_and_is_refreshed_by_the_partial(logged, fake):
    fake.fact_rows = [fact_row('ไม่มีราคา', left=0, used=400, days=28, price=None)]
    page = logged.get('/need').get_data(as_text=True)
    assert page.index('id="params-box"') < page.index('<div id="checks">') < page.index('class="tabs"')
    assert '<div id="checks" hx-swap-oob="innerHTML">' in logged.get('/partials/live').get_data(as_text=True)


def test_topbar_shows_the_hospital_name_under_the_app_name(logged):
    html = logged.get('/need').get_data(as_text=True)
    assert '<strong>Dashboard คลังยา</strong>' in html


def test_tab_badge_counts_items_to_restock_and_is_updated_by_the_partial(logged, fake):
    fake.fact_rows = status_facts()
    assert 'id="tab-need-count">3<' in logged.get('/need').get_data(as_text=True).replace('\n', '')
    assert 'id="tab-need-count" class="tab-count" hx-swap-oob="true">3<' in logged.get('/partials/live').get_data(as_text=True).replace('\n', '')


def test_statuses_explain_themselves_with_tooltips(logged, fake):
    fake.fact_rows = status_facts()
    html = logged.get('/need').get_data(as_text=True)
    for status, help_text in planning.STATUS_HELP.items():
        assert f'title="{help_text}"' in html, status
    assert set(planning.STATUS_HELP) == set(planning.STATUS_ORDER)


def test_need_tab_has_a_print_button_only_when_there_is_something_to_print(logged, fake):
    fake.fact_rows = status_facts()
    assert 'data-print' in logged.get('/need').get_data(as_text=True)


def test_no_print_button_without_items(logged, fake):
    fake.fact_rows = [fact_row('พอแล้ว', left=500, used=400, days=28)]
    assert 'data-print' not in logged.get('/need').get_data(as_text=True)


# ── รายละเอียดรายการ (modal) ─────────────────────────────────────
def detail_url(name, suffix=''):
    return f'/partials/item/1/{item_id(name)}{suffix}'


def test_need_cards_and_plan_rows_open_the_detail_modal(logged, fake):
    fake.fact_rows = status_facts()
    html = logged.get('/need').get_data(as_text=True)
    card = cards(html).split('<article')[1].split('>')[0]
    assert f'data-item="{detail_url("หมดของ")}"' in card and 'tabindex="0"' in card and 'role="button"' in card
    plan = html.split('id="plan-table"')[1].split('</table>')[0]
    assert f'data-item="{detail_url("เพียงพอจ้า")}"' in plan
    assert '<dialog id="item-modal"' in html


def test_detail_explains_the_need_step_by_step(logged, fake):
    fake.fact_rows = [fact_row('ยาตัวอย่าง', left=50, used=400, days=28, pending=100, ชื่อสามัญ='example 10 mg')]   # 100/สัปดาห์
    html = logged.get(detail_url('ยาตัวอย่าง')).get_data(as_text=True)
    assert 'ยาตัวอย่าง' in html and 'example 10 mg' in html
    assert 'ยอดใช้ 400 ใน 28 วัน' in html and '100 ต่อสัปดาห์' in html
    assert 'เป้าหมายคงคลัง 300' in html and '>150<' in html                    # 300 − 50 − 100
    assert 'พอใช้หลังเบิก' in html and '3.0 สัปดาห์' in html and '0.5 สัปดาห์' in html
    assert 'กลุ่ม ABC' in html and f'hx-get="{detail_url("ยาตัวอย่าง", "/history")}"' in html


def test_detail_follows_trial_values(logged, fake):
    fake.fact_rows = [fact_row('ยาตัวอย่าง', left=50, used=400, days=28)]
    html = logged.get(detail_url('ยาตัวอย่าง') + '?cycle=4&reserve=1&overstock=20').get_data(as_text=True)
    assert 'เป้าหมายคงคลัง 500' in html and '(รอบ 4 + สำรอง 1 สัปดาห์)' in html


def test_detail_shows_pack_count(logged, fake):
    fake.fact_rows = [fact_row('ยาแพ็ค', left=135, used=400, days=28, pack=500, ชื่อแพ็ค='กล่อง')]
    html = logged.get(detail_url('ยาแพ็ค')).get_data(as_text=True)
    assert '= 1 กล่อง × 500' in html and 'ก่อนปัด 165' in html


def test_detail_of_unknown_item_is_404(logged, fake):
    assert logged.get('/partials/item/1/999999').status_code == 404


def test_detail_requires_login(client):
    assert client.get('/partials/item/1/1').status_code in (302, 401)


def test_detail_history_shows_weeks_pending_and_receipts(logged, fake):
    from datetime import date, timedelta
    fake.fact_rows = [fact_row('ยาตัวอย่าง', left=50, used=900, days=63)]          # คำนวณ 100/สัปดาห์ ข้อมูล 9 สัปดาห์
    monday = date.today() - timedelta(days=date.today().weekday())
    fake.detail_rows = ([{'ส่วน': 'week', 'วันที่': monday - timedelta(weeks=i), 'จำนวน': Decimal(q), 'ได้แล้ว': None, 'ค้าง': None}
                         for i, q in ((4, 150), (3, 150), (2, 150), (1, 150), (0, 20))] +
                        [{'ส่วน': 'pending', 'วันที่': monday, 'จำนวน': Decimal(500), 'ได้แล้ว': Decimal(200), 'ค้าง': Decimal(300)},
                         {'ส่วน': 'receipt', 'วันที่': monday - timedelta(days=10), 'จำนวน': Decimal(1500), 'ได้แล้ว': None, 'ค้าง': None}])
    html = logged.get(detail_url('ยาตัวอย่าง', '/history')).get_data(as_text=True)
    assert html.count('class="wk-bar') == 5 and html.count('wk-bar is-partial') == 1
    assert 'มากกว่าค่าเฉลี่ยที่ใช้คำนวณ 50%' in html                           # 150 เทียบ 100
    assert '>300<' in html and '1,500' in html


def test_detail_history_is_cached_per_item(logged, fake):
    fake.fact_rows = [fact_row('ยาตัวอย่าง', left=50, used=400, days=28)]
    logged.get(detail_url('ยาตัวอย่าง', '/history'))
    logged.get(detail_url('ยาตัวอย่าง', '/history'))
    assert fake.count(fake.detail_text) == 1


def test_detail_history_when_hosxp_down_shows_a_message(logged, fake):
    fake.fact_rows = [fact_row('ยาตัวอย่าง', left=50, used=400, days=28)]
    logged.get('/need')                                                               # แผนอยู่ในแคชแล้ว
    fake.down = True
    resp = logged.get(detail_url('ยาตัวอย่าง', '/history'))
    assert resp.status_code == 200 and 'ดึงประวัติจาก HOSxP ไม่ได้' in resp.get_data(as_text=True)


def test_detail_history_never_errors_so_the_loading_box_is_always_replaced(logged, fake):
    fake.fact_rows = [fact_row('ยาตัวอย่าง', left=50, used=400, days=28)]
    resp = logged.get('/partials/item/1/999999/history')                          # ไม่พบรายการ
    assert resp.status_code == 200 and 'ดึงประวัติจาก HOSxP ไม่ได้' in resp.get_data(as_text=True)


def test_detail_passes_trial_values_on_to_the_history_request(logged, fake):
    fake.fact_rows = [fact_row('ยาตัวอย่าง', left=50, used=400, days=28)]
    html = logged.get(detail_url('ยาตัวอย่าง') + '?cycle=4&reserve=1&overstock=20').get_data(as_text=True)
    assert 'history?cycle=4&amp;reserve=1&amp;overstock=20' in html


# ── branding + modal header ──────────────────────────────────────
def test_topbar_has_the_logo_a_boxed_menu_and_a_favicon(logged, fake):
    html = logged.get('/need').get_data(as_text=True)
    top = html.split('<header class="topbar">')[1].split('</header>')[0]
    assert 'img/logo-64.png' in top and '<nav class="user"' in top and 'ออกจากระบบ' in top.split('<nav class="user"')[1]
    assert 'img/favicon-32.png' in html and 'href="data:,"' not in html


def test_login_page_shows_the_logo(client):
    html = client.get('/login').get_data(as_text=True)
    assert 'img/logo-192.png' in html


def test_detail_header_has_kicker_logo_dosage_icon_pattern_and_countup(logged, fake):
    fake.fact_rows = [fact_row('ยาฉีด', left=0, used=40, days=28, **{'หน่วย': 'vial'})]
    html = logged.get(detail_url('ยาฉีด')).get_data(as_text=True)
    head = html.split('<header class="modal-head')[1].split('</header>')[0]
    assert 'st-out' in html.split('<header class="modal-head')[1][:40]
    assert 'img/logo-64.png' in head and 'ห้องจ่ายยา' in head
    assert '#i-df-injection' in head and 'modal-pattern' in head
    assert 'data-countup="' in html


def test_detail_loading_box_is_a_skeleton_chart(logged, fake):
    fake.fact_rows = [fact_row('ยาตัวอย่าง', left=50, used=400, days=28)]
    html = logged.get(detail_url('ยาตัวอย่าง')).get_data(as_text=True)
    assert 'class="m-skeleton"' in html and html.count('class="sk-bar"') >= 6


def test_detail_history_draws_the_calc_average_line(logged, fake):
    from datetime import date, timedelta
    fake.fact_rows = [fact_row('ยาตัวอย่าง', left=50, used=900, days=63)]
    monday = date.today() - timedelta(days=date.today().weekday())
    fake.detail_rows = [{'ส่วน': 'week', 'วันที่': monday - timedelta(weeks=i), 'จำนวน': Decimal(q), 'ได้แล้ว': None, 'ค้าง': None}
                        for i, q in ((2, 200), (1, 100), (0, 50))]
    html = logged.get(detail_url('ยาตัวอย่าง', '/history')).get_data(as_text=True)
    assert 'class="wk-avg"' in html and 'y1="50.00"' in html                 # 100/สัปดาห์ จากแท่งสูงสุด 200


# ── ใกล้หมดอายุ / คลังหลัก (ADR 0006) ─────────────────────────────
def expiry_row(name, days_left, qty=10, value='100.00', item=None):
    from datetime import date, timedelta
    return {'คลังย่อย': 'ห้องจ่ายยา', 'ชื่อรายการ': name, 'หน่วย': 'vial', 'เลขที่ lot': f'L-{name}',
            'วันหมดอายุ': date.today() + timedelta(days=days_left), 'เหลือ (วัน)': days_left, 'คงเหลือ': qty,
            'มูลค่า': Decimal(value), 'รหัสรายการ': item or item_id(name), 'รหัสคลังย่อย': 1}


def test_expiry_tab_splits_expired_and_soon_with_a_count_on_the_tab(logged, fake):
    fake.expiry_rows = [expiry_row('เซรุ่มงูเห่า', -14, 6, '6757.92'), expiry_row('Nortriptyline 25mg', 13, 507, '481.65')]
    html = logged.get('/need').get_data(as_text=True)
    assert 'data-tab="expiry"' in html and re.search(r'id="tab-expiry-count">1<', html)          # จำนวน lot ที่หมดอายุแล้ว
    panel = html.split('data-panel="expiry"')[1].split('data-panel="summary"')[0]
    expired, soon = panel.split('หมดอายุภายใน 3 เดือน')
    assert 'เซรุ่มงูเห่า' in expired and 'หมดแล้ว 14 วัน' in expired and '6,757.92' in expired
    assert 'Nortriptyline 25mg' in soon and 'Nortriptyline 25mg' not in expired


def test_expiry_tab_uses_the_saved_number_of_months(app, logged, fake):
    app.extensions['pharmacy']['plan_settings'].save(planning_params(expire_months=6), 'admin1')
    logged.get('/need')
    sql, params = next(c for c in fake.calls if c[0] == fake.expiry_text)
    assert params['expire_months'] == 6


def test_expiry_outage_does_not_break_the_dashboard(logged, fake, monkeypatch):
    real = fake.fetch

    def flaky(sql, params=None):
        if sql in (fake.expiry_text, fake.main_text):
            from hosxp import HosxpError
            raise HosxpError('down')
        return real(sql, params)
    monkeypatch.setattr(fake, 'fetch', flaky)
    r = logged.get('/need')
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and 'ดึงข้อมูลวันหมดอายุจาก HOSxP ไม่ได้' in html and 'รายการที่ต้องเบิก' in html


def test_need_card_shows_main_store_stock_and_warns_when_short(logged, fake):
    fake.fact_rows = [fact_row('หมดของ', left=0, used=400, days=28)]
    fake.main_rows = [{'รหัสคลังย่อย': 1, 'รหัสรายการ': item_id('หมดของ'), 'รหัสคลังหลัก': 1, 'คลังหลัก': 'คลังยา', 'คลังหลักมี': 0}]
    html = logged.get('/need').get_data(as_text=True)
    card = html.split('<article class="need-card')[1].split('</article>')[0]
    assert 'คลังหลักมี' in card and 'is-short' in card and 'คลังหลักมีไม่พอ' in card


def planning_params(**kw):
    from dataclasses import replace
    return replace(planning.PlanParams(), **{k: Decimal(v) for k, v in kw.items()})


def test_overview_is_the_home_page_with_kpis_charts_and_todo_boxes(logged, fake):
    fake.fact_rows = status_facts()
    html = logged.get('/').get_data(as_text=True)
    for text in ('ต้องเบิกรอบนี้', 'ต้องเบิกด่วน', 'คลังหลักมีไม่พอ', 'มูลค่าคงคลัง', 'สถานะรายการ',
                 'มูลค่าเบิกสูงสุด', 'มูลค่าที่จะหมดอายุ', 'ต้องทำก่อน'):
        assert text in html
    assert 'class="donut"' in html and 'aria-current="page"' in html
    assert ' style=' not in html and '<script>' not in html          # CSP: ไม่มี inline style/script


def test_overview_partial_refreshes_itself(logged, fake):
    fake.fact_rows = status_facts()
    html = logged.get('/partials/overview').get_data(as_text=True)
    assert 'id="overview"' in html and 'hx-trigger="every 300s"' in html and '<html' not in html
