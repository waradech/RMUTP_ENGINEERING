"""API โครงการ การมอบหมายสมาชิก และการเปลี่ยนสถานะโครงการ"""
from __future__ import annotations

import re

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request

from ..audit import audit
from ..config import Settings, get_settings
from ..db import get_conn
from ..errors import map_db_errors
from ..media import with_image
from ..money import to_baht
from ..schemas import (CustomerOption, MemberCreate, MemberOut, ProjectCreate, ProjectDetail, ProjectListItem, ProjectOut, ProjectStatusOut,
                       ProjectStatusUpdate)
from ..security import CurrentUser, require_permission

router = APIRouter(tags=['projects'])
PROJECT_RE = re.compile(r'P[0-9]{3,6}')
CLOSED = ('COMPLETED', 'CANCELLED')

PROJECT_SELECT = """
SELECT p.project_id, p.project_name, p.project_value, p.customer_id, c.company_name AS customer_name,
       p.manager_emp_id, m.full_name AS manager_name, p.budget_amount, p.start_date, p.end_date, p.status,
       p.description, p.progress_pct,
       (SELECT count(*) FROM project_assignments pa WHERE pa.project_id = p.project_id AND pa.end_date IS NULL)::int AS active_members,
       (p.end_date IS NOT NULL AND p.end_date < CURRENT_DATE AND p.status NOT IN ('COMPLETED', 'CANCELLED')) AS is_late
  FROM projects p
  LEFT JOIN customers c ON c.customer_id = p.customer_id
  LEFT JOIN employees m ON m.emp_id = p.manager_emp_id
 WHERE p.deleted_at IS NULL"""


def _check_project_id(project_id: str) -> None:
    if not PROJECT_RE.fullmatch(project_id):
        raise HTTPException(404, 'ไม่พบโครงการ')


@router.get('/customers', response_model=list[CustomerOption], summary='รายชื่อลูกค้า (สำหรับเลือกในฟอร์มโครงการ)')
def list_customers(conn: psycopg.Connection = Depends(get_conn),
                   _: CurrentUser | None = Depends(require_permission('project:view'))):
    return conn.execute("SELECT customer_id, customer_code, company_name, status FROM customers WHERE deleted_at IS NULL ORDER BY customer_code").fetchall()


@router.get('/projects', response_model=list[ProjectListItem], summary='รายการโครงการ')
def list_projects(status: str | None = Query(default=None, pattern='^(PLANNING|ACTIVE|ON_HOLD|COMPLETED|CANCELLED)$'),
                  conn: psycopg.Connection = Depends(get_conn),
                  _: CurrentUser | None = Depends(require_permission('project:view'))):
    sql, params = PROJECT_SELECT, {}
    if status:
        sql += ' AND p.status = %(status)s'; params['status'] = status
    return conn.execute(sql + ' ORDER BY p.project_id', params).fetchall()


@router.get('/projects/{project_id}', response_model=ProjectDetail, summary='รายละเอียดโครงการพร้อมสมาชิก (รวมประวัติที่ปิดแล้ว)')
def get_project(project_id: str, conn: psycopg.Connection = Depends(get_conn), settings: Settings = Depends(get_settings),
                _: CurrentUser | None = Depends(require_permission('project:view'))):
    _check_project_id(project_id)
    row = conn.execute(PROJECT_SELECT + ' AND p.project_id = %(pid)s', {'pid': project_id}).fetchone()
    if row is None:
        raise HTTPException(404, 'ไม่พบโครงการ')
    row['members'] = [with_image(settings, m) for m in conn.execute(
        """SELECT pa.assignment_id, pa.emp_id, e.full_name, pa.role, pa.allocation_pct, pa.assigned_date, pa.end_date, e.profile_image_path
             FROM project_assignments pa JOIN employees e ON e.emp_id = pa.emp_id
            WHERE pa.project_id = %s
            ORDER BY (pa.end_date IS NOT NULL), pa.assigned_date, pa.emp_id""", (project_id,)).fetchall()]
    return row


@router.post('/projects', response_model=ProjectOut, status_code=201, summary='สร้างโครงการใหม่')
def create_project(body: ProjectCreate, request: Request, conn: psycopg.Connection = Depends(get_conn),
                   user: CurrentUser | None = Depends(require_permission('project:create'))):
    with map_db_errors(), conn.transaction():
        row = conn.execute(
            """INSERT INTO projects (project_id, project_name, description, customer_id, manager_emp_id, project_value,
                                     budget_amount, start_date, end_date, status)
               VALUES (%(project_id)s, %(project_name)s, %(description)s, %(customer_id)s, %(manager)s, %(value)s,
                       %(budget)s, %(start)s, %(end)s, %(status)s)
               RETURNING project_id, project_name, project_value, customer_id, manager_emp_id, budget_amount, start_date, end_date, status""",
            {'project_id': body.project_id, 'project_name': body.project_name, 'description': body.description,
             'customer_id': body.customer_id, 'manager': body.manager_emp_id, 'value': to_baht(body.project_value),
             'budget': None if body.budget_amount is None else to_baht(body.budget_amount),
             'start': body.start_date, 'end': body.end_date, 'status': body.status}).fetchone()
        audit(conn, request, user, 'CREATE', 'projects', body.project_id, new=row)
    return row


@router.post('/projects/{project_id}/members', response_model=MemberOut, status_code=201, summary='เพิ่มพนักงานเข้าโครงการ')
def add_member(project_id: str, body: MemberCreate, request: Request, conn: psycopg.Connection = Depends(get_conn),
               user: CurrentUser | None = Depends(require_permission('project:create'))):
    _check_project_id(project_id)
    with map_db_errors(), conn.transaction():
        proj = conn.execute("SELECT status, deleted_at FROM projects WHERE project_id = %s FOR SHARE", (project_id,)).fetchone()
        if proj is None:
            raise HTTPException(404, 'ไม่พบโครงการ')
        if proj['deleted_at'] is not None or proj['status'] in CLOSED:
            raise HTTPException(409, {'message': f'โครงการ {project_id} ปิดแล้วหรือถูกลบ ห้ามมอบหมายพนักงานเพิ่ม',
                                      'project_status': 'DELETED' if proj['deleted_at'] else proj['status']})
        # ล็อกแถวพนักงานเพื่อให้การตรวจผลรวม allocation ไม่ชนกันเมื่อมีคำขอพร้อมกัน
        emp = conn.execute("SELECT status, deleted_at FROM employees WHERE emp_id = %s FOR NO KEY UPDATE", (body.emp_id,)).fetchone()
        if emp is None or emp['deleted_at'] is not None:
            raise HTTPException(404, 'ไม่พบพนักงาน')
        if emp['status'] != 'ACTIVE':
            raise HTTPException(409, {'message': f'พนักงานสถานะ {emp["status"]} มอบหมายงานไม่ได้'})
        if conn.execute("SELECT 1 FROM project_assignments WHERE emp_id = %s AND project_id = %s AND end_date IS NULL",
                        (body.emp_id, project_id)).fetchone():
            raise HTTPException(409, {'message': f'{body.emp_id} อยู่ในโครงการ {project_id} แล้ว'})
        current = conn.execute("SELECT COALESCE(sum(allocation_pct), 0)::int AS s FROM project_assignments WHERE emp_id = %s AND end_date IS NULL",
                               (body.emp_id,)).fetchone()['s']
        if current + body.allocation_pct > 100:
            raise HTTPException(422, {'message': 'ผลรวม allocation_pct ของงานที่ยังเปิดอยู่ต้องไม่เกิน 100',
                                      'current_open_allocation_pct': current, 'requested_allocation_pct': body.allocation_pct})
        row = conn.execute(
            """INSERT INTO project_assignments (emp_id, project_id, role, allocation_pct, assigned_date)
               VALUES (%(emp)s, %(pid)s, %(role)s, %(alloc)s, COALESCE(%(assigned)s::date, CURRENT_DATE))
               RETURNING assignment_id, project_id, emp_id, role, allocation_pct, assigned_date, end_date""",
            {'emp': body.emp_id, 'pid': project_id, 'role': body.role, 'alloc': body.allocation_pct, 'assigned': body.assigned_date}).fetchone()
        audit(conn, request, user, 'CREATE', 'project_assignments', row['assignment_id'], new=row)
    return {**row, 'employee_open_allocation_pct': current + body.allocation_pct}


@router.patch('/projects/{project_id}/status', response_model=ProjectStatusOut, summary='เปลี่ยนสถานะโครงการ (ปิดโครงการจะปิดการมอบหมายที่เปิดอยู่ให้อัตโนมัติ)')
def change_project_status(project_id: str, body: ProjectStatusUpdate, request: Request, conn: psycopg.Connection = Depends(get_conn),
                          user: CurrentUser | None = Depends(require_permission('project:update'))):
    """H2 ข้อ ข: เมื่อเปลี่ยนเป็น COMPLETED/CANCELLED ปิด end_date ของการมอบหมายที่ยังเปิดอยู่ใน transaction เดียวกัน

    - ปิดการมอบหมายก่อนเปลี่ยนสถานะ เพราะ trigger H2 ห้ามแก้แถวที่ยังเปิดอยู่ในโครงการที่ปิดแล้ว
    - end_date = CURRENT_DATE (เวลาไทย) ยกเว้นงานที่ assigned_date อยู่ในอนาคต ใช้ assigned_date แทน (CHECK end_date >= assigned_date)
    - เปิดโครงการกลับมา (เช่น COMPLETED -> ACTIVE) ได้ แต่การมอบหมายที่ปิดไปแล้วยังเป็นประวัติ ต้องมอบหมายใหม่
    """
    _check_project_id(project_id)
    with map_db_errors(), conn.transaction():
        proj = conn.execute("SELECT status, deleted_at FROM projects WHERE project_id = %s FOR UPDATE", (project_id,)).fetchone()
        if proj is None:
            raise HTTPException(404, 'ไม่พบโครงการ')
        if proj['deleted_at'] is not None:
            raise HTTPException(409, {'message': f'โครงการ {project_id} ถูกลบแล้ว เปลี่ยนสถานะไม่ได้'})
        old = proj['status']
        closed = 0
        if body.status in CLOSED:
            closed = conn.execute(
                """UPDATE project_assignments SET end_date = GREATEST(CURRENT_DATE, assigned_date)
                    WHERE project_id = %s AND end_date IS NULL""", (project_id,)).rowcount
        if body.status != old:
            conn.execute("UPDATE projects SET status = %s WHERE project_id = %s", (body.status, project_id))
        audit(conn, request, user, 'UPDATE', 'projects', project_id, old={'status': old},
              new={'status': body.status, 'closed_assignments': closed})
    return ProjectStatusOut(project_id=project_id, old_status=old, status=body.status, closed_assignments=closed)
