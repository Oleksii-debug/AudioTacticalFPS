"""Complete passive backup of prepared PCM and consent provenance.

No restored record activates a runtime. Machine-local admission is deliberately
outside this portable namespace; the runtime owner's tests cover its deny epochs.
"""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import wave

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import voice_references as references
from carr_library import voice_reference_backup as state
from carr_library import library_backup as backup
from carr_library.durable_state import encode
from carr_library.ingest.restore import RestoreError

PACKAGE = {'engine': 'holos', 'id': 'reviewed-speaker', 'version': '1.0.0',
           'manifest_sha256': 'a' * 64}


@pytest.fixture
def reference_library(tmp_path, monkeypatch):
    from carr_library.audio import voice_runtime_guard
    monkeypatch.setattr(references, '_now',
        lambda: datetime(2026, 11, 28, 12, 0, tzinfo=timezone.utc))
    monkeypatch.setattr(voice_runtime_guard, '_state_home',
        lambda: references.checked_directory(tmp_path / 'machine-admission', create=True))
    app = LibraryApp(tmp_path / 'library')
    service = references.VoiceReferenceService(app.root)
    source = tmp_path / 'selected-reference.wav'
    with wave.open(str(source), 'wb') as output:
        output.setparams((1, 2, 16000, 0, 'NONE', 'not compressed'))
        output.writeframes(b'\x01\x00' * 160)
    consent = {'speaker': 'Synthetic reference owner', 'authority': 'self',
        'rights_basis': 'Explicit permission for this synthetic fixture only.',
        'uses': ['prepare', 'synthesize', 'export'], 'attested': True,
        'issued_utc': '2026-11-28T11:00:00Z', 'expires_utc': None}
    row = service.prepare_import(source, name='Prepared reference', consent=consent,
                                 threshold_dbfs=-40, minimum_seconds=.002)
    return app, service, row, source


def bind(service, row):
    with service.authorization(row['id'], 'bind', expected_sha256=row['document_sha256'],
                               package=PACKAGE, writing=True) as grant:
        return grant.bind_package(package=PACKAGE, profile_id='b' * 32,
            runtime_manifest_sha256='c' * 64, runtime_root_sha256='d' * 64)


def exact_state(root):
    return {path.relative_to(root).as_posix(): path.read_bytes()
            for path in state.state_paths(root)}


@pytest.mark.parametrize('lifecycle', ['prepared', 'bound', 'revoked', 'deleted'])
def test_actual_backup_restore_and_rebackup_preserve_only_passive_reference_state(
        reference_library, tmp_path, monkeypatch, lifecycle):
    from carr_library.runtime_settings import EngineProfileStore
    from carr_library.audio.recording import RecordingService
    from carr_library.audio import player
    app, service, row, source = reference_library
    if lifecycle == 'bound':
        row = bind(service, row)
    elif lifecycle in ('revoked', 'deleted'):
        row = service.request_revocation(row['id'], expected_sha256=row['document_sha256'],
                                         reason='Keep passive history only')
        if lifecycle == 'deleted':
            row = service.delete_reference(row['id'], expected_sha256=row['document_sha256'])
    before = exact_state(app.root)
    original = source.read_bytes()
    def forbidden(*args, **kwargs):
        pytest.fail('Portable reference validation must not activate engines, devices or playback.')
    monkeypatch.setattr(EngineProfileStore, 'admit', forbidden)
    monkeypatch.setattr(RecordingService, '_runtime', forbidden)
    monkeypatch.setattr(player, 'WavePlayer', forbidden)
    snapshot = tmp_path / 'snapshot'
    receipt = app.backup(snapshot)
    backup.verify_backup(snapshot, receipt)
    manifest = json.loads((snapshot / backup.MANIFEST).read_bytes())
    selected = {item['path'] for item in manifest['sidecars'] if state.state_path(item['path'])}
    assert selected == set(before)
    assert not any('admission' in item['path'] or item['path'].endswith('.lock')
                   for item in manifest['sidecars'])
    root = backup.restore_backup(snapshot, tmp_path / 'restored', receipt)
    assert exact_state(root) == before
    restored = references.VoiceReferenceService(root)
    current = restored.get(row['id'])
    assert current['document_sha256'] == row['document_sha256']
    assert current['status'] == row['status']
    assert current['runtime_admission'] == 'NOT_CHECKED'
    assert current['cloning_quality'] == 'NOT_QUALIFIED'
    assert current['package_binding'] == row['package_binding']
    assert source.read_bytes() == original
    # A trusted pointer to the original root cannot authorize a new restored root.
    with pytest.raises(ValueError, match='identity changed'):
        references.validate_authorization_snapshot(root, row['id'], row['document_sha256'],
            action='synthesize', package=PACKAGE, expected_root_identity=service.root_identity)
    again = LibraryApp(root).backup(tmp_path / 'again')
    backup.verify_backup(tmp_path / 'again', again)
    if lifecycle == 'deleted':
        assert len(before) == 1
        assert current['consent'] is current['origin'] is current['inspection'] is None
    else:
        assert len(before) == 2
        assert Path(current['path']).read_bytes() == original


def test_old_backup_cannot_overwrite_the_same_existing_revoked_library(reference_library, tmp_path):
    app, service, row, _ = reference_library
    snapshot = tmp_path / 'snapshot'
    receipt = app.backup(snapshot)
    revoked = service.request_revocation(row['id'], expected_sha256=row['document_sha256'],
                                         reason='Withdraw after this historical snapshot')
    current_bytes = exact_state(app.root)
    with pytest.raises(FileExistsError):
        backup.restore_backup(snapshot, app.root, receipt)
    assert exact_state(app.root) == current_bytes
    assert service.get(row['id'])['document_sha256'] == revoked['document_sha256']
    assert service.get(row['id'])['status'] == 'REVOKED'


def test_current_authorization_lock_refuses_snapshot_until_the_same_use_has_ended(reference_library, tmp_path):
    app, service, row, _ = reference_library
    with service.authorization(row['id'], 'preview', expected_sha256=row['document_sha256'],
                               package=None):
        with pytest.raises(RestoreError, match='Voice references or consent are in use'):
            app.backup(tmp_path / 'busy')
    assert not (tmp_path / 'busy').exists()
    receipt = app.backup(tmp_path / 'idle')
    backup.verify_backup(tmp_path / 'idle', receipt)


@pytest.mark.parametrize('damage', ['unknown', 'schema', 'consent', 'missing-pcm', 'changed-pcm', 'hardlink'])
def test_unknown_or_damaged_reference_state_is_refused_by_complete_backup(
        reference_library, tmp_path, damage):
    app, service, row, _ = reference_library
    directory = service.directory / row['id']
    document = directory / 'review.json'
    if damage == 'unknown':
        (directory / 'private-unregistered.txt').write_bytes(b'Unregistered bytes must remain visible.')
    elif damage in ('schema', 'consent'):
        value = json.loads(document.read_bytes())
        if damage == 'schema':
            value['schema'] = 'foreign-voice-authority/99'
        else:
            value['consent']['attested'] = False
        document.write_bytes(encode(value))
    elif damage == 'missing-pcm':
        Path(row['path']).unlink()
    elif damage == 'changed-pcm':
        raw = bytearray(Path(row['path']).read_bytes())
        raw[-1] ^= 1
        Path(row['path']).write_bytes(raw)
    else:
        os.link(document, tmp_path / 'outside-metadata-alias')
    with pytest.raises((ValueError, RestoreError)):
        app.backup(tmp_path / 'refused')
    assert not (tmp_path / 'refused').exists()


def test_rehashed_outer_archive_does_not_authorize_pcm_that_breaks_its_retained_reference_receipt(
        reference_library, tmp_path):
    app, service, row, _ = reference_library
    snapshot = tmp_path / 'snapshot'
    app.backup(snapshot)
    manifest_path = snapshot / backup.MANIFEST
    manifest = json.loads(manifest_path.read_bytes())
    relative = Path(row['path']).relative_to(app.root).as_posix()
    entry = next(item for item in manifest['sidecars'] if item['path'] == relative)
    retained = snapshot / backup.SIDECARS / relative
    raw = bytearray(retained.read_bytes())
    raw[-1] ^= 1
    retained.write_bytes(raw)
    entry['sha256'] = sha256(raw).hexdigest()
    encoded = encode(manifest)
    manifest_path.write_bytes(encoded)
    new_receipt = sha256(encoded).hexdigest()
    with pytest.raises((ValueError, RestoreError)):
        backup.verify_backup(snapshot, new_receipt)
    with pytest.raises((ValueError, RestoreError)):
        backup.restore_backup(snapshot, tmp_path / 'refused-restore', new_receipt)
    assert not (tmp_path / 'refused-restore').exists()


def test_reference_changes_after_copy_abort_before_snapshot_publication(reference_library, tmp_path, monkeypatch):
    app, service, row, _ = reference_library
    original = backup._copy_sidecar
    changed = []
    relative_pcm = Path(row['path']).relative_to(app.root).as_posix()
    def copy_then_change(root, relative, target, identity, cancelled):
        result = original(root, relative, target, identity, cancelled)
        if relative == relative_pcm and not changed:
            changed.append(True)
            raw = bytearray(Path(row['path']).read_bytes())
            raw[-1] ^= 1
            Path(row['path']).write_bytes(raw)
        return result
    monkeypatch.setattr(backup, '_copy_sidecar', copy_then_change)
    with pytest.raises((ValueError, RuntimeError, RestoreError)):
        app.backup(tmp_path / 'changed')
    assert changed
    assert not (tmp_path / 'changed').exists()


def test_unreadable_reference_namespace_is_not_silently_omitted(reference_library, tmp_path, monkeypatch):
    app, service, _, _ = reference_library
    original = state._present
    def denied(path):
        if Path(path) == service.directory:
            raise PermissionError('The retained consent namespace cannot be inspected.')
        return original(path)
    monkeypatch.setattr(state, '_present', denied)
    with pytest.raises(PermissionError, match='consent namespace'):
        app.backup(tmp_path / 'denied')
    assert not (tmp_path / 'denied').exists()


def test_interrupted_reference_stage_requires_explicit_review_before_backup(reference_library, tmp_path):
    app, service, _, _ = reference_library
    stage = service.directory / '.pending-reference-retained'
    stage.mkdir()
    (stage / 'reference.wav').write_bytes(b'Unfinished private copy')
    with pytest.raises(ValueError, match='Unfinished or unknown'):
        app.backup(tmp_path / 'refused')
    assert (stage / 'reference.wav').read_bytes() == b'Unfinished private copy'
    assert not (tmp_path / 'refused').exists()


@pytest.mark.parametrize('relative', [
    'state/audio/voice-references/' + 'a' * 32 + '/engine.bin',
    'state/audio/voice-references/' + 'a' * 32 + '/../../outside.wav',
    'state/audio/voice-references/' + 'a' * 32 + '/review.json:stream',
    'state/audio/voice-references/' + 'a' * 32 + '/runtime-admission.json',
    'state/audio/voice-references/.voice-references.lock',
])
def test_typed_backup_path_admits_neither_runtime_authority_nor_foreign_paths(relative):
    assert state.state_path(relative) is False
    with pytest.raises(ValueError, match='Unsupported'):
        state.state_limit(relative)
