"""Full reader sessions retain language through artificial size boundaries."""
import pytest

from carr_library.audio.engines import Voice
from carr_library.reader import language_routing
from carr_library.reader.live_speech import SpeechSelection, SpeechSession, SpeechSettings
from tests.reader.test_live_speech import PcmEngine


def configured_session(tmp_path, monkeypatch, source, *, maximum=400):
    ranked = []

    def rank(value):
        ranked.append(value)
        language = 'uk' if any('\u0400' <= char <= '\u04ff' for char in value) else 'en'
        if value.startswith('Wir '):
            language = 'de'
        return [(language, -80.), ('ru', -100.)]

    monkeypatch.setattr(language_routing, '_ranker', lambda: rank)
    engine = PcmEngine()
    monkeypatch.setattr(engine, 'voices', lambda **_: (
        Voice('fixture:voice', 'English', ('en',), 'fixture'),
        Voice('fixture:other', 'Ukrainian', ('uk',), 'fixture')))
    engine.segment_limit = lambda voice: maximum if voice == 'fixture:other' else None
    session = SpeechSession(tmp_path, source, SpeechSettings('fixture:voice', 'en'),
        SpeechSelection(0, len(source)), registry=engine,
        language_voices=(SpeechSettings('fixture:other', 'uk'),))
    return session, engine, ranked


@pytest.mark.parametrize('maximum', [None, 400])
@pytest.mark.parametrize('ending', ['так.', 'так!»'])
@pytest.mark.parametrize('following', ['Yes.', 'The next English sentence needs its own voice.'])
def test_long_sentence_keeps_route_across_reader_and_engine_limits_and_retry(
        tmp_path, monkeypatch, maximum, ending, following):
    first = 'Український ' * 100 + ending
    source = first + ' ' + following
    session, engine, ranked = configured_session(tmp_path, monkeypatch, source, maximum=maximum)
    observed, previous = [], 0
    try:
        while (result := session.render_next()) is not None:
            span = result.selection
            excerpt = source[span.start:span.end]
            expected = 'uk' if span.start < len(first) else 'en'
            if expected == 'uk':
                assert span.end <= len(first)
                assert 0 < span.end - span.start <= (maximum or 1200)
            else:
                assert span.start >= len(first) + 1
            assert result.language == expected
            assert engine.calls[-1][0] == excerpt
            assert engine.calls[-1][1]['language'] == expected
            assert not source[previous:span.start].strip()
            if not observed:
                # Playback without observed completion repeats the same source
                # and route; it must not advance or reclassify the bounded tail.
                session.release(completed=False)
                assert session.cursor == 0
                retry = session.render_next()
                assert retry.selection == span and retry.language == expected
                assert retry.path != result.path
            observed.append(excerpt)
            previous = span.end
            session.release(completed=True)
        assert session.cursor == len(source)
        assert ''.join(''.join(observed).split()) == ''.join(source.split())
    finally:
        session.close()
    assert len(ranked) == (1 if following == 'Yes.' else 2)
    assert all(len(value) <= 1200 for value in ranked)


@pytest.mark.parametrize('separator', ['\n', '\r\n', '\r', '\x85', '\u2028', '\u2029'])
def test_newline_immediately_after_reader_limit_starts_an_independent_short_utterance(
        tmp_path, monkeypatch, separator):
    first = 'Український ' * 100
    assert len(first) == 1200
    source = first + separator + 'Yes.'
    session, engine, ranked = configured_session(tmp_path, monkeypatch, source, maximum=None)
    try:
        first_result = session.render_next()
        assert first_result.language == 'uk'
        assert source[first_result.selection.end:len(first)] == ' '
        session.release(completed=True)
        following = session.render_next()
        assert following.language == 'en'
        assert source[following.selection.start:following.selection.end] == 'Yes.'
        assert engine.calls[-1][1]['voice'] == 'fixture:voice'
        session.release(completed=True)
        assert session.render_next() is None
    finally:
        session.close()
    assert len(ranked) == 1


def test_long_completed_sentence_does_not_authorize_an_unassigned_next_language(tmp_path, monkeypatch):
    first = 'Український ' * 100 + 'так.'
    second = 'Wir behalten jede Spur für morgen.'
    source = first + ' ' + second
    session, engine, ranked = configured_session(tmp_path, monkeypatch, source)
    try:
        while session.cursor < len(first):
            result = session.render_next()
            assert result.language == 'uk' and result.selection.end <= len(first)
            session.release(completed=True)
        cursor, calls = session.cursor, len(engine.calls)
        with pytest.raises(ValueError, match='language de'):
            session.render_next()
        assert session.cursor == cursor and len(engine.calls) == calls
        assert session.current is None
    finally:
        session.close()
    assert ranked[-1] == second


@pytest.mark.parametrize('prefix, ending, separator', [
    ('У' * 1199, ending, ' ')
    for ending in ['.”', '.”)', '。」', '。”)', '.' + '”' * 1300]
] + [
    (prefix, ending, '')
    for prefix in ['У' * 1199, 'У' * 1190 + '3.14' + 'У' * 5]
    for ending in ['。!?', '?!。', '!?。!?', '。' + '!' * 1300]
])
def test_terminator_and_closers_crossing_reader_cap_keep_next_sentence_independent(
        tmp_path, monkeypatch, prefix, ending, separator):
    first = prefix + ending
    source = first + separator + 'Yes.'
    session, engine, ranked = configured_session(tmp_path, monkeypatch, source, maximum=None)
    observed = []
    try:
        while (result := session.render_next()) is not None:
            span = result.selection
            excerpt = source[span.start:span.end]
            if span.start < len(first):
                assert span.end <= len(first) and result.language == 'uk'
            else:
                assert excerpt == 'Yes.' and result.language == 'en'
            assert 0 < span.end - span.start <= 1200
            observed.append(excerpt)
            session.release(completed=True)
        assert ''.join(''.join(observed).split()) == ''.join(source.split())
        assert session.cursor == len(source)
    finally:
        session.close()
    assert len(ranked) == 1


@pytest.mark.parametrize('ending', ['!?。”)', '.！？”)', '。!?」'])
def test_mixed_terminator_crossing_cap_keeps_next_language_independent(tmp_path, monkeypatch, ending):
    # The earlier in-word period is not a sentence boundary and must not hide
    # the actual terminal run which crosses the reader's bounded lookahead.
    first = 'У.У' + 'У' * 1196 + ending
    source = first + 'Yes.'
    session, engine, ranked = configured_session(tmp_path, monkeypatch, source, maximum=None)
    observed = []
    try:
        while (result := session.render_next()) is not None:
            span = result.selection
            excerpt = source[span.start:span.end]
            if span.start < len(first):
                assert span.end <= len(first) and result.language == 'uk'
            else:
                assert excerpt == 'Yes.' and result.language == 'en'
            assert 0 < span.end - span.start <= 1200
            observed.append(excerpt)
            session.release(completed=True)
        assert ''.join(observed) == source
        assert session.cursor == len(source)
    finally:
        session.close()
    assert len(ranked) == 1


@pytest.mark.parametrize('first_language', ['en', 'uk'])
@pytest.mark.parametrize('placement', ['inside_continuation', 'consumed_separator', 'short_tail'])
@pytest.mark.parametrize('maximum', [None, 400])
def test_long_mixed_clause_after_cap(tmp_path, monkeypatch, first_language, placement, maximum):
    # Both sides must independently satisfy the same existing classifier
    # threshold; a size-limited fragment is never a language decision itself.
    phrases = {'en': 'The original source remains available ',
               'uk': 'Український текст залишається незмінним '}
    second = {'en': 'The following English clause needs its own selected voice.',
              'uk': 'Наступна українська частина потребує власного вибраного голосу.'}
    phrase = phrases[first_language]
    next_language = 'uk' if first_language == 'en' else 'en'
    gap = ' '
    if placement == 'inside_continuation':
        body = phrase * 40
    elif placement == 'consumed_separator':
        body = phrase * (1190 // len(phrase))
        gap = ' ' * 100
    else:
        body = (phrase * (1203 // len(phrase) + 1))[:1203]
    first = body.rstrip() + ';'
    source = first + gap + second[next_language]
    assert len(source) > 1200
    session, engine, ranked = configured_session(tmp_path, monkeypatch, source, maximum=maximum)
    observed, previous = [], 0
    try:
        while (result := session.render_next()) is not None:
            span = result.selection
            expected = first_language if span.start < len(first) else next_language
            assert result.language == expected
            if span.start < len(first):
                assert span.end <= len(first)
            else:
                assert span.start >= len(first) + len(gap)
            assert engine.calls[-1][0] == source[span.start:span.end]
            assert engine.calls[-1][1]['language'] == expected
            assert not source[previous:span.start].strip()
            observed.append(source[span.start:span.end])
            previous = span.end
            session.release(completed=True)
        assert session.cursor == len(source)
        assert ''.join(''.join(observed).split()) == ''.join(source.split())
    finally:
        session.close()
    assert all(len(value) <= 1200 for value in ranked)


@pytest.mark.parametrize('first_language', ['en', 'uk'])
@pytest.mark.parametrize('size', [1180, 2379])
def test_mixed_clause_partially_visible_before_cap(tmp_path, monkeypatch, first_language, size):
    # The next clause has fewer than 20 visible letters in the ordinary
    # size-limited slice, but a bounded overlapping source window can
    # independently classify both sides before any wrong-voice synthesis.
    word = {'en': 'abcdefghij ', 'uk': 'абвгдеєжзи '}[first_language]
    body = (word * (size // len(word) + 1))[:size - 1]
    if body.endswith(' '):
        body = body[:-1] + word[0]
    first = body + ';'
    next_language = 'uk' if first_language == 'en' else 'en'
    second = {'en': 'Following English clause requires its own selected voice.',
              'uk': 'Наступна українська частина потребує власного вибраного голосу.'}[next_language]
    source = first + ' ' + second
    session, engine, ranked = configured_session(tmp_path, monkeypatch, source, maximum=None)

    def rank(value):
        ranked.append(value)
        letters = [char for char in value if char.isalpha()]
        cyrillic = sum('\u0400' <= char <= '\u04ff' for char in letters)
        language = 'uk' if cyrillic > len(letters) / 2 else 'en'
        return [(language, -80.), ('ru', -100.)]

    monkeypatch.setattr(language_routing, '_ranker', lambda: rank)
    previous = 0
    try:
        while (result := session.render_next()) is not None:
            span = result.selection
            expected = first_language if span.start < len(first) else next_language
            assert result.language == expected
            if span.start < len(first):
                assert span.end <= len(first), 'Wrong-voice PCM crossed the explicit clause separator'
            else:
                assert span.start >= len(first) + 1
            assert engine.calls[-1][0] == source[span.start:span.end]
            assert engine.calls[-1][1]['language'] == expected
            assert not source[previous:span.start].strip()
            previous = span.end
            session.release(completed=True)
        assert session.cursor == len(source)
    finally:
        session.close()
    assert all(len(value) <= 1200 for value in ranked)
