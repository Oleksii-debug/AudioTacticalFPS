"""Exercise the shared external Studio save method and native no-clobber publisher."""
import os
from pathlib import Path
import stat
from threading import Event
from types import SimpleNamespace

import pytest
from carr_library.ui import audio_studio


def save(tmp_path, *, cancelled=lambda: False):
    private = tmp_path / 'private'
    private.mkdir(exist_ok=True)
    target = tmp_path / 'Сцена.json'
    studio = SimpleNamespace(private_root=private)
    audio_studio.StudioController._write_checked(studio, target, 'Діалог\r\nReaction', None,
                                                cancelled=cancelled)
    return target


@pytest.mark.parametrize('boundary', ['entry', 'first_destination', 'final_destination', 'native_flush'])
def test_cancelled_new_external_save_never_publishes(tmp_path, monkeypatch, boundary):
    stopped = Event()
    destination = audio_studio._destination
    visits = 0
    def inspect(*args, **kwargs):
        nonlocal visits
        result = destination(*args, **kwargs)
        visits += 1
        if boundary == 'first_destination' and visits == 1:
            stopped.set()
        if boundary == 'final_destination' and visits == 2:
            stopped.set()
        return result
    monkeypatch.setattr(audio_studio, '_destination', inspect)
    if boundary == 'entry':
        stopped.set()
    if boundary == 'native_flush':
        publish = audio_studio.publish_noreplace
        def flush_stop(source, destination, **kwargs):
            real = os.fsync
            def fsync(fd):
                real(fd)
                if stat.S_ISREG(os.fstat(fd).st_mode):
                    stopped.set()
            with monkeypatch.context() as m:
                m.setattr(os, 'fsync', fsync)
                return publish(source, destination, **kwargs)
        monkeypatch.setattr(audio_studio, 'publish_noreplace', flush_stop)
    with pytest.raises(TimeoutError):
        save(tmp_path, cancelled=stopped.is_set)
    assert not (tmp_path / 'Сцена.json').exists()
    assert not list(tmp_path.glob('.audio-save-*'))
    if boundary == 'entry':
        assert visits == 0
    if boundary == 'first_destination':
        assert visits == 1


def test_new_external_save_never_reads_unapproved_existing_file(tmp_path, monkeypatch):
    foreign = tmp_path / 'Сцена.json'
    foreign.write_bytes(b'other writer')
    from carr_library.research import export_file
    def no_read(*args, **kwargs):
        pytest.fail('A create-only save must not read the unapproved destination')
    monkeypatch.setattr(export_file, '_content_fingerprint', no_read)
    with pytest.raises(FileExistsError):
        save(tmp_path)
    assert foreign.read_bytes() == b'other writer'


def test_late_collision_during_native_flush_preserves_foreign_bytes(tmp_path, monkeypatch):
    foreign = tmp_path / 'Сцена.json'
    publish = audio_studio.publish_noreplace
    def collision(source, target, **kwargs):
        real = os.fsync
        def fsync(fd):
            real(fd)
            if stat.S_ISREG(os.fstat(fd).st_mode):
                foreign.write_bytes(b'late writer')
        with monkeypatch.context() as m:
            m.setattr(os, 'fsync', fsync)
            return publish(source, target, **kwargs)
    monkeypatch.setattr(audio_studio, 'publish_noreplace', collision)
    with pytest.raises(FileExistsError):
        save(tmp_path)
    assert foreign.read_bytes() == b'late writer'
    assert not list(tmp_path.glob('.audio-save-*'))


def test_external_save_success_keeps_unicode_and_crlf(tmp_path):
    target = save(tmp_path)
    assert target.read_bytes() == 'Діалог\r\nReaction'.encode()
    assert target.stat().st_nlink == 1
    assert not list(tmp_path.glob('.audio-save-*'))
