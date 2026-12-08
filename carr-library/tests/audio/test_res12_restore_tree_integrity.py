"""Real Audio Studio snapshot restore must validate the actual staged tree."""
import hashlib
import json
import os
from pathlib import Path
import time
import wave

import pytest

from carr_library.audio import backup, jobs
from carr_library.ui.audio_studio import StudioController

CACHE = 'audio/cache/' + 'a' * 64 + '.wav'
RENDER = 'audio/renders/' + 'b' * 64 + '/output.wav'
PROJECT = 'studio/project.json'
RECOVERY = 'studio/project.json.recovery.json'


def _wav(path, frames):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(8000)
        stream.writeframes(b'\x01\x00' * frames)


def _snapshot(tmp_path, frames, compatible=True):
    root = tmp_path / 'audio'
    root.mkdir()
    controller = StudioController(private_root=tmp_path / 'private')
    controller.new('Оригінал.\r\nSecond line.', title='Portable audio')
    controller.configure(output_dir=root)
    file = tmp_path / 'studio.json'
    controller.save(file)
    controller.draft.replace_literal('Оригінал', 'Оригіна́л')
    controller.save_recovery()
    recovery = file.with_name(file.name + '.recovery.json')
    if not compatible:
        value = json.loads(recovery.read_bytes())
        value['base_sha256'] = '0' * 64
        recovery.write_bytes(backup._json(value))
    cache = root / 'cache' / ('a' * 64 + '.wav')
    rendered = root / 'renders' / ('b' * 64) / 'output.wav'
    _wav(cache, frames)
    _wav(rendered, 41)
    originals = {file: file.read_bytes(), recovery: recovery.read_bytes(),
                 cache: cache.read_bytes(), rendered: rendered.read_bytes()}
    snapshot = tmp_path / 'snapshot.zip'
    backup.backup_project(file, snapshot, project_dir=root)
    return snapshot, originals


def _mutate(path, *, title=False):
    data = path.read_bytes()
    stamp = path.stat()
    if title:
        changed = data.replace(b'Portable audio', b'Portable audiX', 1)
    else:
        changed = data[:-1] + bytes([data[-1] ^ 1])
    assert changed != data and len(changed) == len(data)
    path.write_bytes(changed)
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))


@pytest.mark.parametrize('point', ['project', 'recovery', 'cache', 'render', 'extra-file',
    'extra-dir', 'outer-extra', 'missing-cache', 'missing-recovery'])
@pytest.mark.parametrize('frames', [23, 524298])
def test_restore_rejects_mutated_stage(tmp_path, point, frames):
    snapshot, originals = _snapshot(tmp_path, frames)
    source_before = snapshot.read_bytes()
    target = tmp_path / 'restored'
    changed = False

    def after_extraction(_):
        nonlocal changed
        if changed:
            return
        outer = next(tmp_path.glob('.audio-restore-*'))
        stage = outer / 'project'
        if not (stage / RECOVERY).exists():
            return
        changed = True
        if point == 'project':
            _mutate(stage / PROJECT, title=True)
        elif point == 'recovery':
            _mutate(stage / RECOVERY, title=True)
        elif point == 'cache':
            _mutate(stage / CACHE)
        elif point == 'render':
            _mutate(stage / RENDER)
        elif point == 'extra-file':
            (stage / 'audio' / 'foreign.txt').write_bytes(b'foreign')
        elif point == 'extra-dir':
            (stage / 'audio' / 'foreign').mkdir()
        elif point == 'outer-extra':
            (outer / 'foreign.txt').write_bytes(b'foreign')
        elif point == 'missing-cache':
            (stage / CACHE).unlink()
        else:
            (stage / RECOVERY).unlink()

    with pytest.raises((ValueError, FileNotFoundError), match='[Ss]napshot|[Rr]estore|No such file|cannot find'):
        backup.restore_project(snapshot, target, on_status=after_extraction)
    assert changed and not target.exists()
    assert snapshot.read_bytes() == source_before
    assert all(path.read_bytes() == data for path, data in originals.items())
    assert not list(tmp_path.glob('.audio-restore-*'))


@pytest.mark.parametrize('compatible', [False, True])
@pytest.mark.parametrize('frames', [23, 524298])
def test_exact_tree_and_relocated_metadata(tmp_path, frames, compatible):
    snapshot, originals = _snapshot(tmp_path, frames, compatible)
    before = snapshot.read_bytes()
    target = tmp_path / 'restored'
    result = backup.restore_project(snapshot, target)
    stage = target / 'project'
    assert (stage / CACHE).read_bytes() == originals[tmp_path / 'audio' / 'cache' / ('a' * 64 + '.wav')]
    assert (stage / RENDER).read_bytes() == originals[tmp_path / 'audio' / 'renders' / ('b' * 64) / 'output.wav']
    p = json.loads((stage / PROJECT).read_bytes())
    assert p['output_dir'] == str(stage / 'audio')
    assert result['recovery_relocated'] is compatible
    if compatible:
        r = json.loads((stage / RECOVERY).read_bytes())
        assert r['base_sha256'] == hashlib.sha256((stage / PROJECT).read_bytes()).hexdigest()
        assert r['project']['output_dir'] == str(stage / 'audio')
    else:
        assert (stage / RECOVERY).read_bytes() == originals[tmp_path / 'studio.json.recovery.json']
    receipt = json.loads((stage / 'restore-manifest.json').read_bytes())
    assert receipt['project_sha256'] == hashlib.sha256((stage / PROJECT).read_bytes()).hexdigest()
    assert {x.relative_to(stage).as_posix() for x in stage.rglob('*') if x.is_file()} == {
        PROJECT, RECOVERY, CACHE, RENDER, 'restore-manifest.json'}
    assert snapshot.read_bytes() == before
    assert all(path.read_bytes() == data for path, data in originals.items())


@pytest.mark.parametrize('point', [PROJECT, RECOVERY, 'restore-manifest.json'])
def test_relocated_metadata_mutation_during_directory_flush(tmp_path, monkeypatch, point):
    snapshot, originals = _snapshot(tmp_path, 23)
    before = snapshot.read_bytes()
    target = tmp_path / 'restored'
    real_sync = backup._sync_directory
    changed = False

    def sync(directory):
        nonlocal changed
        real_sync(directory)
        if not changed and directory.name == 'studio':
            changed = True
            _mutate(directory.parent / point)

    monkeypatch.setattr(backup, '_sync_directory', sync)
    with pytest.raises(ValueError, match='Restored snapshot file differs'):
        backup.restore_project(snapshot, target)
    assert changed and not target.exists()
    assert snapshot.read_bytes() == before
    assert all(path.read_bytes() == data for path, data in originals.items())
    assert not list(tmp_path.glob('.audio-restore-*'))


def test_stop_during_restored_tree_readback(tmp_path, monkeypatch):
    snapshot, originals = _snapshot(tmp_path, 524298)
    before = snapshot.read_bytes()
    target = tmp_path / 'restored'
    real_hash = jobs.sha256_file
    hashing = False
    checks = 0

    def cancel():
        nonlocal checks
        if not hashing:
            return False
        checks += 1
        return checks == 2

    def readback(path, **kwargs):
        nonlocal hashing
        hashing = True
        try:
            return real_hash(path, **kwargs)
        finally:
            hashing = False

    monkeypatch.setattr(backup, 'sha256_file', readback, raising=False)
    with pytest.raises(jobs.RenderCancelled):
        backup.restore_project(snapshot, target, cancelled=cancel)
    assert checks == 2 and not target.exists()
    assert snapshot.read_bytes() == before
    assert all(path.read_bytes() == data for path, data in originals.items())
    assert not list(tmp_path.glob('.audio-restore-*'))


@pytest.mark.parametrize('point', [PROJECT, RECOVERY, CACHE, RENDER,
                                   'restore-manifest.json', 'extra-file', 'cancel'])
@pytest.mark.parametrize('probe', [1, 2])
def test_restore_revalidates_nested_tree_after_publication_stop_probe(
        tmp_path, monkeypatch, point, probe):
    snapshot, originals = _snapshot(tmp_path, 23)
    before = snapshot.read_bytes()
    target = tmp_path / 'restored'
    real_publish = backup.publish_noreplace
    active = False
    checks = 0

    def publish(source, destination, **kwargs):
        nonlocal active
        active = True
        try:
            return real_publish(source, destination, **kwargs)
        finally:
            active = False

    def cancel():
        nonlocal checks
        if active:
            checks += 1
            if checks == probe:
                if point == 'cancel':
                    return True
                stage = next(tmp_path.glob('.audio-restore-*')) / 'project'
                if point == 'extra-file':
                    (stage / 'audio' / 'foreign.txt').write_bytes(b'foreign')
                else:
                    path = stage / point
                    path.write_bytes(path.read_bytes() + b'late')
        return False

    monkeypatch.setattr(backup, 'publish_noreplace', publish)
    if point == 'cancel':
        with pytest.raises(jobs.RenderCancelled):
            backup.restore_project(snapshot, target, cancelled=cancel)
    else:
        with pytest.raises(ValueError, match='Restored snapshot tree changed'):
            backup.restore_project(snapshot, target, cancelled=cancel)
    assert checks == probe and not target.exists()
    assert snapshot.read_bytes() == before
    assert all(path.read_bytes() == data for path, data in originals.items())
    assert not list(tmp_path.glob('.audio-restore-*'))



def _mutate_preserving_ordinary_identity(path):
    identity = jobs._replacement_identity(path.lstat())
    # NTFS ChangeTime must differ even on a coarse system timer.
    if os.name == 'nt':
        time.sleep(0.06)
    _mutate(path)
    if os.name == 'nt':
        assert jobs._replacement_identity(path.lstat()) == identity


def _assert_rejected_restore(tmp_path, snapshot, before, originals, target):
    assert not target.exists()
    assert snapshot.read_bytes() == before
    assert all(path.read_bytes() == data for path, data in originals.items())
    assert not list(tmp_path.glob('.audio-restore-*'))


@pytest.mark.parametrize('point', [PROJECT, RECOVERY, CACHE, RENDER, 'restore-manifest.json'])
def test_restore_rejects_timestamp_preserving_file_after_hash(tmp_path, monkeypatch, point):
    snapshot, originals = _snapshot(tmp_path, 23)
    before = snapshot.read_bytes()
    target = tmp_path / 'restored'
    real_hash = backup.sha256_file
    changed = False

    def readback(path, **kwargs):
        nonlocal changed
        digest = real_hash(path, **kwargs)
        stage = next(tmp_path.glob('.audio-restore-*')) / 'project'
        if path == stage / point and not changed:
            changed = True
            _mutate_preserving_ordinary_identity(path)
        return digest

    monkeypatch.setattr(backup, 'sha256_file', readback)
    with pytest.raises(ValueError, match='Restored snapshot tree changed'):
        backup.restore_project(snapshot, target)
    assert changed
    _assert_rejected_restore(tmp_path, snapshot, before, originals, target)


@pytest.mark.parametrize('point', [PROJECT, RECOVERY, CACHE, RENDER, 'restore-manifest.json'])
@pytest.mark.parametrize('probe', [1, 2])
def test_restore_rejects_timestamp_preserving_file_at_publication(tmp_path, monkeypatch, point, probe):
    snapshot, originals = _snapshot(tmp_path, 23)
    before = snapshot.read_bytes()
    target = tmp_path / 'restored'
    real_publish = backup.publish_noreplace
    active = False
    checks = 0

    def publish(source, destination, **kwargs):
        nonlocal active
        active = True
        try:
            return real_publish(source, destination, **kwargs)
        finally:
            active = False

    def stop():
        nonlocal checks
        if active:
            checks += 1
            if checks == probe:
                stage = next(tmp_path.glob('.audio-restore-*')) / 'project'
                _mutate_preserving_ordinary_identity(stage / point)
        return False

    monkeypatch.setattr(backup, 'publish_noreplace', publish)
    with pytest.raises(ValueError, match='Restored snapshot tree changed'):
        backup.restore_project(snapshot, target, cancelled=stop)
    assert checks == probe
    _assert_rejected_restore(tmp_path, snapshot, before, originals, target)


@pytest.mark.parametrize('kind', ['file', 'directory'])
@pytest.mark.parametrize('probe', [1, 2])
def test_restore_rejects_timestamp_preserving_directory_change(tmp_path, monkeypatch, kind, probe):
    snapshot, originals = _snapshot(tmp_path, 23)
    before = snapshot.read_bytes()
    target = tmp_path / 'restored'
    real_publish = backup.publish_noreplace
    active = False
    checks = 0

    def publish(source, destination, **kwargs):
        nonlocal active
        active = True
        try:
            return real_publish(source, destination, **kwargs)
        finally:
            active = False

    def stop():
        nonlocal checks
        if active:
            checks += 1
            if checks == probe:
                directory = next(tmp_path.glob('.audio-restore-*')) / 'project' / 'audio'
                stamp = directory.stat()
                if kind == 'directory':
                    (directory / 'foreign').mkdir()
                else:
                    (directory / 'foreign.txt').write_bytes(b'foreign')
                os.utime(directory, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        return False

    monkeypatch.setattr(backup, 'publish_noreplace', publish)
    with pytest.raises(ValueError, match='Restored snapshot tree changed'):
        backup.restore_project(snapshot, target, cancelled=stop)
    assert checks == probe
    _assert_rejected_restore(tmp_path, snapshot, before, originals, target)


def _seal_child_at_receipt(cache_path, source, key, boundary, companions):
    """Terminate the actual writer without invoking its exception cleanup."""
    original = jobs.atomic_json

    def interrupt(path, value, **kwargs):
        if Path(path) != Path(cache_path) / (key + '.json'):
            return original(path, value, **kwargs)
        if boundary == 'before':
            os._exit(73)
        original(path, value, **kwargs)
        os._exit(73)

    jobs.atomic_json = interrupt
    jobs.ChunkCache(Path(cache_path)).seal(key, Path(source), companions=companions)
    os._exit(74)


@pytest.mark.parametrize('boundary', ['before', 'after'])
@pytest.mark.parametrize('companions', [(), ('.mid', '.music.json')])
def test_audio_chunk_receipt_real_process_death(tmp_path, boundary, companions):
    """A committed chunk survives death; uncommitted bytes cannot become a hit."""
    from multiprocessing import get_context

    cache_path = tmp_path / 'cache'
    first, second = '1' * 64, '2' * 64
    source = tmp_path / 'first.wav'
    next_source = tmp_path / 'second.wav'
    _wav(source, 41)
    _wav(next_source, 83)
    for suffix in companions:
        # These are opaque companion payloads for the cache contract only.
        next_source.with_suffix(suffix).write_bytes(('synthetic' + suffix).encode())
    originals = {p: p.read_bytes() for p in tmp_path.iterdir() if p.is_file()}
    initial = jobs.ChunkCache(cache_path)
    initial.seal(first, source)
    first_paths = [cache_path / (first + suffix) for suffix in ('.wav', '.json')]
    first_snapshot = {p: (p.read_bytes(), jobs.file_identity(p.stat())) for p in first_paths}
    worker = get_context('spawn').Process(
        target=_seal_child_at_receipt,
        args=(cache_path, next_source, second, boundary, companions),
    )
    worker.start()
    try:
        worker.join(60)
        assert not worker.is_alive(), 'writer did not reach the receipt boundary'
        assert worker.exitcode == 73
    finally:
        if worker.is_alive():
            worker.kill()
        worker.join()
        worker.close()
    payloads = [cache_path / (second + suffix) for suffix in ('.wav', *companions)]
    receipt = cache_path / (second + '.json')
    assert all(p.is_file() for p in payloads)
    assert receipt.exists() == (boundary == 'after')
    published = {p: (p.read_bytes(), jobs.file_identity(p.stat())) for p in payloads}
    if boundary == 'after':
        published[receipt] = (receipt.read_bytes(), jobs.file_identity(receipt.stat()))
    reopened = jobs.ChunkCache(cache_path)
    first_hit = reopened.get(first)
    assert first_hit is not None
    assert first_hit[1]['sha256'] == hashlib.sha256(originals[source]).hexdigest()
    result = reopened.get(second)
    if boundary == 'before':
        assert result is None
        assert not receipt.exists()
        assert all(not p.exists() for p in payloads)
        quarantine = cache_path / 'quarantine'
        for path, (data, _) in published.items():
            matches = list(quarantine.glob(path.name + '.*'))
            assert len(matches) == 1
            assert matches[0].read_bytes() == data
        # An uncommitted payload may be rendered again; no prior receipt was
        # accepted. A subsequent seal is the only new accepted publication.
        reopened.seal(second, next_source, companions=companions)
        result = reopened.get(second)
    else:
        assert not (cache_path / 'quarantine').exists()
        for path, (data, identity) in published.items():
            assert path.read_bytes() == data
            assert jobs.file_identity(path.stat()) == identity
    assert result is not None
    assert result[1]['sha256'] == hashlib.sha256(originals[next_source]).hexdigest()
    assert result[1]['frames'] == 83
    for companion in result[1]['companions']:
        suffix = companion['name'][len(second):]
        assert companion['sha256'] == hashlib.sha256(originals[next_source.with_suffix(suffix)]).hexdigest()
    assert len(result[1]['companions']) == len(companions)
    for path, (data, identity) in first_snapshot.items():
        assert path.read_bytes() == data
        assert jobs.file_identity(path.stat()) == identity
    for path, data in originals.items():
        assert path.read_bytes() == data
