"""Unit tests for LINK-KG Stage B memory, concept mapping, and consolidation.

Step 1 / Wave 0–1: write-only. Do not execute pytest as part of Step 1.
"""

from __future__ import annotations

from pathlib import Path

from rsrs.linkkg.consolidate import consolidate_cross_document
from rsrs.linkkg.ontology import Ontology, OntologyRow, load_ontology
from rsrs.linkkg.provenance import build_provenance, concept_entity_id
from rsrs.linkkg.records import (
    CanonicalEntity,
    IdentityMemory,
    MentionMapping,
)
from rsrs.linkkg.stage_b import (
    map_category_stream,
    mapping_canonical_id,
    normalize_concept,
    update_memory,
)


REPO_ROOT = Path(__file__).resolve().parents[2]

CAT_ACTOR = "1. Institutional Actor"
CAT_CONCEPT = "6. Responsibility Concept"


def _prov(**kwargs):
    return build_provenance(
        prompt_id=kwargs.get("prompt_id", "linkkg.stage_b.actors"),
        prompt_fingerprint=kwargs.get("prompt_fingerprint", "pf"),
        ontology_fingerprint=kwargs.get("ontology_fingerprint", "of"),
        model=kwargs.get("model", "test-model"),
        reasoning_effort=kwargs.get("reasoning_effort", "medium"),
        input_table_version=kwargs.get("input_table_version", "v0"),
    )


def _entity(
    entity_id: str,
    name: str,
    *,
    category: str = CAT_ACTOR,
    sub: str = "Institution or public body",
    country: str | None = "BF",
    aliases: tuple[str, ...] = (),
    status: str = "provisional",
    mention_ids: tuple[str, ...] = (),
    chunk_ids: tuple[str, ...] = (),
) -> CanonicalEntity:
    return CanonicalEntity(
        entity_id=entity_id,
        canonical_name=name,
        entity_category=category,
        entity_sub_category=sub,
        processing_mode="identity" if category.startswith("1.") else "controlled",
        node_origin="extracted_instance",
        aliases=aliases,
        description="",
        status=status,  # type: ignore[arg-type]
        source_mention_ids=mention_ids,
        source_chunk_ids=chunk_ids,
        memory_version="",
        provenance=_prov(),
        country=country,
        administrative_level=None,
    )


def _empty_memory(**kwargs) -> IdentityMemory:
    return IdentityMemory(
        country=kwargs.get("country", "BF"),
        document_id=kwargs.get("document_id", "doc-1"),
        entity_category=kwargs.get("entity_category", CAT_ACTOR),
        processing_mode=kwargs.get("processing_mode", "identity"),
        ontology_fingerprint="of",
        prompt_fingerprint="pf",
        model="test-model",
        reasoning_effort="medium",
        version=kwargs.get("version", "v0"),
        entities=kwargs.get("entities", ()),
        after_chunk_id=kwargs.get("after_chunk_id"),
    )


def _mapping(
    mention_id: str,
    *,
    status: str = "mapped",
    canonical_entity_id: str | None = "e1",
    evidence_basis: str = "exact_name",
) -> MentionMapping:
    return MentionMapping(
        mention_id=mention_id,
        status=status,  # type: ignore[arg-type]
        confidence=0.9,
        evidence_basis=evidence_basis,
        memory_version="v0",
        provenance=_prov(),
        canonical_entity_id=canonical_entity_id,
    )


def test_update_memory_bumps_version_and_is_idempotent() -> None:
    memory = _empty_memory()
    ent = _entity("e1", "Ministère de l'Éducation", mention_ids=("m1",), chunk_ids=("c1",))
    mappings = [_mapping("m1", canonical_entity_id="e1")]

    once = update_memory(memory, mappings, [ent], after_chunk_id="c1")
    assert once.after_chunk_id == "c1"
    assert once.version != memory.version
    assert len(once.entities) == 1
    assert once.entities[0].source_mention_ids == ("m1",)
    assert once.entities[0].memory_version == once.version

    twice = update_memory(once, mappings, [ent], after_chunk_id="c1")
    assert twice.version == once.version
    assert twice.entities == once.entities
    assert twice.after_chunk_id == once.after_chunk_id

    later = update_memory(once, mappings, [ent], after_chunk_id="c2")
    assert later.version != once.version
    assert later.after_chunk_id == "c2"


def test_unresolved_mapping_stays_unresolved() -> None:
    unresolved = _mapping(
        "m-unresolved",
        status="unresolved",
        canonical_entity_id=None,
        evidence_basis="insufficient",
    )
    assert mapping_canonical_id(unresolved) is None

    memory = _empty_memory()
    # Unresolved mapping must not invent an entity.
    updated = update_memory(memory, [unresolved], [], after_chunk_id="c1")
    assert updated.entities == ()

    ent = _entity("e1", "Direction X", mention_ids=("m1",))
    mapped = _mapping("m1", canonical_entity_id="e1")
    with_entity = update_memory(
        memory,
        [mapped, unresolved],
        [ent],
        after_chunk_id="c1",
    )
    assert len(with_entity.entities) == 1
    assert "m1" in with_entity.entities[0].source_mention_ids
    assert "m-unresolved" not in with_entity.entities[0].source_mention_ids


def test_role_not_collapsed_into_institution() -> None:
    role = _entity(
        "role-1",
        "Ministre de l'Éducation",
        sub="Individual role",
        mention_ids=("m-role",),
    )
    institution = _entity(
        "role-1",  # hostile overwrite attempt on same id
        "Ministère de l'Éducation",
        sub="Institution or public body",
        mention_ids=("m-inst",),
    )
    memory = _empty_memory(entities=(role,))
    updated = update_memory(
        memory,
        [_mapping("m-inst", canonical_entity_id="role-1")],
        [institution],
        after_chunk_id="c2",
    )
    assert len(updated.entities) == 1
    kept = updated.entities[0]
    assert kept.canonical_name == "Ministre de l'Éducation"
    assert kept.entity_sub_category == "Individual role"
    assert "Ministère de l'Éducation" in kept.aliases
    assert "m-role" in kept.source_mention_ids
    assert "m-inst" in kept.source_mention_ids

    # Cross-document: same official string under role vs institution must not merge.
    role_doc = _entity("r1", "Inspecteur", sub="Individual role", country="BF")
    inst_doc = _entity(
        "i1", "Inspecteur", sub="Institution or public body", country="BF"
    )
    consolidated = consolidate_cross_document([role_doc, inst_doc])
    assert len(consolidated) == 2


def test_plural_concatenated_name_rejected() -> None:
    memory = _empty_memory()
    plural = _entity(
        "plural-1",
        "Direction A / Direction B / Direction C",
        mention_ids=("m-plural",),
    )
    updated = update_memory(
        memory,
        [_mapping("m-plural", canonical_entity_id="plural-1")],
        [plural],
        after_chunk_id="c1",
    )
    assert updated.entities == ()


def test_normalize_concept_returns_only_ontology_ids() -> None:
    ontology = load_ontology(REPO_ROOT)
    eid = normalize_concept(
        "Planning",
        ontology=ontology,
        category=CAT_CONCEPT,
    )
    assert eid is not None
    assert eid == concept_entity_id(CAT_CONCEPT, "Planning")

    # Casefold match
    assert normalize_concept(
        "planning",
        ontology=ontology,
        category=CAT_CONCEPT,
    ) == eid

    # Never invent ids for unknown surfaces
    assert (
        normalize_concept(
            "Not A Real Concept Label",
            ontology=ontology,
            category=CAT_CONCEPT,
        )
        is None
    )

    # Identity categories are ineligible
    assert (
        normalize_concept(
            "Ministry",
            ontology=ontology,
            category=CAT_ACTOR,
        )
        is None
    )

    # Fixture ontology with a single hybrid row — still only seeded ids
    hybrid_cat = "7. Information Resource / System"
    mini = Ontology(
        rows=(
            OntologyRow(
                entity_category=hybrid_cat,
                entity_sub_category="System",
                entity="School Map",
                optional_labels="carte scolaire",
                optional_definition="",
                processing_mode="hybrid",
            ),
        ),
        fingerprint="x",
        path=REPO_ROOT / "schemas" / "ontology" / "20260926_parse_entities_v2.csv",
    )
    seeded = concept_entity_id(hybrid_cat, "School Map")
    assert normalize_concept("School Map", ontology=mini, category=hybrid_cat) == seeded
    assert normalize_concept("carte scolaire", ontology=mini, category=hybrid_cat) == seeded
    assert normalize_concept("Other System", ontology=mini, category=hybrid_cat) is None


def test_consolidate_exact_name_same_country() -> None:
    a = _entity("early-id", "Ministère de l'Éducation", country="BF", aliases=("MENA",))
    b = _entity("late-id", "Ministère de l'Éducation", country="BF", aliases=("MEN",))
    merged = consolidate_cross_document([a, b])
    assert len(merged) == 1
    assert merged[0].entity_id == "early-id"
    assert "late-id" not in {e.entity_id for e in merged}
    assert "MENA" in merged[0].aliases
    assert "MEN" in merged[0].aliases


def test_consolidate_refuses_different_countries() -> None:
    a = _entity("bf-1", "Ministère de l'Éducation", country="BF")
    b = _entity("ml-1", "Ministère de l'Éducation", country="ML")
    merged = consolidate_cross_document([a, b], require_same_country=True)
    assert len(merged) == 2


def test_consolidate_refuses_weak_alias_only_merge() -> None:
    a = _entity(
        "a1",
        "Direction des Infrastructures",
        country="BF",
        aliases=("la direction",),
    )
    b = _entity(
        "b1",
        "Direction des Finances",
        country="BF",
        aliases=("la direction",),
    )
    merged = consolidate_cross_document([a, b])
    assert len(merged) == 2


def test_consolidate_acronym_and_explicit_identity() -> None:
    full = _entity(
        "full-1",
        "Ministère de l'Éducation Nationale",
        country="BF",
        aliases=("MENA",),
        status="confirmed",
    )
    short = _entity(
        "short-1",
        "MENA",
        country="BF",
        status="confirmed",
    )
    by_evidence = consolidate_cross_document([full, short])
    assert len(by_evidence) == 1
    assert by_evidence[0].entity_id == "full-1"

    left = _entity("x1", "Body A", country="BF")
    right = _entity("x2", "Body B", country="BF")
    assert len(consolidate_cross_document([left, right])) == 2
    linked = consolidate_cross_document(
        [left, right],
        explicit_identity_pairs=(("x1", "x2"),),
    )
    assert len(linked) == 1
    assert linked[0].entity_id == "x1"


class _FakeStageBCaller:
    """Record chunk ids and return one mapped entity per call."""

    def __init__(self) -> None:
        self.chunk_ids: list[str] = []
        self.memory_versions: list[str] = []

    def complete_json(self, system, user, *, model, reasoning_effort):
        import json

        payload = json.loads(user)
        chunk_id = payload["chunk_id"]
        category = payload["entity_category"]
        self.chunk_ids.append(chunk_id)
        self.memory_versions.append(
            str((payload.get("identity_memory") or {}).get("version") or "")
        )
        mention = payload["mentions"][0]
        entity_id = f"{category}::{chunk_id}"
        return {
            "mappings": [
                {
                    "mention_id": mention["mention_id"],
                    "status": "mapped",
                    "canonical_entity_id": entity_id,
                    "confidence": 0.9,
                    "evidence_basis": "exact_name",
                }
            ],
            "entities": [
                {
                    "entity_id": entity_id,
                    "canonical_name": mention["surface_text"],
                    "entity_category": category,
                    "entity_sub_category": mention["entity_sub_category"],
                    "processing_mode": mention["processing_mode"],
                    "node_origin": "extracted_instance",
                    "status": "provisional",
                    "source_mention_ids": [mention["mention_id"]],
                    "source_chunk_ids": [chunk_id],
                }
            ],
        }


def _mention_row(
    mention_id: str,
    surface: str,
    *,
    category: str,
    chunk_id: str,
) -> dict:
    return {
        "mention_id": mention_id,
        "surface_text": surface,
        "char_start": 0,
        "char_end": len(surface),
        "entity_category": category,
        "entity_sub_category": "Institution or public body",
        "processing_mode": "identity",
        "mention_kind": "name",
        "description": "",
        "confidence": 0.9,
        "candidate_concept_id": None,
        "chunk_id": chunk_id,
    }


def test_map_category_stream_keeps_chunk_order_and_isolates_memory() -> None:
    ontology = load_ontology(REPO_ROOT)
    cat_a = CAT_ACTOR
    cat_b = "2. Governing Instrument"
    chunk_meta = {
        "c-late": {
            "page_start": 2,
            "chunk_char_start": 0,
            "chunk_text": "later chunk",
            "country": "NE",
            "document_id": "doc-a",
        },
        "c-early": {
            "page_start": 1,
            "chunk_char_start": 0,
            "chunk_text": "early chunk",
            "country": "NE",
            "document_id": "doc-a",
        },
        "c-other": {
            "page_start": 1,
            "chunk_char_start": 0,
            "chunk_text": "other doc",
            "country": "NE",
            "document_id": "doc-b",
        },
    }
    caller_a = _FakeStageBCaller()
    caller_b = _FakeStageBCaller()
    shared_kwargs = dict(
        ontology=ontology,
        prompt_rendered="return json",
        prompt_fingerprint="pf",
        model="test-model",
        reasoning_effort="medium",
        administrative_levels=("national",),
        source_language="fr",
        output_language="en",
        project_context_fingerprint="proj",
        locale_fingerprint="loc",
        ontology_fingerprint="of",
        input_table_version="v0",
        debug=False,
    )
    map_a, mem_a, _ = map_category_stream(
        document_id="doc-a",
        country="NE",
        entity_category=cat_a,
        mentions_by_chunk={
            "c-late": [
                _mention_row("m-late", "MEN", category=cat_a, chunk_id="c-late")
            ],
            "c-early": [
                _mention_row("m-early", "MEP", category=cat_a, chunk_id="c-early")
            ],
        },
        chunk_meta=chunk_meta,
        prompt_id="linkkg.stage_b.actors",
        caller=caller_a,
        **shared_kwargs,
    )
    map_b, mem_b, _ = map_category_stream(
        document_id="doc-b",
        country="NE",
        entity_category=cat_b,
        mentions_by_chunk={
            "c-other": [
                _mention_row(
                    "m-other", "Arrêté", category=cat_b, chunk_id="c-other"
                )
            ],
        },
        chunk_meta=chunk_meta,
        prompt_id="linkkg.stage_b.instruments",
        caller=caller_b,
        **shared_kwargs,
    )

    assert caller_a.chunk_ids == ["c-early", "c-late"]
    assert caller_a.memory_versions[0] == ""
    assert caller_a.memory_versions[1] != ""
    assert [row["chunk_id"] for row in map_a] == ["c-early", "c-late"]
    assert all(row["entity_category"] == cat_a for row in map_a)
    assert all(row["document_id"] == "doc-a" for row in map_a)
    assert all(row["document_id"] == "doc-b" for row in map_b)
    assert all(row["entity_category"] == cat_b for row in map_b)
    a_entity_ids = {
        row["canonical_entity_id"] for row in map_a if row["canonical_entity_id"]
    }
    b_entity_ids = {
        row["canonical_entity_id"] for row in map_b if row["canonical_entity_id"]
    }
    assert a_entity_ids.isdisjoint(b_entity_ids)
    assert mem_a[-1]["document_id"] == "doc-a"
    assert mem_a[-1]["entity_category"] == cat_a
    assert mem_b[-1]["document_id"] == "doc-b"
    assert mem_b[-1]["entity_category"] == cat_b
    assert mem_a[-1]["memory_version"] != mem_b[-1]["memory_version"]
