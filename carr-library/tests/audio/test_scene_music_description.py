"""Saved scene descriptions use the existing local music route.

Actual FFmpeg PCM, checkpoint, project and publication paths are exercised.
Only neural profile capabilities and neural chunk synthesis are controlled;
these tests make no model-inference or musical-quality claim.
"""
from dataclasses import replace
from hashlib import sha256
import json
import math
from pathlib import Path
import shlex
import struct
from types import SimpleNamespace
import wave

import pytest

from carr_library.assistant.models import Scope
from carr_library.assistant import llm
from carr_library.assistant.production import LocalProduction
from carr_library.assistant.service import AssistantService
from carr_library.audio import music, production
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.model_manifest import LocalModelManifest
from carr_library.audio.models import MusicCue, ProductionPlan, digest
from carr_library.audio.production import parse_script, render_project
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.ui.audio_studio import StudioController
from carr_library.ui.studio_labels import SCRIPT_HELP, studio_text


REF = 'profiles/' + 'a' * 32 + '.json'
DESCRIPTION = 'Тихе піаніно, кроки до світанку; без вокалу. "Light" 🎵'


def script_for(engine, first=DESCRIPTION, second='A quiet string answer.'):
    def cue(description):
        return (f'[music engine={engine} model_manifest={REF} '
                f'description={shlex.quote(description)} gain=0.1 seed=19]')
    return ('[output sample_rate=8000 stems=true disk_budget_mb=64]\n'
            '# Arrival\n' + cue(first) + '\nNarrator: The first unchanged line.\n'
            '# Departure\n' + cue(second) + '\nNarrator: The second unchanged line.')


@pytest.mark.parametrize('engine', ['ace-step', 'musicgen'])
def test_description_round_trip_preserves_exact_source_and_studio_reopen(tmp_path, engine):
    script = script_for(engine).replace('\n', '\r\n')
    plan = parse_script(script)
    assert plan.original_script == script
    assert plan.schema_version == 4 and plan.render_schema_version == 1
    assert plan.scenes[0].music.description == DESCRIPTION
    restored = ProductionPlan.from_dict(json.loads(json.dumps(plan.to_dict(), ensure_ascii=False)))
    assert restored == plan
    controller = StudioController.from_production_plan(tmp_path / 'private', restored)
    assert DESCRIPTION in controller.preview()
    saved = controller.save(tmp_path / 'scene.json')
    saved_bytes = saved.read_bytes()
    reopened = StudioController(private_root=tmp_path / 'private').open(saved)
    assert reopened.plan() == plan and reopened.script == script
    assert saved.read_bytes() == saved_bytes


@pytest.mark.parametrize('script,expected', [
    ('[music mood=calm]\n[pause .5]',
     'c37ac418ecae12fc13c19ae09c67aee19452705f43305672e5193332eb7c34dc'),
    ('[music genre=classical meter=3/4 key=D mode=minor]\n[pause .5]',
     '275bfef3a677d55d6ecda8bd875343c063492e209b7afbd15608023a6c20c24f'),
])
def test_absent_description_keeps_prechange_plan_identity(script, expected):
    plan = parse_script(script)
    assert digest(plan.to_dict()) == expected
    assert 'description' not in plan.to_dict()['scenes'][0]['music']
    assert ProductionPlan.from_dict(plan.to_dict()) == plan


@pytest.mark.parametrize('engine', ['procedural', 'fluidsynth'])
def test_description_cannot_silently_disappear_on_non_neural_engines(engine):
    options = {'model_manifest': REF} if engine == 'fluidsynth' else {}
    with pytest.raises(ValueError, match='neural'):
        MusicCue(engine=engine, description='A requested harp melody.', **options)
    script = f'[music engine={engine} description="A requested harp melody."'
    if options:
        script += f' model_manifest={REF}'
    with pytest.raises(ValueError, match='Script line 1:.*neural'):
        parse_script(script + ']\n[pause .1]')


@pytest.mark.parametrize('bad', [None, True, 5, [], 'x' * 8001, 'bad\x00text', '\ud800'])
def test_description_rejects_invalid_typed_data_before_render(bad):
    with pytest.raises(ValueError):
        MusicCue(engine='ace-step', model_manifest=REF, description=bad)


@pytest.mark.parametrize('ending', ['\n', '\r\n', '\r', '\x85', '\u2028', '\u2029'])
def test_typed_and_saved_description_reject_script_line_boundaries(ending):
    description = 'First phrase' + ending + 'second phrase'
    with pytest.raises(ValueError, match='one script line'):
        MusicCue(engine='ace-step', model_manifest=REF, description=description)
    value = parse_script(script_for('ace-step')).to_dict()
    value['scenes'][0]['music']['description'] = description
    with pytest.raises(ValueError, match='one script line'):
        ProductionPlan.from_dict(value)


@pytest.mark.parametrize('version', [1, 2, 3])
def test_description_requires_versioned_music_contract(version):
    old = parse_script(f'[music engine=ace-step model_manifest={REF}]\n[pause .1]')
    if version != 1:
        old = replace(old, schema_version=version)
    value = old.to_dict()
    value['scenes'][0]['music']['description'] = DESCRIPTION
    with pytest.raises(ValueError, match='music cue'):
        ProductionPlan.from_dict(value)
    with pytest.raises(ValueError, match='version four'):
        replace(old, scenes=(replace(old.scenes[0], music=MusicCue(
            engine='ace-step', model_manifest=REF, description=DESCRIPTION)),))


@pytest.mark.parametrize('engine', ['ace-step', 'musicgen'])
def test_reviewed_description_remains_editable_without_render_or_voice_discovery(tmp_path, engine):
    root, output = tmp_path / 'private', tmp_path / 'output'
    root.mkdir()
    output.mkdir()
    script = script_for(engine)

    def forbidden(*args, **kwargs):
        pytest.fail('A description review must not render or enumerate unselected voices.')

    producer = LocalProduction(root, registry=SimpleNamespace(voices=forbidden), renderer=forbidden)
    service = AssistantService(SimpleNamespace(root=root), production=producer)
    scope = Scope(output_root=output, max_bytes=64 * 1024**2)
    arguments = {'text': script, 'input_kind': 'script'}
    raw = json.dumps({'schema': 'carr-assistant-plan/1', 'summary': 'Review the requested music.',
                      'steps': [{'tool': 'audio.plan', 'arguments': arguments}]}, ensure_ascii=False)
    reviewed = service.review(llm.parse_local_proposal(raw, scope))
    plan, defaults = producer.editable_plan(reviewed.steps[0].arguments, max_bytes=scope.max_bytes)
    assert plan.scenes[0].music.description == DESCRIPTION
    controller = StudioController.from_production_plan(root, plan, studio_defaults=defaults)
    assert controller.plan() == plan and controller.script == script
    assert service.store.identities() == () and not list(output.iterdir())


def test_both_help_languages_explain_neural_description_and_preserve_local_choice():
    for language in ('en', 'uk'):
        value = studio_text(language, SCRIPT_HELP)
        assert 'description=' in value and 'model_manifest=' in value
        assert 'ACE-Step' in value and 'MusicGen' in value
    assert 'description=' in llm.SYSTEM


@pytest.fixture
def ffmpeg():
    binary = resolve_ffmpeg()
    assert binary and Path(binary).is_file(), 'This gate requires actual local FFmpeg.'
    return binary


def write_tone(path, *, frames, rate, frequency):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(b''.join(struct.pack('<h', int(1800 * math.sin(i * 2 * math.pi * frequency / rate)))
                                    for i in range(frames)))


class SpeechFixture:
    def __init__(self):
        self.calls = []

    def cache_identity(self, voice):
        return {'fixture': 'scene-description-speech', 'voice': voice}

    def synthesize(self, text, output, **kwargs):
        self.calls.append(text)
        write_tone(output, frames=2400, rate=8000, frequency=350)
        return output


def synthetic_neural_profile(tmp_path, monkeypatch, engine, calls):
    """Keep real manifest byte checks and all music rendering/cache code."""
    folder = tmp_path / 'model'
    folder.mkdir()
    files = {}
    for name in ('state_dict.bin', 'compression_state_dict.bin'):
        data = ('Synthetic protocol fixture: ' + name).encode()
        (folder / name).write_bytes(data)
        files[name] = sha256(data).hexdigest()
    manifest_path = folder / 'manifest.json'
    manifest_path.write_text(json.dumps({
        'schema_version': 1, 'engine': engine, 'model_id': 'synthetic-description-contract',
        'revision': 'a' * 40, 'license': 'CC-BY-NC-4.0' if engine == 'musicgen' else 'synthetic-fixture',
        'files': files, 'license_accepted': True, 'trusted_weights': True,
        'personal_noncommercial': True,
        'settings': {'chunk_seconds': 10, 'output_rights_notice': 'Synthetic fixture; no real inference.'},
    }), encoding='utf-8')
    manifest = LocalModelManifest.load(manifest_path, engine=engine)
    monkeypatch.setattr(music, '_music_profile', lambda *args, **kwargs: None)

    def chunk(path, **kwargs):
        description = kwargs.get('description', '')
        calls.append(description)
        write_tone(path, frames=kwargs['frame_count'], rate=kwargs['sample_rate'],
                   frequency=220 + sum(description.encode('utf-8')) % 150)

    method = '_render_acestep_chunk' if engine == 'ace-step' else '_render_musicgen_chunk'
    monkeypatch.setattr(music, method, chunk)

    def resolve(reference, requested_engine, *, cancelled):
        assert reference == REF and requested_engine == engine and not cancelled()
        return manifest

    return resolve


@pytest.mark.parametrize('engine', ['ace-step', 'musicgen'])
def test_production_reuses_other_scene_and_speech_after_description_edit(tmp_path, monkeypatch, ffmpeg, engine):
    calls = []
    resolve = synthetic_neural_profile(tmp_path, monkeypatch, engine, calls)
    speech = SpeechFixture()
    project = tmp_path / 'production'
    original_script = script_for(engine)
    first_plan = parse_script(original_script)
    options = dict(engine=speech, ffmpeg=ffmpeg, music_manifest_resolver=resolve)
    first = render_project(first_plan, project, **options)
    folder = Path(first['output']).parent
    retained = {row['name']: (folder / row['name']).read_bytes() for row in first['files']}
    assert calls == [DESCRIPTION, 'A quiet string answer.']
    assert len(speech.calls) == 2
    assert json.loads(retained['music-000001.music.json'])['description'] == DESCRIPTION
    assert first['frames'] == 4800 and wav_info(first['output']).frames == 4800
    reopened = ProductionPlan.from_dict(json.loads(json.dumps(first_plan.to_dict())))
    assert render_project(reopened, project, **options)['output'] == first['output']
    assert len(calls) == 2 and len(speech.calls) == 2

    replacement = 'A sparse flute response, no vocals.'
    changed = parse_script(original_script.replace(shlex.quote(DESCRIPTION), shlex.quote(replacement)))
    second = render_project(changed, project, **options)
    second_folder = Path(second['output']).parent
    assert calls == [DESCRIPTION, 'A quiet string answer.', replacement]
    assert len(speech.calls) == 2
    assert second['output'] != first['output'] and second['frames'] == first['frames']
    assert json.loads((second_folder / 'music-000001.music.json').read_text(encoding='utf-8'))['description'] == replacement
    for name in ('music-000002.music.json', 'chapter-000002.wav'):
        assert (second_folder / name).read_bytes() == retained[name]
    assert {name: (folder / name).read_bytes() for name in retained} == retained
    assert first_plan.original_script == original_script


@pytest.mark.parametrize('engine', ['ace-step', 'musicgen'])
def test_cancelled_scene_retains_description_bound_checkpoint_for_resume(tmp_path, monkeypatch, ffmpeg, engine):
    calls = []
    resolve = synthetic_neural_profile(tmp_path, monkeypatch, engine, calls)
    speech = SpeechFixture()
    plan = parse_script(script_for(engine))
    project = tmp_path / 'production'
    stopped = False

    def status(message):
        nonlocal stopped
        if message.startswith('Music chunk 1 of '):
            stopped = True

    options = dict(engine=speech, ffmpeg=ffmpeg, music_manifest_resolver=resolve)
    with pytest.raises((InterruptedError, RenderCancelled)):
        render_project(plan, project, cancelled=lambda: stopped, on_status=status, **options)
    state_path, = (project / 'music-jobs').glob('*/cue.music-work/state.json')
    state = json.loads(state_path.read_text(encoding='utf-8'))
    assert state['settings']['description'] == DESCRIPTION and len(state['chunks']) == 1
    accepted = state_path.parent / 'part-00000000.wav'
    before = accepted.read_bytes()
    assert calls == [DESCRIPTION]
    result = render_project(ProductionPlan.from_dict(plan.to_dict()), project, **options)
    assert result['status'] == 'complete' and calls == [DESCRIPTION, 'A quiet string answer.']
    assert accepted.read_bytes() == before and len(speech.calls) == 2


@pytest.mark.parametrize('tamper', ['wrong', 'missing'])
def test_retained_cue_receipt_must_match_requested_description(tmp_path, monkeypatch, ffmpeg, tamper):
    calls = []
    resolve = synthetic_neural_profile(tmp_path, monkeypatch, 'ace-step', calls)
    plan = parse_script(script_for('ace-step'))
    project = tmp_path / 'production'
    speech = SpeechFixture()
    options = dict(engine=speech, ffmpeg=ffmpeg, music_manifest_resolver=resolve)
    publish = production.publish_new

    def pause_before_cache(source, target, **kwargs):
        if Path(source).name == 'cue.wav':
            raise TimeoutError('Retain completed cue before the outer cache is sealed.')
        return publish(source, target, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(production, 'publish_new', pause_before_cache)
        with pytest.raises(TimeoutError, match='Retain completed cue'):
            render_project(plan, project, **options)
    recipe, = (project / 'music-jobs').glob('*/cue.music.json')
    value = json.loads(recipe.read_text(encoding='utf-8'))
    assert value['description'] == DESCRIPTION
    if tamper == 'wrong':
        value['description'] = 'A different, unrequested score.'
    else:
        del value['description']
    recipe.write_text(json.dumps(value), encoding='utf-8')
    result = render_project(plan, project, **options)
    final_recipe = Path(result['output']).with_name('music-000001.music.json')
    assert json.loads(final_recipe.read_text(encoding='utf-8'))['description'] == DESCRIPTION
    assert calls == [DESCRIPTION, 'A quiet string answer.']  # accepted first chunk reused
    assert list(recipe.parent.glob('cue.music.json.invalid-*'))
