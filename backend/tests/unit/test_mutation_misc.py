"""Test biên cho contracts/domain/lifecycle.py, www/_entry.py và vita_core/matrix_admin.py."""

from __future__ import annotations

import dataclasses
import json
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

import pytest
from vita_erp.modules.contracts.domain import lifecycle as lc
from vita_erp.vita_core import matrix_admin as ma
from vita_erp.vita_core import rbac
from vita_erp.vita_core.errors import InvalidArgumentError, InvalidGrantError
from vita_erp.vita_core.registry import ALL_MODULES
from vita_erp.www import _entry as ent

# ---------------------------------------------------------------- lifecycle

TODAY = date(2027, 5, 10)


def test_lifecycle_constants_and_errors() -> None:
    assert (lc.BadTransitionError.code, lc.BadTransitionError.http_status) == (
        "ERR_BAD_TRANSITION",
        409,
    )
    assert (lc.InvalidContractError.code, lc.InvalidContractError.http_status) == (
        "ERR_INVALID_CONTRACT",
        400,
    )
    assert lc.TRANSITIONS == {
        ("Draft", "activate"): "Active",
        ("Active", "expire"): "Expired",
        ("Active", "terminate"): "Terminated",
    }


@pytest.mark.parametrize(
    ("state", "event"),
    [
        (s, e)
        for s in ("Draft", "Active", "Expired", "Terminated")
        for e in ("activate", "expire", "terminate")
    ],
)
def test_lifecycle_full_transition_matrix(state: str, event: str) -> None:
    expected = lc.TRANSITIONS.get((state, event))
    if expected is None:
        with pytest.raises(lc.BadTransitionError, match=f"cannot {event} from {state}"):
            lc.next_status(state, event)
    else:
        assert lc.next_status(state, event) == expected


def test_is_expired_is_inclusive_of_end_day() -> None:
    assert lc.is_expired(None, TODAY) is False
    assert lc.is_expired(TODAY, TODAY) is False
    assert lc.is_expired(TODAY - timedelta(days=1), TODAY) is True
    assert lc.is_expired(TODAY + timedelta(days=1), TODAY) is False


def test_plan_expiry_scheduler_vs_manual() -> None:
    past, future = TODAY - timedelta(days=1), TODAY + timedelta(days=5)
    assert lc.plan_expiry("Active", past, TODAY) is True
    assert lc.plan_expiry("Active", TODAY, TODAY) is False  # đúng ngày cuối: chưa hết hạn
    assert lc.plan_expiry("Active", None, TODAY) is False
    assert lc.plan_expiry("Active", future, TODAY) is False
    assert lc.plan_expiry("Active", future, TODAY, manual=True) is True
    assert lc.plan_expiry("Active", None, TODAY, manual=True) is True


def test_plan_expiry_idempotent_and_bad_states() -> None:
    assert lc.plan_expiry("Expired", None, TODAY) is False
    assert lc.plan_expiry("Expired", None, TODAY, manual=True) is False
    for st in ("Draft", "Terminated"):
        with pytest.raises(lc.BadTransitionError, match=f"cannot expire from {st}"):
            lc.plan_expiry(st, TODAY - timedelta(days=3), TODAY)
        with pytest.raises(lc.BadTransitionError):
            lc.plan_expiry(st, None, TODAY, manual=True)
    # chưa quá hạn và scheduler: không động tới, kể cả trạng thái sai
    assert lc.plan_expiry("Draft", TODAY + timedelta(days=1), TODAY) is False


def test_days_to_expiry() -> None:
    assert lc.days_to_expiry(None, TODAY) is None
    assert lc.days_to_expiry(TODAY, TODAY) == 0
    assert lc.days_to_expiry(TODAY + timedelta(days=30), TODAY) == 30
    assert lc.days_to_expiry(TODAY - timedelta(days=2), TODAY) == -2


def test_validate_period() -> None:
    lc.validate_period(TODAY, None)
    lc.validate_period(TODAY, TODAY)
    lc.validate_period(TODAY, TODAY + timedelta(days=1))
    with pytest.raises(lc.InvalidContractError, match="start_date is required"):
        lc.validate_period(None, TODAY)
    with pytest.raises(lc.InvalidContractError, match="end_date must not be before"):
        lc.validate_period(TODAY, TODAY - timedelta(days=1))


@pytest.mark.parametrize("value", [D(0), D("0.01"), D(10**12)])
def test_validate_value_ok(value: D) -> None:
    lc.validate_value(value)


@pytest.mark.parametrize("value", [D("-0.01"), D("NaN"), D("Infinity"), D("-Infinity")])
def test_validate_value_rejects(value: D) -> None:
    with pytest.raises(lc.InvalidContractError, match="non-negative finite"):
        lc.validate_value(value)


# ---------------------------------------------------------------- www/_entry


def _write(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")


def test_manifest_candidates_order(tmp_path: Path) -> None:
    assert ent.MANIFEST_CANDIDATES == (".vite/manifest.json", "manifest.json")
    assert ent.find_manifest_path(tmp_path) is None
    _write(tmp_path / "manifest.json", {})
    assert ent.find_manifest_path(tmp_path) == tmp_path / "manifest.json"
    _write(tmp_path / ".vite" / "manifest.json", {})
    assert ent.find_manifest_path(tmp_path) == tmp_path / ".vite" / "manifest.json"


def test_find_manifest_ignores_directory_named_like_file(tmp_path: Path) -> None:
    (tmp_path / "manifest.json").mkdir()
    assert ent.find_manifest_path(tmp_path) is None


def test_load_manifest(tmp_path: Path) -> None:
    assert ent.load_manifest(tmp_path) is None
    _write(tmp_path / "manifest.json", {"a": {"file": "x.js"}})
    assert ent.load_manifest(tmp_path) == {"a": {"file": "x.js"}}


def test_load_manifest_errors(tmp_path: Path) -> None:
    _write(tmp_path / "manifest.json", "{broken")
    with pytest.raises(ent.ManifestError, match="manifest không đọc được"):
        ent.load_manifest(tmp_path)
    _write(tmp_path / "manifest.json", "[1, 2]")
    with pytest.raises(ent.ManifestError, match="phải là object JSON"):
        ent.load_manifest(tmp_path)


def test_manifest_error_is_value_error() -> None:
    assert issubclass(ent.ManifestError, ValueError)


def test_resolve_entry_prefers_index_html_and_collects_css() -> None:
    manifest = {
        "zzz.ts": {"file": "z.js", "isEntry": True},
        "index.html": {
            "file": "assets/i.js",
            "isEntry": True,
            "css": ["a.css", "a.css"],
            "imports": ["_v", "_w"],
        },
        "_v": {"file": "v.js", "css": ["b.css", "a.css"], "imports": ["_w"]},
        "_w": {"file": "w.js", "css": ["c.css"], "imports": ["_v"]},  # vòng: không lặp vô hạn
    }
    assert ent.resolve_entry(manifest) == {"js": "assets/i.js", "css": ["a.css", "b.css", "c.css"]}


def test_resolve_entry_sorted_when_no_index_html() -> None:
    manifest = {
        "b.ts": {"file": "b.js", "isEntry": True},
        "a.ts": {"file": "a.js", "isEntry": True},
    }
    assert ent.resolve_entry(manifest) == {"js": "a.js", "css": []}


def test_resolve_entry_skips_non_entries_and_non_dicts() -> None:
    manifest = {
        "x": "str",
        "y": {"file": "y.js"},
        "z": {"file": "z.js", "isEntry": False},
        "m": {"file": "m.js", "isEntry": True},
    }
    assert ent.resolve_entry(manifest) == {"js": "m.js", "css": []}
    with pytest.raises(ent.ManifestError, match="isEntry"):
        ent.resolve_entry({"y": {"file": "y.js"}})
    with pytest.raises(ent.ManifestError, match="isEntry"):
        ent.resolve_entry({})


@pytest.mark.parametrize("file_value", [None, "", 5, ["a"]])
def test_resolve_entry_requires_file(file_value: object) -> None:
    with pytest.raises(ent.ManifestError, match=r"index\.html thiếu trường file"):
        ent.resolve_entry({"index.html": {"isEntry": True, "file": file_value}})
    with pytest.raises(ent.ManifestError, match="thiếu trường file"):
        ent.resolve_entry({"index.html": {"isEntry": True}})


def test_resolve_entry_style_css_fallback() -> None:
    base = {"index.html": {"file": "i.js", "isEntry": True}}
    assert ent.resolve_entry({**base, "style.css": {"file": "s.css"}}) == {
        "js": "i.js",
        "css": ["s.css"],
    }
    # đã có css riêng thì không thêm style.css
    with_css = {
        "index.html": {"file": "i.js", "isEntry": True, "css": ["own.css"]},
        "style.css": {"file": "s.css"},
    }
    assert ent.resolve_entry(with_css)["css"] == ["own.css"]
    assert ent.resolve_entry({**base, "style.css": {"file": 5}})["css"] == []
    assert ent.resolve_entry({**base, "style.css": "x"})["css"] == []


def test_collect_css_tolerates_missing_imports_and_none_fields() -> None:
    manifest = {
        "index.html": {"file": "i.js", "isEntry": True, "css": None, "imports": ["ghost", "_n"]},
        "_n": {"css": None, "imports": None},
    }
    assert ent.resolve_entry(manifest) == {"js": "i.js", "css": []}
    out: list[str] = []
    ent._collect_css({"k": {"css": ["q.css"]}}, "k", {"k"}, out)  # đã thăm: bỏ qua
    assert out == []


# ---------------------------------------------------------------- matrix_admin


def test_admin_constants_and_dataclasses() -> None:
    assert ma.ADMIN_ROLE == "System Manager"
    assert ma.MAX_GRANTS == len(ALL_MODULES) * len(rbac.ACTIONS) == 22 * 14
    row = ma.GrantRow("mod_core", "read", ("A", "B"))
    assert row.scopes_text == "A,B"
    with pytest.raises(dataclasses.FrozenInstanceError):
        row.module = "x"  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        ma.ExistingRow("n", "m", "a", "").name = "x"  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        ma.UpsertPlan((), (), ()).deletes = ("x",)  # type: ignore[misc]


def test_is_admin() -> None:
    assert ma.is_admin(["System Manager"]) is True
    assert ma.is_admin(iter(["x", "System Manager"])) is True
    assert ma.is_admin(["system manager", "Admin"]) is False
    assert ma.is_admin([]) is False


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (True, True),
        (False, False),
        (1, True),
        (0, False),
        ("1", True),
        ("0", False),
        (" TRUE ", True),
        ("False", False),
    ],
)
def test_parse_flag_ok(raw: object, expected: bool) -> None:
    assert ma.parse_flag(raw) is expected


@pytest.mark.parametrize("raw", [2, -1, "2", "yes", "", None, 1.0, [], "on"])
def test_parse_flag_rejects(raw: object) -> None:
    with pytest.raises(InvalidArgumentError, match="enabled must be 0 or 1"):
        ma.parse_flag(raw)


def _g(
    module: str = "mod_sales", action: str = "read", scopes: object = "OWN_ONLY"
) -> dict[str, object]:
    return {"module": module, "action": action, "scopes": scopes}


def test_validate_grants_accepts_and_normalises() -> None:
    rows = ma.validate_grants(
        [
            _g(scopes=" COMPANY_ALL , OWN_ONLY ,OWN_ONLY,"),
            _g("mod_sales", "write", ["DEPARTMENT", " OWN_ONLY ", "", "DEPARTMENT"]),
            _g("mod_core", "read", ("OWN_ONLY",)),
        ]
    )
    assert rows == [
        ma.GrantRow("mod_sales", "read", ("COMPANY_ALL", "OWN_ONLY")),
        ma.GrantRow("mod_sales", "write", ("DEPARTMENT", "OWN_ONLY")),
        ma.GrantRow("mod_core", "read", ("OWN_ONLY",)),
    ]
    assert ma.validate_grants([]) == []
    assert ma.validate_grants("") == []
    assert ma.validate_grants("[]") == []
    assert ma.validate_grants(json.dumps([_g()])) == [
        ma.GrantRow("mod_sales", "read", ("OWN_ONLY",))
    ]


def test_validate_grants_max_size_boundary() -> None:
    full = [_g(m, a) for m in ALL_MODULES for a in rbac.ACTIONS]
    assert len(full) == ma.MAX_GRANTS
    assert len(ma.validate_grants(full)) == ma.MAX_GRANTS
    with pytest.raises(InvalidGrantError, match="too many grants"):
        ma.validate_grants([*full, _g()])


@pytest.mark.parametrize(
    ("payload", "msg"),
    [
        ("{bad", "not valid JSON"),
        ('{"a": 1}', "grants must be a list"),
        ("5", "grants must be a list"),
        ([5], "grant 0: must be an object"),
        ([_g(), "x"], "grant 1: must be an object"),
        ([{**_g(), "extra": 1, "another": 2}], "grant 0: unknown key another, extra"),
        ([{"action": "read", "scopes": "OWN_ONLY"}], "grant 0: module is not in the registry"),
        ([_g(module="mod_nope")], "module is not in the registry"),
        ([_g(module=5)], "module is not in the registry"),  # type: ignore[arg-type]
        ([_g(action="fly")], "grant 0: action is not a known action"),
        ([_g(action=None)], "action is not a known action"),  # type: ignore[arg-type]
        ([_g(), _g()], "grant 1: duplicate mod_sales/read"),
        ([_g(scopes="")], "scopes must not be empty"),
        ([_g(scopes=[])], "scopes must not be empty"),
        ([_g(scopes=" , ")], "scopes must not be empty"),
        ([_g(scopes=None)], "scopes must be a list or comma-separated string"),
        ([_g(scopes=5)], "scopes must be a list or comma-separated string"),
        ([_g(scopes=[1])], "grant 0: scopes must be strings"),
        ([_g(scopes="NOPE,ALSO,OWN_ONLY")], "unknown scope ALSO, NOPE"),
        ([{"module": "mod_sales", "action": "read"}], "scopes must be a list"),
    ],
)  # fmt: skip
def test_validate_grants_rejects(payload: object, msg: str) -> None:
    with pytest.raises(InvalidGrantError, match=msg):
        ma.validate_grants(payload)  # type: ignore[arg-type]


def test_validate_grants_error_index_is_zero_based_position() -> None:
    with pytest.raises(InvalidGrantError, match="grant 2: "):
        ma.validate_grants([_g("mod_sales", "read"), _g("mod_sales", "write"), _g(module="zzz")])


def test_normalize_scopes_text() -> None:
    assert ma.normalize_scopes_text("") == ()
    assert ma.normalize_scopes_text(None) == ()  # type: ignore[arg-type]
    assert ma.normalize_scopes_text(" b, a ,b,, ") == ("a", "b")


def _ex(name: str, module: str, action: str, scopes: str) -> ma.ExistingRow:
    return ma.ExistingRow(name, module, action, scopes)


def test_plan_upsert_insert_update_delete_and_order() -> None:
    existing = [
        _ex("r3", "mod_sales", "read", "OWN_ONLY"),  # giữ nguyên
        _ex("r1", "mod_sales", "write", "OWN_ONLY"),  # sửa phạm vi
        _ex("r2", "mod_sales", "delete", "OWN_ONLY"),  # không còn -> xoá
    ]
    wanted = [
        ma.GrantRow("mod_sales", "read", ("OWN_ONLY",)),
        ma.GrantRow("mod_sales", "write", ("COMPANY_ALL",)),
        ma.GrantRow("mod_hrm", "read", ("OWN_ONLY",)),
        ma.GrantRow("mod_core", "read", ("DEPARTMENT",)),
    ]
    plan = ma.plan_upsert(existing, wanted)
    assert plan.deletes == ("r2",)
    assert plan.updates == (("r1", wanted[1]),)
    assert plan.inserts == (wanted[3], wanted[2])  # sắp theo (module, action)


def test_plan_upsert_scope_text_normalised_and_duplicates_removed() -> None:
    existing = [
        _ex("b", "mod_sales", "read", "OWN_ONLY, COMPANY_ALL"),
        _ex("a", "mod_sales", "read", "OWN_ONLY"),  # tên nhỏ hơn: được giữ
        _ex("c", "mod_sales", "read", "OWN_ONLY"),
    ]
    wanted = [ma.GrantRow("mod_sales", "read", ("OWN_ONLY",))]
    plan = ma.plan_upsert(existing, wanted)
    assert plan == ma.UpsertPlan((), (), ("b", "c"))
    same_order = ma.plan_upsert(
        [_ex("x", "mod_sales", "read", "COMPANY_ALL,OWN_ONLY")],
        [ma.GrantRow("mod_sales", "read", ("COMPANY_ALL", "OWN_ONLY"))],
    )
    assert same_order == ma.UpsertPlan((), (), ())


def test_plan_upsert_empty_cases() -> None:
    assert ma.plan_upsert([], []) == ma.UpsertPlan((), (), ())
    rows = [_ex("n1", "mod_sales", "read", "OWN_ONLY")]
    assert ma.plan_upsert(rows, []) == ma.UpsertPlan((), (), ("n1",))
    g = ma.GrantRow("mod_sales", "read", ("OWN_ONLY",))
    assert ma.plan_upsert([], [g]) == ma.UpsertPlan((g,), (), ())


def test_matrix_cache_round_trip_and_shape() -> None:
    matrix = {
        "Sales": (
            rbac.Grant(
                "mod_sales", "read", frozenset({rbac.Scope.OWN_ONLY, rbac.Scope.COMPANY_ALL})
            ),
            rbac.Grant("mod_sales", "write", frozenset({rbac.Scope.DEPARTMENT})),
        ),
        "Empty": (),
    }
    cache = ma.matrix_to_cache(matrix)
    assert cache == {
        "Sales": [
            ["mod_sales", "read", ["COMPANY_ALL", "OWN_ONLY"]],
            ["mod_sales", "write", ["DEPARTMENT"]],
        ],
        "Empty": [],
    }
    assert ma.matrix_from_cache(json.loads(json.dumps(cache))) == matrix
    assert ma.matrix_from_cache({}) == {}


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        "x",
        5,
        {"p": [["m", "a"]]},
        {"p": [["m", "a", ["NOPE"]]]},
        {"p": [5]},
        {"p": 5},
        {"p": [["m", "a", 5]]},
    ],
)
def test_matrix_from_cache_corrupt_returns_none(data: object) -> None:
    assert ma.matrix_from_cache(data) is None


def test_matrix_from_cache_stringifies_keys_and_values() -> None:
    got = ma.matrix_from_cache({1: [[2, 3, ["OWN_ONLY"]]]})
    assert got == {"1": (rbac.Grant("2", "3", frozenset({rbac.Scope.OWN_ONLY})),)}
