"""Explicit disk-backed 1/3/10-hour assembly benchmark, with truthful fixtures.

Uses a genuinely generated short procedural score repeatedly, or the retained
output of the pinned ACE-Step qualifier with explicit receipt verification.
This verifies streaming, recovery and RIFF/RF64, not original neural hours.
No sparse files, fake headers, voice quality claims or public audio assets.
"""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from types import SimpleNamespace

from carr_library.audio.ffmpeg import concatenate, process_voice, wav_info
from carr_library.audio.jobs import ChunkCache, RenderCancelled, sha256_file
from carr_library.audio.music import generate_music


GENERATED_FIXTURE = ('Explicit repetitions of an actual local ACE-Step output; '
                     'not full-length original neural composition.')
BLOCK_SECONDS = 600
HOUR_SECONDS = 3600


def require(condition, message):
    if not condition:
        raise ValueError(message)


def write_new_json(path, value):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())


def generated_source_identity(source, receipt, tested_sha):
    """Bind only a real qualifier's retained PCM, recipe and first-run receipt.

    A receipt alone is not model evidence: the workflow first runs the existing
    pinned qualifier. This receiver verifies its actual local output bytes.
    """
    from acestep_turbo_inference_qualification import PIN, REPO, REVISION
    from carr_library.audio.jobs import read_json
    source, receipt = Path(source), Path(receipt)
    receipt_hash = sha256_file(receipt)
    record = read_json(receipt)
    recipe_path = source.with_suffix('.music.json')
    recipe_hash = sha256_file(recipe_path)
    recipe = read_json(recipe_path)
    profile_path = receipt.with_name('outpaint-profile.json')
    profile_hash = sha256_file(profile_path)
    profile = read_json(profile_path)
    require(isinstance(record, dict) and isinstance(recipe, dict), 'Invalid generated-source receipts.')
    require(all(record.get(name) == 'PASS' for name in (
        'status', 'actual_inference', 'parent_context_outpainting',
        'verified_pcm_assembly', 'cancellation', 'resume')),
        'Actual completed parent-context inference and resume evidence required.')
    count, duration = record.get('windows'), record.get('duration_seconds')
    require(type(count) is int and 2 <= count <= 12
            and type(duration) is int and duration == count * 10
            and BLOCK_SECONDS % duration == 0, 'Unsupported representative source duration.')
    require(record.get('tested_sha') == tested_sha and record.get('source_revision') == PIN
            and record.get('model_revision') == REVISION, 'Generated source revision differs.')
    require(isinstance(profile, dict) and profile.get('status') == 'PASS'
            and profile.get('rights') == 'test-only' and profile.get('tested_sha') == tested_sha
            and profile.get('continuation_mode') == 'right-outpaint-v1'
            and profile.get('outpaint_manifest_sha256') == record.get('manifest_sha256'),
            'Existing test-only profile receipt required.')
    model = recipe.get('model')
    require(recipe.get('engine') == 'ace-step' and isinstance(model, dict)
            and model.get('engine') == 'ace-step' and model.get('model_id') == REPO
            and model.get('license') == recipe.get('rights') == 'MIT'
            and model.get('revision') == REVISION
            and model.get('manifest_sha256') == record.get('manifest_sha256')
            and recipe.get('listening_acceptance') == 'NOT_RUN', 'Generated recipe identity differs.')
    frames = duration * 48000
    require(all(type(recipe.get(k)) is int for k in ('frames', 'sample_rate', 'channels'))
            and (recipe['frames'], recipe['sample_rate'], recipe['channels']) == (frames, 48000, 1),
            'Generated recipe PCM dimensions differ.')
    info = wav_info(source)
    source_hash = sha256_file(source)
    require((info.frames, info.rate, info.channels) == (frames, 48000, 1)
            and source_hash == recipe.get('sha256') == record.get('final_sha256'),
            'Actual generated PCM differs from the accepted output.')
    require(sha256_file(receipt) == receipt_hash and sha256_file(recipe_path) == recipe_hash
            and sha256_file(profile_path) == profile_hash,
            'Generated source receipts changed while receiving.')
    return dict(tested_sha=tested_sha, engine='ace-step', source_revision=PIN,
                model_id=REPO, model_license='MIT', model_revision=REVISION,
                manifest_sha256=record['manifest_sha256'],
                source_sha256=source_hash, receipt_sha256=receipt_hash,
                recipe_sha256=recipe_hash, test_profile_sha256=profile_hash,
                rights='Existing test-only profile; no distribution clearance.',
                source_frames=frames, source_seconds=duration,
                distinct_generated_windows=count, classification=GENERATED_FIXTURE)


def verify_repetition(output, source, repetitions):
    """Compare every output PCM byte with its declared source sequence, bounded RAM."""
    from carr_library.audio.jobs import verified_reader
    require(type(repetitions) is int and repetitions > 0, 'Invalid repetition count.')
    expected, actual = wav_info(source), wav_info(output)
    require((actual.frames, actual.rate, actual.channels) ==
            (expected.frames * repetitions, expected.rate, expected.channels),
            'Repeated PCM geometry differs.')
    digest, compared = sha256(), 0
    with verified_reader(source) as reference, verified_reader(output) as final:
        final.seek(actual.data_offset)
        for _ in range(repetitions):
            reference.seek(expected.data_offset)
            remaining = expected.data_size
            while remaining:
                block = reference.read(min(1024 * 1024, remaining))
                require(bool(block) and final.read(len(block)) == block,
                        'Repeated PCM payload differs from the declared sequence.')
                digest.update(block)
                compared += len(block)
                remaining -= len(block)
    require(compared == actual.data_size, 'Unexpected repeated PCM payload extent.')
    return dict(pcm_sha256=digest.hexdigest(), compared_pcm_bytes=compared,
                complete_input_blocks=repetitions)


def _generated_binding(root, ffmpeg, source, receipt, tested_sha):
    from carr_library.audio.jobs import read_json
    state = read_json(root / 'generated-state.json')
    require(isinstance(state, dict) and type(state.get('schema')) is int and state['schema'] == 1
            and state.get('classification') == GENERATED_FIXTURE,
            'Invalid generated assembly checkpoint.')
    require(state.get('source') == generated_source_identity(source, receipt, tested_sha)
            and state.get('ffmpeg_sha256') == sha256_file(ffmpeg),
            'Generated source or DSP executable changed after Stop.')
    require(sha256_file(root / 'stereo-score.wav') == state.get('stereo_sha256'),
            'Prepared stereo source changed after Stop.')
    ready = ChunkCache(root / 'cache', disk_budget_bytes=1024**3).get(state['cache_key'])
    require(ready is not None and ready[1] == state.get('cache_receipt'),
            'Retained generated block changed after Stop.')
    return state, ready


def prepare_generated(root, ffmpeg, source, receipt, tested_sha, network):
    """Stop halfway through an actual ten-hour assembly; leave durable source cache."""
    root = Path(root)
    identity = generated_source_identity(source, receipt, tested_sha)
    ffmpeg_hash = sha256_file(ffmpeg)
    require(not root.exists(), 'Choose a new generated assembly workspace.')
    required = 10 * HOUR_SECONDS * 48000 * 4 + 512 * 1024**2
    require(shutil.disk_usage(root.parent).free >= required,
            'Generated long assembly requires the full ten-hour PCM disk budget.')
    root.mkdir()
    stereo = process_voice(source, root / 'stereo-score.wav', ffmpeg=ffmpeg, sample_rate=48000)
    info = wav_info(stereo)
    require((info.frames, info.rate, info.channels) == (identity['source_frames'], 48000, 2),
            'Prepared stereo source has different timing.')
    key = sha256(('generated-repetition-v1:' + sha256_file(stereo)).encode()).hexdigest()
    block = root / 'ten-minute-block.wav'
    copies = BLOCK_SECONDS // identity['source_seconds']
    concatenate([stereo] * copies, block)
    block_check = verify_repetition(block, stereo, copies)
    cache = ChunkCache(root / 'cache', disk_budget_bytes=1024**3)
    ready = cache.seal(key, block, provenance={
        'classification': GENERATED_FIXTURE, 'source': identity, 'copies': copies})
    block.unlink()
    count = 10 * HOUR_SECONDS // BLOCK_SECONDS
    stop_segment = count // 2 + 1
    statuses, stopped, midpoint_bytes = [], False, None

    def observe(message):
        nonlocal stopped, midpoint_bytes
        statuses.append(message)
        print('10h explicit generated repetitions: ' + message, flush=True)
        if message == f'Assembling segment {stop_segment} of {count}':
            partials = list(root.glob('.assemble-*/assembled.wav'))
            require(len(partials) == 1, 'Expected one active assembly at the midpoint.')
            midpoint_bytes = partials[0].stat().st_size
            header_bytes = 80 if count * BLOCK_SECONDS * 48000 * 4 + 36 > 0xffffffff else 44
            require(midpoint_bytes == (stop_segment - 1) * BLOCK_SECONDS * 48000 * 4 + header_bytes,
                    'Observed midpoint PCM extent differs from copied segments.')
            stopped = True

    interrupted = root / 'interrupted-ten-hours.wav'
    try:
        concatenate([ready[0]] * count, interrupted, cancelled=lambda: stopped, on_status=observe)
    except RenderCancelled:
        require(stopped, 'Assembly stopped before its declared midpoint.')
    else:
        raise ValueError('Midpoint Stop was not observed.')
    require(statuses == [f'Assembling segment {i} of {count}' for i in range(1, stop_segment + 1)]
            and not interrupted.exists() and not list(root.glob('.assemble-*')),
            'Midpoint Stop left a published or partial output.')
    require(generated_source_identity(source, receipt, tested_sha) == identity
            and sha256_file(ffmpeg) == ffmpeg_hash
            and cache.get(key)[1] == ready[1], 'Stop changed accepted source or checkpoint.')
    state = dict(status='PASS', schema=1, classification=GENERATED_FIXTURE, source=identity,
                 ffmpeg_sha256=ffmpeg_hash, stereo_sha256=sha256_file(stereo),
                 cache_key=key, cache_receipt=ready[1], prepare_pid=os.getpid(),
                 copied_seconds_before_stop=(stop_segment - 1) * BLOCK_SECONDS,
                 observed_midpoint_file_bytes=midpoint_bytes,
                 midpoint_stop='PASS', cancelled_output_not_published='PASS',
                 block_verification=block_check, network=network)
    write_new_json(root / 'generated-state.json', state)
    return state


def resume_generated(root, ffmpeg, source, receipt, tested_sha, network):
    """A new process reopens the accepted cache; no model is called by this phase."""
    root = Path(root)
    state, ready = _generated_binding(root, ffmpeg, source, receipt, tested_sha)
    require(type(state.get('prepare_pid')) is int and state['prepare_pid'] != os.getpid(),
            'Recovery must execute in a different Python process.')
    block = ready[0]
    records = []
    for hours in (1, 3, 10):
        frames, count = hours * HOUR_SECONDS * 48000, hours * HOUR_SECONDS // BLOCK_SECONDS
        expected_bytes = frames * 4
        require(shutil.disk_usage(root).free >= expected_bytes + 256 * 1024**2,
                'Insufficient space for the actual generated long output.')
        output = root / f'{hours}-hours.wav'
        require(not output.exists(), 'A generated long output already exists.')
        start = monotonic()
        statuses = []

        def observe(message):
            statuses.append(message)
            print(f'{hours}h explicit generated repetitions: ' + message, flush=True)

        try:
            concatenate([block] * count, output, on_status=observe)
            require(statuses == [f'Assembling segment {i} of {count}' for i in range(1, count + 1)],
                    'Incomplete or duplicated assembly progress.')
            verification = verify_repetition(output, block, count)
            info = wav_info(output)
            with output.open('rb') as stream:
                container = stream.read(4).decode('ascii')
            require(container == ('RF64' if expected_bytes + 36 > 0xffffffff else 'RIFF'),
                    'Wrong long-output container.')
            records.append(dict(hours=hours, duration_seconds=info.seconds, frames=info.frames,
                sample_rate=info.rate, channels=info.channels, file_bytes=output.stat().st_size,
                container=container, elapsed_seconds=monotonic() - start,
                python_peak_rss_bytes=peak_rss(), sha256=sha256_file(output), **verification))
            require(_generated_binding(root, ffmpeg, source, receipt, tested_sha)[0] == state,
                    'Accepted inputs changed during assembly.')
        finally:
            output.unlink(missing_ok=True)
    return dict(status='PASS', classification=GENERATED_FIXTURE, source=state['source'],
                prepare_pid=state['prepare_pid'], resume_pid=os.getpid(),
                checkpoint_reopen='PASS', midpoint_stop=state['midpoint_stop'],
                copied_seconds_before_stop=state['copied_seconds_before_stop'],
                observed_midpoint_file_bytes=state['observed_midpoint_file_bytes'],
                cancelled_output_not_published=state['cancelled_output_not_published'],
                source_and_cache_unchanged='PASS', checks=records,
                recovery='Reassembly from the unchanged durable block; not byte-offset output resume.',
                fresh_neural_calls_during_assembly=0, full_length_original_neural_music='NOT_RUN',
                listening_quality='NOT_RUN', physical_keyboard_nvda='NOT_RUN',
                redistribution='NOT_RUN', network=network, source_network=state['network'])


def peak_rss():
    try:
        import resource
        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return value if sys.platform == 'darwin' else value * 1024
    except ImportError:
        return None


def run(root, ffmpeg, hours, sample_rate):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    source = root / 'original-short-score.wav'
    if not source.exists():
        generate_music(source, duration=10, sample_rate=sample_rate, mood='calm',
                       tempo=96, seed=42, ffmpeg=ffmpeg)
    stereo = root / 'stereo-score.wav'
    if not stereo.exists():
        process_voice(source, stereo, ffmpeg=ffmpeg, sample_rate=sample_rate)
    source_info = wav_info(stereo)
    assert source_info.frames == sample_rate * 10
    cache = ChunkCache(root / 'cache', disk_budget_bytes=1024**3)
    key = sha256(('benchmark-loop-v1:' + sha256_file(stereo)).encode()).hexdigest()
    ready = cache.get(key)
    if ready is None:
        block = root / 'ten-minute-block.wav'
        concatenate([stereo] * 60, block)
        ready = cache.seal(key, block, provenance={'fixture': 'repeated short procedural score', 'loops': 60})
        block.unlink()
    # Reopen the durable cache before continuing, as after a process restart.
    reopened = ChunkCache(root / 'cache', disk_budget_bytes=1024**3).get(key)
    assert reopened is not None and reopened[1]['sha256'] == ready[1]['sha256']
    chunk = reopened[0]
    checks = [0]

    def cancelled():
        checks[0] += 1
        return checks[0] > 3

    interrupted = root / 'interrupted.wav'
    try:
        concatenate([chunk] * 6, interrupted, cancelled=cancelled)
    except RenderCancelled:
        pass
    else:
        raise AssertionError('Cancellation was not observed.')
    assert not interrupted.exists(), 'Incomplete output was published.'
    records = []
    for count in hours:
        total = int(count * 3600 * sample_rate)
        expected_bytes = total * 4
        if shutil.disk_usage(root).free < expected_bytes + 256 * 1024**2:
            raise OSError('Insufficient space for the requested real streaming benchmark.')
        output = root / f'{count}-hours.wav'
        start = monotonic()
        concatenate([chunk] * (count * 6), output)
        elapsed = monotonic() - start
        info = wav_info(output)
        assert (info.frames, info.rate, info.channels) == (total, sample_rate, 2)
        with output.open('rb') as stream:
            header = stream.read(4).decode('ascii')
            stream.seek(info.data_offset)
            beginning = stream.read(128)
            stream.seek(info.data_offset + info.data_size - 128)
            ending = stream.read(128)
        with chunk.open('rb') as stream:
            chunk_info = wav_info(chunk)
            stream.seek(chunk_info.data_offset)
            assert beginning == stream.read(128)
            stream.seek(chunk_info.data_offset + chunk_info.data_size - 128)
            assert ending == stream.read(128)
        assert header == ('RF64' if expected_bytes + 36 > 0xffffffff else 'RIFF')
        records.append({'hours': count, 'duration_seconds': info.seconds, 'frames': info.frames,
            'file_bytes': output.stat().st_size, 'container': header, 'elapsed_seconds': elapsed,
            'python_peak_rss_bytes': peak_rss(), 'sample_rate': sample_rate,
            'sha256': sha256_file(output), 'complete_input_blocks': count * 6})
        output.unlink()
    return {'status': 'PASS', 'fixture': 'Repeated actual local procedural score; not full-length original neural music.',
        'source_sha256': sha256_file(source), 'checkpoint_reopen': 'PASS',
        'cancelled_output_not_published': 'PASS', 'checks': records,
        'neural_music_inference': 'NOT_RUN', 'listening_quality': 'NOT_RUN'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hours', nargs='+', type=int, default=[1, 3, 10])
    parser.add_argument('--sample-rate', type=int, choices=(8000, 48000), default=8000)
    parser.add_argument('--ffmpeg', type=Path, default=Path(shutil.which('ffmpeg') or 'ffmpeg'))
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--generated-source', type=Path)
    parser.add_argument('--generated-receipt', type=Path)
    parser.add_argument('--generated-phase', choices=('prepare', 'resume'))
    parser.add_argument('--work', type=Path)
    parser.add_argument('--tested-sha')
    parser.add_argument('--parent-netns')
    parser.add_argument('--blocked-ip')
    args = parser.parse_args()
    if any(n < 1 or n > 100 for n in args.hours):
        parser.error('Benchmark hours must be integers from 1 to 100.')
    generated = (args.generated_source, args.generated_receipt, args.generated_phase,
                 args.work, args.tested_sha)
    if any(value is not None for value in generated):
        if not all(value is not None for value in generated):
            parser.error('Generated qualification requires source, receipt, phase, work and tested SHA.')
        if args.sample_rate != 48000 or args.hours != [1, 3, 10]:
            parser.error('Generated qualification requires exactly 1/3/10 hours at 48 kHz.')
        source_root = Path(__file__).resolve().parents[1]
        actual = subprocess.check_output(['git', '-C', str(source_root), 'rev-parse', 'HEAD'], text=True).strip()
        require(actual == args.tested_sha, 'Generated qualification checkout differs.')
        subprocess.run(['git', '-C', str(source_root), 'diff', 'HEAD', '--exit-code', '--', 'src', 'scripts'], check=True)
        from carr_library.audio import ffmpeg as dsp, jobs
        require(all(Path(module.__file__).resolve().is_relative_to(source_root / 'src')
                    for module in (dsp, jobs)), 'Not executing the checked-out product source.')
        from acestep_turbo_outpaint_qualification import network_boundary
        network = network_boundary(SimpleNamespace(
            root=Path(sys.prefix), parent_netns=args.parent_netns, blocked_ip=args.blocked_ip))
        fn = prepare_generated if args.generated_phase == 'prepare' else resume_generated
        result = fn(args.work.absolute(), args.ffmpeg.resolve(strict=True),
                    args.generated_source.absolute(), args.generated_receipt.absolute(),
                    args.tested_sha, network)
        require(network_boundary(SimpleNamespace(
            root=Path(sys.prefix), parent_netns=args.parent_netns, blocked_ip=args.blocked_ip)) == network,
                'Generated qualification network boundary changed.')
        subprocess.run(['git', '-C', str(source_root), 'diff', 'HEAD', '--exit-code', '--', 'src', 'scripts'], check=True)
    else:
        if args.parent_netns or args.blocked_ip:
            parser.error('Network-bound receipt options require the generated-source route.')
        with TemporaryDirectory(prefix='carr-long-audio-', dir=args.report.parent) as temporary:
            result = run(temporary, args.ffmpeg, args.hours, args.sample_rate)
    write_new_json(args.report, result)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
