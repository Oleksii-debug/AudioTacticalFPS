"""Real book captures reuse a held original without reusing source authority."""
from contextlib import contextmanager
import os
from pathlib import Path

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import jobs
from carr_library.citations.anchors import digest
from carr_library.reader import _capture_original as original
from carr_library.reader import book_source as source
from carr_library.reader.reading_desk import ReadingDesk
from tests.reader.test_reading_desk import _mutate_page


def imported(tmp_path, text='First exact page.\f\fОстання сторінка.\r\n'):
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Capture library')
    book = app.add_text(workspace, 'Synthetic source', text, language='uk', authors=('Author',))
    assert book['state'] == 'complete'
    return app, workspace, book


@pytest.fixture
def held_readers(monkeypatch):
    real = original.verified_reader
    held = []

    @contextmanager
    def observed(*args, **kwargs):
        with real(*args, **kwargs) as stream:
            held.append(stream)
            yield stream

    monkeypatch.setattr(original, 'verified_reader', observed)
    return held


def hashes(monkeypatch, app):
    real = jobs.sha256_file
    observed = []

    def counted(path, **options):
        if Path(path).parent == app.assets_dir:
            observed.append(Path(path).stat().st_size)
        return real(path, **options)

    monkeypatch.setattr(jobs, 'sha256_file', counted)
    return observed


@pytest.mark.parametrize('count', [1, 25, 330])
def test_real_capture_default_deadline_has_bounded_full_original_work(tmp_path, monkeypatch, held_readers, count):
    text = '\f'.join('Page ' + str(i) + '. ' + 'sample text ' * 500 for i in range(count))
    app, workspace, book = imported(tmp_path, text)
    observed = hashes(monkeypatch, app)
    captured = source.capture_source(app, workspace, book['edition'])
    assert captured['text'] == '\n\n'.join(text.split('\f'))
    assert len(captured['source_anchor']['positions']) == count
    # One initial full retained verification per independently owned phase.
    # The index also hashes its exact held bytes; no wall-clock threshold is
    # used in this assertion, and the normal operation deadline is unchanged.
    assert observed == [len(text.encode('utf-8'))] * 2
    assert len(held_readers) == 2 and all(stream.closed for stream in held_readers)
    observed.clear()
    assert source.validate_source(app, captured['text'], captured['source_anchor'],
                                  captured['source_metadata']) == captured
    assert observed == [len(text.encode('utf-8'))]
    assert len(held_readers) == 3 and all(stream.closed for stream in held_readers)


@pytest.mark.parametrize('text', [
    'За́мок\r\nEnglish.\f\f字 📚.\r\n',
    '\ufeffКиїв\r\n\f\fEnglish.\f',
    '\f\fA\f\f',
])
def test_exact_unicode_bom_crlf_and_empty_segments(tmp_path, held_readers, text):
    app, workspace, book = imported(tmp_path, text)
    captured = source.capture_source(app, workspace, book['edition'])
    expected = text.removeprefix('\ufeff').split('\f')
    assert captured['text'] == '\n\n'.join(expected)
    pages = source.source_pages(captured)
    assert [page['raw_text'] for page in pages] == expected
    assert [page['location']['text_sha256'] for page in pages] == [digest(page) for page in expected]
    assert all(page['verified'] for page in pages)
    assert captured['source_anchor']['quotation_authority'] is False
    assert all(stream.closed for stream in held_readers)


@pytest.mark.parametrize('kind', ['same-size-restored-mtime', 'replacement', 'hardlink',
                                  'alternate-suffix', 'missing'])
def test_live_original_mutation_cannot_be_accepted(tmp_path, monkeypatch, held_readers, kind):
    app, workspace, book = imported(tmp_path)
    path = app.assets.resolve(book['asset'])
    before = path.read_bytes()
    stamp = path.stat()
    real = ReadingDesk.page
    changed = False
    blocked = False

    def page(desk, ordinal):
        nonlocal changed, blocked
        result = real(desk, ordinal)
        if not changed:
            changed = True
            try:
                if kind == 'same-size-restored-mtime':
                    path.write_bytes(before.replace(b'First', b'Other'))
                    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
                elif kind == 'replacement':
                    replacement = path.with_name('replacement.txt')
                    replacement.write_bytes(before)
                    os.replace(replacement, path)
                elif kind == 'hardlink':
                    os.link(path, tmp_path / 'extra-link.txt')
                elif kind == 'alternate-suffix':
                    path.with_suffix('.pdf').write_bytes(before)
                else:
                    path.unlink()
            except PermissionError:
                # The actual Windows immutable reader can prevent the attempted
                # mutation itself. This is native protection, not a skipped case.
                assert os.name == 'nt'
                blocked = True
        return result

    monkeypatch.setattr(ReadingDesk, 'page', page)
    try:
        source.capture_source(app, workspace, book['edition'])
    except (ValueError, RuntimeError, FileNotFoundError):
        assert changed and not blocked
    else:
        assert changed and blocked and path.read_bytes() == before
    assert held_readers and all(stream.closed for stream in held_readers)


@pytest.mark.parametrize('kind', ['workspace', 'topic', 'metadata'])
def test_each_page_keeps_fresh_authorization_and_revision(tmp_path, monkeypatch, held_readers, kind):
    app, workspace, book = imported(tmp_path)
    topic = app.create_topic(workspace, 'Selected topic')
    real = ReadingDesk.page
    changed = False

    def page(desk, ordinal):
        nonlocal changed
        result = real(desk, ordinal)
        if not changed:
            changed = True
            if kind == 'workspace':
                app.archive_workspace(workspace)
            elif kind == 'topic':
                with app.topic_transaction(workspace) as tree:
                    tree.archive(topic)
            else:
                app.update_metadata(workspace, book['edition'], title='Changed source metadata')
        return result

    monkeypatch.setattr(ReadingDesk, 'page', page)
    with pytest.raises(ValueError):
        source.capture_source(app, workspace, book['edition'], topic=topic)
    assert changed and held_readers and all(stream.closed for stream in held_readers)


def test_matching_forged_page_and_stored_hash_do_not_override_original(tmp_path, held_readers):
    app, workspace, book = imported(tmp_path)
    revision = ReadingDesk(app, workspace, book['edition']).revision
    _mutate_page(app, revision, 'UPDATE page SET raw=?,digest=? WHERE ordinal=1 AND revision=?',
                 ('Fabricated text', digest('Fabricated text')))
    with pytest.raises(ValueError, match='original UTF-8'):
        source.capture_source(app, workspace, book['edition'])
    assert held_readers and all(stream.closed for stream in held_readers)


def test_index_does_not_approve_printed_label(tmp_path, held_readers):
    app, workspace, book = imported(tmp_path)
    revision = ReadingDesk(app, workspace, book['edition']).revision
    # Keep the actual SQLite constraints valid while corrupting the source's
    # stored locator kind. A strict TXT index cannot approve physical labels.
    _mutate_page(app, revision, 'UPDATE page SET physical=ordinal WHERE revision=?', ())
    _mutate_page(app, revision, 'UPDATE page SET printed=?,verified=? WHERE ordinal=1 AND revision=?',
                 ('i', 1))
    with pytest.raises(ValueError, match='original UTF-8'):
        source.capture_source(app, workspace, book['edition'])
    assert held_readers and all(stream.closed for stream in held_readers)


@pytest.mark.parametrize('phase', ['first-index', 'last-index', 'page'])
def test_cancellation_releases_all_owned_readers(tmp_path, monkeypatch, held_readers, phase):
    app, workspace, book = imported(tmp_path)
    stopped = False
    calls = 0
    real_segments = original._source_segments
    real_page = ReadingDesk.page

    def segments(*args):
        nonlocal stopped, calls
        result = real_segments(*args)
        calls += 1
        if calls == (2 if phase == 'last-index' else 1) and phase != 'page':
            stopped = True
        return result

    def page(*args):
        nonlocal stopped
        result = real_page(*args)
        if phase == 'page':
            stopped = True
        return result

    monkeypatch.setattr(original, '_source_segments', segments)
    monkeypatch.setattr(ReadingDesk, 'page', page)
    with pytest.raises(InterruptedError):
        source.capture_source(app, workspace, book['edition'], cancelled=lambda: stopped)
    assert held_readers and all(stream.closed for stream in held_readers)


def test_cancelled_preflight_starts_no_original_reader(tmp_path, held_readers):
    app, workspace, book = imported(tmp_path)
    with pytest.raises(InterruptedError):
        source.capture_source(app, workspace, book['edition'], cancelled=lambda: True)
    assert held_readers == []


def test_new_validation_cannot_reuse_previous_calls_index(tmp_path, held_readers):
    app, workspace, book = imported(tmp_path)
    captured = source.capture_source(app, workspace, book['edition'])
    path = app.assets.resolve(book['asset'])
    before = path.stat()
    path.write_bytes(path.read_bytes().replace(b'First', b'Other'))
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    with pytest.raises(ValueError):
        source.validate_source(app, captured['text'], captured['source_anchor'], captured['source_metadata'])
    assert all(stream.closed for stream in held_readers)


def test_final_phase_rechecks_original_after_first_owner_closed(tmp_path, monkeypatch, held_readers):
    app, workspace, book = imported(tmp_path)
    path = app.assets.resolve(book['asset'])
    real = source._validate_current
    changed = False

    def validate(*args):
        nonlocal changed
        assert len(held_readers) == 1 and held_readers[0].closed
        before = path.stat()
        path.write_bytes(path.read_bytes().replace(b'First', b'Other'))
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        changed = True
        return real(*args)

    monkeypatch.setattr(source, '_validate_current', validate)
    with pytest.raises(ValueError):
        source.capture_source(app, workspace, book['edition'])
    assert changed and all(stream.closed for stream in held_readers)


def test_earlier_ordered_source_is_rechecked_after_later_capture(tmp_path, monkeypatch, held_readers):
    app, workspace, first = imported(tmp_path)
    second = app.add_text(workspace, 'Second source', 'Second independent source.', language='en')
    assert second['state'] == 'complete'
    path = app.assets.resolve(first['asset'])
    real = source._capture

    def capture(library, selected_workspace, edition, **options):
        result = real(library, selected_workspace, edition, **options)
        if edition == second['edition']:
            # The first document's owner has ended before the next capture.
            assert all(stream.closed for stream in held_readers)
            path.write_bytes(path.read_bytes().replace(b'First', b'Other'))
        return result

    monkeypatch.setattr(source, '_capture', capture)
    with pytest.raises(ValueError):
        source.capture_sources(app, [dict(workspace=workspace, edition=book['edition'])
                                    for book in (first, second)])
    assert all(stream.closed for stream in held_readers)


def test_ordinary_single_page_reader_does_not_open_capture_owner(tmp_path, held_readers):
    app, workspace, book = imported(tmp_path)
    desk = ReadingDesk(app, workspace, book['edition'])
    first = desk.page(1)
    assert first.verified and first.raw_text == 'First exact page.'
    assert desk.validate(first.location) == first
    assert held_readers == []


def test_streamed_text_keeps_its_existing_independent_attestor(tmp_path, held_readers, source_child_path):
    from carr_library.ingest.streamed_text import TextProfile
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Streamed source')
    text = 'За́мок\r\nFirst field.\f\fSecond exact field.'
    path = tmp_path / 'source.txt'
    path.write_bytes(text.encode('utf-8'))
    book = app.import_file(workspace, path, source_profile=TextProfile(), title='Streamed source')
    assert book['state'] == 'complete'
    captured = source.capture_source(app, workspace, book['edition'])
    assert captured['text'] == '\n\n'.join(text.split('\f'))
    assert all(page['verified'] for page in source.source_pages(captured))
    assert held_readers == []


def test_capture_owner_cannot_be_reused_after_its_phase(tmp_path, held_readers):
    app, workspace, book = imported(tmp_path)
    with original.capture_original(app, workspace, cancelled=lambda: False) as owner:
        with pytest.raises(ValueError, match='selected library'):
            owner.bind(app, 'another-workspace', lambda: False)
        desk = ReadingDesk(app, workspace, book['edition'], _capture_owner=owner)
        assert desk.page(1).verified
    assert len(held_readers) == 1 and held_readers[0].closed
    with pytest.raises(ValueError, match='ended'):
        desk.page(1)
    with pytest.raises(ValueError, match='selected library'):
        owner.bind(app, workspace, lambda: False)


def test_final_guard_mutation_is_checked_before_capture_return(tmp_path, monkeypatch, held_readers):
    app, workspace, book = imported(tmp_path)
    path = app.assets.resolve(book['asset'])
    real = ReadingDesk.page
    armed = changed = blocked = False

    def page(desk, ordinal):
        nonlocal armed
        result = real(desk, ordinal)
        if ordinal == 3:
            armed = True
        return result

    def guard():
        nonlocal changed, blocked
        if armed and not changed:
            changed = True
            try:
                before = path.stat()
                path.write_bytes(path.read_bytes().replace(b'First', b'Other'))
                os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            except PermissionError:
                assert os.name == 'nt'
                blocked = True

    monkeypatch.setattr(ReadingDesk, 'page', page)
    try:
        source.capture_source(app, workspace, book['edition'], guard=guard)
    except (ValueError, RuntimeError):
        assert changed and not blocked
    else:
        assert changed and blocked
    assert all(stream.closed for stream in held_readers)
