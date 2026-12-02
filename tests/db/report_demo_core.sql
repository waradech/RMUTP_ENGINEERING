SET client_encoding = 'UTF8';
-- RMUTP ENGINEERING | รายงานหลังโหลด seed.sql + demo_data.sql (อ่านอย่างเดียว ไม่แก้ข้อมูล)
-- วิธีรัน: psql -d rmutp_engineering_demo -X -f tests/db/report_demo_core.sql
\pset pager off
\echo '=== R1: จำนวนแถวในตารางหลัก ==='
SELECT t.tbl AS table_name, t.n AS row_count FROM (VALUES
  ('roles', (SELECT count(*) FROM roles)), ('permissions', (SELECT count(*) FROM permissions)),
  ('role_permissions', (SELECT count(*) FROM role_permissions)), ('leave_types', (SELECT count(*) FROM leave_types)),
  ('shifts', (SELECT count(*) FROM shifts)), ('accounts', (SELECT count(*) FROM accounts)),
  ('fiscal_years', (SELECT count(*) FROM fiscal_years)), ('company_profile', (SELECT count(*) FROM company_profile)),
  ('payroll_settings', (SELECT count(*) FROM payroll_settings)), ('payroll_tax_brackets', (SELECT count(*) FROM payroll_tax_brackets)),
  ('approval_workflows', (SELECT count(*) FROM approval_workflows)), ('approval_workflow_steps', (SELECT count(*) FROM approval_workflow_steps)),
  ('departments', (SELECT count(*) FROM departments)), ('positions', (SELECT count(*) FROM positions)),
  ('customers', (SELECT count(*) FROM customers)), ('employees', (SELECT count(*) FROM employees)),
  ('employee_position_history', (SELECT count(*) FROM employee_position_history)),
  ('employee_department_history', (SELECT count(*) FROM employee_department_history)),
  ('salaries', (SELECT count(*) FROM salaries)), ('projects', (SELECT count(*) FROM projects)),
  ('project_assignments', (SELECT count(*) FROM project_assignments)), ('users', (SELECT count(*) FROM users)),
  ('user_roles', (SELECT count(*) FROM user_roles))
) AS t(tbl, n);

\echo '=== R2: พนักงานตามสถานะ / บัญชีผู้ใช้ ==='
SELECT status, count(*) AS employees FROM employees GROUP BY status ORDER BY status;
SELECT CASE WHEN emp_id IS NOT NULL THEN 'employee' ELSE 'customer' END AS kind, is_active, count(*) AS users FROM users GROUP BY 1, 2 ORDER BY 1, 2;

\echo '=== R3: ทุก Role มีบัญชีที่ใช้งานได้ ==='
SELECT r.role_code, count(u.user_id) FILTER (WHERE u.is_active) AS active_users,
       string_agg(u.username, ', ' ORDER BY u.username) FILTER (WHERE u.is_active AND u.username !~ '^e[0-9]{3}$') AS demo_accounts
FROM roles r LEFT JOIN user_roles ur ON ur.role_id = r.role_id LEFT JOIN users u ON u.user_id = ur.user_id
GROUP BY r.role_id, r.role_code ORDER BY r.role_id;

\echo '=== R4: v_current_salary ==='
SELECT count(*) AS employees_with_current_salary,
       (SELECT count(*) FROM employees) - count(*) AS employees_without_current_salary,
       min(base_salary) AS min_salary, max(base_salary) AS max_salary, sum(base_salary) AS monthly_payroll_total
FROM v_current_salary;
SELECT e.emp_id, e.full_name, p.position_name, s.base_salary, s.effective_date,
       (SELECT count(*) FROM salaries x WHERE x.emp_id = e.emp_id) AS salary_rows
FROM employees e JOIN positions p USING (position_id) LEFT JOIN v_current_salary s USING (emp_id)
WHERE e.emp_id IN ('E001', 'E002', 'E023', 'E054', 'E055') ORDER BY e.emp_id;

\echo '=== R5: v_active_assignments ==='
SELECT count(*) AS active_assignments, count(DISTINCT emp_id) AS employees_on_projects, count(DISTINCT project_id) AS active_projects FROM v_active_assignments;
SELECT project_id, project_name, count(*) AS members, sum(allocation_pct) AS total_allocation_pct, max(project_value) AS project_value
FROM v_active_assignments GROUP BY project_id, project_name ORDER BY project_id;
SELECT p.project_id, p.status,
       count(pa.*) FILTER (WHERE pa.end_date IS NULL) AS open_assignments,
       count(pa.*) FILTER (WHERE pa.end_date IS NOT NULL) AS closed_assignments,
       (SELECT count(*) FROM v_active_assignments v WHERE v.project_id = p.project_id) AS in_view
FROM projects p LEFT JOIN project_assignments pa ON pa.project_id = p.project_id
GROUP BY p.project_id, p.status ORDER BY p.project_id;

\echo '=== R6: แบบจำลอง /employees/{emp_id}/summary (LEFT JOIN) ==='
SELECT e.emp_id, e.full_name, s.base_salary,
       COALESCE(json_agg(json_build_object('project_id', a.project_id, 'project_name', a.project_name, 'role', a.role, 'value', a.project_value)
                ORDER BY a.project_id) FILTER (WHERE a.project_id IS NOT NULL), '[]'::json) AS projects,
       COALESCE(sum(a.project_value), 0) AS total_project_value
FROM employees e
LEFT JOIN v_current_salary s ON s.emp_id = e.emp_id
LEFT JOIN v_active_assignments a ON a.emp_id = e.emp_id
WHERE e.emp_id IN ('E023', 'E024', 'E003', 'E055', 'E038')
GROUP BY e.emp_id, e.full_name, s.base_salary ORDER BY e.emp_id;

\echo '=== R7: ตรวจความสอดคล้อง (ทุกค่าต้องเป็น 0) ==='
SELECT
  (SELECT count(*) FROM project_assignments pa JOIN projects p USING (project_id) WHERE pa.end_date IS NULL AND p.status IN ('COMPLETED','CANCELLED')) AS open_on_closed_projects,
  (SELECT count(*) FROM (SELECT emp_id FROM project_assignments WHERE end_date IS NULL GROUP BY emp_id HAVING sum(allocation_pct) > 100) x) AS over_allocated_employees,
  (SELECT count(*) FROM employees e WHERE NOT EXISTS (SELECT 1 FROM users u WHERE u.emp_id = e.emp_id)) AS employees_without_user,
  (SELECT count(*) FROM users u JOIN employees e USING (emp_id) WHERE e.status <> 'ACTIVE' AND u.is_active) AS inactive_employees_with_active_user,
  (SELECT count(*) FROM departments WHERE head_emp_id IS NULL) AS departments_without_head,
  (SELECT count(*) FROM (VALUES ('departments','dept_id'),('positions','position_id'),('customers','customer_id'),('users','user_id'),('roles','role_id'),('accounts','account_id')) v(t, c)
     WHERE (SELECT last_value FROM pg_sequences WHERE schemaname = 'public' AND sequencename = pg_get_serial_sequence(v.t, v.c)::regclass::text)
         < (xpath('/row/m/text()', query_to_xml(format('SELECT max(%I) AS m FROM %I', v.c, v.t), false, true, '')))[1]::text::bigint) AS sequences_behind_max,
  -- ตัวตรวจของตัวตรวจ: ต้องได้ค่า max จริงทุกตาราง (ถ้าเป็น NULL แปลว่า xpath ผิดและผล sequences_behind_max ไม่น่าเชื่อถือ)
  (SELECT count(*) FROM (VALUES ('departments','dept_id'),('positions','position_id'),('customers','customer_id'),('users','user_id'),('roles','role_id'),('accounts','account_id')) v(t, c)
     WHERE (xpath('/row/m/text()', query_to_xml(format('SELECT max(%I) AS m FROM %I', v.c, v.t), false, true, '')))[1] IS NULL) AS max_lookup_failed;
