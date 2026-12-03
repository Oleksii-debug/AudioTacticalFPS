"""Exact reader navigation and explicit voice admission; no audio device needed."""
import pytest

from carr_library.audio.engines import Voice
from carr_library.reader.live_speech import (
    MAX_TEXT_CHARACTERS, SpeechSelection, SpeechSettings, next_utterance,
    select_range, text_hash)


@pytest.mark.parametrize('separator', [
    '\n\n', '\r\n\r\n', '\n \t\n\n', '\r\r', '\r\n \t\r\n\r\n',
    '\x85\x85', '\u2028\u2028', '\u2029', '\r\n \t\x85',
    '\u2028 \t\r\n', '\u2029\r\n', '\r\n\u2029',
])
def test_paragraph_boundaries_keep_complete_original_separator(separator):
    first = 'За́мок 42.'
    second = 'Замо́к. New York.'
    source = first + separator + second
    original_digest = text_hash(source)
    assert select_range(source, 'paragraph', cursor=0) == SpeechSelection(0, len(first))
    expected = SpeechSelection(len(first), len(source))
    # Every cursor in the boundary advances to the following readable unit.
    for cursor in range(len(first), len(source) + 1):
        assert select_range(source, 'paragraph', cursor=cursor) == expected
    assert source[expected.start:expected.end] == separator + second
    assert text_hash(source) == original_digest


@pytest.mark.parametrize('prefix', ['\n\n\n\n', '\r\n\r\n', '  \n\t\n', '\r\r\r',
                                   '\x85\x85', '\u2028\u2028', '\u2029\u2029'])
def test_leading_blank_paragraphs_do_not_hide_first_readable_unit(prefix):
    source = prefix + 'Перша глава.'
    assert select_range(source, 'paragraph', cursor=0) == SpeechSelection(0, len(source))


@pytest.mark.parametrize('newline', ['\n', '\r\n', '\r', '\x85', '\u2028'])
def test_single_linebreak_stays_inside_paragraph(newline):
    source = 'Перша' + newline + 'Друга'
    assert select_range(source, 'paragraph', cursor=0) == SpeechSelection(0, len(source))
    assert select_range(source, 'paragraph', cursor=len(source)) == SpeechSelection(0, len(source))


@pytest.mark.parametrize('mode', ['line', 'sentence'])
def test_blank_navigation_advances_without_speaking_empty_text(mode):
    source = '   \r\nSecond sentence.'
    selected = select_range(source, mode, cursor=0)
    assert source[selected.start:selected.end] == 'Second sentence.'


def test_trailing_blank_units_report_no_readable_text():
    source = 'One paragraph.\r\n\r\n  '
    with pytest.raises(ValueError):
        select_range(source, 'paragraph', cursor=len(source))


@pytest.mark.parametrize('start,end', [(True, 4), (0, True), (0.0, 1), (-1, 2), (1, 1), (2, 1),
                                      (0, MAX_TEXT_CHARACTERS + 1), ('0', 2)])
def test_invalid_typed_ranges_rejected_at_construction(start, end):
    with pytest.raises(ValueError, match='bounded speech range'):
        SpeechSelection(start, end)


@pytest.mark.parametrize('source', [None, 42, b'word', ['word'], 'x' * (MAX_TEXT_CHARACTERS + 1)],
                         ids=['none', 'integer', 'bytes', 'list', 'too-long'])
def test_next_utterance_checks_source_type_and_budget(source):
    with pytest.raises(ValueError, match='bounded speech range'):
        next_utterance(source, 0, 1)


@pytest.mark.parametrize('identity', [':', ':voice', 'sapi5:', '  :voice', 'sapi5:   ', 'fixture:\ud800',
                                      'fixture:\x00voice', 'fixture:\nvoice'])
def test_invalid_voice_identifier_rejected_before_saved_state(identity):
    with pytest.raises(ValueError, match='enumerated local voice'):
        SpeechSettings(identity, 'uk-UA')


@pytest.mark.parametrize('languages', [('en-US',), (), None, ('sk',), ('eng',), (42,)])
def test_missing_declared_language_has_clear_failure(languages):
    settings = SpeechSettings('fixture:voice', 'uk-UA')
    voice = Voice('fixture:voice', 'Local fixture', languages, 'fixture')
    with pytest.raises(ValueError, match='does not advertise this language'):
        settings.check_voice(voice)


@pytest.mark.parametrize('engine,identity,locale,languages', [
    ('sapi5', 'sapi5:Token name', 'en-US', ('en-US',)),
    ('sapi5-32', 'sapi5-32:Token name', 'uk', ('uk-UA',)),
    ('piper', 'piper:uk-UA', 'uk-UA', ('uk',)),
    ('dordiai-voices', 'dordiai-voices:Голос', 'uk-UA', ('en', 'uk')),
    ('fixture', 'fixture:voice', 'sk-SK', ('sk_SK',)),
])
def test_compatible_voice_language_is_preserved_without_retargeting(engine, identity, locale, languages):
    settings = SpeechSettings(identity, locale)
    voice = Voice(identity, 'Local fixture', languages, engine)
    settings.check_voice(voice)
    assert settings.voice == identity and settings.language == locale


def test_unavailable_voice_and_unsupported_controls_still_fail():
    settings = SpeechSettings('fixture:voice', 'en')
    with pytest.raises(ValueError, match='unavailable'):
        settings.check_voice(Voice('fixture:voice', 'Fixture', ('en',), 'fixture', available=False))
    with pytest.raises(ValueError, match='unavailable'):
        settings.check_voice(Voice('fixture:other', 'Fixture', ('en',), 'fixture'))
    with pytest.raises(ValueError, match='volume'):
        settings.check_voice(Voice('fixture:voice', 'Fixture', ('en',), 'fixture', controls=()))


TEXT = 'Перший рядок. Друге речення!\nAnother line\n\nLast paragraph.'


@pytest.mark.parametrize('mode,cursor,selected,expected', [
    ('page', 0, None, TEXT), ('cursor', 14, None, TEXT[14:]),
    ('selection', 0, (0, 6), TEXT[:6]), ('word', 8, None, 'рядок.'),
    ('line', 18, None, TEXT.splitlines()[0]),
    ('sentence', 16, None, ' Друге речення!'),
    ('sentence', 30, None, 'Another line'),
    ('paragraph', 30, None, TEXT[:TEXT.index('\n\n')]),
    ('paragraph', len(TEXT), None, '\n\nLast paragraph.'),
])
def test_existing_exact_selection_contract(mode, cursor, selected, expected):
    span = select_range(TEXT, mode, cursor=cursor, selection=selected)
    assert TEXT[span.start:span.end] == expected


@pytest.mark.parametrize('source', ['第一句。第二句！', 'one\r\ntwo', 'x' * 3100, 'word ' * 900])
def test_utterances_make_bounded_forward_progress(source):
    cursor, pieces = 0, []
    while (span := next_utterance(source, cursor, len(source))) is not None:
        assert span.end > span.start >= cursor
        assert span.end - span.start <= 1200
        assert not source[cursor:span.start].strip()
        pieces.append(source[span.start:span.end])
        cursor = span.end
    assert ''.join(''.join(pieces).split()) == ''.join(source.split())


def test_maximum_admitted_blank_separator_preserves_both_paragraphs():
    source = 'A' + '\n' * (MAX_TEXT_CHARACTERS - 2) + 'B'
    span = select_range(source, 'paragraph', cursor=1)
    assert span == SpeechSelection(1, MAX_TEXT_CHARACTERS)
    assert source[span.end - 1] == 'B'


def test_maximum_mixed_blank_prefix_keeps_first_original_offset():
    # Form feed is whitespace but not a horizontal gap between newline tokens.
    # Repeated blank groups must not trigger repeated scans of the whole prefix.
    prefix = ('\n\n\f' * (MAX_TEXT_CHARACTERS // 3 + 1))[:MAX_TEXT_CHARACTERS - 1]
    source = prefix + 'B'
    assert select_range(source, 'paragraph', cursor=0) == SpeechSelection(0, len(source))
