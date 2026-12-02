"""การสื่อสารภายใน: ประกาศบริษัท (announcements) และศูนย์แจ้งเตือน (notifications)

- ประกาศ: announcement:view เห็นประกาศทั้งบริษัท + ของแผนกตนเองที่ยังไม่หมดอายุ (ปักหมุดขึ้นก่อน)
          announcement:create สร้างประกาศ (เห็นทั้งหมดรวมที่หมดอายุ) และระบบแจ้งเตือนพนักงานกลุ่มเป้าหมาย
- แจ้งเตือน: ทุกบัญชี (รวมบัญชีลูกค้า) เห็นและอ่านเฉพาะของตนเอง (ของผู้อื่นตอบ 404)
"""
from __future__ import annotations

from datetime import datetime

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field

from ..audit import audit
from ..clock import get_now
from ..db import get_conn
from ..errors import map_db_errors
from ..schemas import Strict
from ..security import CurrentUser, require_access

router = APIRouter(tags=['communications'])


class AnnouncementIn(Strict):
    title: str = Field(min_length=1, max_length=250)
    body: str = Field(min_length=1, max_length=8000)
    target_dept_id: int | None = Field(default=None, gt=0, description='ไม่ระบุ = ทั้งบริษัท')
    expires_at: datetime | None = None
    is_pinned: bool = False


ANN_SELECT = """SELECT a.*, e.full_name AS published_by, d.dept_name AS target_dept_name,
                       (a.expires_at IS NOT NULL AND a.expires_at <= %(now)s) AS is_expired
                  FROM announcements a LEFT JOIN employees e ON e.emp_id = a.published_by_emp_id LEFT JOIN departments d ON d.dept_id = a.target_dept_id"""


@router.get('/announcements', summary='ประกาศบริษัท')
def announcements(conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                  user: CurrentUser = Depends(require_access('announcement:view', employee_only=True))):
    dept = conn.execute("SELECT dept_id FROM employees WHERE emp_id = %s", (user.emp_id,)).fetchone()['dept_id']
    sql, params = ANN_SELECT + ' WHERE TRUE', {'now': now, 'dept': dept}
    if not user.can('announcement:create'):
        sql += ' AND (a.target_dept_id IS NULL OR a.target_dept_id = %(dept)s) AND (a.expires_at IS NULL OR a.expires_at > %(now)s)'
    return conn.execute(sql + ' ORDER BY a.is_pinned DESC, a.published_at DESC LIMIT 200', params).fetchall()


@router.post('/announcements', status_code=201, summary='สร้างประกาศและแจ้งเตือนพนักงานกลุ่มเป้าหมาย')
def create_announcement(body: AnnouncementIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                        user: CurrentUser = Depends(require_access('announcement:create', employee_only=True))):
    if body.expires_at is not None and (body.expires_at.tzinfo is None or body.expires_at <= now):
        raise HTTPException(422, 'expires_at ต้องระบุเขตเวลาและอยู่ในอนาคต')
    with map_db_errors(), conn.transaction():
        if body.target_dept_id and conn.execute("SELECT 1 FROM departments WHERE dept_id = %s AND is_active", (body.target_dept_id,)).fetchone() is None:
            raise HTTPException(422, 'ไม่พบแผนก')
        aid = conn.execute("""INSERT INTO announcements (title, body, target_dept_id, published_by_emp_id, expires_at, is_pinned)
                              VALUES (%s, %s, %s, %s, %s, %s) RETURNING announcement_id""",
                           (body.title, body.body, body.target_dept_id, user.emp_id, body.expires_at, body.is_pinned)).fetchone()['announcement_id']
        sent = conn.execute("""INSERT INTO notifications (user_id, notif_type, title, message, link_url)
                               SELECT u.user_id, 'ANNOUNCEMENT', %s, %s, '/app/communications'
                                 FROM users u JOIN employees e ON e.emp_id = u.emp_id
                                WHERE u.is_active AND u.user_id <> %s AND e.status = 'ACTIVE' AND (%s::int IS NULL OR e.dept_id = %s::int)""",
                            (f'ประกาศ: {body.title}'[:200], body.body[:500], user.user_id, body.target_dept_id, body.target_dept_id)).rowcount
        audit(conn, request, user, 'CREATE', 'announcements', aid, new={**body.model_dump(), 'notified': sent})
    return {**conn.execute(ANN_SELECT + ' WHERE a.announcement_id = %(id)s', {'now': now, 'id': aid}).fetchone(), 'notified': sent}


@router.get('/notifications', summary='การแจ้งเตือนของฉัน')
def my_notifications(unread_only: bool = False, limit: int = Query(default=100, ge=1, le=300), conn: psycopg.Connection = Depends(get_conn),
                     user: CurrentUser = Depends(require_access())):
    sql = "SELECT * FROM notifications WHERE user_id = %s" + (' AND NOT is_read' if unread_only else '')
    rows = conn.execute(sql + ' ORDER BY created_at DESC, notification_id DESC LIMIT %s', (user.user_id, limit)).fetchall()
    unread = conn.execute("SELECT count(*)::int AS n FROM notifications WHERE user_id = %s AND NOT is_read", (user.user_id,)).fetchone()['n']
    return {'notifications': rows, 'unread': unread}


@router.get('/notifications/unread-count', summary='จำนวนแจ้งเตือนที่ยังไม่อ่าน (ใช้แสดงบนแถบด้านบน)')
def unread_count(conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access())):
    return {'unread': conn.execute("SELECT count(*)::int AS n FROM notifications WHERE user_id = %s AND NOT is_read", (user.user_id,)).fetchone()['n']}


@router.post('/notifications/{notification_id}/read', summary='ทำเครื่องหมายอ่านแล้ว 1 รายการ')
def mark_read(notification_id: int, conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access())):
    with conn.transaction():
        row = conn.execute("""UPDATE notifications SET is_read = TRUE, read_at = COALESCE(read_at, now())
                               WHERE notification_id = %s AND user_id = %s RETURNING *""", (notification_id, user.user_id)).fetchone()
    if row is None:
        raise HTTPException(404, 'ไม่พบการแจ้งเตือน')
    return row


@router.post('/notifications/read-all', summary='อ่านทั้งหมด')
def mark_all(conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access())):
    with conn.transaction():
        n = conn.execute("UPDATE notifications SET is_read = TRUE, read_at = now() WHERE user_id = %s AND NOT is_read", (user.user_id,)).rowcount
    return {'marked': n, 'unread': 0}
