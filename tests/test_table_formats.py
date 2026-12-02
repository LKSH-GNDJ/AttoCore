"""
tests/test_table_formats.py

MK50 / PRD R42: the formats a user actually pastes.

`parse_table` was already hardened (MK17: size, non-finite, duplicates, negatives, minimum rows). What it had
never been checked against is the *shape* of a real export, so this probes a battery of them.

Result: everything common worked — CSV, TSV, space, semicolon, CRLF, blank lines, comments, quoted fields, extra
columns, unit headers, negative gate voltages — and one did not. A spreadsheet exported under an EU/Indian locale
writes `0,2;1,2e-9`: semicolon separators with comma decimals. That failed with "gate voltages must be distinct",
which tells the user nothing about what is wrong.

Since the whole project is waiting on a measured table from a user, a parser that rejects the file their
spreadsheet produces is the most expensive bug in it.
"""
from __future__ import annotations

import pytest

from backend.core.calibrate import parse_table

ROWS = [(0.1 * i, 1e-9 * (i + 1)) for i in range(1, 10)]


def _dot(sep=",", header="", end="\n"):
    return header + "".join(f"{a:.1f}{sep}{b:.2e}{end}" for a, b in ROWS)


@pytest.mark.parametrize("name,text", [
    ("csv", _dot()),
    ("tsv", _dot("\t")),
    ("space", _dot(" ")),
    ("semicolon", _dot(";")),
    ("crlf", _dot(end="\r\n")),
    ("blank lines", _dot(end="\n\n")),
    ("comments", "# measured 2026-11-14\n" + _dot()),
    ("header with units", _dot(header="Vg (V), C (F/cm2)\n")),
    ("quoted fields", "".join(f'"{a:.1f}","{b:.2e}"\n' for a, b in ROWS)),
    ("three columns", "".join(f"{a:.1f},{b:.2e},5.0\n" for a, b in ROWS)),
])
def test_the_common_export_formats_parse(name, text):
    vg, c = parse_table(text)
    assert len(vg) == 9, name
    assert vg[0] == pytest.approx(0.1) and vg[-1] == pytest.approx(0.9)


def test_decimal_commas_from_a_spreadsheet_parse():
    """The Excel/Calc export under an EU or Indian locale: `;` separators, `,` decimals (MK50)."""
    text = "".join(f"{a:.1f}".replace(".", ",") + ";" + f"{b:.2e}".replace(".", ",") + "\n" for a, b in ROWS)
    vg, c = parse_table(text)
    assert len(vg) == 9
    assert vg[0] == pytest.approx(0.1) and vg[-1] == pytest.approx(0.9)
    assert c[0] == pytest.approx(2e-9)


def test_a_semicolon_file_with_dot_decimals_still_works():
    """The decimal-comma branch must not capture a semicolon-separated file that uses dots."""
    vg, _c = parse_table(_dot(";"))
    assert vg[0] == pytest.approx(0.1)


@pytest.mark.parametrize("name,text,expected", [
    ("too few rows", "".join(f"{a:.1f},{b:.2e}\n" for a, b in ROWS[:6]), "at least 8"),
    ("duplicate vg", _dot() + "0.1,1e-9\n", "distinct"),
    ("negative value", "".join(f"{a:.1f},{-b:.2e}\n" for a, b in ROWS), "negative"),
    ("nan", "".join(f"{a:.1f},nan\n" for a, b in ROWS), "non-finite"),
    ("too large", "0,1\n" * 200001, "too large"),
])
def test_the_rejections_say_what_is_wrong(name, text, expected):
    """A rejection is fine; a rejection that does not say why is what wastes a user's afternoon."""
    with pytest.raises(ValueError) as exc:
        parse_table(text)
    assert expected in str(exc.value).lower(), (name, str(exc.value))
