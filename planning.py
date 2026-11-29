"""เครื่องคำนวณแผนเบิก — ไม่มี I/O (ไม่ต่อ HOSxP/ฐานข้อมูล) รับ "ข้อเท็จจริงรายยา" จาก sql/02 แล้วคำนวณตามค่าที่ผู้ใช้กรอก

ทำไมไม่อยู่ใน SQL: ผู้ใช้ปรับรอบการเบิก/สัปดาห์สำรอง/เกณฑ์เกินคลังบนหน้าจอ แล้วต้องเห็นผลทันทีโดยไม่ถาม HOSxP ซ้ำ (ADR 0003)
นิยามคำทั้งหมดอยู่ใน CONTEXT.md — สูตรตามไฟล์ Excel แผนเบิกยา_Dashboard.xlsx ปรับให้เข้ากับยอดค้างเบิก/ยอดติดลบ/ปัดหน่วยบรรจุของระบบ
"""
import re
from dataclasses import dataclass, replace
from datetime import timedelta
from decimal import ROUND_CEILING, Decimal, InvalidOperation

# ── คอลัมน์ข้อเท็จจริงที่ sql/02 ต้องส่งมา (tests/test_sql_contract.py ตรวจว่ามีใน SQL จริง) ──
F_DEPT, F_NAME, F_UNIT, F_TYPE = 'คลังย่อย', 'ชื่อรายการ', 'หน่วย', 'ชนิด'
F_LEFT, F_PENDING, F_USED, F_DAYS = 'ยอดคงเหลือ', 'ยอดค้างเบิก', 'ยอดใช้', 'จำนวนวันที่มีข้อมูล'
F_PRICE, F_PACK_QTY, F_PACK_NAME, F_HAS_BASE = 'ราคาต่อหน่วย', 'ขนาดบรรจุ', 'ชื่อแพ็ค', 'มียอดตั้งต้น'
F_ITEM_ID, F_DEPT_ID, F_GENERIC = 'รหัสรายการ', 'รหัสคลังย่อย', 'ชื่อสามัญ'   # ใช้เปิดรายละเอียดรายการ (modal)
F_UNSTOCKED = 'วัสดุไม่ถือสต็อก'          # วัสดุ (ไม่ใช่ยา) ที่ไม่เคยรับเข้าคลังย่อย — ซ่อนจากแผน แต่เปิดดูรายชื่อได้
F_EXPIRED = 'ยอดหมดอายุแล้ว'              # ส่วนของยอดคงเหลือที่อยู่ใน lot ที่เลยวันหมดอายุ — ใช้ไม่ได้ จึงไม่นับในการวางแผน
FACT_COLUMNS = (F_DEPT, F_NAME, F_UNIT, F_TYPE, F_LEFT, F_PENDING, F_USED, F_DAYS,
                F_PRICE, F_PACK_QTY, F_PACK_NAME, F_HAS_BASE, F_EXPIRED, F_UNSTOCKED, F_ITEM_ID, F_DEPT_ID, F_GENERIC)
# ยอดที่คลังหลัก (sql/06) — แอปแนบเข้า fact ก่อนวางแผน · ไม่มี = ไม่ทราบ (ไม่เตือน)
F_MAIN_LEFT, F_MAIN_NAME = 'คลังหลักมี', 'คลังหลัก'

# ── คอลัมน์ของแถวแผน (ใช้ในเทมเพลตและ export) ──
C_RANK, C_DEPT, C_NAME, C_UNIT, C_TYPE = 'ลำดับ', 'คลังย่อย', 'ชื่อรายการ', 'หน่วย', 'ชนิด'
C_STATUS = 'สถานะ'
C_LEFT, C_PENDING = 'ยอดคงเหลือ', 'ยอดค้างเบิก'
C_MONTH, C_WEEK = 'ใช้เฉลี่ย/เดือน', 'ใช้เฉลี่ย/สัปดาห์'
C_TARGET = 'เป้าหมายคงคลัง'
C_NEED_RAW, C_NEED = 'ควรเบิกเพิ่ม (หน่วย)', 'ควรเบิกเพิ่ม'        # C_NEED = ปัดขึ้นเป็นหน่วยบรรจุแล้ว
C_PACK = 'หน่วยบรรจุ'
C_WEEKS = 'พอใช้ (สัปดาห์)'
C_PRICE, C_VALUE = 'ราคา/หน่วย', 'มูลค่าคงคลัง'
C_NEED_VALUE, C_EXCESS, C_USE_VALUE = 'มูลค่าเบิก', 'มูลค่าส่วนเกิน', 'มูลค่าการใช้/เดือน'
C_ABC, C_NOTE = 'กลุ่ม ABC', 'หมายเหตุ'
C_MAIN = 'คลังหลักมี'
C_MIN, C_MAX, C_NEED_MINMAX = 'Min stock', 'Max stock', 'ควรเบิกเพิ่ม (Min/Max)'      # แสดงเมื่อเปิด "ใช้ทั้งสองวิธี"

C_ITEM_ID, C_DEPT_ID, C_GENERIC = F_ITEM_ID, F_DEPT_ID, F_GENERIC

ROW_KEYS = (C_RANK, C_DEPT, C_NAME, C_UNIT, C_TYPE, C_STATUS, C_LEFT, C_PENDING, C_MONTH, C_WEEK, C_TARGET, C_NEED_RAW, C_NEED,
            C_PACK, C_WEEKS, C_PRICE, C_VALUE, C_NEED_VALUE, C_EXCESS, C_USE_VALUE, C_ABC, C_NOTE,
            C_MAIN, C_ITEM_ID, C_DEPT_ID, C_GENERIC)
MINMAX_KEYS = (C_MIN, C_MAX, C_NEED_MINMAX)

# ── สถานะ (ลำดับ = ความเร่งด่วนมากไปน้อย) ──
S_OUT, S_CRITICAL, S_NEED, S_OK, S_OVER, S_IDLE = 'หมด', 'วิกฤต', 'ควรเบิก', 'เพียงพอ', 'เกินคลัง', 'ไม่มีการใช้'
STATUS_ORDER = (S_OUT, S_CRITICAL, S_NEED, S_OK, S_OVER, S_IDLE)
STATUS_CLASS = {S_OUT: 'out', S_CRITICAL: 'low', S_NEED: 'near', S_OK: 'ok', S_OVER: 'over', S_IDLE: 'idle'}
URGENT = (S_OUT, S_CRITICAL)
STATUS_HELP = {S_OUT: 'คงเหลือ 0 หรือติดลบ', S_CRITICAL: 'พอใช้ไม่ถึง 1 สัปดาห์', S_NEED: 'คงเหลือต่ำกว่าเป้าหมายคงคลัง',
               S_OK: 'มีพอถึงรอบเบิกถัดไป', S_OVER: 'พอใช้เกินเกณฑ์เกินคลัง', S_IDLE: 'ไม่มียอดจ่ายในช่วงข้อมูล'}

NOTE_NEGATIVE = 'ยอดติดลบ (อาจจ่ายก่อนรับเข้าระบบ)'
NOTE_NO_BASE = 'ไม่มี lot ในคลัง'
NOTE_MAIN_SHORT = 'คลังหลักมีไม่พอ'
NOTE_NO_PRICE = 'ไม่ทราบราคา'

ABC_A_LIMIT = Decimal('0.80')      # ยอดสะสม "ก่อนถึง" รายการนี้ยังไม่ถึง 80% → A (รายการที่ข้าม 80% ยังเป็น A)
ABC_B_LIMIT = Decimal('0.95')      # ยอดสะสม "รวมรายการนี้" ไม่เกิน 95% → B ; ที่เหลือ C  (ตรงกับกลุ่ม ABC ใน Excel ทุกแถว)
CRITICAL_WEEKS = Decimal(1)        # พอใช้ไม่ถึง 1 สัปดาห์ = วิกฤต
TOP_VALUE_ROWS = 15
CRITICAL_ROWS = 20

_ZERO = Decimal(0)
_SIX = Decimal('0.000001')


# ── ค่าที่ผู้ใช้กรอก ─────────────────────────────────────────────
@dataclass(frozen=True)
class PlanParams:
    cycle_weeks: Decimal = Decimal(2)         # รอบการเบิก: เบิกทุกกี่สัปดาห์
    reserve_weeks: Decimal = Decimal(1)       # สัปดาห์สำรอง
    overstock_weeks: Decimal = Decimal(13)    # พอใช้เกินกี่สัปดาห์ = เกินคลัง
    show_minmax: bool = False                 # "ใช้ทั้งสองวิธี": เพิ่มคอลัมน์อ้างอิง Min/Max
    min_months: Decimal = Decimal(1)
    max_months: Decimal = Decimal(3)
    expire_months: Decimal = Decimal(3)       # แท็บใกล้หมดอายุ: แสดง lot ที่หมดอายุภายในกี่เดือน

    @property
    def horizon_weeks(self):
        return self.cycle_weeks + self.reserve_weeks


# ชื่อ key ที่รับจากฟอร์ม/URL → (ชื่อ field, ต่ำสุด, สูงสุด, คำอธิบาย)
TRIAL_FIELDS = {
    'cycle': ('cycle_weeks', Decimal('0.5'), Decimal(8), 'รอบการเบิก (สัปดาห์)'),
    'reserve': ('reserve_weeks', Decimal(0), Decimal(8), 'สัปดาห์สำรอง'),
    'overstock': ('overstock_weeks', Decimal(1), Decimal(52), 'เกณฑ์เกินคลัง (สัปดาห์)'),
}
SETTING_FIELDS = {
    **TRIAL_FIELDS,
    'min_months': ('min_months', Decimal('0.5'), Decimal(6), 'Min (เดือน)'),
    'max_months': ('max_months', Decimal('0.5'), Decimal(12), 'Max (เดือน)'),
    'expire_months': ('expire_months', Decimal(1), Decimal(12), 'ใกล้หมดอายุ (เดือน)'),
}


def _parse_decimal(raw, label, low, high):
    text = str(raw).strip().replace(',', '')
    try:
        value = Decimal(text)
    except (InvalidOperation, ValueError):
        raise ValueError(f'{label}: ต้องเป็นตัวเลข') from None
    if not value.is_finite() or value < low or value > high:
        raise ValueError(f'{label}: ต้องอยู่ระหว่าง {low.normalize():f} ถึง {high.normalize():f}')
    return value


def _apply(base, mapping, fields):
    """แทนค่าใน base ด้วยค่าที่ส่งมา (เฉพาะ key ที่มี) → (PlanParams, [ข้อความผิดพลาด]) ค่าที่ผิดคงค่าเดิมของ base"""
    changes, errors = {}, []
    for key, (field, low, high, label) in fields.items():
        raw = mapping.get(key)
        if raw is None or str(raw).strip() == '':
            continue
        try:
            changes[field] = _parse_decimal(raw, label, low, high)
        except ValueError as exc:
            errors.append(str(exc))
    params = replace(base, **changes)
    return params, errors


def parse_trial(mapping, base):
    """ค่าทดลองจากฟอร์ม/URL (cycle, reserve, overstock) → (PlanParams, errors, is_trial)
    is_trial = ต่างจากค่ามาตรฐาน (base)"""
    params, errors = _apply(base, mapping, TRIAL_FIELDS)
    return params, errors, params != base


def parse_settings(mapping, base):
    """ค่ามาตรฐานจากหน้าตั้งค่า → (PlanParams, errors) errors = ค่าที่ห้ามบันทึก (ช่วงค่า/ Max < Min) ส่วนคำเตือนดู check_params()"""
    params, errors = _apply(base, mapping, SETTING_FIELDS)
    params = replace(params, show_minmax=str(mapping.get('show_minmax', '')).lower() in ('1', 'on', 'true', 'yes'))
    if params.max_months < params.min_months:
        errors.append('Max (เดือน) ต้องไม่น้อยกว่า Min (เดือน)')
    if params.expire_months != params.expire_months.to_integral_value():
        errors.append('ใกล้หมดอายุ (เดือน): ต้องเป็นจำนวนเต็ม')
    return params, errors


def check_params(params):
    """คำเตือนความสัมพันธ์ของค่า (ไม่ใช่ error ของช่วงค่า)"""
    warnings = []
    if params.overstock_weeks < params.horizon_weeks:
        warnings.append('เกณฑ์เกินคลังน้อยกว่า (รอบการเบิก + สัปดาห์สำรอง) — ยาที่มีพอดีเป้าหมายจะถูกนับเป็น "เกินคลัง"')
    return warnings


# ── ตัวช่วยตัวเลข ────────────────────────────────────────────────
def _d(value):
    if value is None or value == '':
        return None
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def _num(value):
    d = _d(value)
    return d if d is not None else _ZERO


def _ceil(value):
    """ปัดขึ้นเป็นจำนวนเต็ม — round 6 ตำแหน่งก่อน กันเศษทศนิยมจิ๋วจากการหารไม่ลงตัวทำให้ปัดขึ้นเกิน 1 หน่วย"""
    return Decimal(value).quantize(_SIX).to_integral_value(rounding=ROUND_CEILING)


def _plain(value):
    """ตัวเลขสำหรับข้อความหมายเหตุ: 300 ไม่ใช่ 3E+2"""
    text = format(Decimal(value).normalize(), 'f')
    return text


def _round_to_pack(raw_need, pack_qty):
    if raw_need <= 0:
        return _ZERO
    if pack_qty is not None and pack_qty > 1:
        return _ceil(raw_need / pack_qty) * pack_qty
    return _ceil(raw_need)


# ── คำนวณรายการเดียว ──────────────────────────────────────────────
def _plan_one(fact, params):
    shown_left = _num(fact.get(F_LEFT))                    # ยอดคงเหลือตาม HOSxP (แสดงผล/มูลค่า)
    expired = max(_num(fact.get(F_EXPIRED)), _ZERO)
    left = shown_left - expired                           # ยอดใช้ได้ = ไม่นับของหมดอายุแล้ว (ใช้วางแผน)
    main_left = _d(fact.get(F_MAIN_LEFT))
    pending = _num(fact.get(F_PENDING))
    used = _num(fact.get(F_USED))
    days = _num(fact.get(F_DAYS))
    days = days if days >= 1 else Decimal(1)
    price = _d(fact.get(F_PRICE))
    price = price if price is not None and price > 0 else None
    pack_qty = _d(fact.get(F_PACK_QTY))
    unit = fact.get(F_UNIT) or ''

    per_week = used * 7 / days
    per_month = used * 30 / days
    has_use = used > 0

    target = _ceil(per_week * params.horizon_weeks) if has_use else _ZERO
    need_raw = max(_ZERO, target - left - pending) if has_use else _ZERO
    need_units = _ceil(need_raw) if need_raw > 0 else _ZERO
    need = _round_to_pack(need_raw, pack_qty)
    weeks = (left / per_week) if has_use and left >= 0 else None

    if not has_use:
        status = S_IDLE
    elif left <= 0:
        status = S_OUT
    elif weeks < CRITICAL_WEEKS:
        status = S_CRITICAL
    elif left < target:
        status = S_NEED
    elif weeks > params.overstock_weeks:
        status = S_OVER
    else:
        status = S_OK

    value = max(shown_left, _ZERO) * price if price is not None else _ZERO
    need_value = need * price if price is not None else _ZERO
    use_value = per_month * price if price is not None else _ZERO
    excess = (max(_ZERO, left - per_week * params.overstock_weeks) * price
              if status == S_OVER and price is not None else _ZERO)

    notes = []
    if shown_left < 0:
        notes.append(NOTE_NEGATIVE)
    if expired > 0:
        notes.append(f'มีของหมดอายุ {_plain(expired)}')
    if not fact.get(F_HAS_BASE):
        notes.append(NOTE_NO_BASE)
    if pending > 0:
        notes.append(f'มีค้างเบิก {_plain(pending)}')
    if need > 0 and price is None:
        notes.append(NOTE_NO_PRICE)
    if need > 0 and main_left is not None and main_left < need:
        notes.append(NOTE_MAIN_SHORT)

    pack_label = None
    if pack_qty is not None and pack_qty > 1:
        pack_label = f"{(fact.get(F_PACK_NAME) or '').strip() or 'แพ็ค'} ละ {_plain(pack_qty)} {unit}".strip()

    row = {
        C_RANK: 0, C_DEPT: fact.get(F_DEPT), C_NAME: fact.get(F_NAME), C_UNIT: unit, C_TYPE: fact.get(F_TYPE),
        C_STATUS: status, C_LEFT: shown_left, C_PENDING: pending, C_MONTH: per_month, C_WEEK: per_week,
        C_TARGET: target, C_NEED_RAW: need_units, C_NEED: need, C_PACK: pack_label, C_WEEKS: weeks,
        C_PRICE: price, C_VALUE: value, C_NEED_VALUE: need_value, C_EXCESS: excess, C_USE_VALUE: use_value,
        C_ABC: None, C_NOTE: ' | '.join(notes), C_MAIN: main_left,
        C_ITEM_ID: fact.get(F_ITEM_ID), C_DEPT_ID: fact.get(F_DEPT_ID), C_GENERIC: fact.get(F_GENERIC),
        '_used': used, '_days': days, '_pack_qty': pack_qty, '_pack_name': (fact.get(F_PACK_NAME) or '').strip() or 'แพ็ค',
        '_need_price_missing': need > 0 and price is None,
        '_expired': expired, '_main_short': need > 0 and main_left is not None and main_left < need,
        '_main_name': fact.get(F_MAIN_NAME),
    }
    if params.show_minmax:
        min_stock = used * 30 * params.min_months / days
        max_stock = used * 30 * params.max_months / days
        row[C_MIN] = min_stock
        row[C_MAX] = max_stock
        row[C_NEED_MINMAX] = _round_to_pack(max(_ZERO, max_stock - left - pending), pack_qty) if has_use else _ZERO
    row['_sort'] = (left / per_week) if has_use else None
    return row


def _assign_abc(rows):
    ranked = sorted((r for r in rows if r[C_USE_VALUE] > 0), key=lambda r: (-r[C_USE_VALUE], r[C_NAME] or ''))
    total = sum((r[C_USE_VALUE] for r in ranked), _ZERO)
    if total <= 0:
        return
    cumulative = _ZERO
    for r in ranked:
        before = cumulative / total
        cumulative += r[C_USE_VALUE]
        after = cumulative / total
        r[C_ABC] = 'A' if before < ABC_A_LIMIT else 'B' if after <= ABC_B_LIMIT else 'C'


def split_unstocked(facts):
    """แยก "วัสดุที่ไม่ได้ถือสต็อก" ออกจากข้อเท็จจริง → (ที่ใช้วางแผน, ที่ซ่อน)
    ยอดติดลบของวัสดุที่ห้องจ่ายยาแค่คิดเงิน (เช่น ไม้ค้ำยัน) ไม่ได้แปลว่าต้องเบิก — ยาไม่เคยถูกซ่อน (SQL ตั้ง flag ให้เฉพาะวัสดุ)"""
    kept, hidden = [], []
    for f in facts:
        (hidden if f.get(F_UNSTOCKED) else kept).append(f)
    return kept, hidden


def plan_rows(facts, params):
    """ข้อเท็จจริงรายยา → แถวแผนเรียงตามความเร่งด่วน (สถานะ แล้วพอใช้น้อยก่อน ยอดติดลบมาก่อน) พร้อมกลุ่ม ABC"""
    rows = [_plan_one(f, params) for f in facts]
    _assign_abc(rows)
    rank = {s: i for i, s in enumerate(STATUS_ORDER)}

    def key(r):
        sort_value = r['_sort']
        return (rank[r[C_STATUS]], sort_value is None, sort_value if sort_value is not None else _ZERO, r[C_NAME] or '')

    rows.sort(key=key)
    for i, r in enumerate(rows, start=1):
        r[C_RANK] = i
        del r['_sort']
    return rows


def plan(facts, params):
    """ข้อเท็จจริงจาก sql/02 → (แถวแผน, สรุป) — ซ่อนวัสดุที่ไม่ได้ถือสต็อกก่อน แล้วแนบรายชื่อไว้ในสรุป"""
    kept, hidden = split_unstocked(facts)
    rows = plan_rows(kept, params)
    return rows, summarize(rows, hidden)


# ── รายละเอียดรายการ (modal) ─────────────────────────────────────
TREND_RECENT_WEEKS = 4          # ใช้เฉลี่ยช่วงหลัง = 4 สัปดาห์เต็มล่าสุด
TREND_WARN_PCT = 30             # ต่างจากใช้เฉลี่ย/สัปดาห์ที่ใช้คำนวณเกินนี้ → เตือน (ไม่เปลี่ยนตัวเลขควรเบิก)
TREND_WARN_MIN = Decimal(10)    # เตือนเฉพาะรายการที่ใช้ ≥ 10 หน่วย/สัปดาห์ (ค่าเฉลี่ยใดค่าหนึ่ง) — ยาใช้น้อยมาก % แกว่งแรงโดยไม่มีความหมาย


def explain(row, params):
    """ที่มาของ "ควรเบิกเพิ่ม" ทีละขั้น + พอใช้หลังเบิก (CONTEXT.md) — จากแถวแผนที่คำนวณด้วยค่าเดียวกับบนจอ"""
    per_week = row[C_WEEK]
    pack_qty = row.get('_pack_qty')
    has_pack = pack_qty is not None and pack_qty > 1
    after = None
    if per_week > 0:
        after = (row[C_LEFT] + row[C_PENDING] + row[C_NEED]) / per_week
    return {
        'used': row['_used'], 'days': row['_days'], 'per_week': per_week,
        'cycle': params.cycle_weeks, 'reserve': params.reserve_weeks, 'target': row[C_TARGET],
        'left': row[C_LEFT], 'pending': row[C_PENDING], 'need_units': row[C_NEED_RAW], 'need': row[C_NEED],
        'pack_qty': pack_qty if has_pack else None, 'pack_name': row.get('_pack_name') if has_pack else None,
        'packs': (row[C_NEED] / pack_qty) if has_pack else None,
        'weeks_now': row[C_WEEKS], 'weeks_after': after,
    }


def usage_trend(week_rows, per_week, today, first_date=None):
    """ยอดใช้รายสัปดาห์ (สัปดาห์เริ่มวันจันทร์) → แท่งกราฟ + ใช้เฉลี่ย 4 สัปดาห์เต็มล่าสุด เทียบกับค่าที่ใช้คำนวณ
    สัปดาห์ที่ไม่ครบ (สัปดาห์นี้ และสัปดาห์ที่เริ่มก่อน first_date = วันแรกของข้อมูล) → แสดงจาง ไม่นับในค่าเฉลี่ยช่วงหลัง"""
    current = today - timedelta(days=today.weekday())
    rows = sorted(week_rows, key=lambda w: w['วันที่'])
    peak = max((_num(w['จำนวน']) for w in rows), default=_ZERO)
    bars = []
    for w in rows:
        qty = _num(w['จำนวน'])
        start = w['วันที่']
        bars.append({'start': start, 'end': start + timedelta(days=6), 'qty': qty, 'partial': start >= current or (first_date is not None and start < first_date),
                     'pct': float(qty * 100 / peak) if peak > 0 else 0.0})
    complete = [b['qty'] for b in bars if not b['partial']]
    recent = None
    if len(complete) >= TREND_RECENT_WEEKS:
        recent = sum(complete[-TREND_RECENT_WEEKS:], _ZERO) / TREND_RECENT_WEEKS
    diff = None
    if recent is not None and per_week > 0:
        diff = int(((recent - per_week) * 100 / per_week).to_integral_value())
    avg_pct = min(100.0, float(per_week * 100 / peak)) if peak > 0 else 0.0   # เส้นค่าเฉลี่ยที่ใช้คำนวณบนกราฟ
    return {'bars': bars, 'recent_avg': recent, 'calc_avg': per_week, 'diff_pct': diff, 'avg_pct': avg_pct,
            'warn': (diff is not None and abs(diff) > TREND_WARN_PCT
                     and max(recent, per_week) >= TREND_WARN_MIN)}


# รูปแบบยาจากหน่วยนับใน HOSxP → ไอคอนใน header ของ modal (หน่วยที่ไม่รู้จัก = other)
# จับคู่ที่ "ต้นคำ" ของหน่วย จึงรองรับตัวย่อแบบ HOSxP (TAB, CAP, BOT, AMP, INJ) · ลำดับมีผล: หลอดฉีด ต้องเป็นยาฉีดก่อนถึง หลอด
DOSAGE_FORMS = (
    ('tablet', ('tab', 'cap', 'เม็ด', 'แคปซูล')),
    ('injection', ('amp', 'vial', 'inj', 'prefilled', 'syr', 'หลอดฉีด', 'ขวดฉีด')),
    ('inhaler', ('inhal', 'actuation', 'mdi')),
    ('bottle', ('bot', 'jar', 'ขวด', 'กระปุก')),
    ('sachet', ('sachet', 'sach', 'ซอง')),
    ('tube', ('tube', 'หลอด')),
)
_UNIT_WORDS = re.compile(r'[a-z]+|[\u0e00-\u0e7f]+')


def dosage_form(unit):
    words = _UNIT_WORDS.findall((unit or '').strip().lower())
    for form, keys in DOSAGE_FORMS:
        if any(w.startswith(k) for w in words for k in keys):
            return form
    return 'other'


# ── สรุปสำหรับหน้า Dashboard และ export ────────────────────────────
def summarize(rows, unstocked=()):
    """unstocked = ข้อเท็จจริงที่ split_unstocked ซ่อนไว้ — แสดงรายชื่อเท่านั้น ไม่นับในตัวเลขใด ๆ"""
    total_stock_value = sum((r[C_VALUE] for r in rows), _ZERO)
    total_need_value = sum((r[C_NEED_VALUE] for r in rows), _ZERO)

    by_status = []
    for s in STATUS_ORDER:
        members = [r for r in rows if r[C_STATUS] == s]
        by_status.append({'status': s, 'cls': STATUS_CLASS[s], 'count': len(members),
                          'stock_value': sum((r[C_VALUE] for r in members), _ZERO),
                          'need_value': sum((r[C_NEED_VALUE] for r in members), _ZERO)})

    type_names = sorted({r[C_TYPE] or '(ไม่ระบุชนิด)' for r in rows})
    by_type = []
    for name in type_names:
        members = [r for r in rows if (r[C_TYPE] or '(ไม่ระบุชนิด)') == name]
        by_type.append({'type': name, 'count': len(members), 'need_items': sum(1 for r in members if r[C_NEED] > 0),
                        'stock_value': sum((r[C_VALUE] for r in members), _ZERO),
                        'need_value': sum((r[C_NEED_VALUE] for r in members), _ZERO)})
    by_type.sort(key=lambda t: (-t['stock_value'], t['type']))

    by_abc = []
    for g in ('A', 'B', 'C'):
        members = [r for r in rows if r[C_ABC] == g]
        by_abc.append({'abc': g, 'count': len(members), 'use_value': sum((r[C_USE_VALUE] for r in members), _ZERO),
                       'need_items': sum(1 for r in members if r[C_NEED] > 0)})

    counts = {b['status']: b['count'] for b in by_status}
    top_value = sorted((r for r in rows if r[C_NEED_VALUE] > 0), key=lambda r: (-r[C_NEED_VALUE], r[C_NAME] or ''))
    urgent = [r for r in rows if r[C_STATUS] in URGENT]
    return {
        'total_items': len(rows),
        'need_items': sum(1 for r in rows if r[C_NEED] > 0),               # ต้องเบิกรอบนี้ (ทุกสถานะ ที่ควรเบิกเพิ่ม > 0)
        'critical_items': len(urgent),                                      # หมด + วิกฤต (พอใช้ไม่ถึง 1 สัปดาห์)
        'need_value': total_need_value,
        'overstock_items': counts[S_OVER],
        'idle_items': counts[S_IDLE],
        'stock_value': total_stock_value,
        'unknown_price_need': sum(1 for r in rows if r['_need_price_missing']),
        'negative_items': sum(1 for r in rows if NOTE_NEGATIVE in (r[C_NOTE] or '')),
        'excess_value': sum((r[C_EXCESS] for r in rows), _ZERO),
        'counts': counts,
        'status_class': STATUS_CLASS,
        'by_status': by_status,
        'by_type': by_type,
        'by_abc': by_abc,
        'top_value': top_value[:TOP_VALUE_ROWS],
        'need_list': [r for r in rows if r[C_NEED] > 0],                  # ต้องเบิกรอบนี้ เรียงตามความเร่งด่วนอยู่แล้ว
        'unknown_price_rows': [r for r in rows if r['_need_price_missing']],
        'negative_rows': [r for r in rows if NOTE_NEGATIVE in (r[C_NOTE] or '')],
        'expired_rows': [r for r in rows if r['_expired'] > 0],
        'main_short_rows': [r for r in rows if r['_main_short']],
        'critical': urgent[:CRITICAL_ROWS],
        'critical_total': len(urgent),
        'unstocked_rows': sorted(unstocked, key=lambda f: f.get(F_NAME) or ''),
    }
