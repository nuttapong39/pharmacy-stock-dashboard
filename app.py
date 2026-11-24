"""Flask app: หน้าเว็บ + HTMX partials + export"""
from datetime import date, datetime

from flask import Flask, Response, abort, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

import appdb
import auth as auth_mod
import config
import data as data_mod
import export
import sqlfiles
from cache import QueryCache
from hosxp import Hosxp, HosxpError

ERROR_TEXT = 'ติดต่อ HOSxP ไม่ได้ในขณะนี้ — ระบบจะลองใหม่อัตโนมัติ'


def fmt_num(value, decimals=0):
    if value is None or value == '':
        return '–'
    try:
        return f'{float(value):,.{decimals}f}'
    except (TypeError, ValueError):
        return str(value)


def fmt_date(value):
    if isinstance(value, (date, datetime)):
        return f'{value.day:02d}/{value.month:02d}/{value.year + 543}'
    return '–' if value in (None, '') else str(value)


def create_app(settings=None, hosxp=None, queries=None):
    settings = settings or config.load()
    if not settings.secret_key:
        raise RuntimeError('ต้องตั้ง SECRET_KEY ใน .env (python -c "import secrets; print(secrets.token_hex(32))")')
    appdb.init(settings.app_db_path)
    hosxp = hosxp or Hosxp(settings)
    queries = queries or sqlfiles.load_dir(config.SQL_DIR)
    data = data_mod.Data(settings, hosxp, queries, QueryCache(ttl=settings.cache_seconds))
    auth = auth_mod.Auth(settings, hosxp)

    app = Flask(__name__)
    if settings.trust_proxy:                       # อยู่หลัง nginx → ใช้ IP ผู้ใช้จริงจาก X-Forwarded-For
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    app.jinja_env.filters['num'] = fmt_num
    app.jinja_env.filters['thdate'] = fmt_date
    app.jinja_env.filters['thdatetime'] = lambda ts: export.thai_datetime(ts)
    auth_mod.install(app, auth)

    def live_context():
        """ข้อมูลของส่วนที่รีเฟรชอัตโนมัติ — HOSxP ล่มโดยไม่มีข้อมูลเก่า → แสดงข้อความ ไม่ใช่ 500"""
        try:
            plan, stock = data.plan(), data.stock()
        except HosxpError:
            return {'error': ERROR_TEXT, 'summary': None}
        ctx = {
            'error': None,
            'stale': plan.stale or stock.stale,
            'fetched_at': min(plan.fetched_at, stock.fetched_at),
            'plan_rows': plan.rows,
            'stock_rows': stock.rows,
            'summary': data_mod.summarize(plan.rows),
            'status_order': data_mod.STATUS_ORDER,
            'status_class': data_mod.STATUS_CLASS,
            'department_label': (plan.rows[0].get('คลังย่อย') if plan.rows and plan.rows[0].get('คลังย่อย')
                                 else 'คลังย่อยห้องจ่ายยา'),
            # จำนวนวันที่มีข้อมูลการจ่ายจริง (ระบบใหม่อาจยังไม่ถึง settings.days) — ใช้แสดงบนหน้าจอ
            'days': data_mod.data_days(plan.rows, settings.days),
            # DEPARTMENT_ID ว่าง = ทุกคลังย่อย → SQL แยกแถวต่อคลัง จึงต้องมีคอลัมน์บอกว่าแถวไหนของคลังไหน
            'multi_dept': len({r.get('คลังย่อย') for r in plan.rows}) > 1,
        }
        return ctx

    @app.get('/')
    def dashboard():
        return render_template('dashboard.html', **live_context())

    @app.get('/partials/live')
    def partial_live():
        return render_template('_live.html', **live_context())

    @app.get('/export/plan.xlsx')
    def export_plan():
        try:
            plan = data.plan()
        except HosxpError:
            abort(503)
        label = plan.rows[0].get('คลังย่อย') if plan.rows and plan.rows[0].get('คลังย่อย') else 'คลังย่อยห้องจ่ายยา'
        body = export.plan_workbook(plan.rows, label, plan.fetched_at)
        stamp = datetime.fromtimestamp(plan.fetched_at).strftime('%Y%m%d-%H%M')
        return Response(body, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                        headers={'Content-Disposition': f'attachment; filename="stock-plan-{stamp}.xlsx"'})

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

    @app.errorhandler(403)
    def forbidden(_):
        return render_template('error.html', code=403, message='ไม่มีสิทธิ์เข้าถึงหน้านี้'), 403

    @app.errorhandler(404)
    def not_found(_):
        return render_template('error.html', code=404, message='ไม่พบหน้าที่ต้องการ'), 404

    @app.errorhandler(503)
    def unavailable(_):
        return render_template('error.html', code=503, message=ERROR_TEXT), 503

    app.extensions['pharmacy'] = {'data': data, 'auth': auth, 'settings': settings}
    return app
