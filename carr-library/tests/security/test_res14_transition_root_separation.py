"""Physical directory identity, not merely path spelling, binds migration roots."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.security.schema_transition_records import TrustError, _separate


@pytest.fixture
def aliases(tmp_path, monkeypatch):
    """Model native alternate spellings with real directory stat identities."""
    long = tmp_path / 'Long Program Directory'
    long.mkdir()
    (long / 'data').mkdir()
    (long / 'other').mkdir()
    alias = tmp_path / 'LONGPR~1'
    original = Path.stat

    def stat(path, *args, **kwargs):
        if path.is_relative_to(alias):
            path = long / path.relative_to(alias)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'stat', stat)
    return long, alias


@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('nested', [False, True])
def test_alternate_spelling_cannot_alias_or_nest_roots(aliases, reverse, nested):
    long, alias = aliases
    roots = (long, alias / 'data' if nested else alias)
    if reverse:
        roots = roots[::-1]
    with pytest.raises(TrustError, match='must be separate'):
        _separate(*roots)


def test_alternate_spelling_of_common_parent_allows_distinct_siblings(aliases):
    long, alias = aliases
    _separate(long / 'data', alias / 'other')


def test_ordinary_distinct_roots_pass(tmp_path):
    roots = tuple(tmp_path / name for name in ('program', 'update', 'live', 'stage'))
    for root in roots:
        root.mkdir()
    _separate(*roots)


@pytest.mark.parametrize('reverse', [False, True])
def test_ordinary_nesting_is_still_refused(tmp_path, reverse):
    child = tmp_path / 'child'
    child.mkdir()
    roots = (tmp_path, child)
    with pytest.raises(TrustError, match='must be separate'):
        _separate(*(roots[::-1] if reverse else roots))


@pytest.mark.parametrize('failure', ['missing', 'zero'])
def test_unverifiable_directory_identity_fails_closed(tmp_path, monkeypatch, failure):
    first, second = tmp_path / 'first', tmp_path / 'second'
    first.mkdir()
    second.mkdir()
    original = Path.stat

    def stat(path, *args, **kwargs):
        if path == second:
            if failure == 'missing':
                raise FileNotFoundError('private test path must not be reflected')
            return SimpleNamespace(st_dev=1, st_ino=0)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'stat', stat)
    with pytest.raises(TrustError, match='Cannot establish transition root separation'):
        _separate(first, second)
