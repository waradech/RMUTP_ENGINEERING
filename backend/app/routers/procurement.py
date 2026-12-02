"""จัดซื้อ: ใบขอซื้อ (PR) -> ใบสั่งซื้อ (PO) -> ใบรับสินค้า (GR, รับบางส่วนได้) เชื่อมคลังสินค้าและ Workflow กลาง

สิทธิ์ (seed.sql)
- procurement:create  ยื่นใบขอซื้อ (ผู้ไม่มี procurement:view เห็นเฉพาะใบของตนเอง)
- procurement:view    ดูทุกใบ
- procurement:update  ออก/แก้ไข/ส่ง/ยกเลิกใบสั่งซื้อ (ฝ่ายจัดซื้อ)
- inventory:create    บันทึกรับสินค้าเข้าคลัง (ฝ่ายคลัง)
Workflow: PURCHASE_REQ (หัวหน้างาน -> ฝ่ายจัดซื้อ) อนุมัติแล้ว PR = APPROVED / PURCHASE_ORDER (ผู้จัดการการเงิน) อนุมัติแล้ว PO = APPROVED
ยอดเงิน: แต่ละบรรทัด = ปัด(จำนวน x ราคา) ด้วย ROUND_HALF_UP แล้วรวม (ตรงกับยอดที่แสดงในกล่องงานอนุมัติ)
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, model_validator

from .. import ledger, stock, workflow
from ..audit import audit
from ..clock import get_now
from ..db import get_conn
from ..errors import map_db_errors
from ..money import to_baht
from ..schemas import Strict
from ..security import CurrentUser, require_access

router = APIRouter(tags=['procurement'])


class LineIn(Strict):
    item_id: int | None = Field(default=None, gt=0, description='สินค้าในทะเบียน (ไม่ระบุ = บริการ/สินค้านอกทะเบียน)')
    description: str = Field(min_length=1, max_length=300)
    quantity: Decimal = Field(gt=0, le=Decimal('9999999999.99'), decimal_places=2)
    unit_price: Decimal | None = Field(default=None, ge=0, le=Decimal('999999999999'), description='ไม่ระบุ = ราคาทุนจากทะเบียนสินค้า')


class PRIn(Strict):
    request_date: date
    dept_id: int | None = Field(default=None, gt=0)
    project_id: str | None = Field(default=None, pattern=r'^P[0-9]{3,6}$')
    note: str | None = Field(default=None, max_length=500)
    items: list[LineIn] = Field(min_length=1, max_length=50)


class POIn(Strict):
    supplier_id: int = Field(gt=0)
    pr_id: int | None = Field(default=None, gt=0)
    order_date: date
    expected_date: date | None = None
    items: list[LineIn] | None = Field(default=None, max_length=50, description='ไม่ระบุเมื่ออ้าง PR = คัดลอกรายการจากใบขอซื้อ')

    @model_validator(mode='after')
    def dates(self):
        if self.expected_date and self.expected_date < self.order_date:
            raise ValueError('expected_date ต้องไม่ก่อน order_date')
        return self


class GRLine(Strict):
    po_item_id: int = Field(gt=0)
    quantity_received: Decimal = Field(gt=0, le=Decimal('9999999999.99'), decimal_places=2)


class GRIn(Strict):
    warehouse_id: int = Field(gt=0)
    received_date: date
    note: str | None = Field(default=None, max_length=300)
    lines: list[GRLine] = Field(min_length=1, max_length=50)


def line_total(qty, price) -> int:
    return to_baht(Decimal(qty) * Decimal(price))


def _prepare(conn: psycopg.Connection, items: list[LineIn]) -> list[dict]:
    out = []
    for n, it in enumerate(items, 1):
        price = it.unit_price
        if it.item_id is not None:
            row = conn.execute("SELECT unit_cost FROM inventory_items WHERE item_id = %s AND is_active AND deleted_at IS NULL", (it.item_id,)).fetchone()
            if row is None:
                raise HTTPException(422, f'บรรทัดที่ {n}: ไม่พบสินค้า item_id = {it.item_id}')
            price = row['unit_cost'] if price is None else price
        if price is None:
            raise HTTPException(422, f'บรรทัดที่ {n}: ต้องระบุราคาต่อหน่วยสำหรับบริการ/สินค้านอกทะเบียน')
        out.append({'item_id': it.item_id, 'description': it.description, 'quantity': it.quantity, 'price': to_baht(price)})
    return out


# ---------------- catalog / suppliers ----------------
@router.get('/procurement/catalog', summary='สินค้าในทะเบียนสำหรับฟอร์มขอซื้อ')
def catalog(conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access(employee_only=True))):
    if not (user.can('procurement:create') or user.can('procurement:view')):
        raise HTTPException(403, 'ไม่มีสิทธิ์ procurement:create')
    return conn.execute("""SELECT i.item_id, i.item_code, i.item_name, i.unit_cost, u.unit_name FROM inventory_items i JOIN units u USING (unit_id)
                            WHERE i.is_active AND i.deleted_at IS NULL ORDER BY i.item_code""").fetchall()


@router.get('/procurement/suppliers', summary='ผู้ขาย')
def suppliers(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('procurement:view'))):
    return conn.execute("SELECT supplier_id, supplier_code, supplier_name, contact_name, phone FROM suppliers WHERE deleted_at IS NULL AND is_active ORDER BY supplier_code").fetchall()


# ---------------- PR ----------------
PR_SELECT = """SELECT r.*, e.full_name AS requested_by_name, d.dept_name, ar.status AS approval_status, ar.current_step_order,
                      COALESCE((SELECT sum(round(i.quantity * i.est_unit_price)) FROM purchase_requisition_items i WHERE i.pr_id = r.pr_id), 0)::bigint AS total_amount,
                      (SELECT string_agg(po.po_no, ', ') FROM purchase_orders po WHERE po.pr_id = r.pr_id) AS po_numbers
                 FROM purchase_requisitions r JOIN employees e ON e.emp_id = r.requested_by_emp_id LEFT JOIN departments d ON d.dept_id = r.dept_id
                 LEFT JOIN approval_requests ar ON ar.approval_request_id = r.approval_request_id"""


def _pr(conn: psycopg.Connection, pr_id: int, user: CurrentUser) -> dict:
    row = conn.execute(PR_SELECT + ' WHERE r.pr_id = %s', (pr_id,)).fetchone()
    if row is None or not (user.can('procurement:view') or row['requested_by_emp_id'] == user.emp_id):
        raise HTTPException(404, 'ไม่พบใบขอซื้อ')
    row['items'] = conn.execute("""SELECT i.*, it.item_code FROM purchase_requisition_items i LEFT JOIN inventory_items it USING (item_id)
                                    WHERE i.pr_id = %s ORDER BY i.pr_item_id""", (pr_id,)).fetchall()
    for i in row['items']:
        i['line_total'] = line_total(i['quantity'], i['est_unit_price'])
    row['editable'] = row['status'] == 'DRAFT' and row['approval_status'] != 'PENDING'
    return row


@router.get('/procurement/requisitions', summary='ใบขอซื้อ (ผู้ไม่มี procurement:view เห็นเฉพาะของตนเอง)')
def list_prs(status: str | None = Query(default=None, pattern='^(DRAFT|PENDING|APPROVED|REJECTED|ORDERED|CANCELLED)$'),
             conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access(employee_only=True))):
    if not (user.can('procurement:view') or user.can('procurement:create')):
        raise HTTPException(403, 'ไม่มีสิทธิ์ procurement:view')
    sql, params = PR_SELECT + ' WHERE TRUE', {}
    if not user.can('procurement:view'):
        sql += ' AND r.requested_by_emp_id = %(emp)s'; params['emp'] = user.emp_id
    if status:
        sql += ' AND r.status = %(s)s'; params['s'] = status
    return conn.execute(sql + ' ORDER BY r.request_date DESC, r.pr_id DESC', params).fetchall()


@router.get('/procurement/requisitions/{pr_id}', summary='ใบขอซื้อ 1 ใบ')
def get_pr(pr_id: int, conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access(employee_only=True))):
    return _pr(conn, pr_id, user)


def _check_pr_refs(conn: psycopg.Connection, body: PRIn) -> None:
    if body.dept_id and conn.execute("SELECT 1 FROM departments WHERE dept_id = %s AND is_active", (body.dept_id,)).fetchone() is None:
        raise HTTPException(422, 'ไม่พบแผนก')
    if body.project_id and conn.execute("SELECT 1 FROM projects WHERE project_id = %s AND deleted_at IS NULL", (body.project_id,)).fetchone() is None:
        raise HTTPException(422, 'ไม่พบโครงการ')


def _write_pr_items(conn: psycopg.Connection, pr_id: int, items: list[dict]) -> None:
    conn.execute("DELETE FROM purchase_requisition_items WHERE pr_id = %s", (pr_id,))
    for it in items:
        conn.execute("INSERT INTO purchase_requisition_items (pr_id, item_id, description, quantity, est_unit_price) VALUES (%s, %s, %s, %s, %s)",
                     (pr_id, it['item_id'], it['description'], it['quantity'], it['price']))


@router.post('/procurement/requisitions', status_code=201, summary='สร้างใบขอซื้อ (DRAFT)')
def create_pr(body: PRIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
              user: CurrentUser = Depends(require_access('procurement:create', employee_only=True))):
    if body.request_date > now.date():
        raise HTTPException(422, 'วันที่ขอซื้อต้องไม่อยู่ในอนาคต')
    with map_db_errors(), conn.transaction():
        _check_pr_refs(conn, body)
        items = _prepare(conn, body.items)
        dept = body.dept_id or conn.execute("SELECT dept_id FROM employees WHERE emp_id = %s", (user.emp_id,)).fetchone()['dept_id']
        no = ledger.next_doc_no(conn, 'purchase_requisitions', body.request_date.year)
        pid = conn.execute("""INSERT INTO purchase_requisitions (pr_no, requested_by_emp_id, dept_id, project_id, request_date, status, note)
                              VALUES (%s, %s, %s, %s, %s, 'DRAFT', %s) RETURNING pr_id""",
                           (no, user.emp_id, dept, body.project_id, body.request_date, body.note)).fetchone()['pr_id']
        _write_pr_items(conn, pid, items)
        audit(conn, request, user, 'CREATE', 'purchase_requisitions', no, new={'items': len(items), 'total': sum(line_total(i['quantity'], i['price']) for i in items)})
    return _pr(conn, pid, user)


def _own_pr(conn: psycopg.Connection, pr_id: int, user: CurrentUser) -> dict:
    row = conn.execute("""SELECT r.*, ar.status AS approval_status FROM purchase_requisitions r LEFT JOIN approval_requests ar USING (approval_request_id)
                           WHERE r.pr_id = %s FOR UPDATE OF r""", (pr_id,)).fetchone()
    if row is None or row['requested_by_emp_id'] != user.emp_id:
        raise HTTPException(404, 'ไม่พบใบขอซื้อ')
    return row


@router.put('/procurement/requisitions/{pr_id}', summary='แก้ไขใบขอซื้อของตนเอง (DRAFT)')
def update_pr(pr_id: int, body: PRIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
              user: CurrentUser = Depends(require_access('procurement:create', employee_only=True))):
    with map_db_errors(), conn.transaction():
        old = _own_pr(conn, pr_id, user)
        if old['status'] != 'DRAFT':
            raise HTTPException(409, f'แก้ไขได้เฉพาะใบร่าง (สถานะตอนนี้ {old["status"]})')
        _check_pr_refs(conn, body)
        items = _prepare(conn, body.items)
        conn.execute("UPDATE purchase_requisitions SET dept_id = COALESCE(%s, dept_id), project_id = %s, request_date = %s, note = %s WHERE pr_id = %s",
                     (body.dept_id, body.project_id, body.request_date, body.note, pr_id))
        _write_pr_items(conn, pr_id, items)
        audit(conn, request, user, 'UPDATE', 'purchase_requisitions', old['pr_no'], new={'items': len(items)})
    return _pr(conn, pr_id, user)


@router.post('/procurement/requisitions/{pr_id}/submit', summary='ส่งใบขอซื้อเข้า Workflow PURCHASE_REQ')
def submit_pr(pr_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn),
              user: CurrentUser = Depends(require_access('procurement:create', employee_only=True))):
    with map_db_errors(), conn.transaction():
        pr = _own_pr(conn, pr_id, user)
        if pr['status'] != 'DRAFT':
            raise HTTPException(409, f'ส่งได้เฉพาะใบร่าง (สถานะตอนนี้ {pr["status"]})')
        existing = pr['approval_request_id'] if pr['approval_status'] == 'RETURNED' else None
        rid = workflow.submit(conn, request, user, 'PURCHASE_REQ', 'purchase_requisitions', pr_id, note=pr['pr_no'], existing_request_id=existing)
        conn.execute("UPDATE purchase_requisitions SET status = 'PENDING', approval_request_id = %s WHERE pr_id = %s", (rid, pr_id))
        audit(conn, request, user, 'SUBMIT', 'purchase_requisitions', pr['pr_no'], old={'status': 'DRAFT'}, new={'status': 'PENDING'})
    return _pr(conn, pr_id, user)


@router.post('/procurement/requisitions/{pr_id}/cancel', summary='ยกเลิกใบขอซื้อของตนเอง (ร่างหรือรออนุมัติ)')
def cancel_pr(pr_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn),
              user: CurrentUser = Depends(require_access('procurement:create', employee_only=True))):
    with map_db_errors(), conn.transaction():
        pr = _own_pr(conn, pr_id, user)
        if pr['status'] not in ('DRAFT', 'PENDING'):
            raise HTTPException(409, f'ยกเลิกได้เฉพาะใบร่างหรือรออนุมัติ (สถานะตอนนี้ {pr["status"]})')
        if pr['approval_status'] in ('PENDING', 'RETURNED'):
            workflow.cancel(conn, request, user, pr['approval_request_id'])
        conn.execute("UPDATE purchase_requisitions SET status = 'CANCELLED' WHERE pr_id = %s", (pr_id,))
        audit(conn, request, user, 'CANCEL', 'purchase_requisitions', pr['pr_no'], old={'status': pr['status']}, new={'status': 'CANCELLED'})
    return _pr(conn, pr_id, user)


# ---------------- PO ----------------
PO_SELECT = """SELECT po.*, s.supplier_name, s.supplier_code, pr.pr_no, e.full_name AS created_by_name, ap.full_name AS approver_name,
                      ar.status AS approval_status, ar.current_step_order,
                      COALESCE((SELECT sum(round(i.quantity * i.unit_price)) FROM purchase_order_items i WHERE i.po_id = po.po_id), 0)::bigint AS total_amount
                 FROM purchase_orders po JOIN suppliers s ON s.supplier_id = po.supplier_id LEFT JOIN purchase_requisitions pr ON pr.pr_id = po.pr_id
                 LEFT JOIN employees e ON e.emp_id = po.created_by_emp_id LEFT JOIN employees ap ON ap.emp_id = po.approver_emp_id
                 LEFT JOIN approval_requests ar ON ar.approval_request_id = po.approval_request_id"""
PO_ITEMS = """SELECT i.*, it.item_code,
                     COALESCE((SELECT sum(g.quantity_received) FROM goods_receipt_items g WHERE g.po_item_id = i.po_item_id), 0) AS received_qty
                FROM purchase_order_items i LEFT JOIN inventory_items it USING (item_id) WHERE i.po_id = %s ORDER BY i.po_item_id"""


def _po(conn: psycopg.Connection, po_id: int) -> dict:
    row = conn.execute(PO_SELECT + ' WHERE po.po_id = %s', (po_id,)).fetchone()
    if row is None:
        raise HTTPException(404, 'ไม่พบใบสั่งซื้อ')
    row['items'] = conn.execute(PO_ITEMS, (po_id,)).fetchall()
    for i in row['items']:
        i['line_total'] = line_total(i['quantity'], i['unit_price'])
        i['remaining_qty'] = i['quantity'] - i['received_qty']
    row['receipts'] = conn.execute("""SELECT g.gr_id, g.gr_no, g.received_date, w.warehouse_name, e.full_name AS received_by FROM goods_receipts g
                                        JOIN warehouses w USING (warehouse_id) LEFT JOIN employees e ON e.emp_id = g.received_by_emp_id
                                       WHERE g.po_id = %s ORDER BY g.gr_id""", (po_id,)).fetchall()
    row['editable'] = row['status'] == 'DRAFT' and row['approval_status'] != 'PENDING'
    return row


@router.get('/procurement/purchase-orders', summary='ใบสั่งซื้อ')
def list_pos(status: str | None = Query(default=None, pattern='^(DRAFT|APPROVED|SENT|PARTIAL_RECEIVED|RECEIVED|CANCELLED)$'),
             conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access(employee_only=True))):
    if not (user.can('procurement:view') or user.can('inventory:create')):
        raise HTTPException(403, 'ไม่มีสิทธิ์ procurement:view')
    sql, params = PO_SELECT, {}
    if status:
        sql += ' WHERE po.status = %(s)s'; params['s'] = status
    return conn.execute(sql + ' ORDER BY po.order_date DESC, po.po_id DESC', params).fetchall()


@router.get('/procurement/purchase-orders/{po_id}', summary='ใบสั่งซื้อ 1 ใบ พร้อมจำนวนที่รับแล้ว/คงค้างรับ')
def get_po(po_id: int, conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access(employee_only=True))):
    if not (user.can('procurement:view') or user.can('inventory:create')):
        raise HTTPException(403, 'ไม่มีสิทธิ์ procurement:view')
    return _po(conn, po_id)


def _write_po_items(conn: psycopg.Connection, po_id: int, items: list[dict]) -> None:
    conn.execute("DELETE FROM purchase_order_items WHERE po_id = %s", (po_id,))
    for it in items:
        conn.execute("INSERT INTO purchase_order_items (po_id, item_id, description, quantity, unit_price) VALUES (%s, %s, %s, %s, %s)",
                     (po_id, it['item_id'], it['description'], it['quantity'], it['price']))


@router.post('/procurement/purchase-orders', status_code=201, summary='ออกใบสั่งซื้อ (DRAFT) จาก PR ที่อนุมัติแล้วหรือสั่งซื้อตรง')
def create_po(body: POIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
              user: CurrentUser = Depends(require_access('procurement:update', employee_only=True))):
    with map_db_errors(), conn.transaction():
        if conn.execute("SELECT 1 FROM suppliers WHERE supplier_id = %s AND is_active AND deleted_at IS NULL", (body.supplier_id,)).fetchone() is None:
            raise HTTPException(422, 'ไม่พบผู้ขาย')
        if body.pr_id is not None:
            pr = conn.execute("SELECT pr_no, status FROM purchase_requisitions WHERE pr_id = %s FOR UPDATE", (body.pr_id,)).fetchone()
            if pr is None:
                raise HTTPException(422, 'ไม่พบใบขอซื้อ')
            if pr['status'] != 'APPROVED':
                raise HTTPException(409, f'ออกใบสั่งซื้อได้จากใบขอซื้อที่อนุมัติแล้วเท่านั้น ({pr["pr_no"]} สถานะ {pr["status"]})')
            items = _prepare(conn, body.items) if body.items else [
                {'item_id': r['item_id'], 'description': r['description'], 'quantity': r['quantity'], 'price': r['est_unit_price']}
                for r in conn.execute("SELECT * FROM purchase_requisition_items WHERE pr_id = %s ORDER BY pr_item_id", (body.pr_id,)).fetchall()]
        else:
            if not body.items:
                raise HTTPException(422, 'ต้องระบุรายการสินค้าเมื่อไม่ได้อ้างใบขอซื้อ')
            items = _prepare(conn, body.items)
        no = ledger.next_doc_no(conn, 'purchase_orders', body.order_date.year)
        po_id = conn.execute("""INSERT INTO purchase_orders (po_no, pr_id, supplier_id, order_date, expected_date, status, created_by_emp_id)
                                VALUES (%s, %s, %s, %s, %s, 'DRAFT', %s) RETURNING po_id""",
                             (no, body.pr_id, body.supplier_id, body.order_date, body.expected_date, user.emp_id)).fetchone()['po_id']
        _write_po_items(conn, po_id, items)
        if body.pr_id is not None:
            conn.execute("UPDATE purchase_requisitions SET status = 'ORDERED' WHERE pr_id = %s", (body.pr_id,))
        audit(conn, request, user, 'CREATE', 'purchase_orders', no, new={'pr_id': body.pr_id, 'supplier_id': body.supplier_id, 'items': len(items)})
    return _po(conn, po_id)


def _lock_po(conn: psycopg.Connection, po_id: int) -> dict:
    row = conn.execute("""SELECT po.*, ar.status AS approval_status FROM purchase_orders po LEFT JOIN approval_requests ar USING (approval_request_id)
                           WHERE po.po_id = %s FOR UPDATE OF po""", (po_id,)).fetchone()
    if row is None:
        raise HTTPException(404, 'ไม่พบใบสั่งซื้อ')
    return row


@router.put('/procurement/purchase-orders/{po_id}', summary='แก้ไขใบสั่งซื้อร่าง (ยังไม่รออนุมัติ)')
def update_po(po_id: int, body: POIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
              user: CurrentUser = Depends(require_access('procurement:update', employee_only=True))):
    with map_db_errors(), conn.transaction():
        po = _lock_po(conn, po_id)
        if po['status'] != 'DRAFT' or po['approval_status'] == 'PENDING':
            raise HTTPException(409, 'แก้ไขได้เฉพาะใบสั่งซื้อร่างที่ยังไม่ได้ส่งอนุมัติ')
        if body.supplier_id != po['supplier_id'] or body.pr_id != po['pr_id']:
            raise HTTPException(422, 'เปลี่ยนผู้ขายหรือใบขอซื้ออ้างอิงไม่ได้ ให้ยกเลิกแล้วออกใบใหม่')
        if not body.items:
            raise HTTPException(422, 'ต้องระบุรายการสินค้า')
        items = _prepare(conn, body.items)
        conn.execute("UPDATE purchase_orders SET order_date = %s, expected_date = %s WHERE po_id = %s", (body.order_date, body.expected_date, po_id))
        _write_po_items(conn, po_id, items)
        audit(conn, request, user, 'UPDATE', 'purchase_orders', po['po_no'], new={'items': len(items)})
    return _po(conn, po_id)


@router.post('/procurement/purchase-orders/{po_id}/submit', summary='ส่งใบสั่งซื้อเข้า Workflow PURCHASE_ORDER (ผู้จัดการการเงิน)')
def submit_po(po_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn),
              user: CurrentUser = Depends(require_access('procurement:update', employee_only=True))):
    with map_db_errors(), conn.transaction():
        po = _lock_po(conn, po_id)
        if po['status'] != 'DRAFT' or po['approval_status'] == 'PENDING':
            raise HTTPException(409, 'ส่งอนุมัติได้เฉพาะใบสั่งซื้อร่างที่ยังไม่ได้รออนุมัติ')
        existing = po['approval_request_id'] if po['approval_status'] == 'RETURNED' else None
        rid = workflow.submit(conn, request, user, 'PURCHASE_ORDER', 'purchase_orders', po_id, note=po['po_no'], existing_request_id=existing)
        conn.execute("UPDATE purchase_orders SET approval_request_id = %s WHERE po_id = %s", (rid, po_id))
    return _po(conn, po_id)


@router.post('/procurement/purchase-orders/{po_id}/send', summary='ส่งใบสั่งซื้อให้ผู้ขาย (APPROVED -> SENT)')
def send_po(po_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn),
            user: CurrentUser = Depends(require_access('procurement:update', employee_only=True))):
    with map_db_errors(), conn.transaction():
        po = _lock_po(conn, po_id)
        if po['status'] != 'APPROVED':
            raise HTTPException(409, f'ส่งผู้ขายได้เฉพาะใบที่อนุมัติแล้ว (สถานะตอนนี้ {po["status"]})')
        conn.execute("UPDATE purchase_orders SET status = 'SENT' WHERE po_id = %s", (po_id,))
        audit(conn, request, user, 'SEND', 'purchase_orders', po['po_no'], old={'status': 'APPROVED'}, new={'status': 'SENT'})
    return _po(conn, po_id)


@router.post('/procurement/purchase-orders/{po_id}/cancel', summary='ยกเลิกใบสั่งซื้อ (ต้องยังไม่มีการรับสินค้า)')
def cancel_po(po_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn),
              user: CurrentUser = Depends(require_access('procurement:update', employee_only=True))):
    with map_db_errors(), conn.transaction():
        po = _lock_po(conn, po_id)
        if po['status'] in ('PARTIAL_RECEIVED', 'RECEIVED', 'CANCELLED'):
            raise HTTPException(409, f'ยกเลิกใบสั่งซื้อสถานะ {po["status"]} ไม่ได้')
        if conn.execute("SELECT 1 FROM bills WHERE po_id = %s LIMIT 1", (po_id,)).fetchone():
            raise HTTPException(409, 'ใบสั่งซื้อนี้มีการตั้งเจ้าหนี้แล้ว')
        if po['approval_status'] in ('PENDING', 'RETURNED'):
            ar = conn.execute("SELECT requested_by_user_id FROM approval_requests WHERE approval_request_id = %s", (po['approval_request_id'],)).fetchone()
            if ar['requested_by_user_id'] == user.user_id:
                workflow.cancel(conn, request, user, po['approval_request_id'])
            else:
                raise HTTPException(409, 'ใบสั่งซื้อรออนุมัติอยู่ ให้ผู้ส่งอนุมัติเป็นผู้ยกเลิก')
        conn.execute("UPDATE purchase_orders SET status = 'CANCELLED' WHERE po_id = %s", (po_id,))
        audit(conn, request, user, 'CANCEL', 'purchase_orders', po['po_no'], old={'status': po['status']}, new={'status': 'CANCELLED'})
    return _po(conn, po_id)


# ---------------- GR ----------------
@router.get('/procurement/goods-receipts', summary='ใบรับสินค้า')
def list_grs(conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access(employee_only=True))):
    if not (user.can('procurement:view') or user.can('inventory:view')):
        raise HTTPException(403, 'ไม่มีสิทธิ์')
    return conn.execute("""SELECT g.*, po.po_no, s.supplier_name, w.warehouse_name, e.full_name AS received_by,
                                  (SELECT count(*) FROM goods_receipt_items i WHERE i.gr_id = g.gr_id)::int AS lines
                             FROM goods_receipts g JOIN purchase_orders po USING (po_id) JOIN suppliers s ON s.supplier_id = po.supplier_id
                             JOIN warehouses w ON w.warehouse_id = g.warehouse_id LEFT JOIN employees e ON e.emp_id = g.received_by_emp_id
                            ORDER BY g.received_date DESC, g.gr_id DESC""").fetchall()


@router.post('/procurement/purchase-orders/{po_id}/receipts', status_code=201, summary='รับสินค้าเข้าคลัง (รับบางส่วนได้) และบันทึกสต็อก RECEIVE')
def receive(po_id: int, body: GRIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
            user: CurrentUser = Depends(require_access('inventory:create', employee_only=True))):
    if body.received_date > now.date():
        raise HTTPException(422, 'วันที่รับสินค้าต้องไม่อยู่ในอนาคต')
    if len({ln.po_item_id for ln in body.lines}) != len(body.lines):
        raise HTTPException(422, 'มีบรรทัดซ้ำกัน')
    with map_db_errors(), conn.transaction():
        po = _lock_po(conn, po_id)
        if po['status'] not in ('APPROVED', 'SENT', 'PARTIAL_RECEIVED'):
            raise HTTPException(409, f'รับสินค้าได้เฉพาะใบสั่งซื้อที่อนุมัติแล้วและยังรับไม่ครบ (สถานะตอนนี้ {po["status"]})')
        if body.received_date < po['order_date']:
            raise HTTPException(422, 'วันที่รับต้องไม่ก่อนวันที่สั่งซื้อ')
        if conn.execute("SELECT 1 FROM warehouses WHERE warehouse_id = %s AND is_active", (body.warehouse_id,)).fetchone() is None:
            raise HTTPException(422, 'ไม่พบคลังสินค้า')
        items = {r['po_item_id']: r for r in conn.execute(PO_ITEMS, (po_id,)).fetchall()}
        for ln in body.lines:
            it = items.get(ln.po_item_id)
            if it is None:
                raise HTTPException(422, f'บรรทัด po_item_id = {ln.po_item_id} ไม่ได้อยู่ในใบสั่งซื้อนี้')
            remaining = it['quantity'] - it['received_qty']
            if ln.quantity_received > remaining:
                raise HTTPException(409, {'message': f'รับ "{it["description"]}" เกินจำนวนที่ค้างรับ', 'remaining_qty': str(remaining),
                                          'requested': str(ln.quantity_received)})
        no = ledger.next_doc_no(conn, 'goods_receipts', body.received_date.year)
        gr_id = conn.execute("""INSERT INTO goods_receipts (gr_no, po_id, warehouse_id, received_date, received_by_emp_id, note)
                                VALUES (%s, %s, %s, %s, %s, %s) RETURNING gr_id""",
                             (no, po_id, body.warehouse_id, body.received_date, user.emp_id, body.note)).fetchone()['gr_id']
        for ln in body.lines:
            gi = conn.execute("INSERT INTO goods_receipt_items (gr_id, po_item_id, quantity_received) VALUES (%s, %s, %s) RETURNING gr_item_id",
                              (gr_id, ln.po_item_id, ln.quantity_received)).fetchone()['gr_item_id']
            if items[ln.po_item_id]['item_id'] is not None:
                stock.move(conn, items[ln.po_item_id]['item_id'], body.warehouse_id, 'RECEIVE', ln.quantity_received, emp_id=user.emp_id,
                           note=f'รับตาม {po["po_no"]} ({no})', gr_item_id=gi)
        left = conn.execute("""SELECT count(*) AS n FROM purchase_order_items i WHERE i.po_id = %s AND i.quantity >
                                 COALESCE((SELECT sum(g.quantity_received) FROM goods_receipt_items g WHERE g.po_item_id = i.po_item_id), 0)""",
                            (po_id,)).fetchone()['n']
        new_status = 'PARTIAL_RECEIVED' if left else 'RECEIVED'
        conn.execute("UPDATE purchase_orders SET status = %s WHERE po_id = %s", (new_status, po_id))
        audit(conn, request, user, 'CREATE', 'goods_receipts', no, new={'po_no': po['po_no'], 'lines': [ln.model_dump() for ln in body.lines],
                                                                       'po_status': new_status})
    return {'gr_id': gr_id, 'gr_no': no, 'purchase_order': _po(conn, po_id)}
