#!/usr/bin/env python3
"""One-shot patcher: Stage 1 changes to notebooks/08_retrieve.ipynb."""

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


# --- cell 10: ann + tripwire 250 ---
src = get_src(10)
src = src.replace(
    "MAX_CHUNKS_PER_ITEM: int = 80  # maximum pooled/deduplicated chunks per sub_section",
    "MAX_CHUNKS_PER_ITEM: int = 250  # bug tripwire for runaway expansion; not a capacity budget",
)
src = src.replace(
    "QUERY_TYPE: str    = 'hybrid'  # 'ann' | 'hybrid' | 'full_text'",
    "QUERY_TYPE: str    = 'ann'  # 'ann' | 'hybrid' | 'full_text'",
)
assert "MAX_CHUNKS_PER_ITEM: int = 250" in src
assert "QUERY_TYPE: str    = 'ann'" in src
set_src(10, src)

# --- cell 28: metadata passthrough in RAW_MATCHES ---
src = get_src(28)
old = """        RAW_MATCHES.append({
            'section_id':       _job['section_id'],
            'country':          _job['country'],
            'sub_section_id':   _job['sub_section_id'],
            'paragraph_id':     _job.get('paragraph_id'),
            'table_id':         _job.get('table_id'),
            'retrieval_pass':   _job['retrieval_pass'],
            'query_id':         _job['query_id'],
            'query_text':       _job['query_text'],
            'rank':             _rank,
            'similarity_score': _score_val,
            'chunk_id':         _chunk_id,
            'document_id':      _row.get('document_id') or '',
            'document_title':   _row.get('document_title') or '',
            'source_location':  _row.get('citation_locator') or '',
            'source_language':  _row.get('language') or '',
            'chunk_text':       _chunk_text,
        })"""
new = """        RAW_MATCHES.append({
            'section_id':       _job['section_id'],
            'country':          _job['country'],
            'sub_section_id':   _job['sub_section_id'],
            'paragraph_id':     _job.get('paragraph_id'),
            'table_id':         _job.get('table_id'),
            'retrieval_pass':   _job['retrieval_pass'],
            'query_id':         _job['query_id'],
            'query_text':       _job['query_text'],
            'rank':             _rank,
            'similarity_score': _score_val,
            'chunk_id':         _chunk_id,
            'document_id':      _row.get('document_id') or '',
            'document_title':   _row.get('document_title') or '',
            'source_location':  _row.get('citation_locator') or '',
            'source_language':  _row.get('language') or '',
            'source_type':      _row.get('source_type') or '',
            'chunking_method':  _row.get('chunking_method') or '',
            'chunk_text':       _chunk_text,
        })"""
assert old in src, "RAW_MATCHES.append block not found"
src = src.replace(old, new)
set_src(28, src)

# --- cell 31: dedup metadata ---
src = get_src(31)
old = """            node['_seen'][cid] = {
                'chunk_id':               cid,
                'document_id':            m['document_id'],
                'document_title':         m['document_title'],
                'source_location':        m['source_location'],
                'source_language':        m['source_language'],
                'chunk_text':             m['chunk_text'],
                'retrieved_by_query_ids': [],
            }"""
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
            }"""
assert old in src, "dedup seen block not found"
src = src.replace(old, new)
set_src(31, src)

# --- cell 36: char totals + corpus inventory ---
src = get_src(36)
helper = r'''
def _load_corpus_inventory(countries: list) -> dict:
    """Load corpus inventory for artifact embedding (tier-recall denominators).

    Prefers a live SQL warehouse query against gold_retrieval_chunks; falls back
    to the Stage 0 cached inventory file when the warehouse is unavailable.
    """
    countries_u = [str(c).upper() for c in countries]
    nested: dict = {}
    rows: list = []
    by_document: list = []

    def _coerce_rows(raw_rows, cols):
        out = []
        for r in raw_rows:
            d = dict(zip(cols, r)) if not isinstance(r, dict) else dict(r)
            for k in ('chunks', 'min_page', 'max_page'):
                if k in d and d[k] is not None:
                    d[k] = int(d[k])
            out.append(d)
        return out

    try:
        from databricks.sdk import WorkspaceClient

        w = WorkspaceClient()
        warehouses = list(w.warehouses.list())
        if not warehouses:
            raise RuntimeError('No SQL warehouses available')
        # Prefer a running warehouse; otherwise start the first one.
        wh = next(
            (x for x in warehouses if str(getattr(x, 'state', '')).endswith('RUNNING')),
            warehouses[0],
        )
        wh_id = wh.id
        state = str(getattr(wh, 'state', ''))
        if not state.endswith('RUNNING'):
            print(f'Starting SQL warehouse {wh.name!r} ({wh_id}) for corpus inventory...')
            w.warehouses.start(id=wh_id)
            import time
            for _ in range(36):
                wh = w.warehouses.get(id=wh_id)
                if str(wh.state).endswith('RUNNING'):
                    break
                time.sleep(5)
        country_list = ', '.join(f"'{c}'" for c in countries_u)
        sql_type = (
            "SELECT country, source_type, chunking_method, COUNT(*) AS chunks "
            "FROM rsrs_dev.parse_docs.gold_retrieval_chunks "
            f"WHERE country IN ({country_list}) "
            "GROUP BY 1, 2, 3 ORDER BY 1, 2"
        )
        sql_doc = (
            "SELECT country, document_title, source_type, chunking_method, COUNT(*) AS chunks, "
            "MIN(page_start) AS min_page, MAX(page_end) AS max_page "
            "FROM rsrs_dev.parse_docs.gold_retrieval_chunks "
            f"WHERE country IN ({country_list}) "
            "GROUP BY 1, 2, 3, 4 ORDER BY 1, 2"
        )
        resp = w.statement_execution.execute_statement(
            warehouse_id=wh_id, statement=sql_type, wait_timeout='50s',
        )
        cols = [c.name for c in resp.manifest.schema.columns]
        rows = _coerce_rows(resp.result.data_array or [], cols)
        resp2 = w.statement_execution.execute_statement(
            warehouse_id=wh_id, statement=sql_doc, wait_timeout='50s',
        )
        cols2 = [c.name for c in resp2.manifest.schema.columns]
        by_document = _coerce_rows(resp2.result.data_array or [], cols2)
        print(
            f'Corpus inventory loaded from warehouse '
            f'({len(rows)} type rows, {len(by_document)} documents).'
        )
    except Exception as e:
        cache = REPO_ROOT / '.local_data' / 'baseline_stage0' / 'corpus_inventory.json'
        print(
            f'WARNING: live corpus inventory failed ({type(e).__name__}: {e}); '
            f'falling back to {cache}'
        )
        cached = json.loads(cache.read_text())
        rows = [
            r for r in cached.get('rows', [])
            if str(r.get('country', '')).upper() in countries_u
        ]
        by_document = [
            r for r in cached.get('by_document', [])
            if str(r.get('country', '')).upper() in countries_u
        ]

    for r in rows:
        nested.setdefault(r['country'], {}).setdefault(r['source_type'], {})[
            r['chunking_method']
        ] = int(r['chunks'])

    return {
        'by_source_type': nested,
        'rows': rows,
        'by_document': by_document,
    }


'''
if "def _load_corpus_inventory" not in src:
    assert "def _fs(section_id: str) -> str:" in src
    src = src.replace(
        "def _fs(section_id: str) -> str:",
        helper + "def _fs(section_id: str) -> str:",
    )

old_sig = """def _build_artifact(
    country: str,
    spec: dict,
    raw_matches: list,
    dedup_results: dict,
    all_jobs: list,
    retrieval_timestamp: str,
) -> dict:"""
new_sig = """def _build_artifact(
    country: str,
    spec: dict,
    raw_matches: list,
    dedup_results: dict,
    all_jobs: list,
    retrieval_timestamp: str,
    corpus_inventory: dict | None = None,
) -> dict:"""
assert old_sig in src
src = src.replace(old_sig, new_sig)

old_counts = """    dedup_count_by_sub_section: dict = {
        sub_section_id: len(item_data.get('chunks', []))
        for sub_section_id, item_data in my_dedup.items()
    }

    return {
        'artifact_metadata': {
            'country':             country,
            'country_name':        VALID_COUNTRIES.get(country, ''),
            'section_id':          section_id,
            'section_title':       spec.get('title', ''),
            'spec_path':           spec['_path'],
            'spec_version':        spec.get('spec_version', ''),
            'retrieval_timestamp': retrieval_timestamp,
            'retrieval_config': {
                'endpoint':                ENDPOINT_NAME,
                'index':                   INDEX_NAME,
                'num_results':             NUM_RESULTS,
                'query_type':              QUERY_TYPE,
                'similarity_threshold':    SIMILARITY_THRESHOLD,
                'broad_discovery_enabled': ENABLE_BROAD_DISCOVERY,
                'dry_run':                 DRY_RUN,
            },
            'vector_index': INDEX_NAME,
        },
        'query_matches':       my_matches,
        'deduplicated_chunks': my_dedup,
        'counts': {
            'queries_executed':             queries_executed,
            'queries_with_results':         queries_with_results,
            'queries_with_zero_results':    queries_zero_results,
            'total_query_matches':          len(my_matches),
            'deduplicated_chunks_by_sub_section': dedup_count_by_sub_section,
        },
    }"""
new_counts = """    dedup_count_by_sub_section: dict = {
        sub_section_id: len(item_data.get('chunks', []))
        for sub_section_id, item_data in my_dedup.items()
    }
    characters_by_sub_section: dict = {
        sub_section_id: sum(len(c.get('chunk_text') or '') for c in item_data.get('chunks', []))
        for sub_section_id, item_data in my_dedup.items()
    }

    meta = {
        'country':             country,
        'country_name':        VALID_COUNTRIES.get(country, ''),
        'section_id':          section_id,
        'section_title':       spec.get('title', ''),
        'spec_path':           spec['_path'],
        'spec_version':        spec.get('spec_version', ''),
        'retrieval_timestamp': retrieval_timestamp,
        'retrieval_config': {
            'endpoint':                ENDPOINT_NAME,
            'index':                   INDEX_NAME,
            'num_results':             NUM_RESULTS,
            'query_type':              QUERY_TYPE,
            'similarity_threshold':    SIMILARITY_THRESHOLD,
            'broad_discovery_enabled': ENABLE_BROAD_DISCOVERY,
            'dry_run':                 DRY_RUN,
            'max_chunks_per_item':     MAX_CHUNKS_PER_ITEM,
        },
        'vector_index': INDEX_NAME,
    }
    if corpus_inventory is not None:
        # Embed only this country's slice plus shared document rows.
        country_inv = {
            'by_source_type': {
                country: (corpus_inventory.get('by_source_type') or {}).get(country, {})
            },
            'rows': [
                r for r in (corpus_inventory.get('rows') or [])
                if str(r.get('country', '')).upper() == country.upper()
            ],
            'by_document': [
                r for r in (corpus_inventory.get('by_document') or [])
                if str(r.get('country', '')).upper() == country.upper()
            ],
        }
        meta['corpus_inventory'] = country_inv

    return {
        'artifact_metadata': meta,
        'query_matches':       my_matches,
        'deduplicated_chunks': my_dedup,
        'counts': {
            'queries_executed':             queries_executed,
            'queries_with_results':         queries_with_results,
            'queries_with_zero_results':    queries_zero_results,
            'total_query_matches':          len(my_matches),
            'deduplicated_chunks_by_sub_section': dedup_count_by_sub_section,
            'characters_by_sub_section':    characters_by_sub_section,
        },
    }"""
assert old_counts in src, "counts block not found"
src = src.replace(old_counts, new_counts)

old_write_loop = """WRITTEN_PATHS = []
for spec in SECTION_SPECS:
    for country in ENABLED_COUNTRIES:
        artifact = _build_artifact(
            country=country,
            spec=spec,
            raw_matches=RAW_MATCHES,
            dedup_results=DEDUP_RESULTS,
            all_jobs=ALL_JOBS,
            retrieval_timestamp=_retrieval_timestamp,
        )"""
new_write_loop = """CORPUS_INVENTORY = _load_corpus_inventory(ENABLED_COUNTRIES)

WRITTEN_PATHS = []
for spec in SECTION_SPECS:
    for country in ENABLED_COUNTRIES:
        artifact = _build_artifact(
            country=country,
            spec=spec,
            raw_matches=RAW_MATCHES,
            dedup_results=DEDUP_RESULTS,
            all_jobs=ALL_JOBS,
            retrieval_timestamp=_retrieval_timestamp,
            corpus_inventory=CORPUS_INVENTORY,
        )"""
assert old_write_loop in src, "write loop not found"
src = src.replace(old_write_loop, new_write_loop)
set_src(36, src)

nb_path.write_text(json.dumps(nb, indent=2, ensure_ascii=False) + "\n")
print("notebook 08 patched for Stage 1")

nb2 = json.loads(nb_path.read_text())
s10 = "".join(nb2["cells"][10]["source"])
s28 = "".join(nb2["cells"][28]["source"])
s31 = "".join(nb2["cells"][31]["source"])
s36 = "".join(nb2["cells"][36]["source"])
assert "QUERY_TYPE: str    = 'ann'" in s10
assert "MAX_CHUNKS_PER_ITEM: int = 250" in s10
assert "'source_type':" in s28 and "'chunking_method':" in s28
assert "'source_type':" in s31 and "'chunking_method':" in s31
assert "characters_by_sub_section" in s36
assert "_load_corpus_inventory" in s36
assert "corpus_inventory=CORPUS_INVENTORY" in s36
print("sanity OK")
