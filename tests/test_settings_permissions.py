"""ค่ามาตรฐานการวางแผนเบิก (หน้าตั้งค่า) และสิทธิ์ผู้ใช้ (หน้าสิทธิ์ผู้ใช้) — เก็บใน SQLite ของแอป ไม่แตะ HOSxP"""
import re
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
    html = viewer.get('/need').get_data(as_text=True)
    assert 'value="3"' in html and 'class="trial-flag"' not in html            # คนอื่นเห็นค่ามาตรฐานใหม่ ไม่ใช่ค่าทดลอง
    assert 'class="trial-flag"' in viewer.get('/need?cycle=2').get_data(as_text=True)   # 2 ต่างจากมาตรฐานใหม่ (3) จึงเป็นค่าทดลอง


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
    assert 'สิทธิ์ผู้ใช้' not in viewer.get('/need').get_data(as_text=True).split('<main')[0]        # ลิงก์เมนูเห็นเฉพาะผู้ดูแล
    assert 'สิทธิ์ผู้ใช้' in admin.get('/').get_data(as_text=True).split('<main')[0]


def test_env_admin_is_listed_and_cannot_be_removed_from_the_web(admin):
    html = admin.get('/permissions').get_data(as_text=True)
    assert 'admin1' in html and 'ถอนผ่านหน้าเว็บไม่ได้' in html
    r = admin.post('/permissions', data={'action': 'revoke', 'login': 'admin1'}, headers=ORIGIN)
    assert r.status_code == 400 and 'ผู้ดูแลเซิร์ฟเวอร์กำหนดไว้' in r.get_data(as_text=True)
    r = admin.post('/permissions', data={'action': 'grant', 'login': 'admin1', 'role': 'settings'}, headers=ORIGIN)
    assert r.status_code == 400


def test_search_finds_active_officers_only(admin):
    html = admin.get('/permissions?q=ภก').get_data(as_text=True)
    assert 'editor1' in html and 'pharm1' in html and 'gone' not in html
    assert 'ไม่พบผู้ใช้ HOSxP' in admin.get('/permissions?q=ไม่มีใคร').get_data(as_text=True)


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
    assert 'href="/compare"' not in viewer.get('/need').get_data(as_text=True)


def test_admin_turns_the_compare_page_on_with_history(app, admin, viewer):
    admin.post('/settings', data=form(compare_page='1'), headers=ORIGIN)
    assert ext(app)['plan_settings'].tools()['compare_page'] is True
    assert ('compare_page', '0', '1', 'admin1') in {(h['key'], h['old_value'], h['new_value'], h['changed_by'])
                                                    for h in ext(app)['plan_settings'].history()}
    assert 'href="/compare"' in viewer.get('/need').get_data(as_text=True)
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


def test_admin_sets_the_near_expiry_window_with_history(app, admin):
    assert ext(app)['plan_settings'].current().expire_months == 3                    # ค่าเริ่มต้น
    assert 'name="expire_months"' in admin.get('/settings').get_data(as_text=True)
    admin.post('/settings', data=form(expire_months='6'), headers=ORIGIN)
    assert ext(app)['plan_settings'].current().expire_months == 6
    assert ('expire_months', '3', '6') in {(h['key'], h['old_value'], h['new_value']) for h in ext(app)['plan_settings'].history()}
    assert admin.post('/settings', data=form(expire_months='0'), headers=ORIGIN).status_code == 400


def test_settings_page_has_a_live_worked_example_and_plain_words(admin):
    html = admin.get('/settings').get_data(as_text=True)
    example = html.split('class="panel example-panel"')[1].split('</aside>')[0]
    assert 'data-ex="need"' in example and '>220<' in example            # 100 × (2 + 1) − 80
    assert 'aria-current="page"' in html.split('<span>ตั้งค่า</span>')[0][-300:]


def test_pages_do_not_show_technical_words(admin):
    for url in ('/', '/need', '/items', '/expiry', '/settings', '/permissions'):
        html = admin.get(url).get_data(as_text=True)
        visible = re.sub(r'<[^>]+>', ' ', re.sub(r'<(script|svg)[\s\S]*?</\1>', ' ', html))
        for word in ('.env', 'officer', 'ADMIN_LOGINS'):
            assert word not in visible, (url, word)


def test_mobile_more_menu_lists_only_the_pages_the_user_may_open(admin, viewer):
    html = admin.get('/more').get_data(as_text=True)
    menu = html.split('class="panel more-list"')[1].split('</nav>')[0]
    assert '<span>ตั้งค่า</span>' in menu and '<span>สิทธิ์ผู้ใช้</span>' in menu and 'ออกจากระบบ' in html
    assert 'href="/more" aria-current="page"' in html
    menu = viewer.get('/more').get_data(as_text=True).split('class="panel more-list"')[1].split('</nav>')[0]
    assert 'สิทธิ์ผู้ใช้' not in menu and 'ตั้งค่า' not in menu


def test_admin_picks_a_system_font_for_everyone_with_history(app, admin, viewer):
    page = admin.get('/settings').get_data(as_text=True)
    assert 'name="ui_font" value="system" checked' in page and 'value="kanit"' in page and 'fonts/kanit.css' in page
    assert 'class="app"' in viewer.get('/need').get_data(as_text=True)                  # ยังไม่เลือก = ฟอนต์ของเครื่อง
    admin.post('/settings', data=form(ui_font='kanit'), headers=ORIGIN)
    html = viewer.get('/need').get_data(as_text=True)
    assert '<body class="app font-kanit">' in html and 'href="/static/fonts/kanit.css"' in html
    assert 'fonts/sarabun.css' not in html                                              # โหลดเฉพาะฟอนต์ที่เลือก
    history = ext(app)['plan_settings'].history()
    assert ('ui_font', 'system', 'kanit') in {(h['key'], h['old_value'], h['new_value']) for h in history}


def test_unknown_font_falls_back_to_the_system_font(app, admin):
    admin.post('/settings', data=form(ui_font='../../etc/passwd'), headers=ORIGIN)
    assert ext(app)['plan_settings'].ui_font() == 'system'
    assert 'font-' not in admin.get('/need').get_data(as_text=True).split('<body')[1].split('>')[0]


def test_every_font_choice_has_its_files_in_static():
    import config
    import fonts
    for slug in fonts.FONTS:
        css = config.BASE_DIR / 'static' / 'fonts' / f'{slug}.css'
        text = css.read_text(encoding='utf-8')
        assert f'body.font-{slug}' in text and 'https://' not in text                     # ไม่ดึงจากภายนอกตอนเปิดเว็บ
        for ref in __import__('re').findall(r'url\(([^)]+)\)', text):
            assert (css.parent / ref).is_file(), ref
