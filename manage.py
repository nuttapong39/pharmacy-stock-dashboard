"""คำสั่งดูแลระบบ

  python manage.py check-sql           ตรวจไฟล์ sql/ (marker, พารามิเตอร์, SELECT ล้วน) — ไม่ต่อ DB
  python manage.py check-hosxp         ต่อ HOSxP: ต้องเป็น read_only = on และอ่านตารางที่ใช้ได้ครบ
  python manage.py run <ตัวอักษรต้นชื่อไฟล์ sql> [จำนวนแถว]   รัน SQL แล้วพิมพ์ผล (เช่น: run 03)
"""
import sys

import config
import sqlfiles
from hosxp import Hosxp, HosxpError, assert_select_only

# ตารางที่แอปอ่าน — ใช้ตรวจสิทธิ์ของ role dash_ro (ชื่อตายตัว ไม่ได้มาจากผู้ใช้)
TABLES = ('officer', 'stock_department', 'stock_item', 'stock_item_type', 'stock_item_unit',
          'stock_draw', 'stock_draw_item', 'stock_manual_head', 'stock_manual_item', 'stock_opitemrece',
          'stock_subdraw', 'stock_subdraw_list')


def cmd_check_sql():
    queries = sqlfiles.load_dir(config.SQL_DIR)
    for name, q in queries.items():
        assert_select_only(q.text)
        print(f'OK  {name}  พารามิเตอร์: {", ".join(q.param_names)}')
    return 0


def cmd_check_hosxp():
    settings = config.load()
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
    rows = db.fetch(q.text, q.bind(settings.sql_params()))
    print(f'{q.name}: {len(rows)} แถว')
    for r in rows[:int(limit)]:
        print(dict(r))
    db.close()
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
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
