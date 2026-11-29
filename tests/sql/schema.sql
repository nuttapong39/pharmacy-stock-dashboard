-- schema ย่อของ HOSxP: เฉพาะตาราง/คอลัมน์ที่ไฟล์ sql/ ใช้ · ชนิดข้อมูลตามผลสำรวจจริง (00_discovery.sql ข้อ A)
-- ใช้ทดสอบ "กลไก" ของ SQL เท่านั้น ไม่ได้ยืนยันความหมายของข้อมูลจริง (สมมติฐาน A1–A6 ยังต้องตรวจกับ HOSxP)

CREATE TABLE stock_department (
    department_id   integer PRIMARY KEY,
    department_name varchar
);

CREATE TABLE stock_item_type (
    item_type      integer PRIMARY KEY,
    item_type_name varchar
);

CREATE TABLE stock_item (
    item_id           integer PRIMARY KEY,
    item_name         varchar,
    item_unit         varchar,
    item_type         integer,
    item_unit_qty     integer,
    item_package_name varchar,
    item_common_name  varchar
);

CREATE TABLE stock_draw (
    stock_draw_id          integer PRIMARY KEY,
    department_id          integer,
    stock_draw_date        date,
    draw_cancel            char(1),
    stock_subdraw_id       integer,
    stock_transfer_draw_id varchar,
    warehouse_id           integer DEFAULT 1      -- คลังหลักที่จ่ายใบนี้ (sql/06)
);

CREATE TABLE stock_draw_item (
    stock_draw_item_id     integer PRIMARY KEY,
    stock_draw_id          integer,
    item_id                integer,
    draw_qty               integer,
    stock_subdraw_list_id  integer
);

-- ยอดตั้งต้นของคลังย่อย: ใบ manual (ตัดจ่ายด้วยมือ) — difference_qty = ยอดหลังตัดจ่าย (ผลสำรวจรอบ 8–10)
CREATE TABLE stock_manual_head (
    stock_manual_id integer PRIMARY KEY,
    department_id   integer,
    draw_date       date,
    approve         char(1),
    stock_manual_reason_id integer      -- 3 = จ่ายให้กับผู้ป่วย (นับเป็นยอดใช้) · 4 = ปรับยอด/คืนยา (ไม่นับ)
);

CREATE TABLE stock_manual_item (
    stock_manual_item_id integer PRIMARY KEY,
    stock_manual_id      integer,
    item_id              integer,
    item_qty             numeric,
    remain_qty           numeric,
    difference_qty       numeric,
    unit_price           numeric
);

CREATE TABLE stock_opitemrece (
    stock_opitemrece_id integer PRIMARY KEY,
    department_id       integer,
    item_id             integer,
    qty                 numeric,
    request_date        date
);

CREATE TABLE stock_subdraw (
    stock_subdraw_id       integer PRIMARY KEY,
    department_id          integer,
    stock_subdraw_date     date,
    subdraw_cancel         char(1),
    stock_subdraw_complete char(1),
    stock_subdraw_suspend  char(1)
);

CREATE TABLE stock_subdraw_list (
    stock_subdraw_list_id integer PRIMARY KEY,
    stock_subdraw_id      integer,
    item_id               integer,
    stock_subdraw_qty     integer,
    stock_package_qty     numeric
);

-- ── ตารางของ database chk_inventory (ADR 0006) ──
-- lot ในคลังย่อย: ยอดคงเหลือ = ผลรวม left_qty · วันหมดอายุราย lot
CREATE TABLE stock_draw_stat (
    stock_draw_stat_id integer PRIMARY KEY,
    department_id      integer,
    item_id            integer,
    item_lotno         varchar,
    item_expire        date,
    left_qty           integer
);

-- lot ที่รับเข้าคลังย่อยตามใบเบิก: ต้นทุนต่อหน่วย → มูลค่า/ราคา
CREATE TABLE stock_draw_list (
    stock_draw_list_id  integer PRIMARY KEY,
    item_list_id        integer,
    stock_draw_id       integer,
    stock_draw_item_id  integer,
    stock_draw_qty      numeric,
    stock_draw_left_qty numeric,
    stock_draw_unitcost numeric,
    draw_cancel         char(1)
);

-- lot ในคลังหลัก
CREATE TABLE stock_item_list (
    item_list_id  integer PRIMARY KEY,
    item_id       integer,
    warehouse_id  integer,
    item_left_qty integer
);

CREATE TABLE stock_warehouse (
    warehouse_id   integer PRIMARY KEY,
    warehouse_name varchar
);

-- คำขอตัดสต็อก: HOSxP นับยอดใช้จากตารางนี้ (request_ok = 'Y')
CREATE TABLE stock_opitemrece_request (
    stock_opitemrece_request_id integer PRIMARY KEY,
    department_id    integer,
    item_id          integer,
    request_qty      numeric,
    request_ok       char(1),
    request_datetime timestamp
);

-- บัญชีผู้ใช้ HOSxP (ใช้ทดสอบ login) — คอลัมน์ตามที่ IPD Overview ใช้อยู่จริง
CREATE TABLE officer (
    officer_id                 integer PRIMARY KEY,
    officer_login_name         varchar,
    officer_name               varchar,
    officer_login_password     varchar,
    officer_login_password_md5 varchar,
    officer_active             char(1)
);
