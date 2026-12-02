"""GET/POST /employees และ POST /employees/{emp_id}/salaries"""

NEW_EMP = {'emp_id': 'E010', 'full_name': 'พนักงาน ใหม่', 'position': 'Senior Developer', 'dept_id': 1, 'hire_date': '2026-11-01'}


def test_get_employees_returns_position_and_department_names(client, hr):
    r = client.get('/employees', headers=hr)
    assert r.status_code == 200
    rows = {e['emp_id']: e for e in r.json()}
    assert set(rows) == {'E001', 'E002', 'E003', 'E004', 'E900'}
    assert rows['E001']['position'] == 'Senior Developer' and rows['E001']['department'] == 'ฝ่ายไอที'
    assert 'position_id' not in rows['E001']


def test_get_employees_filters(client, hr):
    assert [e['emp_id'] for e in client.get('/employees', params={'dept_id': 2}, headers=hr).json()] == ['E900']
    assert [e['emp_id'] for e in client.get('/employees', params={'status': 'TERMINATED'}, headers=hr).json()] == ['E004']
    assert [e['emp_id'] for e in client.get('/employees', params={'q': 'สมหญิง'}, headers=hr).json()] == ['E002']
    assert client.get('/employees', params={'q': "%' OR '1'='1"}, headers=hr).json() == []   # wildcard/injection ถูก escape


def test_get_employee_detail_and_404(client, hr):
    r = client.get('/employees/E002', headers=hr)
    assert r.status_code == 200 and r.json()['position'] == 'Developer'
    assert client.get('/employees/E777', headers=hr).status_code == 404
    assert client.get("/employees/E001' OR '1'='1", headers=hr).status_code == 404


def test_employee_user_can_view_but_not_create(client, employee_user):
    assert client.get('/employees', headers=employee_user).status_code == 200
    assert client.post('/employees', json=NEW_EMP, headers=employee_user).status_code == 403


def test_post_employee_maps_position_name_to_id(client, conn, hr):
    r = client.post('/employees', json={**NEW_EMP, 'position': 'senior developer'}, headers=hr)   # ไม่สนตัวพิมพ์
    assert r.status_code == 201, r.text
    assert r.json()['position'] == 'Senior Developer' and r.json()['department'] == 'ฝ่ายไอที'
    row = conn.execute("SELECT position_id FROM employees WHERE emp_id = 'E010'").fetchone()
    assert row['position_id'] == 1
    hist = conn.execute("SELECT (SELECT count(*) FROM employee_position_history WHERE emp_id = 'E010') AS p, "
                        "(SELECT count(*) FROM employee_department_history WHERE emp_id = 'E010') AS d").fetchone()
    assert hist == {'p': 1, 'd': 1}


def test_post_employee_unknown_position_422_lists_available(client, hr):
    r = client.post('/employees', json={**NEW_EMP, 'position': 'Astronaut'}, headers=hr)
    assert r.status_code == 422
    assert set(r.json()['detail']['available_positions']) == {'Senior Developer', 'Developer', 'HR Manager'}


def test_post_employee_missing_required_fields_422(client, hr):
    for missing in ('position', 'dept_id', 'hire_date'):
        body = {k: v for k, v in NEW_EMP.items() if k != missing}
        assert client.post('/employees', json=body, headers=hr).status_code == 422, missing


def test_post_employee_invalid_emp_id_and_unknown_dept_422(client, hr):
    assert client.post('/employees', json={**NEW_EMP, 'emp_id': 'X10'}, headers=hr).status_code == 422
    assert client.post('/employees', json={**NEW_EMP, 'dept_id': 99}, headers=hr).status_code == 422


def test_post_employee_duplicate_409(client, hr):
    assert client.post('/employees', json=NEW_EMP, headers=hr).status_code == 201
    r = client.post('/employees', json=NEW_EMP, headers=hr)
    assert r.status_code == 409 and r.json()['detail']['constraint'] == 'employees_pkey'


def test_post_salary_then_summary_shows_latest(client, hr):
    r = client.post('/employees/E002/salaries', json={'base_salary': 32000, 'effective_date': '2026-01-01', 'reason': 'ปรับประจำปี'}, headers=hr)
    assert r.status_code == 201, r.text
    assert r.json()['base_salary'] == 32000
    assert client.get('/employees/E002/summary', headers=hr).json()['base_salary'] == 32000


def test_post_salary_records_creator(client, conn, hr):
    sid = client.post('/employees/E003/salaries', json={'base_salary': 28000, 'effective_date': '2026-11-01'}, headers=hr).json()['salary_id']
    row = conn.execute("SELECT u.username FROM salaries s JOIN users u ON u.user_id = s.created_by_user_id WHERE s.salary_id = %s", (sid,)).fetchone()
    assert row['username'] == 'hr_tester'


def test_post_salary_rounds_half_up_to_whole_baht(client, hr):
    r = client.post('/employees/E003/salaries', json={'base_salary': '45000.50', 'effective_date': '2026-11-01'}, headers=hr)
    assert r.status_code == 201 and r.json()['base_salary'] == 45001
    r = client.post('/employees/E003/salaries', json={'base_salary': '45000.49', 'effective_date': '2026-11-02'}, headers=hr)
    assert r.json()['base_salary'] == 45000


def test_post_salary_duplicate_effective_date_409(client, hr):
    r = client.post('/employees/E001/salaries', json={'base_salary': 50000, 'effective_date': '2025-01-01'}, headers=hr)
    assert r.status_code == 409


def test_post_salary_invalid_amount_422(client, hr):
    for amount in (0, -100, '0.4'):
        r = client.post('/employees/E002/salaries', json={'base_salary': amount, 'effective_date': '2026-02-01'}, headers=hr)
        assert r.status_code == 422, amount


def test_post_salary_unknown_employee_404(client, hr):
    assert client.post('/employees/E555/salaries', json={'base_salary': 1000, 'effective_date': '2026-01-01'}, headers=hr).status_code == 404


def test_salary_history_is_append_only(client, conn, hr):
    client.post('/employees/E002/salaries', json={'base_salary': 31000, 'effective_date': '2025-06-01'}, headers=hr)
    rows = conn.execute("SELECT base_salary FROM salaries WHERE emp_id = 'E002' ORDER BY effective_date").fetchall()
    assert [r['base_salary'] for r in rows] == [30000, 31000]       # รายการเดิมยังอยู่ ไม่ถูกเขียนทับ
