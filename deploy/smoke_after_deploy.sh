#!/usr/bin/env bash
# ตรวจหลัง deploy:  deploy/smoke_after_deploy.sh [http://stock-dash.example.local]
# ตรวจ: process ตอบ, ไม่ login เข้าหน้าหลักไม่ได้, ไฟล์ลับถูกปฏิเสธ, HOSxP เป็น read_only
set -uo pipefail
cd "$(dirname "$0")/.."
URL="${1:-${STOCK_DASH_URL:-http://stock-dash.example.local}}"
fails=0
ok()   { printf '  \033[32m✓\033[0m %s\n' "$1"; }
bad()  { printf '  \033[31m✗\033[0m %s\n' "$1"; fails=$((fails+1)); }
code() { curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$@"; }

[ "$(code "$URL/healthz")" = "200" ] && ok "/healthz ตอบ 200" || bad "/healthz ไม่ตอบ 200"
c=$(code "$URL/"); [ "$c" = "302" ] && ok "หน้าหลักเมื่อไม่ login → 302 ไป /login" || bad "หน้าหลักเมื่อไม่ login ได้ $c (ควรเป็น 302)"
c=$(code "$URL/export/plan.xlsx"); [ "$c" = "302" ] && ok "export เมื่อไม่ login → 302" || bad "export เมื่อไม่ login ได้ $c"
for p in /.env /data/app.sqlite /sql/02_x.sql /app.py /deploy/deploy.sh; do
    c=$(code "$URL$p"); case "$c" in 403|404) ok "$p ถูกปฏิเสธ ($c)";; *) bad "$p ได้ $c (ต้องเป็น 403/404)";; esac
done
echo "--- ตรวจ HOSxP (read_only ต้องเป็น on) ---"
if [ -x .venv/bin/python ]; then
    .venv/bin/python manage.py check-hosxp || bad "check-hosxp ไม่ผ่าน"
else
    echo "  (ข้าม — ไม่พบ .venv)"
fi
[ "$fails" -eq 0 ] && echo "ผ่านทั้งหมด" || { echo "พบปัญหา $fails รายการ"; exit 1; }
