"""
tests/test_csv_export.py

MK64 / PRD R56: the CSV the export buttons produce.

Three buttons write files - "Export CSV" (Neuron Lab), "Export overlay CSV" (Run History), "Download .v"
(Hardware View) - and the CSV writer behind two of them had never been executed.

Probing it found three real defects in an exported, shared helper:

  * a value containing a **comma** produced an extra COLUMN ("a,b" → three fields);
  * a **quote** or a **newline** broke the file outright;
  * a row whose keys differed from the first row was **silently dropped** ({a:1},{b:2} → "a\\n1\\n").

The current callers pass numeric rows, so none of it bit yet. That is luck, not safety: it is an exported helper
with a name that promises CSV.
"""
from __future__ import annotations

import json
import pathlib
import subprocess

import pytest

from _bundle import ensure_bundle

ROOT = pathlib.Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend_react"
NODE = "node"


def _have_node_modules() -> bool:
    return (FRONTEND / "node_modules").exists()


pytestmark = pytest.mark.skipif(not _have_node_modules(), reason="frontend node_modules are not installed")


@pytest.fixture(scope="module", autouse=True)
def bundle():
    out = ensure_bundle()
    yield out


def _to_csv(rows_json: str) -> str:
    script = (
        'const { toCsv } = require("./components.bundle.cjs");'
        f"process.stdout.write(JSON.stringify(toCsv({rows_json})));"
    )
    res = subprocess.run([NODE, "-e", script], cwd=FRONTEND, capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr[-600:]
    return json.loads(res.stdout)


def test_a_plain_numeric_table_is_unchanged():
    """The case every current caller exercises: it must not change."""
    assert _to_csv('[{"t":1,"a":2},{"t":3,"a":4}]') == "t,a\n1,2\n3,4"


def _parse(text: str) -> list[list[str]]:
    """Parse with a real CSV reader: counting commas in the raw text counts the ones inside quotes too, which is
    the mistake this test made first."""
    import csv
    import io
    return list(csv.reader(io.StringIO(text)))


def test_a_comma_does_not_create_a_column():
    out = _to_csv('[{"label":"a,b","v":1}]')
    rows = _parse(out)
    assert rows == [["label", "v"], ["a,b", "1"]], rows
    assert len(rows[1]) == 2, "the quoted field must still be ONE field"


def test_a_quote_is_doubled_and_wrapped():
    out = _to_csv('[{"label":"say \\"hi\\"","v":1}]')
    assert _parse(out) == [["label", "v"], ['say "hi"', "1"]], out


def test_a_newline_stays_inside_one_field():
    out = _to_csv('[{"label":"a\\nb","v":1}]')
    assert _parse(out) == [["label", "v"], ["a\nb", "1"]], out


def test_a_row_missing_a_field_does_not_lose_data():
    """The union of keys: a row must not vanish because another row lacked a column."""
    out = _to_csv('[{"a":1},{"b":2}]')
    assert _parse(out) == [["a", "b"], ["1", ""], ["", "2"]], out


def test_empty_input_is_an_empty_file():
    assert _to_csv("[]") == ""
    assert _to_csv("null") == ""
