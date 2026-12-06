"""Paired clip edits use real PCM, current draft history and current backup owners."""
from dataclasses import replace
import errno
import json
import os
from pathlib import Path
import struct
import wave

import pytest

from carr_library.audio import jobs
from carr_library.audio.clip_audio import clip_window
from carr_library.audio.clips import ClipEditor, clip_directive
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.jobs import RenderCancelled
from carr_library.audio.models import Clip
from carr_library.audio.production import parse_script
from carr_library.ui.audio_clips import crossfade_duration
from carr_library.ui.audio_studio import StudioController


def paired(tmp_path, *, sample_rate=8000, minimum=None, root=None):
    root = root or tmp_path / 'audio'
    assets = root / 'assets'
    assets.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, rate, value in (('first.wav', 8000, 1000), ('second.wav', 16000, -700)):
        path = assets / name
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((1, 2, rate, rate, 'NONE', 'PCM'))
            stream.writeframes(struct.pack('<h', value) * rate)
        paths.append(path)
    first = Clip('first', paths[0].name, start=.1, trim_start=.1, duration=.6,
                 fade_in=.05, gain_db=-3, pan=-.25, track='microphone', title='Перший 🙂')
    second = Clip('second', paths[1].name, start=.7, trim_start=.2, duration=.4,
                  fade_out=.03, gain_db=-6, pan=.25, track='microphone', title='Другий')
    prefix = f'[output sample_rate={sample_rate} stems=false]\r\n# First\r\nNarrator: Exact words.\r\n'
    script = prefix + clip_directive(first) + '\r\n' + clip_directive(second) + '\r\n'
    if minimum is not None:
        script += '[duration ' + str(minimum) + ']\r\n'
    script += '# Later\r\nNarrator: Unchanged later chapter.\r\n'
    return root, first, second, script, prefix, {path: path.read_bytes() for path in paths}


def request(first, second, seconds=.1):
    return dict(action='crossfade', clip_id=first.id, other_id=second.id,
                crossfade_seconds=seconds)


def unchanged(originals):
    assert {path: path.read_bytes() for path in originals} == originals


@pytest.mark.parametrize('rate', [8000, 44100, 48000, 96000])
@pytest.mark.parametrize('reverse_selection', [False, True])
def test_crossfade_keeps_actual_source_samples_ids_controls_and_chapter_extent(
        tmp_path, rate, reverse_selection):
    root, first, second, script, prefix, originals = paired(tmp_path, sample_rate=rate)
    editor = ClipEditor(script, root)
    a = clip_window(first, wav_info(root / 'assets' / first.asset), rate)
    b = clip_window(second, wav_info(root / 'assets' / second.asset), rate)
    selected = (second, first) if reverse_selection else (first, second)
    result = editor.apply(request(*selected, seconds=123 / rate))
    plan = parse_script(result['script'])
    left, right = plan.scenes[0].clips
    la = clip_window(left, wav_info(root / 'assets' / left.asset), rate)
    rb = clip_window(right, wav_info(root / 'assets' / right.asset), rate)
    assert replace(left, fade_out=first.fade_out) == first
    assert replace(right, start=second.start, fade_in=second.fade_in) == second
    assert (la.source_start, la.source_end, la.frames, la.start_frame) == (
        a.source_start, a.source_end, a.frames, a.start_frame)
    assert (rb.source_start, rb.source_end, rb.frames) == (
        b.source_start, b.source_end, b.frames)
    assert la.fade_out == rb.fade_in == 123
    assert rb.start_frame == b.start_frame - 123
    assert la.start_frame + la.frames - rb.start_frame == 123
    assert round(plan.scenes[0].minimum_duration * rate) == b.start_frame + b.frames
    assert plan.scenes[1] == editor.plan.scenes[1]
    assert result['script'].startswith(prefix)
    assert result['script'].split('# Later', 1)[1] == script.split('# Later', 1)[1]
    assert result['clip_id'] == second.id and result['fingerprint'] == editor.fingerprint
    assert editor.script == script
    unchanged(originals)


@pytest.mark.parametrize('minimum', [None, .8, 2])
def test_crossfade_preserves_longer_duration_and_replaces_only_the_existing_extent(
        tmp_path, minimum):
    root, first, second, script, _, originals = paired(tmp_path, minimum=minimum)
    result = ClipEditor(script, root).apply(request(first, second))
    plan = parse_script(result['script'])
    assert plan.scenes[0].minimum_duration == max(minimum or 0, 1.1)
    assert result['script'].split('# Later', 1)[0].count('[duration ') == 1
    assert plan.scenes[1].events == parse_script(script).scenes[1].events
    unchanged(originals)


@pytest.mark.parametrize('fault', [
    'same-id', 'gap', 'overlap', 'different-chapter', 'zero', 'negative', 'too-long',
    'nan', 'infinity', 'boolean', 'half-sample', 'first-inner-fade', 'second-inner-fade',
    'first-outer-fade', 'second-outer-fade', 'first-off-grid', 'second-off-grid',
    'unknown-other'])
def test_invalid_crossfade_cannot_change_script_or_actual_sources(tmp_path, fault):
    root, first, second, script, _, originals = paired(tmp_path)
    changed_first = {
        'first-inner-fade': replace(first, fade_out=.02),
        'first-outer-fade': replace(first, fade_in=.55),
        'first-off-grid': replace(first, start=first.start + .5 / 8000),
    }.get(fault, first)
    changed_second = {
        'gap': replace(second, start=.71),
        'overlap': replace(second, start=.69),
        'second-inner-fade': replace(second, fade_in=.02),
        'second-outer-fade': replace(second, fade_out=.35),
        'second-off-grid': replace(second, start=second.start + .5 / 8000),
    }.get(fault, second)
    script = script.replace(clip_directive(first), clip_directive(changed_first))
    script = script.replace(clip_directive(second), clip_directive(changed_second))
    if fault == 'different-chapter':
        script = script.replace(clip_directive(changed_second),
                                '# Other\r\n' + clip_directive(changed_second))
    edit = request(changed_first, changed_second)
    invalid = {'zero': 0, 'negative': -1, 'too-long': 1, 'nan': float('nan'),
               'infinity': float('inf'), 'boolean': True, 'half-sample': .5 / 8000}
    if fault in invalid:
        edit['crossfade_seconds'] = invalid[fault]
    if fault == 'same-id':
        edit['other_id'] = first.id
    if fault == 'unknown-other':
        edit['other_id'] = 'missing'
    editor = ClipEditor(script, root)
    with pytest.raises(ValueError):
        editor.apply(edit)
    assert editor.script == script and editor.original == script
    unchanged(originals)


@pytest.mark.parametrize('boundary,target', [
    ('first-header', 'first'), ('second-header', 'first'),
    ('second-header', 'second'), ('last-callback', 'first'), ('last-callback', 'second')])
@pytest.mark.parametrize('mutation', ['rewrite-restored-mtime', 'replace'])
def test_real_source_change_at_each_geometry_or_final_callback_refuses_the_edit(
        tmp_path, monkeypatch, capsys, boundary, target, mutation):
    from carr_library.audio import clips
    root, first, second, script, _, originals = paired(tmp_path)
    editor = ClipEditor(script, root)
    state = {'headers': 0, 'prepared': False, 'attempted': False, 'changed': False,
             'denied': None, 'before_identity': None}
    def expected_native_denial(error, path):
        winerror = getattr(error, 'winerror', None)
        return (os.name == 'nt' and (winerror in (5, 32)
            or mutation == 'rewrite-restored-mtime' and winerror is None
            and error.errno == errno.EACCES and error.filename == str(path)))
    real_info, real_replace = clips.audio.wav_info, editor._replace
    real_open, streams = jobs._open_payload_file, []
    def opened(path):
        # _open_payload_file returns a live stream; verified_reader owns closing it.
        stream = real_open(path)
        streams.append(stream)
        return stream
    def inspected(path):
        result = real_info(path)
        state['headers'] += 1
        return result
    def prepared(edits):
        result = real_replace(edits)
        state['prepared'] = True
        return result
    def cancelled():
        due = ((boundary == 'first-header' and state['headers'] == 1)
               or (boundary == 'second-header' and state['headers'] == 2)
               or (boundary == 'last-callback' and state['prepared']))
        if due and not state['attempted']:
            state['attempted'] = True
            path = root / 'assets' / (target + '.wav')
            before = path.stat()
            state['before_identity'] = jobs.file_identity(before)
            raw = bytearray(originals[path])
            raw[-2:] = b'\x00\x00'
            if mutation == 'replace':
                replacement = tmp_path / 'replacement.wav'
                replacement.write_bytes(raw)
            try:
                if mutation == 'replace':
                    os.replace(replacement, path)
                else:
                    path.write_bytes(raw)
            except PermissionError as error:
                if not expected_native_denial(error, path):
                    raise
                state['denied'] = error
                raise
            state['changed'] = True
            if mutation == 'rewrite-restored-mtime':
                os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        return False
    monkeypatch.setattr(jobs, '_open_payload_file', opened)
    monkeypatch.setattr(clips.audio, 'wav_info', inspected)
    monkeypatch.setattr(editor, '_replace', prepared)
    with pytest.raises((ValueError, RuntimeError, OSError)) as caught:
        editor.apply(request(first, second), cancelled=cancelled)
    assert state['attempted'] and editor.script == script
    assert all(stream.closed for stream in streams)
    selected = root / 'assets' / (target + '.wav')
    if state['denied'] is not None:
        assert not state['changed'] and caught.value is state['denied']
        assert expected_native_denial(caught.value, selected)
        assert jobs.file_identity(selected.stat()) == state['before_identity']
        unchanged(originals)
        with capsys.disabled():
            print('CROSSFADE_MUTATION_PREVENTED ' + json.dumps(dict(
                boundary=boundary, target=target, mutation=mutation,
                error_type=type(caught.value).__name__, errno=caught.value.errno,
                winerror=getattr(caught.value, 'winerror', None),
                filename_matches=caught.value.filename == str(selected),
                bytes_and_identity_unchanged=True)), flush=True)
    else:
        assert state['changed'] and isinstance(caught.value, RuntimeError), (
            type(caught.value).__name__, str(caught.value),
            getattr(caught.value, 'errno', None), getattr(caught.value, 'winerror', None))
        assert 'changed' in str(caught.value).lower()
        assert selected.read_bytes() != originals[selected]
    for path in originals:
        if path != selected:
            assert path.read_bytes() == originals[path]


@pytest.mark.parametrize('kind', ['ordinary-error', 'keyboard-interrupt', 'system-exit'])
def test_final_callback_preserves_original_control_exception_and_closes_real_readers(
        tmp_path, monkeypatch, kind):
    root, first, second, script, _, originals = paired(tmp_path)
    editor = ClipEditor(script, root)
    state, streams = {'prepared': False}, []
    original_replace, original_open = editor._replace, jobs._open_payload_file
    error = {'ordinary-error': RuntimeError('Original refusal'),
             'keyboard-interrupt': KeyboardInterrupt('Original stop'),
             'system-exit': SystemExit(17)}[kind]
    def opened(path):
        # _open_payload_file returns a live stream; verified_reader owns closing it.
        stream = original_open(path)
        streams.append(stream)
        return stream
    def prepared(edits):
        result = original_replace(edits)
        state['prepared'] = True
        return result
    def cancelled():
        if state['prepared']:
            assert sum(not stream.closed for stream in streams) == 2
            raise error
        return False
    monkeypatch.setattr(jobs, '_open_payload_file', opened)
    monkeypatch.setattr(editor, '_replace', prepared)
    with pytest.raises(type(error)) as caught:
        editor.apply(request(first, second), cancelled=cancelled)
    assert caught.value is error and len(streams) >= 2 and all(s.closed for s in streams)
    assert editor.script == script
    unchanged(originals)


@pytest.mark.parametrize('when', ['before-admission', 'last-callback'])
def test_cancelled_crossfade_preserves_the_draft_and_actual_audio(tmp_path, monkeypatch, when):
    root, first, second, script, _, originals = paired(tmp_path)
    editor = ClipEditor(script, root)
    state = {'prepared': False}
    original = editor._replace
    def prepared(edits):
        result = original(edits)
        state['prepared'] = True
        return result
    monkeypatch.setattr(editor, '_replace', prepared)
    with pytest.raises(RenderCancelled):
        editor.apply(request(first, second), cancelled=lambda:
                     when == 'before-admission' or state['prepared'])
    assert editor.script == script
    unchanged(originals)


@pytest.mark.parametrize('change', ['draft', 'output-folder'])
def test_current_controller_refuses_a_crossfade_delivered_to_changed_project_scope(tmp_path, change):
    root, first, second, script, _, originals = paired(tmp_path)
    studio = StudioController(private_root=tmp_path / 'library')
    studio.new(script, input_kind='script')
    studio.configure(output_dir=root)
    editor = studio.clip_editor(studio.clip_snapshot())
    result = studio.prepare_clip_edit(editor, request(first, second))
    if change == 'draft':
        studio.edit_script(script + 'Narrator: Concurrent edit.\r\n')
    else:
        other = tmp_path / 'other'
        other.mkdir()
        studio.configure(output_dir=other)
    before = studio.script
    with pytest.raises(ValueError, match='changed'):
        studio.accept_clip_edit(result)
    assert studio.script == before
    unchanged(originals)


def test_crossfade_uses_existing_draft_undo_save_and_complete_backup_restore(tmp_path):
    from carr_library.application import LibraryApp
    from carr_library.library_backup import create_backup, restore_backup, verify_backup
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Paired audio')
    studio = StudioController(private_root=app.root)
    studio.new('[duration 1]', input_kind='script')
    studio.save_in_library()
    root, first, second, script, _, originals = paired(tmp_path, root=studio.output_dir)
    studio.edit_script(script)
    editor = studio.clip_editor(studio.clip_snapshot())
    result = studio.prepare_clip_edit(editor, request(first, second))
    studio.accept_clip_edit(result)
    changed = studio.script
    assert changed != script
    studio.draft.undo()
    assert studio.script == script
    studio.draft.redo()
    assert studio.script == changed
    studio.save()
    archive = tmp_path / 'paired.zip'
    manifest = create_backup(app, archive)
    verify_backup(archive, manifest)
    destination = tmp_path / 'restored'
    restore_backup(archive, destination, manifest)
    restored = StudioController(private_root=destination)
    restored.open(next(destination.glob('audio-projects/*/studio/project.json')))
    assert restored.script == changed
    assert restored.plan().scenes == studio.plan().scenes
    for path, raw in originals.items():
        assert (restored.output_dir / 'assets' / path.name).read_bytes() == raw
    restored.draft.undo()
    assert restored.script == script
    restored.draft.redo()
    assert restored.script == changed
    unchanged(originals)


@pytest.mark.parametrize('value', ['0', '-1', 'nan', 'inf', '', 'seconds', None, True])
def test_crossfade_form_refuses_nonfinite_empty_and_nonpositive_values(value):
    with pytest.raises(ValueError):
        crossfade_duration(value)


def test_crossfade_form_requires_an_explicit_numeric_duration():
    assert crossfade_duration(' 0.125 ') == .125
