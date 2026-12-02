SET client_encoding = 'UTF8';   -- must be the first statement, before any Thai text in this file
-- =====================================================================
-- RMUTP ENGINEERING | sql/demo_data.sql | ข้อมูลจำลองสำหรับสาธิต (Schema v0.4)
-- สถานะ: สร้างแล้ว ยังไม่ได้รันบนฐานข้อมูลใด (รอเจ้าของโครงการตรวจ)
-- ลำดับ: sql/schema.sql -> sql/seed.sql -> sql/demo_data.sql   (ต้องรัน seed.sql ก่อน)
-- วิธีรัน: psql -d rmutp_engineering_demo -X -v ON_ERROR_STOP=1 -f sql/demo_data.sql
-- ไฟล์นี้สร้างด้วยสคริปต์ (gen_demo_data.py) ถ้าสร้างใหม่ password hash จะเปลี่ยนเพราะ salt สุ่มใหม่
--
-- ข้อมูลทั้งหมดเป็นข้อมูลสมมติ: ชื่อบุคคล บริษัทลูกค้า ที่อยู่ เลขภาษี อีเมล (.test) และเบอร์โทร ไม่ใช่ข้อมูลจริง
-- เนื้อหา: แผนก 9, ตำแหน่ง 23, ลูกค้า 10, พนักงาน 55 (E001-E055), ประวัติตำแหน่ง/แผนก, ประวัติเงินเดือน,
--         โครงการ 10 (P001-P010), การมอบหมายงาน, บัญชีผู้ใช้ 58 (พนักงาน 55 + ลูกค้า 3), user_roles
-- Edge case ที่ตั้งใจใส่:
--   * E055 (Intern) ยังไม่มีเงินเดือน -> /summary ต้องได้ base_salary = null
--   * E054 มีเงินเดือนที่มีผลงวดถัดไปเท่านั้น -> v_current_salary ยังไม่มีแถว (base_salary = null)
--   * E023 ปรับเงินเดือน 3 ครั้ง (เลื่อนตำแหน่ง) และ E002 4 ครั้ง; พนักงานส่วนใหญ่มี 2-3 รายการ
--   * E023 รับผิดชอบ 2 โครงการที่ยังเปิด (P001, P004) -> projects 2 รายการ
--   * E024 มีประวัติการมอบหมายที่ปิดแล้ว 2 รายการ (P010, P001) + ยังเปิด 1 (P002)
--   * โครงการ COMPLETED (P003, P010) / CANCELLED (P006) มีเฉพาะการมอบหมายที่ปิดแล้ว (trigger H2)
--   * P004 ACTIVE แต่เลยวันสิ้นสุดแล้ว -> "โครงการล่าช้า"; P009 โครงการภายใน (ไม่มีลูกค้า, มูลค่า 0)
--   * E038 TERMINATED (บัญชีปิด), E039 SUSPENDED (บัญชีปิด); HR/การเงิน/ขายส่วนใหญ่ไม่มีโครงการ -> projects = []
-- บัญชี Demo: ทุก Role มีอย่างน้อย 1 บัญชี และมีผู้ดูแลระบบ 2 บัญชี (superadmin, sysadmin)
--   รหัสผ่าน Demo ทุกบัญชี: Demo@2026  (ใช้เพื่อการสาธิตเท่านั้น ไม่ใช่รหัสผ่านจริง)
--   password_hash รูปแบบ pbkdf2_sha256$600000$<salt_base64>$<hash_base64> (hashlib.pbkdf2_hmac ของ Python stdlib)
--   Backend ต้องตรวจรหัสผ่านด้วยรูปแบบเดียวกันนี้
-- =====================================================================
BEGIN;

-- ตรวจเงื่อนไขก่อนเริ่ม: ต้องรัน seed.sql แล้ว และยังไม่มีข้อมูล demo
DO $$
BEGIN
  IF (SELECT count(*) FROM roles) <> 19 THEN RAISE EXCEPTION 'ต้องรัน sql/seed.sql ก่อน (roles ต้องมี 19 รายการ)'; END IF;
  IF EXISTS (SELECT 1 FROM employees) OR EXISTS (SELECT 1 FROM users) THEN RAISE EXCEPTION 'ฐานนี้มีพนักงานหรือผู้ใช้อยู่แล้ว ไม่รัน demo_data ซ้ำ'; END IF;
END $$;

-- 1) แผนก (head_emp_id ใส่หลังสร้างพนักงาน เพราะอ้างวนกัน)
INSERT INTO departments (dept_id, dept_code, dept_name, dept_name_en) VALUES
  (1, 'EXEC', 'สำนักงานผู้บริหาร', 'Executive Office'),
  (2, 'HR', 'ฝ่ายทรัพยากรบุคคล', 'Human Resources'),
  (3, 'FIN', 'ฝ่ายบัญชีและการเงิน', 'Accounting & Finance'),
  (4, 'SALES', 'ฝ่ายขายและลูกค้าสัมพันธ์', 'Sales & CRM'),
  (5, 'PMO', 'ฝ่ายบริหารโครงการ', 'Project Management Office'),
  (6, 'DEV', 'ฝ่ายพัฒนาซอฟต์แวร์', 'Software Development'),
  (7, 'QA', 'ฝ่ายทดสอบและประกันคุณภาพ', 'Quality Assurance'),
  (8, 'ITS', 'ฝ่ายไอทีซัพพอร์ต', 'IT Support'),
  (9, 'PROC', 'ฝ่ายจัดซื้อและคลังสินค้า', 'Procurement & Warehouse');

-- 2) ตำแหน่งงาน (ชื่อภาษาอังกฤษ = ค่าในฟิลด์ "position" ของ API)
INSERT INTO positions (position_id, position_name, level_no) VALUES
  (1, 'Chief Executive Officer', 10),
  (2, 'HR Manager', 8),
  (3, 'HR Officer', 4),
  (4, 'Payroll Officer', 4),
  (5, 'Finance Manager', 8),
  (6, 'Accountant', 4),
  (7, 'Sales Manager', 8),
  (8, 'Sales Executive', 4),
  (9, 'Project Manager', 7),
  (10, 'Engineering Manager', 8),
  (11, 'Team Lead', 6),
  (12, 'Senior Developer', 5),
  (13, 'Developer', 4),
  (14, 'Junior Developer', 3),
  (15, 'QA Lead', 6),
  (16, 'QA Engineer', 4),
  (17, 'IT Support Lead', 6),
  (18, 'IT Support Engineer', 4),
  (19, 'System Administrator', 5),
  (20, 'Procurement Officer', 4),
  (21, 'Warehouse Officer', 3),
  (22, 'Administrative Officer', 3),
  (23, 'Intern', 1);

-- 3) ลูกค้า (สมมติ)
INSERT INTO customers (customer_id, customer_code, company_name, tax_id, industry, address, phone, email, status) VALUES
  (1, 'C001', 'บริษัท สยามโลจิสติกส์ดิจิทัล จำกัด (สมมติ)', '9000000000001', 'โลจิสติกส์', 'ที่อยู่สมมติ เลขที่ 1 กรุงเทพมหานคร', '02-000-0101', 'c001@customer.example.test', 'ACTIVE'),
  (2, 'C002', 'บริษัท ไทยสมาร์ทรีเทล จำกัด (สมมติ)', '9000000000002', 'ค้าปลีก', 'ที่อยู่สมมติ เลขที่ 2 กรุงเทพมหานคร', '02-000-0102', 'c002@customer.example.test', 'ACTIVE'),
  (3, 'C003', 'บริษัท บางกอกครีเอทีฟมีเดีย จำกัด (สมมติ)', '9000000000003', 'สื่อและโฆษณา', 'ที่อยู่สมมติ เลขที่ 3 กรุงเทพมหานคร', '02-000-0103', 'c003@customer.example.test', 'ACTIVE'),
  (4, 'C004', 'โรงพยาบาลเมดิแคร์ตัวอย่าง (สมมติ)', '9000000000004', 'สุขภาพ', 'ที่อยู่สมมติ เลขที่ 4 กรุงเทพมหานคร', '02-000-0104', 'c004@customer.example.test', 'ACTIVE'),
  (5, 'C005', 'บริษัท อีสเทิร์นแมนูแฟคเจอริ่ง จำกัด (สมมติ)', '9000000000005', 'การผลิต', 'ที่อยู่สมมติ เลขที่ 5 กรุงเทพมหานคร', '02-000-0105', 'c005@customer.example.test', 'ACTIVE'),
  (6, 'C006', 'สถาบันฝึกอบรมเลิร์นนิ่งพลัส (สมมติ)', '9000000000006', 'การศึกษา', 'ที่อยู่สมมติ เลขที่ 6 กรุงเทพมหานคร', '02-000-0106', 'c006@customer.example.test', 'INACTIVE'),
  (7, 'C007', 'บริษัท กรีนเอนเนอร์ยี่โซลูชั่น จำกัด (สมมติ)', '9000000000007', 'พลังงาน', 'ที่อยู่สมมติ เลขที่ 7 กรุงเทพมหานคร', '02-000-0107', 'c007@customer.example.test', 'ACTIVE'),
  (8, 'C008', 'บริษัท ฟู้ดมาร์ทเชน จำกัด (สมมติ)', '9000000000008', 'อาหารและเครื่องดื่ม', 'ที่อยู่สมมติ เลขที่ 8 กรุงเทพมหานคร', '02-000-0108', 'c008@customer.example.test', 'ACTIVE'),
  (9, 'C009', 'บริษัท ฟินเทคพาร์ทเนอร์ส จำกัด (สมมติ)', '9000000000009', 'การเงิน', 'ที่อยู่สมมติ เลขที่ 9 กรุงเทพมหานคร', '02-000-0109', 'c009@customer.example.test', 'ACTIVE'),
  (10, 'C010', 'บริษัท นอร์ทเทิร์นทราเวล จำกัด (สมมติ)', '9000000000010', 'ท่องเที่ยว', 'ที่อยู่สมมติ เลขที่ 10 กรุงเทพมหานคร', '02-000-0110', 'c010@customer.example.test', 'PROSPECT');

-- 4) พนักงาน 55 คน (FK supervisor_emp_id อ้างตารางเดียวกัน: ตรวจตอนจบคำสั่ง จึงใส่ได้ใน INSERT เดียว)
--    profile_image_path = รูปเริ่มต้นใน frontend/static/avatars/ (สร้างด้วย scripts/gen_avatars.py)
INSERT INTO employees (emp_id, full_name, position_id, dept_id, supervisor_emp_id, hire_date, employment_type, status, termination_date, email, phone, profile_image_path) VALUES
  ('E001', 'ธนากร ศรีวัฒนกุล', 1, 1, NULL, '2018-03-01', 'FULL_TIME', 'ACTIVE', NULL, 'e001@rmutp-engineering.test', '090-000-0001', 'avatars/E001.svg'),
  ('E002', 'พิมพ์ชนก อินทรสุวรรณ', 2, 2, 'E001', '2019-01-15', 'FULL_TIME', 'ACTIVE', NULL, 'e002@rmutp-engineering.test', '090-000-0002', 'avatars/E002.svg'),
  ('E003', 'ศิริพร ทองดี', 3, 2, 'E002', '2021-06-01', 'FULL_TIME', 'ACTIVE', NULL, 'e003@rmutp-engineering.test', '090-000-0003', 'avatars/E003.svg'),
  ('E004', 'ณัฐวุฒิ แก้วมณี', 3, 2, 'E002', '2023-02-01', 'FULL_TIME', 'ACTIVE', NULL, 'e004@rmutp-engineering.test', '090-000-0004', 'avatars/E004.svg'),
  ('E005', 'กมลวรรณ สุขเจริญ', 4, 2, 'E002', '2020-04-01', 'FULL_TIME', 'ACTIVE', NULL, 'e005@rmutp-engineering.test', '090-000-0005', 'avatars/E005.svg'),
  ('E006', 'อรุณี พรหมมา', 4, 2, 'E002', '2024-07-01', 'FULL_TIME', 'ACTIVE', NULL, 'e006@rmutp-engineering.test', '090-000-0006', 'avatars/E006.svg'),
  ('E007', 'วีระพงษ์ จันทร์เพ็ญ', 5, 3, 'E001', '2019-05-01', 'FULL_TIME', 'ACTIVE', NULL, 'e007@rmutp-engineering.test', '090-000-0007', 'avatars/E007.svg'),
  ('E008', 'สุภาวดี รุ่งเรือง', 6, 3, 'E007', '2020-09-01', 'FULL_TIME', 'ACTIVE', NULL, 'e008@rmutp-engineering.test', '090-000-0008', 'avatars/E008.svg'),
  ('E009', 'ปิยะพงษ์ ศรีสมบูรณ์', 6, 3, 'E007', '2022-01-10', 'FULL_TIME', 'ACTIVE', NULL, 'e009@rmutp-engineering.test', '090-000-0009', 'avatars/E009.svg'),
  ('E010', 'จิราพร มีสุข', 6, 3, 'E007', '2025-03-03', 'FULL_TIME', 'ACTIVE', NULL, 'e010@rmutp-engineering.test', '090-000-0010', 'avatars/E010.svg'),
  ('E011', 'ชัยวัฒน์ บุญมา', 7, 4, 'E001', '2019-08-01', 'FULL_TIME', 'ACTIVE', NULL, 'e011@rmutp-engineering.test', '090-000-0011', 'avatars/E011.svg'),
  ('E012', 'นภัสสร วิเศษศักดิ์', 8, 4, 'E011', '2021-02-01', 'FULL_TIME', 'ACTIVE', NULL, 'e012@rmutp-engineering.test', '090-000-0012', 'avatars/E012.svg'),
  ('E013', 'ธีรวัฒน์ สายทอง', 8, 4, 'E011', '2022-05-16', 'FULL_TIME', 'ACTIVE', NULL, 'e013@rmutp-engineering.test', '090-000-0013', 'avatars/E013.svg'),
  ('E014', 'รัตนาภรณ์ เพชรรัตน์', 8, 4, 'E011', '2023-08-01', 'FULL_TIME', 'ACTIVE', NULL, 'e014@rmutp-engineering.test', '090-000-0014', 'avatars/E014.svg'),
  ('E015', 'อนุชา คงสวัสดิ์', 8, 4, 'E011', '2025-06-02', 'FULL_TIME', 'ACTIVE', NULL, 'e015@rmutp-engineering.test', '090-000-0015', 'avatars/E015.svg'),
  ('E016', 'ศุภชัย ประเสริฐวงศ์', 9, 5, 'E001', '2019-02-01', 'FULL_TIME', 'ACTIVE', NULL, 'e016@rmutp-engineering.test', '090-000-0016', 'avatars/E016.svg'),
  ('E017', 'วรรณภา ชัยมงคล', 9, 5, 'E016', '2020-11-02', 'FULL_TIME', 'ACTIVE', NULL, 'e017@rmutp-engineering.test', '090-000-0017', 'avatars/E017.svg'),
  ('E018', 'กิตติศักดิ์ ทรัพย์มาก', 9, 5, 'E016', '2022-03-01', 'FULL_TIME', 'ACTIVE', NULL, 'e018@rmutp-engineering.test', '090-000-0018', 'avatars/E018.svg'),
  ('E019', 'มณีรัตน์ ศักดิ์สิทธิ์', 9, 5, 'E016', '2024-01-08', 'FULL_TIME', 'ACTIVE', NULL, 'e019@rmutp-engineering.test', '090-000-0019', 'avatars/E019.svg'),
  ('E020', 'ปกรณ์ เลิศวิริยะ', 10, 6, 'E001', '2018-06-01', 'FULL_TIME', 'ACTIVE', NULL, 'e020@rmutp-engineering.test', '090-000-0020', 'avatars/E020.svg'),
  ('E021', 'ภาณุพงศ์ อุดมสุข', 11, 6, 'E020', '2019-09-02', 'FULL_TIME', 'ACTIVE', NULL, 'e021@rmutp-engineering.test', '090-000-0021', 'avatars/E021.svg'),
  ('E022', 'ชลธิชา นาคสวัสดิ์', 11, 6, 'E020', '2020-07-01', 'FULL_TIME', 'ACTIVE', NULL, 'e022@rmutp-engineering.test', '090-000-0022', 'avatars/E022.svg'),
  ('E023', 'ธนวัฒน์ แสงทอง', 12, 6, 'E021', '2020-01-06', 'FULL_TIME', 'ACTIVE', NULL, 'e023@rmutp-engineering.test', '090-000-0023', 'avatars/E023.svg'),
  ('E024', 'สุรเชษฐ์ ปัญญาดี', 12, 6, 'E021', '2020-10-01', 'FULL_TIME', 'ACTIVE', NULL, 'e024@rmutp-engineering.test', '090-000-0024', 'avatars/E024.svg'),
  ('E025', 'กัญญารัตน์ วงศ์ใหญ่', 12, 6, 'E022', '2021-03-01', 'FULL_TIME', 'ACTIVE', NULL, 'e025@rmutp-engineering.test', '090-000-0025', 'avatars/E025.svg'),
  ('E026', 'อภิชาติ ศรีบุญเรือง', 12, 6, 'E022', '2021-08-02', 'FULL_TIME', 'ACTIVE', NULL, 'e026@rmutp-engineering.test', '090-000-0026', 'avatars/E026.svg'),
  ('E027', 'พัชราภรณ์ จันทร์หอม', 12, 6, 'E021', '2022-01-04', 'FULL_TIME', 'ACTIVE', NULL, 'e027@rmutp-engineering.test', '090-000-0027', 'avatars/E027.svg'),
  ('E028', 'วุฒิชัย สมบัติทอง', 12, 6, 'E022', '2022-04-01', 'FULL_TIME', 'ACTIVE', NULL, 'e028@rmutp-engineering.test', '090-000-0028', 'avatars/E028.svg'),
  ('E029', 'ณัฐธิดา ศรีสุข', 13, 6, 'E021', '2022-09-01', 'FULL_TIME', 'ACTIVE', NULL, 'e029@rmutp-engineering.test', '090-000-0029', 'avatars/E029.svg'),
  ('E030', 'เอกชัย พึ่งบุญ', 13, 6, 'E021', '2023-01-09', 'FULL_TIME', 'ACTIVE', NULL, 'e030@rmutp-engineering.test', '090-000-0030', 'avatars/E030.svg'),
  ('E031', 'ปวีณา ทองคำ', 13, 6, 'E022', '2023-03-01', 'FULL_TIME', 'ACTIVE', NULL, 'e031@rmutp-engineering.test', '090-000-0031', 'avatars/E031.svg'),
  ('E032', 'จักรพันธ์ มั่นคง', 13, 6, 'E022', '2023-06-01', 'FULL_TIME', 'ACTIVE', NULL, 'e032@rmutp-engineering.test', '090-000-0032', 'avatars/E032.svg'),
  ('E033', 'สุนิสา ใจดี', 13, 6, 'E021', '2023-10-02', 'FULL_TIME', 'ACTIVE', NULL, 'e033@rmutp-engineering.test', '090-000-0033', 'avatars/E033.svg'),
  ('E034', 'ธนพล รักษาวงศ์', 13, 6, 'E022', '2024-02-01', 'FULL_TIME', 'ACTIVE', NULL, 'e034@rmutp-engineering.test', '090-000-0034', 'avatars/E034.svg'),
  ('E035', 'วิภาวี เจริญผล', 13, 6, 'E021', '2024-05-02', 'FULL_TIME', 'ACTIVE', NULL, 'e035@rmutp-engineering.test', '090-000-0035', 'avatars/E035.svg'),
  ('E036', 'กฤษดา สุวรรณศรี', 13, 6, 'E022', '2024-08-01', 'FULL_TIME', 'ACTIVE', NULL, 'e036@rmutp-engineering.test', '090-000-0036', 'avatars/E036.svg'),
  ('E037', 'อัญชลี บุญยืน', 13, 6, 'E021', '2025-01-06', 'CONTRACT', 'ACTIVE', NULL, 'e037@rmutp-engineering.test', '090-000-0037', 'avatars/E037.svg'),
  ('E038', 'ศรายุทธ ภักดี', 13, 6, 'E022', '2022-02-01', 'FULL_TIME', 'TERMINATED', '2026-08-31', 'e038@rmutp-engineering.test', '090-000-0038', 'avatars/E038.svg'),
  ('E039', 'ชนิดา พูลสวัสดิ์', 14, 6, 'E021', '2025-09-01', 'FULL_TIME', 'SUSPENDED', NULL, 'e039@rmutp-engineering.test', '090-000-0039', 'avatars/E039.svg'),
  ('E040', 'ภัทรพล ศิริมงคล', 15, 7, 'E001', '2019-11-01', 'FULL_TIME', 'ACTIVE', NULL, 'e040@rmutp-engineering.test', '090-000-0040', 'avatars/E040.svg'),
  ('E041', 'นันทนา แก้วประเสริฐ', 16, 7, 'E040', '2021-01-11', 'FULL_TIME', 'ACTIVE', NULL, 'e041@rmutp-engineering.test', '090-000-0041', 'avatars/E041.svg'),
  ('E042', 'ประวิทย์ ทองแท้', 16, 7, 'E040', '2022-06-01', 'FULL_TIME', 'ACTIVE', NULL, 'e042@rmutp-engineering.test', '090-000-0042', 'avatars/E042.svg'),
  ('E043', 'ลลิตา สมใจ', 16, 7, 'E040', '2023-09-01', 'FULL_TIME', 'ACTIVE', NULL, 'e043@rmutp-engineering.test', '090-000-0043', 'avatars/E043.svg'),
  ('E044', 'วรเชษฐ์ ศรีประเสริฐ', 16, 7, 'E040', '2025-04-01', 'FULL_TIME', 'ACTIVE', NULL, 'e044@rmutp-engineering.test', '090-000-0044', 'avatars/E044.svg'),
  ('E045', 'สมศักดิ์ เกียรติก้อง', 17, 8, 'E001', '2019-04-01', 'FULL_TIME', 'ACTIVE', NULL, 'e045@rmutp-engineering.test', '090-000-0045', 'avatars/E045.svg'),
  ('E046', 'อรวรรณ มณีวงศ์', 18, 8, 'E045', '2021-05-03', 'FULL_TIME', 'ACTIVE', NULL, 'e046@rmutp-engineering.test', '090-000-0046', 'avatars/E046.svg'),
  ('E047', 'ธีรภัทร ชาญชัย', 18, 8, 'E045', '2024-03-01', 'FULL_TIME', 'ACTIVE', NULL, 'e047@rmutp-engineering.test', '090-000-0047', 'avatars/E047.svg'),
  ('E048', 'พงศกร ศรีอรุณ', 19, 8, 'E045', '2020-02-03', 'FULL_TIME', 'ACTIVE', NULL, 'e048@rmutp-engineering.test', '090-000-0048', 'avatars/E048.svg'),
  ('E049', 'ณัฐพล วัฒนชัย', 19, 8, 'E045', '2018-09-03', 'FULL_TIME', 'ACTIVE', NULL, 'e049@rmutp-engineering.test', '090-000-0049', 'avatars/E049.svg'),
  ('E050', 'สุดารัตน์ บุญประเสริฐ', 20, 9, 'E001', '2020-06-01', 'FULL_TIME', 'ACTIVE', NULL, 'e050@rmutp-engineering.test', '090-000-0050', 'avatars/E050.svg'),
  ('E051', 'ชาตรี มีชัย', 20, 9, 'E050', '2023-07-03', 'FULL_TIME', 'ACTIVE', NULL, 'e051@rmutp-engineering.test', '090-000-0051', 'avatars/E051.svg'),
  ('E052', 'บุญเลิศ ทองมา', 21, 9, 'E050', '2021-10-01', 'FULL_TIME', 'ACTIVE', NULL, 'e052@rmutp-engineering.test', '090-000-0052', 'avatars/E052.svg'),
  ('E053', 'สายสุนีย์ อ่อนศรี', 21, 9, 'E050', '2024-11-01', 'FULL_TIME', 'ACTIVE', NULL, 'e053@rmutp-engineering.test', '090-000-0053', 'avatars/E053.svg'),
  ('E054', 'กาญจนา สุขสวัสดิ์', 22, 1, 'E001', '2026-11-16', 'PART_TIME', 'ACTIVE', NULL, 'e054@rmutp-engineering.test', '090-000-0054', 'avatars/E054.svg'),
  ('E055', 'ภูมิพัฒน์ ศรีวิไล', 23, 6, 'E021', '2026-11-02', 'INTERN', 'ACTIVE', NULL, 'e055@rmutp-engineering.test', '090-000-0055', 'avatars/E055.svg');

-- 5) หัวหน้าแผนก
UPDATE departments d SET head_emp_id = v.emp_id FROM (VALUES
  (1, 'E001'),
  (2, 'E002'),
  (3, 'E007'),
  (4, 'E011'),
  (5, 'E016'),
  (6, 'E020'),
  (7, 'E040'),
  (8, 'E045'),
  (9, 'E050')
) AS v(dept_id, emp_id) WHERE d.dept_id = v.dept_id;

-- 6) ประวัติตำแหน่งและแผนก (รายการเริ่มต้น ณ วันเริ่มงาน + การเลื่อนตำแหน่งของ E023)
INSERT INTO employee_position_history (emp_id, position_id, effective_date, note)
SELECT emp_id, CASE WHEN emp_id = 'E023' THEN 13 ELSE position_id END, hire_date, 'ตำแหน่งเริ่มต้น' FROM employees;
INSERT INTO employee_position_history (emp_id, position_id, effective_date, note) VALUES ('E023', 12, '2025-01-01', 'เลื่อนตำแหน่งเป็น Senior Developer');
INSERT INTO employee_department_history (emp_id, dept_id, effective_date, note) SELECT emp_id, dept_id, hire_date, 'แผนกเริ่มต้น' FROM employees;

-- 7) ประวัติเงินเดือน (append-only: เพิ่มรายการใหม่ ไม่เขียนทับ; เงินเดือนปัจจุบันดูจาก v_current_salary)
INSERT INTO salaries (emp_id, base_salary, effective_date, reason) VALUES
  ('E001', 222500, '2018-03-01', 'เงินเดือนเริ่มต้น'),
  ('E001', 236000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E001', 250000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E002', 84500, '2019-01-15', 'เงินเดือนเริ่มต้น'),
  ('E002', 89500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E002', 95000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E002', 100000, '2026-07-01', 'ปรับเงินเดือนกลางปีตามผลงาน'),
  ('E003', 28500, '2021-06-01', 'เงินเดือนเริ่มต้น'),
  ('E003', 30000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E003', 32000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E004', 28500, '2023-02-01', 'เงินเดือนเริ่มต้น'),
  ('E004', 30000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E004', 32000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E005', 31000, '2020-04-01', 'เงินเดือนเริ่มต้น'),
  ('E005', 33000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E005', 35000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E006', 33000, '2024-07-01', 'เงินเดือนเริ่มต้น'),
  ('E006', 35000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E007', 89000, '2019-05-01', 'เงินเดือนเริ่มต้น'),
  ('E007', 94500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E007', 100000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E008', 29500, '2020-09-01', 'เงินเดือนเริ่มต้น'),
  ('E008', 31500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E008', 33500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E009', 29500, '2022-01-10', 'เงินเดือนเริ่มต้น'),
  ('E009', 31500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E009', 33500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E010', 31000, '2025-03-03', 'เงินเดือนเริ่มต้น'),
  ('E010', 33000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E011', 87000, '2019-08-01', 'เงินเดือนเริ่มต้น'),
  ('E011', 92000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E011', 97500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E012', 26500, '2021-02-01', 'เงินเดือนเริ่มต้น'),
  ('E012', 28000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E012', 29500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E013', 26500, '2022-05-16', 'เงินเดือนเริ่มต้น'),
  ('E013', 28000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E013', 29500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E014', 26500, '2023-08-01', 'เงินเดือนเริ่มต้น'),
  ('E014', 28000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E014', 29500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E015', 28500, '2025-06-02', 'เงินเดือนเริ่มต้น'),
  ('E015', 30000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E016', 75500, '2019-02-01', 'เงินเดือนเริ่มต้น'),
  ('E016', 80000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E016', 85000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E017', 75500, '2020-11-02', 'เงินเดือนเริ่มต้น'),
  ('E017', 80000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E017', 85000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E018', 75500, '2022-03-01', 'เงินเดือนเริ่มต้น'),
  ('E018', 80000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E018', 85000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E019', 75500, '2024-01-08', 'เงินเดือนเริ่มต้น'),
  ('E019', 80000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E019', 85000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E020', 124500, '2018-06-01', 'เงินเดือนเริ่มต้น'),
  ('E020', 132000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E020', 140000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E021', 84500, '2019-09-02', 'เงินเดือนเริ่มต้น'),
  ('E021', 89500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E021', 95000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E022', 84500, '2020-07-01', 'เงินเดือนเริ่มต้น'),
  ('E022', 89500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E022', 95000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E023', 45000, '2020-01-06', 'เงินเดือนเริ่มต้น (Developer)'),
  ('E023', 68000, '2025-01-01', 'เลื่อนตำแหน่งเป็น Senior Developer'),
  ('E023', 75000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E024', 66500, '2020-10-01', 'เงินเดือนเริ่มต้น'),
  ('E024', 70500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E024', 74500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E025', 66500, '2021-03-01', 'เงินเดือนเริ่มต้น'),
  ('E025', 70500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E025', 74500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E026', 66500, '2021-08-02', 'เงินเดือนเริ่มต้น'),
  ('E026', 70500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E026', 74500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E027', 66500, '2022-01-04', 'เงินเดือนเริ่มต้น'),
  ('E027', 70500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E027', 74500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E028', 66500, '2022-04-01', 'เงินเดือนเริ่มต้น'),
  ('E028', 70500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E028', 74500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E029', 42500, '2022-09-01', 'เงินเดือนเริ่มต้น'),
  ('E029', 45000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E029', 47500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E030', 42500, '2023-01-09', 'เงินเดือนเริ่มต้น'),
  ('E030', 45000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E030', 47500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E031', 42500, '2023-03-01', 'เงินเดือนเริ่มต้น'),
  ('E031', 45000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E031', 47500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E032', 42500, '2023-06-01', 'เงินเดือนเริ่มต้น'),
  ('E032', 45000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E032', 47500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E033', 42500, '2023-10-02', 'เงินเดือนเริ่มต้น'),
  ('E033', 45000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E033', 47500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E034', 42500, '2024-02-01', 'เงินเดือนเริ่มต้น'),
  ('E034', 45000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E034', 47500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E035', 42500, '2024-05-02', 'เงินเดือนเริ่มต้น'),
  ('E035', 45000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E035', 47500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E036', 45500, '2024-08-01', 'เงินเดือนเริ่มต้น'),
  ('E036', 48000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E037', 45500, '2025-01-06', 'เงินเดือนเริ่มต้น'),
  ('E037', 48000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E038', 42500, '2022-02-01', 'เงินเดือนเริ่มต้น'),
  ('E038', 45000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E038', 47500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E039', 30000, '2025-09-01', 'เงินเดือนเริ่มต้น'),
  ('E040', 71000, '2019-11-01', 'เงินเดือนเริ่มต้น'),
  ('E040', 75500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E040', 80000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E041', 35500, '2021-01-11', 'เงินเดือนเริ่มต้น'),
  ('E041', 37500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E041', 40000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E042', 35500, '2022-06-01', 'เงินเดือนเริ่มต้น'),
  ('E042', 37500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E042', 40000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E043', 35500, '2023-09-01', 'เงินเดือนเริ่มต้น'),
  ('E043', 37500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E043', 40000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E044', 37500, '2025-04-01', 'เงินเดือนเริ่มต้น'),
  ('E044', 40000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E045', 62500, '2019-04-01', 'เงินเดือนเริ่มต้น'),
  ('E045', 66000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E045', 70000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E046', 28500, '2021-05-03', 'เงินเดือนเริ่มต้น'),
  ('E046', 30000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E046', 32000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E047', 28500, '2024-03-01', 'เงินเดือนเริ่มต้น'),
  ('E047', 30000, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E047', 32000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E048', 53500, '2020-02-03', 'เงินเดือนเริ่มต้น'),
  ('E048', 56500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E048', 60000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E049', 53500, '2018-09-03', 'เงินเดือนเริ่มต้น'),
  ('E049', 56500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E049', 60000, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E050', 29500, '2020-06-01', 'เงินเดือนเริ่มต้น'),
  ('E050', 31500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E050', 33500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E051', 29500, '2023-07-03', 'เงินเดือนเริ่มต้น'),
  ('E051', 31500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E051', 33500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E052', 19500, '2021-10-01', 'เงินเดือนเริ่มต้น'),
  ('E052', 20500, '2025-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E052', 21500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E053', 21000, '2024-11-01', 'เงินเดือนเริ่มต้น'),
  ('E053', 22500, '2026-01-01', 'ปรับเงินเดือนประจำปี'),
  ('E054', 18000, (date_trunc('month', CURRENT_DATE) + interval '1 month')::date, 'เงินเดือนเริ่มต้น (มีผลงวดถัดไป: edge case ยังไม่มีเงินเดือนที่มีผลแล้ว)');

-- 8) โครงการ (สร้างพร้อมสถานะสุดท้าย; โครงการที่ปิดแล้วจะรับเฉพาะการมอบหมายที่มี end_date)
INSERT INTO projects (project_id, project_name, customer_id, manager_emp_id, project_value, budget_amount, start_date, end_date, status, progress_pct) VALUES
  ('P001', 'ระบบบริหารคลังสินค้าออนไลน์ (WMS)', 1, 'E016', 3500000, 2450000, '2026-02-01', '2027-01-31', 'ACTIVE', 45),
  ('P002', 'แอปพลิเคชันมือถือสำหรับสมาชิก', 2, 'E017', 2200000, 1540000, '2026-04-01', '2026-12-31', 'ACTIVE', 60),
  ('P003', 'ปรับปรุงเว็บไซต์องค์กรและระบบ CMS', 3, 'E018', 850000, 600000, '2025-06-01', '2025-12-15', 'COMPLETED', 100),
  ('P004', 'ระบบจองคิวและเวชระเบียนออนไลน์', 4, 'E016', 4800000, 3360000, '2025-10-01', '2026-09-30', 'ACTIVE', 70),
  ('P005', 'Data Warehouse และ Dashboard ผู้บริหาร', 5, 'E019', 1500000, 1050000, '2027-01-04', '2027-06-30', 'PLANNING', 0),
  ('P006', 'ระบบ e-Learning ภายในองค์กร', 6, 'E018', 1200000, 840000, '2025-09-01', '2026-03-31', 'CANCELLED', 20),
  ('P007', 'บริการดูแลระบบและซัพพอร์ตรายปี', 7, 'E017', 600000, 420000, '2026-01-01', '2026-12-31', 'ACTIVE', 90),
  ('P008', 'ระบบ POS สำหรับร้านค้าปลีก', 8, 'E019', 1900000, 1330000, '2026-03-01', '2026-12-31', 'ON_HOLD', 30),
  ('P009', 'ระบบ HR Self-Service (โครงการภายใน)', NULL, 'E016', 0, 500000, '2026-05-01', '2027-04-30', 'ACTIVE', 35),
  ('P010', 'API Gateway สำหรับพันธมิตร', 9, 'E017', 950000, 665000, '2025-01-15', '2025-08-31', 'COMPLETED', 100);

-- 9) การมอบหมายงาน (end_date NULL = ยังรับผิดชอบอยู่; ปิดด้วย end_date ไม่ลบประวัติ)
INSERT INTO project_assignments (emp_id, project_id, role, allocation_pct, assigned_date, end_date) VALUES
  ('E016', 'P001', 'Project Manager', 40, '2026-02-01', NULL),
  ('E021', 'P001', 'Tech Lead', 50, '2026-02-01', NULL),
  ('E023', 'P001', 'Backend Developer', 50, '2026-02-01', NULL),
  ('E029', 'P001', 'Backend Developer', 100, '2026-02-01', NULL),
  ('E030', 'P001', 'Frontend Developer', 100, '2026-02-15', NULL),
  ('E036', 'P001', 'Frontend Developer', 50, '2026-03-01', NULL),
  ('E040', 'P001', 'QA Lead', 30, '2026-02-01', NULL),
  ('E041', 'P001', 'QA Engineer', 100, '2026-03-01', NULL),
  ('E024', 'P001', 'Backend Developer', 100, '2026-02-01', '2026-06-30'),
  ('E017', 'P002', 'Project Manager', 50, '2026-04-01', NULL),
  ('E022', 'P002', 'Tech Lead', 60, '2026-04-01', NULL),
  ('E024', 'P002', 'Mobile Developer', 100, '2026-07-01', NULL),
  ('E025', 'P002', 'Mobile Developer', 100, '2026-04-01', NULL),
  ('E031', 'P002', 'Backend Developer', 100, '2026-04-01', NULL),
  ('E035', 'P002', 'UI Developer', 100, '2026-04-15', NULL),
  ('E043', 'P002', 'QA Engineer', 100, '2026-05-01', NULL),
  ('E012', 'P002', 'Account Executive', 20, '2026-04-01', NULL),
  ('E039', 'P002', 'Junior Developer', 100, '2025-09-15', '2026-10-31'),
  ('E018', 'P003', 'Project Manager', 50, '2025-06-01', '2025-12-15'),
  ('E025', 'P003', 'Frontend Developer', 100, '2025-06-01', '2025-12-15'),
  ('E034', 'P003', 'Frontend Developer', 100, '2025-06-01', '2025-12-15'),
  ('E043', 'P003', 'QA Engineer', 50, '2025-08-01', '2025-12-15'),
  ('E016', 'P004', 'Project Manager', 40, '2025-10-01', NULL),
  ('E021', 'P004', 'Solution Architect', 50, '2025-10-01', NULL),
  ('E023', 'P004', 'Backend Developer', 50, '2025-10-01', NULL),
  ('E026', 'P004', 'Backend Developer', 100, '2025-10-01', NULL),
  ('E028', 'P004', 'Backend Developer', 100, '2025-11-01', NULL),
  ('E032', 'P004', 'Frontend Developer', 100, '2025-10-01', NULL),
  ('E037', 'P004', 'Frontend Developer', 100, '2025-10-01', NULL),
  ('E040', 'P004', 'QA Lead', 30, '2025-10-01', NULL),
  ('E042', 'P004', 'QA Engineer', 100, '2025-10-15', NULL),
  ('E038', 'P004', 'Backend Developer', 100, '2025-10-01', '2026-08-31'),
  ('E019', 'P005', 'Project Manager', 30, '2026-11-01', NULL),
  ('E018', 'P006', 'Project Manager', 50, '2025-09-01', '2026-02-15'),
  ('E031', 'P006', 'Developer', 100, '2025-09-01', '2026-02-15'),
  ('E044', 'P006', 'QA Engineer', 50, '2025-10-01', '2026-02-15'),
  ('E017', 'P007', 'Project Manager', 30, '2026-01-01', NULL),
  ('E027', 'P007', 'Support Developer', 50, '2026-01-01', NULL),
  ('E034', 'P007', 'Support Developer', 50, '2026-01-05', NULL),
  ('E046', 'P007', 'IT Support', 50, '2026-01-01', NULL),
  ('E047', 'P007', 'IT Support', 50, '2026-01-01', NULL),
  ('E019', 'P008', 'Project Manager', 30, '2026-03-01', NULL),
  ('E022', 'P008', 'Tech Lead', 20, '2026-03-01', NULL),
  ('E036', 'P008', 'Developer', 50, '2026-03-01', NULL),
  ('E016', 'P009', 'Product Owner', 20, '2026-05-01', NULL),
  ('E020', 'P009', 'Technical Advisor', 20, '2026-05-01', NULL),
  ('E027', 'P009', 'Backend Developer', 50, '2026-05-01', NULL),
  ('E033', 'P009', 'Full-stack Developer', 100, '2026-05-01', NULL),
  ('E044', 'P009', 'QA Engineer', 50, '2026-05-01', NULL),
  ('E055', 'P009', 'Intern Developer', 50, '2026-11-02', NULL),
  ('E017', 'P010', 'Project Manager', 50, '2025-01-15', '2025-08-31'),
  ('E024', 'P010', 'Backend Developer', 100, '2025-01-15', '2025-08-31'),
  ('E028', 'P010', 'Backend Developer', 100, '2025-02-01', '2025-08-31'),
  ('E041', 'P010', 'QA Engineer', 50, '2025-03-01', '2025-08-31');

-- 10) บัญชีผู้ใช้ 58 บัญชี (password_hash เท่านั้น ไม่มีรหัสผ่านข้อความธรรมดา)
INSERT INTO users (username, password_hash, emp_id, customer_id, is_active, deactivated_at) VALUES
  ('ceo', 'pbkdf2_sha256$600000$UygUSm0bgnt3EC6E8JJtCw==$RrJaWK/u2yOv39zZpcTSmjcrnSVLx5AMaxNx4x374U8=', 'E001', NULL, TRUE, NULL),
  ('hr.manager', 'pbkdf2_sha256$600000$Qo0QQRuGsZnN6ZDTWyYwLg==$6Wgpvgy+0+mKNyfJ65rKPfVBx7imF4tQdyqSfEvBi+E=', 'E002', NULL, TRUE, NULL),
  ('hr.staff', 'pbkdf2_sha256$600000$TwZ8L7vgQIpgT3GodIZOqQ==$CeXFnOn+64KfVTUWQJpgXDqBf+1zPhpupnl2tX8DrJU=', 'E003', NULL, TRUE, NULL),
  ('e004', 'pbkdf2_sha256$600000$QpM0NPdXw4yBx/X0bXMhaQ==$RExRrZJmZfvQZn8yB3/0NBQHd+r+thQjNbNousoDUgY=', 'E004', NULL, TRUE, NULL),
  ('payroll', 'pbkdf2_sha256$600000$9TWIAB1ZF8xDJ3d+ZqdyWQ==$Qd3t0Mf278J677fy67FB5ss8XckThOcbKYUhAXyln0M=', 'E005', NULL, TRUE, NULL),
  ('e006', 'pbkdf2_sha256$600000$U21sjfCaSu/5ZEp7WOodUQ==$/Z6tYPkCcGLTxwUBKntjWCorRgHBvG8o4DpFv9rvt9g=', 'E006', NULL, TRUE, NULL),
  ('finance.manager', 'pbkdf2_sha256$600000$sHWcW5l45frEge9XvLzkqg==$xHRIb2iPCk5oIyZu6n1rlM5c8tbH2tosrLwsphpK1tg=', 'E007', NULL, TRUE, NULL),
  ('accountant', 'pbkdf2_sha256$600000$dHUfQ0Ag4ID1FngXNRXBhQ==$Jwg+fwgd118/iAqfQMKOIabL+2q28zW++TXEAQiA3O8=', 'E008', NULL, TRUE, NULL),
  ('e009', 'pbkdf2_sha256$600000$1rgXGuXcR9Kl0G3NR91o+g==$SU24Nwuk8QFXrtZyk7mwuIkmojfhNfUKRcP6aRLiTF0=', 'E009', NULL, TRUE, NULL),
  ('e010', 'pbkdf2_sha256$600000$cKXZDG8EPeGQJ6GQU9+6yA==$hMG/lly/5okeHPAyTYqTBAlafBA4nnaXb+qx7KHVTgs=', 'E010', NULL, TRUE, NULL),
  ('sales.manager', 'pbkdf2_sha256$600000$5V9LEO3eTLOpzmvQA+Bu0Q==$4TQx/JKgYz1rvc42SvwgAYG8OCs6DLd23GFa6GPPvyA=', 'E011', NULL, TRUE, NULL),
  ('sales', 'pbkdf2_sha256$600000$FNWLvC7s8maunoZp0ipS2w==$UeNPxt69+rU5tDF5vR07pgYRmomof5Y1sxJmQe48M6U=', 'E012', NULL, TRUE, NULL),
  ('e013', 'pbkdf2_sha256$600000$bhsGlVZ9YoqNtUe6qLw3AA==$OlLEiz16MAjl2eD62oG7NFDJmOALVgajcj0l5xOzgVM=', 'E013', NULL, TRUE, NULL),
  ('e014', 'pbkdf2_sha256$600000$7mlpeUIxPPsGgl83F8zw5g==$xAHK9DGn40XsWzbDhDqVSJ9IPWDNjYpIeJMv9mfnCwY=', 'E014', NULL, TRUE, NULL),
  ('e015', 'pbkdf2_sha256$600000$KZ6+09QVTf9a/ZbGLwIVzQ==$gPbNnXCwkRcYvqsKcYwpk2U34k3P9fGsWvJoYrSjdJk=', 'E015', NULL, TRUE, NULL),
  ('pm', 'pbkdf2_sha256$600000$Eg0AYp/8bqGUG5KR7m96JQ==$2HL/WQ0rdgNAZPBuDDu2lLYZ1iGy0E2GnKhRkYogilQ=', 'E016', NULL, TRUE, NULL),
  ('e017', 'pbkdf2_sha256$600000$rErgwHxE79Gkg4V7UJIM4Q==$r6cBZfS2jhSx+mfdRrpxmBF4i+YmECKT1l4prZYUpDU=', 'E017', NULL, TRUE, NULL),
  ('e018', 'pbkdf2_sha256$600000$/tg2zPnnUy5s1dU4m2nusQ==$X2MIrIzdlr49+LncGn0v+owEGa7u8Z9vkGbwOP/VbBE=', 'E018', NULL, TRUE, NULL),
  ('e019', 'pbkdf2_sha256$600000$LVb6jIuS9nA6LYBqbkbNbA==$7zvuGy+I7/NuKsJnPbhnQ//CqOiRIabOW7LjCHgz7QE=', 'E019', NULL, TRUE, NULL),
  ('e020', 'pbkdf2_sha256$600000$iugtDGHLU+Gfjjp5DLbwIA==$eP0iotSP7Rw9RZGY9FycDm3CctaQSJa/3br0c4vkkgs=', 'E020', NULL, TRUE, NULL),
  ('teamlead', 'pbkdf2_sha256$600000$P/SgTm0Io5J2uZFm/+pYeQ==$XATBYqxyCv4NI82MweemNVNYpQiDlCcmfe/+7BWtWAI=', 'E021', NULL, TRUE, NULL),
  ('e022', 'pbkdf2_sha256$600000$MUaz56koIIjhEB0Ys9AAOA==$E3+wJmFCK+oyXS0bUkvY1MwPBv8OWVZtJFyPo7C9R2k=', 'E022', NULL, TRUE, NULL),
  ('developer', 'pbkdf2_sha256$600000$wiQW0NB304OEeSq1bb56YA==$BTe41mgVIc0Zh9269ePz8gtb19St65B7oU5GaF3Jrus=', 'E023', NULL, TRUE, NULL),
  ('e024', 'pbkdf2_sha256$600000$v0mY0P3QL5dI6cerpEGljA==$krpzQXokr1bOOOA9RHgEOSHoyzzMemrnCQkrfyItnrU=', 'E024', NULL, TRUE, NULL),
  ('e025', 'pbkdf2_sha256$600000$BohWEAFVu7QkCmgJXzr27g==$AinANexJZblh5wkRXC9vcNqMX2IUyd/d4U1ECcRtxVc=', 'E025', NULL, TRUE, NULL),
  ('e026', 'pbkdf2_sha256$600000$EO667MGn+B9ioQI7a8IsTQ==$qiw4MBWnRkDiqM5wFuqy6i95diDksOZmT+ZQfyB5OGo=', 'E026', NULL, TRUE, NULL),
  ('e027', 'pbkdf2_sha256$600000$sVvuvjPaf2UJQpGqkmFM/A==$5XrFgmGRLZoeWIQI+xfYkOGKQ/fa/9g+/50yyC6N6YI=', 'E027', NULL, TRUE, NULL),
  ('e028', 'pbkdf2_sha256$600000$eF1J6yRb0zguuwSVIKgHFw==$ZR1PYdmtJth63swU+YTSeenqZMpQarkqo8tbVhiOrzw=', 'E028', NULL, TRUE, NULL),
  ('e029', 'pbkdf2_sha256$600000$eKacrn7V0romDi8qDmqq5g==$7Dp6mwf959dGIp+GGm1x687k1V2IJu6TU+BtwySI2LQ=', 'E029', NULL, TRUE, NULL),
  ('e030', 'pbkdf2_sha256$600000$CUJM6FpuPcDTbE0y19yW8g==$1y9hGDAR5uhEI5hznzNKlLGsOp7a6cHwvZix20LbB30=', 'E030', NULL, TRUE, NULL),
  ('e031', 'pbkdf2_sha256$600000$Uw+geE6AOqSkJrMCcKXv6g==$mdPS6nSZqyyzdYmNxN6vyPUvV8Y7UD5cR0/ulWkjZ28=', 'E031', NULL, TRUE, NULL),
  ('e032', 'pbkdf2_sha256$600000$3LCX+pRLaa3QgTIHpXaaHg==$8AMrfQm2DB6AANefevAMlXGlTjlEy4lTXIocYi76SOs=', 'E032', NULL, TRUE, NULL),
  ('e033', 'pbkdf2_sha256$600000$9/S6QZy3Z3rPsFXQwyc4eA==$aEGoMa+orLh8ifKFq9dM22n/jVZxEMMkbOBVwTelovk=', 'E033', NULL, TRUE, NULL),
  ('e034', 'pbkdf2_sha256$600000$SX5djt4cMVlUcQEcl5fluQ==$2+Cw5DGavR+mMNw7YA7GWll1NtvXKxayPu77A/5sGQ0=', 'E034', NULL, TRUE, NULL),
  ('e035', 'pbkdf2_sha256$600000$sMV/Gi90oaTj4cS87cFdvg==$7SQg+CNE6omzm7RWZ/oviv+q7Fy/nGMx2SWx5UdnvhY=', 'E035', NULL, TRUE, NULL),
  ('e036', 'pbkdf2_sha256$600000$Xs00V55PXS7o9cXy2YYsuw==$h8bxiqYdXisit/gWnRwuyYUmbK+5l75QrynZB5vpZ84=', 'E036', NULL, TRUE, NULL),
  ('e037', 'pbkdf2_sha256$600000$0U3OsExjzxRNeVZaA5rODg==$RXTJ1SQ2+BKL9xB7xD/eVSLC55CTH9XcmYcLc51c27E=', 'E037', NULL, TRUE, NULL),
  ('e038', 'pbkdf2_sha256$600000$UCluFYnXAojQjdgAT3ISQQ==$tH6ij6kssEtgepWtBtqgbZvMeQxUYELFNp4CsndBctg=', 'E038', NULL, FALSE, '2026-08-31 18:00:00+07'),
  ('e039', 'pbkdf2_sha256$600000$I+2zPqjkjmCroy+I3uffkg==$3e/sDEnG3zhLPFSPt9wlK1VbbDBbz1J9+tGjTKnwsns=', 'E039', NULL, FALSE, '2026-11-01 09:00:00+07'),
  ('e040', 'pbkdf2_sha256$600000$RhOp+UczUxomcCbhnNh9nA==$naNBHJkgLRAyAMnatXqutodjNa+N2hExxZW7cjFVQTM=', 'E040', NULL, TRUE, NULL),
  ('qa', 'pbkdf2_sha256$600000$FHWB/Gtf3egD7Yna+M+fdg==$yRhiyHX0FwwaRPifllaanQ0wRFzfJApX6W3jHZPOQw8=', 'E041', NULL, TRUE, NULL),
  ('e042', 'pbkdf2_sha256$600000$hLlsUeXwQEacmdZ2Rugxww==$5ZvWrmvEHKwYXFlDujDYQiyQLU3cZOfwBr0d01ZHAio=', 'E042', NULL, TRUE, NULL),
  ('e043', 'pbkdf2_sha256$600000$68lOlKY4R6AT98jaAyMxEQ==$/9xb4Y6sRWfDk+vLJt5wqw+VH9EPrKYN+YZ/KRauLOM=', 'E043', NULL, TRUE, NULL),
  ('e044', 'pbkdf2_sha256$600000$AZhE51DSACC86SZDcZnxHA==$Xi/mFi+6P/X9AT+hQWWsh3LcsvkO9o+GUMnRp5p84V8=', 'E044', NULL, TRUE, NULL),
  ('e045', 'pbkdf2_sha256$600000$XshXcq0Z4b5A6gQu/dHMHg==$wh9gmAdD3NWxe7+nq2JSk/lA5VHBeE8xW+R/sF9mBhw=', 'E045', NULL, TRUE, NULL),
  ('itsupport', 'pbkdf2_sha256$600000$WpaYIPCkI0GJt7RbtWELyw==$1ojtPJ8Nh6tBJ4/HERvMCpEetiii6/FZA589vtbn0LY=', 'E046', NULL, TRUE, NULL),
  ('e047', 'pbkdf2_sha256$600000$6kLT+v2i3Ee1RR1dDm5Nsw==$3OkGw+JgF0FYULieliR82l0suT6kD9WUMo9LgU0Gexc=', 'E047', NULL, TRUE, NULL),
  ('sysadmin', 'pbkdf2_sha256$600000$IwSVJfBczkiDIHAbpE43pw==$t2JHiy6DbatzKEa6L1QmN5UptvjMi0w4XhrBj2DT3bo=', 'E048', NULL, TRUE, NULL),
  ('superadmin', 'pbkdf2_sha256$600000$R4VWdvXA/GhPGjRC1PyJIQ==$UZFQqu9V+NQbsOyLV7DnYFjyPXqckOSYV0W0LuJLinU=', 'E049', NULL, TRUE, NULL),
  ('procurement', 'pbkdf2_sha256$600000$wqYs/lUkVXAOd//c2+B96g==$0QiItm1L0J7CZNigpz53cn+qswzixBhfF48/4NTO7vY=', 'E050', NULL, TRUE, NULL),
  ('e051', 'pbkdf2_sha256$600000$AJqxvYRiZrKUR2QBq0EV8g==$bVeRFqLI5+dTwRLbSzOvam2oqmcusF5tcuLwKj4b88Y=', 'E051', NULL, TRUE, NULL),
  ('warehouse', 'pbkdf2_sha256$600000$5L6ysxgAfvHwb1kY8T2a6Q==$RSwO5kHIwlGkWw69B1TkfosG5RG279H3VOAYKyt7P3c=', 'E052', NULL, TRUE, NULL),
  ('e053', 'pbkdf2_sha256$600000$dmzMM0ti9DCYEo2ypRBRCg==$x4C67durkjML8PRp01r3gPnBVcCnNDRAHIqL3Xx2uYY=', 'E053', NULL, TRUE, NULL),
  ('employee', 'pbkdf2_sha256$600000$9111jrHQx4b5dL1QXpF7eQ==$n3UuQVNiznUfv1Joeg9vgDygBnUWitFmwp8LP9fFxFE=', 'E054', NULL, TRUE, NULL),
  ('e055', 'pbkdf2_sha256$600000$ZZGIdrTX3GXuyv72kU+D2A==$JKDjewQIx3I1vwY3FAJOznFzbT+OkCi68EGhm3VzujE=', 'E055', NULL, TRUE, NULL),
  ('customer01', 'pbkdf2_sha256$600000$rA7hFg3k0PSZxyP35tG2dQ==$e7vo9NtcKeZc5EvxixVo5R6hgVclnu0uB/rvbXTAcrY=', NULL, 1, TRUE, NULL),
  ('customer02', 'pbkdf2_sha256$600000$HdXVspJXgBVtBdMrAYkLVQ==$csTclGKNKANVxBt193hvSRSfN3midBWNqBZFvJXEygg=', NULL, 1, TRUE, NULL),
  ('customer03', 'pbkdf2_sha256$600000$4JWcDqXfxM8wTKNU0S0NcQ==$376VWLIRUeoouFnWrcWV/TwyGvoh4J+lwXzrlaqv8po=', NULL, 2, TRUE, NULL);

-- 11) Role ของผู้ใช้ (พนักงานทุกคนได้ EMPLOYEE + Role ตามตำแหน่ง; ลูกค้าได้ CUSTOMER)
INSERT INTO user_roles (user_id, role_id)
SELECT u.user_id, r.role_id FROM (VALUES
  ('ceo', 'EMPLOYEE'),
  ('ceo', 'CEO'),
  ('hr.manager', 'EMPLOYEE'),
  ('hr.manager', 'HR_MANAGER'),
  ('hr.staff', 'EMPLOYEE'),
  ('hr.staff', 'HR_STAFF'),
  ('e004', 'EMPLOYEE'),
  ('e004', 'HR_STAFF'),
  ('payroll', 'EMPLOYEE'),
  ('payroll', 'PAYROLL_OFFICER'),
  ('e006', 'EMPLOYEE'),
  ('e006', 'PAYROLL_OFFICER'),
  ('finance.manager', 'EMPLOYEE'),
  ('finance.manager', 'FINANCE_MANAGER'),
  ('accountant', 'EMPLOYEE'),
  ('accountant', 'ACCOUNTANT'),
  ('e009', 'EMPLOYEE'),
  ('e009', 'ACCOUNTANT'),
  ('e010', 'EMPLOYEE'),
  ('e010', 'ACCOUNTANT'),
  ('sales.manager', 'EMPLOYEE'),
  ('sales.manager', 'SALES_MANAGER'),
  ('sales', 'EMPLOYEE'),
  ('sales', 'SALES_STAFF'),
  ('e013', 'EMPLOYEE'),
  ('e013', 'SALES_STAFF'),
  ('e014', 'EMPLOYEE'),
  ('e014', 'SALES_STAFF'),
  ('e015', 'EMPLOYEE'),
  ('e015', 'SALES_STAFF'),
  ('pm', 'EMPLOYEE'),
  ('pm', 'PROJECT_MANAGER'),
  ('e017', 'EMPLOYEE'),
  ('e017', 'PROJECT_MANAGER'),
  ('e018', 'EMPLOYEE'),
  ('e018', 'PROJECT_MANAGER'),
  ('e019', 'EMPLOYEE'),
  ('e019', 'PROJECT_MANAGER'),
  ('e020', 'EMPLOYEE'),
  ('e020', 'TEAM_LEADER'),
  ('teamlead', 'EMPLOYEE'),
  ('teamlead', 'TEAM_LEADER'),
  ('teamlead', 'DEVELOPER'),
  ('e022', 'EMPLOYEE'),
  ('e022', 'TEAM_LEADER'),
  ('e022', 'DEVELOPER'),
  ('developer', 'EMPLOYEE'),
  ('developer', 'DEVELOPER'),
  ('e024', 'EMPLOYEE'),
  ('e024', 'DEVELOPER'),
  ('e025', 'EMPLOYEE'),
  ('e025', 'DEVELOPER'),
  ('e026', 'EMPLOYEE'),
  ('e026', 'DEVELOPER'),
  ('e027', 'EMPLOYEE'),
  ('e027', 'DEVELOPER'),
  ('e028', 'EMPLOYEE'),
  ('e028', 'DEVELOPER'),
  ('e029', 'EMPLOYEE'),
  ('e029', 'DEVELOPER'),
  ('e030', 'EMPLOYEE'),
  ('e030', 'DEVELOPER'),
  ('e031', 'EMPLOYEE'),
  ('e031', 'DEVELOPER'),
  ('e032', 'EMPLOYEE'),
  ('e032', 'DEVELOPER'),
  ('e033', 'EMPLOYEE'),
  ('e033', 'DEVELOPER'),
  ('e034', 'EMPLOYEE'),
  ('e034', 'DEVELOPER'),
  ('e035', 'EMPLOYEE'),
  ('e035', 'DEVELOPER'),
  ('e036', 'EMPLOYEE'),
  ('e036', 'DEVELOPER'),
  ('e037', 'EMPLOYEE'),
  ('e037', 'DEVELOPER'),
  ('e038', 'EMPLOYEE'),
  ('e038', 'DEVELOPER'),
  ('e039', 'EMPLOYEE'),
  ('e039', 'DEVELOPER'),
  ('e040', 'EMPLOYEE'),
  ('e040', 'QA_TESTER'),
  ('e040', 'TEAM_LEADER'),
  ('qa', 'EMPLOYEE'),
  ('qa', 'QA_TESTER'),
  ('e042', 'EMPLOYEE'),
  ('e042', 'QA_TESTER'),
  ('e043', 'EMPLOYEE'),
  ('e043', 'QA_TESTER'),
  ('e044', 'EMPLOYEE'),
  ('e044', 'QA_TESTER'),
  ('e045', 'EMPLOYEE'),
  ('e045', 'IT_SUPPORT'),
  ('itsupport', 'EMPLOYEE'),
  ('itsupport', 'IT_SUPPORT'),
  ('e047', 'EMPLOYEE'),
  ('e047', 'IT_SUPPORT'),
  ('sysadmin', 'EMPLOYEE'),
  ('sysadmin', 'IT_SUPPORT'),
  ('sysadmin', 'SYSTEM_ADMIN'),
  ('superadmin', 'EMPLOYEE'),
  ('superadmin', 'IT_SUPPORT'),
  ('superadmin', 'SUPER_ADMIN'),
  ('procurement', 'EMPLOYEE'),
  ('procurement', 'PROCUREMENT_OFFICER'),
  ('e051', 'EMPLOYEE'),
  ('e051', 'PROCUREMENT_OFFICER'),
  ('warehouse', 'EMPLOYEE'),
  ('warehouse', 'WAREHOUSE_OFFICER'),
  ('e053', 'EMPLOYEE'),
  ('e053', 'WAREHOUSE_OFFICER'),
  ('employee', 'EMPLOYEE'),
  ('e055', 'EMPLOYEE'),
  ('customer01', 'CUSTOMER'),
  ('customer02', 'CUSTOMER'),
  ('customer03', 'CUSTOMER')
) AS m(username, role_code)
JOIN users u ON u.username = m.username
JOIN roles r ON r.role_code = m.role_code;

-- 12) setval(): รีเซ็ต sequence ของตารางที่ระบุ id เอง และตารางที่เพิ่มข้อมูลในไฟล์นี้
DO $$
DECLARE r record; seq text; mx bigint;
BEGIN
  FOR r IN SELECT * FROM (VALUES
      ('departments', 'dept_id'), ('positions', 'position_id'), ('customers', 'customer_id'), ('users', 'user_id'),
      ('salaries', 'salary_id'), ('project_assignments', 'assignment_id'),
      ('employee_position_history', 'history_id'), ('employee_department_history', 'history_id')) AS t(tbl, col)
  LOOP
    seq := pg_get_serial_sequence(r.tbl, r.col);
    EXECUTE format('SELECT max(%I) FROM %I', r.col, r.tbl) INTO mx;
    PERFORM setval(seq, COALESCE(mx, 1), mx IS NOT NULL);
  END LOOP;
END $$;

-- 13) ตรวจผลก่อน COMMIT (ถ้าไม่ตรงจะ RAISE และ ROLLBACK ทั้งไฟล์)
DO $$
DECLARE n int;
BEGIN
  n := (SELECT count(*) FROM employees);
  IF NOT (n = 55) THEN RAISE EXCEPTION 'พนักงานต้องมี 55 คน (ได้ %)', n; END IF;
  n := (SELECT count(*) FROM departments);
  IF NOT (n >= 8) THEN RAISE EXCEPTION 'แผนกต้องมีอย่างน้อย 8 (ได้ %)', n; END IF;
  n := (SELECT count(*) FROM projects);
  IF NOT (n >= 8) THEN RAISE EXCEPTION 'โครงการต้องมีอย่างน้อย 8 (ได้ %)', n; END IF;
  n := (SELECT count(*) FROM customers);
  IF NOT (n >= 10) THEN RAISE EXCEPTION 'ลูกค้าต้องมีอย่างน้อย 10 (ได้ %)', n; END IF;
  n := (SELECT count(*) FROM employees e WHERE NOT EXISTS (SELECT 1 FROM users u WHERE u.emp_id = e.emp_id));
  IF NOT (n = 0) THEN RAISE EXCEPTION 'พนักงานทุกคนต้องมีบัญชีผู้ใช้ (ได้ %)', n; END IF;
  n := (SELECT count(*) FROM roles r WHERE NOT EXISTS (SELECT 1 FROM user_roles ur JOIN users u ON u.user_id = ur.user_id WHERE ur.role_id = r.role_id AND u.is_active));
  IF NOT (n = 0) THEN RAISE EXCEPTION 'ทุก Role ต้องมีบัญชีที่ใช้งานได้อย่างน้อย 1 (ได้ %)', n; END IF;
  n := (SELECT count(*) FROM users u JOIN user_roles ur ON ur.user_id = u.user_id JOIN roles r ON r.role_id = ur.role_id WHERE r.role_code IN ('SUPER_ADMIN','SYSTEM_ADMIN') AND u.is_active);
  IF NOT (n >= 2) THEN RAISE EXCEPTION 'ต้องมีผู้ดูแลระบบมากกว่า 1 บัญชี (ได้ %)', n; END IF;
  n := (SELECT count(*) FROM users WHERE customer_id IS NOT NULL);
  IF NOT (n >= 1) THEN RAISE EXCEPTION 'ต้องมีบัญชีลูกค้า (ได้ %)', n; END IF;
  n := (SELECT count(*) FROM salaries WHERE emp_id = 'E055');
  IF NOT (n = 0) THEN RAISE EXCEPTION 'E055 ต้องไม่มีเงินเดือน (edge case) (ได้ %)', n; END IF;
  n := (SELECT count(*) FROM employees WHERE profile_image_path = 'avatars/' || emp_id || '.svg');
  IF NOT (n = 55) THEN RAISE EXCEPTION 'พนักงานทุกคนต้องมีรูปโปรไฟล์เริ่มต้น (avatars/E001.svg ... E055.svg) (ได้ %)', n; END IF;
  n := (SELECT count(*) FROM v_current_salary WHERE emp_id IN ('E054','E055'));
  IF NOT (n = 0) THEN RAISE EXCEPTION 'E054/E055 ต้องยังไม่มีเงินเดือนที่มีผล (edge case) (ได้ %)', n; END IF;
  n := (SELECT count(*) FROM (SELECT emp_id FROM salaries GROUP BY emp_id HAVING count(*) >= 3) x);
  IF NOT (n >= 5) THEN RAISE EXCEPTION 'ต้องมีพนักงานที่ปรับเงินเดือนหลายครั้ง (ได้ %)', n; END IF;
  n := (SELECT count(*) FROM v_active_assignments WHERE emp_id = 'E023');
  IF NOT (n = 2) THEN RAISE EXCEPTION 'E023 ต้องรับผิดชอบ 2 โครงการที่ยังเปิด (ได้ %)', n; END IF;
  n := (SELECT count(*) FROM project_assignments WHERE end_date IS NOT NULL);
  IF NOT (n >= 5) THEN RAISE EXCEPTION 'ต้องมีการมอบหมายที่ปิดแล้ว (ได้ %)', n; END IF;
  n := (SELECT count(*) FROM project_assignments pa JOIN projects p USING (project_id) WHERE pa.end_date IS NULL AND p.status IN ('COMPLETED','CANCELLED'));
  IF NOT (n = 0) THEN RAISE EXCEPTION 'โครงการที่ปิดแล้วต้องไม่มีการมอบหมายที่เปิดอยู่ (ได้ %)', n; END IF;
  n := (SELECT count(*) FROM (SELECT emp_id FROM project_assignments WHERE end_date IS NULL GROUP BY emp_id HAVING sum(allocation_pct) > 100) x);
  IF NOT (n = 0) THEN RAISE EXCEPTION 'สัดส่วนการจัดสรรที่เปิดอยู่ต่อคนต้องไม่เกิน 100 (ได้ %)', n; END IF;
  n := (SELECT count(DISTINCT status) FROM projects WHERE status IN ('ACTIVE','COMPLETED','CANCELLED'));
  IF NOT (n = 3) THEN RAISE EXCEPTION 'ต้องมีโครงการ ACTIVE, COMPLETED, CANCELLED (ได้ %)', n; END IF;
END $$;

COMMIT;
