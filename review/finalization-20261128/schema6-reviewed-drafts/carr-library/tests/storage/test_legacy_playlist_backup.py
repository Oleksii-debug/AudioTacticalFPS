"""Real small PCM/history roundtrips; the separate large gate measures >512 MiB."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import wave

import pytest

from tests.storage.backup_compat_fixture import released_v5_snapshot

from carr_library.application import LibraryApp
from carr_library.audio.legacy_playlist_state import (
    NAME, MAX_STATE_BYTES, decode_queue, validate_queue, validate_historical)
from carr_library.backup_historical import (
    DIRECTORY, validate_manifest, validate_state_tree, _validate_queue)
from carr_library.library_backup import create_backup, verify_backup, restore_backup


def _raw(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False) + '\n').encode()


def _queue(item):
    return dict(schema='carr-playback-queue/1', items=[item, dict(item, label='Repeated original')],
                index=1, frame=7, volume=41, muted=True, balance=-.25, skips=[7, 43],
                output=dict(index=127, name='Previous output', interface='old-device-interface',
                            manufacturer=1, product=2, driver=3, channels=2))


def _seal(folder, value):
    raw = _raw(value)
    (folder / 'manifest.json').write_bytes(raw)
    return sha256(raw).hexdigest()


def _archive(tmp_path, *, width=2):
    app = LibraryApp(tmp_path / 'source library')
    folder = tmp_path / 'legacy backup'
    create_backup(app, folder)
    metadata = json.loads((folder / 'manifest.json').read_bytes())
    assert metadata['version'] == 2
    released_v5_snapshot(folder, metadata)
    selected = tmp_path / 'source.wav'
    with wave.open(str(selected), 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(width)
        out.setframerate(8000)
        out.writeframes(bytes(range(width)) * 32)
    raw = selected.read_bytes()
    digest = sha256(raw).hexdigest()
    filename = 'state/studio/inputs/' + digest + '.audio'
    target = folder / filename
    target.parent.mkdir(parents=True)
    target.write_bytes(raw)
    row = dict(filename=filename, label='Український запис', sha256=digest,
               size_bytes=len(raw), frames=32, sample_rate=8000, channels=1,
               sample_width=width)
    queue = _queue(row)
    path = folder / NAME
    path.parent.mkdir(parents=True)
    path.write_bytes(_raw(queue))
    metadata.update(version=4, generated_audio_included=False, sidecars=[
        dict(filename=filename, size_bytes=len(raw), sha256=digest),
        dict(filename=NAME, size_bytes=path.stat().st_size, sha256=sha256(path.read_bytes()).hexdigest())])
    return app, folder, metadata, queue, _seal(folder, metadata)


@pytest.mark.parametrize('width', [1, 2, 3, 4], ids=['pcm8', 'pcm16', 'pcm24', 'pcm32'])
def test_historical_queue_exact_pcm_and_raw_settings_survive_restore_and_rebackup(tmp_path, width):
    app, source, manifest, queue, pin = _archive(tmp_path, width=width)
    before = {str(p.relative_to(source)): p.read_bytes() for p in source.rglob('*') if p.is_file()}
    verify_backup(source, pin)
    assert before == {str(p.relative_to(source)): p.read_bytes() for p in source.rglob('*') if p.is_file()}
    restored = restore_backup(source, tmp_path / 'restored', pin)
    assert not (restored / NAME).exists()
    archive = restored / DIRECTORY / pin
    original = archive / 'files' / sha256(NAME.encode()).hexdigest()
    assert original.read_bytes() == _raw(queue)
    item = queue['items'][0]
    stored = archive / 'files' / sha256(item['filename'].encode()).hexdigest()
    assert sha256(stored.read_bytes()).hexdigest() == item['sha256']
    validate_state_tree(restored)
    again = tmp_path / 'again'
    digest = create_backup(LibraryApp(restored), again)
    verify_backup(again, digest)
    final = restore_backup(again, tmp_path / 'final', digest)
    assert (final / DIRECTORY / pin / 'files' / original.name).read_bytes() == original.read_bytes()
    assert not (final / NAME).exists()


@pytest.mark.parametrize('damage', ['missing', 'wrong-sha', 'wrong-size', 'wrong-pcm'],
                         ids=['missing', 'wrong-sha', 'wrong-size', 'wrong-pcm'])
def test_historical_queue_rejects_missing_or_changed_media(tmp_path, damage):
    _app, source, metadata, queue, _pin = _archive(tmp_path)
    item = queue['items'][0]
    if damage == 'missing':
        metadata['sidecars'] = [row for row in metadata['sidecars'] if row['filename'] == NAME]
        (source / item['filename']).unlink()
    elif damage == 'wrong-sha':
        for row in queue['items']:
            row['sha256'] = 'a' * 64
            row['filename'] = 'state/studio/inputs/' + 'a' * 64 + '.audio'
    elif damage == 'wrong-size':
        for row in queue['items']:
            row['size_bytes'] += 1
    else:
        for row in queue['items']:
            row['frames'] -= 1
    raw = _raw(queue)
    (source / NAME).write_bytes(raw)
    entry = next(row for row in metadata['sidecars'] if row['filename'] == NAME)
    entry.update(size_bytes=len(raw), sha256=sha256(raw).hexdigest())
    with pytest.raises(ValueError):
        restore_backup(source, tmp_path / 'refused', _seal(source, metadata))
    assert not (tmp_path / 'refused').exists()


def test_queue_schema_limits_precede_item_construction(tmp_path):
    _, _, _, queue, _ = _archive(tmp_path)
    queue['items'] = [object()] * 257
    with pytest.raises(ValueError, match='Unsupported'):
        validate_queue(queue)
    with pytest.raises(ValueError, match='byte allowance'):
        decode_queue(b' ' * (MAX_STATE_BYTES + 1))


@pytest.mark.parametrize('field,value', [
    ('frame', True), ('index', -1), ('volume', float('nan')),
    ('balance', float('inf')), ('skips', [1]), ('output', {'index': 0}),
], ids=['bool-frame', 'negative-index', 'nan-volume', 'infinite-balance', 'skips', 'output'])
def test_queue_bad_passive_fields_never_become_device_or_cursor_authority(tmp_path, field, value):
    _, _, _, queue, _ = _archive(tmp_path)
    queue[field] = value
    with pytest.raises(ValueError):
        validate_queue(queue)


def test_queue_duplicate_json_fields_and_traversal_fail_before_path_use(tmp_path):
    _, source, metadata, queue, _ = _archive(tmp_path)
    raw = _raw(queue).replace(b'"frame": 7', b'"frame": 7, "frame": 8')
    with pytest.raises(ValueError):
        decode_queue(raw)
    queue['items'][0]['filename'] = '../external.wav'
    with pytest.raises(ValueError):
        validate_queue(queue)
    called = []
    without_queue = [row for row in metadata['sidecars'] if row['filename'] != NAME]
    assert validate_historical(without_queue, lambda name: called.append(name)) == frozenset()
    assert not called


def test_declared_large_input_allowance_is_conditional_on_exact_queue_references(tmp_path, monkeypatch):
    # Envelope-only budget test: no sparse file or fabricated execution claim.
    _, source, metadata, queue, _ = _archive(tmp_path)
    extra = dict(filename='state/studio/inputs/' + 'b' * 64 + '.audio',
                 size_bytes=513 * 1024**2, sha256='b' * 64)
    metadata['sidecars'].append(extra)
    validate_manifest(metadata)  # The subsequent content pass must settle the allowance.
    import carr_library.audio.legacy_playlist_state as schema
    monkeypatch.setattr(schema, 'validate_historical',
                        lambda entries, resolve, cancelled: frozenset([queue['items'][0]['filename']]))
    with pytest.raises(ValueError, match='Unreferenced'):
        _validate_queue(source, metadata, stored=False, cancelled=lambda: False)
    metadata['sidecars'] = [row for row in metadata['sidecars'] if row['filename'] != NAME]
    with pytest.raises(ValueError, match='byte budgets'):
        validate_manifest(metadata)


def test_cancelled_queue_hash_never_acknowledges_or_rewrites_original(tmp_path):
    _, source, metadata, _, _ = _archive(tmp_path)
    before = {str(p): p.read_bytes() for p in source.rglob('*') if p.is_file()}
    count = 0
    def cancelled():
        nonlocal count
        count += 1
        return count >= 5
    with pytest.raises(InterruptedError):
        validate_historical(metadata['sidecars'], lambda name: source / name, cancelled=cancelled)
    assert before == {str(p): p.read_bytes() for p in source.rglob('*') if p.is_file()}


def test_standalone_pcm_verification_refuses_actual_close_boundary_rewrite(tmp_path, monkeypatch):
    from contextlib import contextmanager
    import os
    from carr_library.audio import legacy_playlist_state as schema
    _, source, _, queue, _ = _archive(tmp_path)
    row = queue['items'][0]
    path = source / row['filename']
    real = schema.verified_reader
    changed = []
    @contextmanager
    def after_verified_close(selected, **options):
        with real(selected, **options) as stream:
            yield stream
        if Path(selected) == path and not changed:
            before = path.stat()
            with path.open('r+b') as stream:
                stream.seek(-2, os.SEEK_END)
                stream.write(b'\x15\x71')
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            changed.append(path)
    monkeypatch.setattr(schema, 'verified_reader', after_verified_close)
    with pytest.raises(ValueError, match='before verification was acknowledged'):
        schema.verify_pcm(path, row)
    assert changed == [path]
    assert sha256(path.read_bytes()).hexdigest() != row['sha256']



def test_standalone_pcm_rechecks_bytes_when_final_metadata_pin_is_unchanged(tmp_path, monkeypatch):
    """Actual bytes remain authority even when a native timestamp pin repeats."""
    from contextlib import contextmanager
    import os
    from carr_library.audio import legacy_playlist_state as schema
    _, source, _, queue, _ = _archive(tmp_path)
    row = queue['items'][0]
    path = source / row['filename']
    captured = schema.native_identity(path)
    original, changes = schema.verified_reader, []

    @contextmanager
    def replace_bytes_after_close(selected, **options):
        with original(selected, **options) as stream:
            yield stream
        if Path(selected) == path and not changes:
            before = path.stat()
            with path.open('r+b') as writer:
                writer.seek(-2, os.SEEK_END)
                writer.write(b'\x35\x27')
                writer.flush()
                os.fsync(writer.fileno())
            os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
            changes.append(path)
    monkeypatch.setattr(schema, 'verified_reader', replace_bytes_after_close)
    # Simulate only the observed metadata equality. The PCM bytes, independent
    # reopened reader and their checksum are real on both Windows and POSIX.
    monkeypatch.setattr(schema, 'native_identity', lambda selected: captured)
    monkeypatch.setattr('carr_library.native_file_metadata.stream_change_time',
                        lambda stream: captured[-1])
    with pytest.raises(ValueError, match='before verification was acknowledged'):
        schema.verify_pcm(path, row)
    assert changes == [path]
    assert path.stat().st_size == row['size_bytes']
    assert sha256(path.read_bytes()).hexdigest() != row['sha256']


def test_standalone_pcm_second_content_pass_remains_cancellable(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from carr_library.audio import legacy_playlist_state as schema
    _, source, _, queue, _ = _archive(tmp_path)
    row = queue['items'][0]
    path = source / row['filename']
    before = path.read_bytes()
    original, entries, active = schema.verified_reader, [], []

    @contextmanager
    def observed_reader(selected, **options):
        with original(selected, **options) as stream:
            entries.append(Path(selected))
            active.append(stream)
            try:
                yield stream
            finally:
                active.pop()
    monkeypatch.setattr(schema, 'verified_reader', observed_reader)
    # First content read, then the metadata-only identity reader, followed by
    # the second bounded content pass. No wall-clock sleep coordinates this.
    def cancelled():
        return bool(active and len(entries) >= 3)
    with pytest.raises(InterruptedError, match='cancelled'):
        schema.verify_pcm(path, row, cancelled=cancelled)
    assert len(entries) == 3 and not active
    assert path.read_bytes() == before


def _version2(value):
    value = deepcopy(value)
    value['schema'] = 'carr-playback-queue/2'
    value['skips'] = [1, 3600]
    value['output'] = dict(index=255, endpoint_id='released-passive-endpoint', name='Пристрій 😀',
        channels=2, manufacturer=3, product=4, driver_version=5, formats=6, support=7)
    return value


def test_released_v2_queue_survives_real_full_restore_and_rebackup_passively(tmp_path, monkeypatch):
    _app, source, manifest, queue, _ = _archive(tmp_path)
    queue = _version2(queue)
    saved = _raw(queue)
    (source / NAME).write_bytes(saved)
    entry = next(row for row in manifest['sidecars'] if row['filename'] == NAME)
    entry.update(size_bytes=len(saved), sha256=sha256(saved).hexdigest())
    pin = _seal(source, manifest)
    original_pcm = (source / queue['items'][0]['filename']).read_bytes()
    def forbidden(*args, **kwargs):
        raise AssertionError('Restoring historical queue data activated audio.')
    with monkeypatch.context() as scoped:
        scoped.setattr('carr_library.audio.player.WavePlayer', forbidden)
        verify_backup(source, pin)
        restored = restore_backup(source, tmp_path / 'restored-v2', pin)
        archive = restored / DIRECTORY / pin
        retained = archive / 'files' / sha256(NAME.encode()).hexdigest()
        assert retained.read_bytes() == saved
        assert not (restored / NAME).exists()
        again = tmp_path / 'again-v2'
        second_pin = create_backup(LibraryApp(restored), again)
        verify_backup(again, second_pin)
        final = restore_backup(again, tmp_path / 'final-v2', second_pin)
    original_name = sha256(queue['items'][0]['filename'].encode()).hexdigest()
    assert (final / DIRECTORY / pin / 'files' / original_name).read_bytes() == original_pcm
    assert (final / DIRECTORY / pin / 'files' / retained.name).read_bytes() == saved
    assert decode_queue(saved) == queue


@pytest.mark.parametrize('damage', [
    'old-fields', 'extra-endpoint', 'bool-index', 'large-index', 'empty-endpoint',
    'large-endpoint', 'channels-zero', 'negative-capability', 'large-capability',
    'old-small-skip', 'large-skip', 'bool-skip',
])
def test_released_v2_shape_cannot_be_confused_with_old_or_current_device_authority(tmp_path, damage):
    _, _, _, old, _ = _archive(tmp_path)
    value = _version2(old)
    output = value['output']
    if damage == 'old-fields':
        value['output'] = old['output']
    elif damage == 'extra-endpoint':
        output['executable'] = 'must-not-run'
    elif damage == 'bool-index':
        output['index'] = True
    elif damage == 'large-index':
        output['index'] = 256
    elif damage == 'empty-endpoint':
        output['endpoint_id'] = ''
    elif damage == 'large-endpoint':
        output['endpoint_id'] = 'x' * 4096
    elif damage == 'channels-zero':
        output['channels'] = 0
    elif damage == 'negative-capability':
        output['support'] = -1
    elif damage == 'large-capability':
        output['formats'] = 2**32
    elif damage == 'old-small-skip':
        value['skips'] = [.1, 30]
    elif damage == 'large-skip':
        value['skips'] = [1, 3601]
    else:
        value['skips'] = [True, 30]
    with pytest.raises(ValueError):
        validate_queue(value)
    assert validate_queue(old) == old
