"""Regression: inference must consume the exact admitted local model bytes."""
from hashlib import sha256
from pathlib import Path
import pytest
import run_local_diarization as runner
from test_run_local_diarization import fixture, run, annotation
from score_observation import read_bound

@pytest.mark.parametrize('name', sorted(runner.ASSETS))
def test_inference_uses_private_snapshot(fixture, monkeypatch, name):
    original = fixture.pack / name
    data = original.read_bytes()
    paths = []
    def infer(config, pcm, cache, cancelled):
        model = Path(config['pipeline']['params']['embedding']['checkpoint'])
        paths.append(model)
        original.write_bytes(b'changed during inference')
        try:
            assert model != fixture.pack
            assert (model / name).read_bytes() == data
            assert {str(p.relative_to(model)).replace('\\', '/') for p in model.rglob('*') if p.is_file()} == runner.ASSETS
        finally:
            original.write_bytes(data)
        return annotation([(0, 1, 'A')]), {'synthetic': True}
    monkeypatch.setattr(runner, '_infer', infer)
    report = run(fixture, trust_reviewed_checkpoints=True)
    assert report['rttm_sha256'] == sha256(fixture.output.read_bytes()).hexdigest()
    assert paths and not paths[0].exists()

@pytest.mark.parametrize('name', sorted(runner.ASSETS))
def test_changed_snapshot_refuses_publication(fixture, monkeypatch, name):
    def infer(config, pcm, cache, cancelled):
        model = Path(config['pipeline']['params']['embedding']['checkpoint'])
        assert model != fixture.pack
        (model / name).write_bytes(b'changed snapshot')
        return annotation([(0, 1, 'A')]), {'synthetic': True}
    monkeypatch.setattr(runner, '_infer', infer)
    with pytest.raises(ValueError):
        run(fixture, trust_reviewed_checkpoints=True)
    assert not fixture.output.exists()

@pytest.mark.parametrize('size', [0, 1, 79, 80, 81, 1024**2-1, 1024**2, 1024**2+1])
def test_bound_copy_and_prefix(tmp_path, size):
    import io
    data = (b'0123456789' * ((size+9)//10))[:size]
    path = tmp_path / 'data.bin'
    path.write_bytes(data)
    sink = io.BytesIO()
    digest, prefix = read_bound(path, size, lambda: False, prefix_bytes=80, copy_to=sink)
    assert digest == sha256(data).hexdigest()
    assert prefix == data[:80]
    assert sink.getvalue() == data

@pytest.mark.parametrize('name', sorted(runner.ASSETS))
def test_model_asset_no_unbound_path_open(fixture, monkeypatch, name):
    original = Path.open
    target = fixture.pack / name
    def guarded(self, *args, **kwargs):
        if self == target:
            raise AssertionError('unbound model asset open')
        return original(self, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', guarded)
    runner.verify_pack(fixture.pack, fixture.manifest, fixture.manifest_sha)

def test_short_copy_rejected(tmp_path):
    class Short:
        def write(self, data):
            return len(data)-1
    p = tmp_path / 'data'
    p.write_bytes(b'abc')
    with pytest.raises(OSError, match='copy'):
        read_bound(p, 3, lambda: False, copy_to=Short())


def test_extra_pack_file_not_exposed_to_pipeline(fixture, monkeypatch):
    extra = fixture.pack / 'embedding' / 'unreviewed.bin'
    extra.write_bytes(b'not in reviewed manifest')
    def infer(config, pcm, cache, cancelled):
        model = Path(config['pipeline']['params']['embedding']['checkpoint'])
        assert not (model / 'embedding' / extra.name).exists()
        return annotation([(0, 1, 'A')]), {'synthetic': True}
    monkeypatch.setattr(runner, '_infer', infer)
    run(fixture, trust_reviewed_checkpoints=True)
    assert extra.read_bytes() == b'not in reviewed manifest'


@pytest.mark.parametrize('error', [InterruptedError, OSError, ValueError])
def test_failed_staging_is_removed(fixture, monkeypatch, error):
    original = runner.read_bound
    stages = []
    def fail_copy(path, limit, cancelled, **kw):
        sink = kw.get('copy_to')
        if sink is not None:
            stages.append(Path(sink.name))
            sink.write(b'partial')
            raise error('synthetic failed staging copy')
        return original(path, limit, cancelled, **kw)
    monkeypatch.setattr(runner, 'read_bound', fail_copy)
    monkeypatch.setattr(runner, '_infer', lambda *args: pytest.fail('must not execute'))
    with pytest.raises(error):
        run(fixture, trust_reviewed_checkpoints=True)
    assert stages and not stages[0].exists()
    assert not stages[0].parent.exists()
    assert not fixture.output.exists()


@pytest.mark.parametrize('value', [-1, True, 1.5, '80', None, 1024**2+1])
def test_prefix_allowance_is_bounded(tmp_path, value):
    path = tmp_path / 'data.bin'
    path.write_bytes(b'abc')
    with pytest.raises(ValueError, match='prefix'):
        read_bound(path, 3, lambda: False, prefix_bytes=value)
