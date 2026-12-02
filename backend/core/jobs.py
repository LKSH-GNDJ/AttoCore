"""
backend/core/jobs.py

Run one long operation off the request thread (MK2).

Before MK2 the slow endpoints were plain synchronous handlers: /api/verify/sweep takes about a
minute at its default two seeds, /api/synth up to two, /api/tcad/calibrate about two. FastAPI runs
sync handlers in a worker threadpool, so a second visitor waited behind the first with no way to
see progress and no way to cancel.

This module is deliberately small: one thread pool, one dict of jobs, no persistence, no broker.
A job is submitted, polled, and its result kept until MAX_KEPT finished jobs exist. If the process
restarts, unfinished jobs are gone - the client sees a 404 and resubmits. That is an honest limit
for a single-user local tool, and it is written down in MK2_CHANGELOG.md.

A job's `result` is the same payload the synchronous endpoint returns, so a client can start on the
sync call and move to the job call without changing how it reads the answer.
"""
from __future__ import annotations
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

MAX_KEPT = 50
MAX_WORKERS = 2
# MK17 (review F2/F3): the queue used to be unbounded and a job had no deadline. Both are now bounded, and
# the bounds are module-level so a test can reason about them.
MAX_QUEUED = 32
JOB_TIMEOUT_S = float(os.environ.get("ATTOSPIKE_JOB_TIMEOUT_S", "900"))

_POOL = ThreadPoolExecutor(max_workers=MAX_WORKERS, thread_name_prefix="attospike-job")
_JOBS: dict[str, dict] = {}
_ORDER: list[str] = []
_LOCK = threading.Lock()

# op name -> (callable(payload: dict) -> dict, human label). Filled by api.py at import time so this
# module has no import cycle with the things it runs.
_REGISTRY: dict[str, tuple] = {}


def register(op: str, fn, label: str, payload_model=None) -> None:
    """Register an operation. `payload_model` is a pydantic model; if given, the payload is validated at
    SUBMIT time (MK17, review F9) so a bad payload is a 422 rather than an error surfacing later from
    inside a job."""
    _REGISTRY[op] = (fn, label, payload_model)


def ops() -> list[dict]:
    return [{"op": k, "label": v[1]} for k, v in _REGISTRY.items()]


def _queued_count() -> int:
    return sum(1 for r in _JOBS.values() if r["status"] in ("queued", "running"))


def _trim() -> None:
    """Keep the job table small: drop the oldest *finished* jobs once MAX_KEPT records exist."""
    while len(_ORDER) > MAX_KEPT:
        for i, jid in enumerate(_ORDER):
            if _JOBS.get(jid, {}).get("status") in ("done", "error"):
                _ORDER.pop(i)
                _JOBS.pop(jid, None)
                break
        else:
            break


def submit(op: str, payload: dict | None = None) -> dict:
    if op not in _REGISTRY:
        raise ValueError(f"unknown job op {op!r}; known: {sorted(_REGISTRY)}")
    fn, label, model = _REGISTRY[op]
    payload = payload or {}
    if model is not None:
        try:
            payload = model.model_validate(payload).model_dump(exclude_none=True)
        except Exception as e:                       # pydantic ValidationError
            raise ValueError(f"bad payload for {op!r}: {str(e).splitlines()[0]}")
    jid = uuid.uuid4().hex[:12]
    rec = {"id": jid, "op": op, "label": label, "payload": payload or {},
           "status": "queued", "submitted_at": time.time(),
           "started_at": None, "finished_at": None, "duration_s": None,
           "result": None, "error": None}
    with _LOCK:
        if _queued_count() >= MAX_QUEUED:
            raise ValueError(f"job queue is full ({MAX_QUEUED} queued or running); wait for one to finish")
        _JOBS[jid] = rec
        _ORDER.append(jid)
        _trim()

    def _run():
        with _LOCK:
            rec["status"] = "running"
            rec["started_at"] = time.time()
        try:
            # MK17 (review F3): a hung operation used to hold one of the two workers forever. The work runs
            # in a daemon thread so the pool can time it out and move on. A thread cannot be killed in
            # Python, so an abandoned job keeps running in the background until it returns - it is simply no
            # longer waited for, and its result is discarded.
            box: dict = {}

            def _work():
                try:
                    box["out"] = fn(payload or {})
                except Exception as e:               # captured and re-raised in the caller's context
                    box["err"] = e

            th = threading.Thread(target=_work, daemon=True, name=f"attospike-job-{jid}")
            th.start()
            th.join(JOB_TIMEOUT_S)
            if th.is_alive():
                with _LOCK:
                    rec["error"] = f"TimeoutError: job exceeded {JOB_TIMEOUT_S:.0f} s"
                    rec["status"] = "error"
            elif "err" in box:
                raise box["err"]
            else:
                with _LOCK:
                    rec["result"] = box.get("out")
                    rec["status"] = "done"
        except Exception as e:                       # the job fails, the server does not
            with _LOCK:
                rec["error"] = f"{type(e).__name__}: {e}"
                rec["status"] = "error"
        finally:
            with _LOCK:
                rec["finished_at"] = time.time()
                if rec["started_at"]:
                    rec["duration_s"] = round(rec["finished_at"] - rec["started_at"], 2)
                # MK17 (review F2): trim when a job FINISHES, not only when one is submitted. Before this,
                # a drained queue stayed resident until the next submission arrived.
                _trim()

    _POOL.submit(_run)
    new_rec = get(jid)
    if new_rec is None:                  # MK40: submit() just registered it, so this cannot happen - but the
        raise RuntimeError(f"job {jid} vanished immediately after submission")   # signature no longer lies
    return new_rec


def get(job_id: str) -> dict | None:
    with _LOCK:
        rec = _JOBS.get(job_id)
        return dict(rec) if rec else None


def list_jobs(limit: int = 20) -> list[dict]:
    """Newest first, without the result payload (which can be large)."""
    limit = max(1, min(int(limit), MAX_KEPT))
    with _LOCK:
        out = []
        for jid in reversed(_ORDER[-limit:]):
            rec = dict(_JOBS[jid])
            rec["result"] = None if rec["status"] != "done" else "<use GET /api/jobs/{id}>"
            out.append(rec)
        return out


def stats() -> dict:
    with _LOCK:
        # MK17: the queue is capped now, so the depth is a number an operator needs to see
        return {"kept": len(_JOBS), "max_kept": MAX_KEPT, "workers": MAX_WORKERS,
                "queued": _queued_count(), "max_queued": MAX_QUEUED,
                "running": sum(1 for r in _JOBS.values() if r["status"] in ("queued", "running"))}
