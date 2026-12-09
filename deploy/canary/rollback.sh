#!/usr/bin/env bash
# Rollback Vita ERP về bản trước. Mặc định dry-run; chạy thật cần CONFIRM_CUTOVER=yes.
# Không xoá dữ liệu: chỉ đưa lưu lượng về bản ổn định, đưa mã của REPO_DIR (monorepo) về commit ghi lúc rollout,
# build lại và migrate lại. Khôi phục DB là bước thủ công có chủ đích (RESTORE_DB=yes), vì khôi phục sẽ mất
# giao dịch phát sinh sau bản sao lưu. Migrate không tự hạ schema: DocType mới thêm vẫn còn nhưng không dùng.
#
# Biến bắt buộc: DEPLOY_SSH, DEPLOY_PATH, DEPLOY_SITE
# Biến tuỳ chọn: REPO_DIR, APP_SUBPATH, WEBAPP_BUILD, PYTHON_BIN, NGINX_CONF_PATH (xem rollout.sh/lib.sh)
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
. "$here/lib.sh"

for name in DEPLOY_SSH DEPLOY_PATH DEPLOY_SITE; do
  require "$name"
done
init_common

echo "== Rollback | site=$DEPLOY_SITE repo=$REPO_DIR dry_run=$DRY =="

# 1. Đưa toàn bộ lưu lượng về bản cũ TRƯỚC (nginx 0% rồi vita_canary_percent=0), sau đó mới đụng tới mã
render_nginx 0
run_remote "cd '$DEPLOY_PATH' && bench --site '$DEPLOY_SITE' set-config vita_canary_percent 0"
run_remote "cd '$DEPLOY_PATH' && test -s .previous_release_ref && git -C '$REPO_DIR' reset --hard \"\$(cat .previous_release_ref)\""

# 2. Dựng lại bản cũ: liên kết app, SPA, asset, migrate, restart
ensure_app_link
build_webapp
run_remote "cd '$DEPLOY_PATH' && bench build --app vita_erp && bench --site '$DEPLOY_SITE' migrate && bench restart"

# 3. Khôi phục DB chỉ khi người vận hành yêu cầu rõ
if [ "${RESTORE_DB:-}" = "yes" ]; then
  echo "RESTORE_DB=yes: khôi phục bản sao lưu mới nhất (mất dữ liệu phát sinh sau bản sao lưu)."
  run_remote "cd '$DEPLOY_PATH' && latest=\$(ls -t sites/'$DEPLOY_SITE'/private/backups/*-database.sql.gz | head -1) && bench --site '$DEPLOY_SITE' restore \"\$latest\""
else
  echo "Giữ nguyên DB. Muốn khôi phục DB: đặt RESTORE_DB=yes."
fi

# Đã về bản trước: lần rollout dở dang (nếu có) coi như đã đóng.
run_remote "cd '$DEPLOY_PATH' && rm -f .rollout_in_progress"
echo "== Rollback xong =="
exit 0
