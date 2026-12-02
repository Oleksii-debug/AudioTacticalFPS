"""POSIX-only retained-original permission qualification; separate from Windows."""
from hashlib import sha256
import os
from pathlib import Path
import tempfile

import pytest

from carr_library.ingest.retained_assets import RetainedAssets, RetentionError
from carr_library.ingest.writer_guard import exclusive_writer


@pytest.mark.skipif(os.name != 'posix', reason='POSIX permission bits required')
@pytest.mark.parametrize('mode', [0o755, 0o500, 0o1700])
def test_nonprivate_staging_directory_is_not_modified(tmp_path, mode):
    library = tmp_path / 'private library'
    library.mkdir()
    assets = library / 'originals'
    assets.mkdir()
    store = RetainedAssets(assets)
    data = 'Original railway source.\r\nУкраїна\fSecond segment.'.encode('utf-8')
    digest = sha256(data).hexdigest()
    directory = Path(tempfile.mkdtemp(prefix='.carr-original-', dir=store.root))
    original = directory / 'original'
    original.write_bytes(data)
    target = store.root / (digest + '.txt')
    os.link(original, target)
    directory.chmod(mode)
    try:
        with pytest.raises(RetentionError, match='invalid retained asset staging directory'):
            with exclusive_writer(library):
                store.retain(data, 'text/plain', digest)
        assert original.samefile(target) and target.stat().st_nlink == 2
        assert target.read_bytes() == data
        assert directory.stat().st_mode & 0o7777 == mode
    finally:
        directory.chmod(0o700)
