"""fixture ที่ใช้ร่วมกันของชุดทดสอบ PostgreSQL จริง — เริ่ม container ครั้งเดียวต่อการรัน (scope=session)"""
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import pytest

import config
from hosxp import Hosxp
from pgdata import build_data_sql

HERE = Path(__file__).parent
IMAGE = 'postgres:15'                       # เวอร์ชันเดียวกับ HOSxP ของ รพ. (PostgreSQL 15.x)


def _docker(*args, check=True, timeout=120):
    return subprocess.run(['docker', *args], capture_output=True, text=True, check=check, timeout=timeout)


@pytest.fixture(scope='session')
def pg():
    if not shutil.which('docker'):
        pytest.skip('ไม่มี docker')
    if _docker('info', check=False).returncode != 0:
        pytest.skip('docker daemon ไม่ทำงาน')
    name = f'stockdash-pg-{uuid.uuid4().hex[:8]}'
    _docker('run', '-d', '--rm', '--name', name, '-e', 'POSTGRES_PASSWORD=test',
            '-p', '127.0.0.1::5432', IMAGE, timeout=900)
    try:
        port = _docker('port', name, '5432/tcp').stdout.strip().splitlines()[0].rsplit(':', 1)[1]
        for _ in range(60):                 # รอจน postgres พร้อมหลังขั้น init ครั้งแรก
            if _docker('exec', name, 'pg_isready', '-U', 'postgres', '-h', '127.0.0.1', check=False).returncode == 0:
                time.sleep(1.5)
                break
            time.sleep(1)
        else:
            pytest.fail('postgres ไม่พร้อมใน 60 วินาที')
        yield {'name': name, 'port': int(port)}
    finally:
        _docker('rm', '-f', name, check=False)


def _psql(pg, sql):
    r = _docker('exec', '-i', pg['name'], 'psql', '-U', 'postgres', '-v', 'ON_ERROR_STOP=1', '-q', '-c', sql, check=False)
    assert r.returncode == 0, r.stderr


@pytest.fixture(scope='session')
def psql(pg):
    """รัน SQL แบบมีสิทธิ์เขียนกับ container ทดสอบ (ใช้เตรียมข้อมูลเท่านั้น — แอป/คลาส Hosxp ยังอ่านอย่างเดียว)"""
    return lambda sql: _psql(pg, sql)


@pytest.fixture(scope='session')
def pg_settings(pg):
    return config.load(env={
        'HOSXP_HOST': '127.0.0.1', 'HOSXP_PORT': str(pg['port']), 'HOSXP_DATABASE': 'postgres',
        'HOSXP_USERNAME': 'postgres', 'HOSXP_PASSWORD': 'test', 'SECRET_KEY': 'x'})


@pytest.fixture(scope='session')
def db(pg, pg_settings):
    """โหลด schema + ข้อมูลทดสอบ แล้วคืนตัวเชื่อมต่อแบบอ่านอย่างเดียวผ่านคลาส Hosxp จริงของแอป"""
    _psql(pg, (HERE / 'schema.sql').read_text(encoding='utf-8'))
    _psql(pg, build_data_sql())
    h = Hosxp(pg_settings)
    yield h, pg_settings
    h.close()
