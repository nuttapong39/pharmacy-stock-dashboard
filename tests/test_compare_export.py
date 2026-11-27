"""เทียบยอดคงเหลือกับไฟล์ export คลังย่อยของ HOSxP (compare_export.py) — ไม่ต่อฐานข้อมูล"""
from decimal import Decimal
from pathlib import Path

import pytest

import compare_export as ce
from helpers import stock_row, xlsx_bytes

REAL = Path(__file__).resolve().parent.parent / 'docs' / 'reference' / 'รายการสินค้าในคลังย่อย-2569-11-27.xls'


def exp(name, left, value=0):
    return ce.ExportRow(name=name, unit='tablet', item_type='เวชภัณฑ์ยา', recv=Decimal(left),
                        left=Decimal(left), value=Decimal(value), used=Decimal(0))


def dash(name, left, value=0):
    return stock_row(name, **{'ยอดคงเหลือ': left, 'มูลค่า': Decimal(value)})


# ── อ่านไฟล์ ─────────────────────────────────────────────────────
def test_reads_the_real_hosxp_xls_export_with_thai_text():
    rows = ce.read_export(REAL.read_bytes(), REAL.name)
    assert len(rows) == 335                                                   # แถวสรุปท้ายไฟล์ (ไม่มีชื่อ) ไม่นับ
    assert sum(r.value for r in rows).quantize(Decimal('0.01')) == Decimal('1090060.34')
    by = {r.name: r for r in rows}
    acy = by['Acyclovir 400 mg']
    assert (acy.recv, acy.left, acy.used) == (1553, 474, 1079)
    assert 'ยาอมมะแว้ง (20เม็ด/ซอง)' in by                                    # ข้อความไทยใน .xls ถอดจาก cp874 ได้
    assert sum(1 for r in rows if r.item_type == 'เวชภัณฑ์ยา') == 301


def test_reads_xlsx_and_finds_the_header_below_title_rows():
    data = xlsx_bytes([[1, 'Paracetamol 500mg', 'tablet', 'เวชภัณฑ์ยา', 100, 80, 24.5, 20],
                       [None, None, None, None, None, None, 24.5, None]], title_rows=2)
    rows = ce.read_export(data, 'export.xlsx')
    assert rows == [ce.ExportRow('Paracetamol 500mg', 'tablet', 'เวชภัณฑ์ยา', Decimal(100), Decimal(80), Decimal('24.5'), Decimal(20))]


@pytest.mark.parametrize('data,name,message', [
    (b'hello', 'export.csv', 'ไฟล์ .xls หรือ .xlsx'),
    (b'not an excel file', 'export.xls', 'อ่านไฟล์ไม่ได้'),
    (b'not an excel file', 'export.xlsx', 'อ่านไฟล์ไม่ได้'),
])
def test_wrong_or_broken_files_give_a_thai_message(data, name, message):
    with pytest.raises(ce.ExportError, match=message):
        ce.read_export(data, name)


def test_a_sheet_without_the_hosxp_columns_is_rejected():
    with pytest.raises(ce.ExportError, match='ยอดคงเหลือ'):
        ce.read_export(xlsx_bytes([['x', 1]], header=['ชื่อรายการ', 'จำนวน']), 'other.xlsx')


# ── เทียบ ────────────────────────────────────────────────────────
def test_compare_classifies_each_item_and_tags_the_likely_cause():
    export = [exp('ตรง', 100), exp('ใกล้', 1000), exp('Dash สูง', 100), exp('Dash ต่ำ', 3000), exp('HOSxP เท่านั้น', 5)]
    stock = [dash('ตรง', 100), dash('ใกล้', 1015),                         # ต่าง 1.5% → ใกล้เคียง
             dash('Dash สูง', 580), dash('Dash ต่ำ', 500), dash('Dashboard เท่านั้น', -2)]
    rep = ce.compare(export, stock)
    assert (rep.exact, rep.close, rep.far) == (1, 1, 2)
    assert [p.name for p in rep.far_items] == ['Dash ต่ำ', 'Dash สูง']              # เรียงจากส่วนต่างมากไปน้อย
    low, high = rep.far_items
    assert low.diff == -2500 and low.band == ce.FAR and low.hint == ce.HINT_LOWER
    assert high.diff == 480 and high.hint == ce.HINT_HIGHER
    assert rep.pairs[0].hint == ''                                                  # ตรงเป๊ะ ไม่มีป้าย
    assert [r.name for r in rep.only_hosxp] == ['HOSxP เท่านั้น']
    assert [r['ชื่อรายการ'] for r in rep.only_dashboard] == ['Dashboard เท่านั้น']
    assert rep.compared == 4 and rep.exact_pct == Decimal('25.0') and rep.passed is False


def test_small_stock_off_by_two_units_counts_as_close():
    rep = ce.compare([exp('ยาเหลือน้อย', 5)], [dash('ยาเหลือน้อย', 3)])
    assert rep.close == 1                                                          # มักเป็นการจ่ายระหว่าง export กับอัปโหลด


def test_names_are_matched_after_trimming_spaces():
    rep = ce.compare([exp('Amlodipine 5mg ', 10)], [dash(' Amlodipine 5mg', 10)])
    assert rep.exact == 1 and not rep.only_hosxp and not rep.only_dashboard


def test_duplicate_names_are_never_dropped_silently():
    """ชื่อซ้ำ (เช่น ดึง Dashboard ทุกคลังย่อย) — จับคู่ทีละแถว ที่เกินไปอยู่ในส่วนมีฝั่งเดียว ไม่หายเงียบ"""
    rep = ce.compare([exp('ยาซ้ำ', 10), exp('ยาซ้ำ', 20), exp('ยาซ้ำ', 30)], [dash('ยาซ้ำ', 10), dash('ยาซ้ำ', 20)])
    assert rep.compared == 2 and rep.exact == 2
    assert [r.left for r in rep.only_hosxp] == [30]
    rep = ce.compare([exp('ยาซ้ำ', 10)], [dash('ยาซ้ำ', 10), dash('ยาซ้ำ', 99)])
    assert [r['ยอดคงเหลือ'] for r in rep.only_dashboard] == [99]


def test_report_totals_the_stock_value_of_both_sides():
    rep = ce.compare([exp('ก', 10, value='100.50'), exp('ข', 5, value='20')],
                     [dash('ก', 10, value='100.50'), dash('ค', 1, value='3.25')])
    assert rep.value_hosxp == Decimal('120.50') and rep.value_dashboard == Decimal('103.75')


def test_passes_at_98_percent_exact():
    export = [exp(f'ยา {i}', 10) for i in range(50)]
    stock = [dash(f'ยา {i}', 10 if i else 99) for i in range(50)]
    rep = ce.compare(export, stock)
    assert rep.exact_pct == Decimal('98.0') and rep.passed is True


def test_text_report_has_summary_values_causes_and_close_items():
    rep = ce.compare([exp('Trazodone 50mg', 2119, value='2754.70'), exp('Amlodipine 5mg', 1000)],
                     [dash('Trazodone 50mg', 15), dash('Amlodipine 5mg', 1010)])
    text = ce.text_report(rep)
    assert 'ตรงเป๊ะ 0 / 2' in text and 'มูลค่ารวม HOSxP 2,754.70' in text
    assert 'Trazodone 50mg' in text and '-2,104' in text and ce.HINT_LOWER in text
    assert 'ต่างเล็กน้อย' in text and 'Amlodipine 5mg' in text
    assert 'ยอดใช้' not in text                                                   # HOSxP สะสม vs Dashboard 90 วัน เทียบกันไม่ได้


def test_dashboard_columns_used_by_the_comparison_exist_in_sql_01():
    import data
    assert {ce.D_NAME, ce.D_UNIT, ce.D_LEFT, ce.D_VALUE} <= set(data.STOCK_COLUMNS)


def test_command_prints_a_thai_message_when_hosxp_is_down(monkeypatch, capsys):
    import manage
    from hosxp import HosxpError

    class Down:
        def __init__(self, settings):
            pass

        def fetch(self, *a, **k):
            raise HosxpError('ถาม HOSxP ไม่ได้: OperationalError')

        def close(self):
            pass

    settings = manage.config.load(env={'SECRET_KEY': 'x'})                        # ไม่อ่าน .env จริง
    monkeypatch.setattr(manage, 'Hosxp', Down)
    monkeypatch.setattr(manage.config, 'load', lambda: settings)
    assert manage.cmd_compare_export(str(REAL)) == 2
    assert 'ติดต่อ HOSxP ไม่ได้' in capsys.readouterr().out
