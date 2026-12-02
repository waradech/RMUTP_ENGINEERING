SET client_encoding = 'UTF8';   -- must be the first statement, before any Thai text in this file
-- =====================================================================
-- RMUTP ENGINEERING | sql/seed.sql | ข้อมูลตั้งต้นของระบบ (Schema v0.4)
-- สถานะ: สร้างแล้ว ยังไม่ได้รันบนฐานข้อมูลใด (รอเจ้าของโครงการตรวจ)
-- ลำดับ: sql/schema.sql -> sql/seed.sql -> sql/demo_data.sql
-- วิธีรัน: psql -d <db> -X -v ON_ERROR_STOP=1 -f sql/seed.sql
--
-- เนื้อหา: 19 Roles, Permissions, Role-Permissions, leave_types, shifts, ผังบัญชี (accounts),
--          fiscal_years, company_profile, payroll_settings, payroll_tax_brackets,
--          Workflow อนุมัติ 7 ประเภท + ขั้นตอน และ setval() ของทุกตารางที่ระบุ id เอง
-- กติกาที่ต้องสอดคล้องกับ Schema v0.4:
--   * fiscal_years ต้องมีก่อน POST สมุดรายวัน (L7) -> สร้างปี 2025 (ปิดแล้ว), 2026 (ปัจจุบัน), 2027
--   * payroll_settings แยก RATE (rate_value) / AMOUNT (amount_value BIGINT) ตาม H1
--   * บัญชีระดับหัวหมวดเป็น is_postable = FALSE (ลงรายการไม่ได้: L7)
--   * ค่าทุกอย่างเป็นข้อมูลจำลองเพื่อการศึกษา ไม่ใช่อัตราตามกฎหมายจริง
-- ไฟล์นี้รันได้ครั้งเดียวบนฐานที่เพิ่งสร้าง schema (ถ้ารันซ้ำจะชน PK/UNIQUE และ ROLLBACK ทั้งไฟล์)
-- =====================================================================
BEGIN;

-- ---------------------------------------------------------------------
-- 1) Roles (19 ตาม MASTER_PROMPT ข้อ 5)
-- ---------------------------------------------------------------------
INSERT INTO roles (role_id, role_code, role_name_th, role_name_en, is_system) VALUES
  ( 1, 'SUPER_ADMIN',         'ผู้ดูแลระบบสูงสุด',        'Super Admin',          TRUE),
  ( 2, 'SYSTEM_ADMIN',        'ผู้ดูแลระบบ',              'System Admin',         TRUE),
  ( 3, 'CEO',                 'ประธานเจ้าหน้าที่บริหาร',     'CEO',                  TRUE),
  ( 4, 'HR_MANAGER',          'ผู้จัดการฝ่ายบุคคล',         'HR Manager',           TRUE),
  ( 5, 'HR_STAFF',            'เจ้าหน้าที่ฝ่ายบุคคล',        'HR Staff',             TRUE),
  ( 6, 'PAYROLL_OFFICER',     'เจ้าหน้าที่เงินเดือน',        'Payroll Officer',      TRUE),
  ( 7, 'FINANCE_MANAGER',     'ผู้จัดการฝ่ายการเงิน',        'Finance Manager',      TRUE),
  ( 8, 'ACCOUNTANT',          'นักบัญชี',                 'Accountant',           TRUE),
  ( 9, 'SALES_MANAGER',       'ผู้จัดการฝ่ายขาย',           'Sales Manager',        TRUE),
  (10, 'SALES_STAFF',         'พนักงานขาย',               'Sales Staff',          TRUE),
  (11, 'PROJECT_MANAGER',     'ผู้จัดการโครงการ',           'Project Manager',      TRUE),
  (12, 'TEAM_LEADER',         'หัวหน้าทีม',               'Team Leader',          TRUE),
  (13, 'DEVELOPER',           'นักพัฒนาซอฟต์แวร์',          'Developer',            TRUE),
  (14, 'QA_TESTER',           'ผู้ทดสอบระบบ',             'QA Tester',            TRUE),
  (15, 'PROCUREMENT_OFFICER', 'เจ้าหน้าที่จัดซื้อ',          'Procurement Officer',  TRUE),
  (16, 'WAREHOUSE_OFFICER',   'เจ้าหน้าที่คลังสินค้า',        'Warehouse Officer',    TRUE),
  (17, 'IT_SUPPORT',          'เจ้าหน้าที่ไอทีซัพพอร์ต',      'IT Support',           TRUE),
  (18, 'EMPLOYEE',            'พนักงานทั่วไป',             'Employee',             TRUE),
  (19, 'CUSTOMER',            'ลูกค้า',                   'Customer',             TRUE);

-- ---------------------------------------------------------------------
-- 2) Permissions (รูปแบบ perm_code = <module>:<action>)
--    action: view / create / update / delete (ลบหรือยกเลิก) / approve / report (ดู+ส่งออกรายงาน)
--    ขอบเขต "ข้อมูลของตนเอง" กับ "ทั้งหมด" ตรวจที่ Backend ตาม Role (เช่น EMPLOYEE ดู/ยื่นเฉพาะของตนเอง)
-- ---------------------------------------------------------------------
INSERT INTO permissions (perm_code, module, action, description) VALUES
  ('dashboard:view',      'dashboard',     'view',    'ดู Dashboard ตามสิทธิ์'),
  ('dashboard:report',    'dashboard',     'report',  'ดู Executive Dashboard และรายงานภาพรวมบริษัท'),
  ('employee:view',       'employee',      'view',    'ดูข้อมูลพนักงาน'),
  ('employee:create',     'employee',      'create',  'เพิ่มพนักงาน'),
  ('employee:update',     'employee',      'update',  'แก้ไขข้อมูลพนักงาน'),
  ('employee:delete',     'employee',      'delete',  'ระงับ/สิ้นสุดสถานะพนักงาน'),
  ('employee:report',     'employee',      'report',  'รายงานบุคลากร'),
  ('salary:view',         'salary',        'view',    'ดูเงินเดือนและ /employees/{emp_id}/summary'),
  ('salary:create',       'salary',        'create',  'เพิ่มประวัติเงินเดือน (POST /employees/{emp_id}/salaries)'),
  ('salary:report',       'salary',        'report',  'รายงานเงินเดือน'),
  ('attendance:view',     'attendance',    'view',    'ดูการลงเวลา'),
  ('attendance:create',   'attendance',    'create',  'ลงเวลาเข้า-ออก'),
  ('attendance:update',   'attendance',    'update',  'แก้ไขการลงเวลา/กะทำงาน'),
  ('attendance:report',   'attendance',    'report',  'รายงานการมาทำงาน'),
  ('leave:view',          'leave',         'view',    'ดูใบลาและวันลาคงเหลือ'),
  ('leave:create',        'leave',         'create',  'ยื่นใบลา'),
  ('leave:approve',       'leave',         'approve', 'อนุมัติใบลา'),
  ('leave:report',        'leave',         'report',  'รายงานการลา'),
  ('payroll:view',        'payroll',       'view',    'ดูรอบเงินเดือนและสลิป'),
  ('payroll:create',      'payroll',       'create',  'สร้างรอบและคำนวณเงินเดือน'),
  ('payroll:update',      'payroll',       'update',  'แก้ไขรายการเพิ่ม/หักก่อนอนุมัติ'),
  ('payroll:approve',     'payroll',       'approve', 'อนุมัติรอบเงินเดือน'),
  ('payroll:report',      'payroll',       'report',  'รายงานค่าใช้จ่ายเงินเดือน'),
  ('project:view',        'project',       'view',    'ดูโครงการ'),
  ('project:create',      'project',       'create',  'สร้างโครงการและมอบหมายสมาชิก'),
  ('project:update',      'project',       'update',  'แก้ไข/ปิดโครงการ'),
  ('project:delete',      'project',       'delete',  'ยกเลิกโครงการ'),
  ('project:report',      'project',       'report',  'รายงานโครงการและต้นทุน'),
  ('task:view',           'task',          'view',    'ดูงาน Kanban/Gantt'),
  ('task:create',         'task',          'create',  'สร้างงาน'),
  ('task:update',         'task',          'update',  'อัปเดตงานและบันทึกเวลา'),
  ('task:delete',         'task',          'delete',  'ลบงาน (soft delete)'),
  ('crm:view',            'crm',           'view',    'ดูลูกค้า Lead Opportunity'),
  ('crm:create',          'crm',           'create',  'เพิ่มลูกค้า Lead ใบเสนอราคา'),
  ('crm:update',          'crm',           'update',  'แก้ไขข้อมูลการขาย'),
  ('crm:delete',          'crm',           'delete',  'ยกเลิกข้อมูลการขาย'),
  ('crm:approve',         'crm',           'approve', 'อนุมัติใบเสนอราคา'),
  ('crm:report',          'crm',           'report',  'รายงานยอดขายและลูกค้า'),
  ('finance:view',        'finance',       'view',    'ดูบัญชีและการเงิน'),
  ('finance:create',      'finance',       'create',  'บันทึกรายรับรายจ่าย ใบแจ้งหนี้ สมุดรายวัน'),
  ('finance:update',      'finance',       'update',  'แก้ไขเอกสารการเงินที่ยังไม่ POST'),
  ('finance:approve',     'finance',       'approve', 'อนุมัติค่าใช้จ่าย/ใบสำคัญจ่าย/POST สมุดรายวัน'),
  ('finance:report',      'finance',       'report',  'รายงานการเงินและงบกำไรขาดทุนจำลอง'),
  ('procurement:view',    'procurement',   'view',    'ดูใบขอซื้อ/ใบสั่งซื้อ'),
  ('procurement:create',  'procurement',   'create',  'สร้างใบขอซื้อ/ใบสั่งซื้อ'),
  ('procurement:update',  'procurement',   'update',  'แก้ไขเอกสารจัดซื้อ'),
  ('procurement:approve', 'procurement',   'approve', 'อนุมัติการจัดซื้อ'),
  ('procurement:report',  'procurement',   'report',  'รายงานการจัดซื้อ'),
  ('inventory:view',      'inventory',     'view',    'ดูสินค้าและยอดคงเหลือ'),
  ('inventory:create',    'inventory',     'create',  'รับ/เบิก/โอนสินค้า'),
  ('inventory:update',    'inventory',     'update',  'ตรวจนับและปรับยอด'),
  ('inventory:report',    'inventory',     'report',  'รายงานสินค้าคงคลัง'),
  ('asset:view',          'asset',         'view',    'ดูทะเบียนทรัพย์สิน'),
  ('asset:create',        'asset',         'create',  'เพิ่มทรัพย์สิน'),
  ('asset:update',        'asset',         'update',  'ซ่อมบำรุง/โอนย้ายทรัพย์สิน'),
  ('asset:report',        'asset',         'report',  'รายงานทรัพย์สินและค่าเสื่อม'),
  ('document:view',       'document',      'view',    'ดูเอกสาร'),
  ('document:create',     'document',      'create',  'สร้างเอกสาร/อัปโหลดเวอร์ชัน'),
  ('document:update',     'document',      'update',  'แก้ไขเอกสาร'),
  ('document:approve',    'document',      'approve', 'อนุมัติเอกสาร'),
  ('helpdesk:view',       'helpdesk',      'view',    'ดู Ticket'),
  ('helpdesk:create',     'helpdesk',      'create',  'เปิด Ticket'),
  ('helpdesk:update',     'helpdesk',      'update',  'รับงาน/บันทึกความคืบหน้า/ปิด Ticket'),
  ('helpdesk:report',     'helpdesk',      'report',  'รายงานปัญหาที่พบบ่อย'),
  ('portal:view',         'portal',        'view',    'Customer Portal: ดูข้อมูลของบริษัทตนเอง'),
  ('portal:create',       'portal',        'create',  'Customer Portal: ส่งคำร้อง/เปิด Ticket'),
  ('announcement:view',   'announcement',  'view',    'ดูประกาศ'),
  ('announcement:create', 'announcement',  'create',  'สร้างประกาศ'),
  ('report:view',         'report',        'view',    'เปิดหน้ารายงาน'),
  ('report:report',       'report',        'report',  'ส่งออกรายงาน CSV/XLSX/PDF'),
  ('admin_user:view',     'admin_user',    'view',    'ดูบัญชีผู้ใช้'),
  ('admin_user:create',   'admin_user',    'create',  'เพิ่มบัญชีผู้ใช้'),
  ('admin_user:update',   'admin_user',    'update',  'แก้ไข/รีเซ็ตรหัสผ่าน/ปิดบัญชี'),
  ('admin_role:view',     'admin_role',    'view',    'ดู Role และ Permission'),
  ('admin_role:update',   'admin_role',    'update',  'กำหนด Role/Permission'),
  ('admin_setting:view',  'admin_setting', 'view',    'ดูค่าตั้งระบบ แผนก ตำแหน่ง ปีงบ วันหยุด'),
  ('admin_setting:update','admin_setting', 'update',  'แก้ไขค่าตั้งระบบ แผนก ตำแหน่ง ปีงบ วันหยุด'),
  ('audit:view',          'audit',         'view',    'ดู Audit Log และประวัติเข้าใช้งาน'),
  ('backup:create',       'backup',        'create',  'สำรอง/กู้คืนฐานข้อมูล (ไปฐานใหม่)');

-- ---------------------------------------------------------------------
-- 3) Role-Permissions (นโยบายสิทธิ์อยู่ในตารางเดียว: perm_like ใช้กับ LIKE)
--    เงินเดือน (salary:*, payroll:*) ให้เฉพาะ HR, Payroll และผู้บริหารที่ได้รับอนุญาต (MASTER_PROMPT Module 4)
-- ---------------------------------------------------------------------
INSERT INTO role_permissions (role_id, permission_id)
SELECT DISTINCT r.role_id, p.permission_id
FROM (VALUES
  ('SUPER_ADMIN', '%'),
  ('SYSTEM_ADMIN', 'admin\_%'), ('SYSTEM_ADMIN', 'audit:%'), ('SYSTEM_ADMIN', 'backup:%'), ('SYSTEM_ADMIN', 'dashboard:view'),
  ('SYSTEM_ADMIN', 'announcement:%'), ('SYSTEM_ADMIN', 'helpdesk:view'),
  ('CEO', '%:view'), ('CEO', '%:report'), ('CEO', '%:approve'), ('CEO', 'announcement:create'),
  ('HR_MANAGER', 'employee:%'), ('HR_MANAGER', 'salary:%'), ('HR_MANAGER', 'attendance:%'), ('HR_MANAGER', 'leave:%'),
  ('HR_MANAGER', 'payroll:view'), ('HR_MANAGER', 'payroll:report'), ('HR_MANAGER', 'announcement:%'), ('HR_MANAGER', 'dashboard:view'),
  ('HR_MANAGER', 'report:%'), ('HR_MANAGER', 'document:view'), ('HR_MANAGER', 'document:create'), ('HR_MANAGER', 'document:approve'),
  ('HR_STAFF', 'employee:view'), ('HR_STAFF', 'employee:create'), ('HR_STAFF', 'employee:update'), ('HR_STAFF', 'employee:report'),
  ('HR_STAFF', 'attendance:%'), ('HR_STAFF', 'leave:view'), ('HR_STAFF', 'leave:report'), ('HR_STAFF', 'announcement:%'),
  ('HR_STAFF', 'dashboard:view'), ('HR_STAFF', 'report:view'),
  ('PAYROLL_OFFICER', 'payroll:view'), ('PAYROLL_OFFICER', 'payroll:create'), ('PAYROLL_OFFICER', 'payroll:update'), ('PAYROLL_OFFICER', 'payroll:report'),
  ('PAYROLL_OFFICER', 'salary:%'), ('PAYROLL_OFFICER', 'employee:view'), ('PAYROLL_OFFICER', 'attendance:view'), ('PAYROLL_OFFICER', 'attendance:report'),
  ('PAYROLL_OFFICER', 'leave:view'), ('PAYROLL_OFFICER', 'dashboard:view'), ('PAYROLL_OFFICER', 'report:%'),
  ('FINANCE_MANAGER', 'finance:%'), ('FINANCE_MANAGER', 'payroll:view'), ('FINANCE_MANAGER', 'payroll:approve'), ('FINANCE_MANAGER', 'payroll:report'),
  ('FINANCE_MANAGER', 'procurement:view'), ('FINANCE_MANAGER', 'procurement:approve'), ('FINANCE_MANAGER', 'procurement:report'),
  ('FINANCE_MANAGER', 'project:view'), ('FINANCE_MANAGER', 'project:report'), ('FINANCE_MANAGER', 'crm:view'), ('FINANCE_MANAGER', 'crm:report'),
  ('FINANCE_MANAGER', 'asset:view'), ('FINANCE_MANAGER', 'asset:report'), ('FINANCE_MANAGER', 'dashboard:%'), ('FINANCE_MANAGER', 'report:%'),
  ('FINANCE_MANAGER', 'document:view'), ('FINANCE_MANAGER', 'document:approve'),
  ('ACCOUNTANT', 'finance:view'), ('ACCOUNTANT', 'finance:create'), ('ACCOUNTANT', 'finance:update'), ('ACCOUNTANT', 'finance:report'),
  ('ACCOUNTANT', 'procurement:view'), ('ACCOUNTANT', 'asset:view'), ('ACCOUNTANT', 'asset:report'), ('ACCOUNTANT', 'crm:view'),
  ('ACCOUNTANT', 'dashboard:view'), ('ACCOUNTANT', 'report:%'), ('ACCOUNTANT', 'document:view'), ('ACCOUNTANT', 'document:create'),
  ('SALES_MANAGER', 'crm:%'), ('SALES_MANAGER', 'project:view'), ('SALES_MANAGER', 'project:report'), ('SALES_MANAGER', 'dashboard:view'),
  ('SALES_MANAGER', 'report:%'), ('SALES_MANAGER', 'document:view'), ('SALES_MANAGER', 'document:create'), ('SALES_MANAGER', 'document:approve'),
  ('SALES_MANAGER', 'helpdesk:view'),
  ('SALES_STAFF', 'crm:view'), ('SALES_STAFF', 'crm:create'), ('SALES_STAFF', 'crm:update'), ('SALES_STAFF', 'project:view'),
  ('SALES_STAFF', 'dashboard:view'), ('SALES_STAFF', 'report:view'), ('SALES_STAFF', 'document:view'), ('SALES_STAFF', 'document:create'),
  ('PROJECT_MANAGER', 'project:%'), ('PROJECT_MANAGER', 'task:%'), ('PROJECT_MANAGER', 'employee:view'), ('PROJECT_MANAGER', 'crm:view'),
  ('PROJECT_MANAGER', 'procurement:view'), ('PROJECT_MANAGER', 'procurement:create'), ('PROJECT_MANAGER', 'document:%'),
  ('PROJECT_MANAGER', 'leave:approve'), ('PROJECT_MANAGER', 'dashboard:view'), ('PROJECT_MANAGER', 'report:%'), ('PROJECT_MANAGER', 'helpdesk:view'),
  ('TEAM_LEADER', 'project:view'), ('TEAM_LEADER', 'task:%'), ('TEAM_LEADER', 'employee:view'), ('TEAM_LEADER', 'leave:approve'),
  ('TEAM_LEADER', 'document:view'), ('TEAM_LEADER', 'document:create'), ('TEAM_LEADER', 'document:approve'), ('TEAM_LEADER', 'procurement:create'),
  ('TEAM_LEADER', 'dashboard:view'), ('TEAM_LEADER', 'report:view'),
  ('DEVELOPER', 'project:view'), ('DEVELOPER', 'task:view'), ('DEVELOPER', 'task:update'), ('DEVELOPER', 'document:view'),
  ('DEVELOPER', 'document:create'), ('DEVELOPER', 'dashboard:view'),
  ('QA_TESTER', 'project:view'), ('QA_TESTER', 'task:view'), ('QA_TESTER', 'task:create'), ('QA_TESTER', 'task:update'),
  ('QA_TESTER', 'document:view'), ('QA_TESTER', 'document:create'), ('QA_TESTER', 'helpdesk:view'), ('QA_TESTER', 'helpdesk:create'),
  ('QA_TESTER', 'dashboard:view'),
  ('PROCUREMENT_OFFICER', 'procurement:view'), ('PROCUREMENT_OFFICER', 'procurement:create'), ('PROCUREMENT_OFFICER', 'procurement:update'),
  ('PROCUREMENT_OFFICER', 'procurement:report'), ('PROCUREMENT_OFFICER', 'inventory:view'), ('PROCUREMENT_OFFICER', 'crm:view'),
  ('PROCUREMENT_OFFICER', 'dashboard:view'), ('PROCUREMENT_OFFICER', 'report:%'), ('PROCUREMENT_OFFICER', 'document:view'), ('PROCUREMENT_OFFICER', 'document:create'),
  ('WAREHOUSE_OFFICER', 'inventory:%'), ('WAREHOUSE_OFFICER', 'procurement:view'), ('WAREHOUSE_OFFICER', 'asset:view'),
  ('WAREHOUSE_OFFICER', 'dashboard:view'), ('WAREHOUSE_OFFICER', 'report:%'),
  ('IT_SUPPORT', 'helpdesk:%'), ('IT_SUPPORT', 'asset:%'), ('IT_SUPPORT', 'admin_user:view'), ('IT_SUPPORT', 'dashboard:view'), ('IT_SUPPORT', 'report:view'),
  -- EMPLOYEE: สิทธิ์พื้นฐานที่พนักงานทุกคนได้ (ขอบเขตเฉพาะข้อมูลของตนเอง ตรวจที่ Backend)
  ('EMPLOYEE', 'dashboard:view'), ('EMPLOYEE', 'attendance:view'), ('EMPLOYEE', 'attendance:create'), ('EMPLOYEE', 'leave:view'),
  ('EMPLOYEE', 'leave:create'), ('EMPLOYEE', 'announcement:view'), ('EMPLOYEE', 'helpdesk:view'), ('EMPLOYEE', 'helpdesk:create'),
  ('EMPLOYEE', 'document:view'), ('EMPLOYEE', 'task:view'),
  -- CUSTOMER: เฉพาะ Customer Portal (เห็นเฉพาะ customer_id ของตนเอง ตรวจที่ Backend)
  ('CUSTOMER', 'portal:%')
) AS m(role_code, perm_like)
JOIN roles r ON r.role_code = m.role_code
JOIN permissions p ON p.perm_code LIKE m.perm_like;

-- สิทธิ์ Customer Portal (portal:*) เป็นของบัญชีลูกค้า: ตัดออกจาก CEO ที่ได้มาจากรูปแบบ '%:view'
-- (SUPER_ADMIN ยังคงมีทุกสิทธิ์ เพื่อใช้ตรวจหน้าจอ Portal)
DELETE FROM role_permissions rp
 USING roles r, permissions p
 WHERE rp.role_id = r.role_id AND rp.permission_id = p.permission_id
   AND r.role_code = 'CEO' AND p.module = 'portal';

-- ---------------------------------------------------------------------
-- 4) ประเภทการลา (จำนวนวันเป็นค่าตั้งต้นจำลอง ปรับได้ในระบบ)
-- ---------------------------------------------------------------------
INSERT INTO leave_types (leave_type_id, leave_code, name_th, name_en, default_days_per_year, is_paid) VALUES
  (1, 'SICK',      'ลาป่วย',           'Sick Leave',       30, TRUE),
  (2, 'PERSONAL',  'ลากิจ',            'Personal Leave',    3, TRUE),
  (3, 'ANNUAL',    'ลาพักร้อน',         'Annual Leave',      6, TRUE),
  (4, 'MATERNITY', 'ลาคลอด',           'Maternity Leave',  98, TRUE),
  (5, 'ORDINATION','ลาอุปสมบท',         'Ordination Leave', 15, FALSE),
  (6, 'OTHER',     'ลาประเภทอื่น',       'Other Leave',       0, FALSE);

-- ---------------------------------------------------------------------
-- 5) กะทำงาน
-- ---------------------------------------------------------------------
INSERT INTO shifts (shift_id, shift_name, start_time, end_time, late_grace_min) VALUES
  (1, 'กะปกติ 09:00-18:00',     '09:00', '18:00', 15),
  (2, 'กะเช้า 08:00-17:00',     '08:00', '17:00', 10),
  (3, 'กะซัพพอร์ต 10:00-19:00', '10:00', '19:00', 15),
  (4, 'กะพาร์ทไทม์ 13:00-17:00', '13:00', '17:00', 10);

-- ---------------------------------------------------------------------
-- 6) ผังบัญชีพื้นฐาน (account_id = เลขบัญชี เพื่อให้อ่านง่าย; หัวหมวด is_postable = FALSE)
-- ---------------------------------------------------------------------
INSERT INTO accounts (account_id, account_code, account_name, account_type, parent_account_id, is_postable) VALUES
  (1000, '1000', 'สินทรัพย์',                              'ASSET',     NULL, FALSE),
  (2000, '2000', 'หนี้สิน',                                'LIABILITY', NULL, FALSE),
  (3000, '3000', 'ส่วนของเจ้าของ',                          'EQUITY',    NULL, FALSE),
  (4000, '4000', 'รายได้',                                 'REVENUE',   NULL, FALSE),
  (5000, '5000', 'ค่าใช้จ่าย',                              'EXPENSE',   NULL, FALSE);
INSERT INTO accounts (account_id, account_code, account_name, account_type, parent_account_id, is_postable) VALUES
  (1100, '1100', 'เงินสด',                                 'ASSET',     1000, TRUE),
  (1110, '1110', 'เงินฝากธนาคาร (จำลอง)',                    'ASSET',     1000, TRUE),
  (1200, '1200', 'ลูกหนี้การค้า',                            'ASSET',     1000, TRUE),
  (1300, '1300', 'สินค้าและวัสดุคงคลัง',                      'ASSET',     1000, TRUE),
  (1400, '1400', 'ภาษีซื้อ',                                'ASSET',     1000, TRUE),
  (1500, '1500', 'อุปกรณ์คอมพิวเตอร์และสำนักงาน',               'ASSET',     1000, TRUE),
  (1590, '1590', 'ค่าเสื่อมราคาสะสม',                         'ASSET',     1000, TRUE),
  (2100, '2100', 'เจ้าหนี้การค้า',                            'LIABILITY', 2000, TRUE),
  (2200, '2200', 'ภาษีขาย',                                'LIABILITY', 2000, TRUE),
  (2300, '2300', 'เงินเดือนค้างจ่าย',                         'LIABILITY', 2000, TRUE),
  (2310, '2310', 'เงินสมทบประกันสังคมค้างจ่าย (จำลอง)',          'LIABILITY', 2000, TRUE),
  (2320, '2320', 'ภาษีหัก ณ ที่จ่ายค้างนำส่ง (จำลอง)',            'LIABILITY', 2000, TRUE),
  (3100, '3100', 'ทุนจดทะเบียน',                            'EQUITY',    3000, TRUE),
  (3200, '3200', 'กำไรสะสม',                               'EQUITY',    3000, TRUE),
  (4100, '4100', 'รายได้ค่าพัฒนาซอฟต์แวร์',                    'REVENUE',   4000, TRUE),
  (4200, '4200', 'รายได้ค่าบริการดูแลระบบ',                    'REVENUE',   4000, TRUE),
  (4900, '4900', 'รายได้อื่น',                               'REVENUE',   4000, TRUE),
  (5100, '5100', 'เงินเดือนและค่าจ้าง',                        'EXPENSE',   5000, TRUE),
  (5110, '5110', 'เงินสมทบประกันสังคมส่วนนายจ้าง (จำลอง)',       'EXPENSE',   5000, TRUE),
  (5200, '5200', 'ค่าเช่าสำนักงาน',                           'EXPENSE',   5000, TRUE),
  (5300, '5300', 'ค่าสาธารณูปโภค',                           'EXPENSE',   5000, TRUE),
  (5400, '5400', 'ค่าซอฟต์แวร์และบริการคลาวด์',                 'EXPENSE',   5000, TRUE),
  (5500, '5500', 'ค่าเดินทาง',                               'EXPENSE',   5000, TRUE),
  (5600, '5600', 'ค่าเสื่อมราคา',                             'EXPENSE',   5000, TRUE),
  (5700, '5700', 'ต้นทุนโครงการ/ผู้รับเหมาช่วง',                  'EXPENSE',   5000, TRUE),
  (5800, '5800', 'ค่าวัสดุสำนักงาน',                           'EXPENSE',   5000, TRUE);

-- ---------------------------------------------------------------------
-- 7) ปีงบประมาณ (ปีปฏิทิน ค.ศ.) — ต้องมีก่อน POST สมุดรายวัน (L7)
--    2025 ปิดแล้ว (POST ย้อนหลังไม่ได้), 2026 ปีปัจจุบัน, 2027 เปิดไว้ล่วงหน้า
-- ---------------------------------------------------------------------
INSERT INTO fiscal_years (fiscal_year_id, year_no, start_date, end_date, is_current, is_closed) VALUES
  (1, 2025, '2025-01-01', '2025-12-31', FALSE, TRUE),
  (2, 2026, '2026-01-01', '2026-12-31', TRUE,  FALSE),
  (3, 2027, '2027-01-01', '2027-12-31', FALSE, FALSE);

-- ---------------------------------------------------------------------
-- 8) ข้อมูลบริษัท (สมมติทั้งหมด: โดเมน .test สงวนไว้สำหรับการทดสอบ ไม่ใช่โดเมนจริง)
-- ---------------------------------------------------------------------
INSERT INTO company_profile (company_id, name_th, name_en, address, phone, email, tax_id) VALUES
  (1, 'บริษัท อาร์เอ็มยูทีพี เอ็นจิเนียริ่ง จำกัด (บริษัทจำลองเพื่อการศึกษา)', 'RMUTP ENGINEERING Co., Ltd. (Demo)',
   '99/9 อาคารจำลอง ถนนตัวอย่าง แขวงทดสอบ เขตสาธิต กรุงเทพมหานคร 10000 (ที่อยู่สมมติ)',
   '02-000-0000', 'contact@rmutp-engineering.test', '0000000000000');

-- ---------------------------------------------------------------------
-- 9) ค่าตั้ง Payroll จำลอง (H1: RATE ใช้ rate_value, AMOUNT ใช้ amount_value บาทเต็มบาท)
--    ไม่ใช่อัตราตามกฎหมายปัจจุบัน ระบบต้องติดป้าย "จำลอง" ทุกหน้าที่แสดงผล
-- ---------------------------------------------------------------------
INSERT INTO payroll_settings (setting_key, value_type, rate_value, amount_value, description) VALUES
  ('sso_rate_pct',          'RATE',   5.0000, NULL,  'อัตราเงินสมทบประกันสังคมส่วนลูกจ้าง (%) จำลอง'),
  ('sso_employer_rate_pct', 'RATE',   5.0000, NULL,  'อัตราเงินสมทบประกันสังคมส่วนนายจ้าง (%) จำลอง'),
  ('sso_wage_floor',        'AMOUNT', NULL,   1650,  'ฐานค่าจ้างขั้นต่ำสำหรับคำนวณประกันสังคม (บาท/เดือน) จำลอง'),
  ('sso_wage_cap',          'AMOUNT', NULL,   15000, 'ฐานค่าจ้างสูงสุดสำหรับคำนวณประกันสังคม (บาท/เดือน) จำลอง'),
  ('sso_monthly_cap',       'AMOUNT', NULL,   750,   'เพดานเงินสมทบประกันสังคมต่อเดือน (บาท) จำลอง'),
  ('ot_multiplier',         'RATE',   1.5000, NULL,  'ตัวคูณค่าล่วงเวลาวันทำงาน'),
  ('ot_holiday_multiplier', 'RATE',   3.0000, NULL,  'ตัวคูณค่าล่วงเวลาวันหยุด'),
  ('work_hours_per_month',  'RATE', 240.0000, NULL,  'ชั่วโมงทำงานต่อเดือนสำหรับคิดค่าจ้างรายชั่วโมง (30 วัน x 8 ชม.)'),
  ('vat_rate_pct',          'RATE',   7.0000, NULL,  'อัตราภาษีมูลค่าเพิ่ม (%) จำลอง'),
  ('personal_allowance',    'AMOUNT', NULL,   60000, 'ค่าลดหย่อนส่วนตัวต่อปีสำหรับคำนวณภาษีจำลอง (บาท)'),
  ('expense_deduction_pct', 'RATE',  50.0000, NULL,  'หักค่าใช้จ่ายจากเงินได้ (%) สำหรับภาษีจำลอง'),
  ('expense_deduction_cap', 'AMOUNT', NULL,   100000,'เพดานหักค่าใช้จ่ายต่อปีสำหรับภาษีจำลอง (บาท)');

-- ขั้นภาษีจำลอง (เงินได้สุทธิต่อปี): Service ตีความช่วงเป็น (min_income, max_income] และ max_income NULL = ไม่จำกัด
INSERT INTO payroll_tax_brackets (bracket_id, min_income, max_income, rate_pct) VALUES
  (1,       0,  150000,  0),
  (2,  150000,  300000,  5),
  (3,  300000,  500000, 10),
  (4,  500000,  750000, 15),
  (5,  750000, 1000000, 20),
  (6, 1000000, 2000000, 25),
  (7, 2000000, 5000000, 30),
  (8, 5000000,    NULL, 35);

-- ---------------------------------------------------------------------
-- 10) Workflow อนุมัติ 7 ประเภท (ตาม MASTER_PROMPT ข้อ 8)
-- ---------------------------------------------------------------------
INSERT INTO approval_workflows (workflow_id, workflow_code, workflow_name) VALUES
  (1, 'LEAVE',          'อนุมัติการลา'),
  (2, 'PURCHASE_REQ',   'อนุมัติใบขอซื้อ'),
  (3, 'PURCHASE_ORDER', 'อนุมัติใบสั่งซื้อ'),
  (4, 'DOCUMENT',       'อนุมัติเอกสาร'),
  (5, 'EXPENSE',        'อนุมัติค่าใช้จ่าย'),
  (6, 'QUOTATION',      'อนุมัติใบเสนอราคา'),
  (7, 'PAYMENT',        'อนุมัติใบสำคัญจ่าย');

INSERT INTO approval_workflow_steps (step_id, workflow_id, step_order, step_name, approver_type, approver_role_id)
SELECT s.step_id, s.workflow_id, s.step_order, s.step_name, s.approver_type, r.role_id
FROM (VALUES
  ( 1, 1, 1, 'หัวหน้างานอนุมัติ',                 'SUPERVISOR', NULL),
  ( 2, 1, 2, 'ฝ่ายบุคคลตรวจสอบและปรับวันลาคงเหลือ',   'ROLE',       'HR_MANAGER'),
  ( 3, 2, 1, 'ผู้จัดการแผนกอนุมัติการขอซื้อ',          'SUPERVISOR', NULL),
  ( 4, 2, 2, 'ฝ่ายจัดซื้อรับเรื่องเพื่อออกใบสั่งซื้อ',       'ROLE',       'PROCUREMENT_OFFICER'),
  ( 5, 3, 1, 'ผู้จัดการฝ่ายการเงินอนุมัติใบสั่งซื้อ',       'ROLE',       'FINANCE_MANAGER'),
  ( 6, 4, 1, 'หัวหน้างานอนุมัติเอกสาร',              'SUPERVISOR', NULL),
  ( 7, 5, 1, 'หัวหน้างานรับรองค่าใช้จ่าย',             'SUPERVISOR', NULL),
  ( 8, 5, 2, 'ผู้จัดการฝ่ายการเงินอนุมัติ',             'ROLE',       'FINANCE_MANAGER'),
  ( 9, 6, 1, 'ผู้จัดการฝ่ายขายอนุมัติใบเสนอราคา',       'ROLE',       'SALES_MANAGER'),
  (10, 7, 1, 'ผู้จัดการฝ่ายการเงินตรวจสอบ',            'ROLE',       'FINANCE_MANAGER'),
  (11, 7, 2, 'ผู้บริหารอนุมัติจ่าย',                   'ROLE',       'CEO')
) AS s(step_id, workflow_id, step_order, step_name, approver_type, role_code)
LEFT JOIN roles r ON r.role_code = s.role_code;

-- ---------------------------------------------------------------------
-- 11) setval(): รีเซ็ต sequence ของทุกตารางที่ระบุ id เอง ให้ INSERT ถัดไปไม่ชน PK
--     (permissions ใช้ IDENTITY อัตโนมัติ จึงไม่ต้อง แต่รวมไว้ด้วยเพื่อความแน่นอน)
-- ---------------------------------------------------------------------
DO $$
DECLARE r record; seq text; mx bigint;
BEGIN
  FOR r IN SELECT * FROM (VALUES
      ('roles', 'role_id'), ('permissions', 'permission_id'), ('leave_types', 'leave_type_id'), ('shifts', 'shift_id'),
      ('accounts', 'account_id'), ('fiscal_years', 'fiscal_year_id'), ('payroll_tax_brackets', 'bracket_id'),
      ('approval_workflows', 'workflow_id'), ('approval_workflow_steps', 'step_id')) AS t(tbl, col)
  LOOP
    seq := pg_get_serial_sequence(r.tbl, r.col);
    EXECUTE format('SELECT max(%I) FROM %I', r.col, r.tbl) INTO mx;
    PERFORM setval(seq, COALESCE(mx, 1), mx IS NOT NULL);
  END LOOP;
END $$;

-- ---------------------------------------------------------------------
-- 12) ตรวจผลก่อน COMMIT (ถ้าไม่ตรงจะ RAISE และ ROLLBACK ทั้งไฟล์)
-- ---------------------------------------------------------------------
DO $$
DECLARE n int;
BEGIN
  SELECT count(*) INTO n FROM roles;              IF n <> 19 THEN RAISE EXCEPTION 'roles = % (ต้องเป็น 19)', n; END IF;
  SELECT count(*) INTO n FROM approval_workflows; IF n <> 7  THEN RAISE EXCEPTION 'approval_workflows = % (ต้องเป็น 7)', n; END IF;
  SELECT count(*) INTO n FROM roles r WHERE NOT EXISTS (SELECT 1 FROM role_permissions rp WHERE rp.role_id = r.role_id);
  IF n <> 0 THEN RAISE EXCEPTION 'มี % role ที่ไม่มี permission เลย', n; END IF;
  SELECT count(*) INTO n FROM permissions WHERE perm_code = 'salary:view';
  IF n <> 1 THEN RAISE EXCEPTION 'ไม่พบ permission salary:view'; END IF;
  SELECT count(*) INTO n FROM approval_workflow_steps WHERE approver_type = 'ROLE' AND approver_role_id IS NULL;
  IF n <> 0 THEN RAISE EXCEPTION 'มี % ขั้นอนุมัติแบบ ROLE ที่หา role ไม่เจอ', n; END IF;
END $$;

COMMIT;
