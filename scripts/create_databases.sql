SET client_encoding = 'UTF8';   -- R1: must be the first statement, before any Thai text in this file
-- =====================================================================
-- RMUTP ENGINEERING | scripts/create_databases.sql | PostgreSQL 17 | v0.4
-- สถานะ: ยังไม่ได้รันจริง (Static Review เท่านั้น)
-- หน้าที่: สร้างฐานข้อมูล Demo และ Test แยกกัน (R2 / MASTER_PROMPT ข้อ 6.9, 12)
--
-- วิธีรัน (ต้องใช้ psql และผู้ใช้ที่มีสิทธิ์ CREATEDB เช่น postgres):
--   psql -U postgres -d postgres -v ON_ERROR_STOP=1 -f scripts/create_databases.sql
-- แล้วสร้าง Schema ในแต่ละฐาน:
--   psql -U postgres -d rmutp_engineering_test -v ON_ERROR_STOP=1 -f sql/schema.sql
--   psql -U postgres -d rmutp_engineering_demo -v ON_ERROR_STOP=1 -f sql/schema.sql
--
-- หมายเหตุ:
--   * CREATE DATABASE รันใน transaction ไม่ได้ ไฟล์นี้จึงไม่มี BEGIN/COMMIT
--     และใน pgAdmin ต้องรันทีละคำสั่ง (ถ้ารันทั้งไฟล์พร้อมกันจะ error)
--   * ถ้ามีฐานชื่อเดียวกันอยู่แล้ว คำสั่งจะล้มเหลวและหยุด (ON_ERROR_STOP) โดยไม่แตะฐานเดิม
--     ไฟล์นี้ไม่มี DROP DATABASE โดยเจตนา
--   * TEMPLATE template0 จำเป็นเมื่อกำหนด ENCODING ต่างจาก template1
--     บน Windows ใช้ UTF8 ร่วมกับ locale ของเซิร์ฟเวอร์ได้ทุกแบบ จึงไม่ระบุ LC_COLLATE/LC_CTYPE
--   * timezone ตั้งระดับฐานข้อมูล: ทุกการเชื่อมต่อ (psql, pgAdmin, Backend) จะได้ Asia/Bangkok
--     โดยไม่ต้องตั้งเอง ทำให้ CURRENT_DATE ใน v_current_salary และ DEFAULT CURRENT_DATE ตรงกับเวลาไทย
-- =====================================================================

CREATE DATABASE rmutp_engineering_demo
  WITH ENCODING 'UTF8'
       TEMPLATE template0;

CREATE DATABASE rmutp_engineering_test
  WITH ENCODING 'UTF8'
       TEMPLATE template0;

ALTER DATABASE rmutp_engineering_demo SET timezone TO 'Asia/Bangkok';
ALTER DATABASE rmutp_engineering_test SET timezone TO 'Asia/Bangkok';

-- ตรวจผลหลังรัน (อ่านอย่างเดียว):
--   SELECT datname, pg_encoding_to_char(encoding) AS encoding FROM pg_database
--    WHERE datname IN ('rmutp_engineering_demo','rmutp_engineering_test');
--   SELECT d.datname, s.setconfig FROM pg_db_role_setting s JOIN pg_database d ON d.oid = s.setdatabase
--    WHERE d.datname IN ('rmutp_engineering_demo','rmutp_engineering_test');
