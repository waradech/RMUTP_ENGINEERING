"""ลงเวลาเข้า-ออกงาน (GPS จำลอง): สาย, OT, ห้ามซ้ำ, ขอบเขตข้อมูล"""
from datetime import datetime
from decimal import Decimal

import pytest

from app.clock import BANGKOK
from app.routers.attendance import LOCATIONS, late_minutes, ot_minutes


def at(h, m=0, s=0):
    return datetime(2026, 11, 30, h, m, s, tzinfo=BANGKOK)


def test_check_in_on_time_with_simulated_gps(client, users, clock, modules):
    clock.set(2026, 11, 30, 9, 10)                                          # ผ่อนผัน 15 นาที
    r = client.post('/attendance/check-in', headers=users['emp'], json={'location_code': 'HQ'})
    assert r.status_code == 201, r.text
    row = r.json()
    assert (row['status'], row['late_minutes'], row['source'], row['shift_name']) == ('PRESENT', 0, 'SIMULATED_GPS', 'กะปกติ 09:00-18:00')
    _, lat, lng = LOCATIONS['HQ']
    assert abs(Decimal(row['check_in_lat']) - lat) <= Decimal('0.0004') and abs(Decimal(row['check_in_lng']) - lng) <= Decimal('0.0004')
    assert row['location_label'] == 'สำนักงานใหญ่ (จำลอง)'
    log = modules.execute("SELECT new_data FROM audit_logs WHERE action = 'CHECK_IN'").fetchone()['new_data']
    assert log['status'] == 'PRESENT' and log['location'] == 'สำนักงานใหญ่ (จำลอง)'


def test_late_check_in_and_check_out_with_ot(client, users, clock):
    clock.set(2026, 11, 30, 9, 40)
    row = client.post('/attendance/check-in', headers=users['emp'], json={'location_code': 'CLIENT_SITE'}).json()
    assert (row['status'], row['late_minutes']) == ('LATE', 40)
    clock.set(2026, 11, 30, 19, 35)                                         # เลิกกะ 18:00 + 95 นาที -> OT 90
    r = client.post('/attendance/check-out', headers=users['emp'], json={'location_code': 'CLIENT_SITE'})
    assert r.status_code == 200 and r.json()['ot_minutes'] == 90 and r.json()['check_out_lat'] is not None
    today = client.get('/attendance/today', headers=users['emp']).json()
    assert today['record']['ot_minutes'] == 90 and today['simulated_gps'] is True and set(today['locations']) == set(LOCATIONS)


@pytest.mark.parametrize('h, m, expected', [(9, 15, ('PRESENT', 0)), (9, 16, ('LATE', 16)), (8, 30, ('PRESENT', 0)), (10, 5, ('LATE', 65))])
def test_late_rule_boundaries(h, m, expected):
    assert late_minutes(at(h, m), at(9), 15) == expected


@pytest.mark.parametrize('h, m, expected', [(18, 0, 0), (18, 29, 0), (18, 30, 30), (19, 29, 60), (17, 50, 0), (21, 0, 180)])
def test_ot_rule_boundaries(h, m, expected):
    assert ot_minutes(at(h, m), at(18)) == expected


def test_cannot_check_in_twice_or_check_out_wrongly(client, users, clock):
    assert client.post('/attendance/check-out', headers=users['emp'], json={}).status_code == 409          # ยังไม่เข้า
    assert client.post('/attendance/check-in', headers=users['emp'], json={}).status_code == 201
    assert client.post('/attendance/check-in', headers=users['emp'], json={}).status_code == 409
    assert client.post('/attendance/check-out', headers=users['emp'], json={}).status_code == 409          # เวลาเดียวกับเข้างาน
    clock.set(2026, 11, 30, 18, 5)
    assert client.post('/attendance/check-out', headers=users['emp'], json={}).status_code == 200
    assert client.post('/attendance/check-out', headers=users['emp'], json={}).status_code == 409


def test_cannot_check_in_on_approved_leave_day(client, users, modules):
    modules.execute("INSERT INTO attendance (emp_id, work_date, status, source) VALUES ('E002', '2026-11-30', 'LEAVE', 'MANUAL')")
    r = client.post('/attendance/check-in', headers=users['emp'], json={})
    assert r.status_code == 409 and 'วันลา' in r.json()['detail']


@pytest.mark.parametrize('body', [{'location_code': 'MOON'}, {'location_code': 'HQ', 'lat': 13.7}, {'location_code': ''}])
def test_client_cannot_send_coordinates_or_unknown_location(client, users, body):
    assert client.post('/attendance/check-in', headers=users['emp'], json=body).status_code == 422


def test_suspended_employee_cannot_check_in(client, users, modules):
    modules.execute("UPDATE employees SET status = 'SUSPENDED' WHERE emp_id = 'E002'")
    assert client.post('/attendance/check-in', headers=users['emp'], json={}).status_code == 409


def test_monthly_history_scope(client, users, modules):
    modules.execute("""INSERT INTO attendance (emp_id, work_date, shift_id, status, late_minutes, ot_minutes) VALUES
                       ('E002', '2026-11-02', 1, 'PRESENT', 0, 60), ('E002', '2026-11-03', 1, 'LATE', 20, 0), ('E001', '2026-11-02', 1, 'ABSENT', 0, 0)""")
    mine = client.get('/attendance', headers=users['emp'], params={'month': '2026-11'}).json()
    assert mine['emp_id'] == 'E002' and [r['work_date'] for r in mine['rows']] == ['2026-11-03', '2026-11-02']
    assert mine['summary'] == {'days': 2, 'present': 1, 'late': 1, 'absent': 0, 'leave': 0, 'late_minutes': 20, 'ot_minutes': 60}
    assert client.get('/attendance', headers=users['emp'], params={'emp_id': 'E001'}).status_code == 403     # ไม่มี attendance:report
    assert client.get('/attendance', headers=users['emp'], params={'all': 'true'}).status_code == 403
    everyone = client.get('/attendance', headers=users['hr'], params={'month': '2026-11', 'all': 'true'}).json()
    assert everyone['emp_id'] is None and everyone['summary']['days'] == 3
    assert client.get('/attendance', headers=users['hr'], params={'month': '2026-13'}).status_code == 422
    assert client.get('/attendance', headers=users['hr'], params={'month': "2026-11' OR 1=1"}).status_code == 422


def test_attendance_requires_login_and_employee_account(client, users):
    assert client.get('/attendance/today').status_code == 401
    assert client.post('/attendance/check-in', json={}).status_code == 401
    assert client.post('/attendance/check-in', headers=users['customer'], json={}).status_code == 403


def test_employee_shift_assignment_is_used(client, users, clock, modules):
    modules.execute("INSERT INTO employee_shifts (emp_id, shift_id, effective_date) VALUES ('E002', 2, '2026-01-01')")
    clock.set(2026, 11, 30, 8, 11)                                          # กะเช้า 08:00 ผ่อนผัน 10 นาที
    row = client.post('/attendance/check-in', headers=users['emp'], json={}).json()
    assert (row['shift_name'], row['status'], row['late_minutes']) == ('กะเช้า', 'LATE', 11)
