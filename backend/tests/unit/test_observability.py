from __future__ import annotations

import json
import logging

from vita_erp.vita_core.observability import (
    REDACTED,
    JsonFormatter,
    aggregate_health,
    new_request_id,
    redact,
)


def test_redact_secrets_and_pii():
    out = redact({"user": "a@b.vn", "api_key": "zzz", "nested": {"Authorization": "Bearer x"}})
    assert out["api_key"] == REDACTED and out["nested"]["Authorization"] == REDACTED
    assert out["user"] == REDACTED
    assert REDACTED in redact("gọi 0912 345 678 ngay")
    assert redact(["ok", 5]) == ["ok", 5]


def test_json_formatter_has_request_id():
    rec = logging.LogRecord("vita", logging.INFO, "f", 1, "hi %s", ("x@y.vn",), None)
    rec.request_id = "rid"
    rec.ctx = {"token": "t"}
    data = json.loads(JsonFormatter().format(rec))
    assert (
        data["request_id"] == "rid"
        and data["ctx"]["token"] == REDACTED
        and "x@y.vn" not in data["msg"]
    )


def test_health_and_request_id():
    assert aggregate_health({"db": True, "redis": False}, ["mod_core"])["status"] == "degraded"
    assert aggregate_health({"db": True}, [])["status"] == "ok"
    assert new_request_id() != new_request_id()


def test_redact_kv_in_strings_and_no_overmatch():
    assert "abc123" not in redact("login token=abc123 ok")
    assert "hunter2" not in redact("password: hunter2")
    assert redact({"passenger": "Nguyen"}) == {"passenger": "Nguyen"}
