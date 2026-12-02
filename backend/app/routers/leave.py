"""การลา: ประเภทการลา, วันลาคงเหลือ (v_leave_balance), ยื่น/ส่งใหม่/ยกเลิกใบลา ผ่าน Workflow LEAVE

กติกา
- ใบลา 1 ใบต้องอยู่ในปีปฏิทินเดียวกัน (M6: ตรวจทั้ง Frontend, Backend และ CHECK ในฐานข้อมูล) ลาข้ามปีให้แยก 2 ใบ
- จำนวนวัน: นับเฉพาะวันทำงาน (จันทร์-ศุกร์ ไม่รวมวันหยุดบริษัทใน holidays) ยกเว้นลาคลอด (MATERNITY) นับวันปฏิทิน
- ต้องมีสิทธิ์วันลาของปีนั้น (leave_balances) และ วันคงเหลือ - วันที่รออนุมัติอยู่ >= วันที่ขอ
- ห้ามช่วงวันซ้อนกับใบลาเดิมที่ยังไม่ถูกปฏิเสธ/ยกเลิก
- อนุมัติขั้นสุดท้ายตรวจวันคงเหลือซ้ำ แล้วบันทึก attendance เป็น LEAVE ให้วันทำงานในช่วงลา
- ขอบเขต: leave:view ดูของตนเอง, leave:report ดูของทุกคน
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, model_validator

from .. import workflow
from ..audit import audit
from ..clock import get_now
from ..db import get_conn
from ..errors import map_db_errors
from ..schemas import Strict
from ..security import CurrentUser, require_access

router = APIRouter(tags=['leave'])


class LeaveTypeOut(BaseModel):
    leave_type_id: int
    leave_code: str
    name_th: str
    name_en: str | None = None
    default_days_per_year: Decimal
    is_paid: bool


class BalanceOut(BaseModel):
    emp_id: str
    leave_type_id: int
    leave_code: str
    name_th: str
    year_no: int
    entitled_days: Decimal
    used_days: Decimal
    pending_days: Decimal
    remaining_days: Decimal
    available_days: Decimal = Field(description='remaining_days - pending_days (ยื่นเพิ่มได้อีกเท่านี้)')


class LeaveIn(Strict):
    leave_type_id: int = Field(gt=0)
    start_date: date
    end_date: date
    reason: str | None = Field(default=None, max_length=500)
    submit: bool = Field(default=True, description='true = ส่งอนุมัติทันที, false = บันทึกร่าง')

    @model_validator(mode='after')
    def check_dates(self):
        if self.end_date < self.start_date:
            raise ValueError('end_date ต้องไม่ก่อน start_date')
        if self.start_date.year != self.end_date.year:
            raise ValueError('ใบลา 1 ใบต้องอยู่ในปีปฏิทินเดียวกัน (ลาข้ามปีให้แยกยื่น 2 ใบ)')
        return self


class LeaveOut(BaseModel):
    leave_request_id: int
    emp_id: str
    full_name: str
    leave_type_id: int
    leave_code: str
    leave_name: str
    start_date: date
    end_date: date
    days: Decimal
    reason: str | None = None
    status: str
    approval_request_id: int | None = None
    approval_status: str | None = None
    current_step_order: int | None = None
    created_at: datetime


LEAVE_SELECT = """SELECT r.leave_request_id, r.emp_id, e.full_name, r.leave_type_id, t.leave_code, t.name_th AS leave_name,
                         r.start_date, r.end_date, r.days, r.reason, r.status, r.approval_request_id,
                         ar.status AS approval_status, ar.current_step_order, r.created_at
                    FROM leave_requests r JOIN employees e ON e.emp_id = r.emp_id JOIN leave_types t ON t.leave_type_id = r.leave_type_id
                    LEFT JOIN approval_requests ar ON ar.approval_request_id = r.approval_request_id"""

BALANCE_SQL = """SELECT v.emp_id, v.leave_type_id, t.leave_code, t.name_th, v.year_no, v.entitled_days, v.used_days, v.remaining_days,
                        COALESCE((SELECT sum(r.days) FROM leave_requests r WHERE r.emp_id = v.emp_id AND r.leave_type_id = v.leave_type_id
                                   AND r.status = 'PENDING' AND EXTRACT(YEAR FROM r.start_date) = v.year_no
                                   AND r.leave_request_id <> %(exclude)s), 0) AS pending_days
                   FROM v_leave_balance v JOIN leave_types t USING (leave_type_id)
                  WHERE v.emp_id = %(emp)s AND v.year_no = %(year)s"""


def count_days(conn: psycopg.Connection, leave_code: str, start: date, end: date) -> Decimal:
    if leave_code == 'MATERNITY':
        return Decimal((end - start).days + 1)
    holidays = {r['holiday_date'] for r in conn.execute(
        "SELECT holiday_date FROM holidays WHERE is_active AND holiday_date BETWEEN %s AND %s", (start, end)).fetchall()}
    n, d = 0, start
    while d <= end:
        if d.weekday() < 5 and d not in holidays:
            n += 1
        d += timedelta(days=1)
    return Decimal(n)


def balances(conn: psycopg.Connection, emp_id: str, year: int, exclude: int = 0) -> list[dict]:
    rows = conn.execute(BALANCE_SQL + ' ORDER BY v.leave_type_id', {'emp': emp_id, 'year': year, 'exclude': exclude}).fetchall()
    for r in rows:
        r['available_days'] = r['remaining_days'] - r['pending_days']
    return rows


def _fetch(conn: psycopg.Connection, leave_id: int) -> dict | None:
    return conn.execute(LEAVE_SELECT + ' WHERE r.leave_request_id = %s', (leave_id,)).fetchone()


def _validate(conn: psycopg.Connection, emp_id: str, leave_type_id: int, start: date, end: date, now_year: int,
              exclude: int = 0, check_balance: bool = True) -> Decimal:
    """ตรวจกติกาใบลา คืนจำนวนวันลา"""
    if start.year != end.year:
        raise HTTPException(422, 'ใบลา 1 ใบต้องอยู่ในปีปฏิทินเดียวกัน (ลาข้ามปีให้แยกยื่น 2 ใบ)')
    if start.year not in (now_year, now_year + 1):
        raise HTTPException(422, f'ยื่นลาได้เฉพาะปี {now_year} และ {now_year + 1}')
    lt = conn.execute("SELECT leave_code, name_th FROM leave_types WHERE leave_type_id = %s", (leave_type_id,)).fetchone()
    if lt is None:
        raise HTTPException(422, f'ไม่พบประเภทการลา leave_type_id = {leave_type_id}')
    days = count_days(conn, lt['leave_code'], start, end)
    if days <= 0:
        raise HTTPException(422, 'ช่วงวันที่เลือกไม่มีวันทำงาน (เป็นวันหยุดทั้งหมด)')
    overlap = conn.execute("""SELECT leave_request_id FROM leave_requests WHERE emp_id = %s AND leave_request_id <> %s
                                AND status NOT IN ('REJECTED','CANCELLED') AND start_date <= %s AND end_date >= %s LIMIT 1""",
                           (emp_id, exclude, end, start)).fetchone()
    if overlap:
        raise HTTPException(409, f'ช่วงวันที่ซ้อนกับใบลา #{overlap["leave_request_id"]} ที่มีอยู่แล้ว')
    if check_balance:
        bal = next((b for b in balances(conn, emp_id, start.year, exclude) if b['leave_type_id'] == leave_type_id), None)
        if bal is None:
            raise HTTPException(422, f'ไม่มีสิทธิ์{lt["name_th"]}ในปี {start.year}')
        if days > bal['available_days']:
            raise HTTPException(409, {'message': f'วัน{lt["name_th"]}คงเหลือไม่พอ', 'requested_days': str(days),
                                      'remaining_days': str(bal['remaining_days']), 'pending_days': str(bal['pending_days']),
                                      'available_days': str(bal['available_days'])})
    return days


@router.get('/leave/types', response_model=list[LeaveTypeOut], summary='ประเภทการลา')
def leave_types(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('leave:view', employee_only=True))):
    return conn.execute("SELECT * FROM leave_types ORDER BY leave_type_id").fetchall()


@router.get('/leave/balances', response_model=list[BalanceOut], summary='วันลาคงเหลือ (v_leave_balance)')
def leave_balances(emp_id: str | None = Query(default=None, pattern=r'^E[0-9]{3,6}$'), year: int | None = Query(default=None, ge=2000, le=2200),
                   conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                   user: CurrentUser = Depends(require_access('leave:view', employee_only=True))):
    target = emp_id or user.emp_id
    if target != user.emp_id and not user.can('leave:report'):
        raise HTTPException(403, 'ดูวันลาของผู้อื่นต้องมีสิทธิ์ leave:report')
    return balances(conn, target, year or now.year)


@router.get('/leave/requests', response_model=list[LeaveOut], summary='รายการใบลา')
def list_leaves(scope: str = Query(default='mine', pattern='^(mine|all)$'), status: str | None = Query(default=None, pattern='^(DRAFT|PENDING|APPROVED|REJECTED|CANCELLED)$'),
                year: int | None = Query(default=None, ge=2000, le=2200), emp_id: str | None = Query(default=None, pattern=r'^E[0-9]{3,6}$'),
                conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access('leave:view', employee_only=True))):
    sql, params = LEAVE_SELECT + ' WHERE TRUE', {}
    if scope == 'all':
        if not user.can('leave:report'):
            raise HTTPException(403, 'ดูใบลาของทุกคนต้องมีสิทธิ์ leave:report')
        if emp_id:
            sql += ' AND r.emp_id = %(emp)s'; params['emp'] = emp_id
    else:
        sql += ' AND r.emp_id = %(emp)s'; params['emp'] = user.emp_id
    if status:
        sql += ' AND r.status = %(status)s'; params['status'] = status
    if year:
        sql += ' AND EXTRACT(YEAR FROM r.start_date) = %(year)s'; params['year'] = year
    return conn.execute(sql + ' ORDER BY r.start_date DESC, r.leave_request_id DESC', params).fetchall()


@router.post('/leave/requests', response_model=LeaveOut, status_code=201, summary='ยื่นใบลา (หรือบันทึกร่าง)')
def create_leave(body: LeaveIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                 user: CurrentUser = Depends(require_access('leave:create', employee_only=True))):
    with map_db_errors(), conn.transaction():
        conn.execute("SELECT 1 FROM employees WHERE emp_id = %s FOR NO KEY UPDATE", (user.emp_id,))     # กันยื่นซ้อนพร้อมกัน
        days = _validate(conn, user.emp_id, body.leave_type_id, body.start_date, body.end_date, now.year)
        lid = conn.execute("""INSERT INTO leave_requests (emp_id, leave_type_id, start_date, end_date, days, reason, status)
                              VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING leave_request_id""",
                           (user.emp_id, body.leave_type_id, body.start_date, body.end_date, days, body.reason,
                            'PENDING' if body.submit else 'DRAFT')).fetchone()['leave_request_id']
        audit(conn, request, user, 'CREATE', 'leave_requests', lid, new={**body.model_dump(), 'days': days})
        if body.submit:
            rid = workflow.submit(conn, request, user, 'LEAVE', 'leave_requests', lid, note=body.reason)
            conn.execute("UPDATE leave_requests SET approval_request_id = %s WHERE leave_request_id = %s", (rid, lid))
    return _fetch(conn, lid)


def _own_leave(conn: psycopg.Connection, user: CurrentUser, leave_id: int) -> dict:
    row = conn.execute("SELECT * FROM leave_requests WHERE leave_request_id = %s FOR UPDATE", (leave_id,)).fetchone()
    if row is None or row['emp_id'] != user.emp_id:
        raise HTTPException(404, 'ไม่พบใบลา')
    return row


@router.post('/leave/requests/{leave_id}/submit', response_model=LeaveOut, summary='ส่งใบลาร่าง/ใบลาที่ถูกส่งกลับแก้ไข เพื่ออนุมัติ')
def submit_leave(leave_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                 user: CurrentUser = Depends(require_access('leave:create', employee_only=True))):
    with map_db_errors(), conn.transaction():
        row = _own_leave(conn, user, leave_id)
        if row['status'] != 'DRAFT':
            raise HTTPException(409, f'ส่งได้เฉพาะใบลาร่าง (สถานะตอนนี้ {row["status"]})')
        days = _validate(conn, user.emp_id, row['leave_type_id'], row['start_date'], row['end_date'], now.year, exclude=leave_id)
        existing = row['approval_request_id']
        if existing is not None:
            st = conn.execute("SELECT status FROM approval_requests WHERE approval_request_id = %s", (existing,)).fetchone()
            existing = existing if st and st['status'] == 'RETURNED' else None
        rid = workflow.submit(conn, request, user, 'LEAVE', 'leave_requests', leave_id, existing_request_id=existing)
        conn.execute("UPDATE leave_requests SET status = 'PENDING', days = %s, approval_request_id = %s WHERE leave_request_id = %s",
                     (days, rid, leave_id))
        audit(conn, request, user, 'SUBMIT', 'leave_requests', leave_id, old={'status': 'DRAFT'}, new={'status': 'PENDING', 'approval_request_id': rid})
    return _fetch(conn, leave_id)


@router.post('/leave/requests/{leave_id}/cancel', response_model=LeaveOut, summary='ยกเลิกใบลาของตนเอง (ร่างหรือรออนุมัติ)')
def cancel_leave(leave_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn),
                 user: CurrentUser = Depends(require_access('leave:create', employee_only=True))):
    with map_db_errors(), conn.transaction():
        row = _own_leave(conn, user, leave_id)
        if row['status'] not in ('DRAFT', 'PENDING'):
            raise HTTPException(409, f'ยกเลิกได้เฉพาะใบลาร่างหรือรออนุมัติ (สถานะตอนนี้ {row["status"]})')
        if row['approval_request_id'] is not None:
            st = conn.execute("SELECT status FROM approval_requests WHERE approval_request_id = %s", (row['approval_request_id'],)).fetchone()
            if st and st['status'] in ('PENDING', 'RETURNED'):
                workflow.cancel(conn, request, user, row['approval_request_id'])
        conn.execute("UPDATE leave_requests SET status = 'CANCELLED' WHERE leave_request_id = %s", (leave_id,))
        audit(conn, request, user, 'CANCEL', 'leave_requests', leave_id, old={'status': row['status']}, new={'status': 'CANCELLED'})
    return _fetch(conn, leave_id)


def before_final_approval(conn: psycopg.Connection, req: dict) -> None:
    """เรียกจาก workflow ก่อนอนุมัติขั้นสุดท้าย: ตรวจวันคงเหลือซ้ำ แล้วบันทึก attendance สถานะ LEAVE ในวันทำงานของช่วงลา"""
    row = conn.execute("SELECT * FROM leave_requests WHERE leave_request_id = %s::bigint FOR UPDATE", (req['entity_id'],)).fetchone()
    if row is None:
        raise HTTPException(409, 'ไม่พบใบลาต้นทาง')
    bal = next((b for b in balances(conn, row['emp_id'], row['start_date'].year, exclude=row['leave_request_id'])
                if b['leave_type_id'] == row['leave_type_id']), None)
    if bal is None or row['days'] > bal['remaining_days']:
        raise HTTPException(409, {'message': 'วันลาคงเหลือไม่พอสำหรับอนุมัติใบลานี้',
                                  'requested_days': str(row['days']), 'remaining_days': str(bal['remaining_days'] if bal else 0)})
    holidays = {r['holiday_date'] for r in conn.execute("SELECT holiday_date FROM holidays WHERE is_active AND holiday_date BETWEEN %s AND %s",
                                                         (row['start_date'], row['end_date'])).fetchall()}
    d = row['start_date']
    while d <= row['end_date']:
        if d.weekday() < 5 and d not in holidays:                  # attendance เก็บเฉพาะวันทำงาน
            conn.execute("""INSERT INTO attendance (emp_id, work_date, status, source, location_label)
                            VALUES (%s, %s, 'LEAVE', 'MANUAL', 'วันลาที่อนุมัติ') ON CONFLICT (emp_id, work_date) DO NOTHING""", (row['emp_id'], d))
        d += timedelta(days=1)
