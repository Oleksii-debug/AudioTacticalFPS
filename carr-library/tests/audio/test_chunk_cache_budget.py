"""Retained corruption and complete sealed payloads obey the cache budget."""
import hashlib
import wave

import pytest

from carr_library.audio import jobs
from carr_library.audio.jobs import ChunkCache, RenderCancelled


def source(directory, *, name='incoming', frames=1600, companions=False):
    directory.mkdir(parents=True, exist_ok=True)
    audio = directory / (name + '.wav')
    with wave.open(str(audio), 'wb') as stream:
        stream.setparams((1, 2, 8000, frames, 'NONE', 'not compressed'))
        stream.writeframes(b'\x01\x00' * frames)
    if companions:
        audio.with_suffix('.mid').write_bytes(b'Synthetic MIDI companion\n' * 20)
        audio.with_suffix('.music.json').write_text('{"fixture":"Synthetic original score"}', encoding='utf-8')
    return audio


def key(value='fixture'):
    return hashlib.sha256(value.encode()).hexdigest()


def sizes(root):
    return sum(path.lstat().st_size for path in root.rglob('*') if path.is_file())


def contents(root):
    return {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in root.rglob('*') if path.is_file()}


def unlink_staging(audio, companions=False):
    audio.unlink()
    if companions:
        audio.with_suffix('.mid').unlink()
        audio.with_suffix('.music.json').unlink()


def corrupt(path):
    with path.open('r+b') as stream:
        stream.seek(-1, 2)
        original = stream.read(1)
        stream.seek(-1, 2)
        stream.write(bytes((original[0] ^ 1,)))


def test_restart_never_releases_quarantined_payload_budget(tmp_path):
    """Exact reproduction: the fourth 320044-byte WAV used to exceed 1 MiB."""
    root, allowance = tmp_path / 'cache', 1024**2
    identity = key()
    for number in range(3):
        cache = ChunkCache(root, disk_budget_bytes=allowance)
        assert cache.get(identity) is None
        staged = source(tmp_path / 'staging', name=f'piece-{number}', frames=160000)
        accepted, _ = cache.seal(identity, staged)
        unlink_staging(staged)
        assert sizes(root) <= allowance
        corrupt(accepted)
    cache = ChunkCache(root, disk_budget_bytes=allowance)
    assert cache.get(identity) is None
    before = contents(root)
    assert len(before) == 6  # Three corrupt WAVs and their original checkpoints.
    staged = source(tmp_path / 'staging', name='fourth-piece', frames=160000)
    with pytest.raises(RuntimeError, match='disk budget'):
        cache.seal(identity, staged)
    assert contents(root) == before
    assert cache.used == sizes(root)
    assert sizes(root) <= allowance
    assert staged.is_file()
    assert not (root / (identity + '.wav')).exists()
    assert not (root / (identity + '.json')).exists()


def test_metadata_and_both_companions_have_an_exact_prepublication_budget(tmp_path):
    staged = source(tmp_path / 'staging', companions=True)
    provenance = {'fixture': 'Незмінна синтетична перевірка'}
    reference = ChunkCache(tmp_path / 'reference')
    reference.seal(key(), staged, provenance=provenance, companions=('.mid', '.music.json'))
    required = sizes(reference.root)
    assert reference.used == required

    too_small = ChunkCache(tmp_path / 'too-small', disk_budget_bytes=required - 1)
    with pytest.raises(RuntimeError, match='disk budget'):
        too_small.seal(key(), staged, provenance=provenance, companions=('.mid', '.music.json'))
    assert list(too_small.root.iterdir()) == []
    exact = ChunkCache(tmp_path / 'exact', disk_budget_bytes=required)
    exact.seal(key(), staged, provenance=provenance, companions=('.mid', '.music.json'))
    assert exact.used == sizes(exact.root) == required
    reopened = ChunkCache(exact.root, disk_budget_bytes=required)
    assert reopened.used == required
    assert reopened.get(key()) is not None
    with pytest.raises(RuntimeError, match='disk budget'):
        reopened.reserve(1)


def test_large_staged_companion_fails_before_any_cache_publication(tmp_path):
    staged = source(tmp_path / 'staging', frames=32)
    staged.with_suffix('.mid').write_bytes(b'fixture' * 1024)
    cache = ChunkCache(tmp_path / 'cache', disk_budget_bytes=4096)
    before = contents(staged.parent)
    with pytest.raises(RuntimeError, match='disk budget'):
        cache.seal(key(), staged, companions=('.mid',))
    assert list(cache.root.iterdir()) == []
    assert contents(staged.parent) == before


def test_corrupt_companion_remains_accounted_and_valid_replacement_can_resume(tmp_path):
    staged = source(tmp_path / 'first', companions=True)
    cache = ChunkCache(tmp_path / 'cache')
    accepted, metadata = cache.seal(key(), staged, companions=('.mid', '.music.json'))
    unlink_staging(staged, companions=True)
    before_size = sizes(cache.root)
    corrupt(accepted.with_suffix('.mid'))
    assert cache.get(key()) is None
    quarantine = contents(cache.root / 'quarantine')
    assert len(quarantine) == 4
    assert cache.used == sizes(cache.root) == before_size
    replacement = source(tmp_path / 'replacement', companions=True)
    resumed = ChunkCache(cache.root, disk_budget_bytes=2 * before_size)
    restored, current = resumed.seal(key(), replacement, companions=('.mid', '.music.json'))
    assert current == metadata
    assert resumed.used == sizes(cache.root) == 2 * before_size
    assert resumed.get(key())[0] == restored
    assert contents(cache.root / 'quarantine') == quarantine
    assert ChunkCache(cache.root).used == 2 * before_size


@pytest.mark.parametrize('stop_after', [1, 2, 3])
def test_cancellation_between_companion_publications_cleans_only_new_links(tmp_path, monkeypatch, stop_after):
    staged = source(tmp_path / 'staging', companions=True)
    stopped = [False]
    cache = ChunkCache(tmp_path / 'cache', cancelled=lambda: stopped[0])
    publish = jobs.publish_new

    receipts = []

    def publish_then_cancel(source_path, destination, **kwargs):
        ownership = publish(source_path, destination, **kwargs)
        receipts.append(ownership)
        if len(receipts) == stop_after:
            stopped[0] = True
        # The real publisher now returns its original stage and parent
        # identities. Preserve that rollback authority through this spy.
        return ownership

    monkeypatch.setattr(jobs, 'publish_new', publish_then_cancel)
    before = contents(staged.parent)
    with pytest.raises(RenderCancelled):
        cache.seal(key(), staged, companions=('.mid', '.music.json'))
    assert len(receipts) == stop_after
    assert all(owner[1] and parent[1] for owner, parent in receipts)
    assert list(cache.root.iterdir()) == []
    assert cache.used == 0
    assert contents(staged.parent) == before
    monkeypatch.setattr(jobs, 'publish_new', publish)
    resumed = ChunkCache(cache.root)
    assert resumed.used == 0
    assert resumed.get(key()) is None
    resumed.seal(key(), staged, companions=('.mid', '.music.json'))
    assert resumed.get(key()) is not None
    assert contents(staged.parent) == before


def test_failed_companion_publication_does_not_charge_or_leave_partial_payload(tmp_path, monkeypatch):
    staged = source(tmp_path / 'staging', companions=True)
    cache = ChunkCache(tmp_path / 'cache')
    publish = jobs.publish_new
    calls = [0]

    def fail_second(source_path, destination, **kwargs):
        calls[0] += 1
        if calls[0] == 2:
            raise OSError('Synthetic publication failure')
        return publish(source_path, destination, **kwargs)

    monkeypatch.setattr(jobs, 'publish_new', fail_second)
    with pytest.raises(OSError, match='publication failure'):
        cache.seal(key(), staged, companions=('.mid', '.music.json'))
    assert list(cache.root.iterdir()) == []
    assert cache.used == 0


def test_failed_checkpoint_durability_still_accounts_retained_payload(tmp_path, monkeypatch):
    staged = source(tmp_path / 'staging', companions=True)
    cache = ChunkCache(tmp_path / 'cache')
    write_json = jobs.atomic_json

    def write_then_fail(path, value, **kwargs):
        write_json(path, value, **kwargs)
        raise OSError('Synthetic checkpoint durability failure')

    monkeypatch.setattr(jobs, 'atomic_json', write_then_fail)
    with pytest.raises(OSError, match='durability failure'):
        cache.seal(key(), staged, companions=('.mid', '.music.json'))
    # A published receipt may already describe a complete reusable payload.
    # Reporting uncertain durability must preserve every component it names.
    assert {p.name for p in cache.root.iterdir()} == {
        key() + suffix for suffix in ('.wav', '.json', '.mid', '.music.json')}
    retained = contents(cache.root)
    identities = {p.name: (p.stat().st_ino, p.stat().st_mtime_ns)
                  for p in cache.root.iterdir()}
    retained_bytes = sizes(cache.root)
    assert cache.used == retained_bytes > 0
    monkeypatch.setattr(jobs, 'atomic_json', write_json)
    restarted = ChunkCache(cache.root, disk_budget_bytes=retained_bytes)
    accepted, metadata = restarted.get(key())
    assert metadata['sha256'] == hashlib.sha256(staged.read_bytes()).hexdigest()
    assert contents(cache.root) == retained
    assert {p.name: (p.stat().st_ino, p.stat().st_mtime_ns)
            for p in cache.root.iterdir()} == identities
    assert restarted.used == retained_bytes
    with pytest.raises(RuntimeError, match='disk budget'):
        restarted.reserve(1)

    # Only actual corruption requires quarantine; those bytes still consume
    # the budget when the next valid replacement is published alongside them.
    corrupt(accepted.with_suffix('.mid'))
    assert restarted.get(key()) is None
    preserved = contents(cache.root / 'quarantine')
    assert len(preserved) == 4
    assert restarted.used == sizes(cache.root) == retained_bytes
    cache.seal(key(), staged, companions=('.mid', '.music.json'))
    assert cache.get(key()) is not None
    assert contents(cache.root / 'quarantine') == preserved
    assert cache.used == sizes(cache.root) == 2 * retained_bytes


@pytest.mark.parametrize('provenance', [{'fixture': 'x' * 65536}, {'invalid': float('nan')}])
def test_unreadable_metadata_is_rejected_before_publishing_any_payload(tmp_path, provenance):
    staged = source(tmp_path / 'staging', companions=True)
    cache = ChunkCache(tmp_path / 'cache')
    with pytest.raises(ValueError):
        cache.seal(key(), staged, provenance=provenance, companions=('.mid', '.music.json'))
    assert list(cache.root.iterdir()) == []


@pytest.mark.parametrize('allowance', [True, -1, 1.0, float('nan'), float('inf')])
def test_invalid_budget_is_rejected_before_creating_cache(tmp_path, allowance):
    root = tmp_path / 'not-created'
    with pytest.raises(ValueError, match='disk budget'):
        ChunkCache(root, disk_budget_bytes=allowance)
    assert not root.exists()


def test_growing_corruption_is_counted_before_regeneration(tmp_path):
    staged = source(tmp_path / 'staging', frames=128)
    cache = ChunkCache(tmp_path / 'cache', disk_budget_bytes=4096)
    accepted, _ = cache.seal(key(), staged)
    unlink_staging(staged)
    with accepted.open('ab') as stream:
        stream.write(b'corrupt-extra' * 500)
    assert cache.get(key()) is None
    assert cache.used == sizes(cache.root) > 4096
    preserved = contents(cache.root)
    with pytest.raises(RuntimeError, match='disk budget'):
        cache.reserve(1)
    assert contents(cache.root) == preserved
