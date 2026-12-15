"""
Vocabulary routes for SKOS scheme discovery, hierarchy browsing, import, and editing.
"""

import asyncio
from collections import defaultdict
from contextlib import nullcontext
from typing import Dict, List, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile

from ..dependencies import get_session
from ..graph_library import GraphLibraryError
from ..model_settings import ModelSettingsStore
from ..schemas import (
    ConceptNode,
    ConceptSummary,
    ConceptUpdate,
    ConceptWrite,
    VocabularyImportResponse,
    VocabularyScheme,
)
from ..session import GraphSession
from ..utils.rdf_parser import parse_skos_file
from ..vocabulary_context import collect_graph_terms
from ..vocabulary_generation import VocabularyInputError, VocabularyPrompt
from ..vocabulary_jobs import VocabularyJobView, get_vocabulary_job, resume_vocabulary_job, start_vocabulary_job
from .model_settings import get_model_settings

router = APIRouter(prefix="/api/vocabulary", tags=["Vocabulary"])

_MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
_ALLOWED_EXTENSIONS = frozenset({".ttl", ".rdf", ".owl", ".xml", ".jsonld", ".json-ld", ".json"})


def _concept_summary(node: dict, scheme_uri: Optional[str] = None, parent_uri: Optional[str] = None) -> ConceptSummary:
    properties = node.get("properties", {})
    alt_labels = properties.get("alt_labels") or []
    if isinstance(alt_labels, str):
        alt_labels = [alt_labels]
    return ConceptSummary(
        uri=node.get("id", ""),
        pref_label=properties.get("pref_label") or properties.get("content", node.get("content", node.get("id", ""))),
        alt_labels=list(alt_labels),
        description=properties.get("description"),
        notation=properties.get("notation"),
        scheme_uri=scheme_uri,
        parent_uri=parent_uri,
    )


def _collect_scheme_members(edges: List[dict], scheme_uri: str) -> set[str]:
    members: set[str] = set()
    for edge in edges:
        source = edge.get("source")
        target = edge.get("target")
        edge_type = edge.get("type")
        if target == scheme_uri and edge_type in {"skos:inScheme", "skos:topConceptOf"}:
            members.add(source)
        elif source == scheme_uri and edge_type == "skos:hasTopConcept":
            members.add(target)
    return members


def _collect_parent_map(member_ids: set[str], edges: List[dict]) -> Dict[str, str]:
    parent_by_child: Dict[str, str] = {}
    for edge in edges:
        source = edge.get("source")
        target = edge.get("target")
        edge_type = edge.get("type")
        if source not in member_ids or target not in member_ids:
            continue
        if edge_type == "skos:broader":
            parent_by_child.setdefault(source, target)
        elif edge_type == "skos:narrower":
            parent_by_child.setdefault(target, source)
    return parent_by_child


def _build_hierarchy(concepts: Dict[str, ConceptSummary], parent_by_child: Dict[str, str]) -> List[ConceptNode]:
    children_by_parent: Dict[str, List[str]] = defaultdict(list)
    for child_uri, parent_uri in parent_by_child.items():
        if child_uri != parent_uri:
            children_by_parent[parent_uri].append(child_uri)

    def attach(uri: str, trail: set[str]) -> ConceptNode:
        concept = concepts[uri]
        child_nodes = [
            attach(child_uri, trail | {uri})
            for child_uri in sorted(children_by_parent.get(uri, []))
            if child_uri not in trail
        ]
        return ConceptNode(
            uri=concept.uri,
            pref_label=concept.pref_label,
            alt_labels=concept.alt_labels,
            description=concept.description,
            notation=concept.notation,
            scheme_uri=concept.scheme_uri,
            parent_uri=concept.parent_uri,
            children=child_nodes or None,
        )

    root_ids = [uri for uri in sorted(concepts.keys()) if uri not in parent_by_child]
    if not root_ids:
        root_ids = sorted(concepts.keys())
    return [attach(uri, {uri}) for uri in root_ids]


@router.get("/schemes", response_model=List[VocabularyScheme])
async def list_schemes(
    session: GraphSession = Depends(get_session),
):
    nodes, _ = await asyncio.to_thread(
        session.get_nodes,
        node_type="skos:ConceptScheme",
        skip=0,
        limit=999_999,
    )
    return [
        VocabularyScheme(
            uri=node.get("id", ""),
            label=node.get("properties", {}).get("content", node.get("content", node.get("id", ""))),
            description=node.get("properties", {}).get("description"),
        )
        for node in nodes
    ]


@router.get("/concepts", response_model=List[ConceptSummary])
async def list_concepts(
    scheme: str = Query(..., description="ConceptScheme URI"),
    search: Optional[str] = Query(None, description="Filter concepts by label or metadata"),
    session: GraphSession = Depends(get_session),
):
    nodes, _ = await asyncio.to_thread(
        session.get_nodes,
        node_type="skos:Concept",
        search=search,
        skip=0,
        limit=999_999,
    )
    edges, _ = await asyncio.to_thread(session.get_edges, skip=0, limit=999_999)

    member_ids = _collect_scheme_members(edges, scheme)
    parent_by_child = _collect_parent_map(member_ids, edges)

    concepts = []
    for node in nodes:
        node_id = node.get("id")
        if node_id not in member_ids:
            continue
        concepts.append(_concept_summary(node, scheme_uri=scheme, parent_uri=parent_by_child.get(node_id)))

    return sorted(concepts, key=lambda concept: (concept.pref_label.lower(), concept.uri))


@router.get("/hierarchy", response_model=List[ConceptNode])
async def get_hierarchy(
    scheme: str = Query(..., description="ConceptScheme URI"),
    session: GraphSession = Depends(get_session),
):
    nodes, _ = await asyncio.to_thread(
        session.get_nodes,
        node_type="skos:Concept",
        skip=0,
        limit=999_999,
    )
    edges, _ = await asyncio.to_thread(session.get_edges, skip=0, limit=999_999)

    member_ids = _collect_scheme_members(edges, scheme)
    parent_by_child = _collect_parent_map(member_ids, edges)

    concepts: Dict[str, ConceptSummary] = {}
    for node in nodes:
        node_id = node.get("id")
        if node_id not in member_ids:
            continue
        concepts[node_id] = _concept_summary(
            node,
            scheme_uri=scheme,
            parent_uri=parent_by_child.get(node_id),
        )

    return _build_hierarchy(concepts, parent_by_child)


def _pin_graph(request: Request, graph_id: str | None):
    library = getattr(request.app.state, "graph_library", None)
    if library is not None:
        return library.pin_active(graph_id)
    if graph_id is not None:
        raise GraphLibraryError(409, "graph_changed")
    return nullcontext()  # A standalone session has no graph switcher.


@router.post("/generate", response_model=VocabularyJobView, status_code=202)
async def preview_vocabulary(
    request: Request,
    body: VocabularyPrompt,
    models: ModelSettingsStore = Depends(get_model_settings),
    session: GraphSession = Depends(get_session),
):
    settings = models.resolved("llm")
    if not settings["model"] or not settings["base_url"]:
        raise HTTPException(status_code=409, detail="llm_not_configured")
    if body.mode != "graph" and len(body.topic.encode("utf-8")) + 512 > int(settings["context_length"]):
        raise HTTPException(status_code=422, detail="topic_too_long")

    def prepare():
        if body.mode == "text":
            return None, None
        with _pin_graph(request, body.graph_id) as active:
            terms = collect_graph_terms(session)
            graph_id = active["id"] if active else None
        focus = "" if body.mode == "graph" else body.topic
        if not terms.candidates(focus):
            raise VocabularyInputError("graph_empty")
        return terms, graph_id

    try:
        terms, graph_id = await asyncio.to_thread(prepare)
    except GraphLibraryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except VocabularyInputError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return start_vocabulary_job(settings, body, terms, graph_id)


@router.get("/jobs/{job_id}", response_model=VocabularyJobView)
async def read_vocabulary_job(job_id: str):
    try:
        return get_vocabulary_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="vocabulary_job_not_found") from exc


@router.post("/jobs/{job_id}/resume", response_model=VocabularyJobView)
async def resume_vocabulary(job_id: str, models: ModelSettingsStore = Depends(get_model_settings)):
    settings = models.resolved("llm")
    if not settings["model"] or not settings["base_url"]:
        raise HTTPException(status_code=409, detail="llm_not_configured")
    try:
        return resume_vocabulary_job(job_id, settings)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="vocabulary_job_not_found") from exc


@router.post("/import", response_model=VocabularyImportResponse)
async def import_vocabulary(
    request: Request,
    file: Optional[UploadFile] = File(None),
    text: Optional[str] = Form(None),
    format: Optional[str] = Form(None),
    graph_id: Optional[str] = Form(None),
    session: GraphSession = Depends(get_session),
):
    if file is None and not text:
        raise HTTPException(status_code=422, detail="Provide either a vocabulary file or raw RDF text.")

    filename = file.filename if file else None
    if file is not None:
        if filename:
            import os as _os
            ext = _os.path.splitext(filename.lower())[1]
            if ext not in _ALLOWED_EXTENSIONS:
                raise HTTPException(
                    status_code=422,
                    detail=f"Unsupported file type '{ext}'. Allowed: {sorted(_ALLOWED_EXTENSIONS)}",
                )
        content = await file.read()
        if len(content) > _MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Upload exceeds the {_MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.",
            )
    else:
        encoded = text.encode("utf-8")
        if len(encoded) > _MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Text payload exceeds the {_MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.",
            )
        content = encoded

    parse_format = (format or "").strip().lower() or None
    if parse_format is None:
        if filename:
            lower_name = filename.lower()
            if lower_name.endswith((".rdf", ".owl", ".xml")):
                parse_format = "xml"
            elif lower_name.endswith((".jsonld", ".json-ld", ".json")):
                parse_format = "json-ld"
            else:
                parse_format = "turtle"
        else:
            parse_format = "turtle"

    try:
        nodes, edges = await asyncio.to_thread(parse_skos_file, content, parse_format)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    def write() -> tuple[int, int]:
        with _pin_graph(request, graph_id):
            return session.add_nodes_and_edges(nodes, edges)

    try:
        nodes_added, edges_added = await asyncio.to_thread(write)
    except GraphLibraryError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return VocabularyImportResponse(
        status="success",
        filename=filename,
        nodes_added=nodes_added,
        edges_added=edges_added,
        format=parse_format,
    )


_MAX_LABEL = 300
_MAX_TEXT = 4000
_MAX_NOTATION = 120
_MAX_ALT_LABELS = 40


class VocabularyEditError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def _clean_text(value: str) -> str:
    return " ".join(value.split())


def _prepare_fields(body: ConceptWrite) -> tuple[str, str, list[str], str, str, Optional[str]]:
    scheme = body.scheme_uri.strip()
    if not scheme:
        raise VocabularyEditError(404, "scheme_not_found")
    label = _clean_text(body.pref_label)
    if not label:
        raise VocabularyEditError(422, "label_required")
    if len(label) > _MAX_LABEL:
        raise VocabularyEditError(422, "label_too_long")
    description = _clean_text(body.description)
    if len(description) > _MAX_TEXT:
        raise VocabularyEditError(422, "description_too_long")
    notation = _clean_text(body.notation)
    if len(notation) > _MAX_NOTATION:
        raise VocabularyEditError(422, "notation_too_long")
    alt_labels: list[str] = []
    for item in body.alt_labels:
        text = _clean_text(item)
        if len(text) > _MAX_LABEL:
            raise VocabularyEditError(422, "label_too_long")
        if text and text not in alt_labels:
            alt_labels.append(text)
    if len(alt_labels) > _MAX_ALT_LABELS:
        raise VocabularyEditError(422, "too_many_alt_labels")
    parent = _clean_text(body.parent_uri or "") or None
    return scheme, label, alt_labels, description, notation, parent


def _scheme_concepts(session: GraphSession, scheme_uri: str) -> tuple[Dict[str, dict], Dict[str, str]]:
    scheme = session.get_node(scheme_uri)
    if scheme is None or scheme.get("type") != "skos:ConceptScheme":
        raise VocabularyEditError(404, "scheme_not_found")
    nodes, _ = session.get_nodes(node_type="skos:Concept", skip=0, limit=999_999)
    edges, _ = session.get_edges(skip=0, limit=999_999)
    member_ids = _collect_scheme_members(edges, scheme_uri)
    parent_by_child = _collect_parent_map(member_ids, edges)
    concepts = {node.get("id"): node for node in nodes if node.get("id") in member_ids}
    return concepts, parent_by_child


def _descendants(uri: str, parent_by_child: Dict[str, str]) -> set[str]:
    children: Dict[str, List[str]] = defaultdict(list)
    for child, parent in parent_by_child.items():
        children[parent].append(child)
    found: set[str] = set()
    stack = list(children.get(uri, []))
    while stack:
        current = stack.pop()
        if current in found:
            continue
        found.add(current)
        stack.extend(children.get(current, []))
    return found


def _require_parent(
    uri: str,
    parent: Optional[str],
    concepts: Dict[str, dict],
    parent_by_child: Dict[str, str],
) -> None:
    if parent is None:
        return
    if parent == uri or parent not in concepts or parent in _descendants(uri, parent_by_child):
        raise VocabularyEditError(422, "invalid_parent")


def _clear_parent_links(session: GraphSession, uri: str) -> None:
    session.remove_edges(source_id=uri, edge_types={"skos:broader"})
    session.remove_edges(target_id=uri, edge_types={"skos:narrower"})
    session.remove_edges(source_id=uri, edge_types={"skos:topConceptOf"})
    session.remove_edges(target_id=uri, edge_types={"skos:hasTopConcept"})


def _attach_parent(session: GraphSession, uri: str, scheme_uri: str, parent: Optional[str]) -> None:
    try:
        if parent:
            session.add_edge(uri, parent, edge_type="skos:broader")
            return
        session.add_edge(uri, scheme_uri, edge_type="skos:topConceptOf")
        session.add_edge(scheme_uri, uri, edge_type="skos:hasTopConcept")
    except ValueError as exc:
        raise VocabularyEditError(422, "invalid_parent") from exc


def _write_fields(
    session: GraphSession,
    uri: str,
    label: str,
    alt_labels: list[str],
    description: str,
    notation: str,
) -> None:
    session.set_node_property(uri, "content", label)
    session.set_node_property(uri, "pref_label", label)
    session.set_node_property(uri, "alt_labels", alt_labels)
    session.set_node_property(uri, "description", description or None)
    session.set_node_property(uri, "notation", notation or None)


def _summary_for(session: GraphSession, uri: str, scheme_uri: str, parent: Optional[str]) -> ConceptSummary:
    node = session.get_node(uri)
    if node is None:
        raise VocabularyEditError(404, "concept_not_found")
    return _concept_summary(node, scheme_uri=scheme_uri, parent_uri=parent)


def _require_member(uri: str, concepts: Dict[str, dict]) -> None:
    node = concepts.get(uri)
    if node is None:
        raise VocabularyEditError(422, "concept_not_in_scheme")
    if node.get("type") != "skos:Concept":
        raise VocabularyEditError(422, "not_a_concept")


def _apply_concept_update(session: GraphSession, body: ConceptUpdate) -> ConceptSummary:
    scheme, label, alt_labels, description, notation, parent = _prepare_fields(body)
    uri = body.uri.strip()
    existing = session.get_node(uri)
    if existing is None:
        raise VocabularyEditError(404, "concept_not_found")
    if existing.get("type") != "skos:Concept":
        raise VocabularyEditError(422, "not_a_concept")
    concepts, parent_by_child = _scheme_concepts(session, scheme)
    _require_member(uri, concepts)
    _require_parent(uri, parent, concepts, parent_by_child)
    _write_fields(session, uri, label, alt_labels, description, notation)
    if parent_by_child.get(uri) != parent:
        _clear_parent_links(session, uri)
        _attach_parent(session, uri, scheme, parent)
    return _summary_for(session, uri, scheme, parent)


def _apply_concept_create(session: GraphSession, body: ConceptWrite) -> ConceptSummary:
    scheme, label, alt_labels, description, notation, parent = _prepare_fields(body)
    concepts, parent_by_child = _scheme_concepts(session, scheme)
    _require_parent("", parent, concepts, parent_by_child)
    uri = f"{scheme}#{uuid4().hex[:12]}"
    while session.get_node(uri) is not None:
        uri = f"{scheme}#{uuid4().hex[:12]}"
    properties: dict = {"pref_label": label, "alt_labels": alt_labels}
    if description:
        properties["description"] = description
    if notation:
        properties["notation"] = notation
    session.add_node(uri, "skos:Concept", content=label, **properties)
    session.add_edge(uri, scheme, edge_type="skos:inScheme")
    _attach_parent(session, uri, scheme, parent)
    return _summary_for(session, uri, scheme, parent)


def _apply_concept_delete(session: GraphSession, uri: str, scheme: str) -> None:
    uri = uri.strip()
    scheme = scheme.strip()
    existing = session.get_node(uri)
    if existing is None:
        raise VocabularyEditError(404, "concept_not_found")
    if existing.get("type") != "skos:Concept":
        raise VocabularyEditError(422, "not_a_concept")
    concepts, parent_by_child = _scheme_concepts(session, scheme)
    _require_member(uri, concepts)
    grandparent = parent_by_child.get(uri)
    children = [child for child, parent in parent_by_child.items() if parent == uri]
    for child in children:
        _clear_parent_links(session, child)
        _attach_parent(session, child, scheme, grandparent)
    if session.delete_node(uri) is None:
        raise VocabularyEditError(404, "concept_not_found")


def _edit(action):
    try:
        return action()
    except VocabularyEditError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.patch("/concepts", response_model=ConceptSummary)
async def update_concept(
    body: ConceptUpdate,
    session: GraphSession = Depends(get_session),
):
    return await asyncio.to_thread(_edit, lambda: _apply_concept_update(session, body))


@router.post("/concepts", response_model=ConceptSummary, status_code=201)
async def create_concept(
    body: ConceptWrite,
    session: GraphSession = Depends(get_session),
):
    return await asyncio.to_thread(_edit, lambda: _apply_concept_create(session, body))


@router.delete("/concepts", status_code=204)
async def delete_concept(
    uri: str = Query(..., description="Concept URI"),
    scheme: str = Query(..., description="ConceptScheme URI"),
    session: GraphSession = Depends(get_session),
):
    await asyncio.to_thread(_edit, lambda: _apply_concept_delete(session, uri, scheme))
