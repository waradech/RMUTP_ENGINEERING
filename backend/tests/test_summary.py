"""GET /employees/{emp_id}/summary: 6 กรณีตามสไลด์อาจารย์ + กรณีเพิ่มเติม"""
from urllib.parse import quote

from app.routers.employees import SUMMARY_SQL

FIVE_FIELDS = {'emp_id', 'full_name', 'base_salary', 'projects', 'total_project_value'}


def summary(client, emp_id, headers):
    return client.get(f'/employees/{quote(emp_id, safe="")}/summary', headers=headers)


# ---------------- 6 กรณีตามสไลด์ ----------------
def test_case1_two_active_projects_and_total_value(client, hr):
    r = summary(client, 'E001', hr)
    assert r.status_code == 200
    body = r.json()
    assert len(body['projects']) == 2
    assert body['total_project_value'] == 1500000 + 2200000 == 3700000
    assert {p['project_id']: (p['role'], p['value']) for p in body['projects']} == {'P001': ('Developer', 1500000), 'P002': ('Lead', 2200000)}


def test_case2_salary_raised_returns_latest_effective(client, hr):
    body = summary(client, 'E001', hr).json()
    assert body['base_salary'] == 45000          # ไม่ใช่ 40000 (เก่า) และไม่ใช่ 99999 (มีผลในอนาคต)


def test_case3_closed_projects_not_shown(client, hr):
    ids = {p['project_id'] for p in summary(client, 'E001', hr).json()['projects']}
    assert 'P003' not in ids                     # โครงการ COMPLETED
    assert 'P004' not in ids                     # โครงการยังเปิดแต่ปิดการมอบหมายแล้ว (end_date มีค่า)
    assert ids == {'P001', 'P002'}


def test_case3b_project_closed_without_ending_assignment_not_shown(client, conn, hr):
    conn.execute("UPDATE projects SET status = 'COMPLETED' WHERE project_id = 'P002'")   # Service ลืมปิด end_date
    body = summary(client, 'E001', hr).json()
    assert [p['project_id'] for p in body['projects']] == ['P001']
    assert body['total_project_value'] == 1500000


def test_case4_no_projects_returns_empty_list_and_zero(client, hr):
    body = summary(client, 'E002', hr).json()
    assert body['projects'] == []
    assert body['total_project_value'] == 0
    assert body['base_salary'] == 30000


def test_case5_unknown_employee_404(client, hr):
    assert summary(client, 'E999', hr).status_code == 404


def test_case6_sql_injection_404_and_no_leak(client, hr):
    for payload in ("E001' OR '1'='1", "E001' OR '1'='1' --", "E001'; DROP TABLE employees; --", "' UNION SELECT 1,2,3,4,5 --"):
        r = summary(client, payload, hr)
        assert r.status_code == 404, payload
        text = r.text
        assert 'สมชาย' not in text and '45000' not in text and 'P001' not in text, payload
    assert summary(client, 'E001', hr).status_code == 200      # ตารางยังอยู่ ไม่ถูก DROP


def test_case6b_query_is_parameterized_even_without_format_check(conn):
    """ทดสอบชั้นที่สอง: ส่งสตริง injection เข้า SQL โดยตรง (ข้ามการตรวจรูปแบบ) ต้องไม่ได้แถวใดเลย"""
    assert conn.execute(SUMMARY_SQL, {'emp_id': "E001' OR '1'='1"}).fetchall() == []
    assert conn.execute(SUMMARY_SQL, {'emp_id': 'E001'}).fetchone()['emp_id'] == 'E001'


# ---------------- กรณีเพิ่มเติม ----------------
def test_employee_without_salary_returns_null(client, hr):
    body = summary(client, 'E003', hr).json()
    assert body['base_salary'] is None
    assert body['projects'] == [] and body['total_project_value'] == 0


def test_response_has_exactly_five_fields(client, hr):
    body = summary(client, 'E001', hr).json()
    assert set(body) == FIVE_FIELDS
    assert all(set(p) == {'project_id', 'project_name', 'role', 'value'} for p in body['projects'])
    assert isinstance(body['base_salary'], int) and isinstance(body['total_project_value'], int)


def test_requires_login_401(client):
    r = summary(client, 'E001', {})
    assert r.status_code == 401
    assert r.headers.get('www-authenticate') == 'Bearer'


def test_invalid_token_401(client):
    assert summary(client, 'E001', {'Authorization': 'Bearer not-a-real-token'}).status_code == 401
    assert summary(client, 'E001', {'Authorization': 'Basic abc'}).status_code == 401


def test_without_salary_view_403(client, employee_user):
    r = summary(client, 'E001', employee_user)
    assert r.status_code == 403
    assert 'salary:view' in r.json()['detail']


def test_auth_can_be_disabled_by_env_flag(client, auth_off):
    r = summary(client, 'E001', {})
    assert r.status_code == 200 and r.json()['base_salary'] == 45000


def test_terminated_employee_still_reports_history_but_no_projects(client, hr):
    body = summary(client, 'E004', hr).json()
    assert body['base_salary'] == 35000 and body['projects'] == []
