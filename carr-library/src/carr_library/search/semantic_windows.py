"""Candidate MiniLM source windows using the existing tokenizers encode API.

A separately loaded, approved local tokenizer must have padding and truncation
disabled. Only the prefixless 128-token MiniLM contract is supported here.
"""
from dataclasses import replace
from hashlib import sha256
from time import monotonic
from unicodedata import category

TOKEN_LIMIT = 128
MAX_WINDOWS = 500


class SemanticCapacityExceeded(ValueError):
    """A genuine bounded model capacity limit; not an integrity failure."""


def _encoding(tokenizer, text):
    if tokenizer.truncation is not None or tokenizer.padding is not None:
        raise ValueError('untruncated, unpadded tokenizer required')
    enc = tokenizer.encode(text, add_special_tokens=True)
    ids, offsets, mask = enc.ids, enc.offsets, enc.special_tokens_mask
    if (tokenizer.truncation is not None or tokenizer.padding is not None
            or enc.overflowing or not all(isinstance(v, (list, tuple)) for v in (ids, offsets, mask))
            or not ids or not len(ids) == len(offsets) == len(mask)
            or any(type(i) is not int or not 0 <= i < 2**32 for i in ids)):
        raise ValueError('invalid untruncated encoding')
    starts = []
    for offset, special in zip(offsets, mask):
        if not isinstance(offset, (list, tuple)) or len(offset) != 2:
            raise ValueError('invalid source character offsets')
        a, b = offset
        if (type(a) is not int or type(b) is not int or not 0 <= a <= b <= len(text)
                or type(special) is not int or special not in (0, 1)):
            raise ValueError('invalid source character offsets')
        if not special and a < b:
            if starts and a < starts[-1]:
                raise ValueError('nonmonotonic source offsets')
            starts.append(a)
    return len(ids), starts


def source_windows(tokenizer, raw, *, max_windows=MAX_WINDOWS, check=lambda: None):
    """Return a complete nonoverlapping partition of exact Unicode codepoints.

    Native tokenizer offsets propose cuts; every final raw slice is independently
    re-encoded with special tokens. Unrepresentable budgets fail explicitly.
    """
    if (not isinstance(raw, str) or not raw
            or type(max_windows) is not int or not 1 <= max_windows <= MAX_WINDOWS):
        raise ValueError('invalid source window budget')
    # The caller admits the full source hash and text before windowing. Bound
    # direct calls too, without scanning or tokenizing an unbounded string.
    if len(raw) > 200_000:
        raise SemanticCapacityExceeded('source exceeds semantic window character budget')
    if '\x00' in raw or any(category(c) == 'Cs' for c in raw):
        raise ValueError('invalid source window text')
    pending = [(0, len(raw))]
    result = []
    while pending:
        check()
        a, b = pending.pop()
        count, starts = _encoding(tokenizer, raw[a:b])
        check()
        if count <= TOKEN_LIMIT:
            result.append((a, b))
            continue
        # Use existing tokenizer offsets, not a new word/token segmenter.
        cuts = [i for i in set(starts) if 0 < i < b-a
                and not category(raw[a+i]).startswith('M')
                and raw[a+i] not in '\u200c\u200d\u2060'
                and raw[a+i-1] not in '\u200c\u200d\u2060'
                and raw[a+i-1:a+i+1] != '\r\n']
        if not cuts or len(result) + len(pending) + 2 > max_windows:
            raise SemanticCapacityExceeded('source cannot fit semantic window budget')
        cut = a + min(cuts, key=lambda i: (abs(2*i-(b-a)), i))
        pending.extend(((cut, b), (a, cut)))
    return tuple(result)


def search_windowed(workspace, passages, query, *, tokenizer=None,
                    semantic_ranker=None, limit=20, timeout=5.0,
                    cancelled=lambda: False, ranking='diverse', selected_edition_id=None):
    """Rank source pages with complete lexical and bounded semantic evidence.

    The caller owns snapshot authorization and model approval. This adapter
    accepts no arbitrary model prefixes. On budget errors the caller must show
    an explicit degraded status before retrying ordinary lexical search.
    Window cuts never remove whole-page lexical matches. Semantic windows are
    deduplicated to their source pages before combining the two page rankings.
    """
    from .thematic import Passage, _groups, _source_id, search, search_hybrid, fuse_scoped_rankings
    from .ranking import validate_ranking
    validate_ranking(ranking)
    if selected_edition_id is not None:
        from .thematic import _validate_selected_edition
        _validate_selected_edition(selected_edition_id)
    selection = {} if selected_edition_id is None else {'selected_edition_id': selected_edition_id}
    if not _source_id(workspace) or len(workspace) > 256:
        raise ValueError('invalid semantic window scope or budget')
    if semantic_ranker is None:
        return search_hybrid(workspace, passages, query, limit=limit,
                             timeout=timeout, cancelled=cancelled, ranking=ranking, **selection)
    if (tokenizer is None or not callable(semantic_ranker) or not callable(cancelled)
            or type(limit) is not int or not 1 <= limit <= 100
            or type(timeout) not in (int, float) or not 0 < timeout <= 60):
        raise ValueError('invalid semantic window scope or budget')
    deadline = monotonic() + timeout
    latched = False

    def stopped():
        nonlocal latched
        latched = latched or cancelled() or monotonic() >= deadline
        return latched

    def check():
        if stopped():
            raise TimeoutError('semantic windows cancelled or timed out')

    def remaining():
        check()
        value = deadline - monotonic()
        if value <= 0:
            raise TimeoutError('semantic windows cancelled or timed out')
        return min(timeout, value)

    check()
    groups = _groups(query)
    check()
    if not groups:
        return []
    refs, seen = [], set()
    size = 0
    # Admit structure and the complete scope budget before encoding or hashing
    # any page. A late oversized or duplicate entry must not trigger earlier
    # expensive page work. All digests still precede tokenization.
    for p in passages:
        check()
        if (type(p) is not Passage or p.workspace != workspace
                or any(not _source_id(v) or len(v) > 256
                       for v in (p.workspace, p.work_id, p.edition_id, p.revision_id, p.passage_id))
                or not isinstance(p.raw_page, str)
                or type(p.start) is not int or type(p.end) is not int
                or not 0 <= p.start < p.end <= len(p.raw_page)
                or not ((type(p.physical_index) is int and p.physical_index >= 1 and p.segment_index is None)
                        or (p.physical_index is None and type(p.segment_index) is int and p.segment_index >= 1))):
            raise ValueError('unverified or foreign passage')
        if selected_edition_id is not None:
            _validate_selected_edition(selected_edition_id, (p.edition_id,))
        key = (p.edition_id, p.revision_id, p.passage_id)
        size += len(p.raw_page)
        if key in seen or len(refs) >= MAX_WINDOWS or size > 10_000_000:
            raise ValueError('duplicate or excessive source scope')
        seen.add(key)
        refs.append(p)
    for p in refs:
        check()
        if '\x00' in p.raw_page:
            raise ValueError('unverified or foreign passage')
        digest = sha256(p.raw_page.encode('utf-8')).hexdigest()
        check()
        if digest != p.page_sha256:
            raise ValueError('unverified or foreign passage')
    check()
    if not refs:
        return []
    query_count, _ = _encoding(tokenizer, query)
    check()
    if query_count > TOKEN_LIMIT:
        raise SemanticCapacityExceeded('query exceeds model token budget; lexical fallback required')
    windows, parents = [], {}
    total = 0
    for p in refs:
        check()
        if len(windows) >= MAX_WINDOWS:
            raise SemanticCapacityExceeded('scope exceeds semantic window budget')
        for a, b in source_windows(tokenizer, p.raw_page[p.start:p.end],
                                   max_windows=MAX_WINDOWS-len(windows), check=check):
            a, b = a+p.start, b+p.start
            identity = 'window-v1:' + sha256(repr((p.workspace, p.edition_id,
                p.revision_id, p.passage_id, p.page_sha256, a, b)).encode()).hexdigest()
            if identity in parents:
                raise ValueError('duplicate semantic window identity')
            total += len(p.raw_page)
            if total > 10_000_000:
                raise SemanticCapacityExceeded('expanded scope exceeds hybrid budget')
            parents[identity] = (p.edition_id, p.revision_id, p.passage_id)
            windows.append(replace(p, passage_id=identity, start=a, end=b))
    check()
    # Lexical concepts can straddle a tokenizer cut. Rank the original source
    # spans, rather than changing the query's meaning to "inside one window".
    lexical = search(workspace, refs, query, limit=100, timeout=remaining(),
                     cancelled=stopped, ranking=ranking, **selection)
    parent_keys = [(p.workspace, p.edition_id, p.revision_id, p.passage_id) for p in refs]
    lexical_keys = [(workspace, hit['edition_id'], hit['revision_id'], hit['passage_id'])
                    for hit in lexical]
    lexical_by_parent = dict(zip(lexical_keys, lexical))
    window_by_key = {(p.workspace, p.edition_id, p.revision_id, p.passage_id): p for p in windows}
    window_keys = list(window_by_key)
    windows_by_parent = {key: [] for key in parent_keys}
    for p in windows:
        windows_by_parent[(workspace, *parents[p.passage_id])].append(p)

    # Reuse the hybrid adapter's authorization boundary. Only bounded source
    # slices reach the model, and its output may contain only those locator keys.
    fuse_scoped_rankings(workspace, window_keys, [], [], limit=limit)
    check()
    semantic = semantic_ranker(query, tuple((key, p.raw_page[p.start:p.end])
                                            for key, p in window_by_key.items()), **selection)
    check()
    fuse_scoped_rankings(workspace, window_keys, [], semantic, limit=limit)
    semantic_parents, best_semantic_window = [], {}
    for key in semantic:
        check()
        p = window_by_key[key]
        parent = (workspace, *parents[p.passage_id])
        if parent not in best_semantic_window:
            semantic_parents.append(parent)
            best_semantic_window[parent] = p
    # Corroboration must occur in the very window returned to the reader,
    # not elsewhere on its source page. Keep parent IDs for stable fusion
    # and tie-breaking, but use the exact model-admitted span for matching.
    # This never adds a page, changes the model threshold, or substitutes
    # a lexical excerpt for the original semantic window.
    from .question_terms import question_match
    from .thematic import _quote
    if (not lexical_keys and semantic_parents
            and question_match(query, _groups, _quote) is not None):
        admitted_spans = [replace(best_semantic_window[key], passage_id=key[3])
                          for key in parent_keys if key in best_semantic_window]
        corroborated = search(workspace, admitted_spans, query, limit=100,
                              timeout=remaining(), cancelled=stopped,
                              question_fallback=True, ranking=ranking, **selection)
        lexical_keys = [(workspace, h['edition_id'], h['revision_id'], h['passage_id'])
                        for h in corroborated if h.get('question_fallback')]
        check()
    # Deduplication precedes the result limit, so a long page with many relevant
    # windows cannot consume all slots before a second page is considered.
    ranked = (fuse_scoped_rankings(workspace, parent_keys, lexical_keys, semantic_parents,
                                   limit=limit, work_ids=dict(zip(parent_keys, (p.work_id for p in refs))),
                                   ranking=ranking)
              if semantic else [(key, lexical_by_parent[key]['score']) for key in lexical_keys[:limit]])
    result = []
    for parent, score in ranked:
        check()
        if parent in lexical_by_parent:
            # Prefer a readable bounded excerpt only when all lexical concepts
            # really occur there. Otherwise retain the complete original span.
            excerpts = search(workspace, windows_by_parent[parent], query, limit=1,
                               timeout=remaining(), cancelled=stopped, ranking=ranking, **selection)
            hit = dict(excerpts[0] if excerpts else lexical_by_parent[parent])
        else:
            p = best_semantic_window[parent]
            hit = dict(passage_id=p.passage_id, work_id=p.work_id,
                       edition_id=p.edition_id, revision_id=p.revision_id,
                       physical_index=p.physical_index, start=p.start, end=p.end,
                       page_sha256=p.page_sha256, raw_quote=p.raw_page[p.start:p.end],
                       matched_terms=())
            if p.physical_index is None:
                hit.update(locator_kind='logical_segment', segment_index=p.segment_index)
        hit.update(parent_passage_id=parent[3], score=score,
                   reason=('hybrid RRF rank; not semantic verification' if semantic
                           else lexical_by_parent[parent]['reason']))
        result.append(hit)
    check()
    return result
