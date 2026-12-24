"""Draws the report as one HTML file that loads nothing and runs nothing."""

import base64
import hashlib
from html import escape
from typing import assert_never

from app.reports.model import Report
from app.reports.outline import (
    Block,
    Cell,
    EmailStart,
    Facts,
    Heading,
    Numbered,
    Paragraph,
    Remark,
    Table,
    Title,
    outline,
)


class Markup(str):
    """Text that is already HTML. Only `tag` makes it, and `tag` escapes everything else."""

    __slots__ = ()


def tag(name: str, *children: str, **attributes: str | int) -> Markup:
    # A trailing underscore allows Python words, such as class_.
    extra = "".join(
        f' {key.rstrip("_").replace("_", "-")}="{escape(str(value))}"'
        for key, value in attributes.items()
    )
    inner = "".join(c if isinstance(c, Markup) else escape(c) for c in children)
    return Markup(f"<{name}{extra}>{inner}</{name}>")


STYLE = """
:root{color-scheme:light;--ink:#14191c;--muted:#4c575d;--line:#b4bebf;--low:#333c42;
--medium:#6e4700;--high:#a11d12}
*{box-sizing:border-box}
body{margin:0;background:#e8ecec;color:var(--ink);font:16px/1.5 system-ui,sans-serif;
overflow-wrap:anywhere}
main{max-width:860px;margin:0 auto;padding:56px 24px 96px}
h1{font-size:clamp(34px,7vw,60px);line-height:1.02;letter-spacing:-.045em;margin:4px 0 32px}
h2{font-size:30px;letter-spacing:-.03em;line-height:1.1;margin:64px 0 12px}
h3{font-size:18px;letter-spacing:-.01em;margin:36px 0 8px}
h4{font-size:17px;line-height:1.35;margin:0;flex:1}
p{margin:10px 0;max-width:68ch}
.above{color:var(--muted);margin:0}
.low{color:var(--low)}.medium{color:var(--medium)}.high{color:var(--high)}.quiet{color:var(--muted)}
.email{border-top:3px solid var(--ink);margin-top:88px;padding-top:12px}
.word{font-size:clamp(60px,17vw,144px);line-height:.9;letter-spacing:-.06em;font-weight:720;
margin:20px 0 28px;overflow-wrap:normal}
.word.long{font-size:clamp(36px,9vw,80px)}
svg{display:block;width:100%;height:14px}
.limits{color:var(--muted);font-size:14px;margin:6px 0 0}
dl{display:grid;grid-template-columns:minmax(96px,150px) minmax(0,1fr);gap:5px 16px;margin:18px 0}
dt{color:var(--muted);font-size:14px;line-height:24px}
dd{margin:0}
bdo{font-family:ui-monospace,Consolas,monospace;font-size:14px}
bdi,bdo{white-space:pre-line}
table{width:100%;border-collapse:collapse;table-layout:fixed;margin:12px 0 18px}
th{color:var(--muted);font-weight:400;font-size:14px}
th,td{text-align:left;vertical-align:top;padding:8px 12px 8px 0;border-bottom:1px solid var(--line)}
.finding{border-top:1px solid var(--line);padding:18px 0 6px}
.top{display:flex;gap:16px;align-items:baseline}
.remark{border-top:1px solid var(--line);padding:14px 0}
.remark p{margin:0 0 4px;white-space:pre-wrap}
@media (max-width:620px){thead{display:none}table,tbody,tr,td{display:block}
tr{border-bottom:1px solid var(--line);padding:10px 0}
td{display:grid;grid-template-columns:96px minmax(0,1fr);gap:16px;border:0;padding:2px 0}
td::before{content:attr(data-head);color:var(--muted);font-size:14px;line-height:24px}
dl{grid-template-columns:96px minmax(0,1fr)}}
@media print{body{background:#fff;font-size:10.5pt}main{max-width:none;padding:0}
.email{break-before:page;margin-top:0}h2,h3,h4,.top{break-after:avoid}tr{break-inside:avoid}}
"""
_STYLE_HASH = base64.b64encode(hashlib.sha256(STYLE.encode()).digest()).decode()
# Nothing may load, run or be sent. Only the style sheet above is allowed, by its hash.
POLICY = (
    f"default-src 'none'; style-src 'sha256-{_STYLE_HASH}'; base-uri 'none'; form-action 'none'"
)


def render_html(report: Report) -> bytes:
    page = tag(
        "html",
        tag(
            "head",
            Markup('<meta charset="utf-8">'),
            Markup(f'<meta http-equiv="Content-Security-Policy" content="{escape(POLICY)}">'),
            Markup('<meta name="referrer" content="no-referrer">'),
            Markup('<meta name="viewport" content="width=device-width, initial-scale=1">'),
            # Phones must not turn numbers and addresses into links either.
            Markup(
                '<meta name="format-detection" '
                'content="telephone=no, email=no, address=no, date=no, url=no">'
            ),
            tag("title", f"PhishGuard report, case {report.case.number}"),
            Markup(f"<style>{STYLE}</style>"),
        ),
        tag("body", tag("main", *(_block(b) for b in outline(report)))),
        lang="en",
    )
    return f"<!DOCTYPE html>\n{page}\n".encode()


def _cell(cell: Cell) -> Markup:
    # Both elements stop text from changing the direction of its neighbours. <bdo> also keeps
    # right-to-left letters in the order they are stored, which matters for addresses.
    text = tag("bdo", cell.text, dir="ltr") if cell.raw else tag("bdi", cell.text)
    return text if cell.tone == "plain" else tag("span", text, class_=cell.tone)


def _facts(rows: tuple[tuple[str, Cell], ...]) -> Markup:
    return tag(
        "dl", *(m for label, cell in rows for m in (tag("dt", label), tag("dd", _cell(cell))))
    )


def _block(block: Block) -> Markup:
    match block:
        case Title():
            above = tag("p", "PhishGuard report. ", block.above, class_="above")
            return Markup(above + tag("h1", tag("bdi", block.text)))
        case Heading():
            return tag("h3" if block.small else "h2", block.text)
        case Paragraph():
            return tag("p", tag("bdi", block.text), class_=block.tone)
        case Facts():
            return _facts(block.rows)
        case Table():
            return _table(block)
        case EmailStart():
            return _email_start(block)
        case Numbered():
            return tag(
                "section",
                tag(
                    "div",
                    tag("span", str(block.number), class_="quiet"),
                    tag("h4", tag("bdi", block.title)),
                    tag("span", block.points),
                    class_="top",
                ),
                tag("p", tag("bdi", block.strength), class_=block.tone),
                tag("p", tag("bdi", block.text)),
                _facts(block.rows),
                class_="finding",
            )
        case Remark():
            return tag(
                "div",
                tag("p", tag("bdi", block.text)),
                tag("p", tag("bdi", block.by), class_="quiet"),
                class_="remark",
            )
        case _:
            assert_never(block)


def _table(table: Table) -> Markup:
    # Width attributes, because the policy blocks style attributes.
    head = (
        tag("th", name, scope="col", width=f"{width}%")
        for name, width in zip(table.head, table.widths, strict=True)
    )
    rows = (
        tag(
            "tr",
            *(
                # Phones show each row as a list, with the name of the column beside the value.
                tag("td", _cell(cell), data_head=name)
                for name, cell in zip(table.head, row, strict=True)
            ),
        )
        for row in table.rows
    )
    return tag(
        "table",
        tag("thead", tag("tr", *head)),
        tag("tbody", *rows),
        aria_label=table.name,
    )


def _email_start(start: EmailStart) -> Markup:
    limits = ", ".join(f"{name} from {value:g}" for name, value in start.limits)
    ruler = tag(
        "svg",
        tag("rect", y=5, width=100, height=4, fill="#b4bebf"),
        tag("rect", y=3, width=start.score, height=8, fill="currentColor"),
        *(
            tag("rect", x=f"{value:g}", width="0.3", height=14, fill="#14191c")
            for _, value in start.limits
        ),
        viewBox="0 0 100 14",
        preserveAspectRatio="none",
        aria_hidden="true",
        class_=start.tone,
    )
    long = " long" if len(start.word) > 8 else ""
    return tag(
        "header",
        tag("p", f"Email {start.number} of {start.total}", class_="above"),
        tag("h2", start.word, class_=f"word {start.tone}{long}"),
        ruler,
        tag("p", start.line),
        tag("p", f"{limits}.", class_="limits"),
        class_="email",
    )
