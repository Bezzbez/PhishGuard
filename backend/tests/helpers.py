"""Builds synthetic emails. Defaults describe an ordinary, harmless message."""

import base64

from app.engine.analyze import analyze
from app.engine.models import AnalysisResult

TRUSTED = frozenset({"mx.example.com"})
BODY = "Hi Sam, the meeting moved to Thursday. See you at the office in the morning."


def email(
    body: str = BODY,
    *,
    html: bool = False,
    drop: tuple[str, ...] = (),
    attachment: tuple[str, bytes] | None = None,
    **headers: str,
) -> bytes:
    fields = {
        "Received": "from a.example.org by mx.example.com; Tue, 08 Dec 2026 09:15:04 +0000",
        "Date": "Tue, 08 Dec 2026 09:15:00 +0000",
        "Message-ID": "<1@example.org>",
        "From": "Morgan Diaz <morgan@example.org>",
        "To": "Sam Lee <sam@example.com>",
        "Subject": "Thursday",
    }
    fields.update({k.replace("_", "-"): v for k, v in headers.items()})
    top = "".join(f"{k}: {v}\n" for k, v in fields.items() if k not in drop)
    part = f"Content-Type: text/{'html' if html else 'plain'}; charset=utf-8\n\n{body}\n"
    if attachment is None:
        return (top + part).encode()
    name, data = attachment
    return (
        f'{top}Content-Type: multipart/mixed; boundary="b"\n\n--b\n{part}--b\n'
        "Content-Type: application/octet-stream\nContent-Transfer-Encoding: base64\n"
        f"Content-Disposition: attachment; filename*=utf-8''{_percent(name)}\n\n"
        f"{base64.b64encode(data).decode()}\n--b--\n"
    ).encode()


def _percent(name: str) -> str:
    return "".join(f"%{b:02X}" for b in name.encode())


def rules(raw: bytes) -> set[str]:
    return rule_ids(analyze(raw, trusted_authserv_ids=TRUSTED))


def rule_ids(result: AnalysisResult) -> set[str]:
    return {f.rule_id for f in result.findings}


def link(url: str, text: str = "Open") -> bytes:
    return email(f'<p>Hi Sam, here is the page.</p><a href="{url}">{text}</a>', html=True)
