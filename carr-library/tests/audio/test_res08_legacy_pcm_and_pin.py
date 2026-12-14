"""Historical queue PCM admission and idempotent derivative pin cancellation."""
from hashlib import sha256
import struct
from types import SimpleNamespace
import wave

import pytest
from carr_library.audio import legacy_playlist_state as legacy
from carr_library.audio import playback_processing as processing
from carr_library.audio.playback_processing import PreparedPlayback


def item_for(path):
    with wave.open(str(path), 'rb') as audio:
        frames, rate, channels, width = (audio.getnframes(), audio.getframerate(),
                                        audio.getnchannels(), audio.getsampwidth())
    raw = path.read_bytes()
    return dict(frames=frames, sample_rate=rate, channels=channels,
                sample_width=width, size_bytes=len(raw), sha256=sha256(raw).hexdigest())


@pytest.mark.parametrize('width', [1, 2, 3, 4])
@pytest.mark.parametrize('channels', [1, 2])
def test_exact_legacy_widths(tmp_path, width, channels):
    path = tmp_path / 'Запис.wav'
    with wave.open(str(path), 'wb') as audio:
        audio.setparams((channels, width, 16000, 0, 'NONE', 'not compressed'))
        audio.writeframes(bytes(width * channels * 5))
    item = item_for(path)
    assert legacy.verify_pcm(path, item) == legacy.native_identity(path)
    assert sha256(path.read_bytes()).hexdigest() == item['sha256']


@pytest.mark.parametrize('missing_tail', [False, True])
@pytest.mark.parametrize('width,channels', [(1, 2), (2, 1), (2, 2), (3, 1), (3, 2), (4, 1), (4, 2)])
def test_partial_final_frame_is_not_valid_pcm(tmp_path, width, channels, missing_tail):
    path = tmp_path / 'partial.wav'
    align = width * channels
    data = bytes(5 * align + 1)
    fmt = struct.pack('<HHIIHH', 1, channels, 16000, 16000 * align, align, width * 8)
    body = b'WAVEfmt ' + struct.pack('<I', len(fmt)) + fmt
    body += b'data' + struct.pack('<I', len(data)) + data + bytes(len(data) % 2)
    raw = b'RIFF' + struct.pack('<I', len(body)) + body
    if missing_tail:
        raw = raw[:-(1 + len(data) % 2)]
    path.write_bytes(raw)
    item = item_for(path)
    assert item['frames'] == 5
    with pytest.raises(ValueError, match='incomplete audio frame'):
        legacy.verify_pcm(path, item)


def test_cancelled_empty_historical_inventory():
    with pytest.raises(InterruptedError):
        legacy.validate_historical([], lambda name: pytest.fail(name), cancelled=lambda: True)


def test_cancelled_inventory_stops_before_later_rows():
    calls = []
    def cancelled():
        calls.append(None)
        return len(calls) == 3
    rows = [{'filename': 'first'}, {'filename': 'second'}, {}]
    with pytest.raises(InterruptedError):
        legacy.validate_historical(rows, lambda name: pytest.fail(name), cancelled=cancelled)
    assert len(calls) == 3


def test_duplicate_inventory_still_rejected():
    with pytest.raises(ValueError, match='Repeated historical inventory'):
        legacy.validate_historical([{'filename': 'x'}, {'filename': 'x'}], lambda name: pytest.fail(name))


def test_cancelled_absent_provenance(tmp_path):
    with pytest.raises(InterruptedError):
        legacy.provenance_assets(tmp_path, '0' * 32, cancelled=lambda: True)


@pytest.mark.parametrize('already_pinned', [False, True])
def test_pre_cancelled_pin_does_not_read_or_touch_existing_owner(already_pinned, monkeypatch):
    monkeypatch.setattr(processing, 'verified_reader',
                        lambda *a, **k: pytest.fail('cancelled input read'))
    owner = object() if already_pinned else None
    prepared = SimpleNamespace(invalid=False, _temporary=object(), _reader=owner,
                               audio=object(), audio_identity=(),
                               ready=lambda: pytest.fail('cancelled ready check'))
    with pytest.raises(InterruptedError):
        PreparedPlayback.pin(prepared, cancelled=lambda: True)
    assert prepared._reader is owner


def test_uncancelled_existing_pin_remains_idempotent():
    calls = []
    prepared = SimpleNamespace(invalid=False, _temporary=object(), _reader=object(),
                               ready=lambda: calls.append('ready'))
    assert PreparedPlayback.pin(prepared) is prepared
    assert calls == ['ready']


@pytest.mark.parametrize('fault', ['stop', 'before', 'after', 'cleanup-only'])
@pytest.mark.parametrize('cleanup_fails', [False, True])
def test_legacy_import_cleanup_preserves_primary_and_committed_receipt(tmp_path, monkeypatch,
                                                                       fault, cleanup_fails):
    from pathlib import Path
    import json
    from carr_library.application import LibraryApp, open_existing_library
    from carr_library.audio import legacy_playlist as migration
    from carr_library.audio.playlist import PlaylistStore
    from carr_library.audio.playback_processing import PlaybackControls

    app = LibraryApp(tmp_path / 'current')
    source = tmp_path / 'old library'
    wav = tmp_path / 'old.wav'
    with wave.open(str(wav), 'wb') as audio:
        audio.setparams((1, 2, 8000, 0, 'NONE', 'PCM'))
        audio.writeframes(b'\x11\x00' * 64)
    raw = wav.read_bytes()
    name = 'state/studio/inputs/' + sha256(raw).hexdigest() + '.audio'
    selected = source / name
    selected.parent.mkdir(parents=True)
    selected.write_bytes(raw)
    row = dict(item_for(selected), filename=name, label='Розділ 1')
    queue = source / legacy.NAME
    queue.parent.mkdir(parents=True)
    metadata = json.dumps(dict(schema='carr-playback-queue/1',
        items=[row, dict(row, label='Розділ 2')], index=1, frame=21,
        volume=17, muted=True, balance=.7, skips=[17, 51], output=None),
        ensure_ascii=False, sort_keys=True).encode()
    queue.write_bytes(metadata)
    review = migration.review_root(app.root, source)
    primary = OSError('synthetic primary publication failure')
    cleanup = OSError('synthetic cleanup failure: private fixture path')
    publish, rmtree = migration.publish_noreplace, migration.shutil.rmtree
    stopped, stages = False, []

    def publication(staged, target, **kwargs):
        nonlocal stopped
        if fault == 'stop':
            stopped = True
        if fault == 'before':
            raise primary
        result = publish(staged, target, **kwargs)
        if fault == 'after':
            raise primary
        return result

    def remove(path, *args, **kwargs):
        path = Path(path)
        if path.parent == app.root.parent and path.name.startswith('.legacy-playlist-'):
            stages.append(path)
            if cleanup_fails:
                raise cleanup
        return rmtree(path, *args, **kwargs)

    result, observed = None, None
    with monkeypatch.context() as patch:
        patch.setattr(migration, 'publish_noreplace', publication)
        patch.setattr(migration.shutil, 'rmtree', remove)
        try:
            result = migration.import_reviewed(review, cancelled=lambda: stopped)
        except Exception as error:
            observed = error
    assert len(stages) == 1
    assert selected.read_bytes() == raw and queue.read_bytes() == metadata
    base = app.root / 'audio-projects'
    projects = tuple(base.iterdir()) if base.exists() else ()
    try:
        if fault in ('stop', 'before'):
            assert result is None and not projects
            if fault == 'stop':
                assert isinstance(observed, InterruptedError)
            else:
                assert observed is primary
            if cleanup_fails:
                assert getattr(observed, '__notes__', []) == ['Historical queue stage cleanup also failed: OSError']
            result = migration.import_reviewed(review)
            assert result.durability_confirmed
        elif fault == 'after' or cleanup_fails:
            assert isinstance(observed, migration.QueueImportCommittedError)
            assert len(projects) == 1
            result = observed.result
            if fault == 'after':
                assert observed.__cause__ is primary and not result.durability_confirmed
                if cleanup_fails:
                    assert getattr(observed, '__notes__', []) == ['Historical queue stage cleanup also failed: OSError']
            else:
                assert observed.__cause__ is cleanup and result.durability_confirmed
        else:
            assert observed is None and result.durability_confirmed
        assert len(tuple(base.iterdir())) == 1
        reopened = open_existing_library(app.root)
        store = PlaylistStore(reopened.root, result.project_id)
        saved = store.review()
        assert [x.label for x in saved.state.items] == ['Розділ 1', 'Розділ 2']
        assert (saved.state.index, saved.state.frame, saved.state.accuracy) == (1, 21, 'historical_cursor')
        assert saved.state.controls == PlaybackControls()
        record = json.loads((store.audio / legacy.PROVENANCE_NAME).read_bytes())
        assert record['queue_utf8'].encode() == metadata
        selected.unlink()
        assert all(path.read_bytes() == raw for path in store.paths(store.review()))
    finally:
        # Clean only the generated fixture stage after restoring the real remover.
        for stage in stages:
            if stage.exists():
                rmtree(stage)
