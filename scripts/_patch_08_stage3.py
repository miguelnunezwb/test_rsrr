#!/usr/bin/env python3
"""Stage 3: weighted evidence-tier additive union pass in 08_retrieve.ipynb."""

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


def find_cell(predicate) -> int:
    for i, c in enumerate(nb["cells"]):
        if predicate("".join(c.get("source") or [])):
            return i
    raise LookupError("cell not found")


# --- cell 10: tier budget constant ---
idx10 = find_cell(lambda s: "QUERY_TYPE:" in s and "ENABLED_COUNTRIES" in s)
src = get_src(idx10)
if "TIER_CHAR_BUDGET_PER_SUBSECTION" not in src:
    needle = "ENABLE_BROAD_DISCOVERY: bool = True   # run broad section-question discovery pass\n"
    assert needle in src
    src = src.replace(
        needle,
        needle
        + "\n"
        + "# -- Evidence tiers (Stage 3) ------------------------------------------------\n"
        + "# Character budget for weight-proportional tier shares in the additive\n"
        + "# tier union pass. Distinct from notebook 09's extraction budget.\n"
        + "TIER_CHAR_BUDGET_PER_SUBSECTION: int = 140_000\n",
    )
    src = src.replace(
        "print(f'Broad discovery       : {ENABLE_BROAD_DISCOVERY}')\n",
        "print(f'Broad discovery       : {ENABLE_BROAD_DISCOVERY}')\n"
        "print(f'Tier char budget      : {TIER_CHAR_BUDGET_PER_SUBSECTION}')\n",
    )
set_src(idx10, src)

# --- Move _load_corpus_inventory out of artifact cell into retrieve_chunks cell ---
idx_art = find_cell(lambda s: "def _build_artifact(" in s and "CORPUS_INVENTORY" in s)
idx_ret = find_cell(lambda s: "def retrieve_chunks(" in s and "_RETRIEVAL_COLUMNS" in s)
art_src = get_src(idx_art)
ret_src = get_src(idx_ret)

# Extract inventory function from artifact cell if present
marker_start = "def _load_corpus_inventory(countries: list) -> dict:"
marker_end = "def _fs(section_id: str) -> str:"
if marker_start in art_src and marker_end in art_src:
    start = art_src.index(marker_start)
    end = art_src.index(marker_end)
    inventory_fn = art_src[start:end]
    art_src = art_src[:start] + art_src[end:]
    if "def _load_corpus_inventory" not in ret_src:
        # append before final prints
        ret_src = ret_src.rstrip() + "\n\n" + inventory_fn
        if not ret_src.endswith("\n"):
            ret_src += "\n"
        # keep the existing print lines at end of retrieve cell — they may be before the fn now.
        # Re-add prints after fn for clarity.
        ret_src += (
            "\nprint('_load_corpus_inventory defined.')\n"
        )
    set_src(idx_ret, ret_src)
    set_src(idx_art, art_src)
    print("moved _load_corpus_inventory to retrieve_chunks cell")
else:
    print("inventory fn already moved or unexpected layout")

# Reload src after possible moves
idx_pool = find_cell(lambda s: "def _pool_and_deduplicate" in s)
src = get_src(idx_pool)
old = """            node['_seen'][cid] = {
                'chunk_id':               cid,
                'document_id':            m['document_id'],
                'document_title':         m['document_title'],
                'source_location':        m['source_location'],
                'source_language':        m['source_language'],
                'source_type':            m.get('source_type') or '',
                'chunking_method':        m.get('chunking_method') or '',
                'chunk_text':             m['chunk_text'],
                'retrieved_by_query_ids': [],
            }
        if m['query_id'] not in node['_cqids'][cid]:
            node['_cqids'][cid].append(m['query_id'])"""
new = """            node['_seen'][cid] = {
                'chunk_id':               cid,
                'document_id':            m['document_id'],
                'document_title':         m['document_title'],
                'source_location':        m['source_location'],
                'source_language':        m['source_language'],
                'source_type':            m.get('source_type') or '',
                'chunking_method':        m.get('chunking_method') or '',
                'chunk_text':             m['chunk_text'],
                'retrieved_by_query_ids': [],
                'evidence_tiers':         [],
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
if "evidence_tiers" not in src:
    assert old in src, "dedup block not found"
    src = src.replace(old, new)
    set_src(idx_pool, src)
    print("updated pool provenance")
else:
    print("pool provenance already present")

# --- Insert tier cell after RAW_MATCHES execution cell ---
idx_raw = find_cell(lambda s: "Total raw match records:" in s and "RAW_MATCHES.append" in s)
already = any(
    "Stage 3: weighted evidence-tier" in "".join(c.get("source") or [])
    for c in nb["cells"]
)

tier_cell_source = Path("scripts/_stage3_tier_cell.py").read_text()
if not already:
    new_cell = {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": tier_cell_source.splitlines(keepends=True),
    }
    nb["cells"].insert(idx_raw + 1, new_cell)
    print(f"inserted tier cell at {idx_raw + 1}")
else:
    # refresh content
    for i, c in enumerate(nb["cells"]):
        if "Stage 3: weighted evidence-tier" in "".join(c.get("source") or []):
            set_src(i, tier_cell_source)
            print(f"refreshed tier cell at {i}")
            break

# --- Artifact cell: keep CORPUS_INVENTORY load (idempotent) and attach tier stats ---
idx_art = find_cell(lambda s: "def _build_artifact(" in s)
art_src = get_src(idx_art)
if "tier_pass_stats" not in art_src:
    # Add tier stats into counts if TIER_PASS_STATS exists
    old_counts_end = """            'deduplicated_chunks_by_sub_section': dedup_count_by_sub_section,
            'characters_by_sub_section':    characters_by_sub_section,
        },
    }"""
    new_counts_end = """            'deduplicated_chunks_by_sub_section': dedup_count_by_sub_section,
            'characters_by_sub_section':    characters_by_sub_section,
            'tier_pass_stats_by_sub_section': {
                sub_section_id: (
                    TIER_PASS_STATS.get((country, section_id, sub_section_id), [])
                    if 'TIER_PASS_STATS' in globals() else []
                )
                for sub_section_id in my_dedup
            },
        },
    }"""
    assert old_counts_end in art_src, "counts end block not found"
    art_src = art_src.replace(old_counts_end, new_counts_end)
    set_src(idx_art, art_src)
    print("added tier_pass_stats to artifact counts")

# Ensure artifact cell still loads inventory if missing (tier cell also loads)
art_src = get_src(idx_art)
if "CORPUS_INVENTORY = _load_corpus_inventory" not in art_src:
    raise RuntimeError("artifact cell missing CORPUS_INVENTORY load")
# Make load reuse existing if tier cell already populated it
art_src = art_src.replace(
    "CORPUS_INVENTORY = _load_corpus_inventory(ENABLED_COUNTRIES)",
    "CORPUS_INVENTORY = CORPUS_INVENTORY if ('CORPUS_INVENTORY' in globals() and CORPUS_INVENTORY) else _load_corpus_inventory(ENABLED_COUNTRIES)",
)
set_src(idx_art, art_src)

nb_path.write_text(json.dumps(nb, indent=2, ensure_ascii=False) + "\n")
print("Stage 3 notebook patch complete")
