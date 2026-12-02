"""Project Management ขั้นสูง: Milestones, Tasks, Timesheets (สมาชิกตามช่วงวันที่ + กฎแก้ไข/ลบตามสิทธิ์)"""
from decimal import Decimal

import pytest


def new_task(client, h, pid='P001', **kw):
    body = {'title': 'ออกแบบหน้าจอ', 'assignee_emp_id': 'E008', 'start_date': '2026-11-20', 'due_date': '2026-11-28', **kw}
    return client.post(f'/projects/{pid}/tasks', headers=h, json=body)


def log(client, h, **kw):
    return client.post('/timesheets', headers=h, json={'project_id': 'P001', 'work_date': '2026-11-20', 'hours': '8', **kw})


def test_work_overview_and_permissions(client, u2):
    w = client.get('/projects/P001/work', headers=u2['pm']).json()
    assert {m['emp_id'] for m in w['members']} == {'E001', 'E008', 'E009'} and w['is_open'] and w['today'] == '2026-11-30'
    assert w['can'] == {'manage_milestones': True, 'create_task': True, 'manage_tasks': True, 'update_task': True, 'delete_task': True,
                        'log_time': True, 'view_all_timesheets': True}
    dev = client.get('/projects/P001/work', headers=u2['dev']).json()['can']
    assert (dev['manage_tasks'], dev['update_task'], dev['log_time'], dev['view_all_timesheets']) == (False, True, True, False)
    assert client.get('/projects/P001/work', headers=u2['emp']).status_code == 403            # EMPLOYEE ไม่มี task:view
    assert client.get('/projects/P001/work', headers=u2['customer']).status_code == 403
    assert client.get('/projects/P999/work', headers=u2['pm']).status_code == 404
    assert client.get("/projects/P001'--/work", headers=u2['pm']).status_code == 404


def test_task_view_only_users_see_their_projects_only(client, u2, set2):
    set2.execute("""INSERT INTO role_permissions (role_id, permission_id) SELECT r.role_id, p.permission_id FROM roles r, permissions p
                    WHERE r.role_code = 'EMPLOYEE' AND p.perm_code = 'task:view'""")
    set2.execute("INSERT INTO project_assignments (emp_id, project_id, role, assigned_date) VALUES ('E002', 'P002', 'Tester', '2026-01-01')")
    assert [p['project_id'] for p in client.get('/work/projects', headers=u2['emp']).json()] == ['P002']
    assert client.get('/projects/P001/work', headers=u2['emp']).status_code == 404        # ไม่ใช่สมาชิก = ไม่บอกว่ามีโครงการ
    assert client.get('/projects/P002/work', headers=u2['emp']).status_code == 200
    assert len(client.get('/work/projects', headers=u2['pm']).json()) == 5                 # project:view เห็นทุกโครงการ


def test_milestones(client, u2, set2):
    r = client.post('/projects/P001/milestones', headers=u2['pm'], json={'milestone_name': 'ส่งมอบเฟส 1', 'due_date': '2026-12-15'})
    assert r.status_code == 201 and r.json()['status'] == 'PENDING'
    mid = r.json()['milestone_id']
    assert client.post('/projects/P001/milestones', headers=u2['dev'], json={'milestone_name': 'x', 'due_date': '2026-12-15'}).status_code == 403
    done = client.patch(f'/milestones/{mid}', headers=u2['pm'], json={'status': 'DONE'}).json()
    assert (done['status'], done['completed_date']) == ('DONE', '2026-11-30')
    assert client.patch(f'/milestones/{mid}', headers=u2['pm'], json={'status': 'PENDING'}).json()['completed_date'] is None
    assert client.post('/projects/P003/milestones', headers=u2['pm'], json={'milestone_name': 'x', 'due_date': '2026-12-15'}).status_code == 409   # ปิดแล้ว
    assert set2.execute("SELECT count(*) AS n FROM audit_logs WHERE entity_table = 'milestones'").fetchone()['n'] == 3


def test_task_create_rules(client, u2, set2):
    r = new_task(client, u2['pm'])
    assert r.status_code == 201, r.text
    t = r.json()
    assert (t['assignee_name'], t['status'], t['progress_pct'], t['is_overdue']) == ('นักพัฒนา ทดสอบ', 'TODO', 0, True)     # ส่ง 28 พ.ย. < วันนี้
    assert new_task(client, u2['pm'], assignee_emp_id='E002').status_code == 422                     # ไม่ใช่สมาชิกโครงการ
    other = client.post('/projects/P002/milestones', headers=u2['pm'], json={'milestone_name': 'อื่น', 'due_date': '2026-12-01'}).json()['milestone_id']
    assert new_task(client, u2['pm'], milestone_id=other).status_code == 422                       # Milestone ของอีกโครงการ
    assert new_task(client, u2['pm'], start_date='2026-12-10', due_date='2026-12-01').status_code == 422
    assert new_task(client, u2['pm'], pid='P003').status_code == 409                               # โครงการ COMPLETED
    assert new_task(client, u2['dev']).status_code == 403                                          # ไม่มี task:create
    assert new_task(client, u2['pm'], status='DONE').json()['progress_pct'] == 100


def test_developer_can_only_move_own_tasks(client, u2, set2):
    mine = new_task(client, u2['pm']).json()['task_id']
    theirs = new_task(client, u2['pm'], assignee_emp_id='E009').json()['task_id']
    r = client.patch(f'/tasks/{mine}', headers=u2['dev'], json={'status': 'IN_PROGRESS', 'progress_pct': 40})
    assert r.status_code == 200 and (r.json()['status'], r.json()['progress_pct']) == ('IN_PROGRESS', 40)
    assert client.patch(f'/tasks/{mine}', headers=u2['dev'], json={'status': 'DONE'}).json()['progress_pct'] == 100
    assert client.patch(f'/tasks/{mine}', headers=u2['dev'], json={'title': 'แก้ชื่อ'}).status_code == 403
    assert client.patch(f'/tasks/{mine}', headers=u2['dev'], json={'due_date': '2027-01-01'}).status_code == 403
    assert client.patch(f'/tasks/{theirs}', headers=u2['dev'], json={'status': 'REVIEW'}).status_code == 403
    assert client.patch(f'/tasks/{theirs}', headers=u2['pm'], json={'title': 'ชื่อใหม่', 'due_date': '2026-12-20'}).json()['title'] == 'ชื่อใหม่'
    assert client.patch(f'/tasks/{theirs}', headers=u2['pm'], json={'status': None}).status_code == 422
    log_ = set2.execute("SELECT old_data, new_data FROM audit_logs WHERE entity_table = 'tasks' AND action = 'UPDATE' ORDER BY audit_id LIMIT 1").fetchone()
    assert log_['old_data'] == {'status': 'TODO', 'progress_pct': 0} and log_['new_data'] == {'status': 'IN_PROGRESS', 'progress_pct': 40}


def test_delete_task_is_soft(client, u2, set2):
    tid = new_task(client, u2['pm']).json()['task_id']
    assert client.delete(f'/tasks/{tid}', headers=u2['dev']).status_code == 403
    assert client.delete(f'/tasks/{tid}', headers=u2['pm']).status_code == 204
    assert set2.execute("SELECT deleted_at IS NOT NULL AS d FROM tasks WHERE task_id = %s", (tid,)).fetchone()['d']
    assert client.get('/projects/P001/work', headers=u2['pm']).json()['tasks'] == []
    assert client.patch(f'/tasks/{tid}', headers=u2['pm'], json={'status': 'DONE'}).status_code == 404


def test_timesheet_membership_by_date(client, u2):
    assert log(client, u2['dev']).status_code == 201
    r = log(client, u2['dev'], work_date='2026-10-31')                                 # ก่อนเข้าโครงการ 1 พ.ย.
    assert r.status_code == 422 and 'ไม่ได้เป็นสมาชิก' in r.text
    assert log(client, u2['dev'], project_id='P004', work_date='2025-03-03').status_code == 201      # เคยเป็นสมาชิกช่วงนั้น
    assert log(client, u2['dev'], project_id='P004', work_date='2025-07-01').status_code == 422      # หลังปิดการมอบหมาย
    assert log(client, u2['dev'], project_id='P002').status_code == 422                               # ไม่เคยเป็นสมาชิก


@pytest.mark.parametrize('kw, status', [({'work_date': '2026-12-01'}, 422), ({'hours': '0.3'}, 422), ({'hours': '0'}, 422), ({'hours': '24.25'}, 422),
                                        ({'hours': '0.25'}, 201), ({'task_id': 999999}, 422), ({'emp_id': 'E009'}, 403)])
def test_timesheet_validation(client, u2, kw, status):
    assert log(client, u2['dev'], **kw).status_code == status


def test_daily_cap_and_task_must_belong_to_project(client, u2):
    other_task = new_task(client, u2['pm'], pid='P002', assignee_emp_id=None).json()['task_id']
    assert log(client, u2['dev'], task_id=other_task).status_code == 422
    assert log(client, u2['dev'], hours='16').status_code == 201
    r = log(client, u2['dev'], hours='8.25')
    assert r.status_code == 409 and r.json()['detail']['already_logged'] == '16.00'
    assert log(client, u2['dev'], hours='8').status_code == 201                                  # รวมพอดี 24


def test_edit_rules_by_owner_window_and_manager(client, u2, set2):
    recent = log(client, u2['dev'], work_date='2026-11-25').json()
    old = log(client, u2['pm'], emp_id='E008', work_date='2026-11-10', hours='4').json()          # PM บันทึกแทน (20 วันก่อน)
    assert old['emp_id'] == 'E008' and old['can_edit'] is True
    assert client.patch(f"/timesheets/{recent['time_entry_id']}", headers=u2['dev'], json={'hours': '6.5'}).json()['hours'] == '6.50'
    r = client.patch(f"/timesheets/{old['time_entry_id']}", headers=u2['dev'], json={'hours': '5'})
    assert r.status_code == 403 and '14 วัน' in r.text
    assert client.delete(f"/timesheets/{old['time_entry_id']}", headers=u2['dev']).status_code == 403
    assert client.patch(f"/timesheets/{recent['time_entry_id']}", headers=u2['dev'], json={'work_date': '2026-11-02'}).status_code == 403   # ย้ายย้อนหลังเกินช่วง
    assert client.patch(f"/timesheets/{old['time_entry_id']}", headers=u2['pm'], json={'hours': '5'}).status_code == 200
    pm_entry = log(client, u2['pm'], work_date='2026-11-20').json()
    assert client.patch(f"/timesheets/{pm_entry['time_entry_id']}", headers=u2['dev'], json={'hours': '1'}).status_code == 403   # ของคนอื่น
    assert client.delete(f"/timesheets/{recent['time_entry_id']}", headers=u2['dev']).status_code == 204
    gone = set2.execute("SELECT old_data FROM audit_logs WHERE entity_table = 'time_entries' AND action = 'DELETE'").fetchone()['old_data']
    assert gone['emp_id'] == 'E008' and Decimal(str(gone['hours'])) == Decimal('6.5')


def test_closed_project_locks_timesheets(client, u2, set2):
    e = log(client, u2['dev']).json()
    set2.execute("UPDATE projects SET status = 'COMPLETED' WHERE project_id = 'P001'")
    assert client.patch(f"/timesheets/{e['time_entry_id']}", headers=u2['pm'], json={'hours': '7'}).status_code == 409
    assert client.delete(f"/timesheets/{e['time_entry_id']}", headers=u2['pm']).status_code == 409


def test_timesheet_visibility(client, u2):
    log(client, u2['dev'])
    log(client, u2['pm'])
    assert {r['emp_id'] for r in client.get('/projects/P001/timesheets', headers=u2['dev']).json()} == {'E008'}
    assert client.get('/projects/P001/timesheets', headers=u2['dev'], params={'emp_id': 'E009'}).status_code == 403
    assert {r['emp_id'] for r in client.get('/projects/P001/timesheets', headers=u2['pm']).json()} == {'E008', 'E009'}
    w = client.get('/projects/P001/work', headers=u2['pm']).json()
    assert Decimal(w['total_hours']) == 16 and {h['emp_id'] for h in w['hours_by_member']} == {'E008', 'E009'}


def test_cookie_requests_need_csrf(client, set2):
    from conftest import login_cookie
    csrf = login_cookie(client, 'dev_tester')
    body = {'project_id': 'P001', 'work_date': '2026-11-20', 'hours': '2'}
    assert client.post('/timesheets', json=body).status_code == 403
    assert client.post('/timesheets', json=body, headers={'X-CSRF-Token': csrf}).status_code == 201
