import pytest

from hosxp import ReadOnlyViolation, assert_select_only


@pytest.mark.parametrize('sql', [
    'SELECT 1',
    '  select * from officer',
    '-- ความเห็น\nWITH a AS (SELECT 1) SELECT * FROM a',
    "SELECT 'ต่ำกว่า Min' AS s, to_char(now(), 'DD/MM/YYYY')",
    'SELECT update_datetime, delete_flag FROM t',          # ชื่อคอลัมน์ที่มีคำต้องห้ามเป็นส่วนหนึ่ง
    'SELECT "update" FROM t',
    "SELECT 'DROP TABLE x' AS note",                       # อยู่ในสตริง ไม่ใช่คำสั่ง
    "SELECT 1 -- ; DELETE FROM x",                         # อยู่ในคอมเมนต์
])
def test_select_queries_are_allowed(sql):
    assert_select_only(sql)


@pytest.mark.parametrize('sql', [
    'UPDATE officer SET officer_active = $$N$$',
    'DELETE FROM officer',
    'INSERT INTO t VALUES (1)',
    'DROP TABLE officer',
    'TRUNCATE officer',
    'SELECT 1; DROP TABLE officer',
    'WITH x AS (DELETE FROM t RETURNING *) SELECT * FROM x',
    'COPY officer TO STDOUT',
    'GRANT ALL ON officer TO public',
    '',
])
def test_non_select_is_rejected(sql):
    with pytest.raises(ReadOnlyViolation):
        assert_select_only(sql)
