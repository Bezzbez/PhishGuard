"""Attachment rules. They read names and leading bytes: nothing is opened or unpacked."""

import re

from app.engine.defang import defang_text
from app.engine.models import (
    AttachmentData,
    AttachmentInfo,
    Confidence,
    Evidence,
    Hit,
    ParsedEmail,
)

_EXECUTABLE = frozenset(
    [
        "exe",
        "scr",
        "com",
        "pif",
        "cpl",
        "msi",
        "msix",
        "msp",
        "dll",
        "sys",
        "bat",
        "cmd",
        "ps1",
        "psm1",
        "vbs",
        "vbe",
        "js",
        "jse",
        "wsf",
        "wsh",
        "hta",
        "jar",
        "lnk",
        "url",
        "reg",
        "scf",
        "inf",
        "application",
        "gadget",
        "appx",
        "appinstaller",
        "apk",
        "sh",
        "command",
        "app",
        "pkg",
        "deb",
        "rpm",
        "chm",
        "settingcontent-ms",
        "library-ms",
        "search-ms",
    ]
)
_DISK = frozenset(["iso", "img", "vhd", "vhdx", "dmg", "udf"])
_MACRO = frozenset(
    ["docm", "dotm", "xlsm", "xltm", "xlam", "xlsb", "pptm", "potm", "ppsm", "ppam", "sldm"]
)
_LEGACY_OFFICE = frozenset(["doc", "dot", "xls", "xlt", "ppt", "pps"])
_HTML = frozenset(["html", "htm", "xhtml", "shtml", "mht", "mhtml", "svg"])
_ARCHIVE = frozenset(
    ["zip", "rar", "7z", "gz", "tar", "tgz", "bz2", "xz", "cab", "ace", "arj", "lzh", "zst"]
)
_DOCUMENT = frozenset(
    [
        "pdf",
        "doc",
        "docx",
        "xls",
        "xlsx",
        "ppt",
        "pptx",
        "txt",
        "rtf",
        "csv",
        "jpg",
        "jpeg",
        "png",
        "gif",
        "bmp",
        "tif",
        "tiff",
        "webp",
        "mp3",
        "mp4",
        "wav",
        "odt",
        "ods",
        "htm",
        "html",
    ]
)
_BIDI = re.compile("[\u202a-\u202e\u2066-\u2069]")
_LEGACY = "Legacy Office or Outlook document"
_ZIP = "ZIP container"

_MAGIC: tuple[tuple[bytes, str], ...] = (
    (b"MZ", "Windows executable"),
    (b"\x7fELF", "Linux executable"),
    (b"\xcf\xfa\xed\xfe", "macOS executable"),
    (b"%PDF", "PDF document"),
    (b"PK\x03\x04", _ZIP),
    (b"PK\x05\x06", _ZIP),
    (b"Rar!\x1a\x07", "RAR archive"),
    (b"7z\xbc\xaf\x27\x1c", "7-Zip archive"),
    (b"\x1f\x8b", "gzip archive"),
    (b"MSCF", "Cabinet archive"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", _LEGACY),
    (b"{\\rtf", "RTF document"),
    (b"\x89PNG\r\n\x1a\n", "PNG image"),
    (b"\xff\xd8\xff", "JPEG image"),
    (b"GIF8", "GIF image"),
    (b"BM", "BMP image"),
    (b"L\x00\x00\x00\x01\x14\x02\x00", "Windows shortcut"),
)
_PROGRAMS = frozenset(
    {"Windows executable", "Linux executable", "macOS executable", "Windows shortcut"}
)
# What the leading bytes should say for an extension that makes a clear promise.
_EXPECTED: dict[str, frozenset[str]] = {
    "pdf": frozenset({"PDF document"}),
    "png": frozenset({"PNG image"}),
    "jpg": frozenset({"JPEG image"}),
    "jpeg": frozenset({"JPEG image"}),
    "gif": frozenset({"GIF image"}),
    "zip": frozenset({_ZIP}),
    "docx": frozenset({_ZIP, _LEGACY}),
    "xlsx": frozenset({_ZIP, _LEGACY}),
    "pptx": frozenset({_ZIP, _LEGACY}),
}
_IMAGES = frozenset({"PNG image", "JPEG image", "GIF image", "BMP image"})
_IMAGE_EXT = frozenset({"png", "jpg", "jpeg", "gif"})


def detect_type(head: bytes) -> str:
    for magic, name in _MAGIC:
        if head.startswith(magic):
            return name
    start = head.lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if start.startswith((b"<!doctype html", b"<html", b"<head", b"<script", b"<body")):
        return "HTML document"
    if start.startswith(b"<svg") or (start.startswith(b"<?xml") and b"<svg" in start):
        return "SVG image"
    return "unknown"


def _check(item: AttachmentData) -> tuple[AttachmentInfo, list[Hit]]:
    detected = detect_type(item.head)
    shown = defang_text("".join(c if c.isprintable() else "\ufffd" for c in item.filename))
    clean = _BIDI.sub("", item.filename).replace("\ufffd", "").strip(" .").lower()
    names = clean.split(".")
    ext = names[-1] if len(names) > 1 else ""
    hits: list[Hit] = []
    base = Evidence(label="Attachment", value=shown[:200] or "(no filename)")

    def hit(rule_id: str, confidence: Confidence, *extra: Evidence) -> None:
        hits.append(Hit(rule_id=rule_id, evidence=(base, *extra), confidence=confidence))

    kind = Evidence(label="Detected from its first bytes", value=detected)
    program = detected in _PROGRAMS
    if _BIDI.search(item.filename):
        hit(
            "attachment_rtl_override",
            Confidence.HIGH,
            Evidence(label="Extension the system uses", value=ext or "(none)"),
        )
    if ext in _EXECUTABLE or program:
        hit("attachment_executable", Confidence.HIGH, kind)
    if ext in _DISK:
        hit("attachment_disk_image", Confidence.HIGH)
    if (
        len(names) > 2
        and names[-2].strip() in _DOCUMENT
        and (ext in _EXECUTABLE | _DISK | _MACRO or ext in {"html", "htm"})
    ):
        hit(
            "attachment_double_extension",
            Confidence.HIGH,
            Evidence(label="Real extension", value=ext),
        )
    if ext in _MACRO:
        hit("attachment_macro_office", Confidence.HIGH)
    elif ext in _LEGACY_OFFICE and detected == _LEGACY:
        hit("attachment_macro_office", Confidence.LOW)
    if ext in _HTML or (detected in {"HTML document", "SVG image"} and not ext):
        hit("attachment_html", Confidence.MEDIUM)
    if ext in _ARCHIVE:
        hit("attachment_archive", Confidence.LOW)
    expected = _EXPECTED.get(ext)
    mislabeled_image = ext in _IMAGE_EXT and detected in _IMAGES
    if (
        expected
        and item.head
        and not mislabeled_image
        and detected not in expected
        and detected != "unknown"
    ):
        hit("attachment_type_mismatch", Confidence.HIGH, kind)
    info = AttachmentInfo(
        filename=shown,
        extension=ext,
        declared_type=item.declared_type,
        detected_type=detected,
        size=item.size,
        sha256=item.sha256,
        inline=item.inline,
        rule_ids=tuple(h.rule_id for h in hits),
    )
    return info, hits


def attachment_hits(mail: ParsedEmail) -> tuple[tuple[AttachmentInfo, ...], list[Hit]]:
    results = [_check(item) for item in mail.attachments]
    return tuple(info for info, _ in results), [hit for _, hits in results for hit in hits]
