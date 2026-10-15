"""Knowledge graph seeding, validation, and gold projection.

Seeds controlled concept nodes from the ontology. Validates relationship
triples and projects entities and edges to gold table columns.
"""

from __future__ import annotations

from typing import Mapping, Optional, Sequence

from rsrs.linkkg.ontology import (
    INITIAL_PREDICATE_ALLOWLIST,
    PREDICATE_DIRECTION,
    Ontology,
    PredicateSet,
    category_mode,
    category_number,
)
from rsrs.linkkg.provenance import concept_entity_id, deterministic_id
from rsrs.linkkg.records import (
    CanonicalEntity,
    PropertyAssertion,
    Provenance,
    RelationshipTriple,
)


# Ontology category prefixes seeded as controlled_ontology nodes.
_SEED_CONTROLLED_PREFIXES = ("6.", "9.")
_SEED_HYBRID_CONCEPT_PREFIXES = ("7.", "8.", "11.")


def _should_seed_row(entity_category: str) -> bool:
    """Return True when an ontology row should seed a controlled concept node."""
    mode = category_mode(entity_category)
    if mode == "controlled":
        return any(entity_category.startswith(p) for p in _SEED_CONTROLLED_PREFIXES)
    if mode == "hybrid":
        return any(
            entity_category.startswith(p) for p in _SEED_HYBRID_CONCEPT_PREFIXES
        )
    return False


def seed_controlled_concepts(
    ontology: Ontology,
    *,
    provenance: Provenance,
    category_numbers: Sequence[str] | None = None,
) -> list[CanonicalEntity]:
    """Seed controlled concept nodes from the ontology.

    Takes an ontology and provenance record. Returns a list of
    :class:`CanonicalEntity` nodes.

    Categories 6 and 9 are fully controlled. Hybrid categories 7, 8, and 11
    seed schema labels only. Named instances come later from mentions.
    Categories 10 and 12 are never seeded.
    When *category_numbers* is set, only those category numbers are seeded.
    """
    seen: set[str] = set()
    seeded: list[CanonicalEntity] = []
    wanted = None
    if category_numbers is not None:
        wanted = {str(n).strip() for n in category_numbers if str(n).strip()}

    for row in ontology.rows:
        cat = row.entity_category
        if not _should_seed_row(cat):
            continue
        if wanted is not None and category_number(cat) not in wanted:
            continue

        mode = category_mode(cat)
        eid = concept_entity_id(cat, row.entity)
        if eid in seen:
            continue
        seen.add(eid)
        seeded.append(
            CanonicalEntity(
                entity_id=eid,
                canonical_name=row.entity,
                entity_category=cat,
                entity_sub_category=row.entity_sub_category,
                processing_mode=mode,
                node_origin="controlled_ontology",
                aliases=(),
                description=row.optional_definition,
                status="confirmed",
                source_mention_ids=(),
                source_chunk_ids=(),
                memory_version="",
                provenance=provenance,
                country=None,
                administrative_level=None,
            )
        )

    seeded.sort(key=lambda e: (e.entity_category, e.canonical_name, e.entity_id))
    return seeded


def normalize_predicate(
    raw: str,
    predicates: PredicateSet,
) -> str | None:
    """Normalize a raw predicate string to an ontology predicate name.

    Takes a raw string and a :class:`PredicateSet`. Returns the canonical
    predicate name or ``None`` when no match exists.
    """
    key = (raw or "").strip()
    if not key:
        return None
    row = predicates.get(key)
    if row is not None:
        return row.relationship
    # Fall back to case-insensitive match on ontology names.
    folded = key.casefold()
    for pred in predicates.rows:
        if pred.relationship.casefold() == folded:
            return pred.relationship
    return None


def validate_triple(
    triple: RelationshipTriple,
    *,
    entities: Mapping[str, CanonicalEntity],
    predicates: PredicateSet,
    allowlist: frozenset[str] = INITIAL_PREDICATE_ALLOWLIST,
    require_direction: bool = True,
) -> tuple[bool, str | None]:
    """Validate a relationship triple against entities and predicates.

    Takes a triple, entity map, predicate set, allowlist, and direction flag.
    Returns ``(True, None)`` when accepted or ``(False, reason)`` when rejected.

    Rejects missing endpoints, self-edges, and unknown predicates. Rejects
    category 12 endpoints and category 10 property endpoints. When
    *require_direction* is True, the predicate must appear in
    :data:`PREDICATE_DIRECTION`.
    """
    if not triple.subject_entity_id or not triple.object_entity_id:
        return False, "missing subject or object entity id"
    if triple.subject_entity_id == triple.object_entity_id:
        return False, "self-edge not allowed"
    if triple.subject_entity_id not in entities:
        return False, f"unknown subject: {triple.subject_entity_id}"
    if triple.object_entity_id not in entities:
        return False, f"unknown object: {triple.object_entity_id}"

    subject = entities[triple.subject_entity_id]
    obj = entities[triple.object_entity_id]
    try:
        subject_mode = category_mode(subject.entity_category)
        object_mode = category_mode(obj.entity_category)
    except ValueError as exc:
        return False, str(exc)
    if subject_mode == "excluded":
        return False, "subject category excluded from graph"
    if object_mode == "excluded":
        return False, "object category excluded from graph"
    if subject_mode == "property":
        return False, "subject is property/assertion category"
    if object_mode == "property":
        return False, "object is property/assertion category"

    normalized = normalize_predicate(triple.predicate, predicates)
    if normalized is None:
        return False, f"unknown predicate: {triple.predicate!r}"
    if normalized not in allowlist:
        return False, f"predicate not in allowlist: {normalized}"
    if require_direction and normalized not in PREDICATE_DIRECTION:
        return False, f"missing direction metadata: {normalized}"
    if not (triple.excerpt or "").strip():
        return False, "missing supporting excerpt"
    if not triple.source_chunk_id:
        return False, "missing source_chunk_id"

    return True, None


def property_assertion_from_observation(
    *,
    property_label: str,
    property_value: str,
    source_chunk_id: str,
    document_id: str,
    excerpt: str,
    provenance: Provenance,
    subject_entity_id: Optional[str] = None,
    entity_category: Optional[str] = None,
) -> PropertyAssertion:
    """Build a category 10 :class:`PropertyAssertion` from an observation.

    Takes property label, value, source ids, excerpt, and provenance.
    Returns a :class:`PropertyAssertion`. Never creates a canonical entity.

    When *entity_category* is provided it must be a category 10 property
    label. Otherwise the caller must already classify the observation.
    """
    if entity_category is not None:
        if category_mode(entity_category) != "property":
            raise ValueError(
                f"property assertions require category 10, got {entity_category!r}"
            )
        if category_number(entity_category) != "10":
            raise ValueError(
                f"property assertions require category 10, got {entity_category!r}"
            )

    label = (property_label or "").strip()
    if not label:
        raise ValueError("property_label is required")
    chunk = (source_chunk_id or "").strip()
    doc = (document_id or "").strip()
    if not chunk or not doc:
        raise ValueError("source_chunk_id and document_id are required")

    assertion_id = deterministic_id(
        "prop",
        chunk,
        label,
        property_value or "",
        subject_entity_id or "",
    )
    return PropertyAssertion(
        assertion_id=assertion_id,
        property_label=label,
        property_value=property_value or "",
        source_chunk_id=chunk,
        document_id=doc,
        excerpt=excerpt or "",
        provenance=provenance,
        subject_entity_id=subject_entity_id,
    )


def _evidence_key(triple: RelationshipTriple) -> tuple[str, str, str, str, str]:
    """Build a dedupe key from triple endpoints, predicate, chunk, and excerpt."""
    return (
        triple.subject_entity_id,
        triple.predicate.strip(),
        triple.object_entity_id,
        triple.source_chunk_id,
        (triple.excerpt or "").strip(),
    )


def _logical_edge_key(triple: RelationshipTriple) -> tuple[str, str, str]:
    """Build a key from subject, predicate, and object only."""
    return (
        triple.subject_entity_id,
        triple.predicate.strip(),
        triple.object_entity_id,
    )


def dedupe_triples(
    triples: Sequence[RelationshipTriple],
) -> list[RelationshipTriple]:
    """Remove exact duplicate triple evidence rows.

    Takes a triple sequence. Returns a deduplicated list sorted by edge and
    chunk.

    Two triples are identical when subject, predicate, object, chunk, and
    excerpt all match. Distinct evidence for the same logical edge is kept.
    """
    seen: set[tuple[str, str, str, str, str]] = set()
    out: list[RelationshipTriple] = []
    for triple in triples:
        key = _evidence_key(triple)
        if key in seen:
            continue
        seen.add(key)
        out.append(triple)
    # Sort by logical edge, then chunk, then relationship id.
    out.sort(
        key=lambda t: (
            *_logical_edge_key(t),
            t.source_chunk_id,
            t.relationship_id,
        )
    )
    return out


def project_gold_entity(entity: CanonicalEntity) -> dict:
    """Project a canonical entity to gold table column dict.

    Takes a :class:`CanonicalEntity`. Returns a dict with current
    ``gold_kg_entities`` columns plus extended LINK-KG fields.
    """
    return {
        # Existing gold_kg_entities columns
        "entity_id": entity.entity_id,
        "canonical_name": entity.canonical_name,
        "entity_type": entity.entity_category,
        "aliases": list(entity.aliases),
        "source_chunk_ids": list(entity.source_chunk_ids),
        # Extended fields (deferred ALTER in Step 2)
        "schema_category": entity.entity_category,
        "subcategory": entity.entity_sub_category,
        "processing_mode": entity.processing_mode,
        "node_origin": entity.node_origin,
        "country": entity.country,
        "administrative_level": entity.administrative_level,
        "description": entity.description,
        "status": entity.status,
        "source_mention_ids": list(entity.source_mention_ids),
        "memory_version": entity.memory_version,
        "ontology_fingerprint": entity.provenance.ontology_fingerprint,
        "prompt_id": entity.provenance.prompt_id,
        "prompt_fingerprint": entity.provenance.prompt_fingerprint,
        "model": entity.provenance.model,
    }


def project_gold_relationship(triple: RelationshipTriple) -> dict:
    """Project a relationship triple to gold table column dict.

    Takes a :class:`RelationshipTriple`. Returns a dict with current
    ``gold_kg_relationships`` columns plus extended LINK-KG fields.
    """
    return {
        # Existing gold_kg_relationships columns
        "relationship_id": triple.relationship_id
        or deterministic_id(
            "rel",
            triple.subject_entity_id,
            triple.predicate,
            triple.object_entity_id,
            triple.source_chunk_id,
        ),
        "subject_entity_id": triple.subject_entity_id,
        "predicate": triple.predicate,
        "object_entity_id": triple.object_entity_id,
        "source_chunk_id": triple.source_chunk_id,
        "document_id": triple.document_id,
        # Extended fields (deferred ALTER in Step 2)
        "excerpt": triple.excerpt,
        "confidence": triple.confidence,
        "status": triple.status,
        "ontology_fingerprint": triple.provenance.ontology_fingerprint,
        "predicate_fingerprint": triple.provenance.predicate_fingerprint,
        "prompt_id": triple.provenance.prompt_id,
        "prompt_fingerprint": triple.provenance.prompt_fingerprint,
        "model": triple.provenance.model,
    }
