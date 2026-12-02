"""Helpdesk: ตั๋วแจ้งปัญหา (support_tickets) และความคิดเห็น (ticket_comments) ใช้ร่วมกับ Customer Portal

สิทธิ์
- helpdesk:create  เปิดตั๋ว (พนักงานทุกคน)
- helpdesk:view    ดูตั๋วของตนเอง
- helpdesk:update  ทีมซัพพอร์ต: เห็นทุกตั๋ว รับงาน เปลี่ยนสถานะ เขียนบันทึกภายใน (is_internal) ที่ผู้แจ้ง/ลูกค้าไม่เห็น
สถานะ: OPEN -> IN_PROGRESS -> WAITING -> RESOLVED -> CLOSED (CLOSED แล้วแก้ไม่ได้)
  RESOLVED/CLOSED ตั้งเวลา resolved_at/closed_at ให้ (CHECK ในฐานข้อมูลบังคับซ้ำ); ผู้แจ้งปิดตั๋วที่ RESOLVED ของตนเองได้
ทุกการเปลี่ยนสถานะ/ความเห็นจากทีมซัพพอร์ตแจ้งเตือนผู้แจ้ง (notifications ประเภท HELPDESK)
"""
from __future__ import annotations

from datetime import datetime

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field

from .. import ledger
from ..audit import audit
from ..clock import get_now
from ..db import get_conn
from ..errors import map_db_errors
from ..schemas import Strict
from ..security import CurrentUser, require_access

router = APIRouter(tags=['helpdesk'])
STATUSES = ('OPEN', 'IN_PROGRESS', 'WAITING', 'RESOLVED', 'CLOSED')


class TicketIn(Strict):
    subject: str = Field(min_length=1, max_length=250)
    description: str = Field(min_length=1, max_length=8000)
    category: str = Field(default='OTHER', pattern='^(HARDWARE|SOFTWARE|NETWORK|ACCOUNT|OTHER)$')
    priority: str = Field(default='MEDIUM', pattern='^(LOW|MEDIUM|HIGH|URGENT)$')
    ticket_type: str = Field(default='INCIDENT', pattern='^(INCIDENT|REQUEST|QUESTION)$')
    project_id: str | None = Field(default=None, pattern=r'^P[0-9]{3,6}$')


class CommentIn(Strict):
    comment_text: str = Field(min_length=1, max_length=8000)
    is_internal: bool = False
    status_change_to: str | None = Field(default=None, pattern='^(OPEN|IN_PROGRESS|WAITING|RESOLVED|CLOSED)$')


class TicketPatch(Strict):
    status: str | None = Field(default=None, pattern='^(OPEN|IN_PROGRESS|WAITING|RESOLVED|CLOSED)$')
    assignee_emp_id: str | None = Field(default=None, pattern=r'^E[0-9]{3,6}$')
    priority: str | None = Field(default=None, pattern='^(LOW|MEDIUM|HIGH|URGENT)$')


TICKET_SELECT = """SELECT t.*, u.username AS reporter_username, COALESCE(re.full_name, c.company_name, u.username) AS reporter_name,
                          c.company_name AS customer_name, a.full_name AS assignee_name, p.project_name,
                          (SELECT count(*) FROM ticket_comments k WHERE k.ticket_id = t.ticket_id AND NOT k.is_internal)::int AS public_comments
                     FROM support_tickets t JOIN users u ON u.user_id = t.reporter_user_id LEFT JOIN employees re ON re.emp_id = u.emp_id
                     LEFT JOIN customers c ON c.customer_id = t.customer_id LEFT JOIN employees a ON a.emp_id = t.assignee_emp_id
                     LEFT JOIN projects p ON p.project_id = t.project_id WHERE t.deleted_at IS NULL"""


def is_staff(user: CurrentUser) -> bool:
    return user.can('helpdesk:update')


def ticket_detail(conn: psycopg.Connection, tid: int, show_internal: bool) -> dict:
    t = conn.execute(TICKET_SELECT + ' AND t.ticket_id = %s', (tid,)).fetchone()
    if t is None:
        raise HTTPException(404, 'ไม่พบตั๋ว')
    t['comments'] = conn.execute(
        """SELECT k.comment_id, k.comment_text, k.is_internal, k.status_change_to, k.created_at, u.username,
                  COALESCE(e.full_name, c.company_name, u.username) AS author_name, (u.customer_id IS NOT NULL) AS from_customer
             FROM ticket_comments k JOIN users u ON u.user_id = k.author_user_id LEFT JOIN employees e ON e.emp_id = u.emp_id
             LEFT JOIN customers c ON c.customer_id = u.customer_id
            WHERE k.ticket_id = %s""" + ('' if show_internal else ' AND NOT k.is_internal') + ' ORDER BY k.created_at, k.comment_id', (tid,)).fetchall()
    return t


def notify_user(conn: psycopg.Connection, user_id: int, title: str, message: str, link: str) -> None:
    conn.execute("INSERT INTO notifications (user_id, notif_type, title, message, link_url) VALUES (%s, 'HELPDESK', %s, %s, %s)",
                 (user_id, title[:200], message[:500], link))


def link_for(conn: psycopg.Connection, user_id: int, tid: int) -> str:
    cust = conn.execute("SELECT customer_id FROM users WHERE user_id = %s", (user_id,)).fetchone()['customer_id']
    return f'/app/portal-tickets?ticket={tid}' if cust else f'/app/helpdesk?ticket={tid}'


def create_ticket(conn: psycopg.Connection, request: Request, user: CurrentUser, body: TicketIn, customer_id: int | None = None) -> int:
    if body.project_id:
        p = conn.execute("SELECT customer_id FROM projects WHERE project_id = %s AND deleted_at IS NULL", (body.project_id,)).fetchone()
        if p is None or (customer_id is not None and p['customer_id'] != customer_id):
            raise HTTPException(422, 'ไม่พบโครงการ')
    year = conn.execute("SELECT EXTRACT(YEAR FROM CURRENT_DATE)::int AS y").fetchone()['y']
    no = ledger.next_doc_no(conn, 'support_tickets', year, prefix='TK-C' if customer_id else 'TK')
    tid = conn.execute("""INSERT INTO support_tickets (ticket_no, reporter_user_id, customer_id, project_id, ticket_type, category, subject, description, priority)
                          VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING ticket_id""",
                       (no, user.user_id, customer_id, body.project_id, 'CUSTOMER_REQUEST' if customer_id else body.ticket_type, body.category,
                        body.subject, body.description, body.priority)).fetchone()['ticket_id']
    audit(conn, request, user, 'CREATE', 'support_tickets', no, new={**body.model_dump(), 'customer_id': customer_id})
    return tid


def apply_status(conn: psycopg.Connection, t: dict, status: str, now: datetime) -> dict:
    """ค่าคอลัมน์ที่ต้องเปลี่ยนเมื่อย้ายสถานะ (ตรงกับ CHECK ของตาราง)"""
    if t['status'] == 'CLOSED':
        raise HTTPException(409, 'ตั๋วปิดแล้ว แก้ไขไม่ได้ (เปิดตั๋วใหม่แทน)')
    now = conn.execute('SELECT now() AS n').fetchone()['n']             # เวลาเดียวกับ opened_at (DEFAULT now()) ของฐานข้อมูล
    changes = {'status': status}
    if status == 'RESOLVED':
        changes['resolved_at'] = t['resolved_at'] or now
    elif status == 'CLOSED':
        changes['closed_at'] = now
        changes['resolved_at'] = t['resolved_at'] or now
    else:
        changes['resolved_at'] = None
    return changes


def add_comment(conn: psycopg.Connection, request: Request, user: CurrentUser, tid: int, body: CommentIn, now: datetime, staff: bool) -> None:
    t = conn.execute("SELECT * FROM support_tickets WHERE ticket_id = %s AND deleted_at IS NULL FOR UPDATE", (tid,)).fetchone()
    if t is None:
        raise HTTPException(404, 'ไม่พบตั๋ว')
    if t['status'] == 'CLOSED':
        raise HTTPException(409, 'ตั๋วปิดแล้ว เพิ่มความเห็นไม่ได้')
    if not staff and (body.is_internal or body.status_change_to):
        raise HTTPException(403, 'บันทึกภายในและการเปลี่ยนสถานะทำได้เฉพาะทีมซัพพอร์ต')
    conn.execute("""INSERT INTO ticket_comments (ticket_id, author_user_id, comment_text, is_internal, status_change_to)
                    VALUES (%s, %s, %s, %s, %s)""", (tid, user.user_id, body.comment_text, body.is_internal, body.status_change_to))
    if body.status_change_to and body.status_change_to != t['status']:
        changes = apply_status(conn, t, body.status_change_to, now)
        sets = ', '.join(f'{k} = %({k})s' for k in changes)                    # คีย์มาจาก apply_status เท่านั้น
        conn.execute(f'UPDATE support_tickets SET {sets} WHERE ticket_id = %(id)s', {**changes, 'id': tid})
    elif not staff and t['status'] == 'WAITING':                              # ผู้แจ้งตอบกลับ -> กลับเข้าคิว
        conn.execute("UPDATE support_tickets SET status = 'IN_PROGRESS' WHERE ticket_id = %s", (tid,))
    if staff and not body.is_internal and t['reporter_user_id'] != user.user_id:
        notify_user(conn, t['reporter_user_id'], f'ตั๋ว {t["ticket_no"]} มีความคืบหน้า', body.comment_text[:200], link_for(conn, t['reporter_user_id'], tid))
    elif not staff and t['assignee_emp_id']:
        assignee = conn.execute("SELECT user_id FROM users WHERE emp_id = %s AND is_active", (t['assignee_emp_id'],)).fetchone()
        if assignee:
            notify_user(conn, assignee['user_id'], f'ผู้แจ้งตอบกลับตั๋ว {t["ticket_no"]}', body.comment_text[:200], f'/app/helpdesk?ticket={tid}')
    audit(conn, request, user, 'COMMENT', 'support_tickets', t['ticket_no'],
          new={'is_internal': body.is_internal, 'status_change_to': body.status_change_to})


@router.get('/helpdesk/tickets', summary='ตั๋ว (ทีมซัพพอร์ตเห็นทั้งหมด ผู้ใช้ทั่วไปเห็นของตนเอง)')
def list_tickets(status: str | None = Query(default=None, pattern='^(OPEN|IN_PROGRESS|WAITING|RESOLVED|CLOSED)$'),
                 scope: str = Query(default='auto', pattern='^(auto|mine|assigned)$'),
                 conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access('helpdesk:view', employee_only=True))):
    sql, params = TICKET_SELECT, {}
    if not is_staff(user) or scope == 'mine':
        sql += ' AND t.reporter_user_id = %(uid)s'; params['uid'] = user.user_id
    elif scope == 'assigned':
        sql += ' AND t.assignee_emp_id = %(emp)s'; params['emp'] = user.emp_id
    if status:
        sql += ' AND t.status = %(s)s'; params['s'] = status
    rows = conn.execute(sql + """ ORDER BY t.status = 'CLOSED', array_position(ARRAY['URGENT','HIGH','MEDIUM','LOW']::varchar[], t.priority), t.opened_at DESC""",
                        params).fetchall()
    counts = conn.execute("SELECT status, count(*)::int AS n FROM support_tickets WHERE deleted_at IS NULL" +
                          ('' if is_staff(user) else ' AND reporter_user_id = %(uid)s') + ' GROUP BY status', params).fetchall()
    return {'tickets': rows, 'counts': {c['status']: c['n'] for c in counts}, 'is_staff': is_staff(user),
            'agents': conn.execute("""SELECT DISTINCT e.emp_id, e.full_name FROM employees e JOIN users u ON u.emp_id = e.emp_id AND u.is_active
                                        JOIN user_roles ur ON ur.user_id = u.user_id JOIN role_permissions rp ON rp.role_id = ur.role_id
                                        JOIN permissions p ON p.permission_id = rp.permission_id AND p.perm_code = 'helpdesk:update'
                                       WHERE e.status = 'ACTIVE' ORDER BY e.emp_id""").fetchall() if is_staff(user) else []}


def _visible(conn: psycopg.Connection, user: CurrentUser, tid: int) -> dict:
    t = conn.execute("SELECT reporter_user_id FROM support_tickets WHERE ticket_id = %s AND deleted_at IS NULL", (tid,)).fetchone()
    if t is None or not (is_staff(user) or t['reporter_user_id'] == user.user_id):
        raise HTTPException(404, 'ไม่พบตั๋ว')
    return t


@router.get('/helpdesk/tickets/{ticket_id}', summary='ตั๋ว 1 รายการพร้อมความเห็น')
def get_ticket(ticket_id: int, conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access('helpdesk:view', employee_only=True))):
    _visible(conn, user, ticket_id)
    return ticket_detail(conn, ticket_id, show_internal=is_staff(user))


@router.post('/helpdesk/tickets', status_code=201, summary='เปิดตั๋วแจ้งปัญหา')
def open_ticket(body: TicketIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                user: CurrentUser = Depends(require_access('helpdesk:create', employee_only=True))):
    with map_db_errors(), conn.transaction():
        tid = create_ticket(conn, request, user, body)
    return ticket_detail(conn, tid, show_internal=is_staff(user))


@router.post('/helpdesk/tickets/{ticket_id}/comments', status_code=201, summary='เพิ่มความเห็น (ทีมซัพพอร์ตเปลี่ยนสถานะ/บันทึกภายในได้)')
def comment(ticket_id: int, body: CommentIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
            user: CurrentUser = Depends(require_access('helpdesk:view', employee_only=True))):
    with map_db_errors(), conn.transaction():
        _visible(conn, user, ticket_id)
        add_comment(conn, request, user, ticket_id, body, now, is_staff(user))
    return ticket_detail(conn, ticket_id, show_internal=is_staff(user))


@router.patch('/helpdesk/tickets/{ticket_id}', summary='ทีมซัพพอร์ต: รับงาน เปลี่ยนสถานะ/ความสำคัญ')
def update_ticket(ticket_id: int, body: TicketPatch, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                  user: CurrentUser = Depends(require_access('helpdesk:update', employee_only=True))):
    new = body.model_dump(exclude_unset=True)
    if not new or new.get('status', 1) is None or new.get('priority', 1) is None:
        raise HTTPException(422, 'ไม่มีข้อมูลที่จะแก้ไข')
    with map_db_errors(), conn.transaction():
        t = conn.execute("SELECT * FROM support_tickets WHERE ticket_id = %s AND deleted_at IS NULL FOR UPDATE", (ticket_id,)).fetchone()
        if t is None:
            raise HTTPException(404, 'ไม่พบตั๋ว')
        if t['status'] == 'CLOSED':
            raise HTTPException(409, 'ตั๋วปิดแล้ว แก้ไขไม่ได้')
        changes = {}
        if 'assignee_emp_id' in new:
            if new['assignee_emp_id'] and conn.execute("""SELECT 1 FROM users u JOIN user_roles ur USING (user_id) JOIN role_permissions rp USING (role_id)
                                                           JOIN permissions p USING (permission_id)
                                                          WHERE u.emp_id = %s AND u.is_active AND p.perm_code = 'helpdesk:update'""",
                                                       (new['assignee_emp_id'],)).fetchone() is None:
                raise HTTPException(422, 'ผู้รับผิดชอบต้องเป็นทีมซัพพอร์ต (มีสิทธิ์ helpdesk:update)')
            changes['assignee_emp_id'] = new['assignee_emp_id']
            if new['assignee_emp_id'] and t['status'] == 'OPEN' and 'status' not in new:
                changes['status'] = 'IN_PROGRESS'
        if 'priority' in new:
            changes['priority'] = new['priority']
        if 'status' in new and new['status'] != t['status']:
            changes.update(apply_status(conn, t, new['status'], now))
        if not changes:
            raise HTTPException(422, 'ข้อมูลตรงกับปัจจุบันอยู่แล้ว')
        sets = ', '.join(f'{k} = %({k})s' for k in changes)                 # คีย์มาจาก TicketPatch/apply_status เท่านั้น
        conn.execute(f'UPDATE support_tickets SET {sets} WHERE ticket_id = %(id)s', {**changes, 'id': ticket_id})
        if 'status' in changes and changes['status'] != t['status']:
            conn.execute("INSERT INTO ticket_comments (ticket_id, author_user_id, comment_text, is_internal, status_change_to) VALUES (%s, %s, %s, FALSE, %s)",
                         (ticket_id, user.user_id, f'เปลี่ยนสถานะเป็น {changes["status"]}', changes['status']))
            notify_user(conn, t['reporter_user_id'], f'ตั๋ว {t["ticket_no"]} เปลี่ยนสถานะเป็น {changes["status"]}', t['subject'],
                        link_for(conn, t['reporter_user_id'], ticket_id))
        audit(conn, request, user, 'UPDATE', 'support_tickets', t['ticket_no'], old={k: t[k] for k in changes}, new=changes)
    return ticket_detail(conn, ticket_id, show_internal=True)


@router.post('/helpdesk/tickets/{ticket_id}/close', summary='ผู้แจ้งยืนยันปิดตั๋วที่ RESOLVED ของตนเอง')
def close_own(ticket_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
              user: CurrentUser = Depends(require_access('helpdesk:view', employee_only=True))):
    with map_db_errors(), conn.transaction():
        close_ticket(conn, request, user, ticket_id, now)
    return ticket_detail(conn, ticket_id, show_internal=is_staff(user))


def close_ticket(conn: psycopg.Connection, request: Request, user: CurrentUser, tid: int, now: datetime) -> None:
    t = conn.execute("SELECT * FROM support_tickets WHERE ticket_id = %s AND deleted_at IS NULL FOR UPDATE", (tid,)).fetchone()
    if t is None or t['reporter_user_id'] != user.user_id:
        raise HTTPException(404, 'ไม่พบตั๋ว')
    if t['status'] != 'RESOLVED':
        raise HTTPException(409, 'ปิดได้เฉพาะตั๋วที่แก้ไขเสร็จแล้ว (RESOLVED)')
    conn.execute("UPDATE support_tickets SET status = 'CLOSED', closed_at = now() WHERE ticket_id = %s", (tid,))
    conn.execute("INSERT INTO ticket_comments (ticket_id, author_user_id, comment_text, status_change_to) VALUES (%s, %s, 'ผู้แจ้งยืนยันปิดตั๋ว', 'CLOSED')",
                 (tid, user.user_id))
    audit(conn, request, user, 'CLOSE', 'support_tickets', t['ticket_no'], old={'status': 'RESOLVED'}, new={'status': 'CLOSED'})
