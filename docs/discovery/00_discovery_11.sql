-- =====================================================================================
--  00_discovery_11.sql - หาช่องทาง "รับเข้า" และ "ลดยอด" ที่ Dashboard มองไม่เห็น
--  ที่มา: เทียบ export คลังย่อย HOSxP 27 พ.ย. 2569 (รายการสินค้าในคลังย่อย-update.xls) กับ Dashboard
--     - ใน export: ยอดคงเหลือ = ยอดรับ - อัตราการใช้ ตรง 296/335 รายการ (HOSxP คิดแบบบัญชีสะสม)
--     - มีของเข้าโดยไม่มีใบเบิก: Trazodone +2500 (20 พ.ย.), Gemfibrozil +3000 (19 พ.ย.)
--     - มีของออกที่ไม่ใช่จ่ายผู้ป่วย: Paracetamol 500mg 480, Tramadol 50mg 250, Albendazole 44
--     - วัสดุ 10 รายการมีใน export แต่ไม่เคยมีใบเบิก/ใบ manual เช่น Syringe Disp. 3mL., Urine Bag Adult
--  บัญชี dash_ro อ่านตารางเหล่านี้ไม่ได้ -> รันใน Navicat ด้วยบัญชีที่อ่านได้ทั้งหมด (SELECT ล้วน) แล้วแปะผลกลับมา
--  รันบน Slave .119 - ห้องจ่ายยา department_id = 1
-- =====================================================================================

-- R11-1) จำนวนเอกสาร/แถวของห้องจ่ายยาในแต่ละช่องทาง ตั้งแต่ 1 ต.ค. 2569
SELECT 'dep_donation (รับเข้าอื่น/บริจาค)' AS src, count(DISTINCT d.stock_dep_donation_id) AS docs, count(l.*) AS lines, sum(l.qty) AS qty, min(d.stock_dep_donation_date) AS first_d, max(d.stock_dep_donation_date) AS last_d
FROM stock_dep_donation d LEFT JOIN stock_dep_donation_list l ON l.stock_dep_donation_id = d.stock_dep_donation_id
WHERE d.department_id = 1 AND d.stock_dep_donation_date >= DATE '2026-10-01'
UNION ALL
SELECT 'transfer_draw ออกจาก dep 1', count(DISTINCT t.stock_transfer_draw_id), count(i.*), sum(i.item_qty), min(t.stock_transfer_draw_date), max(t.stock_transfer_draw_date)
FROM stock_transfer_draw t LEFT JOIN stock_transfer_draw_item i ON i.stock_transfer_draw_id = t.stock_transfer_draw_id
WHERE 1 IN (t.department_id_from, t.stock_transfer_draw_departmant_id_start) AND t.stock_transfer_draw_date >= DATE '2026-10-01'
UNION ALL
SELECT 'transfer_draw เข้า dep 1', count(DISTINCT t.stock_transfer_draw_id), count(i.*), sum(i.item_qty), min(t.stock_transfer_draw_date), max(t.stock_transfer_draw_date)
FROM stock_transfer_draw t LEFT JOIN stock_transfer_draw_item i ON i.stock_transfer_draw_id = t.stock_transfer_draw_id
WHERE 1 IN (t.department_id_to, t.stock_transfer_draw_departmant_id_end) AND t.stock_transfer_draw_date >= DATE '2026-10-01'
UNION ALL
SELECT 'dep_return (คืนคลังหลัก)', count(DISTINCT r.stock_dep_return_id), count(i.*), sum(i.total_qty), min(r.stock_dep_return_date), max(r.stock_dep_return_date)
FROM stock_dep_return r LEFT JOIN stock_dep_return_item i ON i.stock_dep_return_id = r.stock_dep_return_id
WHERE r.department_id = 1 AND r.stock_dep_return_date >= DATE '2026-10-01'
UNION ALL
SELECT 'cutpay (ตัดจ่าย)', count(DISTINCT c.stock_cutpay_id), count(l.*), sum(l.stock_cutpay_qty), min(COALESCE(c.stock_cutpay_date, c.cutpay_date)), max(COALESCE(c.stock_cutpay_date, c.cutpay_date))
FROM stock_cutpay c LEFT JOIN stock_cutpay_list l ON l.stock_cutpay_id = c.stock_cutpay_id
WHERE c.department_id = 1 AND COALESCE(c.stock_cutpay_date, c.cutpay_date) >= DATE '2026-10-01'
UNION ALL
SELECT 'substock_detail (บัญชีคลังย่อย?)', count(*), count(*), sum(in_qty) - sum(out_qty), min(substock_date), max(substock_date)
FROM stock_substock_detail WHERE department_id = 1
UNION ALL
SELECT 'remain_summary (ยอดสรุป?)', count(*), count(*), sum(total_left_unitqty), NULL, NULL
FROM stock_remain_summary WHERE department_id = 1
UNION ALL
SELECT 'draw_list (ล็อตที่รับเข้า)', count(DISTINCT dl.stock_draw_id), count(*), sum(dl.stock_draw_qty), min(dr.stock_draw_date), max(dr.stock_draw_date)
FROM stock_draw_list dl LEFT JOIN stock_draw dr ON dr.stock_draw_id = dl.stock_draw_id
WHERE dr.department_id = 1 OR dl.department_id_x = 1
UNION ALL
SELECT 'dep_adj_stat (ตรวจนับ/ปรับยอด)', count(DISTINCT s.stock_dep_adj_stat_id), count(l.*), sum(l.item_qty), min(s.stat_date), max(s.stat_date)
FROM stock_dep_adj_stat s LEFT JOIN stock_dep_adj_stat_list l ON l.stock_dep_adj_stat_id = s.stock_dep_adj_stat_id
WHERE s.department_id = 1
UNION ALL
SELECT 'dep_cf (ยอดยกไป/ยกมา)', count(DISTINCT h.stock_dep_cf_head_id), count(d.*), sum(d.qty), min(h.stock_cf_date), max(h.stock_cf_date)
FROM stock_dep_cf_head h LEFT JOIN stock_dep_cf_detail d ON d.stock_dep_cf_head_id = h.stock_dep_cf_head_id
WHERE h.department_id = 1;

-- R11-2) ชื่อเหตุผลของใบ manual (3 = จ่ายให้กับผู้ป่วย, 4 = ?)
SELECT stock_manual_reason_id, stock_manual_reason_name FROM stock_manual_reason ORDER BY 1;

-- R11-3) ยาตัวอย่าง: ทุกการเคลื่อนไหวในช่องทางที่สงสัย (ดูว่าตัวไหนอธิบายตัวเลขด้านบน)
WITH it AS (
    SELECT item_id, item_name FROM stock_item
    WHERE item_name IN ('Trazodone 50mg', 'Gemfibrozil 300mg', 'Sodium Valproate 200mg', 'Paracetamol 500mg',
                        'Tramadol 50mg', 'Albendazole 200mg', 'Syringe Disp. 3mL.', 'Urine Bag Adult')
       OR item_id = 963   -- ยาอมมะแว้ง (20เม็ด/ซอง): ยอดเพิ่ม ~53 ซอง ระหว่าง 11-12 พ.ย. โดยไม่มีใบเบิก
)
SELECT it.item_name, 'dep_donation' AS src, d.stock_dep_donation_date AS d, l.qty AS qty, d.donation_note::varchar(80) AS note
FROM stock_dep_donation_list l JOIN stock_dep_donation d ON d.stock_dep_donation_id = l.stock_dep_donation_id JOIN it ON it.item_id = l.item_id
WHERE d.department_id = 1
UNION ALL
SELECT it.item_name, 'transfer_draw ' || t.department_id_from || '->' || t.department_id_to, t.stock_transfer_draw_date, i.item_qty, t.stock_transfer_draw_no
FROM stock_transfer_draw_item i JOIN stock_transfer_draw t ON t.stock_transfer_draw_id = i.stock_transfer_draw_id JOIN it ON it.item_id = i.item_id
WHERE 1 IN (t.department_id_from, t.department_id_to, t.stock_transfer_draw_departmant_id_start, t.stock_transfer_draw_departmant_id_end)
UNION ALL
SELECT it.item_name, 'dep_return', r.stock_dep_return_date, i.total_qty, r.document_no
FROM stock_dep_return_item i JOIN stock_dep_return r ON r.stock_dep_return_id = i.stock_dep_return_id JOIN it ON it.item_id = i.item_id
WHERE r.department_id = 1
UNION ALL
SELECT it.item_name, 'cutpay type ' || COALESCE(c.cutpay_type_id::text, '-'), COALESCE(c.stock_cutpay_date, c.cutpay_date), l.stock_cutpay_qty, c.stock_cutpay_no
FROM stock_cutpay_list l JOIN stock_cutpay c ON c.stock_cutpay_id = l.stock_cutpay_id JOIN it ON it.item_id = l.stock_cutpay_item_id
WHERE c.department_id = 1
UNION ALL
SELECT it.item_name, 'substock ' || COALESCE(s.substock_type, '-'), s.substock_date, COALESCE(s.in_qty, 0) - COALESCE(s.out_qty, 0), NULL
FROM stock_substock_detail s JOIN it ON it.item_id = s.item_id
WHERE s.department_id = 1
UNION ALL
SELECT it.item_name, 'remain_summary', NULL, s.total_left_unitqty, 'total_qty=' || s.total_qty
FROM stock_remain_summary s JOIN it ON it.item_id = s.item_id
WHERE s.department_id = 1
ORDER BY 1, 3, 2;
