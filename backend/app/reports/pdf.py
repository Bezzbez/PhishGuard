"""Draws the report as a PDF.

Only plain strings are drawn, one line at a time. reportlab's Paragraph is not used anywhere,
because it reads markup and could load what an email names.
"""

import threading
import unicodedata
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC
from functools import cache, lru_cache
from io import BytesIO
from pathlib import Path
from typing import Any, assert_never

from reportlab import rl_config  # type: ignore[import-untyped]
from reportlab.pdfbase import pdfmetrics  # type: ignore[import-untyped]
from reportlab.pdfbase.ttfonts import TTFont  # type: ignore[import-untyped]
from reportlab.pdfgen.canvas import Canvas  # type: ignore[import-untyped]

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
    Tone,
    moment,
    outline,
)
from app.reports.text import code

# A second lock on the same door: reportlab itself may not fetch anything either.
rl_config.trustedHosts = []
rl_config.trustedSchemes = []
rl_config.useA85 = 0  # Plain compressed streams, a fifth smaller.

FONTS = Path(__file__).parent / "fonts"
SANS, BOLD, MONO = "DejaVuSans", "DejaVuSans-Bold", "DejaVuSansMono"

WIDTH, HEIGHT = 595.28, 841.89  # A4
LEFT, RIGHT, TOP, BOTTOM = 54.0, WIDTH - 54, HEIGHT - 56, 62.0
FULL = RIGHT - LEFT
# A row up to this height moves to the next page as a whole. A higher one is split.
KEEP = 220.0

type Color = tuple[float, float, float]
_INK: Color = (0.08, 0.10, 0.11)
_MUTED: Color = (0.30, 0.34, 0.36)
_RULE: Color = (0.70, 0.75, 0.75)
TONES: dict[Tone, Color] = {
    "plain": _INK,
    "quiet": _MUTED,
    "low": (0.20, 0.24, 0.26),
    "medium": (0.43, 0.28, 0.00),
    "high": (0.63, 0.11, 0.07),
}


@dataclass(frozen=True)
class Style:
    font: str
    size: float
    leading: float
    color: Color = _INK
    spacing: float = 0


_BODY = Style(SANS, 9, 13.5)
_RAW = Style(MONO, 8.5, 13.5)
_QUIET = Style(SANS, 8, 13.5, _MUTED)
_STRONG = Style(BOLD, 10.5, 14.5)

# reportlab keeps fonts, and which letters each open document uses, in shared state.
_ONE_AT_A_TIME = threading.Lock()


@cache
def _widths(font: str) -> dict[int, float]:
    """Loads a font from this package, once. Returns the width of every letter it can draw."""
    # Given as bytes, so reportlab does not search the computer for it.
    loaded = TTFont(font, BytesIO((FONTS / f"{font}.ttf").read_bytes()))
    pdfmetrics.registerFont(loaded)
    return {
        char: loaded.face.getCharWidth(char) / 1000
        for char in loaded.face.charToGlyph
        if _drawn_as_stored(chr(char))
    }


def _drawn_as_stored(char: str) -> bool:
    """Marks and right-to-left letters need a layout engine to come out right."""
    return not unicodedata.category(char).startswith("M") and unicodedata.bidirectional(
        char
    ) not in {"R", "AL", "AN"}


def drawable(text: str, font: str) -> str:
    """Replace what the font cannot draw with codes such as [U+4F60]."""
    if text.isascii():
        return text
    known = _widths(font)
    return "".join(
        c if ord(c) in known or c == "\n" else code(c) for c in unicodedata.normalize("NFC", text)
    )


@lru_cache(maxsize=20_000)
def _size(word: str, font: str) -> float:
    known = _widths(font)
    return sum(known[ord(c)] for c in word)


def wrap(text: str, style: Style, width: float) -> list[str]:
    """Break text into lines. A word longer than a line is broken wherever the line ends."""
    known, spacing = _widths(style.font), style.spacing / style.size
    room = width / style.size
    blank = known[32] + spacing
    lines: list[str] = []
    for paragraph in drawable(text, style.font).split("\n"):
        current, used = "", 0.0
        for word in paragraph.split(" "):
            size = _size(word, style.font) + spacing * len(word)
            if current and used + blank + size <= room:
                current, used = f"{current} {word}", used + blank + size
                continue
            if current:
                lines.append(current)
            while size > room:
                taken, fits = 0.0, 0
                for c in word:
                    step = known[ord(c)] + spacing
                    if fits and taken + step > room:
                        break
                    taken, fits = taken + step, fits + 1
                if fits == len(word):
                    break
                lines.append(word[:fits])
                word, size = word[fits:], size - taken
            current, used = word, size
        lines.append(current)
    return lines


@dataclass(frozen=True)
class Column:
    left: float
    lines: list[str]
    style: Style


class _Pages:
    """A pen that moves down the page and starts a new one when there is no room."""

    def __init__(self, report: Report) -> None:
        self.out = BytesIO()
        self.name = f"PhishGuard report, case {report.case.number}"
        self.made = f"Made {moment(report.created_at)}"
        # Invariant, so the same report gives the same bytes. The date comes from the report.
        self.pdf: Any = Canvas(
            self.out,
            pagesize=(WIDTH, HEIGHT),
            invariant=1,
            pageCompression=1,
            initialFontName=SANS,
            lang="en",
        )
        self.pdf.setTitle(self.name)
        self.pdf.setAuthor("PhishGuard")
        self.pdf.setCreator("PhishGuard")
        self.pdf.setSubject("Investigation report")
        stamp = f"D:{report.created_at.astimezone(UTC):%Y%m%d%H%M%S}Z"
        self.pdf.setDateFormatter(lambda *_: stamp)
        self.number = 0
        self.y = 0.0
        self.new_page()

    def new_page(self) -> None:
        if self.number:
            self.pdf.showPage()
        self.number += 1
        self.y = TOP
        self.rule(BOTTOM - 14)
        foot = Style(SANS, 7.5, 10, _MUTED)
        at = BOTTOM - 27
        page = f"Page {self.number} of "
        self.write(LEFT, at, page, foot)
        # The number of pages is only known at the end. Every page points to the same drawing.
        self.pdf.saveState()
        self.pdf.translate(LEFT + self.width(page, foot), at)
        self.pdf.doForm("total")
        self.pdf.restoreState()
        self.write(LEFT + 0.5 * (FULL - self.width(self.made, foot)), at, self.made, foot)
        self.write(RIGHT - self.width(self.name, foot), at, self.name, foot)

    def finish(self) -> bytes:
        self.pdf.showPage()
        self.pdf.beginForm("total", 0, -5, 40, 12)
        self.write(0, 0, str(self.number), Style(SANS, 7.5, 10, _MUTED))
        self.pdf.endForm()
        self.pdf.save()
        return self.out.getvalue()

    @staticmethod
    def width(text: str, style: Style) -> float:
        known = _widths(style.font)
        return sum(known[ord(c)] for c in text) * style.size + style.spacing * len(text)

    def write(self, x: float, y: float, text: str, style: Style) -> None:
        self.pdf.setFont(style.font, style.size)
        self.pdf.setFillColorRGB(*style.color)
        line = self.pdf.beginText(x, y)
        if style.spacing:
            line.setCharSpace(style.spacing)
        line.textLine(text)
        if style.spacing:
            line.setCharSpace(0)
        self.pdf.drawText(line)

    def rule(self, y: float, color: Color = _RULE, thickness: float = 0.5) -> None:
        self.pdf.setStrokeColorRGB(*color)
        self.pdf.setLineWidth(thickness)
        self.pdf.line(LEFT, y, RIGHT, y)

    def space(self, height: float) -> None:
        self.y -= height

    def need(self, height: float) -> None:
        if self.y - height < BOTTOM and self.y < TOP:
            self.new_page()

    def row(self, columns: Sequence[Column], head: Sequence[Column] = ()) -> None:
        """Columns side by side. When the page is full they go on below a repeated head."""
        height = max(len(c.lines) * c.style.leading for c in columns)
        if height <= KEEP and self.y - height < BOTTOM and self.y < TOP:
            self.new_page()
            self._head(head)
        base = max(c.style.size for c in columns)
        done = [0] * len(columns)
        while True:
            lowest = self.y
            for i, column in enumerate(columns):
                y = self.y
                while done[i] < len(column.lines) and y - column.style.leading >= BOTTOM:
                    self.write(column.left, y - base, column.lines[done[i]], column.style)
                    y -= column.style.leading
                    done[i] += 1
                lowest = min(lowest, y)
            self.y = lowest
            if all(d >= len(c.lines) for d, c in zip(done, columns, strict=True)):
                return
            self.new_page()
            self._head(head)

    def _head(self, head: Sequence[Column]) -> None:
        if head:
            self.row(head)
            self.space(3)
            self.rule(self.y)
            self.space(5)

    def text(self, text: str, style: Style, left: float = LEFT) -> None:
        self.row([Column(left, wrap(text, style, RIGHT - left), style)])


def render_pdf(report: Report) -> bytes:
    with _ONE_AT_A_TIME:
        for font in (SANS, BOLD, MONO):
            _widths(font)
        pages = _Pages(report)
        for block in outline(report):
            _draw(pages, block)
        return pages.finish()


def _styled(cell: Cell) -> Style:
    style = _RAW if cell.raw else _BODY
    if cell.tone == "plain":
        return style
    return Style(style.font, style.size, style.leading, TONES[cell.tone])


def _draw(pages: _Pages, block: Block) -> None:
    match block:
        case Title():
            pages.text(block.above, Style(SANS, 11, 18, _MUTED))
            pages.text(block.text, Style(BOLD, 30, 35, spacing=-1.1))
            pages.space(16)
        case Heading(small=True):
            pages.need(135)
            pages.space(14)
            pages.text(block.text, Style(BOLD, 11.5, 19))
        case Heading():
            pages.need(150)
            pages.space(26)
            pages.text(block.text, Style(BOLD, 19, 30, spacing=-0.5))
        case Paragraph():
            pages.text(block.text, Style(SANS, 9, 13.5, TONES[block.tone]))
            pages.space(5)
        case Facts():
            _facts(pages, block.rows, LEFT)
            pages.space(8)
        case Table():
            _table(pages, block)
        case EmailStart():
            _email_start(pages, block)
        case Numbered():
            _numbered(pages, block)
        case Remark():
            pages.need(40)
            pages.rule(pages.y)
            pages.space(7)
            pages.text(block.by, _QUIET)
            pages.text(block.text, _BODY)
            pages.space(9)
        case _:
            assert_never(block)


def _facts(pages: _Pages, rows: Sequence[tuple[str, Cell]], left: float) -> None:
    middle = left + 104
    for label, cell in rows:
        style = _styled(cell)
        pages.row(
            [
                Column(left, wrap(label, _QUIET, 96), _QUIET),
                Column(middle, wrap(cell.text, style, RIGHT - middle), style),
            ]
        )
        pages.space(1.5)


def _table(pages: _Pages, table: Table) -> None:
    def columns(cells: Sequence[tuple[str, Style]]) -> Iterator[Column]:
        left = LEFT
        for (text, style), share in zip(cells, table.widths, strict=True):
            width = FULL * share / 100
            yield Column(left, wrap(text, style, width - 10), style)
            left += width

    head = list(columns([(name, _QUIET) for name in table.head]))
    pages.need(60)
    pages._head(head)
    for row in table.rows:
        pages.row(list(columns([(cell.text, _styled(cell)) for cell in row])), head)
        pages.space(3)
        pages.rule(pages.y)
        pages.space(5)
    pages.space(8)


def _email_start(pages: _Pages, start: EmailStart) -> None:
    pages.new_page()
    key = f"email-{start.number}"
    pages.pdf.bookmarkPage(key)
    pages.pdf.addOutlineEntry(f"Email {start.number}: {start.word}", key)
    color = TONES[start.tone]
    pages.text(f"Email {start.number} of {start.total}", Style(SANS, 11, 18, _MUTED))
    # As large as the page allows.
    size = min(92.0, 92 * FULL / _Pages.width(start.word, Style(BOLD, 92, 0, spacing=-5)))
    pages.text(start.word, Style(BOLD, size, size * 1.12, color, spacing=-size / 18.4))
    pages.space(8)
    middle = pages.y - 5
    pages.rule(middle, thickness=2)
    if start.score:
        pages.pdf.setStrokeColorRGB(*color)
        pages.pdf.setLineWidth(8)
        pages.pdf.line(LEFT, middle, LEFT + FULL * start.score / 100, middle)
    pages.space(14)
    small = Style(SANS, 7.5, 12, _MUTED)
    pages.pdf.setStrokeColorRGB(*_INK)
    pages.pdf.setLineWidth(0.8)
    for name, value in start.limits:
        x = LEFT + FULL * value / 100
        pages.pdf.line(x, middle + 7, x, middle - 9)
        pages.write(x + 3, middle - 13, f"{name} from {value:g}", small)
    pages.space(14)
    pages.text(start.line, _STRONG)
    pages.space(3)


def _numbered(pages: _Pages, block: Numbered) -> None:
    pages.need(96)
    pages.rule(pages.y)
    pages.space(8)
    left = LEFT + 26
    number = Style(MONO, 10.5, 14.5, _MUTED)
    points = Style(MONO, 10.5, 14.5)
    pages.row(
        [
            Column(LEFT, [str(block.number)], number),
            Column(left, wrap(block.title, _STRONG, RIGHT - left - 50), _STRONG),
            Column(RIGHT - _Pages.width(block.points, points), [block.points], points),
        ]
    )
    pages.text(block.strength, Style(SANS, 8, 13.5, TONES[block.tone]), left)
    pages.text(block.text, _BODY, left)
    pages.space(4)
    _facts(pages, block.rows, left)
    pages.space(8)
