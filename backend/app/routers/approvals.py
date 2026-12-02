"""Workflow อนุมัติกลาง: กล่องงานรออนุมัติ (Inbox), คำขอของฉัน, รายละเอียด + ประวัติ และการอนุมัติ/ไม่อนุมัติ/ส่งกลับแก้ไข

ใช้ได้เฉพาะบัญชีพนักงาน สิทธิ์อนุมัติตรวจจากผู้อนุมัติของขั้นปัจจุบัน (app/workflow.py) ทุกครั้งที่ Backend
"""
from __future__ import annotations

from datetime import datetime

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .. import workflow
from ..db import get_conn
from ..errors import map_db_errors
from ..schemas import Strict
from ..security import CurrentUser, require_access
from .finance import voucher_after_final
from .leave import before_final_approval as leave_before_final

router = APIRouter(tags=['approvals'])
BEFORE_FINAL = {'leave_requests': leave_before_final}
AFTER_FINAL = {'payment_vouchers': voucher_after_final}
VIEW_ALL_ROLES = {'SUPER_ADMIN', 'SYSTEM_ADMIN', 'CEO'}


class ActionIn(Strict):
    action: str = Field(pattern='^(APPROVE|REJECT|RETURN)$', description='APPROVE = อนุมัติ, REJECT = ไม่อนุมัติ, RETURN = ส่งกลับแก้ไข')
    comment: str | None = Field(default=None, max_length=500, description='จำเป็นเมื่อ REJECT หรือ RETURN')


class RequestOut(BaseModel):
    approval_request_id: int
    workflow_code: str
    workflow_name: str
    entity_type: str
    entity_id: str
    title: str
    amount: int | None = None
    requested_by_user_id: int
    requester_username: str
    requester_emp_id: str | None = None
    requester_name: str
    current_step_order: int
    current_step_name: str | None = None
    total_steps: int
    status: str
    note: str | None = None
    submitted_at: datetime
    completed_at: datetime | None = None
    can_act: bool = False


class StepOut(BaseModel):
    step_order: int
    step_name: str
    approver_type: str
    approver_role: str | None = None
    state: str = Field(description='DONE / CURRENT / WAITING / SKIPPED / STOPPED')


class ActionOut(BaseModel):
    action_id: int
    step_order: int
    action: str
    acted_by_user_id: int
    actor_username: str
    actor_name: str
    acted_at: datetime
    comment: str | None = None


class RequestDetail(RequestOut):
    steps: list[StepOut]
    actions: list[ActionOut]


def _decorate(conn: psycopg.Connection, user: CurrentUser, rows: list[dict], acting: bool | None = None) -> list[dict]:
    for r in rows:
        r.update(workflow.entity_label(conn, r['entity_type'], r['entity_id']))
        r['can_act'] = acting if acting is not None else workflow.can_act(conn, user, r['approval_request_id'])
    return rows


@router.get('/approvals/inbox', response_model=list[RequestOut], summary='กล่องงานรออนุมัติของฉัน')
def inbox(conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access(employee_only=True))):
    rows = conn.execute(workflow.REQUEST_SELECT + ' WHERE ' + workflow.ELIGIBLE_SQL + ' ORDER BY ar.submitted_at, ar.approval_request_id',
                        workflow.eligible_params(user)).fetchall()
    return _decorate(conn, user, rows, acting=True)


@router.get('/approvals/mine', response_model=list[RequestOut], summary='คำขอที่ฉันส่ง')
def my_requests(status: str | None = Query(default=None, pattern='^(PENDING|APPROVED|REJECTED|RETURNED|CANCELLED)$'),
                conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access(employee_only=True))):
    sql, params = workflow.REQUEST_SELECT + ' WHERE ar.requested_by_user_id = %(uid)s', {'uid': user.user_id}
    if status:
        sql += ' AND ar.status = %(status)s'; params['status'] = status
    return _decorate(conn, user, conn.execute(sql + ' ORDER BY ar.submitted_at DESC', params).fetchall(), acting=False)


@router.get('/approvals/history', response_model=list[RequestOut], summary='คำขอที่ฉันเคยดำเนินการ (อนุมัติ/ไม่อนุมัติ/ส่งกลับ)')
def acted_history(conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access(employee_only=True))):
    rows = conn.execute(workflow.REQUEST_SELECT + """ WHERE EXISTS (SELECT 1 FROM approval_actions aa WHERE aa.approval_request_id = ar.approval_request_id
                                                         AND aa.acted_by_user_id = %(uid)s AND aa.action <> 'SUBMIT')
                         ORDER BY ar.submitted_at DESC LIMIT 200""", {'uid': user.user_id}).fetchall()
    return _decorate(conn, user, rows)


def _can_view(conn: psycopg.Connection, user: CurrentUser, req: dict) -> bool:
    if req['requested_by_user_id'] == user.user_id or user.roles & VIEW_ALL_ROLES or workflow.can_act(conn, user, req['approval_request_id']):
        return True
    return conn.execute("SELECT 1 FROM approval_actions WHERE approval_request_id = %s AND acted_by_user_id = %s LIMIT 1",
                        (req['approval_request_id'], user.user_id)).fetchone() is not None


def _detail(conn: psycopg.Connection, user: CurrentUser, request_id: int) -> dict:
    req = workflow.fetch_request(conn, request_id)
    if req is None or not _can_view(conn, user, req):
        raise HTTPException(404, 'ไม่พบคำขออนุมัติ')          # ไม่บอกว่ามีคำขอนี้อยู่ถ้าไม่มีสิทธิ์ดู
    _decorate(conn, user, [req])
    actions = conn.execute("""SELECT a.action_id, a.step_order, a.action, a.acted_by_user_id, u.username AS actor_username,
                                     COALESCE(e.full_name, u.username) AS actor_name, a.acted_at, a.comment
                                FROM approval_actions a JOIN users u ON u.user_id = a.acted_by_user_id LEFT JOIN employees e ON e.emp_id = u.emp_id
                               WHERE a.approval_request_id = %s ORDER BY a.acted_at, a.action_id""", (request_id,)).fetchall()
    # สถานะของแต่ละขั้นนับจากรอบส่งล่าสุด (หลัง SUBMIT ครั้งสุดท้าย)
    last_submit = max((i for i, a in enumerate(actions) if a['action'] == 'SUBMIT'), default=-1)
    approved = {a['step_order'] for a in actions[last_submit + 1:] if a['action'] == 'APPROVE'}
    steps = conn.execute("""SELECT s.step_order, s.step_name, s.approver_type, r.role_code AS approver_role FROM approval_workflow_steps s
                              LEFT JOIN roles r ON r.role_id = s.approver_role_id WHERE s.workflow_id = %s ORDER BY s.step_order""",
                         (req['workflow_id'],)).fetchall()
    for s in steps:
        if s['step_order'] in approved:
            s['state'] = 'DONE'
        elif s['step_order'] < req['current_step_order']:
            s['state'] = 'SKIPPED'
        elif s['step_order'] == req['current_step_order']:
            s['state'] = 'CURRENT' if req['status'] == 'PENDING' else ('DONE' if req['status'] == 'APPROVED' else 'STOPPED')
        else:
            s['state'] = 'WAITING' if req['status'] == 'PENDING' else 'STOPPED'
    return {**req, 'steps': steps, 'actions': actions}


@router.get('/approvals/{request_id}', response_model=RequestDetail, summary='รายละเอียดคำขอ ลำดับขั้น และประวัติการดำเนินงาน')
def get_request(request_id: int, conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access(employee_only=True))):
    return _detail(conn, user, request_id)


@router.post('/approvals/{request_id}/actions', response_model=RequestDetail, summary='อนุมัติ / ไม่อนุมัติ / ส่งกลับแก้ไข')
def act_on_request(request_id: int, body: ActionIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                   user: CurrentUser = Depends(require_access(employee_only=True))):
    with map_db_errors(), conn.transaction():
        req = workflow.fetch_request(conn, request_id)
        if req is None:
            raise HTTPException(404, 'ไม่พบคำขออนุมัติ')
        workflow.act(conn, request, user, request_id, body.action, body.comment, before_final=BEFORE_FINAL.get(req['entity_type']),
                     after_final=AFTER_FINAL.get(req['entity_type']))
    return _detail(conn, user, request_id)
