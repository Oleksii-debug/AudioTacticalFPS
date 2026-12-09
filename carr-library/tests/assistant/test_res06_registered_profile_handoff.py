"""Synthetic registered-profile transport test. Never reads a private voice or model."""
import importlib
import math
from pathlib import Path
import shutil
import struct
import wave

import pytest

from carr_library.application import LibraryApp
from carr_library.audio.engines import Voice, VoiceRegistry

VOICE = 'local-' + 'a' * 32 + ':voice'


class FixtureEngine:
    id = VOICE.split(':')[0]
    max_segment_chars = 400

    def __init__(self):
        self.calls = []

    def voices(self, *, cancelled=lambda: False):
        return (Voice(VOICE, 'Synthetic fixture', ('uk', 'en'), self.id, controls=('volume',)),)

    def cache_identity(self, voice, *, cancelled=lambda: False):
        assert voice == VOICE and not cancelled()
        # Mirror the real OmniVoice identity schema: no generic 'voice' key.
        return {'engine': 'omnivoice', 'revision': 'synthetic-only',
                'manifest_sha256': 'a' * 64, 'local_profile_id': 'a' * 32,
                'adapter': 'kx47-omnivoice-4'}

    def synthesize(self, text, output, *, voice, language, rate=0, pitch=0, volume=1,
                   cancelled=lambda: False):
        assert voice == VOICE and language in ('uk', 'en')
        assert not cancelled() and rate == pitch == 0 and volume == 1
        self.calls.append((voice, language, text))
        frequency = 331 if language == 'uk' else 487
        with wave.open(str(output), 'wb') as audio:
            audio.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            audio.writeframes(b''.join(struct.pack('<h', int(1800 * math.sin(2 * math.pi * frequency * i / 24000)))
                                       for i in range(12000)))
        return output


@pytest.fixture
def probe(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / 'scripts'))
    return importlib.import_module('res06_omnivoice_handoff')


@pytest.mark.parametrize('original', ['Рядок\nLine\n', 'Рядок\r\nLine', 'text\\n',
                                      'emoji 😀\n', 'without newline', 'a\n\n', '\ufefftext\n'])
def test_exact_fixture_source_identity(probe, original, tmp_path):
    import hashlib

    source = tmp_path / 'source.txt'
    expected = hashlib.sha256(original.encode('utf-8')).hexdigest()
    assert probe.write_fixture_source(source, original) == expected
    assert source.read_bytes() == original.encode('utf-8')


@pytest.mark.parametrize('kind', ['file', 'directory'])
def test_fixture_source_refuses_existing_path(probe, kind, tmp_path):
    source = tmp_path / 'source.txt'
    if kind == 'file':
        source.write_bytes(b'original')
    else:
        source.mkdir()
    with pytest.raises(OSError):
        probe.write_fixture_source(source, 'replacement\n')
    assert source.read_bytes() == b'original' if kind == 'file' else source.is_dir()


def test_fixture_source_checks_selected_bytes_not_written_hash(probe, tmp_path, monkeypatch):
    source = tmp_path / 'source.txt'
    monkeypatch.setattr(probe, 'sha', lambda path: '0' * 64)
    with pytest.raises(ValueError, match='Fixture source bytes differ'):
        probe.write_fixture_source(source, 'selected\n')


def test_previous_platform_text_write_can_change_selected_bytes(tmp_path):
    import hashlib

    # Explicit newline translation reproduces Windows text-mode semantics on POSIX.
    source = tmp_path / 'source.txt'
    original = 'Рядок\nLine\n'
    source.write_text(original, encoding='utf-8', newline='\r\n')
    assert source.read_bytes() != original.encode('utf-8')
    assert hashlib.sha256(source.read_bytes()).hexdigest() != hashlib.sha256(original.encode('utf-8')).hexdigest()


@pytest.mark.parametrize('languages', [('uk', 'en'), ('en', 'uk')])
def test_one_profile_both_languages_real_ffmpeg(tmp_path, probe, languages):
    binary = shutil.which('ffmpeg')
    assert binary, 'This required qualification needs FFmpeg.'
    app = LibraryApp(tmp_path / 'library')
    output = tmp_path / 'acceptance'
    output.mkdir()
    engine = FixtureEngine()
    registry = VoiceRegistry([engine])
    handoff = probe.prepare_handoff(app, registry, Path(binary), VOICE, languages, output)
    assert engine.calls == []
    assert handoff[5].read_bytes() == probe.script_for(VOICE, languages).encode('utf-8')
    receipt = probe.render_checked(handoff, VOICE, languages)
    assert all(receipt[key] == 'PASS' for key in ('handoff', 'cancelled_render',
        'manual_render', 'direct_render', 'profile_identity_parity', 'source_identity_parity',
        'journal_receipt_parity'))
    expected = [(VOICE, languages[0], probe.CASES[languages[0]][0]),
                (VOICE, languages[1], probe.CASES[languages[1]][1])]
    assert engine.calls == expected * 2
    plan = handoff[0].plan()
    wrong = 'Narrator' if plan.render_schema_version >= 3 else 'Narrator (pre-master)'
    with pytest.raises(ValueError, match='Incorrect Narrator stem identity'):
        probe.verify_render(handoff[0].result, [item[2] for item in expected], stem_label=wrong)


@pytest.mark.parametrize('voice,languages', [('fake:voice', ('uk', 'en')),
    (VOICE, ('uk', 'uk')), (VOICE, ('uk', 'xx'))])
def test_invalid_profile_or_language_rejected_before_output(tmp_path, probe, voice, languages):
    app = LibraryApp(tmp_path / 'library')
    output = tmp_path / 'acceptance'
    output.mkdir()
    with pytest.raises(ValueError):
        probe.prepare_handoff(app, VoiceRegistry([FixtureEngine()]), None, voice, languages, output)
    assert not list(output.iterdir())


@pytest.mark.parametrize('variant', ['exact', 'changed-text', 'wrong-voice',
    'wrong-language', 'extra-step', 'render', 'malformed', 'clarification'])
@pytest.mark.parametrize('bind_selected_script', [False, True])
def test_local_profile_proposal_one_call_and_no_unexpected_submit(tmp_path, probe, monkeypatch, variant,
                                                              bind_selected_script):
    """Use the real gateway/ledger/validator with a synthetic HTTP response."""
    import json
    from carr_library.assistant import AssistantService
    from carr_library.providers import DirectTransport, ProfileStore, ProviderProfile

    app = LibraryApp(tmp_path / 'library')
    output = tmp_path / 'acceptance'
    output.mkdir()
    engine = FixtureEngine()
    registry = VoiceRegistry([engine])
    profile = ProviderProfile('fixture', 'Synthetic local model', 'openai-compatible',
                              'http://127.0.0.1:8080/v1', 'fixture-model', ('llm',), local=True)
    ProfileStore(app.root / 'api-connections.json').save(profile)
    languages = ('uk', 'en')
    original = probe.script_for(VOICE, languages)
    args = ({'selected_source': 'script'} if bind_selected_script else
            {'text': original, 'input_kind': 'script', 'title': 'Local profile handoff'})
    steps = [{'tool': 'audio.plan', 'arguments': args}]
    if variant == 'changed-text':
        args['text'] = original.replace(probe.CASES['en'][0], 'Altered.')
    elif variant == 'wrong-voice':
        args['voice_ids'] = ['fake:voice']
        args['language'] = 'uk'
    elif variant == 'wrong-language':
        args['language'] = 'en'
    elif variant == 'extra-step':
        steps.append({'tool': 'voice.list', 'arguments': {}})
    elif variant == 'render':
        steps[0]['tool'] = 'audio.produce'
    elif variant == 'clarification':
        steps = []
    wire = json.dumps({'schema': 'carr-assistant-plan/1', 'summary': 'Fixture', 'steps': steps})
    if variant == 'malformed':
        wire = wire[:-1]
    response = json.dumps({'model': 'fixture-model', 'choices': [{'index': 0,
        'finish_reason': 'stop', 'message': {'role': 'assistant', 'content': wire}}]}).encode()
    calls = []

    def post(self, selected, route, raw, headers, **options):
        assert selected == profile and route == '/chat/completions' and not headers
        body = json.loads(raw)
        assert body['model'] == profile.model and body['response_format'] == {'type': 'json_object'}
        assert body['stream'] is False
        if bind_selected_script:
            from hashlib import sha256
            serialized = json.dumps(body, ensure_ascii=False)
            assert VOICE not in serialized
            assert sha256(original.encode('utf-8')).hexdigest() in serialized
        calls.append(body)
        return response

    monkeypatch.setattr(DirectTransport, 'post', post)
    receipt = {}
    if variant == 'exact':
        handoff = probe.prepare_handoff(app, registry, None, VOICE, languages, output,
                                       local_model_profile=profile.id, proposal_receipt=receipt,
                                       bind_selected_script=bind_selected_script)
        assert handoff[0].script == probe.script_for(VOICE, languages, edited=True)
        assert receipt['model_planning'] == 'ENDPOINT_PASS'
        assert receipt['model_proposal_kind'] == ('SELECTED_SOURCE_BINDING' if bind_selected_script else 'EXACT_MODEL_COPY')
        assert receipt['model_script_copy'] == ('NOT_RUN' if bind_selected_script else 'PASS')
        assert receipt['creative_planning'] == 'NOT_RUN'
        assert handoff[5].read_bytes() == original.encode('utf-8')
        assert receipt['model_runtime_identity'] == receipt['model_generation_parameters'] == 'NOT_VERIFIED'
        assert receipt['model_call_count'] == 1 and receipt['model_estimate_micros'] == 0
        assert receipt['selected_model'] == profile.model
        assert len(AssistantService(app).store.identities()) == 1
    else:
        with pytest.raises((ValueError, PermissionError)):
            probe.prepare_handoff(app, registry, None, VOICE, languages, output,
                                  local_model_profile=profile.id, proposal_receipt=receipt,
                                  bind_selected_script=bind_selected_script)
        assert AssistantService(app).store.identities() == ()
        assert not receipt
    assert len(calls) == 1 and engine.calls == []
    assert not list((output / 'studio').iterdir()) and not list((output / 'agent').iterdir())


def test_missing_local_model_profile_rejected_without_transport(tmp_path, probe, monkeypatch):
    from carr_library.assistant import AssistantService
    from carr_library.providers import DirectTransport

    app = LibraryApp(tmp_path / 'library')
    output = tmp_path / 'acceptance'
    output.mkdir()
    monkeypatch.setattr(DirectTransport, 'post', lambda *a, **k: pytest.fail('Unexpected model request'))
    with pytest.raises(ValueError, match='credential-free local LLM profile'):
        probe.prepare_handoff(app, VoiceRegistry([FixtureEngine()]), None, VOICE,
                              ('uk', 'en'), output, local_model_profile='missing')
    assert AssistantService(app).store.identities() == ()


@pytest.mark.parametrize('languages', [('uk', 'en'), ('en', 'uk')])
@pytest.mark.parametrize('edited', [False, True])
def test_exact_typed_fixture_plan(probe, languages, edited):
    from dataclasses import replace
    from carr_library.audio.production import parse_script

    plan = replace(parse_script(probe.script_for(VOICE, languages, edited=edited)),
                   disk_budget_bytes=probe.BUDGET)
    assert probe.validate_fixture_plan(plan, VOICE, languages,
                                       expected_title='Audio project', edited=edited) is plan


@pytest.mark.parametrize('field,value', [
    ('original_script', 'Changed source'), ('output_format', 'wav'),
    ('sample_rate', 48000), ('export_stems', False), ('master_mix', 0.5),
    ('voice', 'other:voice'), ('role_language', 'en'), ('rate', 1),
    ('volume', 0.5), ('scene_title', 'Other chapter'), ('minimum_duration', 1),
    ('text', 'Changed dialogue'), ('line_language', 'uk'),
    ('title', 'Changed reviewed title'), ('disk_budget_bytes', 1024 ** 2),
    ('disk_budget_bytes', 1024 ** 3), ('first_line_language', 'uk'),
])
def test_mutated_typed_fixture_rejected_before_render(probe, field, value):
    from dataclasses import replace
    from carr_library.audio.production import parse_script

    languages = ('uk', 'en')
    plan = replace(parse_script(probe.script_for(VOICE, languages)),
                   disk_budget_bytes=probe.BUDGET)
    if field in ('voice', 'role_language', 'rate', 'volume'):
        role = replace(plan.roles[0], **{('language' if field == 'role_language' else field): value})
        plan = replace(plan, roles=(role,))
    elif field in ('scene_title', 'minimum_duration'):
        scene = replace(plan.scenes[1], **{('title' if field == 'scene_title' else field): value})
        plan = replace(plan, scenes=(plan.scenes[0], scene))
    elif field in ('text', 'line_language'):
        scene = plan.scenes[1]
        line = replace(scene.events[0], **{('language' if field == 'line_language' else field): value})
        plan = replace(plan, scenes=(plan.scenes[0], replace(scene, events=(line,))))
    elif field == 'first_line_language':
        scene = plan.scenes[0]
        line = replace(scene.events[0], language=value)
        plan = replace(plan, scenes=(replace(scene, events=(line,)), plan.scenes[1]))
    else:
        plan = replace(plan, **{field: value})
    with pytest.raises(ValueError, match='Typed plan changed'):
        probe.validate_fixture_plan(plan, VOICE, languages, expected_title='Audio project')


def test_cancelled_studio_artifact_rejected_before_second_render(tmp_path, probe, monkeypatch):
    app = LibraryApp(tmp_path / 'library')
    output = tmp_path / 'acceptance'
    output.mkdir()
    engine = FixtureEngine()
    handoff = probe.prepare_handoff(app, VoiceRegistry([engine]), None, VOICE,
                                    ('uk', 'en'), output)
    studio = handoff[0]
    calls = []

    def cancelled_render(**kwargs):
        calls.append(kwargs)
        assert kwargs['cancelled']()
        (studio.output_dir / 'unexpected.wav').write_bytes(b'unexpected')
        raise InterruptedError('Injected cancellation publication')

    monkeypatch.setattr(studio, 'render', cancelled_render)
    with pytest.raises(ValueError, match='Cancellation published output'):
        probe.render_checked(handoff, VOICE, ('uk', 'en'))
    assert len(calls) == 1 and not engine.calls


@pytest.mark.parametrize('variant', ['exact', 'outside', 'format', 'output_name', 'run_key',
    'input_kind', 'source', 'plan', 'duration', 'missing', 'duplicate', 'checksum'])
def test_direct_journal_receipt_bound_to_renderer_and_reviewed_plan(tmp_path, probe, variant):
    """The isolated oracle rejects altered receipt metadata before audio inspection."""
    import json
    from dataclasses import replace
    from types import SimpleNamespace
    from carr_library.audio.models import digest
    from carr_library.audio.production import parse_script

    plan = replace(parse_script(probe.script_for(VOICE, ('uk', 'en'), edited=True)),
                   disk_budget_bytes=probe.BUDGET)
    scope = SimpleNamespace(output_root=tmp_path / 'approved')
    scope.output_root.mkdir()
    folder = (tmp_path if variant == 'outside' else scope.output_root) / 'render'
    folder.mkdir()
    master = folder / ('wrong.mp3' if variant == 'format' else 'master.mp3')
    master.write_bytes(b'fixture')
    files = [{'name': master.name, 'size': 7, 'sha256': probe.sha(master)},
             {'name': 'timeline.json', 'size': 2, 'sha256': 'a' * 64}]
    marker = {'status': 'complete', 'output_name': master.name, 'run_key': 'b' * 64,
              'input_kind': plan.input_kind, 'source_sha256': plan.source_sha256,
              'plan_sha256': digest(plan.to_dict()), 'duration_seconds': 1.0, 'files': files}
    actual = {'output': str(master), 'run_key': marker['run_key'], 'input_kind': plan.input_kind,
              'source_sha256': plan.source_sha256, 'duration_seconds': 1.0,
              'artifacts': [{'path': str(folder / row['name']), 'size': row['size'],
                             'sha256': row['sha256']} for row in files]}
    if variant == 'output_name':
        marker['output_name'] = 'another.mp3'
    elif variant == 'run_key':
        actual['run_key'] = 'c' * 64
    elif variant == 'input_kind':
        actual['input_kind'] = 'narration'
    elif variant == 'source':
        marker['source_sha256'] = 'd' * 64
    elif variant == 'plan':
        marker['plan_sha256'] = 'e' * 64
    elif variant == 'duration':
        actual['duration_seconds'] = 2.0
    elif variant == 'missing':
        actual['artifacts'].pop()
    elif variant == 'duplicate':
        actual['artifacts'].append(actual['artifacts'][0].copy())
    elif variant == 'checksum':
        actual['artifacts'][1]['sha256'] = 'f' * 64
    (folder / 'complete.json').write_text(json.dumps(marker), encoding='utf-8')
    if variant == 'exact':
        assert probe.verify_direct_receipt(actual, scope, plan) == {**marker, 'output': str(master)}
    else:
        with pytest.raises(ValueError, match='Direct output|Direct job'):
            probe.verify_direct_receipt(actual, scope, plan)


@pytest.mark.parametrize('variant', [
    'exact', 'integer-duration', 'directory-output', 'zero-duration', 'negative-duration',
    'bool-duration', 'marker-bool-duration', 'string-duration', 'infinite-duration',
    'nan-duration', 'huge-duration', 'empty-inventory', 'mapping-inventory',
    'tuple-artifacts', 'bool-size', 'marker-bool-size', 'zero-size', 'negative-size',
    'fractional-size', 'float-size',
])
def test_direct_journal_receipt_requires_strict_numeric_types_and_regular_output(tmp_path, probe, variant):
    """Match the direct Piper oracle without changing the MP3 renderer contract."""
    import json
    from dataclasses import replace
    from types import SimpleNamespace
    from carr_library.audio.models import digest
    from carr_library.audio.production import parse_script

    plan = replace(parse_script(probe.script_for(VOICE, ('uk', 'en'), edited=True)),
                   disk_budget_bytes=probe.BUDGET)
    scope = SimpleNamespace(output_root=tmp_path / 'approved')
    folder = scope.output_root / 'run'
    folder.mkdir(parents=True)
    master = folder / 'master.mp3'
    master.write_bytes(b'x')
    identity = probe.sha(master)
    marker = {'status': 'complete', 'output_name': master.name, 'run_key': 'fixture',
              'source_sha256': plan.source_sha256, 'input_kind': plan.input_kind,
              'plan_sha256': digest(plan.to_dict()), 'duration_seconds': 1.0,
              'files': [{'name': master.name, 'size': 1, 'sha256': identity}]}
    actual = {'output': str(master), 'run_key': 'fixture', 'source_sha256': plan.source_sha256,
              'input_kind': plan.input_kind, 'duration_seconds': 1.0,
              'artifacts': [{'path': str(master), 'size': 1, 'sha256': identity}]}
    if variant == 'integer-duration':
        actual['duration_seconds'] = marker['duration_seconds'] = 1
    elif variant == 'directory-output':
        master.unlink()
        master.mkdir()
    elif variant in ('zero-duration', 'negative-duration', 'string-duration',
                     'infinite-duration', 'nan-duration', 'huge-duration'):
        value = {'zero-duration': 0, 'negative-duration': -1, 'string-duration': '1.0',
                 'infinite-duration': float('inf'), 'nan-duration': float('nan'),
                 'huge-duration': 10**400}[variant]
        actual['duration_seconds'] = marker['duration_seconds'] = value
    elif variant == 'bool-duration':
        actual['duration_seconds'] = True
    elif variant == 'marker-bool-duration':
        marker['duration_seconds'] = True
    elif variant == 'empty-inventory':
        actual['artifacts'] = marker['files'] = []
    elif variant == 'mapping-inventory':
        actual['artifacts'] = marker['files'] = {}
    elif variant == 'tuple-artifacts':
        actual['artifacts'] = tuple(actual['artifacts'])
    elif variant == 'bool-size':
        actual['artifacts'][0]['size'] = True
    elif variant == 'marker-bool-size':
        marker['files'][0]['size'] = True
    elif variant in ('zero-size', 'negative-size', 'fractional-size', 'float-size'):
        value = {'zero-size': 0, 'negative-size': -1,
                 'fractional-size': 0.5, 'float-size': 1.0}[variant]
        marker['files'][0]['size'] = actual['artifacts'][0]['size'] = value
    (folder / 'complete.json').write_text(json.dumps(marker), encoding='utf-8')
    if variant in ('exact', 'integer-duration'):
        assert probe.verify_direct_receipt(actual, scope, plan) == {**marker, 'output': str(master)}
    else:
        with pytest.raises(ValueError, match='Direct output|Direct job|Invalid direct'):
            probe.verify_direct_receipt(actual, scope, plan)


@pytest.mark.parametrize('which', ['library', 'ffmpeg', 'output-parent'])
def test_handoff_rejects_reparse_alias_before_resolution(tmp_path, probe, monkeypatch, which):
    from types import SimpleNamespace
    root = tmp_path.resolve()
    private, binary, target, repo = (root / name for name in
                                     ('library', 'ffmpeg.exe', 'output-parent', 'checkout'))
    private.mkdir()
    target.mkdir()
    repo.mkdir()
    binary.write_bytes(b'fixture')
    alias = {'library': private, 'ffmpeg': binary, 'output-parent': target}[which]
    original = Path.lstat

    def flagged(path, *args, **kwargs):
        info = original(path, *args, **kwargs)
        if path == alias:
            return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400)
        return info

    monkeypatch.setattr(Path, 'lstat', flagged)
    with pytest.raises(ValueError, match='Reparse points'):
        probe.admit_handoff_paths(private, binary, target / 'result', repo)
    assert not (target / 'result').exists()


@pytest.mark.parametrize('variant', ['valid', 'existing', 'inside-library', 'ancestor-library',
                                    'inside-checkout', 'library-in-checkout', 'ffmpeg-directory',
                                    'missing-binary', 'missing-parent', 'ambiguous-component'])
def test_handoff_admits_only_isolated_local_destination(tmp_path, probe, variant):
    root = tmp_path.resolve()
    private, binary, repo = root / 'library', root / 'ffmpeg.exe', root / 'checkout'
    private.mkdir()
    repo.mkdir()
    binary.write_bytes(b'fixture')
    output = root / 'result'
    if variant == 'existing':
        output.mkdir()
    elif variant == 'inside-library':
        output = private / 'result'
    elif variant == 'ancestor-library':
        output = root
    elif variant == 'inside-checkout':
        output = repo / 'result'
    elif variant == 'library-in-checkout':
        private = repo / 'library'
        private.mkdir()
    elif variant == 'ffmpeg-directory':
        binary = repo
    elif variant == 'missing-binary':
        binary = root / 'missing.exe'
    elif variant == 'missing-parent':
        output = root / 'missing-parent' / 'result'
    elif variant == 'ambiguous-component':
        output = root / 'NUL'
    before = sorted(str(path.relative_to(root)) for path in root.rglob('*'))
    if variant == 'valid':
        assert probe.admit_handoff_paths(private, binary, output, repo) == (private, binary, output)
    else:
        with pytest.raises((ValueError, FileNotFoundError)):
            probe.admit_handoff_paths(private, binary, output, repo)
    assert sorted(str(path.relative_to(root)) for path in root.rglob('*')) == before


@pytest.mark.parametrize('variant', ['exact', 'missing', 'wrong-profile', 'wrong-manifest',
    'wrong-adapter', 'extra-role', 'voice-only', 'empty', 'wrong-type'])
def test_profile_identity_matches_registry_contract(probe, variant):
    expected = FixtureEngine().cache_identity(VOICE)
    result = {'engines': {'Narrator': dict(expected)}}
    if variant == 'missing':
        result.pop('engines')
    elif variant == 'wrong-profile':
        result['engines']['Narrator']['local_profile_id'] = 'b' * 32
    elif variant == 'wrong-manifest':
        result['engines']['Narrator']['manifest_sha256'] = 'b' * 64
    elif variant == 'wrong-adapter':
        result['engines']['Narrator']['adapter'] = 'unreviewed'
    elif variant == 'extra-role':
        result['engines']['Other'] = dict(expected)
    elif variant == 'voice-only':
        result['engines']['Narrator'] = {'voice': VOICE}
    elif variant == 'empty':
        expected = {}
        result = {'engines': {'Narrator': {}}}
    elif variant == 'wrong-type':
        result['engines'] = []
    if variant == 'exact':
        probe.verify_profile_identity(result, expected)
    else:
        with pytest.raises(ValueError, match='profile'):
            probe.verify_profile_identity(result, expected)


@pytest.mark.parametrize('variant', ['garden', 'orchid', 'unknown-voice', 'unknown-clip', 'malformed'])
def test_creative_model_to_staged_studio_with_two_selected_voices(tmp_path, probe, monkeypatch, variant):
    """Real gateway, typed handoff, staged assets and FFmpeg; deterministic synthetic speech."""
    import json
    from carr_library.assistant import AssistantService
    from carr_library.providers import DirectTransport, ProfileStore, ProviderProfile
    from res06_creative_handoff import ASSET, run_creative
    from res06_staged_render import file_hash, run_staged_render

    class EnglishFixture(FixtureEngine):
        id = 'local-' + 'b' * 32
        selected = id + ':voice'

        def voices(self, *, cancelled=lambda: False):
            return (Voice(self.selected, 'English synthetic fixture', ('en',), self.id,
                          controls=('volume',)),)

        def cache_identity(self, voice, *, cancelled=lambda: False):
            assert voice == self.selected
            return {**super().cache_identity(VOICE, cancelled=cancelled),
                    'local_profile_id': 'b' * 32, 'manifest_sha256': 'b' * 64}

        def synthesize(self, text, output, *, voice, language, **kwargs):
            assert voice == self.selected and language == 'en'
            result = super().synthesize(text, output, voice=VOICE, language=language, **kwargs)
            self.calls[-1] = (voice, language, text)
            return result

    binary = shutil.which('ffmpeg')
    assert binary, 'This required qualification needs actual FFmpeg.'
    app = LibraryApp(tmp_path / 'library')
    uk, en = FixtureEngine(), EnglishFixture()
    registry = VoiceRegistry([uk, en])
    profile = ProviderProfile('creative-fixture', 'Synthetic local model', 'openai-compatible',
                              'http://127.0.0.1:8080/v1', 'fixture-model', ('llm',), local=True)
    ProfileStore(app.root / 'api-connections.json').save(profile)
    first, second = ('Чому́ сад зачинено?', 'The keeper left a key.') if variant == 'garden' else (
        'Де́ сховано рідкісну орхіде́ю?', 'Behind the glass door.')
    script = (f'[output format=wav sample_rate=24000 stems=true]\n'
              f'[role Guide voice="{VOICE}" language=uk pan=left]\n'
              f'[role Guest voice="{en.selected}" language=en pan=right]\n'
              '[music mood=calm tempo=90 gain=0.1 seed=7]\n'
              f'[delivery profile=question]\nGuide: {first}\n'
              f'[pause 0.25]\n[delivery profile=statement]\nGuest: {second}\n'
              f'[clip "{ASSET}" start=0 duration=0.2 gain_db=-18 track=ambience]')
    if variant == 'unknown-voice':
        script = script.replace(en.selected, 'invented:voice')
    elif variant == 'unknown-clip':
        script = script.replace(ASSET, 'unselected.wav')
    wire = json.dumps({'schema': 'carr-assistant-plan/1', 'summary': 'Synthetic creative draft',
                       'steps': [{'tool': 'audio.plan',
                                  'arguments': {'text': script, 'input_kind': 'script'}}]})
    if variant == 'malformed':
        wire = wire[:-1]
    response = json.dumps({'model': profile.model, 'choices': [{'index': 0, 'finish_reason': 'stop',
        'message': {'role': 'assistant', 'content': wire}}]}).encode()
    calls, checkpoints = [], {}

    def post(self, selected, route, payload, headers, **options):
        assert selected == profile and route == '/chat/completions' and not headers
        assert not uk.calls and not en.calls
        calls.append(payload)
        return response

    def checkpoint(name, data):
        assert name not in checkpoints
        checkpoints[name] = data
        if name != 'REAL_STAGED_STUDIO_RENDER_PASS':
            assert not uk.calls and not en.calls

    monkeypatch.setattr(DirectTransport, 'post', post)
    root = tmp_path / 'creative'
    if variant not in ('garden', 'orchid'):
        with pytest.raises(ValueError):
            run_creative(app, registry, Path(binary), VOICE, en.selected, root, profile.id, checkpoint)
        assert not uk.calls and not en.calls
        assert not AssistantService(app).store.identities() and not list((root / 'agent').iterdir())
        assert not (root / 'edited-project.json').exists()
    else:
        run_creative(app, registry, Path(binary), VOICE, en.selected, root, profile.id, checkpoint)
        assert set(checkpoints) == {'CREATIVE_MODEL_REVIEWED', 'CREATIVE_TYPED_FIXTURE_PASS',
                                    'UNSTAGED_CLIP_REFUSED', 'CREATIVE_EDITABLE_REOPEN_PASS'}
        original = root / 'edited-project.json'
        before = file_hash(original)
        assert not uk.calls and not en.calls and not list((root / 'agent').iterdir())
        result = run_staged_render(app, registry, Path(binary), VOICE, en.selected,
                                   root, tmp_path / 'staged', checkpoint)
        assert uk.calls == [(VOICE, 'uk', first)]
        assert en.calls == [(en.selected, 'en', 'The greenhouse has one more secret.')]
        assert result['status'] == 'complete' and len(result['stem_names']) == 4
        assert checkpoints['STAGED_CLIP_REOPEN_PASS']['cancelled_before_render'] == 'PASS'
        assert checkpoints['REAL_STAGED_STUDIO_RENDER_PASS']['manual_render'] == 'PASS'
        assert file_hash(original) == before and not list((root / 'agent').iterdir())
    assert len(calls) == 1
