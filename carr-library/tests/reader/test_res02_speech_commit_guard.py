"""Live cursor publication keeps its library authority until atomic commit."""
from pathlib import Path
import stat

import pytest

from carr_library.audio import jobs
from carr_library.reader import live_speech as speech
from carr_library.reader.reading_state import ReadingLocation


TEXT = 'Перший. English sentence!'
SETTINGS = speech.SpeechSettings('fixture:voice', 'uk')


def location(anchored):
    return (ReadingLocation('library', 'edition', 'revision', 'logical_segment', 1,
                            speech.text_hash(TEXT), 'a' * 64) if anchored else None)


@pytest.mark.parametrize('anchored', [False, True])
@pytest.mark.parametrize('retained', [False, True])
@pytest.mark.parametrize('phase', ['encode', 'stage', 'fsync', 'final_identity'])
def test_revoked_authority_cannot_publish_new_or_replace_saved_cursor(
        tmp_path, monkeypatch, anchored, retained, phase):
    store = speech.SpeechPositionStore(tmp_path)
    source = location(anchored)
    if retained:
        store.remember(TEXT, 2, SETTINGS, source)
    before = store.path.read_bytes() if retained else None
    revoked = False
    stages = []
    replacing = False
    target_checks = 0
    original_encode = jobs._json_bytes
    original_stage = jobs.tempfile.mkstemp
    original_sync = jobs.os.fsync
    original_replace = jobs.replace_json_file
    original_target = jobs._json_target_identity

    def guard():
        if revoked:
            raise PermissionError('Reader authority was revoked.')

    def encode(value):
        nonlocal revoked
        encoded = original_encode(value)
        if phase == 'encode' and value.get('schema') == 'carr-live-reading/1':
            revoked = True
        return encoded

    def create(*args, **kwargs):
        nonlocal revoked
        result = original_stage(*args, **kwargs)
        if kwargs.get('prefix') == '.checkpoint-':
            stages.append(Path(result[1]))
            if phase == 'stage':
                revoked = True
        return result

    def sync(fd):
        nonlocal revoked
        original_sync(fd)
        if phase == 'fsync' and stages and stat.S_ISREG(jobs.os.fstat(fd).st_mode):
            revoked = True

    def replace(*args, **kwargs):
        nonlocal replacing
        replacing = True
        try:
            return original_replace(*args, **kwargs)
        finally:
            replacing = False

    def target(path):
        nonlocal revoked, target_checks
        identity = original_target(path)
        if replacing and Path(path) == store.path:
            target_checks += 1
            if phase == 'final_identity' and target_checks == 2:
                revoked = True
        return identity

    monkeypatch.setattr(jobs, '_json_bytes', encode)
    monkeypatch.setattr(jobs.tempfile, 'mkstemp', create)
    monkeypatch.setattr(jobs.os, 'fsync', sync)
    monkeypatch.setattr(jobs, 'replace_json_file', replace)
    monkeypatch.setattr(jobs, '_json_target_identity', target)
    with pytest.raises(PermissionError, match='revoked'):
        store.remember(TEXT, 8, SETTINGS, source, guard=guard)
    assert revoked
    if retained:
        assert store.path.read_bytes() == before
        assert store.load(TEXT, source)['cursor'] == 2
    else:
        assert not store.path.exists()
    assert not list(tmp_path.glob('.checkpoint-*'))
    if phase == 'encode':
        assert stages == []


@pytest.mark.parametrize('guard', [None, False, 'invalid'])
def test_malformed_guard_does_not_acquire_writer(tmp_path, monkeypatch, guard):
    store = speech.SpeechPositionStore(tmp_path)

    def forbidden(*args, **kwargs):
        pytest.fail('A malformed authority guard must not acquire the writer.')

    monkeypatch.setattr(speech, 'exclusive_writer', forbidden)
    with pytest.raises(ValueError, match='guard'):
        store.remember(TEXT, 3, SETTINGS, guard=guard)
    assert not store.path.exists()


def test_already_revoked_authority_does_not_acquire_writer(tmp_path, monkeypatch):
    store = speech.SpeechPositionStore(tmp_path)

    def guard():
        raise PermissionError('Reader authority was revoked.')

    def forbidden(*args, **kwargs):
        pytest.fail('Revoked authority must not acquire the writer.')

    monkeypatch.setattr(speech, 'exclusive_writer', forbidden)
    with pytest.raises(PermissionError, match='revoked'):
        store.remember(TEXT, 3, SETTINGS, guard=guard)
    assert not store.path.exists()


def test_authority_revoked_during_read_stops_aggregate_processing(tmp_path, monkeypatch):
    store = speech.SpeechPositionStore(tmp_path)
    store.remember(TEXT, 2, SETTINGS)
    before = store.path.read_bytes()
    revoked = False
    late_validation = []
    original_read = store._read
    original_decode = speech.decode_positions

    def read():
        nonlocal revoked
        rows = original_read()
        revoked = True
        return rows

    def decode(raw):
        if revoked:
            late_validation.append(raw)
        return original_decode(raw)

    def guard():
        if revoked:
            raise PermissionError('Reader authority was revoked.')

    monkeypatch.setattr(store, '_read', read)
    monkeypatch.setattr(speech, 'decode_positions', decode)
    with pytest.raises(PermissionError, match='revoked'):
        store.remember(TEXT, 8, SETTINGS, guard=guard)
    assert late_validation == []
    assert store.path.read_bytes() == before


def test_successful_commit_is_not_reported_as_failed_after_revocation(tmp_path, monkeypatch):
    store = speech.SpeechPositionStore(tmp_path)
    revoked = False
    original_replace = jobs.replace_json_file

    def replace(*args, **kwargs):
        nonlocal revoked
        result = original_replace(*args, **kwargs)
        revoked = True
        return result

    def guard():
        if revoked:
            raise PermissionError('Reader authority was revoked after commit.')

    monkeypatch.setattr(jobs, 'replace_json_file', replace)
    assert store.remember(TEXT, 8, SETTINGS, guard=guard)['cursor'] == 8
    assert revoked
    assert store.load(TEXT)['cursor'] == 8
    assert not list(tmp_path.glob('.checkpoint-*'))


@pytest.mark.parametrize('anchored', [False, True])
def test_normal_stop_still_saves_the_last_completed_cursor(tmp_path, anchored):
    from carr_library.audio.engines import Voice
    from carr_library.audio.ffmpeg import silence

    class PcmVoice:
        def voices(self, *, cancelled):
            cancelled()
            return (Voice('fixture:voice', 'Synthetic PCM', ('uk',), 'fixture'),)

        def cache_identity(self, voice, *, cancelled):
            cancelled()
            return {'engine': 'fixture', 'revision': 'one', 'voice': voice}

        def synthesize(self, text, output, *, cancelled, **settings):
            cancelled()
            silence(output, 80, sample_rate=8000)
            return output

    source = location(anchored)
    session = speech.SpeechSession(tmp_path, TEXT, SETTINGS,
        speech.SpeechSelection(0, len(TEXT)), location=source, registry=PcmVoice())
    try:
        utterance = session.render_next()
        session.pin_playback()
        session.release(completed=True)
        session.cancel.set()
        row = session.checkpoint()
        assert row['cursor'] == utterance.selection.end
        assert 0 < row['cursor'] < len(TEXT)
        assert speech.SpeechPositionStore(tmp_path).load(TEXT, source)['cursor'] == row['cursor']
    finally:
        session.close()
