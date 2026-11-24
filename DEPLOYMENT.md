# อัปเดต Dashboard คลังยา บนเครื่องจริง

ติดตั้งครั้งแรกดู [SERVER-SETUP-ALMALINUX.md](SERVER-SETUP-ALMALINUX.md) · ระบบนี้ **ไม่เขียน HOSxP เลย** ทุกคำสั่งในเอกสารนี้ใช้ SELECT อย่างเดียวหรือไม่แตะ HOSxP

## อัปเดตด้วยคำสั่งเดียว
ที่เครื่องพัฒนา ติด tag แล้ว push:
```bash
git tag v1.0.1 && git push origin main v1.0.1
```
ที่ dashboard-srv:
```bash
cd /var/www/stock-dash
sudo -u stockdash ./deploy/deploy.sh v1.0.1
```
`deploy.sh` ทำตามลำดับและหยุดที่ขั้นแรกที่พัง: ตรวจ `.env` (สิทธิ์ 600) และว่า git ไม่มีไฟล์ถูกแก้ → `git fetch` → เดินหน้าแบบ `--ff-only` → `manage.py check-sql` + คอมไพล์ Python → `pip install` (เมื่อ `requirements.txt` เปลี่ยน) → `systemctl restart` → `smoke_after_deploy.sh`
ถ้าพังหลังเริ่มแตะโค้ด: ย้อนโค้ดและ dependency กลับรุ่นเดิมแล้ว restart ให้เอง

การ restart ทำให้หน้าเว็บหยุดไม่กี่วินาที (ผู้ใช้ที่ login อยู่ยังอยู่ต่อ เพราะ session เป็น cookie) และแคชข้อมูลถูกล้าง รอบแรกจะถาม HOSxP ใหม่

## เมื่อแก้ไฟล์ SQL
1. แก้ใน `sql/` แล้วรันใน Navicat/DBeaver ตรวจกับข้อมูลจริง (ผลต้องออกภายใน ~2 วินาทีบน .119)
2. รัน `pytest` (ตรวจสัญญาชื่อคอลัมน์ ↔ หน้าเว็บ และชื่อคอลัมน์ไม่เกิน 63 ไบต์) และ `pytest -m pgsql tests/sql` (ต้องมี Docker)
3. ถ้าเปลี่ยนตรรกะที่ซ้ำกันใน 01/02/03 (ส่วน CTE เดียวกัน) ต้องแก้ครบทั้ง 3 ไฟล์
4. commit → tag → deploy ตามด้านบน

## ตรวจสถานะ
```bash
systemctl status stock-dashboard
journalctl -u stock-dashboard -n 50 --no-pager
sudo -u stockdash ./deploy/smoke_after_deploy.sh http://stock-dash.example.local
sudo -u stockdash .venv/bin/python manage.py check-hosxp
```

## ปัญหาที่พบบ่อย
| อาการ | สาเหตุที่น่าจะเป็น |
|---|---|
| หน้าเว็บขึ้น "ติดต่อ HOSxP ไม่ได้" | .119 ล่ม / `pg_hba.conf` / รหัส `dash_ro` เปลี่ยน — ดู `check-hosxp` |
| login ไม่ได้ทั้งที่รหัสถูก | officer ถูกระงับ (`officer_active` ไม่ใช่ `Y`) หรือถูกล็อกจากรหัสผิด 5 ครั้ง (รอ 15 นาที) |
| ข้อมูลช้า/ไม่ตรงกับ HOSxP | แคช 5 นาที + slave มี replication lag — ดู "ข้อมูล ณ" บนหน้าจอ |
| คอลัมน์ในตารางว่างทั้งที่ SQL มีค่า | ชื่อคอลัมน์ใน SQL ถูกแก้/ยาวเกิน 63 ไบต์ — รัน `pytest tests/test_sql_contract.py` |
