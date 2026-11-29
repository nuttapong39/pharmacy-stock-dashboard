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
--  ยอดใช้ = จ่ายผู้ป่วย + ตัดจ่ายด้วยมือ (เหตุผล 3) ย้อนหลัง days วัน · จำนวนวันที่มีข้อมูล = นับจากวันจ่ายแรกของคลังนั้น ไม่เกิน days
--  (ระบบเริ่มบันทึกการจ่าย 16 ต.ค. 2569 — หารด้วย 90 ตรง ๆ จะต่ำกว่าจริง)
-- =====================================================================================

WITH params AS (
    -- params:begin
    SELECT 1::int         AS department_id,     -- ⚙️ NULL = ทุกคลังย่อย
           90::int        AS days,              -- ⚙️
           1::int         AS drug_type,         -- ⚙️ รหัสชนิดรายการที่เป็น "ยา" (stock_item.item_type)
           NULL::date     AS data_start, -- ⚙️ วันเริ่มข้อมูลการจ่ายที่เชื่อถือได้ (NULL = ทุกวันที่มี) — ก่อนวันนี้ไม่นับเป็นยอดใช้
           47::int         AS outreach_department_id,   -- ⚙️ หน่วยงาน ออกหน่วย: ใบตัดจ่ายด้วยมือของหน่วยนี้นับเป็นยอดใช้ของคลังแม่ (NULL = ไม่มี)
           1::int          AS outreach_parent_id        -- ⚙️ คลังแม่ของหน่วยงานออกหน่วย
    -- params:end
),

-- ───────────── ชุด CTE เดียวกับไฟล์ 01 ─────────────
-- ยอดคงเหลือ = ผลรวมคงเหลือของทุก lot ในคลังย่อย ตามที่ HOSxP Inventory บันทึก (stock_draw_stat, database chk_inventory · ADR 0006)
-- ตัวเลขเดียวกับหน้าจอ/ไฟล์ export คลังย่อยของ HOSxP (เทียบ export 29 พ.ย. 2569: ตรง 335/335)
-- ติดลบได้ตามที่ HOSxP บันทึก (ไม่ปรับเป็น 0 เอง)
lots AS (
    SELECT s.department_id, s.item_id, s.item_lotno, s.item_expire, s.left_qty::numeric AS left_qty
    FROM stock_draw_stat s
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR s.department_id = p.department_id)
),
-- มูลค่า = คงเหลือ × ต้นทุนของแต่ละ lot ที่รับเข้าคลังนี้ (stock_draw_list)
lot_cost AS (
    SELECT d.department_id, COALESCE(di.item_id, il.item_id) AS item_id,
           sum(dl.stock_draw_left_qty * dl.stock_draw_unitcost) AS left_value,
           (array_agg(dl.stock_draw_unitcost ORDER BY d.stock_draw_date DESC, dl.stock_draw_list_id DESC))[1] AS last_cost,
           sum(dl.stock_draw_qty)::numeric AS recv_qty
    FROM stock_draw_list dl
    JOIN stock_draw d ON d.stock_draw_id = dl.stock_draw_id
    LEFT JOIN stock_draw_item di ON di.stock_draw_item_id = dl.stock_draw_item_id
    LEFT JOIN stock_item_list il ON il.item_list_id = dl.item_list_id
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR d.department_id = p.department_id)
      AND COALESCE(d.draw_cancel, 'N') <> 'Y' AND COALESCE(dl.draw_cancel, 'N') <> 'Y'
    GROUP BY 1, 2
),
bal AS (
    SELECT l.department_id, l.item_id,
           COALESCE(c.recv_qty, 0)                                              AS recv_qty,
           sum(l.left_qty)                                                      AS left_qty,
           COALESCE(sum(l.left_qty) FILTER (WHERE l.item_expire < current_date), 0) AS expired_qty,
           COALESCE(c.left_value, 0)                                            AS left_value,
           CASE WHEN sum(l.left_qty) > 0 AND c.left_value > 0
                THEN round(c.left_value / sum(l.left_qty), 4) ELSE c.last_cost END AS unit_price,
           true                                                                 AS has_base
    FROM lots l
    LEFT JOIN lot_cost c ON c.department_id = l.department_id AND c.item_id = l.item_id
    GROUP BY l.department_id, l.item_id, c.recv_qty, c.left_value, c.last_cost
),
-- จ่ายออก: คำขอตัดสต็อกที่ตัดแล้ว (HOSxP นับยอดใช้จากตารางนี้ ไม่ใช่ stock_opitemrece)
dispense AS (
    SELECT r.department_id, r.item_id, sum(r.request_qty)::numeric AS qty
    FROM stock_opitemrece_request r
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR r.department_id = p.department_id)
      AND r.request_ok = 'Y'
      AND r.request_datetime >= current_date - p.days
      AND (p.data_start IS NULL OR r.request_datetime >= p.data_start)   -- ก่อนเริ่มใช้ระบบจริงไม่นับเป็นยอดใช้
    GROUP BY 1, 2
),
-- จ่ายออก: ตัดจ่ายด้วยมือ เหตุผล 3 = จ่ายให้กับผู้ป่วย + ทุกใบของหน่วยงานออกหน่วย (ใช้ยาของคลังแม่)
-- เหตุผลอื่น (เช่น 4 ปรับยอด/คืนยา) ลดยอดคงเหลือแต่ไม่ใช่การใช้
manual_use AS (
    SELECT CASE WHEN h.department_id = p.outreach_department_id THEN p.outreach_parent_id ELSE h.department_id END AS department_id,
           mi.item_id, sum(mi.item_qty)::numeric AS qty
    FROM stock_manual_item mi
    JOIN stock_manual_head h ON h.stock_manual_id = mi.stock_manual_id
    CROSS JOIN params p
    WHERE h.approve = 'Y'
      AND ((h.stock_manual_reason_id = 3 AND (p.department_id IS NULL OR h.department_id = p.department_id))
           OR (h.department_id = p.outreach_department_id
               AND (p.department_id IS NULL OR p.outreach_parent_id = p.department_id)))
      AND h.draw_date >= current_date - p.days
      AND (p.data_start IS NULL OR h.draw_date >= p.data_start)
    GROUP BY 1, 2
),
usage AS (
    SELECT department_id, item_id, sum(qty) AS used_qty
    FROM (SELECT * FROM dispense UNION ALL SELECT * FROM manual_use) x
    GROUP BY 1, 2
),
data_span AS (   -- ระบบเพิ่งเริ่มบันทึกการจ่าย (16 ต.ค. 2569): ข้อมูลยังไม่ถึง 90 วัน ห้ามหารด้วย 90 ตรง ๆ
    -- จำนวนวันที่มีข้อมูลจริงของแต่ละคลังย่อย = นับจากวันจ่ายแรก ถึงวันนี้ (รวมทั้งสองวัน) ไม่เกิน days
    SELECT r.department_id,
           GREATEST(1, LEAST(p.days, current_date - min(r.request_datetime)::date + 1)) AS data_days
    FROM stock_opitemrece_request r
    CROSS JOIN params p
    WHERE (p.department_id IS NULL OR r.department_id = p.department_id)
      AND r.request_ok = 'Y'
      AND (p.data_start IS NULL OR r.request_datetime >= p.data_start)
    GROUP BY r.department_id, p.days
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
received AS (   -- เคยรับเข้าคลังย่อย = มี lot ในคลังนั้น (แม้คงเหลือ 0)
    SELECT department_id, item_id FROM bal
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
           b.unit_price                 AS unit_price,        -- ราคาต่อหน่วยเฉลี่ยของ lot ที่เหลือ (ไม่มี lot = ไม่ทราบราคา)
           COALESCE(b.expired_qty, 0)   AS expired_qty,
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
       expired_qty                    AS "ยอดหมดอายุแล้ว",     -- ในยอดคงเหลือ: lot ที่เลยวันหมดอายุแล้ว (ใช้ไม่ได้)
       item_id                        AS "รหัสรายการ",        -- ใช้เปิดรายละเอียดรายการ (sql/04)
       department_id                  AS "รหัสคลังย่อย",
       item_common_name               AS "ชื่อสามัญ",
       unstocked                      AS "วัสดุไม่ถือสต็อก"   -- ไม่ใช่ยา + ไม่เคยรับเข้า → แอปซ่อนจากแผน (แสดงในข้อควรตรวจ)
FROM base
ORDER BY department_name, item_name;
