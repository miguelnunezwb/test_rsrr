"""Run helpers for Stage B: one document at a time, with saved answers.

Notebook 06b calls :func:`run_stage_b`. It routes each document by its step,
builds the step-filtered ontology, and runs one stream for each category.
A stream wraps the model caller in a :class:`CachedCaller`, so every answer
is saved and an interrupted run does not pay twice.

A document counts as complete when every stream finished. The completion
row holds a version key. The key covers the step ontology rows, the prompts,
the model, the mentions, and the country registry. A change to any of them
makes the document pending again.
"""

from __future__ import annotations

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional, Sequence

from rsrs.linkkg.ontology import Ontology, stage_b_prompt_id
from rsrs.linkkg.pipeline import (
    _entity_from_memory_item,
    final_memory_rows,
)
from rsrs.linkkg.records import CanonicalEntity
from rsrs.linkkg.responses import (
    CachedCaller,
    CallStats,
    ResponseStore,
    completion_row,
    completion_version_key,
    is_stage_complete,
)
from rsrs.linkkg.stage_a import route_document
from rsrs.linkkg.stage_b import map_category_stream


@dataclass
class StageBDocument:
    """Inputs for one document.

    ``chunks`` holds every chunk of the document (``chunk_id``,
    ``chunk_text``, ``page_start``, ``chunk_char_start``, and an optional
    ``heading``). ``mentions`` holds the Stage A mention rows.
    """

    document_id: str
    country: str
    step_number: object
    chunks: Sequence[Mapping[str, Any]]
    mentions: Sequence[Mapping[str, Any]]


@dataclass
class StageBResult:
    """What :func:`run_stage_b` produced.

    ``mapping_rows`` and ``memory_rows`` hold rows for documents that are
    ready to publish, keyed by document id. ``completion_rows`` has one
    completion row for each of those documents. ``skipped_complete`` lists
    documents that were already done for these inputs. ``blocked`` maps a
    document to the reasons it was not published.
    """

    mapping_rows: dict[str, list[dict]] = field(default_factory=dict)
    memory_rows: dict[str, list[dict]] = field(default_factory=dict)
    completion_rows: dict[str, dict] = field(default_factory=dict)
    skipped_complete: list[str] = field(default_factory=list)
    blocked: dict[str, list[str]] = field(default_factory=dict)
    stream_stats: list[dict] = field(default_factory=list)
    call_stats: CallStats = field(default_factory=CallStats)

    @property
    def model_calls(self) -> int:
        """Return the number of real model calls made in this run."""
        return self.call_stats.calls


def country_registry_from_memory(
    memory_rows: Iterable[Mapping[str, Any]],
    *,
    country: str,
    exclude_document_id: str,
) -> list[CanonicalEntity]:
    """Return entities from other documents of the same country.

    Takes memory rows (dicts). Uses only the final snapshot of each document
    and category. Skips the excluded document and controlled concepts. When
    two documents hold the same entity id, the first one wins.
    """
    rows = [
        r
        for r in memory_rows
        if str(r.get("country") or "") == str(country or "")
        and str(r.get("document_id") or "") != exclude_document_id
    ]
    seen: dict[str, CanonicalEntity] = {}
    for mem in final_memory_rows(rows):
        try:
            items = json.loads(mem.get("entities_json") or "[]")
        except json.JSONDecodeError:
            items = []
        for item in items:
            ent = _entity_from_memory_item(item, str(mem.get("memory_version") or ""))
            if ent is None or ent.node_origin == "controlled_ontology":
                continue
            seen.setdefault(ent.entity_id, ent)
    return list(seen.values())


def _digest(parts: Iterable[str]) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode("utf-8"))
        h.update(b"\x1f")
    return h.hexdigest()[:16]


def stage_b_version_key(
    *,
    selection_fingerprint: str,
    prompt_fingerprints: Iterable[str],
    model: str,
    reasoning_effort: str,
    mentions: Sequence[Mapping[str, Any]],
    registry: Sequence[CanonicalEntity],
) -> str:
    """Return the completion version key for one document's Stage B inputs."""
    mention_digest = _digest(
        sorted(
            f"{m.get('mention_id')}|{m.get('char_start')}|{m.get('char_end')}|{m.get('ontology_entity')}"
            for m in mentions
        )
    )
    registry_digest = _digest(
        sorted(f"{e.entity_id}|{e.canonical_name}|{','.join(sorted(e.aliases))}" for e in registry)
    )
    return completion_version_key(
        selection_fingerprint,
        *sorted(prompt_fingerprints),
        model,
        reasoning_effort,
        mention_digest,
        registry_digest,
    )


def run_stage_b(
    documents: Sequence[StageBDocument],
    *,
    ontology: Ontology,
    category_numbers: Sequence[str],
    categories: Sequence[str],
    prompts: Mapping[str, tuple[str, str]],
    inner_caller: Any,
    store: ResponseStore,
    model: str,
    reasoning_effort: str,
    memory_rows_for_registry: Sequence[Mapping[str, Any]] = (),
    completion_rows: Sequence[Mapping[str, Any]] = (),
    profile: Any = None,
    project_context_fingerprint: str = "",
    locale_fingerprint: str = "",
    input_table_version: str = "",
    workers: int = 2,
    debug: bool = False,
    on_debug: Any = None,
) -> StageBResult:
    """Run Stage B for several documents.

    ``prompts`` maps a prompt id to ``(rendered_text, fingerprint)``.
    ``categories`` holds the category labels to map. Streams run in parallel
    across documents and categories. Chunks stay in order inside a stream.

    A document with an unusable step is blocked with a diagnostic. A document
    whose completion row matches its current inputs is skipped with no work.
    A stream that raises blocks only its document, and old rows stay.
    """
    result = StageBResult()
    admin_levels = list(getattr(profile, "administrative_levels", ()) or ())
    source_language = getattr(profile, "source_language", "")
    output_language = getattr(profile, "output_language", "")

    work: list[dict] = []
    doc_state: dict[str, dict] = {}
    for doc in documents:
        route = route_document(doc.step_number)
        if not route.ok:
            result.blocked[doc.document_id] = [route.diagnostic]
            continue
        view = ontology.for_step(route.step_number, tuple(category_numbers))
        registry = country_registry_from_memory(
            memory_rows_for_registry, country=doc.country, exclude_document_id=doc.document_id
        )
        wanted = [c for c in categories if any(m.get("entity_category") == c for m in doc.mentions)]
        prompt_fps = [prompts[stage_b_prompt_id(c)][1] for c in wanted]
        version_key = stage_b_version_key(
            selection_fingerprint=view.fingerprint,
            prompt_fingerprints=prompt_fps,
            model=model,
            reasoning_effort=reasoning_effort,
            mentions=doc.mentions,
            registry=registry,
        )
        if is_stage_complete(completion_rows, document_id=doc.document_id, stage="B", version_key=version_key):
            result.skipped_complete.append(doc.document_id)
            continue

        chunk_meta = {
            str(c["chunk_id"]): {
                "page_start": c.get("page_start") or 0,
                "chunk_char_start": c.get("chunk_char_start") or 0,
                "chunk_text": c.get("chunk_text") or "",
                "heading": c.get("heading") or c.get("section_heading") or "",
                "country": doc.country,
                "document_id": doc.document_id,
            }
            for c in doc.chunks
        }
        doc_state[doc.document_id] = {
            "version_key": version_key,
            "expected": 0,
            "done": 0,
            "mapping": [],
            "memory": [],
            "errors": [],
        }
        for category in wanted:
            by_chunk: dict[str, list] = {}
            for m in doc.mentions:
                if m.get("entity_category") == category:
                    by_chunk.setdefault(str(m["chunk_id"]), []).append(m)
            doc_state[doc.document_id]["expected"] += len(by_chunk)
            work.append(
                {
                    "doc": doc,
                    "view": view,
                    "step": route.step_number,
                    "category": category,
                    "by_chunk": by_chunk,
                    "chunk_meta": chunk_meta,
                    "registry": registry,
                }
            )

    def run_one(item: dict) -> tuple[dict, list[dict], list[dict], list[dict], dict, CallStats]:
        doc: StageBDocument = item["doc"]
        prompt_id = stage_b_prompt_id(item["category"])
        rendered, fingerprint = prompts[prompt_id]
        caller = CachedCaller(inner_caller, store, stage="B")
        stats: dict = {}
        mapping, memory, dbg = map_category_stream(
            document_id=doc.document_id,
            country=doc.country,
            entity_category=item["category"],
            mentions_by_chunk=item["by_chunk"],
            chunk_meta=item["chunk_meta"],
            ontology=item["view"],
            prompt_id=prompt_id,
            prompt_rendered=rendered,
            prompt_fingerprint=fingerprint,
            caller=caller,
            model=model,
            reasoning_effort=reasoning_effort,
            administrative_levels=admin_levels,
            source_language=source_language,
            output_language=output_language,
            project_context_fingerprint=project_context_fingerprint,
            locale_fingerprint=locale_fingerprint,
            ontology_fingerprint=item["view"].fingerprint,
            input_table_version=input_table_version,
            debug=debug,
            country_registry=item["registry"],
            document_chunks=list(doc.chunks),
            step_number=item["step"],
            stats=stats,
        )
        return item, mapping, memory, dbg, stats, caller.stats

    def absorb(item: dict, mapping: list[dict], memory: list[dict], dbg: list[dict], stats: dict, call_stats: CallStats) -> None:
        state = doc_state[item["doc"].document_id]
        state["mapping"].extend(mapping)
        state["memory"].extend(memory)
        state["done"] += len({r["chunk_id"] for r in mapping})
        result.stream_stats.append(
            {"document_id": item["doc"].document_id, "category": item["category"], **stats}
        )
        for name in ("calls", "reused", "reparsed", "parse_failed", "request_failed", "prompt_tokens", "completion_tokens"):
            setattr(result.call_stats, name, getattr(result.call_stats, name) + getattr(call_stats, name))
        result.call_stats.elapsed_seconds += call_stats.elapsed_seconds
        if debug and on_debug is not None:
            on_debug(item["doc"].document_id, dbg)

    n_workers = max(1, min(int(workers), len(work) or 1))
    if n_workers == 1:
        for item in work:
            try:
                absorb(*run_one(item))
            except Exception as exc:  # noqa: BLE001 - one stream must not stop the others
                doc_state[item["doc"].document_id]["errors"].append(f"{item['category']}: {exc}")
    else:
        with ThreadPoolExecutor(max_workers=n_workers) as pool:
            futures = {pool.submit(run_one, item): item for item in work}
            for fut in as_completed(futures):
                item = futures[fut]
                try:
                    absorb(*fut.result())
                except Exception as exc:  # noqa: BLE001
                    doc_state[item["doc"].document_id]["errors"].append(f"{item['category']}: {exc}")

    for doc_id, state in doc_state.items():
        if state["errors"] or state["done"] < state["expected"]:
            result.blocked[doc_id] = state["errors"] or [
                f"only {state['done']} of {state['expected']} chunks were mapped"
            ]
            continue
        result.mapping_rows[doc_id] = state["mapping"]
        result.memory_rows[doc_id] = state["memory"]
        result.completion_rows[doc_id] = completion_row(
            document_id=doc_id,
            stage="B",
            version_key=state["version_key"],
            expected_units=state["expected"],
            done_units=state["done"],
        )
    return result


__all__ = [
    "StageBDocument",
    "StageBResult",
    "country_registry_from_memory",
    "run_stage_b",
    "stage_b_version_key",
]
