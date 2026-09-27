# ── Stage 4: neighbour expansion with overlap stitching ───────────────────────
# Expand page_window hits by pulling adjacent chunks from the same document_id
# (ordered by page_start). Guards:
#   1) never expand spreadsheet_sheet_v1
#   2) expansion ≤ EXPANSION_CHAR_SHARE of subsection characters (query+tier hits)
#   3) mark from_expansion=True (no rank/score as relevance evidence)
# Contiguous neighbours are charged at stitched cost (CHUNK_OVERLAP_CHARS stripped).

from collections import defaultdict as _defaultdict_exp
import re as _re_exp

EXPANSION_CHAR_SHARE = 0.30
_OVERLAP = int(globals().get('CHUNK_OVERLAP_CHARS', 250))


def _strip_overlap_prefix(prev_text: str, next_text: str, overlap: int = _OVERLAP) -> str:
    """Remove duplicated overlap / repeated heading prefix from next_text."""
    if not prev_text or not next_text:
        return next_text
    # Exact overlap window
    max_ov = min(overlap, len(prev_text), len(next_text))
    for n in range(max_ov, 40, -1):  # require a meaningful overlap
        if prev_text[-n:] == next_text[:n]:
            return next_text[n:]
    # Repeated heading line at start of next matching a line near end of prev
    next_lines = next_text.splitlines()
    if next_lines:
        heading = next_lines[0].strip()
        if heading and len(heading) >= 12:
            prev_tail = '\n'.join(prev_text.splitlines()[-8:])
            if heading in prev_tail:
                rest = '\n'.join(next_lines[1:])
                return rest.lstrip('\n') if rest is not None else next_text
    return next_text


def _fetch_document_chunks_sql(document_ids: list[str], country: str) -> list[dict]:
    from databricks.sdk import WorkspaceClient

    if not document_ids:
        return []
    w = WorkspaceClient()
    warehouses = list(w.warehouses.list())
    if not warehouses:
        raise RuntimeError('No SQL warehouses available for neighbour expansion')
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
    # Batch to keep SQL short
    out: list[dict] = []
    for i in range(0, len(document_ids), 20):
        batch = document_ids[i:i + 20]
        id_list = ', '.join("'" + d.replace("'", "''") + "'" for d in batch)
        sql = (
            "SELECT chunk_id, document_id, document_title, language, country, "
            "page_start, page_end, chunk_text, chunking_method, source_type, citation_locator "
            "FROM rsrs_dev.parse_docs.gold_retrieval_chunks "
            f"WHERE country = '{country}' AND document_id IN ({id_list}) "
            "AND chunking_method = 'page_window_v1' "
            "ORDER BY document_id, page_start, page_end, chunk_id"
        )
        resp = w.statement_execution.execute_statement(
            warehouse_id=wh_id, statement=sql, wait_timeout='50s',
        )
        cols = [c.name for c in resp.manifest.schema.columns]
        out.extend(dict(zip(cols, raw)) for raw in (resp.result.data_array or []))
    return out


def _page_key(row: dict) -> tuple:
    try:
        ps = int(row.get('page_start') or 0)
    except (TypeError, ValueError):
        ps = 0
    try:
        pe = int(row.get('page_end') or ps)
    except (TypeError, ValueError):
        pe = ps
    return (ps, pe, row.get('chunk_id') or '')


EXPANSION_STATS: dict = {}

# Expand per (country, section, sub_section) using current RAW_MATCHES as seeds.
_seed_groups: dict = _defaultdict_exp(list)
for _m in RAW_MATCHES:
    if _m.get('from_expansion'):
        continue
    _seed_groups[(_m['country'], _m['section_id'], _m['sub_section_id'])].append(_m)

_expansion_matches = []
for (_country, _section_id, _sub_id), _seeds in sorted(_seed_groups.items()):
    # Seed unique chunks (prefer non-spreadsheet)
    _seed_by_id = {}
    for _m in _seeds:
        cid = _m.get('chunk_id')
        if not cid:
            continue
        method = _m.get('chunking_method') or ''
        if method == 'spreadsheet_sheet_v1' or str(_m.get('source_location') or '').startswith('sheet:'):
            continue  # never expand spreadsheet hits
        _seed_by_id.setdefault(cid, _m)

    if not _seed_by_id:
        EXPANSION_STATS[(_country, _section_id, _sub_id)] = {
            'seed_chunks': 0, 'expanded_chunks': 0, 'expanded_chars_charged': 0,
            'budget': 0, 'share': EXPANSION_CHAR_SHARE,
        }
        continue

    _seed_chars = sum(len(m.get('chunk_text') or '') for m in _seed_by_id.values())
    # Budget is 30% of subsection evidence chars (seeds before expansion)
    _budget = int(_seed_chars * EXPANSION_CHAR_SHARE)
    _doc_ids = sorted({m.get('document_id') for m in _seed_by_id.values() if m.get('document_id')})
    try:
        _doc_rows = _fetch_document_chunks_sql(_doc_ids, _country)
    except Exception as _e:
        print(
            f"WARNING: neighbour expansion fetch failed for "
            f"{_country}/{_sub_id}: {type(_e).__name__}: {_e}"
        )
        continue

    _by_doc: dict = _defaultdict_exp(list)
    for _r in _doc_rows:
        if (_r.get('chunking_method') or '') == 'spreadsheet_sheet_v1':
            continue
        _by_doc[_r.get('document_id')].append(_r)
    for _did in _by_doc:
        _by_doc[_did].sort(key=_page_key)

    _present = set(_seed_by_id)
    _charged = 0
    _added_for_sub = []
    # Grow outward from each seed in page order: prefer nearer neighbours first
    _candidates = []  # (distance, seed_cid, row, prev_text_for_stitch)
    for _seed in _seed_by_id.values():
        _did = _seed.get('document_id')
        _rows = _by_doc.get(_did) or []
        _ids = [r.get('chunk_id') for r in _rows]
        if _seed['chunk_id'] not in _ids:
            continue
        _idx = _ids.index(_seed['chunk_id'])
        for dist in range(1, len(_rows)):
            for nxt_idx in (_idx - dist, _idx + dist):
                if nxt_idx < 0 or nxt_idx >= len(_rows):
                    continue
                _row = _rows[nxt_idx]
                _cid = _row.get('chunk_id')
                if not _cid or _cid in _present:
                    continue
                # stitch relative to the nearer already-present neighbour toward seed
                if nxt_idx > _idx:
                    _anchor = _rows[nxt_idx - 1]
                else:
                    _anchor = _rows[nxt_idx + 1]
                _candidates.append((dist, _seed['chunk_id'], _row, _anchor.get('chunk_text') or ''))

    _candidates.sort(key=lambda x: (x[0], x[1], _page_key(x[2])))
    for dist, _seed_cid, _row, _anchor_text in _candidates:
        _cid = _row.get('chunk_id')
        if _cid in _present:
            continue
        if (_row.get('chunking_method') or '') == 'spreadsheet_sheet_v1':
            continue
        raw_text = _row.get('chunk_text') or ''
        stitched = _strip_overlap_prefix(_anchor_text, raw_text, _OVERLAP)
        cost = len(stitched)
        if _added_for_sub and _charged + cost > _budget:
            break
        if not _added_for_sub and cost > _budget:
            # allow at least zero; skip oversized single neighbour if budget tiny
            break
        _present.add(_cid)
        _charged += cost
        _seed_ref = _seed_by_id[_seed_cid]
        _added_for_sub.append({
            'section_id':       _section_id,
            'country':          _country,
            'sub_section_id':   _sub_id,
            'paragraph_id':     None,
            'table_id':         None,
            'retrieval_pass':   'neighbour_expansion',
            'evidence_tier':    _seed_ref.get('evidence_tier'),
            'query_id':         f'expand_{_sub_id}_{_cid[:8]}',
            'query_text':       f'neighbour of {_seed_cid}',
            'rank':             None,
            'similarity_score': None,
            'chunk_id':         _cid,
            'document_id':      _row.get('document_id') or '',
            'document_title':   _row.get('document_title') or '',
            'source_location':  _row.get('citation_locator') or '',
            'source_language':  _row.get('language') or '',
            'source_type':      _row.get('source_type') or '',
            'chunking_method':  _row.get('chunking_method') or '',
            # Store stitched text so extractor sees seamless continuation.
            'chunk_text':       stitched if stitched else raw_text,
            'from_expansion':   True,
            'expanded_from_chunk_id': _seed_cid,
            'expansion_char_cost': cost,
            'raw_char_len': len(raw_text),
        })

    _expansion_matches.extend(_added_for_sub)
    EXPANSION_STATS[(_country, _section_id, _sub_id)] = {
        'seed_chunks': len(_seed_by_id),
        'seed_chars': _seed_chars,
        'expanded_chunks': len(_added_for_sub),
        'expanded_chars_charged': _charged,
        'budget': _budget,
        'share': EXPANSION_CHAR_SHARE,
        'share_used': (_charged / _seed_chars) if _seed_chars else 0.0,
    }
    print(
        f"  expand {_country}/{_sub_id}: seeds={len(_seed_by_id)} "
        f"added={len(_added_for_sub)} charged={_charged}/{_budget} "
        f"({(_charged / _seed_chars * 100) if _seed_chars else 0:.1f}% of subsection)"
    )

_existing_exp = {
    (m['country'], m['section_id'], m['sub_section_id'], m['chunk_id'])
    for m in RAW_MATCHES
}
_added_n = 0
for _m in _expansion_matches:
    _k = (_m['country'], _m['section_id'], _m['sub_section_id'], _m['chunk_id'])
    if _k in _existing_exp:
        continue
    RAW_MATCHES.append(_m)
    _existing_exp.add(_k)
    _added_n += 1

print(f'Neighbour expansion added {_added_n} raw match records (RAW_MATCHES now {len(RAW_MATCHES)}).')
