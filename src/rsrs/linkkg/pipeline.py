"""Parse model JSON, build Delta row dicts, and replace one document at a time.

Notebooks 06a through 06d use these helpers.
Each replace writer deletes rows for one document id, then appends that document's new rows.
Pure parse helpers are unit tested without Spark.
Writers need an active Spark session.
"""

from __future__ import annotations

import json
from dataclasses import asdict, replace
from datetime import datetime, timezone
from typing import Any, Iterable, Mapping, Optional, Sequence

from rsrs.linkkg.graph import project_gold_entity, project_gold_relationship
from rsrs.linkkg.ontology import (
    INITIAL_PREDICATE_ALLOWLIST,
    STAGE_A_PROMPT_BY_CATEGORY_NUMBER,
    STAGE_B_PROMPT_BY_CATEGORY_NUMBER,
    Ontology,
    categories_for_numbers,
    stage_a_prompt_id,
    stage_b_prompt_id,
)
from rsrs.linkkg.provenance import (
    build_provenance,
    deterministic_id,
    mention_id as make_mention_id,
)
from rsrs.linkkg.records import (
    CanonicalEntity,
    IdentityMemory,
    Mention,
    MentionMapping,
    PropertyAssertion,
    Provenance,
    RelationshipTriple,
    Replacement,
    ResolvedChunk,
)

# Locked Stage 2/3 pilot target (Création CADDE.pdf, Mali).
PILOT_COUNTRY = "ML"
PILOT_DOCUMENT_ID = "db59dcab21e655194e1e70a70edca707"
PILOT_DOCUMENT_NAME = "Création CADDE.pdf"
# Stage A/B/D categories for this round (skip 10 property and 12 excluded).
# 1 actors, 2 instruments, 3 programs, and 6 responsibility concepts.
PILOT_CATEGORY_NUMBERS: tuple[str, ...] = (
    "1",
    "2",
    "3",
    "6",
)
# Named category selections. A notebook picks one name, so 06a to 06d agree.
# "all_supported" is every category that has a Stage A and a Stage B prompt: 1 to 9
# and 11. Categories 10 (property) and 12 (excluded) have no entity prompt. The
# step flags in the ontology file then choose which types each document is asked for.
ALL_SUPPORTED_CATEGORY_NUMBERS: tuple[str, ...] = (
    "1",
    "2",
    "3",
    "4",
    "5",
    "6",
    "7",
    "8",
    "9",
    "11",
)
CATEGORY_PRESETS: dict[str, tuple[str, ...]] = {
    "pilot_four": PILOT_CATEGORY_NUMBERS,
    "actors_only": ("1",),
    "all_supported": ALL_SUPPORTED_CATEGORY_NUMBERS,
}
DEFAULT_CATEGORY_PRESET = "pilot_four"


def category_numbers_for_preset(name: str = DEFAULT_CATEGORY_PRESET) -> tuple[str, ...]:
    """Return the category numbers for a named preset.

    Takes a preset name from ``CATEGORY_PRESETS``. Raises ``ValueError`` and
    lists the valid names when the name is unknown.
    """
    try:
        return CATEGORY_PRESETS[name]
    except KeyError:
        valid = ", ".join(sorted(CATEGORY_PRESETS))
        raise ValueError(f"Unknown category preset {name!r}. Valid presets: {valid}")


def check_category_agreement(
    chosen: Sequence[str],
    available: Sequence[str],
    *,
    stage: str,
) -> tuple[str, ...]:
    """Check that a later stage only asks for categories an earlier stage made.

    Takes the numbers a stage wants, and the numbers the earlier stage wrote
    (from its output table). Returns the chosen numbers in order.

    Raises ``ValueError`` when the earlier stage wrote no categories at all,
    because then there is nothing to read. When it wrote some but not every
    chosen category, it prints a warning that names the missing ones and still
    returns. A document can have no mention in a category, so a missing
    category is not an error. A stage may also use fewer categories.
    """
    have = {str(n).strip() for n in available if str(n).strip()}
    if not have:
        raise ValueError(
            f"{stage} found no categories from the earlier stage. "
            "Run the earlier stage first."
        )
    missing = [str(n) for n in chosen if str(n).strip() not in have]
    if missing:
        print(
            f"WARNING {stage}: the earlier stage wrote no rows for categories "
            f"{missing}. Available: {sorted(have)}. Continuing."
        )
    return tuple(str(n).strip() for n in chosen)


# Match first-pass ontology allowlist so instruments and other cats can link.
PILOT_PREDICATE_ALLOWLIST: frozenset[str] = INITIAL_PREDICATE_ALLOWLIST


def select_target_document_ids(
    chunked_document_ids: Sequence[str],
    *,
    document_id_filter: Sequence[str] | None = None,
    country_by_document: Mapping[str, str] | None = None,
    country_filter: str = "",
) -> list[str]:
    """Return the document ids one LINK-KG run should replace.

    Takes the distinct ids from ``silver_docs_chunked``.
    An empty document filter keeps every chunked id.
    An empty country filter keeps every country.
    A set country filter keeps only documents with that country.
    An id in the document filter is kept only when it is also chunked.
    Returns a sorted list of unique ids.
    """
    seen: list[str] = []
    known: set[str] = set()
    for raw in chunked_document_ids:
        doc_id = str(raw).strip()
        if not doc_id or doc_id in known:
            continue
        known.add(doc_id)
        seen.append(doc_id)

    wanted = [str(d).strip() for d in (document_id_filter or []) if str(d).strip()]
    if wanted:
        wanted_set = set(wanted)
        seen = [doc_id for doc_id in seen if doc_id in wanted_set]

    country = (country_filter or "").strip()
    if country:
        countries = country_by_document or {}
        seen = [doc_id for doc_id in seen if (countries.get(doc_id) or "") == country]
    return sorted(seen)


def pending_document_ids(
    wanted: Sequence[str],
    already_done: Sequence[str],
) -> list[str]:
    """Return wanted document ids that do not already have stage rows.

    Takes the ids this run selected and the ids that already have rows
    for this stage. Keeps the wanted order. Drops blanks.
    A finished document is left in place. The replace writers would
    delete its rows, so callers skip it before they write.
    """
    done = {str(doc_id).strip() for doc_id in already_done if str(doc_id).strip()}
    out: list[str] = []
    seen: set[str] = set()
    for raw in wanted:
        doc_id = str(raw).strip()
        if not doc_id or doc_id in seen or doc_id in done:
            continue
        seen.add(doc_id)
        out.append(doc_id)
    return out


def rows_by_document(
    rows: Sequence[Mapping[str, Any]],
    document_ids: Sequence[str],
    *,
    field: str = "document_id",
) -> dict[str, list[Mapping[str, Any]]]:
    """Group rows under each document id.

    Every id in ``document_ids`` gets a list. An id with no rows gets an empty list.
    Rows for other ids are left out.
    """
    grouped: dict[str, list[Mapping[str, Any]]] = {
        str(doc_id): [] for doc_id in document_ids
    }
    for row in rows:
        doc_id = str(row.get(field) or "").strip()
        if doc_id in grouped:
            grouped[doc_id].append(row)
    return grouped

GOLD_ENTITY_BASE_COLUMNS: tuple[str, ...] = (
    "entity_id",
    "canonical_name",
    "entity_type",
    "aliases",
    "source_chunk_ids",
    "created_at",
    "updated_at",
)

GOLD_RELATIONSHIP_BASE_COLUMNS: tuple[str, ...] = (
    "relationship_id",
    "subject_entity_id",
    "predicate",
    "object_entity_id",
    "source_chunk_id",
    "document_id",
    "created_at",
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_mapping(payload: Any) -> dict[str, Any]:
    if payload is None:
        return {}
    if isinstance(payload, Mapping):
        return dict(payload)
    if isinstance(payload, str):
        text = payload.strip()
        if not text:
            return {}
        parsed = json.loads(text)
        if not isinstance(parsed, Mapping):
            raise ValueError(
                f"Model JSON must be an object, got {type(parsed).__name__}"
            )
        return dict(parsed)
    raise ValueError(f"Unsupported model payload type: {type(payload).__name__}")


def _as_int(value: Any, default: int = 0) -> int:
    """Return an int from a model field.

    The model sometimes sends a list or a string instead of a number.
    A list uses the first usable item. Bad values become ``default``.
    """
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return default
        try:
            return int(float(text))
        except ValueError:
            return default
    if isinstance(value, (list, tuple)):
        for item in value:
            if item is None or item == "":
                continue
            return _as_int(item, default)
        return default
    return default


def _as_float(value: Any, default: float = 0.0) -> float:
    """Return a float from a model field.

    The model sometimes sends a list or a string instead of a number.
    A list uses the first usable item. Bad values become ``default``.
    """
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return default
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return default
        try:
            return float(text)
        except ValueError:
            return default
    if isinstance(value, (list, tuple)):
        for item in value:
            if item is None or item == "":
                continue
            return _as_float(item, default)
        return default
    return default


def parse_provenance(
    raw: Any,
    *,
    defaults: Optional[Provenance] = None,
) -> Provenance:
    """Build Provenance from a JSON object, filling gaps from *defaults*."""
    data = _as_mapping(raw) if raw else {}
    base = defaults or build_provenance()
    return Provenance(
        prompt_id=str(data.get("prompt_id") or base.prompt_id),
        prompt_fingerprint=str(
            data.get("prompt_fingerprint") or base.prompt_fingerprint
        ),
        project_context_fingerprint=str(
            data.get("project_context_fingerprint")
            or base.project_context_fingerprint
        ),
        locale_fingerprint=str(
            data.get("locale_fingerprint") or base.locale_fingerprint
        ),
        model=str(data.get("model") or base.model),
        reasoning_effort=str(data.get("reasoning_effort") or base.reasoning_effort),
        ontology_fingerprint=str(
            data.get("ontology_fingerprint") or base.ontology_fingerprint
        ),
        predicate_fingerprint=str(
            data.get("predicate_fingerprint") or base.predicate_fingerprint
        ),
        input_table_version=str(
            data.get("input_table_version") or base.input_table_version
        ),
        memory_version=(
            None
            if data.get("memory_version", base.memory_version) is None
            else str(data.get("memory_version", base.memory_version))
        ),
    )


def parse_mentions_payload(
    payload: Any,
    *,
    defaults: Optional[Provenance] = None,
    chunk_id: Optional[str] = None,
    document_id: Optional[str] = None,
    country: Optional[str] = None,
) -> list[Mention]:
    """Parse Stage A model JSON into Mention records."""
    data = _as_mapping(payload)
    items = data.get("mentions")
    if items is None:
        items = data.get("entities") or []
    if not isinstance(items, list):
        raise ValueError("Stage A payload 'mentions' must be a list")

    out: list[Mention] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        surface = str(item.get("surface_text") or "")
        c_id = str(item.get("chunk_id") or chunk_id or data.get("chunk_id") or "")
        d_id = str(
            item.get("document_id") or document_id or data.get("document_id") or ""
        )
        ctry = str(item.get("country") or country or data.get("country") or "")
        start = _as_int(item.get("char_start"))
        end = _as_int(item.get("char_end"))
        mid = str(item.get("mention_id") or "").strip() or make_mention_id(
            c_id, start, end, surface
        )
        prov = parse_provenance(item.get("provenance"), defaults=defaults)
        out.append(
            Mention(
                mention_id=mid,
                chunk_id=c_id,
                document_id=d_id,
                country=ctry,
                surface_text=surface,
                char_start=start,
                char_end=end,
                entity_category=str(item.get("entity_category") or ""),
                entity_sub_category=str(item.get("entity_sub_category") or ""),
                processing_mode=str(item.get("processing_mode") or ""),
                mention_kind=str(item.get("mention_kind") or ""),
                description=str(item.get("description") or ""),
                confidence=_as_float(item.get("confidence")),
                reason_code=str(item.get("reason_code") or ""),
                provenance=prov,
                administrative_level=(
                    None
                    if item.get("administrative_level") in (None, "")
                    else str(item.get("administrative_level"))
                ),
                candidate_concept_id=(
                    None
                    if item.get("candidate_concept_id") in (None, "")
                    else str(item.get("candidate_concept_id"))
                ),
                ontology_entity=str(
                    item.get("ontology_type") or item.get("ontology_entity") or ""
                ).strip(),
            )
        )
    return out


def parse_mappings_payload(
    payload: Any,
    *,
    defaults: Optional[Provenance] = None,
    memory_version: str = "",
) -> tuple[list[MentionMapping], list[CanonicalEntity]]:
    """Parse Stage B model JSON into mappings and canonical entities."""
    data = _as_mapping(payload)
    mappings_raw = data.get("mappings") or []
    entities_raw = data.get("entities") or []
    if not isinstance(mappings_raw, list) or not isinstance(entities_raw, list):
        raise ValueError("Stage B payload needs list 'mappings' and 'entities'")

    mappings: list[MentionMapping] = []
    for item in mappings_raw:
        if not isinstance(item, Mapping):
            continue
        status = str(item.get("status") or "unresolved")
        if status not in ("mapped", "unresolved", "rejected"):
            status = "unresolved"
        prov = parse_provenance(item.get("provenance"), defaults=defaults)
        ceid = item.get("canonical_entity_id")
        mappings.append(
            MentionMapping(
                mention_id=str(item.get("mention_id") or ""),
                status=status,  # type: ignore[arg-type]
                confidence=_as_float(item.get("confidence")),
                evidence_basis=str(item.get("evidence_basis") or ""),
                memory_version=str(
                    item.get("memory_version") or memory_version or prov.memory_version or ""
                ),
                provenance=prov,
                canonical_entity_id=None if ceid in (None, "") else str(ceid),
            )
        )

    entities: list[CanonicalEntity] = []
    for item in entities_raw:
        if not isinstance(item, Mapping):
            continue
        prov = parse_provenance(item.get("provenance"), defaults=defaults)
        aliases = item.get("aliases") or []
        if isinstance(aliases, str):
            aliases_t = (aliases,) if aliases else ()
        else:
            aliases_t = tuple(str(a) for a in aliases)
        smids = item.get("source_mention_ids") or []
        scids = item.get("source_chunk_ids") or []
        status = str(item.get("status") or "provisional")
        if status not in ("provisional", "confirmed", "ambiguous", "rejected"):
            status = "provisional"
        origin = str(item.get("node_origin") or "extracted_instance")
        if origin not in ("extracted_instance", "controlled_ontology"):
            origin = "extracted_instance"
        entities.append(
            CanonicalEntity(
                entity_id=str(item.get("entity_id") or ""),
                canonical_name=str(item.get("canonical_name") or ""),
                entity_category=str(item.get("entity_category") or ""),
                entity_sub_category=str(item.get("entity_sub_category") or ""),
                processing_mode=str(item.get("processing_mode") or ""),
                node_origin=origin,  # type: ignore[arg-type]
                aliases=aliases_t,
                description=str(item.get("description") or ""),
                status=status,  # type: ignore[arg-type]
                source_mention_ids=tuple(str(x) for x in smids),
                source_chunk_ids=tuple(str(x) for x in scids),
                memory_version=str(
                    item.get("memory_version") or memory_version or ""
                ),
                provenance=prov,
                country=(
                    None
                    if item.get("country") in (None, "")
                    else str(item.get("country"))
                ),
                administrative_level=(
                    None
                    if item.get("administrative_level") in (None, "")
                    else str(item.get("administrative_level"))
                ),
            )
        )
    return mappings, entities


def parse_replacements_payload(payload: Any) -> tuple[list[Replacement], list[str]]:
    """Parse Stage C model JSON into replacements and unresolved mention ids."""
    data = _as_mapping(payload)
    reps_raw = data.get("replacements") or data.get("ledger") or []
    if not isinstance(reps_raw, list):
        raise ValueError("Stage C payload 'replacements' must be a list")
    unresolved = data.get("unresolved_mention_ids") or []
    if not isinstance(unresolved, list):
        unresolved = []

    replacements: list[Replacement] = []
    for item in reps_raw:
        if not isinstance(item, Mapping):
            continue
        replacements.append(
            Replacement(
                original_start=_as_int(item.get("original_start")),
                original_end=_as_int(item.get("original_end")),
                original_surface=str(item.get("original_surface") or ""),
                canonical_entity_id=str(item.get("canonical_entity_id") or ""),
                canonical_name=str(item.get("canonical_name") or ""),
                replacement_text=str(item.get("replacement_text") or ""),
            )
        )
    return replacements, [str(x) for x in unresolved]


def parse_triples_payload(
    payload: Any,
    *,
    defaults: Optional[Provenance] = None,
    chunk_id: Optional[str] = None,
    document_id: Optional[str] = None,
) -> list[RelationshipTriple]:
    """Parse graph-extract model JSON into RelationshipTriple records."""
    if isinstance(payload, list):
        data: dict[str, Any] = {"triples": payload}
    else:
        data = _as_mapping(payload)
    items = data.get("triples")
    if items is None:
        items = data.get("relationships")
    if items is None and isinstance(data.get("data"), Mapping):
        nested = data["data"]
        items = nested.get("triples") or nested.get("relationships")
    if items is None:
        items = []
    if not isinstance(items, list):
        raise ValueError("Graph payload 'triples' must be a list")

    out: list[RelationshipTriple] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        prov = parse_provenance(item.get("provenance"), defaults=defaults)
        subj = str(item.get("subject_entity_id") or "")
        pred = str(item.get("predicate") or "")
        obj = str(item.get("object_entity_id") or "")
        c_id = str(item.get("source_chunk_id") or chunk_id or data.get("chunk_id") or "")
        d_id = str(
            item.get("document_id") or document_id or data.get("document_id") or ""
        )
        rid = str(item.get("relationship_id") or "").strip() or deterministic_id(
            "rel", subj, pred, obj, c_id
        )
        out.append(
            RelationshipTriple(
                relationship_id=rid,
                subject_entity_id=subj,
                predicate=pred,
                object_entity_id=obj,
                source_chunk_id=c_id,
                document_id=d_id,
                excerpt=str(item.get("excerpt") or ""),
                confidence=_as_float(item.get("confidence")),
                status=str(item.get("status") or "accepted"),
                provenance=prov,
            )
        )
    return out


def mention_to_row(mention: Mention, *, created_at: Optional[datetime] = None) -> dict:
    """Build a silver_linkkg_mentions row dict from a Mention."""
    ts = created_at or _utc_now()
    p = mention.provenance
    return {
        "mention_id": mention.mention_id,
        "chunk_id": mention.chunk_id,
        "document_id": mention.document_id,
        "country": mention.country,
        "surface_text": mention.surface_text,
        "char_start": mention.char_start,
        "char_end": mention.char_end,
        "entity_category": mention.entity_category,
        "entity_sub_category": mention.entity_sub_category,
        "processing_mode": mention.processing_mode,
        "mention_kind": mention.mention_kind,
        "description": mention.description,
        "administrative_level": mention.administrative_level,
        "confidence": mention.confidence,
        "reason_code": mention.reason_code,
        "candidate_concept_id": mention.candidate_concept_id,
        "ontology_entity": mention.ontology_entity,
        "prompt_id": p.prompt_id,
        "prompt_fingerprint": p.prompt_fingerprint,
        "ontology_fingerprint": p.ontology_fingerprint,
        "model": p.model,
        "reasoning_effort": p.reasoning_effort,
        "input_table_version": p.input_table_version,
        "created_at": ts,
    }


def mapping_to_row(
    mapping: MentionMapping,
    *,
    chunk_id: str = "",
    document_id: str = "",
    entity_category: str = "",
    created_at: Optional[datetime] = None,
) -> dict:
    """Build a silver_linkkg_mappings row dict."""
    ts = created_at or _utc_now()
    p = mapping.provenance
    return {
        "mention_id": mapping.mention_id,
        "canonical_entity_id": mapping.canonical_entity_id,
        "status": mapping.status,
        "confidence": mapping.confidence,
        "evidence_basis": mapping.evidence_basis,
        "memory_version": mapping.memory_version,
        "chunk_id": chunk_id,
        "document_id": document_id,
        "entity_category": entity_category,
        "decision_kind": mapping.decision_kind,
        "decision_source": mapping.decision_source,
        "prompt_id": p.prompt_id,
        "prompt_fingerprint": p.prompt_fingerprint,
        "ontology_fingerprint": p.ontology_fingerprint,
        "model": p.model,
        "reasoning_effort": p.reasoning_effort,
        "created_at": ts,
    }


def memory_to_row(
    memory: IdentityMemory,
    *,
    created_at: Optional[datetime] = None,
) -> dict:
    """Build a silver_linkkg_memory row dict (entities as JSON)."""
    ts = created_at or _utc_now()
    entities_payload = []
    for ent in memory.entities:
        d = asdict(ent)
        # Provenance nested dict is fine for JSON.
        entities_payload.append(d)
    return {
        "memory_version": memory.version,
        "country": memory.country,
        "document_id": memory.document_id,
        "entity_category": memory.entity_category,
        "processing_mode": memory.processing_mode,
        "after_chunk_id": memory.after_chunk_id,
        "ontology_fingerprint": memory.ontology_fingerprint,
        "prompt_fingerprint": memory.prompt_fingerprint,
        "model": memory.model,
        "reasoning_effort": memory.reasoning_effort,
        "entities_json": json.dumps(entities_payload, ensure_ascii=False),
        "created_at": ts,
    }


def resolved_to_row(
    resolved: ResolvedChunk,
    *,
    document_id: str,
    created_at: Optional[datetime] = None,
) -> dict:
    """Build a silver_linkkg_resolved row dict."""
    ts = created_at or _utc_now()
    p = resolved.provenance
    ledger = [asdict(r) for r in resolved.ledger]
    return {
        "chunk_id": resolved.chunk_id,
        "resolved_version": resolved.resolved_version,
        "resolved_text": resolved.resolved_text,
        "ledger_json": json.dumps(ledger, ensure_ascii=False),
        "unresolved_mention_ids": list(resolved.unresolved_mention_ids),
        "fidelity_ok": resolved.fidelity_ok,
        "rejection_reason": resolved.rejection_reason,
        "document_id": document_id,
        "memory_version": p.memory_version,
        "prompt_id": p.prompt_id,
        "prompt_fingerprint": p.prompt_fingerprint,
        "ontology_fingerprint": p.ontology_fingerprint,
        "model": p.model,
        "reasoning_effort": p.reasoning_effort,
        "created_at": ts,
    }


def assertion_to_row(
    assertion: PropertyAssertion,
    *,
    created_at: Optional[datetime] = None,
) -> dict:
    """Build a silver_linkkg_assertions row dict."""
    ts = created_at or _utc_now()
    p = assertion.provenance
    return {
        "assertion_id": assertion.assertion_id,
        "subject_entity_id": assertion.subject_entity_id,
        "property_label": assertion.property_label,
        "property_value": assertion.property_value,
        "source_chunk_id": assertion.source_chunk_id,
        "document_id": assertion.document_id,
        "excerpt": assertion.excerpt,
        "prompt_id": p.prompt_id,
        "prompt_fingerprint": p.prompt_fingerprint,
        "ontology_fingerprint": p.ontology_fingerprint,
        "model": p.model,
        "created_at": ts,
    }


def gold_entity_base_row(
    entity: CanonicalEntity,
    *,
    created_at: Optional[datetime] = None,
) -> dict:
    """Project a canonical entity to current gold_kg_entities base columns only."""
    ts = created_at or _utc_now()
    full = project_gold_entity(entity)
    return {
        "entity_id": full["entity_id"],
        "canonical_name": full["canonical_name"],
        "entity_type": full["entity_type"],
        "aliases": full["aliases"],
        "source_chunk_ids": full["source_chunk_ids"],
        "created_at": ts,
        "updated_at": ts,
    }


def gold_relationship_base_row(
    triple: RelationshipTriple,
    *,
    created_at: Optional[datetime] = None,
) -> dict:
    """Project a triple to current gold_kg_relationships base columns only."""
    ts = created_at or _utc_now()
    full = project_gold_relationship(triple)
    return {
        "relationship_id": full["relationship_id"],
        "subject_entity_id": full["subject_entity_id"],
        "predicate": full["predicate"],
        "object_entity_id": full["object_entity_id"],
        "source_chunk_id": full["source_chunk_id"],
        "document_id": full["document_id"],
        "created_at": ts,
    }


def kg_raw_row(
    *,
    chunk_id: str,
    document_id: str,
    source_path: str,
    raw_entities: Any,
    raw_relationships: Any,
    extraction_model: str,
    extraction_prompt_version: str,
    extracted_at: Optional[datetime] = None,
) -> dict:
    """Build a silver_kg_raw row dict.

    ``raw_entities`` and ``raw_relationships`` are stored as JSON strings.
    :func:`replace_kg_raw_rows` casts them to VARIANT on write.
    """
    ts = extracted_at or _utc_now()
    return {
        "chunk_id": chunk_id,
        "document_id": document_id,
        "source_path": source_path,
        "raw_entities": json.dumps(raw_entities, ensure_ascii=False)
        if not isinstance(raw_entities, str)
        else raw_entities,
        "raw_relationships": json.dumps(raw_relationships, ensure_ascii=False)
        if not isinstance(raw_relationships, str)
        else raw_relationships,
        "extraction_model": extraction_model,
        "extraction_prompt_version": extraction_prompt_version,
        "extracted_at": ts,
    }


def replace_kg_raw_rows(
    spark: Any,
    table_fqn: str,
    document_id: str,
    rows: Sequence[Mapping[str, Any]],
) -> int:
    """Replace silver_kg_raw rows for one document, casting JSON to VARIANT."""
    if not document_id:
        raise ValueError("document_id is required for replace_kg_raw_rows")
    safe_id = document_id.replace("'", "")
    spark.sql(f"DELETE FROM {table_fqn} WHERE document_id = '{safe_id}'")
    if not rows:
        return 0
    from pyspark.sql import functions as F

    df = spark.createDataFrame([dict(r) for r in rows])
    df = df.withColumn("raw_entities", F.parse_json(F.col("raw_entities"))).withColumn(
        "raw_relationships", F.parse_json(F.col("raw_relationships"))
    )
    df.write.format("delta").mode("append").saveAsTable(table_fqn)
    return len(rows)


def build_graph_entity_context(
    entity_by_id: Mapping[str, CanonicalEntity],
    *,
    mapped_ids: Iterable[str] | None = None,
    include_controlled: bool = True,
    max_entities: int = 80,
) -> list[dict[str, str]]:
    """Build the entity list sent to the graph-extract model.

    Always includes mapped instance ids. When *include_controlled* is True,
    also includes schema-seeded controlled concepts so predicates such as
    ``responsible_for`` can target concept nodes. Caps the list at
    *max_entities*.
    """
    chosen: list[CanonicalEntity] = []
    seen: set[str] = set()

    for eid in mapped_ids or ():
        ent = entity_by_id.get(str(eid))
        if ent is None or ent.entity_id in seen:
            continue
        chosen.append(ent)
        seen.add(ent.entity_id)

    if include_controlled:
        for ent in entity_by_id.values():
            if ent.entity_id in seen:
                continue
            if ent.node_origin == "controlled_ontology":
                chosen.append(ent)
                seen.add(ent.entity_id)

    # Remaining extracted instances (document memory) for context.
    for ent in sorted(entity_by_id.values(), key=lambda e: e.entity_id):
        if ent.entity_id in seen:
            continue
        if ent.node_origin == "controlled_ontology":
            continue
        chosen.append(ent)
        seen.add(ent.entity_id)

    chosen = chosen[: max(1, int(max_entities))]
    return [
        {
            "entity_id": e.entity_id,
            "canonical_name": e.canonical_name,
            "entity_category": e.entity_category,
            "entity_sub_category": e.entity_sub_category,
            "node_origin": e.node_origin,
        }
        for e in chosen
    ]


def prompt_ids_for_category_numbers(
    numbers: Sequence[str],
    *,
    stage: str = "a",
) -> list[str]:
    """Return Stage A or B prompt ids for category number strings."""
    table = (
        STAGE_A_PROMPT_BY_CATEGORY_NUMBER
        if stage == "a"
        else STAGE_B_PROMPT_BY_CATEGORY_NUMBER
    )
    out: list[str] = []
    for n in numbers:
        pid = table.get(str(n).strip())
        if pid and pid not in out:
            out.append(pid)
    return out


def enabled_categories(ontology: Ontology, numbers: Sequence[str]) -> list[str]:
    """Return ontology category labels for the given number allowlist."""
    return categories_for_numbers(ontology, list(numbers))


def _spark_types() -> Any:
    """Import pyspark.sql.types lazily so unit tests need no Spark session."""
    from pyspark.sql import types as T

    return T


def mentions_write_schema() -> Any:
    """Return the Spark schema for silver_linkkg_mentions appends."""
    T = _spark_types()
    return T.StructType(
        [
            T.StructField("mention_id", T.StringType(), True),
            T.StructField("chunk_id", T.StringType(), True),
            T.StructField("document_id", T.StringType(), True),
            T.StructField("country", T.StringType(), True),
            T.StructField("surface_text", T.StringType(), True),
            T.StructField("char_start", T.IntegerType(), True),
            T.StructField("char_end", T.IntegerType(), True),
            T.StructField("entity_category", T.StringType(), True),
            T.StructField("entity_sub_category", T.StringType(), True),
            T.StructField("processing_mode", T.StringType(), True),
            T.StructField("mention_kind", T.StringType(), True),
            T.StructField("description", T.StringType(), True),
            T.StructField("administrative_level", T.StringType(), True),
            T.StructField("confidence", T.DoubleType(), True),
            T.StructField("reason_code", T.StringType(), True),
            T.StructField("candidate_concept_id", T.StringType(), True),
            T.StructField("ontology_entity", T.StringType(), True),
            T.StructField("prompt_id", T.StringType(), True),
            T.StructField("prompt_fingerprint", T.StringType(), True),
            T.StructField("ontology_fingerprint", T.StringType(), True),
            T.StructField("model", T.StringType(), True),
            T.StructField("reasoning_effort", T.StringType(), True),
            T.StructField("input_table_version", T.StringType(), True),
            T.StructField("created_at", T.TimestampType(), True),
        ]
    )


def mappings_write_schema() -> Any:
    """Return the Spark schema for silver_linkkg_mappings appends."""
    T = _spark_types()
    return T.StructType(
        [
            T.StructField("mention_id", T.StringType(), True),
            T.StructField("canonical_entity_id", T.StringType(), True),
            T.StructField("status", T.StringType(), True),
            T.StructField("confidence", T.DoubleType(), True),
            T.StructField("evidence_basis", T.StringType(), True),
            T.StructField("memory_version", T.StringType(), True),
            T.StructField("chunk_id", T.StringType(), True),
            T.StructField("document_id", T.StringType(), True),
            T.StructField("entity_category", T.StringType(), True),
            T.StructField("decision_kind", T.StringType(), True),
            T.StructField("decision_source", T.StringType(), True),
            T.StructField("prompt_id", T.StringType(), True),
            T.StructField("prompt_fingerprint", T.StringType(), True),
            T.StructField("ontology_fingerprint", T.StringType(), True),
            T.StructField("model", T.StringType(), True),
            T.StructField("reasoning_effort", T.StringType(), True),
            T.StructField("created_at", T.TimestampType(), True),
        ]
    )


def memory_write_schema() -> Any:
    """Return the Spark schema for silver_linkkg_memory appends."""
    T = _spark_types()
    return T.StructType(
        [
            T.StructField("memory_version", T.StringType(), True),
            T.StructField("country", T.StringType(), True),
            T.StructField("document_id", T.StringType(), True),
            T.StructField("entity_category", T.StringType(), True),
            T.StructField("processing_mode", T.StringType(), True),
            T.StructField("after_chunk_id", T.StringType(), True),
            T.StructField("ontology_fingerprint", T.StringType(), True),
            T.StructField("prompt_fingerprint", T.StringType(), True),
            T.StructField("model", T.StringType(), True),
            T.StructField("reasoning_effort", T.StringType(), True),
            T.StructField("entities_json", T.StringType(), True),
            T.StructField("created_at", T.TimestampType(), True),
        ]
    )


def resolved_write_schema() -> Any:
    """Return the Spark schema for silver_linkkg_resolved appends."""
    T = _spark_types()
    return T.StructType(
        [
            T.StructField("chunk_id", T.StringType(), True),
            T.StructField("resolved_version", T.StringType(), True),
            T.StructField("resolved_text", T.StringType(), True),
            T.StructField("ledger_json", T.StringType(), True),
            T.StructField("unresolved_mention_ids", T.ArrayType(T.StringType()), True),
            T.StructField("fidelity_ok", T.BooleanType(), True),
            T.StructField("rejection_reason", T.StringType(), True),
            T.StructField("document_id", T.StringType(), True),
            T.StructField("memory_version", T.StringType(), True),
            T.StructField("prompt_id", T.StringType(), True),
            T.StructField("prompt_fingerprint", T.StringType(), True),
            T.StructField("ontology_fingerprint", T.StringType(), True),
            T.StructField("model", T.StringType(), True),
            T.StructField("reasoning_effort", T.StringType(), True),
            T.StructField("created_at", T.TimestampType(), True),
        ]
    )


def assertions_write_schema() -> Any:
    """Return the Spark schema for silver_linkkg_assertions appends."""
    T = _spark_types()
    return T.StructType(
        [
            T.StructField("assertion_id", T.StringType(), True),
            T.StructField("subject_entity_id", T.StringType(), True),
            T.StructField("property_label", T.StringType(), True),
            T.StructField("property_value", T.StringType(), True),
            T.StructField("source_chunk_id", T.StringType(), True),
            T.StructField("document_id", T.StringType(), True),
            T.StructField("excerpt", T.StringType(), True),
            T.StructField("prompt_id", T.StringType(), True),
            T.StructField("prompt_fingerprint", T.StringType(), True),
            T.StructField("ontology_fingerprint", T.StringType(), True),
            T.StructField("model", T.StringType(), True),
            T.StructField("created_at", T.TimestampType(), True),
        ]
    )


def gold_relationships_write_schema() -> Any:
    """Return the Spark schema for gold_kg_relationships base-column appends."""
    T = _spark_types()
    return T.StructType(
        [
            T.StructField("relationship_id", T.StringType(), True),
            T.StructField("subject_entity_id", T.StringType(), True),
            T.StructField("predicate", T.StringType(), True),
            T.StructField("object_entity_id", T.StringType(), True),
            T.StructField("source_chunk_id", T.StringType(), True),
            T.StructField("document_id", T.StringType(), True),
            T.StructField("created_at", T.TimestampType(), True),
        ]
    )


def gold_entities_write_schema() -> Any:
    """Return the Spark schema for gold_kg_entities base-column appends."""
    T = _spark_types()
    return T.StructType(
        [
            T.StructField("entity_id", T.StringType(), True),
            T.StructField("canonical_name", T.StringType(), True),
            T.StructField("entity_type", T.StringType(), True),
            T.StructField("aliases", T.ArrayType(T.StringType()), True),
            T.StructField("source_chunk_ids", T.ArrayType(T.StringType()), True),
            T.StructField("created_at", T.TimestampType(), True),
            T.StructField("updated_at", T.TimestampType(), True),
        ]
    )


def replace_document_rows(
    spark: Any,
    table_fqn: str,
    document_id: str,
    rows: Sequence[Mapping[str, Any]],
    *,
    document_col: str = "document_id",
    schema: Any = None,
) -> int:
    """Replace all rows for *document_id* with *rows* in one atomic write.

    Takes a SparkSession, fully-qualified table name, document id, and row
    mappings. Optional *schema* is a Spark StructType; pass it when rows may
    contain all-null optional fields (Spark Connect cannot infer those types).
    Returns the number of rows written.

    The write uses Delta ``replaceWhere``, so readers see the old rows or the
    new rows, never a half state. When *rows* is empty and a schema is given,
    the same write clears the document. If ``replaceWhere`` fails, the
    function falls back to delete then append and prints a notice.
    """
    if not document_id:
        raise ValueError("document_id is required for replace_document_rows")
    safe_col = document_col.replace("`", "")
    safe_id = document_id.replace(chr(39), "")
    predicate = f"`{safe_col}` = '{safe_id}'"
    data = [dict(r) for r in rows]

    def _frame() -> Any:
        if schema is not None:
            return spark.createDataFrame(data, schema=schema)
        return spark.createDataFrame(data)

    if data or schema is not None:
        try:
            (
                _frame()
                .write.format("delta")
                .mode("overwrite")
                .option("replaceWhere", predicate)
                .saveAsTable(table_fqn)
            )
            return len(data)
        except Exception as exc:  # noqa: BLE001 - fall back on any write error
            print(
                f"replaceWhere failed for {table_fqn} ({type(exc).__name__}); "
                "falling back to delete then append"
            )
    spark.sql(f"DELETE FROM {table_fqn} WHERE {predicate}")
    if not data:
        return 0
    _frame().write.format("delta").mode("append").saveAsTable(table_fqn)
    return len(data)


def replace_mention_rows(
    spark: Any,
    table_fqn: str,
    document_id: str,
    rows: Sequence[Mapping[str, Any]],
) -> int:
    """Replace silver_linkkg_mentions rows using an explicit write schema."""
    return replace_document_rows(
        spark, table_fqn, document_id, rows, schema=mentions_write_schema()
    )


def replace_mapping_rows(
    spark: Any,
    table_fqn: str,
    document_id: str,
    rows: Sequence[Mapping[str, Any]],
) -> int:
    """Replace silver_linkkg_mappings rows using an explicit write schema."""
    return replace_document_rows(
        spark, table_fqn, document_id, rows, schema=mappings_write_schema()
    )


def replace_memory_rows(
    spark: Any,
    table_fqn: str,
    document_id: str,
    rows: Sequence[Mapping[str, Any]],
) -> int:
    """Replace silver_linkkg_memory rows using an explicit write schema."""
    return replace_document_rows(
        spark, table_fqn, document_id, rows, schema=memory_write_schema()
    )


def replace_resolved_rows(
    spark: Any,
    table_fqn: str,
    document_id: str,
    rows: Sequence[Mapping[str, Any]],
) -> int:
    """Replace silver_linkkg_resolved rows using an explicit write schema."""
    return replace_document_rows(
        spark, table_fqn, document_id, rows, schema=resolved_write_schema()
    )


def replace_assertion_rows(
    spark: Any,
    table_fqn: str,
    document_id: str,
    rows: Sequence[Mapping[str, Any]],
) -> int:
    """Replace silver_linkkg_assertions rows using an explicit write schema."""
    return replace_document_rows(
        spark, table_fqn, document_id, rows, schema=assertions_write_schema()
    )


def replace_gold_relationship_rows(
    spark: Any,
    table_fqn: str,
    document_id: str,
    rows: Sequence[Mapping[str, Any]],
) -> int:
    """Replace gold_kg_relationships rows using an explicit base-column schema."""
    return replace_document_rows(
        spark,
        table_fqn,
        document_id,
        rows,
        schema=gold_relationships_write_schema(),
    )


def replace_gold_entities_for_document(
    spark: Any,
    table_fqn: str,
    document_id: str,
    entity_rows: Sequence[Mapping[str, Any]],
    *,
    relationships_table_fqn: str,
) -> int:
    """Replace gold entities for a document write set.

    Deletes gold entity rows whose entity_id is in *entity_rows*, and also
    deletes ids that still appear as subject or object in
    *relationships_table_fqn* for *document_id* (clears prior edge-tied
    rows that dropped out of the write set). Then appends *entity_rows*.

    Callers should pass all document-mapped memory entities plus any
    controlled-concept endpoints used by this document's triples.
    """
    safe_doc = document_id.replace("'", "")
    drop_ids: set[str] = {
        str(r["entity_id"]) for r in entity_rows if r.get("entity_id")
    }
    rels = spark.table(relationships_table_fqn).filter(f"document_id = '{safe_doc}'")
    for row in (
        rels.select("subject_entity_id")
        .union(rels.select("object_entity_id"))
        .distinct()
        .collect()
    ):
        if row[0]:
            drop_ids.add(str(row[0]))
    if drop_ids:
        spark.createDataFrame(
            [(i,) for i in sorted(drop_ids)], ["entity_id"]
        ).createOrReplaceTempView("_linkkg_drop_entities")
        spark.sql(
            f"DELETE FROM {table_fqn} WHERE entity_id IN "
            f"(SELECT entity_id FROM _linkkg_drop_entities)"
        )
    if not entity_rows:
        return 0
    spark.createDataFrame(
        [dict(r) for r in entity_rows], schema=gold_entities_write_schema()
    ).write.format("delta").mode("append").saveAsTable(table_fqn)
    return len(entity_rows)


# ---------------------------------------------------------------------------
# Identity publish: gold entities and mention links straight from Stage B
# ---------------------------------------------------------------------------

GOLD_ENTITY_MENTION_COLUMNS: tuple[str, ...] = (
    "entity_id",
    "mention_id",
    "chunk_id",
    "document_id",
    "country",
    "surface_text",
    "char_start",
    "char_end",
    "entity_category",
    "created_at",
)


def _entity_from_memory_item(item: Mapping[str, Any], memory_version: str) -> Optional[CanonicalEntity]:
    """Build a CanonicalEntity from one ``entities_json`` item, or None."""
    if not isinstance(item, Mapping) or not item.get("entity_id"):
        return None
    prov_raw = item.get("provenance") or {}
    prov = parse_provenance(prov_raw, defaults=None)
    return CanonicalEntity(
        entity_id=str(item["entity_id"]),
        canonical_name=str(item.get("canonical_name") or ""),
        entity_category=str(item.get("entity_category") or ""),
        entity_sub_category=str(item.get("entity_sub_category") or ""),
        processing_mode=str(item.get("processing_mode") or ""),
        node_origin=item.get("node_origin") or "extracted_instance",
        aliases=tuple(item.get("aliases") or ()),
        description=str(item.get("description") or ""),
        status=item.get("status") or "provisional",
        source_mention_ids=tuple(item.get("source_mention_ids") or ()),
        source_chunk_ids=tuple(item.get("source_chunk_ids") or ()),
        memory_version=str(item.get("memory_version") or memory_version or ""),
        provenance=prov,
        country=item.get("country"),
        administrative_level=item.get("administrative_level"),
    )


def final_memory_rows(memory_rows: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Return the last memory snapshot for each document and category stream.

    Takes memory row dicts. Returns one row per ``(document_id, entity_category)``:
    the newest by ``created_at``. When the times tie, the longer entity list
    wins, because memory only grows inside a stream.
    """
    best: dict[tuple[str, str], tuple[tuple, Mapping[str, Any]]] = {}
    for idx, row in enumerate(memory_rows):
        key = (str(row.get("document_id") or ""), str(row.get("entity_category") or ""))
        # Memory only grows inside a stream, so a longer entity list is later.
        stamp = (
            row.get("created_at") or datetime.min.replace(tzinfo=timezone.utc),
            len(row.get("entities_json") or ""),
            idx,
        )
        if key not in best or stamp >= best[key][0]:
            best[key] = (stamp, row)
    return [v[1] for v in best.values()]


def entities_from_memory_rows(
    memory_rows: Iterable[Mapping[str, Any]],
    *,
    include_controlled: bool = True,
) -> dict[str, CanonicalEntity]:
    """Return canonical entities by id from the final memory of each stream.

    Takes memory row dicts. Uses :func:`final_memory_rows`, so each stream
    contributes its last snapshot only. The stored name of each entity is its
    final French name. Stage C and Stage D read entities through this function.
    """
    out: dict[str, CanonicalEntity] = {}
    for mem in final_memory_rows(memory_rows):
        try:
            items = json.loads(mem.get("entities_json") or "[]")
        except json.JSONDecodeError:
            items = []
        for item in items:
            ent = _entity_from_memory_item(item, str(mem.get("memory_version") or ""))
            if ent is None:
                continue
            if ent.node_origin == "controlled_ontology" and not include_controlled:
                continue
            out.setdefault(ent.entity_id, ent)
    return out


def build_gold_entities_from_memory(
    memory_rows: Iterable[Mapping[str, Any]],
    mapping_rows: Iterable[Mapping[str, Any]],
    mention_rows: Iterable[Mapping[str, Any]] = (),
    *,
    include_controlled: bool = False,
    created_at: Optional[datetime] = None,
) -> tuple[list[dict], list[dict]]:
    """Build gold entity rows and entity-mention link rows from Stage B output.

    Takes memory rows, mapping rows, and mention rows (dicts). Uses only the
    final memory snapshot of each document and category stream. Joins the
    mapped mentions to the entities, so ``source_chunk_ids`` lists the chunks
    that hold a mapped mention of the entity. An entity with no mapped
    mention keeps the chunk ids stored in memory.

    Returns ``(entity_rows, link_rows)``. ``entity_rows`` use the base
    ``gold_kg_entities`` columns. ``link_rows`` match
    ``gold_kg_entity_mentions``. Entities with no relationships are included.
    Controlled concept entities are left out unless ``include_controlled``.
    """
    ts = created_at or _utc_now()
    mentions_by_id = {str(m.get("mention_id")): m for m in mention_rows}
    mapped: dict[str, list[Mapping[str, Any]]] = {}
    for mp in mapping_rows:
        if mp.get("status") == "mapped" and mp.get("canonical_entity_id"):
            mapped.setdefault(str(mp["canonical_entity_id"]), []).append(mp)

    entity_rows: list[dict] = []
    link_rows: list[dict] = []
    seen_entities: set[str] = set()
    for mem in final_memory_rows(memory_rows):
        try:
            items = json.loads(mem.get("entities_json") or "[]")
        except json.JSONDecodeError:
            items = []
        for item in items:
            ent = _entity_from_memory_item(item, str(mem.get("memory_version") or ""))
            if ent is None or ent.entity_id in seen_entities:
                continue
            if ent.node_origin == "controlled_ontology" and not include_controlled:
                continue
            seen_entities.add(ent.entity_id)
            links = [
                mp
                for mp in mapped.get(ent.entity_id, [])
                if str(mp.get("document_id") or "") == str(mem.get("document_id") or "")
            ]
            chunk_ids = tuple(dict.fromkeys(str(mp.get("chunk_id")) for mp in links if mp.get("chunk_id")))
            mention_ids = tuple(dict.fromkeys(str(mp["mention_id"]) for mp in links))
            ent = replace(
                ent,
                source_chunk_ids=chunk_ids or ent.source_chunk_ids,
                source_mention_ids=mention_ids or ent.source_mention_ids,
            )
            entity_rows.append(gold_entity_base_row(ent, created_at=ts))
            for mp in links:
                m = mentions_by_id.get(str(mp["mention_id"]), {})
                link_rows.append(
                    {
                        "entity_id": ent.entity_id,
                        "mention_id": str(mp["mention_id"]),
                        "chunk_id": str(mp.get("chunk_id") or m.get("chunk_id") or ""),
                        "document_id": str(mp.get("document_id") or ""),
                        "country": m.get("country") or ent.country,
                        "surface_text": m.get("surface_text"),
                        "char_start": m.get("char_start"),
                        "char_end": m.get("char_end"),
                        "entity_category": str(mp.get("entity_category") or ent.entity_category),
                        "created_at": ts,
                    }
                )
    return entity_rows, link_rows


def merge_gold_entity_rows(
    existing_rows: Sequence[Mapping[str, Any]],
    new_rows: Sequence[Mapping[str, Any]],
    document_chunk_ids: Iterable[str],
    *,
    protected_ids: Iterable[str] = (),
) -> tuple[list[str], list[dict]]:
    """Merge one document's gold entities with the rows already published.

    Takes the existing ``gold_kg_entities`` rows that touch this document, the
    new rows, and every chunk id of the republished document. First it removes
    only this document's chunk ids from each existing row. Then it adds the new
    chunk ids and aliases, so other documents keep their chunk ids.

    An existing row that is not in the new set and has no chunk ids left is
    deleted, unless its id is in ``protected_ids`` (for example, an entity
    that a relationship still uses). Returns ``(ids_to_delete, rows_to_write)``.
    Every id in ``rows_to_write`` is also deleted first, so the write never
    duplicates a row.
    """
    doc_chunks = set(document_chunk_ids)
    protected = set(protected_ids)
    existing_by_id = {str(r["entity_id"]): dict(r) for r in existing_rows if r.get("entity_id")}
    new_by_id = {str(r["entity_id"]): dict(r) for r in new_rows if r.get("entity_id")}
    to_write: dict[str, dict] = {}
    to_delete: set[str] = set(existing_by_id) | set(new_by_id)

    for eid, new in new_by_id.items():
        old = existing_by_id.get(eid)
        merged = dict(new)
        if old is not None:
            kept_chunks = [c for c in (old.get("source_chunk_ids") or []) if c not in doc_chunks]
            merged["source_chunk_ids"] = list(dict.fromkeys([*kept_chunks, *(new.get("source_chunk_ids") or [])]))
            merged["aliases"] = list(dict.fromkeys([*(old.get("aliases") or []), *(new.get("aliases") or [])]))
            merged["created_at"] = old.get("created_at") or new.get("created_at")
        to_write[eid] = merged

    for eid, old in existing_by_id.items():
        if eid in new_by_id:
            continue
        kept_chunks = [c for c in (old.get("source_chunk_ids") or []) if c not in doc_chunks]
        if kept_chunks != list(old.get("source_chunk_ids") or []):
            if kept_chunks or eid in protected:
                row = dict(old)
                row["source_chunk_ids"] = kept_chunks
                to_write[eid] = row
            # else: no chunks left and not protected, so the row is deleted.
        else:
            to_delete.discard(eid)  # untouched by this document
    return sorted(to_delete), [to_write[k] for k in sorted(to_write)]


def publish_gold_entities(
    spark: Any,
    table_fqn: str,
    new_rows: Sequence[Mapping[str, Any]],
    document_chunk_ids: Sequence[str],
    *,
    relationships_table_fqn: Optional[str] = None,
    only_ids: Optional[Iterable[str]] = None,
    exclude_ids: Iterable[str] = (),
) -> int:
    """Publish one document's gold entities, merging with other documents.

    Reads existing rows that share an id with ``new_rows`` or hold one of the
    document's chunk ids. Calls :func:`merge_gold_entity_rows`, deletes the
    affected ids, and appends the merged rows. Returns the rows written.

    ``only_ids`` limits the call to those entity ids, and ``exclude_ids``
    leaves those ids alone. Notebook 06b leaves controlled concepts alone.
    Notebook 06d touches only controlled concepts. So neither one removes
    the other's chunk ids.
    """
    from pyspark.sql import functions as F

    only = None if only_ids is None else {str(i) for i in only_ids}
    skip = {str(i) for i in exclude_ids}
    new_rows = [
        r
        for r in new_rows
        if str(r.get("entity_id")) not in skip and (only is None or str(r.get("entity_id")) in only)
    ]
    ids = [str(r["entity_id"]) for r in new_rows if r.get("entity_id")]
    existing_df = spark.table(table_fqn)
    cond = F.col("entity_id").isin(ids) if ids else F.lit(False)
    if document_chunk_ids:
        cond = cond | F.arrays_overlap(F.col("source_chunk_ids"), F.array(*[F.lit(c) for c in document_chunk_ids]))
    if only is not None:
        cond = cond & F.col("entity_id").isin(sorted(only)) if only else F.lit(False)
    if skip:
        cond = cond & ~F.col("entity_id").isin(sorted(skip))
    existing = [r.asDict(recursive=True) for r in existing_df.where(cond).collect()]
    protected: set[str] = set()
    if relationships_table_fqn:
        rels = spark.table(relationships_table_fqn)
        for row in rels.select("subject_entity_id").union(rels.select("object_entity_id")).distinct().collect():
            if row[0]:
                protected.add(str(row[0]))
    delete_ids, write_rows = merge_gold_entity_rows(
        existing, new_rows, document_chunk_ids, protected_ids=protected
    )
    if delete_ids:
        spark.createDataFrame([(i,) for i in delete_ids], ["entity_id"]).createOrReplaceTempView(
            "_linkkg_drop_entities"
        )
        spark.sql(
            f"DELETE FROM {table_fqn} WHERE entity_id IN (SELECT entity_id FROM _linkkg_drop_entities)"
        )
    if not write_rows:
        return 0
    spark.createDataFrame(write_rows, schema=gold_entities_write_schema()).write.format("delta").mode(
        "append"
    ).saveAsTable(table_fqn)
    return len(write_rows)


def gold_entity_mentions_write_schema() -> Any:
    """Return the Spark schema for ``gold_kg_entity_mentions`` appends."""
    T = _spark_types()
    return T.StructType(
        [
            T.StructField("entity_id", T.StringType(), True),
            T.StructField("mention_id", T.StringType(), True),
            T.StructField("chunk_id", T.StringType(), True),
            T.StructField("document_id", T.StringType(), True),
            T.StructField("country", T.StringType(), True),
            T.StructField("surface_text", T.StringType(), True),
            T.StructField("char_start", T.IntegerType(), True),
            T.StructField("char_end", T.IntegerType(), True),
            T.StructField("entity_category", T.StringType(), True),
            T.StructField("created_at", T.TimestampType(), True),
        ]
    )


def replace_gold_entity_mention_rows(
    spark: Any,
    table_fqn: str,
    document_id: str,
    rows: Sequence[Mapping[str, Any]],
) -> int:
    """Replace one document's rows in ``gold_kg_entity_mentions``."""
    return replace_document_rows(
        spark, table_fqn, document_id, rows, schema=gold_entity_mentions_write_schema()
    )


__all__ = [
    "PILOT_CATEGORY_NUMBERS",
    "CATEGORY_PRESETS",
    "DEFAULT_CATEGORY_PRESET",
    "category_numbers_for_preset",
    "check_category_agreement",
    "PILOT_COUNTRY",
    "PILOT_DOCUMENT_ID",
    "PILOT_DOCUMENT_NAME",
    "PILOT_PREDICATE_ALLOWLIST",
    "GOLD_ENTITY_BASE_COLUMNS",
    "GOLD_RELATIONSHIP_BASE_COLUMNS",
    "parse_provenance",
    "parse_mentions_payload",
    "parse_mappings_payload",
    "parse_replacements_payload",
    "parse_triples_payload",
    "build_graph_entity_context",
    "mention_to_row",
    "mapping_to_row",
    "memory_to_row",
    "resolved_to_row",
    "assertion_to_row",
    "gold_entity_base_row",
    "gold_relationship_base_row",
    "kg_raw_row",
    "prompt_ids_for_category_numbers",
    "enabled_categories",
    "mentions_write_schema",
    "mappings_write_schema",
    "memory_write_schema",
    "resolved_write_schema",
    "assertions_write_schema",
    "gold_relationships_write_schema",
    "gold_entities_write_schema",
    "replace_document_rows",
    "replace_mention_rows",
    "replace_mapping_rows",
    "replace_memory_rows",
    "replace_resolved_rows",
    "replace_assertion_rows",
    "replace_gold_relationship_rows",
    "replace_gold_entities_for_document",
    "GOLD_ENTITY_MENTION_COLUMNS",
    "final_memory_rows",
    "entities_from_memory_rows",
    "build_gold_entities_from_memory",
    "merge_gold_entity_rows",
    "publish_gold_entities",
    "gold_entity_mentions_write_schema",
    "replace_gold_entity_mention_rows",
    "replace_kg_raw_rows",
    "pending_document_ids",
    "rows_by_document",
    "select_target_document_ids",
    "stage_a_prompt_id",
    "stage_b_prompt_id",
]
