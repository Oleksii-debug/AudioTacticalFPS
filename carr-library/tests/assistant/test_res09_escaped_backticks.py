"""Preserve real Markdown code spans even after escaped opening backticks."""
import pytest
from carr_library.assistant import translation_literals as literals


@pytest.mark.parametrize('slashes', [1, 2, 3, 4, 5, 6])
@pytest.mark.parametrize('width', [1, 2, 3, 4, 8])
def test_exact_escaped_opening(slashes, width):
    opening = '\\' * slashes + '`' * width
    closing_width = width - slashes % 2
    span = opening + 'raw_value' + '`' * closing_width
    value = 'Read ' + span + ' now.'
    parts = literals.inline_parts(value)
    assert ''.join(text for _, text in parts) == value
    if not closing_width:
        assert parts == ((False, value),)
    else:
        assert parts == ((False, 'Read'), (True, ' ' + span + ' '), (False, 'now.'))


@pytest.mark.parametrize('slashes', [1, 2, 3, 4])
@pytest.mark.parametrize('width', [1, 2, 3])
def test_closing_run_uses_raw_width(slashes, width):
    span = '`' * width + 'raw_value' + '\\' * slashes + '`' * width
    value = 'Read ' + span + ' now.'
    assert literals.inline_parts(value) == ((False, 'Read'), (True, ' ' + span + ' '), (False, 'now.'))


@pytest.mark.parametrize('value', [r'Read \`raw_value` now.', r'Read \``raw_value``` now.', r'Read \```raw_value` now.'])
def test_unmatched_adjusted_width_remains_prose(value):
    assert literals.inline_parts(value) == ((False, value),)


def test_adjusted_opening_does_not_consume_later_unrelated_span():
    value = r'Read \``raw_value` and `second` now.'
    assert literals.inline_parts(value) == (
        (False, 'Read'), (True, r' \``raw_value` '),
        (False, 'and'), (True, ' `second` '), (False, 'now.'))


def test_identifier_limit_does_not_count_id_inside_adjusted_span(monkeypatch):
    monkeypatch.setattr(literals, 'MAX_IDENTIFIER_SPANS', 1)
    value = r'Read \`` A_B-09 C_D-10 ` and E_F-11 now.'
    assert literals.inline_parts(value) == (
        (False, 'Read'), (True, r' \`` A_B-09 C_D-10 ` '),
        (False, 'and'), (True, ' E_F-11 '), (False, 'now.'))


def test_cancelled_during_long_escape_prefix():
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        # Initial call, two runs, first reverse iteration, second reverse
        # iteration, then a checkpoint inside the long prefix.
        return calls >= 6
    with pytest.raises(InterruptedError):
        literals.inline_parts('a ' + '\\' * 4097 + '``raw_value` b', cancelled=cancelled)
