"""Keep live-source authority through the actual JSON checkpoint publisher.

Real source files, PCM, session completion, writer locks and JSON publication;
the existing synthetic voice is used instead of an installed speech engine.
"""
from hashlib import sha256
from pathlib import Path
import stat

import pytest

from carr_library.audio import jobs
from carr_library.operations import ResourceBroker, ResourceLimits
from carr_library.reader.live_speech import (
    SpeechPositionStore, SpeechSelection, SpeechSession, SpeechSettings,
)
from tests.reader.test_live_speech import PcmEngine


@pytest.fixture
def completed_source(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    source = tmp_path / 'retained-source.txt'
    text = 'First. Second!'
    original = text.encode('utf-8')
    source.write_bytes(original)
    expected = sha256(original).hexdigest()

    def source_authority():
        if sha256(source.read_bytes()).hexdigest() != expected:
            raise PermissionError('The selected source revision changed.')

    broker = ResourceBroker.for_app(root, limits=ResourceLimits(
        cpu_slots=1, memory_bytes=64 * 1024 ** 2))
    session = SpeechSession(root, text, SpeechSettings('fixture:voice', 'en'),
        SpeechSelection(0, len(text)), registry=PcmEngine(), broker=broker,
        temporary_parent=tmp_path, validate_source=source_authority,
        checkpoint_source=source_authority)
    try:
        first = session.checkpoint()
        store = SpeechPositionStore(root)
        before = store.path.read_bytes()
        assert first['cursor'] == 0
        rendered = session.render_next()
        session.pin_playback()
        session.release(completed=True)
        assert session.cursor == rendered.selection.end == 6
        assert session.current is None and not rendered.path.exists()
        yield session, source, store, before
    finally:
        session.close()
        assert broker.snapshot()['leases'] == []


@pytest.mark.parametrize('phase', ['encode', 'fsync', 'final_identity'])
@pytest.mark.parametrize('stopped', [False, True])
def test_source_change_inside_checkpoint_keeps_previous_cursor(
        completed_source, monkeypatch, phase, stopped):
    session, source, store, before = completed_source
    if stopped:
        session.cancel.set()
    changed = False
    replacing = False
    target_checks = 0
    stages = []
    encode = jobs._json_bytes
    fsync = jobs.os.fsync
    regular = jobs.regular_file
    replace = jobs.replace_json_file
    create = jobs.tempfile.mkstemp

    def change_source():
        nonlocal changed
        source.write_bytes(b'First. Changed!')
        changed = True

    def encoded(value):
        result = encode(value)
        if phase == 'encode' and value.get('schema') == 'carr-live-reading/1':
            change_source()
        return result

    def created(*args, **kwargs):
        result = create(*args, **kwargs)
        if kwargs.get('prefix') == '.checkpoint-':
            stages.append(Path(result[1]))
        return result

    def flushed(descriptor):
        fsync(descriptor)
        if phase == 'fsync' and stages and stat.S_ISREG(jobs.os.fstat(descriptor).st_mode):
            change_source()

    def replacing_json(*args, **kwargs):
        nonlocal replacing
        replacing = True
        try:
            return replace(*args, **kwargs)
        finally:
            replacing = False

    def checked_file(path):
        nonlocal target_checks
        result = regular(path)
        if replacing and Path(path) == store.path:
            target_checks += 1
            if phase == 'final_identity' and target_checks == 2:
                change_source()
        return result

    monkeypatch.setattr(jobs, '_json_bytes', encoded)
    monkeypatch.setattr(jobs.tempfile, 'mkstemp', created)
    monkeypatch.setattr(jobs.os, 'fsync', flushed)
    monkeypatch.setattr(jobs, 'replace_json_file', replacing_json)
    monkeypatch.setattr(jobs, 'regular_file', checked_file)
    published = []
    with pytest.raises(PermissionError, match='source revision'):
        published.append(session.checkpoint())
    assert changed and published == []
    assert store.path.read_bytes() == before
    assert store.load(session.text)['cursor'] == 0
    assert session.cursor == 6 and session.current is None
    assert session.cancel.is_set() is stopped
    assert not list(session.root.glob('.checkpoint-*'))
    if phase == 'encode':
        assert stages == []


def test_source_change_after_committed_cursor_is_not_a_false_save_failure(
        completed_source, monkeypatch):
    session, source, store, before = completed_source
    replace = jobs.replace_json_file
    published = []

    def committed(*args, **kwargs):
        result = replace(*args, **kwargs)
        source.write_bytes(b'First. Changed!')
        published.append(True)
        return result

    monkeypatch.setattr(jobs, 'replace_json_file', committed)
    result = session.checkpoint()
    assert published == [True] and result['cursor'] == 6
    assert store.path.read_bytes() != before and store.load(session.text)['cursor'] == 6
    assert not list(session.root.glob('.checkpoint-*'))
