#!/usr/bin/env python3
"""Stage 4: insert neighbour-expansion cell and provenance wiring."""

from __future__ import annotations

import json
from pathlib import Path

nb_path = Path("notebooks/08_retrieve.ipynb")
nb = json.loads(nb_path.read_text())


def get_src(i: int) -> str:
    return "".join(nb["cells"][i].get("source") or [])


def set_src(i: int, text: str) -> None:
    if not text.endswith("\n"):
        text += "\n"
    nb["cells"][i]["source"] = text.splitlines(keepends=True)


def find_cell(pred) -> int:
    for i, c in enumerate(nb["cells"]):
        if pred("".join(c.get("source") or [])):
            return i
    raise LookupError("cell not found")


# Insert expansion cell after Stage 3 tier cell
idx_tier = find_cell(lambda s: "Stage 3: weighted evidence-tier" in s)
expand_src = Path("scripts/_stage4_expand_cell.py").read_text()
already = any(
    "Stage 4: neighbour expansion" in "".join(c.get("source") or [])
    for c in nb["cells"]
)
if not already:
    nb["cells"].insert(
        idx_tier + 1,
        {
            "cell_type": "code",
            "execution_count": None,
            "metadata": {},
            "outputs": [],
            "source": expand_src.splitlines(keepends=True),
        },
    )
    print(f"inserted expansion cell at {idx_tier + 1}")
else:
    idx_exp = find_cell(lambda s: "Stage 4: neighbour expansion" in s)
    set_src(idx_exp, expand_src)
    print(f"refreshed expansion cell at {idx_exp}")

# Pool: carry from_expansion
idx_pool = find_cell(lambda s: "def _pool_and_deduplicate" in s)
src = get_src(idx_pool)
if "from_expansion" not in src:
    old = """                'evidence_tiers':         [],
                'retrieval_passes':       [],
            }
        if m['query_id'] not in node['_cqids'][cid]:
            node['_cqids'][cid].append(m['query_id'])
        et = m.get('evidence_tier')
        if et and et not in node['_seen'][cid]['evidence_tiers']:
            node['_seen'][cid]['evidence_tiers'].append(et)
        rp = m.get('retrieval_pass')
        if rp and rp not in node['_seen'][cid]['retrieval_passes']:
            node['_seen'][cid]['retrieval_passes'].append(rp)"""
    new = """                'evidence_tiers':         [],
                'retrieval_passes':       [],
                'from_expansion':         False,
            }
        if m['query_id'] not in node['_cqids'][cid]:
            node['_cqids'][cid].append(m['query_id'])
        et = m.get('evidence_tier')
        if et and et not in node['_seen'][cid]['evidence_tiers']:
            node['_seen'][cid]['evidence_tiers'].append(et)
        rp = m.get('retrieval_pass')
        if rp and rp not in node['_seen'][cid]['retrieval_passes']:
            node['_seen'][cid]['retrieval_passes'].append(rp)
        if m.get('from_expansion'):
            node['_seen'][cid]['from_expansion'] = True
            if m.get('expanded_from_chunk_id'):
                node['_seen'][cid]['expanded_from_chunk_id'] = m.get('expanded_from_chunk_id')"""
    assert old in src
    src = src.replace(old, new)
    set_src(idx_pool, src)
    print("pool updated for from_expansion")

# Artifact counts: expansion stats
idx_art = find_cell(lambda s: "def _build_artifact(" in s)
src = get_src(idx_art)
if "expansion_stats_by_sub_section" not in src:
    old = """            'tier_pass_stats_by_sub_section': {
                sub_section_id: (
                    TIER_PASS_STATS.get((country, section_id, sub_section_id), [])
                    if 'TIER_PASS_STATS' in globals() else []
                )
                for sub_section_id in my_dedup
            },
        },
    }"""
    new = """            'tier_pass_stats_by_sub_section': {
                sub_section_id: (
                    TIER_PASS_STATS.get((country, section_id, sub_section_id), [])
                    if 'TIER_PASS_STATS' in globals() else []
                )
                for sub_section_id in my_dedup
            },
            'expansion_stats_by_sub_section': {
                sub_section_id: (
                    EXPANSION_STATS.get((country, section_id, sub_section_id), {})
                    if 'EXPANSION_STATS' in globals() else {}
                )
                for sub_section_id in my_dedup
            },
        },
    }"""
    assert old in src
    src = src.replace(old, new)
    set_src(idx_art, src)
    print("artifact counts include expansion stats")

nb_path.write_text(json.dumps(nb, indent=2, ensure_ascii=False) + "\n")
print("Stage 4 patch complete")
