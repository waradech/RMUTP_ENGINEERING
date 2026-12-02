"""การลา: วันลาคงเหลือ (v_leave_balance), ฟอร์มยื่นใบลา (ปีปฏิทินเดียว), ร่าง/ส่ง/ยกเลิก"""
from datetime import date
from decimal import Decimal

import psycopg
import pytest

from app.routers.leave import count_days


def leave(client, headers, start, end, type_id=3, submit=True, reason='พักผ่อน'):
    return client.post('/leave/requests', headers=headers, json={'leave_type_id': type_id, 'start_date': start, 'end_date': end,
                                                                 'reason': reason, 'submit': submit})


def balance(client, headers, type_id=3, year=2026, **params):
    rows = client.get('/leave/balances', headers=headers, params={'year': year, **params}).json()
    return next(b for b in rows if b['leave_type_id'] == type_id)


def test_balances_from_view(client, users):
    rows = client.get('/leave/balances', headers=users['emp']).json()
    assert [(b['leave_code'], Decimal(b['entitled_days']), Decimal(b['remaining_days'])) for b in rows] == [
        ('SICK', 30, 30), ('PERSONAL', 3, 3), ('ANNUAL', 6, 6), ('MATERNITY', 98, 98)]
    assert {b['year_no'] for b in rows} == {2026}                                       # ปีของนาฬิกาทดสอบ


def test_submit_leave_creates_workflow_request(client, users, modules):
    r = leave(client, users['emp'], '2026-12-14', '2026-12-16')
    assert r.status_code == 201, r.text
    lv = r.json()
    assert (lv['status'], Decimal(lv['days']), lv['approval_status'], lv['current_step_order']) == ('PENDING', 3, 'PENDING', 1)
    actions = modules.execute("SELECT action, step_order FROM approval_actions WHERE approval_request_id = %s", (lv['approval_request_id'],)).fetchall()
    assert actions == [{'action': 'SUBMIT', 'step_order': 1}]
    boss_id = modules.execute("SELECT user_id FROM users WHERE username = 'boss_tester'").fetchone()['user_id']
    notif = modules.execute("SELECT user_id, link_url FROM notifications WHERE notif_type = 'APPROVAL'").fetchall()
    assert notif == [{'user_id': boss_id, 'link_url': f"/app/approvals?request={lv['approval_request_id']}"}]
    b = balance(client, users['emp'])
    assert (Decimal(b['remaining_days']), Decimal(b['pending_days']), Decimal(b['available_days'])) == (6, 3, 3)    # ยังไม่อนุมัติ = ยังไม่หัก


def test_days_exclude_weekends_and_company_holidays(client, users, modules):
    assert count_days(modules, 'ANNUAL', date(2026, 12, 7), date(2026, 12, 13)) == 3   # 7,10 หยุด + ส-อา
    assert count_days(modules, 'MATERNITY', date(2026, 12, 1), date(2026, 12, 31)) == 31
    lv = leave(client, users['emp'], '2026-12-07', '2026-12-11').json()
    assert Decimal(lv['days']) == 3


@pytest.mark.parametrize('start, end, type_id, status, text', [
    ('2026-12-30', '2027-01-02', 3, 422, 'ปีปฏิทินเดียวกัน'),          # ข้ามปี
    ('2026-12-16', '2026-12-14', 3, 422, 'end_date'),
    ('2026-12-12', '2026-12-13', 3, 422, 'ไม่มีวันทำงาน'),             # เสาร์-อาทิตย์
    ('2025-12-01', '2025-12-02', 3, 422, 'เฉพาะปี'),
    ('2026-12-14', '2026-12-14', 6, 422, 'ไม่มีสิทธิ์'),               # ไม่มี leave_balances ของประเภทนี้
    ('2026-12-14', '2026-12-14', 99, 422, 'ไม่พบประเภท'),
    ('2026-12-01', '2026-12-11', 3, 409, 'คงเหลือไม่พอ'),              # 7 วันทำงาน (หัก 7, 10 ธ.ค.) > 6
])
def test_leave_validation(client, users, modules, start, end, type_id, status, text):
    r = leave(client, users['emp'], start, end, type_id)
    assert r.status_code == status and text in r.text
    assert modules.execute("SELECT count(*) AS n FROM leave_requests").fetchone()['n'] == 0


def test_database_also_rejects_cross_year_leave(modules):
    with pytest.raises(psycopg.errors.CheckViolation), modules.transaction():
        modules.execute("""INSERT INTO leave_requests (emp_id, leave_type_id, start_date, end_date, days)
                           VALUES ('E002', 3, '2026-12-31', '2027-01-04', 2)""")


def test_pending_days_count_against_available_and_overlap_blocked(client, users):
    assert leave(client, users['emp'], '2026-12-14', '2026-12-16').status_code == 201       # 3 วัน รออนุมัติ
    r = leave(client, users['emp'], '2026-12-21', '2026-12-24')                             # อีก 4 วัน > ยื่นได้อีก 3
    assert r.status_code == 409 and r.json()['detail']['available_days'] == '3.0'
    r = leave(client, users['emp'], '2026-12-16', '2026-12-16', type_id=2)
    assert r.status_code == 409 and 'ซ้อน' in r.text
    assert leave(client, users['emp'], '2026-12-17', '2026-12-18').status_code == 201       # 2 วัน ยังพอ


def test_draft_then_submit_and_cancel(client, users, modules):
    d = leave(client, users['emp'], '2026-12-14', '2026-12-14', submit=False).json()
    assert (d['status'], d['approval_request_id']) == ('DRAFT', None)
    s = client.post(f"/leave/requests/{d['leave_request_id']}/submit", headers=users['emp'])
    assert s.status_code == 200 and s.json()['status'] == 'PENDING' and s.json()['approval_request_id']
    assert client.post(f"/leave/requests/{d['leave_request_id']}/submit", headers=users['emp']).status_code == 409
    c = client.post(f"/leave/requests/{d['leave_request_id']}/cancel", headers=users['emp'])
    assert c.status_code == 200 and c.json()['status'] == 'CANCELLED' and c.json()['approval_status'] == 'CANCELLED'
    assert modules.execute("SELECT action FROM approval_actions ORDER BY action_id").fetchall() == [{'action': 'SUBMIT'}, {'action': 'CANCEL'}]
    assert client.post(f"/leave/requests/{d['leave_request_id']}/cancel", headers=users['emp']).status_code == 409


def test_cannot_touch_other_peoples_leave(client, users):
    lv = leave(client, users['emp'], '2026-12-14', '2026-12-14').json()
    assert client.post(f"/leave/requests/{lv['leave_request_id']}/cancel", headers=users['hr']).status_code == 404
    assert client.post(f"/leave/requests/{lv['leave_request_id']}/submit", headers=users['boss']).status_code == 404


def test_leave_list_scope(client, users):
    leave(client, users['emp'], '2026-12-14', '2026-12-14')
    leave(client, users['hr'], '2026-12-15', '2026-12-15')
    assert [r['emp_id'] for r in client.get('/leave/requests', headers=users['emp']).json()] == ['E002']
    assert client.get('/leave/requests', headers=users['emp'], params={'scope': 'all'}).status_code == 403
    assert client.get('/leave/balances', headers=users['emp'], params={'emp_id': 'E900'}).status_code == 403
    every = client.get('/leave/requests', headers=users['hr'], params={'scope': 'all'}).json()
    assert sorted(r['emp_id'] for r in every) == ['E002', 'E900']
    assert [r['emp_id'] for r in client.get('/leave/requests', headers=users['hr'], params={'scope': 'all', 'emp_id': 'E002'}).json()] == ['E002']
    assert client.get('/leave/balances', headers=users['hr'], params={'emp_id': 'E002'}).status_code == 200


def test_leave_requires_permission(client, users):
    assert client.get('/leave/types').status_code == 401
    assert client.get('/leave/types', headers=users['customer']).status_code == 403
    assert client.post('/leave/requests', headers=users['finance'], json={'leave_type_id': 3, 'start_date': '2026-12-14', 'end_date': '2026-12-14'}).status_code == 422   # E005 ไม่มีสิทธิ์วันลา
