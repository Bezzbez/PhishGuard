"""Writes small synthetic Outlook .msg files, following MS-CFB and MS-OXMSG."""

import struct
import zlib
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime

type Tree = dict[str, bytes | Tree]
type Value = str | bytes | int | datetime

_END, _FREE, _FAT, _DIFAT = 0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFFD, 0xFFFFFFFC
_SECTOR = 512

CLASS, SUBJECT, HEADERS, BODY, HTML, RTF = 0x001A, 0x0037, 0x007D, 0x1000, 0x1013, 0x1009
CODEPAGE, SUBMITTED, MESSAGE_ID = 0x3FDE, 0x0039, 0x1035
FROM_NAME, FROM_TYPE, FROM_ADDRESS, FROM_SMTP = 0x0C1A, 0x0C1E, 0x0C1F, 0x5D01
ON_BEHALF_NAME, ON_BEHALF_SMTP = 0x0042, 0x5D02
ROLE, NAME, ADDRESS_TYPE, ADDRESS, SMTP = 0x0C15, 0x3001, 0x3002, 0x3003, 0x39FE
FILENAME, SHORT_NAME, MIME, CONTENT_ID, METHOD = 0x3707, 0x3704, 0x370E, 0x3712, 0x3705


def msg(
    props: Mapping[int, Value],
    recipients: Sequence[Mapping[int, Value]] = (),
    attachments: Sequence[Tree] = (),
    **options: bool,
) -> bytes:
    return compound_file(message(props, recipients, attachments, **options))


def message(
    props: Mapping[int, Value],
    recipients: Sequence[Mapping[int, Value]] = (),
    attachments: Sequence[Tree] = (),
    *,
    embedded: bool = False,
    unicode: bool = True,
) -> Tree:
    counts = struct.pack(
        "<4I", len(recipients), len(attachments), len(recipients), len(attachments)
    )
    header = bytes(8) + counts + (b"" if embedded else bytes(8))
    tree = _properties({CLASS: "IPM.Note", **props}, header, unicode=unicode)
    for i, recipient in enumerate(recipients):
        tree[f"__recip_version1.0_#{i:08X}"] = _properties(recipient, bytes(8), unicode=unicode)
    for i, attachment in enumerate(attachments):
        tree[f"__attach_version1.0_#{i:08X}"] = attachment
    if not embedded:
        names: Tree = {f"__substg1.0_{i:04X}0102": b"" for i in (2, 3, 4)}
        tree["__nameid_version1.0"] = names
    return tree


def attachment(name: str, data: bytes | Tree, *, method: int | None = None, **extra: Value) -> Tree:
    """`data` is the file content, or a message() for an attached email."""
    inner = isinstance(data, dict)
    props: dict[int, Value] = {
        FILENAME: name,
        METHOD: method if method is not None else 5 if inner else 1,
    }
    known = {"mime": MIME, "content_id": CONTENT_ID, "short_name": SHORT_NAME}
    props.update({known[key]: value for key, value in extra.items()})
    if isinstance(data, bytes):
        return _properties({**props, 0x3701: data}, bytes(8))
    tree = _properties(props, bytes(8))
    tree["__substg1.0_3701000D"] = data
    entry = struct.pack("<IIII", 0x3701000D, 6, 0xFFFFFFFF, 1)
    table = tree["__properties_version1.0"]
    assert isinstance(table, bytes)
    tree["__properties_version1.0"] = table + entry
    return tree


def _properties(props: Mapping[int, Value], header: bytes, *, unicode: bool = True) -> Tree:
    tree: Tree = {}
    table = header
    support = {0x340D: 0x00040000} if unicode else {}
    for prop, value in {**support, **props}.items():
        if isinstance(value, int):
            table += struct.pack("<IIII", prop << 16 | 0x0003, 6, value, 0)
        elif isinstance(value, datetime):
            ticks = int((value - datetime(1601, 1, 1, tzinfo=UTC)).total_seconds()) * 10**7
            table += struct.pack("<IIQ", prop << 16 | 0x0040, 6, ticks)
        else:
            if isinstance(value, bytes):
                kind, raw, extra = 0x0102, value, 0
            elif unicode:
                kind, raw, extra = 0x001F, value.encode("utf-16-le", "surrogatepass"), 2
            else:
                kind, raw, extra = 0x001E, value.encode("cp1251"), 1
            tree[f"__substg1.0_{prop:04X}{kind:04X}"] = raw
            table += struct.pack("<IIII", prop << 16 | kind, 6, len(raw) + extra, 0)
    tree["__properties_version1.0"] = table
    return tree


def compress_rtf(rtf: bytes) -> bytes:
    """Valid compressed RTF that only uses literals, plus the end marker."""
    body = bytearray()
    for at in range(0, len(rtf) + 1, 8):
        chunk = rtf[at : at + 8]
        if len(chunk) == 8:
            body += b"\0" + chunk
        else:
            end = (207 + len(rtf)) % 4096 << 4
            body += bytes([1 << len(chunk)]) + chunk + struct.pack(">H", end)
    crc = zlib.crc32(body, 0xFFFFFFFF) ^ 0xFFFFFFFF
    return struct.pack("<II4sI", len(body) + 12, len(rtf), b"LZFu", crc) + bytes(body)


# --- Compound file ---


def compound_file(tree: Tree) -> bytes:
    sectors: list[bytes] = []
    fat: list[int] = []
    mini = b""
    mini_fat: list[int] = []

    def store(data: bytes) -> int:
        if not data:
            return _END
        first = len(sectors)
        blocks = _blocks(data, _SECTOR)
        sectors.extend(blocks)
        fat.extend([*range(first + 1, first + len(blocks)), _END])
        return first

    # Name, type, left, right, child, first sector and size of each directory entry.
    entries: list[list[str | int]] = [["Root Entry", 5, _FREE, _FREE, _FREE, _END, 0]]

    def add(children: Tree) -> int:
        nonlocal mini
        numbers = []
        for name in sorted(children, key=lambda n: (len(n), n.upper())):
            item = children[name]
            entry: list[str | int] = [name, 1, _FREE, _FREE, _FREE, 0, 0]
            numbers.append(len(entries))
            entries.append(entry)
            if isinstance(item, dict):
                entry[4] = add(item)
                continue
            entry[1], entry[6] = 2, len(item)
            if len(item) >= 4096:
                entry[5] = store(item)
            elif item:
                first = len(mini_fat)
                blocks = _blocks(item, 64)
                mini += b"".join(blocks)
                mini_fat.extend([*range(first + 1, first + len(blocks)), _END])
                entry[5] = first
            else:
                entry[5] = _END
        return balance(numbers)

    def balance(numbers: list[int]) -> int:
        if not numbers:
            return _FREE
        middle = len(numbers) // 2
        entries[numbers[middle]][2] = balance(numbers[:middle])
        entries[numbers[middle]][3] = balance(numbers[middle + 1 :])
        return numbers[middle]

    entries[0][4] = add(tree)
    entries[0][5], entries[0][6] = store(mini), len(mini)
    mini_fat += [_FREE] * (-len(mini_fat) % 128)
    mini_fat_start = store(struct.pack(f"<{len(mini_fat)}I", *mini_fat))
    mini_fat_count = len(mini_fat) // 128
    directory_start = store(b"".join(_entry(*entry) for entry in entries))

    fat_count = difat_count = 0
    while (len(fat) + fat_count + difat_count) > fat_count * 128:
        fat_count += 1
        difat_count = -(-max(fat_count - 109, 0) // 127)
    numbers = list(range(len(fat), len(fat) + fat_count))
    difat_start = len(fat) + fat_count if difat_count else _END
    fat += [_FAT] * fat_count + [_DIFAT] * difat_count
    fat += [_FREE] * (fat_count * 128 - len(fat))
    sectors += _blocks(struct.pack(f"<{len(fat)}I", *fat), _SECTOR)
    for i in range(difat_count):
        part = numbers[109 + 127 * i : 236 + 127 * i]
        part += [_FREE] * (127 - len(part))
        sectors.append(
            struct.pack("<128I", *part, difat_start + i + 1 if i + 1 < difat_count else _END)
        )
    header = struct.pack(
        "<8s16s6H10I",
        b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", bytes(16), 0x3E, 3, 0xFFFE, 9, 6, 0, 0, 0,
        fat_count, directory_start, 0, 4096, mini_fat_start, mini_fat_count,
        difat_start, difat_count,
    )  # fmt: skip
    first = numbers[:109] + [_FREE] * (109 - len(numbers))
    return header + struct.pack("<109I", *first) + b"".join(sectors)


def _blocks(data: bytes, size: int) -> list[bytes]:
    return [data[at : at + size].ljust(size, b"\0") for at in range(0, len(data), size)]


def _entry(*fields: str | int) -> bytes:
    name, kind, left, right, child, start, size = fields
    raw = str(name).encode("utf-16-le")
    return struct.pack(
        "<64sHBBIII16sIQQIII",
        raw, len(raw) + 2, kind, 1, left, right, child, bytes(16), 0, 0, 0, start, size, 0,
    )  # fmt: skip
