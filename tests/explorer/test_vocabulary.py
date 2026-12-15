"""Tests for vocabulary explorer routes."""

import json
import time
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


class _Body:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload, ensure_ascii=False)

    def json(self):
        return self._payload


def _section(prompt, name):
    rows = []
    reading = False
    for line in prompt.splitlines():
        if line == f"{name}:":
            reading = True
            continue
        if reading and line.endswith(":") and "\t" not in line:
            break
        if reading and line:
            rows.append(line)
    return rows


def scripted_vocabulary_chat(settings, prompt, **kwargs):
    if "Task: propose" in prompt:
        return json.dumps({"label": "生产", "terms": [
            {"label": "新类别", "parent": "", "definition": "不在图谱"},
            {"label": "注塑机", "parent": "新类别", "definition": "一种设备"},
        ]}, ensure_ascii=False)
    if "Task: add" in prompt:
        return json.dumps({"additions": [
            {"label": "新类别", "parent": "", "definition": "不在图谱"},
        ]}, ensure_ascii=False)
    if "Task: classify" in prompt:
        assigned = _section(prompt, "Assigned")
        targets = _section(prompt, "Targets")
        root = (assigned or targets)[0].split("\t", 1)[0]
        return json.dumps({"parents": [
            {"id": line.split("\t", 1)[0], "parent": "" if line.startswith(root + "\t") else root}
            for line in targets
        ]})
    if "Task: define" in prompt:
        return json.dumps({"definitions": [
            {"id": line.split("\t", 1)[0], "definition": "一种设备"} for line in _section(prompt, "Targets")
        ]}, ensure_ascii=False)
    raise AssertionError(prompt[:160])


def generate(api, payload):
    response = api.post("/api/vocabulary/generate", json=payload)
    if response.status_code != 202:
        return response
    job_id = response.json()["job_id"]
    for _ in range(500):
        job = api.get(f"/api/vocabulary/jobs/{job_id}").json()
        if job["status"] != "running":
            break
        time.sleep(0.01)
    else:
        raise AssertionError(job)
    if job["status"] == "complete":
        return _Body(200, job["draft"])
    code = {"llm_timeout": 504, "llm_unavailable": 502}.get(job["error"], 502)
    return _Body(code, {"detail": job["error"]})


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
        "terms": [
            {"label": "注塑机", "parent": "", "definition": "一种塑料成型设备。"},
            {"label": "电动注塑机", "parent": "注塑机", "definition": '由“电机”驱动的 "注塑机"。'},
        ],
    }
    calls = []

    def chat(settings, prompt, **kwargs):
        assert "注塑设备" in prompt
        assert settings["model"] == "example"
        calls.append(kwargs["extra"])
        if len(calls) == 1:
            raise RuntimeError("HTTP 400 unsupported response_format")
        return f"<think>...</think>\n```json\n{json.dumps(vocabulary)}\n```"

    monkeypatch.setattr("semantica.explorer.natural_reasoning.chat", chat)
    response = generate(generation_client, {"topic": " 注塑设备 "})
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


def test_vocabulary_diagnostics_capture_retries_without_logging_content(generation_client, monkeypatch, tmp_path):
    import httpx

    monkeypatch.setenv("SEMANTICA_DATA_DIR", str(tmp_path))
    generation_client.app.state.model_settings.update("llm", "http://model.test/v1", "Kimi-K2.6", "secret-key")
    responses = [
        httpx.Response(400, json={"error": {"message": "temperature unsupported: private-prompt"}}),
        httpx.Response(200, json={"choices": [{
            "finish_reason": "length",
            "message": {"content": '{"label":"private-output","concepts":[{}', "reasoning_content": "private-thought"},
        }], "usage": {"completion_tokens": 4096}}),
    ]
    monkeypatch.setattr("semantica.explorer.model_settings.httpx.post", MagicMock(side_effect=responses))
    result = generate(generation_client, {"topic": "private-prompt"})
    assert result.json() == {"detail": "invalid_vocabulary"}
    text = (tmp_path / "logs" / "vocabulary-generation.log").read_text(encoding="utf-8")
    for value in ("secret-key", "private-prompt", "private-output", "private-thought", "model.test"):
        assert value not in text
    event = json.loads(text)
    assert event["mode"] == "text" and event["model"] == "Kimi-K2.6"
    assert event["stage"] == "json" and event["error"] == "NaturalReasoningError"
    assert event["json_position"]["line"] == 1
    first, second = event["attempts"]
    assert first["status"] == 400 and "temperature" in first["hints"]
    assert first["temperature"] == 0 and first["json_object"] is True
    assert second["status"] == 200 and second["json_object"] is False
    assert second["finish_reason"] == "length" and second["completion_tokens"] == 4096


def test_vocabulary_diagnostics_retry_truncated_definition_without_logging_terms(generation_client, monkeypatch, tmp_path):
    monkeypatch.setenv("SEMANTICA_DATA_DIR", str(tmp_path))
    generation_client.app.state.model_settings.update("llm", "http://model.test/v1", "example", "")
    define_calls = 0

    def chat(settings, prompt, **kwargs):
        nonlocal define_calls
        if "Task: propose" in prompt:
            terms = [{"label": f"tool-{i}", "parent": ""} for i in range(3)]
            return json.dumps({"label": "Tools", "terms": terms})
        define_calls += 1
        if define_calls == 1:
            return '{"definitions":[{"id":"001","definition":'
        ids = [line.split("\t", 1)[0] for line in _section(prompt, "Targets")]
        return json.dumps({"definitions": [{"id": ident, "definition": "Example"} for ident in ids]})

    monkeypatch.setattr("semantica.explorer.natural_reasoning.chat", chat)
    result = generate(generation_client, {"topic": "private-input", "size": "compact"})
    assert result.status_code == 200, result.text
    assert result.json()["generated_count"] == 3
    text = (tmp_path / "logs" / "vocabulary-generation.log").read_text(encoding="utf-8")
    assert "private-" not in text and "tool-" not in text
    event = json.loads(text)
    assert event["reason"] == "truncated_batch" and event["stage"] == "complete"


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
    chat = MagicMock(side_effect=scripted_vocabulary_chat)
    monkeypatch.setattr("semantica.explorer.natural_reasoning.chat", chat)
    return generation_client, library, chat


def test_graph_only_filters_unmatched_and_existing_terms(graph_client):
    api, library, chat = graph_client
    active_id = library.active()["id"]
    response = generate(api, {"mode": "graph", "topic": "ignored focus", "graph_id": active_id})
    assert response.status_code == 200, response.text
    prompts = [call.args[1] for call in chat.call_args_list]
    combined = "\n".join(prompts)
    for term in ("设备甲", "注塑机", "生产设备", "成型设备", "subClassOf", "属于", "锁模力", "已有词"):
        assert term in combined
    assert "ignored focus" not in combined and "private value" not in combined
    assert all("Task: add" not in prompt for prompt in prompts)
    draft = response.json()
    assert draft["graph_id"] == active_id
    assert draft["matched_count"] == draft["generated_count"] >= 1
    assert "注塑机" in draft["turtle"]
    assert "新类别" not in draft["turtle"] and "已有词" not in draft["turtle"]
    assert api.get("/api/vocabulary/schemes").json() == []


@pytest.mark.parametrize("topic", ["", "聚焦注塑工艺"])
def test_hybrid_marks_sources_and_imports_into_original_graph(graph_client, topic):
    api, _, chat = graph_client
    result = generate(api, {"mode": "hybrid", "topic": topic})
    assert result.status_code == 200, result.text
    prompts = [call.args[1] for call in chat.call_args_list]
    assert any(topic in prompt and "锁模力" in prompt for prompt in prompts)
    draft = result.json()
    assert draft["matched_count"] >= 1 and draft["generated_count"] > draft["matched_count"]
    assert "新类别" in draft["turtle"] and "注塑机" in draft["turtle"]
    response = api.post("/api/vocabulary/import", data={"text": draft["turtle"], "graph_id": draft["graph_id"]})
    assert response.json()["nodes_added"] == draft["generated_count"] + 1
    assert api.get("/api/vocabulary/schemes").json()[0]["uri"] == draft["scheme_uri"]


@pytest.mark.parametrize("size,expected", [("compact", 20), ("standard", 50), ("detailed", 100), ("full", 165)])
def test_generation_batches_number_terms_and_cover_the_selected_set(graph_client, monkeypatch, size, expected):
    from semantica.explorer.vocabulary_context import GraphTerms

    api, _, chat = graph_client
    terms = GraphTerms(existing={"old"})
    terms.groups["types"].add("Equipment")
    terms.groups["labels"].update({"equipment", "OLD", *(f"term-{i:03}" for i in range(164))})
    monkeypatch.setattr("semantica.explorer.routes.vocabulary.collect_graph_terms", lambda session: terms)
    sent = set()

    def reply(settings, prompt, **kwargs):
        targets = _section(prompt, "Targets")
        if "Task: classify" in prompt:
            assert 1 <= len(targets) <= 40
            labels = [line.split("\t", 1)[1] for line in targets]
            assert sent.isdisjoint(labels)
            sent.update(labels)
        elif "Task: define" in prompt:
            assert 1 <= len(targets) <= 12
        else:
            raise AssertionError(prompt[:80])
        return scripted_vocabulary_chat(settings, prompt, **kwargs)

    chat.side_effect = reply
    result = generate(api, {"mode": "graph", "size": size})
    assert result.status_code == 200, result.text
    draft = result.json()
    assert draft["candidate_count"] == 165
    assert draft["processed_count"] == len(sent) == expected
    assert draft["generated_count"] == draft["matched_count"] == expected
    assert chat.call_count > 1
    assert api.get("/api/vocabulary/schemes").json() == []
    if size == "full":
        imported = api.post("/api/vocabulary/import", data={"text": draft["turtle"], "graph_id": draft["graph_id"]})
        assert imported.json()["nodes_added"] == expected + 1


def test_text_batches_skip_duplicates_and_reject_full_without_graph(graph_client):
    api, _, chat = graph_client
    url = "/api/vocabulary/generate"
    assert api.post(url, json={"mode": "text", "topic": "Tools", "size": "full"}).status_code == 422
    chat.assert_not_called()

    def reply(settings, prompt, **kwargs):
        if "Task: propose" in prompt:
            labels = [f"tool-{i}" for i in list(range(20)) + list(range(15, 35))]
            return json.dumps({"label": "Tools", "terms": [{"label": label, "parent": ""} for label in labels]})
        ids = [line.split("\t", 1)[0] for line in _section(prompt, "Targets")]
        return json.dumps({"definitions": [{"id": ident, "definition": "Example"} for ident in ids]})

    chat.side_effect = reply
    result = generate(api, {"mode": "text", "topic": "Tools", "size": "standard"})
    assert result.status_code == 200, result.text
    draft = result.json()
    assert draft["generated_count"] == 35
    assert draft["matched_count"] == 0 and draft["candidate_count"] == 35
    assert any("tool-0" in call.args[1] for call in chat.call_args_list)


def test_text_generation_does_not_collect_graph_context(graph_client, monkeypatch):
    api, _, chat = graph_client
    collect = MagicMock(side_effect=AssertionError("text-only must not read graph data"))
    monkeypatch.setattr("semantica.explorer.routes.vocabulary.collect_graph_terms", collect)
    response = generate(api, {"mode": "text", "topic": "主题"})
    assert response.status_code == 200
    assert any("主题" in call.args[1] for call in chat.call_args_list)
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
        assert response.status_code == 422
        assert response.json()["detail"] == "graph_empty"
    chat.assert_not_called()
    response = api.post("/api/vocabulary/import", data={"text": MINIMAL_TTL.decode(), "graph_id": old})
    assert response.status_code == 409
    assert api.get("/api/vocabulary/schemes").json() == []


def test_malformed_model_batches_keep_completed_graph_terms(graph_client):
    api, _, chat = graph_client
    chat.side_effect = lambda *args, **kwargs: "not JSON"
    response = generate(api, {"mode": "hybrid"})
    assert response.status_code == 200, response.text
    draft = response.json()
    assert draft["matched_count"] >= 1 and draft["fallback_count"] >= 1
    assert "注塑机" in draft["turtle"]


def test_hybrid_prioritizes_focus_with_a_small_context_window(graph_client):
    api, library, chat = graph_client
    api.app.state.model_settings.update("llm", "http://model.test/v1", "tiny", "", 1024)
    library.session.add_nodes_and_edges([
        {"id": f"node-{i}", "type": "设备", "content": f"machine-{i:03d}"}
        for i in range(200)
    ], [])
    chat.side_effect = scripted_vocabulary_chat
    response = generate(api, {"mode": "hybrid", "topic": "machine-199", "size": "compact"})
    assert response.status_code == 200, response.text
    prompts = [call.args[1] for call in chat.call_args_list]
    assert any("machine-199" in prompt for prompt in prompts)
    assert all("machine-180" not in prompt for prompt in prompts)
    for call in chat.call_args_list:
        assert len(call.args[1].encode()) + call.kwargs["max_tokens"] <= 1024


@pytest.mark.parametrize("reply", [
    "not JSON",
    '{"label":"Tools","concepts":[]}',
    '{"label":"Tools","concepts":[{"label":" ","definition":"Missing label"}]}',
    RuntimeError("HTTP 500 private-key"),
])
def test_generate_rejects_invalid_output_without_graph_writes(generation_client, monkeypatch, reply):
    generation_client.app.state.model_settings.update("llm", "http://model.test/v1", "example", "")
    chat = MagicMock(side_effect=reply) if isinstance(reply, Exception) else MagicMock(return_value=reply)
    monkeypatch.setattr("semantica.explorer.natural_reasoning.chat", chat)
    response = generate(generation_client, {"topic": "Tools"})
    assert response.status_code == 502
    assert "private-key" not in response.text
    assert generation_client.get("/api/vocabulary/schemes").json() == []


def test_failed_definition_batch_resumes_without_repeating_classification(graph_client, monkeypatch):
    from semantica.explorer.vocabulary_context import GraphTerms

    api, _, chat = graph_client
    terms = GraphTerms()
    terms.groups["labels"].update(f"term-{index:03d}" for index in range(15))
    monkeypatch.setattr("semantica.explorer.routes.vocabulary.collect_graph_terms", lambda session: terms)
    define_calls = {"count": 0}

    def fail_second_definition(settings, prompt, **kwargs):
        if "Task: define" in prompt:
            define_calls["count"] += 1
            if define_calls["count"] == 2:
                raise RuntimeError("HTTP 500 stop")
        return scripted_vocabulary_chat(settings, prompt, **kwargs)

    chat.side_effect = fail_second_definition
    started = api.post("/api/vocabulary/generate", json={"mode": "graph", "size": "compact"})
    job_id = started.json()["job_id"]
    for _ in range(500):
        job = api.get(f"/api/vocabulary/jobs/{job_id}").json()
        if job["status"] != "running":
            break
        time.sleep(0.01)
    assert job["status"] == "failed" and job["generated_count"] == 12
    classified = sum("Task: classify" in call.args[1] for call in chat.call_args_list)
    chat.side_effect = scripted_vocabulary_chat
    assert api.post(f"/api/vocabulary/jobs/{job_id}/resume").status_code == 200
    for _ in range(500):
        job = api.get(f"/api/vocabulary/jobs/{job_id}").json()
        if job["status"] != "running":
            break
        time.sleep(0.01)
    assert job["status"] == "complete", job
    assert job["draft"]["generated_count"] == 15
    assert sum("Task: classify" in call.args[1] for call in chat.call_args_list) == classified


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


def _concept_editor():
    api = FastAPI()
    api.include_router(router)
    session = GraphSession(ContextGraph(advanced_analytics=False))
    api.dependency_overrides[get_session] = lambda: session
    session.add_node("http://example.org/S", "skos:ConceptScheme", content="Scheme")
    session.add_node("http://example.org/A", "skos:Concept", content="Alpha", pref_label="Alpha")
    session.add_node("http://example.org/B", "skos:Concept", content="Beta", pref_label="Beta")
    session.add_node("http://example.org/C", "skos:Concept", content="Gamma", pref_label="Gamma")
    for concept in ("http://example.org/A", "http://example.org/B", "http://example.org/C"):
        session.add_edge(concept, "http://example.org/S", edge_type="skos:inScheme")
    session.add_edge("http://example.org/A", "http://example.org/S", edge_type="skos:topConceptOf")
    session.add_edge("http://example.org/B", "http://example.org/A", edge_type="skos:broader")
    session.add_edge("http://example.org/C", "http://example.org/B", edge_type="skos:broader")
    return TestClient(api), session


def _concept_body(**overrides):
    body = {
        "scheme_uri": "http://example.org/S",
        "pref_label": "贝塔",
        "alt_labels": ["β"],
        "description": "第二个概念",
        "notation": "B1",
        "parent_uri": None,
    }
    body.update(overrides)
    return body


def test_edit_concept_updates_label_definition_and_parent():
    client, session = _concept_editor()
    response = client.patch(
        "/api/vocabulary/concepts",
        json=_concept_body(uri="http://example.org/B", parent_uri=None),
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["pref_label"] == "贝塔"
    assert payload["description"] == "第二个概念"
    assert payload["notation"] == "B1"
    assert payload["alt_labels"] == ["β"]
    assert payload["parent_uri"] is None
    assert session.get_node("http://example.org/B")["content"] == "贝塔"

    tree = client.get("/api/vocabulary/hierarchy?scheme=http://example.org/S").json()
    beta = next(node for node in tree if node["uri"] == "http://example.org/B")
    assert beta["children"][0]["uri"] == "http://example.org/C"


def test_edit_concept_rejects_a_parent_cycle_without_writing():
    client, session = _concept_editor()
    response = client.patch(
        "/api/vocabulary/concepts",
        json=_concept_body(uri="http://example.org/A", pref_label="改名", parent_uri="http://example.org/B"),
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "invalid_parent"
    assert session.get_node("http://example.org/A")["content"] == "Alpha"


def test_edit_concept_requires_a_label():
    client, _session = _concept_editor()
    response = client.patch(
        "/api/vocabulary/concepts",
        json=_concept_body(uri="http://example.org/B", pref_label="   "),
    )
    assert response.status_code == 422
    assert response.json()["detail"] == "label_required"


def test_create_and_delete_concept_keeps_the_remaining_hierarchy():
    client, _session = _concept_editor()
    created = client.post("/api/vocabulary/concepts", json=_concept_body(parent_uri="http://example.org/A"))
    assert created.status_code == 201
    created_uri = created.json()["uri"]
    assert created.json()["parent_uri"] == "http://example.org/A"

    removed = client.delete(
        "/api/vocabulary/concepts",
        params={"uri": "http://example.org/B", "scheme": "http://example.org/S"},
    )
    assert removed.status_code == 204

    tree = client.get("/api/vocabulary/hierarchy?scheme=http://example.org/S").json()
    alpha = next(node for node in tree if node["uri"] == "http://example.org/A")
    child_uris = {child["uri"] for child in alpha["children"]}
    assert "http://example.org/C" in child_uris
    assert created_uri in child_uris
    assert "http://example.org/B" not in child_uris
