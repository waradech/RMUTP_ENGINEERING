"""API พนักงาน เงินเดือน และ /summary (แกน Mini-ERP ตามสไลด์อาจารย์)"""
from __future__ import annotations

import os
import re
import secrets

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.concurrency import run_in_threadpool

from ..audit import audit
from ..config import Settings, get_settings
from ..db import get_conn
from ..errors import map_db_errors
from ..media import UPLOAD_DIR, precheck_upload, read_limited, validate_upload, with_image
from ..money import to_baht
from ..schemas import DepartmentOut, EmployeeCreate, EmployeeOut, PositionOut, SalaryCreate, SalaryOut, SummaryOut
from ..security import CurrentUser, require_permission

router = APIRouter(tags=['employees'])
EMP_RE = re.compile(r'E[0-9]{3,6}')

EMPLOYEE_SELECT = """
SELECT e.emp_id, e.full_name, p.position_name AS position, d.dept_name AS department, e.dept_id, e.hire_date,
       e.employment_type, e.status, e.supervisor_emp_id, e.email, e.phone, e.profile_image_path
  FROM employees e
  JOIN positions p ON p.position_id = e.position_id
  JOIN departments d ON d.dept_id = e.dept_id
 WHERE e.deleted_at IS NULL"""

# /summary: LEFT JOIN เพื่อให้พนักงานที่ไม่มีเงินเดือนได้ base_salary = null และไม่มีโครงการได้ projects = []
#  - v_current_salary: effective_date ล่าสุดที่ <= CURRENT_DATE (เวลาไทย)
#  - v_active_assignments: end_date IS NULL และโครงการไม่ถูกลบ/ไม่ COMPLETED/CANCELLED (H2)
SUMMARY_SQL = """
SELECT e.emp_id, e.full_name, s.base_salary,
       COALESCE(json_agg(json_build_object('project_id', a.project_id, 'project_name', a.project_name,
                                           'role', a.role, 'value', a.project_value) ORDER BY a.project_id)
                FILTER (WHERE a.project_id IS NOT NULL), '[]'::json) AS projects,
       COALESCE(sum(a.project_value), 0)::bigint AS total_project_value
  FROM employees e
  LEFT JOIN v_current_salary s ON s.emp_id = e.emp_id
  LEFT JOIN v_active_assignments a ON a.emp_id = e.emp_id
 WHERE e.emp_id = %(emp_id)s AND e.deleted_at IS NULL
 GROUP BY e.emp_id, e.full_name, s.base_salary"""


def _not_found() -> HTTPException:
    return HTTPException(404, 'ไม่พบพนักงาน')


def _check_emp_id(emp_id: str) -> None:
    """รหัสที่ผิดรูปแบบ (รวมสตริงแบบ SQL Injection) ตอบ 404 ทันที ส่วน query จริงใช้ parameter เสมอ"""
    if not EMP_RE.fullmatch(emp_id):
        raise _not_found()


def _escape_like(text: str) -> str:
    return text.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')


def fetch_employee(conn: psycopg.Connection, emp_id: str, settings: Settings) -> dict | None:
    return with_image(settings, conn.execute(EMPLOYEE_SELECT + ' AND e.emp_id = %(emp_id)s', {'emp_id': emp_id}).fetchone())


@router.get('/employees', response_model=list[EmployeeOut], summary='ดึงรายชื่อพนักงานทั้งหมด')
def list_employees(dept_id: int | None = Query(default=None, gt=0),
                   status: str | None = Query(default=None, pattern='^(ACTIVE|SUSPENDED|TERMINATED)$'),
                   q: str | None = Query(default=None, max_length=100, description='ค้นหาจากชื่อหรือรหัสพนักงาน'),
                   conn: psycopg.Connection = Depends(get_conn), settings: Settings = Depends(get_settings),
                   _: CurrentUser | None = Depends(require_permission('employee:view'))):
    sql, params = EMPLOYEE_SELECT, {}
    if dept_id is not None:
        sql += ' AND e.dept_id = %(dept_id)s'; params['dept_id'] = dept_id
    if status is not None:
        sql += ' AND e.status = %(status)s'; params['status'] = status
    if q:
        sql += ' AND (e.full_name ILIKE %(q)s OR e.emp_id ILIKE %(q)s)'; params['q'] = f'%{_escape_like(q)}%'
    return [with_image(settings, r) for r in conn.execute(sql + ' ORDER BY e.emp_id', params).fetchall()]


@router.get('/employees/{emp_id}', response_model=EmployeeOut, summary='ดูรายละเอียดพนักงาน')
def get_employee(emp_id: str, conn: psycopg.Connection = Depends(get_conn), settings: Settings = Depends(get_settings),
                 _: CurrentUser | None = Depends(require_permission('employee:view'))):
    _check_emp_id(emp_id)
    row = fetch_employee(conn, emp_id, settings)
    if row is None:
        raise _not_found()
    return row


def _store_profile_image(conn: psycopg.Connection, request: Request, user: CurrentUser | None, settings: Settings,
                         emp_id: str, data: bytes, ext: str) -> dict:
    """เขียนไฟล์ใหม่ -> UPDATE + audit ใน transaction เดียว; ถ้าฐานข้อมูลล้มเหลวลบไฟล์ใหม่ทิ้ง ถ้าสำเร็จลบไฟล์อัปโหลดเก่า"""
    rel = f'{UPLOAD_DIR}/{emp_id}-{secrets.token_hex(8)}.{ext}'
    target = settings.media_root / rel
    old = None
    try:
        with map_db_errors(), conn.transaction():
            row = conn.execute("SELECT profile_image_path FROM employees WHERE emp_id = %s AND deleted_at IS NULL FOR NO KEY UPDATE",
                               (emp_id,)).fetchone()
            if row is None:
                raise _not_found()
            old = row['profile_image_path']
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_name(target.name + '.part')
            partial.write_bytes(data)
            os.replace(partial, target)
            conn.execute("UPDATE employees SET profile_image_path = %s WHERE emp_id = %s", (rel, emp_id))
            audit(conn, request, user, 'UPDATE', 'employees', emp_id, old={'profile_image_path': old},
                  new={'profile_image_path': rel, 'bytes': len(data)})
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    # ลบเฉพาะรูปที่เคยอัปโหลด (ไม่ลบรูปเริ่มต้นใน avatars/)
    if old and old.startswith(UPLOAD_DIR + '/') and old != rel:
        old_file = settings.media_root / old
        if old_file.resolve().is_relative_to((settings.media_root / UPLOAD_DIR).resolve()):
            old_file.unlink(missing_ok=True)
    return fetch_employee(conn, emp_id, settings)


@router.put('/employees/{emp_id}/profile-image', response_model=EmployeeOut,
            summary='อัปโหลดรูปโปรไฟล์พนักงาน (.jpg .png .webp ไม่เกิน 2 MB)',
            description='ส่งไฟล์รูปเป็น request body โดยตรง พร้อม header Content-Type (image/jpeg, image/png, image/webp) '
                        'และ query filename (ชื่อไฟล์ต้นทาง ใช้ตรวจนามสกุล) ระบบตรวจนามสกุล, Content-Type และลายเซ็นไฟล์ต้องตรงกัน',
            openapi_extra={'requestBody': {'required': True, 'content': {t: {'schema': {'type': 'string', 'format': 'binary'}}
                                                                         for t in ('image/jpeg', 'image/png', 'image/webp')}}})
async def upload_profile_image(emp_id: str, request: Request,
                               filename: str = Query(min_length=1, max_length=255, description='ชื่อไฟล์ต้นทาง เช่น photo.jpg'),
                               conn: psycopg.Connection = Depends(get_conn), settings: Settings = Depends(get_settings),
                               user: CurrentUser | None = Depends(require_permission('employee:update'))):
    _check_emp_id(emp_id)
    precheck_upload(filename, request.headers.get('content-type'), request.headers.get('content-length'))
    data = await read_limited(request)
    ext = validate_upload(data, request.headers.get('content-type'))
    return await run_in_threadpool(_store_profile_image, conn, request, user, settings, emp_id, data, ext)


@router.post('/employees', response_model=EmployeeOut, status_code=201, summary='เพิ่มพนักงานใหม่')
def create_employee(body: EmployeeCreate, request: Request, conn: psycopg.Connection = Depends(get_conn),
                    settings: Settings = Depends(get_settings),
                    user: CurrentUser | None = Depends(require_permission('employee:create'))):
    with map_db_errors(), conn.transaction():
        pos = conn.execute("SELECT position_id FROM positions WHERE lower(position_name) = lower(%s) AND is_active",
                           (body.position,)).fetchone()
        if pos is None:
            available = [r['position_name'] for r in conn.execute("SELECT position_name FROM positions WHERE is_active ORDER BY position_name")]
            raise HTTPException(422, {'message': f'ไม่พบตำแหน่ง "{body.position}"', 'available_positions': available})
        if conn.execute("SELECT 1 FROM departments WHERE dept_id = %s AND is_active AND deleted_at IS NULL", (body.dept_id,)).fetchone() is None:
            raise HTTPException(422, {'message': f'ไม่พบแผนก dept_id = {body.dept_id}'})
        conn.execute(
            """INSERT INTO employees (emp_id, full_name, position_id, dept_id, supervisor_emp_id, hire_date, employment_type, email, phone)
               VALUES (%(emp_id)s, %(full_name)s, %(position_id)s, %(dept_id)s, %(sup)s, %(hire_date)s, %(etype)s, %(email)s, %(phone)s)""",
            {'emp_id': body.emp_id, 'full_name': body.full_name, 'position_id': pos['position_id'], 'dept_id': body.dept_id,
             'sup': body.supervisor_emp_id, 'hire_date': body.hire_date, 'etype': body.employment_type, 'email': body.email, 'phone': body.phone})
        conn.execute("INSERT INTO employee_position_history (emp_id, position_id, effective_date, note) VALUES (%s, %s, %s, 'ตำแหน่งเริ่มต้น')",
                     (body.emp_id, pos['position_id'], body.hire_date))
        conn.execute("INSERT INTO employee_department_history (emp_id, dept_id, effective_date, note) VALUES (%s, %s, %s, 'แผนกเริ่มต้น')",
                     (body.emp_id, body.dept_id, body.hire_date))
        audit(conn, request, user, 'CREATE', 'employees', body.emp_id, new=body.model_dump())
    return fetch_employee(conn, body.emp_id, settings)


@router.post('/employees/{emp_id}/salaries', response_model=SalaryOut, status_code=201, summary='เพิ่มประวัติเงินเดือนใหม่')
def add_salary(emp_id: str, body: SalaryCreate, request: Request, conn: psycopg.Connection = Depends(get_conn),
               user: CurrentUser | None = Depends(require_permission('salary:create'))):
    _check_emp_id(emp_id)
    amount = to_baht(body.base_salary)          # Decimal + ROUND_HALF_UP เป็นบาทเต็ม
    if amount <= 0:
        raise HTTPException(422, {'message': 'base_salary ต้องมากกว่า 0 บาทหลังปัดเศษ'})
    with map_db_errors(), conn.transaction():
        if conn.execute("SELECT 1 FROM employees WHERE emp_id = %s AND deleted_at IS NULL", (emp_id,)).fetchone() is None:
            raise _not_found()
        # salaries เป็น append-only: เพิ่มรายการใหม่เสมอ ไม่เขียนทับ
        row = conn.execute(
            """INSERT INTO salaries (emp_id, base_salary, effective_date, reason, created_by_user_id)
               VALUES (%s, %s, %s, %s, %s) RETURNING salary_id, emp_id, base_salary, effective_date, reason""",
            (emp_id, amount, body.effective_date, body.reason, user.user_id if user else None)).fetchone()
        audit(conn, request, user, 'CREATE', 'salaries', emp_id, new=row)
    return row


@router.get('/employees/{emp_id}/summary', response_model=SummaryOut, summary='สรุปพนักงาน เงินเดือนล่าสุด และโครงการที่ยังดูแล')
def employee_summary(emp_id: str, conn: psycopg.Connection = Depends(get_conn),
                     _: CurrentUser | None = Depends(require_permission('salary:view'))):
    _check_emp_id(emp_id)
    row = conn.execute(SUMMARY_SQL, {'emp_id': emp_id}).fetchone()
    if row is None:
        raise _not_found()
    return row


@router.get('/departments', response_model=list[DepartmentOut], summary='รายชื่อแผนก (ใช้กรองและในฟอร์ม)')
def list_departments(conn: psycopg.Connection = Depends(get_conn),
                     _: CurrentUser | None = Depends(require_permission('employee:view'))):
    return conn.execute(
        """SELECT d.dept_id, d.dept_code, d.dept_name,
                  (SELECT count(*) FROM employees e WHERE e.dept_id = d.dept_id AND e.status = 'ACTIVE' AND e.deleted_at IS NULL)::int AS active_employees
             FROM departments d WHERE d.is_active AND d.deleted_at IS NULL ORDER BY d.dept_id""").fetchall()


@router.get('/positions', response_model=list[PositionOut], summary='รายชื่อตำแหน่งที่ใช้กับฟิลด์ "position"')
def list_positions(conn: psycopg.Connection = Depends(get_conn),
                   _: CurrentUser | None = Depends(require_permission('employee:view'))):
    return conn.execute("SELECT position_id, position_name, level_no FROM positions WHERE is_active ORDER BY level_no DESC, position_name").fetchall()
