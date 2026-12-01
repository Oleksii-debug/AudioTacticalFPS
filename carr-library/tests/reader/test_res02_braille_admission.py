"""Portable boundary tests; fake native translation is not Liblouis qualification."""
from contextlib import contextmanager
from threading import Event, Lock, Thread
from types import SimpleNamespace

import pytest

from carr_library.reader import braille_export as module


@pytest.fixture
def runtime(monkeypatch, tmp_path):
    calls = []
    stopped = Event()
    root = tmp_path / 'tables'
    root.mkdir()

    def installed():
        calls.append('runtime')
        return tmp_path / 'liblouis.dll', root

    def regular(path):
        calls.append(('table', path.name))

    class Translator:
        def __init__(self, binary, table):
            calls.append(('open', table.name))
            self.library = SimpleNamespace(lou_free=self.free)

        def line(self, text, number):
            calls.append(('line', text, number))
            return '⠁' * len(text)

        def free(self):
            calls.append('free')

    monkeypatch.setattr(module, '_installed_runtime', installed)
    monkeypatch.setattr(module, 'regular_file', regular)
    monkeypatch.setattr(module, '_Liblouis', Translator)
    monkeypatch.setattr(module, '_TRANSLATOR', Lock())
    return calls, stopped, Translator


def test_cancelled_before_native_discovery(runtime):
    calls, stopped, _ = runtime
    stopped.set()
    with pytest.raises(InterruptedError, match='cancelled'):
        module.translate_text('Привіт', 'uk.utb', cancelled=stopped.is_set)
    assert calls == []


def test_cancelled_after_discovery_before_table(runtime, monkeypatch):
    calls, stopped, _ = runtime
    original = module._installed_runtime

    def discovery():
        result = original()
        stopped.set()
        return result

    monkeypatch.setattr(module, '_installed_runtime', discovery)
    with pytest.raises(InterruptedError, match='cancelled'):
        module.translate_text('hello', 'en-ueb-g1.ctb', cancelled=stopped.is_set)
    assert calls == ['runtime']


@pytest.mark.parametrize('table', [[], {}, None, 'unknown.ctb'])
def test_invalid_table_rejected_without_native_access(runtime, table):
    with pytest.raises(ValueError, match='translation table'):
        module.translate_text('hello', table)
    assert runtime[0] == []


def test_bad_callback_rejected_without_native_access(runtime):
    with pytest.raises(ValueError, match='callback'):
        module.translate_text('hello', 'uk.utb', cancelled=None)
    assert runtime[0] == []


@pytest.mark.parametrize('source', ['', 'x\0y', '\ud800'])
def test_invalid_text_rejected_before_native_access(runtime, source):
    with pytest.raises(ValueError, match='UTF-8|Unicode'):
        module.translate_text(source, 'uk.utb')
    assert runtime[0] == []


def test_byte_limit_counts_multibyte_text(runtime, monkeypatch):
    monkeypatch.setattr(module, 'MAX_INPUT_BYTES', 4)
    assert module.translate_text('їя', 'uk.utb') == '⠁⠁'
    with pytest.raises(ValueError, match='8 MiB'):
        module.translate_text('їяa', 'uk.utb')


def test_last_native_line_cancellation_releases_cache(runtime, monkeypatch):
    calls, stopped, translator = runtime
    original = translator.line

    def line(self, text, number):
        result = original(self, text, number)
        stopped.set()
        return result

    monkeypatch.setattr(translator, 'line', line)
    with pytest.raises(InterruptedError, match='cancelled'):
        module.translate_text('один рядок', 'uk.utb', cancelled=stopped.is_set)
    assert calls.count('free') == 1
    assert not module._TRANSLATOR.locked()


def test_cancel_during_native_cleanup(runtime, monkeypatch):
    calls, stopped, translator = runtime
    original = translator.free

    def free(self):
        original(self)
        stopped.set()

    monkeypatch.setattr(translator, 'free', free)
    with pytest.raises(InterruptedError, match='cancelled'):
        module.translate_text('one line', 'en-ueb-g1.ctb', cancelled=stopped.is_set)
    assert calls.count('free') == 1
    assert not module._TRANSLATOR.locked()


def test_cancel_waiting_for_other_translator(runtime, monkeypatch):
    calls, stopped, _ = runtime
    waiting, finished = Event(), Event()
    errors = []
    original = module.regular_file

    def table(path):
        original(path)
        waiting.set()

    monkeypatch.setattr(module, 'regular_file', table)

    def worker():
        try:
            module.translate_text('hello', 'uk.utb', cancelled=stopped.is_set)
        except Exception as exc:
            errors.append(exc)
        finally:
            finished.set()

    lock = module._TRANSLATOR
    lock.acquire()
    thread = Thread(target=worker, daemon=True)
    thread.start()
    try:
        assert waiting.wait(2)
        stopped.set()
        assert finished.wait(2), 'cancelled job still waits for unrelated native work'
        assert lock.locked(), 'must not release another translator’s lock'
    finally:
        lock.release()
        thread.join(2)
    assert len(errors) == 1 and isinstance(errors[0], InterruptedError)
    assert not any(isinstance(c, tuple) and c[0] == 'open' for c in calls)


@pytest.mark.parametrize('table', [item[0] for item in module.TABLES])
def test_explicit_table_and_line_structure_preserved(runtime, table):
    calls, _, _ = runtime
    assert module.translate_text('ї\r\n\r\nA\rБ\n', table) == '⠁\n\n⠁\n⠁\n'
    assert ('open', table) in calls
    assert calls.count('free') == 1
    assert not module._TRANSLATOR.locked()


@pytest.fixture
def export(runtime, monkeypatch, tmp_path):
    calls, stopped, _ = runtime
    source, target = tmp_path / 'input.txt', tmp_path / 'output.txt'
    source.write_bytes('Текст'.encode('utf-8'))
    target.write_bytes(b'original target')
    approval = object()
    monkeypatch.setattr(module, 'protect_original_path', lambda *args: calls.append('protect'))

    def capture(*args, **kwargs):
        calls.append('capture')
        return approval

    @contextmanager
    def reader(path):
        calls.append('read')
        with path.open('rb') as stream:
            yield stream

    def publish(path, text, **kwargs):
        calls.append(('publish', text, kwargs['approval'], kwargs['require_absent']))
        return path

    monkeypatch.setattr(module, 'capture_export_destination', capture)
    monkeypatch.setattr(module, 'verified_reader', reader)
    monkeypatch.setattr(module, 'write_export', publish)
    return source, target, approval, calls, stopped


def test_invalid_export_table_precedes_destination_capture(export):
    source, target, _, calls, _ = export
    with pytest.raises(ValueError, match='translation table'):
        module.export_reading_file(source, target, table=[], private_root=source.parent)
    assert calls == []
    assert target.read_bytes() == b'original target'


def test_cancel_after_source_read_before_translation(export, monkeypatch):
    source, target, _, calls, stopped = export
    original = module.verified_reader

    @contextmanager
    def reader(path):
        with original(path) as stream:
            yield stream
        stopped.set()

    monkeypatch.setattr(module, 'verified_reader', reader)
    monkeypatch.setattr(module, 'translate_text', lambda *a, **k: calls.append('translate'))
    with pytest.raises(InterruptedError, match='cancelled'):
        module.export_reading_file(source, target, table='uk.utb', private_root=source.parent,
                                   cancelled=stopped.is_set)
    assert 'translate' not in calls
    assert target.read_bytes() == b'original target'


def test_cancel_after_translation_before_publication(export, monkeypatch):
    source, target, _, calls, stopped = export

    def translate(*args, **kwargs):
        stopped.set()
        return '⠁'

    monkeypatch.setattr(module, 'translate_text', translate)
    with pytest.raises(InterruptedError, match='cancelled'):
        module.export_reading_file(source, target, table='uk.utb', private_root=source.parent,
                                   cancelled=stopped.is_set)
    assert not any(isinstance(c, tuple) and c[0] == 'publish' for c in calls)
    assert target.read_bytes() == b'original target'


def test_invalid_utf8_file_no_native_access(export):
    source, target, _, calls, _ = export
    source.write_bytes(b'\xff')
    with pytest.raises(ValueError, match='valid UTF-8'):
        module.export_reading_file(source, target, table='uk.utb', private_root=source.parent)
    assert 'runtime' not in calls
    assert source.read_bytes() == b'\xff'
    assert target.read_bytes() == b'original target'


def test_success_preserves_exact_source_and_passes_reviewed_destination(export):
    source, target, approval, calls, _ = export
    original = source.read_bytes()
    assert module.export_reading_file(source, target, table='uk.utb', private_root=source.parent,
                                      approval=approval) == target
    assert ('publish', '⠁' * 5, approval, False) in calls
    assert 'capture' not in calls
    assert source.read_bytes() == original
