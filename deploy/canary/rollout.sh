#!/usr/bin/env bash
# Canary rollout cho Vita ERP (Frappe bench) từ MONOREPO. Mặc định chạy thử (dry-run): không đổi gì trên server.
# Chạy thật chỉ khi đặt CONFIRM_CUTOVER=yes. Mọi tham số lấy từ biến môi trường, không có giá trị cứng.
#
# Bố cục server và cách cài app từ thư mục con: xem đầu deploy/canary/lib.sh (symlink apps/vita_erp ->
# $REPO_DIR/backend/apps/vita_erp + pip install -e + apps.txt).
#
# Thứ tự: preflight -> sao lưu (bắt buộc) -> ghi ref bản trước -> fetch/ff-only ở REPO_DIR -> liên kết app
#         -> build Vue SPA -> bench build -> migrate -> tăng dần % canary (nginx + vita_canary_percent).
#
# Biến bắt buộc:
#   DEPLOY_SSH     user@host hoặc alias SSH
#   DEPLOY_PATH    đường dẫn bench trên server (thư mục chứa apps/, sites/)
#   DEPLOY_SITE    tên site Frappe
#   GIT_REMOTE     URL Git remote của monorepo (đã push)
#   RELEASE_REF    nhánh/tag/commit cần triển khai
# Biến tuỳ chọn:
#   REPO_DIR       bản clone monorepo trên server, mặc định $DEPLOY_PATH/src/erp-vita (chưa có thì clone)
#   APP_SUBPATH    đường dẫn app trong monorepo, mặc định backend/apps/vita_erp
#   WEBAPP_BUILD   server (mặc định, build bằng scripts/build_webapp.py trên server) | skip (CI đã đặt artifact)
#   PYTHON_BIN     python dùng để build webapp, mặc định python3
#   ALLOW_LOW_RAM  yes để bỏ qua chặn RAM <= 4 GB và swap < 2 GB
#   NGINX_CONF_PATH  đường dẫn conf nginx trên server; chưa đặt thì bỏ qua bước nginx
#   NGINX_STABLE_UPSTREAM / NGINX_CANARY_UPSTREAM  mặc định 127.0.0.1:8000 / 127.0.0.1:8001
#   CANARY_STEPS   danh sách % lưu lượng, mặc định "5 25 100"
#   CANARY_SOAK_SECONDS  thời gian theo dõi mỗi bước, mặc định 120
#   HEALTH_URL     mặc định https://$DEPLOY_SITE/api/method/vita_erp.vita_core.frappe_api.health
#   CONFIRM_CUTOVER  phải bằng "yes" mới thực thi
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib.sh
. "$here/lib.sh"

for v in DEPLOY_SSH DEPLOY_PATH DEPLOY_SITE GIT_REMOTE RELEASE_REF; do
  require "$v"
done
# Kiểm đầu vào TRƯỚC mọi thao tác: DEPLOY_SSH (trong init_common), RELEASE_REF, GIT_REMOTE. Sai thì thoát mã 2.
validate_ssh_target
validate_git_arg RELEASE_REF "$RELEASE_REF"
validate_git_arg GIT_REMOTE "$GIT_REMOTE"
init_common

STEPS="${CANARY_STEPS:-5 25 100}"
SOAK="${CANARY_SOAK_SECONDS:-120}"
HEALTH_URL="${HEALTH_URL:-https://${DEPLOY_SITE}/api/method/vita_erp.vita_core.frappe_api.health}"
STAMP="$(date +%Y%m%d-%H%M%S)"
for pct in $STEPS; do
  printf '%s' "$pct" | grep -Eq '^[0-9]{1,3}$' && [ "$pct" -le 100 ] || die "CANARY_STEPS chứa giá trị không hợp lệ: '$pct'"
done

health_ok() {
  # Health cho khách chỉ trả {"status": "ok"|"degraded"} (Frappe bọc thêm trong "message"); chỉ "ok" mới tính là khoẻ.
  local body
  body="$(curl -fsS --max-time 10 "$HEALTH_URL")" || {
    echo "Health: không gọi được $HEALTH_URL" >&2
    return 1
  }
  if printf '%s' "$body" | grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"'; then
    return 0
  fi
  echo "Health: phản hồi không có status=ok (nhận được: ${body:0:200})" >&2
  return 1
}

echo "== Canary $STAMP | site=$DEPLOY_SITE ref=$RELEASE_REF repo=$REPO_DIR webapp=$WEBAPP_BUILD dry_run=$DRY =="

# 0. Preflight tài nguyên (đọc chỉ-đọc qua ssh). RAM <= 4 GB mà swap < 2 GB thì dừng trừ khi ALLOW_LOW_RAM=yes.
preflight || exit 1

# 1. Sao lưu DB trước mọi thay đổi (bắt buộc). Lỗi sao lưu thì dừng (set -e).
run_remote "cd '$DEPLOY_PATH' && bench --site '$DEPLOY_SITE' backup --with-files"

# 2. Lấy mã mới ở REPO_DIR (chỉ fast-forward, không ghi đè thay đổi cục bộ); chưa có repo thì clone.
# Ghi ref bản trước (.previous_release_ref, của REPO_DIR monorepo, KHÔNG phải của apps/vita_erp) theo quy tắc:
#  - có .rollout_in_progress (lần rollout trước chưa xong) và đã có ref thì GIỮ ref cũ, để rollback về bản chạy
#    tốt thật chứ không về bản dở dang;
#  - ngược lại chỉ ghi khi HEAD sẽ đổi sau fetch (hoặc file còn rỗng), nên chạy lại cùng ref không xoá ref cũ;
#  - lần đầu chưa có repo thì ref rỗng (rollback sẽ từ chối, đúng ý).
# Sau đó đặt .rollout_in_progress; chỉ xoá khi rollout hoàn tất (hoặc rollback xong).
# Dấu "--" chặn giá trị bị hiểu thành tuỳ chọn git; giá trị đã qua validate_git_arg.
run_remote "fresh=0; if [ ! -d '$REPO_DIR/.git' ]; then fresh=1; mkdir -p '$(dirname "$REPO_DIR")' && git clone -- '$GIT_REMOTE' '$REPO_DIR'; fi &&
cd '$REPO_DIR' && git fetch -- '$GIT_REMOTE' '$RELEASE_REF' &&
new=\$(git rev-parse FETCH_HEAD) && old=\$(git rev-parse HEAD 2>/dev/null || true) && if [ \"\$fresh\" = 1 ]; then old=''; fi &&
cd '$DEPLOY_PATH' && echo '$STAMP' > .last_backup_stamp &&
if [ -e .rollout_in_progress ] && [ -s .previous_release_ref ]; then echo 'Rollout trước chưa xong: giữ .previous_release_ref cũ'; elif [ ! -s .previous_release_ref ] || [ \"\$old\" != \"\$new\" ]; then printf '%s\\n' \"\$old\" > .previous_release_ref; fi &&
: > .rollout_in_progress &&
cd '$REPO_DIR' && git merge --ff-only FETCH_HEAD"

# 3. Liên kết app vào bench, build SPA, build asset bench, rồi migrate (DocType/custom field idempotent)
ensure_app_link
build_webapp
run_remote "cd '$DEPLOY_PATH' && bench build --app vita_erp"
run_remote "cd '$DEPLOY_PATH' && bench --site '$DEPLOY_SITE' migrate"

# 4. Tăng dần lưu lượng; mỗi bước phải khoẻ thì mới đi tiếp, ngược lại tự rollback
for pct in $STEPS; do
  echo "-- Bước canary ${pct}% --"
  render_nginx "$pct"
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

# Rollout xong và khoẻ: xoá dấu hiệu dở dang để lần sau ghi ref bản trước mới.
run_remote "cd '$DEPLOY_PATH' && rm -f .rollout_in_progress"
echo "== Hoàn tất canary $STAMP =="
[ "$DRY" -eq 1 ] && echo "Đây là dry-run. Đặt CONFIRM_CUTOVER=yes để chạy thật."
exit 0
