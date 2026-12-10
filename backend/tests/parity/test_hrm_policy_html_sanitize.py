from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from vita_erp.modules.hrm_comp.domain import html_sanitize as hs


def test_script_and_handlers_are_removed() -> None:
    out = hs.sanitize_html(
        '<p onclick="x()">Chào<script>alert(1)</script></p><img src=x onerror=y>'
    )
    assert (
        "script" not in out and "onclick" not in out and "onerror" not in out and "<img" not in out
    )
    assert "Chào" in out
    assert "alert" not in out  # nội dung của thẻ nguy hiểm bị bỏ hẳn


@pytest.mark.parametrize(
    "href",
    ["javascript:alert(1)", "JaVaScRiPt:x", "data:text/html,x", "vbscript:x", " java\tscript:x"],
)
def test_dangerous_href_dropped(href: str) -> None:
    out = hs.sanitize_html(f'<a href="{href}">x</a>')
    assert "javascript" not in out.lower() and "data:" not in out and "vbscript" not in out
    assert "href" not in out


def test_safe_link_gets_rel_and_target() -> None:
    out = hs.sanitize_html('<a href="https://vita.example/x" style="color:red">t</a>')
    assert 'href="https://vita.example/x"' in out
    assert 'rel="noopener noreferrer"' in out and 'target="_blank"' in out
    assert "style" not in out


def test_unbalanced_tags_are_closed_and_plain_text_wrapped() -> None:
    assert hs.sanitize_html("<p><strong>a").count("</") == 2
    assert hs.sanitize_html("dòng một\n\ndòng hai").startswith("<p>")


def test_plain_text_and_empty() -> None:
    assert hs.plain_text("<p>Xin <b>chào</b></p><ul><li>a</li></ul>").split() == [
        "Xin",
        "chào",
        "a",
    ]
    assert hs.plain_text(hs.sanitize_html("<p> </p>")).strip() == ""


def test_oversize_input_is_truncated_before_parsing() -> None:
    out = hs.sanitize_html("<p>" + "a" * (hs.MAX_HTML_BYTES * 2) + "</p>")
    assert len(out) <= hs.MAX_HTML_BYTES + 20 and out.endswith("</p>")


@settings(max_examples=120, deadline=None)
@given(st.text(max_size=400))
def test_property_idempotent_and_no_active_content(raw: str) -> None:
    once = hs.sanitize_html(raw)
    assert hs.sanitize_html(once) == once
    low = once.lower()
    assert "<script" not in low and "<iframe" not in low and "onerror" not in low


@settings(max_examples=80, deadline=None)
@given(
    st.lists(
        st.sampled_from(
            [
                "<p>",
                "</p>",
                "<b>",
                "</b>",
                "<script>",
                "</script>",
                "x",
                "<a href='javascript:1'>",
                "</a>",
                "<ul>",
                "<li>",
                "</ul>",
            ]
        ),
        max_size=30,
    )
)
def test_property_tag_soup_is_safe(parts: list[str]) -> None:
    out = hs.sanitize_html("".join(parts))
    assert "javascript" not in out.lower() and "<script" not in out.lower()
    assert out.count("<p>") + out.count("<p ") >= out.count("</p>")
