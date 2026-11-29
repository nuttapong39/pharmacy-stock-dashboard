from decimal import Decimal

import pytest

import config
import data as data_mod
import sqlfiles
from sqlfiles import SqlFileError

SAMPLE = """-- header
WITH params AS (
    -- params:begin
    SELECT 1::int       AS department_id,   -- ⚙️ NULL = ทุกคลังย่อย
           90::int      AS days,            -- ⚙️
           1.2::numeric AS near_min_factor
    -- params:end
)
SELECT department_id FROM params;
"""


def test_parse_replaces_literals_with_bind_placeholders():
    q = sqlfiles.parse('x', SAMPLE)
    assert '%(department_id)s::int AS department_id' in q.text
    assert '%(days)s::int AS days' in q.text
    assert '%(near_min_factor)s::numeric AS near_min_factor' in q.text
    assert '90::int' not in q.text                      # ค่าเดิมถูกแทนที่ ไม่เหลือค้าง
    assert '-- params:begin' not in q.text and '-- params:end' not in q.text   # บล็อกถูกแทนที่ทั้งก้อน
    assert 'SELECT department_id FROM params;' in q.text                       # ส่วนที่เหลือของ SQL ไม่ถูกแตะ


def test_defaults_come_from_the_file():
    q = sqlfiles.parse('x', SAMPLE)
    assert q.defaults == {'department_id': 1, 'days': 90, 'near_min_factor': Decimal('1.2')}
    assert q.param_names == ('department_id', 'days', 'near_min_factor')


def test_bind_prefers_overrides_even_when_none():
    q = sqlfiles.parse('x', SAMPLE)
    bound = q.bind({'department_id': None, 'days': 30, 'ignored_key': 1})
    assert bound == {'department_id': None, 'days': 30, 'near_min_factor': Decimal('1.2')}


def test_null_literal_is_supported():
    q = sqlfiles.parse('x', SAMPLE.replace('1::int       AS department_id', 'NULL::int AS department_id'))
    assert q.defaults['department_id'] is None


def test_percent_sign_is_rejected():
    with pytest.raises(SqlFileError, match='%'):
        sqlfiles.parse('x', SAMPLE + "\n-- ตัวอย่าง LIKE '%abc'\n")


def test_missing_markers_are_rejected():
    with pytest.raises(SqlFileError, match='params:begin'):
        sqlfiles.parse('x', 'SELECT 1;')


def test_unsupported_param_shape_is_rejected():
    bad = SAMPLE.replace('90::int      AS days', "'90'::text AS days")
    with pytest.raises(SqlFileError, match='รูปแบบพารามิเตอร์'):
        sqlfiles.parse('x', bad)


def test_duplicate_param_is_rejected():
    bad = SAMPLE.replace('90::int      AS days', '90::int AS department_id')
    with pytest.raises(SqlFileError, match='ซ้ำ'):
        sqlfiles.parse('x', bad)


# ── ไฟล์จริงในโฟลเดอร์ sql/ ──────────────────────────────────────
def test_real_sql_files_load_and_every_param_is_settable_from_env():
    queries = sqlfiles.load_dir(config.SQL_DIR)
    assert set(queries) >= {'01_THOSxPInventoryStockDepartmentI', '02_คำนวณอัตราการใช้', '03_ตรวจเทียบกับ_export'}
    settable = set(config.load(env={}).sql_params()) | set(data_mod.REQUEST_PARAMS)
    for name, q in queries.items():
        assert q.param_names, name
        assert set(q.param_names) <= settable, (name, set(q.param_names) - settable)
        assert '%' not in q.text.replace('%(', '').replace(')s', ''), name


def test_real_sql_files_are_select_only():
    from hosxp import assert_select_only
    for name, q in sqlfiles.load_dir(config.SQL_DIR).items():
        assert_select_only(q.text)


def test_sql_ทุกไฟล์แปลงเป็น_WIN874_ได้และคอมเมนต์ที่แปลงไม่ได้ถูกแทนด้วย_คำถาม():
    import config
    import sqlfiles
    for name, q in sqlfiles.load_dir(config.SQL_DIR).items():
        q.text.encode('cp874')


def test_sql_อักขระที่_WIN874_ไม่มีในโค้ดต้องแจ้งชัด():
    import pytest
    import sqlfiles
    base = "-- params:begin\nSELECT 1::int AS department_id\n-- params:end\n"
    assert '?' in sqlfiles.parse('x', base + "SELECT 1; -- a · b\n").text
    with pytest.raises(sqlfiles.SqlFileError, match='WIN874|cp874'):
        sqlfiles.parse('x', base + "SELECT 'a · b';\n")


def test_date_params_accept_null_or_an_iso_date_literal():
    sql = "WITH params AS (\n    -- params:begin\n    SELECT NULL::date AS data_start, '2026-10-16'::date AS other\n    -- params:end\n) SELECT 1"
    from datetime import date
    q = sqlfiles.parse('x', sql)
    assert q.defaults == {'data_start': None, 'other': date(2026, 10, 16)}
    assert '%(data_start)s::date AS data_start' in q.text


def test_config_reads_data_start_date():
    from datetime import date
    assert config.load(env={}).data_start is None
    assert config.load(env={'DATA_START_DATE': '2026-10-16'}).data_start == date(2026, 10, 16)
    assert config.load(env={}).sql_params()['data_start'] is None
    with pytest.raises(ValueError, match='DATA_START_DATE'):
        config.load(env={'DATA_START_DATE': '16/10/2569'})


def test_config_reads_hospital_name():
    assert config.load(env={}).hospital_name == ''
    assert config.load(env={'HOSPITAL_NAME': ' โรงพยาบาลเชียงกลาง '}).hospital_name == 'โรงพยาบาลเชียงกลาง'


def test_array_params_default_to_null_and_are_bound_as_arrays():
    sql = SAMPLE.replace('1.2::numeric AS near_min_factor', '1.2::numeric AS near_min_factor,\n           NULL::int[] AS open_item')
    q = sqlfiles.parse('x', sql)
    assert '%(open_item)s::int[] AS open_item' in q.text and q.defaults['open_item'] is None
    with pytest.raises(SqlFileError, match='array'):
        sqlfiles.parse('x', sql.replace('NULL::int[] AS open_item', '5::int[] AS open_item'))
