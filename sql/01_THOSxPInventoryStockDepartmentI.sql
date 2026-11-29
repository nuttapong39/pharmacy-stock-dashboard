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
--     outreach_department_id / outreach_parent_id : หน่วยงานออกหน่วย (47) ใช้ยาของคลังแม่ (1)
--     open_dept / open_item / open_qty : ยอดยกมา — แอปส่งให้เอง (รันใน Navicat = NULL ยอดจะต่ำกว่า HOSxP เท่ายอดยกมา)
--
--  ยอดรับ/ยอดคงเหลือเป็นบัญชีสะสมแบบเดียวกับ HOSxP (ADR 0005, docs/discovery/00_discovery_12-13.sql)
--     [A2] qty ทุกตารางเป็นหน่วยย่อยเดียวกับ stock_item.item_unit (R3-5)
--     [A3] draw_cancel = 'Y' คือยกเลิก (R3-3)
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
           NULL::date   AS data_start,   -- ⚙️ วันเริ่มข้อมูลการจ่ายที่เชื่อถือได้ (NULL = ทุกวันที่มี) — ก่อนวันนี้ไม่นับเป็นยอดใช้
           47::int         AS outreach_department_id,   -- ⚙️ หน่วยงาน ออกหน่วย: ใบตัดจ่ายด้วยมือของหน่วยนี้หักจากคลังแม่ (NULL = ไม่มี)
           1::int          AS outreach_parent_id,       -- ⚙️ คลังแม่ของหน่วยงานออกหน่วย
           NULL::int[]     AS open_dept,                -- ยอดยกมา: แอปส่งจากหน้า "เทียบยอดกับ HOSxP" (Navicat = NULL ไม่มียอดยกมา)
           NULL::int[]     AS open_item,
           NULL::numeric[] AS open_qty
    -- params:end
),

-- ยอดคงเหลือ = บัญชีสะสมแบบเดียวกับหน้าจอคลังย่อยของ HOSxP (ADR 0005 · ยืนยันกับ export 29 พ.ย. 2569):
--   ยอดรับ     = ยอดยกมา + เบิกเข้า (stock_draw) + รับเข้าอื่น (stock_dep_donation เช่น บริจาค/รับคืน)
--   ยอดคงเหลือ = ยอดรับ - จ่ายผู้ป่วย (sp_status = 'Y') - ใบตัดจ่ายด้วยมือที่อนุมัติ (ทุกเหตุผล)
--                - ใบตัดจ่ายด้วยมือของหน่วยงานออกหน่วย (หักจากคลังแม่)
-- รวมทุกรายการตั้งแต่เริ่มระบบ ไม่ขึ้นกับลำดับเวลาในวัน (ตารางจ่าย/ใบเบิกมีแต่วันที่ ไม่มีเวลา)
-- ติดลบได้ = จ่ายผู้ป่วยก่อนบันทึกรับเข้าระบบ (ไม่ปรับเป็น 0 เอง)
opening AS (   -- ยอดยกมา: ยอดที่มีก่อนเริ่มบันทึกในระบบ ไม่มีในตารางใดของ HOSxP - แอปตั้งจากไฟล์ export (รันใน Navicat = ไม่มี)
    SELECT o.dep AS department_id, o.item AS item_id, sum(o.qty)::numeric AS qty
    FROM params p
    CROSS JOIN LATERAL unnest(p.open_dept, p.open_item, p.open_qty) AS o(dep, item, qty)
    WHERE (p.department_id IS NULL OR o.dep = p.department_id)
    GROUP BY 1, 2
),
draw_in AS (
    SELECT dr.department_id, di.item_id, sum(di.draw_qty)::numeric AS qty
    FROM stock_draw_item di
    JOIN stock_draw dr ON dr.stock_draw_id = di.stock_draw_id
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR dr.department_id = p.department_id)
      AND COALESCE(dr.draw_cancel, 'N') <> 'Y'
    GROUP BY 1, 2
),
donation_in AS (
    SELECT dn.department_id, dl.item_id, sum(dl.qty)::numeric AS qty
    FROM stock_dep_donation_list dl
    JOIN stock_dep_donation dn ON dn.stock_dep_donation_id = dl.stock_dep_donation_id
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR dn.department_id = p.department_id)
    GROUP BY 1, 2
),
disp_out AS (
    SELECT o.department_id, o.item_id, sum(o.qty)::numeric AS qty
    FROM stock_opitemrece o
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR o.department_id = p.department_id)
      AND o.sp_status = 'Y'
    GROUP BY 1, 2
),
manual_doc AS (   -- ใบตัดจ่ายด้วยมือที่อนุมัติ · ใบของหน่วยงานออกหน่วยนับเป็นของคลังแม่
    SELECT CASE WHEN h.department_id = p.outreach_department_id THEN p.outreach_parent_id
                ELSE h.department_id END                            AS department_id,
           COALESCE(h.department_id = p.outreach_department_id, false) AS outreach,
           h.stock_manual_reason_id                                 AS reason_id,
           h.draw_date, mi.stock_manual_id, mi.item_id, mi.item_qty, mi.unit_price
    FROM stock_manual_item mi
    JOIN stock_manual_head h ON h.stock_manual_id = mi.stock_manual_id
    CROSS JOIN params p
    WHERE h.approve = 'Y'
      AND (p.department_id IS NULL OR h.department_id = p.department_id
           OR (h.department_id = p.outreach_department_id AND p.outreach_parent_id = p.department_id))
),
manual_out AS (
    SELECT department_id, item_id, sum(item_qty)::numeric AS qty
    FROM manual_doc
    GROUP BY 1, 2
),
price AS (   -- ราคาต่อหน่วยจากใบตัดจ่ายด้วยมือล่าสุดของคลังนั้น (ไม่มี = ไม่ทราบราคา)
    SELECT DISTINCT ON (department_id, item_id) department_id, item_id, unit_price
    FROM manual_doc
    WHERE NOT outreach
    ORDER BY department_id, item_id, draw_date DESC, stock_manual_id DESC
),
bal_keys AS (
    SELECT department_id, item_id FROM opening
    UNION SELECT department_id, item_id FROM draw_in
    UNION SELECT department_id, item_id FROM donation_in
    UNION SELECT department_id, item_id FROM disp_out
    UNION SELECT department_id, item_id FROM manual_out
),
bal AS (
    SELECT k.department_id, k.item_id,
           COALESCE(op.qty, 0) + COALESCE(r.qty, 0) + COALESCE(dn.qty, 0)         AS recv_qty,
           COALESCE(op.qty, 0) + COALESCE(r.qty, 0) + COALESCE(dn.qty, 0)
               - COALESCE(d.qty, 0) - COALESCE(m.qty, 0)                          AS left_qty,
           GREATEST(COALESCE(op.qty, 0) + COALESCE(r.qty, 0) + COALESCE(dn.qty, 0)
                    - COALESCE(d.qty, 0) - COALESCE(m.qty, 0), 0) * COALESCE(pr.unit_price, 0) AS left_value,
           (op.item_id IS NOT NULL OR r.item_id IS NOT NULL OR dn.item_id IS NOT NULL) AS has_base   -- มียอดยกมาหรือเคยรับเข้า
    FROM bal_keys k
    LEFT JOIN opening     op ON op.department_id = k.department_id AND op.item_id = k.item_id
    LEFT JOIN draw_in     r  ON r.department_id  = k.department_id AND r.item_id  = k.item_id
    LEFT JOIN donation_in dn ON dn.department_id = k.department_id AND dn.item_id = k.item_id
    LEFT JOIN disp_out    d  ON d.department_id  = k.department_id AND d.item_id  = k.item_id
    LEFT JOIN manual_out  m  ON m.department_id  = k.department_id AND m.item_id  = k.item_id
    LEFT JOIN price       pr ON pr.department_id = k.department_id AND pr.item_id = k.item_id
),
dispense AS (
    SELECT o.department_id, o.item_id, sum(o.qty)::numeric AS qty
    FROM stock_opitemrece o
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR o.department_id = p.department_id)
      AND o.sp_status = 'Y'
      AND o.request_date >= current_date - p.days
      AND (p.data_start IS NULL OR o.request_date >= p.data_start)   -- ก่อนเริ่มใช้ระบบจริงไม่นับเป็นยอดใช้
    GROUP BY 1, 2
),
-- ยอดใช้จากใบตัดจ่ายด้วยมือ: เหตุผล 3 = จ่ายให้กับผู้ป่วย + ทุกใบของหน่วยงานออกหน่วย (ใช้ยาของคลังแม่)
-- เหตุผลอื่น (เช่น 4 ปรับยอด/คืนยา) ลดยอดคงเหลือแต่ไม่ใช่การใช้
manual_use AS (
    SELECT md.department_id, md.item_id, sum(md.item_qty)::numeric AS qty
    FROM manual_doc md
    CROSS JOIN params p
    WHERE (md.reason_id = 3 OR md.outreach)
      AND md.draw_date >= current_date - p.days
      AND (p.data_start IS NULL OR md.draw_date >= p.data_start)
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

received AS (   -- เคยรับเข้าคลังย่อย = มียอดยกมา/เบิกเข้า/รับเข้าอื่น หรือมีใบตัดจ่ายด้วยมือ (ไม่จำกัดวันที่)
    SELECT department_id, item_id FROM bal WHERE has_base
    UNION
    SELECT department_id, item_id FROM price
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
