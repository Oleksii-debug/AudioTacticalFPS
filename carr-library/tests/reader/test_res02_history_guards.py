import json
from hashlib import sha256
import pytest
from carr_library.reader import legacy_reading as history


def session_bytes(seconds):
    text = 'Замок і замо́к. Chapter 12 — 2026.'
    document = dict(schema='carr.reading-copy.v1', title='Книга', source_text=text,
                    source_sha256=sha256(text.encode('utf-8')).hexdigest(), edits=[], revision=0)
    return json.dumps(dict(schema='carr.reader-session.v1', document=document,
                           voice_id='historic-voice', rate=0, volume=80, cursor=3,
                           audio_seconds=seconds), ensure_ascii=False).encode('utf-8')


@pytest.mark.parametrize('seconds', [10**400, -(10**400), 10**1000, -1, 31_536_001,
                                     float('inf'), float('-inf'), float('nan'), True, '1'])
def test_invalid_audio_position(seconds):
    with pytest.raises(ValueError):
        history.decode_snapshot(session_bytes(seconds))


@pytest.mark.parametrize('seconds', [0, 0.125, 31_536_000, 31_535_999.5])
def test_valid_session_keeps_exact_source(seconds):
    raw = session_bytes(seconds)
    snapshot = history.decode_snapshot(raw)
    assert snapshot.raw == raw
    assert snapshot.archive_sha256 == sha256(raw).hexdigest()
    assert snapshot.text == 'Замок і замо́к. Chapter 12 — 2026.'
    assert snapshot.session.audio_seconds == seconds
    assert snapshot.session.voice_id == 'historic-voice'


@pytest.mark.parametrize('present', [False, True])
def test_cancelled_empty_session_inventory(tmp_path, present):
    if present:
        (tmp_path / history.SESSION_DIRECTORY).mkdir(parents=True)
    with pytest.raises(InterruptedError):
        history.session_paths(tmp_path, cancelled=lambda: True)


@pytest.mark.parametrize('present', [False, True])
def test_cancel_at_inventory_presence_boundary(tmp_path, monkeypatch, present):
    directory = tmp_path / history.SESSION_DIRECTORY
    if present:
        directory.mkdir(parents=True)
    old = history.optional_present
    stopped = False
    def presence(path):
        nonlocal stopped
        result = old(path)
        if path == directory:
            stopped = True
        return result
    monkeypatch.setattr(history, 'optional_present', presence)
    with pytest.raises(InterruptedError):
        history.session_paths(tmp_path, cancelled=lambda: stopped)


def test_cancel_after_final_session_entry(tmp_path, monkeypatch):
    directory = tmp_path / history.SESSION_DIRECTORY
    directory.mkdir(parents=True)
    target = directory / ('a' * 64 + '.reader.json')
    target.write_bytes(session_bytes(0))
    stopped = False
    old = history.regular
    def checked(path, **kwargs):
        nonlocal stopped
        result = old(path, **kwargs)
        if path == target:
            stopped = True
        return result
    monkeypatch.setattr(history, 'regular', checked)
    with pytest.raises(InterruptedError):
        history.session_paths(tmp_path, cancelled=lambda: stopped)
    assert target.read_bytes() == session_bytes(0)


def test_session_inventory_accepts_only_retained_session(tmp_path):
    directory = tmp_path / history.SESSION_DIRECTORY
    directory.mkdir(parents=True)
    target = directory / ('a' * 64 + '.reader.json')
    target.write_bytes(session_bytes(0))
    (directory / ('.' + 'a' * 64 + '.lock')).touch()
    assert history.session_paths(tmp_path) == (target,)
