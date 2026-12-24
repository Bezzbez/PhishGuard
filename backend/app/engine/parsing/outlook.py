"""Turns an Outlook .msg file into a MIME message that parse_email() can read.

The compound file is read here instead of with olefile, because olefile trusts declared sizes:
a looping sector chain with a huge declared size makes it use memory without limit.

Format references: MS-CFB, MS-OXMSG, MS-OXRTFCP (compressed RTF), MS-OXRTFEX (HTML inside RTF).
"""

import base64
import codecs
import hashlib
import re
import struct
import sys
import zlib
from array import array
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from html import escape
from itertools import islice
from typing import NamedTuple
from urllib.parse import quote

from app.engine.models import Limits, Notice
from app.engine.parsing.parser import NotAnEmailError

_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_NOT_A_MESSAGE = "This file is not an Outlook message. Upload an .eml or .msg email."
_NOT_AN_EMAIL = "This Outlook item is not an email (for example a contact or an appointment)."
_DAMAGED = "This Outlook .msg file is damaged and cannot be read."

# Reports are bounces and read receipts. Meeting requests arrive as email and are used in phishing.
_EMAIL_CLASS = re.compile(r"(?i)(?:ipm\.note|report|ipm\.schedule\.meeting)(?:\.|$)")


class Converted(NamedTuple):
    data: bytes
    warnings: tuple[Notice, ...]
    truncated: bool


class _DamagedError(Exception):
    """The compound file cannot be read at all."""


def is_msg(data: bytes) -> bool:
    return data.startswith(_MAGIC)


def msg_to_email(data: bytes, limits: Limits) -> Converted:
    """Rebuild the email stored in a .msg file. Raises NotAnEmailError if there is none."""
    try:
        return _convert(data, limits)
    except NotAnEmailError:
        raise
    except Exception:
        # Last resort for hostile files. The cause is dropped, because it could quote content.
        raise NotAnEmailError(_DAMAGED) from None


def _convert(data: bytes, limits: Limits) -> Converted:
    try:
        ole = _CompoundFile(data)
        root = _Storage(ole, 0, 32)
    except _DamagedError:
        raise NotAnEmailError(_DAMAGED) from None
    if not root.has_properties:
        raise NotAnEmailError(_DAMAGED if ole.damaged else _NOT_A_MESSAGE)
    converter = _Converter(hashlib.sha256(data).hexdigest()[:32], limits)
    converter.warn(
        "msg_reconstructed",
        "This email was rebuilt from an Outlook .msg file, which does not keep the original "
        "message. DKIM signatures therefore cannot be verified.",
    )
    message = converter.message(root)
    if ole.damaged:
        converter.warn(
            "msg_damaged",
            "The .msg file is damaged, so parts of the email may be missing.",
            truncated=True,
        )
    return Converted(message, tuple(converter.warnings.values()), converter.truncated)


# --- Compound file (MS-CFB) ---

_MINI_CUTOFF = 4096
_MINI_SECTOR = 64
_STORAGE, _STREAM, _ROOT = 1, 2, 5


class _Entry(NamedTuple):
    name: str
    kind: int
    left: int
    right: int
    child: int
    start: int
    size: int


def _uint32s(data: bytes) -> array[int]:
    values = array("I", data[: len(data) // 4 * 4])
    if sys.byteorder == "big":
        values.byteswap()
    return values


class _CompoundFile:
    """Bounded reader. Declared sizes only ever shorten what the real sectors contain."""

    def __init__(self, data: bytes) -> None:
        if len(data) < 1024 or not is_msg(data):
            raise _DamagedError
        shift, mini_shift = struct.unpack_from("<HH", data, 30)
        if shift not in (9, 12) or mini_shift != 6:
            raise _DamagedError
        self.data = data
        self.sector = 1 << shift
        self.damaged = False
        # Streams may share sectors in a hostile file, so the total amount read is capped.
        self.budget = 4 * len(data) + 1_000_000
        self.used: set[int] = set()
        directory_start, mini_fat_start, difat_start = (
            struct.unpack_from("<I", data, at)[0] for at in (48, 60, 68)
        )
        self.fat = self._load_fat(difat_start)
        self.directory = self._regular(directory_start, len(data), exact=False)
        root = self.entry(0)
        if root is None or root.kind != _ROOT:
            raise _DamagedError
        self.mini_fat = _uint32s(self._regular(mini_fat_start, len(data), exact=False))
        self.mini_stream = self._regular(root.start, root.size) if root.size else b""

    def _sector(self, number: int) -> bytes:
        return self.data[(number + 1) * self.sector : (number + 2) * self.sector]

    def _load_fat(self, difat_start: int) -> array[int]:
        numbers = list(struct.unpack_from("<109I", self.data, 76))
        seen: set[int] = set()
        while difat_start not in seen and len(more := _uint32s(self._sector(difat_start))) > 1:
            seen.add(difat_start)
            numbers += more[:-1]
            difat_start = more[-1]
        fat = array("I")
        for number in dict.fromkeys(numbers):
            fat.extend(_uint32s(self._sector(number)))
        return fat

    def _follow(
        self, source: bytes, base: int, step: int, table: array[int], start: int, size: int
    ) -> bytes:
        """Join the sectors of a chain. Stops at `size`, at a loop and at the end of the file."""
        size = min(size, self.budget)
        chunks: list[bytes] = []
        total = 0
        # No chain has more sectors than the file, so this also ends every loop.
        for _ in range(len(source) // step + 1):
            if total >= size or start >= len(table):
                break
            chunk = source[base + start * step : base + (start + 1) * step]
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            start = table[start]
        self.budget -= min(total, size)
        return b"".join(chunks)[:size]

    def _regular(self, start: int, size: int, *, exact: bool = True) -> bytes:
        found = self._follow(self.data, self.sector, self.sector, self.fat, start, size)
        self.damaged = self.damaged or (exact and len(found) < size)
        return found

    def read(self, entry: _Entry, limit: int | None = None) -> bytes:
        size = entry.size if limit is None else min(entry.size, limit)
        if entry.size >= _MINI_CUTOFF:
            return self._regular(entry.start, size)
        found = self._follow(self.mini_stream, 0, _MINI_SECTOR, self.mini_fat, entry.start, size)
        self.damaged = self.damaged or len(found) < size
        return found

    def entry(self, number: int) -> _Entry | None:
        raw = self.directory[number * 128 : (number + 1) * 128]
        if len(raw) < 128:
            return None
        length, kind, left, right, child = struct.unpack_from("<HBxIII", raw, 64)
        start, size = struct.unpack_from("<II", raw, 116)
        name = raw[: max(min(length, 64) - 2, 0)].decode("utf-16-le", "replace")
        return _Entry(name.upper(), kind, left, right, child, start, size)

    def children(self, number: int) -> dict[str, tuple[int, _Entry]]:
        """Entries directly inside a storage. Each entry of the file is visited only once."""
        parent = self.entry(number)
        found: dict[str, tuple[int, _Entry]] = {}
        waiting = [parent.child] if parent else []
        while waiting:
            current = waiting.pop()
            if current == 0xFFFFFFFF:
                continue
            entry = None if current in self.used else self.entry(current)
            if entry is None or entry.kind not in (_STORAGE, _STREAM):
                self.damaged = True
                continue
            self.used.add(current)
            found.setdefault(entry.name, (current, entry))
            waiting += [entry.right, entry.left]
        return found


# --- Outlook properties (MS-OXMSG) ---

_CODEPAGES = {
    932: "cp932", 936: "gb18030", 949: "cp949", 950: "cp950", 1200: "utf-16-le",
    1201: "utf-16-be", 1361: "johab", 10000: "mac-roman", 20127: "ascii", 20866: "koi8-r",
    20932: "euc-jp", 21866: "koi8-u", 50220: "iso2022-jp", 50221: "iso2022-jp",
    50222: "iso2022-jp", 50225: "iso2022-kr", 51932: "euc-jp", 51936: "gb18030",
    51949: "euc-kr", 52936: "hz", 54936: "gb18030", 65000: "utf-7", 65001: "utf-8",
}  # fmt: skip


def _codec(page: int | None) -> str | None:
    if not page:
        return None
    known = f"iso8859-{page - 28590}" if 28591 <= page <= 28605 else f"cp{page}"
    try:
        return codecs.lookup(_CODEPAGES.get(page, known)).name
    except LookupError:
        return None


class _Storage:
    """The properties of one message, recipient or attachment."""

    def __init__(self, ole: _CompoundFile, number: int, header: int, codec: str = "cp1252") -> None:
        self.ole = ole
        self.items = ole.children(number)
        raw = self._stream("__PROPERTIES_VERSION1.0", 200_000)
        self.has_properties = raw is not None
        self.fixed = {
            struct.unpack_from("<I", raw, at)[0]: raw[at + 8 : at + 16]
            for at in range(header, len(raw or b"") - 15, 16)
            if raw
        }
        # 0x3FFD is the code page of 8-bit strings, 0x3FDE the one of the HTML body.
        self.codec = _codec(self.number(0x3FFD)) or _codec(self.number(0x3FDE)) or codec

    def _stream(self, name: str, limit: int | None = None) -> bytes | None:
        entry = self.items.get(name, (0, None))[1]
        return self.ole.read(entry, limit) if entry and entry.kind == _STREAM else None

    def number(self, prop: int) -> int | None:
        value = self.fixed.get(prop << 16 | 0x0003)
        return int.from_bytes(value[:4], "little") if value else None

    def binary(self, prop: int, limit: int | None = None) -> bytes | None:
        return self._stream(f"__SUBSTG1.0_{prop:04X}0102", limit)

    def text(self, prop: int, limit: int = 20_000) -> str:
        """A string property, at most `limit` bytes of it."""
        wide = self._stream(f"__SUBSTG1.0_{prop:04X}001F", limit)
        if wide is not None:
            return wide.decode("utf-16-le", "replace").rstrip("\0")
        narrow = self._stream(f"__SUBSTG1.0_{prop:04X}001E", limit)
        return (narrow or b"").decode(self.codec, "replace").rstrip("\0")

    def size(self, prop: int) -> int:
        """Declared size of a variable-length property."""
        names = (f"__SUBSTG1.0_{prop:04X}{kind}" for kind in ("001F", "001E", "0102"))
        return max((self.items[n][1].size for n in names if n in self.items), default=0)

    def date(self, *props: int) -> str:
        for prop in props:
            ticks = int.from_bytes(self.fixed.get(prop << 16 | 0x0040, b""), "little")
            if ticks:
                try:
                    moment = datetime(1601, 1, 1, tzinfo=UTC) + timedelta(microseconds=ticks // 10)
                except OverflowError:
                    continue
                return format_datetime(moment)
        return ""

    def inner(self, prefix: str, header: int) -> Iterable[_Storage]:
        for name in sorted(self.items):
            number, entry = self.items[name]
            if name.startswith(prefix) and entry.kind == _STORAGE:
                yield _Storage(self.ole, number, header, self.codec)


# --- Headers ---

_ADDRESS = re.compile(r"[^\s<>(),;:\"\\\[\]@]+@[^\s<>(),;:\"\\\[\]@]+")
_FIELD = re.compile(r"([!-9;-~]+)[ \t]*:(.*)", re.DOTALL)
_MIME_FIELDS = frozenset({"content-type", "content-transfer-encoding", "mime-version"})


def _one_line(value: str) -> str:
    return re.sub(r"[\x00-\x1f\x7f-\x9f]+", " ", value).strip()


def _encoded(value: str) -> str:
    """Header text on safe lines. Non-ASCII text becomes RFC 2047 encoded words."""
    value = _one_line(value)
    if value.isascii() and "=?" not in value:
        return value
    words = [b""]
    for char in value:
        raw = char.encode("utf-8", "replace")
        if len(words[-1]) + len(raw) > 42:
            words.append(b"")
        words[-1] += raw
    return "\r\n ".join(f"=?utf-8?B?{base64.b64encode(w).decode()}?=" for w in words)


def _mailbox(name: str, address: str) -> str:
    """`"Name" <address>`. The address stays empty when it is unknown."""
    name, address = _one_line(name)[:300], _one_line(address)[:500]
    if not _ADDRESS.fullmatch(address):
        name, address = name or address, ""
    if name.strip("'").lower() == address.lower():
        name = ""
    if not name:
        return f"<{address}>" if address else ""
    safe = _encoded(name)
    if safe == name:
        safe = '"' + name.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return f"{safe} <{address}>"


def _person(item: _Storage, name: int, kind: int, address: int, smtp: int) -> str:
    """One sender or recipient. Exchange "EX" addresses are not email addresses."""
    found = item.text(smtp)
    if not _ADDRESS.fullmatch(_one_line(found)):
        found = item.text(address)
        if item.text(kind).strip().upper() == "EX" and item.text(name):
            found = ""
    return _mailbox(item.text(name), found)


def _names(value: str, *, addresses_only: bool = False) -> str:
    """A display list such as `Ann; bob@example.com`."""
    pieces = [_one_line(p).strip("'") for p in value.split(";")[:100]]
    boxes = (
        _mailbox("", p) if _ADDRESS.fullmatch(p) else "" if addresses_only else _mailbox(p, "")
        for p in pieces
    )
    return ",\r\n ".join(filter(None, boxes))


def _transport_fields(raw: str) -> list[tuple[str, str]]:
    """The stored internet headers, without anything that follows the first empty line."""
    fields: list[tuple[str, list[str]]] = []
    usable = False
    for line in re.split(r"\r\n|\r|\n", raw):
        if not line.strip():
            if fields:
                break
        elif line[0] in " \t":
            if usable:
                fields[-1][1].append(line)
        else:
            match = _FIELD.fullmatch(line)
            usable = match is not None
            if match:
                fields.append((match[1], [match[2].strip()]))
    return [(name, "\r\n".join(v).replace("\0", "")) for name, v in fields]


def _mapi_fields(item: _Storage) -> list[tuple[str, str]]:
    sender = _person(item, 0x0C1A, 0x0C1E, 0x0C1F, 0x5D01)
    author = _person(item, 0x0042, 0x0064, 0x0065, 0x5D02) or sender
    people: dict[int, list[str]] = {1: [], 2: []}
    for recipient in islice(item.inner("__RECIP_VERSION1.0_#", 8), 100):
        role = (recipient.number(0x0C15) or 0) & 0xF
        if role in people:
            people[role].append(_person(recipient, 0x3001, 0x3002, 0x3003, 0x39FE))
    lists = {role: ",\r\n ".join(filter(None, found)) for role, found in people.items()}
    subject = item.text(0x0037) or item.text(0x003D) + item.text(0x0E1D)
    return [
        ("From", author),
        ("Sender", sender if sender != author else ""),
        ("Reply-To", _names(item.text(0x0050), addresses_only=True)),
        ("To", lists[1] or _names(item.text(0x0E04))),
        ("Cc", lists[2] or _names(item.text(0x0E03))),
        ("Subject", _encoded(subject[:1500])),
        ("Date", item.date(0x0039, 0x0E06)),
        ("Message-ID", _encoded(item.text(0x1035)[:1000])),
    ]


# --- Message ---

_MIME_TYPE = re.compile(r"[a-z0-9][a-z0-9!#$&^_.+-]{0,99}/[a-z0-9][a-z0-9!#$&^_.+-]{0,99}")
_CMS_SIGNED = bytes.fromhex("06092a864886f70d010702")
_BY_VALUE, _EMBEDDED, _OLE_OBJECT = 1, 5, 6


def _leaf(kind: str, data: bytes, *headers: str) -> bytes:
    lines = (f"Content-Type: {kind}", "Content-Transfer-Encoding: base64", *headers)
    return "\r\n".join(lines).encode() + b"\r\n\r\n" + base64.encodebytes(data)


def _disposition(name: str) -> str:
    safe = quote(name[:500], safe="", errors="replace")
    return f"Content-Disposition: attachment; filename*=utf-8''{safe}"


def _mime_entity(data: bytes, wanted: str) -> bytes | None:
    """A MIME part stored with its own headers, if its type is the wanted one."""
    gap = re.search(rb"\r?\n\r?\n", data)
    if gap is None:
        return None
    fields = [
        (name, value)
        for name, value in _transport_fields(data[: min(gap.start(), 20_000)].decode("latin-1"))
        if name.lower() in _MIME_FIELDS
    ]
    types = [value.lower() for name, value in fields if name.lower() == "content-type"]
    if not types or not types[0].startswith(wanted):
        return None
    lines = "".join(f"{name}: {value}\r\n" for name, value in fields)
    return lines.encode("latin-1") + b"\r\n" + data[gap.end() :]


class _Converter:
    """Holds the limits, which are shared by the message and everything attached to it."""

    def __init__(self, seed: str, limits: Limits) -> None:
        # The file cannot contain its own hash, so content cannot fake a boundary.
        self.seed = seed
        self.limits = limits
        self.warnings: dict[str, Notice] = {}
        self.truncated = False
        self.boundaries = 0
        self.attachments = 0
        self.body_room = limits.max_text_chars * 20

    def warn(self, code: str, message: str, *, truncated: bool = False) -> None:
        self.warnings.setdefault(code, Notice(code=code, message=message))
        self.truncated = self.truncated or truncated

    def message(self, item: _Storage, depth: int = 0) -> bytes:
        kind = item.text(0x001A)
        if kind and not _EMAIL_CLASS.match(kind):
            raise NotAnEmailError(_NOT_AN_EMAIL)
        head = "".join(f"{name}: {value}\r\n" for name, value in self._headers(item, depth))
        parts = self._bodies(item)
        smime = kind.lower().startswith("ipm.note.smime")
        found = self._attachments(item, depth, smime=smime)
        if smime and not found:
            self._unread_smime()
        parts += found
        if not parts:
            parts = [_leaf("text/plain; charset=utf-8", b"")]
        content = parts[0] if len(parts) == 1 else self._multipart("mixed", parts)
        return head.encode("utf-8", "replace") + b"MIME-Version: 1.0\r\n" + content

    def _multipart(self, kind: str, parts: list[bytes]) -> bytes:
        self.boundaries += 1
        mark = f"=_msg_{self.seed}_{self.boundaries}"
        line = f"\r\n--{mark}".encode()
        top = f'Content-Type: multipart/{kind}; boundary="{mark}"\r\n'.encode()
        return top + b"".join(line + b"\r\n" + part for part in parts) + line + b"--\r\n"

    def _headers(self, item: _Storage, depth: int) -> list[tuple[str, str]]:
        limit = 1_000_000
        if item.size(0x007D) > limit:
            self.warn("headers_too_long", "Only the first headers were read.", truncated=True)
        fields = _transport_fields(item.text(0x007D, limit))
        fields = [(name, value) for name, value in fields if name.lower() not in _MIME_FIELDS]
        present = {name.lower() for name, _ in fields}
        if "from" in present:
            return fields
        if depth:
            self.warn(
                "msg_embedded_no_headers",
                "An attached message has no original headers. Outlook's own fields were used.",
            )
        else:
            self.warn(
                "msg_no_headers",
                "The original email headers are missing or incomplete, which is normal for drafts, "
                "sent items and internal mail. Sender, recipients and date come from Outlook's "
                "own fields, and the delivery path is unknown.",
            )
        known = [(name, value) for name, value in _mapi_fields(item) if value]
        if not depth and not any(n == "From" and re.search(r"<[^<>]+>$", v) for n, v in known):
            self.warn("msg_no_sender_address", "The file does not contain the sender's address.")
        return fields + [(name, value) for name, value in known if name.lower() not in present]

    # Bodies

    def _take(self, item: _Storage, prop: int) -> int:
        """How many bytes of a body property may be read."""
        if item.size(prop) > self.body_room:
            self._too_long()
        room = self.body_room // 2 * 2
        self.body_room -= min(item.size(prop), room)
        return room

    def _too_long(self) -> None:
        self.warn("body_too_long", "Only the start of the body was analyzed.", truncated=True)

    def _bodies(self, item: _Storage) -> list[bytes]:
        parts = []
        room = self._take(item, 0x1013)
        html = item.binary(0x1013, room)
        if html:
            if html.startswith((b"\xff\xfe", b"\xfe\xff")):
                codec: str | None = "utf-16"
            else:
                codec = _codec(item.number(0x3FDE))
            # Without a usable code page the parser guesses, and says so when needed.
            charset = f"; charset={codec}" if codec else ""
            parts.append(_leaf(f"text/html{charset}", html))
        else:
            text = item.text(0x1013, room) or self._rtf(item)
            if text.strip():
                parts.append(_leaf("text/html; charset=utf-8", text.encode("utf-8", "replace")))
        plain = item.text(0x1000, self._take(item, 0x1000))
        if plain.strip():
            raw = plain.encode("utf-8", "replace")
            parts.insert(0, _leaf("text/plain; charset=utf-8", raw))
        return [self._multipart("alternative", parts)] if len(parts) == 2 else parts

    def _rtf(self, item: _Storage) -> str:
        packed = item.binary(0x1009, self.body_room)
        if not packed:
            return ""
        rtf, complete = decompress_rtf(packed, self.body_room)
        if max(len(rtf), item.size(0x1009)) >= self.body_room:
            self._too_long()
        elif not complete or not rtf.startswith(b"{\\rtf"):
            self.warn(
                "msg_rtf_damaged",
                "The formatted body is damaged, so text or links may be missing.",
                truncated=True,
            )
        self.body_room -= len(rtf)
        return rtf_to_html(rtf) if rtf.startswith(b"{\\rtf") else ""

    # Attachments

    def _attachments(self, item: _Storage, depth: int, *, smime: bool) -> list[bytes]:
        parts: list[bytes] = []
        for attached in item.inner("__ATTACH_VERSION1.0_#", 8):
            if self.attachments >= self.limits.max_parts:
                self.warn(
                    "too_many_parts",
                    f"Only the first {self.limits.max_parts} attachments were read.",
                    truncated=True,
                )
                break
            self.attachments += 1
            parts.append(self._attachment(attached, depth, smime=smime))
            smime = False  # The protected content is always the first attachment.
        return parts

    def _attachment(self, item: _Storage, depth: int, *, smime: bool) -> bytes:
        name = item.text(0x3707) or item.text(0x3704) or item.text(0x3001)
        method = item.number(0x3705)
        number, entry = item.items.get("__SUBSTG1.0_3701000D", (0, None))
        if entry and entry.kind == _STORAGE and method != _OLE_OBJECT:
            return self._embedded(_Storage(item.ole, number, 24, item.codec), name, depth)
        data = item.binary(0x3701)
        if data is None or method not in (None, 0, _BY_VALUE):
            if smime:
                self._unread_smime()
            return self._unread(name)
        if smime:
            return self._smime(data, name)
        kind = item.text(0x370E).strip().lower()
        if kind == "message/rfc822" and name.lower().endswith(".eml"):
            return f"Content-Type: {kind}\r\n{_disposition(name)}\r\n\r\n".encode() + data
        if not _MIME_TYPE.fullmatch(kind) or kind.startswith(("message/", "multipart/")):
            kind = "application/octet-stream"
        content_id = _encoded(item.text(0x3712)[:500]).strip("<>")
        extra = [f"Content-ID: <{content_id}>"] if content_id else []
        return _leaf(kind, data, _disposition(name), *extra)

    def _unread(self, name: str) -> bytes:
        self.warn(
            "msg_attachment_not_read",
            "An attachment is a link to a file, an embedded object or an Outlook item without a "
            "readable copy. It was not opened, and it is listed with a size of 0.",
            truncated=True,
        )
        return _leaf("application/octet-stream", b"", _disposition(name or "unnamed"))

    def _embedded(self, item: _Storage, name: str, depth: int) -> bytes:
        if depth >= self.limits.max_depth:
            self.warn(
                "too_deep",
                f"Messages nested deeper than {self.limits.max_depth} levels were not analyzed.",
                truncated=True,
            )
            return _leaf("application/octet-stream", b"", _disposition(name or "unnamed"))
        try:
            inner = self.message(item, depth + 1)
        except NotAnEmailError:
            return self._unread(name)
        return f"Content-Type: message/rfc822\r\n{_disposition(name)}\r\n\r\n".encode() + inner

    def _unread_smime(self) -> None:
        self.warn(
            "msg_smime_unread",
            "The email is signed or encrypted in a form that hides its content, "
            "so the content was not checked.",
            truncated=True,
        )

    def _smime(self, data: bytes, name: str) -> bytes:
        """The whole content of a signed or encrypted email, which Outlook stores as a file."""
        signed = _mime_entity(data, "multipart/signed")
        if signed is not None:
            return signed
        self._unread_smime()
        # Anything that is not clearly signed-only counts as encrypted, never as readable.
        kind = "signed-data" if _CMS_SIGNED in data[:64] else "enveloped-data"
        return _leaf(
            f"application/pkcs7-mime; smime-type={kind}", data, _disposition(name or "smime.p7m")
        )


# --- Compressed RTF (MS-OXRTFCP) ---

_RTF_DICTIONARY = (
    b"{\\rtf1\\ansi\\mac\\deff0\\deftab720{\\fonttbl;}{\\f0\\fnil \\froman \\fswiss \\fmodern "
    b"\\fscript \\fdecor MS Sans SerifSymbolArialTimes New RomanCourier{\\colortbl\\red0\\green0"
    b"\\blue0\r\n\\par \\pard\\plain\\f0\\fs20\\b\\i\\u\\tab\\tx"
)


def decompress_rtf(data: bytes, limit: int) -> tuple[bytes, bool]:
    """At most `limit` bytes of RTF. The flag is False when the input is damaged or cut."""
    if len(data) < 16:
        return b"", False
    size, _, kind, crc = struct.unpack_from("<IIII", data)
    if kind == 0x414C454D:  # "MELA": stored without compression
        return data[16 : 16 + limit], True
    if kind != 0x75465A4C:  # "LZFu"
        return b"", False
    data = data[16 : size + 4]
    # The 4096-byte ring dictionary always equals the end of the output, so that is used instead.
    start = len(_RTF_DICTIONARY)
    out = bytearray(_RTF_DICTIONARY)
    at = 0
    while at < len(data) and len(out) - start < limit:
        control = data[at]
        at += 1
        for bit in range(8):
            if not control >> bit & 1:
                out += data[at : at + 1]
                at += 1
                continue
            if at + 2 > len(data):
                return bytes(out[start:]), False
            reference = data[at] << 8 | data[at + 1]
            at += 2
            back = (len(out) - (reference >> 4)) % 4096
            if back == 0:
                # Same polynomial as zlib, without its initial and final inversion.
                valid = zlib.crc32(data, 0xFFFFFFFF) ^ 0xFFFFFFFF == crc
                return bytes(out[start : start + limit]), valid
            if back > len(out):
                return bytes(out[start:]), False
            length = (reference & 0xF) + 2
            source = out[len(out) - back : len(out) - back + length]
            out += (source * length)[:length]
    return bytes(out[start : start + limit]), False


# --- RTF to HTML (MS-OXRTFEX) ---

_RTF_TOKEN = re.compile(
    rb"\\(?P<word>[A-Za-z]+)(?P<arg>-?[0-9]{1,10})? ?|\\'(?P<hex>[0-9A-Fa-f]{2})"
    rb"|\\(?P<symbol>[^A-Za-z])|(?P<brace>[{}])|(?P<newline>[\r\n]+)|(?P<text>[^\\{}\r\n]+)|\\",
    re.DOTALL,
)
_RTF_CHARS = {
    "tab": "\t", "lquote": "\u2018", "rquote": "\u2019", "ldblquote": "\u201c",
    "rdblquote": "\u201d", "bullet": "\u2022", "endash": "\u2013", "emdash": "\u2014",
}  # fmt: skip
_RTF_SKIPPED = frozenset(
    ["colortbl", "stylesheet", "info", "pict", "mhtmltag", "filetbl", "header", "footer"]
)
_RTF_CHARSETS = {
    0: 1252, 77: 10000, 128: 932, 129: 949, 130: 1361, 134: 936, 136: 950, 161: 1253, 162: 1254,
    163: 1258, 177: 1255, 178: 1256, 186: 1257, 204: 1251, 222: 874, 238: 1250, 255: 850,
}  # fmt: skip
_HYPERLINK = re.compile(r'(?i)HYPERLINK\s+(?:"([^"]+)"|([^\s"\\]\S*))')


class _Group(NamedTuple):
    into: str = "text"  # "text", "tag" (original HTML), "link", "fonts" or "skip"
    hidden: bool = False  # \htmlrtf: added by Outlook, not part of the original HTML
    font: int = -1
    fallback: int = 1  # \uc: how many characters follow \u for old readers


def rtf_to_html(rtf: bytes) -> str:
    """The original HTML if the RTF contains it, or else simple HTML with the text and links."""
    return _RtfReader(rtf).run()


class _RtfReader:
    def __init__(self, rtf: bytes) -> None:
        self.rtf = rtf
        tokens = (m for m in _RTF_TOKEN.finditer(rtf[:4000]) if not m["newline"])
        self.from_html = any(
            m["word"] == b"fromhtml" and m["arg"] == b"1" for m in islice(tokens, 10)
        )
        self.newline = "\r\n" if self.from_html else "<br>\n"
        self.codec = "cp1252"
        self.fonts: dict[int, str] = {}
        self.default_font = -1
        self.group = _Group()
        self.stack: list[_Group] = []
        self.links: list[int] = []
        self.out: list[str] = []
        self.link: list[str] = []
        self.pending = bytearray()
        self.skip = 0
        self.starred = False
        self.at = 0

    def run(self) -> str:
        while match := _RTF_TOKEN.match(self.rtf, self.at):
            self.at = match.end()
            kind = match.lastgroup
            if kind == "text":
                self._bytes(match["text"])
            elif kind == "hex":
                self._bytes(bytes.fromhex(match["hex"].decode()))
            elif kind == "symbol":
                self._symbol(match["symbol"])
            elif kind == "brace":
                self._brace(opening=match["brace"] == b"{")
            elif kind in ("word", "arg"):
                self._flush()
                arg = match["arg"]
                self._word(match["word"].decode(), int(arg) if arg else None)
        self._flush()
        # \u writes UTF-16 units, so emoji arrive as two halves.
        units = "".join(self.out).encode("utf-16-le", "surrogatepass")
        return units.decode("utf-16-le", "replace")

    def _bytes(self, raw: bytes) -> None:
        # Bytes are collected first: one character may be spread over several tokens.
        skipped = min(self.skip, len(raw))
        self.skip -= skipped
        if self.group.into not in ("skip", "fonts"):
            self.pending += raw[skipped:]

    def _flush(self) -> None:
        if self.pending:
            raw, self.pending = bytes(self.pending), bytearray()
            tag = self.group.into == "tag"
            codec = self.codec if tag else self.fonts.get(self.group.font, self.codec)
            self._write(raw.decode(codec, "replace"))

    def _write(self, text: str, *, markup: bool = False) -> None:
        if self.group.into == "link":
            self.link.append(text)
        elif self.group.into in ("text", "tag") and not self.group.hidden:
            self.out.append(text if markup or self.from_html else escape(text))

    def _symbol(self, symbol: bytes) -> None:
        if symbol in b"\\{}":
            self._bytes(symbol)
            return
        self._flush()
        if symbol == b"*":
            self.starred = True
        elif symbol in b"\r\n":
            self._write(self.newline, markup=True)
        elif symbol == b"~":
            self._write("\u00a0")
        elif symbol == b"_":
            self._write("\u00ad" if self.from_html else "-")

    def _brace(self, *, opening: bool) -> None:
        self._flush()
        self.skip = 0
        self.starred = False
        if opening:
            self.stack.append(self.group)
        elif self.stack:
            closed, self.group = self.group, self.stack.pop()
            if closed.into == "link" and self.group.into != "link":
                self._open_link()
            while self.links and len(self.stack) < self.links[-1]:
                self.links.pop()
                self.out.append("</a>")

    def _open_link(self) -> None:
        found = _HYPERLINK.search("".join(self.link)[:10_000])
        self.link = []
        if found:
            self.out.append(f'<a href="{escape(found[1] or found[2])}">')
            self.links.append(len(self.stack))

    def _word(self, word: str, value: int | None) -> None:
        starred, self.starred = self.starred, False
        if word == "bin":
            self.at += max(value or 0, 0)
        if self.group.into == "skip":
            return
        if word == "htmltag":
            self.group = self.group._replace(into="tag" if self.from_html else "skip")
        elif word == "fldinst":
            self.group = self.group._replace(into="skip" if self.from_html else "link")
        elif starred or word in _RTF_SKIPPED:
            self.group = self.group._replace(into="skip")
        elif word == "fonttbl":
            self.group = self.group._replace(into="fonts")
        elif word == "f":
            self.group = self.group._replace(font=value or 0)
        elif self.group.into == "fonts":
            page = _RTF_CHARSETS.get(value or 0) if word == "fcharset" else value
            if word in ("fcharset", "cpg") and (codec := _codec(page)):
                self.fonts[self.group.font] = codec
        elif word == "htmlrtf":
            self.group = self.group._replace(hidden=self.from_html and value != 0)
        elif word == "uc":
            self.group = self.group._replace(fallback=max(value or 0, 0))
        elif word == "u":
            self._write(chr((value or 0) & 0xFFFF))
            self.skip = self.group.fallback
        elif word in ("par", "line"):
            self._write(self.newline, markup=True)
        elif word in ("ansicpg", "mac", "pc", "pca"):
            page = {"mac": 10000, "pc": 437, "pca": 850}.get(word, value)
            self.codec = _codec(page) or self.codec
        elif word == "deff":
            self.default_font = value or 0
            self.group = self.group._replace(font=self.default_font)
        elif word == "plain":
            self.group = self.group._replace(font=self.default_font)
        elif word in _RTF_CHARS:
            self._write(_RTF_CHARS[word])
