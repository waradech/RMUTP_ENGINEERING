"""Project Management ขั้นสูง: Milestones, Tasks (Kanban/Gantt) และ Timesheets (time_entries)

สิทธิ์
- task:view     ดูงานในโครงการ
- project:update จัดการ Milestone และแก้/ลบ Timesheet ของทุกคน (ผู้จัดการโครงการ)
- task:create   สร้างงานและแก้ไขงานได้ทุกช่อง (PM, Team Leader, QA)
- task:update   อัปเดตงาน: ถ้าไม่มี task:create/project:update แก้ได้เฉพาะ "สถานะ/ความคืบหน้า" ของงานที่ตนเองรับผิดชอบ
                และบันทึก Timesheet ของตนเอง
- task:delete   ลบงาน (soft delete)

กติกา Timesheet
- ผู้บันทึกต้องเป็นสมาชิกโครงการในวันที่บันทึก (project_assignments: assigned_date <= วันที่ และ end_date ว่างหรือ >= วันที่)
- วันที่ไม่อยู่ในอนาคต, ชั่วโมงเป็นช่วงละ 0.25 ชม. (0.25-24) และรวมทุกโครงการต่อวันต่อคนไม่เกิน 24 ชม.
- เจ้าของแก้/ลบรายการของตนเองได้ภายใน 14 วันนับจากวันที่ทำงาน หลังจากนั้นต้องให้ผู้มี project:update แก้
- โครงการที่ปิดแล้ว (COMPLETED/CANCELLED/ถูกลบ) ห้ามเพิ่มหรือแก้ไขงานและ Timesheet
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, model_validator

from ..audit import audit
from ..clock import get_now
from ..db import get_conn
from ..errors import map_db_errors
from ..schemas import Strict
from ..security import CurrentUser, require_access

router = APIRouter(tags=['project-work'])
EDIT_WINDOW_DAYS = 14
PROJECT_ID = r'^P[0-9]{3,6}$'


# ---------------- schemas ----------------
class MilestoneIn(Strict):
    milestone_name: str = Field(min_length=1, max_length=150)
    due_date: date


class MilestonePatch(Strict):
    milestone_name: str | None = Field(default=None, min_length=1, max_length=150)
    due_date: date | None = None
    status: str | None = Field(default=None, pattern='^(PENDING|DONE|LATE)$')


class TaskIn(Strict):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    assignee_emp_id: str | None = Field(default=None, pattern=r'^E[0-9]{3,6}$')
    milestone_id: int | None = Field(default=None, gt=0)
    priority: str = Field(default='MEDIUM', pattern='^(LOW|MEDIUM|HIGH|URGENT)$')
    status: str = Field(default='TODO', pattern='^(TODO|IN_PROGRESS|REVIEW|DONE)$')
    start_date: date | None = None
    due_date: date | None = None

    @model_validator(mode='after')
    def dates(self):
        if self.start_date and self.due_date and self.due_date < self.start_date:
            raise ValueError('due_date ต้องไม่ก่อน start_date')
        return self


class TaskPatch(Strict):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    assignee_emp_id: str | None = Field(default=None, pattern=r'^E[0-9]{3,6}$')
    milestone_id: int | None = Field(default=None, gt=0)
    priority: str | None = Field(default=None, pattern='^(LOW|MEDIUM|HIGH|URGENT)$')
    status: str | None = Field(default=None, pattern='^(TODO|IN_PROGRESS|REVIEW|DONE)$')
    progress_pct: int | None = Field(default=None, ge=0, le=100)
    start_date: date | None = None
    due_date: date | None = None


class TimesheetIn(Strict):
    project_id: str = Field(pattern=PROJECT_ID)
    task_id: int | None = Field(default=None, gt=0)
    work_date: date
    hours: Decimal = Field(gt=0, le=24)
    description: str | None = Field(default=None, max_length=300)
    emp_id: str | None = Field(default=None, pattern=r'^E[0-9]{3,6}$', description='ไม่ระบุ = ตนเอง (บันทึกแทนผู้อื่นต้องมี project:update)')


class TimesheetPatch(Strict):
    task_id: int | None = Field(default=None, gt=0)
    work_date: date | None = None
    hours: Decimal | None = Field(default=None, gt=0, le=24)
    description: str | None = Field(default=None, max_length=300)


class TaskOut(BaseModel):
    task_id: int
    project_id: str
    milestone_id: int | None = None
    milestone_name: str | None = None
    title: str
    description: str | None = None
    assignee_emp_id: str | None = None
    assignee_name: str | None = None
    status: str
    priority: str
    start_date: date | None = None
    due_date: date | None = None
    progress_pct: int
    is_overdue: bool
    logged_hours: Decimal


class MilestoneOut(BaseModel):
    milestone_id: int
    project_id: str
    milestone_name: str
    due_date: date
    completed_date: date | None = None
    status: str
    tasks: int
    tasks_done: int


class TimesheetOut(BaseModel):
    time_entry_id: int
    emp_id: str
    full_name: str
    project_id: str
    task_id: int | None = None
    task_title: str | None = None
    work_date: date
    hours: Decimal
    description: str | None = None
    can_edit: bool = False


class WorkOut(BaseModel):
    project_id: str
    project_name: str
    status: str
    start_date: date | None = None
    end_date: date | None = None
    is_open: bool
    today: date
    milestones: list[MilestoneOut]
    tasks: list[TaskOut]
    members: list[dict]
    hours_by_member: list[dict]
    total_hours: Decimal
    can: dict[str, bool]


TASK_SELECT = """SELECT t.task_id, t.project_id, t.milestone_id, m.milestone_name, t.title, t.description, t.assignee_emp_id, e.full_name AS assignee_name,
                        t.status, t.priority, t.start_date, t.due_date, t.progress_pct,
                        (t.status <> 'DONE' AND t.due_date IS NOT NULL AND t.due_date < %(today)s) AS is_overdue,
                        COALESCE((SELECT sum(x.hours) FROM time_entries x WHERE x.task_id = t.task_id), 0) AS logged_hours
                   FROM tasks t LEFT JOIN milestones m ON m.milestone_id = t.milestone_id LEFT JOIN employees e ON e.emp_id = t.assignee_emp_id
                  WHERE t.deleted_at IS NULL"""
TS_SELECT = """SELECT x.time_entry_id, x.emp_id, e.full_name, x.project_id, x.task_id, t.title AS task_title, x.work_date, x.hours, x.description
                 FROM time_entries x JOIN employees e ON e.emp_id = x.emp_id LEFT JOIN tasks t ON t.task_id = x.task_id"""


# ---------------- helpers ----------------
def is_manager(user: CurrentUser) -> bool:
    return user.can('task:create') or user.can('project:update')


def _project(conn: psycopg.Connection, pid: str, lock: bool = False) -> dict:
    row = conn.execute("SELECT project_id, project_name, status, start_date, end_date, deleted_at FROM projects WHERE project_id = %s"
                       + (' FOR SHARE' if lock else ''), (pid,)).fetchone()
    if row is None or row['deleted_at'] is not None:
        raise HTTPException(404, 'ไม่พบโครงการ')
    row['is_open'] = row['status'] not in ('COMPLETED', 'CANCELLED')
    return row


def _open_project(conn: psycopg.Connection, pid: str) -> dict:
    p = _project(conn, pid, lock=True)
    if not p['is_open']:
        raise HTTPException(409, f'โครงการ {pid} ปิดแล้ว ({p["status"]}) ห้ามเพิ่มหรือแก้ไขงานและ Timesheet')
    return p


def is_member_on(conn: psycopg.Connection, emp_id: str, pid: str, d: date) -> bool:
    return conn.execute("""SELECT 1 FROM project_assignments WHERE emp_id = %s AND project_id = %s AND assigned_date <= %s
                            AND (end_date IS NULL OR end_date >= %s) LIMIT 1""", (emp_id, pid, d, d)).fetchone() is not None


def _check_assignee(conn: psycopg.Connection, pid: str, emp_id: str | None, today: date) -> None:
    if emp_id and not is_member_on(conn, emp_id, pid, today):
        raise HTTPException(422, f'{emp_id} ไม่ได้เป็นสมาชิกที่ยังทำงานอยู่ในโครงการ {pid}')


def _check_milestone(conn: psycopg.Connection, pid: str, mid: int | None) -> None:
    if mid is not None and conn.execute("SELECT 1 FROM milestones WHERE milestone_id = %s AND project_id = %s", (mid, pid)).fetchone() is None:
        raise HTTPException(422, f'Milestone {mid} ไม่ได้อยู่ในโครงการ {pid}')


def _task(conn: psycopg.Connection, tid: int, today: date) -> dict:
    row = conn.execute(TASK_SELECT + ' AND t.task_id = %(id)s', {'today': today, 'id': tid}).fetchone()
    if row is None:
        raise HTTPException(404, 'ไม่พบงาน')
    return row


def _quarter_hours(h: Decimal) -> Decimal:
    if (h * 4) != (h * 4).to_integral_value():
        raise HTTPException(422, 'ชั่วโมงต้องเป็นช่วงละ 0.25 ชั่วโมง (15 นาที)')
    return h


def can_edit_entry(user: CurrentUser, entry: dict, today: date) -> bool:
    if user.can('project:update'):
        return True
    return entry['emp_id'] == user.emp_id and entry['work_date'] >= today - timedelta(days=EDIT_WINDOW_DAYS)


# ---------------- overview ----------------
def can_see_project(conn: psycopg.Connection, user: CurrentUser, pid: str) -> bool:
    """ผู้มี project:view เห็นทุกโครงการ ผู้มีแค่ task:view เห็นเฉพาะโครงการที่ตนเองเคยเป็นสมาชิกหรือมีงานที่รับผิดชอบ"""
    if user.can('project:view'):
        return True
    return conn.execute("""SELECT 1 FROM project_assignments WHERE project_id = %(p)s AND emp_id = %(e)s
                           UNION ALL SELECT 1 FROM tasks WHERE project_id = %(p)s AND assignee_emp_id = %(e)s AND deleted_at IS NULL LIMIT 1""",
                        {'p': pid, 'e': user.emp_id}).fetchone() is not None


@router.get('/work/projects', summary='โครงการที่เปิดดูงานได้ (ทุกโครงการถ้ามี project:view ไม่เช่นนั้นเฉพาะที่เป็นสมาชิก)')
def work_projects(conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access('task:view', employee_only=True))):
    sql = """SELECT p.project_id, p.project_name, p.status,
                    EXISTS (SELECT 1 FROM project_assignments pa WHERE pa.project_id = p.project_id AND pa.emp_id = %(e)s AND pa.end_date IS NULL) AS is_member,
                    (SELECT count(*) FROM tasks t WHERE t.project_id = p.project_id AND t.deleted_at IS NULL AND t.status <> 'DONE')::int AS open_tasks
               FROM projects p WHERE p.deleted_at IS NULL"""
    if not user.can('project:view'):
        sql += """ AND (EXISTS (SELECT 1 FROM project_assignments pa WHERE pa.project_id = p.project_id AND pa.emp_id = %(e)s)
                     OR EXISTS (SELECT 1 FROM tasks t WHERE t.project_id = p.project_id AND t.assignee_emp_id = %(e)s AND t.deleted_at IS NULL))"""
    return conn.execute(sql + ' ORDER BY p.project_id', {'e': user.emp_id}).fetchall()


@router.get('/projects/{project_id}/work', response_model=WorkOut, summary='ภาพรวมงานในโครงการ: Milestones, Tasks, สมาชิก, ชั่วโมงงาน')
def project_work(project_id: str, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                 user: CurrentUser = Depends(require_access('task:view', employee_only=True))):
    if not re.fullmatch(PROJECT_ID, project_id):
        raise HTTPException(404, 'ไม่พบโครงการ')
    p = _project(conn, project_id)
    if not can_see_project(conn, user, project_id):
        raise HTTPException(404, 'ไม่พบโครงการ')
    today = now.date()
    milestones = conn.execute(
        """SELECT m.*, count(t.task_id)::int AS tasks, count(t.task_id) FILTER (WHERE t.status = 'DONE')::int AS tasks_done
             FROM milestones m LEFT JOIN tasks t ON t.milestone_id = m.milestone_id AND t.deleted_at IS NULL
            WHERE m.project_id = %s GROUP BY m.milestone_id ORDER BY m.due_date, m.milestone_id""", (project_id,)).fetchall()
    tasks = conn.execute(TASK_SELECT + ' AND t.project_id = %(pid)s ORDER BY t.sort_order, t.due_date NULLS LAST, t.task_id',
                         {'today': today, 'pid': project_id}).fetchall()
    members = conn.execute("""SELECT pa.emp_id, e.full_name, pa.role, pa.assigned_date, pa.end_date FROM project_assignments pa
                                JOIN employees e ON e.emp_id = pa.emp_id WHERE pa.project_id = %s
                               ORDER BY pa.end_date IS NOT NULL, pa.emp_id, pa.assigned_date""", (project_id,)).fetchall()
    hours = conn.execute("""SELECT x.emp_id, e.full_name, sum(x.hours) AS hours, count(*)::int AS entries FROM time_entries x
                              JOIN employees e ON e.emp_id = x.emp_id WHERE x.project_id = %s GROUP BY x.emp_id, e.full_name ORDER BY hours DESC""",
                         (project_id,)).fetchall()
    return {**p, 'today': today, 'milestones': milestones, 'tasks': tasks, 'members': members, 'hours_by_member': hours,
            'total_hours': sum((h['hours'] for h in hours), Decimal(0)),
            'can': {'manage_milestones': user.can('project:update'), 'create_task': user.can('task:create'), 'manage_tasks': is_manager(user),
                    'update_task': user.can('task:update'), 'delete_task': user.can('task:delete'), 'log_time': user.can('task:update') and bool(user.emp_id),
                    'view_all_timesheets': user.can('project:update') or user.can('project:report')}}


# ---------------- milestones ----------------
@router.post('/projects/{project_id}/milestones', response_model=MilestoneOut, status_code=201, summary='เพิ่ม Milestone')
def create_milestone(project_id: str, body: MilestoneIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                     user: CurrentUser = Depends(require_access('project:update'))):
    with map_db_errors(), conn.transaction():
        _open_project(conn, project_id)
        mid = conn.execute("INSERT INTO milestones (project_id, milestone_name, due_date) VALUES (%s, %s, %s) RETURNING milestone_id",
                           (project_id, body.milestone_name, body.due_date)).fetchone()['milestone_id']
        audit(conn, request, user, 'CREATE', 'milestones', mid, new={'project_id': project_id, **body.model_dump()})
    return _milestone(conn, mid)


def _milestone(conn: psycopg.Connection, mid: int) -> dict:
    row = conn.execute("""SELECT m.*, count(t.task_id)::int AS tasks, count(t.task_id) FILTER (WHERE t.status = 'DONE')::int AS tasks_done
                            FROM milestones m LEFT JOIN tasks t ON t.milestone_id = m.milestone_id AND t.deleted_at IS NULL
                           WHERE m.milestone_id = %s GROUP BY m.milestone_id""", (mid,)).fetchone()
    if row is None:
        raise HTTPException(404, 'ไม่พบ Milestone')
    return row


@router.patch('/milestones/{milestone_id}', response_model=MilestoneOut, summary='แก้ไข Milestone / เปลี่ยนสถานะ')
def update_milestone(milestone_id: int, body: MilestonePatch, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                     user: CurrentUser = Depends(require_access('project:update'))):
    with map_db_errors(), conn.transaction():
        old = conn.execute("SELECT * FROM milestones WHERE milestone_id = %s FOR UPDATE", (milestone_id,)).fetchone()
        if old is None:
            raise HTTPException(404, 'ไม่พบ Milestone')
        _open_project(conn, old['project_id'])
        new = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
        if not new:
            raise HTTPException(422, 'ไม่มีข้อมูลที่จะแก้ไข')
        if 'status' in new:
            new['completed_date'] = now.date() if new['status'] == 'DONE' else None
        sets = ', '.join(f'{k} = %({k})s' for k in new)                     # คีย์มาจาก schema ที่กำหนดไว้เท่านั้น
        conn.execute(f'UPDATE milestones SET {sets} WHERE milestone_id = %(id)s', {**new, 'id': milestone_id})
        audit(conn, request, user, 'UPDATE', 'milestones', milestone_id, old={k: old[k] for k in new}, new=new)
    return _milestone(conn, milestone_id)


# ---------------- tasks ----------------
@router.post('/projects/{project_id}/tasks', response_model=TaskOut, status_code=201, summary='สร้างงาน')
def create_task(project_id: str, body: TaskIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                user: CurrentUser = Depends(require_access('task:create'))):
    today = now.date()
    with map_db_errors(), conn.transaction():
        _open_project(conn, project_id)
        _check_assignee(conn, project_id, body.assignee_emp_id, today)
        _check_milestone(conn, project_id, body.milestone_id)
        tid = conn.execute("""INSERT INTO tasks (project_id, milestone_id, title, description, assignee_emp_id, status, priority, start_date, due_date,
                                                 progress_pct, sort_order)
                              VALUES (%(pid)s::varchar, %(milestone_id)s, %(title)s, %(description)s, %(assignee_emp_id)s, %(status)s, %(priority)s,
                                      %(start_date)s, %(due_date)s, %(progress)s,
                                      (SELECT COALESCE(max(sort_order), 0) + 1 FROM tasks WHERE project_id = %(pid)s::varchar))
                              RETURNING task_id""",
                           {**body.model_dump(), 'pid': project_id, 'progress': 100 if body.status == 'DONE' else 0}).fetchone()['task_id']
        audit(conn, request, user, 'CREATE', 'tasks', tid, new={'project_id': project_id, **body.model_dump()})
    return _task(conn, tid, today)


@router.patch('/tasks/{task_id}', response_model=TaskOut, summary='อัปเดตงาน (ย้ายสถานะบน Kanban, ผู้รับผิดชอบ, กำหนดส่ง)')
def update_task(task_id: int, body: TaskPatch, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                user: CurrentUser = Depends(require_access('task:update'))):
    today = now.date()
    with map_db_errors(), conn.transaction():
        old = conn.execute("SELECT * FROM tasks WHERE task_id = %s AND deleted_at IS NULL FOR UPDATE", (task_id,)).fetchone()
        if old is None:
            raise HTTPException(404, 'ไม่พบงาน')
        _open_project(conn, old['project_id'])
        new = body.model_dump(exclude_unset=True)
        if not new:
            raise HTTPException(422, 'ไม่มีข้อมูลที่จะแก้ไข')
        if not is_manager(user):
            if old['assignee_emp_id'] != user.emp_id:
                raise HTTPException(403, 'แก้ไขได้เฉพาะงานที่ตนเองรับผิดชอบ')
            extra = set(new) - {'status', 'progress_pct'}
            if extra:
                raise HTTPException(403, f'บัญชีนี้แก้ได้เฉพาะสถานะและความคืบหน้า (ส่งมา: {", ".join(sorted(extra))})')
        for k in ('title', 'priority', 'status'):
            if k in new and new[k] is None:
                raise HTTPException(422, f'{k} ต้องไม่เป็นค่าว่าง')
        if 'assignee_emp_id' in new:
            _check_assignee(conn, old['project_id'], new['assignee_emp_id'], today)
        if 'milestone_id' in new:
            _check_milestone(conn, old['project_id'], new['milestone_id'])
        start, due = new.get('start_date', old['start_date']), new.get('due_date', old['due_date'])
        if start and due and due < start:
            raise HTTPException(422, 'due_date ต้องไม่ก่อน start_date')
        if new.get('status') == 'DONE':
            new['progress_pct'] = 100
        elif new.get('status') and old['status'] == 'DONE' and 'progress_pct' not in new:
            new['progress_pct'] = min(old['progress_pct'], 90)
        sets = ', '.join(f'{k} = %({k})s' for k in new)                     # คีย์มาจาก TaskPatch เท่านั้น
        conn.execute(f'UPDATE tasks SET {sets} WHERE task_id = %(id)s', {**new, 'id': task_id})
        audit(conn, request, user, 'UPDATE', 'tasks', task_id, old={k: old[k] for k in new}, new=new)
    return _task(conn, task_id, today)


@router.delete('/tasks/{task_id}', status_code=204, summary='ลบงาน (soft delete)')
def delete_task(task_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn),
                user: CurrentUser = Depends(require_access('task:delete'))):
    with map_db_errors(), conn.transaction():
        old = conn.execute("SELECT project_id, title FROM tasks WHERE task_id = %s AND deleted_at IS NULL FOR UPDATE", (task_id,)).fetchone()
        if old is None:
            raise HTTPException(404, 'ไม่พบงาน')
        _open_project(conn, old['project_id'])
        conn.execute("UPDATE tasks SET deleted_at = now() WHERE task_id = %s", (task_id,))
        audit(conn, request, user, 'DELETE', 'tasks', task_id, old=old)


# ---------------- timesheets ----------------
@router.get('/projects/{project_id}/timesheets', response_model=list[TimesheetOut], summary='Timesheet ของโครงการ')
def list_timesheets(project_id: str, emp_id: str | None = Query(default=None, pattern=r'^E[0-9]{3,6}$'),
                    date_from: date | None = None, date_to: date | None = None, conn: psycopg.Connection = Depends(get_conn),
                    now=Depends(get_now), user: CurrentUser = Depends(require_access('task:view', employee_only=True))):
    _project(conn, project_id)
    if not can_see_project(conn, user, project_id):
        raise HTTPException(404, 'ไม่พบโครงการ')
    see_all = user.can('project:update') or user.can('project:report')
    if not see_all:
        if emp_id and emp_id != user.emp_id:
            raise HTTPException(403, 'ดู Timesheet ของผู้อื่นต้องมีสิทธิ์ project:update หรือ project:report')
        emp_id = user.emp_id
    sql, params = TS_SELECT + ' WHERE x.project_id = %(pid)s', {'pid': project_id}
    if emp_id:
        sql += ' AND x.emp_id = %(emp)s'; params['emp'] = emp_id
    if date_from:
        sql += ' AND x.work_date >= %(f)s'; params['f'] = date_from
    if date_to:
        sql += ' AND x.work_date <= %(t)s'; params['t'] = date_to
    rows = conn.execute(sql + ' ORDER BY x.work_date DESC, x.time_entry_id DESC LIMIT 500', params).fetchall()
    for r in rows:
        r['can_edit'] = can_edit_entry(user, r, now.date())
    return rows


def _validate_entry(conn: psycopg.Connection, emp_id: str, pid: str, task_id: int | None, d: date, hours: Decimal, today: date,
                    exclude: int = 0) -> None:
    _open_project(conn, pid)
    if d > today:
        raise HTTPException(422, 'บันทึกชั่วโมงล่วงหน้าไม่ได้ (วันที่อยู่ในอนาคต)')
    _quarter_hours(hours)
    if not is_member_on(conn, emp_id, pid, d):
        raise HTTPException(422, f'{emp_id} ไม่ได้เป็นสมาชิกโครงการ {pid} ในวันที่ {d.isoformat()}')
    if task_id is not None:
        if conn.execute("SELECT 1 FROM tasks WHERE task_id = %s AND project_id = %s AND deleted_at IS NULL", (task_id, pid)).fetchone() is None:
            raise HTTPException(422, f'งาน {task_id} ไม่ได้อยู่ในโครงการ {pid}')
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f'timesheet:{emp_id}:{d.isoformat()}',))
    used = conn.execute("SELECT COALESCE(sum(hours), 0) AS h FROM time_entries WHERE emp_id = %s AND work_date = %s AND time_entry_id <> %s",
                        (emp_id, d, exclude)).fetchone()['h']
    if used + hours > 24:
        raise HTTPException(409, {'message': 'ชั่วโมงรวมของวันเกิน 24 ชั่วโมง', 'already_logged': str(used), 'requested': str(hours)})


def _entry(conn: psycopg.Connection, eid: int, user: CurrentUser, today: date) -> dict:
    row = conn.execute(TS_SELECT + ' WHERE x.time_entry_id = %s', (eid,)).fetchone()
    if row is None:
        raise HTTPException(404, 'ไม่พบรายการ Timesheet')
    row['can_edit'] = can_edit_entry(user, row, today)
    return row


@router.post('/timesheets', response_model=TimesheetOut, status_code=201, summary='บันทึกชั่วโมงทำงาน')
def create_timesheet(body: TimesheetIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                     user: CurrentUser = Depends(require_access('task:update', employee_only=True))):
    emp_id = body.emp_id or user.emp_id
    if emp_id != user.emp_id and not user.can('project:update'):
        raise HTTPException(403, 'บันทึกชั่วโมงแทนผู้อื่นต้องมีสิทธิ์ project:update')
    with map_db_errors(), conn.transaction():
        _validate_entry(conn, emp_id, body.project_id, body.task_id, body.work_date, body.hours, now.date())
        eid = conn.execute("""INSERT INTO time_entries (emp_id, project_id, task_id, work_date, hours, description)
                              VALUES (%s, %s, %s, %s, %s, %s) RETURNING time_entry_id""",
                           (emp_id, body.project_id, body.task_id, body.work_date, body.hours, body.description)).fetchone()['time_entry_id']
        audit(conn, request, user, 'CREATE', 'time_entries', eid, new={**body.model_dump(), 'emp_id': emp_id})
    return _entry(conn, eid, user, now.date())


def _editable(conn: psycopg.Connection, eid: int, user: CurrentUser, today: date) -> dict:
    old = conn.execute("SELECT * FROM time_entries WHERE time_entry_id = %s FOR UPDATE", (eid,)).fetchone()
    if old is None:
        raise HTTPException(404, 'ไม่พบรายการ Timesheet')
    if old['emp_id'] != user.emp_id and not user.can('project:update'):
        raise HTTPException(403, 'แก้ไข/ลบได้เฉพาะ Timesheet ของตนเอง')
    if not can_edit_entry(user, old, today):
        raise HTTPException(403, f'รายการเกิน {EDIT_WINDOW_DAYS} วันแล้ว ให้ผู้จัดการโครงการ (project:update) แก้ไขแทน')
    _open_project(conn, old['project_id'])
    return old


@router.patch('/timesheets/{entry_id}', response_model=TimesheetOut, summary='แก้ไข Timesheet')
def update_timesheet(entry_id: int, body: TimesheetPatch, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                     user: CurrentUser = Depends(require_access('task:update', employee_only=True))):
    today = now.date()
    with map_db_errors(), conn.transaction():
        old = _editable(conn, entry_id, user, today)
        new = body.model_dump(exclude_unset=True)
        if not new:
            raise HTTPException(422, 'ไม่มีข้อมูลที่จะแก้ไข')
        if new.get('work_date') is None and 'work_date' in new or new.get('hours') is None and 'hours' in new:
            raise HTTPException(422, 'work_date และ hours ต้องไม่เป็นค่าว่าง')
        merged = {**old, **new}
        if not user.can('project:update') and merged['work_date'] < today - timedelta(days=EDIT_WINDOW_DAYS):
            raise HTTPException(403, f'ย้ายวันที่ย้อนหลังเกิน {EDIT_WINDOW_DAYS} วันไม่ได้')
        _validate_entry(conn, old['emp_id'], old['project_id'], merged['task_id'], merged['work_date'], merged['hours'], today, exclude=entry_id)
        sets = ', '.join(f'{k} = %({k})s' for k in new)                     # คีย์มาจาก TimesheetPatch เท่านั้น
        conn.execute(f'UPDATE time_entries SET {sets} WHERE time_entry_id = %(id)s', {**new, 'id': entry_id})
        audit(conn, request, user, 'UPDATE', 'time_entries', entry_id, old={k: old[k] for k in new}, new=new)
    return _entry(conn, entry_id, user, today)


@router.delete('/timesheets/{entry_id}', status_code=204, summary='ลบ Timesheet (บันทึก Audit Log ข้อมูลเดิม)')
def delete_timesheet(entry_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                     user: CurrentUser = Depends(require_access('task:update', employee_only=True))):
    with map_db_errors(), conn.transaction():
        old = _editable(conn, entry_id, user, now.date())
        conn.execute("DELETE FROM time_entries WHERE time_entry_id = %s", (entry_id,))
        audit(conn, request, user, 'DELETE', 'time_entries', entry_id, old=old)
