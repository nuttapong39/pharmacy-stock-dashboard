-- =====================================================================================
--  00_discovery_7.sql — ตารางที่มีข้อมูลและน่าจะเก็บ "ยอดรับ/ยอดตั้งต้น" ของห้องจ่ายยา
--  ผู้ต้องสงสัยจากรอบ 6 (นับแถวจริง): stock_draw_list_tx 766 · stock_manual_item 2,106 ·
--  stock_manual_head 125 · stock_export_inventory 2,220 · stock_item_warehouse 305
--  รันบน Slave .119 · SELECT ล้วน · รันทีละข้อ แล้วแปะผลกลับมา
-- =====================================================================================


-- R7-1) คอลัมน์ของ 5 ตารางผู้ต้องสงสัย
SELECT table_name, string_agg(column_name, ', ' ORDER BY ordinal_position) AS cols
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name IN ('stock_draw_list_tx', 'stock_manual_item', 'stock_manual_head',
                     'stock_export_inventory', 'stock_item_warehouse')
GROUP BY table_name
ORDER BY 1;


-- R7-2) ตัวอย่าง 5 แถวล่าสุดของ stock_draw_list_tx (ดูทุกคอลัมน์ — แถว tx ของใบเบิกห้องจ่ายยา?)
SELECT *
FROM stock_draw_list_tx
ORDER BY 1 DESC
LIMIT 5;


-- R7-3) ตัวอย่าง 5 แถวล่าสุดของ stock_manual_head และ stock_manual_item (น่าจะเป็นใบตรวจนับ/ยอดยกมา)
SELECT * FROM stock_manual_head ORDER BY 1 DESC LIMIT 5;

SELECT mi.*
FROM stock_manual_item mi
ORDER BY 1 DESC
LIMIT 5;
