"""HRM: ประวัติการเปลี่ยนตำแหน่ง / ย้ายแผนก (employee_position_history, employee_department_history)

- GET  /employees/{emp_id}/history    ดูประวัติ (employee:view) ประวัติเงินเดือนแสดงเฉพาะผู้มี salary:view
- POST /employees/{emp_id}/transfers  เปลี่ยนตำแหน่งและ/หรือย้ายแผนก (employee:update)
  เพิ่มแถวประวัติใหม่เสมอ (ไม่แก้ประวัติเดิม) และอัปเดต employees.position_id / dept_id ใน transaction เดียวกัน
  effective_date ต้องไม่อยู่ในอนาคต และต้องหลังรายการประวัติล่าสุด (กันประวัติย้อนหลังที่ทำให้ตำแหน่งปัจจุบันผิด)
"""
from __future__ import annotations

from datetime import date

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, model_validator

from ..audit import audit
from ..clock import get_now
from ..db import get_conn
from ..errors import map_db_errors
from ..schemas import Strict
from ..security import CurrentUser, require_access
from .employees import _check_emp_id, _not_found

router = APIRouter(tags=['hrm'])


class TransferIn(Strict):
    position_id: int | None = Field(default=None, gt=0, description='ตำแหน่งใหม่ (ไม่ระบุ = คงเดิม)')
    dept_id: int | None = Field(default=None, gt=0, description='แผนกใหม่ (ไม่ระบุ = คงเดิม)')
    effective_date: date
    note: str | None = Field(default=None, max_length=200)

    @model_validator(mode='after')
    def need_change(self):
        if self.position_id is None and self.dept_id is None:
            raise ValueError('ต้องระบุตำแหน่งใหม่หรือแผนกใหม่อย่างน้อย 1 อย่าง')
        return self


class HistoryItem(BaseModel):
    history_id: int
    effective_date: date
    item_id: int
    name: str
    note: str | None = None


class SalaryHistoryItem(BaseModel):
    salary_id: int
    base_salary: int
    effective_date: date
    reason: str | None = None


class HistoryOut(BaseModel):
    emp_id: str
    full_name: str
    position_id: int
    position: str
    dept_id: int
    department: str
    hire_date: date
    position_history: list[HistoryItem]
    department_history: list[HistoryItem]
    salary_history: list[SalaryHistoryItem] | None = Field(description='null = บัญชีนี้ไม่มีสิทธิ์ salary:view')


def _history(conn: psycopg.Connection, emp_id: str, with_salary: bool) -> dict:
    emp = conn.execute("""SELECT e.emp_id, e.full_name, e.position_id, p.position_name AS position, e.dept_id, d.dept_name AS department, e.hire_date
                            FROM employees e JOIN positions p USING (position_id) JOIN departments d ON d.dept_id = e.dept_id
                           WHERE e.emp_id = %s AND e.deleted_at IS NULL""", (emp_id,)).fetchone()
    if emp is None:
        raise _not_found()
    emp['position_history'] = conn.execute(
        """SELECT h.history_id, h.effective_date, h.position_id AS item_id, p.position_name AS name, h.note
             FROM employee_position_history h JOIN positions p USING (position_id)
            WHERE h.emp_id = %s ORDER BY h.effective_date DESC""", (emp_id,)).fetchall()
    emp['department_history'] = conn.execute(
        """SELECT h.history_id, h.effective_date, h.dept_id AS item_id, d.dept_name AS name, h.note
             FROM employee_department_history h JOIN departments d USING (dept_id)
            WHERE h.emp_id = %s ORDER BY h.effective_date DESC""", (emp_id,)).fetchall()
    emp['salary_history'] = conn.execute(
        "SELECT salary_id, base_salary, effective_date, reason FROM salaries WHERE emp_id = %s ORDER BY effective_date DESC",
        (emp_id,)).fetchall() if with_salary else None
    return emp


@router.get('/employees/{emp_id}/history', response_model=HistoryOut, summary='ประวัติการเปลี่ยนตำแหน่ง ย้ายแผนก (และเงินเดือนถ้ามีสิทธิ์)')
def employee_history(emp_id: str, conn: psycopg.Connection = Depends(get_conn),
                     user: CurrentUser = Depends(require_access('employee:view', employee_only=True))):
    _check_emp_id(emp_id)
    return _history(conn, emp_id, with_salary=user.can('salary:view'))


@router.post('/employees/{emp_id}/transfers', response_model=HistoryOut, status_code=201, summary='เปลี่ยนตำแหน่ง / ย้ายแผนก')
def transfer_employee(emp_id: str, body: TransferIn, request: Request, conn: psycopg.Connection = Depends(get_conn),
                      now=Depends(get_now), user: CurrentUser = Depends(require_access('employee:update', employee_only=True))):
    _check_emp_id(emp_id)
    if body.effective_date > now.date():
        raise HTTPException(422, 'effective_date ต้องไม่อยู่ในอนาคต (บันทึกเมื่อการเปลี่ยนแปลงมีผลแล้ว)')
    with map_db_errors(), conn.transaction():
        emp = conn.execute("SELECT position_id, dept_id, hire_date, status FROM employees WHERE emp_id = %s AND deleted_at IS NULL FOR NO KEY UPDATE",
                           (emp_id,)).fetchone()
        if emp is None:
            raise _not_found()
        if emp['status'] == 'TERMINATED':
            raise HTTPException(409, 'พนักงานพ้นสภาพแล้ว เปลี่ยนตำแหน่งหรือย้ายแผนกไม่ได้')
        if body.effective_date < emp['hire_date']:
            raise HTTPException(422, 'effective_date ต้องไม่ก่อนวันเริ่มงาน')
        changes, old, new = [], {}, {}
        if body.position_id is not None and body.position_id != emp['position_id']:
            if conn.execute("SELECT 1 FROM positions WHERE position_id = %s AND is_active", (body.position_id,)).fetchone() is None:
                raise HTTPException(422, f'ไม่พบตำแหน่ง position_id = {body.position_id}')
            changes.append(('employee_position_history', 'position_id', body.position_id))
        if body.dept_id is not None and body.dept_id != emp['dept_id']:
            if conn.execute("SELECT 1 FROM departments WHERE dept_id = %s AND is_active AND deleted_at IS NULL", (body.dept_id,)).fetchone() is None:
                raise HTTPException(422, f'ไม่พบแผนก dept_id = {body.dept_id}')
            changes.append(('employee_department_history', 'dept_id', body.dept_id))
        if not changes:
            raise HTTPException(422, 'ตำแหน่งและแผนกที่ระบุตรงกับปัจจุบันอยู่แล้ว')
        for table, col, value in changes:                   # table/col มาจากรายการคงที่ด้านบน
            last = conn.execute(f"SELECT max(effective_date) AS d FROM {table} WHERE emp_id = %s", (emp_id,)).fetchone()['d']
            if last is not None and body.effective_date <= last:
                raise HTTPException(409, f'effective_date ต้องหลังประวัติล่าสุด ({last.isoformat()})')
            conn.execute(f"INSERT INTO {table} (emp_id, {col}, effective_date, note) VALUES (%s, %s, %s, %s)",
                         (emp_id, value, body.effective_date, body.note))
            conn.execute(f"UPDATE employees SET {col} = %s WHERE emp_id = %s", (value, emp_id))
            old[col], new[col] = emp[col], value
        new.update(effective_date=body.effective_date, note=body.note)
        audit(conn, request, user, 'TRANSFER', 'employees', emp_id, old=old, new=new)
    return _history(conn, emp_id, with_salary=user.can('salary:view'))
