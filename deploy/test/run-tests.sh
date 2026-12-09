#!/usr/bin/env bash
# Điểm vào duy nhất để dựng bench + chạy test tích hợp Frappe cho vita_erp. Dùng chung cho:
#   - CI (job frappe-integration gọi `setup` rồi `test`)
#   - docker compose cục bộ (deploy/test/docker-compose.frappe-test.yml gọi `all`)
# CHƯA kiểm chứng được trên máy phát triển này (không có bench/docker/java): chỉ chạy được ở CI hoặc máy có docker.
#
# Dùng: run-tests.sh [setup|test|all]   (mặc định all)
# Biến (đều có mặc định, mật khẩu chỉ là giá trị CI dùng một lần, không phải bí mật thật):
#   REPO_DIR (gốc monorepo), BENCH_DIR (~/frappe-bench), SITE (test_site), DB_HOST (127.0.0.1),
#   DB_ROOT_PASSWORD (ci_root_pw), ADMIN_PASSWORD (admin), REDIS_HOST (127.0.0.1),
#   ALLOW_ZERO_TESTS=yes để không fail khi chưa có test nào, TEST_LOG (đường dẫn log test).
set -euo pipefail

STAGE="${1:-all}"
REPO_DIR="${REPO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
APP_SRC="$REPO_DIR/backend/apps/vita_erp"
BENCH_DIR="${BENCH_DIR:-$HOME/frappe-bench}"
SITE="${SITE:-test_site}"
DB_HOST="${DB_HOST:-127.0.0.1}"
DB_ROOT_PASSWORD="${DB_ROOT_PASSWORD:-ci_root_pw}"
ADMIN_PASSWORD="${ADMIN_PASSWORD:-admin}"
REDIS_HOST="${REDIS_HOST:-127.0.0.1}"
TEST_LOG="${TEST_LOG:-$BENCH_DIR/vita-run-tests.log}"

[ -d "$APP_SRC" ] || { echo "Không thấy $APP_SRC" >&2; exit 2; }

setup() {
  # 1. Bench + frappe v15 (bỏ qua build asset ở bước init cho nhanh; vita_erp build riêng khi cần E2E)
  if [ ! -d "$BENCH_DIR/apps/frappe" ]; then
    mkdir -p "$(dirname "$BENCH_DIR")"
    (cd "$(dirname "$BENCH_DIR")" && bench init --skip-redis-config-generation --skip-assets \
      --frappe-branch version-15 "$(basename "$BENCH_DIR")")
  fi
  cd "$BENCH_DIR"
  bench set-config -g db_host "$DB_HOST"
  bench set-config -g redis_cache "redis://$REDIS_HOST:6379/0"
  bench set-config -g redis_queue "redis://$REDIS_HOST:6379/1"
  bench set-config -g redis_socketio "redis://$REDIS_HOST:6379/2"

  # 2. ERPNext v15
  [ -d apps/erpnext ] || bench get-app --branch version-15 erpnext

  # 3. vita_erp từ thư mục con monorepo: symlink + pip -e + apps.txt (bench get-app không nhận thư mục con).
  if [ -e apps/vita_erp ] && [ ! -L apps/vita_erp ]; then
    echo "apps/vita_erp là thư mục thật; xoá hoặc dùng BENCH_DIR mới." >&2
    exit 3
  fi
  ln -sfn "$APP_SRC" apps/vita_erp
  ./env/bin/pip install -q -e apps/vita_erp
  # apps.txt do bench tạo ra có thể thiếu xuống dòng cuối: thêm thẳng sẽ dính thành "erpnextvita_erp"
  [ -z "$(tail -c1 sites/apps.txt)" ] || echo >> sites/apps.txt
  grep -qx vita_erp sites/apps.txt || echo vita_erp >> sites/apps.txt

  # 4. Site thử nghiệm dùng một lần
  if [ ! -d "sites/$SITE" ]; then
    bench new-site "$SITE" --db-root-password "$DB_ROOT_PASSWORD" --admin-password "$ADMIN_PASSWORD" \
      --mariadb-user-host-login-scope='%' --install-app erpnext --install-app vita_erp
  else
    bench --site "$SITE" migrate
  fi
  bench --site "$SITE" set-config allow_tests true
}

run_tests() {
  cd "$BENCH_DIR"
  mkdir -p "$(dirname "$TEST_LOG")"
  # run-tests thoát khác 0 khi có test fail; tee giữ log để artifact CI và để đếm số test
  set +e
  bench --site "$SITE" run-tests --app vita_erp 2>&1 | tee "$TEST_LOG"
  local rc="${PIPESTATUS[0]}"
  set -e
  [ "$rc" -eq 0 ] || { echo "run-tests thất bại (exit $rc)" >&2; exit "$rc"; }
  local n
  n="$(grep -Eo '^Ran [0-9]+ tests?' "$TEST_LOG" | tail -1 | grep -Eo '[0-9]+' || echo 0)"
  echo "Số test đã chạy: $n"
  if [ "$n" -eq 0 ] && [ "${ALLOW_ZERO_TESTS:-}" != "yes" ]; then
    echo "LỖI: 0 test chạy. Cổng 5 không được xanh khi chưa có FrappeTestCase nào." >&2
    exit 4
  fi
}

case "$STAGE" in
  setup) setup ;;
  test) run_tests ;;
  all) setup && run_tests ;;
  *) echo "Dùng: $0 [setup|test|all]" >&2; exit 2 ;;
esac
