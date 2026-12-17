# Calibre-Web Automated – fork of Calibre-Web
# SPDX-License-Identifier: GPL-3.0-or-later

"""Lightweight background job queue for non-blocking Kindle imports and sends."""

from __future__ import annotations

import concurrent.futures
import threading
import time
import uuid
from collections import OrderedDict
from typing import Any, Callable

MAX_RECENT_JOBS = 40


class AsyncJobQueue:
    """In-process thread pool that tracks queued/running/completed Kindle tasks."""

    def __init__(self, max_workers: int = 2):
        self._executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=max_workers,
            thread_name_prefix="kindle-job",
        )
        self._lock = threading.Lock()
        self._jobs: OrderedDict[str, dict[str, Any]] = OrderedDict()

    def submit(
        self,
        *,
        kind: str,
        title: str,
        fn: Callable[[], dict[str, Any]],
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        job_id = uuid.uuid4().hex[:12]
        now = time.time()
        job: dict[str, Any] = {
            "id": job_id,
            "kind": kind,
            "title": title,
            "status": "queued",
            "message": "Queued...",
            "result": None,
            "error": None,
            "meta": dict(meta or {}),
            "created_at": now,
            "finished_at": None,
        }
        with self._lock:
            self._jobs[job_id] = job
            while len(self._jobs) > MAX_RECENT_JOBS:
                self._jobs.popitem(last=False)

        def _runner() -> None:
            with self._lock:
                job["status"] = "running"
                job["message"] = (
                    "Downloading & fetching metadata..."
                    if kind == "import"
                    else (
                        "Generating Word Wise & X-Ray..."
                        if kind == "worddumb"
                        else "Converting & sending to Kindle..."
                    )
                )
            try:
                res = fn()
                with self._lock:
                    job["status"] = "done"
                    job["result"] = res
                    job["message"] = res.get("message") or "Completed"
                    job["finished_at"] = time.time()
            except Exception as exc:
                with self._lock:
                    job["status"] = "error"
                    job["error"] = str(exc)
                    job["message"] = str(exc)
                    job["finished_at"] = time.time()

        self._executor.submit(_runner)
        return dict(job)

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(j) for j in reversed(self._jobs.values())]

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return dict(job) if job else None


kindle_jobs = AsyncJobQueue(max_workers=2)
