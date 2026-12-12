"""Optional external Cube connection configured from the Explorer."""

import asyncio

import httpx
import pytest

from semantica.explorer.cube_client import CubeClient
from semantica.explorer.cube_settings import CubeSettingsStore, probe_cube


def test_saved_values_override_env_and_keep_secret(tmp_path, monkeypatch):
    monkeypatch.setenv("SEMANTICA_CUBE_URL", "http://env-cube:4000")
    monkeypatch.setenv("SEMANTICA_CUBE_TOKEN", "env-token")
    store = CubeSettingsStore(tmp_path / "cube.json")

    assert store.resolved() == {"base_url": "http://env-cube:4000", "token": "env-token"}
    assert store.public_view()["source"] == "env"

    store.update("http://cube.local:4000/", "saved-token")
    store.update("http://cube.local:4000", None)
    assert store.resolved() == {"base_url": "http://cube.local:4000", "token": "saved-token"}
    view = store.public_view()
    assert view == {"base_url": "http://cube.local:4000", "has_token": True, "configured": True, "source": "saved"}
    assert store.client().configured is True

    store.clear()
    assert store.resolved()["base_url"] == "http://env-cube:4000"

    with pytest.raises(ValueError):
        store.update("ftp://cube", None)


def test_url_without_token_is_configured_and_omits_authorization():
    seen = []

    def meta(request):
        seen.append(request)
        return httpx.Response(200, json={"cubes": []})

    client = CubeClient("http://cube:4000", "", transport=httpx.MockTransport(meta))
    assert client.configured is True
    assert asyncio.run(probe_cube(client))["ok"] is True
    assert seen[0].headers.get("authorization") is None


def test_unconfigured_store_gives_an_unconfigured_client(tmp_path, monkeypatch):
    monkeypatch.delenv("SEMANTICA_CUBE_URL", raising=False)
    monkeypatch.delenv("SEMANTICA_CUBE_TOKEN", raising=False)
    store = CubeSettingsStore(tmp_path / "cube.json")

    assert store.public_view() == {"base_url": "", "has_token": False, "configured": False, "source": "none"}
    assert asyncio.run(probe_cube(store.client()))["ok"] is False


def test_probe_counts_cubes_and_reports_failures():
    def meta(_request):
        return httpx.Response(200, json={"cubes": [{"name": "A"}, {"name": "B"}]})

    def forbidden(_request):
        return httpx.Response(403, json={"error": "Invalid token"})

    ok = asyncio.run(probe_cube(CubeClient("http://cube:4000", "s", transport=httpx.MockTransport(meta))))
    assert ok["ok"] is True and ok["detail"] == "cubes: 2"

    bad = asyncio.run(probe_cube(CubeClient("http://cube:4000", "s", transport=httpx.MockTransport(forbidden))))
    assert bad == {"ok": False, "detail": "Invalid token"}


def test_cube_settings_routes_mask_secret_and_feed_node_data(tmp_path, monkeypatch):
    pytest.importorskip("fastapi")
    from starlette.testclient import TestClient

    from semantica.explorer.app import create_app
    from semantica.explorer.routes.node_data import get_cube_client

    monkeypatch.setenv("SEMANTICA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("SEMANTICA_ALLOW_ANONYMOUS", "true")
    monkeypatch.delenv("SEMANTICA_CUBE_URL", raising=False)
    monkeypatch.delenv("SEMANTICA_CUBE_TOKEN", raising=False)
    with TestClient(create_app()) as client:
        assert client.get("/api/node-data/status").json() == {"configured": False}

        saved = client.put("/api/settings/cube", json={"base_url": "http://cube.local:4000", "token": "top-secret"})
        assert saved.status_code == 200
        assert saved.json()["configured"] is True
        assert "top-secret" not in client.get("/api/settings/cube").text
        assert client.get("/api/node-data/status").json() == {"configured": True}

        class _Request:
            app = client.app

        assert get_cube_client(_Request()).token == "top-secret"

        assert client.put("/api/settings/cube", json={"base_url": "ftp://x"}).status_code == 422
        cleared = client.delete("/api/settings/cube").json()
        assert cleared["configured"] is False
        assert client.post("/api/settings/cube/test", json={}).json()["ok"] is False
