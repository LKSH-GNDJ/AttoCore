"""
backend/core/persistence.py

Phase 2, impact pick #3: persist simulation runs to SQLite so the GUI can
show history and comparisons, per Phase 1 README's "Suggested Phase 3"
note. Uses only the stdlib sqlite3 module -- no new dependency, no license
question.

The database file lives at data/runs.db (already gitignored).
"""

from __future__ import annotations
import json
import sqlite3
import time
from pathlib import Path
from contextlib import contextmanager

DB_PATH = Path(__file__).resolve().parent.parent.parent / "data" / "runs.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,               -- 'single_neuron' | 'crossbar' | 'crossbar_stdp'
    created_at REAL NOT NULL,
    params_json TEXT NOT NULL,        -- request parameters, as submitted
    summary_json TEXT NOT NULL        -- small summary (spike counts etc), NOT the full trace
);
"""


@contextmanager
def _connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def save_run(kind: str, params: dict, summary: dict) -> int:
    """Persist a run's parameters + a small summary (not the full trace --
    keep the DB light; the GUI can always re-run to get the full trace back
    since the simulation is deterministic given params + seed)."""
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO runs (kind, created_at, params_json, summary_json) VALUES (?, ?, ?, ?)",
            (kind, time.time(), json.dumps(params), json.dumps(summary)),
        )
        return cur.lastrowid


def list_runs(kind: str | None = None, limit: int = 50) -> list[dict]:
    with _connect() as conn:
        conn.row_factory = sqlite3.Row
        if kind:
            rows = conn.execute(
                "SELECT * FROM runs WHERE kind = ? ORDER BY created_at DESC LIMIT ?", (kind, limit)
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM runs ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [
            {
                "id": r["id"],
                "kind": r["kind"],
                "created_at": r["created_at"],
                "params": json.loads(r["params_json"]),
                "summary": json.loads(r["summary_json"]),
            }
            for r in rows
        ]


def delete_all_runs():
    """Escape hatch for the GUI's 'reset my data' button / for tests."""
    with _connect() as conn:
        conn.execute("DELETE FROM runs")
