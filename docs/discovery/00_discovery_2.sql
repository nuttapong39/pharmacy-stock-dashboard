-- =====================================================================================
--  00_discovery_2.sql (แก้ไขครั้งที่ 2) — ยืนยันแหล่งข้อมูลก่อนเขียน SQL จริง (PostgreSQL 15)
--  รันบน Slave .119 · SELECT ล้วน · แต่ละข้อรันแยกกันได้ (ข้อไหน error ข้ามไปข้อถัดไป)
--
--  ⚙️ แก้จุดเดียว: department_id ใน CTE "p" ของข้อ E, F, G
--     ค่าเริ่มต้น = 1 (ห้องจ่ายยา) — ถ้าข้อ I ชี้ว่าเป็นคลังอื่น ให้เปลี่ยนเลขแล้วรัน E-G ใหม่
--  (รอบก่อนผลว่างเพราะไม่มีคลังที่ชื่อมีคำว่า "คลังยา" ใน stock_department)
-- =====================================================================================


-- I) คลังไหนมีข้อมูลจริง — คลังที่ export มาควรมีรายการใน MRP ประมาณ 335 รายการ
SELECT d.department_id, d.department_name,
       (SELECT count(*)             FROM stock_item_mrp m WHERE m.department_id = d.department_id) AS mrp_items,
       (SELECT max(update_datetime) FROM stock_item_mrp m WHERE m.department_id = d.department_id) AS mrp_last_update,
       (SELECT count(*) FROM stock_subcard sc
         WHERE sc.department_id = d.department_id
           AND sc.stock_substockcard_date >= current_date - 90)                                    AS subcard_rows_90d,
       (SELECT count(*) FROM stock_opitemrece o
         WHERE o.department_id = d.department_id
           AND o.request_date >= current_date - 90)                                                AS opitemrece_rows_90d
FROM stock_department d
ORDER BY mrp_items DESC, subcard_rows_90d DESC;


-- W) รายชื่อคลังหลัก (warehouse) — เผื่อ "คลังยา" เป็นคลังหลัก ไม่ใช่คลังย่อย
SELECT * FROM stock_warehouse ORDER BY 1;


-- E) ประเภทการเคลื่อนไหวใน Sub Stock Card ช่วง 90 วัน → ใช้เลือก type ที่นับเป็น "จ่ายออก"
WITH p AS (SELECT 1 AS department_id)   -- ⚙️
SELECT sc.stock_substockcard_type,
       sc.stock_substockcard_group,
       count(*)                                   AS n_rows,
       count(DISTINCT sc.stock_substockcard_name) AS n_names,
       min(sc.stock_substockcard_name)            AS example_name_1,
       max(sc.stock_substockcard_name)            AS example_name_2,
       sum(sc.in_qty)                             AS sum_in_qty,
       sum(sc.out_qty)                            AS sum_out_qty,
       min(sc.transaction_datetime)               AS first_tx,
       max(sc.transaction_datetime)               AS last_tx
FROM stock_subcard sc
JOIN p ON p.department_id = sc.department_id
WHERE sc.stock_substockcard_date >= current_date - 90
GROUP BY 1, 2
ORDER BY 1, 2;


-- F) ค่า MRP ที่ HOSxP เก็บไว้ของ 6 รายการตัวอย่าง
--    เทียบ example.xlsx: Acyclovir 400 mg ควรได้ rate_qty≈699, rate_month_qty≈233, min 233, max 699
WITH p AS (SELECT 1 AS department_id)   -- ⚙️
SELECT si.item_id, si.item_name, si.item_unit,
       m.avg_day, m.extra_factor, m.max_factor,
       m.rate_qty, m.rate_month_qty, m.rate_day_qty,
       m.min_qty, m.max_qty, m.remain_month,
       m.onhand_qty, m.po_pr_qty, m.reorder_qty, m.lot_size_qty,
       m.manual_cac_min_max, m.need_order, m.update_datetime
FROM stock_item_mrp m
JOIN p             ON p.department_id = m.department_id
JOIN stock_item si ON si.item_id = m.item_id
WHERE si.item_name IN ('Acyclovir 400 mg', 'Acetazolamide 250mg', 'Amoxicillin 500mg',
                       'Ceftriaxone 1G', 'Omeprazole 20mg', 'NPH 100iu/mL 10mL')
ORDER BY si.item_name;


-- G) ยอดคงเหลือของรายการเดียวกันจากหลายแหล่ง — หาว่าแหล่งไหนเป็น Real-Time
WITH p AS (SELECT 1 AS department_id),  -- ⚙️
items AS (
    SELECT item_id, item_name FROM stock_item
    WHERE item_name IN ('Acyclovir 400 mg', 'Acetazolamide 250mg', 'Amoxicillin 500mg',
                        'Ceftriaxone 1G', 'Omeprazole 20mg', 'NPH 100iu/mL 10mL')
),
draw AS (
    SELECT dl.item_id_x AS item_id,
           sum(dl.stock_draw_qty)                             AS draw_qty,
           sum(dl.stock_draw_left_qty)                        AS draw_left_qty,
           sum(dl.real_draw_left_qty)                         AS draw_real_left_qty,
           sum(dl.stock_draw_left_qty * dl.stock_draw_unitcost) AS draw_left_value,
           count(*) FILTER (WHERE dl.stock_draw_left_qty > 0) AS n_lots_left
    FROM stock_draw_list dl
    JOIN stock_draw dr ON dr.stock_draw_id = dl.stock_draw_id
    JOIN p             ON p.department_id = dr.department_id
    WHERE dl.item_id_x IN (SELECT item_id FROM items)
      AND COALESCE(dr.draw_cancel, 'N') <> 'Y'
      AND COALESCE(dl.draw_cancel, 'N') <> 'Y'
    GROUP BY dl.item_id_x
)
SELECT i.item_name,
       dw.draw_qty, dw.draw_left_qty, dw.draw_real_left_qty, dw.draw_left_value, dw.n_lots_left,
       (SELECT sum(total_qty)  FROM stock_remain_summary r, p
         WHERE r.department_id = p.department_id AND r.item_id = i.item_id) AS remain_summary_qty,
       (SELECT sum(onhand_qty) FROM stock_item_department_stat s, p
         WHERE s.department_id = p.department_id AND s.item_id = i.item_id) AS stat_onhand_qty,
       (SELECT sum(onhand_qty) FROM stock_item_mrp m, p
         WHERE m.department_id = p.department_id AND m.item_id = i.item_id) AS mrp_onhand_qty
FROM items i
LEFT JOIN draw dw ON dw.item_id = i.item_id
ORDER BY i.item_name;


-- H) ค่าที่ใช้กรองการยกเลิก + ตรวจว่า item_id_x / department_id_x ถูกเติมจริง
SELECT 'stock_draw.draw_cancel' AS col, draw_cancel::text AS val, count(*) FROM stock_draw GROUP BY 2
UNION ALL
SELECT 'stock_draw_list.draw_cancel', draw_cancel::text, count(*) FROM stock_draw_list GROUP BY 2
UNION ALL
SELECT 'stock_draw_list.item_id_x is null', (item_id_x IS NULL)::text, count(*) FROM stock_draw_list GROUP BY 2
UNION ALL
SELECT 'stock_draw_list.department_id_x is null', (department_id_x IS NULL)::text, count(*) FROM stock_draw_list GROUP BY 2
ORDER BY 1, 2;
