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
