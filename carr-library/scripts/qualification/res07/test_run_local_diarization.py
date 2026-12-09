"""Local pack/RTTM contract checks. The pipeline is synthetic in these tests."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import wave

import pytest
import run_local_diarization as runner


def digest(data):
    return sha256(data).hexdigest()


def configuration():
    return {'dependencies': {'pyannote.audio': '4.0.0'},
            'pipeline': {'name': 'pyannote.audio.pipelines.SpeakerDiarization',
                         'params': {'segmentation': '$model/segmentation', 'embedding': '$model/embedding',
                                    'plda': '$model/plda', 'clustering': 'VBxClustering',
                                    'segmentation_batch_size': 2, 'embedding_batch_size': 2,
                                    'embedding_exclude_overlap': True}},
            'params': {'clustering': {'threshold': .5, 'Fa': .1, 'Fb': .9},
                       'segmentation': {'min_duration_off': .1}}}


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    pack = tmp_path / 'pack'
    pack.mkdir()
    hashes = {}
    for name in runner.ASSETS:
        data = (json.dumps(configuration()).encode() if name == 'config.yaml'
                else ('synthetic checkpoint: ' + name).encode())
        path = pack / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        hashes[name] = digest(data)
    meta = dict(schema=runner.SCHEMA, repository='pyannote/speaker-diarization-community-1',
                revision='a' * 40, files=hashes)
    manifest = tmp_path / 'manifest.json'
    manifest.write_text(json.dumps(meta), encoding='utf-8')
    media = tmp_path / 'audio.wav'
    pcm = b'\x00\x80\xff\x7f' * 8000
    with wave.open(str(media), 'wb') as stream:
        stream.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        stream.writeframes(pcm)
    # The optional YAML and neural stack are not required for normal CI.
    monkeypatch.setattr(runner, '_parse_yaml', json.loads)
    return SimpleNamespace(pack=pack, manifest=manifest, media=media, output=tmp_path / 'recording.rttm',
                           manifest_sha=digest(manifest.read_bytes()), media_sha=digest(media.read_bytes()),
                           duration_ms=1000, pcm=pcm, meta=meta)


def run(f, **kw):
    return runner.run(f.media, f.pack, f.manifest, f.output, manifest_sha=f.manifest_sha,
                      media_sha=f.media_sha, duration_ms=f.duration_ms, **kw)


def annotation(rows):
    class Annotation:
        def itertracks(self, *, yield_label):
            assert yield_label is True
            return iter((SimpleNamespace(start=a, end=b), i, speaker)
                        for i, (a, b, speaker) in enumerate(rows))
    return Annotation()


@pytest.mark.parametrize('name', sorted(runner.ASSETS))
@pytest.mark.parametrize('mutation', ['missing', 'changed', 'lfs'])
def test_exact_pack_assets(fixture, name, mutation):
    path = fixture.pack / name
    if mutation == 'missing':
        path.unlink()
    elif mutation == 'changed':
        path.write_bytes(b'changed')
    else:
        path.write_bytes(b'version https://git-lfs.github.com/spec/v1\noid sha256:placeholder\n')
        fixture.meta['files'][name] = digest(path.read_bytes())
        fixture.manifest.write_text(json.dumps(fixture.meta), encoding='utf-8')
        fixture.manifest_sha = digest(fixture.manifest.read_bytes())
    with pytest.raises((ValueError, FileNotFoundError)):
        runner.verify_pack(fixture.pack, fixture.manifest, fixture.manifest_sha)


@pytest.mark.parametrize('mutation', ['manifest_digest', 'missing_hash', 'additional_hash', 'wrong_repo',
                                      'short_revision', 'duplicate_key', 'invalid_digest', 'unofficial_repo'])
def test_manifest_admission(fixture, mutation):
    if mutation == 'manifest_digest':
        fixture.manifest_sha = 'f' * 64
    else:
        if mutation == 'missing_hash':
            del fixture.meta['files']['config.yaml']
        elif mutation == 'additional_hash':
            fixture.meta['files']['../outside'] = 'f' * 64
        elif mutation == 'wrong_repo':
            fixture.meta['repository'] = 'other/model'
        elif mutation == 'unofficial_repo':
            fixture.meta['repository'] = 'pyannote-community/speaker-diarization-community-1'
        elif mutation == 'short_revision':
            fixture.meta['revision'] = 'main'
        elif mutation == 'invalid_digest':
            fixture.meta['files']['config.yaml'] = 'F' * 64
        text = json.dumps(fixture.meta)
        if mutation == 'duplicate_key':
            text = text[:-1] + ', "schema": "' + runner.SCHEMA + '"}'
        fixture.manifest.write_text(text, encoding='utf-8')
        fixture.manifest_sha = digest(fixture.manifest.read_bytes())
    with pytest.raises(ValueError):
        runner.verify_pack(fixture.pack, fixture.manifest, fixture.manifest_sha)


@pytest.mark.parametrize('path,value', [
    (('pipeline', 'name'), 'other.module.Pipeline'),
    (('pipeline', 'params', 'segmentation'), 'remote/model'),
    (('pipeline', 'params', 'embedding'), '$model/../other'),
    (('pipeline', 'params', 'plda'), '$model/plda@other'),
    (('pipeline', 'params', 'clustering'), 'OracleClustering'),
    (('pipeline', 'params', 'segmentation_batch_size'), True),
    (('pipeline', 'params', 'embedding_batch_size'), 65),
    (('pipeline', 'params', 'embedding_exclude_overlap'), 1),
    (('params', 'clustering', 'threshold'), float('nan')),
    (('params', 'clustering', 'Fa'), -1),
    (('params', 'segmentation', 'min_duration_off'), 2),
    (('preprocessors',), {}), (('device',), 'cuda'),
    (('pipeline', 'params', 'token'), 'secret'),
])
def test_no_remote_or_unreviewed_configuration(tmp_path, path, value):
    config = configuration()
    parent = config
    for key in path[:-1]:
        parent = parent[key]
    parent[path[-1]] = value
    with pytest.raises(ValueError):
        runner.local_configuration(config, tmp_path)


def test_explicit_local_checkpoint_mapping(tmp_path):
    original = configuration()
    saved = deepcopy(original)
    local = runner.local_configuration(original, tmp_path)
    assert original == saved
    for key in ('segmentation', 'embedding', 'plda'):
        assert local['pipeline']['params'][key] == {'checkpoint': str(tmp_path), 'subfolder': key}
    assert local['params'] == original['params']


@pytest.mark.parametrize('channels,width,rate', [(2, 2, 16000), (1, 1, 16000), (1, 2, 8000)])
def test_reject_incompatible_pcm(fixture, channels, width, rate):
    with wave.open(str(fixture.media), 'wb') as stream:
        stream.setparams((channels, width, rate, 0, 'NONE', 'not compressed'))
        stream.writeframes(bytes(channels * width * rate))
    with pytest.raises(ValueError, match='mono 16 kHz'):
        runner.pcm_bytes(fixture.media, digest(fixture.media.read_bytes()), 1000)


def test_exact_pcm_bytes(fixture):
    assert runner.pcm_bytes(fixture.media, fixture.media_sha, 1000) == fixture.pcm
    with pytest.raises(ValueError):
        runner.pcm_bytes(fixture.media, 'f' * 64, 1000)
    with pytest.raises(ValueError):
        runner.pcm_bytes(fixture.media, fixture.media_sha, 999)


@pytest.mark.parametrize('rows', [[(-.1, .2, 'A')], [(0, 1.002, 'A')], [(.0011, .0012, 'A')],
                                 [(0, .1, 'A B')], [(0, .1, '<NA>')],
                                 [(0, .1, str(i)) for i in range(13)]])
def test_reject_unusable_annotation(rows):
    with pytest.raises(ValueError):
        runner.rttm_bytes(annotation(rows), 1000)


def test_endpoint_rounding_and_overlap():
    a = annotation([(.0016, .0032, 'A'), (.0024, .0054, 'B')])
    assert runner.rttm_bytes(a, 1000) == (
        b'SPEAKER recording 1 0.002 0.001 <NA> <NA> A <NA> <NA>\n'
        b'SPEAKER recording 1 0.002 0.003 <NA> <NA> B <NA> <NA>\n')


def test_synthetic_pipeline_roundtrip(fixture, monkeypatch):
    def infer(config, pcm, cache, cancelled):
        assert pcm == fixture.pcm and cache.parent.is_dir()
        snapshot = Path(config['pipeline']['params']['embedding']['checkpoint'])
        assert snapshot != fixture.pack
        assert all((snapshot / name).read_bytes() == (fixture.pack / name).read_bytes()
                   for name in runner.ASSETS)
        return annotation([(0, .8, 'A'), (.5, 1, 'B')]), {'synthetic': True}
    monkeypatch.setattr(runner, '_infer', infer)
    report = run(fixture, trust_reviewed_checkpoints=True)
    assert report['acceptance'] == 'NOT_CERTIFIED' and report['quality'] == 'NOT_RUN'
    assert report['runtime'] == {'synthetic': True}
    assert report['rttm_sha256'] == digest(fixture.output.read_bytes())
    assert report['observation']['speakers'] == [dict(speaker='A', start_ms=0, end_ms=800),
                                                 dict(speaker='B', start_ms=500, end_ms=1000)]


def test_empty_annotation_is_not_failure(fixture, monkeypatch):
    monkeypatch.setattr(runner, '_infer', lambda *args: (annotation([]), {'synthetic': True}))
    report = run(fixture, trust_reviewed_checkpoints=True)
    assert report['observation']['speakers'] == []
    assert fixture.output.read_bytes() == b''


@pytest.mark.parametrize('mutation', ['model', 'media', 'cancelled', 'failure', 'untrusted', 'existing_output'])
def test_no_successful_output_on_failure(fixture, monkeypatch, mutation):
    calls = []
    stop = False
    def infer(*args):
        nonlocal stop
        calls.append(True)
        if mutation == 'model':
            (fixture.pack / 'embedding/pytorch_model.bin').write_bytes(b'altered')
        if mutation == 'media':
            fixture.media.write_bytes(fixture.media.read_bytes() + b'x')
        if mutation == 'cancelled':
            stop = True
        if mutation == 'failure':
            raise RuntimeError('synthetic inference failure')
        return annotation([(0, 1, 'A')]), {'synthetic': True}
    monkeypatch.setattr(runner, '_infer', infer)
    if mutation == 'existing_output':
        fixture.output.write_bytes(b'preserve')
    with pytest.raises((ValueError, RuntimeError, FileExistsError, InterruptedError)):
        run(fixture, trust_reviewed_checkpoints=mutation != 'untrusted', cancelled=lambda: stop)
    if mutation == 'existing_output':
        assert fixture.output.read_bytes() == b'preserve'
    else:
        assert not fixture.output.exists()
    assert bool(calls) == (mutation not in ('untrusted', 'existing_output'))


def test_cancelled_empty_annotation():
    with pytest.raises(InterruptedError):
        runner.rttm_bytes(annotation([]), 1000, cancelled=lambda: True)


def test_model_asset_hardlink_rejected(fixture):
    path = fixture.pack / 'embedding/pytorch_model.bin'
    try:
        (fixture.pack.parent / 'alias.bin').hardlink_to(path)
    except OSError as exc:
        pytest.skip(str(exc))
    with pytest.raises(ValueError):
        runner.verify_pack(fixture.pack, fixture.manifest, fixture.manifest_sha)


def test_rttm_byte_allowance(monkeypatch):
    monkeypatch.setattr(runner, 'MAX_ANNOTATION', 32)
    with pytest.raises(ValueError, match='byte allowance'):
        runner.rttm_bytes(annotation([(0, 1, 'A')]), 1000)
