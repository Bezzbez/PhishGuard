"""The report of a case: the same content in three formats, and nothing in it can act."""

import base64
import hashlib
import json
import re
import sys
import time
import uuid
import zlib
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditEvent, CaseEvent, Role
from app.engine.analyze import analyze
from app.reports import build, pdf, text
from app.reports.html import POLICY, STYLE, render_html
from app.reports.model import CaseFacts, Change, EmailReport, NoteItem, Report, VerdictItem
from app.reports.pdf import BOTTOM, FONTS, RIGHT, TOP, render_pdf
from app.services import reports
from tests.conftest import MakeClient, add_user, examine
from tests.helpers import email
from tests.test_cases import API, PHISHING, new_case, user_id

AT = datetime(2026, 12, 23, 14, 5, tzinfo=UTC)
FORMATS = ("html", "pdf", "json")


# --- A small PDF reader, so the tests check what a reader of the file would see ---


@dataclass(frozen=True)
class Line:
    page: int
    x: float
    y: float
    text: str


class Pdf:
    def __init__(self, data: bytes) -> None:
        self.objects: dict[int, bytes] = {}
        self.streams: dict[int, bytes] = {}
        skeleton = b""
        for number in re.finditer(rb"(?m)^(\d+) 0 obj\s", data):
            start = number.end()
            length = re.compile(
                rb"((?:(?!endobj).)*?/Length (\d+)(?:(?!endobj).)*?)stream\r?\n", re.S
            )
            found = length.match(data, start)
            head = found[1] if found else data[start : data.index(b"endobj", start)]
            self.objects[int(number[1])] = head
            skeleton += head
            if found:
                raw = data[found.end() : found.end() + int(found[2])]
                self.streams[int(number[1])] = (
                    zlib.decompress(raw) if b"FlateDecode" in head else raw
                )
        # Everything except the content of streams, where only drawing instructions can be.
        self.skeleton = skeleton + data[data.rindex(b"trailer") :]
        self.letters = self._letters()
        order = next(o for o in self.objects.values() if b"/Kids" in o and b"/Type /Pages" in o)
        kids = re.search(rb"/Kids \[(.*?)\]", order, re.S)
        assert kids
        self.pages = [int(n) for n in re.findall(rb"(\d+) 0 R", kids[1])]
        self.lines = [
            line
            for page, number in enumerate(self.pages, 1)
            for line in self._read(page, self.streams[self._reference(number, b"Contents")])
        ]

    def _reference(self, number: int, key: bytes) -> int:
        found = re.search(rb"/" + key + rb" (\d+) 0 R", self.objects[number])
        assert found, key
        return int(found[1])

    def _letters(self) -> dict[bytes, dict[int, str]]:
        fonts = {}
        for number, head in self.objects.items():
            if b"/Type /Font\n" not in head and b"/Type /Font " not in head:
                continue
            name = re.search(rb"/Name /(\S+)", head)
            assert name
            cmap = self.streams[self._reference(number, b"ToUnicode")]
            codes = re.findall(rb"<([0-9A-F]{2})> <([0-9A-F]{4,8})>", cmap)
            fonts[name[1]] = {
                int(a, 16): bytes.fromhex(b.decode()).decode("utf-16-be") for a, b in codes
            }
        return fonts

    def _read(self, page: int, stream: bytes) -> Iterator[Line]:
        font = b""
        token = re.compile(
            rb"/(\S+) [\d.]+ Tf|1 0 0 1 ([\d.-]+) ([\d.-]+) Tm|(BT)|(ET)"
            rb"|\(((?:\\.|[^\\()])*)\) Tj",
            re.S,
        )
        x, y, words = 0.0, 0.0, ""
        for t in token.finditer(stream):
            if t[1]:
                font = t[1]
            elif t[2]:
                x, y = float(t[2]), float(t[3])
            elif t[4]:
                words = ""
            elif t[5]:
                yield Line(page, x, y, words)
            elif t[6] is not None:
                words += "".join(self.letters[font][b] for b in _unescape(t[6]))

    @property
    def text(self) -> str:
        """Without the foot of each page, which would split what goes on over two pages."""
        return "\n".join(line.text for line in self.lines if line.y >= BOTTOM)

    def holds(self, wanted: str) -> bool:
        """Lines are broken to fit, so spaces and line ends are not compared."""
        return _squeeze(wanted) in _squeeze(self.text)


def _unescape(raw: bytes) -> bytes:
    known = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}

    def one(m: re.Match[bytes]) -> bytes:
        return bytes([int(m[1], 8)]) if m[1].isdigit() else known.get(m[1], m[1])

    return re.sub(rb"\\([0-7]{1,3}|.)", one, raw, flags=re.S)


def _squeeze(value: str) -> str:
    return "".join(value.split())


class Page(HTMLParser):
    def __init__(self, data: bytes) -> None:
        super().__init__()
        self.tags: set[str] = set()
        self.attributes: list[tuple[str, str]] = []
        self.text = ""
        self.inside = ""
        self.feed(data.decode())

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.add(tag)
        self.attributes += [(name, value or "") for name, value in attrs]
        self.inside = tag

    def handle_data(self, data: str) -> None:
        if self.inside != "style":
            self.text += data

    def handle_endtag(self, tag: str) -> None:
        self.inside = ""


# --- Reports made without a database ---

HOSTILE = (
    '<script>alert(1)</script><img src="file:///C:/Windows/win.ini"><img src="http://evil.test/a">'
    '<a href="javascript:alert(1)">x</a><font name="../../x.ttf">f</font></style></title>'
    ") Tj ET /Launch /URI (http://evil.test) \\ \\051 <</S/JavaScript/JS(app.alert)>> "
    "http://paypal.com.evil.test/?a=1 www.evil.com smb://host/share evil.com 192.0.2.7 "
    "a\u202egpj.exe b\u200bc\x07 &amp; {{7*7}} %s"
)


# A file name keeps its dots, because `invoice.com` is a program there.
HOSTILE_NAME = HOSTILE.replace(" evil.com 192.0.2.7", "")


def report(
    *emails: bytes,
    case: str = "A case",
    note: str = "A note",
    reason: str = "Because",
    file: str = "a.eml",
) -> Report:
    found = []
    for i, data in enumerate(emails, 1):
        result = analyze(data)
        verdict = VerdictItem(kind="phishing", author=note, given_at=AT, reason=reason)
        found.append(
            EmailReport(
                number=i,
                analysis_id=uuid.UUID(int=i),
                examined_at=AT,
                submitted_by=note,
                input_type=result.input_type,
                file_name=file,
                size=result.size,
                sha256=result.sha256,
                subject=result.email.subject,
                sender=result.email.from_,
                reply_to=result.email.reply_to,
                return_path=result.email.return_path,
                date=result.email.date,
                message_id=result.email.message_id,
                risk_class=result.risk_class,
                score=result.score,
                thresholds=result.thresholds,
                reason=result.class_reason,
                advice=build.ADVICE[result.risk_class],
                engine_version=result.versions.engine,
                rules_version=result.versions.rules_config,
                model_version=None,
                analyst_verdict="phishing",
                details=build.details_of(result, [verdict]),
            )
        )
    kept, cut = build.fit_emails(found)
    return Report(
        created_at=AT,
        created_by=note,
        case=CaseFacts(
            id=uuid.UUID(int=7),
            number=12,
            title=case,
            status="NEW",
            assignee=note,
            opened_at=AT,
            changed_at=AT,
        ),
        about=build.ABOUT,
        left_out=cut,
        emails=kept,
        notes=(NoteItem(author=note, written_at=AT, text=note),),
        history=(Change(at=AT, actor=note, what="opened the case", before=None, after=None),),
    )


def hostile_report() -> Report:
    flat = " ".join(HOSTILE.split())
    header = "=?utf-8?B?" + base64.b64encode(flat.encode()).decode() + "?="
    data = email(
        f"<p>Dear customer, verify your password now. {HOSTILE}</p>"
        f'<a href="http://1.2.3.4/{"x" * 3000}">https://www.paypal.com</a>',
        html=True,
        attachment=(HOSTILE_NAME + ".pdf.exe", b"MZ"),
        Subject=header,
        From=f"{header} <a@paypa1.test>",
        Reply_To="b@other.test",
    )
    reason = HOSTILE + "\n" + "W" * 4000
    return report(data, case=HOSTILE, note=HOSTILE, reason=reason, file=HOSTILE_NAME)


# --- What the process does while a report is drawn ---

_watched: list[str] | None = None
_ACTIONS = (
    "open", "socket.", "urllib.", "http.", "ftplib.", "subprocess.", "os.system", "os.listdir",
    "os.scandir", "glob.", "ctypes.dlopen",
)  # fmt: skip


def _hook(event: str, args: tuple[Any, ...]) -> None:
    if _watched is not None and event.startswith(_ACTIONS):
        _watched.append(f"{event} {args[0]}")


@contextmanager
def watching() -> Iterator[list[str]]:
    """Python reports every file, connection and program that is opened, whoever opens it."""
    global _watched
    if not getattr(sys, "_phishguard_watch", False):
        sys.addaudithook(_hook)  # Can never be removed, so it is added once.
        sys._phishguard_watch = True  # type: ignore[attr-defined]
    seen: list[str] = []
    _watched = seen
    try:
        yield seen
    finally:
        _watched = None


def test_the_watch_itself_works(tmp_path: Path) -> None:
    from reportlab.platypus import Paragraph  # type: ignore[import-untyped]

    (tmp_path / "a").write_text("a")
    with watching() as seen:
        (tmp_path / "a").read_text()
        # What this project must never do: give reportlab markup from an email.
        with pytest.raises(Exception, match=r"image|resource|open"):
            Paragraph(f'<img src="{tmp_path / "b.png"}" width="9" height="9"/>').wrap(99, 99)
    assert len(seen) >= 2


def test_drawing_opens_nothing_but_the_fonts() -> None:
    hostile = hostile_report()
    render_pdf(hostile)  # Python modules are loaded now, so only real work is seen below.
    pdf._widths.cache_clear()
    pdf._size.cache_clear()
    with watching() as seen:
        render_pdf(hostile)
        render_html(hostile)
        hostile.model_dump_json(by_alias=True)
    assert sorted(seen) == sorted(
        f"open {FONTS / name}.ttf" for name in (pdf.SANS, pdf.BOLD, pdf.MONO)
    )


def test_reportlab_may_not_load_anything_itself() -> None:
    from reportlab import rl_config  # type: ignore[import-untyped]
    from reportlab.lib.utils import open_for_read  # type: ignore[import-untyped]

    assert rl_config.trustedHosts == rl_config.trustedSchemes == []
    for address in ("http://127.0.0.1:9/a", "file:///C:/Windows/win.ini", "data:,x"):
        with watching() as seen, pytest.raises(OSError, match="Cannot open resource"):
            open_for_read(address)
        assert not [s for s in seen if s.startswith(("socket.connect", "socket.getaddrinfo"))]


def test_a_hostile_pdf_can_only_be_read() -> None:
    read = Pdf(render_pdf(hostile_report()))
    for name in (
        b"/URI", b"/JavaScript", b"/JS", b"/Launch", b"/EmbeddedFile", b"/OpenAction", b"/AA",
        b"/Annot", b"/AcroForm", b"/SubmitForm", b"/GoToR", b"/GoToE", b"/RichMedia", b"/Image",
        b"/Filespec", b"/XFA",
    ):  # fmt: skip
        assert not re.search(name + rb"(?![A-Za-z])", read.skeleton), name
    # The hostile text is there, as text, and did not end its string early.
    assert read.holds(") Tj ET /Launch /URI (hxxp://evil[.]test) \\ \\051")
    assert read.holds('<img src="file[:]///C:/Windows/win.ini">')
    # The title of the document does not quote the case.
    assert b"(PhishGuard report, case 12)" in read.skeleton


def test_hostile_html_is_only_text() -> None:
    data = render_html(hostile_report())
    page = Page(data)
    assert page.tags == {
        "html", "head", "meta", "title", "style", "body", "main", "p", "h1", "h2", "h3", "h4",
        "dl", "dt", "dd", "bdi", "bdo", "span", "div", "section", "header", "svg", "rect",
        "table", "thead", "tbody", "tr", "th", "td",
    }  # fmt: skip
    assert {name for name, _ in page.attributes} == {
        "lang", "charset", "http-equiv", "content", "name", "class", "dir", "scope", "width",
        "aria-label", "aria-hidden", "data-head", "viewbox", "preserveaspectratio", "x", "y",
        "height", "fill",
    }  # fmt: skip
    assert "<script>alert(1)</script>" in page.text
    assert data.count(b"<style>") == data.count(b"</style>") == 1


def test_the_html_policy_allows_only_its_own_style() -> None:
    data = render_html(report()).decode()
    digest = base64.b64encode(hashlib.sha256(STYLE.encode()).digest()).decode()
    assert f"<style>{STYLE}</style>" in data
    assert ("content", POLICY) in Page(data.encode()).attributes
    assert (
        f"default-src 'none'; style-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'"
    ) == POLICY
    assert "url(" not in STYLE
    assert "@import" not in STYLE


def test_no_format_holds_a_live_address_or_a_hidden_character() -> None:
    hostile = hostile_report()
    shown = {
        "json": hostile.model_dump_json(by_alias=True),
        "html": Page(render_html(hostile)).text,
        "pdf": Pdf(render_pdf(hostile)).text,
    }
    for kind, content in shown.items():
        flat = _squeeze(content)
        for live in ("http://", "https://", "smb://", "www.evil", "evil.com", "192.0.2.7",
                     "@paypa1.test", "1.2.3.4"):  # fmt: skip
            assert live not in flat, (kind, live)
        assert "a[U+202E]gpj.exe" in flat, kind
        assert "b[U+200B]c[U+0007]" in flat, kind
        assert not re.search("[\x00-\x09\x0b-\x1f\u200b-\u200f\u202a-\u202e\u2066-\u2069]", content)


def test_long_text_stays_on_the_page() -> None:
    long = "W" * 4900 + " " + "ж" * 90
    read = Pdf(render_pdf(report(email(Subject="S" * 900), case="T" * 200, note=long)))
    assert max(line.y for line in read.lines) <= TOP
    for line in read.lines:
        assert line.y >= BOTTOM or line.y == pytest.approx(BOTTOM - 27)
        font = pdf.MONO if line.text.startswith("WWW") and line.x > 100 else None
        if font:
            wide = pdf._Pages.width(line.text, pdf.Style(font, 8.5, 0))
            assert line.x + wide <= RIGHT + 0.1
    assert read.text.count("W") > 4900
    assert read.holds("ж" * 90)


# --- Text ---


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        ("plain", "plain"),
        ("Été à l’école, 5\u00a0€ «\u202foui\u202f»", "Été à l’école, 5\u00a0€ «\u202foui\u202f»"),
        ("invoice\u202efdp.exe", "invoice[U+202E]fdp.exe"),
        ("a\u2066b\u2069\u200e", "a[U+2066]b[U+2069][U+200E]"),
        ("x\u200c" + "\u200b" * 40, "x[U+200C][U+200B×40]"),
        ("\0\x1b[31m\x7f", "[U+0000][U+001B][31m[U+007F]"),
        ("a\u2028b\ufeff\U000e0041\u3164", "a[U+2028]b[U+FEFF][U+E0041][U+3164]"),
        ("half \ud800", "half [U+D800]"),
        ("e\u0301", "e\u0301"),
        ("a" + "\u0301" * 30, "a\u0301\u0301[U+0301×28]"),
        ("\u0338first", "[U+0338]first"),
        ("你好 مرحبا 😀", "你好 مرحبا 😀"),
        ("invoice.pdf" + " " * 60 + ".exe", "invoice.pdf[U+0020×60].exe"),
        ("a\r\nb\tc", "a b c"),
    ],
)
def test_hidden_characters_are_shown(given: str, shown: str) -> None:
    assert text.line(given) == shown
    assert text.line(shown) == shown


@pytest.mark.parametrize(
    ("given", "shown"),
    [
        ("see http://a.example.com/x?b", "see hxxp://a[.]example[.]com/x?b"),
        ("HTTPS://A.TEST", "HxxPS://A[.]TEST"),
        ("ftp://a.test www.a.com", "fxp://a[.]test www[.]a[.]com"),
        ("ldap://a.test/x", "ldap[:]//a[.]test/x"),
        ("block evil.co.uk and paypa1.test", "block evil[.]co[.]uk and paypa1[.]test"),
        ("192.0.2.7", "192[.]0[.]2[.]7"),
        ("a.b.office@mail.example.com", "a.b.office@mail[.]example[.]com"),
        ("ann@intranet.corp", "ann@intranet[.]corp"),
        ("http://a\u202eb.com", "hxxp://a[U+202E]b[.]com"),
        (
            "Version 2.0. See report.pdf, e.g. page 3.5",
            "Version 2.0. See report.pdf, e.g. page 3.5",
        ),
    ],
)
def test_addresses_cannot_become_links(given: str, shown: str) -> None:
    assert text.line(given) == shown
    assert text.block(given) == shown
    assert text.line(shown) == shown


def test_file_names_keep_their_ending() -> None:
    assert text.file_name("invoice.com") == "invoice.com"
    assert text.file_name("http://a.test/\u202ex") == "hxxp://a[.]test/[U+202E]x"


def test_long_text_is_cut_with_a_note() -> None:
    assert text.line("a" * 600) == "a" * 500 + " [… 100 more characters]"
    assert text.block("a\n\n\n\n\n\nb") == "a\n\nb"
    assert len(text.block("a\u202e" * 100_000)) < 13_000


@pytest.mark.parametrize(
    "unit",
    [" ", "\n", " \n", "\t ", "a.", "a-", "http:", "a+", "[U+", "\u202e\u200b", "a\u0301", "@a."],
)
def test_hostile_length_costs_little_time(unit: str) -> None:
    long = unit * (50_000 // len(unit)) + "!"
    started = time.process_time()
    text.line(long)
    text.file_name(long)
    text.block(long)
    assert time.process_time() - started < 3


def test_what_the_font_lacks_is_shown_as_a_code() -> None:
    for font in (pdf.SANS, pdf.BOLD, pdf.MONO):
        known = "Été œuvre ŁÓDŹ ελληνικά раураl [U+202E] “x” … €"
        assert pdf.drawable(known, font) == known
        assert pdf.drawable("你 ش e\u0301 x\u0301", font) == "[U+4F60] [U+0634] é x[U+0301]"
    read = Pdf(render_pdf(report(note="раураl ελληνικά déjà 你好")))
    assert read.holds("раураl ελληνικά déjà [U+4F60][U+597D]")


def test_the_fonts_are_the_published_files() -> None:
    # From dejavu-fonts-ttf-2.37.zip, SHA-256
    # 7576310b219e04159d35ff61dd4a4ec4cdba4f35c00e002a136f00e96a908b0a.
    expected = {
        "DejaVuSans.ttf": "7da195a74c55bef988d0d48f9508bd5d849425c1770dba5d7bfc6ce9ed848954",
        "DejaVuSans-Bold.ttf": "e6476c1b80502924294eed40894c5b18e06c181444ca953e5334262df9c27724",
        "DejaVuSansMono.ttf": "b4a6c3e4faab8773f4ff761d56451646409f29abedd68f05d38c2df667d3c582",
    }
    found = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in FONTS.glob("*.ttf")}
    assert found == expected
    assert "Permission is hereby granted" in (FONTS / "LICENSE.txt").read_text("utf-8")


# --- Layout and limits ---


def test_the_same_report_gives_the_same_file() -> None:
    first, second = (report(PHISHING, email(Subject="Été")) for _ in range(2))
    assert render_pdf(first) == render_pdf(second)
    assert render_html(first) == render_html(second)
    later = first.model_copy(update={"created_at": AT + timedelta(minutes=1)})
    # The date inside the file is the date of the report, not a made-up one.
    assert b"(D:20261223140500Z)" in render_pdf(first)
    assert b"(D:20261223140600Z)" in render_pdf(later)


def test_long_tables_go_on_with_their_head() -> None:
    small = report(email(Subject="Row")).emails[0].model_copy(update={"details": None})
    many = [small.model_copy(update={"number": i}) for i in range(1, 61)]
    read = Pdf(render_pdf(report().model_copy(update={"emails": tuple(many)})))
    pages = len(read.pages)
    for page in range(1, pages + 1):
        on_page = [line for line in read.lines if line.page == page]
        assert any(line.text == f"Page {page} of " for line in on_page)
        assert any(line.text == "PhishGuard report, case 12" for line in on_page)
    assert str(pages) in str([s for s in read.streams.values() if len(s) < 200])
    heads = [line.page for line in read.lines if line.text == "Subject and sender"]
    assert heads == list(range(1, len(heads) + 1))
    assert len(heads) >= 3
    # Each email starts a page with its class in very large letters.
    assert [line.text for line in read.lines].count("Low") == 120


def test_too_long_reports_say_what_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(build, "EMAIL_ROOM", 12_000)
    cut = report(PHISHING, PHISHING, PHISHING)
    assert [e.details is not None for e in cut.emails] == [True, False, False]
    sentence = "The findings, links, files and verdicts of 2 emails are left out"
    assert Pdf(render_pdf(cut)).holds(sentence)
    assert sentence in Page(render_html(cut)).text
    assert sentence in cut.model_dump_json()

    monkeypatch.setattr(build, "NOTE_ROOM", 700)
    notes = [NoteItem(author="Ann", written_at=AT, text=f"{i} " + "x" * 200) for i in range(9)]
    kept, said = build.fit_notes(notes)
    assert [n.text[0] for n in kept] == ["7", "8"]
    assert said[0].startswith("7 notes left out, oldest first")


def test_links_with_findings_survive_the_cut() -> None:
    body = "".join(f'<a href="https://a{i}.example.com/">a</a>' for i in range(60))
    data = email(body + '<a href="http://1.2.3.4/x">b</a>', html=True)
    details = report(data).emails[0].details
    assert details is not None
    assert details.links[0].address == "hxxp://1[.]2[.]3[.]4/x"
    assert (len(details.links), details.links_left_out) == (25, 36)


# --- The endpoint ---


def download(client: TestClient, case_id: str, kind: str) -> bytes:
    response = client.get(f"{API}/cases/{case_id}/report", params={"format": kind})
    assert response.status_code == 200, response.text
    return bytes(response.content)


def words(data: bytes, kind: str) -> str:
    """The text of a report without spaces, because each format breaks lines its own way."""
    if kind == "pdf":
        return _squeeze(Pdf(data).text)
    return _squeeze(Page(data).text if kind == "html" else data.decode())


def test_the_three_formats_say_the_same(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    analysis = examine(client, PHISHING, name="original.eml")
    case_id = new_case(client, analysis["id"], title="Fausse alerte à la banque")
    url = f"{API}/cases/{case_id}"
    client.patch(url, json={"assignee_id": user_id(db, Role.ANALYST)})
    client.patch(url, json={"status": "UNDER_REVIEW"})
    client.post(f"{url}/notes", json={"text": "Two people clicked."})
    body = {"kind": "phishing", "reason": "The bank confirmed it."}
    client.post(f"{API}/analyses/{analysis['id']}/verdicts", json=body)

    result = analysis["result"]
    wanted = ["Fausse alerte à la banque", "Two people clicked.", "The bank confirmed it.",
              "Test analyst", "original.eml", case_id, result["sha256"], result["class_reason"],
              result["versions"]["rules_config"], "assigned the case to Test analyst",
              "moved the case from New to Under review", *build.ABOUT]  # fmt: skip
    for finding in result["findings"]:
        wanted += [finding["rule_id"], finding["title"], finding["recommended_action"]]
        wanted += [text.line(e["value"]).replace('"', '\\"') for e in finding["evidence"]]
    wanted += [n["message"] for n in result["limitations"]]
    wanted += [u["defanged"] for u in result["urls"]]
    for kind in FORMATS:
        content = words(download(client, case_id, kind), kind)
        for part in wanted:
            expected = part if kind == "json" else part.replace('\\"', '"')
            assert _squeeze(expected) in content, (kind, part)

    data = json.loads(download(client, case_id, "json"))
    assert data["schema"] == "phishguard.case-report/1"
    assert data["emails"][0]["score"] == result["score"]
    assert data["emails"][0]["details"]["authentication"]["verified_dkim"] == []
    # Personal data the case does not need.
    for kind in FORMATS:
        content = words(download(client, case_id, kind), kind)
        assert "sam@example" not in content
        assert "analyst@example" not in content


def test_the_report_is_a_download_and_is_audited(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    case_id = new_case(client, title='ZEBRA"; filename="x.exe')
    types = {
        "html": "text/html; charset=utf-8",
        "pdf": "application/pdf",
        "json": "application/json",
    }
    for kind, media_type in types.items():
        response = client.get(f"{API}/cases/{case_id}/report?format={kind}")
        assert response.headers["content-type"] == media_type
        assert response.headers["content-disposition"] == (
            f'attachment; filename="phishguard-case-1.{kind}"'
        )
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert b"ZEBRA" in response.content or kind == "pdf"
    events = db.scalars(select(AuditEvent).where(AuditEvent.action == "case.report_created"))
    assert [(e.object_type, e.object_id, e.details) for e in events] == [
        ("case", case_id, {"format": kind}) for kind in types
    ]
    for query in ("", "?format=docx", "?format="):
        assert client.get(f"{API}/cases/{case_id}/report{query}").status_code == 422


def test_a_viewer_gets_only_their_case(make_client: MakeClient, db: Session) -> None:
    analyst, viewer = make_client(Role.ANALYST), make_client(Role.VIEWER)
    other = add_user(db, Role.VIEWER, "other@example.com")
    other.name = "Quentin Hidden"
    db.commit()
    analysis = examine(analyst, email(Subject="Shared"))["id"]
    case_id = new_case(analyst, analysis, title="Open")
    secret = new_case(analyst, analysis, title="SECRET")
    url = f"{API}/cases/{case_id}"
    assert viewer.get(f"{url}/report?format=json").status_code == 404
    for person in (user_id(db, Role.VIEWER), str(other.id)):
        assert analyst.post(f"{url}/shares", json={"user_id": person}).status_code == 204

    assert viewer.get(f"{API}/cases/{secret}/report?format=json").status_code == 404
    for client in (viewer, analyst):
        for kind in FORMATS:
            content = words(download(client, case_id, kind), kind)
            assert "Shared" in content
            for hidden in ("SECRET", secret, "Quentin", "sharedthecase"):
                assert hidden not in content
    # It names whoever made it.
    assert json.loads(download(viewer, case_id, "json"))["created_by"] == "Test viewer"
    analyst.delete(f"{url}/shares/{user_id(db, Role.VIEWER)}")
    assert viewer.get(f"{url}/report?format=pdf").status_code == 404
    # A refused report is not in the audit log.
    made = select(AuditEvent).where(AuditEvent.action == "case.report_created")
    assert len(list(db.scalars(made))) == 7


def test_many_notes_do_not_push_out_the_status(make_client: MakeClient, db: Session) -> None:
    client = make_client(Role.ANALYST)
    case_id = new_case(client)
    client.patch(f"{API}/cases/{case_id}", json={"status": "UNDER_REVIEW"})
    for _ in range(250):
        db.add(CaseEvent(case_id=uuid.UUID(case_id), at=AT, action="note_added", details={}))
    db.commit()
    history = json.loads(download(client, case_id, "json"))["history"]
    assert [(h["before"], h["after"]) for h in history] == [(None, None), ("NEW", "UNDER_REVIEW")]


def test_an_empty_case_has_a_report(make_client: MakeClient) -> None:
    client = make_client(Role.ANALYST)
    case_id = new_case(client)
    for kind in FORMATS:
        assert download(client, case_id, kind)
    assert "Thereisnoemailinthiscase." in words(download(client, case_id, "pdf"), "pdf")


def test_only_a_few_reports_are_made_at_once(make_client: MakeClient) -> None:
    client = make_client(Role.ANALYST)
    url = f"{API}/cases/{new_case(client)}/report?format=json"
    held = 0
    try:
        while reports._PLACES.acquire(blocking=False):
            held += 1
        refused = client.get(url)
        assert refused.status_code == 429
        assert int(refused.headers["retry-after"]) > 0
    finally:
        for _ in range(held):
            reports._PLACES.release()
    # A failed attempt gives its place back.
    for _ in range(held + 1):
        missing = client.get(f"{API}/cases/{uuid.uuid4()}/report?format=json")
        assert missing.status_code == 404
    assert client.get(url).status_code == 200


@pytest.mark.parametrize("render", [render_html, render_pdf])
def test_unverified_sender_checks_never_read_as_passed(render: Any) -> None:
    claimed = email("Lunch?", Authentication_Results="mx.test; spf=pass x=y")
    kind = "html" if render is render_html else "pdf"
    data = render(report(claimed))
    content = words(data.encode() if isinstance(data, str) else data, kind)
    assert _squeeze("Low means the rules found little or nothing.") in content
    assert _squeeze("It does not mean the email is safe.") in content
    assert _squeeze("so they count as not checked") in content
    assert _squeeze("Claimed: PASS.") in content
    assert content.count("PASS") == 1
