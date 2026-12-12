"""Connection to an external Cube (cube.dev) service, configured from the Explorer."""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Optional

from .cube_client import CubeClient, CubeError
from .model_settings import validate_base_url

_ENV_KEYS = {"base_url": "SEMANTICA_CUBE_URL", "api_secret": "SEMANTICA_CUBE_API_SECRET"}


def resolve_cube_settings_path() -> Path:
    configured = os.environ.get("SEMANTICA_DATA_DIR", "").strip()
    root = Path(configured) if configured else Path.home() / ".semantica" / "explorer"
    return root / "settings" / "cube.json"


def _env_defaults() -> dict[str, str]:
    values = {field: os.environ.get(key, "").strip() for field, key in _ENV_KEYS.items()}
    return {field: value for field, value in values.items() if value}


class CubeSettingsStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def resolved(self) -> dict[str, str]:
        saved = {key: value for key, value in self._read().items() if value not in ("", None)}
        merged = {**_env_defaults(), **saved}
        return {field: str(merged.get(field) or "") for field in _ENV_KEYS}

    def client(self) -> CubeClient:
        settings = self.resolved()
        return CubeClient(settings["base_url"], settings["api_secret"])

    def public_view(self) -> dict[str, Any]:
        settings = self.resolved()
        return {
            "base_url": settings["base_url"],
            "has_api_secret": bool(settings["api_secret"]),
            "configured": CubeClient(settings["base_url"], settings["api_secret"]).configured,
            "source": "saved" if self._read() else ("env" if _env_defaults() else "none"),
        }

    def update(self, base_url: str, api_secret: Optional[str]) -> None:
        cleaned_url = validate_base_url(base_url) if base_url.strip() else ""
        with self._lock:
            current = self._read()
            self._write({
                "base_url": cleaned_url,
                "api_secret": current.get("api_secret", "") if api_secret is None else api_secret.strip(),
            })

    def clear(self) -> None:
        with self._lock:
            if self.path.is_file():
                self.path.unlink()

    def _read(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {}
        return json.loads(self.path.read_text(encoding="utf-8"))

    def _write(self, data: dict[str, Any]) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)


async def probe_cube(client: CubeClient) -> dict[str, Any]:
    if not client.configured:
        return {"ok": False, "detail": "Cube URL and API secret are required."}
    started = time.perf_counter()
    try:
        meta = await client.meta()
    except CubeError as error:
        return {"ok": False, "detail": error.message[:400]}
    count = len([item for item in meta.get("cubes") or [] if isinstance(item, dict)])
    return {"ok": True, "detail": f"cubes: {count}", "latency_ms": round((time.perf_counter() - started) * 1000)}
