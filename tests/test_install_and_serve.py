"""
tests/test_install_and_serve.py

MK33 / PRD R25: the product as a user installs and runs it.

Every other test runs from the source tree, in-process, through TestClient. None of them exercises the path a
user actually takes: `pip install .`, then `attospike`, then a browser against a real socket. The first
execution of that path found that the documented `attospike` console script had **never worked** -
`pyproject.toml` declared `packages` but not `py-modules`, so `cli.py` was not installed and the entry point
died with ModuleNotFoundError.

This is a slow test: it builds a virtualenv, installs the tree into it, and starts a real uvicorn server.
"""
from __future__ import annotations

import json
import pathlib
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def venv(tmp_path_factory):
    """A virtualenv with the tree installed, exactly as `pip install .` would leave it."""
    if shutil.which("python3") is None:
        pytest.skip("no python3")
    d = tmp_path_factory.mktemp("venv")
    vdir = d / "v"
    subprocess.run([sys.executable, "-m", "venv", str(vdir)], check=True, capture_output=True, timeout=180)
    pip = vdir / "bin" / "pip"
    # keep the ambient environment: a stripped one drops HTTPS_PROXY and pip cannot reach an index
    import os
    env = {**os.environ, "PIP_USER": "0"}
    res = subprocess.run([str(pip), "install", "--no-user", "--quiet", str(ROOT)],
                         capture_output=True, text=True, timeout=280, env=env)
    assert res.returncode == 0, res.stdout[-1500:] + res.stderr[-1500:]
    return vdir


@pytest.mark.slow
def test_the_documented_console_script_works_after_install(venv):
    """`attospike` is the first command a new user types. It did not exist on an install until MK33."""
    exe = venv / "bin" / "attospike"
    assert exe.exists(), "the console script was not created"
    res = subprocess.run([str(exe), "--help"], capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "simulate" in res.stdout and "hdl" in res.stdout


@pytest.mark.slow
def test_the_cli_runs_a_simulation_from_the_installed_package(venv):
    res = subprocess.run([str(venv / "bin" / "attospike"), "simulate", "--width", "6", "--shift-n", "2",
                          "--steps", "16"], capture_output=True, text=True, timeout=120)
    assert res.returncode == 0, res.stderr[-800:]
    assert json.loads(res.stdout)["v_trace"], "the CLI printed no trace"


@pytest.mark.slow
def test_the_server_answers_over_a_real_socket_and_serves_the_gui(venv):
    """TestClient is in-process: it never proves that a socket, the static mount or the wire protocol work."""
    port = _free_port()
    proc = subprocess.Popen([str(venv / "bin" / "python"), "-m", "uvicorn", "backend.api:app",
                             "--port", str(port), "--log-level", "error"],
                            cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(150):
            try:
                with urllib.request.urlopen(base + "/api/health", timeout=2) as r:
                    health = json.load(r)
                break
            except Exception:
                time.sleep(0.2)
        else:
            pytest.fail("the server never answered on " + base)

        assert health["version"], health

        with urllib.request.urlopen(base + "/", timeout=10) as r:
            html = r.read().decode()
        assert 'id="root"' in html, "the GUI index was not served"

        req = urllib.request.Request(base + "/api/tcad/mosfet", data=json.dumps({"l_um": 0.15}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=90) as r:
            assert json.load(r)["scalars"]["vt"] > 0

        bad = urllib.request.Request(base + "/api/tcad/mosfet",
                                     data=json.dumps({"l_um": 0.15, "bogus": 1}).encode(),
                                     headers={"Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(bad, timeout=10)
        assert exc.value.code == 422, "the strict schema must reject unknown fields over the wire too"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_the_console_script_is_declared_and_its_module_is_shipped():
    """The defect was a packaging declaration, so the declaration is what gets checked here (fast test)."""
    cfg = (ROOT / "pyproject.toml").read_text()
    assert '[project.scripts]' in cfg
    assert 'attospike = "cli:main"' in cfg
    assert "py-modules" in cfg and '"cli"' in cfg, "cli.py is a root module and must be declared as one"
    assert (ROOT / "cli.py").exists()
