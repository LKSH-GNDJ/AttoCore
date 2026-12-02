"""The repository front page must not break: every image and brand file the README names exists, the logos are the
current palette (no retired neon), and the screenshots are real PNGs of a sensible size."""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text()
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _local_refs() -> set[str]:
    refs = set(re.findall(r"!\[[^\]]*\]\(([^)\s]+)\)", README))
    refs |= set(re.findall(r'(?:src|srcset)="([^"]+)"', README))
    return {r for r in refs if not r.startswith(("http://", "https://"))}


def test_every_image_the_readme_names_exists():
    refs = _local_refs()
    assert any(r.startswith("assets/brand/") for r in refs) and any(r.startswith("docs/images/") for r in refs)
    missing = [r for r in refs if not (ROOT / r).is_file()]
    assert not missing, missing


def test_the_brand_set_is_complete_and_uses_the_current_palette():
    brand = ROOT / "assets" / "brand"
    for name in ("attospike_logo.svg", "attospike_logo_white.svg", "attospike_icon.svg", "attospike_icon_white.svg",
                 "attospike_logo_1800.png"):
        assert (brand / name).is_file(), name
    for svg in brand.glob("*.svg"):
        text = svg.read_text().lower()
        assert text.lstrip().startswith("<svg"), svg.name
        for neon in ("#7dd3fc", "#38bdf8", "#f97373", "#0f1117", "#e6e8ee"):
            assert neon not in text, (svg.name, neon)
        assert "<text" not in text, f"{svg.name}: the wordmark must be paths, so it renders without the font"
    assert not (ROOT / "attospike_logo.svg").exists() and not (ROOT / "attospike_mark.svg").exists()


def test_screenshots_are_real_png_files():
    shots = sorted((ROOT / "docs" / "images").glob("*.png"))
    assert len(shots) >= 3
    for png in shots:
        data = png.read_bytes()
        assert data.startswith(PNG_MAGIC) and 20_000 < len(data) < 2_000_000, png.name


# ---- authorship: one repository URL and one author name, everywhere they appear ----
REPO = "https://github.com/LKSH-GNDJ/AttoSpike"
AUTHOR = "Lokesh Gundoju"


def test_the_author_and_repository_are_stated_consistently():
    import json

    app = (ROOT / "frontend_react" / "src" / "App.jsx").read_text()
    assert AUTHOR in app and REPO in app and 'rel="noopener noreferrer"' in app   # sidebar footer, safe external link
    pyproject = (ROOT / "pyproject.toml").read_text()
    assert AUTHOR in pyproject and f'Source = "{REPO}"' in pyproject
    pkg = json.loads((ROOT / "frontend_react" / "package.json").read_text())
    assert AUTHOR in pkg["author"] and pkg["homepage"] == REPO
    assert f"repository-code: \"{REPO}\"" in (ROOT / "CITATION.cff").read_text()
    assert AUTHOR in (ROOT / "LICENSE").read_text() and REPO in README
    api = (ROOT / "backend" / "api.py").read_text()
    assert f'"url": "{REPO}"' in api and AUTHOR in api
    # no other repository owner/name sneaks in
    for path in [ROOT / "README.md", ROOT / "frontend_react" / "src" / "App.jsx", ROOT / "pyproject.toml"]:
        for url in re.findall(r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", path.read_text()):
            assert url.lower().startswith("lksh-gndj/attospike"), (path.name, url)
