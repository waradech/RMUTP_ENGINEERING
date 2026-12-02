"""HRM: ประวัติเปลี่ยนตำแหน่ง / ย้ายแผนก"""
import pytest

from conftest import login_cookie


@pytest.fixture
def history(modules):
    modules.execute("INSERT INTO employee_position_history (emp_id, position_id, effective_date, note) VALUES ('E002', 2, '2021-01-01', 'ตำแหน่งเริ่มต้น')")
    modules.execute("INSERT INTO employee_department_history (emp_id, dept_id, effective_date, note) VALUES ('E002', 1, '2021-01-01', 'แผนกเริ่มต้น')")
    return modules


def test_history_lists_position_department_and_salary(client, users, history):
    h = client.get('/employees/E002/history', headers=users['hr']).json()
    assert (h['position'], h['department']) == ('Developer', 'ฝ่ายไอที')
    assert [(x['name'], x['effective_date']) for x in h['position_history']] == [('Developer', '2021-01-01')]
    assert [x['name'] for x in h['department_history']] == ['ฝ่ายไอที']
    assert [x['base_salary'] for x in h['salary_history']] == [30000]


def test_salary_history_hidden_without_salary_permission(client, users, history):
    h = client.get('/employees/E002/history', headers=users['emp']).json()           # EMPLOYEE มี employee:view แต่ไม่มี salary:view
    assert h['salary_history'] is None and h['position_history']


def test_transfer_adds_history_and_updates_employee(client, users, history):
    r = client.post('/employees/E002/transfers', headers=users['hr'],
                    json={'position_id': 1, 'dept_id': 2, 'effective_date': '2026-11-01', 'note': 'เลื่อนตำแหน่งและย้ายไปฝ่ายบุคคล'})
    assert r.status_code == 201, r.text
    h = r.json()
    assert (h['position'], h['department']) == ('Senior Developer', 'ฝ่ายบุคคล')
    assert [x['name'] for x in h['position_history']] == ['Senior Developer', 'Developer']         # ประวัติเดิมยังอยู่
    assert [x['name'] for x in h['department_history']] == ['ฝ่ายบุคคล', 'ฝ่ายไอที']
    emp = client.get('/employees/E002', headers=users['hr']).json()
    assert (emp['position'], emp['dept_id']) == ('Senior Developer', 2)
    log = history.execute("SELECT old_data, new_data FROM audit_logs WHERE action = 'TRANSFER' AND entity_id = 'E002'").fetchone()
    assert log['old_data'] == {'position_id': 2, 'dept_id': 1} and log['new_data']['position_id'] == 1 and log['new_data']['dept_id'] == 2


def test_transfer_department_only(client, users, history):
    h = client.post('/employees/E002/transfers', headers=users['hr'], json={'dept_id': 2, 'effective_date': '2026-11-30'}).json()
    assert h['position'] == 'Developer' and h['department'] == 'ฝ่ายบุคคล' and len(h['position_history']) == 1


@pytest.mark.parametrize('body, status', [
    ({'position_id': 1, 'effective_date': '2026-12-01'}, 422),                  # อนาคต (นาฬิกาทดสอบ = 2026-11-30)
    ({'position_id': 2, 'dept_id': 1, 'effective_date': '2026-11-01'}, 422),    # เหมือนเดิม
    ({'effective_date': '2026-11-01'}, 422),                                     # ไม่ระบุอะไรเลย
    ({'position_id': 1, 'effective_date': '2021-01-01'}, 409),                  # ไม่หลังประวัติล่าสุด
    ({'position_id': 1, 'effective_date': '2020-12-31'}, 422),                  # ก่อนวันเริ่มงาน
    ({'position_id': 99, 'effective_date': '2026-11-01'}, 422),                 # ไม่มีตำแหน่งนี้
    ({'dept_id': 99, 'effective_date': '2026-11-01'}, 422),
    ({'position_id': 1, 'effective_date': '2026-11-01', 'salary': 1}, 422),      # ฟิลด์เกิน
])
def test_transfer_validation(client, users, history, body, status):
    assert client.post('/employees/E002/transfers', headers=users['hr'], json=body).status_code == status
    assert history.execute("SELECT position_id, dept_id FROM employees WHERE emp_id = 'E002'").fetchone() == {'position_id': 2, 'dept_id': 1}


def test_transfer_rules_for_people_and_permissions(client, users, history):
    assert client.post('/employees/E004/transfers', headers=users['hr'], json={'dept_id': 2, 'effective_date': '2026-11-01'}).status_code == 409   # พ้นสภาพ
    assert client.post('/employees/E999/transfers', headers=users['hr'], json={'dept_id': 2, 'effective_date': '2026-11-01'}).status_code == 404
    assert client.post("/employees/E002' OR '1'='1/transfers", headers=users['hr'], json={'dept_id': 2, 'effective_date': '2026-11-01'}).status_code == 404
    assert client.post('/employees/E002/transfers', headers=users['emp'], json={'dept_id': 2, 'effective_date': '2026-11-01'}).status_code == 403
    assert client.post('/employees/E002/transfers', json={'dept_id': 2, 'effective_date': '2026-11-01'}).status_code == 401


def test_history_requires_login_even_when_core_auth_is_off(client, history, auth_off):
    assert client.get('/employees/E002/history').status_code == 401              # โมดูลเสริมบังคับล็อกอินเสมอ
    assert client.get('/employees/E002/summary').status_code == 200              # แกนตามสไลด์ยังเปิดได้ตามค่าตั้ง


def test_cookie_transfer_requires_csrf(client, history):
    csrf = login_cookie(client, 'hr_tester')
    body = {'dept_id': 2, 'effective_date': '2026-11-01'}
    assert client.post('/employees/E002/transfers', json=body).status_code == 403
    assert client.post('/employees/E002/transfers', json=body, headers={'X-CSRF-Token': csrf}).status_code == 201
