-- =====================================================================================
--  00_discovery_10.sql — ทดลองสูตรยอดคงเหลือแบบ "ยอดตั้งต้นจากใบ manual + เบิกเข้า − จ่ายผู้ป่วยหลังวันนั้น"
--  สิ่งที่รอบ 9 บอกเรา (department_id = 1, ใบ MN-172 วันที่ 2026-11-04, เหตุผล 3 = จ่ายให้กับผู้ป่วย):
--     remain_qty = ยอดของห้องจ่ายยา "ก่อน" ตัดจ่ายด้วยมือ,  item_qty = จำนวนที่ตัดจ่าย,
--     difference_qty = remain_qty − item_qty = ยอด "หลัง" ตัดจ่าย  (ตรงทั้ง 3 ยา: 1553−40, 4573−50, 2729−190)
--  สูตรที่ทดลอง:  คงเหลือ = difference_qty ของใบ manual ล่าสุด
--                          + เบิกเข้า (stock_draw_item) หลังวันที่ในใบ
--                          − จ่ายผู้ป่วย (stock_opitemrece) หลังวันที่ในใบ
--  ⚠️ ใช้ทดลองเทียบกับเลขหน้าจอ HOSxP เท่านั้น ยังไม่ใช่สูตรสุดท้ายในแอป
--  รันบน Slave .119 · SELECT ล้วน · แปะผลกลับมา
-- =====================================================================================

WITH anchor AS (
    SELECT DISTINCT ON (mi.item_id)
           mi.item_id, h.draw_date AS anchor_date, mi.difference_qty AS bal_after, mi.unit_price
    FROM stock_manual_item mi
    JOIN stock_manual_head h ON h.stock_manual_id = mi.stock_manual_id
    WHERE h.department_id = 1 AND h.approve = 'Y'
    ORDER BY mi.item_id, h.draw_date DESC, mi.stock_manual_id DESC
),
draw_after AS (
    SELECT di.item_id, sum(di.draw_qty) AS qty
    FROM stock_draw_item di
    JOIN stock_draw dr ON dr.stock_draw_id = di.stock_draw_id
    LEFT JOIN anchor a ON a.item_id = di.item_id
    WHERE dr.department_id = 1
      AND COALESCE(dr.draw_cancel, 'N') <> 'Y'
      AND dr.stock_draw_date > COALESCE(a.anchor_date, DATE '1900-01-01')
    GROUP BY di.item_id
),
disp_after AS (
    SELECT o.item_id, sum(o.qty) AS qty
    FROM stock_opitemrece o
    LEFT JOIN anchor a ON a.item_id = o.item_id
    WHERE o.department_id = 1
      AND o.request_date > COALESCE(a.anchor_date, DATE '1900-01-01')
    GROUP BY o.item_id
),
pred AS (
    SELECT si.item_id, si.item_name,
           a.anchor_date, a.bal_after,
           COALESCE(dr.qty, 0) AS draw_after,
           COALESCE(dp.qty, 0) AS disp_after,
           COALESCE(a.bal_after, 0) + COALESCE(dr.qty, 0) - COALESCE(dp.qty, 0) AS predicted_left,
           round((COALESCE(a.bal_after, 0) + COALESCE(dr.qty, 0) - COALESCE(dp.qty, 0)) * a.unit_price, 2) AS predicted_value
    FROM stock_item si
    LEFT JOIN anchor a      ON a.item_id  = si.item_id
    LEFT JOIN draw_after dr ON dr.item_id = si.item_id
    LEFT JOIN disp_after dp ON dp.item_id = si.item_id
    WHERE a.item_id IS NOT NULL OR dr.item_id IS NOT NULL OR dp.item_id IS NOT NULL
)


-- R10-1) ยาตัวอย่าง 3 ตัว: เทียบ predicted_left กับยอดคงเหลือที่หน้าจอ HOSxP ของห้องจ่ายยาโชว์ตอนนี้
SELECT item_name, anchor_date, bal_after, draw_after, disp_after, predicted_left, predicted_value
FROM pred
WHERE item_name IN ('Acyclovir 400 mg', 'Amoxicillin 500mg', 'Omeprazole 20mg')
ORDER BY 1;


-- R10-2) ภาพรวมทุกรายการ: มียอดตั้งต้นกี่รายการ / คำนวณได้ติดลบกี่รายการ
--        (ถ้าติดลบเยอะผิดปกติ แปลว่ายอดตั้งต้นหรือเบิกเข้าไม่ครบ — ต้องหาแหล่งอื่นเพิ่ม)
-- ⚠️ รันแยกจาก R10-1: copy บรรทัด WITH ด้านบนไปด้วย แล้วแทนที่ SELECT ของ R10-1 ด้วยข้อความนี้
--   SELECT count(*)                                         AS items,
--          count(*) FILTER (WHERE anchor_date IS NOT NULL)  AS has_anchor,
--          count(*) FILTER (WHERE anchor_date IS NULL)      AS no_anchor,
--          count(*) FILTER (WHERE predicted_left < 0)       AS negative,
--          count(*) FILTER (WHERE predicted_left = 0)       AS zero,
--          round(sum(predicted_value) FILTER (WHERE predicted_left > 0), 2) AS total_value_positive
--   FROM pred;
