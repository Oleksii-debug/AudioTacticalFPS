"""Complete literal search over actual large catalogs with retained originals.

The bulk fixture seals synthetic TXT sources without timing import supervision.
A separate case runs actual mixed-format batch workers in the same large scope.
No global semantic-ranking or model-quality claim is made by these contracts.
"""
from contextlib import closing
from hashlib import sha256
import sqlite3
from threading import Event
from types import SimpleNamespace

import pytest

from carr_library.application import LibraryApp
from carr_library.search import literal
from carr_library.search.federated import FederatedSearch
from tests.search.test_source_pagination import seed


@pytest.fixture
def large(tmp_path, request):
    count = getattr(request, 'param', 601)
    app = LibraryApp(tmp_path / 'large-library')
    workspace = app.create_workspace('Large selected library')
    collection = app.create_collection(workspace, 'Selected sources')
    texts = [f'largecomplete{i:04d} commonrailway. Київ Straße ž.' for i in range(count)]
    editions = seed(app, workspace, count, text=texts.__getitem__, collection=collection)
    with app.write(workspace) as db:
        db.execute('UPDATE catalog_edition SET edition=? WHERE workspace=?', ('Main', workspace))
    target = max(editions)
    marker = f'largecomplete{editions.index(target):04d}'
    other = app.create_workspace('Other isolated library')
    foreign = app.add_text(other, 'Foreign source', marker + ' commonrailway foreign.',
                           authors=('Other author',), language='en', edition='Other')
    assert foreign['state'] == 'complete'
    return SimpleNamespace(app=app, workspace=workspace, collection=collection,
                           editions=editions, count=count, texts=texts,
                           target=target, marker=marker, other=other)


@pytest.mark.parametrize('large', [501, 601], indirect=True)
@pytest.mark.parametrize('mode', ['phrase', 'word', 'terms', 'advanced'])
def test_complete_literal_finds_last_catalog_edition_with_exact_source(large, mode):
    s = large
    query = s.marker
    if mode == 'terms':
        query += ' commonrailway'
    elif mode == 'advanced':
        query += ' AND commonrailway'
    hit, = s.app.search(s.workspace, query, collection=s.collection, mode=mode)
    assert hit.edition_id == s.target and hit.workspace == s.workspace
    assert hit.verified and hit.quote == s.marker
    assert s.app.copy(s.workspace, hit.ref, hit.revision, 'quote') == s.marker
    assert s.marker in s.app.preview(s.workspace, hit.ref, hit.revision)


@pytest.mark.parametrize('large', [500], indirect=True)
def test_exactly_five_hundred_keeps_the_existing_id_route(large, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail('A small admitted scope must retain the existing search path.')
    monkeypatch.setattr(literal, 'search_catalog', unexpected)
    hit, = large.app.search(large.workspace, large.marker, collection=large.collection)
    assert hit.edition_id == large.target and hit.quote == large.marker


@pytest.mark.parametrize('filter_name', ['collection', 'title', 'author', 'language', 'edition'])
def test_catalog_filters_are_retained_beyond_five_hundred(large, filter_name):
    s = large
    excluded_collection = s.app.create_collection(s.workspace, 'Excluded sources')
    excluded = s.app.add_text(s.workspace, 'Excluded title',
        s.marker + ' excluded original.', authors=('Excluded author',),
        language='en', edition='Other', collections=(excluded_collection,))
    assert excluded['state'] == 'complete'
    filters = dict(collection=s.collection, title='Synthetic source',
                   author='Synthetic author', language='uk', edition='Main')
    hit, = s.app.search(s.workspace, s.marker, **{filter_name: filters[filter_name]})
    assert hit.edition_id == s.target and hit.quote == s.marker
    # The excluded source really matches; its absence is due to the chosen
    # catalog filter, not an accidentally nonmatching fixture.
    outside, = s.app.search(s.workspace, s.marker, edition_id=excluded['edition'])
    assert outside.edition_id == excluded['edition'] and outside.quote == s.marker


def test_global_literal_order_limit_and_exact_edition_remain_stable(large):
    s = large
    rows = s.app.search(s.workspace, 'commonrailway', collection=s.collection, limit=17)
    assert [row.edition_id for row in rows] == sorted(s.editions)[:17]
    assert all(row.verified and row.quote == 'commonrailway' for row in rows)
    hit, = s.app.search(s.workspace, s.marker, edition_id=s.target)
    assert hit.edition_id == s.target
    with pytest.raises(ValueError, match='unknown edition'):
        s.app.search(s.other, s.marker, edition_id=s.target)
    reopened = LibraryApp(s.app.root)
    again, = reopened.search(s.workspace, s.marker, collection=s.collection)
    assert again.edition_id == s.target and again.quote == s.marker


@pytest.mark.parametrize('mode', ['thematic', 'semantic'])
def test_ranked_complete_search_keeps_its_existing_scope_contract(large, mode):
    with pytest.raises(ValueError, match='at most 500 editions'):
        large.app.search(large.workspace, 'commonrailway', mode=mode)


@pytest.mark.parametrize('guard', ['MAX_PAGES', 'MAX_CHARS'])
def test_complete_literal_budget_covers_all_sources_before_limit(large, monkeypatch, guard):
    s = large
    previous, = s.app.search(s.workspace, s.marker, edition_id=s.target)
    before = dict(s.app._selections)
    assert literal.MAX_PAGES == 20_000 and literal.MAX_CHARS == 5_000_000
    boundary = s.count if guard == 'MAX_PAGES' else sum(map(len, s.texts))
    with monkeypatch.context() as change:
        change.setattr(literal, guard, boundary - 1)
        with pytest.raises(ValueError, match='scope exceeds literal search budget'):
            s.app.search(s.workspace, 'commonrailway', collection=s.collection, limit=1)
    assert s.app._selections == before
    assert s.app.copy(s.workspace, previous.ref, previous.revision, 'quote') == s.marker
    with monkeypatch.context() as change:
        change.setattr(literal, guard, boundary)
        hit, = s.app.search(s.workspace, 'commonrailway', collection=s.collection, limit=1)
        assert hit.edition_id == min(s.editions)


@pytest.mark.parametrize('failure', ['stop', 'callback-error'])
def test_late_scan_control_failure_keeps_previous_results_and_allows_retry(large, monkeypatch, failure):
    s = large
    previous, = s.app.search(s.workspace, s.marker, edition_id=s.target)
    before = dict(s.app._selections)
    original_fold = literal._fold
    stopped = Event()
    seen = []
    error = RuntimeError('original late catalog control failure')

    def fold(text):
        result = original_fold(text)
        if text.startswith('largecomplete') and ' commonrailway.' in text:
            seen.append(text)
            if len(seen) == 501:
                stopped.set()
        return result

    def cancelled():
        if stopped.is_set() and failure == 'callback-error':
            raise error
        return stopped.is_set()

    with monkeypatch.context() as change:
        change.setattr(literal, '_fold', fold)
        expected = TimeoutError if failure == 'stop' else RuntimeError
        with pytest.raises(expected) as caught:
            s.app.search(s.workspace, 'commonrailway', collection=s.collection,
                         limit=1, cancelled=cancelled)
        if failure == 'callback-error':
            assert caught.value is error
    assert len(seen) == 501
    assert s.app._selections == before
    assert s.app.copy(s.workspace, previous.ref, previous.revision, 'quote') == s.marker
    hit, = s.app.search(s.workspace, s.marker, collection=s.collection)
    assert hit.edition_id == s.target


def test_large_catalog_and_source_search_share_one_wal_snapshot(large, monkeypatch):
    s = large
    with closing(sqlite3.connect(s.app.database)) as writer:
        assert writer.execute('PRAGMA journal_mode=WAL').fetchone()[0] == 'wal'
    original = literal.search_catalog
    moved = False

    def remove_after_catalog(db, workspace, query, **options):
        nonlocal moved
        assert db.in_transaction
        if not moved:
            moved = True
            with s.app.catalog_transaction(s.workspace) as catalog:
                assert catalog.remove(s.collection, s.target)
        return original(db, workspace, query, **options)

    with monkeypatch.context() as change:
        change.setattr(literal, 'search_catalog', remove_after_catalog)
        hit, = s.app.search(s.workspace, s.marker, collection=s.collection)
    assert moved and hit.edition_id == s.target and hit.quote == s.marker
    assert s.app.search(s.workspace, s.marker, collection=s.collection) == ()
    with pytest.raises(ValueError, match='left the selected collection'):
        s.app.copy(s.workspace, hit.ref, hit.revision, 'quote')


def test_large_scope_still_reauthorizes_archived_and_foreign_collections(large):
    s = large
    foreign = s.app.create_collection(s.other, 'Foreign')
    with pytest.raises(ValueError):
        s.app.search(s.workspace, s.marker, collection=foreign)
    with s.app.catalog_transaction(s.workspace) as catalog:
        catalog.archive(s.collection)
    with pytest.raises(ValueError):
        s.app.search(s.workspace, s.marker, collection=s.collection)


def test_federated_complete_search_reuses_large_catalog_service(large):
    s = large
    session = FederatedSearch(s.app).search([s.workspace], s.marker,
        mode='phrase', result_mode=None, collections={s.workspace: s.collection})
    group, = session.groups
    hit, = group.hits
    assert group.workspace == s.workspace
    assert hit.result.edition_id == s.target and hit.result.quote == s.marker


@pytest.mark.parametrize('damage', ['digest', 'locator', 'asset'])
def test_catalog_route_validates_nonmatching_source_after_five_hundred(damage):
    # Deliberately unconstrained synthetic storage models damaged rows without
    # disabling any production storage guard or changing a retained original.
    with closing(sqlite3.connect(':memory:')) as db:
        db.execute('PRAGMA foreign_keys=ON')
        for sql in (
            'CREATE TABLE workspace(id)',
            'CREATE TABLE catalog_work(workspace,id,title)',
            'CREATE TABLE catalog_edition(workspace,id,work,asset,language,edition,volume)',
            'CREATE TABLE catalog_author(workspace,work,name)',
            'CREATE TABLE catalog_membership(workspace,edition,collection)',
            'CREATE TABLE active_page(id,workspace,edition,revision,asset,ordinal,physical,printed,verified,raw,digest)',
        ):
            db.execute(sql)
        db.execute('INSERT INTO workspace VALUES(?)', ('scope',))
        db.execute('INSERT INTO catalog_work VALUES(?,?,?)', ('scope', 'work', 'Large'))
        raw = 'Unrelated original'
        digest = sha256(raw.encode('utf-8')).hexdigest()
        for number in range(601):
            edition = f'e{number:04d}'
            db.execute('INSERT INTO catalog_edition VALUES(?,?,?,?,?,?,?)',
                       ('scope', edition, 'work', 'a' * 64, None, None, None))
            db.execute('INSERT INTO active_page VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                       (number + 1, 'scope', edition, 'revision', 'a' * 64, 1,
                        None, None, 0, raw, digest))
        assert literal.search_catalog(db, 'scope', 'absent query') == []
        if damage == 'digest':
            db.execute('UPDATE active_page SET digest=? WHERE id=601', ('0' * 64,))
        elif damage == 'locator':
            db.execute('UPDATE active_page SET physical=0 WHERE id=601')
        else:
            db.execute('UPDATE active_page SET asset=? WHERE id=601', ('b' * 64,))
        with pytest.raises(ValueError):
            literal.search_catalog(db, 'scope', 'absent query', limit=1)


def test_actual_mixed_imports_are_searchable_in_the_large_complete_scope(large, tmp_path, source_child_path):
    from pathlib import Path
    from tests.e2e.test_res10_mixed_corpus import make_corpus

    s = large
    folder = tmp_path / 'Mixed originals'
    folder.mkdir()
    originals = make_corpus(folder, per_format=1)
    before = {path.name: sha256(path.read_bytes()).hexdigest() for path in folder.iterdir()}
    batch = s.app.plan_import_batch(s.workspace, [folder], collections=(s.collection,))
    final = s.app.run_import_batch(s.workspace, batch['batch_id'])
    assert final['counts']['complete'] == 4 and final['counts']['duplicate'] == 1
    assert final['counts']['rejected'] + final['counts']['failed'] == 2
    reopened = LibraryApp(s.app.root)
    for row in final['rows']:
        if row['state'] != 'complete':
            continue
        marker, kind, digest = originals[Path(row['source']).name]
        hit, = reopened.search(s.workspace, marker, collection=s.collection)
        assert hit.edition_id == row['edition_id'] and hit.quote == marker
        assert hit.verified is (kind == 'txt')
        assert marker in reopened.preview(s.workspace, hit.ref, hit.revision)
        if kind == 'txt':
            assert reopened.copy(s.workspace, hit.ref, hit.revision, 'quote') == marker
        else:
            with pytest.raises(ValueError, match='unverified'):
                reopened.copy(s.workspace, hit.ref, hit.revision, 'quote')
        assert sha256(reopened.assets.resolve(digest).read_bytes()).hexdigest() == digest
    assert before == {path.name: sha256(path.read_bytes()).hexdigest() for path in folder.iterdir()}

