"""Stop must not invalidate an independently retained, strict production receipt."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import json
import wave

import pytest

from carr_library.audio import production
from carr_library.audio.jobs import RenderCancelled
from tests.audio.test_production import FFMPEG, ToneEngine


# Receipt fixture copied from #852's completed-output regression; the wider
# output-snapshot feature is outside this focused Stop/recovery change.
RATES = (8000, 44100, 96000)
ARTIFACTS = ('master.wav', 'timeline.json', 'subtitles.srt', 'chapters.ffmeta',
             'chapter-000001.wav', 'stem-001.wav', 'stem-002.wav')
TARGETS = ('complete.json', *ARTIFACTS[:-1])


def make_output(directory, rate, chapters=1):
    plan = SimpleNamespace(output_format='wav', sample_rate=rate, export_stems=True,
                           scenes=tuple(range(chapters)))
    names = [*ARTIFACTS[:-2], *(f'chapter-{i:06d}.wav' for i in range(2, chapters+1)),
             *ARTIFACTS[-2:]]
    records = []
    for name in names:
        path = directory / name
        if path.suffix == '.wav':
            with wave.open(str(path), 'wb') as stream:
                stream.setparams((2, 2, rate, 17, 'NONE', 'not compressed'))
                stream.writeframes(b'\x11\x00\x22\x00' * 17)
        else:
            path.write_bytes(b'synthetic production metadata\n')
        data = path.read_bytes()
        records.append(dict(name=name, size=len(data), sha256=sha256(data).hexdigest()))
    receipt = dict(schema_version=1, run_key='test-run', status='complete', output_name='master.wav',
                   sample_rate=rate, frames=17, duration_seconds=17/rate,
                   stem_names=list(ARTIFACTS[-2:]), files=records)
    (directory/'complete.json').write_text(json.dumps(receipt), encoding='utf-8')
    return plan, receipt



def hashes(directory):
    return {p.name: sha256(p.read_bytes()).digest() for p in directory.iterdir() if p.is_file()}


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('present', [True, False])
def test_pre_cancelled_even_without_receipt(tmp_path, monkeypatch, rate, present):
    plan, _ = make_output(tmp_path, rate)
    if not present:
        (tmp_path / 'complete.json').unlink()
    before = hashes(tmp_path)
    monkeypatch.setattr(production, '_read_json', lambda *a, **k: pytest.fail('read after Stop'))
    with pytest.raises(RenderCancelled):
        production._verified_output(tmp_path, 'test-run', lambda: True, plan=plan)
    assert hashes(tmp_path) == before


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('mode', ['valid', 'wrong-key', 'read-error', 'native-interrupt'])
def test_stop_after_receipt_read(tmp_path, monkeypatch, rate, mode):
    plan, _ = make_output(tmp_path, rate)
    before = hashes(tmp_path)
    stopped = False
    read = production._read_json
    def observed(path, **kw):
        nonlocal stopped
        result = read(path, **kw)
        stopped = True
        if mode == 'read-error':
            raise OSError('synthetic read failure')
        if mode == 'native-interrupt':
            raise InterruptedError('native Stop')
        if mode == 'wrong-key':
            result['run_key'] = 'another-run'
        return result
    monkeypatch.setattr(production, '_read_json', observed)
    expected = InterruptedError if mode == 'native-interrupt' else RenderCancelled
    with pytest.raises(expected):
        production._verified_output(tmp_path, 'test-run', lambda: stopped, plan=plan)
    assert stopped
    assert hashes(tmp_path) == before


@pytest.mark.parametrize('rate', RATES)
@pytest.mark.parametrize('target', ARTIFACTS)
@pytest.mark.parametrize('mode', ['valid', 'hash-mismatch', 'read-error', 'native-interrupt'])
def test_stop_after_artifact_hash(tmp_path, monkeypatch, rate, target, mode):
    plan, _ = make_output(tmp_path, rate)
    before = hashes(tmp_path)
    stopped = False
    digest = production.sha256_file
    def observed(path, **kw):
        nonlocal stopped
        value = digest(path, **kw)
        if path.name != target:
            return value
        stopped = True
        if mode == 'read-error':
            raise OSError('synthetic read failure')
        if mode == 'native-interrupt':
            raise InterruptedError('native Stop')
        return '0' * 64 if mode == 'hash-mismatch' else value
    monkeypatch.setattr(production, 'sha256_file', observed)
    expected = InterruptedError if mode == 'native-interrupt' else RenderCancelled
    with pytest.raises(expected):
        production._verified_output(tmp_path, 'test-run', lambda: stopped, plan=plan)
    assert stopped
    assert hashes(tmp_path) == before


@pytest.mark.parametrize('boundary', ['verification', 'quarantine-directory'])
def test_render_stop_preserves_existing_directory(tmp_path, monkeypatch, boundary):
    assert FFMPEG.is_file(), 'source qualification requires a real FFmpeg'
    engine = ToneEngine()
    plan = production.parse_script('[output sample_rate=8000]\n# First\nAlice: One.\n# Second\nBob: Two.')
    def render(cancelled=lambda: False):
        return production.render_project(plan, tmp_path, engine=engine, ffmpeg=FFMPEG,
                                         cancelled=cancelled)
    result = render()
    directory = Path(result['output']).parent
    original = hashes(directory)
    # A missing receipt is an actual reason to consider quarantine, unless Stop wins.
    (directory / 'complete.json').unlink()
    before = hashes(directory)
    calls = list(engine.calls)
    stopped = False
    verify = production._verified_output
    checked = production.checked_directory
    def observed_verify(*args, **kw):
        nonlocal stopped
        result = verify(*args, **kw)
        if boundary == 'verification' and result is None:
            stopped = True
        return result
    def observed_directory(path, **kw):
        nonlocal stopped
        result = checked(path, **kw)
        if boundary == 'quarantine-directory' and Path(path) == tmp_path / 'quarantine':
            stopped = True
        return result
    with monkeypatch.context() as patch:
        patch.setattr(production, '_verified_output', observed_verify)
        patch.setattr(production, 'checked_directory', observed_directory)
        with pytest.raises(RenderCancelled):
            render(lambda: stopped)
    assert stopped and directory.is_dir()
    assert hashes(directory) == before
    assert engine.calls == calls
    quarantine = tmp_path / 'quarantine'
    assert not quarantine.exists() or not list(quarantine.iterdir())
    restored = render()
    assert Path(restored['output']).parent == directory
    assert engine.calls == calls
    assert hashes(directory)['master.wav'] == original['master.wav']
