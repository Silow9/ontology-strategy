"""Generate a reviewable SKOS draft without modifying the active graph.

The model never returns the hierarchy as one nested document. Graph terms are
numbered by the server; the model only assigns parent ids and writes short
definitions, in batches small enough to finish. Completed batches stay in the
checkpoint when a later batch fails.
"""

import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Annotated, Any, Callable, Literal
from uuid import uuid4

from pydantic import BaseModel, Field, StringConstraints, model_validator
from rdflib import Graph, Literal as RDFLiteral, URIRef
from rdflib.namespace import RDF, SKOS

from .natural_reasoning import NaturalReasoningError, chat_json
from .vocabulary_context import GraphTerms
from .vocabulary_diagnostics import note

_JSON_SYSTEM = "Return only the JSON object requested by the task. Do not add markdown or prose."
_CLASSIFY_WIDTH = 40
_DEFINE_WIDTH = 12
_TRANSLATE_WIDTH = 40
_ADDITION_LIMIT = 20
_LANGUAGES = {"en": "English", "zh": "Simplified Chinese"}
_GRAPH_TERMS = Path(__file__).resolve().parents[2] / "explorer" / "src" / "i18n" / "graphTerms.ts"
_TERM_ENTRY = re.compile(
    r'^\s*(?:"((?:\\.|[^"\\])*)"|([A-Za-z_][\w:-]*))\s*:\s*"((?:\\.|[^"\\])*)"\s*,?\s*(?://.*)?$'
)
_glossary_cache: dict[str, str] | None = None

# Minimum shown in the UI, hard output ceiling. Batches are sized separately.
_SIZES = {
    "compact": (10, 20),
    "standard": (30, 50),
    "detailed": (50, 100),
    "full": (0, 800),
}


class VocabularyInputError(ValueError):
    """A request or its graph lacks the input needed for the selected mode."""


Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class VocabularyPrompt(BaseModel):
    # Keep older clients that only send a topic in text-only mode.
    mode: Literal["graph", "text", "hybrid"] = "text"
    size: Literal["compact", "standard", "detailed", "full"] = "compact"
    topic: Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] = ""
    graph_id: str | None = None
    locale: Literal["en", "zh"] = "en"

    @model_validator(mode="after")
    def require_text_topic(self):
        if self.mode == "text" and not self.topic:
            raise ValueError("topic_required")
        if self.mode == "text" and self.size == "full":
            raise ValueError("full_requires_graph")
        return self


class DraftConcept(BaseModel):
    label: Label
    definition: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
    children: list["DraftConcept"] = Field(default_factory=list)
    source: Literal["graph", "ai"] = "ai"


class VocabularyDraft(BaseModel):
    label: Label
    concepts: list[DraftConcept] = Field(min_length=1, max_length=_SIZES["full"][1])
    candidate_count: int
    generated_count: int
    matched_count: int
    processed_count: int
    fallback_count: int = 0
    scheme_uri: str
    turtle: str
    model: str
    graph_id: str | None = None


@dataclass
class _Seed:
    id: str
    label: str
    source: str = "graph"
    parent: str = ""
    definition: str = ""
    classified: bool = False
    localized: bool = False


def _clean(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _width(settings: dict[str, Any], desired: int) -> int:
    room = int(settings["context_length"]) - 700
    return max(1, min(desired, room // 48))


def _output_tokens(settings: dict[str, Any], prompt: str, desired: int) -> int:
    budget = int(settings["context_length"]) - len(prompt.encode("utf-8")) - 256
    if budget < 96:
        raise VocabularyInputError("topic_too_long")
    return min(desired, budget)


def _section(title: str, rows: list[str]) -> list[str]:
    return [f"{title}:", *rows] if rows else []


def _checkpoint(
    seeds: list[_Seed], label: str, additions_done: bool, candidate_count: int, label_localized: bool,
) -> dict[str, Any]:
    return {
        "seeds": [asdict(seed) for seed in seeds],
        "label": label,
        "additions_done": additions_done,
        "candidate_count": candidate_count,
        "label_localized": label_localized,
    }


def _language_line(locale: str) -> str:
    return f"Language: {_LANGUAGES[locale]}. Write every label and definition in this language."


def _normalize_term(raw: str) -> str:
    text = re.sub(r"([a-z\d])([A-Z])", r"\1_\2", raw.strip())
    text = re.sub(r"[\s-]+", "_", text.lower())
    return re.sub(r"_+", "_", text)


def _graph_term_glossary() -> dict[str, str]:
    """Display names already chosen for the Chinese interface, keyed like graphTerms.ts."""
    global _glossary_cache
    if _glossary_cache is not None:
        return _glossary_cache
    glossary: dict[str, str] = {}
    if _GRAPH_TERMS.is_file():
        for line in _GRAPH_TERMS.read_text(encoding="utf-8").splitlines():
            match = _TERM_ENTRY.match(line)
            if not match:
                continue
            key = match.group(1) if match.group(1) is not None else match.group(2)
            glossary[_normalize_term(key)] = match.group(3)
    _glossary_cache = glossary
    return glossary


def _replace_label(seed: _Seed, label: str) -> None:
    cleaned = _clean(label, 120)
    if not cleaned:
        return
    if cleaned != seed.label:
        seed.definition = ""
        seed.label = cleaned
    seed.localized = True


def _select_graph(request: VocabularyPrompt, terms: GraphTerms) -> tuple[list[_Seed], int]:
    pending = terms.candidates("" if request.mode == "graph" else request.topic)
    if not pending:
        raise VocabularyInputError("graph_empty")
    maximum = _SIZES[request.size][1]
    chosen = list(pending.items())[:maximum]
    seeds = [
        _Seed(id=f"{index:03d}", label=item[1], source="graph")
        for index, (_key, item) in enumerate(chosen, start=1)
    ]
    return seeds, len(pending)


def _select_text(settings: dict[str, Any], request: VocabularyPrompt) -> tuple[list[_Seed], str]:
    minimum, maximum = _SIZES[request.size]
    prompt = "\n".join((
        "Task: propose",
        _language_line(request.locale),
        f"Create {minimum} to {maximum} distinct concepts.",
        "Each definition is one sentence of at most 80 characters.",
        'Return {"label":"scheme","terms":[{"label":"Machine","parent":"","definition":"One sentence."}]}',
        "parent is the exact label of a broader term in this list, or an empty string.",
        "Topic:",
        request.topic,
    ))
    data = chat_json(
        settings, prompt, system=_JSON_SYSTEM,
        max_tokens=_output_tokens(settings, prompt, min(4096, 256 + maximum * 80)),
    )
    rows = data.get("terms")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Invalid concept hierarchy")
    label = _clean(data.get("label"), 120)
    pending: list[tuple[_Seed, str]] = []
    seen: set[str] = set()
    for row in rows:
        if len(pending) >= maximum or not isinstance(row, dict):
            continue
        text = _clean(row.get("label"), 120)
        if not text or text.casefold() in seen:
            note(reason="duplicate_label")
            continue
        seen.add(text.casefold())
        pending.append((_Seed(
            id=f"{len(pending) + 1:03d}", label=text, source="ai",
            definition=_clean(row.get("definition"), 600), classified=True,
        ), _clean(row.get("parent"), 120)))
    if not pending:
        raise ValueError("Invalid concept hierarchy")
    by_label = {seed.label.casefold(): seed.id for seed, _parent in pending}
    seeds = []
    for seed, parent in pending:
        parent_id = by_label.get(parent.casefold(), "")
        seed.parent = "" if parent_id == seed.id else parent_id
        seeds.append(seed)
    return seeds, label or seeds[0].label


def _run_batches(
    settings: dict[str, Any], items: list[_Seed], width: int, stage: str,
    prompt_for: Callable[[list[_Seed]], str], accept: Callable[[dict[str, Any], list[_Seed]], list[_Seed]],
    give_up: Callable[[_Seed], None], report: Callable[..., None],
) -> None:
    initial = max(1, width)
    pending = list(items)
    total = max(1, (len(items) + initial - 1) // initial)
    index = 0
    current = initial
    while pending:
        size = min(current, len(pending))
        chunk = pending[:size]
        index += 1
        report(stage=stage, batch=min(index, total), batch_total=total)
        try:
            prompt = prompt_for(chunk)
            data = chat_json(
                settings, prompt, system=_JSON_SYSTEM,
                max_tokens=_output_tokens(settings, prompt, min(2048, 64 + size * 80)),
            )
            missing = accept(data, chunk)
        except (NaturalReasoningError, VocabularyInputError):
            missing = list(chunk)
            note(reason="truncated_batch", batch_size=size)
        if missing and size > 1:
            current = max(1, size // 2)
            pending = missing + pending[size:]
            report(reason="retry_batch")
            continue
        for item in missing:
            give_up(item)
        current = initial
        pending = pending[size:]
        report(stage=stage, batch=min(index, total), batch_total=total)


def _valid_parents(data: dict[str, Any], chunk: list[_Seed], ids: set[str]) -> list[_Seed]:
    rows = data.get("parents") if isinstance(data, dict) else None
    found: dict[str, str] = {}
    if isinstance(rows, list):
        wanted = {seed.id for seed in chunk}
        for row in rows:
            if not isinstance(row, dict):
                continue
            ident = str(row.get("id") or "")
            parent = str(row.get("parent") or "")
            if ident in wanted:
                found[ident] = parent if parent in ids and parent != ident else ""
    missing = []
    for seed in chunk:
        if seed.id not in found:
            missing.append(seed)
            continue
        seed.parent = found[seed.id]
        seed.classified = True
    return missing


def _valid_definitions(data: dict[str, Any], chunk: list[_Seed]) -> list[_Seed]:
    rows = data.get("definitions") if isinstance(data, dict) else None
    found: dict[str, str] = {}
    if isinstance(rows, list):
        wanted = {seed.id for seed in chunk}
        for row in rows:
            if not isinstance(row, dict):
                continue
            ident = str(row.get("id") or "")
            definition = _clean(row.get("definition"), 600)
            if ident in wanted and definition:
                found[ident] = definition
    missing = []
    for seed in chunk:
        if seed.id not in found:
            missing.append(seed)
        else:
            seed.definition = found[seed.id]
    return missing


def _classify_prompt(
    request: VocabularyPrompt, terms: GraphTerms, seeds: list[_Seed], chunk: list[_Seed],
) -> str:
    selected = {seed.label for seed in seeds}
    links = []
    for source, predicate, target in sorted(terms.links):
        if source in selected or target in selected:
            links.append(f"{source}\t{predicate}\t{target}")
        if len(links) == 30:
            break
    assigned_seeds = [seed for seed in seeds if seed.classified and not seed.parent]
    assigned_seeds += [seed for seed in seeds if seed.classified and seed.parent]
    rows = ["Task: classify", 'Return {"parents":[{"id":"002","parent":"001"}]}. Use "" when a target is a root.']
    if request.mode != "graph" and request.topic:
        rows.append(f"Focus: {request.topic}")
    if terms.existing:
        rows.append("Existing: " + ", ".join(sorted(terms.existing)[:40]))
    rows += _section("Links", links)
    rows += _section("Assigned", [f"{seed.id}\t{seed.label}" for seed in assigned_seeds[:20]])
    rows += _section("Targets", [f"{seed.id}\t{seed.label}" for seed in chunk])
    return "\n".join(rows)


def _define_prompt(locale: str, chunk: list[_Seed]) -> str:
    rows = [
        "Task: define",
        _language_line(locale),
        'Return {"definitions":[{"id":"001","definition":"One sentence of at most 80 characters."}]}',
        "Define every target exactly once and do not add ids.",
    ]
    rows += _section("Targets", [f"{seed.id}\t{seed.label}\t{seed.parent}" for seed in chunk])
    return "\n".join(rows)


def _add_concepts(
    settings: dict[str, Any], request: VocabularyPrompt, seeds: list[_Seed], maximum: int,
) -> None:
    room = min(_ADDITION_LIMIT, maximum - len(seeds))
    if room <= 0:
        return
    listed = "\n".join(f"{seed.id}\t{seed.label}" for seed in seeds[:80])
    prompt = "\n".join((
        "Task: add",
        _language_line(request.locale),
        f"Maximum: {room}",
        f"Focus: {request.topic}",
        'Return {"additions":[{"label":"Quality check","parent":"001","definition":"One sentence."}]}',
        "Add only concepts that are missing. parent is one of the ids below, or an empty string.",
        "Targets:",
        listed,
    ))
    try:
        data = chat_json(
            settings, prompt, system=_JSON_SYSTEM, max_tokens=_output_tokens(settings, prompt, 2048),
        )
    except (NaturalReasoningError, VocabularyInputError):
        note(reason="additions_skipped")
        return
    rows = data.get("additions") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return
    ids = {seed.id for seed in seeds}
    labels = {seed.label.casefold() for seed in seeds}
    next_id = max(int(seed.id) for seed in seeds) + 1
    for row in rows:
        if len(seeds) >= maximum or not isinstance(row, dict):
            continue
        label = _clean(row.get("label"), 120)
        if not label or label.casefold() in labels:
            continue
        parent = str(row.get("parent") or "")
        seeds.append(_Seed(
            id=f"{next_id:03d}", label=label, source="ai", classified=True,
            parent=parent if parent in ids else "", definition=_clean(row.get("definition"), 600),
        ))
        labels.add(label.casefold())
        next_id += 1


def _normalize(seeds: list[_Seed]) -> list[_Seed]:
    usable: list[_Seed] = []
    seen: set[str] = set()
    for seed in seeds:
        key = seed.label.casefold()
        if not seed.definition or key in seen:
            continue
        seen.add(key)
        usable.append(seed)
    ids = {seed.id for seed in usable}
    parent = {seed.id: seed.parent if seed.parent in ids and seed.parent != seed.id else "" for seed in usable}
    for start in list(parent):
        seen_ids: list[str] = []
        node = start
        while parent.get(node):
            if node in seen_ids:
                parent[seen_ids[-1]] = ""
                break
            seen_ids.append(node)
            node = parent[node]

    def depth(node: str, guard: int = 0) -> int:
        if not parent.get(node) or guard > 8:
            return 1
        return 1 + depth(parent[node], guard + 1)

    for seed in usable:
        while depth(seed.id) > 5 and parent.get(seed.id):
            parent[seed.id] = parent.get(parent[seed.id], "")
        seed.parent = parent[seed.id]
    return usable


def _build_tree(seeds: list[_Seed]) -> list[DraftConcept]:
    nodes = {
        seed.id: DraftConcept(label=seed.label, definition=seed.definition, source=seed.source, children=[])
        for seed in seeds
    }
    roots = []
    for seed in seeds:
        if seed.parent:
            nodes[seed.parent].children.append(nodes[seed.id])
        else:
            roots.append(nodes[seed.id])
    return roots


def _valid_translations(data: dict[str, Any], chunk: list[_Seed]) -> list[_Seed]:
    rows = data.get("translations") if isinstance(data, dict) else None
    found: dict[str, str] = {}
    if isinstance(rows, list):
        wanted = {seed.id for seed in chunk}
        for row in rows:
            if not isinstance(row, dict):
                continue
            ident = str(row.get("id") or "")
            label = _clean(row.get("label"), 120)
            if ident in wanted and label:
                found[ident] = label
    missing = []
    for seed in chunk:
        if seed.id not in found:
            missing.append(seed)
        else:
            _replace_label(seed, found[seed.id])
    return missing


def _translate_prompt(locale: str, chunk: list[_Seed]) -> str:
    rows = [
        "Task: translate",
        _language_line(locale),
        'Return {"translations":[{"id":"001","label":"translated name"}]}',
        "Translate every target exactly once. If a target is already in that language, return it unchanged.",
        "Do not add ids.",
    ]
    rows += _section("Targets", [f"{seed.id}\t{seed.label}" for seed in chunk])
    return "\n".join(rows)


def _localize(
    settings: dict[str, Any], locale: str, seeds: list[_Seed], label: str, label_localized: bool,
    report: Callable[..., None],
) -> tuple[str, bool]:
    """Reuse display names from graphTerms.ts, then ask the model to translate the rest."""
    if locale == "en":
        for seed in seeds:
            seed.localized = True
        return label, True
    glossary = _graph_term_glossary()
    pending: list[_Seed] = []
    for seed in seeds:
        if seed.localized:
            continue
        hit = glossary.get(_normalize_term(seed.label), "")
        if hit:
            _replace_label(seed, hit)
        else:
            pending.append(seed)
    scheme: _Seed | None = None
    if label and not label_localized:
        hit = glossary.get(_normalize_term(label), "")
        if hit:
            label = _clean(hit, 120) or label
        else:
            scheme = _Seed(id="s", label=label, source="ai")
            pending.append(scheme)
    if pending:
        def accept(data: dict[str, Any], chunk: list[_Seed]) -> list[_Seed]:
            return _valid_translations(data, chunk)

        def give_up(seed: _Seed) -> None:
            seed.localized = True

        _run_batches(
            settings, pending, _width(settings, _TRANSLATE_WIDTH), "translate",
            lambda chunk: _translate_prompt(locale, chunk), accept, give_up, report,
        )
    if scheme is not None:
        label = scheme.label
    return label, True


def _serialize(label: str, concepts: list[DraftConcept], locale: str) -> tuple[str, str]:
    # Only labels and definitions come from the model. Assign fresh identifiers so
    # importing a draft never merges it with an existing, similarly named scheme.
    scheme = URIRef(f"urn:uuid:{uuid4()}")
    graph = Graph()
    graph.add((scheme, RDF.type, SKOS.ConceptScheme))
    graph.add((scheme, SKOS.prefLabel, RDFLiteral(label, lang=locale)))
    count = 0

    def add_concept(concept: DraftConcept, parent: URIRef | None) -> None:
        nonlocal count
        count += 1
        uri = URIRef(f"{scheme}#c{count:02d}")
        graph.add((uri, RDF.type, SKOS.Concept))
        graph.add((uri, SKOS.prefLabel, RDFLiteral(concept.label, lang=locale)))
        graph.add((uri, SKOS.definition, RDFLiteral(concept.definition, lang=locale)))
        graph.add((uri, SKOS.inScheme, scheme))
        if parent is None:
            graph.add((uri, SKOS.topConceptOf, scheme))
        else:
            graph.add((uri, SKOS.broader, parent))
        for child in concept.children:
            add_concept(child, uri)

    for root in concepts:
        add_concept(root, None)
    return graph.serialize(format="turtle"), str(scheme)


def generate_vocabulary(
    settings: dict[str, Any], request: VocabularyPrompt, terms: GraphTerms | None = None,
    checkpoint: dict[str, Any] | None = None, on_progress: Callable[[dict[str, Any]], None] | None = None,
) -> VocabularyDraft:
    """Build one draft, reusing a checkpoint when a previous attempt stopped."""
    retries = 0
    fallbacks = 0
    label_localized = False
    additions_done = request.mode != "hybrid"
    if checkpoint and checkpoint.get("seeds"):
        seeds = [_Seed(**item) for item in checkpoint["seeds"]]
        label = checkpoint.get("label") or ""
        additions_done = bool(checkpoint.get("additions_done"))
        candidate_count = int(checkpoint.get("candidate_count") or len(seeds))
        label_localized = bool(checkpoint.get("label_localized"))
    elif request.mode == "text":
        note(stage="select")
        seeds, label = _select_text(settings, request)
        candidate_count = len(seeds)
    else:
        if terms is None:
            raise VocabularyInputError("graph_empty")
        note(stage="select")
        seeds, candidate_count = _select_graph(request, terms)
        label = ""

    progress = {"stage": "select", "batch": 0, "batch_total": 0}

    def report(**fields: Any) -> None:
        progress.update({
            key: fields[key] for key in ("stage", "batch", "batch_total") if key in fields
        })
        safe = {
            key: fields[key] for key in ("stage", "batch", "retries", "reason", "candidate_count", "generated_count")
            if key in fields
        }
        if safe:
            note(**safe)
        if on_progress is None:
            return
        classified = sum(seed.classified for seed in seeds)
        defined = sum(bool(seed.definition) for seed in seeds)
        on_progress({
            **progress,
            "retries": retries,
            "fallback_count": fallbacks,
            "candidate_count": candidate_count,
            "generated_count": defined,
            "percent": min(99, round(100 * (classified + defined) / max(1, len(seeds) * 2))),
            "checkpoint": _checkpoint(seeds, label, additions_done, candidate_count, label_localized),
        })

    def give_up_parent(seed: _Seed) -> None:
        seed.classified = True
        seed.parent = ""

    def give_up_definition(seed: _Seed) -> None:
        nonlocal fallbacks
        seed.definition = seed.label
        fallbacks += 1
        note(reason="definition_fallback")

    def retry(**fields: Any) -> None:
        nonlocal retries
        retries += 1
        fields.pop("reason", None)
        report(retries=retries, **fields)

    report(stage="select", batch=0, batch_total=0)
    label, label_localized = _localize(settings, request.locale, seeds, label, label_localized, report)
    if any(not seed.classified for seed in seeds):
        if terms is None:
            raise VocabularyInputError("graph_empty")
        ids = {seed.id for seed in seeds}

        def accept(data: dict[str, Any], chunk: list[_Seed]) -> list[_Seed]:
            return _valid_parents(data, chunk, ids)

        def batched(chunk: list[_Seed]) -> str:
            return _classify_prompt(request, terms, seeds, chunk)

        _run_batches(
            settings, [seed for seed in seeds if not seed.classified],
            _width(settings, _CLASSIFY_WIDTH), "classify", batched, accept, give_up_parent,
            lambda **fields: retry(**fields) if fields.get("reason") else report(**fields),
        )
    if request.mode == "hybrid" and not additions_done:
        report(stage="add", batch=1, batch_total=1)
        _add_concepts(settings, request, seeds, _SIZES[request.size][1])
        additions_done = True
        report(stage="add", batch=1, batch_total=1)
    label, label_localized = _localize(settings, request.locale, seeds, label, label_localized, report)
    undefined = [seed for seed in seeds if not seed.definition]
    if undefined:
        _run_batches(
            settings, undefined, _width(settings, _DEFINE_WIDTH), "define",
            lambda chunk: _define_prompt(request.locale, chunk),
            _valid_definitions, give_up_definition,
            lambda **fields: retry(**fields) if fields.get("reason") else report(**fields),
        )
    report(stage="assemble", batch=1, batch_total=1)
    usable = _normalize(seeds)
    concepts = _build_tree(usable)
    matched = sum(seed.source == "graph" for seed in usable)
    note(concept_count=len(usable), graph_matches=matched, root_count=len(concepts))
    if request.mode != "text" and matched == 0:
        note(reason="no_graph_match")
        raise VocabularyInputError("no_graph_match")
    if not concepts:
        raise ValueError("Invalid concept hierarchy")
    note(stage="serialize")
    turtle, scheme = _serialize(label or concepts[0].label, concepts, request.locale)
    return VocabularyDraft(
        label=label or concepts[0].label, concepts=concepts, scheme_uri=scheme, turtle=turtle,
        model=settings["model"], candidate_count=candidate_count, generated_count=len(usable),
        matched_count=matched, processed_count=sum(seed.source == "graph" for seed in seeds),
        fallback_count=fallbacks,
    )
