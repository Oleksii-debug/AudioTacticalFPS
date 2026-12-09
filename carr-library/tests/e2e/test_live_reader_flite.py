"""Real local speech through retained-source reading and durable cursors.

The engine produces actual English PCM with the explicitly installed Flite
filter. Consuming a WAV below acknowledges a test consumer, not a physical
audio device, listening quality, native Windows controls or NVDA.
"""
from hashlib import sha256
import os
from pathlib import Path
import shutil
import wave

import pytest

from carr_library.application import LibraryApp
from carr_library.audio.engines import EngineUnavailable, FliteEngine, VoiceRegistry
from carr_library.operations import ResourceBroker
from carr_library.reader.live_speech import (
    SpeechPositionStore, SpeechSelection, SpeechSession, SpeechSettings, text_hash,
)
from carr_library.reader.reading_desk import ReadingDesk
from carr_library.reader.reading_state import ReadingState


@pytest.fixture
def local_voice():
    selected = os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg')
    if not selected:
        pytest.skip('An installed local FFmpeg with libflite is required.')
    engine = FliteEngine(Path(selected).resolve())
    try:
        voices = engine.voices()
    except EngineUnavailable:
        pytest.skip('The selected FFmpeg build has no local libflite voice.')
    # This explicit test choice never changes the selected voice on failure.
    voice = voices[0]
    return VoiceRegistry((engine,)), SpeechSettings(voice.id, 'en', volume=0.5)


def consume_pcm(session, source, *, completed):
    excerpt = session.render_next()
    assert excerpt is not None
    assert excerpt.text_sha256 == text_hash(source[excerpt.selection.start:excerpt.selection.end])
    assert session.pin_playback() is excerpt
    session.check_playback()
    with wave.open(str(session.playback_path), 'rb') as stream:
        assert stream.getframerate() == excerpt.sample_rate == 24000
        assert stream.getnchannels() == 1 and stream.getsampwidth() == 2
        assert stream.getnframes() == excerpt.frames > 2400
        payload = stream.readframes(excerpt.frames)
        assert len(payload) == excerpt.frames * 2 and any(payload)
    assert sha256(excerpt.path.read_bytes()).hexdigest() == excerpt.sha256
    session.release(completed=completed)
    assert not excerpt.path.exists()
    return excerpt


def test_actual_local_voice_resumes_only_completed_source_after_reopening(tmp_path, local_voice):
    registry, settings = local_voice
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Synthetic real local speech')
    original = 'First recorded sentence. Second recorded sentence!'
    imported = app.add_text(workspace, 'Synthetic source for reading', original)
    desk = ReadingDesk(app, workspace, imported['edition'])
    page = desk.page(1)
    state = ReadingState(app.root)
    bookmark = state.add_bookmark(page.location, 'Exact source before speech')
    broker = ResourceBroker.for_app(app.root)

    def unchanged_source():
        assert desk.validate(page.location) == page

    def session(start):
        return SpeechSession(app.root, page.raw_text, settings,
            SpeechSelection(start, len(page.raw_text)), registry=registry,
            location=page.location, broker=broker, validate_source=unchanged_source,
            temporary_parent=tmp_path)

    first_session = session(0)
    try:
        first = consume_pcm(first_session, original, completed=True)
        first_session.checkpoint()
        assert first_session.cursor == first.selection.end
        interrupted = consume_pcm(first_session, original, completed=False)
        first_session.checkpoint()
        # Prepared, non-silent audio is insufficient to advance the durable cursor.
        assert first_session.cursor == first.selection.end < interrupted.selection.end
    finally:
        first_session.close()
    assert not first_session.directory.exists()
    assert broker.snapshot()['leases'] == []

    saved = SpeechPositionStore(app.root).load(original, page.location)
    assert saved['cursor'] == first.selection.end
    resumed = session(saved['cursor'])
    try:
        replayed = consume_pcm(resumed, original, completed=True)
        assert replayed.selection == interrupted.selection
        assert replayed.text_sha256 == interrupted.text_sha256
        assert resumed.render_next() is None
        resumed.checkpoint()
    finally:
        resumed.close()
    assert not resumed.directory.exists()
    assert SpeechPositionStore(app.root).load(original, page.location)['cursor'] == len(original)
    assert state.resume(workspace, imported['edition']) == page.location
    assert state.bookmarks(workspace, imported['edition']) == (bookmark,)
    assert desk.page(1).raw_text == original and desk.validate(page.location) == page
    assert broker.snapshot()['leases'] == []


def test_unsupported_local_language_does_not_render_or_save_a_cursor(tmp_path, local_voice):
    registry, english = local_voice
    root = tmp_path / 'library'
    root.mkdir()
    source = 'Український текст залишається незмінним.'
    settings = SpeechSettings(english.voice, 'uk', volume=english.volume)
    broker = ResourceBroker.for_app(root)
    session = SpeechSession(root, source, settings, SpeechSelection(0, len(source)),
                            registry=registry, broker=broker, temporary_parent=tmp_path)
    try:
        with pytest.raises((ValueError, EngineUnavailable), match='language'):
            session.render_next()
        assert session.current is None and session.cursor == 0
        assert list(session.directory.iterdir()) == []
        assert SpeechPositionStore(root).load(source) is None
        assert broker.snapshot()['leases'] == []
    finally:
        session.close()
