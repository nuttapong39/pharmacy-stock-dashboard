"""เครื่องคำนวณแผนเบิก (planning.py) — ตัวอย่างคำนวณมือ ตรวจกับสูตรใน CONTEXT.md / ไฟล์ Excel แผนเบิกยา_Dashboard.xlsx"""
from decimal import Decimal as D

import pytest

import planning as pl
from planning import PlanParams


def fact(name='ยา', left=0, pending=0, used=0, days=90, price=None, pack=None, has_base=True, typ='เวชภัณฑ์ยา', unit='tablet',
         pack_name=None, dept='ห้องจ่ายยา'):
    return {pl.F_DEPT: dept, pl.F_NAME: name, pl.F_UNIT: unit, pl.F_TYPE: typ, pl.F_LEFT: D(left), pl.F_PENDING: D(pending),
            pl.F_USED: D(used), pl.F_DAYS: days, pl.F_PRICE: None if price is None else D(str(price)),
            pl.F_PACK_QTY: None if pack is None else D(pack), pl.F_PACK_NAME: pack_name, pl.F_HAS_BASE: has_base}


def one(f, params=None):
    return pl.plan_rows([f], params or PlanParams())[0]


# ── สูตรหลัก ─────────────────────────────────────────────────────
def test_weekly_and_monthly_rate_use_days_with_data():
    r = one(fact(used=700, days=100))
    assert r[pl.C_WEEK] == D(49) and r[pl.C_MONTH] == D(210)          # 700 × 7 ÷ 100 · 700 × 30 ÷ 100


def test_target_is_weekly_rate_times_cycle_plus_reserve_rounded_up():
    r = one(fact(used=700, days=100))                                  # 49 × (2 + 1) = 147
    assert r[pl.C_TARGET] == 147
    r = one(fact(used=700, days=100), PlanParams(cycle_weeks=D('2.5'), reserve_weeks=D(1)))   # 49 × 3.5 = 171.5 → 172
    assert r[pl.C_TARGET] == 172


def test_need_is_target_minus_left_minus_pending_not_below_zero():
    r = one(fact(used=700, days=100, left=50))
    assert r[pl.C_NEED] == 97 and r[pl.C_NEED_RAW] == 97
    assert one(fact(used=700, days=100, left=50, pending=47))[pl.C_NEED] == 50
    assert one(fact(used=700, days=100, left=50, pending=500))[pl.C_NEED] == 0


def test_need_rounds_up_to_pack_size():
    r = one(fact(used=700, days=100, left=50, pack=100, pack_name='กล่อง'))
    assert r[pl.C_NEED_RAW] == 97 and r[pl.C_NEED] == 100
    assert r[pl.C_PACK] == 'กล่อง ละ 100 tablet'
    assert one(fact(used=700, days=100, left=50, pack=1))[pl.C_PACK] is None            # หน่วยบรรจุ 1 = ไม่ต้องแสดง
    assert one(fact(used=700, days=100, left=47, pack=100))[pl.C_NEED] == 100           # ต้องการ 100 พอดี ไม่ปัดเป็น 200
    assert one(fact(used=700, days=100, left=46, pack=100))[pl.C_NEED] == 200


def test_tiny_float_noise_does_not_round_up_an_extra_unit():
    """999.0000000001 ต้องไม่ถูกปัดเป็น 1000 (เคยเกิดกับสูตรหาร ÷3 แล้ว ×3 ใน SQL)"""
    r = one(fact(used=D('333.3333333333333'), days=7))                 # per_week = 333.33333… × 7 ÷ 7
    assert r[pl.C_NEED] == 1000
    assert one(fact(used=D('142.8571428571429'), days=7), PlanParams(cycle_weeks=D(2), reserve_weeks=D(1)))[pl.C_TARGET] == 429


def test_weeks_of_supply_ignores_pending():
    r = one(fact(used=400, days=28, left=50, pending=300))             # 100/สัปดาห์ → 50 ÷ 100
    assert r[pl.C_WEEKS] == D('0.5')


# ── สถานะ 6 ค่า ────────────────────────────────────────────────────
def statuses(params=None, **kw):
    return one(fact(**kw), params)[pl.C_STATUS]


def test_status_idle_when_no_usage_even_with_stock():
    assert statuses(used=0, left=100) == 'ไม่มีการใช้'


def test_status_out_when_left_is_zero_or_negative():
    assert statuses(used=400, days=28, left=0) == 'หมด'
    assert statuses(used=400, days=28, left=-5) == 'หมด'


def test_status_critical_under_one_week():
    assert statuses(used=400, days=28, left=99) == 'วิกฤต'             # 99 ÷ 100 = 0.99 สัปดาห์
    assert statuses(used=400, days=28, left=100) == 'ควรเบิก'           # พอดี 1 สัปดาห์ ไม่ใช่วิกฤต


def test_status_need_when_below_target_but_at_least_a_week():
    assert statuses(used=400, days=28, left=299) == 'ควรเบิก'           # เป้าหมาย 300
    assert statuses(used=400, days=28, left=300) == 'เพียงพอ'


def test_status_over_when_supply_exceeds_threshold_weeks():
    assert statuses(used=400, days=28, left=1300) == 'เพียงพอ'          # 13 สัปดาห์พอดี ไม่เกิน
    assert statuses(used=400, days=28, left=1301) == 'เกินคลัง'
    assert statuses(PlanParams(overstock_weeks=D(8)), used=400, days=28, left=900) == 'เกินคลัง'


def test_pending_does_not_improve_status_but_reduces_need():
    """ตัวอย่างที่ตกลงกัน: ใช้ 100/สัปดาห์ คงเหลือ 50 ค้างเบิก 300 → วิกฤต · ควรเบิกเพิ่ม 0 · มีหมายเหตุค้างเบิก"""
    r = one(fact(used=400, days=28, left=50, pending=300))
    assert r[pl.C_STATUS] == 'วิกฤต' and r[pl.C_NEED] == 0
    assert 'มีค้างเบิก 300' in r[pl.C_NOTE]


def test_negative_balance_is_out_with_note_and_need_covers_the_gap():
    r = one(fact(used=400, days=28, left=-5, has_base=False))
    assert r[pl.C_STATUS] == 'หมด' and r[pl.C_WEEKS] is None
    assert r[pl.C_NEED] == 305                                         # 300 − (−5)
    assert pl.NOTE_NEGATIVE in r[pl.C_NOTE] and pl.NOTE_NO_BASE in r[pl.C_NOTE]


def test_cycle_and_reserve_change_target_and_need_live():
    base = fact(used=400, days=28, left=100)
    assert one(base)[pl.C_NEED] == 200                                 # เป้าหมาย 300
    assert one(base, PlanParams(cycle_weeks=D(4), reserve_weeks=D(1)))[pl.C_NEED] == 400
    assert one(base, PlanParams(cycle_weeks=D('0.5'), reserve_weeks=D(0)))[pl.C_NEED] == 0     # เป้าหมาย 50 น้อยกว่าคงเหลือ


# ── มูลค่า ──────────────────────────────────────────────────────
def test_values_use_unit_price():
    r = one(fact(used=700, days=100, left=50, price='2.5'))
    assert r[pl.C_PRICE] == D('2.5')
    assert r[pl.C_VALUE] == D('125.0')                                 # 50 × 2.5
    assert r[pl.C_NEED_VALUE] == D('242.5')                            # ควรเบิก 97 × 2.5
    assert r[pl.C_USE_VALUE] == D('525.0')                             # ใช้/เดือน 210 × 2.5


def test_stock_value_never_negative():
    assert one(fact(used=400, days=28, left=-5, price=2))[pl.C_VALUE] == 0


def test_need_value_uses_pack_rounded_quantity():
    r = one(fact(used=700, days=100, left=50, price=2, pack=100))
    assert r[pl.C_NEED] == 100 and r[pl.C_NEED_VALUE] == 200


def test_excess_value_only_for_over_status():
    r = one(fact(used=70, days=7, left=980, price=2))                  # 70/สัปดาห์ × 13 = 910 → ส่วนเกิน 70
    assert r[pl.C_STATUS] == 'เกินคลัง' and r[pl.C_EXCESS] == 140
    assert one(fact(used=70, days=7, left=300, price=2))[pl.C_EXCESS] == 0


def test_unknown_price_gives_zero_value_and_flags_needed_items():
    r = one(fact(used=700, days=100, left=50))
    assert r[pl.C_PRICE] is None and r[pl.C_NEED_VALUE] == 0 and pl.NOTE_NO_PRICE in r[pl.C_NOTE]
    assert pl.summarize([r])['unknown_price_need'] == 1
    ok = one(fact(used=700, days=100, left=500))                       # ไม่ต้องเบิก → ไม่ต้องพูดถึงราคา
    assert pl.NOTE_NO_PRICE not in ok[pl.C_NOTE]
    assert one(fact(used=700, days=100, left=50, price=0))[pl.C_PRICE] is None      # ราคา 0 ถือว่าไม่ทราบ


# ── กลุ่ม ABC ───────────────────────────────────────────────────
def abc_of(values):
    facts = [fact(name=f'ยา{i}', used=v, days=30, price=1, left=10 ** 6) for i, v in enumerate(values)]
    return {r[pl.C_NAME]: r[pl.C_ABC] for r in pl.plan_rows(facts, PlanParams())}


def test_abc_item_crossing_80_percent_stays_in_a_and_crossing_95_goes_to_c():
    assert abc_of([80, 15, 5]) == {'ยา0': 'A', 'ยา1': 'B', 'ยา2': 'C'}
    # 90, 6, 4 → รายการที่สองสะสมถึง 96% (ข้าม 95%) เป็น C เหมือนกลุ่มใน Excel
    assert abc_of([90, 6, 4]) == {'ยา0': 'A', 'ยา1': 'C', 'ยา2': 'C'}
    assert abc_of([50, 40, 10]) == {'ยา0': 'A', 'ยา1': 'A', 'ยา2': 'C'}     # 50 → ก่อน 0%, 40 → ก่อน 50% (ยัง <80%) ; 10: ก่อน 90%, รวม 100%


def test_abc_none_for_zero_value_or_unknown_price():
    rows = pl.plan_rows([fact(name='มีราคา', used=30, days=30, price=2, left=999), fact(name='ไม่มีราคา', used=30, days=30, left=999),
                         fact(name='ไม่ใช้', used=0, left=10, price=2)], PlanParams())
    assert {r[pl.C_NAME]: r[pl.C_ABC] for r in rows} == {'มีราคา': 'A', 'ไม่มีราคา': None, 'ไม่ใช้': None}


# ── เรียงลำดับ ───────────────────────────────────────────────────
def test_rows_sorted_by_status_then_least_supply_first_negative_first():
    facts = [fact(name='เพียงพอ', used=400, days=28, left=300), fact(name='วิกฤต 0.9', used=400, days=28, left=90),
             fact(name='วิกฤต 0.2', used=400, days=28, left=20), fact(name='ไม่ใช้', used=0, left=5),
             fact(name='ติดลบ', used=400, days=28, left=-5), fact(name='หมด', used=400, days=28, left=0),
             fact(name='ควรเบิก', used=400, days=28, left=200), fact(name='เกิน', used=400, days=28, left=2000)]
    rows = pl.plan_rows(facts, PlanParams())
    assert [r[pl.C_NAME] for r in rows] == ['ติดลบ', 'หมด', 'วิกฤต 0.2', 'วิกฤต 0.9', 'ควรเบิก', 'เพียงพอ', 'เกิน', 'ไม่ใช้']
    assert [r[pl.C_RANK] for r in rows] == list(range(1, 9))


# ── ใช้ทั้งสองวิธี (Min/Max) ──────────────────────────────────────
def test_minmax_columns_only_when_enabled():
    f = fact(used=300, days=30, left=100)
    assert pl.C_MAX not in one(f) and pl.C_NEED_MINMAX not in one(f)
    r = one(f, PlanParams(show_minmax=True))
    assert r[pl.C_MIN] == 300 and r[pl.C_MAX] == 900 and r[pl.C_NEED_MINMAX] == 800          # 900 − 100
    assert one(f, PlanParams(show_minmax=True, min_months=D(2), max_months=D(4)))[pl.C_MAX] == 1200


def test_minmax_need_rounds_to_pack_and_subtracts_pending():
    r = one(fact(used=300, days=30, left=100, pending=50, pack=100), PlanParams(show_minmax=True))
    assert r[pl.C_NEED_MINMAX] == 800                                  # 900 − 100 − 50 = 750 → ปัดเป็น 800


# ── สรุป ────────────────────────────────────────────────────────
def sample_rows():
    facts = [fact(name='เร่ง', used=700, days=100, left=0, price=2, typ='เวชภัณฑ์ยา'),            # หมด · ต้องเบิก 147 × 2 = 294
             fact(name='ควรเบิก', used=700, days=100, left=100, price=1, typ='เวชภัณฑ์ยา'),         # ต้องเบิก 47
             fact(name='ไม่ทราบราคา', used=700, days=100, left=100, typ='วัสดุการแพทย์ทั่วไป'),       # ต้องเบิก 47 ไม่มีราคา
             fact(name='เพียงพอ', used=700, days=100, left=300, price=1, typ='เวชภัณฑ์ยา'),
             fact(name='ไม่ใช้', used=0, left=10, price=3, typ='เวชภัณฑ์ยา'),
             fact(name='ติดลบ', used=700, days=100, left=-3, price=1, typ='เวชภัณฑ์ยา', has_base=False)]
    return pl.plan_rows(facts, PlanParams())


def test_summary_kpis():
    s = pl.summarize(sample_rows())
    assert s['total_items'] == 6
    assert s['need_items'] == 4                                        # เร่ง, ควรเบิก, ไม่ทราบราคา, ติดลบ
    assert s['critical_items'] == 2                                    # หมด 2 (เร่ง + ติดลบ)
    assert s['need_value'] == 294 + 47 + 150                           # เร่ง + ควรเบิก + ติดลบ (147 − (−3) = 150)
    assert s['unknown_price_need'] == 1
    assert s['negative_items'] == 1 and s['idle_items'] == 1 and s['overstock_items'] == 0
    assert s['stock_value'] == 100 + 300 + 30                          # ควรเบิก 100 + เพียงพอ 300 + ไม่ใช้ 10 × 3
    assert s['counts']['หมด'] == 2 and s['counts']['ควรเบิก'] == 2 and s['counts']['เพียงพอ'] == 1 and s['counts']['ไม่มีการใช้'] == 1


def test_summary_tables_and_top_lists():
    s = pl.summarize(sample_rows())
    assert [b['status'] for b in s['by_status']] == list(pl.STATUS_ORDER)
    types = {t['type']: t for t in s['by_type']}
    assert types['เวชภัณฑ์ยา']['count'] == 5 and types['วัสดุการแพทย์ทั่วไป']['need_items'] == 1
    assert [r[pl.C_NAME] for r in s['top_value']] == ['เร่ง', 'ติดลบ', 'ควรเบิก']      # มูลค่าเบิกมากไปน้อย ไม่รวมที่ไม่ทราบราคา
    assert [r[pl.C_NAME] for r in s['critical']] == ['ติดลบ', 'เร่ง']                  # ติดลบมาก่อน
    assert s['critical_total'] == 2


def test_summary_is_empty_safe():
    s = pl.summarize([])
    assert s['total_items'] == 0 and s['need_value'] == 0 and s['top_value'] == [] and s['by_abc'][0]['count'] == 0


# ── ค่าที่ผู้ใช้กรอก ─────────────────────────────────────────────
BASE = PlanParams()


def test_parse_trial_accepts_valid_values_and_flags_trial():
    p, errors, trial = pl.parse_trial({'cycle': '4', 'reserve': '0.5', 'overstock': '20'}, BASE)
    assert (p.cycle_weeks, p.reserve_weeks, p.overstock_weeks) == (D(4), D('0.5'), D(20)) and not errors and trial


def test_parse_trial_blank_or_same_as_default_is_not_trial():
    p, errors, trial = pl.parse_trial({}, BASE)
    assert p == BASE and not errors and not trial
    assert pl.parse_trial({'cycle': '2', 'reserve': '1'}, BASE)[2] is False
    assert pl.parse_trial({'cycle': ''}, BASE)[2] is False


@pytest.mark.parametrize('bad', [{'cycle': 'abc'}, {'cycle': '0'}, {'cycle': '9'}, {'reserve': '-1'}, {'overstock': '0'},
                                 {'overstock': '53'}, {'cycle': 'NaN'}, {'cycle': 'Infinity'}])
def test_parse_trial_rejects_bad_values_and_keeps_the_default(bad):
    p, errors, trial = pl.parse_trial(bad, BASE)
    assert errors and p == BASE and not trial


def test_parse_trial_cannot_change_minmax_settings():
    p, _, _ = pl.parse_trial({'show_minmax': '1', 'min_months': '5', 'max_months': '9'}, BASE)
    assert p == BASE


def test_parse_settings_validates_ranges_and_relationships():
    p, errors = pl.parse_settings({'cycle': '3', 'reserve': '1', 'overstock': '10', 'show_minmax': '1',
                                   'min_months': '1', 'max_months': '2'}, BASE)
    assert not errors and p.cycle_weeks == 3 and p.show_minmax and p.max_months == 2
    _, errors = pl.parse_settings({'min_months': '3', 'max_months': '2'}, BASE)
    assert any('Max' in e for e in errors)
    assert not pl.parse_settings({'cycle': '2'}, BASE)[0].show_minmax                      # ไม่ติ๊ก = ปิด


def test_check_params_warns_when_overstock_below_horizon():
    assert pl.check_params(PlanParams(cycle_weeks=D(8), reserve_weeks=D(8), overstock_weeks=D(10)))
    assert not pl.check_params(PlanParams())


def test_summary_need_list_is_in_urgency_order_with_check_lists():
    s = pl.summarize(sample_rows())
    assert [r[pl.C_NAME] for r in s['need_list']] == ['ติดลบ', 'เร่ง', 'ควรเบิก', 'ไม่ทราบราคา']     # หมด(ติดลบก่อน) → หมด → ควรเบิก
    assert len(s['need_list']) == s['need_items']
    assert [r[pl.C_NAME] for r in s['unknown_price_rows']] == ['ไม่ทราบราคา']
    assert [r[pl.C_NAME] for r in s['negative_rows']] == ['ติดลบ']


# ── วัสดุที่ไม่ได้ถือสต็อก (CONTEXT.md) ─────────────────────────────
def test_split_unstocked_moves_flagged_facts_out_of_the_plan():
    crutch = {**fact(name='ไม้ค้ำยัน No.46', left=-1, used=1, typ=None, unit='คู่', has_base=False), pl.F_UNSTOCKED: True}
    drug = {**fact(name='เซรุ่ม', left=-2, used=2, has_base=False), pl.F_UNSTOCKED: False}     # ยาไม่เคยรับเข้า → ยังอยู่
    kept, hidden = pl.split_unstocked([crutch, drug])
    assert [f[pl.F_NAME] for f in kept] == ['เซรุ่ม'] and [f[pl.F_NAME] for f in hidden] == ['ไม้ค้ำยัน No.46']


def test_split_unstocked_keeps_facts_without_the_flag():
    kept, hidden = pl.split_unstocked([fact(name='เก่า')])                  # แคชเก่า/แถวทดสอบที่ไม่มีคอลัมน์นี้
    assert len(kept) == 1 and hidden == []


def test_summary_lists_hidden_items_without_counting_them():
    crutch = {**fact(name='ไม้ค้ำยัน No.46', left=-1, used=1), pl.F_UNSTOCKED: True}
    s = pl.summarize(sample_rows(), unstocked=[crutch])
    assert s['total_items'] == 6 and [f[pl.F_NAME] for f in s['unstocked_rows']] == ['ไม้ค้ำยัน No.46']
    assert pl.summarize([])['unstocked_rows'] == []


# ── รายละเอียดรายการ (modal) ─────────────────────────────────────
def test_rows_carry_ids_and_generic_name_for_the_detail_modal():
    r = one({**fact(name='Tramadol'), pl.F_ITEM_ID: 42, pl.F_DEPT_ID: 1, pl.F_GENERIC: 'tramadol hcl'})
    assert r[pl.C_ITEM_ID] == 42 and r[pl.C_DEPT_ID] == 1 and r[pl.C_GENERIC] == 'tramadol hcl'


def test_explain_walks_through_the_need_and_packs():
    r = one(fact(used=400, days=28, left=135, pending=0, pack=500, pack_name='กล่อง'))      # 100/สัปดาห์ เป้าหมาย 300
    e = pl.explain(r, PlanParams())
    assert e['used'] == 400 and e['days'] == 28 and e['per_week'] == 100
    assert e['cycle'] == 2 and e['reserve'] == 1 and e['target'] == 300
    assert e['need_units'] == 165 and e['need'] == 500 and e['packs'] == 1 and e['pack_qty'] == 500 and e['pack_name'] == 'กล่อง'


def test_weeks_after_restock_counts_left_pending_and_need():
    r = one(fact(used=400, days=28, left=50, pending=100))                                 # เป้าหมาย 300 → เบิก 150
    e = pl.explain(r, PlanParams())
    assert e['weeks_now'] == D('0.5') and e['weeks_after'] == 3                             # (50 + 100 + 150) ÷ 100


def test_weeks_after_is_empty_without_usage():
    assert pl.explain(one(fact(used=0, left=10)), PlanParams())['weeks_after'] is None


from datetime import date


def weeks(*qty, first=date(2026, 9, 28)):
    from datetime import timedelta
    return [{'ส่วน': 'week', 'วันที่': first + timedelta(weeks=i), 'จำนวน': D(q)} for i, q in enumerate(qty)]


def test_usage_trend_marks_the_current_week_partial_and_excludes_it_from_the_recent_average():
    # จันทร์ 28 ก.ย. … 9 พ.ย. (7 สัปดาห์) วันนี้ พุธ 11 พ.ย. → สัปดาห์สุดท้ายยังไม่ครบ
    t = pl.usage_trend(weeks(2, 144, 207, 850, 835, 457, 50), D(430), today=date(2026, 11, 11))
    assert [b['partial'] for b in t['bars']] == [False] * 6 + [True]
    assert t['recent_avg'] == D('587.25')                                                   # (207 + 850 + 835 + 457) ÷ 4
    assert t['diff_pct'] == 37 and t['warn'] is True
    assert t['bars'][3]['pct'] == 100 and t['bars'][0]['pct'] < 1


def test_usage_trend_does_not_warn_within_thirty_percent():
    t = pl.usage_trend(weeks(100, 110, 90, 120, 30), D(100), today=date(2026, 10, 28))
    assert t['recent_avg'] == D('105') and t['diff_pct'] == 5 and t['warn'] is False


def test_usage_trend_needs_four_complete_weeks_for_a_recent_average():
    t = pl.usage_trend(weeks(100, 300, 10), D(100), today=date(2026, 10, 14))
    assert t['recent_avg'] is None and t['warn'] is False and len(t['bars']) == 3


def test_usage_trend_is_safe_without_rows():
    t = pl.usage_trend([], D(0), today=date(2026, 11, 11))
    assert t['bars'] == [] and t['recent_avg'] is None and t['warn'] is False


def test_usage_trend_treats_weeks_before_the_first_data_day_as_partial():
    # ข้อมูลเริ่มพฤหัส 1 ต.ค. → สัปดาห์ 28 ก.ย. ไม่ครบ ไม่นับในค่าเฉลี่ยช่วงหลัง
    t = pl.usage_trend(weeks(20, 100, 110, 90, 120, 30), D(100), today=date(2026, 11, 4), first_date=date(2026, 10, 1))
    assert [b['partial'] for b in t['bars']] == [True, False, False, False, False, True]
    assert t['recent_avg'] == D('105')


# ── รูปแบบยา (ไอคอนใน header ของ modal) ─────────────────────────
@pytest.mark.parametrize('unit,form', [
    ('tablet', 'tablet'), ('Capsule', 'tablet'), ('ampoule', 'injection'), ('vial', 'injection'), ('prefilled syr', 'injection'),
    ('bottle', 'bottle'), ('jar', 'bottle'), ('ขวด', 'bottle'), ('inhalation', 'inhaler'), ('actuation', 'inhaler'),
    ('inhaler', 'inhaler'), ('sachet', 'sachet'), ('ซอง', 'sachet'), ('tube', 'tube'), ('หลอด', 'tube'),
    ('TAB', 'tablet'), ('CAP', 'tablet'), ('BOT', 'bottle'), ('AMP', 'injection'), ('INJ', 'injection'),
    ('หลอดฉีด', 'injection'), ('ขวดฉีด', 'injection'), ('ม้วน', 'other'), ('กล่อง', 'other'),
    ('ชิ้น', 'other'), ('', 'other'), (None, 'other')])
def test_dosage_form_from_unit(unit, form):
    assert pl.dosage_form(unit) == form


def test_usage_trend_reports_where_the_calc_average_sits_on_the_chart():
    t = pl.usage_trend(weeks(100, 200, 50, 400, 10), D(200), today=date(2026, 10, 28))
    assert t['avg_pct'] == 50.0                                               # 200 จากแท่งสูงสุด 400
    assert pl.usage_trend(weeks(10, 20), D(100), today=date(2026, 10, 28))['avg_pct'] == 100.0   # เกินแท่งสูงสุด → ชิดบน


def test_usage_trend_does_not_warn_for_items_used_under_ten_per_week():
    # ใช้น้อยมาก (เซรุ่ม 2 ขวดใน 6 สัปดาห์): ต่างกัน 100% แต่ไม่มีความหมาย → ไม่เตือน
    t = pl.usage_trend(weeks(2, 0, 0, 0, 0, 0), D('0.3'), today=date(2026, 11, 4))
    assert t['diff_pct'] == -100 and t['warn'] is False
    # ช่วงหลังใช้เกิน 10/สัปดาห์ แม้ค่าเฉลี่ยที่ใช้คำนวณยังต่ำ → ยังเตือน
    assert pl.usage_trend(weeks(0, 12, 14, 16, 18, 0), D(5), today=date(2026, 11, 4))['warn'] is True


# ── ยาหมดอายุ / ยอดที่คลังหลัก (ADR 0006) ─────────────────────────────
def test_expired_stock_is_shown_but_not_counted_as_usable():
    """คงเหลือ 300 แต่หมดอายุแล้ว 200 → วางแผนจากยอดใช้ได้ 100 (ใช้ 70/สัปดาห์ เป้าหมาย 210 → เบิก 110)"""
    f = {**fact(left=300, used=900, days=90), pl.F_EXPIRED: D(200)}
    r = one(f)
    assert r[pl.C_LEFT] == 300                                     # แสดงตรงกับ HOSxP
    assert r[pl.C_NEED] == 110 and r[pl.C_STATUS] == pl.S_NEED
    assert 'มีของหมดอายุ 200' in r[pl.C_NOTE]
    rows, summary = pl.plan([f], PlanParams())
    assert [x[pl.C_NAME] for x in summary['expired_rows']] == ['ยา']


def test_all_expired_stock_means_out_of_stock():
    r = one({**fact(left=15, used=90, days=90), pl.F_EXPIRED: D(15)})
    assert r[pl.C_STATUS] == pl.S_OUT and r[pl.C_LEFT] == 15


def test_main_store_shortfall_is_flagged_only_when_known():
    short = one({**fact(left=0, used=900, days=90), pl.F_MAIN_LEFT: D(0), pl.F_MAIN_NAME: 'คลังยา'})
    assert short[pl.C_MAIN] == 0 and pl.NOTE_MAIN_SHORT in short[pl.C_NOTE] and short['_main_short']
    enough = one({**fact(left=0, used=900, days=90), pl.F_MAIN_LEFT: D(5000)})
    assert pl.NOTE_MAIN_SHORT not in enough[pl.C_NOTE]
    unknown = one(fact(left=0, used=900, days=90))                 # ไม่มีข้อมูลคลังหลัก → ไม่เตือน
    assert unknown[pl.C_MAIN] is None and pl.NOTE_MAIN_SHORT not in unknown[pl.C_NOTE]


def test_expire_months_is_a_whole_number_setting():
    params, errors = pl.parse_settings({'expire_months': '6'}, PlanParams())
    assert params.expire_months == 6 and not errors
    _, errors = pl.parse_settings({'expire_months': '1.5'}, PlanParams())
    assert errors
    _, errors = pl.parse_settings({'expire_months': '13'}, PlanParams())
    assert errors
