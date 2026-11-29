"""คำสั่งดูแลระบบ

  python manage.py check-sql           ตรวจไฟล์ sql/ (marker, พารามิเตอร์, SELECT ล้วน) — ไม่ต่อ DB
  python manage.py check-hosxp         ต่อ HOSxP: ต้องเป็น read_only = on และอ่านตารางที่ใช้ได้ครบ
  python manage.py run <ตัวอักษรต้นชื่อไฟล์ sql> [จำนวนแถว]   รัน SQL แล้วพิมพ์ผล (เช่น: run 03)
  python manage.py compare-export <ไฟล์ .xls/.xlsx>   เทียบยอดคงเหลือกับไฟล์ export คลังย่อยของ HOSxP
  python manage.py set-opening <ไฟล์ .xls/.xlsx> [login]   ตั้งยอดยกมาจากไฟล์ export (export แล้วรันทันที) (ADR 0005)
"""
import sys
from pathlib import Path

import appdb
import compare_export
import config
import data as data_mod
import opening
import sqlfiles
from hosxp import Hosxp, HosxpError, assert_select_only

# ตารางที่แอปอ่าน — ใช้ตรวจสิทธิ์ของ role dash_ro (ชื่อตายตัว ไม่ได้มาจากผู้ใช้)
TABLES = ('officer', 'stock_department', 'stock_item', 'stock_item_type', 'stock_item_unit',
          'stock_draw', 'stock_draw_item', 'stock_manual_head', 'stock_manual_item', 'stock_opitemrece',
          'stock_subdraw', 'stock_subdraw_list', 'stock_dep_donation', 'stock_dep_donation_list')


def cmd_check_sql():
    queries = sqlfiles.load_dir(config.SQL_DIR)
    for name, q in queries.items():
        assert_select_only(q.text)
        print(f'OK  {name}  พารามิเตอร์: {", ".join(q.param_names)}')
    return 0


def _probe(settings):
    """ต่อ DB ครั้งเดียว (ไม่ผ่าน pool ที่ลองซ้ำเรื่อย ๆ) เพื่อบอกสาเหตุให้ชัด — ไม่แสดงรหัสผ่าน"""
    import psycopg
    pw = settings.hosxp_password
    odd = [c for c in ('#', '$', '"', "'", chr(92), ' ') if c in pw]
    print(f'เป้าหมาย      : {settings.hosxp_username}@{settings.hosxp_host}:{settings.hosxp_port}/{settings.hosxp_database}')
    print(f'รหัสผ่านใน .env: ยาว {len(pw)} ตัวอักษร'
          + (f' - มีอักขระพิเศษ {odd!r} (ถ้าเป็น # หรือ $ ให้ครอบรหัสผ่านด้วยเครื่องหมายคำพูดเดี่ยวใน .env)' if odd else ''))
    if pw != pw.strip():
        print('คำเตือน: รหัสผ่านมีช่องว่างหน้า/หลัง')
    try:
        psycopg.connect(**settings.hosxp_conninfo()).close()
        return True
    except psycopg.OperationalError as exc:
        msg = str(exc).strip().splitlines()[-1]
        print(f'ต่อ HOSxP ไม่ได้: {msg}')
        if 'password authentication failed' in msg:
            print('  → host/พอร์ตถึงแล้ว (pg_hba ผ่าน) แต่ชื่อผู้ใช้หรือรหัสผ่านไม่ตรง — ตรวจว่า role มีอยู่จริงบน .119 '
                  'และรหัสผ่านตรงกับตอน CREATE ROLE')
        elif 'no pg_hba.conf entry' in msg:
            print('  → pg_hba.conf ของ .119 ยังไม่อนุญาต IP ของเซิร์ฟเวอร์นี้ ให้ DBA เพิ่ม')
        elif 'does not exist' in msg:
            print('  → ไม่มีฐานข้อมูล/role ชื่อนี้ ตรวจ HOSXP_DATABASE และ HOSXP_USERNAME')
        return False


def cmd_check_hosxp():
    settings = config.load()
    if not _probe(settings):
        return 2
    db = Hosxp(settings)
    bad = 0
    try:
        st = db.status()
    except HosxpError as exc:
        print(f'ต่อ HOSxP ไม่ได้: {exc}')
        return 2
    print(f'เวอร์ชัน     : {st["version"]}')
    print(f'ผู้ใช้ DB     : {st["db_user"]}   (ควรเป็น role อ่านอย่างเดียว เช่น dash_ro)')
    print(f'read_only    : {st["read_only"]}   (ต้องเป็น on)')
    print(f'เป็น replica  : {st["is_replica"]}   (ควรเป็น True = Slave .119)')
    if st['read_only'] != 'on':
        print('ผิดพลาด: session ไม่ได้เป็น read-only'); bad += 1
    for t in TABLES:
        try:
            db.fetch(f'SELECT 1 FROM {t} LIMIT 1')
            print(f'OK    อ่านตาราง {t}')
        except HosxpError as exc:
            print(f'FAIL  อ่านตาราง {t}: {exc}'); bad += 1
    db.close()
    return 1 if bad else 0


def cmd_run(prefix, limit='5'):
    settings = config.load()
    queries = sqlfiles.load_dir(config.SQL_DIR)
    matches = [q for n, q in queries.items() if n.startswith(prefix)]
    if len(matches) != 1:
        print(f'ต้องตรงกับไฟล์เดียว พบ {len(matches)} ไฟล์ สำหรับ "{prefix}"'); return 2
    q = matches[0]
    db = Hosxp(settings)
    rows = db.fetch(q.text, q.bind(data_mod.query_params(settings)))
    print(f'{q.name}: {len(rows)} แถว')
    for r in rows[:int(limit)]:
        print(dict(r))
    db.close()
    return 0


def cmd_compare_export(path):
    """export ห้องยา (ไฟล์) vs sql/01 ตอนนี้ — export แล้วรันทันที ยิ่งห่างกันนาน ยอดยิ่งต่างเพราะมีการจ่ายระหว่างนั้น"""
    file = Path(path)
    try:
        rows = compare_export.read_export(file.read_bytes(), file.name)
    except (OSError, compare_export.ExportError) as exc:
        print(f'อ่านไฟล์ไม่ได้: {exc}'); return 2
    settings = config.load()
    query = sqlfiles.load_dir(config.SQL_DIR)[data_mod.STOCK_QUERY]
    db = Hosxp(settings)
    try:
        stock = db.fetch(query.text, query.bind(data_mod.query_params(settings)))
    except HosxpError as exc:
        print(f'ติดต่อ HOSxP ไม่ได้: {exc}'); return 2
    finally:
        db.close()
    report = compare_export.compare(rows, stock)
    print(compare_export.text_report(report))
    return 0 if report.passed else 1


def cmd_set_opening(path, login='manage.py'):
    """ยอดยกมา = ยอดรับในไฟล์ export − เบิกเข้า − รับเข้าอื่น ณ ตอนนี้ (ADR 0005)"""
    file = Path(path)
    try:
        rows = compare_export.read_export(file.read_bytes(), file.name)
    except (OSError, compare_export.ExportError) as exc:
        print(f'อ่านไฟล์ไม่ได้: {exc}'); return 2
    settings = config.load()
    if settings.department_id is None:
        print('DEPARTMENT_ID ว่าง (ทุกคลังย่อย) — ไฟล์ export เป็นของคลังเดียว ตั้ง DEPARTMENT_ID ก่อน'); return 2
    query = sqlfiles.load_dir(config.SQL_DIR)[opening.RECEIPT_QUERY]
    db = Hosxp(settings)
    try:
        receipts = db.fetch(query.text, query.bind({'department_id': settings.department_id}))
    except HosxpError as exc:
        print(f'ติดต่อ HOSxP ไม่ได้: {exc}'); return 2
    finally:
        db.close()
    try:
        cal = opening.calibrate(rows, receipts)
    except opening.OpeningError as exc:
        print(exc); return 2
    appdb.init(settings.app_db_path)
    opening.save(settings.app_db_path, settings.department_id, cal, file.name, login)
    print('\n'.join(opening.summary(cal)))
    print('แอปที่รันอยู่จะเห็นยอดใหม่เมื่อแคชหมดอายุ (CACHE_SECONDS) หรือ restart')
    return 0


def main(argv):
    if len(argv) < 2:
        print(__doc__); return 2
    cmd = argv[1]
    if cmd == 'check-sql':
        return cmd_check_sql()
    if cmd == 'check-hosxp':
        return cmd_check_hosxp()
    if cmd == 'run' and len(argv) >= 3:
        return cmd_run(*argv[2:4])
    if cmd == 'compare-export' and len(argv) == 3:
        return cmd_compare_export(argv[2])
    if cmd == 'set-opening' and len(argv) in (3, 4):
        return cmd_set_opening(*argv[2:4])
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
