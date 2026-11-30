"""Flask app: หน้าเว็บ + HTMX partials + ตั้งค่า/สิทธิ์ + export"""
from datetime import date, datetime, timedelta
from decimal import Decimal

from flask import Flask, Response, abort, g, redirect, render_template, request, session, url_for
from werkzeug.middleware.proxy_fix import ProxyFix

import appdb
import appsettings
import auth as auth_mod
import compare_export
import config
import data as data_mod
import export
import fonts
import overview
import permissions as perm_mod
import planning
import sqlfiles
from cache import QueryCache
from hosxp import Hosxp, HosxpError

ERROR_TEXT = 'ติดต่อ HOSxP ไม่ได้ในขณะนี้ — ระบบจะลองใหม่อัตโนมัติ'
DEFAULT_DEPARTMENT_LABEL = 'คลังย่อยห้องจ่ายยา'
MAX_UPLOAD_BYTES = 5 * 1024 * 1024          # ไฟล์ export คลังย่อยจริงราว 130 KB


def fmt_num(value, decimals=0):
    if value is None or value == '':
        return '–'
    try:
        return f'{float(value):,.{decimals}f}'
    except (TypeError, ValueError):
        return str(value)


def fmt_num1(value):
    """อัตราการใช้: ทศนิยม 1 ตำแหน่ง แต่ไม่แสดง .0 (100 ไม่ใช่ 100.0 / 221.5 คงเดิม)"""
    text = fmt_num(value, 1)
    return text[:-2] if text.endswith('.0') else text


def fmt_date(value):
    if isinstance(value, (date, datetime)):
        return f'{value.day:02d}/{value.month:02d}/{value.year + 543}'
    return '–' if value in (None, '') else str(value)


def fmt_plain(value):
    """ตัวเลขในช่องกรอก: 2 ไม่ใช่ 2.0 / 0.5 ไม่ใช่ 0.50"""
    try:
        return format(value.normalize(), 'f')
    except AttributeError:
        return str(value)


def bar_rows(pairs):
    """[(ป้าย, ค่า, คลาสสี, ข้อความค่า)] → แถวกราฟแท่งแนวนอน (ความกว้างเป็นเปอร์เซ็นต์ของค่าสูงสุด)"""
    top = max((v for _, v, _, _ in pairs), default=0)
    return [{'label': label, 'cls': cls, 'text': text, 'pct': round(float(v) * 100 / float(top), 1) if top else 0}
            for label, v, cls, text in pairs]


def create_app(settings=None, hosxp=None, queries=None):
    settings = settings or config.load()
    if not settings.secret_key:
        raise RuntimeError('ต้องตั้ง SECRET_KEY ใน .env (python -c "import secrets; print(secrets.token_hex(32))")')
    appdb.init(settings.app_db_path)
    hosxp = hosxp or Hosxp(settings)
    queries = queries or sqlfiles.load_dir(config.SQL_DIR)
    data = data_mod.Data(settings, hosxp, queries, QueryCache(ttl=settings.cache_seconds))
    auth = auth_mod.Auth(settings, hosxp)
    plan_settings = appsettings.PlanSettings(settings)
    perms = perm_mod.Permissions(settings, hosxp)

    app = Flask(__name__)
    app.config['MAX_CONTENT_LENGTH'] = MAX_UPLOAD_BYTES
    if settings.trust_proxy:                       # อยู่หลัง nginx → ใช้ IP ผู้ใช้จริงจาก X-Forwarded-For
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.jinja_env.filters['num'] = fmt_num
    app.jinja_env.filters['plain'] = fmt_plain
    app.jinja_env.filters['num1'] = fmt_num1
    app.jinja_env.filters['thdate'] = fmt_date
    app.jinja_env.filters['thdatetime'] = lambda ts: export.thai_datetime(ts)
    auth_mod.install(app, auth)

    @app.context_processor
    def _permission_context():
        login = session.get('login')
        ui_font = plan_settings.ui_font()                 # ฟอนต์ของระบบ (หน้าตั้งค่า) — มีผลกับทุกคน
        return {'can_edit_settings': perms.can_edit_settings(login), 'is_admin': perms.is_admin(login),
                'hospital_name': settings.hospital_name, 'ui_font': ui_font, 'ui_font_css': fonts.css_file(ui_font),
                'compare_on': bool(login) and plan_settings.tools()['compare_page'],
                # กราฟเคลื่อนไหวตอนเปิดหน้า/กดรีเฟรช — ไม่เล่นตอนรีเฟรชอัตโนมัติ (จอที่เปิดค้างไว้จะขยับเองทุก 5 นาที)
                'chart_anim': '' if auth_mod.is_background_poll() else ' chart-anim'}

    def optional(loader):
        """ข้อมูลเสริม (คลังหลัก/ใกล้หมดอายุ) — ถาม HOSxP ไม่ได้ก็แสดงหน้าหลักต่อ ไม่ให้ทั้งหน้าพัง"""
        try:
            return loader().rows
        except HosxpError:
            return None

    def expiry_view(rows, params):
        """แถว sql/05 → แยก หมดอายุแล้ว / ใกล้หมดอายุ พร้อมยอดรวม · None = ดึงไม่ได้"""
        if rows is None:
            return None
        expired = [r for r in rows if r['เหลือ (วัน)'] is not None and r['เหลือ (วัน)'] < 0]
        soon = [r for r in rows if r not in expired]
        total = lambda rs: sum((r['มูลค่า'] or 0 for r in rs), Decimal(0))
        return {'expired': expired, 'soon': soon, 'expired_value': total(expired), 'soon_value': total(soon),
                'months': int(params.expire_months), 'count': len(rows)}

    def plan_inputs():
        """ค่ามาตรฐาน (บันทึกในแอป) + ค่าทดลองจาก query string → (มาตรฐาน, ที่ใช้, ข้อผิดพลาด, เป็นค่าทดลองไหม)"""
        standard = plan_settings.current()
        params, errors, is_trial = planning.parse_trial(request.args, standard)
        return standard, params, errors, is_trial

    def live_context():
        """ข้อมูลของส่วนที่รีเฟรชอัตโนมัติ — HOSxP ล่มโดยไม่มีข้อมูลเก่า → แสดงข้อความ ไม่ใช่ 500"""
        standard, params, errors, is_trial = plan_inputs()
        base = {'standard': standard, 'params': params, 'param_errors': errors, 'is_trial': is_trial,
                'param_warnings': planning.check_params(params)}
        try:
            facts, stock = data.facts(), data.stock()
        except HosxpError:
            return {**base, 'error': ERROR_TEXT, 'summary': None}
        main, expiry = optional(data.main_store), optional(lambda: data.expiry(int(params.expire_months)))
        rows, summary = planning.plan(data_mod.with_main_store(facts.rows, main), params)
        by_status = summary['by_status']
        return {
            **base,
            'error': None,
            'stale': facts.stale or stock.stale,
            'fetched_at': min(facts.fetched_at, stock.fetched_at),
            'plan_rows': rows,
            'stock_rows': stock.rows,
            'summary': summary,
            'status_order': planning.STATUS_ORDER,
            'status_class': planning.STATUS_CLASS,
            'status_help': planning.STATUS_HELP,
            'charts': {
                'status_count': bar_rows([(b['status'], b['count'], 'st-' + b['cls'], fmt_num(b['count'])) for b in by_status]),
                'top_value': bar_rows([(r[planning.C_NAME], r[planning.C_NEED_VALUE], 'bar-brand',
                                        fmt_num(r[planning.C_NEED_VALUE])) for r in summary['top_value']]),
                'status_value': bar_rows([(b['status'], b['stock_value'], 'st-' + b['cls'], fmt_num(b['stock_value']))
                                          for b in by_status]),
            },
            'expiry': expiry_view(expiry, params),
            'department_label': (facts.rows[0].get(planning.F_DEPT) if facts.rows and facts.rows[0].get(planning.F_DEPT)
                                 else DEFAULT_DEPARTMENT_LABEL),
            # จำนวนวันที่มีข้อมูลการจ่ายจริง (ระบบใหม่อาจยังไม่ถึง settings.days) — ใช้แสดงบนหน้าจอ
            'days': data_mod.data_days(facts.rows, settings.days),
            # DEPARTMENT_ID ว่าง = ทุกคลังย่อย → SQL แยกแถวต่อคลัง จึงต้องมีคอลัมน์บอกว่าแถวไหนของคลังไหน
            'multi_dept': len({r.get(planning.F_DEPT) for r in facts.rows}) > 1,
        }

    def expiry_chart():
        """แท่งมูลค่าที่จะหมดอายุ 6 เดือนข้างหน้า (ภาพรวม + หน้าใกล้หมดอายุ) — ใช้ query เดียวกันผ่านแคช"""
        return overview.expiry_by_month(optional(lambda: data.expiry(6)), date.today())

    def overview_context():
        """หน้าภาพรวม = ข้อมูลเดียวกับหน้าต้องเบิก + กราฟ (วงสถานะ, มูลค่าเบิกสูงสุด, มูลค่าที่จะหมดอายุรายเดือน)"""
        ctx = live_context()
        if ctx.get('error'):
            return ctx
        summary = ctx['summary']
        top = summary['top_value'][:10]
        ctx['charts'] = {
            'donut': overview.donut([(b['status'], b['count'], b['cls']) for b in summary['by_status']]),
            'top_need': [dict(b, row=r) for b, r in zip(
                bar_rows([(r[planning.C_NAME], r[planning.C_NEED_VALUE], planning.STATUS_CLASS[r[planning.C_STATUS]],
                           fmt_num(r[planning.C_NEED_VALUE])) for r in top]), top)],
            'expiry_months': expiry_chart(),
        }
        return ctx

    def expiry_context():
        ctx = live_context()
        if not ctx.get('error'):
            ctx['charts'] = {'expiry_months': expiry_chart()}
        return ctx

    # หน้า → (เทมเพลตเต็ม, เนื้อหาที่รีเฟรชได้, ข้อมูล) · ทุกหน้ารีเฟรชตัวเองทุก 5 นาทีผ่าน /partials/<หน้า>
    PAGES = {
        'overview': ('overview.html', '_overview.html', overview_context),
        'need': ('need.html', '_need.html', live_context),
        'items': ('items.html', '_items.html', live_context),
        'expiry': ('expiry.html', '_expiry.html', expiry_context),
    }

    @app.context_processor
    def _nav_counts():
        """ตัวเลขบนเมนู (ต้องเบิก / หมดอายุแล้ว) — จากข้อมูลของหน้าที่เปิดอยู่ ไม่ถาม HOSxP เพิ่มเพื่อวาดเมนู"""
        return {'nav_counts': g.get('nav_counts')}

    def render_page(name):
        full, _, load = PAGES[name]
        ctx = load()
        if not ctx.get('error'):
            g.nav_counts = {'need': ctx['summary']['need_items'],
                            'expired': len(ctx['expiry']['expired']) if ctx.get('expiry') else 0}
        return render_template(full, page=name, **ctx)

    @app.get('/')
    def dashboard():
        return render_page('overview')

    @app.get('/need')
    def need_page():
        return render_page('need')

    @app.get('/items')
    def items_page():
        return render_page('items')

    @app.get('/expiry')
    def expiry_page():
        return render_page('expiry')

    @app.get('/more')
    def more_page():
        """มือถือ: เมนูที่ไม่อยู่ในแถบล่าง (ตามสิทธิ์) + ออกจากระบบ"""
        return render_template('more.html', page='more')

    @app.get('/partials/<any(overview, need, items, expiry):name>')
    def partial_page(name):
        _, part, load = PAGES[name]
        return render_template(part, page=name, **load())

    @app.get('/export/plan.xlsx')
    def export_plan():
        standard, params, errors, is_trial = plan_inputs()
        if errors:
            abort(400)
        try:
            facts = data.facts()
        except HosxpError:
            abort(503)
        rows, summary = planning.plan(data_mod.with_main_store(facts.rows, optional(data.main_store)), params)
        label = (facts.rows[0].get(planning.F_DEPT) if facts.rows and facts.rows[0].get(planning.F_DEPT)
                 else DEFAULT_DEPARTMENT_LABEL)
        body = export.plan_workbook(rows, summary, params, standard, label, facts.fetched_at,
                                    data_mod.data_days(facts.rows, settings.days))
        stamp = datetime.fromtimestamp(facts.fetched_at).strftime('%Y%m%d-%H%M')
        return Response(body, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                        headers={'Content-Disposition': f'attachment; filename="stock-plan-{stamp}.xlsx"'})

    # ── รายละเอียดรายการ (modal จากการ์ด/แถว) — ดูอย่างเดียว ─────────────────
    def find_planned_row(dept, item, params):
        """แถวแผนของรายการที่กด (คำนวณด้วยค่าเดียวกับบนจอ) → (แถว หรือ None ถ้าไม่พบ, facts) · HOSxP ล่มไม่มีแคช → HosxpError"""
        facts = data.facts()
        rows, _ = planning.plan(data_mod.with_main_store(facts.rows, optional(data.main_store)), params)
        for r in rows:
            if r[planning.C_DEPT_ID] == dept and r[planning.C_ITEM_ID] == item:
                return r, facts
        return None, facts

    def planned_row(dept, item, params):
        """เหมือน find_planned_row แต่ตอบ 503/404 — ใช้กับส่วนหัว modal (static/ui.js แสดงข้อความแทน)"""
        try:
            row, facts = find_planned_row(dept, item, params)
        except HosxpError:
            abort(503)
        if row is None:            # รีเฟรชแล้วหาย หรือเป็นวัสดุที่ไม่ได้ถือสต็อก
            abort(404)
        return row, facts

    @app.get('/partials/item/<int:dept>/<int:item>')
    def partial_item(dept, item):
        standard, params, errors, is_trial = plan_inputs()
        row, facts = planned_row(dept, item, params)
        return render_template('_item.html', r=row, e=planning.explain(row, params), params=params, is_trial=is_trial,
                               form=planning.dosage_form(row[planning.C_UNIT]),
                               status_class=planning.STATUS_CLASS, status_help=planning.STATUS_HELP,
                               history_url=url_for('partial_item_history', dept=dept, item=item, **request.args))

    @app.get('/partials/item/<int:dept>/<int:item>/history')
    def partial_item_history(dept, item):
        """ส่วนที่ต้องถาม HOSxP เพิ่ม (sql/04) — โหลดตามหลังเมื่อ modal เปิดแล้ว · ใช้ไม่ได้ → ข้อความในกล่อง ไม่ใช่ error"""
        _, params, _, _ = plan_inputs()           # ใช้/สัปดาห์ไม่ขึ้นกับค่าทดลอง แต่รับไว้ให้หาแถวเดียวกับส่วนหัว
        try:
            row, _ = find_planned_row(dept, item, params)
            detail = data.item_detail(dept, item) if row is not None else None
        except HosxpError:
            row = None
        if row is None:            # กล่องนี้ถูกแทนที่ด้วยผลเสมอ (ไม่ใช่ error) — ไม่ให้ค้างที่ "กำลังดึงประวัติ"
            return render_template('_item_history.html', error=True)
        parts = {'week': [], 'pending': [], 'receipt': [], 'lot': []}
        for d in detail.rows:
            parts.setdefault(d['ส่วน'], []).append(d)
        today = date.today()
        first = today - timedelta(days=int(row['_days']) - 1)          # วันแรกของข้อมูลการจ่ายที่ใช้คำนวณ
        trend = planning.usage_trend(parts['week'], row[planning.C_WEEK], today, first_date=first)
        receipts = sorted(parts['receipt'], key=lambda d: d['วันที่'] or date.min, reverse=True)
        lots = sorted(parts['lot'], key=lambda d: d['วันที่'] or date.max)
        soon = today + timedelta(days=int(params.expire_months * 30))
        return render_template('_item_history.html', error=False, r=row, trend=trend, pending=parts['pending'],
                               receipts=receipts, lots=lots, today=today, soon=soon, stale=detail.stale)

    # ── ตั้งค่า (ค่ามาตรฐานการวางแผนเบิก) ─────────────────────────────
    def settings_context(params=None, errors=None, saved=False):
        params = params or plan_settings.current()
        return {'params': params, 'errors': errors or [], 'saved': saved, 'warnings': planning.check_params(params),
                'last_update': plan_settings.last_update(), 'history': plan_settings.history(),
                'defaults_env': plan_settings.defaults(), 'fields': appsettings.LABELS,
                'tools': plan_settings.tools(), 'on_off_keys': appsettings.ON_OFF_KEYS, 'page': 'settings',
                'font_choices': fonts.CHOICES, 'font_css': [fonts.css_file(k) for k in fonts.FONTS]}

    @app.get('/settings')
    def settings_page():
        return render_template('settings.html', **settings_context(saved=request.args.get('saved') == '1'))

    @app.post('/settings')
    def settings_save():
        login = session.get('login')
        if not perms.can_edit_settings(login):
            abort(403)
        params, errors = planning.parse_settings(request.form, plan_settings.current())
        if errors:                                       # คำเตือน (check_params) บันทึกได้ — error ช่วงค่าเท่านั้นที่ห้าม
            return render_template('settings.html', **settings_context(params, errors)), 400
        tools = {k: request.form.get(k) == '1' for k in appsettings.TOOL_KEYS}     # ไม่ติ๊ก = ปิด
        plan_settings.save(params, login, tools=tools, ui_font=request.form.get('ui_font', fonts.SYSTEM))
        return redirect(url_for('settings_page', saved=1))

    # ── เทียบยอดกับไฟล์ export ของ HOSxP (เปิด/ปิดในหน้าตั้งค่า · ทุกคนที่ login ใช้ได้เมื่อเปิด) ──────
    def require_compare_on():
        if not plan_settings.tools()['compare_page']:
            abort(404)

    def render_compare(error=None, status=200, **report):
        return render_template('compare.html', page='compare', error=error, hint_help=compare_export.HINT_HELP,
                               pass_pct=compare_export.PASS_PCT, **report), status

    @app.get('/compare')
    def compare_page():
        require_compare_on()
        return render_compare()

    @app.post('/compare')
    def compare_upload():
        require_compare_on()
        upload = request.files.get('file')
        if not upload or not upload.filename:
            return render_compare('กรุณาเลือกไฟล์ export', 400)
        try:                                             # อ่านในหน่วยความจำเท่านั้น ไม่บันทึกไฟล์ลงเครื่อง
            rows = compare_export.read_export(upload.read(), upload.filename)
        except compare_export.ExportError as exc:
            return render_compare(str(exc), 400)
        stock = data.stock()
        if stock.error and not stock.rows:
            abort(503)
        return render_compare(report=compare_export.compare(rows, stock.rows), filename=upload.filename,
                              fetched_at=stock.fetched_at, stale=stock.stale)

    # ── สิทธิ์ผู้ใช้ (เฉพาะผู้ดูแลระบบ) ─────────────────────────────
    def require_admin():
        if not perms.is_admin(session.get('login')):
            abort(403)

    def permissions_context(query='', message=None, error=None):
        return {'roles': perms.list_roles(), 'history': perms.history(), 'role_labels': perm_mod.ROLE_LABELS,
                'query': query, 'found': _search(query), 'message': message, 'error': error, 'page': 'permissions'}

    def _search(query):
        try:
            return perms.search_officers(query)
        except HosxpError:
            return []

    @app.get('/permissions')
    def permissions_page():
        require_admin()
        return render_template('permissions.html', **permissions_context(request.args.get('q', '')))

    @app.post('/permissions')
    def permissions_save():
        require_admin()
        login = session.get('login')
        action = request.form.get('action')
        target = request.form.get('login', '')
        try:
            if action == 'grant':
                changed = perms.grant(target, request.form.get('role'), login)
                message = 'เพิ่มสิทธิ์แล้ว' if changed else 'ผู้ใช้นี้มีสิทธิ์นี้อยู่แล้ว'
            elif action == 'revoke':
                changed = perms.revoke(target, login)
                message = 'ถอนสิทธิ์แล้ว' if changed else 'ผู้ใช้นี้ไม่มีสิทธิ์ที่เพิ่มไว้'
            else:
                abort(400)
        except perm_mod.RoleError as exc:
            return render_template('permissions.html', **permissions_context(error=str(exc))), 400
        return render_template('permissions.html', **permissions_context(message=message))

    @app.get('/healthz')
    def healthz():
        return Response('ok', mimetype='text/plain')         # ไม่แตะ HOSxP — ใช้ตรวจว่าโปรเซสยังอยู่

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault('Cache-Control', 'no-store')
        resp.headers.setdefault('X-Content-Type-Options', 'nosniff')
        resp.headers.setdefault('X-Frame-Options', 'DENY')
        resp.headers.setdefault('Referrer-Policy', 'same-origin')
        resp.headers.setdefault('Content-Security-Policy',
                                "default-src 'self'; img-src 'self' data:; style-src 'self'; "
                                "script-src 'self'; frame-ancestors 'none'")
        return resp

    @app.errorhandler(400)
    def bad_request(_):
        return render_template('error.html', code=400, message='คำขอไม่ถูกต้อง (ค่าที่ส่งมาอยู่นอกช่วงที่กำหนด)'), 400

    @app.errorhandler(403)
    def forbidden(_):
        return render_template('error.html', code=403, message='ไม่มีสิทธิ์เข้าถึงหน้านี้'), 403

    @app.errorhandler(404)
    def not_found(_):
        return render_template('error.html', code=404, message='ไม่พบหน้าที่ต้องการ'), 404

    @app.errorhandler(413)
    def too_large(_):
        message = f'ไฟล์ใหญ่เกินไป (ไม่เกิน {app.config["MAX_CONTENT_LENGTH"] // (1024 * 1024) or 1} MB)'
        if request.endpoint == 'compare_upload':        # อยู่หน้าอัปโหลดต่อ พร้อมข้อความ
            return render_compare(message, 413)
        return render_template('error.html', code=413, message=message), 413

    @app.errorhandler(503)
    def unavailable(_):
        return render_template('error.html', code=503, message=ERROR_TEXT), 503

    app.extensions['pharmacy'] = {'data': data, 'auth': auth, 'settings': settings, 'plan_settings': plan_settings,
                                  'permissions': perms}
    return app
