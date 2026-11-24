# Dashboard คลังยา (HOSxP, Real-Time)

เว็บแอปภายใน รพ. แสดงยอดคงเหลือ อัตราการใช้ และสถานะสต็อกของ **คลังย่อยห้องจ่ายยา** จาก HOSxP PostgreSQL (Slave .119, อ่านอย่างเดียว) แทน Excel `example.xlsx`
คำศัพท์และสูตรทั้งหมดอยู่ใน [CONTEXT.md](CONTEXT.md) · การตัดสินใจสำคัญ: [docs/adr](docs/adr)

| หน้า | ใช้ทำอะไร |
|---|---|
| ภาพรวม | การ์ดจำนวนรายการตามสถานะ (หมด/ต่ำกว่า Min/ใกล้ Min/เพียงพอ/เกิน Max/ไม่มีการใช้), มูลค่ารวม, รายการเร่งด่วน |
| วางแผนเบิก | ผลของ `sql/02` กรองตามสถานะ/ชนิด ค้นหาชื่อได้ · ปุ่มส่งออก Excel เฉพาะรายการที่ควรเบิกเพิ่ม |
| ยอดคงเหลือ | ผลของ `sql/01` แบบหน้าจอ HOSxP |

ข้อมูลถูกแคช 5 นาที — จะเปิดกี่จอก็ถาม HOSxP แค่ครั้งเดียวต่อรอบ · HOSxP ล่ม → แสดงข้อมูลล่าสุดพร้อมแถบเตือน

## รันบนเครื่องพัฒนา
```
python -m venv .venv && .venv\Scripts\pip install -r requirements-dev.txt
copy .env.example .env      # แก้ HOSXP_*, SECRET_KEY
.venv\Scripts\python manage.py check-sql        # ตรวจไฟล์ SQL (ไม่ต่อ DB)
.venv\Scripts\python manage.py check-hosxp      # ต้องได้ read_only = on และอ่านตารางครบ
.venv\Scripts\python serve.py                   # http://127.0.0.1:8090
```
โค้ดต้องรันบน **Python 3.11** (เวอร์ชันบน server) — เครื่อง dev อาจเป็นรุ่นใหม่กว่า

## UAT (ทดสอบหน้าตา/การใช้งานทุกครั้งที่แก้)
**URL: http://127.0.0.1:8100** — เฉพาะเครื่องผู้พัฒนา ผู้ใช้ `pharm1` / `s3cret!` (บัญชีทดสอบของ UAT นี้เท่านั้น)
```
.venv\Scripts\python uatun_uat.py     # เปิด PostgreSQL 15 ใน Docker (ข้อมูลทดสอบ 6 รายการ) + แอปจริงที่พอร์ต 8100
```
แก้โค้ด/เทมเพลต/CSS แล้วหยุด (Ctrl+C) และรันใหม่ · ข้อมูลเป็นข้อมูลสังเคราะห์ ไม่แตะ HOSxP จริง · ต้องเปิด Docker Desktop ก่อน
ลำดับก่อนส่งงานแต่ละครั้ง: `pytest` ผ่าน → เปิด UAT ตรวจด้วยตา (เดสก์ท็อป + หน้าจอ 390px) → จึง commit/deploy

## ทดสอบ
```
pytest                       # ไม่ต้องใช้ DB/Docker
pytest -m pgsql tests/sql    # กับ PostgreSQL 15 จริงใน Docker (SQL + แอปทั้งตัว)
```

## ตรวจ SQL ใน Navicat
ไฟล์ `sql/01`–`03` รันใน Navicat/DBeaver ได้ตรง ๆ แก้ค่าที่บล็อก `params` ด้านบนไฟล์ (ห้ามลบบรรทัด `-- params:begin/end`)
`sql/03_ตรวจเทียบกับ_export.sql` สรุปยอดรวมไว้เทียบกับ export ใหม่จากหน้าจอ HOSxP
สมมติฐาน [A1]–[A6] ในหัวไฟล์ SQL ต้องยืนยันกับข้อมูลจริงด้วย `docs/discovery/00_discovery_3.sql` (ยังรอผล)

ติดตั้งบน server: [SERVER-SETUP-ALMALINUX.md](SERVER-SETUP-ALMALINUX.md) · อัปเดต: [DEPLOYMENT.md](DEPLOYMENT.md)
