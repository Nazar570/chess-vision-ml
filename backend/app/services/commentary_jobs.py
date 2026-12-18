import logging
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Lock

from app.services.commentary_service import condense_commentary
from app.services.game_tree_service import BuildResult

_lock = Lock()
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="commentary")
_jobs: dict[str, dict] = {}
_ttl_s = 3600
_max_jobs = 32
_max_pending = 4
_log = logging.getLogger(__name__)


def _prune(now: float) -> None:
    for key, job in list(_jobs.items()):
        if job["state"] != "pending" and now - job["finished_at"] > _ttl_s:
            del _jobs[key]


def submit(result: BuildResult, *, compact=False) -> str | None:
    with _lock:
        _prune(time.monotonic())
        if sum(job["state"] == "pending" for job in _jobs.values()) >= _max_pending:
            return None
        if len(_jobs) >= _max_jobs:
            oldest = min((key for key, job in _jobs.items() if job["state"] != "pending"),
                         key=lambda key: _jobs[key]["finished_at"])
            del _jobs[oldest]
        job_id = uuid.uuid4().hex
        _jobs[job_id] = {"state": "pending"}
    try:
        _executor.submit(_run, job_id, result, compact)
    except RuntimeError:
        with _lock:
            del _jobs[job_id]
        return None
    return job_id


def _run(job_id: str, result: BuildResult, compact: bool) -> None:
    standard = None

    def publish_standard(overlay):
        nonlocal standard
        standard = overlay
        with _lock:
            _jobs[job_id] = {"state": "pending", "standard": overlay}

    try:
        overlays = condense_commentary(result, compact=compact, on_standard=publish_standard)
        completed = {"state": "complete", **overlays}
    except Exception as exc:
        _log.error("Commentary job failed (%s)", type(exc).__name__)
        completed = {"state": "failed"} if standard is None else {"state": "complete", **standard}
    with _lock:
        _jobs[job_id] = {**completed, "finished_at": time.monotonic()}


def get(job_id: str) -> dict | None:
    with _lock:
        _prune(time.monotonic())
        job = _jobs.get(job_id)
        if job is not None:
            return {key: value for key, value in job.items() if key != "finished_at"}
    return None
