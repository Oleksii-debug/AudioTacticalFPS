"""Opt-in continuation qualification after real imports of 504 mixed sources.

This exercises the existing bounded search API used by the desktop and CLI.
It does not replace the 5,000-file publication/crash qualification or claim
global ranking, reviewed non-text quotations, native UI or NVDA acceptance.
All source material is generated synthetic text; the actual extraction workers,
catalog publication, retained bytes and quotation resolver remain unmodified.
"""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import statistics
import time

import pytest

from carr_library.application import LibraryApp
from scripts.qualification.res10.test_process_death_corpus import digest, generate


PER_FORMAT = 126
BATCH_SIZE = 64
PAGE_BUDGET = 37
QUERY = 'rescrash'


def report(name, payload):
    output = os.environ.get('RES11_MIXED_SEARCH_REPORT')
    if output:
        root = Path(output)
        root.mkdir(parents=True, exist_ok=True)
        target = root / (name + '.json')
        temporary = target.with_suffix('.tmp')
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(target)


def result_identity(row):
    return row.workspace, row.edition_id, row.revision, row.page, row.quote


def pages(app, workspace, query, *, reopen=False, **options):
    token = None
    observed = set()
    for _ in range(2048):
        if reopen:
            app = LibraryApp(app.root)
        started = time.monotonic()
        page = app.search_page(workspace, query, cursor=token, **options)
        elapsed = time.monotonic() - started
        assert page.complete == (page.next_cursor is None)
        assert page.scanned_segments <= options.get('page_budget', 500)
        yield app, page, elapsed
        if page.complete:
            return
        assert page.next_cursor not in observed, 'Continuation must make finite forward progress.'
        observed.add(page.next_cursor)
        token = page.next_cursor
    raise AssertionError('The finite mixed corpus did not reach its last source.')


@pytest.fixture(scope='module')
def corpus(tmp_path_factory):
    started = time.monotonic()
    root = tmp_path_factory.mktemp('mixed-search')
    source = root / 'Матеріали-č'
    authority, originals = generate(source, PER_FORMAT, common_marker=QUERY)
    paths = sorted(path for path in source.rglob('*')
                   if path.is_file() and path.parent.name.startswith('Джерела-'))
    assert len(paths) == len(authority) == 504
    app = LibraryApp(root / 'Бібліотеки-ľ')
    workspace = app.create_workspace('Основна бібліотека')
    foreign = app.create_workspace('Independent library')
    collection = app.create_collection(workspace, 'Selected mixed editions')
    empty_collection = app.create_collection(workspace, 'Unselected empty collection')
    foreign_collection = app.create_collection(foreign, 'Same source bytes, separate authority')
    publications = {}
    import_times = []

    def publish(scope, selected, collections):
        records = []
        for offset in range(0, len(selected), BATCH_SIZE):
            chosen = selected[offset:offset + BATCH_SIZE]
            begin = time.monotonic()
            plan = app.plan_import_batch(scope, chosen, collections=collections)
            assert plan['counts']['queued'] == len(chosen)
            done = app.run_import_batch(scope, plan['batch_id'])
            assert done['counts']['complete'] == len(chosen), done['counts']
            assert all(done['counts'][key] == 0 for key in
                       ('queued', 'running', 'failed', 'quarantined', 'rejected', 'duplicate'))
            for row in done['rows']:
                assert row['state'] == row['result']['state'] == 'complete'
                assert row['result']['isolated'] is True
                assert row['result']['id']
                assert row['manifest']['sha256'] in authority
            records.extend(done['rows'])
            import_times.append(time.monotonic() - begin)
            print(json.dumps({'phase': 'publication', 'complete': len(records),
                              'planned': len(selected), 'seconds': round(import_times[-1], 3)}),
                  flush=True)
        return records

    for row in publish(workspace, paths, (collection,)):
        kind, marker = authority[row['manifest']['sha256']]
        publications[row['edition_id']] = dict(kind=kind, marker=marker,
            revision=row['result']['id'], asset=row['manifest']['sha256'])
    assert len(publications) == 504
    assert Counter(row['kind'] for row in publications.values()) == dict.fromkeys(
        ('txt', 'pdf', 'docx', 'epub'), PER_FORMAT)
    other_paths = [next(p for p in paths if p.suffix == '.' + kind)
                   for kind in ('txt', 'pdf', 'docx', 'epub')]
    foreign_rows = publish(foreign, other_paths, (foreign_collection,))
    foreign_editions = {row['edition_id'] for row in foreign_rows}
    assert len(foreign_editions) == 4 and foreign_editions.isdisjoint(publications)
    assert {row['result']['id'] for row in foreign_rows}.isdisjoint(
        record['revision'] for record in publications.values())
    with app.read(workspace) as db:
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert db.execute('PRAGMA foreign_key_check').fetchall() == []
        for scope, count in ((workspace, 504), (foreign, 4)):
            assert db.execute('SELECT count(*) FROM catalog_edition WHERE workspace=?',
                              (scope,)).fetchone()[0] == count
            assert db.execute('SELECT count(*) FROM active WHERE workspace=?',
                              (scope,)).fetchone()[0] == count
            assert db.execute('SELECT count(*) FROM import_publication p JOIN revision r '
                              'ON r.id=p.revision WHERE r.workspace=?', (scope,)).fetchone()[0] == count
    assert {str(p.relative_to(source)): digest(p) for p in source.rglob('*') if p.is_file()} == originals
    report('publication', dict(status='PASS', sources=504, foreign_sources=4,
        formats=dict(Counter(row['kind'] for row in publications.values())),
        batch_size=BATCH_SIZE, elapsed_seconds=time.monotonic() - started,
        imports='actual isolated extraction workers and durable public batch API',
        originals_unchanged=True, separate_edition_revision_authority=True,
        batch_seconds=import_times, scope='synthetic source service; no UI or NVDA'))
    yield dict(app=app, workspace=workspace, collection=collection, foreign=foreign,
               foreign_collection=foreign_collection, foreign_editions=foreign_editions,
               publications=publications, empty_collection=empty_collection,
               source=source, originals=originals)
    assert {str(p.relative_to(source)): digest(p) for p in source.rglob('*') if p.is_file()} == originals


def test_every_mixed_publication_is_reachable_with_exact_source_authority(corpus):
    app, scope = corpus['app'], corpus['workspace']
    observed, durations, scanned = {}, [], []
    for current, page, elapsed in pages(app, scope, QUERY, collection=corpus['collection'],
                                      limit=31, page_budget=PAGE_BUDGET):
        assert page.scope_editions == 504
        assert page.ordering == 'Source edition, segment and raw offset.'
        assert len(page.results) <= 31
        durations.append(elapsed)
        scanned.append(page.scanned_segments)
        for hit in page.results:
            assert hit.edition_id not in observed
            expected = corpus['publications'][hit.edition_id]
            assert hit.workspace == scope and hit.revision == expected['revision']
            assert hit.quote == QUERY and bool(hit.verified) == (expected['kind'] == 'txt')
            assert expected['marker'] in current.preview(scope, hit.ref, hit.revision)
            assert digest(current.assets.resolve(expected['asset'])) == expected['asset']
            with current.read(scope) as db:
                raw, checksum = db.execute('SELECT raw,digest FROM page WHERE revision=? '
                    'AND instr(raw,?)>0', (hit.revision, expected['marker'])).fetchone()
                assert sha256(raw.encode('utf-8')).hexdigest() == checksum
                assert expected['marker'] in raw
            if expected['kind'] == 'txt':
                assert current.copy(scope, hit.ref, hit.revision, 'quote') == QUERY
            else:
                with pytest.raises(ValueError, match='unverified'):
                    current.copy(scope, hit.ref, hit.revision, 'quote')
            observed[hit.edition_id] = hit.revision
    assert set(observed) == set(corpus['publications'])
    assert len(observed) == 504 and len(durations) > 10
    report('complete-pages', dict(status='PASS', exact_editions=len(observed), pages=len(durations),
        max_scanned_segments=max(scanned), page_budget=PAGE_BUDGET,
        seconds=durations, median_seconds=statistics.median(durations),
        max_seconds=max(durations), copy_policy='TXT verified; PDF/DOCX/EPUB remain unverified'))


def test_empty_windows_reach_last_exact_source_after_reopen(corpus):
    app, scope = corpus['app'], corpus['workspace']
    edition = max(corpus['publications'])
    expected = corpus['publications'][edition]
    seen, window_count, empty = [], 0, 0
    for current, page, _ in pages(app, scope, expected['marker'], reopen=True,
                                  collection=corpus['collection'], limit=7, page_budget=PAGE_BUDGET):
        window_count += 1
        assert page.scope_editions == 504
        if window_count == 1:
            assert page.results == () and page.next_cursor is not None
        if not page.results and not page.complete:
            empty += 1
        for hit in page.results:
            assert (hit.edition_id, hit.revision, hit.quote) == (
                edition, expected['revision'], expected['marker'])
            assert expected['marker'] in current.preview(scope, hit.ref, hit.revision)
            seen.append(result_identity(hit))
    assert len(seen) == 1 and empty > 10
    report('sparse-reopen', dict(status='PASS', empty_continuable_pages=empty,
        pages=window_count, matches=1, app_reopened_for_each_page=True))


def test_cancellation_keeps_previous_selection_and_retryable_cursor(corpus):
    app = LibraryApp(corpus['app'].root)
    scope = corpus['workspace']
    options = dict(collection=corpus['collection'], limit=3, page_budget=PAGE_BUDGET)
    first = app.search_page(scope, QUERY, **options)
    assert first.results and first.next_cursor
    before = dict(app._selections)
    checks = 0

    def cancelled():
        nonlocal checks
        checks += 1
        return checks >= 100

    with pytest.raises(TimeoutError, match='cancelled'):
        app.search_page(scope, QUERY, cursor=first.next_cursor, cancelled=cancelled, **options)
    assert checks >= 100 and app._selections == before
    hit = first.results[0]
    assert corpus['publications'][hit.edition_id]['marker'] in app.preview(scope, hit.ref, hit.revision)
    resumed = app.search_page(scope, QUERY, cursor=first.next_cursor, **options)
    repeated = app.search_page(scope, QUERY, cursor=first.next_cursor, **options)
    assert resumed.results
    assert [result_identity(row) for row in resumed.results] == [result_identity(row) for row in repeated.results]
    assert resumed.next_cursor == repeated.next_cursor
    assert {row.edition_id for row in first.results}.isdisjoint(row.edition_id for row in resumed.results)
    report('cancellation', dict(status='PASS', cancellation_checks=checks,
        previous_selections_preserved=True, same_cursor_retry=True, duplicate_results=False))


def test_foreign_library_and_changed_collection_cannot_rebind_cursor(corpus):
    app = LibraryApp(corpus['app'].root)
    scope, foreign = corpus['workspace'], corpus['foreign']
    first = app.search_page(scope, QUERY, collection=corpus['collection'], limit=3)
    assert first.next_cursor
    before = dict(app._selections)
    with pytest.raises(ValueError, match='Start a new search'):
        app.search_page(foreign, QUERY, cursor=first.next_cursor,
                        collection=corpus['foreign_collection'], limit=3)
    with pytest.raises(ValueError, match='Start a new search'):
        app.search_page(scope, QUERY, cursor=first.next_cursor,
                        collection=corpus['empty_collection'], limit=3)
    assert app._selections == before
    hit = first.results[0]
    with pytest.raises(ValueError):
        app.preview(foreign, hit.ref, hit.revision)
    foreign_page = app.search_page(foreign, QUERY, collection=corpus['foreign_collection'])
    assert foreign_page.complete and foreign_page.scope_editions == 4
    assert {row.edition_id for row in foreign_page.results} == corpus['foreign_editions']
    assert all(row.workspace == foreign for row in foreign_page.results)
    empty = app.search_page(scope, QUERY, collection=corpus['empty_collection'])
    assert empty.complete and empty.scope_editions == 0 and not empty.results
    report('isolation', dict(status='PASS', foreign_results=4, foreign_scope_rejected=True,
        changed_collection_rejected=True, empty_collection_complete=True))


def test_complete_literal_and_remaining_guards_preserve_exact_source(corpus):
    from carr_library.search import literal

    app, scope = corpus['app'], corpus['workspace']
    edition = max(corpus['publications'])
    expected = corpus['publications'][edition]
    hit, = app.search(scope, expected['marker'], collection=corpus['collection'])
    assert (hit.workspace, hit.edition_id, hit.revision, hit.quote) == (
        scope, edition, expected['revision'], expected['marker'])
    assert expected['marker'] in app.preview(scope, hit.ref, hit.revision)
    before = dict(app._selections)
    for mode in ('thematic', 'semantic'):
        with pytest.raises(ValueError, match='Narrow the search to at most 500 editions'):
            app.search(scope, QUERY, collection=corpus['collection'], mode=mode)
    with app.read(scope) as db:
        with pytest.raises(ValueError, match='invalid edition filter'):
            literal.search(db, scope, QUERY, edition_ids=tuple(sorted(corpus['publications'])))
    assert app._selections == before
    exact, = app.search(scope, expected['marker'], collection=corpus['collection'], edition_id=edition)
    assert (exact.workspace, exact.edition_id, exact.revision, exact.quote) == (
        scope, edition, expected['revision'], expected['marker'])
    # Keep the existing receipt filename used by the five-scenario CI wrapper.
    report('legacy-boundary', dict(status='PASS', complete_literal_last_source='PASS',
        ranked_modes_guarded=['thematic', 'semantic'], explicit_edition_ids_guarded=True,
        bounded_exact_edition='PASS', large_library_routes=['complete literal search',
                                                          'search_page continuation']))
