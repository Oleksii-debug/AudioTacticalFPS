"""Source contracts for the native profile; these tests do not claim wx or NVDA."""
from copy import deepcopy
from hashlib import sha256
import io
import json
import os
from pathlib import Path
from time import monotonic
from types import SimpleNamespace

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
    def run(source=None, *, res10_corpus=False, native_file_picker=False):
        seen.append((source, res10_corpus, native_file_picker))
        return 73
    monkeypatch.setattr(probe, 'run_native', run)
    assert probe.main() == 73
    assert seen == [(tmp_path.resolve(), True, False)]


def test_native_picker_cli_requires_and_preserves_explicit_source_corpus(monkeypatch, tmp_path):
    monkeypatch.setattr(probe.sys, 'argv', [__file__, '--native-file-picker', '--source', str(tmp_path)])
    with pytest.raises(SystemExit) as error:
        probe.main()
    assert error.value.code == 2
    seen = []
    def run(source=None, *, res10_corpus=False, native_file_picker=False):
        seen.append((source, res10_corpus, native_file_picker))
        return 73
    monkeypatch.setattr(probe, 'run_native', run)
    monkeypatch.setattr(probe.sys, 'argv', [__file__, '--native-file-picker', '--res10-corpus',
                                          '--source', str(tmp_path)])
    assert probe.main() == 73 and seen == [(tmp_path.resolve(), True, True)]


def test_native_picker_cannot_claim_non_windows_or_installed_execution(monkeypatch, tmp_path, capsys):
    with pytest.raises(ValueError, match='explicit --source'):
        probe.run_native(native_file_picker=True)
    with pytest.raises(ValueError, match='--res10-corpus'):
        probe.run_native(tmp_path, native_file_picker=True)
    monkeypatch.setattr(probe.sys, 'platform', 'linux')
    assert probe.run_native(tmp_path, res10_corpus=True, native_file_picker=True) == 77
    result = json.loads(capsys.readouterr().out)
    assert result['status'] == 'NOT_RUN' and 'actual Windows' in result['reason']


def test_picker_paths_preserve_unicode_spaces_and_multi_selection(tmp_path):
    paths = (tmp_path / 'Ґанок ž {literal}.txt', tmp_path / 'Second file.pdf')
    for path in paths:
        path.write_bytes(b'Synthetic input')
    assert probe.picker_path_expression(paths) == ' '.join('"' + str(path.resolve()) + '"' for path in paths)
    for invalid in ((), (paths[0], paths[0]), (tmp_path,)):
        with pytest.raises(ValueError, match='distinct existing'):
            probe.picker_path_expression(invalid)
    with pytest.raises(FileNotFoundError):
        probe.picker_path_expression((tmp_path / 'missing.txt',))


def picker_receipt(*, mode='accept', target='"D:\\Матеріали ž\\source.txt"'):
    record = dict(title=probe.PICKER_TITLE, pid=321, owner=456, hwnd=789,
                  mode=mode, keyboard='SendInput, programmatic', picker_closed=True)
    if mode == 'accept':
        record.update(filename_name='File name:', filename_automation_id='1001', typed_path=target)
    return record


@pytest.mark.parametrize('mode', ['accept', 'cancel'])
def test_picker_receipt_requires_complete_matching_owned_action(mode):
    record = picker_receipt(mode=mode)
    assert probe.validate_picker_receipt(record, pid=321, owner=456, mode=mode,
        target='"D:\\Матеріали ž\\source.txt"') is record


@pytest.mark.parametrize('field,value', [
    ('pid', 99), ('pid', True), ('owner', 99), ('owner', False), ('hwnd', 456),
    ('hwnd', 0), ('hwnd', True), ('title', 'Save another source'), ('mode', 'cancel'),
    ('picker_closed', False), ('picker_closed', 1), ('keyboard', 'mock'),
    ('typed_path', 'D:\\another.txt'), ('filename_name', ''),
    ('filename_name', None), ('filename_automation_id', None),
])
def test_picker_receipt_rejects_foreign_incomplete_or_different_native_selection(field, value):
    record = picker_receipt()
    record[field] = value
    if field == 'filename_automation_id':
        record['filename_name'] = 'Unrelated edit'
    with pytest.raises(AssertionError):
        probe.validate_picker_receipt(record, pid=321, owner=456, mode='accept',
                                      target='"D:\\Матеріали ž\\source.txt"')


def test_escape_receipt_cannot_borrow_a_previous_acceptance():
    record = picker_receipt()
    record['mode'] = 'cancel'
    with pytest.raises(AssertionError, match='Escape'):
        probe.validate_picker_receipt(record, pid=321, owner=456, mode='cancel',
                                      target='"D:\\Матеріали ž\\source.txt"')


@pytest.mark.parametrize('failure', ['native-key', 'deadline', 'process-exit', 'foreign-receipt',
                                     'modal-watchdog', 'watchdog-after-validation', 'watchdog-start'])
def test_picker_orchestration_rejects_failure_and_closes_only_its_client(tmp_path, monkeypatch, failure):
    source = tmp_path / 'Синтетичний файл ž.txt'
    source.write_text('Source contract only; no native UI claim.', encoding='utf-8')
    target = probe.picker_path_expression((source,))
    calls = []
    class Client:
        stdout, stderr = None, None
        def __init__(self):
            self.returncode = None
            self.stdout, self.stderr = io.StringIO(), io.StringIO()
        def poll(self):
            return self.returncode
        def communicate(self, timeout):
            record = picker_receipt(target=target)
            record['pid'], record['owner'] = os.getpid(), 456
            if failure == 'foreign-receipt':
                record['owner'] = 999
            return json.dumps(record), 'synthetic diagnostic'
        def kill(self):
            calls.append('kill owned client')
            self.returncode = -9
        def wait(self, timeout):
            assert timeout == 5
            calls.append('wait owned client')
    client = Client()
    class Watchdog:
        def __init__(self, timeout, callback):
            assert timeout == 45
            self.callback = callback
            self.started = self.cancelled = self.joined = False
        def start(self):
            if failure == 'watchdog-start':
                raise RuntimeError('Synthetic thread start failure')
            self.started = True
        def cancel(self):
            self.cancelled = True
            if failure == 'watchdog-after-validation':
                self.callback()
        def join(self, timeout):
            assert timeout == 2
            self.joined = True
        def is_alive(self):
            return False
    watchdogs = []
    def timer(timeout, callback):
        value = Watchdog(timeout, callback)
        watchdogs.append(value)
        return value
    monkeypatch.setattr(probe, 'Timer', timer)
    def launch(argv, **kwargs):
        assert argv[-6:] == ['--picker-client', str(os.getpid()), '456', probe.PICKER_TITLE, 'accept', target]
        assert Path(argv[5]).name == 'probe_native_voice_corpus_picker.py'
        assert kwargs.get('shell', False) is False
        return client
    monkeypatch.setattr(probe.subprocess, 'Popen', launch)
    def press(button):
        assert button == 'native button'
        if failure == 'native-key':
            raise RuntimeError('native key failure')
    def pump(predicate, timeout):
        assert timeout == 45
        if failure == 'deadline':
            return False
        if failure == 'modal-watchdog':
            watchdogs[0].callback()
        client.returncode = 1 if failure == 'process-exit' else 0
        return predicate()
    closed = []
    with pytest.raises((RuntimeError, TimeoutError, AssertionError)):
        probe.drive_native_file_picker(SimpleNamespace(GetHandle=lambda: 456), 'native button',
            (source,), mode='accept', press=press, pump=pump,
            close_owned=lambda *args: closed.append(args))
    assert client.stdout.closed and client.stderr.closed
    assert len(watchdogs) == 1 and watchdogs[0].cancelled
    assert watchdogs[0].started is (failure != 'watchdog-start')
    assert watchdogs[0].joined is (failure != 'watchdog-start')
    assert closed == ([(os.getpid(), 456, probe.PICKER_TITLE)]
                      if failure in ('modal-watchdog', 'watchdog-after-validation') else [])
    assert calls == (['kill owned client', 'wait owned client']
                     if failure in ('native-key', 'deadline', 'watchdog-start') else [])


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
