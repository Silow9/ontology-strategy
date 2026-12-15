import re

from semantica.explorer.vocabulary_context import GraphTerms
from semantica.explorer.vocabulary_generation import (
    VocabularyPrompt,
    _graph_term_glossary,
    generate_vocabulary,
)

SETTINGS = {"context_length": 8192, "model": "test-model"}


def _ids(prompt: str) -> list[str]:
    return re.findall(r"(?m)^(\d{3})\t", prompt)


def test_glossary_reads_the_existing_term_catalog():
    glossary = _graph_term_glossary()
    assert glossary["capacity"] == "产能"
    assert glossary["category"] == "类别"
    assert glossary["material"] == "材料"
    assert glossary["rdfs:domain"] == "定义域"
    assert "decimal" not in glossary
    assert "rate_per_hour" not in glossary


def test_chinese_generation_reuses_catalog_and_translates_the_rest(monkeypatch):
    prompts: list[str] = []

    def reply(_settings, prompt, **_kwargs):
        prompts.append(prompt)
        if prompt.startswith("Task: translate"):
            targets = prompt.split("Targets:", 1)[1]
            assert "capacity" not in targets
            assert "category" not in targets
            assert "material" not in targets
            assert "decimal" in targets
            return {"translations": [{"id": "003", "label": "小数"}]}
        if prompt.startswith("Task: classify"):
            assert "产能" in prompt and "小数" in prompt
            return {"parents": [{"id": ident, "parent": ""} for ident in _ids(prompt)]}
        if prompt.startswith("Task: define"):
            assert "Simplified Chinese" in prompt
            assert "产能" in prompt and "小数" in prompt
            return {"definitions": [{"id": ident, "definition": "一句定义。"} for ident in _ids(prompt)]}
        raise AssertionError(prompt.splitlines()[0])

    monkeypatch.setattr("semantica.explorer.vocabulary_generation.chat_json", reply)
    terms = GraphTerms()
    terms.groups["properties"].update({"capacity", "category", "decimal", "material"})
    draft = generate_vocabulary(
        SETTINGS, VocabularyPrompt(mode="graph", size="compact", locale="zh"), terms,
    )

    labels = [concept.label for concept in draft.concepts]
    assert labels == ["产能", "类别", "小数", "材料"]
    assert all(concept.definition == "一句定义。" for concept in draft.concepts)
    assert '"产能"@zh' in draft.turtle
    assert '"小数"@zh' in draft.turtle
    assert [prompt.splitlines()[0] for prompt in prompts] == ["Task: translate", "Task: classify", "Task: define"]


def test_english_generation_keeps_source_labels(monkeypatch):
    prompts: list[str] = []

    def reply(_settings, prompt, **_kwargs):
        prompts.append(prompt)
        if prompt.startswith("Task: classify"):
            return {"parents": [{"id": ident, "parent": ""} for ident in _ids(prompt)]}
        if prompt.startswith("Task: define"):
            assert "English" in prompt
            return {"definitions": [{"id": ident, "definition": "One sentence."} for ident in _ids(prompt)]}
        raise AssertionError(prompt.splitlines()[0])

    monkeypatch.setattr("semantica.explorer.vocabulary_generation.chat_json", reply)
    terms = GraphTerms()
    terms.groups["properties"].update({"capacity", "decimal"})
    draft = generate_vocabulary(
        SETTINGS, VocabularyPrompt(mode="graph", size="compact", locale="en"), terms,
    )

    assert [concept.label for concept in draft.concepts] == ["capacity", "decimal"]
    assert '"capacity"@en' in draft.turtle
    assert [prompt.splitlines()[0] for prompt in prompts] == ["Task: classify", "Task: define"]


def test_text_generation_checks_catalog_before_translating(monkeypatch):
    def reply(_settings, prompt, **_kwargs):
        if prompt.startswith("Task: propose"):
            assert "Simplified Chinese" in prompt
            return {
                "label": "Equipment",
                "terms": [
                    {"label": "capacity", "parent": "", "definition": "Capacity."},
                    {"label": "rate_per_hour", "parent": "capacity", "definition": "Rate."},
                ],
            }
        if prompt.startswith("Task: translate"):
            targets = prompt.split("Targets:", 1)[1]
            assert "capacity" not in targets
            assert "Equipment" not in targets
            assert "rate_per_hour" in targets
            return {"translations": [{"id": "002", "label": "每小时速率"}]}
        if prompt.startswith("Task: define"):
            return {"definitions": [{"id": ident, "definition": "一句定义。"} for ident in _ids(prompt)]}
        raise AssertionError(prompt.splitlines()[0])

    monkeypatch.setattr("semantica.explorer.vocabulary_generation.chat_json", reply)
    draft = generate_vocabulary(
        SETTINGS, VocabularyPrompt(mode="text", size="compact", locale="zh", topic="设备"),
    )

    assert draft.label == "生产设备"
    assert draft.concepts[0].label == "产能"
    assert draft.concepts[0].children[0].label == "每小时速率"
    assert draft.concepts[0].definition == "一句定义。"
