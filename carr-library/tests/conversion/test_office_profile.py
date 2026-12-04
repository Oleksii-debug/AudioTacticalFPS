"""Private profile ownership and independent resource bounds."""
from pathlib import Path
from types import SimpleNamespace
import time

import pytest

from carr_library.conversion import office, office_profile
from carr_library.conversion.models import ConversionError


@pytest.fixture
def roots(tmp_path, monkeypatch):
    root = tmp_path / 'temp'
    root.mkdir()
    stage = tmp_path / ('Ч' * 100) / 'stage'
    stage.mkdir(parents=True)
    root, stage = root.resolve(), stage.resolve()
    monkeypatch.setattr(office_profile, 'short_profile_root', lambda: root)
    return root, stage


def test_separate_profile_admission_and_cleanup(roots):
    root, stage = roots
    with office_profile.separate_profile(root, stage) as receipt:
        path, identity = office_profile.admit_profile(receipt, stage)
        assert path.parent == root and path != stage
        assert path.stat().st_ino == identity[1]
        assert len(path.as_uri()) < len((stage / 'libreoffice-profile').as_uri())
        (path / 'owned').write_bytes(b'test')
    assert not path.exists()
    assert stage.is_dir()


def test_none_root_preserves_original_stage(roots):
    _, stage = roots
    with office_profile.separate_profile(None, stage) as receipt:
        assert receipt is None


def test_no_relocation_when_temp_is_not_shorter(roots):
    root, _ = roots
    # The approved root is inside the stage: never scan the same bytes twice.
    with office_profile.separate_profile(root, root.parent) as receipt:
        assert receipt is None



@pytest.mark.parametrize('bad', [
    None, {}, {'path': 'relative', 'identity': [1, 2]},
    {'path': 'relative', 'identity': [True, 2]},
    {'path': 'relative', 'identity': [1, 2, 3]},
])
def test_invalid_profile_receipts_fail_closed(roots, bad):
    _, stage = roots
    with pytest.raises(ConversionError):
        office_profile.admit_profile(bad, stage)


def test_wrong_profile_identity_and_nonempty_are_rejected(roots):
    root, stage = roots
    with office_profile.separate_profile(root, stage) as receipt:
        path = Path(receipt['path'])
        invalid = dict(receipt, identity=[receipt['identity'][0], receipt['identity'][1] + 1])
        with pytest.raises(ConversionError, match='identity'):
            office_profile.admit_profile(invalid, stage)
        (path / 'foreign').write_bytes(b'x')
        with pytest.raises(ConversionError, match='not empty'):
            office_profile.admit_profile(receipt, stage)


def test_replaced_profile_is_not_deleted(roots):
    root, stage = roots
    with pytest.raises(ConversionError, match='identity'):
        with office_profile.separate_profile(root, stage) as receipt:
            path = Path(receipt['path'])
            moved = path.with_name(path.name + '-moved')
            path.rename(moved)
            path.mkdir()
            (path / 'foreign').write_bytes(b'preserve')
    assert (path / 'foreign').read_bytes() == b'preserve'
    assert moved.is_dir()


def test_cleanup_after_failure(roots):
    root, stage = roots
    with pytest.raises(InterruptedError):
        with office_profile.separate_profile(root, stage) as receipt:
            path = Path(receipt['path'])
            (path / 'owned').write_bytes(b'x')
            raise InterruptedError('synthetic cancellation')
    assert not path.exists()


def test_external_profile_is_included_in_total_byte_budget(roots):
    root, stage = roots
    (stage / 'snapshot').write_bytes(b'x' * 60)
    with office_profile.separate_profile(root, stage) as receipt:
        path, identity = office_profile.admit_profile(receipt, stage)
        (path / 'cache').write_bytes(b'x' * 41)
        with pytest.raises(ConversionError, match='byte budget'):
            office._native_usage(stage, 100, time.monotonic() + 10, (path, identity))
        office._native_usage(stage, 101, time.monotonic() + 10, (path, identity))


def test_external_profile_is_included_in_total_entry_budget(roots, monkeypatch):
    root, stage = roots
    monkeypatch.setattr(office, 'MAX_STAGE_ENTRIES', 3)
    (stage / 'source').write_bytes(b'x')
    with office_profile.separate_profile(root, stage) as receipt:
        path, identity = office_profile.admit_profile(receipt, stage)
        (path / 'one').write_bytes(b'x')
        office._native_usage(stage, 100, time.monotonic() + 10, (path, identity))
        (path / 'two').write_bytes(b'x')
        with pytest.raises(ConversionError, match='entry budget'):
            office._native_usage(stage, 100, time.monotonic() + 10, (path, identity))


@pytest.mark.parametrize('platform,version,supported', [
    ('nt', (3, 11, 9), False),
    ('nt', (3, 11, 10), True),
    ('nt', (3, 11, 18), True),
    ('nt', (3, 12, 3), False),
    ('nt', (3, 12, 4), True),
    ('nt', (3, 13, 0), True),
    ('posix', (3, 11, 18), False),
])
def test_short_profile_requires_the_actual_private_mkdir_capability(
        tmp_path, monkeypatch, platform, version, supported):
    # Replace only this module's capability inputs; retain real path guards.
    root = tmp_path.resolve()
    monkeypatch.setattr(office_profile, 'os', SimpleNamespace(name=platform))
    monkeypatch.setattr(office_profile, 'sys', SimpleNamespace(version_info=version))
    monkeypatch.setattr(office_profile.tempfile, 'gettempdir', lambda: str(root))
    assert office_profile.short_profile_root() == (root if supported else None)
