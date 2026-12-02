"""
backend/core/persistence.py

Persist simulation runs (with full traces) to SQLite so the GUI can show
history and compare two runs. Uses only the stdlib sqlite3 module.

The database file lives at data/runs.db (already gitignored).

MK2 changes (see MK2_CHANGELOG.md):
  * traces are stored zlib-compressed in a BLOB column (trace_z). One maximum-size crossbar run
    used to add ~836 kB of JSON to the file; the same run is now roughly a fifth of that.
  * the table is pruned to ATTOSPIKE_MAX_RUNS rows (default 500) after every insert, so a long
    session cannot grow the file without bound.
  * an index on (kind, created_at) keeps the history listing off a full scan.
  * get_run() can skip the trace, so a client that only wants the parameters does not download
    megabytes. Old databases (trace_json) still open.
"""

from __future__ import annotations
import json
import os
import sqlite3
import time
import zlib
from pathlib import Path
from contextlib import contextmanager

DATA_DIR = Path(os.environ.get("ATTOSPIKE_DATA_DIR") or (Path(__file__).resolve().parent.parent.parent / "data"))
DB_PATH = DATA_DIR / "runs.db"
MAX_RUNS = int(os.environ.get("ATTOSPIKE_MAX_RUNS", "500"))

# sqlite3 executes one statement per call, so the table and the index are separate.
SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,               -- 'single_neuron' | 'crossbar' | 'crossbar_stdp'
    created_at REAL NOT NULL,
    params_json TEXT NOT NULL,        -- request parameters, as submitted
    summary_json TEXT NOT NULL        -- small summary (spike counts etc), NOT the full trace
)
"""
INDEX = "CREATE INDEX IF NOT EXISTS runs_kind_created ON runs (kind, created_at DESC)"


@contextmanager
def _connect():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute(SCHEMA)
        conn.execute(INDEX)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(runs)")]
        if "trace_json" not in cols:      # migrate databases created before v0.3
            conn.execute("ALTER TABLE runs ADD COLUMN trace_json TEXT")
        if "trace_z" not in cols:         # MK2: compressed traces
            conn.execute("ALTER TABLE runs ADD COLUMN trace_z BLOB")
        yield conn
        conn.commit()
    finally:
        conn.close()


def _encode(trace: dict | None) -> bytes | None:
    if trace is None:
        return None
    return zlib.compress(json.dumps(trace, separators=(",", ":")).encode("utf-8"), 6)


def _decode(row) -> dict | None:
    if row["trace_z"] is not None:
        return json.loads(zlib.decompress(row["trace_z"]).decode("utf-8"))
    if row["trace_json"]:
        return json.loads(row["trace_json"])
    return None


def _prune(conn) -> None:
    """Keep the newest MAX_RUNS rows. Cheap: one DELETE with a subquery, only when over the limit."""
    if MAX_RUNS <= 0:
        return
    n = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
    if n <= MAX_RUNS:
        return
    conn.execute("DELETE FROM runs WHERE id NOT IN "
                 "(SELECT id FROM runs ORDER BY created_at DESC LIMIT ?)", (MAX_RUNS,))


def save_run(kind: str, params: dict, summary: dict, trace: dict | None = None) -> int:
    """Persist a run: parameters, a small summary, and (v0.3+) the FULL per-step trace, compressed,
    so two runs can be overlaid later without re-running. Prunes old rows past MAX_RUNS."""
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO runs (kind, created_at, params_json, summary_json, trace_z) VALUES (?, ?, ?, ?, ?)",
            (kind, time.time(), json.dumps(params), json.dumps(summary), _encode(trace)),
        )
        run_id = cur.lastrowid
        _prune(conn)
        return run_id


def get_run(run_id: int, with_trace: bool = True) -> dict | None:
    with _connect() as conn:
        conn.row_factory = sqlite3.Row
        r = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if r is None:
            return None
        return {"id": r["id"], "kind": r["kind"], "created_at": r["created_at"],
                "params": json.loads(r["params_json"]), "summary": json.loads(r["summary_json"]),
                "trace": _decode(r) if with_trace else None,
                "has_trace": r["trace_z"] is not None or bool(r["trace_json"])}


def list_runs(kind: str | None = None, limit: int = 50) -> list[dict]:
    limit = max(1, min(int(limit), 500))          # MK2: SQLite treats LIMIT -1 as "everything"
    with _connect() as conn:
        conn.row_factory = sqlite3.Row
        if kind:
            rows = conn.execute(
                "SELECT id, kind, created_at, params_json, summary_json, (trace_z IS NOT NULL OR trace_json IS NOT NULL) AS has_trace "
                "FROM runs WHERE kind = ? ORDER BY created_at DESC LIMIT ?", (kind, limit)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, kind, created_at, params_json, summary_json, (trace_z IS NOT NULL OR trace_json IS NOT NULL) AS has_trace "
                "FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [
            {
                "id": r["id"],
                "kind": r["kind"],
                "created_at": r["created_at"],
                "params": json.loads(r["params_json"]),
                "summary": json.loads(r["summary_json"]),
                "has_trace": bool(r["has_trace"]),
            }
            for r in rows
        ]


def delete_all_runs():
    """Escape hatch for the GUI's 'reset my data' button / for tests."""
    with _connect() as conn:
        conn.execute("DELETE FROM runs")


def stats() -> dict:
    """Row count and file size, for the Run History screen."""
    with _connect() as conn:
        n = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        oldest = conn.execute("SELECT MIN(created_at) FROM runs").fetchone()[0]
    return {"runs": n, "max_runs": MAX_RUNS, "db_bytes": DB_PATH.stat().st_size if DB_PATH.exists() else 0,
            "oldest": oldest}
