-- =====================================================================================
--  02_คำนวณอัตราการใช้.sql
--  แทน sheet "คำนวณอัตราการใช้" — วางแผนเบิกจากคลังหลัก แบบ Real-Time
--  HOSxP PostgreSQL 15 · รันบน Slave .119 (read-only) · SELECT ล้วน · ไม่มีข้อมูลผู้ป่วย
--
--  ใช้ CTE ชุดเดียวกับ 01_THOSxPInventoryStockDepartmentI.sql (ถ้าแก้ตรรกะ ต้องแก้ทั้ง 2 ไฟล์ + 03)
--  นิยามคำทั้งหมดอยู่ใน CONTEXT.md
--
--  ✅ แก้จุดผิดของ sheet เดิม: sheet เดิมเอา "ยอดใช้ 90 วัน" หาร 1 เดือน → ค่าเกินจริง 3 เท่า
--     ที่นี่ ใช้เฉลี่ย/เดือน = ยอดใช้ ÷ จำนวนวันที่มีข้อมูลจริง (ไม่เกิน 90) × 30
--     (ระบบเริ่มบันทึกการจ่ายไม่ถึง 90 วัน — หาร 90 ตรง ๆ จะต่ำกว่าจริง)
--
--  สถานะสต็อก (คิดจากยอดคงเหลือเท่านั้น ไม่รวมค้างเบิก):
--     ไม่มีการใช้  = ไม่มีการจ่ายใน 90 วัน (แต่ยังมีของ)
--     หมด         = คงเหลือ ≤ 0
--     ต่ำกว่า Min  = คงเหลือ < Min
--     ใกล้ Min     = คงเหลือ ≤ Min × 1.2
--     เกิน Max     = คงเหลือ > Max
--     เพียงพอ      = นอกเหนือจากข้างบน
--
--  ยอดคงเหลือ [A1] และขนาดบรรจุ [A6] แก้ตามผลสำรวจจริงแล้ว — ดูหัวไฟล์ 01 · รอเทียบเลขหน้าจอ HOSxP
-- =====================================================================================

WITH params AS (
    -- params:begin
    SELECT 1::int         AS department_id,     -- ⚙️ NULL = ทุกคลังย่อย
           90::int        AS days,              -- ⚙️
           1.0::numeric   AS min_months,        -- ⚙️
           3.0::numeric   AS max_months,        -- ⚙️
           1.2::numeric   AS near_min_factor,   -- ⚙️ "ใกล้ Min" = ไม่เกิน Min × ค่านี้
           4.345::numeric AS weeks_per_month    -- ⚙️
    -- params:end
),

-- ───────────── ชุด CTE เดียวกับไฟล์ 01 ─────────────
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
draw_in AS (
    SELECT dr.department_id, di.item_id, sum(di.draw_qty)::numeric AS qty
    FROM stock_draw_item di
    JOIN stock_draw dr ON dr.stock_draw_id = di.stock_draw_id
    LEFT JOIN anchor a ON a.department_id = dr.department_id AND a.item_id = di.item_id
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR dr.department_id = p.department_id)
      AND COALESCE(dr.draw_cancel, 'N') <> 'Y'
      AND dr.stock_draw_date > COALESCE(a.anchor_date, DATE '1900-01-01')
    GROUP BY 1, 2
),
disp_out AS (
    SELECT o.department_id, o.item_id, sum(o.qty)::numeric AS qty
    FROM stock_opitemrece o
    LEFT JOIN anchor a ON a.department_id = o.department_id AND a.item_id = o.item_id
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR o.department_id = p.department_id)
      AND o.request_date > COALESCE(a.anchor_date, DATE '1900-01-01')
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
transfer_out AS (   -- ⏳ รอผล R3-2
    SELECT NULL::int AS department_id, NULL::int AS item_id, 0::numeric AS qty
    WHERE false
),
usage AS (
    SELECT department_id, item_id, sum(qty) AS used_qty
    FROM (SELECT * FROM dispense UNION ALL SELECT * FROM transfer_out) x
    GROUP BY 1, 2
),
data_span AS (   -- ระบบเพิ่งเริ่มบันทึกการจ่าย (16 ต.ค. 2569): ข้อมูลยังไม่ถึง 90 วัน ห้ามหารด้วย 90 ตรง ๆ
    -- จำนวนวันที่มีข้อมูลจริงของแต่ละคลังย่อย = นับจากวันจ่ายแรก ถึงวันนี้ (รวมทั้งสองวัน) ไม่เกิน days
    SELECT o.department_id,
           GREATEST(1, LEAST(p.days, current_date - min(o.request_date) + 1)) AS data_days
    FROM stock_opitemrece o
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR o.department_id = p.department_id)
    GROUP BY o.department_id, p.days
),
drawn_by_request AS (
    SELECT di.stock_subdraw_list_id, sum(di.draw_qty) AS drawn_qty
    FROM stock_draw_item di
    JOIN stock_draw dr ON dr.stock_draw_id = di.stock_draw_id
    WHERE di.stock_subdraw_list_id IS NOT NULL
      AND COALESCE(dr.draw_cancel, 'N') <> 'Y'
    GROUP BY 1
),
pending AS (
    SELECT sd.department_id, sl.item_id,
           sum(GREATEST(sl.stock_subdraw_qty - COALESCE(db.drawn_qty, 0), 0)) AS pending_qty
    FROM stock_subdraw sd
    JOIN stock_subdraw_list sl     ON sl.stock_subdraw_id = sd.stock_subdraw_id
    LEFT JOIN drawn_by_request db  ON db.stock_subdraw_list_id = sl.stock_subdraw_list_id
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR sd.department_id = p.department_id)
      AND sd.stock_subdraw_date >= current_date - p.days
      AND COALESCE(sd.subdraw_cancel, 'N')         <> 'Y'
      AND COALESCE(sd.stock_subdraw_complete, 'N') <> 'Y'
      AND COALESCE(sd.stock_subdraw_suspend, 'N') <> 'Y'   -- ใบที่พักไว้ ยังไม่ส่งของ ไม่นับ (ยืนยัน R3-4)
    GROUP BY 1, 2
),
pack AS (   -- ขนาดบรรจุ (หน่วยย่อยต่อแพ็ค) หาจากใบเบิกล่าสุดที่มีจำนวนแพ็ค: 2500 ÷ 5 = 500
    SELECT DISTINCT ON (sl.item_id)
           sl.item_id, round(sl.stock_subdraw_qty / sl.stock_package_qty, 0) AS pack_qty
    FROM stock_subdraw_list sl
    JOIN stock_subdraw sd ON sd.stock_subdraw_id = sl.stock_subdraw_id
    WHERE sl.stock_package_qty > 0 AND sl.stock_subdraw_qty > 0
    ORDER BY sl.item_id, sd.stock_subdraw_date DESC, sl.stock_subdraw_list_id DESC
),
keys AS (
    SELECT department_id, item_id FROM bal WHERE left_qty <> 0
    UNION
    SELECT department_id, item_id FROM usage WHERE used_qty <> 0
),
base AS (
    SELECT k.department_id,
           d.department_name,
           si.item_id,
           si.item_name,
           si.item_unit,
           si.item_package_name,
           COALESCE(pk.pack_qty, NULLIF(si.item_unit_qty, 0)) AS pack_qty,   -- [A6] ขนาดบรรจุจากใบเบิกล่าสุด (qty ÷ จำนวนแพ็ค)
           t.item_type_name,
           COALESCE(b.left_qty, 0)      AS left_qty,
           COALESCE(b.left_value, 0)    AS left_value,
           COALESCE(b.has_base, false) AS has_base,
           COALESCE(pd.pending_qty, 0)  AS pending_qty,
           COALESCE(u.used_qty, 0)      AS used_qty,
           COALESCE(ds.data_days, p.days)                          AS data_days,
           COALESCE(u.used_qty, 0) * 30.0 / COALESCE(ds.data_days, p.days) AS avg_month
    FROM keys k
    CROSS JOIN params p
    LEFT JOIN data_span ds        ON ds.department_id = k.department_id
    JOIN stock_item si            ON si.item_id = k.item_id
    LEFT JOIN pack pk             ON pk.item_id = si.item_id
    LEFT JOIN stock_item_type t   ON t.item_type = si.item_type
    LEFT JOIN stock_department d  ON d.department_id = k.department_id
    LEFT JOIN bal b               ON b.department_id = k.department_id AND b.item_id = k.item_id
    LEFT JOIN usage u             ON u.department_id = k.department_id AND u.item_id = k.item_id
    LEFT JOIN pending pd          ON pd.department_id = k.department_id AND pd.item_id = k.item_id
),
-- ───────────── ส่วนคำนวณของ sheet "คำนวณอัตราการใช้" ─────────────
calc AS (
    SELECT b.*,
           b.avg_month / p.weeks_per_month                          AS avg_week,
           -- Min/Max คูณก่อนหารเสมอ: ถ้าใช้ (ยอดใช้ ÷ 3) × 3 จะเหลือเศษ 998.000…001 แล้ว ceil ปัด "ควรเบิกเพิ่ม" เกินจริง 1 หน่วย
           b.used_qty * 30.0 * p.min_months / b.data_days           AS min_stock,
           b.used_qty * 30.0 * p.max_months / b.data_days           AS max_stock,
           GREATEST(b.used_qty * 30.0 * p.max_months / b.data_days - b.left_qty - b.pending_qty, 0) AS need_qty,
           -- ยอดติดลบ (จ่ายก่อนรับเข้าระบบ) ไม่มีความหมายว่า "ใช้ได้อีกกี่เดือน" → ว่าง (NULL) ไม่แสดงเป็นเลขลบ
           CASE WHEN b.avg_month > 0 AND b.left_qty >= 0 THEN b.left_qty / b.avg_month END AS months_left,
           p.near_min_factor
    FROM base b
    CROSS JOIN params p
),
status AS (
    SELECT c.*,
           CASE
               WHEN c.used_qty <= 0                                THEN 'ไม่มีการใช้'
               WHEN c.left_qty <= 0                                THEN 'หมด'
               WHEN c.left_qty <  c.min_stock                      THEN 'ต่ำกว่า Min'
               WHEN c.left_qty <= c.min_stock * c.near_min_factor  THEN 'ใกล้ Min'
               WHEN c.left_qty >  c.max_stock                      THEN 'เกิน Max'
               ELSE 'เพียงพอ'
           END AS stock_status,
           -- ปัดขึ้นเป็นหน่วยบรรจุ เฉพาะ "ควรเบิกเพิ่ม"
           -- round(…, 6) ก่อน ceil: กันเศษทศนิยมจิ๋วจากการหารที่ไม่ลงตัว (เมื่อปรับ days/max_months) ทำให้ปัดขึ้นเกิน
           CASE WHEN c.pack_qty > 1
                THEN ceil(round(c.need_qty, 6) / c.pack_qty) * c.pack_qty
                ELSE ceil(round(c.need_qty, 6))
           END AS need_qty_pack
    FROM calc c
)

SELECT row_number() OVER (
           ORDER BY CASE stock_status
                        WHEN 'หมด'         THEN 1
                        WHEN 'ต่ำกว่า Min'  THEN 2
                        WHEN 'ใกล้ Min'     THEN 3
                        WHEN 'เพียงพอ'      THEN 4
                        WHEN 'เกิน Max'     THEN 5
                        ELSE 6                          -- ไม่มีการใช้
                    END,
                    CASE WHEN avg_month > 0 THEN left_qty / avg_month END NULLS LAST,   -- ติดลบมาก่อน (เร่งด่วนสุด) แม้คอลัมน์แสดงผลจะว่าง
                    item_name)                                   AS "ลำดับ",
       department_name                                           AS "คลังย่อย",
       item_name                                                 AS "ชื่อรายการ",
       item_unit                                                 AS "หน่วย",
       item_type_name                                            AS "ชนิด",
       used_qty                                                  AS "ยอดใช้ 90 วัน",
       data_days                                                 AS "จำนวนวันที่มีข้อมูล",
       left_qty                                                  AS "ยอดคงเหลือปัจจุบัน",
       pending_qty                                               AS "ยอดค้างเบิก",
       round(avg_month, 2)                                       AS "ใช้เฉลี่ย/เดือน",
       round(avg_week, 2)                                        AS "ใช้เฉลี่ย/สัปดาห์",
       round(min_stock, 2)                                       AS "Min stock",
       round(max_stock, 2)                                       AS "Max stock",
       round(need_qty, 2)                                        AS "ควรเบิกเพิ่ม (หน่วย)",
       need_qty_pack                                             AS "ควรเบิกเพิ่ม (ปัดบรรจุ)",
       CASE WHEN pack_qty > 1 THEN COALESCE(NULLIF(item_package_name, ''), 'แพ็ค') || ' ละ ' || pack_qty || ' ' || item_unit END
                                                                 AS "หน่วยบรรจุ",
       round(months_left, 2)                                     AS "ใช้ได้อีก (เดือน)",
       stock_status                                              AS "สถานะสต็อก",
       concat_ws(' | ',
           CASE WHEN pending_qty > 0 AND stock_status IN ('หมด', 'ต่ำกว่า Min', 'ใกล้ Min')
                THEN 'มีค้างเบิก ' || pending_qty END,
           CASE WHEN left_qty < 0
                THEN 'ยอดติดลบ (อาจจ่ายก่อนรับเข้าระบบ)' END,
           CASE WHEN NOT has_base
                THEN 'ไม่มียอดตั้งต้น' END
       )                                                         AS "หมายเหตุ",
       round(left_value, 2)                                      AS "มูลค่าคงเหลือ"
FROM status
ORDER BY "ลำดับ";
