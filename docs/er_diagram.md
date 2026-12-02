# ER Diagram: RMUTP ENGINEERING (Schema v0.4)

> **สถานะ:** อ้างอิง `sql/schema.sql` v0.4 ตรวจแบบ static (อ่านไฟล์) เท่านั้น **ยังไม่ได้รันบน PostgreSQL 17 จริง** และภาพ Mermaid ยังไม่ได้เรนเดอร์ทดสอบ
> ฉบับก่อนหน้า: `docs/er_diagram_v0.3.md` (เก็บไว้อ้างอิง) · รายการเปลี่ยนแปลง: `docs/schema_changes_v0.4.md` · รายละเอียดรายคอลัมน์: `docs/database_dictionary.md`

ภาพ ER เขียนด้วย Mermaid (`erDiagram`) เปิดดูได้ใน VS Code (ส่วนขยาย Markdown Preview Mermaid), GitHub หรือ mermaid.live

สัญลักษณ์: `||--o{` = 1 ต่อหลาย (FK เป็น NOT NULL), `|o--o{` = 0..1 ต่อหลาย (FK เป็น NULL ได้), `|o--o|` = 0..1 ต่อ 0..1 (FK ที่เป็น UNIQUE), `||--|{` = 1 ต่อ 1 ขึ้นไป

**ขนาดของ Schema:** 81 ตาราง (แกน Mini-ERP 6 + ตารางสนับสนุนและโมดูลเสริม 75), 149 Foreign Key, 6 View

**กติกาการวาด (แก้ E4/E5 ของ v0.3):** วาด **1 เส้นต่อ 1 FK** และป้ายของเส้นคือชื่อคอลัมน์ FK ถ้าคู่ตารางมี FK 2 ตัว จะมี 2 เส้น เช่น `employees`↔`departments` (`dept_id` และ `head_emp_id`) ส่วน FK แบบ composite นับเป็น 1 เส้น และระบุทุกคอลัมน์ในป้าย รวมทุกภาพมี 149 เส้น เท่ากับจำนวน FK ใน SQL

---

## 1. แกน Mini-ERP ตามโจทย์อาจารย์ (ทุกคอลัมน์ของ 6 ตารางแกน)

ภาพนี้แสดงทุกคอลัมน์ของ 6 ตารางแกน (แก้ E3 ของ v0.3) ส่วน `customers` เป็นตารางเสริม จึงแสดงเฉพาะ PK

```mermaid
erDiagram
    departments ||--o{ employees : "dept_id"
    positions   ||--o{ employees : "position_id"
    employees   |o--o{ employees : "supervisor_emp_id"
    employees   |o--o{ departments : "head_emp_id (ALTER)"
    employees   ||--o{ salaries : "emp_id"
    employees   ||--o{ project_assignments : "emp_id"
    projects    ||--o{ project_assignments : "project_id"
    customers   |o--o{ projects : "customer_id"
    employees   |o--o{ projects : "manager_emp_id"

    departments {
        int dept_id PK
        varchar dept_code UK
        varchar dept_name UK
        varchar dept_name_en
        varchar head_emp_id FK
        boolean is_active "DEFAULT TRUE"
        timestamptz deleted_at "soft delete"
    }
    positions {
        int position_id PK
        varchar position_name UK "API: position"
        smallint level_no "DEFAULT 1, CHECK 1-10"
        boolean is_active "DEFAULT TRUE"
    }
    employees {
        varchar emp_id PK "E001"
        varchar full_name
        int position_id FK "NOT NULL"
        int dept_id FK "NOT NULL"
        varchar supervisor_emp_id FK
        date hire_date "NOT NULL"
        varchar employment_type "DEFAULT FULL_TIME"
        varchar status "DEFAULT ACTIVE"
        date termination_date "ต้องมีเมื่อ TERMINATED"
        varchar email "UK lower(email)"
        varchar phone
        varchar profile_image_path
        timestamptz created_at
        timestamptz updated_at "trigger"
        timestamptz deleted_at "ต้องไม่ ACTIVE"
    }
    salaries {
        bigint salary_id PK
        varchar emp_id FK
        bigint base_salary "CHECK > 0 บาทเต็มบาท"
        date effective_date "UK(emp_id, effective_date)"
        varchar reason
        bigint created_by_user_id FK
        timestamptz created_at
    }
    projects {
        varchar project_id PK "P001"
        varchar project_name
        text description
        bigint customer_id FK
        varchar manager_emp_id FK
        bigint project_value "CHECK >= 0 บาทเต็มบาท"
        bigint budget_amount
        date start_date
        date end_date
        varchar status "DEFAULT ACTIVE"
        smallint progress_pct
        timestamptz created_at
        timestamptz updated_at "trigger"
        timestamptz deleted_at "soft delete"
    }
    project_assignments {
        bigint assignment_id PK
        varchar emp_id FK
        varchar project_id FK
        varchar role
        smallint allocation_pct "DEFAULT 100"
        date assigned_date "DEFAULT CURRENT_DATE"
        date end_date "NULL = ยังดูแลอยู่"
    }
    customers {
        bigint customer_id PK
    }
```

กฎสำคัญของแกนนี้
- `salaries` เป็น append-only (trigger ห้าม UPDATE/DELETE/TRUNCATE) เงินเดือนปัจจุบันคือแถวที่ `effective_date` ล่าสุดและ ≤ วันนี้ (View `v_current_salary`, เวลาไทย)
- `project_assignments` มี partial unique index: คู่ (emp_id, project_id) มีรายการที่ `end_date IS NULL` ได้ไม่เกิน 1 รายการ แต่มีประวัติที่ปิดแล้วได้หลายรอบ
- **โครงการที่ปิดแล้ว (H2):**
  - (ก) `v_active_assignments` กรอง `pa.end_date IS NULL AND p.deleted_at IS NULL AND p.status NOT IN ('COMPLETED','CANCELLED')`
  - (ข) trigger `trg_project_assignments_guard` ห้ามเพิ่มหรือเปิดการมอบหมายซ้ำในโครงการที่ปิดหรือถูก soft delete
  - (ข) เมื่อปิดโครงการ Service ต้องใส่ `end_date` ให้ทุกการมอบหมายที่ยังเปิดใน transaction เดียวกัน
- ผลรวม `allocation_pct` ของการมอบหมายที่ยังเปิด ≤ 100 ตรวจที่ Service (constraint ข้ามแถวใน PostgreSQL ทำได้ไม่สะดวก)

---

## 2. ผู้ใช้ สิทธิ์ Workflow และการตั้งค่า

```mermaid
erDiagram
    roles ||--o{ role_permissions : "role_id"
    permissions ||--o{ role_permissions : "permission_id"
    employees |o--o| users : "emp_id (1 พนักงาน : ≤1 บัญชี)"
    customers |o--o{ users : "customer_id (บัญชีลูกค้า)"
    users ||--o{ user_roles : "user_id"
    roles ||--o{ user_roles : "role_id"
    users ||--o{ user_sessions : "user_id"
    users |o--o{ salaries : "created_by_user_id"
    approval_workflows ||--o{ approval_workflow_steps : "workflow_id"
    roles |o--o{ approval_workflow_steps : "approver_role_id"
    users |o--o{ approval_workflow_steps : "approver_user_id"
    approval_workflows ||--o{ approval_requests : "workflow_id"
    users ||--o{ approval_requests : "requested_by_user_id"
    approval_requests ||--o{ approval_actions : "approval_request_id"
    users ||--o{ approval_actions : "acted_by_user_id"
    users |o--o{ system_settings : "updated_by_user_id"
    users |o--o{ payroll_settings : "updated_by_user_id"
    users |o--o{ backup_logs : "performed_by_user_id"
    users |o--o{ login_history : "user_id"
    users |o--o{ audit_logs : "user_id"
    users |o--o{ payroll_runs : "run_by_user_id"
    users |o--o{ journal_entries : "created_by_user_id"
    approval_requests |o--o{ leave_requests : "approval_request_id"
    approval_requests |o--o{ purchase_requisitions : "approval_request_id"
    approval_requests |o--o{ purchase_orders : "approval_request_id"
    approval_requests |o--o{ quotations : "approval_request_id"
    approval_requests |o--o{ payment_vouchers : "approval_request_id"
    approval_requests |o--o{ expenses : "approval_request_id"
    approval_requests |o--o{ documents : "approval_request_id"

    company_profile {
        smallint company_id PK "ต้องเป็น 1 (แถวเดียว)"
        varchar name_th
        varchar tax_id
    }
    fiscal_years {
        smallint fiscal_year_id PK
        smallint year_no UK
        date start_date
        date end_date
        boolean is_current "มีได้ 1 ปี"
        boolean is_closed "ใช้ตรวจตอน POST"
    }
    holidays {
        int holiday_id PK
        date holiday_date UK
        varchar holiday_name
    }
    payroll_tax_brackets {
        int bracket_id PK
        bigint min_income
        bigint max_income
        numeric rate_pct
    }
    payroll_settings {
        varchar setting_key PK
        varchar value_type "RATE หรือ AMOUNT"
        numeric rate_value "เมื่อ RATE"
        bigint amount_value "เมื่อ AMOUNT บาทเต็มบาท"
        bigint updated_by_user_id FK
    }
```

- `company_profile`, `fiscal_years`, `holidays` และ `payroll_tax_brackets` ไม่มี FK (เป็นตารางอ้างอิงอิสระ) ส่วน `fiscal_years` ถูกใช้ใน trigger ของสมุดรายวัน (L7)
- **`users`:** มี `CHECK` ให้มี `emp_id` หรือ `customer_id` อย่างใดอย่างหนึ่ง และ `CHECK (is_active OR deactivated_at IS NOT NULL)` ส่วน `username` เป็น unique แบบไม่สนตัวพิมพ์ (L1)
- **`approval_requests.entity_type/entity_id`:** เป็นการอ้างอิงแบบ polymorphic (ไม่มี FK) `entity_type` จำกัดได้ 7 ค่าตามตารางต้นทาง (L6) และตารางต้นทางทั้ง 7 มี FK ย้อนกลับผ่าน `approval_request_id` (7 เส้นท้ายภาพ)

กติกา "ไม่ลบจริง"
- `users` และ `employees` มี trigger ห้าม `DELETE` ปิดบัญชีด้วย `is_active = FALSE` คู่กับ `deactivated_at` ส่วนพนักงานใช้ `status` (`SUSPENDED`/`TERMINATED`) และ `deleted_at` ตามกติกา M8
- FK ทุกตัวที่ชี้ `users` เป็น `ON DELETE RESTRICT`
- ตาราง append-only (`salaries`, `audit_logs`, `login_history`, `approval_actions`, `stock_transactions`) ห้าม UPDATE/DELETE/TRUNCATE
- ตารางหลักอื่นที่ห้าม TRUNCATE: `users`, `employees`, `projects`, `project_assignments`, `journal_entries`, `journal_lines`

---

## 3. HR: ประวัติ ลงเวลา ลา Payroll

```mermaid
erDiagram
    employees ||--o{ employee_position_history : "emp_id"
    positions ||--o{ employee_position_history : "position_id"
    employees ||--o{ employee_department_history : "emp_id"
    departments ||--o{ employee_department_history : "dept_id"
    employees ||--o{ employee_shifts : "emp_id"
    shifts ||--o{ employee_shifts : "shift_id"
    employees ||--o{ attendance : "emp_id"
    shifts |o--o{ attendance : "shift_id"
    employees ||--o{ leave_balances : "emp_id"
    leave_types ||--o{ leave_balances : "leave_type_id"
    employees ||--o{ leave_requests : "emp_id"
    leave_types ||--o{ leave_requests : "leave_type_id"
    payroll_runs ||--o{ payslips : "payroll_run_id"
    employees ||--o{ payslips : "emp_id"
    employees ||--o{ payroll_adjustments : "emp_id"
    payroll_runs |o--o{ payroll_adjustments : "(payroll_run_id, period_year, period_month)"
```

- **ฐานเงินเดือนใน Payroll:** Payroll อ่านเงินเดือนจาก `salaries` (ไม่มีสำเนา) โดยใช้แถวที่ `effective_date` ล่าสุดและ ≤ วันสุดท้ายของเดือนที่คำนวณ แล้วบันทึก snapshot ลง `payslips.base_salary` เพราะสลิปเป็นเอกสารย้อนหลังที่ต้องไม่เปลี่ยนเมื่อเงินเดือนถูกปรับภายหลัง
- **รอบเงินเดือน (M1/M2):** เมื่อรอบเป็น APPROVED หรือ PAID_SIMULATED แล้ว trigger จะล็อก `payslips` และ `payroll_adjustments` ของรอบนั้น
- **`payroll_adjustments`:** ผูกกับรอบด้วย composite FK `(payroll_run_id, period_year, period_month)` จึงผูกข้ามงวดไม่ได้
- **ใบลา (M6):** `leave_requests` 1 ใบต้องอยู่ในปีปฏิทินเดียว `v_leave_balance` จึงนับรายปีได้ครบ

---

## 4. โครงการ งาน CRM

```mermaid
erDiagram
    projects ||--o{ milestones : "project_id"
    projects ||--o{ tasks : "project_id"
    milestones |o--o{ tasks : "milestone_id"
    employees |o--o{ tasks : "assignee_emp_id"
    employees ||--o{ time_entries : "emp_id"
    projects ||--o{ time_entries : "project_id"
    tasks |o--o{ time_entries : "task_id"
    customers ||--o{ customer_contacts : "customer_id (RESTRICT: H3)"
    employees |o--o{ leads : "owner_emp_id"
    customers |o--o{ leads : "converted_customer_id"
    customers ||--o{ opportunities : "customer_id"
    leads |o--o{ opportunities : "lead_id"
    employees |o--o{ opportunities : "owner_emp_id"
    projects |o--o{ opportunities : "project_id (เมื่อชนะ)"
    opportunities |o--o{ quotations : "opportunity_id"
    customers ||--o{ quotations : "customer_id"
    employees |o--o{ quotations : "created_by_emp_id"
    quotations ||--o{ quotation_items : "quotation_id"
    services_catalog |o--o{ quotation_items : "service_id"
    customers ||--o{ contracts : "customer_id"
    projects |o--o{ contracts : "project_id"
    quotations |o--o{ contracts : "quotation_id"
    customers ||--o{ interaction_logs : "customer_id (RESTRICT: H3)"
    customer_contacts |o--o{ interaction_logs : "contact_id"
    employees |o--o{ interaction_logs : "emp_id"
```

H3: `customer_contacts` และ `interaction_logs` เปลี่ยนจาก `CASCADE` เป็น `RESTRICT` และ `customer_contacts` มี `deleted_at` แล้ว การลบลูกค้าจึงไม่ลบประวัติการติดต่อตามไปด้วย

---

## 5. บัญชีและการเงิน

```mermaid
erDiagram
    accounts |o--o{ accounts : "parent_account_id"
    journal_entries |o--o| journal_entries : "reverses_entry_id (กลับรายการได้ 1 ครั้ง)"
    journal_entries ||--|{ journal_lines : "journal_entry_id (เดบิต = เครดิต)"
    accounts ||--o{ journal_lines : "account_id"
    projects |o--o{ journal_lines : "project_id"
    customers ||--o{ invoices : "customer_id"
    projects |o--o{ invoices : "project_id"
    contracts |o--o{ invoices : "contract_id"
    milestones |o--o{ invoices : "milestone_id"
    invoices |o--o{ receipts : "(invoice_id, customer_id)"
    customers ||--o{ receipts : "customer_id"
    suppliers ||--o{ bills : "supplier_id"
    purchase_orders |o--o{ bills : "(po_id, supplier_id)"
    bills |o--o{ payment_vouchers : "(bill_id, supplier_id)"
    suppliers ||--o{ payment_vouchers : "supplier_id"
    projects |o--o{ expenses : "project_id"
    employees |o--o{ expenses : "claimed_by_emp_id"
    accounts |o--o{ expenses : "account_id"
```

**Composite FK (M3):** `receipts`, `bills` และ `payment_vouchers` อ้างเอกสารต้นทางพร้อมลูกค้าหรือผู้ขาย ลูกค้าหรือผู้ขายจึงต้องตรงกับเอกสารที่อ้าง (MATCH SIMPLE: ถ้าไม่อ้างเอกสาร คือคอลัมน์อ้างอิงเป็น NULL จะไม่ถูกตรวจ)

การลงบัญชีอัตโนมัติจาก invoice / receipt / expense / payment_voucher / payroll / goods_receipt จะสร้าง `journal_entries` โดยระบุ `source_type` + `source_id` (polymorphic)

กฎของสมุดรายวัน (บังคับด้วย trigger):
- `INSERT` ได้เฉพาะสถานะ `DRAFT`
- เปลี่ยน `DRAFT` → `POSTED` ได้เมื่อ `SUM(debit) = SUM(credit) > 0` และ `entry_date` อยู่ในปีงบประมาณที่มีอยู่และยังไม่ปิด (L7) แล้วระบบตั้ง `posted_at` เอง
- บรรทัดต้องลงบัญชีที่ `is_postable = TRUE` และ `is_active = TRUE` (L7)
- หลัง `POSTED`: ห้าม UPDATE/DELETE `journal_entries` และห้ามเพิ่ม/แก้/ลบ `journal_lines` ของรายการนั้น
- แก้รายการที่ POSTED ด้วย Reversal Entry (`source_type = 'REVERSAL'`, `reverses_entry_id`) ที่กลับเดบิต/เครดิตของทุกบัญชีให้ตรงกระจก รายการหนึ่งกลับได้ 1 ครั้ง

ยอดคงค้าง: ลูกหนี้ดูจาก `v_ar_balance` (ไม่นับ DRAFT/CANCELLED: M4) และเจ้าหนี้ดูจาก `v_ap_balance` (M5)

---

## 6. จัดซื้อ คลังสินค้า ทรัพย์สิน

```mermaid
erDiagram
    employees ||--o{ purchase_requisitions : "requested_by_emp_id"
    departments |o--o{ purchase_requisitions : "dept_id"
    projects |o--o{ purchase_requisitions : "project_id"
    purchase_requisitions ||--o{ purchase_requisition_items : "pr_id"
    inventory_items |o--o{ purchase_requisition_items : "item_id"
    purchase_requisitions |o--o{ purchase_orders : "pr_id"
    suppliers ||--o{ purchase_orders : "supplier_id"
    employees |o--o{ purchase_orders : "created_by_emp_id"
    employees |o--o{ purchase_orders : "approver_emp_id"
    purchase_orders ||--o{ purchase_order_items : "po_id"
    inventory_items |o--o{ purchase_order_items : "item_id"
    purchase_orders ||--o{ goods_receipts : "po_id"
    warehouses ||--o{ goods_receipts : "warehouse_id"
    employees |o--o{ goods_receipts : "received_by_emp_id"
    goods_receipts ||--o{ goods_receipt_items : "gr_id"
    purchase_order_items ||--o{ goods_receipt_items : "po_item_id"
    item_categories ||--o{ inventory_items : "category_id"
    units ||--o{ inventory_items : "unit_id"
    employees |o--o{ warehouses : "manager_emp_id"
    inventory_items ||--o{ stock_transactions : "item_id"
    warehouses ||--o{ stock_transactions : "warehouse_id"
    goods_receipt_items |o--o{ stock_transactions : "goods_receipt_item_id (ALTER)"
    projects |o--o{ stock_transactions : "project_id (เบิกให้โครงการ)"
    employees |o--o{ stock_transactions : "performed_by_emp_id"
    warehouses ||--o{ stock_counts : "warehouse_id"
    employees |o--o{ stock_counts : "counted_by_emp_id"
    stock_counts ||--o{ stock_count_lines : "count_id"
    inventory_items ||--o{ stock_count_lines : "item_id"
    asset_categories ||--o{ assets : "asset_category_id"
    employees |o--o{ assets : "custodian_emp_id"
    departments |o--o{ assets : "dept_id"
    suppliers |o--o{ assets : "supplier_id"
    assets ||--o{ asset_maintenance : "asset_id"
    assets ||--o{ asset_transfers : "asset_id"
    employees |o--o{ asset_transfers : "from_emp_id"
    employees |o--o{ asset_transfers : "to_emp_id"
    departments |o--o{ asset_transfers : "from_dept_id"
    departments |o--o{ asset_transfers : "to_dept_id"
```

ยอดคงเหลือสินค้าไม่เก็บเป็นคอลัมน์ แต่คำนวณจาก `stock_transactions` ผ่าน View `v_stock_balance` (append-only แก้ไขด้วยรายการกลับรายการ) ส่วนค่าเสื่อมราคาคำนวณจาก `assets` (วิธีเส้นตรง) ที่ Service โดยไม่เก็บซ้ำ

---

## 7. เอกสาร Helpdesk แจ้งเตือน

```mermaid
erDiagram
    document_categories ||--o{ documents : "category_id"
    projects |o--o{ documents : "project_id"
    employees ||--o{ documents : "created_by_emp_id"
    documents ||--o{ document_versions : "document_id"
    employees |o--o{ document_versions : "uploaded_by_emp_id"
    users ||--o{ support_tickets : "reporter_user_id"
    customers |o--o{ support_tickets : "customer_id"
    projects |o--o{ support_tickets : "project_id"
    employees |o--o{ support_tickets : "assignee_emp_id"
    support_tickets ||--o{ ticket_comments : "ticket_id (RESTRICT: H4)"
    users ||--o{ ticket_comments : "author_user_id"
    users ||--o{ notifications : "user_id"
    departments |o--o{ announcements : "target_dept_id"
    employees |o--o{ announcements : "published_by_emp_id"
```

H4: `support_tickets` มี `deleted_at` และ `ticket_comments` เปลี่ยนจาก `CASCADE` เป็น `RESTRICT` ประวัติการแก้ไข Ticket จึงไม่หายเมื่อมีการลบ

---

## 8. จำนวนเส้นความสัมพันธ์ต่อภาพ

| ภาพ | จำนวนเส้น (FK) |
|---|---|
| 1. แกน Mini-ERP | 9 |
| 2. ผู้ใช้ สิทธิ์ Workflow การตั้งค่า | 29 |
| 3. HR / Payroll | 16 |
| 4. โครงการ CRM | 25 |
| 5. บัญชีการเงิน | 18 |
| 6. จัดซื้อ คลัง ทรัพย์สิน | 38 |
| 7. เอกสาร Helpdesk แจ้งเตือน | 14 |
| **รวม** | **149** (เท่ากับ FK ใน `sql/schema.sql`) |

## 9. ความสัมพันธ์ระหว่าง Mini-ERP กับโมดูลเสริม

| Mini-ERP (โจทย์อาจารย์) | โมดูลเสริมที่ผูกอยู่ | ผูกผ่าน | ทิศทางการพึ่งพา |
|---|---|---|---|
| `employees` | HRM history, Attendance, Leave, Payroll, Asset, Procurement, Helpdesk, Users | `emp_id` | เสริมพึ่งแกน |
| `salaries` | Payroll (`payslips.base_salary` snapshot), สิทธิ์ `salary:view` | `emp_id` + `effective_date` | เสริมอ่านจากแกน |
| `projects` | Tasks, Milestones, Time entries, Expenses, Invoices, Contracts, Journal lines, Stock issue, PR, Documents, Tickets | `project_id` | เสริมพึ่งแกน |
| `project_assignments` | Timesheet และงานที่มอบหมาย (ตรวจว่าผู้บันทึกเวลาเป็นสมาชิกที่ยังเปิดอยู่) | `emp_id` + `project_id` | Service ตรวจ ไม่มี FK เพิ่ม |
| `departments` / `positions` | HRM history, PR, Asset, Announcements | `dept_id`, `position_id` | เสริมพึ่งแกน |
| `customers` (ฝั่งเสริม) | `projects.customer_id` | `customer_id` | **แกนอ้างเสริม** (nullable) |
| `users` (ฝั่งเสริม) | `salaries.created_by_user_id` | `user_id` | **แกนอ้างเสริม** (nullable) |

หลักการแยกชั้น
1. **ตารางแกนไม่พึ่งข้อมูลเสริม:** 6 ตารางแกนไม่บังคับให้มีข้อมูลในโมดูลเสริม FK ที่ชี้ไปฝั่งเสริมมีเพียง `projects.customer_id` และ `salaries.created_by_user_id` ซึ่งเป็น nullable
2. **pytest ของ API บังคับรันได้โดยไม่ต้องมี seed ของโมดูลเสริม:** API บังคับ 7 endpoint ของอาจารย์ใช้เฉพาะตารางแกน บวก `users`/`roles`/`permissions`/`user_sessions` สำหรับตรวจสิทธิ์ (v0.4: `/summary` บังคับล็อกอินและสิทธิ์ `salary:view` เป็นค่าเริ่มต้น)
3. **ทิศทางการพึ่งพา:** โมดูลเสริมเป็นฝ่ายพึ่งแกน การเพิ่มโมดูลเสริมจึงไม่ต้องแก้ตารางแกน

## 10. ส่วนที่ต่างจาก Schema ในสไลด์ (ตั้งใจ)

| หัวข้อ | สไลด์อาจารย์ | Schema v0.4 | เหตุผล |
|---|---|---|---|
| ฐานข้อมูล | SQLite | PostgreSQL 17 | ข้อกำหนดโครงการ |
| ชนิดเงิน | `REAL` | `BIGINT` (บาทเต็มบาท) | ข้อตกลงโครงการ สไลด์ 10 อนุญาตให้เก็บเป็น INTEGER ส่วน Python ใช้ `Decimal` + `ROUND_HALF_UP` ก่อนบันทึก |
| `position` | ข้อความใน `employees` | `employees.position_id` → `positions` โดย **API `GET/POST /employees` รับและส่งฟิลด์ `"position"` (ชื่อตำแหน่ง) ตามสไลด์** และ Backend แมปเข้า `positions` อัตโนมัติ | Master Prompt ต้องมีตาราง `positions` |
| PK ของ `project_assignments` | (emp_id, project_id) | `assignment_id` + partial unique index | Master Prompt กำหนด และรองรับการกลับมาร่วมโครงการเดิมหลังปิดการมอบหมาย |
| คีย์ | `salary_id INTEGER` ฯลฯ | `BIGINT IDENTITY` (เฉพาะคีย์ ไม่ใช่เงิน) | รองรับขนาดข้อมูลในอนาคต |
| ชื่อฟิลด์หลัก | `emp_id`, `full_name`, `base_salary`, `effective_date`, `project_id`, `project_name`, `project_value`, `role`, `assigned_date`, `end_date` | **คงชื่อเดิมทุกชื่อ** | ให้ตรงกับโจทย์ |
| INNER JOIN `salaries` ในสไลด์ 17/18 | พนักงานไม่มีเงินเดือนจะได้ 404 | ใช้ `LEFT JOIN` / `v_current_salary` จึงได้ `base_salary = null` | สไลด์ 22 ระบุเองว่าเป็นบั๊กที่ต้องแก้ |
| เงื่อนไข MAX(effective_date) | ไม่จำกัดวัน | `effective_date <= CURRENT_DATE` (เวลาไทย) | Master Prompt: ไม่นับเงินเดือนที่ยังไม่มีผล |
| `position`, `dept_id`, `hire_date` ของพนักงาน | nullable | `position_id`, `dept_id`, `hire_date` เป็น NOT NULL | เป็นข้อมูลหลักตามโจทย์ (API ต้องส่งครบ ไม่เช่นนั้นตอบ 422) |
| JSON ของ `/summary` | 5 ฟิลด์ | **5 ฟิลด์ตามสไลด์:** `emp_id`, `full_name`, `base_salary`, `projects`, `total_project_value` | ยืนยันโดยเจ้าของโครงการ (v0.4) ส่วน `position` และ `department` แสดงใน `GET /employees` และ `GET /employees/{emp_id}` (ดูหมายเหตุ A ใน `schema_changes_v0.4.md`) |
| โครงการที่ปิดแล้วใน `/summary` | ไม่ได้กำหนด | ไม่แสดง (H2: กรองทั้งใน View และ Service) | pytest กรณีที่ 3 |

## 11. กติกาการแมป `position` ที่ Backend

| API | ขาเข้า | ขาออก |
|---|---|---|
| `POST /employees` | รับ `"position": "Senior Developer"` (String) | Backend ค้นหา `positions.position_name` พบแล้วใช้ `position_id` เดิม ไม่พบตอบ 422 พร้อมรายชื่อตำแหน่งที่ใช้ได้ (ไม่สร้างตำแหน่งใหม่เงียบ ๆ) |
| `GET /employees`, `GET /employees/{id}` | – | JOIN `positions` และ `departments` แล้วส่ง `"position"` (ชื่อตำแหน่ง) และ `"department"` (ชื่อแผนก) โดยไม่ส่ง `position_id` ออกใน API บังคับ (`/summary` ไม่ส่งสองฟิลด์นี้: หมายเหตุ A) |

## 12. กติกาเรื่องจำนวนเงิน (BIGINT บาทเต็มบาท)

- **คอลัมน์เงิน:** ทั้งหมด **36 คอลัมน์** เป็น `BIGINT` เก็บเป็นจำนวนเต็มบาท (v0.3 มี 35 คอลัมน์ และ v0.4 เพิ่ม `payroll_settings.amount_value` ตาม H1) รายการอยู่ใน `database_dictionary.md` หัวข้อ 5
- **การคำนวณ:** Python คำนวณด้วย `Decimal` เท่านั้น ห้ามใช้ `float` แล้วปัดด้วย `ROUND_HALF_UP` เป็นจำนวนเต็มบาท **ก่อน** บันทึกลงฐานข้อมูลทุกครั้ง ผ่านฟังก์ชันกลางจุดเดียว
- **ปริมาณ × ราคา:** ปริมาณสินค้า (`NUMERIC(12,2)`) × ราคาต่อหน่วย (`BIGINT`) อาจได้เศษสตางค์ ให้ปัดรายบรรทัดเป็นบาทเต็มก่อนรวม
- **VAT/ภาษี/ประกันสังคม:** ปัดเป็นบาทเต็มเช่นกัน จึงคลาดเคลื่อนได้ราว 0.5 บาทต่อรายการ เมื่อเทียบกับการคำนวณแบบมีสตางค์
- **CHECK ความถูกต้อง:** `payslips` และ `invoices` มี CHECK ว่ายอดรวมและยอดสุทธิตรงกับองค์ประกอบ และการตรวจสมดุลสมุดรายวันเทียบ `SUM(debit) = SUM(credit)` ด้วยจำนวนเต็ม
- **JSON ของ `/summary`:** `base_salary`, `value` และ `total_project_value` เป็นจำนวนเต็ม
- **อัตรา:** อัตราที่ปรับได้ (`payroll_settings.rate_value`, `payroll_tax_brackets.rate_pct`) เป็น `NUMERIC` เพราะเป็นอัตรา ไม่ใช่จำนวนเงิน ส่วนเพดานเงิน เช่น `sso_monthly_cap` เก็บใน `payroll_settings.amount_value` (`BIGINT`)
