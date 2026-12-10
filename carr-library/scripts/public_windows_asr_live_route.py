"""Diagnostic-only matched holdout: real natural UK/EN FLEURS; no private data."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time

import public_windows_asr_robustness as stress
import public_windows_asr_uk_quality as uk
import public_windows_asr_probe as base
from runtime_language_switch import run_route, verify_route, context_partition_spans
import public_windows_asr_identity as identity
import public_windows_asr_noise as noise

ROOT = base.ROOT
CORPORA = {
    'uk': (uk.CORPUS_REVISION, uk.CORPUS_PATH, uk.CORPUS_SHA256, uk.CORPUS_BYTES, [18, 19, 20]),
    'en': ('0b98f0538af50329c9b336824d7d697c594b9c26', 'en_us/test-00000-of-00001.parquet',
           '6428a4d04d3aac29e16b45e039bb1470a8bd7aa334cf92f7984c9c520d1f234d', 401722686, [15, 16, 17]),
}


# New, disjoint rows for the context-preserving experiment. Older diagnostic
# modes retain the previous fixed cohort and their exact contracts.
CONTEXT_CORPORA = {
    lang: (*entry[:4], indices)
    for (lang, entry), indices in zip(CORPORA.items(),
                                      ([21, 22, 23], [18, 19, 20]), strict=True)
}


# Fresh development cohort: no reuse of the residual-identity cohort.
NOISE_CORPORA = {
    lang: (*entry[:4], indices)
    for (lang, entry), indices in zip(CORPORA.items(),
                                      ([24, 25, 26], [21, 22, 23]), strict=True)
}


def extract(work, output, corpora=CORPORA):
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
                   'transformations': 'Unchanged extracted audio; derived PCM, quiet gain, seeded noise, concatenation.'}
    for lang, (revision, path, digest, size, indices) in corpora.items():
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


def target(args):
    output = args.evidence_dir / 'holdout'
    report = {'status': 'RUNNING', 'source_commit': args.source_commit, 'observations': [],
              'scope': 'fixed natural bilingual holdout; actual runtime route, not CEU acceptance'}
    try:
        if sys.platform != 'win32' or sys.version_info[:3] != (3, 11, 18):
            raise ValueError('Use the pinned Windows CPython 3.11.18 interpreter.')
        def audit(event, _):
            if event in {'socket.connect', 'socket.getaddrinfo', 'urllib.Request', 'http.client.connect'}:
                raise PermissionError('Network forbidden during inference.')
        sys.addaudithook(audit)
        import faster_whisper
        from faster_whisper.audio import decode_audio
        from faster_whisper.vad import VadOptions, get_speech_timestamps
        base.require_bundled_native_modules(report, Path(sys.executable).parent, phase='holdout_imports')
        sources = json.loads((output / 'sources.json').read_text(encoding='utf-8'))
        quality = stress.load('holdout_quality', ROOT / 'src/carr_library/transcription_quality.py')
        helper = stress.split_helper()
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
            cases = {}
            for name, (samples, ref, transform) in stress.make_cases(*audio, u['reference'], e['reference']).items():
                path = directory / (name + '.wav')
                stress.write_pcm(path, samples)
                cases[name] = {'frames': stress.inspect_pcm(path), 'sha256': base.sha(path),
                               'reference': ref, 'transform': transform}
            base.write_json(directory / 'cases.json', cases)
            baseline_rows, policy_rows = [], []
            # Alternate execution order per paired fixture so a whole-mode
            # warm-up or load effect cannot systematically favor one route.
            for case_index, (name, languages) in enumerate(stress.PLAN.items()):
                case = cases[name]
                for language_index, selected in enumerate(languages):
                    order = ('baseline', 'policy') if (pair + case_index + language_index) % 2 == 0 else ('policy', 'baseline')
                    for mode in order:
                        started = time.monotonic()
                        pcm = stress.bound_stress_pcm(directory / (name + '.wav'), case)
                        if mode == 'baseline':
                            result = stress.decode_unsplit(model.transcribe, pcm, frames=case['frames'],
                                              selected=selected, vad_filter=False, multilingual=False)
                            baseline_rows.append({'case': name, 'selected_language': selected, 'beam_size': stress.BEAM,
                                'vad_filter': False, 'multilingual': False, 'vad_split': False,
                                'condition_on_previous_text': False, 'audio_sha256': case['sha256'],
                                'reference': case['reference'], **result,
                                'transcript': ' '.join(x['text'].strip() for x in result['segments']).strip(),
                                'elapsed_seconds': time.monotonic()-started})
                        else:
                            acoustic_spans = []
                            def detect(decoded):
                                raw = get_speech_timestamps(decoded,
                                    VadOptions(min_silence_duration_ms=300, speech_pad_ms=100),
                                    sampling_rate=stress.RATE)
                                if args.context_route:
                                    acoustic_spans.extend(raw)
                                    return context_partition_spans(raw, case['frames'], helper)
                                return raw
                            route = run_route(pcm, frames=case['frames'], selected=selected,
                                decode_audio=decode_audio, detect_spans=detect,
                                transcribe=model.transcribe, decode_unsplit=stress.decode_unsplit,
                                helper=helper, beam_size=stress.BEAM,
                                lazy_preflight=True)
                            policy_rows.append({'pair': pair, 'mode': 'policy',
                                'case': name, 'selected_language': selected, 'audio_sha256': case['sha256'],
                                'runtime_route': route, 'elapsed_seconds': time.monotonic()-started,
                                'execution_order': list(order),
                                **({'acoustic_vad_spans': acoustic_spans} if args.context_route else {})})
            for row in stress.check_observations(cases, baseline_rows):
                report['observations'].append({'pair': pair, 'mode': 'baseline', **row})
            report['observations'].extend(policy_rows)
            base.write_json(output / 'inference.json', report)
        if len(report['observations']) != 54:
            raise ValueError('Incomplete holdout observations.')
        base.require_bundled_native_modules(report, Path(sys.executable).parent, phase='holdout_inference')
        report['status'] = 'PASS'
    except BaseException as e:
        report.update(status='FAIL', error_type=type(e).__name__, error=str(e))
        raise
    finally:
        base.write_json(output / 'inference.json', report)



BOUNDARY_CASES = ('en-clean', 'uk-noisy', 'uk-en', 'en-uk')
BOUNDARY_TOLERANCE = 0.020000001


def _runtime_transcript(row):
    return ' '.join(s['text'].strip() for s in row['segments']).strip()


def _raw_model_number(value):
    """Preserve real scalar value in the JSON receipt, not its NumPy class.

    Faster-Whisper word alignment can emit numpy.float64 timestamps (JSON
    serializable but rejected by the deliberately strict receipt validator).
    Widen only IEEE float16/32/64; no string coercion, clipping or rounding.
    """
    if type(value) not in (int, float):
        import numpy as np
        if type(value) not in (np.float16, np.float32, np.float64):
            raise ValueError(f'Unsupported raw model numeric type: {type(value).__name__}')
        value = float(value)
    if not stress.finite_number(value):
        raise ValueError('Nonfinite raw model number.')
    return value


def _runtime_raw_boundary_ok(row, duration):
    """Fail closed on raw geometry; independent host scorer checks every observation."""
    segments, word_rows = row['segments'], row['word_rows']
    if not isinstance(segments, list) or not isinstance(word_rows, list) or len(segments) != len(word_rows):
        raise ValueError('Malformed raw boundary inventory.')
    aligned = row['word_timestamps']
    previous = previous_word = 0.
    words_seen = 0
    limit = duration + BOUNDARY_TOLERANCE
    for segment, words in zip(segments, word_rows, strict=True):
        start, end = segment['start'], segment['end']
        if not (stress.finite_number(start) and stress.finite_number(end) and isinstance(segment['text'], str)):
            raise ValueError('Malformed segment.')
        if not previous <= start <= end <= limit:
            return False
        previous = start
        if not aligned:
            if words not in (None, []):
                raise ValueError('Unexpected baseline words.')
            continue
        if words is None:
            words = []
        if not isinstance(words, list):
            raise ValueError('Malformed words.')
        for word in words:
            ws, we, prob = word['start'], word['end'], word['probability']
            if not (stress.finite_number(ws) and stress.finite_number(we) and stress.finite_number(prob)
                    and 0 <= prob <= 1 and isinstance(word['word'], str)):
                raise ValueError('Malformed word.')
            if not (previous_word <= ws <= we <= limit and ws >= start - BOUNDARY_TOLERANCE
                    and we <= end + BOUNDARY_TOLERANCE):
                return False
            previous_word = ws
            words_seen += 1
        if ''.join(word['word'] for word in words).strip() != segment['text'].strip():
            return False
    return not aligned or not _runtime_transcript(row) or words_seen > 0


def boundary_target(args):
    """Execute a conditional timing recovery, never return an invalid candidate."""
    output = args.evidence_dir / 'holdout'
    report = {'status': 'RUNNING', 'source_commit': args.source_commit,
              'observations': [], 'routes': [], 'scope': 'actual conditional timing recovery via word alignment'}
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
            cases = {}
            all_cases = stress.make_cases(*audio, u['reference'], e['reference'])
            for ci, name in enumerate(BOUNDARY_CASES):
                samples, reference, transform = all_cases[name]
                path = directory / (name + '.wav')
                stress.write_pcm(path, samples)
                case = {'frames': stress.inspect_pcm(path), 'sha256': base.sha(path),
                        'reference': reference, 'transform': transform}
                cases[name] = case
                base.write_json(directory / 'cases.json', cases)
                order = (False, True)
                attempted = []
                decision = 'rejected'
                for aligned in order:
                    started = time.monotonic()
                    # Diagnostic collector: preserve finite raw timestamps even
                    # when the production decoder rejects their geometry.
                    # Never normalize, clip, reorder, or return these as valid cues.
                    pcm = stress.bound_stress_pcm(path, case)
                    generated, info = model.transcribe(pcm, language=None, task='transcribe',
                        beam_size=stress.BEAM, vad_filter=False, multilingual=False,
                        condition_on_previous_text=False, word_timestamps=aligned)
                    stress.verify_unsplit_runtime(info, selected='auto', vad_filter=False, multilingual=False)
                    if info.transcription_options.word_timestamps is not aligned:
                        raise ValueError('Runtime did not apply word-timestamps option.')
                    segments, captured = [], []
                    for segment in generated:
                        segments.append({'start': _raw_model_number(segment.start),
                            'end': _raw_model_number(segment.end), 'text': segment.text})
                        words = getattr(segment, 'words', None)
                        captured.append(None if words is None else [
                            {'start': _raw_model_number(w.start), 'end': _raw_model_number(w.end),
                             'word': w.word, 'probability': _raw_model_number(w.probability)} for w in words])
                    result = {'segments': segments, 'duration': info.duration,
                              'detected_language': info.language,
                              'language_probability': info.language_probability,
                              'inference_completed': True, 'decoder_calls': 1}
                    row = {'pair': pair, 'case': name,
                        'audio_sha256': case['sha256'], 'word_timestamps': aligned,
                        'order': list(order), 'word_rows': captured,
                        'elapsed_seconds': time.monotonic()-started, **result}
                    attempted.append(row)
                    report['observations'].append(row)
                    valid = _runtime_raw_boundary_ok(row, case['frames'] / stress.RATE)
                    if not aligned and valid:
                        decision = 'baseline'
                        break
                    if aligned and valid and any(captured) and (
                            _runtime_transcript(row) == _runtime_transcript(attempted[0])
                            and row['detected_language'] == attempted[0]['detected_language']):
                        decision = 'aligned'
                report['routes'].append({'pair': pair, 'case': name, 'decision': decision,
                    'decoder_calls': len(attempted),
                    'selected_word_timestamps': None if decision == 'rejected' else decision == 'aligned'})
            base.write_json(directory / 'cases.json', cases)
            base.write_json(output / 'inference.json', report)
        expected = 3 * len(BOUNDARY_CASES)
        if len(report['routes']) != expected or not expected <= len(report['observations']) <= 2 * expected:
            raise ValueError('Incomplete boundary recovery matrix.')
        base.require_bundled_native_modules(report, Path(sys.executable).parent, phase='holdout_inference')
        report['status'] = 'PASS'
    except BaseException as e:
        report.update(status='FAIL', error_type=type(e).__name__, error=str(e))
        raise
    finally:
        base.write_json(output / 'inference.json', report)


def boundary_score(output, sources, report, head):
    quality = stress.load('holdout_host_quality', ROOT / 'src/carr_library/transcription_quality.py')
    rows = report['observations']
    expected_count = 3 * len(BOUNDARY_CASES)
    if not expected_count <= len(rows) <= 2 * expected_count:
        raise ValueError('Incomplete boundary observations.')
    seen, scores = set(), []
    for row in rows:
        pair, name, aligned = row['pair'], row['case'], row['word_timestamps']
        if type(pair) is not int or not 0 <= pair < 3 or name not in BOUNDARY_CASES or type(aligned) is not bool:
            raise ValueError('Unexpected boundary identity.')
        key = pair, name, aligned
        if key in seen:
            raise ValueError('Duplicate boundary identity.')
        seen.add(key)
        directory = output / f'pair-{pair}'
        case = json.loads((directory / 'cases.json').read_text(encoding='utf-8'))[name]
        stress.bound_stress_pcm(directory / (name + '.wav'), case)
        u, e = sources['uk'][pair]['reference'], sources['en'][pair]['reference']
        expected = {'en-clean': e, 'uk-noisy': u, 'uk-en': u+' '+e, 'en-uk': e+' '+u}[name]
        expected_order = [False, True]
        duration = case['frames'] / stress.RATE
        if (row['audio_sha256'] != case['sha256'] or case['reference'] != expected
                or row['order'] != expected_order or row['inference_completed'] is not True
                or type(row['decoder_calls']) is not int or row['decoder_calls'] != 1
                or not stress.finite_number(row['duration']) or abs(row['duration'] - duration) > BOUNDARY_TOLERANCE
                or not stress.finite_number(row['elapsed_seconds']) or row['elapsed_seconds'] < 0
                or not stress.finite_number(row['language_probability'])
                or not 0 <= row['language_probability'] <= 1
                or type(row['detected_language']) is not str or not row['detected_language']):
            raise ValueError('Boundary observation identity or metadata differs.')
        segments, word_rows = row['segments'], row['word_rows']
        if type(segments) is not list or type(word_rows) is not list or len(segments) != len(word_rows):
            raise ValueError('Incomplete segment/word evidence.')
        previous, segment_overrun, word_overrun, word_count = 0., 0., 0., 0
        segment_geometry_errors, word_geometry_errors, word_coverage_errors = 0, 0, 0
        previous_word = 0.
        for segment, words in zip(segments, word_rows, strict=True):
            start, end = segment['start'], segment['end']
            if (not stress.finite_number(start) or not stress.finite_number(end)
                    or type(segment['text']) is not str):
                raise ValueError('Invalid raw segment evidence schema.')
            if not previous <= start <= end:
                segment_geometry_errors += 1
            previous = max(previous, start)
            segment_overrun = max(segment_overrun, start - duration, end - duration)
            if not aligned:
                if words not in (None, []):
                    raise ValueError('Unexpected baseline word alignment.')
                continue
            if words is None:
                words = []
            if type(words) is not list:
                raise ValueError('Invalid raw word evidence schema.')
            for word in words:
                ws, we, prob = word['start'], word['end'], word['probability']
                if (not stress.finite_number(ws) or not stress.finite_number(we)
                        or not stress.finite_number(prob) or not 0 <= prob <= 1
                        or type(word['word']) is not str):
                    raise ValueError('Invalid raw word evidence schema.')
                if (not previous_word <= ws <= we or ws < start - BOUNDARY_TOLERANCE
                        or we > end + BOUNDARY_TOLERANCE):
                    word_geometry_errors += 1
                previous_word = max(previous_word, ws)
                word_overrun = max(word_overrun, ws - duration, we - duration)
                word_count += 1
            if ''.join(word['word'] for word in words).strip() != segment['text'].strip():
                word_coverage_errors += 1
        transcript = ' '.join(s['text'].strip() for s in segments).strip()
        w = quality.review_recognized_words(expected, transcript)
        c = quality.review_recognized_characters(expected, transcript)
        scores.append({'pair': pair, 'case': name, 'word_timestamps': aligned,
            'audio_sha256': case['sha256'], 'duration_seconds': duration,
            'segment_overrun_seconds': segment_overrun, 'word_overrun_seconds': word_overrun,
            'aligned_words': word_count, 'segment_geometry_errors': segment_geometry_errors,
            'word_geometry_errors': word_geometry_errors, 'word_coverage_errors': word_coverage_errors,
            'raw_boundary': 'PASS' if (
                segment_overrun <= BOUNDARY_TOLERANCE and word_overrun <= BOUNDARY_TOLERANCE
                and segment_geometry_errors == word_geometry_errors == word_coverage_errors == 0
                and (not aligned or not transcript or word_count > 0)) else 'FAIL',
            'word_errors': w['word_errors'], 'reference_words': w['reference_words'],
            'character_errors': c['character_errors'], 'reference_characters': c['reference_characters'],
            'elapsed_seconds': row['elapsed_seconds'], 'transcript': transcript,
            'detected_language': row['detected_language']})
    paired = []
    routes = report['routes']
    if len(routes) != expected_count:
        raise ValueError('Incomplete route inventory.')
    for pair in range(3):
        for name in BOUNDARY_CASES:
            matching = [s for s in scores if s['pair'] == pair and s['case'] == name]
            b = next(s for s in matching if not s['word_timestamps'])
            a = next((s for s in matching if s['word_timestamps']), None)
            if (a is None) != (b['raw_boundary'] == 'PASS'):
                raise ValueError('Retry does not match independent raw-boundary result.')
            if matching[0] is not b:
                raise ValueError('Retry executed before baseline.')
            accept = (a is not None and a['raw_boundary'] == 'PASS'
                      and a['transcript'] == b['transcript'] and a['aligned_words'] > 0
                      and a['detected_language'] == b['detected_language'])
            decision = 'baseline' if a is None else 'aligned' if accept else 'rejected'
            expected_route = {'pair': pair, 'case': name, 'decision': decision,
                'decoder_calls': len(matching),
                'selected_word_timestamps': None if decision == 'rejected' else decision == 'aligned'}
            found = [r for r in routes if r['pair'] == pair and r['case'] == name]
            if found != [expected_route]:
                raise ValueError('Actual runtime selection differs from independent result.')
            paired.append({**expected_route, 'accept_timing_only_retry': accept,
                           'same_transcript': None if a is None else a['transcript'] == b['transcript'],
                           'baseline': {k:v for k,v in b.items() if k != 'transcript'},
                           'aligned': None if a is None else {k:v for k,v in a.items() if k != 'transcript'}})
    summary = {'status': 'EXECUTION_PASS', 'source_commit': head,
        'model_revision': base.MODEL_REVISION, 'quality_acceptance': 'NOT_CLAIMED',
        'native_egress': 'NOT_RUN', 'supplied_worker_execution': 'NOT_RUN',
        'boundary_tolerance_seconds': BOUNDARY_TOLERANCE, 'pairs': paired,
        'scope': 'actual raw segment/word timestamps; no clipping or threshold change; '
                 'actual conditional retry; independently reconstructed selection and call count; source-boundary geometry only, not human-aligned cue accuracy'}
    base.write_json(output / 'summary.json', summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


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
    sources = extract(work, output, NOISE_CORPORA if args.noise_route else
                      CONTEXT_CORPORA if args.context_route or args.identity_route else CORPORA)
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
    if args.language_route:
        command.append('--language-route')
    if args.context_route:
        command.append('--context-route')
    if args.identity_route:
        command.append('--identity-route')
    if args.noise_route:
        command.append('--noise-route')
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
    if args.noise_route:
        noise.score(output, sources, report, head)
        return
    if args.identity_route:
        identity.score(output, sources, report, head)
        return
    if not (args.language_route or args.context_route):
        boundary_score(output, sources, report, head)
        return
    quality = stress.load('holdout_host_quality', ROOT / 'src/carr_library/transcription_quality.py')
    rows = report['observations']
    if len(rows) != 54:
        raise ValueError('Expected exactly 54 observations.')
    scores, selected_scores = [], []
    for pair in range(3):
        directory = output / f'pair-{pair}'
        cases = json.loads((directory / 'cases.json').read_text(encoding='utf-8'))
        u, e = sources['uk'][pair]['reference'], sources['en'][pair]['reference']
        expected = {'uk-clean': u, 'uk-quiet': u, 'uk-noisy': u, 'en-clean': e,
                    'uk-en': u+' '+e, 'en-uk': e+' '+u, 'silence': ''}
        for name, case in cases.items():
            stress.bound_stress_pcm(directory / (name+'.wav'), case)
            if case['reference'] != expected[name]:
                raise ValueError('Derived reference changed.')
        baseline = stress.check_observations(cases,
            [r for r in rows if r['pair'] == pair and r['mode'] == 'baseline'])
        lookup = {(r['case'], r['selected_language']): r for r in baseline}
        policy = [r for r in rows if r['pair'] == pair and r['mode'] == 'policy']
        if len(policy) != len(lookup):
            raise ValueError('Incomplete runtime route matrix.')
        verified_policy, fallbacks = {}, {}
        helper = stress.split_helper()
        for row in policy:
            key = row['case'], row['selected_language']
            if key not in lookup or key in verified_policy:
                raise ValueError('Unexpected or duplicate runtime route identity.')
            case = cases[key[0]]
            case_index = list(stress.PLAN).index(key[0])
            language_index = list(stress.PLAN[key[0]]).index(key[1])
            expected_order = ['baseline', 'policy'] if (pair + case_index + language_index) % 2 == 0 else ['policy', 'baseline']
            if row.get('execution_order') != expected_order:
                raise ValueError('Paired execution order differs from fixed holdout policy.')
            if (row['audio_sha256'] != case['sha256']
                    or not stress.finite_number(row['elapsed_seconds']) or row['elapsed_seconds'] < 0):
                raise ValueError('Runtime route source or duration changed.')
            pcm = stress.bound_stress_pcm(directory / (key[0]+'.wav'), case)
            route = row['runtime_route']
            if args.context_route:
                # Independent host reconstruction from the captured acoustic
                # spans. A gap must have one second of detected speech on
                # either side; tied pauses favor the earliest boundary.
                raw = row['acoustic_vad_spans']
                helper.validate_spans(raw, case['frames'])
                candidates = [
                    (b['start'] - a['end'], a['end'])
                    for i, (a, b) in enumerate(zip(raw, raw[1:]))
                    if b['start'] > a['end']
                    and sum(s['end']-s['start'] for s in raw[:i+1]) >= stress.RATE
                    and sum(s['end']-s['start'] for s in raw[i+1:]) >= stress.RATE
                ]
                expected_spans = []
                if candidates:
                    gap, end = max(candidates, key=lambda x: (x[0], -x[1]))
                    cut = end + gap // 2
                    expected_spans = [{'start': 0, 'end': cut},
                                      {'start': cut, 'end': case['frames']}]
                if (key[1] != 'auto' or key[0] == 'silence') and raw:
                    raise ValueError('Unexpected acoustic detection for bypass route.')
                if route['raw_vad_spans'] != expected_spans:
                    raise ValueError('Context-preserving partition differs from acoustic receipt.')
            decision = verify_route(route, pcm=pcm, frames=case['frames'], selected=key[1],
                                    helper=helper, preflight=True)
            result = route['result']
            transcript = ' '.join(x['text'].strip() for x in result['segments']).strip()
            if decision == 'baseline':
                fallbacks[key] = {**lookup[key], **result, 'transcript': transcript,
                    'elapsed_seconds': row['elapsed_seconds']}
            verified_policy[key] = (row, decision, transcript)
        # Reuse the full original decoder contract for actual full-file fallbacks.
        # Non-fallback rows in this validation matrix are original baseline controls,
        # not scored or reported as policy outputs.
        stress.check_observations(cases, [fallbacks.get(k, v) for k, v in lookup.items()])
        for key, old in lookup.items():
            row, decision, transcript = verified_policy[key]
            route, case = row['runtime_route'], cases[key[0]]
            result = route['result']
            empty = key[0] == 'silence'
            for mode, text_value, rec, elapsed, calls in (
                ('baseline', old['transcript'], old, old['elapsed_seconds'], old['decoder_calls']),
                ('runtime', transcript, result, row['elapsed_seconds'], route['total_decoder_calls'])):
                w = quality.review_recognized_words(case['reference'], text_value, allow_empty_reference=empty)
                char = quality.review_recognized_characters(case['reference'], text_value, allow_empty_reference=empty)
                overrun = max([0.] + [x['end'] - case['frames']/stress.RATE for x in rec['segments']])
                scores.append({'pair': pair, 'mode': mode, 'case': key[0], 'language': key[1],
                    'decision': decision if mode == 'runtime' else 'baseline-control',
                    'word_errors': w['word_errors'], 'reference_words': w['reference_words'],
                    'character_errors': char['character_errors'], 'reference_characters': char['reference_characters'],
                    'WER': w['word_error_rate'], 'CER': char['character_error_rate'],
                    'source_duration_seconds': case['frames']/stress.RATE,
                    'last_segment_end_seconds': max([0.] + [x['end'] for x in rec['segments']]),
                    'boundary_overrun_seconds': overrun,
                    'execution_order': row['execution_order'],
                    'boundary': 'PASS' if overrun <= 0.020000001 else 'FAIL',
                    'chunk_boundary': rec.get('chunk_boundary_check'), 'elapsed_seconds': elapsed,
                    'decoder_calls': calls, 'prepared_transcribe_calls': (
                        route['language_probe_calls'] if mode == 'runtime' else 0),
                    'model_transcribe_calls': (calls if mode == 'baseline' else
                        route['language_probe_calls'] + int(decision == 'baseline')),
                    'language_probe_calls': (
                        route['language_probe_calls'] if mode == 'runtime' else 0),
                    'inference_completed': rec['inference_completed'],
                    'audio_sha256': case['sha256']})
            selected_scores.append({'pair': pair, 'case': key[0], 'language': key[1],
                'decision': decision, 'attempted_spans': len(route['attempted_spans']),
                'decoder_calls': route['total_decoder_calls'], 'elapsed_seconds': row['elapsed_seconds'],
                'language_probe_calls': route['language_probe_calls'],
                'language_probes': route['language_probes'],
                'model_transcribe_calls': route['language_probe_calls'] + int(decision == 'baseline'),
                'span_languages': [(x['language'], x['language_probability']) for x in route['attempted_spans']]})
    summary = {'status': 'EXECUTION_PASS', 'source_commit': head, 'model_revision': base.MODEL_REVISION,
               'runtime_unchanged': True, 'native_supplement_unchanged': True,
               'source_unchanged': True, 'native_egress': 'NOT_RUN', 'quality_acceptance': 'NOT_CLAIMED',
               'supplied_worker_execution': 'NOT_RUN', 'scores': scores, 'selected_scores': selected_scores,
               'selection_scope': (
                   'actual largest eligible acoustic pause, full contiguous PCM context, '
                   'lazy independent language metadata, same-run counterbalanced controls '
                   'on untouched FLEURS UK21–23/EN18–20; independent host partition replay; '
                   if args.context_route else
                   'actual lazy metadata preparation inside pinned public model; '
                   'paired counterbalanced full-file controls on untouched FLEURS UK18–20/EN15–17; '
               ) + 'raw end and overrun retained, unchanged boundary threshold; prepared calls '
                   'and consumed decoder calls overlap (do not sum); model_transcribe_calls '
                   'counts unique calls; elapsed measured; not supplied-worker acceptance'}
    base.write_json(output / 'summary.json', summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target', action='store_true')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--language-route', action='store_true', help='Run the previous full switching matrix explicitly.')
    mode.add_argument('--context-route', action='store_true', help='Retain full PCM context across the largest eligible acoustic pause.')
    mode.add_argument('--identity-route', action='store_true', help='Measure independent acoustic language consensus without changing the PCM decoder input.')
    mode.add_argument('--noise-route', action='store_true', help='Compare full-duration noise suppression against unchanged PCM.')
    parser.add_argument('--work-dir', type=lambda p: Path(p).absolute(), required=True)
    parser.add_argument('--evidence-dir', type=lambda p: Path(p).absolute(), required=True)
    parser.add_argument('--source-commit', required=True)
    args = parser.parse_args()
    ((noise.target if args.noise_route else identity.target if args.identity_route else target if args.language_route or args.context_route else boundary_target) if args.target else host)(args)
