"""Imported exact source -> local speech -> durable source-bound reading resume.

Runs the installed Flite/FFmpeg adapter and real SQLite/filesystem publishers.
Completion is explicitly acknowledged by the test; no physical playback,
Windows SAPI, keyboard, NVDA or acoustic-quality acceptance is implied.
"""
from hashlib import sha256
import wave

import pytest

from carr_library.application import LibraryApp
from carr_library.audio.engines import VoiceRegistry
from carr_library.reader.live_speech import (
    SpeechPositionStore, SpeechSelection, SpeechSession, SpeechSettings,
    select_range,
)
from carr_library.reader.reading_desk import ReadingDesk
from carr_library.reader.reading_state import ReadingState
from carr_library.reader.speech_normalization import SpeechOptions, prepare_speech
from tests.audio.test_engines import local_flite


def assert_real_pcm(excerpt):
    payload = excerpt.path.read_bytes()
    assert sha256(payload).hexdigest() == excerpt.sha256
    with wave.open(str(excerpt.path), 'rb') as stream:
        assert stream.getframerate() == excerpt.sample_rate == 24000
        assert stream.getnframes() == excerpt.frames > 2400
        assert any(stream.readframes(excerpt.frames))


def test_imported_source_local_speech_bookmark_and_reopened_exact_cursor(tmp_path):
    engine = local_flite()
    voice = engine.voices()[0]
    registry = VoiceRegistry((engine,))
    settings = SpeechSettings(voice.id, 'en', volume=1)

    app = LibraryApp(tmp_path / 'Читальна бібліотека')
    workspace = app.create_workspace('Source and speech resume')
    source = tmp_path / 'Exact source.txt'
    text = 'First 21 kg.\r\nSecond exact sentence!'
    original = text.encode('utf-8')
    source.write_bytes(original)
    imported = app.import_file(workspace, source, title='Контрольна книжка',
                               authors=('Synthetic Author',))
    assert imported['state'] == 'complete', imported
    retained = app.assets.resolve(imported['asset'])
    assert retained.read_bytes() == original

    desk = ReadingDesk(app, workspace, imported['edition'])
    page = desk.page(1)
    assert page.raw_text == text and page.verified
    selected = select_range(page.raw_text, 'page')
    reading = ReadingState(app.root)
    bookmark = reading.add_bookmark(page.location, 'Точний початок')

    # Speech expansions are a separate derivative; source offsets remain tied
    # to the imported bytes and cannot resume against the expanded text.
    preview = prepare_speech(text, SpeechOptions(mode='speech', locale='en-US',
                                               numbers=True, units=True))
    assert preview.text == 'First twenty-one kilograms.\r\nSecond exact sentence!'
    with pytest.raises(ValueError, match='immutable source location'):
        SpeechSession(app.root, preview.text, settings,
            SpeechSelection(0, len(preview.text)), location=page.location,
            registry=registry, temporary_parent=tmp_path)

    def current_source():
        assert desk.validate(page.location) == page

    session = SpeechSession(app.root, text, settings, selected, location=page.location,
        registry=registry, guard=current_source, validate_source=current_source,
        temporary_parent=tmp_path)
    try:
        first = session.render_next()
        assert text[first.selection.start:first.selection.end] == 'First 21 kg.'
        assert_real_pcm(first)
        assert session.pin_playback() == first
        session.check_playback()
        session.release(completed=True)
        saved = session.checkpoint()
        assert saved['cursor'] == len('First 21 kg.')
        assert not first.path.exists()
    finally:
        session.close()

    source.unlink()  # Reopening now depends on the retained original alone.
    reopened = LibraryApp(app.root)
    resumed_desk = ReadingDesk(reopened, workspace, imported['edition'])
    resumed_page = resumed_desk.validate(ReadingState(reopened.root).resume(
        workspace, imported['edition']))
    assert resumed_page == page
    assert ReadingState(reopened.root).bookmarks(workspace, imported['edition']) == (bookmark,)
    positions = SpeechPositionStore(reopened.root)
    resumed = positions.load(text, page.location)
    assert resumed == saved
    assert positions.load(preview.text, page.location) is None

    def resumed_source():
        assert resumed_desk.validate(page.location) == page

    continuing = SpeechSession(reopened.root, text, settings,
        SpeechSelection(resumed['cursor'], len(text)), location=page.location,
        registry=registry, guard=resumed_source, validate_source=resumed_source,
        temporary_parent=tmp_path)
    try:
        second = continuing.render_next()
        assert text[second.selection.start:second.selection.end] == 'Second exact sentence!'
        assert_real_pcm(second)
        assert continuing.pin_playback() == second
        continuing.check_playback()
        continuing.release(completed=True)
        assert continuing.checkpoint()['cursor'] == len(text)
        assert continuing.render_next() is None
        assert not second.path.exists()
    finally:
        continuing.close()
    assert positions.load(text, page.location)['cursor'] == len(text)
    assert retained.read_bytes() == original
    assert app._selections == reopened._selections == {}
