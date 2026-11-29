-- =====================================================================================
--  02_คำนวณอัตราการใช้.sql
--  ข้อเท็จจริงรายยาสำหรับ "วางแผนเบิก" — Real-Time จากคลังย่อย (แทน sheet THOSxPInventoryStockDepartmentI ที่ต้อง export มือ)
--  HOSxP PostgreSQL 15 · รันบน Slave .119 (read-only) · SELECT ล้วน · ไม่มีข้อมูลผู้ป่วย
--
--  ไฟล์นี้ส่งเฉพาะ "ข้อเท็จจริง" ต่อรายการต่อคลังย่อย: ยอดคงเหลือ ยอดค้างเบิก ยอดใช้ จำนวนวันที่มีข้อมูล ราคา ขนาดบรรจุ
--  และ flag "วัสดุไม่ถือสต็อก" (ไม่ใช่ยา + ไม่เคยรับเข้า) — แอปซ่อนจากแผนแต่แสดงรายชื่อใน "ข้อควรตรวจ" (01 ตัดรายการเหล่านี้ทิ้งเลย)
--  การคำนวณแผน (ใช้เฉลี่ย/สัปดาห์ เป้าหมายคงคลัง ควรเบิกเพิ่ม สถานะ มูลค่า ABC) ทำใน planning.py
--  เพราะผู้ใช้ปรับรอบการเบิก/สัปดาห์สำรอง/เกณฑ์เกินคลังบนหน้าจอแล้วต้องเห็นผลทันทีโดยไม่ถาม HOSxP ซ้ำ (ADR 0003)
--
--  ใช้ CTE ชุดเดียวกับ 01_THOSxPInventoryStockDepartmentI.sql (ถ้าแก้ตรรกะยอดคงเหลือ/ค้างเบิก ต้องแก้ทั้ง 01 02 และ 03)
--  นิยามคำทั้งหมดอยู่ใน CONTEXT.md
--
--  ยอดใช้ = จ่ายผู้ป่วย + ตัดจ่ายด้วยมือ (เหตุผล 3 และทุกใบของหน่วยงานออกหน่วย) ย้อนหลัง days วัน · จำนวนวันที่มีข้อมูล = นับจากวันจ่ายแรกของคลังนั้น ไม่เกิน days
--  (ระบบเริ่มบันทึกการจ่าย 16 ต.ค. 2569 — หารด้วย 90 ตรง ๆ จะต่ำกว่าจริง)
-- =====================================================================================

WITH params AS (
    -- params:begin
    SELECT 1::int         AS department_id,     -- ⚙️ NULL = ทุกคลังย่อย
           90::int        AS days,              -- ⚙️
           1::int         AS drug_type,         -- ⚙️ รหัสชนิดรายการที่เป็น "ยา" (stock_item.item_type)
           NULL::date     AS data_start, -- ⚙️ วันเริ่มข้อมูลการจ่ายที่เชื่อถือได้ (NULL = ทุกวันที่มี) — ก่อนวันนี้ไม่นับเป็นยอดใช้
           47::int         AS outreach_department_id,   -- ⚙️ หน่วยงาน ออกหน่วย: ใบตัดจ่ายด้วยมือของหน่วยนี้หักจากคลังแม่ (NULL = ไม่มี)
           1::int          AS outreach_parent_id,       -- ⚙️ คลังแม่ของหน่วยงานออกหน่วย
           NULL::int[]     AS open_dept,                -- ยอดยกมา: แอปส่งจากหน้า "เทียบยอดกับ HOSxP" (Navicat = NULL ไม่มียอดยกมา)
           NULL::int[]     AS open_item,
           NULL::numeric[] AS open_qty
    -- params:end
),

-- ───────────── ชุด CTE เดียวกับไฟล์ 01 ─────────────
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
data_span AS (   -- ระบบเพิ่งเริ่มบันทึกการจ่าย (16 ต.ค. 2569): ข้อมูลยังไม่ถึง 90 วัน ห้ามหารด้วย 90 ตรง ๆ
    -- จำนวนวันที่มีข้อมูลจริงของแต่ละคลังย่อย = นับจากวันจ่ายแรก ถึงวันนี้ (รวมทั้งสองวัน) ไม่เกิน days
    SELECT o.department_id,
           GREATEST(1, LEAST(p.days, current_date - min(o.request_date) + 1)) AS data_days
    FROM stock_opitemrece o
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR o.department_id = p.department_id)
      AND o.qty IS NOT NULL                                           -- แถวเก่าก่อนเริ่มใช้ระบบ (จำนวนว่าง) ไม่นับ
      AND (p.data_start IS NULL OR o.request_date >= p.data_start)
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
received AS (   -- เคยรับเข้าคลังย่อย = มียอดยกมา/เบิกเข้า/รับเข้าอื่น หรือมีใบตัดจ่ายด้วยมือ (ไม่จำกัดวันที่)
    SELECT department_id, item_id FROM bal WHERE has_base
    UNION
    SELECT department_id, item_id FROM price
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
           si.item_common_name,
           si.item_unit,
           si.item_package_name,
           COALESCE(pk.pack_qty, NULLIF(si.item_unit_qty, 0)) AS pack_qty,   -- [A6] ขนาดบรรจุจากใบเบิกล่าสุด (qty ÷ จำนวนแพ็ค)
           t.item_type_name,
           COALESCE(b.left_qty, 0)      AS left_qty,
           COALESCE(b.has_base, false)  AS has_base,
           pr.unit_price                AS unit_price,        -- ราคาต่อหน่วยจากใบตัดจ่ายด้วยมือล่าสุด (ไม่มี = ไม่ทราบราคา)
           COALESCE(pd.pending_qty, 0)  AS pending_qty,
           COALESCE(u.used_qty, 0)      AS used_qty,
           COALESCE(ds.data_days, p.days) AS data_days,
           (si.item_type IS DISTINCT FROM p.drug_type AND rc.item_id IS NULL) AS unstocked
    FROM keys k
    CROSS JOIN params p
    LEFT JOIN data_span ds        ON ds.department_id = k.department_id
    JOIN stock_item si            ON si.item_id = k.item_id
    LEFT JOIN pack pk             ON pk.item_id = si.item_id
    LEFT JOIN stock_item_type t   ON t.item_type = si.item_type
    LEFT JOIN stock_department d  ON d.department_id = k.department_id
    LEFT JOIN bal b               ON b.department_id = k.department_id AND b.item_id = k.item_id
    LEFT JOIN price pr            ON pr.department_id = k.department_id AND pr.item_id = k.item_id
    LEFT JOIN usage u             ON u.department_id = k.department_id AND u.item_id = k.item_id
    LEFT JOIN pending pd          ON pd.department_id = k.department_id AND pd.item_id = k.item_id
    LEFT JOIN received rc         ON rc.department_id = k.department_id AND rc.item_id = k.item_id
)

SELECT department_name                AS "คลังย่อย",
       item_name                      AS "ชื่อรายการ",
       item_unit                      AS "หน่วย",
       item_type_name                 AS "ชนิด",
       left_qty                       AS "ยอดคงเหลือ",
       pending_qty                    AS "ยอดค้างเบิก",
       used_qty                       AS "ยอดใช้",
       data_days                      AS "จำนวนวันที่มีข้อมูล",
       unit_price                     AS "ราคาต่อหน่วย",
       pack_qty                       AS "ขนาดบรรจุ",
       item_package_name              AS "ชื่อแพ็ค",
       has_base                       AS "มียอดตั้งต้น",
       item_id                        AS "รหัสรายการ",        -- ใช้เปิดรายละเอียดรายการ (sql/04)
       department_id                  AS "รหัสคลังย่อย",
       item_common_name               AS "ชื่อสามัญ",
       unstocked                      AS "วัสดุไม่ถือสต็อก"   -- ไม่ใช่ยา + ไม่เคยรับเข้า → แอปซ่อนจากแผน (แสดงในข้อควรตรวจ)
FROM base
ORDER BY department_name, item_name;
