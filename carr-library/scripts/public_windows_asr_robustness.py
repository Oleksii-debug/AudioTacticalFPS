"""Matched public PCM stress observations using the already qualified ASR runtime.

This is QA, not the supplied private worker or an acoustic acceptance gate.
No network acquisition is performed here. Derived public audio is attributed.
"""
from array import array
import argparse
import importlib.util
import hashlib
import io
import json
import math
from pathlib import Path
import random
import subprocess
import sys
import time
import wave

ROOT = Path(__file__).resolve().parents[1]
RATE = 16000
MAX_FRAMES = RATE * 60
BEAM = 5
NOISE_SEED = 173
PLAN = {
    'uk-clean': ('auto',), 'uk-quiet': ('auto',), 'uk-noisy': ('auto',),
    'en-clean': ('auto',), 'uk-en': ('auto', 'uk', 'en'), 'en-uk': ('auto',),
    'silence': ('auto',),
}


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pcm16(samples):
    if not 1 <= len(samples) <= MAX_FRAMES:
        raise ValueError('Public input duration is outside the bounded fixture scope.')
    result = []
    for value in samples:
        value = float(value)
        if not math.isfinite(value) or not -1 <= value <= 1:
            raise ValueError('Invalid decoded public PCM sample.')
        result.append(max(-32768, min(32767, round(value * 32768))))
    if not any(result):
        raise ValueError('The source speech fixture is silent.')
    return result


def rms(samples):
    return math.sqrt(sum(x * x for x in samples) / len(samples))


def make_cases(uk, en, uk_reference, en_reference):
    """Use one natural UK and one generated EN source, with exact PCM changes."""
    if not isinstance(uk_reference, str) or not uk_reference.strip() or not isinstance(en_reference, str) or not en_reference.strip():
        raise ValueError('Both public sources require reference text.')
    uk, en = pcm16(uk), pcm16(en)
    quiet = [round(x * 0.1) for x in uk]
    rng = random.Random(NOISE_SEED)
    noise = [rng.uniform(-1, 1) for _ in uk]
    gain = rms(uk) / (math.sqrt(10) * rms(noise))
    mixed = [x + gain * y for x, y in zip(uk, noise)]
    scale = min(1.0, 32767 / max(abs(x) for x in mixed))
    noisy = [round(x * scale) for x in mixed]
    signal = [round(x * scale) for x in uk]
    error = [x - y for x, y in zip(noisy, signal)]
    if not any(quiet) or not any(error) or not any(signal):
        raise ValueError('Speech is too quiet for the selected PCM16 stress transformations.')
    measured_snr = 20 * math.log10(rms(signal) / rms(error))
    if not 9.8 <= measured_snr <= 10.2:
        raise ValueError('Quantized noise does not meet the declared SNR tolerance.')
    gap = [0] * (RATE // 2)
    quiet_db = 20 * math.log10(rms(quiet) / rms(uk))
    return {
        'uk-clean': (uk, uk_reference, {'transform': 'decode_to_pcm16'}),
        'uk-quiet': (quiet, uk_reference, {'gain': 0.1, 'measured_gain_db': quiet_db}),
        'uk-noisy': (noisy, uk_reference, {'seed': NOISE_SEED, 'target_snr_db': 10,
                                          'measured_snr_db': measured_snr, 'headroom_scale': scale}),
        'en-clean': (en, en_reference, {'transform': 'decode_to_pcm16'}),
        'uk-en': (uk + gap + en, uk_reference + ' ' + en_reference, {'gap_frames': len(gap)}),
        'en-uk': (en + gap + uk, en_reference + ' ' + uk_reference, {'gap_frames': len(gap)}),
        'silence': ([0] * (2 * RATE), '', {'known_silence': True}),
    }


def write_pcm(path, samples):
    data = array('h', samples)
    if sys.byteorder != 'little':
        data.byteswap()
    with Path(path).open('xb') as raw:
        with wave.open(raw, 'wb') as stream:
            stream.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
            stream.writeframes(data.tobytes())


def inspect_pcm(path):
    return inspect_pcm_stream(str(path))


def inspect_pcm_stream(source):
    with wave.open(source, 'rb') as stream:
        if (stream.getnchannels(), stream.getsampwidth(), stream.getframerate(), stream.getcomptype()) != (1, 2, RATE, 'NONE'):
            raise ValueError('Unexpected public stress PCM geometry.')
        frames = stream.getnframes()
        if not 1 <= frames <= 2 * MAX_FRAMES + RATE // 2 or len(stream.readframes(frames)) != 2 * frames:
            raise ValueError('Invalid public stress PCM frame count.')
    return frames


def bound_stress_pcm(path, case):
    """Feed the decoder the very bytes identified by the case, not a reopened path."""
    limit = 2 * (2 * MAX_FRAMES + RATE // 2) + 4096
    with Path(path).open('rb') as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit or hashlib.sha256(raw).hexdigest() != case['sha256']:
        raise ValueError('Public stress PCM differs from its receipt before decoding.')
    if inspect_pcm_stream(io.BytesIO(raw)) != case['frames']:
        raise ValueError('Public stress PCM frame count differs from its receipt.')
    return io.BytesIO(raw)


def finite_number(value):
    try:
        return type(value) in (float, int) and math.isfinite(value)
    except OverflowError:
        return False


def multilingual_for(selected, enabled):
    """Never override an explicit language with per-window detection."""
    return enabled and selected == 'auto'


def verify_unsplit_runtime(info, *, selected, vad_filter, multilingual):
    """Check applied engine options, not merely the requested receipt fields."""
    options = info.transcription_options
    if (type(options.beam_size) is not int or options.beam_size != BEAM
            or options.condition_on_previous_text is not False
            or options.multilingual is not multilingual
            or (info.vad_options is not None) is not vad_filter
            or not finite_number(info.duration) or info.duration <= 0
            or not finite_number(info.duration_after_vad)
            or not 0 <= info.duration_after_vad <= info.duration + 0.020000001
            or (not vad_filter and info.duration_after_vad != info.duration)
            or (selected != 'auto' and info.language != selected)):
        raise ValueError('The runtime did not apply the requested unsplit decoding options.')


def decode_unsplit(transcribe, pcm, *, frames, selected, vad_filter, multilingual):
    """Validate the unsplit runtime receipt before consuming lazy segments."""
    generated, info = transcribe(pcm, language=None if selected == 'auto' else selected,
        task='transcribe', beam_size=BEAM, vad_filter=vad_filter, multilingual=multilingual,
        condition_on_previous_text=False)
    verify_unsplit_runtime(info, selected=selected, vad_filter=vad_filter, multilingual=multilingual)
    if (abs(info.duration - frames / RATE) > 0.020000001
            or type(info.language) is not str or not info.language
            or not finite_number(getattr(info, 'language_probability', None))
            or not 0 <= info.language_probability <= 1):
        raise ValueError('Invalid unsplit inference metadata.')
    segments = []
    previous = 0.
    for item in generated:
        segment = {name: getattr(item, name, None) for name in ('start', 'end', 'text')}
        if (not finite_number(segment['start']) or not finite_number(segment['end'])
                or not previous <= segment['start'] <= segment['end'] or type(segment['text']) is not str):
            raise ValueError('Invalid unsplit segment metadata.')
        previous = segment['start']
        segments.append(segment)
    return {'segments': segments, 'duration': info.duration, 'detected_language': info.language,
            'language_probability': info.language_probability, 'inference_completed': True, 'decoder_calls': 1}


def split_helper():
    return load('vad_split_decode', ROOT / 'scripts/qualification/res07/vad_split_decode.py')


def check_observations(cases, observations, *, vad_filter=False, multilingual=False, vad_split=False,
                       single_span_full_context=False):
    """Validate complete identities and measure boundary overrun separately from WER."""
    if type(single_span_full_context) is not bool or (single_span_full_context and not vad_split):
        raise ValueError('Single-span full context requires the VAD split mode.')
    expected = {(name, language) for name, modes in PLAN.items() for language in modes}
    if type(cases) is not dict or set(cases) != set(PLAN) or type(observations) is not list or len(observations) != len(expected):
        raise ValueError('Incomplete public stress observation matrix.')
    seen = set()
    checked = []
    for row in observations:
        if type(row) is not dict or type(row.get('case')) is not str or type(row.get('selected_language')) is not str:
            raise ValueError('Invalid stress observation identity.')
        key = (row['case'], row['selected_language'])
        if key not in expected or key in seen:
            raise ValueError('Unexpected or duplicate stress observation.')
        seen.add(key)
        case = cases[key[0]]
        if (type(case) is not dict or type(case.get('frames')) is not int
                or not 1 <= case['frames'] <= 2 * MAX_FRAMES + RATE // 2
                or type(case.get('sha256')) is not str or len(case['sha256']) != 64
                or any(c not in '0123456789abcdef' for c in case['sha256'])
                or type(case.get('reference')) is not str
                or (case['reference'] != '' if key[0] == 'silence' else not case['reference'].strip())):
            raise ValueError('Invalid stress fixture identity.')
        duration = case['frames'] / RATE
        split = vad_split and key[1] == 'auto'
        if row.get('single_span_full_context', False) is not (single_span_full_context and split):
            raise ValueError('Stress full context mode differs from the requested mode.')
        if split:
            helper = split_helper()
            summary = helper.summarize_spans(row.get('speech_spans'), case['frames'])
            expected_spans = helper.extend_span_tails(row.get('raw_vad_spans'), case['frames'],
                single_span_full_context=single_span_full_context)
            if expected_spans != [{'start': s['start'], 'end': s['end']} for s in row['speech_spans']]:
                raise ValueError('Decoded spans differ from the bounded PCM context policy.')
            if any(row.get(field) != value or type(row.get(field)) is not type(value)
                   for field, value in summary.items()):
                raise ValueError('Speech-span summary differs from its receipt.')
        elif (row.get('inference_completed') is not True or 'speech_spans' in row or 'raw_vad_spans' in row
                or (vad_split or 'decoder_calls' in row) and (type(row.get('decoder_calls')) is not int or row['decoder_calls'] != 1)):
            raise ValueError('Expected completed unsplit decoder observation.')
        if row.get('vad_split', False) is not split:
            raise ValueError('Stress speech-span mode differs from the requested mode.')
        if (row.get('audio_sha256') != case['sha256'] or row.get('reference') != case['reference']
                or type(row.get('beam_size')) is not int
                or row['beam_size'] != BEAM or row.get('vad_filter') is not vad_filter
                or row.get('multilingual') is not multilingual_for(key[1], multilingual)
                or row.get('condition_on_previous_text') is not False):
            raise ValueError('Stress observation source or decoder settings differ.')
        if (not finite_number(row.get('duration')) or row['duration'] <= 0 or abs(row['duration'] - duration) > 0.020000001
                or not finite_number(row.get('elapsed_seconds')) or row['elapsed_seconds'] < 0
                or not finite_number(row.get('language_probability')) or not 0 <= row['language_probability'] <= 1
                or type(row.get('detected_language')) is not str or not row['detected_language']):
            raise ValueError('Invalid stress inference metadata.')
        if key[1] != 'auto' and row['detected_language'] != key[1]:
            raise ValueError('The detected language differs from the manual language selection.')
        segments = row.get('segments')
        if type(segments) is not list:
            raise ValueError('Invalid stress inference segments.')
        previous, overrun = 0., 0.
        for segment in segments:
            if (type(segment) is not dict or not finite_number(segment.get('start')) or not finite_number(segment.get('end'))
                    or segment['start'] < previous or segment['end'] < segment['start'] or type(segment.get('text')) is not str):
                raise ValueError('Invalid stress segment metadata.')
            previous = segment['start']
            overrun = max(overrun, segment['end'] - duration)
        if row.get('transcript') != ' '.join(s['text'].strip() for s in segments).strip():
            raise ValueError('Stress transcript differs from its segments.')
        checked.append({**row, 'pcm_duration_seconds': duration, 'max_boundary_overrun_seconds': overrun,
                        'boundary_check': 'PASS' if overrun <= 0.020000001 else 'FAIL'})
    return checked


def compare_vad(cases, baseline_cases, baseline_rows, vad_rows, quality):
    """Pair only identical PCM/reference receipts; report differences, not acceptance."""
    return compare_modes(cases, baseline_cases, baseline_rows, vad_rows, quality, vad_filter=True)


def compare_modes(cases, baseline_cases, baseline_rows, candidate_rows, quality, *,
                  vad_filter=False, multilingual=False, vad_split=False, single_span_full_context=False):
    if sum((vad_filter, multilingual, vad_split)) != 1:
        raise ValueError('Compare exactly one decoding option against the baseline.')
    if cases != baseline_cases:
        raise ValueError('Candidate and baseline PCM receipts differ.')
    baseline = check_observations(baseline_cases, baseline_rows)
    candidate = check_observations(cases, candidate_rows, vad_filter=vad_filter, multilingual=multilingual,
                                   vad_split=vad_split, single_span_full_context=single_span_full_context)
    prefix = 'vad' if vad_filter else 'multilingual' if multilingual else 'split'
    key = lambda row: (row['case'], row['selected_language'])
    lookup = {key(row): row for row in baseline}
    result = []
    for row in candidate:
        old = lookup[key(row)]
        def score(item):
            return quality.review_recognized_words(item['reference'], item['transcript'],
                                                   allow_empty_reference=item['case'] == 'silence')
        before, after = score(old), score(row)
        result.append({'case': row['case'], 'selected_language': row['selected_language'],
                       'audio_sha256': row['audio_sha256'], 'reference_words': before['reference_words'],
                       'baseline_errors': before['word_errors'], prefix + '_errors': after['word_errors'],
                       'delta_errors': after['word_errors'] - before['word_errors'],
                       'baseline_wer': before['word_error_rate'], prefix + '_wer': after['word_error_rate'],
                       'baseline_boundary': old['boundary_check'], prefix + '_boundary': row['boundary_check']})
        if vad_split:
            result[-1].update(decoder_calls=row['decoder_calls'], chunk_boundary_check=row.get('chunk_boundary_check'),
                              chunk_languages=[span['language'] for span in row.get('speech_spans', [])],
                               max_chunk_overrun_seconds=row.get('max_chunk_overrun_seconds'))
    return result


def inputs(base, evidence, source_commit):
    previous = json.loads((evidence / 'fleurs-uk-quality.json').read_text(encoding='utf-8'))
    english = json.loads((evidence / 'generated-public-english.json').read_text(encoding='utf-8'))
    cases = json.loads((evidence / 'fleurs-uk-cases.json').read_text(encoding='utf-8'))
    if (previous.get('source_commit') != source_commit or previous.get('status') != 'PASS'
            or previous.get('model_revision') != base.MODEL_REVISION or previous.get('inference_count') != 12
            or previous.get('runtime_unchanged') != 'PASS' or previous.get('native_supplement_unchanged') != 'PASS'
            or len(cases) != 3 or cases[0].get('row_index') != 0 or english.get('phrase') != base.PHRASE):
        raise ValueError('First complete the exact-source public UK and EN observations.')
    uk = cases[0]
    uk_path, en_path = Path(uk['audio']), evidence / 'generated-public-english.wav'
    if (uk_path.parent != evidence or uk_path.name not in ('fleurs-uk-row-000.flac', 'fleurs-uk-row-000.wav')
            or base.sha(uk_path) != uk['audio_sha256'] or base.sha(en_path) != english['sha256']):
        raise ValueError('The public stress source audio differs from its receipt.')
    observed = [r for r in previous['observations'] if r['row_index'] == 0]
    if len(observed) != 4 or any(r['audio_sha256'] != uk['audio_sha256'] or r['reference'] != uk['reference'] for r in observed):
        raise ValueError('The UK stress source differs from the qualified observation.')
    return uk_path, en_path, uk['reference'], english['phrase'], previous['corpus_revision']


def output_name(args):
    if args.single_span_full_context:
        return 'robustness-split-full-context'
    return 'robustness-vad' if args.vad else 'robustness-multilingual' if args.multilingual else 'robustness-split' if args.vad_split else 'robustness'


def target(base, args):
    evidence, work = args.evidence_dir, args.work_dir
    output = evidence / output_name(args)
    report = {'status': 'RUNNING', 'observations': [], 'source_commit': args.source_commit}
    try:
        if sys.platform != 'win32' or sys.version_info[:3] != (3, 11, 18):
            raise ValueError('Use the pinned Windows CPython 3.11.18 interpreter.')
        def audit(event, _arguments):
            if event in {'socket.connect', 'socket.getaddrinfo', 'urllib.Request', 'http.client.connect'}:
                raise PermissionError('Network access is forbidden during public stress inference.')
        sys.addaudithook(audit)
        import faster_whisper
        from faster_whisper.audio import decode_audio
        from faster_whisper.vad import VadOptions, get_speech_timestamps
        base.require_bundled_native_modules(report, Path(sys.executable).parent, phase='stress_imports')
        uk, en, uk_ref, en_ref, revision = inputs(base, evidence, args.source_commit)
        cases = make_cases(decode_audio(str(uk), sampling_rate=RATE), decode_audio(str(en), sampling_rate=RATE), uk_ref, en_ref)
        metadata = {}
        for name, (samples, reference, transform) in cases.items():
            audio = output / (name + '.wav')
            write_pcm(audio, samples)
            metadata[name] = {'frames': inspect_pcm(audio), 'reference': reference,
                              'sha256': base.sha(audio), 'transform': transform}
        base.write_json(output / 'cases.json', metadata)
        base.write_json(output / 'attribution.json', {'uk_source': 'Google FLEURS row 0, CC-BY-4.0',
            'dataset': 'https://huggingface.co/datasets/google/fleurs', 'license': 'https://creativecommons.org/licenses/by/4.0/',
            'corpus_revision': revision, 'uk_source_sha256': base.sha(uk), 'en_source': 'generated public SAPI fixture',
            'en_source_sha256': base.sha(en), 'modifications': 'PCM16 decoding, quiet gain, seeded noise, concatenation; see cases.json'})
        model = faster_whisper.WhisperModel(str(work / 'faster-whisper-small'), device='cpu', compute_type='int8',
                                            cpu_threads=2, num_workers=1, local_files_only=True)
        for name, modes in PLAN.items():
            audio = output / (name + '.wav')
            for selected in modes:
                started = time.monotonic()
                pcm = bound_stress_pcm(audio, metadata[name])
                per_window = multilingual_for(selected, args.multilingual)
                split = args.vad_split and selected == 'auto'
                if split:
                    helper = split_helper()
                    decoded = decode_audio(pcm, sampling_rate=RATE)
                    if len(decoded) != metadata[name]['frames']:
                        raise ValueError('VAD input differs from the exact PCM duration.')
                    spans = get_speech_timestamps(decoded, VadOptions(min_silence_duration_ms=300,
                        speech_pad_ms=100), sampling_rate=RATE)
                    receipt = helper.decode_spans(decoded, helper.extend_span_tails(spans, len(decoded),
                        single_span_full_context=args.single_span_full_context),
                                                  model.transcribe, beam_size=BEAM)
                    observed = {**helper.summarize_spans(receipt, len(decoded)), 'speech_spans': receipt,
                                'raw_vad_spans': spans}
                else:
                    observed = decode_unsplit(model.transcribe, pcm, frames=metadata[name]['frames'],
                        selected=selected, vad_filter=args.vad, multilingual=per_window)
                report['observations'].append({'case': name, 'selected_language': selected, 'beam_size': BEAM,
                    'vad_filter': args.vad, 'multilingual': per_window, 'vad_split': split, 'condition_on_previous_text': False,
                    'single_span_full_context': args.single_span_full_context and split,
                    'audio_sha256': metadata[name]['sha256'], 'reference': metadata[name]['reference'], **observed,
                    'transcript': ' '.join(s['text'].strip() for s in observed['segments']).strip(),
                    'elapsed_seconds': time.monotonic() - started})
                base.write_json(output / 'inference.json', report)
        check_observations(metadata, report['observations'], vad_filter=args.vad, multilingual=args.multilingual, vad_split=args.vad_split,
                           single_span_full_context=args.single_span_full_context)
        base.require_bundled_native_modules(report, Path(sys.executable).parent, phase='stress_inference')
        report['status'] = 'PASS'
    except BaseException as error:
        report.update(status='FAIL', error_type=type(error).__name__, error=str(error))
        base.write_json(output / 'inference.json', report)
        raise
    base.write_json(output / 'inference.json', report)


def host(base, args):
    evidence, work = args.evidence_dir, args.work_dir
    output = evidence / output_name(args)
    output.mkdir()
    report = {'status': 'RUNNING', 'source_commit': args.source_commit, 'supplied_worker_execution': 'NOT_RUN',
              'full_quality_acceptance': 'NOT_CLAIMED', 'vad_filter': args.vad, 'multilingual_auto': args.multilingual, 'vad_split_auto': args.vad_split,
              'single_span_full_context': args.single_span_full_context,
              'vad_split_options': {'min_silence_duration_ms': 300, 'speech_pad_ms': 100, 'tail_context_ms': split_helper().TAIL_CONTEXT_MS, 'final_multi_span_tail_context_ms': split_helper().FINAL_MULTI_SPAN_TAIL_CONTEXT_MS} if args.vad_split else None, 'network_policy': 'Python audit and offline environment; native egress NOT_RUN'}
    try:
        if subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip() != args.source_commit:
            raise ValueError('Stress QA needs the exact source checkout.')
        uk, en, uk_ref, en_ref, _ = inputs(base, evidence, args.source_commit)
        source_hashes = (base.sha(uk), base.sha(en))
        runtime, model = work / 'extracted/python', work / 'faster-whisper-small'
        before = base.inventory(runtime)
        if before != json.loads((evidence / 'runtime-file-inventory.json').read_text(encoding='utf-8')):
            raise ValueError('The qualified runtime changed before stress QA.')
        builder = load('stress_builder', ROOT / 'packaging/build_supplied_asr_companion.py')
        from carr_library.audio.model_manifest import offline_environment
        native_root = work / 'provenance/native-runtime'
        native = builder.NATIVE.verify_native_runtime(native_root)
        if native != json.loads((evidence / 'summary.json').read_text(encoding='utf-8'))['native_supplement']:
            raise ValueError('The qualified native supplement changed before stress QA.')
        def verify_model():
            for name, (_size, checksum) in base.MODEL_FILES.items():
                if base.sha(model / name) != checksum:
                    raise ValueError('The public stress model changed.')
        verify_model()
        environment = offline_environment()
        for key in list(environment):
            if key.upper().startswith(('PYTHON', 'PIP_', 'UV_', 'CONDA', 'VIRTUAL_ENV')):
                environment.pop(key, None)
        environment.update(OMP_NUM_THREADS='2', MKL_NUM_THREADS='2', PYTHONUTF8='1')
        command = [str(runtime / 'python.exe'), '-B', '-I', str(Path(__file__).resolve()), '--target',
                   '--work-dir', str(work), '--evidence-dir', str(evidence), '--source-commit', args.source_commit]
        if args.vad:
            command.append('--vad')
        if args.multilingual:
            command.append('--multilingual')
        if args.vad_split:
            command.append('--vad-split')
        if args.single_span_full_context:
            command.append('--single-span-full-context')
        with (output / 'inference.log').open('w', encoding='utf-8') as log:
            subprocess.run(command, cwd=evidence, env=environment, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=1200)
        observed = json.loads((output / 'inference.json').read_text(encoding='utf-8'))
        cases = json.loads((output / 'cases.json').read_text(encoding='utf-8'))
        if observed.get('status') != 'PASS' or observed.get('source_commit') != args.source_commit or observed.get('loaded_vc_or_openmp_all_bundled') is not True:
            raise ValueError('The exact public stress target did not complete.')
        expected_refs = {'uk-clean': uk_ref, 'uk-quiet': uk_ref, 'uk-noisy': uk_ref, 'en-clean': en_ref,
                         'uk-en': uk_ref + ' ' + en_ref, 'en-uk': en_ref + ' ' + uk_ref, 'silence': ''}
        if set(cases) != set(PLAN):
            raise ValueError('Unexpected public stress fixture set.')
        for name, case in cases.items():
            audio = output / (name + '.wav')
            if case['reference'] != expected_refs[name] or base.sha(audio) != case['sha256'] or inspect_pcm(audio) != case['frames']:
                raise ValueError('Public stress audio or reference differs from its receipt.')
        checked = check_observations(cases, observed['observations'], vad_filter=args.vad, multilingual=args.multilingual, vad_split=args.vad_split,
                                     single_span_full_context=args.single_span_full_context)
        quality = load('stress_quality', ROOT / 'src/carr_library/transcription_quality.py')
        for row in checked:
            row['word_review'] = quality.review_recognized_words(row['reference'], row['transcript'], allow_empty_reference=row['case'] == 'silence')
        if args.vad or args.multilingual or args.vad_split:
            baseline_dir = evidence / 'robustness'
            baseline_cases = json.loads((baseline_dir / 'cases.json').read_text(encoding='utf-8'))
            baseline = json.loads((baseline_dir / 'inference.json').read_text(encoding='utf-8'))
            for name, case in cases.items():
                audio = baseline_dir / (name + '.wav')
                if base.sha(audio) != case['sha256'] or inspect_pcm(audio) != case['frames']:
                    raise ValueError('Baseline PCM changed before decoding comparison.')
            if baseline.get('status') != 'PASS' or baseline.get('source_commit') != args.source_commit:
                raise ValueError('Decoding comparison requires a completed baseline on the same source commit.')
            report['vad_comparison' if args.vad else 'multilingual_comparison' if args.multilingual else 'split_comparison'] = compare_modes(
                cases, baseline_cases, baseline['observations'], observed['observations'], quality,
                vad_filter=args.vad, multilingual=args.multilingual, vad_split=args.vad_split,
                single_span_full_context=args.single_span_full_context)
        verify_model()
        if (base.sha(uk), base.sha(en)) != source_hashes or base.inventory(runtime) != before or builder.NATIVE.verify_native_runtime(native_root) != native:
            raise ValueError('Public inputs or runtime changed during stress QA.')
        report.update(status='PASS', observations=checked, input_count=len(cases), observation_count=len(checked),
                      inference_count=sum(r.get('decoder_calls', 1) for r in checked),
                      model_revision=base.MODEL_REVISION, runtime_unchanged='PASS', native_supplement_unchanged='PASS',
                      boundary_failures=sum(r['boundary_check'] == 'FAIL' for r in checked),
                      chunk_boundary_failures=sum(r.get('chunk_boundary_check') == 'FAIL' for r in checked),
                      timing_qualification='FAIL' if any(r['boundary_check'] == 'FAIL' or
                          r.get('chunk_boundary_check') == 'FAIL' for r in checked) else 'PASS',
                      scorer_sha256=base.sha(ROOT / 'src/carr_library/transcription_quality.py'), script_sha256=base.sha(__file__),
                      split_helper_sha256=base.sha(ROOT / 'scripts/qualification/res07/vad_split_decode.py') if args.vad_split else None)
    except BaseException as error:
        report.update(status='FAIL', error_type=type(error).__name__, error=str(error))
        base.write_json(output / 'summary.json', report)
        raise
    base.write_json(output / 'summary.json', report)
    print(json.dumps({**{k: v for k, v in report.items() if k != 'observations'}, 'scores': [
        {'case': r['case'], 'selected_language': r['selected_language'], 'detected_language': r['detected_language'],
         'word_errors': r['word_review']['word_errors'], 'reference_words': r['word_review']['reference_words'],
         'word_error_rate': r['word_review']['word_error_rate'], 'boundary_check': r['boundary_check'],
         'max_boundary_overrun_seconds': r['max_boundary_overrun_seconds'], 'elapsed_seconds': r['elapsed_seconds'],
         'decoder_calls': r.get('decoder_calls', 1), 'chunk_boundary_check': r.get('chunk_boundary_check'),
         'max_chunk_overrun_seconds': r.get('max_chunk_overrun_seconds'),
         'chunk_languages': [span['language'] for span in r.get('speech_spans', [])]}
        for r in checked]}, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target', action='store_true')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--vad', action='store_true', help='Repeat the baseline PCM matrix with local VAD enabled.')
    mode.add_argument('--multilingual', action='store_true', help='Repeat with per-window language detection only in automatic mode.')
    mode.add_argument('--vad-split', action='store_true', help='Compare independent automatic recognition of detected VAD speech spans.')
    parser.add_argument('--single-span-full-context', action='store_true',
                        help='Qualification only: decode the entire original PCM when VAD finds exactly one span.')
    parser.add_argument('--work-dir', required=True, type=lambda s: Path(s).absolute())
    parser.add_argument('--evidence-dir', required=True, type=lambda s: Path(s).absolute())
    parser.add_argument('--source-commit', required=True)
    args = parser.parse_args()
    if args.single_span_full_context and not args.vad_split:
        parser.error('--single-span-full-context requires --vad-split')
    base = load('stress_base', ROOT / 'scripts/public_windows_asr_probe.py')
    (target if args.target else host)(base, args)


if __name__ == '__main__':
    main()
