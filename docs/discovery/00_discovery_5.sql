-- =====================================================================================
--  00_discovery_5.sql — ตามหาตารางยอดคงเหลือของห้องจ่ายยา (PostgreSQL 15)
--  รอบ 4 พบว่า pg_stat บน Slave เป็น 0 หมด (ใช้บอกจำนวนแถวไม่ได้) → รอบนี้ใช้ count(*) จริง
--  รันบน Slave .119 · SELECT ล้วน · รันทีละข้อ แล้วแปะผลกลับมา
-- =====================================================================================


-- R5-1) จำนวนแถวจริงของตารางผู้ต้องสงสัยทั้งหมด
SELECT 'stock_item_list' AS t, count(*) FROM stock_item_list
UNION ALL SELECT 'stock_draw_stat',            count(*) FROM stock_draw_stat
UNION ALL SELECT 'stock_item_balance_history', count(*) FROM stock_item_balance_history
UNION ALL SELECT 'stock_daily_balance_record', count(*) FROM stock_daily_balance_record
UNION ALL SELECT 'stock_item_month_rate',      count(*) FROM stock_item_month_rate
UNION ALL SELECT 'stock_summary',              count(*) FROM stock_summary
UNION ALL SELECT 'stock_expire',               count(*) FROM stock_expire
UNION ALL SELECT 'stock_snapshot_detail',      count(*) FROM stock_snapshot_detail
UNION ALL SELECT 'stock_trancation',           count(*) FROM stock_trancation
UNION ALL SELECT 'stock_trancation_itemdata',  count(*) FROM stock_trancation_itemdata
UNION ALL SELECT 'stock_item_history',         count(*) FROM stock_item_history
UNION ALL SELECT 'stock_opitemrece',           count(*) FROM stock_opitemrece
UNION ALL SELECT 'stock_opitemrece.dept1',     count(*) FROM stock_opitemrece WHERE department_id = 1
ORDER BY 2 DESC;


-- R5-2) คอลัมน์ของตารางที่น่าจะมียอดคงเหลือ ถ้ามีแถว (ดู department / item / lot / จำนวน)
SELECT table_name, string_agg(column_name, ', ' ORDER BY ordinal_position) AS cols
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name IN ('stock_item_list', 'stock_draw_stat', 'stock_item_balance_history',
                     'stock_daily_balance_record', 'stock_summary', 'stock_expire',
                     'stock_snapshot_detail', 'stock_item_history')
GROUP BY table_name
ORDER BY 1;


-- R5-3) หน้าจอ HOSxP ของห้องจ่ายยาแสดง Acyclovir 400 mg อย่างไร? ขอยอดที่หน้าจอ HOSxP โชว์ตอนนี้
--       (ยอดรับ / ยอดคงเหลือ) เพื่อใช้เป็นเลขเป้าหมายที่ SQL ต้องคำนวณให้ตรง
--       แล้วรันข้อนี้ดูว่ายอดใช้ + ยอดเบิกเข้าของห้องจ่ายยาเป็นอย่างไร
SELECT si.item_name,
       (SELECT sum(di.draw_qty) FROM stock_draw_item di
          JOIN stock_draw dr ON dr.stock_draw_id = di.stock_draw_id
         WHERE dr.department_id = 1 AND di.item_id = si.item_id) AS drawn_in_all_time,
       (SELECT sum(o.qty) FROM stock_opitemrece o
         WHERE o.department_id = 1 AND o.item_id = si.item_id)  AS dispensed_all_time,
       (SELECT min(dr.stock_draw_date) FROM stock_draw_item di
          JOIN stock_draw dr ON dr.stock_draw_id = di.stock_draw_id
         WHERE dr.department_id = 1 AND di.item_id = si.item_id) AS first_draw,
       si.onhand_qty, si.balance_qty, si.avg_month_use_qty, si.item_min_qty, si.item_max_qty
FROM stock_item si
WHERE si.item_name IN ('Acyclovir 400 mg', 'Amoxicillin 500mg', 'Omeprazole 20mg')
ORDER BY 1;
