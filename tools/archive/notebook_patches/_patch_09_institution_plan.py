#!/usr/bin/env python3
"""Patch notebook 09 for institution-focused plan (paragraph extract + actor registry)."""
from __future__ import annotations

import json
from pathlib import Path

NB_PATH = Path('notebooks/09_generate_sections.ipynb')
nb = json.loads(NB_PATH.read_text())


def set_cell_source(idx: int, source: str) -> None:
    if not source.endswith('\n'):
        source += '\n'
    nb['cells'][idx]['source'] = source.splitlines(keepends=True)


CELL3 = r'''# ── Step 3: Per-section stage gates and model configuration ──────────────────

# Current run: Mali only (text regen after prompt/YAML updates).
# Full default batch when ready: BF, ML, NE.
ENABLED_COUNTRIES: list[str] = ['BF', 'ML', 'NE']
ENABLED_SECTIONS: list[str]  = ['2_1_v2']

# ── Stage gates ──────────────────────────────────────────────────────────────
# enabled  -> run the stage and save a new validated artifact
# disabled -> load the existing Silver artifact (fails loudly if absent/invalid)
PIPELINE_FLAGS: dict[str, dict[str, bool]] = {
    '2_1_v2': {
        'extract':  True,
        'actors':   True,
        'coverage': True,
        'table':    True,
        'write':    True,
        'edit':     True,
    },
    # Add additional sections here. All stages default to disabled.
}

# ── Per-stage model and reasoning ────────────────────────────────────────────
# Each stage selects its own model + reasoning effort via STAGE_MODELS.
# call_openai(stage=...) looks up the entry; unknown stages fail loudly.
STAGE_MODELS: dict[str, dict] = {
    'extract':  {'model': 'gpt-5.4-mini', 'reasoning': {'effort': 'medium'}},
    'actors':   {'model': 'gpt-5.4-mini', 'reasoning': {'effort': 'medium'}},
    'coverage': {'model': 'gpt-5.4-mini', 'reasoning': {'effort': 'low'}},
    'table':    {'model': 'gpt-5.4-mini', 'reasoning': {'effort': 'medium'}},
    'write':    {'model': 'gpt-5.4-mini', 'reasoning': {'effort': 'medium'}},
    'edit':     {'model': 'gpt-5.4-nano', 'reasoning': {'effort': 'low'}},
}
USE_JSON_MODE: bool  = True   # response_format=json_object when supported
OVERWRITE: bool      = True   # overwrite existing Silver artifacts when stage enabled
MAX_RETRIES: int     = 3      # retries for transient API failures (RateLimit, 5xx, etc.)

# ── Evidence budget / sharding (Stage 5) ────────────────────────────────────
# Character budget for one extraction call. Over budget but under the tripwire
# => shard into ceil(chars / budget) calls. Over tripwire => raise (bug).
MAX_EVIDENCE_CHARS_PER_ITEM: int = 140_000
MAX_CHUNKS_TRIPWIRE: int = 250  # must match notebook 08 MAX_CHUNKS_PER_ITEM

# ── Stage prompt files (relative to REPO_ROOT) ───────────────────────────────
STAGE_PROMPT_FILES: dict[str, str] = {
    'extract':  'prompts/pipeline_prompts/01_extract_v02.md',
    'actors':   'prompts/pipeline_prompts/01b_actor_registry_v01.md',
    'coverage': 'prompts/pipeline_prompts/02_coverage_v01.md',
    'table':    'prompts/pipeline_prompts/03_table_v01.md',
    'write':    'prompts/pipeline_prompts/04_write_v02.md',
    'edit':     'prompts/pipeline_prompts/05_edit_v01.md',
}

# ── Stage → reusable component paths (relative to REPO_ROOT) ─────────────────
# Components are appended to the system prompt. Absent files emit a warning.
STAGE_COMPONENTS: dict[str, list[str]] = {
    'extract':  ['prompts/components/scope_application_rules.md'],
    'actors':   ['prompts/components/scope_application_rules.md'],
    'coverage': [],
    'table':    [],
    'write':    [
        'prompts/components/scope_application_rules.md',
        'prompts/components/narrative_rules.md',
    ],
    'edit':     [],
}

# ── Silver output directories ─────────────────────────────────────────────────
SILVER_BASE    = REPO_ROOT / '.local_data' / 'silver'
RETRIEVAL_DIR  = SILVER_BASE / 'retrieval'
EXTRACTION_DIR = SILVER_BASE / 'extraction'
CITATION_DIR   = SILVER_BASE / 'citations'
ACTORS_DIR     = SILVER_BASE / 'actors'
COVERAGE_DIR   = SILVER_BASE / 'coverage'
TABLE_DIR      = SILVER_BASE / 'tables'
WRITING_DIR    = SILVER_BASE / 'writing'
EDITING_DIR    = SILVER_BASE / 'editing'
RUNS_DIR       = SILVER_BASE / 'runs'

for _d in (EXTRACTION_DIR, CITATION_DIR, ACTORS_DIR, COVERAGE_DIR,
           TABLE_DIR, WRITING_DIR, EDITING_DIR, RUNS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

print('Silver directories ensured.')
print(f'Enabled countries  : {ENABLED_COUNTRIES}')
print(f'Enabled sections   : {ENABLED_SECTIONS}')
print('Stage models:')
for _stage, _cfg in STAGE_MODELS.items():
    print(f"  {_stage:<10} {_cfg['model']}  effort={_cfg['reasoning'].get('effort')}")
print(f'Overwrite          : {OVERWRITE}')
print(f'DRY_RUN            : {DRY_RUN}')
print(f'Max evidence chars : {MAX_EVIDENCE_CHARS_PER_ITEM}')
print(f'Chunk tripwire      : {MAX_CHUNKS_TRIPWIRE}')
'''


CELL7 = r'''# ── Step 7: Extraction stage ──────────────────────────────────────────────────
# One extraction call per paragraph over paragraph-own chunks plus shared
# (sub-section / tier) chunks. Results are merged into one item per sub_section.

import math as _math_ext


def _build_chunk_payload(chunks: list[dict]) -> list[dict]:
    """Map retrieval artifact chunk records to extraction prompt format."""
    return [
        {
            'chunk_id':        c['chunk_id'],
            'source_document': c.get('document_title') or c.get('document_id') or '',
            'location':        c.get('source_location') or '',
            'text':            c.get('chunk_text') or '',
            'source_type':     c.get('source_type') or '',
            'chunking_method': c.get('chunking_method') or '',
            'from_expansion':  bool(c.get('from_expansion')),
        }
        for c in chunks
    ]


def _chunk_text_chars(chunks: list[dict]) -> int:
    return sum(len(c.get('chunk_text') or '') for c in chunks)


def _shard_chunks(chunks: list[dict], budget: int) -> list[list[dict]]:
    """Split chunks into ordered shards each under `budget` characters.

    Greedy pack in retrieval order. A single oversized chunk becomes its own
    shard (still under the chunk-count tripwire path).
    """
    if not chunks:
        return [[]]
    shards: list[list[dict]] = []
    current: list[dict] = []
    used = 0
    for c in chunks:
        n = len(c.get('chunk_text') or '')
        if current and used + n > budget:
            shards.append(current)
            current = []
            used = 0
        current.append(c)
        used += n
    if current:
        shards.append(current)
    return shards


def _chunks_for_paragraph(all_chunks: list[dict], paragraph_id: str) -> list[dict]:
    """Paragraph-own chunks plus shared chunks (empty retrieved_by_paragraph_ids)."""
    selected: list[dict] = []
    seen: set[str] = set()
    for c in all_chunks:
        cid = c.get('chunk_id') or ''
        if not cid or cid in seen:
            continue
        pids = c.get('retrieved_by_paragraph_ids') or []
        if not pids or paragraph_id in pids:
            selected.append(c)
            seen.add(cid)
    return selected


def _normalize_fact_actors(fact: dict) -> dict:
    """Ensure every actor entry has actor_type."""
    actors = []
    for a in fact.get('actors') or []:
        if not isinstance(a, dict):
            continue
        actors.append({
            'name': a.get('name', ''),
            'level': a.get('level', 'Unclear'),
            'actor_type': a.get('actor_type') or 'institution',
        })
    out = dict(fact)
    out['actors'] = actors
    return out


def _merge_fact_supports(existing: dict, incoming: dict) -> dict:
    """Merge supports arrays for duplicate (chunk_id, excerpt) facts."""
    seen = {
        (
            s.get('target_type'),
            s.get('paragraph_id'),
            s.get('table_id'),
            s.get('question'),
        )
        for s in existing.get('supports') or []
    }
    merged = list(existing.get('supports') or [])
    for s in incoming.get('supports') or []:
        key = (
            s.get('target_type'),
            s.get('paragraph_id'),
            s.get('table_id'),
            s.get('question'),
        )
        if key not in seen:
            merged.append(s)
            seen.add(key)
    # Prefer denser actor lists when merging.
    actors = existing.get('actors') or []
    if len(incoming.get('actors') or []) > len(actors):
        actors = incoming.get('actors') or []
    out = dict(existing)
    out['supports'] = merged
    out['actors'] = actors
    if not out.get('fact') and incoming.get('fact'):
        out['fact'] = incoming.get('fact')
    return out


EXTRACTION_RESULTS: dict[tuple[str, str], list[dict]] = {}

for _stem in ENABLED_SECTIONS:
    _spec  = SECTION_SPECS[_stem]
    _sid   = _spec['section_id']
    _flags = PIPELINE_FLAGS.get(_stem, {})
    _scope = _spec.get('scope', {})

    for _country in ENABLED_COUNTRIES:
        _key = (_country, _stem)

        if not _flags.get('extract', False):
            EXTRACTION_RESULTS[_key] = []
            print(f'  SKIP extraction [{_country}/{_sid}]: stage disabled')
            continue

        if _key not in RETRIEVAL_ARTIFACTS:
            print(f'  SKIP extraction [{_country}/{_sid}]: retrieval artifact missing')
            continue

        _artifact  = RETRIEVAL_ARTIFACTS[_key]
        _dedup     = _artifact.get('deduplicated_chunks', {})

        _all_ctext_map: dict[str, str] = {}
        for item in _dedup.values():
            for c in item.get('chunks', []):
                _cid_all = c.get('chunk_id', '')
                if _cid_all and _cid_all not in _all_ctext_map:
                    _all_ctext_map[_cid_all] = c.get('chunk_text') or ''
        _known_cids: set[str] = set(_all_ctext_map)

        _item_results: list[dict] = []

        for _sub in _spec.get('sub_sections', []):
            _sid2 = _sub['id']
            _node       = _dedup.get(_sid2, {})
            _raw_chunks = list(_node.get('chunks', []))
            _n_chunks   = len(_raw_chunks)
            _n_chars    = _chunk_text_chars(_raw_chunks)

            if _n_chunks > MAX_CHUNKS_TRIPWIRE:
                raise ValueError(
                    f"Sub_section {_sid2!r} exceeds MAX_CHUNKS_TRIPWIRE: "
                    f"{_n_chunks} > {MAX_CHUNKS_TRIPWIRE}. "
                    "This is a retrieval expansion bug, not a budgeting issue."
                )

            _paragraphs = list(_sub.get('paragraphs') or [])
            if not _paragraphs:
                print(f'  WARNING: sub_section {_sid2!r} has no paragraphs; skipping extract')
                _item_results.append({
                    'section_id':         _sid,
                    'sub_section_id':     _sid2,
                    'question':           _collapse_text(_sub.get('sub_section_question', '')),
                    'facts':              [],
                    'evidence_chars':     _n_chars,
                    'evidence_chunks':    _n_chunks,
                    'shard_count':        0,
                    'prompt_tokens':      0,
                    'completion_tokens':  0,
                    'shard_metadata':     [],
                    '_meta': {
                        'prompt_tokens': 0,
                        'completion_tokens': 0,
                        'shard_count': 0,
                    },
                })
                continue

            _fact_by_key: dict[tuple[str, str], dict] = {}
            _dropped = 0
            _call_metas: list[dict] = []
            _total_prompt = 0
            _total_completion = 0
            _call_count = 0

            for _para in _paragraphs:
                _pid = _para['id']
                _para_chunks = _chunks_for_paragraph(_raw_chunks, _pid)
                _para_chars = _chunk_text_chars(_para_chunks)

                if _para_chars <= MAX_EVIDENCE_CHARS_PER_ITEM:
                    _shards = [_para_chunks]
                else:
                    _n_need = max(1, _math_ext.ceil(_para_chars / MAX_EVIDENCE_CHARS_PER_ITEM))
                    print(
                        f'\n  WARNING: evidence over budget for '
                        f'{_country}/{_sid}/{_sid2}/{_pid}: '
                        f'{_para_chars} chars > {MAX_EVIDENCE_CHARS_PER_ITEM}; '
                        f'sharding into ~{_n_need} call(s)',
                        flush=True,
                    )
                    _shards = _shard_chunks(_para_chunks, MAX_EVIDENCE_CHARS_PER_ITEM)

                _sub_for_para = dict(_sub)
                _sub_for_para['paragraphs'] = [_para]

                for _shard_idx, _shard in enumerate(_shards, start=1):
                    _payload   = _build_chunk_payload(_shard)
                    _ctext_map = {c['chunk_id']: c.get('chunk_text', '') for c in _shard}
                    _shard_chars = _chunk_text_chars(_shard)
                    _call_count += 1

                    _user = json.dumps({
                        'section':         _section_payload(_spec),
                        'sub_section':     _subsection_prompt_payload(_sub_for_para),
                        'scope':           _scope,
                        'key_definitions': _selected_key_definitions(
                            _spec, _sub.get('key_definition_terms', [])
                        ),
                        'chunks':          _payload,
                        'shard': {
                            'index':         _shard_idx,
                            'count':         len(_shards),
                            'chunk_count':   len(_payload),
                            'char_count':    _shard_chars,
                            'paragraph_id':  _pid,
                        },
                    }, ensure_ascii=False, indent=2)

                    _meta: dict = {}
                    print(
                        f'  [extract] {_country}/{_sid} sub_section/{_sid2} '
                        f'paragraph/{_pid} shard {_shard_idx}/{len(_shards)}: '
                        f'{len(_payload)} chunks / {_shard_chars} chars ...',
                        end=' ', flush=True,
                    )
                    _raw = call_openai(
                        system_prompt=RENDERED_PROMPTS['extract'],
                        user_content=_user,
                        stage='extract',
                        metadata_out=_meta,
                    )

                    if DRY_RUN:
                        _parsed: dict = {
                            'section_id':     _sid,
                            'sub_section_id': _sid2,
                            'facts':          [],
                        }
                    else:
                        _parsed = parse_strict(_raw)

                    assert _parsed.get('section_id') == _sid, (
                        f'section_id mismatch in extract response for {_sid2!r}/{_pid!r}'
                    )
                    assert _parsed.get('sub_section_id') == _sid2, (
                        'sub_section_id mismatch in extract response'
                    )

                    _shard_kept = 0
                    for _fact in _parsed.get('facts', []):
                        _fact = _normalize_fact_actors(_fact)
                        _src = _fact.get('source', {})
                        _cid = _src.get('chunk_id', '')
                        if _cid not in _known_cids:
                            _dropped += 1
                            print(
                                f'\n    DROP fact (unknown chunk_id={_cid!r}, '
                                f'sub_section={_sid2!r}, paragraph={_pid!r})',
                                flush=True,
                            )
                            continue
                        _exc = _src.get('excerpt', '')
                        _ct  = _ctext_map.get(_cid) or _all_ctext_map.get(_cid, '')
                        if _exc and _ct and not excerpt_in_chunk(_exc, _ct):
                            _dropped += 1
                            print(
                                f'\n    DROP fact (excerpt not in chunk {_cid!r}, '
                                f'sub_section={_sid2!r}, paragraph={_pid!r}):\n'
                                f'      excerpt[{len(_exc)}]: {_exc[:160]!r}',
                                flush=True,
                            )
                            continue
                        _dk = (_cid, _norm(_exc))
                        if _dk in _fact_by_key:
                            _fact_by_key[_dk] = _merge_fact_supports(_fact_by_key[_dk], _fact)
                        else:
                            _fact_by_key[_dk] = _fact
                        _shard_kept += 1

                    _usage = _meta.get('usage') or {}
                    _pt = int(_usage.get('prompt_tokens') or _meta.get('prompt_tokens') or 0)
                    _ctok = int(_usage.get('completion_tokens') or _meta.get('completion_tokens') or 0)
                    _total_prompt += _pt
                    _total_completion += _ctok
                    _call_metas.append({
                        'paragraph_id':      _pid,
                        'shard_index':       _shard_idx,
                        'chunk_count':       len(_payload),
                        'char_count':        _shard_chars,
                        'prompt_tokens':     _pt,
                        'completion_tokens': _ctok,
                        'facts_kept':        _shard_kept,
                    })
                    print(f'{_shard_kept} fact(s); tokens prompt={_pt} completion={_ctok}')

            _kept_facts = list(_fact_by_key.values())
            _item_results.append({
                'section_id':         _sid,
                'sub_section_id':     _sid2,
                'question':           _collapse_text(_sub.get('sub_section_question', '')),
                'facts':              _kept_facts,
                'evidence_chars':     _n_chars,
                'evidence_chunks':    _n_chunks,
                'shard_count':        _call_count,
                'prompt_tokens':      _total_prompt,
                'completion_tokens':  _total_completion,
                'shard_metadata':     _call_metas,
                '_meta': {
                    'prompt_tokens':     _total_prompt,
                    'completion_tokens': _total_completion,
                    'shard_count':       _call_count,
                },
            })
            _drop_note = f', dropped {_dropped}' if _dropped else ''
            print(
                f'  [extract] {_country}/{_sid}/{_sid2} TOTAL: '
                f'{len(_kept_facts)} fact(s) across {_call_count} call(s)'
                f'{_drop_note}; pool_chars={_n_chars}'
            )

        EXTRACTION_RESULTS[_key] = _item_results
        print(f'  extraction complete [{_country}/{_sid}]: {len(_item_results)} sub_section item(s)')

print('\nExtraction stage complete.')
'''


CELL8 = r'''# ── Step 8: Fact and citation registry assignment (code only, no model calls) ──
# Assigns stable fact IDs and deterministic three-digit citation IDs.
# Deduplicates exact (chunk_id, excerpt) pairs before assigning IDs.
# Exposes CITATION_DEDUP_STATE so the actor-registry stage can append gloss citations.

EXTRACTION_ARTIFACTS: dict[tuple[str, str], dict] = {}
CITATION_REGISTRIES: dict[tuple[str, str], dict] = {}
CITATION_DEDUP_STATE: dict[tuple[str, str], dict] = {}

for _stem in ENABLED_SECTIONS:
    _spec   = SECTION_SPECS[_stem]
    _sid    = _spec['section_id']
    _sid_fs = _section_fs(_sid)
    _flags  = PIPELINE_FLAGS.get(_stem, {})

    for _country in ENABLED_COUNTRIES:
        _key      = (_country, _stem)
        _out_ext  = EXTRACTION_DIR / f'{_country}_{_sid_fs}_extraction.json'
        _out_cit  = CITATION_DIR   / f'{_country}_{_sid_fs}_citation_registry.json'

        if not _flags.get('extract', False):
            for _p, _lbl in ((_out_ext, 'extraction'), (_out_cit, 'citation registry')):
                if not _p.exists():
                    raise FileNotFoundError(
                        f'Extract stage disabled but {_lbl} artifact missing: {_p}'
                    )
            EXTRACTION_ARTIFACTS[_key] = load_json(_out_ext)
            CITATION_REGISTRIES[_key]  = load_json(_out_cit)
            _cit_entries = CITATION_REGISTRIES[_key].get('citations', [])
            _excerpt_to_cid = {
                (c.get('chunk_id', ''), _norm(c.get('original_excerpt', ''))): c['citation_id']
                for c in _cit_entries
            }
            _cit_counter = 0
            for c in _cit_entries:
                try:
                    _cit_counter = max(_cit_counter, int(str(c['citation_id']).split('-')[-1]))
                except Exception:
                    pass
            CITATION_DEDUP_STATE[_key] = {
                'excerpt_to_cid': _excerpt_to_cid,
                'cit_counter': _cit_counter,
                'cit_entries': list(_cit_entries),
            }
            print(f'  LOADED existing extraction + registry [{_country}/{_sid}]')
            continue

        _raw_items = EXTRACTION_RESULTS.get(_key, [])
        if not _raw_items and not DRY_RUN:
            print(f'  SKIP registry [{_country}/{_sid}]: no extraction results')
            continue

        _seen_dedup: dict[tuple[str, str], dict] = {}
        _fact_counters: dict[str, int] = defaultdict(int)
        _enriched: list[dict] = []

        for _raw in _raw_items:
            _sid2 = _raw['sub_section_id']
            _q = _raw.get('question', '')
            _enriched_facts: list[dict] = []

            for _f in _raw.get('facts', []):
                _src = _f.get('source', {})
                _dk = (_src.get('chunk_id', ''), _norm(_src.get('excerpt', '')))
                if _dk in _seen_dedup:
                    _prev = _seen_dedup[_dk]
                    # Merge supports into the already-assigned fact.
                    _prev_supports = list(_prev.get('supports') or [])
                    _seen_keys = {
                        (
                            s.get('target_type'),
                            s.get('paragraph_id'),
                            s.get('table_id'),
                            s.get('question'),
                        )
                        for s in _prev_supports
                    }
                    for s in _f.get('supports') or []:
                        key = (
                            s.get('target_type'),
                            s.get('paragraph_id'),
                            s.get('table_id'),
                            s.get('question'),
                        )
                        if key not in _seen_keys:
                            _prev_supports.append(s)
                            _seen_keys.add(key)
                    _prev['supports'] = _prev_supports
                    if len(_f.get('actors') or []) > len(_prev.get('actors') or []):
                        _prev['actors'] = _f.get('actors') or []
                    continue
                _fact_counters[_sid2] += 1
                _fid = f'{_sid2}-fact-{_fact_counters[_sid2]:03d}'
                _enriched_fact = {'fact_id': _fid, **_f}
                _seen_dedup[_dk] = _enriched_fact
                _enriched_facts.append(_enriched_fact)

            _enriched.append({
                'section_id':         _sid,
                'sub_section_id':     _sid2,
                'question':           _q,
                'facts':              _enriched_facts,
                'evidence_chars':     _raw.get('evidence_chars'),
                'evidence_chunks':    _raw.get('evidence_chunks'),
                'shard_count':        _raw.get('shard_count', 1),
                'prompt_tokens':      _raw.get('prompt_tokens'),
                'completion_tokens':  _raw.get('completion_tokens'),
                'shard_metadata':     _raw.get('shard_metadata') or [],
            })

        _excerpt_to_cid: dict[tuple[str, str], str] = {}
        _cit_counter = 0
        _cit_entries: list[dict] = []

        for _ei in _enriched:
            for _f in _ei['facts']:
                _src = _f.get('source', {})
                _dk = (_src.get('chunk_id', ''), _norm(_src.get('excerpt', '')))
                if _dk not in _excerpt_to_cid:
                    _cit_counter += 1
                    _cid = f'citation-{_cit_counter:03d}'
                    _excerpt_to_cid[_dk] = _cid
                    _cit_entries.append({
                        'citation_id':      _cid,
                        'fact_id':          _f['fact_id'],
                        'actor_id':         None,
                        'chunk_id':         _src.get('chunk_id', ''),
                        'document_title':   _src.get('source_document', ''),
                        'source_location':  _src.get('location', ''),
                        'original_excerpt': _src.get('excerpt', ''),
                    })
                _f['citation_id'] = _excerpt_to_cid[_dk]

        _ext_artifact = {
            'artifact_version': '2.1-draft',
            'country':          _country,
            'section_id':       _sid,
            'spec_version':     _spec.get('spec_version', ''),
            'items':            _enriched,
            'counts': {
                'total_sub_sections': len(_enriched),
                'total_facts':        sum(len(i['facts']) for i in _enriched),
                'total_citations':    _cit_counter,
                'total_prompt_tokens': sum(int(i.get('prompt_tokens') or 0) for i in _enriched),
                'total_completion_tokens': sum(int(i.get('completion_tokens') or 0) for i in _enriched),
                'shard_counts_by_sub_section': {
                    i['sub_section_id']: i.get('shard_count', 1) for i in _enriched
                },
                'evidence_chars_by_sub_section': {
                    i['sub_section_id']: i.get('evidence_chars') for i in _enriched
                },
                'max_evidence_chars_per_item': MAX_EVIDENCE_CHARS_PER_ITEM,
            },
        }
        _cit_registry = {
            'artifact_version': '2.1-draft',
            'country':          _country,
            'section_id':       _sid,
            'citations':        _cit_entries,
        }

        if _out_ext.exists() and not OVERWRITE:
            print(f'  SKIP write extraction [{_country}/{_sid}]: exists (OVERWRITE=False)')
        else:
            atomic_write(_out_ext, _ext_artifact)
            print(
                f'  WROTE {_out_ext.name}: '
                f'{_ext_artifact["counts"]["total_facts"]} facts, '
                f'{_cit_counter} citations'
            )

        if _out_cit.exists() and not OVERWRITE:
            print(f'  SKIP write registry [{_country}/{_sid}]: exists (OVERWRITE=False)')
        else:
            atomic_write(_out_cit, _cit_registry)
            print(f'  WROTE {_out_cit.name}: {len(_cit_entries)} citation entries')

        EXTRACTION_ARTIFACTS[_key] = _ext_artifact
        CITATION_REGISTRIES[_key]  = _cit_registry
        CITATION_DEDUP_STATE[_key] = {
            'excerpt_to_cid': _excerpt_to_cid,
            'cit_counter': _cit_counter,
            'cit_entries': _cit_entries,
        }

print('\nFact and citation registry assignment complete.')
'''

set_cell_source(3, CELL3)
set_cell_source(7, CELL7)
set_cell_source(8, CELL8)

NB_PATH.write_text(json.dumps(nb, indent=2, ensure_ascii=False) + '\n')
print('Patched cells 3, 7, 8')
print('cell count', len(nb['cells']))
