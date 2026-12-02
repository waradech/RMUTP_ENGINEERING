SET client_encoding = 'UTF8';
-- RMUTP ENGINEERING | รายงานหลังโหลด demo_modules_data.sql (อ่านอย่างเดียว ไม่แก้ข้อมูล)
-- วิธีรัน: psql -d rmutp_engineering_demo -X -f tests/db/report_demo_modules.sql
\pset pager off
\echo '=== M1: จำนวนแถวรายโมดูล ==='
SELECT m.module, m.tbl AS table_name, m.n AS row_count FROM (VALUES
  ('Workflow', 'approval_requests', (SELECT count(*) FROM approval_requests)), ('Workflow', 'approval_actions', (SELECT count(*) FROM approval_actions)),
  ('Attendance', 'employee_shifts', (SELECT count(*) FROM employee_shifts)), ('Attendance', 'attendance', (SELECT count(*) FROM attendance)),
  ('Attendance', 'holidays', (SELECT count(*) FROM holidays)),
  ('Leave', 'leave_balances', (SELECT count(*) FROM leave_balances)), ('Leave', 'leave_requests', (SELECT count(*) FROM leave_requests)),
  ('Payroll', 'payroll_runs', (SELECT count(*) FROM payroll_runs)), ('Payroll', 'payroll_adjustments', (SELECT count(*) FROM payroll_adjustments)),
  ('Payroll', 'payslips', (SELECT count(*) FROM payslips)),
  ('Project', 'milestones', (SELECT count(*) FROM milestones)), ('Project', 'tasks', (SELECT count(*) FROM tasks)), ('Project', 'time_entries', (SELECT count(*) FROM time_entries)),
  ('CRM', 'customer_contacts', (SELECT count(*) FROM customer_contacts)), ('CRM', 'leads', (SELECT count(*) FROM leads)),
  ('CRM', 'opportunities', (SELECT count(*) FROM opportunities)), ('CRM', 'services_catalog', (SELECT count(*) FROM services_catalog)),
  ('CRM', 'quotations', (SELECT count(*) FROM quotations)), ('CRM', 'quotation_items', (SELECT count(*) FROM quotation_items)),
  ('CRM', 'contracts', (SELECT count(*) FROM contracts)), ('CRM', 'interaction_logs', (SELECT count(*) FROM interaction_logs)),
  ('Finance', 'invoices', (SELECT count(*) FROM invoices)), ('Finance', 'receipts', (SELECT count(*) FROM receipts)),
  ('Finance', 'bills', (SELECT count(*) FROM bills)), ('Finance', 'payment_vouchers', (SELECT count(*) FROM payment_vouchers)),
  ('Finance', 'expenses', (SELECT count(*) FROM expenses)), ('Finance', 'journal_entries', (SELECT count(*) FROM journal_entries)),
  ('Finance', 'journal_lines', (SELECT count(*) FROM journal_lines)),
  ('Procurement', 'suppliers', (SELECT count(*) FROM suppliers)), ('Procurement', 'purchase_requisitions', (SELECT count(*) FROM purchase_requisitions)),
  ('Procurement', 'purchase_orders', (SELECT count(*) FROM purchase_orders)), ('Procurement', 'goods_receipts', (SELECT count(*) FROM goods_receipts)),
  ('Inventory', 'inventory_items', (SELECT count(*) FROM inventory_items)), ('Inventory', 'warehouses', (SELECT count(*) FROM warehouses)),
  ('Inventory', 'stock_transactions', (SELECT count(*) FROM stock_transactions)), ('Inventory', 'stock_counts', (SELECT count(*) FROM stock_counts)),
  ('Asset', 'assets', (SELECT count(*) FROM assets)), ('Asset', 'asset_maintenance', (SELECT count(*) FROM asset_maintenance)),
  ('Asset', 'asset_transfers', (SELECT count(*) FROM asset_transfers)),
  ('Document', 'documents', (SELECT count(*) FROM documents)), ('Document', 'document_versions', (SELECT count(*) FROM document_versions)),
  ('Helpdesk', 'support_tickets', (SELECT count(*) FROM support_tickets)), ('Helpdesk', 'ticket_comments', (SELECT count(*) FROM ticket_comments)),
  ('Communication', 'announcements', (SELECT count(*) FROM announcements)), ('Communication', 'notifications', (SELECT count(*) FROM notifications)),
  ('Admin', 'login_history', (SELECT count(*) FROM login_history)), ('Admin', 'audit_logs', (SELECT count(*) FROM audit_logs)),
  ('Admin', 'backup_logs', (SELECT count(*) FROM backup_logs)), ('Admin', 'system_settings', (SELECT count(*) FROM system_settings))
) AS m(module, tbl, n);

\echo '=== M2: Workflow แยกประเภทและสถานะ ==='
SELECT w.workflow_code, count(*) FILTER (WHERE r.status = 'APPROVED') AS approved, count(*) FILTER (WHERE r.status = 'PENDING') AS pending,
       count(*) FILTER (WHERE r.status = 'REJECTED') AS rejected, count(*) FILTER (WHERE r.status = 'RETURNED') AS returned,
       count(*) FILTER (WHERE r.status = 'CANCELLED') AS cancelled
FROM approval_workflows w LEFT JOIN approval_requests r ON r.workflow_id = w.workflow_id GROUP BY w.workflow_id, w.workflow_code ORDER BY w.workflow_id;

\echo '=== M3: Attendance 11/2026 และวันลา ==='
SELECT status, count(*) AS records, sum(late_minutes) AS late_min, sum(ot_minutes) AS ot_min FROM attendance GROUP BY status ORDER BY status;
SELECT lt.leave_code, count(*) FILTER (WHERE r.status = 'APPROVED') AS approved, sum(r.days) FILTER (WHERE r.status = 'APPROVED') AS approved_days,
       count(*) FILTER (WHERE r.status <> 'APPROVED') AS other_status
FROM leave_types lt LEFT JOIN leave_requests r ON r.leave_type_id = lt.leave_type_id GROUP BY lt.leave_type_id, lt.leave_code ORDER BY lt.leave_type_id;

\echo '=== M4: Payroll ==='
SELECT pr.period_year || '-' || lpad(pr.period_month::text, 2, '0') AS period, pr.status, pr.approved_at IS NOT NULL AS has_approved_at,
       count(ps.*) AS payslips, sum(ps.gross_pay) AS gross, sum(ps.social_security) AS sso, sum(ps.withholding_tax) AS tax, sum(ps.net_pay) AS net
FROM payroll_runs pr LEFT JOIN payslips ps USING (payroll_run_id) GROUP BY pr.payroll_run_id ORDER BY pr.payroll_run_id;

\echo '=== M5: บัญชี (เฉพาะ POSTED) และยอดคงค้าง ==='
SELECT a.account_type, sum(jl.debit) AS debit, sum(jl.credit) AS credit
FROM journal_lines jl JOIN journal_entries je USING (journal_entry_id) JOIN accounts a USING (account_id)
WHERE je.status = 'POSTED' GROUP BY a.account_type ORDER BY a.account_type;
SELECT (SELECT sum(credit) - sum(debit) FROM journal_lines jl JOIN journal_entries je USING (journal_entry_id) JOIN accounts a USING (account_id) WHERE je.status = 'POSTED' AND a.account_type = 'REVENUE') AS revenue_2026,
       (SELECT sum(debit) - sum(credit) FROM journal_lines jl JOIN journal_entries je USING (journal_entry_id) JOIN accounts a USING (account_id) WHERE je.status = 'POSTED' AND a.account_type = 'EXPENSE') AS expense_2026,
       (SELECT sum(outstanding_amount) FROM v_ar_balance) AS ar_outstanding, (SELECT sum(outstanding_amount) FROM v_ap_balance) AS ap_outstanding,
       (SELECT count(*) FROM journal_entries WHERE source_type = 'REVERSAL' AND status = 'POSTED') AS reversals,
       (SELECT count(*) FROM journal_entries WHERE status = 'DRAFT') AS draft_entries;

\echo '=== M6: คลังสินค้า ==='
SELECT i.item_code, i.item_name, COALESCE(sum(b.qty_on_hand), 0) AS on_hand, i.reorder_level,
       CASE WHEN COALESCE(sum(b.qty_on_hand), 0) < i.reorder_level THEN 'ต่ำกว่าจุดสั่งซื้อ' ELSE '' END AS alert
FROM inventory_items i LEFT JOIN v_stock_balance b USING (item_id) GROUP BY i.item_id ORDER BY i.item_id;

\echo '=== M7: ตรวจความสอดคล้องข้ามโมดูล (ทุกค่าต้องเป็น 0) ==='
SELECT
  (SELECT abs(sum(debit) - sum(credit)) FROM journal_lines jl JOIN journal_entries je USING (journal_entry_id) WHERE je.status = 'POSTED') AS ledger_imbalance,
  (SELECT count(*) FROM v_stock_balance WHERE qty_on_hand < 0) AS negative_stock,
  (SELECT count(*) FROM v_leave_balance WHERE remaining_days < 0) AS negative_leave_balance,
  (SELECT count(*) FROM approval_requests ar WHERE NOT EXISTS (SELECT 1 FROM approval_actions aa WHERE aa.approval_request_id = ar.approval_request_id AND aa.action = 'SUBMIT')) AS requests_without_submit,
  (SELECT count(*) FROM leave_requests l WHERE l.status <> 'DRAFT' AND l.approval_request_id IS NULL) AS leave_without_approval,
  (SELECT count(*) FROM support_tickets t JOIN users u ON u.user_id = t.reporter_user_id WHERE t.customer_id IS NOT NULL AND u.customer_id IS DISTINCT FROM t.customer_id) AS cross_customer_tickets,
  (SELECT count(*) FROM time_entries t WHERE NOT EXISTS (SELECT 1 FROM project_assignments a WHERE a.emp_id = t.emp_id AND a.project_id = t.project_id AND a.assigned_date <= t.work_date AND (a.end_date IS NULL OR t.work_date <= a.end_date))) AS time_outside_assignment,
  (SELECT count(*) FROM journal_entries WHERE status = 'POSTED' AND NOT EXISTS (SELECT 1 FROM fiscal_years f WHERE entry_date BETWEEN f.start_date AND f.end_date AND NOT f.is_closed)) AS posted_outside_open_year;
