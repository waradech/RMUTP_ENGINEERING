# รายการเปลี่ยนแปลง v0.2 → v0.3 และข้อจำกัดที่ยังต้องทดสอบ

สถานะ: **ยังไม่ได้รัน `sql/schema.sql` บน PostgreSQL 17 จริง** ผลที่ระบุว่า "ตรวจแล้ว" ด้านล่างเป็นการตรวจแบบสถิตด้วยสคริปต์อ่านไฟล์เท่านั้น ไม่ใช่ผลทดสอบกับฐานข้อมูล

## ส่วนที่ 1: สิ่งที่เปลี่ยนจาก v0.2

### 1.1 การเก็บเงิน (กลับเป็น BIGINT)
| รายการ | v0.2 | v0.3 |
|---|---|---|
| คอลัมน์จำนวนเงิน 35 คอลัมน์ | `NUMERIC(14,2)` | `BIGINT` (บาทเต็มบาท) |
| ตัวแปร `d`, `c` ในฟังก์ชันสมุดรายวัน | `NUMERIC(14,2)` | `BIGINT` |
| การคำนวณใน Python | – | `Decimal` + `ROUND_HALF_UP` เป็นจำนวนเต็มบาทก่อนบันทึก (`er_diagram.md` หัวข้อ 11) |
| อัตราที่ปรับได้ (`payroll_settings`, `rate_pct`) | `NUMERIC` | `NUMERIC` (คงเดิม เพราะเป็นอัตรา ไม่ใช่จำนวนเงิน) |

### 1.2 Append-only กับ Foreign Key
ปัญหาที่พบใน v0.2: `salaries.created_by_user_id`, `audit_logs.user_id`, `login_history.user_id` เป็น `ON DELETE SET NULL` ถ้าลบผู้ใช้ ระบบจะสั่ง UPDATE แถวเหล่านั้น แล้ว trigger append-only จะ RAISE ทำให้การลบล้มเหลวแบบไม่ตั้งใจ

| การแก้ | รายละเอียด |
|---|---|
| FK ที่ชี้ `users` | ทุกตัวเป็น `ON DELETE RESTRICT` รวม 11 ตัวที่เดิมเป็น `SET NULL`/`CASCADE`: `user_roles`, `user_sessions`, `notifications`, `salaries`, `system_settings`, `payroll_settings`, `backup_logs`, `login_history`, `audit_logs`, `payroll_runs`, `journal_entries` |
| ปิดบัญชีแบบ soft | เพิ่ม `users.deactivated_at` และ `CHECK (is_active OR deactivated_at IS NOT NULL)` |
| ห้ามลบผู้ใช้/พนักงาน | trigger `trg_users_no_delete`, `trg_employees_no_delete` |
| ห้าม TRUNCATE | trigger statement-level 11 ตัวบน `users`, `employees`, `salaries`, `projects`, `project_assignments`, `audit_logs`, `login_history`, `approval_actions`, `stock_transactions`, `journal_entries`, `journal_lines` |
| ข้อความ error ของ `fn_block_mutation()` | ปรับให้ใช้ได้ทั้ง append-only และห้ามลบ |
| FK ที่ชี้ `employees` | ที่เป็น `SET NULL` ในตารางที่ไม่ใช่ append-only ยังคงเดิม แต่ไม่มีผลจริงเพราะลบพนักงานไม่ได้อยู่แล้ว (ผ่านการตรวจแล้วว่าไม่มีตาราง append-only ใดมี FK แบบ `SET NULL`/`CASCADE`) |

### 1.3 Accounting (สมุดรายวัน)
| กฎ | การบังคับ |
|---|---|
| INSERT ได้เฉพาะ DRAFT | `fn_journal_entries_guard` (BEFORE INSERT) |
| POST ต้องสมดุล | DRAFT→POSTED ต้อง `SUM(debit) = SUM(credit) > 0` แล้วระบบตั้ง `posted_at` เอง |
| POSTED แล้วห้ามแก้/ลบ header | trigger เดียวกัน (UPDATE/DELETE) |
| POSTED แล้วห้ามเพิ่ม/แก้/ลบ `journal_lines` | `fn_journal_lines_guard` (ล็อกแถวแม่ด้วย `FOR SHARE`) |
| แก้รายการที่ POSTED | Reversal Entry: คอลัมน์ใหม่ `reverses_entry_id`, `source_type = 'REVERSAL'`; ตอน POST ตรวจว่ารายการเดิมเป็น POSTED และกลับเดบิต/เครดิตทุกบัญชีเป็นกระจก; unique index ให้กลับได้ครั้งเดียวต่อรายการ |
| คอลัมน์ `status` | ตัด `VOIDED` ออก (ใช้ Reversal แทน) เหลือ `DRAFT`/`POSTED` |
| ความสอดคล้อง | `CHECK ((status='POSTED') = (posted_at IS NOT NULL))` และ `CHECK ((reverses_entry_id IS NOT NULL) = (source_type='REVERSAL'))` |
| ฟังก์ชัน | ลบ `fn_journal_must_balance`; เพิ่ม `fn_journal_entries_guard`, `fn_journal_lines_guard` |

ลำดับ seed ที่ต้องใช้: INSERT entry เป็น DRAFT → INSERT lines → UPDATE เป็น POSTED

### 1.4 Employees
| คอลัมน์ | v0.2 | v0.3 |
|---|---|---|
| `position_id`, `dept_id`, `hire_date` | nullable | NOT NULL |
| CHECK วันสิ้นสุดการจ้าง | `termination_date IS NULL OR hire_date IS NULL OR ...` | `termination_date IS NULL OR termination_date >= hire_date` |
| ผลต่อ API | – | `POST /employees` ต้องมี `position`, `dept_id`, `hire_date` ไม่ครบตอบ 422 และ pytest/seed ต้องใส่ครบ |

### 1.5 เอกสาร
| รายการ | การแก้ |
|---|---|
| `er_diagram.md` | **แก้ข้อผิดพลาดของ v0.2**: ภาพ ER วาดไว้เพียง 76 จาก 81 ตาราง (ขาด `company_profile`, `fiscal_years`, `holidays`, `payroll_settings`, `payroll_tax_brackets`) และขาดความสัมพันธ์ 22 คู่ที่มี FK ใน SQL; v0.3 วาดครบ 81 ตารางและทุกคู่ FK |
| `er_diagram.md` | เพิ่มกฎ "ไม่ลบจริง", กฎสมุดรายวัน/Reversal, `reverses_entry_id`, หัวข้อ 11 กฎเงิน BIGINT |
| `database_dictionary.md` | คืนชนิดเงินเป็น BIGINT, อัปเดต `employees`/`salaries`/`users`/`journal_*`, หัวข้อ 4 รายการเงิน 35 คอลัมน์, หัวข้อ 5 ตาราง trigger |

## ส่วนที่ 2: การตรวจความสอดคล้องที่ทำแล้ว (แบบสถิต ไม่ได้รัน PostgreSQL)

| รายการ | ผล |
|---|---|
| จำนวนตารางใน SQL / ER / Data Dictionary | 81 / 81 / 81 และชื่อตรงกันทุกตาราง |
| ทุกตารางมี PK (รวม composite PK 3 ตาราง) | ผ่าน |
| FK 146 ตัว + 1 ตัวที่เพิ่มด้วย `ALTER TABLE` (วงกลม `departments`↔`employees`) | ตารางและคอลัมน์ปลายทางมีอยู่, ปลายทางเป็น PK/UNIQUE, ทุกตัวระบุ `ON DELETE` ชัดเจน, สร้างตารางปลายทางก่อนเสมอ |
| ตาราง append-only (5 ตาราง) ไม่มี FK ลูกที่เป็น `SET NULL`/`CASCADE` | ผ่าน |
| ดัชนี 33 ตัว: ตาราง/คอลัมน์ที่อ้างมีอยู่จริง | ผ่าน |
| trigger 20 ตัว: ตารางและฟังก์ชันที่อ้างมีอยู่; trigger TRUNCATE เป็น statement-level, ตัวอื่นเป็น row-level | ผ่าน |
| CHECK/UNIQUE: คอลัมน์ที่อ้างมีอยู่จริง | ผ่าน |
| View 5 ตัว: ตาราง/คอลัมน์ที่อ้างมีอยู่จริง | ผ่าน |
| คอลัมน์เงิน 35 ตัวเป็น `BIGINT` ทั้งหมด และตรงกับรายการใน Data Dictionary | ผ่าน |
| ไม่มี `NUMERIC(14,2)`, FLOAT/REAL, DROP, TRUNCATE (คำสั่ง), DELETE FROM, `IF NOT EXISTS` ใน SQL | ผ่าน |
| `employees.position_id/dept_id/hire_date` เป็น NOT NULL | ผ่าน |
| ทุก FK คู่ตารางใน SQL ปรากฏใน ER | ผ่าน (141 คู่) |
| ทดสอบตัวตรวจเอง (ฉีดข้อผิดพลาด 2 จุด: คอลัมน์ FK ผิด, ชื่อตารางใน trigger ผิด) | ตรวจพบทั้งสอง |

## ส่วนที่ 3: ข้อจำกัดที่ยังต้องทดสอบ / ยังไม่ได้พิสูจน์

### 3.1 ต้องรันบน PostgreSQL 17 จริง
1. สคริปต์ `schema.sql` รันผ่านจนจบ (syntax, ลำดับ, ฟังก์ชัน PL/pgSQL คอมไพล์ได้) และรันซ้ำบนฐานที่มีตารางแล้วต้องล้มเหลวและ ROLLBACK ทั้งหมดโดยไม่แตะข้อมูลเดิม
2. `salaries`: UPDATE/DELETE/TRUNCATE ถูกปฏิเสธ; การเพิ่มเงินเดือนใหม่ทำได้; `v_current_salary` ไม่นับ `effective_date` ในอนาคต
3. `users`/`employees`: DELETE และ TRUNCATE ถูกปฏิเสธ (รวม `TRUNCATE ... CASCADE`) และ trigger TRUNCATE ทำงานจริงกับทั้ง 11 ตาราง
4. สมุดรายวัน: INSERT เป็น POSTED ถูกปฏิเสธ, POST แบบไม่สมดุลถูกปฏิเสธ, แก้/ลบ/เพิ่ม lines หลัง POSTED ถูกปฏิเสธ, Reversal ที่ตรงกระจกผ่าน, Reversal ที่ไม่ตรงกระจกถูกปฏิเสธ, กลับรายการซ้ำถูกปฏิเสธ, ลบรายการ DRAFT ทำได้เมื่อลบ lines ก่อน
5. ความถูกต้องเมื่อทำงานพร้อมกัน: การเพิ่ม line ขณะอีก transaction กำลัง POST (พฤติกรรมของ `FOR SHARE`) ยังไม่ได้ทดสอบเลย
6. `project_assignments`: partial unique index (ปิดแล้วกลับเข้าโครงการเดิมได้, เปิดซ้อนไม่ได้)
7. CHECK ของ `payslips` และ `invoices` กับค่าจริงหลังปัดเศษ
8. View ทั้ง 5 ตัวให้ผลถูกต้องกับข้อมูลตัวอย่าง (โดยเฉพาะ `v_leave_balance` ข้ามปี และ `v_stock_balance`)
9. `GENERATED BY DEFAULT AS IDENTITY`: seed ที่ระบุ id เองต้อง `setval()` ให้ sequence ตามทัน
10. Timezone Asia/Bangkok ตั้งที่การเชื่อมต่อ (`options='-c timezone=Asia/Bangkok'`) ไม่ได้ตั้งใน SQL จึงต้องยืนยันว่า `CURRENT_DATE` ใน `v_current_salary` ตรงกับเวลาไทย
11. ประสิทธิภาพของดัชนีกับข้อมูล 55 พนักงาน (ยังไม่ได้วัด)

### 3.2 ข้อจำกัดเชิงออกแบบที่ยอมรับ (ไม่ใช่บั๊ก แต่ต้องรู้)
1. การป้องกันเป็นระดับ trigger: superuser/เจ้าของฐานข้อมูลปิด trigger หรือ DROP ได้ (กันความผิดพลาด ไม่ใช่กันผู้ดูแลที่ตั้งใจ)
2. การเก็บเต็มบาททำให้ VAT/ภาษี/ประกันสังคมคลาดเคลื่อนได้ราว 0.5 บาทต่อรายการ เทียบกับแบบมีสตางค์ ต้องกำหนดกฎปัดเศษ (รายบรรทัดหรือรายใบ) ให้ชัดใน Service และใช้ทุกที่เหมือนกัน
3. `approval_requests.entity_id`, `journal_entries.source_id` เป็น polymorphic reference ไม่มี FK ต้องตรวจที่ Service
4. ผลรวม `allocation_pct` ของโครงการที่ยังเปิดอยู่ ≤ 100 ตรวจที่ Service ไม่ได้บังคับที่ DB
5. Reversal เทียบความตรงกระจกระดับบัญชี ไม่เทียบรายมิติโครงการ (`project_id`) ในบรรทัด
6. การลงบัญชีอัตโนมัติจากใบแจ้งหนี้/ใบเสร็จ/เงินเดือน/จัดซื้อ, การปรับสถานะ `invoices` (PARTIAL/PAID/OVERDUE) และการปรับ `leave_requests` เมื่ออนุมัติ เป็นตรรกะที่ต้องเขียนใน Service ยังไม่มีใน Schema
7. ใบแจ้งหนี้ไม่มีตารางรายการบรรทัด (`invoice_items`) เก็บเป็นยอดรวมและคำอธิบาย
8. ไม่มี dependency ระหว่าง task สำหรับ Gantt (มีเฉพาะ start/due date)
9. ไม่มีการอ่านแล้ว/ยังไม่อ่านของ `announcements` (มีเฉพาะ `notifications`)

### 3.3 ยังไม่ได้ยืนยัน
1. ภาพ ER (Mermaid 7 ภาพ) ยังไม่ได้เรนเดอร์จริง ต้องเปิดดูใน VS Code/mermaid.live ว่าไม่มี syntax error
2. Python 3.15.2 รองรับ psycopg 3 / SQLAlchemy / FastAPI / pydantic / pytest หรือไม่ (รอผล `pip install --dry-run` ใน venv ของคุณ)
3. รูปแบบ JSON ของ `/summary` (5 ฟิลด์ตามสไลด์เท่านั้น), กฎเงินเดือน ณ วันสุดท้ายของเดือนใน Payroll และการบังคับล็อกอิน `salary:view` กับ `/summary` (ข้อ 2, 4, 5 จากรอบก่อน) ยังรอคำตอบ
