"""คลังสินค้า: ทะเบียนสินค้า ยอดคงเหลือ (v_stock_balance) ความเคลื่อนไหว (stock_transactions) และการตรวจนับ (stock_counts)

หมายเหตุชื่อตาราง: ความเคลื่อนไหวสต็อก = stock_transactions, การตรวจนับ = stock_counts + stock_count_lines (Schema v0.4)
- inventory:view   ดูสินค้า ยอดคงเหลือ ความเคลื่อนไหว
- inventory:create เบิกจ่าย/โอนย้าย/รับเข้า (รับจากใบสั่งซื้ออยู่ที่ /procurement/.../receipts) และเพิ่มสินค้าใหม่
- inventory:update ตรวจนับและปรับยอด (ปิดการตรวจนับแล้วระบบสร้าง ADJUST_IN/ADJUST_OUT ตามผลต่าง)
ทุกการจ่ายออกห้ามทำให้ยอดติดลบ (app/stock.py)
"""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, model_validator

from .. import ledger, stock
from ..audit import audit
from ..clock import get_now
from ..db import get_conn
from ..errors import map_db_errors
from ..money import to_baht
from ..schemas import Strict
from ..security import CurrentUser, require_access

router = APIRouter(tags=['inventory'])
QTY = Field(gt=0, le=Decimal('9999999999.99'), decimal_places=2)


class ItemIn(Strict):
    item_code: str = Field(min_length=2, max_length=30, pattern=r'^[A-Z0-9][A-Z0-9-]*$')
    item_name: str = Field(min_length=1, max_length=200)
    category_id: int = Field(gt=0)
    unit_id: int = Field(gt=0)
    reorder_level: Decimal = Field(default=Decimal(0), ge=0, decimal_places=2)
    unit_cost: Decimal = Field(default=Decimal(0), ge=0, le=Decimal('999999999999'))


class MoveIn(Strict):
    item_id: int = Field(gt=0)
    warehouse_id: int = Field(gt=0)
    txn_type: str = Field(pattern='^(ISSUE|RECEIVE)$', description='ISSUE = เบิกจ่าย, RECEIVE = รับเข้านอกใบสั่งซื้อ')
    quantity: Decimal = QTY
    project_id: str | None = Field(default=None, pattern=r'^P[0-9]{3,6}$')
    note: str = Field(min_length=1, max_length=300)


class TransferIn(Strict):
    item_id: int = Field(gt=0)
    from_warehouse_id: int = Field(gt=0)
    to_warehouse_id: int = Field(gt=0)
    quantity: Decimal = QTY
    note: str | None = Field(default=None, max_length=300)

    @model_validator(mode='after')
    def different(self):
        if self.from_warehouse_id == self.to_warehouse_id:
            raise ValueError('คลังต้นทางและปลายทางต้องต่างกัน')
        return self


class CountIn(Strict):
    warehouse_id: int = Field(gt=0)
    count_date: date


class CountLine(Strict):
    item_id: int = Field(gt=0)
    counted_qty: Decimal = Field(ge=0, le=Decimal('9999999999.99'), decimal_places=2)


class CountLinesIn(Strict):
    lines: list[CountLine] = Field(min_length=1, max_length=500)


ITEM_SELECT = """SELECT i.item_id, i.item_code, i.item_name, c.category_name, u.unit_name, i.reorder_level, i.unit_cost,
                        COALESCE((SELECT sum(b.qty_on_hand) FROM v_stock_balance b WHERE b.item_id = i.item_id), 0) AS qty_on_hand
                   FROM inventory_items i JOIN item_categories c USING (category_id) JOIN units u USING (unit_id)
                  WHERE i.is_active AND i.deleted_at IS NULL"""


def _with_value(r: dict) -> dict:
    r['stock_value'] = to_baht(Decimal(r['qty_on_hand']) * Decimal(r['unit_cost']))
    r['below_reorder'] = Decimal(r['qty_on_hand']) <= Decimal(r['reorder_level'])
    return r


@router.get('/inventory/items', summary='สินค้าและยอดคงเหลือรวมทุกคลัง (มูลค่า = จำนวน x ต้นทุน ปัดแบบ ROUND_HALF_UP)')
def items(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('inventory:view'))):
    rows = [_with_value(r) for r in conn.execute(ITEM_SELECT + ' ORDER BY i.item_code').fetchall()]
    by_wh = conn.execute("""SELECT b.item_id, b.warehouse_id, w.warehouse_code, b.qty_on_hand FROM v_stock_balance b
                              JOIN warehouses w USING (warehouse_id) WHERE b.qty_on_hand <> 0 ORDER BY w.warehouse_code""").fetchall()
    for r in rows:
        r['by_warehouse'] = [b for b in by_wh if b['item_id'] == r['item_id']]
    return {'items': rows, 'total_value': sum(r['stock_value'] for r in rows), 'below_reorder': sum(1 for r in rows if r['below_reorder'])}


@router.get('/inventory/lookups', summary='คลัง หมวดสินค้า หน่วยนับ')
def lookups(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access(employee_only=True))):
    return {'warehouses': conn.execute("SELECT warehouse_id, warehouse_code, warehouse_name, location FROM warehouses WHERE is_active ORDER BY warehouse_code").fetchall(),
            'categories': conn.execute("SELECT category_id, category_name FROM item_categories ORDER BY category_id").fetchall(),
            'units': conn.execute("SELECT unit_id, unit_name FROM units ORDER BY unit_id").fetchall()}


@router.post('/inventory/items', status_code=201, summary='เพิ่มสินค้าในทะเบียน')
def create_item(body: ItemIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                user: CurrentUser = Depends(require_access('inventory:create'))):
    with map_db_errors(), conn.transaction():
        iid = conn.execute("""INSERT INTO inventory_items (item_code, item_name, category_id, unit_id, reorder_level, unit_cost)
                              VALUES (%s, %s, %s, %s, %s, %s) RETURNING item_id""",
                           (body.item_code, body.item_name, body.category_id, body.unit_id, body.reorder_level, to_baht(body.unit_cost))).fetchone()['item_id']
        audit(conn, request, user, 'CREATE', 'inventory_items', body.item_code, new=body.model_dump())
    return _with_value(conn.execute(ITEM_SELECT + ' AND i.item_id = %s', (iid,)).fetchone())


@router.get('/inventory/movements', summary='ความเคลื่อนไหวสต็อก (stock_transactions)')
def movements(item_id: int | None = Query(default=None, gt=0), warehouse_id: int | None = Query(default=None, gt=0),
              conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('inventory:view'))):
    sql, params = """SELECT t.*, i.item_code, i.item_name, w.warehouse_code, e.full_name AS performed_by
                       FROM stock_transactions t JOIN inventory_items i USING (item_id) JOIN warehouses w USING (warehouse_id)
                       LEFT JOIN employees e ON e.emp_id = t.performed_by_emp_id WHERE TRUE""", {}
    if item_id:
        sql += ' AND t.item_id = %(i)s'; params['i'] = item_id
    if warehouse_id:
        sql += ' AND t.warehouse_id = %(w)s'; params['w'] = warehouse_id
    return conn.execute(sql + ' ORDER BY t.txn_date DESC, t.stock_txn_id DESC LIMIT 300', params).fetchall()


@router.post('/inventory/movements', status_code=201, summary='เบิกจ่าย / รับเข้านอกใบสั่งซื้อ (ห้ามยอดติดลบ)')
def create_movement(body: MoveIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                    user: CurrentUser = Depends(require_access('inventory:create', employee_only=True))):
    with map_db_errors(), conn.transaction():
        if body.project_id and conn.execute("SELECT 1 FROM projects WHERE project_id = %s AND deleted_at IS NULL", (body.project_id,)).fetchone() is None:
            raise HTTPException(422, 'ไม่พบโครงการ')
        tid = stock.move(conn, body.item_id, body.warehouse_id, body.txn_type, body.quantity, emp_id=user.emp_id, note=body.note, project_id=body.project_id)
        audit(conn, request, user, body.txn_type, 'stock_transactions', tid, new=body.model_dump())
        return {'stock_txn_id': tid, 'qty_on_hand': stock.balance(conn, body.item_id, body.warehouse_id)}


@router.post('/inventory/transfers', status_code=201, summary='โอนย้ายระหว่างคลัง (TRANSFER_OUT + TRANSFER_IN ใน transaction เดียว)')
def transfer(body: TransferIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
             user: CurrentUser = Depends(require_access('inventory:create', employee_only=True))):
    group = str(uuid.uuid4())
    with map_db_errors(), conn.transaction():
        stock.check_item_warehouse(conn, body.item_id, body.to_warehouse_id)
        out_id = stock.move(conn, body.item_id, body.from_warehouse_id, 'TRANSFER_OUT', body.quantity, emp_id=user.emp_id, note=body.note, transfer_group_id=group)
        in_id = stock.move(conn, body.item_id, body.to_warehouse_id, 'TRANSFER_IN', body.quantity, emp_id=user.emp_id, note=body.note, transfer_group_id=group)
        audit(conn, request, user, 'TRANSFER', 'stock_transactions', group, new={**body.model_dump(), 'out_id': out_id, 'in_id': in_id})
        return {'transfer_group_id': group, 'from_qty': stock.balance(conn, body.item_id, body.from_warehouse_id),
                'to_qty': stock.balance(conn, body.item_id, body.to_warehouse_id)}


# ---------------- ตรวจนับ ----------------
def _count(conn: psycopg.Connection, cid: int) -> dict:
    c = conn.execute("""SELECT c.*, w.warehouse_code, w.warehouse_name, e.full_name AS counted_by FROM stock_counts c JOIN warehouses w USING (warehouse_id)
                          LEFT JOIN employees e ON e.emp_id = c.counted_by_emp_id WHERE c.count_id = %s""", (cid,)).fetchone()
    if c is None:
        raise HTTPException(404, 'ไม่พบใบตรวจนับ')
    c['lines'] = conn.execute("""SELECT l.*, i.item_code, i.item_name, i.unit_cost, (l.counted_qty - l.system_qty) AS diff_qty
                                   FROM stock_count_lines l JOIN inventory_items i USING (item_id) WHERE l.count_id = %s ORDER BY i.item_code""", (cid,)).fetchall()
    for ln in c['lines']:
        ln['diff_value'] = to_baht(Decimal(ln['diff_qty']) * Decimal(ln['unit_cost']))
    return c


@router.get('/inventory/counts', summary='ใบตรวจนับสต็อก')
def list_counts(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('inventory:view'))):
    return conn.execute("""SELECT c.*, w.warehouse_code, (SELECT count(*) FROM stock_count_lines l WHERE l.count_id = c.count_id)::int AS lines,
                                  (SELECT count(*) FROM stock_count_lines l WHERE l.count_id = c.count_id AND l.counted_qty <> l.system_qty)::int AS diffs
                             FROM stock_counts c JOIN warehouses w USING (warehouse_id) ORDER BY c.count_date DESC, c.count_id DESC""").fetchall()


@router.get('/inventory/counts/{count_id}', summary='ใบตรวจนับ 1 ใบ พร้อมผลต่าง')
def get_count(count_id: int, conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('inventory:view'))):
    return _count(conn, count_id)


@router.post('/inventory/counts', status_code=201, summary='เปิดใบตรวจนับ (บันทึกยอดในระบบ ณ ตอนนี้ของทุกสินค้าในคลัง)')
def open_count(body: CountIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
               user: CurrentUser = Depends(require_access('inventory:update', employee_only=True))):
    if body.count_date > now.date():
        raise HTTPException(422, 'วันที่ตรวจนับต้องไม่อยู่ในอนาคต')
    with map_db_errors(), conn.transaction():
        if conn.execute("SELECT 1 FROM warehouses WHERE warehouse_id = %s AND is_active", (body.warehouse_id,)).fetchone() is None:
            raise HTTPException(422, 'ไม่พบคลังสินค้า')
        if conn.execute("SELECT 1 FROM stock_counts WHERE warehouse_id = %s AND status = 'OPEN' FOR UPDATE", (body.warehouse_id,)).fetchone():
            raise HTTPException(409, 'คลังนี้มีใบตรวจนับที่ยังเปิดอยู่')
        no = ledger.next_doc_no(conn, 'stock_counts', body.count_date.year)
        cid = conn.execute("INSERT INTO stock_counts (count_no, warehouse_id, count_date, counted_by_emp_id) VALUES (%s, %s, %s, %s) RETURNING count_id",
                           (no, body.warehouse_id, body.count_date, user.emp_id)).fetchone()['count_id']
        conn.execute("""INSERT INTO stock_count_lines (count_id, item_id, system_qty, counted_qty)
                        SELECT %s, i.item_id, COALESCE(b.qty_on_hand, 0), COALESCE(b.qty_on_hand, 0)
                          FROM inventory_items i LEFT JOIN v_stock_balance b ON b.item_id = i.item_id AND b.warehouse_id = %s
                         WHERE i.is_active AND i.deleted_at IS NULL""", (cid, body.warehouse_id))
        audit(conn, request, user, 'CREATE', 'stock_counts', no, new=body.model_dump())
    return _count(conn, cid)


def _open_count(conn: psycopg.Connection, cid: int) -> dict:
    c = conn.execute("SELECT * FROM stock_counts WHERE count_id = %s FOR UPDATE", (cid,)).fetchone()
    if c is None:
        raise HTTPException(404, 'ไม่พบใบตรวจนับ')
    if c['status'] != 'OPEN':
        raise HTTPException(409, 'ใบตรวจนับปิดแล้ว แก้ไขไม่ได้')
    return c


@router.put('/inventory/counts/{count_id}/lines', summary='บันทึกจำนวนที่นับได้')
def save_count(count_id: int, body: CountLinesIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
               user: CurrentUser = Depends(require_access('inventory:update', employee_only=True))):
    with map_db_errors(), conn.transaction():
        c = _open_count(conn, count_id)
        for ln in body.lines:
            if conn.execute("UPDATE stock_count_lines SET counted_qty = %s WHERE count_id = %s AND item_id = %s RETURNING count_line_id",
                            (ln.counted_qty, count_id, ln.item_id)).fetchone() is None:
                raise HTTPException(422, f'สินค้า item_id = {ln.item_id} ไม่ได้อยู่ในใบตรวจนับนี้')
        audit(conn, request, user, 'UPDATE', 'stock_counts', c['count_no'], new={'lines': len(body.lines)})
    return _count(conn, count_id)


@router.post('/inventory/counts/{count_id}/close', summary='ปิดการตรวจนับและปรับยอดตามผลต่าง (ADJUST_IN / ADJUST_OUT)')
def close_count(count_id: int, request: Request, conn: psycopg.Connection = Depends(get_conn),
                user: CurrentUser = Depends(require_access('inventory:update', employee_only=True))):
    with map_db_errors(), conn.transaction():
        c = _open_count(conn, count_id)
        adjusted = []
        for ln in conn.execute("SELECT * FROM stock_count_lines WHERE count_id = %s ORDER BY item_id", (count_id,)).fetchall():
            stock.lock(conn, ln['item_id'], c['warehouse_id'])
            current = stock.balance(conn, ln['item_id'], c['warehouse_id'])
            if current != ln['system_qty']:
                raise HTTPException(409, f'สินค้า item_id = {ln["item_id"]} มีความเคลื่อนไหวหลังเปิดใบตรวจนับ ให้เปิดใบตรวจนับใหม่')
            diff = Decimal(ln['counted_qty']) - Decimal(ln['system_qty'])
            if diff:
                stock.move(conn, ln['item_id'], c['warehouse_id'], 'ADJUST_IN' if diff > 0 else 'ADJUST_OUT', abs(diff), emp_id=user.emp_id,
                           note=f'ปรับยอดตามการตรวจนับ {c["count_no"]}')
                adjusted.append({'item_id': ln['item_id'], 'diff': str(diff)})
        conn.execute("UPDATE stock_counts SET status = 'CLOSED' WHERE count_id = %s", (count_id,))
        audit(conn, request, user, 'CLOSE', 'stock_counts', c['count_no'], old={'status': 'OPEN'}, new={'status': 'CLOSED', 'adjustments': adjusted})
    return _count(conn, count_id)
