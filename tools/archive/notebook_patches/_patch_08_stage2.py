#!/usr/bin/env python3
"""One-shot patcher: Stage 2 chunking_method filter threading in 08_retrieve.ipynb."""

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


# --- cell 18: put chunking_method on jobs ---
src = get_src(18)

# discovery: inherit unanimous subsection chunking_method if present
old_disc = """            if enable_broad_discovery:
                jobs.append({
                    **base,
                    'sub_section_id':  'section_discovery',
                    'retrieval_pass':  'section_question',
                    'query_id':        'discovery_01',
                    'query_text':      _with_key_definitions(spec['section_question'], spec),
                })"""
new_disc = """            if enable_broad_discovery:
                _disc_methods = {
                    (sub.get('retrieval') or {}).get('chunking_method')
                    for sub in spec.get('sub_sections', [])
                }
                _disc_methods.discard(None)
                _disc_job = {
                    **base,
                    'sub_section_id':  'section_discovery',
                    'retrieval_pass':  'section_question',
                    'query_id':        'discovery_01',
                    'query_text':      _with_key_definitions(spec['section_question'], spec),
                }
                if len(_disc_methods) == 1:
                    _disc_job['chunking_method'] = next(iter(_disc_methods))
                jobs.append(_disc_job)"""
assert old_disc in src, "discovery block not found"
src = src.replace(old_disc, new_disc)

# subsection jobs: include chunking_method from retrieval block
old_sub_loop_head = """            for sub in spec.get('sub_sections', []):
                sub_id = sub['id']
                sub_retrieval = sub.get('retrieval') or {}
                use_key_defs = sub_retrieval.get('key_definitions', True)
                key_terms = sub.get('key_definition_terms', [])
                if sub_retrieval.get('sub_section_question', True):
                    jobs.append({
                        **base,
                        'sub_section_id': sub_id,
                        'retrieval_pass': 'sub_section_question',
                        'query_id':       f'sub_{sub_id}_01',
                        'query_text':     _with_key_definitions(
                            sub.get('sub_section_question', ''),
                            spec,
                            key_terms,
                            include_definitions=use_key_defs,
                        ),
                    })"""
new_sub_loop_head = """            for sub in spec.get('sub_sections', []):
                sub_id = sub['id']
                sub_retrieval = sub.get('retrieval') or {}
                use_key_defs = sub_retrieval.get('key_definitions', True)
                key_terms = sub.get('key_definition_terms', [])
                job_filters = {}
                if sub_retrieval.get('chunking_method'):
                    job_filters['chunking_method'] = sub_retrieval['chunking_method']
                if sub_retrieval.get('sub_section_question', True):
                    jobs.append({
                        **base,
                        'sub_section_id': sub_id,
                        'retrieval_pass': 'sub_section_question',
                        'query_id':       f'sub_{sub_id}_01',
                        'query_text':     _with_key_definitions(
                            sub.get('sub_section_question', ''),
                            spec,
                            key_terms,
                            include_definitions=use_key_defs,
                        ),
                        **job_filters,
                    })"""
assert old_sub_loop_head in src, "sub loop head not found"
src = src.replace(old_sub_loop_head, new_sub_loop_head)

# paragraph jobs
old_para = """                            jobs.append({
                                **base,
                                'sub_section_id': sub_id,
                                'paragraph_id':   para_id,
                                'retrieval_pass': 'paragraph_question',
                                'query_id':       f'sub_{sub_id}_{para_id}_{q_idx:02d}',
                                'query_text':     _with_key_definitions(
                                    q_text,
                                    spec,
                                    key_terms,
                                    include_definitions=use_key_defs,
                                ),
                            })"""
new_para = """                            jobs.append({
                                **base,
                                'sub_section_id': sub_id,
                                'paragraph_id':   para_id,
                                'retrieval_pass': 'paragraph_question',
                                'query_id':       f'sub_{sub_id}_{para_id}_{q_idx:02d}',
                                'query_text':     _with_key_definitions(
                                    q_text,
                                    spec,
                                    key_terms,
                                    include_definitions=use_key_defs,
                                ),
                                **job_filters,
                            })"""
assert old_para in src, "para jobs not found"
src = src.replace(old_para, new_para)

# table jobs
old_table = """                        jobs.append({
                            **base,
                            'sub_section_id': sub_id,
                            'table_id':       table_id,
                            'retrieval_pass': 'table_question',
                            'query_id':       f'sub_{sub_id}_{table_id}_table_01',
                            'query_text':     _with_key_definitions(
                                table.get('table_question', ''),
                                spec,
                                key_terms,
                                include_definitions=use_key_defs,
                            ),
                        })"""
new_table = """                        jobs.append({
                            **base,
                            'sub_section_id': sub_id,
                            'table_id':       table_id,
                            'retrieval_pass': 'table_question',
                            'query_id':       f'sub_{sub_id}_{table_id}_table_01',
                            'query_text':     _with_key_definitions(
                                table.get('table_question', ''),
                                spec,
                                key_terms,
                                include_definitions=use_key_defs,
                            ),
                            **job_filters,
                        })"""
assert old_table in src, "table jobs not found"
src = src.replace(old_table, new_table)
set_src(18, src)

# --- cell 25: retrieve_chunks accepts filters ---
src = get_src(25)
old_fn = '''def retrieve_chunks(
    query_text: str,
    country: str,
    num_results: int = NUM_RESULTS,
    query_type: str = QUERY_TYPE,
) -> list:
    \'\'\'Retrieve chunks from the AI Search index for an English query and country.

    Parameters
    ----------
    query_text : str
        English-language retrieval query. French source passages are retrieved
        via multilingual semantic similarity.
    country : str
        ISO 3166-1 alpha-2 country code for the filter (e.g. "BF").
    num_results : int
        Chunks to return (10-100 per Databricks guidance).
    query_type : str
        "ann", "hybrid", or "full_text".

    Returns
    -------
    list[dict]
        Row dicts from gold_retrieval_chunks plus "score".
        Keys: chunk_id, document_id, source_path, document_title, language,
        country, page_start, page_end, chunk_text, chunking_method, source_type,
        section_heading, sheet_name, row_range, citation_locator, created_at,
        score.

    Notes
    -----
    Filter syntax is dict form (standard-endpoint convention). For a
    storage-optimized endpoint, replace with SQL string: f"country = '{country}'".
    Do not translate queries into French; multilingual embeddings handle retrieval.
    \'\'\'
    filters: dict = {'country': country}
    api_type = query_type.upper()'''
new_fn = '''def retrieve_chunks(
    query_text: str,
    country: str,
    num_results: int = NUM_RESULTS,
    query_type: str = QUERY_TYPE,
    chunking_method: str | None = None,
    source_type=None,
) -> list:
    \'\'\'Retrieve chunks from the AI Search index for an English query and country.

    Parameters
    ----------
    query_text : str
        English-language retrieval query. French source passages are retrieved
        via multilingual semantic similarity.
    country : str
        ISO 3166-1 alpha-2 country code for the filter (e.g. "BF").
    num_results : int
        Chunks to return (10-100 per Databricks guidance).
    query_type : str
        "ann", "hybrid", or "full_text".
    chunking_method : str | None
        Optional equality filter on chunking_method (e.g. "page_window_v1").
    source_type : str | list[str] | None
        Optional equality / list filter on source_type.

    Returns
    -------
    list[dict]
        Row dicts from gold_retrieval_chunks plus "score".
        Keys: chunk_id, document_id, source_path, document_title, language,
        country, page_start, page_end, chunk_text, chunking_method, source_type,
        section_heading, sheet_name, row_range, citation_locator, created_at,
        score.

    Notes
    -----
    Filter syntax is dict form (standard-endpoint convention). For a
    storage-optimized endpoint, replace with SQL string: f"country = '{country}'".
    Do not translate queries into French; multilingual embeddings handle retrieval.
    \'\'\'
    filters: dict = {'country': country}
    if chunking_method:
        filters['chunking_method'] = chunking_method
    if source_type:
        filters['source_type'] = source_type
    api_type = query_type.upper()'''
assert old_fn in src, "retrieve_chunks signature not found"
src = src.replace(old_fn, new_fn)
set_src(25, src)

# --- cell 28: pass filters from job into retrieve_chunks ---
src = get_src(28)
# find the retrieve_chunks call
old_call = """        _rows = retrieve_chunks(
            query_text=_job['query_text'],
            country=_job['country'],
            num_results=NUM_RESULTS,
            query_type=QUERY_TYPE,
        )"""
new_call = """        _rows = retrieve_chunks(
            query_text=_job['query_text'],
            country=_job['country'],
            num_results=NUM_RESULTS,
            query_type=QUERY_TYPE,
            chunking_method=_job.get('chunking_method'),
            source_type=_job.get('source_type'),
        )"""
assert old_call in src, "retrieve_chunks call not found"
src = src.replace(old_call, new_call)
set_src(28, src)

nb_path.write_text(json.dumps(nb, indent=2, ensure_ascii=False) + "\n")
print("notebook 08 patched for Stage 2")
