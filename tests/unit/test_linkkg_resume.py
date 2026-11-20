"""Resume and reuse tests for Stage B (and the response store behind it)."""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from linkkg_fakes import ACTOR, CountingCaller, make_entity, mention_row

from rsrs.linkkg.ontology import load_ontology
from rsrs.linkkg.responses import InMemoryResponseStore
from rsrs.linkkg.stage_b_run import StageBDocument, run_stage_b

REPO_ROOT = Path(__file__).resolve().parents[2]
ONTOLOGY = load_ontology(REPO_ROOT)
PROMPTS = {"linkkg.stage_b.actors": ("Return JSON.", "pf")}

T1 = "Voir la Direction qui transmet le budget."
T2 = "Plus loin, la Direction signe le rapport."


def _memory_row(entities, *, document_id="other", country="ML") -> dict:
    return {
        "document_id": document_id,
        "country": country,
        "entity_category": ACTOR,
        "memory_version": "mv1",
        "entities_json": json.dumps([asdict(e) for e in entities], ensure_ascii=False),
    }


def _document(step=2) -> StageBDocument:
    return StageBDocument(
        document_id="d1",
        country="ML",
        step_number=step,
        chunks=[
            {"chunk_id": "c1", "chunk_text": T1, "page_start": 1, "chunk_char_start": 0},
            {"chunk_id": "c2", "chunk_text": T2, "page_start": 1, "chunk_char_start": 100},
        ],
        mentions=[
            mention_row("m1", "la Direction", T1, chunk_id="c1"),
            mention_row("m2", "la Direction", T2, chunk_id="c2"),
        ],
    )


def _run(caller, store, *, registry_entities=(), completion=(), doc=None):
    return run_stage_b(
        [doc or _document()],
        ontology=ONTOLOGY,
        category_numbers=("1", "2", "3", "6"),
        categories=[ACTOR],
        prompts=PROMPTS,
        inner_caller=caller,
        store=store,
        model="test-model",
        reasoning_effort="low",
        memory_rows_for_registry=[_memory_row(list(registry_entities))] if registry_entities else [],
        completion_rows=completion,
        workers=1,
    )


def _decline(payload):
    return {
        "decisions": [
            {"mention_id": m["mention_id"], "choice": "unresolved"} for m in payload["mentions"]
        ]
    }


def test_identical_rerun_uses_saved_answers_and_makes_zero_calls() -> None:
    store = InMemoryResponseStore()
    registry = [make_entity("e-dfm", "Direction des Finances et du Matériel")]
    first = CountingCaller(_decline)
    r1 = _run(first, store, registry_entities=registry)
    assert first.calls == 2
    assert r1.model_calls == 2 and "d1" in r1.mapping_rows

    second = CountingCaller(_decline)
    r2 = _run(second, store, registry_entities=registry)
    assert second.calls == 0
    assert r2.model_calls == 0 and r2.call_stats.reused == 2
    assert [m["status"] for m in r2.mapping_rows["d1"]] == [m["status"] for m in r1.mapping_rows["d1"]]


def test_completion_row_skips_the_document_with_no_work() -> None:
    store = InMemoryResponseStore()
    caller = CountingCaller(_decline)
    registry = [make_entity("e-dfm", "Direction des Finances et du Matériel")]
    r1 = _run(caller, store, registry_entities=registry)
    done = list(r1.completion_rows.values())
    assert done[0]["status"] == "complete"
    again = CountingCaller(_decline)
    r2 = _run(again, store, registry_entities=registry, completion=done)
    assert r2.skipped_complete == ["d1"]
    assert again.calls == 0 and not r2.mapping_rows

    # A changed registry changes the version key, so the document is pending again.
    other = [make_entity("e-other", "Direction des Ressources Humaines")]
    r3 = _run(CountingCaller(_decline), store, registry_entities=other, completion=done)
    assert r3.skipped_complete == []


def test_interrupted_run_keeps_saved_answers() -> None:
    store = InMemoryResponseStore()
    registry = [make_entity("e-dfm", "Direction des Finances et du Matériel")]

    class Dies(CountingCaller):
        def complete_raw(self, *a, **k):
            if self.calls >= 1:
                raise RuntimeError("endpoint down")
            return super().complete_raw(*a, **k)

    broken = Dies(_decline)
    r1 = _run(broken, store, registry_entities=registry)
    assert "d1" in r1.blocked and "d1" not in r1.mapping_rows
    assert len(store) >= 1  # the first answer was kept

    healthy = CountingCaller(_decline)
    r2 = _run(healthy, store, registry_entities=registry)
    assert healthy.calls == 1  # only the missing chunk is asked
    assert "d1" in r2.mapping_rows


def test_changed_upstream_decision_invalidates_later_chunks() -> None:
    store = InMemoryResponseStore()
    first_registry = [make_entity("e-dfm", "Direction des Finances et du Matériel")]
    a = CountingCaller(_decline)
    _run(a, store, registry_entities=first_registry)
    assert a.calls == 2

    # Another document adds a body. The first chunk now gets a different
    # shortlist, so its saved answer no longer matches. The second chunk
    # follows, because its request holds the memory that came from the first.
    wider = first_registry + [make_entity("e-drh", "Direction des Ressources Humaines")]
    b = CountingCaller(_decline)
    r = _run(b, store, registry_entities=wider)
    assert b.calls == 2
    assert r.call_stats.reused == 0


def test_bad_step_blocks_the_document_without_calls() -> None:
    caller = CountingCaller(_decline)
    r = _run(caller, InMemoryResponseStore(), doc=_document(step=7))
    assert caller.calls == 0
    assert "d1" in r.blocked and "not supported" in r.blocked["d1"][0]


# -- Stage A packed requests: publication and reuse -----------------------------

from linkkg_fakes import (  # noqa: E402
    MINISTRY_TEXT,
    packed_answer,
    run_stage_a_calls,
    stage_a_chunks,
    stage_a_jobs,
)
from rsrs.linkkg.provenance import build_provenance  # noqa: E402
from rsrs.linkkg.stage_a_run import collect_stage_a  # noqa: E402


def _every_chunk_names_the_ministry(job):
    return packed_answer(job, {cid: [MINISTRY_TEXT] for cid in job.chunk_ids})


def _provenance_for_job(job):
    return build_provenance(prompt_id=job.request.prompt_id, prompt_fingerprint="pf")


def _publish(collected, published: dict) -> dict:
    """Mimic notebook 06a. Only ready documents replace their rows."""
    for document_id, mentions in collected.mentions_by_document.items():
        published[document_id] = [m.mention_id for m in mentions]
    return published


def test_failed_pack_blocks_its_document_and_keeps_previous_rows() -> None:
    chunks = stage_a_chunks("d1", 9) + stage_a_chunks("d2", 4)
    jobs, _, onto = stage_a_jobs(chunks)
    store = InMemoryResponseStore()
    second_pack_of_d1 = next(j for j in jobs if j.chunk_ids[0] == "d1-c4")
    calls, _ = run_stage_a_calls(
        jobs,
        store,
        _every_chunk_names_the_ministry,
        fail=lambda job: job.request_key == second_pack_of_d1.request_key,
    )
    assert calls == 4  # three packs for d1 and one for d2
    published = {"d1": ["old-row"], "d2": ["old-d2-row"]}
    collected = collect_stage_a(jobs, store, onto, provenance_for_job=_provenance_for_job)
    _publish(collected, published)
    assert collected.expected_units == {"d1": 3, "d2": 1}
    assert collected.done_units == {"d1": 2, "d2": 1}
    assert collected.blocked == {"d1": [second_pack_of_d1.request_key]}
    assert "d1" not in collected.mentions_by_document
    assert published["d1"] == ["old-row"]  # previous published rows survive
    assert published["d2"] != ["old-d2-row"] and len(published["d2"]) == 4

    # The failed pack is retried as one unit. Nothing else is called again.
    calls_again, reused = run_stage_a_calls(jobs, store, _every_chunk_names_the_ministry)
    assert calls_again == 1 and reused == 3
    collected2 = collect_stage_a(jobs, store, onto, provenance_for_job=_provenance_for_job)
    assert not collected2.blocked and len(collected2.mentions_by_document["d1"]) == 9


def test_unusable_pack_answer_is_retried_as_one_unit() -> None:
    jobs, _, onto = stage_a_jobs(stage_a_chunks("d1", 4))
    store = InMemoryResponseStore()

    def drops_a_passage(job):
        answer = _every_chunk_names_the_ministry(job)
        answer["passages"].pop()
        return answer

    calls, _ = run_stage_a_calls(jobs, store, drops_a_passage)
    assert calls == 1
    collected = collect_stage_a(jobs, store, onto, provenance_for_job=_provenance_for_job)
    assert collected.blocked and "d1" not in collected.mentions_by_document
    calls2, reused2 = run_stage_a_calls(jobs, store, _every_chunk_names_the_ministry)
    assert (calls2, reused2) == (1, 0)


def test_four_empty_passage_results_publish_an_empty_document() -> None:
    jobs, _, onto = stage_a_jobs(stage_a_chunks("d1", 4))
    store = InMemoryResponseStore()
    run_stage_a_calls(jobs, store, lambda job: packed_answer(job))
    collected = collect_stage_a(jobs, store, onto, provenance_for_job=_provenance_for_job)
    assert collected.mentions_by_document == {"d1": []}
    assert not collected.blocked


def test_identical_rerun_makes_zero_stage_a_model_calls() -> None:
    chunks = stage_a_chunks("d1", 9) + stage_a_chunks("d2", 3)
    store = InMemoryResponseStore()
    jobs, _, _ = stage_a_jobs(chunks)
    calls, reused = run_stage_a_calls(jobs, store, _every_chunk_names_the_ministry)
    assert (calls, reused) == (4, 0)
    jobs_again, _, _ = stage_a_jobs(chunks)
    calls2, reused2 = run_stage_a_calls(jobs_again, store, _every_chunk_names_the_ministry)
    assert (calls2, reused2) == (0, 4)


def test_changing_one_chunk_invalidates_only_its_pack() -> None:
    chunks = stage_a_chunks("d1", 9)
    store = InMemoryResponseStore()
    jobs, _, _ = stage_a_jobs(chunks)
    run_stage_a_calls(jobs, store, _every_chunk_names_the_ministry)

    changed = [dict(c) for c in chunks]
    changed[5]["chunk_text"] += " Une phrase de plus."  # chunk d1-c5 sits in pack 2
    new_jobs, _, _ = stage_a_jobs(changed)
    old_keys = [j.request_key for j in jobs]
    new_keys = [j.request_key for j in new_jobs]
    assert new_keys[0] == old_keys[0] and new_keys[2] == old_keys[2]
    assert new_keys[1] != old_keys[1]

    calls, reused = run_stage_a_calls(new_jobs, store, _every_chunk_names_the_ministry)
    assert (calls, reused) == (1, 2)


def test_request_key_changes_with_model_and_step() -> None:
    chunks = stage_a_chunks("d1", 4)
    base, _, _ = stage_a_jobs(chunks)
    other_model, _, _ = stage_a_jobs(chunks, model="other-model")
    other_step, _, _ = stage_a_jobs(stage_a_chunks("d1", 4, step=3))
    assert base[0].request_key != other_model[0].request_key
    assert base[0].request_key != other_step[0].request_key
