#!/usr/bin/env bash
# อัปเดต Dashboard บน dashboard-srv จากไฟล์ tar (ใช้เมื่อยังไม่มี git remote) — รันบนเซิร์ฟเวอร์ด้วย sudo
#
#   ที่เครื่อง dev:   git archive --format=tar.gz -o $env:TEMP\stock-dash.tar.gz HEAD
#                    scp $env:TEMP\stock-dash.tar.gz <ผู้ใช้>@<IP>:/tmp/ ; scp deploy\deploy-tar.sh <ผู้ใช้>@<IP>:/tmp/
#   ที่เซิร์ฟเวอร์:    sudo bash /tmp/deploy-tar.sh [/tmp/stock-dash.tar.gz]
#
# ทำตามลำดับและหยุดที่ขั้นแรกที่พัง: ตรวจ .env → สำรองโค้ดเดิม → แตกไฟล์ใหม่ (ไม่แตะ .env .venv data/) → ตัด CR →
# pip install (เฉพาะเมื่อ requirements.txt เปลี่ยน) → check-sql → restart → รอ /healthz → smoke test
# ถ้าหลังเริ่มแตะโค้ดแล้วพัง: คืนโค้ดเดิมจากไฟล์สำรองและ restart ให้เอง
# ไม่แตะ nginx (ใช้ร่วมกับระบบอื่น) และไม่เขียน HOSxP
set -uo pipefail

APP_DIR="${APP_DIR:-/var/www/stock-dash}"
APP_USER="${APP_USER:-stockdash}"
SERVICE="${SERVICE:-stock-dashboard}"
SITE_URL="${STOCK_DASH_URL:-http://stock-dash.example.local}"
LOCAL_URL="http://127.0.0.1:${PORT:-8090}"
ARCHIVE="${1:-/tmp/stock-dash.tar.gz}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/stock-dash}"
KEEP_BACKUPS=5

say()  { printf '\n\033[1m== %s\033[0m\n' "$1"; }
warn() { printf '  \033[33m! %s\033[0m\n' "$1"; }
die()  { printf '\033[31mหยุด: %s\033[0m\n' "$1" >&2; exit 1; }
as_app() { sudo -u "$APP_USER" "$@"; }

[ "$(id -u)" -eq 0 ] || die "ต้องรันด้วย sudo:  sudo bash $0"
[ -f "$ARCHIVE" ] || die "ไม่พบไฟล์ $ARCHIVE (ส่งด้วย scp ก่อน)"
listing="$(tar -tzf "$ARCHIVE" 2>/dev/null)" || die "$ARCHIVE เปิดไม่ได้ (ไฟล์ไม่สมบูรณ์?)"
# เก็บรายชื่อไว้ก่อนแล้วค่อยค้น — ห้ามต่อ tar | grep -q ตรง ๆ เพราะ grep ปิด pipe ก่อน tar อ่านจบ แล้ว pipefail นับเป็นล้มเหลว
grep -Eqx '(\./)?manage\.py' <<<"$listing" || die "$ARCHIVE ไม่ใช่ไฟล์ของโปรเจกต์นี้ (ไม่มี manage.py)"
[ -d "$APP_DIR" ] || die "ไม่พบโฟลเดอร์ $APP_DIR (ติดตั้งครั้งแรกดู SERVER-SETUP-ALMALINUX.md)"
[ -f "$APP_DIR/.env" ] || die "ไม่พบ $APP_DIR/.env"
[ -x "$APP_DIR/.venv/bin/python" ] || die "ไม่พบ $APP_DIR/.venv"

say "ตรวจ .env"
if grep -Eq '^ADMIN_LOGINS=[^[:space:]#]+' "$APP_DIR/.env"; then
    echo "  ADMIN_LOGINS ตั้งแล้ว"
else
    warn "ยังไม่ได้ตั้ง ADMIN_LOGINS ใน .env — จะไม่มีใครเข้าหน้า 'สิทธิ์ผู้ใช้' และแก้ค่ามาตรฐานได้ (เพิ่มแล้วรัน: sudo systemctl restart $SERVICE)"
fi

say "สำรองโค้ดเดิม"
mkdir -p "$BACKUP_DIR" && chmod 700 "$BACKUP_DIR"
backup="$BACKUP_DIR/code-$(date +%Y%m%d-%H%M%S).tar.gz"
tar -czf "$backup" -C "$APP_DIR" --exclude=.venv --exclude=__pycache__ . || die "สำรองไม่สำเร็จ"
chmod 600 "$backup"
echo "  $backup"
ls -1t "$BACKUP_DIR"/code-*.tar.gz 2>/dev/null | tail -n +$((KEEP_BACKUPS + 1)) | xargs -r rm -f

rollback() {
    say "คืนโค้ดเดิม"
    tar -xzf "$backup" -C "$APP_DIR" && chown -R "$APP_USER:$APP_USER" "$APP_DIR" \
        && systemctl restart "$SERVICE" && echo "  คืนโค้ดเดิมแล้ว (ใช้ไฟล์สำรอง $backup)" \
        || echo "  คืนไม่สำเร็จ — กู้เองจาก $backup" >&2
    exit 1
}

req_before="$(sha256sum "$APP_DIR/requirements.txt" 2>/dev/null | cut -d' ' -f1)"

say "แตกไฟล์ใหม่"
tar -xzf "$ARCHIVE" -C "$APP_DIR" || rollback
chown -R "$APP_USER:$APP_USER" "$APP_DIR"
# ไฟล์ที่ Linux อ่านไวยากรณ์เข้มงวด ต้องเป็น LF (กันกรณี archive มาจาก Windows)
find "$APP_DIR" -path "$APP_DIR/.venv" -prune -o -type f \( -name '*.sh' -o -name '*.service' -o -name '*.conf' \) -exec sed -i 's/\r$//' {} +
echo "  เรียบร้อย (.env, .venv, data/ ไม่ถูกแตะ)"

say "ไลบรารี"
req_after="$(sha256sum "$APP_DIR/requirements.txt" | cut -d' ' -f1)"
if [ "$req_before" != "$req_after" ]; then
    as_app "$APP_DIR/.venv/bin/pip" install -r "$APP_DIR/requirements.txt" || rollback
else
    echo "  requirements.txt ไม่เปลี่ยน ข้าม pip install"
fi

say "ตรวจไฟล์ SQL"
( cd "$APP_DIR" && as_app .venv/bin/python manage.py check-sql ) || rollback

say "เริ่มบริการใหม่"
systemctl restart "$SERVICE" || rollback
ok=0
for _ in $(seq 1 30); do
    if [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 "$LOCAL_URL/healthz")" = "200" ]; then ok=1; break; fi
    sleep 1
done
[ "$ok" -eq 1 ] || { journalctl -u "$SERVICE" -n 25 --no-pager; echo "บริการไม่ตอบ /healthz ภายใน 30 วินาที" >&2; rollback; }
echo "  /healthz ตอบ 200"

say "smoke test"
( cd "$APP_DIR" && as_app bash deploy/smoke_after_deploy.sh "$SITE_URL" ) || {
    warn "smoke test ไม่ผ่าน — ถ้าเซิร์ฟเวอร์เองหาชื่อ $SITE_URL ไม่เจอ (DNS) ผลจะล้มทั้งที่แอปปกติ ตรวจด้วย: curl -H 'Host: stock-dash.example.local' http://127.0.0.1/login"
    printf 'คืนโค้ดเดิมไหม? [y/N] '; read -r answer </dev/tty || answer=n
    [ "$answer" = "y" ] && rollback
}

say "เสร็จ"
echo "  เปิด $SITE_URL ตรวจหน้าใหม่ · ย้อนกลับ: sudo tar -xzf $backup -C $APP_DIR && sudo chown -R $APP_USER:$APP_USER $APP_DIR && sudo systemctl restart $SERVICE"
