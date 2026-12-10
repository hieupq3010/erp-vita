"""Làm sạch HTML của trình soạn Chính sách: danh sách trắng thẻ/thuộc tính, hàm thuần (stdlib).

Mục tiêu: nội dung do người soạn nhập (contenteditable) không bao giờ mang XSS. Quy tắc:
- Chỉ giữ thẻ trong `ALLOWED_TAGS`; thẻ lạ bị bỏ vỏ nhưng giữ chữ bên trong, riêng
  `script/style/iframe/object/embed/...` bị bỏ cả nội dung.
- Không thuộc tính nào được giữ, trừ `href` của `<a>` (chỉ http, https, mailto, tel) và
  `colspan/rowspan` số của bảng. `<a>` luôn có `rel="noopener noreferrer"` và `target="_blank"`.
- Mọi chữ được escape lại; bản đầu ra là HTML hợp lệ, cân thẻ và idempotent
  (`sanitize(sanitize(x)) == sanitize(x)`).
- Chuỗi không có thẻ nào (chính sách cũ nhập chữ thuần) được chia đoạn theo dòng trống/xuống dòng.
"""

from __future__ import annotations

import re
from html import escape, unescape
from html.parser import HTMLParser
from typing import Final

MAX_HTML_BYTES: Final = 200_000
ALLOWED_TAGS: Final = frozenset(
    {
        "p", "br", "strong", "b", "em", "i", "u", "s", "ul", "ol", "li", "h2", "h3", "h4",
        "blockquote", "a", "hr", "table", "thead", "tbody", "tr", "th", "td", "span",
    }
)  # fmt: skip
_VOID: Final = frozenset({"br", "hr"})
_DROP_CONTENT: Final = frozenset(
    {"script", "style", "iframe", "object", "embed", "noscript", "template", "svg", "math",
     "head", "title", "form", "textarea", "select", "button", "link", "meta", "base"}
)  # fmt: skip
_SAFE_SCHEMES: Final = ("http:", "https:", "mailto:", "tel:")
_CTRL = re.compile(r"[\x00-\x1f\x7f\s]+")
_NUM = re.compile(r"^[1-9]\d?$")


def safe_href(value: str) -> str | None:
    """Trả href đã escape nếu an toàn, ngược lại None (chặn javascript:, data:, vbscript:...)."""
    raw = unescape(value).strip()
    compact = _CTRL.sub("", raw).lower()  # "java\tscript:" -> "javascript:"
    if not compact:
        return None
    if compact.startswith(("#", "/")) and not compact.startswith("//"):
        return escape(raw, quote=True)
    if compact.startswith(_SAFE_SCHEMES):
        return escape(raw, quote=True)
    return None


class _Cleaner(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.stack: list[str] = []
        self._skip = 0  # độ sâu thẻ bị bỏ cả nội dung

    # ---- thẻ mở ----
    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skip:
            if tag in _DROP_CONTENT:
                self._skip += 1
            return
        if tag in _DROP_CONTENT:
            self._skip = 1
            return
        if tag not in ALLOWED_TAGS:
            return
        if tag in _VOID:
            self.out.append(f"<{tag}>")
            return
        self.stack.append(tag)
        self.out.append(self._open(tag, attrs))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _VOID:
            self.handle_starttag(tag, attrs)
        # `<p/>` và đồng loại: HTML5 coi như thẻ mở; bỏ qua để tránh thẻ mở không đóng

    def _open(self, tag: str, attrs: list[tuple[str, str | None]]) -> str:
        if tag == "a":
            href = next((v for k, v in attrs if k == "href" and v is not None), None)
            safe = safe_href(href) if href is not None else None
            if safe is None:
                return "<a>"
            return f'<a href="{safe}" target="_blank" rel="noopener noreferrer">'
        if tag in ("td", "th"):
            extra = "".join(
                f' {k}="{v}"'
                for k, v in attrs
                if k in ("colspan", "rowspan") and v is not None and _NUM.match(v)
            )
            return f"<{tag}{extra}>"
        return f"<{tag}>"

    # ---- thẻ đóng / chữ ----
    def handle_endtag(self, tag: str) -> None:
        if self._skip:
            if tag in _DROP_CONTENT:
                self._skip -= 1
            return
        if tag not in ALLOWED_TAGS or tag in _VOID or tag not in self.stack:
            return
        while self.stack:  # đóng mọi thẻ mở dở bên trong cho cân thẻ
            top = self.stack.pop()
            self.out.append(f"</{top}>")
            if top == tag:
                break

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.out.append(escape(data, quote=False))

    def result(self) -> str:
        while self.stack:
            self.out.append(f"</{self.stack.pop()}>")
        return "".join(self.out)


_HAS_TAG = re.compile(r"<[a-zA-Z/!]")


def _plain_to_html(text: str) -> str:
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text.replace("\r\n", "\n")) if b.strip()]
    lines = ("<br>".join(escape(ln, quote=False) for ln in b.split(chr(10))) for b in blocks)
    return "".join(f"<p>{ln}</p>" for ln in lines)


def sanitize_html(raw: str) -> str:
    """HTML an toàn từ đầu vào bất kỳ. Quá `MAX_HTML_BYTES` thì cắt trước khi phân tích."""
    text = raw[:MAX_HTML_BYTES]
    if not _HAS_TAG.search(text):
        return _plain_to_html(unescape(text) if "&" in text else text)
    cleaner = _Cleaner()
    cleaner.feed(text)
    cleaner.close()
    out = cleaner.result()
    if "<" not in out:  # chỉ còn chữ trần (thẻ lạ bị bỏ): bọc đoạn như đường văn bản thuần
        return _plain_to_html(unescape(out))
    return out


def plain_text(html: str) -> str:
    """Chữ thuần của bản HTML (đếm độ dài, kiểm tra rỗng). Không giữ thẻ."""
    cleaned = sanitize_html(html)
    spaced = re.sub(r"</(p|li|h[2-4]|blockquote|tr)>|<br>|<hr>", "\n", cleaned)
    text = unescape(re.sub(r"<[^>]+>", "", spaced))
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n", text)).strip()
