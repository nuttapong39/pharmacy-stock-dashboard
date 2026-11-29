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
    stock_transfer_draw_id varchar
);

CREATE TABLE stock_draw_item (
    stock_draw_item_id     integer PRIMARY KEY,
    stock_draw_id          integer,
    item_id                integer,
    draw_qty               integer,
    stock_subdraw_list_id  integer
);

-- ใบตัดจ่ายด้วยมือ: item_qty ลดยอดคงเหลือทุกเหตุผล (ADR 0005) · unit_price = ราคาต่อหน่วย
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
    request_date        date,
    sp_status           char(1) DEFAULT 'Y'   -- 'Y' = ตัดสต็อกแล้ว (HOSxP นับเฉพาะ Y)
);

-- รับเข้าอื่นของคลังย่อย (บริจาค/รับคืน) — ส่วนหนึ่งของยอดรับ (ADR 0005)
CREATE TABLE stock_dep_donation (
    stock_dep_donation_id   integer PRIMARY KEY,
    stock_dep_donation_date date,
    department_id           integer
);

CREATE TABLE stock_dep_donation_list (
    stock_dep_donation_list_id integer PRIMARY KEY,
    stock_dep_donation_id      integer,
    item_id                    integer,
    qty                        integer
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

-- บัญชีผู้ใช้ HOSxP (ใช้ทดสอบ login) — คอลัมน์ตามที่ IPD Overview ใช้อยู่จริง
CREATE TABLE officer (
    officer_id                 integer PRIMARY KEY,
    officer_login_name         varchar,
    officer_name               varchar,
    officer_login_password     varchar,
    officer_login_password_md5 varchar,
    officer_active             char(1)
);
