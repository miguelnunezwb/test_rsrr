#!/usr/bin/env python3
"""Stage 5: character budget, extraction sharding, token instrumentation in 09."""

from __future__ import annotations

import json
from pathlib import Path

nb_path = Path("notebooks/09_generate_sections.ipynb")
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


# --- config cell: add budgets ---
idx_cfg = find_cell(lambda s: "STAGE_MODELS" in s and "ENABLED_COUNTRIES" in s)
src = get_src(idx_cfg)
if "MAX_EVIDENCE_CHARS_PER_ITEM" not in src:
    src = src.replace(
        "MAX_RETRIES: int     = 3      # retries for transient API failures (RateLimit, 5xx, etc.)\n",
        "MAX_RETRIES: int     = 3      # retries for transient API failures (RateLimit, 5xx, etc.)\n"
        "\n"
        "# ── Evidence budget / sharding (Stage 5) ────────────────────────────────────\n"
        "# Character budget for one extraction call. Over budget but under the tripwire\n"
        "# => shard into ceil(chars / budget) calls. Over tripwire => raise (bug).\n"
        "MAX_EVIDENCE_CHARS_PER_ITEM: int = 140_000\n"
        "MAX_CHUNKS_TRIPWIRE: int = 250  # must match notebook 08 MAX_CHUNKS_PER_ITEM\n",
    )
    src = src.replace(
        "print(f'DRY_RUN            : {DRY_RUN}')\n",
        "print(f'DRY_RUN            : {DRY_RUN}')\n"
        "print(f'Max evidence chars : {MAX_EVIDENCE_CHARS_PER_ITEM}')\n"
        "print(f'Chunk tripwire      : {MAX_CHUNKS_TRIPWIRE}')\n",
    )
    set_src(idx_cfg, src)
    print("added budget constants")

# --- replace extraction cell ---
idx_ext = find_cell(lambda s: "def _build_chunk_payload" in s and "EXTRACTION_RESULTS" in s)
new_ext = r'''# ── Step 7: Extraction stage ──────────────────────────────────────────────────
# One extraction call per sub_section, sharded by MAX_EVIDENCE_CHARS_PER_ITEM.
# Application code validates chunk IDs and excerpt occurrence.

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

            if _n_chars <= MAX_EVIDENCE_CHARS_PER_ITEM:
                _shards = [_raw_chunks]
            else:
                _n_need = max(1, _math_ext.ceil(_n_chars / MAX_EVIDENCE_CHARS_PER_ITEM))
                print(
                    f'\n  WARNING: evidence over budget for {_country}/{_sid}/{_sid2}: '
                    f'{_n_chars} chars > {MAX_EVIDENCE_CHARS_PER_ITEM}; '
                    f'sharding into ~{_n_need} call(s)',
                    flush=True,
                )
                _shards = _shard_chunks(_raw_chunks, MAX_EVIDENCE_CHARS_PER_ITEM)

            _kept_facts: list[dict] = []
            _dropped = 0
            _shard_metas: list[dict] = []
            _total_prompt = 0
            _total_completion = 0

            for _shard_idx, _shard in enumerate(_shards, start=1):
                _payload   = _build_chunk_payload(_shard)
                _ctext_map = {c['chunk_id']: c.get('chunk_text', '') for c in _shard}
                _shard_chars = _chunk_text_chars(_shard)

                _user = json.dumps({
                    'section':         _section_payload(_spec),
                    'sub_section':     _subsection_prompt_payload(_sub),
                    'scope':           _scope,
                    'key_definitions': _selected_key_definitions(
                        _spec, _sub.get('key_definition_terms', [])
                    ),
                    'chunks':          _payload,
                    'shard': {
                        'index':       _shard_idx,
                        'count':       len(_shards),
                        'chunk_count': len(_payload),
                        'char_count':  _shard_chars,
                    },
                }, ensure_ascii=False, indent=2)

                _meta: dict = {}
                print(
                    f'  [extract] {_country}/{_sid} sub_section/{_sid2} '
                    f'shard {_shard_idx}/{len(_shards)}: '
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
                    f'section_id mismatch in extract response for {_sid2!r}'
                )
                assert _parsed.get('sub_section_id') == _sid2, (
                    'sub_section_id mismatch in extract response'
                )

                _shard_kept = 0
                for _fact in _parsed.get('facts', []):
                    _src = _fact.get('source', {})
                    _cid = _src.get('chunk_id', '')
                    if _cid not in _known_cids:
                        _dropped += 1
                        print(
                            f'\n    DROP fact (unknown chunk_id={_cid!r}, '
                            f'sub_section={_sid2!r})',
                            flush=True,
                        )
                        continue
                    _exc = _src.get('excerpt', '')
                    _ct  = _ctext_map.get(_cid) or _all_ctext_map.get(_cid, '')
                    if _exc and _ct and not excerpt_in_chunk(_exc, _ct):
                        _dropped += 1
                        print(
                            f'\n    DROP fact (excerpt not in chunk {_cid!r}, '
                            f'sub_section={_sid2!r}):\n'
                            f'      excerpt[{len(_exc)}]: {_exc[:160]!r}',
                            flush=True,
                        )
                        continue
                    _kept_facts.append(_fact)
                    _shard_kept += 1

                _pt = int(_meta.get('prompt_tokens') or 0)
                _ctok = int(_meta.get('completion_tokens') or 0)
                _total_prompt += _pt
                _total_completion += _ctok
                _shard_metas.append({
                    'shard_index':       _shard_idx,
                    'chunk_count':       len(_payload),
                    'char_count':        _shard_chars,
                    'prompt_tokens':     _pt,
                    'completion_tokens': _ctok,
                    'facts_kept':        _shard_kept,
                })
                print(f'{_shard_kept} fact(s); tokens prompt={_pt} completion={_ctok}')

            _item_results.append({
                'section_id':         _sid,
                'sub_section_id':     _sid2,
                'question':           _collapse_text(_sub.get('sub_section_question', '')),
                'facts':              _kept_facts,
                'evidence_chars':     _n_chars,
                'evidence_chunks':    _n_chunks,
                'shard_count':        len(_shards),
                'prompt_tokens':      _total_prompt,
                'completion_tokens':  _total_completion,
                'shard_metadata':     _shard_metas,
                '_meta': {
                    'prompt_tokens':     _total_prompt,
                    'completion_tokens': _total_completion,
                    'shard_count':       len(_shards),
                },
            })
            _drop_note = f', dropped {_dropped}' if _dropped else ''
            print(
                f'  [extract] {_country}/{_sid}/{_sid2} TOTAL: '
                f'{len(_kept_facts)} fact(s) across {len(_shards)} shard(s)'
                f'{_drop_note}; chars={_n_chars}'
            )

        EXTRACTION_RESULTS[_key] = _item_results
        print(f'  extraction complete [{_country}/{_sid}]: {len(_item_results)} sub_section item(s)')

print('\nExtraction stage complete.')
'''
set_src(idx_ext, new_ext)
print("replaced extraction cell")

# --- registry cell: persist token/shard info into extraction artifact ---
idx_reg = find_cell(lambda s: "EXTRACTION_ARTIFACTS" in s and "CITATION_REGISTRIES" in s)
src = get_src(idx_reg)
old_enriched = """            _enriched.append({
                'section_id':     _sid,
                'sub_section_id': _sid2,
                'question':       _q,
                'facts':          _enriched_facts,
            })"""
new_enriched = """            _enriched.append({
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
            })"""
if "shard_count" not in src:
    assert old_enriched in src
    src = src.replace(old_enriched, new_enriched)

old_counts = """            'counts': {
                'total_sub_sections': len(_enriched),
                'total_facts':        sum(len(i['facts']) for i in _enriched),
                'total_citations':    _cit_counter,
            },
        }"""
new_counts = """            'counts': {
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
        }"""
if "total_prompt_tokens" not in src:
    assert old_counts in src
    src = src.replace(old_counts, new_counts)
set_src(idx_reg, src)
print("updated extraction artifact schema")

nb_path.write_text(json.dumps(nb, indent=2, ensure_ascii=False) + "\n")
print("Stage 5 notebook 09 patch complete")
