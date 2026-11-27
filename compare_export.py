"""เทียบยอดคงเหลือของ Dashboard กับไฟล์ export คลังย่อยของ HOSxP (หน้าจอ THOSxPInventoryStockDepartmentI)

ใช้เมื่อห้องยาสงสัยว่าตัวเลขไม่ตรงกับหน้าจอ HOSxP: export ไฟล์ แล้วเทียบผ่าน `manage.py compare-export <ไฟล์>`
หรือหน้า "เทียบยอดกับ HOSxP" (เปิดได้ในหน้าตั้งค่า) — โมดูลนี้ไม่มี I/O ฐานข้อมูล อ่านไฟล์จากไบต์ในหน่วยความจำเท่านั้น
ยอดคงเหลือต้องตรงกับ HOSxP ทุกหน่วย (CONTEXT.md) — เกณฑ์ผ่าน: ตรงเป๊ะอย่างน้อย 98% ของรายการที่มีทั้งสองฝั่ง
"""
import io
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

PASS_PCT = Decimal('98')
CLOSE_PCT = Decimal('0.02')                 # ต่างไม่เกิน 2% (หรือไม่เกิน 2 หน่วย) = ใกล้เคียง
CLOSE_UNITS = Decimal('2')

# ชื่อคอลัมน์ใน export ของ HOSxP → ชื่อฟิลด์ (ชื่อรายการ + ยอดคงเหลือ จำเป็น ที่เหลือไม่มีก็ได้)
HEADERS = {'ชื่อรายการ': 'name', 'หน่วย': 'unit', 'ชนิด': 'kind', 'ยอดรับ': 'recv',
           'ยอดคงเหลือ': 'left', 'มูลค่า': 'value', 'อัตราการใช้': 'used'}
REQUIRED = ('ชื่อรายการ', 'ยอดคงเหลือ')
HEADER_SCAN_ROWS = 15

HINT_LOWER = 'Dashboard ต่ำกว่า — อาจมีรับเข้านอกใบเบิก (รับเข้าด้วยมือ/รับโอน) ที่ Dashboard ยังมองไม่เห็น'
HINT_HIGHER = 'Dashboard สูงกว่า — อาจมีลดยอดช่องทางอื่น (จ่ายให้หน่วยงาน/คืนยา) ที่ Dashboard ยังมองไม่เห็น'


class ExportError(ValueError):
    """ไฟล์ที่อัปโหลดอ่านไม่ได้หรือไม่ใช่ export คลังย่อย (ข้อความภาษาไทยแสดงผู้ใช้ได้)"""


@dataclass(frozen=True)
class ExportRow:
    name: str
    unit: str
    kind: str
    recv: Decimal
    left: Decimal
    value: Decimal
    used: Decimal


@dataclass(frozen=True)
class Pair:
    name: str
    unit: str
    hosxp: Decimal
    dashboard: Decimal
    diff: Decimal                           # Dashboard − HOSxP
    kind: str                               # exact | close | far
    used_hosxp: Decimal
    used_dashboard: Decimal

    @property
    def hint(self):
        return '' if self.kind == 'exact' else (HINT_LOWER if self.diff < 0 else HINT_HIGHER)


@dataclass
class Report:
    pairs: list = field(default_factory=list)
    only_hosxp: list = field(default_factory=list)          # ExportRow
    only_dashboard: list = field(default_factory=list)      # แถวของ sql/01

    def _count(self, kind):
        return sum(1 for p in self.pairs if p.kind == kind)

    @property
    def compared(self):
        return len(self.pairs)

    @property
    def exact(self):
        return self._count('exact')

    @property
    def close(self):
        return self._count('close')

    @property
    def far(self):
        return self._count('far')

    @property
    def used_exact(self):
        return sum(1 for p in self.pairs if p.used_hosxp == p.used_dashboard)

    @property
    def exact_pct(self):
        if not self.pairs:
            return Decimal('0.0')
        return (Decimal(self.exact) * 100 / self.compared).quantize(Decimal('0.1'))

    @property
    def passed(self):
        return bool(self.pairs) and self.exact_pct >= PASS_PCT

    @property
    def far_items(self):
        return sorted((p for p in self.pairs if p.kind == 'far'), key=lambda p: (-abs(p.diff), p.name))

    @property
    def close_items(self):
        return sorted((p for p in self.pairs if p.kind == 'close'), key=lambda p: (-abs(p.diff), p.name))


# ── อ่านไฟล์ ─────────────────────────────────────────────────────
def _thai(text):
    """export .xls ของ HOSxP เก็บข้อความไทยเป็นไบต์ cp874 แต่ xlrd ถอดเป็น latin-1 → แปลงกลับ (ข้อความอังกฤษไม่เปลี่ยน)"""
    try:
        return text.encode('latin-1').decode('cp874')
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text


def _num(value):
    if value in (None, ''):
        return Decimal(0)
    try:
        return Decimal(str(value).replace(',', ''))
    except InvalidOperation:
        return Decimal(0)


def _xls_rows(data):
    import xlrd
    try:
        sheet = xlrd.open_workbook(file_contents=data).sheet_by_index(0)
    except Exception as exc:                                   # xlrd ไม่มีชนิด error กลางสำหรับไฟล์เสีย
        raise ExportError('อ่านไฟล์ไม่ได้ — ต้องเป็นไฟล์ export จาก HOSxP ที่ไม่เสีย') from exc
    return [[_thai(v) if isinstance(v, str) else v for v in sheet.row_values(r)] for r in range(sheet.nrows)]


def _xlsx_rows(data):
    import openpyxl
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise ExportError('อ่านไฟล์ไม่ได้ — ต้องเป็นไฟล์ export จาก HOSxP ที่ไม่เสีย') from exc
    try:
        return [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    finally:
        wb.close()


def read_export(data, filename):
    """ไบต์ของไฟล์ .xls/.xlsx → [ExportRow] ตามลำดับในไฟล์ (แถวที่ไม่มีชื่อรายการ เช่น แถวรวมท้ายไฟล์ ไม่นับ)"""
    ext = (filename or '').lower().rsplit('.', 1)[-1]
    if ext == 'xls':
        table = _xls_rows(data)
    elif ext == 'xlsx':
        table = _xlsx_rows(data)
    else:
        raise ExportError('ต้องเป็นไฟล์ .xls หรือ .xlsx ที่ export จากหน้าจอคลังย่อยของ HOSxP')
    for i, row in enumerate(table[:HEADER_SCAN_ROWS]):
        titles = [str(v).strip() if v is not None else '' for v in row]
        if all(t in titles for t in REQUIRED):
            cols = {HEADERS[t]: j for j, t in enumerate(titles) if t in HEADERS}
            break
    else:
        raise ExportError('ไม่พบคอลัมน์ "ชื่อรายการ" และ "ยอดคงเหลือ" — ต้องเป็นไฟล์ export จากหน้าจอคลังย่อยของ HOSxP')

    def cell(row, key):
        j = cols.get(key)
        return row[j] if j is not None and j < len(row) else None

    out = []
    for row in table[i + 1:]:
        name = str(cell(row, 'name') or '').strip()
        if not name:
            continue
        out.append(ExportRow(name=name, unit=str(cell(row, 'unit') or '').strip(), kind=str(cell(row, 'kind') or '').strip(),
                             recv=_num(cell(row, 'recv')), left=_num(cell(row, 'left')),
                             value=_num(cell(row, 'value')), used=_num(cell(row, 'used'))))
    return out


# ── เทียบ ────────────────────────────────────────────────────────
def _kind(diff, base):
    if diff == 0:
        return 'exact'
    return 'close' if abs(diff) <= max(CLOSE_UNITS, abs(base) * CLOSE_PCT) else 'far'


def compare(export_rows, stock_rows):
    """export_rows = [ExportRow] · stock_rows = แถวของ sql/01 (ยอดคงเหลือแบบหน้าจอ HOSxP) — จับคู่ด้วยชื่อรายการ"""
    dash = {}
    for r in stock_rows:
        dash.setdefault(str(r['ชื่อรายการ']).strip(), r)
    rep = Report()
    seen = set()
    for e in export_rows:
        key = e.name.strip()
        d = dash.get(key)
        if d is None:
            rep.only_hosxp.append(e)
            continue
        seen.add(key)
        left = _num(d.get('ยอดคงเหลือ'))
        diff = left - e.left
        rep.pairs.append(Pair(name=e.name, unit=e.unit or d.get('หน่วย') or '', hosxp=e.left, dashboard=left, diff=diff,
                              kind=_kind(diff, e.left), used_hosxp=e.used, used_dashboard=_num(d.get('อัตราการใช้ (90 วัน)'))))
    rep.only_dashboard = [r for n, r in dash.items() if n not in seen]
    return rep


def _n(value):
    return f'{value:,.0f}' if value == value.to_integral_value() else f'{value:,.2f}'


def text_report(rep, far_limit=60):
    """รายงานแบบข้อความ (คำสั่ง manage.py compare-export)"""
    lines = [
        f'ตรงเป๊ะ {rep.exact} / {rep.compared} รายการ ({rep.exact_pct}%) — เกณฑ์ผ่าน {PASS_PCT}%: {"ผ่าน" if rep.passed else "ยังไม่ผ่าน"}',
        f'ต่างเล็กน้อย (ไม่เกิน 2% หรือ 2 หน่วย) {rep.close} · ต่างมาก {rep.far} · ยอดใช้ตรงกัน {rep.used_exact} / {rep.compared}',
        f'มีเฉพาะใน HOSxP {len(rep.only_hosxp)} · มีเฉพาะใน Dashboard {len(rep.only_dashboard)}',
    ]
    if rep.far_items:
        lines += ['', 'รายการที่ต่างมาก (Dashboard − HOSxP):']
        for p in rep.far_items[:far_limit]:
            lines.append(f'  {p.name[:45]:<45} HOSxP {_n(p.hosxp):>9}  Dashboard {_n(p.dashboard):>9}  ต่าง {_n(p.diff):>8}')
        if len(rep.far_items) > far_limit:
            lines.append(f'  … อีก {len(rep.far_items) - far_limit} รายการ')
    if rep.only_hosxp:
        lines += ['', 'มีเฉพาะใน HOSxP (Dashboard ไม่เห็นการรับเข้า):']
        lines += [f'  {e.name} — {_n(e.left)} {e.unit}' for e in rep.only_hosxp]
    if rep.only_dashboard:
        lines += ['', 'มีเฉพาะใน Dashboard (HOSxP ไม่แสดงรายการที่คงเหลือ ≤ 0):']
        lines += [f'  {r["ชื่อรายการ"]} — {_n(_num(r.get("ยอดคงเหลือ")))}' for r in rep.only_dashboard]
    return '\n'.join(lines)
