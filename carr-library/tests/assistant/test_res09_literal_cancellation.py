"""Synthetic cancellation and exact-preservation regression tests."""
import pytest
from carr_library.assistant.translation_literals import inline_parts, backtick_run_links


class CancelAfter:
    def __init__(self, budget):
        self.budget = budget
        self.calls = 0

    def __call__(self):
        self.calls += 1
        return self.calls >= self.budget


@pytest.mark.parametrize('text', [
    'a' + ' ' * 65536 + '`x` z',
    'a `x`' + '\u2003' * 65536 + 'z',
    'a' + ' ' * 65536 + 'QX-17 z',
    'a QX-17' + '\t' * 65536 + 'z',
    '!' * 65536 + '`x` z',
    'a `x`' + '!' * 65536,
], ids=['code-left', 'code-right', 'id-left', 'id-right', 'gap-left', 'gap-right'])
def test_large_literal_walk_can_cancel(text):
    stop = CancelAfter(24)
    with pytest.raises(InterruptedError):
        inline_parts(text, cancelled=stop)
    assert stop.calls == 24


@pytest.mark.parametrize('separator', ['', '\n', '\r', '\u2028', '\u0085'])
def test_single_line_index_can_cancel_in_long_gap(separator):
    stop = CancelAfter(24)
    def check():
        if stop():
            raise InterruptedError
    with pytest.raises(InterruptedError):
        backtick_run_links('`' + 'x' * 65536 + separator + '`', check=check,
                           run_limit=10, single_line=True)
    assert stop.calls == 24


@pytest.mark.parametrize('separator', ['', '\n', '\r', '\u2028', '\u0085'])
def test_single_line_index_keeps_original_matching_policy(separator):
    runs, following = backtick_run_links('`' + 'x' * 65536 + separator + '`',
                                         check=lambda: None, run_limit=10, single_line=True)
    assert runs == [(0, 1), (65537 + len(separator), 65538 + len(separator))]
    assert following == [None if separator else 1, None]


@pytest.mark.parametrize('space', [' ', '\t', '\u2003', '\n'])
@pytest.mark.parametrize('literal', ['`code`', 'QX-17', 'A_B-09'])
def test_whitespace_and_prose_are_lossless(space, literal):
    middle = space * 4097 + literal + space * 4097
    original = 'Alpha' + middle + 'Omega'
    assert inline_parts(original) == ((False, 'Alpha'), (True, middle), (False, 'Omega'))


def test_long_punctuation_gap_retains_literal_and_later_alnum_is_prose():
    punct = '!' * 65536
    assert inline_parts(punct + '`x`') == ((True, punct), (True, '`x`'))
    assert inline_parts('`x`' + punct + 'z') == ((True, '`x`'), (False, punct + 'z'))
