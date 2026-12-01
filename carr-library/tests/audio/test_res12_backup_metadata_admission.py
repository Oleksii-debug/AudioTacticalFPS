"""The snapshot's metadata, validated asset graph and archived bytes share one admission."""
import hashlib
import json
from pathlib import Path
import wave
import zipfile

import pytest

from carr_library.audio import backup
from carr_library.ui.audio_studio import StudioController

PROJECT = 'studio/project.json'
RECOVERY = 'studio/project.json.recovery.json'
SCRIPT = '[output sample_rate=8000 stems=false]\n[sound "required.bin"]'


def _fixture(tmp_path, *, recovery=True):
    root = tmp_path / 'audio'
    root.mkdir()
    studio = StudioController(private_root=tmp_path / 'private')
    studio.new(SCRIPT, title='Saved project', input_kind='script')
    studio.configure(output_dir=root)
    source = studio.save(tmp_path / 'studio.json')
    asset = root / 'assets' / 'required.bin'
    asset.parent.mkdir()
    with wave.open(str(asset), 'wb') as stream:
        stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x01\x00' * 40)
    draft = None
    if recovery:
        studio.draft.replace_literal('required.bin', 'required.bin')
        draft = Path(studio.save_recovery())
        value = json.loads(draft.read_bytes())
        value['project']['title'] = 'Recovery admitted'
        draft.write_bytes(backup._json(value))
    return root, source, asset, draft


@pytest.mark.parametrize('replacement', ['in-place', 'atomic'])
def test_recovery_changed_after_asset_admission_is_not_silently_snapshotted(tmp_path, monkeypatch, replacement):
    root, source, asset, draft = _fixture(tmp_path)
    original = {source: source.read_bytes(), asset: asset.read_bytes()}
    before = draft.read_bytes()
    value = json.loads(before)
    value['project']['title'] = 'Recovery modified'
    changed = backup._json(value)
    assert changed != before and len(changed) == len(before)
    references = backup._asset_references
    alterations = []

    def modify_after_validation(project, **kwargs):
        result = references(project, **kwargs)
        if project['title'] == 'Recovery admitted' and not alterations:
            if replacement == 'atomic':
                stage = tmp_path / 'replacement.json'
                stage.write_bytes(changed)
                stage.replace(draft)
            else:
                draft.write_bytes(changed)
            alterations.append(True)
        return result

    monkeypatch.setattr(backup, '_asset_references', modify_after_validation)
    target = tmp_path / 'snapshot.zip'
    with pytest.raises((ValueError, RuntimeError), match='metadata changed|Metadata changed'):
        backup.backup_project(source, target, project_dir=root)
    assert alterations == [True] and not target.exists()
    assert not list(tmp_path.glob('.audio-snapshot-*'))
    assert draft.read_bytes() == changed
    assert all(path.read_bytes() == raw for path, raw in original.items())
    # A fresh user-requested snapshot of the now-idle revision is valid.
    backup.backup_project(source, target, project_dir=root)
    with zipfile.ZipFile(target) as archive:
        assert archive.read(RECOVERY) == changed


@pytest.mark.parametrize('recovery', [False, True])
def test_snapshot_decodes_each_metadata_document_once_and_archives_exact_bytes(tmp_path, monkeypatch, recovery):
    root, source, asset, draft = _fixture(tmp_path, recovery=recovery)
    expected = {PROJECT: source.read_bytes(), 'audio/assets/required.bin': asset.read_bytes()}
    if recovery:
        expected[RECOVERY] = draft.read_bytes()
    studio = backup._studio
    observed = []

    def admit(project):
        result = studio(project)
        observed.append(result['title'])
        return result

    monkeypatch.setattr(backup, '_studio', admit)
    target = tmp_path / 'snapshot.zip'
    backup.backup_project(source, target, project_dir=root)
    assert observed == (['Saved project', 'Recovery admitted'] if recovery else ['Saved project'])
    with zipfile.ZipFile(target) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        assert {item['path'] for item in manifest['files']} == set(expected)
        for record in manifest['files']:
            raw = archive.read(record['path'])
            assert raw == expected[record['path']]
            assert record['size'] == len(raw)
            assert record['sha256'] == hashlib.sha256(raw).hexdigest()
    result = backup.restore_project(target, tmp_path / 'restored')
    reopened = StudioController(private_root=tmp_path / 'restored-private').open(result['project_file'])
    assert reopened.script == SCRIPT
    assert (Path(result['project_dir']) / 'assets' / 'required.bin').read_bytes() == asset.read_bytes()
