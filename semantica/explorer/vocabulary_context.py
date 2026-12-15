"""Build a bounded term inventory from the active graph, not its document bodies."""

import json
from dataclasses import dataclass, field
from itertools import islice, zip_longest
from typing import Any

from .session import GraphSession

_LABEL_KEYS = ("pref_label", "skos:prefLabel", "rdfs:label", "label", "name", "content")
_METADATA = {
    *(key.casefold() for key in _LABEL_KEYS),
    "id", "type", "uri", "scheme_uri", "text", "description", "alt_labels", "skos:altlabel",
    "source", "created_at", "updated_at", "valid_from", "valid_until", "x", "y", "z",
    "embedding", "embeddings", "vector", "vectors", "markdown",
    "document_id", "source_document", "source_documents", "entity_type", "confidence",
}
_GENERIC = {"entity", "node", "thing", "related_to", "instance_of", "subclassof", "mentions"}


def _term(value: Any) -> str:
    if not isinstance(value, str) or len(value) > 512:
        return ""
    text = " ".join(value.split())
    if text.startswith(("http://", "https://")):
        text = text.rstrip("/").rsplit("/", 1)[-1].rsplit("#", 1)[-1]
    return text if len(text) <= 120 else ""


def _kind(value: str) -> str:
    return _term(value).split(":")[-1]


def _label(props: dict) -> str:
    return next((label for key in _LABEL_KEYS if (label := _term(props.get(key)))), "")


@dataclass
class GraphTerms:
    groups: dict[str, set[str]] = field(default_factory=lambda: {
        "types": set(), "ontology": set(), "properties": set(), "relations": set(), "labels": set(),
    })
    existing: set[str] = field(default_factory=set)
    links: set[tuple[str, str, str]] = field(default_factory=set)

    def candidates(self, focus: str) -> dict[str, tuple[str, str]]:
        """Interleave categories so a long list of instances cannot crowd out schema."""
        focus = focus.casefold()
        blocked = {label.casefold() for label in self.existing}
        groups = []
        for category, labels in self.groups.items():
            ranked = sorted(
                (label for label in labels if label and label.casefold() not in blocked),
                key=lambda label: (label.casefold() not in focus, label),
            )
            groups.append([(category, label) for label in ranked])
        candidates = {}
        for row in zip_longest(*groups):
            for item in row:
                if item is not None:
                    candidates.setdefault(item[1].casefold(), item)
        return candidates

    def prompt(
        self, pending: dict[str, tuple[str, str]], byte_limit: int, batch_size: int,
    ) -> tuple[str, set[str]]:
        """Spend the batch budget on new terms first, then related context."""
        lines = []
        allowed = set()

        def append(item: tuple) -> bool:
            nonlocal byte_limit
            line = json.dumps(item, ensure_ascii=False)
            size = len(line.encode("utf-8")) + 1
            if size > byte_limit:
                return False
            lines.append(line)
            byte_limit -= size
            return True

        for key, item in pending.items():
            if append(item):
                allowed.add(key)
                if len(allowed) == batch_size:
                    break
        for label in sorted(self.existing)[:80]:
            append(("existing", label))
        for link in sorted(self.links):
            if link[0].casefold() in allowed or link[2].casefold() in allowed:
                append(("link", link))
        return "\n".join(lines), allowed


def collect_graph_terms(session: GraphSession) -> GraphTerms:
    terms = GraphTerms()
    # Always check existing SKOS terms, even outside the business node sample.
    for kind in ("skos:Concept", "http://www.w3.org/2004/02/skos/core#Concept"):
        for node in session.iter_nodes(node_type=kind):
            props = node["properties"]
            aliases = props.get("alt_labels") or props.get("skos:altLabel") or []
            if isinstance(aliases, str):
                aliases = [aliases]
            terms.existing.add(_label(props))
            if isinstance(aliases, list):
                terms.existing.update(_term(value) for value in aliases)
    terms.existing.discard("")

    names = {}
    for node in islice(session.iter_nodes(), 5000):
        kind = _kind(node["type"])
        if kind in {"Concept", "ConceptScheme", "Ontology", "document", "chunk"}:
            continue
        props = node["properties"]
        label = _label(props)
        schema = kind == "Class" or kind.endswith("Property")
        if schema and not label:
            label = _term(node["id"])
        if label:
            names[node["id"]] = label
            terms.groups["ontology" if schema else "labels"].add(label)
        if not schema:
            if kind.casefold() not in _GENERIC:
                terms.groups["types"].add(kind)
            for key in props:
                if isinstance(key, str) and not key.startswith("_") and key.casefold() not in _METADATA:
                    terms.groups["properties"].add(_term(key))

    # Read predicate names and a sample of links only; do not send property values.
    for edge in session.graph.edges[:10000]:
        predicate = _kind(edge.edge_type)
        if not predicate or edge.edge_type.startswith(("skos:", "http://www.w3.org/2004/02/skos/core#")):
            continue
        if predicate.casefold() not in _GENERIC and predicate not in {"domain", "range", "type"}:
            terms.groups["relations"].add(predicate)
        source, target = names.get(edge.source_id), names.get(edge.target_id)
        if source and target and (predicate in {"subClassOf", "domain", "range"} or len(terms.links) < 50):
            terms.links.add((source, predicate, target))
    return terms
