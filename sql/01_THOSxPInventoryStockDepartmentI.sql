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
--     outreach_department_id / outreach_parent_id : หน่วยงานออกหน่วย (47) ใช้ยาของคลังแม่ (1) — นับเป็นยอดใช้ของคลังแม่
--
--  รันบน database chk_inventory (ข้อมูลคลังจริงของ HOSxP Inventory · ADR 0006) — chk_hosxe มีข้อมูลคลังไม่ครบ
--     ยอดคงเหลือ = ผลรวม lot (stock_draw_stat) · มูลค่า = คงเหลือ × ต้นทุน lot · ยอดใช้ = คำขอตัดสต็อก + ตัดจ่ายด้วยมือ
--     [A5] ค้างเบิก = ใบเบิกที่ยังไม่ complete/ไม่ยกเลิก − ที่จ่ายตามใบนั้นแล้ว (R3-4)
--
--  ความต่างจาก export เดิมโดยตั้งใจ:
--     - "เฉลี่ยต่อเดือน" ไม่ปัดเป็นทวีคูณ 30 (export ครึ่งหลังปัด)
--     - Max/Min มีครบทุกรายการ (export ครึ่งหลังว่าง)
--     - "ยอดรอจัดซื้อ" → "ยอดค้างเบิก" (คลังย่อยไม่ได้จัดซื้อเอง)
--     - lot/วันหมดอายุ ดูได้ในแท็บใกล้หมดอายุ (sql/05) แทนคอลัมน์ในหน้านี้
--     - มูลค่ารวมทั้งคลัง ดูได้จาก 03_ตรวจเทียบกับ_export.sql (03 ไม่ตัดวัสดุที่ไม่ได้ถือสต็อก เพราะเทียบกับ export ที่มีทุกรายการ)
-- =====================================================================================

WITH params AS (
    -- params:begin
    SELECT 1::int       AS department_id,   -- ⚙️ NULL = ทุกคลังย่อย
           90::int      AS days,            -- ⚙️
           1.0::numeric AS min_months,      -- ⚙️
           3.0::numeric AS max_months,      -- ⚙️
           1::int       AS drug_type,       -- ⚙️ รหัสชนิดรายการที่เป็น "ยา" (stock_item.item_type)
           NULL::date   AS data_start,       -- ⚙️ วันเริ่มข้อมูลการจ่ายที่เชื่อถือได้ (NULL = ทุกวันที่มี) — ก่อนวันนี้ไม่นับเป็นยอดใช้
           47::int         AS outreach_department_id,   -- ⚙️ หน่วยงาน ออกหน่วย: ใบตัดจ่ายด้วยมือของหน่วยนี้นับเป็นยอดใช้ของคลังแม่ (NULL = ไม่มี)
           1::int          AS outreach_parent_id        -- ⚙️ คลังแม่ของหน่วยงานออกหน่วย
    -- params:end
),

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

received AS (   -- เคยรับเข้าคลังย่อย = มี lot ในคลังนั้น (แม้คงเหลือ 0)
    SELECT department_id, item_id FROM bal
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
