"""One content-free diagnostic record per vocabulary preview, including model retries."""

import json
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Any
from uuid import uuid4

from pydantic import ValidationError

_current: ContextVar[dict[str, Any] | None] = ContextVar("vocabulary_trace", default=None)
_write_lock = Lock()
_HINTS = (
    "temperature", "thinking", "chat_template_kwargs", "response_format", "json_object",
    "max_tokens", "context_length", "unsupported", "invalid_request", "rate_limit", "quota",
)


def _write(root: Path, record: dict[str, Any]) -> None:
    path = root / "logs" / "vocabulary-generation.log"
    try:
        with _write_lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists() and path.stat().st_size >= 2 * 1024 * 1024:
                path.replace(path.with_suffix(".log.1"))
            with path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    except (OSError, ValueError, TypeError):
        logging.getLogger(__name__).warning("Could not write vocabulary diagnostics (%s)", record["request_id"])


@contextmanager
def generation_trace(root: Path, settings: dict[str, Any], mode: str, topic_chars: int):
    start = monotonic()
    record = {
        "request_id": uuid4().hex[:12], "time": datetime.now(timezone.utc).isoformat(),
        "mode": mode, "topic_chars": topic_chars, "model": settings.get("model"),
        "thinking_mode": settings.get("thinking_mode"), "context_length": settings.get("context_length"),
        "stage": "graph" if mode != "text" else "prompt", "attempts": [],
    }
    token = _current.set(record)
    try:
        yield record
    except Exception as exc:
        # Exception messages can include upstream URLs, response bodies or user data.
        record["error"] = type(exc).__name__
        if isinstance(exc, ValidationError):
            issues = exc.errors(include_input=False, include_context=False, include_url=False)
            record["issue_count"] = len(issues)
            record["issues"] = [{"loc": e["loc"], "type": e["type"]} for e in issues[:8]]
        if isinstance(exc.__cause__, json.JSONDecodeError):
            record["json_position"] = {"line": exc.__cause__.lineno, "column": exc.__cause__.colno}
        raise
    else:
        record["stage"] = "complete"
    finally:
        _current.reset(token)
        record["elapsed_ms"] = round((monotonic() - start) * 1000)
        _write(root, record)


def note(**fields: Any) -> None:
    record = _current.get()
    if record is not None:
        record.update(fields)


def start_attempt(payload: dict[str, Any]) -> dict[str, Any] | None:
    record = _current.get()
    if record is None:
        return None
    attempt = {
        "number": len(record["attempts"]) + 1,
        "batch": record.get("batch", 1),
        "temperature": payload.get("temperature"),
        "json_object": payload.get("response_format") == {"type": "json_object"},
        "enable_thinking": payload.get("chat_template_kwargs", {}).get("enable_thinking"),
    }
    record["attempts"].append(attempt)
    return attempt


def note_http_error(attempt: dict[str, Any], text: str) -> None:
    excerpt = text[:2000].lower()
    attempt["hints"] = [hint for hint in _HINTS if hint in excerpt]


def note_completion(body: dict[str, Any]) -> None:
    record = _current.get()
    if record is None or not record["attempts"]:
        return
    attempt = record["attempts"][-1]
    choice = body["choices"][0]
    reason = choice.get("finish_reason")
    attempt["finish_reason"] = reason if reason in ("stop", "length", "content_filter", "tool_calls") else "other"
    for key in ("content", "reasoning_content"):
        value = choice["message"].get(key)
        if isinstance(value, str) or value is None:
            attempt[f"{key}_chars"] = len(value or "")
    usage = body.get("usage")
    if isinstance(usage, dict):
        for key in ("prompt_tokens", "completion_tokens"):
            if isinstance(usage.get(key), int):
                attempt[key] = usage[key]
