# Data Dictionary — RMUTP ENGINEERING (v0.3)

อ้างอิง `sql/schema.sql` v0.3 (ยังไม่ได้รันบน PostgreSQL จริง)
การเปลี่ยนแปลงใน v0.3: จำนวนเงินทั้งหมดเป็น `BIGINT` บาทเต็มบาท (35 คอลัมน์ ดูหัวข้อ 4); `employees.position_id/dept_id/hire_date` เป็น NN; `users` ปิดบัญชีแบบ soft; FK ที่ชี้ `users` เป็น RESTRICT; กฎสมุดรายวัน DRAFT→POSTED/Reversal (ดูหัวข้อ 5)
ส่วนที่ 1 ระบุทุกคอลัมน์ของแกน Mini-ERP ส่วนที่ 2 ระบุระดับตารางของโมดูลเสริม (PK, FK, ข้อจำกัดสำคัญ) รายละเอียดทุกคอลัมน์ของโมดูลเสริมอยู่ใน DDL พร้อมคอมเมนต์ และจะสร้างเป็นตารางรายคอลัมน์ด้วยสคริปต์จาก `information_schema` หลังรัน Schema จริงแล้ว (เพื่อให้เอกสารตรงกับฐานข้อมูลจริง)

คำย่อ: PK=Primary Key, FK=Foreign Key, UK=Unique, NN=NOT NULL, [A]=แกน Mini-ERP, [B]=โมดูลเสริม

## 1. แกน Mini-ERP

### 1.1 `departments` [A]
| คอลัมน์ | ชนิด | ข้อจำกัด | คำอธิบาย |
|---|---|---|---|
| dept_id | INTEGER identity | PK | รหัสแผนก |
| dept_code | VARCHAR(10) | NN, UK | รหัสย่อ เช่น IT |
| dept_name | VARCHAR(100) | NN, UK | ชื่อแผนก (ไทย) |
| dept_name_en | VARCHAR(100) | | ชื่อแผนก (อังกฤษ) |
| head_emp_id | VARCHAR(10) | FK→employees, ON DELETE SET NULL | หัวหน้าแผนก |
| is_active | BOOLEAN | NN, default TRUE | |
| deleted_at | TIMESTAMPTZ | | Soft delete |

### 1.2 `positions` [A→B]
| คอลัมน์ | ชนิด | ข้อจำกัด | คำอธิบาย |
|---|---|---|---|
| position_id | INTEGER identity | PK | |
| position_name | VARCHAR(100) | NN, UK | ชื่อตำแหน่ง (API บังคับของอาจารย์รับ/ส่งเป็นฟิลด์ `"position"` โดย Backend แมปเข้า `position_id`) |
| level_no | SMALLINT | NN, CHECK 1–10 | ระดับตำแหน่ง |
| is_active | BOOLEAN | NN | |

### 1.3 `employees` [A]
| คอลัมน์ | ชนิด | ข้อจำกัด | คำอธิบาย |
|---|---|---|---|
| emp_id | VARCHAR(10) | PK, CHECK `^E[0-9]{3,6}$` | รหัสพนักงาน เช่น E001 |
| full_name | VARCHAR(150) | NN | ชื่อ-นามสกุล (สมมติ) |
| position_id | INTEGER | NN, FK→positions, RESTRICT | ตำแหน่ง (API ส่ง/รับเป็นชื่อใน `"position"`) |
| dept_id | INTEGER | NN, FK→departments, RESTRICT | แผนก |
| supervisor_emp_id | VARCHAR(10) | FK→employees, CHECK ≠ ตนเอง | ผู้บังคับบัญชา |
| hire_date | DATE | NN | วันเริ่มงาน |
| employment_type | VARCHAR(20) | NN, CHECK FULL_TIME/CONTRACT/PART_TIME/INTERN | ประเภทการจ้าง |
| status | VARCHAR(20) | NN, CHECK ACTIVE/SUSPENDED/TERMINATED | สถานะ |
| termination_date | DATE | CHECK ≥ hire_date (เมื่อมีค่า) | วันสิ้นสุดการจ้าง |
| email | VARCHAR(150) | UK | |
| phone | VARCHAR(30) | | |
| profile_image_path | VARCHAR(255) | | พาธรูปโปรไฟล์ |
| created_at / updated_at | TIMESTAMPTZ | NN | |
| deleted_at | TIMESTAMPTZ | | Soft delete (ห้าม DELETE แถวพนักงานด้วย trigger `trg_employees_no_delete`) |

### 1.4 `salaries` [A] — append-only
| คอลัมน์ | ชนิด | ข้อจำกัด | คำอธิบาย |
|---|---|---|---|
| salary_id | BIGINT identity | PK | |
| emp_id | VARCHAR(10) | NN, FK→employees, RESTRICT | |
| base_salary | BIGINT | NN, CHECK > 0 | ฐานเงินเดือน (บาทเต็มบาท) |
| effective_date | DATE | NN, UK(emp_id, effective_date) | วันที่มีผล |
| reason | VARCHAR(200) | | เหตุผลการปรับ |
| created_by_user_id | BIGINT | FK→users, RESTRICT | ผู้บันทึก (เดิม SET NULL ซึ่งขัดกับ append-only จึงเปลี่ยน) |
| created_at | TIMESTAMPTZ | NN | |

Trigger `trg_salaries_append_only` ห้าม UPDATE/DELETE และ `trg_salaries_no_truncate` ห้าม TRUNCATE

### 1.5 `projects` [A]
| คอลัมน์ | ชนิด | ข้อจำกัด | คำอธิบาย |
|---|---|---|---|
| project_id | VARCHAR(10) | PK, CHECK `^P[0-9]{3,6}$` | รหัสโครงการ |
| project_name | VARCHAR(200) | NN | |
| description | TEXT | | |
| customer_id | BIGINT | FK→customers, RESTRICT | ลูกค้า (nullable) |
| manager_emp_id | VARCHAR(10) | FK→employees, RESTRICT | ผู้จัดการโครงการ |
| project_value | BIGINT | NN, CHECK ≥ 0 | มูลค่าโครงการ (บาทเต็มบาท) |
| budget_amount | BIGINT | CHECK ≥ 0 | งบประมาณ |
| start_date / end_date | DATE | CHECK end ≥ start | |
| status | VARCHAR(20) | NN, default ACTIVE, CHECK PLANNING/ACTIVE/ON_HOLD/COMPLETED/CANCELLED | |
| progress_pct | SMALLINT | NN, CHECK 0–100 | |
| created_at / updated_at | TIMESTAMPTZ | NN | |
| deleted_at | TIMESTAMPTZ | | Soft delete |

"โครงการล่าช้า" ไม่เก็บเป็นคอลัมน์ คำนวณจาก `end_date < วันนี้` และสถานะยังไม่ COMPLETED

### 1.6 `project_assignments` [A]
| คอลัมน์ | ชนิด | ข้อจำกัด | คำอธิบาย |
|---|---|---|---|
| assignment_id | BIGINT identity | PK | |
| emp_id | VARCHAR(10) | NN, FK→employees, RESTRICT | |
| project_id | VARCHAR(10) | NN, FK→projects, RESTRICT | |
| role | VARCHAR(60) | NN | บทบาทในโครงการ |
| allocation_pct | SMALLINT | NN, CHECK 1–100 | สัดส่วนการจัดสรร |
| assigned_date | DATE | NN | วันที่ได้รับมอบหมาย |
| end_date | DATE | CHECK ≥ assigned_date | NULL = ยังดูแลอยู่ |

Partial UNIQUE INDEX `uq_assignment_active (emp_id, project_id) WHERE end_date IS NULL`

## 2. ตารางสนับสนุนและโมดูลเสริม (ระดับตาราง)

### 2.1 ผู้ใช้ สิทธิ์ ระบบ
| ตาราง | PK | FK → | UK / CHECK สำคัญ | หน้าที่ |
|---|---|---|---|---|
| customers | customer_id | – | customer_code UK | ข้อมูลลูกค้า (Soft delete) |
| roles | role_id | – | role_code UK | 19 Roles |
| permissions | permission_id | – | perm_code UK; action ∈ view/create/update/delete/approve/report | สิทธิ์ละเอียด |
| role_permissions | (role_id, permission_id) | roles, permissions | – | จับคู่ Role–Permission |
| users | user_id | employees, customers | username UK; emp_id UK; CHECK มี emp_id หรือ customer_id อย่างใดอย่างหนึ่ง; CHECK (is_active OR deactivated_at NOT NULL); ห้าม DELETE/TRUNCATE | บัญชี (เก็บ password_hash เท่านั้น; ปิดบัญชีด้วย is_active/deactivated_at) |
| user_roles | (user_id, role_id) | users, roles | – | ผู้ใช้หลาย Role ได้ |
| user_sessions | token_hash | users | expires_at > created_at | เซสชัน + CSRF token |
| login_history | login_id | users (nullable, RESTRICT) | append-only; ห้าม TRUNCATE | ประวัติเข้าใช้งานสำเร็จ/ล้มเหลว |
| audit_logs | audit_id | users (nullable, RESTRICT) | append-only; ห้าม TRUNCATE; old/new เป็น JSONB | Audit Log |
| company_profile | company_id | – | CHECK company_id = 1 | ข้อมูลบริษัท (แถวเดียว) |
| fiscal_years | fiscal_year_id | – | year_no UK; partial UK is_current | ปีงบประมาณ |
| holidays | holiday_id | – | holiday_date UK | วันหยุด |
| system_settings | setting_key | users | – | ตั้งค่าระบบ |
| payroll_settings | setting_key | users | value ≥ 0 | อัตราจำลอง (ประกันสังคม, ตัวคูณ OT ฯลฯ) ปรับได้จาก Admin |
| payroll_tax_brackets | bracket_id | – | max > min | ขั้นภาษีจำลอง |
| backup_logs | backup_id | users | kind ∈ BACKUP/RESTORE | บันทึก pg_dump / restore ไปฐานใหม่ |

### 2.2 HRM ลงเวลา ลา Payroll
| ตาราง | PK | FK → | UK / CHECK สำคัญ | หน้าที่ |
|---|---|---|---|---|
| employee_position_history | history_id | employees, positions | UK(emp_id, effective_date) | ประวัติเปลี่ยนตำแหน่ง |
| employee_department_history | history_id | employees, departments | UK(emp_id, effective_date) | ประวัติย้ายแผนก |
| shifts | shift_id | – | shift_name UK | กะทำงาน |
| employee_shifts | (emp_id, effective_date) | employees, shifts | – | กะของพนักงานตามช่วงเวลา |
| attendance | attendance_id | employees, shifts | UK(emp_id, work_date); check_out > check_in | ลงเวลา (พิกัด GPS จำลอง ไม่ขอพิกัดจริง) |
| leave_types | leave_type_id | – | leave_code UK | ประเภทการลา |
| leave_balances | balance_id | employees, leave_types | UK(emp_id, leave_type_id, year_no) | สิทธิ์วันลาต่อปี (คงเหลือจาก `v_leave_balance`) |
| leave_requests | leave_request_id | employees, leave_types, approval_requests | end ≥ start; days > 0 | ใบลา |
| payroll_runs | payroll_run_id | users | UK(period_year, period_month) | รอบเงินเดือน |
| payroll_adjustments | adjustment_id | employees | adj_type ∈ ALLOWANCE/BONUS/COMMISSION/DEDUCTION; amount > 0 | รายการเพิ่ม/หักรายเดือน |
| payslips | payslip_id | payroll_runs, employees | UK(run, emp); CHECK gross/net ตรงองค์ประกอบ | สลิป (snapshot โดยเจตนา) |

### 2.3 โครงการส่วนขยาย และ CRM
| ตาราง | PK | FK → | UK / CHECK สำคัญ | หน้าที่ |
|---|---|---|---|---|
| milestones | milestone_id | projects | – | Milestone |
| tasks | task_id | projects, milestones, employees | status ∈ TODO/IN_PROGRESS/REVIEW/DONE (Kanban); due ≥ start (Gantt) | Task |
| time_entries | time_entry_id | employees, projects, tasks | hours 0–24 | บันทึกเวลา |
| customer_contacts | contact_id | customers | – | ผู้ติดต่อ |
| leads | lead_id | employees, customers | status CHECK | Lead |
| opportunities | opportunity_id | customers, leads, employees, projects | stage CHECK; probability 0–100 | Opportunity/Pipeline |
| services_catalog | service_id | – | service_code UK | รายการสินค้า/บริการ |
| quotations | quotation_id | opportunities, customers, employees, approval_requests | quotation_no UK | ใบเสนอราคา |
| quotation_items | quotation_item_id | quotations, services_catalog | qty > 0 | รายการในใบเสนอราคา |
| contracts | contract_id | customers, projects, quotations | contract_no UK | สัญญา |
| interaction_logs | interaction_id | customers, customer_contacts, employees | – | ประวัติการติดต่อ |

### 2.4 บัญชี จัดซื้อ คลัง ทรัพย์สิน
| ตาราง | PK | FK → | UK / CHECK สำคัญ | หน้าที่ |
|---|---|---|---|---|
| accounts | account_id | accounts (parent) | account_code UK | ผังบัญชี |
| journal_entries | journal_entry_id | users, journal_entries (reverses_entry_id) | entry_no UK; status ∈ DRAFT/POSTED; INSERT ได้เฉพาะ DRAFT; POST ต้องสมดุล; POSTED แล้วแก้/ลบไม่ได้; reverses_entry_id unique (กลับได้ครั้งเดียว) | สมุดรายวัน + รายการกลับบัญชี |
| journal_lines | journal_line_id | journal_entries, accounts, projects | เดบิตหรือเครดิตอย่างใดอย่างหนึ่ง; แก้/ลบ/เพิ่มได้เฉพาะเมื่อแม่เป็น DRAFT | บัญชีแยกประเภทมาจากตารางนี้ |
| invoices | invoice_id | customers, projects, contracts, milestones | invoice_no UK; total = subtotal + vat | ใบแจ้งหนี้ (ลูกหนี้) |
| receipts | receipt_id | invoices, customers | receipt_no UK; amount > 0 | ใบเสร็จรับเงิน |
| bills | bill_id | suppliers, purchase_orders | bill_no UK | เจ้าหนี้ |
| payment_vouchers | voucher_id | bills, suppliers, approval_requests | voucher_no UK | ใบสำคัญจ่าย |
| expenses | expense_id | projects, employees, accounts, approval_requests | expense_no UK | ค่าใช้จ่าย (แยกโครงการ) |
| suppliers | supplier_id | – | supplier_code UK | ผู้ขาย |
| purchase_requisitions | pr_id | employees, departments, projects, approval_requests | pr_no UK | ใบขอซื้อ |
| purchase_requisition_items | pr_item_id | purchase_requisitions, inventory_items | qty > 0 | |
| purchase_orders | po_id | purchase_requisitions, suppliers, employees, approval_requests | po_no UK | ใบสั่งซื้อ |
| purchase_order_items | po_item_id | purchase_orders, inventory_items | qty > 0 | |
| goods_receipts | gr_id | purchase_orders, warehouses, employees | gr_no UK | บันทึกรับสินค้า |
| goods_receipt_items | gr_item_id | goods_receipts, purchase_order_items | qty > 0 | |
| item_categories / units | category_id / unit_id | – | name UK | หมวดสินค้า / หน่วยนับ |
| inventory_items | item_id | item_categories, units | item_code UK; reorder_level ≥ 0 | ทะเบียนสินค้า |
| warehouses | warehouse_id | employees | warehouse_code UK | คลังสินค้า |
| stock_transactions | stock_txn_id | inventory_items, warehouses, goods_receipt_items, projects, employees | quantity > 0; append-only | รับ/เบิก/โอน/ปรับ (ยอดคงเหลือจาก `v_stock_balance`) |
| stock_counts / stock_count_lines | count_id / count_line_id | warehouses, employees / stock_counts, inventory_items | UK(count_id, item_id) | ตรวจนับ |
| asset_categories | asset_category_id | – | name UK | หมวดทรัพย์สิน |
| assets | asset_id | asset_categories, employees, departments, suppliers | asset_code UK; salvage ≤ price | ทะเบียนทรัพย์สิน |
| asset_maintenance / asset_transfers | maintenance_id / transfer_id | assets, employees, departments | cost ≥ 0 | ซ่อมบำรุง / โอนย้าย |

### 2.5 เอกสาร อนุมัติ Helpdesk แจ้งเตือน
| ตาราง | PK | FK → | UK / CHECK สำคัญ | หน้าที่ |
|---|---|---|---|---|
| approval_workflows | workflow_id | – | workflow_code UK (7 ชนิด) | นิยาม Workflow |
| approval_workflow_steps | step_id | approval_workflows, roles, users | UK(workflow_id, step_order) | ลำดับผู้อนุมัติ |
| approval_requests | approval_request_id | approval_workflows, users | entity_type/entity_id แบบ polymorphic | คำขออนุมัติ (ผู้สร้าง วันที่ส่ง วันที่เสร็จ สถานะ หมายเหตุ) |
| approval_actions | action_id | approval_requests, users | append-only; ห้าม TRUNCATE | ประวัติการดำเนินงาน |
| document_categories | category_id | – | name UK | หมวดเอกสาร |
| documents | document_id | document_categories, projects, employees, approval_requests | document_no UK | เอกสาร (Soft delete) |
| document_versions | version_id | documents, employees | UK(document_id, version_no); ขนาด 1 B–10 MB | เวอร์ชัน/ไฟล์แนบ (จำกัดชนิดไฟล์ที่ Service) |
| support_tickets | ticket_id | users, customers, projects, employees | ticket_no UK | Ticket (ภายในและจากลูกค้า) |
| ticket_comments | comment_id | support_tickets, users | is_internal ซ่อนจากลูกค้า | บันทึกความคืบหน้า |
| announcements | announcement_id | departments, employees | – | ประกาศบริษัท/แผนก |
| notifications | notification_id | users | is_read | แจ้งเตือนส่วนตัว อ่านแล้ว/ยังไม่อ่าน |

## 3. View
| View | ใช้ทำอะไร |
|---|---|
| v_current_salary | เงินเดือนล่าสุดที่ `effective_date <= CURRENT_DATE` ต่อพนักงาน |
| v_active_assignments | การมอบหมายที่ `end_date IS NULL` พร้อมชื่อและมูลค่าโครงการ |
| v_stock_balance | ยอดคงเหลือสินค้าต่อคลัง |
| v_leave_balance | วันลาใช้ไปและคงเหลือ |
| v_ar_balance | ยอดลูกหนี้คงค้างต่อใบแจ้งหนี้ |

## 4. คอลัมน์จำนวนเงินทั้งหมด (`BIGINT`, บาทเต็มบาท — 35 คอลัมน์)

| ตาราง | คอลัมน์ |
|---|---|
| salaries | base_salary |
| projects | project_value, budget_amount |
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

Python คำนวณด้วย `Decimal` แล้ว `ROUND_HALF_UP` เป็นจำนวนเต็มบาทก่อนบันทึกเสมอ
ไม่ใช่เงิน: ปริมาณสินค้า `NUMERIC(12,2)`, ชั่วโมง `NUMERIC(4,2)`, วันลา `NUMERIC(4,1)`, อัตราเปอร์เซ็นต์ `SMALLINT`/`NUMERIC(5,2)`, `payroll_settings.setting_value NUMERIC(12,4)`, พิกัดจำลอง `NUMERIC(9,6)`, `file_size_bytes BIGINT`

## 5. Trigger และกฎความไม่เปลี่ยนแปลง

| Trigger | ตาราง | เหตุการณ์ | กฎ |
|---|---|---|---|
| trg_salaries_append_only | salaries | UPDATE, DELETE | ห้าม (เพิ่มรายการใหม่เท่านั้น) |
| trg_audit_append_only | audit_logs | UPDATE, DELETE | ห้าม |
| trg_login_history_append_only | login_history | UPDATE, DELETE | ห้าม |
| trg_approval_actions_append_only | approval_actions | UPDATE, DELETE | ห้าม |
| trg_stock_txn_append_only | stock_transactions | UPDATE, DELETE | ห้าม (แก้ด้วยรายการกลับรายการ) |
| trg_users_no_delete / trg_employees_no_delete | users / employees | DELETE | ห้าม (ปิดบัญชี/ใช้ status แทน) |
| trg_journal_entries_guard | journal_entries | INSERT, UPDATE, DELETE | INSERT ต้อง DRAFT; POST ต้องสมดุลและ Reversal ต้องเป็นกระจก; POSTED แล้วแก้/ลบไม่ได้ |
| trg_journal_lines_guard | journal_lines | INSERT, UPDATE, DELETE | ทำได้เฉพาะเมื่อ journal แม่ยัง DRAFT |
| trg_*_no_truncate (11 ตัว) | users, employees, salaries, projects, project_assignments, audit_logs, login_history, approval_actions, stock_transactions, journal_entries, journal_lines | TRUNCATE | ห้าม |

ข้อจำกัด: เจ้าของฐานข้อมูล/superuser ยังปิด trigger หรือสั่ง DROP ได้ จึงเป็นการป้องกันระดับแอปพลิเคชันและความผิดพลาด ไม่ใช่การกันผู้ดูแลฐานข้อมูลที่ตั้งใจ
