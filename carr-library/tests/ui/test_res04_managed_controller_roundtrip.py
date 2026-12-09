"""Local managed Studio lifecycle with real project JSON and immutable source."""
from hashlib import sha256
import json
from pathlib import Path
import shutil

import pytest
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
