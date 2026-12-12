"""Seal must retain the admitted cache and project directory across all phases."""
import wave
from types import SimpleNamespace

import pytest

from carr_library.audio import jobs


KEY = 'd' * 64


def setup(tmp_path, monkeypatch):
    source = tmp_path / 'input.wav'
    with wave.open(str(source), 'wb') as stream:
        stream.setparams((1, 2, 16000, 64, 'NONE', 'not compressed'))
        stream.writeframes(b'\x01\x00' * 64)
    budget = tmp_path / 'budget'
    budget.mkdir()
    cache = jobs.ChunkCache(tmp_path / 'cache', budget_root=budget)
    monkeypatch.setattr(jobs.shutil, 'disk_usage',
                        lambda path: SimpleNamespace(free=1024**3))
    return source, cache


def replace(path):
    parked = path.with_name(path.name + '-parked')
    path.rename(parked)
    path.mkdir()
    return parked


@pytest.mark.parametrize('which', ['cache', 'budget'])
@pytest.mark.parametrize('point', ['initial', 'first-reserve', 'second-reserve', 'before-publish'])
def test_seal_rejects_replaced_directory(tmp_path, monkeypatch, which, point):
    source, cache = setup(tmp_path, monkeypatch)
    original = source.read_bytes()
    target = cache.root if which == 'cache' else cache.budget_root
    parked = []

    def change():
        if not parked:
            parked.append(replace(target))

    if point == 'initial':
        def stop():
            change()
            return False
        cache.cancelled = stop
    elif point in ('first-reserve', 'second-reserve'):
        real = cache.reserve
        calls = 0

        def reserve(size):
            nonlocal calls
            real(size)
            calls += 1
            if calls == (1 if point == 'first-reserve' else 2):
                change()

        monkeypatch.setattr(cache, 'reserve', reserve)
    else:
        real = jobs.publish_new

        def publish(*args, **kwargs):
            change()
            return real(*args, **kwargs)

        monkeypatch.setattr(jobs, 'publish_new', publish)

    with pytest.raises(RuntimeError, match='directory changed'):
        cache.seal(KEY, source)
    assert parked and not list(parked[0].iterdir())
    assert not list(cache.root.iterdir())
    assert not list(cache.budget_root.iterdir())
    assert source.read_bytes() == original


@pytest.mark.parametrize('which', ['cache', 'budget'])
def test_seal_stop_priority(tmp_path, monkeypatch, which):
    source, cache = setup(tmp_path, monkeypatch)
    target = cache.root if which == 'cache' else cache.budget_root

    def stop():
        replace(target)
        return True

    cache.cancelled = stop
    with pytest.raises(jobs.RenderCancelled):
        cache.seal(KEY, source)
    assert not list(cache.root.iterdir())


def test_stable_seal_and_restart_reuse(tmp_path, monkeypatch):
    source, cache = setup(tmp_path, monkeypatch)
    target, metadata = cache.seal(KEY, source)
    restarted = jobs.ChunkCache(cache.root, budget_root=cache.budget_root)
    assert restarted.get(KEY) == (target, metadata)
    assert target.read_bytes() == source.read_bytes()
