"""Diagnostic-only stationary-noise suppression on full-duration public PCM.

Estimate a noise spectrum only from complete frames outside acoustic VAD.
No language, corpus identity, text, synthetic-noise seed or reference enters
the transform. Preserve the time grid; never trim speech. This is a fixed
development hypothesis, not a production or supplied-worker policy.
"""
import io
import hashlib
import json
from pathlib import Path
import sys
import time
import wave

import public_windows_asr_robustness as stress
import public_windows_asr_probe as base
from runtime_language_switch import TOLERANCE

WINDOW = 512
HOP = 256
# At least 300ms of distinct covered non-speech samples.
MIN_REFERENCE = 4800
# Conservative lower amplitude gain, not a release quality threshold.
GAIN_FLOOR = 0.5
CASES = ('uk-clean', 'uk-quiet', 'uk-noisy', 'en-clean', 'uk-en', 'en-uk', 'silence')


def reference_starts(spans, frames):
    stress.split_helper().validate_spans(spans, frames)
    if not spans:
        return []
    starts = []
    end = 0
    for start, next_end in [(s['start'], s['end']) for s in spans] + [(frames, frames)]:
        first = ((end + HOP - 1) // HOP) * HOP
        starts.extend(range(first, start - WINDOW + 1, HOP))
        end = next_end
    # Count union coverage rather than counting overlapping frames twice.
    covered = sum(WINDOW if i == 0 else min(WINDOW, s - starts[i-1])
                  for i, s in enumerate(starts))
    return starts if covered >= MIN_REFERENCE else []


def suppress(pcm, frames, spans):
    """Return exact full-length PCM16 bytes and a bounded transform receipt."""
    import numpy as np
    if type(pcm) is not bytes or stress.inspect_pcm_stream(io.BytesIO(pcm)) != frames:
        raise ValueError('PCM identity or geometry is invalid.')
    with wave.open(io.BytesIO(pcm), 'rb') as f:
        source = np.frombuffer(f.readframes(frames), dtype='<i2').astype(np.float64) / 32768
    starts = reference_starts(spans, frames)
    receipt = {'reference_starts': starts, 'applied': False,
               'reason': 'insufficient-nonspeech', 'frames': frames}
    if not starts:
        return pcm, receipt
    # sqrt-Hann analysis/synthesis; normalize the overlap-add weights.
    window = np.sqrt(np.hanning(WINDOW))
    reference = np.stack([np.abs(np.fft.rfft(source[s:s+WINDOW]*window))**2 for s in starts])
    floor = np.median(reference, axis=0)
    if not np.any(floor > 1e-14):
        return pcm, {**receipt, 'reason': 'zero-noise-estimate'}
    # Padding is used only for overlap-add, never to estimate the noise floor.
    padded = np.pad(source, (WINDOW, WINDOW + (-frames % HOP)))
    result = np.zeros_like(padded)
    weights = np.zeros_like(padded)
    for pos in range(0, len(padded)-WINDOW+1, HOP):
        spectrum = np.fft.rfft(padded[pos:pos+WINDOW]*window)
        power = np.abs(spectrum)**2
        gain = np.sqrt(np.maximum(GAIN_FLOOR**2, 1-floor/np.maximum(power, 1e-14)))
        result[pos:pos+WINDOW] += np.fft.irfft(spectrum*gain, n=WINDOW)*window
        weights[pos:pos+WINDOW] += window**2
    interior = slice(WINDOW, WINDOW+frames)
    if np.any(weights[interior] <= 0):
        raise ValueError('Noise transform lost original time coverage.')
    signal = result[interior]/weights[interior]
    if len(signal) != frames or not np.isfinite(signal).all():
        raise ValueError('Noise transform changed geometry.')
    # Never clip; if overlap-add produces an out-of-range peak, scale the
    # complete signal once, preserving its original time axis.
    peak = float(np.max(np.abs(signal)))
    scale = min(1., (32767/32768)/peak) if peak else 1.
    quantized = np.clip(np.rint(signal*scale*32768), -32768, 32767).astype('<i2')
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as f:
        f.setparams((1,2,stress.RATE,0,'NONE','not compressed'))
        f.writeframes(quantized.tobytes())
    transformed = buf.getvalue()
    if stress.inspect_pcm_stream(io.BytesIO(transformed)) != frames:
        raise ValueError('Noise transform changed PCM time grid.')
    if transformed == pcm:
        return pcm, {**receipt, 'reason':'identical-quantized-pcm'}
    return transformed, {**receipt, 'applied': True, 'reason': 'estimated-stationary-noise',
                         'peak_scale': scale}


def target(args):
    out = args.evidence_dir / 'holdout'
    report = {'status':'RUNNING', 'source_commit':args.source_commit, 'observations':[],
              'scope':'fixed stationary-noise development comparison; no quality acceptance'}
    try:
        if sys.platform != 'win32' or sys.version_info[:3] != (3,11,18):
            raise ValueError('Use pinned Windows CPython 3.11.18.')
        def audit(event, _):
            if event in {'socket.connect','socket.getaddrinfo','urllib.Request','http.client.connect'}:
                raise PermissionError('Network forbidden during inference.')
        sys.addaudithook(audit)
        import faster_whisper
        from faster_whisper.audio import decode_audio
        from faster_whisper.vad import VadOptions, get_speech_timestamps
        base.require_bundled_native_modules(report, Path(sys.executable).parent, phase='noise_imports')
        sources = json.loads((out/'sources.json').read_text(encoding='utf-8'))
        model = faster_whisper.WhisperModel(str(args.work_dir/'faster-whisper-small'),
                    device='cpu', compute_type='int8', cpu_threads=2, num_workers=1, local_files_only=True)
        for pair,(u,e) in enumerate(zip(sources['uk'],sources['en'],strict=True)):
            audio=[]
            for item in (u,e):
                path=out/item['audio']
                if path.parent != out or base.sha(path) != item['sha256']:
                    raise ValueError('Source audio changed.')
                audio.append(decode_audio(str(path),sampling_rate=stress.RATE))
            directory=out/f'pair-{pair}'
            directory.mkdir()
            cases={}
            for name,(samples,ref,transform) in stress.make_cases(*audio,u['reference'],e['reference']).items():
                path=directory/(name+'.wav')
                stress.write_pcm(path,samples)
                cases[name]={'frames':stress.inspect_pcm(path),'sha256':base.sha(path),
                             'reference':ref,'transform':transform}
            base.write_json(directory/'cases.json',cases)
            for index,name in enumerate(CASES):
                case=cases[name]
                original=stress.bound_stress_pcm(directory/(name+'.wav'),case).getvalue()
                start=time.monotonic()
                decoded=decode_audio(io.BytesIO(original),sampling_rate=stress.RATE)
                if len(decoded)!=case['frames']:
                    raise ValueError('Original PCM geometry changed.')
                spans=get_speech_timestamps(decoded,VadOptions(min_silence_duration_ms=300,speech_pad_ms=100),
                                            sampling_rate=stress.RATE)
                transformed,receipt=suppress(original,case['frames'],spans)
                preprocess=time.monotonic()-start
                digest=hashlib.sha256(transformed).hexdigest()
                if receipt['applied']:
                    with (directory/(name+'-suppressed.wav')).open('xb') as f:
                        f.write(transformed)
                observations={}
                order=['baseline','candidate'] if (pair+index)%2==0 else ['candidate','baseline']
                if not receipt['applied']:
                    order=['baseline']
                for mode in order:
                    t=time.monotonic()
                    result=stress.decode_unsplit(model.transcribe,
                         io.BytesIO(original if mode=='baseline' else transformed),
                         frames=case['frames'],selected='auto',vad_filter=False,multilingual=False)
                    observations[mode]={'result':result,'seconds':time.monotonic()-t}
                report['observations'].append({'pair':pair,'case':name,
                    'audio_sha256':case['sha256'],'transformed_sha256':digest,
                    'vad_spans':spans,'transform':receipt,'preprocess_seconds':preprocess,
                    'decode_order':order,'decodes':observations})
                base.write_json(out/'inference.json',report)
        if len(report['observations'])!=3*len(CASES):
            raise ValueError('Incomplete noise comparison.')
        base.require_bundled_native_modules(report, Path(sys.executable).parent, phase='noise_inference')
        report['status']='PASS'
    except BaseException as e:
        report.update(status='FAIL',error_type=type(e).__name__,error=str(e))
        raise
    finally:
        base.write_json(out/'inference.json',report)


def score(output,sources,report,head):
    quality=stress.load('noise_host_quality',base.ROOT/'src/carr_library/transcription_quality.py')
    records=report['observations']
    if len(records)!=3*len(CASES):
        raise ValueError('Incomplete noise comparison.')
    seen=set()
    scores=[]
    for row in records:
        pair,name=row['pair'],row['case']
        if type(pair) is not int or not 0<=pair<3 or name not in CASES or (pair,name) in seen:
            raise ValueError('Unexpected noise comparison row.')
        seen.add((pair,name))
        directory=output/f'pair-{pair}'
        case=json.loads((directory/'cases.json').read_text(encoding='utf-8'))[name]
        original=stress.bound_stress_pcm(directory/(name+'.wav'),case).getvalue()
        u,e=sources['uk'][pair]['reference'],sources['en'][pair]['reference']
        expected={'uk-clean':u,'uk-quiet':u,'uk-noisy':u,'en-clean':e,'uk-en':u+' '+e,'en-uk':e+' '+u,'silence':''}[name]
        if case['reference']!=expected or row['audio_sha256']!=case['sha256']:
            raise ValueError('Original case identity changed.')
        # Independent check that every selected reference frame lies entirely
        # outside speech and has adequate unique sample coverage.
        spans=row['vad_spans']
        stress.split_helper().validate_spans(spans,case['frames'])
        selected=row['transform']['reference_starts']
        possible=[s for s in range(0,case['frames']-WINDOW+1,HOP)
                  if not any(s<t['end'] and s+WINDOW>t['start'] for t in spans)] if spans else []
        unique=sum(WINDOW if i==0 else min(WINDOW,s-possible[i-1]) for i,s in enumerate(possible))
        if selected!=(possible if unique>=MIN_REFERENCE else []):
            raise ValueError('Noise reference inventory differs from original VAD geometry.')
        # Replay deterministic transform from exact original bytes; retain both
        # waveforms and independently verify the emitted digest and frame count.
        replay,receipt=suppress(original,case['frames'],spans)
        if receipt!=row['transform'] or hashlib.sha256(replay).hexdigest()!=row['transformed_sha256']:
            raise ValueError('Noise transform receipt mismatch.')
        if receipt['applied']:
            path=directory/(name+'-suppressed.wav')
            if base.sha(path)!=row['transformed_sha256'] or stress.inspect_pcm(path)!=case['frames']:
                raise ValueError('Transformed PCM identity changed.')
        elif replay!=original:
            raise ValueError('Rejected transform must preserve exact original PCM.')
        expected_order=['baseline','candidate'] if (pair+CASES.index(name))%2==0 else ['candidate','baseline']
        if not receipt['applied']:
            expected_order=['baseline']
        if row['decode_order']!=expected_order or set(row['decodes'])!=set(expected_order):
            raise ValueError('Counterbalanced decode inventory mismatch.')
        pre=row['preprocess_seconds']
        if not stress.finite_number(pre) or pre<0:
            raise ValueError('Invalid preprocessing timing.')
        for mode in ('baseline','policy'):
            item=row['decodes']['candidate' if mode=='policy' and receipt['applied'] else 'baseline']
            rec=item['result']
            elapsed=item['seconds']
            if (rec['inference_completed'] is not True or rec['decoder_calls']!=1
                    or not stress.finite_number(rec['duration'])
                    or abs(rec['duration']-case['frames']/stress.RATE)>TOLERANCE
                    or type(rec['detected_language']) is not str or not rec['detected_language']
                    or not stress.finite_number(rec['language_probability'])
                    or not 0<=rec['language_probability']<=1
                    or not stress.finite_number(elapsed) or elapsed<0):
                raise ValueError('Invalid actual inference receipt.')
            previous=0.
            for s in rec['segments']:
                if (not stress.finite_number(s['start']) or not stress.finite_number(s['end'])
                        or not previous<=s['start']<=s['end'] or type(s['text']) is not str):
                    raise ValueError('Invalid actual segment geometry.')
                previous=s['start']
            transcript=' '.join(s['text'].strip() for s in rec['segments']).strip()
            if expected:
                words=quality.review_recognized_words(expected,transcript)
                chars=quality.review_recognized_characters(expected,transcript)
                counts={k:words[k] for k in ('word_errors','reference_words')}
                counts.update({k:chars[k] for k in ('character_errors','reference_characters')})
            else:
                counts={'word_errors':None,'reference_words':0,'character_errors':None,'reference_characters':0}
            over=max([0.]+[s['end']-case['frames']/stress.RATE for s in rec['segments']])
            scores.append({'pair':pair,'case':name,'mode':mode,'audio_sha256':case['sha256'],
                'decoder_input_sha256':row['transformed_sha256'] if mode=='policy' else case['sha256'],
                'detected_language':rec['detected_language'],'language_probability':rec['language_probability'],
                **counts,'transcript':transcript,'boundary_overrun_seconds':over,
                'boundary':'PASS' if over<=TOLERANCE else 'FAIL',
                'noise_applied':receipt['applied'],'elapsed_seconds':elapsed+(pre if mode=='policy' else 0),
                'model_transcribe_calls':1})
    summary={'status':'EXECUTION_PASS','source_commit':head,'model_revision':base.MODEL_REVISION,
             'native_egress':'NOT_RUN','supplied_worker_execution':'NOT_RUN','quality_acceptance':'NOT_CLAIMED',
             'scope':'Fixed VAD-derived stationary noise estimate, full-length PCM; fresh development rows, counterbalanced actual decoder calls; no reference-driven selection. All raw failures retained.',
             'scores':scores}
    base.write_json(output/'summary.json',summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2))
