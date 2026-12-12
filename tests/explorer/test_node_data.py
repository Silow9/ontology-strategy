"""Node data views: the ``data_binding`` property answered through Cube."""

import json

import pytest

pytest.importorskip("fastapi")

import httpx  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

from semantica.explorer import cube_client as cube_module  # noqa: E402
from semantica.explorer.app import create_app  # noqa: E402
from semantica.explorer.cube_client import (  # noqa: E402
    BINDING_PROPERTY,
    MAX_ROW_LIMIT,
    CubeClient,
    validate_binding,
)

SECRET = "test-secret"

VIEW_QUERY = {
    "dimensions": ["DeviceCard.code", "DeviceCard.name"],
    "measures": ["DeviceCard.count"],
    "filters": [{"member": "DeviceCard.code", "operator": "equals", "values": ["ZS-01"]}],
    "limit": 5000,
}
BINDING = {"views": [{"id": "card", "label": "设备卡片", "query": VIEW_QUERY}]}
ANNOTATION = {
    "dimensions": {
        "DeviceCard.code": {"title": "Device Card Code", "shortTitle": "Code", "type": "string"},
        "DeviceCard.name": {"title": "Device Card Name", "shortTitle": "Name", "type": "string"},
    },
    "measures": {"DeviceCard.count": {"title": "Device Card Count", "shortTitle": "Count", "type": "number"}},
    "timeDimensions": {},
}


def _cube(handler):
    return CubeClient("http://cube:4000", SECRET, transport=httpx.MockTransport(handler))


def _client(cube=None) -> TestClient:
    client = TestClient(create_app())
    client.__enter__()
    client.app.state.session.graph.add_node("注塑机-01", "injection_machine", "注塑机-01", machine_no=1)
    if cube is not None:
        client.app.state.cube_client = cube
    return client


@pytest.mark.parametrize(
    "binding",
    [
        {"views": []},
        {"views": [{"id": "bad id", "query": VIEW_QUERY}]},
        {"views": [{"id": "a", "query": {"sql": "select 1"}}]},
        {"views": [{"id": "a", "query": {"filters": []}}]},
        {"views": [{"id": "a", "query": VIEW_QUERY}, {"id": "a", "query": VIEW_QUERY}]},
    ],
)
def test_invalid_bindings_are_rejected(binding):
    with pytest.raises(ValueError):
        validate_binding(binding)


def test_columns_follow_query_order_not_annotation_order():
    query = {
        "dimensions": ["Repair.code"],
        "timeDimensions": [{"dimension": "Repair.at", "granularity": "day"}],
        "measures": ["Repair.count"],
    }
    annotation = {
        "measures": {"Repair.count": {"shortTitle": "Count", "type": "number"}},
        "timeDimensions": {"Repair.at.day": {"shortTitle": "At", "type": "time"}},
        "dimensions": {"Repair.code": {"shortTitle": "Code", "type": "string"}},
    }
    columns = cube_module.result_columns(query, annotation)
    assert [column["key"] for column in columns] == ["Repair.code", "Repair.at.day", "Repair.count"]
    assert [column["title"] for column in columns] == ["Code", "At", "Count"]


def test_binding_round_trips_through_the_node_property():
    client = _client()
    try:
        saved = client.put("/api/node-data/binding", json={"node_id": "注塑机-01", "binding": BINDING})
        assert saved.status_code == 200
        assert saved.json()["changed"] is True
        node = client.app.state.session.get_node("注塑机-01")
        assert node["properties"][BINDING_PROPERTY]["views"][0]["label"] == "设备卡片"
        assert node["properties"]["machine_no"] == 1

        read = client.get("/api/node-data/binding", params={"node_id": "注塑机-01"})
        assert read.json()["binding"]["views"][0]["id"] == "card"

        removed = client.put("/api/node-data/binding", json={"node_id": "注塑机-01", "binding": None})
        assert removed.json()["binding"] is None
        assert BINDING_PROPERTY not in client.app.state.session.get_node("注塑机-01")["properties"]
    finally:
        client.__exit__(None, None, None)


def test_invalid_binding_and_unknown_node_return_codes():
    client = _client()
    try:
        invalid = client.put("/api/node-data/binding", json={"node_id": "注塑机-01", "binding": {"views": []}})
        assert invalid.status_code == 422
        assert invalid.json()["detail"]["code"] == "invalid_binding"

        missing = client.put("/api/node-data/binding", json={"node_id": "nope", "binding": BINDING})
        assert missing.status_code == 404
        assert missing.json()["detail"]["code"] == "node_not_found"
    finally:
        client.__exit__(None, None, None)


def test_query_waits_for_cube_and_returns_columns_and_rows(monkeypatch):
    monkeypatch.setattr(cube_module, "_POLL_INTERVAL", 0)
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(200, json={"error": "Continue wait"})
        return httpx.Response(200, json={
            "data": [{"DeviceCard.code": "ZS-01", "DeviceCard.name": "注塑机", "DeviceCard.count": "1"}],
            "annotation": ANNOTATION,
        })

    client = _client(_cube(handler))
    try:
        client.put("/api/node-data/binding", json={"node_id": "注塑机-01", "binding": BINDING})
        response = client.post("/api/node-data/query", json={"node_id": "注塑机-01", "view_id": "card"})
    finally:
        client.__exit__(None, None, None)

    assert response.status_code == 200
    body = response.json()
    assert [column["title"] for column in body["columns"]] == ["Code", "Name", "Count"]
    assert body["rows"][0]["DeviceCard.code"] == "ZS-01"
    assert body["limit"] == MAX_ROW_LIMIT
    assert len(seen) == 2
    sent = json.loads(seen[-1].content)["query"]
    assert sent["filters"] == VIEW_QUERY["filters"]
    assert sent["limit"] == MAX_ROW_LIMIT
    assert seen[-1].headers["Authorization"] == SECRET


def test_query_errors_map_to_stable_codes():
    def rejects(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "'DeviceCard.code' not found"})

    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    def forbidden(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": "Invalid token"})

    cases = [
        (_cube(rejects), 422, "cube_query_failed"),
        (_cube(unreachable), 502, "cube_unreachable"),
        (_cube(forbidden), 502, "cube_unauthorized"),
        (CubeClient("", ""), 503, "cube_not_configured"),
    ]
    for cube, status_code, code in cases:
        client = _client(cube)
        try:
            client.put("/api/node-data/binding", json={"node_id": "注塑机-01", "binding": BINDING})
            response = client.post("/api/node-data/query", json={"node_id": "注塑机-01", "view_id": "card"})
            unknown_view = client.post("/api/node-data/query", json={"node_id": "注塑机-01", "view_id": "other"})
        finally:
            client.__exit__(None, None, None)
        assert response.status_code == status_code
        assert response.json()["detail"]["code"] == code
        assert unknown_view.json()["detail"]["code"] == "view_not_found"


SQL_BINDING = {
    "source": "sql",
    "connection": {
        "db_type": "mysql",
        "host": "db.internal",
        "port": "3306",
        "username": "reader",
        "password": "secret",
        "database": "plant",
    },
    "views": [{"id": "orders", "label": "订单", "table": "orders", "query": ""}],
}


def test_sql_binding_rejects_writes():
    binding = {**SQL_BINDING, "views": [{"id": "orders", "label": "订单", "table": "", "query": "DELETE FROM orders"}]}
    with pytest.raises(ValueError):
        validate_binding(binding)


def test_sql_view_uses_the_saved_connection(monkeypatch, tmp_path):
    monkeypatch.setenv("SEMANTICA_DATA_DIR", str(tmp_path))
    seen = {}

    def fake_export(self, connection, table, limit=None, schema=None):
        seen["connection"] = connection
        seen["table"] = table
        seen["limit"] = limit
        return type("Table", (), {"rows": [{"id": 1, "name": "a"}]})()

    monkeypatch.setattr("semantica.ingest.db_ingestor.DBIngestor.export_table", fake_export)
    client = _client()
    try:
        saved = client.put("/api/node-data/binding", json={"node_id": "注塑机-01", "binding": SQL_BINDING})
        assert saved.status_code == 200
        assert saved.json()["binding"]["source"] == "sql"
        assert saved.json()["binding"]["connection"]["password"] == "secret"
        stored = client.app.state.session.get_node("注塑机-01")["properties"]["data_binding"]
        assert "connection" not in stored
        assert "secret" not in json.dumps(stored)
        blank = {**SQL_BINDING, "connection": {**SQL_BINDING["connection"], "password": ""}}
        kept = client.put("/api/node-data/binding", json={"node_id": "注塑机-01", "binding": blank})
        assert kept.json()["binding"]["connection"]["password"] == "secret"
        response = client.post("/api/node-data/query", json={"node_id": "注塑机-01", "view_id": "orders"})
    finally:
        client.__exit__(None, None, None)
    assert response.status_code == 200
    assert response.json()["rows"] == [{"id": 1, "name": "a"}]
    assert response.json()["columns"][0]["key"] == "id"
    assert seen["table"] == "orders"
    assert seen["connection"] == "mysql+pymysql://reader:secret@db.internal:3306/plant"
