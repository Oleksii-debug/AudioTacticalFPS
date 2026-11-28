"""Actual POSIX retained-original permission checks, selected on Linux only."""
import pytest

from carr_library.ingest.retained_assets import RetentionError
from tests.ingest.test_retained_assets_recovery import abandoned, private, retain


@pytest.mark.parametrize('mode', [0o755, 0o500, 0o1700])
def test_nonprivate_staging_directory_is_not_modified(private, mode):
    _, store = private
    directory, original, target = abandoned(store)
    directory.chmod(mode)
    with pytest.raises(RetentionError, match='invalid retained asset staging directory'):
        retain(private)
    assert original.samefile(target) and target.stat().st_nlink == 2
    assert directory.stat().st_mode & 0o7777 == mode
