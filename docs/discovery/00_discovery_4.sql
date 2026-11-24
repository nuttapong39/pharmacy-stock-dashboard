-- =====================================================================================
--  00_discovery_4.sql — หาตารางที่ถือ "ยอดคงเหลือ" จริงของห้องจ่ายยา (PostgreSQL 15)
--  เหตุผล: R3-3 พบ stock_draw_list มีแถวเดียว → สมมติฐาน A1 (คงเหลือ = stock_draw_list) ใช้ไม่ได้
--  รันบน Slave .119 · SELECT ล้วน · รันทีละข้อ แล้วแปะผลกลับมา
-- =====================================================================================


-- R4-1) คอลัมน์ทั้งหมดของ stock_draw_item (ตารางนี้มี 1,269 แถว / ห้องจ่ายยา 220 แถว)
SELECT column_name, data_type
FROM information_schema.columns
WHERE table_name = 'stock_draw_item'
ORDER BY ordinal_position;


-- R4-2) ตัวอย่าง 10 แถวล่าสุดของห้องจ่ายยา (ดูทุกคอลัมน์)
SELECT di.*, dr.stock_draw_date, dr.stock_draw_type_id
FROM stock_draw_item di
JOIN stock_draw dr ON dr.stock_draw_id = di.stock_draw_id
WHERE dr.department_id = 1
ORDER BY dr.stock_draw_date DESC, di.stock_draw_item_id DESC
LIMIT 10;


-- R4-3) ตารางทุกตัวที่มีคอลัมน์ชื่อคล้าย "คงเหลือ" และมี item_id (ผู้ต้องสงสัยของยอดคงเหลือ)
SELECT c.table_name,
       string_agg(c.column_name, ', ' ORDER BY c.ordinal_position) FILTER (
           WHERE c.column_name ~* '(left|remain|balance|onhand|qty)') AS qty_columns
FROM information_schema.columns c
WHERE c.table_schema = 'public'
  AND c.table_name LIKE 'stock\_%'
  AND c.table_name IN (SELECT table_name FROM information_schema.columns
                       WHERE table_schema = 'public' AND column_name = 'item_id')
GROUP BY c.table_name
HAVING count(*) FILTER (WHERE c.column_name ~* '(left|remain|balance|onhand)') > 0
ORDER BY 1;


-- R4-4) จำนวนแถวของตารางสต็อกหลักทุกตัว (บอกว่าตารางไหนมีข้อมูลจริง)
SELECT relname AS tbl, n_live_tup AS approx_rows
FROM pg_stat_user_tables
WHERE relname LIKE 'stock\_%'
ORDER BY n_live_tup DESC
LIMIT 40;
