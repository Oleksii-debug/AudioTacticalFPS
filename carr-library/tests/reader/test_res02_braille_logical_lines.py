"""Source contract only: no installed Liblouis or tactile acceptance."""
from types import SimpleNamespace

import pytest

from carr_library.reader import braille_export as module


BREAKS = ('\r\n', '\r', '\n', '\v', '\f', '\x1c', '\x1d', '\x1e', '\x85', '\u2028', '\u2029')


@pytest.fixture
def runtime(monkeypatch, tmp_path):
    calls = []

    class Translator:
        def __init__(self, binary, table):
            self.library = SimpleNamespace(lou_free=lambda: calls.append('free'))

        def line(self, text, number):
            calls.append((text, number))
            return '⠁' * len(text)

    monkeypatch.setattr(module, '_installed_runtime', lambda: (tmp_path / 'dll', tmp_path))
    monkeypatch.setattr(module, 'regular_file', lambda path: None)
    monkeypatch.setattr(module, '_Liblouis', Translator)
    return calls


@pytest.mark.parametrize('separator', BREAKS)
@pytest.mark.parametrize('trailing', [False, True])
def test_every_reader_line_boundary(separator, trailing, runtime):
    text = 'ї' + separator + separator + 'A' + (separator if trailing else '')
    assert module.translate_text(text, 'uk.utb') == '⠁\n\n⠁' + ('\n' if trailing else '')
    assert runtime == [('ї', 1), ('', 2), ('A', 3), 'free']


def test_mixed_boundaries_and_empty_lines(runtime):
    text = ''.join(BREAKS) + 'Я'
    expected = text.splitlines()
    assert module.translate_text(text, 'en-ueb-g1.ctb') == '\n'.join('⠁' * len(line) for line in expected)
    assert runtime == [(line, i) for i, line in enumerate(expected, 1)] + ['free']


def test_only_separators_preserve_terminal_break(runtime):
    assert module.translate_text('\u2029\r\n\x85', 'uk.utb') == '\n\n\n'
    assert runtime == [('', 1), ('', 2), ('', 3), 'free']


def test_cancellation_between_logical_lines_releases_runtime(runtime):
    with pytest.raises(InterruptedError, match='cancelled'):
        module.translate_text('ї\u2028A', 'uk.utb', cancelled=lambda: ('ї', 1) in runtime)
    assert runtime == [('ї', 1), 'free']
    assert not module._TRANSLATOR.locked()


def test_normalized_separators_count_in_output_budget(runtime, monkeypatch):
    monkeypatch.setattr(module, 'MAX_OUTPUT_CHARACTERS', 2)
    with pytest.raises(ValueError, match='output size limit'):
        module.translate_text('ї\u2029A', 'uk.utb')
    assert runtime == [('ї', 1), ('A', 2), 'free']
    assert not module._TRANSLATOR.locked()


@pytest.mark.parametrize('failure', ['native', 'stop', 'cleanup', 'none'])
def test_runtime_cleanup_preserves_primary_error_and_explicit_retry(monkeypatch, tmp_path, failure):
    calls = []
    primary = ValueError('synthetic native line failure')
    cleanup = OSError('synthetic cache cleanup failure')
    current = [failure]

    class Translator:
        def __init__(self, binary, table):
            self.library = SimpleNamespace(lou_free=self.free)

        def line(self, text, number):
            calls.append(('line', text, number))
            if current[0] == 'native':
                raise primary
            return '⠁' * len(text)

        def free(self):
            calls.append('free')
            if current[0] != 'none':
                raise cleanup

    monkeypatch.setattr(module, '_installed_runtime', lambda: (tmp_path / 'dll', tmp_path))
    monkeypatch.setattr(module, 'regular_file', lambda path: None)
    monkeypatch.setattr(module, '_Liblouis', Translator)
    def cancelled():
        return current[0] == 'stop' and bool(calls)
    if failure == 'none':
        assert module.translate_text('ї', 'uk.utb', cancelled=cancelled) == '⠁'
    else:
        expected = {'native': ValueError, 'stop': InterruptedError, 'cleanup': OSError}
        with pytest.raises(expected[failure]) as caught:
            module.translate_text('ї', 'uk.utb', cancelled=cancelled)
        if failure == 'native':
            assert caught.value is primary
        elif failure == 'cleanup':
            assert caught.value is cleanup
        else:
            assert 'cancelled' in str(caught.value)
        if failure != 'cleanup':
            assert any('cleanup also failed' in note
                       for note in getattr(caught.value, '__notes__', ()))
    assert calls == [('line', 'ї', 1), 'free']
    assert not module._TRANSLATOR.locked()
    current[0] = 'none'
    calls.clear()
    assert module.translate_text('ї\nA', 'uk.utb', cancelled=cancelled) == '⠁\n⠁'
    assert calls == [('line', 'ї', 1), ('line', 'A', 2), 'free']
    assert not module._TRANSLATOR.locked()
