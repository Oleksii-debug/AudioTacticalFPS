"""Actual application batch workers, two scopes and retained-source proof."""
from hashlib import sha256
import json
from math import ceil
import os
from statistics import median
from pathlib import Path
from shutil import copyfile
from time import monotonic

from docx import Document
from pypdf import PdfReader, PdfWriter
import pytest
from reportlab.pdfgen.canvas import Canvas

from carr_library.application import LibraryApp
from tests.e2e.test_epub_import import write_epub


def make_corpus(folder, per_format=6):
    originals = {}
    for i in range(per_format):
        for kind in ('txt', 'pdf', 'docx', 'epub'):
            path = folder / f'{i:02}-{kind}-Ґанок-ž.{kind}'
            marker = f'res10marker{kind}{i:03}'
            text = f'{marker} Synthetic railway evidence.'
            if kind == 'txt':
                path.write_text(text + ' Ґанок їжак ž', encoding='utf-8')
            elif kind == 'pdf':
                canvas = Canvas(str(path), invariant=1)
                canvas.drawString(40, 700, text)
                canvas.save()
            elif kind == 'docx':
                doc = Document()
                doc.add_paragraph(text + ' Ґанок їжак ž')
                doc.save(path)
            else:
                write_epub(path, first_text=text + ' Ґанок їжак ž')
            originals[path.name] = (marker, kind, sha256(path.read_bytes()).hexdigest())
    assert len({v[2] for v in originals.values()}) == len(originals) == 4 * per_format
    copyfile(folder / '00-txt-Ґанок-ž.txt', folder / 'zz-duplicate.txt')
    (folder / 'zz-corrupt.docx').write_bytes(b'PK\x03\x04broken')
    with (folder / 'zz-encrypted.pdf').open('wb') as out:
        writer = PdfWriter()
        writer.append_pages_from_reader(PdfReader(folder / '00-pdf-Ґанок-ž.pdf'))
        writer.encrypt('synthetic-password')
        writer.write(out)
    return originals


def ids(batch):
    return [(row['row_id'], row['work_id'], row['edition_id'], row['request_id'])
            for row in batch['rows']]


def assert_paged_collection(app, scope, collection, expected_ids):
    # The catalog has a 500-edition page cap and a default of 100.
    # Check every edition identity, not merely the size of the first page.
    found = []
    after = None
    while True:
        page = app.browse(scope, collection=collection, after=after, limit=500)
        if not page:
            break
        ids_on_page = [view.edition_id for view in page]
        assert ids_on_page == sorted(set(ids_on_page))
        assert after is None or ids_on_page[0] > after
        found.extend(ids_on_page)
        assert len(found) <= len(expected_ids)
        after = ids_on_page[-1]
    assert found == sorted(expected_ids)


def assert_paged_search(app, scope, collection, expected_ids):
    # Continuation additionally makes every matching source reachable beyond
    # the complete literal query's per-request result limit.
    cursor = None
    seen = set()
    seen_cursors = set()
    while True:
        page = app.search_page(scope, 'Synthetic railway evidence.',
                               collection=collection, cursor=cursor,
                               limit=100, page_budget=500)
        assert page.scope_editions == len(expected_ids)
        for hit in page.results:
            assert hit.edition_id in expected_ids
            assert hit.edition_id not in seen
            seen.add(hit.edition_id)
        cursor = page.next_cursor
        if cursor is None:
            break
        assert cursor not in seen_cursors
        seen_cursors.add(cursor)
        assert len(seen_cursors) <= 2 * len(expected_ids) + 10
    assert seen == expected_ids


def test_two_libraries_mixed_batch_pause_resume_and_exact_source(tmp_path):
    started = monotonic()
    folder = tmp_path / 'Матеріали-ž'
    folder.mkdir()
    per_format = int(os.environ.get('RES10_MIXED_PER_FORMAT', '6'))
    assert 6 <= per_format <= 250, 'synthetic scale must be between 6 and 250 per format'
    originals = make_corpus(folder, per_format)
    timings = []
    search_timings = []
    inputs = {p.name: sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}
    app = LibraryApp(tmp_path / 'Бібліотека')
    scopes = [app.create_workspace('Перша бібліотека'), app.create_workspace('Druhá knižnica')]
    collections = [(app.create_collection(scope, 'Перша'), app.create_collection(scope, 'Druhá'))
                   for scope in scopes]
    n = len(originals)
    for index, (scope, cols) in enumerate(zip(scopes, collections)):
        plan_started = monotonic()
        plan = app.plan_import_batch(scope, [folder], collections=cols)
        plan_seconds = monotonic() - plan_started
        import_started = monotonic()
        assert plan['counts']['duplicate'] == 1
        if index == 0:
            pause = False
            def progress(batch):
                nonlocal pause
                pause = batch['counts']['complete'] >= 6
            partial = app.run_import_batch(scope, plan['batch_id'],
                                           cancelled=lambda: pause, progress=progress)
            assert partial['state'] == 'paused' and partial['counts']['complete'] == 6
            assert app.browse(scopes[1]) == ()
            app = LibraryApp(app.root)
        final = app.run_import_batch(scope, plan['batch_id'])
        timings.append({'library': index + 1, 'plan_seconds': plan_seconds,
                        'import_seconds_including_resume': monotonic() - import_started})
        assert ids(final) == ids(plan)
        assert final['counts']['complete'] == n
        assert final['counts']['duplicate'] == 1
        assert final['counts']['rejected'] + final['counts']['failed'] == 2
        expected_ids = {row['edition_id'] for row in final['rows']
                        if row['state'] == 'complete'}
        assert len(expected_ids) == n
        print(f'RES10_LIBRARY_IMPORTED library={index + 1} originals={n}', flush=True)
        for col in cols:
            assert_paged_collection(app, scope, col, expected_ids)
        if n > 500:
            complete = app.search(scope, 'Synthetic railway evidence.', collection=cols[0])
            assert len(complete) == 100
            assert [hit.edition_id for hit in complete] == sorted(expected_ids)[:100]
            assert all(hit.quote == 'Synthetic railway evidence.' for hit in complete)
        assert_paged_search(app, scope, cols[0], expected_ids)
        for row in final['rows']:
            if row['state'] != 'complete':
                continue
            marker, kind, digest = originals[Path(row['source']).name]
            assert row['result']['isolated'] is True
            assert row['result']['verified'] is (kind == 'txt')
            assert sha256(app.assets.resolve(digest).read_bytes()).hexdigest() == digest
            query_started = monotonic()
            # Keep exact marker/citation checks for every original. Narrow
            # these repeated checks by title on large corpora; complete literal
            # ordering and full paged reachability were checked above.
            filters = {'title': row['title']} if n > 500 else {}
            hit, = app.search(scope, marker, collection=cols[0], **filters)
            assert hit.edition_id == row['edition_id']
            assert hit.verified is (kind == 'txt')
            assert marker in app.preview(scope, hit.ref, hit.revision)
            if kind == 'txt':
                assert app.copy(scope, hit.ref, hit.revision, 'quote') == marker
            else:
                with pytest.raises(ValueError, match='unverified'):
                    app.copy(scope, hit.ref, hit.revision, 'quote')
            search_timings.append(monotonic() - query_started)
        replay = app.run_import_batch(scope, plan['batch_id'])
        assert replay['rows'] == final['rows']
        with app.read(scope) as db:
            for table, count in (('catalog_edition', n), ('catalog_work', n),
                                 ('revision', n), ('catalog_membership', 2 * n)):
                assert db.execute('SELECT count(*) FROM ' + table + ' WHERE workspace=?',
                                  (scope,)).fetchone()[0] == count
            assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            assert db.execute('PRAGMA foreign_key_check').fetchall() == []
    assert {p.name: sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()} == inputs
    print(f'Mixed corpus: {n} unique originals, {2*n} worker imports, 4 collections, '
          f'elapsed={monotonic()-started:.3f}s')
    ordered = sorted(search_timings)
    print('RES10_MIXED_METRICS ' + json.dumps({
        'originals': n, 'worker_imports': 2*n, 'source_bytes': sum(p.stat().st_size for p in folder.iterdir()),
        'library_timings': timings, 'query_preview_copy_samples': len(ordered),
        'exact_search_title_filtered': n > 500, 'full_collection_paged_search': True,
        'query_preview_copy_p50_seconds': median(ordered),
        'query_preview_copy_p95_seconds': ordered[ceil(0.95 * len(ordered)) - 1],
        'elapsed_seconds': monotonic() - started,
    }, sort_keys=True))


@pytest.mark.parametrize('place,flag,hidden', [
    ('row', ' true ', True), ('column', '&#9;1&#10;', True),
    ('row', ' 0 ', False), ('column', 'false', False),
])
def test_xlsx_visibility_survives_import_reopen_and_restore(tmp_path, place, flag, hidden):
    from tests.extract.test_res10_ooxml_visibility import package, worksheet
    from carr_library.library_backup import restore_backup
    from carr_library.reader.reading_desk import ReadingDesk

    source = tmp_path / 'Таблиця.xlsx'
    original = package('.xlsx', worksheet(place, flag))
    source.write_bytes(original)
    digest = sha256(original).hexdigest()
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Source visibility')
    topic = app.create_topic(workspace, 'Evidence boundary')
    result = app.import_file(workspace, source, title='Original spreadsheet')
    assert result['state'] == 'complete', result
    assert result['isolated'] is True and result['verified'] is False
    warning = f'hidden_{place}s_not_read'
    expected = ['Видиме Ž'] if hidden else ['Видиме Ž', 'Приховане Ґ']

    def check(current):
        book, = current.browse(workspace)
        assert book.edition_id == result['edition']
        assert book.asset == digest
        assert current.assets.resolve(digest).read_bytes() == original
        desk = ReadingDesk(current, workspace, book.edition_id)
        first = desk.page(1)
        pages = [first] + [desk.page(i) for i in range(2, first.total + 1)]
        assert [p.raw_text for p in pages] == expected
        assert all(not p.verified and p.locator.printed is None for p in pages)
        assert all(p.location.asset_sha256 == digest for p in pages)
        visible, = current.search(workspace, 'Видиме')
        assert visible.revision == result['id'] and not visible.verified
        assert ('Приховане Ґ' in '\n'.join(p.raw_text for p in pages)) is not hidden
        assert bool(current.search(workspace, 'Приховане')) is not hidden
        with pytest.raises(ValueError, match='unverified'):
            current.copy(workspace, visible.ref, visible.revision, 'quote')
        with pytest.raises(ValueError, match='unverified'):
            current.save_hit(workspace, topic, visible.ref, visible.revision)
        assert current.evidence(workspace, topic) == ()
        with current.read(workspace) as db:
            config = json.loads(db.execute('SELECT config FROM revision WHERE id=?', (result['id'],)).fetchone()[0])
            assert (warning in config['warnings']) is hidden
            assert config['provenance']['asset_sha256'] == digest
            assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        return config

    before = check(app)
    reopened = LibraryApp(app.root)
    assert check(reopened) == before
    backup = tmp_path / 'backup'
    checksum = reopened.backup(backup)
    source.unlink()
    restored = LibraryApp(restore_backup(backup, tmp_path / 'restored', checksum))
    assert check(restored) == before
