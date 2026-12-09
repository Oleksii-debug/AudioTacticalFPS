"""Stop after final readback must not admit a restored library."""
import pytest

from carr_library import library_backup as backup
from carr_library.application import LibraryApp
from carr_library.reader.narration import NarrationStore, new_project


@pytest.mark.parametrize('with_original', [False, True])
@pytest.mark.parametrize('with_sidecar', [False, True])
@pytest.mark.parametrize('stop', [False, True])
def test_stop_after_final_verification(tmp_path, monkeypatch, with_original,
                                       with_sidecar, stop):
    app = LibraryApp(tmp_path / 'source')
    workspace = app.create_workspace('Synthetic final-stop')
    if with_original:
        app.add_text(workspace, 'Original', 'Exact source. Незмінний матеріал.')
    if with_sidecar:
        project = new_project('Незмінне джерело.', title='Original')
        NarrationStore(app.root).save(project)
    archive, target = tmp_path / 'archive', tmp_path / 'target'
    digest = backup.create_backup(app, archive)
    manifest = (archive / backup.MANIFEST).read_bytes()
    real = backup._verify_published_payloads
    verified = []

    def final_readback(*args, **kwargs):
        result = real(*args, **kwargs)
        verified.append(True)
        return result

    monkeypatch.setattr(backup, '_verify_published_payloads', final_readback)
    cancelled = lambda: stop and bool(verified)
    if stop:
        with pytest.raises(InterruptedError, match='cancelled'):
            backup.restore_backup(archive, target, digest, cancelled=cancelled)
        assert (target / backup.INCOMPLETE).is_file()
        # The trusted archive remains usable for a fresh restoration.
        backup.verify_backup(archive, digest)
        retry = tmp_path / 'retry'
        assert backup.restore_backup(archive, retry, digest) == retry
        assert not (retry / backup.INCOMPLETE).exists()
    else:
        assert backup.restore_backup(archive, target, digest, cancelled=cancelled) == target
        assert not (target / backup.INCOMPLETE).exists()
    assert verified
    assert (archive / backup.MANIFEST).read_bytes() == manifest
