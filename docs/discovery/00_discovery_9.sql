-- =====================================================================================
--  00_discovery_9.sql — ยืนยันว่า stock_manual_* คือ "ยอดรับ" ของห้องจ่ายยา (department_id = 1)
--  รอบ 8: ใบนับ MN-172 มี Acyclovir remain_qty = 1553 = "ยอดรับ" ใน example.xlsx พอดี
--         หัวใบมีคอลัมน์ department_id / draw_date / stock_manual_reason_id
--  รันบน Slave .119 · SELECT ล้วน · รันทีละข้อ แล้วแปะผลกลับมา
-- =====================================================================================


-- R9-1) ใบ manual ของยาตัวอย่าง 3 ตัว พร้อมคลังย่อย/วันที่/เหตุผล (ตารางเล็ก อ่านง่าย)
SELECT mi.stock_manual_id, h.department_id, h.draw_date, h.stock_manual_reason_id AS reason,
       h.approve, si.item_name,
       mi.item_qty, mi.stock_package_qty, mi.remain_qty, mi.difference_qty
FROM stock_manual_item mi
JOIN stock_manual_head h ON h.stock_manual_id = mi.stock_manual_id
JOIN stock_item si       ON si.item_id = mi.item_id
WHERE si.item_name IN ('Acyclovir 400 mg', 'Amoxicillin 500mg', 'Omeprazole 20mg')
ORDER BY si.item_name, h.draw_date, mi.stock_manual_id;


-- R9-2) ความหมายของ stock_manual_reason (มี 4 แถว)
SELECT to_jsonb(r) AS reason FROM stock_manual_reason r;


-- R9-3) ใบ manual ของห้องจ่ายยา (department_id = 1) แยกตามเหตุผล: กี่ใบ กี่รายการ ช่วงวันที่
SELECT h.stock_manual_reason_id AS reason, h.approve,
       count(DISTINCT h.stock_manual_id) AS docs,
       count(mi.stock_manual_item_id)    AS item_rows,
       min(h.draw_date) AS first_d, max(h.draw_date) AS last_d
FROM stock_manual_head h
LEFT JOIN stock_manual_item mi ON mi.stock_manual_id = h.stock_manual_id
WHERE h.department_id = 1
GROUP BY 1, 2
ORDER BY 1, 2;
