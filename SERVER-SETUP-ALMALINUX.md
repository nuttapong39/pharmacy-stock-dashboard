# ติดตั้ง Dashboard คลังยา บน dashboard-srv (AlmaLinux 9)

ทำครั้งเดียวต่อเครื่อง ใช้รูปแบบเดียวกับ finger-scan-notify / ipd-overview: ชื่อเครื่องเฉพาะ (`stock-dash.example.local`), ผู้ใช้ระบบแยก, ความลับใน `.env`, HTTP ในวง VLAN ภายใน
อัปเดตครั้งต่อไป: [DEPLOYMENT.md](DEPLOYMENT.md) · เหตุผลการออกแบบ: [docs/adr](docs/adr)

> **กฎสูงสุด:** แอปส่งเฉพาะ `SELECT` ไปยัง HOSxP (ADR 0001) ขั้นตอนที่ 3 ผู้ดูแลฐานข้อมูลเป็นคนรันเอง ไม่มีขั้นตอนไหนเขียน HOSxP

**สถานะ:** ติดตั้งจริงแล้วเมื่อ 2026-11-24 บน `ck-asset-registry` (<server-ip>) — ชุดทดสอบ 102 ข้อ + 24 ข้อกับ PostgreSQL 15 จริงใน Docker ผ่าน และบนเซิร์ฟเวอร์ผ่าน `check-hosxp`, systemd (`stock-dashboard`), nginx (reload) และ `smoke_after_deploy.sh` ยกเว้น `deploy/deploy.sh` ที่ยังไม่เคยรันจริง (เซิร์ฟเวอร์ไม่ได้ติดตั้งจาก git — ดู [DEPLOYMENT.md](DEPLOYMENT.md))
ค่าของการติดตั้งนี้: ฐานข้อมูล `chk_hosxe` (เข้ารหัส **WIN874** — แอปตั้ง `client_encoding=UTF8` และ SQL ต้องไม่มีอักขระนอกชุด WIN874 เช่น `·` `→` `≤`) · ชื่อ `stock-dash.example.local` ผ่านระเบียน Host (A) ใน AD DNS ชี้ <server-ip>

## 0. สิ่งที่ต้องมี
| รายการ | ค่า |
|---|---|
| ระบบ | AlmaLinux 9, nginx (ใช้ร่วมกับระบบอื่น — `reload` เท่านั้น ห้าม restart) |
| Python | 3.11 จาก dnf (`sudo dnf install python3.11`) — ค่ามาตรฐาน 3.9 ใช้ไม่ได้ |
| เครื่องมือ | `git`, `curl` |
| เครือข่าย | dashboard-srv ต้องต่อ PostgreSQL Slave .119 พอร์ต 5432 ได้ |
| DNS | `stock-dash.example.local` ชี้มา dashboard-srv |

## 1. ผู้ใช้ระบบและโฟลเดอร์
```bash
sudo useradd --system --home-dir /var/www/stock-dash --shell /sbin/nologin stockdash
sudo mkdir -p /var/www/stock-dash && sudo chown stockdash:stockdash /var/www/stock-dash
# โปรเจกต์ยังไม่มี remote (git) → ส่งโค้ดจากเครื่อง dev ด้วย tar + scp (ดูหัวข้อ "ส่งโค้ดขึ้นเซิร์ฟเวอร์" ด้านล่าง)
# ถ้ามี remote แล้วใช้: sudo -u stockdash git clone <URL จริง> /var/www/stock-dash
cd /var/www/stock-dash
sudo tar -xzf /tmp/stock-dash.tar.gz -C /var/www/stock-dash && sudo chown -R stockdash:stockdash /var/www/stock-dash
sudo -u stockdash python3.11 -m venv .venv
sudo -u stockdash .venv/bin/pip install -r requirements.txt
sudo -u stockdash mkdir -p data
```

**ส่งโค้ดขึ้นเซิร์ฟเวอร์ (ทำบนเครื่อง dev ก่อนขั้นตอนข้างบน)** — PowerShell ในโฟลเดอร์โปรเจกต์:

```powershell
git archive --format=tar.gz -o $env:TEMP\stock-dash.tar.gz HEAD
scp $env:TEMP\stock-dash.tar.gz <ผู้ใช้>@<IP เซิร์ฟเวอร์>:/tmp/
```

`git archive` ส่งเฉพาะไฟล์ที่ commit แล้ว (ไม่มี `.env`, `.venv`, ข้อมูลทดสอบ) ต้อง commit ให้ล่าสุดก่อนส่ง

## 2. ไฟล์ .env (ความลับ — สิทธิ์ 600)
```bash
sudo -u stockdash cp .env.example .env && sudo chmod 600 .env && sudo -u stockdash nano .env
```
ต้องตั้ง: `HOSXP_HOST` (IP ของ .119), `HOSXP_DATABASE`, `HOSXP_USERNAME=dash_ro`, `HOSXP_PASSWORD`,
`SECRET_KEY` (`python3.11 -c "import secrets; print(secrets.token_hex(32))"`), **`TRUST_PROXY=true`** (หลัง nginx)
และ **`ADMIN_LOGINS`** = login ของ officer ที่เป็นผู้ดูแลระบบคนแรก (คั่นด้วย `,`) — จัดการสิทธิ์ผู้ใช้และแก้ค่ามาตรฐานการวางแผนเบิกได้ที่หน้า "สิทธิ์ผู้ใช้" / "ตั้งค่า" (ADR 0004)
**`HOSPITAL_NAME=โรงพยาบาลเชียงกลาง`** (แสดงคู่กับโลโก้) และ **`DATA_START_DATE=2026-10-16`** = วันที่ห้องจ่ายยาเริ่มบันทึกการจ่ายจริง (ไม่ตั้ง → ใช้เฉลี่ยต่ำกว่าจริงราว 2 เท่า เพราะมีแถวจ่ายเก่าปน · ไม่มีผลเมื่อเก่ากว่า 90 วัน)
ค่าเริ่มต้นของค่ามาตรฐาน (`PLAN_CYCLE_WEEKS=2`, `PLAN_RESERVE_WEEKS=1`, `PLAN_OVERSTOCK_WEEKS=13`) ปรับในหน้า "ตั้งค่า" ได้ — ค่าที่บันทึกเก็บใน `data/app.sqlite` (รวมไฟล์นี้ในการสำรองข้อมูล)

## 3. ขอ role อ่านอย่างเดียว (ผู้ดูแลฐานข้อมูลรัน — บน **master** ถ้า slave replicate role มาให้ หรือบน slave ตามนโยบายของ รพ.)
ใช้ไฟล์ `deploy/create_dash_ro.sql` (แทน `<รหัสผ่านใหม่>` และ `<ชื่อฐานข้อมูล>` แล้วรันขณะต่อกับฐานข้อมูล HOSxP นั้น) — รหัสผ่านใช้เฉพาะตัวอักษร ตัวเลข `-` `_` ยาว 20 ตัวขึ้นไป อย่าส่งทางแชท/ไลน์ ใส่ใน `.env` ที่เดียว
ถ้า `check-hosxp` ขึ้น `InsufficientPrivilege` ทุกตาราง แปลว่าส่วน `GRANT SELECT` ยังไม่ถึง (รันผิดฐานข้อมูล หรือยังไม่ replicate) — ตรวจด้วย `SELECT has_table_privilege('dash_ro','public.stock_item','SELECT')` ต้องได้ `t`
คำสั่งเดียวกันที่ใช้ในไฟล์ (สรุป):
```sql
CREATE ROLE dash_ro LOGIN PASSWORD '<ตั้งรหัสแข็งแรง>';
ALTER ROLE dash_ro SET default_transaction_read_only = on;
ALTER ROLE dash_ro SET statement_timeout = '10s';
GRANT CONNECT ON DATABASE <ชื่อฐานข้อมูล> TO dash_ro;
GRANT USAGE ON SCHEMA public TO dash_ro;
GRANT SELECT ON stock_department, stock_item, stock_item_type, stock_item_unit,
                stock_draw, stock_draw_item, stock_manual_head, stock_manual_item, stock_opitemrece,
                stock_subdraw, stock_subdraw_list TO dash_ro;
-- ตาราง officer: เฉพาะคอลัมน์ที่ใช้ตรวจ login (ไม่ให้อ่านคอลัมน์อื่นของบัญชีผู้ใช้)
GRANT SELECT (officer_login_name, officer_name, officer_login_password,
              officer_login_password_md5, officer_active) ON officer TO dash_ro;
```
และใน `pg_hba.conf` ของ .119 อนุญาตเฉพาะ IP ของ dashboard-srv สำหรับผู้ใช้ `dash_ro`
ตรวจ: `sudo -u stockdash .venv/bin/python manage.py check-hosxp` ต้องได้ `read_only: on`, `เป็น replica: True` และ `OK` ทุกตาราง

## 4. ตรวจ SQL กับข้อมูลจริงก่อนเปิดใช้
```bash
sudo -u stockdash .venv/bin/python manage.py check-sql
sudo -u stockdash .venv/bin/python manage.py run 03 10      # สรุปยอดรวม เทียบกับ export ใหม่จากหน้าจอ HOSxP
```
ยอดคงเหลือคำนวณจากใบ manual + เบิกเข้า − จ่ายผู้ป่วย (ดู `CONTEXT.md`) — ก่อนเชื่อถือตัวเลข ให้เทียบกับหน้าจอ HOSxP ของห้องจ่ายยา (ยาตัวอย่าง Acyclovir / Amoxicillin / Omeprazole)

## 5. systemd และ nginx
```bash
sudo cp deploy/stock-dashboard.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now stock-dashboard
sudo cp deploy/nginx-stock-dash.conf /etc/nginx/conf.d/stock-dash.conf
sudo nginx -t && sudo systemctl reload nginx            # reload เท่านั้น
sudo -u stockdash ./deploy/smoke_after_deploy.sh http://stock-dash.example.local
```
`deploy.sh` ใช้ `sudo systemctl restart stock-dashboard` — เพิ่มสิทธิ์ให้ `stockdash` ผ่าน sudoers เฉพาะคำสั่งนี้ (ดูตัวอย่าง `deploy/sudoers-scan-notify` ของ finger-scan-notify)

## 6. ก่อนเปิดให้เข้าจากภายนอก (Phase 2)
- **ห้ามเปิดพอร์ต PostgreSQL ออกภายนอก** เปิดได้เฉพาะแอปนี้
- ลำดับที่แนะนำ: VPN ของ รพ. → nginx + HTTPS (ตั้ง `SESSION_COOKIE_SECURE` เป็น True) → Cloudflare Tunnel
- **ต้องทบทวน ADR 0002 ก่อน:** เปลี่ยนจาก "ทุก officer เข้าได้" เป็นรายชื่อที่อนุญาต
- แจ้งเตือน Telegram/Teams เมื่อมีรายการ "หมด"/"ต่ำกว่า Min" ทำเป็นงานของ Phase 2
