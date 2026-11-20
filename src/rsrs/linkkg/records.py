"""Frozen dataclass types for LINK-KG pipeline stage records.

Defines mentions, mappings, canonical entities, and graph output shapes.
Each type matches a schema contract used across Stage A through graph build.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional


MappingStatus = Literal["mapped", "unresolved", "rejected"]
NodeOrigin = Literal["extracted_instance", "controlled_ontology"]
EntityStatus = Literal["provisional", "confirmed", "ambiguous", "rejected"]


@dataclass(frozen=True)
class Provenance:
    """Version and run metadata attached to stage outputs.

    Stores prompt, model, ontology, and input table fingerprints.
    """

    prompt_id: str
    prompt_fingerprint: str
    project_context_fingerprint: str
    locale_fingerprint: str
    model: str
    reasoning_effort: str
    ontology_fingerprint: str
    predicate_fingerprint: str
    input_table_version: str
    memory_version: Optional[str] = None


@dataclass(frozen=True)
class Mention:
    """A schema-governed entity mention located in a source chunk.

    Holds span offsets, category labels, confidence, and provenance.
    """

    mention_id: str
    chunk_id: str
    document_id: str
    country: str
    surface_text: str
    char_start: int
    char_end: int
    entity_category: str
    entity_sub_category: str
    processing_mode: str
    mention_kind: str
    description: str
    confidence: float
    reason_code: str
    provenance: Provenance
    administrative_level: Optional[str] = None
    candidate_concept_id: Optional[str] = None
    # The ontology type the model chose (the ``entity`` column of the ontology).
    ontology_entity: str = ""


@dataclass(frozen=True)
class MentionMapping:
    """Stage B mapping of a mention to a canonical entity or unresolved state.

    Records mapping status, confidence, evidence basis, and provenance.
    """

    mention_id: str
    status: MappingStatus
    confidence: float
    evidence_basis: str
    memory_version: str
    provenance: Provenance
    canonical_entity_id: Optional[str] = None
    # existing_entity, new_entity, or unresolved.
    decision_kind: str = ""
    # rule when code decided, model when a model call decided.
    decision_source: str = ""


@dataclass(frozen=True)
class CanonicalEntity:
    """A document- or schema-scoped canonical entity or controlled concept.

    Holds identity fields, aliases, status, and source mention references.
    """

    entity_id: str
    canonical_name: str
    entity_category: str
    entity_sub_category: str
    processing_mode: str
    node_origin: NodeOrigin
    aliases: tuple[str, ...]
    description: str
    status: EntityStatus
    source_mention_ids: tuple[str, ...]
    source_chunk_ids: tuple[str, ...]
    memory_version: str
    provenance: Provenance
    country: Optional[str] = None
    administrative_level: Optional[str] = None


@dataclass(frozen=True)
class IdentityMemory:
    """Category-scoped identity registry carried across chunks in a document.

    Tracks canonical entities seen so far and the memory version string.
    """

    country: str
    document_id: str
    entity_category: str
    processing_mode: str
    ontology_fingerprint: str
    prompt_fingerprint: str
    model: str
    reasoning_effort: str
    version: str
    entities: tuple[CanonicalEntity, ...] = ()
    after_chunk_id: Optional[str] = None


@dataclass(frozen=True)
class Replacement:
    """One approved span replacement in a Stage C resolved derivative.

    Maps an original surface span to a canonical entity and replacement text.
    """

    original_start: int
    original_end: int
    original_surface: str
    canonical_entity_id: str
    canonical_name: str
    replacement_text: str


@dataclass(frozen=True)
class ResolvedChunk:
    """Stage C derivative text plus replacement ledger and fidelity result.

    Holds resolved text, replacements, unresolved mentions, and provenance.
    """

    chunk_id: str
    resolved_version: str
    resolved_text: str
    ledger: tuple[Replacement, ...]
    unresolved_mention_ids: tuple[str, ...]
    fidelity_ok: bool
    provenance: Provenance
    rejection_reason: Optional[str] = None


@dataclass(frozen=True)
class RelationshipTriple:
    """An evidenced subject-predicate-object relationship.

    Links two entity ids with a predicate, source chunk, and confidence.
    """

    relationship_id: str
    subject_entity_id: str
    predicate: str
    object_entity_id: str
    source_chunk_id: str
    document_id: str
    excerpt: str
    confidence: float
    status: str
    provenance: Provenance


@dataclass(frozen=True)
class PropertyAssertion:
    """Category-10 property or condition assertion, not a canonical entity.

    Records a property label and value with source chunk and provenance.
    """

    assertion_id: str
    property_label: str
    property_value: str
    source_chunk_id: str
    document_id: str
    excerpt: str
    provenance: Provenance
    subject_entity_id: Optional[str] = None


@dataclass(frozen=True)
class StageARequest:
    """Inputs prepared for a Stage A NER structured call.

    Bundles prompt id, chunk context, user payload, and provenance.
    One request covers a pack of adjacent chunks from one document.
    ``chunk_ids`` lists the pack's chunk ids in order. ``passages`` holds
    one ``{"chunk_id", "chunk_text"}`` dict per chunk, in the same order.
    ``chunk_id`` is the first chunk id of the pack.
    """

    prompt_id: str
    entity_category: str
    processing_mode: str
    chunk_id: str
    document_id: str
    user_payload: dict
    provenance: Provenance
    allowed_sub_categories: tuple[str, ...] = field(default_factory=tuple)
    # Writing step used to filter the ontology rows. None means no step filter.
    step_number: Optional[int] = None
    # Fingerprint of the exact ontology rows offered in this request.
    selection_fingerprint: str = ""
    # Ordered chunk ids and passages of the pack this request covers.
    chunk_ids: tuple[str, ...] = field(default_factory=tuple)
    passages: tuple[dict, ...] = field(default_factory=tuple)
