# Mẫu nginx chia lưu lượng canary cho Vita ERP. Render bởi deploy/canary/lib.sh (render_nginx) bằng sed,
# KHÔNG dùng envsubst vì file chứa nhiều $biến của nginx. Các dấu __X__ là chỗ thay:
#   __PERCENT__           phần trăm lưu lượng vào bản canary (0 thì dòng canary bị bỏ)
#   __STABLE_UPSTREAM__   host:port bản ổn định (mặc định 127.0.0.1:8000)
#   __CANARY_UPSTREAM__   host:port bản canary, tiến trình gunicorn thứ hai chạy bản mới (mặc định 127.0.0.1:8001)
#   __SERVER_NAME__       tên site Frappe
# Đường dẫn health/metrics: Frappe KHÔNG route /api/vita/* (chỉ /api/method/... và /api/resource/...), nên nginx
# rewrite hai đường dẫn ngắn sang method whitelisted tương ứng:
#   /api/vita/health   ->  /api/method/vita_erp.vita_core.frappe_api.health
#   /api/vita/metrics  ->  /api/method/vita_erp.vita_core.frappe_api.metrics
# Phần còn lại giữ nguyên (cùng upstream, cùng split_clients), chỉ đổi URI trước khi proxy.
#
# Đặt file này vào conf.d/ hoặc sites-enabled/ (khối upstream/split_clients/server nằm ở cấp http).
#
# Dính phiên (stickiness): split_clients băm "${remote_addr}${cookie_vita_uid}". Cùng IP + cùng cookie
# `vita_uid` luôn rơi vào cùng một nhóm, nên người dùng không nhảy qua lại giữa hai bản khi % thay đổi
# nhỏ. Frappe/SPA nên đặt cookie `vita_uid` (giá trị ổn định theo người dùng) lúc đăng nhập; chưa có
# cookie thì chỉ băm theo IP. Lưu ý: tăng % làm một phần người dùng đổi nhóm, đó là hành vi mong đợi của canary.

upstream vita_stable {
    server __STABLE_UPSTREAM__;
    keepalive 16;
}

upstream vita_canary {
    server __CANARY_UPSTREAM__;
    keepalive 16;
}

split_clients "${remote_addr}${cookie_vita_uid}" $vita_upstream {
    __PERCENT__% vita_canary;
    * vita_stable;
}

# X-Request-ID: giữ nguyên nếu client/LB đã gửi, nếu không dùng $request_id của nginx. Truyền xuống Frappe
# để log và correlation ID khớp từ nginx đến backend.
map $http_x_request_id $vita_request_id {
    default $http_x_request_id;
    ""      $request_id;
}

server {
    listen 80;
    server_name __SERVER_NAME__;

    # Các chỉ thị proxy/header đặt ở cấp server để mọi location đều kế thừa (location nào tự khai báo
    # proxy_set_header/add_header sẽ mất phần kế thừa).
    proxy_http_version 1.1;
    proxy_set_header Connection "";
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Request-ID $vita_request_id;
    add_header X-Request-ID $vita_request_id always;
    add_header X-Vita-Upstream $vita_upstream always;
    proxy_read_timeout 120s;

    # Frappe không route /api/vita/*: đổi sang method whitelisted. `break` giữ nguyên location, query string được giữ.
    location = /api/vita/health {
        rewrite ^ /api/method/vita_erp.vita_core.frappe_api.health break;
        proxy_pass http://$vita_upstream;
    }

    location = /api/vita/metrics {
        rewrite ^ /api/method/vita_erp.vita_core.frappe_api.metrics break;
        proxy_pass http://$vita_upstream;
    }

    # Service worker Web Push (frontend/public/sw.js): luôn kiểm bản mới để sửa lỗi đến máy người dùng ngay.
    # Scope mặc định /assets/vita_erp/vita/ đủ cho push và notificationclick (worker không cần phủ /vita/),
    # nên KHÔNG cần header Service-Worker-Allowed. add_header trong location làm mất phần kế thừa => lặp lại hai header.
    location = /assets/vita_erp/vita/sw.js {
        proxy_pass http://$vita_upstream;
        proxy_hide_header Cache-Control;
        add_header Cache-Control "no-cache" always;
        add_header X-Request-ID $vita_request_id always;
        add_header X-Vita-Upstream $vita_upstream always;
    }

    location / {
        proxy_pass http://$vita_upstream;
    }
}
