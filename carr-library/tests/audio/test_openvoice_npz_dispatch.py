"""Cross-decoder NPZ admission and canonical numeric-array compatibility."""
from hashlib import sha256
from io import BytesIO
from struct import pack
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

import pytest
from carr_library.audio.openvoice_npz import check_embedding


COMPRESSIONS = [ZIP_STORED, ZIP_DEFLATED]
VERSION_DTYPES = ['|i1', '|u1'] + [
    endian + kind + str(width)
    for width in (2, 4, 8) for kind in ('i', 'u') for endian in ('<', '>')
]
SPEAKER_DTYPES = VERSION_DTYPES + [
    endian + 'f' + str(width) for width in (2, 4, 8) for endian in ('<', '>')
]
PREFIXES = [b'MZ', b'\x00', b'\x93NUMPY', b'\x93NUMPY\x01\x00',
            b'PK\x07\x08', b'PK\x01\x02', b'\x80\x04', b'#!/bin/sh\n',
            b'\xef\xbb\xbf', b'RIFF', 'Голос'.encode('utf-8'), b'\xff' * 64]


def _npy(dtype, shape, raw):
    header = repr(dict(descr=dtype, fortran_order=False, shape=shape)).encode('ascii')
    header += b' ' * (-(10 + len(header) + 1) % 64) + b'\n'
    return b'\x93NUMPY\x01\x00' + pack('<H', len(header)) + header + raw


def _archive(path, version, speaker, compression, *, prefix=b'', extras=None):
    payload = BytesIO()
    with ZipFile(payload, 'w', compression=compression) as archive:
        archive.writestr('version.npy', version)
        archive.writestr('speaker.npy', speaker)
        for name, value in (extras or {}).items():
            archive.writestr(name, value)
    path.write_bytes(prefix + payload.getvalue())
    return sha256(path.read_bytes()).hexdigest()


def _canonical(shape=()):
    return _npy('<i4', shape, pack('<i', 1)), _npy('<f4', (1, 256, 1), pack('<256f', *([1.] * 256)))


def _load_profile(path, np):
    # The pinned KX-47 load_profile contract: blob 5971ded14021b9d0a8cbef3dc5b296176f319007.
    with np.load(path, allow_pickle=False) as profile:
        if int(profile['version'].item()) not in (1, 2):
            raise ValueError('Невідома версія профілю.')
        value = profile['speaker'].astype(np.float32, copy=True)
    if value.shape != (1, 256, 1) or not np.isfinite(value).all() or np.linalg.norm(value) < 1e-7:
        raise ValueError('Профіль голосу пошкоджений.')
    return value


def _encode(array, np, version=(1, 0)):
    data = BytesIO()
    np.lib.format.write_array(data, array, version=version, allow_pickle=False)
    return data.getvalue()


@pytest.mark.parametrize('compression', COMPRESSIONS)
@pytest.mark.parametrize('shape', [(), (1,)])
@pytest.mark.parametrize('prefix', PREFIXES)
def test_zip_reader_accepts_prefix_but_npz_admission_refuses(tmp_path, compression, shape, prefix):
    path = tmp_path / 'Голос.npz'
    version, speaker = _canonical(shape)
    checksum = _archive(path, version, speaker, compression, prefix=prefix)
    with ZipFile(path) as archive:
        assert archive.read('version.npy') == version
        assert archive.read('speaker.npy') == speaker
    # The production admission must reject before any profile can be registered.
    with pytest.raises(ValueError):
        check_embedding(path, checksum)


@pytest.mark.parametrize('compression', COMPRESSIONS)
@pytest.mark.parametrize('prefix', PREFIXES)
def test_pinned_numpy_loader_refuses_non_npz_magic(tmp_path, compression, prefix):
    np = pytest.importorskip('numpy')
    path = tmp_path / 'Голос.npz'
    _archive(path, *_canonical(), compression, prefix=prefix)
    with pytest.raises((ValueError, EOFError)):
        _load_profile(path, np)


@pytest.mark.parametrize('compression', COMPRESSIONS)
@pytest.mark.parametrize('shape', [(), (1,)])
@pytest.mark.parametrize('schema', [1, 2])
@pytest.mark.parametrize('dtype', VERSION_DTYPES)
def test_canonical_integer_version_compatibility(tmp_path, compression, shape, schema, dtype):
    np = pytest.importorskip('numpy')
    path = tmp_path / 'version.npz'
    version = _encode(np.array(schema, dtype=dtype).reshape(shape), np)
    checksum = _archive(path, version, _canonical()[1], compression)
    check_embedding(path, checksum)
    np.testing.assert_array_equal(_load_profile(path, np), np.ones((1, 256, 1), dtype=np.float32))


@pytest.mark.parametrize('compression', COMPRESSIONS)
@pytest.mark.parametrize('npy_version', [(1, 0), (2, 0), (3, 0)])
@pytest.mark.parametrize('dtype', SPEAKER_DTYPES)
def test_canonical_speaker_numeric_format_compatibility(tmp_path, compression, npy_version, dtype):
    np = pytest.importorskip('numpy')
    path = tmp_path / 'speaker.npz'
    value = np.resize(np.arange(1, 8), 256).astype(dtype).reshape(1, 256, 1)
    speaker = _encode(value, np, version=npy_version)
    checksum = _archive(path, _canonical()[0], speaker, compression)
    check_embedding(path, checksum)
    np.testing.assert_array_equal(_load_profile(path, np), value.astype(np.float32))


@pytest.mark.parametrize('compression', COMPRESSIONS)
@pytest.mark.parametrize('prefix', [b'', b'PK\x03\x04', b'PK\x05\x06'])
def test_numpy_zip_magic_dispatch_compatibility(tmp_path, compression, prefix):
    np = pytest.importorskip('numpy')
    path = tmp_path / 'compatible.npz'
    checksum = _archive(path, *_canonical(), compression, prefix=prefix)
    check_embedding(path, checksum)
    np.testing.assert_array_equal(_load_profile(path, np), np.ones((1, 256, 1), dtype=np.float32))


@pytest.mark.parametrize('compression', COMPRESSIONS)
@pytest.mark.parametrize('alias', ['version', 'speaker'])
def test_reserved_raw_zip_alias_not_admitted(tmp_path, compression, alias):
    path = tmp_path / 'alias.npz'
    checksum = _archive(path, *_canonical(), compression, extras={alias: b'not NPY'})
    with pytest.raises(ValueError):
        check_embedding(path, checksum)


@pytest.mark.parametrize('compression', COMPRESSIONS)
def test_legacy_additional_voice_metadata_still_allowed(tmp_path, compression):
    np = pytest.importorskip('numpy')
    path = tmp_path / 'legacy.npz'
    version, speaker = _canonical()
    checksum = _archive(path, version, speaker, compression, extras={'voice_uk.npy': speaker})
    check_embedding(path, checksum)
    np.testing.assert_array_equal(_load_profile(path, np), np.ones((1, 256, 1), dtype=np.float32))
