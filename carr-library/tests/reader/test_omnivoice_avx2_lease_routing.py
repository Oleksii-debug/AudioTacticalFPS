"""Canonical language boundaries and cache refusal retain the actual speech lease.

The engine writes only the existing tiny generated PCM fixture. No native
voice, model, cloning, listening or physical playback result is asserted.
"""
from types import SimpleNamespace

import pytest

from carr_library.audio.engines import VoiceRegistry
from carr_library.reader import language_routing
from carr_library.reader.live_speech import SpeechSelection, SpeechSession, SpeechSettings
from tests.audio.test_omnivoice_avx2_handoff import AdmittedEngine, broker_for


def routed_session(tmp_path, monkeypatch, source):
    root = tmp_path / 'library'
    root.mkdir()
    ranked = []

    def rank(value):
        ranked.append(value)
        language = 'uk' if any('\u0400' <= char <= '\u04ff' for char in value) else 'en'
        return [(language, -80.), ('ru', -100.)]

    monkeypatch.setattr(language_routing, '_ranker', lambda: rank)
    engine = AdmittedEngine(SimpleNamespace(library_root=root))
    registry = VoiceRegistry((engine,))
    broker = broker_for(root)
    session = SpeechSession(root, source, SpeechSettings('fixture:installed', 'en'),
        SpeechSelection(0, len(source)), registry=registry, broker=broker,
        language_voices=(SpeechSettings('fixture:installed', 'uk'),),
        temporary_parent=tmp_path)
    return session, engine, broker, ranked


def assert_completed_source(session, engine, broker, source, first, *, retry_first):
    parts, previous = [], 0
    while (result := session.render_next()) is not None:
        span = result.selection
        excerpt = source[span.start:span.end]
        expected = 'uk' if span.start < len(first) else 'en'
        assert 0 < span.end - span.start <= 400
        assert result.language == expected
        assert engine.calls[-1][:3] == (excerpt, 'fixture:installed', expected)
        assert not source[previous:span.start].strip()
        if expected == 'uk':
            assert span.end <= len(first)
        else:
            assert excerpt == 'Yes.' and span.start >= len(first)
        assert broker.snapshot()['leases'] == []
        held = engine.received[-1]
        assert held.broker is broker
        assert held.request.cpu_slots == 2
        assert held.request.memory_bytes == broker.limits.memory_bytes
        if retry_first and not parts:
            calls, old_cursor = len(engine.received), session.cursor
            session.release(completed=False)
            assert session.cursor == old_cursor == 0
            repeated = session.render_next()
            assert repeated.selection == span and repeated.language == expected
            assert repeated.path != result.path
            assert len(engine.received) == calls + 1 and engine.received[-1] is not held
            assert engine.calls[-1][:3] == (excerpt, 'fixture:installed', expected)
            assert broker.snapshot()['leases'] == []
        parts.append(excerpt)
        previous = span.end
        session.release(completed=True)
    assert session.cursor == len(source)
    assert ''.join(''.join(parts).split()) == ''.join(source.split())
    assert session.text == source
    assert len({id(lease) for lease in engine.received}) == len(engine.received)
    assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('ending', ['так!»', '.' + '”' * 1300],
                         ids=['sentence-close', 'closers-cross-reader-cap'])
def test_long_language_route_and_uncompleted_retry_keep_exact_source_and_real_lease(
        tmp_path, monkeypatch, ending):
    first = 'Український ' * 100 + ending
    source = first + ' Yes.'
    session, engine, broker, ranked = routed_session(tmp_path, monkeypatch, source)
    try:
        assert_completed_source(session, engine, broker, source, first, retry_first=True)
    finally:
        session.close()
    assert len(ranked) == 1 and len(ranked[0]) <= 1200


@pytest.mark.parametrize('separator', ['\r\n', '\u2028'], ids=['crlf', 'unicode-line-separator'])
def test_real_lease_forwarding_does_not_keep_ukrainian_route_past_original_newline_boundary(
        tmp_path, monkeypatch, separator):
    first = 'Український ' * 100
    assert len(first) == 1200
    source = first + separator + 'Yes.'
    session, engine, broker, ranked = routed_session(tmp_path, monkeypatch, source)
    try:
        assert_completed_source(session, engine, broker, source, first, retry_first=False)
    finally:
        session.close()
    assert len(ranked) == 1


def test_first_admitted_engine_error_releases_lease_without_advancing_source_or_retrying(
        tmp_path, monkeypatch):
    source = 'Український голос зберігає точний текст.'
    session, engine, broker, _ = routed_session(tmp_path, monkeypatch, source)
    first = RuntimeError('The explicitly selected inert voice refused.')

    def refuse():
        assert broker.snapshot()['leases'] == [engine.received[0].record]
        raise first

    engine.hook = refuse
    try:
        with pytest.raises(RuntimeError) as raised:
            session.render_next()
        assert raised.value is first
        assert len(engine.received) == 1 and engine.calls == []
        assert session.cursor == 0 and session.current is None
        assert not list(session.directory.glob('*.wav'))
        assert session.text == source and broker.snapshot()['leases'] == []
    finally:
        session.close()


def test_changed_saved_voice_cache_identity_refuses_before_another_speech_lease(
        tmp_path, monkeypatch):
    source = 'Українське перше речення. Українське друге речення.'
    session, engine, broker, _ = routed_session(tmp_path, monkeypatch, source)
    try:
        first = session.render_next()
        session.release(completed=True)
        cursor = session.cursor
        assert cursor == first.selection.end and len(engine.received) == 1
        engine.revision = 'fixture-changed-after-first-segment'
        with pytest.raises(ValueError, match='voice/runtime changed'):
            session.render_next()
        assert session.cursor == cursor and session.current is None
        assert len(engine.received) == 1 and len(engine.calls) == 1
        assert session.text == source and broker.snapshot()['leases'] == []
    finally:
        session.close()
