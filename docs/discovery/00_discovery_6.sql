-- =====================================================================================
--  00_discovery_6.sql — นับแถวจริงของ "ทุกตาราง stock_*" เพื่อหาว่าข้อมูลคลังอยู่ที่ไหน
--  รอบ 5: ตารางยอดคงเหลือที่เดา (stock_item_list, stock_summary, ...) ว่างหมด และ
--         ยอดเบิกเข้า (stock_draw_item) น้อยกว่ายอดจ่ายผู้ป่วย (Omeprazole เข้า 4000 / จ่าย 7652)
--         แปลว่ายอดตั้งต้นหรือรายการรับเข้าอยู่ที่อื่น
--  รันบน Slave .119 · SELECT ล้วน · query_to_xml ใช้นับแถวโดยไม่ต้องเขียนทีละตาราง
-- =====================================================================================


-- R6-1) จำนวนแถวจริงของทุกตาราง stock_* ที่มีข้อมูล (เรียงมากไปน้อย)
SELECT table_name,
       (xpath('/row/c/text()',
              query_to_xml(format('SELECT count(*) AS c FROM public.%I', table_name), false, true, '')))[1]::text::int AS n
FROM information_schema.tables
WHERE table_schema = 'public'
  AND table_type = 'BASE TABLE'
  AND table_name LIKE 'stock\_%'
ORDER BY n DESC, table_name
LIMIT 60;


-- R6-2) ยาตัวอย่างเดียวกัน ผ่านทางแหล่งอื่น: ห้องจ่ายยาได้ยามาทางไหนบ้าง (นับใบ ไม่ใช่จำนวน)
SELECT si.item_name,
       (SELECT count(*) FROM stock_draw_item di
          JOIN stock_draw dr ON dr.stock_draw_id = di.stock_draw_id
         WHERE dr.department_id = 1 AND di.item_id = si.item_id)            AS draw_item_rows,
       (SELECT count(*) FROM stock_subdraw_list sl
          JOIN stock_subdraw sd ON sd.stock_subdraw_id = sl.stock_subdraw_id
         WHERE sd.department_id = 1 AND sl.item_id = si.item_id)            AS subdraw_rows,
       (SELECT count(*) FROM stock_opitemrece o
         WHERE o.department_id = 1 AND o.item_id = si.item_id)              AS dispense_rows,
       (SELECT min(o.request_date) FROM stock_opitemrece o
         WHERE o.department_id = 1 AND o.item_id = si.item_id)              AS first_dispense,
       (SELECT max(o.request_date) FROM stock_opitemrece o
         WHERE o.department_id = 1 AND o.item_id = si.item_id)              AS last_dispense
FROM stock_item si
WHERE si.item_name IN ('Acyclovir 400 mg', 'Amoxicillin 500mg', 'Omeprazole 20mg')
ORDER BY 1;
