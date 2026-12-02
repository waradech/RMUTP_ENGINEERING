"""POST /projects และ POST /projects/{project_id}/members"""

NEW_PROJECT = {'project_id': 'P010', 'project_name': 'โครงการทดสอบ', 'project_value': 1000000, 'customer_id': 1,
               'start_date': '2026-12-01', 'end_date': '2027-03-31'}


def test_post_project_201(client, hr):
    r = client.post('/projects', json=NEW_PROJECT, headers=hr)
    assert r.status_code == 201, r.text
    assert r.json()['project_value'] == 1000000 and r.json()['status'] == 'ACTIVE'


def test_post_project_rounds_value_half_up(client, hr):
    r = client.post('/projects', json={**NEW_PROJECT, 'project_value': '999999.5'}, headers=hr)
    assert r.json()['project_value'] == 1000000


def test_post_project_duplicate_409_and_validation_422(client, hr):
    assert client.post('/projects', json=NEW_PROJECT, headers=hr).status_code == 201
    assert client.post('/projects', json=NEW_PROJECT, headers=hr).status_code == 409
    assert client.post('/projects', json={**NEW_PROJECT, 'project_id': 'P011', 'end_date': '2026-01-01'}, headers=hr).status_code == 422
    assert client.post('/projects', json={**NEW_PROJECT, 'project_id': 'P012', 'customer_id': 999}, headers=hr).status_code == 422
    assert client.post('/projects', json={**NEW_PROJECT, 'project_id': 'X1'}, headers=hr).status_code == 422


def test_post_project_requires_permission(client, employee_user):
    assert client.post('/projects', json=NEW_PROJECT, headers=employee_user).status_code == 403
    assert client.post('/projects', json=NEW_PROJECT).status_code == 401


def test_add_member_201_and_appears_in_summary(client, hr):
    r = client.post('/projects/P004/members', json={'emp_id': 'E002', 'role': 'Developer', 'allocation_pct': 60}, headers=hr)
    assert r.status_code == 201, r.text
    assert r.json()['end_date'] is None and r.json()['employee_open_allocation_pct'] == 60
    body = client.get('/employees/E002/summary', headers=hr).json()
    assert [p['project_id'] for p in body['projects']] == ['P004'] and body['total_project_value'] == 500000


def test_add_member_to_closed_project_409(client, hr):
    for pid in ('P003', 'P005'):     # COMPLETED, CANCELLED
        r = client.post(f'/projects/{pid}/members', json={'emp_id': 'E002', 'role': 'Developer'}, headers=hr)
        assert r.status_code == 409, pid


def test_add_member_to_soft_deleted_project_409(client, conn, hr):
    conn.execute("UPDATE projects SET deleted_at = now() WHERE project_id = 'P004'")
    r = client.post('/projects/P004/members', json={'emp_id': 'E002', 'role': 'Developer'}, headers=hr)
    assert r.status_code == 409 and r.json()['detail']['project_status'] == 'DELETED'


def test_add_member_allocation_over_100_rejected(client, hr):
    r = client.post('/projects/P004/members', json={'emp_id': 'E001', 'role': 'Analyst', 'allocation_pct': 10}, headers=hr)
    assert r.status_code == 422
    assert r.json()['detail']['current_open_allocation_pct'] == 100     # E001 เปิดอยู่ 50 + 50


def test_add_member_allocation_exactly_100_allowed(client, hr):
    assert client.post('/projects/P001/members', json={'emp_id': 'E002', 'role': 'Dev', 'allocation_pct': 60}, headers=hr).status_code == 201
    r = client.post('/projects/P004/members', json={'emp_id': 'E002', 'role': 'Dev', 'allocation_pct': 40}, headers=hr)
    assert r.status_code == 201 and r.json()['employee_open_allocation_pct'] == 100
    assert client.post('/projects/P002/members', json={'emp_id': 'E002', 'role': 'Dev', 'allocation_pct': 1}, headers=hr).status_code == 422


def test_add_member_duplicate_open_assignment_409(client, hr):
    r = client.post('/projects/P001/members', json={'emp_id': 'E001', 'role': 'Developer', 'allocation_pct': 1}, headers=hr)
    assert r.status_code == 409


def test_rejoin_project_after_assignment_closed(client, hr):
    r = client.post('/projects/P004/members', json={'emp_id': 'E003', 'role': 'Analyst', 'allocation_pct': 30}, headers=hr)
    assert r.status_code == 201       # E001 เคยอยู่ P004 และปิดแล้ว ส่วน E003 เข้าใหม่ได้ (ประวัติไม่ถูกลบ)


def test_add_member_unknown_or_inactive(client, hr):
    assert client.post('/projects/P999/members', json={'emp_id': 'E002', 'role': 'Dev'}, headers=hr).status_code == 404
    assert client.post('/projects/P001/members', json={'emp_id': 'E888', 'role': 'Dev'}, headers=hr).status_code == 404
    assert client.post('/projects/P001/members', json={'emp_id': 'E004', 'role': 'Dev'}, headers=hr).status_code == 409   # TERMINATED
    assert client.post("/projects/P001' OR '1'='1/members", json={'emp_id': 'E002', 'role': 'Dev'}, headers=hr).status_code == 404


def test_add_member_validation_422(client, hr):
    for body in ({'emp_id': 'E002', 'role': 'Dev', 'allocation_pct': 0}, {'emp_id': 'E002', 'role': 'Dev', 'allocation_pct': 101},
                 {'emp_id': 'E002', 'role': ''}, {'emp_id': 'BAD', 'role': 'Dev'}):
        assert client.post('/projects/P004/members', json=body, headers=hr).status_code == 422, body


def test_database_trigger_is_last_line_of_defense(conn):
    """ถ้า Service ถูกข้าม trigger ของฐานข้อมูล (H2) ยังปฏิเสธการมอบหมายเข้าโครงการที่ปิดแล้ว"""
    import psycopg
    import pytest
    with pytest.raises(psycopg.errors.RaiseException):
        with conn.transaction():
            conn.execute("INSERT INTO project_assignments (emp_id, project_id, role) VALUES ('E002', 'P003', 'Dev')")
