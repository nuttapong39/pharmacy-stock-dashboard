-- =====================================================================================
--  01_THOSxPInventoryStockDepartmentI.sql
--  จำลอง sheet "THOSxPInventoryStockDepartmentI" (หน้าจอคลังย่อยของ HOSxP) — คำนวณสด Real-Time
--  HOSxP PostgreSQL 15 · รันบน Slave .119 (read-only) · SELECT ล้วน · ไม่มีข้อมูลผู้ป่วย
--
--  ⚙️ แก้ค่าได้ที่ CTE "params" จุดเดียว
--     department_id : 1 = ห้องจ่ายยา · NULL = ทุกคลังย่อย
--     days          : ช่วงย้อนหลังของยอดใช้ (90 วัน = ค่าเดียวกับ Avg ใน HOSxP)
--     min_months / max_months : Min = ใช้เฉลี่ย 1 เดือน, Max = 3 เดือน (ตรงกับ Extra=1 / MaxCode=3)
--     data_start    : วันเริ่มข้อมูลการจ่ายที่เชื่อถือได้ (.env DATA_START_DATE) — ไม่มีผลเมื่อเก่ากว่า days วัน
--     drug_type     : รหัสชนิด "ยา" — วัสดุ (ชนิดอื่น) ที่ไม่เคยรับเข้าคลังย่อยถูกตัดออก (วัสดุที่ไม่ได้ถือสต็อก ใน CONTEXT.md)
--
--  ⚠️ ร่างแรก — สมมติฐานที่รอยืนยันด้วย 00_discovery_3.sql:
--     [A1] ✅ แก้แล้ว: ยอดคงเหลือ = ใบ manual ล่าสุด + เบิกเข้า − จ่ายผู้ป่วย (รอบ 8–10) — รอเทียบเลขหน้าจอ HOSxP
--     [A2] qty ทุกตารางเป็นหน่วยย่อยเดียวกับ stock_item.item_unit (R3-5)
--     [A3] draw_cancel = 'Y' คือยกเลิก (R3-3)
--     [A4] "จ่ายออก" ตอนนี้นับเฉพาะ จ่ายผู้ป่วย (stock_opitemrece) — โอนออกรอผล R3-2
--     [A5] ค้างเบิก = ใบเบิกที่ยังไม่ complete/ไม่ยกเลิก − ที่จ่ายตามใบนั้นแล้ว (R3-4)
--
--  ความต่างจาก export เดิมโดยตั้งใจ:
--     - "เฉลี่ยต่อเดือน" ไม่ปัดเป็นทวีคูณ 30 (export ครึ่งหลังปัด)
--     - Max/Min มีครบทุกรายการ (export ครึ่งหลังว่าง)
--     - "ยอดรอจัดซื้อ" → "ยอดค้างเบิก" (คลังย่อยไม่ได้จัดซื้อเอง)
--     - ไม่มีข้อมูลรายล็อต/วันหมดอายุในฐานข้อมูลนี้ จึงไม่แสดงสองคอลัมน์นั้น
--     - มูลค่ารวมทั้งคลัง ดูได้จาก 03_ตรวจเทียบกับ_export.sql (03 ไม่ตัดวัสดุที่ไม่ได้ถือสต็อก เพราะเทียบกับ export ที่มีทุกรายการ)
-- =====================================================================================

WITH params AS (
    -- params:begin
    SELECT 1::int       AS department_id,   -- ⚙️ NULL = ทุกคลังย่อย
           90::int      AS days,            -- ⚙️
           1.0::numeric AS min_months,      -- ⚙️
           3.0::numeric AS max_months,      -- ⚙️
           1::int       AS drug_type,       -- ⚙️ รหัสชนิดรายการที่เป็น "ยา" (stock_item.item_type)
           NULL::date   AS data_start         -- ⚙️ วันเริ่มข้อมูลการจ่ายที่เชื่อถือได้ (NULL = ทุกวันที่มี) — ก่อนวันนี้ไม่นับเป็นยอดใช้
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
-- จ่ายออก: จ่ายผู้ป่วย [A4]
dispense AS (
    SELECT o.department_id, o.item_id, sum(o.qty)::numeric AS qty
    FROM stock_opitemrece o
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR o.department_id = p.department_id)
      AND o.request_date >= current_date - p.days
      AND (p.data_start IS NULL OR o.request_date >= p.data_start)   -- ก่อนเริ่มใช้ระบบจริงไม่นับเป็นยอดใช้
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
      AND (p.data_start IS NULL OR h.draw_date >= p.data_start)
    GROUP BY 1, 2
),
usage AS (
    SELECT department_id, item_id, sum(qty) AS used_qty
    FROM (SELECT * FROM dispense UNION ALL SELECT * FROM manual_use) x
    GROUP BY 1, 2
),
-- ระบบเพิ่งเริ่มบันทึกการจ่าย (16 ต.ค. 2569): ข้อมูลยังไม่ถึง 90 วัน ห้ามหารด้วย 90 ตรง ๆ
-- จำนวนวันที่มีข้อมูลจริงของแต่ละคลังย่อย = นับจากวันจ่ายแรก ถึงวันนี้ (รวมทั้งสองวัน) ไม่เกิน days
data_span AS (
    SELECT o.department_id,
           GREATEST(1, LEAST(p.days, current_date - min(o.request_date) + 1)) AS data_days
    FROM stock_opitemrece o
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR o.department_id = p.department_id)
      AND o.qty IS NOT NULL                                           -- แถวเก่าก่อนเริ่มใช้ระบบ (จำนวนว่าง) ไม่นับ
      AND (p.data_start IS NULL OR o.request_date >= p.data_start)
    GROUP BY o.department_id, p.days
),

-- ยอดค้างเบิกจากคลังหลัก [A5]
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

received AS (   -- เคยรับเข้าคลังย่อย = มีใบ manual ที่อนุมัติ หรือเคยเบิกเข้า (ไม่จำกัดวันที่)
    SELECT department_id, item_id FROM anchor
    UNION
    SELECT dr.department_id, di.item_id
    FROM stock_draw_item di
    JOIN stock_draw dr ON dr.stock_draw_id = di.stock_draw_id
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR dr.department_id = p.department_id)
      AND COALESCE(dr.draw_cancel, 'N') <> 'Y'
),
-- รวมเป็น 1 แถวต่อรายการต่อคลังย่อย (ตัดรายการที่คงเหลือ 0 และไม่มีการใช้)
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
           t.item_type_name,
           COALESCE(b.recv_qty, 0)    AS recv_qty,
           COALESCE(b.left_qty, 0)    AS left_qty,
           COALESCE(b.left_value, 0)  AS left_value,
           COALESCE(pd.pending_qty, 0) AS pending_qty,
           COALESCE(u.used_qty, 0)    AS used_qty,
           COALESCE(u.used_qty, 0) * 30.0 / COALESCE(ds.data_days, p.days) AS avg_month,   -- ÷ วันที่มีข้อมูลจริง (≤ 90) × 30
           COALESCE(ds.data_days, p.days) AS days, p.min_months, p.max_months
    FROM keys k
    CROSS JOIN params p
    LEFT JOIN data_span ds        ON ds.department_id = k.department_id
    JOIN stock_item si            ON si.item_id = k.item_id
    LEFT JOIN stock_item_type t   ON t.item_type = si.item_type
    LEFT JOIN stock_department d  ON d.department_id = k.department_id
    LEFT JOIN bal b               ON b.department_id = k.department_id AND b.item_id = k.item_id
    LEFT JOIN usage u             ON u.department_id = k.department_id AND u.item_id = k.item_id
    LEFT JOIN pending pd          ON pd.department_id = k.department_id AND pd.item_id = k.item_id
    LEFT JOIN received rc         ON rc.department_id = k.department_id AND rc.item_id = k.item_id
    WHERE NOT (si.item_type IS DISTINCT FROM p.drug_type AND rc.item_id IS NULL)   -- ซ่อนวัสดุที่ไม่ได้ถือสต็อก (เช่น ไม้ค้ำยัน) — รายชื่อดูได้จาก sql/02
)

SELECT row_number() OVER (ORDER BY department_name, item_name) AS "ลำดับ",
       department_name                                    AS "คลังย่อย",
       item_name                                          AS "ชื่อรายการ",
       item_unit                                          AS "หน่วย",
       item_type_name                                     AS "ชนิด",
       recv_qty                                           AS "ยอดรับ",
       left_qty                                           AS "ยอดคงเหลือ",
       round(left_value, 2)                               AS "มูลค่า",
       pending_qty                                        AS "ยอดค้างเบิก",
       min_months                                         AS "Extra (Min เดือน)",
       max_months                                         AS "MaxCode (Max เดือน)",
       days                                               AS "Avg (วัน)",
       CASE WHEN avg_month > 0 AND left_qty >= 0 THEN round(left_qty / avg_month, 3) END AS "ใช้ได้อีก (เดือน)",
       round(avg_month * max_months, 2)                   AS "Max",
       round(avg_month * min_months, 2)                   AS "Min",
       used_qty                                           AS "อัตราการใช้ (90 วัน)",
       round(avg_month, 4)                                AS "เฉลี่ยต่อเดือน"
FROM base
ORDER BY "ลำดับ";
