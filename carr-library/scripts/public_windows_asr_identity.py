"""Public, diagnostic-only acoustic language consensus. No expected-language input.

Two disjoint speech-only views are used for identification, never decoding.
Decode original PCM with a unanimous alternative language only when both
independent views meet the existing confidence gate. Preserve the baseline
if the candidate has invalid time geometry or empty text. This is not a
production policy or supplied-worker qualification.
"""
import json
from pathlib import Path
import sys
import time

import public_windows_asr_robustness as stress
import public_windows_asr_probe as base
from runtime_language_switch import MIN_CONFIDENCE, MIN_SPAN_FRAMES, TOLERANCE

CASES = ('uk-clean', 'uk-quiet', 'uk-noisy', 'en-clean', 'uk-en', 'en-uk')


def views(spans, frames):
    stress.split_helper().validate_spans(spans, frames)
    total = sum(s['end'] - s['start'] for s in spans)
    if total < 2 * MIN_SPAN_FRAMES:
        return []
    remaining = total // 2
    left, right = [], []
    for s in spans:
        n = min(remaining, s['end'] - s['start'])
        if n:
            left.append({'start': s['start'], 'end': s['start'] + n})
        if s['start'] + n < s['end']:
            right.append({'start': s['start'] + n, 'end': s['end']})
        remaining -= n
    return [left, right]


def select(baseline, probes):
    if len(probes) != 2:
        return None
    for p in probes:
        if (type(p.get('language')) is not str or not p['language']
                or not stress.finite_number(p.get('probability'))
                or not 0 <= p['probability'] <= 1):
            raise ValueError('Malformed acoustic language probe.')
    a, b = probes
    if (a['language'] == b['language'] != baseline
            and min(a['probability'], b['probability']) >= MIN_CONFIDENCE):
        return a['language']
    return None


def acceptable(result, frames):
    return (any(s['text'].strip() for s in result['segments'])
            and all(s['end'] <= frames / stress.RATE + TOLERANCE for s in result['segments']))


def target(args):
    out = args.evidence_dir / 'holdout'
    report = {'status': 'RUNNING', 'source_commit': args.source_commit, 'observations': [],
              'scope': 'acoustic identity diagnostic, no quality acceptance'}
    try:
        if sys.platform != 'win32' or sys.version_info[:3] != (3, 11, 18):
            raise ValueError('Use pinned Windows CPython 3.11.18.')
        def audit(event, _):
            if event in {'socket.connect', 'socket.getaddrinfo', 'urllib.Request', 'http.client.connect'}:
                raise PermissionError('Network forbidden during inference.')
        sys.addaudithook(audit)
        import numpy as np
        import faster_whisper
        from faster_whisper.audio import decode_audio
        from faster_whisper.vad import VadOptions, get_speech_timestamps
        base.require_bundled_native_modules(report, Path(sys.executable).parent, phase='identity_imports')
        sources = json.loads((out / 'sources.json').read_text(encoding='utf-8'))
        model = faster_whisper.WhisperModel(str(args.work_dir / 'faster-whisper-small'),
                    device='cpu', compute_type='int8', cpu_threads=2, num_workers=1, local_files_only=True)
        for pair, (u, e) in enumerate(zip(sources['uk'], sources['en'], strict=True)):
            audio = []
            for item in (u, e):
                path = out / item['audio']
                if path.parent != out or base.sha(path) != item['sha256']:
                    raise ValueError('Source audio changed.')
                audio.append(decode_audio(str(path), sampling_rate=stress.RATE))
            directory = out / f'pair-{pair}'
            directory.mkdir()
            cases = {}
            for name, (samples, ref, transform) in stress.make_cases(*audio, u['reference'], e['reference']).items():
                if name not in CASES:
                    continue
                path = directory / (name + '.wav')
                stress.write_pcm(path, samples)
                cases[name] = {'frames': stress.inspect_pcm(path), 'sha256': base.sha(path),
                               'reference': ref, 'transform': transform}
            base.write_json(directory / 'cases.json', cases)
            for name in CASES:
                case = cases[name]
                def bound():
                    return stress.bound_stress_pcm(directory / (name+'.wav'), case)
                t0 = time.monotonic()
                original = stress.decode_unsplit(model.transcribe, bound(), frames=case['frames'],
                        selected='auto', vad_filter=False, multilingual=False)
                baseline_elapsed = time.monotonic()-t0
                t1 = time.monotonic()
                decoded = decode_audio(bound(), sampling_rate=stress.RATE)
                if len(decoded) != case['frames']:
                    raise ValueError('PCM geometry changed.')
                spans = get_speech_timestamps(decoded, VadOptions(min_silence_duration_ms=300,
                                      speech_pad_ms=100), sampling_rate=stress.RATE)
                partitions = views(spans, case['frames'])
                probes = []
                for partition in partitions:
                    speech = np.concatenate([decoded[s['start']:s['end']] for s in partition])
                    lang, prob, distribution = model.detect_language(audio=speech, vad_filter=False,
                                                     language_detection_segments=1)
                    probes.append({'language': lang, 'probability': prob,
                                   'distribution': [[str(k), float(v)] for k, v in distribution]})
                chosen = select(original['detected_language'], probes)
                candidate = None
                if chosen is not None:
                    candidate = stress.decode_unsplit(model.transcribe, bound(), frames=case['frames'],
                            selected=chosen, vad_filter=False, multilingual=False)
                accepted = candidate is not None and acceptable(candidate, case['frames'])
                report['observations'].append({'pair': pair, 'case': name,
                    'audio_sha256': case['sha256'], 'baseline': original, 'candidate': candidate,
                    'vad_spans': spans, 'views': partitions, 'probes': probes,
                    'chosen_language': chosen, 'accepted': accepted,
                    'baseline_seconds': baseline_elapsed, 'additional_seconds': time.monotonic()-t1,
                    'model_transcribe_calls': 1+int(candidate is not None),
                    'language_probe_calls': len(probes)})
                base.write_json(out / 'inference.json', report)
        if len(report['observations']) != 3 * len(CASES):
            raise ValueError('Incomplete identity observations.')
        base.require_bundled_native_modules(report, Path(sys.executable).parent, phase='identity_inference')
        report['status'] = 'PASS'
    except BaseException as e:
        report.update(status='FAIL', error_type=type(e).__name__, error=str(e))
        raise
    finally:
        base.write_json(out / 'inference.json', report)


def score(output, sources, report, head):
    quality = stress.load('identity_host_quality', base.ROOT / 'src/carr_library/transcription_quality.py')
    records = report['observations']
    if len(records) != 3 * len(CASES):
        raise ValueError('Incomplete identity matrix.')
    seen, scores = set(), []
    for row in records:
        pair, name = row['pair'], row['case']
        if (type(pair) is not int or not 0 <= pair < 3 or name not in CASES
                or (pair, name) in seen):
            raise ValueError('Unexpected identity case.')
        seen.add((pair, name))
        directory = output / f'pair-{pair}'
        case = json.loads((directory / 'cases.json').read_text(encoding='utf-8'))[name]
        u, e = sources['uk'][pair]['reference'], sources['en'][pair]['reference']
        expected = {'uk-clean': u, 'uk-quiet': u, 'uk-noisy': u, 'en-clean': e,
                    'uk-en': u+' '+e, 'en-uk': e+' '+u}[name]
        stress.bound_stress_pcm(directory / (name+'.wav'), case)
        if case['reference'] != expected or row['audio_sha256'] != case['sha256']:
            raise ValueError('Identity source changed.')
        # Independent reconstruction by indexing the cumulative speech axis,
        # not calling the runtime views/selection functions.
        raw = row['vad_spans']
        stress.split_helper().validate_spans(raw, case['frames'])
        length = sum(s['end']-s['start'] for s in raw)
        derived = []
        if length >= 2 * MIN_SPAN_FRAMES:
            for lo, hi in ((0, length//2), (length//2, length)):
                cursor, view = 0, []
                for span in raw:
                    n = span['end']-span['start']
                    a, b = max(lo, cursor), min(hi, cursor+n)
                    if a < b:
                        view.append({'start': span['start']+a-cursor, 'end': span['start']+b-cursor})
                    cursor += n
                derived.append(view)
        probes = row['probes']
        if row['views'] != derived or len(probes) != len(derived):
            raise ValueError('Identity views differ from original acoustic spans.')
        for probe in probes:
            dist = probe['distribution']
            if (not dist or len({x[0] for x in dist}) != len(dist)
                    or any(type(k) is not str or not k or not stress.finite_number(v)
                           or not 0 <= v <= 1 for k,v in dist)
                    or not stress.finite_number(probe['probability'])
                    or abs(sum(v for _,v in dist)-1) > 0.02
                    or dist[0][0] != probe['language']
                    or abs(dist[0][1]-probe['probability']) > 1e-6
                    or any(v > dist[0][1]+1e-6 for _,v in dist)):
                raise ValueError('Invalid actual language distribution.')
        original, candidate = row['baseline'], row['candidate']
        chosen = None
        if (len(probes) == 2 and probes[0]['language'] == probes[1]['language']
                and probes[0]['language'] != original['detected_language']
                and all(p['probability'] >= MIN_CONFIDENCE for p in probes)):
            chosen = probes[0]['language']
        if (chosen != row['chosen_language'] or (candidate is None) != (chosen is None)
                or row['model_transcribe_calls'] != 1+int(chosen is not None)
                or row['language_probe_calls'] != len(derived)):
            raise ValueError('Decision/call accounting differs from actual probes.')
        for rec in (original,) if candidate is None else (original,candidate):
            if (rec['inference_completed'] is not True or rec['decoder_calls'] != 1
                    or not stress.finite_number(rec['duration'])
                    or abs(rec['duration']-case['frames']/stress.RATE)>TOLERANCE
                    or type(rec['detected_language']) is not str or not rec['detected_language']
                    or not stress.finite_number(rec['language_probability'])
                    or not 0 <= rec['language_probability'] <= 1):
                raise ValueError('Invalid decoder receipt.')
            previous = 0.
            for s in rec['segments']:
                if (not stress.finite_number(s['start']) or not stress.finite_number(s['end'])
                        or not previous <= s['start'] <= s['end'] or type(s['text']) is not str):
                    raise ValueError('Invalid segment geometry.')
                previous = s['start']
        accepted = (candidate is not None and bool(' '.join(s['text'].strip() for s in candidate['segments']).strip())
                    and max([0.] + [s['end'] for s in candidate['segments']]) <= case['frames']/stress.RATE+TOLERANCE)
        if (row['accepted'] is not accepted or (candidate is not None and candidate['detected_language'] != chosen)
                or any(not stress.finite_number(row[k]) or row[k]<0
                       for k in ('baseline_seconds','additional_seconds'))):
            raise ValueError('Incorrect selection or timing receipt.')
        for mode, rec in [('baseline',original), ('policy',candidate if accepted else original)]:
            transcript = ' '.join(s['text'].strip() for s in rec['segments']).strip()
            w = quality.review_recognized_words(expected, transcript)
            c = quality.review_recognized_characters(expected, transcript)
            overrun = max([0.] + [s['end']-case['frames']/stress.RATE for s in rec['segments']])
            scores.append({'pair': pair, 'case': name, 'mode': mode, 'audio_sha256': case['sha256'],
                'detected_language': rec['detected_language'], 'known_language': None if name in ('uk-en','en-uk') else name[:2],
                'word_errors': w['word_errors'], 'reference_words': w['reference_words'],
                'character_errors': c['character_errors'], 'reference_characters': c['reference_characters'],
                'WER': w['word_error_rate'], 'CER': c['character_error_rate'],
                'boundary_overrun_seconds': overrun, 'boundary': 'PASS' if overrun<=TOLERANCE else 'FAIL',
                'candidate_accepted': accepted, 'elapsed_seconds': row['baseline_seconds']+(row['additional_seconds'] if mode=='policy' else 0),
                'model_transcribe_calls': row['model_transcribe_calls'] if mode=='policy' else 1,
                'language_probe_calls': row['language_probe_calls'] if mode=='policy' else 0})
    summary = {'status':'EXECUTION_PASS','source_commit':head,'model_revision':base.MODEL_REVISION,
               'native_egress':'NOT_RUN','supplied_worker_execution':'NOT_RUN','quality_acceptance':'NOT_CLAIMED',
               'selection_scope':'Fixed residual cohort, all languages eligible, two disjoint speech views, original PCM decode; includes mixed negative controls; no expected language or reference in selection; baseline reused and full additional cost retained.',
               'scores':scores}
    base.write_json(output/'summary.json',summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2))
