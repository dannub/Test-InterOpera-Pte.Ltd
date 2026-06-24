"""Rule Library — pattern matching and knowledge accumulation (not model training)."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from src.extraction.schema import compute_evaluation_status

ROOT = Path(__file__).resolve().parent.parent.parent.parent
LIBRARY_PATH = ROOT / "data" / "knowledge" / "rule_library.json"
APPROVED_PATH = ROOT / "data" / "knowledge" / "approved_rules.json"
GRAPH_PATH = ROOT / "data" / "knowledge" / "knowledge_graph.json"

_FILL_FIELDS = (
    "rule_category",
    "metric_type",
    "required_fields",
    "calculation_method",
)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().strip())


def _rule_text(rule: dict[str, Any]) -> str:
    parts = [
        rule.get("rule_name") or "",
        rule.get("description") or "",
        rule.get("source_paragraph") or "",
    ]
    return _normalize(" ".join(parts))


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def load_rule_library(path: Path | None = None) -> dict[str, Any]:
    data = _read_json(path or LIBRARY_PATH)
    return data.get("rule_types", {})


def load_approved_rules(path: Path | None = None) -> list[dict[str, Any]]:
    return list(_read_json(path or APPROVED_PATH).get("rules", []))


def get_evaluation_rules(
    *,
    source_document: str | None = None,
    path: Path | None = None,
) -> list[dict[str, Any]]:
    """Return deduplicated approved rules for holdings evaluation."""
    rules = load_approved_rules(path)
    if source_document:
        doc = source_document.strip().lower()
        rules = [r for r in rules if (r.get("source_document") or "").lower() == doc]

    deduped: dict[tuple[Any, ...], dict[str, Any]] = {}
    for rule in sorted(rules, key=lambda r: r.get("approved_at") or "", reverse=True):
        key = (
            rule.get("rule_type"),
            rule.get("rule_name"),
            rule.get("minimum_value"),
            rule.get("maximum_value"),
            rule.get("target_value"),
        )
        deduped.setdefault(key, rule)
    return list(deduped.values())


def list_approved_source_documents(path: Path | None = None) -> list[dict[str, Any]]:
    """List source documents in the approved rule library with rule counts."""
    counts: dict[str, int] = {}
    for rule in load_approved_rules(path):
        doc = (rule.get("source_document") or "").strip()
        if not doc:
            continue
        counts[doc] = counts.get(doc, 0) + 1
    return [
        {"document": doc, "rule_count": count}
        for doc, count in sorted(counts.items(), key=lambda x: x[0].lower())
    ]


def load_knowledge_graph(path: Path | None = None) -> dict[str, Any]:
    data = _read_json(path or GRAPH_PATH)
    return {"nodes": data.get("nodes", []), "edges": data.get("edges", [])}


def _pattern_score(text: str, patterns: list[str]) -> float:
    score = 0.0
    for pat in patterns:
        pat_norm = _normalize(pat)
        if pat_norm in text:
            score += 1.0 + min(len(pat_norm) / 40, 0.5)
    return score


def _example_score(text: str, examples: list[str]) -> float:
    best = 0.0
    for ex in examples:
        ex_norm = _normalize(ex)
        if not ex_norm:
            continue
        if ex_norm in text or text in ex_norm:
            return 3.0
        ratio = SequenceMatcher(None, ex_norm, text).ratio()
        if ratio >= 0.55:
            best = max(best, ratio * 2.0)
    return best


def _historical_score(text: str, approved: list[dict[str, Any]], rule_type: str) -> float:
    best = 0.0
    for rec in approved:
        if rec.get("rule_type") != rule_type:
            continue
        hist = _normalize(
            " ".join(
                filter(
                    None,
                    [
                        rec.get("source_paragraph"),
                        rec.get("rule_name"),
                        rec.get("description"),
                    ],
                )
            )
        )
        if not hist:
            continue
        if hist in text or text in hist:
            return 2.5
        ratio = SequenceMatcher(None, hist, text).ratio()
        if ratio >= 0.6:
            best = max(best, ratio * 1.5)
    return best


def match_rule_type(
    rule: dict[str, Any],
    library: dict[str, Any] | None = None,
    approved: list[dict[str, Any]] | None = None,
) -> tuple[str | None, float]:
    """Match candidate rule text against the rule library + historical approved rules."""
    library = library if library is not None else load_rule_library()
    approved = approved if approved is not None else load_approved_rules()
    text = _rule_text(rule)
    if not text:
        return None, 0.0

    best_type: str | None = None
    best_score = 0.0

    for rule_type, spec in library.items():
        score = _pattern_score(text, spec.get("known_patterns", []))
        score += _example_score(text, spec.get("examples", []))
        score += _historical_score(text, approved, rule_type)
        if score > best_score:
            best_score = score
            best_type = rule_type

    if best_type is None or best_score < 1.0:
        return None, 0.0

    confidence = min(0.97, 0.5 + best_score * 0.07)
    return best_type, round(confidence, 2)


def enrich_from_library(
    rule: dict[str, Any],
    library: dict[str, Any] | None = None,
    approved: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Classify candidate rule via rule library — never overwrite extracted numbers."""
    library = library if library is not None else load_rule_library()
    approved = approved if approved is not None else load_approved_rules()

    explicit_type = rule.get("rule_type")
    if explicit_type and explicit_type in library:
        rule_type, confidence = explicit_type, 0.95
    elif explicit_type and rule.get("parser_id") in ("pbgc_ips_parser", "unjspf_ips_parser"):
        rule_type, confidence = explicit_type, 0.95
    else:
        rule_type, confidence = match_rule_type(rule, library, approved)

    if not rule_type or rule_type not in library:
        return rule

    spec = library[rule_type]
    enriched = dict(rule)
    enriched["rule_type"] = rule_type
    enriched["library_confidence"] = confidence
    enriched["library_match"] = rule_type

    for field in _FILL_FIELDS:
        if enriched.get(field) is None and spec.get(field) is not None:
            enriched[field] = spec[field]

    method = enriched.get("extraction_method") or "unknown"
    if "+library" not in method and method not in ("library",):
        enriched["extraction_method"] = (
            f"{method}+library" if method != "unknown" else "library"
        )

    if enriched.get("confidence") is not None and confidence:
        enriched["confidence"] = round((float(enriched["confidence"]) + confidence) / 2, 2)

    enriched["evaluation_status"] = compute_evaluation_status(enriched)
    return enriched


def classify_rules_from_library(
    rules: list[dict[str, Any]],
    *,
    library_path: Path | None = None,
    approved_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Apply rule library matching to all candidate rules (instant, no LLM)."""
    library = load_rule_library(library_path)
    approved = load_approved_rules(approved_path)
    return [enrich_from_library(r, library, approved) for r in rules]


def add_library_example(
    text: str,
    rule_type: str,
    *,
    library_path: Path | None = None,
) -> None:
    """Add a validated example phrase to the rule library (knowledge accumulation)."""
    library_file = library_path or LIBRARY_PATH
    data = _read_json(library_file)
    rule_types = data.setdefault("rule_types", {})
    if rule_type not in rule_types:
        raise ValueError(f"Unknown rule_type: {rule_type}")

    examples: list[str] = rule_types[rule_type].setdefault("examples", [])
    norm = _normalize(text)
    if any(_normalize(ex) == norm for ex in examples):
        return
    examples.append(text.strip())
    _write_json(library_file, data)


def _ensure_graph_node(graph: dict[str, Any], node_id: str, **attrs: Any) -> None:
    nodes = graph.setdefault("nodes", [])
    if any(n.get("id") == node_id for n in nodes):
        return
    nodes.append({"id": node_id, **attrs})


def _ensure_graph_edge(graph: dict[str, Any], source: str, target: str, relation: str) -> None:
    edges = graph.setdefault("edges", [])
    key = (source, target, relation)
    if any((e.get("from"), e.get("to"), e.get("relation")) == key for e in edges):
        return
    edges.append({"from": source, "to": target, "relation": relation})


def _sync_knowledge_graph(
    rule_type: str,
    approved_id: str,
    spec: dict[str, Any],
    *,
    graph_path: Path | None = None,
) -> None:
    graph_file = graph_path or GRAPH_PATH
    graph = _read_json(graph_file)
    if not graph:
        graph = {"version": "1.0", "nodes": [], "edges": []}

    _ensure_graph_node(
        graph,
        rule_type,
        type="rule_type",
        label=rule_type.replace("_", " ").title(),
        category=spec.get("rule_category"),
    )
    _ensure_graph_node(graph, approved_id, type="approved_rule", rule_type=rule_type)

    _ensure_graph_edge(graph, approved_id, rule_type, "instance_of")
    for field in spec.get("required_fields", []):
        field_id = f"field:{field}"
        _ensure_graph_node(graph, field_id, type="required_field", label=field)
        _ensure_graph_edge(graph, rule_type, field_id, "requires")

    _write_json(graph_file, graph)


def approve_rule(
    rule: dict[str, Any],
    *,
    source_document: str,
    approved_by: str = "reviewer",
    library_path: Path | None = None,
    approved_path: Path | None = None,
    graph_path: Path | None = None,
) -> dict[str, Any]:
    """
    Human validation: move candidate rule into approved repository + enrich library.

    PDF → Extract → Candidate → Human Validation → Approved Rule → Rule Library
    """
    library = load_rule_library(library_path)
    rule_type = rule.get("rule_type")
    if not rule_type:
        rule_type, _ = match_rule_type(rule, library)
    if not rule_type or rule_type not in library:
        raise ValueError("Cannot approve: rule_type unknown. Classify or set --type first.")

    spec = library[rule_type]
    approved_id = str(uuid.uuid4())[:12]
    now = datetime.now(timezone.utc).isoformat()

    record: dict[str, Any] = {
        "id": approved_id,
        "rule_type": rule_type,
        "rule_name": rule.get("rule_name"),
        "rule_category": rule.get("rule_category") or spec.get("rule_category"),
        "description": rule.get("description"),
        "minimum_value": rule.get("minimum_value"),
        "maximum_value": rule.get("maximum_value"),
        "units": rule.get("units"),
        "source_document": source_document,
        "source_page": rule.get("source_page"),
        "source_paragraph": rule.get("source_paragraph"),
        "approved_at": now,
        "approved_by": approved_by,
    }

    approved_file = approved_path or APPROVED_PATH
    store = _read_json(approved_file)
    rules_list: list[dict[str, Any]] = store.setdefault("rules", [])
    rules_list.append(record)
    _write_json(approved_file, store)

    example_text = (rule.get("source_paragraph") or rule.get("description") or rule.get("rule_name") or "").strip()
    if example_text:
        add_library_example(example_text, rule_type, library_path=library_path)

    _sync_knowledge_graph(rule_type, approved_id, spec, graph_path=graph_path)

    return record


def library_stats() -> dict[str, Any]:
    library = load_rule_library()
    approved = load_approved_rules()
    graph = load_knowledge_graph()
    return {
        "rule_types": len(library),
        "library_examples": sum(len(s.get("examples", [])) for s in library.values()),
        "approved_rules": len(approved),
        "graph_nodes": len(graph["nodes"]),
        "graph_edges": len(graph["edges"]),
    }


def import_rules_as_patterns(
    rules: list[dict[str, Any]],
    *,
    source_document: str = "imported.json",
    approve: bool = False,
    approved_by: str = "import",
) -> dict[str, Any]:
    """Import rules from JSON into the library as examples and optional approved records."""
    examples_added = 0
    approved_count = 0
    skipped = 0
    errors: list[str] = []

    for i, raw in enumerate(rules):
        if not isinstance(raw, dict):
            skipped += 1
            continue
        enriched = enrich_from_library(raw)
        rule_type = enriched.get("rule_type")
        if not rule_type:
            skipped += 1
            errors.append(f"Rule {i}: could not match rule_type")
            continue

        if approve:
            try:
                approve_rule(
                    enriched,
                    source_document=source_document,
                    approved_by=approved_by,
                )
                approved_count += 1
            except ValueError as exc:
                skipped += 1
                errors.append(f"Rule {i}: {exc}")
        else:
            text = (
                enriched.get("source_paragraph")
                or enriched.get("description")
                or enriched.get("rule_name")
                or ""
            ).strip()
            if not text:
                skipped += 1
                continue
            before = len(load_rule_library().get(rule_type, {}).get("examples", []))
            add_library_example(text, rule_type)
            after = len(load_rule_library().get(rule_type, {}).get("examples", []))
            if after > before:
                examples_added += 1
            else:
                skipped += 1

    return {
        "examples_added": examples_added,
        "approved": approved_count,
        "skipped": skipped,
        "errors": errors[:10],
    }


def approve_rules_batch(
    rules: list[dict[str, Any]],
    indices: list[int],
    *,
    source_document: str,
    approved_by: str = "reviewer",
) -> dict[str, Any]:
    """Approve multiple candidate rules into the historical repository."""
    records: list[dict[str, Any]] = []
    errors: list[str] = []

    for i in indices:
        if i < 0 or i >= len(rules):
            errors.append(f"Index {i} out of range")
            continue
        try:
            records.append(
                approve_rule(
                    rules[i],
                    source_document=source_document,
                    approved_by=approved_by,
                )
            )
        except ValueError as exc:
            errors.append(f"Rule {i}: {exc}")

    return {
        "approved": len(records),
        "records": records,
        "errors": errors,
    }
