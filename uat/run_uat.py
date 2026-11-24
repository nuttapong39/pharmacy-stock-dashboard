"""UAT บนเครื่องผู้พัฒนา: แอปจริง (Flask + waitress) + PostgreSQL 15 ใน Docker ที่มีข้อมูลทดสอบ 6 รายการ

    URL:   http://127.0.0.1:8100        ผู้ใช้: pharm1 (ผู้ดูแลระบบ) หรือ somsri (officer ทั่วไป) / s3cret!   (รหัสทดสอบ ใช้ได้เฉพาะ UAT นี้)
    รัน:   python uat/run_uat.py (ใช้ python ของ .venv)     หยุด: Ctrl+C (container ถูกลบให้เอง)
    แก้โค้ด/เทมเพลต/CSS แล้วรันใหม่เพื่อดูผล — เป็นข้อมูลสังเคราะห์ ไม่แตะ HOSxP จริง
"""
import subprocess
import sys
import tempfile
import time
from hashlib import md5
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(PROJECT), str(PROJECT / 'tests' / 'sql')]

import app as app_module          # noqa: E402
import config                     # noqa: E402
from pgdata import build_data_sql  # noqa: E402
from waitress import serve        # noqa: E402

NAME = 'stockdash-uat'
PORT = 8100


def docker(*a, check=True):
    return subprocess.run(['docker', *a], capture_output=True, text=True, check=check)


docker('rm', '-f', NAME, check=False)
docker('run', '-d', '--rm', '--name', NAME, '-e', 'POSTGRES_PASSWORD=test', '-p', '127.0.0.1::5432', 'postgres:15')
port = docker('port', NAME, '5432/tcp').stdout.strip().splitlines()[0].rsplit(':', 1)[1]
for _ in range(60):
    if docker('exec', NAME, 'pg_isready', '-U', 'postgres', '-h', '127.0.0.1', check=False).returncode == 0:
        time.sleep(1.5)
        break
    time.sleep(1)


def psql(sql):
    r = docker('exec', '-i', NAME, 'psql', '-U', 'postgres', '-v', 'ON_ERROR_STOP=1', '-q', '-c', sql, check=False)
    assert r.returncode == 0, r.stderr


psql((PROJECT / 'tests' / 'sql' / 'schema.sql').read_text(encoding='utf-8'))
psql(build_data_sql())
pw = md5(b's3cret!').hexdigest().upper()
psql(f"INSERT INTO officer VALUES (1,'pharm1','ภก.ทดสอบ',NULL,'{pw}','Y'),(2,'somsri','ภก.สมศรี ใจดี',NULL,'{pw}','Y');")

tmp = Path(tempfile.mkdtemp(prefix='stockdash-uat-'))
settings = config.load(env={
    'HOSXP_HOST': '127.0.0.1', 'HOSXP_PORT': port, 'HOSXP_DATABASE': 'postgres',
    'HOSXP_USERNAME': 'postgres', 'HOSXP_PASSWORD': 'test', 'SECRET_KEY': 'uat-secret',
    'APP_DB_PATH': str(tmp / 'app.sqlite'), 'PORT': str(PORT), 'ADMIN_LOGINS': 'pharm1'})   # pharm1 = ผู้ดูแลระบบ
print(f'UAT READY  http://127.0.0.1:{PORT}   (ผู้ใช้ pharm1 / s3cret!  — ข้อมูลทดสอบ ไม่ใช่ข้อมูลจริง)', flush=True)
try:
    serve(app_module.create_app(settings), host='127.0.0.1', port=PORT, threads=4)
finally:
    docker('rm', '-f', NAME, check=False)
