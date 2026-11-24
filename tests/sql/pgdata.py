"""ข้อมูลทดสอบสำหรับ PostgreSQL จริง (ใช้ร่วมกันระหว่าง test_sql_pg.py และ test_e2e_pg.py)"""


def d(days_ago):
    return f"(current_date - {days_ago})"


def build_data_sql():
    """รายการ (item_id): 1 Acyclovir เกิน Max · 2 Ceftriaxone ต่ำกว่า Min · 3 Para หมด · 4 Omeprazole เพียงพอ+ค้างเบิก
       5 ORS ใกล้ Min · 6 เซรุ่ม ไม่มีการใช้ · 7 ว่างเปล่า (ต้องไม่โผล่) · 8 Acyclovir ของคลัง 2 เท่านั้น"""
    s = []
    s.append("INSERT INTO stock_department VALUES (1,'ห้องจ่ายยา'),(2,'กลุ่มงานการพยาบาล');")
    s.append("INSERT INTO stock_item_type VALUES (1,'เวชภัณฑ์ยา'),(2,'วัสดุการแพทย์ทั่วไป');")
    s.append("""INSERT INTO stock_item VALUES
        (1,'Acyclovir 400 mg','tablet',1,1,NULL),
        (2,'Ceftriaxone 1G','vial',1,1,NULL),
        (3,'Para 500','tablet',1,100,'กล่อง'),
        (4,'Omeprazole 20mg','capsule',1,1,NULL),
        (5,'ORS','sachet',2,1,NULL),
        (6,'เซรุ่มงูเห่า','vial',1,1,NULL),
        (7,'รายการว่างเปล่า','tablet',1,1,NULL);""")
    # ใบจ่ายเข้าคลังย่อย: 10,11 = คลัง 1 · 12 = คลัง 1 แต่ยกเลิก · 20 = คลัง 2
    s.append(f"""INSERT INTO stock_draw (stock_draw_id, department_id, stock_draw_date, draw_cancel) VALUES
        (10,1,{d(60)},'N'),(11,1,{d(30)},'N'),(12,1,{d(20)},'Y'),(20,2,{d(30)},'N');""")
    # (draw_list_id, draw_id, item, qty, left, unitcost, expire, cancel)
    lots = [
        (1, 10, 1, 1000, 600, 1.6, None, 'N'),                 # Acyclovir lot A  คงเหลือ 600
        (2, 11, 1, 553, 254, 1.6, None, 'N'),                  # Acyclovir lot B  คงเหลือ 254  → รวม 854 · มูลค่า 1366.40
        (3, 12, 1, 999, 999, 1.6, None, 'N'),                  # อยู่ในใบจ่ายที่ยกเลิก → ต้องไม่นับ
        (4, 10, 1, 50, 50, 1.6, None, 'Y'),                    # ตัว lot ยกเลิกเอง → ต้องไม่นับ
        (5, 10, 2, 400, 172, 3.0, None, 'N'),                  # Ceftriaxone 172
        (6, 10, 3, 500, 0, 1.0, None, 'N'),                    # Para 500 หมดแล้ว (left=0 ไม่เข้า lots)
        (7, 10, 4, 1000, 400, 2.0, None, 'N'),                 # Omeprazole 400 ไม่มีวันหมดอายุ
        (8, 11, 4, 100, 100, 2.0, f"{d(-30)}", 'N'),           # Omeprazole อีก lot หมดอายุใน 30 วัน → รวมคงเหลือ 500
        (9, 10, 5, 300, 110, 0.5, None, 'N'),                  # ORS 110
        (10, 10, 6, 10, 9, 5000, None, 'N'),                   # เซรุ่ม 9 ไม่มีการใช้
        (11, 20, 1, 777, 777, 1.6, None, 'N'),                 # Acyclovir ของคลัง 2
        (12, 10, 7, 100, 0, 1.0, None, 'N'),                   # รายการว่างเปล่า left=0 และไม่มีการใช้
    ]
    vals = ','.join(f"({i},{dr},{it},NULL,{q},{l},{c},{e if e else 'NULL'},'{cx}')" for i, dr, it, q, l, c, e, cx in lots)
    s.append(f"INSERT INTO stock_draw_list (stock_draw_list_id, stock_draw_id, item_id_x, stock_draw_item_id, "
             f"stock_draw_qty, stock_draw_left_qty, stock_draw_unitcost, item_expire_date, draw_cancel) VALUES {vals};")
    # จ่ายผู้ป่วย (opitemrece): (id, dept, item, qty, วันที่ย้อนหลัง)
    use = [(1, 1, 1, 300, 10), (2, 1, 1, 399, 50), (3, 1, 1, 100, 100),          # Acyclovir 699 ในช่วง + 100 นอกช่วง
           (4, 1, 2, 998, 5),                                                    # Ceftriaxone 998
           (5, 1, 3, 250, 15),                                                   # Para 250
           (6, 1, 4, 600, 20),                                                   # Omeprazole 600
           (7, 1, 5, 300, 25),                                                   # ORS 300
           (8, 2, 1, 5000, 3),                                                   # คลัง 2
           (9, 1, 7, 100, 200)]                                                  # รายการว่างเปล่า ใช้นอกช่วงเท่านั้น
    vals = ','.join(f"({i},{dp},{it},{q},{d(ago)})" for i, dp, it, q, ago in use)
    s.append(f"INSERT INTO stock_opitemrece VALUES {vals};")
    # ใบเบิก: 100 = ค้าง (Omeprazole ขอ 500 จ่ายแล้ว 200 → ค้าง 300) · 101 = ปิดแล้ว · 102 = ยกเลิก · 103 = เก่าเกิน 90 วัน
    s.append(f"""INSERT INTO stock_subdraw VALUES
        (100,1,{d(10)},'N','N'),(101,1,{d(10)},'N','Y'),(102,1,{d(10)},'Y','N'),(103,1,{d(120)},'N','N');""")
    s.append("""INSERT INTO stock_subdraw_list VALUES
        (1000,100,4,500),(1001,101,4,999),(1002,102,4,999),(1003,103,4,999);""")
    # ใบจ่ายตามใบเบิก 100: จ่ายมาแล้ว 200 (ใบจ่ายที่ยกเลิกไม่นับ)
    s.append(f"INSERT INTO stock_draw (stock_draw_id, department_id, stock_draw_date, draw_cancel) VALUES "
             f"(30,1,{d(9)},'N'),(31,1,{d(9)},'Y');")
    s.append("INSERT INTO stock_draw_item (stock_draw_item_id, stock_draw_id, item_id, draw_qty, stock_subdraw_list_id) "
             "VALUES (1,30,4,200,1000),(2,31,4,150,1000);")
    return '\n'.join(s)
