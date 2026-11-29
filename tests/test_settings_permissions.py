"""ค่ามาตรฐานการวางแผนเบิก (หน้าตั้งค่า) และสิทธิ์ผู้ใช้ (หน้าสิทธิ์ผู้ใช้) — เก็บใน SQLite ของแอป ไม่แตะ HOSxP"""
import appdb
import pytest

from helpers import ORIGIN, login, stock_row, xlsx_bytes


def as_user(app, user, password):
    c = app.test_client()
    login(c, user, password)
    return c


@pytest.fixture
def admin(app):
    return as_user(app, 'admin1', 'adminpw')


@pytest.fixture
def viewer(client):
    login(client)                                  # pharm1 = officer ทั่วไป ไม่มีสิทธิ์พิเศษ
    return client


def form(**kw):
    base = {'cycle': '2', 'reserve': '1', 'overstock': '13', 'min_months': '1', 'max_months': '3'}
    base.update(kw)
    return base


def ext(app):
    return app.extensions['pharmacy']


# ── ค่ามาตรฐาน ──────────────────────────────────────────────────
def test_defaults_come_from_env_when_nothing_saved(app, viewer):
    html = viewer.get('/settings').get_data(as_text=True)
    assert 'value="2"' in html and 'value="1"' in html and 'value="13"' in html
    assert 'ยังไม่เคยมีการแก้ค่ามาตรฐาน' in html
    assert ext(app)['plan_settings'].current().cycle_weeks == 2


def test_everyone_can_view_but_a_plain_officer_cannot_save(app, viewer):
    html = viewer.get('/settings').get_data(as_text=True)
    assert 'disabled' in html and 'บันทึกค่ามาตรฐาน' not in html and 'ดูค่าได้อย่างเดียว' in html
    r = viewer.post('/settings', data=form(cycle='4'), headers=ORIGIN)
    assert r.status_code == 403
    assert ext(app)['plan_settings'].current().cycle_weeks == 2


def test_admin_saves_standard_values_with_history(app, admin):
    r = admin.post('/settings', data=form(cycle='3', reserve='0.5', overstock='10'), headers=ORIGIN, follow_redirects=True)
    assert r.status_code == 200 and 'บันทึกค่ามาตรฐานแล้ว' in r.get_data(as_text=True)
    current = ext(app)['plan_settings'].current()
    assert (current.cycle_weeks, current.reserve_weeks, current.overstock_weeks) == (3, 0.5, 10)
    history = ext(app)['plan_settings'].history()
    assert {(h['key'], h['old_value'], h['new_value'], h['changed_by']) for h in history} == {
        ('cycle_weeks', '2', '3', 'admin1'), ('reserve_weeks', '1', '0.5', 'admin1'), ('overstock_weeks', '13', '10', 'admin1')}
    page = admin.get('/settings').get_data(as_text=True)
    assert 'admin1' in page and 'รอบการเบิก (สัปดาห์)' in page


def test_saved_standard_becomes_the_dashboard_default_for_everyone(app, admin, viewer):
    admin.post('/settings', data=form(cycle='3'), headers=ORIGIN)
    html = viewer.get('/').get_data(as_text=True)
    assert 'value="3"' in html and 'class="params is-trial"' not in html            # คนอื่นเห็นค่ามาตรฐานใหม่ ไม่ใช่ค่าทดลอง
    assert 'class="params is-trial"' in viewer.get('/?cycle=2').get_data(as_text=True)   # 2 ต่างจากมาตรฐานใหม่ (3) จึงเป็นค่าทดลอง


def test_saving_unchanged_values_writes_no_history(app, admin):
    admin.post('/settings', data=form(), headers=ORIGIN)
    assert ext(app)['plan_settings'].history() == [] and ext(app)['plan_settings'].last_update() is None


def test_invalid_values_are_rejected_and_nothing_is_saved(app, admin):
    for bad in (form(cycle='0'), form(cycle='9'), form(overstock='abc'), form(reserve='-1'), form(min_months='3', max_months='2')):
        r = admin.post('/settings', data=bad, headers=ORIGIN)
        assert r.status_code == 400, bad
    assert ext(app)['plan_settings'].history() == [] and ext(app)['plan_settings'].current().cycle_weeks == 2


def test_minmax_toggle_is_saved_and_checkbox_off_means_off(app, admin):
    admin.post('/settings', data=form(show_minmax='1', min_months='2', max_months='4'), headers=ORIGIN)
    cur = ext(app)['plan_settings'].current()
    assert cur.show_minmax and cur.min_months == 2 and cur.max_months == 4
    admin.post('/settings', data=form(min_months='2', max_months='4'), headers=ORIGIN)       # ไม่ติ๊ก = ปิด
    assert not ext(app)['plan_settings'].current().show_minmax


def test_settings_post_from_another_origin_is_refused(admin):
    assert admin.post('/settings', data=form(cycle='4'), headers={'Origin': 'http://evil.example'}).status_code == 403
    assert admin.post('/settings', data=form(cycle='4')).status_code == 403                   # ไม่มี Origin/Referer


def test_settings_require_login(client):
    assert client.get('/settings').status_code == 302
    assert client.post('/settings', data=form(), headers=ORIGIN).status_code in (302, 401)


def test_corrupt_stored_value_falls_back_to_default(app):
    conn = appdb.connect(app.extensions['pharmacy']['settings'].app_db_path)
    conn.execute("INSERT INTO app_settings (key, value, updated_by, updated_at) VALUES ('cycle_weeks', 'abc', 'x', 1)")
    conn.commit()
    conn.close()
    assert ext(app)['plan_settings'].current().cycle_weeks == 2


# ── สิทธิ์ผู้ใช้ ─────────────────────────────────────────────────
def test_permissions_page_is_admin_only(app, admin, viewer):
    assert viewer.get('/permissions').status_code == 403
    assert viewer.post('/permissions', data={'action': 'grant', 'login': 'plain1', 'role': 'settings'}, headers=ORIGIN).status_code == 403
    assert admin.get('/permissions').status_code == 200
    assert 'สิทธิ์ผู้ใช้' not in viewer.get('/').get_data(as_text=True).split('<main')[0]        # ลิงก์เมนูเห็นเฉพาะผู้ดูแล
    assert 'สิทธิ์ผู้ใช้' in admin.get('/').get_data(as_text=True).split('<main')[0]


def test_env_admin_is_listed_and_cannot_be_removed_from_the_web(admin):
    html = admin.get('/permissions').get_data(as_text=True)
    assert 'admin1' in html and 'ถอนผ่านหน้าเว็บไม่ได้' in html
    r = admin.post('/permissions', data={'action': 'revoke', 'login': 'admin1'}, headers=ORIGIN)
    assert r.status_code == 400 and '.env' in r.get_data(as_text=True)
    r = admin.post('/permissions', data={'action': 'grant', 'login': 'admin1', 'role': 'settings'}, headers=ORIGIN)
    assert r.status_code == 400


def test_search_finds_active_officers_only(admin):
    html = admin.get('/permissions?q=ภก').get_data(as_text=True)
    assert 'editor1' in html and 'pharm1' in html and 'gone' not in html
    assert 'ไม่พบ officer' in admin.get('/permissions?q=ไม่มีใคร').get_data(as_text=True)


def test_search_text_is_a_parameter_not_sql(app, admin, fake):
    admin.get("/permissions?q=a%25b'; DROP TABLE officer;--")
    sql, params = next((s, p) for s, p in fake.calls if 'ILIKE' in s)
    assert 'DROP' not in sql and '%(q)s' in sql
    assert params['q'].startswith('%') and '\\%' in params['q']                # % ของผู้ใช้ถูก escape ไม่ใช่ตัวแทนอักขระ


def test_grant_editor_role_lets_them_save_and_records_history(app, admin):
    r = admin.post('/permissions', data={'action': 'grant', 'login': 'editor1', 'role': 'settings'}, headers=ORIGIN)
    assert r.status_code == 200 and 'เพิ่มสิทธิ์แล้ว' in r.get_data(as_text=True)
    editor = as_user(app, 'editor1', 'editorpw')
    assert editor.post('/settings', data=form(cycle='4'), headers=ORIGIN).status_code == 302
    assert ext(app)['plan_settings'].current().cycle_weeks == 4
    assert editor.get('/permissions').status_code == 403                                 # แก้ค่าได้ แต่จัดการสิทธิ์ไม่ได้
    history = ext(app)['permissions'].history()
    assert history[0]['login'] == 'editor1' and history[0]['new_role'] == 'settings' and history[0]['changed_by'] == 'admin1'


def test_granting_the_same_role_twice_is_a_noop(app, admin):
    data = {'action': 'grant', 'login': 'editor1', 'role': 'settings'}
    admin.post('/permissions', data=data, headers=ORIGIN)
    r = admin.post('/permissions', data=data, headers=ORIGIN)
    assert 'มีสิทธิ์นี้อยู่แล้ว' in r.get_data(as_text=True) and len(ext(app)['permissions'].history()) == 1


def test_revoke_removes_the_ability_to_save(app, admin):
    admin.post('/permissions', data={'action': 'grant', 'login': 'editor1', 'role': 'settings'}, headers=ORIGIN)
    r = admin.post('/permissions', data={'action': 'revoke', 'login': 'editor1'}, headers=ORIGIN)
    assert 'ถอนสิทธิ์แล้ว' in r.get_data(as_text=True)
    editor = as_user(app, 'editor1', 'editorpw')
    assert editor.post('/settings', data=form(cycle='4'), headers=ORIGIN).status_code == 403
    assert [h['new_role'] for h in ext(app)['permissions'].history()] == [None, 'settings']


def test_admin_role_can_be_granted_through_the_web(app, admin):
    admin.post('/permissions', data={'action': 'grant', 'login': 'editor1', 'role': 'admin'}, headers=ORIGIN)
    assert as_user(app, 'editor1', 'editorpw').get('/permissions').status_code == 200


@pytest.mark.parametrize('data', [{'action': 'grant', 'login': 'nobody', 'role': 'settings'},       # ไม่มีใน HOSxP
                                  {'action': 'grant', 'login': 'gone', 'role': 'settings'},         # ถูกระงับ
                                  {'action': 'grant', 'login': 'editor1', 'role': 'root'},          # สิทธิ์ที่ไม่มีจริง
                                  {'action': 'grant', 'login': '', 'role': 'settings'}])
def test_grant_validates_user_and_role(app, admin, data):
    r = admin.post('/permissions', data=data, headers=ORIGIN)
    assert r.status_code == 400 and ext(app)['permissions'].history() == []


def test_unknown_action_is_400(admin):
    assert admin.post('/permissions', data={'action': 'delete-everything'}, headers=ORIGIN).status_code == 400


def test_permission_changes_never_write_to_hosxp(admin, fake):
    admin.post('/permissions', data={'action': 'grant', 'login': 'editor1', 'role': 'settings'}, headers=ORIGIN)
    admin.post('/permissions', data={'action': 'revoke', 'login': 'editor1'}, headers=ORIGIN)
    for sql, _ in fake.calls:
        assert sql.lstrip().upper().startswith(('SELECT', 'WITH')), sql[:60]


def test_settings_page_warns_when_overstock_is_below_the_planning_horizon(app, admin):
    admin.post('/settings', data=form(cycle='8', reserve='4', overstock='10'), headers=ORIGIN)      # บันทึกได้ แต่ต้องเตือน
    assert ext(app)['plan_settings'].current().overstock_weeks == 10
    assert 'เกณฑ์เกินคลังน้อยกว่า' in admin.get('/settings').get_data(as_text=True)


# ── สวิตช์หน้าเทียบยอดกับ HOSxP ─────────────────────────────────
def upload(client, data, name='export.xlsx', headers=ORIGIN):
    import io
    return client.post('/compare', data={'file': (io.BytesIO(data), name)}, headers=headers,
                       content_type='multipart/form-data')


ACY_EXPORT = xlsx_bytes([[1, 'Acyclovir 400 mg', 'tablet', 'เวชภัณฑ์ยา', 1553, 800, 1280, 699]])   # Dashboard (fake) = 854


def test_compare_page_is_off_by_default(viewer):
    assert viewer.get('/compare').status_code == 404
    assert 'href="/compare"' not in viewer.get('/').get_data(as_text=True)


def test_admin_turns_the_compare_page_on_with_history(app, admin, viewer):
    admin.post('/settings', data=form(compare_page='1'), headers=ORIGIN)
    assert ext(app)['plan_settings'].tools()['compare_page'] is True
    assert ('compare_page', '0', '1', 'admin1') in {(h['key'], h['old_value'], h['new_value'], h['changed_by'])
                                                    for h in ext(app)['plan_settings'].history()}
    assert 'href="/compare"' in viewer.get('/').get_data(as_text=True)
    assert viewer.get('/compare').status_code == 200
    admin.post('/settings', data=form(), headers=ORIGIN)                          # ไม่ติ๊ก = ปิด
    assert viewer.get('/compare').status_code == 404


def test_a_plain_officer_cannot_flip_the_switch(app, viewer):
    assert viewer.post('/settings', data=form(compare_page='1'), headers=ORIGIN).status_code == 403
    assert ext(app)['plan_settings'].tools()['compare_page'] is False


def test_any_logged_in_user_can_upload_an_export_when_on(app, admin, viewer):
    admin.post('/settings', data=form(compare_page='1'), headers=ORIGIN)
    r = upload(viewer, ACY_EXPORT)
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and 'Acyclovir 400 mg' in html and 'ตรงเป๊ะ 0 / 1' in html
    assert 'มูลค่ารวม' in html and 'ยอดใช้ตรงกัน' not in html


def test_unit_is_not_repeated_when_the_name_already_has_it(app, admin, viewer, fake):
    admin.post('/settings', data=form(compare_page='1'), headers=ORIGIN)
    fake.stock_rows = [stock_row('Syringe Disp. 10mL. ; 100 ชิ้น', **{'ยอดคงเหลือ': 1, 'หน่วย': 'ชิ้น'})]
    data = xlsx_bytes([[1, 'Syringe Disp. 10mL. ; 100 ชิ้น', 'ชิ้น', 'วัสดุ', 280, 280, 588, 0]])
    assert '100 ชิ้น <small' not in upload(viewer, data).get_data(as_text=True)


def test_bad_upload_shows_an_error_and_cross_site_post_is_refused(app, admin, viewer):
    admin.post('/settings', data=form(compare_page='1'), headers=ORIGIN)
    r = upload(viewer, b'x', name='export.csv')
    assert r.status_code == 400 and 'ไฟล์ .xls หรือ .xlsx' in r.get_data(as_text=True)
    assert upload(viewer, ACY_EXPORT, headers={'Origin': 'http://evil.example'}).status_code == 403


def test_too_large_upload_stays_on_the_compare_page_with_a_message(app, admin, viewer):
    admin.post('/settings', data=form(compare_page='1'), headers=ORIGIN)
    app.config['MAX_CONTENT_LENGTH'] = 1000                                      # ลดเพดานในทดสอบ (จริง 5 MB)
    r = upload(viewer, b'x' * 5000)
    html = r.get_data(as_text=True)
    assert r.status_code == 413 and 'ไฟล์ใหญ่เกินไป' in html and 'enctype="multipart/form-data"' in html


# ── ยอดยกมา (ADR 0005) ──────────────────────────────────────────
def upload_opening(client, data, headers=ORIGIN):
    import io
    return client.post('/compare', data={'file': (io.BytesIO(data), 'export.xlsx'), 'set_opening': '1'},
                       headers=headers, content_type='multipart/form-data')


def receipt(item_id, name, draw=0, other=0):
    return {'รหัสรายการ': item_id, 'ชื่อรายการ': name, 'เบิกเข้า': draw, 'รับเข้าอื่น': other}


def test_admin_sets_opening_stock_from_the_export_and_it_reaches_the_sql(app, admin, fake):
    import opening
    admin.post('/settings', data=form(compare_page='1'), headers=ORIGIN)
    assert 'ตั้งยอดยกมาจากไฟล์นี้' in admin.get('/compare').get_data(as_text=True)
    assert 'ยังไม่เคยตั้ง' in admin.get('/compare').get_data(as_text=True)
    fake.receipt_rows = [receipt(599, 'Acyclovir 400 mg', draw=1000, other=3), receipt(600, 'อื่น')]
    r = upload_opening(admin, ACY_EXPORT)                                       # ยอดรับในไฟล์ 1553
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and 'ตั้งยอดยกมา 1 รายการ' in html and 'admin1' in html
    settings = ext(app)['settings']
    assert opening.params(settings.app_db_path) == {'open_dept': [1], 'open_item': [599], 'open_qty': [550]}
    assert fake.calls[-1][1]['open_item'] == [599]                              # query ยอดคงเหลือหลังตั้ง ส่งยอดยกมาเข้าไปแล้ว


def test_a_plain_officer_cannot_set_opening_stock(app, admin, viewer, fake):
    import opening
    admin.post('/settings', data=form(compare_page='1'), headers=ORIGIN)
    assert 'ตั้งยอดยกมาจากไฟล์นี้' not in viewer.get('/compare').get_data(as_text=True)
    fake.receipt_rows = [receipt(599, 'Acyclovir 400 mg')]
    assert upload_opening(viewer, ACY_EXPORT).status_code == 403
    assert opening.params(ext(app)['settings'].app_db_path)['open_item'] is None


def test_setting_opening_from_a_file_without_receipts_is_refused(app, admin, fake):
    import opening
    admin.post('/settings', data=form(compare_page='1'), headers=ORIGIN)
    fake.receipt_rows = [receipt(599, 'Acyclovir 400 mg', draw=1000)]
    no_recv = xlsx_bytes([[1, 'Acyclovir 400 mg', 'tablet', 'เวชภัณฑ์ยา', None, 800, 1280, 699]])
    r = upload_opening(admin, no_recv)
    assert r.status_code == 400 and 'ตั้งยอดยกมาไม่ได้' in r.get_data(as_text=True)
    assert opening.params(ext(app)['settings'].app_db_path)['open_item'] is None
