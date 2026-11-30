"""สัญญาระหว่าง SQL กับหน้าเว็บ: ชื่อคอลัมน์ไทยที่โค้ด/template ใช้ ต้องมีเป็น alias ใน SQL จริง
(ถ้าแก้ชื่อคอลัมน์ใน sql/ แล้วลืมแก้หน้าเว็บ — test นี้จะล้มก่อนขึ้นเครื่องจริง)"""
import re
from pathlib import Path

import config
import data as data_mod
import planning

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


def test_plan_fact_columns_exist_in_sql_02():
    missing = [c for c in data_mod.PLAN_FACT_COLUMNS if c not in _aliases(_read(data_mod.PLAN_QUERY))]
    assert not missing, missing


def test_stock_columns_exist_in_sql_01():
    missing = [c for c in data_mod.STOCK_COLUMNS if c not in _aliases(_read(data_mod.STOCK_QUERY))]
    assert not missing, missing


def test_every_column_key_used_in_templates_exists():
    """คีย์ r['…'] ในเทมเพลตมาจากแถวแผน (planning.ROW_KEYS) หรือคอลัมน์ของ sql/01 เท่านั้น"""
    available = set(planning.ROW_KEYS) | set(planning.MINMAX_KEYS) | _aliases(_read(data_mod.STOCK_QUERY))
    used = set()
    for name in ('_need.html', '_items.html', '_overview.html'):
        used |= set(re.findall(r"r\['([^']+)'\]", (config.BASE_DIR / 'templates' / name).read_text(encoding='utf-8')))
    assert used, 'ไม่พบคอลัมน์ในเทมเพลต — regex ผิด?'
    used = {k for k in used if not k.startswith('_')}         # ค่าภายในของแถวแผน (_main_short ฯลฯ) ไม่ใช่คอลัมน์
    assert not (used - available), used - available


def test_planning_rows_have_exactly_the_documented_keys():
    fact = {planning.F_NAME: 'x', planning.F_LEFT: 5, planning.F_PENDING: 0, planning.F_USED: 10, planning.F_DAYS: 10,
            planning.F_HAS_BASE: True}
    row = planning.plan_rows([fact], planning.PlanParams(show_minmax=True))[0]
    assert {k for k in row if not k.startswith('_')} == set(planning.ROW_KEYS) | set(planning.MINMAX_KEYS)
    row = planning.plan_rows([fact], planning.PlanParams())[0]
    assert {k for k in row if not k.startswith('_')} == set(planning.ROW_KEYS)


def test_status_classes_cover_every_status():
    assert set(planning.STATUS_CLASS) == set(planning.STATUS_ORDER)


def test_sql_02_returns_facts_only_no_status_or_plan_math():
    """สูตรวางแผนอยู่ใน planning.py (ADR 0003) — SQL 02 ต้องไม่คำนวณสถานะ/เป้าหมายซ้ำ"""
    sql = _read(data_mod.PLAN_QUERY)
    code = chr(10).join(line.split('--', 1)[0] for line in sql.splitlines())
    for status in planning.STATUS_ORDER:
        assert f"'{status}'" not in code, status
    assert 'ceil(' not in code.lower() and 'weeks_per_month' not in code


def test_detail_columns_exist_in_sql_04():
    missing = [c for c in data_mod.DETAIL_COLUMNS if c not in _aliases(_read(data_mod.DETAIL_QUERY))]
    assert not missing, missing
