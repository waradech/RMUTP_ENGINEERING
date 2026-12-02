# Data Dictionary: RMUTP ENGINEERING (Schema v0.4)

> **สถานะ:** สร้างจาก `sql/schema.sql` v0.4 ด้วยสคริปต์อ่านไฟล์แบบ static **ยังไม่ได้รันบน PostgreSQL 17 จริง**
> เมื่อรัน Schema จริงแล้ว ควรเทียบกับ `information_schema` อีกรอบ
>
> ฉบับก่อนหน้า: `docs/database_dictionary_v0.3.md` (เก็บไว้อ้างอิง) · รายการเปลี่ยนแปลง: `docs/schema_changes_v0.4.md`

คำย่อ: PK = Primary Key, FK = Foreign Key, UK = Unique, NN = NOT NULL, ID = IDENTITY (BY DEFAULT), [A] = แกน Mini-ERP ตามสไลด์อาจารย์, [B] = โมดูลเสริม

## 1. สรุปจำนวน (นับจากไฟล์ SQL)

| รายการ | จำนวน |
|---|---|
| ตาราง | 81 (แกน [A] 6 + โมดูลเสริม [B] 75) |
| คอลัมน์ | 626 |
| Foreign Key | 149 (คอลัมน์เดียว 145, composite 4; ประกาศด้วย ALTER TABLE 2) — RESTRICT 105, SET NULL 36, CASCADE 8 |
| Index ที่สร้างด้วย CREATE INDEX | 41 (ปกติ 36, UNIQUE 5) ไม่รวม index อัตโนมัติของ PK/UNIQUE constraint |
| Trigger | 26 |
| Function | 7 (`fn_block_mutation`, `fn_set_updated_at`, `fn_project_assignments_guard`, `fn_payroll_runs_guard`, `fn_payroll_locked_guard`, `fn_journal_entries_guard`, `fn_journal_lines_guard`) |
| View | 6 (`v_current_salary`, `v_active_assignments`, `v_stock_balance`, `v_leave_balance`, `v_ar_balance`, `v_ap_balance`) |
| Extension | `pg_trgm` |
| คอลัมน์เงิน (BIGINT บาทเต็มบาท) | 36 (รายการในหัวข้อ 5) |

## 2. กติกาสำคัญ

- **เงิน:** ทุกคอลัมน์เงินเป็น `BIGINT` บาทเต็มบาท Python คำนวณด้วย `Decimal` แล้วปัด `ROUND_HALF_UP` เป็นจำนวนเต็มบาทก่อนบันทึกผ่านฟังก์ชันกลางจุดเดียว อัตราและตัวคูณใช้ `NUMERIC` (เช่น `payroll_settings.rate_value`, `payroll_tax_brackets.rate_pct`)
- **Timezone:** ฐานข้อมูลตั้ง `timezone = Asia/Bangkok` ด้วย `ALTER DATABASE` (`scripts/create_databases.sql`) ค่า `CURRENT_DATE`/`now()` ทุกจุดจึงเป็นเวลาไทย
- **ไม่ลบจริง:** `users` และ `employees` ห้าม DELETE และตาราง append-only (`salaries`, `audit_logs`, `login_history`, `approval_actions`, `stock_transactions`) ห้าม UPDATE/DELETE ส่วน 11 ตารางหลักห้าม TRUNCATE
- **พนักงาน (M8):** `status` คือสถานะการจ้างที่ใช้ในงานปกติ (ระงับ = SUSPENDED, สิ้นสุด = TERMINATED และต้องมี `termination_date`) ส่วน `deleted_at` ใช้เฉพาะซ่อนระเบียนที่บันทึกผิด และระเบียนที่ถูกซ่อนต้องไม่เป็น ACTIVE
- **โครงการปิดแล้ว (H2):** `v_active_assignments` กรอง `end_date IS NULL`, `deleted_at IS NULL` และ `status NOT IN (COMPLETED, CANCELLED)` trigger `trg_project_assignments_guard` ห้ามมีการมอบหมายที่เปิดอยู่ในโครงการที่ปิดแล้ว ส่วนการปิด `end_date` อัตโนมัติเมื่อปิดโครงการเป็นหน้าที่ของ Service
- **รอบเงินเดือน (M1/M2):** INSERT ได้เฉพาะ DRAFT/CALCULATED → APPROVED → PAID_SIMULATED เมื่ออนุมัติแล้ว `payslips` และ `payroll_adjustments` ของรอบนั้นแก้/ลบ/เพิ่มไม่ได้
- **ฐานเงินเดือนใน Payroll:** ใช้ `salaries` แถวที่ `effective_date` ล่าสุดและ `<=` วันสุดท้ายของเดือนที่คำนวณ (กติกา Service)
- **สมุดรายวัน:** INSERT ได้เฉพาะ DRAFT และ POST ต้องสมดุลและอยู่ในปีงบประมาณที่ยังไม่ปิด (L7) บรรทัดต้องลงบัญชีที่ `is_postable` และ `is_active` (L7) รายการที่ POSTED แล้วแก้ไขด้วย Reversal เท่านั้น
- **ใบลา (M6):** 1 ใบต้องอยู่ในปีปฏิทินเดียว `leave_balances.year_no` เป็นปี ค.ศ.

## 3. รายละเอียดรายตาราง (ทุกคอลัมน์)

คอลัมน์ "คีย์/อ้างอิง" แสดง PK, UK และ FK พร้อม `ON DELETE` ส่วนคอลัมน์ "CHECK" แสดงเฉพาะ CHECK ที่ประกาศในบรรทัดคอลัมน์ ข้อจำกัดหลายคอลัมน์แสดงใต้ตาราง

### 1) โครงสร้างองค์กรและพนักงาน

#### 3.1 `customers` [B]

ข้อมูลลูกค้า (บริษัทสมมติ) ใช้ร่วมกับ CRM โครงการ บัญชี และ Customer Portal

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `customer_id` | BIGINT | NN | ID | PK |  | รหัสลูกค้า (PK) |
| 2 | `customer_code` | VARCHAR(20) | NN |  | UK |  | รหัสลูกค้าที่แสดงผล เช่น C001 |
| 3 | `company_name` | VARCHAR(200) | NN |  |  |  | ชื่อบริษัทลูกค้า (สมมติ) |
| 4 | `tax_id` | VARCHAR(20) | NULL |  |  |  | เลขประจำตัวผู้เสียภาษี (ข้อมูลสมมติ) |
| 5 | `industry` | VARCHAR(80) | NULL |  |  |  | ประเภทธุรกิจ |
| 6 | `address` | TEXT | NULL |  |  |  | ที่อยู่ (ข้อมูลสมมติ) |
| 7 | `phone` | VARCHAR(30) | NULL |  |  |  | เบอร์โทรศัพท์ (ข้อมูลสมมติ) |
| 8 | `email` | VARCHAR(150) | NULL |  |  |  | อีเมล (ข้อมูลสมมติ) |
| 9 | `status` | VARCHAR(20) | NN | 'ACTIVE' |  | status IN ('ACTIVE','INACTIVE','PROSPECT') | สถานะลูกค้า |
| 10 | `created_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่สร้างระเบียน |
| 11 | `deleted_at` | TIMESTAMPTZ | NULL |  |  |  | Soft delete: วันเวลาที่ซ่อนระเบียน (NULL = ใช้งานอยู่) |

#### 3.2 `departments` [A]

แผนกของบริษัท

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `dept_id` | INTEGER | NN | ID | PK |  | รหัสแผนก (PK) |
| 2 | `dept_code` | VARCHAR(10) | NN |  | UK |  | รหัสย่อแผนก เช่น IT |
| 3 | `dept_name` | VARCHAR(100) | NN |  | UK |  | ชื่อแผนก (ไทย) |
| 4 | `dept_name_en` | VARCHAR(100) | NULL |  |  |  | ชื่อแผนก (อังกฤษ) |
| 5 | `head_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id SET NULL (ALTER) |  | หัวหน้าแผนก (FK เพิ่มภายหลังด้วย ALTER เพราะอ้างวนกับ employees) |
| 6 | `is_active` | BOOLEAN | NN | TRUE |  |  | เปิดใช้งานอยู่หรือไม่ |
| 7 | `deleted_at` | TIMESTAMPTZ | NULL |  |  |  | Soft delete: วันเวลาที่ซ่อนระเบียน (NULL = ใช้งานอยู่) |

#### 3.3 `positions` [A→B]

ตำแหน่งงาน API บังคับของอาจารย์รับ/ส่งเป็นชื่อในฟิลด์ "position" แล้ว Backend แมปเป็น position_id

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `position_id` | INTEGER | NN | ID | PK |  | รหัสตำแหน่ง (PK) |
| 2 | `position_name` | VARCHAR(100) | NN |  | UK |  | ชื่อตำแหน่ง (ค่าเดียวกับฟิลด์ "position" ใน API) |
| 3 | `level_no` | SMALLINT | NN | 1 |  | level_no BETWEEN 1 AND 10 | ระดับตำแหน่ง 1–10 |
| 4 | `is_active` | BOOLEAN | NN | TRUE |  |  | เปิดใช้งานอยู่หรือไม่ |

#### 3.4 `employees` [A]

พนักงาน ห้าม DELETE ใช้ status และ deleted_at แทน (ดูกติกา M8 หัวข้อ 2)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `emp_id` | VARCHAR(10) | NN |  | PK | emp_id ~ '^E[0-9]{3,6}$' | รหัสพนักงาน เช่น E001 (PK) |
| 2 | `full_name` | VARCHAR(150) | NN |  |  |  | ชื่อ-นามสกุล (ข้อมูลสมมติ) |
| 3 | `position_id` | INTEGER | NN |  | FK→positions.position_id RESTRICT |  | ตำแหน่ง (API รับ/ส่งเป็นชื่อในฟิลด์ "position") |
| 4 | `dept_id` | INTEGER | NN |  | FK→departments.dept_id RESTRICT |  | แผนก |
| 5 | `supervisor_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id RESTRICT |  | ผู้บังคับบัญชา (ห้ามเป็นตนเอง) |
| 6 | `hire_date` | DATE | NN |  |  |  | วันเริ่มงาน |
| 7 | `employment_type` | VARCHAR(20) | NN | 'FULL_TIME' |  | employment_type IN ('FULL_TIME','CONTRACT','PART_TIME','INTERN') | ประเภทการจ้าง |
| 8 | `status` | VARCHAR(20) | NN | 'ACTIVE' |  | status IN ('ACTIVE','SUSPENDED','TERMINATED') | สถานะการจ้าง (M8: ใช้ในงานปกติทั้งหมด) |
| 9 | `termination_date` | DATE | NULL |  |  |  | วันสิ้นสุดการจ้าง (ต้องมีเมื่อ TERMINATED: M7) |
| 10 | `email` | VARCHAR(150) | NULL |  |  |  | อีเมล (สมมติ) unique แบบไม่สนตัวพิมพ์ผ่าน uq_employees_email_lower (L1) |
| 11 | `phone` | VARCHAR(30) | NULL |  |  |  | เบอร์โทรศัพท์ (ข้อมูลสมมติ) |
| 12 | `profile_image_path` | VARCHAR(255) | NULL |  |  |  | พาธไฟล์รูปโปรไฟล์ |
| 13 | `created_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่สร้างระเบียน |
| 14 | `updated_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่แก้ไขล่าสุด (trigger fn_set_updated_at ตั้งให้อัตโนมัติ) |
| 15 | `deleted_at` | TIMESTAMPTZ | NULL |  |  |  | M8: ซ่อนระเบียนที่บันทึกผิด (ไม่ใช่การสิ้นสุดการจ้าง) ต้องไม่เป็น ACTIVE |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `termination_date IS NULL OR termination_date >= hire_date`
- CHECK `supervisor_emp_id IS NULL OR supervisor_emp_id <> emp_id`
- CHECK `status <> 'TERMINATED' OR termination_date IS NOT NULL` — M7
- CHECK `deleted_at IS NULL OR status <> 'ACTIVE'` — M8
- UNIQUE INDEX `uq_employees_email_lower` (lower(email)) WHERE email IS NOT NULL
- INDEX `ix_employees_dept` (dept_id) WHERE deleted_at IS NULL
- INDEX `ix_employees_name_trgm` USING gin (full_name gin_trgm_ops)
- TRIGGER `trg_employees_no_delete` BEFORE DELETE FOR EACH ROW → `fn_block_mutation()`
- TRIGGER `trg_employees_no_truncate` BEFORE TRUNCATE FOR EACH STATEMENT → `fn_block_mutation()`
- TRIGGER `trg_employees_updated_at` BEFORE UPDATE FOR EACH ROW → `fn_set_updated_at()`

### 2) ผู้ใช้ สิทธิ์ (RBAC) เซสชัน

#### 3.5 `roles` [B]

บทบาทผู้ใช้ 19 Role ตาม MASTER_PROMPT ข้อ 5

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `role_id` | INTEGER | NN | ID | PK |  | รหัส Role (PK) |
| 2 | `role_code` | VARCHAR(30) | NN |  | UK |  | รหัส Role เช่น SUPER_ADMIN |
| 3 | `role_name_th` | VARCHAR(80) | NN |  |  |  | ชื่อ Role (ไทย) |
| 4 | `role_name_en` | VARCHAR(80) | NN |  |  |  | ชื่อ Role (อังกฤษ) |
| 5 | `is_system` | BOOLEAN | NN | FALSE |  |  | Role ของระบบ (ห้ามลบผ่านหน้า Admin) |

#### 3.6 `permissions` [B]

สิทธิ์ละเอียดรายโมดูลและการกระทำ เช่น salary:view

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `permission_id` | INTEGER | NN | ID | PK |  | รหัสสิทธิ์ (PK) |
| 2 | `perm_code` | VARCHAR(60) | NN |  | UK |  | รหัสสิทธิ์ เช่น salary:view |
| 3 | `module` | VARCHAR(30) | NN |  |  |  | โมดูลที่สิทธิ์นี้ใช้ |
| 4 | `action` | VARCHAR(10) | NN |  |  | action IN ('view','create','update','delete','approve','report') | การกระทำ (ดู/เพิ่ม/แก้/ลบหรือยกเลิก/อนุมัติ/ดูรายงาน) |
| 5 | `description` | VARCHAR(200) | NULL |  |  |  | คำอธิบายสิทธิ์ |

#### 3.7 `role_permissions` [B]

จับคู่ Role กับ Permission

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `role_id` | INTEGER | NN |  | PK (ร่วม); FK→roles.role_id CASCADE |  | Role (PK ร่วม) |
| 2 | `permission_id` | INTEGER | NN |  | PK (ร่วม); FK→permissions.permission_id CASCADE |  | สิทธิ์ (PK ร่วม) |

#### 3.8 `users` [B]

บัญชีผู้ใช้ เป็นพนักงานหรือลูกค้าอย่างใดอย่างหนึ่ง ห้าม DELETE ปิดบัญชีด้วย is_active/deactivated_at

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `user_id` | BIGINT | NN | ID | PK |  | รหัสผู้ใช้ (PK) |
| 2 | `username` | VARCHAR(50) | NN |  |  |  | ชื่อผู้ใช้ unique แบบไม่สนตัวพิมพ์ผ่าน uq_users_username_lower (L1) |
| 3 | `password_hash` | VARCHAR(255) | NN |  |  |  | รหัสผ่านที่ hash แล้ว (ห้ามเก็บข้อความธรรมดา) |
| 4 | `emp_id` | VARCHAR(10) | NULL |  | UK; FK→employees.emp_id RESTRICT |  | พนักงานเจ้าของบัญชี (1 พนักงาน : ≤ 1 บัญชี) |
| 5 | `customer_id` | BIGINT | NULL |  | FK→customers.customer_id RESTRICT |  | ลูกค้าเจ้าของบัญชี (บัญชี Customer Portal) |
| 6 | `is_active` | BOOLEAN | NN | TRUE |  |  | บัญชีเปิดใช้งาน |
| 7 | `deactivated_at` | TIMESTAMPTZ | NULL |  |  |  | วันเวลาที่ปิดบัญชี (ต้องมีเมื่อ is_active = FALSE) |
| 8 | `must_change_password` | BOOLEAN | NN | FALSE |  |  | บังคับเปลี่ยนรหัสผ่านเมื่อเข้าสู่ระบบครั้งถัดไป |
| 9 | `failed_login_count` | SMALLINT | NN | 0 |  |  | จำนวนครั้งที่เข้าสู่ระบบผิดติดกัน |
| 10 | `locked_until` | TIMESTAMPTZ | NULL |  |  |  | ล็อกบัญชีชั่วคราวถึงเวลานี้ |
| 11 | `last_login_at` | TIMESTAMPTZ | NULL |  |  |  | เข้าสู่ระบบล่าสุด |
| 12 | `created_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่สร้างระเบียน |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `(emp_id IS NOT NULL)::int + (customer_id IS NOT NULL)::int = 1` — บัญชีหนึ่งเป็นพนักงานหรือลูกค้าอย่างใดอย่างหนึ่งเท่านั้น
- CHECK `is_active OR deactivated_at IS NOT NULL`
- UNIQUE INDEX `uq_users_username_lower` (lower(username))
- INDEX `ix_users_customer` (customer_id)
- TRIGGER `trg_users_no_delete` BEFORE DELETE FOR EACH ROW → `fn_block_mutation()`
- TRIGGER `trg_users_no_truncate` BEFORE TRUNCATE FOR EACH STATEMENT → `fn_block_mutation()`

#### 3.9 `user_roles` [B]

ผู้ใช้กับ Role (หนึ่งผู้ใช้มีได้หลาย Role)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `user_id` | BIGINT | NN |  | PK (ร่วม); FK→users.user_id RESTRICT |  | ผู้ใช้ (PK ร่วม) |
| 2 | `role_id` | INTEGER | NN |  | PK (ร่วม); FK→roles.role_id RESTRICT |  | Role (PK ร่วม) |
| 3 | `assigned_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่กำหนด Role |

#### 3.10 `user_sessions` [B]

เซสชันเข้าสู่ระบบและ CSRF token เก็บเฉพาะ hash ของ token

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `token_hash` | VARCHAR(64) | NN |  | PK |  | SHA-256 ของ session token (PK) |
| 2 | `user_id` | BIGINT | NN |  | FK→users.user_id RESTRICT |  | ผู้ใช้ของเซสชัน |
| 3 | `csrf_token` | VARCHAR(64) | NN |  |  |  | CSRF token ของเซสชัน |
| 4 | `created_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่สร้างระเบียน |
| 5 | `expires_at` | TIMESTAMPTZ | NN |  |  |  | เวลาหมดอายุ |
| 6 | `revoked_at` | TIMESTAMPTZ | NULL |  |  |  | เวลาที่ออกจากระบบหรือถูกเพิกถอน |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `expires_at > created_at`
- INDEX `ix_user_sessions_user` (user_id)

### 3) [A] เงินเดือน โครงการ การมอบหมาย  (แกน Mini-ERP)

#### 3.11 `salaries` [A]

ประวัติเงินเดือน append-only เพิ่มรายการใหม่เท่านั้น เงินเดือนปัจจุบันดูจาก v_current_salary

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `salary_id` | BIGINT | NN | ID | PK |  | รหัสรายการเงินเดือน (PK) |
| 2 | `emp_id` | VARCHAR(10) | NN |  | UK(emp_id, effective_date); FK→employees.emp_id RESTRICT |  | รหัสพนักงาน |
| 3 | `base_salary` | BIGINT | NN |  |  | base_salary > 0 | ฐานเงินเดือน (บาทเต็มบาท) |
| 4 | `effective_date` | DATE | NN |  | UK(emp_id, effective_date) |  | วันที่มีผล (ห้ามซ้ำต่อพนักงาน) |
| 5 | `reason` | VARCHAR(200) | NULL |  |  |  | เหตุผลการปรับเงินเดือน |
| 6 | `created_by_user_id` | BIGINT | NULL |  | FK→users.user_id RESTRICT |  | ผู้บันทึก (RESTRICT เพราะตารางนี้ append-only) |
| 7 | `created_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่สร้างระเบียน |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- UNIQUE (emp_id, effective_date)
- INDEX `ix_salaries_emp_eff` (emp_id, effective_date DESC)
- TRIGGER `trg_salaries_append_only` BEFORE UPDATE OR DELETE FOR EACH ROW → `fn_block_mutation()`
- TRIGGER `trg_salaries_no_truncate` BEFORE TRUNCATE FOR EACH STATEMENT → `fn_block_mutation()`

#### 3.12 `projects` [A]

โครงการ "โครงการล่าช้า" คำนวณจาก end_date < วันนี้ และสถานะยังไม่ COMPLETED ไม่เก็บเป็นคอลัมน์

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `project_id` | VARCHAR(10) | NN |  | PK | project_id ~ '^P[0-9]{3,6}$' | รหัสโครงการ เช่น P001 (PK) |
| 2 | `project_name` | VARCHAR(200) | NN |  |  |  | ชื่อโครงการ |
| 3 | `description` | TEXT | NULL |  |  |  | รายละเอียดโครงการ |
| 4 | `customer_id` | BIGINT | NULL |  | FK→customers.customer_id RESTRICT |  | ลูกค้า (nullable) |
| 5 | `manager_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id RESTRICT |  | ผู้จัดการโครงการ |
| 6 | `project_value` | BIGINT | NN |  |  | project_value >= 0 | มูลค่าโครงการ (บาทเต็มบาท) |
| 7 | `budget_amount` | BIGINT | NULL |  |  | budget_amount >= 0 | งบประมาณ (บาทเต็มบาท) |
| 8 | `start_date` | DATE | NULL |  |  |  | วันเริ่มต้น |
| 9 | `end_date` | DATE | NULL |  |  |  | วันสิ้นสุด |
| 10 | `status` | VARCHAR(20) | NN | 'ACTIVE' |  | status IN ('PLANNING','ACTIVE','ON_HOLD','COMPLETED','CANCELLED') | สถานะโครงการ (COMPLETED/CANCELLED = ปิดแล้ว: H2) |
| 11 | `progress_pct` | SMALLINT | NN | 0 |  | progress_pct BETWEEN 0 AND 100 | ความคืบหน้า (%) |
| 12 | `created_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่สร้างระเบียน |
| 13 | `updated_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่แก้ไขล่าสุด (trigger fn_set_updated_at ตั้งให้อัตโนมัติ) |
| 14 | `deleted_at` | TIMESTAMPTZ | NULL |  |  |  | Soft delete: วันเวลาที่ซ่อนระเบียน (NULL = ใช้งานอยู่) |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `end_date IS NULL OR start_date IS NULL OR end_date >= start_date`
- INDEX `ix_projects_status` (status) WHERE deleted_at IS NULL
- INDEX `ix_projects_customer` (customer_id)
- TRIGGER `trg_projects_no_truncate` BEFORE TRUNCATE FOR EACH STATEMENT → `fn_block_mutation()`
- TRIGGER `trg_projects_updated_at` BEFORE UPDATE FOR EACH ROW → `fn_set_updated_at()`

#### 3.13 `project_assignments` [A]

การมอบหมายพนักงานเข้าโครงการ (Many-to-Many พร้อมประวัติ) end_date IS NULL = ยังรับผิดชอบอยู่

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `assignment_id` | BIGINT | NN | ID | PK |  | รหัสการมอบหมาย (PK) |
| 2 | `emp_id` | VARCHAR(10) | NN |  | FK→employees.emp_id RESTRICT |  | พนักงาน |
| 3 | `project_id` | VARCHAR(10) | NN |  | FK→projects.project_id RESTRICT |  | โครงการ |
| 4 | `role` | VARCHAR(60) | NN |  |  |  | บทบาทในโครงการ |
| 5 | `allocation_pct` | SMALLINT | NN | 100 |  | allocation_pct BETWEEN 1 AND 100 | สัดส่วนการจัดสรร (%) ผลรวมของงานที่เปิดอยู่ ≤ 100 ตรวจที่ Service |
| 6 | `assigned_date` | DATE | NN | CURRENT_DATE |  |  | วันที่ได้รับมอบหมาย (DEFAULT CURRENT_DATE ตาม timezone ของฐาน Asia/Bangkok) |
| 7 | `end_date` | DATE | NULL |  |  |  | วันสิ้นสุดการมอบหมาย NULL = ยังรับผิดชอบอยู่ ปิดด้วยการใส่วันที่ ไม่ลบประวัติ |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `end_date IS NULL OR end_date >= assigned_date`
- UNIQUE INDEX `uq_assignment_active` (emp_id, project_id) WHERE end_date IS NULL
- INDEX `ix_assign_emp_active` (emp_id) WHERE end_date IS NULL
- INDEX `ix_assign_project` (project_id)
- TRIGGER `trg_project_assignments_guard` BEFORE INSERT OR UPDATE FOR EACH ROW → `fn_project_assignments_guard()`
- TRIGGER `trg_assignments_no_truncate` BEFORE TRUNCATE FOR EACH STATEMENT → `fn_block_mutation()`

#### 3.14 `employee_position_history` [B]

ประวัติการเปลี่ยนตำแหน่ง

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `history_id` | BIGINT | NN | ID | PK |  | รหัสประวัติ (PK) |
| 2 | `emp_id` | VARCHAR(10) | NN |  | UK(emp_id, effective_date); FK→employees.emp_id RESTRICT |  | รหัสพนักงาน |
| 3 | `position_id` | INTEGER | NN |  | FK→positions.position_id RESTRICT |  | ตำแหน่งใหม่ |
| 4 | `effective_date` | DATE | NN |  | UK(emp_id, effective_date) |  | วันที่มีผล |
| 5 | `note` | VARCHAR(200) | NULL |  |  |  | หมายเหตุ |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- UNIQUE (emp_id, effective_date)

#### 3.15 `employee_department_history` [B]

ประวัติการย้ายแผนก

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `history_id` | BIGINT | NN | ID | PK |  | รหัสประวัติ (PK) |
| 2 | `emp_id` | VARCHAR(10) | NN |  | UK(emp_id, effective_date); FK→employees.emp_id RESTRICT |  | รหัสพนักงาน |
| 3 | `dept_id` | INTEGER | NN |  | FK→departments.dept_id RESTRICT |  | แผนกใหม่ |
| 4 | `effective_date` | DATE | NN |  | UK(emp_id, effective_date) |  | วันที่มีผล |
| 5 | `note` | VARCHAR(200) | NULL |  |  |  | หมายเหตุ |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- UNIQUE (emp_id, effective_date)

### 4) [B] Workflow อนุมัติ (ใช้ร่วมทุกโมดูล)

#### 3.16 `approval_workflows` [B]

นิยาม Workflow อนุมัติ 7 ชนิด

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `workflow_id` | INTEGER | NN | ID | PK |  | รหัส Workflow (PK) |
| 2 | `workflow_code` | VARCHAR(30) | NN |  | UK | workflow_code IN ('LEAVE','PURCHASE_REQ','PURCHASE_ORDER','DOCUMENT','EXPENSE','QUOTATION','PAYMENT') | ชนิด Workflow |
| 3 | `workflow_name` | VARCHAR(100) | NN |  |  |  | ชื่อ Workflow |
| 4 | `is_active` | BOOLEAN | NN | TRUE |  |  | เปิดใช้งานอยู่หรือไม่ |

#### 3.17 `approval_workflow_steps` [B]

ลำดับขั้นและผู้อนุมัติของแต่ละ Workflow

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `step_id` | INTEGER | NN | ID | PK |  | รหัสขั้น (PK) |
| 2 | `workflow_id` | INTEGER | NN |  | UK(workflow_id, step_order); FK→approval_workflows.workflow_id CASCADE |  | Workflow |
| 3 | `step_order` | SMALLINT | NN |  | UK(workflow_id, step_order) | step_order >= 1 | ลำดับขั้น เริ่มที่ 1 |
| 4 | `step_name` | VARCHAR(100) | NN |  |  |  | ชื่อขั้น |
| 5 | `approver_type` | VARCHAR(15) | NN |  |  | approver_type IN ('SUPERVISOR','ROLE','SPECIFIC_USER') | วิธีหาผู้อนุมัติ: หัวหน้า / ตาม Role / ผู้ใช้ที่ระบุ |
| 6 | `approver_role_id` | INTEGER | NULL |  | FK→roles.role_id RESTRICT |  | Role ผู้อนุมัติ (เมื่อ approver_type = ROLE) |
| 7 | `approver_user_id` | BIGINT | NULL |  | FK→users.user_id RESTRICT |  | ผู้ใช้ผู้อนุมัติ (เมื่อ approver_type = SPECIFIC_USER) |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `(approver_type = 'ROLE' AND approver_role_id IS NOT NULL) OR (approver_type = 'SPECIFIC_USER' AND approver_user_id IS NOT NULL) OR (approver_type = 'SUPERVISOR')`
- UNIQUE (workflow_id, step_order)

#### 3.18 `approval_requests` [B]

คำขออนุมัติ อ้างเอกสารต้นทางแบบ polymorphic (entity_type + entity_id)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `approval_request_id` | BIGINT | NN | ID | PK |  | รหัสคำขออนุมัติ (PK) |
| 2 | `workflow_id` | INTEGER | NN |  | FK→approval_workflows.workflow_id RESTRICT |  | Workflow ที่ใช้ |
| 3 | `entity_type` | VARCHAR(30) | NN |  |  | entity_type IN ('leave_requests','purchase_requisitions','purchase_orders', 'documents','expenses','quotations','payment_vouchers') | ตารางต้นทาง (L6: จำกัด 7 ค่า) |
| 4 | `entity_id` | VARCHAR(40) | NN |  |  |  | รหัสระเบียนต้นทาง (polymorphic ตรวจที่ Service) |
| 5 | `requested_by_user_id` | BIGINT | NN |  | FK→users.user_id RESTRICT |  | ผู้สร้างคำขอ |
| 6 | `current_step_order` | SMALLINT | NN | 1 |  |  | ขั้นปัจจุบัน |
| 7 | `status` | VARCHAR(15) | NN | 'PENDING' |  | status IN ('PENDING','APPROVED','REJECTED','RETURNED','CANCELLED') | สถานะคำขอ |
| 8 | `note` | VARCHAR(300) | NULL |  |  |  | หมายเหตุ |
| 9 | `submitted_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่ส่งคำขอ |
| 10 | `completed_at` | TIMESTAMPTZ | NULL |  |  |  | วันเวลาที่ดำเนินการเสร็จ (อนุมัติ/ปฏิเสธ/ยกเลิก) |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- INDEX `ix_approval_entity` (entity_type, entity_id)

#### 3.19 `approval_actions` [B]

ประวัติการดำเนินการในคำขออนุมัติ append-only

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `action_id` | BIGINT | NN | ID | PK |  | รหัสการดำเนินการ (PK) |
| 2 | `approval_request_id` | BIGINT | NN |  | FK→approval_requests.approval_request_id RESTRICT |  | คำขออนุมัติ |
| 3 | `step_order` | SMALLINT | NN |  |  |  | ขั้นที่ดำเนินการ |
| 4 | `action` | VARCHAR(10) | NN |  |  | action IN ('SUBMIT','APPROVE','REJECT','RETURN','CANCEL') | การดำเนินการ |
| 5 | `acted_by_user_id` | BIGINT | NN |  | FK→users.user_id RESTRICT |  | ผู้ดำเนินการ |
| 6 | `acted_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่ดำเนินการ |
| 7 | `comment` | VARCHAR(500) | NULL |  |  |  | ความเห็น |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- INDEX `ix_approval_actions_req` (approval_request_id)
- TRIGGER `trg_approval_actions_append_only` BEFORE UPDATE OR DELETE FOR EACH ROW → `fn_block_mutation()`
- TRIGGER `trg_approval_actions_no_truncate` BEFORE TRUNCATE FOR EACH STATEMENT → `fn_block_mutation()`

### 5) [B] การตั้งค่าระบบ / บันทึกการใช้งาน

#### 3.20 `company_profile` [B]

ข้อมูลบริษัท RMUTP ENGINEERING (มีแถวเดียว)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `company_id` | SMALLINT | NN |  | PK | company_id = 1 | ต้องเป็น 1 (บังคับให้มีแถวเดียว) |
| 2 | `name_th` | VARCHAR(200) | NN |  |  |  | ชื่อบริษัท (ไทย) |
| 3 | `name_en` | VARCHAR(200) | NULL |  |  |  | ชื่อบริษัท (อังกฤษ) |
| 4 | `address` | TEXT | NULL |  |  |  | ที่อยู่ (ข้อมูลสมมติ) |
| 5 | `phone` | VARCHAR(30) | NULL |  |  |  | เบอร์โทรศัพท์ (ข้อมูลสมมติ) |
| 6 | `email` | VARCHAR(150) | NULL |  |  |  | อีเมล (ข้อมูลสมมติ) |
| 7 | `tax_id` | VARCHAR(20) | NULL |  |  |  | เลขประจำตัวผู้เสียภาษี (ข้อมูลสมมติ) |

#### 3.21 `fiscal_years` [B]

ปีงบประมาณ ใช้ตรวจวันที่ตอน POST สมุดรายวัน (L7)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `fiscal_year_id` | SMALLINT | NN | ID | PK |  | รหัสปีงบประมาณ (PK) |
| 2 | `year_no` | SMALLINT | NN |  | UK |  | ปีงบประมาณ (ค.ศ.) |
| 3 | `start_date` | DATE | NN |  |  |  | วันเริ่มต้น |
| 4 | `end_date` | DATE | NN |  |  |  | วันสิ้นสุด |
| 5 | `is_current` | BOOLEAN | NN | FALSE |  |  | ปีปัจจุบัน (มีได้ปีเดียว: uq_fiscal_current) |
| 6 | `is_closed` | BOOLEAN | NN | FALSE |  |  | ปิดปีแล้ว (POST สมุดรายวันในปีนี้ไม่ได้) |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `end_date > start_date`
- UNIQUE INDEX `uq_fiscal_current` (is_current) WHERE is_current

#### 3.22 `holidays` [B]

วันหยุดบริษัท

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `holiday_id` | INTEGER | NN | ID | PK |  | รหัสวันหยุด (PK) |
| 2 | `holiday_date` | DATE | NN |  | UK |  | วันที่หยุด |
| 3 | `holiday_name` | VARCHAR(120) | NN |  |  |  | ชื่อวันหยุด |
| 4 | `is_active` | BOOLEAN | NN | TRUE |  |  | เปิดใช้งานอยู่หรือไม่ |

#### 3.23 `system_settings` [B]

ค่าตั้งระบบทั่วไปแบบข้อความ (ห้ามเก็บจำนวนเงิน)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `setting_key` | VARCHAR(60) | NN |  | PK |  | คีย์ของค่าตั้ง |
| 2 | `setting_value` | VARCHAR(500) | NN |  |  |  | ค่า (ข้อความ) ห้ามเก็บจำนวนเงิน |
| 3 | `description` | VARCHAR(200) | NULL |  |  |  | คำอธิบาย |
| 4 | `updated_by_user_id` | BIGINT | NULL |  | FK→users.user_id RESTRICT |  | ผู้แก้ไขล่าสุด |
| 5 | `updated_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่แก้ไขล่าสุด (ตั้งโดย Service) |

#### 3.24 `payroll_settings` [B]

ค่าตั้ง Payroll จำลองที่ปรับได้จากหน้า Admin แยกอัตรากับจำนวนเงิน (H1)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `setting_key` | VARCHAR(40) | NN |  | PK |  | คีย์ เช่น sso_rate_pct, ot_multiplier, sso_monthly_cap |
| 2 | `value_type` | VARCHAR(10) | NN |  |  | value_type IN ('RATE','AMOUNT') | ชนิดค่า: RATE = อัตรา/ตัวคูณ, AMOUNT = จำนวนเงิน (H1) |
| 3 | `rate_value` | NUMERIC(12,4) | NULL |  |  | rate_value >= 0 | ค่าอัตราหรือตัวคูณ (มีเมื่อ value_type = RATE) |
| 4 | `amount_value` | BIGINT | NULL |  |  | amount_value >= 0 | ค่าจำนวนเงิน บาทเต็มบาท (มีเมื่อ value_type = AMOUNT) |
| 5 | `description` | VARCHAR(200) | NULL |  |  |  | คำอธิบาย |
| 6 | `updated_by_user_id` | BIGINT | NULL |  | FK→users.user_id RESTRICT |  | ผู้แก้ไขล่าสุด |
| 7 | `updated_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่แก้ไขล่าสุด (ตั้งโดย Service) |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `(value_type = 'RATE' AND rate_value IS NOT NULL AND amount_value IS NULL) OR (value_type = 'AMOUNT' AND amount_value IS NOT NULL AND rate_value IS NULL)`

#### 3.25 `payroll_tax_brackets` [B]

ขั้นภาษีเงินได้จำลอง (ไม่ใช่อัตราตามกฎหมายจริง)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `bracket_id` | INTEGER | NN | ID | PK |  | รหัสขั้นภาษี (PK) |
| 2 | `min_income` | BIGINT | NN |  |  | min_income >= 0 | เงินได้ต่อปีขั้นต่ำของขั้น (บาท) |
| 3 | `max_income` | BIGINT | NULL |  |  |  | เงินได้ต่อปีสูงสุดของขั้น (NULL = ไม่จำกัด) |
| 4 | `rate_pct` | NUMERIC(5,2) | NN |  |  | rate_pct BETWEEN 0 AND 100 | อัตราภาษี (%) จำลอง |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `max_income IS NULL OR max_income > min_income`

#### 3.26 `backup_logs` [B]

บันทึกการสำรองและกู้คืนฐานข้อมูล

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `backup_id` | BIGINT | NN | ID | PK |  | รหัสรายการ (PK) |
| 2 | `kind` | VARCHAR(10) | NN |  |  | kind IN ('BACKUP','RESTORE') | ชนิด: สำรองหรือกู้คืน |
| 3 | `file_name` | VARCHAR(255) | NN |  |  |  | ชื่อไฟล์ pg_dump |
| 4 | `source_db` | VARCHAR(63) | NULL |  |  |  | ฐานต้นทาง |
| 5 | `target_db` | VARCHAR(63) | NULL |  |  |  | ฐานปลายทาง (กู้คืนไปฐานใหม่เสมอ) |
| 6 | `status` | VARCHAR(10) | NN |  |  | status IN ('STARTED','SUCCESS','FAILED') | ผลการทำงาน |
| 7 | `note` | VARCHAR(500) | NULL |  |  |  | หมายเหตุ |
| 8 | `performed_by_user_id` | BIGINT | NULL |  | FK→users.user_id RESTRICT |  | ผู้สั่งทำงาน |
| 9 | `started_at` | TIMESTAMPTZ | NN | now() |  |  | เวลาเริ่ม |
| 10 | `finished_at` | TIMESTAMPTZ | NULL |  |  |  | เวลาเสร็จ |

#### 3.27 `login_history` [B]

ประวัติการเข้าสู่ระบบทั้งสำเร็จและล้มเหลว append-only

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `login_id` | BIGINT | NN | ID | PK |  | รหัสรายการ (PK) |
| 2 | `user_id` | BIGINT | NULL |  | FK→users.user_id RESTRICT |  | ผู้ใช้ (NULL เมื่อ username ไม่มีในระบบ) |
| 3 | `username_tried` | VARCHAR(50) | NN |  |  |  | ชื่อผู้ใช้ที่พิมพ์ |
| 4 | `success` | BOOLEAN | NN |  |  |  | สำเร็จหรือไม่ |
| 5 | `ip_address` | INET | NULL |  |  |  | IP ของผู้ใช้ |
| 6 | `user_agent` | VARCHAR(300) | NULL |  |  |  | User-Agent ของเบราว์เซอร์ |
| 7 | `logged_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่พยายามเข้าสู่ระบบ |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- INDEX `ix_login_history_user` (user_id, logged_at DESC)
- TRIGGER `trg_login_history_append_only` BEFORE UPDATE OR DELETE FOR EACH ROW → `fn_block_mutation()`
- TRIGGER `trg_login_history_no_truncate` BEFORE TRUNCATE FOR EACH STATEMENT → `fn_block_mutation()`

#### 3.28 `audit_logs` [B]

Audit Log ของการเปลี่ยนแปลงข้อมูล append-only

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `audit_id` | BIGINT | NN | ID | PK |  | รหัสรายการ (PK) |
| 2 | `user_id` | BIGINT | NULL |  | FK→users.user_id RESTRICT |  | ผู้กระทำ (NULL = ระบบ) |
| 3 | `action` | VARCHAR(30) | NN |  |  |  | การกระทำ เช่น CREATE/UPDATE/LOGIN/EXPORT |
| 4 | `entity_table` | VARCHAR(60) | NN |  |  |  | ตารางที่ถูกกระทำ |
| 5 | `entity_id` | VARCHAR(40) | NULL |  |  |  | รหัสระเบียนที่ถูกกระทำ |
| 6 | `old_data` | JSONB | NULL |  |  |  | ค่าก่อนเปลี่ยน (JSONB) |
| 7 | `new_data` | JSONB | NULL |  |  |  | ค่าหลังเปลี่ยน (JSONB) |
| 8 | `ip_address` | INET | NULL |  |  |  | IP ของผู้กระทำ |
| 9 | `created_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่สร้างระเบียน |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- INDEX `ix_audit_entity` (entity_table, entity_id)
- INDEX `ix_audit_created` (created_at DESC)
- TRIGGER `trg_audit_append_only` BEFORE UPDATE OR DELETE FOR EACH ROW → `fn_block_mutation()`
- TRIGGER `trg_audit_no_truncate` BEFORE TRUNCATE FOR EACH STATEMENT → `fn_block_mutation()`

### 6) [B] ลงเวลาและการลา

#### 3.29 `shifts` [B]

กะการทำงาน

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `shift_id` | INTEGER | NN | ID | PK |  | รหัสกะ (PK) |
| 2 | `shift_name` | VARCHAR(60) | NN |  | UK |  | ชื่อกะ |
| 3 | `start_time` | TIME | NN |  |  |  | เวลาเริ่มกะ |
| 4 | `end_time` | TIME | NN |  |  |  | เวลาสิ้นสุดกะ |
| 5 | `late_grace_min` | SMALLINT | NN | 0 |  | late_grace_min >= 0 | นาทีผ่อนผันก่อนนับว่ามาสาย |

#### 3.30 `employee_shifts` [B]

กะของพนักงานตามช่วงเวลา (นับตั้งแต่ effective_date)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `emp_id` | VARCHAR(10) | NN |  | PK (ร่วม); FK→employees.emp_id RESTRICT |  | พนักงาน (PK ร่วม) |
| 2 | `shift_id` | INTEGER | NN |  | FK→shifts.shift_id RESTRICT |  | กะ |
| 3 | `effective_date` | DATE | NN |  | PK (ร่วม) |  | ใช้กะนี้ตั้งแต่วันที่ (PK ร่วม) |

#### 3.31 `attendance` [B]

การลงเวลาเข้า-ออกงาน พิกัด GPS เป็นค่าจำลอง ไม่ขอพิกัดจริง

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `attendance_id` | BIGINT | NN | ID | PK |  | รหัสรายการ (PK) |
| 2 | `emp_id` | VARCHAR(10) | NN |  | UK(emp_id, work_date); FK→employees.emp_id RESTRICT |  | รหัสพนักงาน |
| 3 | `work_date` | DATE | NN |  | UK(emp_id, work_date) |  | วันทำงาน (1 รายการต่อคนต่อวัน) |
| 4 | `shift_id` | INTEGER | NULL |  | FK→shifts.shift_id RESTRICT |  | กะของวันนั้น |
| 5 | `check_in` | TIMESTAMPTZ | NULL |  |  |  | เวลาเข้างาน |
| 6 | `check_out` | TIMESTAMPTZ | NULL |  |  |  | เวลาออกงาน (ต้องหลังเวลาเข้า) |
| 7 | `check_in_lat` | NUMERIC(9,6) | NULL |  |  |  | ละติจูดตอนเข้างาน (จำลอง) |
| 8 | `check_in_lng` | NUMERIC(9,6) | NULL |  |  |  | ลองจิจูดตอนเข้างาน (จำลอง) |
| 9 | `check_out_lat` | NUMERIC(9,6) | NULL |  |  |  | ละติจูดตอนออกงาน (จำลอง) |
| 10 | `check_out_lng` | NUMERIC(9,6) | NULL |  |  |  | ลองจิจูดตอนออกงาน (จำลอง) |
| 11 | `location_label` | VARCHAR(80) | NULL |  |  |  | ชื่อสถานที่จำลอง |
| 12 | `status` | VARCHAR(10) | NN | 'PRESENT' |  | status IN ('PRESENT','LATE','ABSENT','LEAVE','HOLIDAY') | สถานะการมาทำงาน |
| 13 | `late_minutes` | INTEGER | NN | 0 |  | late_minutes >= 0 | นาทีที่มาสาย |
| 14 | `ot_minutes` | INTEGER | NN | 0 |  | ot_minutes >= 0 | นาทีทำงานล่วงเวลา |
| 15 | `source` | VARCHAR(15) | NN | 'SIMULATED_GPS' |  | source IN ('SIMULATED_GPS','MANUAL') | ที่มาของการลงเวลา: GPS จำลอง หรือบันทึกโดยเจ้าหน้าที่ |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `check_out IS NULL OR check_in IS NULL OR check_out > check_in`
- UNIQUE (emp_id, work_date)
- INDEX `ix_attendance_date` (work_date)

#### 3.32 `leave_types` [B]

ประเภทการลา เช่น ลาป่วย ลากิจ ลาพักร้อน ลาคลอด

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `leave_type_id` | INTEGER | NN | ID | PK |  | รหัสประเภทการลา (PK) |
| 2 | `leave_code` | VARCHAR(20) | NN |  | UK |  | รหัสประเภท เช่น SICK |
| 3 | `name_th` | VARCHAR(60) | NN |  |  |  | ชื่อประเภท (ไทย) |
| 4 | `name_en` | VARCHAR(60) | NULL |  |  |  | ชื่อประเภท (อังกฤษ) |
| 5 | `default_days_per_year` | NUMERIC(4,1) | NN | 0 |  | default_days_per_year >= 0 | จำนวนวันลาตั้งต้นต่อปี |
| 6 | `is_paid` | BOOLEAN | NN | TRUE |  |  | ได้รับค่าจ้างหรือไม่ |

#### 3.33 `leave_balances` [B]

สิทธิ์วันลาต่อปี (ปี ค.ศ.) ยอดคงเหลือดูจาก v_leave_balance

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `balance_id` | BIGINT | NN | ID | PK |  | รหัสรายการ (PK) |
| 2 | `emp_id` | VARCHAR(10) | NN |  | UK(emp_id, leave_type_id, year_no); FK→employees.emp_id RESTRICT |  | รหัสพนักงาน |
| 3 | `leave_type_id` | INTEGER | NN |  | UK(emp_id, leave_type_id, year_no); FK→leave_types.leave_type_id RESTRICT |  | ประเภทการลา |
| 4 | `year_no` | SMALLINT | NN |  | UK(emp_id, leave_type_id, year_no) | year_no BETWEEN 2000 AND 2200 | ปี ค.ศ. 2000–2200 (กันใส่ปี พ.ศ.: M6) |
| 5 | `entitled_days` | NUMERIC(4,1) | NN |  |  | entitled_days >= 0 | จำนวนวันที่มีสิทธิ์ในปีนั้น |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- UNIQUE (emp_id, leave_type_id, year_no)

#### 3.34 `leave_requests` [B]

ใบลา 1 ใบต้องอยู่ในปีปฏิทินเดียวกัน (M6)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `leave_request_id` | BIGINT | NN | ID | PK |  | รหัสใบลา (PK) |
| 2 | `emp_id` | VARCHAR(10) | NN |  | FK→employees.emp_id RESTRICT |  | รหัสพนักงาน |
| 3 | `leave_type_id` | INTEGER | NN |  | FK→leave_types.leave_type_id RESTRICT |  | ประเภทการลา |
| 4 | `start_date` | DATE | NN |  |  |  | วันเริ่มลา (ต้องปีเดียวกับ end_date: M6) |
| 5 | `end_date` | DATE | NN |  |  |  | วันสิ้นสุดการลา |
| 6 | `days` | NUMERIC(4,1) | NN |  |  | days > 0 | จำนวนวันลา (รองรับครึ่งวัน) |
| 7 | `reason` | VARCHAR(500) | NULL |  |  |  | เหตุผลการลา |
| 8 | `status` | VARCHAR(10) | NN | 'PENDING' |  | status IN ('DRAFT','PENDING','APPROVED','REJECTED','CANCELLED') | สถานะใบลา |
| 9 | `approval_request_id` | BIGINT | NULL |  | FK→approval_requests.approval_request_id SET NULL |  | คำขออนุมัติที่ผูกกับเอกสารนี้ |
| 10 | `created_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่สร้างระเบียน |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `end_date >= start_date`
- CHECK `EXTRACT(YEAR FROM start_date) = EXTRACT(YEAR FROM end_date)` — M6: ใบลา 1 ใบต้องอยู่ในปีปฏิทินเดียวกัน (ลาข้ามปีให้แยกยื่น 2 ใบ)
- INDEX `ix_leave_emp_status` (emp_id, status)

### 7) [B] Payroll (จำลอง)

#### 3.35 `payroll_runs` [B]

รอบคำนวณเงินเดือนรายเดือน มีกติกาสถานะบังคับด้วย trigger (M1)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `payroll_run_id` | BIGINT | NN | ID | PK; UK(payroll_run_id, period_year, period_month) |  | รหัสรอบเงินเดือน (PK) |
| 2 | `period_year` | SMALLINT | NN |  | UK(period_year, period_month); UK(payroll_run_id, period_year, period_month) |  | ปีของงวด (ค.ศ.) |
| 3 | `period_month` | SMALLINT | NN |  | UK(period_year, period_month); UK(payroll_run_id, period_year, period_month) | period_month BETWEEN 1 AND 12 | เดือนของงวด (1–12) |
| 4 | `status` | VARCHAR(15) | NN | 'DRAFT' |  | status IN ('DRAFT','CALCULATED','APPROVED','PAID_SIMULATED') | สถานะรอบ (M1: INSERT ได้เฉพาะ DRAFT/CALCULATED) |
| 5 | `run_by_user_id` | BIGINT | NULL |  | FK→users.user_id RESTRICT |  | ผู้สั่งคำนวณ |
| 6 | `created_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่สร้างระเบียน |
| 7 | `approved_at` | TIMESTAMPTZ | NULL |  |  |  | วันเวลาที่อนุมัติ (trigger ตั้งให้เมื่อเข้าสถานะ APPROVED) |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `(status IN ('APPROVED','PAID_SIMULATED')) = (approved_at IS NOT NULL)`
- UNIQUE (period_year, period_month)
- UNIQUE (payroll_run_id, period_year, period_month) — M2: เป้าหมายของ composite FK จาก payroll_adjustments
- TRIGGER `trg_payroll_runs_guard` BEFORE INSERT OR UPDATE OR DELETE FOR EACH ROW → `fn_payroll_runs_guard()`

#### 3.36 `payroll_adjustments` [B]

รายการเพิ่ม/หักรายเดือน ผูกกับรอบเงินเดือนเมื่อนำไปคำนวณ (M2)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `adjustment_id` | BIGINT | NN | ID | PK |  | รหัสรายการ (PK) |
| 2 | `emp_id` | VARCHAR(10) | NN |  | FK→employees.emp_id RESTRICT |  | รหัสพนักงาน |
| 3 | `period_year` | SMALLINT | NN |  | FK(payroll_run_id, period_year, period_month)→payroll_runs(payroll_run_id, period_year, period_month) RESTRICT |  | ปีของงวด (ค.ศ.) |
| 4 | `period_month` | SMALLINT | NN |  | FK(payroll_run_id, period_year, period_month)→payroll_runs(payroll_run_id, period_year, period_month) RESTRICT | period_month BETWEEN 1 AND 12 | เดือนของงวด (1–12) |
| 5 | `adj_type` | VARCHAR(12) | NN |  |  | adj_type IN ('ALLOWANCE','BONUS','COMMISSION','DEDUCTION') | ชนิด: เบี้ยเลี้ยง/โบนัส/คอมมิชชัน/รายการหัก |
| 6 | `amount` | BIGINT | NN |  |  | amount > 0 | จำนวนเงิน (บาทเต็มบาท, ค่าบวกเสมอ ชนิดบอกว่าเพิ่มหรือหัก) |
| 7 | `description` | VARCHAR(200) | NULL |  |  |  | รายละเอียด |
| 8 | `payroll_run_id` | BIGINT | NULL |  | FK(payroll_run_id, period_year, period_month)→payroll_runs(payroll_run_id, period_year, period_month) RESTRICT |  | รอบเงินเดือนที่นำรายการนี้ไปคำนวณ (M2: ต้องงวดเดียวกัน) |
| 9 | `status` | VARCHAR(10) | NN | 'PENDING' |  | status IN ('PENDING','APPLIED','CANCELLED') | PENDING = รอคำนวณ, APPLIED = ใช้ในรอบแล้ว, CANCELLED = ยกเลิก |
| 10 | `created_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่สร้างระเบียน |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `(status = 'APPLIED') = (payroll_run_id IS NOT NULL)`
- FOREIGN KEY (payroll_run_id, period_year, period_month) → `payroll_runs`(payroll_run_id, period_year, period_month) ON DELETE RESTRICT (MATCH SIMPLE: ถ้ามีคอลัมน์ใดเป็น NULL จะไม่ถูกตรวจ)
- INDEX `ix_payroll_adj_emp_period` (emp_id, period_year, period_month)
- TRIGGER `trg_payroll_adjustments_locked_guard` BEFORE INSERT OR UPDATE OR DELETE FOR EACH ROW → `fn_payroll_locked_guard()`

#### 3.37 `payslips` [B]

สลิปเงินเดือน เก็บค่าเป็น snapshot โดยเจตนา ถูกล็อกเมื่อรอบอนุมัติแล้ว

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `payslip_id` | BIGINT | NN | ID | PK |  | รหัสสลิป (PK) |
| 2 | `payroll_run_id` | BIGINT | NN |  | UK(payroll_run_id, emp_id); FK→payroll_runs.payroll_run_id RESTRICT |  | รอบเงินเดือน |
| 3 | `emp_id` | VARCHAR(10) | NN |  | UK(payroll_run_id, emp_id); FK→employees.emp_id RESTRICT |  | รหัสพนักงาน |
| 4 | `base_salary` | BIGINT | NN |  |  | base_salary >= 0 | ฐานเงินเดือนที่ใช้คำนวณ (snapshot) |
| 5 | `ot_pay` | BIGINT | NN | 0 |  | ot_pay >= 0 | ค่าล่วงเวลา |
| 6 | `allowance` | BIGINT | NN | 0 |  | allowance >= 0 | เบี้ยเลี้ยง |
| 7 | `bonus` | BIGINT | NN | 0 |  | bonus >= 0 | โบนัส |
| 8 | `commission` | BIGINT | NN | 0 |  | commission >= 0 | ค่าคอมมิชชัน |
| 9 | `other_deduction` | BIGINT | NN | 0 |  | other_deduction >= 0 | รายการหักอื่น |
| 10 | `social_security` | BIGINT | NN | 0 |  | social_security >= 0 | ประกันสังคม (จำลอง) |
| 11 | `withholding_tax` | BIGINT | NN | 0 |  | withholding_tax >= 0 | ภาษีหัก ณ ที่จ่าย (จำลอง) |
| 12 | `gross_pay` | BIGINT | NN |  |  |  | รายได้รวม (CHECK ต้องเท่ากับผลรวมรายได้) |
| 13 | `net_pay` | BIGINT | NN |  |  |  | รายได้สุทธิ (CHECK ต้องเท่ากับรายได้รวมหักรายการหัก) |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `gross_pay = base_salary + ot_pay + allowance + bonus + commission`
- CHECK `net_pay = gross_pay - social_security - withholding_tax - other_deduction`
- UNIQUE (payroll_run_id, emp_id)
- INDEX `ix_payslips_emp` (emp_id)
- TRIGGER `trg_payslips_locked_guard` BEFORE INSERT OR UPDATE OR DELETE FOR EACH ROW → `fn_payroll_locked_guard()`

### 8) [B] คลังสินค้า

#### 3.38 `suppliers` [B]

ผู้ขาย

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `supplier_id` | BIGINT | NN | ID | PK |  | ผู้ขาย |
| 2 | `supplier_code` | VARCHAR(20) | NN |  | UK |  | รหัสผู้ขาย |
| 3 | `supplier_name` | VARCHAR(200) | NN |  |  |  | ชื่อผู้ขาย (สมมติ) |
| 4 | `tax_id` | VARCHAR(20) | NULL |  |  |  | เลขประจำตัวผู้เสียภาษี (ข้อมูลสมมติ) |
| 5 | `contact_name` | VARCHAR(100) | NULL |  |  |  | ชื่อผู้ติดต่อ (สมมติ) |
| 6 | `phone` | VARCHAR(30) | NULL |  |  |  | เบอร์โทรศัพท์ (ข้อมูลสมมติ) |
| 7 | `email` | VARCHAR(150) | NULL |  |  |  | อีเมล (ข้อมูลสมมติ) |
| 8 | `address` | TEXT | NULL |  |  |  | ที่อยู่ (ข้อมูลสมมติ) |
| 9 | `is_active` | BOOLEAN | NN | TRUE |  |  | เปิดใช้งานอยู่หรือไม่ |
| 10 | `deleted_at` | TIMESTAMPTZ | NULL |  |  |  | Soft delete: วันเวลาที่ซ่อนระเบียน (NULL = ใช้งานอยู่) |

#### 3.39 `item_categories` [B]

หมวดหมู่สินค้า

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `category_id` | INTEGER | NN | ID | PK |  | รหัสหมวด (PK) |
| 2 | `category_name` | VARCHAR(80) | NN |  | UK |  | ชื่อหมวด |

#### 3.40 `units` [B]

หน่วยนับสินค้า

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `unit_id` | INTEGER | NN | ID | PK |  | รหัสหน่วยนับ (PK) |
| 2 | `unit_name` | VARCHAR(20) | NN |  | UK |  | ชื่อหน่วยนับ |

#### 3.41 `inventory_items` [B]

ทะเบียนสินค้า ยอดคงเหลือคำนวณจาก v_stock_balance ไม่เก็บเป็นคอลัมน์

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `item_id` | BIGINT | NN | ID | PK |  | สินค้า |
| 2 | `item_code` | VARCHAR(30) | NN |  | UK |  | รหัสสินค้า |
| 3 | `item_name` | VARCHAR(200) | NN |  |  |  | ชื่อสินค้า |
| 4 | `category_id` | INTEGER | NN |  | FK→item_categories.category_id RESTRICT |  | หมวดสินค้า |
| 5 | `unit_id` | INTEGER | NN |  | FK→units.unit_id RESTRICT |  | หน่วยนับ |
| 6 | `reorder_level` | NUMERIC(12,2) | NN | 0 |  | reorder_level >= 0 | จุดสั่งซื้อ (ใช้แจ้งเตือนสินค้าต่ำกว่ากำหนด) |
| 7 | `unit_cost` | BIGINT | NN | 0 |  | unit_cost >= 0 | ต้นทุนต่อหน่วย (บาทเต็มบาท) |
| 8 | `is_active` | BOOLEAN | NN | TRUE |  |  | เปิดใช้งานอยู่หรือไม่ |
| 9 | `deleted_at` | TIMESTAMPTZ | NULL |  |  |  | Soft delete: วันเวลาที่ซ่อนระเบียน (NULL = ใช้งานอยู่) |

#### 3.42 `warehouses` [B]

คลังสินค้า

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `warehouse_id` | INTEGER | NN | ID | PK |  | คลังสินค้า |
| 2 | `warehouse_code` | VARCHAR(10) | NN |  | UK |  | รหัสคลัง |
| 3 | `warehouse_name` | VARCHAR(100) | NN |  |  |  | ชื่อคลัง |
| 4 | `location` | VARCHAR(200) | NULL |  |  |  | ที่ตั้ง |
| 5 | `manager_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id SET NULL |  | ผู้ดูแลคลัง |
| 6 | `is_active` | BOOLEAN | NN | TRUE |  |  | เปิดใช้งานอยู่หรือไม่ |

#### 3.43 `stock_transactions` [B]

ความเคลื่อนไหวสินค้า append-only แก้ไขด้วยรายการกลับรายการ

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `stock_txn_id` | BIGINT | NN | ID | PK |  | รหัสรายการ (PK) |
| 2 | `item_id` | BIGINT | NN |  | FK→inventory_items.item_id RESTRICT |  | สินค้า |
| 3 | `warehouse_id` | INTEGER | NN |  | FK→warehouses.warehouse_id RESTRICT |  | คลังสินค้า |
| 4 | `txn_type` | VARCHAR(12) | NN |  |  | txn_type IN ('RECEIVE','ISSUE','TRANSFER_IN','TRANSFER_OUT','ADJUST_IN','ADJUST_OUT') | ชนิดความเคลื่อนไหว |
| 5 | `quantity` | NUMERIC(12,2) | NN |  |  | quantity > 0 | ปริมาณ (ค่าบวกเสมอ ชนิดบอกทิศทาง) |
| 6 | `txn_date` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่เคลื่อนไหว |
| 7 | `transfer_group_id` | UUID | NULL |  |  |  | จับคู่รายการ TRANSFER_OUT กับ TRANSFER_IN |
| 8 | `goods_receipt_item_id` | BIGINT | NULL |  | FK→goods_receipt_items.gr_item_id RESTRICT (ALTER) |  | รายการรับสินค้าที่มา (เมื่อ RECEIVE) |
| 9 | `project_id` | VARCHAR(10) | NULL |  | FK→projects.project_id RESTRICT |  | โครงการที่เบิกไปใช้ |
| 10 | `performed_by_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id RESTRICT |  | ผู้ทำรายการ |
| 11 | `note` | VARCHAR(300) | NULL |  |  |  | หมายเหตุ |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- INDEX `ix_stock_item_wh` (item_id, warehouse_id)
- TRIGGER `trg_stock_txn_append_only` BEFORE UPDATE OR DELETE FOR EACH ROW → `fn_block_mutation()`
- TRIGGER `trg_stock_txn_no_truncate` BEFORE TRUNCATE FOR EACH STATEMENT → `fn_block_mutation()`

#### 3.44 `stock_counts` [B]

ใบตรวจนับสินค้า

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `count_id` | BIGINT | NN | ID | PK |  | รหัสใบตรวจนับ (PK) |
| 2 | `count_no` | VARCHAR(20) | NN |  | UK |  | เลขที่ใบตรวจนับ |
| 3 | `warehouse_id` | INTEGER | NN |  | FK→warehouses.warehouse_id RESTRICT |  | คลังสินค้า |
| 4 | `count_date` | DATE | NN |  |  |  | วันที่ตรวจนับ |
| 5 | `status` | VARCHAR(10) | NN | 'OPEN' |  | status IN ('OPEN','CLOSED') | สถานะ |
| 6 | `counted_by_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id SET NULL |  | ผู้ตรวจนับ |

#### 3.45 `stock_count_lines` [B]

รายการตรวจนับแต่ละสินค้า

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `count_line_id` | BIGINT | NN | ID | PK |  | รหัสบรรทัด (PK) |
| 2 | `count_id` | BIGINT | NN |  | UK(count_id, item_id); FK→stock_counts.count_id CASCADE |  | ใบตรวจนับ |
| 3 | `item_id` | BIGINT | NN |  | UK(count_id, item_id); FK→inventory_items.item_id RESTRICT |  | สินค้า |
| 4 | `system_qty` | NUMERIC(12,2) | NN |  |  |  | ยอดในระบบ ณ เวลานับ (snapshot) |
| 5 | `counted_qty` | NUMERIC(12,2) | NN |  |  | counted_qty >= 0 | ยอดที่นับได้จริง |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- UNIQUE (count_id, item_id)

### 9) [B] จัดซื้อ

#### 3.46 `purchase_requisitions` [B]

ใบขอซื้อ (PR)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `pr_id` | BIGINT | NN | ID | PK |  | รหัสใบขอซื้อ (PK) |
| 2 | `pr_no` | VARCHAR(20) | NN |  | UK |  | เลขที่ใบขอซื้อ |
| 3 | `requested_by_emp_id` | VARCHAR(10) | NN |  | FK→employees.emp_id RESTRICT |  | ผู้ขอซื้อ |
| 4 | `dept_id` | INTEGER | NULL |  | FK→departments.dept_id RESTRICT |  | แผนกที่ขอซื้อ |
| 5 | `project_id` | VARCHAR(10) | NULL |  | FK→projects.project_id RESTRICT |  | โครงการที่ใช้ (ถ้ามี) |
| 6 | `request_date` | DATE | NN | CURRENT_DATE |  |  | วันที่ขอซื้อ |
| 7 | `status` | VARCHAR(10) | NN | 'DRAFT' |  | status IN ('DRAFT','PENDING','APPROVED','REJECTED','ORDERED','CANCELLED') | สถานะ |
| 8 | `approval_request_id` | BIGINT | NULL |  | FK→approval_requests.approval_request_id SET NULL |  | คำขออนุมัติที่ผูกกับเอกสารนี้ |
| 9 | `note` | VARCHAR(500) | NULL |  |  |  | หมายเหตุ |

#### 3.47 `purchase_requisition_items` [B]

รายการในใบขอซื้อ

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `pr_item_id` | BIGINT | NN | ID | PK |  | รหัสบรรทัด (PK) |
| 2 | `pr_id` | BIGINT | NN |  | FK→purchase_requisitions.pr_id CASCADE |  | ใบขอซื้อ |
| 3 | `item_id` | BIGINT | NULL |  | FK→inventory_items.item_id RESTRICT |  | สินค้าในทะเบียน (NULL = บริการหรือสินค้านอกทะเบียน) |
| 4 | `description` | VARCHAR(300) | NN |  |  |  | รายละเอียด |
| 5 | `quantity` | NUMERIC(12,2) | NN |  |  | quantity > 0 | ปริมาณ |
| 6 | `est_unit_price` | BIGINT | NN | 0 |  | est_unit_price >= 0 | ราคาประมาณต่อหน่วย (บาทเต็มบาท) |

#### 3.48 `purchase_orders` [B]

ใบสั่งซื้อ (PO)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `po_id` | BIGINT | NN | ID | PK; UK(po_id, supplier_id) |  | รหัสใบสั่งซื้อ (PK) |
| 2 | `po_no` | VARCHAR(20) | NN |  | UK |  | เลขที่ใบสั่งซื้อ |
| 3 | `pr_id` | BIGINT | NULL |  | FK→purchase_requisitions.pr_id RESTRICT |  | ใบขอซื้อต้นทาง |
| 4 | `supplier_id` | BIGINT | NN |  | UK(po_id, supplier_id); FK→suppliers.supplier_id RESTRICT |  | ผู้ขาย |
| 5 | `order_date` | DATE | NN | CURRENT_DATE |  |  | วันที่สั่งซื้อ |
| 6 | `expected_date` | DATE | NULL |  |  |  | วันที่คาดว่าจะได้รับ |
| 7 | `status` | VARCHAR(20) | NN | 'DRAFT' |  | status IN ('DRAFT','APPROVED','SENT','PARTIAL_RECEIVED','RECEIVED','CANCELLED') | สถานะ |
| 8 | `created_by_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id RESTRICT |  | ผู้สร้างใบสั่งซื้อ |
| 9 | `approver_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id RESTRICT |  | ผู้อนุมัติ |
| 10 | `approved_at` | TIMESTAMPTZ | NULL |  |  |  | วันเวลาที่อนุมัติ |
| 11 | `approval_request_id` | BIGINT | NULL |  | FK→approval_requests.approval_request_id SET NULL |  | คำขออนุมัติที่ผูกกับเอกสารนี้ |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `expected_date IS NULL OR expected_date >= order_date`
- UNIQUE (po_id, supplier_id) — M3: เป้าหมายของ composite FK จาก bills
- INDEX `ix_po_supplier_status` (supplier_id, status)

#### 3.49 `purchase_order_items` [B]

รายการในใบสั่งซื้อ

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `po_item_id` | BIGINT | NN | ID | PK |  | รหัสบรรทัด (PK) |
| 2 | `po_id` | BIGINT | NN |  | FK→purchase_orders.po_id CASCADE |  | ใบสั่งซื้อ |
| 3 | `item_id` | BIGINT | NULL |  | FK→inventory_items.item_id RESTRICT |  | สินค้าในทะเบียน (NULL = บริการหรือสินค้านอกทะเบียน) |
| 4 | `description` | VARCHAR(300) | NN |  |  |  | รายละเอียด |
| 5 | `quantity` | NUMERIC(12,2) | NN |  |  | quantity > 0 | ปริมาณ |
| 6 | `unit_price` | BIGINT | NN |  |  | unit_price >= 0 | ราคาต่อหน่วย (บาทเต็มบาท) |

#### 3.50 `goods_receipts` [B]

ใบรับสินค้า

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `gr_id` | BIGINT | NN | ID | PK |  | รหัสใบรับสินค้า (PK) |
| 2 | `gr_no` | VARCHAR(20) | NN |  | UK |  | เลขที่ใบรับสินค้า |
| 3 | `po_id` | BIGINT | NN |  | FK→purchase_orders.po_id RESTRICT |  | ใบสั่งซื้อ |
| 4 | `warehouse_id` | INTEGER | NN |  | FK→warehouses.warehouse_id RESTRICT |  | คลังที่รับเข้า |
| 5 | `received_date` | DATE | NN | CURRENT_DATE |  |  | วันที่รับ |
| 6 | `received_by_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id RESTRICT |  | ผู้รับสินค้า |
| 7 | `note` | VARCHAR(300) | NULL |  |  |  | หมายเหตุ |

#### 3.51 `goods_receipt_items` [B]

รายการรับสินค้าเทียบกับรายการในใบสั่งซื้อ

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `gr_item_id` | BIGINT | NN | ID | PK |  | รหัสบรรทัด (PK) |
| 2 | `gr_id` | BIGINT | NN |  | FK→goods_receipts.gr_id CASCADE |  | ใบรับสินค้า |
| 3 | `po_item_id` | BIGINT | NN |  | FK→purchase_order_items.po_item_id RESTRICT |  | รายการในใบสั่งซื้อที่รับ |
| 4 | `quantity_received` | NUMERIC(12,2) | NN |  |  | quantity_received > 0 | ปริมาณที่รับ |

### 10) [B] งานในโครงการ

#### 3.52 `milestones` [B]

Milestone ของโครงการ

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `milestone_id` | BIGINT | NN | ID | PK |  | รหัส Milestone (PK) |
| 2 | `project_id` | VARCHAR(10) | NN |  | FK→projects.project_id RESTRICT |  | โครงการ |
| 3 | `milestone_name` | VARCHAR(150) | NN |  |  |  | ชื่อ Milestone |
| 4 | `due_date` | DATE | NN |  |  |  | วันครบกำหนด |
| 5 | `completed_date` | DATE | NULL |  |  |  | วันที่เสร็จจริง |
| 6 | `status` | VARCHAR(10) | NN | 'PENDING' |  | status IN ('PENDING','DONE','LATE') | สถานะ Milestone |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- INDEX `ix_milestones_project` (project_id)

#### 3.53 `tasks` [B]

งานในโครงการ ใช้กับ Kanban (status) และ Gantt (start_date/due_date)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `task_id` | BIGINT | NN | ID | PK |  | รหัสงาน (PK) |
| 2 | `project_id` | VARCHAR(10) | NN |  | FK→projects.project_id RESTRICT |  | โครงการ |
| 3 | `milestone_id` | BIGINT | NULL |  | FK→milestones.milestone_id SET NULL |  | Milestone ที่งานนี้สังกัด |
| 4 | `title` | VARCHAR(200) | NN |  |  |  | ชื่องาน |
| 5 | `description` | TEXT | NULL |  |  |  | รายละเอียด |
| 6 | `assignee_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id SET NULL |  | ผู้รับผิดชอบงาน |
| 7 | `status` | VARCHAR(12) | NN | 'TODO' |  | status IN ('TODO','IN_PROGRESS','REVIEW','DONE') | คอลัมน์ Kanban |
| 8 | `priority` | VARCHAR(8) | NN | 'MEDIUM' |  | priority IN ('LOW','MEDIUM','HIGH','URGENT') | ความสำคัญ |
| 9 | `start_date` | DATE | NULL |  |  |  | วันเริ่ม (Gantt) |
| 10 | `due_date` | DATE | NULL |  |  |  | วันครบกำหนด (Gantt) |
| 11 | `progress_pct` | SMALLINT | NN | 0 |  | progress_pct BETWEEN 0 AND 100 | ความคืบหน้า (%) |
| 12 | `sort_order` | INTEGER | NN | 0 |  |  | ลำดับการแสดงผลในคอลัมน์ Kanban |
| 13 | `created_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่สร้างระเบียน |
| 14 | `deleted_at` | TIMESTAMPTZ | NULL |  |  |  | Soft delete: วันเวลาที่ซ่อนระเบียน (NULL = ใช้งานอยู่) |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `due_date IS NULL OR start_date IS NULL OR due_date >= start_date`
- INDEX `ix_tasks_project_status` (project_id, status) WHERE deleted_at IS NULL
- INDEX `ix_tasks_assignee` (assignee_emp_id)

#### 3.54 `time_entries` [B]

บันทึกเวลาทำงาน (Service ตรวจว่าผู้บันทึกเป็นสมาชิกโครงการที่ยังเปิดอยู่)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `time_entry_id` | BIGINT | NN | ID | PK |  | รหัสรายการ (PK) |
| 2 | `emp_id` | VARCHAR(10) | NN |  | FK→employees.emp_id RESTRICT |  | รหัสพนักงาน |
| 3 | `project_id` | VARCHAR(10) | NN |  | FK→projects.project_id RESTRICT |  | โครงการ |
| 4 | `task_id` | BIGINT | NULL |  | FK→tasks.task_id SET NULL |  | งานที่ทำ (ถ้ามี) |
| 5 | `work_date` | DATE | NN |  |  |  | วันที่ทำงาน |
| 6 | `hours` | NUMERIC(4,2) | NN |  |  | hours > 0 AND hours <= 24 | จำนวนชั่วโมง (มากกว่า 0 ไม่เกิน 24) |
| 7 | `description` | VARCHAR(300) | NULL |  |  |  | รายละเอียด |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- INDEX `ix_time_emp_date` (emp_id, work_date)
- INDEX `ix_time_project` (project_id)

### 11) [B] CRM และงานขาย

#### 3.55 `customer_contacts` [B]

ผู้ติดต่อของลูกค้า

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `contact_id` | BIGINT | NN | ID | PK |  | รหัสผู้ติดต่อ (PK) |
| 2 | `customer_id` | BIGINT | NN |  | FK→customers.customer_id RESTRICT |  | ลูกค้า |
| 3 | `full_name` | VARCHAR(150) | NN |  |  |  | ชื่อ-นามสกุล (ข้อมูลสมมติ) |
| 4 | `job_title` | VARCHAR(100) | NULL |  |  |  | ตำแหน่งงาน |
| 5 | `email` | VARCHAR(150) | NULL |  |  |  | อีเมล (ข้อมูลสมมติ) |
| 6 | `phone` | VARCHAR(30) | NULL |  |  |  | เบอร์โทรศัพท์ (ข้อมูลสมมติ) |
| 7 | `is_primary` | BOOLEAN | NN | FALSE |  |  | เป็นผู้ติดต่อหลัก |
| 8 | `deleted_at` | TIMESTAMPTZ | NULL |  |  |  | Soft delete (H3: ลบลูกค้าไม่ลบผู้ติดต่อตามไปแล้ว) |

#### 3.56 `leads` [B]

Lead หรือลูกค้าเป้าหมาย

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `lead_id` | BIGINT | NN | ID | PK |  | รหัส Lead (PK) |
| 2 | `company_name` | VARCHAR(200) | NN |  |  |  | ชื่อบริษัทเป้าหมาย (สมมติ) |
| 3 | `contact_name` | VARCHAR(150) | NULL |  |  |  | ชื่อผู้ติดต่อ (สมมติ) |
| 4 | `email` | VARCHAR(150) | NULL |  |  |  | อีเมล (ข้อมูลสมมติ) |
| 5 | `phone` | VARCHAR(30) | NULL |  |  |  | เบอร์โทรศัพท์ (ข้อมูลสมมติ) |
| 6 | `source` | VARCHAR(50) | NULL |  |  |  | แหล่งที่มา |
| 7 | `status` | VARCHAR(12) | NN | 'NEW' |  | status IN ('NEW','CONTACTED','QUALIFIED','LOST','CONVERTED') | สถานะ Lead |
| 8 | `owner_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id SET NULL |  | พนักงานขายที่ดูแล |
| 9 | `converted_customer_id` | BIGINT | NULL |  | FK→customers.customer_id SET NULL |  | ลูกค้าที่แปลงมาจาก Lead นี้ |
| 10 | `created_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่สร้างระเบียน |

#### 3.57 `opportunities` [B]

Opportunity และ Sales Pipeline

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `opportunity_id` | BIGINT | NN | ID | PK |  | รหัส Opportunity (PK) |
| 2 | `customer_id` | BIGINT | NN |  | FK→customers.customer_id RESTRICT |  | ลูกค้า |
| 3 | `lead_id` | BIGINT | NULL |  | FK→leads.lead_id SET NULL |  | Lead ต้นทาง |
| 4 | `title` | VARCHAR(200) | NN |  |  |  | ชื่อโอกาสการขาย |
| 5 | `stage` | VARCHAR(15) | NN | 'PROSPECT' |  | stage IN ('PROSPECT','QUALIFICATION','PROPOSAL','NEGOTIATION','WON','LOST') | ขั้นใน Sales Pipeline |
| 6 | `expected_value` | BIGINT | NN | 0 |  | expected_value >= 0 | มูลค่าที่คาด (บาทเต็มบาท) |
| 7 | `probability_pct` | SMALLINT | NN | 10 |  | probability_pct BETWEEN 0 AND 100 | โอกาสปิดการขาย (%) |
| 8 | `expected_close_date` | DATE | NULL |  |  |  | วันที่คาดว่าจะปิดการขาย |
| 9 | `owner_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id SET NULL |  | พนักงานขายที่ดูแล |
| 10 | `project_id` | VARCHAR(10) | NULL |  | FK→projects.project_id SET NULL |  | โครงการที่เปิดเมื่อชนะ |
| 11 | `created_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่สร้างระเบียน |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- INDEX `ix_opps_stage` (stage)

#### 3.58 `services_catalog` [B]

รายการสินค้าและบริการที่บริษัทขาย

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `service_id` | INTEGER | NN | ID | PK |  | รหัสบริการ (PK) |
| 2 | `service_code` | VARCHAR(20) | NN |  | UK |  | รหัสบริการ |
| 3 | `service_name` | VARCHAR(200) | NN |  |  |  | ชื่อบริการ/สินค้า |
| 4 | `unit_name` | VARCHAR(30) | NN | 'งาน' |  |  | หน่วยขาย |
| 5 | `unit_price` | BIGINT | NN |  |  | unit_price >= 0 | ราคาต่อหน่วย (บาทเต็มบาท) |
| 6 | `is_active` | BOOLEAN | NN | TRUE |  |  | เปิดใช้งานอยู่หรือไม่ |

#### 3.59 `quotations` [B]

ใบเสนอราคา

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `quotation_id` | BIGINT | NN | ID | PK |  | รหัสใบเสนอราคา (PK) |
| 2 | `quotation_no` | VARCHAR(20) | NN |  | UK |  | เลขที่ใบเสนอราคา |
| 3 | `opportunity_id` | BIGINT | NULL |  | FK→opportunities.opportunity_id SET NULL |  | Opportunity ต้นทาง |
| 4 | `customer_id` | BIGINT | NN |  | FK→customers.customer_id RESTRICT |  | ลูกค้า |
| 5 | `issue_date` | DATE | NN | CURRENT_DATE |  |  | วันที่ออก |
| 6 | `valid_until` | DATE | NULL |  |  |  | ยืนราคาถึงวันที่ |
| 7 | `status` | VARCHAR(10) | NN | 'DRAFT' |  | status IN ('DRAFT','SENT','ACCEPTED','REJECTED','EXPIRED') | สถานะ |
| 8 | `created_by_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id SET NULL |  | ผู้จัดทำ |
| 9 | `approval_request_id` | BIGINT | NULL |  | FK→approval_requests.approval_request_id SET NULL |  | คำขออนุมัติที่ผูกกับเอกสารนี้ |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `valid_until IS NULL OR valid_until >= issue_date`

#### 3.60 `quotation_items` [B]

รายการในใบเสนอราคา

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `quotation_item_id` | BIGINT | NN | ID | PK |  | รหัสบรรทัด (PK) |
| 2 | `quotation_id` | BIGINT | NN |  | FK→quotations.quotation_id CASCADE |  | ใบเสนอราคา |
| 3 | `service_id` | INTEGER | NULL |  | FK→services_catalog.service_id RESTRICT |  | บริการจากแคตตาล็อก (ถ้ามี) |
| 4 | `description` | VARCHAR(300) | NN |  |  |  | รายละเอียด |
| 5 | `quantity` | NUMERIC(10,2) | NN |  |  | quantity > 0 | ปริมาณ |
| 6 | `unit_price` | BIGINT | NN |  |  | unit_price >= 0 | ราคาต่อหน่วย (บาทเต็มบาท) |

#### 3.61 `contracts` [B]

สัญญาจ้าง

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `contract_id` | BIGINT | NN | ID | PK |  | รหัสสัญญา (PK) |
| 2 | `contract_no` | VARCHAR(20) | NN |  | UK |  | เลขที่สัญญา |
| 3 | `customer_id` | BIGINT | NN |  | FK→customers.customer_id RESTRICT |  | ลูกค้า |
| 4 | `project_id` | VARCHAR(10) | NULL |  | FK→projects.project_id RESTRICT |  | โครงการ |
| 5 | `quotation_id` | BIGINT | NULL |  | FK→quotations.quotation_id SET NULL |  | ใบเสนอราคาต้นทาง |
| 6 | `start_date` | DATE | NN |  |  |  | วันเริ่มต้น |
| 7 | `end_date` | DATE | NULL |  |  |  | วันสิ้นสุด |
| 8 | `contract_value` | BIGINT | NN |  |  | contract_value >= 0 | มูลค่าสัญญา (บาทเต็มบาท) |
| 9 | `status` | VARCHAR(10) | NN | 'ACTIVE' |  | status IN ('DRAFT','ACTIVE','COMPLETED','TERMINATED') | สถานะ |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `end_date IS NULL OR end_date >= start_date`

#### 3.62 `interaction_logs` [B]

ประวัติการติดต่อกับลูกค้า

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `interaction_id` | BIGINT | NN | ID | PK |  | รหัสรายการ (PK) |
| 2 | `customer_id` | BIGINT | NN |  | FK→customers.customer_id RESTRICT |  | ลูกค้า |
| 3 | `contact_id` | BIGINT | NULL |  | FK→customer_contacts.contact_id SET NULL |  | ผู้ติดต่อฝั่งลูกค้า |
| 4 | `emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id SET NULL |  | พนักงานที่ติดต่อ |
| 5 | `interaction_type` | VARCHAR(10) | NN |  |  | interaction_type IN ('CALL','EMAIL','MEETING','NOTE') | ช่องทางการติดต่อ |
| 6 | `subject` | VARCHAR(200) | NN |  |  |  | เรื่อง |
| 7 | `detail` | TEXT | NULL |  |  |  | รายละเอียด |
| 8 | `interacted_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่ติดต่อ |

### 12) [B] บัญชีและการเงิน

#### 3.63 `accounts` [B]

ผังบัญชี (มีลำดับชั้นผ่าน parent_account_id)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `account_id` | INTEGER | NN | ID | PK |  | บัญชีในผังบัญชี |
| 2 | `account_code` | VARCHAR(10) | NN |  | UK |  | รหัสบัญชี |
| 3 | `account_name` | VARCHAR(150) | NN |  |  |  | ชื่อบัญชี |
| 4 | `account_type` | VARCHAR(10) | NN |  |  | account_type IN ('ASSET','LIABILITY','EQUITY','REVENUE','EXPENSE') | หมวดบัญชี |
| 5 | `parent_account_id` | INTEGER | NULL |  | FK→accounts.account_id RESTRICT |  | บัญชีแม่ |
| 6 | `is_postable` | BOOLEAN | NN | TRUE |  |  | ลงรายการได้ (FALSE = บัญชีคุม ลงรายการไม่ได้: L7) |
| 7 | `is_active` | BOOLEAN | NN | TRUE |  |  | เปิดใช้งานอยู่หรือไม่ |

#### 3.64 `journal_entries` [B]

หัวรายการสมุดรายวัน กติกา DRAFT→POSTED และ Reversal บังคับด้วย trigger

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `journal_entry_id` | BIGINT | NN | ID | PK |  | รหัสรายการ (PK) |
| 2 | `entry_no` | VARCHAR(20) | NN |  | UK |  | เลขที่สมุดรายวัน |
| 3 | `entry_date` | DATE | NN |  |  |  | วันที่รายการ (ต้องอยู่ในปีงบประมาณที่เปิดตอน POST: L7) |
| 4 | `description` | VARCHAR(300) | NN |  |  |  | คำอธิบายรายการ |
| 5 | `source_type` | VARCHAR(20) | NN | 'MANUAL' |  | source_type IN ('MANUAL','INVOICE','RECEIPT','EXPENSE','PAYMENT_VOUCHER','PAYROLL','PURCHASE','GOODS_RECEIPT','REVERSAL') | ที่มาของรายการ |
| 6 | `source_id` | VARCHAR(40) | NULL |  |  |  | รหัสเอกสารต้นทาง (polymorphic) |
| 7 | `status` | VARCHAR(10) | NN | 'DRAFT' |  | status IN ('DRAFT','POSTED') | DRAFT หรือ POSTED |
| 8 | `reverses_entry_id` | BIGINT | NULL |  | FK→journal_entries.journal_entry_id RESTRICT |  | รายการเดิมที่ถูกกลับบัญชี (เฉพาะ source_type = REVERSAL) |
| 9 | `created_by_user_id` | BIGINT | NULL |  | FK→users.user_id RESTRICT |  | ผู้สร้าง |
| 10 | `posted_at` | TIMESTAMPTZ | NULL |  |  |  | วันเวลาที่ POST (trigger ตั้งให้) |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `(status = 'POSTED') = (posted_at IS NOT NULL)`
- CHECK `reverses_entry_id IS NULL OR reverses_entry_id <> journal_entry_id`
- CHECK `(reverses_entry_id IS NOT NULL) = (source_type = 'REVERSAL')`
- UNIQUE INDEX `uq_journal_one_reversal` (reverses_entry_id) WHERE reverses_entry_id IS NOT NULL
- INDEX `ix_jentries_date` (entry_date)
- TRIGGER `trg_journal_entries_guard` BEFORE INSERT OR UPDATE OR DELETE FOR EACH ROW → `fn_journal_entries_guard()`
- TRIGGER `trg_journal_entries_no_truncate` BEFORE TRUNCATE FOR EACH STATEMENT → `fn_block_mutation()`

#### 3.65 `journal_lines` [B]

บรรทัดเดบิต/เครดิต ใช้เป็นบัญชีแยกประเภท

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `journal_line_id` | BIGINT | NN | ID | PK |  | รหัสบรรทัด (PK) |
| 2 | `journal_entry_id` | BIGINT | NN |  | FK→journal_entries.journal_entry_id RESTRICT |  | สมุดรายวัน |
| 3 | `account_id` | INTEGER | NN |  | FK→accounts.account_id RESTRICT |  | บัญชีในผังบัญชี |
| 4 | `debit` | BIGINT | NN | 0 |  | debit >= 0 | เดบิต (บาทเต็มบาท) |
| 5 | `credit` | BIGINT | NN | 0 |  | credit >= 0 | เครดิต (บาทเต็มบาท) |
| 6 | `project_id` | VARCHAR(10) | NULL |  | FK→projects.project_id RESTRICT |  | โครงการ (ต้นทุนแยกโครงการ) |
| 7 | `description` | VARCHAR(300) | NULL |  |  |  | คำอธิบายบรรทัด |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `(debit > 0) <> (credit > 0)` — แต่ละบรรทัดเป็นเดบิตหรือเครดิตอย่างใดอย่างหนึ่ง
- INDEX `ix_jlines_entry` (journal_entry_id)
- INDEX `ix_jlines_account` (account_id)
- TRIGGER `trg_journal_lines_guard` BEFORE INSERT OR UPDATE OR DELETE FOR EACH ROW → `fn_journal_lines_guard()`
- TRIGGER `trg_journal_lines_no_truncate` BEFORE TRUNCATE FOR EACH STATEMENT → `fn_block_mutation()`

#### 3.66 `invoices` [B]

ใบแจ้งหนี้ (ลูกหนี้) ยอดคงค้างดูจาก v_ar_balance

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `invoice_id` | BIGINT | NN | ID | PK; UK(invoice_id, customer_id) |  | รหัสใบแจ้งหนี้ (PK) |
| 2 | `invoice_no` | VARCHAR(20) | NN |  | UK |  | เลขที่ใบแจ้งหนี้ |
| 3 | `customer_id` | BIGINT | NN |  | UK(invoice_id, customer_id); FK→customers.customer_id RESTRICT |  | ลูกค้า |
| 4 | `project_id` | VARCHAR(10) | NULL |  | FK→projects.project_id RESTRICT |  | โครงการ |
| 5 | `contract_id` | BIGINT | NULL |  | FK→contracts.contract_id RESTRICT |  | สัญญา |
| 6 | `milestone_id` | BIGINT | NULL |  | FK→milestones.milestone_id SET NULL |  | Milestone ที่เรียกเก็บ |
| 7 | `issue_date` | DATE | NN |  |  |  | วันที่ออก |
| 8 | `due_date` | DATE | NN |  |  |  | วันครบกำหนด |
| 9 | `description` | VARCHAR(300) | NULL |  |  |  | รายละเอียดการเรียกเก็บ |
| 10 | `subtotal` | BIGINT | NN |  |  | subtotal >= 0 | ยอดก่อน VAT (บาทเต็มบาท) |
| 11 | `vat_amount` | BIGINT | NN | 0 |  | vat_amount >= 0 | VAT (บาทเต็มบาท) |
| 12 | `total_amount` | BIGINT | NN |  |  |  | ยอดรวม (CHECK = subtotal + vat_amount) |
| 13 | `status` | VARCHAR(10) | NN | 'DRAFT' |  | status IN ('DRAFT','ISSUED','PARTIAL','PAID','OVERDUE','CANCELLED') | สถานะ |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `total_amount = subtotal + vat_amount`
- CHECK `due_date >= issue_date`
- UNIQUE (invoice_id, customer_id) — M3: เป้าหมายของ composite FK จาก receipts
- INDEX `ix_invoices_customer` (customer_id, status)
- INDEX `ix_invoices_project` (project_id)

#### 3.67 `receipts` [B]

ใบเสร็จรับเงิน

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `receipt_id` | BIGINT | NN | ID | PK |  | รหัสใบเสร็จ (PK) |
| 2 | `receipt_no` | VARCHAR(20) | NN |  | UK |  | เลขที่ใบเสร็จ |
| 3 | `invoice_id` | BIGINT | NULL |  | FK(invoice_id, customer_id)→invoices(invoice_id, customer_id) RESTRICT |  | ใบแจ้งหนี้ที่รับชำระ (NULL = ไม่อ้างใบแจ้งหนี้) |
| 4 | `customer_id` | BIGINT | NN |  | FK→customers.customer_id RESTRICT; FK(invoice_id, customer_id)→invoices(invoice_id, customer_id) RESTRICT |  | ลูกค้า (M3: ต้องตรงกับลูกค้าของใบแจ้งหนี้) |
| 5 | `received_date` | DATE | NN |  |  |  | วันที่รับเงิน |
| 6 | `amount` | BIGINT | NN |  |  | amount > 0 | จำนวนเงิน (บาทเต็มบาท) |
| 7 | `method` | VARCHAR(10) | NN |  |  | method IN ('CASH','TRANSFER','CHEQUE') | วิธีชำระเงิน |
| 8 | `reference_no` | VARCHAR(40) | NULL |  |  |  | เลขอ้างอิงการโอน/เช็ค |
| 9 | `note` | VARCHAR(300) | NULL |  |  |  | หมายเหตุ |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- FOREIGN KEY (invoice_id, customer_id) → `invoices`(invoice_id, customer_id) ON DELETE RESTRICT (MATCH SIMPLE: ถ้ามีคอลัมน์ใดเป็น NULL จะไม่ถูกตรวจ)
- INDEX `ix_receipts_invoice` (invoice_id)

#### 3.68 `bills` [B]

เจ้าหนี้ (ใบแจ้งหนี้จากผู้ขาย) ยอดคงค้างดูจาก v_ap_balance

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `bill_id` | BIGINT | NN | ID | PK; UK(bill_id, supplier_id) |  | รหัสเจ้าหนี้ (PK) |
| 2 | `bill_no` | VARCHAR(20) | NN |  | UK |  | เลขที่ใบแจ้งหนี้จากผู้ขาย |
| 3 | `supplier_id` | BIGINT | NN |  | UK(bill_id, supplier_id); FK→suppliers.supplier_id RESTRICT; FK(po_id, supplier_id)→purchase_orders(po_id, supplier_id) RESTRICT |  | ผู้ขาย |
| 4 | `po_id` | BIGINT | NULL |  | FK(po_id, supplier_id)→purchase_orders(po_id, supplier_id) RESTRICT |  | ใบสั่งซื้อ (M3: ผู้ขายต้องตรงกับ PO; NULL = ไม่มี PO) |
| 5 | `bill_date` | DATE | NN |  |  |  | วันที่ใบแจ้งหนี้ |
| 6 | `due_date` | DATE | NN |  |  |  | วันครบกำหนด |
| 7 | `amount` | BIGINT | NN |  |  | amount > 0 | จำนวนเงิน (บาทเต็มบาท) |
| 8 | `status` | VARCHAR(10) | NN | 'OPEN' |  | status IN ('OPEN','PARTIAL','PAID','CANCELLED') | สถานะ |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `due_date >= bill_date`
- UNIQUE (bill_id, supplier_id) — M3: เป้าหมายของ composite FK จาก payment_vouchers
- FOREIGN KEY (po_id, supplier_id) → `purchase_orders`(po_id, supplier_id) ON DELETE RESTRICT (MATCH SIMPLE: ถ้ามีคอลัมน์ใดเป็น NULL จะไม่ถูกตรวจ)

#### 3.69 `payment_vouchers` [B]

ใบสำคัญจ่าย

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `voucher_id` | BIGINT | NN | ID | PK |  | รหัสใบสำคัญจ่าย (PK) |
| 2 | `voucher_no` | VARCHAR(20) | NN |  | UK |  | เลขที่ใบสำคัญจ่าย |
| 3 | `bill_id` | BIGINT | NULL |  | FK(bill_id, supplier_id)→bills(bill_id, supplier_id) RESTRICT |  | เจ้าหนี้ที่จ่าย (M3: ผู้ขายต้องตรงกัน; NULL = ไม่อ้างเจ้าหนี้) |
| 4 | `supplier_id` | BIGINT | NN |  | FK→suppliers.supplier_id RESTRICT; FK(bill_id, supplier_id)→bills(bill_id, supplier_id) RESTRICT |  | ผู้ขาย |
| 5 | `pay_date` | DATE | NN |  |  |  | วันที่จ่าย |
| 6 | `amount` | BIGINT | NN |  |  | amount > 0 | จำนวนเงิน (บาทเต็มบาท) |
| 7 | `method` | VARCHAR(10) | NN |  |  | method IN ('CASH','TRANSFER','CHEQUE') | วิธีชำระเงิน |
| 8 | `approval_request_id` | BIGINT | NULL |  | FK→approval_requests.approval_request_id SET NULL |  | คำขออนุมัติที่ผูกกับเอกสารนี้ |
| 9 | `note` | VARCHAR(300) | NULL |  |  |  | หมายเหตุ |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- FOREIGN KEY (bill_id, supplier_id) → `bills`(bill_id, supplier_id) ON DELETE RESTRICT (MATCH SIMPLE: ถ้ามีคอลัมน์ใดเป็น NULL จะไม่ถูกตรวจ)

#### 3.70 `expenses` [B]

ค่าใช้จ่าย แยกตามโครงการได้

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `expense_id` | BIGINT | NN | ID | PK |  | รหัสค่าใช้จ่าย (PK) |
| 2 | `expense_no` | VARCHAR(20) | NN |  | UK |  | เลขที่ค่าใช้จ่าย |
| 3 | `expense_date` | DATE | NN |  |  |  | วันที่เกิดค่าใช้จ่าย |
| 4 | `category` | VARCHAR(40) | NN |  |  |  | หมวดค่าใช้จ่าย |
| 5 | `amount` | BIGINT | NN |  |  | amount > 0 | จำนวนเงิน (บาทเต็มบาท) |
| 6 | `description` | VARCHAR(300) | NULL |  |  |  | รายละเอียด |
| 7 | `project_id` | VARCHAR(10) | NULL |  | FK→projects.project_id RESTRICT |  | โครงการ |
| 8 | `claimed_by_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id RESTRICT |  | ผู้เบิก |
| 9 | `account_id` | INTEGER | NULL |  | FK→accounts.account_id RESTRICT |  | บัญชีค่าใช้จ่าย |
| 10 | `status` | VARCHAR(10) | NN | 'DRAFT' |  | status IN ('DRAFT','SUBMITTED','APPROVED','REJECTED','PAID') | สถานะ |
| 11 | `approval_request_id` | BIGINT | NULL |  | FK→approval_requests.approval_request_id SET NULL |  | คำขออนุมัติที่ผูกกับเอกสารนี้ |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- INDEX `ix_expenses_project` (project_id)

### 13) [B] ทรัพย์สิน

#### 3.71 `asset_categories` [B]

หมวดทรัพย์สิน

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `asset_category_id` | INTEGER | NN | ID | PK |  | รหัสหมวด (PK) |
| 2 | `category_name` | VARCHAR(80) | NN |  | UK |  | ชื่อหมวด |
| 3 | `default_useful_life_years` | SMALLINT | NN | 5 |  | default_useful_life_years > 0 | อายุการใช้งานตั้งต้น (ปี) |

#### 3.72 `assets` [B]

ทะเบียนทรัพย์สิน ค่าเสื่อมราคาคำนวณที่ Service (เส้นตรง) ไม่เก็บซ้ำ

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `asset_id` | BIGINT | NN | ID | PK |  | รหัสทรัพย์สิน (PK) |
| 2 | `asset_code` | VARCHAR(20) | NN |  | UK |  | รหัสทรัพย์สิน |
| 3 | `asset_name` | VARCHAR(200) | NN |  |  |  | ชื่อทรัพย์สิน |
| 4 | `asset_category_id` | INTEGER | NN |  | FK→asset_categories.asset_category_id RESTRICT |  | ประเภททรัพย์สิน |
| 5 | `purchase_price` | BIGINT | NN |  |  | purchase_price > 0 | ราคาซื้อ (บาทเต็มบาท) |
| 6 | `purchase_date` | DATE | NN |  |  |  | วันที่ซื้อ |
| 7 | `salvage_value` | BIGINT | NN | 0 |  | salvage_value >= 0 | มูลค่าซาก (บาทเต็มบาท) |
| 8 | `useful_life_years` | SMALLINT | NN |  |  | useful_life_years > 0 | อายุการใช้งาน (ปี) |
| 9 | `depreciation_method` | VARCHAR(15) | NN | 'STRAIGHT_LINE' |  | depreciation_method IN ('STRAIGHT_LINE') | วิธีคิดค่าเสื่อม (เส้นตรง) |
| 10 | `custodian_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id SET NULL |  | ผู้รับผิดชอบ |
| 11 | `dept_id` | INTEGER | NULL |  | FK→departments.dept_id RESTRICT |  | แผนกที่ใช้งาน |
| 12 | `supplier_id` | BIGINT | NULL |  | FK→suppliers.supplier_id SET NULL |  | ผู้ขายที่ซื้อมา |
| 13 | `status` | VARCHAR(15) | NN | 'IN_USE' |  | status IN ('IN_USE','IN_STORAGE','UNDER_REPAIR','DISPOSED') | สถานะทรัพย์สิน |
| 14 | `deleted_at` | TIMESTAMPTZ | NULL |  |  |  | Soft delete: วันเวลาที่ซ่อนระเบียน (NULL = ใช้งานอยู่) |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `salvage_value <= purchase_price`

#### 3.73 `asset_maintenance` [B]

ประวัติการซ่อมบำรุงทรัพย์สิน

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `maintenance_id` | BIGINT | NN | ID | PK |  | รหัสรายการ (PK) |
| 2 | `asset_id` | BIGINT | NN |  | FK→assets.asset_id RESTRICT |  | ทรัพย์สิน |
| 3 | `maintenance_date` | DATE | NN |  |  |  | วันที่ซ่อมบำรุง |
| 4 | `description` | VARCHAR(300) | NN |  |  |  | รายละเอียดการซ่อม |
| 5 | `cost` | BIGINT | NN | 0 |  | cost >= 0 | ค่าใช้จ่าย (บาทเต็มบาท) |
| 6 | `performed_by` | VARCHAR(100) | NULL |  |  |  | ผู้ซ่อม (ข้อความ) |
| 7 | `next_due_date` | DATE | NULL |  |  |  | กำหนดซ่อมบำรุงครั้งถัดไป |

#### 3.74 `asset_transfers` [B]

ประวัติการโอนย้ายทรัพย์สินระหว่างผู้รับผิดชอบหรือแผนก

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `transfer_id` | BIGINT | NN | ID | PK |  | รหัสรายการ (PK) |
| 2 | `asset_id` | BIGINT | NN |  | FK→assets.asset_id RESTRICT |  | ทรัพย์สิน |
| 3 | `from_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id SET NULL |  | ผู้รับผิดชอบเดิม |
| 4 | `to_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id SET NULL |  | ผู้รับผิดชอบใหม่ |
| 5 | `from_dept_id` | INTEGER | NULL |  | FK→departments.dept_id SET NULL |  | แผนกเดิม |
| 6 | `to_dept_id` | INTEGER | NULL |  | FK→departments.dept_id SET NULL |  | แผนกใหม่ |
| 7 | `transfer_date` | DATE | NN |  |  |  | วันที่โอนย้าย |
| 8 | `reason` | VARCHAR(300) | NULL |  |  |  | เหตุผล |

### 14) [B] เอกสาร / Helpdesk / แจ้งเตือน

#### 3.75 `document_categories` [B]

หมวดเอกสาร

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `category_id` | INTEGER | NN | ID | PK |  | รหัสหมวด (PK) |
| 2 | `category_name` | VARCHAR(80) | NN |  | UK |  | ชื่อหมวด |

#### 3.76 `documents` [B]

เอกสาร (Soft delete)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `document_id` | BIGINT | NN | ID | PK |  | รหัสเอกสาร (PK) |
| 2 | `document_no` | VARCHAR(25) | NN |  | UK |  | เลขที่เอกสาร |
| 3 | `title` | VARCHAR(250) | NN |  |  |  | ชื่อเอกสาร |
| 4 | `category_id` | INTEGER | NN |  | FK→document_categories.category_id RESTRICT |  | หมวดเอกสาร |
| 5 | `project_id` | VARCHAR(10) | NULL |  | FK→projects.project_id SET NULL |  | โครงการ |
| 6 | `created_by_emp_id` | VARCHAR(10) | NN |  | FK→employees.emp_id RESTRICT |  | ผู้สร้างเอกสาร |
| 7 | `description` | TEXT | NULL |  |  |  | รายละเอียด |
| 8 | `status` | VARCHAR(10) | NN | 'DRAFT' |  | status IN ('DRAFT','PENDING','APPROVED','REJECTED','RETURNED','ARCHIVED') | สถานะเอกสาร |
| 9 | `approval_request_id` | BIGINT | NULL |  | FK→approval_requests.approval_request_id SET NULL |  | คำขออนุมัติที่ผูกกับเอกสารนี้ |
| 10 | `created_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่สร้างระเบียน |
| 11 | `deleted_at` | TIMESTAMPTZ | NULL |  |  |  | Soft delete: วันเวลาที่ซ่อนระเบียน (NULL = ใช้งานอยู่) |

#### 3.77 `document_versions` [B]

เวอร์ชันและไฟล์แนบของเอกสาร Service จำกัดชนิดไฟล์

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `version_id` | BIGINT | NN | ID | PK |  | รหัสเวอร์ชัน (PK) |
| 2 | `document_id` | BIGINT | NN |  | UK(document_id, version_no); FK→documents.document_id RESTRICT |  | เอกสาร |
| 3 | `version_no` | INTEGER | NN |  | UK(document_id, version_no) | version_no >= 1 | เลขเวอร์ชัน |
| 4 | `file_name` | VARCHAR(255) | NN |  |  |  | ชื่อไฟล์ต้นฉบับ |
| 5 | `stored_path` | VARCHAR(400) | NN |  |  |  | พาธไฟล์ที่เก็บบนเซิร์ฟเวอร์ |
| 6 | `mime_type` | VARCHAR(100) | NN |  |  |  | ชนิดไฟล์ (Service จำกัดชนิดที่อนุญาต) |
| 7 | `file_size_bytes` | BIGINT | NN |  |  | file_size_bytes BETWEEN 1 AND 10485760 | ขนาดไฟล์ 1 B – 10 MB |
| 8 | `uploaded_by_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id SET NULL |  | ผู้อัปโหลด |
| 9 | `uploaded_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่อัปโหลด |
| 10 | `change_note` | VARCHAR(300) | NULL |  |  |  | สิ่งที่เปลี่ยนในเวอร์ชันนี้ |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- UNIQUE (document_id, version_no)

#### 3.78 `support_tickets` [B]

Ticket ของ Helpdesk ทั้งจากภายในและจากลูกค้า (Soft delete)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `ticket_id` | BIGINT | NN | ID | PK |  | รหัส Ticket (PK) |
| 2 | `ticket_no` | VARCHAR(20) | NN |  | UK |  | เลขที่ Ticket |
| 3 | `reporter_user_id` | BIGINT | NN |  | FK→users.user_id RESTRICT |  | ผู้แจ้งปัญหา |
| 4 | `customer_id` | BIGINT | NULL |  | FK→customers.customer_id RESTRICT |  | ลูกค้า (เมื่อเป็น Ticket จากลูกค้า) |
| 5 | `project_id` | VARCHAR(10) | NULL |  | FK→projects.project_id SET NULL |  | โครงการ |
| 6 | `ticket_type` | VARCHAR(20) | NN | 'INCIDENT' |  | ticket_type IN ('INCIDENT','REQUEST','CUSTOMER_REQUEST','QUESTION') | ชนิด Ticket |
| 7 | `category` | VARCHAR(30) | NN | 'OTHER' |  | category IN ('HARDWARE','SOFTWARE','NETWORK','ACCOUNT','OTHER') | ประเภทปัญหา |
| 8 | `subject` | VARCHAR(250) | NN |  |  |  | หัวข้อปัญหา |
| 9 | `description` | TEXT | NN |  |  |  | รายละเอียดปัญหา |
| 10 | `priority` | VARCHAR(8) | NN | 'MEDIUM' |  | priority IN ('LOW','MEDIUM','HIGH','URGENT') | ความสำคัญ |
| 11 | `status` | VARCHAR(12) | NN | 'OPEN' |  | status IN ('OPEN','IN_PROGRESS','WAITING','RESOLVED','CLOSED') | สถานะ |
| 12 | `assignee_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id SET NULL |  | ผู้รับผิดชอบ |
| 13 | `opened_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่แจ้ง |
| 14 | `resolved_at` | TIMESTAMPTZ | NULL |  |  |  | วันเวลาที่แก้ไขเสร็จ (ต้องมีเมื่อ RESOLVED: L5) |
| 15 | `closed_at` | TIMESTAMPTZ | NULL |  |  |  | วันเวลาที่ปิด (ต้องมีเมื่อ CLOSED: L5) |
| 16 | `deleted_at` | TIMESTAMPTZ | NULL |  |  |  | Soft delete (H4) |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `resolved_at IS NULL OR resolved_at >= opened_at` — L5: ความสอดคล้องของเวลาและสถานะ
- CHECK `closed_at IS NULL OR closed_at >= opened_at`
- CHECK `status <> 'RESOLVED' OR resolved_at IS NOT NULL`
- CHECK `status <> 'CLOSED' OR closed_at IS NOT NULL`
- INDEX `ix_tickets_status` (status, priority)
- INDEX `ix_tickets_customer` (customer_id)

#### 3.79 `ticket_comments` [B]

บันทึกความคืบหน้าของ Ticket

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `comment_id` | BIGINT | NN | ID | PK |  | รหัสความเห็น (PK) |
| 2 | `ticket_id` | BIGINT | NN |  | FK→support_tickets.ticket_id RESTRICT |  | Ticket (H4: RESTRICT แทน CASCADE) |
| 3 | `author_user_id` | BIGINT | NN |  | FK→users.user_id RESTRICT |  | ผู้เขียน |
| 4 | `comment_text` | TEXT | NN |  |  |  | ข้อความ |
| 5 | `is_internal` | BOOLEAN | NN | FALSE |  |  | บันทึกภายใน (ลูกค้าไม่เห็น) |
| 6 | `status_change_to` | VARCHAR(12) | NULL |  |  | status_change_to IN ('OPEN','IN_PROGRESS','WAITING','RESOLVED','CLOSED') | สถานะที่เปลี่ยนไปพร้อมความเห็นนี้ |
| 7 | `created_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่สร้างระเบียน |

#### 3.80 `announcements` [B]

ประกาศบริษัทหรือประกาศแผนก

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `announcement_id` | BIGINT | NN | ID | PK |  | รหัสประกาศ (PK) |
| 2 | `title` | VARCHAR(250) | NN |  |  |  | หัวข้อ |
| 3 | `body` | TEXT | NN |  |  |  | เนื้อหาประกาศ |
| 4 | `target_dept_id` | INTEGER | NULL |  | FK→departments.dept_id SET NULL |  | แผนกเป้าหมาย (NULL = ทั้งบริษัท) |
| 5 | `published_by_emp_id` | VARCHAR(10) | NULL |  | FK→employees.emp_id SET NULL |  | ผู้ประกาศ |
| 6 | `published_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่ประกาศ |
| 7 | `expires_at` | TIMESTAMPTZ | NULL |  |  |  | วันเวลาหมดอายุ |
| 8 | `is_pinned` | BOOLEAN | NN | FALSE |  |  | ปักหมุด |

#### 3.81 `notifications` [B]

แจ้งเตือนส่วนตัวภายในเว็บไซต์ (อ่านแล้ว/ยังไม่อ่าน)

| # | คอลัมน์ | ชนิด | NULL | DEFAULT | คีย์/อ้างอิง | CHECK | คำอธิบาย |
|---|---|---|---|---|---|---|---|
| 1 | `notification_id` | BIGINT | NN | ID | PK |  | รหัสแจ้งเตือน (PK) |
| 2 | `user_id` | BIGINT | NN |  | FK→users.user_id RESTRICT |  | ผู้รับแจ้งเตือน |
| 3 | `notif_type` | VARCHAR(15) | NN |  |  | notif_type IN ('LEAVE','APPROVAL','TASK','PROJECT','HELPDESK','ANNOUNCEMENT','SYSTEM') | ประเภทแจ้งเตือน |
| 4 | `title` | VARCHAR(200) | NN |  |  |  | หัวข้อ |
| 5 | `message` | VARCHAR(500) | NULL |  |  |  | ข้อความ |
| 6 | `link_url` | VARCHAR(300) | NULL |  |  |  | ลิงก์ไปยังหน้าที่เกี่ยวข้อง |
| 7 | `is_read` | BOOLEAN | NN | FALSE |  |  | อ่านแล้ว (L5: ต้องสอดคล้องกับ read_at) |
| 8 | `read_at` | TIMESTAMPTZ | NULL |  |  |  | วันเวลาที่อ่าน |
| 9 | `created_at` | TIMESTAMPTZ | NN | now() |  |  | วันเวลาที่สร้างระเบียน |

ข้อจำกัดระดับตาราง ดัชนี และ Trigger:

- CHECK `is_read = (read_at IS NOT NULL)` — L5
- INDEX `ix_notif_user_unread` (user_id, is_read, created_at DESC)

## 4. View

| View | ใช้ทำอะไร |
|---|---|
| `v_current_salary` | เงินเดือนล่าสุดต่อพนักงานที่ `effective_date <= CURRENT_DATE` (เวลาไทย) ใช้กับ `/employees/{emp_id}/summary` |
| `v_active_assignments` | การมอบหมายที่ยังเปิด (`end_date IS NULL`) ในโครงการที่ไม่ถูกลบและไม่ปิด (ไม่ใช่ COMPLETED/CANCELLED: H2) พร้อมชื่อและมูลค่าโครงการ |
| `v_stock_balance` | ยอดคงเหลือสินค้าต่อคลังจาก `stock_transactions` |
| `v_leave_balance` | วันลาใช้ไปและคงเหลือต่อพนักงาน/ประเภท/ปี (นับเฉพาะ APPROVED; ใบลาอยู่ในปีเดียวตาม M6) |
| `v_ar_balance` | ลูกหนี้คงค้างต่อใบแจ้งหนี้ ไม่นับ DRAFT และ CANCELLED (M4) |
| `v_ap_balance` | เจ้าหนี้คงค้างต่อ bill ไม่นับ CANCELLED (M5) |

## 5. คอลัมน์จำนวนเงินทั้งหมด (`BIGINT` บาทเต็มบาท: 36 คอลัมน์)

| ตาราง | คอลัมน์ |
|---|---|
| salaries | base_salary |
| projects | project_value, budget_amount |
| payroll_settings | amount_value |
| payroll_tax_brackets | min_income, max_income |
| payroll_adjustments | amount |
| payslips | base_salary, ot_pay, allowance, bonus, commission, other_deduction, social_security, withholding_tax, gross_pay, net_pay |
| inventory_items | unit_cost |
| purchase_requisition_items | est_unit_price |
| purchase_order_items | unit_price |
| opportunities | expected_value |
| services_catalog | unit_price |
| quotation_items | unit_price |
| contracts | contract_value |
| journal_lines | debit, credit |
| invoices | subtotal, vat_amount, total_amount |
| receipts | amount |
| bills | amount |
| payment_vouchers | amount |
| expenses | amount |
| assets | purchase_price, salvage_value |
| asset_maintenance | cost |

คอลัมน์ที่ไม่ใช่เงิน: ปริมาณสินค้า `NUMERIC(12,2)` (`quotation_items.quantity` เป็น `NUMERIC(10,2)`), ชั่วโมง `NUMERIC(4,2)`, วันลา `NUMERIC(4,1)`, อัตรา/เปอร์เซ็นต์ `SMALLINT` หรือ `NUMERIC(5,2)`, `payroll_settings.rate_value NUMERIC(12,4)`, พิกัดจำลอง `NUMERIC(9,6)` และ `file_size_bytes BIGINT` (ขนาดไฟล์)

## 6. Trigger ทั้งหมด (26 ตัว)

| Trigger | ตาราง | เวลา/เหตุการณ์ | ระดับ | Function |
|---|---|---|---|---|
| `trg_salaries_append_only` | salaries | BEFORE UPDATE OR DELETE | ROW | `fn_block_mutation()` |
| `trg_project_assignments_guard` | project_assignments | BEFORE INSERT OR UPDATE | ROW | `fn_project_assignments_guard()` |
| `trg_approval_actions_append_only` | approval_actions | BEFORE UPDATE OR DELETE | ROW | `fn_block_mutation()` |
| `trg_audit_append_only` | audit_logs | BEFORE UPDATE OR DELETE | ROW | `fn_block_mutation()` |
| `trg_login_history_append_only` | login_history | BEFORE UPDATE OR DELETE | ROW | `fn_block_mutation()` |
| `trg_payroll_runs_guard` | payroll_runs | BEFORE INSERT OR UPDATE OR DELETE | ROW | `fn_payroll_runs_guard()` |
| `trg_payslips_locked_guard` | payslips | BEFORE INSERT OR UPDATE OR DELETE | ROW | `fn_payroll_locked_guard()` |
| `trg_payroll_adjustments_locked_guard` | payroll_adjustments | BEFORE INSERT OR UPDATE OR DELETE | ROW | `fn_payroll_locked_guard()` |
| `trg_stock_txn_append_only` | stock_transactions | BEFORE UPDATE OR DELETE | ROW | `fn_block_mutation()` |
| `trg_journal_entries_guard` | journal_entries | BEFORE INSERT OR UPDATE OR DELETE | ROW | `fn_journal_entries_guard()` |
| `trg_journal_lines_guard` | journal_lines | BEFORE INSERT OR UPDATE OR DELETE | ROW | `fn_journal_lines_guard()` |
| `trg_users_no_delete` | users | BEFORE DELETE | ROW | `fn_block_mutation()` |
| `trg_employees_no_delete` | employees | BEFORE DELETE | ROW | `fn_block_mutation()` |
| `trg_users_no_truncate` | users | BEFORE TRUNCATE | STATEMENT | `fn_block_mutation()` |
| `trg_employees_no_truncate` | employees | BEFORE TRUNCATE | STATEMENT | `fn_block_mutation()` |
| `trg_salaries_no_truncate` | salaries | BEFORE TRUNCATE | STATEMENT | `fn_block_mutation()` |
| `trg_projects_no_truncate` | projects | BEFORE TRUNCATE | STATEMENT | `fn_block_mutation()` |
| `trg_assignments_no_truncate` | project_assignments | BEFORE TRUNCATE | STATEMENT | `fn_block_mutation()` |
| `trg_audit_no_truncate` | audit_logs | BEFORE TRUNCATE | STATEMENT | `fn_block_mutation()` |
| `trg_login_history_no_truncate` | login_history | BEFORE TRUNCATE | STATEMENT | `fn_block_mutation()` |
| `trg_approval_actions_no_truncate` | approval_actions | BEFORE TRUNCATE | STATEMENT | `fn_block_mutation()` |
| `trg_stock_txn_no_truncate` | stock_transactions | BEFORE TRUNCATE | STATEMENT | `fn_block_mutation()` |
| `trg_journal_entries_no_truncate` | journal_entries | BEFORE TRUNCATE | STATEMENT | `fn_block_mutation()` |
| `trg_journal_lines_no_truncate` | journal_lines | BEFORE TRUNCATE | STATEMENT | `fn_block_mutation()` |
| `trg_employees_updated_at` | employees | BEFORE UPDATE | ROW | `fn_set_updated_at()` |
| `trg_projects_updated_at` | projects | BEFORE UPDATE | ROW | `fn_set_updated_at()` |

ข้อจำกัด: เจ้าของฐานข้อมูลหรือ superuser ยังปิด trigger หรือสั่ง DROP ได้ การป้องกันนี้จึงกันความผิดพลาดของแอปพลิเคชันและผู้ใช้ ไม่ได้กันผู้ดูแลฐานข้อมูลที่ตั้งใจทำ
