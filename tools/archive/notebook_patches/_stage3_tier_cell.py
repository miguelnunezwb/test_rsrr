# ── Stage 3: weighted evidence-tier additive union ────────────────────────────
# After the normal (country + optional chunking_method) pass, pull additional
# chunks per declared evidence_tier. Allocation is weight-proportional over
# TIER_CHAR_BUDGET_PER_SUBSECTION. If a tier's corpus fits in its share, ingest
# it exhaustively via SQL; otherwise run one filtered ANN query and trim by chars.

from collections import defaultdict as _defaultdict
import math as _math


def _inventory_chunk_count(
    inventory: dict,
    country: str,
    source_types: list,
    chunking_method: str | None,
) -> int:
    total = 0
    for r in inventory.get('rows') or []:
        if str(r.get('country', '')).upper() != country.upper():
            continue
        if r.get('source_type') not in source_types:
            continue
        if chunking_method and r.get('chunking_method') != chunking_method:
            continue
        total += int(r.get('chunks') or 0)
    return total


def _estimate_mean_page_chars(
    country: str,
    chunking_method: str | None = 'page_window_v1',
) -> int:
    lengths = [
        len(m.get('chunk_text') or '')
        for m in RAW_MATCHES
        if m.get('country') == country
        and (not chunking_method or m.get('chunking_method') == chunking_method)
    ]
    if lengths:
        return max(500, int(sum(lengths) / len(lengths)))
    return 2600


def _fetch_tier_chunks_sql(
    country: str,
    source_types: list,
    chunking_method: str | None,
) -> list:
    """Return all matching gold_retrieval_chunks rows for exhaustive tier ingest."""
    from databricks.sdk import WorkspaceClient

    if not source_types:
        return []
    w = WorkspaceClient()
    warehouses = list(w.warehouses.list())
    if not warehouses:
        raise RuntimeError('No SQL warehouses available for exhaustive tier fetch')
    wh = next(
        (x for x in warehouses if str(getattr(x, 'state', '')).endswith('RUNNING')),
        warehouses[0],
    )
    wh_id = wh.id
    if not str(getattr(wh, 'state', '')).endswith('RUNNING'):
        w.warehouses.start(id=wh_id)
        import time
        for _ in range(36):
            wh = w.warehouses.get(id=wh_id)
            if str(wh.state).endswith('RUNNING'):
                break
            time.sleep(5)
    type_list = ', '.join("'" + t.replace("'", "''") + "'" for t in source_types)
    where = f"country = '{country}' AND source_type IN ({type_list})"
    if chunking_method:
        where += f" AND chunking_method = '{chunking_method}'"
    sql = (
        "SELECT chunk_id, document_id, document_title, language, country, "
        "page_start, page_end, chunk_text, chunking_method, source_type, citation_locator "
        f"FROM rsrs_dev.parse_docs.gold_retrieval_chunks WHERE {where}"
    )
    resp = w.statement_execution.execute_statement(
        warehouse_id=wh_id, statement=sql, wait_timeout='50s',
    )
    cols = [c.name for c in resp.manifest.schema.columns]
    return [dict(zip(cols, raw)) for raw in (resp.result.data_array or [])]


def _rows_to_tier_matches(rows: list, job: dict, tier_name: str, pass_name: str) -> list:
    out = []
    for rank, row in enumerate(rows, start=1):
        out.append({
            'section_id':       job['section_id'],
            'country':          job['country'],
            'sub_section_id':   job['sub_section_id'],
            'paragraph_id':     None,
            'table_id':         None,
            'retrieval_pass':   pass_name,
            'evidence_tier':    tier_name,
            'query_id':         f"tier_{job['sub_section_id']}_{tier_name}",
            'query_text':       job.get('query_text') or '',
            'rank':             rank,
            'similarity_score': None if pass_name == 'evidence_tier_exhaustive' else row.get('score'),
            'chunk_id':         row.get('chunk_id') or '',
            'document_id':      row.get('document_id') or '',
            'document_title':   row.get('document_title') or '',
            'source_location':  row.get('citation_locator') or '',
            'source_language':  row.get('language') or '',
            'source_type':      row.get('source_type') or '',
            'chunking_method':  row.get('chunking_method') or '',
            'chunk_text':       row.get('chunk_text') or '',
        })
    return out


def _trim_rows_to_char_budget(rows: list, budget: int) -> tuple[list, bool]:
    """Keep rows in order until budget filled. Returns (rows, budget_exhausted)."""
    kept = []
    used = 0
    for row in rows:
        n = len(row.get('chunk_text') or '')
        if kept and used + n > budget:
            return kept, True
        kept.append(row)
        used += n
    return kept, False


TIER_PASS_STATS: dict = _defaultdict(dict)

# Build one representative job per (country, section, sub_section) that has tiers.
_tier_jobs = []
_seen_tier_keys = set()
for _spec in SECTION_SPECS:
    for _sub in _spec.get('sub_sections', []):
        _tiers = ((_sub.get('retrieval') or {}).get('evidence_tiers')) or []
        if not _tiers:
            continue
        for _country in ENABLED_COUNTRIES:
            _key = (_country, _spec['section_id'], _sub['id'])
            if _key in _seen_tier_keys:
                continue
            _seen_tier_keys.add(_key)
            _q = _collapse_text(_sub.get('sub_section_question') or _spec.get('section_question') or '')
            _tier_jobs.append({
                'country': _country,
                'section_id': _spec['section_id'],
                'section_id_fs': _spec['section_id'].replace('.', '_'),
                'section_title': _spec.get('title', ''),
                'spec_path': _spec['_path'],
                'spec_version': _spec.get('spec_version', ''),
                'sub_section_id': _sub['id'],
                'retrieval_pass': 'evidence_tier',
                'query_text': _q,
                'chunking_method': (_sub.get('retrieval') or {}).get('chunking_method'),
                'evidence_tiers': _tiers,
            })

print(f'Tier enrichment targets: {len(_tier_jobs)} subsection(s)')

CORPUS_INVENTORY = _load_corpus_inventory(ENABLED_COUNTRIES)

_tier_new_matches = []
for _job in _tier_jobs:
    _tiers = _job['evidence_tiers']
    _weight_sum = sum(max(float(t.get('weight') or 0), 0.0) for t in _tiers) or 1.0
    _mean_chars = _estimate_mean_page_chars(_job['country'], _job.get('chunking_method'))
    _stats = []
    for _tier in _tiers:
        _tname = _tier['name']
        _types = list(_tier.get('source_types') or [])
        _weight = float(_tier.get('weight') or 0)
        _share = int(TIER_CHAR_BUDGET_PER_SUBSECTION * (_weight / _weight_sum))
        _corpus_n = _inventory_chunk_count(
            CORPUS_INVENTORY, _job['country'], _types, _job.get('chunking_method')
        )
        _stat = {
            'tier': _tname,
            'weight': _weight,
            'char_share': _share,
            'corpus_chunks': _corpus_n,
            'mode': None,
            'retrieved_chunks': 0,
            'retrieved_chars': 0,
            'budget_exhausted': False,
            'absent': _corpus_n == 0,
        }
        if _corpus_n == 0:
            _stat['mode'] = 'absent'
            _stats.append(_stat)
            print(
                f"  {_job['country']}/{_job['sub_section_id']}/{_tname}: "
                f"absent in corpus (skip)"
            )
            continue

        _corpus_chars_est = _corpus_n * _mean_chars
        if _corpus_chars_est <= _share:
            _stat['mode'] = 'exhaustive'
            try:
                _rows = _fetch_tier_chunks_sql(
                    _job['country'], _types, _job.get('chunking_method')
                )
            except Exception as _e:
                print(
                    f"WARNING: exhaustive tier fetch failed for {_tname} "
                    f"({type(_e).__name__}: {_e}); falling back to filtered ANN"
                )
                _stat['mode'] = 'filtered_ann_fallback'
                _rows = []
                try:
                    _rows = retrieve_chunks(
                        query_text=_job['query_text'],
                        country=_job['country'],
                        num_results=min(100, max(_corpus_n, 1)),
                        query_type=QUERY_TYPE,
                        chunking_method=_job.get('chunking_method'),
                        source_type=_types,
                    )
                except Exception as _e2:
                    print(
                        f"WARNING: list source_type filter failed ({type(_e2).__name__}: {_e2}); "
                        f"looping per type"
                    )
                    for _st in _types:
                        _rows.extend(
                            retrieve_chunks(
                                query_text=_job['query_text'],
                                country=_job['country'],
                                num_results=min(100, max(_corpus_n, 1)),
                                query_type=QUERY_TYPE,
                                chunking_method=_job.get('chunking_method'),
                                source_type=_st,
                            )
                        )
            _kept, _exhausted = _trim_rows_to_char_budget(_rows, _share)
            _stat['budget_exhausted'] = bool(_exhausted and len(_kept) < len(_rows))
            _pass = 'evidence_tier_exhaustive'
        else:
            _stat['mode'] = 'filtered_ann'
            _n = min(100, max(1, _math.ceil(_share / max(_mean_chars, 1)) + 2))
            try:
                _rows = retrieve_chunks(
                    query_text=_job['query_text'],
                    country=_job['country'],
                    num_results=_n,
                    query_type=QUERY_TYPE,
                    chunking_method=_job.get('chunking_method'),
                    source_type=_types,
                )
            except Exception as _e:
                print(
                    f"WARNING: list source_type filter failed for {_tname} "
                    f"({type(_e).__name__}: {_e}); looping per type"
                )
                _rows = []
                for _st in _types:
                    _rows.extend(
                        retrieve_chunks(
                            query_text=_job['query_text'],
                            country=_job['country'],
                            num_results=_n,
                            query_type=QUERY_TYPE,
                            chunking_method=_job.get('chunking_method'),
                            source_type=_st,
                        )
                    )
                _by_id = {}
                for _r in sorted(_rows, key=lambda r: -(r.get('score') or 0)):
                    _by_id.setdefault(_r.get('chunk_id'), _r)
                _rows = sorted(_by_id.values(), key=lambda r: -(r.get('score') or 0))
            _kept, _exhausted = _trim_rows_to_char_budget(_rows, _share)
            _stat['budget_exhausted'] = _exhausted or (len(_kept) * _mean_chars >= _share)
            _pass = 'evidence_tier_ann'

        _matches = _rows_to_tier_matches(_kept, _job, _tname, _pass)
        _tier_new_matches.extend(_matches)
        _stat['retrieved_chunks'] = len(_matches)
        _stat['retrieved_chars'] = sum(len(m.get('chunk_text') or '') for m in _matches)
        # Recall against corpus for gate checks
        _stat['recall'] = (
            len({m['chunk_id'] for m in _matches}) / _corpus_n if _corpus_n else None
        )
        _stats.append(_stat)
        print(
            f"  {_job['country']}/{_job['sub_section_id']}/{_tname}: "
            f"mode={_stat['mode']} corpus={_corpus_n} share={_share} "
            f"got={_stat['retrieved_chunks']} chars={_stat['retrieved_chars']} "
            f"exhausted={_stat['budget_exhausted']} recall={_stat['recall']}"
        )

    TIER_PASS_STATS[(_job['country'], _job['section_id'], _job['sub_section_id'])] = _stats

# Union into RAW_MATCHES (additive). Dedup happens later by chunk_id.
_existing_keys = {
    (m['country'], m['section_id'], m['sub_section_id'], m['chunk_id'], m.get('query_id'))
    for m in RAW_MATCHES
}
_added = 0
for _m in _tier_new_matches:
    _k = (_m['country'], _m['section_id'], _m['sub_section_id'], _m['chunk_id'], _m['query_id'])
    if _k in _existing_keys:
        continue
    RAW_MATCHES.append(_m)
    _existing_keys.add(_k)
    _added += 1

print(f'Tier pass added {_added} raw match records (RAW_MATCHES now {len(RAW_MATCHES)}).')
