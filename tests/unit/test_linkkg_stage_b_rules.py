"""Tests for Stage B local rules, the shortlist, and the registry fallback."""

from __future__ import annotations

from pathlib import Path

from linkkg_fakes import (
    ACTOR,
    STREAM_DEFAULTS,
    SUB_BODY,
    SUB_ROLE,
    CountingCaller,
    make_entity,
    mention_row,
)

from rsrs.linkkg.name_match import (
    acronym_key,
    build_acronym_index,
    find_glossary_definitions,
    find_inline_definitions,
    is_generic_phrase,
    name_key,
    needs_document_scope,
    stable_entity_id,
)
from rsrs.linkkg.ontology import load_ontology
from rsrs.linkkg.records import CanonicalEntity
from rsrs.linkkg.stage_b import (
    map_category_stream,
    update_memory,
)

REPO_ROOT = Path(__file__).resolve().parents[2]

CADDE_FULL = "Cellule d'Appui à la Décentralisation/Déconcentration de l'Éducation"
INLINE_CHUNK = (
    "Il est créé la Cellule d'Appui à la Décentralisation/Déconcentration "
    "de l'Education (CAD/DE). La CAD/DE est placée auprès du ministre."
)
GLOSSARY_CHUNK = (
    "Sigles et abréviations\n"
    "| Sigle | Signification |\n|---|---|\n"
    f"| CADDE | {CADDE_FULL} |\n"
)
LATER_CHUNK = "Le rapport de la CADDE est publié."
OLD_TITLE_CHUNK = (
    "Le décret de 2001 a créé la Cellule d'Appui à la Décentralisation "
    "et à la Déconcentration de l'Éducation."
)


def _run(mentions_by_chunk, texts, *, caller, registry=(), document_id="doc-1", country="ML"):
    chunk_meta = {
        cid: {"page_start": i + 1, "chunk_char_start": 0, "chunk_text": text}
        for i, (cid, text) in enumerate(texts.items())
    }
    stats: dict = {}
    mapping, memory, debug = map_category_stream(
        document_id=document_id,
        country=country,
        entity_category=ACTOR,
        mentions_by_chunk=mentions_by_chunk,
        chunk_meta=chunk_meta,
        ontology=load_ontology(REPO_ROOT),
        caller=caller,
        country_registry=registry,
        document_chunks=[{"chunk_id": c, "chunk_text": t} for c, t in texts.items()],
        stats=stats,
        **STREAM_DEFAULTS,
    )
    return mapping, memory, stats


def _entities(memory_rows):
    import json

    return {e["entity_id"]: e for e in json.loads(memory_rows[-1]["entities_json"])}


def test_comparison_keys_ignore_case_accents_apostrophes_and_ocr_spaces() -> None:
    assert name_key("le Ministère de l’Éducation") == name_key("MINISTERE DE L ' EDUCATION")
    assert acronym_key("CAD/DE") == acronym_key("CADDE") == "CADDE"
    assert acronym_key("Ministère") == ""


def test_definitions_found_inline_and_in_markdown_and_html_glossaries() -> None:
    inline = find_inline_definitions(INLINE_CHUNK, "c1")
    assert [(d.acronym, d.source) for d in inline] == [("CAD/DE", "inline")]
    glossary = find_glossary_definitions(GLOSSARY_CHUNK, "c2")
    assert [(d.acronym, d.source) for d in glossary] == [("CADDE", "glossary")]
    html = f"<table><tr><td>CADDE</td><td>{CADDE_FULL}</td></tr></table>"
    assert [d.acronym for d in find_glossary_definitions(html, "c3")] == ["CADDE"]
    # A year in parentheses is not an acronym definition.
    assert find_inline_definitions("Le Comité national (2019) se réunit.", "c4") == []
    assert build_acronym_index([("c1", INLINE_CHUNK), ("c2", GLOSSARY_CHUNK)]).expansions("CADDE")


def test_mali_cadde_inline_and_glossary_merge_with_zero_model_calls() -> None:
    texts = {"c1": INLINE_CHUNK, "c2": GLOSSARY_CHUNK, "c3": LATER_CHUNK}
    mentions = {
        "c1": [
            mention_row("m1", "Cellule d'Appui à la Décentralisation/Déconcentration de l'Education", INLINE_CHUNK, chunk_id="c1"),
            mention_row("m2", "CAD/DE", INLINE_CHUNK, chunk_id="c1"),
        ],
        "c3": [mention_row("m3", "CADDE", LATER_CHUNK, chunk_id="c3")],
    }
    caller = CountingCaller()
    mapping, memory, stats = _run(mentions, texts, caller=caller)
    assert caller.calls == 0
    assert stats["model_calls"] == 0
    ids = {r["mention_id"]: r["canonical_entity_id"] for r in mapping}
    assert ids["m1"] == ids["m2"] == ids["m3"] is not None
    assert {r["decision_source"] for r in mapping} == {"rule"}
    entity = _entities(memory)[ids["m1"]]
    assert "CAD/DE" in entity["aliases"] and "CADDE" in entity["aliases"]


def test_mali_2001_title_stays_a_separate_entity() -> None:
    texts = {"c1": INLINE_CHUNK, "c4": OLD_TITLE_CHUNK}
    old = "Cellule d'Appui à la Décentralisation et à la Déconcentration de l'Éducation"

    def keep_separate(payload):
        return {
            "decisions": [
                {"mention_id": m["mention_id"], "choice": "new", "canonical_name": m["surface_text"], "confidence": 0.8}
                for m in payload["mentions"]
            ]
        }

    caller = CountingCaller(keep_separate)
    mentions = {
        "c1": [mention_row("m1", "Cellule d'Appui à la Décentralisation/Déconcentration de l'Education", INLINE_CHUNK, chunk_id="c1")],
        "c4": [mention_row("m4", old, OLD_TITLE_CHUNK, chunk_id="c4")],
    }
    mapping, _memory, _stats = _run(mentions, texts, caller=caller)
    ids = {r["mention_id"]: r["canonical_entity_id"] for r in mapping}
    assert ids["m1"] and ids["m4"] and ids["m1"] != ids["m4"]
    # The similar title is a shortlist case, so the model was asked once.
    assert caller.calls == 1
    assert caller.payloads[0]["mentions"][0]["candidates"][0]["id"] == ids["m1"]


def test_regional_acronym_collision_goes_to_shortlist_or_stays_unresolved() -> None:
    kayes = make_entity("e-kayes", "Direction régionale de l'Éducation de Kayes", aliases=("DRE",))
    sikasso = make_entity("e-sikasso", "Direction régionale de l'Éducation de Sikasso", aliases=("DRE",))
    text = "La DRE a transmis le rapport."
    mentions = {"c1": [mention_row("m1", "DRE", text)]}

    def decline(payload):
        return {"decisions": [{"mention_id": m["mention_id"], "choice": "unresolved"} for m in payload["mentions"]]}

    caller = CountingCaller(decline)
    mapping, _m, _s = _run(mentions, {"c1": text}, caller=caller, registry=(kayes, sikasso))
    assert caller.calls == 1
    offered = {c["id"] for c in caller.payloads[0]["mentions"][0]["candidates"]}
    assert offered == {"e-kayes", "e-sikasso"}
    assert mapping[0]["status"] == "unresolved"

    # No candidate at all: unresolved by rule, no call.
    caller2 = CountingCaller()
    mapping2, _m2, _s2 = _run(mentions, {"c1": text}, caller=caller2)
    assert caller2.calls == 0
    assert mapping2[0]["status"] == "unresolved"
    assert mapping2[0]["decision_source"] == "rule"


def test_unique_registry_acronym_joins_country_entity() -> None:
    men = make_entity("e-men", "Ministère de l'Éducation nationale", aliases=("MEN",))
    text = "Le MEN publie la circulaire."
    caller = CountingCaller()
    mapping, _m, _s = _run({"c1": [mention_row("m1", "MEN", text)]}, {"c1": text}, caller=caller, registry=(men,))
    assert caller.calls == 0
    assert mapping[0]["canonical_entity_id"] == "e-men"
    assert mapping[0]["decision_kind"] == "existing_entity"


def test_chef_de_cellule_never_matches_cellule() -> None:
    text = "La Cellule d'Appui est dirigée par le Chef de Cellule."
    mentions = {
        "c1": [
            mention_row("m1", "Cellule d'Appui", text),
            mention_row("m2", "Chef de Cellule", text, sub=SUB_ROLE, ontology_entity="Head of unit"),
        ]
    }
    caller = CountingCaller()
    mapping, _m, _s = _run(mentions, {"c1": text}, caller=caller)
    ids = {r["mention_id"]: r["canonical_entity_id"] for r in mapping}
    assert caller.calls == 0
    assert ids["m1"] and ids["m2"] and ids["m1"] != ids["m2"]


def test_generic_phrase_uses_shortlist_and_needs_candidates() -> None:
    assert is_generic_phrase("la Direction")
    assert not is_generic_phrase("Direction nationale de l'Éducation")
    known = make_entity("e-dfm", "Direction des Finances et du Matériel")
    text = "Voir la Direction qui transmet le budget."
    mentions = {"c1": [mention_row("m1", "la Direction", text)]}

    def decline(payload):
        return {"decisions": [{"mention_id": m["mention_id"], "choice": "unresolved"} for m in payload["mentions"]]}

    caller = CountingCaller(decline)
    mapping, _m, _s = _run(mentions, {"c1": text}, caller=caller, registry=(known,))
    assert caller.calls == 1
    assert mapping[0]["status"] == "unresolved"
    caller2 = CountingCaller()
    mapping2, _m2, _s2 = _run(mentions, {"c1": text}, caller=caller2)
    assert caller2.calls == 0
    assert mapping2[0]["status"] == "unresolved"


def test_all_local_group_makes_zero_calls_and_keeps_stream_order() -> None:
    t1 = "Le Ministère de l'Éducation nationale décide."
    t2 = "La Direction des Statistiques publie."
    caller = CountingCaller()
    mentions = {
        "c2": [mention_row("m2", "Direction des Statistiques", t2, chunk_id="c2")],
        "c1": [mention_row("m1", "Ministère de l'Éducation nationale", t1, chunk_id="c1")],
    }
    mapping, memory, stats = _run(mentions, {"c1": t1, "c2": t2}, caller=caller)
    assert caller.calls == 0 and stats["model_calls"] == 0
    assert [r["chunk_id"] for r in mapping] == ["c1", "c2"]
    assert [r["after_chunk_id"] for r in memory] == ["c1", "c2"]


def test_full_registry_fallback_makes_one_wider_retry() -> None:
    registry = [
        make_entity(f"e-{i:02d}", f"Direction régionale de l'Éducation de Ville{i:02d}")
        for i in range(30)
    ]
    text = "La direction régionale de l'éducation de Ville07 transmet."
    # A near-duplicate of a registry name forces a shortlist.
    mentions = {"c1": [mention_row("m1", "direction régionale de l'éducation de Ville07", text)]}
    seen_modes: list[bool] = []

    def answer(payload):
        seen_modes.append(payload["registry_search"])
        if not payload["registry_search"]:
            return {"decisions": [{"mention_id": payload["mentions"][0]["mention_id"], "choice": "search_registry"}]}
        cands = payload["mentions"][0]["candidates"]
        assert 5 < len(cands) <= 25
        return {
            "decisions": [
                {"mention_id": payload["mentions"][0]["mention_id"], "choice": "existing", "entity_id": cands[0]["id"], "confidence": 0.8}
            ]
        }

    caller = CountingCaller(answer)
    mapping, _m, stats = _run(mentions, {"c1": text}, caller=caller, registry=registry)
    # The exact name matched one registry entity, so rules settled it first.
    assert mapping[0]["canonical_entity_id"] == "e-07"
    assert caller.calls == 0

    # A mention that is only similar goes to the model, and may ask for a search.
    text2 = "La direction régionale de l'éducation de Ville7 transmet."
    mentions2 = {"c1": [mention_row("m1", "direction régionale de l'éducation de Ville7", text2)]}
    caller2 = CountingCaller(answer)
    mapping2, _m2, _s2 = _run(mentions2, {"c1": text2}, caller=caller2, registry=registry)
    assert seen_modes == [False, True]
    assert caller2.calls == 2
    assert mapping2[0]["status"] == "mapped"
    assert mapping2[0]["decision_source"] == "model"


def test_model_cannot_pick_an_entity_that_was_not_offered() -> None:
    known = make_entity("e-1", "Direction des Finances et du Matériel")
    text = "Voir la Direction qui transmet."
    mentions = {"c1": [mention_row("m1", "la Direction", text)]}

    def bad(payload):
        return {"decisions": [{"mention_id": "m1", "choice": "existing", "entity_id": "not-offered"}]}

    mapping, _m, _s = _run(mentions, {"c1": text}, caller=CountingCaller(bad), registry=(known,))
    assert mapping[0]["status"] == "unresolved"


def test_stable_ids_and_document_scope() -> None:
    a = stable_entity_id(country="ML", entity_category=ACTOR, bucket="body", full_name="le Ministère de l’Éducation")
    b = stable_entity_id(country="ML", entity_category=ACTOR, bucket="body", full_name="Ministère de l'Education")
    c = stable_entity_id(country="NE", entity_category=ACTOR, bucket="body", full_name="Ministère de l'Education")
    assert a == b and a != c
    assert needs_document_scope("la Direction régionale de l'Éducation")
    assert not needs_document_scope("Direction régionale de l'Éducation de Kayes")

    text = "La Direction régionale de l'Éducation prépare le plan."
    mentions = {"c1": [mention_row("m1", "Direction régionale de l'Éducation", text)]}
    one, _m, _s = _run(mentions, {"c1": text}, caller=CountingCaller(), document_id="doc-a")
    two, _m2, _s2 = _run(mentions, {"c1": text}, caller=CountingCaller(), document_id="doc-b")
    assert one[0]["canonical_entity_id"] != two[0]["canonical_entity_id"]

    kayes = "La Direction régionale de l'Éducation de Kayes prépare le plan."
    mk = {"c1": [mention_row("m1", "Direction régionale de l'Éducation de Kayes", kayes)]}
    one, _m, _s = _run(mk, {"c1": kayes}, caller=CountingCaller(), document_id="doc-a")
    two, _m2, _s2 = _run(mk, {"c1": kayes}, caller=CountingCaller(), document_id="doc-b")
    assert one[0]["canonical_entity_id"] == two[0]["canonical_entity_id"]


def _entity(name: str, eid: str = "e1") -> CanonicalEntity:
    return make_entity(eid, name)


def test_plural_heuristic_keeps_names_printed_in_the_source() -> None:
    from rsrs.linkkg.records import IdentityMemory

    empty = IdentityMemory(
        country="ML", document_id="d", entity_category=ACTOR, processing_mode="identity",
        ontology_fingerprint="of", prompt_fingerprint="pf", model="m", reasoning_effort="low", version="",
    )
    real = "Ministère de l'Éducation et de l'Alphabétisation"
    source = [f"Le {real} publie un arrêté."]
    kept = update_memory(empty, [], [_entity(real)], after_chunk_id="c1", source_texts=source)
    assert [e.canonical_name for e in kept.entities] == [real]
    # Without a source passage that prints it, the joined name is still dropped.
    dropped = update_memory(empty, [], [_entity("Direction A / Direction B")], after_chunk_id="c1", source_texts=["autre texte"])
    assert dropped.entities == ()
