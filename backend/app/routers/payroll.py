"""Payroll Simulator (ระบบจำลองเพื่อการศึกษา ไม่ใช่ระบบยื่นภาษีหรือจ่ายเงินจริง)

สิทธิ์
- payroll:view    ดูค่าตั้ง รอบเงินเดือน และสลิปทุกคน
- payroll:update  แก้อัตราจำลอง/ขั้นภาษี
- payroll:create  สร้างรอบ (DRAFT) และคำนวณ (-> CALCULATED, คำนวณซ้ำได้จนกว่าจะอนุมัติ)
- payroll:approve อนุมัติ (-> APPROVED) และบันทึกจ่ายจำลอง (-> PAID_SIMULATED) ผู้อนุมัติต้องไม่ใช่ผู้สร้างรอบ
- พนักงานทุกคนดูสลิปของตนเองได้ เฉพาะรอบที่อนุมัติแล้ว

กติกาคำนวณ
- ฐานเงินเดือน = salaries แถวที่ effective_date ล่าสุด และ <= วันสุดท้ายของเดือนที่คำนวณ
- พนักงานที่รวม: เริ่มงานไม่หลังวันสุดท้ายของเดือน, ยังไม่พ้นสภาพก่อนวันสุดท้ายของเดือน, ไม่อยู่ในสถานะพักงาน และมีฐานเงินเดือน
- OT จาก attendance.ot_minutes ของเดือนนั้น (วันเสาร์-อาทิตย์และวันหยุดบริษัทใช้ตัวคูณวันหยุด)
- รายการปรับ (payroll_adjustments) สถานะ PENDING ของงวดนั้นถูกผูกเป็น APPLIED กับรอบ (คำนวณซ้ำจะปลดแล้วผูกใหม่)
- ห้ามแก้ไขหลัง APPROVED (trigger fn_payroll_runs_guard / fn_payroll_locked_guard ในฐานข้อมูลกันซ้ำอีกชั้น)
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import payroll_calc as calc
from ..audit import audit
from ..clock import get_now, month_bounds
from ..db import get_conn
from ..errors import map_db_errors
from ..schemas import Strict
from ..security import CurrentUser, require_access

router = APIRouter(tags=['payroll'])
DISCLAIMER = ('ระบบจำลองเพื่อการศึกษา: อัตราประกันสังคม OT และขั้นภาษีเป็นค่าสมมติที่ปรับได้ '
              'ไม่ใช่อัตราตามกฎหมายปัจจุบัน ไม่ใช่ระบบยื่นภาษี และไม่มีการจ่ายเงินจริง')


# ---------------- schemas ----------------
class SettingOut(BaseModel):
    setting_key: str
    value_type: str
    value: Decimal | int
    description: str | None = None
    updated_at: datetime


class BracketIO(Strict):
    min_income: int = Field(ge=0)
    max_income: int | None = Field(default=None, gt=0)
    rate_pct: Decimal = Field(ge=0, le=100)


class SettingsOut(BaseModel):
    disclaimer: str
    settings: list[SettingOut]
    tax_brackets: list[BracketIO]


class SettingUpdate(Strict):
    value: Decimal = Field(ge=0, description='RATE = ทศนิยมได้, AMOUNT = บาทเต็ม')


class BracketsUpdate(Strict):
    brackets: list[BracketIO] = Field(min_length=1, max_length=20)


class RunCreate(Strict):
    period_year: int = Field(ge=2000, le=2200)
    period_month: int = Field(ge=1, le=12)


class RunOut(BaseModel):
    payroll_run_id: int
    period_year: int
    period_month: int
    status: str
    run_by_user_id: int | None = None
    run_by: str | None = None
    created_at: datetime
    approved_at: datetime | None = None
    employees: int
    total_gross: int
    total_net: int
    total_social_security: int
    total_withholding_tax: int


class PayslipOut(BaseModel):
    payslip_id: int
    payroll_run_id: int
    period_year: int
    period_month: int
    run_status: str
    emp_id: str
    full_name: str
    position: str
    department: str
    base_salary: int
    ot_pay: int
    allowance: int
    bonus: int
    commission: int
    other_deduction: int
    social_security: int
    withholding_tax: int
    gross_pay: int
    net_pay: int


class DeptTotal(BaseModel):
    department: str
    employees: int
    total_gross: int
    total_net: int


class RunDetail(RunOut):
    disclaimer: str
    payslips: list[PayslipOut]
    by_department: list[DeptTotal]
    pending_adjustments: int = Field(description='รายการปรับของงวดนี้ที่ยังไม่ถูกนำไปคำนวณ')


class PayslipDetail(PayslipOut):
    disclaimer: str
    adjustments: list[dict]
    ot_minutes: int


RUN_SELECT = """SELECT r.payroll_run_id, r.period_year, r.period_month, r.status, r.run_by_user_id, u.username AS run_by, r.created_at, r.approved_at,
                       count(p.payslip_id)::int AS employees, COALESCE(sum(p.gross_pay), 0)::bigint AS total_gross,
                       COALESCE(sum(p.net_pay), 0)::bigint AS total_net, COALESCE(sum(p.social_security), 0)::bigint AS total_social_security,
                       COALESCE(sum(p.withholding_tax), 0)::bigint AS total_withholding_tax
                  FROM payroll_runs r LEFT JOIN users u ON u.user_id = r.run_by_user_id LEFT JOIN payslips p ON p.payroll_run_id = r.payroll_run_id"""
SLIP_SELECT = """SELECT p.payslip_id, p.payroll_run_id, r.period_year, r.period_month, r.status AS run_status, p.emp_id, e.full_name,
                        pos.position_name AS position, d.dept_name AS department, p.base_salary, p.ot_pay, p.allowance, p.bonus, p.commission,
                        p.other_deduction, p.social_security, p.withholding_tax, p.gross_pay, p.net_pay
                   FROM payslips p JOIN payroll_runs r ON r.payroll_run_id = p.payroll_run_id JOIN employees e ON e.emp_id = p.emp_id
                   JOIN positions pos ON pos.position_id = e.position_id JOIN departments d ON d.dept_id = e.dept_id"""
RELEASED = ('APPROVED', 'PAID_SIMULATED')


# ---------------- settings ----------------
def _settings(conn: psycopg.Connection) -> dict:
    rows = conn.execute("""SELECT setting_key, value_type, COALESCE(rate_value, amount_value) AS value, description, updated_at
                             FROM payroll_settings ORDER BY setting_key""").fetchall()
    brackets = conn.execute("SELECT min_income, max_income, rate_pct FROM payroll_tax_brackets ORDER BY min_income").fetchall()
    return {'disclaimer': DISCLAIMER, 'settings': rows, 'tax_brackets': brackets}


def load_rates(conn: psycopg.Connection) -> calc.Rates:
    try:
        return calc.Rates.from_rows(conn.execute("SELECT * FROM payroll_settings").fetchall(),
                                    conn.execute("SELECT * FROM payroll_tax_brackets").fetchall())
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get('/payroll/settings', response_model=SettingsOut, summary='อัตราจำลอง (ประกันสังคม OT ภาษี)')
def get_payroll_settings(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('payroll:view'))):
    return _settings(conn)


@router.put('/payroll/settings/{setting_key}', response_model=SettingsOut, summary='แก้อัตราจำลอง 1 รายการ')
def update_setting(setting_key: str, body: SettingUpdate, request: Request, conn: psycopg.Connection = Depends(get_conn),
                   user: CurrentUser = Depends(require_access('payroll:update'))):
    with map_db_errors(), conn.transaction():
        row = conn.execute("SELECT value_type, rate_value, amount_value FROM payroll_settings WHERE setting_key = %s FOR UPDATE",
                           (setting_key,)).fetchone()
        if row is None:
            raise HTTPException(404, f'ไม่พบค่าตั้ง {setting_key}')
        value: Decimal | int = body.value
        if row['value_type'] == 'AMOUNT':
            if value != value.to_integral_value():
                raise HTTPException(422, 'ค่าประเภทจำนวนเงินต้องเป็นบาทเต็ม')
            value = int(value)
        elif value.as_tuple().exponent < -4:
            raise HTTPException(422, 'อัตราทศนิยมได้ไม่เกิน 4 ตำแหน่ง')
        lo, hi = calc.LIMITS.get(setting_key, (0, 10**12))
        if not lo <= value <= hi:
            raise HTTPException(422, f'{setting_key} ต้องอยู่ระหว่าง {lo} ถึง {hi}')
        col = 'amount_value' if row['value_type'] == 'AMOUNT' else 'rate_value'
        conn.execute(f"UPDATE payroll_settings SET {col} = %s, updated_by_user_id = %s, updated_at = now() WHERE setting_key = %s",
                     (value, user.user_id, setting_key))
        audit(conn, request, user, 'UPDATE', 'payroll_settings', setting_key, old={'value': row[col]}, new={'value': value})
    return _settings(conn)


@router.put('/payroll/tax-brackets', response_model=SettingsOut, summary='แทนที่ขั้นภาษีจำลองทั้งชุด')
def update_brackets(body: BracketsUpdate, request: Request, conn: psycopg.Connection = Depends(get_conn),
                    user: CurrentUser = Depends(require_access('payroll:update'))):
    rows = sorted(((b.min_income, b.max_income, b.rate_pct) for b in body.brackets), key=lambda r: r[0])
    try:
        calc.validate_brackets(rows)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    with map_db_errors(), conn.transaction():
        conn.execute("LOCK TABLE payroll_tax_brackets IN SHARE ROW EXCLUSIVE MODE")
        old = conn.execute("SELECT min_income, max_income, rate_pct FROM payroll_tax_brackets ORDER BY min_income").fetchall()
        conn.execute("DELETE FROM payroll_tax_brackets")
        for lo, hi, rate in rows:
            conn.execute("INSERT INTO payroll_tax_brackets (min_income, max_income, rate_pct) VALUES (%s, %s, %s)", (lo, hi, rate))
        audit(conn, request, user, 'UPDATE', 'payroll_tax_brackets', 'ALL', old={'brackets': old},
              new={'brackets': [dict(min_income=a, max_income=b, rate_pct=c) for a, b, c in rows]})
    return _settings(conn)


# ---------------- runs ----------------
def _run(conn: psycopg.Connection, run_id: int) -> dict:
    row = conn.execute(RUN_SELECT + ' WHERE r.payroll_run_id = %s GROUP BY r.payroll_run_id, u.username', (run_id,)).fetchone()
    if row is None:
        raise HTTPException(404, 'ไม่พบรอบเงินเดือน')
    return row


def _run_detail(conn: psycopg.Connection, run_id: int) -> dict:
    run = _run(conn, run_id)
    run['disclaimer'] = DISCLAIMER
    run['payslips'] = conn.execute(SLIP_SELECT + ' WHERE p.payroll_run_id = %s ORDER BY p.emp_id', (run_id,)).fetchall()
    run['by_department'] = conn.execute(
        """SELECT d.dept_name AS department, count(*)::int AS employees, sum(p.gross_pay)::bigint AS total_gross, sum(p.net_pay)::bigint AS total_net
             FROM payslips p JOIN employees e ON e.emp_id = p.emp_id JOIN departments d ON d.dept_id = e.dept_id
            WHERE p.payroll_run_id = %s GROUP BY d.dept_id, d.dept_name ORDER BY d.dept_id""", (run_id,)).fetchall()
    run['pending_adjustments'] = conn.execute(
        "SELECT count(*)::int AS n FROM payroll_adjustments WHERE period_year = %s AND period_month = %s AND status = 'PENDING'",
        (run['period_year'], run['period_month'])).fetchone()['n']
    return run


@router.get('/payroll/runs', response_model=list[RunOut], summary='รอบเงินเดือนทั้งหมด')
def list_runs(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('payroll:view'))):
    return conn.execute(RUN_SELECT + ' GROUP BY r.payroll_run_id, u.username ORDER BY r.period_year DESC, r.period_month DESC').fetchall()


@router.get('/payroll/runs/{run_id}', response_model=RunDetail, summary='รายละเอียดรอบเงินเดือนและสลิปทุกคน')
def get_run(run_id: int, conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('payroll:view'))):
    return _run_detail(conn, run_id)


@router.post('/payroll/runs', response_model=RunDetail, status_code=201, summary='สร้างรอบเงินเดือน (DRAFT)')
def create_run(body: RunCreate, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
               user: CurrentUser = Depends(require_access('payroll:create'))):
    if (body.period_year, body.period_month) > (now.year, now.month):
        raise HTTPException(422, 'สร้างรอบเงินเดือนล่วงหน้าเกินเดือนปัจจุบันไม่ได้')
    with map_db_errors(), conn.transaction():
        rid = conn.execute("INSERT INTO payroll_runs (period_year, period_month, status, run_by_user_id) VALUES (%s, %s, 'DRAFT', %s) RETURNING payroll_run_id",
                           (body.period_year, body.period_month, user.user_id)).fetchone()['payroll_run_id']
        audit(conn, request, user, 'CREATE', 'payroll_runs', rid, new={**body.model_dump(), 'status': 'DRAFT'})
    return _run_detail(conn, rid)


def calculate(conn: psycopg.Connection, run: dict, rates: calc.Rates) -> int:
    """คำนวณสลิปทั้งรอบใหม่ทั้งหมด (เรียกภายใน transaction) คืนจำนวนสลิป"""
    run_id, y, m = run['payroll_run_id'], run['period_year'], run['period_month']
    first, last = month_bounds(y, m)
    conn.execute("DELETE FROM payslips WHERE payroll_run_id = %s", (run_id,))
    conn.execute("UPDATE payroll_adjustments SET status = 'PENDING', payroll_run_id = NULL WHERE payroll_run_id = %s AND status = 'APPLIED'", (run_id,))
    emps = conn.execute(
        """SELECT e.emp_id,
                  (SELECT s.base_salary FROM salaries s WHERE s.emp_id = e.emp_id AND s.effective_date <= %(last)s
                    ORDER BY s.effective_date DESC LIMIT 1) AS base,
                  COALESCE((SELECT sum(a.ot_minutes) FROM attendance a WHERE a.emp_id = e.emp_id AND a.work_date BETWEEN %(first)s AND %(last)s
                             AND EXTRACT(ISODOW FROM a.work_date) < 6
                             AND NOT EXISTS (SELECT 1 FROM holidays h WHERE h.holiday_date = a.work_date AND h.is_active)), 0)::int AS ot_normal,
                  COALESCE((SELECT sum(a.ot_minutes) FROM attendance a WHERE a.emp_id = e.emp_id AND a.work_date BETWEEN %(first)s AND %(last)s
                             AND (EXTRACT(ISODOW FROM a.work_date) >= 6
                                  OR EXISTS (SELECT 1 FROM holidays h WHERE h.holiday_date = a.work_date AND h.is_active))), 0)::int AS ot_holiday
             FROM employees e
            WHERE e.deleted_at IS NULL AND e.hire_date <= %(last)s AND e.status <> 'SUSPENDED'
              AND (e.termination_date IS NULL OR e.termination_date >= %(last)s)
            ORDER BY e.emp_id""", {'first': first, 'last': last}).fetchall()
    count = 0
    for e in emps:
        if e['base'] is None:
            continue
        adj = conn.execute("""UPDATE payroll_adjustments SET status = 'APPLIED', payroll_run_id = %s
                               WHERE emp_id = %s AND period_year = %s AND period_month = %s AND status = 'PENDING'
                           RETURNING adj_type, amount""", (run_id, e['emp_id'], y, m)).fetchall()
        total = lambda t: sum(a['amount'] for a in adj if a['adj_type'] == t)          # noqa: E731
        slip = calc.payslip(e['base'], rates, ot_normal_min=e['ot_normal'], ot_holiday_min=e['ot_holiday'], allowance=total('ALLOWANCE'),
                            bonus=total('BONUS'), commission=total('COMMISSION'), deduction=total('DEDUCTION'))
        conn.execute("""INSERT INTO payslips (payroll_run_id, emp_id, base_salary, ot_pay, allowance, bonus, commission, other_deduction,
                                              social_security, withholding_tax, gross_pay, net_pay)
                        VALUES (%(run)s, %(emp)s, %(base_salary)s, %(ot_pay)s, %(allowance)s, %(bonus)s, %(commission)s, %(other_deduction)s,
                                %(social_security)s, %(withholding_tax)s, %(gross_pay)s, %(net_pay)s)""", {'run': run_id, 'emp': e['emp_id'], **slip})
        count += 1
    conn.execute("UPDATE payroll_runs SET status = 'CALCULATED' WHERE payroll_run_id = %s", (run_id,))
    return count


def _lock_run(conn: psycopg.Connection, run_id: int) -> dict:
    row = conn.execute("SELECT * FROM payroll_runs WHERE payroll_run_id = %s FOR UPDATE", (run_id,)).fetchone()
    if row is None:
        raise HTTPException(404, 'ไม่พบรอบเงินเดือน')
    return row


@router.post('/payroll/runs/{run_id}/calculate', response_model=RunDetail, summary='คำนวณเงินเดือน (DRAFT/CALCULATED -> CALCULATED)')
def calculate_run(run_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn),
                  user: CurrentUser = Depends(require_access('payroll:create'))):
    with map_db_errors(), conn.transaction():
        run = _lock_run(conn, run_id)
        if run['status'] not in ('DRAFT', 'CALCULATED'):
            raise HTTPException(409, f'รอบนี้{"อนุมัติ" if run["status"] == "APPROVED" else "จ่าย (จำลอง)"}แล้ว คำนวณซ้ำไม่ได้')
        n = calculate(conn, run, load_rates(conn))
        audit(conn, request, user, 'CALCULATE', 'payroll_runs', run_id, old={'status': run['status']}, new={'status': 'CALCULATED', 'payslips': n})
    return _run_detail(conn, run_id)


@router.post('/payroll/runs/{run_id}/approve', response_model=RunDetail, summary='อนุมัติรอบเงินเดือน (CALCULATED -> APPROVED)')
def approve_run(run_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn),
                user: CurrentUser = Depends(require_access('payroll:approve'))):
    with map_db_errors(), conn.transaction():
        run = _lock_run(conn, run_id)
        if run['status'] != 'CALCULATED':
            raise HTTPException(409, f'อนุมัติได้เฉพาะรอบที่คำนวณแล้ว (สถานะตอนนี้ {run["status"]})')
        if run['run_by_user_id'] == user.user_id:
            raise HTTPException(403, 'ผู้สร้าง/คำนวณรอบเงินเดือนอนุมัติรอบของตนเองไม่ได้ (แบ่งแยกหน้าที่)')
        if conn.execute("SELECT 1 FROM payslips WHERE payroll_run_id = %s LIMIT 1", (run_id,)).fetchone() is None:
            raise HTTPException(409, 'รอบนี้ไม่มีสลิปเงินเดือน')
        conn.execute("UPDATE payroll_runs SET status = 'APPROVED' WHERE payroll_run_id = %s", (run_id,))
        audit(conn, request, user, 'APPROVE', 'payroll_runs', run_id, old={'status': 'CALCULATED'}, new={'status': 'APPROVED'})
    return _run_detail(conn, run_id)


@router.post('/payroll/runs/{run_id}/pay', response_model=RunDetail, summary='บันทึกจ่ายเงินเดือนแบบจำลอง (APPROVED -> PAID_SIMULATED)')
def pay_run(run_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn),
            user: CurrentUser = Depends(require_access('payroll:approve'))):
    with map_db_errors(), conn.transaction():
        run = _lock_run(conn, run_id)
        if run['status'] != 'APPROVED':
            raise HTTPException(409, f'บันทึกจ่ายได้เฉพาะรอบที่อนุมัติแล้ว (สถานะตอนนี้ {run["status"]})')
        conn.execute("UPDATE payroll_runs SET status = 'PAID_SIMULATED' WHERE payroll_run_id = %s", (run_id,))
        audit(conn, request, user, 'PAY_SIMULATED', 'payroll_runs', run_id, old={'status': 'APPROVED'}, new={'status': 'PAID_SIMULATED'})
    return _run_detail(conn, run_id)


# ---------------- payslips ----------------
@router.get('/payroll/my-payslips', response_model=list[PayslipOut], summary='สลิปเงินเดือนของฉัน (เฉพาะรอบที่อนุมัติแล้ว)')
def my_payslips(conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access(employee_only=True))):
    return conn.execute(SLIP_SELECT + " WHERE p.emp_id = %s AND r.status IN ('APPROVED','PAID_SIMULATED') ORDER BY r.period_year DESC, r.period_month DESC",
                        (user.emp_id,)).fetchall()


@router.get('/payroll/payslips/{payslip_id}', response_model=PayslipDetail, summary='สลิปเงินเดือน 1 ใบ')
def get_payslip(payslip_id: int, conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access())):
    slip = conn.execute(SLIP_SELECT + ' WHERE p.payslip_id = %s', (payslip_id,)).fetchone()
    own = slip is not None and slip['emp_id'] == user.emp_id and slip['run_status'] in RELEASED
    if slip is None or not (own or user.can('payroll:view')):
        raise HTTPException(404, 'ไม่พบสลิปเงินเดือน')
    first, last = month_bounds(slip['period_year'], slip['period_month'])
    slip['adjustments'] = conn.execute("""SELECT adj_type, amount, description FROM payroll_adjustments
                                           WHERE payroll_run_id = %s AND emp_id = %s ORDER BY adjustment_id""",
                                       (slip['payroll_run_id'], slip['emp_id'])).fetchall()
    slip['ot_minutes'] = conn.execute("SELECT COALESCE(sum(ot_minutes), 0)::int AS n FROM attendance WHERE emp_id = %s AND work_date BETWEEN %s AND %s",
                                      (slip['emp_id'], first, last)).fetchone()['n']
    slip['disclaimer'] = DISCLAIMER
    return slip

