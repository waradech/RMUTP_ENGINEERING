# RMUTP ENGINEERING · ระบบ ERP จำลองเพื่อการศึกษา

ระบบ ERP ของบริษัทซอฟต์แวร์สมมติ "RMUTP ENGINEERING" สำหรับใช้ในรายวิชา **ไม่ใช่ระบบสำหรับดำเนินธุรกิจจริง** ข้อมูลบุคคล บริษัท และธุรกรรมทั้งหมดเป็นข้อมูลสมมติ ส่วนเงินเดือน ภาษี ประกันสังคม และค่าเสื่อมราคาเป็นการคำนวณแบบจำลอง

**สถานะ: ครบทั้งระบบ (รุ่น 1.0.0)**

| ส่วน | สถานะ |
|---|---|
| ฐานข้อมูล PostgreSQL 17 (Schema v0.4, 81 ตาราง) | ✅ ทดสอบจริงครบ 16/16 ข้อ |
| ข้อมูล Demo (พนักงาน 55 คน, บัญชีผู้ใช้ 58 บัญชี, 19 Role + ทุกโมดูล) | ✅ โหลดลงฐาน demo แล้ว |
| Part A: แกน Mini-ERP (สรุปพนักงาน, พนักงาน/เงินเดือน, โครงการ/มอบหมายงาน) + Login/RBAC + รูปโปรไฟล์ | ✅ |
| Part B ชุดที่ 1: เมนูตามสิทธิ์ + มุมมองลูกค้า, HRM, ลงเวลา (GPS จำลอง), การลา, Workflow อนุมัติกลาง, Payroll Simulator | ✅ |
| Part B ชุดที่ 2: งานในโครงการ (Milestones/Kanban/Gantt/Timesheets), CRM & Sales, บัญชีและการเงิน | ✅ |
| Part B ชุดที่ 3: จัดซื้อ, คลังสินค้า, ทรัพย์สิน, เอกสาร, Helpdesk, ประกาศ/แจ้งเตือน, Customer Portal, ผู้ดูแลระบบ, Executive Dashboard, รายงาน + CSV | ✅ |
| pytest ทั้งหมด (ฐาน `rmutp_engineering_test`) | ✅ 537/537 |
| Mutation Check (จงใจทำลายกติกาแล้วดูว่า pytest จับได้) | ✅ ชุด 1: 24/24 · ชุด 2: 28/28 · ชุด 3: 33/33 |
| ตรวจ JavaScript ใน headless Chrome ทุกหน้า (ไม่มี error/console error) + ไม่ล้นจอที่ 390px | ✅ |

## เทคโนโลยี

- **Backend:** Python 3.15.2, FastAPI, Psycopg 3 (ใช้ Parameterized Query โดยตรง ไม่ใช้ SQLAlchemy; เหตุผลอยู่ใน `docs/schema_changes_v0.4.md` หมายเหตุ B)
- **Frontend:** Jinja2 + HTML + CSS + Vanilla JavaScript ไม่มี framework และไม่โหลด library หรือ CDN จากภายนอก กราฟใน Dashboard/Gantt วาดเองด้วย SVG · ธีม **Dark Tactile Dashboard** (พื้นชาร์โคล + เขียวมรกต) ไอคอนเป็น Inline SVG จาก `frontend/templates/partials/icons.html` (Jinja macro + sprite ใช้ร่วมกับ JS)
- **Database:** PostgreSQL 17 (ห้ามใช้ SQLite) ตั้ง timezone เป็น Asia/Bangkok และเก็บเงินเป็น BIGINT บาทเต็มบาท
- **Test:** pytest ทดสอบกับฐาน PostgreSQL แยก (`rmutp_engineering_test`)

## โครงสร้างโปรเจกต์

```
RMUTP_ENGINEERING/
├── backend/
│   ├── app/
│   │   ├── main.py              FastAPI app (รุ่น 1.0.0) + security headers (CSP)
│   │   ├── config.py            อ่าน .env, สลับฐาน demo/test ด้วย APP_ENV, MEDIA_ROOT, STORAGE_ROOT
│   │   ├── db.py                การเชื่อมต่อ Psycopg 3 (timezone Asia/Bangkok, UTF8)
│   │   ├── money.py             ฟังก์ชันกลางเรื่องเงิน (Decimal + ROUND_HALF_UP)
│   │   ├── security.py          PBKDF2-SHA256, session token, cookie + CSRF, RBAC
│   │   ├── audit.py             บันทึก audit_logs
│   │   ├── media.py             รูปโปรไฟล์: ตรวจไฟล์อัปโหลด, URL รูป, ส่งไฟล์ /media/...
│   │   ├── clock.py             เวลาปัจจุบัน (Asia/Bangkok) แยกเป็น dependency ให้ pytest กำหนดเวลาได้
│   │   ├── workflow.py          Workflow อนุมัติกลาง (ผู้อนุมัติแต่ละขั้น, อนุมัติ/ไม่อนุมัติ/ส่งกลับ, อัปเดตเอกสารต้นทาง)
│   │   ├── payroll_calc.py      สูตรเงินเดือนจำลอง (OT, ประกันสังคม, ภาษีขั้นบันได)
│   │   ├── ledger.py            เลขที่เอกสาร + สมุดรายวันกลาง (DRAFT/POST/Reversal)
│   │   ├── stock.py             เคลื่อนไหวสต็อกกลาง (ล็อกต่อสินค้า/คลัง, ห้ามยอดติดลบ)
│   │   ├── schemas.py           Pydantic models
│   │   ├── routers/             auth, employees, projects, hr, attendance, leave, approvals, payroll, project_work, crm, finance,
│   │   │                        procurement, inventory, assets, documents, helpdesk, communications, portal, admin, dashboard, reports, pages
│   │   ├── templates/           Jinja2 ทุกหน้า + _dialogs.html (กล่องฟอร์มที่ใช้ร่วมกัน)
│   │   └── static/              css/app.css, js/*.js (หน้าละไฟล์ + api.js กลาง), img/avatar-fallback.svg
│   ├── tests/                   pytest 21 ไฟล์ (API + หน้าเว็บ + ความปลอดภัย + ทุกโมดูล)
│   ├── requirements.txt
│   ├── pytest.ini
│   └── .env.example
├── frontend/static/             ไฟล์รูปที่เสิร์ฟผ่าน /media/ (ต้องล็อกอิน)
│   ├── avatars/                 รูปโปรไฟล์เริ่มต้น E001.svg ... E055.svg
│   └── uploads/avatars/         รูปที่อัปโหลดผ่านหน้าเว็บ (ไม่ commit)
├── storage/                     ไฟล์เอกสารที่อัปโหลด (สร้างเมื่อใช้งาน, ไม่ commit)
├── sql/
│   ├── schema.sql               Schema v0.4
│   ├── seed.sql                 Role, Permission, ผังบัญชี, ปีงบประมาณ, Workflow ฯลฯ
│   ├── demo_data.sql            พนักงาน 55 คน, เงินเดือน, โครงการ, บัญชีผู้ใช้
│   ├── demo_modules_data.sql    ข้อมูลจำลองทุกโมดูลเสริม
│   ├── patches/                 patch สำหรับฐานที่สร้างก่อนแก้ไข
│   └── schema_v0.3_original.sql ต้นฉบับ v0.3 (อ้างอิง)
├── scripts/                     create_databases.sql, verify_schema.py, gen_demo_data.py, gen_demo_modules.py, gen_avatars.py
├── tests/db/                    ทดสอบ Schema บน PostgreSQL จริง + รายงานข้อมูล demo
├── docs/                        ER Diagram, Data Dictionary, Schema Change Log
└── MASTER_PROMPT.md             ข้อกำหนดของโครงการ
```

## การติดตั้ง (Windows)

ต้องมี Python 3.15 และ PostgreSQL 17 (มี `psql` ที่ `C:\Program Files\PostgreSQL\17\bin\psql.exe`) และ Google Chrome หรือ Edge สำหรับเปิดหน้าเว็บ

### 1. สร้าง virtual environment และติดตั้ง package

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

### 2. ตั้งค่าการเชื่อมต่อ

คัดลอก `backend/.env.example` ไปเป็น `.env` **ที่โฟลเดอร์รากของโปรเจกต์** แล้วใส่รหัสผ่าน PostgreSQL ของเครื่อง ห้าม commit ไฟล์ `.env` (มีอยู่ใน `.gitignore` แล้ว)

### 3. สร้างฐานข้อมูลและโหลดข้อมูล

ลำดับคือ `create_databases → schema → seed → demo_data → demo_modules_data` ต้องรันด้วย `psql` เพราะ `CREATE DATABASE` รันใน pgAdmin แบบหลายคำสั่งพร้อมกันไม่ได้

```powershell
$psql = 'C:\Program Files\PostgreSQL\17\bin\psql.exe'
& $psql -U postgres -d postgres -v ON_ERROR_STOP=1 -f scripts/create_databases.sql

# ฐาน demo (สำหรับใช้งาน/นำเสนอ)
& $psql -U postgres -d rmutp_engineering_demo -v ON_ERROR_STOP=1 -f sql/schema.sql
& $psql -U postgres -d rmutp_engineering_demo -v ON_ERROR_STOP=1 -f sql/seed.sql
& $psql -U postgres -d rmutp_engineering_demo -v ON_ERROR_STOP=1 -f sql/demo_data.sql
& $psql -U postgres -d rmutp_engineering_demo -v ON_ERROR_STOP=1 -f sql/demo_modules_data.sql

# ฐาน test (สำหรับ pytest): โหลดเฉพาะ schema ไม่ต้องมีข้อมูล
& $psql -U postgres -d rmutp_engineering_test -v ON_ERROR_STOP=1 -f sql/schema.sql
```

ทุกไฟล์รันใน transaction เดียว ถ้ามีข้อผิดพลาดจะ ROLLBACK ทั้งไฟล์ และไฟล์ข้อมูลจะไม่ยอมรันซ้ำบนฐานที่มีข้อมูลอยู่แล้ว

**ฐาน demo ที่โหลด `demo_data.sql` รุ่นก่อนมีรูปโปรไฟล์:** รัน `sql/patches/demo_001_profile_images.sql` หนึ่งครั้ง (รันซ้ำได้และไม่ทับรูปที่อัปโหลดแล้ว) ถ้าไฟล์รูปหายให้สร้างใหม่ด้วย `.venv\Scripts\python.exe scripts/gen_avatars.py`

**สำรองฐาน demo ก่อนซ้อมนำเสนอ:** การสาธิตจะเพิ่มข้อมูลลงฐาน demo จริง ถ้าต้องการกลับไปสภาพเดิมให้สำรองไว้ก่อน
```powershell
& 'C:\Program Files\PostgreSQL\17\bin\pg_dump.exe' -U postgres -Fc -f demo_backup.dump rmutp_engineering_demo
# คืนค่า: pg_restore -U postgres --clean --if-exists -d rmutp_engineering_demo demo_backup.dump
```

## เปิดใช้งาน

```powershell
cd C:\Users\USER\Downloads\RMUTP_ENGINEERING
.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

จากนั้นเปิด http://127.0.0.1:8000/ แล้วเข้าสู่ระบบด้วยบัญชี Demo (รหัสผ่าน `Demo@2026`) กด `Ctrl+C` เพื่อหยุดเซิร์ฟเวอร์

**หลังอัปเดตโค้ดต้องหยุดแล้วเปิดเซิร์ฟเวอร์ใหม่ทุกครั้ง** เพราะไฟล์ JS/CSS ถูกอ่านจากดิสก์ทันที แต่โค้ด Python ยังเป็นรุ่นเดิมจนกว่าจะรีสตาร์ต ตรวจรุ่นได้ที่ `/docs` หรือ `/openapi.json` (ต้องเป็น **1.0.0**) และ `/health` (ต้องเชื่อม `rmutp_engineering_demo`) ถ้าเมนูชุดที่ 3 ขึ้น 404 แปลว่ายังเป็นเซิร์ฟเวอร์รุ่นเก่า ระหว่างพัฒนาใช้ `--reload` ต่อท้ายคำสั่งได้

## หน้าเว็บทั้งหมด

เมนูด้านซ้ายจัดเป็นกลุ่มและแสดงเฉพาะหน้าที่บัญชีมีสิทธิ์ (สิทธิ์ตรวจที่ Backend อีกชั้น เปิด URL ตรงโดยไม่มีสิทธิ์จะได้หน้า 403) บัญชีลูกค้าเห็นเฉพาะกลุ่ม Customer Portal และถ้าเปิดหน้าภายในจะถูกพากลับ `/app/portal` ทุกหน้ารองรับจอมือถือ (เมนูพับเป็นปุ่ม "เมนู", ตารางกว้างเลื่อนในกรอบของตัวเอง)

| กลุ่มเมนู | URL | หน้าที่ |
|---|---|---|
| ผู้บริหาร | `/app/dashboard` | Executive Dashboard: KPI การเงิน/พนักงาน/โครงการ, กราฟรายรับ-รายจ่ายรายเดือน, สถานะโครงการ, Pipeline, การมาทำงาน, พนักงานตามแผนก, วันลา, คลัง ทรัพย์สิน เงินเดือน Helpdesk (กราฟ SVG) |
| แกน Mini-ERP | `/app/summary` | สรุปข้อมูลพนักงาน (หัวใจของโจทย์) `?emp_id=E023` |
| | `/app/employees` | รายชื่อพนักงาน รายละเอียด อัปโหลดรูปโปรไฟล์ เพิ่มพนักงาน ปรับฐานเงินเดือน |
| | `/app/projects` | โครงการ สร้างโครงการ มอบหมายพนักงาน เปลี่ยนสถานะ |
| บุคคลและเวลาทำงาน | `/app/hr` | ประวัติเปลี่ยนตำแหน่ง/ย้ายแผนก และบันทึกการย้าย `?emp_id=E023` |
| | `/app/attendance` | ลงเวลาเข้า-ออก (GPS จำลอง) และประวัติรายเดือน |
| | `/app/leave` | วันลาคงเหลือ ยื่นใบลา ร่าง/ส่ง/ยกเลิก |
| โครงการ ขาย และการเงิน | `/app/project-work` | Kanban, Gantt (SVG), Milestones, Timesheets `?project=P001` |
| | `/app/crm` | ลูกค้า ผู้ติดต่อ ประวัติการติดต่อ, Leads, Sales Pipeline, ใบเสนอราคา, สัญญา |
| | `/app/finance` | สมุดรายวัน, ลูกหนี้, เจ้าหนี้, เบิกค่าใช้จ่ายทั้งหมด, ผังบัญชี/ปีงบประมาณ, งบทดลอง |
| จัดซื้อ คลัง และทรัพย์สิน | `/app/procurement` | ใบขอซื้อ (PR), ใบสั่งซื้อ (PO), ใบรับสินค้า (GR รับบางส่วนได้) |
| | `/app/inventory` | สินค้าคงเหลือ (เตือนต่ำกว่าจุดสั่งซื้อ), เบิกจ่าย/รับเข้า/โอนย้าย, ความเคลื่อนไหว, ตรวจนับสต็อก |
| | `/app/assets` | ทะเบียนทรัพย์สิน ค่าเสื่อมราคาจำลอง ซ่อมบำรุง โอนย้าย จำหน่าย |
| Workflow และเอกสาร | `/app/approvals` | กล่องงานรออนุมัติ คำขอของฉัน ประวัติ `?request=14` (ทุกประเภท: ลา ขอซื้อ สั่งซื้อ เอกสาร ค่าใช้จ่าย ใบเสนอราคา ใบสำคัญจ่าย) |
| | `/app/expenses` | เบิกค่าใช้จ่ายของฉัน (พนักงานทุกคน) |
| | `/app/documents` | เอกสารและเวอร์ชัน อัปโหลด/ดาวน์โหลด ส่งอนุมัติ จัดเก็บ |
| บริการและการสื่อสาร | `/app/helpdesk` | Ticket แจ้งปัญหา ความคิดเห็น บันทึกภายในของทีมซัพพอร์ต |
| | `/app/communications` | ศูนย์แจ้งเตือนของฉัน และประกาศบริษัท (ปุ่ม "แจ้งเตือน" มุมขวาบนแสดงจำนวนที่ยังไม่อ่าน) |
| เงินเดือน (จำลอง) | `/app/payroll` | Payroll Simulator: รอบเงินเดือน สลิปทุกคน ค่าใช้จ่ายตามแผนก อัตราจำลอง |
| | `/app/payslips` | สลิปเงินเดือนของฉัน (เฉพาะรอบที่อนุมัติแล้ว) |
| รายงานและผู้ดูแลระบบ | `/app/reports` | รายงาน 16 รายการ กรองวันที่/แผนก/สถานะ ส่งออก CSV |
| | `/app/admin` | บัญชีผู้ใช้ (**สร้างบัญชีพนักงาน/ลูกค้า**, **รีเซ็ตรหัสผ่าน**, กำหนด Role, ปลดล็อก, ปิด/เปิดบัญชี), Role และสิทธิ์, Audit Log, ประวัติเข้าสู่ระบบ |
| Customer Portal | `/app/portal` | บริษัทของฉัน: สรุปยอด สิ่งที่รอดำเนินการ คำร้องล่าสุด |
| | `/app/portal-projects`, `-quotations`, `-invoices`, `-tickets` | โครงการและสัญญา, ใบเสนอราคา (ตอบรับ/ปฏิเสธ), ใบแจ้งหนี้และใบเสร็จ, คำร้องและ Ticket |
| อื่น ๆ | `/docs`, `/health` | เอกสาร API อัตโนมัติ (Swagger UI), ตรวจฐานที่เชื่อมและเขตเวลา |

## บัญชี Demo

**รหัสผ่านทุกบัญชี: `Demo@2026`** (ใช้เพื่อการสาธิตเท่านั้น ฐานข้อมูลเก็บเป็น PBKDF2-SHA256 600,000 รอบ)

| Role | Username | พนักงาน | เมนูหลักที่ใช้สาธิต |
|---|---|---|---|
| Super Admin | `superadmin` | E049 | ทุกหน้า ทุกฟอร์ม ดำเนินการแทนผู้อนุมัติได้ทุกขั้น |
| System Admin | `sysadmin` | E048 | ผู้ดูแลระบบ (บัญชีผู้ใช้ Role Audit Log), ประกาศ |
| CEO | `ceo` | E001 | Executive Dashboard, รายงาน, อนุมัติใบสำคัญจ่ายขั้นสุดท้าย, ดูได้ทุกโมดูล |
| HR Manager | `hr.manager` | E002 | สรุปพนักงาน เพิ่มพนักงาน ปรับเงินเดือน, อนุมัติใบลาขั้น HR, สร้างประกาศ |
| HR Staff | `hr.staff` | E003 | ดู/เพิ่มพนักงาน บันทึกการย้าย (ไม่เห็นเงินเดือน) |
| Payroll Officer | `payroll` | E005 | สร้าง/คำนวณรอบเงินเดือน แก้อัตราจำลอง |
| Finance Manager | `finance.manager` | E007 | POST/กลับรายการบัญชี, อนุมัติใบสั่งซื้อ ค่าใช้จ่าย ใบสำคัญจ่ายขั้น 1 รอบเงินเดือน |
| Accountant | `accountant` | E008 | สมุดรายวัน ใบแจ้งหนี้ รับเงิน เจ้าหนี้ ใบสำคัญจ่าย จ่ายค่าใช้จ่าย |
| Sales Manager | `sales.manager` | E011 | อนุมัติใบเสนอราคา, Pipeline |
| Sales Staff | `sales` | E012 | ลูกค้า Leads ใบเสนอราคา สัญญา |
| Project Manager | `pm` | E016 | โครงการ มอบหมายงาน Kanban Timesheet ทุกคน, เอกสารโครงการ |
| Team Leader | `teamlead` | E021 | อนุมัติใบลา/ค่าใช้จ่ายของลูกทีมขั้นหัวหน้างาน |
| Developer | `developer` | E023 | งานของตน, ลงเวลา, ลา, Timesheet |
| QA Tester | `qa` | E041 | งานของตน ลงเวลา ลา |
| Procurement Officer | `procurement` | E050 | จัดซื้อ (PR/PO), คลังสินค้า (ดู), รายงานจัดซื้อ |
| Warehouse Officer | `warehouse` | E052 | คลังสินค้า เบิกจ่าย โอนย้าย ตรวจนับ, รับสินค้าจาก PO |
| IT Support | `itsupport` | E046 | Helpdesk (ทุก Ticket + บันทึกภายใน), ทรัพย์สิน, ดูบัญชีผู้ใช้ |
| Employee | `employee` | E054 | ลงเวลา ลา เบิกค่าใช้จ่าย ดูเอกสาร แจ้ง Ticket (เห็นเฉพาะของตน) · ไม่มีสิทธิ์ Dashboard/คลัง/Admin |
| Customer | `customer01`, `customer02` | ลูกค้า C001 | Customer Portal ของ C001 เท่านั้น |
| Customer | `customer03` | ลูกค้า C002 | Customer Portal ของ C002 (ใช้สาธิตว่าดูข้อมูล C001 ไม่ได้) |

พนักงานคนอื่นใช้ username เป็นรหัสพนักงานตัวพิมพ์เล็ก เช่น `e004` ส่วนบัญชี `e038` (พ้นสภาพ) และ `e039` (พักงาน) ถูกปิดการใช้งาน

**ข้อมูล demo ที่ใช้สาธิตได้ทันที:**
- **หน้าสรุปพนักงาน:** E023 ดูแล 2 โครงการ มูลค่ารวม 8,300,000 บาท · E024 มีการมอบหมายที่ปิดแล้ว · E055 ยังไม่มีเงินเดือน (`base_salary = null`) · E054 มีเงินเดือนที่ยังไม่ถึงวันมีผล · E003 ไม่มีโครงการ
- **จัดซื้อ/คลัง:** PO-2026-004 รับสินค้าบางส่วนแล้ว (ยังค้างรับ หูฟัง 2, USB-C Hub 6), PR-2026-005 รออนุมัติ, สินค้า 15 รายการ มี 4 รายการต่ำกว่าจุดสั่งซื้อ, ใบตรวจนับ SC-2026-002 ปิดแล้ว
- **ทรัพย์สิน:** 20 รายการ ราคาทุน 959,100 บาท มูลค่าตามบัญชีจำลอง 278,268 บาท
- **Helpdesk/Portal:** Ticket 11 ใบ (C001 มี TK-C-2026-0007 และ 0009), ใบเสนอราคา QT-2026-011 รอลูกค้า C001 พิจารณา, C001 มียอดค้างชำระ 561,750 บาท (เกินกำหนด 1 ใบ)
- **คำขอรออนุมัติอื่น:** `ceo` (ใบสำคัญจ่าย #44), `sales.manager` (ใบเสนอราคา #24), `finance.manager` (ค่าใช้จ่าย #52)

## ขั้นตอนสาธิตสำหรับนำเสนอ (ประมาณ 20–25 นาที)

ใช้หน้าต่าง Chrome ปกติ 1 หน้าต่างและหน้าต่าง Incognito 1 หน้าต่าง เพื่อสลับบัญชีได้โดยไม่ต้องออกจากระบบบ่อย **ก่อนเริ่มให้รีสตาร์ตเซิร์ฟเวอร์และตรวจ `/openapi.json` ว่าเป็น 1.0.0**

1. **ภาพรวมผู้บริหาร (`ceo`)**: เปิด `/app/dashboard` อธิบาย KPI และกราฟ (กำไร = รายรับ − รายจ่าย จากสมุดรายวันที่ POST แล้ว) แล้วเปิด `/app/reports` เลือก "รายงานโครงการและมูลค่า" กดแสดงรายงานและส่งออก CSV (เปิดใน Excel ภาษาไทยไม่เพี้ยน)
2. **หัวใจของโจทย์ (`hr.manager`)**: `/app/summary?emp_id=E023` แสดง 5 ฟิลด์ตามสไลด์ แล้วลอง E055 (ไม่มีเงินเดือน) และ E003 (ไม่มีโครงการ) จากนั้นเปิด `/docs` เรียก `GET /employees/E023/summary`
3. **สิทธิ์ (RBAC)**: ล็อกอิน `hr.staff` ให้เห็นว่าไม่มีเมนูเงินเดือน และเปิด `/app/summary` ตรงได้หน้า 403 · ล็อกอิน `employee` เมนูเหลือเฉพาะงานของตนเอง
4. **การลาผ่าน Workflow**: `developer` ยื่นใบลา → `teamlead` อนุมัติขั้นหัวหน้างานใน `/app/approvals` → `hr.manager` อนุมัติขั้น HR → `developer` เห็นวันลาคงเหลือลดลง (ลองให้ `developer` อนุมัติคำขอของตนเองจะถูกปฏิเสธ)
5. **ขาย → บัญชี**: `sales` สร้างใบเสนอราคาแล้วส่งอนุมัติ → `sales.manager` อนุมัติ (สถานะ SENT) · ให้ดูว่ายอดแต่ละบรรทัดปัดแบบ ROUND_HALF_UP และคิด VAT จำลอง
6. **Customer Portal (`customer01`)**: เห็นเฉพาะข้อมูลบริษัท C001 → แท็บใบเสนอราคา กด "พิจารณา" ตอบรับ QT-2026-011 → แท็บคำร้อง กด "ส่งคำร้อง / เปิด Ticket"
7. **Helpdesk (`itsupport`)**: เปิด Ticket ที่ลูกค้าเพิ่งส่ง รับงาน (IN_PROGRESS) เขียนบันทึกภายใน 1 ข้อความ และตอบลูกค้า 1 ข้อความ → กลับไปที่ `customer01` จะเห็นเฉพาะคำตอบ ไม่เห็นบันทึกภายใน และมีแจ้งเตือนเพิ่มขึ้น
8. **การแยกข้อมูลลูกค้า (`customer03` = C002)**: เปิด Portal เห็นเฉพาะ C002 และถ้าเปลี่ยนเลข Ticket ใน API `/portal/tickets/{id}` เป็นของ C001 จะได้ 404
9. **จัดซื้อ → คลัง**: `warehouse` เปิด `/app/procurement` แท็บใบสั่งซื้อ → PO-2026-004 → รับสินค้าส่วนที่เหลือ (ลองกรอกเกินจำนวนค้างรับ ระบบจะปฏิเสธ) → `/app/inventory` ยอดคงเหลือเพิ่มและมีรายการในความเคลื่อนไหว · ลองเบิกจ่ายเกินยอดคงเหลือ ระบบปฏิเสธ (ห้ามสต็อกติดลบ)
10. **ใบสั่งซื้อใหม่**: `procurement` ออก PO แล้วส่งอนุมัติ → `finance.manager` อนุมัติใน `/app/approvals` → `procurement` กดส่งผู้ขาย → `warehouse` รับสินค้า
11. **ตรวจนับสต็อก**: `warehouse` เปิดใบตรวจนับ บันทึกจำนวนนับจริง แล้วปิดใบ ระบบสร้างรายการปรับยอด (ถ้าสต็อกเคลื่อนไหวหลังเปิดใบ ระบบจะไม่ยอมปิด ต้องเปิดใบใหม่)
12. **ทรัพย์สินและเอกสาร**: `itsupport` เปิดทรัพย์สิน 1 รายการ ดูค่าเสื่อมราคาจำลอง บันทึกซ่อมบำรุงหรือโอนย้าย · `pm` สร้างเอกสาร อัปโหลดไฟล์ PDF แล้วส่งอนุมัติ → `ceo` (หัวหน้างานของ pm) อนุมัติใน `/app/approvals` (ลองอัปโหลดไฟล์ .exe ที่เปลี่ยนชื่อเป็น .pdf จะถูกปฏิเสธเพราะตรวจเนื้อไฟล์จริง)
13. **บัญชีและการเงิน**: `accountant` สร้างสมุดรายวันแบบร่าง → `finance.manager` POST แล้วกลับรายการ (Reversal) ให้เห็นรายการกระจก · `/app/finance` แท็บงบทดลองต้องสมดุล
14. **เงินเดือนจำลอง**: `payroll` สร้างและคำนวณรอบเดือน → `finance.manager` อนุมัติ → พนักงานเห็นสลิปใน `/app/payslips`
15. **ผู้ดูแลระบบ (`superadmin`)**: `/app/admin` แท็บ Audit Log ให้เห็นทุกการเปลี่ยนแปลงที่ทำมาในขั้นก่อนหน้า (ใคร ทำอะไร ค่าเดิม/ค่าใหม่) และประวัติเข้าสู่ระบบ · ปิดบัญชี `qa` แล้วให้เห็นว่า session ของบัญชีนั้นถูกเพิกถอนทันที (เปิดคืนได้) · ลองแก้บัญชีของตนเอง ระบบไม่อนุญาต · กด **สร้างบัญชีผู้ใช้** (ข้อมูล demo พนักงานทุกคนมีบัญชีแล้ว จึงสาธิตบัญชีลูกค้า หรือเพิ่มพนักงานใหม่ใน `/app/employees` ก่อน) และ **รีเซ็ตรหัสผ่าน** แล้วเข้าสู่ระบบด้วยรหัสใหม่

## การทดสอบ

### pytest (API + หน้าเว็บ)

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest
```

- **ฐานที่ใช้:** pytest ตั้ง `APP_ENV=test` เอง จึงใช้ `rmutp_engineering_test` เท่านั้น และจะหยุดทันทีถ้าฐานนั้นมีข้อมูลอยู่แล้ว ไฟล์เอกสารที่อัปโหลดระหว่างทดสอบเขียนลงโฟลเดอร์ชั่วคราว
- **การล้างข้อมูล:** แต่ละ test รันใน transaction ที่ ROLLBACK เสมอ ตอนจบ session ตรวจด้วย connection ใหม่ว่าไม่มีข้อมูลค้าง
- **ผลล่าสุด:** 537 passed
- **ความครอบคลุม:**
  - **แกน:** 6 กรณีตามสไลด์อาจารย์ของ `/employees/{emp_id}/summary`, พนักงานไม่มีเงินเดือน, 401/403, POST ทุกตัว, `PATCH /projects/{id}/status`
  - **หน้าเว็บ:** cookie + CSRF, CSP, escape ข้อมูล, ชุดสี Dark Tactile (9 รหัสสี + rgba โปร่งของขาว/ดำ/มรกตเท่านั้น), ไอคอน SVG ทุก `<use>` มี symbol จริง, Sidebar พับได้/นาฬิกา/ค้นหาเมนู, Split Workspace, การ์ด/grid ไม่ล้นจอมือถือ, ไม่มี inline script/style, วงเล็บของไฟล์ JS ทุกไฟล์ (ไม่มี Node.js ในเครื่อง), เมนูตามสิทธิ์และมุมมองลูกค้า
  - **รูปโปรไฟล์:** อัปโหลด .jpg/.png/.webp, ปฏิเสธไฟล์ปลอม/SVG/เกิน 2 MB, path traversal, รูปสำรอง, URL ที่ API ส่งโหลดได้จริง
  - **ชุดที่ 1:** HRM, ลงเวลา (สาย/OT/ซ้ำ/ไม่รับพิกัดจาก client), การลา (วันทำงาน/ปีเดียว/ช่วงซ้อน), Workflow (ข้ามขั้น, ห้ามอนุมัติของตนเอง, ส่งกลับ, append-only), Payroll (เทียบค่าคำนวณมือ, ล็อกสลิปหลังอนุมัติ)
  - **ชุดที่ 2:** งานในโครงการและ Timesheet, CRM (ROUND_HALF_UP, VAT, Workflow ใบเสนอราคา, Lead → ลูกค้า), บัญชี (สมดุล, ปีงบประมาณที่ปิด, Reversal, AR/AP, ใบสำคัญจ่าย, เบิกค่าใช้จ่าย, งบทดลอง)
  - **ชุดที่ 3:** PR/PO ผ่าน Workflow, รับสินค้าบางส่วน/ห้ามเกินค้างรับ, ห้ามสต็อกติดลบ (รวมโอนย้าย), ตรวจนับ (ห้ามปิดหลังสต็อกเคลื่อนไหว), ค่าเสื่อมราคา, เอกสาร (ตรวจเนื้อไฟล์, 10 MB, path traversal และลิงก์/junction ที่ชี้ออกนอก storage), Helpdesk (บันทึกภายใน, ลำดับสถานะ, แจ้งเตือน), Portal (ลูกค้าต่างบริษัทได้ 404 ทุก endpoint), Admin (ห้ามแก้บัญชีตนเอง, ปิดบัญชีเพิกถอน session, Role ลูกค้า), Dashboard, รายงาน (สิทธิ์ราย module, CSV BOM, กัน Formula Injection, Audit การส่งออก)
- **Mutation Check:** จงใจแก้โค้ดให้ผิดทีละจุด (เช่น ตัดการตรวจรับเกินค้างรับ, ตัดเงื่อนไขห้ามติดลบ, ตัดตัวกรอง customer_id ใน Portal, ตัดการตรวจ path) แล้วรัน pytest ทุกจุดต้องมี test ล้ม ผล: ชุด 1 24/24, ชุด 2 28/28, ชุด 3 33/33

### ทดสอบ Schema บน PostgreSQL จริง

```powershell
powershell -ExecutionPolicy Bypass -File tests/db/run_db_tests.ps1     # ข้อ 1-15 ของ Change Log ส่วนที่ 5
.venv\Scripts\python.exe scripts/verify_schema.py                     # Static Verification ของ Schema กับเอกสาร
```

## API ทั้งหมด

**การยืนยันตัวตน:** API client ส่ง `Authorization: Bearer <access_token>` ส่วนหน้าเว็บใช้ cookie และต้องแนบ `X-CSRF-Token` ทุกคำขอที่เปลี่ยนข้อมูล `CORE_API_REQUIRE_AUTH=true` (ค่าเริ่มต้น) บังคับล็อกอินทุก endpoint ของแกน ตั้งเป็น `false` ได้เฉพาะตอนสาธิตตามสไลด์ที่เรียก API แกนโดยไม่ล็อกอิน ส่วน API ส่วน B **บังคับล็อกอินเสมอ** ทุกการเปลี่ยนแปลงบันทึก Audit Log

### แกน Mini-ERP

| Method | Path | สิทธิ์ | หมายเหตุ |
|---|---|---|---|
| POST | `/auth/login` | – | คืน token และตั้ง session cookie (HttpOnly) |
| POST | `/auth/logout` | ล็อกอิน | เพิกถอน session |
| GET | `/auth/me` | ล็อกอิน | ผู้ใช้ปัจจุบัน Role และสิทธิ์ |
| GET | `/employees` | `employee:view` | ส่ง `position`/`department` เป็นชื่อ (กรอง `q`, `dept_id`, `status`) พร้อม `profile_image_path`/`profile_image_url` |
| GET | `/employees/{emp_id}` | `employee:view` | url รูปเป็น null เมื่อไม่มีรูปหรือไฟล์หาย |
| PUT | `/employees/{emp_id}/profile-image?filename=...` | `employee:update` | .jpg/.png/.webp ไม่เกิน 2 MB ตรวจนามสกุล, Content-Type และลายเซ็นไฟล์ให้ตรงกัน |
| GET | `/media/avatars/...`, `/media/uploads/avatars/...` | ล็อกอิน | ไฟล์รูปโปรไฟล์ |
| POST | `/employees` | `employee:create` | รับ `position` เป็นชื่อแล้วแมปเป็น `position_id` |
| POST | `/employees/{emp_id}/salaries` | `salary:create` | เพิ่มประวัติใหม่ (ไม่เขียนทับ) ปัดบาทเต็มแบบ ROUND_HALF_UP |
| GET | `/employees/{emp_id}/summary` | `salary:view` | 5 ฟิลด์ตามสไลด์: `emp_id`, `full_name`, `base_salary`, `projects`, `total_project_value` |
| POST | `/projects` | `project:create` | |
| POST | `/projects/{project_id}/members` | `project:create` | ห้ามเข้าโครงการที่ปิดแล้ว และ `allocation_pct` ที่เปิดอยู่รวมไม่เกิน 100 |
| PATCH | `/projects/{project_id}/status` | `project:update` | COMPLETED/CANCELLED ปิด `end_date` ของการมอบหมายที่เปิดอยู่ให้อัตโนมัติ |
| GET | `/projects`, `/projects/{id}`, `/customers` | `project:view` | |
| GET | `/departments`, `/positions` | `employee:view` | |

### ส่วน B ชุดที่ 1: HRM เวลาทำงาน การลา Workflow Payroll

| Method | Path | สิทธิ์ | หมายเหตุ |
|---|---|---|---|
| GET | `/employees/{emp_id}/history` | `employee:view` | ประวัติตำแหน่ง/แผนก (`salary_history` = null ถ้าไม่มี `salary:view`) |
| POST | `/employees/{emp_id}/transfers` | `employee:update` | `position_id` และ/หรือ `dept_id`, `effective_date` (ไม่อนาคต และหลังประวัติล่าสุด) |
| GET | `/attendance/today` | `attendance:view` | กะทำงาน รายการวันนี้ และสถานที่จำลอง |
| POST | `/attendance/check-in`, `/attendance/check-out` | `attendance:create` | `{"location_code": "HQ" / "CLIENT_SITE" / "REMOTE"}` Backend สร้างพิกัดจำลองเอง |
| GET | `/attendance?month=YYYY-MM` | `attendance:view` / `attendance:report` (`emp_id`, `all=true`) | สรุปมา/สาย/ขาด/ลา/OT |
| GET | `/leave/types`, `/leave/balances` | `leave:view` | วันคงเหลือจาก `v_leave_balance` + วันรออนุมัติ |
| GET | `/leave/requests?scope=mine/all` | `leave:view` / `leave:report` | |
| POST | `/leave/requests` | `leave:create` | `submit=false` = ร่าง; ใบลาต้องอยู่ในปีเดียว |
| POST | `/leave/requests/{id}/submit`, `/cancel` | เจ้าของใบลา | ส่งร่าง/ส่งใหม่, ยกเลิกร่างหรือรออนุมัติ |
| GET | `/approvals/inbox`, `/approvals/mine`, `/approvals/history` | บัญชีพนักงาน | Inbox = คำขอที่บัญชีนี้เป็นผู้อนุมัติของขั้นปัจจุบัน |
| GET | `/approvals/{id}` | ผู้ขอ, ผู้อนุมัติ, ผู้เคยดำเนินการ, ผู้บริหาร | ลำดับขั้น + ประวัติ `approval_actions` |
| POST | `/approvals/{id}/actions` | ผู้อนุมัติของขั้นปัจจุบัน | `{"action": "APPROVE" / "REJECT" / "RETURN", "comment": ...}` (REJECT/RETURN ต้องมีเหตุผล) |
| GET · PUT | `/payroll/settings` · `/payroll/settings/{key}`, `/payroll/tax-brackets` | `payroll:view` · `payroll:update` | อัตราจำลองและขั้นภาษี |
| GET/POST | `/payroll/runs`, `/payroll/runs/{id}` | `payroll:view` / `payroll:create` | สร้างรอบ DRAFT ได้ไม่เกินเดือนปัจจุบัน |
| POST | `/payroll/runs/{id}/calculate` | `payroll:create` | คำนวณซ้ำได้จนกว่าจะอนุมัติ |
| POST | `/payroll/runs/{id}/approve`, `/pay` | `payroll:approve` | → APPROVED → PAID_SIMULATED (ผู้สร้างรอบอนุมัติเองไม่ได้) |
| GET | `/payroll/my-payslips`, `/payroll/payslips/{id}` | ของตนเอง / `payroll:view` | |

### ส่วน B ชุดที่ 2: งานในโครงการ CRM บัญชี

| Method | Path | สิทธิ์ | หมายเหตุ |
|---|---|---|---|
| GET | `/work/projects`, `/projects/{id}/work` | `task:view` | มี `project:view` เห็นทุกโครงการ ไม่เช่นนั้นเฉพาะที่เป็นสมาชิก |
| POST/PATCH | `/projects/{id}/milestones`, `/milestones/{id}` | `project:update` | DONE บันทึกวันที่เสร็จอัตโนมัติ |
| POST · PATCH · DELETE | `/projects/{id}/tasks` · `/tasks/{id}` | `task:create` · `task:update` · `task:delete` | ผู้รับผิดชอบต้องเป็นสมาชิก; ลบ = soft delete |
| GET · POST · PATCH · DELETE | `/projects/{id}/timesheets` · `/timesheets` · `/timesheets/{id}` | `task:view` · `task:update` | ช่วงละ 0.25 ชม., ไม่เกิน 24 ชม./วัน, แก้ได้ภายใน 14 วัน |
| GET/POST/PATCH | `/crm/customers` (+`/contacts`, `/interactions`), `/crm/contacts/{id}` | `crm:view/create/update/delete` | ผู้ติดต่อหลักมีได้คนเดียว |
| GET/POST/PATCH | `/crm/leads`, `/crm/leads/{id}/convert` | `crm:*` | แปลงเป็นลูกค้า + Opportunity |
| GET/POST/PATCH | `/crm/opportunities` | `crm:*` | Pipeline ตามขั้น + มูลค่าถ่วงน้ำหนัก |
| GET/POST/PUT | `/crm/quotations` | `crm:*` | ยอด = Σ ปัด(จำนวน x ราคา) + VAT จำลอง |
| POST | `/crm/quotations/{id}/submit`, `/result` | `crm:create` / `crm:update` | Workflow QUOTATION → SENT → ACCEPTED / REJECTED / EXPIRED |
| GET/POST/PATCH | `/crm/contracts` | `crm:*` | DRAFT → ACTIVE → COMPLETED/TERMINATED |
| GET | `/finance/accounts`, `/fiscal-years`, `/trial-balance`, `/summary` | `finance:view` | ยอดจากรายการ POSTED เท่านั้น |
| GET/POST/PUT/DELETE | `/finance/journals` | `finance:view/create/update` | แก้/ลบได้เฉพาะ DRAFT |
| POST | `/finance/journals/{id}/post`, `/reverse` | `finance:approve` | ผู้สร้าง POST เองไม่ได้; Reversal แบบกระจก กลับซ้ำไม่ได้ |
| GET/POST | `/finance/invoices` (+`/issue`, `/cancel`), `/finance/receipts` | `finance:*` | ยอดค้างจาก `v_ar_balance`; รับเงินเกินยอดค้างไม่ได้ |
| GET/POST | `/finance/bills`, `/finance/payment-vouchers` (+`/resubmit`) | `finance:*` | Workflow PAYMENT (การเงิน → CEO) แล้วลงบัญชี |
| GET/POST/PUT | `/finance/expenses` (+`/submit`, `/pay`), `/finance/expense-accounts` | บัญชีพนักงาน / `finance:create` | Workflow EXPENSE (หัวหน้างาน → ผู้จัดการการเงิน); ผู้เบิกจ่ายให้ตนเองไม่ได้ |

### ส่วน B ชุดที่ 3: จัดซื้อ คลัง ทรัพย์สิน เอกสาร Helpdesk สื่อสาร Portal Admin Dashboard รายงาน

| Method | Path | สิทธิ์ | หมายเหตุ |
|---|---|---|---|
| GET | `/procurement/catalog`, `/procurement/suppliers` | `procurement:view` หรือ `create` | รายการสินค้าและผู้ขาย |
| GET/POST/PUT | `/procurement/requisitions`, `/{pr_id}` | `procurement:create` (ของตนเอง) / `procurement:view` (ทั้งหมด) | แก้ได้เฉพาะ DRAFT/RETURNED |
| POST | `/procurement/requisitions/{id}/submit`, `/cancel` | ผู้ขอ | Workflow PURCHASE_REQ: หัวหน้างาน → ฝ่ายจัดซื้อ |
| GET/POST/PUT | `/procurement/purchase-orders`, `/{po_id}` | `procurement:view` / `procurement:update` | อ้าง PR ที่อนุมัติแล้วได้; ยอดบรรทัด ROUND_HALF_UP + VAT |
| POST | `/procurement/purchase-orders/{id}/submit`, `/send`, `/cancel` | `procurement:update` | Workflow PURCHASE_ORDER: ผู้จัดการการเงิน → APPROVED → SENT |
| GET · POST | `/procurement/goods-receipts` · `/procurement/purchase-orders/{id}/receipts` | `procurement:view` · `inventory:create` | รับบางส่วนได้ ห้ามเกินจำนวนค้างรับ; PO เป็น PARTIAL_RECEIVED/RECEIVED และสต็อกเข้าในรายการเดียวกัน |
| GET | `/inventory/items`, `/inventory/lookups` | `inventory:view` | ยอดจาก `v_stock_balance` + มูลค่า + เตือนต่ำกว่าจุดสั่งซื้อ |
| POST | `/inventory/items` | `inventory:create` | เพิ่มสินค้าใหม่ |
| GET · POST | `/inventory/movements` | `inventory:view` · `inventory:create` | เบิกจ่าย/รับเข้า (append-only) ห้ามยอดติดลบ (ล็อกต่อสินค้า/คลัง) |
| POST | `/inventory/transfers` | `inventory:create` | โอนระหว่างคลัง (ออก + เข้า ใน transaction เดียว) |
| GET/POST | `/inventory/counts`, `/{count_id}` | `inventory:view` / `inventory:update` | เปิดใบตรวจนับ (ถ่ายยอดระบบ ณ ตอนเปิด) |
| PUT · POST | `/inventory/counts/{id}/lines` · `/close` | `inventory:update` | ปิดใบสร้าง ADJUST_IN/OUT ตามผลต่าง; ปฏิเสธถ้าสต็อกเคลื่อนไหวหลังเปิดใบ |
| GET | `/assets`, `/assets/lookups`, `/assets/{id}` | `asset:view` | ค่าเสื่อมราคาเส้นตรงจำลอง + ประวัติซ่อม/โอน |
| POST | `/assets` | `asset:create` | เลขทรัพย์สินอัตโนมัติ |
| POST | `/assets/{id}/maintenance`, `/transfers`, `/dispose` | `asset:update` | โอนย้ายบันทึกประวัติผู้ถือ/แผนกเดิม → ใหม่ |
| GET/POST | `/documents`, `/documents/{id}` | `document:view` / `document:create` | |
| PUT | `/documents/{id}/versions?filename=...` | `document:create` (ของตนเอง) / `document:update` | .pdf .docx .xlsx .pptx .png .jpg .txt .csv ≤ 10 MB ตรวจเนื้อไฟล์จริง ระบบตั้งชื่อไฟล์เอง |
| GET | `/documents/versions/{id}/download` | `document:view` | attachment + nosniff + CSP sandbox; ตรวจว่าพาธอยู่ใน STORAGE_ROOT |
| POST | `/documents/{id}/submit` · `/archive` | เจ้าของ · `document:approve` | Workflow DOCUMENT: หัวหน้างาน |
| GET/POST | `/helpdesk/tickets`, `/{id}` | `helpdesk:view` / `helpdesk:create` | ผู้แจ้งเห็นของตน; `helpdesk:update` เห็นทุกใบและบันทึกภายใน |
| POST · PATCH | `/helpdesk/tickets/{id}/comments` · `/helpdesk/tickets/{id}` | `helpdesk:view` · `helpdesk:update` | OPEN → IN_PROGRESS → WAITING → RESOLVED → CLOSED; แจ้งเตือนผู้แจ้ง |
| POST | `/helpdesk/tickets/{id}/close` | ผู้แจ้ง (เมื่อ RESOLVED) / ทีมซัพพอร์ต | |
| GET · POST | `/announcements` | `announcement:view` · `announcement:create` | ทั้งบริษัท/รายแผนก, ปักหมุด, วันหมดอายุ; สร้างแล้วแจ้งเตือนกลุ่มเป้าหมาย |
| GET | `/notifications`, `/notifications/unread-count` | ทุกบัญชี | เห็นเฉพาะของตนเอง |
| POST | `/notifications/{id}/read`, `/notifications/read-all` | ทุกบัญชี | ของผู้อื่นได้ 404 |
| GET | `/portal/summary`, `/projects`, `/quotations`, `/contracts`, `/invoices`, `/tickets`, `/tickets/{id}` | `portal:view` (บัญชีลูกค้า) | กรองด้วย `customer_id` ของบัญชีเสมอ ข้อมูลบริษัทอื่นได้ 404; ไม่เห็นใบเสนอราคาร่างหรือบันทึกภายใน |
| POST | `/portal/quotations/{id}/respond` | `portal:create` | ตอบรับ/ปฏิเสธใบเสนอราคาที่ SENT และยังไม่หมดอายุ |
| POST | `/portal/tickets`, `/portal/tickets/{id}/comments`, `/close` | `portal:create` | เปิด/ตอบกลับ/ยืนยันปิดคำร้องของบริษัทตน |
| GET | `/admin/users`, `/admin/audit-logs`, `/admin/login-history` | `admin_user:view` · `audit:view` | กรองและแบ่งหน้า |
| GET | `/admin/users/options` | `admin_user:create` | ตัวเลือกฟอร์มสร้างบัญชี: พนักงานที่ยังไม่มีบัญชี (ไม่รวมพ้นสภาพ) พร้อมแผนก, ลูกค้า, Role |
| POST | `/admin/users` | `admin_user:create` + `admin_role:update` | สร้างบัญชี `{username, password, emp_id \| customer_id, role_codes}` ผูกพนักงานหรือลูกค้าอย่างใดอย่างหนึ่ง; username `a-z 0-9 . _ -` 3-50 ตัวไม่ซ้ำ (ไม่สนตัวพิมพ์); รหัสผ่าน 8-128 ตัว มีตัวอักษร+ตัวเลข ไม่มีชื่อผู้ใช้; พนักงานต้องมีอยู่จริง ยังไม่มีบัญชี และไม่พ้นสภาพ; hash PBKDF2-SHA256 แบบเดียวกับการเข้าสู่ระบบ; users + user_roles + Audit (ไม่มีรหัสผ่าน) ใน transaction เดียว |
| POST | `/admin/users/{id}/reset-password` | `admin_user:update` | `{password}` ตั้ง hash ใหม่ ปลดล็อก และเพิกถอน session เดิมทั้งหมด; ห้ามรีเซ็ตบัญชีตนเอง และเฉพาะ SUPER_ADMIN รีเซ็ตบัญชี SUPER_ADMIN ได้ |
| PUT | `/admin/users/{id}/roles` | `admin_role:update` | ห้ามแก้บัญชีตนเอง; Role SUPER_ADMIN/SYSTEM_ADMIN ให้ได้เฉพาะ SUPER_ADMIN; บัญชีลูกค้ามีได้เฉพาะ CUSTOMER |
| POST | `/admin/users/{id}/unlock`, `/deactivate`, `/activate` | `admin_user:update` | ปิดบัญชีแล้วเพิกถอน session ทันที; เปิดบัญชีพนักงานที่พ้นสภาพไม่ได้ |
| GET | `/dashboard/executive?year=` | `dashboard:report` | KPI + ข้อมูลกราฟทั้งหมด |
| GET | `/reports`, `/reports/{key}` | `report:view` + สิทธิ์ของโมดูลนั้น | 16 รายงาน (ด้านล่าง) กรอง `date_from`, `date_to`, `dept_id`, `status` |
| GET | `/reports/{key}/export` | `report:report` | CSV UTF-8 BOM, กัน Formula Injection (`= + - @` ถูกเติม `'`), บันทึก Audit |

**รายงาน 16 รายการ:** พนักงาน, เงินเดือนปัจจุบัน, การเข้างาน, การลา, เงินเดือนรายเดือนตามแผนก (จำลอง), โครงการและมูลค่า, การจัดสรรพนักงาน, งานที่ยังไม่เสร็จ, ยอดขาย (ใบเสนอราคา), ลูกค้า, รายรับรายจ่ายตามบัญชี (จำลอง), ลูกหนี้คงค้าง, การจัดซื้อ, คลังสินค้า, ทรัพย์สิน, Helpdesk (XLSX/PDF ไม่ได้ทำเพราะต้องติดตั้ง library เพิ่ม CSV เปิดด้วย Excel ได้ทันที)

**หมายเหตุชื่อตาราง:** โจทย์เรียก `expense_claims`, `stock_movements`, `stock_takes` แต่ Schema v0.4 ใช้ `expenses`, `stock_transactions`, `stock_counts` ซึ่งมีคอลัมน์ครบอยู่แล้ว จึงใช้ตารางเดิมโดยไม่เปลี่ยน Schema

**Workflow อนุมัติกลาง (ตาราง `approval_workflow_steps`):**

| ประเภท | ขั้นที่ 1 | ขั้นที่ 2 |
|---|---|---|
| ใบลา (LEAVE) | หัวหน้างาน | HR Manager |
| ใบขอซื้อ (PURCHASE_REQ) | หัวหน้างาน | Procurement Officer |
| ใบสั่งซื้อ (PURCHASE_ORDER) | Finance Manager | – |
| เอกสาร (DOCUMENT) | หัวหน้างาน | – |
| ค่าใช้จ่าย (EXPENSE) | หัวหน้างาน | Finance Manager |
| ใบเสนอราคา (QUOTATION) | Sales Manager | – |
| ใบสำคัญจ่าย (PAYMENT) | Finance Manager | CEO |

ขั้นหัวหน้างานถูกข้ามเมื่อผู้ขอไม่มีหัวหน้า ห้ามอนุมัติคำขอของตนเอง Super Admin ดำเนินการแทนได้ทุกขั้น

**Payroll Simulator (จำลองเพื่อการศึกษา ไม่ใช่ระบบยื่นภาษีหรือจ่ายเงินจริง):** ฐานเงินเดือนคือ `salaries` ล่าสุดที่มีผลไม่เกินวันสุดท้ายของเดือน · คำนวณเฉพาะพนักงานที่ไม่พักงานและยังไม่พ้นสภาพ · OT = ฐาน ÷ ชั่วโมงต่อเดือน × ตัวคูณ · ประกันสังคมจำกัดฐานค่าจ้างและเพดาน · ภาษีขั้นบันไดจากเงินได้สุทธิต่อปี ÷ 12 · ตรวจกับสลิป 155 ใบในฐาน demo ได้ตรงทุกใบ

## ความปลอดภัยที่มี (ระดับระบบสาธิต ไม่ได้ผ่านมาตรฐาน Production)

- **รหัสผ่าน:** PBKDF2-SHA256 และล็อกบัญชีชั่วคราวเมื่อเข้าสู่ระบบผิด 5 ครั้ง (ผู้ดูแลปลดล็อกได้)
- **บันทึกการใช้งาน:** ประวัติการเข้าสู่ระบบ และ Audit Log ของทุกการเปลี่ยนแปลงข้อมูลทุกโมดูล รวมถึงการส่งออกรายงาน
- **Session:** ฐานข้อมูลเก็บเฉพาะ hash ของ token, cookie เป็น HttpOnly + SameSite=Lax, คำขอที่เปลี่ยนข้อมูลผ่าน cookie ต้องมี CSRF token, ปิดบัญชีแล้ว session ถูกเพิกถอนทันที
- **สิทธิ์ (RBAC):** ตรวจที่ Backend ทุกคำขอ ทั้ง API และหน้าเว็บ ข้อมูลที่เป็น "ของตนเอง" (ใบลา Ticket สลิป ค่าใช้จ่าย แจ้งเตือน) ตรวจเจ้าของทุกครั้ง
- **Customer Portal:** ไม่รับ `customer_id` จากผู้ใช้ ใช้ค่าจากบัญชีที่ล็อกอินเท่านั้น ข้อมูลของบริษัทอื่นตอบ 404 (ไม่บอกว่ามีอยู่) และบัญชีลูกค้าเรียก API ภายในไม่ได้
- **SQL Injection:** ทุก query ใช้ parameter และรหัสที่ผิดรูปแบบได้ 404 ทันที
- **หน้าเว็บ:** Content-Security-Policy (`script-src 'self'`) ไม่มี inline script และไม่มี CDN ข้อมูลใส่ลงหน้าด้วย `textContent`
- **ไฟล์อัปโหลด:** รูปโปรไฟล์รับเฉพาะ JPG/PNG/WEBP ≤ 2 MB, เอกสาร ≤ 10 MB ตรวจเนื้อไฟล์จริง (ไม่เชื่อนามสกุล) ระบบตั้งชื่อไฟล์เอง ตอนดาวน์โหลดตรวจซ้ำว่าพาธ (รวมลิงก์/junction) อยู่ในโฟลเดอร์ที่กำหนด และส่งเป็น attachment พร้อม CSP แบบ `sandbox`
- **CSV:** กัน Formula Injection ในทุกเซลล์ที่ส่งออก
- **กติกาในฐานข้อมูล:** Trigger บังคับซ้ำอีกชั้น เช่น เงินเดือน append-only, ห้ามลบพนักงาน/ผู้ใช้, กติกาสมุดรายวัน, `approval_actions` append-only, ล็อกสลิปหลังรอบเงินเดือนอนุมัติ, CHECK สถานะ Ticket และขนาดไฟล์เอกสาร
- **การแข่งกัน (Race condition):** เลขที่เอกสารและการเคลื่อนไหวสต็อกใช้ advisory lock จึงไม่ออกเลขซ้ำและไม่ติดลบเมื่อมีคำขอพร้อมกัน
- **เปิดใช้ผ่าน HTTPS:** cookie ตั้ง `secure=False` เพราะระบบสาธิตรันบน http://127.0.0.1 ต้องเปลี่ยนเป็น `True` ใน `backend/app/routers/auth.py`

## ข้อจำกัดที่ทราบ

- แจ้งเตือนอยู่ในเว็บไซต์เท่านั้น (ไม่ส่ง Email/LINE ที่มีค่าใช้จ่าย)
- เอกสารในข้อมูล demo เป็นข้อมูลเมตาเท่านั้น ไม่มีไฟล์จริง กดดาวน์โหลดจะได้ข้อความแจ้งว่าไม่มีไฟล์ (เอกสารที่อัปโหลดใหม่ดาวน์โหลดได้ปกติ)
- รายงานส่งออกเป็น CSV เท่านั้น
- ตัวเลขทั้งหมด (การเงิน ภาษี ประกันสังคม ค่าเสื่อมราคา) เป็นการคำนวณแบบจำลองเพื่อการศึกษา

## เอกสารประกอบ

- `docs/er_diagram.md`: ER Diagram (Mermaid 7 ภาพ, 149 Foreign Key)
- `docs/database_dictionary.md`: Data Dictionary รายคอลัมน์ 81 ตาราง
- `docs/schema_changes_v0.4.md`: การเปลี่ยนแปลง การตัดสินใจ ผลทดสอบจริง และข้อจำกัด
