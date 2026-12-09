#!/usr/bin/env bash
# Hàm dùng chung cho rollout.sh và rollback.sh (được `source`, không chạy trực tiếp).
#
# Bố cục trên server (monorepo, app KHÔNG nằm ở gốc git):
#   $DEPLOY_PATH                         bench (apps/, sites/, env/)
#   $REPO_DIR                            bản clone monorepo, mặc định $DEPLOY_PATH/src/erp-vita (git root)
#   $REPO_DIR/$APP_SUBPATH               mã app Frappe, APP_SUBPATH = backend/apps/vita_erp
#   $DEPLOY_PATH/apps/vita_erp           SYMLINK -> $REPO_DIR/$APP_SUBPATH
#
# Vì sao dùng symlink thay vì `bench get-app <đường dẫn>`: `bench get-app` clone repo Git ở GỐC đường dẫn
# được đưa vào, nên không trỏ được vào thư mục con của monorepo. Symlink cho phép `git fetch` chạy đúng
# chỗ (REPO_DIR), còn bench vẫn thấy app ở apps/vita_erp. Sau khi tạo symlink cần: pip install -e (đăng ký
# gói Python), thêm tên app vào sites/apps.txt (bench đọc danh sách app từ đây), rồi `bench build` và migrate.

APP_SUBPATH="${APP_SUBPATH:-backend/apps/vita_erp}"

die() {
  echo "$*" >&2
  exit 2
}

require() {
  local name="$1"
  [ -n "${!name:-}" ] || die "THIẾU biến $name. Dừng, chưa làm gì."
}

# Chặn ký tự có thể phá câu lệnh từ xa. Mọi giá trị còn lại được đặt trong dấu nháy đơn khi gửi qua ssh.
reject_unsafe() {
  local label="$1" value="$2"
  case "$value" in
    *[\;\&\|\$\`\ \'\"\\\<\>\(\)]*) die "Giá trị $label chứa ký tự không an toàn." ;;
  esac
}

# Kiểm DEPLOY_SSH: chỉ user@host/alias. Không được bắt đầu bằng '-' (ssh sẽ hiểu là tuỳ chọn, ví dụ -oProxyCommand=...),
# không chứa khoảng trắng/xuống dòng. `[[ =~ ]]` neo cả chuỗi nên giá trị nhiều dòng không lọt qua.
validate_ssh_target() {
  local re='^[A-Za-z0-9._@:-]+$'
  [[ "$DEPLOY_SSH" =~ $re ]] || die "DEPLOY_SSH không hợp lệ (chỉ cho phép chữ, số, . _ @ : -)."
  case "$DEPLOY_SSH" in
    -*) die "DEPLOY_SSH không được bắt đầu bằng '-'." ;;
  esac
}

# Kiểm giá trị đưa vào lệnh git từ xa (RELEASE_REF, GIT_REMOTE): ký tự an toàn, không bắt đầu bằng '-', không xuống dòng.
validate_git_arg() {
  local label="$1" value="$2" re='^[A-Za-z0-9._/@:+-]+$'
  [[ "$value" =~ $re ]] || die "$label không hợp lệ (chỉ cho phép chữ, số, . _ / @ : + -)."
  case "$value" in
    -*) die "$label không được bắt đầu bằng '-'." ;;
  esac
}

init_common() {
  validate_ssh_target
  REPO_DIR="${REPO_DIR:-$DEPLOY_PATH/src/erp-vita}"
  PYTHON_BIN="${PYTHON_BIN:-python3}"
  WEBAPP_BUILD="${WEBAPP_BUILD:-server}"
  reject_unsafe DEPLOY_PATH "$DEPLOY_PATH"
  reject_unsafe DEPLOY_SITE "$DEPLOY_SITE"
  reject_unsafe REPO_DIR "$REPO_DIR"
  reject_unsafe APP_SUBPATH "$APP_SUBPATH"
  reject_unsafe PYTHON_BIN "$PYTHON_BIN"
  case "$WEBAPP_BUILD" in
    server | skip) ;;
    *) die "WEBAPP_BUILD phải là server hoặc skip (đang là '$WEBAPP_BUILD')." ;;
  esac
  DRY=1
  [ "${CONFIRM_CUTOVER:-}" = "yes" ] && DRY=0
  return 0
}

run_remote() {
  if [ "$DRY" -eq 1 ]; then
    echo "[dry-run] ssh $DEPLOY_SSH: $*"
  else
    ssh -o BatchMode=yes -- "$DEPLOY_SSH" "$@"
  fi
}

# Tạo/kiểm tra symlink apps/vita_erp -> repo con, cài gói editable, đăng ký trong apps.txt. Idempotent.
# Nếu apps/vita_erp là thư mục thật (bố cục cũ) thì DỪNG, không ghi đè.
ensure_app_link() {
  run_remote "cd '$DEPLOY_PATH' && if [ -e apps/vita_erp ] && [ ! -L apps/vita_erp ]; then echo 'apps/vita_erp là thư mục thật, không phải symlink. Di chuyển thủ công trước.' >&2; exit 3; fi && ln -sfn '$REPO_DIR/$APP_SUBPATH' apps/vita_erp && ./env/bin/pip install -q -e apps/vita_erp && (grep -qx vita_erp sites/apps.txt || echo vita_erp >> sites/apps.txt)"
}

# Build Vue SPA TRƯỚC `bench build`/migrate, vì bench chỉ gom public/ đã có sẵn.
# WEBAPP_BUILD=server: build trên server (cần node 18+). WEBAPP_BUILD=skip: CI đã đặt sẵn artifact.
build_webapp() {
  if [ "$WEBAPP_BUILD" = "skip" ]; then
    echo "-- Bỏ qua build webapp (WEBAPP_BUILD=skip): giả định artifact đã nằm trong public/vita --"
    return 0
  fi
  run_remote "cd '$REPO_DIR' && '$PYTHON_BIN' scripts/build_webapp.py"
}

# Giá trị tối thiểu để chạy MariaDB + Redis + Frappe + build webapp (xem AUDIT mục (c), VM 4 GB).
# Hàm thuần: nhận kB, dễ kiểm. Trả 0 nếu cho đi tiếp, 1 nếu phải dừng.
preflight_eval() {
  local mem_kb="$1" swap_kb="$2" disk_kb="$3"
  local ram_limit_kb=4194304 swap_min_kb=2097152 disk_warn_kb=15728640
  echo "-- Preflight: RAM=$((mem_kb / 1024)) MB, swap=$((swap_kb / 1024)) MB, ổ đĩa trống=$((disk_kb / 1048576)) GB --"
  if [ "$disk_kb" -lt "$disk_warn_kb" ]; then
    echo "CẢNH BÁO: ổ đĩa trống dưới 15 GB; sao lưu + build có thể đầy ổ." >&2
  fi
  if [ "$mem_kb" -le "$ram_limit_kb" ] && [ "$swap_kb" -lt "$swap_min_kb" ]; then
    if [ "${ALLOW_LOW_RAM:-}" = "yes" ]; then
      echo "CẢNH BÁO: RAM <= 4 GB và swap < 2 GB, tiếp tục vì ALLOW_LOW_RAM=yes." >&2
      return 0
    fi
    echo "DỪNG: RAM <= 4 GB và swap < 2 GB. MariaDB + Redis + Frappe + build webapp dễ bị OOM-kill giữa migrate." >&2
    echo "Cách xử lý: thêm RAM hoặc swap >= 2 GB, hoặc đặt ALLOW_LOW_RAM=yes nếu chấp nhận rủi ro." >&2
    return 1
  fi
  return 0
}

# Đọc MemTotal/SwapTotal/ổ trống qua ssh (chỉ đọc). Dry-run không mở ssh; có thể giả lập bằng
# PREFLIGHT_SAMPLE="mem_kb swap_kb disk_kb" hoặc ép đọc thật bằng PREFLIGHT_LIVE=yes.
preflight() {
  local mem swap disk out
  if [ "$DRY" -eq 1 ] && [ "${PREFLIGHT_LIVE:-}" != "yes" ]; then
    if [ -n "${PREFLIGHT_SAMPLE:-}" ]; then
      read -r mem swap disk <<<"$PREFLIGHT_SAMPLE"
      preflight_eval "$mem" "$swap" "$disk"
      return $?
    fi
    echo "[dry-run] preflight: sẽ đọc /proc/meminfo và df qua ssh (đặt PREFLIGHT_LIVE=yes để đọc thật)"
    return 0
  fi
  out="$(ssh -o BatchMode=yes -- "$DEPLOY_SSH" "awk '/^MemTotal:/{m=\$2} /^SwapTotal:/{s=\$2} END{print m, s}' /proc/meminfo; df -Pk '$DEPLOY_PATH' | awk 'NR==2{print \$4}'")" ||
    die "Preflight: không đọc được thông tin máy chủ qua ssh."
  mem="$(echo "$out" | sed -n 1p | awk '{print $1}')"
  swap="$(echo "$out" | sed -n 1p | awk '{print $2}')"
  disk="$(echo "$out" | sed -n 2p | awk '{print $1}')"
  case "$mem$swap$disk" in
    "" | *[!0-9]*) die "Preflight: dữ liệu RAM/swap/ổ đĩa không hợp lệ ('$out')." ;;
  esac
  preflight_eval "$mem" "$swap" "$disk"
}

# Render nginx-canary.conf.tpl với phần trăm lưu lượng cho bản canary rồi nạp vào nginx trên server.
# Bỏ qua (có thông báo) nếu NGINX_CONF_PATH chưa đặt. Chỉ dùng sed với giá trị đã kiểm regex, không envsubst
# (template chứa nhiều $biến của nginx, envsubst sẽ làm hỏng).
render_nginx() {
  local pct="$1" tpl="$here/nginx-canary.conf.tpl" stable canary rendered
  if [ -z "${NGINX_CONF_PATH:-}" ]; then
    echo "-- Bỏ qua bước nginx (${pct}%): NGINX_CONF_PATH chưa đặt; lưu lượng chỉ chia nếu LB khác đọc vita_canary_percent --"
    return 0
  fi
  reject_unsafe NGINX_CONF_PATH "$NGINX_CONF_PATH"
  stable="${NGINX_STABLE_UPSTREAM:-127.0.0.1:8000}"
  canary="${NGINX_CANARY_UPSTREAM:-127.0.0.1:8001}"
  for kv in "stable=$stable" "canary=$canary" "site=$DEPLOY_SITE"; do
    printf '%s' "${kv#*=}" | grep -Eq '^[A-Za-z0-9._:-]+$' || die "Giá trị nginx ${kv%%=*} không hợp lệ."
  done
  printf '%s' "$pct" | grep -Eq '^[0-9]{1,3}$' && [ "$pct" -le 100 ] || die "Phần trăm canary '$pct' không hợp lệ."
  [ -f "$tpl" ] || die "Không thấy template $tpl"
  # split_clients không nhận 0%: ở 0% bỏ hẳn dòng canary, mọi yêu cầu rơi vào `* stable`.
  rendered="$(
    if [ "$pct" -eq 0 ]; then sed '/__PERCENT__%/d' "$tpl"; else cat "$tpl"; fi |
      sed -e "s|__PERCENT__|$pct|g" -e "s|__STABLE_UPSTREAM__|$stable|g" \
        -e "s|__CANARY_UPSTREAM__|$canary|g" -e "s|__SERVER_NAME__|$DEPLOY_SITE|g"
  )"
  if [ "$DRY" -eq 1 ]; then
    echo "[dry-run] ghi nginx conf (${pct}% canary) vào $DEPLOY_SSH:$NGINX_CONF_PATH rồi nginx -t && reload. Dòng chia lưu lượng:"
    printf '%s\n' "$rendered" | grep -E '^[[:space:]]*(split_clients|[0-9]+% |[*] )' | sed 's/^/    /'
  else
    printf '%s\n' "$rendered" | ssh -o BatchMode=yes -- "$DEPLOY_SSH" "sudo tee '$NGINX_CONF_PATH' >/dev/null && sudo nginx -t && sudo nginx -s reload"
  fi
}
