-- =====================================================================================
--  00_discovery.sql — สำรวจโครงสร้างตารางคลังใน HOSxP (PostgreSQL 15) ก่อนเขียน SQL จริง
--  รันบน Slave .119 (read-only) · ทุกคำสั่งเป็น SELECT ล้วน ไม่แก้ข้อมูล
--  วิธีส่งผล: รันทีละข้อ แล้ว Export ผลเป็น CSV ลงโฟลเดอร์ใดก็ได้ (เช่น docs/discovery/results/)
--             ตั้งชื่อไฟล์ตามหัวข้อ เช่น A_columns.csv, B_departments.csv
-- =====================================================================================


-- A) คอลัมน์ทั้งหมดของตารางที่น่าจะเกี่ยวข้อง  → A_columns.csv
SELECT table_name, ordinal_position, column_name, data_type
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name IN (
      'stock_department', 'stock_department_type',
      'stock_item', 'stock_item_type', 'stock_item_unit', 'stock_item_status',
      'stock_item_department', 'stock_item_department_stat',
      'stock_department_item', 'stock_department_item_level',
      'stock_item_remain', 'stock_remain_summary', 'stock_item_mrp',
      'stock_card', 'stock_subcard', 'stockcard',
      'stock_opitemrece', 'opitemrece_inventory', 'opitemrece_stock_draw',
      'stock_draw', 'stock_draw_list', 'stock_draw_item',
      'stock_subdraw', 'stock_subdraw_list',
      'stock_subtransfer', 'stock_subtransfer_detail',
      'stock_dep_lot_tran', 'stock_dep_lot_tran_list',
      'stock_dep_request', 'stock_dep_request_list',
      'stock_cutpay', 'stock_cutpay_list'
  )
ORDER BY table_name, ordinal_position;


-- B) รายชื่อคลังทั้งหมด (47 แถว) — ใช้หา "คลังยา"  → B_departments.csv
SELECT * FROM stock_department ORDER BY 1;


-- C) จำนวนแถวจริงของตารางที่ pg_class แสดง -1 (ยังไม่เคยถูก ANALYZE จึงไม่รู้จำนวน)
--    → C_rowcounts.csv
SELECT 'stock_item_department'      AS t, count(*) FROM stock_item_department      UNION ALL
SELECT 'stock_item_department_stat',      count(*) FROM stock_item_department_stat UNION ALL
SELECT 'stock_department_item',           count(*) FROM stock_department_item      UNION ALL
SELECT 'stock_department_item_level',     count(*) FROM stock_department_item_level UNION ALL
SELECT 'stock_item_remain',               count(*) FROM stock_item_remain          UNION ALL
SELECT 'stock_remain_summary',            count(*) FROM stock_remain_summary       UNION ALL
SELECT 'stock_card',                      count(*) FROM stock_card                 UNION ALL
SELECT 'stock_subcard',                   count(*) FROM stock_subcard              UNION ALL
SELECT 'stockcard',                       count(*) FROM stockcard                  UNION ALL
SELECT 'stock_draw_list',                 count(*) FROM stock_draw_list            UNION ALL
SELECT 'stock_subtransfer_detail',        count(*) FROM stock_subtransfer_detail   UNION ALL
SELECT 'stock_dep_lot_tran_list',         count(*) FROM stock_dep_lot_tran_list    UNION ALL
SELECT 'stock_dep_request_list',          count(*) FROM stock_dep_request_list     UNION ALL
SELECT 'stock_cutpay_list',               count(*) FROM stock_cutpay_list;


-- D) ตารางที่มีทั้งคอลัมน์ "คลัง" และ "Lot/วันหมดอายุ" — น่าจะเป็นที่เก็บยอดคงเหลือราย Lot
--    → D_lot_tables.csv
SELECT table_name,
       string_agg(column_name, ', ' ORDER BY ordinal_position) AS matched_columns
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name LIKE 'stock%'
  AND column_name ~* '(department_id|lot|expire|exp_date|remain|balance|qty)'
GROUP BY table_name
HAVING bool_or(column_name ~* 'department')
   AND bool_or(column_name ~* '(lot|expire)')
ORDER BY table_name;
