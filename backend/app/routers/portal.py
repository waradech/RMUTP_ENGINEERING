"""Customer Portal: บัญชีลูกค้าเห็นเฉพาะข้อมูลของบริษัทตนเอง (users.customer_id)

- ทุก query กรองด้วย customer_id ของบัญชีที่ล็อกอิน ไม่รับ customer_id จากผู้ใช้ ข้อมูลของลูกค้ารายอื่นตอบ 404 (ไม่บอกว่ามีอยู่)
- บัญชีพนักงานเรียก API นี้ไม่ได้ (403) และบัญชีลูกค้าเรียก API ภายในไม่ได้ (ไม่มีสิทธิ์ภายใน)
- ใบเสนอราคา: เห็นเฉพาะที่ส่งให้ลูกค้าแล้ว (SENT ขึ้นไป) ไม่เห็นร่างหรือข้อมูลอนุมัติภายใน; ตอบรับ/ปฏิเสธได้เมื่อยังไม่หมดอายุ
- Ticket: เปิด/ติดตาม/ตอบกลับ/ยืนยันปิด ของบริษัทตนเอง ไม่เห็นบันทึกภายในของทีมซัพพอร์ต
สิทธิ์: portal:view ดู / portal:create ส่งคำร้อง ตอบใบเสนอราคา ตอบกลับตั๋ว
"""
from __future__ import annotations

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

from ..audit import audit
from ..clock import get_now
from ..db import get_conn
from ..errors import map_db_errors
from ..money import percent_of
from ..schemas import Strict
from ..security import CurrentUser, require_access
from . import helpdesk
from .crm import line_total
from ..ledger import vat_rate

router = APIRouter(tags=['customer-portal'])
CUSTOMER_QUOTE_STATUSES = ('SENT', 'ACCEPTED', 'REJECTED', 'EXPIRED')


class RespondIn(Strict):
    decision: str = Field(pattern='^(ACCEPTED|REJECTED)$')
    note: str | None = Field(default=None, max_length=500)


class PortalTicketIn(Strict):
    subject: str = Field(min_length=1, max_length=250)
    description: str = Field(min_length=1, max_length=8000)
    priority: str = Field(default='MEDIUM', pattern='^(LOW|MEDIUM|HIGH|URGENT)$')
    project_id: str | None = Field(default=None, pattern=r'^P[0-9]{3,6}$')


class PortalCommentIn(Strict):
    comment_text: str = Field(min_length=1, max_length=8000)


def customer_of(user: CurrentUser) -> int:
    if not user.customer_id:
        raise HTTPException(403, 'ใช้ได้เฉพาะบัญชีลูกค้า (Customer Portal)')
    return user.customer_id


def portal_user(perm: str = 'portal:view'):
    dep = require_access(perm)

    def dependency(user: CurrentUser = Depends(dep)) -> CurrentUser:
        customer_of(user)
        return user
    dependency.__name__ = f'portal_{perm.replace(":", "_")}'
    return dependency


@router.get('/portal/summary', summary='ภาพรวมบริษัทของฉัน')
def summary(conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now), user: CurrentUser = Depends(portal_user())):
    cid = user.customer_id
    c = conn.execute("SELECT customer_code, company_name, industry, address, phone, email, status FROM customers WHERE customer_id = %s", (cid,)).fetchone()
    stats = conn.execute("""SELECT
        (SELECT count(*) FROM projects WHERE customer_id = %(c)s AND deleted_at IS NULL)::int AS projects,
        (SELECT count(*) FROM projects WHERE customer_id = %(c)s AND deleted_at IS NULL AND status = 'ACTIVE')::int AS active_projects,
        (SELECT count(*) FROM quotations WHERE customer_id = %(c)s AND status = 'SENT')::int AS quotations_waiting,
        (SELECT count(*) FROM contracts WHERE customer_id = %(c)s AND status = 'ACTIVE')::int AS active_contracts,
        (SELECT COALESCE(sum(v.outstanding_amount), 0) FROM v_ar_balance v WHERE v.customer_id = %(c)s)::bigint AS outstanding,
        (SELECT count(*) FROM v_ar_balance v JOIN invoices i USING (invoice_id) WHERE v.customer_id = %(c)s AND v.outstanding_amount > 0 AND i.due_date < %(t)s)::int AS overdue,
        (SELECT count(*) FROM support_tickets WHERE customer_id = %(c)s AND deleted_at IS NULL AND status NOT IN ('RESOLVED','CLOSED'))::int AS open_tickets""",
                         {'c': cid, 't': now.date()}).fetchone()
    return {'company': c, **stats}


@router.get('/portal/projects', summary='โครงการของบริษัทฉัน พร้อม Milestone และความคืบหน้า')
def projects(conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(portal_user())):
    rows = conn.execute("""SELECT p.project_id, p.project_name, p.status, p.progress_pct, p.start_date, p.end_date, p.project_value, e.full_name AS manager_name
                             FROM projects p LEFT JOIN employees e ON e.emp_id = p.manager_emp_id
                            WHERE p.customer_id = %s AND p.deleted_at IS NULL ORDER BY p.start_date DESC NULLS LAST, p.project_id""", (user.customer_id,)).fetchall()
    for p in rows:
        p['milestones'] = conn.execute("SELECT milestone_name, due_date, completed_date, status FROM milestones WHERE project_id = %s ORDER BY due_date",
                                       (p['project_id'],)).fetchall()
    return rows


QUOTE_SELECT = """SELECT q.quotation_id, q.quotation_no, q.issue_date, q.valid_until, q.status, q.customer_id
                    FROM quotations q WHERE q.customer_id = %(c)s AND q.status = ANY(%(st)s)"""


def _quote(conn: psycopg.Connection, q: dict) -> dict:
    items = conn.execute("SELECT description, quantity, unit_price FROM quotation_items WHERE quotation_id = %s ORDER BY quotation_item_id",
                         (q['quotation_id'],)).fetchall()
    for i in items:
        i['line_total'] = line_total(i['quantity'], i['unit_price'])
    q['items'] = items
    q['subtotal'] = sum(i['line_total'] for i in items)
    q['vat_amount'] = percent_of(q['subtotal'], vat_rate(conn))
    q['total_amount'] = q['subtotal'] + q['vat_amount']
    q.pop('customer_id', None)
    return q


@router.get('/portal/quotations', summary='ใบเสนอราคาที่ส่งถึงบริษัทฉัน')
def quotations(conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now), user: CurrentUser = Depends(portal_user())):
    rows = conn.execute(QUOTE_SELECT + ' ORDER BY q.issue_date DESC', {'c': user.customer_id, 'st': list(CUSTOMER_QUOTE_STATUSES)}).fetchall()
    out = []
    for q in rows:
        q = _quote(conn, q)
        q['can_respond'] = q['status'] == 'SENT' and (q['valid_until'] is None or q['valid_until'] >= now.date())
        out.append(q)
    return out


@router.post('/portal/quotations/{quotation_id}/respond', summary='ยอมรับ / ปฏิเสธใบเสนอราคา')
def respond(quotation_id: int, body: RespondIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
            user: CurrentUser = Depends(portal_user('portal:create'))):
    with map_db_errors(), conn.transaction():
        q = conn.execute("SELECT * FROM quotations WHERE quotation_id = %s AND customer_id = %s FOR UPDATE", (quotation_id, user.customer_id)).fetchone()
        if q is None or q['status'] not in CUSTOMER_QUOTE_STATUSES:
            raise HTTPException(404, 'ไม่พบใบเสนอราคา')
        if q['status'] != 'SENT':
            raise HTTPException(409, f'ใบเสนอราคานี้ตอบไปแล้ว ({q["status"]})')
        if q['valid_until'] is not None and q['valid_until'] < now.date():
            conn.execute("UPDATE quotations SET status = 'EXPIRED' WHERE quotation_id = %s", (quotation_id,))
            audit(conn, request, user, 'EXPIRE', 'quotations', q['quotation_no'], old={'status': 'SENT'}, new={'status': 'EXPIRED'})
            raise_after = True
        else:
            raise_after = False
            conn.execute("UPDATE quotations SET status = %s WHERE quotation_id = %s", (body.decision, quotation_id))
            if body.decision == 'ACCEPTED' and q['opportunity_id']:
                conn.execute("UPDATE opportunities SET stage = 'WON', probability_pct = 100 WHERE opportunity_id = %s AND stage NOT IN ('WON','LOST')",
                             (q['opportunity_id'],))
            seller = conn.execute("SELECT user_id FROM users WHERE emp_id = %s AND is_active", (q['created_by_emp_id'],)).fetchone() if q['created_by_emp_id'] else None
            if seller:
                conn.execute("""INSERT INTO notifications (user_id, notif_type, title, message, link_url) VALUES (%s, 'SYSTEM', %s, %s, '/app/crm')""",
                             (seller['user_id'], f'ลูกค้า{"ยอมรับ" if body.decision == "ACCEPTED" else "ปฏิเสธ"}ใบเสนอราคา {q["quotation_no"]}', body.note or ''))
            audit(conn, request, user, 'CUSTOMER_' + body.decision, 'quotations', q['quotation_no'], old={'status': 'SENT'},
                  new={'status': body.decision, 'note': body.note})
    if raise_after:
        raise HTTPException(409, 'ใบเสนอราคาหมดอายุแล้ว (ระบบเปลี่ยนสถานะเป็น EXPIRED) กรุณาติดต่อฝ่ายขายเพื่อออกใบใหม่')
    return _quote(conn, conn.execute(QUOTE_SELECT + ' AND q.quotation_id = %(id)s', {'c': user.customer_id, 'st': list(CUSTOMER_QUOTE_STATUSES), 'id': quotation_id}).fetchone())


@router.get('/portal/contracts', summary='สัญญาของบริษัทฉัน')
def contracts(conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(portal_user())):
    return conn.execute("""SELECT k.contract_no, k.start_date, k.end_date, k.contract_value, k.status, p.project_id, p.project_name
                             FROM contracts k LEFT JOIN projects p ON p.project_id = k.project_id
                            WHERE k.customer_id = %s AND k.status <> 'DRAFT' ORDER BY k.start_date DESC""", (user.customer_id,)).fetchall()


@router.get('/portal/invoices', summary='ใบแจ้งหนี้และใบเสร็จของบริษัทฉัน')
def invoices(conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now), user: CurrentUser = Depends(portal_user())):
    inv = conn.execute("""SELECT i.invoice_id, i.invoice_no, i.issue_date, i.due_date, i.description, i.subtotal, i.vat_amount, i.total_amount, i.status,
                                 i.project_id, v.received_amount::bigint AS received_amount, v.outstanding_amount::bigint AS outstanding_amount,
                                 (v.outstanding_amount > 0 AND i.due_date < %(t)s) AS is_overdue
                            FROM invoices i LEFT JOIN v_ar_balance v ON v.invoice_id = i.invoice_id
                           WHERE i.customer_id = %(c)s AND i.status NOT IN ('DRAFT') ORDER BY i.issue_date DESC""", {'c': user.customer_id, 't': now.date()}).fetchall()
    rc = conn.execute("""SELECT r.receipt_no, r.received_date, r.amount, r.method, i.invoice_no FROM receipts r LEFT JOIN invoices i ON i.invoice_id = r.invoice_id
                          WHERE r.customer_id = %s ORDER BY r.received_date DESC""", (user.customer_id,)).fetchall()
    return {'invoices': inv, 'receipts': rc, 'outstanding': sum(i['outstanding_amount'] or 0 for i in inv)}


def _own_ticket(conn: psycopg.Connection, user: CurrentUser, tid: int) -> None:
    if conn.execute("SELECT 1 FROM support_tickets WHERE ticket_id = %s AND customer_id = %s AND deleted_at IS NULL",
                    (tid, user.customer_id)).fetchone() is None:
        raise HTTPException(404, 'ไม่พบตั๋ว')


def _public(t: dict) -> dict:
    for k in ('assignee_emp_id', 'reporter_username'):
        t.pop(k, None)
    return t


@router.get('/portal/tickets', summary='คำร้อง/ตั๋วของบริษัทฉัน')
def tickets(conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(portal_user())):
    rows = conn.execute(helpdesk.TICKET_SELECT + ' AND t.customer_id = %s ORDER BY t.opened_at DESC', (user.customer_id,)).fetchall()
    return [_public(r) for r in rows]


@router.get('/portal/tickets/{ticket_id}', summary='ตั๋ว 1 รายการ (ไม่รวมบันทึกภายใน)')
def ticket(ticket_id: int, conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(portal_user())):
    _own_ticket(conn, user, ticket_id)
    return _public(helpdesk.ticket_detail(conn, ticket_id, show_internal=False))


@router.post('/portal/tickets', status_code=201, summary='ส่งคำร้อง / เปิด Support Ticket')
def open_ticket(body: PortalTicketIn, request: Request, conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(portal_user('portal:create'))):
    with map_db_errors(), conn.transaction():
        tid = helpdesk.create_ticket(conn, request, user, helpdesk.TicketIn(subject=body.subject, description=body.description, priority=body.priority,
                                                                            project_id=body.project_id, ticket_type='REQUEST'),
                                     customer_id=user.customer_id)
    return _public(helpdesk.ticket_detail(conn, tid, show_internal=False))


@router.post('/portal/tickets/{ticket_id}/comments', status_code=201, summary='ตอบกลับตั๋ว')
def comment(ticket_id: int, body: PortalCommentIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
            user: CurrentUser = Depends(portal_user('portal:create'))):
    with map_db_errors(), conn.transaction():
        _own_ticket(conn, user, ticket_id)
        helpdesk.add_comment(conn, request, user, ticket_id, helpdesk.CommentIn(comment_text=body.comment_text), now, staff=False)
    return _public(helpdesk.ticket_detail(conn, ticket_id, show_internal=False))


@router.post('/portal/tickets/{ticket_id}/close', summary='ยืนยันปิดตั๋วที่แก้ไขเสร็จแล้ว')
def close(ticket_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(portal_user('portal:create'))):
    with map_db_errors(), conn.transaction():
        _own_ticket(conn, user, ticket_id)
        t = conn.execute("SELECT ticket_no, status FROM support_tickets WHERE ticket_id = %s FOR UPDATE", (ticket_id,)).fetchone()
        if t['status'] != 'RESOLVED':
            raise HTTPException(409, 'ปิดได้เฉพาะตั๋วที่แก้ไขเสร็จแล้ว (RESOLVED)')
        conn.execute("UPDATE support_tickets SET status = 'CLOSED', closed_at = now() WHERE ticket_id = %s", (ticket_id,))
        conn.execute("INSERT INTO ticket_comments (ticket_id, author_user_id, comment_text, status_change_to) VALUES (%s, %s, 'ลูกค้ายืนยันปิดตั๋ว', 'CLOSED')",
                     (ticket_id, user.user_id))
        audit(conn, request, user, 'CLOSE', 'support_tickets', t['ticket_no'], old={'status': 'RESOLVED'}, new={'status': 'CLOSED'})
    return _public(helpdesk.ticket_detail(conn, ticket_id, show_internal=False))
