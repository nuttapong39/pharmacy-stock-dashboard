"""ส่งออก Excel: รายการ "ควรเบิกเพิ่ม" ไว้ทำใบเบิกต่อ (ตัวเลขเป็นตัวเลข หัวคอลัมน์ไทย)"""
import io
from datetime import datetime
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import data

# (หัวคอลัมน์ใน Excel, คอลัมน์จาก SQL 02, ความกว้าง, เป็นตัวเลขหรือไม่)
COLUMNS = (
    ('ลำดับ', None, 7, False),
    ('ชื่อรายการ', data.C_NAME, 46, False),
    ('หน่วย', data.C_UNIT, 11, False),
    ('ชนิด', data.C_TYPE, 20, False),
    ('ยอดคงเหลือ', data.C_LEFT, 13, True),
    ('ยอดค้างเบิก', data.C_PENDING, 13, True),
    ('ใช้เฉลี่ย/เดือน', data.C_AVG_MONTH, 15, True),
    ('Max stock', data.C_MAX, 12, True),
    ('ควรเบิกเพิ่ม (หน่วย)', data.C_NEED, 19, True),
    ('ควรเบิกเพิ่ม (ปัดบรรจุ)', data.C_NEED_PACK, 26, True),
    ('หน่วยบรรจุ', data.C_PACK, 22, False),
    ('สถานะ', data.C_STATUS, 14, False),
    ('หมายเหตุ', data.C_NOTE, 34, False),
)


def _text(cell, value):
    cell.value = value
    if isinstance(value, str) and value[:1] == '=':     # openpyxl ถือข้อความขึ้นต้น "=" เป็นสูตร → บังคับเป็นข้อความ
        cell.data_type = 's'


def thai_datetime(epoch):
    d = datetime.fromtimestamp(epoch)
    return f'{d.day:02d}/{d.month:02d}/{d.year + 543} {d:%H:%M}'


def plan_workbook(plan_rows, department_label, fetched_at):
    """รายการที่ควรเบิกเพิ่ม > 0 เรียงตามความเร่งด่วน (ตามลำดับจาก SQL) → bytes ของไฟล์ .xlsx"""
    rows = [r for r in plan_rows if isinstance(r.get(data.C_NEED_PACK), (int, float, Decimal))
            and r[data.C_NEED_PACK] > 0]
    wb = Workbook()
    ws = wb.active
    ws.title = 'ควรเบิกเพิ่ม'
    ws['A1'] = f'รายการควรเบิกเพิ่มจากคลังหลัก — {department_label}'
    ws['A1'].font = Font(bold=True, size=13)
    ws['A2'] = f'ข้อมูล ณ {thai_datetime(fetched_at)} · {len(rows)} รายการ'

    head_fill = PatternFill('solid', fgColor='1F4E5F')
    for ci, (title, _, width, _) in enumerate(COLUMNS, start=1):
        c = ws.cell(row=4, column=ci, value=title)
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = head_fill
        c.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        ws.column_dimensions[get_column_letter(ci)].width = width
    ws.row_dimensions[4].height = 32

    for ri, row in enumerate(rows, start=5):
        for ci, (_, col, _, numeric) in enumerate(COLUMNS, start=1):
            cell = ws.cell(row=ri, column=ci)
            if col is None:
                cell.value = ri - 4
                continue
            v = row.get(col)
            if numeric:
                cell.value = float(v) if isinstance(v, (int, float, Decimal)) else None
                cell.number_format = '#,##0.00' if col in (data.C_AVG_MONTH, data.C_MAX, data.C_NEED) else '#,##0'
            else:
                _text(cell, v if v is not None else '')
    ws.freeze_panes = 'C5'
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
