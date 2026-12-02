"""Exact multilingual utterance boundaries; no engine or playback assertions."""
import pytest
from carr_library.reader.live_speech import next_utterance


@pytest.mark.parametrize('separator', ['\n', '\r\n', '\r', '\u0085', '\u2028', '\u2029'])
def test_utterance_does_not_merge_languages_across_line_boundaries(separator):
    first = 'Український уривок без крапки'
    second = 'English excerpt without punctuation'
    text = first + separator + second
    span = next_utterance(text, 0, len(text))
    assert (span.start, span.end) == (0, len(first))
    following = next_utterance(text, span.end, len(text))
    assert text[following.start:following.end] == second


@pytest.mark.parametrize('first,second,separator', [
    ('«Українська репліка!»', 'English follows.', ' '),
    ('“English dialogue?”', 'Українська відповідь.', ' '),
    ('(Quoted sentence.)', 'Next sentence.', ' '),
    ('第一句。', '第二句！', ''),
    ('「日本語の文章。」', '次の文です。', ''),
])
def test_sentence_boundary_preserves_closing_punctuation(first, second, separator):
    text = first + separator + second
    span = next_utterance(text, 0, len(text))
    assert text[span.start:span.end] == first
    following = next_utterance(text, span.end, len(text))
    assert text[following.start:following.end] == second


def test_decimal_dot_inside_sentence_is_not_a_boundary():
    text = 'The value is 3.14. Next sentence.'
    span = next_utterance(text, 0, len(text))
    assert text[span.start:span.end] == 'The value is 3.14.'


def test_hard_limit_and_explicit_selection_remain_authoritative():
    text = 'x' * 31 + '。' + '»' + 'y' * 60
    span = next_utterance(text, 0, len(text), maximum=32)
    assert 0 < span.end <= 32
    span = next_utterance(text, 0, 20, maximum=32)
    assert (span.start, span.end) == (0, 20)


def test_cutoff_inside_decimal_does_not_invent_sentence_end():
    text = 'The selected value is exactly 3.14.'
    span = next_utterance(text, 0, len(text), maximum=32)
    assert text[span.start:span.end] == 'The selected value is exactly'
    following = next_utterance(text, span.end, len(text), maximum=32)
    assert text[following.start:following.end] == '3.14.'
