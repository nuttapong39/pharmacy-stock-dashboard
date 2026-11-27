"""เทียบยอดคงเหลือกับไฟล์ export คลังย่อยของ HOSxP (compare_export.py) — ไม่ต่อฐานข้อมูล"""
import io
from decimal import Decimal
from pathlib import Path

import openpyxl
import pytest

import compare_export as ce
from helpers import stock_row

REAL = Path(__file__).resolve().parent.parent / 'docs' / 'reference' / 'รายการสินค้าในคลังย่อย-2569-11-27.xls'
HEADER = ['ลำดับ', 'ชื่อรายการ', 'หน่วย', 'ชนิด', 'ยอดรับ', 'ยอดคงเหลือ', 'มูลค่า', 'อัตราการใช้']


def xlsx(rows, header=HEADER, title_rows=0):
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


def exp(name, left, used=0, recv=None, value=0):
    return ce.ExportRow(name=name, unit='tablet', kind='เวชภัณฑ์ยา', recv=Decimal(recv if recv is not None else left + used),
                        left=Decimal(left), value=Decimal(value), used=Decimal(used))


# ── อ่านไฟล์ ─────────────────────────────────────────────────────
def test_reads_the_real_hosxp_xls_export_with_thai_text():
    rows = ce.read_export(REAL.read_bytes(), REAL.name)
    assert len(rows) == 335                                                   # แถวสรุปท้ายไฟล์ (ไม่มีชื่อ) ไม่นับ
    assert sum(r.value for r in rows).quantize(Decimal('0.01')) == Decimal('1090060.34')
    by = {r.name: r for r in rows}
    acy = by['Acyclovir 400 mg']
    assert (acy.recv, acy.left, acy.used) == (1553, 474, 1079)
    assert 'ยาอมมะแว้ง (20เม็ด/ซอง)' in by                                    # ข้อความไทยใน .xls ถอดจาก cp874 ได้
    assert sum(1 for r in rows if r.kind == 'เวชภัณฑ์ยา') == 301


def test_reads_xlsx_and_finds_the_header_below_title_rows():
    data = xlsx([[1, 'Paracetamol 500mg', 'tablet', 'เวชภัณฑ์ยา', 100, 80, 24.5, 20],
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
        ce.read_export(xlsx([['x', 1]], header=['ชื่อรายการ', 'จำนวน']), 'other.xlsx')


# ── เทียบ ────────────────────────────────────────────────────────
def test_compare_classifies_each_item_and_explains_the_direction():
    export = [exp('ตรง', 100, used=10), exp('ใกล้', 1000), exp('Dash สูง', 100), exp('Dash ต่ำ', 3000), exp('HOSxP เท่านั้น', 5)]
    stock = [stock_row('ตรง', **{'ยอดคงเหลือ': 100, 'อัตราการใช้ (90 วัน)': 10}),
             stock_row('ใกล้', **{'ยอดคงเหลือ': 1015}),                        # ต่าง 1.5% → ใกล้เคียง
             stock_row('Dash สูง', **{'ยอดคงเหลือ': 580}),
             stock_row('Dash ต่ำ', **{'ยอดคงเหลือ': 500}),
             stock_row('Dashboard เท่านั้น', **{'ยอดคงเหลือ': -2})]
    rep = ce.compare(export, stock)
    assert (rep.exact, rep.close, rep.far) == (1, 1, 2)
    assert [p.name for p in rep.far_items] == ['Dash ต่ำ', 'Dash สูง']              # เรียงจากส่วนต่างมากไปน้อย
    low, high = rep.far_items
    assert low.diff == -2500 and 'รับเข้านอกใบเบิก' in low.hint
    assert high.diff == 480 and 'ลดยอดช่องทางอื่น' in high.hint
    assert [r.name for r in rep.only_hosxp] == ['HOSxP เท่านั้น']
    assert [r['ชื่อรายการ'] for r in rep.only_dashboard] == ['Dashboard เท่านั้น']
    assert rep.used_exact == 1 and rep.compared == 4
    assert rep.exact_pct == Decimal('25.0') and rep.passed is False


def test_names_are_matched_after_trimming_spaces():
    rep = ce.compare([exp('Amlodipine 5mg ', 10)], [stock_row(' Amlodipine 5mg', **{'ยอดคงเหลือ': 10})])
    assert rep.exact == 1 and not rep.only_hosxp and not rep.only_dashboard


def test_passes_at_98_percent_exact():
    export = [exp(f'ยา {i}', 10) for i in range(50)]
    stock = [stock_row(f'ยา {i}', **{'ยอดคงเหลือ': 10 if i else 99}) for i in range(50)]
    rep = ce.compare(export, stock)
    assert rep.exact_pct == Decimal('98.0') and rep.passed is True


def test_text_report_lists_the_summary_and_far_items():
    rep = ce.compare([exp('Trazodone 50mg', 2119)], [stock_row('Trazodone 50mg', **{'ยอดคงเหลือ': 15})])
    text = ce.text_report(rep)
    assert 'ตรงเป๊ะ 0 / 1' in text and 'Trazodone 50mg' in text and '-2,104' in text
