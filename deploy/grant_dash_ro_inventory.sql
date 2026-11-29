-- =====================================================================================
--  grant_dash_ro_inventory.sql — ย้ายแหล่งข้อมูลคลังของ Dashboard ไปที่ database chk_inventory (ADR 0006)
--  ให้ DBA รันบน "master" ด้วยสิทธิ์ superuser — slave .119 สั่งเขียนไม่ได้ (สิทธิ์ replicate ไปเอง)
--  ทุกขั้นเป็น GRANT/REVOKE SELECT เท่านั้น ไม่มีการแก้ข้อมูล
--
--  ลำดับ:
--    ขั้น A (ก่อนเขียนโค้ดเสร็จ)  : เชื่อมต่อ database chk_inventory แล้วรัน — ให้ dash_ro อ่านตารางที่แอปใช้ + คอลัมน์ login ของ officer
--    ขั้น B (หลัง deploy เสร็จ)   : ถอนสิทธิ์ชั่วคราวที่ให้ไว้ตอนสำรวจ (ทั้ง chk_inventory และ chk_hosxe)
--  ตรวจ database ปัจจุบันก่อนรันทุกครั้ง:  SELECT current_database();
-- =====================================================================================

-- ─────────────── ขั้น A — รันใน database chk_inventory ───────────────
-- SELECT current_database();   -- ต้องได้ chk_inventory
GRANT CONNECT ON DATABASE chk_inventory TO dash_ro;
GRANT USAGE ON SCHEMA public TO dash_ro;
ALTER ROLE dash_ro IN DATABASE chk_inventory SET default_transaction_read_only = on;

-- ตารางคลังที่แอปอ่าน (ไม่มีข้อมูลผู้ป่วย)
GRANT SELECT ON stock_department, stock_item, stock_item_type, stock_warehouse,
                stock_draw_stat, stock_draw, stock_draw_item, stock_draw_list,
                stock_subdraw, stock_subdraw_list, stock_opitemrece_request,
                stock_manual_head, stock_manual_item, stock_item_list, stock_item_mrp
             TO dash_ro;

-- ตาราง officer: เฉพาะคอลัมน์ที่ใช้ตรวจ login (เหมือนที่เคยให้ใน chk_hosxe)
GRANT SELECT (officer_login_name, officer_name, officer_login_password,
              officer_login_password_md5, officer_active) ON officer TO dash_ro;


-- ─────────────── ขั้น B — หลัง deploy เวอร์ชันที่อ่าน chk_inventory และ smoke ผ่านแล้ว ───────────────
-- B1) รันใน database chk_inventory: ถอนตาราง stock_ ที่ให้ไว้ชั่วคราวทั้งกลุ่ม แล้วให้คืนเฉพาะที่ใช้ (ซ้ำกับขั้น A)
-- DO $$
-- DECLARE t text;
-- BEGIN
--   FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename LIKE 'stock\_%' LOOP
--     EXECUTE format('REVOKE SELECT ON %I FROM dash_ro', t);
--   END LOOP;
-- END $$;
-- GRANT SELECT ON stock_department, stock_item, stock_item_type, stock_warehouse,
--                 stock_draw_stat, stock_draw, stock_draw_item, stock_draw_list,
--                 stock_subdraw, stock_subdraw_list, stock_opitemrece_request,
--                 stock_manual_head, stock_manual_item, stock_item_list, stock_item_mrp
--              TO dash_ro;
--
-- B2) รันใน database chk_hosxe: แอปไม่อ่าน chk_hosxe อีกแล้ว — ถอนทุกอย่างที่เคยให้ (ทั้งของเดิมและของชั่วคราว)
-- DO $$
-- DECLARE t text;
-- BEGIN
--   FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename LIKE 'stock\_%' LOOP
--     EXECUTE format('REVOKE SELECT ON %I FROM dash_ro', t);
--   END LOOP;
-- END $$;
-- REVOKE SELECT ON opitemrece, opitemrece_inv, opitemrece_inventory, opitemrece_finance_delete,
--                  opitemrece_stock_draw, medpay_ipd, health_med_service_medication, officer FROM dash_ro;
-- REVOKE CONNECT ON DATABASE chk_hosxe FROM dash_ro;   -- ทำเมื่อแน่ใจว่าไม่มีอะไรอ่าน chk_hosxe แล้ว
--
-- ตรวจผล (รันในแต่ละ database) — ต้องเหลือเฉพาะตารางในขั้น A:
-- SELECT table_name, string_agg(privilege_type, ',') FROM information_schema.table_privileges
-- WHERE grantee = 'dash_ro' GROUP BY 1 ORDER BY 1;
