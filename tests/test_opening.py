"""ยอดยกมา (opening.py, ADR 0005) — คิดจากไฟล์ export แล้วเก็บใน SQLite ของแอป ไม่ต่อ HOSxP"""
from decimal import Decimal

import appdb
import compare_export as ce
import opening


def exp(name, recv):
    return ce.ExportRow(name=name, unit='tablet', item_type='เวชภัณฑ์ยา', recv=Decimal(recv),
                        left=Decimal(0), value=Decimal(0), used=Decimal(0))


def rec(item_id, name, draw=0, other=0):
    return {opening.R_ID: item_id, opening.R_NAME: name, opening.R_DRAW: Decimal(draw), opening.R_OTHER: Decimal(other)}


def test_opening_is_receipts_in_the_file_minus_receipts_the_database_knows():
    cal = opening.calibrate([exp('Acyclovir 400 mg', 1553), exp('Pioglitazone 30 mg', 13732), exp('Trazodone 50mg', 5083)],
                            [rec(599, 'Acyclovir 400 mg'), rec(866, ' Pioglitazone 30 mg ', other=1),
                             rec(925, 'Trazodone 50mg', draw=1500, other=2501), rec(1, 'ไม่อยู่ในไฟล์', draw=9)])
    assert cal.rows == ((599, 'Acyclovir 400 mg', 1553), (866, 'Pioglitazone 30 mg', 13731), (925, 'Trazodone 50mg', 1082))
    assert cal.matched == 3 and cal.total == 1553 + 13731 + 1082
    assert not (cal.unmatched or cal.ambiguous or cal.negative)


def test_items_without_opening_stock_are_not_stored():
    cal = opening.calibrate([exp('ยาอมมะแว้ง', 333)], [rec(963, 'ยาอมมะแว้ง', draw=280, other=53)])
    assert cal.rows == () and cal.matched == 1


def test_names_missing_or_duplicated_are_reported_not_guessed():
    cal = opening.calibrate(
        [exp('ไม่มีใน HOSxP', 5), exp('ชื่อซ้ำ', 10), exp('ซ้ำในไฟล์', 1), exp('ซ้ำในไฟล์', 2), exp('ซ้ำแต่รับเข้าตัวเดียว', 30)],
        [rec(1, 'ชื่อซ้ำ'), rec(2, 'ชื่อซ้ำ'), rec(3, 'ซ้ำในไฟล์'),
         rec(4, 'ซ้ำแต่รับเข้าตัวเดียว', draw=10), rec(5, 'ซ้ำแต่รับเข้าตัวเดียว')])
    assert cal.unmatched == ('ไม่มีใน HOSxP',)
    assert cal.ambiguous == ('ชื่อซ้ำ', 'ซ้ำในไฟล์')
    assert cal.rows == ((4, 'ซ้ำแต่รับเข้าตัวเดียว', 20),)          # ชื่อซ้ำใน HOSxP แต่เคยรับเข้าตัวเดียว → ใช้ตัวนั้น


def test_negative_opening_is_kept_and_flagged():
    """ยอดรับในไฟล์น้อยกว่าที่บันทึกแล้ว = ไฟล์เก่ากว่าใบเบิกล่าสุด — แจ้งให้ export ใหม่ แต่ยังคิดตามสูตร"""
    cal = opening.calibrate([exp('Amlodipine 5mg', 100)], [rec(614, 'Amlodipine 5mg', draw=150)])
    assert cal.rows == ((614, 'Amlodipine 5mg', -50),) and cal.negative == ('Amlodipine 5mg',)
    assert any('ติดลบ 1 รายการ' in line for line in opening.summary(cal))


def test_save_replaces_the_department_and_feeds_the_sql_params(tmp_path):
    db = tmp_path / 'a.sqlite'
    appdb.init(db)
    assert opening.params(db) == {'open_dept': None, 'open_item': None, 'open_qty': None}
    first = opening.Calibration(((599, 'Acyclovir', Decimal('1553')), (866, 'Pio', Decimal('0.5'))), 2, (), (), ())
    opening.save(db, 1, first, 'a.xls', 'admin1', now=100.0)
    opening.save(db, 2, opening.Calibration(((599, 'Acyclovir', Decimal(7)),), 1, (), (), ()), 'b.xls', 'admin1', now=150.0)
    opening.save(db, 1, opening.Calibration(((599, 'Acyclovir', Decimal(10)),), 1, (), (), ()), 'c.xls', 'editor1', now=200.0)
    assert opening.params(db) == {'open_dept': [1, 2], 'open_item': [599, 599], 'open_qty': [Decimal(10), Decimal(7)]}
    assert opening.last_set(db, 1) == {'source': 'c.xls', 'items': 1, 'total': '10', 'set_by': 'editor1', 'set_at': 200.0}
    assert opening.last_set(db, 3) is None


def test_missing_database_means_no_opening_stock(tmp_path):
    assert opening.params(tmp_path / 'none.sqlite')['open_qty'] is None
    assert opening.last_set(tmp_path / 'none.sqlite', 1) is None


def test_a_file_without_receipts_is_refused_instead_of_wiping_the_opening_stock():
    import pytest
    with pytest.raises(opening.OpeningError, match='ยอดรับ'):
        opening.calibrate([exp('Acyclovir 400 mg', 0)], [rec(599, 'Acyclovir 400 mg', draw=1000)])
