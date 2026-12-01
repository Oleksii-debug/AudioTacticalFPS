"""Historical backup graph: real PCM, retained control records, no activation."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import wave

import pytest
from carr_library import backup_historical as historical
from carr_library.audio import legacy_playlist_state as playlist


def _digest(raw):
    return sha256(raw).hexdigest()


def _pcm(frames, width, channels, rate):
    buffer = BytesIO()
    with wave.open(buffer, 'wb') as audio:
        audio.setnchannels(channels)
        audio.setsampwidth(width)
        audio.setframerate(rate)
        audio.writeframes(b'\x11' * (frames * width * channels))
    return buffer.getvalue()


def _fixture(root, layout, *, missing=False, wrong_frames=False, width=2):
    root.mkdir()
    assets = [_pcm(24, width, 1, 8000), _pcm(16, 2, 2, 16000)]
    rows = [dict(filename='state/studio/inputs/' + _digest(raw) + '.audio',
                 label='Зразок ' + str(i+1), sha256=_digest(raw), size_bytes=len(raw),
                 frames=(23 if wrong_frames else 24) if i == 0 else 16,
                 sample_rate=8000 if i == 0 else 16000, channels=1 if i == 0 else 2,
                 sample_width=width if i == 0 else 2) for i, raw in enumerate(assets)]
    queue = dict(schema=playlist.SCHEMA, items=[rows[0], rows[1], dict(rows[0], label='Повтор')],
                 index=2, frame=7, volume=42, muted=False, balance=-0.2, skips=[5, 30],
                 output=dict(index=4, name='Synthetic output', interface='synthetic-inert-device',
                             manufacturer=1, product=2, driver=3, channels=2))
    files = {row['filename']: raw for row, raw in zip(rows, assets)}
    if missing:
        del files[rows[1]['filename']]
    files[playlist.NAME] = json.dumps(queue, ensure_ascii=False).encode()
    # These opaque historical bytes deliberately resemble approval and project state.
    # No active current service is started and no actual token/credential is present.
    files['state/assistant/jobs/approved.json'] = b'{"approved":true,"external":true,"synthetic":true}'
    files['state/voices/profile.json'] = b'{"id":"synthetic-voice"}'
    reading = b'{"book":"synthetic-original","position":7}'
    reading_name = 'state/reading-state.json' if layout == 'state' else 'reading-state.json'
    files[reading_name] = reading
    for name, raw in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    def entry(name, raw):
        return dict(filename=name, size_bytes=len(raw), sha256=_digest(raw))
    manifest = dict(version=3, kind='carr-library', schema_version=3,
                    schema_fingerprint='0'*64, database={}, assets=[], generated_audio_included=False)
    if layout == 'state':
        manifest['state'] = [entry(name.removeprefix('state/'), raw) for name, raw in files.items()]
    elif layout == 'root':
        manifest.update(version=4, sidecars=[entry(name, raw) for name, raw in files.items()])
    else:
        manifest.update(version=5, state=[entry(name.removeprefix('state/'), raw)
                                         for name, raw in files.items() if name != reading_name],
                        reading_state=entry(reading_name, reading), pending=None)
    raw_manifest = json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode()
    (root / 'manifest.json').write_bytes(raw_manifest)
    return manifest, _digest(raw_manifest), files, queue


@pytest.mark.parametrize('layout', ['state', 'root', 'state-reading'])
@pytest.mark.parametrize('width', [1, 2, 3, 4])
def test_historical_roundtrip_inert_and_deduplicated(tmp_path, monkeypatch, layout, width):
    source = tmp_path / 'source'
    manifest, digest, files, queue = _fixture(source, layout, width=width)
    calls = []
    real_verify = playlist.verify_pcm
    def verified(path, item, **kwargs):
        calls.append(item['sha256'])
        return real_verify(path, item, **kwargs)
    monkeypatch.setattr(playlist, 'verify_pcm', verified)
    historical.verify_source(source, manifest)
    assert len(calls) == len(set(calls)) == 2
    calls.clear()
    stage = tmp_path / 'restored'
    receipts = historical.retain_state(source, stage, manifest, digest)
    assert len(calls) == len(set(calls)) == 2
    assert len(receipts) == len(files) + 1
    archive = stage / historical.DIRECTORY / digest
    assert (archive / 'manifest.json').read_bytes() == (source / 'manifest.json').read_bytes()
    for name, data in files.items():
        stored_name = name.removeprefix('state/') if layout == 'state' else name
        stored = archive / 'files' / _digest(stored_name.encode())
        assert stored.read_bytes() == data
        assert (source / name).read_bytes() == data
        assert not (stage / name).exists(), 'historical state must not become live state'
    queue_name = playlist.NAME.removeprefix('state/') if layout == 'state' else playlist.NAME
    restored_queue = playlist.decode_queue((archive / 'files' / _digest(queue_name.encode())).read_bytes())
    assert restored_queue == queue
    calls.clear()
    historical.validate_state_tree(stage)
    assert len(calls) == len(set(calls)) == 2
    assert len(historical.state_paths(stage)) == len(receipts)
    for receipt in receipts:
        raw = (stage / receipt['path']).read_bytes()
        assert len(raw) == receipt['size_bytes'] and _digest(raw) == receipt['sha256']


@pytest.mark.parametrize('layout', ['state', 'root', 'state-reading'])
def test_queue_missing_media_rejected(tmp_path, layout):
    source = tmp_path / 'source'
    manifest, _, _, _ = _fixture(source, layout, missing=True)
    with pytest.raises(ValueError, match='missing or changed retained media'):
        historical.verify_source(source, manifest)


@pytest.mark.parametrize('layout', ['state', 'root', 'state-reading'])
def test_queue_geometry_mismatch_rejected(tmp_path, layout):
    source = tmp_path / 'source'
    manifest, _, _, _ = _fixture(source, layout, wrong_frames=True)
    with pytest.raises(ValueError, match='dimensions differ'):
        historical.verify_source(source, manifest)


@pytest.mark.parametrize('layout', ['state', 'root', 'state-reading'])
def test_restored_bytes_tampering_detected(tmp_path, layout):
    source = tmp_path / 'source'
    manifest, digest, files, _ = _fixture(source, layout)
    stage = tmp_path / 'restored'
    receipts = historical.retain_state(source, stage, manifest, digest)
    target = stage / next(r['path'] for r in receipts if '/files/' in r['path'])
    before = target.read_bytes()
    target.write_bytes(bytes([before[0]^1])+before[1:])
    with pytest.raises(ValueError, match='checksum'):
        historical.validate_state_tree(stage)
    for name, data in files.items():
        assert (source / name).read_bytes() == data


@pytest.mark.parametrize('fault', ['cancel', 'ENOSPC'])
def test_failed_private_stage_rejected_and_fresh_retry_succeeds(tmp_path, monkeypatch, fault):
    import errno
    import os
    source = tmp_path / 'source'
    manifest, digest, files, _ = _fixture(source, 'root')
    stage = tmp_path / 'failed-private-stage'
    archive = stage / historical.DIRECTORY / digest
    sync_count = 0
    sync = os.fsync
    def fail_sync(fd):
        nonlocal sync_count
        sync_count += 1
        if sync_count == 2:
            raise OSError(errno.ENOSPC, 'synthetic disk exhaustion')
        return sync(fd)
    def cancelled():
        payload = archive / 'files'
        return payload.exists() and any(payload.iterdir())
    with monkeypatch.context() as patch:
        if fault == 'ENOSPC':
            patch.setattr(os, 'fsync', fail_sync)
            with pytest.raises(OSError) as exc:
                historical.retain_state(source, stage, manifest, digest)
            assert exc.value.errno == errno.ENOSPC
        else:
            with pytest.raises(InterruptedError):
                historical.retain_state(source, stage, manifest, digest, cancelled=cancelled)
    # The caller owns this private staging tree. It is not a valid recovery
    # snapshot and must never be treated as an admitted completed result.
    with pytest.raises((ValueError, FileNotFoundError)):
        historical.validate_state_tree(stage)
    for name, data in files.items():
        assert (source / name).read_bytes() == data
    retry = tmp_path / 'fresh-private-stage'
    receipts = historical.retain_state(source, retry, manifest, digest)
    historical.validate_state_tree(retry)
    assert len(receipts) == len(files)+1


def test_existing_archive_conflict_is_never_overwritten(tmp_path):
    source = tmp_path / 'source'
    manifest, digest, _, _ = _fixture(source, 'root')
    stage = tmp_path / 'existing-stage'
    archive = stage / historical.DIRECTORY / digest
    archive.mkdir(parents=True)
    existing = archive / 'manifest.json'
    existing.write_bytes(b'other writer')
    with pytest.raises(FileExistsError):
        historical.retain_state(source, stage, manifest, digest)
    assert existing.read_bytes() == b'other writer'
