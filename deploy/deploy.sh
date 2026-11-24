#!/usr/bin/env bash
# อัปเดต Dashboard คลังยา บน dashboard-srv (AlmaLinux 9 · nginx → waitress · Python 3.11)
#   cd /var/www/stock-dash && sudo -u stockdash ./deploy/deploy.sh v1.0.1        # ขึ้นรุ่นตาม tag (แนะนำ)
#   sudo -u stockdash ./deploy/deploy.sh main                                    # ตาม branch
# ลำดับ: ตรวจความพร้อม → git fetch → ทดสอบ SQL/ไวยากรณ์ของรุ่นใหม่ → merge --ff-only → pip (เมื่อ requirements เปลี่ยน)
#        → restart → smoke test ; พังหลังเริ่มแตะโค้ด: ย้อนโค้ดกลับรุ่นเดิมแล้ว restart เอง
# ไม่แตะ HOSxP (อ่านอย่างเดียว) · ไม่แตะ .env และ data/ ที่อยู่นอก git
set -Eeuo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd); PY="$ROOT/.venv/bin/python"; PIP="$ROOT/.venv/bin/pip"; UNIT="stock-dashboard"

ref="${1:-}"; [ -n "$ref" ] || { echo "usage: deploy/deploy.sh <tag|branch>" >&2; exit 2; }
step() { printf '\n\033[1;34m==> %s\033[0m\n' "$1"; }
fail() { printf '\n\033[1;31m✗ %s\033[0m\n' "$1" >&2; exit 1; }

[ -f .env ] || fail "ไม่พบ .env — ยังไม่ได้ติดตั้ง (ดู SERVER-SETUP-ALMALINUX.md)"
[ "$(stat -c %a .env)" = "600" ] || fail ".env ต้องมีสิทธิ์ 600"
[ -x "$PY" ] || fail "ไม่พบ $PY"
[ -z "$(git status --porcelain --untracked-files=no)" ] || fail "ไฟล์ที่ git ติดตามถูกแก้บนเซิร์ฟเวอร์ — แก้ที่เครื่องพัฒนาแทน"

step "ดึงโค้ด"
before=$(git rev-parse HEAD)
git fetch --quiet --tags origin
target=$(git rev-parse --verify --quiet "refs/tags/$ref^{commit}" || git rev-parse --verify --quiet "refs/remotes/origin/$ref^{commit}" || true)
[ -n "$target" ] || fail "ไม่พบ tag/branch '$ref' บน origin"
[ "$before" != "$target" ] || { echo "เป็นรุ่นนี้อยู่แล้ว"; exit 0; }
git merge-base --is-ancestor "$before" "$target" || fail "ไม่ใช่การเดินหน้า (ff-only) — ถ้าตั้งใจย้อนรุ่น ให้ทำด้วยมือ"

rollback() {
    printf '\n\033[1;31m✗ ล้มเหลว — ย้อนกลับรุ่นเดิม\033[0m\n' >&2
    git reset --hard "$before" >/dev/null
    "$PIP" install -q -r requirements.txt || true
    sudo systemctl restart "$UNIT" || true
}
trap rollback ERR

step "merge --ff-only"
git merge --ff-only "$target" >/dev/null
step "ตรวจไฟล์ SQL + ไวยากรณ์ Python ของรุ่นใหม่"
"$PY" manage.py check-sql
"$PY" -m compileall -q app.py auth.py cache.py config.py data.py export.py hosxp.py sqlfiles.py serve.py manage.py
if ! git diff --quiet "$before" "$target" -- requirements.txt; then
    step "requirements เปลี่ยน → pip install"
    "$PIP" install -q -r requirements.txt
fi
step "restart"
sudo systemctl restart "$UNIT"
sleep 3
systemctl is-active --quiet "$UNIT" || false
step "smoke test"
./deploy/smoke_after_deploy.sh
trap - ERR
printf '\n\033[1;32m✓ deploy %s สำเร็จ\033[0m\n' "$(git rev-parse --short HEAD)"
