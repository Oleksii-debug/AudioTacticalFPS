"""Approved assistant search uses the existing bounded source continuation.

The large catalog reuses real sealed SQLite records and retained TXT originals;
this is an assistant-route qualification, not a bulk import qualification.
"""
from threading import Event

import pytest

from carr_library.application import LibraryApp
from carr_library.assistant import AssistantService, Plan, Scope, Step
from carr_library.assistant.validation import validate_arguments
from tests.search.test_source_pagination import seed


def run_search(app, workspace, query='Railway', **arguments):
    service = AssistantService(app)
    plan = Plan(Scope(workspace), (Step('library.search', {'query': query, **arguments}),))
    identity = service.submit(service.review(plan))
    return service, identity, service.run(identity)


def test_assistant_reaches_all_501_editions_with_exact_scope_and_durable_pages(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Large selected library')
    other = app.create_workspace('Other private library')
    editions = set(seed(app, workspace, 501))
    seed(app, other, 2)
    cursor, seen, pages = None, set(), []
    for _ in range(10):
        current = LibraryApp(app.root)
        options = {'cursor': cursor} if cursor is not None else {}
        service, identity, report = run_search(current, workspace, **options)
        assert report.status == 'complete', report.message
        result, = report.results
        assert result['scope_editions'] == 501
        assert result['scanned_segments'] <= 500
        assert len(result['results']) <= 100
        assert 'source verification status' in result['notice']
        assert result['complete'] is (result['next_cursor'] is None)
        assert result['ordering'] == 'Source edition, segment and raw offset.'
        for row in result['results']:
            assert row['workspace'] == workspace and row['verified'] is True
            assert row['quote'] == 'Railway' and row['edition_id'] in editions
            assert row['edition_id'] not in seen
            seen.add(row['edition_id'])
        first = result['results'][0]
        assert current.copy(workspace, first['ref'], first['revision'], 'quote') == 'Railway'
        reopened = AssistantService(LibraryApp(app.root))
        assert reopened.get(identity).results == report.results
        assert reopened.resume(identity).results == report.results
        pages.append(result)
        cursor = result['next_cursor']
        if cursor is None:
            break
    assert cursor is None and seen == editions and len(pages) > 1
    assert all(not page['complete'] for page in pages[:-1])


def test_empty_first_page_remains_resumable_after_reopen(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Late match')
    seed(app, workspace, 1, text=lambda _: '\f'.join(['Unrelated source.'] * 500 + ['Railway evidence.']))
    _, _, report = run_search(app, workspace)
    assert report.status == 'complete', report.message
    first, = report.results
    assert first['results'] == []
    assert first['scanned_segments'] == 500
    assert first['complete'] is False and first['next_cursor']
    assert 'More sources remain' in first['notice']
    assert 'empty page' in first['notice']
    _, _, following = run_search(LibraryApp(app.root), workspace, cursor=first['next_cursor'])
    assert following.status == 'complete', following.message
    last, = following.results
    assert last['complete'] is True and last['next_cursor'] is None
    hit, = last['results']
    assert hit['quote'] == 'Railway' and hit['workspace'] == workspace


@pytest.mark.parametrize('change', ['workspace', 'query', 'mode', 'title', 'catalog'])
def test_continuation_rejects_changed_authority_or_source_scope(tmp_path, change):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Selected')
    other = app.create_workspace('Private')
    seed(app, workspace, 2)
    seed(app, other, 1)
    _, _, first = run_search(app, workspace, limit=1)
    assert first.status == 'complete', first.message
    cursor = first.results[0]['next_cursor']
    assert cursor
    options = dict(cursor=cursor, limit=1)
    target, query = workspace, 'Railway'
    if change == 'workspace':
        target = other
    elif change == 'query':
        query = 'Original'
    elif change == 'mode':
        options['mode'] = 'word'
    elif change == 'title':
        options['title'] = 'Different selection'
    else:
        seed(app, workspace, 1, text=lambda _: 'A newly added Railway source.')
    _, _, report = run_search(LibraryApp(app.root), target, query, **options)
    assert report.status == 'failed' and report.completed == 0
    assert report.results == ()


@pytest.mark.parametrize('command', ['cancel', 'external_pause'])
def test_search_cancellation_publishes_neither_page_nor_new_selections(tmp_path, monkeypatch, command):
    from carr_library.search import pagination
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Selected')
    seed(app, workspace, 3)
    preserved = app.search_page(workspace, 'Railway', limit=1)
    prior = dict(app._selections)
    stop = Event()
    service = AssistantService(app)
    plan = Plan(Scope(workspace), (Step('library.search', {'query': 'Railway'}),))
    identity = service.submit(service.review(plan))
    candidates = pagination.candidates

    def stop_after_scan(*args, **kwargs):
        value = candidates(*args, **kwargs)
        if command == 'cancel':
            service.cancel(identity)
        else:
            stop.set()
        return value

    monkeypatch.setattr(pagination, 'candidates', stop_after_scan)
    report = service.run(identity, cancelled=stop.is_set)
    assert report.status == ('cancelled' if command == 'cancel' else 'paused')
    assert report.completed == 0
    assert report.results == () and app._selections == prior
    row, = preserved.results
    assert app.copy(workspace, row.ref, row.revision, 'quote') == 'Railway'
    assert service.store.load(identity)['steps'][0]['result'] is None


def test_genuine_search_deadline_is_not_mislabeled_as_user_cancellation(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Selected')

    def expired(*args, **kwargs):
        raise TimeoutError('The source search deadline expired.')

    monkeypatch.setattr(app, 'search_page', expired)
    _, _, report = run_search(app, workspace)
    assert report.status == 'failed' and report.completed == 0
    assert report.message == 'The source search deadline expired.'


def test_historical_completed_search_result_is_retained_without_reexecution(tmp_path, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Selected')
    seed(app, workspace, 1)
    service, identity, report = run_search(app, workspace)
    assert report.status == 'complete', report.message
    record = service.store.load(identity)
    result = record['steps'][0]['result']
    for key in ('next_cursor', 'complete', 'scanned_segments', 'scope_editions', 'ordering'):
        result.pop(key)
    result['notice'] = ('Search excerpts retain source verification status; '
                        'assistant output does not approve quotations.')
    service.store.save(record)

    def forbidden(*args, **kwargs):
        pytest.fail('A completed historical search must not be executed again.')

    monkeypatch.setattr(app, 'search_page', forbidden)
    resumed = service.resume(identity)
    assert resumed.status == 'complete' and resumed.results == (result,)


@pytest.mark.parametrize(
    'cursor', [None, '', True, 17, {}, [], 'not a cursor', 'A' * 32769],
    ids=['none', 'empty', 'boolean', 'integer', 'mapping', 'sequence', 'malformed', 'oversized'],
)
def test_cursor_is_bounded_structural_metadata_before_approval(cursor):
    with pytest.raises((ValueError, TypeError)):
        validate_arguments(Step('library.search', {'query': 'Railway', 'cursor': cursor}))


@pytest.mark.parametrize('mode', ['thematic', 'semantic'])
def test_ranked_search_reports_local_window_order_without_global_claim(tmp_path, mode):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Selected')
    seed(app, workspace, 2)
    _, _, report = run_search(app, workspace, mode=mode, limit=1)
    assert report.status == 'complete', report.message
    result, = report.results
    assert result['next_cursor'] and not result['complete']
    assert result['ordering'] == (
        'Source windows in edition/segment order; relevance is local to each window.'
        ' Work diversity first.')
    assert len(result['results']) <= 1
