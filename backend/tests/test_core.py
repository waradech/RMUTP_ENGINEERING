"""ฟังก์ชันกลาง (เงิน, รหัสผ่าน, ค่าตั้ง), การเชื่อมต่อฐาน test และระบบล็อกอิน"""
import re
from decimal import Decimal

import pytest

from app.config import PROJECT_ROOT, build_settings
from app.money import percent_of, to_baht
from app.security import hash_password, verify_password
from conftest import TEST_PASSWORD, login


# ---------------- money ----------------
@pytest.mark.parametrize('value, expected', [
    (45000, 45000), ('45000.5', 45001), ('45000.49', 45000), (Decimal('0.5'), 1), (Decimal('1.5'), 2), (Decimal('2.5'), 3),
    (Decimal('-2.5'), -3), ('1234567.499999', 1234567),
])
def test_to_baht_round_half_up(value, expected):
    assert to_baht(value) == expected


def test_to_baht_rejects_float_and_invalid():
    with pytest.raises(TypeError):
        to_baht(0.1 + 0.2)
    for bad in ('abc', 'NaN', 'Infinity'):
        with pytest.raises(ValueError):
            to_baht(bad)


def test_percent_of_vat():
    assert percent_of(1000, 7) == 70
    assert percent_of(1050, 7) == 74        # 73.5 -> 74 (ROUND_HALF_UP)


# ---------------- passwords ----------------
def test_hash_and_verify_roundtrip():
    h = hash_password('รหัสผ่านภาษาไทย-123', iterations=1000)
    assert h.startswith('pbkdf2_sha256$1000$')
    assert verify_password('รหัสผ่านภาษาไทย-123', h)
    assert not verify_password('รหัสผ่านผิด', h)
    assert hash_password('x', iterations=1000) != hash_password('x', iterations=1000)     # salt ต่างกัน


def test_verify_rejects_malformed_hash():
    for bad in ('', 'plaintext', 'md5$1$a$b', 'pbkdf2_sha256$abc$***$***'):
        assert verify_password('x', bad) is False


def test_demo_data_hash_format_is_compatible():
    """hash ใน sql/demo_data.sql (600,000 รอบ) ต้องตรวจผ่านด้วยรหัสผ่าน Demo"""
    text = (PROJECT_ROOT / 'sql' / 'demo_data.sql').read_text(encoding='utf-8')
    stored = re.search(r"\('superadmin', '(pbkdf2_sha256\$600000\$[^']+)'", text).group(1)
    assert verify_password('Demo@2026', stored)
    assert not verify_password('demo@2026', stored)


# ---------------- settings & database ----------------
BASE = {'DB_HOST': 'h', 'DB_PORT': '5432', 'DB_USER': 'u', 'DB_PASSWORD': 'secret', 'DB_NAME_DEMO': 'demo_db', 'DB_NAME_TEST': 'test_db'}


def test_settings_switch_database_by_app_env():
    assert build_settings({**BASE, 'APP_ENV': 'test'}).db_name == 'test_db'
    assert build_settings({**BASE, 'APP_ENV': 'demo'}).db_name == 'demo_db'
    assert build_settings(BASE).require_auth is True
    assert build_settings({**BASE, 'CORE_API_REQUIRE_AUTH': 'false'}).require_auth is False


def test_settings_refuse_test_on_demo_database_and_hide_password():
    with pytest.raises(RuntimeError):
        build_settings({**BASE, 'APP_ENV': 'test', 'DB_NAME_TEST': 'demo_db'})
    assert 'secret' not in repr(build_settings(BASE))


def test_real_connection_uses_test_db_bangkok_timezone_utf8(client):
    r = client.get('/health')
    assert r.status_code == 200
    body = r.json()
    assert body['database'] == 'rmutp_engineering_test'
    assert body['timezone'] == 'Asia/Bangkok' and body['client_encoding'] == 'UTF8'


# ---------------- login / logout ----------------
def test_login_me_logout_flow(client, conn):
    headers = login(client, 'hr_tester')
    me = client.get('/auth/me', headers=headers).json()
    assert me['username'] == 'hr_tester' and 'HR_MANAGER' in me['roles'] and 'salary:view' in me['permissions']
    stored = conn.execute("SELECT token_hash FROM user_sessions").fetchall()
    assert len(stored) == 1 and headers['Authorization'].split()[1] not in stored[0]['token_hash']   # เก็บเฉพาะ hash
    assert client.post('/auth/logout', headers=headers).status_code == 204
    assert client.get('/auth/me', headers=headers).status_code == 401          # token ถูกเพิกถอนแล้ว


def test_login_wrong_password_and_unknown_user_401_recorded(client, conn):
    assert client.post('/auth/login', json={'username': 'hr_tester', 'password': 'wrong'}).status_code == 401
    assert client.post('/auth/login', json={'username': 'nobody', 'password': 'x'}).status_code == 401
    rows = conn.execute("SELECT username_tried, success, user_id IS NULL AS anon FROM login_history ORDER BY login_id").fetchall()
    assert [(r['username_tried'], r['success'], r['anon']) for r in rows] == [('hr_tester', False, False), ('nobody', False, True)]
    assert conn.execute("SELECT failed_login_count FROM users WHERE username = 'hr_tester'").fetchone()['failed_login_count'] == 1


def test_account_locks_after_max_attempts(client, settings):
    for _ in range(settings.login_max_attempts):
        client.post('/auth/login', json={'username': 'emp_tester', 'password': 'wrong'})
    r = client.post('/auth/login', json={'username': 'emp_tester', 'password': TEST_PASSWORD})
    assert r.status_code == 401 and 'ล็อก' in r.json()['detail']


def test_disabled_account_cannot_login(client):
    r = client.post('/auth/login', json={'username': 'disabled_tester', 'password': TEST_PASSWORD})
    assert r.status_code == 401 and 'ปิดการใช้งาน' in r.json()['detail']


def test_username_is_case_insensitive(client):
    assert client.post('/auth/login', json={'username': 'HR_TESTER', 'password': TEST_PASSWORD}).status_code == 200
