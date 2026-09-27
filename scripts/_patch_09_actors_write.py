#!/usr/bin/env python3
"""Insert actor-registry stage and update write/manifest cells in notebook 09."""
from __future__ import annotations

import json
from pathlib import Path

NB_PATH = Path('notebooks/09_generate_sections.ipynb')
nb = json.loads(NB_PATH.read_text())


def src_lines(text: str) -> list[str]:
    if not text.endswith('\n'):
        text += '\n'
    return text.splitlines(keepends=True)


ACTORS_CELL = r'''# ── Step 8b: Actor registry stage ─────────────────────────────────────────────
# Builds a canonical actor registry from extracted actor names + the full
# retrieval chunk pool. Extends the citation registry with gloss citations and
# rewrites individual_role actors onto their parent institutions before coverage.

import re as _re_actors
import unicodedata as _ud_actors


def _slug_actor_id(text: str) -> str:
    raw = (text or '').strip().lower()
    raw = _ud_actors.normalize('NFKD', raw)
    raw = ''.join(ch for ch in raw if not _ud_actors.combining(ch))
    raw = _re_actors.sub(r'[^a-z0-9]+', '_', raw).strip('_')
    return raw[:64] or 'actor'


def _surface_key(name: str) -> str:
    return _norm(name or '')


def _union_chunk_pool(retrieval_art: dict) -> list[dict]:
    """Union chunks across all sub_sections, deduped by chunk_id."""
    out: list[dict] = []
    seen: set[str] = set()
    for node in (retrieval_art.get('deduplicated_chunks') or {}).values():
        for c in node.get('chunks') or []:
            cid = c.get('chunk_id') or ''
            if not cid or cid in seen:
                continue
            seen.add(cid)
            out.append(c)
    return out


def _harvest_actor_names(ext_art: dict) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for item in ext_art.get('items') or []:
        for fact in item.get('facts') or []:
            for actor in fact.get('actors') or []:
                name = (actor.get('name') or '').strip()
                if not name:
                    continue
                key = _surface_key(name)
                if key in seen:
                    continue
                seen.add(key)
                names.append(name)
    return names


def _merge_actor_records(existing: dict, incoming: dict) -> dict:
    out = dict(existing)
    for fld in (
        'official_name', 'acronym', 'name_translation', 'parent_body',
        'parent_actor_id', 'role_gloss', 'gloss_excerpt', 'gloss_chunk_id',
        'gloss_source_document', 'gloss_location', 'gloss_status', 'level',
        'actor_type',
    ):
        if (not out.get(fld) or out.get(fld) in (None, '', 'Unclear', 'name_only')) and incoming.get(fld):
            # Prefer evidenced gloss / explicit parent / clearer level.
            if fld == 'gloss_status' and out.get('gloss_status') == 'evidenced':
                continue
            if fld == 'level' and out.get('level') and out.get('level') != 'Unclear':
                continue
            out[fld] = incoming.get(fld)
        elif fld == 'gloss_status' and incoming.get(fld) == 'evidenced':
            out[fld] = 'evidenced'
            for g in (
                'role_gloss', 'gloss_excerpt', 'gloss_chunk_id',
                'gloss_source_document', 'gloss_location',
            ):
                if incoming.get(g):
                    out[g] = incoming.get(g)
        elif fld == 'parent_body' and incoming.get(fld) and not out.get(fld):
            out[fld] = incoming.get(fld)
    forms = list(out.get('surface_forms') or [])
    for s in incoming.get('surface_forms') or []:
        if s and s not in forms:
            forms.append(s)
    out['surface_forms'] = forms
    if incoming.get('official_name') and (
        not out.get('official_name')
        or len(str(incoming.get('official_name'))) > len(str(out.get('official_name') or ''))
    ):
        out['official_name'] = incoming.get('official_name')
    return out


def _actor_intro_payload(actor: dict) -> dict:
    return {
        'actor_id': actor.get('actor_id', ''),
        'official_name': actor.get('official_name', ''),
        'acronym': actor.get('acronym'),
        'name_translation': actor.get('name_translation'),
        'parent_body': actor.get('parent_body'),
        'role_gloss': actor.get('role_gloss'),
        'gloss_citation_id': actor.get('gloss_citation_id'),
        'gloss_status': actor.get('gloss_status', 'name_only'),
        'level': actor.get('level', 'Unclear'),
        'actor_type': actor.get('actor_type', 'institution'),
    }


def _build_surface_index(actors: list[dict]) -> dict[str, dict]:
    idx: dict[str, dict] = {}
    for actor in actors:
        keys = [actor.get('official_name', ''), actor.get('acronym') or '']
        keys.extend(actor.get('surface_forms') or [])
        for k in keys:
            sk = _surface_key(k)
            if sk:
                idx[sk] = actor
    return idx


def assign_introductions(
    spec: dict,
    ext_art: dict,
    cov_art: dict,
    actor_reg: dict | None,
) -> dict[str, dict]:
    """Return {paragraph_id: {actors_to_introduce, actors_already_introduced}}."""
    actors = list((actor_reg or {}).get('actors') or [])
    surface_idx = _build_surface_index(actors)
    facts_by_id = {
        f['fact_id']: f
        for item in (ext_art.get('items') or [])
        for f in item.get('facts') or []
    }
    introduced: set[str] = set()
    result: dict[str, dict] = {}

    subs = sorted(spec.get('sub_sections') or [], key=lambda s: s.get('order', 0))
    for sub in subs:
        cov_item = next(
            (i for i in (cov_art.get('items') or []) if i.get('sub_section_id') == sub['id']),
            {'question_coverage': []},
        )
        paras = sorted(sub.get('paragraphs') or [], key=lambda p: p.get('order', 0))
        for para in paras:
            pid = para['id']
            usable = {
                fid
                for q in cov_item.get('question_coverage') or []
                if q.get('paragraph_id') == pid
                for fid in q.get('usable_fact_ids') or []
            }
            to_intro: list[dict] = []
            already: list[dict] = []
            seen_local: set[str] = set()
            for fid in usable:
                fact = facts_by_id.get(fid) or {}
                for a in fact.get('actors') or []:
                    actor = surface_idx.get(_surface_key(a.get('name', '')))
                    if not actor:
                        continue
                    if actor.get('actor_type') == 'category':
                        continue
                    aid = actor.get('actor_id')
                    if not aid or aid in seen_local:
                        continue
                    seen_local.add(aid)
                    payload = _actor_intro_payload(actor)
                    if aid in introduced:
                        already.append(payload)
                    else:
                        to_intro.append(payload)
                        introduced.add(aid)
            result[pid] = {
                'actors_to_introduce': to_intro,
                'actors_already_introduced': already,
            }
    return result


ACTOR_REGISTRIES: dict[tuple[str, str], dict] = {}
INTRODUCTION_ASSIGNMENTS: dict[tuple[str, str], dict] = {}

for _stem in ENABLED_SECTIONS:
    _spec   = SECTION_SPECS[_stem]
    _sid    = _spec['section_id']
    _sid_fs = _section_fs(_sid)
    _flags  = PIPELINE_FLAGS.get(_stem, {})
    _scope  = _spec.get('scope', {})

    for _country in ENABLED_COUNTRIES:
        _key = (_country, _stem)
        _out_path = ACTORS_DIR / f'{_country}_{_sid_fs}_actor_registry.json'

        if not _flags.get('actors', False):
            if _out_path.exists():
                ACTOR_REGISTRIES[_key] = load_json(_out_path)
                print(f'  LOADED existing actor registry [{_country}/{_sid}]')
            else:
                ACTOR_REGISTRIES[_key] = {
                    'artifact_version': '2.1-draft',
                    'country': _country,
                    'section_id': _sid,
                    'actors': [],
                }
                print(f'  SKIP actors [{_country}/{_sid}]: stage disabled; empty registry')
            continue

        _ext_art = EXTRACTION_ARTIFACTS.get(_key)
        _cit_reg = CITATION_REGISTRIES.get(_key)
        _retrieval = RETRIEVAL_ARTIFACTS.get(_key)
        _dedup_state = CITATION_DEDUP_STATE.get(_key)
        if _ext_art is None or _cit_reg is None or _retrieval is None or _dedup_state is None:
            print(f'  SKIP actors [{_country}/{_sid}]: upstream artifacts unavailable')
            continue

        _actor_names = _harvest_actor_names(_ext_art)
        _chunks = _union_chunk_pool(_retrieval)
        print(
            f'  [actors] {_country}/{_sid}: {len(_actor_names)} actor name(s), '
            f'{len(_chunks)} unique chunk(s)'
        )

        if not _actor_names:
            _actor_art = {
                'artifact_version': '2.1-draft',
                'country': _country,
                'section_id': _sid,
                'actors': [],
                'counts': {'total_actors': 0, 'shard_count': 0},
            }
            atomic_write(_out_path, _actor_art)
            ACTOR_REGISTRIES[_key] = _actor_art
            print(f'  WROTE {_out_path.name}: 0 actors')
            continue

        _shards = _shard_chunks(_chunks, MAX_EVIDENCE_CHARS_PER_ITEM)
        _merged: dict[str, dict] = {}
        _total_prompt = 0
        _total_completion = 0

        for _shard_idx, _shard in enumerate(_shards, start=1):
            _payload = _build_chunk_payload(_shard)
            _shard_chars = _chunk_text_chars(_shard)
            _user = json.dumps({
                'section': _section_payload(_spec),
                'scope': _scope,
                'actor_names': _actor_names,
                'chunks': _payload,
                'shard': {
                    'index': _shard_idx,
                    'count': len(_shards),
                    'chunk_count': len(_payload),
                    'char_count': _shard_chars,
                },
            }, ensure_ascii=False, indent=2)

            _meta: dict = {}
            print(
                f'  [actors] {_country}/{_sid} shard {_shard_idx}/{len(_shards)}: '
                f'{len(_payload)} chunks / {_shard_chars} chars ...',
                end=' ', flush=True,
            )
            _raw = call_openai(
                system_prompt=RENDERED_PROMPTS['actors'],
                user_content=_user,
                stage='actors',
                metadata_out=_meta,
            )
            if DRY_RUN:
                _parsed = {'section_id': _sid, 'actors': []}
            else:
                _parsed = parse_strict(_raw)
            assert _parsed.get('section_id') == _sid

            _known_cids = {c.get('chunk_id') for c in _shard}
            _kept = 0
            for _actor in _parsed.get('actors') or []:
                if not isinstance(_actor, dict):
                    continue
                _aid = (_actor.get('actor_id') or '').strip() or _slug_actor_id(
                    _actor.get('acronym') or _actor.get('official_name') or ''
                )
                _actor['actor_id'] = _aid
                _gstatus = _actor.get('gloss_status') or 'name_only'
                if _gstatus not in ('evidenced', 'name_only'):
                    _gstatus = 'name_only'
                _actor['gloss_status'] = _gstatus
                if _gstatus == 'evidenced':
                    _gcid = _actor.get('gloss_chunk_id') or ''
                    if _gcid and _gcid not in _known_cids and _gcid not in {
                        c.get('chunk_id') for c in _chunks
                    }:
                        _actor['gloss_status'] = 'name_only'
                        _actor['role_gloss'] = _actor.get('role_gloss')
                    _exc = _actor.get('gloss_excerpt') or ''
                    _ct = next(
                        (c.get('chunk_text') or '' for c in _chunks if c.get('chunk_id') == _gcid),
                        '',
                    )
                    if _exc and _ct and not excerpt_in_chunk(_exc, _ct):
                        _actor['gloss_status'] = 'name_only'
                        _actor['gloss_excerpt'] = None
                        _actor['gloss_chunk_id'] = None
                _forms = list(_actor.get('surface_forms') or [])
                for extra in (_actor.get('official_name'), _actor.get('acronym')):
                    if extra and extra not in _forms:
                        _forms.append(extra)
                _actor['surface_forms'] = _forms
                if _aid in _merged:
                    _merged[_aid] = _merge_actor_records(_merged[_aid], _actor)
                else:
                    _merged[_aid] = _actor
                _kept += 1

            _usage = _meta.get('usage') or {}
            _pt = int(_usage.get('prompt_tokens') or _meta.get('prompt_tokens') or 0)
            _ctok = int(_usage.get('completion_tokens') or _meta.get('completion_tokens') or 0)
            _total_prompt += _pt
            _total_completion += _ctok
            print(f'{_kept} actor record(s); tokens prompt={_pt} completion={_ctok}')

        _actors = list(_merged.values())

        # Resolve parent_actor_id by matching parent_body text to another actor.
        _surface_idx = _build_surface_index(_actors)
        for _actor in _actors:
            pb = (_actor.get('parent_body') or '').strip()
            if not pb:
                continue
            parent = _surface_idx.get(_surface_key(pb))
            if parent and parent.get('actor_id') != _actor.get('actor_id'):
                _actor['parent_actor_id'] = parent.get('actor_id')

        # Derive Unclear levels from parent when possible.
        _by_id = {a.get('actor_id'): a for a in _actors}
        for _actor in _actors:
            if _actor.get('level') not in (None, '', 'Unclear'):
                continue
            parent = _by_id.get(_actor.get('parent_actor_id'))
            if parent and parent.get('level') not in (None, '', 'Unclear'):
                _actor['level'] = parent.get('level')

        # Append gloss citations into the shared citation registry.
        _excerpt_to_cid = dict(_dedup_state['excerpt_to_cid'])
        _cit_counter = int(_dedup_state['cit_counter'])
        _cit_entries = list(_dedup_state['cit_entries'])
        for _actor in _actors:
            if _actor.get('gloss_status') != 'evidenced':
                _actor['gloss_citation_id'] = None
                continue
            _dk = (
                _actor.get('gloss_chunk_id') or '',
                _norm(_actor.get('gloss_excerpt') or ''),
            )
            if not _dk[0] or not _dk[1]:
                _actor['gloss_status'] = 'name_only'
                _actor['gloss_citation_id'] = None
                continue
            if _dk not in _excerpt_to_cid:
                _cit_counter += 1
                _cid = f'citation-{_cit_counter:03d}'
                _excerpt_to_cid[_dk] = _cid
                _cit_entries.append({
                    'citation_id': _cid,
                    'fact_id': None,
                    'actor_id': _actor.get('actor_id'),
                    'chunk_id': _actor.get('gloss_chunk_id') or '',
                    'document_title': _actor.get('gloss_source_document') or '',
                    'source_location': _actor.get('gloss_location') or '',
                    'original_excerpt': _actor.get('gloss_excerpt') or '',
                })
            _actor['gloss_citation_id'] = _excerpt_to_cid[_dk]

        # Rewrite individual_role actors on facts to parent institutions.
        _rewrites = 0
        for _item in _ext_art.get('items') or []:
            for _fact in _item.get('facts') or []:
                _new_actors = []
                _seen_names: set[str] = set()
                for _a in _fact.get('actors') or []:
                    _type = _a.get('actor_type') or 'institution'
                    if _type != 'individual_role':
                        _key_name = _surface_key(_a.get('name', ''))
                        if _key_name and _key_name not in _seen_names:
                            _new_actors.append(_a)
                            _seen_names.add(_key_name)
                        continue
                    _reg = _surface_idx.get(_surface_key(_a.get('name', '')))
                    parent = None
                    if _reg and _reg.get('parent_actor_id'):
                        parent = _by_id.get(_reg.get('parent_actor_id'))
                    if parent is None and _reg and _reg.get('parent_body'):
                        parent = _surface_idx.get(_surface_key(_reg.get('parent_body')))
                    if parent is None:
                        # Drop unresolved individual roles from narrative/table facts.
                        _rewrites += 1
                        continue
                    _key_name = _surface_key(parent.get('official_name') or parent.get('actor_id'))
                    if _key_name in _seen_names:
                        _rewrites += 1
                        continue
                    _new_actors.append({
                        'name': parent.get('official_name') or parent.get('acronym') or parent.get('actor_id'),
                        'level': parent.get('level') or _a.get('level') or 'Unclear',
                        'actor_type': 'institution',
                        'actor_id': parent.get('actor_id'),
                    })
                    _seen_names.add(_key_name)
                    _rewrites += 1
                _fact['actors'] = _new_actors

        _actor_art = {
            'artifact_version': '2.1-draft',
            'country': _country,
            'section_id': _sid,
            'spec_version': _spec.get('spec_version', ''),
            'actors': _actors,
            'counts': {
                'total_actors': len(_actors),
                'shard_count': len(_shards),
                'prompt_tokens': _total_prompt,
                'completion_tokens': _total_completion,
                'individual_role_rewrites': _rewrites,
            },
            'identity_gaps': [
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
        }

        # Persist updated extraction + citation registries after rewrites / glosses.
        _cit_reg = {
            'artifact_version': '2.1-draft',
            'country': _country,
            'section_id': _sid,
            'citations': _cit_entries,
        }
        CITATION_DEDUP_STATE[_key] = {
            'excerpt_to_cid': _excerpt_to_cid,
            'cit_counter': _cit_counter,
            'cit_entries': _cit_entries,
        }
        CITATION_REGISTRIES[_key] = _cit_reg
        EXTRACTION_ARTIFACTS[_key] = _ext_art

        _out_ext = EXTRACTION_DIR / f'{_country}_{_sid_fs}_extraction.json'
        _out_cit = CITATION_DIR / f'{_country}_{_sid_fs}_citation_registry.json'
        if OVERWRITE or not _out_ext.exists():
            atomic_write(_out_ext, _ext_art)
        if OVERWRITE or not _out_cit.exists():
            atomic_write(_out_cit, _cit_reg)
        if OVERWRITE or not _out_path.exists():
            atomic_write(_out_path, _actor_art)
            print(
                f'  WROTE {_out_path.name}: {len(_actors)} actors, '
                f'{len(_actor_art["identity_gaps"])} identity gap(s), '
                f'{_rewrites} role rewrite(s)'
            )
        ACTOR_REGISTRIES[_key] = _actor_art

print('\nActor registry stage complete.')
'''


WRITE_CELL = r'''# ── Step 11: Writing stage ────────────────────────────────────────────────────
# Receives sub_section facts, paragraph-question coverage, optional tables,
# and deterministic actor-introduction assignments.

WRITING_ARTIFACTS: dict[tuple[str, str], dict] = {}

for _stem in ENABLED_SECTIONS:
    _spec      = SECTION_SPECS[_stem]
    _sid       = _spec['section_id']
    _sid_fs    = _section_fs(_sid)
    _flags     = PIPELINE_FLAGS.get(_stem, {})
    _scope     = _spec.get('scope', {})
    _nar_cfg   = _spec.get('narrative', {})
    _sec_title = _spec.get('title', '')

    for _country in ENABLED_COUNTRIES:
        _key      = (_country, _stem)
        _out_path = WRITING_DIR / f'{_country}_{_sid_fs}_write.json'

        if not _flags.get('write', False):
            if not _out_path.exists():
                raise FileNotFoundError(
                    f'Write stage disabled but artifact missing: {_out_path}'
                )
            WRITING_ARTIFACTS[_key] = load_json(_out_path)
            print(f'  LOADED existing writing [{_country}/{_sid}]')
            continue

        _ext_art = EXTRACTION_ARTIFACTS.get(_key)
        _cov_art = COVERAGE_ARTIFACTS.get(_key)
        _cit_reg = CITATION_REGISTRIES.get(_key)
        _tbl_art = TABLE_ARTIFACTS.get(_key)
        _actor_reg = ACTOR_REGISTRIES.get(_key)
        if any(v is None for v in (_ext_art, _cov_art, _cit_reg)):
            print(f'  SKIP write [{_country}/{_sid}]: upstream artifacts unavailable')
            continue

        _intro_map = assign_introductions(_spec, _ext_art, _cov_art, _actor_reg)
        INTRODUCTION_ASSIGNMENTS[_key] = _intro_map

        _f2c: dict[str, str] = {
            _f['fact_id']: _f.get('citation_id', '')
            for _i in _ext_art.get('items', [])
            for _f in _i.get('facts', [])
        }
        _known_cids = {c['citation_id'] for c in _cit_reg.get('citations', [])}
        # Gloss citations are also valid for write-stage introduction cites.
        for _actor in (_actor_reg or {}).get('actors') or []:
            _gcid = _actor.get('gloss_citation_id')
            if _gcid:
                _known_cids.add(_gcid)

        _written_subsections: list[dict] = []
        _all_used_cids: list[str] = []
        for _sub in _spec.get('sub_sections', []):
            _sid2 = _sub['id']
            _ext_item = next(
                (i for i in _ext_art.get('items', []) if i['sub_section_id'] == _sid2),
                {'facts': []},
            )
            _cov_item = next(
                (i for i in _cov_art.get('items', []) if i.get('sub_section_id') == _sid2),
                {'question_coverage': [], 'paragraph_summaries': []},
            )

            _paragraphs: list[dict] = []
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

            _tables_input = []
            if _tbl_art:
                _tables_input = [
                    {
                        'table_id': t.get('table_id', ''),
                        'title': t.get('title', ''),
                        'position': t.get('position'),
                        'markdown': t.get('markdown', ''),
                        'used_citation_ids': t.get('used_citation_ids', []),
                    }
                    for t in _tbl_art.get('tables', [])
                    if t.get('_sub_section_id') == _sid2
                ]

            _sub_payload = _subsection_prompt_payload(_sub, include_runtime_fields=True)
            _sub_payload['paragraphs'] = _paragraphs
            _user = json.dumps({
                'section':         _section_payload(_spec),
                'sub_section':     _sub_payload,
                'scope':           _scope,
                'key_definitions': _selected_key_definitions(
                    _spec, _sub.get('key_definition_terms', [])
                ),
                'narrative': {
                    'relationship_to_tables': _collapse_text(
                        _nar_cfg.get('relationship_to_tables', '')
                    ),
                    'paragraph_rules': _nar_cfg.get('paragraph_rules', []),
                },
                'tables': _tables_input,
            }, ensure_ascii=False, indent=2)

            _meta: dict = {}
            print(
                f'  [write] {_country}/{_sid} sub_section/{_sid2}: '
                f'{len(_paragraphs)} paragraph(s) ...',
                end=' ', flush=True,
            )
            _raw = call_openai(
                system_prompt=RENDERED_PROMPTS['write'],
                user_content=_user,
                stage='write',
                metadata_out=_meta,
            )
            if DRY_RUN:
                _parsed = {
                    'section_id': _sid,
                    'section_title': _sec_title,
                    'sub_section_id': _sid2,
                    'paragraphs': [
                        {'paragraph_id': p['paragraph_id'], 'markdown': ''}
                        for p in _paragraphs
                    ],
                    'tables': _tables_input,
                    'used_citation_ids': [],
                }
            else:
                _parsed = parse_strict(_raw)
            assert _parsed.get('section_id') == _sid
            assert _parsed.get('sub_section_id') == _sid2
            _expected_pids = [p['paragraph_id'] for p in _paragraphs]
            _got_pids = [p.get('paragraph_id') for p in _parsed.get('paragraphs', [])]
            assert _got_pids == _expected_pids, (
                f'Paragraph IDs mismatch: got {_got_pids}, expected {_expected_pids}'
            )
            _parsed['used_citation_ids'] = citation_ids_from_paragraphs(
                _parsed.get('paragraphs', [])
            )
            for _cid in _parsed.get('used_citation_ids', []):
                assert _cid in _known_cids, f'writing citation not in registry: {_cid!r}'
            # Record observed word counts for introduction-budget review.
            for _p in _parsed.get('paragraphs') or []:
                _md = _p.get('markdown') or ''
                _p['_word_count'] = len(_md.split()) if _md.strip() else 0
            _parsed['_meta'] = _meta
            _parsed['_introduction_assignment'] = {
                p['paragraph_id']: {
                    'actors_to_introduce': [
                        a.get('actor_id') for a in p.get('actors_to_introduce') or []
                    ],
                    'word_count': next(
                        (x.get('_word_count', 0) for x in _parsed.get('paragraphs') or []
                         if x.get('paragraph_id') == p['paragraph_id']),
                        0,
                    ),
                }
                for p in _paragraphs
            }
            _written_subsections.append(_parsed)
            _all_used_cids.extend(_parsed.get('used_citation_ids', []))
            print(f'{sum(1 for p in _parsed.get("paragraphs", []) if p.get("markdown", "").strip())} non-empty paragraph(s)')

        _write_art = {
            'artifact_version': '2.1-draft',
            'country':          _country,
            'section_id':       _sid,
            'section_title':    _sec_title,
            'sub_sections':     _written_subsections,
            'used_citation_ids': _dedup_ordered(_all_used_cids),
            'introduction_assignments': {
                pid: {
                    'actors_to_introduce': [
                        a.get('actor_id') for a in val.get('actors_to_introduce') or []
                    ],
                    'actors_already_introduced': [
                        a.get('actor_id') for a in val.get('actors_already_introduced') or []
                    ],
                }
                for pid, val in _intro_map.items()
            },
        }
        if _out_path.exists() and not OVERWRITE:
            print(f'\n  SKIP write writing [{_country}/{_sid}]: exists (OVERWRITE=False)')
        else:
            atomic_write(_out_path, _write_art)
            print(f'saved {_out_path.name}')
        WRITING_ARTIFACTS[_key] = _write_art

print('\nWriting stage complete.')
'''


MANIFEST_CELL = r'''# ── Step 13: Run manifest and output summary ──────────────────────────────────
# Writes one run record per country × section, then prints a verification table.

_RUN_TS = datetime.now(timezone.utc).isoformat()

# Artifact type -> (directory, filename suffix, pipeline flag key)
_ARTIFACT_MAP = {
    'extraction':        (EXTRACTION_DIR, '_extraction.json',       'extract'),
    'citation_registry': (CITATION_DIR,   '_citation_registry.json', 'extract'),
    'actor_registry':    (ACTORS_DIR,     '_actor_registry.json',    'actors'),
    'coverage':          (COVERAGE_DIR,   '_coverage.json',         'coverage'),
    'table':             (TABLE_DIR,      '_table.json',            'table'),
    'writing':           (WRITING_DIR,    '_write.json',            'write'),
    'editing':           (EDITING_DIR,    '_edit.json',             'edit'),
}

for _stem in ENABLED_SECTIONS:
    _spec   = SECTION_SPECS[_stem]
    _sid    = _spec['section_id']
    _sid_fs = _section_fs(_sid)
    _flags  = PIPELINE_FLAGS.get(_stem, {})

    for _country in ENABLED_COUNTRIES:
        _key = (_country, _stem)

        _out_paths = {
            _art: str(_dir / f'{_country}_{_sid_fs}{_sfx}')
            for _art, (_dir, _sfx, _flag) in _ARTIFACT_MAP.items()
        }

        _val_results = {
            _art: Path(_out_paths[_art]).exists()
            for _art in _ARTIFACT_MAP
        }

        _run = {
            'artifact_version':   '1.0',
            'run_timestamp':      _RUN_TS,
            'country':            _country,
            'country_name':       VALID_COUNTRIES.get(_country, ''),
            'section_id':         _sid,
            'spec_version':       _spec.get('spec_version', ''),
            'enabled_stages':     [s for s, v in _flags.items() if v],
            'skipped_stages':     [s for s, v in _flags.items() if not v],
            'input_paths': {
                'retrieval':    str(RETRIEVAL_DIR / f'{_country}_{_sid_fs}_retrieved_chunks.json'),
                'section_yaml': str(REPO_ROOT / 'prompts' / 'sections' / f'{_stem}.yml'),
            },
            'output_paths':       _out_paths,
            'prompt_fingerprints': PROMPT_FINGERPRINTS,
            'prompt_files':       STAGE_PROMPT_FILES,
            'components':         STAGE_COMPONENTS,
            'stage_models':       STAGE_MODELS,
            'dry_run':            DRY_RUN,
            'validation_results': _val_results,
        }

        _run_path = RUNS_DIR / f'{_country}_{_sid_fs}_run.json'
        atomic_write(_run_path, _run)
        print(f'  WROTE {_run_path.name}')

# ── Verification summary table ────────────────────────────────────────────────
_COL_W = 10

print()
print('=' * 72)
print('GENERATE SECTIONS SUMMARY — 09_generate_sections.ipynb')
print('=' * 72)

for _stem in ENABLED_SECTIONS:
    _spec   = SECTION_SPECS[_stem]
    _sid    = _spec['section_id']
    _sid_fs = _section_fs(_sid)
    _flags  = PIPELINE_FLAGS.get(_stem, {})

    print(f'\nSection {_sid}: {_spec.get("title", "")}')
    _hdrs = ['country'] + list(_ARTIFACT_MAP.keys())
    _header = '  ' + '  '.join(f'{h:<{_COL_W}}' for h in _hdrs)
    print(_header)
    print('  ' + '-' * (_COL_W * len(_hdrs) + 2 * len(_hdrs)))

    for _country in ENABLED_COUNTRIES:
        _row = [f'{_country:<{_COL_W}}']
        for _art, (_dir, _sfx, _flag) in _ARTIFACT_MAP.items():
            _p = _dir / f'{_country}_{_sid_fs}{_sfx}'
            if not _flags.get(_flag, False):
                _status = 'SKIPPED'
            elif _p.exists():
                _status = 'EXISTS'
            else:
                _status = 'MISSING'
            _row.append(f'{_status:<{_COL_W}}')
        print('  ' + '  '.join(_row))

print()
print('=' * 72)
if DRY_RUN:
    print('DRY RUN complete — no API calls made. All inputs and configs validated.')
else:
    _enabled_paths = [
        _dir / f'{_country}_{_section_fs(SECTION_SPECS[_stem]["section_id"])}{_sfx}'
        for _stem in ENABLED_SECTIONS
        for _country in ENABLED_COUNTRIES
        for _art, (_dir, _sfx, _flag) in _ARTIFACT_MAP.items()
        if PIPELINE_FLAGS.get(_stem, {}).get(_flag, False)
    ]
    _all_ok = all(_p.exists() for _p in _enabled_paths)
    print(f'Notebook 09 complete — {"PASS" if _all_ok else "CHECK OUTPUT ABOVE"}.')
print('=' * 72)
'''

# Insert actors cell after current cell 8 (fact/citation)
actors_cell = {
    'cell_type': 'code',
    'execution_count': None,
    'id': 'nb09_actors_registry',
    'metadata': {},
    'outputs': [],
    'source': src_lines(ACTORS_CELL),
}
nb['cells'].insert(9, actors_cell)

# After insert: write was 11 -> 12, edit 12 -> 13, manifest 13 -> 14
nb['cells'][12]['source'] = src_lines(WRITE_CELL)
nb['cells'][14]['source'] = src_lines(MANIFEST_CELL)

# Update markdown intro cell lightly if it lists stages
md0 = ''.join(nb['cells'][0].get('source') or [])
if 'actors' not in md0 and 'extraction' in md0:
    md0 = md0.replace(
        '├── citations/{country}_{section_id}_citation_registry.json\n',
        '├── citations/{country}_{section_id}_citation_registry.json\n'
        '├── actors/{country}_{section_id}_actor_registry.json\n',
    )
    nb['cells'][0]['source'] = src_lines(md0)

NB_PATH.write_text(json.dumps(nb, indent=2, ensure_ascii=False) + '\n')
print('Inserted actors cell; updated write + manifest')
print('cell count', len(nb['cells']))
for i, c in enumerate(nb['cells']):
    src = ''.join(c.get('source') or [])
    first = src.strip().split('\n')[0][:90] if src.strip() else ''
    print(f'{i:02d}', first)
