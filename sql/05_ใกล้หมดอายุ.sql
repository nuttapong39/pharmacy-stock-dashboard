-- =====================================================================================
--  05_ใกล้หมดอายุ.sql
--  lot ในคลังย่อยที่ยังมีของ และหมดอายุแล้วหรือจะหมดอายุภายใน expire_months เดือน — แท็บ "ใกล้หมดอายุ" ของ Dashboard
--  HOSxP PostgreSQL 15 · รันบน database chk_inventory ของ Slave .119 (read-only) · SELECT ล้วน · ไม่มีข้อมูลผู้ป่วย (ADR 0006)
--
--  ⚙️ params
--     department_id : 1 = ห้องจ่ายยา · NULL = ทุกคลังย่อย
--     expire_months : แสดง lot ที่หมดอายุภายในกี่เดือนนับจากวันนี้ (ค่าในหน้าตั้งค่าของแอปทับค่านี้)
--  มูลค่า = คงเหลือ × ต้นทุนเฉลี่ยของ lot ที่เหลือของรายการนั้น (นิยามเดียวกับ "ราคาต่อหน่วย" ใน 02)
-- =====================================================================================

WITH params AS (
    -- params:begin
    SELECT 1::int AS department_id,   -- ⚙️ NULL = ทุกคลังย่อย
           3::int AS expire_months    -- ⚙️ แสดงที่หมดอายุภายในกี่เดือน
    -- params:end
),
lot_cost AS (
    SELECT d.department_id, COALESCE(di.item_id, il.item_id) AS item_id,
           sum(dl.stock_draw_left_qty * dl.stock_draw_unitcost) AS left_value,
           sum(dl.stock_draw_left_qty) AS left_qty,
           (array_agg(dl.stock_draw_unitcost ORDER BY d.stock_draw_date DESC, dl.stock_draw_list_id DESC))[1] AS last_cost
    FROM stock_draw_list dl
    JOIN stock_draw d ON d.stock_draw_id = dl.stock_draw_id
    LEFT JOIN stock_draw_item di ON di.stock_draw_item_id = dl.stock_draw_item_id
    LEFT JOIN stock_item_list il ON il.item_list_id = dl.item_list_id
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR d.department_id = p.department_id)
      AND COALESCE(d.draw_cancel, 'N') <> 'Y' AND COALESCE(dl.draw_cancel, 'N') <> 'Y'
    GROUP BY 1, 2
)
SELECT dep.department_name                                   AS "คลังย่อย",
       si.item_name                                          AS "ชื่อรายการ",
       si.item_unit                                          AS "หน่วย",
       s.item_lotno                                          AS "เลขที่ lot",
       s.item_expire                                         AS "วันหมดอายุ",
       s.item_expire - current_date                          AS "เหลือ (วัน)",
       s.left_qty                                            AS "คงเหลือ",
       round(s.left_qty * CASE WHEN c.left_qty > 0 AND c.left_value > 0 THEN c.left_value / c.left_qty
                               ELSE c.last_cost END, 2)      AS "มูลค่า",
       s.item_id                                             AS "รหัสรายการ",
       s.department_id                                       AS "รหัสคลังย่อย"
FROM stock_draw_stat s
CROSS JOIN params p
JOIN stock_item si               ON si.item_id = s.item_id
LEFT JOIN stock_department dep   ON dep.department_id = s.department_id
LEFT JOIN lot_cost c             ON c.department_id = s.department_id AND c.item_id = s.item_id
WHERE (p.department_id IS NULL OR s.department_id = p.department_id)
  AND s.left_qty > 0
  AND s.item_expire IS NOT NULL
  AND s.item_expire < (current_date + make_interval(months => p.expire_months))::date
ORDER BY s.item_expire, si.item_name;
