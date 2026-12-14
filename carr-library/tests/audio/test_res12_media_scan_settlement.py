"""Preserve primary media scan failures and resume an actual saved conversion."""
from hashlib import sha256
import os
from pathlib import Path
import struct
import threading
import wave

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import media_backup, media_worker
from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio.media_types import ConversionAllowance, ConversionPreset, MediaChoice
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.operations.broker import ResourceBroker
from carr_library.operations.models import ResourceLimits


def inventory(root):
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


@pytest.mark.parametrize('scan_kind', ['inventory', 'job_rescan'])
@pytest.mark.parametrize('failure', ['stop', 'read', 'close_only'])
def test_backup_media_scan_preserves_primary_and_partial_resume(tmp_path, monkeypatch, scan_kind, failure):
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Synthetic media snapshot')
    ffmpeg = resolve_ffmpeg()
    assert ffmpeg is not None, 'The actual media recovery regression requires FFmpeg.'
    broker = ResourceBroker.for_app(app.root, limits=ResourceLimits(
        cpu_slots=2, memory_bytes=1024**3, disk_bytes=128 * 1024**2, min_free_disk_bytes=0))
    service = MediaConversionService(app.root, ffmpeg=ffmpeg, broker=broker)
    originals = []
    for index in range(2):
        path = tmp_path / ('Оригінал Ω ' + str(index) + '.wav')
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((1, 2, 24000, 0, 'NONE', 'PCM'))
            stream.writeframes(struct.pack('<h', 1000 + index) * 4800)
        originals.append(path)
    choices = [MediaChoice(row, row.streams[0].index, ConversionPreset())
               for row in service.inspect(originals)]
    identity = service.prepare(choices, title='Черга Україна Ω',
        allowance=ConversionAllowance(disk_bytes=32 * 1024**2))
    stop = threading.Event()
    with pytest.raises(InterruptedError):
        service.run(identity, cancelled=stop.is_set,
            progress=lambda done, total, state: stop.set() if done == 1 else None)
    summary = service.verify(identity)
    assert summary['completed'] == 1
    job = service.root / identity
    first_path = job / 'results/000001' / summary['outputs'][0]['path']
    first_bytes = first_path.read_bytes()
    before = {p.relative_to(app.root).as_posix(): sha256(p.read_bytes()).hexdigest()
              for p in media_backup.state_paths(app.root)}
    for path in originals:
        path.unlink()
    old_archive = tmp_path / 'old-backup'
    old_receipt = create_backup(app, old_archive)
    verify_backup(old_archive, old_receipt)
    old_hashes = inventory(old_archive)
    original_scandir = os.scandir
    primary = OSError(5, 'Primary retained media scan read failure')
    cleanup = OSError(13, 'Secondary media scan close failure')
    active, closed, stopped = [], [], []
    function = 'state_paths' if scan_kind == 'inventory' else '_job_ids'
    actual = getattr(media_backup, function)

    def observed(*args, **kwargs):
        active.append(True)
        try:
            return actual(*args, **kwargs)
        finally:
            active.pop()

    class Scan:
        def __init__(self, path):
            self.reader = original_scandir(path)

        def __iter__(self):
            return self

        def __next__(self):
            if failure == 'read':
                raise primary
            entry = next(self.reader)
            if failure == 'stop':
                stopped.append(True)
            return entry

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self.close()

        def close(self):
            self.reader.close()
            closed.append(True)
            raise cleanup

    def scandir(path):
        if active and isinstance(path, (str, Path)) and Path(path) == service.root:
            return Scan(path)
        return original_scandir(path)

    with monkeypatch.context() as faults:
        faults.setattr(media_backup, function, observed)
        faults.setattr(media_backup.os, 'scandir', scandir)
        expected = InterruptedError if failure == 'stop' else OSError
        with pytest.raises(expected) as caught:
            create_backup(app, tmp_path / 'interrupted', cancelled=lambda: bool(stopped))
        if failure == 'stop':
            assert type(caught.value) is InterruptedError
        elif failure == 'read':
            assert caught.value is primary
        else:
            assert caught.value is cleanup
        if failure != 'close_only':
            assert any('close also failed (errno=13)' in note for note in getattr(caught.value, '__notes__', []))
    assert closed == [True]
    assert not (tmp_path / 'interrupted').exists()
    assert inventory(old_archive) == old_hashes
    assert {p.relative_to(app.root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in media_backup.state_paths(app.root)} == before
    retry = tmp_path / 'retry'
    receipt = create_backup(app, retry)
    verify_backup(retry, receipt)
    restored = restore_backup(retry, tmp_path / 'restored', receipt)
    replay = MediaConversionService(restored, ffmpeg=ffmpeg)
    assert replay.verify(identity) == summary
    output = replay.root / identity / 'results/000001' / summary['outputs'][0]['path']
    inode = output.stat().st_ino
    called = []
    convert = media_worker.convert_item

    def observed_convert(job, definition, row, *args, **kwargs):
        called.append(row['index'])
        return convert(job, definition, row, *args, **kwargs)

    monkeypatch.setattr(media_worker, 'convert_item', observed_convert)
    assert replay.run(identity)['completed'] == 2
    assert called == [2]
    assert output.read_bytes() == first_bytes and output.stat().st_ino == inode
