"""Diagnostic-only identical-input decoding repeatability, not quality acceptance."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

import public_windows_asr_robustness as stress
import public_windows_asr_uk_quality as uk
import public_windows_asr_probe as base

ROOT = base.ROOT
CORPORA = {
    'uk': (uk.CORPUS_REVISION, uk.CORPUS_PATH, uk.CORPUS_SHA256, uk.CORPUS_BYTES, [9, 10, 11]),
    'en': ('0b98f0538af50329c9b336824d7d697c594b9c26', 'en_us/test-00000-of-00001.parquet',
           '6428a4d04d3aac29e16b45e039bb1470a8bd7aa334cf92f7984c9c520d1f234d', 401722686, [6, 7, 8]),
}


def extract(work, output):
    tools = work / 'holdout-arrow-wheels'
    tools.mkdir()
    receipt = base.acquire_wheel(uk.PYARROW_WHEEL, tools)
    base.write_json(output / 'pyarrow-acquisition.json', receipt)
    target = work / 'holdout-arrow'
    subprocess.run([sys.executable, '-m', 'pip', '--isolated', 'install', '--no-index',
        '--only-binary=:all:', '--no-deps', '--no-compile', '--no-cache-dir', '--target', str(target),
        str(tools / uk.PYARROW_WHEEL), str(work / 'wheelhouse' / uk.NUMPY_WHEEL)], check=True, timeout=180)
    sys.path.insert(0, str(target))
    import pyarrow
    import pyarrow.parquet as parquet
    if pyarrow.__version__ != '19.0.1':
        raise ValueError('Unexpected Parquet reader.')
    sources = {}
    attribution = {'dataset': 'Google FLEURS, Google and FLEURS authors/contributors',
                   'dataset_url': 'https://huggingface.co/datasets/google/fleurs',
                   'paper': 'https://arxiv.org/abs/2205.12446',
                   'license': 'CC-BY-4.0', 'license_url': 'https://creativecommons.org/licenses/by/4.0/',
                   'transformations': 'Unchanged extracted audio; derived PCM and fixed EN→UK concatenation.'}
    for lang, (revision, path, digest, size, indices) in CORPORA.items():
        local = work / ('holdout-' + lang + '.parquet')
        url = f'https://huggingface.co/datasets/google/fleurs/resolve/{revision}/{path}'
        acquisition = base.download(url, local, digest, size)
        batch = next(parquet.ParquetFile(local).iter_batches(batch_size=max(indices)+1,
                     columns=['id', 'audio', 'transcription'])).to_pylist()
        if len(batch) != max(indices)+1:
            raise ValueError('Incomplete fixed corpus selection.')
        sources[lang] = []
        for i in indices:
            row = batch[i]
            raw = row['audio'].get('bytes')
            reference = row['transcription']
            if type(raw) is not bytes or not 1 <= len(raw) <= 64 * 1024**2:
                raise ValueError('Invalid embedded audio.')
            if type(reference) is not str or not reference.strip() or len(reference) > 2000:
                raise ValueError('Invalid reference.')
            suffix = '.flac' if raw.startswith(b'fLaC') else '.wav' if raw[:4] == b'RIFF' and raw[8:12] == b'WAVE' else None
            if suffix is None:
                raise ValueError('Unexpected audio encoding.')
            audio = output / f'{lang}-{i:03d}{suffix}'
            with audio.open('xb') as f:
                f.write(raw)
            sources[lang].append({'row_index': i, 'id': row['id'], 'audio': audio.name,
                                  'sha256': base.sha(audio), 'reference': reference})
        attribution[lang] = {'revision': revision, 'file': path, 'selection': indices,
                             'acquisition': acquisition, 'reference_field': 'transcription'}
    if len({s['sha256'] for rows in sources.values() for s in rows}) != 6:
        raise ValueError('Holdout contains repeated audio.')
    base.write_json(output / 'attribution.json', attribution)
    base.write_json(output / 'sources.json', sources)
    return sources


MODES = ('default', 'zero-temperature')
REPEATS = 3

def target(args):
    output = args.evidence_dir / 'holdout'
    report = {'status': 'RUNNING', 'source_commit': args.source_commit, 'observations': [],
              'scope': 'identical mixed PCM repeatability; no quality or supplied-worker acceptance'}
    try:
        if sys.platform != 'win32' or sys.version_info[:3] != (3, 11, 18):
            raise ValueError('Use the pinned Windows CPython 3.11.18 interpreter.')
        def audit(event, _):
            if event in {'socket.connect', 'socket.getaddrinfo', 'urllib.Request', 'http.client.connect'}:
                raise PermissionError('Network forbidden during inference.')
        sys.addaudithook(audit)
        import faster_whisper
        from faster_whisper.audio import decode_audio
        base.require_bundled_native_modules(report, Path(sys.executable).parent, phase='holdout_imports')
        sources = json.loads((output / 'sources.json').read_text(encoding='utf-8'))
        model = faster_whisper.WhisperModel(str(args.work_dir / 'faster-whisper-small'),
                    device='cpu', compute_type='int8', cpu_threads=2, num_workers=1, local_files_only=True)
        for pair, (u, e) in enumerate(zip(sources['uk'], sources['en'], strict=True)):
            audio = []
            for item in (u, e):
                path = output / item['audio']
                if path.parent != output or base.sha(path) != item['sha256']:
                    raise ValueError('Holdout audio changed.')
                audio.append(decode_audio(str(path), sampling_rate=stress.RATE))
            directory = output / f'pair-{pair}'
            directory.mkdir()
            samples, ref, transform = stress.make_cases(*audio, u['reference'], e['reference'])['en-uk']
            path = directory / 'en-uk.wav'
            stress.write_pcm(path, samples)
            case = {'frames': stress.inspect_pcm(path), 'sha256': base.sha(path),
                    'reference': ref, 'transform': transform}
            base.write_json(directory / 'case.json', case)
            for repeat in range(REPEATS):
                # Counterbalance order without altering the input or decoder options.
                for mode in (MODES if (pair + repeat) % 2 == 0 else MODES[::-1]):
                    temperatures = []
                    options = []
                    def transcribe(pcm, **kwargs):
                        if mode == 'zero-temperature':
                            kwargs['temperature'] = 0.0
                        generated, info = model.transcribe(pcm, **kwargs)
                        configured = list(info.transcription_options.temperatures)
                        if not configured or any(not stress.finite_number(x) or x < 0 for x in configured):
                            raise ValueError('Invalid actual temperature settings.')
                        if mode == 'zero-temperature' and configured != [0.0]:
                            raise ValueError('Runtime did not apply fixed zero temperature.')
                        options.extend(configured)
                        def capture():
                            for segment in generated:
                                t = segment.temperature
                                if not stress.finite_number(t) or t not in configured:
                                    raise ValueError('Unexpected segment sampling temperature.')
                                temperatures.append(t)
                                yield segment
                        return capture(), info
                    started = time.monotonic()
                    result = stress.decode_unsplit(transcribe, stress.bound_stress_pcm(path, case),
                                frames=case['frames'], selected='auto', vad_filter=False, multilingual=False)
                    report['observations'].append({'pair': pair, 'repeat': repeat, 'mode': mode,
                        'audio_sha256': case['sha256'], 'reference': ref,
                        'configured_temperatures': options, 'segment_temperatures': temperatures,
                        'elapsed_seconds': time.monotonic()-started, **result,
                        'transcript': ' '.join(s['text'].strip() for s in result['segments']).strip()})
                base.write_json(output / 'inference.json', report)
        if len(report['observations']) != 3 * REPEATS * len(MODES):
            raise ValueError('Incomplete identical-input matrix.')
        base.require_bundled_native_modules(report, Path(sys.executable).parent, phase='holdout_inference')
        report['status'] = 'PASS'
    except BaseException as e:
        report.update(status='FAIL', error_type=type(e).__name__, error=str(e))
        raise
    finally:
        base.write_json(output / 'inference.json', report)

def score_rows(rows, cases, quality):
    expected = {(pair, mode, repeat) for pair in range(3) for mode in MODES for repeat in range(REPEATS)}
    seen = set()
    scores = []
    for row in rows:
        key = (row['pair'], row['mode'], row['repeat'])
        if key not in expected or key in seen:
            raise ValueError('Unexpected or duplicate repeat observation.')
        seen.add(key)
        case = cases[key[0]]
        duration = case['frames'] / stress.RATE
        if row['audio_sha256'] != case['sha256'] or row['reference'] != case['reference']:
            raise ValueError('Identical-input receipt differs.')
        if (row['inference_completed'] is not True or row['decoder_calls'] != 1
                or not stress.finite_number(row['duration']) or abs(row['duration']-duration) > 0.020000001
                or not stress.finite_number(row['language_probability']) or not 0 <= row['language_probability'] <= 1
                or type(row['detected_language']) is not str or not row['detected_language']):
            raise ValueError('Invalid repeat metadata.')
        configured, temperatures, segments = row['configured_temperatures'], row['segment_temperatures'], row['segments']
        if (not configured or any(not stress.finite_number(x) or x < 0 for x in configured)
                or key[1] == 'zero-temperature' and configured != [0.0]
                or len(temperatures) != len(segments) or any(t not in configured for t in temperatures)):
            raise ValueError('Invalid temperature receipt.')
        previous, overrun = 0., 0.
        for segment in segments:
            start, end = segment['start'], segment['end']
            if (not stress.finite_number(start) or not stress.finite_number(end)
                    or not previous <= start <= end or type(segment['text']) is not str):
                raise ValueError('Invalid repeat segment.')
            previous, overrun = start, max(overrun, end-duration)
        transcript = ' '.join(s['text'].strip() for s in segments).strip()
        if transcript != row['transcript']:
            raise ValueError('Transcript differs from segments.')
        w = quality.review_recognized_words(case['reference'], transcript)
        c = quality.review_recognized_characters(case['reference'], transcript)
        scores.append({'pair': key[0], 'mode': key[1], 'repeat': key[2], 'audio_sha256': case['sha256'],
            'configured_temperatures': configured, 'segment_temperatures': temperatures,
            'detected_language': row['detected_language'], 'transcript': transcript, 'segments': segments,
            'word_errors': w['word_errors'], 'reference_words': w['reference_words'],
            'character_errors': c['character_errors'], 'reference_characters': c['reference_characters'],
            'WER': w['word_error_rate'], 'CER': c['character_error_rate'],
            'boundary': 'PASS' if overrun <= 0.020000001 else 'FAIL'})
    if seen != expected:
        raise ValueError('Incomplete repeat observations.')
    groups = []
    for pair in range(3):
        for mode in MODES:
            subset = [r for r in scores if r['pair'] == pair and r['mode'] == mode]
            groups.append({'pair': pair, 'mode': mode, 'audio_sha256': subset[0]['audio_sha256'],
                'distinct_transcripts': len({r['transcript'] for r in subset}),
                'distinct_segment_sequences': len({json.dumps(r['segments'], sort_keys=True) for r in subset}),
                'positive_temperature_runs': sum(any(t > 0 for t in r['segment_temperatures']) for r in subset),
                'WER_range': [min(r['WER'] for r in subset), max(r['WER'] for r in subset)],
                'CER_range': [min(r['CER'] for r in subset), max(r['CER'] for r in subset)],
                'boundary_failures': sum(r['boundary'] == 'FAIL' for r in subset)})
    return scores, groups


def host(args):
    work, evidence = args.work_dir, args.evidence_dir
    output = evidence / 'holdout'
    output.mkdir()
    previous = json.loads((evidence / 'summary.json').read_text(encoding='utf-8'))
    head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    if (head != args.source_commit or previous.get('source_commit') != head
            or previous.get('status') != 'PASS' or previous.get('model_inference') != 'PASS'
            or previous.get('dependency_lock_sha256') != base.EXPECTED_LOCK_SHA256):
        raise ValueError('First complete the exact runtime bootstrap.')
    runtime = work / 'extracted/python'
    model = work / 'faster-whisper-small'
    before = base.inventory(runtime)
    if before != json.loads((evidence / 'runtime-file-inventory.json').read_text(encoding='utf-8')):
        raise ValueError('Runtime inventory changed.')
    builder = base.load_module('holdout_builder', ROOT / 'packaging/build_supplied_asr_companion.py')
    native = builder.NATIVE.verify_native_runtime(work / 'provenance/native-runtime')
    if native != previous['native_supplement']:
        raise ValueError('Native supplement changed.')
    def verify_model():
        for name, (_size, checksum) in base.MODEL_FILES.items():
            if base.sha(model / name) != checksum:
                raise ValueError('Pinned model changed.')
    verify_model()
    sources = extract(work, output)
    from carr_library.audio.model_manifest import offline_environment
    env = offline_environment()
    for key in list(env):
        if key.upper().startswith(('PYTHON', 'PIP_', 'UV_', 'CONDA', 'VIRTUAL_ENV')):
            env.pop(key, None)
    env.update(OMP_NUM_THREADS='2', MKL_NUM_THREADS='2', PYTHONUTF8='1')
    command = [str(runtime / 'python.exe'), '-B', '-I', str(Path(__file__).resolve()), '--target',
               '--work-dir', str(work), '--evidence-dir', str(evidence), '--source-commit', head]
    # -I removes the script directory; explicitly bootstrap only the repository scripts path.
    command = [str(runtime / 'python.exe'), '-B', '-I', '-c',
               'import runpy,sys; p=sys.argv.pop(1); sys.path.insert(0,p); runpy.run_path(sys.argv.pop(1),run_name="__main__")',
               str(ROOT / 'scripts'), str(Path(__file__).resolve()), *command[4:]]
    with (output / 'inference.log').open('w', encoding='utf-8') as log:
        subprocess.run(command, cwd=evidence, env=env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=1800)
    report = json.loads((output / 'inference.json').read_text(encoding='utf-8'))
    if (report['status'] != 'PASS' or report['source_commit'] != head
            or report.get('loaded_vc_or_openmp_all_bundled') is not True):
        raise ValueError('Incomplete holdout inference.')
    verify_model()
    if base.inventory(runtime) != before or builder.NATIVE.verify_native_runtime(work / 'provenance/native-runtime') != native:
        raise ValueError('Runtime changed during inference.')
    for rows in sources.values():
        for item in rows:
            if base.sha(output / item['audio']) != item['sha256']:
                raise ValueError('Source audio changed.')
    quality = stress.load('holdout_host_quality', ROOT / 'src/carr_library/transcription_quality.py')
    cases = {}
    for pair in range(3):
        directory = output / f'pair-{pair}'
        case = json.loads((directory / 'case.json').read_text(encoding='utf-8'))
        stress.bound_stress_pcm(directory / 'en-uk.wav', case)
        if case['reference'] != sources['en'][pair]['reference']+' '+sources['uk'][pair]['reference']:
            raise ValueError('Reference changed.')
        cases[pair] = case
    scores, groups = score_rows(report['observations'], cases, quality)
    summary = {'status': 'EXECUTION_PASS', 'source_commit': head, 'model_revision': base.MODEL_REVISION,
               'runtime_unchanged': True, 'native_supplement_unchanged': True,
               'source_unchanged': True, 'native_egress': 'NOT_RUN', 'quality_acceptance': 'NOT_CLAIMED',
               'experiment': 'identical EN-UK PCM, three repeats per mode, default vs explicit temperature=0',
               'supplied_worker_execution': 'NOT_RUN', 'scores': scores, 'groups': groups}
    base.write_json(output / 'summary.json', summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target', action='store_true')
    parser.add_argument('--work-dir', type=lambda p: Path(p).absolute(), required=True)
    parser.add_argument('--evidence-dir', type=lambda p: Path(p).absolute(), required=True)
    parser.add_argument('--source-commit', required=True)
    args = parser.parse_args()
    (target if args.target else host)(args)
