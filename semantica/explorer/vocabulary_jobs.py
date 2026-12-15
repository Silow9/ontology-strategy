"""Run vocabulary generation outside the request so progress survives a closed page."""

import json
import re
import threading
from typing import Any, Literal

import httpx
from pydantic import BaseModel

from .model_settings import resolve_settings_path
from .vocabulary_context import GraphTerms
from .vocabulary_diagnostics import generation_trace
from .vocabulary_generation import (
    VocabularyDraft,
    VocabularyInputError,
    VocabularyPrompt,
    generate_vocabulary,
)
from .natural_reasoning import NaturalReasoningError

_GUARD = threading.Lock()
_MEMORY: dict[str, dict[str, Any]] = {}
_THREADS: dict[str, threading.Thread] = {}
_ERRORS = {"graph_empty", "no_graph_match", "topic_too_long", "full_requires_graph"}


class VocabularyJobView(BaseModel):
    job_id: str
    status: Literal["running", "complete", "failed", "paused"]
    stage: str = "select"
    percent: int = 0
    candidate_count: int = 0
    generated_count: int = 0
    batch: int = 0
    batch_total: int = 0
    retries: int = 0
    fallback_count: int = 0
    error: str | None = None
    draft: VocabularyDraft | None = None


def _directory():
    return resolve_settings_path().parent.parent / "vocabulary-jobs"


def _path(job_id: str):
    if not re.fullmatch(r"[0-9a-f]{32}", job_id):
        raise KeyError(job_id)
    return _directory() / f"{job_id}.json"


def _write(job: dict[str, Any]) -> None:
    path = _path(job["job_id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)
    with _GUARD:
        _MEMORY[job["job_id"]] = job


def _read(job_id: str) -> dict[str, Any]:
    with _GUARD:
        cached = _MEMORY.get(job_id)
    if cached is not None:
        return cached
    path = _path(job_id)
    if not path.exists():
        raise KeyError(job_id)
    job = json.loads(path.read_text(encoding="utf-8"))
    with _GUARD:
        _MEMORY.setdefault(job_id, job)
        return _MEMORY[job_id]


def _view(job: dict[str, Any]) -> dict[str, Any]:
    return VocabularyJobView.model_validate(job).model_dump()


def _terms(payload: dict[str, Any] | None) -> GraphTerms | None:
    if payload is None:
        return None
    terms = GraphTerms()
    for key, values in payload["groups"].items():
        terms.groups[key].update(values)
    terms.existing.update(payload["existing"])
    terms.links.update(tuple(link) for link in payload["links"])
    return terms


def _dump_terms(terms: GraphTerms) -> dict[str, Any]:
    return {
        "groups": {key: sorted(values) for key, values in terms.groups.items()},
        "existing": sorted(terms.existing),
        "links": [list(link) for link in sorted(terms.links)],
    }


def _error_code(exc: Exception) -> str:
    if isinstance(exc, VocabularyInputError) and str(exc) in _ERRORS:
        return str(exc)
    if isinstance(exc, httpx.TimeoutException):
        return "llm_timeout"
    # NaturalReasoningError is a RuntimeError, but it means the reply could not be used.
    if isinstance(exc, (NaturalReasoningError, ValueError, KeyError, TypeError, IndexError, RecursionError)):
        return "invalid_vocabulary"
    if isinstance(exc, (httpx.HTTPError, RuntimeError)):
        return "llm_unavailable"
    return "llm_unavailable"


def _alive(job_id: str) -> bool:
    with _GUARD:
        thread = _THREADS.get(job_id)
    return thread is not None and thread.is_alive()


def _worker(job_id: str, settings: dict[str, Any]) -> None:
    job = _read(job_id)
    request = VocabularyPrompt.model_validate(job["request"])

    def on_progress(fields: dict[str, Any]) -> None:
        job.update(fields)
        _write(job)

    try:
        with generation_trace(resolve_settings_path().parent.parent, settings, request.mode, len(request.topic)):
            draft = generate_vocabulary(
                settings, request, _terms(job.get("terms")), checkpoint=job.get("checkpoint"), on_progress=on_progress,
            )
        draft.graph_id = job.get("graph_id")
        job["draft"] = draft.model_dump()
        job["status"] = "complete"
        job["stage"] = "complete"
        job["percent"] = 100
        job["generated_count"] = draft.generated_count
        job["fallback_count"] = draft.fallback_count
        job["error"] = None
    except Exception as exc:
        job["status"] = "failed"
        job["error"] = _error_code(exc)
    finally:
        _write(job)
        with _GUARD:
            _THREADS.pop(job_id, None)


def _spawn(job_id: str, settings: dict[str, Any]) -> None:
    thread = threading.Thread(target=_worker, args=(job_id, dict(settings)), daemon=True, name=f"vocabulary-{job_id[:8]}")
    with _GUARD:
        _THREADS[job_id] = thread
    thread.start()


def start_vocabulary_job(
    settings: dict[str, Any], request: VocabularyPrompt, terms: GraphTerms | None, graph_id: str | None,
) -> dict[str, Any]:
    from uuid import uuid4

    job = {
        "job_id": uuid4().hex,
        "status": "running",
        "stage": "select",
        "percent": 0,
        "candidate_count": 0,
        "generated_count": 0,
        "batch": 0,
        "batch_total": 0,
        "retries": 0,
        "fallback_count": 0,
        "error": None,
        "draft": None,
        "graph_id": graph_id,
        "request": request.model_dump(),
        "terms": _dump_terms(terms) if terms is not None else None,
        "checkpoint": None,
    }
    _write(job)
    _spawn(job["job_id"], settings)
    return _view(job)


def get_vocabulary_job(job_id: str) -> dict[str, Any]:
    job = _read(job_id)
    if job["status"] == "running" and not _alive(job_id):
        job["status"] = "paused"
        _write(job)
    return _view(job)


def resume_vocabulary_job(job_id: str, settings: dict[str, Any]) -> dict[str, Any]:
    job = _read(job_id)
    if _alive(job_id) or job["status"] == "complete":
        return _view(job)
    job["status"] = "running"
    job["error"] = None
    _write(job)
    _spawn(job_id, settings)
    return _view(job)
