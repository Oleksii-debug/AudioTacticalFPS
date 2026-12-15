"""EPUB navigation and the general reading desk share exact source locations."""
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
import runpy

import pytest

from carr_library.application import LibraryApp
from carr_library.citations.anchors import Locator
from carr_library.library_backup import create_backup, restore_backup
from carr_library.reader.ebook_contents import open_ebook, read_chapter
from carr_library.reader.reading_desk import ReadingDesk
from carr_library.reader.reading_state import ReadingState


# Reuse the synthetic archive without depending on pytest adding this folder
# to sys.path; installed-package CI collects tests with importlib mode.
synthetic_epub = runpy.run_path(
    str(Path(__file__).with_name('test_epub_library.py')))['synthetic_epub']


def test_epub_desk_bookmark_resume_round_trip_keeps_logical_source_unverified(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('EPUB reading and research')
    topic = app.create_topic(workspace, 'Research evidence')
    source = tmp_path / 'academic.epub'
    original = synthetic_epub()
    source.write_bytes(original)
    imported = app.import_file(workspace, source, title='Academic EPUB',
                               authors=('Catalog author',))
    assert imported['state'] == 'complete', imported
    assert imported['isolated'] is True and imported['verified'] is False
    edition, revision = imported['edition'], imported['id']

    contents = open_ebook(app, workspace, edition, authorized_topic=topic)
    first_link = next(item for item in contents['toc'] if item.get('ordinal') is not None)
    # The empty cover occupies segment 1. A source page-list hint says "7",
    # but neither that hint nor ZIP/manifest ordering may retarget the chapter.
    assert first_link['ordinal'] == 2
    assert contents['page_hints'][0]['title'] == '7'
    chapter = read_chapter(app, workspace, edition, revision, first_link['ordinal'],
                           authorized_topic=topic)
    desk = ReadingDesk(app, workspace, edition, topic=topic, revision=revision)
    page = desk.page(first_link['ordinal'])
    assert page.raw_text == chapter['raw_text']
    assert 'Залізнична історія — Straße.' in page.raw_text
    assert page.locator == Locator('logical_segment', 2)
    assert page.ordinal == 2 and page.total == 4
    assert page.verified is False and 'unverified' in page.status
    assert page.location.text_sha256 == sha256(page.raw_text.encode('utf-8')).hexdigest()
    assert page.location.asset_sha256 == sha256(original).hexdigest()
    assert app._selections == {}

    # A source backup made before personal reading-state changes provides a
    # real, fresh destination for the explicit reading-state export/import.
    backup = tmp_path / 'source-backup'
    manifest = create_backup(app, backup)
    state = ReadingState(app.root)
    state.remember(page.location)
    bookmark = state.add_bookmark(page.location, 'Повернутися до першого розділу')
    exported = state.export_state(workspace)
    document = json.loads(exported)
    expected_location = asdict(page.location)
    assert document['positions'][0]['location'] == expected_location
    assert document['bookmarks'][0]['location'] == expected_location

    source.unlink()
    restored = LibraryApp(restore_backup(backup, tmp_path / 'restored', manifest))
    restored_desk = ReadingDesk(restored, workspace, edition, topic=topic, revision=revision)
    restored_state = ReadingState(restored.root)
    assert restored_state.resume(workspace, edition) is None
    assert restored_state.bookmarks(workspace, edition) == ()
    assert restored_state.import_state(workspace, exported, restored_desk.validate) == 2
    assert restored_state.import_state(workspace, exported, restored_desk.validate) == 0

    reopened_state = ReadingState(restored.root)
    resumed = restored_desk.validate(reopened_state.resume(workspace, edition))
    saved, = reopened_state.bookmarks(workspace, edition)
    bookmarked = restored_desk.validate(saved.location)
    assert saved == bookmark
    assert resumed == bookmarked == page
    assert reopened_state.export_state(workspace) == exported
    assert read_chapter(restored, workspace, edition, revision, 2)['raw_text'] == resumed.raw_text
    assert restored._selections == {}

    # Reading, bookmarking and portable state do not confer quotation approval.
    hit, = restored.search(workspace, 'Залізнична історія')
    assert hit.verified is False and hit.revision == revision
    with pytest.raises(ValueError, match='unverified extraction'):
        restored.copy(workspace, hit.ref, hit.revision, 'quote')
    with pytest.raises(ValueError, match='unverified extraction'):
        restored.save_hit(workspace, topic, hit.ref, hit.revision)
    assert restored.evidence(workspace, topic) == ()
    with restored.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM source_page_review').fetchone()[0] == 0


_FOCUS_CASES = ('catalog', 'other-tab', 'fallback', 'query-switch-return', 'query-switch-error',
         'focus-switch-error', 'focus-busy-error', 'both-focus-errors', 'status-error', 'primary-reader-error')

def _exercise_epub_focus(app, workspace, topic, other, edition, revision, ordinal, scenario):
    from types import SimpleNamespace
    from threading import Event
    from carr_library.ui.ebook_actions import EbookActions
    from carr_library.reader.ebook_contents import read_chapter
    calls, jobs, reports = [], [], []
    primary = RuntimeError('Primary book focus failed.')
    secondary = RuntimeError('Secondary status focus failed.')
    modal_error = ValueError('Primary reader failed.')
    row = SimpleNamespace(edition_id=edition, title='Retained book')
    fault = [scenario]
    original_scope = (workspace, topic)

    def select_page():
        if fault[0] in ('query-switch-return', 'query-switch-error'):
            frame.active = (other, None)
            if fault[0] == 'query-switch-error':
                raise primary
        return 0 if fault[0] in ('other-tab', 'status-error') else 1

    def books_focus():
        calls.append('books')
        if fault[0] == 'focus-switch-error':
            frame.active = (other, None)
            raise primary
        if fault[0] == 'focus-busy-error':
            frame.busy = True
            raise primary
        if fault[0] in ('fallback', 'both-focus-errors', 'primary-reader-error'):
            raise primary

    def status_focus():
        calls.append('status')
        if fault[0] in ('both-focus-errors', 'status-error', 'primary-reader-error'):
            raise secondary

    panel = SimpleNamespace(workspace=workspace, ready=True, rows={edition: row},
                            _selection=lambda: (None, None, edition),
                            books=SimpleNamespace(SetFocus=books_focus))
    notebook = SimpleNamespace(GetPage=lambda index: panel, GetSelection=select_page)
    frame = SimpleNamespace(library=app, active=original_scope, book=notebook,
                            working=False, busy=False, _closing=False,
                            report=reports.append, status=SimpleNamespace(SetFocus=status_focus),
                            cancel_event=Event(), run_job=lambda *args: jobs.append(args))
    old_chapter = read_chapter(app, workspace, edition, revision, ordinal, authorized_topic=topic)
    read_results = []

    def reader(parent, load_contents, load_chapter, *, still_current):
        assert parent is frame and still_current()
        assert load_contents()['revision'] == revision
        chapter = load_chapter(ordinal)
        assert chapter == old_chapter
        read_results.append(chapter['raw_text'])
        if fault[0] == 'primary-reader-error':
            raise modal_error

    actions = EbookActions(frame, reader=reader)

    def run():
        actions.open()
        assert jobs and not reports
        _, load, ready = jobs.pop(0)
        ready(load())

    observed = None
    try:
        run()
    except (ValueError, RuntimeError) as exc:
        observed = exc
    expected_calls, expected_error = {
        'catalog': (['books'], None),
        'other-tab': (['status'], None),
        'fallback': (['books', 'status'], None),
        'query-switch-return': ([], None),
        'query-switch-error': ([], None),
        'focus-switch-error': (['books'], None),
        'focus-busy-error': (['books'], None),
        'both-focus-errors': (['books', 'status'], primary),
        'status-error': (['status'], secondary),
        'primary-reader-error': (['books', 'status'], modal_error),
    }[scenario]
    assert calls == expected_calls, (scenario, calls, expected_calls)
    assert observed is expected_error, (scenario, observed, expected_error)
    assert len(read_results) == 1
    fault[0] = 'catalog'
    frame.active, frame.busy = original_scope, False
    calls.clear()
    run()
    assert calls == ['books'] and read_results == [old_chapter['raw_text']] * 2
    assert not reports
    return old_chapter


@pytest.fixture(scope='module')
def _epub_focus_seed(tmp_path_factory):
    root = tmp_path_factory.mktemp('epub-focus-history')
    app = LibraryApp(root / 'library')
    workspace = app.create_workspace('Retained EPUB library')
    topic = app.create_topic(workspace, 'Reading topic')
    other = app.create_workspace('Replacement library')
    source = root / 'historical.epub'
    source.write_bytes(synthetic_epub())
    imported = app.import_file(workspace, source, title='Retained EPUB')
    assert imported['state'] == 'complete', imported
    edition, revision = imported['edition'], imported['id']
    page = ReadingDesk(app, workspace, edition, topic=topic, revision=revision).page(2)
    state = ReadingState(app.root)
    state.remember(page.location)
    state.add_bookmark(page.location, 'Історична закладка')
    return app.root, workspace, topic, other, edition, revision, page, state.export_state(workspace)


@pytest.mark.parametrize('scenario', _FOCUS_CASES)
def test_epub_catalog_focus_settlement_retains_historical_reading_state(tmp_path, _epub_focus_seed, scenario):
    import shutil
    seed, workspace, topic, other, edition, revision, page, exported = _epub_focus_seed
    app = LibraryApp(shutil.copytree(seed, tmp_path / 'reopened'))
    original = app.assets.resolve(page.location.asset_sha256)
    paths = (original, app.root / 'reading-state.json', app.database)
    before = tuple((path.read_bytes(), path.stat().st_ino) for path in paths)
    chapter = _exercise_epub_focus(app, workspace, topic, other, edition, revision, 2, scenario)
    assert chapter['raw_text'] == page.raw_text and chapter['verified'] is False
    assert ReadingState(app.root).export_state(workspace) == exported
    assert tuple((path.read_bytes(), path.stat().st_ino) for path in paths) == before
    assert app._selections == {}
