from types import SimpleNamespace

import pytest
from carr_library.audio import jobs


KEY = 'a' * 64


def replace(directory, *, recreate=True):
    directory.rename(directory.with_name(directory.name + '-parked'))
    if recreate:
        directory.mkdir()


@pytest.mark.parametrize('point', [1, 2])
@pytest.mark.parametrize('recreate', [True, False])
def test_empty_cache_miss_rejects_directory_change(tmp_path, point, recreate):
    cache = jobs.ChunkCache(tmp_path / 'cache')
    calls = 0

    def stop():
        nonlocal calls
        calls += 1
        if calls == point:
            replace(cache.root, recreate=recreate)
        return False

    cache.cancelled = stop
    with pytest.raises(RuntimeError, match='directory changed'):
        cache.get(KEY)
    assert not list(cache.root.with_name('cache-parked').iterdir())


@pytest.mark.parametrize('point', ['initial', 'accounting', 'disk', 'final'])
@pytest.mark.parametrize('which', ['cache', 'budget'])
def test_reserve_rejects_directory_change(tmp_path, monkeypatch, point, which):
    budget = tmp_path / 'budget'
    budget.mkdir()
    cache = jobs.ChunkCache(tmp_path / 'cache', budget_root=budget)
    target = cache.root if which == 'cache' else budget
    calls = 0

    def stop():
        nonlocal calls
        calls += 1
        if (point == 'initial' and calls == 1) or (point == 'final' and calls == 3):
            replace(target)
        return False

    def retained():
        if point == 'accounting':
            replace(target)
        return 0

    def usage(path):
        if point == 'disk':
            replace(target)
        return SimpleNamespace(free=1024**3)

    monkeypatch.setattr(cache, '_retained_bytes', retained)
    monkeypatch.setattr(jobs.shutil, 'disk_usage', usage)
    cache.cancelled = stop
    with pytest.raises(RuntimeError, match='directory changed'):
        cache.reserve(1)
    assert not list(target.iterdir())
    assert target.with_name(target.name + '-parked').is_dir()


def test_stable_empty_cache_and_reserve(tmp_path, monkeypatch):
    cache = jobs.ChunkCache(tmp_path / 'cache')
    monkeypatch.setattr(jobs.shutil, 'disk_usage', lambda path: SimpleNamespace(free=1024**3))
    assert cache.get(KEY) is None
    assert cache.reserve(1) is None


@pytest.mark.parametrize('operation', ['get', 'reserve'])
def test_stop_priority_after_directory_change(tmp_path, operation):
    cache = jobs.ChunkCache(tmp_path / 'cache')

    def stop():
        replace(cache.root)
        return True

    cache.cancelled = stop
    with pytest.raises(jobs.RenderCancelled):
        getattr(cache, operation)(KEY if operation == 'get' else 1)
