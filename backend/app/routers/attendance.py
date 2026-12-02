"""ลงเวลาเข้า-ออกงาน (GPS จำลอง)

- ไม่ขอพิกัดจริงจากผู้ใช้: ผู้ใช้เลือก "สถานที่จำลอง" แล้ว Backend สร้างพิกัดใกล้จุดนั้นเอง (MASTER_PROMPT Module 3)
- กะทำงาน: employee_shifts รายการล่าสุดที่ effective_date <= วันนี้ (ไม่มี = กะปกติ shift_id 1)
- สาย: เข้างานหลังเวลาเริ่มกะเกิน late_grace_min -> LATE และ late_minutes = นาทีหลังเวลาเริ่มกะ
- OT: นาทีหลังเวลาเลิกกะ นับเป็นช่วงละ 30 นาที (ไม่ถึง 30 นาที = 0)
- ขอบเขตข้อมูล: attendance:view ดูของตนเอง, attendance:report ดูของทุกคน
"""
from __future__ import annotations

import random
import re
from datetime import date, datetime, timedelta
from decimal import Decimal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from ..audit import audit
from ..clock import BANGKOK, get_now, month_bounds
from ..db import get_conn
from ..errors import map_db_errors
from ..schemas import Strict
from ..security import CurrentUser, require_access

router = APIRouter(tags=['attendance'])
OT_BLOCK_MIN = 30
# พิกัดจำลอง (ไม่ใช่ตำแหน่งจริงของผู้ใช้)
LOCATIONS = {
    'HQ': ('สำนักงานใหญ่ (จำลอง)', Decimal('13.756331'), Decimal('100.501765')),
    'CLIENT_SITE': ('ไซต์ลูกค้า (จำลอง)', Decimal('13.736717'), Decimal('100.560919')),
    'REMOTE': ('ทำงานนอกสถานที่ (จำลอง)', Decimal('13.746500'), Decimal('100.534000')),
}
MONTH_RE = re.compile(r'^(20[0-9]{2}|21[0-9]{2})-(0[1-9]|1[0-2])$')
_jitter = random.Random()


class CheckIn(Strict):
    location_code: str = Field(default='HQ', pattern='^(HQ|CLIENT_SITE|REMOTE)$')


class AttendanceRow(BaseModel):
    attendance_id: int
    emp_id: str
    full_name: str | None = None
    work_date: date
    shift_id: int | None = None
    shift_name: str | None = None
    check_in: datetime | None = None
    check_out: datetime | None = None
    check_in_lat: Decimal | None = None
    check_in_lng: Decimal | None = None
    check_out_lat: Decimal | None = None
    check_out_lng: Decimal | None = None
    location_label: str | None = None
    status: str
    late_minutes: int
    ot_minutes: int
    source: str


class ShiftOut(BaseModel):
    shift_id: int
    shift_name: str
    start_time: str
    end_time: str
    late_grace_min: int


class TodayOut(BaseModel):
    emp_id: str
    work_date: date
    now: datetime
    shift: ShiftOut
    record: AttendanceRow | None
    locations: dict[str, str]
    simulated_gps: bool = True


class MonthSummary(BaseModel):
    days: int
    present: int
    late: int
    absent: int
    leave: int
    late_minutes: int
    ot_minutes: int


class AttendanceList(BaseModel):
    emp_id: str | None
    month: str
    summary: MonthSummary
    rows: list[AttendanceRow]


ROW_SELECT = """SELECT a.attendance_id, a.emp_id, e.full_name, a.work_date, a.shift_id, s.shift_name, a.check_in, a.check_out,
                       a.check_in_lat, a.check_in_lng, a.check_out_lat, a.check_out_lng, a.location_label, a.status,
                       a.late_minutes, a.ot_minutes, a.source
                  FROM attendance a JOIN employees e ON e.emp_id = a.emp_id LEFT JOIN shifts s ON s.shift_id = a.shift_id"""


def _shift_for(conn: psycopg.Connection, emp_id: str, day: date) -> dict:
    row = conn.execute("""SELECT s.shift_id, s.shift_name, s.start_time, s.end_time, s.late_grace_min
                            FROM employee_shifts es JOIN shifts s USING (shift_id)
                           WHERE es.emp_id = %s AND es.effective_date <= %s ORDER BY es.effective_date DESC LIMIT 1""",
                       (emp_id, day)).fetchone()
    row = row or conn.execute("SELECT shift_id, shift_name, start_time, end_time, late_grace_min FROM shifts ORDER BY shift_id LIMIT 1").fetchone()
    if row is None:
        raise HTTPException(409, 'ยังไม่ได้ตั้งค่ากะทำงาน')
    return row


def _shift_out(s: dict) -> dict:
    return {**s, 'start_time': s['start_time'].strftime('%H:%M'), 'end_time': s['end_time'].strftime('%H:%M')}


def _gps(code: str) -> tuple[str, Decimal, Decimal]:
    label, lat, lng = LOCATIONS[code]
    q = Decimal('0.000001')
    return (label, (lat + Decimal(_jitter.uniform(-0.0004, 0.0004))).quantize(q),
            (lng + Decimal(_jitter.uniform(-0.0004, 0.0004))).quantize(q))


def _row(conn: psycopg.Connection, emp_id: str, day: date) -> dict | None:
    return conn.execute(ROW_SELECT + ' WHERE a.emp_id = %s AND a.work_date = %s', (emp_id, day)).fetchone()


def late_minutes(check_in: datetime, start: datetime, grace: int) -> tuple[str, int]:
    late = int((check_in - start).total_seconds() // 60)
    return ('LATE', late) if late > grace else ('PRESENT', 0)


def ot_minutes(check_out: datetime, end: datetime) -> int:
    extra = int((check_out - end).total_seconds() // 60)
    return (extra // OT_BLOCK_MIN) * OT_BLOCK_MIN if extra >= OT_BLOCK_MIN else 0


@router.get('/attendance/today', response_model=TodayOut, summary='สถานะการลงเวลาวันนี้ของตนเอง')
def attendance_today(conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                     user: CurrentUser = Depends(require_access('attendance:view', employee_only=True))):
    emp_id = user.emp_id
    day = now.date()
    return {'emp_id': emp_id, 'work_date': day, 'now': now, 'shift': _shift_out(_shift_for(conn, emp_id, day)),
            'record': _row(conn, emp_id, day), 'locations': {k: v[0] for k, v in LOCATIONS.items()}}


@router.post('/attendance/check-in', response_model=AttendanceRow, status_code=201, summary='ลงเวลาเข้างาน (GPS จำลอง)')
def check_in(body: CheckIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
             user: CurrentUser = Depends(require_access('attendance:create', employee_only=True))):
    emp_id = user.emp_id
    day = now.date()
    with map_db_errors(), conn.transaction():
        emp = conn.execute("SELECT status FROM employees WHERE emp_id = %s AND deleted_at IS NULL FOR NO KEY UPDATE", (emp_id,)).fetchone()
        if emp is None or emp['status'] != 'ACTIVE':
            raise HTTPException(409, 'ลงเวลาได้เฉพาะพนักงานสถานะทำงานอยู่')
        existing = conn.execute("SELECT status, check_in FROM attendance WHERE emp_id = %s AND work_date = %s", (emp_id, day)).fetchone()
        if existing is not None:
            if existing['status'] == 'LEAVE':
                raise HTTPException(409, 'วันนี้บันทึกเป็นวันลาที่อนุมัติแล้ว ลงเวลาเข้างานไม่ได้')
            raise HTTPException(409, 'ลงเวลาเข้างานของวันนี้ไปแล้ว')
        shift = _shift_for(conn, emp_id, day)
        start = datetime.combine(day, shift['start_time'], tzinfo=BANGKOK)
        status, late = late_minutes(now, start, shift['late_grace_min'])
        label, lat, lng = _gps(body.location_code)
        conn.execute("""INSERT INTO attendance (emp_id, work_date, shift_id, check_in, check_in_lat, check_in_lng, location_label,
                                                status, late_minutes, source)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'SIMULATED_GPS')""",
                     (emp_id, day, shift['shift_id'], now, lat, lng, label, status, late))
        row = _row(conn, emp_id, day)
        audit(conn, request, user, 'CHECK_IN', 'attendance', row['attendance_id'],
              new={'work_date': day, 'check_in': now, 'status': status, 'late_minutes': late, 'location': label, 'lat': lat, 'lng': lng})
    return row


@router.post('/attendance/check-out', response_model=AttendanceRow, summary='ลงเวลาออกงาน (GPS จำลอง)')
def check_out(body: CheckIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
              user: CurrentUser = Depends(require_access('attendance:create', employee_only=True))):
    emp_id = user.emp_id
    day = now.date()
    with map_db_errors(), conn.transaction():
        rec = conn.execute("SELECT attendance_id, shift_id, check_in, check_out FROM attendance WHERE emp_id = %s AND work_date = %s FOR UPDATE",
                           (emp_id, day)).fetchone()
        if rec is None or rec['check_in'] is None:
            raise HTTPException(409, 'ยังไม่ได้ลงเวลาเข้างานของวันนี้')
        if rec['check_out'] is not None:
            raise HTTPException(409, 'ลงเวลาออกงานของวันนี้ไปแล้ว')
        if now <= rec['check_in']:
            raise HTTPException(409, 'เวลาออกงานต้องหลังเวลาเข้างาน')
        shift = conn.execute("SELECT end_time FROM shifts WHERE shift_id = %s", (rec['shift_id'],)).fetchone() or _shift_for(conn, emp_id, day)
        ot = ot_minutes(now, datetime.combine(day, shift['end_time'], tzinfo=BANGKOK))
        label, lat, lng = _gps(body.location_code)
        conn.execute("UPDATE attendance SET check_out = %s, check_out_lat = %s, check_out_lng = %s, ot_minutes = %s WHERE attendance_id = %s",
                     (now, lat, lng, ot, rec['attendance_id']))
        audit(conn, request, user, 'CHECK_OUT', 'attendance', rec['attendance_id'],
              new={'check_out': now, 'ot_minutes': ot, 'location': label, 'lat': lat, 'lng': lng})
        row = _row(conn, emp_id, day)
    return row


@router.get('/attendance', response_model=AttendanceList, summary='ประวัติการลงเวลารายเดือน')
def list_attendance(month: str | None = Query(default=None, description='YYYY-MM (ไม่ระบุ = เดือนนี้)'),
                    emp_id: str | None = Query(default=None, pattern=r'^E[0-9]{3,6}$', description='ไม่ระบุ = ของตนเอง; "ทุกคน" ใช้ all=true'),
                    everyone: bool = Query(default=False, alias='all', description='ทุกคน (ต้องมี attendance:report)'),
                    conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                    user: CurrentUser = Depends(require_access('attendance:view', employee_only=True))):
    month = month or now.strftime('%Y-%m')
    if not MONTH_RE.fullmatch(month):
        raise HTTPException(422, 'month ต้องเป็นรูปแบบ YYYY-MM')
    first, last = month_bounds(int(month[:4]), int(month[5:]))
    target = None if everyone else (emp_id or user.emp_id)
    is_self = target == user.emp_id
    if not is_self and not user.can('attendance:report'):
        raise HTTPException(403, 'ดูการลงเวลาของผู้อื่นต้องมีสิทธิ์ attendance:report')
    sql, params = ROW_SELECT + ' WHERE a.work_date BETWEEN %(first)s AND %(last)s', {'first': first, 'last': last}
    if target:
        sql += ' AND a.emp_id = %(emp)s'; params['emp'] = target
    rows = conn.execute(sql + ' ORDER BY a.work_date DESC, a.emp_id', params).fetchall()
    count = lambda st: sum(1 for r in rows if r['status'] == st)                     # noqa: E731
    summary = {'days': len(rows), 'present': count('PRESENT'), 'late': count('LATE'), 'absent': count('ABSENT'), 'leave': count('LEAVE'),
               'late_minutes': sum(r['late_minutes'] for r in rows), 'ot_minutes': sum(r['ot_minutes'] for r in rows)}
    return {'emp_id': target, 'month': month, 'summary': summary, 'rows': rows}
