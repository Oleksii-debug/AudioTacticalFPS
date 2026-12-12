"""The bilingual probe must not silently choose another carrier."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location(
    'res01_openvoice_bilingual', Path(__file__).resolve().parents[2] / 'scripts/res01_openvoice_bilingual.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def voice(identity='local-x:voice', engine='local-x', available=True, languages=('en-US',)):
    return SimpleNamespace(id=identity, engine=engine, available=available, languages=languages)


@pytest.mark.parametrize('lang,code', [('en', 'en-US'), ('uk', 'uk-UA'), ('uk', 'UK_ua'), ('en', 'en')])
def test_exact_carrier(lang, code):
    row = voice(languages=(code,))
    assert probe.choose_carrier([voice(identity='local-y:voice', engine='local-y'), row], 'x', lang) == row.id


@pytest.mark.parametrize('rows', [
    [], [voice(available=False)], [voice(engine='system')], [voice(identity='system:voice')],
    [voice(languages=('uk',))], [voice(), voice(identity='local-x:other')],
])
def test_refuses_absent_ambiguous_or_unreviewed_carriers(rows):
    with pytest.raises(ValueError, match='single-voice Piper pack'):
        probe.choose_carrier(rows, 'x', 'en')


@pytest.fixture
def preflight(tmp_path, monkeypatch):
    import hashlib
    import sys
    import shutil
    from types import ModuleType

    def module(name, package=False, **attrs):
        obj = ModuleType(name)
        if package:
            obj.__path__ = []
        vars(obj).update(attrs)
        monkeypatch.setitem(sys.modules, name, obj)
        if '.' in name:
            parent, child = name.rsplit('.', 1)
            setattr(sys.modules[parent], child, obj)
        return obj

    def require(ok, message):
        if not ok:
            raise ValueError(message)

    def sha(path):
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    def fail(*args, **kwargs):
        pytest.fail('A preflight must not dispatch the neural worker or renderer')

    def local_path(path, *, must_exist=True):
        return Path(path).resolve(strict=must_exist)

    roots = {name: tmp_path / name for name in ('toolkit', 'refs', 'ffmpeg', 'piper_en', 'piper_uk', 'outputs')}
    for path in roots.values():
        path.mkdir()
    reference = roots['refs'] / 'en.wav'
    reference.write_bytes(b'synthetic reference bytes; not an actual WAV')
    ffmpeg = roots['ffmpeg'] / 'ffmpeg.exe'
    ffmpeg.write_bytes(b'not executed')
    manifests = {}
    for lang in ('en', 'uk'):
        path = roots['piper_' + lang] / 'manifest.json'
        path.write_text(lang, encoding='utf-8')
        manifests[path] = SimpleNamespace(root=path.parent, manifest_sha256=sha(path), lang=lang, settings={})
    runtime = {'weights': {'fixture': 'a' * 64}}
    calls = []
    state = SimpleNamespace(bad_copy=False, ambiguous=False, speakers={}, bad_identity=None)

    def copy(source, destination, *, maximum, cancelled):
        calls.append('copy')
        shutil.copyfile(source, destination)
        if state.bad_copy:
            destination.write_bytes(b'substituted')
        return destination.stat().st_size, sha(destination)

    class Store:
        def __init__(self, path):
            self.path = path

        def register(self, path, *, name, expected_sha256):
            calls.append('register')
            manifest = manifests[path]
            assert expected_sha256 == manifest.manifest_sha256
            return SimpleNamespace(id=manifest.lang)

    def rows():
        result = []
        for manifest in manifests.values():
            lang = manifest.lang
            engine = 'local-' + lang
            if lang in state.speakers:
                for speaker in state.speakers[lang]:
                    result.append(voice(identity=f'{engine}:{manifest.manifest_sha256[:24]}:speaker:{speaker}',
                                        engine=engine, languages=(lang,)))
            else:
                result.append(voice(identity=engine + ':voice', engine=engine, languages=(lang,)))
        if state.ambiguous:
            result.append(voice(identity='local-en:other', engine='local-en'))
        return result

    def carrier_identity(identity):
        if ':speaker:' not in identity:
            return {'id': identity}
        lang = identity.split(':', 1)[0].removeprefix('local-')
        manifest = next(m for m in manifests.values() if m.lang == lang)
        result = dict(id=identity, speaker_id=int(identity.rsplit(':', 1)[1]),
                      manifest_sha256=manifest.manifest_sha256, local_profile_id=lang)
        if state.bad_identity:
            result[state.bad_identity] = False
        return result

    state.manifests = manifests

    module('res01_omnivoice_acceptance', CASES={}, CountingRegistry=None, clean_source=lambda _: 'c' * 40,
           measure_scene_signal=fail, require=require, script_for=fail, sha=sha, verify_scene_render=fail)
    module('carr_library', package=True)
    module('carr_library.audio', package=True)
    module('carr_library.ui', package=True)
    module('carr_library.audio.kx47_named_voice', ENGINE='kx47-openvoice', prepare_named_voice=fail,
           __file__=str(Path(probe.__file__).resolve().parents[2] / 'carr-library/src/named.py'))
    module('carr_library.audio.kx47_voice_profile', _read_wav=lambda *a, **k: (24000, 1, 2, 72000, 'pcm'),
           openvoice_transfer_identity=lambda _: runtime, _copy_input=copy)
    module('carr_library.audio.model_manifest', local_path=local_path,
           LocalModelManifest=SimpleNamespace(load=lambda path, **_: manifests[path]))
    module('carr_library.audio.production', render_project=fail, speech_segments=fail)
    module('carr_library.operations', ResourceBroker=fail)
    module('carr_library.runtime_settings', EngineProfileStore=Store,
           configured_voice_registry=lambda *a, **k: SimpleNamespace(voices=rows, cache_identity=carrier_identity))
    module('carr_library.ui.audio_studio', StudioController=fail)
    args = SimpleNamespace(authorized=True, reference_is_monolingual=True, personal_noncommercial=True,
                           reference_language='en', toolkit=roots['toolkit'], reference=reference, ffmpeg=ffmpeg,
                           piper_en=roots['piper_en']/'manifest.json', piper_uk=roots['piper_uk']/'manifest.json',
                           output=roots['outputs']/'new', preflight_only=True, extended=False)
    fake_script = tmp_path / 'repo' / 'carr-library' / 'scripts' / 'probe.py'
    monkeypatch.setattr(probe, '__file__', str(fake_script))
    sys.modules['carr_library.audio.kx47_named_voice'].__file__ = str(tmp_path/'repo'/'carr-library'/'src'/'named.py')
    return probe, args, state, calls


@pytest.mark.parametrize('lang', ['en', 'uk'])
def test_preflight_separates_declared_and_executed(preflight, lang):
    import json
    probe, args, _, calls = preflight
    args.reference_language = lang
    probe.run(args)
    receipt = json.loads((args.output/'preflight.json').read_text(encoding='utf-8'))
    assert receipt['declared_languages'] == [lang, 'uk' if lang == 'en' else 'en']
    assert receipt['rendered_languages'] == [] and receipt['inference'] == 'NOT_RUN'
    assert receipt['status'] == 'PREFLIGHT_PASS'
    assert (args.output/'reference.wav').read_bytes() == args.reference.read_bytes()
    assert not (args.output/'acceptance.json').exists()
    assert calls == ['copy', 'register', 'register']


@pytest.mark.parametrize('field', ['authorized', 'reference_is_monolingual', 'personal_noncommercial'])
def test_consent_required_before_outputs(preflight, field):
    probe, args, _, calls = preflight
    setattr(args, field, False)
    with pytest.raises(ValueError, match='Explicit reference consent'):
        probe.run(args)
    assert not args.output.exists() and not calls


def test_reference_copy_mismatch_blocks_receipt(preflight):
    probe, args, state, calls = preflight
    state.bad_copy = True
    with pytest.raises(ValueError, match='Private reference snapshot differs'):
        probe.run(args)
    assert calls == ['copy']
    assert not (args.output/'preflight.json').exists()


def test_ambiguous_carrier_blocks_receipt(preflight):
    probe, args, state, calls = preflight
    state.ambiguous = True
    with pytest.raises(ValueError, match='single-voice Piper pack'):
        probe.run(args)
    assert not (args.output/'preflight.json').exists()


def test_output_cannot_be_inside_reference_directory(preflight):
    probe, args, _, calls = preflight
    args.output = args.reference.parent/'new'
    with pytest.raises(ValueError, match='separate from checkout'):
        probe.run(args)
    assert not args.output.exists() and not calls


def test_invalid_reference_language_refused(preflight):
    probe, args, _, calls = preflight
    args.reference_language = 'fr'
    with pytest.raises(ValueError, match='Choose en or uk'):
        probe.run(args)
    assert not args.output.exists() and not calls


@pytest.mark.parametrize('speaker', [0, 1, 2])
def test_three_speaker_pack_explicit_preflight(preflight, speaker):
    import json
    probe, args, state, _ = preflight
    state.speakers['uk'] = [0, 1, 2]
    state.manifests[args.piper_uk].settings['speaker_ids'] = [0, 1, 2]
    args.piper_uk_speaker = speaker
    probe.run(args)
    receipt = json.loads((args.output/'preflight.json').read_text(encoding='utf-8'))
    assert receipt['carrier_ids']['uk'].endswith(f':speaker:{speaker}')
    assert receipt['carrier_speaker_ids'] == {'en': None, 'uk': speaker}
    assert receipt['carrier_identity']['uk']['speaker_id'] == speaker
    assert receipt['inference'] == 'NOT_RUN'


@pytest.mark.parametrize('speaker', [True, -1, 4096, '1', 3])
def test_invalid_or_unadmitted_speaker_refused_before_private_output(preflight, speaker):
    probe, args, state, calls = preflight
    state.speakers['uk'] = [0, 1, 2]
    state.manifests[args.piper_uk].settings['speaker_ids'] = [0, 1, 2]
    args.piper_uk_speaker = speaker
    with pytest.raises(ValueError, match='Piper speaker'):
        probe.run(args)
    assert not args.output.exists() and not calls


@pytest.mark.parametrize('field', ['speaker_id', 'manifest_sha256', 'local_profile_id'])
def test_carrier_identity_mismatch_refuses_preflight(preflight, field):
    probe, args, state, _ = preflight
    state.speakers['uk'] = [0, 1, 2]
    state.manifests[args.piper_uk].settings['speaker_ids'] = [0, 1, 2]
    args.piper_uk_speaker = 1
    state.bad_identity = field
    with pytest.raises(ValueError, match='speaker identity changed'):
        probe.run(args)
    assert not (args.output/'preflight.json').exists()


@pytest.mark.parametrize('fault', ['missing', 'wrong-pack', 'wrong-digest', 'wrong-language',
                                   'unavailable', 'duplicate'])
def test_explicit_speaker_never_falls_back(fault):
    digest = 'a' * 64
    exact = f'local-x:{digest[:24]}:speaker:1'
    row = voice(identity=exact, languages=('uk-UA',))
    other = voice(identity=f'local-x:{digest[:24]}:speaker:2', languages=('uk-UA',))
    if fault == 'missing':
        rows = [other]
    elif fault == 'wrong-pack':
        rows = [other, voice(identity=exact, engine='local-y', languages=('uk-UA',))]
    elif fault == 'wrong-digest':
        rows = [other, voice(identity='local-x:' + 'b'*24 + ':speaker:1', languages=('uk-UA',))]
    elif fault == 'wrong-language':
        rows = [other, voice(identity=exact, languages=('en-US',))]
    elif fault == 'unavailable':
        rows = [other, voice(identity=exact, available=False, languages=('uk-UA',))]
    else:
        rows = [other, row, row]
    with pytest.raises(ValueError, match='Explicit Piper speaker'):
        probe.choose_carrier(rows, 'x', 'uk', speaker_id=1, manifest_sha256=digest)


def test_real_registered_piper_three_speaker_contract(tmp_path, monkeypatch):
    """Actual manifest, engine and registry, synthetic files only; never execute them."""
    import hashlib
    import json
    from carr_library.audio import engines
    from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry

    monkeypatch.setattr(engines, 'default_registry', lambda **kwargs: engines.VoiceRegistry())
    monkeypatch.setattr(engines.subprocess, 'Popen',
                        lambda *a, **k: pytest.fail('A carrier review must not execute a child.'))
    root = tmp_path / 'pack'
    root.mkdir()
    payloads = {'piper.exe': b'synthetic executable', 'voice.onnx': b'synthetic model',
                'voice.json': json.dumps({'num_speakers': 3, 'speaker_id_map': {
                    'zero': 0, 'one': 1, 'two': 2}}).encode()}
    for name, payload in payloads.items():
        (root/name).write_bytes(payload)
    manifest = root/'manifest.json'
    manifest.write_text(json.dumps(dict(schema_version=1, engine='piper', model_id='fixture',
        revision='a'*40, license='Synthetic fixture', license_accepted=True, trusted_weights=True,
        files={name: hashlib.sha256(payload).hexdigest() for name, payload in payloads.items()},
        settings=dict(executable='piper.exe', model='voice.onnx', config='voice.json',
                      language='uk-UA', name='Three speakers', speaker_ids=[0, 1, 2]))), encoding='utf-8')
    library = tmp_path/'library'
    library.mkdir()
    profile = EngineProfileStore(library).register(manifest)
    registry = configured_voice_registry(library)
    rows = registry.voices()
    assert len(rows) == 3
    with pytest.raises(ValueError, match='single-voice Piper pack'):
        probe.choose_carrier(rows, profile.id, 'uk')
    for speaker in (0, 1, 2):
        selected = probe.choose_carrier(rows, profile.id, 'uk', speaker_id=speaker,
                                        manifest_sha256=profile.manifest_sha256)
        identity = registry.cache_identity(selected)
        assert identity['speaker_id'] == speaker
        assert identity['manifest_sha256'] == profile.manifest_sha256
        assert identity['local_profile_id'] == profile.id


@pytest.fixture
def shared_probe():
    helper_spec = importlib.util.spec_from_file_location(
        'res01_shared_chapter_probe', Path(__file__).resolve().parents[2] / 'scripts/res01_omnivoice_acceptance.py')
    helper = importlib.util.module_from_spec(helper_spec)
    helper_spec.loader.exec_module(helper)
    return helper


@pytest.mark.parametrize('title', ['Local OmniVoice acceptance', 'OpenVoice bilingual probe'])
@pytest.mark.parametrize('wrong_title', [False, True])
def test_shared_chapter_title_contract(shared_probe, tmp_path, monkeypatch, title, wrong_title):
    import json

    other = ('Local OmniVoice acceptance' if title == 'OpenVoice bilingual probe'
             else 'OpenVoice bilingual probe')
    actual = other if wrong_title else title
    scenes = [SimpleNamespace(id='a', title='First chapter'), SimpleNamespace(id='b', title='Second chapter')]
    chapters = [dict(id=scene.id, title=scene.title, sample_rate=24000,
                     start_frame=i*24000, end_frame=(i+1)*24000) for i, scene in enumerate(scenes)]
    plan = SimpleNamespace(title=title, scenes=scenes)
    result = {'output': str(tmp_path/'master.mp3'), 'frames': 48000}
    (tmp_path/'timeline.json').write_text(json.dumps({'chapters': chapters}), encoding='utf-8')

    def metadata(rate, unit):
        lines = [';FFMETADATA1', 'title=' + actual]
        for i, scene in enumerate(scenes):
            lines.extend(['[CHAPTER]', f'TIMEBASE=1/{rate}', f'START={i*unit}',
                          f'END={(i+1)*unit}', 'title=' + scene.title])
        return ('\n'.join(lines) + '\n').encode('utf-8')

    (tmp_path/'chapters.ffmeta').write_bytes(metadata(24000, 24000))
    monkeypatch.setattr(shared_probe.subprocess, 'run',
                        lambda *a, **k: SimpleNamespace(stdout=metadata(1000, 1000)))
    # Keep exercising the original default for OmniVoice.
    kwargs = {} if title == 'Local OmniVoice acceptance' else {'expected_title': title}
    if wrong_title:
        with pytest.raises(ValueError, match='FFmetadata'):
            shared_probe.verify_chapter_metadata(result, plan, **kwargs)
        with pytest.raises(ValueError, match='MP3 programme title'):
            shared_probe.verify_embedded_chapters(result, 'ffmpeg', **kwargs)
    else:
        shared_probe.verify_chapter_metadata(result, plan, **kwargs)
        shared_probe.verify_embedded_chapters(result, 'ffmpeg', **kwargs)


def test_wrong_programme_plan_title_is_not_accepted(shared_probe, tmp_path):
    import json

    (tmp_path/'timeline.json').write_text(json.dumps({'chapters': [{}, {}]}), encoding='utf-8')
    (tmp_path/'chapters.ffmeta').write_text('', encoding='utf-8')
    plan = SimpleNamespace(title='Unreviewed title', scenes=[None, None])
    with pytest.raises(ValueError, match='Unexpected probe programme title'):
        shared_probe.verify_chapter_metadata({'output': str(tmp_path/'master.mp3')}, plan,
                                             expected_title='OpenVoice bilingual probe')


def test_shared_scene_verifier_passes_explicit_title(shared_probe, monkeypatch):
    seen = []
    for name in ('verify_requested_timeline', 'verify_dry_stem', 'verify_listening_copy'):
        monkeypatch.setattr(shared_probe, name, lambda *a, **k: None)
    monkeypatch.setattr(shared_probe, 'verify_render', lambda *a, **k: ['event'])
    monkeypatch.setattr(shared_probe, 'verify_chapter_metadata',
                        lambda *a, **k: seen.append(k['expected_title']))
    monkeypatch.setattr(shared_probe, 'verify_embedded_chapters',
                        lambda *a, **k: seen.append(k['expected_title']))
    plan = SimpleNamespace(render_schema_version=3, master_effects=[], master_mix=1)
    assert shared_probe.verify_scene_render({}, [], plan, 'ffmpeg', None,
                                           expected_title=probe.PROGRAMME_TITLE) == ['event']
    assert seen == [probe.PROGRAMME_TITLE, probe.PROGRAMME_TITLE]


@pytest.mark.parametrize('fault', [
    None, 'interrupted', 'early', 'wrong-voice', 'wrong-language', 'wrong-text',
    'extra-synthesis', 'returned', 'completion', 'missing-journal', 'wrong-journal',
    'wrong-chapter', 'wrong-exception',
])
def test_shared_first_chapter_checkpoint(shared_probe, tmp_path, monkeypatch, fault):
    """Physical journal/completion files; the callback models the real renderer contract."""
    import json
    import sys
    from types import ModuleType, SimpleNamespace

    class RenderCancelled(RuntimeError):
        pass

    jobs = ModuleType('carr_library.audio.jobs')
    jobs.RenderCancelled = RenderCancelled
    monkeypatch.setitem(sys.modules, 'carr_library.audio.jobs', jobs)
    project = tmp_path / 'project'
    project.mkdir()
    folder = project / 'renders' / 'probe'
    folder.mkdir(parents=True)
    expected = ('local-profile:voice', 'en', 'English first line')
    registry = SimpleNamespace(calls=[])

    def render(*, cancelled, on_status):
        assert not cancelled()
        if fault == 'early':
            raise RenderCancelled('early')
        row = {'wrong-voice': ('other', expected[1], expected[2]),
               'wrong-language': (expected[0], 'uk', expected[2]),
               'wrong-text': (expected[0], expected[1], 'other')}.get(fault, expected)
        registry.calls.append(row)
        if fault == 'extra-synthesis':
            registry.calls.append(expected)
        on_status('Chapter 2 is complete and saved.' if fault == 'wrong-chapter'
                  else 'Chapter 1 is complete and saved.')
        assert cancelled() == (fault != 'wrong-chapter')
        if fault != 'missing-journal':
            (project / 'render-journal.json').write_text(json.dumps({
                'state': 'failed' if fault == 'wrong-journal' else 'cancelled'}), encoding='utf-8')
        if fault == 'completion':
            (folder / 'complete.json').write_text('{}', encoding='utf-8')
        if fault == 'returned':
            return {}
        if fault == 'wrong-exception':
            raise OSError('render failure')
        if fault == 'interrupted':
            raise InterruptedError('cancelled')
        raise RenderCancelled('cancelled')

    if fault in (None, 'interrupted'):
        shared_probe.cancel_after_first_chapter(render, registry, project, expected)
    else:
        failure = FileNotFoundError if fault == 'missing-journal' else OSError if fault == 'wrong-exception' else ValueError
        with pytest.raises(failure):
            shared_probe.cancel_after_first_chapter(render, registry, project, expected)


@pytest.mark.parametrize('fault', ['none', 'missing_lease', 'stale_lease', 'worker_failure'])
def test_shared_observer_forwards_admitted_lease(shared_probe, tmp_path, fault):
    seen = []

    class Lease:
        def checkpoint(self):
            seen.append('checkpoint')
            if fault == 'stale_lease':
                raise InterruptedError('stale lease')

    lease = Lease()
    output = tmp_path / 'out.wav'

    class Registry:
        def synthesize(self, *args, **kwargs):
            pytest.fail('Unbrokered fallback must not execute')

        def synthesize_admitted(self, text, destination, *, resource_lease, voice, language, **settings):
            assert resource_lease is lease and destination == output
            assert (text, voice, language, settings) == ('Hello', 'voice', 'en', {'volume': 0.5})
            seen.append('admitted')
            if fault == 'worker_failure':
                raise RuntimeError('worker failure')
            return 'receipt'

    observer = shared_probe.CountingRegistry(Registry())
    def run():
        return observer.synthesize_admitted('Hello', output,
            resource_lease=None if fault == 'missing_lease' else lease,
            voice='voice', language='en', volume=0.5)

    if fault == 'none':
        assert run() == 'receipt'
        assert observer.calls == [('voice', 'en', 'Hello')]
        assert seen == ['checkpoint', 'admitted']
    else:
        error = {'missing_lease': ValueError, 'stale_lease': InterruptedError,
                 'worker_failure': RuntimeError}[fault]
        with pytest.raises(error):
            run()
        assert observer.calls == []
        assert seen == {'missing_lease': [], 'stale_lease': ['checkpoint'],
                        'worker_failure': ['checkpoint', 'admitted']}[fault]
