"""The portable service must admit the final copied library before publishing it."""
from hashlib import sha256
from pathlib import Path
import json
from threading import Event

import pytest

from carr_library.application import LibraryApp
from carr_library.sync import service as module
from carr_library.sync import archive
from carr_library.sync.service import SyncService


@pytest.fixture
def checkpoint(tmp_path):
    app = LibraryApp(tmp_path / 'source-library')
    workspace = app.create_workspace('Checked portable copy')
    topic = app.create_topic(workspace, 'Retained evidence')
    app.add_text(workspace, 'Original', 'An exact quotation from the original source.')
    hit, = app.search(workspace, 'exact quotation')
    app.save_hit(workspace, topic, hit.ref, hit.revision, 'Separate note')
    service = SyncService(app)
    folder = tmp_path / 'portable'
    receipt = service.publish(folder, 'Verified library', None)
    return app, workspace, topic, service, folder, receipt


@pytest.mark.parametrize('change', [
    'database', 'original', 'missing-original', 'unexpected-file',
    'unexpected-directory', 'missing-directory', 'history',
])
def test_changed_final_copy_is_not_published_as_a_verified_library(checkpoint, tmp_path, monkeypatch, change):
    app, workspace, topic, service, folder, receipt = checkpoint
    original_evidence = app.evidence(workspace, topic)
    original_hashes = {path.name: sha256(path.read_bytes()).hexdigest()
                       for path in app.assets_dir.iterdir() if path.is_file()}
    target = tmp_path / 'restored'
    save_state = module._atomic_json
    injected = []

    def after_state(path, value):
        result = save_state(path, value)
        path = Path(path)
        if path.name != module.STATE or path.parent.name != 'library':
            return result
        stage = path.parent
        original = next(child for child in (stage / 'originals').iterdir() if child.is_file())
        if change in ('database', 'original'):
            damaged = stage / 'library.sqlite' if change == 'database' else original
            data = damaged.read_bytes()
            damaged.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
        elif change == 'missing-original':
            original.unlink()
        elif change == 'unexpected-file':
            (stage / 'unlisted.bin').write_bytes(b'Not part of this checkpoint')
        elif change == 'unexpected-directory':
            (stage / 'unlisted-empty').mkdir()
        elif change == 'missing-directory':
            original.unlink()
            (stage / 'originals').rmdir()
        else:
            state = json.loads(path.read_text(encoding='utf-8'))
            state['family_id'] = 'f' * 32
            path.write_text(json.dumps(state), encoding='utf-8')
        injected.append(stage)
        return result

    with monkeypatch.context() as patch:
        patch.setattr(module, '_atomic_json', after_state)
        with pytest.raises((ValueError, FileNotFoundError)):
            service.restore(folder, receipt['token'], target)
    assert injected and not target.exists()
    assert not list(tmp_path.glob('.carr-portable-restore-*'))
    assert app.evidence(workspace, topic) == original_evidence
    assert {path.name: sha256(path.read_bytes()).hexdigest()
            for path in app.assets_dir.iterdir() if path.is_file()} == original_hashes
    assert service.inspect(folder, receipt['token'])['verified']
    # A rejected copy does not poison the immutable snapshot or a fresh retry.
    assert service.restore(folder, receipt['token'], target)['verified']
    assert LibraryApp(target).evidence(workspace, topic) == original_evidence


def test_unchanged_final_copy_preserves_evidence_and_history(checkpoint, tmp_path):
    app, workspace, topic, service, folder, receipt = checkpoint
    target = tmp_path / 'Відновлена бібліотека'
    result = service.restore(folder, receipt['token'], target)
    recovered = LibraryApp(target)
    assert result['status'] == 'complete' and result['verified']
    assert recovered.evidence(workspace, topic) == app.evidence(workspace, topic)
    assert SyncService(recovered)._state()['vaults'][service._vault_key(folder)]['head'] == receipt['token']


def test_stop_during_final_copy_readback_keeps_destination_absent(checkpoint, tmp_path, monkeypatch):
    app, workspace, topic, service, folder, receipt = checkpoint
    target = tmp_path / 'cancelled-copy'
    stopped = Event()
    original_blocks = archive._verified_blocks
    checked = []

    def blocks(path, stream, before, cancelled):
        for block in original_blocks(path, stream, before, cancelled):
            yield block
            if (Path(path).name == 'library.sqlite'
                    and any(part.startswith('.carr-portable-restore-') for part in Path(path).parts)):
                checked.append(Path(path))
                stopped.set()

    with monkeypatch.context() as patch:
        patch.setattr(archive, '_verified_blocks', blocks)
        with pytest.raises(InterruptedError):
            service.restore(folder, receipt['token'], target, cancelled=stopped.is_set)
    assert checked and not target.exists()
    assert not list(tmp_path.glob('.carr-portable-restore-*'))
    assert service.inspect(folder, receipt['token'])['verified']
    assert service.restore(folder, receipt['token'], target)['verified']
    assert LibraryApp(target).evidence(workspace, topic) == app.evidence(workspace, topic)
