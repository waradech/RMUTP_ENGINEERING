"""Workflow อนุมัติกลาง (approval_requests / approval_actions) ใช้ร่วมทุกโมดูล

กติกา
- ผู้อนุมัติของแต่ละขั้นมาจาก approval_workflow_steps
    SUPERVISOR    = หัวหน้างาน (employees.supervisor_emp_id) ของผู้ส่งคำขอ
    ROLE          = ผู้ใช้ที่มี Role นั้น
    SPECIFIC_USER = ผู้ใช้ที่ระบุ
  ขั้น SUPERVISOR ที่ผู้ขอไม่มีหัวหน้างาน (เช่น CEO) จะถูกข้ามไปขั้นถัดไป
- SUPER_ADMIN ดำเนินการแทนได้ทุกขั้น (กันคำขอค้าง) แต่ทุกคนห้ามอนุมัติคำขอของตนเอง
- การกระทำ: APPROVE (ขั้นสุดท้าย = APPROVED) / REJECT (จบ) / RETURN (ส่งกลับแก้ไข ผู้ขอส่งใหม่ได้)
  ทุกการกระทำเพิ่มแถวใน approval_actions (append-only) อัปเดตสถานะเอกสารต้นทาง และบันทึก audit_logs ใน transaction เดียว
"""
from __future__ import annotations

from dataclasses import dataclass

import psycopg
from fastapi import HTTPException, Request

from .audit import audit
from .security import CurrentUser

ACTIONS = ('APPROVE', 'REJECT', 'RETURN')
FINAL_STATUS = {'APPROVE': 'APPROVED', 'REJECT': 'REJECTED', 'RETURN': 'RETURNED'}


@dataclass(frozen=True)
class Source:
    table: str
    pk: str
    pending: tuple[str, ...]          # สถานะเอกสารต้นทางระหว่างรออนุมัติ
    on: dict[str, str]                # ผลอนุมัติ -> สถานะใหม่ของเอกสารต้นทาง (ไม่มี = ไม่เปลี่ยน)
    label_sql: str                    # SQL สรุปเอกสารสำหรับแสดงในกล่องงาน (%s = entity_id)


SOURCES: dict[str, Source] = {
    'leave_requests': Source('leave_requests', 'leave_request_id', ('PENDING',),
                             {'APPROVED': 'APPROVED', 'REJECTED': 'REJECTED', 'RETURNED': 'DRAFT', 'CANCELLED': 'CANCELLED'},
                             """SELECT 'ใบลา #' || r.leave_request_id || ' ' || t.name_th || ' ' || to_char(r.start_date, 'YYYY-MM-DD')
                                       || CASE WHEN r.end_date <> r.start_date THEN ' ถึง ' || to_char(r.end_date, 'YYYY-MM-DD') ELSE '' END
                                       || ' (' || trim(to_char(r.days, 'FM990.0')) || ' วัน)' AS title, NULL::bigint AS amount
                                  FROM leave_requests r JOIN leave_types t USING (leave_type_id) WHERE r.leave_request_id = %s::bigint"""),
    'purchase_requisitions': Source('purchase_requisitions', 'pr_id', ('PENDING',),
                                    {'APPROVED': 'APPROVED', 'REJECTED': 'REJECTED', 'RETURNED': 'DRAFT', 'CANCELLED': 'CANCELLED'},
                                    """SELECT 'ใบขอซื้อ ' || pr_no || COALESCE(' · ' || note, '') AS title,
                                              (SELECT sum(round(quantity * est_unit_price))::bigint FROM purchase_requisition_items i WHERE i.pr_id = p.pr_id) AS amount
                                         FROM purchase_requisitions p WHERE pr_id = %s::bigint"""),
    'purchase_orders': Source('purchase_orders', 'po_id', ('DRAFT',),
                              {'APPROVED': 'APPROVED', 'REJECTED': 'CANCELLED', 'RETURNED': 'DRAFT', 'CANCELLED': 'CANCELLED'},
                              """SELECT 'ใบสั่งซื้อ ' || po_no AS title,
                                        (SELECT sum(round(quantity * unit_price))::bigint FROM purchase_order_items i WHERE i.po_id = p.po_id) AS amount
                                   FROM purchase_orders p WHERE po_id = %s::bigint"""),
    'documents': Source('documents', 'document_id', ('PENDING',),
                        {'APPROVED': 'APPROVED', 'REJECTED': 'REJECTED', 'RETURNED': 'RETURNED', 'CANCELLED': 'DRAFT'},
                        "SELECT 'เอกสาร ' || document_no || ' ' || title AS title, NULL::bigint AS amount FROM documents WHERE document_id = %s::bigint"),
    'expenses': Source('expenses', 'expense_id', ('SUBMITTED',),
                       {'APPROVED': 'APPROVED', 'REJECTED': 'REJECTED', 'RETURNED': 'DRAFT', 'CANCELLED': 'DRAFT'},
                       "SELECT 'ค่าใช้จ่าย ' || expense_no || COALESCE(' · ' || description, '') AS title, amount FROM expenses WHERE expense_id = %s::bigint"),
    'quotations': Source('quotations', 'quotation_id', ('DRAFT',),
                         {'APPROVED': 'SENT', 'REJECTED': 'REJECTED', 'RETURNED': 'DRAFT', 'CANCELLED': 'DRAFT'},
                         """SELECT 'ใบเสนอราคา ' || quotation_no AS title,
                                   (SELECT sum(round(quantity * unit_price))::bigint FROM quotation_items i WHERE i.quotation_id = q.quotation_id) AS amount
                              FROM quotations q WHERE quotation_id = %s::bigint"""),
    # payment_vouchers ไม่มีคอลัมน์สถานะ: ผลอนุมัติอยู่ที่ approval_requests อย่างเดียว
    'payment_vouchers': Source('payment_vouchers', 'voucher_id', (), {},
                               "SELECT 'ใบสำคัญจ่าย ' || voucher_no AS title, amount FROM payment_vouchers WHERE voucher_id = %s::bigint"),
}

REQUEST_SELECT = """
SELECT ar.approval_request_id, ar.workflow_id, w.workflow_code, w.workflow_name, ar.entity_type, ar.entity_id,
       ar.requested_by_user_id, ru.username AS requester_username, ru.emp_id AS requester_emp_id,
       COALESCE(re.full_name, ru.username) AS requester_name, re.supervisor_emp_id AS requester_supervisor_emp_id,
       ar.current_step_order, ar.status, ar.note, ar.submitted_at, ar.completed_at,
       s.step_name AS current_step_name, s.approver_type AS current_approver_type, s.approver_role_id AS current_approver_role_id,
       s.approver_user_id AS current_approver_user_id, ro.role_code AS current_approver_role,
       (SELECT count(*) FROM approval_workflow_steps x WHERE x.workflow_id = ar.workflow_id)::int AS total_steps
  FROM approval_requests ar
  JOIN approval_workflows w ON w.workflow_id = ar.workflow_id
  JOIN users ru ON ru.user_id = ar.requested_by_user_id
  LEFT JOIN employees re ON re.emp_id = ru.emp_id
  LEFT JOIN approval_workflow_steps s ON s.workflow_id = ar.workflow_id AND s.step_order = ar.current_step_order
  LEFT JOIN roles ro ON ro.role_id = s.approver_role_id"""

# ผู้ใช้ %(uid)s (emp %(emp)s) เป็นผู้อนุมัติของขั้นปัจจุบันหรือไม่ (ไม่รวมคำขอของตนเอง)
ELIGIBLE_SQL = """
ar.status = 'PENDING' AND ar.requested_by_user_id <> %(uid)s AND (
     %(is_super)s
  OR (s.approver_type = 'SUPERVISOR' AND re.supervisor_emp_id IS NOT NULL AND re.supervisor_emp_id = %(emp)s)
  OR (s.approver_type = 'ROLE' AND EXISTS (SELECT 1 FROM user_roles ur WHERE ur.user_id = %(uid)s AND ur.role_id = s.approver_role_id))
  OR (s.approver_type = 'SPECIFIC_USER' AND s.approver_user_id = %(uid)s))"""


def eligible_params(user: CurrentUser) -> dict:
    return {'uid': user.user_id, 'emp': user.emp_id, 'is_super': 'SUPER_ADMIN' in user.roles}


def entity_label(conn: psycopg.Connection, entity_type: str, entity_id: str) -> dict:
    src = SOURCES.get(entity_type)
    row = conn.execute(src.label_sql, (entity_id,)).fetchone() if src and entity_id.isdigit() else None
    return row or {'title': f'{entity_type} #{entity_id}', 'amount': None}


def _applicable_step(conn: psycopg.Connection, workflow_id: int, requester_has_supervisor: bool, after: int = 0) -> int | None:
    """ขั้นถัดไปที่มีผู้อนุมัติได้จริง (ข้ามขั้น SUPERVISOR เมื่อผู้ขอไม่มีหัวหน้างาน) None = ไม่มีขั้นเหลือ"""
    for s in conn.execute("SELECT step_order, approver_type FROM approval_workflow_steps WHERE workflow_id = %s AND step_order > %s ORDER BY step_order",
                          (workflow_id, after)).fetchall():
        if s['approver_type'] != 'SUPERVISOR' or requester_has_supervisor:
            return s['step_order']
    return None


def _requester_has_supervisor(conn: psycopg.Connection, user_id: int) -> bool:
    row = conn.execute("SELECT e.supervisor_emp_id FROM users u LEFT JOIN employees e ON e.emp_id = u.emp_id WHERE u.user_id = %s",
                       (user_id,)).fetchone()
    return bool(row and row['supervisor_emp_id'])


def approver_user_ids(conn: psycopg.Connection, request_id: int) -> list[int]:
    """ผู้ใช้ที่อนุมัติขั้นปัจจุบันได้ (ใช้ส่งแจ้งเตือน ไม่รวม SUPER_ADMIN ที่ทำแทนได้)"""
    rows = conn.execute(
        """SELECT DISTINCT u.user_id FROM approval_requests ar
             JOIN approval_workflow_steps s ON s.workflow_id = ar.workflow_id AND s.step_order = ar.current_step_order
             JOIN users ru ON ru.user_id = ar.requested_by_user_id
             LEFT JOIN employees re ON re.emp_id = ru.emp_id
             JOIN users u ON u.is_active AND u.user_id <> ar.requested_by_user_id AND (
                  (s.approver_type = 'SUPERVISOR' AND u.emp_id = re.supervisor_emp_id)
               OR (s.approver_type = 'ROLE' AND EXISTS (SELECT 1 FROM user_roles ur WHERE ur.user_id = u.user_id AND ur.role_id = s.approver_role_id))
               OR (s.approver_type = 'SPECIFIC_USER' AND u.user_id = s.approver_user_id))
            WHERE ar.approval_request_id = %s AND ar.status = 'PENDING'""", (request_id,)).fetchall()
    return [r['user_id'] for r in rows]


def notify(conn: psycopg.Connection, user_ids: list[int], title: str, message: str, request_id: int) -> None:
    for uid in user_ids:
        conn.execute("""INSERT INTO notifications (user_id, notif_type, title, message, link_url)
                        VALUES (%s, 'APPROVAL', %s, %s, %s)""", (uid, title[:200], message[:500], f'/app/approvals?request={request_id}'))


def _notify_approvers(conn: psycopg.Connection, request_id: int, label: str) -> None:
    notify(conn, approver_user_ids(conn, request_id), 'มีคำขอรออนุมัติ', label, request_id)


def submit(conn: psycopg.Connection, request: Request, user: CurrentUser, workflow_code: str, entity_type: str, entity_id: int | str,
           note: str | None = None, existing_request_id: int | None = None) -> int:
    """ส่งคำขอใหม่ หรือส่งใหม่หลังถูกส่งกลับแก้ไข (existing_request_id ที่สถานะ RETURNED) ต้องเรียกภายใน transaction"""
    wf = conn.execute("SELECT workflow_id FROM approval_workflows WHERE workflow_code = %s AND is_active", (workflow_code,)).fetchone()
    if wf is None:
        raise HTTPException(409, f'ยังไม่ได้ตั้งค่า Workflow {workflow_code}')
    step = _applicable_step(conn, wf['workflow_id'], _requester_has_supervisor(conn, user.user_id))
    if step is None:
        raise HTTPException(409, f'Workflow {workflow_code} ไม่มีขั้นผู้อนุมัติที่ใช้ได้')
    if existing_request_id is not None:
        old = conn.execute("SELECT status FROM approval_requests WHERE approval_request_id = %s FOR UPDATE", (existing_request_id,)).fetchone()
        if old is None or old['status'] != 'RETURNED':
            raise HTTPException(409, 'ส่งใหม่ได้เฉพาะคำขอที่ถูกส่งกลับแก้ไข')
        conn.execute("""UPDATE approval_requests SET status = 'PENDING', current_step_order = %s, completed_at = NULL,
                               submitted_at = now(), note = COALESCE(%s, note) WHERE approval_request_id = %s""",
                     (step, note, existing_request_id))
        rid = existing_request_id
        comment = 'ส่งคำขอใหม่หลังแก้ไข'
    else:
        rid = conn.execute("""INSERT INTO approval_requests (workflow_id, entity_type, entity_id, requested_by_user_id, current_step_order, note)
                              VALUES (%s, %s, %s, %s, %s, %s) RETURNING approval_request_id""",
                           (wf['workflow_id'], entity_type, str(entity_id), user.user_id, step, note)).fetchone()['approval_request_id']
        comment = 'ส่งคำขอ'
    conn.execute("INSERT INTO approval_actions (approval_request_id, step_order, action, acted_by_user_id, comment) VALUES (%s, %s, 'SUBMIT', %s, %s)",
                 (rid, step, user.user_id, comment))
    audit(conn, request, user, 'SUBMIT', 'approval_requests', rid, new={'workflow': workflow_code, 'entity_type': entity_type,
                                                                        'entity_id': str(entity_id), 'step': step})
    _notify_approvers(conn, rid, entity_label(conn, entity_type, str(entity_id))['title'])
    return rid


def cancel(conn: psycopg.Connection, request: Request, user: CurrentUser, request_id: int, comment: str | None = None) -> None:
    """ผู้ขอยกเลิกคำขอที่ยังรออนุมัติ/ถูกส่งกลับ (เอกสารต้นทางเปลี่ยนสถานะโดยผู้เรียก) ต้องเรียกภายใน transaction"""
    row = conn.execute("SELECT status, current_step_order, requested_by_user_id FROM approval_requests WHERE approval_request_id = %s FOR UPDATE",
                       (request_id,)).fetchone()
    if row is None or row['requested_by_user_id'] != user.user_id:
        raise HTTPException(403, 'ยกเลิกได้เฉพาะคำขอของตนเอง')
    if row['status'] not in ('PENDING', 'RETURNED'):
        raise HTTPException(409, f'คำขอนี้สิ้นสุดแล้ว ({row["status"]}) ยกเลิกไม่ได้')
    conn.execute("UPDATE approval_requests SET status = 'CANCELLED', completed_at = now() WHERE approval_request_id = %s", (request_id,))
    conn.execute("INSERT INTO approval_actions (approval_request_id, step_order, action, acted_by_user_id, comment) VALUES (%s, %s, 'CANCEL', %s, %s)",
                 (request_id, row['current_step_order'], user.user_id, comment or 'ผู้ขอยกเลิกคำขอ'))
    audit(conn, request, user, 'CANCEL', 'approval_requests', request_id, old={'status': row['status']}, new={'status': 'CANCELLED'})


def fetch_request(conn: psycopg.Connection, request_id: int, lock: bool = False) -> dict | None:
    if lock:
        if conn.execute("SELECT 1 FROM approval_requests WHERE approval_request_id = %s FOR UPDATE", (request_id,)).fetchone() is None:
            return None
    return conn.execute(REQUEST_SELECT + ' WHERE ar.approval_request_id = %(id)s', {'id': request_id}).fetchone()


def can_act(conn: psycopg.Connection, user: CurrentUser, request_id: int) -> bool:
    row = conn.execute(REQUEST_SELECT + ' WHERE ar.approval_request_id = %(id)s AND ' + ELIGIBLE_SQL,
                       {'id': request_id, **eligible_params(user)}).fetchone()
    return row is not None


def act(conn: psycopg.Connection, request: Request, user: CurrentUser, request_id: int, action: str, comment: str | None,
        before_final=None, after_final=None) -> dict:
    """อนุมัติ / ไม่อนุมัติ / ส่งกลับแก้ไข ต้องเรียกภายใน transaction
    before_final(conn, req) เรียกก่อนเปลี่ยนเอกสารต้นทางเป็นอนุมัติ (เช่น ตรวจวันลาคงเหลือซ้ำ)
    after_final(conn, request, user, req, outcome) เรียกหลังได้ผลสุดท้าย APPROVED/REJECTED/RETURNED (เช่น ลงบัญชีใบสำคัญจ่าย)"""
    if action not in ACTIONS:
        raise HTTPException(422, 'action ต้องเป็น APPROVE, REJECT หรือ RETURN')
    req = fetch_request(conn, request_id, lock=True)
    if req is None:
        raise HTTPException(404, 'ไม่พบคำขออนุมัติ')
    if req['status'] != 'PENDING':
        raise HTTPException(409, f'คำขอนี้ไม่ได้รออนุมัติแล้ว (สถานะ {req["status"]})')
    if req['requested_by_user_id'] == user.user_id:
        raise HTTPException(403, 'ห้ามอนุมัติคำขอของตนเอง')
    if not can_act(conn, user, request_id):
        raise HTTPException(403, f'บัญชีนี้ไม่ใช่ผู้อนุมัติของขั้นที่ {req["current_step_order"]} ({req["current_step_name"]})')
    if action in ('REJECT', 'RETURN') and not (comment or '').strip():
        raise HTTPException(422, 'กรุณาระบุเหตุผลเมื่อไม่อนุมัติหรือส่งกลับแก้ไข')

    step = req['current_step_order']
    conn.execute("INSERT INTO approval_actions (approval_request_id, step_order, action, acted_by_user_id, comment) VALUES (%s, %s, %s, %s, %s)",
                 (request_id, step, action, user.user_id, (comment or '').strip() or ('อนุมัติ' if action == 'APPROVE' else None)))
    next_step = None
    if action == 'APPROVE':
        next_step = _applicable_step(conn, req['workflow_id'], bool(req['requester_supervisor_emp_id']), after=step)
    if next_step is not None:
        new_status = 'PENDING'
        conn.execute("UPDATE approval_requests SET current_step_order = %s WHERE approval_request_id = %s", (next_step, request_id))
    else:
        new_status = FINAL_STATUS[action]
        if new_status == 'APPROVED' and before_final is not None:
            before_final(conn, req)
        conn.execute("UPDATE approval_requests SET status = %s, completed_at = CASE WHEN %s = 'RETURNED' THEN NULL ELSE now() END "
                     "WHERE approval_request_id = %s", (new_status, new_status, request_id))
        apply_source_status(conn, request, user, req, new_status)
        if after_final is not None:
            after_final(conn, request, user, req, new_status)
    audit(conn, request, user, action, 'approval_requests', request_id,
          old={'status': 'PENDING', 'step': step}, new={'status': new_status, 'step': next_step or step, 'comment': comment})

    label = entity_label(conn, req['entity_type'], req['entity_id'])['title']
    if next_step is not None:
        _notify_approvers(conn, request_id, label)
    else:
        text = {'APPROVED': 'อนุมัติแล้ว', 'REJECTED': 'ไม่อนุมัติ', 'RETURNED': 'ส่งกลับแก้ไข'}[new_status]
        notify(conn, [req['requested_by_user_id']], f'คำขอของคุณ{text}', f'{label}' + (f' · {comment}' if comment else ''), request_id)
    return fetch_request(conn, request_id)


def apply_source_status(conn: psycopg.Connection, request: Request, user: CurrentUser, req: dict, outcome: str) -> None:
    """อัปเดตสถานะเอกสารต้นทางตามผลอนุมัติ (เฉพาะเอกสารที่ยังอยู่ในสถานะรออนุมัติ และผูกกับคำขอนี้)"""
    src = SOURCES[req['entity_type']]
    new = src.on.get(outcome)
    if new is None:
        return
    extra = ''
    if req['entity_type'] == 'purchase_orders' and outcome == 'APPROVED':
        extra = ', approver_emp_id = %(approver)s, approved_at = now()'
    row = conn.execute(
        f"""UPDATE {src.table} SET status = %(new)s{extra}
             WHERE {src.pk} = %(id)s::bigint AND approval_request_id = %(rid)s AND status = ANY(%(pending)s)
         RETURNING status""",                                  # ชื่อตาราง/คอลัมน์มาจาก SOURCES (ค่าคงที่) ไม่ใช่จากผู้ใช้
        {'new': new, 'id': req['entity_id'], 'rid': req['approval_request_id'], 'pending': list(src.pending), 'approver': user.emp_id}).fetchone()
    if row is None:
        raise HTTPException(409, f'เอกสารต้นทาง {src.table} #{req["entity_id"]} ไม่ได้อยู่ในสถานะรออนุมัติ')
    audit(conn, request, user, 'UPDATE', src.table, req['entity_id'], old={'status': list(src.pending)}, new={'status': new, 'approval': outcome})
