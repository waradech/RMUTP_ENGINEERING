"""pytest fixtures: ทดสอบกับ PostgreSQL จริง (rmutp_engineering_test) และล้างข้อมูลกลับทุกครั้ง

หลักการ
- ตั้ง APP_ENV=test ก่อน import แอป -> แอปเชื่อมต่อ DB_NAME_TEST เท่านั้น (ห้ามใช้ SQLite)
- แต่ละ test รันใน transaction ที่ ROLLBACK เสมอ (force_rollback) แอปเขียนข้อมูลผ่าน conn.transaction() ซึ่งกลายเป็น SAVEPOINT
  จึงไม่ต้อง DELETE/TRUNCATE (ตาราง employees/users/salaries ห้ามลบโดย trigger อยู่แล้ว)
- ก่อนเริ่ม: หยุดถ้าฐาน test มีข้อมูล / หลังจบ: ตรวจด้วย connection ใหม่ว่าไม่มีข้อมูลค้าง
"""
from __future__ import annotations

import os

os.environ['APP_ENV'] = 'test'

from dataclasses import replace  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import ENV_FILE, get_settings, parse_env_file  # noqa: E402
from app.db import connect, get_conn  # noqa: E402
from app.main import app  # noqa: E402
from app.security import hash_password  # noqa: E402

TEST_PASSWORD = 'Test@1234'
FAST_ITERATIONS = 1000        # hash ของผู้ใช้ทดสอบใช้รอบน้อยเพื่อความเร็ว (ทดสอบ 600,000 รอบแยกใน test_core.py)
CHECK_TABLES = ('employees', 'users', 'user_roles', 'roles', 'permissions', 'positions', 'departments', 'customers',
                'salaries', 'projects', 'project_assignments', 'user_sessions', 'login_history')


@pytest.fixture(scope='session')
def settings():
    s = get_settings()
    expected = os.environ.get('DB_NAME_TEST') or parse_env_file(ENV_FILE).get('DB_NAME_TEST')
    assert s.app_env == 'test' and s.db_name == expected, 'pytest ต้องใช้ฐาน DB_NAME_TEST เท่านั้น'
    return s


def row_counts(conn) -> dict[str, int]:
    return {t: conn.execute(f'SELECT count(*) AS n FROM {t}').fetchone()['n'] for t in CHECK_TABLES}   # ชื่อตารางเป็นค่าคงที่


@pytest.fixture(scope='session')
def db(settings):
    conn = connect(settings)
    before = row_counts(conn)
    if any(before.values()):
        pytest.exit(f'ฐาน {settings.db_name} มีข้อมูลอยู่แล้ว ไม่รันทดสอบ: { {k: v for k, v in before.items() if v} }', returncode=2)
    yield conn
    conn.close()


@pytest.fixture(scope='session', autouse=True)
def database_left_clean(settings, db):
    yield
    fresh = connect(settings)
    try:
        after = row_counts(fresh)
    finally:
        fresh.close()
    assert not any(after.values()), f'มีข้อมูลค้างในฐาน test หลังจบการทดสอบ: { {k: v for k, v in after.items() if v} }'


def load_fixture_data(conn) -> None:
    """ข้อมูลทดสอบตามสถานการณ์ในสไลด์อาจารย์ (อยู่ใน transaction ที่จะถูก ROLLBACK)"""
    x = conn.execute
    x("INSERT INTO positions (position_id, position_name, level_no) VALUES (1, 'Senior Developer', 5), (2, 'Developer', 4), (3, 'HR Manager', 8)")
    x("INSERT INTO departments (dept_id, dept_code, dept_name) VALUES (1, 'IT', 'ฝ่ายไอที'), (2, 'HR', 'ฝ่ายบุคคล')")
    x("INSERT INTO customers (customer_id, customer_code, company_name) VALUES (1, 'C001', 'ลูกค้าทดสอบ จำกัด (สมมติ)')")
    x("""INSERT INTO employees (emp_id, full_name, position_id, dept_id, hire_date, status, termination_date) VALUES
         ('E001', 'สมชาย ใจดี', 1, 1, '2020-01-01', 'ACTIVE', NULL),
         ('E002', 'สมหญิง รักงาน', 2, 1, '2021-01-01', 'ACTIVE', NULL),
         ('E003', 'สมศักดิ์ ยังไม่มีเงินเดือน', 2, 1, '2024-01-01', 'ACTIVE', NULL),
         ('E004', 'สมปอง ลาออกแล้ว', 2, 1, '2020-06-01', 'TERMINATED', '2026-06-30'),
         ('E900', 'ผู้จัดการบุคคล ทดสอบ', 3, 2, '2019-01-01', 'ACTIVE', NULL)""")
    # E001: ปรับเงินเดือน 2 ครั้ง + เงินเดือนอนาคตที่ยังไม่มีผล / E003: ไม่มีเงินเดือน
    x("""INSERT INTO salaries (emp_id, base_salary, effective_date) VALUES
         ('E001', 40000, '2023-01-01'), ('E001', 45000, '2025-01-01'), ('E001', 99999, CURRENT_DATE + 30),
         ('E002', 30000, '2024-01-01'), ('E004', 35000, '2020-06-01'), ('E900', 90000, '2019-01-01')""")
    x("""INSERT INTO projects (project_id, project_name, customer_id, project_value, status) VALUES
         ('P001', 'ระบบ ERP', 1, 1500000, 'ACTIVE'), ('P002', 'แอปมือถือ', 1, 2200000, 'ACTIVE'),
         ('P003', 'เว็บไซต์องค์กร', 1, 800000, 'COMPLETED'), ('P004', 'Data Warehouse', NULL, 500000, 'ACTIVE'),
         ('P005', 'โครงการยกเลิก', NULL, 100000, 'CANCELLED')""")
    # E001: เปิดอยู่ 2 โครงการ (รวม 100%) + ประวัติที่ปิดแล้วใน P003 (COMPLETED) และ P004 (ACTIVE แต่ปิดการมอบหมายแล้ว)
    x("""INSERT INTO project_assignments (emp_id, project_id, role, allocation_pct, assigned_date, end_date) VALUES
         ('E001', 'P001', 'Developer', 50, '2025-01-01', NULL),
         ('E001', 'P002', 'Lead', 50, '2025-02-01', NULL),
         ('E001', 'P003', 'Developer', 100, '2024-01-01', '2024-12-31'),
         ('E001', 'P004', 'Analyst', 30, '2025-01-01', '2025-06-30')""")
    x("""INSERT INTO permissions (perm_code, module, action) VALUES
         ('employee:view', 'employee', 'view'), ('employee:create', 'employee', 'create'), ('employee:update', 'employee', 'update'),
         ('salary:view', 'salary', 'view'), ('salary:create', 'salary', 'create'), ('project:create', 'project', 'create'),
         ('project:view', 'project', 'view'), ('project:update', 'project', 'update')""")
    x("INSERT INTO roles (role_code, role_name_th, role_name_en) VALUES ('HR_MANAGER', 'ผู้จัดการฝ่ายบุคคล', 'HR Manager'), ('EMPLOYEE', 'พนักงาน', 'Employee')")
    x("""INSERT INTO role_permissions (role_id, permission_id)
         SELECT r.role_id, p.permission_id FROM roles r CROSS JOIN permissions p
          WHERE r.role_code = 'HR_MANAGER' OR (r.role_code = 'EMPLOYEE' AND p.perm_code = 'employee:view')""")
    pw = hash_password(TEST_PASSWORD, iterations=FAST_ITERATIONS)
    x("""INSERT INTO users (username, password_hash, emp_id, is_active, deactivated_at) VALUES
         ('hr_tester', %(pw)s, 'E900', TRUE, NULL), ('emp_tester', %(pw)s, 'E002', TRUE, NULL),
         ('disabled_tester', %(pw)s, 'E004', FALSE, now())""", {'pw': pw})
    x("""INSERT INTO user_roles (user_id, role_id)
         SELECT u.user_id, r.role_id FROM users u JOIN roles r
           ON (u.username = 'hr_tester' AND r.role_code = 'HR_MANAGER') OR (u.username IN ('emp_tester', 'disabled_tester') AND r.role_code = 'EMPLOYEE')""")


@pytest.fixture
def conn(db):
    with db.transaction(force_rollback=True):
        load_fixture_data(db)
        yield db


@pytest.fixture
def client(conn):
    def _shared_conn():
        yield conn
    app.dependency_overrides[get_conn] = _shared_conn
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def auth_off(settings):
    """จำลอง CORE_API_REQUIRE_AUTH=false"""
    app.dependency_overrides[get_settings] = lambda: replace(settings, require_auth=False)
    yield
    app.dependency_overrides.pop(get_settings, None)


def login(client, username: str, password: str = TEST_PASSWORD) -> dict[str, str]:
    """ล็อกอินแบบ API client: คืน Bearer header และล้าง cookie ที่ Backend ตั้งให้ (กันไม่ให้ test อื่นได้สิทธิ์จาก cookie โดยไม่ตั้งใจ)"""
    r = client.post('/auth/login', json={'username': username, 'password': password})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return {'Authorization': f"Bearer {r.json()['access_token']}"}


def login_cookie(client, username: str, password: str = TEST_PASSWORD) -> str:
    """ล็อกอินแบบหน้าเว็บ: เก็บ session cookie ไว้ใน client แล้วคืน csrf_token"""
    r = client.post('/auth/login', json={'username': username, 'password': password})
    assert r.status_code == 200, r.text
    assert 'rmutp_session' in client.cookies
    return r.json()['csrf_token']


@pytest.fixture
def hr(client):
    return login(client, 'hr_tester')


# ====================== ส่วน B ชุดที่ 1: HRM / ลงเวลา / การลา / Workflow / Payroll ======================
MODULE_PERMS = ['attendance:view', 'attendance:create', 'attendance:report', 'leave:view', 'leave:create', 'leave:approve', 'leave:report',
                'payroll:view', 'payroll:create', 'payroll:update', 'payroll:approve', 'portal:view', 'crm:view',
                # ส่วน B ชุดที่ 2
                'task:view', 'task:create', 'task:update', 'task:delete', 'project:report', 'crm:create', 'crm:update', 'crm:delete',
                'finance:view', 'finance:create', 'finance:update', 'finance:approve', 'finance:report',
                # ส่วน B ชุดที่ 3
                'procurement:view', 'procurement:create', 'procurement:update', 'procurement:approve', 'procurement:report',
                'inventory:view', 'inventory:create', 'inventory:update', 'inventory:report', 'asset:view', 'asset:create', 'asset:update', 'asset:report',
                'document:view', 'document:create', 'document:update', 'document:approve', 'helpdesk:view', 'helpdesk:create', 'helpdesk:update', 'helpdesk:report',
                'announcement:view', 'announcement:create', 'report:view', 'report:report', 'dashboard:view', 'dashboard:report', 'admin_user:view', 'admin_user:create',
                'admin_user:update', 'admin_role:view', 'admin_role:update', 'audit:view', 'employee:report', 'payroll:report', 'crm:report', 'portal:create']
MODULE_ROLE_PERMS = {
    'HR_MANAGER': ['attendance:view', 'attendance:create', 'attendance:report', 'leave:view', 'leave:create', 'leave:approve', 'leave:report'],
    'EMPLOYEE': ['attendance:view', 'attendance:create', 'leave:view', 'leave:create'],
    'TEAM_LEADER': ['leave:approve', 'employee:view'],
    'PAYROLL_OFFICER': ['payroll:view', 'payroll:create', 'payroll:update', 'employee:view'],
    'FINANCE_MANAGER': ['payroll:view', 'payroll:approve'],
    'CUSTOMER': ['portal:view'],
}


def load_module_data(conn) -> None:
    """ข้อมูลทดสอบของโมดูลเสริม (อยู่ใน transaction เดียวกับ load_fixture_data จึงถูก ROLLBACK)"""
    x = conn.execute
    x("INSERT INTO permissions (perm_code, module, action) SELECT c, split_part(c, ':', 1), split_part(c, ':', 2) FROM unnest(%s::text[]) AS c", (MODULE_PERMS,))
    x("""INSERT INTO roles (role_code, role_name_th, role_name_en) VALUES ('TEAM_LEADER', 'หัวหน้าทีม', 'Team Leader'),
         ('PAYROLL_OFFICER', 'เจ้าหน้าที่เงินเดือน', 'Payroll Officer'), ('FINANCE_MANAGER', 'ผู้จัดการการเงิน', 'Finance Manager'),
         ('SUPER_ADMIN', 'ผู้ดูแลระบบสูงสุด', 'Super Admin'), ('CUSTOMER', 'ลูกค้า', 'Customer')""")
    for role, perms in MODULE_ROLE_PERMS.items():
        x("""INSERT INTO role_permissions (role_id, permission_id) SELECT r.role_id, p.permission_id FROM roles r, permissions p
              WHERE r.role_code = %s AND p.perm_code = ANY(%s) ON CONFLICT DO NOTHING""", (role, perms))
    x("""INSERT INTO role_permissions (role_id, permission_id) SELECT r.role_id, p.permission_id FROM roles r, permissions p
          WHERE r.role_code = 'SUPER_ADMIN'""")
    # E001 = หัวหน้าของ E002/E003, E005 = การเงิน, E006 = ผู้ดูแลระบบ, E007 = พักงาน (มีเงินเดือนแต่ไม่ถูกคำนวณ)
    x("""INSERT INTO employees (emp_id, full_name, position_id, dept_id, hire_date, status) VALUES
         ('E005', 'การเงิน ทดสอบ', 2, 2, '2020-01-01', 'ACTIVE'), ('E006', 'แอดมิน ทดสอบ', 2, 1, '2020-01-01', 'ACTIVE'),
         ('E007', 'พักงาน ทดสอบ', 2, 1, '2020-01-01', 'SUSPENDED')""")
    x("UPDATE employees SET supervisor_emp_id = 'E001' WHERE emp_id IN ('E002', 'E003')")
    x("INSERT INTO salaries (emp_id, base_salary, effective_date) VALUES ('E007', 25000, '2020-01-01')")
    pw = hash_password(TEST_PASSWORD, iterations=FAST_ITERATIONS)
    x("""INSERT INTO users (username, password_hash, emp_id) VALUES ('boss_tester', %(pw)s, 'E001'), ('payroll_tester', %(pw)s, 'E003'),
         ('finance_tester', %(pw)s, 'E005'), ('admin_tester', %(pw)s, 'E006')""", {'pw': pw})
    x("INSERT INTO users (username, password_hash, customer_id) VALUES ('cust_tester', %s, 1)", (pw,))
    x("""INSERT INTO user_roles (user_id, role_id) SELECT u.user_id, r.role_id FROM users u JOIN roles r ON (u.username, r.role_code) IN (
           ('boss_tester', 'EMPLOYEE'), ('boss_tester', 'TEAM_LEADER'), ('payroll_tester', 'EMPLOYEE'), ('payroll_tester', 'PAYROLL_OFFICER'),
           ('finance_tester', 'EMPLOYEE'), ('finance_tester', 'FINANCE_MANAGER'), ('admin_tester', 'EMPLOYEE'), ('admin_tester', 'SUPER_ADMIN'),
           ('cust_tester', 'CUSTOMER'), ('hr_tester', 'EMPLOYEE'))""")
    x("""INSERT INTO approval_workflows (workflow_id, workflow_code, workflow_name) VALUES
         (1, 'LEAVE', 'อนุมัติการลา'), (5, 'EXPENSE', 'อนุมัติค่าใช้จ่าย')""")
    x("""INSERT INTO approval_workflow_steps (workflow_id, step_order, step_name, approver_type, approver_role_id)
         SELECT w, s, n, t, (SELECT role_id FROM roles WHERE role_code = rc) FROM (VALUES
           (1, 1, 'หัวหน้างานอนุมัติ', 'SUPERVISOR', NULL), (1, 2, 'ฝ่ายบุคคลตรวจสอบ', 'ROLE', 'HR_MANAGER'),
           (5, 1, 'หัวหน้างานรับรอง', 'SUPERVISOR', NULL), (5, 2, 'ผู้จัดการการเงินอนุมัติ', 'ROLE', 'FINANCE_MANAGER')) AS v(w, s, n, t, rc)""")
    x("""INSERT INTO leave_types (leave_type_id, leave_code, name_th, default_days_per_year) VALUES
         (1, 'SICK', 'ลาป่วย', 30), (2, 'PERSONAL', 'ลากิจ', 3), (3, 'ANNUAL', 'ลาพักร้อน', 6), (4, 'MATERNITY', 'ลาคลอด', 98), (6, 'OTHER', 'ลาประเภทอื่น', 0)""")
    x("""INSERT INTO leave_balances (emp_id, leave_type_id, year_no, entitled_days)
         SELECT e, t, y, d FROM (VALUES (1, 30), (2, 3), (3, 6), (4, 98)) AS b(t, d), unnest(ARRAY['E002', 'E900']) AS e, unnest(ARRAY[2026, 2027]) AS y""")
    x("""INSERT INTO holidays (holiday_date, holiday_name) VALUES ('2026-12-07', 'ชดเชยวันพ่อ'), ('2026-12-10', 'วันรัฐธรรมนูญ'), ('2026-12-31', 'วันสิ้นปี')""")
    x("INSERT INTO shifts (shift_id, shift_name, start_time, end_time, late_grace_min) VALUES (1, 'กะปกติ 09:00-18:00', '09:00', '18:00', 15), (2, 'กะเช้า', '08:00', '17:00', 10)")
    x("""INSERT INTO payroll_settings (setting_key, value_type, rate_value, amount_value) VALUES
         ('sso_rate_pct', 'RATE', 5, NULL), ('sso_employer_rate_pct', 'RATE', 5, NULL), ('sso_wage_floor', 'AMOUNT', NULL, 1650),
         ('sso_wage_cap', 'AMOUNT', NULL, 15000), ('sso_monthly_cap', 'AMOUNT', NULL, 750), ('ot_multiplier', 'RATE', 1.5, NULL),
         ('ot_holiday_multiplier', 'RATE', 3, NULL), ('work_hours_per_month', 'RATE', 240, NULL), ('personal_allowance', 'AMOUNT', NULL, 60000),
         ('expense_deduction_pct', 'RATE', 50, NULL), ('expense_deduction_cap', 'AMOUNT', NULL, 100000)""")
    x("""INSERT INTO payroll_tax_brackets (min_income, max_income, rate_pct) VALUES (0, 150000, 0), (150000, 300000, 5), (300000, 500000, 10),
         (500000, 750000, 15), (750000, 1000000, 20), (1000000, 2000000, 25), (2000000, 5000000, 30), (5000000, NULL, 35)""")


SET2_ROLE_PERMS = {
    'PROJECT_MANAGER': ['project:view', 'project:create', 'project:update', 'project:report', 'task:view', 'task:create', 'task:update', 'task:delete', 'employee:view'],
    'DEVELOPER': ['project:view', 'task:view', 'task:update'],
    'SALES_MANAGER': ['crm:view', 'crm:create', 'crm:update', 'crm:delete', 'project:view'],
    'SALES_STAFF': ['crm:view', 'crm:create', 'crm:update'],
    'ACCOUNTANT': ['finance:view', 'finance:create', 'finance:update', 'finance:report', 'crm:view'],
    'FINANCE_MANAGER': ['finance:view', 'finance:create', 'finance:update', 'finance:approve', 'finance:report', 'crm:view'],
    'CEO': ['finance:view', 'finance:approve', 'crm:view', 'project:view'],
}


def load_set2_data(conn) -> None:
    """ข้อมูลทดสอบส่วน B ชุดที่ 2: งานในโครงการ CRM บัญชี (ต่อจาก load_module_data ใน transaction เดียวกัน)"""
    x = conn.execute
    x("""INSERT INTO roles (role_code, role_name_th, role_name_en) VALUES ('PROJECT_MANAGER', 'ผู้จัดการโครงการ', 'Project Manager'),
         ('DEVELOPER', 'นักพัฒนา', 'Developer'), ('SALES_MANAGER', 'ผู้จัดการฝ่ายขาย', 'Sales Manager'), ('SALES_STAFF', 'พนักงานขาย', 'Sales Staff'),
         ('ACCOUNTANT', 'นักบัญชี', 'Accountant'), ('CEO', 'ประธานเจ้าหน้าที่บริหาร', 'CEO')""")
    for role, perms in SET2_ROLE_PERMS.items():
        x("""INSERT INTO role_permissions (role_id, permission_id) SELECT r.role_id, p.permission_id FROM roles r, permissions p
              WHERE r.role_code = %s AND p.perm_code = ANY(%s) ON CONFLICT DO NOTHING""", (role, perms))
    x("""INSERT INTO employees (emp_id, full_name, position_id, dept_id, hire_date, status, supervisor_emp_id) VALUES
         ('E008', 'นักพัฒนา ทดสอบ', 2, 1, '2022-01-01', 'ACTIVE', 'E009'), ('E009', 'ผู้จัดการโครงการ ทดสอบ', 1, 1, '2019-01-01', 'ACTIVE', 'E001'),
         ('E010', 'ผู้จัดการขาย ทดสอบ', 1, 1, '2019-01-01', 'ACTIVE', 'E001'), ('E011', 'พนักงานขาย ทดสอบ', 2, 1, '2023-01-01', 'ACTIVE', 'E010'),
         ('E012', 'นักบัญชี ทดสอบ', 2, 2, '2021-01-01', 'ACTIVE', 'E005')""")
    pw = hash_password(TEST_PASSWORD, iterations=FAST_ITERATIONS)
    x("""INSERT INTO users (username, password_hash, emp_id) VALUES ('dev_tester', %(pw)s, 'E008'), ('pm_tester', %(pw)s, 'E009'),
         ('salesmgr_tester', %(pw)s, 'E010'), ('sales_tester', %(pw)s, 'E011'), ('acct_tester', %(pw)s, 'E012')""", {'pw': pw})
    x("""INSERT INTO user_roles (user_id, role_id) SELECT u.user_id, r.role_id FROM users u JOIN roles r ON (u.username, r.role_code) IN (
           ('dev_tester', 'EMPLOYEE'), ('dev_tester', 'DEVELOPER'), ('pm_tester', 'EMPLOYEE'), ('pm_tester', 'PROJECT_MANAGER'),
           ('salesmgr_tester', 'EMPLOYEE'), ('salesmgr_tester', 'SALES_MANAGER'), ('sales_tester', 'EMPLOYEE'), ('sales_tester', 'SALES_STAFF'),
           ('acct_tester', 'EMPLOYEE'), ('acct_tester', 'ACCOUNTANT'), ('boss_tester', 'CEO'))""")
    # สมาชิกโครงการ: E008 อยู่ใน P001 ตั้งแต่ 1 พ.ย. 2026 และเคยอยู่ P004 ช่วงต้นปี 2025 (ปิดแล้ว), E009 = PM ของ P001
    x("""INSERT INTO project_assignments (emp_id, project_id, role, allocation_pct, assigned_date, end_date) VALUES
         ('E008', 'P001', 'Developer', 50, '2026-11-01', NULL), ('E008', 'P004', 'Developer', 30, '2025-01-01', '2025-06-30'),
         ('E009', 'P001', 'Project Manager', 20, '2026-01-01', NULL)""")
    x("UPDATE projects SET manager_emp_id = 'E009', start_date = '2026-01-01', end_date = '2026-12-31' WHERE project_id = 'P001'")
    x("""INSERT INTO approval_workflows (workflow_id, workflow_code, workflow_name) VALUES (6, 'QUOTATION', 'อนุมัติใบเสนอราคา'), (7, 'PAYMENT', 'อนุมัติใบสำคัญจ่าย')""")
    x("""INSERT INTO approval_workflow_steps (workflow_id, step_order, step_name, approver_type, approver_role_id)
         SELECT w, s, n, 'ROLE', (SELECT role_id FROM roles WHERE role_code = rc) FROM (VALUES
           (6, 1, 'ผู้จัดการฝ่ายขายอนุมัติ', 'SALES_MANAGER'), (7, 1, 'ผู้จัดการการเงินตรวจสอบ', 'FINANCE_MANAGER'), (7, 2, 'ผู้บริหารอนุมัติจ่าย', 'CEO')) AS v(w, s, n, rc)""")
    x("INSERT INTO payroll_settings (setting_key, value_type, rate_value) VALUES ('vat_rate_pct', 'RATE', 7)")
    x("""INSERT INTO accounts (account_id, account_code, account_name, account_type, parent_account_id, is_postable) VALUES
         (1000, '1000', 'สินทรัพย์', 'ASSET', NULL, FALSE), (2000, '2000', 'หนี้สิน', 'LIABILITY', NULL, FALSE), (3000, '3000', 'ส่วนของเจ้าของ', 'EQUITY', NULL, FALSE),
         (4000, '4000', 'รายได้', 'REVENUE', NULL, FALSE), (5000, '5000', 'ค่าใช้จ่าย', 'EXPENSE', NULL, FALSE)""")
    x("""INSERT INTO accounts (account_id, account_code, account_name, account_type, parent_account_id, is_postable) VALUES
         (1100, '1100', 'เงินสด', 'ASSET', 1000, TRUE), (1110, '1110', 'เงินฝากธนาคาร', 'ASSET', 1000, TRUE), (1200, '1200', 'ลูกหนี้การค้า', 'ASSET', 1000, TRUE),
         (2100, '2100', 'เจ้าหนี้การค้า', 'LIABILITY', 2000, TRUE), (2200, '2200', 'ภาษีขาย', 'LIABILITY', 2000, TRUE), (3100, '3100', 'ทุน', 'EQUITY', 3000, TRUE),
         (4100, '4100', 'รายได้ค่าพัฒนาซอฟต์แวร์', 'REVENUE', 4000, TRUE), (4200, '4200', 'รายได้ค่าบริการ', 'REVENUE', 4000, TRUE),
         (4900, '4900', 'รายได้อื่น', 'REVENUE', 4000, TRUE), (5100, '5100', 'เงินเดือน', 'EXPENSE', 5000, TRUE), (5400, '5400', 'ค่าซอฟต์แวร์', 'EXPENSE', 5000, TRUE),
         (5500, '5500', 'ค่าเดินทาง', 'EXPENSE', 5000, TRUE), (5700, '5700', 'ต้นทุนโครงการ', 'EXPENSE', 5000, TRUE)""")
    x("""INSERT INTO fiscal_years (year_no, start_date, end_date, is_current, is_closed) VALUES
         (2025, '2025-01-01', '2025-12-31', FALSE, TRUE), (2026, '2026-01-01', '2026-12-31', TRUE, FALSE), (2027, '2027-01-01', '2027-12-31', FALSE, FALSE)""")
    x("""INSERT INTO suppliers (supplier_id, supplier_code, supplier_name) VALUES (1, 'S001', 'ผู้ขายทดสอบ หนึ่ง (สมมติ)'), (2, 'S002', 'ผู้ขายทดสอบ สอง (สมมติ)')""")
    x("""INSERT INTO purchase_orders (po_id, po_no, supplier_id, order_date, status) VALUES (1, 'PO-T001', 1, '2026-11-01', 'APPROVED')""")
    x("""INSERT INTO services_catalog (service_id, service_code, service_name, unit_name, unit_price) VALUES
         (1, 'SV01', 'พัฒนาเว็บแอปพลิเคชัน', 'man-day', 12000), (2, 'SV02', 'ทดสอบระบบ', 'man-day', 8333)""")
    x("INSERT INTO customers (customer_id, customer_code, company_name, status) VALUES (2, 'C002', 'ลูกค้ารายที่สอง จำกัด (สมมติ)', 'ACTIVE')")


@pytest.fixture
def set2(modules):
    load_set2_data(modules)
    return modules


@pytest.fixture
def u2(client, set2):
    """Bearer header ของผู้ใช้ทดสอบชุดที่ 2"""
    names = {'dev': 'dev_tester', 'pm': 'pm_tester', 'salesmgr': 'salesmgr_tester', 'sales': 'sales_tester', 'acct': 'acct_tester',
             'finance': 'finance_tester', 'ceo': 'boss_tester', 'emp': 'emp_tester', 'admin': 'admin_tester', 'customer': 'cust_tester'}
    return {k: login(client, v) for k, v in names.items()}


SET3_ROLE_PERMS = {
    'PROCUREMENT_OFFICER': ['procurement:view', 'procurement:create', 'procurement:update', 'procurement:report', 'inventory:view'],
    'WAREHOUSE_OFFICER': ['inventory:view', 'inventory:create', 'inventory:update', 'inventory:report', 'procurement:view'],
    'IT_SUPPORT': ['helpdesk:view', 'helpdesk:create', 'helpdesk:update', 'helpdesk:report', 'asset:view', 'asset:create', 'asset:update', 'asset:report', 'admin_user:view'],
    'SYSTEM_ADMIN': ['admin_user:view', 'admin_user:create', 'admin_user:update', 'admin_role:view', 'admin_role:update', 'audit:view', 'announcement:view', 'announcement:create'],
    'FINANCE_MANAGER': ['procurement:view', 'procurement:approve', 'dashboard:report', 'asset:view'],
    'CEO': ['dashboard:report', 'report:view', 'report:report', 'finance:report', 'procurement:view', 'crm:report'],
    'HR_MANAGER': ['announcement:view', 'announcement:create', 'report:view', 'report:report', 'employee:report', 'leave:report'],
    'TEAM_LEADER': ['procurement:create'],
    'CUSTOMER': ['portal:create'],
    'EMPLOYEE': ['document:view', 'document:create', 'helpdesk:view', 'helpdesk:create', 'announcement:view'],
    'PROJECT_MANAGER': ['document:view', 'document:create', 'document:update', 'document:approve'],
}


def load_set3_data(conn) -> None:
    """ข้อมูลทดสอบส่วน B ชุดที่ 3 (ต่อจาก load_set2_data ใน transaction เดียวกัน)"""
    x = conn.execute
    x("""INSERT INTO roles (role_code, role_name_th, role_name_en) VALUES ('PROCUREMENT_OFFICER', 'เจ้าหน้าที่จัดซื้อ', 'Procurement Officer'),
         ('WAREHOUSE_OFFICER', 'เจ้าหน้าที่คลัง', 'Warehouse Officer'), ('IT_SUPPORT', 'ไอทีซัพพอร์ต', 'IT Support'), ('SYSTEM_ADMIN', 'ผู้ดูแลระบบ', 'System Admin')""")
    for role, perms in SET3_ROLE_PERMS.items():
        x("""INSERT INTO role_permissions (role_id, permission_id) SELECT r.role_id, p.permission_id FROM roles r, permissions p
              WHERE r.role_code = %s AND p.perm_code = ANY(%s) ON CONFLICT DO NOTHING""", (role, perms))
    x("""INSERT INTO employees (emp_id, full_name, position_id, dept_id, hire_date, status, supervisor_emp_id) VALUES
         ('E013', 'จัดซื้อ ทดสอบ', 2, 2, '2021-01-01', 'ACTIVE', 'E001'), ('E014', 'คลังสินค้า ทดสอบ', 2, 2, '2021-01-01', 'ACTIVE', 'E013'),
         ('E015', 'ไอที ทดสอบ', 2, 1, '2021-01-01', 'ACTIVE', 'E001'), ('E016', 'ผู้ดูแลระบบ ทดสอบ', 2, 1, '2021-01-01', 'ACTIVE', 'E001')""")
    pw = hash_password(TEST_PASSWORD, iterations=FAST_ITERATIONS)
    x("""INSERT INTO users (username, password_hash, emp_id) VALUES ('proc_tester', %(pw)s, 'E013'), ('wh_tester', %(pw)s, 'E014'),
         ('it_tester', %(pw)s, 'E015'), ('sysadmin_tester', %(pw)s, 'E016')""", {'pw': pw})
    x("INSERT INTO users (username, password_hash, customer_id) VALUES ('cust2_tester', %s, 2), ('cust1b_tester', %s, 1)", (pw, pw))
    x("""INSERT INTO user_roles (user_id, role_id) SELECT u.user_id, r.role_id FROM users u JOIN roles r ON (u.username, r.role_code) IN (
           ('proc_tester', 'EMPLOYEE'), ('proc_tester', 'PROCUREMENT_OFFICER'), ('wh_tester', 'EMPLOYEE'), ('wh_tester', 'WAREHOUSE_OFFICER'),
           ('it_tester', 'EMPLOYEE'), ('it_tester', 'IT_SUPPORT'), ('sysadmin_tester', 'EMPLOYEE'), ('sysadmin_tester', 'SYSTEM_ADMIN'),
           ('cust2_tester', 'CUSTOMER'), ('cust1b_tester', 'CUSTOMER'))""")
    x("""INSERT INTO approval_workflows (workflow_id, workflow_code, workflow_name) VALUES (2, 'PURCHASE_REQ', 'อนุมัติใบขอซื้อ'),
         (3, 'PURCHASE_ORDER', 'อนุมัติใบสั่งซื้อ'), (4, 'DOCUMENT', 'อนุมัติเอกสาร')""")
    x("""INSERT INTO approval_workflow_steps (workflow_id, step_order, step_name, approver_type, approver_role_id)
         SELECT w, s, n, t, (SELECT role_id FROM roles WHERE role_code = rc) FROM (VALUES
           (2, 1, 'หัวหน้างานอนุมัติ', 'SUPERVISOR', NULL), (2, 2, 'ฝ่ายจัดซื้อรับเรื่อง', 'ROLE', 'PROCUREMENT_OFFICER'),
           (3, 1, 'ผู้จัดการการเงินอนุมัติ', 'ROLE', 'FINANCE_MANAGER'), (4, 1, 'หัวหน้างานอนุมัติ', 'SUPERVISOR', NULL)) AS v(w, s, n, t, rc)""")
    x("INSERT INTO item_categories (category_id, category_name) VALUES (1, 'อุปกรณ์คอมพิวเตอร์'), (2, 'วัสดุสำนักงาน')")
    x("INSERT INTO units (unit_id, unit_name) VALUES (1, 'ชิ้น'), (2, 'รีม')")
    x("""INSERT INTO inventory_items (item_id, item_code, item_name, category_id, unit_id, reorder_level, unit_cost) VALUES
         (1, 'IT-MOU-01', 'เมาส์ไร้สาย', 1, 1, 5, 450), (2, 'OF-A4-80', 'กระดาษ A4', 2, 2, 10, 125)""")
    x("INSERT INTO warehouses (warehouse_id, warehouse_code, warehouse_name) VALUES (1, 'WH01', 'คลังสำนักงานใหญ่'), (2, 'WH02', 'ห้องเก็บอุปกรณ์ไอที')")
    x("INSERT INTO asset_categories (asset_category_id, category_name, default_useful_life_years) VALUES (1, 'คอมพิวเตอร์โน้ตบุ๊ก', 3), (2, 'เฟอร์นิเจอร์', 10)")
    x("INSERT INTO document_categories (category_id, category_name) VALUES (1, 'นโยบายบริษัท'), (2, 'เอกสารโครงการ')")


@pytest.fixture
def set3(set2):
    load_set3_data(set2)
    return set2


@pytest.fixture
def u3(client, set3):
    """Bearer header ของผู้ใช้ทดสอบชุดที่ 3 (รวมผู้ใช้ชุดที่ 1-2)"""
    names = {'proc': 'proc_tester', 'wh': 'wh_tester', 'it': 'it_tester', 'sysadmin': 'sysadmin_tester', 'cust': 'cust_tester', 'cust1b': 'cust1b_tester',
             'cust2': 'cust2_tester', 'emp': 'emp_tester', 'boss': 'boss_tester', 'finance': 'finance_tester', 'hr': 'hr_tester', 'admin': 'admin_tester',
             'pm': 'pm_tester', 'dev': 'dev_tester', 'sales': 'sales_tester', 'salesmgr': 'salesmgr_tester', 'acct': 'acct_tester'}
    return {k: login(client, v) for k, v in names.items()}


class Clock:
    """เวลาปัจจุบันจำลองของแอป (แทน app.clock.get_now)"""
    def __init__(self):
        from app.clock import BANGKOK
        from datetime import datetime
        self.now = datetime(2026, 11, 30, 9, 0, tzinfo=BANGKOK)

    def set(self, y, mo, d, h=9, mi=0, s=0):
        from app.clock import BANGKOK
        from datetime import datetime
        self.now = datetime(y, mo, d, h, mi, s, tzinfo=BANGKOK)


@pytest.fixture
def clock():
    from app.clock import get_now
    c = Clock()
    app.dependency_overrides[get_now] = lambda: c.now
    yield c
    app.dependency_overrides.pop(get_now, None)


@pytest.fixture
def modules(conn, clock):
    load_module_data(conn)
    return conn


@pytest.fixture
def users(client, modules):
    """Bearer header ของผู้ใช้ทดสอบโมดูลเสริม"""
    return {name: login(client, u) for name, u in (('emp', 'emp_tester'), ('boss', 'boss_tester'), ('hr', 'hr_tester'), ('payroll', 'payroll_tester'),
                                                   ('finance', 'finance_tester'), ('admin', 'admin_tester'), ('customer', 'cust_tester'))}


@pytest.fixture
def employee_user(client):
    return login(client, 'emp_tester')
