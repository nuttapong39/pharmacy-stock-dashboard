"""โหลดไฟล์ sql/*.sql ที่ผู้ใช้รันตรวจใน Navicat แล้วใช้ไฟล์เดียวกันนี้ในแอป (ADR 0001)

ในไฟล์ .sql มีบล็อกค่าตั้งอยู่ระหว่างบรรทัด marker:

    WITH params AS (
        -- params:begin
        SELECT 1::int AS department_id, 90::int AS days
        -- params:end
    ),

แอปจะแทนค่าตัวเลขในบล็อกด้วย bind parameter (%(department_id)s::int ...) — ค่าไม่เคยถูกต่อเป็นข้อความ SQL
ถ้าแก้ค่าในไฟล์ .sql ตรง ๆ ค่านั้นกลายเป็น "ค่าเริ่มต้น" ที่ใช้เมื่อ .env ไม่ได้ระบุ
"""
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

BEGIN = '-- params:begin'
END = '-- params:end'
# ชนิด array (เช่น int[]) ใช้ได้เฉพาะค่าเริ่มต้น NULL — แอปส่งรายการเข้ามาเอง (ยอดยกมา ADR 0005)
_ITEM = re.compile(r"^(?P<lit>NULL|-?\d+(?:\.\d+)?|'\d{4}-\d{2}-\d{2}')::(?P<type>[a-z]+(?:\[\])?)\s+AS\s+(?P<name>[a-z_][a-z0-9_]*)$", re.I)


class SqlFileError(ValueError):
    """ไฟล์ .sql ไม่ตรงรูปแบบที่แอปรองรับ (ข้อความภาษาไทยแสดงได้)"""


@dataclass(frozen=True)
class SqlQuery:
    name: str
    text: str                 # พร้อมส่งให้ psycopg (มี %(name)s)
    defaults: dict            # ค่าที่เขียนไว้ในไฟล์ .sql

    @property
    def param_names(self):
        return tuple(self.defaults)

    def bind(self, overrides):
        """คืน dict ที่มีครบทุก key ของบล็อก params — ใช้ค่าจาก overrides ก่อน ไม่มีก็ใช้ค่าในไฟล์"""
        return {k: (overrides[k] if k in overrides else v) for k, v in self.defaults.items()}


def _literal(text):
    if text.upper() == 'NULL':
        return None
    if text.startswith("'"):                       # '2026-10-16'::date
        return date.fromisoformat(text.strip("'"))
    return Decimal(text) if '.' in text else int(text)


_DB_CODEC = 'cp874'    # รหัสอักขระของฐานข้อมูล HOSxP (WIN874)


def parse(name, sql):
    if '%' in sql:
        raise SqlFileError(f'{name}: พบอักขระ % ในไฟล์ SQL — ห้ามใช้ (จะชนกับ placeholder ของ psycopg) '
                           'ให้เขียน LIKE/format ด้วยวิธีอื่น')
    lines = sql.splitlines()
    try:
        b = next(i for i, ln in enumerate(lines) if ln.strip() == BEGIN)
        e = next(i for i, ln in enumerate(lines) if ln.strip() == END)
    except StopIteration:
        raise SqlFileError(f'{name}: ไม่พบบรรทัด "{BEGIN}" / "{END}"') from None
    if e <= b:
        raise SqlFileError(f'{name}: marker params อยู่ผิดลำดับ')

    body = []
    for ln in lines[b + 1:e]:
        code = ln.split('--', 1)[0].strip()
        if code:
            body.append(code)
    joined = ' '.join(body)
    joined = re.sub(r'^SELECT\s+', '', joined, flags=re.I)
    items = [x.strip() for x in joined.split(',') if x.strip()]
    if not items:
        raise SqlFileError(f'{name}: บล็อก params ว่าง')

    defaults, select_parts = {}, []
    for item in items:
        m = _ITEM.match(item)
        if not m:
            raise SqlFileError(f'{name}: รูปแบบพารามิเตอร์ต้องเป็น  <ตัวเลข|NULL|วันที่ YYYY-MM-DD ในเครื่องหมายคำพูดเดี่ยว>::<type> AS <ชื่อ>  แต่พบ: {item!r}')
        pname = m.group('name').lower()
        if m.group('type').endswith('[]') and m.group('lit').upper() != 'NULL':
            raise SqlFileError(f'{name}: พารามิเตอร์ชนิด array ต้องมีค่าเริ่มต้นเป็น NULL: {item!r}')
        if pname in defaults:
            raise SqlFileError(f'{name}: พารามิเตอร์ซ้ำ: {pname}')
        defaults[pname] = _literal(m.group('lit'))
        select_parts.append(f'%({pname})s::{m.group("type").lower()} AS {pname}')

    indent = re.match(r'\s*', lines[b]).group(0)
    new_lines = lines[:b] + [f'{indent}SELECT ' + ', '.join(select_parts)] + lines[e + 1:]
    # ฐานข้อมูล HOSxP เป็น WIN874: ข้อความ SQL ที่ส่งไปต้องแปลงเป็น WIN874 ได้ทั้งก้อน
    # - คอมเมนต์: อักขระที่ไม่มีใน WIN874 (· → ≤ ⚠ ฯลฯ) แทนด้วย ? (ไม่กระทบการทำงาน)
    # - โค้ด/ข้อความใน SQL: ห้ามมี ถ้ามีให้แจ้งชัด ๆ แทนที่จะให้เซิร์ฟเวอร์ตอบ error ภายหลัง
    cleaned = []
    for n, ln in enumerate(new_lines, 1):
        code, sep, comment = ln.partition('--')
        try:
            code.encode(_DB_CODEC)
        except UnicodeEncodeError as exc:
            raise SqlFileError(f'{name} บรรทัด {n}: อักขระ {code[exc.start]!r} ใช้ใน SQL ไม่ได้ '
                               f'(ฐานข้อมูลเป็น {_DB_CODEC}) — ย้ายไปไว้ในคอมเมนต์หรือใช้ตัวอักษรอื่น') from None
        comment = comment.encode(_DB_CODEC, errors='replace').decode(_DB_CODEC)
        cleaned.append(code + sep + comment)
    new_lines = cleaned
    return SqlQuery(name=name, text='\n'.join(new_lines) + '\n', defaults=defaults)


def load_dir(directory):
    """โหลดทุกไฟล์ *.sql ในโฟลเดอร์ → dict[ชื่อไฟล์ไม่รวมนามสกุล] = SqlQuery"""
    result = {}
    for path in sorted(Path(directory).glob('*.sql')):
        result[path.stem] = parse(path.stem, path.read_text(encoding='utf-8'))
    return result
