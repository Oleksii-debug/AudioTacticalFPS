"""Synthetic PCM, real retained projects and backup/restore; no native audio or model."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import wave

import pytest
from carr_library.application import LibraryApp
from carr_library.audio.managed import ManagedProjects
from carr_library.library_backup import create_backup, restore_backup, verify_backup
from carr_library.ui.audio_studio import StudioController


def perform(studio, request):
    editor = studio.clip_editor(studio.clip_snapshot())
    result = studio.prepare_clip_edit(editor, request, cancelled=lambda: False)
    studio.accept_clip_edit(result)
    return result


def selected_from(root, project_id):
    return tuple(row for row in ManagedProjects(root).audio_favorites()
                 if row.project_id == project_id)


def backup_snapshot(root):
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


def add(studio, selected, position):
    return perform(studio, {'action': 'add_favorite', 'scene_id': 'scene-000001',
                            'position': position, 'selected': selected})


@pytest.mark.parametrize('variant', ['rights', 'provenance', 'unchanged', 'independent-id'])
def test_actual_favorite_identity_survives_reopen_and_relocated_backup(tmp_path, variant):
    app = LibraryApp(tmp_path / 'library')
    app.create_workspace('Music and effects')
    source = tmp_path / 'original.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 8000, 8000, 'NONE', 'not compressed'))
        stream.writeframes(struct.pack('<h', 1000) * 8000)
    original = source.read_bytes()
    owner = StudioController(private_root=app.root)
    owner.new('[duration 1]\n', title='Музика & ефекти', input_kind='script')
    owner.save_in_library()
    result = perform(owner, {'action': 'add', 'scene_id': 'scene-000001', 'source': source,
        'values': {'start': .1, 'duration': .5, 'trim_start': .2, 'gain_db': -12,
                   'pan': -.5, 'fade_in': .05, 'fade_out': .05, 'track': 'music', 'title': 'Theme'}})
    recipe = tmp_path / 'synthetic.music.json'
    recipe.write_bytes((json.dumps({'schema_version': 1, 'engine': 'procedural',
        'sha256': sha256(original).hexdigest(), 'rights': 'Synthetic original test PCM',
        'seed': 9, 'description': 'Synthetic receipt fixture'}, ensure_ascii=False, indent=2) + '\r\n').encode('utf-8'))
    first = deepcopy(perform(owner, {'action': 'favorite', 'scene_id': 'scene-000001',
        'clip_id': result['clip_id'], 'fields': {'name': 'Мотив & 1',
        'rights': 'Original fixture; test use only', 'provenance': 'Synthetic PCM by the test author',
        'recipe_path': str(recipe)}})['asset_favorites'][0])
    owner.save()
    receiver = StudioController(private_root=app.root)
    receiver.new('[duration 6]\n', title='Repeated favorite reuse', input_kind='script')
    receiver.save_in_library()
    owner_id, receiver_id = owner.project_id, receiver.project_id
    owner_path, receiver_path = owner.project_path, receiver.project_path
    first_selection, = selected_from(app.root, owner_id)
    add(receiver, first_selection, .1)
    receiver.save()
    receiver = StudioController(private_root=app.root).open(receiver_path)
    assert receiver.asset_favorites == [first]
    if variant in ('rights', 'provenance'):
        owner.asset_favorites[0][variant] = 'Revised ' + variant + ' — Україна'
        owner.save()
    elif variant == 'independent-id':
        owner.asset_favorites[0]['id'] = 'b' * 32 if first['id'] != 'b' * 32 else 'c' * 32
        owner.save()
    selected, = selected_from(app.root, owner_id)
    second = deepcopy(selected.value)
    owner_bytes = owner_path.read_bytes()
    expected_count = 1 if variant == 'unchanged' else 2
    retained = None
    for position in (1, 2, 3):
        add(receiver, selected, position)
        receiver.save()
        receiver = StudioController(private_root=app.root).open(receiver_path)
        assert len(receiver.asset_favorites) == expected_count
        assert receiver.asset_favorites[0] == first
        if retained is None:
            retained = deepcopy(receiver.asset_favorites)
        assert receiver.asset_favorites == retained and not receiver.dirty
        if expected_count == 2:
            added = retained[1]
            assert added['id'] != first['id']
            assert {k: v for k, v in added.items() if k != 'id'} == {k: v for k, v in second.items() if k != 'id'}
            if variant == 'independent-id':
                assert added['id'] == second['id']
    before_plan = receiver.plan()
    clips = before_plan.scenes[0].clips
    assert len(clips) == 4 and len({c.id for c in clips}) == 4
    assert [c.start for c in clips] == [.1, 1, 2, 3]
    assert all(c.pan == -.5 and c.gain_db == -12 and c.trim_start == .2 for c in clips)
    assert all((receiver.output_dir / 'assets' / c.asset).read_bytes() == original for c in clips)
    target = receiver.output_dir / 'assets' / clips[0].asset
    retained_source = owner.output_dir / 'assets' / first['clip']['asset']
    assert target.stat().st_nlink == retained_source.stat().st_nlink == 1
    assert target.stat().st_ino != retained_source.stat().st_ino
    assert owner_path.read_bytes() == owner_bytes
    assert tuple(row.value for row in selected_from(app.root, receiver_id)) == tuple(retained)
    root = app.root
    owner_rel, receiver_rel = owner_path.relative_to(root), receiver_path.relative_to(root)
    archive = tmp_path / 'favorites.zip'
    receipt = create_backup(app, archive)
    verify_backup(archive, receipt)
    archive_digest = backup_snapshot(archive)
    shutil.rmtree(root)
    restored = tmp_path / 'restored'
    restore_backup(archive, restored, receipt)
    restored_app = LibraryApp(restored)
    reloaded = StudioController(private_root=restored_app.root).open(restored / receiver_rel)
    assert reloaded.asset_favorites == retained
    assert reloaded.plan() == before_plan
    assert (restored / owner_rel).read_bytes() == owner_bytes
    restored_selection, = selected_from(restored_app.root, owner_id)
    add(reloaded, restored_selection, 4)
    reloaded.save()
    reloaded = StudioController(private_root=restored_app.root).open(restored / receiver_rel)
    assert reloaded.asset_favorites == retained and not reloaded.dirty
    clips = reloaded.plan().scenes[0].clips
    assert len(clips) == 5 and len({c.id for c in clips}) == 5
    assert [c.start for c in clips] == [.1, 1, 2, 3, 4]
    assert all((reloaded.output_dir / 'assets' / c.asset).read_bytes() == original for c in clips)
    assert (restored / owner_rel).read_bytes() == owner_bytes
    assert tuple(row.value for row in selected_from(restored_app.root, receiver_id)) == tuple(retained)
    assert backup_snapshot(archive) == archive_digest
    assert source.read_bytes() == original
