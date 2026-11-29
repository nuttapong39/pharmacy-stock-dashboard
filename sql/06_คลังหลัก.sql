-- =====================================================================================
--  06_คลังหลัก.sql
--  ยอดคงเหลือที่คลังหลัก ต่อรายการของคลังย่อย — ใช้บอกว่าเบิกแล้วจะได้ของไหม (คอลัมน์ "คลังหลักมี" ในแท็บต้องเบิก)
--  HOSxP PostgreSQL 15 · รันบน database chk_inventory ของ Slave .119 (read-only) · SELECT ล้วน · ไม่มีข้อมูลผู้ป่วย (ADR 0006)
--
--  คลังหลักของรายการ = คลังที่คลังย่อยเคยเบิกรายการนั้นครั้งล่าสุด · ไม่เคยเบิก = คลังที่มีรายการนั้นมากที่สุด · ไม่มีเลย = default_warehouse_id
--  ยอดที่คลังหลัก = ผลรวมคงเหลือของทุก lot ในคลังนั้น (stock_item_list.item_left_qty)
-- =====================================================================================

WITH params AS (
    -- params:begin
    SELECT 1::int AS department_id,          -- ⚙️ NULL = ทุกคลังย่อย
           1::int AS default_warehouse_id    -- ⚙️ คลังยา — ใช้เมื่อคลังย่อยยังไม่เคยเบิกรายการนั้น
    -- params:end
),
last_wh AS (   -- คลังที่เบิกครั้งล่าสุดต่อรายการต่อคลังย่อย
    SELECT DISTINCT ON (d.department_id, di.item_id) d.department_id, di.item_id, d.warehouse_id
    FROM stock_draw d
    JOIN stock_draw_item di ON di.stock_draw_id = d.stock_draw_id
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR d.department_id = p.department_id)
      AND COALESCE(d.draw_cancel, 'N') <> 'Y' AND d.warehouse_id IS NOT NULL
    ORDER BY d.department_id, di.item_id, d.stock_draw_date DESC, d.stock_draw_id DESC
),
items AS (   -- รายการของคลังย่อย = มี lot ในคลังนั้น
    SELECT DISTINCT s.department_id, s.item_id
    FROM stock_draw_stat s
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR s.department_id = p.department_id)
),
wh_left AS (
    SELECT item_id, warehouse_id, sum(item_left_qty) AS left_qty
    FROM stock_item_list
    WHERE item_left_qty > 0
    GROUP BY 1, 2
),
top_wh AS (   -- รายการที่คลังย่อยยังไม่เคยเบิก: ใช้คลังที่มีของมากที่สุด
    SELECT DISTINCT ON (item_id) item_id, warehouse_id FROM wh_left ORDER BY item_id, left_qty DESC, warehouse_id
),
pick AS (
    SELECT i.department_id, i.item_id, COALESCE(lw.warehouse_id, tw.warehouse_id, p.default_warehouse_id) AS warehouse_id
    FROM items i
    CROSS JOIN params p
    LEFT JOIN last_wh lw ON lw.department_id = i.department_id AND lw.item_id = i.item_id
    LEFT JOIN top_wh tw  ON tw.item_id = i.item_id
)
SELECT k.department_id                AS "รหัสคลังย่อย",
       k.item_id                      AS "รหัสรายการ",
       k.warehouse_id                 AS "รหัสคลังหลัก",
       w.warehouse_name               AS "คลังหลัก",
       COALESCE(wl.left_qty, 0)       AS "คลังหลักมี"
FROM pick k
LEFT JOIN stock_warehouse w  ON w.warehouse_id = k.warehouse_id
LEFT JOIN wh_left wl         ON wl.item_id = k.item_id AND wl.warehouse_id = k.warehouse_id
ORDER BY 1, 2;
