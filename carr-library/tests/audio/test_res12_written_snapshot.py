"""Verify the ZIP that will be exposed, not only the bytes fed to its writer."""
import hashlib
import os
import warnings
import zipfile

import pytest

from carr_library.audio import backup
from carr_library.audio.jobs import RenderCancelled, _replacement_identity
from carr_library.ui.audio_studio import StudioController


def admit(path, entries, manifest=b'{"kind":"fixture"}\n'):
    records = [{'path': name, 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
               for name, data in entries.items()]
    with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_STORED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
        archive.writestr('manifest.json', manifest)
    info = path.stat()
    return (info.st_dev, info.st_ino), records, manifest


@pytest.mark.parametrize('size', [0, 1, 23, 1024**2-1, 1024**2, 1024**2+1, 2*1024**2+1])
def test_exact(tmp_path, size):
    path = tmp_path / 'stage.zip'
    owner, records, raw = admit(path, {'studio/project.json': 'Український текст'.encode(), 'audio/cache/x.wav': b'x'*size})
    assert backup._verify_written_snapshot(path, owner, records, raw, cancelled=lambda: False) == _replacement_identity(path.stat())


@pytest.mark.parametrize('damage', ['project', 'cache', 'manifest', 'extra', 'missing', 'duplicate', 'size', 'compressed', 'crc', 'truncated'])
def test_reject_actual_archive_damage(tmp_path, damage):
    path = tmp_path / 'stage.zip'
    entries = {'studio/project.json': b'abc', 'audio/cache/x.wav': b'x'*(1024**2+1)}
    owner, records, raw = admit(path, entries)
    if damage in ('crc', 'truncated'):
        data = path.read_bytes()
        path.write_bytes(data[:-30] if damage == 'truncated' else data.replace(b'abc', b'xyz', 1))
    else:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            with zipfile.ZipFile(path, 'w', compression=zipfile.ZIP_DEFLATED if damage=='compressed' else zipfile.ZIP_STORED) as archive:
                for name, data in entries.items():
                    if damage == 'missing' and name.startswith('audio/'): continue
                    if damage == 'project' and name.startswith('studio/'): data = b'xyz'
                    if damage == 'cache' and name.startswith('audio/'): data = b'y'*len(data)
                    if damage == 'size' and name.startswith('audio/'): data += b'z'
                    archive.writestr(name, data)
                archive.writestr('manifest.json', raw.replace(b'fixture', b'changed') if damage == 'manifest' else raw)
                if damage == 'extra': archive.writestr('unregistered', b'evil')
                if damage == 'duplicate': archive.writestr('studio/project.json', b'abc')
    before = path.read_bytes()
    with pytest.raises((ValueError, zipfile.BadZipFile)):
        backup._verify_written_snapshot(path, owner, records, raw, cancelled=lambda: False)
    assert path.read_bytes() == before


def test_reject_exact_replacement(tmp_path):
    path = tmp_path / 'stage.zip'
    owner, records, raw = admit(path, {'studio/project.json': b'abc'})
    other = tmp_path / 'other.zip'
    other.write_bytes(path.read_bytes())
    os.replace(other, path)
    with pytest.raises(ValueError, match='ownership'):
        backup._verify_written_snapshot(path, owner, records, raw, cancelled=lambda: False)


@pytest.mark.parametrize('stop_at', list(range(1, 13)))
def test_stop_at_each_poll(tmp_path, stop_at):
    path = tmp_path / 'stage.zip'
    owner, records, raw = admit(path, {'studio/project.json': b'abc', 'audio/cache/x.wav': b'x'*(2*1024**2+1)})
    before = path.read_bytes()
    calls = 0

    def stop():
        nonlocal calls
        calls += 1
        return calls >= stop_at

    with pytest.raises(RenderCancelled):
        backup._verify_written_snapshot(path, owner, records, raw, cancelled=stop)
    assert path.read_bytes() == before


@pytest.fixture
def saved_project(tmp_path):
    root = tmp_path / 'audio'
    root.mkdir()
    controller = StudioController(private_root=tmp_path / 'private')
    controller.new('Український текст.\r\nEnglish text.', title='Snapshot output verification')
    controller.configure(output_dir=root)
    source = tmp_path / 'studio.json'
    controller.save(source)
    cache = root / 'cache'
    cache.mkdir()
    chunk = cache / ('a' * 64 + '.wav')
    chunk.write_bytes(b'PCM fixture' * 100000)
    return source, root, chunk


def completed_stage(tmp_path):
    stages = list(tmp_path.glob('.audio-snapshot-*'))
    if len(stages) == 1 and zipfile.is_zipfile(stages[0]):
        return stages[0]
    return None


@pytest.mark.parametrize('damage', ['project', 'cache', 'manifest', 'extra', 'missing', 'duplicate', 'truncated', 'replace'])
def test_route_rejects_mutated_completed_zip(saved_project, tmp_path, damage):
    source, root, chunk = saved_project
    original = (source.read_bytes(), chunk.read_bytes())
    target = tmp_path / 'snapshot.zip'
    injected = []

    def cancelled():
        stage = completed_stage(tmp_path)
        if stage is None or injected:
            return False
        injected.append(stage)
        if damage == 'replace':
            replacement = tmp_path / 'replacement.zip'
            replacement.write_bytes(stage.read_bytes())
            os.replace(replacement, stage)
        elif damage == 'truncated':
            stage.write_bytes(stage.read_bytes()[:-30])
        else:
            with zipfile.ZipFile(stage, 'r') as archive:
                members = [(name, archive.read(name)) for name in archive.namelist()]
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', UserWarning)
                with zipfile.ZipFile(stage, 'w') as archive:
                    for name, data in members:
                        if damage == 'missing' and name.startswith('audio/cache/'):
                            continue
                        if ((damage == 'project' and name == 'studio/project.json')
                                or (damage == 'cache' and name.startswith('audio/cache/'))
                                or (damage == 'manifest' and name == 'manifest.json')):
                            data = bytes([data[0] ^ 1]) + data[1:]
                        archive.writestr(name, data)
                    if damage == 'extra':
                        archive.writestr('unregistered', b'outside admitted inventory')
                    if damage == 'duplicate':
                        archive.writestr('studio/project.json', original[0])
        return False

    with pytest.raises((ValueError, zipfile.BadZipFile)):
        backup.backup_project(source, target, project_dir=root, cancelled=cancelled)
    assert injected and not target.exists()
    assert (source.read_bytes(), chunk.read_bytes()) == original
    assert injected[0].exists() == (damage == 'replace')


def test_route_stop_during_output_verification(saved_project, tmp_path):
    source, root, chunk = saved_project
    original = (source.read_bytes(), chunk.read_bytes())
    target = tmp_path / 'snapshot.zip'
    polls = 0

    def cancelled():
        nonlocal polls
        if completed_stage(tmp_path) is not None:
            polls += 1
        return polls >= 4

    with pytest.raises(RenderCancelled):
        backup.backup_project(source, target, project_dir=root, cancelled=cancelled)
    assert polls >= 4 and not target.exists()
    assert not list(tmp_path.glob('.audio-snapshot-*'))
    assert (source.read_bytes(), chunk.read_bytes()) == original


def test_route_clean_and_no_overwrite(saved_project, tmp_path):
    source, root, chunk = saved_project
    target = tmp_path / 'snapshot.zip'
    original = (source.read_bytes(), chunk.read_bytes())
    result = backup.backup_project(source, target, project_dir=root)
    assert result['files'] == 2
    with zipfile.ZipFile(target) as archive:
        assert archive.read('studio/project.json') == original[0]
        assert archive.read('audio/cache/' + chunk.name) == original[1]
    sealed = target.read_bytes()
    with pytest.raises(FileExistsError):
        backup.backup_project(source, target, project_dir=root)
    assert target.read_bytes() == sealed
    assert not list(tmp_path.glob('.audio-snapshot-*'))
