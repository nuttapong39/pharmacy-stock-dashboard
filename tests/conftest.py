import pytest

import app as app_module
import config
import sqlfiles
from helpers import FakeHosxp, md5_upper


@pytest.fixture
def queries():
    return sqlfiles.load_dir(config.SQL_DIR)


@pytest.fixture
def settings(tmp_path):
    return config.load(env={
        'SECRET_KEY': 'test-secret', 'APP_DB_PATH': str(tmp_path / 'app.sqlite'),
        'CACHE_SECONDS': '300', 'ADMIN_LOGINS': 'admin1',
    })


@pytest.fixture
def fake(queries):
    return FakeHosxp(queries, officers={
        'pharm1': {'name': 'ภก.ทดสอบ', 'md5': md5_upper('s3cret!'), 'password': ''},
        'plain1': {'name': 'คุณธรรมดา', 'md5': '', 'password': 'plainpw'},
        'gone': {'name': 'ลาออกแล้ว', 'md5': md5_upper('x'), 'active': False},
        'admin1': {'name': 'ผู้ดูแลระบบ', 'md5': md5_upper('adminpw'), 'password': ''},
        'editor1': {'name': 'ภก.แก้ค่า', 'md5': md5_upper('editorpw'), 'password': ''},
    })


@pytest.fixture
def app(settings, fake, queries):
    return app_module.create_app(settings, hosxp=fake, queries=queries)


@pytest.fixture
def client(app):
    return app.test_client()
