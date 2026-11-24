import pytest

import auth as auth_mod
from helpers import ORIGIN, login, md5_upper


# ── ตรวจรหัสผ่านแบบ HOSxP ────────────────────────────────────────
@pytest.mark.parametrize('record, password, expected', [
    ({'officer_login_password_md5': md5_upper('abc'), 'officer_login_password': ''}, 'abc', True),
    ({'officer_login_password_md5': md5_upper('abc').lower(), 'officer_login_password': ''}, 'abc', True),   # แฮชตัวพิมพ์เล็กก็ได้
    ({'officer_login_password_md5': md5_upper('abc'), 'officer_login_password': ''}, 'abd', False),
    ({'officer_login_password_md5': '', 'officer_login_password': 'plainpw'}, 'plainpw', True),
    ({'officer_login_password_md5': '', 'officer_login_password': 'plainpw'}, 'PLAINPW', False),            # รหัสธรรมดาแยกตัวพิมพ์
    ({'officer_login_password_md5': None, 'officer_login_password': None}, 'anything', False),              # ไม่มีรหัสเลย = เข้าไม่ได้
    ({'officer_login_password_md5': md5_upper('abc'), 'officer_login_password': ''}, '', False),            # รหัสว่าง
    ({'officer_login_password_md5': md5_upper('รหัสไทย'), 'officer_login_password': ''}, 'รหัสไทย', True),
])
def test_password_matches(record, password, expected):
    assert auth_mod.password_matches(record, password) is expected


# ── ต้อง login ก่อน ───────────────────────────────────────────────
def test_unauthenticated_page_redirects_to_login_with_next(client):
    r = client.get('/partials/live?bg=1')
    assert r.status_code == 302 and '/login?next=' in r.headers['Location']


def test_unauthenticated_htmx_gets_401_with_hx_redirect(client):
    r = client.get('/partials/live?bg=1', headers={'HX-Request': 'true'})
    assert r.status_code == 401 and r.headers['HX-Redirect'].endswith('/login')


def test_public_endpoints_need_no_login(client, fake):
    assert client.get('/healthz').status_code == 200
    assert client.get('/login').status_code == 200
    assert fake.calls == []                                   # ไม่แตะ HOSxP


def test_correct_password_logs_in_and_unlocks_pages(client):
    r = login(client)
    assert r.status_code == 302 and r.headers['Location'] == '/'
    page = client.get('/')
    assert page.status_code == 200 and 'ภก.ทดสอบ' in page.get_data(as_text=True)


def test_plain_password_officer_can_login(client):
    assert login(client, 'plain1', 'plainpw').status_code == 302


@pytest.mark.parametrize('user, password', [
    ('pharm1', 'wrong'), ('nobody', 's3cret!'), ('', 's3cret!'), ('pharm1', ''),
    ('gone', 'x'),                                             # officer_active ไม่ใช่ 'Y'
])
def test_bad_credentials_are_rejected(client, user, password):
    r = login(client, user, password)
    assert r.status_code == 401
    assert 'บัญชีหรือรหัสผ่านไม่ถูกต้อง' in r.get_data(as_text=True)
    assert client.get('/').status_code == 302                  # ยังเข้าหน้าหลักไม่ได้


def test_error_message_does_not_reveal_whether_user_exists(client):
    a = login(client, 'nobody', 'x').get_data(as_text=True)
    b = login(client, 'pharm1', 'x').get_data(as_text=True)
    assert 'บัญชีหรือรหัสผ่านไม่ถูกต้อง' in a and 'บัญชีหรือรหัสผ่านไม่ถูกต้อง' in b


# ── กันเดารหัส ───────────────────────────────────────────────────
def test_five_failures_lock_the_ip_even_for_correct_password(client):
    for _ in range(5):
        assert login(client, 'pharm1', 'bad').status_code == 401
    r = login(client, 'pharm1', 's3cret!')
    assert r.status_code == 429 and 'ลองใหม่ในอีก' in r.get_data(as_text=True)


def test_lock_expires_after_15_minutes(app, client):
    for _ in range(5):
        login(client, 'pharm1', 'bad')
    a = app.extensions['pharmacy']['auth']
    base = a._clock()
    a._clock = lambda: base + 15 * 60 + 1
    assert login(client).status_code == 302


def test_successful_login_resets_failure_count(client):
    for _ in range(4):
        login(client, 'pharm1', 'bad')
    assert login(client).status_code == 302
    client.post('/logout', headers=ORIGIN)
    for _ in range(4):
        assert login(client, 'pharm1', 'bad').status_code == 401        # นับใหม่จาก 0 ไม่ใช่ล็อกที่ครั้งที่ 5 รวม


def test_hosxp_down_at_login_is_503_and_not_counted_as_a_failure(client, fake):
    fake.down = True
    for _ in range(6):
        assert login(client).status_code == 503
    fake.down = False
    assert login(client).status_code == 302                    # ไม่ถูกล็อก เพราะไม่ใช่ความผิดของผู้ใช้


# ── session ───────────────────────────────────────────────────────
def test_post_requires_same_origin(client):
    login(client)
    assert client.post('/logout').status_code == 403                                  # ไม่มี Origin/Referer
    assert client.post('/logout', headers={'Origin': 'http://evil.example'}).status_code == 403
    assert client.post('/logout', headers=ORIGIN).status_code == 302


def test_logout_ends_session(client):
    login(client)
    client.post('/logout', headers=ORIGIN)
    assert client.get('/').status_code == 302


@pytest.mark.parametrize('target', ['//evil.example', 'https://evil.example/x', '/\\evil.example', 'javascript:alert(1)'])
def test_open_redirect_is_blocked(client, target):
    r = client.post('/login', data={'username': 'pharm1', 'password': 's3cret!', 'next': target}, headers=ORIGIN)
    assert r.status_code == 302 and r.headers['Location'] == '/'


def test_internal_next_is_honoured(client):
    r = client.post('/login', data={'username': 'pharm1', 'password': 's3cret!', 'next': '/partials/live'},
                    headers=ORIGIN)
    assert r.headers['Location'] == '/partials/live'


def test_idle_for_8_hours_logs_out(app, client):
    login(client)
    a = app.extensions['pharmacy']['auth']
    base = a._clock()
    a._clock = lambda: base + 8 * 3600 + 5
    assert client.get('/').status_code == 302


def test_background_polling_does_not_extend_the_session(app, client):
    login(client)
    a = app.extensions['pharmacy']['auth']
    base = a._clock()
    a._clock = lambda: base + 5 * 3600
    assert client.get('/partials/live?bg=1').status_code == 200      # polling ตอน 5 ชม. ไม่ต่ออายุ
    a._clock = lambda: base + 8 * 3600 + 5
    assert client.get('/').status_code == 302                         # ครบ 8 ชม. นับจากการใช้งานจริงครั้งสุดท้าย


def test_real_activity_extends_the_session(app, client):
    login(client)
    a = app.extensions['pharmacy']['auth']
    base = a._clock()
    a._clock = lambda: base + 5 * 3600
    assert client.get('/').status_code == 200                         # ผู้ใช้เปิดหน้าเองตอน 5 ชม.
    a._clock = lambda: base + 9 * 3600
    assert client.get('/').status_code == 200


def test_deactivated_officer_is_logged_out_within_recheck_window(app, client, fake):
    login(client)
    assert client.get('/').status_code == 200
    fake.officers['pharm1']['active'] = False
    a = app.extensions['pharmacy']['auth']
    base = a._clock()
    a._clock = lambda: base + 301                                     # แคช "ยัง active" หมดอายุ (5 นาที)
    assert client.get('/').status_code == 302


def test_hosxp_outage_keeps_logged_in_users_for_up_to_a_day(app, client, fake):
    login(client)
    a = app.extensions['pharmacy']['auth']
    base = a._clock()
    fake.down = True
    # เดินเวลาทีละไม่เกิน 8 ชม. และมีการใช้งานทุกครั้ง (ไม่ให้ idle 8 ชม. ไปบังกติกา "สำเนาเก่าไม่เกิน 1 วัน")
    for hours in (0.2, 7, 14, 21, 23.9):
        a._clock = lambda h=hours: base + h * 3600                    # แคชหมดอายุ + HOSxP ล่ม → ใช้สำเนาเก่าได้
        assert client.get('/').status_code == 200, hours
    a._clock = lambda: base + 24.1 * 3600                             # สำเนาเก่าเกิน 1 วัน → ต้อง login ใหม่
    assert client.get('/').status_code == 302
    with client.session_transaction() as s:
        assert 'login' not in s


def test_hosxp_outage_without_any_cached_officer_does_not_let_anyone_through(app, client, fake):
    login(client)
    app.extensions['pharmacy']['auth']._active.invalidate()           # จำลองแอปเพิ่งรีสตาร์ต แต่ cookie ยังอยู่
    fake.down = True
    assert client.get('/').status_code == 302


def test_session_cookie_flags(client):
    r = login(client)
    cookie = r.headers['Set-Cookie']
    assert 'HttpOnly' in cookie and 'SameSite=Lax' in cookie


def test_login_never_stores_password_or_hash_in_session(client):
    login(client)
    with client.session_transaction() as s:
        assert set(s.keys()) <= {'login', 'name', 'last_active', '_permanent'}
