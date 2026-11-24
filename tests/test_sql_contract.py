"""สัญญาระหว่าง SQL กับหน้าเว็บ: ชื่อคอลัมน์ไทยที่โค้ด/template ใช้ ต้องมีเป็น alias ใน SQL จริง
(ถ้าแก้ชื่อคอลัมน์ใน sql/ แล้วลืมแก้หน้าเว็บ — test นี้จะล้มก่อนขึ้นเครื่องจริง)"""
import re
from pathlib import Path

import config
import data as data_mod

ALIAS = re.compile(r'AS\s+"([^"]+)"')


def _aliases(sql_text):
    return set(ALIAS.findall(sql_text))


def _read(name):
    return next(p for p in config.SQL_DIR.glob(name + '.sql')).read_text(encoding='utf-8')


def test_every_column_alias_fits_postgres_63_byte_identifier_limit():
    """PostgreSQL ตัดชื่อคอลัมน์ที่ยาวเกิน 63 ไบต์ทิ้งเงียบ ๆ (ไทยตัวละ 3 ไบต์) → หน้าเว็บ/Excel ได้ค่าว่างโดยไม่มี error
    (เคยเกิดจริงกับ 'ควรเบิกเพิ่ม (ปัดหน่วยบรรจุ)' = 78 ไบต์ — พบตอนทดสอบกับ PostgreSQL จริง)"""
    too_long = []
    for path in sorted(config.SQL_DIR.glob('*.sql')):
        code = '\n'.join(line.split('--', 1)[0] for line in path.read_text(encoding='utf-8').splitlines())
        for alias in ALIAS.findall(code):
            if len(alias.encode('utf-8')) > 63:
                too_long.append((path.name, alias, len(alias.encode('utf-8'))))
    assert not too_long, too_long


def test_plan_columns_exist_in_sql_02():
    missing = [c for c in data_mod.PLAN_COLUMNS if c not in _aliases(_read(data_mod.PLAN_QUERY))]
    assert not missing, missing


def test_stock_columns_exist_in_sql_01():
    missing = [c for c in data_mod.STOCK_COLUMNS if c not in _aliases(_read(data_mod.STOCK_QUERY))]
    assert not missing, missing


def test_every_column_key_used_in_templates_exists_in_sql():
    available = _aliases(_read(data_mod.PLAN_QUERY)) | _aliases(_read(data_mod.STOCK_QUERY))
    used = set()
    for name in ('_live.html',):
        used |= set(re.findall(r"r\['([^']+)'\]", (config.BASE_DIR / 'templates' / name).read_text(encoding='utf-8')))
    assert used, 'ไม่พบคอลัมน์ในเทมเพลต — regex ผิด?'
    assert not (used - available), used - available


def test_status_values_in_sql_match_python_constants():
    sql = _read(data_mod.PLAN_QUERY)
    for status in data_mod.STATUS_ORDER:
        assert f"'{status}'" in sql, status
    assert set(data_mod.STATUS_CLASS) == set(data_mod.STATUS_ORDER)
