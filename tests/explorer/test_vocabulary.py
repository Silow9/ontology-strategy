"""Tests for vocabulary explorer routes."""

import json
from unittest.mock import MagicMock

import pytest

# fastapi ships in the optional `explorer` extra, not in `dev`, so this module
# must skip rather than fail collection when it is absent. The guard has to sit
# above the import below, which pulls fastapi in transitively.
pytest.importorskip("fastapi")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from semantica.context.context_graph import ContextGraph  # noqa: E402
from semantica.explorer.dependencies import get_session  # noqa: E402
from semantica.explorer.graph_library import GraphLibrary  # noqa: E402
from semantica.explorer.model_settings import ModelSettingsStore  # noqa: E402
from semantica.explorer.routes.vocabulary import router  # noqa: E402
from semantica.explorer.session import GraphSession  # noqa: E402
from semantica.utils.skos import validate_skos_hierarchy  # noqa: E402

app = FastAPI()
app.include_router(router)
mock_session = MagicMock()
app.dependency_overrides[get_session] = lambda: mock_session
client = TestClient(app)


MINIMAL_TTL = b"""
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix ex:   <http://example.org/> .
ex:S a skos:ConceptScheme ; skos:prefLabel \"Scheme\" .
ex:A a skos:Concept ; skos:prefLabel \"Alpha\" ; skos:inScheme ex:S .
"""


MINIMAL_RDF_XML = b"""<?xml version=\"1.0\"?>
<rdf:RDF xmlns:rdf=\"http://www.w3.org/1999/02/22-rdf-syntax-ns#\"
         xmlns:skos=\"http://www.w3.org/2004/02/skos/core#\"
         xmlns:ex=\"http://example.org/\">
  <skos:ConceptScheme rdf:about=\"http://example.org/SX\">
    <skos:prefLabel xml:lang=\"en\">Scheme X</skos:prefLabel>
  </skos:ConceptScheme>
</rdf:RDF>
"""


CYCLIC_TTL = b"""
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix ex:   <http://example.org/> .
ex:S a skos:ConceptScheme ; skos:prefLabel \"Scheme\" .
ex:A a skos:Concept ; skos:prefLabel \"Alpha\" ; skos:inScheme ex:S ; skos:broader ex:B .
ex:B a skos:Concept ; skos:prefLabel \"Beta\" ; skos:inScheme ex:S ; skos:broader ex:A .
"""


def setup_function():
    mock_session.reset_mock()


@pytest.fixture
def generation_client(tmp_path, monkeypatch):
    for key in ("BASE_URL", "MODEL", "API_KEY", "CONTEXT_LENGTH", "THINKING_MODE"):
        monkeypatch.delenv(f"SEMANTICA_LLM_{key}", raising=False)
    api = FastAPI()
    api.include_router(router)
    session = GraphSession(ContextGraph(advanced_analytics=False))
    api.dependency_overrides[get_session] = lambda: session
    api.state.model_settings = ModelSettingsStore(tmp_path / "models.json")
    with TestClient(api) as test_client:
        yield test_client


def test_generate_preview_and_import_round_trip(generation_client, monkeypatch):
    store = generation_client.app.state.model_settings
    store.update("llm", "http://model.test/v1", "example", "private-key", thinking_mode="on")
    vocabulary = {
        "label": "注塑设备",
        "concepts": [{
            "label": "注塑机",
            "definition": "一种塑料成型设备。",
            "children": [{"label": "电动注塑机", "definition": '由“电机”驱动的 "注塑机"。'}],
        }],
    }
    calls = []

    def chat(settings, prompt, **kwargs):
        assert prompt == "注塑设备"
        assert settings["model"] == "example"
        calls.append(kwargs["extra"])
        if len(calls) == 1:
            raise RuntimeError("HTTP 400 unsupported response_format")
        return f"<think>...</think>\n```json\n{json.dumps(vocabulary)}\n```"

    monkeypatch.setattr("semantica.explorer.natural_reasoning.chat", chat)
    response = generation_client.post("/api/vocabulary/generate", json={"topic": " 注塑设备 "})
    assert response.status_code == 200, response.text
    assert "private-key" not in response.text
    assert calls[0]["chat_template_kwargs"]["enable_thinking"] is True
    assert "response_format" not in calls[1]
    draft = response.json()
    assert draft["model"] == "example"
    assert draft["concepts"][0]["children"][0]["label"] == "电动注塑机"
    assert generation_client.get("/api/vocabulary/schemes").json() == []

    result = generation_client.post(
        "/api/vocabulary/import", files={"file": ("draft.ttl", draft["turtle"], "text/turtle")}
    )
    assert result.status_code == 200, result.text
    assert result.json()["nodes_added"] == 3
    scheme = generation_client.get("/api/vocabulary/schemes").json()[0]
    assert scheme["uri"] == draft["scheme_uri"]
    assert scheme["label"] == "注塑设备"
    tree = generation_client.get("/api/vocabulary/hierarchy", params={"scheme": scheme["uri"]}).json()
    assert tree[0]["pref_label"] == "注塑机"
    assert tree[0]["children"][0]["description"] == '由“电机”驱动的 "注塑机"。'


def test_generate_requires_topic_and_configured_model(generation_client):
    url = "/api/vocabulary/generate"
    assert generation_client.post(url, json={"topic": "  "}).status_code == 422
    assert generation_client.post(url, json={"topic": "设备"}).status_code == 409
    generation_client.app.state.model_settings.update("llm", "http://model.test/v1", "tiny", "", 1024)
    assert generation_client.post(url, json={"topic": "设备" * 200}).status_code == 422


@pytest.fixture
def graph_client(generation_client, tmp_path, monkeypatch):
    app = generation_client.app
    app.state.model_settings.update("llm", "http://model.test/v1", "example", "")
    session = app.dependency_overrides[get_session]()
    session.add_node("machine", "注塑机", "设备甲", 锁模力="private value")
    session.add_node("class", "owl:Class", "Machine", **{"rdfs:label": "生产设备"})
    session.add_node("subclass", "owl:Class", "成型设备")
    session.add_edge("subclass", "class", "rdfs:subClassOf")
    session.add_edge("machine", "class", "属于")
    session.add_node("old", "skos:Concept", "已有词", alt_labels=["已有别名"])
    library = GraphLibrary(tmp_path / "graphs", session)
    library.attach(adopt_session=True)
    app.state.graph_library = library
    reply = {
        "label": "生产",
        "concepts": [
            {"label": "已有词", "definition": "重复"},
            {"label": "已有别名", "definition": "重复"},
            {"label": "新类别", "definition": "不在图谱", "source": "graph", "children": [
                {"label": "注塑机", "definition": "一种设备", "source": "ai"},
            ]},
        ],
    }
    chat = MagicMock(return_value=json.dumps(reply, ensure_ascii=False))
    monkeypatch.setattr("semantica.explorer.natural_reasoning.chat", chat)
    return generation_client, library, chat


def test_graph_only_filters_unmatched_and_existing_terms(graph_client):
    api, library, chat = graph_client
    active_id = library.active()["id"]
    response = api.post("/api/vocabulary/generate", json={
        "mode": "graph", "topic": "ignored focus", "graph_id": active_id,
    })
    assert response.status_code == 200, response.text
    prompt = chat.call_args.args[1]
    for term in ("设备甲", "注塑机", "生产设备", "成型设备", "subClassOf", "属于", "锁模力", "已有词"):
        assert term in prompt
    assert "ignored focus" not in prompt and "private value" not in prompt
    draft = response.json()
    assert draft["graph_id"] == active_id
    assert draft["concepts"] == [{"label": "注塑机", "definition": "一种设备", "source": "graph", "children": []}]
    assert "新类别" not in draft["turtle"] and "已有词" not in draft["turtle"]
    assert api.get("/api/vocabulary/schemes").json() == []


@pytest.mark.parametrize("topic", ["", "聚焦注塑工艺"])
def test_hybrid_marks_sources_and_imports_into_original_graph(graph_client, topic):
    api, _, chat = graph_client
    result = api.post("/api/vocabulary/generate", json={"mode": "hybrid", "topic": topic})
    assert result.status_code == 200, result.text
    prompt = chat.call_args.args[1]
    assert topic in prompt and "锁模力" in prompt
    draft = result.json()
    (root,) = draft["concepts"]
    assert root["source"] == "ai"
    assert root["children"][0]["source"] == "graph"
    response = api.post("/api/vocabulary/import", data={"text": draft["turtle"], "graph_id": draft["graph_id"]})
    assert response.json()["nodes_added"] == 3
    assert api.get("/api/vocabulary/schemes").json()[0]["uri"] == draft["scheme_uri"]


def test_text_generation_does_not_collect_graph_context(graph_client, monkeypatch):
    api, _, chat = graph_client
    collect = MagicMock(side_effect=AssertionError("text-only must not read graph data"))
    monkeypatch.setattr("semantica.explorer.routes.vocabulary.collect_graph_terms", collect)
    response = api.post("/api/vocabulary/generate", json={"mode": "text", "topic": "主题"})
    assert response.status_code == 200
    assert chat.call_args.args[1] == "主题"
    assert response.json()["concepts"][-1]["source"] == "ai"
    collect.assert_not_called()


def test_graph_modes_reject_empty_or_changed_graph_before_sending_or_writing(graph_client):
    api, library, chat = graph_client
    old = library.active()["id"]
    library.activate(library.create("空图")["id"])
    stale = api.post("/api/vocabulary/generate", json={"mode": "graph", "graph_id": old})
    assert stale.status_code == 409
    for mode in ("hybrid", "graph"):
        response = api.post("/api/vocabulary/generate", json={"mode": mode, "topic": "设备"})
        assert response.json()["detail"] == "graph_empty"
    chat.assert_not_called()
    response = api.post("/api/vocabulary/import", data={"text": MINIMAL_TTL.decode(), "graph_id": old})
    assert response.status_code == 409
    assert api.get("/api/vocabulary/schemes").json() == []


def test_hybrid_requires_graph_evidence(graph_client):
    api, _, chat = graph_client
    chat.return_value = '{"label":"A","concepts":[{"label":"Not in graph","definition":"Test"}]}'
    response = api.post("/api/vocabulary/generate", json={"mode": "hybrid"})
    assert response.json()["detail"] == "no_graph_match"


def test_hybrid_prioritizes_focus_with_a_small_context_window(graph_client):
    api, library, chat = graph_client
    api.app.state.model_settings.update("llm", "http://model.test/v1", "tiny", "", 1024)
    library.session.add_nodes_and_edges([
        {"id": f"node-{i}", "type": "设备", "content": f"machine-{i:03d}"}
        for i in range(200)
    ], [])
    chat.return_value = '{"label":"Machines","concepts":[{"label":"machine-199","definition":"Focused"}]}'
    response = api.post("/api/vocabulary/generate", json={"mode": "hybrid", "topic": "machine-199"})
    assert response.status_code == 200, response.text
    records = chat.call_args.args[1].split("Graph records:\n")[1]
    assert "machine-199" in records and "machine-180" not in records
    assert len(records.encode()) + chat.call_args.kwargs["max_tokens"] <= 1024 - 416


@pytest.mark.parametrize("reply", [
    "not JSON",
    '{"label":"Tools","concepts":[]}',
    '{"label":"Tools","concepts":[{"label":" ","definition":"Missing label"}]}',
    '{"label":"Tools","concepts":[{"label":"A","definition":"x","children":[{"label":"a","definition":"y"}]}]}',
    RuntimeError("HTTP 500 private-key"),
])
def test_generate_rejects_invalid_output_without_graph_writes(generation_client, monkeypatch, reply):
    generation_client.app.state.model_settings.update("llm", "http://model.test/v1", "example", "")
    chat = MagicMock(side_effect=reply) if isinstance(reply, Exception) else MagicMock(return_value=reply)
    monkeypatch.setattr("semantica.explorer.natural_reasoning.chat", chat)
    response = generation_client.post("/api/vocabulary/generate", json={"topic": "Tools"})
    assert response.status_code == 502
    assert "private-key" not in response.text
    assert generation_client.get("/api/vocabulary/schemes").json() == []


def test_list_schemes_returns_correct_shape():
    mock_session.get_nodes.return_value = ([
        {
            "id": "http://example.org/Scheme1",
            "type": "skos:ConceptScheme",
            "properties": {"content": "My Test Scheme", "description": "A scheme for testing"},
        }
    ], 1)

    response = client.get("/api/vocabulary/schemes")
    assert response.status_code == 200
    payload = response.json()
    assert payload[0]["uri"] == "http://example.org/Scheme1"
    assert payload[0]["label"] == "My Test Scheme"
    assert payload[0]["description"] == "A scheme for testing"


def test_list_concepts_returns_flat_membership_list():
    mock_session.get_nodes.return_value = ([
        {"id": "http://example.org/A", "type": "skos:Concept", "properties": {"content": "Alpha", "alt_labels": ["A"]}},
        {"id": "http://example.org/B", "type": "skos:Concept", "properties": {"content": "Beta"}},
    ], 2)
    mock_session.get_edges.return_value = ([
        {"source": "http://example.org/A", "target": "http://example.org/S", "type": "skos:inScheme"},
        {"source": "http://example.org/B", "target": "http://example.org/S", "type": "skos:inScheme"},
        {"source": "http://example.org/B", "target": "http://example.org/A", "type": "skos:broader"},
    ], 3)

    response = client.get("/api/vocabulary/concepts?scheme=http://example.org/S")
    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 2
    alpha = next(item for item in payload if item["uri"] == "http://example.org/A")
    beta = next(item for item in payload if item["uri"] == "http://example.org/B")
    assert alpha["parent_uri"] is None
    assert beta["parent_uri"] == "http://example.org/A"
    assert alpha["alt_labels"] == ["A"]


def test_hierarchy_parent_child_via_broader():
    mock_session.get_nodes.return_value = ([
        {"id": "http://example.org/Parent", "type": "skos:Concept", "properties": {"content": "Parent Node"}},
        {"id": "http://example.org/Child", "type": "skos:Concept", "properties": {"content": "Child Node"}},
    ], 2)
    mock_session.get_edges.return_value = ([
        {"source": "http://example.org/Parent", "target": "http://example.org/Scheme1", "type": "skos:inScheme"},
        {"source": "http://example.org/Child", "target": "http://example.org/Scheme1", "type": "skos:inScheme"},
        {"source": "http://example.org/Child", "target": "http://example.org/Parent", "type": "skos:broader"},
    ], 3)

    response = client.get("/api/vocabulary/hierarchy?scheme=http://example.org/Scheme1")
    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 1
    assert payload[0]["uri"] == "http://example.org/Parent"
    assert payload[0]["children"][0]["uri"] == "http://example.org/Child"


def test_hierarchy_cycle_does_not_hang():
    mock_session.get_nodes.return_value = ([
        {"id": "http://example.org/A", "type": "skos:Concept", "properties": {"content": "A"}},
        {"id": "http://example.org/B", "type": "skos:Concept", "properties": {"content": "B"}},
    ], 2)
    mock_session.get_edges.return_value = ([
        {"source": "http://example.org/A", "target": "http://example.org/S", "type": "skos:inScheme"},
        {"source": "http://example.org/B", "target": "http://example.org/S", "type": "skos:inScheme"},
        {"source": "http://example.org/A", "target": "http://example.org/B", "type": "skos:broader"},
        {"source": "http://example.org/B", "target": "http://example.org/A", "type": "skos:broader"},
    ], 4)

    response = client.get("/api/vocabulary/hierarchy?scheme=http://example.org/S")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_import_ttl_success():
    mock_session.add_nodes_and_edges.return_value = (2, 1)

    response = client.post(
        "/api/vocabulary/import",
        files={"file": ("vocab.ttl", MINIMAL_TTL, "text/turtle")},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "success"
    assert payload["format"] == "turtle"
    assert payload["nodes_added"] == 2


def test_import_raw_text_success():
    mock_session.add_nodes_and_edges.return_value = (1, 0)

    response = client.post(
        "/api/vocabulary/import",
        data={"text": MINIMAL_TTL.decode("utf-8"), "format": "turtle"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "success"


def test_import_rdf_xml_success():
    mock_session.add_nodes_and_edges.return_value = (1, 0)

    response = client.post(
        "/api/vocabulary/import",
        files={"file": ("vocab.rdf", MINIMAL_RDF_XML, "application/rdf+xml")},
    )
    assert response.status_code == 200
    assert response.json()["format"] == "xml"


def test_import_invalid_file_returns_422():
    response = client.post(
        "/api/vocabulary/import",
        files={"file": ("bad.ttl", b"this is not valid RDF!", "text/turtle")},
    )
    assert response.status_code == 422


def test_import_rejects_cyclic_hierarchy_before_writing_nodes():
    def add_nodes_and_edges(nodes, edges):
        validate_skos_hierarchy(edges)
        return 0, 0

    mock_session.add_nodes_and_edges.side_effect = add_nodes_and_edges

    response = client.post(
        "/api/vocabulary/import",
        files={"file": ("cyclic.ttl", CYCLIC_TTL, "text/turtle")},
    )

    assert response.status_code == 422
    assert "cycle" in response.json()["detail"].lower()
    mock_session.add_nodes_and_edges.assert_called_once()
