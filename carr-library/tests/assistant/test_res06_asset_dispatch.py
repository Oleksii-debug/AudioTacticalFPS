"""Direct assistant dispatch must not bypass the reviewed Studio asset boundary."""
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace
import wave

import pytest
from carr_library.assistant import production as p


MIB = 1024 ** 2
IDENTITY = 'a' * 32


def plan_for(kind):
    events = (SimpleNamespace(seconds=.1),)
    clips = ()
    if kind == 'sound':
        events += (SimpleNamespace(asset='retained.wav'),)
    elif kind == 'take':
        events += (SimpleNamespace(selected_take='retained.wav'),)
    elif kind == 'clip':
        clips = (SimpleNamespace(asset='retained.wav'),)
    return SimpleNamespace(synthesis_roles=frozenset(), roles=(),
        scenes=(SimpleNamespace(events=events, clips=clips, music=None),),
        source_sha256='f' * 64, input_kind='script')


def adapter_for(tmp_path, monkeypatch, plan, renderer):
    private = tmp_path / 'private'
    private.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    adapter = p.LocalProduction(private, renderer=renderer)
    monkeypatch.setattr(adapter, 'plan', lambda *a, **k: plan)
    return adapter, output


@pytest.mark.parametrize('kind', ['sound', 'clip', 'take'])
@pytest.mark.parametrize('staged', [False, True])
def test_legacy_or_direct_render_cannot_adopt_unreviewed_assets(tmp_path, monkeypatch, kind, staged):
    calls = []
    def renderer(*a, **k):
        calls.append('render')
        pytest.fail('A direct assistant job cannot render unreviewed Studio assets.')
    adapter, output = adapter_for(tmp_path, monkeypatch, plan_for(kind), renderer)
    def runtime(*a, **k):
        calls.append('runtime')
        return Path('fixture-ffmpeg')
    monkeypatch.setattr(p, 'resolve_ffmpeg', runtime)
    project = output / ('audio-' + IDENTITY)
    if staged:
        assets = project / 'assets'
        assets.mkdir(parents=True)
        (assets / 'retained.wav').write_bytes(b'previous material')
    before = {str(f.relative_to(output)): f.read_bytes()
              for f in output.rglob('*') if f.is_file()}
    args = {'operation_id': IDENTITY, '_artifact_budget_bytes': 2 * MIB}
    with pytest.raises(ValueError, match='import its local assets'):
        adapter(args, output, lambda: False, lambda _: None)
    assert calls == []
    assert {str(f.relative_to(output)): f.read_bytes()
            for f in output.rglob('*') if f.is_file()} == before
    assert project.exists() is staged


@pytest.mark.parametrize('kind', ['sound', 'clip', 'take'])
def test_asset_plan_remains_editable_but_not_directly_renderable(tmp_path, monkeypatch, kind):
    def forbidden(*a, **k):
        pytest.fail('Review must not run a renderer.')
    adapter, output = adapter_for(tmp_path, monkeypatch, plan_for(kind), forbidden)
    args = {'script': {'synthetic': True}}
    assert adapter.review_audio_choices(args, max_bytes=2 * MIB, render=False) is args
    with pytest.raises(ValueError, match='import its local assets'):
        adapter.review_audio_choices(args, max_bytes=2 * MIB, render=True)
    assert not list(output.iterdir())


def test_asset_free_procedural_background_keeps_shared_render_boundary(tmp_path, monkeypatch):
    plan = plan_for('pause')
    plan.scenes[0].music = SimpleNamespace(engine='procedural')
    calls = []
    def renderer(candidate, destination, **kwargs):
        calls.append(candidate)
        assert kwargs['engine'] is None
        destination.mkdir()
        path = destination / 'master.wav'
        with wave.open(str(path), 'wb') as stream:
            stream.setnchannels(1)
            stream.setsampwidth(2)
            stream.setframerate(8000)
            stream.writeframes(b'\x00\x00' * 800)
        data = path.read_bytes()
        return {'status': 'complete', 'output': str(path), 'files': [
            {'name': path.name, 'size': len(data), 'sha256': sha256(data).hexdigest()}]}
    adapter, output = adapter_for(tmp_path, monkeypatch, plan, renderer)
    monkeypatch.setattr(p, 'resolve_ffmpeg', lambda _: Path('fixture-ffmpeg'))
    result = adapter({'operation_id': IDENTITY, '_artifact_budget_bytes': 2 * MIB},
                     output, lambda: False, lambda _: None)
    assert calls == [plan]
    with wave.open(result['output'], 'rb') as stream:
        assert stream.getnframes() == 800
