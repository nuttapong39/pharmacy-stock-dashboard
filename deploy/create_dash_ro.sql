-- =====================================================================================
--  create_dash_ro.sql — สร้างผู้ใช้อ่านอย่างเดียว dash_ro สำหรับแดชบอร์ดคลังย่อยห้องจ่ายยา
--  ให้ DBA รันด้วยสิทธิ์ superuser (postgres) บน "master" — slave .119 สั่งเขียนไม่ได้ (role จะ replicate ไปเอง)
--  ก่อนรัน แก้ 2 จุด:  <รหัสผ่านใหม่>  และ  <ชื่อฐานข้อมูล>  (ลบเครื่องหมาย < > ออกด้วย)
--  รหัสผ่าน: ใช้ตัวอักษร/ตัวเลข/- _ เท่านั้น ยาว ≥ 20 (สร้างด้วย python3 -c "import secrets;print(secrets.token_urlsafe(24))")
--  อย่าส่งรหัสผ่านทางแชท/ไลน์ — ใส่ลง .env บนเซิร์ฟเวอร์เท่านั้น
-- =====================================================================================

-- 1) ตรวจก่อนว่ายังไม่มี (ต้องไม่มีแถว)
SELECT rolname, rolcanlogin FROM pg_roles WHERE rolname = 'dash_ro';

-- 2) สร้าง role อ่านอย่างเดียว
CREATE ROLE dash_ro LOGIN PASSWORD '<รหัสผ่านใหม่>';
ALTER ROLE dash_ro SET default_transaction_read_only = on;
ALTER ROLE dash_ro SET statement_timeout = '10s';
GRANT CONNECT ON DATABASE <ชื่อฐานข้อมูล> TO dash_ro;
GRANT USAGE ON SCHEMA public TO dash_ro;

-- 3) สิทธิ์ SELECT เฉพาะตารางที่แอปอ่าน (ไม่มี INSERT/UPDATE/DELETE)
GRANT SELECT ON stock_department, stock_item, stock_item_type, stock_item_unit,
                stock_draw, stock_draw_item, stock_manual_head, stock_manual_item, stock_opitemrece,
                stock_subdraw, stock_subdraw_list,
                stock_dep_donation, stock_dep_donation_list TO dash_ro;      -- รับเข้าอื่น (ADR 0005)

-- 4) ตาราง officer: เฉพาะคอลัมน์ที่ใช้ตรวจ login (ไม่ให้อ่านคอลัมน์อื่นของบัญชีผู้ใช้)
GRANT SELECT (officer_login_name, officer_name, officer_login_password,
              officer_login_password_md5, officer_active) ON officer TO dash_ro;

-- 5) ตรวจผล (ต้องได้ 1 แถว, rolcanlogin = t)
SELECT rolname, rolcanlogin, rolconfig FROM pg_roles WHERE rolname = 'dash_ro';

-- ลืมรหัสผ่านภายหลัง ตั้งใหม่ได้ด้วย:  ALTER ROLE dash_ro WITH PASSWORD '<รหัสผ่านใหม่>';
-- pg_hba.conf อยู่ที่ตัวเครื่อง .119 (ไม่ replicate): ตอนนี้แอปต่อถึงขั้นตรวจรหัสผ่านแล้ว จึงน่าจะอนุญาต IP ของ
-- เซิร์ฟเวอร์ไว้อยู่ ถ้าขึ้น "no pg_hba.conf entry" ค่อยเพิ่มบรรทัด:
--   host  <ชื่อฐานข้อมูล>  dash_ro  <IP เซิร์ฟเวอร์แดชบอร์ด>/32  scram-sha-256   (หรือ md5 ตามที่ รพ. ใช้)
-- แล้ว reload:  SELECT pg_reload_conf();

-- ── เพิ่มสิทธิ์ภายหลัง (role มีอยู่แล้ว — รันเฉพาะบล็อกนี้บน master) ─────────────────────
-- 2569-11-29 ยอดคงเหลือแบบบัญชีสะสม (ADR 0005): ต้องอ่าน "รับเข้าอื่น" (บริจาค/รับคืนยา) ก่อน deploy เวอร์ชันนี้
--   GRANT SELECT ON stock_dep_donation, stock_dep_donation_list TO dash_ro;
-- ตรวจ (ต้องได้ 2 แถว):
--   SELECT table_name FROM information_schema.table_privileges
--   WHERE grantee = 'dash_ro' AND table_name IN ('stock_dep_donation', 'stock_dep_donation_list');
