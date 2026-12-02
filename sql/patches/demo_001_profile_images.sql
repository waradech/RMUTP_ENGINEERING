SET client_encoding = 'UTF8';
-- =====================================================================
-- RMUTP ENGINEERING | sql/patches/demo_001_profile_images.sql
-- ใส่รูปโปรไฟล์เริ่มต้นให้พนักงาน E001-E055 ในฐาน demo ที่โหลด demo_data.sql รุ่นก่อนหน้าไปแล้ว
-- (demo_data.sql รุ่นปัจจุบันใส่ profile_image_path ตั้งแต่ INSERT แล้ว ฐานที่สร้างใหม่ไม่ต้องรันไฟล์นี้)
--
-- ไฟล์รูป: frontend/static/avatars/E001.svg ... E055.svg (สร้างด้วย scripts/gen_avatars.py)
-- วิธีรัน: psql -d rmutp_engineering_demo -X -v ON_ERROR_STOP=1 -f sql/patches/demo_001_profile_images.sql
-- ความปลอดภัย:
--   * แก้เฉพาะพนักงาน E001-E055 ที่ profile_image_path ยังว่าง (ไม่ทับรูปที่อัปโหลดแล้ว) รันซ้ำได้
--   * ตรวจผลก่อน COMMIT ถ้าไม่ครบ 55 คนจะ ROLLBACK ทั้งหมด
--   * trigger trg_employees_updated_at จะปรับ updated_at ของแถวที่ถูกแก้ตามปกติ
-- =====================================================================
BEGIN;

UPDATE employees
   SET profile_image_path = 'avatars/' || emp_id || '.svg'
 WHERE emp_id ~ '^E0(0[1-9]|[1-4][0-9]|5[0-5])$'
   AND profile_image_path IS NULL
   AND deleted_at IS NULL;

DO $$
DECLARE n int;
BEGIN
  SELECT count(*) INTO n FROM employees WHERE profile_image_path IS NOT NULL AND emp_id ~ '^E0(0[1-9]|[1-4][0-9]|5[0-5])$';
  IF n <> 55 THEN RAISE EXCEPTION 'พนักงาน E001-E055 ต้องมีรูปโปรไฟล์ครบ 55 คน (ได้ %)', n; END IF;
END $$;

COMMIT;
