"""Admission before any update staging, using the existing recovery harness.

Generated fixtures only. The signed metadata cases use the real local TUF
repository fixture; Scenario uses a synthetic adapter and protected store.
"""
from dataclasses import replace

import pytest

from carr_library.security._files import TrustError
from carr_library.security.updates import LocalRepositoryClient, UpdateCancelled
from .conftest import bundle
from .test_res14_update_commit_authority import Scenario


class Coercible:
    def __int__(self):
        return 1200


def clock_value(value):
    if isinstance(value, Exception):
        raise value
    return value


@pytest.mark.parametrize('kind', ['portable', 'managed'])
@pytest.mark.parametrize('bad', [
    True, False, '1200', b'1200', Coercible(), None,
    float('nan'), float('inf'), -float('inf'), -0.5,
    4102444800.5, 4102444801, 10**400,
    RuntimeError('SYNTHETIC_SECRET_MARKER'),
])
def test_invalid_clock_rejected_before_stage(tmp_path, monkeypatch, kind, bad):
    s = Scenario(tmp_path, monkeypatch, kind)
    s.transaction.clock = lambda: clock_value(bad)
    with pytest.raises(TrustError, match='update UTC clock') as err:
        s.apply()
    assert 'SYNTHETIC_SECRET_MARKER' not in str(err.value)
    s.assert_a()
    assert 'unpack' not in s.events and 'backup' not in s.events
    assert not s.transaction.journal.exists()
    assert not list(s.transaction.work.glob('stage-*'))
    assert s.anchor.commits == 0


@pytest.mark.parametrize('kind', ['portable', 'managed'])
@pytest.mark.parametrize('value,expected', [
    (700, 1000), (700.9, 1000), (1200, 1200),
    (1200.9, 1200), (4102444800, 4102444800),
])
def test_valid_clock_keeps_monotonic_anchor(tmp_path, monkeypatch, kind, value, expected):
    s = Scenario(tmp_path, monkeypatch, kind)
    s.transaction.clock = lambda: value
    assert s.apply()['status'] == 'complete'
    s.assert_b()
    assert s.anchor.value.max_utc == expected


@pytest.mark.parametrize('kind', ['portable', 'managed'])
@pytest.mark.parametrize('build', [2**53, 2**53+1, 10**400])
def test_impossible_anchor_before_stage(tmp_path, monkeypatch, kind, build):
    s = Scenario(tmp_path, monkeypatch, kind)
    with pytest.raises(TrustError, match='protected state anchor'):
        s.apply(replace(s.release, build=build))
    s.assert_a()
    assert 'unpack' not in s.events and 'backup' not in s.events
    assert not s.transaction.journal.exists()


@pytest.mark.parametrize('kind', ['portable', 'managed'])
def test_rollback_clock_remains_refused(tmp_path, monkeypatch, kind):
    s = Scenario(tmp_path, monkeypatch, kind)
    s.transaction.clock = lambda: 699.9
    with pytest.raises(TrustError, match='clock moved backwards'):
        s.apply()
    s.assert_a()
    assert 'unpack' not in s.events and not s.transaction.journal.exists()


@pytest.mark.parametrize('kind', ['portable', 'managed'])
def test_cancelled_from_clock_never_stages(tmp_path, monkeypatch, kind):
    s = Scenario(tmp_path, monkeypatch, kind)
    def now():
        s.stop = True
        return 1200
    s.transaction.clock = now
    with pytest.raises(UpdateCancelled):
        s.apply()
    s.assert_a()
    assert 'unpack' not in s.events and not s.transaction.journal.exists()


@pytest.mark.parametrize('build', [2**53, 2**53+1, 10**400])
def test_signed_build_range_rejected_at_release_admission(repository, tmp_path, build):
    repository.publish(bundle(), build=build)
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy())
    with pytest.raises(TrustError, match='protected sequence range'):
        client.check(repository.root, repository.target_path)
    assert list(client.downloads.iterdir()) == []


@pytest.mark.parametrize('build', [2, 2**53-1])
def test_valid_signed_build_range(repository, tmp_path, build):
    repository.publish(bundle(), build=build)
    client = LocalRepositoryClient(tmp_path / 'cache', repository.policy())
    assert client.check(repository.root, repository.target_path).build == build
