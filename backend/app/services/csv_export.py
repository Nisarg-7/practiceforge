"""Building CSV files safely.

SECURITY: spreadsheet formula injection. A cell that starts with = + - @ (or a tab or
carriage return) can run as a formula when the file is opened in Excel or Sheets. Problem titles,
email addresses and other text come from users, so every TEXT cell is neutralised with a
leading single quote. Numbers are written as numbers and never touched, so -5 stays -5.
"""

import csv
import enum
import io
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone

from fastapi import Response

_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(value: str) -> str:
    if value and value[0] in _FORMULA_STARTS:
        return "'" + value
    return value


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, enum.Enum):
        value = value.value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat()
    if isinstance(value, (int, float)):
        return str(value)
    return csv_safe(str(value))


def build_csv(header: Sequence[str], rows: Iterable[Sequence]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)  # RFC 4180 style: quotes where needed, CRLF line endings
    writer.writerow(header)
    for row in rows:
        writer.writerow([_cell(value) for value in row])
    return buffer.getvalue()


def csv_response(content: str, filename: str) -> Response:
    """A download response. The filename is always one of our own constants, never user input."""
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",  # reports hold personal data: never cache them
            "X-Content-Type-Options": "nosniff",
        },
    )