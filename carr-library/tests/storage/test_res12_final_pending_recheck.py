"""Pending import receipts must survive final enclosing payload admission."""
import pytest

from carr_library import library_backup as backup
from carr_library.application import LibraryApp


@pytest.mark.parametrize('damage', ['none', 'bytes', 'missing', 'extra', 'journal', 'stop'])
def test_final_payload_cannot_invalidate_pending_receipts(tmp_path, monkeypatch, damage):
    app = LibraryApp(tmp_path / 'source')
    workspace = app.create_workspace('Pending receipt boundary')
    source = tmp_path / 'queued.txt'
    source.write_text('Unfinished original text.', encoding='utf-8')
    batch = app.plan_import_batch(workspace, [source])
    app.add_text(workspace, 'Published', 'Existing published original.')
    archive, target = tmp_path / 'archive', tmp_path / 'target'
    digest = backup.create_backup(app, archive)
    manifest = backup.verify_backup(archive, digest)
    assert manifest.get('pending') is not None
    original_manifest = (archive / backup.MANIFEST).read_bytes()
    source.unlink()
    real = backup._verify_published_payloads
    verified = []

    def final_readback(*args, **kwargs):
        result = real(*args, **kwargs)
        root = args[0]
        if root == target:
            record = root / 'import-batches' / (batch['batch_id'] + '.json')
            assert record.is_file()
            if damage == 'bytes':
                raw = record.read_bytes()
                record.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
            elif damage == 'missing':
                record.unlink()
            elif damage == 'extra':
                (record.parent / ('a' * 32 + '.json')).write_bytes(b'{}')
            elif damage == 'journal':
                journal = root / 'imports.sqlite'
                raw = journal.read_bytes()
                journal.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
            verified.append(True)
        return result

    monkeypatch.setattr(backup, '_verify_published_payloads', final_readback)
    cancelled = lambda: damage == 'stop' and bool(verified)
    if damage == 'none':
        restored = LibraryApp(backup.restore_backup(archive, target, digest,
                                                    cancelled=cancelled))
        assert not (target / backup.INCOMPLETE).exists()
        result = restored.run_import_batch(workspace, batch['batch_id'])
        assert result['counts']['complete'] == 1
        assert len(restored.search(workspace, 'Unfinished')) == 1
    else:
        expected = InterruptedError if damage == 'stop' else ValueError
        with pytest.raises(expected):
            backup.restore_backup(archive, target, digest, cancelled=cancelled)
        assert (target / backup.INCOMPLETE).is_file()
        backup.verify_backup(archive, digest)
        retry = tmp_path / 'retry'
        assert backup.restore_backup(archive, retry, digest) == retry
        assert not (retry / backup.INCOMPLETE).exists()
    assert verified
    assert (archive / backup.MANIFEST).read_bytes() == original_manifest
