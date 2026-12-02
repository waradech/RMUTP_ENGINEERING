"""ทรัพย์สิน: ทะเบียน (assets), ซ่อมบำรุง (asset_maintenance), โอนย้าย (asset_transfers) และค่าเสื่อมราคาจำลอง

ค่าเสื่อมราคา (จำลอง วิธีเส้นตรง): ค่าเสื่อมสะสม = ปัด((ราคาซื้อ - มูลค่าซาก) x เดือนที่ใช้งานครบ / (อายุใช้งาน x 12)) ไม่เกิน (ราคาซื้อ - มูลค่าซาก)
มูลค่าตามบัญชี = ราคาซื้อ - ค่าเสื่อมสะสม (คำนวณเมื่อแสดงผล ไม่เก็บซ้ำในตาราง)
การโอนย้ายบันทึกประวัติ (ผู้ถือครอง/แผนกเดิม -> ใหม่) และอัปเดต assets ใน transaction เดียวกัน
สิทธิ์: asset:view ดู / asset:create เพิ่ม / asset:update ซ่อมบำรุง โอนย้าย จำหน่าย
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field, model_validator

from .. import ledger
from ..audit import audit
from ..clock import get_now
from ..db import get_conn
from ..errors import map_db_errors
from ..money import to_baht
from ..schemas import Strict
from ..security import CurrentUser, require_access

router = APIRouter(tags=['assets'])
MONEY = Field(default=Decimal(0), ge=0, le=Decimal('999999999999'))


def months_between(start: date, end: date) -> int:
    """จำนวนเดือนที่ใช้งานครบ (นับจากวันที่ซื้อ)"""
    if end < start:
        return 0
    m = (end.year - start.year) * 12 + (end.month - start.month)
    return m - 1 if end.day < start.day else m


def depreciation(price: int, salvage: int, life_years: int, purchase: date, as_of: date) -> dict:
    base = price - salvage
    months = months_between(purchase, as_of)
    acc = min(to_baht(Decimal(base) * months / (life_years * 12)), base)
    return {'months_used': months, 'monthly_depreciation': to_baht(Decimal(base) / (life_years * 12)),
            'accumulated_depreciation': acc, 'book_value': price - acc, 'fully_depreciated': acc >= base}


class AssetIn(Strict):
    asset_name: str = Field(min_length=1, max_length=200)
    asset_category_id: int = Field(gt=0)
    purchase_price: Decimal = Field(gt=0, le=Decimal('999999999999'))
    purchase_date: date
    salvage_value: Decimal = MONEY
    useful_life_years: int | None = Field(default=None, ge=1, le=50, description='ไม่ระบุ = ค่าตั้งต้นของหมวด')
    custodian_emp_id: str | None = Field(default=None, pattern=r'^E[0-9]{3,6}$')
    dept_id: int | None = Field(default=None, gt=0)
    supplier_id: int | None = Field(default=None, gt=0)
    status: str = Field(default='IN_USE', pattern='^(IN_USE|IN_STORAGE)$')

    @model_validator(mode='after')
    def salvage(self):
        if self.salvage_value > self.purchase_price:
            raise ValueError('มูลค่าซากต้องไม่เกินราคาซื้อ')
        return self


class MaintenanceIn(Strict):
    maintenance_date: date
    description: str = Field(min_length=1, max_length=300)
    cost: Decimal = MONEY
    performed_by: str | None = Field(default=None, max_length=100)
    next_due_date: date | None = None
    set_status: str | None = Field(default=None, pattern='^(IN_USE|UNDER_REPAIR|IN_STORAGE)$', description='เปลี่ยนสถานะทรัพย์สินพร้อมกัน')


class TransferIn(Strict):
    to_emp_id: str | None = Field(default=None, pattern=r'^E[0-9]{3,6}$')
    to_dept_id: int | None = Field(default=None, gt=0)
    transfer_date: date
    reason: str = Field(min_length=1, max_length=300)


class DisposeIn(Strict):
    reason: str = Field(min_length=1, max_length=300)


ASSET_SELECT = """SELECT a.*, c.category_name, e.full_name AS custodian_name, d.dept_name, s.supplier_name
                    FROM assets a JOIN asset_categories c USING (asset_category_id) LEFT JOIN employees e ON e.emp_id = a.custodian_emp_id
                    LEFT JOIN departments d ON d.dept_id = a.dept_id LEFT JOIN suppliers s ON s.supplier_id = a.supplier_id
                   WHERE a.deleted_at IS NULL"""


def _decorate(r: dict, today: date) -> dict:
    r.update(depreciation(r['purchase_price'], r['salvage_value'], r['useful_life_years'], r['purchase_date'], today))
    return r


def _asset(conn: psycopg.Connection, aid: int, today: date) -> dict:
    a = conn.execute(ASSET_SELECT + ' AND a.asset_id = %s', (aid,)).fetchone()
    if a is None:
        raise HTTPException(404, 'ไม่พบทรัพย์สิน')
    a['maintenance'] = conn.execute("SELECT * FROM asset_maintenance WHERE asset_id = %s ORDER BY maintenance_date DESC, maintenance_id DESC", (aid,)).fetchall()
    a['transfers'] = conn.execute("""SELECT t.*, fe.full_name AS from_emp_name, te.full_name AS to_emp_name, fd.dept_name AS from_dept_name, td.dept_name AS to_dept_name
                                       FROM asset_transfers t LEFT JOIN employees fe ON fe.emp_id = t.from_emp_id LEFT JOIN employees te ON te.emp_id = t.to_emp_id
                                       LEFT JOIN departments fd ON fd.dept_id = t.from_dept_id LEFT JOIN departments td ON td.dept_id = t.to_dept_id
                                      WHERE t.asset_id = %s ORDER BY t.transfer_date DESC, t.transfer_id DESC""", (aid,)).fetchall()
    return _decorate(a, today)


@router.get('/assets', summary='ทะเบียนทรัพย์สินพร้อมค่าเสื่อมราคาจำลอง ณ วันนี้')
def list_assets(status: str | None = Query(default=None, pattern='^(IN_USE|IN_STORAGE|UNDER_REPAIR|DISPOSED)$'), dept_id: int | None = Query(default=None, gt=0),
                conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now), _: CurrentUser = Depends(require_access('asset:view'))):
    sql, params = ASSET_SELECT, {}
    if status:
        sql += ' AND a.status = %(s)s'; params['s'] = status
    if dept_id:
        sql += ' AND a.dept_id = %(d)s'; params['d'] = dept_id
    rows = [_decorate(r, now.date()) for r in conn.execute(sql + ' ORDER BY a.asset_code', params).fetchall()]
    active = [r for r in rows if r['status'] != 'DISPOSED']
    return {'assets': rows, 'total_cost': sum(r['purchase_price'] for r in active), 'total_book_value': sum(r['book_value'] for r in active),
            'categories': conn.execute("SELECT * FROM asset_categories ORDER BY asset_category_id").fetchall()}


@router.get('/assets/lookups', summary='พนักงานที่ทำงานอยู่และแผนก (สำหรับฟอร์มทรัพย์สิน)')
def lookups(conn: psycopg.Connection = Depends(get_conn), _: CurrentUser = Depends(require_access('asset:view'))):
    return {'employees': conn.execute("SELECT emp_id, full_name, dept_id FROM employees WHERE status = 'ACTIVE' AND deleted_at IS NULL ORDER BY emp_id").fetchall(),
            'departments': conn.execute("SELECT dept_id, dept_name FROM departments WHERE is_active ORDER BY dept_id").fetchall()}


@router.get('/assets/{asset_id}', summary='ทรัพย์สิน 1 รายการ พร้อมประวัติซ่อมบำรุงและโอนย้าย')
def get_asset(asset_id: int, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now), _: CurrentUser = Depends(require_access('asset:view'))):
    return _asset(conn, asset_id, now.date())


def _check_emp(conn: psycopg.Connection, emp_id: str | None) -> dict | None:
    if emp_id is None:
        return None
    e = conn.execute("SELECT emp_id, dept_id FROM employees WHERE emp_id = %s AND status = 'ACTIVE' AND deleted_at IS NULL", (emp_id,)).fetchone()
    if e is None:
        raise HTTPException(422, f'ไม่พบพนักงานที่ทำงานอยู่ {emp_id}')
    return e


def _check_dept(conn: psycopg.Connection, dept_id: int | None) -> None:
    if dept_id is not None and conn.execute("SELECT 1 FROM departments WHERE dept_id = %s AND is_active", (dept_id,)).fetchone() is None:
        raise HTTPException(422, 'ไม่พบแผนก')


@router.post('/assets', status_code=201, summary='ขึ้นทะเบียนทรัพย์สิน')
def create_asset(body: AssetIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                 user: CurrentUser = Depends(require_access('asset:create'))):
    if body.purchase_date > now.date():
        raise HTTPException(422, 'วันที่ซื้อต้องไม่อยู่ในอนาคต')
    with map_db_errors(), conn.transaction():
        cat = conn.execute("SELECT default_useful_life_years FROM asset_categories WHERE asset_category_id = %s", (body.asset_category_id,)).fetchone()
        if cat is None:
            raise HTTPException(422, 'ไม่พบหมวดทรัพย์สิน')
        emp = _check_emp(conn, body.custodian_emp_id)
        dept = body.dept_id or (emp['dept_id'] if emp else None)
        _check_dept(conn, dept)
        if body.supplier_id and conn.execute("SELECT 1 FROM suppliers WHERE supplier_id = %s", (body.supplier_id,)).fetchone() is None:
            raise HTTPException(422, 'ไม่พบผู้ขาย')
        code = ledger.next_doc_no(conn, 'assets', body.purchase_date.year)
        aid = conn.execute("""INSERT INTO assets (asset_code, asset_name, asset_category_id, purchase_price, purchase_date, salvage_value, useful_life_years,
                                                  custodian_emp_id, dept_id, supplier_id, status)
                              VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING asset_id""",
                           (code, body.asset_name, body.asset_category_id, to_baht(body.purchase_price), body.purchase_date, to_baht(body.salvage_value),
                            body.useful_life_years or cat['default_useful_life_years'], body.custodian_emp_id, dept, body.supplier_id, body.status)).fetchone()['asset_id']
        audit(conn, request, user, 'CREATE', 'assets', code, new=body.model_dump())
    return _asset(conn, aid, now.date())


def _lock_asset(conn: psycopg.Connection, aid: int) -> dict:
    a = conn.execute("SELECT * FROM assets WHERE asset_id = %s AND deleted_at IS NULL FOR UPDATE", (aid,)).fetchone()
    if a is None:
        raise HTTPException(404, 'ไม่พบทรัพย์สิน')
    if a['status'] == 'DISPOSED':
        raise HTTPException(409, f'ทรัพย์สิน {a["asset_code"]} จำหน่ายแล้ว')
    return a


@router.post('/assets/{asset_id}/maintenance', status_code=201, summary='บันทึกซ่อมบำรุง (เปลี่ยนสถานะพร้อมกันได้)')
def add_maintenance(asset_id: int, body: MaintenanceIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                    user: CurrentUser = Depends(require_access('asset:update'))):
    if body.maintenance_date > now.date():
        raise HTTPException(422, 'วันที่ซ่อมบำรุงต้องไม่อยู่ในอนาคต')
    if body.next_due_date and body.next_due_date <= body.maintenance_date:
        raise HTTPException(422, 'กำหนดครั้งถัดไปต้องหลังวันที่ซ่อมบำรุง')
    with map_db_errors(), conn.transaction():
        a = _lock_asset(conn, asset_id)
        if body.maintenance_date < a['purchase_date']:
            raise HTTPException(422, 'วันที่ซ่อมบำรุงต้องไม่ก่อนวันที่ซื้อ')
        mid = conn.execute("""INSERT INTO asset_maintenance (asset_id, maintenance_date, description, cost, performed_by, next_due_date)
                              VALUES (%s, %s, %s, %s, %s, %s) RETURNING maintenance_id""",
                           (asset_id, body.maintenance_date, body.description, to_baht(body.cost), body.performed_by, body.next_due_date)).fetchone()['maintenance_id']
        if body.set_status and body.set_status != a['status']:
            conn.execute("UPDATE assets SET status = %s WHERE asset_id = %s", (body.set_status, asset_id))
        audit(conn, request, user, 'MAINTENANCE', 'assets', a['asset_code'], old={'status': a['status']},
              new={**body.model_dump(), 'maintenance_id': mid, 'status': body.set_status or a['status']})
    return _asset(conn, asset_id, now.date())


@router.post('/assets/{asset_id}/transfers', status_code=201, summary='โอนย้ายผู้ถือครอง/แผนก (บันทึกประวัติและอัปเดตทรัพย์สินใน transaction เดียว)')
def transfer_asset(asset_id: int, body: TransferIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                   user: CurrentUser = Depends(require_access('asset:update'))):
    if body.transfer_date > now.date():
        raise HTTPException(422, 'วันที่โอนย้ายต้องไม่อยู่ในอนาคต')
    with map_db_errors(), conn.transaction():
        a = _lock_asset(conn, asset_id)
        emp = _check_emp(conn, body.to_emp_id)
        to_dept = body.to_dept_id or (emp['dept_id'] if emp else a['dept_id'])
        _check_dept(conn, to_dept)
        to_emp = body.to_emp_id if body.to_emp_id is not None else (a['custodian_emp_id'] if to_dept == a['dept_id'] else None)
        if to_emp == a['custodian_emp_id'] and to_dept == a['dept_id']:
            raise HTTPException(422, 'ผู้ถือครองและแผนกปลายทางตรงกับปัจจุบัน')
        if body.transfer_date < a['purchase_date']:
            raise HTTPException(422, 'วันที่โอนย้ายต้องไม่ก่อนวันที่ซื้อ')
        last = conn.execute("SELECT max(transfer_date) AS d FROM asset_transfers WHERE asset_id = %s", (asset_id,)).fetchone()['d']
        if last and body.transfer_date < last:
            raise HTTPException(409, f'วันที่โอนย้ายต้องไม่ก่อนการโอนครั้งล่าสุด ({last.isoformat()})')
        tid = conn.execute("""INSERT INTO asset_transfers (asset_id, from_emp_id, to_emp_id, from_dept_id, to_dept_id, transfer_date, reason)
                              VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING transfer_id""",
                           (asset_id, a['custodian_emp_id'], to_emp, a['dept_id'], to_dept, body.transfer_date, body.reason)).fetchone()['transfer_id']
        conn.execute("UPDATE assets SET custodian_emp_id = %s, dept_id = %s WHERE asset_id = %s", (to_emp, to_dept, asset_id))
        audit(conn, request, user, 'TRANSFER', 'assets', a['asset_code'], old={'custodian_emp_id': a['custodian_emp_id'], 'dept_id': a['dept_id']},
              new={'custodian_emp_id': to_emp, 'dept_id': to_dept, 'transfer_id': tid, 'reason': body.reason})
    return _asset(conn, asset_id, now.date())


@router.post('/assets/{asset_id}/dispose', summary='จำหน่ายทรัพย์สิน (DISPOSED แก้ไขต่อไม่ได้)')
def dispose_asset(asset_id: int, body: DisposeIn, request: Request, conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
                  user: CurrentUser = Depends(require_access('asset:update'))):
    with map_db_errors(), conn.transaction():
        a = _lock_asset(conn, asset_id)
        conn.execute("UPDATE assets SET status = 'DISPOSED' WHERE asset_id = %s", (asset_id,))
        audit(conn, request, user, 'DISPOSE', 'assets', a['asset_code'], old={'status': a['status']}, new={'status': 'DISPOSED', 'reason': body.reason})
    return _asset(conn, asset_id, now.date())
