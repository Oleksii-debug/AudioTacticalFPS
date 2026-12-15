"""Exact multilingual utterance boundaries and bounded source language routing."""
import pytest
from carr_library.reader.live_speech import next_utterance, select_range, SpeechSelection, text_hash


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


# Exact splitlines boundaries in live reading; no engine or NVDA assertions.
BREAKS = ('\n', '\r\n', '\r', '\v', '\f', '\x1c', '\x1d', '\x1e', '\x85', '\u2028', '\u2029')
FIRST = 'Український уривок за́мок 42'
SECOND = 'English excerpt New York 3.14'


@pytest.mark.parametrize('separator', BREAKS)
@pytest.mark.parametrize('mode', ['line', 'sentence'])
def test_navigation_keeps_every_source_line(separator, mode):
    source = FIRST + separator + SECOND
    assert source.splitlines() == [FIRST, SECOND]
    first = select_range(source, mode, cursor=0)
    assert source[first.start:first.end] == FIRST
    for cursor in range(len(FIRST), len(FIRST) + len(separator) + 1):
        span = select_range(source, mode, cursor=cursor)
        assert source[span.start:span.end] == SECOND


@pytest.mark.parametrize('separator', BREAKS)
def test_live_utterance_does_not_mix_adjacent_source_lines(separator):
    source = FIRST + separator + SECOND
    digest = text_hash(source)
    first = next_utterance(source, 0, len(source))
    assert first == SpeechSelection(0, len(FIRST))
    second = next_utterance(source, first.end, len(source))
    assert source[second.start:second.end] == SECOND
    assert next_utterance(source, second.end, len(source)) is None
    assert text_hash(source) == digest


@pytest.mark.parametrize('separator', BREAKS)
@pytest.mark.parametrize('gap', ['', '\t ', '\u00a0', '\u2003\u202f'])
def test_paragraph_keeps_exact_blank_line_separator(separator, gap):
    # CR followed by LF would be a single break; using the same break twice
    # avoids that ambiguity and preserves CRLF as one token.
    boundary = separator + gap + separator
    source = FIRST + boundary + SECOND
    first = select_range(source, 'paragraph', cursor=0)
    assert first == SpeechSelection(0, len(FIRST))
    for cursor in range(len(FIRST), len(FIRST) + len(boundary) + 1):
        span = select_range(source, 'paragraph', cursor=cursor)
        assert source[span.start:span.end] == boundary + SECOND


@pytest.mark.parametrize('separator', BREAKS[:-1])
def test_single_linebreak_stays_in_paragraph(separator):
    source = FIRST + separator + SECOND
    assert select_range(source, 'paragraph', cursor=len(source)) == SpeechSelection(0, len(source))


@pytest.mark.parametrize('separator', BREAKS)
def test_leading_blank_lines_never_hide_first_readable_unit(separator):
    source = separator + '\u00a0' + separator + FIRST
    assert select_range(source, 'paragraph', cursor=0) == SpeechSelection(0, len(source))


@pytest.mark.parametrize('separator', ['\v', '\f', '\x1c', '\x1d', '\x1e'])
def test_source_line_break_after_size_cap_resets_full_session_language_route(
        tmp_path, monkeypatch, separator):
    # Exercise the receiving owner's retained route after a bounded slice,
    # using the existing synthetic PCM fixture rather than native synthesis.
    from tests.reader.test_res02_long_language_route import configured_session

    first = 'Український ' * 100
    assert len(first) == 1200
    source = first + separator + 'Yes.'
    session, engine, ranked = configured_session(tmp_path, monkeypatch, source, maximum=None)
    try:
        initial = session.render_next()
        assert initial.language == 'uk'
        assert source[initial.selection.end:len(first)] == ' '
        session.release(completed=True)
        following = session.render_next()
        assert following.language == 'en'
        assert source[following.selection.start:following.selection.end] == 'Yes.'
        assert engine.calls[-1][1]['voice'] == 'fixture:voice'
        session.release(completed=True)
        assert session.render_next() is None
        assert session.cursor == len(source)
    finally:
        session.close()
    assert len(ranked) == 1

# Finite pronunciation abbreviations must remain intact for both navigation
# and streaming segmentation. Their final period remains a candidate boundary.
@pytest.mark.parametrize('first', [
    'Київ, Львів і т. д.', 'Книжки, статті і т. ін.', 'І Т. Д.',
    'For example, e.g.', 'In other words, i.e.',
    '«Київ, Львів і т. д.»', 'Quoted “e.g.”',
])
def test_known_abbreviation_keeps_exact_sentence_offsets(first):
    source = first + ' Next.'
    before = text_hash(source)
    for cursor in range(len(first)):
        assert select_range(source, 'sentence', cursor=cursor) == SpeechSelection(0, len(first))
    assert select_range(source, 'sentence', cursor=len(first)) == SpeechSelection(len(first), len(source))
    assert text_hash(source) == before


@pytest.mark.parametrize('first', [
    'Київ, Львів і т. д.', 'Книжки, статті і т. ін.', 'І Т. Д.',
    '«Київ, Львів і т. д.»', 'e.g.', 'i.e.',
])
def test_known_abbreviation_keeps_exact_live_utterance(first):
    source = first + ' Next.'
    span = next_utterance(source, 0, len(source))
    assert span == SpeechSelection(0, len(first))
    next_span = next_utterance(source, span.end, len(source))
    assert source[next_span.start:next_span.end] == 'Next.'


@pytest.mark.parametrize('abbreviation', ['і т. д.', 'і т. ін.'])
def test_hard_cut_before_abbreviation_prefers_previous_word_boundary(abbreviation):
    prefix = 'Книжки '
    text = prefix + abbreviation + ' Next.'
    limit = len(prefix) + len('і т.')
    span = next_utterance(text, 0, len(text), maximum=limit)
    assert text[span.start:span.end] == prefix.rstrip()
    second = next_utterance(text, span.end, len(text), maximum=limit)
    assert text[second.start:second.end] == abbreviation


@pytest.mark.parametrize('text', ['і т. д.', 'і т. ін.', 'e.g.'])
def test_tiny_budget_and_explicit_range_remain_authoritative(text):
    for limit in range(1, len(text) + 1):
        span = next_utterance(text, 0, len(text), maximum=limit)
        assert 0 < span.end <= limit
        span = next_utterance(text, 0, limit)
        assert 0 < span.end <= limit


@pytest.mark.parametrize('text,first', [
    ('First. Next.', 'First.'), ('і т. далі.', 'і т.'), ('fooе.g. Next.', 'fooе.'),
])
def test_non_abbreviation_boundary_is_not_reclassified(text, first):
    span = select_range(text, 'sentence', cursor=0)
    assert text[span.start:span.end] == first


@pytest.mark.parametrize('abbreviation', ['і т. д.', 'і т. ін.'])
def test_abbreviation_internal_period_cannot_become_pending_sentence_end(abbreviation):
    from carr_library.reader.live_speech import _utterance_bounds
    source = abbreviation + ' Next.'
    first_period = source.index('.')
    for maximum in (first_period, first_period + 1):
        span, logical_end, crossed_newline, pending = _utterance_bounds(
            source, 0, len(source), maximum=maximum)
        assert 0 < span.end <= maximum
        assert logical_end is None and not crossed_newline and pending is None


@pytest.mark.parametrize('text', ['і т. д.\u0301 Next.', 'İ.e. Next.'])
def test_navigation_uses_the_same_finite_abbreviation_authority_as_pronunciation(text):
    from carr_library.reader.speech_normalization import abbreviation_ranges
    assert not list(abbreviation_ranges(text))
    first = text.index('.') + 1
    assert select_range(text, 'sentence', cursor=0) == SpeechSelection(0, first)
