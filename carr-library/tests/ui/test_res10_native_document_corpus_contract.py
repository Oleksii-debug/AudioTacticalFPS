"""Source contracts for the native profile; these tests do not claim wx or NVDA."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from time import monotonic

import pytest

from carr_library.application import LibraryApp
from carr_library.reader.reading_desk import ReadingDesk
from tests.ui import native_document_formats_smoke as probe


def test_default_inputs_remain_html_and_markdown_only(tmp_path):
    sources = probe.prepare_sources(tmp_path)
    assert set(sources) == {'Дослідження.html', 'notes.md'}
    assert {path.name for path in tmp_path.iterdir()} == set(sources)
    assert (tmp_path / 'notes.md').read_text(encoding='utf-8') == (
        '# Native Markdown\n\nOriginal symbolic **notation**.')
    assert b'<script>Hiddenexecutor</script>' in (tmp_path / 'Дослідження.html').read_bytes()
    assert all(sha256((tmp_path / name).read_bytes()).hexdigest() == item['sha256']
               for name, item in sources.items())


def test_corpus_profile_requires_explicit_source_before_native_setup():
    with pytest.raises(ValueError, match='explicit --source'):
        probe.run_native(res10_corpus=True)


def test_cli_preserves_explicit_source_profile(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(probe.sys, 'argv', [__file__, '--source', str(tmp_path), '--res10-corpus'])
    def run(source=None, *, res10_corpus=False):
        seen.append((source, res10_corpus))
        return 73
    monkeypatch.setattr(probe, 'run_native', run)
    assert probe.main() == 73
    assert seen == [(tmp_path.resolve(), True)]


@pytest.fixture(scope='module')
def imported_corpus(tmp_path_factory):
    root = tmp_path_factory.mktemp('res10-native-corpus-contract')
    selected = root / 'Матеріали-č'
    selected.mkdir()
    sources = probe.prepare_sources(selected, res10_corpus=True)
    originals = {path.name: sha256(path.read_bytes()).hexdigest() for path in selected.iterdir()}
    assert len(originals) == 9 and len(sources) == 6
    app = LibraryApp(root / 'Бібліотека-ľ')
    workspace = app.create_workspace('Source contract; native UI is not executed')
    deadline = monotonic() + 90
    plan = app.plan_import_batch(workspace, [selected])
    final = app.run_import_batch(workspace, plan['batch_id'], cancelled=lambda: monotonic() >= deadline)
    yield app, workspace, sources, final
    assert {path.name: sha256(path.read_bytes()).hexdigest() for path in selected.iterdir()} == originals


def test_source_profile_publishes_and_reads_all_six_formats(imported_corpus):
    app, workspace, sources, final = imported_corpus
    report = probe.res10_batch_report(final, sources)
    assert report['schema'] == 'res10-native-document-corpus/1'
    assert (report['input_files'], report['published'], report['duplicates'], report['rejected_or_failed']) == (9, 6, 1, 2)
    assert report['formats'] == ['docx', 'epub', 'html', 'md', 'pdf', 'txt']
    assert report['reader_results'] == [], 'A source test must not invent native wx evidence.'
    books = {book.edition_id: book for book in app.browse(workspace)}
    assert len(books) == 6
    for row in final['rows']:
        if row['state'] != 'complete':
            assert row['edition_id'] not in books
            continue
        expected = sources[row['file']]
        book = books[row['edition_id']]
        assert book.asset == expected['sha256']
        assert sha256(app.assets.resolve(book.asset).read_bytes()).hexdigest() == book.asset
        page = ReadingDesk(app, workspace, book.edition_id).page(1)
        assert expected['marker'] in page.raw_text
        assert page.verified is (expected['kind'] == 'txt')
        assert page.locator.kind == ('physical_page' if expected['kind'] == 'pdf' else 'logical_segment')
    assert app.search(workspace, 'Hiddenexecutor') == ()
    assert app.run_import_batch(workspace, final['batch_id'])['rows'] == final['rows']
    with app.read(workspace) as db:
        assert db.execute('SELECT count(*) FROM revision').fetchone()[0] == 6
        assert db.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert not db.execute('PRAGMA foreign_key_check').fetchall()


@pytest.mark.parametrize('bad', ('missing-row', 'state', 'published-count', 'duplicate-count',
                                'source-sha', 'duplicate-sha', 'approval', 'isolation',
                                'invalid-published', 'missing-error'))
def test_native_report_rejects_incomplete_or_contradictory_outcomes(imported_corpus, bad):
    _, _, sources, saved = imported_corpus
    batch = deepcopy(saved)
    rows = {row['file']: row for row in batch['rows']}
    first = rows['notes.md']
    if bad == 'missing-row':
        batch['rows'].pop()
    elif bad == 'state':
        batch['state'] = 'complete'
    elif bad == 'published-count':
        batch['counts']['complete'] = 5
    elif bad == 'duplicate-count':
        batch['counts']['duplicate'] = 0
    elif bad == 'source-sha':
        first['manifest']['sha256'] = '0' * 64
    elif bad == 'duplicate-sha':
        rows['zz-duplicate.txt']['manifest']['sha256'] = '0' * 64
    elif bad == 'approval':
        first['result']['verified'] = True
    elif bad == 'isolation':
        first['result']['isolated'] = False
    elif bad == 'invalid-published':
        rows['zz-encrypted.pdf']['state'] = 'complete'
    elif bad == 'missing-error':
        rows['zz-corrupt.docx']['message'] = ''
        rows['zz-corrupt.docx']['result'] = None
    with pytest.raises(AssertionError):
        probe.res10_batch_report(batch, sources)
