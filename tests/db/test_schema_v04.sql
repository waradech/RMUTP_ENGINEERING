SET client_encoding = 'UTF8';
\set ON_ERROR_STOP on
\pset pager off
-- RMUTP ENGINEERING | Schema v0.4 real tests (Change Log ส่วนที่ 5 ข้อ 5-7, 9-15)
-- รันบน rmutp_engineering_test เท่านั้น ทั้งหมดอยู่ใน transaction เดียวและ ROLLBACK ตอนจบ (ฐานกลับเป็น schema-only)
-- ต้องรันบนฐานที่มี schema v0.4 แต่ยังไม่มีข้อมูล (ไม่ใช่ฐาน demo)
-- วิธีรัน: tests/db/run_db_tests.ps1  (หรือ psql -d rmutp_engineering_test -X -q -f tests/db/test_schema_v04.sql)
-- ผลที่คาด: total_fail = 0
BEGIN;

CREATE TEMP TABLE t_results (seq serial, test text, name text, ok boolean, detail text);
CREATE FUNCTION pg_temp.ok(t text, n text, cond boolean, d text DEFAULT '') RETURNS void
  LANGUAGE sql AS $$ INSERT INTO t_results(test, name, ok, detail) VALUES (t, n, COALESCE(cond, false), d) $$;
CREATE FUNCTION pg_temp.expect_ok(t text, n text, q text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  EXECUTE q;
  PERFORM pg_temp.ok(t, n, true, 'ok');
EXCEPTION WHEN OTHERS THEN
  PERFORM pg_temp.ok(t, n, false, 'UNEXPECTED ' || SQLSTATE || ' ' || SQLERRM);
END $$;
CREATE FUNCTION pg_temp.expect_err(t text, n text, q text, st text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  EXECUTE q;
  PERFORM pg_temp.ok(t, n, false, 'NO ERROR RAISED');
EXCEPTION WHEN OTHERS THEN
  PERFORM pg_temp.ok(t, n, SQLSTATE = st, SQLSTATE || ' ' || SQLERRM);
END $$;
-- ตรวจทั้ง SQLSTATE และข้อความ error (ILIKE pattern)
CREATE FUNCTION pg_temp.expect_err_msg(t text, n text, q text, st text, msg_like text) RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  EXECUTE q;
  PERFORM pg_temp.ok(t, n, false, 'NO ERROR RAISED');
EXCEPTION WHEN OTHERS THEN
  PERFORM pg_temp.ok(t, n, SQLSTATE = st AND SQLERRM ILIKE msg_like, SQLSTATE || ' ' || SQLERRM);
END $$;
CREATE FUNCTION pg_temp.plan_text(q text) RETURNS text LANGUAGE plpgsql AS $$
DECLARE r record; s text := '';
BEGIN
  FOR r IN EXECUTE 'EXPLAIN ' || q LOOP s := s || r."QUERY PLAN" || ' / '; END LOOP;
  RETURN s;
END $$;

-- ---------------- fixtures ----------------
INSERT INTO positions (position_id, position_name) VALUES (9001, 'Developer'), (9002, 'Manager');
INSERT INTO departments (dept_id, dept_code, dept_name) VALUES (9001, 'ITX', 'ฝ่ายไอทีทดสอบ');
INSERT INTO employees (emp_id, full_name, position_id, dept_id, hire_date) VALUES
  ('E901', 'ทดสอบ หนึ่ง', 9001, 9001, '2024-01-01'),
  ('E902', 'ทดสอบ สอง',  9001, 9001, '2024-01-01'),
  ('E903', 'ทดสอบ สาม',  9002, 9001, '2024-01-01');
INSERT INTO customers (customer_id, customer_code, company_name) VALUES (9001, 'C901', 'ลูกค้า ก'), (9002, 'C902', 'ลูกค้า ข');
INSERT INTO users (user_id, username, password_hash, emp_id) VALUES (9001, 'tester1', 'x', 'E901');
INSERT INTO projects (project_id, project_name, customer_id, project_value, status) VALUES
  ('P901', 'โครงการ A', 9001, 1000000, 'ACTIVE'),
  ('P902', 'โครงการ B', 9001, 2000000, 'ACTIVE'),
  ('P903', 'โครงการ C', 9002, 300, 'COMPLETED'),
  ('P904', 'โครงการ D', 9002, 400, 'CANCELLED');
INSERT INTO projects (project_id, project_name, project_value, status, deleted_at) VALUES ('P905', 'โครงการ E', 500, 'ACTIVE', now());
INSERT INTO accounts (account_id, account_code, account_name, account_type, is_postable, is_active) VALUES
  (9001, '1000', 'เงินสด', 'ASSET', true, true),
  (9002, '4000', 'รายได้', 'REVENUE', true, true),
  (9003, '9000', 'บัญชีคุม', 'ASSET', false, true),
  (9004, '9100', 'บัญชีปิดแล้ว', 'ASSET', true, false);
INSERT INTO fiscal_years (fiscal_year_id, year_no, start_date, end_date, is_current, is_closed) VALUES
  (901, 2026, '2026-01-01', '2026-12-31', true, false),
  (902, 2025, '2025-01-01', '2025-12-31', false, true);

-- ================= T05 salaries =================
SELECT pg_temp.expect_ok('T05', 'INSERT เงินเดือนใหม่ (อดีต/ปัจจุบัน/อนาคต)',
  $q$INSERT INTO salaries (emp_id, base_salary, effective_date) VALUES
     ('E901', 30000, DATE '2025-01-01'), ('E901', 35000, CURRENT_DATE - 1), ('E901', 99000, CURRENT_DATE + 30)$q$);
SELECT pg_temp.expect_err('T05', 'UPDATE salaries ถูกปฏิเสธ', $q$UPDATE salaries SET base_salary = 1 WHERE emp_id = 'E901'$q$, 'P0001');
SELECT pg_temp.expect_err('T05', 'DELETE salaries ถูกปฏิเสธ', $q$DELETE FROM salaries WHERE emp_id = 'E901'$q$, 'P0001');
SELECT pg_temp.expect_err('T05', 'TRUNCATE salaries ถูกปฏิเสธ', $q$TRUNCATE salaries$q$, 'P0001');
SELECT pg_temp.ok('T05', 'v_current_salary = 35000 (ไม่นับ effective_date อนาคต)',
  (SELECT base_salary FROM v_current_salary WHERE emp_id = 'E901') = 35000,
  'base_salary=' || (SELECT base_salary FROM v_current_salary WHERE emp_id = 'E901') || ', CURRENT_DATE=' || CURRENT_DATE || ', TimeZone=' || current_setting('TimeZone'));
SELECT pg_temp.ok('T05', 'พนักงานไม่มีเงินเดือน ไม่อยู่ใน v_current_salary (API ใช้ LEFT JOIN ได้ null)',
  NOT EXISTS (SELECT 1 FROM v_current_salary WHERE emp_id = 'E902'));

-- ================= T06 no delete / no truncate =================
SELECT pg_temp.expect_err('T06', 'DELETE users ถูกปฏิเสธ', $q$DELETE FROM users WHERE user_id = 9001$q$, 'P0001');
SELECT pg_temp.expect_err('T06', 'DELETE employees ถูกปฏิเสธ', $q$DELETE FROM employees WHERE emp_id = 'E903'$q$, 'P0001');
SELECT pg_temp.expect_err('T06', 'TRUNCATE customers CASCADE (ลามไป users/projects) ถูกปฏิเสธ', $q$TRUNCATE customers CASCADE$q$, 'P0001');
SELECT pg_temp.expect_err('T06', 'TRUNCATE users CASCADE',               $q$TRUNCATE users CASCADE$q$, 'P0001');
SELECT pg_temp.expect_err('T06', 'TRUNCATE employees CASCADE',           $q$TRUNCATE employees CASCADE$q$, 'P0001');
SELECT pg_temp.expect_err('T06', 'TRUNCATE salaries CASCADE',            $q$TRUNCATE salaries CASCADE$q$, 'P0001');
SELECT pg_temp.expect_err('T06', 'TRUNCATE projects CASCADE',            $q$TRUNCATE projects CASCADE$q$, 'P0001');
SELECT pg_temp.expect_err('T06', 'TRUNCATE project_assignments CASCADE', $q$TRUNCATE project_assignments CASCADE$q$, 'P0001');
SELECT pg_temp.expect_err('T06', 'TRUNCATE audit_logs',                  $q$TRUNCATE audit_logs$q$, 'P0001');
SELECT pg_temp.expect_err('T06', 'TRUNCATE login_history',               $q$TRUNCATE login_history$q$, 'P0001');
SELECT pg_temp.expect_err('T06', 'TRUNCATE approval_actions',            $q$TRUNCATE approval_actions$q$, 'P0001');
SELECT pg_temp.expect_err('T06', 'TRUNCATE stock_transactions',          $q$TRUNCATE stock_transactions$q$, 'P0001');
SELECT pg_temp.expect_err('T06', 'TRUNCATE journal_entries CASCADE',     $q$TRUNCATE journal_entries CASCADE$q$, 'P0001');
SELECT pg_temp.expect_err('T06', 'TRUNCATE journal_lines',               $q$TRUNCATE journal_lines$q$, 'P0001');
SELECT pg_temp.ok('T06', 'ข้อมูลยังอยู่ครบหลังความพยายาม TRUNCATE',
  (SELECT count(*) FROM employees WHERE emp_id LIKE 'E9%') = 3 AND (SELECT count(*) FROM users WHERE user_id = 9001) = 1);

-- ================= T07 journal =================
SELECT pg_temp.expect_err('T07', 'INSERT สมุดรายวันเป็น POSTED ถูกปฏิเสธ',
  $q$INSERT INTO journal_entries (entry_no, entry_date, description, status, posted_at) VALUES ('JT-A', '2026-06-01', 'x', 'POSTED', now())$q$, 'P0001');
INSERT INTO journal_entries (journal_entry_id, entry_no, entry_date, description) VALUES
  (9001, 'JT-1', '2026-06-01', 'สมดุล'), (9002, 'JT-2', '2026-06-01', 'ไม่สมดุล'), (9003, 'JT-3', '2027-01-05', 'นอกปีงบ'),
  (9004, 'JT-4', '2025-06-01', 'ปีปิดแล้ว'), (9005, 'JT-5', '2026-06-02', 'สมดุล 2'), (9006, 'JT-E', '2026-06-01', 'ไม่มีบรรทัด'),
  (9007, 'JT-D', '2026-06-01', 'DRAFT จะลบ');
INSERT INTO journal_lines (journal_entry_id, account_id, debit, credit) VALUES
  (9001, 9001, 1000, 0), (9001, 9002, 0, 1000),
  (9002, 9001, 1000, 0), (9002, 9002, 0, 900),
  (9003, 9001, 10, 0),   (9003, 9002, 0, 10),
  (9004, 9001, 10, 0),   (9004, 9002, 0, 10),
  (9005, 9001, 700, 0),  (9005, 9002, 0, 700),
  (9007, 9001, 5, 0),    (9007, 9002, 0, 5);
SELECT pg_temp.expect_err('T07', 'POST ไม่สมดุลถูกปฏิเสธ', $q$UPDATE journal_entries SET status = 'POSTED' WHERE journal_entry_id = 9002$q$, 'P0001');
SELECT pg_temp.expect_err('T07', 'POST ที่ไม่มีบรรทัดถูกปฏิเสธ', $q$UPDATE journal_entries SET status = 'POSTED' WHERE journal_entry_id = 9006$q$, 'P0001');
SELECT pg_temp.expect_err('T07', 'POST นอกปีงบประมาณถูกปฏิเสธ (L7)', $q$UPDATE journal_entries SET status = 'POSTED' WHERE journal_entry_id = 9003$q$, 'P0001');
SELECT pg_temp.expect_err('T07', 'POST ในปีงบที่ปิดแล้วถูกปฏิเสธ (L7)', $q$UPDATE journal_entries SET status = 'POSTED' WHERE journal_entry_id = 9004$q$, 'P0001');
SELECT pg_temp.expect_err('T07', 'ลงบัญชีคุม is_postable=FALSE ถูกปฏิเสธ (L7)', $q$INSERT INTO journal_lines (journal_entry_id, account_id, debit, credit) VALUES (9001, 9003, 1, 0)$q$, 'P0001');
SELECT pg_temp.expect_err('T07', 'ลงบัญชีที่ปิดใช้งานถูกปฏิเสธ (L7)', $q$INSERT INTO journal_lines (journal_entry_id, account_id, debit, credit) VALUES (9001, 9004, 1, 0)$q$, 'P0001');
SELECT pg_temp.expect_ok('T07', 'POST รายการสมดุลสำเร็จ', $q$UPDATE journal_entries SET status = 'POSTED' WHERE journal_entry_id IN (9001, 9005)$q$);
SELECT pg_temp.ok('T07', 'posted_at ถูกตั้งโดย trigger', (SELECT bool_and(posted_at IS NOT NULL) FROM journal_entries WHERE journal_entry_id IN (9001, 9005)));
SELECT pg_temp.expect_err('T07', 'UPDATE header หลัง POSTED ถูกปฏิเสธ', $q$UPDATE journal_entries SET description = 'แก้' WHERE journal_entry_id = 9001$q$, 'P0001');
SELECT pg_temp.expect_err('T07', 'DELETE header หลัง POSTED ถูกปฏิเสธ', $q$DELETE FROM journal_entries WHERE journal_entry_id = 9001$q$, 'P0001');
SELECT pg_temp.expect_err('T07', 'เพิ่ม line หลัง POSTED ถูกปฏิเสธ', $q$INSERT INTO journal_lines (journal_entry_id, account_id, debit, credit) VALUES (9001, 9001, 1, 0)$q$, 'P0001');
SELECT pg_temp.expect_err('T07', 'แก้ line หลัง POSTED ถูกปฏิเสธ', $q$UPDATE journal_lines SET debit = 2000 WHERE journal_entry_id = 9001 AND debit > 0$q$, 'P0001');
SELECT pg_temp.expect_err('T07', 'ลบ line หลัง POSTED ถูกปฏิเสธ', $q$DELETE FROM journal_lines WHERE journal_entry_id = 9001$q$, 'P0001');
INSERT INTO journal_entries (journal_entry_id, entry_no, entry_date, description, source_type, reverses_entry_id) VALUES
  (9011, 'JT-R1', '2026-06-03', 'กลับ JT-1 (ตรงกระจก)', 'REVERSAL', 9001),
  (9015, 'JT-R5', '2026-06-03', 'กลับ JT-5 (ไม่ตรงกระจก)', 'REVERSAL', 9005);
INSERT INTO journal_lines (journal_entry_id, account_id, debit, credit) VALUES
  (9011, 9001, 0, 1000), (9011, 9002, 1000, 0),
  (9015, 9001, 0, 600),  (9015, 9002, 600, 0);
SELECT pg_temp.expect_ok('T07', 'POST Reversal ที่ตรงกระจกสำเร็จ', $q$UPDATE journal_entries SET status = 'POSTED' WHERE journal_entry_id = 9011$q$);
SELECT pg_temp.expect_err('T07', 'POST Reversal ที่ไม่ตรงกระจกถูกปฏิเสธ', $q$UPDATE journal_entries SET status = 'POSTED' WHERE journal_entry_id = 9015$q$, 'P0001');
SELECT pg_temp.expect_err('T07', 'กลับรายการเดิมซ้ำครั้งที่ 2 ถูกปฏิเสธ (unique index)',
  $q$INSERT INTO journal_entries (entry_no, entry_date, description, source_type, reverses_entry_id) VALUES ('JT-R1b', '2026-06-04', 'ซ้ำ', 'REVERSAL', 9001)$q$, '23505');
SELECT pg_temp.expect_err('T07', 'ลบ DRAFT ที่ยังมี lines ถูกปฏิเสธโดย FK', $q$DELETE FROM journal_entries WHERE journal_entry_id = 9007$q$, '23503');
SELECT pg_temp.expect_ok('T07', 'ลบ DRAFT ได้เมื่อลบ lines ก่อน', $q$DELETE FROM journal_lines WHERE journal_entry_id = 9007; DELETE FROM journal_entries WHERE journal_entry_id = 9007$q$);

-- ================= T09 H2 project assignments =================
SELECT pg_temp.expect_ok('T09', 'มอบหมาย E901 เข้า P901 (เปิด)', $q$INSERT INTO project_assignments (emp_id, project_id, role) VALUES ('E901', 'P901', 'Developer')$q$);
SELECT pg_temp.expect_err('T09', 'มอบหมายซ้อนขณะยังเปิดถูกปฏิเสธ (partial unique)', $q$INSERT INTO project_assignments (emp_id, project_id, role) VALUES ('E901', 'P901', 'QA')$q$, '23505');
SELECT pg_temp.expect_ok('T09', 'ปิดการมอบหมายด้วย end_date', $q$UPDATE project_assignments SET end_date = CURRENT_DATE WHERE emp_id = 'E901' AND project_id = 'P901'$q$);
SELECT pg_temp.expect_ok('T09', 'กลับเข้าโครงการเดิมหลังปิดได้', $q$INSERT INTO project_assignments (emp_id, project_id, role) VALUES ('E901', 'P901', 'Lead')$q$);
SELECT pg_temp.expect_err('T09', 'มอบหมายแบบเปิดเข้า COMPLETED ถูกปฏิเสธ', $q$INSERT INTO project_assignments (emp_id, project_id, role) VALUES ('E902', 'P903', 'Dev')$q$, 'P0001');
SELECT pg_temp.expect_err('T09', 'มอบหมายแบบเปิดเข้า CANCELLED ถูกปฏิเสธ', $q$INSERT INTO project_assignments (emp_id, project_id, role) VALUES ('E902', 'P904', 'Dev')$q$, 'P0001');
SELECT pg_temp.expect_err('T09', 'มอบหมายแบบเปิดเข้าโครงการ soft-deleted ถูกปฏิเสธ', $q$INSERT INTO project_assignments (emp_id, project_id, role) VALUES ('E902', 'P905', 'Dev')$q$, 'P0001');
-- patch 001: ข้อความต้องบอกว่า soft delete และต้องไม่แสดงสถานะ ACTIVE
SELECT pg_temp.expect_err_msg('T09', 'patch001: ข้อความกรณี soft delete ระบุ "ถูกลบแล้ว (soft delete" ไม่ใช่ "ปิดแล้ว (ACTIVE)"',
  $q$INSERT INTO project_assignments (emp_id, project_id, role) VALUES ('E902', 'P905', 'Dev')$q$, 'P0001', '%ถูกลบแล้ว (soft delete เมื่อ %');
SELECT pg_temp.expect_err_msg('T09', 'patch001: ข้อความกรณี COMPLETED ยังเป็น "ปิดแล้ว (COMPLETED)"',
  $q$INSERT INTO project_assignments (emp_id, project_id, role) VALUES ('E902', 'P903', 'Dev')$q$, 'P0001', '%ปิดแล้ว (COMPLETED)%');
SELECT pg_temp.expect_err_msg('T09', 'patch001: soft delete + COMPLETED พร้อมกัน ให้ข้อความ soft delete ก่อน',
  $q$UPDATE projects SET deleted_at = now() WHERE project_id = 'P903';
     INSERT INTO project_assignments (emp_id, project_id, role) VALUES ('E902', 'P903', 'Dev')$q$, 'P0001', '%ถูกลบแล้ว (soft delete%');
SELECT pg_temp.expect_ok('T09', 'บันทึกประวัติที่ปิดแล้วในโครงการ COMPLETED ได้',
  $q$INSERT INTO project_assignments (assignment_id, emp_id, project_id, role, assigned_date, end_date) VALUES (9901, 'E902', 'P903', 'Dev', '2024-01-01', '2024-06-30')$q$);
SELECT pg_temp.expect_err('T09', 'เปิด end_date เป็น NULL ซ้ำในโครงการปิดถูกปฏิเสธ', $q$UPDATE project_assignments SET end_date = NULL WHERE assignment_id = 9901$q$, 'P0001');
SELECT pg_temp.expect_ok('T09', 'มอบหมาย E902,E903 เข้า P902 และ E903 เข้า P901',
  $q$INSERT INTO project_assignments (emp_id, project_id, role) VALUES ('E902', 'P902', 'Dev'), ('E903', 'P902', 'PM'), ('E903', 'P901', 'PM')$q$);
SELECT pg_temp.ok('T09', 'ก่อนปิด: v_active_assignments แสดง P901=2, P902=2',
  (SELECT count(*) FROM v_active_assignments WHERE project_id = 'P901') = 2 AND (SELECT count(*) FROM v_active_assignments WHERE project_id = 'P902') = 2);
SELECT pg_temp.expect_ok('T09', 'Service flow ปิด P902: ปิด end_date ทุกงานที่เปิด แล้วตั้ง COMPLETED',
  $q$UPDATE project_assignments SET end_date = GREATEST(CURRENT_DATE, assigned_date) WHERE project_id = 'P902' AND end_date IS NULL;
     UPDATE projects SET status = 'COMPLETED' WHERE project_id = 'P902'$q$);
SELECT pg_temp.expect_ok('T09', 'ตั้ง P901 เป็น COMPLETED โดยไม่ปิดการมอบหมาย (จำลอง Service พลาด)', $q$UPDATE projects SET status = 'COMPLETED' WHERE project_id = 'P901'$q$);
SELECT pg_temp.ok('T09', 'หลังปิด: v_active_assignments ไม่แสดง P901 และ P902 (H2 ก)',
  NOT EXISTS (SELECT 1 FROM v_active_assignments WHERE project_id IN ('P901', 'P902')),
  'rows=' || (SELECT count(*) FROM v_active_assignments WHERE project_id IN ('P901', 'P902')));
SELECT pg_temp.expect_err('T09', 'แก้ role ของงานที่ยังเปิดในโครงการปิด ถูกปฏิเสธ (ข้อจำกัดที่บันทึกไว้)',
  $q$UPDATE project_assignments SET role = 'X' WHERE project_id = 'P901' AND end_date IS NULL AND emp_id = 'E903'$q$, 'P0001');

-- ================= T10 payroll =================
SELECT pg_temp.expect_err('T10', 'INSERT รอบเป็น APPROVED ถูกปฏิเสธ',
  $q$INSERT INTO payroll_runs (period_year, period_month, status, approved_at) VALUES (2026, 1, 'APPROVED', now())$q$, 'P0001');
SELECT pg_temp.expect_err('T10', 'INSERT DRAFT ที่มี approved_at ถูกปฏิเสธ (CHECK)',
  $q$INSERT INTO payroll_runs (period_year, period_month, status, approved_at) VALUES (2026, 4, 'DRAFT', now())$q$, '23514');
INSERT INTO payroll_runs (payroll_run_id, period_year, period_month) VALUES (9001, 2026, 2);
SELECT pg_temp.expect_err('T10', 'DRAFT → PAID_SIMULATED ข้ามขั้นถูกปฏิเสธ', $q$UPDATE payroll_runs SET status = 'PAID_SIMULATED' WHERE payroll_run_id = 9001$q$, 'P0001');
SELECT pg_temp.expect_ok('T10', 'INSERT payslip ในรอบ DRAFT',
  $q$INSERT INTO payslips (payslip_id, payroll_run_id, emp_id, base_salary, gross_pay, net_pay) VALUES (9001, 9001, 'E901', 30000, 30000, 30000)$q$);
SELECT pg_temp.expect_err('T10', 'payslip ที่ net_pay ไม่ตรงองค์ประกอบถูกปฏิเสธ (CHECK)',
  $q$INSERT INTO payslips (payroll_run_id, emp_id, base_salary, gross_pay, net_pay) VALUES (9001, 'E903', 30000, 30000, 29000)$q$, '23514');
SELECT pg_temp.expect_ok('T10', 'INSERT adjustment PENDING',
  $q$INSERT INTO payroll_adjustments (adjustment_id, emp_id, period_year, period_month, adj_type, amount) VALUES (9001, 'E901', 2026, 2, 'ALLOWANCE', 1000)$q$);
SELECT pg_temp.expect_err('T10', 'ผูก adjustment ข้ามงวดถูกปฏิเสธ (composite FK)',
  $q$INSERT INTO payroll_adjustments (emp_id, period_year, period_month, adj_type, amount, payroll_run_id, status) VALUES ('E901', 2026, 3, 'BONUS', 500, 9001, 'APPLIED')$q$, '23503');
SELECT pg_temp.expect_err('T10', 'APPLIED โดยไม่มี payroll_run_id ถูกปฏิเสธ (CHECK)',
  $q$INSERT INTO payroll_adjustments (emp_id, period_year, period_month, adj_type, amount, status) VALUES ('E901', 2026, 2, 'BONUS', 500, 'APPLIED')$q$, '23514');
SELECT pg_temp.expect_ok('T10', 'APPLY adjustment เข้ารอบงวดเดียวกัน', $q$UPDATE payroll_adjustments SET status = 'APPLIED', payroll_run_id = 9001 WHERE adjustment_id = 9001$q$);
SELECT pg_temp.expect_ok('T10', 'อนุมัติรอบ DRAFT → APPROVED', $q$UPDATE payroll_runs SET status = 'APPROVED' WHERE payroll_run_id = 9001$q$);
SELECT pg_temp.ok('T10', 'approved_at ถูกตั้งโดย trigger', (SELECT approved_at IS NOT NULL FROM payroll_runs WHERE payroll_run_id = 9001));
SELECT pg_temp.expect_err('T10', 'APPROVED: แก้ period_month ถูกปฏิเสธ', $q$UPDATE payroll_runs SET period_month = 5 WHERE payroll_run_id = 9001$q$, 'P0001');
SELECT pg_temp.expect_err('T10', 'APPROVED → DRAFT ถูกปฏิเสธ', $q$UPDATE payroll_runs SET status = 'DRAFT', approved_at = NULL WHERE payroll_run_id = 9001$q$, 'P0001');
SELECT pg_temp.expect_err('T10', 'ลบรอบที่อนุมัติแล้วถูกปฏิเสธ', $q$DELETE FROM payroll_runs WHERE payroll_run_id = 9001$q$, 'P0001');
SELECT pg_temp.expect_err('T10', 'แก้ payslip ของรอบอนุมัติถูกปฏิเสธ', $q$UPDATE payslips SET bonus = 1, gross_pay = 30001, net_pay = 30001 WHERE payslip_id = 9001$q$, 'P0001');
SELECT pg_temp.expect_err('T10', 'ลบ payslip ของรอบอนุมัติถูกปฏิเสธ', $q$DELETE FROM payslips WHERE payslip_id = 9001$q$, 'P0001');
SELECT pg_temp.expect_err('T10', 'เพิ่ม payslip เข้ารอบอนุมัติถูกปฏิเสธ',
  $q$INSERT INTO payslips (payroll_run_id, emp_id, base_salary, gross_pay, net_pay) VALUES (9001, 'E902', 20000, 20000, 20000)$q$, 'P0001');
SELECT pg_temp.expect_err('T10', 'แก้ adjustment ของรอบอนุมัติถูกปฏิเสธ', $q$UPDATE payroll_adjustments SET amount = 2 WHERE adjustment_id = 9001$q$, 'P0001');
SELECT pg_temp.expect_err('T10', 'ลบ adjustment ของรอบอนุมัติถูกปฏิเสธ', $q$DELETE FROM payroll_adjustments WHERE adjustment_id = 9001$q$, 'P0001');
SELECT pg_temp.expect_err('T10', 'เพิ่ม adjustment เข้ารอบอนุมัติถูกปฏิเสธ',
  $q$INSERT INTO payroll_adjustments (emp_id, period_year, period_month, adj_type, amount, payroll_run_id, status) VALUES ('E902', 2026, 2, 'BONUS', 10, 9001, 'APPLIED')$q$, 'P0001');
SELECT pg_temp.expect_ok('T10', 'APPROVED → PAID_SIMULATED', $q$UPDATE payroll_runs SET status = 'PAID_SIMULATED' WHERE payroll_run_id = 9001$q$);
SELECT pg_temp.expect_err('T10', 'PAID_SIMULATED แก้ไม่ได้', $q$UPDATE payroll_runs SET status = 'PAID_SIMULATED' WHERE payroll_run_id = 9001$q$, 'P0001');

-- ================= T11 M3 composite FK =================
INSERT INTO invoices (invoice_id, invoice_no, customer_id, issue_date, due_date, subtotal, vat_amount, total_amount, status) VALUES
  (9001, 'INV-T1', 9001, '2026-06-01', '2026-06-30', 1000, 70, 1070, 'ISSUED'),
  (9002, 'INV-T2', 9001, '2026-06-01', '2026-06-30', 500, 0, 500, 'DRAFT'),
  (9003, 'INV-T3', 9002, '2026-06-01', '2026-06-30', 800, 0, 800, 'CANCELLED');
SELECT pg_temp.expect_err('T11', 'ใบแจ้งหนี้ที่ total ≠ subtotal+vat ถูกปฏิเสธ (CHECK)',
  $q$INSERT INTO invoices (invoice_no, customer_id, issue_date, due_date, subtotal, vat_amount, total_amount) VALUES ('INV-BAD', 9001, '2026-06-01', '2026-06-30', 1000, 70, 1000)$q$, '23514');
SELECT pg_temp.expect_err('T11', 'ใบเสร็จที่ลูกค้าไม่ตรงกับใบแจ้งหนี้ถูกปฏิเสธ',
  $q$INSERT INTO receipts (receipt_no, invoice_id, customer_id, received_date, amount, method) VALUES ('RC-X', 9001, 9002, '2026-06-05', 100, 'CASH')$q$, '23503');
SELECT pg_temp.expect_ok('T11', 'ใบเสร็จที่ลูกค้าตรงกันผ่าน',
  $q$INSERT INTO receipts (receipt_no, invoice_id, customer_id, received_date, amount, method) VALUES ('RC-1', 9001, 9001, '2026-06-05', 500, 'TRANSFER')$q$);
SELECT pg_temp.expect_ok('T11', 'ใบเสร็จที่ไม่อ้างใบแจ้งหนี้ผ่าน (MATCH SIMPLE)',
  $q$INSERT INTO receipts (receipt_no, customer_id, received_date, amount, method) VALUES ('RC-2', 9002, '2026-06-05', 100, 'CASH')$q$);
SELECT pg_temp.expect_err('T11', 'ใบเสร็จอ้างใบแจ้งหนี้ที่ไม่มีอยู่ถูกปฏิเสธ',
  $q$INSERT INTO receipts (receipt_no, invoice_id, customer_id, received_date, amount, method) VALUES ('RC-Y', 123456, 9001, '2026-06-05', 1, 'CASH')$q$, '23503');
INSERT INTO suppliers (supplier_id, supplier_code, supplier_name) VALUES (9001, 'S901', 'ผู้ขาย ก'), (9002, 'S902', 'ผู้ขาย ข');
INSERT INTO purchase_orders (po_id, po_no, supplier_id) VALUES (9001, 'PO-T1', 9001);
SELECT pg_temp.expect_err('T11', 'bill ที่ผู้ขายไม่ตรงกับ PO ถูกปฏิเสธ',
  $q$INSERT INTO bills (bill_no, supplier_id, po_id, bill_date, due_date, amount) VALUES ('B-X', 9002, 9001, '2026-06-01', '2026-06-30', 10)$q$, '23503');
SELECT pg_temp.expect_ok('T11', 'bill ที่ผู้ขายตรงกับ PO และ bill ที่ไม่มี PO ผ่าน',
  $q$INSERT INTO bills (bill_id, bill_no, supplier_id, po_id, bill_date, due_date, amount) VALUES
     (9001, 'B-1', 9001, 9001, '2026-06-01', '2026-06-30', 800),
     (9002, 'B-2', 9002, NULL, '2026-06-01', '2026-06-30', 50),
     (9003, 'B-3', 9002, NULL, '2026-06-01', '2026-06-30', 70)$q$);
UPDATE bills SET status = 'CANCELLED' WHERE bill_id = 9003;
SELECT pg_temp.expect_err('T11', 'ใบสำคัญจ่ายที่ผู้ขายไม่ตรงกับ bill ถูกปฏิเสธ',
  $q$INSERT INTO payment_vouchers (voucher_no, bill_id, supplier_id, pay_date, amount, method) VALUES ('PV-X', 9001, 9002, '2026-06-10', 10, 'CASH')$q$, '23503');
SELECT pg_temp.expect_ok('T11', 'ใบสำคัญจ่ายที่ผู้ขายตรงกันผ่าน',
  $q$INSERT INTO payment_vouchers (voucher_no, bill_id, supplier_id, pay_date, amount, method) VALUES ('PV-1', 9001, 9001, '2026-06-10', 300, 'TRANSFER')$q$);

-- ================= T12 CHECK (M6/M7/M8/L5) =================
INSERT INTO leave_types (leave_type_id, leave_code, name_th) VALUES (9001, 'ANNUAL_T', 'ลาพักร้อน');
SELECT pg_temp.expect_err('T12', 'ใบลาคร่อมปีถูกปฏิเสธ (M6)',
  $q$INSERT INTO leave_requests (emp_id, leave_type_id, start_date, end_date, days) VALUES ('E901', 9001, '2026-12-30', '2027-01-02', 3)$q$, '23514');
SELECT pg_temp.expect_ok('T12', 'ใบลาในปีเดียวผ่าน (APPROVED 2 วัน + PENDING 1 วัน)',
  $q$INSERT INTO leave_requests (emp_id, leave_type_id, start_date, end_date, days, status) VALUES
     ('E901', 9001, '2026-03-02', '2026-03-03', 2, 'APPROVED'), ('E901', 9001, '2026-04-01', '2026-04-01', 1, 'PENDING')$q$);
SELECT pg_temp.expect_err('T12', 'leave_balances year_no = 2569 (พ.ศ.) ถูกปฏิเสธ (M6)',
  $q$INSERT INTO leave_balances (emp_id, leave_type_id, year_no, entitled_days) VALUES ('E901', 9001, 2569, 10)$q$, '23514');
SELECT pg_temp.expect_ok('T12', 'leave_balances year_no = 2026 ผ่าน',
  $q$INSERT INTO leave_balances (emp_id, leave_type_id, year_no, entitled_days) VALUES ('E901', 9001, 2026, 10)$q$);
SELECT pg_temp.expect_err('T12', 'TERMINATED ไม่มี termination_date ถูกปฏิเสธ (M7)', $q$UPDATE employees SET status = 'TERMINATED' WHERE emp_id = 'E903'$q$, '23514');
SELECT pg_temp.expect_ok('T12', 'TERMINATED พร้อม termination_date ผ่าน', $q$UPDATE employees SET status = 'TERMINATED', termination_date = '2026-10-31' WHERE emp_id = 'E903'$q$);
SELECT pg_temp.expect_err('T12', 'ACTIVE ที่มี deleted_at ถูกปฏิเสธ (M8)', $q$UPDATE employees SET deleted_at = now() WHERE emp_id = 'E902'$q$, '23514');
SELECT pg_temp.expect_err('T12', 'notification is_read=TRUE ไม่มี read_at ถูกปฏิเสธ (L5)',
  $q$INSERT INTO notifications (user_id, notif_type, title, is_read) VALUES (9001, 'SYSTEM', 't', true)$q$, '23514');
SELECT pg_temp.expect_err('T12', 'notification is_read=FALSE มี read_at ถูกปฏิเสธ (L5)',
  $q$INSERT INTO notifications (user_id, notif_type, title, is_read, read_at) VALUES (9001, 'SYSTEM', 't', false, now())$q$, '23514');
SELECT pg_temp.expect_ok('T12', 'notification ที่สอดคล้องผ่าน',
  $q$INSERT INTO notifications (user_id, notif_type, title, is_read, read_at) VALUES (9001, 'SYSTEM', 't', true, now())$q$);
SELECT pg_temp.expect_err('T12', 'Ticket RESOLVED ไม่มี resolved_at ถูกปฏิเสธ (L5)',
  $q$INSERT INTO support_tickets (ticket_no, reporter_user_id, subject, description, status) VALUES ('TK-X1', 9001, 's', 'd', 'RESOLVED')$q$, '23514');
SELECT pg_temp.expect_err('T12', 'Ticket CLOSED ไม่มี closed_at ถูกปฏิเสธ (L5)',
  $q$INSERT INTO support_tickets (ticket_no, reporter_user_id, subject, description, status, resolved_at) VALUES ('TK-X2', 9001, 's', 'd', 'CLOSED', now())$q$, '23514');
SELECT pg_temp.expect_err('T12', 'Ticket resolved_at ก่อน opened_at ถูกปฏิเสธ (L5)',
  $q$INSERT INTO support_tickets (ticket_no, reporter_user_id, subject, description, status, resolved_at) VALUES ('TK-X3', 9001, 's', 'd', 'RESOLVED', now() - interval '1 day')$q$, '23514');
SELECT pg_temp.expect_ok('T12', 'Ticket CLOSED ที่สอดคล้องผ่าน',
  $q$INSERT INTO support_tickets (ticket_no, reporter_user_id, subject, description, status, resolved_at, closed_at) VALUES ('TK-1', 9001, 's', 'd', 'CLOSED', now(), now())$q$);
SELECT pg_temp.expect_err('T12', 'approval_requests.entity_type นอก 7 ค่าถูกปฏิเสธ (L6)',
  $q$INSERT INTO approval_workflows (workflow_id, workflow_code, workflow_name) VALUES (9001, 'LEAVE', 'ลา');
     INSERT INTO approval_requests (workflow_id, entity_type, entity_id, requested_by_user_id) VALUES (9001, 'hacked_table', '1', 9001)$q$, '23514');
SELECT pg_temp.expect_err('T12', 'payroll_settings RATE ที่ใส่ amount_value ถูกปฏิเสธ (H1)',
  $q$INSERT INTO payroll_settings (setting_key, value_type, rate_value, amount_value) VALUES ('sso_rate_pct', 'RATE', 5, 750)$q$, '23514');
SELECT pg_temp.expect_ok('T12', 'payroll_settings RATE และ AMOUNT ที่ถูกต้องผ่าน (H1)',
  $q$INSERT INTO payroll_settings (setting_key, value_type, rate_value, amount_value) VALUES ('sso_rate_pct', 'RATE', 5, NULL), ('sso_monthly_cap', 'AMOUNT', NULL, 750)$q$);

-- ================= T13 L1/L2/L4 =================
SELECT pg_temp.expect_err('T13', 'username ต่างแค่ตัวพิมพ์ถูกปฏิเสธ (L1)',
  $q$INSERT INTO users (username, password_hash, emp_id) VALUES ('TESTER1', 'x', 'E902')$q$, '23505');
SELECT pg_temp.expect_ok('T13', 'ตั้ง email E901', $q$UPDATE employees SET email = 'a.b@example.test' WHERE emp_id = 'E901'$q$);
SELECT pg_temp.expect_err('T13', 'email ต่างแค่ตัวพิมพ์ถูกปฏิเสธ (L1)', $q$UPDATE employees SET email = 'A.B@Example.TEST' WHERE emp_id = 'E902'$q$, '23505');
SELECT pg_temp.ok('T13', 'ILIKE ''%สอง%'' คืน E902', (SELECT array_agg(emp_id) FROM employees WHERE full_name ILIKE '%สอง%') = ARRAY['E902']::varchar[]);
SET LOCAL enable_seqscan = off;
SELECT pg_temp.ok('T13', 'EXPLAIN ILIKE ''%สอง%'' ใช้ ix_employees_name_trgm (enable_seqscan=off)',
  pg_temp.plan_text($q$SELECT * FROM employees WHERE full_name ILIKE '%สอง%'$q$) LIKE '%ix_employees_name_trgm%',
  pg_temp.plan_text($q$SELECT * FROM employees WHERE full_name ILIKE '%สอง%'$q$));
SELECT pg_temp.ok('T13', 'EXPLAIN ILIKE ''%test%'' (ASCII) ใช้ ix_employees_name_trgm',
  pg_temp.plan_text($q$SELECT * FROM employees WHERE full_name ILIKE '%test%'$q$) LIKE '%ix_employees_name_trgm%',
  pg_temp.plan_text($q$SELECT * FROM employees WHERE full_name ILIKE '%test%'$q$));
SET LOCAL enable_seqscan = on;
SELECT pg_temp.ok('T13', 'ข้อมูลประกอบ: show_trgm(''ทดสอบ สอง'')', true, (SELECT show_trgm('ทดสอบ สอง')::text));
SELECT pg_temp.expect_ok('T13', 'INSERT E904 ที่ updated_at = 2020-01-01',
  $q$INSERT INTO employees (emp_id, full_name, position_id, dept_id, hire_date, updated_at) VALUES ('E904', 'ทดสอบ สี่', 9001, 9001, '2024-01-01', '2020-01-01')$q$);
UPDATE employees SET phone = '000' WHERE emp_id = 'E904';
SELECT pg_temp.ok('T13', 'employees.updated_at เปลี่ยนเป็น now() เมื่อ UPDATE (L4)',
  (SELECT updated_at = now() FROM employees WHERE emp_id = 'E904'), (SELECT updated_at::text FROM employees WHERE emp_id = 'E904'));
INSERT INTO projects (project_id, project_name, project_value, updated_at) VALUES ('P906', 'โครงการ F', 1, '2020-01-01');
UPDATE projects SET progress_pct = 10 WHERE project_id = 'P906';
SELECT pg_temp.ok('T13', 'projects.updated_at เปลี่ยนเป็น now() เมื่อ UPDATE (L4)',
  (SELECT updated_at = now() FROM projects WHERE project_id = 'P906'), (SELECT updated_at::text FROM projects WHERE project_id = 'P906'));

-- ================= T14 views =================
SELECT pg_temp.ok('T14', 'v_ar_balance: INV-T1 outstanding = 570, ไม่มี DRAFT/CANCELLED (M4)',
  (SELECT outstanding_amount FROM v_ar_balance WHERE invoice_id = 9001) = 570
  AND NOT EXISTS (SELECT 1 FROM v_ar_balance WHERE invoice_id IN (9002, 9003)),
  (SELECT string_agg(invoice_no || ':' || received_amount || '/' || outstanding_amount, ', ') FROM v_ar_balance));
SELECT pg_temp.ok('T14', 'v_ap_balance: B-1 paid 300 outstanding 500, B-2 outstanding 50, ไม่มี CANCELLED (M5)',
  (SELECT paid_amount = 300 AND outstanding_amount = 500 FROM v_ap_balance WHERE bill_id = 9001)
  AND (SELECT outstanding_amount FROM v_ap_balance WHERE bill_id = 9002) = 50
  AND NOT EXISTS (SELECT 1 FROM v_ap_balance WHERE bill_id = 9003),
  (SELECT string_agg(bill_no || ':' || paid_amount || '/' || outstanding_amount, ', ') FROM v_ap_balance));
INSERT INTO item_categories (category_id, category_name) VALUES (9001, 'อุปกรณ์ทดสอบ');
INSERT INTO units (unit_id, unit_name) VALUES (9001, 'ชิ้นT');
INSERT INTO inventory_items (item_id, item_code, item_name, category_id, unit_id) VALUES (9001, 'IT-T1', 'เมาส์', 9001, 9001);
INSERT INTO warehouses (warehouse_id, warehouse_code, warehouse_name) VALUES (9001, 'WH-T1', 'คลัง 1'), (9002, 'WH-T2', 'คลัง 2');
INSERT INTO stock_transactions (item_id, warehouse_id, txn_type, quantity) VALUES
  (9001, 9001, 'RECEIVE', 10), (9001, 9001, 'ISSUE', 3), (9001, 9001, 'TRANSFER_OUT', 2), (9001, 9002, 'TRANSFER_IN', 2), (9001, 9001, 'ADJUST_IN', 0.5);
SELECT pg_temp.ok('T14', 'v_stock_balance: คลัง1 = 5.5, คลัง2 = 2',
  (SELECT qty_on_hand FROM v_stock_balance WHERE item_id = 9001 AND warehouse_id = 9001) = 5.5
  AND (SELECT qty_on_hand FROM v_stock_balance WHERE item_id = 9001 AND warehouse_id = 9002) = 2,
  (SELECT string_agg(warehouse_id || ':' || qty_on_hand, ', ') FROM v_stock_balance WHERE item_id = 9001));
SELECT pg_temp.expect_err('T14', 'UPDATE stock_transactions ถูกปฏิเสธ (append-only)', $q$UPDATE stock_transactions SET quantity = 1 WHERE item_id = 9001$q$, 'P0001');
SELECT pg_temp.ok('T14', 'v_leave_balance: used 2 (นับเฉพาะ APPROVED), remaining 8',
  (SELECT used_days = 2 AND remaining_days = 8 FROM v_leave_balance WHERE emp_id = 'E901' AND leave_type_id = 9001 AND year_no = 2026),
  (SELECT used_days || '/' || remaining_days FROM v_leave_balance WHERE emp_id = 'E901' AND leave_type_id = 9001));
SELECT pg_temp.ok('T14', 'v_current_salary: E901 = 35000 และ effective_date <= CURRENT_DATE',
  (SELECT base_salary = 35000 AND effective_date <= CURRENT_DATE FROM v_current_salary WHERE emp_id = 'E901'));
SELECT pg_temp.ok('T14', 'v_active_assignments: E901 ไม่มีงานเปิด (P901 ปิดแล้ว), ไม่มีโครงการปิด/ลบในผล',
  NOT EXISTS (SELECT 1 FROM v_active_assignments a JOIN projects p USING (project_id) WHERE p.status IN ('COMPLETED','CANCELLED') OR p.deleted_at IS NOT NULL));

-- ================= T15 sequences / setval =================
-- หมายเหตุ: sequence ไม่ถูก ROLLBACK (nextval/setval เป็น non-transactional) จึงตั้งค่าเริ่มต้นที่รู้ค่าก่อน
-- เพื่อให้ผลเหมือนเดิมทุกครั้งที่รันซ้ำ
SELECT setval(pg_get_serial_sequence('units', 'unit_id'), 1, false);   -- nextval ถัดไป = 1 (จำลองฐานใหม่)
SELECT pg_temp.expect_ok('T15', 'INSERT units ระบุ id = 1 เอง', $q$INSERT INTO units (unit_id, unit_name) VALUES (1, 'ชิ้น')$q$);
SELECT pg_temp.expect_err('T15', 'ไม่ setval: INSERT ถัดไปชน PK (negative control)', $q$INSERT INTO units (unit_name) VALUES ('กล่อง')$q$, '23505');
SELECT pg_temp.expect_ok('T15', 'setval ตาม max(unit_id)', $q$SELECT setval(pg_get_serial_sequence('units', 'unit_id'), (SELECT max(unit_id) FROM units))$q$);
CREATE TEMP TABLE t15_max AS SELECT max(unit_id) AS m FROM units;
SELECT pg_temp.expect_ok('T15', 'หลัง setval: INSERT ถัดไปไม่ชน PK', $q$INSERT INTO units (unit_name) VALUES ('แพ็ค')$q$);
SELECT pg_temp.ok('T15', 'id ใหม่ = max เดิม + 1', (SELECT unit_id FROM units WHERE unit_name = 'แพ็ค') = (SELECT m + 1 FROM t15_max),
  (SELECT unit_id::text FROM units WHERE unit_name = 'แพ็ค') || ' (max เดิม ' || (SELECT m FROM t15_max) || ')');

-- ================= results =================
\echo '=== RESULTS ==='
SELECT test, CASE WHEN ok THEN 'PASS' ELSE 'FAIL' END AS result, name, detail FROM t_results ORDER BY seq;
SELECT test, count(*) FILTER (WHERE ok) AS pass, count(*) FILTER (WHERE NOT ok) AS fail FROM t_results GROUP BY test ORDER BY test;
SELECT count(*) FILTER (WHERE ok) AS total_pass, count(*) FILTER (WHERE NOT ok) AS total_fail, count(*) AS total FROM t_results;
ROLLBACK;
\echo '=== ROLLBACK done: test DB returns to schema-only ==='
