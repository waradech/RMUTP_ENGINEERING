"""Payroll Simulator: สูตรคำนวณจำลอง, รอบเงินเดือน DRAFT -> CALCULATED -> APPROVED -> PAID_SIMULATED, สลิป, ค่าตั้ง และสิทธิ์"""
from decimal import Decimal

import psycopg
import pytest

from app import payroll_calc as calc

RATES = calc.Rates(sso_rate_pct=Decimal(5), sso_wage_floor=1650, sso_wage_cap=15000, sso_monthly_cap=750, ot_multiplier=Decimal('1.5'),
                   ot_holiday_multiplier=Decimal(3), work_hours_per_month=Decimal(240), personal_allowance=60000,
                   expense_deduction_pct=Decimal(50), expense_deduction_cap=100000,
                   brackets=((0, 150000, Decimal(0)), (150000, 300000, Decimal(5)), (300000, 500000, Decimal(10)), (500000, 750000, Decimal(15)),
                             (750000, 1000000, Decimal(20)), (1000000, 2000000, Decimal(25)), (2000000, 5000000, Decimal(30)), (5000000, None, Decimal(35))))


# ---------------- สูตร (unit) ----------------
@pytest.mark.parametrize('base, sso', [(1000, 83), (1650, 83), (10000, 500), (15000, 750), (90000, 750)])
def test_social_security_floor_cap_and_rounding(base, sso):
    assert calc.social_security(base, RATES) == sso                 # 1000 -> ฐานขั้นต่ำ 1650 x 5% = 82.5 -> 83 (ROUND_HALF_UP)


@pytest.mark.parametrize('base, tax', [(20000, 0), (30000, 171), (32000, 271), (45000, 1217), (90000, 8100)])
def test_progressive_withholding_tax(base, tax):
    assert calc.withholding_tax(base, calc.social_security(base, RATES), RATES) == tax


def test_ot_normal_and_holiday_multipliers():
    assert calc.ot_pay(30000, RATES, 90) == 281                     # 30000/240 x 1.5 x 1.5 ชม. = 281.25
    assert calc.ot_pay(30000, RATES, 0, 60) == 375                  # วันหยุด x3
    assert calc.ot_pay(32000, RATES, 90, 60) == 700
    assert calc.ot_pay(30000, RATES, 0, 0) == 0


def test_payslip_totals_match_database_check_formula():
    s = calc.payslip(32000, RATES, ot_normal_min=90, ot_holiday_min=60, allowance=1500, deduction=500)
    assert s == {'base_salary': 32000, 'ot_pay': 700, 'allowance': 1500, 'bonus': 0, 'commission': 0, 'other_deduction': 500,
                 'social_security': 750, 'withholding_tax': 271, 'gross_pay': 34200, 'net_pay': 32679}


@pytest.mark.parametrize('rows, msg', [([], 'อย่างน้อย'), ([(100, None, Decimal(0))], 'เริ่มที่ 0'), ([(0, 100, Decimal(0))], 'ขั้นสุดท้าย'),
                                       ([(0, 100, Decimal(0)), (150, None, Decimal(5))], 'ต้องเท่ากับ'), ([(0, None, Decimal(101))], '0-100'),
                                       ([(0, 0, Decimal(0)), (0, None, Decimal(5))], 'มากกว่า')])
def test_bracket_validation(rows, msg):
    with pytest.raises(ValueError, match=msg):
        calc.validate_brackets(rows)


# ---------------- รอบเงินเดือน (API + PostgreSQL) ----------------
@pytest.fixture
def nov_data(modules):
    x = modules.execute
    x("INSERT INTO salaries (emp_id, base_salary, effective_date) VALUES ('E002', 32000, '2026-11-30'), ('E900', 95000, '2026-12-01')")
    x("""INSERT INTO attendance (emp_id, work_date, shift_id, status, ot_minutes) VALUES
         ('E002', '2026-11-10', 1, 'PRESENT', 90), ('E002', '2026-11-14', 1, 'PRESENT', 60), ('E002', '2026-10-20', 1, 'PRESENT', 120)""")
    x("""INSERT INTO payroll_adjustments (emp_id, period_year, period_month, adj_type, amount, description) VALUES
         ('E002', 2026, 11, 'ALLOWANCE', 1500, 'ค่าเดินทาง'), ('E002', 2026, 11, 'DEDUCTION', 500, 'ค่าบัตรพนักงาน'),
         ('E002', 2026, 12, 'BONUS', 9000, 'โบนัสปลายปี'), ('E007', 2026, 11, 'BONUS', 1000, 'พนักงานพักงาน')""")
    return modules


def create_run(client, headers, y=2026, m=11):
    r = client.post('/payroll/runs', headers=headers, json={'period_year': y, 'period_month': m})
    assert r.status_code == 201, r.text
    return r.json()


def test_full_payroll_cycle(client, users, nov_data):
    run = create_run(client, users['payroll'])
    assert (run['status'], run['employees'], run['pending_adjustments']) == ('DRAFT', 0, 3)
    rid = run['payroll_run_id']
    d = client.post(f'/payroll/runs/{rid}/calculate', headers=users['payroll']).json()
    assert d['status'] == 'CALCULATED'
    slips = {s['emp_id']: s for s in d['payslips']}
    assert set(slips) == {'E001', 'E002', 'E900'}               # E003/E005/E006 ไม่มีเงินเดือน, E004 พ้นสภาพ, E007 พักงาน
    e2 = slips['E002']
    assert {k: e2[k] for k in ('base_salary', 'ot_pay', 'allowance', 'other_deduction', 'social_security', 'withholding_tax', 'gross_pay', 'net_pay')} == {
        'base_salary': 32000, 'ot_pay': 700, 'allowance': 1500, 'other_deduction': 500, 'social_security': 750, 'withholding_tax': 271,
        'gross_pay': 34200, 'net_pay': 32679}
    assert slips['E900']['base_salary'] == 90000 and slips['E900']['net_pay'] == 81150      # เงินเดือน 1 ธ.ค. ยังไม่มีผลกับงวด พ.ย.
    assert slips['E001']['net_pay'] == 45000 - 750 - 1217
    assert d['total_net'] == sum(s['net_pay'] for s in d['payslips']) and d['pending_adjustments'] == 1      # เหลือของ E007 (ไม่ถูกคำนวณ)
    assert {x['department']: x['employees'] for x in d['by_department']} == {'ฝ่ายไอที': 2, 'ฝ่ายบุคคล': 1}
    adj = nov_data.execute("SELECT emp_id, period_month, status, payroll_run_id FROM payroll_adjustments ORDER BY adjustment_id").fetchall()
    assert [(a['emp_id'], a['status'], a['payroll_run_id']) for a in adj] == [('E002', 'APPLIED', rid), ('E002', 'APPLIED', rid), ('E002', 'PENDING', None), ('E007', 'PENDING', None)]

    again = client.post(f'/payroll/runs/{rid}/calculate', headers=users['payroll']).json()          # คำนวณซ้ำไม่นับรายการปรับซ้ำ
    assert {s['emp_id']: s['net_pay'] for s in again['payslips']} == {s['emp_id']: s['net_pay'] for s in d['payslips']}

    assert client.post(f'/payroll/runs/{rid}/approve', headers=users['payroll']).status_code == 403      # ไม่มี payroll:approve
    assert client.post(f'/payroll/runs/{rid}/pay', headers=users['finance']).status_code == 409          # ต้องอนุมัติก่อน
    a = client.post(f'/payroll/runs/{rid}/approve', headers=users['finance']).json()
    assert a['status'] == 'APPROVED' and a['approved_at']
    assert client.post(f'/payroll/runs/{rid}/calculate', headers=users['payroll']).status_code == 409    # ล็อกหลังอนุมัติ
    assert client.post(f'/payroll/runs/{rid}/approve', headers=users['finance']).status_code == 409
    p = client.post(f'/payroll/runs/{rid}/pay', headers=users['finance']).json()
    assert p['status'] == 'PAID_SIMULATED' and 'ไม่มีการจ่ายเงินจริง' in p['disclaimer']
    assert client.post(f'/payroll/runs/{rid}/pay', headers=users['finance']).status_code == 409
    actions = [r['action'] for r in nov_data.execute("SELECT action FROM audit_logs WHERE entity_table = 'payroll_runs' ORDER BY audit_id").fetchall()]
    assert actions == ['CREATE', 'CALCULATE', 'CALCULATE', 'APPROVE', 'PAY_SIMULATED']


def test_base_salary_is_taken_at_last_day_of_period(client, users, nov_data):
    oct_run = create_run(client, users['payroll'], 2026, 10)
    d = client.post(f"/payroll/runs/{oct_run['payroll_run_id']}/calculate", headers=users['payroll']).json()
    e2 = next(s for s in d['payslips'] if s['emp_id'] == 'E002')
    assert (e2['base_salary'], e2['ot_pay'], e2['allowance']) == (30000, 375, 0)       # 32000 มีผล 30 พ.ย. / OT ต.ค. 120 นาที / ไม่มีรายการปรับของ ต.ค.


def test_approver_must_not_be_run_creator(client, users, nov_data):
    run = create_run(client, users['admin'])                                         # SUPER_ADMIN มีทุกสิทธิ์
    rid = run['payroll_run_id']
    client.post(f'/payroll/runs/{rid}/calculate', headers=users['admin'])
    r = client.post(f'/payroll/runs/{rid}/approve', headers=users['admin'])
    assert r.status_code == 403 and 'แบ่งแยกหน้าที่' in r.text
    assert client.post(f'/payroll/runs/{rid}/approve', headers=users['finance']).status_code == 200


def test_database_locks_approved_payslips(client, users, nov_data):
    rid = create_run(client, users['payroll'])['payroll_run_id']
    client.post(f'/payroll/runs/{rid}/calculate', headers=users['payroll'])
    client.post(f'/payroll/runs/{rid}/approve', headers=users['finance'])
    with pytest.raises(psycopg.errors.RaiseException), nov_data.transaction():
        nov_data.execute("UPDATE payslips SET net_pay = net_pay + 1, gross_pay = gross_pay + 1, base_salary = base_salary + 1 WHERE payroll_run_id = %s", (rid,))
    with pytest.raises(psycopg.errors.RaiseException), nov_data.transaction():
        nov_data.execute("UPDATE payroll_runs SET status = 'DRAFT' WHERE payroll_run_id = %s", (rid,))


@pytest.mark.parametrize('body, status', [({'period_year': 2026, 'period_month': 12}, 422), ({'period_year': 2026, 'period_month': 13}, 422),
                                          ({'period_year': 1999, 'period_month': 1}, 422)])
def test_run_creation_validation(client, users, modules, body, status):
    assert client.post('/payroll/runs', headers=users['payroll'], json=body).status_code == status


def test_duplicate_period_rejected(client, users, modules):
    create_run(client, users['payroll'])
    assert client.post('/payroll/runs', headers=users['payroll'], json={'period_year': 2026, 'period_month': 11}).status_code == 409


def test_payslip_visibility(client, users, nov_data):
    rid = create_run(client, users['payroll'])['payroll_run_id']
    slips = {s['emp_id']: s['payslip_id'] for s in client.post(f'/payroll/runs/{rid}/calculate', headers=users['payroll']).json()['payslips']}
    assert client.get('/payroll/my-payslips', headers=users['emp']).json() == []                    # ยังไม่อนุมัติ = พนักงานยังไม่เห็น
    assert client.get(f"/payroll/payslips/{slips['E002']}", headers=users['emp']).status_code == 404
    client.post(f'/payroll/runs/{rid}/approve', headers=users['finance'])
    mine = client.get('/payroll/my-payslips', headers=users['emp']).json()
    assert [(s['emp_id'], s['net_pay'], s['run_status']) for s in mine] == [('E002', 32679, 'APPROVED')]
    slip = client.get(f"/payroll/payslips/{slips['E002']}", headers=users['emp']).json()
    assert slip['ot_minutes'] == 150 and 'จำลอง' in slip['disclaimer']
    assert [(a['adj_type'], a['amount']) for a in slip['adjustments']] == [('ALLOWANCE', 1500), ('DEDUCTION', 500)]
    assert client.get(f"/payroll/payslips/{slips['E900']}", headers=users['emp']).status_code == 404   # ของคนอื่น
    assert client.get(f"/payroll/payslips/{slips['E900']}", headers=users['finance']).status_code == 200  # payroll:view
    assert client.get('/payroll/my-payslips', headers=users['customer']).status_code == 403


@pytest.mark.parametrize('who, path', [('emp', '/payroll/runs'), ('emp', '/payroll/settings'), ('hr', '/payroll/runs'), ('boss', '/payroll/runs/1')])
def test_payroll_data_restricted(client, users, who, path):
    assert client.get(path, headers=users[who]).status_code == 403


def test_settings_view_and_update(client, users, modules):
    s = client.get('/payroll/settings', headers=users['finance']).json()
    assert 'ระบบจำลองเพื่อการศึกษา' in s['disclaimer'] and len(s['tax_brackets']) == 8
    assert {x['setting_key']: Decimal(str(x['value'])) for x in s['settings']}['sso_rate_pct'] == 5
    r = client.put('/payroll/settings/sso_rate_pct', headers=users['payroll'], json={'value': '4.5'})
    assert r.status_code == 200 and {x['setting_key']: Decimal(str(x['value'])) for x in r.json()['settings']}['sso_rate_pct'] == Decimal('4.5')
    log = modules.execute("SELECT old_data, new_data FROM audit_logs WHERE entity_table = 'payroll_settings'").fetchone()
    assert Decimal(str(log['old_data']['value'])) == 5 and Decimal(str(log['new_data']['value'])) == Decimal('4.5')
    assert client.put('/payroll/settings/sso_rate_pct', headers=users['finance'], json={'value': '3'}).status_code == 403


@pytest.mark.parametrize('key, value, status', [('sso_monthly_cap', '700.5', 422), ('sso_rate_pct', '101', 422), ('ot_multiplier', '0.5', 422),
                                                ('sso_rate_pct', '-1', 422), ('sso_rate_pct', '1.12345', 422), ('nope', '1', 404),
                                                ('sso_monthly_cap', '700', 200), ('work_hours_per_month', '208', 200)])
def test_setting_validation(client, users, modules, key, value, status):
    assert client.put(f'/payroll/settings/{key}', headers=users['payroll'], json={'value': value}).status_code == status


def test_changed_rates_apply_to_recalculation(client, users, nov_data):
    rid = create_run(client, users['payroll'])['payroll_run_id']
    before = {s['emp_id']: s for s in client.post(f'/payroll/runs/{rid}/calculate', headers=users['payroll']).json()['payslips']}
    client.put('/payroll/settings/sso_monthly_cap', headers=users['payroll'], json={'value': '500'})
    client.put('/payroll/tax-brackets', headers=users['payroll'], json={'brackets': [{'min_income': 0, 'max_income': None, 'rate_pct': '0'}]})
    after = {s['emp_id']: s for s in client.post(f'/payroll/runs/{rid}/calculate', headers=users['payroll']).json()['payslips']}
    assert before['E002']['social_security'] == 750 and after['E002']['social_security'] == 500
    assert after['E002']['withholding_tax'] == 0 and after['E002']['net_pay'] == 34200 - 500 - 500


def test_tax_bracket_update_validation(client, users, modules):
    bad = {'brackets': [{'min_income': 0, 'max_income': 100000, 'rate_pct': '0'}, {'min_income': 200000, 'max_income': None, 'rate_pct': '5'}]}
    r = client.put('/payroll/tax-brackets', headers=users['payroll'], json=bad)
    assert r.status_code == 422 and 'ต้องเท่ากับ' in r.text
    assert len(client.get('/payroll/settings', headers=users['payroll']).json()['tax_brackets']) == 8      # ไม่เปลี่ยน
    good = {'brackets': [{'min_income': 0, 'max_income': 200000, 'rate_pct': '0'}, {'min_income': 200000, 'max_income': None, 'rate_pct': '10'}]}
    r = client.put('/payroll/tax-brackets', headers=users['payroll'], json=good)
    assert r.status_code == 200 and [b['min_income'] for b in r.json()['tax_brackets']] == [0, 200000]
    assert client.put('/payroll/tax-brackets', headers=users['emp'], json=good).status_code == 403
