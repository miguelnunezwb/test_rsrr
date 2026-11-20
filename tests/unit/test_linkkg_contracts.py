"""Compositional LINK-KG contract tests over fixture chunks and fake caller payloads.

Step 1: author-only. Do not execute pytest as part of Step 1.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from rsrs.linkkg.config import ProjectProfile, load_project_profile
from rsrs.linkkg.graph import (
    project_gold_entity,
    project_gold_relationship,
    seed_controlled_concepts,
    validate_triple,
)
from rsrs.linkkg.ontology import Ontology, OntologyRow, load_ontology, load_predicates
from rsrs.linkkg.provenance import build_provenance, concept_entity_id, mention_id
from rsrs.linkkg.records import (
    CanonicalEntity,
    IdentityMemory,
    Mention,
    MentionMapping,
    Provenance,
    RelationshipTriple,
    Replacement,
)
from rsrs.linkkg.stage_a import (
    build_stage_a_request,
    dedupe_overlap_mentions,
    validate_mentions,
)
from rsrs.linkkg.stage_b import mapping_canonical_id, normalize_concept, update_memory
from rsrs.linkkg.stage_c import apply_replacement_ledger, check_fidelity
from rsrs.prompting.registry import load_registry


REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "linkkg"
CHUNKS = FIXTURES / "chunks"
FAKE = FIXTURES / "fake_caller"
STAGE_PROMPT_DIRS = (
    REPO_ROOT / "assets" / "prompts" / "linkkg" / "stage_a_ner",
    REPO_ROOT / "assets" / "prompts" / "linkkg" / "stage_b_mapping",
    REPO_ROOT / "assets" / "prompts" / "linkkg" / "stage_c_resolution",
)
FORBIDDEN_REGION_TERMS = (
    "Burkina",
    "Mali",
    "Niger",
    "West Africa",
)

CAT_ACTOR = "1. Institutional Actor"
SUB_INSTITUTION = "Institution or public body"
CAT_CONCEPT = "6. Responsibility Concept"


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _prov_from(data: dict) -> Provenance:
    return Provenance(
        prompt_id=data["prompt_id"],
        prompt_fingerprint=data["prompt_fingerprint"],
        project_context_fingerprint=data["project_context_fingerprint"],
        locale_fingerprint=data["locale_fingerprint"],
        model=data["model"],
        reasoning_effort=data["reasoning_effort"],
        ontology_fingerprint=data["ontology_fingerprint"],
        predicate_fingerprint=data["predicate_fingerprint"],
        input_table_version=data["input_table_version"],
        memory_version=data.get("memory_version"),
    )


def _mention_from(data: dict) -> Mention:
    return Mention(
        mention_id=data["mention_id"],
        chunk_id=data["chunk_id"],
        document_id=data["document_id"],
        country=data["country"],
        surface_text=data["surface_text"],
        char_start=data["char_start"],
        char_end=data["char_end"],
        entity_category=data["entity_category"],
        entity_sub_category=data["entity_sub_category"],
        processing_mode=data["processing_mode"],
        mention_kind=data["mention_kind"],
        description=data["description"],
        confidence=data["confidence"],
        reason_code=data["reason_code"],
        provenance=_prov_from(data["provenance"]),
        administrative_level=data.get("administrative_level"),
        candidate_concept_id=data.get("candidate_concept_id"),
    )


def _mapping_from(data: dict) -> MentionMapping:
    return MentionMapping(
        mention_id=data["mention_id"],
        status=data["status"],
        confidence=data["confidence"],
        evidence_basis=data["evidence_basis"],
        memory_version=data["memory_version"],
        provenance=_prov_from(data["provenance"]),
        canonical_entity_id=data.get("canonical_entity_id"),
    )


def _entity_from(data: dict) -> CanonicalEntity:
    return CanonicalEntity(
        entity_id=data["entity_id"],
        canonical_name=data["canonical_name"],
        entity_category=data["entity_category"],
        entity_sub_category=data["entity_sub_category"],
        processing_mode=data["processing_mode"],
        node_origin=data["node_origin"],
        aliases=tuple(data.get("aliases") or ()),
        description=data.get("description") or "",
        status=data["status"],
        source_mention_ids=tuple(data.get("source_mention_ids") or ()),
        source_chunk_ids=tuple(data.get("source_chunk_ids") or ()),
        memory_version=data.get("memory_version") or "",
        provenance=_prov_from(data["provenance"]),
        country=data.get("country"),
        administrative_level=data.get("administrative_level"),
    )


def _triple_from(data: dict) -> RelationshipTriple:
    return RelationshipTriple(
        relationship_id=data["relationship_id"],
        subject_entity_id=data["subject_entity_id"],
        predicate=data["predicate"],
        object_entity_id=data["object_entity_id"],
        source_chunk_id=data["source_chunk_id"],
        document_id=data["document_id"],
        excerpt=data["excerpt"],
        confidence=data["confidence"],
        status=data["status"],
        provenance=_prov_from(data["provenance"]),
    )


def _replacement_from(data: dict) -> Replacement:
    return Replacement(
        original_start=data["original_start"],
        original_end=data["original_end"],
        original_surface=data["original_surface"],
        canonical_entity_id=data["canonical_entity_id"],
        canonical_name=data["canonical_name"],
        replacement_text=data["replacement_text"],
    )


def _mini_ontology() -> Ontology:
    """Small ontology covering actor institutions used by Stage A fixtures."""
    return Ontology(
        rows=(
            OntologyRow(
                entity_category=CAT_ACTOR,
                entity_sub_category=SUB_INSTITUTION,
                entity="Ministry",
                optional_labels="",
                optional_definition="",
                processing_mode="identity",
            ),
            OntologyRow(
                entity_category=CAT_ACTOR,
                entity_sub_category=SUB_INSTITUTION,
                entity="Directorate",
                optional_labels="",
                optional_definition="",
                processing_mode="identity",
            ),
            OntologyRow(
                entity_category=CAT_CONCEPT,
                entity_sub_category="Lifecycle delivery",
                entity="Planning",
                optional_labels="",
                optional_definition="",
                processing_mode="controlled",
            ),
        ),
        fingerprint="fixture-ontology-fp",
        path=Path("."),
    )


def _empty_memory(*, country: str, document_id: str) -> IdentityMemory:
    return IdentityMemory(
        country=country,
        document_id=document_id,
        entity_category=CAT_ACTOR,
        processing_mode="identity",
        ontology_fingerprint="fake-ontology-fp",
        prompt_fingerprint="fake-stage-b-fp",
        model="fake-model",
        reasoning_effort="medium",
        version="v0",
        entities=(),
        after_chunk_id=None,
    )


# ---------------------------------------------------------------------------
# Prompt / locale inspection (no model calls)
# ---------------------------------------------------------------------------


def test_stage_prompt_files_have_no_hard_coded_country_names() -> None:
    pattern = re.compile("|".join(re.escape(t) for t in FORBIDDEN_REGION_TERMS))
    scanned = 0
    for directory in STAGE_PROMPT_DIRS:
        assert directory.is_dir(), f"missing stage prompt directory: {directory}"
        for path in sorted(directory.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            scanned += 1
            match = pattern.search(text)
            assert match is None, (
                f"stage prompt {path.relative_to(REPO_ROOT)} hard-codes "
                f"{match.group(0)!r}"
            )
    assert scanned >= 10


def test_locale_swap_is_component_path_not_stage_rewrite() -> None:
    registry = load_registry(REPO_ROOT)
    actors = registry["linkkg.stage_a.actors"]
    assert actors.file == "linkkg/stage_a_ner/actors_v002.md"
    assert any(c.startswith("linkkg/locales/") for c in actors.components)

    profile = load_project_profile(REPO_ROOT / "assets/prompts/linkkg/project/rsrs_profile.yml")
    assert profile.locale_component == "linkkg/locales/fr_v001.md"

    # Swapping locale is a path substitution on the profile / registry component
    # list — the reusable Stage A file path does not change.
    swapped_components = tuple(
        "linkkg/locales/en_v001.md" if c.startswith("linkkg/locales/") else c
        for c in actors.components
    )
    assert actors.file == "linkkg/stage_a_ner/actors_v002.md"
    assert "linkkg/locales/en_v001.md" in swapped_components
    assert "linkkg/locales/fr_v001.md" not in swapped_components
    assert profile.locale_component != "linkkg/locales/en_v001.md"
    swapped_profile = ProjectProfile.from_mapping(
        {
            "project_name": profile.project_name,
            "source_language": "en",
            "output_language": "en",
            "locale_component": "linkkg/locales/en_v001.md",
            "administrative_levels": list(profile.administrative_levels),
        }
    )
    assert swapped_profile.locale_component == "linkkg/locales/en_v001.md"


def test_project_profile_empty_has_no_regional_python_defaults() -> None:
    bare = ProjectProfile()
    assert bare.source_language == ""
    assert bare.output_language == ""
    assert bare.locale_component is None
    assert bare.project_name == ""
    assert bare.administrative_levels == ()


# ---------------------------------------------------------------------------
# Compose Stages A–C + graph from fixtures
# ---------------------------------------------------------------------------


def test_compose_french_fixture_through_stages_and_gold_projection() -> None:
    chunk = _load_json(CHUNKS / "french_institutional.json")
    stage_a = _load_json(FAKE / "stage_a_actors.json")
    stage_b = _load_json(FAKE / "stage_b_map.json")
    stage_c = _load_json(FAKE / "stage_c_ledger.json")
    graph = _load_json(FAKE / "graph_triples.json")

    ontology = _mini_ontology()
    profile = ProjectProfile(
        administrative_levels=("national", "regional"),
        source_language="fr",
        output_language="fr",
        locale_component="linkkg/locales/fr_v001.md",
        project_name="fixture-demo",
    )
    req = build_stage_a_request(
        chunk=chunk,
        entity_category=CAT_ACTOR,
        ontology=ontology,
        project_profile=profile,
        provenance_base=build_provenance(
            prompt_id="base",
            prompt_fingerprint="pf",
            model="fake-model",
            reasoning_effort="low",
            ontology_fingerprint=ontology.fingerprint,
        ),
    )
    assert req.prompt_id == "linkkg.stage_a.actors"
    assert req.user_payload["passages"] == [
        {"chunk_id": chunk["chunk_id"], "chunk_text": chunk["chunk_text"]}
    ]
    assert req.chunk_id == chunk["chunk_id"]

    mentions = [_mention_from(m) for m in stage_a["mentions"]]
    validated = validate_mentions(mentions, chunk["chunk_text"], ontology)
    assert len(validated) == 3
    assert all(
        m.surface_text == chunk["chunk_text"][m.char_start : m.char_end]
        for m in validated
    )

    deduped = dedupe_overlap_mentions(validated)
    assert len(deduped) == 3

    mappings = [_mapping_from(m) for m in stage_b["mappings"]]
    entities = [_entity_from(e) for e in stage_b["entities"]]
    unresolved = [m for m in mappings if m.status == "unresolved"]
    assert len(unresolved) == 1
    assert unresolved[0].mention_id == mention_id(
        chunk["chunk_id"], 110, 130, "Office régional Zeta"
    )
    assert mapping_canonical_id(unresolved[0]) is None

    memory = update_memory(
        _empty_memory(country=chunk["country"], document_id=chunk["document_id"]),
        mappings,
        entities,
        after_chunk_id=chunk["chunk_id"],
    )
    assert len(memory.entities) == 2
    assert all(e.entity_id != unresolved[0].mention_id for e in memory.entities)
    stored_ids = {e.entity_id for e in memory.entities}
    assert "120957d7f51f4301301563c3" in stored_ids
    assert "658fe2967c42854690789b93" in stored_ids

    full_ontology = load_ontology(REPO_ROOT)
    planning_id = normalize_concept(
        "Planning",
        ontology=full_ontology,
        category=CAT_CONCEPT,
    )
    assert planning_id == concept_entity_id(CAT_CONCEPT, "Planning")
    assert planning_id == "3b31ede6f3857de46790ec59"

    ledger = [_replacement_from(r) for r in stage_c["replacements"]]
    resolved = apply_replacement_ledger(chunk["chunk_text"], ledger)
    assert "Ministère de l'Éducation nationale" in resolved
    assert "planification" in resolved
    ok, reason = check_fidelity(chunk["chunk_text"], resolved, ledger, mappings)
    assert ok is True, reason
    assert stage_c["unresolved_mention_ids"] == [unresolved[0].mention_id]

    seeded = seed_controlled_concepts(
        full_ontology,
        provenance=build_provenance(
            prompt_id="linkkg.graph.extract",
            prompt_fingerprint="fake-graph-fp",
            model="fake-model",
            reasoning_effort="medium",
            ontology_fingerprint=full_ontology.fingerprint,
        ),
    )
    entity_index = {e.entity_id: e for e in memory.entities}
    entity_index.update({e.entity_id: e for e in seeded})
    predicates = load_predicates(REPO_ROOT)
    triples = [_triple_from(t) for t in graph["triples"]]
    for triple in triples:
        valid, why = validate_triple(
            triple,
            entities=entity_index,
            predicates=predicates,
        )
        assert valid is True, why
        gold_rel = project_gold_relationship(triple)
        assert gold_rel["predicate"] == triple.predicate
        assert gold_rel["subject_entity_id"] == triple.subject_entity_id

    for ent in memory.entities:
        gold = project_gold_entity(ent)
        assert gold["entity_id"] == ent.entity_id
        assert gold["canonical_name"] == ent.canonical_name
        assert "schema_category" in gold
        assert "country" in gold


def test_english_and_french_chunks_share_same_stage_a_api() -> None:
    """French and English fixtures exercise the same API; no regional defaults."""
    french = _load_json(CHUNKS / "french_institutional.json")
    english = _load_json(CHUNKS / "english_institutional.json")
    ontology = _mini_ontology()
    # Explicit empty/neutral profile — not West-African silent defaults.
    profile = ProjectProfile()
    assert profile.locale_component is None
    assert profile.source_language == ""

    for chunk in (french, english):
        req = build_stage_a_request(
            chunk=chunk,
            entity_category=CAT_ACTOR,
            ontology=ontology,
            project_profile=profile,
            provenance_base=build_provenance(
                prompt_id="base",
                prompt_fingerprint="pf",
                model="fake-model",
                reasoning_effort="low",
            ),
        )
        assert req.prompt_id == "linkkg.stage_a.actors"
        assert req.chunk_id == chunk["chunk_id"]
        assert req.user_payload["passages"] == [
        {"chunk_id": chunk["chunk_id"], "chunk_text": chunk["chunk_text"]}
    ]
        # The locale lives in the prompt components, not in the payload.
        assert "locale_component" not in req.user_payload

    assert french["country"] == "FR"
    assert english["country"] == "US"
    assert "MEN" in french["chunk_text"]
    assert "State Department of Education" in english["chunk_text"]


def test_spreadsheet_chunk_preserves_sheet_metadata() -> None:
    chunk = _load_json(CHUNKS / "spreadsheet_rows.json")
    assert chunk["sheet_name"] == "Budget_Lines"
    assert chunk["row_range"] == "12:14"
    ontology = _mini_ontology()
    req = build_stage_a_request(
        chunk=chunk,
        entity_category=CAT_ACTOR,
        ontology=ontology,
        project_profile=ProjectProfile(source_language="en", output_language="en"),
        provenance_base=build_provenance(
            prompt_id="base",
            prompt_fingerprint="pf",
            model="fake-model",
            reasoning_effort="low",
        ),
    )
    assert req.user_payload["passages"] == [
        {"chunk_id": chunk["chunk_id"], "chunk_text": chunk["chunk_text"]}
    ]
    assert "Budget line 4210" in chunk["chunk_text"]


def test_overlap_pair_keeps_distinct_document_positions() -> None:
    pair = _load_json(CHUNKS / "overlap_pair.json")
    assert pair["overlap_chars"] >= 240
    a, b = pair["chunks"]
    start_b = b["chunk_char_start"]
    shared = a["chunk_text"][start_b:]
    assert len(shared) == pair["overlap_chars"]
    assert b["chunk_text"].startswith(shared)

    surface = pair["shared_surface"]
    abs_mentions = []
    for abs_m in pair["document_absolute_mentions"]:
        start = abs_m["char_start"]
        end = abs_m["char_end"]
        assert abs_m["surface_text"] == surface
        mid = mention_id("doc-ov-shared", start, end, surface)
        abs_mentions.append(
            Mention(
                mention_id=mid,
                chunk_id="doc-ov-shared",
                document_id=pair["document_id"],
                country=pair["country"],
                surface_text=surface,
                char_start=start,
                char_end=end,
                entity_category=CAT_ACTOR,
                entity_sub_category=SUB_INSTITUTION,
                processing_mode="identity",
                mention_kind="full_proper_name",
                description="overlap fixture",
                confidence=0.9,
                reason_code="exact_name",
                provenance=build_provenance(
                    prompt_id="linkkg.stage_a.actors",
                    prompt_fingerprint="pf",
                    model="fake-model",
                    reasoning_effort="low",
                ),
            )
        )

    # Same surface at two absolute document positions stays distinct.
    kept = dedupe_overlap_mentions(abs_mentions)
    assert len(kept) == 2
    offsets = {(m.char_start, m.char_end) for m in kept}
    assert offsets == {(84, 120), (354, 390)}

    # Duplicate extraction of the overlap occurrence (same absolute span) collapses.
    dup_overlap = [
        abs_mentions[0],
        Mention(
            mention_id=mention_id("doc-ov-shared", 84, 120, surface),
            chunk_id="doc-ov-shared",
            document_id=pair["document_id"],
            country=pair["country"],
            surface_text=surface,
            char_start=84,
            char_end=120,
            entity_category=CAT_ACTOR,
            entity_sub_category=SUB_INSTITUTION,
            processing_mode="identity",
            mention_kind="full_proper_name",
            description="duplicate from second chunk",
            confidence=0.8,
            reason_code="exact_name",
            provenance=build_provenance(
                prompt_id="linkkg.stage_a.actors",
                prompt_fingerprint="pf",
                model="fake-model",
                reasoning_effort="low",
            ),
        ),
        abs_mentions[1],
    ]
    collapsed = dedupe_overlap_mentions(dup_overlap)
    assert len(collapsed) == 2
    assert collapsed[0].confidence == 0.9


def test_unknown_institution_surface_remains_unresolved() -> None:
    stage_b = _load_json(FAKE / "stage_b_map.json")
    mappings = [_mapping_from(m) for m in stage_b["mappings"]]
    unresolved = next(m for m in mappings if m.status == "unresolved")
    assert unresolved.canonical_entity_id is None
    assert mapping_canonical_id(unresolved) is None

    memory = update_memory(
        _empty_memory(country="FR", document_id="doc-fr-decree-001"),
        [unresolved],
        [],
        after_chunk_id="chunk-fr-inst-001",
    )
    # Unresolved mapping must not invent or attach a canonical entity.
    assert memory.entities == ()
