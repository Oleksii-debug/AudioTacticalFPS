"""A restored asset graph must use the exact manifest-admitted Studio documents."""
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
ASSET = 'audio/assets/required.bin'
SCRIPT = '[output sample_rate=8000 stems=false]\n[sound "required.bin"]'
PLAIN = '[output sample_rate=8000 stems=false]\nPlain text.'


def _snapshot(tmp_path, owner):
    root = tmp_path / 'audio'
    root.mkdir()
    studio = StudioController(private_root=tmp_path / 'private')
    studio.new(SCRIPT if owner == 'project' else PLAIN, title='Portable', input_kind='script')
    studio.configure(output_dir=root)
    source = studio.save(tmp_path / 'studio.json')
    asset = root / 'assets' / 'required.bin'
    asset.parent.mkdir()
    with wave.open(str(asset), 'wb') as stream:
        stream.setparams((1, 2, 8000, 0, 'NONE', 'not compressed'))
        stream.writeframes(b'\x01\x00' * 40)
    if owner == 'recovery':
        studio.edit_script(SCRIPT)
        studio.save_recovery()
    archive = tmp_path / 'snapshot.zip'
    backup.backup_project(source, archive, project_dir=root,
                          include_cache=False, include_audio=False)
    return archive, source, asset


def _without_required_asset(original, target):
    with zipfile.ZipFile(original) as source:
        contents = {name: source.read(name) for name in source.namelist()}
    del contents[ASSET]
    manifest = json.loads(contents['manifest.json'])
    manifest['files'] = [row for row in manifest['files'] if row['path'] != ASSET]
    manifest['total_bytes'] = sum(row['size'] for row in manifest['files'])
    contents['manifest.json'] = backup._json(manifest)
    with zipfile.ZipFile(target, 'w') as archive:
        for name, data in contents.items():
            archive.writestr(name, data)
    return contents


def _alternate_payload(data, owner):
    value = json.loads(data)
    project = value if owner == 'project' else value['project']
    # The sound syntax remains valid document text but is not an asset reference
    # when interpreted as literal narration. No editing of the draft schema.
    assert project['input_kind'] == 'script'
    project['input_kind'] = 'narration'
    return backup._json(value)


@pytest.mark.parametrize('owner', ['project', 'recovery'])
@pytest.mark.parametrize('mutation', ['unbound-read', 'all-reads'])
def test_missing_asset_cannot_be_hidden_by_transient_metadata(tmp_path, monkeypatch, owner, mutation):
    original, source, asset = _snapshot(tmp_path, owner)
    forged = tmp_path / 'forged.zip'
    contents = _without_required_asset(original, forged)
    name = PROJECT if owner == 'project' else RECOVERY
    expected = contents[name]
    alternate = _alternate_payload(expected, owner)
    target = tmp_path / 'restore'
    real = backup._read_json
    reads = []

    def swapped(path, **kwargs):
        path = Path(path)
        if path.name != Path(name).name or not any(p.name.startswith('.audio-restore-') for p in path.parents):
            return real(path, **kwargs)
        reads.append(kwargs.get('expected_sha256'))
        if mutation == 'unbound-read' and kwargs.get('expected_sha256') is not None:
            return real(path, **kwargs)
        path.write_bytes(alternate)
        try:
            return real(path, **kwargs)
        finally:
            path.write_bytes(expected)

    monkeypatch.setattr(backup, '_read_json', swapped)
    before = {path: path.read_bytes() for path in (original, source, asset, forged)}
    with pytest.raises(ValueError):
        backup.restore_project(forged, target)
    assert reads and not target.exists()
    assert not list(tmp_path.glob('.audio-restore-*'))
    assert all(path.read_bytes() == raw for path, raw in before.items())


@pytest.mark.parametrize('owner', ['project', 'recovery'])
def test_restore_admits_each_document_once_and_relocates_exact_content(tmp_path, monkeypatch, owner):
    original, source, asset = _snapshot(tmp_path, owner)
    real = backup._read_json
    reads = []

    def observed(path, **kwargs):
        path = Path(path)
        if any(p.name.startswith('.audio-restore-') for p in path.parents):
            reads.append((path.name, kwargs.get('expected_sha256')))
        return real(path, **kwargs)

    monkeypatch.setattr(backup, '_read_json', observed)
    with zipfile.ZipFile(original) as archive:
        admitted = {Path(name).name: hashlib.sha256(archive.read(name)).hexdigest()
                    for name in (PROJECT, RECOVERY) if name in archive.namelist()}
    restored = backup.restore_project(original, tmp_path / 'restore')
    assert reads == list(admitted.items())
    reopened = StudioController(private_root=tmp_path / 'other-private').open(restored['project_file'])
    if owner == 'recovery':
        reopened.recover()
    assert reopened.script == SCRIPT
    assert (Path(restored['project_dir']) / 'assets' / 'required.bin').read_bytes() == asset.read_bytes()


def test_restore_refuses_unmanifested_recovery_even_when_it_is_valid(tmp_path):
    original, source, asset = _snapshot(tmp_path, 'project')
    target = tmp_path / 'restore'
    inserted = False

    def after_extraction(_):
        nonlocal inserted
        stage = next(tmp_path.glob('.audio-restore-*')) / 'project'
        project = stage / PROJECT
        if not project.exists() or inserted:
            return
        raw = project.read_bytes()
        value = json.loads(raw)
        recovery = {'kind': 'audio-studio-recovery', 'version': 1,
                    'project_id': value['project_id'], 'base_sha256': hashlib.sha256(raw).hexdigest(),
                    'project': value}
        (stage / RECOVERY).write_bytes(backup._json(recovery))
        inserted = True

    with pytest.raises(ValueError, match='Unexpected recovery draft'):
        backup.restore_project(original, target, on_status=after_extraction)
    assert inserted and not target.exists()
    assert not list(tmp_path.glob('.audio-restore-*'))
