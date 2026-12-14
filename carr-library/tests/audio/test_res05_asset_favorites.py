"""Real retained PCM, saved Studio documents and complete-library restoration.

Waveform and recipe fixtures are synthetic; no model, native GUI or quality claim.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import struct
from types import SimpleNamespace
import wave

import pytest

from carr_library.application import LibraryApp
from carr_library.audio.asset_favorites import validate_favorites
from carr_library.audio.backup import input_assets
from carr_library.audio.managed import ManagedProjects
from carr_library.audio.jobs import RenderCancelled
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.ui.audio_studio import StudioController


def perform(studio, request, *, cancelled=lambda: False, accept=True):
    editor = studio.clip_editor(studio.clip_snapshot())
    result = studio.prepare_clip_edit(editor, request, cancelled=cancelled)
    if accept:
        studio.accept_clip_edit(result)
    return result


@pytest.fixture
def project(tmp_path):
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Music and effects')
    source = tmp_path / 'original.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 8000, 8000, 'NONE', 'not compressed'))
        stream.writeframes(struct.pack('<h', 1000) * 8000)
    studio = StudioController(private_root=app.root)
    studio.new('# First\n[duration 1]\n# Second\n[duration 1]\n',
               title='Музика & ефекти', input_kind='script')
    studio.save_in_library()
    result = perform(studio, {'action': 'add', 'scene_id': 'scene-000001', 'source': source,
        'values': {'start': .1, 'duration': .5, 'trim_start': .2, 'gain_db': -12,
                   'pan': -.5, 'fade_in': .05, 'fade_out': .05, 'track': 'music', 'title': 'Theme'}})
    digest = sha256(source.read_bytes()).hexdigest()
    recipe = tmp_path / 'synthetic.music.json'
    recipe.write_bytes((json.dumps({'schema_version': 1, 'engine': 'procedural', 'sha256': digest,
        'rights': 'Synthetic original test PCM', 'seed': 9, 'description': 'Synthetic receipt fixture'},
        ensure_ascii=False, indent=2) + '\r\n').encode('utf-8'))
    fields = {'name': 'Мотив & 1', 'rights': 'Original fixture; test use only',
              'provenance': 'Synthetic PCM by the test author', 'recipe_path': str(recipe)}
    return app, studio, source, result['clip_id'], fields, recipe


def favorite(project):
    _, studio, _, clip_id, fields, _ = project
    result = perform(studio, {'action': 'favorite', 'scene_id': 'scene-000001',
        'clip_id': clip_id, 'fields': fields})
    studio.save()
    return result['asset_favorites'][0]


def test_favorite_preserves_exact_recipe_controls_original_and_saved_reopen(project):
    app, studio, source, _, fields, recipe = project
    original, script = source.read_bytes(), studio.script
    value = favorite(project)
    assert studio.script == script and source.read_bytes() == original
    assert value['recipe'].encode('utf-8') == recipe.read_bytes()
    assert value['rights'] == fields['rights'] and value['provenance'] == fields['provenance']
    assert value['clip']['start'] == 0 and value['clip']['trim_start'] == .2
    assert value['clip']['duration'] == .5 and value['clip']['gain_db'] == -12
    assert value['clip']['pan'] == -.5 and value['clip']['fade_in'] == .05
    payload = json.loads(studio.project_path.read_text())
    assert payload['version'] == 4 and payload['output_settings'] == {}
    reopened = StudioController(private_root=app.root).open(studio.project_path)
    assert reopened.asset_favorites == [value] and not reopened.dirty
    selected, = ManagedProjects(app.root).audio_favorites()
    assert selected.value == value and selected.project_title == studio.title


def test_cross_project_reuse_keeps_independent_pcm_notices_and_one_favorite(project):
    app, owner, source, _, _, _ = project
    value = favorite(project)
    selected, = ManagedProjects(app.root).audio_favorites()
    receiver = StudioController(private_root=app.root)
    receiver.new('[duration 2]\n', title='Another project', input_kind='script')
    receiver.save_in_library()
    for position in (.1, 1):
        perform(receiver, {'action': 'add_favorite', 'scene_id': 'scene-000001',
                          'position': position, 'selected': selected})
    receiver.save()
    clips = receiver.plan().scenes[0].clips
    assert len(clips) == 2 and clips[0].id != clips[1].id
    assert [row.start for row in clips] == [.1, 1]
    assert all(row.pan == -.5 and row.gain_db == -12 and row.trim_start == .2 for row in clips)
    assert receiver.asset_favorites == [value]
    target = receiver.output_dir / 'assets' / clips[0].asset
    retained = owner.output_dir / 'assets' / value['clip']['asset']
    assert target.read_bytes() == retained.read_bytes() == source.read_bytes()
    assert target.stat().st_nlink == retained.stat().st_nlink == 1
    assert target.stat().st_ino != retained.stat().st_ino
    reopened = StudioController(private_root=app.root).open(receiver.project_path)
    assert reopened.asset_favorites == receiver.asset_favorites
    assert reopened.plan() == receiver.plan()


def test_removed_clip_favorite_survives_complete_relocation_and_reuse(project, tmp_path):
    app, studio, source, clip_id, _, _ = project
    value = favorite(project)
    perform(studio, {'action': 'remove', 'scene_id': 'scene-000001', 'clip_id': clip_id})
    studio.save()
    assert not any(scene.clips for scene in studio.plan().scenes)
    retained = input_assets(studio.project_path, studio.output_dir)
    assert 'audio/assets/' + value['clip']['asset'] in retained
    archive = tmp_path / 'favorites.zip'
    receipt = create_backup(app, archive)
    verify_backup(archive, receipt)
    restored_root = tmp_path / 'restored'
    restore_backup(archive, restored_root, receipt)
    selected, = ManagedProjects(restored_root).audio_favorites()
    assert selected.value == value
    target = StudioController(private_root=restored_root)
    target.new('[duration 1]\n', input_kind='script')
    target.save_in_library()
    perform(target, {'action': 'add_favorite', 'scene_id': 'scene-000001',
                     'position': 0, 'selected': selected})
    target.save()
    clip, = target.plan().scenes[0].clips
    assert (target.output_dir / 'assets' / clip.asset).read_bytes() == source.read_bytes()
    assert target.asset_favorites == [value]
    second = tmp_path / 'restored-again.zip'
    second_receipt = create_backup(LibraryApp(restored_root), second)
    verify_backup(second, second_receipt)


def test_removing_favorite_keeps_clip_audio_and_requires_save(project):
    app, studio, source, _, _, _ = project
    value = favorite(project)
    before = studio.project_path.read_bytes(), studio.script, source.read_bytes()
    retained = studio.output_dir / 'assets' / value['clip']['asset']
    perform(studio, {'action': 'remove_favorite', 'scene_id': 'scene-000001', 'favorite_id': value['id']})
    assert studio.asset_favorites == [] and studio.dirty
    assert studio.project_path.read_bytes() == before[0]
    assert studio.script == before[1] and retained.read_bytes() == before[2]
    assert len(ManagedProjects(app.root).audio_favorites()) == 1
    studio.save()
    assert ManagedProjects(app.root).audio_favorites() == ()
    assert studio.plan().scenes[0].clips and retained.read_bytes() == source.read_bytes()


@pytest.mark.parametrize('change', ['metadata', 'audio', 'missing', 'linked'])
def test_changed_or_unavailable_favorite_is_rejected_before_draft_mutation(project, tmp_path, change):
    app, owner, source, _, _, _ = project
    value = favorite(project)
    selected, = ManagedProjects(app.root).audio_favorites()
    receiver = StudioController(private_root=app.root)
    receiver.new('[duration 1]\n', input_kind='script')
    receiver.save_in_library()
    before = receiver.to_dict(), receiver.project_path.read_bytes()
    retained = owner.output_dir / 'assets' / value['clip']['asset']
    if change == 'metadata':
        owner.asset_favorites[0]['rights'] = 'Changed rights; review again'
        owner.save()
    elif change == 'audio':
        data = bytearray(retained.read_bytes())
        data[-1] ^= 1
        retained.write_bytes(data)
    elif change == 'missing':
        retained.unlink()
    else:
        retained.unlink()
        retained.symlink_to(source)
    with pytest.raises((ValueError, FileNotFoundError)):
        perform(receiver, {'action': 'add_favorite', 'scene_id': 'scene-000001',
                           'position': 0, 'selected': selected})
    assert receiver.to_dict() == before[0] and receiver.project_path.read_bytes() == before[1]
    assert not (receiver.output_dir / 'assets').exists()


def test_cancel_stale_completion_and_failed_save_preserve_committed_state(project, monkeypatch):
    _, studio, _, clip_id, fields, _ = project
    studio.save()
    before = studio.to_dict(), studio.project_path.read_bytes()
    request = {'action': 'favorite', 'scene_id': 'scene-000001', 'clip_id': clip_id, 'fields': fields}
    with pytest.raises(RenderCancelled):
        perform(studio, request, cancelled=lambda: True)
    assert studio.to_dict() == before[0]
    prepared = perform(studio, request, accept=False)
    studio.edit_script(studio.script + '# Later authored edit\n')
    with pytest.raises(ValueError, match='changed'):
        studio.accept_clip_edit(prepared)
    assert studio.asset_favorites == []
    perform(studio, request)
    import carr_library.audio.managed as managed
    monkeypatch.setattr(managed.os, 'replace', lambda *args: (_ for _ in ()).throw(OSError('synthetic disk failure')))
    with pytest.raises(OSError, match='disk failure'):
        studio.save()
    assert studio.project_path.read_bytes() == before[1] and studio.dirty


@pytest.mark.parametrize('mutation', ['rights', 'unknown', 'checksum', 'recipe', 'duplicate', 'track'])
def test_invalid_metadata_is_refused_without_losing_previous_favorites(project, mutation):
    _, studio, _, _, _, _ = project
    value = favorite(project)
    payload = deepcopy(studio.to_dict())
    row = payload['asset_favorites'][0]
    if mutation == 'rights': row['rights'] = ''
    elif mutation == 'unknown': row['executable'] = 'ignored-not-allowed'
    elif mutation == 'checksum': row['sha256'] = 'wrong'
    elif mutation == 'recipe': row['recipe'] = row['recipe'].replace(value['sha256'], '0' * 64)
    elif mutation == 'duplicate': payload['asset_favorites'].append(deepcopy(row))
    else: row['clip']['track'] = 'microphone'
    with pytest.raises((ValueError, TypeError)):
        studio._validated(payload)
    assert studio.asset_favorites == [value]


@pytest.mark.parametrize('version', [1, 2, 3])
def test_old_document_schemas_keep_their_original_fields_and_unknown_refusal(project, version):
    _, studio, _, _, _, _ = project
    payload = studio.to_dict()
    payload['version'] = version
    if version == 1:
        del payload['input_kind']
    if version == 3:
        payload['output_settings'] = {'output_format': 'flac'}
    values = studio._validated(payload)
    assert values['asset_favorites'] == []
    assert values['output_settings'] == ({'output_format': 'flac'} if version == 3 else {})
    payload['asset_favorites'] = []
    with pytest.raises(ValueError):
        studio._validated(payload)


def test_wrong_recipe_and_absent_rights_do_not_acknowledge_favorite(project):
    _, studio, _, clip_id, fields, recipe = project
    before = studio.to_dict()
    for changed in ({**fields, 'rights': ''}, {**fields, 'recipe_path': str(recipe) + '.missing'}):
        with pytest.raises((ValueError, FileNotFoundError)):
            perform(studio, {'action': 'favorite', 'scene_id': 'scene-000001', 'clip_id': clip_id, 'fields': changed})
        assert studio.to_dict() == before
    recipe.write_text(json.dumps({'schema_version': 1, 'engine': 'procedural',
                                 'rights': 'test', 'sha256': '0' * 64}))
    with pytest.raises(ValueError, match='exact audio bytes'):
        perform(studio, {'action': 'favorite', 'scene_id': 'scene-000001', 'clip_id': clip_id, 'fields': fields})
    assert studio.to_dict() == before


@pytest.mark.parametrize('replace_owner', [False, True])
def test_ordinary_studio_action_uses_worker_and_refuses_a_replaced_modal_owner(project, monkeypatch, replace_owner):
    from carr_library.ui import audio_clips
    from carr_library.ui.audio_studio import AudioStudioDialog
    app, owner, source, _, _, _ = project
    value = favorite(project)
    target = StudioController(private_root=app.root)
    target.new('[duration 1]\n', input_kind='script')
    target.save_in_library()
    jobs, messages, errors = [], [], []
    dialog = SimpleNamespace(controller=target, closed=False, close_pending=False,
        cancelled=SimpleNamespace(is_set=lambda: False), dialog=object(),
        parent=SimpleNamespace(ui_language='en'), script=SimpleNamespace(SetFocus=lambda: None),
        _capture=lambda: None, _refresh_text=lambda: None,
        _run=lambda label, worker, accept: jobs.append((worker, accept)),
        _message=lambda message, **kwargs: messages.append(message), _error=errors.append)
    monkeypatch.setattr(audio_clips, 'show_clip_editor', lambda *args, **kwargs:
        {'action': 'browse_favorites', 'scene_id': 'scene-000001', 'position': .1})
    def select(parent, favorites):
        if replace_owner:
            dialog.controller = owner
        return favorites[0]
    monkeypatch.setattr(audio_clips, 'choose_saved_favorite', select)
    AudioStudioDialog.edit_clips(dialog)
    operations = 0
    while jobs:
        worker, accept = jobs.pop(0)
        operations += 1
        try:
            accept(worker())
        except Exception as exc:
            errors.append(exc)
    if replace_owner:
        assert operations == 2 and len(errors) == 1 and isinstance(errors[0], InterruptedError)
        assert not target.asset_favorites and not target.plan().scenes[0].clips
    else:
        assert operations == 3 and not errors
        assert target.asset_favorites == [value]
        clip, = target.plan().scenes[0].clips
        assert (target.output_dir / 'assets' / clip.asset).read_bytes() == source.read_bytes()
        assert 'Save the project' in messages[-1]


@pytest.mark.parametrize('variant', ['rights', 'provenance', 'unchanged', 'independent-id'])
def test_favorite_collision_reuse_preserves_distinct_metadata_after_each_reopen(project, variant):
    app, owner, source, _, _, _ = project
    original_bytes = source.read_bytes()
    first = deepcopy(favorite(project))

    def select_owner():
        selected, = (row for row in ManagedProjects(app.root).audio_favorites()
                     if row.project_id == owner.project_id)
        return selected

    receiver = StudioController(private_root=app.root)
    receiver.new('[duration 5]\n', title='Repeated favorite reuse', input_kind='script')
    receiver.save_in_library()
    perform(receiver, {'action': 'add_favorite', 'scene_id': 'scene-000001',
                       'position': .1, 'selected': select_owner()})
    receiver.save()
    path = receiver.project_path
    receiver = StudioController(private_root=app.root).open(path)
    assert receiver.asset_favorites == [first]

    if variant in ('rights', 'provenance'):
        owner.asset_favorites[0][variant] = 'Revised ' + variant + ' — Україна'
        owner.save()
    elif variant == 'independent-id':
        owner.asset_favorites[0]['id'] = 'b' * 32 if first['id'] != 'b' * 32 else 'c' * 32
        owner.save()
    selected = select_owner()
    second = deepcopy(selected.value)
    owner_bytes = owner.project_path.read_bytes()
    expected_count = 1 if variant == 'unchanged' else 2
    retained = None
    for position in (1, 2, 3):
        perform(receiver, {'action': 'add_favorite', 'scene_id': 'scene-000001',
                           'position': position, 'selected': selected})
        receiver.save()
        receiver = StudioController(private_root=app.root).open(path)
        assert not receiver.dirty
        assert len(receiver.asset_favorites) == expected_count
        assert receiver.asset_favorites[0] == first
        if retained is None:
            retained = deepcopy(receiver.asset_favorites)
        assert receiver.asset_favorites == retained
        if expected_count == 2:
            added = retained[1]
            assert added['id'] != first['id']
            assert {k: v for k, v in added.items() if k != 'id'} == {
                k: v for k, v in second.items() if k != 'id'}
            if variant == 'independent-id':
                assert added['id'] == second['id']

    clips = receiver.plan().scenes[0].clips
    assert len(clips) == 4 and len({clip.id for clip in clips}) == 4
    assert [clip.start for clip in clips] == [.1, 1, 2, 3]
    assert all(clip.pan == -.5 and clip.gain_db == -12 and clip.trim_start == .2 for clip in clips)
    target = receiver.output_dir / 'assets' / clips[0].asset
    original = owner.output_dir / 'assets' / first['clip']['asset']
    assert target.read_bytes() == original.read_bytes() == source.read_bytes() == original_bytes
    assert target.stat().st_nlink == original.stat().st_nlink == 1
    assert target.stat().st_ino != original.stat().st_ino
    assert owner.project_path.read_bytes() == owner_bytes
    saved = [entry.value for entry in ManagedProjects(app.root).audio_favorites()
             if entry.project_id == receiver.project_id]
    assert saved == retained


@pytest.mark.parametrize('boundary', ['path', 'read-invalid', 'read-valid', 'invalid-without-stop'])
def test_favorite_recipe_stop_preserves_saved_project_and_retry(project, monkeypatch, boundary):
    from carr_library.assistant import models
    from carr_library.reader import narration_text

    app, studio, source, clip_id, fields, recipe = project
    request = {'action': 'favorite', 'scene_id': 'scene-000001', 'clip_id': clip_id, 'fields': fields}
    perform(studio, request)
    studio.save()
    project_path = studio.project_path
    studio = StudioController(private_root=app.root).open(project_path)
    before = deepcopy(studio.to_dict()), project_path.read_bytes(), source.read_bytes()
    original_recipe = recipe.read_bytes()
    if boundary in ('read-invalid', 'invalid-without-stop'):
        recipe.write_bytes(b'\xff')
    stopped, reads = False, []
    original_path = models.local_path
    original_read = narration_text.read_document

    def resolve(path):
        nonlocal stopped
        selected = original_path(path)
        if boundary == 'path' and str(selected) == str(recipe):
            stopped = True
        return selected

    def read(path, **kwargs):
        nonlocal stopped
        payload = original_read(path, **kwargs)
        if str(path) == str(recipe):
            reads.append(path)
            if boundary in ('read-invalid', 'read-valid'):
                stopped = True
        return payload

    with monkeypatch.context() as patch:
        patch.setattr(models, 'local_path', resolve)
        patch.setattr(narration_text, 'read_document', read)
        expected = UnicodeDecodeError if boundary == 'invalid-without-stop' else RenderCancelled
        with pytest.raises(expected):
            perform(studio, request, cancelled=lambda: stopped)
    assert len(reads) == (0 if boundary == 'path' else 1)
    assert studio.to_dict() == before[0] and not studio.dirty
    assert project_path.read_bytes() == before[1] and source.read_bytes() == before[2]
    reopened = StudioController(private_root=app.root).open(project_path)
    assert reopened.to_dict() == before[0]
    recipe.write_bytes(original_recipe)
    perform(reopened, request)
    reopened.save()
    final = StudioController(private_root=app.root).open(project_path)
    assert len(final.asset_favorites) == 2 and final.asset_favorites[0] == before[0]['asset_favorites'][0]
    assert final.asset_favorites[-1]['recipe'].encode('utf-8') == original_recipe
    assert source.read_bytes() == before[2] and not final.dirty
