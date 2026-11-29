"""ค่าตั้งของแอป — โหลดจาก .env (python-dotenv) ไม่เก็บความลับในโค้ด"""
import os
from datetime import date
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
SQL_DIR = BASE_DIR / 'sql'


def _text(env, key, default=''):
    return (env.get(key) if env.get(key) is not None else default).strip()


def _int(env, key, default):
    raw = _text(env, key)
    return int(raw) if raw else default


def _opt_int(env, key, default):
    """เว้นว่างในไฟล์ .env = NULL (ทุกคลังย่อย) ; ไม่มี key = ค่าเริ่มต้น"""
    if key not in env:
        return default
    raw = _text(env, key)
    return int(raw) if raw else None


def _dec(env, key, default):
    raw = _text(env, key)
    return Decimal(raw) if raw else Decimal(default)


def _opt_date(env, key):
    """YYYY-MM-DD (ค.ศ.) · เว้นว่าง/ไม่มี = None"""
    raw = _text(env, key)
    if not raw:
        return None
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise ValueError(f'{key} ต้องเป็นวันที่แบบ YYYY-MM-DD (ค.ศ.) เช่น 2026-10-16 แต่พบ {raw!r}') from None


def _bool(env, key, default=False):
    raw = _text(env, key).lower()
    return default if not raw else raw in ('1', 'true', 'yes', 'on')


@dataclass(frozen=True)
class Settings:
    hosxp_host: str
    hosxp_port: int
    hosxp_database: str
    hosxp_username: str
    hosxp_password: str
    hosxp_query_timeout_ms: int
    department_id: 'int | None'
    drug_type: int                     # รหัสชนิดรายการที่เป็น "ยา" — วัสดุที่ไม่เคยรับเข้าคลังย่อยจะถูกซ่อน
    days: int
    data_start: 'date | None'           # วันเริ่มข้อมูลการจ่ายที่เชื่อถือได้ — ก่อนหน้านี้ไม่นับเป็นยอดใช้/วันที่มีข้อมูล
    min_months: Decimal
    max_months: Decimal
    outreach_department_id: 'int | None'   # หน่วยงานออกหน่วย: ใบตัดจ่ายด้วยมือของหน่วยนี้เป็นยอดใช้ของคลังแม่
    outreach_parent_id: int
    default_warehouse_id: int              # คลังหลักของรายการที่คลังย่อยยังไม่เคยเบิก (sql/06)
    plan_cycle_weeks: Decimal          # ค่าเริ่มต้นของ "ค่ามาตรฐาน" การวางแผนเบิก (หน้าตั้งค่าแก้ทับได้)
    plan_reserve_weeks: Decimal
    plan_overstock_weeks: Decimal
    plan_show_minmax: bool
    admin_logins: tuple                # ผู้ดูแลระบบคนแรก (login ของ officer) — ถอนผ่านหน้าเว็บไม่ได้
    secret_key: str
    hospital_name: str                 # แสดงคู่กับโลโก้ (modal, หน้า login) — เว้นว่าง = ไม่แสดง
    cache_seconds: int
    app_db_path: Path
    host: str
    port: int
    trust_proxy: bool

    def sql_params(self):
        """ค่าที่ส่งเข้าบล็อก -- params:begin/end ของไฟล์ sql/ (ไฟล์ไหนไม่มี key นั้นก็ไม่ใช้)"""
        return {
            'department_id': self.department_id,
            'drug_type': self.drug_type,
            'days': self.days,
            'data_start': self.data_start,
            'min_months': self.min_months,
            'max_months': self.max_months,
            'outreach_department_id': self.outreach_department_id,
            'outreach_parent_id': self.outreach_parent_id,
            'default_warehouse_id': self.default_warehouse_id,
        }

    def hosxp_conninfo(self):
        return {
            'host': self.hosxp_host, 'port': self.hosxp_port, 'dbname': self.hosxp_database,
            'user': self.hosxp_username, 'password': self.hosxp_password,
            'connect_timeout': 5,
            # ฐานข้อมูล HOSxP เข้ารหัส WIN874 (ไทย) → ถ้าไม่ระบุ psycopg จะใช้ cp874 ซึ่งไม่มีอักขระอย่าง "·"
            # บังคับ UTF8 ที่ฝั่งการเชื่อมต่อ ให้เซิร์ฟเวอร์แปลงรหัสให้เอง
            'client_encoding': 'UTF8',
        }


def load(env=None, dotenv_path=None):
    """env=None → อ่านจาก os.environ (หลังโหลด .env) ; ส่ง dict เข้ามาเพื่อทดสอบ"""
    if env is None:
        load_dotenv(dotenv_path or BASE_DIR / '.env')
        env = os.environ
    db_path = Path(_text(env, 'APP_DB_PATH', 'data/app.sqlite'))
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path
    return Settings(
        hosxp_host=_text(env, 'HOSXP_HOST'),
        hosxp_port=_int(env, 'HOSXP_PORT', 5432),
        hosxp_database=_text(env, 'HOSXP_DATABASE'),
        hosxp_username=_text(env, 'HOSXP_USERNAME'),
        hosxp_password=_text(env, 'HOSXP_PASSWORD'),
        hosxp_query_timeout_ms=_int(env, 'HOSXP_QUERY_TIMEOUT_MS', 10000),
        department_id=_opt_int(env, 'DEPARTMENT_ID', 1),
        drug_type=_int(env, 'DRUG_ITEM_TYPE', 1),
        days=_int(env, 'DAYS', 90),
        data_start=_opt_date(env, 'DATA_START_DATE'),
        min_months=_dec(env, 'MIN_MONTHS', '1'),
        max_months=_dec(env, 'MAX_MONTHS', '3'),
        outreach_department_id=_opt_int(env, 'OUTREACH_DEPARTMENT_ID', 47),
        outreach_parent_id=_int(env, 'OUTREACH_PARENT_ID', 1),
        default_warehouse_id=_int(env, 'DEFAULT_WAREHOUSE_ID', 1),
        plan_cycle_weeks=_dec(env, 'PLAN_CYCLE_WEEKS', '2'),
        plan_reserve_weeks=_dec(env, 'PLAN_RESERVE_WEEKS', '1'),
        plan_overstock_weeks=_dec(env, 'PLAN_OVERSTOCK_WEEKS', '13'),
        plan_show_minmax=_bool(env, 'PLAN_SHOW_MINMAX'),
        admin_logins=tuple(x.strip() for x in _text(env, 'ADMIN_LOGINS').split(',') if x.strip()),
        secret_key=_text(env, 'SECRET_KEY'),
        hospital_name=_text(env, 'HOSPITAL_NAME'),
        cache_seconds=_int(env, 'CACHE_SECONDS', 300),
        app_db_path=db_path,
        host=_text(env, 'HOST', '127.0.0.1'),
        port=_int(env, 'PORT', 8090),
        trust_proxy=_bool(env, 'TRUST_PROXY'),
    )
