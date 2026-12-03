"""Exercise independent stem authority at retained and fresh publication boundaries."""
import hashlib
from pathlib import Path
import wave

import pytest
from carr_library.audio import production
from tests.audio.test_res03_stem_inventory import _plan, _receipt, _write, _verify
from tests.audio.test_production_integrity import FFMPEG, render


@pytest.mark.parametrize('name', ['master.wav', 'stem-001.wav', 'stem-002.wav'])
@pytest.mark.parametrize('defect', ['short', 'long', 'rate', 'mono'])
def test_rehashed_wrong_geometry_is_not_reusable(tmp_path, name, defect):
    plan = _plan('Alice: One.\nBob: Two.')
    receipt = _receipt(tmp_path, plan, 2)
    path = tmp_path / name
    frames = receipt['frames'] + (defect == 'long') - (defect == 'short')
    channels = 1 if defect == 'mono' else 2
    rate = 16000 if defect == 'rate' else 8000
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(b'\x00\x00' * frames * channels)
    data = path.read_bytes()
    record = next(item for item in receipt['files'] if item['name'] == name)
    record.update(size=len(data), sha256=hashlib.sha256(data).hexdigest())
    _write(tmp_path, receipt)
    assert _verify(tmp_path, plan) is None
    assert path.read_bytes() == data


@pytest.mark.skipif(not FFMPEG.is_file(), reason='Requires installed FFmpeg')
@pytest.mark.parametrize('defect', ['missing', 'duplicate-label', 'short'])
def test_fresh_publication_rejects_bad_stem_output(tmp_path, monkeypatch, defect):
    plan = _plan('Alice: One.\nBob: Two.')
    original = production._export_stems
    called = []
    def bad_output(scene_stems, scene_audio, staged_output, **kwargs):
        names, labels = original(scene_stems, scene_audio, staged_output, **kwargs)
        called.append(True)
        assert len(names) == 2
        if defect == 'missing':
            omitted = names.pop()
            labels.pop(omitted)
            (staged_output / omitted).unlink()
        elif defect == 'duplicate-label':
            labels[names[1]] = labels[names[0]]
        else:
            path = staged_output / names[0]
            with wave.open(str(path), 'rb') as stream:
                params = stream.getparams()
                data = stream.readframes(params.nframes - 1)
            path.unlink()
            with wave.open(str(path), 'wb') as stream:
                stream.setparams(params)
                stream.writeframes(data)
        return names, labels
    monkeypatch.setattr(production, '_export_stems', bad_output)
    with pytest.raises(RuntimeError, match='stem inventory|stem geometry'):
        render(plan, tmp_path)
    assert called == [True]
    assert not list((tmp_path / 'renders').iterdir())
    assert not list(tmp_path.rglob('complete.json'))
