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
           90::int AS days,              -- ⚙️
           NULL::date      AS data_start,               -- ⚙️ ต้องตรงกับ 02 (.env DATA_START_DATE)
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
