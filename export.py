"""ส่งออก Excel 3 ชีต — ตัวเลขเป็นตัวเลข หัวคอลัมน์ไทย ใช้ค่าที่เห็นบนจอ (รวมค่าทดลอง) และพิมพ์ค่าที่ใช้คำนวณไว้หัวไฟล์

  สรุป            ค่าที่ใช้คำนวณ + ตัวเลขรวม + ตารางสรุปตามสถานะ/ชนิด/ABC + รายการวิกฤตและมูลค่าเบิกสูงสุด
  ต้องเบิกรอบนี้    เฉพาะรายการที่ควรเบิกเพิ่ม > 0 เรียงตามความเร่งด่วน (ไว้ทำใบเบิกต่อ)
  ข้อมูลทั้งหมด     ทุกรายการ ทุกคอลัมน์ (กรอง/เรียงใน Excel ได้)
"""
import io
from datetime import datetime
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import planning as pl

HEAD_FILL = PatternFill('solid', fgColor='1F4E5F')
SECTION_FILL = PatternFill('solid', fgColor='E3F4EF')
FMT_INT, FMT_1, FMT_2 = '#,##0', '#,##0.0', '#,##0.00'

# (หัวคอลัมน์, key ของแถวแผน, ความกว้าง, ชนิด: text | rank | int | d1 | d2)
CORE_COLUMNS = (
    ('ลำดับ', pl.C_RANK, 7, 'rank'),
    ('ชื่อรายการ', pl.C_NAME, 46, 'text'),
    ('หน่วย', pl.C_UNIT, 11, 'text'),
    ('ชนิด', pl.C_TYPE, 20, 'text'),
    ('สถานะ', pl.C_STATUS, 13, 'text'),
    ('ยอดคงเหลือ', pl.C_LEFT, 13, 'int'),
    ('ยอดค้างเบิก', pl.C_PENDING, 13, 'int'),
    ('ใช้/เดือน', pl.C_MONTH, 12, 'd1'),
    ('ใช้/สัปดาห์', pl.C_WEEK, 12, 'd1'),
    ('เป้าหมายคงคลัง', pl.C_TARGET, 15, 'int'),
    ('ควรเบิกเพิ่ม (หน่วย)', pl.C_NEED_RAW, 19, 'int'),
    ('ควรเบิกเพิ่ม (ปัดบรรจุ)', pl.C_NEED, 22, 'int'),
    ('คลังหลักมี', pl.C_MAIN, 13, 'int'),
    ('หน่วยบรรจุ', pl.C_PACK, 22, 'text'),
    ('พอใช้ (สัปดาห์)', pl.C_WEEKS, 15, 'd1'),
    ('ราคา/หน่วย (บาท)', pl.C_PRICE, 15, 'd2'),
    ('มูลค่าคงคลัง (บาท)', pl.C_VALUE, 18, 'd2'),
    ('มูลค่าเบิก (บาท)', pl.C_NEED_VALUE, 16, 'd2'),
    ('มูลค่าส่วนเกิน (บาท)', pl.C_EXCESS, 19, 'd2'),
    ('มูลค่าการใช้/เดือน (บาท)', pl.C_USE_VALUE, 22, 'd2'),
    ('กลุ่ม ABC', pl.C_ABC, 10, 'text'),
    ('หมายเหตุ', pl.C_NOTE, 40, 'text'),
)
MINMAX_COLUMNS = (
    ('Min stock', pl.C_MIN, 12, 'd1'),
    ('Max stock', pl.C_MAX, 12, 'd1'),
    ('ควรเบิกเพิ่ม (Min/Max)', pl.C_NEED_MINMAX, 22, 'int'),
)
# ชีต "ต้องเบิกรอบนี้" ตัดคอลัมน์ที่ไม่จำเป็นต่อการทำใบเบิกออก
NEED_KEYS = (pl.C_RANK, pl.C_NAME, pl.C_UNIT, pl.C_TYPE, pl.C_STATUS, pl.C_LEFT, pl.C_PENDING, pl.C_WEEK, pl.C_TARGET,
             pl.C_NEED_RAW, pl.C_NEED, pl.C_MAIN, pl.C_PACK, pl.C_WEEKS, pl.C_PRICE, pl.C_NEED_VALUE, pl.C_NOTE)


def _text(cell, value):
    cell.value = value
    if isinstance(value, str) and value[:1] == '=':     # openpyxl ถือข้อความขึ้นต้น "=" เป็นสูตร → บังคับเป็นข้อความ
        cell.data_type = 's'


def _number(value):
    return float(value) if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool) else None


def thai_datetime(epoch):
    d = datetime.fromtimestamp(epoch)
    return f'{d.day:02d}/{d.month:02d}/{d.year + 543} {d:%H:%M}'


def _plain(value):
    return format(Decimal(value).normalize(), 'f')


def _head(ws, row, titles, widths=None):
    for ci, title in enumerate(titles, start=1):
        c = ws.cell(row=row, column=ci, value=title)
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = HEAD_FILL
        c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        if widths:
            ws.column_dimensions[get_column_letter(ci)].width = widths[ci - 1]
    ws.row_dimensions[row].height = 32


def _put(cell, value, kind):
    if kind == 'text':
        _text(cell, '' if value is None else value)
        return
    cell.value = _number(value)
    cell.number_format = {'int': FMT_INT, 'd1': FMT_1, 'd2': FMT_2, 'rank': '0'}[kind]


def _params_line(params, standard, data_days):
    trial = 'ค่าทดลอง (ต่างจากค่ามาตรฐาน)' if params != standard else 'ค่ามาตรฐาน'
    return (f'ค่าที่ใช้คำนวณ ({trial}): รอบการเบิก {_plain(params.cycle_weeks)} สัปดาห์ · สัปดาห์สำรอง {_plain(params.reserve_weeks)} · '
            f'เกณฑ์เกินคลัง {_plain(params.overstock_weeks)} สัปดาห์ · อัตราการใช้จากข้อมูล {data_days} วัน')


def _table_sheet(ws, title, subtitle, params_line, columns, rows):
    ws['A1'] = title
    ws['A1'].font = Font(bold=True, size=13)
    ws['A2'] = subtitle
    ws['A3'] = params_line
    _head(ws, 4, [c[0] for c in columns], [c[2] for c in columns])
    for ri, row in enumerate(rows, start=5):
        for ci, (_, key, _, kind) in enumerate(columns, start=1):
            _put(ws.cell(row=ri, column=ci), row.get(key), kind)
    ws.freeze_panes = 'C5'
    if rows:
        ws.auto_filter.ref = f'A4:{get_column_letter(len(columns))}{4 + len(rows)}'


def _section(ws, row, title):
    c = ws.cell(row=row, column=1, value=title)
    c.font = Font(bold=True)
    for ci in range(1, 7):
        ws.cell(row=row, column=ci).fill = SECTION_FILL
    return row + 1


def _summary_sheet(ws, summary, params, standard, label, fetched_at, data_days):
    ws['A1'] = f'Dashboard แผนเบิกยาจากคลังหลัก — {label}'
    ws['A1'].font = Font(bold=True, size=14)
    ws['A2'] = f'ข้อมูล ณ {thai_datetime(fetched_at)} · {summary["total_items"]} รายการ'
    ws['A3'] = _params_line(params, standard, data_days)
    for col, width in zip('ABCDEF', (38, 18, 20, 20, 20, 20)):
        ws.column_dimensions[col].width = width

    r = _section(ws, 5, 'ภาพรวมรอบเบิกนี้')
    kpis = (('ต้องเบิกรอบนี้ (รายการ)', summary['need_items'], FMT_INT),
            ('วิกฤต: หมด / พอใช้ไม่ถึง 1 สัปดาห์ (รายการ)', summary['critical_items'], FMT_INT),
            ('มูลค่าเบิก (บาท)', summary['need_value'], FMT_2),
            ('เกินคลัง (รายการ)', summary['overstock_items'], FMT_INT),
            ('มูลค่าส่วนเกิน (บาท)', summary['excess_value'], FMT_2),
            ('ไม่มีการใช้ (รายการ)', summary['idle_items'], FMT_INT),
            ('มูลค่าคงคลังรวม (บาท)', summary['stock_value'], FMT_2),
            ('ต้องเบิกแต่ไม่ทราบราคา (รายการ) — ไม่นับในมูลค่าเบิก', summary['unknown_price_need'], FMT_INT),
            ('ยอดติดลบ (รายการ)', summary['negative_items'], FMT_INT))
    for name, value, fmt in kpis:
        ws.cell(row=r, column=1, value=name)
        c = ws.cell(row=r, column=2, value=_number(value))
        c.number_format = fmt
        r += 1

    r = _section(ws, r + 1, 'สรุปตามสถานะ')
    _head(ws, r, ['สถานะ', 'จำนวนรายการ', 'มูลค่าคงคลัง (บาท)', 'มูลค่าเบิก (บาท)'])
    r += 1
    for b in summary['by_status']:
        ws.cell(row=r, column=1, value=b['status'])
        for ci, (v, fmt) in enumerate(((b['count'], FMT_INT), (b['stock_value'], FMT_2), (b['need_value'], FMT_2)), start=2):
            ws.cell(row=r, column=ci, value=_number(v)).number_format = fmt
        r += 1
    ws.cell(row=r, column=1, value='รวม').font = Font(bold=True)
    for ci, (v, fmt) in enumerate(((summary['total_items'], FMT_INT), (summary['stock_value'], FMT_2),
                                   (summary['need_value'], FMT_2)), start=2):
        c = ws.cell(row=r, column=ci, value=_number(v))
        c.number_format, c.font = fmt, Font(bold=True)

    r = _section(ws, r + 2, 'สรุปตามชนิด')
    _head(ws, r, ['ชนิด', 'จำนวนรายการ', 'ต้องเบิก (รายการ)', 'มูลค่าคงคลัง (บาท)', 'มูลค่าเบิก (บาท)'])
    r += 1
    for t in summary['by_type']:
        ws.cell(row=r, column=1, value=t['type'])
        for ci, (v, fmt) in enumerate(((t['count'], FMT_INT), (t['need_items'], FMT_INT), (t['stock_value'], FMT_2),
                                       (t['need_value'], FMT_2)), start=2):
            ws.cell(row=r, column=ci, value=_number(v)).number_format = fmt
        r += 1

    r = _section(ws, r + 1, 'กลุ่ม ABC (ตามมูลค่าการใช้/เดือน)')
    _head(ws, r, ['กลุ่ม', 'จำนวนรายการ', 'มูลค่าการใช้/เดือน (บาท)', 'ต้องเบิก (รายการ)'])
    r += 1
    for g in summary['by_abc']:
        ws.cell(row=r, column=1, value=g['abc'])
        for ci, (v, fmt) in enumerate(((g['count'], FMT_INT), (g['use_value'], FMT_2), (g['need_items'], FMT_INT)), start=2):
            ws.cell(row=r, column=ci, value=_number(v)).number_format = fmt
        r += 1
    ws.cell(row=r, column=1, value='A = รายการที่รวมกันได้ราว 80% แรกของมูลค่าการใช้ · B = ถึง 95% · C = ที่เหลือ')

    r = _section(ws, r + 2, f'รายการวิกฤต (พอใช้น้อยที่สุดก่อน) {len(summary["critical"])} จาก {summary["critical_total"]} รายการ')
    _head(ws, r, ['ชื่อรายการ', 'คงเหลือ', 'พอใช้ (สัปดาห์)', 'ควรเบิกเพิ่ม', 'หน่วย'])
    r += 1
    for row in summary['critical']:
        _text(ws.cell(row=r, column=1), row[pl.C_NAME])
        for ci, (key, fmt) in enumerate(((pl.C_LEFT, FMT_INT), (pl.C_WEEKS, FMT_1), (pl.C_NEED, FMT_INT)), start=2):
            ws.cell(row=r, column=ci, value=_number(row[key])).number_format = fmt
        _text(ws.cell(row=r, column=5), row[pl.C_UNIT] or '')
        r += 1

    r = _section(ws, r + 1, f'{len(summary["top_value"])} รายการมูลค่าเบิกสูงสุด')
    _head(ws, r, ['ชื่อรายการ', 'ควรเบิกเพิ่ม', 'พอใช้ (สัปดาห์)', 'สถานะ', 'มูลค่าเบิก (บาท)'])
    r += 1
    for row in summary['top_value']:
        _text(ws.cell(row=r, column=1), row[pl.C_NAME])
        ws.cell(row=r, column=2, value=_number(row[pl.C_NEED])).number_format = FMT_INT
        ws.cell(row=r, column=3, value=_number(row[pl.C_WEEKS])).number_format = FMT_1
        _text(ws.cell(row=r, column=4), row[pl.C_STATUS])
        ws.cell(row=r, column=5, value=_number(row[pl.C_NEED_VALUE])).number_format = FMT_2
        r += 1

    hidden = summary.get('unstocked_rows') or []
    if hidden:
        r = _section(ws, r + 1, f'วัสดุที่ไม่ได้ถือสต็อก (ซ่อนจากแผน) {len(hidden)} รายการ')
        ws.cell(row=r, column=1, value='ไม่ใช่ยา และไม่เคยรับเข้าคลังย่อย — ไม่นับในตัวเลขและชีตอื่นของไฟล์นี้')
        r += 1
        _head(ws, r, ['ชื่อรายการ', 'หน่วย', 'ยอดใช้', 'ยอดคงเหลือ', 'คลังย่อย'])
        r += 1
        for f in hidden:
            _text(ws.cell(row=r, column=1), f.get(pl.F_NAME))
            _text(ws.cell(row=r, column=2), f.get(pl.F_UNIT) or '')
            ws.cell(row=r, column=3, value=_number(f.get(pl.F_USED))).number_format = FMT_INT
            ws.cell(row=r, column=4, value=_number(f.get(pl.F_LEFT))).number_format = FMT_INT
            _text(ws.cell(row=r, column=5), f.get(pl.F_DEPT) or '')
            r += 1


def plan_workbook(rows, summary, params, standard, department_label, fetched_at, data_days):
    """rows, summary = planning.plan(facts, params) → bytes ของไฟล์ .xlsx"""
    columns = CORE_COLUMNS + (MINMAX_COLUMNS if params.show_minmax else ())
    params_line = _params_line(params, standard, data_days)
    stamp = f'ข้อมูล ณ {thai_datetime(fetched_at)}'

    wb = Workbook()
    _summary_sheet(wb.active, summary, params, standard, department_label, fetched_at, data_days)
    wb.active.title = 'สรุป'

    need_rows = [r for r in rows if r[pl.C_NEED] > 0]
    need_columns = tuple(c for c in columns if c[1] in NEED_KEYS)
    need_columns += tuple(c for c in columns if c[1] == pl.C_NEED_MINMAX)
    ws = wb.create_sheet('ต้องเบิกรอบนี้')
    _table_sheet(ws, f'รายการต้องเบิกรอบนี้จากคลังหลัก — {department_label}', f'{stamp} · {len(need_rows)} รายการ (เรียงตามความเร่งด่วน)',
                 params_line, need_columns, need_rows)

    ws = wb.create_sheet('ข้อมูลทั้งหมด')
    _table_sheet(ws, f'ข้อมูลทุกรายการ — {department_label}', f'{stamp} · {len(rows)} รายการ', params_line, columns, rows)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
