#!/usr/bin/env python3
"""Compact retrieval-artifact evaluator for the staged precision fix.

Reads a retrieval JSON artifact and prints a fixed-format report. Never dumps
chunk text. Needs no Databricks access; tier recall uses corpus_inventory when
embedded in the artifact.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from typing import Any


DEFAULT_TIERS = [
    {
        "name": "mandate",
        "source_types": ["legislation", "regulation", "institutional_organization"],
        "weight": 3,
    },
    {
        "name": "programme",
        "source_types": [
            "policy_strategy",
            "strategic_plan",
            "project_donor_document",
        ],
        "weight": 2,
    },
    {
        "name": "technical",
        "source_types": [
            "standards_norms",
            "technical_specification",
            "manual_implementation_guide",
        ],
        "weight": 1,
    },
]


def _load(path: Path) -> dict:
    with path.open() as f:
        return json.load(f)


def _page_span(locator: str | None) -> tuple[int | None, int | None]:
    if not locator:
        return None, None
    text = str(locator)
    if text.startswith("sheet:"):
        return None, None
    nums = [int(x) for x in re.findall(r"\d+", text)]
    if not nums:
        return None, None
    if len(nums) == 1:
        return nums[0], nums[0]
    return nums[0], nums[-1]


def _is_sheet(locator: str | None, chunking_method: str | None) -> bool:
    if chunking_method == "spreadsheet_sheet_v1":
        return True
    return bool(locator and str(locator).startswith("sheet:"))


def _pairwise_overlap(chunk_id_lists: list[list[str]]) -> float | None:
    pairs = list(combinations(chunk_id_lists, 2))
    if not pairs:
        return None
    overlaps = []
    for a, b in pairs:
        sa, sb = set(a), set(b)
        overlaps.append(len(sa & sb))
    return statistics.mean(overlaps)


def _tier_for_source(source_type: str | None, tiers: list[dict]) -> str | None:
    if not source_type:
        return None
    for tier in tiers:
        if source_type in tier["source_types"]:
            return tier["name"]
    return None


def _inventory_by_type(inventory: dict | None, country: str) -> dict[str, int]:
    """Return source_type -> chunk count for a country from corpus_inventory."""
    out: Counter = Counter()
    if not inventory:
        return out
    # Accept either nested structure or flat list of rows.
    rows = inventory.get("by_source_type") or inventory.get("rows") or inventory
    if isinstance(rows, dict):
        # {country: {source_type: {chunking_method: n}}} or {country: {source_type: n}}
        country_block = rows.get(country) or rows.get(country.upper())
        if isinstance(country_block, dict):
            for st, val in country_block.items():
                if isinstance(val, dict):
                    out[st] += sum(int(v) for v in val.values())
                else:
                    out[st] += int(val)
        return out
    if isinstance(rows, list):
        for r in rows:
            if str(r.get("country", "")).upper() != country.upper():
                continue
            out[str(r.get("source_type") or "")] += int(r.get("chunks") or 0)
    return out


def evaluate(artifact: dict, tiers: list[dict] | None = None) -> str:
    tiers = tiers or DEFAULT_TIERS
    meta = artifact.get("artifact_metadata") or {}
    country = str(meta.get("country") or "??")
    counts = artifact.get("counts") or {}
    query_matches: list[dict] = artifact.get("query_matches") or []
    dedup: dict[str, Any] = artifact.get("deduplicated_chunks") or {}
    inventory = meta.get("corpus_inventory")

    lines: list[str] = []
    lines.append(f"=== eval_retrieval: {country} {meta.get('section_id')} ===")
    lines.append(f"queries_executed: {counts.get('queries_executed')}")
    lines.append(f"total_query_matches: {counts.get('total_query_matches')} (actual={len(query_matches)})")
    lines.append(
        "deduplicated_chunks_by_sub_section: "
        + json.dumps(counts.get("deduplicated_chunks_by_sub_section") or {}, sort_keys=True)
    )
    if counts.get("characters_by_sub_section"):
        lines.append(
            "characters_by_sub_section: "
            + json.dumps(counts.get("characters_by_sub_section"), sort_keys=True)
        )

    # --- effective unique chunks per query (pooled unique / n_queries) ---
    by_query: dict[str, list[dict]] = defaultdict(list)
    for m in query_matches:
        by_query[m.get("query_id") or "?"].append(m)

    by_sub_queries: dict[str, set[str]] = defaultdict(set)
    by_sub_chunk_ids: dict[str, set[str]] = defaultdict(set)
    for qid, matches in by_query.items():
        sid = matches[0].get("sub_section_id") or "?"
        by_sub_queries[sid].add(qid)
        for m in matches:
            if m.get("chunk_id"):
                by_sub_chunk_ids[sid].add(m["chunk_id"])

    if by_sub_queries:
        overall_vals = []
        for sid in sorted(by_sub_queries):
            n_q = len(by_sub_queries[sid])
            n_u = len(by_sub_chunk_ids[sid])
            eff = n_u / n_q if n_q else 0.0
            overall_vals.append(eff)
            lines.append(
                f"unique_chunks_per_query: sub={sid}: "
                f"pooled_unique={n_u} n_queries={n_q} effective={eff:.2f} "
                f"redundancy_vs_20={(1 - eff / 20) * 100:.1f}%"
            )
        lines.append(
            f"unique_chunks_per_query_summary: "
            + ", ".join(f"{v:.2f}" for v in overall_vals)
        )

    # --- pairwise top-20 overlap per subsection ---
    by_sub_lists: dict[str, list[list[str]]] = defaultdict(list)
    for qid, matches in by_query.items():
        sid = matches[0].get("sub_section_id") or "?"
        # preserve rank order, take top 20 chunk ids
        ordered = sorted(matches, key=lambda m: m.get("rank") or 999)
        ids = [m.get("chunk_id") for m in ordered[:20] if m.get("chunk_id")]
        by_sub_lists[sid].append(ids)
    for sid, lists in sorted(by_sub_lists.items()):
        ov = _pairwise_overlap(lists)
        if ov is None:
            lines.append(f"pairwise_top20_overlap: sub={sid}: n/a (single query)")
        else:
            lines.append(f"pairwise_top20_overlap: sub={sid}: mean={ov:.2f} of 20 (n_queries={len(lists)})")

    # --- document mix / page coverage from dedup ---
    lines.append("--- documents (deduplicated) ---")
    all_dedup_chunks: list[dict] = []
    for sid, node in dedup.items():
        chunks = node.get("chunks") or []
        all_dedup_chunks.extend({**c, "_sub_section_id": sid} for c in chunks)
        chars = sum(len(c.get("chunk_text") or "") for c in chunks)
        sheet_chars = sum(
            len(c.get("chunk_text") or "")
            for c in chunks
            if _is_sheet(c.get("source_location"), c.get("chunking_method"))
        )
        lines.append(
            f"sub={sid}: chunks={len(chunks)} chars={chars} "
            f"sheet_chars={sheet_chars} sheet_share={(sheet_chars / chars * 100) if chars else 0:.1f}%"
        )

    # Manuel share in national_central_mandates
    ncm = (dedup.get("national_central_mandates") or {}).get("chunks") or []
    manuel = [
        c
        for c in ncm
        if "Manuel des Normes" in (c.get("document_title") or "")
    ]
    lines.append(
        f"manuel_share_national_central_mandates: {len(manuel)} of {len(ncm)}"
    )

    by_doc: dict[str, list[dict]] = defaultdict(list)
    for c in all_dedup_chunks:
        by_doc[c.get("document_title") or "?"].append(c)
    for title, chunks in sorted(by_doc.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        pages = []
        for c in chunks:
            a, b = _page_span(c.get("source_location"))
            if a is not None:
                pages.extend(range(a, (b or a) + 1))
        page_set = sorted(set(pages))
        methods = Counter(c.get("chunking_method") or "?" for c in chunks)
        types = Counter(c.get("source_type") or "?" for c in chunks)
        short = title if len(title) <= 70 else title[:67] + "..."
        page_str = ",".join(str(p) for p in page_set[:12])
        if len(page_set) > 12:
            page_str += f",...(+{len(page_set) - 12})"
        lines.append(
            f"  doc={short!r} chunks={len({c.get('chunk_id') for c in chunks})} "
            f"pages=[{page_str}] methods={dict(methods)} types={dict(types)}"
        )

    # --- chunk-type split ---
    method_counter = Counter()
    type_counter = Counter()
    method_chars = Counter()
    for c in all_dedup_chunks:
        # unique by chunk_id globally for type split of unique set
        pass
    unique_by_id = {}
    for c in all_dedup_chunks:
        unique_by_id[c.get("chunk_id")] = c
    for c in unique_by_id.values():
        method = c.get("chunking_method")
        if not method:
            method = (
                "spreadsheet_sheet_v1"
                if _is_sheet(c.get("source_location"), None)
                else "page_window_v1?"
            )
        method_counter[method] += 1
        type_counter[c.get("source_type") or "?"] += 1
        method_chars[method] += len(c.get("chunk_text") or "")
    lines.append(f"unique_chunks_total: {len(unique_by_id)}")
    lines.append(f"chunking_method_split: {dict(method_counter)}")
    lines.append(f"source_type_split: {dict(type_counter)}")
    for method, n in sorted(method_counter.items()):
        mean_sz = method_chars[method] / n if n else 0
        lines.append(f"  mean_chars[{method}]={mean_sz:.0f}")

    # sheet locator count
    sheet_locs = sum(
        1
        for c in unique_by_id.values()
        if _is_sheet(c.get("source_location"), c.get("chunking_method"))
    )
    lines.append(f"sheet_locator_chunks: {sheet_locs}")

    # --- score distribution ---
    scores = [m.get("similarity_score") for m in query_matches if m.get("similarity_score") is not None]
    uniq_scores = sorted({round(float(s), 6) for s in scores})
    if scores:
        lines.append(
            f"scores: n={len(scores)} distinct={len(uniq_scores)} "
            f"min={min(scores):.4f} max={max(scores):.4f} "
            f"mean={statistics.mean(scores):.4f}"
        )
        preview = uniq_scores[:15]
        more = f" ...(+{len(uniq_scores) - 15})" if len(uniq_scores) > 15 else ""
        lines.append(f"  distinct_values_preview: {preview}{more}")

    # metadata presence
    sample_m = query_matches[0] if query_matches else {}
    sample_c = next(iter(unique_by_id.values()), {})
    lines.append(
        "metadata_passthrough: "
        f"query_matches.source_type={'source_type' in sample_m} "
        f"query_matches.chunking_method={'chunking_method' in sample_m} "
        f"dedup.source_type={'source_type' in sample_c} "
        f"dedup.chunking_method={'chunking_method' in sample_c} "
        f"corpus_inventory={inventory is not None}"
    )

    # provenance
    passes = Counter(m.get("retrieval_pass") for m in query_matches)
    tiers_present = Counter(m.get("evidence_tier") for m in query_matches if m.get("evidence_tier"))
    expansion = sum(1 for c in unique_by_id.values() if c.get("from_expansion"))
    lines.append(f"retrieval_pass_counts: {dict(passes)}")
    if tiers_present:
        lines.append(f"evidence_tier_match_counts: {dict(tiers_present)}")
    if expansion:
        lines.append(f"expansion_chunks_unique: {expansion}")

    # --- tier recall ---
    inv_by_type = _inventory_by_type(inventory, country)
    if inv_by_type:
        lines.append("--- tier recall (unique retrieved / corpus) ---")
        retrieved_by_type = Counter(
            (c.get("source_type") or "?") for c in unique_by_id.values()
        )
        for tier in tiers:
            tname = tier["name"]
            types = tier["source_types"]
            corpus_n = sum(inv_by_type.get(t, 0) for t in types)
            retrieved_n = sum(retrieved_by_type.get(t, 0) for t in types)
            recall = (retrieved_n / corpus_n) if corpus_n else None
            recall_s = f"{recall:.3f}" if recall is not None else "n/a (absent)"
            lines.append(
                f"  tier={tname}: retrieved={retrieved_n} corpus={corpus_n} recall={recall_s}"
            )
            for t in types:
                if inv_by_type.get(t) or retrieved_by_type.get(t):
                    lines.append(
                        f"    {t}: retrieved={retrieved_by_type.get(t, 0)} "
                        f"corpus={inv_by_type.get(t, 0)}"
                    )
    else:
        lines.append("tier_recall: skipped (no corpus_inventory in artifact)")

    # expansion share if flagged
    for sid, node in dedup.items():
        chunks = node.get("chunks") or []
        if not chunks:
            continue
        total = sum(len(c.get("chunk_text") or "") for c in chunks)
        exp = sum(
            len(c.get("chunk_text") or "")
            for c in chunks
            if c.get("from_expansion")
        )
        if exp:
            lines.append(
                f"expansion_share: sub={sid} chars={exp}/{total} "
                f"({(exp / total * 100) if total else 0:.1f}%)"
            )

    lines.append("=== end ===")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path, help="Path to retrieval JSON artifact")
    parser.add_argument(
        "--tiers-yaml",
        type=Path,
        default=None,
        help="Optional section YAML to read evidence_tiers from",
    )
    args = parser.parse_args()
    tiers = DEFAULT_TIERS
    if args.tiers_yaml and args.tiers_yaml.exists():
        try:
            import yaml  # type: ignore

            spec = yaml.safe_load(args.tiers_yaml.read_text())
            # find first evidence_tiers under sub_sections
            found = None
            for sub in spec.get("sub_sections") or []:
                ret = (sub or {}).get("retrieval") or {}
                if ret.get("evidence_tiers"):
                    found = ret["evidence_tiers"]
                    break
            if found:
                tiers = found
        except Exception as e:
            print(f"WARNING: could not load tiers from YAML: {e}")
    report = evaluate(_load(args.artifact), tiers=tiers)
    print(report)


if __name__ == "__main__":
    main()
