"""Run helpers for Stage A: jobs, saved answers, parsing, and readiness.

Notebook 06a builds one :class:`StageAJob` per packed request. A pack holds
up to four adjacent chunks of one document and one category. The notebook
sends only the jobs without a saved answer to Spark ``ai_query``. Then it
reads every answer back from the response store, checks that the answer
covers every passage of the pack, and turns it into ordinary mentions.
These helpers hold that logic so it can be tested without Spark.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, MutableMapping, Optional, Sequence

from rsrs.linkkg.caller import _parse_json_content
from rsrs.linkkg.ontology import Ontology
from rsrs.linkkg.pipeline import parse_mentions_payload
from rsrs.linkkg.provenance import build_provenance
from rsrs.linkkg.records import Mention, Provenance, StageARequest
from rsrs.linkkg.responses import (
    REUSABLE_STATUSES,
    STATUS_EMPTY,
    STATUS_PARSE_FAILED,
    STATUS_REQUEST_FAILED,
    STATUS_SUCCESS,
    ResponseStore,
    StoredResponse,
    request_key,
    units_ready,
)
from rsrs.linkkg.stage_a import (
    NONE_OF_LISTED,
    PACK_FORMAT_VERSION,
    dedupe_overlap_mentions,
    locate_surface_in_chunk,
    normalize_span_text,
    validate_mentions,
)


@dataclass(frozen=True)
class StageAJob:
    """One packed Stage A model request, ready to send or to look up.

    ``prompt_text`` is the system prompt plus the user JSON, the single
    string that Spark ``ai_query`` sends. ``request_key`` identifies it.
    ``chunk_ids`` lists the pack's chunks in order. ``chunk_texts`` maps each
    chunk id to its original text, which every span is checked against.
    ``chunk_countries`` maps each chunk id to a country code.
    ``disabled_types`` names ontology types that exist in this category but
    are not enabled for the document's writing step.
    """

    request: StageARequest
    prompt_text: str
    request_key: str
    chunk_ids: tuple[str, ...] = ()
    chunk_texts: Mapping[str, str] = field(default_factory=dict)
    chunk_countries: Mapping[str, str] = field(default_factory=dict)
    disabled_types: frozenset[str] = frozenset()


def _offered_type_names(types: Mapping[str, Any]) -> set[str]:
    """Return the type names listed in a request's compact ``types`` groups."""
    names: set[str] = set()
    for entries in types.values():
        for entry in entries:
            names.add(str(entry.get("type") if isinstance(entry, Mapping) else entry))
    return names


def build_stage_a_jobs(
    requests: Sequence[StageARequest],
    *,
    rendered_prompts: Mapping[str, str],
    model: str,
    reasoning_effort: str,
    ontology: Ontology,
    countries: Optional[Mapping[str, str]] = None,
) -> list[StageAJob]:
    """Turn packed requests into jobs with prompt text and a request key.

    Takes the requests, a map from prompt id to rendered system prompt, the
    model endpoint, the reasoning effort, and the ontology. ``countries``
    maps chunk id to country code. The request key covers the ordered chunk
    ids, the full text of every chunk, the document, the step, the category,
    the ontology rows offered, the rendered prompt and its fingerprint, the
    model, the settings, and the packed-request format version.
    """
    jobs: list[StageAJob] = []
    for req in requests:
        system = rendered_prompts[req.prompt_id]
        user_json = json.dumps(req.user_payload, ensure_ascii=False)
        key = request_key(
            stage="A",
            source_content=user_json,
            step_number=req.step_number,
            selection_fingerprint=req.selection_fingerprint,
            rendered_prompt=system,
            model=model,
            settings={
                "reasoning_effort": reasoning_effort,
                "prompt_fingerprint": req.provenance.prompt_fingerprint,
                "pack_format": PACK_FORMAT_VERSION,
            },
        )
        offered = _offered_type_names(req.user_payload.get("types") or {})
        in_category = {r.entity for r in ontology.rows_for_category(req.entity_category)}
        chunk_ids = tuple(req.chunk_ids) or (req.chunk_id,)
        jobs.append(
            StageAJob(
                request=req,
                prompt_text=system + "\n\n" + user_json,
                request_key=key,
                chunk_ids=chunk_ids,
                chunk_texts={
                    str(p["chunk_id"]): str(p.get("chunk_text") or "")
                    for p in req.user_payload.get("passages") or []
                },
                chunk_countries={
                    cid: (countries or {}).get(cid, "") for cid in chunk_ids
                },
                disabled_types=frozenset(in_category - offered),
            )
        )
    return jobs


class PackedResponseError(ValueError):
    """Raised when a packed model answer cannot be used.

    The message says which rule failed, for example a missing passage, an
    unknown or repeated chunk id, or a disabled type.
    """


def _check_mention_item(item: Any, chunk_id: str, job: StageAJob) -> None:
    """Check one raw mention against its own passage. Raise if it is unusable."""
    if not isinstance(item, Mapping):
        raise PackedResponseError(f"passage {chunk_id}: a mention is not an object")
    chosen = str(item.get("ontology_type") or item.get("ontology_entity") or "").strip()
    if chosen in job.disabled_types:
        raise PackedResponseError(
            f"passage {chunk_id}: type {chosen!r} is disabled for step "
            f"{job.request.step_number}"
        )
    if chosen == NONE_OF_LISTED or not chosen:
        return  # Dropped later by validate_mentions, so the span does not matter.
    text = job.chunk_texts[chunk_id]
    surface = str(item.get("surface_text") or "")
    if locate_surface_in_chunk(surface, text) is not None:
        return  # A wrong offset with a findable surface is repaired later (span_recovered).
    # A surface that is not in its own passage is a made up phrase, a reworded phrase,
    # or a mention filed under the wrong passage. Retrying the whole pack rarely fixes
    # it. validate_mentions drops that one mention later and counts it as bad_span.
    # No wrong span can reach the table, because every span is checked against the
    # text of its own passage.


def parse_packed_response(
    raw_text: Any,
    job: StageAJob,
    *,
    defaults: Optional[Provenance] = None,
) -> dict[str, list[Mention]]:
    """Check a packed answer and parse it into mentions per passage.

    Takes the raw answer text and the job it answers. Raises
    :class:`PackedResponseError` when the answer omits an input chunk,
    returns an unknown or repeated chunk id, has the wrong shape, uses a type
    disabled for the step. A surface that is not in its own passage does not spoil
    the pack. ``validate_mentions`` drops that mention and counts it as ``bad_span``.
    Otherwise returns ``{chunk_id: [Mention, ...]}`` with one key for every
    input chunk, in input order. A passage with no mentions maps to ``[]``.
    The mentions are not span-validated yet. ``defaults`` is the provenance
    each mention starts from.
    """
    parsed = _parse_json_content(raw_text)
    passages = parsed.get("passages")
    if not isinstance(passages, list):
        raise PackedResponseError("answer has no 'passages' list")
    by_chunk: dict[str, list[Any]] = {}
    for entry in passages:
        if not isinstance(entry, Mapping):
            raise PackedResponseError("a passage result is not an object")
        chunk_id = entry.get("chunk_id")
        if not isinstance(chunk_id, str) or not chunk_id:
            raise PackedResponseError("a passage result has no chunk_id")
        if chunk_id not in job.chunk_texts:
            raise PackedResponseError(f"unknown chunk_id {chunk_id!r}")
        if chunk_id in by_chunk:
            raise PackedResponseError(f"chunk_id {chunk_id!r} is returned more than once")
        mentions = entry.get("mentions")
        if not isinstance(mentions, list):
            raise PackedResponseError(f"passage {chunk_id}: 'mentions' is not a list")
        by_chunk[chunk_id] = mentions
    missing = [cid for cid in job.chunk_ids if cid not in by_chunk]
    if missing:
        raise PackedResponseError(f"missing passage result for {missing}")
    for chunk_id in job.chunk_ids:
        for item in by_chunk[chunk_id]:
            _check_mention_item(item, chunk_id, job)

    request = job.request
    out: dict[str, list[Mention]] = {}
    for chunk_id in job.chunk_ids:
        items = [{**item, "chunk_id": chunk_id} for item in by_chunk[chunk_id]]
        out[chunk_id] = parse_mentions_payload(
            {"mentions": items},
            defaults=defaults or build_provenance(),
            chunk_id=chunk_id,
            document_id=request.document_id,
            country=job.chunk_countries.get(chunk_id, ""),
        )
    return out


def classify_packed_response(
    raw_text: Any, job: StageAJob
) -> tuple[str, Optional[dict[str, list[Mention]]], str]:
    """Return ``(status, parsed, error)`` for a packed answer.

    Runs :func:`parse_packed_response`. Returns ``success`` when at least one
    passage has a mention, and ``empty`` when every passage was returned with
    an empty ``mentions`` list. That is a valid empty result. Returns
    ``parse_failed`` with the reason when the answer is unusable.
    """
    try:
        parsed = parse_packed_response(raw_text, job)
    except (ValueError, TypeError) as exc:
        return STATUS_PARSE_FAILED, None, str(exc)
    status = STATUS_SUCCESS if any(parsed.values()) else STATUS_EMPTY
    return status, parsed, ""


def response_from_ai_query(
    job: StageAJob,
    model_json: Optional[str],
    model_error: Optional[str],
    *,
    model: str,
) -> StoredResponse:
    """Build the saved record for one ``ai_query`` result row.

    Takes the job, the answer text (null on error), and the error text
    (null on success). An error with no answer is ``request_failed``. An
    answer that is not a usable packed answer is ``parse_failed`` and keeps
    its raw text. An answer with an empty ``mentions`` list for every
    passage is ``empty``. Token counts are not available from ``ai_query``,
    so they stay null.
    """
    req = job.request
    base = StoredResponse(
        request_key=job.request_key,
        stage="A",
        status=STATUS_REQUEST_FAILED,
        document_id=req.document_id,
        chunk_id=req.chunk_id,
        entity_category=req.entity_category,
        model=model,
        step_number=req.step_number,
    )
    if model_json is None or model_error:
        return StoredResponse(
            **{**base.__dict__, "error": str(model_error or "no answer returned")}
        )
    status, _parsed, error = classify_packed_response(model_json, job)
    return StoredResponse(
        **{**base.__dict__, "status": status, "raw_text": model_json, "error": error}
    )


def jobs_needing_calls(
    jobs: Sequence[StageAJob], store: ResponseStore
) -> tuple[list[StageAJob], list[StageAJob]]:
    """Split jobs into ``(to_call, reused)``.

    A job is reused when the store has a ``success`` or ``empty`` answer.
    A ``parse_failed`` answer is checked again from its raw text. If it now
    passes, the fixed answer is saved and the job is reused. Anything else
    needs a call, and the whole pack is retried as one unit.
    """
    to_call: list[StageAJob] = []
    reused: list[StageAJob] = []
    for job in jobs:
        saved = store.get(job.request_key)
        if saved is not None and saved.status in REUSABLE_STATUSES:
            reused.append(job)
            continue
        if saved is not None and saved.status == STATUS_PARSE_FAILED and saved.raw_text:
            status, parsed, _err = classify_packed_response(saved.raw_text, job)
            if parsed is not None:
                store.put(
                    StoredResponse(**{**saved.__dict__, "status": status, "error": ""})
                )
                reused.append(job)
                continue
        to_call.append(job)
    return to_call, reused


@dataclass
class StageACollected:
    """The result of reading saved answers for a set of jobs.

    ``mentions_by_document`` holds validated, deduped mentions for documents
    that are ready. ``blocked`` maps a document to the request keys that
    lack a usable answer. ``reject_counts`` totals the validation drops.
    """

    mentions_by_document: dict[str, list[Mention]] = field(default_factory=dict)
    blocked: dict[str, list[str]] = field(default_factory=dict)
    expected_units: dict[str, int] = field(default_factory=dict)
    done_units: dict[str, int] = field(default_factory=dict)
    reject_counts: dict[str, int] = field(default_factory=dict)
    parsed_total: int = 0


def collect_stage_a(
    jobs: Sequence[StageAJob],
    store: ResponseStore,
    ontology: Ontology,
    *,
    provenance_for_job: Any,
    reject_counts: Optional[MutableMapping[str, int]] = None,
) -> StageACollected:
    """Read saved packed answers and build mentions for each ready document.

    Takes the jobs (one per pack), the response store, the ontology, and a
    function that returns the provenance for a job. Each pack is one expected
    unit. A document is ready only when every one of its packs has a
    ``success`` or ``empty`` answer that also passes
    :func:`parse_packed_response`. A ready document gets its mentions
    flattened back to ordinary per-chunk rows. Each passage is validated
    against its own original text, and overlaps are removed. A document that
    is not ready appears in ``blocked`` and gets no mentions, so the caller
    keeps its old rows.
    """
    out = StageACollected()
    by_doc: dict[str, list[StageAJob]] = {}
    for job in jobs:
        by_doc.setdefault(job.request.document_id, []).append(job)

    for document_id, doc_jobs in by_doc.items():
        statuses: dict[str, Optional[str]] = {}
        for job in doc_jobs:
            saved = store.get(job.request_key)
            statuses[job.request_key] = saved.status if saved else None
        ready, missing = units_ready(statuses)
        out.expected_units[document_id] = len(doc_jobs)
        out.done_units[document_id] = len(doc_jobs) - len(missing)
        if not ready:
            out.blocked[document_id] = missing
            continue
        raw_mentions: list[Mention] = []
        for job in doc_jobs:
            saved = store.get(job.request_key)
            assert saved is not None
            req = job.request
            try:
                parsed = parse_packed_response(
                    saved.raw_text,
                    job,
                    defaults=provenance_for_job(job),
                )
            except (ValueError, TypeError):
                out.blocked.setdefault(document_id, []).append(job.request_key)
                continue
            for chunk_id in job.chunk_ids:
                chunk_mentions = parsed[chunk_id]
                out.parsed_total += len(chunk_mentions)
                counts: dict[str, int] = {}
                accepted = validate_mentions(
                    chunk_mentions,
                    job.chunk_texts[chunk_id],
                    ontology,
                    reject_counts=counts,
                    entity_category=req.entity_category,
                    step_number=req.step_number,
                )
                for reason, n in counts.items():
                    out.reject_counts[reason] = out.reject_counts.get(reason, 0) + n
                    if reject_counts is not None:
                        reject_counts[reason] = reject_counts.get(reason, 0) + n
                raw_mentions.extend(accepted)
        if document_id in out.blocked:
            continue
        out.mentions_by_document[document_id] = dedupe_overlap_mentions(raw_mentions)
    return out
