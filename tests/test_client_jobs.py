"""Audit F9: the GUI's fetch helper must follow a job hand-off AND accept POST /api/jobs, which answers 202 with the
job record itself. The helper used to read that body twice and throw "body stream already read", so the Verification
screen's "Run formal proofs" and "Run configuration sweep" buttons failed in a real browser while every Python test
passed. This runs the real client.js in node against a fake fetch."""
import pathlib
import shutil
import subprocess

import pytest

FRONTEND = pathlib.Path(__file__).resolve().parent.parent / "frontend_react"
ESBUILD = FRONTEND / "node_modules" / ".bin" / "esbuild"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not (ESBUILD.exists() and NODE), reason="node / frontend deps not installed")

DRIVER = r"""
const c = require("./client_bundle.js");
const calls = [];
// Like a real Response, the body can be read once; a second read throws exactly as the browser does.
const json = (status, body) => { let used = false; const take = () => { if (used) throw new TypeError("Failed to execute 'json' on 'Response': body stream already read"); used = true; };
  return { status, ok: status < 400, json: async () => { take(); return body; }, text: async () => { take(); return JSON.stringify(body); } }; };
let polls = 0;
global.fetch = async (url, opts = {}) => {
  calls.push(`${opts.method || "GET"} ${url}`);
  if (url.endsWith("/jobs") && opts.method === "POST") return json(202, { id: "j1", status: "queued" });
  if (url.endsWith("/jobs/j1")) { polls++; return json(200, polls < 2 ? { id: "j1", status: "running" } : { id: "j1", status: "done", result: { ok: 42 } }); }
  if (url.endsWith("/slow")) return json(202, { job_id: "j2" });
  if (url.endsWith("/jobs/j2")) return json(200, { id: "j2", status: "done", result: { slow: true } });
  return json(404, { detail: "nope" });
};
(async () => {
  const out = {};
  out.runJob = await c.runJob("verify_formal", {}, { intervalMs: 5 });
  out.submit = await c.jobSubmit("verify_formal", {});
  out.handoff = await c.post("/slow", {}).catch((e) => ({ error: String(e) }));
  console.log(JSON.stringify(out));
})().catch((e) => { console.log(JSON.stringify({ crash: String(e) })); process.exit(1); });
"""


def test_runjob_and_handoff_both_work(tmp_path):
    # `post` is module-private; export it for the test by appending an export to a copy of the same source
    src = (FRONTEND / "src/api/client.js").read_text() + "\nexport { post };\n"
    (tmp_path / "client_src.js").write_text(src)
    subprocess.run([str(ESBUILD), str(tmp_path / "client_src.js"), "--bundle", "--platform=node", "--format=cjs",
                    f"--outfile={tmp_path / 'client_bundle.js'}", '--define:import.meta.env={"VITE_API_BASE":"/api"}', "--log-level=error"],
                   check=True, capture_output=True)
    (tmp_path / "driver.js").write_text(DRIVER)
    res = subprocess.run([NODE, "driver.js"], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stdout + res.stderr
    import json
    out = json.loads(res.stdout.strip().splitlines()[-1])
    assert out["runJob"] == {"ok": 42}
    assert out["submit"]["id"] == "j1"                  # the 202 body is returned, not re-read
    assert out["handoff"] == {"slow": True}             # a real hand-off (job_id) is still followed


def test_the_test_can_fail(tmp_path):
    """Put the old behaviour back (no early return) and the driver must crash."""
    src = (FRONTEND / "src/api/client.js").read_text()
    assert "return handoff;" in src
    broken = src.replace("    return handoff;\n", "") + "\nexport { post };\n"
    (tmp_path / "client_src.js").write_text(broken)
    subprocess.run([str(ESBUILD), str(tmp_path / "client_src.js"), "--bundle", "--platform=node", "--format=cjs",
                    f"--outfile={tmp_path / 'client_bundle.js'}", '--define:import.meta.env={"VITE_API_BASE":"/api"}', "--log-level=error"],
                   check=True, capture_output=True)
    (tmp_path / "driver.js").write_text(DRIVER)
    res = subprocess.run([NODE, "driver.js"], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert res.returncode != 0 and "body stream already read" in res.stdout, res.stdout + res.stderr
