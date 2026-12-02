"""Audit F7: the release label is written once (VERSION) and the packaging metadata must agree with it."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent


def test_pyproject_local_version_matches_VERSION():
    label = (ROOT / "VERSION").read_text().strip()
    m = re.search(r'^version = "([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.M)
    assert m, "no version in pyproject.toml"
    assert m.group(1).split("+")[-1] == label.lower(), f"pyproject says {m.group(1)}, VERSION says {label}"


def test_citation_base_version_matches_pyproject_base():
    base = re.search(r'^version = "([^"+]+)', (ROOT / "pyproject.toml").read_text(), re.M).group(1)
    cff = re.search(r"^version:\s*([\d.]+)", (ROOT / "CITATION.cff").read_text(), re.M).group(1)
    assert cff == base
