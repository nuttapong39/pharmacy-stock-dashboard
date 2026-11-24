"""ทดสอบไฟล์ sql/ กับ PostgreSQL 15 จริงใน Docker   รัน:  pytest -m pgsql tests/sql

ข้อมูลทดสอบ (pgdata.py) ออกแบบให้ครอบคลุม: ทั้ง 6 สถานะ, ÷3, Min/Max, ค้างเบิก, ปัดหน่วยบรรจุ, ยอดตั้งต้นจากใบ manual (ใบเก่า/ไม่อนุมัติ/เบิกเข้าก่อนวันที่ในใบ ไม่นับ), ยอดติดลบ, ใบเบิกที่พักไว้,
คลังย่อยอื่น (department_id = NULL ต้องแยกแถวต่อคลัง), ยอดใช้นอกช่วง 90 วัน, รายการคงเหลือ 0 และไม่มีการใช้ (ต้องไม่โผล่)
"""
from decimal import Decimal

import pytest

import config
import sqlfiles

pytestmark = pytest.mark.pgsql


def run(db, name, **override):
    h, settings = db
    q = sqlfiles.load_dir(config.SQL_DIR)[name]
    return h.fetch(q.text, q.bind({**settings.sql_params(), **override}))


def by_name(rows, col='ชื่อรายการ'):
    return {r[col]: r for r in rows}


PLAN = '02_คำนวณอัตราการใช้'
STOCK = '01_THOSxPInventoryStockDepartmentI'
CHECK = '03_ตรวจเทียบกับ_export'


# ── 02 วางแผนเบิก ────────────────────────────────────────────────
def test_plan_has_expected_items_only(db):
    names = set(by_name(run(db, PLAN)))
    assert names == {'Acyclovir 400 mg', 'Ceftriaxone 1G', 'Para 500', 'Omeprazole 20mg', 'ORS', 'เซรุ่มงูเห่า', 'ยาจ่ายก่อนรับเข้า'}
    assert 'รายการว่างเปล่า' not in names              # คงเหลือ 0 และไม่มีการใช้ใน 90 วัน → ตัดออก


def test_statuses_cover_all_six(db):
    got = {n: r['สถานะสต็อก'] for n, r in by_name(run(db, PLAN)).items()}
    assert got == {'Acyclovir 400 mg': 'เกิน Max', 'Ceftriaxone 1G': 'ต่ำกว่า Min', 'Para 500': 'หมด',
                   'Omeprazole 20mg': 'เพียงพอ', 'ORS': 'ใกล้ Min', 'เซรุ่มงูเห่า': 'ไม่มีการใช้',
                   'ยาจ่ายก่อนรับเข้า': 'หมด'}


def test_average_is_90_day_usage_divided_by_3_not_by_1(db):
    """จุดผิดของ sheet เดิม: Acyclovir ใช้ 90 วัน = 699 → เฉลี่ย/เดือน ต้อง 233 (ไม่ใช่ 699)"""
    acy = by_name(run(db, PLAN))['Acyclovir 400 mg']
    assert acy['ยอดใช้ 90 วัน'] == 699                 # ยอดใช้นอกช่วง 90 วัน (100) และของคลัง 2 ไม่นับ
    assert acy['ใช้เฉลี่ย/เดือน'] == Decimal('233.00')
    assert acy['Min stock'] == Decimal('233.00') and acy['Max stock'] == Decimal('699.00')
    assert acy['ใช้เฉลี่ย/สัปดาห์'] == Decimal('53.62')   # 233 ÷ 4.345 = 53.6249… ปัดเป็น 53.62
    # 1553 (ใบ manual ล่าสุดที่อนุมัติ) + 0 − 699 · ใบเก่า / ใบไม่อนุมัติ / เบิกเข้าก่อนวันที่ในใบ (999) / คลังอื่น ไม่นับ
    assert acy['ยอดคงเหลือปัจจุบัน'] == 854
    assert acy['มูลค่าคงเหลือ'] == Decimal('1366.40')
    assert acy['ใช้ได้อีก (เดือน)'] == Decimal('3.67') and acy['ควรเบิกเพิ่ม (หน่วย)'] == 0   # export HOSxP: 3.665


def test_need_to_restock_math(db):
    rows = by_name(run(db, PLAN))
    assert rows['Ceftriaxone 1G']['ควรเบิกเพิ่ม (หน่วย)'] == Decimal('826.00')      # Max 998 − คงเหลือ 172
    assert rows['Ceftriaxone 1G']['ควรเบิกเพิ่ม (ปัดบรรจุ)'] == 850                  # ขนาดบรรจุ 25 จากใบเบิก (100 ÷ 4) → ปัดขึ้น
    assert rows['Ceftriaxone 1G']['หน่วยบรรจุ'] == 'แพ็ค ละ 25 vial'
    assert rows['เซรุ่มงูเห่า']['ควรเบิกเพิ่ม (หน่วย)'] == 0                          # ไม่มีการใช้ → Max 0


def test_pack_size_rounding_applies_only_to_need(db):
    para = by_name(run(db, PLAN))['Para 500']
    assert para['ใช้เฉลี่ย/เดือน'] == Decimal('83.33') and para['Max stock'] == Decimal('250.00')   # ไม่ปัดเศษ
    assert para['ควรเบิกเพิ่ม (หน่วย)'] == Decimal('250.00')
    assert para['ควรเบิกเพิ่ม (ปัดบรรจุ)'] == 300                               # ปัดขึ้นเป็นทวีคูณของ 100
    assert para['หน่วยบรรจุ'] == 'กล่อง ละ 100 tablet'


def test_pending_requests_reduce_need_but_not_status(db):
    omp = by_name(run(db, PLAN))['Omeprazole 20mg']
    # ขอเบิก 500 จ่ายแล้ว 200 → ค้าง 300 · ใบที่ปิดแล้ว/ยกเลิก/พักไว้/เก่าเกิน 90 วัน ไม่นับ · ใบจ่ายที่ยกเลิกไม่หักออก
    assert omp['ยอดค้างเบิก'] == 300
    assert omp['ยอดคงเหลือปัจจุบัน'] == 500 and omp['ใช้เฉลี่ย/เดือน'] == Decimal('200.00')
    assert omp['ควรเบิกเพิ่ม (หน่วย)'] == 0            # Max 600 − 500 − 300 < 0 → 0
    assert omp['สถานะสต็อก'] == 'เพียงพอ'


def test_status_ignores_pending_requests(db):
    """ORS: คงเหลือ 110 ≤ Min×1.2 → ใกล้ Min แม้จะมีของค้างเบิก (ของที่ยังไม่มาไม่ทำให้สถานะดีขึ้น)"""
    assert by_name(run(db, PLAN))['ORS']['สถานะสต็อก'] == 'ใกล้ Min'


def test_negative_balance_is_kept_and_flagged(db):
    """จ่ายผู้ป่วยก่อนบันทึกรับเข้าระบบ → คำนวณได้ติดลบ: ไม่ปรับเป็น 0 เอง แต่จัดเป็น 'หมด' พร้อมหมายเหตุ"""
    row = by_name(run(db, PLAN))['ยาจ่ายก่อนรับเข้า']
    assert row['ยอดคงเหลือปัจจุบัน'] == -40 and row['สถานะสต็อก'] == 'หมด'
    assert 'ยอดติดลบ' in row['หมายเหตุ'] and 'ไม่มียอดตั้งต้น' in row['หมายเหตุ']
    assert row['มูลค่าคงเหลือ'] == 0                                  # มูลค่าไม่ติดลบ
    assert row['ควรเบิกเพิ่ม (หน่วย)'] == 80                          # Max 40 − (−40)
    assert by_name(run(db, PLAN))['Ceftriaxone 1G']['หมายเหตุ'] == ''
    assert row['ใช้ได้อีก (เดือน)'] is None                            # ติดลบ → ว่าง ไม่แสดง "-x.xx เดือน"
    assert by_name(run(db, PLAN))['Para 500']['ใช้ได้อีก (เดือน)'] == 0   # หมดพอดี (0) ยังแสดง 0


def test_balance_ignores_older_unapproved_and_pre_anchor_documents(db):
    acy = by_name(run(db, STOCK))['Acyclovir 400 mg']
    assert acy['ยอดรับ'] == 1553                                      # ใบ manual ล่าสุดที่อนุมัติ (ไม่ใช่ 5 / 99999 / +999)


def test_rows_are_ordered_by_urgency(db):
    order = [r['สถานะสต็อก'] for r in run(db, PLAN)]
    assert order == ['หมด', 'หมด', 'ต่ำกว่า Min', 'ใกล้ Min', 'เพียงพอ', 'เกิน Max', 'ไม่มีการใช้']
    assert [r['ลำดับ'] for r in run(db, PLAN)] == [1, 2, 3, 4, 5, 6, 7]


def test_item_type_names_are_joined(db):
    rows = by_name(run(db, PLAN))
    assert rows['ORS']['ชนิด'] == 'วัสดุการแพทย์ทั่วไป' and rows['Para 500']['ชนิด'] == 'เวชภัณฑ์ยา'


# ── พารามิเตอร์ ──────────────────────────────────────────────────
def test_department_null_lists_every_department_on_separate_rows(db):
    """NULL = ทุกคลังย่อย แต่ยอดนับ "ต่อรายการ ต่อคลังย่อย" (CONTEXT.md) จึงแยกบรรทัดต่อคลัง ไม่รวมข้ามคลัง"""
    acy = [r for r in run(db, PLAN, department_id=None) if r['ชื่อรายการ'] == 'Acyclovir 400 mg']
    by_dept = {r['คลังย่อย']: r for r in acy}
    assert set(by_dept) == {'ห้องจ่ายยา', 'กลุ่มงานการพยาบาล'}
    assert by_dept['ห้องจ่ายยา']['ยอดคงเหลือปัจจุบัน'] == 854 and by_dept['ห้องจ่ายยา']['ยอดใช้ 90 วัน'] == 699
    assert by_dept['กลุ่มงานการพยาบาล']['ยอดคงเหลือปัจจุบัน'] == 777
    assert by_dept['กลุ่มงานการพยาบาล']['ยอดใช้ 90 วัน'] == 5000


def test_department_filter_excludes_other_departments(db):
    rows = run(db, PLAN, department_id=2)
    assert {r['ชื่อรายการ'] for r in rows} == {'Acyclovir 400 mg'}
    assert rows[0]['ยอดคงเหลือปัจจุบัน'] == 777


def test_min_max_months_are_parameters(db):
    acy = by_name(run(db, PLAN, min_months=Decimal('2'), max_months=Decimal('4')))['Acyclovir 400 mg']
    assert acy['Min stock'] == Decimal('466.00') and acy['Max stock'] == Decimal('932.00')
    assert acy['สถานะสต็อก'] == 'เพียงพอ'               # 854 ระหว่าง Min×1.2 (559.2) กับ Max (932)


def test_days_parameter_changes_window_and_average(db):
    acy = by_name(run(db, PLAN, days=120))['Acyclovir 400 mg']
    assert acy['ยอดใช้ 90 วัน'] == 799                  # หัวคอลัมน์คงที่ แต่ค่าตามช่วงที่เลือก (เพิ่ม 100 ที่ 100 วันก่อน)
    assert acy['ใช้เฉลี่ย/เดือน'] == Decimal('199.75')  # 799 × 30 / 120


# ── 01 หน้าจอแบบ HOSxP ───────────────────────────────────────────
def test_stock_screen_matches_plan_numbers(db):
    stock = by_name(run(db, STOCK))
    assert set(stock) == set(by_name(run(db, PLAN)))
    acy = stock['Acyclovir 400 mg']
    assert acy['ยอดคงเหลือ'] == 854 and acy['อัตราการใช้ (90 วัน)'] == 699
    assert acy['มูลค่า'] == Decimal('1366.40')
    assert acy['ยอดรับ'] == 1553                        # export เดิม: Acyclovir ยอดรับ 1553
    assert acy['เฉลี่ยต่อเดือน'] == Decimal('233.0000') and acy['Max'] == Decimal('699.00') and acy['Min'] == Decimal('233.00')
    assert stock['Omeprazole 20mg']['ยอดรับ'] == 1100 and stock['Omeprazole 20mg']['ยอดคงเหลือ'] == 500   # 900 + เบิกเข้า 200
    assert stock['Para 500']['ยอดคงเหลือ'] == 0


def test_plan_and_stock_agree_for_every_item(db):
    plan, stock = by_name(run(db, PLAN)), by_name(run(db, STOCK))
    for name in plan:
        assert plan[name]['ยอดคงเหลือปัจจุบัน'] == stock[name]['ยอดคงเหลือ'], name
        assert plan[name]['ยอดใช้ 90 วัน'] == stock[name]['อัตราการใช้ (90 วัน)'], name
        assert plan[name]['มูลค่าคงเหลือ'].quantize(Decimal('0.01')) == stock[name]['มูลค่า'].quantize(Decimal('0.01')), name
        assert plan[name]['ยอดค้างเบิก'] == stock[name]['ยอดค้างเบิก'], name


# ── 03 ตรวจเทียบ ─────────────────────────────────────────────────
def test_check_query_totals(db):
    rows = {r['ชนิด']: r for r in run(db, CHECK)}
    total = rows['== รวมทั้งคลัง ==']
    assert total['จำนวนรายการ'] == 7 and total['รายการที่มีของ'] == 5          # Para หมดแล้ว · ยาจ่ายก่อนรับเข้าติดลบ
    assert total['มูลค่ารวม'] == Decimal('1366.40') + Decimal('516.00') + Decimal('1000.00') + Decimal('55.00') + Decimal('45000.00')
    assert total['ยอดใช้รวม 90 วัน'] == 699 + 998 + 250 + 600 + 300 + 40
    assert rows['วัสดุการแพทย์ทั่วไป']['จำนวนรายการ'] == 1 and rows['เวชภัณฑ์ยา']['จำนวนรายการ'] == 6


# ── ความปลอดภัยของการเชื่อมต่อ ───────────────────────────────────
def test_connection_is_read_only_and_writes_are_refused(db):
    h, _ = db
    st = h.status()
    assert st['read_only'] == 'on'
    from hosxp import HosxpError, ReadOnlyViolation
    with pytest.raises(ReadOnlyViolation):
        h.fetch('UPDATE stock_item SET item_name = $$x$$')
    # ชั้นที่ 2: แม้หลุด guard ระดับโค้ด ตัวเซสชันก็ต้องปฏิเสธการเขียนเอง
    with h._get_pool().connection() as conn:
        with pytest.raises(Exception, match='read-only'):
            conn.execute('CREATE TEMP TABLE should_fail (x int)')
        conn.rollback()
    assert h.fetch('SELECT count(*) AS n FROM stock_item')[0]['n'] == 8        # ข้อมูลไม่เปลี่ยน


# ── ข้อมูลการจ่ายยังไม่ถึง 90 วัน (ระบบเพิ่งเริ่มบันทึก) ──────────────────────
def test_average_uses_days_with_data_when_less_than_window(db):
    """คลัง 2 เริ่มมีการจ่ายเมื่อ 3 วันก่อน → ข้อมูล 4 วัน (นับรวมวันแรกและวันนี้): ใช้ 5000 → 5000 × 30 ÷ 4 = 37,500/เดือน
    คลัง 1 มีการจ่ายตั้งแต่ 200 วันก่อน → ใช้ครบ 90 วัน (ค่าเดิมไม่เปลี่ยน)"""
    rows = run(db, PLAN, department_id=None)
    acy = {r['คลังย่อย']: r for r in rows if r['ชื่อรายการ'] == 'Acyclovir 400 mg'}
    assert acy['กลุ่มงานการพยาบาล']['จำนวนวันที่มีข้อมูล'] == 4
    assert acy['กลุ่มงานการพยาบาล']['ใช้เฉลี่ย/เดือน'] == Decimal('37500.00')
    assert acy['ห้องจ่ายยา']['จำนวนวันที่มีข้อมูล'] == 90
    assert acy['ห้องจ่ายยา']['ใช้เฉลี่ย/เดือน'] == Decimal('233.00')
    stock = {r['คลังย่อย']: r for r in run(db, STOCK, department_id=None) if r['ชื่อรายการ'] == 'Acyclovir 400 mg'}
    assert stock['กลุ่มงานการพยาบาล']['Avg (วัน)'] == 4 and stock['กลุ่มงานการพยาบาล']['เฉลี่ยต่อเดือน'] == Decimal('37500.0000')
