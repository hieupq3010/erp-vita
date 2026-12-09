#!/usr/bin/env bash
# Rollback Vita ERP về bản trước. Mặc định dry-run; chạy thật cần CONFIRM_CUTOVER=yes.
# Không xoá dữ liệu: chỉ đưa mã về commit trước và migrate lại. Khôi phục DB là bước thủ công có chủ đích
# (RESTORE_DB=yes), vì khôi phục sẽ mất giao dịch phát sinh sau bản sao lưu.
#
# Biến bắt buộc: DEPLOY_SSH, DEPLOY_PATH, DEPLOY_SITE
set -euo pipefail

for name in DEPLOY_SSH DEPLOY_PATH DEPLOY_SITE; do
  if [ -z "${!name:-}" ]; then
    echo "THIẾU biến $name. Dừng, chưa làm gì." >&2
    exit 2
  fi
done

case "$DEPLOY_PATH$DEPLOY_SITE" in
  *[\;\&\|\$\`\ ]*) echo "Giá trị tham số chứa ký tự không an toàn." >&2; exit 2 ;;
esac

DRY=1
[ "${CONFIRM_CUTOVER:-}" = "yes" ] && DRY=0

run_remote() {
  if [ "$DRY" -eq 1 ]; then
    echo "[dry-run] ssh $DEPLOY_SSH: $*"
  else
    ssh -o BatchMode=yes "$DEPLOY_SSH" "$@"
  fi
}

echo "== Rollback | site=$DEPLOY_SITE dry_run=$DRY =="

# 1. Đưa toàn bộ lưu lượng về bản cũ và đưa mã về commit đã ghi lúc rollout
run_remote "cd '$DEPLOY_PATH' && bench --site '$DEPLOY_SITE' set-config vita_canary_percent 0"
run_remote "cd '$DEPLOY_PATH' && test -s .previous_release_ref && git -C apps/vita_erp reset --hard \"\$(cat .previous_release_ref)\""
run_remote "cd '$DEPLOY_PATH' && bench --site '$DEPLOY_SITE' migrate && bench build --app vita_erp && bench restart"

# 2. Khôi phục DB chỉ khi người vận hành yêu cầu rõ
if [ "${RESTORE_DB:-}" = "yes" ]; then
  echo "RESTORE_DB=yes: khôi phục bản sao lưu mới nhất (mất dữ liệu phát sinh sau bản sao lưu)."
  run_remote "cd '$DEPLOY_PATH' && latest=\$(ls -t sites/'$DEPLOY_SITE'/private/backups/*-database.sql.gz | head -1) && bench --site '$DEPLOY_SITE' restore \"\$latest\""
else
  echo "Giữ nguyên DB. Muốn khôi phục DB: đặt RESTORE_DB=yes."
fi

echo "== Rollback xong =="
exit 0
