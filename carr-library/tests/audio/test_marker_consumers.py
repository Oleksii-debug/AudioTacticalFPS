"""Actual current render/cache, measured publication and portable marker consumers.

The PCM is synthetic. Real FFmpeg, files, draft history, current backup owners
and independent restores are required; this is not a physical listening test.
"""
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
import json
import math
from pathlib import Path
import struct
from types import SimpleNamespace
import wave

import pytest

from carr_library.application import LibraryApp
from carr_library.audio.backup import backup_project, restore_project
from carr_library.audio.clips import ClipEditor
from carr_library.audio.effect_editing import RoleEffectEditor
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.markers import MarkerEditor
from carr_library.audio.models import Effect, ProductionPlan, digest
from carr_library.audio.production import parse_script, render_project
from carr_library.audio.publishing import PublicationService, _segments
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.operations import ResourceBroker
from carr_library.operations.admission import production_request
from carr_library.ui.audio_studio import StudioController


@pytest.fixture(scope='module')
def ffmpeg():
    binary = resolve_ffmpeg()
    assert binary is not None and binary.is_file(), 'This strict suite requires actual CARR_FFMPEG or installed FFmpeg.'
    return binary


def tone(path, *, frames=1600, frequency=400):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 8000, frames, 'NONE', 'not compressed'))
        stream.writeframes(b''.join(struct.pack('<h', round(
            6000 * math.sin(index * 2 * math.pi * frequency / 8000))) for index in range(frames)))


class SyntheticVoice:
    def __init__(self):
        self.calls = []

    def cache_identity(self, voice, **kwargs):
        return {'fixture': 'current-marker-pcm-v1', 'voice': voice}

    def synthesize(self, text, output, **kwargs):
        self.calls.append(text)
        tone(output, frequency=600)
        return output


def source(version):
    header = '[output sample_rate=8000 stems=true]\n[effect Narrator gain gain_db=-2]\n'
    if version == 3:
        header += '[master mix=.5]\n[master-effect gain gain_db=-3]\n'
    body = '# First\nNarrator: First exact.\n'
    if version >= 2:
        body += '[clip retained.wav id=c1 start=.1 trim_start=.05 duration=.1 track=ambience]\n[duration .3]\n'
    return header + body + '# Second\nNarrator: Second exact.'


def assets(root):
    (root / 'assets').mkdir(parents=True, exist_ok=True)
    tone(root / 'assets' / 'retained.wav', frames=3200, frequency=300)


def cache_proof(root):
    return {str(path.relative_to(root)): (sha256(path.read_bytes()).hexdigest(),
            path.stat().st_size, path.stat().st_mtime_ns)
            for path in (root / 'cache').rglob('*') if path.is_file()}


def add(script, *, version_voice='fixture:marker'):
    editor = MarkerEditor(script, voice=version_voice)
    return editor.apply({'action': 'add', 'scene_id': editor.plan.scenes[0].id,
                         'position': 86400.125, 'label': 'Перевірити ďalej'})


def timeline(result):
    return json.loads((Path(result['output']).parent / 'timeline.json').read_text(encoding='utf-8'))


def forbid_uncached_work(monkeypatch, voice):
    from carr_library.audio import clip_audio, ffmpeg as audio, mastering
    def forbidden(*args, **kwargs):
        pytest.fail('A metadata-only marker edit must reuse this actual verified audio node.')
    monkeypatch.setattr(voice, 'synthesize', forbidden)
    monkeypatch.setattr(audio, 'process_voice', forbidden)
    monkeypatch.setattr(clip_audio, 'process_clip', forbidden)
    monkeypatch.setattr(mastering, 'process_master', forbidden)


def test_rendered_chapters_expose_only_playable_marker_frames(ffmpeg, tmp_path):
    plan = parse_script(
        '[marker id=inside scene=scene-000002 position=.05 label=Inside]\n'
        '[marker id=end scene=scene-000002 position=.2 label=End]\n'
        '[output sample_rate=8000]\n# First\n[duration .1]\n# Second\n[duration .2]')
    voice = SyntheticVoice()
    result = render_project(plan, tmp_path / 'project', engine=voice, ffmpeg=ffmpeg)
    assert result['playback_markers'] == [{'frame': 1200, 'label': 'Inside'}]
    assert [row['id'] for row in timeline(result)['markers']] == ['inside', 'end']
    assert voice.calls == []


@pytest.mark.parametrize('version', [1, 2, 3])
def test_real_pcm_and_all_node_caches_are_exact_across_marker_only_revisions(ffmpeg, tmp_path, monkeypatch, version):
    root = tmp_path / 'production'
    assets(root)
    original = parse_script(source(version), voice='fixture:marker')
    voice = SyntheticVoice()
    before = render_project(original, root, engine=voice, ffmpeg=ffmpeg)
    original_pcm = Path(before['output']).read_bytes()
    original_subtitles = Path(before['subtitles']).read_bytes()
    original_timeline = timeline(before)
    proof = cache_proof(root)
    assert proof and len(voice.calls) == 2
    assert original.schema_version == version and original.markers == ()
    forbid_uncached_work(monkeypatch, voice)
    added = add(original.original_script)
    current = parse_script(added['script'], voice='fixture:marker')
    marker = current.markers[0]
    edited = MarkerEditor(added['script'], voice='fixture:marker').apply(
        {'action': 'edit', 'marker_id': marker.id, 'position': 172800.25, 'label': 'Reviewed marker'})
    results = []
    for text in (added['script'], edited['script']):
        plan = parse_script(text, voice='fixture:marker')
        result = render_project(plan, root, engine=voice, ffmpeg=ffmpeg)
        results.append(result)
        assert result['run_key'] != before['run_key']
        assert result['plan_sha256'] == digest(plan.to_dict()) != before['plan_sha256']
        assert result['source_sha256'] == plan.source_sha256 != before['source_sha256']
        assert Path(result['output']).read_bytes() == original_pcm
        assert Path(result['subtitles']).read_bytes() == original_subtitles
        assert result['frames'] == before['frames'] == wav_info(result['output']).frames
        assert result['chapters'] == before['chapters']
        assert cache_proof(root) == proof
        measured = timeline(result)
        assert measured['schema_version'] == 4 and measured['audio_schema_version'] == version
        assert measured['markers'] == [asdict(plan.markers[0])]
        assert measured['chapters'] == original_timeline['chapters']
        assert measured['scenes'] == original_timeline['scenes']
        assert measured['lines'] == original_timeline['lines']
        assert _segments(plan, measured)[1:] == _segments(original, original_timeline)[1:]
        saved = json.loads((root / ('plan-' + result['run_key'] + '.json')).read_text(encoding='utf-8'))
        assert ProductionPlan.from_dict(saved) == plan
        assert not list(root.glob('.work-*'))
    assert results[0]['run_key'] != results[1]['run_key']
    assert current.markers[0] == marker and len(voice.calls) == 2
    if version == 3:
        private = tmp_path / 'publication-library'
        private.mkdir()
        service = PublicationService(root, private_root=private, ffmpeg=ffmpeg,
                                     max_bytes=256 * 1024**2)
        published = service.export_epub(results[-1]['run_key'], tmp_path / 'marked.epub')
        assert service.verify(published['id'])['status'] == 'complete'
        assert cache_proof(root) == proof


@pytest.fixture(scope='module')
def measured_marker(ffmpeg, tmp_path_factory):
    root = tmp_path_factory.mktemp('actual-marker-timeline')
    assets(root)
    plan = parse_script(add(source(2))['script'], voice='fixture:marker')
    result = render_project(plan, root, engine=SyntheticVoice(), ffmpeg=ffmpeg)
    return plan, timeline(result)


@pytest.mark.parametrize('fault', [
    'missing-markers', 'extra-marker', 'different-id', 'different-scene',
    'different-position', 'different-label', 'extra-field', 'audio-version',
    'boolean-version', 'changed-clip',
])
def test_measured_publication_refuses_unbound_marker_or_audio_metadata(measured_marker, fault):
    plan, original = measured_marker
    value = deepcopy(original)
    if fault == 'missing-markers':
        del value['markers']
    elif fault == 'extra-marker':
        value['markers'].append(deepcopy(value['markers'][0]))
    elif fault == 'different-id':
        value['markers'][0]['id'] = 'different'
    elif fault == 'different-scene':
        value['markers'][0]['scene_id'] = plan.scenes[1].id
    elif fault == 'different-position':
        value['markers'][0]['position'] += 1 / plan.sample_rate
    elif fault == 'different-label':
        value['markers'][0]['label'] = 'Different'
    elif fault == 'extra-field':
        value['markers'][0]['authority'] = 'unreviewed'
    elif fault == 'audio-version':
        value['audio_schema_version'] = 1
    elif fault == 'boolean-version':
        value['audio_schema_version'] = True
    else:
        value['scenes'][0]['clips'][0]['source_start'] += 1
    with pytest.raises(ValueError):
        _segments(plan, value)
    assert _segments(plan, original)[2] == original['chapters'][-1]['end_frame'] / plan.sample_rate
    assert value != original and plan.markers[0].label == 'Перевірити ďalej'


@pytest.mark.parametrize('error_type', [InterruptedError, TimeoutError])
def test_measured_marker_verification_retains_the_original_control_exception(measured_marker, error_type):
    plan, measured = measured_marker
    original = error_type('Original control at the actual marker metadata boundary')
    calls = []
    def stop():
        calls.append(1)
        raise original
    with pytest.raises(error_type) as caught:
        _segments(plan, measured, stop)
    assert caught.value is original and calls == [1]
    assert _segments(plan, measured)[1]


@pytest.mark.parametrize('version', [1, 2, 3])
@pytest.mark.parametrize('target', ['role', 'master'])
def test_current_effect_editor_keeps_markers_and_the_explicit_audio_schema(version, target):
    marked = add(source(version))['script']
    editor = RoleEffectEditor(marked, voice='fixture:marker')
    before = editor.plan
    assert editor.script() == marked
    if target == 'role':
        editor.add('Narrator', Effect('highpass', (('frequency', 120),)))
    else:
        editor.set_master_mix(.75)
        editor.add(None, Effect('gain', (('gain_db', -4),)))
    after = parse_script(editor.script(), voice='fixture:marker')
    assert after.schema_version == 4
    assert after.audio_schema_version == (3 if target == 'master' else version)
    assert after.markers == before.markers and after.scenes == before.scenes
    assert after.roles == before.roles if target == 'master' else after.roles != before.roles
    assert ProductionPlan.from_dict(json.loads(json.dumps(after.to_dict()))) == after
    assert marked == before.original_script


@pytest.mark.parametrize('version', [1, 2, 3])
def test_resource_admission_uses_the_unchanged_audio_schema_and_ignores_marker_distance(tmp_path, version):
    before = parse_script(source(version), voice='fixture:marker')
    after = parse_script(add(before.original_script)['script'], voice='fixture:marker')
    limits = SimpleNamespace(memory_bytes=512 * 1024**2, cpu_slots=1, gpu_devices=())
    kwargs = {'sound_seconds': {'retained.wav': .4}}
    expected = production_request(before, tmp_path, limits, **kwargs)
    actual = production_request(after, tmp_path, limits, **kwargs)
    assert actual == expected
    assert after.markers[0].position > 86400 and expected.disk_bytes < 128 * 1024**2
    assert actual.disk_path == tmp_path


def controller_marker(value, request):
    editor = value.marker_editor(value.marker_snapshot())
    pending = value.prepare_marker_edit(editor, request)
    assert value.accept_marker_edit(pending)
    return pending


@pytest.mark.parametrize('route', ['complete-library', 'studio-snapshot'])
@pytest.mark.parametrize('recovery', [False, True])
def test_both_actual_backup_owners_preserve_marker_history_and_reuse_restored_pcm(
        ffmpeg, tmp_path, monkeypatch, route, recovery):
    app = LibraryApp(tmp_path / 'library')
    voice = SyntheticVoice()
    studio = StudioController(private_root=app.root, registry=voice, ffmpeg=ffmpeg)
    studio.new(source(2), title='Current marker backup', input_kind='script')
    studio.configure(voice='fixture:marker')
    path = studio.save_in_library()
    assets(studio.output_dir)
    first = studio.render()
    pcm = Path(first['output']).read_bytes()
    controller_marker(studio, {'action': 'add', 'scene_id': 'scene-000001',
                              'position': 1000.125, 'label': 'Saved marker'})
    studio.save()
    saved_plan = studio.plan()
    saved_draft = studio.draft.to_dict()
    second = studio.render()
    assert Path(second['output']).read_bytes() == pcm and len(voice.calls) == 2
    saved_bytes = path.read_bytes()
    original_output = studio.output_dir
    original_cache = cache_proof(original_output)
    recovery_path = None
    if recovery:
        marker = studio.plan().markers[0]
        controller_marker(studio, {'action': 'edit', 'marker_id': marker.id,
                                  'position': 2000.25, 'label': 'Recovered marker'})
        recovery_path = studio.save_recovery()
    expected_plan, expected_draft = studio.plan(), studio.draft.to_dict()
    recovery_bytes = recovery_path.read_bytes() if recovery_path else None
    if route == 'complete-library':
        snapshot = tmp_path / 'library-snapshot'
        checksum = create_backup(app, snapshot)
        assert isinstance(verify_backup(snapshot, checksum), dict)
        assert path.read_bytes() == saved_bytes
        root = restore_backup(snapshot, tmp_path / 'restored-library', checksum)
        new_app = LibraryApp(root)
        new_path = root / path.relative_to(app.root)
        reopened = StudioController(private_root=new_app.root, registry=voice, ffmpeg=ffmpeg)
        reopened.open(new_path)
        assert new_path.read_bytes() == saved_bytes
        assert reopened.output_dir.is_relative_to(root)
    else:
        snapshot = tmp_path / 'studio.snapshot'
        saved = backup_project(path, snapshot, project_dir=original_output)
        assert saved['files'] > 0
        restored = restore_project(snapshot, tmp_path / 'restored-studio')
        new_app = LibraryApp(tmp_path / 'separate-library')
        new_path = Path(restored['project_file'])
        reopened = StudioController(private_root=new_app.root, registry=voice, ffmpeg=ffmpeg)
        reopened.open(new_path)
        assert reopened.output_dir == Path(restored['project_dir'])
        assert restored['recovery_relocated'] is recovery
        rewritten = json.loads(new_path.read_text(encoding='utf-8'))
        original = json.loads(saved_bytes)
        assert {key: value for key, value in rewritten.items() if key != 'output_dir'} == {
            key: value for key, value in original.items() if key != 'output_dir'}
    assert reopened.draft.to_dict() == saved_draft and reopened.plan() == saved_plan
    assert reopened.output_dir != original_output and reopened.output_dir.exists()
    if recovery:
        reopened.recover()
    assert reopened.draft.to_dict() == expected_draft and reopened.plan() == expected_plan
    assert reopened.plan().schema_version == 4
    assert len(reopened.draft.edits) == (2 if recovery else 1)
    forbid_uncached_work(monkeypatch, voice)
    result = reopened.render()
    assert Path(result['output']).is_relative_to(reopened.output_dir)
    assert Path(result['output']).read_bytes() == pcm and result['frames'] == first['frames']
    assert timeline(result)['markers'] == [asdict(expected_plan.markers[0])]
    assert len(voice.calls) == 2
    assert path.read_bytes() == saved_bytes and cache_proof(original_output) == original_cache
    if recovery_path:
        assert recovery_path.read_bytes() == recovery_bytes
    assert studio.plan() == expected_plan and studio.draft.to_dict() == expected_draft
    assert not list(reopened.output_dir.glob('.work-*'))


def test_marker_edit_still_reads_current_retained_clip_bytes_before_reusing_cache(ffmpeg, tmp_path, monkeypatch):
    from carr_library.audio import clip_audio
    root = tmp_path / 'production'
    assets(root)
    voice = SyntheticVoice()
    original = parse_script(source(2), voice='fixture:marker')
    first = render_project(original, root, engine=voice, ffmpeg=ffmpeg)
    selected = root / 'assets' / 'retained.wav'
    old = selected.read_bytes()
    tone(selected, frames=3200, frequency=900)
    assert selected.read_bytes() != old
    observed = []
    real = clip_audio.process_clip
    def process(*args, **kwargs):
        observed.append(Path(args[0]).read_bytes())
        return real(*args, **kwargs)
    monkeypatch.setattr(clip_audio, 'process_clip', process)
    current = parse_script(add(original.original_script)['script'], voice='fixture:marker')
    result = render_project(current, root, engine=voice, ffmpeg=ffmpeg)
    assert observed == [selected.read_bytes()] and len(voice.calls) == 2
    assert result['run_key'] != first['run_key']
    assert result['frames'] == first['frames']
    assert Path(result['output']).read_bytes() != Path(first['output']).read_bytes()
    assert timeline(result)['markers'] == [asdict(current.markers[0])]


@pytest.mark.parametrize('version', [2, 3])
def test_actual_admitted_clip_preview_erases_markers_and_reuses_exact_pcm(ffmpeg, tmp_path, monkeypatch, version):
    root = tmp_path / 'preview'
    assets(root)
    script = source(version)
    marked_script = add(script)['script']
    original = ClipEditor(script, root, voice='fixture:marker')
    marked = ClipEditor(marked_script, root, voice='fixture:marker')
    assert original.plan.schema_version == version
    assert marked.plan.schema_version == 4 and marked.plan.render_schema_version == version
    assert marked.plan.markers[0].position == 86400.125
    retained = root / 'assets' / 'retained.wav'
    source_bytes, source_stat = retained.read_bytes(), retained.stat()
    broker = ResourceBroker(tmp_path / 'resources')
    before = original.preview('c1', ffmpeg=ffmpeg, broker=broker,
                              operation_id='marker-preview:before')
    with wave.open(str(before), 'rb') as stream:
        assert stream.getframerate() == 8000 and stream.getnframes() == 800
    pcm = before.read_bytes()
    proof = cache_proof(root)
    assert proof and broker.snapshot()['leases'] == []
    from carr_library.audio import clips
    def forbidden(*args, **kwargs):
        pytest.fail('The marked clip preview must reuse the actual verified PCM cache.')
    monkeypatch.setattr(clips, 'process_clip', forbidden)
    after = marked.preview('c1', ffmpeg=ffmpeg, broker=broker,
                           operation_id='marker-preview:after')
    assert after == before and after.read_bytes() == pcm
    assert cache_proof(root) == proof and broker.snapshot()['leases'] == []
    assert original.original == script and marked.original == marked_script
    assert retained.read_bytes() == source_bytes
    now = retained.stat()
    assert (now.st_dev, now.st_ino, now.st_size, now.st_mtime_ns) == (
        source_stat.st_dev, source_stat.st_ino, source_stat.st_size, source_stat.st_mtime_ns)
    assert not list(root.glob('.clip-preview-*'))
