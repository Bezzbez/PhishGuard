import hashlib
import io
import struct
import time
from collections.abc import Sequence
from datetime import UTC, datetime

import olefile  # type: ignore[import-untyped]
import oxmsg
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.engine.analyze import analyze
from app.engine.headers.dkim import KeyAnswer
from app.engine.models import Limits, ParsedEmail
from app.engine.parsing import outlook
from app.engine.parsing.outlook import Converted, decompress_rtf, is_msg, msg_to_email, rtf_to_html
from app.engine.parsing.parser import NotAnEmailError, parse_email
from tests import msg_builder as mb
from tests.msg_builder import attachment, compound_file, compress_rtf, message, msg

LIMITS = Limits()
TRANSPORT = (
    "Received: from a.example.org by mx.example.com; Tue, 08 Dec 2026 09:15:04 +0000\r\n"
    "Authentication-Results: mx.example.com;\r\n\tspf=pass smtp.mailfrom=example.org\r\n"
    "From: Morgan Diaz <morgan@example.org>\r\n"
    "To: Sam Lee <sam@example.com>\r\n"
    "Subject: Thursday\r\n"
    "Message-ID: <1@example.org>\r\n"
    "MIME-Version: 1.0\r\n"
    'Content-Type: multipart/alternative;\r\n\tboundary="old"\r\n'
    "Content-Transfer-Encoding: 7bit\r\n"
    "X-Last: yes\r\n\r\n"
)
HTML_RTF = (
    rb"{\rtf1\ansi\ansicpg1252\fromhtml1 \deff0{\fonttbl{\f0\fswiss Arial;}"
    rb"{\f1\fswiss\fcharset204 Arial;}}{\colortbl\red0\green0\blue0;}"
    rb"{\*\htmltag64 <p>}\htmlrtf {\htmlrtf0 Hi "
    rb'{\*\htmltag84 <a href="https://login.example.net/x?a=1&amp;b=2">}'
    rb"\htmlrtf {\field{\*\fldinst{HYPERLINK " + rb'"https://other.test/"' + rb"}}{\fldrslt "
    rb"\htmlrtf0 open \{it\}\htmlrtf }}\htmlrtf0 {\*\htmltag92 </a>}"
    rb"{\*\mhtmltag84 <a href=" + rb'"https://rewritten.test/">}' + rb"{\f1 \'cf\'f0} \u8364?"
    rb"\u-10179?\u-8704?{\*\htmltag72 </p>}\htmlrtf }\htmlrtf0}"
)


def convert(props: dict[int, mb.Value], attachments: Sequence[mb.Tree] = ()) -> Converted:
    return msg_to_email(msg({mb.HEADERS: TRANSPORT, **props}, (), attachments), LIMITS)


def parse(converted: Converted) -> ParsedEmail:
    return parse_email(converted.data)


def codes(converted: Converted) -> set[str]:
    return {w.code for w in converted.warnings}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- The test writer, checked with two independent readers ---


def test_other_libraries_read_the_test_files() -> None:
    inner = message({mb.SUBJECT: "Inner"}, embedded=True)
    big = bytes(range(256)) * 300
    raw = msg(
        {mb.SUBJECT: "Hello", mb.BODY: "Text", mb.HEADERS: TRANSPORT, mb.HTML: b"<p>x</p>"},
        [{mb.NAME: "Sam", mb.SMTP: "sam@example.com", mb.ADDRESS: "sam@example.com"}],
        [attachment("big.bin", big), attachment("mail", inner), attachment("s.txt", b"small")],
    )
    found = oxmsg.Message.load(raw)
    assert (found.subject, found.body, found.html_body) == ("Hello", "Text", "<p>x</p>")
    assert found.message_headers["Message-ID"] == "<1@example.org>"
    assert [r.email_address for r in found.recipients] == ["sam@example.com"]
    assert found.attachments[0].file_bytes == big
    assert found.attachments[2].file_bytes == b"small"

    ole = olefile.OleFileIO(io.BytesIO(raw), raise_defects=olefile.DEFECT_INCORRECT)
    path = "__attach_version1.0_#00000001/__substg1.0_3701000D/__substg1.0_0037001F"
    assert ole.openstream(path).read().decode("utf-16-le") == "Inner"


def test_file_large_enough_for_extra_allocation_sectors() -> None:
    big = hashlib.sha256(b"seed").digest() * 250_000
    raw = msg({mb.HEADERS: TRANSPORT}, (), [attachment("big.bin", big)])
    assert oxmsg.Message.load(raw).attachments[0].file_bytes == big
    assert parse(msg_to_email(raw, LIMITS)).attachments[0].sha256 == sha(big)


# --- Headers ---


def test_original_headers_are_kept_without_the_mime_ones() -> None:
    result = convert({mb.BODY: "Hi Sam", mb.SUBJECT: "Ignored"})
    mail = parse(result)
    assert mail.subject == "Thursday"
    assert mail.from_[0].address == "morgan@example.org"
    assert "spf=pass" in mail.header("Authentication-Results")[0]
    assert mail.header("X-Last") == ["yes"]
    assert len(mail.header("Content-Type")) == 1
    assert mail.text.strip() == "Hi Sam"
    assert codes(result) == {"msg_reconstructed"}
    assert "DKIM" in result.warnings[0].message
    assert not result.truncated


def test_text_after_the_original_headers_is_not_read_as_headers() -> None:
    mail = parse(convert({mb.HEADERS: TRANSPORT + "--old\r\nX-Part: 1\r\n\r\nReply-To: a@b.test"}))
    assert not mail.header("X-Part")
    assert not mail.reply_to


def test_headers_from_outlook_properties() -> None:
    raw = msg(
        {
            mb.SUBJECT: "Überweisung fällig",
            mb.FROM_NAME: "Zoë, Büro",
            mb.FROM_TYPE: "EX",
            mb.FROM_ADDRESS: "/O=EXAMPLE/CN=ZOE",
            mb.FROM_SMTP: "zoe@example.org",
            mb.SUBMITTED: datetime(2026, 12, 8, 9, 15, tzinfo=UTC),
            mb.MESSAGE_ID: "<2@example.org>",
            mb.BODY: "Hallo",
        },
        [
            {
                mb.ROLE: 1,
                mb.NAME: 'Sam "S" Lee',
                mb.ADDRESS_TYPE: "SMTP",
                mb.ADDRESS: "sam@example.com",
            },
            {mb.ROLE: 2, mb.NAME: "Kim", mb.ADDRESS_TYPE: "EX", mb.ADDRESS: "/O=X/CN=KIM@X"},
            {mb.ROLE: 3, mb.NAME: "Hidden", mb.SMTP: "hidden@example.com"},
        ],
    )
    result = msg_to_email(raw, LIMITS)
    mail = parse(result)
    assert mail.subject == "Überweisung fällig"
    assert [(a.display, a.address) for a in mail.from_] == [("Zoë, Büro", "zoe@example.org")]
    assert [(a.display, a.address) for a in mail.to] == [('Sam "S" Lee', "sam@example.com")]
    assert mail.header("Cc") == ['"Kim" <>']
    assert mail.date == "Tue, 08 Dec 2026 09:15:00 +0000"
    assert mail.message_id == "<2@example.org>"
    assert codes(result) == {"msg_reconstructed", "msg_no_headers"}
    assert b"hidden@" not in result.data
    assert b"/O=" not in result.data


def test_unknown_sender_address_is_not_invented() -> None:
    result = msg_to_email(
        msg({mb.FROM_NAME: "Ann", mb.FROM_TYPE: "EX", mb.FROM_ADDRESS: "/O=X/CN=ANN@X"}), LIMITS
    )
    sender = parse(result).from_[0]
    assert (sender.display, sender.address) == ("Ann", "")
    assert "msg_no_sender_address" in codes(result)


def test_sent_on_behalf_of_someone() -> None:
    mail = parse(
        msg_to_email(
            msg(
                {
                    mb.FROM_NAME: "Assistant",
                    mb.FROM_SMTP: "assistant@example.org",
                    mb.ON_BEHALF_NAME: "Boss",
                    mb.ON_BEHALF_SMTP: "boss@example.org",
                }
            ),
            LIMITS,
        )
    )
    assert mail.from_[0].address == "boss@example.org"
    assert "assistant@example.org" in mail.header("Sender")[0]


@pytest.mark.parametrize("breaker", ["\r\n", "\n", "\r", "\u2028", "\x85", "\r\n\r\n"])
def test_properties_cannot_add_headers(breaker: str) -> None:
    evil = f"x{breaker}Reply-To: evil@evil.test"
    raw = msg(
        {
            mb.SUBJECT: evil,
            mb.FROM_NAME: evil,
            mb.FROM_SMTP: f"a@example.org{breaker}Reply-To: evil@evil.test",
            mb.MESSAGE_ID: evil,
        },
        [{mb.ROLE: 1, mb.NAME: evil, mb.SMTP: "a@example.com>, <b@evil.test"}],
        [
            attachment(
                evil, b"x", content_id=evil, mime=f"text/plain{breaker}Reply-To: evil@evil.test"
            )
        ],
    )
    mail = parse(msg_to_email(raw, LIMITS))
    assert not mail.reply_to
    assert len(mail.to) == 1
    assert len(mail.attachments) == 1
    assert "Reply-To" in mail.subject


def test_eight_bit_strings_use_the_message_code_page() -> None:
    raw = msg({mb.SUBJECT: "Привет", mb.BODY: "Мир", 0x3FFD: 1251}, unicode=False)
    mail = parse(msg_to_email(raw, LIMITS))
    assert (mail.subject, mail.text.strip()) == ("Привет", "Мир")


# --- Bodies ---


def test_html_body_uses_its_code_page() -> None:
    page = '<p>Привет <a href="https://login.example.net/">вход</a></p>'
    result = convert({mb.HTML: page.encode("koi8-r"), mb.CODEPAGE: 20866, mb.BODY: "Привет вход"})
    mail = parse(result)
    assert mail.text.startswith("Привет")
    assert [(link.url, link.text) for link in mail.links] == [
        ("https://login.example.net/", "вход")
    ]


def test_html_body_stored_as_text() -> None:
    mail = parse(convert({mb.HTML: '<a href="https://example.net/ü">é</a>'}))
    assert [(link.url, link.text) for link in mail.links] == [("https://example.net/ü", "é")]


def test_html_hidden_in_compressed_rtf() -> None:
    result = convert({mb.RTF: compress_rtf(HTML_RTF)})
    mail = parse(result)
    assert [link.url for link in mail.links] == ["https://login.example.net/x?a=1&b=2"]
    assert mail.links[0].text == "open {it}"
    assert mail.text == "Hi open {it}Пр €😀"
    assert not result.truncated


def test_plain_rtf_keeps_text_and_links() -> None:
    rtf = (
        rb"{\rtf1\ansi{\fonttbl{\f0 Arial;}}{\*\generator secret;}Dear \b Sam\b0 , 1 < 2\par "
        rb'{\field{\*\fldinst {HYPERLINK "https://login.example.net/?a=1&b=2"}}'
        rb"{\fldrslt {\ul www.example.com}}} bye\par}"
    )
    mail = parse(convert({mb.RTF: compress_rtf(rtf), mb.BODY: "Dear Sam, 1 < 2 bye"}))
    assert [(link.url, link.text) for link in mail.links] == [
        ("https://login.example.net/?a=1&b=2", "www.example.com")
    ]
    assert mail.text == "Dear Sam, 1 < 2\nwww.example.com bye"


def test_example_from_the_rtf_encapsulation_specification() -> None:
    # Shortened from MS-OXRTFEX section 3.1.
    rtf = (
        rb"{\rtf1\ANSI\ansicpg1251\fromhtml1 \deff0"
        rb"{\fonttbl {\f0\fmodern Courier New;}{\f1\fswiss Arial;}{\f2\fswiss\fcharset0 Arial;}}"
        rb"{\colortbl\red0\green0\blue0;\red0\green0\blue255;}{\*\htmltag64}"
        rb"\uc1\pard\plain\deftab360 \f0\fs24{\*\htmltag <body>\par <p\par class=" + rb'"M">}'
        rb"{\htmlrtf \f1 \htmlrtf0 Note. {\*\htmltag <b>}{\htmlrtf \b \htmlrtf0 bold"
        rb"{\*\htmltag </b>}} \htmlrtf\par\htmlrtf0}\htmlrtf \par \htmlrtf0"
        rb"{\*\htmltag </p>\par <p>}"
        rb"{\htmlrtf \f1 \htmlrtf0 {\*\htmltag &nbsp;}\htmlrtf \'a0\htmlrtf0 {\*\htmltag &lt;}"
        rb"\htmlrtf <\htmlrtf0 \{\}\\{\*\htmltag <br>\par}\htmlrtf\line\htmlrtf0}{\*\htmltag </p>}}"
    )
    assert rtf_to_html(rtf) == (
        '<body>\r\n<p\r\nclass="M">Note. <b>bold</b> </p>\r\n<p>&nbsp;&lt;{}\\<br>\r\n</p>'
    )


@pytest.mark.parametrize(
    ("packed", "expected"),
    [
        (  # MS-OXRTFCP section 3.1.1
            "2d0000002b0000004c5a4675f1c5c7a703000a00726370673132354232"
            "0af32068656c090020627705b06c647d0a800fa0",
            b"{\\rtf1\\ansi\\ansicpg1252\\pard hello world}\r\n",
        ),
        (  # MS-OXRTFCP section 3.1.2: a reference that overlaps the write position
            "1a0000001c0000004c5a4675e2d44b51410004205758595a0d6e7d010eb0",
            b"{\\rtf1 WXYZWXYZWXYZWXYZWXYZ}",
        ),
    ],
)
def test_published_compression_examples(packed: str, expected: bytes) -> None:
    # The first number of the header is the compressed size, the second the original one.
    assert decompress_rtf(bytes.fromhex(packed), 10_000) == (expected, True)
    damaged = bytes.fromhex(packed)[:-1]
    assert not decompress_rtf(damaged, 10_000)[1]


def test_uncompressed_rtf_container() -> None:
    raw = struct.pack("<II4sI", 18, 6, b"MELA", 0) + b"{\\rtf}"
    assert decompress_rtf(raw, 100) == (b"{\\rtf}", True)


def test_damaged_rtf_is_reported() -> None:
    result = convert({mb.RTF: compress_rtf(HTML_RTF)[:-60]})
    assert "msg_rtf_damaged" in codes(result)
    assert result.truncated
    assert parse(result).links


def test_body_size_is_limited() -> None:
    small = Limits(max_text_chars=100)
    for props in ({mb.HTML: b"<p>" + b"a" * 9000}, {mb.BODY: "a" * 9000},
                  {mb.RTF: compress_rtf(b"{\\rtf1 " + b"a" * 9000)}):  # fmt: skip
        result = msg_to_email(msg({mb.HEADERS: TRANSPORT, **props}), small)
        assert result.truncated
        assert "body_too_long" in codes(result)
        assert len(result.data) < 5000


@pytest.mark.parametrize(
    "rtf",
    [
        b"{\\rtf1 " + b"{" * 900_000,
        b"{\\rtf1 " + b"\\u8364?" * 140_000,
        b"{\\rtf1\\fromhtml1 " + b"{\\*\\htmltag <a>}" * 60_000,
        b"{\\rtf1 " + b'{\\field{\\fldinst HYPERLINK "a"}' * 30_000,
        b"{\\rtf1 " + b"\\'" * 450_000,
    ],
)
def test_hostile_rtf_takes_linear_time(rtf: bytes) -> None:
    start = time.perf_counter()
    rtf_to_html(rtf)
    assert time.perf_counter() - start < 10


# --- Attachments ---


def test_attachments_keep_their_exact_bytes() -> None:
    files = {"Rechnung für Sam.pdf": b"%PDF\r\n\n\r\0" * 900, "a.exe": b"MZ\x90", "leer.txt": b""}
    trees = [attachment(name, data, mime="application/pdf") for name, data in files.items()]
    trees.append(
        attachment("logo.png", b"\x89PNG", mime="image/png", content_id="logo@example.org")
    )
    trees.append(attachment("", b"x", short_name="SHORT~1.DOC"))
    mail = parse(convert({mb.BODY: "Hi"}, trees))
    assert {a.filename: (a.size, a.sha256) for a in mail.attachments[:3]} == {
        name: (len(data), sha(data)) for name, data in files.items()
    }
    assert mail.attachments[0].declared_type == "application/pdf"
    assert [a.inline for a in mail.attachments] == [False, False, False, True, False]
    assert mail.attachments[4].filename == "SHORT~1.DOC"
    assert mail.text.strip() == "Hi"


def test_html_attachment_is_not_mistaken_for_the_body() -> None:
    page = b'<form action="https://evil.test/"><input type=password></form>'
    mail = parse(convert({mb.BODY: "See file"}, [attachment("", page, mime="text/html")]))
    assert not mail.forms
    assert mail.attachments[0].sha256 == sha(page)


def test_attached_messages() -> None:
    deepest = message({mb.HEADERS: TRANSPORT.replace("Thursday", "Deepest")}, embedded=True)
    inner = message(
        {
            mb.SUBJECT: "Inner",
            mb.FROM_SMTP: "in@example.net",
            mb.HTML: b'<a href="https://inner.example.net/">x</a>',
        },
        (),
        [attachment("deep.msg", deepest), attachment("a.bin", b"123")],
        embedded=True,
    )
    result = convert({mb.BODY: "See attached"}, [attachment("mail.msg", inner)])
    mail = parse(result)
    assert [(e.subject, e.sender) for e in mail.embedded] == [("Inner", "<in@example.net>")]
    nested = parse_email(result.data, embedded_index=0)
    assert nested.links[0].url == "https://inner.example.net/"
    assert nested.attachments[0].sha256 == sha(b"123")
    assert nested.embedded[0].subject == "Deepest"
    assert "msg_no_headers" not in codes(result)
    assert "msg_embedded_no_headers" in codes(result)


def test_attached_eml_file_is_read_as_a_message() -> None:
    eml = b"From: a@example.net\r\nSubject: Forwarded\r\n\r\nHi"
    result = convert({}, [attachment("x.eml", eml, mime="message/rfc822")])
    assert parse(result).embedded[0].subject == "Forwarded"
    # A misleading type must not hide a program.
    result = convert({}, [attachment("x.exe", b"MZ", mime="message/rfc822")])
    assert parse(result).attachments[0].sha256 == sha(b"MZ")


@pytest.mark.parametrize("method", [2, 3, 4, 6, 7])
def test_linked_and_ole_attachments_are_listed_but_not_opened(method: int) -> None:
    data: mb.Tree = {"CONTENTS": b"secret"}
    result = convert(
        {mb.BODY: "Hi"}, [attachment("plan.doc", data if method == 6 else b"", method=method)]
    )
    assert [(a.filename, a.size) for a in parse(result).attachments] == [("plan.doc", 0)]
    assert "msg_attachment_not_read" in codes(result)
    assert result.truncated


def test_attached_contact_is_listed_but_not_read() -> None:
    contact = message({mb.CLASS: "IPM.Contact"}, embedded=True)
    result = convert({mb.BODY: "Hi"}, [attachment("Ann", contact)])
    assert parse(result).attachments[0].filename == "Ann"
    assert result.truncated


def test_depth_and_part_limits() -> None:
    tree = message({mb.HEADERS: TRANSPORT}, embedded=True)
    for _ in range(4):
        tree = message({mb.HEADERS: TRANSPORT}, (), [attachment("m", tree)], embedded=True)
    result = msg_to_email(msg({}, (), [attachment("m", tree)]), Limits(max_depth=2))
    assert "too_deep" in codes(result)
    assert result.truncated
    assert result.data.count(b"message/rfc822") == 2

    files = [attachment(f"{i}.txt", b"x") for i in range(8)]
    result = msg_to_email(msg({}, (), files), Limits(max_parts=5))
    assert "too_many_parts" in codes(result)
    assert result.truncated
    assert result.data.count(b"filename") == 5


# --- S/MIME ---

ENVELOPED = bytes.fromhex("308006092a864886f70d010703a080") + b"\x00" * 50
OPAQUE = bytes.fromhex("308006092a864886f70d010702a080") + b"\x00" * 50


def test_encrypted_email_is_not_called_readable() -> None:
    for data in (ENVELOPED, b"unknown"):
        part = attachment("smime.p7m", data, mime="application/pkcs7-mime")
        result = convert({mb.CLASS: "IPM.Note.SMIME"}, [part])
        assert parse(result).encrypted
        assert "msg_smime_unread" in codes(result)


def test_opaque_signed_email_is_not_encrypted_but_unread() -> None:
    result = convert({mb.CLASS: "IPM.Note.SMIME"}, [attachment("smime.p7m", OPAQUE)])
    assert not parse(result).encrypted
    assert result.truncated


def test_clear_signed_email_is_read() -> None:
    entity = (
        b'Content-Type: multipart/signed;\r\n boundary="s"; micalg=sha-256\r\n'
        b"Subject: not used\r\n\r\n"
        b'--s\r\nContent-Type: text/html\r\n\r\n<a href="https://signed.example.net/">x</a>\r\n'
        b"--s\r\nContent-Type: application/pkcs7-signature; name=smime.p7s\r\n\r\nabc\r\n--s--\r\n"
    )
    result = convert(
        {mb.CLASS: "IPM.Note.SMIME.MultipartSigned"},
        [attachment("smime.p7m", entity, mime="multipart/signed")],
    )
    mail = parse(result)
    assert mail.links[0].url == "https://signed.example.net/"
    assert mail.subject == "Thursday"
    assert mail.header("Subject") == ["Thursday"]
    assert not mail.encrypted
    assert not result.truncated


def test_smime_email_without_its_content_is_reported() -> None:
    result = convert({mb.CLASS: "IPM.Note.SMIME", mb.BODY: "Hi"})
    assert "msg_smime_unread" in codes(result)
    assert result.truncated


# --- Files that are not emails, and hostile files ---


@pytest.mark.parametrize("kind", ["IPM.Contact", "IPM.Appointment", "IPM.Notebook", "IPM.Task"])
def test_other_outlook_items_are_refused(kind: str) -> None:
    with pytest.raises(NotAnEmailError, match="not an email"):
        convert({mb.CLASS: kind})


@pytest.mark.parametrize(
    "kind", ["IPM.Note", "ipm.note.custom", "REPORT.IPM.Note.NDR", "IPM.Schedule.Meeting.Request"]
)
def test_email_items_are_accepted(kind: str) -> None:
    assert parse(convert({mb.CLASS: kind})).subject == "Thursday"


def test_other_office_files_are_refused() -> None:
    raw = compound_file({"WordDocument": b"x" * 5000, "1Table": b"y"})
    assert is_msg(raw)
    with pytest.raises(NotAnEmailError, match="not an Outlook message"):
        msg_to_email(raw, LIMITS)


@pytest.mark.parametrize("raw", [b"", b"From: a@example.org", outlook._MAGIC, outlook._MAGIC * 500])
def test_damaged_files_are_refused(raw: bytes) -> None:
    with pytest.raises(NotAnEmailError, match="damaged"):
        msg_to_email(raw, LIMITS)


def test_cut_file_is_marked_incomplete() -> None:
    raw = msg({mb.HEADERS: TRANSPORT}, (), [attachment("a.bin", bytes(9000))])
    # Point the attachment's sector chain to the end of the file.
    fat = struct.pack("<4I", 1, 2, 3, 4)
    assert raw.count(fat) == 1
    result = msg_to_email(raw.replace(fat, struct.pack("<4I", 1, 0xFFFFFFFE, 3, 4)), LIMITS)
    assert parse(result).attachments[0].size == 1024
    assert "msg_damaged" in codes(result)
    assert result.truncated


def test_looping_chain_with_a_huge_declared_size() -> None:
    raw = bytearray(msg({mb.HEADERS: TRANSPORT}, (), [attachment("a.bin", bytes(9000))]))
    fat = struct.pack("<4I", 1, 2, 3, 4)
    at = raw.index(fat)
    raw[at : at + 4] = struct.pack("<I", 0)
    size = raw.index(struct.pack("<II", 0, 9000))
    raw[size + 4 : size + 8] = struct.pack("<I", 0xFFFFFFF0)
    result = msg_to_email(bytes(raw), LIMITS)
    assert result.truncated
    assert len(result.data) < 3 * len(raw)


SAMPLE = msg(
    {
        mb.SUBJECT: "Hello",
        mb.FROM_NAME: "Zoë",
        mb.FROM_SMTP: "zoe@example.org",
        mb.RTF: compress_rtf(HTML_RTF),
        mb.SUBMITTED: datetime(2026, 12, 8, tzinfo=UTC),
    },
    [{mb.ROLE: 1, mb.NAME: "Sam", mb.SMTP: "sam@example.com"}],
    [
        attachment("a.bin", bytes(range(256)) * 20, mime="application/pdf"),
        attachment("m", message({mb.HEADERS: TRANSPORT}, embedded=True)),
    ],
)


def _only_known_errors(raw: bytes) -> None:
    # _convert is called directly, because msg_to_email would hide an unexpected exception.
    try:
        result = outlook._convert(raw, LIMITS)
    except NotAnEmailError:
        return
    parse_email(result.data)


@settings(max_examples=400, deadline=None)
@given(
    edits=st.lists(
        st.tuples(st.integers(0, len(SAMPLE) - 1), st.binary(min_size=1, max_size=8)), max_size=8
    ),
    end=st.one_of(st.none(), st.integers(0, len(SAMPLE))),
)
def test_mutated_files_never_crash(edits: list[tuple[int, bytes]], end: int | None) -> None:
    raw = bytearray(SAMPLE)
    for at, data in edits:
        raw[at : at + len(data)] = data
    _only_known_errors(bytes(raw[:end]))


@settings(max_examples=300, deadline=None)
@given(
    word=st.integers(0, len(SAMPLE) // 4 - 1),
    value=st.sampled_from([0, 1, 2, 5, 0x7FFFFFFF, 0xFFFFFFFD, 0xFFFFFFFE, 0xFFFFFFFF]),
)
def test_mutated_numbers_never_crash(word: int, value: int) -> None:
    raw = bytearray(SAMPLE)
    struct.pack_into("<I", raw, word * 4, value)
    _only_known_errors(bytes(raw))


@settings(max_examples=300, deadline=None)
@given(
    rtf=st.lists(
        st.sampled_from(
            [b"{", b"}", b"\\*", b"\\htmltag ", b"\\htmlrtf", b"\\htmlrtf0 ", b"\\u-1 ", b"\\uc9",
             b"\\'8", b"\\'82", b"\\bin5 ", b"\\bin-5 ", b"\\fonttbl", b"\\f1", b"\\fcharset128",
             b"\\field", b"\\fldinst", b'HYPERLINK "x"', b"\\ansicpg932 ", b"\\", b"\r\n", b"\\par"]
        )
    ),
    html=st.booleans(),
)  # fmt: skip
def test_any_rtf_gives_text(rtf: list[bytes], html: bool) -> None:
    head = b"{\\rtf1\\fromhtml1 " if html else b"{\\rtf1 "
    rtf_to_html(head + b"".join(rtf)).encode()


@given(st.binary(max_size=300))
def test_any_bytes_decompress_within_the_limit(data: bytes) -> None:
    raw = struct.pack("<II4sI", len(data) + 12, 0xFFFFFFFF, b"LZFu", 0) + data
    assert len(decompress_rtf(raw, 100)[0]) <= 100


# --- Through the whole engine ---


def test_phishing_message_from_start_to_end() -> None:
    raw = msg(
        {
            mb.HEADERS: TRANSPORT.replace("Thursday", "Your account is suspended"),
            mb.RTF: compress_rtf(HTML_RTF),
            mb.BODY: "Hi open it",
        },
        (),
        [attachment("invoice.pdf.exe", b"MZ" + bytes(5000))],
    )
    result = analyze(msg_to_email(raw, LIMITS).data)
    assert result.email.subject == "Your account is suspended"
    assert result.urls[0].host == "login[.]example[.]net"
    assert result.attachments[0].sha256 == sha(b"MZ" + bytes(5000))
    assert any(f.category == "attachments" for f in result.findings)


def test_missing_outlook_fields_are_unknown_and_not_suspicious() -> None:
    result = analyze(msg({mb.FROM_NAME: "Ann", mb.BODY: "See you on Thursday."}))
    assert result.findings == ()
    assert result.risk_class == "INSUFFICIENT_EVIDENCE"
    assert {"msg_reconstructed", "msg_no_headers"} <= {w.code for w in result.warnings}


def test_the_result_names_the_uploaded_file_and_dkim_is_not_tried() -> None:
    def no_lookup(selector: str, domain: str) -> KeyAnswer:
        raise AssertionError("no lookup expected")

    signature = "DKIM-Signature: v=1; a=rsa-sha256; d=example.org; s=a; h=from; bh=x; b=x\r\n"
    raw = msg({mb.HEADERS: signature + TRANSPORT, mb.BODY: "Hi"})
    result = analyze(raw, dkim_keys=no_lookup)
    assert (result.sha256, result.size) == (sha(raw), len(raw))
    assert result.authentication.signatures == ()


def test_an_attached_message_can_be_analyzed() -> None:
    inner = mb.message({mb.SUBJECT: "Inner", mb.FROM_SMTP: "a@example.net"}, embedded=True)
    raw = msg({mb.HEADERS: TRANSPORT, mb.BODY: "Is this real?"}, (), [attachment("x", inner)])
    assert [m.subject for m in analyze(raw).embedded_messages] == ["Inner"]
    assert analyze(raw, embedded_index=0).email.subject == "Inner"
