#!/usr/bin/env python3
"""Patch notebook 09 for actor hierarchy, table rollup, and write evidence gates."""

from __future__ import annotations

import json
from pathlib import Path

NB_PATH = Path(__file__).resolve().parents[1] / "notebooks" / "09_generate_sections.ipynb"


def set_source(cell: dict, text: str) -> None:
    if not text.endswith("\n"):
        text += "\n"
    cell["source"] = text.splitlines(keepends=True)


def main() -> None:
    nb = json.loads(NB_PATH.read_text(encoding="utf-8"))
    cells = nb["cells"]

    # ── Cell 3: config ────────────────────────────────────────────────────────
    c3 = "".join(cells[3]["source"])
    c3 = c3.replace(
        "'table':    'prompts/pipeline_prompts/03_table_v01.md',",
        "'table':    'prompts/pipeline_prompts/03_table_v02.md',",
    )
    c3 = c3.replace(
        "'write':    'prompts/pipeline_prompts/04_write_v02.md',",
        "'write':    'prompts/pipeline_prompts/04_write_v03.md',",
    )
    c3 = c3.replace(
        "'edit':     'prompts/pipeline_prompts/05_edit_v01.md',",
        "'edit':     'prompts/pipeline_prompts/05_edit_v02.md',",
    )
    if "actors_hierarchy" not in c3:
        c3 = c3.replace(
            "'actors':   'prompts/pipeline_prompts/01b_actor_registry_v01.md',\n",
            "'actors':   'prompts/pipeline_prompts/01b_actor_registry_v01.md',\n"
            "    'actors_hierarchy': 'prompts/pipeline_prompts/01c_actor_hierarchy_v01.md',\n",
        )
        c3 = c3.replace(
            "'actors':   {'model': 'gpt-5.4-mini', 'reasoning': {'effort': 'medium'}},\n",
            "'actors':   {'model': 'gpt-5.4-mini', 'reasoning': {'effort': 'medium'}},\n"
            "    'actors_hierarchy': {'model': 'gpt-5.4-mini', 'reasoning': {'effort': 'medium'}},\n",
        )
        c3 = c3.replace(
            "'actors':   ['prompts/components/scope_application_rules.md'],\n",
            "'actors':   ['prompts/components/scope_application_rules.md'],\n"
            "    'actors_hierarchy': [],\n",
        )
    set_source(cells[3], c3)
    print("patched cell 3 config")

    # ── Cell 9: hierarchy helpers + call ──────────────────────────────────────
    c9 = "".join(cells[9]["source"])

    hierarchy_helpers = '''
def _apply_merge_groups(actors: list[dict], merge_groups: list[dict]) -> list[dict]:
    """Merge duplicate actor records onto canonical ids."""
    by_id = {a.get('actor_id'): dict(a) for a in actors if a.get('actor_id')}
    remap: dict[str, str] = {}
    for group in merge_groups or []:
        canon = (group.get('canonical_actor_id') or '').strip()
        members = [m for m in (group.get('member_actor_ids') or []) if m]
        if not canon or canon not in by_id or not members:
            continue
        for mid in members:
            if mid == canon or mid not in by_id:
                continue
            by_id[canon] = _merge_actor_records(by_id[canon], by_id[mid])
            by_id[canon]['actor_id'] = canon
            remap[mid] = canon
            del by_id[mid]
    # Remap any remaining parent pointers that pointed at merged ids.
    for actor in by_id.values():
        pid = actor.get('parent_actor_id')
        if pid in remap:
            actor['parent_actor_id'] = remap[pid]
    return list(by_id.values())


def _rank_org_name(name: str) -> int:
    """Lower rank = higher in the hierarchy."""
    n = _norm(name or '')
    ranks = [
        (0, ('ministere', 'ministère', 'ministry')),
        (1, ('secretariat general', 'secrétariat général', 'secretariat général')),
        (2, ('direction generale', 'direction générale')),
        (3, ('direction',)),
        (4, ('division', 'bureau', 'cellule', 'section', 'service')),
    ]
    for rank, tokens in ranks:
        if any(tok in n for tok in tokens):
            return rank
    return 50


def _infer_parent_edges(actors: list[dict]) -> list[dict]:
    """Deterministic morphology fallback for unparented institutions."""
    by_id = {a.get('actor_id'): a for a in actors if a.get('actor_id')}
    edges: list[dict] = []
    already = {
        a.get('actor_id')
        for a in actors
        if a.get('parent_actor_id') and a.get('parent_relation') == 'sub_unit_of'
    }
    # Pattern: "X du <parent name>" / "X de la <parent>" / "X des <parent>"
    for actor in actors:
        aid = actor.get('actor_id')
        if not aid or aid in already:
            continue
        if actor.get('actor_type') != 'institution':
            continue
        name = actor.get('official_name') or ''
        low = name.lower()
        parent = None
        for other in actors:
            if other.get('actor_id') == aid:
                continue
            oname = (other.get('official_name') or '').strip()
            if not oname or len(oname) < 8:
                continue
            olow = oname.lower()
            if olow in low and low != olow:
                # Prefer higher-ranked (ministry > direction > division)
                if parent is None or _rank_org_name(oname) < _rank_org_name(
                    parent.get('official_name') or ''
                ):
                    parent = other
            oacro = (other.get('acronym') or '').strip()
            if oacro and len(oacro) >= 3:
                if f' du {oacro.lower()}' in low or f'/{oacro.lower()}' in low:
                    if parent is None or _rank_org_name(oname) < _rank_org_name(
                        parent.get('official_name') or ''
                    ):
                        parent = other
        if parent is None:
            # Rank-only: attach a Division/Bureau/Cellule to a same-level Direction
            # only when name tokens clearly nest; skip if ambiguous.
            continue
        edges.append({
            'actor_id': aid,
            'parent_actor_id': parent.get('actor_id'),
            'relation_type': 'sub_unit_of',
            'parent_source': 'inferred',
        })
    return edges


def _compute_top_level_ids(actors: list[dict]) -> None:
    """Walk only sub_unit_of edges to set top_level_actor_id in place."""
    by_id = {a.get('actor_id'): a for a in actors if a.get('actor_id')}
    for actor in actors:
        aid = actor.get('actor_id')
        if not aid:
            actor['top_level_actor_id'] = None
            continue
        seen: set[str] = set()
        cur = aid
        while True:
            if cur in seen:
                break
            seen.add(cur)
            node = by_id.get(cur)
            if not node:
                break
            if node.get('parent_relation') != 'sub_unit_of':
                break
            parent = node.get('parent_actor_id')
            if not parent or parent not in by_id:
                break
            cur = parent
        actor['top_level_actor_id'] = cur


def _apply_hierarchy_result(actors: list[dict], parsed: dict) -> list[dict]:
    """Apply merge_groups + edges, then morphology fallback, then top-level ids."""
    actors = _apply_merge_groups(actors, parsed.get('merge_groups') or [])
    by_id = {a.get('actor_id'): a for a in actors if a.get('actor_id')}
    for edge in parsed.get('edges') or []:
        aid = (edge.get('actor_id') or '').strip()
        pid = (edge.get('parent_actor_id') or '').strip()
        rel = (edge.get('relation_type') or '').strip()
        if aid not in by_id or pid not in by_id or aid == pid:
            continue
        if rel not in ('sub_unit_of', 'supervised_by', 'established_by'):
            continue
        child = by_id[aid]
        # Prefer an existing explicit sub_unit_of over a weaker relation.
        if child.get('parent_relation') == 'sub_unit_of' and rel != 'sub_unit_of':
            continue
        child['parent_actor_id'] = pid
        child['parent_relation'] = rel
        child['parent_source'] = 'model'
        if not child.get('parent_body'):
            child['parent_body'] = (
                by_id[pid].get('official_name') or by_id[pid].get('acronym') or pid
            )
    for edge in _infer_parent_edges(actors):
        child = by_id.get(edge['actor_id'])
        if not child:
            continue
        if child.get('parent_actor_id') and child.get('parent_relation') == 'sub_unit_of':
            continue
        child['parent_actor_id'] = edge['parent_actor_id']
        child['parent_relation'] = 'sub_unit_of'
        child['parent_source'] = 'inferred'
        parent = by_id.get(edge['parent_actor_id'])
        if parent and not child.get('parent_body'):
            child['parent_body'] = parent.get('official_name') or parent.get('acronym')
    for actor in actors:
        actor.setdefault('parent_relation', None)
        actor.setdefault('parent_source', None)
    _compute_top_level_ids(actors)
    return actors

'''

    if "_apply_merge_groups" not in c9:
        # Insert helpers after assign_introductions function, before ACTOR_REGISTRIES
        marker = "ACTOR_REGISTRIES: dict[tuple[str, str], dict] = {}"
        if marker not in c9:
            raise RuntimeError("Could not find ACTOR_REGISTRIES marker in cell 9")
        c9 = c9.replace(marker, hierarchy_helpers + "\n" + marker)
        print("inserted hierarchy helpers")

    # Insert hierarchy call after _actors = list(_merged.values())
    hierarchy_call = '''
        # Hierarchy + dedup pass over the full actor list (one call, no chunks).
        _hier_user = json.dumps({
            'section': _section_payload(_spec),
            'actors': [
                {
                    'actor_id': a.get('actor_id'),
                    'official_name': a.get('official_name'),
                    'acronym': a.get('acronym'),
                    'surface_forms': a.get('surface_forms') or [],
                    'role_gloss': a.get('role_gloss'),
                    'level': a.get('level'),
                    'actor_type': a.get('actor_type'),
                    'gloss_source_document': a.get('gloss_source_document'),
                }
                for a in _actors
            ],
        }, ensure_ascii=False, indent=2)
        _hier_meta: dict = {}
        print(
            f'  [actors_hierarchy] {_country}/{_sid}: {len(_actors)} actor(s) ...',
            end=' ', flush=True,
        )
        if DRY_RUN:
            _hier_parsed = {'section_id': _sid, 'merge_groups': [], 'edges': []}
        else:
            _hier_raw = call_openai(
                system_prompt=RENDERED_PROMPTS['actors_hierarchy'],
                user_content=_hier_user,
                stage='actors_hierarchy',
                metadata_out=_hier_meta,
            )
            _hier_parsed = parse_strict(_hier_raw)
        assert _hier_parsed.get('section_id') == _sid
        _before_n = len(_actors)
        _actors = _apply_hierarchy_result(_actors, _hier_parsed)
        print(
            f'merges={len(_hier_parsed.get("merge_groups") or [])} '
            f'edges={len(_hier_parsed.get("edges") or [])} '
            f'actors {_before_n}->{len(_actors)}'
        )

'''

    if "[actors_hierarchy]" not in c9:
        old = "        _actors = list(_merged.values())\n\n        # Resolve parent_actor_id by matching parent_body text to another actor."
        new = (
            "        _actors = list(_merged.values())\n"
            + hierarchy_call
            + "\n        # Resolve parent_actor_id by matching parent_body text to another actor."
        )
        if old not in c9:
            # try alternate whitespace
            old = "        _actors = list(_merged.values())"
            if old not in c9:
                raise RuntimeError("Could not find _actors = list(_merged.values())")
            c9 = c9.replace(
                old,
                old + "\n" + hierarchy_call,
                1,
            )
        else:
            c9 = c9.replace(old, new)
        print("inserted hierarchy call")

    # Ensure parent resolution does not overwrite model/inferred sub_unit_of
    old_resolve = """        # Resolve parent_actor_id by matching parent_body text to another actor.
        _surface_idx = _build_surface_index(_actors)
        for _actor in _actors:
            pb = (_actor.get('parent_body') or '').strip()
            if not pb:
                continue
            parent = _surface_idx.get(_surface_key(pb))
            if parent and parent.get('actor_id') != _actor.get('actor_id'):
                _actor['parent_actor_id'] = parent.get('actor_id')
"""
    new_resolve = """        # Resolve parent_actor_id by matching parent_body text to another actor.
        # Do not overwrite a sub_unit_of edge already set by the hierarchy pass.
        _surface_idx = _build_surface_index(_actors)
        for _actor in _actors:
            if _actor.get('parent_actor_id') and _actor.get('parent_relation') == 'sub_unit_of':
                continue
            pb = (_actor.get('parent_body') or '').strip()
            if not pb:
                continue
            parent = _surface_idx.get(_surface_key(pb))
            if parent and parent.get('actor_id') != _actor.get('actor_id'):
                _actor['parent_actor_id'] = parent.get('actor_id')
                _actor.setdefault('parent_relation', 'supervised_by')
                _actor.setdefault('parent_source', 'name_match')
"""
    if old_resolve in c9:
        c9 = c9.replace(old_resolve, new_resolve)
        print("patched parent resolution")
    elif "Do not overwrite a sub_unit_of edge" not in c9:
        print("WARNING: parent resolution block not found for patch")

    # Recompute top-level after name-match parent resolution
    if "_compute_top_level_ids(_actors)" not in c9:
        c9 = c9.replace(
            "        # Derive Unclear levels from parent when possible.",
            "        _compute_top_level_ids(_actors)\n\n"
            "        # Derive Unclear levels from parent when possible.",
        )
        print("added top-level recompute")

    # Enrich identity_gaps
    old_gaps = """            'identity_gaps': [
                {
                    'actor_id': a.get('actor_id'),
                    'official_name': a.get('official_name'),
                    'missing_gloss': a.get('gloss_status') != 'evidenced',
                    'missing_parent': not bool(a.get('parent_body')),
                    'actor_type': a.get('actor_type'),
                }
                for a in _actors
                if a.get('actor_type') == 'institution'
                and (
                    a.get('gloss_status') != 'evidenced'
                    or not a.get('parent_body')
                )
            ],
"""
    new_gaps = """            'identity_gaps': [
                {
                    'actor_id': a.get('actor_id'),
                    'official_name': a.get('official_name'),
                    'missing_gloss': a.get('gloss_status') != 'evidenced',
                    'missing_parent': not bool(a.get('parent_body') or a.get('parent_actor_id')),
                    'parent_relation': a.get('parent_relation'),
                    'parent_source': a.get('parent_source'),
                    'top_level_actor_id': a.get('top_level_actor_id'),
                    'actor_type': a.get('actor_type'),
                }
                for a in _actors
                if a.get('actor_type') == 'institution'
                and (
                    a.get('gloss_status') != 'evidenced'
                    or not (a.get('parent_body') or a.get('parent_actor_id'))
                )
            ],
"""
    if old_gaps in c9:
        c9 = c9.replace(old_gaps, new_gaps)
        print("patched identity_gaps")

    set_source(cells[9], c9)

    # ── Cell 11: table stage with table_actors ────────────────────────────────
    c11 = "".join(cells[11]["source"])

    table_helpers = '''
def _build_table_actors(actor_reg: dict | None, facts_for_table: list[dict]) -> list[dict]:
    """Compute top-level table_actors allowlist with rolled_up_from children."""
    actors = list((actor_reg or {}).get('actors') or [])
    by_id = {a.get('actor_id'): a for a in actors if a.get('actor_id')}
    surface_idx = _build_surface_index(actors)
    top_ids: list[str] = []
    seen_top: set[str] = set()
    children_by_top: dict[str, list[dict]] = {}

    for fact in facts_for_table:
        for a in fact.get('actors') or []:
            reg = None
            if a.get('actor_id') and a.get('actor_id') in by_id:
                reg = by_id[a['actor_id']]
            else:
                reg = surface_idx.get(_surface_key(a.get('name', '')))
            if not reg:
                # Keep unresolved institution/category names as their own top-level row.
                fake_id = _slug_actor_id(a.get('name') or 'actor')
                a['top_level_actor_id'] = fake_id
                if fake_id not in seen_top:
                    seen_top.add(fake_id)
                    top_ids.append(fake_id)
                    by_id[fake_id] = {
                        'actor_id': fake_id,
                        'official_name': a.get('name') or fake_id,
                        'acronym': None,
                        'level': a.get('level') or 'Unclear',
                        'top_level_actor_id': fake_id,
                    }
                continue
            top_id = reg.get('top_level_actor_id') or reg.get('actor_id')
            a['actor_id'] = reg.get('actor_id')
            a['top_level_actor_id'] = top_id
            if top_id not in seen_top:
                seen_top.add(top_id)
                top_ids.append(top_id)
            if reg.get('actor_id') != top_id and reg.get('parent_relation') == 'sub_unit_of':
                bucket = children_by_top.setdefault(top_id, [])
                if not any(c.get('actor_id') == reg.get('actor_id') for c in bucket):
                    bucket.append({
                        'actor_id': reg.get('actor_id'),
                        'official_name': reg.get('official_name'),
                        'acronym': reg.get('acronym'),
                    })

    out: list[dict] = []
    for tid in top_ids:
        top = by_id.get(tid) or {
            'actor_id': tid,
            'official_name': tid,
            'acronym': None,
            'level': 'Unclear',
        }
        out.append({
            'actor_id': tid,
            'official_name': top.get('official_name') or tid,
            'acronym': top.get('acronym'),
            'level': top.get('level') or 'Unclear',
            'rolled_up_from': children_by_top.get(tid, []),
        })
    return out

'''

    if "_build_table_actors" not in c11:
        c11 = table_helpers + c11
        print("inserted table helpers")

    # Inject table_actors into each table item and resolve actors on facts
    old_item = """                _table_items.append({
                    'table_id': _tid,
                    'item_id':  _tid,
                    'label':    _table.get('title', _tid),
                    'definition': _collapse_text(_table.get('row_definition', '')),
                    'include_sub_sections': _included_subs,
                    'coverage': {
                        'coverage_score': 1 if _facts_for_table else 0,
                        'usable_fact_ids': [_f['fact_id'] for _f in _facts_for_table],
                    },
                    'facts': _facts_for_table,
                })
"""
    new_item = """                _table_actors = _build_table_actors(
                    ACTOR_REGISTRIES.get(_key), _facts_for_table
                )
                _table_items.append({
                    'table_id': _tid,
                    'item_id':  _tid,
                    'label':    _table.get('title', _tid),
                    'definition': _collapse_text(_table.get('row_definition', '')),
                    'include_sub_sections': _included_subs,
                    'coverage': {
                        'coverage_score': 1 if _facts_for_table else 0,
                        'usable_fact_ids': [_f['fact_id'] for _f in _facts_for_table],
                    },
                    'table_actors': _table_actors,
                    'facts': _facts_for_table,
                })
"""
    if old_item in c11:
        c11 = c11.replace(old_item, new_item)
        print("patched table_items to include table_actors")
    elif "table_actors" not in c11:
        raise RuntimeError("Could not patch table_items block")

    set_source(cells[11], c11)

    # ── Cell 12: write gates + gap guard ──────────────────────────────────────
    c12 = "".join(cells[12]["source"])

    old_para_loop = """            _paragraphs: list[dict] = []
            for _para in _sub.get('paragraphs', []):
                _pid = _para['id']
                _coverage = [
                    q for q in _cov_item.get('question_coverage', [])
                    if q.get('paragraph_id') == _pid
                ]
                _usable = set(fid for q in _coverage for fid in q.get('usable_fact_ids', []))
                _facts_for_write = []
                for _f in _ext_item.get('facts', []):
                    if _f['fact_id'] not in _usable:
                        continue
                    if _para.get('requires_institution_actor'):
                        _inst = [
                            a for a in (_f.get('actors') or [])
                            if (a.get('actor_type') or 'institution') == 'institution'
                        ]
                        if not _inst:
                            continue
                    _facts_for_write.append({
                        'fact_id':    _f['fact_id'],
                        'fact':       _f.get('fact', ''),
                        'actors':     _f.get('actors', []),
                        'citation_id': _f2c.get(_f['fact_id'], ''),
                    })
                _intro = _intro_map.get(_pid, {
                    'actors_to_introduce': [],
                    'actors_already_introduced': [],
                })
                _paragraphs.append({
                    'paragraph_id': _pid,
                    'purpose': _collapse_text(_para.get('purpose', '')),
                    'paragraph_questions': [
                        _collapse_text(q) for q in _para.get('paragraph_questions', [])
                    ],
                    'maximum_words': _para.get('maximum_words'),
                    'paragraph_writing_instructions': _para.get('paragraph_writing_instructions', []),
                    'coverage': _coverage,
                    'facts': _facts_for_write,
                    'actors_to_introduce': _intro.get('actors_to_introduce', []),
                    'actors_already_introduced': _intro.get('actors_already_introduced', []),
                })
"""

    new_para_loop = """            # Index all facts across sub-sections for cross-sub-section write pooling.
            _all_facts_by_id: dict[str, dict] = {
                _f['fact_id']: _f
                for _item in _ext_art.get('items', [])
                for _f in _item.get('facts', [])
            }
            _supports_by_para: dict[str, list[str]] = {}
            for _fid, _f in _all_facts_by_id.items():
                for _sup in _f.get('supports') or []:
                    _spid = _sup.get('paragraph_id')
                    if _spid:
                        _supports_by_para.setdefault(_spid, []).append(_fid)

            _paragraphs: list[dict] = []
            _gap_overrides: dict[str, str] = {}
            for _para in _sub.get('paragraphs', []):
                _pid = _para['id']
                _coverage = [
                    q for q in _cov_item.get('question_coverage', [])
                    if q.get('paragraph_id') == _pid
                ]
                _usable = set(fid for q in _coverage for fid in q.get('usable_fact_ids', []))
                # Cross-sub-section: start from facts whose supports name this paragraph,
                # plus coverage-usable facts (which may omit supports).
                _candidate_ids = list(dict.fromkeys(
                    list(_usable) + list(_supports_by_para.get(_pid, []))
                ))
                if len(_usable) < 3:
                    for _fid in _supports_by_para.get(_pid, []):
                        if _fid not in _candidate_ids:
                            _candidate_ids.append(_fid)
                _facts_for_write = []
                for _fid in _candidate_ids:
                    _f = _all_facts_by_id.get(_fid)
                    if not _f:
                        continue
                    if _para.get('requires_institution_actor'):
                        _ok = [
                            a for a in (_f.get('actors') or [])
                            if (a.get('actor_type') or 'institution') != 'individual_role'
                        ]
                        if not _ok:
                            continue
                    _entry = {
                        'fact_id':    _f['fact_id'],
                        'fact':       _f.get('fact', ''),
                        'actors':     _f.get('actors', []),
                        'citation_id': _f2c.get(_f['fact_id'], ''),
                    }
                    if _fid not in _usable:
                        _entry['_admitted_by'] = 'supports_fallback'
                    _facts_for_write.append(_entry)
                # Prefer coverage-usable first; cap at 8.
                _facts_for_write.sort(
                    key=lambda x: 0 if x['fact_id'] in _usable else 1
                )
                _facts_for_write = _facts_for_write[:8]
                if not _facts_for_write:
                    _purpose = _collapse_text(_para.get('purpose', '')).rstrip('.')
                    _gap_text = (
                        f"The sources reviewed do not provide enough evidence "
                        f"to answer this paragraph's subject"
                        + (f" ({_purpose})" if _purpose else "")
                        + "."
                    )
                    _gap_overrides[_pid] = _gap_text
                _intro = _intro_map.get(_pid, {
                    'actors_to_introduce': [],
                    'actors_already_introduced': [],
                })
                _paragraphs.append({
                    'paragraph_id': _pid,
                    'purpose': _collapse_text(_para.get('purpose', '')),
                    'paragraph_questions': [
                        _collapse_text(q) for q in _para.get('paragraph_questions', [])
                    ],
                    'maximum_words': _para.get('maximum_words'),
                    'paragraph_writing_instructions': _para.get('paragraph_writing_instructions', []),
                    'coverage': _coverage,
                    'facts': _facts_for_write,
                    'actors_to_introduce': _intro.get('actors_to_introduce', []),
                    'actors_already_introduced': _intro.get('actors_already_introduced', []),
                })
"""

    if old_para_loop in c12:
        c12 = c12.replace(old_para_loop, new_para_loop)
        print("patched write paragraph fact loop")
    elif "_supports_by_para" not in c12:
        raise RuntimeError("Could not find write paragraph loop to patch")

    # After parse, apply gap overrides and record fact counts alongside word counts.
    old_wc = """            # Record observed word counts for introduction-budget review.
            for _p in _parsed.get('paragraphs') or []:
                _md = _p.get('markdown') or ''
                _p['_word_count'] = len(_md.split()) if _md.strip() else 0
"""
    new_wc = """            # Apply zero-fact gap overrides; record fact / gap / word metadata.
            _facts_by_pid = {p['paragraph_id']: p.get('facts') or [] for p in _paragraphs}
            for _p in _parsed.get('paragraphs') or []:
                _pid = _p.get('paragraph_id')
                _fc = len(_facts_by_pid.get(_pid, []))
                _p['_fact_count'] = _fc
                if _pid in _gap_overrides:
                    _p['markdown'] = _gap_overrides[_pid]
                    _p['_evidence_gap'] = True
                else:
                    _p['_evidence_gap'] = bool(_fc < 2)
                _md = _p.get('markdown') or ''
                _p['_word_count'] = len(_md.split()) if _md.strip() else 0
"""
    if old_wc in c12:
        c12 = c12.replace(old_wc, new_wc)
        print("patched word-count / gap metadata block")
    elif "_evidence_gap" not in c12:
        raise RuntimeError("Could not find word-count block to patch for gap metadata")

    set_source(cells[12], c12)

    NB_PATH.write_text(json.dumps(nb, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {NB_PATH}")


if __name__ == "__main__":
    main()
