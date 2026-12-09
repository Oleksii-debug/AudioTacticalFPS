"""Bounded cancellation for real local and ZIP snapshot metadata streams."""
from contextlib import contextmanager
import hashlib
import json
import zipfile

import pytest

from carr_library.audio import backup, jobs


@pytest.mark.parametrize('padding', [0, 13, 4096, 4097, 8195])
@pytest.mark.parametrize('with_digest', [False, True])
def test_local_metadata_reads_are_bounded(tmp_path, monkeypatch, padding, with_digest):
    monkeypatch.setattr(backup, 'BLOCK', 4096)
    expected = {'title': 'Український текст', 'padding': 'x' * padding}
    raw = json.dumps(expected, ensure_ascii=False).encode('utf-8')
    path = tmp_path / 'project.json'
    path.write_bytes(raw)
    reads = []
    real_reader = backup.verified_reader

    @contextmanager
    def monitored(*args, **kwargs):
        with real_reader(*args, **kwargs) as stream:
            class Reader:
                def read(self, size):
                    reads.append(size)
                    return stream.read(size)
            yield Reader()

    monkeypatch.setattr(backup, 'verified_reader', monitored)
    digest = hashlib.sha256(raw).hexdigest() if with_digest else None
    assert backup._read_json(path, expected_sha256=digest) == expected
    assert max(reads) <= backup.BLOCK
    assert reads[-1] == 1
    assert path.read_bytes() == raw


@pytest.mark.parametrize('stop_after', [0, 1, 2, 3])
def test_local_metadata_stop_during_read(tmp_path, monkeypatch, stop_after):
    monkeypatch.setattr(backup, 'BLOCK', 4096)
    raw = json.dumps({'padding': 'x' * 17000}).encode('utf-8')
    path = tmp_path / 'project.json'
    path.write_bytes(raw)
    read_sizes = []
    real_reader = backup.verified_reader

    @contextmanager
    def monitored(*args, **kwargs):
        with real_reader(*args, **kwargs) as stream:
            class Reader:
                def read(self, size):
                    data = stream.read(size)
                    read_sizes.append(len(data))
                    return data
            yield Reader()

    monkeypatch.setattr(backup, 'verified_reader', monitored)
    with pytest.raises(jobs.RenderCancelled):
        backup._read_json(path, cancelled=lambda: len(read_sizes) >= stop_after)
    assert len(read_sizes) == stop_after
    assert sum(read_sizes) <= backup.BLOCK * stop_after
    assert path.read_bytes() == raw


@pytest.mark.parametrize('change', ['digest', 'identity', 'budget', 'syntax'])
def test_local_metadata_preserves_existing_admission(tmp_path, change):
    path = tmp_path / 'project.json'
    raw = b'{"key":1}' if change != 'syntax' else b'{"key":1,"key":2}'
    path.write_bytes(raw)
    kwargs = {}
    if change == 'digest':
        kwargs['expected_sha256'] = '0' * 64
    elif change == 'identity':
        kwargs['expected_identity'] = (0, 0, 0, 0, 0)
    elif change == 'budget':
        kwargs['budget'] = len(raw) - 1
    with pytest.raises(ValueError):
        backup._read_json(path, **kwargs)
    assert path.read_bytes() == raw


def _archive(path, compression, padding):
    payload = b'{}'
    manifest = {'kind': 'audio-studio-snapshot', 'version': 1, 'project_id': 'a' * 32,
                'files': [{'path': 'studio/project.json', 'size': len(payload),
                           'sha256': hashlib.sha256(payload).hexdigest()}],
                'total_bytes': len(payload), 'include_cache': False, 'include_audio': False,
                'limitations': ['Українська мова ' + 'x' * padding]}
    with zipfile.ZipFile(path, 'w', compression=compression) as archive:
        archive.writestr('studio/project.json', payload)
        archive.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False).encode('utf-8'))
    return manifest


@pytest.mark.parametrize('compression', [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
@pytest.mark.parametrize('padding', [0, 4096, 12000])
def test_archive_metadata_reads_are_bounded(tmp_path, monkeypatch, compression, padding):
    monkeypatch.setattr(backup, 'BLOCK', 4096)
    path = tmp_path / 'snapshot.zip'
    expected = _archive(path, compression, padding)
    before = path.read_bytes()
    sizes = []
    real_read = zipfile.ZipExtFile.read

    def monitored(self, n=-1):
        if self.name == 'manifest.json':
            sizes.append(n)
        return real_read(self, n)

    monkeypatch.setattr(zipfile.ZipExtFile, 'read', monitored)
    with zipfile.ZipFile(path) as archive:
        manifest, records = backup._archive_manifest(archive, byte_budget=100, file_budget=4)
    assert manifest == expected
    assert set(records) == {'studio/project.json'}
    assert all(0 < n <= backup.BLOCK for n in sizes)
    assert sizes[-1] == 1
    assert path.read_bytes() == before


@pytest.mark.parametrize('compression', [zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED])
@pytest.mark.parametrize('stop_after', [1, 2, 3])
def test_archive_metadata_stop_is_not_deferred_to_end(tmp_path, monkeypatch, compression, stop_after):
    monkeypatch.setattr(backup, 'BLOCK', 4096)
    path = tmp_path / 'snapshot.zip'
    _archive(path, compression, 17000)
    before = path.read_bytes()
    consumed = []
    real_read = zipfile.ZipExtFile.read

    def monitored(self, n=-1):
        data = real_read(self, n)
        if self.name == 'manifest.json':
            consumed.append(len(data))
        return data

    monkeypatch.setattr(zipfile.ZipExtFile, 'read', monitored)
    with zipfile.ZipFile(path) as archive, pytest.raises(jobs.RenderCancelled):
        backup._archive_manifest(archive, byte_budget=100, file_budget=4,
                                 cancelled=lambda: len(consumed) >= stop_after)
    assert len(consumed) == stop_after
    assert sum(consumed) <= backup.BLOCK * stop_after
    assert path.read_bytes() == before


@pytest.mark.parametrize('location', ['before', 'after'])
def test_local_stop_around_decode(tmp_path, monkeypatch, location):
    raw = b'{"key":1}'
    path = tmp_path / 'project.json'
    path.write_bytes(raw)
    stopped = location == 'before'
    decoded = []
    real_decode = backup.decode_json

    def decode(text):
        nonlocal stopped
        decoded.append(text)
        stopped = True
        return real_decode(text)

    monkeypatch.setattr(backup, 'decode_json', decode)
    with pytest.raises(jobs.RenderCancelled):
        backup._read_json(path, cancelled=lambda: stopped)
    assert len(decoded) == (location == 'after')
    assert path.read_bytes() == raw
