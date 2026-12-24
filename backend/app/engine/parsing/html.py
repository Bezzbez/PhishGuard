"""Extracts text, links and forms from HTML. The HTML itself never leaves this module."""

import base64
import binascii
import re
from collections import Counter
from html.parser import HTMLParser
from typing import NamedTuple
from urllib.parse import unquote_to_bytes, urljoin

from app.engine.models import Form, Link

_VOID = frozenset(
    [
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    ]
)
_BLOCK = frozenset(
    [
        "p",
        "div",
        "br",
        "tr",
        "li",
        "table",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "blockquote",
        "section",
        "article",
        "header",
        "footer",
        "hr",
        "td",
        "th",
    ]
)
_SKIP = frozenset({"script", "style", "title", "template", "xml"})
# Browsers end an open paragraph when one of these begins, and look no further than a table cell.
_ENDS_PARAGRAPH = (_BLOCK - {"br", "tr", "td", "th", "table"}) | {
    "ul",
    "ol",
    "form",
    "center",
    "pre",
}
_PARAGRAPH_SCOPE = frozenset({"table", "td", "th", "caption", "button", "object"})
_ZERO = re.compile(r"0*(?:0|0?\.0+)(?:px|pt|r?em|%)?")
# Outlook for Windows shows the content of these comments. Others ignore it.
_OUTLOOK_ONLY = re.compile(r"(?is)\s*\[if\s([^\]]{0,200})\]>(.*?)(?:<!\[endif\]\s*)?")
_HAS_SCHEME = re.compile(r"(?i)[a-z][a-z0-9+.-]{0,30}:")
# Browsers ignore these around an address.
_EDGES = "".join(map(chr, range(0x21)))
# Hostile HTML can nest without end. Beyond this depth tags no longer change the state.
_MAX_STACK = 300


class _State(NamedTuple):
    """What an element passes on to its children."""

    gone: bool = False
    invisible: bool = False
    tiny: bool = False
    skipped: bool = False

    @property
    def hidden(self) -> bool:
        return self.gone or self.invisible or self.tiny


def _styles(style: str) -> dict[str, str]:
    """The value of each property that counts: the last one, unless another is marked important."""
    style = re.sub(r"\s+|/\*.*?\*/", "", style[:4096]).lower()
    found: dict[str, tuple[bool, str]] = {}
    for item in style.split(";"):
        name, _, value = item.partition(":")
        value, important, _ = value.partition("!important")
        if value and (important or not found.get(name, (False, ""))[0]):
            found[name] = (bool(important), value)
    return {name: value for name, (_, value) in found.items()}


def _inherit(state: _State, tag: str, attrs: dict[str, str]) -> _State:
    style = _styles(attrs.get("style", ""))
    size = style.get("font-size", "")
    tiny = state.tiny
    if _ZERO.fullmatch(size):
        tiny = True
    elif size and not size.endswith(("%", "inherit", "smaller", "larger")):
        # Newsletters set 0 on a cell and the real size inside it. A part of nothing stays nothing.
        tiny = tiny and size.endswith("em") and not size.endswith("rem")
    return _State(
        gone=state.gone
        or "hidden" in attrs
        or style.get("display") == "none"
        or any(_ZERO.fullmatch(style.get(name, "")) for name in ("opacity", "max-height")),
        invisible=style.get("visibility", "hidden" if state.invisible else "")
        in {"hidden", "collapse"},
        tiny=tiny,
        skipped=state.skipped or tag in _SKIP,
    )


class _Extractor(HTMLParser):
    def __init__(self, *, in_comment: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self._in_comment = in_comment
        self.base = ""
        self.visible: list[str] = []
        self.hidden: list[str] = []
        self.links: list[Link] = []
        self.forms: list[Form] = []
        self.images = 0
        self.remote_images = 0
        self.data_images: list[bytes] = []
        self._stack: list[tuple[str, _State]] = []
        self._open: Counter[str] = Counter()  # Tags in the stack, so closing others costs nothing.
        self._href: str | None = None
        self._link_text: list[str] = []
        self._action: str | None = None
        self._password = False

    def _image_source(self, src: str) -> None:
        kind = src[:11].lower()
        if kind.startswith(("http:", "https:", "//")):
            self.remote_images += 1
        elif kind == "data:image/":
            head, _, body = src.partition(",")
            data = unquote_to_bytes(body)
            if head.lower().endswith(";base64"):
                try:
                    data = base64.b64decode(b"".join(data.split()) + b"==")
                except binascii.Error:
                    data = b""
            self.data_images.append(data)

    def _state(self) -> _State:
        return self._stack[-1][1] if self._stack else _State()

    def _end_paragraph(self) -> None:
        for name, _ in reversed(self._stack):
            if name == "p":
                self._pop("p")
                return
            if name in _PARAGRAPH_SCOPE:
                return

    def _pop(self, tag: str) -> None:
        while self._open[tag]:
            closed = self._stack.pop()[0]
            self._open[closed] -= 1
            if closed == tag:
                return

    def _link(self, url: str, source: str, text: str = "") -> None:
        self.links.append(Link(url=url.strip(_EDGES), text=text, source=source))

    def handle_comment(self, data: str) -> None:
        found = _OUTLOOK_ONLY.fullmatch(data)
        if self._in_comment or not found or "mso" not in found[1] or "!" in found[1]:
            return
        inner = _Extractor(in_comment=True)
        inner.feed(found[2])
        inner.finish()
        state = self._state()
        if not state.skipped:
            (self.hidden if state.hidden else self.visible).extend(inner.visible)
            self.hidden.extend(inner.hidden)
        self.links += inner.links
        self.forms += inner.forms
        self.images += inner.images
        self.remote_images += inner.remote_images
        self.data_images += inner.data_images

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # When an attribute is repeated, the first one counts.
        a = {k: v or "" for k, v in reversed(attrs)}
        if tag in _ENDS_PARAGRAPH and self._open["p"]:
            self._end_paragraph()
        if tag in _BLOCK:
            self.visible.append("\n")
        if tag in {"a", "area"} and a.get("href"):
            self._close_link()
            if tag == "a":
                self._href = a["href"]
            else:
                self._link(a["href"], "html link")
        elif tag == "base":
            self.base = self.base or a.get("href", "").strip(_EDGES)
        elif tag.startswith("v:") and a.get("href"):  # A button drawn for Outlook.
            self._link(a["href"], "html link")
        elif tag == "form":
            self._close_form()
            self._action = a.get("action", "").strip(_EDGES)
        elif tag == "input" and a.get("type", "").lower() == "password":
            if self._action is None:
                self._action = ""
            self._password = True
        elif tag == "img":
            self.images += 1
            self._image_source(a.get("src", "").strip())
            if self._href is not None and a.get("alt"):
                self._link_text.append(a["alt"])
        elif tag == "meta" and a.get("http-equiv", "").lower() == "refresh":
            target = re.search(r"(?i)url\s*=\s*['\"]?([^'\"\s]+)", a.get("content", "")[:4096])
            if target:
                self._link(target[1], "meta refresh")
        elif tag == "iframe" and a.get("src"):
            self._link(a["src"], "iframe")
        if tag in _VOID or len(self._stack) >= _MAX_STACK:
            return
        self._open[tag] += 1
        self._stack.append((tag, _inherit(self._state(), tag, a)))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # HTML ignores the slash in `<div/>`, so treat it as a normal start tag.
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self._close_link()
        elif tag == "form":
            self._close_form()
        if tag in _BLOCK:
            self.visible.append("\n")
        self._pop(tag)

    def handle_data(self, data: str) -> None:
        state = self._state()
        if state.skipped:
            return
        (self.hidden if state.hidden else self.visible).append(data)
        if self._href is not None:
            self._link_text.append(data)

    def _close_link(self) -> None:
        if self._href is not None:
            text = " ".join("".join(self._link_text).split())[:500]
            self._link(self._href, "html link", text)
        self._href, self._link_text = None, []

    def _close_form(self) -> None:
        if self._action is not None:
            self.forms.append(Form(action=self._action, has_password=self._password))
        self._action, self._password = None, False

    def finish(self) -> None:
        self.close()
        self._close_link()
        self._close_form()


def _absolute(base: str, url: str) -> str:
    """Complete an address with the base of the page, as text. Nothing is looked up."""
    if not base or not url or _HAS_SCHEME.match(url) or re.match(r"[/\\]{2}", url):
        return url
    try:
        return urljoin(base, url.replace("\\", "/"))
    except ValueError:
        return url


class HtmlContent:
    """What was found in one HTML part."""

    def __init__(self, markup: str) -> None:
        parser = _Extractor()
        parser.feed(markup)
        parser.finish()
        self.text = _tidy("".join(parser.visible))
        self.hidden_text = _tidy("".join(parser.hidden))
        self.links = [
            link.model_copy(update={"url": _absolute(parser.base, link.url)})
            for link in parser.links
        ]
        self.forms = [
            form.model_copy(update={"action": _absolute(parser.base, form.action)})
            for form in parser.forms
        ]
        self.image_count = parser.images
        self.remote_images = parser.remote_images
        self.images = parser.data_images


def _tidy(text: str) -> str:
    # Zero-width characters and soft hyphens are used to break up words.
    text = re.sub("[\u00ad\u034f\u200b-\u200f\u2060\ufeff]", "", text)
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line)
