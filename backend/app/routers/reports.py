"""รายงาน (MODULE 15): ดูตัวอย่างและส่งออก CSV (UTF-8 BOM เปิดใน Excel ได้) กรองตามช่วงวันที่ แผนก และสถานะ

- เปิดหน้ารายงานต้องมี report:view และแต่ละรายงานต้องมีสิทธิ์ของโมดูลนั้นเพิ่ม (เช่น รายงานเงินเดือนต้องมี payroll:report)
- ส่งออกไฟล์ต้องมี report:report และบันทึก Audit Log (EXPORT)
- กัน CSV/Formula Injection: ค่าที่ขึ้นต้นด้วย = + - @ หรือ tab ถูกเติม ' นำหน้า
- XLSX/PDF ไม่ได้ทำเพราะต้องติดตั้ง library เพิ่ม (CSV เปิดด้วย Excel/Google Sheets ได้ทันที)
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response

from ..audit import audit
from ..db import get_conn
from ..security import CurrentUser, require_access

router = APIRouter(tags=['reports'])


@dataclass(frozen=True)
class Report:
    title: str
    perms: tuple[str, ...]          # ต้องมีอย่างน้อย 1 สิทธิ์
    sql: str                        # ใช้ %(date_from)s %(date_to)s %(dept_id)s %(status)s (ค่า None = ไม่กรอง)
    columns: tuple[tuple[str, str], ...]
    filters: tuple[str, ...] = ()
    statuses: tuple[str, ...] = ()


D = "(%(dept_id)s::int IS NULL OR {col} = %(dept_id)s::int)"
S = "(%(status)s::text IS NULL OR {col} = %(status)s::text)"
F = "(%(date_from)s::date IS NULL OR {col} >= %(date_from)s::date)"
T = "(%(date_to)s::date IS NULL OR {col} <= %(date_to)s::date)"


def _where(*conds: str) -> str:
    return ' AND '.join(conds)


REPORTS: dict[str, Report] = {
    'employees': Report('รายงานพนักงาน', ('employee:report', 'employee:view'),
        f"""SELECT e.emp_id, e.full_name, p.position_name, d.dept_name, e.employment_type, e.status, e.hire_date, e.termination_date
              FROM employees e JOIN positions p USING (position_id) JOIN departments d ON d.dept_id = e.dept_id
             WHERE e.deleted_at IS NULL AND {_where(D.format(col='e.dept_id'), S.format(col='e.status'), F.format(col='e.hire_date'), T.format(col='e.hire_date'))}
             ORDER BY e.emp_id""",
        (('emp_id', 'รหัส'), ('full_name', 'ชื่อ-นามสกุล'), ('position_name', 'ตำแหน่ง'), ('dept_name', 'แผนก'), ('employment_type', 'ประเภทการจ้าง'),
         ('status', 'สถานะ'), ('hire_date', 'วันเริ่มงาน'), ('termination_date', 'วันพ้นสภาพ')), ('dept', 'status', 'date'), ('ACTIVE', 'SUSPENDED', 'TERMINATED')),
    'salaries': Report('รายงานเงินเดือนปัจจุบัน', ('salary:view',),
        f"""SELECT e.emp_id, e.full_name, d.dept_name, s.base_salary, s.effective_date FROM employees e JOIN departments d ON d.dept_id = e.dept_id
              LEFT JOIN v_current_salary s ON s.emp_id = e.emp_id
             WHERE e.deleted_at IS NULL AND {_where(D.format(col='e.dept_id'), S.format(col='e.status'))} ORDER BY e.emp_id""",
        (('emp_id', 'รหัส'), ('full_name', 'ชื่อ-นามสกุล'), ('dept_name', 'แผนก'), ('base_salary', 'ฐานเงินเดือน'), ('effective_date', 'มีผลตั้งแต่')),
        ('dept', 'status'), ('ACTIVE', 'SUSPENDED', 'TERMINATED')),
    'attendance': Report('รายงานการเข้างาน', ('attendance:report',),
        f"""SELECT a.emp_id, e.full_name, d.dept_name, count(*) AS days, count(*) FILTER (WHERE a.status = 'PRESENT') AS present,
                   count(*) FILTER (WHERE a.status = 'LATE') AS late, count(*) FILTER (WHERE a.status = 'ABSENT') AS absent,
                   count(*) FILTER (WHERE a.status = 'LEAVE') AS leave, sum(a.late_minutes) AS late_minutes, sum(a.ot_minutes) AS ot_minutes
              FROM attendance a JOIN employees e ON e.emp_id = a.emp_id JOIN departments d ON d.dept_id = e.dept_id
             WHERE {_where(D.format(col='e.dept_id'), F.format(col='a.work_date'), T.format(col='a.work_date'))}
             GROUP BY a.emp_id, e.full_name, d.dept_name ORDER BY a.emp_id""",
        (('emp_id', 'รหัส'), ('full_name', 'ชื่อ'), ('dept_name', 'แผนก'), ('days', 'วันที่มีบันทึก'), ('present', 'มาทำงาน'), ('late', 'สาย'),
         ('absent', 'ขาด'), ('leave', 'ลา'), ('late_minutes', 'นาทีสายรวม'), ('ot_minutes', 'นาที OT รวม')), ('dept', 'date')),
    'leave': Report('รายงานการลา', ('leave:report',),
        f"""SELECT r.leave_request_id, r.emp_id, e.full_name, d.dept_name, t.name_th AS leave_type, r.start_date, r.end_date, r.days, r.status
              FROM leave_requests r JOIN employees e ON e.emp_id = r.emp_id JOIN departments d ON d.dept_id = e.dept_id JOIN leave_types t USING (leave_type_id)
             WHERE {_where(D.format(col='e.dept_id'), S.format(col='r.status'), F.format(col='r.start_date'), T.format(col='r.start_date'))}
             ORDER BY r.start_date DESC""",
        (('leave_request_id', 'เลขที่'), ('emp_id', 'รหัส'), ('full_name', 'ชื่อ'), ('dept_name', 'แผนก'), ('leave_type', 'ประเภท'), ('start_date', 'เริ่ม'),
         ('end_date', 'ถึง'), ('days', 'วัน'), ('status', 'สถานะ')), ('dept', 'status', 'date'), ('DRAFT', 'PENDING', 'APPROVED', 'REJECTED', 'CANCELLED')),
    'payroll': Report('รายงานเงินเดือนรายเดือนตามแผนก (จำลอง)', ('payroll:report',),
        f"""SELECT r.period_year, r.period_month, r.status, d.dept_name, count(*) AS employees, sum(p.gross_pay) AS gross_pay,
                   sum(p.social_security) AS social_security, sum(p.withholding_tax) AS withholding_tax, sum(p.net_pay) AS net_pay
              FROM payslips p JOIN payroll_runs r USING (payroll_run_id) JOIN employees e ON e.emp_id = p.emp_id JOIN departments d ON d.dept_id = e.dept_id
             WHERE {_where(D.format(col='e.dept_id'), S.format(col='r.status'), F.format(col='make_date(r.period_year, r.period_month, 1)'),
                           T.format(col='make_date(r.period_year, r.period_month, 1)'))}
             GROUP BY r.payroll_run_id, d.dept_id ORDER BY r.period_year DESC, r.period_month DESC, d.dept_id""",
        (('period_year', 'ปี'), ('period_month', 'เดือน'), ('status', 'สถานะรอบ'), ('dept_name', 'แผนก'), ('employees', 'จำนวนคน'), ('gross_pay', 'รวมรายรับ'),
         ('social_security', 'ประกันสังคม'), ('withholding_tax', 'ภาษีจำลอง'), ('net_pay', 'สุทธิ')), ('dept', 'status', 'date'),
        ('DRAFT', 'CALCULATED', 'APPROVED', 'PAID_SIMULATED')),
    'projects': Report('รายงานโครงการและมูลค่า', ('project:report',),
        f"""SELECT p.project_id, p.project_name, c.company_name, p.status, p.project_value, p.budget_amount, p.progress_pct, p.start_date, p.end_date,
                   (SELECT count(*) FROM v_active_assignments a WHERE a.project_id = p.project_id) AS active_members,
                   (SELECT COALESCE(sum(hours), 0) FROM time_entries x WHERE x.project_id = p.project_id) AS hours_logged
              FROM projects p LEFT JOIN customers c ON c.customer_id = p.customer_id
             WHERE p.deleted_at IS NULL AND {_where(S.format(col='p.status'), F.format(col='p.start_date'), T.format(col='p.start_date'))} ORDER BY p.project_id""",
        (('project_id', 'รหัส'), ('project_name', 'โครงการ'), ('company_name', 'ลูกค้า'), ('status', 'สถานะ'), ('project_value', 'มูลค่า'),
         ('budget_amount', 'งบประมาณ'), ('progress_pct', 'ความคืบหน้า %'), ('start_date', 'เริ่ม'), ('end_date', 'สิ้นสุด'), ('active_members', 'สมาชิกปัจจุบัน'),
         ('hours_logged', 'ชั่วโมงงาน')), ('status', 'date'), ('PLANNING', 'ACTIVE', 'ON_HOLD', 'COMPLETED', 'CANCELLED')),
    'allocation': Report('รายงานการจัดสรรพนักงาน', ('project:report',),
        f"""SELECT e.emp_id, e.full_name, d.dept_name, count(a.assignment_id) AS projects, COALESCE(sum(pa.allocation_pct), 0) AS allocation_pct,
                   string_agg(a.project_id || ' ' || a.role, ', ' ORDER BY a.project_id) AS assignments
              FROM employees e JOIN departments d ON d.dept_id = e.dept_id LEFT JOIN v_active_assignments a ON a.emp_id = e.emp_id
              LEFT JOIN project_assignments pa ON pa.assignment_id = a.assignment_id
             WHERE e.status = 'ACTIVE' AND e.deleted_at IS NULL AND {D.format(col='e.dept_id')}
             GROUP BY e.emp_id, e.full_name, d.dept_name ORDER BY allocation_pct DESC, e.emp_id""",
        (('emp_id', 'รหัส'), ('full_name', 'ชื่อ'), ('dept_name', 'แผนก'), ('projects', 'จำนวนโครงการ'), ('allocation_pct', 'จัดสรรรวม %'),
         ('assignments', 'โครงการ/บทบาท')), ('dept',)),
    'open_tasks': Report('รายงานงานที่ยังไม่เสร็จ', ('project:report', 'task:create'),
        f"""SELECT t.project_id, t.task_id, t.title, e.full_name AS assignee, t.status, t.priority, t.due_date, t.progress_pct
              FROM tasks t LEFT JOIN employees e ON e.emp_id = t.assignee_emp_id
             WHERE t.deleted_at IS NULL AND t.status <> 'DONE' AND {_where(S.format(col='t.status'), F.format(col='t.due_date'), T.format(col='t.due_date'))}
             ORDER BY t.due_date NULLS LAST, t.project_id""",
        (('project_id', 'โครงการ'), ('task_id', 'งาน #'), ('title', 'ชื่องาน'), ('assignee', 'ผู้รับผิดชอบ'), ('status', 'สถานะ'), ('priority', 'ความสำคัญ'),
         ('due_date', 'กำหนดส่ง'), ('progress_pct', 'ความคืบหน้า %')), ('status', 'date'), ('TODO', 'IN_PROGRESS', 'REVIEW')),
    'sales': Report('รายงานยอดขาย (ใบเสนอราคา)', ('crm:report',),
        f"""SELECT q.quotation_no, q.issue_date, c.company_name, q.status, COALESCE((SELECT sum(round(i.quantity * i.unit_price)) FROM quotation_items i
                    WHERE i.quotation_id = q.quotation_id), 0)::bigint AS amount_before_vat, e.full_name AS sales_person
              FROM quotations q JOIN customers c USING (customer_id) LEFT JOIN employees e ON e.emp_id = q.created_by_emp_id
             WHERE {_where(S.format(col='q.status'), F.format(col='q.issue_date'), T.format(col='q.issue_date'))} ORDER BY q.issue_date DESC""",
        (('quotation_no', 'เลขที่'), ('issue_date', 'วันที่'), ('company_name', 'ลูกค้า'), ('status', 'สถานะ'), ('amount_before_vat', 'ยอดก่อน VAT'),
         ('sales_person', 'พนักงานขาย')), ('status', 'date'), ('DRAFT', 'SENT', 'ACCEPTED', 'REJECTED', 'EXPIRED')),
    'customers': Report('รายงานลูกค้า', ('crm:report', 'crm:view'),
        f"""SELECT c.customer_code, c.company_name, c.industry, c.status,
                   (SELECT count(*) FROM projects p WHERE p.customer_id = c.customer_id AND p.deleted_at IS NULL) AS projects,
                   (SELECT COALESCE(sum(k.contract_value), 0) FROM contracts k WHERE k.customer_id = c.customer_id AND k.status IN ('ACTIVE','COMPLETED')) AS contract_value,
                   (SELECT COALESCE(sum(v.outstanding_amount), 0) FROM v_ar_balance v WHERE v.customer_id = c.customer_id) AS outstanding
              FROM customers c WHERE c.deleted_at IS NULL AND {S.format(col='c.status')} ORDER BY c.customer_code""",
        (('customer_code', 'รหัส'), ('company_name', 'บริษัท'), ('industry', 'อุตสาหกรรม'), ('status', 'สถานะ'), ('projects', 'โครงการ'),
         ('contract_value', 'มูลค่าสัญญา'), ('outstanding', 'ลูกหนี้คงค้าง')), ('status',), ('ACTIVE', 'PROSPECT', 'INACTIVE')),
    'income_expense': Report('รายงานรายรับรายจ่ายตามบัญชี (จำลอง)', ('finance:report',),
        f"""SELECT a.account_code, a.account_name, a.account_type,
                   sum(CASE WHEN a.account_type = 'REVENUE' THEN l.credit - l.debit ELSE l.debit - l.credit END) AS amount
              FROM journal_lines l JOIN journal_entries j USING (journal_entry_id) JOIN accounts a USING (account_id)
             WHERE j.status = 'POSTED' AND a.account_type IN ('REVENUE','EXPENSE') AND {_where(F.format(col='j.entry_date'), T.format(col='j.entry_date'))}
             GROUP BY a.account_id ORDER BY a.account_code""",
        (('account_code', 'รหัสบัญชี'), ('account_name', 'ชื่อบัญชี'), ('account_type', 'หมวด'), ('amount', 'จำนวนเงิน')), ('date',)),
    'receivables': Report('รายงานลูกหนี้คงค้าง', ('finance:report',),
        f"""SELECT i.invoice_no, c.company_name, i.issue_date, i.due_date, i.total_amount, v.received_amount, v.outstanding_amount, i.status
              FROM v_ar_balance v JOIN invoices i USING (invoice_id) JOIN customers c ON c.customer_id = i.customer_id
             WHERE {_where(S.format(col='i.status'), F.format(col='i.issue_date'), T.format(col='i.issue_date'))} ORDER BY i.due_date""",
        (('invoice_no', 'เลขที่'), ('company_name', 'ลูกค้า'), ('issue_date', 'วันที่'), ('due_date', 'ครบกำหนด'), ('total_amount', 'ยอดรวม'),
         ('received_amount', 'รับแล้ว'), ('outstanding_amount', 'คงค้าง'), ('status', 'สถานะ')), ('status', 'date'), ('ISSUED', 'PARTIAL', 'PAID', 'OVERDUE')),
    'procurement': Report('รายงานการจัดซื้อ', ('procurement:report',),
        f"""SELECT po.po_no, po.order_date, s.supplier_name, po.status, pr.pr_no,
                   COALESCE((SELECT sum(round(i.quantity * i.unit_price)) FROM purchase_order_items i WHERE i.po_id = po.po_id), 0)::bigint AS amount
              FROM purchase_orders po JOIN suppliers s USING (supplier_id) LEFT JOIN purchase_requisitions pr ON pr.pr_id = po.pr_id
             WHERE {_where(S.format(col='po.status'), F.format(col='po.order_date'), T.format(col='po.order_date'))} ORDER BY po.order_date DESC""",
        (('po_no', 'เลขที่ PO'), ('order_date', 'วันที่'), ('supplier_name', 'ผู้ขาย'), ('status', 'สถานะ'), ('pr_no', 'อ้าง PR'), ('amount', 'ยอดรวม')),
        ('status', 'date'), ('DRAFT', 'APPROVED', 'SENT', 'PARTIAL_RECEIVED', 'RECEIVED', 'CANCELLED')),
    'inventory': Report('รายงานคลังสินค้า', ('inventory:report',),
        """SELECT i.item_code, i.item_name, w.warehouse_code, b.qty_on_hand, i.unit_cost, round(b.qty_on_hand * i.unit_cost)::bigint AS stock_value, i.reorder_level
             FROM v_stock_balance b JOIN inventory_items i USING (item_id) JOIN warehouses w USING (warehouse_id) ORDER BY i.item_code, w.warehouse_code""",
        (('item_code', 'รหัสสินค้า'), ('item_name', 'สินค้า'), ('warehouse_code', 'คลัง'), ('qty_on_hand', 'คงเหลือ'), ('unit_cost', 'ต้นทุน/หน่วย'),
         ('stock_value', 'มูลค่า'), ('reorder_level', 'จุดสั่งซื้อ'))),
    'assets': Report('รายงานทรัพย์สิน', ('asset:report',),
        f"""SELECT a.asset_code, a.asset_name, c.category_name, d.dept_name, e.full_name AS custodian, a.status, a.purchase_date, a.purchase_price,
                   a.useful_life_years FROM assets a JOIN asset_categories c USING (asset_category_id) LEFT JOIN departments d ON d.dept_id = a.dept_id
              LEFT JOIN employees e ON e.emp_id = a.custodian_emp_id
             WHERE a.deleted_at IS NULL AND {_where(D.format(col='a.dept_id'), S.format(col='a.status'))} ORDER BY a.asset_code""",
        (('asset_code', 'รหัส'), ('asset_name', 'ทรัพย์สิน'), ('category_name', 'หมวด'), ('dept_name', 'แผนก'), ('custodian', 'ผู้ถือครอง'), ('status', 'สถานะ'),
         ('purchase_date', 'วันที่ซื้อ'), ('purchase_price', 'ราคาซื้อ'), ('useful_life_years', 'อายุใช้งาน (ปี)')), ('dept', 'status'),
        ('IN_USE', 'IN_STORAGE', 'UNDER_REPAIR', 'DISPOSED')),
    'helpdesk': Report('รายงาน Helpdesk', ('helpdesk:report',),
        f"""SELECT t.ticket_no, t.opened_at::date AS opened, t.category, t.priority, t.status, COALESCE(c.company_name, 'ภายใน') AS source,
                   a.full_name AS assignee, round(EXTRACT(EPOCH FROM (t.resolved_at - t.opened_at)) / 3600.0, 1) AS hours_to_resolve
              FROM support_tickets t LEFT JOIN customers c ON c.customer_id = t.customer_id LEFT JOIN employees a ON a.emp_id = t.assignee_emp_id
             WHERE t.deleted_at IS NULL AND {_where(S.format(col='t.status'), F.format(col='t.opened_at::date'), T.format(col='t.opened_at::date'))}
             ORDER BY t.opened_at DESC""",
        (('ticket_no', 'เลขที่'), ('opened', 'วันที่เปิด'), ('category', 'ประเภทปัญหา'), ('priority', 'ความสำคัญ'), ('status', 'สถานะ'), ('source', 'แหล่งที่มา'),
         ('assignee', 'ผู้รับผิดชอบ'), ('hours_to_resolve', 'ชั่วโมงจนแก้ไข')), ('status', 'date'), ('OPEN', 'IN_PROGRESS', 'WAITING', 'RESOLVED', 'CLOSED')),
}
FORMULA_START = ('=', '+', '-', '@', '\t', '\r')


def allowed(user: CurrentUser, rep: Report) -> bool:
    return any(user.can(p) for p in rep.perms)


def safe_cell(v) -> str:
    if v is None:
        return ''
    s = str(v)
    return "'" + s if s.startswith(FORMULA_START) else s


def _run(conn: psycopg.Connection, user: CurrentUser, key: str, date_from: date | None, date_to: date | None, dept_id: int | None,
         status: str | None, limit: int | None) -> tuple[Report, list[dict]]:
    rep = REPORTS.get(key)
    if rep is None or not allowed(user, rep):
        raise HTTPException(404, 'ไม่พบรายงาน หรือบัญชีนี้ไม่มีสิทธิ์ของโมดูลนี้')
    if date_from and date_to and date_to < date_from:
        raise HTTPException(422, 'date_to ต้องไม่ก่อน date_from')
    if status and status not in rep.statuses:
        raise HTTPException(422, f'สถานะต้องเป็น {", ".join(rep.statuses) or "(รายงานนี้ไม่กรองสถานะ)"}')
    sql = rep.sql + (' LIMIT %(lim)s' if limit else '')
    rows = conn.execute(sql, {'date_from': date_from, 'date_to': date_to, 'dept_id': dept_id, 'status': status, 'lim': limit}).fetchall()
    return rep, rows


@router.get('/reports', summary='รายการรายงานที่บัญชีนี้เปิดได้')
def catalog(conn: psycopg.Connection = Depends(get_conn), user: CurrentUser = Depends(require_access('report:view', employee_only=True))):
    return {'reports': [{'key': k, 'title': r.title, 'filters': list(r.filters), 'statuses': list(r.statuses)} for k, r in REPORTS.items() if allowed(user, r)],
            'can_export': user.can('report:report'),
            'departments': conn.execute("SELECT dept_id, dept_name FROM departments WHERE is_active ORDER BY dept_id").fetchall()}


@router.get('/reports/{key}', summary='ดูตัวอย่างรายงาน (สูงสุด 500 แถว)')
def preview(key: str, date_from: date | None = None, date_to: date | None = None, dept_id: int | None = Query(default=None, gt=0),
            status: str | None = Query(default=None, max_length=20), conn: psycopg.Connection = Depends(get_conn),
            user: CurrentUser = Depends(require_access('report:view', employee_only=True))):
    rep, rows = _run(conn, user, key, date_from, date_to, dept_id, status, 500)
    return {'key': key, 'title': rep.title, 'columns': [{'key': k, 'label': l} for k, l in rep.columns], 'rows': rows, 'count': len(rows)}


@router.get('/reports/{key}/export', summary='ส่งออก CSV (UTF-8 BOM)')
def export(key: str, request: Request, date_from: date | None = None, date_to: date | None = None, dept_id: int | None = Query(default=None, gt=0),
           status: str | None = Query(default=None, max_length=20), conn: psycopg.Connection = Depends(get_conn),
           user: CurrentUser = Depends(require_access('report:report', employee_only=True))):
    rep, rows = _run(conn, user, key, date_from, date_to, dept_id, status, None)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator='\r\n')
    w.writerow([label for _, label in rep.columns])
    for r in rows:
        w.writerow([safe_cell(r[k]) for k, _ in rep.columns])
    with conn.transaction():
        audit(conn, request, user, 'EXPORT', 'reports', key, new={'rows': len(rows), 'date_from': date_from, 'date_to': date_to, 'dept_id': dept_id, 'status': status})
    return Response(('﻿' + buf.getvalue()).encode('utf-8'), media_type='text/csv; charset=utf-8',
                    headers={'Content-Disposition': f'attachment; filename="rmutp-{key}.csv"', 'Cache-Control': 'no-store'})
