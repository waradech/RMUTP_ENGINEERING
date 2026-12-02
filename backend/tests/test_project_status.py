"""PATCH /projects/{project_id}/status (H2 ข้อ ข) และ GET /projects, /projects/{id}, /customers, /departments, /positions"""
import json


def patch_status(client, pid, status, headers):
    return client.patch(f'/projects/{pid}/status', json={'status': status}, headers=headers)


def open_members(conn, pid):
    return conn.execute("SELECT count(*) AS n FROM project_assignments WHERE project_id = %s AND end_date IS NULL", (pid,)).fetchone()['n']


def test_complete_project_closes_open_assignments_with_today(client, conn, hr):
    assert open_members(conn, 'P001') == 1
    r = patch_status(client, 'P001', 'COMPLETED', hr)
    assert r.status_code == 200, r.text
    assert r.json() == {'project_id': 'P001', 'old_status': 'ACTIVE', 'status': 'COMPLETED', 'closed_assignments': 1}
    row = conn.execute("SELECT end_date = CURRENT_DATE AS today FROM project_assignments WHERE project_id = 'P001' AND emp_id = 'E001'").fetchone()
    assert row['today'] is True
    assert conn.execute("SELECT status FROM projects WHERE project_id = 'P001'").fetchone()['status'] == 'COMPLETED'
    assert open_members(conn, 'P001') == 0


def test_completed_project_disappears_from_summary_and_frees_allocation(client, hr):
    patch_status(client, 'P002', 'CANCELLED', hr)
    body = client.get('/employees/E001/summary', headers=hr).json()
    assert [p['project_id'] for p in body['projects']] == ['P001'] and body['total_project_value'] == 1500000
    # E001 เคยใช้ไป 100% (50+50) ตอนนี้เหลือ 50% จึงมอบหมายเพิ่มได้ 50%
    r = client.post('/projects/P004/members', json={'emp_id': 'E001', 'role': 'Analyst', 'allocation_pct': 50}, headers=hr)
    assert r.status_code == 201 and r.json()['employee_open_allocation_pct'] == 100


def test_cannot_assign_after_closing(client, hr):
    patch_status(client, 'P004', 'COMPLETED', hr)
    r = client.post('/projects/P004/members', json={'emp_id': 'E002', 'role': 'Dev'}, headers=hr)
    assert r.status_code == 409


def test_future_assignment_closed_on_its_own_start_date(client, conn, hr):
    """CHECK end_date >= assigned_date: งานที่เริ่มในอนาคตถูกปิดด้วย assigned_date แทนวันนี้"""
    conn.execute("INSERT INTO project_assignments (emp_id, project_id, role, allocation_pct, assigned_date) VALUES ('E002', 'P004', 'Dev', 50, CURRENT_DATE + 10)")
    r = patch_status(client, 'P004', 'CANCELLED', hr)
    assert r.status_code == 200 and r.json()['closed_assignments'] == 1
    row = conn.execute("SELECT end_date = assigned_date AS same, assigned_date > CURRENT_DATE AS future FROM project_assignments WHERE emp_id = 'E002' AND project_id = 'P004'").fetchone()
    assert row == {'same': True, 'future': True}


def test_non_closing_status_keeps_assignments(client, conn, hr):
    r = patch_status(client, 'P001', 'ON_HOLD', hr)
    assert r.status_code == 200 and r.json()['closed_assignments'] == 0
    assert open_members(conn, 'P001') == 1


def test_reopen_project_keeps_closed_history(client, conn, hr):
    patch_status(client, 'P001', 'COMPLETED', hr)
    r = patch_status(client, 'P001', 'ACTIVE', hr)
    assert r.status_code == 200 and r.json()['old_status'] == 'COMPLETED'
    assert open_members(conn, 'P001') == 0          # การมอบหมายเดิมยังเป็นประวัติ ไม่ถูกเปิดกลับเอง
    assert client.post('/projects/P001/members', json={'emp_id': 'E001', 'role': 'Developer', 'allocation_pct': 50}, headers=hr).status_code == 201


def test_status_change_is_audited(client, conn, hr):
    patch_status(client, 'P002', 'COMPLETED', hr)
    row = conn.execute("""SELECT u.username, a.action, a.old_data, a.new_data FROM audit_logs a JOIN users u USING (user_id)
                           WHERE a.entity_table = 'projects' AND a.entity_id = 'P002'""").fetchone()
    assert row['username'] == 'hr_tester' and row['action'] == 'UPDATE'
    assert row['old_data'] == {'status': 'ACTIVE'} and row['new_data'] == {'status': 'COMPLETED', 'closed_assignments': 1}


def test_writes_from_core_endpoints_are_audited(client, conn, hr):
    client.post('/employees/E002/salaries', json={'base_salary': 33000, 'effective_date': '2026-01-01'}, headers=hr)
    client.post('/projects/P004/members', json={'emp_id': 'E002', 'role': 'Dev', 'allocation_pct': 10}, headers=hr)
    tables = [r['entity_table'] for r in conn.execute("SELECT entity_table FROM audit_logs ORDER BY audit_id")]
    assert tables == ['salaries', 'project_assignments']


def test_status_validation_and_not_found(client, conn, hr):
    assert patch_status(client, 'P001', 'DONE', hr).status_code == 422
    assert client.patch('/projects/P001/status', json={}, headers=hr).status_code == 422
    assert patch_status(client, 'P999', 'COMPLETED', hr).status_code == 404
    assert patch_status(client, "P001' OR '1'='1", 'COMPLETED', hr).status_code == 404
    conn.execute("UPDATE projects SET deleted_at = now() WHERE project_id = 'P004'")
    assert patch_status(client, 'P004', 'COMPLETED', hr).status_code == 409


def test_status_change_requires_permission(client, employee_user):
    assert patch_status(client, 'P001', 'COMPLETED', {}).status_code == 401
    assert patch_status(client, 'P001', 'COMPLETED', employee_user).status_code == 403


def test_failed_status_change_rolls_back_everything(client, conn, hr, monkeypatch):
    """ถ้าบันทึก audit ล้มเหลว การปิดการมอบหมายต้องถูก rollback ด้วย (transaction เดียวกัน)"""
    import app.routers.projects as projects

    def broken_audit(*args, **kwargs):
        raise RuntimeError('audit failed')
    monkeypatch.setattr(projects, 'audit', broken_audit)
    try:
        patch_status(client, 'P001', 'COMPLETED', hr)
    except RuntimeError:
        pass
    assert open_members(conn, 'P001') == 1
    assert conn.execute("SELECT status FROM projects WHERE project_id = 'P001'").fetchone()['status'] == 'ACTIVE'


# ---------------- GET lists used by the web pages ----------------
def test_list_projects_and_filter(client, hr):
    rows = {p['project_id']: p for p in client.get('/projects', headers=hr).json()}
    assert set(rows) == {'P001', 'P002', 'P003', 'P004', 'P005'}
    assert rows['P001']['customer_name'] == 'ลูกค้าทดสอบ จำกัด (สมมติ)' and rows['P001']['active_members'] == 1
    assert [p['project_id'] for p in client.get('/projects', params={'status': 'COMPLETED'}, headers=hr).json()] == ['P003']


def test_project_is_late_flag(client, conn, hr):
    conn.execute("UPDATE projects SET start_date = '2025-01-01', end_date = CURRENT_DATE - 1 WHERE project_id = 'P001'")
    conn.execute("UPDATE projects SET start_date = '2024-01-01', end_date = '2024-06-30' WHERE project_id = 'P003'")
    rows = {p['project_id']: p for p in client.get('/projects', headers=hr).json()}
    assert rows['P001']['is_late'] is True       # ACTIVE และเลยวันสิ้นสุด
    assert rows['P003']['is_late'] is False      # COMPLETED ไม่นับว่าล่าช้า


def test_project_detail_includes_closed_history(client, hr):
    r = client.get('/projects/P004', headers=hr)
    assert r.status_code == 200
    members = r.json()['members']
    assert [(m['emp_id'], m['end_date']) for m in members] == [('E001', '2025-06-30')]
    assert client.get('/projects/P404', headers=hr).status_code == 404


def test_lookup_lists(client, hr):
    assert [d['dept_code'] for d in client.get('/departments', headers=hr).json()] == ['IT', 'HR']
    assert {p['position_name'] for p in client.get('/positions', headers=hr).json()} == {'Senior Developer', 'Developer', 'HR Manager'}
    assert [c['customer_code'] for c in client.get('/customers', headers=hr).json()] == ['C001']


def test_project_lists_require_project_view(client, employee_user):
    assert client.get('/projects', headers=employee_user).status_code == 403
    assert client.get('/customers', headers=employee_user).status_code == 403
