# รายการเปลี่ยนแปลง Schema v0.3 → v0.4

<!-- COUNTS tables=81 fks=149 idx=41 trg=26 views=6 fns=7 money=36 -->

> **สถานะ (อัปเดต 2026-11-28):** รัน `scripts/create_databases.sql` และ `sql/schema.sql` บน **PostgreSQL 17.12** จริงแล้ว
> - ทดสอบจริงข้อ 1–15 ผ่านครบ (137/137 กรณี รันซ้ำ 2 รอบได้ผลเหมือนกัน) และใช้ patch 001 แล้ว
> - ข้อ 16 (เรนเดอร์ Mermaid) **รอเจ้าของโครงการยืนยันจากหน้า Artifact**
> - รายละเอียดอยู่ใน **ส่วนที่ 6** ส่วนที่ 4 เป็นผล Static (อ่านไฟล์) ซึ่งแยกจากผลทดสอบจริง

## ไฟล์ในรอบนี้

| ไฟล์ | สถานะ |
|---|---|
| `sql/schema_v0.3_original.sql` | ต้นฉบับ v0.3 **ไม่ได้แก้ไข** |
| `sql/schema.sql` | **ใหม่** Schema v0.4 |
| `scripts/create_databases.sql` | **ใหม่** สร้างฐาน demo/test ด้วย UTF8 และตั้ง timezone Asia/Bangkok |
| `docs/er_diagram.md` | **ใหม่** ER v0.4 (ฉบับ v0.3 คงไว้ที่ `docs/er_diagram_v0.3.md`) |
| `docs/database_dictionary.md` | **ใหม่** Data Dictionary v0.4 รายคอลัมน์ครบ 81 ตาราง (ฉบับ v0.3 คงไว้ที่ `docs/database_dictionary_v0.3.md`) |
| `docs/schema_changes_v0.4.md` | **ใหม่** เอกสารนี้ (ฉบับ v0.3 คงไว้ที่ `docs/schema_changes_v0.3.md`) |
| `scripts/verify_schema.py` | **ใหม่ (2026-11-28)** Static Verification (อ่านไฟล์อย่างเดียว) |
| `sql/patches/v0.4_patch001_assignment_guard_message.sql` | **ใหม่ (2026-11-28)** แก้ข้อความ error กรณี soft delete สำหรับฐานที่สร้างก่อน patch (ส่วนที่ 6.3) |
| `tests/db/run_db_tests.ps1`, `tests/db/test_schema_v04.sql` | **ใหม่ (2026-11-28)** ชุดทดสอบจริงข้อ 1–15 (ส่วนที่ 6) |
| `sql/seed.sql`, `sql/demo_data.sql` | **ใหม่ (2026-11-28)** ข้อมูลตั้งต้นและข้อมูลจำลอง **ยังไม่ได้รัน** (ส่วนที่ 7) |

## ส่วนที่ 0: การตัดสินใจของเจ้าของโครงการ (ยืนยันแล้ว)

| เรื่อง | การตัดสินใจ | ผลต่อ Schema / งานถัดไป |
|---|---|---|
| H2 โครงการที่ปิดแล้วใน `/summary` | ทำทั้งสองอย่าง: (ก) กรองใน `v_active_assignments` (ข) Service ปิด `end_date` อัตโนมัติเมื่อโครงการเป็น COMPLETED/CANCELLED และห้ามมอบหมายเข้าโครงการที่ปิดแล้ว | (ก) แก้ View แล้ว (ข) เพิ่ม trigger `trg_project_assignments_guard` บังคับข้อ "ห้ามมอบหมาย" ที่ระดับ DB ส่วนการปิดอัตโนมัติเป็นหน้าที่ของ Service (ส่วนที่ 3.1) |
| JSON ของ `/summary` | คืนเฉพาะ 5 ฟิลด์ตามสไลด์: `emp_id`, `full_name`, `base_salary`, `projects`, `total_project_value` | ไม่กระทบ Schema (ดูหมายเหตุ A) |
| ฐานเงินเดือนใน Payroll | ใช้แถวที่ `effective_date` ล่าสุดและ `<=` วันสุดท้ายของเดือนที่คำนวณ | กติกา Service (ส่วนที่ 3.2) |
| สิทธิ์ `/summary` | บังคับล็อกอินและสิทธิ์ `salary:view` เป็นค่าเริ่มต้น เปิด/ปิดผ่าน `.env` (`CORE_API_REQUIRE_AUTH=true`) โดย pytest ล็อกอินก่อน และเพิ่มกรณี 401/403 | ใช้ตาราง `users`, `user_sessions`, `user_roles`, `role_permissions`, `permissions` ที่มีอยู่แล้ว seed ต้องมี permission `salary:view` |
| M6 วันลาคร่อมปี | ใบลา 1 ใบอยู่ในปีปฏิทินเดียว (ลาข้ามปีให้แยก 2 ใบ) | เพิ่ม CHECK ใน `leave_requests` |
| Python | ใช้ Python 3.15.2 ใน `.venv` เดิม และใช้ psycopg (Psycopg 3) โดยตรง ไม่ใช้ SQLAlchemy | ไม่กระทบ Schema (ดูหมายเหตุ B) |

**หมายเหตุ A (ขัดกับ MASTER_PROMPT; เจ้าของโครงการยืนยันแล้ว 2026-11-28):**
- MASTER_PROMPT ข้อ 7 ระบุว่า `/summary` ต้องคืนตำแหน่งและแผนกด้วย
- **การตัดสินใจ:** `/summary` คืนเฉพาะ 5 ฟิลด์ตามสไลด์ (`emp_id`, `full_name`, `base_salary`, `projects`, `total_project_value`) เพื่อให้ตรงกับเกณฑ์ตรวจของอาจารย์
- บทบาทและมูลค่ารายโครงการอยู่ใน `projects[]`
- **ตำแหน่ง (`position`) และแผนก (`department`) แสดงใน `GET /employees` และ `GET /employees/{emp_id}` แทน**

**หมายเหตุ B (ขัดกับ MASTER_PROMPT; เจ้าของโครงการยืนยันแล้ว 2026-11-28):**
- MASTER_PROMPT ข้อ 3 ระบุ SQLAlchemy แต่โครงการนี้ใช้ **psycopg (Psycopg 3) ร่วมกับ Parameterized Query โดยตรง ไม่ใช้ SQLAlchemy**
- **เหตุผลของเจ้าของโครงการ:** ลดความเสี่ยงเรื่องความเข้ากันได้ของ library กับ Python 3.15.2 ที่ใช้ใน `.venv` โดยใช้เฉพาะชุดที่เจ้าของโครงการตรวจด้วย `pip install --dry-run fastapi "psycopg[binary]" pytest` แล้วว่าติดตั้งได้ (ผลนี้เจ้าของโครงการแจ้งมา ผู้จัดทำเอกสารยังไม่ได้รันซ้ำ และไม่ได้ทดสอบว่า SQLAlchemy ใช้กับ 3.15.2 ไม่ได้)
- ข้อกำหนดการป้องกัน SQL Injection (MASTER_PROMPT ข้อ 3.8 และข้อ 7) ยังทำได้ เพราะทุก query ต้องส่งค่าผ่าน placeholder ของ psycopg (`%s` / `%(name)s`) ห้ามต่อสตริง SQL ด้วยค่าจากผู้ใช้

## ส่วนที่ 1: รายการแก้ไขตามรหัสประเด็น

ตำแหน่งในตารางนี้อ้างชื่อตาราง/วัตถุใน `sql/schema.sql` เพราะเลขบรรทัดเปลี่ยนจาก v0.3 แล้ว

### 1.1 ระดับสูง

| รหัส | ปัญหาใน v0.3 | การแก้ใน v0.4 |
|---|---|---|
| H1 | `payroll_settings.setting_value NUMERIC(12,4)` เก็บ `sso_monthly_cap` ซึ่งเป็นเงิน | เปลี่ยนเป็น `value_type` (`RATE`/`AMOUNT`) + `rate_value NUMERIC(12,4)` + `amount_value BIGINT` พร้อม CHECK ให้มีค่าเฉพาะคอลัมน์ที่ตรงกับชนิด และลบ `setting_value` ออก จำนวนคอลัมน์เงินจึงเป็น 35 → 36 |
| H2 | `v_active_assignments` ไม่กรองสถานะโครงการ | View กรอง `p.status NOT IN ('COMPLETED','CANCELLED')` เพิ่ม และเพิ่ม `fn_project_assignments_guard` + `trg_project_assignments_guard` (BEFORE INSERT OR UPDATE) ซึ่งห้ามแถวที่ `end_date IS NULL` ในโครงการที่ปิดหรือถูก soft delete |
| H3 | `customer_contacts`, `interaction_logs` เป็น CASCADE จาก `customers` | เปลี่ยนเป็น `ON DELETE RESTRICT` และเพิ่ม `customer_contacts.deleted_at` |
| H4 | `support_tickets` ไม่มี soft delete และ `ticket_comments` เป็น CASCADE | เพิ่ม `support_tickets.deleted_at` และเปลี่ยน `ticket_comments.ticket_id` เป็น RESTRICT |

### 1.2 ระดับกลาง

| รหัส | การแก้ใน v0.4 |
|---|---|
| M1 | **รอบเงินเดือน:** เพิ่ม `fn_payroll_runs_guard` + `trg_payroll_runs_guard`<br>• INSERT ได้เฉพาะ DRAFT/CALCULATED<br>• ไป PAID_SIMULATED ได้จาก APPROVED เท่านั้น<br>• APPROVED เปลี่ยนได้เฉพาะสถานะเป็น PAID_SIMULATED ส่วน PAID_SIMULATED แก้ไม่ได้ และห้ามลบเมื่ออนุมัติแล้ว<br>• ระบบตั้ง `approved_at` เอง และเพิ่ม CHECK `(status IN ('APPROVED','PAID_SIMULATED')) = (approved_at IS NOT NULL)`<br>**สลิปและรายการปรับ:** เพิ่ม `fn_payroll_locked_guard` ใช้กับ `trg_payslips_locked_guard` และ `trg_payroll_adjustments_locked_guard` ห้ามเพิ่ม/แก้/ลบเมื่อรอบอนุมัติแล้ว (ล็อกแถวแม่ด้วย `FOR SHARE`) |
| M2 | `payroll_adjustments` เพิ่ม `payroll_run_id`, `status` (PENDING/APPLIED/CANCELLED), `created_at`, CHECK `(status = 'APPLIED') = (payroll_run_id IS NOT NULL)` และ composite FK `(payroll_run_id, period_year, period_month)` → `payroll_runs` (เพิ่ม UNIQUE เป้าหมายใน `payroll_runs`) จึงผูกข้ามงวดไม่ได้ |
| M3 | composite FK บังคับลูกค้า/ผู้ขายให้ตรงกับเอกสารที่อ้าง:<br>• `receipts (invoice_id, customer_id)` → `invoices`<br>• `payment_vouchers (bill_id, supplier_id)` → `bills`<br>• `bills (po_id, supplier_id)` → `purchase_orders`<br>เพิ่ม UNIQUE เป้าหมายใน `invoices`, `bills`, `purchase_orders` และ FK คอลัมน์เดียวเดิม (`invoice_id`, `bill_id`, `po_id`) ถูกแทนด้วย composite FK จำนวน FK รวมจึงไม่เปลี่ยนจากจุดนี้ |
| M4 | `v_ar_balance` กรอง `status NOT IN ('DRAFT','CANCELLED')` |
| M5 | เพิ่ม View `v_ap_balance` (เจ้าหนี้คงค้างต่อ bill ไม่นับ CANCELLED) |
| M6 | `leave_requests` เพิ่ม CHECK `EXTRACT(YEAR FROM start_date) = EXTRACT(YEAR FROM end_date)` และ `leave_balances.year_no` เพิ่ม CHECK 2000–2200 เพื่อกันการใส่ปี พ.ศ. (EXTRACT คืนปี ค.ศ.) |
| M7 | `employees` เพิ่ม CHECK `status <> 'TERMINATED' OR termination_date IS NOT NULL` |
| M8 | กำหนดกติกา: `status` คือสถานะการจ้างที่ใช้ในงานปกติ ส่วน `deleted_at` ใช้ซ่อนระเบียนที่บันทึกผิดเท่านั้น และเพิ่ม CHECK `deleted_at IS NULL OR status <> 'ACTIVE'` |

### 1.3 ความเสี่ยงที่แก้

| รหัส | การแก้ |
|---|---|
| R1 | บรรทัดแรกของ `sql/schema.sql` และ `scripts/create_databases.sql` คือ `SET client_encoding = 'UTF8';` ก่อนข้อความภาษาไทยใด ๆ และไฟล์เป็น UTF-8 ไม่มี BOM |
| R2 | `scripts/create_databases.sql` สร้าง `rmutp_engineering_demo` และ `rmutp_engineering_test` ด้วย `ENCODING 'UTF8' TEMPLATE template0` แล้ว `ALTER DATABASE ... SET timezone TO 'Asia/Bangkok'` |
| R4 | ส่วนหัวของทั้งสองไฟล์ระบุวิธีรันด้วย `psql -v ON_ERROR_STOP=1` (ไม่ใส่ meta-command ในไฟล์ จึงยังเปิดอ่านใน pgAdmin ได้) |

### 1.4 ระดับต่ำ

| รหัส | การแก้ |
|---|---|
| L1 | `users.username` และ `employees.email` เลิกใช้ UNIQUE แบบแยกตัวพิมพ์ แทนด้วย `uq_users_username_lower` (`lower(username)`) และ `uq_employees_email_lower` (`lower(email)` WHERE email IS NOT NULL) |
| L2 | `CREATE EXTENSION IF NOT EXISTS pg_trgm;` และ `ix_employees_name_trgm` (GIN `gin_trgm_ops`) แทน `ix_employees_name` (`lower(full_name)`) |
| L3 | เพิ่ม index 6 ตัว: `ix_payslips_emp`, `ix_approval_actions_req`, `ix_login_history_user`, `ix_user_sessions_user`, `ix_milestones_project`, `ix_payroll_adj_emp_period` |
| L4 | `fn_set_updated_at` + `trg_employees_updated_at`, `trg_projects_updated_at` |
| L5 | `notifications` CHECK `is_read = (read_at IS NOT NULL)` และ `support_tickets` เพิ่ม CHECK เวลาไม่ก่อน `opened_at`, RESOLVED ต้องมี `resolved_at`, CLOSED ต้องมี `closed_at` |
| L6 | `approval_requests.entity_type` CHECK 7 ค่า: `leave_requests`, `purchase_requisitions`, `purchase_orders`, `documents`, `expenses`, `quotations`, `payment_vouchers` |
| L7 | `fn_journal_lines_guard` ตรวจว่าบัญชีเป็น `is_postable` และ `is_active` ส่วน `fn_journal_entries_guard` ตอน POST ตรวจว่า `entry_date` อยู่ในปีงบประมาณที่มีอยู่และยังไม่ปิด |

### 1.5 เอกสาร

| รหัส | การแก้ |
|---|---|
| E1 | ตัวเลข FK ของ v0.3 ที่ถูกต้องคือ **148** (inline 146 + ALTER 2: `fk_departments_head`, `fk_stock_txn_gr_item`) ไม่ใช่ 147 และ v0.4 มี **149** |
| E2 | นับ FK เป็นรายตัวแทนการนับรายคู่ และทุกเอกสารใช้ 149 เหมือนกัน |
| E3 | `er_diagram.md` ภาพ 1 แสดงทุกคอลัมน์ของ 6 ตารางแกน |
| E4/E5 | `er_diagram.md` วาด 1 เส้นต่อ 1 FK (149 เส้น) และเพิ่ม `head_emp_id` แยก `created_by`/`approver` และ `from`/`to` เป็นเส้นละ FK |
| E6 | `database_dictionary.md` มีรายละเอียดรายคอลัมน์ครบ 81 ตาราง 626 คอลัมน์ สร้างจาก `sql/schema.sql` ด้วยสคริปต์อ่านไฟล์ คำอธิบายเขียนเอง |
| E7 | Data Dictionary แสดง DEFAULT ทุกคอลัมน์ (รวม `assigned_date DEFAULT CURRENT_DATE`, `allocation_pct DEFAULT 100`, `level_no DEFAULT 1`) |
| อื่น ๆ | ER v0.3 เขียนว่า "API บังคับ 6 ตัว" แต่ MASTER_PROMPT ข้อ 7 มี 7 endpoint จึงแก้เป็น 7 ใน `er_diagram.md` หัวข้อ 9 |

## ส่วนที่ 2: จำนวนวัตถุ v0.3 → v0.4 (นับจากไฟล์ SQL)

| วัตถุ | v0.3 | v0.4 | ส่วนต่าง |
|---|---|---|---|
| ตาราง | 81 | 81 | 0 |
| คอลัมน์ | 619 | 626 | +7 (`payroll_settings` +3 −1, `customer_contacts.deleted_at`, `support_tickets.deleted_at`, `payroll_adjustments` +3) |
| Foreign Key | 148 | 149 | +1 (composite ของ `payroll_adjustments`; M3 แทนที่ 3 ตัวด้วย composite 3 ตัว) |
| ON DELETE RESTRICT / SET NULL / CASCADE | 101 / 36 / 11 | 105 / 36 / 8 | CASCADE −3 (H3, H4) |
| Composite FK | 0 | 4 | +4 |
| CREATE INDEX (ปกติ + UNIQUE) | 33 (30 + 3) | 41 (36 + 5) | +8 (L1 +2, L3 +6, L2 แทนที่ 1) |
| Trigger | 20 | 26 | +6 (H2 1, M1 3, L4 2) |
| Function | 3 | 7 | +4 (`fn_set_updated_at`, `fn_project_assignments_guard`, `fn_payroll_runs_guard`, `fn_payroll_locked_guard`) |
| View | 5 | 6 | +1 (`v_ap_balance`) |
| Extension | 0 | 1 | `pg_trgm` |
| คอลัมน์เงิน BIGINT | 35 | 36 | +1 (`payroll_settings.amount_value`) |

## ส่วนที่ 3: กติกาที่ Service ต้องทำ (Schema ไม่ได้บังคับเองทั้งหมด)

### 3.1 ปิดโครงการ (H2 ข้อ ข)

เมื่อเปลี่ยน `projects.status` เป็น `COMPLETED` หรือ `CANCELLED` ให้ทำใน **transaction เดียวกัน**:

```sql
UPDATE project_assignments
   SET end_date = GREATEST(CURRENT_DATE, assigned_date)   -- ต้องไม่ก่อน assigned_date (CHECK)
 WHERE project_id = %(project_id)s AND end_date IS NULL;
UPDATE projects SET status = %(new_status)s WHERE project_id = %(project_id)s;
```

- **ลำดับคำสั่ง:** trigger ตรวจเฉพาะแถวที่ `end_date IS NULL` การปิด `end_date` จึงทำได้ทั้งก่อนและหลังเปลี่ยนสถานะ แต่หลังโครงการปิดแล้ว **จะแก้แถวมอบหมายที่ยังเปิดไม่ได้** (เช่น เปลี่ยน role) จึงควรปิดการมอบหมายก่อน
- **API:** `POST /projects/{project_id}/members` ไปยังโครงการที่ปิดแล้วควรตอบ 409/422 จาก Service ก่อน ส่วน trigger เป็นด่านสุดท้าย

### 3.2 ฐานเงินเดือนใน Payroll

```sql
SELECT DISTINCT ON (emp_id) emp_id, base_salary, effective_date
  FROM salaries
 WHERE effective_date <= %(period_last_day)s      -- วันสุดท้ายของเดือนที่คำนวณ
 ORDER BY emp_id, effective_date DESC;
```

`v_current_salary` ใช้ `CURRENT_DATE` สำหรับ `/summary` เท่านั้น Payroll ต้องใช้คำสั่งข้างบนที่ระบุวันสุดท้ายของงวด

### 3.3 ลำดับการเขียน seed / demo data

1. **IDENTITY:** ถ้าระบุ id เอง ให้เรียก `setval()` ของ sequence ตามหลัง
2. **ปีงบประมาณ:** สร้าง `fiscal_years` ให้ครอบคลุมวันที่ของสมุดรายวันก่อน POST (L7)
3. **สมุดรายวัน:** INSERT entry เป็น DRAFT → INSERT lines (บัญชีที่ `is_postable` เท่านั้น) → UPDATE เป็น POSTED
4. **รอบเงินเดือน:** INSERT run เป็น DRAFT → INSERT payslips และ UPDATE `payroll_adjustments` เป็น APPLIED พร้อม `payroll_run_id` → UPDATE เป็น APPROVED → PAID_SIMULATED
5. **ค่าตั้ง Payroll:** `payroll_settings` อัตราใช้ `value_type = 'RATE'` + `rate_value` ส่วนจำนวนเงิน เช่น `sso_monthly_cap` ใช้ `value_type = 'AMOUNT'` + `amount_value`
6. **ประวัติการมอบหมาย:** ถ้าเป็นโครงการที่ปิดแล้ว ต้อง INSERT การมอบหมายพร้อม `end_date` (การมอบหมายที่เปิดอยู่ในโครงการปิดจะถูก trigger ปฏิเสธ)
7. **ใบลา:** แยกใบตามปีปฏิทิน และใช้ปี ค.ศ. ใน `leave_balances.year_no`
8. **สถานะที่ต้องมีวันที่คู่:** พนักงาน TERMINATED ต้องมี `termination_date`, Ticket ที่ RESOLVED/CLOSED ต้องมี `resolved_at`/`closed_at` และแจ้งเตือนที่อ่านแล้วต้องมี `read_at`
9. **สิทธิ์:** ต้องมี permission `salary:view` และผูกกับ Role ที่ได้รับอนุญาต (HR, Payroll, ผู้บริหาร)

### 3.4 สิ่งที่ยังตรวจที่ Service เท่านั้น

- ผลรวม `allocation_pct` ของการมอบหมายที่ยังเปิด ≤ 100
- ความถูกต้องของ `approval_requests.entity_id` และ `journal_entries.source_id` (polymorphic)
- ผู้บันทึก `time_entries` ต้องเป็นสมาชิกโครงการที่ยังเปิด
- ห้ามเบิกสินค้าเกินยอดคงเหลือ (`v_stock_balance` ติดลบได้ถ้า Service ไม่ตรวจ)
- ห้ามใบลาทับช่วงวันกัน
- จำกัดชนิดไฟล์แนบ
- ลูกค้าเห็นเฉพาะข้อมูลของตนเองใน Customer Portal

## ส่วนที่ 4: ผล Static Verification (อ่านไฟล์เท่านั้น)

สคริปต์ตรวจอ่าน `sql/schema.sql`, `docs/er_diagram.md`, `docs/database_dictionary.md` และเอกสารนี้ **ไม่ได้เชื่อมต่อฐานข้อมูล** รายการที่ตรวจ:

1. **ระดับไฟล์:** ไม่มี BOM, `SET client_encoding` เป็นคำสั่งแรก, BEGIN/COMMIT อย่างละ 1, `$$` ครบคู่, วงเล็บสมดุล, ไม่มี FLOAT/REAL, ไม่มี DROP/TRUNCATE/DELETE FROM, `IF NOT EXISTS` อยู่เฉพาะ `CREATE EXTENSION`
2. **FK ทั้ง 149 ตัว:** ตารางและคอลัมน์มีจริง, ปลายทางเป็น PK/UNIQUE (รวม composite), ชนิดข้อมูลตรงกัน, ตารางปลายทางสร้างก่อน (ยกเว้น 2 ตัวที่ใช้ ALTER), ไม่มี SET NULL บนคอลัมน์ NOT NULL, ไม่มี FK ลูกแบบ SET NULL/CASCADE ชี้ตาราง append-only และ FK ที่ชี้ `users` เป็น RESTRICT ครบ 16 ตัว
3. **Index 41 ตัว:** ตารางและคอลัมน์มีจริง, ชื่อไม่ซ้ำ
4. **Trigger 26 ตัว:** ตารางและ function มีจริงและสร้างก่อน, TRUNCATE เป็น statement-level, คอลัมน์ที่อ้างผ่าน `NEW.`/`OLD.` มีอยู่ในตารางที่ผูก
5. **คอลัมน์เงิน 36 คอลัมน์เป็น BIGINT:** ตัวตรวจจับชื่อคอลัมน์ไปเจอ 4 คอลัมน์ที่ไม่ใช่เงินจริง จึงยกเว้นพร้อมเหตุผล ได้แก่ `rate_value`, `value_type`, `system_settings.setting_value`, `pay_date`
6. **ER:** จำนวนเส้นต่อคู่ตารางเท่ากับจำนวน FK ใน SQL ทุกคู่ รวม 149 เส้น, ตารางสรุปหัวข้อ 8 ตรงกับจำนวนเส้นจริงทุกภาพ, ภาพ 1 แสดงทุกคอลัมน์ของตารางแกน
7. **Data Dictionary:** มีครบ 81 ตาราง และคอลัมน์ครบและเรียงตรงกับ SQL ทุกตาราง, มี View และ Trigger ครบ, ตัวเลขสรุปตรงกับ SQL
8. **เอกสารนี้:** ตัวเลขใน marker `COUNTS` ตรงกับ SQL

**สคริปต์ตรวจ:** `scripts/verify_schema.py` (รันจากโฟลเดอร์รากด้วย `python scripts/verify_schema.py` โดย exit code 0 = ผ่านทุกข้อ)
**ผลรันล่าสุด (2026-11-28):** 33/33 PASS (Static เท่านั้น)

**สิ่งที่ Static Verification ตรวจไม่ได้:**
- ไวยากรณ์ PL/pgSQL และ SQL ในระดับ parser จริงของ PostgreSQL
- ผลลัพธ์ของ View
- พฤติกรรมของ trigger ขณะรัน
- สิทธิ์ในการสร้าง extension
- การทำงานพร้อมกันหลาย transaction

## ส่วนที่ 5: ต้องทดสอบบน PostgreSQL 17 จริง (หลังเจ้าของโครงการอนุมัติ)

### 5.1 การสร้างฐานข้อมูลและ Schema

1. **สร้างฐาน:** `scripts/create_databases.sql` สร้าง 2 ฐานได้ ตรวจ `encoding = UTF8` และ `setconfig` มี `TimeZone=Asia/Bangkok` และถ้ารันซ้ำต้องล้มเหลวโดยไม่แตะฐานเดิม
2. **รัน Schema:** `sql/schema.sql` รันผ่านจนจบด้วย `ON_ERROR_STOP=1` บนฐาน test ที่ว่าง และรันซ้ำบนฐานที่มีตารางแล้วต้องล้มเหลวและ ROLLBACK ทั้งหมด
3. **Encoding บน Windows:** รัน `psql` จากคอนโซลที่ codepage ไม่ใช่ UTF-8 แล้วข้อความภาษาไทย (DEFAULT `'งาน'` และข้อความ RAISE) ต้องถูกต้อง
4. **Extension:** `CREATE EXTENSION pg_trgm` สำเร็จด้วยผู้ใช้ที่ใช้รันจริง (เป็น trusted extension แต่ต้องมีสิทธิ์ CREATE บนฐาน)

### 5.2 กติกาข้อมูลจาก v0.3

5. **เงินเดือน:** `salaries` ปฏิเสธ UPDATE/DELETE/TRUNCATE และ `v_current_salary` ไม่นับ `effective_date` ในอนาคต (เวลาไทย)
6. **ห้ามลบ:** `users`/`employees` ปฏิเสธ DELETE และ TRUNCATE (รวม `TRUNCATE ... CASCADE`) และ trigger TRUNCATE ทำงานครบ 11 ตาราง
7. **สมุดรายวัน:**
   - ต้องปฏิเสธ: INSERT เป็น POSTED, POST แบบไม่สมดุล, POST นอกปีงบประมาณหรือในปีที่ปิดแล้ว (L7), ลงบัญชีคุมหรือบัญชีที่ปิด (L7), แก้/ลบ/เพิ่ม lines หลัง POSTED, Reversal ที่ไม่ตรงกระจก, กลับรายการซ้ำ
   - ต้องผ่าน: Reversal ที่ตรงกระจก
8. **ทำงานพร้อมกัน:** การเพิ่ม journal line หรือ payslip ขณะอีก transaction กำลัง POST หรืออนุมัติ (พฤติกรรมของ `FOR SHARE`)

### 5.3 กติกาใหม่ของ v0.4

9. **H2 การมอบหมาย:**
   - ปิดแล้วกลับเข้าโครงการเดิมได้ แต่เปิดซ้อนไม่ได้ (partial unique index)
   - ต้องปฏิเสธ: INSERT แบบเปิดเข้าโครงการ COMPLETED/CANCELLED/soft-deleted และการเปิด `end_date` เป็น NULL ซ้ำ
   - ต้องผ่าน: INSERT ประวัติที่ปิดแล้ว
   - `v_active_assignments` ไม่แสดงโครงการที่ปิดแล้ว
10. **M1/M2 รอบเงินเดือน:**
    - ต้องปฏิเสธ: INSERT เป็น APPROVED, ข้ามจาก DRAFT ไป PAID_SIMULATED, แก้คอลัมน์อื่นตอน APPROVED, ลบรอบที่อนุมัติแล้ว, แก้/ลบ/เพิ่ม payslip หรือ adjustment ของรอบที่อนุมัติแล้ว, ผูก adjustment ข้ามงวด (composite FK)
    - ระบบต้องตั้ง `approved_at` ให้เอง
11. **M3 composite FK:** ใบเสร็จที่ `customer_id` ไม่ตรงกับใบแจ้งหนี้ถูกปฏิเสธ ใบเสร็จที่ไม่อ้างใบแจ้งหนี้ผ่าน และใช้แบบเดียวกันกับ bills/PO และ vouchers/bills
12. **M6/M7/M8/L5 CHECK:** ใบลาคร่อมปีถูกปฏิเสธ, `year_no` ปี พ.ศ. ถูกปฏิเสธ, TERMINATED ที่ไม่มี `termination_date` ถูกปฏิเสธ, ACTIVE ที่มี `deleted_at` ถูกปฏิเสธ และ notifications/tickets ที่สถานะกับเวลาไม่สอดคล้องถูกปฏิเสธ
13. **L1/L2/L4:** username ที่ต่างกันแค่ตัวพิมพ์ใหญ่-เล็กถูกปฏิเสธ, `ILIKE '%คำ%'` ใช้ `ix_employees_name_trgm` ได้ (ดูจาก `EXPLAIN`) และ `updated_at` เปลี่ยนเมื่อ UPDATE

### 5.4 View และ Seed

14. **View:** ทั้ง 6 ตัวให้ผลถูกต้องกับข้อมูลตัวอย่าง โดยเฉพาะ `v_ar_balance` (ไม่นับ DRAFT) และ `v_ap_balance`
15. **Sequence:** seed ที่ระบุ id เองแล้ว `setval()` ทำให้ INSERT ถัดไปไม่ชน PK

### 5.5 อื่น ๆ

16. **ภาพ ER:** Mermaid ทั้ง 7 ภาพเรนเดอร์ได้โดยไม่มี syntax error (ยังไม่ได้ตรวจ)

## ส่วนที่ 6: ผลทดสอบจริงบน PostgreSQL 17.12 (2026-11-28)

**สภาพแวดล้อม:** PostgreSQL 17.12 on x86_64-windows, server_encoding UTF8, ผู้ใช้ `postgres` (superuser) และเชื่อมต่อด้วยค่าจาก `.env`

**ฐานเดิมของเครื่อง:** `RMUTP ENGINEERING`, `postgres`, `template0` และ `template1` ไม่ถูกแตะ

### 6.1 การติดตั้ง

| ขั้น | ผลจริง |
|---|---|
| `scripts/create_databases.sql` | สร้าง `rmutp_engineering_demo` และ `rmutp_engineering_test` (UTF8, `TimeZone=Asia/Bangkok`) exit 0 |
| `sql/schema.sql` บนทั้ง 2 ฐาน | exit 0 |
| จำนวนวัตถุจาก `pg_catalog` (ทั้ง 2 ฐาน) | 81 ตาราง, 626 คอลัมน์, 149 FK (composite 4), CASCADE/SET NULL/RESTRICT = 8/36/105, 41 index, 26 trigger, 7 function, 6 view, `pg_trgm` 1.6 ตรงกับผล Static ทุกตัว |
| patch 001 (`sql/patches/v0.4_patch001_assignment_guard_message.sql`) บนทั้ง 2 ฐาน | exit 0 และ `md5(prosrc)` ของ `fn_project_assignments_guard` ในทั้ง 2 ฐานเท่ากับ body ใน `sql/schema.sql` (`da29d5be…`) |

### 6.2 ผลรายข้อ (ส่วนที่ 5)

รันด้วย `tests/db/run_db_tests.ps1` บน `rmutp_engineering_test` เท่านั้น

| ข้อ | เรื่อง | ผล | หลักฐานสำคัญ |
|---|---|---|---|
| 1 | สร้างฐาน / รันซ้ำ | ✅ 1/1 | รันซ้ำได้ exit 3 พร้อม `database "rmutp_engineering_demo" already exists` และฐานเดิมไม่เปลี่ยน |
| 2 | Schema รันซ้ำต้องล้มเหลว | ✅ 1/1 | exit 3 พร้อม `function "fn_block_mutation" already exists` และจำนวนวัตถุก่อน/หลังเท่ากัน (81/26/7) |
| 3 | Encoding บน Windows | ✅ 2/2 | client WIN874 + บรรทัด SET ผ่าน และข้อความไทยตรงกับฐาน UTF8 ทุก function/default<br>**ชุดควบคุม** (ตัดบรรทัด SET) ล้มเหลวด้วย `byte sequence 0x87 in encoding "WIN874" has no equivalent in encoding "UTF8"` |
| 4 | `pg_trgm` | ✅ 1/1 | สร้างด้วยผู้ใช้ superuser **ยังไม่ได้ทดสอบกับผู้ใช้ที่ไม่ใช่ superuser** |
| 5 | salaries / v_current_salary | ✅ 6/6 | ได้ 35000 โดยไม่นับแถวอนาคต (CURRENT_DATE 2026-11-28, Asia/Bangkok) |
| 6 | ห้าม DELETE/TRUNCATE | ✅ 15/15 | ครบ 11 ตาราง รวม `TRUNCATE customers CASCADE` |
| 7 | สมุดรายวัน + L7 | ✅ 19/19 | ปฏิเสธ: ไม่สมดุล, นอกปีงบ, ปีปิด, บัญชีคุม, บัญชีปิด, แก้หลัง POST, Reversal ไม่ตรงกระจก, กลับซ้ำ |
| 8 | ทำงานพร้อมกัน | ✅ 3/3 | session ที่ 2 รอจริงราว 3.2 วินาทีทุกกรณี แล้วได้ผลถูกต้อง (รวมการตรวจพบไม่สมดุลจากบรรทัดที่อีก session เพิ่ง commit) |
| 9 | H2 การมอบหมาย | ✅ 18/18 | รวม 3 กรณีของ patch 001: soft delete แสดง "ถูกลบแล้ว (soft delete เมื่อ …)" และ COMPLETED แสดง "ปิดแล้ว (COMPLETED)" |
| 10 | M1/M2 Payroll | ✅ 22/22 | ตั้ง `approved_at` เอง, composite FK กันข้ามงวด, ล็อก payslip/adjustment |
| 11 | M3 composite FK | ✅ 9/9 | ลูกค้า/ผู้ขายไม่ตรงถูกปฏิเสธด้วย 23503 ส่วนรายการที่ไม่อ้างเอกสารผ่าน |
| 12 | CHECK (M6/M7/M8/L5/L6/H1) | ✅ 17/17 | ปฏิเสธใบลาคร่อมปีและ year_no = 2569 |
| 13 | L1/L2/L4 | ✅ 10/10 | `Bitmap Index Scan on ix_employees_name_trgm` สำหรับ `ILIKE '%สอง%'` |
| 14 | View | ✅ 7/7 | AR 500/570, AP 300/500, สต็อก 5.5/2, วันลา 2/8 |
| 15 | setval | ✅ 5/5 | ชุดควบคุม (ไม่เรียก setval) ชน PK และหลังเรียก setval ได้ max+1 |
| 16 | Mermaid | ✅ 7/7 | เจ้าของโครงการตรวจหน้า Artifact (ภาพคัดลอกตรงจาก `docs/er_diagram.md`) เมื่อ 2026-11-30: เรนเดอร์สำเร็จ 7/7 ภาพ ไม่มี Syntax error |

**รวม:** ข้อ 1–15 ผ่าน 137/137 กรณี รัน 2 รอบติดกันได้ผลเหมือนกัน และหลังทดสอบฐาน test มีแต่ schema `public` ไม่มีข้อมูลค้าง ข้อ 16 ผ่านจากการตรวจด้วยตาของเจ้าของโครงการ **ครบ 16/16 ข้อ**

### 6.3 สิ่งที่พบระหว่างทดสอบจริง

1. **patch 001:**
   - **ปัญหา:** ข้อความ error กรณีโครงการถูก soft delete แสดง "ปิดแล้ว (ACTIVE)" ผิด เพราะ `COALESCE(st,'DELETED')`
   - **แก้:** แก้ใน `sql/schema.sql` และใช้ `CREATE OR REPLACE FUNCTION` กับทั้ง 2 ฐาน พฤติกรรมไม่เปลี่ยน
2. **Sequence ไม่ถูก ROLLBACK:**
   - **สาเหตุ:** `nextval`/`setval` เป็น non-transactional ชุดทดสอบที่ ROLLBACK จึงยังเลื่อน sequence ของฐาน test
   - **ผล:** ข้อ 15 รอบแรกล้มเหลว 2 กรณี เป็นข้อผิดพลาดของตัวทดสอบ ไม่ใช่ Schema
   - **แก้:** ตั้งค่า sequence ที่รู้ค่าก่อนทดสอบ และคำนวณค่าคาดหวังจาก max จริง
   - **ผลต่อฐาน demo:** ไม่มี เพราะไม่ได้ใช้ทดสอบ
3. **PowerShell 5.1 ส่งข้อความไทยในอาร์กิวเมนต์ `-c` ของ psql เป็น `???`:**
   - ข้อมูลในฐานไม่เสียหาย สคริปต์ที่มี SQL ภาษาไทยต้องส่งผ่านไฟล์ (`-f`) หรือ psycopg
   - ไฟล์ `.ps1` ที่มีภาษาไทยต้องบันทึกเป็น UTF-8 แบบมี BOM

### 6.4 ไฟล์ทดสอบ

| ไฟล์ | หน้าที่ |
|---|---|
| `tests/db/run_db_tests.ps1` | รันข้อ 1–15 ทั้งหมดด้วยคำสั่งเดียว (`powershell -ExecutionPolicy Bypass -File tests/db/run_db_tests.ps1`) อ่าน `.env` เอง, ไม่พิมพ์รหัสผ่าน, หยุดถ้าฐาน test มีข้อมูล, exit 0 = ผ่านทุกข้อ |
| `tests/db/test_schema_v04.sql` | ชุดหลักข้อ 5–7 และ 9–15 (transaction เดียว + ROLLBACK) |

## ส่วนที่ 7: seed.sql, demo_data.sql และ demo_modules_data.sql

**สถานะ (อัปเดต 2026-11-28):**

| ไฟล์ | ROLLBACK test บน `rmutp_engineering_test` | โหลดลง `rmutp_engineering_demo` |
|---|---|---|
| `sql/seed.sql` | ✅ ผ่าน (รวมบล็อกตรวจในไฟล์) | ✅ โหลดแล้ว exit 0 |
| `sql/demo_data.sql` | ✅ ผ่าน (รวมบล็อกตรวจในไฟล์) | ✅ โหลดแล้ว exit 0 |
| `sql/demo_modules_data.sql` | ✅ ผ่าน (seed + demo + modules ใน transaction เดียว แล้ว ROLLBACK) | ⏳ **ยังไม่โหลด** รอเจ้าของโครงการอนุมัติ |

- **วิธี ROLLBACK test:** ใช้เนื้อหาไฟล์เดิมทุกบรรทัด ตัดออกเฉพาะบรรทัด `BEGIN;`/`COMMIT;` ของไฟล์ แล้วครอบด้วย `BEGIN … ROLLBACK` หลังทดสอบฐาน test มีข้อมูล 0 แถว
- **รายงานอ่านอย่างเดียว:** `tests/db/report_demo_core.sql` (แกนหลัก) และ `tests/db/report_demo_modules.sql` (โมดูลเสริม) การตรวจความสอดคล้องทุกค่าได้ 0
- **สคริปต์สร้างข้อมูล:**
  - `scripts/gen_demo_data.py`: สร้างใหม่แล้ว hash รหัสผ่านจะเปลี่ยน
  - `scripts/gen_demo_modules.py`: random seed คงที่ ผลเหมือนเดิมทุกครั้ง และตรวจกติกาก่อนเขียนไฟล์
- **ข้อจำกัดของ demo_modules:** `payroll_runs.approved_at` เป็นเวลาที่โหลดข้อมูล ไม่ใช่วันที่ในอดีต เพราะ trigger M1 เป็นผู้ตั้งค่า และรายการปี 2025 (ปิดบัญชีแล้ว) ไม่มีสมุดรายวัน

ผลตรวจแบบอ่านไฟล์ของทั้ง 3 ไฟล์ผ่านครบ: ตาราง/คอลัมน์ใน INSERT มีจริง, จำนวนค่าตรง, ใส่คอลัมน์ NOT NULL ครบ, รูปแบบสิทธิ์ทุกตัวจับ permission ได้ และ role/username ที่อ้างมีจริง

| ไฟล์ | เนื้อหา | สอดคล้องกับ trigger/กติกา v0.4 |
|---|---|---|
| `sql/seed.sql` | 19 roles, 79 permissions, role_permissions (นโยบายแบบ pattern), leave_types 6, shifts 4, accounts 31, fiscal_years 3 (2025 ปิด, 2026 ปัจจุบัน, 2027), company_profile, payroll_settings 12, payroll_tax_brackets 8, workflow 7 + ขั้น 11, setval | ปีงบประมาณมีก่อน POST (L7), payroll_settings แยก RATE/AMOUNT (H1), หัวหมวดบัญชี `is_postable = FALSE` (L7), salary/payroll ให้เฉพาะ HR/Payroll/ผู้บริหาร/การเงิน |
| `sql/demo_data.sql` | แผนก 9, ตำแหน่ง 23, ลูกค้า 10, พนักงาน 55 (E001–E055), ประวัติตำแหน่ง/แผนก, เงินเดือน 152 รายการ, โครงการ 10, การมอบหมาย 54 (เปิด 40, ปิด 14), ผู้ใช้ 58 (พนักงาน 55 + ลูกค้า 3), user_roles 116, setval | โครงการ COMPLETED/CANCELLED มีเฉพาะการมอบหมายที่ปิดแล้ว (H2), TERMINATED มี termination_date (M7), บัญชีที่ปิดมี deactivated_at, username ไม่ซ้ำแบบไม่สนตัวพิมพ์ (L1), allocation ที่เปิดต่อคน ≤ 100 |

- **รหัสผ่าน:** เก็บเป็น `pbkdf2_sha256$600000$<salt>$<hash>` (Python `hashlib.pbkdf2_hmac`, ไม่ต้องติดตั้ง package เพิ่ม) Backend ต้องตรวจรหัสผ่านด้วยรูปแบบเดียวกัน
- **ข้อมูล demo ของโมดูลเสริม:** attendance, leave, payroll, CRM, บัญชี, จัดซื้อ, คลัง, ทรัพย์สิน, เอกสาร, Helpdesk, แจ้งเตือน และ log อยู่ในไฟล์แยก `sql/demo_modules_data.sql` (ตารางสถานะด้านบน)

## ส่วนที่ 8: ข้อจำกัดเชิงออกแบบที่ยอมรับ

1. **การป้องกันอยู่ระดับ trigger:** superuser หรือเจ้าของฐานปิด trigger หรือ DROP ได้ จึงกันได้เฉพาะความผิดพลาด ไม่ใช่กันผู้ดูแลที่ตั้งใจทำ
2. **เก็บเงินเต็มบาท:** ภาษี/VAT/ประกันสังคมจึงคลาดเคลื่อนได้ราว 0.5 บาทต่อรายการ และกฎปัดเศษต้องอยู่ในฟังก์ชันกลางจุดเดียว
3. **Polymorphic reference:** `approval_requests.entity_id` และ `journal_entries.source_id` ไม่มี FK (L6 จำกัดได้แค่ `entity_type`)
4. **Reversal เทียบระดับบัญชี:** ไม่เทียบรายโครงการ (`project_id`) ในบรรทัด
5. **ตรรกะที่ยังไม่มีใน Schema:** การลงบัญชีอัตโนมัติ, การปรับสถานะ `invoices` (PARTIAL/PAID/OVERDUE) และการปรับ `leave_requests` เมื่ออนุมัติ เป็นตรรกะของ Service
6. **ใบแจ้งหนี้ไม่มีรายการบรรทัด:** ไม่มีตาราง `invoice_items` เก็บเป็นยอดรวมและคำอธิบาย
7. **Gantt:** ไม่มี dependency ระหว่าง task
8. **ประกาศ:** ไม่มีสถานะอ่านแล้ว/ยังไม่อ่านของ `announcements`
9. **H2 trigger:** ห้ามแก้แถวการมอบหมายที่ยังเปิดในโครงการที่ปิดแล้ว จึงต้องปิดการมอบหมายก่อน (ส่วนที่ 3.1)
10. **ข้อมูลที่ DB ยังไม่ได้ห้าม:** การเบิกสินค้าเกินยอด และใบลาทับช่วงวัน (ส่วนที่ 3.4)
11. **เพดานประกันสังคม:** `payroll_tax_brackets` และ `payroll_settings` เป็นค่าจำลอง ไม่ได้อ้างอิงกฎหมายจริง
