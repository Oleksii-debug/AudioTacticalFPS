"""Current measured CUE/LRC, real render caches and passive archive closure."""
from copy import deepcopy
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import shutil
import zipfile

import pytest

from carr_library.audio import interchange, production
from carr_library.audio.backup import backup_project, restore_project
from carr_library.audio.models import Line, Pause
from carr_library.audio.production import parse_script, plan_narration
from carr_library.library_backup import create_backup, verify_backup, restore_backup
from tests.audio.interchange_fixture import completed_project, assert_unchanged


def authored_timeline(plan, *, line_frames=800):
    """Explicit finite measured-record fixture for the pure serializer only."""
    chapters, scenes, lines, position = [], [], [], 0
    for scene in plan.scenes:
        events, local = [], 0
        for event in scene.events:
            assert isinstance(event, (Line, Pause))
            frames = line_frames if isinstance(event, Line) else max(1, round(event.seconds * plan.sample_rate))
            events.append(dict(event_id=event.id, kind=type(event).__name__.lower(),
                start_frame=local, frames=frames, sha256=sha256(event.id.encode()).hexdigest()))
            if isinstance(event, Line):
                lines.append(dict(role=event.role, text=event.text, start_frame=position + local,
                    end_frame=position + local + frames, event_id=event.id,
                    literal_narration=event.literal, source_start=event.source_start,
                    source_end=event.source_end, timing='authored unit fixture'))
            local += frames
        chapters.append(dict(id=scene.id, title=scene.title, start_frame=position,
            end_frame=position + local, sample_rate=plan.sample_rate))
        measured = dict(scene_id=scene.id, events=events)
        if plan.schema_version >= 2:
            measured.update(clips=[], minimum_duration=scene.minimum_duration)
        scenes.append(measured)
        position += local
    return dict(schema_version=plan.schema_version, sample_rate=plan.sample_rate,
        source_sha256=plan.source_sha256, chapters=chapters, lines=lines, scenes=scenes)


def cue_indices(raw):
    result = []
    for minutes, seconds, frames in re.findall(rb'INDEX 01 ([0-9]+):([0-9]{2}):([0-9]{2})', raw):
        assert int(seconds) < 60 and int(frames) < 75
        result.append((int(minutes) * 60 + int(seconds)) * 75 + int(frames))
    return result


def test_pure_cue_splits_after_99_tracks_without_losing_global_origin():
    source = '[output sample_rate=8000 stems=false]\n' + '\n'.join(
        f'# Chapter {number} č\n[pause 0.02]' for number in range(100))
    plan = parse_script(source, title='Українська / Slovenská')
    timeline = authored_timeline(plan)
    before = deepcopy(timeline)
    artifacts, report = interchange.chapter_cues(plan, timeline)
    assert [name for name, _ in artifacts] == ['chapters-0001.cue', 'chapters-0002.cue']
    assert [len(row['tracks']) for row in report['files']] == [99, 1]
    assert b'TRACK 01 AUDIO' in artifacts[1][1]
    indices = [value for _, raw in artifacts for value in cue_indices(raw)]
    assert indices == [row['start_frame'] * 75 // 8000 for row in timeline['chapters']]
    assert indices[-1] > 0 and all(b'FILE "master.wav" WAVE' in raw for _, raw in artifacts)
    assert report['editor_import'] == 'NOT_RUN' and report['timebase'] == 75
    assert timeline == before and plan.original_script == source


def test_cue_marks_unrepresentable_clock_and_title_without_rewriting_source():
    plan = parse_script('[output sample_rate=8000 stems=false]\n# A\n[pause 0.000125]\n# B\n[pause 0.000125]')
    artifacts, report = interchange.chapter_cues(plan, authored_timeline(plan))
    assert artifacts == () and report['status'] == 'unavailable'
    assert '75 Hz' in report['reason']
    quoted = parse_script('[output sample_rate=8000 stems=false]\n# A "quote"\n[pause 0.02]',
                          title='Title "with quote"')
    timeline = authored_timeline(quoted)
    artifacts, report = interchange.chapter_cues(quoted, timeline)
    assert not report['project_title_preserved']
    assert not report['files'][0]['tracks'][0]['original_title_preserved']
    assert timeline['chapters'][0]['title'] == 'A "quote"'
    assert b'TITLE "Chapter 000001"' in artifacts[0][1]


def test_lrc_is_exact_measured_line_start_with_explicit_break_normalization():
    raw = 'Exact\tCRLF\r\nПривіт.\fDobrý deň.'
    plan = plan_narration(raw)
    timeline = authored_timeline(plan, line_frames=807)
    artifacts, report = interchange.measured_lrc(plan, timeline)
    assert len(artifacts) == 1 and artifacts[0][0] == 'subtitles.lrc'
    expected = []
    for row in timeline['lines']:
        value = row['start_frame'] * 100 // plan.sample_rate
        minute, remainder = divmod(value, 6000)
        second, fraction = divmod(remainder, 100)
        text = ''.join(' ' if char in '\r\n\t\f' else char for char in row['text'])
        expected.append(f'[{minute:02d}:{second:02d}.{fraction:02d}]' + text + '\r\n')
    assert artifacts[0][1] == ''.join(expected).encode('utf-8')
    assert report['line_count'] == len(timeline['lines'])
    assert report['normalized_line_breaks'] >= 1 and report['player_import'] == 'NOT_RUN'
    assert plan.original_script == raw


@pytest.mark.parametrize('change', ['source', 'line', 'frame', 'scene'])
def test_serializers_refuse_a_timeline_outside_its_exact_current_plan(change):
    plan = parse_script('[output sample_rate=8000]\nNarrator: Exact source.')
    timeline = authored_timeline(plan)
    if change == 'source':
        timeline['source_sha256'] = '0' * 64
    elif change == 'line':
        timeline['lines'][0]['text'] = 'Altered source.'
    elif change == 'frame':
        timeline['chapters'][0]['end_frame'] += 1
    else:
        timeline['scenes'][0]['scene_id'] = 'foreign-scene'
    for serializer in (interchange.chapter_cues, interchange.measured_lrc):
        with pytest.raises(ValueError):
            serializer(plan, timeline)


def test_no_spoken_lines_and_actual_cancel_do_not_fabricate_lrc():
    plan = parse_script('[output sample_rate=8000]\n[pause 0.2]')
    timeline = authored_timeline(plan)
    artifacts, report = interchange.measured_lrc(plan, timeline)
    assert artifacts == () and report['status'] == 'unavailable'
    observed = []
    def cancelled():
        observed.append(True)
        return len(observed) >= 3
    with pytest.raises(InterruptedError):
        interchange.chapter_cues(plan, timeline, cancelled=cancelled)
    assert len(observed) == 3


def test_real_current_render_receipts_bind_exact_cue_lrc_and_cached_resume(tmp_path, monkeypatch):
    fixture = completed_project(tmp_path)
    report = json.loads(fixture.files['interchange.json'])
    assert report['schema'] == 'carr-measured-audio-interchange/1'
    assert report['source_sha256'] == sha256(fixture.script.encode()).hexdigest()
    assert report['cue']['status'] == report['lrc']['status'] == 'ready'
    assert cue_indices(fixture.files['chapters-0001.cue']) == [
        row['start_frame'] * 75 // fixture.result['sample_rate'] for row in fixture.timeline['chapters']]
    assert fixture.files['subtitles.lrc'] == (
        '[00:00.00]Ahoj čitateľ.\r\n[00:00.60]Привіт читачу.\r\n').encode()
    assert fixture.result['frames'] == 5600
    calls = tuple(fixture.engine.calls)
    again = fixture.studio.render()
    assert again['run_key'] == fixture.result['run_key'] and tuple(fixture.engine.calls) == calls
    assert_unchanged(fixture)
    # A serializer revision changes only the final completed run key, keeping
    # the current expensive speech/cache owner and original completed bytes.
    monkeypatch.setattr(interchange, 'INTERCHANGE_REVISION', interchange.INTERCHANGE_REVISION + 1)
    newer = fixture.studio.render()
    assert newer['run_key'] != again['run_key']
    assert tuple(fixture.engine.calls) == calls
    assert_unchanged(fixture)


def test_actual_common_and_project_backups_restore_interchange_without_activation(tmp_path, monkeypatch):
    fixture = completed_project(tmp_path)
    snapshot = tmp_path / 'audio-project.zip'
    backup_project(fixture.saved, snapshot, project_dir=fixture.studio.output_dir)
    common = tmp_path / 'library-backup'
    digest = create_backup(fixture.app, common)
    verify_backup(common, digest)
    saved_relative = fixture.saved.relative_to(fixture.app.root)
    output_relative = fixture.studio.output_dir.relative_to(fixture.app.root)
    run_key = fixture.result['run_key']
    archive_bytes = snapshot.read_bytes()
    backup_bytes = {p.relative_to(common).as_posix(): p.read_bytes() for p in common.rglob('*') if p.is_file()}
    close = getattr(fixture.app, 'close_search', None)
    if close is not None:
        assert close()
    shutil.rmtree(fixture.app.root)
    def forbidden(*args, **kwargs):
        pytest.fail('Passive recovery activated a renderer or playback owner.')
    with monkeypatch.context() as guarded:
        guarded.setattr(production, 'render_project', forbidden)
        from carr_library.audio import player
        guarded.setattr(player, 'WavePlayer', forbidden)
        restored = restore_backup(common, tmp_path / 'restored-library', digest)
        restored_project = restore_project(snapshot, tmp_path / 'restored-project')
    current = restored / output_relative / 'renders' / run_key
    second = Path(restored_project['project_dir']) / 'renders' / run_key
    assert {p.name: p.read_bytes() for p in current.iterdir()} == fixture.files
    assert {p.name: p.read_bytes() for p in second.iterdir()} == fixture.files
    assert (restored / saved_relative).read_bytes() == fixture.source
    assert snapshot.read_bytes() == archive_bytes
    assert {p.relative_to(common).as_posix(): p.read_bytes() for p in common.rglob('*') if p.is_file()} == backup_bytes
    from carr_library.ui.audio_studio import StudioController
    reopened = StudioController(private_root=restored, registry=fixture.engine, ffmpeg=fixture.ffmpeg)
    reopened.open(restored / saved_relative)
    report = reopened.inspect_silence(threshold_dbfs=-60, minimum_seconds=.4)
    assert report['master_sha256'] == sha256(fixture.files['master.wav']).hexdigest()
    assert tuple(fixture.engine.calls) == ('Ahoj čitateľ.', 'Привіт читачу.')


@pytest.fixture(scope='module')
def actual_snapshot(tmp_path_factory):
    root = tmp_path_factory.mktemp('actual-interchange-snapshot')
    fixture = completed_project(root)
    snapshot = root / 'source.zip'
    backup_project(fixture.saved, snapshot, project_dir=fixture.studio.output_dir)
    with zipfile.ZipFile(snapshot) as archive:
        members = {name: archive.read(name) for name in archive.namelist()}
    return members


@pytest.mark.parametrize('invalid', [
    'chapters-0000.cue', 'chapters-0103.cue', 'chapters-1.cue', 'other.cue',
    'other.lrc', 'chapters-0001.CUE', 'subtitles.LRC',
])
def test_actual_resigned_project_archive_rejects_unadmitted_interchange_names(tmp_path, actual_snapshot, invalid):
    members = dict(actual_snapshot)
    manifest = json.loads(members['manifest.json'])
    original = next(row['path'] for row in manifest['files'] if row['path'].endswith('/chapters-0001.cue'))
    altered = original.rsplit('/', 1)[0] + '/' + invalid
    members[altered] = members.pop(original)
    for row in manifest['files']:
        if row['path'] == original:
            row['path'] = altered
    members['manifest.json'] = json.dumps(manifest, ensure_ascii=False).encode()
    forged = tmp_path / 'forged.zip'
    with zipfile.ZipFile(forged, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, raw in members.items():
            archive.writestr(name, raw)
    before = forged.read_bytes()
    with pytest.raises(ValueError):
        restore_project(forged, tmp_path / 'refused')
    assert not (tmp_path / 'refused').exists()
    assert forged.read_bytes() == before

@pytest.mark.parametrize('token', ['[01:23.45]', '[1:23]', '<01:23.450>', '<1:23.4>', '[0001:23.000]'])
def test_original_lrc_timing_tokens_are_explicitly_unavailable_without_source_changes(token):
    source = 'Exact prefix ' + token + ' exact Unicode Привіт.'
    plan = plan_narration(source)
    timeline = authored_timeline(plan)
    before = deepcopy(timeline)
    artifacts, report = interchange.measured_lrc(plan, timeline)
    assert artifacts == () and report['status'] == 'unavailable'
    assert 'timestamp' in report['reason'] and report['player_import'] == 'NOT_RUN'
    assert timeline == before and timeline['lines'][0]['text'] == source
    assert plan.original_script == source
