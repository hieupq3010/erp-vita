#!/usr/bin/env bash
# Canary rollout cho Vita ERP (Frappe bench). Mặc định chạy thử (dry-run): không đổi gì trên server.
# Chạy thật chỉ khi đặt CONFIRM_CUTOVER=yes. Mọi tham số lấy từ biến môi trường, không có giá trị cứng.
#
# Biến bắt buộc:
#   DEPLOY_SSH     user@host hoặc alias SSH
#   DEPLOY_PATH    đường dẫn bench trên server (thư mục chứa apps/, sites/)
#   DEPLOY_SITE    tên site Frappe
#   GIT_REMOTE     URL Git remote (đã push)
#   RELEASE_REF    nhánh/tag/commit cần triển khai
# Biến tuỳ chọn:
#   CANARY_STEPS   danh sách % lưu lượng, mặc định "5 25 100"
#   CANARY_SOAK_SECONDS  thời gian theo dõi mỗi bước, mặc định 120
#   HEALTH_URL     mặc định https://$DEPLOY_SITE/api/method/vita_erp.vita_core.frappe_api.health
#   CONFIRM_CUTOVER  phải bằng "yes" mới thực thi
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

require() {
  local name="$1"
  if [ -z "${!name:-}" ]; then
    echo "THIẾU biến $name. Dừng, chưa làm gì." >&2
    exit 2
  fi
}

for v in DEPLOY_SSH DEPLOY_PATH DEPLOY_SITE GIT_REMOTE RELEASE_REF; do
  require "$v"
done

case "$DEPLOY_PATH$DEPLOY_SITE$RELEASE_REF" in
  *[\;\&\|\$\`\ ]*) echo "Giá trị tham số chứa ký tự không an toàn." >&2; exit 2 ;;
esac

STEPS="${CANARY_STEPS:-5 25 100}"
SOAK="${CANARY_SOAK_SECONDS:-120}"
HEALTH_URL="${HEALTH_URL:-https://${DEPLOY_SITE}/api/method/vita_erp.vita_core.frappe_api.health}"
STAMP="$(date +%Y%m%d-%H%M%S)"
DRY=1
[ "${CONFIRM_CUTOVER:-}" = "yes" ] && DRY=0

run_remote() {
  if [ "$DRY" -eq 1 ]; then
    echo "[dry-run] ssh $DEPLOY_SSH: $*"
  else
    ssh -o BatchMode=yes "$DEPLOY_SSH" "$@"
  fi
}

health_ok() {
  curl -fsS --max-time 10 "$HEALTH_URL" | grep -q '"db": *true\|"db":true'
}

echo "== Canary $STAMP | site=$DEPLOY_SITE ref=$RELEASE_REF dry_run=$DRY =="

# 1. Sao lưu DB trước mọi thay đổi (bắt buộc). Lỗi sao lưu thì dừng.
run_remote "cd '$DEPLOY_PATH' && bench --site '$DEPLOY_SITE' backup --with-files"
run_remote "cd '$DEPLOY_PATH' && echo '$STAMP' > .last_backup_stamp && git -C apps/vita_erp rev-parse HEAD > .previous_release_ref"

# 2. Lấy mã mới (chỉ fast-forward, không ghi đè thay đổi cục bộ)
run_remote "cd '$DEPLOY_PATH/apps/vita_erp' && git fetch '$GIT_REMOTE' '$RELEASE_REF' && git merge --ff-only FETCH_HEAD"

# 3. Migrate: tạo DocType, custom field (after_migrate) idempotent
run_remote "cd '$DEPLOY_PATH' && bench --site '$DEPLOY_SITE' migrate"
run_remote "cd '$DEPLOY_PATH' && bench build --app vita_erp"

# 4. Tăng dần lưu lượng; mỗi bước phải khoẻ thì mới đi tiếp, ngược lại tự rollback
for pct in $STEPS; do
  echo "-- Bước canary ${pct}% --"
  run_remote "cd '$DEPLOY_PATH' && bench --site '$DEPLOY_SITE' set-config vita_canary_percent $pct && bench restart"
  if [ "$DRY" -eq 0 ]; then
    sleep "$SOAK"
    if ! health_ok; then
      echo "Health check hỏng ở ${pct}%. Tự rollback." >&2
      "$here/rollback.sh"
      exit 1
    fi
  fi
done

echo "== Hoàn tất canary $STAMP =="
[ "$DRY" -eq 1 ] && echo "Đây là dry-run. Đặt CONFIRM_CUTOVER=yes để chạy thật."
exit 0
