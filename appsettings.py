"""ค่ามาตรฐานการวางแผนเบิก — เก็บใน SQLite ของแอป (ไม่ใช่ HOSxP) มีผลกับทุกคน พร้อมประวัติ ใคร/เมื่อไร/ค่าเดิม→ใหม่

ค่าที่ยังไม่เคยบันทึกใช้ค่าเริ่มต้นจาก .env (config.py) · ค่าทดลองบนหน้าจอไม่ผ่านที่นี่ (planning.parse_trial)
"""
import time
from dataclasses import replace
from decimal import Decimal, InvalidOperation

import appdb
import fonts
from planning import PlanParams

KEYS = ('cycle_weeks', 'reserve_weeks', 'overstock_weeks', 'show_minmax', 'min_months', 'max_months', 'expire_months')
LABELS = {
    'cycle_weeks': 'รอบการเบิก (สัปดาห์)', 'reserve_weeks': 'สัปดาห์สำรอง', 'overstock_weeks': 'เกณฑ์เกินคลัง (สัปดาห์)',
    'show_minmax': 'แสดงคอลัมน์ Min/Max คู่กัน', 'min_months': 'Min (เดือน)', 'max_months': 'Max (เดือน)',
    'expire_months': 'ใกล้หมดอายุ (เดือน)', 'compare_page': 'หน้าเทียบยอดกับ HOSxP', 'ui_font': 'ฟอนต์ของระบบ',
}
# สวิตช์เปิด/ปิดเครื่องมือ (ไม่ใช่ค่าวางแผน) — เก็บตารางเดียวกับค่ามาตรฐาน พร้อมประวัติ · ค่าเริ่มต้น = ปิด
TOOL_KEYS = ('compare_page',)
ON_OFF_KEYS = ('show_minmax',) + TOOL_KEYS
# หน้าตาของระบบ (ข้อความ ไม่ใช่ตัวเลข) — มีผลกับทุกคน · ค่าเริ่มต้น = ฟอนต์ของเครื่อง
TEXT_KEYS = ('ui_font',)


def _to_text(key, value):
    if key in TEXT_KEYS:
        return str(value)
    if key in ON_OFF_KEYS:
        return '1' if value else '0'
    return format(Decimal(value).normalize(), 'f')


class PlanSettings:
    def __init__(self, settings, clock=time.time):
        self.settings = settings
        self._clock = clock

    def defaults(self):
        s = self.settings
        return PlanParams(cycle_weeks=s.plan_cycle_weeks, reserve_weeks=s.plan_reserve_weeks,
                          overstock_weeks=s.plan_overstock_weeks, show_minmax=s.plan_show_minmax,
                          min_months=s.min_months, max_months=s.max_months)

    def _stored(self):
        conn = appdb.connect(self.settings.app_db_path)
        try:
            return {r['key']: r for r in conn.execute('SELECT key, value, updated_by, updated_at FROM app_settings')}
        finally:
            conn.close()

    def current(self):
        """ค่ามาตรฐานที่ใช้อยู่ = ค่าที่บันทึกไว้ ทับค่าเริ่มต้นจาก .env (ค่าในฐานที่อ่านไม่ได้ถูกข้าม)"""
        params = self.defaults()
        values = {}
        for key, row in self._stored().items():
            if key not in KEYS:
                continue
            try:
                values[key] = (row['value'] == '1') if key == 'show_minmax' else Decimal(row['value'])
            except InvalidOperation:
                continue
        return replace(params, **values)

    def last_update(self):
        """(login, เวลา) ของการแก้ครั้งล่าสุด หรือ None ถ้ายังไม่เคยแก้"""
        stored = self._stored()
        if not stored:
            return None
        latest = max(stored.values(), key=lambda r: r['updated_at'])
        return latest['updated_by'], latest['updated_at']

    def tools(self):
        """{key: เปิดอยู่ไหม} ของสวิตช์เครื่องมือ — ยังไม่เคยบันทึก = ปิด"""
        stored = self._stored()
        return {k: (stored[k]['value'] == '1') if k in stored else False for k in TOOL_KEYS}

    def ui_font(self):
        """ฟอนต์ของระบบที่เลือกไว้ (slug ใน fonts.CHOICES) — ยังไม่เคยเลือก/ค่าเสีย = ฟอนต์ของเครื่อง"""
        row = self._stored().get('ui_font')
        return fonts.valid(row['value']) if row else fonts.SYSTEM

    def save(self, params, login, tools=None, ui_font=None):
        """บันทึกค่ามาตรฐาน (+ สวิตช์เครื่องมือ / ฟอนต์ ถ้าส่งมา) คืนรายการ key ที่เปลี่ยนจริง — ไม่เปลี่ยนก็ไม่เขียนประวัติ"""
        old, old_tools = self.current(), self.tools()
        pairs = [(k, getattr(old, k), getattr(params, k)) for k in KEYS]
        pairs += [(k, old_tools[k], bool(tools[k])) for k in TOOL_KEYS if tools is not None and k in tools]
        if ui_font is not None:
            pairs.append(('ui_font', self.ui_font(), fonts.valid(ui_font)))
        now = self._clock()
        changed = []
        conn = appdb.connect(self.settings.app_db_path)
        try:
            conn.execute('BEGIN IMMEDIATE')
            for key, before_v, after_v in pairs:
                before, after = _to_text(key, before_v), _to_text(key, after_v)
                if before == after:
                    continue
                conn.execute('INSERT INTO app_settings (key, value, updated_by, updated_at) VALUES (?,?,?,?) '
                             'ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_by=excluded.updated_by, '
                             'updated_at=excluded.updated_at', (key, after, login, now))
                conn.execute('INSERT INTO settings_history (key, old_value, new_value, changed_by, changed_at) VALUES (?,?,?,?,?)',
                             (key, before, after, login, now))
                changed.append(key)
            conn.commit()
        finally:
            conn.close()
        return changed

    def history(self, limit=20):
        conn = appdb.connect(self.settings.app_db_path)
        try:
            rows = conn.execute('SELECT key, old_value, new_value, changed_by, changed_at FROM settings_history '
                                'ORDER BY id DESC LIMIT ?', (limit,)).fetchall()
        finally:
            conn.close()
        return [dict(r, label=LABELS.get(r['key'], r['key'])) for r in rows]
