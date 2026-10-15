"""Parse model JSON, build Delta row dicts, and replace one document at a time.

Notebooks 06a through 06d use these helpers.
Each replace writer deletes rows for one document id, then appends that document's new rows.
Pure parse helpers are unit tested without Spark.
Writers need an active Spark session.
"""

from __future__ import annotations

import json
from dataclasses import asdict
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
    """Delete existing rows for *document_id* then append *rows*.

    Takes a SparkSession, fully-qualified table name, document id, and row
    mappings. Optional *schema* is a Spark StructType; pass it when rows may
    contain all-null optional fields (Spark Connect cannot infer those types).
    Returns the number of rows appended. When *rows* is empty, only the delete
    runs (clears the document's prior pilot output).
    """
    if not document_id:
        raise ValueError("document_id is required for replace_document_rows")
    safe_col = document_col.replace("`", "")
    spark.sql(
        f"DELETE FROM {table_fqn} WHERE `{safe_col}` = '{document_id.replace(chr(39), '')}'"
    )
    if not rows:
        return 0
    data = [dict(r) for r in rows]
    if schema is not None:
        df = spark.createDataFrame(data, schema=schema)
    else:
        df = spark.createDataFrame(data)
    df.write.format("delta").mode("append").saveAsTable(table_fqn)
    return len(rows)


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


__all__ = [
    "PILOT_CATEGORY_NUMBERS",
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
    "replace_kg_raw_rows",
    "pending_document_ids",
    "rows_by_document",
    "select_target_document_ids",
    "stage_a_prompt_id",
    "stage_b_prompt_id",
]
