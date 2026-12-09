# ruff: noqa: S105
from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st
from vita_erp.modules.portal_miniapp.domain import gateway as gw
from vita_erp.modules.portal_miniapp.domain import kb
from vita_erp.modules.portal_miniapp.domain.errors import InvalidTokenError, RateLimitedError

SECRET = "unit-test-secret"


def test_token_roundtrip_expiry_tamper() -> None:
    t = gw.sign_token(SECRET, "zalo:1", (gw.SCOPE_KB,), now=1000, ttl=60)
    c = gw.verify_token(SECRET, t, 1010)
    assert c.subject == "zalo:1" and c.scope == (gw.SCOPE_KB,) and c.kind == "portal"
    with pytest.raises(InvalidTokenError):
        gw.verify_token(SECRET, t, 1060)
    with pytest.raises(InvalidTokenError):
        gw.verify_token("other", t, 1010)
    with pytest.raises(InvalidTokenError):
        gw.verify_token(SECRET, t[:-2] + "xx", 1010)
    with pytest.raises(InvalidTokenError):
        gw.verify_token("", t, 1010)


def test_whitelist_default_deny() -> None:
    assert gw.is_allowed((gw.SCOPE_KB,), "Vita KB Article", "read")
    assert not gw.is_allowed((gw.SCOPE_KB,), "Vita KB Article", "write")
    assert not gw.is_allowed((gw.SCOPE_KB,), "Sales Order", "read")
    assert not gw.is_allowed((), "Vita KB Article", "read")
    assert not gw.is_allowed("kb:read", "Vita KB Article", "read")  # chuỗi không phải tập scope
    assert gw.is_allowed((gw.SCOPE_CUSTOMER,), "Vita Portal Order", "create")


def test_portal_token_never_internal() -> None:
    assert not gw.can_use_internal_api("portal")
    assert not gw.can_use_internal_api("")
    assert gw.can_use_internal_api("staff_session")


@given(
    st.lists(st.text(max_size=20), max_size=4),
    st.text(max_size=30).filter(
        lambda d: d not in {"Vita KB Article", "Vita Portal Catalog Item", "Vita Portal Order"}
    ),
    st.text(max_size=10),
)
def test_non_whitelisted_doctype_never_allowed(scope: list[str], doctype: str, action: str) -> None:
    assert not gw.is_allowed(scope, doctype, action)
    assert not gw.is_allowed([*scope, gw.SCOPE_KB, gw.SCOPE_CUSTOMER], doctype, action)


def test_rate_limit_sliding_window() -> None:
    rl = gw.RateLimiter(2, 10)
    assert rl.check("a", 0) and rl.check("a", 1)
    assert not rl.check("a", 2)
    assert rl.check("b", 2)
    assert rl.check("a", 11)  # mốc 0 đã trượt khỏi cửa sổ
    assert rl.check("a", 11)
    with pytest.raises(RateLimitedError):
        rl.enforce("a", 11)


@given(
    st.lists(st.integers(min_value=0, max_value=100), min_size=1, max_size=40), st.integers(1, 5)
)
def test_sliding_never_exceeds_limit(times: list[int], limit: int) -> None:
    ts: tuple[int, ...] = ()
    for now in sorted(times):
        _, ts = gw.sliding_allow(ts, now, limit, 10)
        assert len(ts) <= limit


def test_appsecret_proof() -> None:
    p = gw.appsecret_proof("sec", "tok")
    assert gw.verify_appsecret_proof("sec", "tok", p)
    assert not gw.verify_appsecret_proof("sec", "tok", p[:-1] + "0")
    assert not gw.verify_appsecret_proof("", "tok", p)  # thiếu secret: đóng
    assert not gw.verify_appsecret_proof("sec", "tok", None)
    assert gw.may_link_zalo_identity(True) and not gw.may_link_zalo_identity(False)


def _a(name: str, **kw: object) -> kb.KbArticle:
    base: dict[str, object] = {
        "title": name,
        "answer": "nội dung " + name,
        "status": "published",
        "is_public": True,
        "audience": "customer",
    }
    base.update(kw)
    return kb.KbArticle(name, **base)  # type: ignore[arg-type]


def test_kb_only_published_public() -> None:
    arts = [
        _a("ok"),
        _a("draft", status="draft"),
        _a("priv", is_public=False),
        _a("int", audience="internal"),
    ]
    res = kb.search_public(arts)
    assert [a.name for a in res["items"]] == ["ok"]  # type: ignore[attr-defined]
    assert res["disclaimer"] == kb.DISCLAIMER


def test_kb_search_accent_folding_and_limits() -> None:
    arts = [_a("Đóng gói", title="Đóng gói túi"), _a("Giao hàng", title="Giao hàng nhanh")]
    res = kb.search_public(arts, q="dong goi")
    assert [a.name for a in res["items"]] == ["Đóng gói"]  # type: ignore[attr-defined]
    assert kb.clamp_page(99999, 999) == (1000, 50)
    assert kb.clamp_page(0, 0) == (1, 1)


@given(
    st.lists(
        st.tuples(
            st.sampled_from(["published", "draft"]),
            st.booleans(),
            st.sampled_from(["internal", "customer"]),
        ),
        max_size=15,
    ),
    st.text(max_size=30),
)
def test_kb_never_leaks_nonpublic(specs: list[tuple[str, bool, str]], q: str) -> None:
    arts = [_a(f"a{i}", status=s, is_public=p, audience=a) for i, (s, p, a) in enumerate(specs)]
    for it in kb.search_public(arts, q)["items"]:  # type: ignore[attr-defined]
        assert kb.is_public_article(it)
