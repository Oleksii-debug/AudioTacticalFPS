"""Local managed Studio lifecycle with real project JSON and immutable source."""
from hashlib import sha256
import json
from pathlib import Path
import shutil

import pytest
from carr_library.audio import managed
from carr_library.ui.audio_studio import StudioController


@pytest.mark.parametrize('rate,format', [(8000, 'wav'), (48000, 'mp3'), (96000, 'flac')])
def test_managed_controller_save_reopen_recover(tmp_path, rate, format):
    root = tmp_path / 'library'
    root.mkdir()
    source = 'Привіт.\r\nHello.\r\nDobrý deň!'
    controller = StudioController(private_root=root)
    controller.new(source, title='Синтетичний проєкт')
    controller.configure(voice='local:fixture', language='uk', output_options={
        'output_format': format, 'sample_rate': rate, 'export_stems': True})
    controller.edit_script(source.replace('Привіт', 'Приві́т'))
    saved_text = controller.script
    project = controller.save_in_library()
    saved_bytes = project.read_bytes()
    saved_hash = sha256(saved_bytes).hexdigest()
    assert not controller.dirty
    assert json.loads(saved_bytes)['version'] == 3
    assert controller._file_hash == saved_hash
    assert controller.output_dir == root / 'audio-projects' / controller.project_id / 'audio'
    controller.edit_script(saved_text + '\r\nRecovery draft.')
    recovery_text = controller.script
    recovery = controller.save_recovery()
    assert recovery.is_file() and controller.dirty
    assert project.read_bytes() == saved_bytes
    fresh = StudioController(private_root=root)
    fresh.open(project)
    assert fresh.script == saved_text and not fresh.dirty
    assert fresh.draft.source_text == source
    assert fresh.output_settings == {'output_format': format, 'sample_rate': rate, 'export_stems': True}
    fresh.recover()
    assert fresh.script == recovery_text and fresh.dirty
    assert fresh.draft.source_text == source
    fresh.draft.undo()
    assert fresh.script == saved_text
    fresh.draft.redo()
    assert fresh.script == recovery_text
    fresh.save()
    assert not fresh.dirty
    again = StudioController(private_root=root).open(project)
    assert again.script == recovery_text and again.draft.source_text == source
    assert again.output_settings == fresh.output_settings
    with pytest.raises(ValueError, match='different saved project revision'):
        again.recover()


def test_managed_portable_rebind_keeps_saved_identity(tmp_path):
    root = tmp_path / 'original'
    root.mkdir()
    controller = StudioController(private_root=root)
    controller.new('Portable local text.')
    project = controller.save_in_library()
    original = project.read_bytes()
    relocated = tmp_path / 'relocated'
    shutil.copytree(root, relocated)
    new_path = relocated / project.relative_to(root)
    reopened = StudioController(private_root=relocated).open(new_path)
    assert reopened.output_dir == relocated / 'audio-projects' / reopened.project_id / 'audio'
    assert reopened._file_hash == sha256(original).hexdigest()
    assert not reopened.dirty
    reopened.save()
    assert json.loads(new_path.read_bytes())['output_dir'] == str(reopened.output_dir)
    assert project.read_bytes() == original


def test_save_as_detaches_managed_output(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    controller = StudioController(private_root=root)
    controller.new('Original local text.')
    controller.configure(output_options={'output_format': 'mp3', 'export_stems': True})
    project = controller.save_in_library()
    original = project.read_bytes()
    controller.edit_script('Independent derivative.')
    external = tmp_path / 'standalone.json'
    controller.save(external)
    assert controller.output_dir is None and not controller.dirty
    assert project.read_bytes() == original
    reopened = StudioController(private_root=root).open(external)
    assert reopened.output_dir is None
    assert reopened.script == 'Independent derivative.'
    assert reopened.draft.source_text == 'Original local text.'
    assert reopened.output_settings == {'output_format': 'mp3', 'export_stems': True}


@pytest.mark.parametrize('kind', ['project', 'recovery'])
@pytest.mark.parametrize('stop', [False, True], ids=['conflict', 'stop'])
def test_final_save_callback_keeps_newer_saved_document(tmp_path, monkeypatch, kind, stop):
    root = tmp_path / 'library'
    root.mkdir()
    controller = StudioController(private_root=root)
    source = 'Незмінне джерело.\r\nOriginal text.'
    controller.new(source, title='Збережений проєкт')
    controller.configure(output_options={'output_format': 'flac', 'sample_rate': 24000})
    project = controller.save_in_library()
    saved_project = project.read_bytes()
    if kind == 'recovery':
        controller.edit_script(source + '\r\nПопередня чернетка.')
        target = controller.save_recovery()
        save = controller.save_recovery
    else:
        target = project
        save = controller.save
    previous = target.read_bytes()
    value = json.loads(previous)
    document = value['project'] if kind == 'recovery' else value
    document['title'] = 'Новіша збережена версія'
    newer = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')
    assert previous != newer
    controller.edit_script(source + '\r\nНезбережене редагування.')
    old_hashes = (controller._file_hash, controller._recovery_hash)
    original_state = managed.ManagedProjects._state
    calls, ready, changed = 0, False, False

    def state(path):
        nonlocal calls, ready
        result = original_state(path)
        if path == target:
            calls += 1
            if calls == 2:
                ready = True
        return result

    def cancelled():
        nonlocal changed
        if ready and not changed:
            # Simulate the already saved document changing while a caller
            # callback runs. The current draft must not overwrite those bytes.
            target.write_bytes(newer)
            changed = True
        return stop and changed

    with monkeypatch.context() as scoped:
        scoped.setattr(managed.ManagedProjects, '_state', staticmethod(state))
        with pytest.raises(TimeoutError if stop else ValueError):
            save(cancelled=cancelled)
    assert changed and target.read_bytes() == newer
    assert (controller._file_hash, controller._recovery_hash) == old_hashes
    assert controller.dirty
    assert controller.draft.source_text == source
    assert not list(target.parent.glob('.studio-save-*'))
    if kind == 'recovery':
        assert project.read_bytes() == saved_project

    # A fresh ordinary controller opens the preserved newer state; a reviewed
    # retry can then save, and another reopen retains the retry and source.
    fresh = StudioController(private_root=root).open(project)
    if kind == 'recovery':
        fresh.recover()
    assert fresh.title == 'Новіша збережена версія'
    assert fresh.draft.source_text == source
    fresh.edit_script(source + '\r\nПеревірений повтор.')
    if kind == 'recovery':
        fresh.save_recovery()
    else:
        fresh.save()
    again = StudioController(private_root=root).open(project)
    if kind == 'recovery':
        again.recover()
        assert project.read_bytes() == saved_project
    assert again.script == fresh.script
    assert again.title == fresh.title
    assert again.draft.source_text == source
    assert again.output_settings == {'output_format': 'flac', 'sample_rate': 24000}
