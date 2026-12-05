"""A cache miss must not authorize duplicate work after a callback publishes."""
import hashlib
from pathlib import Path

import pytest

from carr_library.audio import jobs
from tests.audio.test_res12_quarantine_inventory import KEY, make_cache


@pytest.mark.parametrize('route', ['empty', 'quarantined'])
@pytest.mark.parametrize('change', ['complete', 'wav', 'receipt', 'mid', 'music', 'stop', 'unchanged'])
def test_late_publication_cannot_authorize_stale_miss(tmp_path, monkeypatch, route, change):
    cache, wav, receipt, mid = make_cache(tmp_path, corrupt=False)
    music = cache.root / (KEY + '.music.json')
    paths = (wav, receipt, mid, music)
    valid = {wav: wav.read_bytes(), receipt: receipt.read_bytes()}
    quarantine = cache.root / 'quarantine'
    old = []
    if route == 'empty':
        wav.unlink()
        receipt.unlink()
    else:
        # Keep a genuine damaged checkpoint and a valid replacement.
        receipt.write_bytes(b'not a JSON checkpoint\n')
        old = sorted((wav.read_bytes(), receipt.read_bytes()))
    observed = set()
    actual_lstat = Path.lstat
    acted = False
    new = {}

    def lstat(path, *args, **kwargs):
        try:
            return actual_lstat(path, *args, **kwargs)
        finally:
            if path in paths:
                observed.add(path)

    def cancelled():
        nonlocal acted
        if acted:
            return False
        ready = (observed == set(paths) if route == 'empty'
                 else quarantine.is_dir() and not any(p.exists() for p in paths))
        if not ready:
            return False
        acted = True
        if change in ('complete', 'stop'):
            new.update(valid)
        elif change == 'wav':
            new[wav] = valid[wav]
        elif change == 'receipt':
            new[receipt] = valid[receipt]
        elif change == 'mid':
            new[mid] = b'new MIDI'
        elif change == 'music':
            new[music] = b'{}\n'
        for path, data in new.items():
            path.write_bytes(data)
        return change == 'stop'

    monkeypatch.setattr(Path, 'lstat', lstat)
    cache.cancelled = cancelled
    if change == 'stop':
        with pytest.raises(jobs.RenderCancelled):
            cache.get(KEY)
    elif change == 'unchanged':
        assert cache.get(KEY) is None
    else:
        with pytest.raises(RuntimeError, match='changed during verification'):
            cache.get(KEY)
    assert acted
    assert {p: p.read_bytes() for p in paths if p.exists()} == new
    if route == 'quarantined':
        assert sorted(p.read_bytes() for p in quarantine.iterdir()) == old
    else:
        assert not quarantine.exists()

    if change in ('complete', 'stop'):
        cache.cancelled = lambda: False
        reused, record = cache.get(KEY)
        assert reused == wav
        assert record['sha256'] == hashlib.sha256(valid[wav]).hexdigest()
        assert {p: p.read_bytes() for p in paths if p.exists()} == new
