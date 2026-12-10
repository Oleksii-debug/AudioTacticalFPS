"""Offline thematic BM25 candidate. One scope per invocation; no network or models.

The extract_query_terms function below is from cairnsearch, MIT licensed,
commit eb5bf13605343e75e3aaf6ce0d8d2ecef8748d93, search/snippets.py.
The original license is retained at the end of this module.
"""
from dataclasses import dataclass
from hashlib import sha256
import re
import sqlite3
from time import monotonic
from unicodedata import category, normalize

from ..citations.anchors import Locator
from .ranking import validate_ranking


_MAX_SCOPE_CHARS = 10_000_000
_EMPTY_PAGE_SHA256 = sha256(b'').hexdigest()


def _source_id(value):
    if not isinstance(value, str) or not value.strip() or '\x00' in value:
        return False
    try:
        value.encode('utf-8', errors='strict')
    except UnicodeError:
        return False
    return True


def _validate_selected_edition(selected_edition_id, edition_ids=()):
    """An explicit stable identity narrows an already authorized source scope."""
    if selected_edition_id is None:
        return
    if not _source_id(selected_edition_id) or len(selected_edition_id) > 256:
        raise ValueError('Invalid selected edition identity.')
    if any(identity != selected_edition_id for identity in edition_ids):
        raise ValueError('Source scope differs from the selected edition.')


@dataclass(frozen=True)
class Passage:
    workspace: str
    work_id: str
    edition_id: str
    revision_id: str
    passage_id: str
    physical_index: int | None
    start: int
    end: int
    raw_page: str
    page_sha256: str
    segment_index: int | None = None


# Conservative transliterations, not inferred identities or translations.
ALIASES = (("Herzen", "Gertsen"), ("Ogarev", "Ogaryov"),
           ("Bakunin", "Bakounine"), ("Belinsky", "Belinski"))


def _groups(query):
    if (not isinstance(query, str) or len(query) > 500 or any(
            category(c) in ('Cc', 'Cs') and c not in '\t\n\r' for c in query)):
        raise ValueError("invalid thematic query")
    normalized = normalize("NFC", query)
    # The reused parser removes quoted phrases rather than replacing them
    # with a separator. Preserve the boundaries of adjacent unquoted
    # concepts before both the upstream parser and the colon-token adapter.
    # Otherwise railway"industrial history"archive becomes railwayarchive.
    # Consume paired empty quotes too; otherwise the next opening quote
    # can be mistaken for their closing quote and a real phrase is lost.
    normalized = re.sub(r'"([^"]*)"',
                        lambda m: ' "' + m.group(1) + '" ' if m.group(1).strip() else ' ',
                        normalized)
    terms = extract_query_terms(normalized)
    # The reused parser recognizes content:/filename: fields and drops every
    # other colon token. In this plain-language adapter a time (10:30), ratio
    # (1:2), or heading (railway:) is still a required search concept. Preserve
    # those tokens as quoted FTS text, excluding already extracted phrases.
    # Keep the upstream parser itself unchanged and retain its known prefixes.
    unquoted = re.sub(r'"([^"]+)"', '', normalized)
    terms.extend(word for word in unquoted.split()
                 if ':' in word and word.split(':', 1)[0].lower()
                 not in ('filename', 'content'))
    groups = []
    for term in terms:
        # The upstream splitter is not a security boundary. Every token is quoted
        # independently below, never interpreted as FTS5 operators or columns.
        phrase = term.strip()
        if not any(ch.isalnum() for ch in phrase):
            continue
        # Let native unicode61 tokenize the full term, including combining marks.
        # Only the ASCII alias lookup strips surrounding punctuation.
        alias_key = re.sub(r"^[\W_]+|[\W_]+$", "", phrase)
        variants = next((g for g in ALIASES if alias_key.casefold() in
                         {v.casefold() for v in g}), (phrase,))
        if variants not in groups:
            groups.append(variants)
    if len(groups) > 24:
        raise ValueError("too many query concepts")
    return groups


def _quote(value):
    return '"' + value.replace('"', '""') + '"'


def _diverse_ranked(ranked, identity, check=lambda: None):
    """Keep rank/score inside each tier: work, new edition, repeated edition."""
    first, deferred, second, rest = [], [], [], []
    works, editions = set(), set()
    for pair in ranked:
        check()
        work, edition = identity(pair)
        if work in works:
            deferred.append(pair)
        else:
            works.add(work)
            editions.add(edition)
            first.append(pair)
    for pair in deferred:
        check()
        _, edition = identity(pair)
        if edition in editions:
            rest.append(pair)
        else:
            editions.add(edition)
            second.append(pair)
    return first + second + rest


def search(workspace, passages, query, limit=20, *, timeout=5.0, cancelled=lambda: False,
           question_fallback=False, ranking='diverse', selected_edition_id=None):
    """Rank active, authorized source spans supplied by the caller.

    The caller must resolve active revisions and collection/topic memberships
    in storage before invoking this adapter. Mixed workspace input fails closed.
    Scores are scope-local; the temporary FTS5 table is discarded after use.
    Returns exact code-point spans, never transformed snippets or page labels.
    An explicitly enabled natural-question fallback uses the same admitted
    index only after the strict thematic query has no matches.
    Cancellation is cooperative; a blocking caller iterator or native operation
    may exceed the deadline, but a stopped search never returns partial results.
    """
    validate_ranking(ranking)
    _validate_selected_edition(selected_edition_id)
    if (not _source_id(workspace) or type(limit) is not int
            or not 1 <= limit <= 100 or type(timeout) not in (int, float)
            or not 0 < timeout <= 60 or not callable(cancelled)
            or type(question_fallback) is not bool):
        raise ValueError("explicit workspace and bounded search budget required")
    deadline = monotonic() + timeout
    latched = False
    callback_error = None

    def stopped():
        nonlocal latched, callback_error
        if callback_error is not None:
            raise callback_error
        try:
            latched = latched or bool(cancelled()) or monotonic() >= deadline
        except BaseException as exc:
            callback_error = exc
            raise
        return latched

    def progress():
        # SQLite translates callback exceptions into SQLITE_INTERRUPT.
        try:
            return int(stopped())
        except BaseException:
            return 1

    def check():
        if stopped():
            raise TimeoutError("thematic search cancelled or timed out")

    check()
    groups = _groups(query)
    check()
    if not groups:
        return []
    expressions = ["(" + " OR ".join(map(_quote, g)) + ")" for g in groups]
    match = " AND ".join(expressions)
    refs = []
    seen = set()
    size = 0
    db = sqlite3.connect(":memory:")
    primary = None
    try:
        db.set_progress_handler(progress, 1000)
        db.execute("""CREATE VIRTUAL TABLE scoped USING fts5(text,
            tokenize="unicode61 remove_diacritics 0 categories 'L* N* Co M*'")""")
        for p in passages:
            check()
            if type(p) is not Passage:
                raise ValueError("expected immutable Passage")
            if p.workspace != workspace:
                raise ValueError("foreign workspace passage")
            _validate_selected_edition(selected_edition_id, (p.edition_id,))
            if (not all(_source_id(value) for value in
                        (p.work_id, p.edition_id, p.revision_id, p.passage_id))
                    or not ((type(p.physical_index) is int and p.physical_index >= 1 and p.segment_index is None)
                            or (p.physical_index is None and type(p.segment_index) is int and p.segment_index >= 1))
                    or type(p.start) is not int or type(p.end) is not int
                    or not isinstance(p.raw_page, str)
                    or not 0 <= p.start < p.end <= len(p.raw_page)):
                raise ValueError("unverified passage anchor")
            size += len(p.raw_page)
            if len(refs) >= 20000 or size > _MAX_SCOPE_CHARS:
                raise ValueError("scope exceeds temporary ranking budget")
            identity = (p.edition_id, p.revision_id, p.passage_id)
            if identity in seen:
                raise ValueError("duplicate passage identity")
            seen.add(identity)
            refs.append(p)
        # Admit the complete immutable scope before hashing or indexing any
        # source. A late invalid entry must not incur earlier source work.
        for rowid, p in enumerate(refs, 1):
            check()
            if '\x00' in p.raw_page:
                raise ValueError("unverified passage anchor")
            digest = sha256(p.raw_page.encode('utf-8')).hexdigest()
            check()
            if digest != p.page_sha256:
                raise ValueError("unverified passage anchor")
            quote = normalize("NFC", p.raw_page[p.start:p.end])
            check()
            db.execute("INSERT INTO scoped(rowid,text) VALUES (?,?)", (rowid, quote))
        check()
        # Native SQLite BM25: lower is better. All concepts must occur in the
        # same contiguous span, with OR only for controlled spelling variants.
        rank_sql = "SELECT rowid,bm25(scoped) FROM scoped WHERE scoped MATCH ? ORDER BY 2,rowid"
        ranked = db.execute(rank_sql, (match,)).fetchall()
        check()
        reason = "lexical BM25 with controlled variants; not semantic verification"
        partial_match = False
        if not ranked and question_fallback:
            from .question_terms import QUESTION_FALLBACK_REASON, question_match
            alternative = question_match(query, _groups, _quote)
            if alternative is not None:
                groups, match = alternative
                check()
                ranked = db.execute(rank_sql, (match,)).fetchall()
                check()
                reason = QUESTION_FALLBACK_REASON
                partial_match = True
        # For partial discovery, BM25 alone can prefer a short passage that
        # repeats mandatory identifiers but omits the remaining concepts.
        # Count matched concept groups (not alias spellings) on the same
        # authorized index; preserve native BM25 as the within-coverage tie-break.
        coverage = {}
        if partial_match and len(ranked) > 1:
            coverage = dict.fromkeys((rowid for rowid, _ in ranked), 0)
            for group in groups:
                check()
                expression = "(" + " OR ".join(map(_quote, group)) + ")"
                for (rowid,) in db.execute("SELECT rowid FROM scoped WHERE scoped MATCH ?", (expression,)):
                    check()
                    if rowid in coverage:
                        coverage[rowid] += 1
        ranked.sort(key=lambda r: (-coverage.get(r[0], 0), r[1], refs[r[0]-1].edition_id,
                                   refs[r[0]-1].revision_id, refs[r[0]-1].passage_id))
        def identity(pair):
            p = refs[pair[0]-1]
            return p.work_id, p.edition_id

        if ranking == 'diverse':
            ranked = _diverse_ranked(ranked, identity, check)
        result = []
        for rowid, rank in ranked[:limit]:
            check()
            p = refs[rowid-1]
            matched = tuple(v for g in groups for v in g if db.execute(
                "SELECT 1 FROM scoped WHERE rowid=? AND scoped MATCH ?", (rowid, _quote(v))).fetchone())
            result.append({"passage_id": p.passage_id, "work_id": p.work_id,
                "edition_id": p.edition_id, "revision_id": p.revision_id,
                "physical_index": p.physical_index, "start": p.start, "end": p.end,
                "page_sha256": p.page_sha256, "raw_quote": p.raw_page[p.start:p.end],
                "score": -rank, "matched_terms": matched,
                "reason": reason})
            if partial_match:
                result[-1]["question_fallback"] = True
            if p.physical_index is None:
                result[-1].update(locator_kind="logical_segment", segment_index=p.segment_index)
        check()
        return result
    except BaseException as exc:
        primary = exc
        if isinstance(exc, sqlite3.OperationalError):
            if callback_error is not None and callback_error is not exc:
                primary = callback_error
                raise callback_error from exc
            if (callback_error is None and latched
                    and getattr(exc, 'sqlite_errorcode', None) == sqlite3.SQLITE_INTERRUPT):
                primary = TimeoutError("thematic search cancelled or timed out")
                raise primary from exc
        raise
    finally:
        _close_owned(db, primary, 'temporary index')


def _close_owned(resource, primary, label):
    # A secondary cleanup failure must not mask the first failure.
    try:
        resource.close()
    except BaseException:
        if primary is None:
            raise
        primary.add_note('Additional thematic search cleanup failure: ' + label)


def search_active(db, workspace, edition_to_work, query, *, limit=20,
                  timeout=5.0, cancelled=lambda: False, ranking='diverse',
                  selected_edition_id=None):
    """Candidate handoff for the PR21 active_page view and PR23 locator V2.

    The caller supplies a catalog-authorized edition-to-work mapping for this
    workspace/collection/topic; no implicit global scope. Use a dedicated trusted
    storage reader; its own native SQL timeout/interrupt remains caller-owned.
    This additive candidate does not change the legacy physical search response.
    Full contiguous pages/segments are ranked; no inferred printed page labels.
    """
    validate_ranking(ranking)
    if (not _source_id(workspace) or
            not isinstance(edition_to_work, dict) or len(edition_to_work) > 500 or
            any(not _source_id(v) for pair in edition_to_work.items() for v in pair) or
            type(limit) is not int or not 1 <= limit <= 100 or
            type(timeout) not in (int, float) or not 0 < timeout <= 60 or
            not callable(cancelled)):
        raise ValueError('invalid active thematic scope or budget')
    allowed = dict(edition_to_work)
    _validate_selected_edition(selected_edition_id, allowed)
    selection = {} if selected_edition_id is None else {'selected_edition_id': selected_edition_id}
    deadline = monotonic() + timeout
    latched = False

    def stopped():
        nonlocal latched
        latched = latched or cancelled() or monotonic() >= deadline
        return latched

    metadata = {}
    seen_page_ids = set()

    def passages():
        if not allowed:
            return
        placeholders = ','.join('?' for _ in allowed)
        # A corrupt oversized SQLite value must not be copied into Python just
        # to reject it. Four UTF-8 bytes per code point is the maximum; retain
        # the stricter character and aggregate budgets below and in search().
        sql = ('SELECT id,workspace,edition,revision,asset,ordinal,physical,printed,'
               "verified,CASE WHEN typeof(raw)='text' AND length(CAST(raw AS BLOB)) <= ? "
               'THEN raw END,digest FROM active_page WHERE workspace=? AND edition IN ('
               + placeholders + ') ORDER BY edition,ordinal,id')
        cursor = db.execute(sql, (_MAX_SCOPE_CHARS * 4, workspace, *allowed))
        primary = None
        closing = False
        try:
            for count, row in enumerate(cursor, 1):
                if count > 20000:
                    raise ValueError('scope exceeds temporary ranking budget')
                if stopped():
                    raise TimeoutError('active thematic search cancelled or timed out')
                page_id, ws, edition, revision, asset, ordinal, physical, printed, verified, raw, digest = row
                if (ws != workspace or edition not in allowed or not _source_id(revision)
                        or type(page_id) is not int or page_id < 1
                        or type(ordinal) is not int or ordinal < 1
                        or (physical is not None and (type(physical) is not int or physical < 1))
                        or not isinstance(asset, str) or not re.fullmatch('[0-9a-f]{64}', asset)
                        or type(verified) is not int or verified not in (0, 1)
                        or (physical is None and (printed is not None or verified))
                        or (verified and (not isinstance(printed, str) or not printed.strip()))
                        or not isinstance(raw, str) or '\x00' in raw
                        or len(raw) > _MAX_SCOPE_CHARS
                        or not isinstance(digest, str) or not re.fullmatch('[0-9a-f]{64}', digest)):
                    raise ValueError('invalid active source locator or digest')
                # Rehydrate the source identity; project only current authority.
                locator = Locator.from_persisted('logical_segment' if physical is None else 'physical_page',
                        ordinal if physical is None else physical, printed, bool(verified))
                if page_id in seen_page_ids:
                    raise ValueError('duplicate active page')
                seen_page_ids.add(page_id)
                if not raw:
                    # Empty pages have no Passage, so verify their fixed digest here.
                    if digest != _EMPTY_PAGE_SHA256:
                        raise ValueError('invalid active source locator or digest')
                    continue
                # Nonempty pages are hashed exactly once by search(), after it
                # admits the complete structural scope and checks cancellation.
                key = str(page_id)
                metadata[key] = (page_id, asset, printed if locator.has_verified_printed_label else None,
                                 locator.has_verified_printed_label)
                passage = Passage(ws, allowed[edition], edition, revision, key, physical,
                                  0, len(raw), raw, digest, ordinal if physical is None else None)
                try:
                    yield passage
                except GeneratorExit:
                    # The outer consumer owns its original failure; surface a
                    # cursor-close failure to its _close_owned boundary.
                    closing = True
                    raise
        except BaseException as exc:
            if not closing:
                primary = exc
            raise
        finally:
            _close_owned(cursor, primary, 'active source cursor')

    source = passages()
    primary = None
    try:
        hits = search(workspace, source, query, limit=limit, timeout=timeout, cancelled=stopped,
                      question_fallback=True, ranking=ranking, **selection)
    except BaseException as exc:
        primary = exc
        # Do not call the cancellation callback again after a source failure.
        if (isinstance(exc, sqlite3.OperationalError) and latched
                and getattr(exc, 'sqlite_errorcode', None) == sqlite3.SQLITE_INTERRUPT):
            primary = TimeoutError('active thematic search cancelled or timed out')
            raise primary from exc
        raise
    finally:
        _close_owned(source, primary, 'active page iterator')
    for hit in hits:
        page_id, asset, printed, verified = metadata[hit['passage_id']]
        hit.update(workspace_id=workspace, page_id=page_id, asset_sha256=asset,
                   locator_kind='logical_segment' if hit['physical_index'] is None else 'physical_page',
                   segment_index=hit.get('segment_index'), printed_label=printed,
                   printed_label_verified=verified, raw_text_sha256=hit['page_sha256'])
    if stopped():
        raise TimeoutError('active thematic search cancelled or timed out')
    return hits


def search_catalog(db, workspace, query, *, collection=None, limit=20,
                   timeout=5.0, cancelled=lambda: False, ranking='diverse'):
    """Candidate PR53/PR21 handoff on a caller-owned SQLite read snapshot.

    Catalog memberships authorize editions; the active revision must reference
    the same immutable asset. No transaction is opened, committed or rolled back
    here. Use a dedicated trusted reader; the caller owns its native SQL budget.
    """
    from carr_library.catalog.membership import Catalog

    validate_ranking(ranking)
    if (not db.in_transaction or not _source_id(workspace)
            or type(limit) is not int or not 1 <= limit <= 100
            or type(timeout) not in (int, float) or not 0 < timeout <= 60
            or not callable(cancelled)):
        raise ValueError('explicit read snapshot and bounded search budget required')
    deadline = monotonic() + timeout
    latched = False

    def stopped():
        nonlocal latched
        latched = latched or cancelled() or monotonic() >= deadline
        return latched

    def check():
        if stopped():
            raise TimeoutError('catalog thematic search cancelled or timed out')

    check()
    # One extra row detects an oversized scope; do not materialize the full catalog.
    rows = Catalog(db, workspace).editions(collection, limit=501)
    check()
    if len(rows) > 500:
        raise ValueError('catalog scope exceeds edition budget')
    allowed = {}
    assets = {}
    for edition, work, asset, *_ in rows:
        check()
        if (not _source_id(edition) or not _source_id(work) or edition in allowed
                or not isinstance(asset, str) or not re.fullmatch('[0-9a-f]{64}', asset)):
            raise ValueError('invalid catalog edition identity')
        allowed[edition] = work
        assets[edition] = asset
    if allowed:
        placeholders = ','.join('?' for _ in allowed)
        sql = ('SELECT a.edition,r.asset FROM active a JOIN revision r ON r.id=a.revision '
               'WHERE a.workspace=? AND a.edition IN (' + placeholders + ')')
        cursor = db.execute(sql, (workspace, *allowed))
        primary = None
        try:
            for edition, asset in cursor:
                check()
                if assets[edition] != asset:
                    raise ValueError('active revision asset differs from catalog edition')
        except BaseException as exc:
            primary = exc
            raise
        finally:
            _close_owned(cursor, primary, 'catalog source cursor')
    check()
    # Keep the entire operation within the original deadline and snapshot.
    remaining = min(timeout, deadline - monotonic())
    if remaining <= 0:
        raise TimeoutError('catalog thematic search cancelled or timed out')
    hits = search_active(db, workspace, allowed, query, limit=limit,
                         timeout=remaining, cancelled=stopped, ranking=ranking)
    for hit in hits:
        check()
        if assets.get(hit['edition_id']) != hit['asset_sha256']:
            raise ValueError('returned source asset differs from catalog edition')
    check()
    return hits


def extract_query_terms(query: str) -> list[str]:
    """Extract searchable terms from query string."""
    terms = []
    
    # Extract quoted phrases
    phrase_pattern = re.compile(r'"([^"]+)"')
    for match in phrase_pattern.finditer(query):
        terms.append(match.group(1))
    
    # Remove phrases from query
    remaining = phrase_pattern.sub("", query)
    
    # Extract words (skip operators and field prefixes)
    skip_words = {"and", "or", "not"}
    for word in remaining.split():
        word = word.strip()
        if not word:
            continue
        if word.lower() in skip_words:
            continue
        if ":" in word:
            # Check if it's a searchable field
            field, value = word.split(":", 1)
            if field.lower() in ("filename", "content"):
                terms.append(value)
            continue
        terms.append(word)
    
    return terms


# MIT License
#
# Copyright (c) 2026 Muhammad Waqas
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.


def fuse_scoped_rankings(workspace, authorized, lexical, semantic, *, limit=20, work_ids=None,
                         ranking='diverse'):
    """Fuse already-authorized locator keys; never construct or resolve quotes.

    Each key is (workspace, edition, revision, passage). The trusted caller
    must authorize active source spans in one storage snapshot before fusion
    and re-resolve selected keys from that same snapshot. A missing semantic
    backend is represented by an empty ranking, not synthetic vectors.
    Optional trusted work_ids diversify the entire fused ranking before the
    result cap: one per work, then one per unused edition, then repeats.
    Relevance ordering preserves the fused rank before the same result cap.
    """
    from ._vendor.rifflux.rrf import rrf_fuse

    validate_ranking(ranking)
    if (not _source_id(workspace) or len(workspace) > 256 or type(limit) is not int or not 1 <= limit <= 100):
        raise ValueError('explicit workspace and bounded fusion limit required')

    def validated(keys):
        if not isinstance(keys, (tuple, list)) or len(keys) > 20000:
            raise ValueError('bounded locator sequence required')
        seen = set()
        for key in keys:
            if (not isinstance(key, tuple) or len(key) != 4
                    or any(not _source_id(v) or len(v) > 256 for v in key) or key[0] != workspace):
                raise ValueError('invalid or foreign locator key')
            if key in seen:
                raise ValueError('duplicate locator key')
            seen.add(key)
        return seen

    allowed = validated(authorized)
    for candidate_ranking in (lexical, semantic):
        if not validated(candidate_ranking) <= allowed:
            raise ValueError('ranking contains unauthorized locator key')
    if work_ids is not None and (not isinstance(work_ids, dict) or set(work_ids) != allowed
            or any(not _source_id(work) or len(work) > 256 for work in work_ids.values())):
        raise ValueError('invalid trusted work identities')
    # Use opaque IDs for upstream RRF; stable tie-break is the full locator.
    keys = sorted(allowed)
    tokens = {key: str(i) for i, key in enumerate(keys)}
    scores = rrf_fuse({'lexical': [tokens[key] for key in lexical],
                       'semantic': [tokens[key] for key in semantic]})
    ranked = [(keys[int(token)], score) for token, score in scores.items()]
    ranked.sort(key=lambda pair: (-pair[1], pair[0]))
    if work_ids is None or ranking == 'relevance':
        return ranked[:limit]
    return _diverse_ranked(ranked, lambda pair: (work_ids[pair[0]], pair[0][1]))[:limit]


def search_hybrid(workspace, passages, query, *, semantic_ranker=None, limit=20,
                  timeout=5.0, cancelled=lambda: False, ranking='diverse',
                  selected_edition_id=None):
    """Candidate hybrid handoff over one caller-authorized active snapshot.

    The optional local ranker receives (query, ((locator_key, exact_text), ...))
    and returns only relevance-filtered locator keys, not text or citations.
    It must use an independently verified offline model; no model is loaded
    here. Absence of a ranker preserves the original lexical API. Scores in
    hybrid mode are RRF ranks, not probabilities of relevance. The bounded
    synchronous ranker must cooperate with the caller's runtime budget.
    An explicit selection is forwarded as a keyword to the ranker; unscoped
    calls retain the original two-argument backend protocol.
    """
    validate_ranking(ranking)
    _validate_selected_edition(selected_edition_id)
    selection = {} if selected_edition_id is None else {'selected_edition_id': selected_edition_id}
    if semantic_ranker is None:
        return search(workspace, passages, query, limit=limit, timeout=timeout,
                      cancelled=cancelled, ranking=ranking, **selection)
    if (not callable(semantic_ranker) or not _source_id(workspace)
            or type(limit) is not int or not 1 <= limit <= 100
            or type(timeout) not in (int, float) or not 0 < timeout <= 60
            or not callable(cancelled)):
        raise ValueError('invalid hybrid search scope or budget')
    deadline = monotonic() + timeout
    latched = False

    def stopped():
        nonlocal latched
        latched = latched or cancelled() or monotonic() >= deadline
        return latched

    def check():
        if stopped():
            raise TimeoutError('hybrid search cancelled or timed out')

    check()
    groups = _groups(query)
    check()
    if not groups:
        return []
    refs = []
    size = 0
    for p in passages:
        check()
        if type(p) is not Passage or not isinstance(p.raw_page, str):
            raise ValueError('expected immutable Passage')
        size += len(p.raw_page)
        if len(refs) >= 500 or size > 10_000_000:
            raise ValueError('scope exceeds semantic candidate budget')
        refs.append(p)
    check()
    if not refs:
        return []
    remaining = min(timeout, deadline - monotonic())
    if remaining <= 0:
        raise TimeoutError('hybrid search cancelled or timed out')
    # Native BM25 also verifies every source anchor before the model sees text.
    lexical = search(workspace, refs, query, limit=100, timeout=remaining,
                     cancelled=stopped, ranking=ranking, **selection)
    check()
    by_key = {(p.workspace, p.edition_id, p.revision_id, p.passage_id): p for p in refs}
    keys = list(by_key)
    # Reuse the fusion boundary's validation before invoking the backend.
    lex_keys = [(workspace, h['edition_id'], h['revision_id'], h['passage_id']) for h in lexical]
    fuse_scoped_rankings(workspace, keys, lex_keys, [], limit=limit)
    check()
    semantic = semantic_ranker(query, tuple((key, p.raw_page[p.start:p.end])
                                            for key, p in by_key.items()), **selection)
    check()
    fused = fuse_scoped_rankings(workspace, keys, lex_keys, semantic, limit=limit,
                                  work_ids={key: p.work_id for key, p in by_key.items()},
                                  ranking=ranking)
    check()
    if not semantic:
        return lexical[:limit]
    by_hit = dict(zip(lex_keys, lexical))
    results = []
    for key, score in fused:
        check()
        p = by_key[key]
        hit = dict(by_hit.get(key, {}))
        hit.update(passage_id=p.passage_id, work_id=p.work_id,
                   edition_id=p.edition_id, revision_id=p.revision_id,
                   physical_index=p.physical_index, start=p.start, end=p.end,
                   page_sha256=p.page_sha256, raw_quote=p.raw_page[p.start:p.end],
                   score=score, matched_terms=hit.get('matched_terms', ()),
                   reason='hybrid RRF rank; not semantic verification')
        if p.physical_index is None:
            hit.update(locator_kind='logical_segment', segment_index=p.segment_index)
        results.append(hit)
    check()
    return results
