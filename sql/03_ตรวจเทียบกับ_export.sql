-- =====================================================================================
--  03_ตรวจเทียบกับ_export.sql — สรุปยอดรวมไว้เทียบกับ export หน้าจอ HOSxP
--  วิธีตรวจ: export หน้าจอคลังย่อยห้องจ่ายยาจาก HOSxP "ใหม่" แล้วรันไฟล์นี้ทันที
--  เทียบรายรายการ: python manage.py compare-export <ไฟล์ export> หรือหน้า "เทียบยอดกับ HOSxP" (เปิดในหน้าตั้งค่า)
--
--  ค่าอ้างอิงจาก example.xlsx เดิม (export วันที่ไม่ทราบ — ใช้ดูขนาดคร่าว ๆ เท่านั้น):
--     จำนวนรายการ 335 · มูลค่ารวม 1,006,772.23
--     ชนิด: เวชภัณฑ์ยา 304 · วัสดุการแพทย์ทั่วไป 22 · วัสดุเภสัชกรรม 9
--
--  ใช้ CTE ชุดเดียวกับไฟล์ 01 (เฉพาะส่วนยอดคงเหลือและยอดใช้)
--  จงใจไม่ตัด "วัสดุที่ไม่ได้ถือสต็อก" (ต่างจาก 01/02) เพราะ export ของ HOSxP มีทุกรายการ — ยอดรวมจึงอาจมากกว่าหน้า Dashboard เล็กน้อย
-- =====================================================================================

WITH params AS (
    -- params:begin
    SELECT 1::int  AS department_id,   -- ⚙️
           90::int AS days             -- ⚙️
    -- params:end
),
-- ยอดคงเหลือ = ยอดหลังตัดจ่ายในใบ manual ล่าสุดของคลังย่อย (difference_qty)
--             + เบิกเข้าหลังวันนั้น (stock_draw_item) − จ่ายผู้ป่วยหลังวันนั้น (stock_opitemrece)
-- ฐานข้อมูลนี้ไม่มีตารางยอดสำเร็จรูปหรือยอดรายล็อต (ผลสำรวจ docs/discovery รอบ 5–10)
-- ติดลบได้ = จ่ายผู้ป่วยก่อนบันทึกรับเข้าระบบ (ไม่ปรับเป็น 0 เอง)
anchor AS (
    SELECT DISTINCT ON (h.department_id, mi.item_id)
           h.department_id, mi.item_id,
           h.draw_date       AS anchor_date,
           mi.difference_qty AS base_qty,
           mi.unit_price
    FROM stock_manual_item mi
    JOIN stock_manual_head h ON h.stock_manual_id = mi.stock_manual_id
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR h.department_id = p.department_id)
      AND h.approve = 'Y'
    ORDER BY h.department_id, mi.item_id, h.draw_date DESC, mi.stock_manual_id DESC
),
-- นับทั้งวันของวันที่ทำใบ (>=): ตารางจ่าย/ใบเบิกมีแต่วันที่ ไม่มีเวลา ส่วน HOSxP นับต่อจากเวลาที่ทำใบ
-- ถ้าไม่นับทั้งวัน ยอดจ่ายหลังเวลาทำใบจะหายไป (เทียบ export 27 พ.ย. 2569: Amlodipine สูงเกิน 4,293)
-- การจ่ายก่อนเวลาทำใบในวันเดียวกันจะถูกหักซ้ำเล็กน้อย - ผิดน้อยกว่ามาก
draw_in AS (
    SELECT dr.department_id, di.item_id, sum(di.draw_qty)::numeric AS qty
    FROM stock_draw_item di
    JOIN stock_draw dr ON dr.stock_draw_id = di.stock_draw_id
    LEFT JOIN anchor a ON a.department_id = dr.department_id AND a.item_id = di.item_id
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR dr.department_id = p.department_id)
      AND COALESCE(dr.draw_cancel, 'N') <> 'Y'
      AND dr.stock_draw_date >= COALESCE(a.anchor_date, DATE '1900-01-01')
    GROUP BY 1, 2
),
disp_out AS (
    SELECT o.department_id, o.item_id, sum(o.qty)::numeric AS qty
    FROM stock_opitemrece o
    LEFT JOIN anchor a ON a.department_id = o.department_id AND a.item_id = o.item_id
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR o.department_id = p.department_id)
      AND o.request_date >= COALESCE(a.anchor_date, DATE '1900-01-01')
    GROUP BY 1, 2
),
bal_keys AS (
    SELECT department_id, item_id FROM anchor
    UNION SELECT department_id, item_id FROM draw_in
    UNION SELECT department_id, item_id FROM disp_out
),
bal AS (
    SELECT k.department_id, k.item_id,
           COALESCE(a.base_qty, 0) + COALESCE(r.qty, 0)                        AS recv_qty,   -- ยอดตั้งต้น + เบิกเข้า
           COALESCE(a.base_qty, 0) + COALESCE(r.qty, 0) - COALESCE(d.qty, 0)   AS left_qty,
           GREATEST(COALESCE(a.base_qty, 0) + COALESCE(r.qty, 0) - COALESCE(d.qty, 0), 0)
               * COALESCE(a.unit_price, 0)                                     AS left_value,
           (a.item_id IS NOT NULL)                                             AS has_base
    FROM bal_keys k
    LEFT JOIN anchor  a ON a.department_id = k.department_id AND a.item_id = k.item_id
    LEFT JOIN draw_in r ON r.department_id = k.department_id AND r.item_id = k.item_id
    LEFT JOIN disp_out d ON d.department_id = k.department_id AND d.item_id = k.item_id
),
dispense AS (
    SELECT o.department_id, o.item_id, sum(o.qty)::numeric AS qty
    FROM stock_opitemrece o
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR o.department_id = p.department_id)
      AND o.request_date >= current_date - p.days
    GROUP BY 1, 2
),
-- จ่ายออก: ตัดจ่ายด้วยมือ เหตุผล 3 = จ่ายให้กับผู้ป่วย (ใบอื่น เช่น 4 ปรับยอด/คืนยา ลดยอดคงเหลือแต่ไม่ใช่การใช้)
manual_use AS (
    SELECT h.department_id, mi.item_id, sum(mi.item_qty)::numeric AS qty
    FROM stock_manual_item mi
    JOIN stock_manual_head h ON h.stock_manual_id = mi.stock_manual_id
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR h.department_id = p.department_id)
      AND h.approve = 'Y'
      AND h.stock_manual_reason_id = 3
      AND h.draw_date >= current_date - p.days
    GROUP BY 1, 2
),
usage AS (
    SELECT department_id, item_id, sum(qty) AS used_qty
    FROM (SELECT * FROM dispense UNION ALL SELECT * FROM manual_use) x
    GROUP BY 1, 2
),
keys AS (
    SELECT department_id, item_id FROM bal WHERE left_qty <> 0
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
