"""Reference enrollment and shared OpenVoice/OmniVoice input-copy boundaries."""
from contextlib import contextmanager
from hashlib import sha256
import os
import shutil
import sys
from threading import Event
import wave
from zipfile import ZipFile

import pytest

from carr_library.audio import kx47_voice_profile as module


@pytest.mark.parametrize('point', ['pre', 'metadata', 'open', 'exit'])
def test_cancelled_copy_does_not_report_success(tmp_path, monkeypatch, point):
    source, destination = tmp_path / 'reference.wav', tmp_path / 'staged.wav'
    source.write_bytes(b'local synthetic input')
    stopped = Event()
    reader, regular = module.verified_reader, module.regular_file
    calls = []

    def stat(path):
        calls.append(path)
        if point == 'metadata':
            stopped.set()
        return regular(path)

    @contextmanager
    def wrapped(path, **kwargs):
        with reader(path, **kwargs) as stream:
            if point == 'open':
                stopped.set()
            yield stream
        if point == 'exit':
            stopped.set()

    monkeypatch.setattr(module, 'regular_file', stat)
    monkeypatch.setattr(module, 'verified_reader', wrapped)
    if point == 'pre':
        stopped.set()
    with pytest.raises(InterruptedError):
        module._copy_input(source, destination, maximum=1024, cancelled=stopped.is_set)
    if point != 'exit':
        assert not destination.exists()
    if point == 'pre':
        assert not calls
    assert source.read_bytes() == b'local synthetic input'


@pytest.mark.parametrize('size', [1, 16, 1048577])
def test_exact_copy(tmp_path, size):
    source, destination = tmp_path / 'reference', tmp_path / 'staged'
    data = b'x' * size
    source.write_bytes(data)
    assert module._copy_input(source, destination, maximum=size, cancelled=lambda: False) == (
        size, sha256(data).hexdigest())
    assert destination.read_bytes() == data


@pytest.fixture
def model_pair(tmp_path, monkeypatch):
    root = tmp_path / 'local'
    models = root / 'Моделі' / 'OpenVoiceV2'
    models.mkdir(parents=True)
    script = root / 'Інструменти' / 'перенести_голос.py'
    script.parent.mkdir()
    script.write_bytes(b'# synthetic toolkit, never executed')
    monkeypatch.setattr(module, 'SCRIPT_SHA256', sha256(script.read_bytes()).hexdigest())
    return root, models


@pytest.mark.parametrize('sizes', [(9, 8), (0, 8), (8, 0), (16, 1),
                                  (8, 8), (1, 1), (15, 1)])
def test_review_and_staging_share_aggregate_budget(model_pair, tmp_path, monkeypatch, sizes):
    root, models = model_pair
    monkeypatch.setattr(module, 'MAX_MODEL_BYTES', 16)
    names = (module._ENCODER, module._CONVERTERS[0])
    for name, size in zip(names, sizes):
        (models / name).write_bytes(b'x' * size)
    stage = tmp_path / 'stage'
    stage.mkdir()
    if 0 in sizes or sum(sizes) > 16:
        with pytest.raises(ValueError):
            module.openvoice_transfer_identity(root, python=os.path.realpath(sys.executable))
        with pytest.raises(ValueError):
            module._capture_models(root, stage, 'transfer', lambda: False)
    else:
        identity = module.openvoice_transfer_identity(root, python=os.path.realpath(sys.executable))
        _, captured = module._capture_models(root, stage, 'transfer', lambda: False)
        assert captured['weights'] == identity['weights'] == {
            name: sha256((models / name).read_bytes()).hexdigest() for name in names}


def write_wav(path, sample):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes(bytes([sample, 0]) * 16000)
    return path


@pytest.mark.parametrize('kind', ['copy', 'hardlink', 'distinct'])
def test_enrollment_counts_distinct_reference_bytes(model_pair, tmp_path, monkeypatch, kind):
    root, models = model_pair
    (models / module._ENCODER).write_bytes(b'encoder')
    a = write_wav(tmp_path / 'один.wav', 1)
    b = tmp_path / 'два.wav'
    if kind == 'copy':
        shutil.copyfile(a, b)
    elif kind == 'hardlink':
        try:
            os.link(a, b)
        except OSError:
            pytest.skip('hard links unavailable in test directory')
    else:
        write_wav(b, 2)
    original = [p.read_bytes() for p in (a, b)]
    output = tmp_path / 'voice.npz'
    calls = []

    def fake_child(*args, output, **kwargs):
        calls.append(output)
        with ZipFile(output, 'w') as archive:
            archive.writestr('version.npy', b'fixture version')
            archive.writestr('speaker.npy', b'fixture speaker')

    monkeypatch.setattr(module, 'run_engine', fake_child)
    if kind != 'distinct':
        with pytest.raises(ValueError, match='duplicate recording'):
            module.create_voice_profile(root, [a, b], output, python=os.path.realpath(sys.executable))
        assert not calls and not output.exists()
    else:
        result = module.create_voice_profile(root, [a, b], output, python=os.path.realpath(sys.executable))
        assert len(calls) == 1 and output.is_file()
        assert result['inputs_sha256'] == [sha256(data).hexdigest() for data in original]
    assert [p.read_bytes() for p in (a, b)] == original
    assert not list(tmp_path.glob('.kx47-*'))
