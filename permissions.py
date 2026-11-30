"""สิทธิ์ผู้ใช้ของแอป — เก็บใน SQLite ของแอป (ADR 0004) ไม่เขียน HOSxP

ทุก officer ที่ active ยังเข้าดู dashboard ได้เหมือนเดิม (ADR 0002) · สิทธิ์ที่เพิ่มคือ "แก้ค่ามาตรฐาน" กับ "ผู้ดูแลระบบ"
ผู้ดูแลคนแรกมาจาก ADMIN_LOGINS ใน .env — ถอน/เปลี่ยนผ่านหน้าเว็บไม่ได้ (กันผู้ดูแลล็อกตัวเองออก)
"""
import time

import appdb
from hosxp import HosxpError

ROLE_ADMIN = 'admin'
ROLE_SETTINGS = 'settings'
ROLE_LABELS = {ROLE_ADMIN: 'ผู้ดูแลระบบ', ROLE_SETTINGS: 'แก้ค่ามาตรฐาน'}

OFFICER_ONE_SQL = ("SELECT officer_login_name AS login, officer_name AS name FROM officer "
                   "WHERE officer_login_name = %(login)s AND officer_active = 'Y' LIMIT 1")
OFFICER_SEARCH_SQL = ("SELECT officer_login_name AS login, officer_name AS name FROM officer "
                      "WHERE officer_active = 'Y' AND (officer_login_name ILIKE %(q)s OR officer_name ILIKE %(q)s) "
                      "ORDER BY officer_name, officer_login_name LIMIT 20")


class RoleError(ValueError):
    """คำขอจัดการสิทธิ์ไม่ถูกต้อง (ข้อความภาษาไทยแสดงผู้ใช้ได้)"""


def _like_pattern(text):
    text = (text or '').strip()[:50]
    for ch in ('\\', '%', '_'):
        text = text.replace(ch, '\\' + ch)
    return f'%{text}%'


class Permissions:
    def __init__(self, settings, hosxp, clock=time.time):
        self.settings = settings
        self.hosxp = hosxp
        self._clock = clock

    # ── อ่าน ─────────────────────────────────────────────────
    def env_admins(self):
        return set(self.settings.admin_logins)

    def role_of(self, login):
        if not login:
            return None
        if login in self.env_admins():
            return ROLE_ADMIN
        conn = appdb.connect(self.settings.app_db_path)
        try:
            row = conn.execute('SELECT role FROM user_roles WHERE login=?', (login,)).fetchone()
        finally:
            conn.close()
        return row['role'] if row else None

    def is_admin(self, login):
        return self.role_of(login) == ROLE_ADMIN

    def can_edit_settings(self, login):
        return self.role_of(login) in (ROLE_ADMIN, ROLE_SETTINGS)

    def list_roles(self):
        """ผู้ที่มีสิทธิ์ทั้งหมด: ผู้ดูแลจาก .env (fixed) ก่อน แล้วตามที่เพิ่มในแอป"""
        conn = appdb.connect(self.settings.app_db_path)
        try:
            rows = conn.execute('SELECT login, role, name, granted_by, granted_at FROM user_roles '
                                'ORDER BY role, login').fetchall()
        finally:
            conn.close()
        result = [{'login': login, 'role': ROLE_ADMIN, 'label': ROLE_LABELS[ROLE_ADMIN], 'name': None, 'fixed': True,
                   'granted_by': '.env', 'granted_at': None} for login in sorted(self.env_admins())]
        result += [dict(r, label=ROLE_LABELS.get(r['role'], r['role']), fixed=False) for r in rows
                   if r['login'] not in self.env_admins()]
        return result

    def history(self, limit=30):
        conn = appdb.connect(self.settings.app_db_path)
        try:
            rows = conn.execute('SELECT login, old_role, new_role, changed_by, changed_at FROM role_history '
                                'ORDER BY id DESC LIMIT ?', (limit,)).fetchall()
        finally:
            conn.close()
        return [dict(r, old_label=ROLE_LABELS.get(r['old_role']), new_label=ROLE_LABELS.get(r['new_role'])) for r in rows]

    def search_officers(self, query):
        """ค้นหา officer ที่ active จาก HOSxP (อ่านอย่างเดียว) — ว่าง = ไม่ค้น"""
        if not (query or '').strip():
            return []
        return [dict(r) for r in self.hosxp.fetch(OFFICER_SEARCH_SQL, {'q': _like_pattern(query)})]

    # ── เขียน (ลง SQLite ของแอปเท่านั้น) ─────────────────────────
    def grant(self, login, role, by):
        login = (login or '').strip()
        if role not in ROLE_LABELS:
            raise RoleError('ระบุสิทธิ์ไม่ถูกต้อง')
        if not login:
            raise RoleError('ต้องเลือกผู้ใช้')
        if login in self.env_admins():
            raise RoleError('ผู้ดูแลที่ผู้ดูแลเซิร์ฟเวอร์กำหนดไว้ เปลี่ยนผ่านหน้าเว็บไม่ได้')
        try:
            rows = self.hosxp.fetch(OFFICER_ONE_SQL, {'login': login})
        except HosxpError:
            raise RoleError('ติดต่อ HOSxP ไม่ได้ในขณะนี้ ลองใหม่อีกครั้ง') from None
        if not rows:
            raise RoleError('ไม่พบผู้ใช้นี้ใน HOSxP หรือบัญชีถูกระงับ')
        name = (rows[0].get('name') or '').strip() or login
        now = self._clock()
        conn = appdb.connect(self.settings.app_db_path)
        try:
            conn.execute('BEGIN IMMEDIATE')
            old = conn.execute('SELECT role FROM user_roles WHERE login=?', (login,)).fetchone()
            if old and old['role'] == role:
                conn.rollback()
                return False
            conn.execute('INSERT INTO user_roles (login, role, name, granted_by, granted_at) VALUES (?,?,?,?,?) '
                         'ON CONFLICT(login) DO UPDATE SET role=excluded.role, name=excluded.name, '
                         'granted_by=excluded.granted_by, granted_at=excluded.granted_at', (login, role, name, by, now))
            conn.execute('INSERT INTO role_history (login, old_role, new_role, changed_by, changed_at) VALUES (?,?,?,?,?)',
                         (login, old['role'] if old else None, role, by, now))
            conn.commit()
        finally:
            conn.close()
        return True

    def revoke(self, login, by):
        login = (login or '').strip()
        if login in self.env_admins():
            raise RoleError('ผู้ดูแลที่ผู้ดูแลเซิร์ฟเวอร์กำหนดไว้ ถอนผ่านหน้าเว็บไม่ได้')
        now = self._clock()
        conn = appdb.connect(self.settings.app_db_path)
        try:
            conn.execute('BEGIN IMMEDIATE')
            old = conn.execute('SELECT role FROM user_roles WHERE login=?', (login,)).fetchone()
            if not old:
                conn.rollback()
                return False
            conn.execute('DELETE FROM user_roles WHERE login=?', (login,))
            conn.execute('INSERT INTO role_history (login, old_role, new_role, changed_by, changed_at) VALUES (?,?,NULL,?,?)',
                         (login, old['role'], by, now))
            conn.commit()
        finally:
            conn.close()
        return True
