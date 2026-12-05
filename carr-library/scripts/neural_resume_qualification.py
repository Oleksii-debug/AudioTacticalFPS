"""Bounded local neural music qualification using the existing product adapter.

No dependency installation, downloads, uploads or model substitutions. The
caller supplies an independently reviewed complete local asset manifest.
"""
from __future__ import annotations

import argparse
from array import array
import hashlib
import json
import math
from pathlib import Path
import shutil
import sys
import time
import wave


RATE = 48000


def require(condition, message):
    if not condition:
        raise ValueError(message)


def plan(engine, settings, mode, max_chunk_seconds):
    require(engine in ('ace-step', 'musicgen'), 'Choose an explicit neural engine.')
    require(mode in ('short', 'resume'), 'Choose short or resume.')
    require(type(max_chunk_seconds) is int and 10 <= max_chunk_seconds <= 120,
            'Chunk budget must be an integer from 10 to 120 seconds.')
    chunk = 25 if engine == 'musicgen' else settings.get('chunk_seconds', 30)
    require(type(chunk) is int and 10 <= chunk <= 120, 'Invalid manifest chunk duration.')
    if mode == 'resume':
        require(chunk <= max_chunk_seconds, 'Manifest chunk duration exceeds the explicit probe budget.')
    return (2, [2 * RATE]) if mode == 'short' else (chunk + 2, [chunk * RATE, 2 * RATE])


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def identity(path, digest):
    require(path.is_file() and not path.is_symlink(), 'Missing or redirected evidence file.')
    before = path.stat()
    require(before.st_nlink == 1 and not getattr(before, 'st_file_attributes', 0) & 0x400,
            'Evidence file must have exactly one link and no reparse point.')
    sha = digest(path)
    after = path.stat()
    key = lambda st: (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_nlink)
    require(key(before) == key(after), 'Checkpoint changed during inspection.')
    return key(after), sha


def checked_json(path, digest, maximum=16 * 1024**2):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= maximum,
            'Missing, redirected or oversized JSON evidence.')
    before = identity(path, digest)
    with path.open('rb') as source:
        data = source.read(maximum + 1)
    require(len(data) <= maximum and hashlib.sha256(data).hexdigest() == before[1]
            and identity(path, digest) == before, 'JSON evidence changed during reading.')

    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'Duplicate JSON evidence key.')
            result[key] = value
        return result

    def nonfinite(value):
        raise ValueError(f'Nonfinite JSON evidence value: {value}.')

    return json.loads(data.decode('utf-8'), object_pairs_hook=unique, parse_constant=nonfinite)


def checkpoint(work, frames, engine, digest, expected_settings):
    require(work.is_dir() and not work.is_symlink(), 'Missing or redirected checkpoint directory.')
    state = checked_json(work / 'state.json', digest)
    require(isinstance(state, dict) and type(state.get('schema_version')) is int
            and state['schema_version'] == 1 and isinstance(state.get('settings'), dict)
            and isinstance(state.get('chunks'), dict), 'Invalid checkpoint schema.')
    settings = state['settings']
    settings_hash = hashlib.sha256(canonical(settings).encode('utf-8')).hexdigest()
    require(state.get('settings_sha256') == settings_hash
            and all(k in settings and canonical(settings[k]) == canonical(v)
                    for k, v in expected_settings.items()),
            'Checkpoint settings do not bind the requested score and model.')
    records = state['chunks']
    require(set(records) == {str(n) for n in range(len(frames))}, 'Unexpected accepted chunk count.')
    identities = []
    parent = None
    for n, count in enumerate(frames):
        path = work / f'part-{n:08d}.wav'
        require(path.is_file() and not path.is_symlink(), 'Missing or redirected accepted chunk.')
        current = identity(path, digest)
        record = records[str(n)]
        require(isinstance(record, dict) and 'parent_sha256' in record
                and type(record.get('frames')) is int and record['frames'] == count
                and record.get('sha256') == current[1]
                and record.get('parent_sha256') == (parent if engine == 'musicgen' else None),
                'Accepted chunk receipt does not bind its exact PCM and parent.')
        with wave.open(str(path), 'rb') as audio:
            require((audio.getnframes(), audio.getframerate(), audio.getnchannels(), audio.getsampwidth())
                    == (count, RATE, 1, 2), 'Accepted chunk PCM geometry differs.')
        identities.append(current)
        parent = current[1]
    return identities, settings_hash


def pcm_summary(paths):
    """Independently measure concatenated PCM16 bytes and integer peak in bounded blocks."""
    result = hashlib.sha256()
    peak = 0
    for path in paths:
        with wave.open(str(path), 'rb') as audio:
            remaining = audio.getnframes()
            while remaining:
                count = min(remaining, 32768)
                block = audio.readframes(count)
                require(len(block) == count * 2, 'Truncated PCM payload.')
                result.update(block)
                values = array("h")
                values.frombytes(block)
                if sys.byteorder != "little":
                    values.byteswap()
                peak = max(peak, abs(min(values)), abs(max(values)))
                remaining -= count
    return result.hexdigest(), peak


def pcm_digest(paths):
    return pcm_summary(paths)[0]


def run_probe(*, engine, manifest, mode, max_chunk_seconds, output, ffmpeg,
              render, digest, measure_peak, measure_loudness):
    duration, frames = plan(engine, manifest.settings, mode, max_chunk_seconds)
    output = Path(output)
    require(output.is_absolute() and output.suffix.lower() == '.wav' and output.parent.is_dir(),
            'Choose an absolute new WAV in an existing directory.')
    require(not output.is_symlink(), 'Output must not be a redirected path.')
    output = output.resolve()
    root = Path(manifest.root).resolve(strict=True)
    require(not output.resolve().is_relative_to(root), 'Output must be outside the model installation.')
    work = output.with_name(output.stem + '.music-work')
    receipt_path = output.with_suffix('.music.json')
    forbidden = (output.with_suffix('.mid'), output.with_suffix('.sfx.json'))
    def absent(paths):
        return not any(p.exists() or p.is_symlink() for p in paths)
    family = (output, work, receipt_path, *forbidden,
              output.with_name(output.stem + '.wav.music.lock'))
    require(absent(family), 'Choose a completely new probe output stem.')
    manifest.verify(require_complete=True)
    model_identity = canonical(manifest.cache_identity())
    settings = dict(duration=duration, sample_rate=RATE, mood='bright', tempo=100.0, seed=107,
                    gain=.18, engine=engine, manifest=manifest, ffmpeg=ffmpeg,
                    description='Original gentle instrumental piano and strings, no vocals.',
                    max_output_bytes=sum(frames) * 2 + 4096)
    expected_settings = {k: settings[k] for k in
                         ('engine', 'sample_rate', 'mood', 'tempo', 'seed', 'gain', 'description')}
    expected_settings.update(frames=sum(frames), model=json.loads(model_identity))
    elapsed = time.monotonic()
    first = None
    first_settings_hash = None
    if mode == 'resume':
        stopped = False
        def stop_after_chunk(_message):
            nonlocal stopped
            stopped = True
        try:
            render(output, **settings, cancelled=lambda: stopped, on_status=stop_after_chunk)
        except InterruptedError:
            require(stopped, 'Interrupted before the first accepted chunk callback.')
        else:
            raise ValueError('The renderer did not stop after the first accepted chunk.')
        require(absent((output, receipt_path, *forbidden)), 'Cancellation published final output or a companion.')
        partial, first_settings_hash = checkpoint(work, frames[:1], engine, digest, expected_settings)
        first = partial[0]
    result = render(output, **settings)
    render_elapsed = time.monotonic() - elapsed
    actual, settings_hash = checkpoint(work, frames, engine, digest, expected_settings)
    if first is not None:
        require(first == actual[0] and first_settings_hash == settings_hash,
                'Resume rewrote or substituted the accepted first chunk or its settings.')
    require(absent(forbidden), 'Neural generation published an unrelated companion.')
    provenance = result['provenance']
    receipt_identity = identity(receipt_path, digest)
    state_identity = identity(work / 'state.json', digest)
    require(type(provenance.get('schema_version')) is int and provenance['schema_version'] == 1
            and canonical(provenance['model']) == model_identity
            and all(canonical(provenance[k]) == canonical(settings[k])
                    for k in ('mood', 'tempo', 'seed', 'description'))
            and all(type(provenance[k]) is int for k in
                    ('frames', 'sample_rate', 'channels', 'chunks', 'reused_chunks')),
            'Final output does not bind the requested model and score.')
    require(Path(result['path']) == output and Path(result['manifest']) == receipt_path
            and result['midi'] is None and provenance['engine'] == engine
            and provenance['frames'] == sum(frames) and provenance['sample_rate'] == RATE
            and provenance['channels'] == 1 and provenance['chunks'] == len(frames)
            and provenance['reused_chunks'] == int(first is not None)
            and provenance.get('settings_sha256') == settings_hash
            and canonical(checked_json(receipt_path, digest)) == canonical(provenance),
            'Final output provenance does not match the probe.')
    expected_sha = provenance['sha256']
    output_identity = identity(output, digest)
    require(output_identity[1] == expected_sha, 'Final WAV differs from its receipt.')
    with wave.open(str(output), 'rb') as audio:
        require((audio.getnframes(), audio.getframerate(), audio.getnchannels(), audio.getsampwidth())
                == (sum(frames), RATE, 1, 2), 'Final PCM geometry differs.')
    actual_pcm = pcm_summary([output])
    require(pcm_summary([work / f'part-{n:08d}.wav' for n in range(len(frames))]) == actual_pcm,
            'Final PCM differs from the accepted chunk sequence.')
    measured_sample_peak = actual_pcm[1]
    peak = measure_peak(output)
    require(all(type(peak[k]) is int for k in ('frames', 'sample_rate', 'channels'))
            and (peak['frames'], peak['sample_rate'], peak['channels']) == (sum(frames), RATE, 1)
            and type(peak['peak']) in (int, float) and peak['peak'] == measured_sample_peak / 32768
            and 0 < measured_sample_peak < 32767 and peak['clipped'] is False,
            'Silent, clipped, misreported peak or wrong-geometry PCM.')
    loudness = measure_loudness(output, ffmpeg=ffmpeg)
    require(all(type(loudness[k]) in (int, float) and math.isfinite(loudness[k])
                for k in ('integrated_lufs', 'true_peak_dbfs', 'loudness_range_lu'))
            and loudness['true_peak_dbfs'] < 0 and loudness['loudness_range_lu'] >= 0,
            'Nonfinite loudness, negative loudness range or true-peak overload.')
    manifest.verify(require_complete=True)
    require(canonical(manifest.cache_identity()) == model_identity,
            'Model identity changed during qualification.')
    require(absent(forbidden) and identity(output, digest) == output_identity
            and identity(receipt_path, digest) == receipt_identity
            and identity(work / 'state.json', digest) == state_identity
            and checkpoint(work, frames, engine, digest, expected_settings) == (actual, settings_hash),
            'Final WAV, receipt or accepted checkpoints changed during qualification.')
    return dict(status='PASS', engine=engine, mode=mode, device=manifest.settings.get('device', 'cpu'),
                duration_seconds=duration, frames=sum(frames), sample_rate=RATE, chunks=len(frames),
                reused_chunks=provenance['reused_chunks'], first_chunk_retained=first is not None,
                chunk_sha256=[x[1] for x in actual], audio_sha256=expected_sha,
                elapsed_seconds=round(render_elapsed, 3), peak_pcm16=measured_sample_peak,
                **{k: loudness[k] for k in ('integrated_lufs', 'true_peak_dbfs', 'loudness_range_lu')},
                full_duration_neural_composition='NOT_RUN', listening='NOT_RUN', nvda='NOT_RUN',
                os_network_isolation='NOT_ASSERTED', asset_uploads='NONE')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--engine', choices=('ace-step', 'musicgen'), required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--mode', choices=('short', 'resume'), required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--ffmpeg', type=Path)
    parser.add_argument('--max-chunk-seconds', type=int, default=30)
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[1] / 'src'
    sys.path.insert(0, str(source))
    from carr_library.audio import music, model_manifest, ffmpeg as dsp
    for module in (music, model_manifest, dsp):
        require(Path(module.__file__).resolve().is_relative_to(source), 'Not running the checked-out product source.')
    from musicgen_qualification import child_memory_measurement
    binary = args.ffmpeg or shutil.which('ffmpeg')
    require(binary is not None, 'Select an installed FFmpeg executable.')
    binary = Path(binary).resolve(strict=True)
    manifest = model_manifest.LocalModelManifest.load(args.manifest, engine=args.engine)
    result = run_probe(engine=args.engine, manifest=manifest, mode=args.mode,
                       max_chunk_seconds=args.max_chunk_seconds, output=args.output.absolute(), ffmpeg=binary,
                       render=music.render_music, digest=model_manifest.digest_file,
                       measure_peak=dsp.measure_peak, measure_loudness=dsp.measure_loudness)
    result.update(child_memory_measurement())
    result['source_blob_sha256'] = {Path(m.__file__).name: model_manifest.digest_file(Path(m.__file__))
                                    for m in (music, model_manifest, dsp)}
    result['manifest_revision'] = manifest.revision
    print(json.dumps(result, sort_keys=True, allow_nan=False), flush=True)


if __name__ == '__main__':
    main()
