"""Offline diagnosis helpers for LINK-KG CADDE pilot runs.

Writes debug JSONL under ``.local_data/linkkg_debug/``, reloads those dumps,
and scores expected entities against raw or accepted mentions. Used by Stage 2
notebooks when ``LINKKG_DEBUG`` is True and by
``notebooks/90_development/linkkg_diagnose_cadde.ipynb``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional, Sequence

import yaml

from rsrs.linkkg.pipeline import PILOT_DOCUMENT_ID
from rsrs.linkkg.stage_a import locate_surface_in_chunk, normalize_span_text

# Default relative path under the repo root (gitignored via .local_data/).
DEBUG_RELATIVE = Path(".local_data") / "linkkg_debug"


def debug_root(repo_root: Path | str) -> Path:
    """Return the LINK-KG debug root under ``.local_data``.

    Takes a repository root path. Returns
    ``<repo>/.local_data/linkkg_debug``.
    """
    return Path(repo_root).resolve() / DEBUG_RELATIVE


def debug_dir(
    document_id: str,
    repo_root: Path | str,
) -> Path:
    """Return the per-document debug directory.

    Takes a document id and repository root. Returns
    ``.local_data/linkkg_debug/<document_id>``.
    """
    return debug_root(repo_root) / str(document_id)


def write_debug_jsonl(
    stage: str,
    rows: Iterable[Mapping[str, Any]],
    *,
    document_id: str,
    repo_root: Path | str,
    append: bool = False,
) -> Path:
    """Write one debug JSONL file for a pipeline stage.

    Takes a stage name such as ``stage_a_raw``, row mappings, a document id,
    and the repository root. Creates the document directory when needed.
    Returns the path written.

    Each row is one JSON object per line with ``ensure_ascii=False``.
    """
    out_dir = debug_dir(document_id, repo_root)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{stage}.jsonl"
    mode = "a" if append else "w"
    with path.open(mode, encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(dict(row), ensure_ascii=False, default=str))
            handle.write("\n")
    return path


def load_debug_jsonl(
    stage: str,
    *,
    document_id: str,
    repo_root: Path | str,
) -> list[dict[str, Any]]:
    """Load a stage JSONL dump, or return an empty list when missing.

    Takes a stage name, document id, and repository root. Returns parsed
    row dicts in file order.
    """
    path = debug_dir(document_id, repo_root) / f"{stage}.jsonl"
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            rows.append(json.loads(text))
    return rows


def offset_error(
    surface_text: str,
    chunk_text: str,
    char_start: int,
    char_end: int,
) -> dict[str, Any]:
    """Describe how far model offsets miss the true surface location.

    Takes surface text, chunk text, and model offsets. Returns a dict with
    ``model_span``, ``found``, ``delta_start``, and ``in_chunk``.
    """
    model_span = ""
    if 0 <= char_start < char_end <= len(chunk_text):
        model_span = chunk_text[char_start:char_end]
    found = locate_surface_in_chunk(
        surface_text, chunk_text, hint_start=char_start
    )
    in_chunk = found is not None
    delta = None
    if found is not None:
        delta = found[0] - char_start
    return {
        "model_span": model_span,
        "found": found,
        "delta_start": delta,
        "in_chunk": in_chunk,
        "surface_matches_model_span": (
            normalize_span_text(model_span) == normalize_span_text(surface_text)
            if model_span
            else False
        ),
    }


def load_cadde_expected(
    path: Path | str | None = None,
    *,
    repo_root: Path | str | None = None,
) -> dict[str, Any]:
    """Load the hand-written CADDE expected fixture.

    Takes an optional path. When omitted, loads
    ``tests/fixtures/linkkg/cadde_expected.yml`` under ``repo_root``.
    Returns the parsed YAML mapping.
    """
    if path is None:
        if repo_root is None:
            raise ValueError("repo_root is required when path is omitted")
        path = (
            Path(repo_root)
            / "tests"
            / "fixtures"
            / "linkkg"
            / "cadde_expected.yml"
        )
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, Mapping):
        raise ValueError(f"Expected mapping in {path}")
    return dict(data)


def normalize_match_key(text: str) -> str:
    """Normalize a name for loose fixture matching.

    Takes a surface or canonical name. Returns a lowercased NFC string with
    curly quotes folded, whitespace collapsed, and punctuation lightened.
    """
    folded = normalize_span_text(text or "").lower()
    folded = re.sub(r"[\s/]+", " ", folded)
    folded = re.sub(r"[^\w\s°n#-]", "", folded, flags=re.UNICODE)
    return folded.strip()


def entity_match_keys(entity: Mapping[str, Any]) -> set[str]:
    """Build normalized match keys for one expected entity.

    Takes an entity mapping with ``canonical_name`` and ``aliases``.
    Returns the set of normalized keys.
    """
    keys = {normalize_match_key(str(entity.get("canonical_name") or ""))}
    for alias in entity.get("aliases") or []:
        keys.add(normalize_match_key(str(alias)))
    keys.discard("")
    return keys


def text_matches_entity(text: str, entity: Mapping[str, Any]) -> bool:
    """Return True when *text* matches an expected entity name or alias."""
    key = normalize_match_key(text)
    if not key:
        return False
    for candidate in entity_match_keys(entity):
        if key == candidate:
            return True
        # Allow containment for long decree titles and short number aliases.
        if len(candidate) >= 4 and (candidate in key or key in candidate):
            return True
    return False


def score_entity_recall(
    expected: Mapping[str, Any],
    observed_texts: Sequence[str],
) -> dict[str, Any]:
    """Score expected entities against observed surface or canonical names.

    Takes the CADDE fixture mapping and a list of observed strings.
    Returns hit ids, miss ids, and recall.
    """
    entities = list(expected.get("entities") or [])
    hits: list[str] = []
    misses: list[str] = []
    for ent in entities:
        ent_id = str(ent.get("id") or "")
        matched = any(text_matches_entity(t, ent) for t in observed_texts)
        if matched:
            hits.append(ent_id)
        else:
            misses.append(ent_id)
    total = len(entities) or 1
    return {
        "total": len(entities),
        "hits": hits,
        "misses": misses,
        "recall": len(hits) / total,
    }


def score_relationship_recall(
    expected: Mapping[str, Any],
    triples: Sequence[Mapping[str, Any]],
    *,
    id_to_names: Mapping[str, Sequence[str]] | None = None,
) -> dict[str, Any]:
    """Score expected relationships against observed triples.

    Takes the fixture, triples with subject/object name or id fields, and an
    optional map from entity id to observed names. Matches by endpoint names
    first. Predicate match is preferred but not required when endpoints hit.
    """
    entities = {str(e["id"]): e for e in expected.get("entities") or []}
    name_index: dict[str, list[str]] = {}
    if id_to_names:
        for eid, names in id_to_names.items():
            name_index[str(eid)] = [str(n) for n in names]

    hits: list[str] = []
    misses: list[str] = []
    for rel in expected.get("relationships") or []:
        rel_id = str(rel.get("id") or "")
        sub_ent = entities.get(str(rel.get("subject")))
        obj_ent = entities.get(str(rel.get("object")))
        if sub_ent is None or obj_ent is None:
            misses.append(rel_id)
            continue
        predicate = str(rel.get("predicate") or "")
        found = False
        for triple in triples:
            sub_text = _triple_endpoint_text(triple, "subject", name_index)
            obj_text = _triple_endpoint_text(triple, "object", name_index)
            if not text_matches_entity(sub_text, sub_ent):
                continue
            if not text_matches_entity(obj_text, obj_ent):
                continue
            trip_pred = str(
                triple.get("predicate") or triple.get("relation") or ""
            )
            if predicate and trip_pred and trip_pred != predicate:
                # Endpoint hit still counts for diagnosis recall.
                found = True
                break
            found = True
            break
        if found:
            hits.append(rel_id)
        else:
            misses.append(rel_id)
    total = len(list(expected.get("relationships") or [])) or 1
    return {
        "total": len(list(expected.get("relationships") or [])),
        "hits": hits,
        "misses": misses,
        "recall": len(hits) / total,
    }


def chunk_boundary_report(
    expected: Mapping[str, Any],
    chunks: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Flag expected names that fall across chunk boundaries.

    Takes the fixture and chunk dicts with ``chunk_id``, ``chunk_text``, and
    optional ``chunk_char_start``. Returns one row per split name.
    """
    report: list[dict[str, Any]] = []
    if not chunks:
        return report
    ordered = sorted(
        chunks,
        key=lambda c: (
            int(c.get("chunk_char_start") or 0),
            str(c.get("chunk_id") or ""),
        ),
    )
    for ent in expected.get("entities") or []:
        names = [str(ent.get("canonical_name") or "")]
        names.extend(str(a) for a in (ent.get("aliases") or []))
        for name in names:
            if len(name) < 8:
                continue
            in_chunks = [
                str(c.get("chunk_id") or "")
                for c in ordered
                if locate_surface_in_chunk(name, str(c.get("chunk_text") or ""))
            ]
            # Prefix-only presence on a later chunk often means a split name.
            prefix = name[:24]
            prefix_only = []
            for c in ordered:
                text = str(c.get("chunk_text") or "")
                if locate_surface_in_chunk(name, text):
                    continue
                if locate_surface_in_chunk(prefix, text) or (
                    normalize_span_text(prefix)
                    in normalize_span_text(text)
                ):
                    # Starts mid-name: chunk begins with a name suffix.
                    norm = normalize_span_text(text)
                    if norm.lstrip().startswith(
                        normalize_span_text(name).lstrip()[-20:]
                    ) or (
                        not norm.startswith(normalize_span_text(name)[:10])
                        and any(
                            normalize_span_text(a) in norm
                            for a in (ent.get("aliases") or [])
                            if len(str(a)) >= 5
                        )
                    ):
                        prefix_only.append(str(c.get("chunk_id") or ""))
            if prefix_only and not in_chunks:
                report.append(
                    {
                        "entity_id": ent.get("id"),
                        "name": name,
                        "full_in_chunks": in_chunks,
                        "partial_chunks": prefix_only,
                        "issue": "name_split_or_truncated",
                    }
                )
            elif len(in_chunks) == 0:
                # Check document-level join of chunk texts.
                joined = "\n".join(str(c.get("chunk_text") or "") for c in ordered)
                if locate_surface_in_chunk(name, joined):
                    report.append(
                        {
                            "entity_id": ent.get("id"),
                            "name": name,
                            "full_in_chunks": [],
                            "partial_chunks": [],
                            "issue": "present_in_join_missing_in_single_chunk",
                        }
                    )
    return report


def default_pilot_document_id() -> str:
    """Return the locked CADDE pilot document id."""
    return PILOT_DOCUMENT_ID


def seed_stage_a_raw_from_notebook(
    notebook_path: Path | str,
    *,
    document_id: str,
    repo_root: Path | str,
    result_cell_index: int = 20,
) -> Path:
    """Seed ``stage_a_raw.jsonl`` from a saved 06a notebook HTML table.

    Takes the path to ``06a_extract_entity_mentions.ipynb``, the document id,
    and the repository root. Parses the ``ai_query`` result HTML in the given
    cell. Writes one row per displayed chunk and category. ``chunk_text`` is
    empty when the display table omits it. Returns the JSONL path.

    Use this when live ``LINKKG_DEBUG`` dumps are not yet available. Re-run
    06a with ``LINKKG_DEBUG=True`` for full untruncated dumps with chunk text.
    """
    import nbformat
    from html import unescape

    nb = nbformat.read(str(notebook_path), as_version=4)
    cell = nb.cells[result_cell_index]
    html_parts: list[str] = []
    for output in cell.get("outputs") or []:
        data = output.get("data") or {}
        if "text/html" in data:
            html_parts.append(data["text/html"])
    html = "".join(html_parts)
    rows: list[dict[str, Any]] = []
    for tr in re.findall(r"<tr>(.*?)</tr>", html, flags=re.S):
        tds = re.findall(r"<td>(.*?)</td>", tr, flags=re.S)
        if len(tds) < 3:
            continue
        chunk_id = unescape(tds[0]).strip()
        entity_category = unescape(tds[1]).strip()
        raw_json = unescape(tds[2]).replace('\\"', '"')
        model_json: Any
        try:
            model_json = json.loads(raw_json.replace("\\n", "\n"), strict=False)
        except json.JSONDecodeError:
            try:
                model_json = json.loads(raw_json, strict=False)
            except json.JSONDecodeError as exc:
                model_json = {
                    "parse_error": str(exc),
                    "raw_preview": raw_json[:500],
                }
        rows.append(
            {
                "chunk_id": chunk_id,
                "document_id": document_id,
                "entity_category": entity_category,
                "chunk_text": "",
                "model_json": model_json,
                "source": "notebook_html_seed",
            }
        )
    return write_debug_jsonl(
        "stage_a_raw",
        rows,
        document_id=document_id,
        repo_root=repo_root,
    )


def replay_stage_a_rejects(
    raw_rows: Sequence[Mapping[str, Any]],
    ontology: Any,
    *,
    document_text: str = "",
) -> dict[str, Any]:
    """Replay parse and validate on saved Stage A raw rows.

    Takes seeded or live ``stage_a_raw`` rows and an Ontology. Returns reject
    counts, reject samples, accepted surfaces, raw surfaces, and locator
    recovery stats. Uses ``document_text`` when ``chunk_text`` is empty.
    """
    from collections import Counter

    from rsrs.linkkg.pipeline import parse_mentions_payload
    from rsrs.linkkg.stage_a import validate_mentions

    reject_counts: Counter[str] = Counter()
    reject_samples: list[dict[str, Any]] = []
    raw_surfaces: list[str] = []
    accepted_surfaces: list[str] = []
    locator_recoverable = 0
    bad_span_total = 0

    for row in raw_rows:
        chunk_text = str(row.get("chunk_text") or "") or document_text
        parsed = parse_mentions_payload(
            row.get("model_json"),
            chunk_id=str(row.get("chunk_id") or ""),
            document_id=str(row.get("document_id") or ""),
        )
        for mention in parsed:
            raw_surfaces.append(mention.surface_text)
            single: dict[str, int] = {}
            kept = validate_mentions(
                [mention],
                chunk_text,
                ontology,
                reject_counts=single,
            )
            if kept:
                accepted_surfaces.append(mention.surface_text)
                continue
            reason = next(iter(single), "unknown")
            reject_counts[reason] += 1
            detail = offset_error(
                mention.surface_text,
                chunk_text,
                mention.char_start,
                mention.char_end,
            )
            if reason == "bad_span":
                bad_span_total += 1
                if detail["in_chunk"]:
                    locator_recoverable += 1
            if len(reject_samples) < 40:
                reject_samples.append(
                    {
                        "chunk_id": mention.chunk_id,
                        "entity_category": mention.entity_category,
                        "entity_sub_category": mention.entity_sub_category,
                        "surface_text": mention.surface_text,
                        "char_start": mention.char_start,
                        "char_end": mention.char_end,
                        "reason": reason,
                        **detail,
                    }
                )

    return {
        "parsed_total": len(raw_surfaces),
        "accepted_total": len(accepted_surfaces),
        "reject_counts": dict(reject_counts),
        "reject_samples": reject_samples,
        "raw_surfaces": raw_surfaces,
        "accepted_surfaces": accepted_surfaces,
        "bad_span_total": bad_span_total,
        "locator_recoverable": locator_recoverable,
        "locator_gain": (
            locator_recoverable / bad_span_total if bad_span_total else 0.0
        ),
    }


def _triple_endpoint_text(
    triple: Mapping[str, Any],
    side: str,
    name_index: Mapping[str, Sequence[str]],
) -> str:
    if side == "subject":
        keys = (
            "subject_name",
            "subject_canonical_name",
            "subject_text",
            "subject_entity_id",
            "subject",
        )
    else:
        keys = (
            "object_name",
            "object_canonical_name",
            "object_text",
            "object_entity_id",
            "object",
        )
    for key in keys:
        value = triple.get(key)
        if value in (None, ""):
            continue
        text = str(value)
        if text in name_index:
            names = name_index[text]
            return names[0] if names else text
        return text
    return ""


__all__ = [
    "DEBUG_RELATIVE",
    "chunk_boundary_report",
    "debug_dir",
    "debug_root",
    "default_pilot_document_id",
    "entity_match_keys",
    "load_cadde_expected",
    "load_debug_jsonl",
    "locate_surface_in_chunk",
    "normalize_match_key",
    "offset_error",
    "replay_stage_a_rejects",
    "score_entity_recall",
    "score_relationship_recall",
    "seed_stage_a_raw_from_notebook",
    "text_matches_entity",
    "write_debug_jsonl",
]
