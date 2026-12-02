"""RMUTP ENGINEERING | scripts/gen_demo_modules.py: สร้าง sql/demo_modules_data.sql (ข้อมูลจำลองโมดูลเสริมทุกโมดูล)
เขียนไฟล์อย่างเดียว ไม่เชื่อมต่อฐานข้อมูล ผลลัพธ์เหมือนเดิมทุกครั้ง (random seed คงที่)
วิธีใช้ (จากโฟลเดอร์รากของโปรเจกต์):  python scripts/gen_demo_modules.py
ต้องโหลดลงฐานหลัง sql/schema.sql -> sql/seed.sql -> sql/demo_data.sql
ใช้ข้อมูลแกนหลักจาก scripts/gen_demo_data.py (import เฉพาะข้อมูล ไม่เขียน demo_data.sql ซ้ำ)
"""
import os, sys, random, uuid
from datetime import date, datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_demo_data as core   # noqa: E402  (chdir ไปโฟลเดอร์รากของโปรเจกต์แล้ว)

OUT = 'sql/demo_modules_data.sql'
TODAY = date(2026, 11, 28)          # วันอ้างอิงของข้อมูลจำลอง (ทุกรายการอยู่ไม่เกินวันนี้ ยกเว้นงาน/กำหนดการในอนาคต)
rng = random.Random(20261128)
EMP, EMPD, POS = core.EMP, core.EMPD, core.POS
PROJ, ASSIGN = core.PROJ, core.ASSIGN
D = date.fromisoformat

# ---------------------------------------------------------------- helpers
def q(v):
    if v is None: return 'NULL'
    if isinstance(v, bool): return 'TRUE' if v else 'FALSE'
    if isinstance(v, (int, Decimal)): return str(v)
    if isinstance(v, datetime): return "'" + v.strftime('%Y-%m-%d %H:%M:%S') + "+07'"
    if isinstance(v, date): return "'" + v.isoformat() + "'"
    return "'" + str(v).replace("'", "''") + "'"

class Raw(str):
    """SQL expression emitted verbatim (e.g. pg_temp.uid('E002'))."""

def v(x):
    return str(x) if isinstance(x, Raw) else q(x)

def U(emp):   return Raw(f"pg_temp.uid('{emp}')") if emp else Raw('NULL')
def UN(name): return Raw(f"pg_temp.uname('{name}')")

def baht(x):
    return int(Decimal(x).quantize(Decimal('1'), rounding=ROUND_HALF_UP))

def at(d, h=9, m=0):
    return datetime(d.year, d.month, d.day, h, m)

HOLIDAYS = [  # วันหยุดบริษัท 2026 (ปฏิทินจำลอง ใช้เฉพาะวันหยุดที่มีวันที่คงที่)
    ('2026-01-01', 'วันขึ้นปีใหม่'), ('2026-04-06', 'วันจักรี'), ('2026-04-13', 'วันสงกรานต์'), ('2026-04-14', 'วันสงกรานต์'),
    ('2026-04-15', 'วันสงกรานต์'), ('2026-05-01', 'วันแรงงาน'), ('2026-05-04', 'วันฉัตรมงคล'), ('2026-06-03', 'วันเฉลิมพระชนมพรรษาพระราชินี'),
    ('2026-07-28', 'วันเฉลิมพระชนมพรรษา ร.10'), ('2026-08-12', 'วันแม่แห่งชาติ'), ('2026-10-13', 'วันนวมินทรมหาราช'),
    ('2026-10-23', 'วันปิยมหาราช'), ('2026-12-07', 'ชดเชยวันพ่อแห่งชาติ'), ('2026-12-10', 'วันรัฐธรรมนูญ'), ('2026-12-31', 'วันสิ้นปี'),
]
HOL = {D(h) for h, _ in HOLIDAYS}

def workdays(a, b):
    out, d = [], a
    while d <= b:
        if d.weekday() < 5 and d not in HOL: out.append(d)
        d += timedelta(days=1)
    return out

def active_on(emp, d):
    e = EMPD[emp]
    if e['hire'] > d: return False
    if e['status'] == 'TERMINATED' and D(e['term']) < d: return False
    return True

def salary_on(emp, d):
    rows = [r for r in core.salary_rows(EMPD[emp]) if not r[3] and D(r[0]) <= d]
    return max(rows, key=lambda r: r[0])[1] if rows else None

ROLE_EMP = {'HR_MANAGER': 'E002', 'PROCUREMENT_OFFICER': 'E050', 'FINANCE_MANAGER': 'E007', 'SALES_MANAGER': 'E011', 'CEO': 'E001'}
WF = {  # workflow_id: (code, steps) ; step = 'SUPERVISOR' or role code (ตรงกับ seed.sql)
    1: ('LEAVE', ['SUPERVISOR', 'HR_MANAGER']), 2: ('PURCHASE_REQ', ['SUPERVISOR', 'PROCUREMENT_OFFICER']),
    3: ('PURCHASE_ORDER', ['FINANCE_MANAGER']), 4: ('DOCUMENT', ['SUPERVISOR']), 5: ('EXPENSE', ['SUPERVISOR', 'FINANCE_MANAGER']),
    6: ('QUOTATION', ['SALES_MANAGER']), 7: ('PAYMENT', ['FINANCE_MANAGER', 'CEO']),
}
AR, AA = [], []   # approval_requests, approval_actions
def approval(wf, etype, eid, requester, outcome, submitted, approved_steps=None, note=None):
    """outcome: APPROVED / PENDING / REJECTED / RETURNED / CANCELLED; approved_steps = จำนวนขั้นที่อนุมัติแล้ว (สำหรับ PENDING/REJECTED/RETURNED)"""
    steps = WF[wf][1]
    rid = len(AR) + 1
    t = submitted
    AA.append(dict(req=rid, step=1, action='SUBMIT', actor=requester, at=t, comment='ส่งคำขอ'))
    def approver(s):
        return EMPD[requester]['sup'] if steps[s] == 'SUPERVISOR' else ROLE_EMP[steps[s]]
    n_ok = len(steps) if outcome == 'APPROVED' else (approved_steps or 0)
    for s in range(n_ok):
        t = t + timedelta(hours=5 + 13 * s)
        AA.append(dict(req=rid, step=s + 1, action='APPROVE', actor=approver(s), at=t, comment='อนุมัติ'))
    completed = None
    if outcome in ('REJECTED', 'RETURNED'):
        t = t + timedelta(hours=6)
        AA.append(dict(req=rid, step=n_ok + 1, action='REJECT' if outcome == 'REJECTED' else 'RETURN', actor=approver(n_ok), at=t,
                       comment='ไม่อนุมัติ: ' + (note or 'ไม่เป็นไปตามนโยบาย') if outcome == 'REJECTED' else 'ส่งกลับแก้ไข: ' + (note or 'ข้อมูลไม่ครบ')))
        completed = t if outcome == 'REJECTED' else None
    if outcome == 'CANCELLED':
        t = t + timedelta(hours=3)
        AA.append(dict(req=rid, step=n_ok + 1, action='CANCEL', actor=requester, at=t, comment='ผู้ขอยกเลิกคำขอ'))
        completed = t
    if outcome == 'APPROVED':
        completed = t
    step_now = len(steps) if outcome == 'APPROVED' else min(n_ok + 1, len(steps))
    AR.append(dict(id=rid, wf=wf, etype=etype, eid=str(eid), req=requester, cur=step_now, status=outcome, note=note,
                   submitted=submitted, completed=completed))
    return rid

def check(cond, msg):
    if not cond:
        raise SystemExit('VALIDATION FAILED: ' + msg)

# ---------------------------------------------------------------- 1. master data
SUPPLIERS = [
    (1, 'S001', 'บริษัท ไอทีซัพพลายเซ็นเตอร์ จำกัด (สมมติ)', 'คุณวิชัย ใจซื่อ'),
    (2, 'S002', 'บริษัท เน็ตเวิร์คโซลูชั่นส์ไทย จำกัด (สมมติ)', 'คุณมาลี ศรีงาม'),
    (3, 'S003', 'ห้างหุ้นส่วนจำกัด ออฟฟิศมาร์ท (สมมติ)', 'คุณประยูร ทองสุข'),
    (4, 'S004', 'บริษัท คลาวด์โฮสติ้งเอเชีย จำกัด (สมมติ)', 'คุณอารีย์ วงศ์ทอง'),
    (5, 'S005', 'บริษัท เฟอร์นิเจอร์โมเดิร์น จำกัด (สมมติ)', 'คุณสมพร แก้วดี'),
    (6, 'S006', 'บริษัท อาคารสำนักงานตัวอย่าง จำกัด (สมมติ)', 'คุณนิพนธ์ อยู่เย็น'),
]
ITEM_CATS = [(1, 'อุปกรณ์คอมพิวเตอร์'), (2, 'อุปกรณ์เครือข่าย'), (3, 'วัสดุสำนักงาน'), (4, 'อะไหล่และอุปกรณ์เสริม')]
UNITS = [(1, 'ชิ้น'), (2, 'เครื่อง'), (3, 'กล่อง'), (4, 'รีม'), (5, 'เส้น'), (6, 'ชุด')]
ITEMS = [  # id, code, name, cat, unit, reorder, cost
    (1, 'IT-MOU-01', 'เมาส์ไร้สาย', 1, 1, 10, 450), (2, 'IT-KEY-01', 'คีย์บอร์ด USB', 1, 1, 10, 690),
    (3, 'IT-MON-24', 'จอมอนิเตอร์ 24 นิ้ว', 1, 2, 3, 4900), (4, 'IT-HDMI-2', 'สาย HDMI 2 เมตร', 4, 5, 15, 250),
    (5, 'NW-CAT6-3', 'สาย LAN CAT6 3 เมตร', 2, 5, 20, 120), (6, 'IT-HUB-C', 'USB-C Hub 7 in 1', 4, 1, 5, 1290),
    (7, 'IT-SSD-1T', 'SSD 1TB NVMe', 4, 1, 4, 2890), (8, 'IT-RAM-16', 'RAM 16GB DDR5', 4, 1, 4, 1990),
    (9, 'OF-A4-80', 'กระดาษ A4 80 แกรม', 3, 4, 20, 125), (10, 'OF-TON-1', 'ตลับหมึกเลเซอร์', 3, 1, 3, 2400),
    (11, 'OF-MKR-1', 'ปากกาไวท์บอร์ด (กล่อง 12 ด้าม)', 3, 3, 5, 240), (12, 'IT-HS-01', 'หูฟังพร้อมไมค์', 1, 1, 6, 890),
    (13, 'IT-CAM-01', 'เว็บแคม Full HD', 1, 1, 4, 1490), (14, 'NW-SW-08', 'สวิตช์เครือข่าย 8 พอร์ต', 2, 2, 2, 1850),
    (15, 'IT-UPS-BT', 'แบตเตอรี่ UPS 12V', 4, 1, 4, 950),
]
ITEMD = {i[0]: i for i in ITEMS}
WAREHOUSES = [(1, 'WH01', 'คลังสำนักงานใหญ่', 'ชั้น 2 อาคารจำลอง', 'E052'), (2, 'WH02', 'ห้องเก็บอุปกรณ์ไอที', 'ชั้น 5 ห้อง Server', 'E053')]
ASSET_CATS = [(1, 'คอมพิวเตอร์โน้ตบุ๊ก', 3), (2, 'เซิร์ฟเวอร์และอุปกรณ์เครือข่าย', 5), (3, 'เฟอร์นิเจอร์สำนักงาน', 10), (4, 'อุปกรณ์สำนักงาน', 5)]
DOC_CATS = [(1, 'นโยบายบริษัท'), (2, 'สัญญาและข้อตกลง'), (3, 'เอกสารโครงการ'), (4, 'แบบฟอร์มฝ่ายบุคคล'), (5, 'รายงานการประชุม')]
SERVICES = [  # id, code, name, unit, price
    (1, 'SV01', 'พัฒนาเว็บแอปพลิเคชัน', 'man-day', 12000), (2, 'SV02', 'พัฒนาแอปพลิเคชันมือถือ', 'man-day', 14000),
    (3, 'SV03', 'ออกแบบ UX/UI', 'man-day', 10000), (4, 'SV04', 'Data Engineering และ BI', 'man-day', 15000),
    (5, 'SV05', 'ดูแลระบบและซัพพอร์ตรายเดือน', 'เดือน', 50000), (6, 'SV06', 'ทดสอบระบบ (QA)', 'man-day', 8000),
    (7, 'SV07', 'ฝึกอบรมผู้ใช้งาน', 'ครั้ง', 25000), (8, 'SV08', 'License ซอฟต์แวร์ต่อปี', 'ชุด', 30000),
]
SVD = {s[0]: s for s in SERVICES}

# ---------------------------------------------------------------- 2. attendance & leave
def shift_of(e):
    if e['emp_id'] == 'E054': return 4
    if e['dept'] == 8: return 3
    if e['emp_id'] in ('E052', 'E053'): return 2
    return 1
SHIFT_TIME = {1: (9, 0, 18, 0, 15), 2: (8, 0, 17, 0, 10), 3: (10, 0, 19, 0, 15), 4: (13, 0, 17, 0, 10)}

LEAVE_BAL = []
for e in EMP:
    ann = 6 if e['hire'] < date(2026, 1, 1) else (3 if e['hire'] < date(2026, 7, 1) else 0)
    LEAVE_BAL += [(e['emp_id'], 1, 30), (e['emp_id'], 2, 3), (e['emp_id'], 3, ann)]
LEAVE_BAL.append(('E031', 4, 98))
BAL = {(x[0], x[1]): x[2] for x in LEAVE_BAL}

LEAVES_SPEC = [  # emp, type, start, end, status, reason, approved_steps(for PENDING/REJECTED)
    ('E031', 4, '2026-07-01', '2026-10-06', 'APPROVED', 'ลาคลอดบุตร', None),
    ('E023', 3, '2026-04-16', '2026-04-17', 'APPROVED', 'พักร้อนหลังสงกรานต์', None),
    ('E029', 1, '2026-06-08', '2026-06-09', 'APPROVED', 'ไข้หวัด', None),
    ('E013', 2, '2026-08-21', '2026-08-21', 'APPROVED', 'ติดต่อราชการ', None),
    ('E008', 3, '2026-09-14', '2026-09-16', 'APPROVED', 'พักผ่อนประจำปี', None),
    ('E042', 1, '2026-10-05', '2026-10-05', 'APPROVED', 'พบแพทย์', None),
    ('E025', 3, '2026-11-05', '2026-11-06', 'APPROVED', 'ธุระครอบครัวต่างจังหวัด', None),
    ('E033', 1, '2026-11-10', '2026-11-11', 'APPROVED', 'อาหารเป็นพิษ', None),
    ('E046', 2, '2026-11-13', '2026-11-13', 'APPROVED', 'ย้ายที่พัก', None),
    ('E012', 3, '2026-11-19', '2026-11-20', 'APPROVED', 'พักร้อน', None),
    ('E004', 1, '2026-11-24', '2026-11-24', 'APPROVED', 'ปวดศีรษะไมเกรน', None),
    ('E035', 3, '2026-11-26', '2026-11-27', 'APPROVED', 'พักร้อน', None),
    ('E030', 3, '2026-12-14', '2026-12-16', 'PENDING', 'พักร้อนปลายปี', 0),
    ('E041', 3, '2026-12-21', '2026-12-23', 'PENDING', 'เดินทางกับครอบครัว', 1),
    ('E047', 2, '2026-12-03', '2026-12-03', 'PENDING', 'ติดต่อธนาคาร', 0),
    ('E014', 3, '2026-12-28', '2026-12-30', 'PENDING', 'พักร้อนช่วงปีใหม่', 1),
    ('E036', 2, '2026-11-18', '2026-11-18', 'REJECTED', 'ธุระส่วนตัว', 0),
    ('E026', 3, '2026-10-26', '2026-10-30', 'REJECTED', 'ท่องเที่ยว', 0),
    ('E009', 3, '2026-12-08', '2026-12-09', 'CANCELLED', 'เปลี่ยนแผนการเดินทาง', None),
    ('E032', 1, '2026-12-01', '2026-12-01', 'DRAFT', 'นัดทำฟัน', None),
]
LEAVES = []
for i, (emp, lt, s, e_, st, reason, k) in enumerate(LEAVES_SPEC, 1):
    s, e_ = D(s), D(e_)
    check(s.year == e_.year, f'leave {i} crosses year')
    days = (e_ - s).days + 1 if lt == 4 else len(workdays(s, e_))
    check(days > 0, f'leave {i} has 0 working days')
    ar = None
    if st != 'DRAFT':
        sub = at(s - timedelta(days=7 if s > TODAY else 10), 10, 15)
        if lt == 1 and s <= TODAY: sub = at(s, 8, 30)                     # ลาป่วยแจ้งเช้าวันนั้น
        ar = approval(1, 'leave_requests', i, emp, st, sub, k, None if st != 'REJECTED' else 'ช่วงเวลาดังกล่าวทีมต้องส่งมอบงานลูกค้า')
    LEAVES.append(dict(id=i, emp=emp, lt=lt, s=s, e=e_, days=days, status=st, reason=reason, ar=ar))
used = defaultdict(Decimal)
for L in LEAVES:
    if L['status'] == 'APPROVED': used[(L['emp'], L['lt'])] += L['days']
for key, u in used.items():
    check(u <= BAL[key], f'leave over balance {key}: {u} > {BAL[key]}')
ON_LEAVE = {(L['emp'], d) for L in LEAVES if L['status'] == 'APPROVED' for d in workdays(L['s'], L['e'])}

ATT = []
NOV = workdays(date(2026, 11, 2), date(2026, 11, 27))
OT_MIN = defaultdict(int)
for e in EMP:
    if e['status'] != 'ACTIVE': continue
    sh = shift_of(e); sh_h, sh_m, en_h, en_m, grace = SHIFT_TIME[sh]
    for d in NOV:
        if e['hire'] > d: continue
        if (e['emp_id'], d) in ON_LEAVE:
            ATT.append(dict(emp=e['emp_id'], d=d, sh=sh, cin=None, cout=None, status='LEAVE', late=0, ot=0, loc=None, lat=None)); continue
        r = rng.random()
        if r < 0.02:
            ATT.append(dict(emp=e['emp_id'], d=d, sh=sh, cin=None, cout=None, status='ABSENT', late=0, ot=0, loc=None, lat=None)); continue
        start = at(d, sh_h, sh_m)
        if r < 0.13:
            late = rng.randint(grace + 1, 55); cin = start + timedelta(minutes=late); status = 'LATE'
        else:
            late = 0; cin = start + timedelta(minutes=rng.randint(-25, grace)); status = 'PRESENT'
        ot = rng.choice([30, 60, 90, 120, 180]) if (e['dept'] in (6, 7, 8) and rng.random() < 0.15) else 0
        OT_MIN[e['emp_id']] += ot
        cout = at(d, en_h, en_m) + timedelta(minutes=ot + rng.randint(0, 20))
        site = e['dept'] == 8 and rng.random() < 0.2
        loc = 'ไซต์ลูกค้า (จำลอง)' if site else 'สำนักงานใหญ่ (จำลอง)'
        base = (13.736717, 100.560919) if site else (13.756331, 100.501765)
        lat = (round(base[0] + rng.uniform(-0.0004, 0.0004), 6), round(base[1] + rng.uniform(-0.0004, 0.0004), 6))
        ATT.append(dict(emp=e['emp_id'], d=d, sh=sh, cin=cin, cout=cout, status=status, late=late, ot=ot, loc=loc, lat=lat))

# ---------------------------------------------------------------- 3. payroll
SET = dict(sso_rate=Decimal('0.05'), floor=1650, cap_wage=15000, cap=750, ot_mult=Decimal('1.5'), hours=Decimal('240'),
           personal=60000, exp_pct=Decimal('0.5'), exp_cap=100000)
BRACKETS = [(0, 150000, 0), (150000, 300000, 5), (300000, 500000, 10), (500000, 750000, 15), (750000, 1000000, 20),
            (1000000, 2000000, 25), (2000000, 5000000, 30), (5000000, None, 35)]
def sso(base):
    wage = min(max(base, SET['floor']), SET['cap_wage'])
    return min(baht(Decimal(wage) * SET['sso_rate']), SET['cap'])
def monthly_tax(base, sso_m):
    annual = Decimal(base * 12)
    taxable = annual - min(annual * SET['exp_pct'], SET['exp_cap']) - SET['personal'] - sso_m * 12
    tax = Decimal(0)
    for lo, hi, rate in BRACKETS:
        if taxable > lo:
            top = taxable if hi is None else min(taxable, hi)
            tax += (top - lo) * Decimal(rate) / 100
    return baht(tax / 12) if tax > 0 else 0

RUNS = [(1, 2026, 9, 'PAID_SIMULATED'), (2, 2026, 10, 'PAID_SIMULATED'), (3, 2026, 11, 'CALCULATED')]
ADJ = []  # id, emp, y, m, type, amount, desc, run_id, status
def add_adj(emp, y, m, t, amt, desc, run=None):
    ADJ.append([len(ADJ) + 1, emp, y, m, t, amt, desc, run, 'APPLIED' if run else 'PENDING'])
for rid, y, m, _ in RUNS:
    for e in EMP:
        if e['dept'] == 8 and active_on(e['emp_id'], date(y, m, 1)): add_adj(e['emp_id'], y, m, 'ALLOWANCE', 1500, 'ค่าเดินทางออกไซต์ลูกค้า', rid)
        if e['pos'] in (7, 8, 9) and active_on(e['emp_id'], date(y, m, 1)): add_adj(e['emp_id'], y, m, 'ALLOWANCE', 1000, 'ค่าโทรศัพท์', rid)
    add_adj('E029', y, m, 'DEDUCTION', 2000, 'ผ่อนชำระเงินกู้สวัสดิการ (จำลอง)', rid)
for emp, amt in (('E017', 8000), ('E024', 6000), ('E028', 6000), ('E041', 4000)):
    add_adj(emp, 2026, 9, 'BONUS', amt, 'โบนัสส่งมอบโครงการ P010', 1)
for m, rid in ((10, 2), (11, 3)):
    for emp, amt in (('E012', 6500), ('E013', 4200), ('E014', 3100), ('E015', 1800), ('E011', 9000)):
        add_adj(emp, 2026, m, 'COMMISSION', amt + (m - 10) * 500, f'ค่าคอมมิชชันยอดขายเดือน {m}/2026', rid)
for emp, amt in (('E021', 20000), ('E023', 15000), ('E040', 15000), ('E016', 20000)):
    add_adj(emp, 2026, 12, 'BONUS', amt, 'โบนัสปลายปี (รออนุมัติรอบธันวาคม)')
add_adj('E030', 2026, 12, 'DEDUCTION', 500, 'ค่าบัตรพนักงานทดแทน')
ADJ_BY = defaultdict(lambda: defaultdict(int))
for a in ADJ:
    if a[7]: ADJ_BY[(a[7], a[1])][a[4]] += a[5]

SLIPS = []
for rid, y, m, st in RUNS:
    last = (date(y, m + 1, 1) if m < 12 else date(y + 1, 1, 1)) - timedelta(days=1)
    for e in EMP:
        emp = e['emp_id']
        if not active_on(emp, last) or (e['status'] == 'SUSPENDED' and m == 11): continue
        base = salary_on(emp, last)                       # กติกา: effective_date ล่าสุดที่ <= วันสุดท้ายของงวด
        if base is None: continue
        ad = ADJ_BY[(rid, emp)]
        ot_pay = baht(Decimal(base) / SET['hours'] * SET['ot_mult'] * Decimal(OT_MIN[emp]) / 60) if m == 11 else 0
        s = sso(base); tax = monthly_tax(base, s)
        gross = base + ot_pay + ad['ALLOWANCE'] + ad['BONUS'] + ad['COMMISSION']
        net = gross - s - tax - ad['DEDUCTION']
        check(net > 0, f'net <= 0 {emp} {m}')
        SLIPS.append(dict(id=len(SLIPS) + 1, run=rid, emp=emp, base=base, ot=ot_pay, allow=ad['ALLOWANCE'], bonus=ad['BONUS'],
                          comm=ad['COMMISSION'], ded=ad['DEDUCTION'], sso=s, tax=tax, gross=gross, net=net))
applied_emps = {(a[7], a[1]) for a in ADJ if a[7]}
slip_emps = {(s['run'], s['emp']) for s in SLIPS}
check(applied_emps <= slip_emps, f'adjustment applied without payslip: {applied_emps - slip_emps}')

# ---------------------------------------------------------------- 4. projects: milestones, tasks, time entries
MILESTONES = [  # id, project, name, due, completed, status
    (1, 'P001', 'วิเคราะห์ความต้องการและออกแบบระบบ', '2026-03-31', '2026-03-27', 'DONE'),
    (2, 'P001', 'ระบบรับ-จ่ายสินค้าและสต็อก (Phase 1)', '2026-08-31', '2026-09-04', 'DONE'),
    (3, 'P001', 'รายงานและเชื่อมต่อ ERP ลูกค้า', '2026-12-15', None, 'PENDING'),
    (4, 'P001', 'UAT และ Go-live', '2027-01-31', None, 'PENDING'),
    (5, 'P002', 'ออกแบบ UX/UI และ Prototype', '2026-05-15', '2026-05-14', 'DONE'),
    (6, 'P002', 'แอปเวอร์ชัน Beta', '2026-09-30', '2026-10-02', 'DONE'),
    (7, 'P002', 'เผยแพร่บน App Store / Play Store', '2026-12-20', None, 'PENDING'),
    (8, 'P003', 'ออกแบบเว็บไซต์ใหม่', '2025-08-15', '2025-08-12', 'DONE'),
    (9, 'P003', 'ส่งมอบเว็บไซต์และ CMS', '2025-12-15', '2025-12-12', 'DONE'),
    (10, 'P004', 'ระบบจองคิวออนไลน์', '2026-03-31', '2026-04-10', 'DONE'),
    (11, 'P004', 'ระบบเวชระเบียนอิเล็กทรอนิกส์', '2026-07-31', None, 'LATE'),
    (12, 'P004', 'เชื่อมต่อระบบห้องยาและการเงิน', '2026-09-30', None, 'LATE'),
    (13, 'P005', 'เก็บความต้องการ Dashboard ผู้บริหาร', '2027-02-15', None, 'PENDING'),
    (14, 'P007', 'ดูแลระบบไตรมาส 1-3', '2026-09-30', '2026-09-30', 'DONE'),
    (15, 'P007', 'ดูแลระบบไตรมาส 4', '2026-12-31', None, 'PENDING'),
    (16, 'P008', 'ระบบขายหน้าร้าน (POS) ต้นแบบ', '2026-06-30', '2026-07-08', 'DONE'),
    (17, 'P008', 'เชื่อมต่อเครื่องพิมพ์ใบเสร็จและสต็อก', '2026-12-31', None, 'PENDING'),
    (18, 'P009', 'ระบบยื่นใบลาและเงินเดือนออนไลน์', '2026-12-31', None, 'PENDING'),
    (19, 'P010', 'ออกแบบ API และ Security', '2025-04-15', '2025-04-11', 'DONE'),
    (20, 'P010', 'ส่งมอบ API Gateway', '2025-08-31', '2025-08-29', 'DONE'),
]
MSD = {m[0]: m for m in MILESTONES}
def members(pid, on=None, open_only=False):
    out = []
    for a in ASSIGN:
        if a[1] != pid: continue
        s, e_ = D(a[4]), (D(a[5]) if a[5] else None)
        if open_only and e_ is not None: continue
        if on and not (s <= on and (e_ is None or on <= e_)): continue
        out.append(a[0])
    return out
TASK_TEMPLATES = {
    'P001': [(1, 'เก็บ Requirement กับฝ่ายคลังสินค้า', 'DONE'), (1, 'ออกแบบฐานข้อมูลสต็อก', 'DONE'), (2, 'API รับสินค้าเข้า', 'DONE'),
             (2, 'หน้าจอเบิกจ่ายสินค้า', 'DONE'), (3, 'รายงานสินค้าคงเหลือรายวัน', 'IN_PROGRESS'), (3, 'เชื่อมต่อ ERP ลูกค้าผ่าน REST', 'IN_PROGRESS'),
             (3, 'ทดสอบประสิทธิภาพการค้นหา', 'REVIEW'), (4, 'เตรียมแผน UAT', 'TODO'), (4, 'คู่มือผู้ใช้', 'TODO')],
    'P002': [(5, 'Wireframe หน้าสมาชิก', 'DONE'), (5, 'Design System แอป', 'DONE'), (6, 'ระบบสะสมแต้ม', 'DONE'),
             (6, 'Push Notification', 'DONE'), (7, 'แก้ไขบั๊กจาก Beta', 'IN_PROGRESS'), (7, 'เตรียมเอกสาร Store Listing', 'TODO'),
             (7, 'ทดสอบบนอุปกรณ์จริง 10 รุ่น', 'REVIEW')],
    'P003': [(8, 'ออกแบบหน้าแรกและเมนู', 'DONE'), (8, 'ตั้งค่า CMS', 'DONE'), (9, 'ย้ายข้อมูลบทความเดิม', 'DONE'), (9, 'ทดสอบ SEO', 'DONE')],
    'P004': [(10, 'ระบบจองคิวผ่านเว็บ', 'DONE'), (10, 'SMS แจ้งเตือนคิว (จำลอง)', 'DONE'), (11, 'บันทึกการตรวจรักษา', 'IN_PROGRESS'),
             (11, 'สิทธิ์การเข้าถึงเวชระเบียน', 'REVIEW'), (12, 'เชื่อมต่อระบบห้องยา', 'IN_PROGRESS'), (12, 'เชื่อมต่อระบบการเงิน', 'TODO'),
             (12, 'ทดสอบความปลอดภัยข้อมูลผู้ป่วย', 'TODO')],
    'P005': [(13, 'สัมภาษณ์ผู้บริหารเรื่อง KPI', 'TODO')],
    'P007': [(14, 'อัปเดตแพตช์ความปลอดภัย Q3', 'DONE'), (15, 'สำรองข้อมูลและทดสอบกู้คืน Q4', 'IN_PROGRESS'), (15, 'รายงานสรุปการดูแลระบบ', 'TODO')],
    'P008': [(16, 'หน้าจอขายหน้าร้าน', 'DONE'), (17, 'เชื่อมต่อเครื่องพิมพ์ใบเสร็จ', 'TODO')],
    'P009': [(18, 'หน้าจอยื่นใบลาออนไลน์', 'IN_PROGRESS'), (18, 'หน้าจอสลิปเงินเดือน', 'TODO'), (18, 'ทดสอบสิทธิ์ตาม Role', 'TODO')],
    'P010': [(19, 'ออกแบบ OAuth2 และ Rate limit', 'DONE'), (20, 'ทดสอบโหลด API', 'DONE'), (20, 'เอกสาร API สำหรับพันธมิตร', 'DONE')],
}
TASKS = []
for pid, tlist in TASK_TEMPLATES.items():
    for order, (mid, title, st) in enumerate(tlist, 1):
        due = D(MSD[mid][3]); start = due - timedelta(days=rng.randint(14, 45))
        cand = [m for m in members(pid) if EMPD[m]['pos'] not in (9,)] or members(pid)
        assignee = rng.choice(cand) if cand else None
        if st != 'DONE' and assignee:
            opens = [m for m in members(pid, open_only=True) if EMPD[m]['pos'] not in (9,)]
            assignee = rng.choice(opens) if opens else assignee
        prog = {'DONE': 100, 'REVIEW': 90, 'IN_PROGRESS': rng.choice([30, 50, 70]), 'TODO': 0}[st]
        pri = rng.choice(['LOW', 'MEDIUM', 'MEDIUM', 'HIGH', 'URGENT' if pid == 'P004' else 'HIGH'])
        TASKS.append(dict(id=len(TASKS) + 1, pid=pid, mid=mid, title=title, emp=assignee, st=st, pri=pri, s=start, due=due, prog=prog, order=order))

TIME = []
for a in ASSIGN:
    emp, pid, role, alloc, s, e_ = a
    s = D(s); e_ = D(e_) if e_ else TODAY
    window = [d for d in workdays(max(s, date(2026, 10, 1)), min(e_, TODAY))]
    if pid in ('P003', 'P010', 'P006'):
        window = workdays(max(s, D(PROJ[pid][7]) - timedelta(days=20)), min(e_, D(PROJ[pid][7])))[:6]
    tasks_here = [t for t in TASKS if t['pid'] == pid and t['emp'] == emp]
    for d in window[::4][:8]:
        hrs = Decimal(alloc) / 100 * 8
        hrs = max(Decimal('0.5'), (hrs * 2).quantize(Decimal('1'), rounding=ROUND_HALF_UP) / 2)
        t = rng.choice(tasks_here)['id'] if tasks_here else None
        TIME.append(dict(id=len(TIME) + 1, emp=emp, pid=pid, task=t, d=d, hrs=hrs, desc=f'{role}: งานตามแผนสัปดาห์'))
for t in TIME:   # กติกา Service: ผู้บันทึกเวลาต้องเป็นสมาชิกโครงการ ณ วันที่บันทึก
    check(any(a[0] == t['emp'] and a[1] == t['pid'] and D(a[4]) <= t['d'] and (a[5] is None or t['d'] <= D(a[5])) for a in ASSIGN), f'time entry outside assignment {t}')

# ---------------------------------------------------------------- 5. CRM
CONTACT_NAMES = ['คุณอนันต์ พรหมวงศ์', 'คุณสุนันทา แก้วใส', 'คุณเกียรติศักดิ์ บุญรอด', 'คุณพรทิพย์ ศรีทอง', 'คุณวิทยา มั่งมี',
                 'คุณจันทร์เพ็ญ ดวงดี', 'คุณสมบัติ รุ่งโรจน์', 'คุณอรอุมา ชื่นใจ', 'คุณไพโรจน์ สุขใจ', 'คุณศศิธร แสงจันทร์',
                 'คุณบุญชัย วงศ์สวัสดิ์', 'คุณนิตยา ทองประเสริฐ', 'คุณธนา ศรีสวัสดิ์', 'คุณวาสนา มีโชค', 'คุณประเสริฐ ใจงาม',
                 'คุณรุ่งนภา บัวทอง', 'คุณสุทธิพงษ์ ศักดิ์ดี', 'คุณกนกพร ทองอยู่', 'คุณอำนาจ เพชรดี', 'คุณปิยนุช สมหวัง']
CONTACTS = []
for c in core.CUSTOMERS:
    for k, title in enumerate(('ผู้จัดการฝ่ายไอที', 'เจ้าหน้าที่จัดซื้อ')):
        i = len(CONTACTS) + 1
        CONTACTS.append((i, c[0], CONTACT_NAMES[i - 1], title, f'contact{i:02d}@{c[1].lower()}.example.test', f'081-000-{i:04d}', k == 0))
LEADS = [  # id, company, contact, source, status, owner, converted_customer, created
    (1, 'บริษัท ฟินเทคพาร์ทเนอร์ส จำกัด (สมมติ)', 'คุณธนา ศรีสวัสดิ์', 'งานสัมมนา', 'CONVERTED', 'E012', 9, '2024-10-02'),
    (2, 'บริษัท ฟู้ดมาร์ทเชน จำกัด (สมมติ)', 'คุณวาสนา มีโชค', 'เว็บไซต์', 'CONVERTED', 'E013', 8, '2025-11-15'),
    (3, 'บริษัท นอร์ทเทิร์นทราเวล จำกัด (สมมติ)', 'คุณสมชาย ทัวร์ดี', 'แนะนำโดยลูกค้า', 'QUALIFIED', 'E014', None, '2026-09-20'),
    (4, 'โรงเรียนนานาชาติตัวอย่าง (สมมติ)', 'คุณแพรวา ครูดี', 'เว็บไซต์', 'CONTACTED', 'E015', None, '2026-10-11'),
    (5, 'บริษัท ขนส่งด่วนพิเศษ จำกัด (สมมติ)', 'คุณวีระ รถเร็ว', 'Cold call', 'NEW', 'E012', None, '2026-11-20'),
    (6, 'บริษัท ฟาร์มอัจฉริยะ จำกัด (สมมติ)', 'คุณชาวนา ทันสมัย', 'งานแสดงสินค้า', 'LOST', 'E013', None, '2026-03-08'),
    (7, 'คลินิกทันตกรรมยิ้มสวย (สมมติ)', 'คุณฟันดี ยิ้มแย้ม', 'Facebook Ads', 'CONTACTED', 'E014', None, '2026-10-29'),
    (8, 'บริษัท พลังงานทดแทนไทย จำกัด (สมมติ)', 'คุณแสงอาทิตย์ ส่องฟ้า', 'แนะนำโดยลูกค้า', 'QUALIFIED', 'E011', None, '2026-08-17'),
    (9, 'สหกรณ์ออมทรัพย์ตัวอย่าง (สมมติ)', 'คุณออม ประหยัด', 'เว็บไซต์', 'NEW', 'E015', None, '2026-11-25'),
    (10, 'บริษัท ร้านหนังสือดิจิทัล จำกัด (สมมติ)', 'คุณอักษร รักอ่าน', 'งานสัมมนา', 'LOST', 'E012', None, '2026-02-14'),
]
OPPS = [  # id, customer, lead, title, stage, value, prob, close, owner, project
    (1, 9, 1, 'API Gateway สำหรับพันธมิตร', 'WON', 950000, 100, '2025-01-10', 'E012', 'P010'),
    (2, 3, None, 'ปรับปรุงเว็บไซต์องค์กร', 'WON', 850000, 100, '2025-05-20', 'E013', 'P003'),
    (3, 1, None, 'ระบบ WMS ออนไลน์', 'WON', 3500000, 100, '2026-01-20', 'E011', 'P001'),
    (4, 2, None, 'แอปสมาชิกและสะสมแต้ม', 'WON', 2200000, 100, '2026-03-18', 'E012', 'P002'),
    (5, 4, None, 'ระบบจองคิวและเวชระเบียน', 'WON', 4800000, 100, '2025-09-15', 'E011', 'P004'),
    (6, 7, None, 'สัญญาดูแลระบบรายปี 2026', 'WON', 600000, 100, '2025-12-20', 'E014', 'P007'),
    (7, 8, 2, 'ระบบ POS ร้านค้าปลีก', 'WON', 1900000, 100, '2026-02-10', 'E013', 'P008'),
    (8, 5, None, 'Data Warehouse และ Dashboard', 'WON', 1500000, 100, '2026-10-30', 'E015', 'P005'),
    (9, 6, None, 'ระบบ e-Learning', 'LOST', 1200000, 0, '2026-03-31', 'E014', None),
    (10, 1, None, 'ขยายระบบ WMS ไปคลังภูมิภาค', 'NEGOTIATION', 1800000, 70, '2026-12-20', 'E011', None),
    (11, 7, None, 'Dashboard พลังงานแบบเรียลไทม์', 'PROPOSAL', 950000, 50, '2027-01-31', 'E014', None),
    (12, 2, None, 'ระบบ CRM สำหรับสาขา', 'QUALIFICATION', 1300000, 30, '2027-03-31', 'E012', None),
    (13, 10, None, 'เว็บไซต์จองทัวร์', 'PROSPECT', 700000, 10, '2027-04-30', 'E015', None),
]
QUOTES = [  # id, no, opp, customer, issue, valid, status, creator, items[(service, desc, qty, price)], approval outcome
    (1, 'QT-2025-001', 1, 9, '2024-12-20', '2025-01-19', 'ACCEPTED', 'E012', [(1, 'พัฒนา API Gateway', 60, 12000), (6, 'ทดสอบระบบ', 25, 8000), (7, 'อบรมทีมพันธมิตร', 2, 25000), (8, 'License ต่อปี', 1, 30000)], None),
    (2, 'QT-2025-014', 2, 3, '2025-05-05', '2025-06-04', 'ACCEPTED', 'E013', [(3, 'ออกแบบ UX/UI', 20, 10000), (1, 'พัฒนาเว็บไซต์และ CMS', 50, 12000), (7, 'อบรมผู้ดูแลเนื้อหา', 2, 25000)], None),
    (3, 'QT-2026-002', 3, 1, '2026-01-08', '2026-02-07', 'ACCEPTED', 'E011', [(1, 'พัฒนาระบบ WMS', 230, 12000), (6, 'ทดสอบระบบ', 60, 8000), (7, 'อบรมผู้ใช้', 2, 25000), (8, 'License ต่อปี', 1, 30000)], 'APPROVED'),
    (4, 'QT-2026-005', 4, 2, '2026-03-02', '2026-04-01', 'ACCEPTED', 'E012', [(2, 'พัฒนาแอปมือถือ', 130, 14000), (3, 'ออกแบบ UX/UI', 30, 10000), (6, 'ทดสอบระบบ', 12, 8000), (7, 'อบรม', 1, 4000)], 'APPROVED'),
    (5, 'QT-2026-007', 7, 8, '2026-01-25', '2026-02-24', 'ACCEPTED', 'E013', [(1, 'พัฒนาระบบ POS', 130, 12000), (6, 'ทดสอบระบบ', 30, 8000), (8, 'License ต่อปี', 2, 30000)], 'APPROVED'),
    (6, 'QT-2026-011', 10, 1, '2026-11-10', '2026-12-10', 'SENT', 'E011', [(1, 'ขยายระบบ WMS', 120, 12000), (6, 'ทดสอบระบบ', 30, 8000), (7, 'อบรมผู้ใช้สาขา', 4, 25000), (8, 'License เพิ่ม', 2, 30000)], 'APPROVED'),
    (7, 'QT-2026-012', 11, 7, '2026-11-24', '2026-12-24', 'DRAFT', 'E014', [(4, 'Data Engineering', 45, 15000), (3, 'ออกแบบ Dashboard', 20, 10000)], 'PENDING'),
    (8, 'QT-2026-004', 9, 6, '2026-02-01', '2026-03-02', 'REJECTED', 'E014', [(1, 'พัฒนาระบบ e-Learning', 80, 12000), (7, 'อบรม', 4, 25000)], 'APPROVED'),
    (9, 'QT-2026-009', 8, 5, '2026-10-12', '2026-11-11', 'ACCEPTED', 'E015', [(4, 'Data Warehouse และ Dashboard', 90, 15000), (7, 'อบรมผู้บริหาร', 6, 25000)], 'APPROVED'),
]
Q_AR = {}
for qt in QUOTES:
    if qt[9]:
        Q_AR[qt[0]] = approval(6, 'quotations', qt[0], qt[7], qt[9], at(D(qt[4]) - timedelta(days=1), 14, 0), 0)
CONTRACTS = [  # id, no, customer, project, quotation, start, end, value, status
    (1, 'CT-2025-001', 9, 'P010', 1, '2025-01-15', '2025-08-31', 950000, 'COMPLETED'),
    (2, 'CT-2025-007', 3, 'P003', 2, '2025-06-01', '2025-12-15', 850000, 'COMPLETED'),
    (3, 'CT-2025-011', 4, 'P004', None, '2025-10-01', '2026-09-30', 4800000, 'ACTIVE'),
    (4, 'CT-2025-012', 7, 'P007', None, '2026-01-01', '2026-12-31', 600000, 'ACTIVE'),
    (5, 'CT-2026-001', 1, 'P001', 3, '2026-02-01', '2027-01-31', 3500000, 'ACTIVE'),
    (6, 'CT-2026-003', 8, 'P008', 5, '2026-03-01', '2026-12-31', 1900000, 'ACTIVE'),
    (7, 'CT-2026-004', 2, 'P002', 4, '2026-04-01', '2026-12-31', 2200000, 'ACTIVE'),
    (8, 'CT-2026-009', 5, 'P005', 9, '2027-01-04', '2027-06-30', 1500000, 'DRAFT'),
]
INTERACT = []
types = ['CALL', 'EMAIL', 'MEETING', 'NOTE']
subjects = ['ติดตามความคืบหน้าโครงการ', 'นัดประชุมสรุปความต้องการ', 'ส่งใบเสนอราคาฉบับปรับปรุง', 'แจ้งกำหนดการส่งมอบงาน',
            'สอบถามการต่อสัญญาดูแลระบบ', 'สรุปผลการทดสอบ UAT', 'แจ้งปัญหาการใช้งานเบื้องต้น', 'บันทึกความต้องการเพิ่มเติม']
for c in core.CUSTOMERS:
    owner = {1: 'E011', 2: 'E012', 3: 'E013', 4: 'E011', 5: 'E015', 6: 'E014', 7: 'E014', 8: 'E013', 9: 'E012', 10: 'E015'}[c[0]]
    for k in range(3):
        cid = [x for x in CONTACTS if x[1] == c[0]][k % 2][0]
        dd = TODAY - timedelta(days=rng.randint(3, 200))
        INTERACT.append((len(INTERACT) + 1, c[0], cid, owner, rng.choice(types), rng.choice(subjects),
                         'บันทึกการติดต่อ (ข้อมูลสมมติ)', at(dd, rng.randint(9, 16), rng.choice([0, 15, 30, 45]))))

# ---------------------------------------------------------------- 6. procurement & inventory
PRS = [  # id, no, requester, dept, project, date, status, note, items[(item, desc, qty, est)], approval(outcome, steps)
    (1, 'PR-2026-001', 'E021', 6, 'P001', '2026-02-10', 'ORDERED', 'อุปกรณ์ทีมพัฒนา WMS', [(3, None, 6, 4900), (1, None, 10, 450), (2, None, 10, 690)], ('APPROVED', None)),
    (2, 'PR-2026-002', 'E045', 8, None, '2026-05-04', 'ORDERED', 'อุปกรณ์เครือข่ายห้อง Server', [(5, None, 40, 120), (14, None, 3, 1850), (15, None, 6, 950)], ('APPROVED', None)),
    (3, 'PR-2026-003', 'E003', 2, None, '2026-08-18', 'ORDERED', 'วัสดุสำนักงานไตรมาส 3', [(9, None, 50, 125), (10, None, 4, 2400), (11, None, 10, 240)], ('APPROVED', None)),
    (4, 'PR-2026-004', 'E040', 7, 'P004', '2026-10-20', 'ORDERED', 'อุปกรณ์ทดสอบระบบ', [(12, None, 6, 890), (13, None, 4, 1490), (6, None, 6, 1290)], ('APPROVED', None)),
    (5, 'PR-2026-005', 'E022', 6, 'P002', '2026-11-16', 'PENDING', 'อุปกรณ์อัปเกรดเครื่องนักพัฒนา', [(7, None, 6, 2890), (8, None, 6, 1990)], ('PENDING', 1)),
    (6, 'PR-2026-006', 'E013', 4, None, '2026-09-08', 'REJECTED', 'จอแสดงผลห้องประชุมลูกค้า', [(None, 'จอทีวี 65 นิ้ว', 1, 32000)], ('REJECTED', 0)),
    (7, 'PR-2026-007', 'E047', 8, None, '2026-11-25', 'DRAFT', 'ค่าติดตั้งสาย LAN ชั้น 3', [(None, 'บริการเดินสาย LAN 20 จุด', 1, 18000)], None),
]
PR_AR = {}
for pr in PRS:
    if pr[9]:
        PR_AR[pr[0]] = approval(2, 'purchase_requisitions', pr[0], pr[2], pr[9][0], at(D(pr[5]), 11, 0), pr[9][1],
                                'งบประมาณไตรมาสนี้ไม่เพียงพอ' if pr[9][0] == 'REJECTED' else None)
POS_ = [  # id, no, pr, supplier, order_date, expected, status, creator, items[(item, desc, qty, price)]
    (1, 'PO-2026-001', 1, 1, '2026-02-16', '2026-02-23', 'RECEIVED', 'E050', [(3, None, 6, 4800), (1, None, 10, 440), (2, None, 10, 680)]),
    (2, 'PO-2026-002', 2, 2, '2026-05-08', '2026-05-15', 'RECEIVED', 'E051', [(5, None, 40, 115), (14, None, 3, 1800), (15, None, 6, 930)]),
    (3, 'PO-2026-003', 3, 3, '2026-08-24', '2026-08-28', 'RECEIVED', 'E050', [(9, None, 50, 120), (10, None, 4, 2350), (11, None, 10, 235)]),
    (4, 'PO-2026-004', 4, 1, '2026-10-26', '2026-11-30', 'PARTIAL_RECEIVED', 'E051', [(12, None, 6, 870), (13, None, 4, 1450), (6, None, 6, 1250)]),
    (5, 'PO-2026-005', None, 4, '2026-11-20', '2026-12-05', 'SENT', 'E050', [(None, 'Cloud server ปี 2027 (จำลอง)', 1, 96000)]),
]
PO_AR = {p[0]: approval(3, 'purchase_orders', p[0], p[7], 'APPROVED', at(D(p[4]) - timedelta(days=1), 13, 0)) for p in POS_}
PO_ITEMS = []
for p in POS_:
    for it, desc, qty, price in p[8]:
        PO_ITEMS.append(dict(id=len(PO_ITEMS) + 1, po=p[0], item=it, desc=desc or ITEMD[it][2], qty=qty, price=price))
GRS = [  # id, no, po, warehouse, date, receiver, lines {po_item: qty}
    (1, 'GR-2026-001', 1, 1, '2026-02-23', 'E052', None),
    (2, 'GR-2026-002', 2, 2, '2026-05-15', 'E053', None),
    (3, 'GR-2026-003', 3, 1, '2026-08-28', 'E052', None),
    (4, 'GR-2026-004', 4, 2, '2026-11-24', 'E053', {12: 4, 13: 4}),   # รับบางส่วน: หูฟังรับ 4 จาก 6, เว็บแคมครบ, USB-C hub ยังไม่มา
]
GR_ITEMS = []
for g in GRS:
    for pi in [x for x in PO_ITEMS if x['po'] == g[2]]:
        qty = pi['qty'] if g[6] is None else g[6].get(pi['item'])
        if qty:
            GR_ITEMS.append(dict(id=len(GR_ITEMS) + 1, gr=g[0], po_item=pi['id'], item=pi['item'], qty=qty, wh=g[3], d=D(g[4]), by=g[5]))
STOCK = []   # item, wh, type, qty, ts, group, gr_item, project, by, note
def stock(item, wh, typ, qty, ts, grp=None, gri=None, pid=None, by=None, note=None):
    STOCK.append(dict(id=len(STOCK) + 1, item=item, wh=wh, typ=typ, qty=qty, ts=ts, grp=grp, gri=gri, pid=pid, by=by, note=note))
for gi in GR_ITEMS:
    stock(gi['item'], gi['wh'], 'RECEIVE', gi['qty'], at(gi['d'], 14, 0), gri=gi['id'], by=gi['by'], note='รับสินค้าจากใบสั่งซื้อ')
OPENING = [(1, 1, 15), (2, 1, 15), (3, 1, 4), (4, 1, 30), (5, 1, 10), (6, 1, 8), (7, 2, 6), (8, 2, 6), (9, 1, 30),
           (10, 1, 1), (11, 1, 5), (12, 1, 6), (14, 2, 1), (15, 2, 4)]  # ยอดยกมาต้นปี (ADJUST_IN); ตลับหมึกและเว็บแคมตั้งใจให้ต่ำกว่าจุดสั่งซื้อ
for it, wh, qty in OPENING:
    stock(it, wh, 'ADJUST_IN', qty, at(date(2026, 1, 5), 10, 0), by='E052', note='ยอดยกมาต้นปี 2026')
ISSUES = [(3, 1, 6, '2026-02-25', 'P001'), (1, 1, 8, '2026-02-25', 'P001'), (2, 1, 8, '2026-02-25', 'P001'), (14, 2, 2, '2026-05-18', None),
          (5, 2, 30, '2026-05-18', None), (9, 1, 35, '2026-09-01', None), (10, 1, 2, '2026-09-15', None), (12, 2, 3, '2026-11-25', 'P004'),
          (13, 2, 3, '2026-11-25', 'P004'), (4, 1, 12, '2026-10-02', 'P007'), (15, 2, 3, '2026-06-10', None)]
for it, wh, qty, d, pid in ISSUES:
    stock(it, wh, 'ISSUE', qty, at(D(d), 15, 0), pid=pid, by='E052' if wh == 1 else 'E053', note='เบิกใช้งาน' + (f' โครงการ {pid}' if pid else ''))
gid = str(uuid.UUID(int=rng.getrandbits(128)))
stock(1, 1, 'TRANSFER_OUT', 2, at(date(2026, 6, 3), 10, 0), grp=gid, by='E052', note='โอนไปห้องเก็บอุปกรณ์ไอที')
stock(1, 2, 'TRANSFER_IN', 2, at(date(2026, 6, 3), 10, 30), grp=gid, by='E053', note='รับโอนจากคลังสำนักงานใหญ่')
def bal(item, wh):
    s = 0
    for x in STOCK:
        if x['item'] == item and x['wh'] == wh:
            s += x['qty'] if x['typ'] in ('RECEIVE', 'TRANSFER_IN', 'ADJUST_IN') else -x['qty']
    return s
# ตรวจนับคลัง WH01 (CLOSED) พบ A4 ขาด 1 รีม -> ปรับยอด ADJUST_OUT
COUNT_ITEMS = [1, 2, 4, 9, 10, 11]
COUNT_LINES = []
for it in COUNT_ITEMS:
    sysq = bal(it, 1); counted = sysq - 1 if it == 9 else sysq
    COUNT_LINES.append((len(COUNT_LINES) + 1, it, sysq, counted))
stock(9, 1, 'ADJUST_OUT', 1, at(date(2026, 11, 20), 17, 0), by='E052', note='ปรับยอดตามผลตรวจนับ SC-2026-002')
for it in ITEMD:
    for wh in (1, 2):
        check(bal(it, wh) >= 0, f'negative stock item {it} wh {wh}')
low = [it for it in ITEMD if bal(it, 1) + bal(it, 2) < ITEMD[it][5]]
check(low, 'ต้องมีสินค้าต่ำกว่าจุดสั่งซื้ออย่างน้อย 1 รายการ')

# ---------------------------------------------------------------- 7. accounting
def po_total(po): return sum(baht(Decimal(x['qty']) * x['price']) for x in PO_ITEMS if x['po'] == po)
def gr_total(po): return sum(baht(Decimal(gi['qty']) * next(x['price'] for x in PO_ITEMS if x['id'] == gi['po_item'])) for gi in GR_ITEMS if
                               next(x['po'] for x in PO_ITEMS if x['id'] == gi['po_item']) == po)
BILLS = [  # id, no, supplier, po, date, due, amount, status
    (1, 'INV-S001-0216', 1, 1, '2026-02-23', '2026-03-24', gr_total(1), 'PAID'),
    (2, 'NS-2026-0515', 2, 2, '2026-05-15', '2026-06-14', gr_total(2), 'PAID'),
    (3, 'OM-2026-0828', 3, 3, '2026-08-28', '2026-09-27', gr_total(3), 'PAID'),
    (4, 'INV-S001-1124', 1, 4, '2026-11-24', '2026-12-24', gr_total(4), 'OPEN'),
    (5, 'RENT-2026-09', 6, None, '2026-09-01', '2026-09-05', 120000, 'PAID'),
    (6, 'RENT-2026-10', 6, None, '2026-10-01', '2026-10-05', 120000, 'PAID'),
    (7, 'RENT-2026-11', 6, None, '2026-11-01', '2026-11-05', 120000, 'PARTIAL'),
    (8, 'CLOUD-2026-Q4', 4, None, '2026-10-01', '2026-10-31', 45000, 'CANCELLED'),
]
VOUCHERS = []   # id, no, bill, supplier, date, amount, method, approval
for b in BILLS:
    if b[7] in ('PAID', 'PARTIAL'):
        amt = b[6] if b[7] == 'PAID' else 60000
        pay = D(b[5]) - timedelta(days=2)
        vid = len(VOUCHERS) + 1
        ar = approval(7, 'payment_vouchers', vid, 'E008', 'APPROVED', at(pay - timedelta(days=2), 10, 0))
        VOUCHERS.append((vid, f'PV-2026-{vid:03d}', b[0], b[2], pay, amt, 'TRANSFER', ar))
vid = len(VOUCHERS) + 1   # ใบสำคัญจ่ายที่รออนุมัติขั้นที่ 2 (CEO)
VOUCHERS.append((vid, f'PV-2026-{vid:03d}', 4, 1, date(2026, 11, 27), BILLS[3][6], 'TRANSFER',
                 approval(7, 'payment_vouchers', vid, 'E008', 'PENDING', at(date(2026, 11, 26), 10, 0), 1)))
PENDING_VOUCHER = vid

INVOICES = []   # id, no, customer, project, contract, milestone, issue, due, desc, subtotal, vat, total, status
def inv(no, cust, pid, ct, ms, issue, due, desc, sub, status):
    vat = baht(Decimal(sub) * Decimal('0.07'))
    INVOICES.append(dict(id=len(INVOICES) + 1, no=no, cust=cust, pid=pid, ct=ct, ms=ms, issue=D(issue), due=D(due), desc=desc, sub=sub, vat=vat, total=sub + vat, status=status))
inv('IV-2025-0031', 9, 'P010', 1, 19, '2025-04-15', '2025-05-15', 'งวดที่ 1 API Gateway', 475000, 'PAID')
inv('IV-2025-0058', 9, 'P010', 1, 20, '2025-08-31', '2025-09-30', 'งวดที่ 2 ส่งมอบ API Gateway', 475000, 'PAID')
inv('IV-2025-0063', 3, 'P003', 2, 8, '2025-08-15', '2025-09-14', 'งวดที่ 1 ออกแบบเว็บไซต์', 425000, 'PAID')
inv('IV-2025-0089', 3, 'P003', 2, 9, '2025-12-15', '2026-01-14', 'งวดที่ 2 ส่งมอบเว็บไซต์', 425000, 'PAID')
inv('IV-2026-0004', 1, 'P001', 5, 1, '2026-03-31', '2026-04-30', 'งวดที่ 1 ออกแบบระบบ WMS', 1050000, 'PAID')
inv('IV-2026-0019', 1, 'P001', 5, 2, '2026-09-05', '2026-10-05', 'งวดที่ 2 ระบบรับ-จ่ายสินค้า', 1050000, 'PARTIAL')
inv('IV-2026-0007', 4, 'P004', 3, 10, '2026-04-10', '2026-05-10', 'งวดที่ 1 ระบบจองคิว', 1440000, 'PAID')
inv('IV-2026-0016', 4, 'P004', 3, None, '2026-08-01', '2026-08-31', 'งวดที่ 2 ความคืบหน้า 50%', 1440000, 'OVERDUE')
inv('IV-2026-0010', 2, 'P002', 7, 5, '2026-05-15', '2026-06-14', 'งวดที่ 1 UX/UI และ Prototype', 660000, 'PAID')
inv('IV-2026-0022', 2, 'P002', 7, 6, '2026-10-02', '2026-11-01', 'งวดที่ 2 แอปเวอร์ชัน Beta', 880000, 'PAID')
for m, st in ((9, 'PAID'), (10, 'PAID'), (11, 'ISSUED')):
    inv(f'IV-2026-S{m:02d}', 7, 'P007', 4, None, f'2026-{m:02d}-01', f'2026-{m:02d}-30', f'ค่าบริการดูแลระบบเดือน {m}/2026', 50000, st)
inv('IV-2026-0025', 8, 'P008', 6, 16, '2026-07-10', '2026-08-09', 'งวดที่ 1 ระบบ POS ต้นแบบ', 570000, 'PAID')
inv('IV-2026-0031', 8, 'P008', 6, 17, '2026-11-27', '2026-12-27', 'งวดที่ 2 (ร่าง รอโครงการกลับมาดำเนินการ)', 570000, 'DRAFT')
inv('IV-2026-0012', 2, 'P002', 7, None, '2026-06-01', '2026-06-30', 'ออกผิดงวด (ยกเลิก)', 100000, 'CANCELLED')
RECEIPTS = []
for i_ in INVOICES:
    if i_['status'] == 'PAID':
        RECEIPTS.append(dict(id=len(RECEIPTS) + 1, inv=i_['id'], cust=i_['cust'], d=min(i_['due'] - timedelta(days=5), TODAY), amt=i_['total']))
    if i_['status'] == 'PARTIAL':
        RECEIPTS.append(dict(id=len(RECEIPTS) + 1, inv=i_['id'], cust=i_['cust'], d=i_['due'] - timedelta(days=2), amt=baht(Decimal(i_['total']) / 2)))
RECEIPTS.append(dict(id=len(RECEIPTS) + 1, inv=None, cust=10, d=date(2026, 11, 26), amt=20000))   # มัดจำไม่อ้างใบแจ้งหนี้

EXPENSES = [  # id, no, date, category, amount, desc, project, claimer, account, status, approval(outcome, steps)
    (1, 'EX-2026-001', '2026-02-12', 'ค่าเดินทาง', 3800, 'เดินทางเก็บ Requirement ที่คลังลูกค้า', 'P001', 'E021', 5500, 'PAID', ('APPROVED', None)),
    (2, 'EX-2026-002', '2026-03-05', 'ค่าซอฟต์แวร์และคลาวด์', 18500, 'Cloud ทดสอบระบบ P004 (มี.ค.)', 'P004', 'E026', 5400, 'PAID', ('APPROVED', None)),
    (3, 'EX-2026-003', '2026-06-18', 'ค่าเลี้ยงรับรอง', 4200, 'ประชุมสรุป UX กับลูกค้า', 'P002', 'E017', 5700, 'PAID', ('APPROVED', None)),
    (4, 'EX-2026-004', '2026-08-09', 'ค่าวัสดุสำนักงาน', 1650, 'อุปกรณ์จัดอบรมภายใน', None, 'E003', 5800, 'PAID', ('APPROVED', None)),
    (5, 'EX-2026-005', '2026-09-22', 'ค่าซอฟต์แวร์และคลาวด์', 22000, 'License เครื่องมือทดสอบอัตโนมัติ', 'P004', 'E040', 5400, 'PAID', ('APPROVED', None)),
    (6, 'EX-2026-006', '2026-10-14', 'ค่าเดินทาง', 6900, 'ติดตั้งระบบ POS สาขาตัวอย่าง', 'P008', 'E036', 5500, 'PAID', ('APPROVED', None)),
    (7, 'EX-2026-007', '2026-11-03', 'ค่าเดินทาง', 2400, 'ประชุมลูกค้า P001', 'P001', 'E016', 5500, 'APPROVED', ('APPROVED', None)),
    (8, 'EX-2026-008', '2026-11-12', 'ค่าซอฟต์แวร์และคลาวด์', 9900, 'Apple Developer และ Google Play (จำลอง)', 'P002', 'E025', 5400, 'SUBMITTED', ('PENDING', 1)),
    (9, 'EX-2026-009', '2026-11-18', 'ค่าเลี้ยงรับรอง', 12000, 'เลี้ยงทีมหลังส่งมอบงาน', 'P007', 'E027', 5700, 'REJECTED', ('REJECTED', 1)),
    (10, 'EX-2026-010', '2026-11-26', 'ค่าเดินทาง', 1500, 'แท็กซี่ไปไซต์ลูกค้า', 'P007', 'E046', 5500, 'DRAFT', None),
]
EX_AR = {}
for ex in EXPENSES:
    if ex[10]:
        EX_AR[ex[0]] = approval(5, 'expenses', ex[0], ex[7], ex[10][0], at(D(ex[2]) + timedelta(days=1), 10, 30), ex[10][1],
                                'เกินวงเงินค่าเลี้ยงรับรองต่อครั้ง' if ex[10][0] == 'REJECTED' else None)

JE = []   # id, no, date, desc, source_type, source_id, status, reverses, creator, lines[(acct, dr, cr, project, desc)]
def je(d, desc, stype, sid, lines, creator='E008', status='POSTED', reverses=None):
    dr = sum(l[1] for l in lines); cr = sum(l[2] for l in lines)
    check(dr == cr and dr > 0, f'unbalanced journal {desc}: {dr} != {cr}')
    for l in lines: check((l[1] > 0) != (l[2] > 0), f'line must be debit xor credit {desc}')
    i = len(JE) + 1
    JE.append(dict(id=i, no=f'JV-2026-{i:04d}', d=d, desc=desc, stype=stype, sid=None if sid is None else str(sid), status=status, rev=reverses, by=creator, lines=lines))
    return i
je(date(2026, 1, 2), 'ทุนจดทะเบียนและเงินฝากยกมาต้นปี 2026', 'MANUAL', None, [(1110, 20000000, 0, None, 'เงินฝากธนาคาร'), (3100, 0, 20000000, None, 'ทุนจดทะเบียน')], 'E007')
for i_ in INVOICES:
    if i_['issue'].year == 2026 and i_['status'] not in ('DRAFT', 'CANCELLED'):
        rev = 4200 if i_['pid'] == 'P007' else 4100
        je(i_['issue'], f"ตั้งลูกหนี้ {i_['no']}", 'INVOICE', i_['id'], [(1200, i_['total'], 0, i_['pid'], 'ลูกหนี้การค้า'), (rev, 0, i_['sub'], i_['pid'], 'รายได้'), (2200, 0, i_['vat'], i_['pid'], 'ภาษีขาย')])
for r in RECEIPTS:
    if r['d'].year == 2026:
        if r['inv'] and next(i_ for i_ in INVOICES if i_['id'] == r['inv'])['issue'].year < 2026:
            continue                                     # ลูกหนี้ยกมาจากปี 2025 (ปิดบัญชีแล้ว) ไม่ลงซ้ำ
        if r['inv'] is None:
            je(r['d'], 'รับเงินมัดจำลูกค้า (ไม่อ้างใบแจ้งหนี้)', 'RECEIPT', r['id'], [(1110, r['amt'], 0, None, 'รับเงิน'), (4900, 0, r['amt'], None, 'รายได้อื่น (มัดจำจำลอง)')])
        else:
            je(r['d'], f"รับชำระ {next(i_['no'] for i_ in INVOICES if i_['id'] == r['inv'])}", 'RECEIPT', r['id'], [(1110, r['amt'], 0, None, 'รับเงินโอน'), (1200, 0, r['amt'], None, 'ล้างลูกหนี้')])
for ex in EXPENSES:
    if ex[9] == 'PAID' and ex[0] != 5:
        je(D(ex[2]) + timedelta(days=3), f'จ่ายค่าใช้จ่าย {ex[1]}', 'EXPENSE', ex[0], [(ex[8], ex[4], 0, ex[6], ex[3]), (1110, 0, ex[4], None, 'จ่ายเงิน')])
# EX-2026-005 ลงบัญชีผิด (5800 แทน 5400) -> กลับรายการแล้วลงใหม่
wrong = je(date(2026, 9, 25), 'จ่ายค่าใช้จ่าย EX-2026-005 (ลงบัญชีผิด)', 'EXPENSE', 5, [(5800, 22000, 0, 'P004', 'ลงผิดเป็นวัสดุสำนักงาน'), (1110, 0, 22000, None, 'จ่ายเงิน')])
je(date(2026, 9, 26), 'กลับรายการ JV ที่ลงบัญชีผิดของ EX-2026-005', 'REVERSAL', None, [(5800, 0, 22000, 'P004', 'กลับรายการ'), (1110, 22000, 0, None, 'กลับรายการ')], reverses=wrong)
je(date(2026, 9, 26), 'จ่ายค่าใช้จ่าย EX-2026-005 (ลงบัญชีถูกต้อง)', 'EXPENSE', 5, [(5400, 22000, 0, 'P004', 'ค่าซอฟต์แวร์'), (1110, 0, 22000, None, 'จ่ายเงิน')])
for b in BILLS:
    if b[7] != 'CANCELLED':
        acct = 1300 if b[3] else (5200 if b[2] == 6 else 5400)
        je(D(b[4]), f'ตั้งเจ้าหนี้ {b[1]}', 'PURCHASE', b[0], [(acct, b[6], 0, None, 'สินค้า/ค่าใช้จ่าย'), (2100, 0, b[6], None, 'เจ้าหนี้การค้า')])
for vch in VOUCHERS:
    if vch[0] != PENDING_VOUCHER:
        je(vch[4], f'จ่ายเจ้าหนี้ {vch[1]}', 'PAYMENT_VOUCHER', vch[0], [(2100, vch[5], 0, None, 'ล้างเจ้าหนี้'), (1110, 0, vch[5], None, 'โอนเงิน')])
for rid, y, m, st in RUNS:
    if st != 'PAID_SIMULATED': continue
    ss = [s for s in SLIPS if s['run'] == rid]
    g = sum(s['gross'] for s in ss); so = sum(s['sso'] for s in ss); tx = sum(s['tax'] for s in ss)
    dd = sum(s['ded'] for s in ss); nt = sum(s['net'] for s in ss)
    last = date(y, m + 1, 1) - timedelta(days=1)
    lines = [(5100, g, 0, None, 'เงินเดือนและค่าจ้าง'), (2310, 0, so, None, 'ประกันสังคมลูกจ้าง'), (2320, 0, tx, None, 'ภาษีหัก ณ ที่จ่าย'), (2300, 0, nt, None, 'เงินเดือนค้างจ่าย')]
    if dd: lines.append((4900, 0, dd, None, 'รายการหักอื่น'))
    je(last, f'บันทึกเงินเดือนงวด {m}/{y}', 'PAYROLL', rid, lines, 'E005')
    je(last, f'สมทบประกันสังคมส่วนนายจ้างงวด {m}/{y}', 'PAYROLL', rid, [(5110, so, 0, None, 'สมทบนายจ้าง'), (2310, 0, so, None, 'ประกันสังคมค้างจ่าย')], 'E005')
    je(last, f'จ่ายเงินเดือนงวด {m}/{y} (จำลอง)', 'PAYROLL', rid, [(2300, nt, 0, None, 'ล้างเงินเดือนค้างจ่าย'), (1110, 0, nt, None, 'โอนเงินเดือน')], 'E005')
je(date(2026, 11, 27), 'ค่าสาธารณูปโภคเดือน 11/2026 (ร่าง รอใบแจ้งหนี้)', 'MANUAL', None, [(5300, 18500, 0, None, 'ค่าไฟฟ้าและน้ำ'), (2100, 0, 18500, None, 'ค้างจ่าย')], status='DRAFT')
for x in JE:
    check(date(2026, 1, 1) <= x['d'] <= date(2026, 12, 31), f'journal outside open fiscal year: {x}')

# ---------------------------------------------------------------- 8. assets
ASSETS = []   # id, code, name, cat, price, date, salvage, life, custodian, dept, supplier, status
def asset(code, name, cat, price, d, salvage, life, emp, dept, sup, status='IN_USE'):
    ASSETS.append([len(ASSETS) + 1, code, name, cat, price, D(d), salvage, life, emp, dept, sup, status])
for k, emp in enumerate(['E021', 'E022', 'E023', 'E024', 'E025', 'E026', 'E029', 'E030', 'E040', 'E016'], 1):
    asset(f'NB-2024-{k:03d}', 'โน้ตบุ๊กสำหรับนักพัฒนา 14 นิ้ว', 1, 42900, '2024-01-15', 3000, 3, emp, EMPD[emp]['dept'], 1)
asset('NB-2022-011', 'โน้ตบุ๊กสำนักงาน (เครื่องคืนจากพนักงานลาออก)', 1, 28900, '2022-02-01', 2000, 3, None, 8, 1, 'IN_STORAGE')
asset('NB-2020-004', 'โน้ตบุ๊กรุ่นเก่า (ตัดจำหน่าย)', 1, 25900, '2020-03-01', 0, 3, None, 8, 1, 'DISPOSED')
asset('SV-2023-001', 'เซิร์ฟเวอร์ทดสอบระบบ (Rack 1U)', 2, 185000, '2023-06-01', 15000, 5, 'E048', 8, 2)
asset('SV-2023-002', 'Firewall สำนักงาน', 2, 68000, '2023-06-01', 5000, 5, 'E049', 8, 2, 'UNDER_REPAIR')
asset('NW-2026-001', 'สวิตช์เครือข่าย 24 พอร์ต', 2, 15900, '2026-05-15', 1000, 5, 'E048', 8, 2)
asset('FN-2021-001', 'ชุดโต๊ะประชุม 12 ที่นั่ง', 3, 54000, '2021-01-10', 4000, 10, None, 1, 5)
asset('FN-2021-002', 'เก้าอี้ทำงานเพื่อสุขภาพ (ชุด 20 ตัว)', 3, 96000, '2021-01-10', 6000, 10, None, 6, 5)
asset('OF-2024-001', 'เครื่องพิมพ์มัลติฟังก์ชัน', 4, 32500, '2024-03-20', 2500, 5, 'E054', 1, 3)
asset('OF-2025-001', 'โปรเจกเตอร์ห้องประชุม', 4, 27900, '2025-02-10', 2000, 5, None, 4, 3)
asset('OF-2025-002', 'จอแสดงผลห้องประชุม 55 นิ้ว', 4, 21900, '2025-07-01', 1500, 5, None, 5, 3)
MAINT = [  # asset_id, date, desc, cost, by, next
    (13, '2025-12-10', 'ตรวจสภาพและทำความสะอาดเซิร์ฟเวอร์ประจำปี', 3500, 'ทีมไอทีภายใน', '2026-12-10'),
    (14, '2026-11-18', 'Firewall รีบูตเอง ส่งเคลมเปลี่ยน Power supply', 0, 'ศูนย์บริการผู้ขาย (จำลอง)', None),
    (18, '2026-05-02', 'เปลี่ยนชุดลูกดรัมเครื่องพิมพ์', 2800, 'ศูนย์บริการผู้ขาย (จำลอง)', '2027-05-02'),
    (1, '2026-03-14', 'เปลี่ยนแบตเตอรี่โน้ตบุ๊ก', 2900, 'ศูนย์บริการผู้ขาย (จำลอง)', None),
    (5, '2026-08-22', 'อัปเกรด RAM เป็น 32GB', 1990, 'ทีมไอทีภายใน', None),
    (19, '2026-09-30', 'เปลี่ยนหลอดโปรเจกเตอร์', 4500, 'ศูนย์บริการผู้ขาย (จำลอง)', '2028-09-30'),
]
TRANSFERS = [  # asset_id, from_emp, to_emp, from_dept, to_dept, date, reason
    (11, 'E038', None, 6, 8, '2026-08-31', 'พนักงานสิ้นสุดการจ้าง คืนเครื่องให้ฝ่ายไอที'),
    (10, 'E017', 'E016', 5, 5, '2025-03-01', 'โอนเครื่องให้หัวหน้าฝ่ายบริหารโครงการ'),
    (19, None, None, 1, 4, '2026-01-15', 'ย้ายโปรเจกเตอร์ไปห้องประชุมฝ่ายขาย'),
    (7, 'E033', 'E029', 6, 6, '2025-01-05', 'สลับเครื่องตามสเปกงาน'),
]

# ---------------------------------------------------------------- 9. documents, helpdesk, announcements, notifications, logs
DOCS = [  # id, no, title, cat, project, creator, status, desc, versions[(file, mime, size, note)], approval(outcome, steps)
    (1, 'POL-2026-001', 'นโยบายการใช้งานระบบสารสนเทศ', 1, None, 'E045', 'APPROVED', 'นโยบายความปลอดภัยข้อมูลและการใช้อุปกรณ์', [('it_policy_v1.pdf', 'application/pdf', 482113, 'ฉบับแรก'), ('it_policy_v2.pdf', 'application/pdf', 501240, 'เพิ่มหัวข้อการใช้ AI')], ('APPROVED', None)),
    (2, 'POL-2026-002', 'ระเบียบการลาและวันหยุดประจำปี 2026', 1, None, 'E002', 'APPROVED', 'ระเบียบการลา (ข้อมูลจำลอง)', [('leave_policy_2026.pdf', 'application/pdf', 318004, 'ฉบับประกาศใช้')], ('APPROVED', None)),
    (3, 'CT-DOC-2026-001', 'สัญญาพัฒนาระบบ WMS (สำเนา)', 2, 'P001', 'E011', 'APPROVED', 'สำเนาสัญญาที่ลงนามแล้ว (สมมติ)', [('contract_P001_signed.pdf', 'application/pdf', 1830442, 'ฉบับลงนาม')], ('APPROVED', None)),
    (4, 'PRJ-P001-SRS', 'เอกสารความต้องการระบบ WMS', 3, 'P001', 'E021', 'APPROVED', 'Software Requirement Specification', [('srs_v1.docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 845210, 'ร่างแรก'), ('srs_v2.docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 902334, 'ปรับตามความเห็นลูกค้า'), ('srs_v3.pdf', 'application/pdf', 1204551, 'ฉบับอนุมัติ')], ('APPROVED', None)),
    (5, 'PRJ-P004-TEST', 'แผนการทดสอบระบบเวชระเบียน', 3, 'P004', 'E040', 'PENDING', 'Test plan สำหรับ Milestone 11', [('test_plan_p004.xlsx', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 214880, 'ร่างส่งอนุมัติ')], ('PENDING', 0)),
    (6, 'PRJ-P002-UAT', 'รายงานผล UAT แอปเวอร์ชัน Beta', 3, 'P002', 'E043', 'RETURNED', 'ผลทดสอบการยอมรับของผู้ใช้', [('uat_report_beta.pdf', 'application/pdf', 655002, 'ร่างแรก')], ('RETURNED', 0)),
    (7, 'HR-FORM-001', 'แบบฟอร์มขอเปลี่ยนแปลงข้อมูลพนักงาน', 4, None, 'E003', 'APPROVED', 'แบบฟอร์มสำหรับพนักงาน', [('hr_change_form.docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 58330, 'ฉบับใช้งาน')], ('APPROVED', None)),
    (8, 'MTG-2026-011', 'รายงานการประชุมผู้บริหาร พ.ย. 2026', 5, None, 'E054', 'DRAFT', 'บันทึกการประชุมประจำเดือน', [('exec_meeting_2026_11.docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 96112, 'ร่าง')], None),
    (9, 'PRJ-P008-CR', 'คำขอเปลี่ยนแปลงขอบเขตระบบ POS', 3, 'P008', 'E019', 'REJECTED', 'Change request ระหว่างพักโครงการ', [('change_request_pos.pdf', 'application/pdf', 240188, 'ส่งพิจารณา')], ('REJECTED', 0)),
    (10, 'POL-2024-003', 'นโยบายการทำงานนอกสถานที่ (ฉบับเก่า)', 1, None, 'E002', 'ARCHIVED', 'ยกเลิกแล้ว แทนที่ด้วยระเบียบปี 2026', [('wfh_policy_2024.pdf', 'application/pdf', 201776, 'ฉบับเดิม')], ('APPROVED', None)),
]
DOC_AR = {d_[0]: approval(4, 'documents', d_[0], d_[5], d_[9][0], at(TODAY - timedelta(days=40 - d_[0] * 3), 10, 0), d_[9][1],
                          'ขอเพิ่มรายละเอียดกรณีทดสอบที่ไม่ผ่าน' if d_[9][0] == 'RETURNED' else ('อยู่ระหว่างพักโครงการ ยังไม่พิจารณาเปลี่ยนขอบเขต' if d_[9][0] == 'REJECTED' else None))
          for d_ in DOCS if d_[9]}
TICKETS = [  # id, no, reporter(username or emp), customer, project, type, category, subject, desc, priority, status, assignee, opened, resolved, closed, comments[(author, text, internal, status_to)]
    (1, 'TK-2026-0101', 'E030', None, None, 'INCIDENT', 'HARDWARE', 'โน้ตบุ๊กเปิดไม่ติด', 'เปิดเครื่องแล้วไฟไม่ขึ้นตั้งแต่เช้า', 'HIGH', 'CLOSED', 'E046', at(date(2026, 10, 6), 9, 5), at(date(2026, 10, 6), 14, 20), at(date(2026, 10, 7), 9, 0),
     [('E046', 'รับเรื่องแล้ว กำลังตรวจสอบ', False, 'IN_PROGRESS'), ('E046', 'เปลี่ยนอะแดปเตอร์ใหม่ ใช้งานได้ปกติ', False, 'RESOLVED'), ('E030', 'ยืนยันใช้งานได้ ขอบคุณครับ', False, 'CLOSED')]),
    (2, 'TK-2026-0114', 'E009', None, None, 'REQUEST', 'ACCOUNT', 'ขอสิทธิ์เข้าถึงโฟลเดอร์บัญชีปี 2026', 'ต้องการสิทธิ์อ่าน/เขียนโฟลเดอร์ปิดงบ', 'MEDIUM', 'RESOLVED', 'E047', at(date(2026, 11, 10), 10, 0), at(date(2026, 11, 10), 15, 30), None,
     [('E047', 'ได้รับอนุมัติจากผู้จัดการฝ่ายการเงินแล้ว', True, None), ('E047', 'เพิ่มสิทธิ์เรียบร้อย', False, 'RESOLVED')]),
    (3, 'TK-2026-0120', 'E014', None, None, 'INCIDENT', 'NETWORK', 'Wi-Fi ห้องประชุมฝ่ายขายหลุดบ่อย', 'สัญญาณหลุดระหว่างประชุมออนไลน์กับลูกค้า', 'HIGH', 'IN_PROGRESS', 'E045', at(date(2026, 11, 24), 13, 40), None, None,
     [('E045', 'ตรวจพบ Access Point ร้อนเกิน รออุปกรณ์ทดแทน', True, 'IN_PROGRESS')]),
    (4, 'TK-2026-0123', 'E054', None, None, 'QUESTION', 'SOFTWARE', 'วิธีตั้งค่าอีเมลบนมือถือ', 'ขอคู่มือการตั้งค่าอีเมลบริษัท', 'LOW', 'OPEN', None, at(date(2026, 11, 27), 16, 10), None, None, []),
    (5, 'TK-2026-0124', 'E041', None, 'P001', 'INCIDENT', 'SOFTWARE', 'เซิร์ฟเวอร์ทดสอบ P001 ช้ามาก', 'Response time > 5 วินาที ตั้งแต่บ่าย', 'URGENT', 'WAITING', 'E048', at(date(2026, 11, 26), 15, 0), None, None,
     [('E048', 'พบดิสก์เต็ม ล้าง log แล้ว รอทีมยืนยัน', False, 'WAITING')]),
    (6, 'TK-2026-0098', 'E038', None, None, 'REQUEST', 'ACCOUNT', 'ขอรีเซ็ตรหัสผ่าน VPN', 'ลืมรหัสผ่าน VPN', 'MEDIUM', 'CLOSED', 'E046', at(date(2026, 7, 2), 9, 30), at(date(2026, 7, 2), 10, 0), at(date(2026, 7, 2), 11, 0),
     [('E046', 'รีเซ็ตเรียบร้อย', False, 'RESOLVED')]),
    (7, 'TK-2026-0119', 'E052', None, None, 'INCIDENT', 'HARDWARE', 'เครื่องพิมพ์บาร์โค้ดคลังพิมพ์ไม่ออก', 'กระดาษติดและขึ้นไฟแดง', 'MEDIUM', 'RESOLVED', 'E047', at(date(2026, 11, 19), 8, 45), at(date(2026, 11, 19), 11, 15), None,
     [('E047', 'นำกระดาษที่ติดออกและทำความสะอาดหัวพิมพ์', False, 'RESOLVED')]),
    (8, 'TK-C-2026-0007', 'customer01', 1, 'P001', 'CUSTOMER_REQUEST', 'SOFTWARE', 'ขอเพิ่มรายงานสินค้าใกล้หมดอายุ', 'ต้องการรายงานสินค้าที่จะหมดอายุภายใน 30 วัน', 'MEDIUM', 'IN_PROGRESS', 'E023', at(date(2026, 11, 12), 10, 20), None, None,
     [('E016', 'รับเรื่องเป็น Change Request เข้า Milestone 3', False, 'IN_PROGRESS'), ('E016', 'ประเมินงานเพิ่ม 3 man-day ยังอยู่ในขอบเขตสัญญา', True, None)]),
    (9, 'TK-C-2026-0009', 'customer02', 1, 'P001', 'INCIDENT', 'SOFTWARE', 'หน้ารับสินค้าแสดงจำนวนผิด', 'จำนวนที่สแกนไม่ตรงกับใบส่งของ', 'HIGH', 'RESOLVED', 'E029', at(date(2026, 11, 20), 9, 0), at(date(2026, 11, 21), 17, 0), None,
     [('E029', 'พบบั๊กการปัดเศษหน่วยนับ แก้ไขแล้วในเวอร์ชัน 1.4.2', False, 'RESOLVED'), ('E029', 'root cause: แปลงหน่วยกล่อง->ชิ้นผิด', True, None)]),
    (10, 'TK-C-2026-0004', 'customer03', 2, 'P002', 'QUESTION', 'SOFTWARE', 'สอบถามกำหนดการขึ้น App Store', 'ต้องการทราบวันเผยแพร่แอป', 'LOW', 'CLOSED', 'E017', at(date(2026, 10, 15), 11, 0), at(date(2026, 10, 15), 16, 0), at(date(2026, 10, 16), 10, 0),
     [('E017', 'กำหนดเผยแพร่ภายใน 20 ธ.ค. 2026 ตาม Milestone', False, 'RESOLVED')]),
    (11, 'TK-C-2026-0011', 'customer03', 2, 'P002', 'CUSTOMER_REQUEST', 'SOFTWARE', 'ขอเพิ่มภาษาอังกฤษในแอป', 'ลูกค้าต่างชาติใช้งานจำนวนมาก', 'MEDIUM', 'OPEN', None, at(date(2026, 11, 27), 14, 30), None, None, []),
]
ANNOUNCE = [  # id, title, body, dept, publisher, published, expires, pinned
    (1, 'ประกาศวันหยุดบริษัทประจำปี 2026', 'บริษัทกำหนดวันหยุดตามปฏิทินในระบบ (ข้อมูลจำลอง)', None, 'E002', at(date(2026, 1, 2), 9, 0), None, True),
    (2, 'กำหนดส่งเอกสารปรับเงินเดือนประจำปี', 'หัวหน้าทีมส่งผลประเมินภายใน 15 ธ.ค. 2026', None, 'E002', at(date(2026, 11, 16), 9, 0), at(date(2026, 12, 15), 18, 0), False),
    (3, 'ปิดปรับปรุงระบบเครือข่ายวันเสาร์', 'ปิดระบบ 09:00-12:00 วันเสาร์ที่ 5 ธ.ค. 2026', None, 'E045', at(date(2026, 11, 25), 15, 0), at(date(2026, 12, 5), 12, 0), False),
    (4, 'แนวปฏิบัติ Code Review ใหม่', 'ทุก Pull Request ต้องมีผู้รีวิวอย่างน้อย 2 คน', 6, 'E020', at(date(2026, 10, 1), 10, 0), None, False),
    (5, 'เป้าหมายยอดขายไตรมาส 4', 'สรุปเป้าหมายและ Pipeline ไตรมาส 4', 4, 'E011', at(date(2026, 10, 2), 9, 30), at(date(2026, 12, 31), 18, 0), False),
    (6, 'กิจกรรมทำบุญบริษัท (สิ้นสุดแล้ว)', 'ขอบคุณทุกท่านที่ร่วมกิจกรรม', None, 'E054', at(date(2026, 5, 20), 9, 0), at(date(2026, 5, 31), 18, 0), False),
]
NOTIFS = []
def notif(user, typ, title, msg, link, created, read=False):
    NOTIFS.append(dict(id=len(NOTIFS) + 1, user=user, typ=typ, title=title, msg=msg, link=link, created=created, read=created + timedelta(hours=2) if read else None))
for L in LEAVES:
    if L['status'] in ('APPROVED', 'REJECTED') and L['s'] >= date(2026, 10, 1):
        notif(('emp', L['emp']), 'LEAVE', 'ผลการพิจารณาใบลา', f"ใบลาวันที่ {L['s']} ถึง {L['e']}: {'อนุมัติ' if L['status'] == 'APPROVED' else 'ไม่อนุมัติ'}", f"/leave/{L['id']}", at(L['s'] - timedelta(days=3), 17, 0), read=L['s'] < date(2026, 11, 20))
for r in AR:
    if r['status'] == 'PENDING':
        steps = WF[r['wf']][1]; s = steps[r['cur'] - 1]
        appr = EMPD[r['req']]['sup'] if s == 'SUPERVISOR' else ROLE_EMP[s]
        notif(('emp', appr), 'APPROVAL', 'มีคำขอรออนุมัติ', f"{WF[r['wf']][0]} #{r['eid']} รอการอนุมัติขั้นที่ {r['cur']}", f"/approvals/{r['id']}", r['submitted'] + timedelta(minutes=5))
for t in TASKS:
    if t['st'] in ('TODO', 'IN_PROGRESS') and t['emp']:
        notif(('emp', t['emp']), 'TASK', 'ได้รับมอบหมายงาน', t['title'], f"/projects/{t['pid']}/tasks/{t['id']}", at(t['s'], 9, 0), read=t['st'] == 'IN_PROGRESS')
for pid, msg in (('P004', 'โครงการเลยกำหนดส่งมอบ กรุณาอัปเดตแผนงาน'), ('P008', 'โครงการพักชั่วคราวตามคำขอลูกค้า')):
    for m in members(pid, open_only=True)[:4]:
        notif(('emp', m), 'PROJECT', f'อัปเดตโครงการ {pid}', msg, f'/projects/{pid}', at(date(2026, 11, 2), 9, 0))
for tk in TICKETS:
    if tk[11]:
        notif(('emp', tk[11]), 'HELPDESK', f'Ticket {tk[1]} ถูกมอบหมายให้คุณ', tk[7], f'/helpdesk/{tk[0]}', tk[12] + timedelta(minutes=10), read=tk[10] in ('RESOLVED', 'CLOSED'))
    if tk[10] in ('RESOLVED', 'CLOSED'):
        who = ('user', tk[2]) if tk[2].startswith('customer') else ('emp', tk[2])
        notif(who, 'HELPDESK', f'Ticket {tk[1]} ได้รับการแก้ไขแล้ว', tk[7], f'/helpdesk/{tk[0]}', tk[13] + timedelta(minutes=1), read=tk[10] == 'CLOSED')
for emp in ('E001', 'E003', 'E023', 'E041', 'E052', 'E046'):
    notif(('emp', emp), 'ANNOUNCEMENT', 'ประกาศใหม่: กำหนดส่งเอกสารปรับเงินเดือน', 'ดูรายละเอียดในหน้าประกาศ', '/announcements/2', at(date(2026, 11, 16), 9, 1), read=emp in ('E001', 'E003'))
notif(('emp', 'E049'), 'SYSTEM', 'สำรองข้อมูลอัตโนมัติสำเร็จ', 'สำรองฐานข้อมูลเมื่อ 27 พ.ย. 2026 02:00', '/admin/backups', at(date(2026, 11, 27), 2, 5), read=True)

DEMO_LOGINS = ['superadmin', 'sysadmin', 'ceo', 'hr.manager', 'payroll', 'finance.manager', 'pm', 'developer', 'qa', 'customer01', 'teamlead', 'sales']
LOGINS = []
for k in range(30):
    u = DEMO_LOGINS[k % len(DEMO_LOGINS)]
    t = at(TODAY - timedelta(days=k // 6), 8 + k % 9, (k * 7) % 60)
    LOGINS.append((u, u, True, f'10.10.{k % 4}.{20 + k}', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) DemoBrowser', t))
LOGINS += [(None, 'admin', False, '10.10.9.99', 'curl/8.0 (จำลองการเดารหัสผ่าน)', at(date(2026, 11, 26), 3, 12)),
           ('hr.staff', 'hr.staff', False, '10.10.1.31', 'Mozilla/5.0 DemoBrowser', at(date(2026, 11, 27), 8, 55)),
           ('hr.staff', 'hr.staff', True, '10.10.1.31', 'Mozilla/5.0 DemoBrowser', at(date(2026, 11, 27), 8, 56)),
           ('e038', 'e038', False, '10.10.2.40', 'Mozilla/5.0 DemoBrowser', at(date(2026, 9, 2), 9, 0))]
AUDIT = [  # username, action, table, id, old, new, at
    ('hr.manager', 'CREATE', 'employees', 'E055', None, '{"emp_id": "E055", "position": "Intern"}', at(date(2026, 10, 28), 10, 0)),
    ('hr.manager', 'UPDATE', 'employees', 'E038', '{"status": "ACTIVE"}', '{"status": "TERMINATED", "termination_date": "2026-08-31"}', at(date(2026, 8, 31), 17, 30)),
    ('sysadmin', 'UPDATE', 'users', 'e038', '{"is_active": true}', '{"is_active": false}', at(date(2026, 8, 31), 18, 0)),
    ('hr.manager', 'UPDATE', 'employees', 'E039', '{"status": "ACTIVE"}', '{"status": "SUSPENDED"}', at(date(2026, 11, 1), 9, 0)),
    ('payroll', 'CREATE', 'salaries', 'E002', None, '{"base_salary": 100000, "effective_date": "2026-07-01"}', at(date(2026, 6, 25), 14, 0)),
    ('finance.manager', 'APPROVE', 'payroll_runs', '1', '{"status": "CALCULATED"}', '{"status": "APPROVED"}', at(date(2026, 9, 28), 16, 0)),
    ('finance.manager', 'APPROVE', 'payroll_runs', '2', '{"status": "CALCULATED"}', '{"status": "APPROVED"}', at(date(2026, 10, 28), 16, 0)),
    ('pm', 'UPDATE', 'projects', 'P008', '{"status": "ACTIVE"}', '{"status": "ON_HOLD"}', at(date(2026, 8, 15), 11, 0)),
    ('pm', 'CREATE', 'project_assignments', 'P009', None, '{"emp_id": "E055", "role": "Intern Developer"}', at(date(2026, 11, 2), 9, 30)),
    ('accountant', 'CREATE', 'journal_entries', 'JV-2026-REV', None, '{"source_type": "REVERSAL"}', at(date(2026, 9, 26), 10, 0)),
    ('superadmin', 'UPDATE', 'role_permissions', 'CEO', None, '{"removed": "portal:*"}', at(date(2026, 1, 3), 9, 0)),
    ('ceo', 'EXPORT', 'reports', 'executive_dashboard', None, '{"format": "XLSX"}', at(date(2026, 11, 27), 8, 30)),
    ('sysadmin', 'BACKUP', 'database', 'rmutp_engineering_demo', None, '{"file": "backup_20261127.dump"}', at(date(2026, 11, 27), 2, 0)),
]
SETTINGS = [('site_name', 'RMUTP ENGINEERING ERP (Demo)', 'ชื่อระบบ'), ('session_timeout_minutes', '60', 'เวลาหมดอายุเซสชัน (นาที)'),
            ('max_upload_mb', '10', 'ขนาดไฟล์แนบสูงสุด (MB)'), ('allowed_upload_types', 'pdf,docx,xlsx,png,jpg', 'ชนิดไฟล์ที่อนุญาต'),
            ('login_max_attempts', '5', 'จำนวนครั้งที่เข้าสู่ระบบผิดก่อนล็อกบัญชี'), ('timezone', 'Asia/Bangkok', 'เขตเวลาระบบ')]
BACKUPS = [('BACKUP', 'backup_20261127.dump', 'rmutp_engineering_demo', None, 'SUCCESS', 'สำรองอัตโนมัติรายวัน (จำลอง)', 'E049', at(date(2026, 11, 27), 2, 0), at(date(2026, 11, 27), 2, 3)),
           ('RESTORE', 'backup_20261120.dump', 'rmutp_engineering_demo', 'rmutp_restore_check_20261121', 'SUCCESS', 'ทดสอบกู้คืนไปฐานใหม่ (จำลอง)', 'E048', at(date(2026, 11, 21), 20, 0), at(date(2026, 11, 21), 20, 9))]

# ---------------------------------------------------------------- write SQL
OUTL = []
w = OUTL.append
def ins(table, cols, rows, comment=None):
    if comment: w(f'-- {comment}')
    if not rows: return
    w(f'INSERT INTO {table} ({", ".join(cols)}) VALUES')
    w(',\n'.join('  (' + ', '.join(v(x) for x in r) + ')' for r in rows) + ';')
    w('')

w("SET client_encoding = 'UTF8';   -- must be the first statement, before any Thai text in this file")
w('-- =====================================================================')
w('-- RMUTP ENGINEERING | sql/demo_modules_data.sql | ข้อมูลจำลองโมดูลเสริมทุกโมดูล (Schema v0.4)')
w('-- สร้างด้วย scripts/gen_demo_modules.py (ผลเหมือนเดิมทุกครั้ง)  วันอ้างอิงของข้อมูล: ' + TODAY.isoformat())
w('-- ลำดับ: schema.sql -> seed.sql -> demo_data.sql -> demo_modules_data.sql')
w('-- วิธีรัน: psql -d rmutp_engineering_demo -X -v ON_ERROR_STOP=1 -f sql/demo_modules_data.sql')
w('-- ข้อมูลทั้งหมดเป็นข้อมูลสมมติ (บริษัท ผู้ติดต่อ ที่อยู่ เลขเอกสาร พิกัด GPS จำลอง) ไม่ใช่ข้อมูลจริง')
w('-- ทำตามกติกา trigger ของ Schema v0.4:')
w('--   * approval_requests สร้างก่อนเอกสารต้นทาง แล้วเอกสารอ้างผ่าน approval_request_id; approval_actions เพิ่มอย่างเดียว (append-only)')
w('--   * รอบเงินเดือน: INSERT เป็น DRAFT -> ผูก adjustment (APPLIED) + payslips -> APPROVED -> PAID_SIMULATED (รอบ 11/2026 = CALCULATED)')
w('--     approved_at ถูกตั้งโดย trigger เป็นเวลาที่โหลดข้อมูล (ไม่ใช่วันที่ในอดีต) ตามกติกา M1')
w('--   * สมุดรายวัน: INSERT DRAFT -> INSERT lines (บัญชี is_postable) -> POST; รายการกลับบัญชี POST หลังรายการเดิม; ปี 2025 ปิดแล้วจึงไม่ลงบัญชีปี 2025')
w('--   * stock_transactions append-only: แก้ยอดด้วย ADJUST; ยอดคงเหลือไม่ติดลบ; มีสินค้าต่ำกว่าจุดสั่งซื้อเพื่อสาธิตการแจ้งเตือน')
w('--   * ใบลาอยู่ในปีเดียว (M6); วันลาที่อนุมัติไม่เกินสิทธิ์; attendance วันที่ลาเป็นสถานะ LEAVE')
w('--   * ฐานเงินเดือนในสลิป = เงินเดือนที่ effective_date ล่าสุดและ <= วันสุดท้ายของงวด; เงินคำนวณด้วย Decimal ROUND_HALF_UP')
w('-- =====================================================================')
w('BEGIN;')
w('')
w('CREATE FUNCTION pg_temp.uid(p_emp text) RETURNS bigint LANGUAGE sql STABLE AS $$ SELECT user_id FROM users WHERE emp_id = p_emp $$;')
w('CREATE FUNCTION pg_temp.uname(p_username text) RETURNS bigint LANGUAGE sql STABLE AS $$ SELECT user_id FROM users WHERE username = p_username $$;')
w('DO $$')
w('BEGIN')
w("  IF (SELECT count(*) FROM employees) <> 55 OR (SELECT count(*) FROM roles) <> 19 THEN RAISE EXCEPTION 'ต้องโหลด seed.sql และ demo_data.sql ก่อน'; END IF;")
w("  IF EXISTS (SELECT 1 FROM attendance) OR EXISTS (SELECT 1 FROM payroll_runs) OR EXISTS (SELECT 1 FROM journal_entries) OR EXISTS (SELECT 1 FROM support_tickets)")
w("     OR EXISTS (SELECT 1 FROM approval_requests) THEN RAISE EXCEPTION 'ฐานนี้มีข้อมูลโมดูลเสริมอยู่แล้ว ไม่รันซ้ำ'; END IF;")
w('END $$;')
w('')
w('-- ===== 0) ข้อมูลอ้างอิงของโมดูล =====')
ins('holidays', ['holiday_date', 'holiday_name'], [(D(h), n + ' (ปฏิทินจำลอง)') for h, n in HOLIDAYS])
ins('system_settings', ['setting_key', 'setting_value', 'description', 'updated_by_user_id'], [(k, val, dsc, U('E049')) for k, val, dsc in SETTINGS])
ins('suppliers', ['supplier_id', 'supplier_code', 'supplier_name', 'tax_id', 'contact_name', 'phone', 'email', 'address'],
    [(s[0], s[1], s[2], f'{8000000000000 + s[0]:013d}', s[3], f'02-000-02{s[0]:02d}', f'{s[1].lower()}@supplier.example.test', 'ที่อยู่สมมติ') for s in SUPPLIERS])
ins('item_categories', ['category_id', 'category_name'], ITEM_CATS)
ins('units', ['unit_id', 'unit_name'], UNITS)
ins('inventory_items', ['item_id', 'item_code', 'item_name', 'category_id', 'unit_id', 'reorder_level', 'unit_cost'], ITEMS)
ins('warehouses', ['warehouse_id', 'warehouse_code', 'warehouse_name', 'location', 'manager_emp_id'], WAREHOUSES)
ins('asset_categories', ['asset_category_id', 'category_name', 'default_useful_life_years'], ASSET_CATS)
ins('document_categories', ['category_id', 'category_name'], DOC_CATS)
ins('services_catalog', ['service_id', 'service_code', 'service_name', 'unit_name', 'unit_price'], SERVICES)
ins('customer_contacts', ['contact_id', 'customer_id', 'full_name', 'job_title', 'email', 'phone', 'is_primary'], CONTACTS)

w('-- ===== 1) Workflow: approval_requests + approval_actions (append-only) =====')
ins('approval_requests', ['approval_request_id', 'workflow_id', 'entity_type', 'entity_id', 'requested_by_user_id', 'current_step_order', 'status', 'note', 'submitted_at', 'completed_at'],
    [(r['id'], r['wf'], r['etype'], r['eid'], U(r['req']), r['cur'], r['status'], r['note'], r['submitted'], r['completed']) for r in AR])
ins('approval_actions', ['approval_request_id', 'step_order', 'action', 'acted_by_user_id', 'acted_at', 'comment'],
    [(a['req'], a['step'], a['action'], U(a['actor']), a['at'], a['comment']) for a in sorted(AA, key=lambda a: (a['at'], a['req']))])

w('-- ===== 2) Attendance & Leave =====')
ins('employee_shifts', ['emp_id', 'shift_id', 'effective_date'], [(e['emp_id'], shift_of(e), e['hire']) for e in EMP])
ins('leave_balances', ['emp_id', 'leave_type_id', 'year_no', 'entitled_days'], [(a, b, 2026, c) for a, b, c in LEAVE_BAL])
ins('leave_requests', ['leave_request_id', 'emp_id', 'leave_type_id', 'start_date', 'end_date', 'days', 'reason', 'status', 'approval_request_id', 'created_at'],
    [(L['id'], L['emp'], L['lt'], L['s'], L['e'], Decimal(L['days']), L['reason'], L['status'], L['ar'],
      next((r['submitted'] for r in AR if r['id'] == L['ar']), at(TODAY, 9, 0))) for L in LEAVES])
ins('attendance', ['emp_id', 'work_date', 'shift_id', 'check_in', 'check_out', 'check_in_lat', 'check_in_lng', 'check_out_lat', 'check_out_lng', 'location_label', 'status', 'late_minutes', 'ot_minutes', 'source'],
    [(a['emp'], a['d'], a['sh'], a['cin'], a['cout'],
      Decimal(str(a['lat'][0])) if a['lat'] else None, Decimal(str(a['lat'][1])) if a['lat'] else None,
      Decimal(str(a['lat'][0])) if a['lat'] else None, Decimal(str(a['lat'][1])) if a['lat'] else None,
      a['loc'], a['status'], a['late'], a['ot'], 'SIMULATED_GPS' if a['cin'] else 'MANUAL') for a in ATT],
    f'ลงเวลาเดือน 11/2026 ({len(ATT)} รายการ, GPS จำลอง)')

w('-- ===== 3) Payroll (DRAFT -> APPLIED adjustments + payslips -> APPROVED -> PAID_SIMULATED / CALCULATED) =====')
ins('payroll_runs', ['payroll_run_id', 'period_year', 'period_month', 'status', 'run_by_user_id', 'created_at'],
    [(r[0], r[1], r[2], 'DRAFT', U('E005'), at(date(r[1], r[2], 25), 10, 0)) for r in RUNS])
ins('payroll_adjustments', ['adjustment_id', 'emp_id', 'period_year', 'period_month', 'adj_type', 'amount', 'description', 'payroll_run_id', 'status'], ADJ)
ins('payslips', ['payslip_id', 'payroll_run_id', 'emp_id', 'base_salary', 'ot_pay', 'allowance', 'bonus', 'commission', 'other_deduction', 'social_security', 'withholding_tax', 'gross_pay', 'net_pay'],
    [(s['id'], s['run'], s['emp'], s['base'], s['ot'], s['allow'], s['bonus'], s['comm'], s['ded'], s['sso'], s['tax'], s['gross'], s['net']) for s in SLIPS])
w("UPDATE payroll_runs SET status = 'APPROVED' WHERE payroll_run_id IN (1, 2);")
w("UPDATE payroll_runs SET status = 'PAID_SIMULATED' WHERE payroll_run_id IN (1, 2);")
w("UPDATE payroll_runs SET status = 'CALCULATED' WHERE payroll_run_id = 3;")
w('')

w('-- ===== 4) Projects: milestones, tasks, time entries =====')
ins('milestones', ['milestone_id', 'project_id', 'milestone_name', 'due_date', 'completed_date', 'status'], [(m[0], m[1], m[2], D(m[3]), D(m[4]) if m[4] else None, m[5]) for m in MILESTONES])
ins('tasks', ['task_id', 'project_id', 'milestone_id', 'title', 'assignee_emp_id', 'status', 'priority', 'start_date', 'due_date', 'progress_pct', 'sort_order'],
    [(t['id'], t['pid'], t['mid'], t['title'], t['emp'], t['st'], t['pri'], t['s'], t['due'], t['prog'], t['order']) for t in TASKS])
ins('time_entries', ['time_entry_id', 'emp_id', 'project_id', 'task_id', 'work_date', 'hours', 'description'],
    [(t['id'], t['emp'], t['pid'], t['task'], t['d'], t['hrs'], t['desc']) for t in TIME])

w('-- ===== 5) CRM =====')
ins('leads', ['lead_id', 'company_name', 'contact_name', 'source', 'status', 'owner_emp_id', 'converted_customer_id', 'created_at'],
    [(l[0], l[1], l[2], l[3], l[4], l[5], l[6], at(D(l[7]), 10, 0)) for l in LEADS])
ins('opportunities', ['opportunity_id', 'customer_id', 'lead_id', 'title', 'stage', 'expected_value', 'probability_pct', 'expected_close_date', 'owner_emp_id', 'project_id'],
    [(o[0], o[1], o[2], o[3], o[4], o[5], o[6], D(o[7]), o[8], o[9]) for o in OPPS])
ins('quotations', ['quotation_id', 'quotation_no', 'opportunity_id', 'customer_id', 'issue_date', 'valid_until', 'status', 'created_by_emp_id', 'approval_request_id'],
    [(x[0], x[1], x[2], x[3], D(x[4]), D(x[5]), x[6], x[7], Q_AR.get(x[0])) for x in QUOTES])
ins('quotation_items', ['quotation_id', 'service_id', 'description', 'quantity', 'unit_price'],
    [(x[0], s, desc, Decimal(qty), price) for x in QUOTES for s, desc, qty, price in x[8]])
ins('contracts', ['contract_id', 'contract_no', 'customer_id', 'project_id', 'quotation_id', 'start_date', 'end_date', 'contract_value', 'status'],
    [(c[0], c[1], c[2], c[3], c[4], D(c[5]), D(c[6]), c[7], c[8]) for c in CONTRACTS])
ins('interaction_logs', ['interaction_id', 'customer_id', 'contact_id', 'emp_id', 'interaction_type', 'subject', 'detail', 'interacted_at'], INTERACT)

w('-- ===== 6) Procurement & Inventory =====')
ins('purchase_requisitions', ['pr_id', 'pr_no', 'requested_by_emp_id', 'dept_id', 'project_id', 'request_date', 'status', 'approval_request_id', 'note'],
    [(p[0], p[1], p[2], p[3], p[4], D(p[5]), p[6], PR_AR.get(p[0]), p[7]) for p in PRS])
ins('purchase_requisition_items', ['pr_id', 'item_id', 'description', 'quantity', 'est_unit_price'],
    [(p[0], it, desc or ITEMD[it][2], Decimal(qty), est) for p in PRS for it, desc, qty, est in p[8]])
ins('purchase_orders', ['po_id', 'po_no', 'pr_id', 'supplier_id', 'order_date', 'expected_date', 'status', 'created_by_emp_id', 'approver_emp_id', 'approved_at', 'approval_request_id'],
    [(p[0], p[1], p[2], p[3], D(p[4]), D(p[5]), p[6], p[7], 'E007', next(r['completed'] for r in AR if r['id'] == PO_AR[p[0]]), PO_AR[p[0]]) for p in POS_])
ins('purchase_order_items', ['po_item_id', 'po_id', 'item_id', 'description', 'quantity', 'unit_price'],
    [(x['id'], x['po'], x['item'], x['desc'], Decimal(x['qty']), x['price']) for x in PO_ITEMS])
ins('goods_receipts', ['gr_id', 'gr_no', 'po_id', 'warehouse_id', 'received_date', 'received_by_emp_id', 'note'],
    [(g[0], g[1], g[2], g[3], D(g[4]), g[5], 'รับบางส่วน' if g[6] else 'รับครบตามใบสั่งซื้อ') for g in GRS])
ins('goods_receipt_items', ['gr_item_id', 'gr_id', 'po_item_id', 'quantity_received'], [(x['id'], x['gr'], x['po_item'], Decimal(x['qty'])) for x in GR_ITEMS])
ins('stock_transactions', ['stock_txn_id', 'item_id', 'warehouse_id', 'txn_type', 'quantity', 'txn_date', 'transfer_group_id', 'goods_receipt_item_id', 'project_id', 'performed_by_emp_id', 'note'],
    [(s['id'], s['item'], s['wh'], s['typ'], Decimal(s['qty']), s['ts'], s['grp'], s['gri'], s['pid'], s['by'], s['note']) for s in STOCK],
    'ความเคลื่อนไหวสินค้า (append-only)')
ins('stock_counts', ['count_id', 'count_no', 'warehouse_id', 'count_date', 'status', 'counted_by_emp_id'], [(1, 'SC-2026-002', 1, date(2026, 11, 20), 'CLOSED', 'E052')])
ins('stock_count_lines', ['count_id', 'item_id', 'system_qty', 'counted_qty'], [(1, it, Decimal(sq), Decimal(cq)) for _, it, sq, cq in COUNT_LINES])

w('-- ===== 7) Accounting & Finance =====')
ins('invoices', ['invoice_id', 'invoice_no', 'customer_id', 'project_id', 'contract_id', 'milestone_id', 'issue_date', 'due_date', 'description', 'subtotal', 'vat_amount', 'total_amount', 'status'],
    [(i_['id'], i_['no'], i_['cust'], i_['pid'], i_['ct'], i_['ms'], i_['issue'], i_['due'], i_['desc'], i_['sub'], i_['vat'], i_['total'], i_['status']) for i_ in INVOICES])
ins('receipts', ['receipt_id', 'receipt_no', 'invoice_id', 'customer_id', 'received_date', 'amount', 'method', 'reference_no'],
    [(r['id'], f"RC-{r['d'].year}-{r['id']:04d}", r['inv'], r['cust'], r['d'], r['amt'], 'TRANSFER', f"TRF{r['d'].strftime('%Y%m%d')}{r['id']:03d}") for r in RECEIPTS])
ins('bills', ['bill_id', 'bill_no', 'supplier_id', 'po_id', 'bill_date', 'due_date', 'amount', 'status'], [(b[0], b[1], b[2], b[3], D(b[4]), D(b[5]), b[6], b[7]) for b in BILLS])
ins('payment_vouchers', ['voucher_id', 'voucher_no', 'bill_id', 'supplier_id', 'pay_date', 'amount', 'method', 'approval_request_id', 'note'],
    [(x[0], x[1], x[2], x[3], x[4], x[5], x[6], x[7], 'รออนุมัติขั้นที่ 2 (CEO)' if x[0] == PENDING_VOUCHER else None) for x in VOUCHERS])
ins('expenses', ['expense_id', 'expense_no', 'expense_date', 'category', 'amount', 'description', 'project_id', 'claimed_by_emp_id', 'account_id', 'status', 'approval_request_id'],
    [(e[0], e[1], D(e[2]), e[3], e[4], e[5], e[6], e[7], e[8], e[9], EX_AR.get(e[0])) for e in EXPENSES])
ins('journal_entries', ['journal_entry_id', 'entry_no', 'entry_date', 'description', 'source_type', 'source_id', 'reverses_entry_id', 'created_by_user_id'],
    [(j['id'], j['no'], j['d'], j['desc'], j['stype'], j['sid'], j['rev'], U(j['by'])) for j in JE], 'สมุดรายวัน: INSERT เป็น DRAFT ก่อนเสมอ')
ins('journal_lines', ['journal_entry_id', 'account_id', 'debit', 'credit', 'project_id', 'description'],
    [(j['id'], l[0], l[1], l[2], l[3], l[4]) for j in JE for l in j['lines']])
post_ids = [j['id'] for j in JE if j['status'] == 'POSTED' and j['rev'] is None]
rev_ids = [j['id'] for j in JE if j['status'] == 'POSTED' and j['rev'] is not None]
w(f"UPDATE journal_entries SET status = 'POSTED' WHERE journal_entry_id IN ({', '.join(map(str, post_ids))});")
w(f"UPDATE journal_entries SET status = 'POSTED' WHERE journal_entry_id IN ({', '.join(map(str, rev_ids))});   -- Reversal หลังรายการเดิม POSTED แล้ว")
w('')

w('-- ===== 8) Assets =====')
ins('assets', ['asset_id', 'asset_code', 'asset_name', 'asset_category_id', 'purchase_price', 'purchase_date', 'salvage_value', 'useful_life_years', 'custodian_emp_id', 'dept_id', 'supplier_id', 'status'], ASSETS)
ins('asset_maintenance', ['asset_id', 'maintenance_date', 'description', 'cost', 'performed_by', 'next_due_date'], [(m[0], D(m[1]), m[2], m[3], m[4], D(m[5]) if m[5] else None) for m in MAINT])
ins('asset_transfers', ['asset_id', 'from_emp_id', 'to_emp_id', 'from_dept_id', 'to_dept_id', 'transfer_date', 'reason'], [(t[0], t[1], t[2], t[3], t[4], D(t[5]), t[6]) for t in TRANSFERS])

w('-- ===== 9) Documents =====')
ins('documents', ['document_id', 'document_no', 'title', 'category_id', 'project_id', 'created_by_emp_id', 'description', 'status', 'approval_request_id', 'created_at'],
    [(d_[0], d_[1], d_[2], d_[3], d_[4], d_[5], d_[7], d_[6], DOC_AR.get(d_[0]), at(TODAY - timedelta(days=45 - d_[0] * 3), 9, 0)) for d_ in DOCS])
ins('document_versions', ['document_id', 'version_no', 'file_name', 'stored_path', 'mime_type', 'file_size_bytes', 'uploaded_by_emp_id', 'uploaded_at', 'change_note'],
    [(d_[0], k, f, f'storage/documents/{d_[1]}/v{k}_{f}', mt, sz, d_[5], at(TODAY - timedelta(days=45 - d_[0] * 3 - k), 10, 0), note)
     for d_ in DOCS for k, (f, mt, sz, note) in enumerate(d_[8], 1)])

w('-- ===== 10) Helpdesk =====')
def reporter(x): return UN(x) if x.startswith('customer') else U(x)
ins('support_tickets', ['ticket_id', 'ticket_no', 'reporter_user_id', 'customer_id', 'project_id', 'ticket_type', 'category', 'subject', 'description', 'priority', 'status', 'assignee_emp_id', 'opened_at', 'resolved_at', 'closed_at'],
    [(t[0], t[1], reporter(t[2]), t[3], t[4], t[5], t[6], t[7], t[8], t[9], t[10], t[11], t[12], t[13], t[14]) for t in TICKETS])
crow = []
for t in TICKETS:
    for k, (author, text, internal, st) in enumerate(t[15], 1):
        crow.append((t[0], U(author), text, internal, st, t[12] + timedelta(hours=k)))
ins('ticket_comments', ['ticket_id', 'author_user_id', 'comment_text', 'is_internal', 'status_change_to', 'created_at'], crow)

w('-- ===== 11) Communication: announcements, notifications =====')
ins('announcements', ['announcement_id', 'title', 'body', 'target_dept_id', 'published_by_emp_id', 'published_at', 'expires_at', 'is_pinned'], ANNOUNCE)
ins('notifications', ['notification_id', 'user_id', 'notif_type', 'title', 'message', 'link_url', 'is_read', 'read_at', 'created_at'],
    [(n['id'], U(n['user'][1]) if n['user'][0] == 'emp' else UN(n['user'][1]), n['typ'], n['title'], n['msg'], n['link'], n['read'] is not None, n['read'], n['created']) for n in NOTIFS])

w('-- ===== 12) Admin: login_history, audit_logs, backup_logs =====')
ins('login_history', ['user_id', 'username_tried', 'success', 'ip_address', 'user_agent', 'logged_at'],
    [(UN(l[0]) if l[0] else Raw('NULL'), l[1], l[2], l[3], l[4], l[5]) for l in LOGINS])
w("UPDATE users u SET last_login_at = x.t FROM (SELECT user_id, max(logged_at) AS t FROM login_history WHERE success GROUP BY user_id) x WHERE x.user_id = u.user_id;")
w('')
ins('audit_logs', ['user_id', 'action', 'entity_table', 'entity_id', 'old_data', 'new_data', 'ip_address', 'created_at'],
    [(UN(a[0]), a[1], a[2], a[3], Raw(f"'{a[4]}'::jsonb") if a[4] else Raw('NULL'), Raw(f"'{a[5]}'::jsonb"), '10.10.0.10', a[6]) for a in AUDIT])
ins('backup_logs', ['kind', 'file_name', 'source_db', 'target_db', 'status', 'note', 'performed_by_user_id', 'started_at', 'finished_at'],
    [(b[0], b[1], b[2], b[3], b[4], b[5], U(b[6]), b[7], b[8]) for b in BACKUPS])

w('-- ===== 13) setval(): ทุกตารางที่เพิ่มข้อมูลในไฟล์นี้ =====')
SEQ_TABLES = [('holidays', 'holiday_id'), ('suppliers', 'supplier_id'), ('item_categories', 'category_id'), ('units', 'unit_id'), ('inventory_items', 'item_id'),
              ('warehouses', 'warehouse_id'), ('asset_categories', 'asset_category_id'), ('document_categories', 'category_id'), ('services_catalog', 'service_id'),
              ('customer_contacts', 'contact_id'), ('approval_requests', 'approval_request_id'), ('approval_actions', 'action_id'), ('leave_balances', 'balance_id'),
              ('leave_requests', 'leave_request_id'), ('attendance', 'attendance_id'), ('payroll_runs', 'payroll_run_id'), ('payroll_adjustments', 'adjustment_id'),
              ('payslips', 'payslip_id'), ('milestones', 'milestone_id'), ('tasks', 'task_id'), ('time_entries', 'time_entry_id'), ('leads', 'lead_id'),
              ('opportunities', 'opportunity_id'), ('quotations', 'quotation_id'), ('quotation_items', 'quotation_item_id'), ('contracts', 'contract_id'),
              ('interaction_logs', 'interaction_id'), ('purchase_requisitions', 'pr_id'), ('purchase_requisition_items', 'pr_item_id'), ('purchase_orders', 'po_id'),
              ('purchase_order_items', 'po_item_id'), ('goods_receipts', 'gr_id'), ('goods_receipt_items', 'gr_item_id'), ('stock_transactions', 'stock_txn_id'),
              ('stock_counts', 'count_id'), ('stock_count_lines', 'count_line_id'), ('invoices', 'invoice_id'), ('receipts', 'receipt_id'), ('bills', 'bill_id'),
              ('payment_vouchers', 'voucher_id'), ('expenses', 'expense_id'), ('journal_entries', 'journal_entry_id'), ('journal_lines', 'journal_line_id'),
              ('assets', 'asset_id'), ('asset_maintenance', 'maintenance_id'), ('asset_transfers', 'transfer_id'), ('documents', 'document_id'),
              ('document_versions', 'version_id'), ('support_tickets', 'ticket_id'), ('ticket_comments', 'comment_id'), ('announcements', 'announcement_id'),
              ('notifications', 'notification_id'), ('login_history', 'login_id'), ('audit_logs', 'audit_id'), ('backup_logs', 'backup_id')]
w('DO $$')
w('DECLARE r record; seq text; mx bigint;')
w('BEGIN')
w('  FOR r IN SELECT * FROM (VALUES')
w(',\n'.join(f"      ('{t}', '{c}')" for t, c in SEQ_TABLES) + ') AS t(tbl, col)')
w('  LOOP')
w('    seq := pg_get_serial_sequence(r.tbl, r.col);')
w("    EXECUTE format('SELECT max(%I) FROM %I', r.col, r.tbl) INTO mx;")
w('    PERFORM setval(seq, COALESCE(mx, 1), mx IS NOT NULL);')
w('  END LOOP;')
w('END $$;')
w('')
w('-- ===== 14) ตรวจผลก่อน COMMIT =====')
CHK = [
    ("SELECT count(*) FROM approval_requests", f'= {len(AR)}', 'จำนวนคำขออนุมัติ'),
    ("SELECT count(DISTINCT workflow_id) FROM approval_requests", '= 7', 'ต้องมีคำขอครบทั้ง 7 workflow'),
    ("SELECT count(*) FROM approval_requests ar WHERE ar.status = 'APPROVED' AND (SELECT count(*) FROM approval_actions aa WHERE aa.approval_request_id = ar.approval_request_id AND aa.action = 'APPROVE') <> (SELECT count(*) FROM approval_workflow_steps s WHERE s.workflow_id = ar.workflow_id)", '= 0', 'คำขอที่อนุมัติแล้วต้องมี APPROVE ครบทุกขั้น'),
    ("SELECT count(*) FROM attendance", f'= {len(ATT)}', 'จำนวน attendance'),
    ("SELECT count(*) FROM attendance a JOIN leave_requests l ON l.emp_id = a.emp_id AND l.status = 'APPROVED' AND a.work_date BETWEEN l.start_date AND l.end_date WHERE a.status <> 'LEAVE'", '= 0', 'วันที่ลาอนุมัติต้องเป็นสถานะ LEAVE'),
    ("SELECT count(*) FROM v_leave_balance WHERE remaining_days < 0", '= 0', 'วันลาคงเหลือต้องไม่ติดลบ'),
    ("SELECT count(*) FROM payroll_runs WHERE status = 'PAID_SIMULATED'", '= 2', 'รอบเงินเดือนจ่ายแล้ว 2 รอบ'),
    ("SELECT count(*) FROM payslips", f'= {len(SLIPS)}', 'จำนวนสลิป'),
    ("SELECT count(*) FROM payslips ps JOIN payroll_runs pr USING (payroll_run_id) WHERE ps.base_salary <> (SELECT s.base_salary FROM salaries s WHERE s.emp_id = ps.emp_id AND s.effective_date <= (make_date(pr.period_year, pr.period_month, 1) + interval '1 month - 1 day')::date ORDER BY s.effective_date DESC LIMIT 1)", '= 0', 'ฐานเงินเดือนในสลิปต้องตรงกับกติกาวันสุดท้ายของงวด'),
    ("SELECT count(*) FROM payroll_adjustments WHERE status = 'APPLIED' AND NOT EXISTS (SELECT 1 FROM payslips p WHERE p.payroll_run_id = payroll_adjustments.payroll_run_id AND p.emp_id = payroll_adjustments.emp_id)", '= 0', 'adjustment ที่ APPLIED ต้องมีสลิป'),
    ("SELECT count(*) FROM journal_entries WHERE status = 'POSTED'", f'= {len(post_ids) + len(rev_ids)}', 'จำนวนสมุดรายวันที่ POSTED'),
    ("SELECT count(*) FROM journal_entries WHERE status = 'DRAFT'", '= 1', 'ต้องมีสมุดรายวัน DRAFT 1 รายการ'),
    ("SELECT abs(sum(debit) - sum(credit)) FROM journal_lines jl JOIN journal_entries je USING (journal_entry_id) WHERE je.status = 'POSTED'", '= 0', 'บัญชีแยกประเภทต้องสมดุล'),
    ("SELECT count(*) FROM v_stock_balance WHERE qty_on_hand < 0", '= 0', 'สต็อกต้องไม่ติดลบ'),
    ("SELECT count(*) FROM inventory_items i WHERE (SELECT COALESCE(sum(qty_on_hand), 0) FROM v_stock_balance b WHERE b.item_id = i.item_id) < i.reorder_level", '>= 1', 'ต้องมีสินค้าต่ำกว่าจุดสั่งซื้อ'),
    ("SELECT count(*) FROM v_ar_balance WHERE outstanding_amount < 0", '= 0', 'ลูกหนี้คงค้างต้องไม่ติดลบ'),
    ("SELECT count(*) FROM v_ap_balance WHERE outstanding_amount < 0", '= 0', 'เจ้าหนี้คงค้างต้องไม่ติดลบ'),
    ("SELECT count(*) FROM invoices i WHERE status = 'PAID' AND (SELECT COALESCE(sum(amount), 0) FROM receipts r WHERE r.invoice_id = i.invoice_id) <> i.total_amount", '= 0', 'ใบแจ้งหนี้ PAID ต้องรับเงินครบ'),
    ("SELECT count(*) FROM support_tickets WHERE customer_id IS NOT NULL", '>= 3', 'ต้องมี Ticket จากลูกค้า'),
    ("SELECT count(*) FROM support_tickets t JOIN users u ON u.user_id = t.reporter_user_id WHERE t.customer_id IS NOT NULL AND u.customer_id <> t.customer_id", '= 0', 'Ticket ลูกค้าต้องแจ้งโดยบัญชีของลูกค้ารายนั้น'),
    ("SELECT count(*) FROM notifications WHERE NOT is_read", '>= 1', 'ต้องมีแจ้งเตือนที่ยังไม่อ่าน'),
    ("SELECT count(*) FROM time_entries t WHERE NOT EXISTS (SELECT 1 FROM project_assignments a WHERE a.emp_id = t.emp_id AND a.project_id = t.project_id AND a.assigned_date <= t.work_date AND (a.end_date IS NULL OR t.work_date <= a.end_date))", '= 0', 'time entry ต้องอยู่ในช่วงที่เป็นสมาชิกโครงการ'),
]
w('DO $$')
w('DECLARE n numeric;')
w('BEGIN')
for sql, cond, msg in CHK:
    w(f'  n := ({sql});')
    w(f"  IF NOT (n {cond}) THEN RAISE EXCEPTION '{msg} (ได้ %)', n; END IF;")
w('END $$;')
w('')
w('COMMIT;')
open(OUT, 'w', encoding='utf-8', newline='\n').write('\n'.join(OUTL) + '\n')
print('written', OUT)
print(f'approval_requests {len(AR)} actions {len(AA)} | leave {len(LEAVES)} attendance {len(ATT)} | payroll runs {len(RUNS)} adjustments {len(ADJ)} payslips {len(SLIPS)}')
print(f'milestones {len(MILESTONES)} tasks {len(TASKS)} time {len(TIME)} | leads {len(LEADS)} opps {len(OPPS)} quotes {len(QUOTES)} contracts {len(CONTRACTS)} interactions {len(INTERACT)}')
print(f'PR {len(PRS)} PO {len(POS_)} GR {len(GRS)} stock {len(STOCK)} | invoices {len(INVOICES)} receipts {len(RECEIPTS)} bills {len(BILLS)} vouchers {len(VOUCHERS)} expenses {len(EXPENSES)} journals {len(JE)} lines {sum(len(j["lines"]) for j in JE)}')
print(f'assets {len(ASSETS)} docs {len(DOCS)} tickets {len(TICKETS)} comments {len(crow)} notifications {len(NOTIFS)} logins {len(LOGINS)} audit {len(AUDIT)}')
print('low stock items:', low)
