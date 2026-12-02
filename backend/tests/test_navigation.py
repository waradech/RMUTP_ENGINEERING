"""เมนูนำทางแบบจัดกลุ่ม: แสดงเฉพาะเมนูที่ Role มีสิทธิ์ ครบ 16 โมดูล และมุมมองแยกของบัญชี Customer"""
import re

import pytest

from conftest import login_cookie

NEW_PAGES = ['/app/hr', '/app/attendance', '/app/leave', '/app/approvals', '/app/payroll', '/app/payslips',
             '/app/project-work', '/app/crm', '/app/finance', '/app/expenses', '/app/dashboard', '/app/procurement', '/app/inventory',
             '/app/assets', '/app/documents', '/app/helpdesk', '/app/communications', '/app/reports', '/app/admin']


def nav_items(html: str) -> list[str]:
    nav = re.search(r'<nav .*?</nav>', html, flags=re.S).group(0)
    return [p for p in re.findall(r'href="(/app/[a-z-]+)"', nav)]


def nav_groups(html: str) -> list[str]:
    return [g.strip() for g in re.findall(r'<span class="nav-heading">([^<]+)<', html)]


@pytest.mark.parametrize('path', NEW_PAGES + ['/app/portal', '/app/portal-tickets'])
def test_new_pages_require_login(client, modules, path):
    r = client.get(path, follow_redirects=False)
    assert r.status_code == 303 and r.headers['location'] == f'/login?next={path}'


def test_employee_sees_only_permitted_menus(client, modules):
    login_cookie(client, 'emp_tester')                 # EMPLOYEE: employee:view + ลงเวลา/ลา ของตนเอง
    html = client.get('/app/employees').text
    assert nav_items(html) == ['/app/employees', '/app/hr', '/app/attendance', '/app/leave', '/app/approvals', '/app/expenses', '/app/communications', '/app/payslips']
    assert nav_groups(html) == ['แกน Mini-ERP', 'บุคคลและเวลาทำงาน', 'Workflow และเอกสาร', 'บริการและการสื่อสาร', 'เงินเดือน (จำลอง)']
    assert 'ไม่มีสิทธิ์' not in html and 'is-disabled' not in html                     # ซ่อน ไม่ใช่แสดงแบบกดไม่ได้
    assert client.get('/app/payroll').status_code == 403                                 # ซ่อนเมนูแล้ว server ยังตรวจซ้ำ
    assert client.get('/app/summary').status_code == 403


def test_payroll_officer_menus_and_pages(client, modules):
    login_cookie(client, 'payroll_tester')
    html = client.get('/app/payroll').text
    assert '/app/payroll' in nav_items(html) and '/app/summary' not in nav_items(html)
    assert 'ระบบจำลองเพื่อการศึกษา' in html and 'id="run-form"' in html and 'id="br-save"' in html
    login_cookie(client, 'finance_tester')                                              # ดู+อนุมัติ แต่สร้าง/แก้อัตราไม่ได้
    html = client.get('/app/payroll').text
    assert 'id="run-form"' not in html and 'id="br-save"' not in html


def test_super_admin_sees_every_module_and_no_placeholders(client, modules):
    login_cookie(client, 'admin_tester')
    html = client.get('/app/summary').text
    assert nav_groups(html) == ['ผู้บริหาร', 'แกน Mini-ERP', 'บุคคลและเวลาทำงาน', 'โครงการ ขาย และการเงิน', 'จัดซื้อ คลัง และทรัพย์สิน', 'Workflow และเอกสาร',
                                'บริการและการสื่อสาร', 'เงินเดือน (จำลอง)', 'รายงานและผู้ดูแลระบบ']                 # Customer Portal เฉพาะบัญชีลูกค้า
    assert 'nav-tag' not in html and 'ชุดถัดไป' not in html                                    # ไม่มีป้าย "ชุดถัดไป" แล้ว
    assert len(nav_items(html)) == 22                                                         # ทุกหน้าภายใน (ไม่รวม Portal 5 หน้า)
    assert client.get('/app/portal').status_code == 403
    for path in NEW_PAGES:
        assert 'ยังอยู่ระหว่างพัฒนา' not in client.get(path).text, path


def test_any_of_permissions_for_procurement_and_admin_pages(client, modules):
    modules.execute("""INSERT INTO role_permissions (role_id, permission_id) SELECT r.role_id, p.permission_id FROM roles r, permissions p
                       WHERE r.role_code = 'EMPLOYEE' AND p.perm_code IN ('procurement:create', 'audit:view')""")
    login_cookie(client, 'emp_tester')
    items = nav_items(client.get('/app/employees').text)
    assert '/app/procurement' in items and '/app/admin' in items                              # procurement:create / audit:view อย่างเดียวก็เปิดได้
    assert client.get('/app/procurement').status_code == 200 and client.get('/app/admin').status_code == 200
    assert client.get('/app/inventory').status_code == 403

def test_customer_account_gets_portal_only_view(client, modules):
    login_cookie(client, 'cust_tester')
    assert client.get('/', follow_redirects=False).headers['location'] == '/app/portal'
    html = client.get('/app/portal').text
    assert nav_groups(html) == ['Customer Portal']
    assert nav_items(html) == ['/app/portal', '/app/portal-projects', '/app/portal-quotations', '/app/portal-invoices', '/app/portal-tickets']
    assert 'is-customer' in html and 'Customer Portal (จำลอง)' in html
    for internal in ('/app/employees', '/app/approvals', '/app/payslips', '/app/summary'):
        r = client.get(internal, follow_redirects=False)
        assert r.status_code == 303 and r.headers['location'] == '/app/portal', internal


def test_customer_stays_in_portal_even_if_given_internal_permission(client, modules):
    """ป้องกันซ้อน: ถึง Role ลูกค้าถูกตั้งสิทธิ์ภายในผิดพลาด เมนู/หน้าภายในก็ยังไม่เปิดให้บัญชีลูกค้า"""
    modules.execute("""INSERT INTO role_permissions (role_id, permission_id) SELECT r.role_id, p.permission_id FROM roles r, permissions p
                       WHERE r.role_code = 'CUSTOMER' AND p.perm_code IN ('crm:view', 'project:view')""")
    login_cookie(client, 'cust_tester')
    assert nav_groups(client.get('/app/portal').text) == ['Customer Portal']
    for internal in ('/app/crm', '/app/projects'):
        r = client.get(internal, follow_redirects=False)
        assert r.status_code == 303 and r.headers['location'] == '/app/portal', internal


@pytest.mark.parametrize('method, path', [('GET', '/employees'), ('GET', '/approvals/inbox'), ('GET', '/payroll/my-payslips'),
                                          ('GET', '/leave/requests'), ('GET', '/attendance/today'), ('GET', '/employees/E001/history')])
def test_customer_cannot_call_internal_apis(client, users, method, path):
    assert client.request(method, path, headers=users['customer']).status_code == 403


def test_internal_user_does_not_see_customer_portal(client, modules):
    login_cookie(client, 'hr_tester')
    assert 'Customer Portal' not in nav_groups(client.get('/app/summary').text)
    assert client.get('/app/portal').status_code == 403


@pytest.mark.parametrize('path', NEW_PAGES)
def test_new_pages_render_for_permitted_user(client, modules, path):
    login_cookie(client, 'admin_tester')
    r = client.get(path)
    assert r.status_code == 200 and 'aria-current="page"' in r.text
    assert not re.search(r'(src|href)="(https?:)?//', r.text) and '<script>' not in r.text and 'style="' not in r.text


@pytest.mark.parametrize('path', ['/static/js/hr.js', '/static/js/attendance.js', '/static/js/leave.js', '/static/js/approvals.js',
                                  '/static/js/payroll.js', '/static/js/payslips.js', '/static/js/project_work.js', '/static/js/crm.js',
                                  '/static/js/finance.js', '/static/js/expenses.js'])
def test_new_scripts_are_self_contained_and_safe(client, path):
    r = client.get(path)
    code = r.text.replace("'http://www.w3.org/2000/svg'", '')       # namespace ของ SVG เป็นตัวระบุ ไม่ใช่การโหลดไฟล์ภายนอก
    assert r.status_code == 200 and not re.search(r'https?://', code)
    assert not re.search(r'\.(innerHTML|outerHTML)\s*[+]?=|insertAdjacentHTML|document\.write|\beval\(|new Function\(', r.text)
    assert 'navigator.geolocation' not in r.text                                          # GPS จำลอง ไม่ขอพิกัดจริง
