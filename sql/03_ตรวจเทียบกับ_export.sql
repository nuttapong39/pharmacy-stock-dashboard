-- =====================================================================================
--  03_ตรวจเทียบกับ_export.sql — สรุปยอดรวมไว้เทียบกับ export หน้าจอ HOSxP
--  วิธีตรวจ: export หน้าจอคลังย่อยห้องจ่ายยาจาก HOSxP "ใหม่" แล้วรันไฟล์นี้ทันที
--
--  ค่าอ้างอิงจาก example.xlsx เดิม (export วันที่ไม่ทราบ — ใช้ดูขนาดคร่าว ๆ เท่านั้น):
--     จำนวนรายการ 335 · มูลค่ารวม 1,006,772.23
--     ชนิด: เวชภัณฑ์ยา 304 · วัสดุการแพทย์ทั่วไป 22 · วัสดุเภสัชกรรม 9
--
--  ใช้ CTE ชุดเดียวกับไฟล์ 01 (เฉพาะส่วนยอดคงเหลือและยอดใช้)
-- =====================================================================================

WITH params AS (
    -- params:begin
    SELECT 1::int  AS department_id,   -- ⚙️
           90::int AS days             -- ⚙️
    -- params:end
),
lots AS (
    SELECT dr.department_id,
           COALESCE(dl.item_id_x, di.item_id) AS item_id,
           dl.stock_draw_left_qty             AS left_qty,
           dl.stock_draw_unitcost             AS unit_cost
    FROM stock_draw_list dl
    JOIN stock_draw dr           ON dr.stock_draw_id = dl.stock_draw_id
    LEFT JOIN stock_draw_item di ON di.stock_draw_item_id = dl.stock_draw_item_id
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR dr.department_id = p.department_id)
      AND COALESCE(dr.draw_cancel, 'N') <> 'Y'
      AND COALESCE(dl.draw_cancel, 'N') <> 'Y'
      AND dl.stock_draw_left_qty > 0
),
bal AS (
    SELECT department_id, item_id,
           sum(left_qty) AS left_qty, sum(left_qty * unit_cost) AS left_value
    FROM lots GROUP BY 1, 2
),
usage AS (
    SELECT o.department_id, o.item_id, sum(o.qty) AS used_qty
    FROM stock_opitemrece o
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR o.department_id = p.department_id)
      AND o.request_date >= current_date - p.days
    GROUP BY 1, 2
),
keys AS (
    SELECT department_id, item_id FROM bal
    UNION
    SELECT department_id, item_id FROM usage WHERE used_qty <> 0
),
base AS (
    SELECT COALESCE(t.item_type_name, '(ไม่ระบุชนิด)') AS item_type_name,
           COALESCE(b.left_qty, 0)   AS left_qty,
           COALESCE(b.left_value, 0) AS left_value,
           COALESCE(u.used_qty, 0)   AS used_qty
    FROM keys k
    JOIN stock_item si          ON si.item_id = k.item_id
    LEFT JOIN stock_item_type t ON t.item_type = si.item_type
    LEFT JOIN bal b   ON b.department_id = k.department_id AND b.item_id = k.item_id
    LEFT JOIN usage u ON u.department_id = k.department_id AND u.item_id = k.item_id
)
SELECT COALESCE(item_type_name, '== รวมทั้งคลัง ==')          AS "ชนิด",
       count(*)                                              AS "จำนวนรายการ",
       count(*) FILTER (WHERE left_qty > 0)                  AS "รายการที่มีของ",
       count(*) FILTER (WHERE used_qty > 0)                  AS "รายการที่มีการใช้",
       round(sum(left_value), 2)                             AS "มูลค่ารวม",
       sum(used_qty)                                         AS "ยอดใช้รวม 90 วัน"
FROM base
GROUP BY ROLLUP (item_type_name)
ORDER BY item_type_name NULLS LAST;
