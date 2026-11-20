"""Graph expansion policy, seeds, budget, and eligibility for retrieval.

Notebook 08 can pull extra chunks by walking the knowledge graph. This
module holds the rules for that pass as plain Python, so tests run without
Spark or Databricks.

A section YAML may switch graph expansion on for one sub-section, and a
paragraph or table may override it. A missing field means off. Example:

    retrieval:
      graph_expansion:
        enabled: true
        max_hops: 1
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping, Optional, Sequence

# Retrieval passes that add context. They never count as seeds.
EXPANSION_PASSES = frozenset(
    {"graph_expansion", "neighbour_expansion", "confirmed_parent", "likely_parent"}
)

DEFAULT_MAX_HOPS = 1
MAX_ALLOWED_HOPS = 3
_ALLOWED_KEYS = {"enabled", "max_hops"}


@dataclass(frozen=True)
class GraphPolicy:
    """Whether graph expansion is on, and how many hops it may walk."""

    enabled: bool = False
    max_hops: int = DEFAULT_MAX_HOPS


GRAPH_OFF = GraphPolicy(enabled=False, max_hops=0)


def parse_graph_expansion(raw: Any, *, where: str) -> Optional[GraphPolicy]:
    """Parse one ``graph_expansion`` value from YAML.

    Takes the raw value and a label such as ``"sub_section 'x'"`` for error
    messages. Returns ``None`` when the value is missing, so the caller can
    fall back to a wider level. Raises ``ValueError`` for a bad shape.
    ``enabled`` must be a real boolean. ``max_hops`` must be an integer from
    1 to 3 and defaults to 1.
    """
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        raise ValueError(f"{where}: graph_expansion must be a mapping, got {type(raw).__name__}")
    unknown = sorted(set(raw) - _ALLOWED_KEYS)
    if unknown:
        raise ValueError(f"{where}: unknown graph_expansion keys {unknown}")
    enabled = raw.get("enabled")
    if not isinstance(enabled, bool):
        raise ValueError(f"{where}: graph_expansion.enabled must be true or false")
    hops = raw.get("max_hops", DEFAULT_MAX_HOPS)
    if isinstance(hops, bool) or not isinstance(hops, int) or not 1 <= hops <= MAX_ALLOWED_HOPS:
        raise ValueError(
            f"{where}: graph_expansion.max_hops must be an integer from 1 to {MAX_ALLOWED_HOPS}"
        )
    return GraphPolicy(enabled=enabled, max_hops=hops if enabled else 0)


def _policy_of(node: Mapping[str, Any], *, where: str) -> Optional[GraphPolicy]:
    retrieval = node.get("retrieval")
    if retrieval is None:
        return None
    if not isinstance(retrieval, Mapping):
        raise ValueError(f"{where}: retrieval must be a mapping")
    return parse_graph_expansion(retrieval.get("graph_expansion"), where=where)


def graph_policy_errors(sub_section: Mapping[str, Any]) -> list[str]:
    """Return validation errors for graph policy fields in one sub-section.

    Checks the sub-section, each paragraph, and each table. An empty list
    means every field is valid or missing.
    """
    errors: list[str] = []
    sub_id = sub_section.get("id", "?")
    nodes: list[tuple[Mapping[str, Any], str]] = [(sub_section, f"sub_section '{sub_id}'")]
    nodes += [(p, f"paragraph '{p.get('id', '?')}'") for p in sub_section.get("paragraphs") or []]
    nodes += [(t, f"table '{t.get('id', '?')}'") for t in sub_section.get("tables") or []]
    for node, where in nodes:
        try:
            _policy_of(node, where=where)
        except ValueError as exc:
            errors.append(str(exc))
    return errors


def resolve_graph_policy(
    sub_section: Mapping[str, Any],
    *,
    paragraph_id: Optional[str] = None,
    table_id: Optional[str] = None,
) -> GraphPolicy:
    """Return the policy for one seed hit.

    A paragraph or table override wins. Otherwise the sub-section policy
    applies. A missing field at every level means off.
    """
    if paragraph_id:
        for para in sub_section.get("paragraphs") or []:
            if para.get("id") == paragraph_id:
                found = _policy_of(para, where=f"paragraph '{paragraph_id}'")
                if found is not None:
                    return found
    if table_id:
        for table in sub_section.get("tables") or []:
            if table.get("id") == table_id:
                found = _policy_of(table, where=f"table '{table_id}'")
                if found is not None:
                    return found
    found = _policy_of(sub_section, where=f"sub_section '{sub_section.get('id', '?')}'")
    return found if found is not None else GRAPH_OFF


def unique_seed_chunks(
    raw_matches: Iterable[Mapping[str, Any]],
    *,
    country: str,
    section_id: str,
    sub_section_id: str,
) -> list[dict]:
    """Return one seed row for each chunk found by an ordinary or tier hit.

    Takes ``RAW_MATCHES`` rows. Keeps rows of this country, section, and
    sub-section. Skips graph, neighbour, and parent hits, so expansion never
    seeds more expansion. Keeps the first row for each chunk id, which holds
    the paragraph or table that found it.
    """
    seen: set[str] = set()
    out: list[dict] = []
    for m in raw_matches:
        if (
            m.get("country") != country
            or m.get("section_id") != section_id
            or m.get("sub_section_id") != sub_section_id
            or m.get("retrieval_pass") in EXPANSION_PASSES
        ):
            continue
        cid = str(m.get("chunk_id") or "").strip()
        if not cid or cid in seen:
            continue
        seen.add(cid)
        out.append(dict(m))
    return out


def graph_budget(seed_rows: Sequence[Mapping[str, Any]], share: float) -> int:
    """Return the character budget for graph additions.

    The budget is ``share`` times the characters of the unique seed chunks.
    A chunk that many queries found counts once.
    """
    chars = sum(len(str(r.get("chunk_text") or "")) for r in seed_rows)
    return int(chars * float(share)) if chars else 0


# -- Eligibility -------------------------------------------------------------


@dataclass(frozen=True)
class Eligibility:
    """Which gold chunks may be added by an expansion pass.

    ``source_types`` is empty when the sub-section declares no evidence tier.
    An empty tuple means any source type is allowed.
    """

    country: str
    step_number: int
    chunking_method: Optional[str] = None
    source_types: tuple[str, ...] = ()


def eligibility_for_sub_section(
    sub_section: Mapping[str, Any], *, country: str, step_number: int
) -> Eligibility:
    """Build the eligibility rule from a sub-section's retrieval block."""
    retrieval = sub_section.get("retrieval") or {}
    types: list[str] = []
    for tier in retrieval.get("evidence_tiers") or []:
        for st in tier.get("source_types") or []:
            if st not in types:
                types.append(st)
    return Eligibility(
        country=country,
        step_number=int(step_number),
        chunking_method=retrieval.get("chunking_method") or None,
        source_types=tuple(types),
    )


def _q(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def eligibility_where(elig: Eligibility) -> str:
    """Return the SQL ``WHERE`` fragment for an eligibility rule.

    The fetch uses this fragment, and :func:`is_eligible_row` re-checks each
    returned row, so the two cannot drift apart.
    """
    parts = [f"country = {_q(elig.country)}", f"step_number = {int(elig.step_number)}"]
    if elig.chunking_method:
        parts.append(f"chunking_method = {_q(elig.chunking_method)}")
    if elig.source_types:
        parts.append("source_type IN (" + ", ".join(_q(t) for t in elig.source_types) + ")")
    return " AND ".join(parts)


def is_eligible_row(row: Mapping[str, Any], elig: Eligibility) -> bool:
    """Return True when a fetched chunk row meets the eligibility rule."""
    if str(row.get("country") or "") != elig.country:
        return False
    try:
        if int(row.get("step_number")) != int(elig.step_number):
            return False
    except (TypeError, ValueError):
        return False
    if elig.chunking_method and row.get("chunking_method") != elig.chunking_method:
        return False
    if elig.source_types and row.get("source_type") not in elig.source_types:
        return False
    return True


# -- Choosing additions ------------------------------------------------------


def seed_refs_for_chunks(
    edges: Sequence[Any],
    seed_rows: Sequence[Mapping[str, Any]],
) -> dict[str, dict]:
    """Map each candidate chunk to the seed that reached it.

    Takes walked edges (``GraphEdge``) and seed rows. For each edge source
    chunk, the first edge in walk order wins. The result holds the real
    ``seed_chunk_id`` and that seed's ``paragraph_id`` and ``table_id``.
    """
    seed_by_id = {str(r.get("chunk_id")): r for r in seed_rows}
    out: dict[str, dict] = {}
    for edge in edges:
        cid = str(getattr(edge, "source_chunk_id", "") or "")
        if not cid or cid in out:
            continue
        seed = seed_by_id.get(str(getattr(edge, "seed_chunk_id", "")), {})
        out[cid] = {
            "seed_chunk_id": str(getattr(edge, "seed_chunk_id", "") or ""),
            "seed_paragraph_id": seed.get("paragraph_id"),
            "seed_table_id": seed.get("table_id"),
            "evidence_tier": seed.get("evidence_tier"),
        }
    return out


def order_candidates(candidate_ids: Sequence[str], ranked_ids: Sequence[str]) -> list[str]:
    """Order candidates by a relevance ranking.

    Takes candidate ids in walk order and ids ranked by a search query that
    was filtered to the candidates. Ranked ids come first, in rank order. Any
    candidate the search did not return follows, in walk order.
    """
    cand = list(dict.fromkeys(candidate_ids))
    allowed = set(cand)
    ranked = [c for c in dict.fromkeys(ranked_ids) if c in allowed]
    rest = [c for c in cand if c not in set(ranked)]
    return ranked + rest


def plan_graph_additions(
    ordered_candidate_ids: Sequence[str],
    rows_by_id: Mapping[str, Mapping[str, Any]],
    *,
    present_ids: Iterable[str],
    budget: int,
    seed_refs: Mapping[str, Mapping[str, Any]],
    eligibility: Eligibility,
) -> tuple[list[dict], dict]:
    """Pick graph additions within a character budget.

    Takes candidates in ranked order, the fetched gold rows, the chunk ids
    already present for this sub-section (ordinary, tier, neighbour, parent,
    and earlier graph hits), the budget, the seed reference for each
    candidate, and the eligibility rule.

    A chunk that is already present is dropped before it is charged, so it
    never uses budget. A row that is missing or not eligible is skipped. An
    addition stops the loop when it does not fit. Returns
    ``(additions, stats)``. Each addition holds the row plus its actual
    ``seed_chunk_id`` and ``seed_paragraph_id``.
    """
    present = {str(c) for c in present_ids}
    additions: list[dict] = []
    charged = 0
    stats = {"duplicates_dropped": 0, "ineligible": 0, "missing_rows": 0, "over_budget": 0}
    for cid in ordered_candidate_ids:
        cid = str(cid)
        if cid in present:
            stats["duplicates_dropped"] += 1
            continue
        row = rows_by_id.get(cid)
        if row is None:
            stats["missing_rows"] += 1
            continue
        if not is_eligible_row(row, eligibility):
            stats["ineligible"] += 1
            continue
        cost = len(str(row.get("chunk_text") or ""))
        if budget <= 0 or charged + cost > budget:
            stats["over_budget"] += 1
            break
        charged += cost
        present.add(cid)
        ref = seed_refs.get(cid, {})
        additions.append({**dict(row), **ref, "chars": cost})
    stats["added_chunks"] = len(additions)
    stats["added_chars"] = charged
    stats["budget"] = int(budget)
    return additions, stats


RankFn = Callable[[Sequence[str]], Sequence[str]]


__all__ = [
    "DEFAULT_MAX_HOPS",
    "EXPANSION_PASSES",
    "Eligibility",
    "GRAPH_OFF",
    "GraphPolicy",
    "eligibility_for_sub_section",
    "eligibility_where",
    "graph_budget",
    "graph_policy_errors",
    "is_eligible_row",
    "order_candidates",
    "parse_graph_expansion",
    "plan_graph_additions",
    "resolve_graph_policy",
    "seed_refs_for_chunks",
    "unique_seed_chunks",
]
