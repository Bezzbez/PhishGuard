"""Reads a CSV file of emails. The file is untrusted, so anything unexpected refuses all of it.

Two forms are accepted. Column names are not case-sensitive, and `name` is always optional:
- `source`: the full raw source of each email, headers included
- `body`, with `subject` and `sender` if known

Rows of the second form are analyzed as plain text. An email rebuilt from three cells would look
as if its headers and attachments had been checked, although nobody has seen them.
"""

import csv
import io
from dataclasses import dataclass
from typing import NoReturn

from app.engine.models import InputType
from app.services.errors import InvalidError

_SOURCE = ({"source"}, {"source", "name"})
_SIMPLE = {"name", "subject", "sender", "body"}
# Empty rows are skipped, but a file full of them would keep the server busy.
_MAX_EMPTY_ROWS = 1000

# The default limit of 128 KB is smaller than many emails. The size of the file is limited instead.
csv.field_size_limit(2**31 - 1)


@dataclass(frozen=True)
class CsvEmail:
    name: str
    data: bytes
    input_type: InputType


def read(data: bytes, max_rows: int) -> list[CsvEmail]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise InvalidError(
            "The CSV file is not UTF-8 text. In Excel, save it as “CSV UTF-8”."
        ) from None
    columns, separator = _header(text)
    # Newlines stay as they are, because they belong to the emails.
    rows = csv.reader(io.StringIO(text, newline=""), delimiter=separator, strict=True)
    found: list[CsvEmail] = []
    number = empty = 0
    try:
        for number, row in enumerate(rows, start=1):
            if number == 1:
                continue
            if not any(cell.strip() for cell in row):
                empty += 1
                if empty > _MAX_EMPTY_ROWS:
                    raise InvalidError(
                        f"The CSV file holds more than {_MAX_EMPTY_ROWS:,} empty rows. Delete them."
                    )
                continue
            if len(row) != len(columns):
                raise InvalidError(
                    f"Row {number} of the CSV file has {len(row)} columns instead of "
                    f"{len(columns)}. Text with separators or line breaks needs quotes."
                )
            if len(found) == max_rows:
                raise InvalidError(
                    f"The CSV file holds more than {max_rows} emails. Split it into smaller files."
                )
            found.append(_email(number, dict(zip(columns, row, strict=True))))
    except csv.Error:
        raise InvalidError(
            f"The CSV file is damaged after row {number}. Check the quotes there."
        ) from None
    if not found:
        raise InvalidError("The CSV file has no emails below its header row.")
    return found


def _header(text: str) -> tuple[list[str], str]:
    """The column names and the separator. Excel writes semicolons in many countries."""
    first = next(io.StringIO(text, newline=""), "")
    if len(first) > 1000:
        _refuse_header()
    for separator in ",;":
        reader = csv.reader([first], delimiter=separator, strict=True)
        try:
            columns = [name.strip().lower() for name in next(reader, [])]
        except csv.Error:
            continue
        names = set(columns)
        known = names in _SOURCE or ("body" in names and names <= _SIMPLE)
        if known and len(names) == len(columns):
            return columns, separator
    _refuse_header()


def _refuse_header() -> NoReturn:
    raise InvalidError(
        "The first row of the CSV file must hold the column names: either source, or body with "
        "subject and sender. A name column may be added. Other columns are not accepted."
    )


def _email(number: int, cells: dict[str, str]) -> CsvEmail:
    subject = _one_line(cells.get("subject", ""))
    name = cells.get("name", "").strip() or f"Row {number}" + (f": {subject}" if subject else "")
    if "source" in cells:
        return CsvEmail(name, cells["source"].encode(), InputType.EMAIL)
    # A line break in a cell must not be able to add a line that looks like another field.
    fields = (("From", _one_line(cells.get("sender", ""))), ("Subject", subject))
    top = "\n".join(f"{label}: {value}" for label, value in fields if value)
    text = f"{top}\n\n{cells['body']}" if top else cells["body"]
    return CsvEmail(name, text.encode(), InputType.TEXT)


def _one_line(cell: str) -> str:
    return " ".join(cell.split())
