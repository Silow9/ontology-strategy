"""Turn a natural-language reasoning request into facts and IF/THEN rules via the configured LLM."""

from __future__ import annotations

import json
import re
from typing import Any

from .model_settings import DEFAULT_CONTEXT_LENGTH, chat, llm_call_extras
from . import vocabulary_diagnostics

SYSTEM_PROMPT = """You convert a user's natural-language description into input for a forward-chaining rule engine.

Reply with a single JSON object and nothing else:
{"facts": ["..."], "rules": ["..."], "answer": "...", "reason": "...", "options": [{"label": "...", "detail": "...", "assumption": "..."}]}

answer is a short verdict in the same language as the user.
reason is one or two sentences in that same language and must cite the facts behind the verdict.
options lists up to 3 next decisions the user could take. label is a short choice in the user's language. detail is one sentence. assumption is one fact in the fact syntax that becomes true if the user picks it, or "" when the choice adds no fact. Prefer assumptions that use the ontology predicates. Return an empty options array when there is no useful next decision.

Fact syntax:
- predicate(subject, object), one fact per array item. Unary facts predicate(subject) are allowed.
- Predicates are lower_snake_case English verbs or relations, e.g. inhibits, causes, treats, located_in.
- Arguments are entity names exactly as the user wrote them. Keep the user's language for entity names; do not translate them.
- Arguments must not contain commas or parentheses. Do not quote them.

Rule syntax:
- IF condition AND condition ... THEN conclusion
- Every condition and the conclusion use the fact syntax above.
- Variables start with ? and are lowercase, e.g. ?x, ?drug. Use variables to generalise; use concrete names only when the user is talking about specific entities.
- Every variable in the conclusion must appear in at least one condition.
- Prefer binary conclusions predicate(?a, ?b), because binary conclusions become edges in the knowledge graph.

Content rules:
- Extract only facts the user stated, that the existing graph facts provide, that a node detail states, or that "Queried node data" shows. Do not invent facts.
- Lines under "Node details" name the entities in the graph facts and may include quantities. Turn one into a fact only when the question needs it; do not copy a detail line as a fact.
- Lines under "Queried node data" are live query results from node-bound databases or Cube views. Treat them as authoritative facts for the referenced nodes, summarize or compute values from them when the question needs them, and note if a table was truncated to fit context limits.
- Write rules that capture the inference the user is asking for. If the user only states facts and asks a question, write the rule that would answer it.
- Reuse the same predicate name for the same relation in facts and rules so the rules can match.
- If the request contains nothing to reason about, return {"facts": [], "rules": []}.
- Keep it short: at most 8 facts and 3 rules. A quantity is one fact, such as count(batch, 12). Never expand a count into one fact per item.
- The engine only checks whether each condition exactly matches a listed fact. It cannot multiply, compare numbers, or compute a new value.
- When the question needs arithmetic or a numeric comparison, calculate it yourself and add that result as a fact. Then write one rule whose conditions are copied from those facts and whose conclusion states the answer. Two quantity facts in one rule are not a comparison.
- If an ontology vocabulary is provided, use its predicate names exactly instead of inventing a new name for the same relation.
- When earlier rounds are provided, continue from the last chosen decision. Do not repeat an earlier verdict as the new answer unless the new facts change it."""

_MAX_TOKENS = 2000
_TIMEOUT = 90.0


class NaturalReasoningError(RuntimeError):
    """The LLM reply could not be turned into facts and rules."""


_MAX_PROMPT_CHARS = 24000
_EARLIER_CHARS = 4000
_NODE_DATA_CHARS = 4000
_ONTOLOGY_CHARS = 6000
# 32768 tokens matched the original 24000-character prompt. Larger windows scale from that.
_PROMPT_REFERENCE_TOKENS = 32768


def prompt_char_budget(context_length: object = None) -> int:
    """User-message character budget for a model context window, in tokens."""
    try:
        length = int(context_length)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        length = DEFAULT_CONTEXT_LENGTH
    if isinstance(context_length, bool) or length <= 0:
        length = DEFAULT_CONTEXT_LENGTH
    return max(2000, int(_MAX_PROMPT_CHARS * length / _PROMPT_REFERENCE_TOKENS))


def node_data_char_budget(context_length: object = None) -> int:
    total = prompt_char_budget(context_length)
    return max(800, int(_NODE_DATA_CHARS * total / _MAX_PROMPT_CHARS))


def _scaled_cap(base: int, max_chars: int) -> int:
    return max(1, int(base * max_chars / _MAX_PROMPT_CHARS))


def _clip_lines(header: str, lines: list[str], budget: int) -> str:
    if not lines or budget <= len(header) + 16:
        return ""
    kept: list[str] = []
    used = len(header)
    for line in lines:
        if used + 1 + len(line) > budget:
            break
        kept.append(line)
        used += 1 + len(line)
    if not kept:
        return ""
    omitted = len(lines) - len(kept)
    suffix = f"\n... ({omitted} more omitted for context limit)" if omitted else ""
    return f"{header}\n" + "\n".join(kept) + suffix


def build_prompt(
    text: str,
    graph_facts: list[str],
    node_notes: list[str] | None = None,
    ontology_notes: str | None = None,
    earlier_rounds: str | None = None,
    node_data_notes: str | None = None,
    max_chars: int = _MAX_PROMPT_CHARS,
) -> str:
    question_block = f"User request:\n{text.strip()}"
    parts = [question_block]
    fixed_len = len(question_block)

    if earlier_rounds:
        clipped_earlier = earlier_rounds[:_scaled_cap(_EARLIER_CHARS, max_chars)]
        parts.append(clipped_earlier)
        fixed_len += 2 + len(clipped_earlier)

    data_block = node_data_notes[:_scaled_cap(_NODE_DATA_CHARS, max_chars)] if node_data_notes else ""
    ontology_block = ontology_notes[:_scaled_cap(_ONTOLOGY_CHARS, max_chars)] if ontology_notes else ""
    if data_block:
        fixed_len += 2 + len(data_block)
    if ontology_block:
        fixed_len += 2 + len(ontology_block)

    remaining = max(0, max_chars - fixed_len)
    facts_budget = int(remaining * 0.65) if node_notes else remaining
    notes_budget = max(0, remaining - facts_budget)

    if graph_facts:
        block = _clip_lines("Existing graph facts you may use:", graph_facts, facts_budget)
        if block:
            parts.append(block)
            notes_budget += max(0, facts_budget - len(block))
    if node_notes:
        block = _clip_lines("Node details for those facts:", node_notes, notes_budget)
        if block:
            parts.append(block)
    if data_block:
        parts.append(data_block)
    if ontology_block:
        parts.append(ontology_block)
    return "\n\n".join(parts)


def format_earlier_rounds(turns: list[dict[str, Any]], assumption: str = "") -> str:
    blocks: list[str] = []
    for index, turn in enumerate(turns, start=1):
        question = _plain_text(turn.get("question"))
        if not question:
            continue
        lines = [f"Round {index}", f"Question: {question}"]
        answer = _plain_text(turn.get("answer"))
        if answer:
            lines.append(f"Conclusion: {answer}")
        chosen = _plain_text(turn.get("chosen_option"))
        if chosen:
            lines.append(f"Chosen decision: {chosen}")
        inferred = _string_list(turn.get("inferred_facts"))
        if inferred:
            lines.append("Inferred facts:\n" + "\n".join(inferred[:20]))
        blocks.append("\n".join(lines))
    if assumption:
        blocks.append(f"The selected decision adds this fact: {assumption}")
    if not blocks:
        return ""
    return (
        "Earlier rounds. Continue from the last chosen decision.\n\n"
        + "\n\n".join(blocks)
    )


def _options(value: Any) -> list[dict[str, str]]:
    if not isinstance(value, list):
        return []
    options: list[dict[str, str]] = []
    for item in value:
        if len(options) >= 3:
            break
        if isinstance(item, str):
            label = _plain_text(item)
            detail = ""
            assumption = ""
        elif isinstance(item, dict):
            label = _plain_text(item.get("label") or item.get("title"))
            detail = _plain_text(item.get("detail") or item.get("description"))
            assumption = _plain_text(item.get("assumption"))
        else:
            continue
        if not label:
            continue
        if assumption and not re.match(r"^[A-Za-z_][\w:-]*\([^()\n]*\)$", assumption):
            assumption = ""
        options.append({"label": label[:80], "detail": detail[:240], "assumption": assumption[:240]})
    return options


def _extract_json(reply: str) -> dict[str, Any]:
    cleaned = re.sub(r"<think>.*?</think>", "", reply, flags=re.DOTALL | re.IGNORECASE)
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned.strip(), flags=re.IGNORECASE)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        vocabulary_diagnostics.note(reason="missing_closing_brace" if start >= 0 else "no_json_object")
        shown = reply.strip()[:200] or "模型没有返回正文，思考过程占满了输出长度"
        raise NaturalReasoningError(f"LLM reply is not JSON: {shown}")
    try:
        data = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise NaturalReasoningError(f"LLM reply is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise NaturalReasoningError("LLM reply must be a JSON object.")
    return data


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [" ".join(str(item).split()) for item in value if str(item).strip()]


def _plain_text(value: Any) -> str:
    return " ".join(str(value or "").split())


_TITLE_PROMPT = """Write a short session title for the user's question.
Use the same language as the question.
Return only the title, at most 16 Chinese characters or 8 English words.
Do not add quotes or a trailing period."""


def clean_session_title(reply: str) -> str:
    cleaned = re.sub(r"<think>.*?</think>", "", reply, flags=re.DOTALL | re.IGNORECASE)
    lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
    title = (lines[0] if lines else "").strip("\"'“”‘’").rstrip("。.!！")
    return " ".join(title.split())[:24]


def _chat_attempt(
    settings: dict[str, Any],
    prompt: str,
    *,
    max_tokens: int,
    system: str,
    timeout: float,
    json_object: bool,
) -> str:
    last_error: Exception | None = None
    for extra in llm_call_extras(settings.get("thinking_mode"), json_object=json_object):
        try:
            return chat(settings, prompt, max_tokens=max_tokens, system=system, extra=extra, timeout=timeout)
        except RuntimeError as exc:
            last_error = exc
            if "HTTP 400" in str(exc):
                continue
            raise
    raise NaturalReasoningError(str(last_error) if last_error else "LLM request failed")


def chat_json(
    settings: dict[str, Any], prompt: str, *, system: str, max_tokens: int
) -> dict[str, Any]:
    """Request structured output with the configured model's compatibility fallbacks."""
    reply = _chat_attempt(
        settings, prompt, max_tokens=max_tokens, system=system, timeout=_TIMEOUT, json_object=True
    )
    vocabulary_diagnostics.note(stage="json", reply_chars=len(reply))
    return _extract_json(reply)


def summarize_session_title(settings: dict[str, str], text: str) -> str:
    reply = _chat_attempt(
        settings,
        text.strip()[:2000],
        max_tokens=64,
        system=_TITLE_PROMPT,
        timeout=30,
        json_object=False,
    )
    title = clean_session_title(reply)
    if not title:
        raise NaturalReasoningError("LLM returned an empty session title.")
    return title


def generate_facts_and_rules(
    settings: dict[str, str],
    text: str,
    graph_facts: list[str] | None = None,
    node_notes: list[str] | None = None,
    ontology_notes: str | None = None,
    earlier_rounds: str | None = None,
    node_data_notes: str | None = None,
) -> tuple[list[str], list[str], str, str, list[dict[str, str]]]:
    prompt = build_prompt(
        text,
        graph_facts or [],
        node_notes,
        ontology_notes,
        earlier_rounds,
        node_data_notes,
        max_chars=prompt_char_budget(settings.get("context_length")),
    )
    data = chat_json(settings, prompt, system=SYSTEM_PROMPT, max_tokens=_MAX_TOKENS)
    return (
        _string_list(data.get("facts")),
        _string_list(data.get("rules")),
        _plain_text(data.get("answer")),
        _plain_text(data.get("reason")),
        _options(data.get("options")),
    )
