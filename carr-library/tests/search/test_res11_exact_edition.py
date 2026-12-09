"""Exact source selection through real imported catalogs and search services.

Identical bibliographic labels do not identify a source. These cases exercise
the public application paths, retained originals and portable continuations.
The semantic case here deliberately qualifies the documented lexical fallback;
actual MiniLM source selection is exercised in test_semantic_runtime.py.
"""
import pytest

from carr_library.application import LibraryApp
from carr_library.search.federated import FederatedSearch


@pytest.fixture
def sources(tmp_path):
    app = LibraryApp(tmp_path / 'exact-edition-library')
    workspace = app.create_workspace('Source comparison')
    foreign = app.create_workspace('Separate research')
    collection = app.create_collection(workspace, 'Selected sources')
    first = app.add_text(workspace, 'Shared title',
        'Railway evidence — first edition.\fRailway follow-up — first edition.',
        authors=('Shared author',), language='uk', edition='1924', collections=(collection,))
    second = app.add_text(workspace, 'Shared title',
        'Railway evidence — conflicting edition.\fRailway follow-up — conflicting edition.',
        authors=('Shared author',), language='uk', edition='1924')
    outside = app.add_text(foreign, 'Shared title', 'Railway in another library.', edition='1924')
    return app, workspace, foreign, collection, first, second, outside


def rows(app, workspace, query, *, paged, **options):
    if paged:
        return app.search_page(workspace, query, **options).results
    return app.search(workspace, query, **options)


@pytest.mark.parametrize('paged', [False, True], ids=['complete', 'paged'])
@pytest.mark.parametrize('mode', ['phrase', 'advanced', 'thematic', 'semantic'])
def test_stable_id_selects_exact_source_despite_identical_labels(sources, paged, mode):
    app, workspace, _, _, first, second, _ = sources
    unscoped = rows(app, workspace, 'Railway', paged=paged, mode=mode, edition='1924')
    assert {hit.edition_id for hit in unscoped} == {first['edition'], second['edition']}
    notices = []
    selected = rows(app, workspace, 'Railway', paged=paged, mode=mode,
        edition_id=first['edition'], edition='1924', result_mode='short', on_status=notices.append)
    assert len(selected) == 2
    assert {hit.edition_id for hit in selected} == {first['edition']}
    original = app.assets.resolve(first['asset']).read_bytes()
    for hit in selected:
        assert hit.verified and hit.revision == first['id']
        assert 'first edition' in hit.quote and 'conflicting' not in hit.quote
        assert app.copy(workspace, hit.ref, hit.revision, 'quote') == hit.quote
        assert hit.quote.encode('utf-8') in original
    assert app.assets.resolve(first['asset']).read_bytes() == original
    if mode == 'semantic':
        assert notices and all('keyword' in notice for notice in notices)


@pytest.mark.parametrize('paged', [False, True], ids=['complete', 'paged'])
def test_exact_id_intersects_existing_filters_without_broadening(sources, paged):
    app, workspace, _, collection, first, second, _ = sources
    options = dict(edition_id=first['edition'], collection=collection, title='Shared',
                   author='Shared author', language='uk', edition='1924')
    assert len(rows(app, workspace, 'Railway', paged=paged, **options)) == 2
    for key, value in (('edition', '1925'), ('author', 'Different author'),
                       ('language', 'sk'), ('edition_id', second['edition'])):
        assert rows(app, workspace, 'Railway', paged=paged, **dict(options, **{key: value})) == ()


@pytest.mark.parametrize('paged', [False, True], ids=['complete', 'paged'])
def test_invalid_or_foreign_id_preserves_previous_results(sources, paged):
    app, workspace, _, _, first, _, outside = sources
    old = rows(app, workspace, 'Railway', paged=paged, edition_id=first['edition'])
    before = dict(app._selections)
    for identity in (True, 1, 0, -1, '', ' ', 'missing-source', '\x00',
                     '\ud800', outside['edition']):
        with pytest.raises((ValueError, UnicodeError)):
            rows(app, workspace, 'Railway', paged=paged, edition_id=identity)
        assert app._selections == before
    assert app.copy(workspace, old[0].ref, old[0].revision, 'quote') == old[0].quote


def test_selected_source_continuation_reopens_and_cannot_switch_or_drop_scope(sources):
    app, workspace, _, _, first, second, _ = sources
    first_page = app.search_page(workspace, 'Railway', edition_id=first['edition'], limit=1)
    assert first_page.scope_editions == 1 and first_page.next_cursor
    reopened = LibraryApp(app.root)
    for identity in (second['edition'], None):
        with pytest.raises(ValueError, match='Start a new search'):
            reopened.search_page(workspace, 'Railway', edition_id=identity, limit=1,
                                 cursor=first_page.next_cursor)
        assert reopened._selections == {}
    continued = reopened.search_page(workspace, 'Railway', edition_id=first['edition'], limit=1,
                                     cursor=first_page.next_cursor)
    assert len(continued.results) == 1 and continued.scope_editions == 1
    assert continued.results[0].edition_id == first['edition']
    assert continued.results[0].page != first_page.results[0].page
    broad = app.search_page(workspace, 'Railway', limit=1)
    with pytest.raises(ValueError, match='Start a new search'):
        app.search_page(workspace, 'Railway', edition_id=first['edition'], limit=1,
                        cursor=broad.next_cursor)


def test_scope_tracks_id_after_metadata_edit_and_still_checks_original(sources):
    app, workspace, _, _, first, _, _ = sources
    app.update_metadata(workspace, first['edition'], title='Updated title', edition='Reissued',
                        authors=('Shared author',), language='uk')
    selected = app.search(workspace, 'Railway', edition_id=first['edition'])
    assert len(selected) == 2 and {hit.edition for hit in selected} == {'Reissued'}
    assert all(hit.edition_id == first['edition'] for hit in selected)
    before = dict(app._selections)
    with pytest.raises(TimeoutError):
        app.search_page(workspace, 'Railway', edition_id=first['edition'], cancelled=lambda: True)
    assert app._selections == before
    app.assets.resolve(first['asset']).write_bytes(b'Changed retained source.')
    with pytest.raises(ValueError):
        app.search(workspace, 'Railway', edition_id=first['edition'])
    assert app._selections == before


@pytest.mark.parametrize('paged', [False, True], ids=['complete', 'paged'])
def test_selected_library_service_keeps_exact_id_and_refuses_ambiguous_workspace(sources, paged):
    app, workspace, foreign, _, first, _, _ = sources
    service = FederatedSearch(app)
    search = service.search_page if paged else service.search
    response = search([workspace], 'Railway', edition_id=first['edition'])
    session = response.session if paged else response
    assert len(session.hits) == 2
    assert dict(session.filters)['edition_id'] == first['edition']
    assert {hit.result.edition_id for hit in session.hits} == {first['edition']}
    with pytest.raises(ValueError, match='one selected library'):
        search([workspace, foreign], 'Railway', edition_id=first['edition'])
    assert service.current is session
    assert service.copy(session.hits[0], 'quote') == session.hits[0].result.quote


def test_federated_continuation_cannot_change_exact_edition(sources):
    app, workspace, _, _, first, second, _ = sources
    service = FederatedSearch(app)
    page = service.search_page([workspace], 'Railway', edition_id=first['edition'], limit_per_library=1)
    assert page.next_cursor
    with pytest.raises(ValueError, match='start a new search'):
        service.search_page([workspace], 'Railway', edition_id=second['edition'],
                            cursor=page.next_cursor, limit_per_library=1)
    assert service.current is page.session
    next_page = service.search_page([workspace], 'Railway', edition_id=first['edition'],
                                    cursor=page.next_cursor, limit_per_library=1)
    assert next_page.session.hits[0].result.edition_id == first['edition']


@pytest.mark.parametrize('word,language', [('railway', 'en'), ('залізниця', 'uk'),
                                          ('železnica', 'sk')])
@pytest.mark.parametrize('mode', ['thematic', 'semantic'])
@pytest.mark.parametrize('selected_only', [False, True])
def test_app_diversity_keeps_exact_saved_evidence(tmp_path, word, language, mode, selected_only):
    """Use real catalog work/edition relationships, not one work per gold document."""
    app = LibraryApp(tmp_path / 'diversity-library')
    workspace = app.create_workspace('Source comparison')
    foreign = app.create_workspace('Separate research')
    collection = app.create_collection(workspace, 'Selected editions')
    # All four segments have the same term frequency and token length.
    # Edition IDs therefore determine the BM25 tie before work/edition tiers.
    records = [
        ('work-a', 'edition-a', 'Shared work', 'First',
         f'{word} alpha.\f{word} beta.', (collection,)),
        ('work-a', 'edition-b', 'Shared work', 'Second',
         f'{word} gamma.', (collection,)),
        ('work-b', 'edition-c', 'Different work', 'First',
         f'{word} delta.', ()),
    ]
    sources = {}
    for work, edition_id, title, edition, raw, collections in records:
        imported = app.add_text(workspace, title, raw, work_id=work,
                                edition_id=edition_id, edition=edition,
                                language=language, collections=collections)
        assert imported['edition'] == edition_id
        sources[edition_id] = (imported, raw)
    app.add_text(foreign, 'Foreign work', f'{word} epsilon.', language=language)

    options = dict(mode=mode, collection=collection if selected_only else None)
    expected = ['edition-a', 'edition-b', 'edition-a'] if selected_only else [
        'edition-a', 'edition-c', 'edition-b', 'edition-a']
    notices = []
    hits = app.search(workspace, word, limit=len(expected), on_status=notices.append, **options)
    assert [h.edition_id for h in hits] == expected
    assert bool(notices) == (mode == 'semantic')
    assert all('keyword' in n for n in notices)
    for cap in range(1, len(expected) + 1):
        limited = app.search(workspace, word, limit=cap, **options)
        assert [(h.edition_id, h.revision, h.page, h.quote) for h in limited] == [
            (h.edition_id, h.revision, h.page, h.quote) for h in hits[:cap]]
    for hit in hits:
        imported, raw = sources[hit.edition_id]
        assert hit.workspace == workspace and hit.verified
        assert hit.revision == imported['id']
        assert any(hit.quote in segment for segment in raw.split('\f'))
        assert '(unpaginated)' in hit.page
        assert app.copy(workspace, hit.ref, hit.revision, 'quote') == hit.quote
        assert app.assets.resolve(imported['asset']).read_bytes() == raw.encode('utf-8')

    # The diversity reorder must not substitute a different revision or edition
    # when the second hit is saved, reopened and exported.
    hit = hits[1]
    topic = app.create_topic(workspace, 'Edition comparison')
    note = 'Independent synthetic research note'
    identity = app.save_hit(workspace, topic, hit.ref, hit.revision, note)
    before, = app.evidence(workspace, topic)
    assert before.evidence_id == identity and before.anchor.quote == hit.quote
    reopened = LibraryApp(app.root)
    assert reopened.evidence(workspace, topic) == (before,)
    exported = reopened.export_topic(workspace, topic, format='text')
    assert note in exported
    import json
    quotes = [json.loads(line.removeprefix('Exact quotation: '))
              for line in exported.splitlines() if line.startswith('Exact quotation: ')]
    assert quotes == [hit.quote]
    for imported, raw in sources.values():
        assert reopened.assets.resolve(imported['asset']).read_bytes() == raw.encode('utf-8')
