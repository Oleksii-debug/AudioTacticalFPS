"""Portable writer/reader compatibility and actual ZIP64 boundary regression."""
import hashlib
import io
import struct
import zipfile

import pytest
from carr_library.sync import archive as a


@pytest.mark.parametrize('count', [65534, 65535, 65536])
def test_real_zipfile_entry_count_boundary(count):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w', compression=zipfile.ZIP_STORED) as z:
        for i in range(count):
            z.writestr(f'{i:05d}', b'')
    size = stream.tell()
    stream.seek(size - 42)
    locator = stream.read(20)
    assert locator.startswith(b'PK\x06\x07') == (count > 65535)
    assert a._preflight(stream, size, lambda: False) == count
    with zipfile.ZipFile(stream) as z:
        assert len(z.infolist()) == count


@pytest.mark.parametrize('count,actual', [(65535, 2), (65535, 3), (3, 2), (2, 3)])
def test_forged_legacy_count_rejected(count, actual):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as z:
        for i in range(actual):
            z.writestr(str(i), b'')
    data = bytearray(stream.getvalue())
    struct.pack_into('<HH', data, len(data) - 14, count, count)
    with pytest.raises(ValueError):
        a._preflight(io.BytesIO(data), len(data), lambda: False)


@pytest.mark.parametrize('name', ['readme.txt', 'Книга.txt', '音声.txt', '𝄞.txt'])
@pytest.mark.parametrize('nested', [False, True])
@pytest.mark.parametrize('delta', [-1, 0, 1])
def test_pack_unpack_directory_budget(tmp_path, monkeypatch, name, nested, delta):
    source = tmp_path / 'source'
    source.mkdir()
    (source / a.INVENTORY).write_bytes(b'{}')
    parent = source / 'Матеріали' if nested else source
    parent.mkdir(exist_ok=True)
    (parent / name).write_bytes(b'content')
    entries = [a.INVENTORY, (parent / name).relative_to(source).as_posix()]
    if nested:
        entries.append('Матеріали/')
    exact = sum(46 + len(n.encode('utf-8')) for n in entries)
    monkeypatch.setattr(a, 'MAX_DIRECTORY', exact + delta)
    archive = tmp_path / 'snapshot.zip'
    if delta < 0:
        statuses = []
        with pytest.raises(ValueError, match='directory exceeds'):
            a.pack_directory(source, archive, on_status=statuses.append)
        assert not archive.exists()
        assert not statuses  # minimum metadata budget fails before writing
    else:
        result = a.pack_directory(source, archive)
        assert result['sha256'] == hashlib.sha256(archive.read_bytes()).hexdigest()
        restored = a.unpack_archive(archive, tmp_path / 'restored')
        assert (restored / entries[1]).read_bytes() == b'content'
    assert (parent / name).read_bytes() == b'content'


@pytest.mark.parametrize('delta', [-1, 0, 1])
def test_zip64_extra_fields_counted_by_exact_writer_preflight(tmp_path, monkeypatch, delta):
    source = tmp_path / 'source'; source.mkdir()
    (source / a.INVENTORY).write_bytes(b'{}')
    (source / 'data.bin').write_bytes(b'x' * 256)
    # Force the stdlib's real ZIP64 writer at small sizes, without faking
    # records or allocating gigabytes. The reader still uses actual ZIP64.
    monkeypatch.setattr(zipfile, 'ZIP64_LIMIT', 100)
    reference = tmp_path / 'reference.zip'
    a.pack_directory(source, reference)
    raw = reference.read_bytes()
    end64 = struct.unpack_from('<4sQ2H2L4Q', raw, len(raw) - 98)
    exact = end64[-2]
    minimum = sum(46 + len(n.encode()) for n in (a.INVENTORY, 'data.bin'))
    assert exact > minimum
    monkeypatch.setattr(a, 'MAX_DIRECTORY', exact + delta)
    target = tmp_path / 'target.zip'
    if delta < 0:
        with pytest.raises(ValueError, match='directory exceeds'):
            a.pack_directory(source, target)
        assert not target.exists()
    else:
        assert a.pack_directory(source, target)['files'] == 2
        restored = a.unpack_archive(target, tmp_path / 'restored')
        assert (restored / 'data.bin').read_bytes() == b'x' * 256
    assert (source / 'data.bin').read_bytes() == b'x' * 256


def test_stop_at_writer_preflight_removes_owned_output(tmp_path, monkeypatch):
    source = tmp_path / 'source'; source.mkdir()
    (source / a.INVENTORY).write_bytes(b'{}')
    (source / 'data').write_bytes(b'keep')
    target = tmp_path / 'snapshot.zip'
    original = a._preflight
    def stop_inside(stream, size, cancelled):
        return original(stream, size, lambda: True)
    monkeypatch.setattr(a, '_preflight', stop_inside)
    with pytest.raises(InterruptedError):
        a.pack_directory(source, target)
    assert not target.exists()
    assert (source / 'data').read_bytes() == b'keep'
