import json
import threading
from typing import Any

_lock = threading.Lock()
_jobs: dict[str, dict[str, Any]] = {}


def set_job_progress(job_id: str, **data: Any) -> None:
    with _lock:
        if job_id not in _jobs:
            _jobs[job_id] = {"events": []}
        _jobs[job_id].update(data)
        _jobs[job_id]["events"].append(data)


def get_job_progress(job_id: str) -> dict[str, Any]:
    with _lock:
        return dict(_jobs.get(job_id, {"events": [], "status": "unknown"}))


def clear_job(job_id: str) -> None:
    with _lock:
        _jobs.pop(job_id, None)
