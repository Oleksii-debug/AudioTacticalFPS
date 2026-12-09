"""Bound the parent preview and verify real worker text through its public API."""
import pytest
from carr_library.reader import narration as n


@pytest.mark.parametrize('timeout', [10**1000, -10**1000, True, float('nan'), float('inf'), 0.049, 11])
def test_invalid_timeout_is_a_readable_validation_error(timeout):
    with pytest.raises(ValueError, match='time budget'):
        n.pronunciation_preview('Київ', [], timeout=timeout)


@pytest.mark.parametrize('timeout', [0.05, 1, 10])
def test_timeout_boundaries_preserve_text(timeout):
    assert n.pronunciation_preview('Київ', [], timeout=timeout) == ('Київ', 0)


def test_oversized_source_is_refused_before_encoding(monkeypatch):
    class MustNotEncode(str):
        def encode(self, *args, **kwargs):
            pytest.fail('Certainly oversized input reached encoding')
    monkeypatch.setattr(n, 'MAX_TEXT_BYTES', 10)
    with pytest.raises(ValueError, match='editing budget'):
        n.pronunciation_preview(MustNotEncode('x' * 11), [])


def test_unicode_byte_budget_still_exact(monkeypatch):
    monkeypatch.setattr(n, 'MAX_TEXT_BYTES', 10)
    assert n.pronunciation_preview('ї' * 5, []) == ('ї' * 5, 0)
    with pytest.raises(ValueError, match='editing budget'):
        n.pronunciation_preview('ї' * 6, [])


@pytest.mark.parametrize('tail', ['123456789', 'їїїїx'])
def test_expanded_tail_budget_checked_before_joined_result_validation(monkeypatch, tail):
    rules = [n.PronunciationRule('a', 'ab')]
    original_body = n._body
    monkeypatch.setattr(n, 'MAX_TEXT_BYTES', 10)
    def checked_body(value):
        if len(value.encode('utf-8')) > 10:
            pytest.fail('Oversized joined output reached validation')
        return original_body(value)
    monkeypatch.setattr(n, '_body', checked_body)
    with pytest.raises(ValueError, match='expansion'):
        n.pronunciation_preview('a' + tail, rules)


def test_exact_output_budget_and_non_cascading_rules(monkeypatch):
    rules = [n.PronunciationRule('a', 'ab'), n.PronunciationRule('ab', 'long')]
    monkeypatch.setattr(n, 'MAX_TEXT_BYTES', 10)
    assert n.pronunciation_preview('a12345678', rules) == ('ab12345678', 1)


def test_mixed_language_scope_voice_and_immutable_text():
    original = 'замок, замо́к, New York 42.'
    rules = [n.PronunciationRule('замок', 'за́мок', language='uk', language_scope=True),
             n.PronunciationRule('замок', 'замо́к', language='uk', voice_id='voice-B', language_scope=True),
             n.PronunciationRule(r'New York (\d+)', r'Нью-Йорк номер \1', regex=True),
             n.PronunciationRule('Нью-Йорк', 'НЕ КАСКАДУВАТИ')]
    assert n.pronunciation_preview(original, rules, language='uk', voice_id='voice-A', timeout=5) == (
        'за́мок, замо́к, Нью-Йорк номер 42.', 2)
    assert n.pronunciation_preview(original, rules, language='uk', voice_id='voice-B', timeout=5) == (
        'замо́к, замо́к, Нью-Йорк номер 42.', 2)
    assert n.pronunciation_preview(original, rules, language='en', voice_id='voice-A', timeout=5) == (
        'замок, замо́к, Нью-Йорк номер 42.', 1)
    assert original == 'замок, замо́к, New York 42.'


def test_invalid_unmatched_template_leaves_preview_unpublished():
    original = 'Київ 42'
    rules = [n.PronunciationRule('Київ', 'Ки́їв'), n.PronunciationRule('(z)', r'\2', regex=True)]
    with pytest.raises(ValueError, match='pattern or replacement'):
        n.pronunciation_preview(original, rules, timeout=5)
    assert original == 'Київ 42'
