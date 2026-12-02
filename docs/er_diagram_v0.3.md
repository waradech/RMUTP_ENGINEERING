# ER Diagram — RMUTP ENGINEERING (v0.3)

สถานะ: รอตรวจสอบ ยังไม่ได้รัน `sql/schema.sql` บน PostgreSQL 17 จริง
การเปลี่ยนแปลงใน v0.3 (รายละเอียดใน `schema_changes_v0.3.md`): จำนวนเงินกลับเป็น `BIGINT` (บาทเต็มบาท); ผู้ใช้/พนักงานไม่ถูกลบจริงและ FK สอดคล้องกับตาราง append-only; สมุดรายวันมีกฎ DRAFT→POSTED, ห้ามแก้หลัง POSTED และใช้ Reversal Entry; `employees.position_id`/`dept_id`/`hire_date` เป็น NOT NULL
ภาพ ER เขียนด้วย Mermaid (`erDiagram`) นำไปเรนเดอร์ใน VS Code (Markdown Preview Mermaid), GitHub หรือ mermaid.live ได้
สัญลักษณ์: `||--o{` = 1 ต่อ หลาย, `|o--o{` = 0..1 ต่อ หลาย, `||--||` = 1 ต่อ 1

ทั้งระบบมี **81 ตาราง** (Mini-ERP แกนหลัก 6 ตาราง + ตารางสนับสนุนและโมดูลเสริม 75 ตาราง) และ 5 View

---

## 1. แกน Mini-ERP ตามโจทย์อาจารย์ (ทุกคอลัมน์)

```mermaid
erDiagram
    departments ||--o{ employees : "dept_id"
    positions   ||--o{ employees : "position_id"
    employees   ||--o{ employees : "supervisor_emp_id"
    employees   ||--o{ salaries : "emp_id (ประวัติ ไม่เขียนทับ)"
    employees   ||--o{ project_assignments : "emp_id"
    projects    ||--o{ project_assignments : "project_id"
    customers   |o--o{ projects : "customer_id"
    employees   |o--o{ projects : "manager_emp_id"

    departments {
        int dept_id PK
        varchar dept_code UK
        varchar dept_name UK
        varchar head_emp_id FK
    }
    positions {
        int position_id PK
        varchar position_name UK
        smallint level_no
    }
    employees {
        varchar emp_id PK "E001"
        varchar full_name
        int position_id FK "NOT NULL"
        int dept_id FK "NOT NULL"
        varchar supervisor_emp_id FK
        date hire_date "NOT NULL"
        varchar employment_type
        varchar status
    }
    salaries {
        bigint salary_id PK
        varchar emp_id FK
        bigint base_salary "CHECK > 0 (บาทเต็มบาท)"
        date effective_date "UK(emp_id, effective_date)"
    }
    projects {
        varchar project_id PK "P001"
        varchar project_name
        bigint project_value "CHECK >= 0 (บาทเต็มบาท)"
        bigint customer_id FK
        varchar manager_emp_id FK
        date start_date
        date end_date
        varchar status
    }
    project_assignments {
        bigint assignment_id PK
        varchar emp_id FK
        varchar project_id FK
        varchar role
        smallint allocation_pct
        date assigned_date
        date end_date "NULL = ยังดูแลอยู่"
    }
    customers {
        bigint customer_id PK
    }
```

กฎสำคัญของแกนนี้
- `salaries` เป็น append-only (trigger ห้าม UPDATE/DELETE) เงินเดือนปัจจุบัน = แถวที่ `effective_date` ล่าสุดและ ≤ วันนี้ (View `v_current_salary`)
- `project_assignments` มี partial unique index: คู่ (emp_id, project_id) มีรายการที่ `end_date IS NULL` ได้ไม่เกิน 1 รายการ แต่มีประวัติที่ปิดแล้วได้หลายรอบ
- ผลรวม `allocation_pct` ของโครงการที่ยังเปิดอยู่ ≤ 100 ตรวจที่ Service (ใช้ constraint ข้ามแถวใน PostgreSQL ไม่สะดวก)

---

## 2. ผู้ใช้ สิทธิ์ และ Workflow

```mermaid
erDiagram
    users ||--o{ user_roles : ""
    roles ||--o{ user_roles : ""
    roles ||--o{ role_permissions : ""
    permissions ||--o{ role_permissions : ""
    employees |o--o| users : "emp_id (1 พนักงาน : ≤1 บัญชี)"
    customers |o--o{ users : "customer_id (บัญชีลูกค้า)"
    users ||--o{ user_sessions : ""
    users |o--o{ login_history : ""
    users |o--o{ audit_logs : ""
    approval_workflows ||--o{ approval_workflow_steps : ""
    roles |o--o{ approval_workflow_steps : "approver_role_id"
    approval_workflows ||--o{ approval_requests : ""
    users ||--o{ approval_requests : "requested_by"
    approval_requests ||--o{ approval_actions : "ประวัติ"
    users ||--o{ approval_actions : "acted_by"
    users |o--o{ backup_logs : ""
    users |o--o{ system_settings : "updated_by"
    users |o--o{ approval_workflow_steps : "approver_user_id"
    users |o--o{ salaries : "created_by_user_id"
    users |o--o{ payroll_runs : "run_by_user_id"
    users |o--o{ payroll_settings : "updated_by"
    users |o--o{ journal_entries : "created_by"
    approval_requests |o--o{ expenses : ""
    approval_requests |o--o{ payment_vouchers : ""
    approval_requests |o--o{ purchase_orders : ""
    approval_requests |o--o{ purchase_requisitions : ""
    approval_requests |o--o{ quotations : ""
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
        boolean is_current "มีได้ 1 ปีเท่านั้น"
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
```

ตารางตั้งค่า `company_profile`, `fiscal_years`, `holidays`, `payroll_tax_brackets` ไม่มี FK (เป็นตารางอ้างอิงอิสระ) และ `payroll_settings` อ้าง `users` เฉพาะผู้แก้ไข

ข้อกำหนดใน `users`: `CHECK` ให้มี `emp_id` หรือ `customer_id` อย่างใดอย่างหนึ่งเท่านั้น และ `CHECK (is_active OR deactivated_at IS NOT NULL)`

กติกา "ไม่ลบจริง" (v0.3)
- `users` และ `employees` มี trigger ห้าม `DELETE` ปิดบัญชีด้วย `is_active = FALSE` + `deactivated_at`, พนักงานใช้ `status` (`SUSPENDED`/`TERMINATED`) และ `deleted_at`
- FK ทุกตัวที่ชี้ `users` เป็น `ON DELETE RESTRICT` (ไม่มี `SET NULL`/`CASCADE`) เพื่อไม่ให้การลบผู้ใช้ไปสั่ง UPDATE แถวใน `salaries`, `audit_logs`, `login_history`, `approval_actions` ซึ่งเป็น append-only
- ตาราง append-only (`salaries`, `audit_logs`, `login_history`, `approval_actions`, `stock_transactions`) ห้าม UPDATE/DELETE/TRUNCATE ตารางหลักอื่นที่ห้าม TRUNCATE ได้แก่ `users`, `employees`, `projects`, `project_assignments`, `journal_entries`, `journal_lines`
`approval_requests.entity_type/entity_id` เป็นการอ้างอิงแบบ polymorphic (ไม่มี FK) ตรวจความถูกต้องที่ Service และมี FK ย้อนกลับจากตารางต้นทาง (`leave_requests`, `purchase_requisitions`, `purchase_orders`, `quotations`, `payment_vouchers`, `expenses`, `documents`) ผ่านคอลัมน์ `approval_request_id`

---

## 3. HR: ประวัติ ลงเวลา ลา Payroll

```mermaid
erDiagram
    employees ||--o{ employee_position_history : ""
    positions ||--o{ employee_position_history : ""
    employees ||--o{ employee_department_history : ""
    departments ||--o{ employee_department_history : ""
    employees ||--o{ employee_shifts : ""
    shifts ||--o{ employee_shifts : ""
    employees ||--o{ attendance : ""
    shifts |o--o{ attendance : ""
    employees ||--o{ leave_balances : ""
    leave_types ||--o{ leave_balances : ""
    employees ||--o{ leave_requests : ""
    leave_types ||--o{ leave_requests : ""
    approval_requests |o--o{ leave_requests : ""
    payroll_runs ||--o{ payslips : ""
    employees ||--o{ payslips : ""
    employees ||--o{ payroll_adjustments : ""
```

Payroll อ่านเงินเดือนจาก `salaries` (ไม่มีสำเนา) แล้วบันทึก snapshot ลง `payslips.base_salary` เพราะสลิปเป็นเอกสารย้อนหลังที่ต้องไม่เปลี่ยนเมื่อเงินเดือนถูกปรับภายหลัง `payslips` มี CHECK ว่า gross/net คำนวณตรงกับองค์ประกอบ

---

## 4. โครงการ งาน CRM

```mermaid
erDiagram
    projects ||--o{ milestones : ""
    projects ||--o{ tasks : ""
    milestones |o--o{ tasks : ""
    employees |o--o{ tasks : "assignee_emp_id"
    employees ||--o{ time_entries : ""
    projects ||--o{ time_entries : ""
    tasks |o--o{ time_entries : ""
    customers ||--o{ customer_contacts : ""
    customers ||--o{ opportunities : ""
    leads |o--o{ opportunities : ""
    leads |o--o| customers : "converted_customer_id"
    opportunities |o--o{ quotations : ""
    customers ||--o{ quotations : ""
    quotations ||--o{ quotation_items : ""
    services_catalog |o--o{ quotation_items : ""
    customers ||--o{ contracts : ""
    projects |o--o{ contracts : ""
    quotations |o--o{ contracts : ""
    opportunities |o--o| projects : "project_id (เมื่อชนะ)"
    customers ||--o{ interaction_logs : ""
    customer_contacts |o--o{ interaction_logs : ""
    employees |o--o{ interaction_logs : ""
    employees |o--o{ leads : "owner_emp_id"
    employees |o--o{ opportunities : "owner_emp_id"
    employees |o--o{ quotations : "created_by_emp_id"
```

---

## 5. บัญชีและการเงิน

```mermaid
erDiagram
    accounts |o--o{ accounts : "parent_account_id"
    journal_entries ||--|{ journal_lines : "สมดุล เดบิต = เครดิต"
    journal_entries |o--o| journal_entries : "reverses_entry_id (กลับรายการ 1 ต่อ 1)"
    accounts ||--o{ journal_lines : ""
    projects |o--o{ journal_lines : "ต้นทุนแยกโครงการ"
    customers ||--o{ invoices : ""
    projects |o--o{ invoices : ""
    contracts |o--o{ invoices : ""
    milestones |o--o{ invoices : ""
    invoices |o--o{ receipts : ""
    customers ||--o{ receipts : ""
    suppliers ||--o{ bills : ""
    purchase_orders |o--o{ bills : ""
    bills |o--o{ payment_vouchers : ""
    suppliers ||--o{ payment_vouchers : ""
    projects |o--o{ expenses : ""
    employees |o--o{ expenses : "claimed_by"
    accounts |o--o{ expenses : ""
```

การลงบัญชีอัตโนมัติจาก invoice / receipt / expense / payment_voucher / payroll / goods_receipt จะสร้าง `journal_entries` โดยระบุ `source_type` + `source_id` (polymorphic) กฎของสมุดรายวัน (บังคับด้วย trigger)
- `INSERT` ได้เฉพาะสถานะ `DRAFT` (ห้ามสร้างเป็น `POSTED` ข้ามการตรวจ)
- เปลี่ยน `DRAFT` → `POSTED` ได้เมื่อ `SUM(debit) = SUM(credit) > 0` เท่านั้น แล้วระบบตั้ง `posted_at` เอง
- หลัง `POSTED`: ห้าม UPDATE/DELETE `journal_entries` และห้ามเพิ่ม/แก้/ลบ `journal_lines` ของรายการนั้น
- แก้รายการที่ POSTED ด้วย Reversal Entry: สร้างรายการใหม่ (`source_type = 'REVERSAL'`, `reverses_entry_id` ชี้รายการเดิม) ที่กลับเดบิต/เครดิตของทุกบัญชีให้ตรงกระจก ตอน POST trigger ตรวจว่าตรงกระจกและรายการเดิมเป็น POSTED; รายการหนึ่งกลับได้ 1 ครั้ง (unique index) จากนั้นจึงสร้างรายการที่ถูกต้องเป็นรายการใหม่
- สถานะ `VOIDED` ถูกตัดออก เพราะใช้ Reversal แทน

---

## 6. จัดซื้อ คลังสินค้า ทรัพย์สิน

```mermaid
erDiagram
    employees ||--o{ purchase_requisitions : "requested_by"
    projects |o--o{ purchase_requisitions : ""
    purchase_requisitions ||--o{ purchase_requisition_items : ""
    purchase_requisitions |o--o{ purchase_orders : ""
    suppliers ||--o{ purchase_orders : ""
    purchase_orders ||--o{ purchase_order_items : ""
    purchase_orders ||--o{ goods_receipts : ""
    goods_receipts ||--o{ goods_receipt_items : ""
    purchase_order_items ||--o{ goods_receipt_items : ""
    warehouses ||--o{ goods_receipts : ""
    item_categories ||--o{ inventory_items : ""
    units ||--o{ inventory_items : ""
    inventory_items |o--o{ purchase_requisition_items : ""
    inventory_items |o--o{ purchase_order_items : ""
    inventory_items ||--o{ stock_transactions : ""
    warehouses ||--o{ stock_transactions : ""
    goods_receipt_items |o--o{ stock_transactions : "รับของเข้าคลัง"
    projects |o--o{ stock_transactions : "เบิกให้โครงการ"
    warehouses ||--o{ stock_counts : ""
    stock_counts ||--o{ stock_count_lines : ""
    inventory_items ||--o{ stock_count_lines : ""
    asset_categories ||--o{ assets : ""
    employees |o--o{ assets : "custodian_emp_id"
    departments |o--o{ assets : ""
    suppliers |o--o{ assets : ""
    assets ||--o{ asset_maintenance : ""
    assets ||--o{ asset_transfers : ""
    employees |o--o{ purchase_orders : "created_by / approver"
    employees |o--o{ goods_receipts : "received_by"
    employees |o--o{ warehouses : "manager_emp_id"
    employees |o--o{ stock_counts : "counted_by"
    employees |o--o{ stock_transactions : "performed_by"
    departments |o--o{ purchase_requisitions : ""
    employees |o--o{ asset_transfers : "from_emp_id / to_emp_id"
    departments |o--o{ asset_transfers : "from_dept_id / to_dept_id"
```

ยอดคงเหลือสินค้าไม่เก็บเป็นคอลัมน์ คำนวณจาก `stock_transactions` ผ่าน View `v_stock_balance` (append-only; แก้ไขด้วยรายการกลับรายการ) ค่าเสื่อมราคาคำนวณจาก `assets` (วิธีเส้นตรง) ที่ Service ไม่เก็บซ้ำ

---

## 7. เอกสาร Helpdesk แจ้งเตือน

```mermaid
erDiagram
    document_categories ||--o{ documents : ""
    employees ||--o{ documents : "created_by"
    projects |o--o{ documents : ""
    documents ||--o{ document_versions : ""
    approval_requests |o--o{ documents : ""
    users ||--o{ support_tickets : "reporter"
    customers |o--o{ support_tickets : ""
    projects |o--o{ support_tickets : ""
    employees |o--o{ support_tickets : "assignee"
    support_tickets ||--o{ ticket_comments : ""
    users ||--o{ ticket_comments : "author"
    users ||--o{ notifications : ""
    departments |o--o{ announcements : "target_dept_id"
    employees |o--o{ announcements : "published_by"
    employees |o--o{ document_versions : "uploaded_by"
```

---

## 8. ความสัมพันธ์ระหว่าง Mini-ERP กับโมดูลเสริม

| Mini-ERP (โจทย์อาจารย์) | โมดูลเสริมที่ผูกอยู่ | ผูกผ่าน | ทิศทางการพึ่งพา |
|---|---|---|---|
| `employees` | HRM history, Attendance, Leave, Payroll, Asset, Procurement, Helpdesk, Users | `emp_id` | เสริมพึ่งแกน |
| `salaries` | Payroll (`payslips.base_salary` snapshot), สิทธิ์ `salary:view` | `emp_id` + `effective_date` | เสริมอ่านจากแกน |
| `projects` | Tasks, Milestones, Time entries, Expenses, Invoices, Contracts, Journal lines, Stock issue, PR, Documents, Tickets | `project_id` | เสริมพึ่งแกน |
| `project_assignments` | Timesheet/งานที่มอบหมาย (ตรวจว่าผู้บันทึกเวลาเป็นสมาชิกที่ยังเปิดอยู่) | `emp_id`+`project_id` | Service ตรวจ ไม่มี FK เพิ่ม |
| `departments` / `positions` | HRM history, PR, Asset, Announcements | `dept_id`, `position_id` | เสริมพึ่งแกน |
| `customers` (ฝั่งเสริม) | `projects.customer_id` | `customer_id` | **แกนอ้างเสริม** (nullable) |
| `users` (ฝั่งเสริม) | `salaries.created_by_user_id` | `user_id` | **แกนอ้างเสริม** (nullable) |

หลักการแยกชั้น
1. 6 ตารางแกน (`departments`, `positions`, `employees`, `salaries`, `projects`, `project_assignments`) ไม่บังคับให้มีข้อมูลในโมดูลเสริม FK ที่ชี้ไปฝั่งเสริมมีเพียง `projects.customer_id` และ `salaries.created_by_user_id` ซึ่งเป็น nullable
2. API บังคับ 6 ตัวของอาจารย์ใช้เฉพาะตารางแกน (บวก `users`/`roles` สำหรับตรวจสิทธิ์) ชุด pytest 6 กรณีจึงรันได้โดยไม่ต้องมี seed ของโมดูลเสริม
3. โมดูลเสริมเป็นฝ่ายพึ่งแกน ไม่มีตารางแกนใดต้องแก้เมื่อเพิ่มโมดูลเสริม

## 9. ส่วนที่ต่างจาก Schema ในสไลด์ (ตั้งใจ)

| หัวข้อ | สไลด์อาจารย์ | ฉบับร่างนี้ | เหตุผล |
|---|---|---|---|
| ฐานข้อมูล | SQLite | PostgreSQL 17 | ข้อกำหนดโครงการ |
| ชนิดเงิน | `REAL` | `BIGINT` (บาทเต็มบาท) | ข้อตกลงโครงการ; สไลด์ 10 อนุญาตให้เก็บเป็น INTEGER; Python ใช้ `Decimal` + `ROUND_HALF_UP` ก่อนบันทึก |
| `position` | ข้อความใน `employees` | `employees.position_id` → `positions`; **API `GET/POST /employees` รับและส่งฟิลด์ `"position"` (ชื่อตำแหน่ง) ตามสไลด์** โดย Backend แมปเข้า `positions` อัตโนมัติ | Master Prompt ต้องมีตาราง `positions`; ยืนยันแล้ว |
| PK ของ `project_assignments` | (emp_id, project_id) | `assignment_id` + partial unique index | Master Prompt; รองรับกลับมาร่วมโครงการเดิมหลังปิดการมอบหมาย |
| คีย์ | `salary_id INTEGER` ฯลฯ | `BIGINT IDENTITY` (เฉพาะคีย์ ไม่ใช่เงิน) | ขนาดข้อมูลในอนาคต |
| ชื่อฟิลด์หลัก | `emp_id`, `full_name`, `base_salary`, `effective_date`, `project_id`, `project_name`, `project_value`, `role`, `assigned_date`, `end_date` | **คงเดิมทุกชื่อ** | Q3 |
| INNER JOIN `salaries` ในสไลด์ 17/18 | พนักงานไม่มีเงินเดือนจะได้ 404 | ใช้ `LEFT JOIN` / `v_current_salary` → `base_salary = null` | สไลด์ 22 ระบุเองว่าเป็นบั๊กที่ต้องแก้ |
| เงื่อนไข MAX(effective_date) | ไม่จำกัดวัน | `effective_date <= CURRENT_DATE` | Master Prompt: ไม่นับเงินเดือนที่ยังไม่มีผล |
| `position`, `dept_id`, `hire_date` ของพนักงาน | nullable | `position_id`, `dept_id`, `hire_date` เป็น NOT NULL | ข้อมูลหลักตามโจทย์ (API ต้องส่งครบ ไม่เช่นนั้นตอบ 422) |

## 10. กติกาการแมป `position` ที่ Backend (ยืนยันแล้ว)

| API | ขาเข้า | ขาออก |
|---|---|---|
| `POST /employees` | รับ `"position": "Senior Developer"` (String) | Backend ค้นหา `positions.position_name`; พบ → ใช้ `position_id` เดิม; ไม่พบ → ตอบ 422 พร้อมรายชื่อตำแหน่งที่ใช้ได้ (ไม่สร้างตำแหน่งใหม่เงียบ ๆ เว้นแต่ผู้ใช้มีสิทธิ์จัดการตำแหน่ง) |
| `GET /employees`, `GET /employees/{id}` | – | JOIN `positions` แล้วส่ง `"position"` เป็นชื่อตำแหน่ง ไม่ส่ง `position_id` ออกใน API บังคับ |

## 11. กติกาเรื่องจำนวนเงิน (BIGINT, บาทเต็มบาท)

- ทุกคอลัมน์จำนวนเงิน 35 คอลัมน์เป็น `BIGINT` เก็บเป็นจำนวนเต็มบาท (รายการอยู่ใน `database_dictionary.md` หัวข้อ 4)
- Python คำนวณด้วย `Decimal` เท่านั้น ห้าม `float` แล้วปัดด้วย `ROUND_HALF_UP` เป็นจำนวนเต็มบาท **ก่อน** บันทึกลงฐานข้อมูลทุกครั้ง ผ่านฟังก์ชันกลางจุดเดียว
- ปริมาณสินค้า (`NUMERIC(12,2)`) × ราคาต่อหน่วย (`BIGINT`) อาจได้เศษสตางค์ ให้ปัดรายบรรทัดเป็นบาทเต็มก่อนรวม
- VAT/ภาษี/ประกันสังคมปัดเป็นบาทเต็มเช่นกัน จึงอาจคลาดเคลื่อนสูงสุดประมาณ 0.5 บาทต่อรายการเทียบกับการคำนวณแบบมีสตางค์ (ข้อจำกัดที่ยอมรับของการเก็บเต็มบาท)
- `payslips`/`invoices` มี CHECK ว่ายอดรวม/สุทธิตรงกับองค์ประกอบ และสมดุลสมุดรายวันเปรียบเทียบ `SUM(debit) = SUM(credit)` ด้วยจำนวนเต็ม
- JSON ของ `/summary`: `base_salary`, `value`, `total_project_value` เป็นจำนวนเต็ม ตรงกับตัวอย่างในสไลด์ (`45000`, `3700000`)
- อัตราที่ปรับได้ (`payroll_settings.setting_value`, `payroll_tax_brackets.rate_pct`) เป็น `NUMERIC` เพราะเป็นอัตรา ไม่ใช่จำนวนเงิน
