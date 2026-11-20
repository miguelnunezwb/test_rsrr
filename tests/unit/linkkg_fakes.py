"""Shared fakes for LINK-KG unit tests.

``CountingCaller`` stands in for a model. It counts calls, keeps every request,
and answers with a scripted function. Tests use it to prove that a stage made
zero model calls, or exactly the calls they expect.
"""

from __future__ import annotations

import json
from typing import Any, Callable, Optional

from rsrs.linkkg.provenance import build_provenance
from rsrs.linkkg.records import CanonicalEntity
from rsrs.linkkg.responses import RawResult

ACTOR = "1. Institutional Actor"
SUB_BODY = "Institution or public body"
SUB_ROLE = "Individual role"


def provenance():
    """Return a small provenance record for fixtures."""
    return build_provenance(
        prompt_id="linkkg.stage_b.actors",
        prompt_fingerprint="pf",
        ontology_fingerprint="of",
        model="test-model",
        reasoning_effort="low",
        input_table_version="v0",
    )


def make_entity(
    entity_id: str,
    name: str,
    *,
    aliases: tuple[str, ...] = (),
    sub: str = SUB_BODY,
    category: str = ACTOR,
    country: Optional[str] = "ML",
) -> CanonicalEntity:
    """Build a canonical entity for a registry fixture."""
    return CanonicalEntity(
        entity_id=entity_id,
        canonical_name=name,
        entity_category=category,
        entity_sub_category=sub,
        processing_mode="identity",
        node_origin="extracted_instance",
        aliases=aliases,
        description="",
        status="confirmed",
        source_mention_ids=(),
        source_chunk_ids=("other-doc-chunk",),
        memory_version="",
        provenance=provenance(),
        country=country,
        administrative_level=None,
    )


def mention_row(
    mention_id: str,
    surface: str,
    chunk_text: str,
    *,
    category: str = ACTOR,
    sub: str = SUB_BODY,
    ontology_entity: str = "Ministry",
    chunk_id: str = "c1",
    occurrence: int = 0,
) -> dict:
    """Build a Stage A mention row. Offsets come from the chunk text."""
    start = -1
    for _ in range(occurrence + 1):
        start = chunk_text.index(surface, start + 1)
    return {
        "mention_id": mention_id,
        "surface_text": surface,
        "char_start": start,
        "char_end": start + len(surface),
        "entity_category": category,
        "entity_sub_category": sub,
        "processing_mode": "identity",
        "mention_kind": "",
        "confidence": 0.9,
        "candidate_concept_id": None,
        "ontology_entity": ontology_entity,
        "chunk_id": chunk_id,
    }


def default_answer(payload: dict) -> dict:
    """Pick the first candidate, or say new when there are none."""
    decisions = []
    for m in payload["mentions"]:
        if m["candidates"]:
            decisions.append(
                {
                    "mention_id": m["mention_id"],
                    "choice": "existing",
                    "entity_id": m["candidates"][0]["id"],
                    "confidence": 0.8,
                    "evidence_basis": "first_candidate",
                }
            )
        else:
            decisions.append(
                {
                    "mention_id": m["mention_id"],
                    "choice": "new",
                    "canonical_name": m["surface_text"],
                    "confidence": 0.7,
                    "evidence_basis": "no_candidates",
                }
            )
    return {"decisions": decisions}


class CountingCaller:
    """A fake structured caller that counts calls and keeps every request.

    ``answer`` is a function ``payload -> dict``. The caller has
    ``complete_raw`` too, so a ``CachedCaller`` can record usage.
    """

    def __init__(self, answer: Callable[[dict], dict] = default_answer) -> None:
        self.answer = answer
        self.calls = 0
        self.payloads: list[dict] = []
        self.systems: list[str] = []

    def complete_raw(self, system: str, user: str, *, model: str, reasoning_effort: str) -> RawResult:
        self.calls += 1
        payload = json.loads(user)
        self.payloads.append(payload)
        self.systems.append(system)
        text = json.dumps(self.answer(payload), ensure_ascii=False)
        return RawResult(text=text, usage={"prompt_tokens": 10, "completion_tokens": 5})

    def complete_json(self, system: str, user: str, *, model: str, reasoning_effort: str) -> dict:
        return json.loads(self.complete_raw(system, user, model=model, reasoning_effort=reasoning_effort).text)


STREAM_DEFAULTS: dict[str, Any] = dict(
    prompt_id="linkkg.stage_b.actors",
    prompt_rendered="Return JSON.",
    prompt_fingerprint="pf",
    model="test-model",
    reasoning_effort="low",
    ontology_fingerprint="of",
    input_table_version="v0",
)


# -- Stage A packing fixtures ---------------------------------------------------

STAGE_A_HEADER = (
    "entity_category,entity_sub_category,entity,optional_labels,"
    "optional_definition,extract_step_2,extract_step_3,extract_step_4\n"
)
MINISTRY_TEXT = "le Ministère de l'Éducation nationale"


def stage_a_ontology():
    """Return a small v3 ontology. Agency is off at step 3, Director is off at step 4."""
    from pathlib import Path

    from rsrs.linkkg.ontology import parse_ontology_text

    rows = (
        "1. Institutional Actor,Body,Ministry,,,True,True,True",
        "1. Institutional Actor,Body,Agency,,,True,False,True",
        "1. Institutional Actor,Role,Director,,,True,True,False",
        "2. Governing Instrument,Law,Decree,,,True,True,True",
    )
    return parse_ontology_text(STAGE_A_HEADER + "\n".join(rows) + "\n", Path("x.csv"))


def stage_a_chunks(document_id: str, n: int, *, step: int = 2) -> list[dict]:
    """Return ``n`` ordered chunks of one document. Each text names the ministry once."""
    return [
        {
            "chunk_id": f"{document_id}-c{i}",
            "document_id": document_id,
            "country": "NE",
            "step_number": step,
            "chunk_order": i,
            "page_start": 1 + i // 3,
            "chunk_char_start": i * 100,
            "chunk_text": f"Passage {i}: {MINISTRY_TEXT} signe l'arrêté.",
        }
        for i in range(n)
    ]


def stage_a_jobs(
    chunks,
    *,
    numbers=("1",),
    pack_size: int = 4,
    ontology=None,
    model: str = "test-model",
):
    """Build packed Stage A jobs for chunks. Returns ``(jobs, plan, ontology)``."""
    from rsrs.linkkg.config import ProjectProfile
    from rsrs.linkkg.stage_a import build_stage_a_requests
    from rsrs.linkkg.stage_a_run import build_stage_a_jobs

    onto = ontology or stage_a_ontology()
    requests, plan = build_stage_a_requests(
        chunks,
        ontology=onto,
        category_numbers=list(numbers),
        project_profile=ProjectProfile(source_language="fr"),
        provenance_for=lambda pid: build_provenance(
            prompt_id=pid,
            prompt_fingerprint="pf",
            model=model,
            reasoning_effort="low",
            ontology_fingerprint="of",
            input_table_version="v0",
        ),
        pack_size=pack_size,
    )
    prompts = {r.prompt_id: f"SYSTEM {r.prompt_id}" for r in requests}
    jobs = build_stage_a_jobs(
        requests,
        rendered_prompts=prompts,
        model=model,
        reasoning_effort="low",
        ontology=onto,
        countries={c["chunk_id"]: c.get("country", "") for c in chunks},
    )
    return jobs, plan, onto


def packed_answer(job, found=None, *, ontology_type: str = "Ministry") -> dict:
    """Build a valid packed answer for a job.

    ``found`` maps a chunk id to the surfaces to return for it. A chunk id
    that is not in ``found`` is returned with an empty ``mentions`` list.
    Offsets come from each passage's own text.
    """
    found = found or {}
    passages = []
    for chunk_id in job.chunk_ids:
        text = job.chunk_texts[chunk_id]
        mentions = []
        for surface in found.get(chunk_id, []):
            start = text.index(surface)
            mentions.append(
                {
                    "surface_text": surface,
                    "char_start": start,
                    "char_end": start + len(surface),
                    "ontology_type": ontology_type,
                    "confidence": 0.9,
                }
            )
        passages.append({"chunk_id": chunk_id, "mentions": mentions})
    return {"passages": passages}


def run_stage_a_calls(jobs, store, answer, *, fail=lambda job: False) -> tuple[int, int]:
    """Run the Stage A call loop against a fake model. Returns ``(calls, reused)``.

    ``answer(job)`` returns the dict the fake model sends back. A job for
    which ``fail(job)`` is True gets a request error instead.
    """
    from rsrs.linkkg.stage_a_run import jobs_needing_calls, response_from_ai_query

    to_call, reused = jobs_needing_calls(jobs, store)
    for job in to_call:
        if fail(job):
            saved = response_from_ai_query(job, None, "endpoint error", model="test-model")
        else:
            raw = json.dumps(answer(job), ensure_ascii=False)
            saved = response_from_ai_query(job, raw, None, model="test-model")
        store.put(saved)
    return len(to_call), len(reused)
