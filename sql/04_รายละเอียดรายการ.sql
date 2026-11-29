-- =====================================================================================
--  04_รายละเอียดรายการ.sql
--  ประวัติของ "รายการเดียว" ในคลังย่อยเดียว — ใช้ในหน้าต่างรายละเอียด (กดการ์ด/แถว) ของ Dashboard
--  HOSxP PostgreSQL 15 · รันบน Slave .119 (read-only) · SELECT ล้วน · ไม่มีข้อมูลผู้ป่วย
--
--  ⚙️ แก้ค่าได้ที่ CTE "params" (ในแอปส่ง department_id / item_id ของรายการที่กดมาให้)
--     department_id : คลังย่อย (1 = ห้องจ่ายยา)
--     item_id       : stock_item.item_id — ดูได้จากคอลัมน์ "รหัสรายการ" ของ 02
--     days          : ช่วงย้อนหลังของใบเบิกค้าง (ต้องตรงกับ 02)
--     data_start    : วันเริ่มข้อมูลการจ่ายที่เชื่อถือได้ (ต้องตรงกับ 02)
--
--  ผลลัพธ์ 3 ส่วนในตารางเดียว (คอลัมน์ "ส่วน"):
--     week    : ยอดใช้รายสัปดาห์ (คำขอตัดสต็อก + ตัดจ่ายด้วยมือ เหตุผล 3 และของหน่วยงานออกหน่วย - นิยามเดียวกับ usage ของ 01/02) (เริ่มวันจันทร์) ไม่เกิน 13 สัปดาห์ นับจากสัปดาห์ที่คลังนี้เริ่มบันทึกการจ่าย
--               สัปดาห์ที่ไม่มีการจ่ายแสดงเป็น 0 · สัปดาห์ปัจจุบันยังไม่ครบ
--     pending : ใบเบิกที่ยังค้าง (นิยามเดียวกับ CTE pending ของ 01/02 — ถ้าแก้ต้องแก้ทุกไฟล์)
--     receipt : เบิกเข้าคลังย่อย 3 ครั้งล่าสุด (ไม่นับใบที่ยกเลิก)
--     lot     : lot ที่ยังมีของ (วันที่ = วันหมดอายุ, จำนวน = คงเหลือ, เลขที่ lot)
--  ใบเบิกในฐานข้อมูลนี้ไม่มีเลขที่ใบ (stock_subdraw_no ว่าง) จึงแสดงเฉพาะวันที่และจำนวน
-- =====================================================================================

WITH params AS (
    -- params:begin
    SELECT 1::int  AS department_id,   -- ⚙️
           0::int  AS item_id,         -- ⚙️
           90::int AS days,            -- ⚙️
           NULL::date AS data_start,   -- ⚙️ ต้องตรงกับ 02 (.env DATA_START_DATE)
           47::int AS outreach_department_id,   -- ⚙️ ต้องตรงกับ 02 (หน่วยงาน ออกหน่วย)
           1::int  AS outreach_parent_id        -- ⚙️ ต้องตรงกับ 02
    -- params:end
),
first_use AS (   -- วันที่คลังนี้เริ่มบันทึกการจ่าย (ระบบเริ่ม 16 ต.ค. 2569) — ไม่แสดงสัปดาห์ก่อนหน้านั้น
    SELECT min(r.request_datetime)::date AS first_date
    FROM stock_opitemrece_request r
    CROSS JOIN params p
    WHERE r.department_id = p.department_id AND r.request_ok = 'Y'   -- เหมือน data_span ของ 02
      AND (p.data_start IS NULL OR r.request_datetime >= p.data_start)
),
weeks AS (
    SELECT generate_series(
               GREATEST(date_trunc('week', COALESCE(f.first_date, current_date)::timestamp),
                        date_trunc('week', current_date::timestamp) - interval '12 weeks'),
               date_trunc('week', current_date::timestamp),
               interval '1 week')::date AS week_start
    FROM first_use f
),
used AS (
    SELECT r.request_datetime::date AS day, r.request_qty AS qty
    FROM stock_opitemrece_request r
    CROSS JOIN params p
    WHERE r.department_id = p.department_id AND r.item_id = p.item_id AND r.request_ok = 'Y'
      AND (p.data_start IS NULL OR r.request_datetime >= p.data_start)   -- เหมือน dispense ของ 02
    UNION ALL
    SELECT h.draw_date, mi.item_qty
    FROM stock_manual_item mi
    JOIN stock_manual_head h ON h.stock_manual_id = mi.stock_manual_id
    CROSS JOIN params p
    WHERE mi.item_id = p.item_id AND h.approve = 'Y'
      AND ((h.department_id = p.department_id AND h.stock_manual_reason_id = 3)
           OR (h.department_id = p.outreach_department_id AND p.outreach_parent_id = p.department_id))
      AND (p.data_start IS NULL OR h.draw_date >= p.data_start)      -- เหมือน manual_use ของ 02
),
weekly AS (
    SELECT 'week'::text AS part, w.week_start AS day, COALESCE(sum(u.qty), 0)::numeric AS qty,
           NULL::numeric AS got, NULL::numeric AS remain, NULL::text AS lot
    FROM weeks w
    LEFT JOIN used u ON u.day >= w.week_start AND u.day < w.week_start + 7
    GROUP BY w.week_start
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
    SELECT 'pending'::text AS part, sd.stock_subdraw_date AS day, sl.stock_subdraw_qty::numeric AS qty,
           COALESCE(db.drawn_qty, 0)::numeric AS got,
           GREATEST(sl.stock_subdraw_qty - COALESCE(db.drawn_qty, 0), 0)::numeric AS remain, NULL::text AS lot
    FROM stock_subdraw sd
    JOIN stock_subdraw_list sl     ON sl.stock_subdraw_id = sd.stock_subdraw_id
    LEFT JOIN drawn_by_request db  ON db.stock_subdraw_list_id = sl.stock_subdraw_list_id
    CROSS JOIN params p
    WHERE sd.department_id = p.department_id
      AND sl.item_id = p.item_id
      AND sd.stock_subdraw_date >= current_date - p.days
      AND COALESCE(sd.subdraw_cancel, 'N')         <> 'Y'
      AND COALESCE(sd.stock_subdraw_complete, 'N') <> 'Y'
      AND COALESCE(sd.stock_subdraw_suspend, 'N') <> 'Y'
      AND sl.stock_subdraw_qty - COALESCE(db.drawn_qty, 0) > 0
),
receipts AS (
    SELECT * FROM (
        SELECT 'receipt'::text AS part, dr.stock_draw_date AS day, sum(di.draw_qty)::numeric AS qty,
               NULL::numeric AS got, NULL::numeric AS remain, NULL::text AS lot
        FROM stock_draw_item di
        JOIN stock_draw dr ON dr.stock_draw_id = di.stock_draw_id
        CROSS JOIN params p
        WHERE dr.department_id = p.department_id
          AND di.item_id = p.item_id
          AND COALESCE(dr.draw_cancel, 'N') <> 'Y'
        GROUP BY dr.stock_draw_id, dr.stock_draw_date
        ORDER BY dr.stock_draw_date DESC, dr.stock_draw_id DESC
        LIMIT 3
    ) last3
),
lots AS (   -- lot ที่ยังมีของ เรียงตามวันหมดอายุ (FEFO) — ผลรวมเท่ากับยอดคงเหลือของ 01/02
    SELECT 'lot'::text AS part, s.item_expire AS day, s.left_qty::numeric AS qty,
           NULL::numeric AS got, NULL::numeric AS remain, s.item_lotno::text AS lot
    FROM stock_draw_stat s
    CROSS JOIN params p
    WHERE s.department_id = p.department_id AND s.item_id = p.item_id AND s.left_qty <> 0
)

SELECT part   AS "ส่วน",
       day    AS "วันที่",
       qty    AS "จำนวน",
       got    AS "ได้แล้ว",
       remain AS "ค้าง",
       lot    AS "เลขที่ lot"
FROM (SELECT * FROM weekly UNION ALL SELECT * FROM pending UNION ALL SELECT * FROM receipts UNION ALL SELECT * FROM lots) x
ORDER BY part, day;
