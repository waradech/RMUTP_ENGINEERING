"""Executive Dashboard (dashboard:report): ตัวเลขภาพรวมทั้งบริษัทสำหรับผู้บริหาร (กราฟวาดที่หน้าเว็บด้วย SVG)

รายรับ-รายจ่ายมาจากสมุดรายวันที่ POSTED เท่านั้น (รายได้ = เครดิต - เดบิต ของหมวด REVENUE, ค่าใช้จ่าย = เดบิต - เครดิต ของหมวด EXPENSE)
ตัวเลขทั้งหมดเป็นข้อมูลสมมติของระบบจำลอง
"""
from __future__ import annotations

from decimal import Decimal

import psycopg
from fastapi import APIRouter, Depends, Query

from ..clock import get_now, month_bounds
from ..db import get_conn
from ..money import to_baht
from ..security import CurrentUser, require_access
from .assets import depreciation

router = APIRouter(tags=['dashboard'])


@router.get('/dashboard/executive', summary='ข้อมูลภาพรวมผู้บริหาร')
def executive(year: int | None = Query(default=None, ge=2000, le=2200), conn: psycopg.Connection = Depends(get_conn), now=Depends(get_now),
              _: CurrentUser = Depends(require_access('dashboard:report'))):
    today = now.date()
    year = year or today.year
    q = lambda sql, p=None: conn.execute(sql, p or {}).fetchall()            # noqa: E731
    one = lambda sql, p=None: conn.execute(sql, p or {}).fetchone()          # noqa: E731

    monthly = q("""SELECT m AS month,
                          COALESCE(sum(CASE WHEN a.account_type = 'REVENUE' THEN l.credit - l.debit END), 0)::bigint AS revenue,
                          COALESCE(sum(CASE WHEN a.account_type = 'EXPENSE' THEN l.debit - l.credit END), 0)::bigint AS expense
                     FROM generate_series(1, 12) AS m
                     LEFT JOIN journal_entries j ON j.status = 'POSTED' AND EXTRACT(YEAR FROM j.entry_date) = %(y)s AND EXTRACT(MONTH FROM j.entry_date) = m
                     LEFT JOIN journal_lines l ON l.journal_entry_id = j.journal_entry_id
                     LEFT JOIN accounts a ON a.account_id = l.account_id
                    GROUP BY m ORDER BY m""", {'y': year})
    for m in monthly:
        m['profit'] = m['revenue'] - m['expense']
    finance = one("""SELECT (SELECT COALESCE(sum(outstanding_amount), 0) FROM v_ar_balance)::bigint AS ar_outstanding,
                            (SELECT COALESCE(sum(outstanding_amount), 0) FROM v_ap_balance)::bigint AS ap_outstanding,
                            (SELECT COALESCE(sum(l.debit - l.credit), 0) FROM journal_lines l JOIN journal_entries j USING (journal_entry_id)
                              WHERE j.status = 'POSTED' AND l.account_id IN (1100, 1110))::bigint AS cash""")

    projects = q("""SELECT status, count(*)::int AS count, COALESCE(sum(project_value), 0)::bigint AS value FROM projects
                     WHERE deleted_at IS NULL GROUP BY status ORDER BY array_position(ARRAY['PLANNING','ACTIVE','ON_HOLD','COMPLETED','CANCELLED']::varchar[], status)""")
    late = one("""SELECT count(*)::int AS n FROM projects WHERE deleted_at IS NULL AND status IN ('ACTIVE','ON_HOLD','PLANNING')
                   AND end_date IS NOT NULL AND end_date < %(t)s""", {'t': today})['n']
    pipeline = q("""SELECT s AS stage, count(o.opportunity_id)::int AS count, COALESCE(sum(o.expected_value), 0)::bigint AS value,
                           COALESCE(sum(round(o.expected_value * o.probability_pct / 100.0)), 0)::bigint AS weighted
                      FROM unnest(ARRAY['PROSPECT','QUALIFICATION','PROPOSAL','NEGOTIATION','WON','LOST']::varchar[]) WITH ORDINALITY AS st(s, n)
                      LEFT JOIN opportunities o ON o.stage = st.s GROUP BY s, n ORDER BY n""")

    first, last = month_bounds(today.year, today.month)
    attendance = one("""SELECT count(*) FILTER (WHERE status = 'PRESENT')::int AS present, count(*) FILTER (WHERE status = 'LATE')::int AS late,
                               count(*) FILTER (WHERE status = 'ABSENT')::int AS absent, count(*) FILTER (WHERE status = 'LEAVE')::int AS leave,
                               COALESCE(sum(ot_minutes), 0)::int AS ot_minutes
                          FROM attendance WHERE work_date BETWEEN %(f)s AND %(l)s""", {'f': first, 'l': last})
    attendance['month'] = today.strftime('%Y-%m')
    if not any(v for k, v in attendance.items() if k not in ('month',)):            # เดือนนี้ยังไม่มีข้อมูล -> ใช้เดือนล่าสุดที่มี
        latest = one("SELECT max(work_date) AS d FROM attendance WHERE work_date <= %(t)s", {'t': today})['d']
        if latest:
            f2, l2 = month_bounds(latest.year, latest.month)
            attendance = one("""SELECT count(*) FILTER (WHERE status = 'PRESENT')::int AS present, count(*) FILTER (WHERE status = 'LATE')::int AS late,
                                       count(*) FILTER (WHERE status = 'ABSENT')::int AS absent, count(*) FILTER (WHERE status = 'LEAVE')::int AS leave,
                                       COALESCE(sum(ot_minutes), 0)::int AS ot_minutes FROM attendance WHERE work_date BETWEEN %(f)s AND %(l)s""", {'f': f2, 'l': l2})
            attendance['month'] = latest.strftime('%Y-%m')
    leave = q("""SELECT t.name_th AS leave_type, COALESCE(sum(r.days), 0) AS days, count(r.leave_request_id)::int AS requests
                   FROM leave_types t LEFT JOIN leave_requests r ON r.leave_type_id = t.leave_type_id AND r.status = 'APPROVED'
                    AND EXTRACT(YEAR FROM r.start_date) = %(y)s GROUP BY t.leave_type_id, t.name_th ORDER BY t.leave_type_id""", {'y': year})
    headcount = q("""SELECT d.dept_name AS department, count(e.emp_id)::int AS employees FROM departments d
                       LEFT JOIN employees e ON e.dept_id = d.dept_id AND e.status = 'ACTIVE' AND e.deleted_at IS NULL
                      WHERE d.is_active GROUP BY d.dept_id ORDER BY d.dept_id""")

    stock_rows = q("""SELECT i.unit_cost, i.reorder_level, COALESCE(sum(b.qty_on_hand), 0) AS qty FROM inventory_items i
                       LEFT JOIN v_stock_balance b ON b.item_id = i.item_id WHERE i.is_active AND i.deleted_at IS NULL GROUP BY i.item_id""")
    inventory = {'value': sum(to_baht(Decimal(r['qty']) * Decimal(r['unit_cost'])) for r in stock_rows), 'items': len(stock_rows),
                 'below_reorder': sum(1 for r in stock_rows if Decimal(r['qty']) <= Decimal(r['reorder_level']))}
    asset_rows = q("SELECT purchase_price, salvage_value, useful_life_years, purchase_date, status FROM assets WHERE deleted_at IS NULL AND status <> 'DISPOSED'")
    assets = {'count': len(asset_rows), 'cost': sum(a['purchase_price'] for a in asset_rows),
              'book_value': sum(depreciation(a['purchase_price'], a['salvage_value'], a['useful_life_years'], a['purchase_date'], today)['book_value'] for a in asset_rows),
              'under_repair': sum(1 for a in asset_rows if a['status'] == 'UNDER_REPAIR')}
    payroll = one("""SELECT r.period_year, r.period_month, r.status, count(p.payslip_id)::int AS employees,
                            COALESCE(sum(p.gross_pay), 0)::bigint AS gross, COALESCE(sum(p.net_pay), 0)::bigint AS net
                       FROM payroll_runs r LEFT JOIN payslips p USING (payroll_run_id)
                      GROUP BY r.payroll_run_id ORDER BY r.period_year DESC, r.period_month DESC LIMIT 1""")
    helpdesk = q("""SELECT priority, count(*)::int AS open FROM support_tickets WHERE deleted_at IS NULL AND status NOT IN ('RESOLVED','CLOSED')
                     GROUP BY priority ORDER BY array_position(ARRAY['URGENT','HIGH','MEDIUM','LOW']::varchar[], priority)""")
    approvals = one("SELECT count(*)::int AS n FROM approval_requests WHERE status = 'PENDING'")['n']

    revenue = sum(m['revenue'] for m in monthly)
    expense = sum(m['expense'] for m in monthly)
    return {'year': year, 'today': today, 'disclaimer': 'ข้อมูลสมมติของระบบจำลองเพื่อการศึกษา',
            'kpi': {'revenue': revenue, 'expense': expense, 'profit': revenue - expense, **finance,
                    'employees': sum(h['employees'] for h in headcount), 'active_projects': next((p['count'] for p in projects if p['status'] == 'ACTIVE'), 0),
                    'late_projects': late, 'pending_approvals': approvals,
                    'open_pipeline': sum(p['value'] for p in pipeline if p['stage'] not in ('WON', 'LOST'))},
            'monthly': monthly, 'projects': projects, 'pipeline': pipeline, 'attendance': attendance, 'leave': leave, 'headcount': headcount,
            'inventory': inventory, 'assets': assets, 'payroll': payroll, 'helpdesk': helpdesk}
