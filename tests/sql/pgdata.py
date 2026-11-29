"""ข้อมูลทดสอบสำหรับ PostgreSQL จริง (ใช้ร่วมกันระหว่าง test_sql_pg.py และ test_e2e_pg.py)"""


def d(days_ago):
    return f"(current_date - {days_ago})"


def build_data_sql():
    """รายการ (item_id): 1 Acyclovir เกิน Max · 2 Ceftriaxone ต่ำกว่า Min · 3 Para หมด · 4 Omeprazole เพียงพอ+ค้างเบิก
       5 ORS ใกล้ Min · 6 เซรุ่ม ไม่มีการใช้ · 7 ว่างเปล่า (ต้องไม่โผล่) · 8 จ่ายก่อนรับเข้า
       9 ไม้ค้ำยัน = วัสดุ (ชนิด 4 ไม่มีชื่อ) จ่าย 1 คู่ ไม่เคยรับเข้า → วัสดุที่ไม่ได้ถือสต็อก (ซ่อน)
       ORS = วัสดุที่ถือสต็อกจริง (มีใบ manual) → ต้องแสดง · 8 = ยาที่ไม่เคยรับเข้า → ต้องแสดง (ยาไม่ถูกซ่อน)"""
    s = []
    s.append("INSERT INTO stock_department VALUES (1,'ห้องจ่ายยา'),(2,'กลุ่มงานการพยาบาล'),(3,'คลังทดสอบใบ manual');")
    s.append("INSERT INTO stock_item_type VALUES (1,'เวชภัณฑ์ยา'),(2,'วัสดุการแพทย์ทั่วไป');")
    s.append("""INSERT INTO stock_item VALUES
        (1,'Acyclovir 400 mg','tablet',1,1,NULL),
        (2,'Ceftriaxone 1G','vial',1,1,NULL),
        (3,'Para 500','tablet',1,100,'กล่อง'),
        (4,'Omeprazole 20mg','capsule',1,1,NULL),
        (5,'ORS','sachet',2,1,NULL),
        (6,'เซรุ่มงูเห่า','vial',1,1,NULL),
        (7,'รายการว่างเปล่า','tablet',1,1,NULL),
        (8,'ยาจ่ายก่อนรับเข้า','tablet',1,1,NULL),
        (9,'ไม้ค้ำยัน No.46','คู่',4,1,NULL);""")
    # ใบจ่ายเข้าคลังย่อย: 10,11 = คลัง 1 · 12 = คลัง 1 แต่ยกเลิก · 20 = คลัง 2
    s.append(f"""INSERT INTO stock_draw (stock_draw_id, department_id, stock_draw_date, draw_cancel) VALUES
        (10,1,{d(60)},'N'),(11,1,{d(30)},'N'),(12,1,{d(20)},'Y'),(20,2,{d(30)},'N');""")
    # ยอดตั้งต้น = ใบ manual (difference_qty = ยอดหลังตัดจ่าย) ลงวันที่ 95 วันก่อน
    #   doc 1 = ห้องจ่ายยา (ใช้) · doc 2 = คลัง 2 · doc 3 = ใบเก่ากว่าของห้องจ่ายยา (ต้องถูกแทนที่ด้วยใบ 1)
    #   doc 4 = ห้องจ่ายยาแต่ยังไม่อนุมัติ (ต้องไม่นับ)
    s.append(f"""INSERT INTO stock_manual_head VALUES
        (1,1,{d(95)},'Y',3),(2,2,{d(95)},'Y',3),(3,1,{d(200)},'Y',3),(4,1,{d(60)},'N',3);""")
    # (item_id, ยอดหลังตัดจ่าย, ราคา/หน่วย) — ยอดคำนวณให้ได้ Acyclovir 854 · Ceftriaxone 172 · Para 0 · Omeprazole 500 · ORS 110 · เซรุ่ม 9
    base = [(1, 1553, 1.6), (2, 1170, 3.0), (3, 250, 1.0), (4, 900, 2.0), (5, 410, 0.5), (6, 9, 5000), (7, 0, 1.0)]
    rows = [(i, 1, it, b, p) for i, (it, b, p) in enumerate(base, start=1)]
    rows += [(20, 2, 1, 5777, 1.6),      # คลัง 2: 5777 − ใช้ 5000 = 777
             (30, 3, 1, 5, 1.6),         # ใบเก่า → ต้องไม่ถูกใช้
             (40, 4, 1, 99999, 1.6)]     # ยังไม่อนุมัติ → ต้องไม่ถูกใช้
    vals = ','.join(f"({i},{doc},{it},0,{b},{b},{pr})" for i, doc, it, b, pr in rows)
    s.append(f"INSERT INTO stock_manual_item VALUES {vals};")
    # จ่ายผู้ป่วย (opitemrece): (id, dept, item, qty, วันที่ย้อนหลัง)
    use = [(1, 1, 1, 300, 10), (2, 1, 1, 399, 50), (3, 1, 1, 100, 100),          # Acyclovir 699 ในช่วง + 100 นอกช่วง
           (4, 1, 2, 998, 5),                                                    # Ceftriaxone 998
           (5, 1, 3, 250, 15),                                                   # Para 250
           (6, 1, 4, 600, 20),                                                   # Omeprazole 600
           (7, 1, 5, 300, 25),                                                   # ORS 300
           (8, 2, 1, 5000, 3),                                                   # คลัง 2
           (9, 1, 7, 100, 200),
           (10, 1, 8, 40, 5),
           (11, 1, 9, 1, 0)]                                                    # ไม้ค้ำยัน 1 คู่ วันนี้                                                  # รายการว่างเปล่า ใช้นอกช่วงเท่านั้น
    vals = ','.join(f"({i},{dp},{it},{q},{d(ago)})" for i, dp, it, q, ago in use)
    s.append(f"INSERT INTO stock_opitemrece VALUES {vals};")
    # ข้อมูลก่อนเริ่มใช้ระบบ: แถวจ่ายจำนวนว่าง (เหมือนข้อมูลจริงปี 2559–2569) — ต้องไม่ถูกนับเป็นวันที่มีข้อมูล
    s.append(f"INSERT INTO stock_opitemrece VALUES (12,2,1,NULL,{d(300)});")
    # ใบเบิก: 100 = ค้าง (Omeprazole ขอ 500 จ่ายแล้ว 200 → ค้าง 300) · 101 = ปิดแล้ว · 102 = ยกเลิก · 103 = เก่าเกิน 90 วัน
    s.append(f"""INSERT INTO stock_subdraw VALUES
        (100,1,{d(10)},'N','N'),(101,1,{d(10)},'N','Y'),(102,1,{d(10)},'Y','N'),(103,1,{d(120)},'N','N');""")
    # 104 = พักไว้ (suspend) → ไม่นับค้างเบิก · 1004 = ใบเบิกที่บอกจำนวนแพ็ค → ขนาดบรรจุ Ceftriaxone = 100 ÷ 4 = 25
    s.append(f"INSERT INTO stock_subdraw (stock_subdraw_id, department_id, stock_subdraw_date, subdraw_cancel, "
             f"stock_subdraw_complete, stock_subdraw_suspend) VALUES (104,1,{d(10)},'N','N','Y');")
    s.append("""INSERT INTO stock_subdraw_list (stock_subdraw_list_id, stock_subdraw_id, item_id, stock_subdraw_qty, stock_package_qty) VALUES
        (1000,100,4,500,NULL),(1001,101,4,999,NULL),(1002,102,4,999,NULL),(1003,103,4,999,NULL),
        (1004,101,2,100,4),(1005,104,4,777,NULL);""")
    # ใบจ่ายตามใบเบิก 100: จ่ายมาแล้ว 200 (ใบจ่ายที่ยกเลิกไม่นับ)
    s.append(f"INSERT INTO stock_draw (stock_draw_id, department_id, stock_draw_date, draw_cancel) VALUES "
             f"(30,1,{d(9)},'N'),(31,1,{d(9)},'Y');")
    s.append("INSERT INTO stock_draw_item (stock_draw_item_id, stock_draw_id, item_id, draw_qty, stock_subdraw_list_id) "
             "VALUES (1,30,4,200,1000),(2,31,4,150,1000);")
    # เบิกเข้า Acyclovir 999 เมื่อ 100 วันก่อน = ก่อนวันที่ของยอดตั้งต้น (95 วัน) → ต้องไม่นับซ้ำ
    s.append(f"INSERT INTO stock_draw (stock_draw_id, department_id, stock_draw_date, draw_cancel) VALUES (40,1,{d(100)},'N');")
    s.append("INSERT INTO stock_draw_item (stock_draw_item_id, stock_draw_id, item_id, draw_qty, stock_subdraw_list_id) "
             "VALUES (3,40,1,999,NULL);")
    # คลัง 3 - ใบตัดจ่ายด้วยมือ (เทียบ export HOSxP 27 พ.ย. 2569):
    #   doc 5 = เหตุผล 3 (จ่ายให้กับผู้ป่วย) 30 วันก่อน: Acyclovir ก่อนตัด 230 ตัด 30 เหลือ 200 -> 30 นับเป็นยอดใช้
    #   doc 6 = เหตุผล 4 (ปรับยอด/คืนยา) วันเดียวกัน: Ceftriaxone ก่อนตัด 300 ตัด 100 เหลือ 200 -> ไม่นับเป็นยอดใช้
    #   วันเดียวกับใบ: จ่ายผู้ป่วย 20 + เบิกเข้า 50 ต้องถูกนับ (ตารางจ่ายไม่มีเวลา HOSxP นับต่อจากเวลาทำใบ)
    #   หลังจากนั้นจ่ายอีก 10 -> Acyclovir คงเหลือ 200 + 50 - 20 - 10 = 220 · ยอดใช้ 20 + 10 + 30 = 60
    s.append(f"INSERT INTO stock_manual_head VALUES (5,3,{d(30)},'Y',3),(6,3,{d(30)},'Y',4);")
    s.append("INSERT INTO stock_manual_item VALUES (50,5,1,30,230,200,1.6),(60,6,2,100,300,200,3.0);")
    s.append(f"INSERT INTO stock_opitemrece VALUES (13,3,1,20,{d(30)}),(14,3,1,10,{d(5)});")
    s.append(f"INSERT INTO stock_draw (stock_draw_id, department_id, stock_draw_date, draw_cancel) VALUES (50,3,{d(30)},'N');")
    s.append("INSERT INTO stock_draw_item (stock_draw_item_id, stock_draw_id, item_id, draw_qty, stock_subdraw_list_id) "
             "VALUES (5,50,1,50,NULL);")
    s.extend(inventory_sql())
    return '\n'.join(s)


# ── database chk_inventory (ADR 0006): lot ในคลังย่อย / ต้นทุน lot / คลังหลัก / คำขอตัดสต็อก ──
#   (คลัง, รายการ, lot, วันหมดอายุ (วันจากวันนี้ ลบ = หมดแล้ว), คงเหลือ, ต้นทุน/หน่วย)
LOTS = [(1, 1, 'ACY-A', 400, 800, 1.6), (1, 1, 'ACY-B', 45, 54, 1.6),        # Acyclovir 854 · lot B ใกล้หมดอายุ
        (1, 2, 'CEF-A', 200, 172, 3.0),                                        # Ceftriaxone 172
        (1, 3, 'PARA-A', 300, 0, 1.0),                                         # Para หมดแล้ว (lot เหลือ 0)
        (1, 4, 'OMP-A', 500, 500, 2.0),                                        # Omeprazole 500
        (1, 5, 'ORS-A', 600, 110, 0.5),                                        # ORS 110
        (1, 6, 'SNK-OLD', -10, 4, 5000), (1, 6, 'SNK-NEW', 60, 5, 5000),       # เซรุ่ม 9 = หมดอายุแล้ว 4 + ใช้ได้ 5
        (2, 1, 'ACY-W', 400, 777, 1.6),                                        # คลัง 2
        (3, 1, 'ACY-3', 400, 220, 1.6), (3, 2, 'CEF-3', 400, 200, 3.0)]        # คลัง 3
# คลังหลัก: (item_list_id, รายการ, คลัง, คงเหลือ) — Ceftriaxone มี 0 → เบิกไม่ได้ · ORS อยู่คลังเวชภัณฑ์ (2)
MAIN = [(901, 2, 1, 0), (902, 3, 1, 1000), (903, 1, 1, 5000), (904, 5, 2, 300)]


def inventory_sql():
    s = ["INSERT INTO stock_warehouse VALUES (1,'คลังยา'),(2,'คลังเวชภัณฑ์ที่มิใช่ยา');"]
    s.append('INSERT INTO stock_draw_stat VALUES ' + ','.join(
        f"({i},{dep},{it},'{lot}',current_date + {exp},{q})" for i, (dep, it, lot, exp, q, _) in enumerate(LOTS, start=1)) + ';')
    # ต้นทุน lot: item_list ฝั่งคลังย่อย (คลัง 99 คงเหลือ 0 — ไม่กระทบยอดคลังหลัก) ผูกกับใบเบิกของคลังนั้น
    draw_of = {1: 10, 2: 20, 3: 50}
    s.append('INSERT INTO stock_item_list VALUES ' + ','.join(
        f"({100 + i},{it},99,0)" for i, (dep, it, *_r) in enumerate(LOTS, start=1)) + ','
        + ','.join(f'({i},{it},{wh},{q})' for i, it, wh, q in MAIN) + ';')
    s.append('INSERT INTO stock_draw_list VALUES ' + ','.join(
        f"({i},{100 + i},{draw_of[dep]},NULL,{q},{q},{c},'N')" for i, (dep, it, _l, _e, q, c) in enumerate(LOTS, start=1)) + ';')
    # คำขอตัดสต็อก = แถวจ่ายเดิมทุกแถวที่มีจำนวน (ยอดใช้เท่าเดิม) — แถวจำนวนว่าง (ก่อนเริ่มระบบ) ไม่ใช่คำขอที่ตัดแล้ว
    s.append('INSERT INTO stock_opitemrece_request (stock_opitemrece_request_id, department_id, item_id, request_qty, request_ok, request_datetime) '
             "SELECT stock_opitemrece_id, department_id, item_id, qty, 'Y', request_date + time '10:00' FROM stock_opitemrece WHERE qty IS NOT NULL;")
    return s
