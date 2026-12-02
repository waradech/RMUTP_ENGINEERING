"""Workflow อนุมัติกลาง: Inbox, อนุมัติ/ไม่อนุมัติ/ส่งกลับแก้ไข, อัปเดตเอกสารต้นทาง, approval_actions และ Audit Log"""
from decimal import Decimal

import psycopg
import pytest

from conftest import login_cookie


def submit_leave(client, headers, start='2026-12-14', end='2026-12-16', type_id=3):
    r = client.post('/leave/requests', headers=headers, json={'leave_type_id': type_id, 'start_date': start, 'end_date': end, 'reason': 'พักร้อน'})
    assert r.status_code == 201, r.text
    return r.json()


def act(client, headers, rid, action, comment=None):
    return client.post(f'/approvals/{rid}/actions', headers=headers, json={'action': action, 'comment': comment})


def inbox_ids(client, headers):
    return [r['approval_request_id'] for r in client.get('/approvals/inbox', headers=headers).json()]


def test_full_leave_flow_supervisor_then_hr(client, users, modules):
    lv = submit_leave(client, users['emp'])
    rid = lv['approval_request_id']
    assert inbox_ids(client, users['boss']) == [rid]                     # ขั้น 1 = หัวหน้างานของผู้ขอ
    assert inbox_ids(client, users['hr']) == []                          # ขั้น 2 ยังไม่ถึง
    item = client.get('/approvals/inbox', headers=users['boss']).json()[0]
    assert item['title'].startswith('ใบลา #') and item['requester_name'] == 'สมหญิง รักงาน' and item['can_act'] is True

    d = act(client, users['boss'], rid, 'APPROVE', 'เห็นควรอนุมัติ').json()
    assert (d['status'], d['current_step_order']) == ('PENDING', 2)
    assert [s['state'] for s in d['steps']] == ['DONE', 'CURRENT']
    assert inbox_ids(client, users['boss']) == [] and inbox_ids(client, users['hr']) == [rid]

    d = act(client, users['hr'], rid, 'APPROVE').json()
    assert d['status'] == 'APPROVED' and d['completed_at'] and [s['state'] for s in d['steps']] == ['DONE', 'DONE']
    assert [a['action'] for a in d['actions']] == ['SUBMIT', 'APPROVE', 'APPROVE']
    assert modules.execute("SELECT status FROM leave_requests WHERE leave_request_id = %s", (lv['leave_request_id'],)).fetchone()['status'] == 'APPROVED'
    bal = modules.execute("SELECT used_days, remaining_days FROM v_leave_balance WHERE emp_id = 'E002' AND leave_type_id = 3 AND year_no = 2026").fetchone()
    assert bal == {'used_days': Decimal(3), 'remaining_days': Decimal(3)}                       # ระบบปรับวันลาคงเหลือ
    att = modules.execute("SELECT work_date::text, status FROM attendance WHERE emp_id = 'E002' ORDER BY work_date").fetchall()
    assert att == [{'work_date': d_, 'status': 'LEAVE'} for d_ in ('2026-12-14', '2026-12-15', '2026-12-16')]
    audits = modules.execute("SELECT action, entity_table FROM audit_logs WHERE entity_table IN ('approval_requests', 'leave_requests') ORDER BY audit_id").fetchall()
    assert [(a['action'], a['entity_table']) for a in audits] == [('CREATE', 'leave_requests'), ('SUBMIT', 'approval_requests'),
                                                                 ('APPROVE', 'approval_requests'), ('UPDATE', 'leave_requests'), ('APPROVE', 'approval_requests')]
    emp_uid = modules.execute("SELECT user_id FROM users WHERE username = 'emp_tester'").fetchone()['user_id']
    assert modules.execute("SELECT title FROM notifications WHERE user_id = %s", (emp_uid,)).fetchall() == [{'title': 'คำขอของคุณอนุมัติแล้ว'}]
    assert act(client, users['hr'], rid, 'APPROVE').status_code == 409                          # จบแล้ว


def test_reject_requires_comment_and_updates_source(client, users, modules):
    lv = submit_leave(client, users['emp'])
    rid = lv['approval_request_id']
    assert act(client, users['boss'], rid, 'REJECT').status_code == 422
    assert act(client, users['boss'], rid, 'REJECT', '   ').status_code == 422
    d = act(client, users['boss'], rid, 'REJECT', 'ช่วงส่งมอบงาน').json()
    assert d['status'] == 'REJECTED' and [s['state'] for s in d['steps']] == ['STOPPED', 'STOPPED']
    assert modules.execute("SELECT status FROM leave_requests").fetchone()['status'] == 'REJECTED'
    assert Decimal(client.get('/leave/balances', headers=users['emp']).json()[2]['remaining_days']) == 6


def test_return_then_resubmit_reuses_request(client, users, modules):
    lv = submit_leave(client, users['emp'])
    rid = lv['approval_request_id']
    act(client, users['boss'], rid, 'APPROVE')
    d = act(client, users['hr'], rid, 'RETURN', 'แนบใบรับรองแพทย์').json()
    assert d['status'] == 'RETURNED' and d['completed_at'] is None
    mine = client.get('/leave/requests', headers=users['emp']).json()[0]
    assert (mine['status'], mine['approval_status']) == ('DRAFT', 'RETURNED')
    r = client.post(f"/leave/requests/{lv['leave_request_id']}/submit", headers=users['emp'])
    assert r.status_code == 200 and r.json()['approval_request_id'] == rid
    d = client.get(f'/approvals/{rid}', headers=users['emp']).json()
    assert (d['status'], d['current_step_order']) == ('PENDING', 1)
    assert [a['action'] for a in d['actions']] == ['SUBMIT', 'APPROVE', 'RETURN', 'SUBMIT']
    assert [s['state'] for s in d['steps']] == ['CURRENT', 'WAITING']                    # เริ่มขั้น 1 ใหม่
    assert inbox_ids(client, users['boss']) == [rid]


def test_no_self_approval_and_supervisor_step_skipped(client, users, modules):
    lv = submit_leave(client, users['hr'])                     # E900 ไม่มีหัวหน้างาน -> ข้ามขั้น 1 ไปขั้น HR_MANAGER
    rid = lv['approval_request_id']
    assert lv['current_step_order'] == 2
    assert inbox_ids(client, users['hr']) == []                # ตัวเองเป็น HR_MANAGER แต่ห้ามอนุมัติของตนเอง
    r = act(client, users['hr'], rid, 'APPROVE')
    assert r.status_code == 403 and 'ของตนเอง' in r.text
    assert inbox_ids(client, users['admin']) == [rid]          # SUPER_ADMIN ทำแทนได้
    d = act(client, users['admin'], rid, 'APPROVE').json()
    assert d['status'] == 'APPROVED' and [s['state'] for s in d['steps']] == ['SKIPPED', 'DONE']


def test_non_approver_cannot_act_or_view(client, users):
    rid = submit_leave(client, users['emp'])['approval_request_id']
    for who in ('hr', 'payroll', 'finance'):                   # hr เป็นผู้อนุมัติขั้น 2 แต่ยังไม่ถึงขั้นนั้น
        assert act(client, users[who], rid, 'APPROVE').status_code == 403, who
    assert client.get(f'/approvals/{rid}', headers=users['payroll']).status_code == 404     # ไม่บอกว่ามีคำขอนี้
    assert client.get(f'/approvals/{rid}', headers=users['emp']).status_code == 200          # ผู้ขอดูได้
    assert client.get(f'/approvals/{rid}', headers=users['boss']).json()['can_act'] is True
    assert client.get('/approvals/999999', headers=users['boss']).status_code == 404
    assert act(client, users['boss'], rid, 'DELETE').status_code == 422
    assert client.get('/approvals/inbox').status_code == 401
    assert client.get('/approvals/inbox', headers=users['customer']).status_code == 403


def test_final_approval_rechecks_leave_balance(client, users, modules):
    a = submit_leave(client, users['emp'], '2026-12-14', '2026-12-16')
    b = submit_leave(client, users['emp'], '2026-12-21', '2026-12-23')                     # รวม 6 = สิทธิ์พอดี
    modules.execute("UPDATE leave_balances SET entitled_days = 4 WHERE emp_id = 'E002' AND leave_type_id = 3 AND year_no = 2026")
    for lv in (a, b):
        act(client, users['boss'], lv['approval_request_id'], 'APPROVE')
    assert act(client, users['hr'], a['approval_request_id'], 'APPROVE').json()['status'] == 'APPROVED'
    r = act(client, users['hr'], b['approval_request_id'], 'APPROVE')
    assert r.status_code == 409 and 'ไม่พอ' in r.text
    st = modules.execute("SELECT r.status, ar.status AS ar_status, ar.current_step_order FROM leave_requests r JOIN approval_requests ar USING (approval_request_id) WHERE r.leave_request_id = %s",
                         (b['leave_request_id'],)).fetchone()
    assert st == {'status': 'PENDING', 'ar_status': 'PENDING', 'current_step_order': 2}       # ROLLBACK ทั้งรายการ
    assert modules.execute("SELECT count(*) AS n FROM approval_actions WHERE approval_request_id = %s AND step_order = 2", (b['approval_request_id'],)).fetchone()['n'] == 0


@pytest.fixture
def expense(modules):
    """ค่าใช้จ่ายที่ส่งอนุมัติแล้ว (Workflow EXPENSE: หัวหน้างาน -> FINANCE_MANAGER) ของ emp_tester"""
    uid = modules.execute("SELECT user_id FROM users WHERE username = 'emp_tester'").fetchone()['user_id']
    rid = modules.execute("""INSERT INTO approval_requests (workflow_id, entity_type, entity_id, requested_by_user_id, current_step_order)
                             VALUES (5, 'expenses', '1', %s, 1) RETURNING approval_request_id""", (uid,)).fetchone()['approval_request_id']
    modules.execute("""INSERT INTO expenses (expense_id, expense_no, expense_date, category, amount, description, claimed_by_emp_id, status, approval_request_id)
                       VALUES (1, 'EX-T001', '2026-11-20', 'เดินทาง', 1250, 'ค่าแท็กซี่ไปพบลูกค้า', 'E002', 'SUBMITTED', %s)""", (rid,))
    return rid


def test_generic_workflow_updates_other_source_documents(client, users, modules, expense):
    item = client.get('/approvals/inbox', headers=users['boss']).json()[0]
    assert item['title'] == 'ค่าใช้จ่าย EX-T001 · ค่าแท็กซี่ไปพบลูกค้า' and item['amount'] == 1250
    act(client, users['boss'], expense, 'APPROVE')
    assert modules.execute("SELECT status FROM expenses").fetchone()['status'] == 'SUBMITTED'   # ยังไม่ครบทุกขั้น
    assert act(client, users['finance'], expense, 'APPROVE').json()['status'] == 'APPROVED'
    assert modules.execute("SELECT status FROM expenses").fetchone()['status'] == 'APPROVED'


def test_return_sets_expense_back_to_draft(client, users, modules, expense):
    act(client, users['boss'], expense, 'RETURN', 'แนบใบเสร็จ')
    assert modules.execute("SELECT status FROM expenses").fetchone()['status'] == 'DRAFT'


def test_source_document_in_wrong_state_blocks_completion(client, users, modules, expense):
    modules.execute("UPDATE expenses SET status = 'PAID'")
    act(client, users['boss'], expense, 'APPROVE')
    r = act(client, users['finance'], expense, 'APPROVE')
    assert r.status_code == 409 and 'ไม่ได้อยู่ในสถานะรออนุมัติ' in r.text
    assert modules.execute("SELECT status FROM approval_requests WHERE approval_request_id = %s", (expense,)).fetchone()['status'] == 'PENDING'


def test_mine_and_history_lists(client, users, expense):
    rid = submit_leave(client, users['emp'])['approval_request_id']
    assert {r['approval_request_id'] for r in client.get('/approvals/mine', headers=users['emp']).json()} == {rid, expense}
    act(client, users['boss'], rid, 'APPROVE')
    hist = client.get('/approvals/history', headers=users['boss']).json()
    assert [h['approval_request_id'] for h in hist] == [rid]
    assert {r['approval_request_id'] for r in client.get('/approvals/mine', headers=users['emp'], params={'status': 'PENDING'}).json()} == {rid, expense}
    assert client.get('/approvals/mine', headers=users['emp'], params={'status': 'APPROVED'}).json() == []


def test_approval_actions_are_append_only(modules, expense):
    modules.execute("""INSERT INTO approval_actions (approval_request_id, step_order, action, acted_by_user_id)
                       SELECT %s, 1, 'SUBMIT', requested_by_user_id FROM approval_requests WHERE approval_request_id = %s""", (expense, expense))
    with pytest.raises(psycopg.errors.RaiseException), modules.transaction():
        modules.execute("UPDATE approval_actions SET comment = 'แก้ประวัติ'")
    with pytest.raises(psycopg.errors.RaiseException), modules.transaction():
        modules.execute("DELETE FROM approval_actions")


def test_cookie_action_requires_csrf(client, modules):
    login_cookie(client, 'emp_tester')
    csrf = client.post('/auth/login', json={'username': 'emp_tester', 'password': 'Test@1234'}).json()['csrf_token']
    r = client.post('/leave/requests', json={'leave_type_id': 3, 'start_date': '2026-12-14', 'end_date': '2026-12-14'}, headers={'X-CSRF-Token': csrf})
    rid = r.json()['approval_request_id']
    client.cookies.clear()
    csrf = login_cookie(client, 'boss_tester')
    assert client.post(f'/approvals/{rid}/actions', json={'action': 'APPROVE'}).status_code == 403
    assert client.post(f'/approvals/{rid}/actions', json={'action': 'APPROVE'}, headers={'X-CSRF-Token': csrf}).status_code == 200
