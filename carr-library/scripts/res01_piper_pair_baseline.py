"""Qualification only: matched carrier intelligibility, never cloning-quality acceptance."""
import argparse
from array import array
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import wave

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('res01_public_asr', ROOT / 'scripts/public_windows_asr_probe.py')
BASE = importlib.util.module_from_spec(spec)
spec.loader.exec_module(BASE)
_DIVERSE_UK = (
    "Біля відчиненого вікна стоїть дерев'яний стіл.",
    "На подвір'ї діти збирають жовте листя.",
    "Після дощу над містом з'явилася веселка.",
    "У бібліотеці відвідувачі обирають нові книжки.",
    "Ми почули тихий шурхіт за дверима.",
    "Обережно постав чашку на полицю.",
    "Вузька стежка веде крізь густий ліс.",
    "Сестра розповіла цікаву історію про подорож.",
    "Завтра вранці вирушимо до залізничної станції.",
    "На кухні пахне свіжим хлібом і м'ятою.",
    "Хлопчик уважно слухав розмову дорослих.",
    "Під старим мостом повільно тече річка.",
    "Вечірнє світло торкнулося верхівок дерев.",
    "Будь ласка, перевір, чи зачинені двері.",
    "Далеко за пагорбом видніється невелике село.",
    "Надвечір повернемося додому й продовжимо читання.",
)

# Exactly the three synthetic target texts used by #3557, no corpus tuning.
TEXTS = {'en-short': 'It is a quiet morning today.',
         'uk-short': 'Сьогодні погожий ранок.',
         'uk-long': ' '.join(_DIVERSE_UK)}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, text=True, timeout=30).strip()


def identity():
    require(git('rev-parse', 'HEAD:carr-library/src') == '1630049d0fd229eae44ed422ce2ac92ab7cce15e',
            'Production source tree changed.')
    return git('rev-parse', 'HEAD')


def prepare(root):
    root.mkdir(exist_ok=False)
    evidence = root / 'evidence'
    evidence.mkdir()
    head = identity()
    for lang in ('en', 'uk'):
        command = [sys.executable, '-B', str(ROOT / 'scripts/prepare_piper_studio_runtime.py'),
                   '--language', lang, '--destination', str(root / ('piper-' + lang))]
        if lang == 'en':
            command.append('--accept-english-model-terms')
        result = subprocess.run(command, cwd=ROOT, check=True, capture_output=True,
                                encoding='utf-8', timeout=480)
        receipt = json.loads(result.stdout)
        require(receipt['status'] == 'PASS' and receipt['inference'] == 'NOT_RUN',
                'Pinned carrier preparation failed.')
        BASE.write_json(evidence / ('admission-' + lang + '.json'), receipt)
    BASE.host_probe(argparse.Namespace(work_dir=root / 'asr-work',
        evidence_dir=root / 'asr-private-evidence', source_commit=head, imports_only=True))
    model = root / 'asr-model'
    model.mkdir()
    for name, (size, checksum) in BASE.MODEL_FILES.items():
        BASE.download(f'https://huggingface.co/{BASE.MODEL_REPOSITORY}/resolve/{BASE.MODEL_REVISION}/{name}',
                      model / name, checksum, size)
    BASE.write_json(evidence / 'prepared.json', dict(status='PASS', source_sha=head,
        source_tree='1630049d0fd229eae44ed422ce2ac92ab7cce15e', asr_revision=BASE.MODEL_REVISION,
        runtime_inventory_sha256=BASE.sha(root / 'asr-private-evidence/runtime-file-inventory.json')))


def target(root):
    require(sys.platform == 'win32' and sys.version_info[:3] == (3, 11, 18),
            'Use the existing pinned Windows ASR interpreter.')
    def audit(event, _args):
        if event in {'socket.connect', 'socket.connect_ex', 'socket.getaddrinfo',
                     'socket.bind', 'socket.sendto', 'urllib.Request', 'http.client.connect'}:
            raise PermissionError('Independent ASR diagnostic requires local files.')
    sys.addaudithook(audit)
    import faster_whisper
    report = dict(status='RUNNING', observations=[])
    BASE.require_bundled_native_modules(report, Path(sys.executable).parent, phase='after_import')
    model = faster_whisper.WhisperModel(str(root / 'asr-model'), device='cpu',
        compute_type='int8', cpu_threads=2, num_workers=1, local_files_only=True)
    cases = json.loads((root / 'cases.json').read_text(encoding='utf-8'))
    require(len(cases) == 7, 'Expected one English and six Ukrainian carrier observations.')
    for case in cases:
        audio = root / 'pcm' / (case['id'] + '.wav')
        require(BASE.sha(audio) == case['audio_sha256'], 'PCM changed before ASR.')
        started = time.monotonic()
        generated, info = model.transcribe(str(audio), language=case['language'], task='transcribe',
            beam_size=5, temperature=0.0, vad_filter=False, condition_on_previous_text=False)
        segments = [{'start': s.start, 'end': s.end, 'text': s.text} for s in generated]
        require(BASE.sha(audio) == case['audio_sha256'], 'ASR altered PCM.')
        report['observations'].append(dict(**case, transcript=' '.join(s['text'].strip() for s in segments).strip(),
            segments=segments, duration=info.duration, elapsed_seconds=round(time.monotonic()-started, 3)))
        BASE.write_json(root / 'observations.json', report)
    BASE.require_bundled_native_modules(report, Path(sys.executable).parent, phase='after_inference')
    report['status'] = 'PASS'
    BASE.write_json(root / 'observations.json', report)


def run(root):
    from carr_library.audio.model_manifest import LocalModelManifest, offline_environment
    from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry
    from carr_library.transcription_quality import review_recognized_words, review_recognized_characters
    from res01_openvoice_bilingual import choose_carrier
    from res01_omnivoice_acceptance import clean_source
    prepared = json.loads((root / 'evidence/prepared.json').read_text(encoding='utf-8'))
    head = identity()
    require(prepared['status'] == 'PASS' and prepared['source_sha'] == clean_source(ROOT.parent) == head,
            'Prepared source changed.')
    manifests, profiles, admitted = {}, {}, {}
    library = root / 'library'
    library.mkdir()
    store = EngineProfileStore(library)
    for lang in ('en', 'uk'):
        receipt = json.loads((root / 'evidence' / ('admission-' + lang + '.json')).read_text(encoding='utf-8'))
        path = root / ('piper-' + lang) / 'manifest.json'
        m = LocalModelManifest.load(path, engine='piper', expected_sha256=receipt['manifest_sha256'])
        admitted[lang] = m.verify(require_complete=True, require_unlinked=True)
        profiles[lang] = store.register(path, expected_sha256=m.manifest_sha256)
        manifests[lang] = m
    registry = configured_voice_registry(library)
    rows = registry.voices()
    pcm_dir = root / 'pcm'
    pcm_dir.mkdir()
    cases, identities = [], {}
    for lang, speaker in (('en', None), ('uk', 0), ('uk', 1), ('uk', 2)):
        manifest, profile = manifests[lang], profiles[lang]
        voice = choose_carrier(rows, profile.id, lang, speaker_id=speaker, manifest_sha256=manifest.manifest_sha256)
        cache = registry.cache_identity(voice)
        require(cache.get('local_profile_id') == profile.id and cache.get('manifest_sha256') == manifest.manifest_sha256
                and (('speaker_id' not in cache) if speaker is None else
                     (type(cache.get('speaker_id')) is int and cache['speaker_id'] == speaker)),
                'Wrong carrier identity.')
        identities[voice] = cache
        for kind in (('short',) if lang == 'en' else ('short', 'long')):
            text = TEXTS[lang + '-' + kind]
            case_id = lang + '-' + str(speaker if speaker is not None else 'single') + '-' + kind
            audio = pcm_dir / (case_id + '.wav')
            started = time.monotonic()
            registry.synthesize(text, audio, voice=voice, language=lang)
            with wave.open(str(audio), 'rb') as w:
                rate, frames = w.getframerate(), w.getnframes()
                require((w.getnchannels(), w.getsampwidth(), rate, w.getcomptype()) == (1, 2, 22050, 'NONE')
                        and 0 < frames <= 180 * rate, 'Unexpected bounded carrier PCM geometry.')
                samples = array('h', w.readframes(frames))
                if sys.byteorder != 'little':
                    samples.byteswap()
                require(len(samples) == frames and any(samples), 'Incomplete or silent carrier PCM.')
            cases.append(dict(id=case_id, language=lang, speaker_id=speaker, reference=text,
                audio_sha256=BASE.sha(audio), frames=frames, sample_rate=rate,
                rail_samples=sum(x in (-32768,32767) for x in samples), synthesis_seconds=round(time.monotonic()-started,3)))
    require(len(cases) == 7, 'Incomplete carrier matrix.')
    reopened = configured_voice_registry(library)
    require(all(reopened.cache_identity(v) == c for v,c in identities.items()), 'Reopened carrier changed.')
    for lang,m in manifests.items():
        require(m.verify(require_complete=True, require_unlinked=True) == admitted[lang], 'Carrier assets changed.')
    BASE.write_json(root / 'cases.json', cases)
    BASE.write_json(root / 'evidence/pcm-summary.json', dict(status='PASS', source_sha=head,
        carrier_identities=identities, cases=cases, OpenVoice='NOT_RUN'))
    runtime = root / 'asr-work/extracted/python'
    inventory = root / 'asr-private-evidence/runtime-file-inventory.json'
    require(BASE.sha(inventory) == prepared['runtime_inventory_sha256'], 'ASR inventory receipt changed.')
    before = json.loads(inventory.read_text(encoding='utf-8'))
    require(BASE.inventory(runtime) == before, 'ASR runtime changed before use.')
    env = offline_environment()
    for key in list(env):
        if key.upper().startswith(('PYTHON', 'PIP_', 'UV_', 'CONDA', 'VIRTUAL_ENV')):
            env.pop(key, None)
    env.update(OMP_NUM_THREADS='2', MKL_NUM_THREADS='2', PYTHONUTF8='1')
    subprocess.run([str(runtime / 'python.exe'), '-B', '-I', str(Path(__file__).resolve()),
                    '--phase', 'target', '--output', str(root)], cwd=root, env=env, timeout=900, check=True)
    observed = json.loads((root / 'observations.json').read_text(encoding='utf-8'))
    require(observed['status'] == 'PASS' and observed['loaded_vc_or_openmp_all_bundled'] is True
            and len(observed['observations']) == len(cases), 'Incomplete independent ASR observations.')
    scores = []
    for case, row in zip(cases, observed['observations']):
        require(all(row[k] == v for k,v in case.items()) and
                BASE.sha(pcm_dir / (case['id'] + '.wav')) == case['audio_sha256'], 'Scored case changed.')
        scores.append(dict(**row, word_review=review_recognized_words(row['reference'], row['transcript']),
                           character_review=review_recognized_characters(row['reference'], row['transcript'])))
    require(BASE.inventory(runtime) == before and clean_source(ROOT.parent) == head
            and all(BASE.sha(root / 'asr-model' / name) == pin for name,(_,pin) in BASE.MODEL_FILES.items()),
            'Source, ASR runtime or model changed.')
    require(all(m.verify(require_complete=True, require_unlinked=True) == admitted[lang]
                for lang,m in manifests.items()), 'Carrier changed during independent review.')
    BASE.write_json(root / 'evidence/quality.json', dict(status='PASS', source_sha=head,
        model_revision=BASE.MODEL_REVISION, model_hashes={k:v[1] for k,v in BASE.MODEL_FILES.items()},
        decode_parameters=dict(beam_size=5, temperature=0.0, vad_filter=False, condition_on_previous_text=False),
        source_fixture_sha='53eb4df025751d2e95694ca1f62526f3741763b6', observations=scores,
        quality_threshold='NOT_SET', comparison='Matched text and ASR settings, different PCM route; not a controlled cloning A/B',
        OpenVoice='NOT_RUN', listening_quality='NOT_RUN', speaker_similarity='NOT_RUN', distribution_clearance='NOT_RUN'))
    print('MATCHED_CARRIER_BASELINE_PASS', len(scores))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', choices=('prepare','run','target'), required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    require(os.name == 'nt', 'Use the existing reviewed Windows source route.')
    {'prepare':prepare,'run':run,'target':target}[args.phase](args.output.resolve())
