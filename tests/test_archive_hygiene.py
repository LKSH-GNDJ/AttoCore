"""Audit F5: the release archive never carries build debris, whatever the working tree looks like."""
import pathlib
import subprocess
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools import make_archive   # noqa: E402

FORBIDDEN_PARTS = {"__pycache__", "build", "node_modules", ".pytest_cache", ".ruff_cache"}


def _names(with_gui=False):
    return [p.relative_to(ROOT).as_posix() for p in make_archive.files(with_gui)]


def test_archive_has_no_debris_even_when_the_tree_does(tmp_path, monkeypatch):
    debris = [ROOT / "build" / "lib" / "x.py", ROOT / "attospike.egg-info" / "PKG-INFO",
              ROOT / "backend" / "__pycache__" / "z.cpython-313.pyc", ROOT / "data" / "runs.db"]
    created = []
    try:
        for d in debris:
            if not d.exists():
                d.parent.mkdir(parents=True, exist_ok=True)
                d.write_text("x")
                created.append(d)
        names = _names()
        for n in names:
            assert not (set(pathlib.PurePosixPath(n).parts) & FORBIDDEN_PARTS), n
            assert not n.endswith((".pyc", ".db")) and ".egg-info" not in n, n
        assert "backend/api.py" in names and "hdl/stdp_update.v" in names and "VERSION" in names
    finally:
        for d in created:
            d.unlink()
            for parent in (d.parent, d.parent.parent):
                try:
                    parent.rmdir()
                except OSError:
                    pass


def test_gui_dist_only_with_the_flag():
    dist = ROOT / "frontend_react" / "dist" / "index.html"
    if not dist.exists():
        return
    assert not any(n.startswith("frontend_react/dist/") for n in _names(False))
    assert any(n.startswith("frontend_react/dist/") for n in _names(True))


def test_cli_writes_a_readable_zip(tmp_path):
    out = tmp_path / "a.zip"
    subprocess.run([sys.executable, str(ROOT / "tools" / "make_archive.py"), str(out)], check=True, capture_output=True)
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
        assert all(n.startswith("attospike/") for n in z.namelist())
