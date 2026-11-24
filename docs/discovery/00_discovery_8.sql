-- =====================================================================================
--  00_discovery_8.sql — ตรวจ stock_manual_* ว่าเป็นยอดตั้งต้น/ยอดนับของคลังย่อยหรือไม่
--  รอบ 7: stock_draw_list_tx เป็นแค่ตารางธง need_calc (ไม่ใช่ยอด) → ตัดทิ้ง
--         stock_manual_item มี item_qty / remain_qty / difference_qty (difference = remain − item) น่าจะเป็นใบนับ/ปรับยอด
--  ใช้ to_jsonb() เพื่อให้ได้ "ชื่อคอลัมน์ + ค่า" ในช่องเดียว (ไม่ต้องเดาชื่อคอลัมน์ และ copy ข้อความไปแปะได้เลย)
--  รันบน Slave .119 · SELECT ล้วน · รันทีละข้อ แล้วแปะผลกลับมา
-- =====================================================================================


-- R8-1) หัวใบ stock_manual_head ล่าสุด 5 ใบ (ดูว่าคอลัมน์ไหนคือคลังย่อย / ประเภท / วันที่)
SELECT to_jsonb(h) AS head
FROM stock_manual_head h
ORDER BY h.stock_manual_id DESC
LIMIT 5;


-- R8-2) ใบนับที่มียาตัวอย่าง 3 ตัว (ทุกใบ) พร้อมหัวใบ — ดูว่าใบไหนเป็นของห้องจ่ายยา และยอดสอดคล้องกับที่จ่ายไปหรือไม่
SELECT mi.stock_manual_id, si.item_name,
       mi.item_qty, mi.remain_qty, mi.difference_qty,
       to_jsonb(h) AS head
FROM stock_manual_item mi
JOIN stock_manual_head h ON h.stock_manual_id = mi.stock_manual_id
JOIN stock_item si       ON si.item_id = mi.item_id
WHERE si.item_name IN ('Acyclovir 400 mg', 'Amoxicillin 500mg', 'Omeprazole 20mg')
ORDER BY si.item_name, mi.stock_manual_id;


-- R8-3) ตัวอย่าง stock_export_inventory และ stock_item_warehouse อย่างละ 3 แถว
SELECT 'export_inventory' AS t, to_jsonb(x) AS row FROM (SELECT * FROM stock_export_inventory LIMIT 3) x
UNION ALL
SELECT 'item_warehouse', to_jsonb(w) FROM (SELECT * FROM stock_item_warehouse LIMIT 3) w;
