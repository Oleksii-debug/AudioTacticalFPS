"""Exact multilingual utterance boundaries; no engine or playback assertions."""
import pytest
from carr_library.reader.live_speech import next_utterance, select_range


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


@pytest.mark.parametrize('marks', ['...', '?!', '。', '！？', '。!?', '?!」'])
def test_punctuation_only_sentence_retains_exact_offsets(marks):
    prefix = 'First sentence.\n'
    source = prefix + marks + '\nLast sentence.'
    for cursor in range(len(prefix), len(prefix) + len(marks)):
        span = select_range(source, 'sentence', cursor=cursor)
        assert (span.start, span.end) == (len(prefix), len(prefix) + len(marks))
    span = select_range(marks, 'sentence', cursor=len(marks))
    assert (span.start, span.end) == (0, len(marks))


@pytest.mark.parametrize('first,second,separator', [
    ('第一句。!?', '第二句。', ''),
    ('「日本語です。!?」', 'English follows.', ' '),
    ('Really?!。', '次の文。', ''),
    ('«Українська репліка！?»', 'English follows.', ' '),
    ('First!?！？', 'Second.', ' '),
    ('第一句！?。', 'Second.', '\u2028'),
])
def test_mixed_terminal_marks_remain_with_the_same_utterance(first, second, separator):
    source = first + separator + second
    span = next_utterance(source, 0, len(source))
    assert (span.start, span.end) == (0, len(first))
    assert source[span.start:span.end] == first
    following = next_utterance(source, span.end, len(source))
    assert source[following.start:following.end] == second


@pytest.mark.parametrize('source', ['3.14. Next.', 'v1.2.3. Next.', 'What?! Next.'])
def test_ascii_boundaries_still_preserve_numeric_dots_and_terminal_runs(source):
    expected = source.index(' ')
    assert next_utterance(source, 0, len(source)).end == expected


def test_mixed_terminal_marks_cannot_extend_explicit_budget():
    source = '第一句。!?」次の文。'
    for maximum in range(1, len(source) + 1):
        span = next_utterance(source, 0, len(source), maximum=maximum)
        assert 0 < span.end <= maximum
