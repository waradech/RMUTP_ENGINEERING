"""RMUTP ENGINEERING | scripts/gen_demo_data.py: ????? sql/demo_data.sql (????????????? 55 ??????? + ???????????)
??????????????????? ?????????????????????
??????? (?????????????????????????):  python scripts/gen_demo_data.py
???????: ??????????? password_hash ????????? (salt ????????) ????????????????????????
          ??????? demo_data.sql ??????????? ????????????????????
scripts/gen_demo_modules.py import ???????????????? (EMP, PROJECTS, ASSIGN, salary_rows ???) ??????????? demo_data.sql ???
"""
import os as _os; _os.chdir(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))
import base64, hashlib, os, sys
from collections import defaultdict
from datetime import date

OUT = 'sql/demo_data.sql'
DEMO_PASSWORD = 'Demo@2026'          # demo-only password shared by every demo account (documented in header/README)
ITER = 600_000
RAISE_DATES = [(date(2025, 1, 1), date(2024, 6, 30)), (date(2026, 1, 1), date(2025, 6, 30))]  # (raise date, hired on/before)

def q(s):
    return "NULL" if s is None else "'" + str(s).replace("'", "''") + "'"

def pw_hash(pw):
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac('sha256', pw.encode('utf-8'), salt, ITER)
    return f"pbkdf2_sha256${ITER}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"

DEPARTMENTS = [  # id, code, th, en, head
    (1, 'EXEC', 'สำนักงานผู้บริหาร', 'Executive Office', 'E001'),
    (2, 'HR', 'ฝ่ายทรัพยากรบุคคล', 'Human Resources', 'E002'),
    (3, 'FIN', 'ฝ่ายบัญชีและการเงิน', 'Accounting & Finance', 'E007'),
    (4, 'SALES', 'ฝ่ายขายและลูกค้าสัมพันธ์', 'Sales & CRM', 'E011'),
    (5, 'PMO', 'ฝ่ายบริหารโครงการ', 'Project Management Office', 'E016'),
    (6, 'DEV', 'ฝ่ายพัฒนาซอฟต์แวร์', 'Software Development', 'E020'),
    (7, 'QA', 'ฝ่ายทดสอบและประกันคุณภาพ', 'Quality Assurance', 'E040'),
    (8, 'ITS', 'ฝ่ายไอทีซัพพอร์ต', 'IT Support', 'E045'),
    (9, 'PROC', 'ฝ่ายจัดซื้อและคลังสินค้า', 'Procurement & Warehouse', 'E050'),
]
POSITIONS = [  # id, name, level, base salary (current, baht)
    (1, 'Chief Executive Officer', 10, 250000), (2, 'HR Manager', 8, 95000), (3, 'HR Officer', 4, 32000),
    (4, 'Payroll Officer', 4, 35000), (5, 'Finance Manager', 8, 100000), (6, 'Accountant', 4, 33000),
    (7, 'Sales Manager', 8, 98000), (8, 'Sales Executive', 4, 30000), (9, 'Project Manager', 7, 85000),
    (10, 'Engineering Manager', 8, 140000), (11, 'Team Lead', 6, 95000), (12, 'Senior Developer', 5, 75000),
    (13, 'Developer', 4, 48000), (14, 'Junior Developer', 3, 30000), (15, 'QA Lead', 6, 80000),
    (16, 'QA Engineer', 4, 40000), (17, 'IT Support Lead', 6, 70000), (18, 'IT Support Engineer', 4, 32000),
    (19, 'System Administrator', 5, 60000), (20, 'Procurement Officer', 4, 33000), (21, 'Warehouse Officer', 3, 22000),
    (22, 'Administrative Officer', 3, 18000), (23, 'Intern', 1, 12000),
]
POS = {p[0]: p for p in POSITIONS}
ROLE_BY_POSITION = {
    1: ['CEO'], 2: ['HR_MANAGER'], 3: ['HR_STAFF'], 4: ['PAYROLL_OFFICER'], 5: ['FINANCE_MANAGER'], 6: ['ACCOUNTANT'],
    7: ['SALES_MANAGER'], 8: ['SALES_STAFF'], 9: ['PROJECT_MANAGER'], 10: ['TEAM_LEADER'], 11: ['TEAM_LEADER', 'DEVELOPER'],
    12: ['DEVELOPER'], 13: ['DEVELOPER'], 14: ['DEVELOPER'], 15: ['QA_TESTER', 'TEAM_LEADER'], 16: ['QA_TESTER'],
    17: ['IT_SUPPORT'], 18: ['IT_SUPPORT'], 19: ['IT_SUPPORT'], 20: ['PROCUREMENT_OFFICER'], 21: ['WAREHOUSE_OFFICER'],
    22: [], 23: [],
}
EXTRA_ROLES = {'E048': ['SYSTEM_ADMIN'], 'E049': ['SUPER_ADMIN']}
DEMO_USERNAMES = {  # ตัวแทนของแต่ละ Role สำหรับ README
    'E049': 'superadmin', 'E048': 'sysadmin', 'E001': 'ceo', 'E002': 'hr.manager', 'E003': 'hr.staff', 'E005': 'payroll',
    'E007': 'finance.manager', 'E008': 'accountant', 'E011': 'sales.manager', 'E012': 'sales', 'E016': 'pm',
    'E021': 'teamlead', 'E023': 'developer', 'E041': 'qa', 'E050': 'procurement', 'E052': 'warehouse',
    'E046': 'itsupport', 'E054': 'employee',
}

# emp_id, name, position, dept, supervisor, hire, type, status, termination
E = [
    ('E001', 'ธนากร ศรีวัฒนกุล', 1, 1, None, '2018-03-01'),
    ('E002', 'พิมพ์ชนก อินทรสุวรรณ', 2, 2, 'E001', '2019-01-15'),
    ('E003', 'ศิริพร ทองดี', 3, 2, 'E002', '2021-06-01'),
    ('E004', 'ณัฐวุฒิ แก้วมณี', 3, 2, 'E002', '2023-02-01'),
    ('E005', 'กมลวรรณ สุขเจริญ', 4, 2, 'E002', '2020-04-01'),
    ('E006', 'อรุณี พรหมมา', 4, 2, 'E002', '2024-07-01'),
    ('E007', 'วีระพงษ์ จันทร์เพ็ญ', 5, 3, 'E001', '2019-05-01'),
    ('E008', 'สุภาวดี รุ่งเรือง', 6, 3, 'E007', '2020-09-01'),
    ('E009', 'ปิยะพงษ์ ศรีสมบูรณ์', 6, 3, 'E007', '2022-01-10'),
    ('E010', 'จิราพร มีสุข', 6, 3, 'E007', '2025-03-03'),
    ('E011', 'ชัยวัฒน์ บุญมา', 7, 4, 'E001', '2019-08-01'),
    ('E012', 'นภัสสร วิเศษศักดิ์', 8, 4, 'E011', '2021-02-01'),
    ('E013', 'ธีรวัฒน์ สายทอง', 8, 4, 'E011', '2022-05-16'),
    ('E014', 'รัตนาภรณ์ เพชรรัตน์', 8, 4, 'E011', '2023-08-01'),
    ('E015', 'อนุชา คงสวัสดิ์', 8, 4, 'E011', '2025-06-02'),
    ('E016', 'ศุภชัย ประเสริฐวงศ์', 9, 5, 'E001', '2019-02-01'),
    ('E017', 'วรรณภา ชัยมงคล', 9, 5, 'E016', '2020-11-02'),
    ('E018', 'กิตติศักดิ์ ทรัพย์มาก', 9, 5, 'E016', '2022-03-01'),
    ('E019', 'มณีรัตน์ ศักดิ์สิทธิ์', 9, 5, 'E016', '2024-01-08'),
    ('E020', 'ปกรณ์ เลิศวิริยะ', 10, 6, 'E001', '2018-06-01'),
    ('E021', 'ภาณุพงศ์ อุดมสุข', 11, 6, 'E020', '2019-09-02'),
    ('E022', 'ชลธิชา นาคสวัสดิ์', 11, 6, 'E020', '2020-07-01'),
    ('E023', 'ธนวัฒน์ แสงทอง', 12, 6, 'E021', '2020-01-06'),
    ('E024', 'สุรเชษฐ์ ปัญญาดี', 12, 6, 'E021', '2020-10-01'),
    ('E025', 'กัญญารัตน์ วงศ์ใหญ่', 12, 6, 'E022', '2021-03-01'),
    ('E026', 'อภิชาติ ศรีบุญเรือง', 12, 6, 'E022', '2021-08-02'),
    ('E027', 'พัชราภรณ์ จันทร์หอม', 12, 6, 'E021', '2022-01-04'),
    ('E028', 'วุฒิชัย สมบัติทอง', 12, 6, 'E022', '2022-04-01'),
    ('E029', 'ณัฐธิดา ศรีสุข', 13, 6, 'E021', '2022-09-01'),
    ('E030', 'เอกชัย พึ่งบุญ', 13, 6, 'E021', '2023-01-09'),
    ('E031', 'ปวีณา ทองคำ', 13, 6, 'E022', '2023-03-01'),
    ('E032', 'จักรพันธ์ มั่นคง', 13, 6, 'E022', '2023-06-01'),
    ('E033', 'สุนิสา ใจดี', 13, 6, 'E021', '2023-10-02'),
    ('E034', 'ธนพล รักษาวงศ์', 13, 6, 'E022', '2024-02-01'),
    ('E035', 'วิภาวี เจริญผล', 13, 6, 'E021', '2024-05-02'),
    ('E036', 'กฤษดา สุวรรณศรี', 13, 6, 'E022', '2024-08-01'),
    ('E037', 'อัญชลี บุญยืน', 13, 6, 'E021', '2025-01-06', 'CONTRACT'),
    ('E038', 'ศรายุทธ ภักดี', 13, 6, 'E022', '2022-02-01', 'FULL_TIME', 'TERMINATED', '2026-08-31'),
    ('E039', 'ชนิดา พูลสวัสดิ์', 14, 6, 'E021', '2025-09-01', 'FULL_TIME', 'SUSPENDED'),
    ('E040', 'ภัทรพล ศิริมงคล', 15, 7, 'E001', '2019-11-01'),
    ('E041', 'นันทนา แก้วประเสริฐ', 16, 7, 'E040', '2021-01-11'),
    ('E042', 'ประวิทย์ ทองแท้', 16, 7, 'E040', '2022-06-01'),
    ('E043', 'ลลิตา สมใจ', 16, 7, 'E040', '2023-09-01'),
    ('E044', 'วรเชษฐ์ ศรีประเสริฐ', 16, 7, 'E040', '2025-04-01'),
    ('E045', 'สมศักดิ์ เกียรติก้อง', 17, 8, 'E001', '2019-04-01'),
    ('E046', 'อรวรรณ มณีวงศ์', 18, 8, 'E045', '2021-05-03'),
    ('E047', 'ธีรภัทร ชาญชัย', 18, 8, 'E045', '2024-03-01'),
    ('E048', 'พงศกร ศรีอรุณ', 19, 8, 'E045', '2020-02-03'),
    ('E049', 'ณัฐพล วัฒนชัย', 19, 8, 'E045', '2018-09-03'),
    ('E050', 'สุดารัตน์ บุญประเสริฐ', 20, 9, 'E001', '2020-06-01'),
    ('E051', 'ชาตรี มีชัย', 20, 9, 'E050', '2023-07-03'),
    ('E052', 'บุญเลิศ ทองมา', 21, 9, 'E050', '2021-10-01'),
    ('E053', 'สายสุนีย์ อ่อนศรี', 21, 9, 'E050', '2024-11-01'),
    ('E054', 'กาญจนา สุขสวัสดิ์', 22, 1, 'E001', '2026-11-16', 'PART_TIME'),
    ('E055', 'ภูมิพัฒน์ ศรีวิไล', 23, 6, 'E021', '2026-11-02', 'INTERN'),
]
EMP = []
for row in E:
    emp_id, name, pos, dept, sup, hire = row[:6]
    etype = row[6] if len(row) > 6 else 'FULL_TIME'
    status = row[7] if len(row) > 7 else 'ACTIVE'
    term = row[8] if len(row) > 8 else None
    EMP.append(dict(emp_id=emp_id, name=name, pos=pos, dept=dept, sup=sup, hire=date.fromisoformat(hire), etype=etype, status=status, term=term))
EMPD = {e['emp_id']: e for e in EMP}

CUSTOMERS = [  # id, code, name, industry, status
    (1, 'C001', 'บริษัท สยามโลจิสติกส์ดิจิทัล จำกัด (สมมติ)', 'โลจิสติกส์', 'ACTIVE'),
    (2, 'C002', 'บริษัท ไทยสมาร์ทรีเทล จำกัด (สมมติ)', 'ค้าปลีก', 'ACTIVE'),
    (3, 'C003', 'บริษัท บางกอกครีเอทีฟมีเดีย จำกัด (สมมติ)', 'สื่อและโฆษณา', 'ACTIVE'),
    (4, 'C004', 'โรงพยาบาลเมดิแคร์ตัวอย่าง (สมมติ)', 'สุขภาพ', 'ACTIVE'),
    (5, 'C005', 'บริษัท อีสเทิร์นแมนูแฟคเจอริ่ง จำกัด (สมมติ)', 'การผลิต', 'ACTIVE'),
    (6, 'C006', 'สถาบันฝึกอบรมเลิร์นนิ่งพลัส (สมมติ)', 'การศึกษา', 'INACTIVE'),
    (7, 'C007', 'บริษัท กรีนเอนเนอร์ยี่โซลูชั่น จำกัด (สมมติ)', 'พลังงาน', 'ACTIVE'),
    (8, 'C008', 'บริษัท ฟู้ดมาร์ทเชน จำกัด (สมมติ)', 'อาหารและเครื่องดื่ม', 'ACTIVE'),
    (9, 'C009', 'บริษัท ฟินเทคพาร์ทเนอร์ส จำกัด (สมมติ)', 'การเงิน', 'ACTIVE'),
    (10, 'C010', 'บริษัท นอร์ทเทิร์นทราเวล จำกัด (สมมติ)', 'ท่องเที่ยว', 'PROSPECT'),
]
PROJECTS = [  # id, name, customer_id, manager, value, budget, start, end, status, progress
    ('P001', 'ระบบบริหารคลังสินค้าออนไลน์ (WMS)', 1, 'E016', 3500000, 2450000, '2026-02-01', '2027-01-31', 'ACTIVE', 45),
    ('P002', 'แอปพลิเคชันมือถือสำหรับสมาชิก', 2, 'E017', 2200000, 1540000, '2026-04-01', '2026-12-31', 'ACTIVE', 60),
    ('P003', 'ปรับปรุงเว็บไซต์องค์กรและระบบ CMS', 3, 'E018', 850000, 600000, '2025-06-01', '2025-12-15', 'COMPLETED', 100),
    ('P004', 'ระบบจองคิวและเวชระเบียนออนไลน์', 4, 'E016', 4800000, 3360000, '2025-10-01', '2026-09-30', 'ACTIVE', 70),
    ('P005', 'Data Warehouse และ Dashboard ผู้บริหาร', 5, 'E019', 1500000, 1050000, '2027-01-04', '2027-06-30', 'PLANNING', 0),
    ('P006', 'ระบบ e-Learning ภายในองค์กร', 6, 'E018', 1200000, 840000, '2025-09-01', '2026-03-31', 'CANCELLED', 20),
    ('P007', 'บริการดูแลระบบและซัพพอร์ตรายปี', 7, 'E017', 600000, 420000, '2026-01-01', '2026-12-31', 'ACTIVE', 90),
    ('P008', 'ระบบ POS สำหรับร้านค้าปลีก', 8, 'E019', 1900000, 1330000, '2026-03-01', '2026-12-31', 'ON_HOLD', 30),
    ('P009', 'ระบบ HR Self-Service (โครงการภายใน)', None, 'E016', 0, 500000, '2026-05-01', '2027-04-30', 'ACTIVE', 35),
    ('P010', 'API Gateway สำหรับพันธมิตร', 9, 'E017', 950000, 665000, '2025-01-15', '2025-08-31', 'COMPLETED', 100),
]
PROJ = {p[0]: p for p in PROJECTS}
ASSIGN = [  # emp, project, role, alloc, assigned, end (None = open)
    ('E016', 'P001', 'Project Manager', 40, '2026-02-01', None), ('E021', 'P001', 'Tech Lead', 50, '2026-02-01', None),
    ('E023', 'P001', 'Backend Developer', 50, '2026-02-01', None), ('E029', 'P001', 'Backend Developer', 100, '2026-02-01', None),
    ('E030', 'P001', 'Frontend Developer', 100, '2026-02-15', None), ('E036', 'P001', 'Frontend Developer', 50, '2026-03-01', None),
    ('E040', 'P001', 'QA Lead', 30, '2026-02-01', None), ('E041', 'P001', 'QA Engineer', 100, '2026-03-01', None),
    ('E024', 'P001', 'Backend Developer', 100, '2026-02-01', '2026-06-30'),
    ('E017', 'P002', 'Project Manager', 50, '2026-04-01', None), ('E022', 'P002', 'Tech Lead', 60, '2026-04-01', None),
    ('E024', 'P002', 'Mobile Developer', 100, '2026-07-01', None), ('E025', 'P002', 'Mobile Developer', 100, '2026-04-01', None),
    ('E031', 'P002', 'Backend Developer', 100, '2026-04-01', None), ('E035', 'P002', 'UI Developer', 100, '2026-04-15', None),
    ('E043', 'P002', 'QA Engineer', 100, '2026-05-01', None), ('E012', 'P002', 'Account Executive', 20, '2026-04-01', None),
    ('E039', 'P002', 'Junior Developer', 100, '2025-09-15', '2026-10-31'),
    ('E018', 'P003', 'Project Manager', 50, '2025-06-01', '2025-12-15'), ('E025', 'P003', 'Frontend Developer', 100, '2025-06-01', '2025-12-15'),
    ('E034', 'P003', 'Frontend Developer', 100, '2025-06-01', '2025-12-15'), ('E043', 'P003', 'QA Engineer', 50, '2025-08-01', '2025-12-15'),
    ('E016', 'P004', 'Project Manager', 40, '2025-10-01', None), ('E021', 'P004', 'Solution Architect', 50, '2025-10-01', None),
    ('E023', 'P004', 'Backend Developer', 50, '2025-10-01', None), ('E026', 'P004', 'Backend Developer', 100, '2025-10-01', None),
    ('E028', 'P004', 'Backend Developer', 100, '2025-11-01', None), ('E032', 'P004', 'Frontend Developer', 100, '2025-10-01', None),
    ('E037', 'P004', 'Frontend Developer', 100, '2025-10-01', None), ('E040', 'P004', 'QA Lead', 30, '2025-10-01', None),
    ('E042', 'P004', 'QA Engineer', 100, '2025-10-15', None),
    ('E038', 'P004', 'Backend Developer', 100, '2025-10-01', '2026-08-31'),
    ('E019', 'P005', 'Project Manager', 30, '2026-11-01', None),
    ('E018', 'P006', 'Project Manager', 50, '2025-09-01', '2026-02-15'), ('E031', 'P006', 'Developer', 100, '2025-09-01', '2026-02-15'),
    ('E044', 'P006', 'QA Engineer', 50, '2025-10-01', '2026-02-15'),
    ('E017', 'P007', 'Project Manager', 30, '2026-01-01', None), ('E027', 'P007', 'Support Developer', 50, '2026-01-01', None),
    ('E034', 'P007', 'Support Developer', 50, '2026-01-05', None), ('E046', 'P007', 'IT Support', 50, '2026-01-01', None),
    ('E047', 'P007', 'IT Support', 50, '2026-01-01', None),
    ('E019', 'P008', 'Project Manager', 30, '2026-03-01', None), ('E022', 'P008', 'Tech Lead', 20, '2026-03-01', None),
    ('E036', 'P008', 'Developer', 50, '2026-03-01', None),
    ('E016', 'P009', 'Product Owner', 20, '2026-05-01', None), ('E020', 'P009', 'Technical Advisor', 20, '2026-05-01', None),
    ('E027', 'P009', 'Backend Developer', 50, '2026-05-01', None), ('E033', 'P009', 'Full-stack Developer', 100, '2026-05-01', None),
    ('E044', 'P009', 'QA Engineer', 50, '2026-05-01', None), ('E055', 'P009', 'Intern Developer', 50, '2026-11-02', None),
    ('E017', 'P010', 'Project Manager', 50, '2025-01-15', '2025-08-31'), ('E024', 'P010', 'Backend Developer', 100, '2025-01-15', '2025-08-31'),
    ('E028', 'P010', 'Backend Developer', 100, '2025-02-01', '2025-08-31'), ('E041', 'P010', 'QA Engineer', 50, '2025-03-01', '2025-08-31'),
]

def round500(x):
    return int(round(x / 500.0)) * 500

def salary_rows(e):
    eid, pos, hire = e['emp_id'], e['pos'], e['hire']
    if eid == 'E055':
        return []                                           # edge case: ยังไม่มีเงินเดือน
    if eid == 'E054':
        return [("(date_trunc('month', CURRENT_DATE) + interval '1 month')::date", POS[pos][3], 'เงินเดือนเริ่มต้น (มีผลงวดถัดไป: edge case ยังไม่มีเงินเดือนที่มีผลแล้ว)', True)]
    if eid == 'E023':                                       # เลื่อนตำแหน่ง Developer -> Senior Developer
        return [(hire.isoformat(), 45000, 'เงินเดือนเริ่มต้น (Developer)', False),
                ('2025-01-01', 68000, 'เลื่อนตำแหน่งเป็น Senior Developer', False),
                ('2026-01-01', 75000, 'ปรับเงินเดือนประจำปี', False)]
    raises = [d for d, cutoff in RAISE_DATES if hire <= cutoff]
    start = round500(POS[pos][3] / (1.06 ** len(raises)))
    rows = [(hire.isoformat(), start, 'เงินเดือนเริ่มต้น', False)]
    cur = start
    for d in raises:
        cur = round500(cur * 1.06)
        rows.append((d.isoformat(), cur, 'ปรับเงินเดือนประจำปี', False))
    if eid == 'E002':
        rows.append(('2026-07-01', round500(cur * 1.05), 'ปรับเงินเดือนกลางปีตามผลงาน', False))
    return rows

# ---------------- validation before writing ----------------
errs = []
assert len(EMP) == 55 and [e['emp_id'] for e in EMP] == [f'E{i:03d}' for i in range(1, 56)]
assert len(DEPARTMENTS) >= 8 and len(PROJECTS) >= 8 and len(CUSTOMERS) >= 10
for e in EMP:
    if e['sup'] and e['sup'] not in EMPD: errs.append(f"{e['emp_id']} supervisor missing")
    if e['status'] == 'TERMINATED' and not e['term']: errs.append(f"{e['emp_id']} terminated without date")
    dates = [r[0] for r in salary_rows(e)]
    if len(dates) != len(set(dates)): errs.append(f"{e['emp_id']} duplicate salary date")
open_alloc = defaultdict(int); open_pairs = set()
for emp, pid, role, alloc, a, end in ASSIGN:
    if emp not in EMPD: errs.append(f'assign {emp} unknown')
    st = PROJ[pid][8]
    if end is None:
        if st in ('COMPLETED', 'CANCELLED'): errs.append(f'open assignment {emp}->{pid} on {st} project')
        if EMPD[emp]['status'] != 'ACTIVE': errs.append(f'open assignment for non-active {emp}')
        if (emp, pid) in open_pairs: errs.append(f'duplicate open {emp}->{pid}')
        open_pairs.add((emp, pid)); open_alloc[emp] += alloc
    elif end < a: errs.append(f'{emp}->{pid} end before start')
    if date.fromisoformat(a) < EMPD[emp]['hire']: errs.append(f'{emp}->{pid} assigned before hire')
over = {k: v for k, v in open_alloc.items() if v > 100}
if over: errs.append(f'allocation > 100: {over}')
two = [k for k in EMPD if sum(1 for x in ASSIGN if x[0] == k and x[5] is None) >= 2]
if errs:
    print('VALIDATION FAILED'); print('\n'.join(errs)); sys.exit(1)

# ---------------- users ----------------
USERS = []  # username, emp_id, customer_id, active, deactivated_at
for e in EMP:
    uname = DEMO_USERNAMES.get(e['emp_id'], e['emp_id'].lower())
    inactive = e['status'] in ('TERMINATED', 'SUSPENDED')
    deact = {'E038': '2026-08-31 18:00:00+07', 'E039': '2026-11-01 09:00:00+07'}.get(e['emp_id'])
    USERS.append((uname, e['emp_id'], None, not inactive, deact))
USERS += [('customer01', None, 1, True, None), ('customer02', None, 1, True, None), ('customer03', None, 2, True, None)]
USER_ROLES = []
for uname, emp, cust, *_ in USERS:
    if emp:
        roles = ['EMPLOYEE'] + ROLE_BY_POSITION[EMPD[emp]['pos']] + EXTRA_ROLES.get(emp, [])
    else:
        roles = ['CUSTOMER']
    USER_ROLES += [(uname, r) for r in roles]
all_roles = {r for _, r in USER_ROLES}
assert len(all_roles) == 19, sorted(all_roles)


def write_sql():
    # ---------------- write SQL ----------------
    L = []
    w = L.append
    w("SET client_encoding = 'UTF8';   -- must be the first statement, before any Thai text in this file")
    w('-- =====================================================================')
    w('-- RMUTP ENGINEERING | sql/demo_data.sql | ข้อมูลจำลองสำหรับสาธิต (Schema v0.4)')
    w('-- สถานะ: สร้างแล้ว ยังไม่ได้รันบนฐานข้อมูลใด (รอเจ้าของโครงการตรวจ)')
    w('-- ลำดับ: sql/schema.sql -> sql/seed.sql -> sql/demo_data.sql   (ต้องรัน seed.sql ก่อน)')
    w('-- วิธีรัน: psql -d rmutp_engineering_demo -X -v ON_ERROR_STOP=1 -f sql/demo_data.sql')
    w('-- ไฟล์นี้สร้างด้วยสคริปต์ (gen_demo_data.py) ถ้าสร้างใหม่ password hash จะเปลี่ยนเพราะ salt สุ่มใหม่')
    w('--')
    w('-- ข้อมูลทั้งหมดเป็นข้อมูลสมมติ: ชื่อบุคคล บริษัทลูกค้า ที่อยู่ เลขภาษี อีเมล (.test) และเบอร์โทร ไม่ใช่ข้อมูลจริง')
    w('-- เนื้อหา: แผนก 9, ตำแหน่ง 23, ลูกค้า 10, พนักงาน 55 (E001-E055), ประวัติตำแหน่ง/แผนก, ประวัติเงินเดือน,')
    w('--         โครงการ 10 (P001-P010), การมอบหมายงาน, บัญชีผู้ใช้ 58 (พนักงาน 55 + ลูกค้า 3), user_roles')
    w('-- Edge case ที่ตั้งใจใส่:')
    w('--   * E055 (Intern) ยังไม่มีเงินเดือน -> /summary ต้องได้ base_salary = null')
    w('--   * E054 มีเงินเดือนที่มีผลงวดถัดไปเท่านั้น -> v_current_salary ยังไม่มีแถว (base_salary = null)')
    w('--   * E023 ปรับเงินเดือน 3 ครั้ง (เลื่อนตำแหน่ง) และ E002 4 ครั้ง; พนักงานส่วนใหญ่มี 2-3 รายการ')
    w('--   * E023 รับผิดชอบ 2 โครงการที่ยังเปิด (P001, P004) -> projects 2 รายการ')
    w('--   * E024 มีประวัติการมอบหมายที่ปิดแล้ว 2 รายการ (P010, P001) + ยังเปิด 1 (P002)')
    w('--   * โครงการ COMPLETED (P003, P010) / CANCELLED (P006) มีเฉพาะการมอบหมายที่ปิดแล้ว (trigger H2)')
    w('--   * P004 ACTIVE แต่เลยวันสิ้นสุดแล้ว -> "โครงการล่าช้า"; P009 โครงการภายใน (ไม่มีลูกค้า, มูลค่า 0)')
    w('--   * E038 TERMINATED (บัญชีปิด), E039 SUSPENDED (บัญชีปิด); HR/การเงิน/ขายส่วนใหญ่ไม่มีโครงการ -> projects = []')
    w('-- บัญชี Demo: ทุก Role มีอย่างน้อย 1 บัญชี และมีผู้ดูแลระบบ 2 บัญชี (superadmin, sysadmin)')
    w(f'--   รหัสผ่าน Demo ทุกบัญชี: {DEMO_PASSWORD}  (ใช้เพื่อการสาธิตเท่านั้น ไม่ใช่รหัสผ่านจริง)')
    w(f'--   password_hash รูปแบบ pbkdf2_sha256${ITER}$<salt_base64>$<hash_base64> (hashlib.pbkdf2_hmac ของ Python stdlib)')
    w('--   Backend ต้องตรวจรหัสผ่านด้วยรูปแบบเดียวกันนี้')
    w('-- =====================================================================')
    w('BEGIN;')
    w('')
    w('-- ตรวจเงื่อนไขก่อนเริ่ม: ต้องรัน seed.sql แล้ว และยังไม่มีข้อมูล demo')
    w('DO $$')
    w('BEGIN')
    w("  IF (SELECT count(*) FROM roles) <> 19 THEN RAISE EXCEPTION 'ต้องรัน sql/seed.sql ก่อน (roles ต้องมี 19 รายการ)'; END IF;")
    w("  IF EXISTS (SELECT 1 FROM employees) OR EXISTS (SELECT 1 FROM users) THEN RAISE EXCEPTION 'ฐานนี้มีพนักงานหรือผู้ใช้อยู่แล้ว ไม่รัน demo_data ซ้ำ'; END IF;")
    w('END $$;')
    w('')
    w('-- 1) แผนก (head_emp_id ใส่หลังสร้างพนักงาน เพราะอ้างวนกัน)')
    w('INSERT INTO departments (dept_id, dept_code, dept_name, dept_name_en) VALUES')
    w(',\n'.join(f'  ({d[0]}, {q(d[1])}, {q(d[2])}, {q(d[3])})' for d in DEPARTMENTS) + ';')
    w('')
    w('-- 2) ตำแหน่งงาน (ชื่อภาษาอังกฤษ = ค่าในฟิลด์ "position" ของ API)')
    w('INSERT INTO positions (position_id, position_name, level_no) VALUES')
    w(',\n'.join(f'  ({p[0]}, {q(p[1])}, {p[2]})' for p in POSITIONS) + ';')
    w('')
    w('-- 3) ลูกค้า (สมมติ)')
    w('INSERT INTO customers (customer_id, customer_code, company_name, tax_id, industry, address, phone, email, status) VALUES')
    w(',\n'.join(f"  ({c[0]}, {q(c[1])}, {q(c[2])}, {q(f'{9000000000000 + c[0]:013d}')}, {q(c[3])}, {q('ที่อยู่สมมติ เลขที่ ' + str(c[0]) + ' กรุงเทพมหานคร')}, {q(f'02-000-01{c[0]:02d}')}, {q(c[1].lower() + '@customer.example.test')}, {q(c[4])})" for c in CUSTOMERS) + ';')
    w('')
    w('-- 4) พนักงาน 55 คน (FK supervisor_emp_id อ้างตารางเดียวกัน: ตรวจตอนจบคำสั่ง จึงใส่ได้ใน INSERT เดียว)')
    w('--    profile_image_path = รูปเริ่มต้นใน frontend/static/avatars/ (สร้างด้วย scripts/gen_avatars.py)')
    w('INSERT INTO employees (emp_id, full_name, position_id, dept_id, supervisor_emp_id, hire_date, employment_type, status, termination_date, email, phone, profile_image_path) VALUES')
    w(',\n'.join(f"  ({q(e['emp_id'])}, {q(e['name'])}, {e['pos']}, {e['dept']}, {q(e['sup'])}, {q(e['hire'].isoformat())}, {q(e['etype'])}, {q(e['status'])}, {q(e['term'])}, {q(e['emp_id'].lower() + '@rmutp-engineering.test')}, {q('090-000-0' + e['emp_id'][1:])}, {q('avatars/' + e['emp_id'] + '.svg')})" for e in EMP) + ';')
    w('')
    w('-- 5) หัวหน้าแผนก')
    w('UPDATE departments d SET head_emp_id = v.emp_id FROM (VALUES')
    w(',\n'.join(f"  ({d[0]}, {q(d[4])})" for d in DEPARTMENTS))
    w(') AS v(dept_id, emp_id) WHERE d.dept_id = v.dept_id;')
    w('')
    w('-- 6) ประวัติตำแหน่งและแผนก (รายการเริ่มต้น ณ วันเริ่มงาน + การเลื่อนตำแหน่งของ E023)')
    w('INSERT INTO employee_position_history (emp_id, position_id, effective_date, note)')
    w("SELECT emp_id, CASE WHEN emp_id = 'E023' THEN 13 ELSE position_id END, hire_date, 'ตำแหน่งเริ่มต้น' FROM employees;")
    w("INSERT INTO employee_position_history (emp_id, position_id, effective_date, note) VALUES ('E023', 12, '2025-01-01', 'เลื่อนตำแหน่งเป็น Senior Developer');")
    w("INSERT INTO employee_department_history (emp_id, dept_id, effective_date, note) SELECT emp_id, dept_id, hire_date, 'แผนกเริ่มต้น' FROM employees;")
    w('')
    w('-- 7) ประวัติเงินเดือน (append-only: เพิ่มรายการใหม่ ไม่เขียนทับ; เงินเดือนปัจจุบันดูจาก v_current_salary)')
    w('INSERT INTO salaries (emp_id, base_salary, effective_date, reason) VALUES')
    srows = []
    for e in EMP:
        for d, amt, reason, is_expr in salary_rows(e):
            srows.append(f"  ({q(e['emp_id'])}, {amt}, {d if is_expr else q(d)}, {q(reason)})")
    w(',\n'.join(srows) + ';')
    w('')
    w('-- 8) โครงการ (สร้างพร้อมสถานะสุดท้าย; โครงการที่ปิดแล้วจะรับเฉพาะการมอบหมายที่มี end_date)')
    w('INSERT INTO projects (project_id, project_name, customer_id, manager_emp_id, project_value, budget_amount, start_date, end_date, status, progress_pct) VALUES')
    w(',\n'.join(f"  ({q(p[0])}, {q(p[1])}, {p[2] if p[2] else 'NULL'}, {q(p[3])}, {p[4]}, {p[5]}, {q(p[6])}, {q(p[7])}, {q(p[8])}, {p[9]})" for p in PROJECTS) + ';')
    w('')
    w('-- 9) การมอบหมายงาน (end_date NULL = ยังรับผิดชอบอยู่; ปิดด้วย end_date ไม่ลบประวัติ)')
    w('INSERT INTO project_assignments (emp_id, project_id, role, allocation_pct, assigned_date, end_date) VALUES')
    w(',\n'.join(f"  ({q(a[0])}, {q(a[1])}, {q(a[2])}, {a[3]}, {q(a[4])}, {q(a[5])})" for a in ASSIGN) + ';')
    w('')
    w(f'-- 10) บัญชีผู้ใช้ {len(USERS)} บัญชี (password_hash เท่านั้น ไม่มีรหัสผ่านข้อความธรรมดา)')
    w('INSERT INTO users (username, password_hash, emp_id, customer_id, is_active, deactivated_at) VALUES')
    w(',\n'.join(f"  ({q(u[0])}, {q(pw_hash(DEMO_PASSWORD))}, {q(u[1])}, {u[2] if u[2] else 'NULL'}, {'TRUE' if u[3] else 'FALSE'}, {q(u[4])})" for u in USERS) + ';')
    w('')
    w('-- 11) Role ของผู้ใช้ (พนักงานทุกคนได้ EMPLOYEE + Role ตามตำแหน่ง; ลูกค้าได้ CUSTOMER)')
    w('INSERT INTO user_roles (user_id, role_id)')
    w('SELECT u.user_id, r.role_id FROM (VALUES')
    w(',\n'.join(f'  ({q(u)}, {q(r)})' for u, r in USER_ROLES))
    w(') AS m(username, role_code)')
    w('JOIN users u ON u.username = m.username')
    w('JOIN roles r ON r.role_code = m.role_code;')
    w('')
    w('-- 12) setval(): รีเซ็ต sequence ของตารางที่ระบุ id เอง และตารางที่เพิ่มข้อมูลในไฟล์นี้')
    w('DO $$')
    w('DECLARE r record; seq text; mx bigint;')
    w('BEGIN')
    w('  FOR r IN SELECT * FROM (VALUES')
    w("      ('departments', 'dept_id'), ('positions', 'position_id'), ('customers', 'customer_id'), ('users', 'user_id'),")
    w("      ('salaries', 'salary_id'), ('project_assignments', 'assignment_id'),")
    w("      ('employee_position_history', 'history_id'), ('employee_department_history', 'history_id')) AS t(tbl, col)")
    w('  LOOP')
    w('    seq := pg_get_serial_sequence(r.tbl, r.col);')
    w("    EXECUTE format('SELECT max(%I) FROM %I', r.col, r.tbl) INTO mx;")
    w('    PERFORM setval(seq, COALESCE(mx, 1), mx IS NOT NULL);')
    w('  END LOOP;')
    w('END $$;')
    w('')
    w('-- 13) ตรวจผลก่อน COMMIT (ถ้าไม่ตรงจะ RAISE และ ROLLBACK ทั้งไฟล์)')
    w('DO $$')
    w('DECLARE n int;')
    w('BEGIN')
    checks = [
        ("SELECT count(*) FROM employees", '= 55', 'พนักงานต้องมี 55 คน'),
        ("SELECT count(*) FROM departments", '>= 8', 'แผนกต้องมีอย่างน้อย 8'),
        ("SELECT count(*) FROM projects", '>= 8', 'โครงการต้องมีอย่างน้อย 8'),
        ("SELECT count(*) FROM customers", '>= 10', 'ลูกค้าต้องมีอย่างน้อย 10'),
        ("SELECT count(*) FROM employees e WHERE NOT EXISTS (SELECT 1 FROM users u WHERE u.emp_id = e.emp_id)", '= 0', 'พนักงานทุกคนต้องมีบัญชีผู้ใช้'),
        ("SELECT count(*) FROM roles r WHERE NOT EXISTS (SELECT 1 FROM user_roles ur JOIN users u ON u.user_id = ur.user_id WHERE ur.role_id = r.role_id AND u.is_active)", '= 0', 'ทุก Role ต้องมีบัญชีที่ใช้งานได้อย่างน้อย 1'),
        ("SELECT count(*) FROM users u JOIN user_roles ur ON ur.user_id = u.user_id JOIN roles r ON r.role_id = ur.role_id WHERE r.role_code IN ('SUPER_ADMIN','SYSTEM_ADMIN') AND u.is_active", '>= 2', 'ต้องมีผู้ดูแลระบบมากกว่า 1 บัญชี'),
        ("SELECT count(*) FROM users WHERE customer_id IS NOT NULL", '>= 1', 'ต้องมีบัญชีลูกค้า'),
        ("SELECT count(*) FROM salaries WHERE emp_id = 'E055'", '= 0', 'E055 ต้องไม่มีเงินเดือน (edge case)'),
        ("SELECT count(*) FROM employees WHERE profile_image_path = 'avatars/' || emp_id || '.svg'", '= 55', 'พนักงานทุกคนต้องมีรูปโปรไฟล์เริ่มต้น (avatars/E001.svg ... E055.svg)'),
        ("SELECT count(*) FROM v_current_salary WHERE emp_id IN ('E054','E055')", '= 0', 'E054/E055 ต้องยังไม่มีเงินเดือนที่มีผล (edge case)'),
        ("SELECT count(*) FROM (SELECT emp_id FROM salaries GROUP BY emp_id HAVING count(*) >= 3) x", '>= 5', 'ต้องมีพนักงานที่ปรับเงินเดือนหลายครั้ง'),
        ("SELECT count(*) FROM v_active_assignments WHERE emp_id = 'E023'", '= 2', 'E023 ต้องรับผิดชอบ 2 โครงการที่ยังเปิด'),
        ("SELECT count(*) FROM project_assignments WHERE end_date IS NOT NULL", '>= 5', 'ต้องมีการมอบหมายที่ปิดแล้ว'),
        ("SELECT count(*) FROM project_assignments pa JOIN projects p USING (project_id) WHERE pa.end_date IS NULL AND p.status IN ('COMPLETED','CANCELLED')", '= 0', 'โครงการที่ปิดแล้วต้องไม่มีการมอบหมายที่เปิดอยู่'),
        ("SELECT count(*) FROM (SELECT emp_id FROM project_assignments WHERE end_date IS NULL GROUP BY emp_id HAVING sum(allocation_pct) > 100) x", '= 0', 'สัดส่วนการจัดสรรที่เปิดอยู่ต่อคนต้องไม่เกิน 100'),
        ("SELECT count(DISTINCT status) FROM projects WHERE status IN ('ACTIVE','COMPLETED','CANCELLED')", '= 3', 'ต้องมีโครงการ ACTIVE, COMPLETED, CANCELLED'),
    ]
    for sql, cond, msg in checks:
        w(f"  n := ({sql});")
        w(f"  IF NOT (n {cond}) THEN RAISE EXCEPTION '{msg} (ได้ %)', n; END IF;")
    w('END $$;')
    w('')
    w('COMMIT;')
    open(OUT, 'w', encoding='utf-8', newline='\n').write('\n'.join(L) + '\n')
    print('written', OUT, '| employees', len(EMP), '| salary rows', len(srows), '| projects', len(PROJECTS),
          '| assignments', len(ASSIGN), f"(open {sum(1 for a in ASSIGN if a[5] is None)}, closed {sum(1 for a in ASSIGN if a[5])})",
          '| users', len(USERS), '| user_roles', len(USER_ROLES), '| roles covered', len(all_roles),
          '| employees with >=2 open projects', two)


if __name__ == '__main__':
    write_sql()
