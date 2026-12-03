"""Real populated local data through signed update and injected recovery.

Only generated PCM, synthetic keys, synthetic program adapter and local files.
No native setup, device, model, voice synthesis or final product install.
"""
from hashlib import sha256
import json
from pathlib import Path

import pytest

from carr_library.application import LibraryApp
from carr_library.audio import playlist, voice_profile_backup
from carr_library.audio.playback_processing import PlaybackControls
from carr_library.audio.voice_profiles import VoiceProfileStore
from carr_library.library_backup import restore_backup, verify_backup
from carr_library.reader.reading_state import ReadingState
from carr_library.security._files import TrustError
from carr_library.security.installation import UpdateTransaction
from carr_library.ui.audio_studio import StudioController
from tests.audio.voice_profile_fixtures import consent, wav

from .conftest import idle
from .test_installation import setup_update, assert_preserved


@pytest.mark.parametrize('boundary', [
    'complete', 'health', 'anchor', 'old-moved', 'new-active',
    'final-journal', 'backup-unavailable',
])
def test_populated_local_data_reopens_after_signed_update(setup_update, tmp_path, monkeypatch, boundary):
    app, workspace, topic, bookmark, reading, retained, package, tx, anchor, adapter = setup_update
    # Prepare a real passive voice profile using generated PCM.
    voice_file = wav(tmp_path / 'authorized-fixture.wav')
    store = VoiceProfileStore(app.root)
    saved = store.prepare(store.inspect_reference(voice_file), name='Offline fixture Ω',
        speaker='Synthetic speaker', languages=['uk', 'en'], consent=consent(),
        listened=True, expected_revision=store.snapshot().revision)
    profile = saved['profile']
    voice_digest = sha256(voice_file.read_bytes()).hexdigest()
    voice_bytes = {p.relative_to(app.root): p.read_bytes()
                   for p in voice_profile_backup.state_paths(app.root)}
    assert voice_bytes
    voice_file.unlink()

    # Real studio project, owned PCM playlist and durable cursor.
    studio = StudioController(private_root=app.root)
    studio.new('Retained studio text', title='Offline project')
    studio.save_in_library()
    project_id = studio.project_id
    project_path = studio.project_path.relative_to(app.root)
    queue = playlist.PlaylistStore(app.root, project_id)
    first = wav(tmp_path / 'queue-one.wav', frames=8000, rate=8000)
    second = wav(tmp_path / 'queue-two.wav', frames=8000, rate=8000, sample=8192)
    reviewed = queue.checkpoint(queue.append((first, second)), index=1, frame=4000,
        accuracy='completed_buffers', controls=PlaybackControls(.75, -1, .8, .2))
    queue_state = reviewed.state
    queue_bytes = tuple(p.read_bytes() for p in queue.paths(reviewed))
    first.unlink()
    second.unlink()

    # A planned import references the original until the verified backup seals it.
    # Keep it through the transaction and live resume; remove it only before
    # restoring the backup to prove recovery uses the retained copy.
    queued = tmp_path / 'queued-source.txt'
    queued.write_text('Retained queued original text.', encoding='utf-8')
    batch = app.plan_import_batch(workspace, [queued])

    class PowerLoss(BaseException):
        pass

    if boundary == 'health':
        adapter.fail = True
        with pytest.raises(TrustError, match='health'):
            tx.apply(package)
    elif boundary == 'anchor':
        anchor.fail = True
        with pytest.raises(TrustError, match='protected-store'):
            tx.apply(package)
    elif boundary in ('old-moved', 'new-active'):
        from carr_library.security import installation
        rename = installation.os.rename
        def interrupted(source, destination):
            rename(source, destination)
            if ((boundary == 'old-moved' and Path(source) == tx.installed)
                    or (boundary == 'new-active' and Path(destination) == tx.installed)):
                raise PowerLoss()
        with monkeypatch.context() as patch:
            patch.setattr(installation.os, 'rename', interrupted)
            with pytest.raises(PowerLoss):
                tx.apply(package)
        restarted = UpdateTransaction(app, tx.installed, tx.work, tx.policy, anchor,
                                      adapter, idle_lease=idle, clock=tx.clock)
        assert restarted.recover() == 'rolled-back'
    elif boundary == 'final-journal':
        write = tx._write
        def interrupted(record, phase):
            if phase == 'complete':
                raise OSError('synthetic final journal failure')
            return write(record, phase)
        with monkeypatch.context() as patch:
            patch.setattr(tx, '_write', interrupted)
            with pytest.raises(OSError, match='final journal'):
                tx.apply(package)
        assert tx.recover() == 'complete'
    elif boundary == 'backup-unavailable':
        from carr_library import library_backup
        def unavailable(*args, **kwargs):
            raise OSError('synthetic backup disk full')
        with monkeypatch.context() as patch:
            patch.setattr(library_backup, 'create_backup', unavailable)
            with pytest.raises(OSError, match='disk full'):
                tx.apply(package)
    else:
        assert tx.apply(package)['status'] == 'complete'

    committed = boundary in ('complete', 'final-journal')
    assert anchor.load().sequence == (2 if committed else 1)
    assert (tx.installed / 'version.txt').read_text() == ('B' if committed else 'A')
    assert_preserved(setup_update)

    def verify_populated(root):
        reopened = LibraryApp(root)
        assert reopened.evidence(workspace, topic)[0].note == 'Retain this separate note.'
        assert ReadingState(root).bookmarks(workspace, bookmark.location.edition) == (bookmark,)
        new_store = VoiceProfileStore(root)
        assert new_store.snapshot().profile(profile['id']) == profile
        assert new_store.reference(profile['id']).sha256 == voice_digest
        assert {p.relative_to(root): p.read_bytes()
                for p in voice_profile_backup.state_paths(root)} == voice_bytes
        assert not new_store.activation_path.exists()
        new_studio = StudioController(private_root=root)
        new_studio.open(root / project_path)
        assert new_studio.draft.source_text == 'Retained studio text'
        assert new_studio.project_id == project_id
        new_queue = playlist.PlaylistStore(root, project_id)
        new_review = new_queue.review()
        assert new_review.state == queue_state
        assert tuple(p.read_bytes() for p in new_queue.paths(new_review)) == queue_bytes
        assert all(p.is_relative_to(root) for p in new_queue.paths(new_review))
        # Resume through the actual import service, no network or activation.
        result = reopened.run_import_batch(workspace, batch['batch_id'])
        assert result['state'] == 'complete'
        assert reopened.search(workspace, 'Retained queued')[0].quote == 'Retained queued'

    verify_populated(app.root)
    queued.unlink()
    if boundary != 'backup-unavailable':
        record = json.loads(tx.journal.read_bytes())
        assert record['phase'] == ('complete' if committed else 'rolled-back')
        backup = tx.work / record['backup']
        verify_backup(backup, record['backup_sha256'])
        restored = restore_backup(backup, tmp_path / 'restored-populated', record['backup_sha256'])
        verify_populated(restored)
