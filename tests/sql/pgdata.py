"""ข้อมูลทดสอบสำหรับ PostgreSQL จริง (ใช้ร่วมกันระหว่าง test_sql_pg.py และ test_e2e_pg.py)"""


def d(days_ago):
    return f"(current_date - {days_ago})"


# ยอดยกมา (ADR 0005) — แอปส่งเข้า sql/ เป็น array จาก SQLite · ทดสอบส่งค่าชุดนี้แทน
#   (คลัง, รายการ, ยอดยกมา): ยอดคงเหลือ = ยอดยกมา + เบิกเข้า + รับเข้าอื่น − จ่าย (Y) − ใบตัดจ่ายด้วยมือ − ใบของหน่วยออกหน่วย
OPENING_ROWS = [(1, 1, 654), (1, 2, 1170), (1, 3, 250), (1, 4, 900), (1, 5, 410), (1, 6, 9), (1, 7, 100), (1, 10, 500),
                (2, 1, 5777),
                (3, 1, 230), (3, 2, 300)]
OPENING = {'open_dept': [r[0] for r in OPENING_ROWS], 'open_item': [r[1] for r in OPENING_ROWS],
           'open_qty': [r[2] for r in OPENING_ROWS]}


def build_data_sql():
    """รายการ (item_id): 1 Acyclovir เกิน Max · 2 Ceftriaxone ต่ำกว่า Min · 3 Para หมด · 4 Omeprazole เพียงพอ+ค้างเบิก
       5 ORS ใกล้ Min · 6 เซรุ่ม ไม่มีการใช้ · 7 ว่างเปล่า (ต้องไม่โผล่) · 8 จ่ายก่อนรับเข้า
       9 ไม้ค้ำยัน = วัสดุ (ชนิด 4 ไม่มีชื่อ) จ่าย 1 คู่ ไม่เคยรับเข้า → วัสดุที่ไม่ได้ถือสต็อก (ซ่อน)
       10 Tramadol = ครบทุกช่องทางของบัญชีสะสม (รับเข้าอื่น, จ่ายที่ยังไม่ตัดสต็อก, ใบปรับยอด, หน่วยงานออกหน่วย)
       ORS = วัสดุที่ถือสต็อกจริง (มีใบ manual) → ต้องแสดง · 8 = ยาที่ไม่เคยรับเข้า → ต้องแสดง (ยาไม่ถูกซ่อน)"""
    s = []
    s.append("INSERT INTO stock_department VALUES (1,'ห้องจ่ายยา'),(2,'กลุ่มงานการพยาบาล'),(3,'คลังทดสอบใบ manual'),"
             "(47,'หน่วยงาน ออกหน่วย');")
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
        (9,'ไม้ค้ำยัน No.46','คู่',4,1,NULL),
        (10,'Tramadol 50mg','capsule',1,1,NULL);""")
    # ใบจ่ายเข้าคลังย่อย: 10,11 = คลัง 1 · 12 = คลัง 1 แต่ยกเลิก · 20 = คลัง 2
    s.append(f"""INSERT INTO stock_draw (stock_draw_id, department_id, stock_draw_date, draw_cancel) VALUES
        (10,1,{d(60)},'N'),(11,1,{d(30)},'N'),(12,1,{d(20)},'Y'),(20,2,{d(30)},'N');""")
    # ใบตัดจ่ายด้วยมือ (ราคาต่อหน่วย = ใบล่าสุด) ลงวันที่ 95 วันก่อน
    #   doc 1 = ห้องจ่ายยา · doc 2 = คลัง 2 · doc 3 = ใบเก่ากว่าของห้องจ่ายยา (ราคาต้องมาจากใบ 1)
    #   doc 4 = ห้องจ่ายยาแต่ยังไม่อนุมัติ: ตัด Acyclovir 500 → ต้องไม่ลดยอด
    s.append(f"""INSERT INTO stock_manual_head VALUES
        (1,1,{d(95)},'Y',3),(2,2,{d(95)},'Y',3),(3,1,{d(200)},'Y',3),(4,1,{d(60)},'N',3);""")
    # (item_id, ยอดในใบ, ราคา/หน่วย) — ตัด 0 หน่วย ใช้เป็นแหล่งราคา · ยอดคงเหลือ Acyclovir 854 · Ceftriaxone 172 · Para 0
    #   · Omeprazole 500 · ORS 110 · เซรุ่ม 9 (คิดจาก OPENING_ROWS)
    base = [(1, 1553, 1.6), (2, 1170, 3.0), (3, 250, 1.0), (4, 900, 2.0), (5, 410, 0.5), (6, 9, 5000), (7, 0, 1.0)]
    rows = [(i, 1, it, 0, b, p) for i, (it, b, p) in enumerate(base, start=1)]
    rows += [(20, 2, 1, 0, 5777, 1.6),     # คลัง 2: ยอดยกมา 5777 − ใช้ 5000 = 777
             (30, 3, 1, 0, 5, 9.9),        # ใบเก่า → ราคาต้องไม่มาจากใบนี้
             (40, 4, 1, 500, 99999, 1.6)]  # ยังไม่อนุมัติ → ตัด 500 ต้องไม่ลดยอด
    vals = ','.join(f"({i},{doc},{it},{q},{b},{b},{pr})" for i, doc, it, q, b, pr in rows)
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
    # เบิกเข้า Acyclovir 999 เมื่อ 100 วันก่อน — บัญชีสะสมนับทุกใบไม่ว่าเก่าแค่ไหน: 654 + 999 − 799 = 854
    s.append(f"INSERT INTO stock_draw (stock_draw_id, department_id, stock_draw_date, draw_cancel) VALUES (40,1,{d(100)},'N');")
    s.append("INSERT INTO stock_draw_item (stock_draw_item_id, stock_draw_id, item_id, draw_qty, stock_subdraw_list_id) "
             "VALUES (3,40,1,999,NULL);")
    # คลัง 3 - ใบตัดจ่ายด้วยมือ (เทียบ export HOSxP 27 พ.ย. 2569):
    #   doc 5 = เหตุผล 3 (จ่ายให้กับผู้ป่วย) 30 วันก่อน: Acyclovir ตัด 30 -> ลดยอดและนับเป็นยอดใช้
    #   doc 6 = เหตุผล 4 (ปรับยอด/คืนยา) วันเดียวกัน: Ceftriaxone ตัด 100 -> ลดยอดแต่ไม่นับเป็นยอดใช้
    #   วันเดียวกับใบ: จ่ายผู้ป่วย 20 + เบิกเข้า 50 · ลำดับเวลาไม่มีผลกับบัญชีสะสม
    #   หลังจากนั้นจ่ายอีก 10 -> Acyclovir คงเหลือ 230 + 50 - 30 - 20 - 10 = 220 · ยอดใช้ 20 + 10 + 30 = 60
    s.append(f"INSERT INTO stock_manual_head VALUES (5,3,{d(30)},'Y',3),(6,3,{d(30)},'Y',4);")
    s.append("INSERT INTO stock_manual_item VALUES (50,5,1,30,230,200,1.6),(60,6,2,100,300,200,3.0);")
    s.append(f"INSERT INTO stock_opitemrece VALUES (13,3,1,20,{d(30)}),(14,3,1,10,{d(5)});")
    s.append(f"INSERT INTO stock_draw (stock_draw_id, department_id, stock_draw_date, draw_cancel) VALUES (50,3,{d(30)},'N');")
    s.append("INSERT INTO stock_draw_item (stock_draw_item_id, stock_draw_id, item_id, draw_qty, stock_subdraw_list_id) "
             "VALUES (5,50,1,50,NULL);")
    # Tramadol (10) ห้องจ่ายยา: ยอดยกมา 500 + เบิกเข้า 200 + รับเข้าอื่น 25 − จ่าย 100 (แถวที่ยังไม่ตัดสต็อก 7 ไม่นับ)
    #   − ใบปรับยอด (เหตุผล 4) 20 − ใบของหน่วยงานออกหน่วย (47) 50 = 555 · ยอดรับ 725 · ยอดใช้ 100 + 50 = 150
    s.append(f"INSERT INTO stock_draw (stock_draw_id, department_id, stock_draw_date, draw_cancel) VALUES (60,1,{d(40)},'N');")
    s.append("INSERT INTO stock_draw_item (stock_draw_item_id, stock_draw_id, item_id, draw_qty, stock_subdraw_list_id) "
             "VALUES (6,60,10,200,NULL);")
    s.append(f"INSERT INTO stock_dep_donation VALUES (1,{d(12)},1),(2,{d(12)},2);")
    s.append("INSERT INTO stock_dep_donation_list VALUES (1,1,10,25),(2,2,10,999);")      # 999 = คลังอื่น ต้องไม่นับ
    s.append(f"INSERT INTO stock_opitemrece VALUES (15,1,10,100,{d(8)},'Y'),(16,1,10,7,{d(8)},'N');")
    s.append(f"INSERT INTO stock_manual_head VALUES (7,1,{d(6)},'Y',4),(8,47,{d(4)},'Y',NULL);")
    s.append("INSERT INTO stock_manual_item VALUES (70,7,10,20,0,0,2.0),(80,8,10,50,0,0,2.0);")
    return '\n'.join(s)
