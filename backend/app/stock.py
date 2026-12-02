"""ความเคลื่อนไหวสต็อกกลาง (stock_transactions เป็น append-only แก้ไขด้วยรายการปรับ/กลับรายการเท่านั้น)

- ยอดคงเหลือ = v_stock_balance (รับเข้า: RECEIVE, TRANSFER_IN, ADJUST_IN / จ่ายออก: ISSUE, TRANSFER_OUT, ADJUST_OUT)
- รายการจ่ายออกทุกชนิดตรวจว่ายอดคงเหลือหลังทำรายการต้องไม่ติดลบ
  ล็อกด้วย advisory lock ต่อ (สินค้า, คลัง) ภายใน transaction จึงไม่มีสองคำขอพร้อมกันตัดสต็อกเกิน
"""
from __future__ import annotations

from decimal import Decimal

import psycopg
from fastapi import HTTPException

IN_TYPES = ('RECEIVE', 'TRANSFER_IN', 'ADJUST_IN')
OUT_TYPES = ('ISSUE', 'TRANSFER_OUT', 'ADJUST_OUT')


def lock(conn: psycopg.Connection, item_id: int, warehouse_id: int) -> None:
    conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (f'stock:{item_id}:{warehouse_id}',))


def balance(conn: psycopg.Connection, item_id: int, warehouse_id: int) -> Decimal:
    row = conn.execute("SELECT qty_on_hand FROM v_stock_balance WHERE item_id = %s AND warehouse_id = %s", (item_id, warehouse_id)).fetchone()
    return Decimal(row['qty_on_hand']) if row else Decimal(0)


def check_item_warehouse(conn: psycopg.Connection, item_id: int, warehouse_id: int) -> dict:
    item = conn.execute("SELECT item_id, item_code, item_name, unit_cost FROM inventory_items WHERE item_id = %s AND is_active AND deleted_at IS NULL",
                        (item_id,)).fetchone()
    if item is None:
        raise HTTPException(422, f'ไม่พบสินค้า item_id = {item_id}')
    if conn.execute("SELECT 1 FROM warehouses WHERE warehouse_id = %s AND is_active", (warehouse_id,)).fetchone() is None:
        raise HTTPException(422, f'ไม่พบคลัง warehouse_id = {warehouse_id}')
    return item


def move(conn: psycopg.Connection, item_id: int, warehouse_id: int, txn_type: str, quantity: Decimal, *, emp_id: str | None,
         note: str | None = None, project_id: str | None = None, transfer_group_id: str | None = None, gr_item_id: int | None = None) -> int:
    """บันทึก 1 รายการ (เรียกภายใน transaction) คืน stock_txn_id"""
    if quantity <= 0:
        raise HTTPException(422, 'จำนวนต้องมากกว่า 0')
    item = check_item_warehouse(conn, item_id, warehouse_id)
    lock(conn, item_id, warehouse_id)
    if txn_type in OUT_TYPES:
        on_hand = balance(conn, item_id, warehouse_id)
        if quantity > on_hand:
            raise HTTPException(409, {'message': f'สต็อก {item["item_code"]} ไม่พอ (ห้ามติดลบ)', 'on_hand': str(on_hand), 'requested': str(quantity)})
    return conn.execute("""INSERT INTO stock_transactions (item_id, warehouse_id, txn_type, quantity, transfer_group_id, goods_receipt_item_id,
                                                          project_id, performed_by_emp_id, note)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING stock_txn_id""",
                        (item_id, warehouse_id, txn_type, quantity, transfer_group_id, gr_item_id, project_id, emp_id, note)).fetchone()['stock_txn_id']
