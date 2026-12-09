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
from tests.ui import probe_native_voice_corpus_picker as picker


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


def test_native_open_uses_one_unicode_directory_and_all_nine_quoted_basenames(tmp_path):
    folder = tmp_path / 'Матеріали č'
    folder.mkdir()
    paths = [folder / ('Книга ' + str(index) + ' ž.txt') for index in range(9)]
    for path in paths:
        path.write_bytes(b'Synthetic input')
    assert len(probe.picker_path_expression(paths)) > 259
    directory, target = probe.picker_directory_and_names(iter(paths))
    assert directory == str(folder.resolve())
    assert target == ' '.join('"' + path.name + '"' for path in paths)
    assert len(target.encode('utf-16-le')) // 2 <= 259
    assert folder.name not in target and len(paths) == 9


def test_native_open_rejects_mixed_parent_directories_before_any_keys(tmp_path):
    nested = tmp_path / 'Second'
    nested.mkdir()
    paths = (tmp_path / 'first.txt', nested / 'second.txt')
    for path in paths:
        path.write_bytes(b'Synthetic input')
    with pytest.raises(ValueError, match='one common synthetic directory'):
        probe.picker_directory_and_names(paths)


@pytest.mark.parametrize('names', [
    [character * 90 + '.txt' for character in 'abc'],
    ['🙂' * 43 + character for character in 'abc'],
])
def test_native_open_rejects_names_exceeding_observed_utf16_edit_capacity(tmp_path, names):
    paths = [tmp_path / name for name in names]
    for path in paths:
        path.write_bytes(b'Synthetic input')
    with pytest.raises(ValueError, match='259'):
        probe.picker_directory_and_names(paths)


def picker_receipt(*, mode='accept', target='"source.txt"', directory='D:\\Матеріали ž'):
    record = dict(title=probe.PICKER_TITLE, pid=321, owner=456, hwnd=789,
                  mode=mode, keyboard='SendInput, programmatic', picker_closed=True)
    if mode == 'accept':
        record.update(filename_name='File name:', filename_automation_id='1001', typed_path=target)
        chunks = (len(target) + 31) // 32
        record.update(text_entry='SendInput, checked Unicode chunks', text_entry_chunks=chunks,
                      text_entry_checks=chunks + 1, typed_path_chars=len(target),
                      typed_path_utf16_units=len(target.encode('utf-16-le')) // 2)
        chunks = (len(directory) + 31) // 32
        record['directory_navigation'] = dict(
            typed_directory=directory, keyboard='File name Enter; Alt+D address observation',
            text_entry='SendInput, checked Unicode chunks', text_entry_chunks=chunks,
            text_entry_checks=chunks + 1, typed_path_chars=len(directory),
            typed_path_utf16_units=len(directory.encode('utf-16-le')) // 2,
            filename_runtime_id=[42, 1001], address_runtime_id=[42, 41477],
            address_pid=321, address_control_type=50004, address_focused=True,
            address_name='Address', address_automation_id='41477', address_value=directory)
    return record


@pytest.mark.parametrize('mode', ['accept', 'cancel'])
def test_picker_receipt_requires_complete_matching_owned_action(mode):
    record = picker_receipt(mode=mode)
    assert probe.validate_picker_receipt(record, pid=321, owner=456, mode=mode,
        target='"source.txt"', directory='D:\\Матеріали ž') is record


def test_native_open_directory_accepts_observed_windows_case_and_separator_equivalence():
    record = picker_receipt()
    record['directory_navigation']['address_value'] = 'd:/МАТЕРІАЛИ Ž/'
    assert probe.validate_picker_receipt(record, pid=321, owner=456, mode='accept',
        target='"source.txt"', directory='D:\\Матеріали ž') is record


@pytest.mark.parametrize('field,value', [
    ('address_pid', 99), ('address_pid', True), ('address_control_type', 50021),
    ('address_focused', False), ('address_focused', 1),
    ('address_runtime_id', [42, 1001]), ('address_runtime_id', []),
    ('filename_runtime_id', None), ('address_value', 'D:\\Other'),
    ('address_value', 'relative'), ('address_value', False),
    ('typed_directory', 'D:\\Other'), ('keyboard', 'programmatic directory setter'),
    ('text_entry', 'unobserved'), ('text_entry_checks', True),
    ('text_entry_chunks', 0), ('typed_path_utf16_units', 0),
    ('address_name', None), ('address_automation_id', '1001'),
])
def test_native_open_rejects_missing_foreign_or_unobserved_directory_evidence(field, value):
    record = picker_receipt()
    record['directory_navigation'][field] = value
    if field == 'address_automation_id':
        record['directory_navigation']['address_name'] = 'File name:'
    with pytest.raises(AssertionError, match='directory'):
        probe.validate_picker_receipt(record, pid=321, owner=456, mode='accept',
                                      target='"source.txt"', directory='D:\\Матеріали ž')


@pytest.mark.parametrize('field,value', [
    ('pid', 99), ('pid', True), ('owner', 99), ('owner', False), ('hwnd', 456),
    ('hwnd', 0), ('hwnd', True), ('title', 'Save another source'), ('mode', 'cancel'),
    ('picker_closed', False), ('picker_closed', 1), ('keyboard', 'mock'),
    ('typed_path', 'D:\\another.txt'), ('filename_name', ''),
    ('filename_name', None), ('filename_automation_id', None),
    ('text_entry', 'SendInput, unobserved'), ('text_entry_chunks', 0),
    ('text_entry_checks', True), ('typed_path_chars', 1), ('typed_path_utf16_units', 1),
])
def test_picker_receipt_rejects_foreign_incomplete_or_different_native_selection(field, value):
    record = picker_receipt()
    record[field] = value
    if field == 'filename_automation_id':
        record['filename_name'] = 'Unrelated edit'
    with pytest.raises(AssertionError):
        probe.validate_picker_receipt(record, pid=321, owner=456, mode='accept',
                                      target='"source.txt"', directory='D:\\Матеріали ž')


@pytest.mark.parametrize('borrowed', ['typed_path', 'directory_navigation'])
def test_escape_receipt_cannot_borrow_a_previous_acceptance(borrowed):
    record = picker_receipt()
    record['mode'] = 'cancel'
    del record['directory_navigation' if borrowed == 'typed_path' else 'typed_path']
    with pytest.raises(AssertionError, match='Escape'):
        probe.validate_picker_receipt(record, pid=321, owner=456, mode='cancel',
                                      target='"source.txt"', directory='D:\\Матеріали ž')


@pytest.mark.parametrize('failure', ['native-key', 'deadline', 'process-exit', 'foreign-receipt',
                                     'modal-watchdog', 'watchdog-after-validation', 'watchdog-start'])
def test_picker_orchestration_rejects_failure_and_closes_only_its_client(tmp_path, monkeypatch, failure):
    source = tmp_path / 'Синтетичний файл ž.txt'
    source.write_text('Source contract only; no native UI claim.', encoding='utf-8')
    directory, target = probe.picker_directory_and_names((source,))
    calls = []
    class Client:
        stdout, stderr = None, None
        def __init__(self):
            self.returncode = None
            self.stdout, self.stderr = io.StringIO(), io.StringIO()
        def poll(self):
            return self.returncode
        def communicate(self, timeout):
            record = picker_receipt(target=target, directory=directory)
            record['pid'], record['owner'] = os.getpid(), 456
            record['directory_navigation']['address_pid'] = os.getpid()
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
        assert argv[-9:] == ['--picker-client', str(os.getpid()), '456', probe.PICKER_TITLE,
                            'accept', target, '--checked-text', '--directory', directory]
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


def test_checked_text_entry_preserves_unicode_and_waits_for_each_actual_prefix():
    target = 'Ґ' * 31 + '🙂' + (' Žluťoučký e\u0301 "імпорт" ' * 4)
    state, sent, observed, timeouts = {'value': 'old selection', 'pending': []}, [], [], []
    def clear():
        state['pending'] = [state['value'], '']
    def send(text):
        sent.append(text)
        state['pending'] = [state['value'], ''.join(sent)]
    def read():
        if state['pending']:
            state['value'] = state['pending'].pop(0)
        observed.append(state['value'])
        return state['value']
    def wait(predicate, seconds):
        timeouts.append(seconds)
        for _ in range(3):
            if predicate():
                return True
        raise TimeoutError('Synthetic input was not observed.')
    receipt = picker.checked_text_entry(target, clear=clear, send_text=send,
                                        read_value=read, wait=wait, clock=lambda: 0)
    assert ''.join(sent) == target and all(0 < len(part) <= 32 for part in sent)
    assert sent[0].endswith('🙂')
    assert all(part.encode('utf-16-le').decode('utf-16-le') == part for part in sent)
    assert receipt == {'text_entry': 'SendInput, checked Unicode chunks',
        'text_entry_checks': len(sent) + 1, 'text_entry_chunks': len(sent),
        'typed_path_chars': len(target),
        'typed_path_utf16_units': len(target.encode('utf-16-le')) // 2}
    assert observed[-1] == target and '' in observed
    assert len(timeouts) == len(sent) + 1 and all(0 < value <= 8 for value in timeouts)


def test_native_unicode_events_preserve_surrogate_pairs_and_diacritics():
    units = [0x0490, 0xD83D, 0xDE42, 0x017E]
    assert picker.unicode_input_keys('Ґ🙂ž') == [
        event for unit in units for event in ((0, unit, 4), (0, unit, 6))]


@pytest.mark.parametrize('fault', ['lost-character', 'truncated-value', 'foreign-focus',
                                   'changed-prefix'])
def test_checked_text_entry_rejects_lost_truncated_or_foreign_input_with_evidence(fault):
    target = 'Ґž' + 'x' * 90
    state, sent = {'value': 'old'}, []
    def clear():
        state['value'] = ''
    def send(text):
        sent.append(text)
        state['value'] += text
        if len(sent) == 2:
            if fault == 'lost-character':
                state['value'] = state['value'][:-1]
            elif fault == 'truncated-value':
                state['value'] = state['value'][:50]
            elif fault == 'changed-prefix':
                state['value'] = 'Q' + state['value'][1:]
    def read():
        return None if fault == 'foreign-focus' and len(sent) == 2 else state['value']
    def wait(predicate, seconds):
        assert 0 < seconds <= 8
        for _ in range(3):
            if predicate():
                return True
        raise TimeoutError('Synthetic prefix mismatch.')
    with pytest.raises(TimeoutError, match='Native filename text did not match: ') as error:
        picker.checked_text_entry(target, clear=clear, send_text=send,
                                  read_value=read, wait=wait, clock=lambda: 0)
    diagnostic = json.loads(str(error.value).split(': ', 1)[1])
    assert len(sent) == 2, 'Never append more text or return success after a lost prefix.'
    assert diagnostic['completed_checks'] == 2
    assert diagnostic['target_length'] == len(target)
    assert diagnostic['expected_length'] == 64
    assert diagnostic['expected_value'] == target[:16] + '…' + target[48:64]
    assert diagnostic['expected_value_truncated'] is True
    actual = None if fault == 'foreign-focus' else state['value']
    assert diagnostic['observed_value'] == (None if actual is None else actual[:16] + '…' + actual[-16:])
    assert diagnostic['observed_value_truncated'] is (actual is not None)
    assert diagnostic['observed_length'] == (None if actual is None else len(actual))
    assert diagnostic['first_differing_index'] == {
        'lost-character': 63, 'truncated-value': 50,
        'foreign-focus': None, 'changed-prefix': 0}[fault]


@pytest.mark.parametrize('target', ['', None, 'x' * 8193, 'nul\x00value'])
def test_checked_text_entry_rejects_unbounded_or_invalid_target_before_keys(target):
    def forbidden(*args):
        raise AssertionError('No native input or observation may precede target validation.')
    with pytest.raises(ValueError, match='bounded synthetic'):
        picker.checked_text_entry(target, clear=forbidden, send_text=forbidden,
                                  read_value=forbidden, wait=forbidden, clock=forbidden)


def test_checked_text_entry_stops_before_text_when_total_deadline_has_expired():
    clock = iter((0, 21))
    cleared = []
    def forbidden(*args):
        raise AssertionError('No text or wait is admitted after the total deadline.')
    with pytest.raises(TimeoutError, match='Native filename text did not match: ') as error:
        picker.checked_text_entry('Ґанок', clear=lambda: cleared.append(True),
            send_text=forbidden, read_value=forbidden, wait=forbidden, clock=lambda: next(clock))
    diagnostic = json.loads(str(error.value).split(': ', 1)[1])
    assert cleared == [True] and diagnostic['completed_checks'] == 0
    assert diagnostic['expected_value'] == '' and diagnostic['observed_value'] is None


@pytest.mark.parametrize('late_at', ['empty', 'first-chunk', 'last-chunk', 'before-next-send'])
def test_checked_text_entry_rejects_late_success_and_never_sends_after_deadline(late_at):
    target, sent = 'Ґ' * 64, []
    state = {'value': '', 'time': 0, 'advance_after_check': False}
    def send(text):
        sent.append(text)
        state['value'] += text
    def read():
        return state['value']
    def clock():
        if state['advance_after_check']:
            state['advance_after_check'] = False
            state['time'] = 21
            return 19
        return state['time']
    def wait(predicate, seconds):
        assert predicate(), 'The observed text is exact; only the total deadline fails.'
        if len(sent) == {'empty': 0, 'first-chunk': 1, 'last-chunk': 2}.get(late_at):
            state['time'] = 21
        if late_at == 'before-next-send' and len(sent) == 1:
            state['advance_after_check'] = True
        return True
    with pytest.raises(TimeoutError):
        picker.checked_text_entry(target, clear=lambda: None, send_text=send,
                                  read_value=read, wait=wait, clock=clock)
    assert len(sent) == {'empty': 0, 'first-chunk': 1, 'last-chunk': 2,
                         'before-next-send': 1}[late_at]


def test_checked_text_entry_bounds_unicode_diagnostics_before_child_pipe_cleanup():
    huge = '🙂' * 8192
    def wait(predicate, seconds):
        assert not predicate()
        raise TimeoutError('Synthetic overlong edit value.')
    with pytest.raises(TimeoutError) as error:
        picker.checked_text_entry('Ґанок', clear=lambda: None, send_text=lambda _: None,
                                  read_value=lambda: huge, wait=wait, clock=lambda: 0)
    message = str(error.value)
    assert len(message.encode('ascii')) < 2048
    diagnostic = json.loads(message.split(': ', 1)[1])
    assert diagnostic['expected_length'] == 0 and diagnostic['expected_value'] == ''
    assert diagnostic['observed_length'] == 8192
    assert diagnostic['observed_value_truncated'] is True
    assert diagnostic['observed_value'] == '🙂' * 16 + '…' + '🙂' * 16
    assert diagnostic['first_differing_index'] == 0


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
