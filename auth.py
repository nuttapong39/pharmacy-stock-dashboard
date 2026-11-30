"""เข้าสู่ระบบด้วยบัญชี HOSxP (ตาราง officer) — ADR 0002

พอร์ตมาจาก
  - IPD Overview  app/Hosxp/OfficerRepository.php + app/Auth/HosxpUserProvider.php (ตรวจรหัสผ่าน, แคชชื่อ)
  - finger-scan-notify  auth.py (guard, กันเดารหัสต่อ IP, idle, same-origin, safe next)

กติกา
  - ทุก officer ที่ officer_active = 'Y' เข้าได้ (Phase 1) · รหัสผ่านตรวจเหมือน HOSxP: MD5 ตัวพิมพ์ใหญ่ หรือรหัสแบบไม่เข้ารหัส
  - แอปไม่เก็บรหัสผ่าน/แฮชที่ไหนเลย (แคชเก็บแค่ login + ชื่อ)
  - ตรวจซ้ำว่ายัง active ทุก 5 นาที (ถูกระงับแล้วหลุดเอง) ; HOSxP ล่ม → ใช้สำเนาเก่าได้ไม่เกิน 1 วัน
  - ผิด 5 ครั้งล็อก 15 นาที/IP · ไม่ได้ใช้งาน 8 ชม. ออกจากระบบ (คำขอ polling ?bg=1 ไม่นับ) · non-GET ต้อง same-origin
  - ไม่มี remember-me
"""
import hashlib
import hmac
import time
from datetime import timedelta
from urllib.parse import urlsplit

from flask import jsonify, redirect, render_template, request, session, url_for

import appdb
from cache import QueryCache
from hosxp import HosxpError

MAX_FAILURES = 5
LOCK_SECONDS = 15 * 60
IDLE_SECONDS = 8 * 3600
STALE_MAX_SECONDS = 24 * 3600
ACTIVE_RECHECK_SECONDS = 300
PUBLIC_ENDPOINTS = {'login', 'static', 'healthz'}

OFFICER_FOR_LOGIN_SQL = (
    'SELECT officer_login_name, officer_name, officer_login_password, officer_login_password_md5 '
    "FROM officer WHERE officer_login_name = %(login)s AND officer_active = 'Y' LIMIT 1")
OFFICER_ACTIVE_SQL = (
    'SELECT officer_login_name AS login, officer_name AS name '
    "FROM officer WHERE officer_login_name = %(login)s AND officer_active = 'Y' LIMIT 1")


def password_matches(record, password):
    """เทียบเวลาคงที่ — MD5 ตัวพิมพ์ใหญ่ หรือรหัสแบบไม่เข้ารหัส (เหมือน HosxpUserProvider)"""
    if not password:
        return False
    given = password.encode('utf-8')
    md5_stored = (record.get('officer_login_password_md5') or '').strip()
    plain_stored = record.get('officer_login_password') or ''
    ok = False
    if md5_stored:
        given_md5 = hashlib.md5(given).hexdigest().upper()
        ok = hmac.compare_digest(md5_stored.upper().encode(), given_md5.encode())
    if not ok and plain_stored:
        ok = hmac.compare_digest(plain_stored.encode('utf-8'), given)
    return ok


class Auth:
    def __init__(self, settings, hosxp, clock=time.time):
        self.settings = settings
        self.hosxp = hosxp
        self._clock = clock
        # ใช้นาฬิกาเดียวกับ Auth (เรียกผ่าน self._clock ทุกครั้ง) เพื่อให้เวลาในแคช/idle/ล็อกเดาไม่เหลื่อมกัน
        self._active = QueryCache(ttl=ACTIVE_RECHECK_SECONDS, clock=lambda: self._clock())

    # ── ตาราง officer ────────────────────────────────────────────
    def find_for_login(self, login):
        rows = self.hosxp.fetch(OFFICER_FOR_LOGIN_SQL, {'login': login})
        return rows[0] if rows else None

    def remember_active(self, login, name):
        """เพิ่ง login ผ่าน = รู้แล้วว่า active → บันทึกลงแคช (ถ้า HOSxP ล่มทันทีหลังนั้นจะไม่ถูกเด้งออก)"""
        self._active.put(('officer', login), [{'login': login, 'name': name}])

    def active_officer(self, login):
        """คืน (ชื่อ|None, อายุข้อมูลเป็นวินาที, เป็นข้อมูลเก่าเพราะ HOSxP ล่มหรือไม่)"""
        res = self._active.get(('officer', login),
                               lambda: self.hosxp.fetch(OFFICER_ACTIVE_SQL, {'login': login}))
        age = self._clock() - res.fetched_at
        if not res.rows:
            return None, age, res.stale
        name = (res.rows[0].get('name') or '').strip() or login
        return name, age, res.stale

    # ── กันเดารหัส (ต่อ IP) ──────────────────────────────────────
    def locked_seconds(self, ip):
        conn = appdb.connect(self.settings.app_db_path)
        try:
            row = conn.execute('SELECT locked_until FROM login_attempts WHERE ip=?', (ip,)).fetchone()
        finally:
            conn.close()
        return max(0, int(row['locked_until'] - self._clock())) if row and row['locked_until'] else 0

    def record_failure(self, ip):
        """อ่าน-เพิ่ม-เขียนใน transaction เดียว (waitress มีหลาย thread การนับต้องไม่หาย)"""
        conn = appdb.connect(self.settings.app_db_path)
        try:
            conn.execute('BEGIN IMMEDIATE')
            row = conn.execute('SELECT failures FROM login_attempts WHERE ip=?', (ip,)).fetchone()
            failures = (row['failures'] if row else 0) + 1
            locked_until = self._clock() + LOCK_SECONDS if failures >= MAX_FAILURES else 0
            conn.execute("""INSERT INTO login_attempts (ip, failures, locked_until) VALUES (?, ?, ?)
                            ON CONFLICT(ip) DO UPDATE SET failures=excluded.failures,
                                                          locked_until=excluded.locked_until""",
                         (ip, 0 if locked_until else failures, locked_until))
            conn.commit()
        finally:
            conn.close()

    def clear_failures(self, ip):
        conn = appdb.connect(self.settings.app_db_path)
        try:
            conn.execute('DELETE FROM login_attempts WHERE ip=?', (ip,))
            conn.commit()
        finally:
            conn.close()


# ── Flask ─────────────────────────────────────────────────────────
def _is_htmx():
    return request.headers.get('HX-Request') == 'true'


def is_background_poll():
    """คำขอนี้มาจากการรีเฟรชอัตโนมัติทุก 5 นาที (?bg=1) ไม่ใช่คนกด"""
    return request.args.get('bg') == '1'


def _wants_json():
    return request.method != 'GET' or request.is_json or request.path.startswith('/api/')


def _same_origin():
    own = f'{request.scheme}://{request.host}'
    origin = request.headers.get('Origin')
    if origin:
        return origin == own
    referer = request.headers.get('Referer', '')
    return referer == own or referer.startswith(own + '/')


def _safe_next(target):
    """รับเฉพาะ path ภายในระบบ (กัน open redirect)"""
    target = (target or '').strip()
    parts = urlsplit(target)
    if not target.startswith('/') or target.startswith(('//', '/\\')) or parts.scheme or parts.netloc:
        return url_for('dashboard')
    return target


def _login_required_response():
    if _is_htmx():
        resp = jsonify({'success': False, 'message': 'กรุณาเข้าสู่ระบบ', 'login_required': True})
        resp.status_code = 401
        resp.headers['HX-Redirect'] = url_for('login')
        return resp
    if _wants_json():
        return jsonify({'success': False, 'message': 'กรุณาเข้าสู่ระบบ', 'login_required': True}), 401
    return redirect(url_for('login', next=request.full_path.rstrip('?')))


def install(app, auth):
    app.secret_key = auth.settings.secret_key
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax',
                      SESSION_COOKIE_SECURE=False,                     # HTTP ในวง VLAN (Phase 1)
                      SESSION_COOKIE_NAME='pharmacy_stock_session',
                      PERMANENT_SESSION_LIFETIME=timedelta(seconds=IDLE_SECONDS))

    @app.before_request
    def guard():
        if request.method not in ('GET', 'HEAD', 'OPTIONS') and not _same_origin():
            return jsonify({'success': False, 'message': 'คำขอไม่ได้มาจากหน้าของระบบ'}), 403
        if request.endpoint is None or request.endpoint in PUBLIC_ENDPOINTS:
            return None

        login = session.get('login')
        now = auth._clock()
        if not login or now - float(session.get('last_active') or 0) > IDLE_SECONDS:
            session.clear()
            return _login_required_response()
        try:
            name, age, stale = auth.active_officer(login)
        except HosxpError:                      # ไม่มีสำเนาเก่าและ HOSxP ล่ม → ไม่ปล่อยผ่านโดยไม่ตรวจ
            session.clear()
            return _login_required_response()
        if name is None or (stale and age > STALE_MAX_SECONDS):
            session.clear()
            return _login_required_response()
        session['name'] = name
        if not is_background_poll():             # polling เบื้องหลังไม่นับเป็นการใช้งาน (ไม่งั้น session ไม่มีวันหมดอายุ)
            session['last_active'] = now
        return None

    @app.context_processor
    def _ctx():
        return {'user_name': session.get('name'), 'user_login': session.get('login')}

    @app.route('/login', methods=['GET', 'POST'])
    def login():
        next_url = request.values.get('next', '')
        if request.method != 'POST':            # GET/HEAD (ตัวตรวจสุขภาพ) ไม่ใช่การกรอกรหัส จึงไม่นับรหัสผิด
            if session.get('login'):
                return redirect(_safe_next(next_url))
            return render_template('login.html', next=next_url, error=None)

        ip = request.remote_addr or '-'
        wait = auth.locked_seconds(ip)
        if wait:
            return render_template('login.html', next=next_url,
                                   error=f'กรอกรหัสผิดหลายครั้ง ลองใหม่ในอีก {wait // 60 + 1} นาที'), 429
        login_name = (request.form.get('username') or '').strip()[:100]
        password = request.form.get('password') or ''
        try:
            record = auth.find_for_login(login_name) if login_name and password else None
        except HosxpError:                      # HOSxP ล่ม ไม่ใช่ความผิดของผู้ใช้ → ไม่นับรหัสผิด
            return render_template('login.html', next=next_url,
                                   error='ติดต่อ HOSxP ไม่ได้ในขณะนี้ กรุณาลองใหม่อีกครั้ง'), 503
        if not record or not password_matches(record, password):
            auth.record_failure(ip)
            return render_template('login.html', next=next_url,
                                   error='บัญชีหรือรหัสผ่านไม่ถูกต้อง'), 401

        auth.clear_failures(ip)
        name = (record.get('officer_name') or '').strip() or record['officer_login_name']
        auth.remember_active(record['officer_login_name'], name)
        session.clear()
        session.permanent = True
        session.update(login=record['officer_login_name'], name=name, last_active=auth._clock())
        return redirect(_safe_next(next_url))

    @app.route('/logout', methods=['POST'])
    def logout():
        session.clear()
        return redirect(url_for('login'))
