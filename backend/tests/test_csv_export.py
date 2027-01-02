import csv
import io
from datetime import datetime, timedelta, timezone

import pytest

from app.models.audit_log import AuditOutcome
from app.services.csv_export import build_csv, csv_response, csv_safe #type: ignore 

DANGEROUS = {
    "equals": ("=1+1", "'=1+1"),
    "plus": ("+1", "'+1"),
    "minus": ("-1+2", "'-1+2"),
    "at": ("@SUM(A1)", "'@SUM(A1)"),
    "tab": ("\t=1", "'\t=1"),
    "carriage-return": ("\r=1", "'\r=1"),
}


@pytest.mark.parametrize("raw,expected", DANGEROUS.values(), ids=DANGEROUS.keys())
def test_formula_starts_are_neutralised(raw: str, expected: str) -> None:
    assert csv_safe(raw) == expected


def test_ordinary_text_is_left_alone() -> None:
    for text in ("plain text", "a=b", "x+y", "", "1-2", "O'Brien"):
        assert csv_safe(text) == text


def test_awkward_text_survives_a_round_trip() -> None:
    rows = [["x, y", 'say "hi"'], ["line1\nline2", "ok"]]
    parsed = list(csv.reader(io.StringIO(build_csv(["a", "b"], rows))))
    assert parsed == [["a", "b"], *rows]


def test_values_are_formatted_by_type() -> None:
    plus_two = timezone(timedelta(hours=2))
    row = [None, True, False, 5, -5, 1.5, datetime(2026, 12, 1, 14, 0, tzinfo=plus_two), AuditOutcome.DENIED]
    parsed = list(csv.reader(io.StringIO(build_csv(list("abcdefgh"), [row]))))
    assert parsed[1] == ["", "true", "false", "5", "-5", "1.5", "2026-12-01T12:00:00+00:00", "DENIED"]


def test_a_naive_datetime_is_treated_as_utc() -> None:
    parsed = list(csv.reader(io.StringIO(build_csv(["t"], [[datetime(2026, 12, 1, 12, 0)]]))))
    assert parsed[1] == ["2026-12-01T12:00:00+00:00"]


def test_dangerous_text_is_neutralised_inside_a_file() -> None:
    parsed = list(csv.reader(io.StringIO(build_csv(["cell"], [["=cmd|' /C calc'!A0"]]))))
    assert parsed[1][0] == "'=cmd|' /C calc'!A0"


def test_the_download_response_headers() -> None:
    response = csv_response("a,b\r\n", "x.csv")
    assert response.status_code == 200 and response.body == b"a,b\r\n"
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["content-disposition"] == 'attachment; filename="x.csv"'
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"