# Mẫu nginx chia lưu lượng canary cho Vita ERP. Render bởi deploy/canary/lib.sh (render_nginx) bằng sed,
# KHÔNG dùng envsubst vì file chứa nhiều $biến của nginx. Các dấu __X__ là chỗ thay:
#   __PERCENT__           phần trăm lưu lượng vào bản canary (0 thì dòng canary bị bỏ)
#   __STABLE_UPSTREAM__   host:port bản ổn định (mặc định 127.0.0.1:8000)
#   __CANARY_UPSTREAM__   host:port bản canary, tiến trình gunicorn thứ hai chạy bản mới (mặc định 127.0.0.1:8001)
#   __SERVER_NAME__       tên site Frappe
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

    location / {
        proxy_pass http://$vita_upstream;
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
    }
}
