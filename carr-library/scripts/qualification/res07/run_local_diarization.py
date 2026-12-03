"""Optional CPU qualification of a reviewed local Community-1 pack.

No model download, product registration, speaker identification or release
certification. Checkpoints may execute Python while being deserialized: only
run a separately trusted pack. Use a fresh, OS-isolated Python process.
"""
import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import TemporaryDirectory, gettempdir
from time import monotonic
import wave

from carr_library.file_publication import publish_file_no_replace

from rttm_observation import _token, rttm_observation
from score_observation import MAX_ANNOTATION, check, read_bound
from supplied_json_observation import _ms
from verify_pcm_observation import verify_pcm_observation

SCHEMA = 'res07-community1-pack-v1'
REPOSITORIES = {'pyannote/speaker-diarization-community-1'}
ASSETS = {'config.yaml', 'segmentation/pytorch_model.bin',
          'embedding/pytorch_model.bin', 'plda/plda.npz', 'plda/xvec_transform.npz'}
DIGEST = re.compile('[0-9a-f]{64}')
MAX_PCM = 20 * 1024**2
MAX_SECONDS = 600


def _unique(pairs):
    row = {}
    for key, value in pairs:
        if key in row:
            raise ValueError('Duplicate model manifest key.')
        row[key] = value
    return row


def _ordinary(path, *, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (not kind(info.st_mode) or path.resolve(strict=True) != path
            or getattr(info, 'st_file_attributes', 0) & 0x400
            or (not directory and info.st_nlink != 1)):
        raise ValueError('Expected an independent ordinary local path.')
    return info


def verify_pack(pack, manifest, expected_sha, *, cancelled=lambda: False, snapshot=None):
    pack, manifest = Path(pack).absolute(), Path(manifest).absolute()
    _ordinary(pack, directory=True)
    _ordinary(manifest)
    if type(expected_sha) is not str or DIGEST.fullmatch(expected_sha) is None:
        raise ValueError('Require an independently recorded model-manifest SHA-256.')
    digest, raw = read_bound(manifest, 65536, cancelled, retain=True)
    if digest != expected_sha:
        raise ValueError('Model manifest SHA-256 mismatch.')
    meta = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    if (type(meta) is not dict or set(meta) != {'schema', 'repository', 'revision', 'files'}
            or meta['schema'] != SCHEMA or type(meta['repository']) is not str
            or meta['repository'] not in REPOSITORIES or type(meta['revision']) is not str
            or re.fullmatch('[0-9a-f]{40}', meta['revision']) is None
            or type(meta['files']) is not dict or set(meta['files']) != ASSETS
            or any(type(v) is not str or DIGEST.fullmatch(v) is None for v in meta['files'].values())):
        raise ValueError('Expected the exact reviewed Community-1 asset inventory.')
    if snapshot is not None:
        snapshot = Path(snapshot).absolute()
        if snapshot.is_relative_to(pack):
            raise ValueError('Private model staging must be outside the supplied pack.')
        snapshot.mkdir(mode=0o700)
    config = None
    for name in sorted(ASSETS):
        check(cancelled)
        path = pack / name
        _ordinary(path.parent, directory=True)
        if _ordinary(path).st_size == 0:
            raise ValueError('Empty model asset: ' + name)
        is_config = name == 'config.yaml'
        options = dict(retain=is_config, prefix_bytes=80)
        limit = 65536 if is_config else 2 * 1024**3
        if snapshot is None:
            actual, data = read_bound(path, limit, cancelled, **options)
        else:
            target = snapshot / name
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with target.open('xb') as sink:
                actual, data = read_bound(path, limit, cancelled, copy_to=sink, **options)
        # Inspect the prefix from the exact same descriptor and byte stream
        # as the digest, never an unbound second open of the model path.
        if not data or data.startswith(b'version https://git-lfs.github.com/spec/v1'):
            raise ValueError('Empty or Git LFS pointer model asset: ' + name)
        if actual != meta['files'][name]:
            raise ValueError('Model asset SHA-256 mismatch: ' + name)
        if is_config:
            config = bytes(data)
    check(cancelled)
    return pack, meta, config


def _verify_snapshot(snapshot, manifest, manifest_sha, expected_meta, cancelled):
    """Check actual private staged bytes and exact inventory before loading."""
    _, meta, config = verify_pack(snapshot, manifest, manifest_sha, cancelled=cancelled)
    if meta != expected_meta:
        raise ValueError('Private model snapshot manifest changed.')
    expected = {}
    for name in ASSETS:
        parts = name.split('/')
        expected.setdefault(snapshot, set()).add(parts[0])
        if len(parts) == 2:
            expected.setdefault(snapshot / parts[0], set()).add(parts[1])
    for directory, names in expected.items():
        check(cancelled)
        _ordinary(directory, directory=True)
        if {path.name for path in directory.iterdir()} != names:
            raise ValueError('Private model snapshot contains an unreviewed entry.')
    check(cancelled)
    return config


def _keys(value, keys):
    return type(value) is dict and set(value) == set(keys)


def _number(value, low, high):
    return type(value) in (int, float) and low <= value <= high


def local_configuration(config, pack):
    """Admit only the reviewed Community-1 structure; no fallback to hub IDs."""
    if (not _keys(config, ('dependencies', 'pipeline', 'params'))
            or config['dependencies'] != {'pyannote.audio': '4.0.0'}
            or not _keys(config['pipeline'], ('name', 'params'))
            or config['pipeline']['name'] != 'pyannote.audio.pipelines.SpeakerDiarization'):
        raise ValueError('Unsupported local diarization configuration.')
    p = config['pipeline']['params']
    if (not _keys(p, ('segmentation', 'embedding', 'plda', 'clustering',
                      'segmentation_batch_size', 'embedding_batch_size', 'embedding_exclude_overlap'))
            or p['clustering'] != 'VBxClustering'
            or any(p[key] != '$model/' + key for key in ('segmentation', 'embedding', 'plda'))
            or any(type(p[key]) is not int or not 1 <= p[key] <= 64
                   for key in ('segmentation_batch_size', 'embedding_batch_size'))
            or type(p['embedding_exclude_overlap']) is not bool):
        raise ValueError('Diarization configuration must use only the local reviewed subfolders.')
    params = config['params']
    if (not _keys(params, ('clustering', 'segmentation'))
            or not _keys(params['clustering'], ('threshold', 'Fa', 'Fb'))
            or not _keys(params['segmentation'], ('min_duration_off',))
            or not all(_number(params['clustering'][key], 0, 1) for key in ('threshold', 'Fa', 'Fb'))
            or not _number(params['segmentation']['min_duration_off'], 0, 1)):
        raise ValueError('Invalid reviewed diarization parameters.')
    local = dict(p)
    for name in ('segmentation', 'embedding', 'plda'):
        local[name] = {'checkpoint': str(pack), 'subfolder': name}
    return dict(dependencies=dict(config['dependencies']), pipeline=dict(name=config['pipeline']['name'], params=local),
                params={name: dict(value) for name, value in params.items()})


def _parse_yaml(data):
    import yaml

    class UniqueLoader(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            self.flatten_mapping(node)
            row = {}
            for key, value in node.value:
                k = self.construct_object(key, deep=deep)
                if type(k) is not str or k in row:
                    raise ValueError('Invalid or duplicate local YAML key.')
                row[k] = self.construct_object(value, deep=deep)
            return row

    return yaml.load(data, Loader=UniqueLoader)


def pcm_bytes(media, media_sha, duration_ms, *, cancelled=lambda: False):
    if type(duration_ms) is not int or not 1 <= duration_ms <= MAX_SECONDS * 1000:
        raise ValueError('Use a short qualification recording (up to 10 minutes).')
    media = Path(media).absolute()
    if _ordinary(media).st_size > MAX_PCM:
        raise ValueError('PCM exceeds the short qualification byte allowance.')
    info = verify_pcm_observation(media, media_sha, duration_ms, cancelled=cancelled)
    if (info['channels'], info['sample_rate_hz'], info['bits_per_sample']) != (1, 16000, 16):
        raise ValueError('Expected mono 16 kHz 16-bit PCM qualification input.')
    digest, data = read_bound(media, MAX_PCM, cancelled, retain=True)
    if digest != media_sha:
        raise ValueError('PCM changed before inference.')
    with wave.open(io.BytesIO(data), 'rb') as source:
        if source.getnframes() != info['frames']:
            raise ValueError('PCM decoder and independent sample count differ.')
        pcm = source.readframes(info['frames'])
    if len(pcm) != info['frames'] * 2:
        raise ValueError('PCM frame decoding was incomplete.')
    return pcm


def _deny_egress(event, args):
    if event in ('socket.connect', 'socket.connect_ex', 'socket.getaddrinfo', 'socket.bind',
                 'socket.gethostbyname', 'socket.gethostbyaddr', 'socket.getnameinfo',
                 'socket.sendto', 'socket.sendmsg', 'urllib.Request', 'subprocess.Popen',
                 'os.system', 'os.posix_spawn', 'os.exec', 'os.spawn', 'os.fork',
                 'os.forkpty', 'os.startfile', 'os.startfile/2'):
        raise PermissionError('Local diarization denies Python network and child commands.')


def _infer(config, pcm, cache, cancelled):
    # CLI is a fresh process. Never persist these settings in the installation.
    cache.mkdir(exist_ok=True)
    os.environ.update(HF_HOME=str(cache), HF_HUB_CACHE=str(cache / 'hub'),
                      HF_ASSETS_CACHE=str(cache / 'assets'), HF_XET_CACHE=str(cache / 'xet'),
                      TORCH_HOME=str(cache / 'torch'), XDG_CACHE_HOME=str(cache / 'xdg'),
                      HF_HUB_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
                      HF_HUB_DISABLE_IMPLICIT_TOKEN='1', PYANNOTE_METRICS_ENABLED='false',
                      OTEL_SDK_DISABLED='true', OMP_NUM_THREADS='1', MKL_NUM_THREADS='1')
    import numpy as np
    import torch
    import pyannote.audio
    from huggingface_hub.constants import HF_HUB_OFFLINE
    from pyannote.audio import Pipeline
    from pyannote.audio.telemetry import set_telemetry_metrics

    if pyannote.audio.__version__ != '4.0.4' or not HF_HUB_OFFLINE:
        raise RuntimeError('Require the reviewed pyannote.audio 4.0.4 offline process.')
    set_telemetry_metrics(False)
    torch.set_num_threads(1)
    check(cancelled)
    pipeline = Pipeline.from_pretrained(config, token=False, cache_dir=cache)
    if pipeline is None:
        raise RuntimeError('Local diarization pipeline could not be loaded.')
    pipeline.to(torch.device('cpu'))
    waveform = torch.from_numpy(np.frombuffer(pcm, dtype='<i2').astype('float32') / 32768).reshape(1, -1)

    def hook(*args, **kwargs):
        check(cancelled)

    result = pipeline({'waveform': waveform, 'sample_rate': 16000, 'uri': 'recording'}, hook=hook)
    check(cancelled)
    # Keep overlaps; the exclusive annotation is deliberately not substituted.
    return result.speaker_diarization, {'pyannote.audio': pyannote.audio.__version__, 'torch': torch.__version__}


def rttm_bytes(annotation, duration_ms, *, cancelled=lambda: False):
    check(cancelled)
    rows, labels = [], set()
    for segment, _, speaker in annotation.itertracks(yield_label=True):
        check(cancelled)
        a, b = _ms(float(segment.start)), _ms(float(segment.end))
        if not 0 <= a < b <= duration_ms or not _token(speaker):
            raise ValueError('Diarization interval or label cannot be admitted without review.')
        labels.add(speaker)
        if len(rows) >= 100000 or len(labels) > 12:
            raise ValueError('Diarization exceeds existing qualification bounds.')
        rows.append((a, b, speaker))

    def timestamp(ms):
        return f'{ms // 1000}.{ms % 1000:03d}'

    # Quantize both endpoints, then derive length. Independent rounding of
    # duration can otherwise move an interval past its measured end.
    data = bytearray()
    for a, b, speaker in sorted(rows):
        check(cancelled)
        data.extend(f'SPEAKER recording 1 {timestamp(a)} {timestamp(b-a)} <NA> <NA> {speaker} <NA> <NA>\n'.encode('utf-8'))
        if len(data) > MAX_ANNOTATION:
            raise ValueError('RTTM exceeds the qualification byte allowance.')
    check(cancelled)
    return bytes(data)


def run(media, pack, manifest, output, *, manifest_sha, media_sha, duration_ms,
        trust_reviewed_checkpoints=False, cancelled=lambda: False):
    if trust_reviewed_checkpoints is not True:
        raise ValueError('Explicit trust in reviewed pickle-capable checkpoints is required.')
    output = Path(output).absolute()
    parent = _ordinary(output.parent, directory=True)
    parent_identity = (parent.st_dev, parent.st_ino)
    if output.exists() or output.is_symlink():
        raise FileExistsError('Choose a new RTTM output path.')
    pack = Path(pack).absolute()
    if output.is_relative_to(pack):
        raise ValueError('Do not write qualification outputs into the reviewed model pack.')
    pcm = pcm_bytes(media, media_sha, duration_ms, cancelled=cancelled)
    # Windows may expose the system temp root using an 8.3 alias. Resolve
    # this internally selected root before allocation; never canonicalize
    # an externally supplied pack, manifest, media or output to bypass admission.
    temp_root = Path(gettempdir()).resolve(strict=True)
    _ordinary(temp_root, directory=True)
    with TemporaryDirectory(prefix='res07-diarization-', dir=temp_root) as directory:
        stage = Path(directory)
        snapshot = stage / 'model'
        pack, meta, _ = verify_pack(pack, manifest, manifest_sha,
                                    cancelled=cancelled, snapshot=snapshot)
        # Hash the actual staged files before pickle-capable model loading,
        # not just the input stream that was written to staging.
        config = _verify_snapshot(snapshot, manifest, manifest_sha, meta, cancelled)
        config = local_configuration(_parse_yaml(config), snapshot)
        started = monotonic()
        annotation, runtime = _infer(config, pcm, stage / 'cache', cancelled)
        elapsed = monotonic() - started
        data = rttm_bytes(annotation, duration_ms, cancelled=cancelled)
        # Check the consumed private snapshot too, not only the source pack.
        _verify_snapshot(snapshot, manifest, manifest_sha, meta, cancelled)
    digest = sha256(data).hexdigest()

    def require_parent():
        current = _ordinary(output.parent, directory=True)
        if (current.st_dev, current.st_ino) != parent_identity:
            raise ValueError('RTTM output directory changed before publication.')

    require_parent()
    # Stage on the destination filesystem. Disk-full, cancellation, and
    # validation errors must not expose a partial or unverified public RTTM.
    with TemporaryDirectory(prefix='.res07-publish-', dir=output.parent) as directory:
        staged = Path(directory) / 'recording.rttm'
        with staged.open('xb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        _, reviewed, _ = verify_pack(pack, manifest, manifest_sha, cancelled=cancelled)
        if reviewed != meta:
            raise ValueError('Reviewed model pack changed during inference.')
        observation = rttm_observation(media, staged, expected_media_sha256=media_sha,
            expected_rttm_sha256=digest, duration_ms=duration_ms, recording_id='recording',
            role='hypothesis', origin='observed_output', cancelled=cancelled)
        require_parent()
        check(cancelled)
        # No user callback between the final staged-byte check and commit.
        # This reduces accidental publication of a damaged staging file; it
        # is not an OS-level exclusion of same-account concurrent writers.
        _ordinary(staged)
        final_digest, _ = read_bound(staged, MAX_ANNOTATION, lambda: False)
        if final_digest != digest:
            raise ValueError('Staged RTTM changed before publication.')
        require_parent()
        publish_file_no_replace(staged, output)
    # The exclusive rename is the commit point. A late cancellation cannot
    # retroactively fail the published result; still verify its actual bytes.
    actual, _ = read_bound(output, MAX_ANNOTATION, lambda: False)
    if actual != digest:
        raise ValueError('Published RTTM differs from checked observation.')
    return dict(schema='res07-local-diarization-run-v1', model=meta, manifest_sha256=manifest_sha,
                media_sha256=media_sha, duration_ms=duration_ms, rttm_sha256=digest,
                runtime=runtime, device='cpu', elapsed_seconds=elapsed, observation=observation,
                inference='PIPELINE_RETURNED', quality='NOT_RUN', listening='NOT_RUN',
                os_network_isolation='NOT_RUN', distribution='NOT_CERTIFIED', acceptance='NOT_CERTIFIED')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('media', 'pack', 'manifest', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--manifest-sha', required=True)
    parser.add_argument('--media-sha', required=True)
    parser.add_argument('--duration-ms', required=True, type=int)
    parser.add_argument('--trust-reviewed-checkpoints', action='store_true')
    args = vars(parser.parse_args())
    # Apply only in the dedicated command process, not in an embedding app.
    sys.dont_write_bytecode = True
    sys.addaudithook(_deny_egress)
    print(json.dumps(run(**args), ensure_ascii=True, allow_nan=False, indent=2))


if __name__ == '__main__':
    main()
