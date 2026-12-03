"""Reconcile donor #934 with the existing raw-width shared index."""
import random

import pytest
from carr_library.assistant import translation_literals as literals


@pytest.mark.parametrize('separator', ['\n', '\r', '\r\n', '\v', '\f', '\x1c', '\x1d', '\x1e', '\x85', '\u2028', '\u2029'])
@pytest.mark.parametrize('single_line', [False, True])
@pytest.mark.parametrize('escaped_openings', [False, True])
def test_shared_index_policies(separator, single_line, escaped_openings):
    value = '\\``one' + separator + '`two``'
    runs, following = literals.backtick_run_links(
        value, check=lambda: None, run_limit=3, single_line=single_line,
        escaped_openings=escaped_openings)
    assert [end - start for start, end in runs] == [2, 1, 2]
    assert following == [None if single_line else (1 if escaped_openings else 2), None, None]


def test_default_shared_index_is_unchanged():
    value = r'\``one`two``'
    _, following = literals.backtick_run_links(value, check=lambda: None, run_limit=3)
    assert following == [2, None, None]


def test_generated_mixed_inputs_are_lossless():
    rng = random.Random(901)
    fragments = ['text', 'текст', 'A_B-09', '`a C_D-12`', 'QX-17', '«E_F-11»',
                 'https://example.invalid/A_B-09', '(', ')', ' ', '\t', '\n', '🙂',
                 r'\``a`', r'\\``a``', '\\', '`', '``', '```']
    for _ in range(1000):
        value = ''.join(rng.choices(fragments, k=rng.randrange(1, 50)))
        assert ''.join(part for _, part in literals.inline_parts(value)) == value


@pytest.mark.parametrize('slashes', [1, 2, 1024, 1025, 8192, 8193])
def test_long_prefix_preserved(slashes):
    width = 2 - slashes % 2
    span = '\\' * slashes + '``raw_value' + '`' * width
    value = 'Read ' + span + ' now.'
    assert literals.inline_parts(value) == ((False, 'Read'), (True, ' ' + span + ' '), (False, 'now.'))
