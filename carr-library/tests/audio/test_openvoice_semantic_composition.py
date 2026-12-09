"""Dependency-free semantic admission of the exact reviewed OpenVoice NPZ."""
from hashlib import sha256
from struct import pack
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

import pytest
from carr_library.audio import kx47_named_voice as named
from carr_library.audio.openvoice_npz import check_embedding
from carr_library.runtime_settings import EngineProfileStore


def npy(dtype, shape, raw):
    header = repr(dict(descr=dtype, fortran_order=False, shape=shape)).encode('ascii')
    header += b' ' * (-(10 + len(header) + 1) % 64) + b'\n'
    return b'\x93NUMPY\x01\x00' + pack('<H', len(header)) + header + raw


def save(path, *, schema=1, shape=(), dtype='<i4', version=None, speaker=None,
         compression=ZIP_STORED):
    if version is None:
        version = npy(dtype, shape, pack('<i', schema))
    if speaker is None:
        speaker = npy('<f4', (1, 256, 1), pack('<256f', *([1.] * 256)))
    with ZipFile(path, 'w', compression=compression) as archive:
        archive.writestr('version.npy', version)
        archive.writestr('speaker.npy', speaker)
    return sha256(path.read_bytes()).hexdigest()


def profile(tmp_path, **kwargs):
    root = tmp_path / 'profile'
    root.mkdir()
    toolkit = tmp_path / 'toolkit'
    toolkit.mkdir()
    path = root / 'profile.npz'
    checksum = save(path, **kwargs)
    cfg = dict(toolkit_root=str(toolkit), owner_authorized=True,
               carriers={'uk': {'voice': 'base:uk', 'sha256': 'a' * 64},
                         'pl': {'voice': 'base:pl', 'sha256': 'b' * 64}},
               runtime={'weights': {named._ENCODER: 'c' * 64, named._CONVERTERS[0]: 'd' * 64},
                        'offline_optimized': False, 'script_sha256': 'e' * 64,
                        'interpreter_sha256': 'f' * 64})
    manifest = root / 'manifest.json'
    named.atomic_json(manifest, dict(schema_version=1, engine=named.ENGINE, model_id='Synthetic',
        revision=named.digest({'embedding': checksum, 'settings': cfg}), license='Synthetic fixture',
        license_accepted=True, trusted_weights=True, personal_noncommercial=True,
        files={'profile.npz': checksum}, settings=cfg))
    library = tmp_path / 'library'
    library.mkdir()
    return EngineProfileStore(library), manifest


@pytest.mark.parametrize('schema', [1, 2])
@pytest.mark.parametrize('shape', [(), (1,)])
@pytest.mark.parametrize('compression', [ZIP_STORED, ZIP_DEFLATED])
def test_legacy_and_scalar_profiles_reopen(tmp_path, schema, shape, compression):
    store, manifest = profile(tmp_path, schema=schema, shape=shape, compression=compression)
    registered = store.register(manifest)
    reopened = EngineProfileStore(store.library_root)
    assert reopened.review(registered.id).manifest.revision == store.review(registered.id).manifest.revision


@pytest.mark.parametrize('fault', ['schema', 'schema-two', 'shape', 'nan', 'inf', 'zero',
                                   'low', 'ambiguous', 'object', 'truncated'])
def test_unusable_embedding_never_registered(tmp_path, fault):
    values = dict(nan=float('nan'), inf=float('inf'), zero=0., low=1e-10, ambiguous=1e-7 / 16)
    if fault == 'schema':
        kwargs = {'schema': 3}
    elif fault == 'schema-two':
        kwargs = {'version': npy('<i4', (2,), pack('<2i', 1, 2))}
    elif fault == 'shape':
        kwargs = {'speaker': npy('<f4', (256,), pack('<256f', *([1.] * 256)))}
    elif fault == 'object':
        kwargs = {'speaker': npy('|O', (1, 256, 1), b'not executable')}
    elif fault == 'truncated':
        kwargs = {'speaker': npy('<f4', (1, 256, 1), b'x')}
    else:
        kwargs = {'speaker': npy('<f4', (1, 256, 1), pack('<256f', *([values[fault]] * 256)))}
    store, manifest = profile(tmp_path, **kwargs)
    before = store.snapshot()
    with pytest.raises(ValueError):
        store.register(manifest)
    assert store.snapshot() == before


def test_bound_digest_and_cancel(tmp_path):
    path = tmp_path / 'sample.npz'
    checksum = save(path)
    check_embedding(path, checksum)
    with pytest.raises(InterruptedError):
        check_embedding(tmp_path / 'missing.npz', checksum, cancelled=lambda: True)
    with pytest.raises(ValueError):
        check_embedding(path, '0' * 64)


def test_numpy_not_required(tmp_path, monkeypatch):
    import builtins
    path = tmp_path / 'sample.npz'
    checksum = save(path)
    original = builtins.__import__
    def guarded(name, *args, **kwargs):
        if name == 'numpy' or name.startswith('numpy.'):
            pytest.fail('Semantic admission must not import NumPy')
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, '__import__', guarded)
    check_embedding(path, checksum)
