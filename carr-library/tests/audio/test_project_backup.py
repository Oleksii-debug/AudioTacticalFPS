"""Verified project portability, hostile archives and checkpoint resumption."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import subprocess
import sys
import wave
import zipfile

import pytest

from carr_library.audio.backup import backup_project, restore_project
from carr_library.audio.jobs import RenderCancelled, project_lock
from carr_library.ui.audio_studio import StudioController


@pytest.fixture
def project(tmp_path):
    root = tmp_path / 'audio'
    root.mkdir()
    controller = StudioController(private_root=tmp_path / 'private')
    controller.new('Оригінал.\r\nSecond line.', title='Portable audio')
    controller.configure(output_dir=root)
    file = tmp_path / 'studio.json'
    controller.save(file)
    return controller, file, root


def _rewrite(source, destination, *, transform=None, extras=()):
    with zipfile.ZipFile(source) as incoming, zipfile.ZipFile(destination, 'w') as output:
        for info in incoming.infolist():
            data = incoming.read(info)
            name, data = transform(info.filename, data) if transform else (info.filename, data)
            output.writestr(name, data)
        for name, data in extras:
            output.writestr(name, data)


def test_snapshot_roundtrip_relocates_settings_and_recovery_with_exact_source(project, tmp_path):
    controller, file, root = project
    controller.draft.replace_literal('Оригінал', 'Оригіна́л')
    controller.save_recovery()
    cache = root / 'cache'
    cache.mkdir()
    (cache / ('a' * 64 + '.wav')).write_bytes(b'Synthetic sealed audio bytes')
    (cache / ('a' * 64 + '.mid')).write_bytes(b'Synthetic MIDI bytes')
    (cache / ('a' * 64 + '.music.json')).write_text('{"source":"procedural"}', encoding='utf-8')
    (root / 'api-connections.json').write_text('PRIVATE PROVIDER SETTINGS', encoding='utf-8')
    (root / 'secret-key.txt').write_text('PRIVATE TEST KEY', encoding='utf-8')
    (root / 'helper.py').write_text('raise RuntimeError()', encoding='utf-8')
    original_project = file.read_bytes()
    timestamp = 1_660_000_000_000_000_000
    os.utime(file, ns=(timestamp, timestamp))
    snapshot = tmp_path / 'проект.zip'
    result = backup_project(file, snapshot, project_dir=root)
    with zipfile.ZipFile(snapshot) as archive:
        assert all('api-connections' not in name and 'secret' not in name and 'helper' not in name for name in archive.namelist())
        assert 'audio/cache/' + 'a' * 64 + '.mid' in archive.namelist()
    restored = restore_project(snapshot, tmp_path / 'відновлений')
    reopened = StudioController(private_root=tmp_path / 'other-private')
    reopened.open(restored['project_file'])
    assert reopened.draft.source_text == 'Оригінал.\r\nSecond line.'
    assert reopened.output_dir == Path(restored['project_dir'])
    assert reopened.script == reopened.draft.source_text
    reopened.recover()
    assert reopened.script == 'Оригіна́л.\r\nSecond line.'
    assert reopened.output_dir == Path(restored['project_dir'])
    assert file.read_bytes() == original_project
    assert restored['recovery_relocated'] is True and result['files'] == 5


def test_snapshot_and_restore_flush_only_writable_owned_files(project, tmp_path, monkeypatch):
    """Windows rejects fsync on read-only handles; reproduce that on every OS."""
    _, file, root = project
    opened, synced = {}, []
    real_open, real_sync = Path.open, os.fsync
    def track_open(path, *args, **kwargs):
        stream = real_open(path, *args, **kwargs)
        opened[stream.fileno()] = stream
        return stream
    def windows_sync(descriptor):
        stream = opened.get(descriptor)
        if stream is not None and not stream.closed:
            if not stream.writable():
                raise OSError(9, 'Windows cannot flush a read-only file handle')
            synced.append(Path(stream.name).name)
        return real_sync(descriptor)
    monkeypatch.setattr(Path, 'open', track_open)
    monkeypatch.setattr(os, 'fsync', windows_sync)
    snapshot = tmp_path / 'snapshot.zip'
    backup_project(file, snapshot, project_dir=root)
    restored = restore_project(snapshot, tmp_path / 'restored')
    assert any(name.startswith('.audio-snapshot-') for name in synced)
    assert 'project.json' in synced and 'restore-manifest.json' in synced
    assert Path(restored['project_file']).is_file()


def test_snapshot_sync_failure_does_not_publish_or_get_ignored(project, tmp_path, monkeypatch):
    _, file, root = project
    def fail_sync(descriptor):
        raise OSError('disk flush failed')
    monkeypatch.setattr(os, 'fsync', fail_sync)
    target = tmp_path / 'snapshot.zip'
    with pytest.raises(OSError, match='disk flush failed'):
        backup_project(file, target, project_dir=root)
    assert not target.exists()
    assert not tuple(tmp_path.glob('.audio-snapshot-*'))

def test_saved_reading_handoff_and_original_file_protection_survive_audio_restore(tmp_path):
    from carr_library.reader.narration import NarrationStore, import_text
    from carr_library.ui.narration_editor import NarrationController

    private = tmp_path / 'library'
    private.mkdir()
    source = tmp_path / 'original.txt'
    original = b'\xef\xbb\xbf# Heading\r\n[pause 2]\r\nDate: 2026-11-26\r\n'
    source.write_bytes(original)
    reading = NarrationController(NarrationStore(private), import_text(source))
    reading.set_text(reading.pending_text + 'Explicit reading derivative.\r\n')
    studio = reading.prepare_audio_studio()
    reference = dict(studio.source_reference)
    saved_reading = reading.store.load(reading.project.id)
    output = tmp_path / 'audio'
    output.mkdir()
    studio.configure(output_dir=output)
    project = tmp_path / 'studio.json'
    studio.save(project)
    studio.edit_script(studio.script + 'Audio recovery draft.\r\n')
    studio.save_recovery()
    snapshot = tmp_path / 'snapshot.zip'
    backup_project(project, snapshot, project_dir=output)
    restored = restore_project(snapshot, tmp_path / 'restored')
    reopened = StudioController(private_root=private).open(restored['project_file'])
    assert reopened.source_reference == reference
    assert reopened.draft.source_text == original.decode('utf-8-sig')
    assert reopened.script == reading.project.current_text
    reopened.recover()
    assert reopened.source_reference == reference
    assert reopened.script.endswith('Audio recovery draft.\r\n')
    for operation in (reopened.save, reopened.export_reading_copy):
        with pytest.raises(ValueError, match='original source file is immutable'):
            operation(source, overwrite=True)
    assert source.read_bytes() == original
    assert reading.store.load(reading.project.id) == saved_reading


def test_reading_reference_unknown_fields_and_changed_original_are_not_snapshotted(tmp_path):
    from carr_library.reader.narration import NarrationStore, new_project
    from carr_library.ui.narration_editor import NarrationController

    private = tmp_path / 'library'
    private.mkdir()
    reading = NarrationController(NarrationStore(private), new_project('Original'))
    studio = reading.prepare_audio_studio()
    output = tmp_path / 'audio'
    output.mkdir()
    studio.configure(output_dir=output)
    project = tmp_path / 'studio.json'
    studio.save(project)
    original = json.loads(project.read_bytes())
    for index, (key, value) in enumerate((('api_key', 'SYNTHETIC MUST NOT EXPORT'),
                                         ('original_sha256', '0' * 64))):
        candidate = json.loads(json.dumps(original))
        candidate['source_reference'][key] = value
        project.write_text(json.dumps(candidate), encoding='utf-8')
        target = tmp_path / f'rejected-{index}.zip'
        with pytest.raises(ValueError, match='reading-copy'):
            backup_project(project, target, project_dir=output)
        assert not target.exists()


def test_snapshot_never_overwrites_and_busy_project_cannot_be_snapshotted(project, tmp_path):
    controller, file, root = project
    snapshot = tmp_path / 'backup.zip'
    with project_lock(root):
        with pytest.raises(RuntimeError, match='render'):
            backup_project(file, snapshot, project_dir=root)
    assert not snapshot.exists()
    backup_project(file, snapshot, project_dir=root)
    before = snapshot.read_bytes()
    with pytest.raises(FileExistsError):
        backup_project(file, snapshot, project_dir=root)
    existing = tmp_path / 'existing'
    existing.mkdir()
    with pytest.raises(FileExistsError):
        restore_project(snapshot, existing)
    assert snapshot.read_bytes() == before and list(existing.iterdir()) == []


def test_checksums_and_unknown_archive_extras_reject_before_publication(project, tmp_path):
    _, file, root = project
    snapshot = tmp_path / 'backup.zip'
    backup_project(file, snapshot, project_dir=root)
    corrupt = tmp_path / 'corrupt.zip'
    def damage(name, data):
        return name, data.replace(b'Portable audio', b'Corrupt! audio') if name == 'studio/project.json' else data
    _rewrite(snapshot, corrupt, transform=damage)
    with pytest.raises(ValueError, match='integrity'):
        restore_project(corrupt, tmp_path / 'bad-restore')
    extra = tmp_path / 'extra.zip'
    _rewrite(snapshot, extra, extras=(('untrusted.py', b'print(1)'),))
    with pytest.raises(ValueError, match='contents'):
        restore_project(extra, tmp_path / 'extra-restore')
    assert not (tmp_path / 'bad-restore').exists()
    assert not (tmp_path / 'extra-restore').exists()
    assert not list(tmp_path.glob('.audio-restore-*'))


@pytest.mark.parametrize('name', ['../escape.txt', '/tmp/escape', 'audio/assets/CON.wav',
                                 'audio/assets/file.wav:stream', 'audio/assets/sub\\evil.wav'])
def test_traversal_windows_devices_streams_and_noncanonical_members_rejected(project, tmp_path, name):
    _, file, root = project
    snapshot = tmp_path / 'backup.zip'
    backup_project(file, snapshot, project_dir=root)
    forged = tmp_path / 'forged.zip'
    def changed(original, data):
        if original == 'manifest.json':
            manifest = json.loads(data)
            manifest['files'][0]['path'] = name
            return original, json.dumps(manifest).encode()
        return name, data
    _rewrite(snapshot, forged, transform=changed)
    with pytest.raises(ValueError):
        restore_project(forged, tmp_path / 'restored')
    assert not (tmp_path / 'restored').exists()


def test_linked_archive_member_and_linked_source_rejected(project, tmp_path):
    _, file, root = project
    cache = root / 'cache'
    cache.mkdir()
    secret = tmp_path / 'secret.txt'
    secret.write_text('Private data', encoding='utf-8')
    link = cache / ('b' * 64 + '.wav')
    try:
        link.symlink_to(secret)
    except OSError:
        pytest.skip('Symbolic links unavailable on this platform')
    with pytest.raises(ValueError, match='links'):
        backup_project(file, tmp_path / 'bad.zip', project_dir=root)
    link.unlink()
    snapshot = tmp_path / 'good.zip'
    backup_project(file, snapshot, project_dir=root)
    bad = tmp_path / 'link.zip'
    with zipfile.ZipFile(snapshot) as source, zipfile.ZipFile(bad, 'w') as output:
        for info in source.infolist():
            data = source.read(info)
            if info.filename == 'studio/project.json':
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
            output.writestr(info, data)
    with pytest.raises(ValueError, match='Linked'):
        restore_project(bad, tmp_path / 'restored')


def test_budget_cancellation_and_concurrent_source_edit_leave_no_published_snapshot(project, tmp_path):
    controller, file, root = project
    with pytest.raises(ValueError, match='byte budget'):
        backup_project(file, tmp_path / 'small.zip', project_dir=root, byte_budget=1)
    with pytest.raises(RenderCancelled):
        backup_project(file, tmp_path / 'cancel.zip', project_dir=root, cancelled=lambda: True)
    def mutate(_):
        controller.edit_script('Changed while backing up')
        controller.save()
    with pytest.raises(ValueError, match='changed during'):
        backup_project(file, tmp_path / 'changed.zip', project_dir=root, on_status=mutate)
    assert not (tmp_path / 'changed.zip').exists()
    assert not list(tmp_path.glob('.audio-snapshot-*'))


def test_restore_cancellation_and_budgets_are_checked_before_final_directory(project, tmp_path):
    _, file, root = project
    snapshot = tmp_path / 'backup.zip'
    backup_project(file, snapshot, project_dir=root)
    with pytest.raises(ValueError, match='byte budget'):
        restore_project(snapshot, tmp_path / 'small', byte_budget=1)
    stopped = []
    with pytest.raises(RenderCancelled):
        restore_project(snapshot, tmp_path / 'cancelled', on_status=lambda message: stopped.append(True),
                        cancelled=lambda: bool(stopped))
    assert not (tmp_path / 'cancelled').exists()
    assert not list(tmp_path.glob('.audio-restore-*'))


def test_snapshot_after_real_render_restores_checked_outputs_without_new_synthesis(tmp_path):
    from carr_library.audio.production import render_project, parse_script
    ffmpeg = shutil.which('ffmpeg')
    if not ffmpeg:
        pytest.skip('FFmpeg is required for the streaming render portability test.')
    class FixtureEngine:
        def __init__(self):
            self.calls = 0
        def cache_identity(self, voice):
            return {'fixture': 'backup-synthetic-wave-v1', 'voice': voice}
        def synthesize(self, text, output, **kwargs):
            self.calls += 1
            with wave.open(str(output), 'wb') as audio:
                audio.setparams((1, 2, 8000, 800, 'NONE', 'not compressed'))
                audio.writeframes(b''.join(struct.pack('<h', 3000 if index % 20 < 10 else -3000) for index in range(800)))
            return output
    engine = FixtureEngine()
    root = tmp_path / 'audio'
    root.mkdir()
    script = '[output sample_rate=8000 stems=false]\n# Part one\nNarrator: Exact text.\n[pause 0.1]'
    plan = parse_script(script, voice='fixture:local')
    before = render_project(plan, root, engine=engine, ffmpeg=Path(ffmpeg))
    digest = hashlib.sha256(Path(before['output']).read_bytes()).hexdigest()
    assert engine.calls == 1
    controller = StudioController(private_root=tmp_path / 'private')
    controller.new(script)
    controller.configure(voice='fixture:local', output_dir=root)
    file = tmp_path / 'studio.json'
    controller.save(file)
    snapshot = tmp_path / 'snapshot.zip'
    backup_project(file, snapshot, project_dir=root)
    restored = restore_project(snapshot, tmp_path / 'restored')
    after = render_project(plan, Path(restored['project_dir']), engine=engine, ffmpeg=Path(ffmpeg))
    assert engine.calls == 1
    assert hashlib.sha256(Path(after['output']).read_bytes()).hexdigest() == digest
    assert after['frames'] == before['frames']
    assert Path(after['output']).is_relative_to(Path(restored['project_dir']))


@pytest.mark.parametrize('operation', ['backup', 'restore'])
def test_real_process_crash_after_publication_leaves_one_complete_independent_snapshot(
        project, tmp_path, operation):
    import carr_library.audio.backup as module
    controller, file, root = project
    snapshot = tmp_path / 'source.zip'
    backup_project(file, snapshot, project_dir=root)
    destination = tmp_path / ('published.zip' if operation == 'backup' else 'restored')
    environment = os.environ.copy()
    environment['PYTHONPATH'] = str(Path(module.__file__).resolve().parents[2])
    child = '''
import os, sys
import carr_library.audio.backup as module
publish = module.publish_noreplace
def crash_after_move(source, destination, **kwargs):
    publish(source, destination, **kwargs)
    os._exit(43)
module.publish_noreplace = crash_after_move
if sys.argv[1] == 'backup':
    module.backup_project(sys.argv[2], sys.argv[3], project_dir=sys.argv[4])
else:
    module.restore_project(sys.argv[2], sys.argv[3])
'''
    completed = subprocess.run([sys.executable, '-c', child, operation,
        str(file if operation == 'backup' else snapshot), str(destination), str(root)],
        env=environment, capture_output=True, timeout=20)
    assert completed.returncode == 43, completed.stderr.decode('utf-8', 'replace')
    if operation == 'backup':
        assert destination.stat().st_nlink == 1
        recovered = restore_project(destination, tmp_path / 'checked')
    else:
        recovered = {'project_file': destination / 'project' / 'studio' / 'project.json'}
    reopened = StudioController(private_root=tmp_path / 'private-reopened')
    reopened.open(recovered['project_file'])
    assert reopened.draft.source_text == controller.draft.source_text
    assert reopened.project_id == controller.project_id
    assert Path(recovered['project_file']).stat().st_nlink == 1


@pytest.mark.parametrize('operation', ['backup', 'restore'])
def test_destination_appearing_during_copy_is_never_replaced(project, tmp_path, operation):
    _, file, root = project
    snapshot = tmp_path / 'source.zip'
    backup_project(file, snapshot, project_dir=root)
    destination = tmp_path / ('existing.zip' if operation == 'backup' else 'existing-directory')
    def concurrent_writer(_):
        if destination.exists():
            return
        if operation == 'backup':
            destination.write_bytes(b'Another operation owns this file')
        else:
            destination.mkdir()
            (destination / 'keep.txt').write_text('Other work', encoding='utf-8')
    with pytest.raises(FileExistsError):
        if operation == 'backup':
            backup_project(file, destination, project_dir=root, on_status=concurrent_writer)
        else:
            restore_project(snapshot, destination, on_status=concurrent_writer)
    if operation == 'backup':
        assert destination.read_bytes() == b'Another operation owns this file'
    else:
        assert list(destination.iterdir()) == [destination / 'keep.txt']
        assert (destination / 'keep.txt').read_text(encoding='utf-8') == 'Other work'


@pytest.mark.parametrize('kind', ['project', 'asset', 'snapshot'])
def test_hardlinked_snapshot_inputs_are_rejected(project, tmp_path, kind):
    _, file, root = project
    if kind == 'snapshot':
        source = tmp_path / 'snapshot.zip'
        backup_project(file, source, project_dir=root)
    elif kind == 'asset':
        assets = root / 'assets'
        assets.mkdir()
        source = assets / 'linked.wav'
        source.write_bytes(b'Outside-owned bytes must not enter a portable snapshot')
    else:
        source = file
    os.link(source, tmp_path / 'outside-alias')
    with pytest.raises(ValueError, match='hard links'):
        if kind == 'snapshot':
            restore_project(source, tmp_path / 'not-restored')
        else:
            backup_project(file, tmp_path / 'not-published.zip', project_dir=root)
    assert not (tmp_path / 'not-published.zip').exists()
    assert not (tmp_path / 'not-restored').exists()


def test_snapshot_uses_shared_local_drive_guard_before_reading(project, tmp_path, monkeypatch):
    import carr_library.audio.backup as module
    _, file, root = project
    calls = []
    def remote_drive(path):
        calls.append(path)
        raise ValueError('Mapped network drives are not local audio destinations')
    monkeypatch.setattr(module, 'checked_directory', remote_drive)
    with pytest.raises(ValueError, match='Mapped network'):
        backup_project(file, tmp_path / 'never.zip', project_dir=root)
    assert calls == [file.parent] and not (tmp_path / 'never.zip').exists()


@pytest.mark.parametrize('strict', [False, True])
def test_pre_cancelled_input_admission_never_reads_project(project, monkeypatch, strict):
    from carr_library.audio import backup
    _, file, root = project
    monkeypatch.setattr(backup, '_read_json',
                        lambda *a, **k: pytest.fail('project read after Stop'))
    with pytest.raises(RenderCancelled):
        backup.input_assets(file, root, strict=strict, cancelled=lambda: True)


@pytest.mark.parametrize('route', ['backup', 'restore'])
def test_stop_at_historical_queue_boundary_retains_audio_contract(project, tmp_path, monkeypatch, route):
    from carr_library.audio import legacy_playlist_state
    _, file, root = project
    original = file.read_bytes()
    source = tmp_path / 'snapshot.zip'
    backup_project(file, source, project_dir=root)
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    stopped = False
    actual = legacy_playlist_state.provenance_assets
    def observe(*args, **kwargs):
        nonlocal stopped
        stopped = True
        return actual(*args, **kwargs)
    monkeypatch.setattr(legacy_playlist_state, 'provenance_assets', observe)
    target = tmp_path / 'cancelled'
    with pytest.raises(RenderCancelled):
        if route == 'backup':
            backup_project(file, target, project_dir=root, cancelled=lambda: stopped)
        else:
            restore_project(source, target, cancelled=lambda: stopped)
    assert stopped and not target.exists()
    assert file.read_bytes() == original
    assert hashlib.sha256(source.read_bytes()).hexdigest() == digest
    assert not list(tmp_path.glob('.audio-restore-*'))
    assert not list(tmp_path.glob('.audio-snapshot-*'))


@pytest.mark.parametrize('strict', [False, True])
def test_stop_after_reference_admission_without_output_root(project, monkeypatch, strict):
    from carr_library.audio import backup
    _, file, _ = project
    stopped = False
    original = backup._asset_references
    def observe(*args, **kwargs):
        nonlocal stopped
        result = original(*args, **kwargs)
        stopped = True
        return result
    monkeypatch.setattr(backup, '_asset_references', observe)
    with pytest.raises(RenderCancelled):
        backup.input_assets(file, None, strict=strict, cancelled=lambda: stopped)
    assert stopped


@pytest.mark.parametrize('strict', [False, True])
@pytest.mark.parametrize('assets_present', [False, True])
def test_stop_after_empty_queue_admission_cannot_acknowledge_inventory(
        project, monkeypatch, strict, assets_present):
    from carr_library.audio import backup, playlist
    _, file, root = project
    if assets_present:
        (root / 'assets').mkdir(exist_ok=True)
    stopped = False
    original = playlist.inspect_queue
    def observe(*args, **kwargs):
        nonlocal stopped
        result = original(*args, **kwargs)
        stopped = True
        return result
    monkeypatch.setattr(playlist, 'inspect_queue', observe)
    with pytest.raises(RenderCancelled):
        backup.input_assets(file, root, strict=strict, cancelled=lambda: stopped)
    assert stopped
