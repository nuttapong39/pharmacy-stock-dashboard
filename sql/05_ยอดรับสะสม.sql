-- =====================================================================================
--  05_ยอดรับสะสม.sql
--  ยอดรับที่ฐานข้อมูลบันทึกไว้ ต่อรายการ ของคลังย่อยเดียว — ใช้ตั้ง "ยอดยกมา" (ADR 0005)
--  HOSxP PostgreSQL 15 · รันบน Slave .119 (read-only) · SELECT ล้วน · ไม่มีข้อมูลผู้ป่วย
--
--  ยอดยกมา = ยอดรับ (ในไฟล์ export คลังย่อยของ HOSxP) - เบิกเข้า - รับเข้าอื่น
--  ส่งทุกรายการใน stock_item (แม้ไม่เคยรับเข้า) เพื่อให้จับคู่ชื่อในไฟล์ export ได้ครบ
--  นิยามเบิกเข้า/รับเข้าอื่นต้องตรงกับ CTE draw_in / donation_in ของ 01 02 03
-- =====================================================================================

WITH params AS (
    -- params:begin
    SELECT 1::int AS department_id   -- ⚙️ คลังย่อยของไฟล์ export (1 = ห้องจ่ายยา)
    -- params:end
),
draw_in AS (
    SELECT di.item_id, sum(di.draw_qty)::numeric AS qty
    FROM stock_draw_item di
    JOIN stock_draw dr ON dr.stock_draw_id = di.stock_draw_id
    CROSS JOIN params p
    WHERE dr.department_id = p.department_id
      AND COALESCE(dr.draw_cancel, 'N') <> 'Y'
    GROUP BY 1
),
donation_in AS (
    SELECT dl.item_id, sum(dl.qty)::numeric AS qty
    FROM stock_dep_donation_list dl
    JOIN stock_dep_donation dn ON dn.stock_dep_donation_id = dl.stock_dep_donation_id
    CROSS JOIN params p
    WHERE dn.department_id = p.department_id
    GROUP BY 1
)
SELECT si.item_id                 AS "รหัสรายการ",
       si.item_name               AS "ชื่อรายการ",
       COALESCE(r.qty, 0)         AS "เบิกเข้า",
       COALESCE(dn.qty, 0)        AS "รับเข้าอื่น"
FROM stock_item si
LEFT JOIN draw_in r      ON r.item_id = si.item_id
LEFT JOIN donation_in dn ON dn.item_id = si.item_id
ORDER BY si.item_id;
