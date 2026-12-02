"""The complete backup manifest must not admit changed pending bytes."""
import pytest

from carr_library import library_backup as backup
from carr_library.application import LibraryApp


@pytest.mark.parametrize('damage', [
    'none', 'batch-bytes', 'batch-missing', 'batch-extra', 'journal-bytes',
    'journal-missing', 'original-bytes', 'original-missing', 'extra-dir', 'stop',
])
def test_pending_manifest_final_admission(tmp_path, monkeypatch, damage):
    app = LibraryApp(tmp_path / 'source')
    workspace = app.create_workspace('Pending backup boundary')
    source = tmp_path / 'queued.txt'
    original_bytes = b'Unfinished original text.'
    source.write_bytes(original_bytes)
    batch = app.plan_import_batch(workspace, [source])
    app.add_text(workspace, 'Published', 'Existing published original.')
    archive = tmp_path / 'archive'
    real = backup._verify_published_payloads
    verified = []

    def final_readback(*args, **kwargs):
        result = real(*args, **kwargs)
        if args[0] != archive:
            return result
        root = archive / backup.PENDING
        record = root / 'import-batches' / (batch['batch_id'] + '.json')
        assert record.is_file()
        journal = root / 'imports.sqlite'
        assert journal.is_file()
        original = next(path for path in (root / 'originals').iterdir()
                        if path.is_file() and path.read_bytes() == original_bytes)
        if damage == 'batch-extra':
            (record.parent / ('a' * 32 + '.json')).write_bytes(b'{}')
        elif damage == 'extra-dir':
            (root / 'unexpected').mkdir()
        elif damage not in ('none', 'stop'):
            component, action = damage.split('-')
            path = {'batch': record, 'journal': journal, 'original': original}[component]
            if action == 'missing':
                path.unlink()
            else:
                raw = path.read_bytes()
                path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
        verified.append(True)
        return result

    monkeypatch.setattr(backup, '_verify_published_payloads', final_readback)
    cancelled = lambda: damage == 'stop' and bool(verified)
    if damage == 'none':
        digest = backup.create_backup(app, archive, cancelled=cancelled)
        accepted = archive
    else:
        expected = InterruptedError if damage == 'stop' else ValueError
        with pytest.raises(expected):
            backup.create_backup(app, archive, cancelled=cancelled)
        assert not (archive / backup.MANIFEST).exists()
        assert source.read_bytes() == original_bytes
        accepted = tmp_path / 'retry'
        digest = backup.create_backup(app, accepted)
    assert verified == [True]
    assert backup.verify_backup(accepted, digest)['pending'] is not None
    source.unlink()
    restored = LibraryApp(backup.restore_backup(accepted, tmp_path / 'restored', digest))
    result = restored.run_import_batch(workspace, batch['batch_id'])
    assert result['counts']['complete'] == 1
    assert len(restored.search(workspace, 'Unfinished')) == 1
