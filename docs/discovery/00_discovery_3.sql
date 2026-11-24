-- =====================================================================================
--  00_discovery_3.sql — สำรวจรอบ 3: ยืนยันสมมติฐานที่ใช้ในไฟล์ 01/02/03 (PostgreSQL 15)
--  รันบน Slave .119 · SELECT ล้วน · คลังย่อย = ห้องจ่ายยา (department_id = 1)
--  รันทีละข้อ แล้วแปะผลกลับมา (ถ้าข้อไหน error ให้แปะข้อความ error แทน)
-- =====================================================================================


-- R3-1) รายการตัวอย่าง 6 ตัว: ยอดคงเหลือ + ยอดใช้ 90 วัน + ค่าตั้ง Min/Max ทุกแหล่ง
--       เทียบ example.xlsx: Acyclovir 400 mg  รับ 1553 / คงเหลือ 854 / มูลค่า 1366.4 / ใช้ 699
--                            Amoxicillin 500mg รับ 5243 / คงเหลือ 3171 / ใช้ 2032
WITH items AS (
    SELECT item_id, item_name FROM stock_item
    WHERE item_name IN ('Acyclovir 400 mg', 'Acetazolamide 250mg', 'Amoxicillin 500mg',
                        'Ceftriaxone 1G', 'Omeprazole 20mg', 'NPH 100iu/mL 10mL')
),
draw AS (
    SELECT COALESCE(dl.item_id_x, di.item_id)                              AS item_id,
           sum(dl.stock_draw_qty) FILTER (WHERE dl.stock_draw_left_qty > 0) AS recv_open_lots,
           sum(dl.stock_draw_left_qty)                                      AS left_qty,
           sum(dl.real_draw_left_qty)                                       AS real_left_qty,
           round(sum(dl.stock_draw_left_qty * dl.stock_draw_unitcost), 2)   AS left_value,
           count(*) FILTER (WHERE dl.stock_draw_left_qty > 0)               AS lots_left
    FROM stock_draw_list dl
    JOIN stock_draw dr           ON dr.stock_draw_id = dl.stock_draw_id
    LEFT JOIN stock_draw_item di ON di.stock_draw_item_id = dl.stock_draw_item_id
    WHERE dr.department_id = 1
      AND COALESCE(dl.item_id_x, di.item_id) IN (SELECT item_id FROM items)
      AND COALESCE(dr.draw_cancel, 'N') <> 'Y'
      AND COALESCE(dl.draw_cancel, 'N') <> 'Y'
    GROUP BY 1
),
use90 AS (
    SELECT item_id, sum(qty) AS used_90d
    FROM stock_opitemrece
    WHERE department_id = 1
      AND request_date >= current_date - 90
      AND item_id IN (SELECT item_id FROM items)
    GROUP BY 1
)
SELECT i.item_name,
       dw.recv_open_lots, dw.left_qty, dw.real_left_qty, dw.left_value, dw.lots_left,
       u.used_90d,
       sid.min_qty, sid.max_qty, sid.extra_qty, sid.avg_3_month_qty, sid.use_auto_value,
       lv.min_level, lv.max_level,
       st.onhand_qty AS stat_onhand, st.average_3mo_qty, st.last_calc_stat,
       rs.total_qty  AS remain_summary_qty
FROM items i
LEFT JOIN draw dw  ON dw.item_id = i.item_id
LEFT JOIN use90 u  ON u.item_id  = i.item_id
LEFT JOIN stock_item_department       sid ON sid.item_id = i.item_id AND sid.department_id = 1
LEFT JOIN stock_department_item_level lv  ON lv.item_id  = i.item_id AND lv.department_id  = 1
LEFT JOIN stock_item_department_stat  st  ON st.item_id  = i.item_id AND st.department_id  = 1
LEFT JOIN stock_remain_summary        rs  ON rs.item_id  = i.item_id AND rs.department_id  = 1
ORDER BY 1;


-- R3-2) จ่ายออกช่องทางอื่นของห้องจ่ายยา 90 วัน (ตัดจ่าย / โอนระหว่างคลังย่อย)
SELECT 'cutpay' AS src, c.cutpay_type_id::text AS typ, c.dest_warehouse_id::text AS dest,
       count(DISTINCT c.stock_cutpay_id) AS docs, sum(l.stock_cutpay_qty) AS qty
FROM stock_cutpay c
LEFT JOIN stock_cutpay_list l ON l.stock_cutpay_id = c.stock_cutpay_id
WHERE c.department_id = 1
  AND COALESCE(c.stock_cutpay_date, c.cutpay_date) >= current_date - 90
GROUP BY 1, 2, 3
UNION ALL
SELECT 'transfer_draw', dr.stock_draw_type_id::text, dr.department_id::text,
       count(DISTINCT dr.stock_draw_id), sum(dl.stock_draw_qty)
FROM stock_draw dr
JOIN stock_draw_list dl ON dl.stock_draw_id = dr.stock_draw_id
WHERE dr.stock_transfer_draw_id IS NOT NULL
  AND dr.stock_draw_date >= current_date - 90
GROUP BY 1, 2, 3;


-- R3-3) ค่าที่ใช้กรองการยกเลิก + item_id_x / department_id_x ถูกเติมจริงหรือไม่
SELECT 'stock_draw.draw_cancel' AS col, draw_cancel::text AS val, count(*) FROM stock_draw GROUP BY 2
UNION ALL
SELECT 'stock_draw_list.draw_cancel', draw_cancel::text, count(*) FROM stock_draw_list GROUP BY 2
UNION ALL
SELECT 'stock_draw_list.item_id_x is null', (item_id_x IS NULL)::text, count(*) FROM stock_draw_list GROUP BY 2
UNION ALL
SELECT 'stock_draw_list.department_id_x is null', (department_id_x IS NULL)::text, count(*) FROM stock_draw_list GROUP BY 2
ORDER BY 1, 2;


-- R3-4) สถานะใบเบิกของห้องจ่ายยา 90 วัน — ใช้นิยาม "ยอดค้างเบิก"
SELECT sd.stock_subdraw_complete, sd.stock_subdraw_approve, sd.subdraw_cancel, sd.stock_subdraw_suspend,
       count(*)                     AS docs,
       min(sd.stock_subdraw_date)   AS first_d,
       max(sd.stock_subdraw_date)   AS last_d,
       count(*) FILTER (WHERE EXISTS (SELECT 1 FROM stock_draw dr
                                       WHERE dr.stock_subdraw_id = sd.stock_subdraw_id)) AS has_draw
FROM stock_subdraw sd
WHERE sd.department_id = 1
  AND sd.stock_subdraw_date >= current_date - 90
GROUP BY 1, 2, 3, 4
ORDER BY 1, 2, 3, 4;


-- R3-5) หน่วยนับในใบเบิกและใบจ่าย — ตรวจว่า qty เป็น "หน่วยย่อย" (เม็ด) หรือ "หน่วยบรรจุ" (กล่อง)
SELECT 'subdraw' AS src, sd.stock_subdraw_date AS doc_date, si.item_name, si.item_unit,
       si.item_unit_qty, si.item_package_name, u.item_unit_name, u.unit_qty,
       sl.stock_subdraw_qty AS qty, sl.stock_package_qty AS package_qty, NULL::numeric AS unitcost
FROM stock_subdraw_list sl
JOIN stock_subdraw sd   ON sd.stock_subdraw_id = sl.stock_subdraw_id
JOIN stock_item si      ON si.item_id = sl.item_id
LEFT JOIN stock_item_unit u ON u.stock_item_unit_id = sl.stock_item_unit_id
WHERE sd.department_id = 1
  AND si.item_name IN ('Acyclovir 400 mg', 'Amoxicillin 500mg', 'Omeprazole 20mg')
UNION ALL
SELECT 'draw', dr.stock_draw_date, si.item_name, si.item_unit,
       si.item_unit_qty, si.item_package_name, u.item_unit_name, u.unit_qty,
       dl.stock_draw_qty, dl.stock_package_qty, dl.stock_draw_unitcost
FROM stock_draw_list dl
JOIN stock_draw dr           ON dr.stock_draw_id = dl.stock_draw_id
LEFT JOIN stock_draw_item di ON di.stock_draw_item_id = dl.stock_draw_item_id
JOIN stock_item si           ON si.item_id = COALESCE(dl.item_id_x, di.item_id)
LEFT JOIN stock_item_unit u  ON u.stock_item_unit_id = dl.stock_item_unit_id
WHERE dr.department_id = 1
  AND si.item_name IN ('Acyclovir 400 mg', 'Amoxicillin 500mg', 'Omeprazole 20mg')
ORDER BY 3, 1, 2 DESC
LIMIT 30;
