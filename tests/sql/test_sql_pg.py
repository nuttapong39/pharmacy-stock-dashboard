"""ทดสอบไฟล์ sql/ กับ PostgreSQL 15 จริงใน Docker   รัน:  pytest -m pgsql tests/sql

ข้อมูลทดสอบ (pgdata.py) ออกแบบให้ครอบคลุม: ทั้ง 6 สถานะ, ÷3, Min/Max, ค้างเบิก, ปัดหน่วยบรรจุ, บัญชีสะสม (ยอดยกมา/รับเข้าอื่น/ใบไม่อนุมัติ/หน่วยงานออกหน่วย), ยอดติดลบ, ใบเบิกที่พักไว้,
คลังย่อยอื่น (department_id = NULL ต้องแยกแถวต่อคลัง), ยอดใช้นอกช่วง 90 วัน, รายการคงเหลือ 0 และไม่มีการใช้ (ต้องไม่โผล่)
"""
from decimal import Decimal

import pytest

import config
import planning
import sqlfiles
from pgdata import OPENING

pytestmark = pytest.mark.pgsql


def run(db, name, **override):
    """รัน sql/ แบบเดียวกับแอป: ค่าจาก .env + ยอดยกมา (แอปส่งจาก SQLite — ที่นี่ใช้ชุด OPENING ของ pgdata)"""
    h, settings = db
    q = sqlfiles.load_dir(config.SQL_DIR)[name]
    return h.fetch(q.text, q.bind({**settings.sql_params(), **OPENING, **override}))


def by_name(rows, col='ชื่อรายการ'):
    return {r[col]: r for r in rows}


PLAN = '02_คำนวณอัตราการใช้'
STOCK = '01_THOSxPInventoryStockDepartmentI'
CHECK = '03_ตรวจเทียบกับ_export'


# ── 02 ข้อเท็จจริงรายยาสำหรับวางแผนเบิก (สูตรวางแผนอยู่ใน planning.py — ทดสอบที่ tests/test_planning.py) ──
def test_plan_has_expected_items_only(db):
    names = set(by_name(run(db, PLAN)))
    assert names == {'Acyclovir 400 mg', 'Ceftriaxone 1G', 'Para 500', 'Omeprazole 20mg', 'ORS', 'เซรุ่มงูเห่า', 'ยาจ่ายก่อนรับเข้า',
                     'ไม้ค้ำยัน No.46', 'Tramadol 50mg'}                                   # วัสดุไม่ถือสต็อก: ส่งมาพร้อม flag ให้แอปซ่อน
    assert 'รายการว่างเปล่า' not in names              # คงเหลือ 0 และไม่มีการใช้ใน 90 วัน → ตัดออก


def test_columns_are_exactly_the_documented_facts(db):
    rows = run(db, PLAN)
    assert set(rows[0]) == set(planning.FACT_COLUMNS)


def test_acyclovir_facts(db):
    acy = by_name(run(db, PLAN))['Acyclovir 400 mg']
    assert acy['ยอดใช้'] == 699                        # ยอดใช้นอกช่วง 90 วัน (100) และของคลัง 2 ไม่นับ
    assert acy['จำนวนวันที่มีข้อมูล'] == 90
    # ยอดยกมา 654 + เบิกเข้า 999 − จ่ายทั้งหมด 799 · ใบไม่อนุมัติ (ตัด 500) / คลังอื่น ไม่นับ
    assert acy['ยอดคงเหลือ'] == 854 and acy['ยอดค้างเบิก'] == 0
    assert acy['ราคาต่อหน่วย'] == Decimal('1.6') and acy['มียอดตั้งต้น'] is True


def test_pack_size_comes_from_latest_request_or_item_master(db):
    rows = by_name(run(db, PLAN))
    assert rows['Ceftriaxone 1G']['ขนาดบรรจุ'] == 25                      # ใบเบิกบอกจำนวนแพ็ค: 100 ÷ 4
    assert rows['Para 500']['ขนาดบรรจุ'] == 100 and rows['Para 500']['ชื่อแพ็ค'] == 'กล่อง'     # จากข้อมูลหลักของรายการ


def test_pending_requests_are_summed_for_open_documents_only(db):
    omp = by_name(run(db, PLAN))['Omeprazole 20mg']
    # ขอเบิก 500 จ่ายแล้ว 200 → ค้าง 300 · ใบที่ปิดแล้ว/ยกเลิก/พักไว้/เก่าเกิน 90 วัน ไม่นับ · ใบจ่ายที่ยกเลิกไม่หักออก
    assert omp['ยอดค้างเบิก'] == 300
    assert omp['ยอดคงเหลือ'] == 500 and omp['ยอดใช้'] == 600


def test_negative_balance_is_kept_without_price(db):
    """จ่ายผู้ป่วยก่อนบันทึกรับเข้าระบบ → คำนวณได้ติดลบ: ไม่ปรับเป็น 0 เอง และไม่ทราบราคา (ไม่มีใบ manual)"""
    row = by_name(run(db, PLAN))['ยาจ่ายก่อนรับเข้า']
    assert row['ยอดคงเหลือ'] == -40 and row['ราคาต่อหน่วย'] is None and row['มียอดตั้งต้น'] is False
    assert row['ยอดใช้'] == 40


def test_item_type_names_are_joined(db):
    rows = by_name(run(db, PLAN))
    assert rows['ORS']['ชนิด'] == 'วัสดุการแพทย์ทั่วไป' and rows['Para 500']['ชนิด'] == 'เวชภัณฑ์ยา'
    assert rows['ไม้ค้ำยัน No.46']['ชนิด'] is None                    # ชนิด 4 ไม่มีชื่อใน stock_item_type (เหมือนข้อมูลจริง)


def test_plan_facts_flag_only_materials_never_received(db):
    """วัสดุที่ไม่ได้ถือสต็อก = ไม่ใช่ยา + ไม่เคยรับเข้า (CONTEXT.md) — ยาที่ไม่เคยรับเข้าต้องไม่ถูกตั้ง flag"""
    rows = by_name(run(db, PLAN))
    assert rows['ไม้ค้ำยัน No.46']['วัสดุไม่ถือสต็อก'] is True and rows['ไม้ค้ำยัน No.46']['ยอดคงเหลือ'] == -1
    assert rows['ยาจ่ายก่อนรับเข้า']['วัสดุไม่ถือสต็อก'] is False         # ยา แม้ไม่เคยรับเข้า
    assert rows['ORS']['วัสดุไม่ถือสต็อก'] is False                       # วัสดุที่มีใบ manual
    assert sum(1 for r in rows.values() if r['วัสดุไม่ถือสต็อก']) == 1


def test_stock_query_hides_materials_never_received(db):
    rows = by_name(run(db, STOCK))
    assert 'ไม้ค้ำยัน No.46' not in rows and 'ORS' in rows and 'ยาจ่ายก่อนรับเข้า' in rows


def test_planner_hides_the_crutch_but_keeps_the_unreceived_drug(db):
    kept, hidden = planning.split_unstocked(run(db, PLAN))
    need = {r['ชื่อรายการ'] for r in planning.plan_rows(kept, planning.PlanParams()) if r['ควรเบิกเพิ่ม'] > 0}
    assert [f['ชื่อรายการ'] for f in hidden] == ['ไม้ค้ำยัน No.46']
    assert 'ยาจ่ายก่อนรับเข้า' in need and 'ไม้ค้ำยัน No.46' not in need


def test_balance_is_a_cumulative_ledger_like_hosxp(db):
    """ยอดรับ = ยอดยกมา + เบิกเข้าทุกใบ (แม้เก่า) · ใบตัดจ่ายที่ยังไม่อนุมัติไม่ลดยอด · ราคาจากใบล่าสุด (ไม่ใช่ใบเก่า 9.9)"""
    acy = by_name(run(db, STOCK))['Acyclovir 400 mg']
    assert acy['ยอดรับ'] == 1653 and acy['ยอดคงเหลือ'] == 854
    assert acy['มูลค่า'] == Decimal('1366.40')


def test_planner_on_real_facts_gives_the_expected_plan(db):
    """facts จริงจาก PostgreSQL → planning.plan_rows ด้วยค่ามาตรฐาน (รอบ 2 + สำรอง 1 สัปดาห์) ได้แผนตามที่คำนวณมือ"""
    kept, _ = planning.split_unstocked(run(db, PLAN))
    rows = {r['ชื่อรายการ']: r for r in planning.plan_rows(kept, planning.PlanParams())}
    got = {n: (r['สถานะ'], r['ควรเบิกเพิ่ม']) for n, r in rows.items()}
    assert got == {'ยาจ่ายก่อนรับเข้า': ('หมด', 50),            # ใช้ 3.11/สัปดาห์ เป้าหมาย 10 − (−40)
                   'Para 500': ('หมด', 100),                  # เป้าหมาย 59 → ปัดเป็นหน่วยบรรจุ 100
                   'Ceftriaxone 1G': ('ควรเบิก', 75),         # เป้าหมาย 233 − 172 = 61 → ปัดเป็นทวีคูณของ 25
                   'Omeprazole 20mg': ('เพียงพอ', 0), 'ORS': ('เพียงพอ', 0),
                   'Acyclovir 400 mg': ('เกินคลัง', 0), 'เซรุ่มงูเห่า': ('ไม่มีการใช้', 0),
                   'Tramadol 50mg': ('เกินคลัง', 0)}
    assert rows['Acyclovir 400 mg']['มูลค่าคงคลัง'] == Decimal('1366.40')
    assert rows['ยาจ่ายก่อนรับเข้า']['หมายเหตุ'] == 'ยอดติดลบ (อาจจ่ายก่อนรับเข้าระบบ) | ไม่มียอดตั้งต้น | ไม่ทราบราคา'


# ── พารามิเตอร์ ──────────────────────────────────────────────────
def test_department_null_lists_every_department_on_separate_rows(db):
    """NULL = ทุกคลังย่อย แต่ยอดนับ "ต่อรายการ ต่อคลังย่อย" (CONTEXT.md) จึงแยกบรรทัดต่อคลัง ไม่รวมข้ามคลัง"""
    acy = [r for r in run(db, PLAN, department_id=None) if r['ชื่อรายการ'] == 'Acyclovir 400 mg']
    by_dept = {r['คลังย่อย']: r for r in acy}
    assert set(by_dept) == {'ห้องจ่ายยา', 'กลุ่มงานการพยาบาล', 'คลังทดสอบใบ manual'}
    assert by_dept['ห้องจ่ายยา']['ยอดคงเหลือ'] == 854 and by_dept['ห้องจ่ายยา']['ยอดใช้'] == 699
    assert by_dept['กลุ่มงานการพยาบาล']['ยอดคงเหลือ'] == 777
    assert by_dept['กลุ่มงานการพยาบาล']['ยอดใช้'] == 5000


def test_department_filter_excludes_other_departments(db):
    rows = by_name(run(db, PLAN, department_id=2))
    assert set(rows) == {'Acyclovir 400 mg', 'Tramadol 50mg'}                  # Tramadol = รับเข้าอื่นของคลัง 2 เอง
    assert rows['Acyclovir 400 mg']['ยอดคงเหลือ'] == 777 and rows['Tramadol 50mg']['ยอดคงเหลือ'] == 999


def test_days_parameter_changes_the_usage_window(db):
    acy = by_name(run(db, PLAN, days=120))['Acyclovir 400 mg']
    assert acy['ยอดใช้'] == 799                         # เพิ่ม 100 ที่ 100 วันก่อน
    assert acy['จำนวนวันที่มีข้อมูล'] == 120            # คลัง 1 จ่ายมาตั้งแต่ 200 วันก่อน → ครบช่วง


def test_min_max_months_are_parameters_of_the_stock_screen(db):
    acy = by_name(run(db, STOCK, min_months=Decimal('2'), max_months=Decimal('4')))['Acyclovir 400 mg']
    assert acy['Min'] == Decimal('466.00') and acy['Max'] == Decimal('932.00')


# ── 01 หน้าจอแบบ HOSxP ───────────────────────────────────────────
def test_stock_screen_matches_plan_numbers(db):
    stock = by_name(run(db, STOCK))
    assert set(stock) == {n for n, r in by_name(run(db, PLAN)).items() if not r['วัสดุไม่ถือสต็อก']}
    acy = stock['Acyclovir 400 mg']
    assert acy['ยอดคงเหลือ'] == 854 and acy['อัตราการใช้ (90 วัน)'] == 699
    assert acy['มูลค่า'] == Decimal('1366.40')
    assert acy['ยอดรับ'] == 1653                        # ยอดยกมา 654 + เบิกเข้า 999
    assert acy['เฉลี่ยต่อเดือน'] == Decimal('233.0000') and acy['Max'] == Decimal('699.00') and acy['Min'] == Decimal('233.00')
    assert acy['ใช้ได้อีก (เดือน)'] == Decimal('3.665')
    assert stock['Omeprazole 20mg']['ยอดรับ'] == 1100 and stock['Omeprazole 20mg']['ยอดคงเหลือ'] == 500   # 900 + เบิกเข้า 200
    assert stock['Para 500']['ยอดคงเหลือ'] == 0
    assert stock['ยาจ่ายก่อนรับเข้า']['ใช้ได้อีก (เดือน)'] is None and stock['Para 500']['ใช้ได้อีก (เดือน)'] == 0


def test_plan_facts_and_stock_screen_agree_for_every_item(db):
    plan, stock = by_name(run(db, PLAN)), by_name(run(db, STOCK))
    for name in (n for n in plan if not plan[n]['วัสดุไม่ถือสต็อก']):
        assert plan[name]['ยอดคงเหลือ'] == stock[name]['ยอดคงเหลือ'], name
        assert plan[name]['ยอดใช้'] == stock[name]['อัตราการใช้ (90 วัน)'], name
        assert plan[name]['ยอดค้างเบิก'] == stock[name]['ยอดค้างเบิก'], name
        price = plan[name]['ราคาต่อหน่วย']
        value = max(plan[name]['ยอดคงเหลือ'], 0) * price if price is not None else Decimal(0)
        assert value.quantize(Decimal('0.01')) == stock[name]['มูลค่า'].quantize(Decimal('0.01')), name


# ── 03 ตรวจเทียบ ─────────────────────────────────────────────────
def test_check_query_totals(db):
    rows = {r['ชนิด']: r for r in run(db, CHECK)}
    total = rows['== รวมทั้งคลัง ==']
    assert total['จำนวนรายการ'] == 9 and total['รายการที่มีของ'] == 6          # Para หมดแล้ว · ยาจ่ายก่อนรับเข้า + ไม้ค้ำยันติดลบ (03 เทียบ export จึงไม่กรองชนิด)
    assert total['มูลค่ารวม'] == (Decimal('1366.40') + Decimal('516.00') + Decimal('1000.00') + Decimal('55.00') + Decimal('45000.00')
                                  + Decimal('1110.00'))
    assert total['ยอดใช้รวม 90 วัน'] == 699 + 998 + 250 + 600 + 300 + 40 + 1 + 150
    assert rows['วัสดุการแพทย์ทั่วไป']['จำนวนรายการ'] == 1 and rows['เวชภัณฑ์ยา']['จำนวนรายการ'] == 7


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
    assert h.fetch('SELECT count(*) AS n FROM stock_item')[0]['n'] == 10       # ข้อมูลไม่เปลี่ยน


# ── ข้อมูลการจ่ายยังไม่ถึง 90 วัน (ระบบเพิ่งเริ่มบันทึก) ──────────────────────
def test_average_uses_days_with_data_when_less_than_window(db):
    """คลัง 2 เริ่มมีการจ่ายเมื่อ 3 วันก่อน → ข้อมูล 4 วัน (นับรวมวันแรกและวันนี้): ใช้ 5000 → 5000 × 30 ÷ 4 = 37,500/เดือน
    คลัง 1 มีการจ่ายตั้งแต่ 200 วันก่อน → ใช้ครบ 90 วัน (ค่าเดิมไม่เปลี่ยน)"""
    rows = run(db, PLAN, department_id=None)
    acy = {r['คลังย่อย']: r for r in rows if r['ชื่อรายการ'] == 'Acyclovir 400 mg'}
    assert acy['กลุ่มงานการพยาบาล']['จำนวนวันที่มีข้อมูล'] == 4
    assert acy['ห้องจ่ายยา']['จำนวนวันที่มีข้อมูล'] == 90
    planned = {r['คลังย่อย']: r for r in planning.plan_rows(rows, planning.PlanParams())
               if r['ชื่อรายการ'] == 'Acyclovir 400 mg'}
    assert planned['กลุ่มงานการพยาบาล']['ใช้เฉลี่ย/เดือน'] == Decimal('37500')       # 5000 × 30 ÷ 4
    assert planned['ห้องจ่ายยา']['ใช้เฉลี่ย/เดือน'] == Decimal('233')                  # 699 × 30 ÷ 90
    stock = {r['คลังย่อย']: r for r in run(db, STOCK, department_id=None) if r['ชื่อรายการ'] == 'Acyclovir 400 mg'}
    assert stock['กลุ่มงานการพยาบาล']['Avg (วัน)'] == 4 and stock['กลุ่มงานการพยาบาล']['เฉลี่ยต่อเดือน'] == Decimal('37500.0000')


# ── 04 รายละเอียดรายการ ──────────────────────────────────────────
DETAIL = '04_รายละเอียดรายการ'


def test_detail_query_weeks_pending_and_receipts_for_omeprazole(db):
    from datetime import date, timedelta
    rows = run(db, DETAIL, department_id=1, item_id=4)                         # Omeprazole
    weeks = [r for r in rows if r['ส่วน'] == 'week']
    monday = date.today() - timedelta(days=date.today().weekday())
    assert len(weeks) == 13 and weeks[-1]['วันที่'] == monday                   # ข้อมูลเกิน 13 สัปดาห์ → ตัดที่ 13 รวมสัปดาห์นี้
    assert all(w['วันที่'].weekday() == 0 for w in weeks)
    assert sum(w['จำนวน'] for w in weeks) == 600                               # จ่าย 600 เมื่อ 20 วันก่อน
    pending = [r for r in rows if r['ส่วน'] == 'pending']
    assert [(p['จำนวน'], p['ได้แล้ว'], p['ค้าง']) for p in pending] == [(500, 200, 300)]   # ใบพักไว้/ปิด/ยกเลิก/เก่า ไม่นับ
    receipts = [r for r in rows if r['ส่วน'] == 'receipt']
    assert [r['จำนวน'] for r in receipts] == [200]                              # ใบจ่ายที่ยกเลิก (150) ไม่นับ


def test_detail_query_pending_matches_plan_facts(db):
    plan = by_name(run(db, PLAN))
    for name, r in plan.items():
        rows = run(db, DETAIL, department_id=r['รหัสคลังย่อย'], item_id=r['รหัสรายการ'])
        assert sum(p['ค้าง'] for p in rows if p['ส่วน'] == 'pending') == r['ยอดค้างเบิก'], name


# ── วันเริ่มข้อมูล (DATA_START_DATE) ─────────────────────────────
def test_data_start_limits_the_usage_window_and_the_divisor(db):
    from datetime import date, timedelta
    start = date.today() - timedelta(days=39)                                  # 40 วันรวมวันนี้
    plan = by_name(run(db, PLAN, data_start=start))
    acy = plan['Acyclovir 400 mg']
    assert acy['จำนวนวันที่มีข้อมูล'] == 26                                   # จ่ายแรกหลังวันเริ่ม = ORS 25 วันก่อน
    assert acy['ยอดใช้'] == 300                                                # 399 เมื่อ 50 วันก่อน อยู่ก่อนวันเริ่ม → ไม่นับ
    assert acy['ยอดคงเหลือ'] == 854                                            # ยอดคงเหลือไม่เกี่ยวกับวันเริ่มข้อมูล
    stock = by_name(run(db, STOCK, data_start=start))
    assert stock['Acyclovir 400 mg']['อัตราการใช้ (90 วัน)'] == 300


def test_data_start_older_than_days_has_no_effect(db):
    from datetime import date, timedelta
    old = date.today() - timedelta(days=400)
    assert by_name(run(db, PLAN, data_start=old)) == by_name(run(db, PLAN))


def test_null_quantity_rows_do_not_start_the_data_span(db):
    """คลัง 2 มีแถวจ่ายจำนวนว่างเมื่อ 300 วันก่อน (ข้อมูลก่อนเริ่มใช้ระบบ) — ต้องนับวันจากจ่ายจริงครั้งแรก (3 วันก่อน)"""
    ward = [r for r in run(db, PLAN, department_id=None) if r['คลังย่อย'] == 'กลุ่มงานการพยาบาล']
    assert ward and all(r['จำนวนวันที่มีข้อมูล'] == 4 for r in ward)
    weeks = [r for r in run(db, DETAIL, department_id=2, item_id=1) if r['ส่วน'] == 'week']
    assert 1 <= len(weeks) <= 2


# ── ใบตัดจ่ายด้วยมือ (คลัง 3) — ให้ยอดคงเหลือตรงกับ HOSxP ──────────────────
def dept3(db, name):
    return {r['ชื่อรายการ']: r for r in run(db, name, department_id=3)}


def test_movements_on_the_manual_document_day_are_counted(db):
    """บัญชีสะสมไม่ขึ้นกับลำดับเวลาในวัน (ตารางจ่าย/ใบเบิกมีแต่วันที่) — เดิมนับจากใบ manual ล่าสุดแล้วผิดทั้งสองทาง"""
    assert dept3(db, PLAN)['Acyclovir 400 mg']['ยอดคงเหลือ'] == 220      # 230 + เบิกเข้า 50 − ตัด 30 − จ่าย 20 − 10
    assert dept3(db, STOCK)['Acyclovir 400 mg']['ยอดคงเหลือ'] == 220


def test_manual_cut_for_patients_counts_as_usage_but_adjustment_does_not(db):
    plan = dept3(db, PLAN)
    assert plan['Acyclovir 400 mg']['ยอดใช้'] == 60                     # จ่าย 20 + 10 + ตัดจ่ายด้วยมือเหตุผล 3 อีก 30
    assert plan['Ceftriaxone 1G']['ยอดใช้'] == 0                        # เหตุผล 4 (ปรับยอด/คืนยา) ลดยอดแต่ไม่ใช่การใช้
    assert plan['Ceftriaxone 1G']['ยอดคงเหลือ'] == 200
    assert dept3(db, STOCK)['Acyclovir 400 mg']['อัตราการใช้ (90 วัน)'] == 60


def test_detail_weeks_include_manual_cuts_for_patients(db):
    rows = run(db, DETAIL, department_id=3, item_id=1)
    assert sum(r['จำนวน'] for r in rows if r['ส่วน'] == 'week') == 60    # ผลรวมรายสัปดาห์ = ยอดใช้บนการ์ด


# ── บัญชีสะสม: ยอดยกมา / รับเข้าอื่น / หน่วยงานออกหน่วย (ADR 0005) ─────────────────
def test_every_channel_of_the_ledger_for_tramadol(db):
    """ยอดยกมา 500 + เบิกเข้า 200 + รับเข้าอื่น 25 − จ่าย 100 (แถวยังไม่ตัดสต็อก 7 ไม่นับ) − ใบปรับยอด 20 − หน่วยงานออกหน่วย 50"""
    tra = by_name(run(db, STOCK))['Tramadol 50mg']
    assert tra['ยอดรับ'] == 725 and tra['ยอดคงเหลือ'] == 555
    assert tra['อัตราการใช้ (90 วัน)'] == 150                   # จ่าย 100 + หน่วยงานออกหน่วย 50 · ใบปรับยอดไม่ใช่การใช้
    assert tra['มูลค่า'] == Decimal('1110.00')
    plan = by_name(run(db, PLAN))['Tramadol 50mg']
    assert (plan['ยอดคงเหลือ'], plan['ยอดใช้'], plan['ราคาต่อหน่วย']) == (555, 150, Decimal('2.0'))


def test_outreach_unit_never_shows_as_its_own_department(db):
    """ใบของหน่วยงานออกหน่วยนับเป็นของห้องจ่ายยา — ดูทุกคลังแล้วต้องไม่มีแถวของหน่วยนั้น (ติดลบ) แยกออกมา"""
    rows = run(db, PLAN, department_id=None)
    assert 'หน่วยงาน ออกหน่วย' not in {r['คลังย่อย'] for r in rows}
    tra = [r for r in rows if r['ชื่อรายการ'] == 'Tramadol 50mg']
    assert {r['คลังย่อย']: r['ยอดคงเหลือ'] for r in tra} == {'ห้องจ่ายยา': 555, 'กลุ่มงานการพยาบาล': 999}   # ไม่ปนข้ามคลัง


def test_outreach_can_be_turned_off(db):
    tra = by_name(run(db, STOCK, outreach_department_id=None))['Tramadol 50mg']
    assert tra['ยอดคงเหลือ'] == 605 and tra['อัตราการใช้ (90 วัน)'] == 100


def test_without_opening_stock_the_balance_is_lower_by_exactly_that_amount(db):
    """รันใน Navicat (ไม่มียอดยกมา) → ต่ำกว่าเท่ายอดยกมาพอดี ส่วนอื่นไม่เปลี่ยน"""
    with_open = by_name(run(db, STOCK))
    none = by_name(run(db, STOCK, open_dept=None, open_item=None, open_qty=None))
    assert none['Tramadol 50mg']['ยอดคงเหลือ'] == 55 and none['Tramadol 50mg']['ยอดรับ'] == 225
    assert none['Acyclovir 400 mg']['ยอดคงเหลือ'] == with_open['Acyclovir 400 mg']['ยอดคงเหลือ'] - 654
    assert 'เซรุ่มงูเห่า' not in none                          # ไม่มีการเคลื่อนไหว ยอดยกมาอย่างเดียว


def test_receipts_query_gives_what_the_opening_stock_is_measured_against(db):
    rows = {r['ชื่อรายการ']: r for r in run(db, '05_ยอดรับสะสม', department_id=1)}
    assert len(rows) == 10                                       # ทุกรายการใน stock_item
    assert (rows['Tramadol 50mg']['เบิกเข้า'], rows['Tramadol 50mg']['รับเข้าอื่น']) == (200, 25)
    assert (rows['Acyclovir 400 mg']['เบิกเข้า'], rows['Acyclovir 400 mg']['รับเข้าอื่น']) == (999, 0)   # ใบยกเลิกไม่นับ
    assert rows['เซรุ่มงูเห่า']['เบิกเข้า'] == 0


def test_detail_weeks_include_outreach_but_not_unposted_dispensing(db):
    rows = run(db, DETAIL, department_id=1, item_id=10)
    assert sum(r['จำนวน'] for r in rows if r['ส่วน'] == 'week') == 150
