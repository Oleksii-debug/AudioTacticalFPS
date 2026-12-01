"""Direct enrollment and transfer must share registered-profile NPZ admission."""
from hashlib import sha256
from pathlib import Path
from struct import pack
import sys
import wave
from zipfile import ZipFile, ZIP_STORED, ZIP_DEFLATED

import pytest
from carr_library.audio import kx47_voice_profile as adapter
from carr_library.audio import openvoice_npz


def npy(dtype, shape, raw):
    header = repr(dict(descr=dtype, fortran_order=False, shape=shape)).encode('ascii')
    header += b' ' * (-(10 + len(header) + 1) % 64) + b'\n'
    return b'\x93NUMPY\x01\x00' + pack('<H', len(header)) + header + raw


FAULTS = ('version', 'fractional-version', 'string-version', 'shape', 'nan', 'inf',
          'zero', 'low', 'object', 'truncated', 'prefixed', 'ambiguous')


def profile(path, fault=None, compression=ZIP_STORED, schema=1):
    version = npy('<i4', (), pack('<i', schema))
    values = dict(nan=float('nan'), inf=float('inf'), zero=0., low=1e-10)
    speaker = npy('<f4', (1, 256, 1), pack('<256f', *([values.get(fault, 1.)] * 256)))
    if fault == 'version':
        version = npy('<i4', (), pack('<i', 3))
    elif fault == 'fractional-version':
        version = npy('<f4', (), pack('<f', 1.5))
    elif fault == 'string-version':
        version = npy('|S1', (), b'1')
    elif fault == 'shape':
        speaker = npy('<f4', (256,), pack('<256f', *([1.] * 256)))
    elif fault == 'object':
        speaker = npy('|O', (1, 256, 1), b'not executable')
    elif fault == 'truncated':
        speaker = npy('<f4', (1, 256, 1), b'x')
    with ZipFile(path, 'w', compression=compression) as archive:
        archive.writestr('version.npy', version)
        archive.writestr('speaker.npy', speaker)
        if fault == 'ambiguous':
            archive.writestr('speaker', b'not an array')
    if fault == 'prefixed':
        path.write_bytes(b'prefix' + path.read_bytes())
    return sha256(path.read_bytes()).hexdigest()


LOADER = '''from pathlib import Path
from types import SimpleNamespace
import numpy as np
RATE = 22050
SCHEMA, MULTILINGUAL_SCHEMA = 1, 2
class CrossLanguageVoice:
    def __init__(self, threads):
        self.engine = SimpleNamespace(models=None)
    def enroll(self, sources):
        return np.ones((1,256,1), dtype=np.float32)
    def convert(self, clips, target):
        return np.full(22050, .25, dtype=np.float32)
def decode_audio(path, seconds):
    return np.ones(8, dtype=np.float32)
def load_profile(path):
    with np.load(path, allow_pickle=False) as profile:
        if int(profile['version'].item()) not in (SCHEMA, MULTILINGUAL_SCHEMA):
            raise ValueError('Unknown schema')
        value = profile['speaker'].astype(np.float32, copy=True)
    if value.shape != (1, 256, 1) or not np.isfinite(value).all() or np.linalg.norm(value) < 1e-7:
        raise ValueError('Invalid profile')
    return value
def save_profile(path, data):
    with Path(path).open('wb') as stream:
        np.savez_compressed(stream, version=np.int32(1), speaker=data)
'''


@pytest.fixture
def toolkit(tmp_path, monkeypatch):
    root = tmp_path / 'KX-47'
    script = root / 'Інструменти' / 'перенести_голос.py'
    script.parent.mkdir(parents=True)
    script.write_text(LOADER, encoding='utf-8')
    monkeypatch.setattr(adapter, 'SCRIPT_SHA256', sha256(script.read_bytes()).hexdigest())
    models = root / 'Моделі' / 'OpenVoiceV2'
    models.mkdir(parents=True)
    (models / adapter._ENCODER).write_bytes(b'synthetic encoder')
    (models / adapter._CONVERTERS[0]).write_bytes(b'synthetic converter')
    recording = tmp_path / 'authorized.wav'
    with wave.open(str(recording), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x10\x01' * 32000)
    return root, recording, Path(sys.executable).resolve()


@pytest.mark.parametrize('compression', [ZIP_STORED, ZIP_DEFLATED])
@pytest.mark.parametrize('fault', FAULTS)
def test_transfer_rejects_bad_embedding_before_model_copy(toolkit, tmp_path, monkeypatch, fault, compression):
    root, recording, python = toolkit
    source, output = tmp_path / 'selected.npz', tmp_path / 'out.wav'
    identity = profile(source, fault, compression)
    original = recording.read_bytes()
    monkeypatch.setattr(adapter, '_capture_models', lambda *a, **k: pytest.fail('Invalid embedding reached model copy'))
    with pytest.raises(ValueError, match='bounded KX-47 OpenVoice profile'):
        adapter.transfer_voice_profile(root, recording, source, output, python=python,
                                       expected_profile_sha256=identity)
    assert sha256(source.read_bytes()).hexdigest() == identity
    assert recording.read_bytes() == original
    assert not output.exists() and not list(tmp_path.glob('.kx47-*'))


@pytest.mark.parametrize('compression', [ZIP_STORED, ZIP_DEFLATED])
@pytest.mark.parametrize('fault', FAULTS)
def test_enrollment_rejects_invalid_worker_receipt(toolkit, tmp_path, monkeypatch, fault, compression):
    root, recording, python = toolkit
    output = tmp_path / 'enrolled.npz'
    original = recording.read_bytes()
    # A successful worker exit is not evidence that the final staged bytes
    # remain a reusable embedding. Inject a corrupt result at that boundary.
    def bad_worker(*args, output, **kwargs):
        profile(output, fault, compression)
    monkeypatch.setattr(adapter, 'run_engine', bad_worker)
    with pytest.raises(ValueError, match='bounded KX-47 OpenVoice profile'):
        adapter.create_voice_profile(root, [recording], output, python=python)
    assert recording.read_bytes() == original
    assert not output.exists() and not list(tmp_path.glob('.kx47-*'))


@pytest.mark.parametrize('compression', [ZIP_STORED, ZIP_DEFLATED])
@pytest.mark.parametrize('schema', [1, 2])
def test_legacy_valid_profile_transfers_in_real_synthetic_child(toolkit, tmp_path, compression, schema):
    pytest.importorskip('numpy')
    root, recording, python = toolkit
    source, output = tmp_path / 'selected.npz', tmp_path / 'out.wav'
    identity = profile(source, compression=compression, schema=schema)
    result = adapter.transfer_voice_profile(root, recording, source, output, python=python,
                                            expected_profile_sha256=identity)
    assert result['inputs_sha256'][1] == identity
    assert result['sha256'] == sha256(output.read_bytes()).hexdigest()
    with wave.open(str(output), 'rb') as stream:
        assert stream.getnframes() == 22050 and stream.getframerate() == 22050
        assert any(stream.readframes(22050))
    assert not list(tmp_path.glob('.kx47-*'))


def test_enroll_and_reopen_real_synthetic_child(toolkit, tmp_path):
    pytest.importorskip('numpy')
    root, recording, python = toolkit
    output = tmp_path / 'enrolled.npz'
    receipt = adapter.create_voice_profile(root, [recording], output, python=python)
    openvoice_npz.check_embedding(output, receipt['sha256'])
    assert receipt['sha256'] == sha256(output.read_bytes()).hexdigest()
    converted = tmp_path / 'converted.wav'
    adapter.transfer_voice_profile(root, recording, output, converted, python=python,
                                   expected_profile_sha256=receipt['sha256'])
    assert converted.is_file() and not list(tmp_path.glob('.kx47-*'))


@pytest.mark.parametrize('action', ['enroll', 'transfer'])
def test_semantic_review_forwards_stop_and_retains_originals(toolkit, tmp_path, monkeypatch, action):
    root, recording, python = toolkit
    source = tmp_path / 'selected.npz'
    checksum = profile(source)
    original = recording.read_bytes()
    output = tmp_path / ('out.npz' if action == 'enroll' else 'out.wav')
    stopped = False
    check = openvoice_npz.check_embedding
    def cancel():
        return stopped
    def stop_on_admission(path, digest, *, cancelled):
        nonlocal stopped
        assert cancelled is cancel
        stopped = True
        check(path, digest, cancelled=cancelled)
    monkeypatch.setattr(openvoice_npz, 'check_embedding', stop_on_admission)
    if action == 'enroll':
        monkeypatch.setattr(adapter, 'run_engine', lambda *a, output, **k: profile(output))
        call = lambda: adapter.create_voice_profile(root, [recording], output, python=python, cancelled=cancel)
    else:
        monkeypatch.setattr(adapter, '_capture_models', lambda *a, **k: pytest.fail('Cancelled profile reached model copy'))
        call = lambda: adapter.transfer_voice_profile(root, recording, source, output, python=python, cancelled=cancel)
    with pytest.raises(InterruptedError):
        call()
    assert recording.read_bytes() == original and sha256(source.read_bytes()).hexdigest() == checksum
    assert not output.exists() and not list(tmp_path.glob('.kx47-*'))
