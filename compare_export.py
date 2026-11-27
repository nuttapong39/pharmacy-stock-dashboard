"""เทียบยอดคงเหลือของ Dashboard กับไฟล์ export คลังย่อยของ HOSxP (หน้าจอ THOSxPInventoryStockDepartmentI)

ใช้เมื่อห้องยาสงสัยว่าตัวเลขไม่ตรงกับหน้าจอ HOSxP: export ไฟล์ แล้วเทียบผ่าน `manage.py compare-export <ไฟล์>`
หรือหน้า "เทียบยอดกับ HOSxP" (เปิดได้ในหน้าตั้งค่า) — โมดูลนี้ไม่มี I/O ฐานข้อมูล อ่านไฟล์จากไบต์ในหน่วยความจำเท่านั้น
ยอดคงเหลือต้องตรงกับ HOSxP ทุกหน่วย (CONTEXT.md) — เกณฑ์ผ่าน: ตรงเป๊ะอย่างน้อย 98% ของรายการที่มีทั้งสองฝั่ง

ไม่เทียบยอดใช้: "อัตราการใช้" ใน export เป็นยอดสะสม ส่วน Dashboard ใช้ยอด 90 วัน — คนละความหมาย
"""
import io
from collections import defaultdict, deque
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

PASS_PCT = Decimal('98')
# ต่างไม่เกิน 2% หรือไม่เกิน 2 หน่วย = ต่างเล็กน้อย (ยาที่เหลือน้อยต่าง 1–2 หน่วย มักเป็นการจ่ายระหว่างเวลา export กับเวลาเทียบ)
CLOSE_PCT = Decimal('0.02')
CLOSE_UNITS = Decimal('2')

EXACT, CLOSE, FAR = 'exact', 'close', 'far'

# ชื่อคอลัมน์ใน export ของ HOSxP → ชื่อฟิลด์ (ชื่อรายการ + ยอดคงเหลือ จำเป็น ที่เหลือไม่มีก็ได้)
HEADERS = {'ชื่อรายการ': 'name', 'หน่วย': 'unit', 'ชนิด': 'item_type', 'ยอดรับ': 'recv',
           'ยอดคงเหลือ': 'left', 'มูลค่า': 'value', 'อัตราการใช้': 'used'}
REQUIRED = ('ชื่อรายการ', 'ยอดคงเหลือ')
HEADER_SCAN_ROWS = 15
# คอลัมน์ของ sql/01 ที่ใช้เทียบ (ถ้าแก้ชื่อใน SQL ต้องแก้ที่นี่ — tests/test_sql_contract.py ตรวจชื่อคอลัมน์ของ 01)
D_NAME, D_UNIT, D_LEFT, D_VALUE = 'ชื่อรายการ', 'หน่วย', 'ยอดคงเหลือ', 'มูลค่า'

# ป้ายสาเหตุที่น่าจะเป็น (สั้น ใส่ในตาราง) — คำอธิบายเต็มอยู่ใน HINT_HELP
HINT_LOWER = 'รับเข้านอกใบเบิก?'
HINT_HIGHER = 'ลดยอดช่องทางอื่น?'
HINT_HELP = {
    HINT_LOWER: 'Dashboard ต่ำกว่า HOSxP — อาจมีรับเข้าที่ไม่ผ่านใบเบิก (รับเข้าด้วยมือ/รับโอน) ซึ่ง Dashboard ยังมองไม่เห็น',
    HINT_HIGHER: 'Dashboard สูงกว่า HOSxP — อาจมีลดยอดช่องทางอื่น (จ่ายให้หน่วยงาน/คืนยา) ซึ่ง Dashboard ยังมองไม่เห็น',
}
READ_ERROR = 'อ่านไฟล์ไม่ได้ — ต้องเป็นไฟล์ export จาก HOSxP ที่ไม่เสีย'


class ExportError(ValueError):
    """ไฟล์ที่อัปโหลดอ่านไม่ได้หรือไม่ใช่ export คลังย่อย (ข้อความภาษาไทยแสดงผู้ใช้ได้)"""


@dataclass(frozen=True)
class ExportRow:
    name: str
    unit: str
    item_type: str          # ชนิด (เวชภัณฑ์ยา / วัสดุ…)
    recv: Decimal           # ยอดรับ
    left: Decimal           # ยอดคงเหลือ
    value: Decimal          # มูลค่า
    used: Decimal           # อัตราการใช้ (ยอดสะสมของ HOSxP — ไม่ใช้เทียบ)


@dataclass(frozen=True)
class Pair:
    name: str
    unit: str
    hosxp: Decimal          # ยอดคงเหลือใน HOSxP
    dashboard: Decimal      # ยอดคงเหลือใน Dashboard
    diff: Decimal           # Dashboard − HOSxP
    band: str               # EXACT | CLOSE | FAR

    @property
    def hint(self):
        return '' if self.band == EXACT else (HINT_LOWER if self.diff < 0 else HINT_HIGHER)

    @property
    def unit_label(self):
        """หน่วยที่ต้องแสดงต่อท้ายชื่อ — ไม่แสดงซ้ำเมื่อชื่อมีหน่วยอยู่แล้ว (เช่น "Syringe … ; 100 ชิ้น")"""
        return '' if not self.unit or self.unit in self.name else self.unit


@dataclass
class Report:
    pairs: list = field(default_factory=list)
    only_hosxp: list = field(default_factory=list)          # ExportRow
    only_dashboard: list = field(default_factory=list)      # แถวของ sql/01
    value_hosxp: Decimal = Decimal(0)                       # มูลค่ารวมทุกแถวในไฟล์
    value_dashboard: Decimal = Decimal(0)                   # มูลค่ารวมทุกแถวของ Dashboard

    def _in(self, band):
        return [p for p in self.pairs if p.band == band]

    def _by_size(self, band):
        return sorted(self._in(band), key=lambda p: (-abs(p.diff), p.name))

    @property
    def compared(self):
        return len(self.pairs)

    @property
    def exact(self):
        return len(self._in(EXACT))

    @property
    def close(self):
        return len(self._in(CLOSE))

    @property
    def far(self):
        return len(self._in(FAR))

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
        return self._by_size(FAR)

    @property
    def close_items(self):
        return self._by_size(CLOSE)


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
        raise ExportError(READ_ERROR) from exc
    return [[_thai(v) if isinstance(v, str) else v for v in sheet.row_values(r)] for r in range(sheet.nrows)]


def _xlsx_rows(data):
    import openpyxl
    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise ExportError(READ_ERROR) from exc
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
        out.append(ExportRow(name=name, unit=str(cell(row, 'unit') or '').strip(),
                             item_type=str(cell(row, 'item_type') or '').strip(),
                             recv=_num(cell(row, 'recv')), left=_num(cell(row, 'left')),
                             value=_num(cell(row, 'value')), used=_num(cell(row, 'used'))))
    return out


# ── เทียบ ────────────────────────────────────────────────────────
def _band(diff, base):
    if diff == 0:
        return EXACT
    return CLOSE if abs(diff) <= max(CLOSE_UNITS, abs(base) * CLOSE_PCT) else FAR


def compare(export_rows, stock_rows):
    """export_rows = [ExportRow] · stock_rows = แถวของ sql/01 (ยอดคงเหลือแบบหน้าจอ HOSxP)

    จับคู่ด้วยชื่อรายการ (ตัดช่องว่างหัวท้าย) ทีละแถวตามลำดับ — ชื่อซ้ำไม่หาย แถวที่เกินอยู่ในส่วน "มีฝั่งเดียว"
    """
    waiting = defaultdict(deque)
    for r in stock_rows:
        waiting[str(r[D_NAME]).strip()].append(r)
    rep = Report(value_hosxp=sum((e.value for e in export_rows), Decimal(0)),
                 value_dashboard=sum((_num(r.get(D_VALUE)) for r in stock_rows), Decimal(0)))
    for e in export_rows:
        queue = waiting.get(e.name.strip())
        if not queue:
            rep.only_hosxp.append(e)
            continue
        d = queue.popleft()
        left = _num(d.get(D_LEFT))
        diff = left - e.left
        rep.pairs.append(Pair(name=e.name.strip(), unit=e.unit or d.get(D_UNIT) or '', hosxp=e.left, dashboard=left,
                              diff=diff, band=_band(diff, e.left)))
    rep.only_dashboard = [r for queue in waiting.values() for r in queue]
    return rep


def _fmt(value):
    return f'{value:,.0f}' if value == value.to_integral_value() else f'{value:,.2f}'


def text_report(rep, limit=60):
    """รายงานแบบข้อความ (คำสั่ง manage.py compare-export)"""
    lines = [
        f'ตรงเป๊ะ {rep.exact} / {rep.compared} รายการ ({rep.exact_pct}%) — เกณฑ์ผ่าน {PASS_PCT}%: {"ผ่าน" if rep.passed else "ยังไม่ผ่าน"}',
        f'ต่างเล็กน้อย (ไม่เกิน 2% หรือ 2 หน่วย) {rep.close} · ต่างมาก {rep.far}',
        f'มีเฉพาะใน HOSxP {len(rep.only_hosxp)} · มีเฉพาะใน Dashboard {len(rep.only_dashboard)}',
        f'มูลค่ารวม HOSxP {_fmt(rep.value_hosxp)} บาท · Dashboard {_fmt(rep.value_dashboard)} บาท',
    ]

    def pair_lines(title, items):
        if not items:
            return []
        out = ['', f'{title} (ต่าง = Dashboard − HOSxP):']
        for p in items[:limit]:
            out.append(f'  {p.name[:45]:<45} HOSxP {_fmt(p.hosxp):>9}  Dashboard {_fmt(p.dashboard):>9}'
                       f'  ต่าง {_fmt(p.diff):>8}  {p.hint}')
        if len(items) > limit:
            out.append(f'  … อีก {len(items) - limit} รายการ')
        return out

    lines += pair_lines('ต่างมาก', rep.far_items)
    lines += pair_lines('ต่างเล็กน้อย', rep.close_items)
    if rep.far_items or rep.close_items:
        lines += ['', 'ความหมายของป้าย:'] + [f'  {k} = {v}' for k, v in HINT_HELP.items()]
    if rep.only_hosxp:
        lines += ['', 'มีเฉพาะใน HOSxP (Dashboard ไม่เห็นการรับเข้า):']
        lines += [f'  {e.name} — {_fmt(e.left)} {e.unit}' for e in rep.only_hosxp]
    if rep.only_dashboard:
        lines += ['', 'มีเฉพาะใน Dashboard (export ของ HOSxP ไม่มีรายการนี้ — ส่วนใหญ่คงเหลือ 0 หรือติดลบ):']
        lines += [f'  {r[D_NAME]} — {_fmt(_num(r.get(D_LEFT)))}' for r in rep.only_dashboard]
    return '\n'.join(lines)
