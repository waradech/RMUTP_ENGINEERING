SET client_encoding = 'UTF8';   -- must be the first statement, before any Thai text in this file
-- =====================================================================
-- RMUTP ENGINEERING | Schema v0.4 patch 001 (2026-11-28)
-- แก้ข้อความ error ของ fn_project_assignments_guard กรณีโครงการถูก soft delete
--   เดิม: "โครงการ P905 ปิดแล้ว (ACTIVE) ..." (แสดงสถานะผิด)
--   ใหม่: "โครงการ P905 ถูกลบแล้ว (soft delete เมื่อ <เวลา>) ..."
-- พฤติกรรม (ปฏิเสธ/อนุญาต) ไม่เปลี่ยน เปลี่ยนเฉพาะข้อความ
-- ใช้กับฐานที่สร้างจาก sql/schema.sql v0.4 ก่อน patch นี้ (ฐานที่สร้างใหม่จาก schema.sql ปัจจุบันมีแก้แล้ว ไม่ต้องรัน)
-- วิธีรัน: psql -d <db> -v ON_ERROR_STOP=1 -f sql/patches/v0.4_patch001_assignment_guard_message.sql
-- body ของฟังก์ชันต้องตรงกับ sql/schema.sql ทุกตัวอักษร
-- =====================================================================
BEGIN;
CREATE OR REPLACE FUNCTION fn_project_assignments_guard() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE st VARCHAR(20); del TIMESTAMPTZ;
BEGIN
  IF NEW.end_date IS NULL THEN
    SELECT status, deleted_at INTO st, del FROM projects WHERE project_id = NEW.project_id FOR SHARE;
    -- patch 001 (2026-11-28): แยกข้อความกรณี soft delete ออกจากกรณีปิดโครงการ (เดิมแสดงสถานะ ACTIVE ผิด)
    IF del IS NOT NULL THEN
      RAISE EXCEPTION 'โครงการ % ถูกลบแล้ว (soft delete เมื่อ %) ห้ามมอบหมายพนักงานเพิ่มหรือเปิดการมอบหมายซ้ำ', NEW.project_id, del;
    ELSIF st IN ('COMPLETED','CANCELLED') THEN
      RAISE EXCEPTION 'โครงการ % ปิดแล้ว (%) ห้ามมอบหมายพนักงานเพิ่มหรือเปิดการมอบหมายซ้ำ', NEW.project_id, st;
    END IF;
  END IF;
  RETURN NEW;
END $$;
COMMIT;
