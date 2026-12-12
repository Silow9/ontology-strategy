"""Configure the OpenAI-compatible model endpoints and the optional external Cube."""

import asyncio
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..cube_client import CubeClient
from ..cube_settings import CubeSettingsStore, probe_cube
from ..model_settings import MODEL_KINDS, ModelSettingsStore, probe

router = APIRouter(tags=["Model settings"])


class ModelEndpoint(BaseModel):
    base_url: str = ""
    model: str = ""
    api_key: Optional[str] = None
    context_length: Optional[int] = None
    thinking_mode: Optional[str] = None


def get_model_settings(request: Request) -> ModelSettingsStore:
    store = getattr(request.app.state, "model_settings", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Model settings are not ready.")
    return store


def _check_kind(kind: str) -> None:
    if kind not in MODEL_KINDS:
        raise HTTPException(status_code=404, detail=f"Unknown model kind '{kind}'.")


@router.get("/api/settings/models")
async def read_model_settings(store: ModelSettingsStore = Depends(get_model_settings)):
    return store.public_view()


@router.put("/api/settings/models/{kind}")
async def save_model_settings(
    kind: str,
    body: ModelEndpoint,
    store: ModelSettingsStore = Depends(get_model_settings),
):
    _check_kind(kind)
    try:
        store.update(
            kind,
            body.base_url,
            body.model,
            body.api_key,
            body.context_length,
            body.thinking_mode,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return store.public_view()


@router.delete("/api/settings/models/{kind}")
async def clear_model_settings(kind: str, store: ModelSettingsStore = Depends(get_model_settings)):
    _check_kind(kind)
    store.clear(kind)
    return store.public_view()


@router.post("/api/settings/models/{kind}/test")
async def test_model_settings(
    kind: str,
    body: ModelEndpoint,
    store: ModelSettingsStore = Depends(get_model_settings),
):
    _check_kind(kind)
    saved = store.resolved(kind)
    candidate = {
        "base_url": body.base_url or saved["base_url"],
        "model": body.model or saved["model"],
        "api_key": saved["api_key"] if body.api_key is None else body.api_key,
        "thinking_mode": body.thinking_mode or saved.get("thinking_mode"),
    }
    return await asyncio.to_thread(probe, kind, candidate)


class CubeEndpoint(BaseModel):
    base_url: str = ""
    api_secret: Optional[str] = None


def get_cube_settings(request: Request) -> CubeSettingsStore:
    store = getattr(request.app.state, "cube_settings", None)
    if store is None:
        raise HTTPException(status_code=503, detail="Cube settings are not ready.")
    return store


@router.get("/api/settings/cube")
async def read_cube_settings(store: CubeSettingsStore = Depends(get_cube_settings)):
    return store.public_view()


@router.put("/api/settings/cube")
async def save_cube_settings(body: CubeEndpoint, store: CubeSettingsStore = Depends(get_cube_settings)):
    try:
        store.update(body.base_url, body.api_secret)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return store.public_view()


@router.delete("/api/settings/cube")
async def clear_cube_settings(store: CubeSettingsStore = Depends(get_cube_settings)):
    store.clear()
    return store.public_view()


@router.post("/api/settings/cube/test")
async def test_cube_settings(body: CubeEndpoint, store: CubeSettingsStore = Depends(get_cube_settings)):
    saved = store.resolved()
    client = CubeClient(
        body.base_url or saved["base_url"],
        saved["api_secret"] if body.api_secret is None else body.api_secret,
    )
    return await probe_cube(client)
