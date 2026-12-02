"""The GUI theme is checked, not just looked at.

Contrast is computed from the tokens in frontend_react/src/styles.css (WCAG AA, 4.5:1 for text), the retired
dark/neon palette must not creep back into any component, and the sidebar grouping must reach every screen."""
from __future__ import annotations

import pathlib
import re

import pytest

SRC = pathlib.Path(__file__).resolve().parent.parent / "frontend_react" / "src"
CSS = (SRC / "styles.css").read_text()


def _tokens() -> dict[str, str]:
    block = re.search(r":root\s*\{(.*?)\}", CSS, re.S).group(1)
    return dict(re.findall(r"--([a-z-]+)\s*:\s*(#[0-9a-fA-F]{6})", block))


def _lum(hex_: str) -> float:
    rgb = [int(hex_[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _ratio(a: str, b: str) -> float:
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


T = _tokens()
SURFACES = ["paper", "raised", "sunk"]


@pytest.mark.parametrize("fg", ["ink", "muted", "accent", "signal", "ok", "warn"])
@pytest.mark.parametrize("bg", SURFACES)
def test_text_colours_meet_AA_on_every_surface(fg, bg):
    assert _ratio(T[fg], T[bg]) >= 4.5, (fg, bg, round(_ratio(T[fg], T[bg]), 2))


def test_button_and_chip_text_meet_AA():
    assert _ratio(T["accent-ink"], T["accent"]) >= 4.5
    assert _ratio(T["accent"], T["accent-soft"]) >= 4.5


def test_the_tokens_the_css_relies_on_exist():
    for name in ("paper", "raised", "sunk", "line", "ink", "muted", "accent", "signal", "ok", "warn"):
        assert name in T
    # every var(--x) used in the stylesheet is defined
    used = set(re.findall(r"var\(--([a-z-]+)\)", CSS))
    defined = set(re.findall(r"--([a-z-]+)\s*:", CSS))
    assert used <= defined, used - defined


RETIRED = ["#0f1117", "#0b0d13", "#e6e8ee", "#181b25", "#2a2f3d", "#8b93a7", "#7dd3fc", "#fbbf24", "#34d399",
           "#a78bfa", "#f472b6", "#f97373", "#38bdf8"]


def test_no_retired_dark_or_neon_colour_is_left_anywhere():
    for path in list(SRC.rglob("*.jsx")) + list(SRC.rglob("*.js")) + [SRC / "styles.css"]:
        text = path.read_text().lower()
        left = [c for c in RETIRED if c in text]
        assert not left, f"{path.name} still uses {left}"


def test_chart_series_colours_are_distinguishable_from_the_page():
    """Every hex used as a chart stroke/fill must be at least 3:1 against white (the tooltip/plot surface)."""
    bad = []
    for path in SRC.rglob("components/*.jsx"):
        # gridlines are meant to be faint, so lines that draw a CartesianGrid are not series
        text = "\n".join(ln for ln in path.read_text().splitlines() if "CartesianGrid" not in ln)
        for hexv in set(re.findall(r'(?:stroke|fill)="(#[0-9a-fA-F]{6})"', text)):
            if _ratio(hexv, "#ffffff") < 3.0:
                bad.append((path.name, hexv))
    assert not bad, bad


def test_every_screen_is_reachable_from_the_sidebar():
    app = (SRC / "App.jsx").read_text()
    tabs = re.findall(r'"([^"]+)"', re.search(r"const TABS = \[(.*?)\];", app, re.S).group(1))
    groups = re.search(r"const GROUPS = \[(.*?)\n\];", app, re.S).group(1)
    listed = re.findall(r'"([^"]+)"', " ".join(re.findall(r"tabs: \[(.*?)\]", groups)))
    assert set(listed) <= set(tabs), set(listed) - set(tabs)          # no stale names in the groups
    assert len(listed) == len(set(listed))                            # nothing listed twice
    assert "const rest = TABS.filter" in app                          # anything unlisted still shows up under "More"
