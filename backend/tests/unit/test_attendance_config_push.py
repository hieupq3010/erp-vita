"""Cấu hình chấm công (domain) và Web Push (logic thuần + nhánh không cấu hình)."""

from __future__ import annotations

import json

import pytest
from vita_erp.modules.hrm.domain import attendance_config as ac
from vita_erp.vita_core import push_logic as pl
from vita_erp.vita_core.errors import InvalidArgumentError
from vita_erp.vita_core.settings_defaults import DEFAULTS, resolve


def test_clean_settings_defaults_and_normalises():
    s = ac.clean_settings({})
    assert (s.effective_date, s.shift_start, s.shift_end, s.outside_mode) == (
        "",
        "08:00:00",
        "17:00:00",
        "FLAG",
    )
    s = ac.clean_settings(
        {
            "effective_date": "2026-01-05",
            "shift_start": "7:30",
            "shift_end": "16:45:10",
            "outside_mode": "block",
        }
    )
    assert (s.effective_date, s.shift_start, s.shift_end, s.outside_mode) == (
        "2026-01-05",
        "07:30:00",
        "16:45:10",
        "BLOCK",
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"effective_date": "05/01/2026"},
        {"shift_start": "25:00"},
        {"shift_start": "09:00", "shift_end": "08:00"},
        {"outside_mode": "ANYWHERE"},
    ],
)
def test_clean_settings_rejects(bad):
    with pytest.raises(ValueError):
        ac.clean_settings(bad)


def test_clean_fence_validates_ranges():
    f = ac.clean_fence(
        {"geofence_name": "  Văn  phòng ", "lat": "10.77", "lng": 106.7, "radius_m": 150}
    )
    assert f.geofence_name == "Văn phòng" and f.radius_m == 150.0
    for bad in (
        {"geofence_name": "", "lat": 1, "lng": 1, "radius_m": 100},
        {"geofence_name": "x", "lat": 91, "lng": 1, "radius_m": 100},
        {"geofence_name": "x", "lat": 1, "lng": 181, "radius_m": 100},
        {"geofence_name": "x", "lat": 1, "lng": 1, "radius_m": 5},
        {"geofence_name": "x", "lat": 1, "lng": 1, "radius_m": 10**6},
        {"geofence_name": "x", "lat": "nan", "lng": 1, "radius_m": 100},
        {"geofence_name": "x", "lat": 1, "lng": 1},
    ):
        with pytest.raises(ValueError):
            ac.clean_fence(bad)


def test_outside_blocks_only_block_mode_with_fences():
    assert ac.outside_blocks("BLOCK", False, True)
    assert not ac.outside_blocks("BLOCK", True, True)
    assert not ac.outside_blocks("BLOCK", False, False)
    assert not ac.outside_blocks("FLAG", False, True)
    assert not ac.outside_blocks("ALLOW", False, True)


def test_push_endpoint_allowlist_blocks_ssrf():
    ok = "https://fcm.googleapis.com/fcm/send/abc"
    assert pl.endpoint_allowed(ok)
    assert pl.endpoint_allowed("https://updates.push.services.mozilla.com/wpush/v2/x")
    for bad in (
        "http://fcm.googleapis.com/x",
        "https://127.0.0.1/x",
        "https://evil.example.com/x",
        "https://fcm.googleapis.com.evil.com/x",
        "https://user:pw@fcm.googleapis.com/x",
        "",
        "https://fcm.googleapis.com/" + "a" * 1100,
    ):
        assert not pl.endpoint_allowed(bad), bad


def test_clean_subscription_and_hash():
    sub = pl.clean_subscription(
        "https://fcm.googleapis.com/fcm/send/abc",
        "BNcRdreALRFXTkOOUHK1EtK2wtaz5Ry4YfYCA",
        "tBHItJI5svbpez7KI4CCXg",
        "UA  x",
    )
    assert sub.user_agent == "UA x"
    assert len(pl.endpoint_hash(sub.endpoint)) == 64
    with pytest.raises(InvalidArgumentError):
        pl.clean_subscription("https://fcm.googleapis.com/x", "short", "tBHItJI5svbpez7KI4CCXg", "")
    with pytest.raises(InvalidArgumentError):
        pl.clean_subscription(
            "https://evil.example.com/x", "BNcRdreALRFXTkOOUHK1EtK2", "tBHItJI5svbpez7KI4CCXg", ""
        )


def test_payload_keeps_routes_internal_and_trims():
    data = json.loads(pl.build_payload("T" * 500, "b\n\nc", "https://evil.example.com"))
    assert data["url"] == "/vita" and len(data["title"]) == 120 and data["body"] == "b c"
    assert json.loads(pl.build_payload("", "", "//evil.com"))["url"] == "/vita"
    assert json.loads(pl.build_payload("t", "", "/vita/hrm"))["url"] == "/vita/hrm"


def test_push_ready_needs_both_keys_and_defaults_empty():
    assert not pl.push_ready("", "x") and not pl.push_ready("x", None) and pl.push_ready("a", "b")
    for k in (
        "vita_push_vapid_public_key",
        "vita_push_vapid_private_key",
        "vita_push_vapid_subject",
    ):
        assert DEFAULTS[k] == "" and resolve(k, None, None) == ""
