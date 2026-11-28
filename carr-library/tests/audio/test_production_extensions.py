"""Opt-in production extensions use the canonical PCM/cache/process owners."""
from array import array
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
import wave

import pytest

from carr_library.audio import ffmpeg as audio
from carr_library.audio.effect_editing import RoleEffectEditor
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.models import Effect, MusicCue, MusicDirection, ProductionPlan, Role
from carr_library.audio.production import parse_script, render_project
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.operations import ResourceLimits
from carr_library.operations.admission import production_request


@pytest.fixture
def ffmpeg():
    value = resolve_ffmpeg()
    assert value and Path(value).is_file(), 'The receiving gate must supply its reviewed FFmpeg runtime.'
    return value


def pcm(path):
    info = audio.wav_info(path)
    with Path(path).open('rb') as stream:
        stream.seek(info.data_offset)
        result = array('h', stream.read(info.data_size))
    if sys.byteorder != 'little':
        result.byteswap()
    return info, result


def write_stereo(path, frames=1600):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((2, 2, 8000, frames, 'NONE', 'not compressed'))
        stream.writeframes(struct.pack('<hh', 4000, 2000) * frames)


class ActualPcmVoice:
    def __init__(self):
        self.calls = []
    def cache_identity(self, voice):
        return {'fixture': 'actual-constant-pcm', 'voice': voice}
    def synthesize(self, text, output, **kwargs):
        self.calls.append(text)
        value = 3000 + sum(map(ord, text)) % 1000
        with wave.open(str(output), 'wb') as stream:
            stream.setparams((1, 2, 8000, 1600, 'NONE', 'not compressed'))
            stream.writeframes(struct.pack('<h', value) * 1600)
        return output


@pytest.mark.parametrize('source,version', [
    ('Original.', 1),
    ('[duration 1]\nOriginal.', 2),
    ('[master mix=.5]\n[master-effect gain gain_db=-3]\nOriginal.', 3),
])
def test_old_schema_defaults_omit_every_new_field_and_roundtrip_exactly(source, version):
    plan = parse_script(source)
    assert plan.schema_version == version
    wire = plan.to_dict()
    assert 'master_enabled' not in wire
    assert all('route' not in role and 'stem_channels' not in role for role in wire['roles'])
    assert all('effects' not in scene and 'mix' not in scene for scene in wire['scenes'])
    assert ProductionPlan.from_dict(json.loads(json.dumps(wire))) == plan
    assert RoleEffectEditor(source).script() == source


def test_combined_version_four_roundtrip_preserves_master_and_exact_source():
    source = ('[output sample_rate=8000]\n[master mix=.75]\n[master-effect gain gain_db=-2]\n'
              '[role Alice route=left stem_channels=1]\n# Exact chapter\n[scene mix=.5]\n'
              '[scene-effect equalizer frequency=500 gain_db=-2 q=1]\n'
              '[music genre=classical instrumentation=strings key=D mode=minor meter=3/4 intensity=.4 fade_in=.02 fade_out=.03]\n'
              'Alice: Original Unicode — 😀.\n')
    plan = parse_script(source)
    assert plan.schema_version == 4 and plan.master_enabled is True
    assert plan.master_effects == (Effect('gain', (('gain_db', -2.0),)),)
    assert plan.scenes[0].effects[0].kind == 'equalizer'
    assert plan.scenes[0].music.direction == MusicDirection('classical', 'strings', 'D', 'minor', '3/4', .4, .02, .03)
    assert ProductionPlan.from_dict(json.loads(json.dumps(plan.to_dict()))) == plan
    assert plan.original_script == source
    assert RoleEffectEditor(source).script() == source


@pytest.mark.parametrize('directive', [
    '[role Narrator route=centre]', '[role Narrator route=left pan=left]',
    '[role Narrator stem_channels=0]', '[role Narrator stem_channels=true]',
    '[scene mix=nan]', '[scene-effect tempo factor=1.2]', '[scene-effect pitch semitones=2]',
    '[music genre=unknown]', '[music key=H]', '[music meter=7/8]',
    '[music intensity=inf]', '[music fade_out=-1]',
])
def test_invalid_extensions_are_refused_by_the_same_typed_parser(directive):
    with pytest.raises(ValueError):
        parse_script(directive + '\nNarrator: Exact source.')


@pytest.mark.parametrize('where', ['role', 'scene', 'music', 'master'])
def test_legacy_saved_version_cannot_hide_extended_fields(where):
    plan = parse_script('[music mood=calm]\nOriginal.').to_dict()
    value = json.loads(json.dumps(plan))
    if where == 'role':
        value['roles'][0]['route'] = 'stereo'
    elif where == 'scene':
        value['scenes'][0]['effects'] = []
    elif where == 'music':
        from dataclasses import asdict
        value['scenes'][0]['music']['direction'] = asdict(MusicDirection())
    else:
        value['master_enabled'] = False
    with pytest.raises(ValueError):
        ProductionPlan.from_dict(value)


@pytest.mark.parametrize('route,channels,expected', [
    ('left', 2, (3000, 0)), ('right', 2, (0, 3000)), ('mono', 1, (3000,)),
    ('mono-left', 1, (4000,)), ('mono-right', 1, (2000,)),
])
def test_actual_channel_matrix_preserves_frames_and_never_leaks_to_the_other_channel(tmp_path, ffmpeg, route, channels, expected):
    source, target = tmp_path / 'source.wav', tmp_path / 'routed.wav'
    write_stereo(source)
    before = source.read_bytes()
    audio.route_channels(source, target, ffmpeg=ffmpeg, route=route)
    info, samples = pcm(target)
    assert (info.frames, info.rate, info.channels) == (1600, 8000, channels)
    assert tuple(samples[:channels]) == expected
    assert all(tuple(samples[index:index + channels]) == expected for index in range(0, len(samples), channels))
    assert source.read_bytes() == before
    with pytest.raises(FileExistsError):
        audio.route_channels(source, target, ffmpeg=ffmpeg, route=route)
    assert not list(tmp_path.glob('.route-*'))


def test_actual_route_cancellation_closes_the_selected_owned_family_before_stage_release(tmp_path, ffmpeg, monkeypatch):
    source, target = tmp_path / 'source.wav', tmp_path / 'cancelled.wav'
    write_stereo(source, frames=80000)
    before, children = source.read_bytes(), []
    original = audio.start_owned_process
    def observed(command, **options):
        child = original(command, **options)
        if str(source) in command:
            children.append(child)
        return child
    monkeypatch.setattr(audio, 'start_owned_process', observed)
    with pytest.raises(RenderCancelled):
        audio.route_channels(source, target, ffmpeg=ffmpeg, route='left', cancelled=lambda: bool(children))
    assert len(children) == 1 and children[0].poll() is not None
    assert source.read_bytes() == before and not target.exists()
    assert not list(tmp_path.glob('.route-*'))


def test_actual_scene_change_reuses_raw_speech_and_unaffected_chapter_and_stems(tmp_path, ffmpeg):
    source = ('[output sample_rate=8000]\n[role Alice voice=fixture:a]\n[role Bob voice=fixture:b]\n'
              '# One\nAlice: Alpha.\n# Two\nBob: Beta.')
    engine = ActualPcmVoice()
    first = render_project(parse_script(source), tmp_path, engine=engine, ffmpeg=ffmpeg)
    first_dir = Path(first['output']).parent
    old_master = Path(first['output']).read_bytes()
    old_chapters = [(first_dir / f'chapter-{index:06d}.wav').read_bytes() for index in (1, 2)]
    old_stems = {first['stem_labels'][Path(path).name]: Path(path).read_bytes() for path in first['stems']}
    editor = RoleEffectEditor(source)
    target = ('scene', editor.plan.scenes[0].id)
    editor.add(target, Effect('gain', (('gain_db', -6),)))
    editor.set_scene_mix(target[1], .5)
    updated = editor.script()
    changed = parse_script(updated)
    assert changed.schema_version == 4 and changed.master_enabled is False
    second = render_project(changed, tmp_path, engine=engine, ffmpeg=ffmpeg)
    second_dir = Path(second['output']).parent
    assert engine.calls == ['Alpha.', 'Beta.']
    assert (second_dir / 'chapter-000002.wav').read_bytes() == old_chapters[1]
    assert (second_dir / 'chapter-000001.wav').read_bytes() != old_chapters[0]
    assert audio.wav_info(second['output']).frames == audio.wav_info(first['output']).frames == 3200
    for path in second['stems']:
        label = second['stem_labels'][Path(path).name].removesuffix(' (pre-scene processing)')
        assert Path(path).read_bytes() == old_stems[label]
    assert 'master_processing' not in second
    assert second['scene_processing'][0]['tail_policy'] == 'trim at the accepted scene end'
    assert Path(first['output']).read_bytes() == old_master
    repeated = render_project(changed, tmp_path, engine=engine, ffmpeg=ffmpeg)
    assert repeated['output'] == second['output'] and engine.calls == ['Alpha.', 'Beta.']


def test_actual_explicit_role_route_and_mono_stem_reuse_speech_without_halving_twice(tmp_path, ffmpeg):
    source = '[output sample_rate=8000]\n[role Alice voice=fixture:a]\nAlice: Alpha.'
    engine = ActualPcmVoice()
    first = render_project(parse_script(source), tmp_path, engine=engine, ffmpeg=ffmpeg)
    original = Path(first['output']).read_bytes()
    editor = RoleEffectEditor(source)
    editor.set_route('Alice', 'left', 1)
    second = render_project(parse_script(editor.script()), tmp_path, engine=engine, ffmpeg=ffmpeg)
    assert engine.calls == ['Alpha.']
    info, master = pcm(second['output'])
    stem_info, stem = pcm(second['stems'][0])
    assert (info.frames, info.channels, stem_info.frames, stem_info.channels) == (1600, 2, 1600, 1)
    assert max(map(abs, master[1::2])) == 0 and max(map(abs, master[::2])) > 0
    assert max(abs(a - b) for a, b in zip(master[::2], stem)) <= 2
    assert second['role_routing'][1] == {'role': 'Alice', 'route': 'left', 'stem_channels': 1}
    assert Path(first['output']).read_bytes() == original


def test_declared_resource_plan_adds_only_selected_extension_working_copies(tmp_path):
    limits = ResourceLimits(cpu_slots=1, memory_bytes=64*1024**2)
    source = '[output sample_rate=8000 stems=false]\nNarrator: Four.'
    original = parse_script(source)
    base = production_request(original, tmp_path, limits)
    editor = RoleEffectEditor(source)
    editor.set_route('Narrator', 'left', 1)
    editor.add(('scene', editor.plan.scenes[0].id), Effect('gain', (('gain_db', -3),)))
    changed = parse_script(editor.script())
    request = production_request(changed, tmp_path, limits)
    estimated_pcm = len('Four.') * .5 * 8000 * 4
    assert request.disk_bytes - base.disk_bytes == estimated_pcm * 6
    assert request.cpu_slots == base.cpu_slots == 1
    assert request.memory_bytes == base.memory_bytes == 64*1024**2
    assert changed.master_enabled is False


@pytest.mark.parametrize('route,channels,version', [('stereo', 2, 1), ('left', 1, 4)])
def test_current_book_plan_keeps_literal_source_and_uses_v4_only_for_selected_routing(tmp_path, route, channels, version):
    from carr_library.application import LibraryApp
    from carr_library.audio.book_plan import BookPlan, SplitOptions, capture_plan
    app = LibraryApp(tmp_path / 'library')
    workspace = app.create_workspace('Literal books')
    source = '[music key=H]\nExact original 😀.'
    book = app.add_text(workspace, 'Original', source)
    plan = capture_plan(app, workspace, book['edition'], options=SplitOptions(),
                        role=Role('Narrator', voice='fixture:one', route=route, stem_channels=channels),
                        sample_rate=8000)
    restored = BookPlan.from_dict(plan.to_dict())
    assert restored.fingerprint == plan.fingerprint
    production = restored.project(1)
    assert production.schema_version == version
    assert production.input_kind == 'narration' and production.original_script == source
    assert production.roles[0].route == route and production.export_stems is False
    assert production.scenes[0].music is None
    if version == 1:
        assert 'route' not in plan.to_dict()['role'] and 'stem_channels' not in plan.to_dict()['role']
