"""ผู้ดูแลระบบ (ปลดล็อก, Role, ปิด/เปิดบัญชี, Audit), Executive Dashboard และรายงาน CSV"""
import csv
import io

import pytest

from app.routers.reports import REPORTS, safe_cell
from conftest import TEST_PASSWORD, login_cookie


def uid(db, username):
    return db.execute("SELECT user_id FROM users WHERE username = %s", (username,)).fetchone()['user_id']


# ---------------- ผู้ดูแลระบบ ----------------
def test_unlock_locked_account(client, u3, set3):
    set3.execute("UPDATE users SET failed_login_count = 5, locked_until = now() + interval '15 minutes' WHERE username = 'dev_tester'")
    assert client.post('/auth/login', json={'username': 'dev_tester', 'password': TEST_PASSWORD}).status_code in (401, 423)
    locked = client.get('/admin/users', headers=u3['sysadmin'], params={'status': 'locked'}).json()['users']
    assert [u['username'] for u in locked] == ['dev_tester'] and locked[0]['is_locked']
    assert client.post(f"/admin/users/{uid(set3, 'dev_tester')}/unlock", headers=u3['it']).status_code == 403      # admin_user:view อย่างเดียว
    r = client.post(f"/admin/users/{uid(set3, 'dev_tester')}/unlock", headers=u3['sysadmin'])
    assert r.status_code == 200 and not r.json()['is_locked'] and r.json()['failed_login_count'] == 0
    assert client.post('/auth/login', json={'username': 'dev_tester', 'password': TEST_PASSWORD}).status_code == 200
    assert client.post(f"/admin/users/{uid(set3, 'dev_tester')}/unlock", headers=u3['sysadmin']).status_code == 409
    log = set3.execute("SELECT old_data, new_data FROM audit_logs WHERE action = 'UNLOCK'").fetchone()
    assert log['old_data']['failed_login_count'] == 5 and log['new_data']['failed_login_count'] == 0


def test_role_assignment_guards(client, u3, set3):
    dev = uid(set3, 'dev_tester')
    r = client.put(f'/admin/users/{dev}/roles', headers=u3['sysadmin'], json={'role_codes': ['EMPLOYEE', 'DEVELOPER', 'TEAM_LEADER']})
    assert r.status_code == 200 and r.json()['roles'] == ['DEVELOPER', 'EMPLOYEE', 'TEAM_LEADER']
    log = set3.execute("SELECT old_data, new_data FROM audit_logs WHERE action = 'SET_ROLES'").fetchone()
    assert log['old_data']['roles'] == ['DEVELOPER', 'EMPLOYEE'] and 'TEAM_LEADER' in log['new_data']['roles']
    assert client.put(f'/admin/users/{dev}/roles', headers=u3['sysadmin'], json={'role_codes': ['EMPLOYEE', 'SUPER_ADMIN']}).status_code == 403   # ยกระดับสิทธิ์
    assert client.put(f'/admin/users/{dev}/roles', headers=u3['admin'], json={'role_codes': ['EMPLOYEE', 'SYSTEM_ADMIN']}).status_code == 200
    assert client.put(f"/admin/users/{uid(set3, 'sysadmin_tester')}/roles", headers=u3['sysadmin'], json={'role_codes': ['SUPER_ADMIN']}).status_code == 403  # ตนเอง
    assert client.put(f"/admin/users/{uid(set3, 'admin_tester')}/roles", headers=u3['sysadmin'], json={'role_codes': ['EMPLOYEE']}).status_code == 403    # แตะ SUPER_ADMIN
    cust = uid(set3, 'cust_tester')
    assert client.put(f'/admin/users/{cust}/roles', headers=u3['sysadmin'], json={'role_codes': ['EMPLOYEE']}).status_code == 422
    assert client.put(f'/admin/users/{dev}/roles', headers=u3['admin'], json={'role_codes': ['CUSTOMER']}).status_code == 422
    assert client.put(f'/admin/users/{dev}/roles', headers=u3['sysadmin'], json={'role_codes': ['NOPE']}).status_code == 422
    assert client.put(f'/admin/users/{dev}/roles', headers=u3['sysadmin'], json={'role_codes': []}).status_code == 422
    assert client.put(f'/admin/users/{dev}/roles', headers=u3['it'], json={'role_codes': ['EMPLOYEE']}).status_code == 403


def test_deactivate_revokes_sessions(client, u3, set3):
    dev = uid(set3, 'dev_tester')
    assert client.get('/approvals/inbox', headers=u3['dev']).status_code == 200
    r = client.post(f'/admin/users/{dev}/deactivate', headers=u3['sysadmin'])
    assert r.status_code == 200 and r.json()['is_active'] is False
    assert client.get('/approvals/inbox', headers=u3['dev']).status_code == 401                    # session เดิมใช้ไม่ได้ทันที
    assert set3.execute("SELECT count(*) AS n FROM user_sessions WHERE user_id = %s AND revoked_at IS NULL", (dev,)).fetchone()['n'] == 0
    assert set3.execute("SELECT new_data FROM audit_logs WHERE action = 'DEACTIVATE'").fetchone()['new_data']['sessions_revoked'] >= 1
    assert client.post('/auth/login', json={'username': 'dev_tester', 'password': TEST_PASSWORD}).status_code == 401
    assert client.post(f'/admin/users/{dev}/deactivate', headers=u3['sysadmin']).status_code == 409
    assert client.post(f'/admin/users/{dev}/activate', headers=u3['sysadmin']).json()['is_active'] is True
    assert client.post(f"/admin/users/{uid(set3, 'disabled_tester')}/activate", headers=u3['sysadmin']).status_code == 409   # พนักงานพ้นสภาพ
    assert client.post(f"/admin/users/{uid(set3, 'sysadmin_tester')}/deactivate", headers=u3['sysadmin']).status_code == 403


def test_audit_and_login_history(client, u3, set3):
    client.post('/auth/login', json={'username': 'dev_tester', 'password': 'wrong'})
    client.post(f"/admin/users/{uid(set3, 'dev_tester')}/unlock", headers=u3['sysadmin'])
    logs = client.get('/admin/audit-logs', headers=u3['sysadmin'], params={'entity_table': 'users'}).json()
    assert [r['action'] for r in logs['rows']] == ['UNLOCK'] and logs['rows'][0]['username'] == 'sysadmin_tester'
    assert client.get('/admin/audit-logs', headers=u3['sysadmin'], params={'entity_table': "users'; DROP TABLE x"}).status_code == 422
    hist = client.get('/admin/login-history', headers=u3['sysadmin'], params={'username': 'dev_tester', 'success': 'false'}).json()
    assert hist['rows'] and all(not r['success'] for r in hist['rows']) and hist['failed_last_24h'] >= 1
    for who in ('it', 'emp', 'cust'):
        assert client.get('/admin/audit-logs', headers=u3[who]).status_code == 403
    assert client.get('/admin/users', headers=u3['emp']).status_code == 403


# ---------------- สร้างบัญชีผู้ใช้ / รีเซ็ตรหัสผ่าน ----------------
NEW_PW = 'Start#2027x'


def free_employee(client, u3) -> str:
    opts = client.get('/admin/users/options', headers=u3['sysadmin']).json()
    assert opts['employees'] and {'emp_id', 'full_name', 'dept_name'} <= set(opts['employees'][0]) and opts['customers'] and opts['roles']
    return opts['employees'][0]['emp_id']


def test_create_employee_account_then_login(client, u3, set3):
    emp = free_employee(client, u3)
    r = client.post('/admin/users', headers=u3['sysadmin'], json={'username': 'new.staff', 'password': NEW_PW, 'emp_id': emp, 'role_codes': ['EMPLOYEE', 'DEVELOPER']})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body['username'] == 'new.staff' and body['emp_id'] == emp and body['customer_id'] is None and body['roles'] == ['DEVELOPER', 'EMPLOYEE'] and body['is_active']
    row = set3.execute("SELECT password_hash FROM users WHERE username = 'new.staff'").fetchone()
    assert row['password_hash'].startswith('pbkdf2_sha256$600000$') and NEW_PW not in row['password_hash']     # hash มาตรฐานเดียวกับระบบ Login
    log = set3.execute("SELECT entity_id, new_data, old_data FROM audit_logs WHERE action = 'CREATE' AND entity_table = 'users'").fetchone()
    assert log['entity_id'] == 'new.staff' and log['new_data']['roles'] == ['DEVELOPER', 'EMPLOYEE'] and log['new_data']['emp_id'] == emp
    assert NEW_PW not in str(log) and 'password' not in log['new_data'] and 'pbkdf2' not in str(log)          # ไม่มีรหัสผ่านดิบ/hash ใน Audit Log
    login = client.post('/auth/login', json={'username': 'new.staff', 'password': NEW_PW})
    assert login.status_code == 200
    me = client.get('/auth/me', headers={'Authorization': f"Bearer {login.json()['access_token']}"}).json()
    assert me['emp_id'] == emp and set(me['roles']) == {'EMPLOYEE', 'DEVELOPER'}
    assert emp not in [e['emp_id'] for e in client.get('/admin/users/options', headers=u3['sysadmin']).json()['employees']]   # ไม่อยู่ในตัวเลือกแล้ว


def test_create_customer_account(client, u3, set3):
    r = client.post('/admin/users', headers=u3['sysadmin'], json={'username': 'cust2.buyer', 'password': NEW_PW, 'customer_id': 2, 'role_codes': ['CUSTOMER']})
    assert r.status_code == 201 and r.json()['customer_id'] == 2 and r.json()['roles'] == ['CUSTOMER']
    token = client.post('/auth/login', json={'username': 'cust2.buyer', 'password': NEW_PW}).json()['access_token']
    assert client.get('/portal/summary', headers={'Authorization': f'Bearer {token}'}).json()['company']['customer_code'] == 'C002'


def test_create_user_validation(client, u3, set3):
    emp = free_employee(client, u3)
    dev_emp = set3.execute("SELECT emp_id FROM users WHERE username = 'dev_tester'").fetchone()['emp_id']
    post = lambda **b: client.post('/admin/users', headers=u3['sysadmin'], json={'password': NEW_PW, 'role_codes': ['EMPLOYEE'], **b})   # noqa: E731
    assert post(username='dev_tester', emp_id=emp).status_code == 409                       # username ซ้ำ
    assert post(username='another.dev', emp_id=dev_emp).status_code == 409                    # พนักงานมีบัญชีอยู่แล้ว
    assert post(username='ghost', emp_id='E999').status_code == 422                           # ไม่มีพนักงานนี้
    assert post(username='both', emp_id=emp, customer_id=1).status_code == 422                # ผูกทั้งพนักงานและลูกค้า
    assert post(username='nobody').status_code == 422                                         # ไม่ผูกอะไรเลย
    assert post(username='terminated.x', emp_id='E004').status_code == 409                    # E004 มีบัญชี (disabled_tester) อยู่แล้ว
    for bad in ('Bad Name', 'ab', '../etc', "x'; DROP TABLE users;--", 'UPPER', 'กขค'):            # รูปแบบ username ไม่ปลอดภัย
        assert post(username=bad, emp_id=emp).status_code == 422, bad
    for weak in ('short1', 'abcdefgh', '12345678', ' Spaced123', 'xnew.staffx9'):              # รหัสผ่านไม่ผ่านเกณฑ์
        r = client.post('/admin/users', headers=u3['sysadmin'], json={'username': 'new.staff', 'password': weak, 'emp_id': emp, 'role_codes': ['EMPLOYEE']})
        assert r.status_code == 422, weak
    assert post(username='cust.bad', customer_id=1, role_codes=['EMPLOYEE']).status_code == 422 # บัญชีลูกค้ามีได้เฉพาะ CUSTOMER
    assert post(username='emp.bad', emp_id=emp, role_codes=['CUSTOMER']).status_code == 422
    assert post(username='emp.bad', emp_id=emp, role_codes=['NOPE']).status_code == 422
    assert post(username='emp.ok', emp_id=emp, extra='x').status_code == 422                  # ฟิลด์แปลกปลอม
    assert set3.execute("SELECT count(*) AS n FROM users WHERE username IN ('another.dev', 'ghost', 'both', 'nobody', 'new.staff', 'cust.bad', 'emp.bad')").fetchone()['n'] == 0


def test_create_user_permissions_and_csrf(client, u3, set3):
    emp = free_employee(client, u3)
    body = {'username': 'perm.check', 'password': NEW_PW, 'emp_id': emp, 'role_codes': ['EMPLOYEE']}
    for who in ('emp', 'it', 'cust', 'hr'):                                                   # สิทธิ์ไม่ถึง
        assert client.post('/admin/users', headers=u3[who], json=body).status_code == 403, who
        assert client.get('/admin/users/options', headers=u3[who]).status_code == 403, who
    assert client.post('/admin/users', json=body).status_code == 401                           # ไม่ล็อกอิน
    assert client.post('/admin/users', headers=u3['sysadmin'], json={**body, 'role_codes': ['EMPLOYEE', 'SUPER_ADMIN']}).status_code == 403   # ยกระดับสิทธิ์
    assert client.post('/admin/users', headers=u3['sysadmin'], json={**body, 'role_codes': ['SYSTEM_ADMIN']}).status_code == 403
    csrf = login_cookie(client, 'sysadmin_tester')                                             # หน้าเว็บ: cookie + CSRF
    assert client.post('/admin/users', json=body).status_code == 403
    assert client.post('/admin/users', json=body, headers={'X-CSRF-Token': 'wrong'}).status_code == 403
    assert client.post('/admin/users', json=body, headers={'X-CSRF-Token': csrf}).status_code == 201
    client.cookies.clear()
    set3.execute("""INSERT INTO employees (emp_id, full_name, position_id, dept_id, hire_date, status) VALUES ('E950', 'พนักงานใหม่ ทดสอบ', 2, 1, '2026-11-01', 'ACTIVE')""")
    r = client.post('/admin/users', headers=u3['admin'], json={**body, 'username': 'second.admin', 'emp_id': 'E950', 'role_codes': ['EMPLOYEE', 'SYSTEM_ADMIN']})
    assert r.status_code == 201 and 'SYSTEM_ADMIN' in r.json()['roles']                         # SUPER_ADMIN ให้ Role ระดับสูงได้


def test_reset_password_unlocks_and_new_password_works(client, u3, set3):
    dev = uid(set3, 'dev_tester')
    set3.execute("UPDATE users SET failed_login_count = 5, locked_until = now() + interval '15 minutes' WHERE user_id = %s", (dev,))
    assert client.get('/approvals/inbox', headers=u3['dev']).status_code == 200
    r = client.post(f'/admin/users/{dev}/reset-password', headers=u3['sysadmin'], json={'password': NEW_PW})
    assert r.status_code == 200 and not r.json()['is_locked'] and r.json()['failed_login_count'] == 0
    assert client.get('/approvals/inbox', headers=u3['dev']).status_code == 401                 # session เดิมถูกเพิกถอน
    assert client.post('/auth/login', json={'username': 'dev_tester', 'password': TEST_PASSWORD}).status_code == 401   # รหัสเดิมใช้ไม่ได้
    assert client.post('/auth/login', json={'username': 'dev_tester', 'password': NEW_PW}).status_code == 200          # รหัสใหม่ใช้ได้จริง
    log = set3.execute("SELECT old_data, new_data FROM audit_logs WHERE action = 'RESET_PASSWORD'").fetchone()
    assert log['old_data']['is_locked'] is True and log['new_data']['sessions_revoked'] >= 1
    assert NEW_PW not in str(log) and 'pbkdf2' not in str(log) and log['new_data']['password'] == 'changed'
    assert client.post(f'/admin/users/{dev}/reset-password', headers=u3['sysadmin'], json={'password': 'nodigits!'}).status_code == 422
    assert client.post(f'/admin/users/{dev}/reset-password', headers=u3['sysadmin'], json={'password': 'dev_tester99'}).status_code == 422
    assert client.post(f"/admin/users/{uid(set3, 'sysadmin_tester')}/reset-password", headers=u3['sysadmin'], json={'password': NEW_PW}).status_code == 403  # ตนเอง
    assert client.post(f"/admin/users/{uid(set3, 'admin_tester')}/reset-password", headers=u3['sysadmin'], json={'password': NEW_PW}).status_code == 403   # SUPER_ADMIN
    for who in ('it', 'emp'):
        assert client.post(f'/admin/users/{dev}/reset-password', headers=u3[who], json={'password': NEW_PW}).status_code == 403
    assert client.post('/admin/users/999999/reset-password', headers=u3['sysadmin'], json={'password': NEW_PW}).status_code == 404


def test_admin_page_create_and_reset_ui(client, u3, set3):
    import re
    login_cookie(client, 'sysadmin_tester')
    html = client.get('/app/admin').text
    for hook in ('id="open-create-user"', 'id="create-user-dialog"', 'id="create-user-form"', 'id="cu-emp"', 'id="cu-cust"', 'id="cu-username"',
                 'id="cu-password"', 'data-toggle-for="cu-password"', 'id="cu-roles"', 'id="reset-password-dialog"', 'id="rp-password"',
                 'data-toggle-for="rp-password"', 'data-super="0"', '<use href="#i-plus">'):
        assert hook in html, hook
    assert not re.search(r'\son[a-z]+=', html) and 'style="' not in html and '<script>' not in html
    for tag in re.findall(r'<input id="(?:cu|rp)-password"[^>]*>', html):
        assert ' value=' not in tag and 'autocomplete="new-password"' in tag
    login_cookie(client, 'admin_tester')
    assert 'data-super="1"' in client.get('/app/admin').text
    login_cookie(client, 'it_tester')                                                          # admin_user:view อย่างเดียว: ไม่มีปุ่มสร้าง/รีเซ็ต
    it_html = client.get('/app/admin').text
    assert 'id="open-create-user"' not in it_html and 'id="reset-password-dialog"' not in it_html and 'id="ad-users"' in it_html
    js = client.get('/static/js/admin.js').text
    assert not re.search(r'\.(innerHTML|outerHTML)\s*[+]?=|insertAdjacentHTML|document\.write|\beval\(', js)
    assert "api('/admin/users', { method: 'POST', body })" in js and '/reset-password`' in js and 'crypto.getRandomValues' in js and 'Math.random(' not in js
    # ปุ่มสร้างบัญชี: ผูกแบบ delegation, เปิด dialog ก่อนโหลดตัวเลือก, โหลดไม่สำเร็จต้องแจ้งค้างบนหน้า (ไม่เงียบหาย)
    assert "e.target.closest('#open-create-user')" in js and js.index('createDialog.showModal()') < js.index("await api('/admin/users/options')")
    assert "showError(document.getElementById('ad-page-error')" in js and 'id="ad-page-error"' in html and 'src="/static/js/admin.js?v=' in html
    assert "typeof RE.icon === 'function'" in js                                                # ไม่พังถ้าเบราว์เซอร์ถือ api.js รุ่นเก่า


# ---------------- Executive Dashboard ----------------
def test_executive_dashboard(client, u3, set3):
    inv = client.post('/finance/invoices', headers=u3['acct'], json={'customer_id': 1, 'issue_date': '2026-11-10', 'due_date': '2026-12-10', 'subtotal': '100000'}).json()
    client.post(f"/finance/invoices/{inv['invoice_id']}/issue", headers=u3['acct'])
    client.post('/inventory/movements', headers=u3['wh'], json={'item_id': 1, 'warehouse_id': 1, 'txn_type': 'RECEIVE', 'quantity': '4', 'note': 'x'})
    client.post('/assets', headers=u3['it'], json={'asset_name': 'โต๊ะ', 'asset_category_id': 2, 'purchase_price': '12000', 'purchase_date': '2026-11-30'})
    d = client.get('/dashboard/executive', headers=u3['finance'], params={'year': 2026}).json()
    assert d['monthly'][10] == {'month': 11, 'revenue': 100000, 'expense': 0, 'profit': 100000} and len(d['monthly']) == 12
    k = d['kpi']
    assert (k['revenue'], k['profit'], k['ar_outstanding'], k['employees']) == (100000, 100000, 107000, 15)     # ACTIVE: E001-3, E900, E005-6, E008-16
    assert {p['status']: p['count'] for p in d['projects']} == {'ACTIVE': 3, 'COMPLETED': 1, 'CANCELLED': 1}
    assert [p['stage'] for p in d['pipeline']] == ['PROSPECT', 'QUALIFICATION', 'PROPOSAL', 'NEGOTIATION', 'WON', 'LOST']
    assert d['inventory']['value'] == 1800 and (d['assets']['cost'], d['assets']['book_value']) == (12000, 12000)
    assert 'จำลอง' in d['disclaimer']
    for who in ('emp', 'acct', 'cust'):
        assert client.get('/dashboard/executive', headers=u3[who]).status_code == 403


# ---------------- รายงาน ----------------
@pytest.mark.parametrize('value, expected', [('=HYPERLINK("x")', "'=HYPERLINK(\"x\")"), ('+1', "'+1"), ('-2', "'-2"), ('@SUM(A1)', "'@SUM(A1)"),
                                             ('ปกติ', 'ปกติ'), (None, ''), (1500, '1500')])
def test_csv_formula_injection_guard(value, expected):
    assert safe_cell(value) == expected


def test_report_catalog_follows_module_permissions(client, u3):
    keys = {r['key'] for r in client.get('/reports', headers=u3['hr']).json()['reports']}
    assert {'employees', 'salaries', 'leave', 'attendance'} <= keys and 'payroll' not in keys and 'income_expense' not in keys
    ceo = {r['key'] for r in client.get('/reports', headers=u3['boss']).json()['reports']}
    assert {'income_expense', 'receivables', 'sales'} <= ceo
    assert client.get('/reports/payroll', headers=u3['hr']).status_code == 404
    assert client.get('/reports', headers=u3['emp']).status_code == 403
    assert client.get('/reports/nope', headers=u3['hr']).status_code == 404


def test_report_preview_filters_and_export(client, u3, set3):
    set3.execute("""UPDATE employees SET full_name = '=HYPERLINK("http://evil.test")' WHERE emp_id = 'E003'""")
    pv = client.get('/reports/employees', headers=u3['hr'], params={'dept_id': 1, 'status': 'ACTIVE'}).json()
    assert pv['count'] == len(pv['rows']) and all(r['dept_name'] == 'ฝ่ายไอที' and r['status'] == 'ACTIVE' for r in pv['rows'])
    assert client.get('/reports/employees', headers=u3['hr'], params={'status': 'NOPE'}).status_code == 422
    assert client.get('/reports/employees', headers=u3['hr'], params={'date_from': '2026-02-01', 'date_to': '2026-01-01'}).status_code == 422
    r = client.get('/reports/employees/export', headers=u3['hr'])
    assert r.status_code == 200 and r.headers['content-type'].startswith('text/csv') and 'attachment' in r.headers['content-disposition']
    assert r.content.startswith('﻿'.encode('utf-8'))
    rows = list(csv.reader(io.StringIO(r.content.decode('utf-8-sig'))))
    assert rows[0] == [label for _, label in REPORTS['employees'].columns]
    assert any(row[1] == "'=HYPERLINK(\"http://evil.test\")" for row in rows[1:])
    assert set3.execute("SELECT new_data FROM audit_logs WHERE action = 'EXPORT'").fetchone()['new_data']['rows'] == len(rows) - 1
    assert client.get('/reports/employees/export', headers=u3['it']).status_code == 403             # ไม่มี report:report


def test_every_report_query_runs(client, u3):
    """รันทุกรายงานด้วยบัญชีที่มีทุกสิทธิ์ (SUPER_ADMIN) และทุกตัวกรอง เพื่อให้แน่ใจว่า SQL ถูกต้อง"""
    for key, rep in REPORTS.items():
        params = {}
        if 'date' in rep.filters:
            params.update(date_from='2026-01-01', date_to='2026-12-31')
        if 'dept' in rep.filters:
            params['dept_id'] = 1
        if rep.statuses:
            params['status'] = rep.statuses[0]
        r = client.get(f'/reports/{key}', headers=u3['admin'], params=params)
        assert r.status_code == 200, (key, r.text)
        assert client.get(f'/reports/{key}/export', headers=u3['admin']).status_code == 200, key
