# อัปเดต Dashboard คลังยา บนเครื่องจริง

ติดตั้งครั้งแรกดู [SERVER-SETUP-ALMALINUX.md](SERVER-SETUP-ALMALINUX.md) · ระบบนี้ **ไม่เขียน HOSxP เลย** ทุกคำสั่งในเอกสารนี้ใช้ SELECT อย่างเดียวหรือไม่แตะ HOSxP

## อัปเดตแบบที่ใช้อยู่จริง (ยังไม่มี git remote): tar + scp
เซิร์ฟเวอร์ `ck-asset-registry` ติดตั้งจากไฟล์ tar ไม่ใช่ `git clone` จึงอัปเดตด้วยวิธีนี้ (`.env` และ `.venv` ไม่ถูกแตะ)

1. เครื่อง dev: commit ให้ล่าสุด (`git archive` ส่งเฉพาะที่ commit แล้ว) แล้ว
   ```powershell
   git archive --format=tar.gz -o $env:TEMP\stock-dash.tar.gz HEAD
   scp $env:TEMP\stock-dash.tar.gz <ผู้ใช้>@<IP เซิร์ฟเวอร์>:/tmp/
   ```
   `.gitattributes` บังคับไฟล์เป็น LF แล้ว (ถ้าเจอ `$'\r'` ตอนรัน .sh แปลว่าไฟล์เป็น CRLF — สร้าง archive ด้วย `git -c core.autocrlf=false archive ...` หรือรัน `sudo sed -i 's/\r$//' deploy/*.sh`)
2. เซิร์ฟเวอร์:
   ```bash
   cd /var/www/stock-dash
   sudo tar -xzf /tmp/stock-dash.tar.gz -C /var/www/stock-dash
   sudo chown -R stockdash:stockdash /var/www/stock-dash
   sudo -u stockdash .venv/bin/pip install -r requirements.txt      # เมื่อ requirements.txt เปลี่ยน (เช่น เพิ่ม xlrd สำหรับหน้าเทียบยอด)
   sudo -u stockdash .venv/bin/python manage.py check-sql
   sudo systemctl restart stock-dashboard
   sudo -u stockdash bash deploy/smoke_after_deploy.sh http://stock-dash.example.local
   ```
   ถ้าแก้ไฟล์ใน `deploy/` (service/nginx) ต้อง `cp` ไปที่ `/etc/...` เอง แล้ว `daemon-reload` / `nginx -t && systemctl reload nginx` (nginx ใช้ร่วมกับระบบอื่น: reload เท่านั้น)
3. **ครั้งแรกของยอดคงเหลือแบบบัญชีสะสม (ADR 0005)** — ทำตามลำดับนี้ ไม่อย่างนั้นหน้า Dashboard จะติดต่อ HOSxP ไม่ได้:
   1. ก่อน deploy: DBA รัน `GRANT SELECT ON stock_dep_donation, stock_dep_donation_list TO dash_ro;` บน master (ดูท้าย `deploy/create_dash_ro.sql`)
      แล้วตรวจด้วย `sudo -u stockdash .venv/bin/python manage.py check-hosxp` (ต้องขึ้น OK ทั้ง 2 ตาราง)
   2. deploy ตามข้อ 2
   3. ตั้งยอดยกมาทันที: ห้องยา export หน้าคลังย่อยจาก HOSxP → หน้า "เทียบยอดกับ HOSxP" ติ๊ก "ตั้งยอดยกมาจากไฟล์นี้ก่อนเทียบ" แล้วอัปโหลด
      (หรือบนเซิร์ฟเวอร์: `sudo -u stockdash .venv/bin/python manage.py set-opening <ไฟล์> <login>`) — ก่อนตั้ง ยอดคงเหลือจะต่ำกว่า HOSxP เท่ายอดยกมา
4. SQL ที่ส่งไปฐาน WIN874 ต้องมีเฉพาะอักขระที่ cp874 รองรับ — `sqlfiles.py` เปลี่ยนอักขระที่ไม่รองรับในคอมเมนต์เป็น `?` และปฏิเสธถ้าอยู่ในตัว SQL (ข้อความผิดจะบอกไฟล์และบรรทัด)

## อัปเดตด้วยคำสั่งเดียว (ใช้ได้เมื่อมี git remote แล้ว)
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
