"""Final namespace admission must include unlisted files and link ownership."""
import os

import pytest

from carr_library import library_backup as backup
from .test_res12_final_payload_admission import library


@pytest.mark.parametrize('route', ['backup', 'restore'])
@pytest.mark.parametrize('damage', ['root-file', 'sidecar-file', 'sidecar-directory',
                                    'database-hardlink', 'original-hardlink'])
def test_unlisted_namespace_or_external_link_blocks_commit(library, tmp_path, monkeypatch, route, damage):
    app, relative = library
    source, target = tmp_path / 'archive', tmp_path / 'destination'
    if route == 'restore':
        digest = backup.create_backup(app, source)
    real = backup._publish_sidecars
    touched = []

    def inject(stage, destination, entries, *args, **kwargs):
        result = real(stage, destination, entries, *args, **kwargs)
        if damage == 'root-file':
            path = target / 'unlisted.txt'
            path.write_bytes(b'foreign')
        elif damage == 'sidecar-file':
            path = (destination / relative).with_name('unlisted.json')
            path.write_bytes(b'foreign')
        elif damage == 'sidecar-directory':
            path = (destination / relative).with_name('unlisted')
            path.mkdir()
        else:
            path = tmp_path / 'external-link'
            source_file = (target / backup.DATABASE if damage == 'database-hardlink'
                           else next((target / backup.ORIGINALS).iterdir()))
            try:
                os.link(source_file, path)
            except OSError as exc:
                pytest.skip(f'Hard links unavailable: {exc}')
        touched.append(path)
        return result

    monkeypatch.setattr(backup, '_publish_sidecars', inject)
    with pytest.raises(ValueError):
        if route == 'backup':
            backup.create_backup(app, target)
        else:
            backup.restore_backup(source, target, digest)
    assert touched and touched[0].exists()
    assert not (target / backup.MANIFEST).exists()
    if route == 'restore':
        assert (target / backup.INCOMPLETE).exists()
        backup.verify_backup(source, digest)


@pytest.mark.parametrize('state', ['missing', 'file', 'directory', 'extra-file'])
def test_exact_required_empty_output_directory(tmp_path, state):
    root = tmp_path / 'sidecars'
    root.mkdir()
    relative = 'audio-projects/' + 'a' * 32 + '/audio'
    output = root / relative
    if state != 'missing':
        output.parent.mkdir(parents=True)
        if state == 'file':
            output.write_bytes(b'foreign')
        else:
            output.mkdir()
            if state == 'extra-file':
                (output / 'foreign.txt').write_bytes(b'foreign')
    if state == 'directory':
        backup._verify_sidecar_tree(root, [], 10, output_directories=(relative,))
    else:
        with pytest.raises(ValueError):
            backup._verify_sidecar_tree(root, [], 10, output_directories=(relative,))


def test_cancelled_inventory_even_without_files(tmp_path):
    root = tmp_path / 'sidecars'
    root.mkdir()
    with pytest.raises(InterruptedError):
        backup._verify_sidecar_tree(root, [], 10, cancelled=lambda: True)
