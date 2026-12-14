"""Actual current media-owner tag/cover exports, packet parity and publication."""
from dataclasses import asdict
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import struct
from threading import Event
from types import SimpleNamespace
import wave
import zlib

import pytest

from carr_library.application import LibraryApp
from carr_library.audio.capture_types import AudioBudget, AudioCancelled, AudioError
from carr_library.audio.runtime import resolve_ffmpeg
from carr_library.audio.media_conversion import MediaConversionService
from carr_library.audio import media_metadata as metadata
from carr_library.audio import media_worker
from carr_library.audio.media_metadata import MetadataChanges

from tests.audio._media_metadata_fixture import (
    TAGS, actual, assert_complete, encoded, inspect, packet_hash, plan, png, run,
)


@pytest.mark.parametrize('changes', [
    {'tags': {'unknown': 'value'}}, {'tags': [('title', 'a'), ('title', 'b')]},
    {'tags': {'title': 'bad\0value'}}, {'tags': {'album': 'x' * 4097}},
    {'tags': {'track': '0'}}, {'tags': {'track': '4/3'}}, {'tags': {'disc': '-1'}},
    {'cover_mode': 'automatic'}, {'cover_mode': 'replace'}, {'cover_path': 'cover.png'},
])
def test_typed_choices_reject_unsupported_or_ambiguous_fields(changes):
    with pytest.raises(ValueError):
        MetadataChanges(**changes)


@pytest.mark.parametrize('which', ['audio', 'cover'])
@pytest.mark.parametrize('change', ['same-size', 'equal-byte-replacement', 'hardlink'])
def test_reviewed_original_identity_and_bytes_cannot_be_replaced(actual, which, change):
    source = encoded(actual)
    reviewed = plan(actual, source, changes=MetadataChanges({'title': 'Reviewed'},
        'replace', str(actual.cover)))
    selected = source if which == 'audio' else actual.cover
    before = selected.read_bytes()
    if change == 'same-size':
        selected.write_bytes(before[:-1] + bytes((before[-1] ^ 1,)))
    elif change == 'equal-byte-replacement':
        temporary = selected.with_name('replacement' + selected.suffix)
        temporary.write_bytes(before)
        selected.unlink()
        temporary.rename(selected)
    else:
        os.link(selected, selected.with_name('alias' + selected.suffix))
    with pytest.raises((AudioError, ValueError, RuntimeError)):
        actual.service.publish_metadata(reviewed)
    assert not reviewed.destination.target.exists()
    assert not list(actual.exports.glob('.media-metadata-*'))


def test_new_folder_is_create_only_and_parent_identity_is_reviewed(actual):
    source = encoded(actual)
    target = actual.exports / 'occupied'
    target.mkdir()
    marker = target / 'keep'
    marker.write_bytes(b'existing bytes')
    with pytest.raises((FileExistsError, ValueError)):
        plan(actual, source, 'occupied')
    assert marker.read_bytes() == b'existing bytes'
    reviewed = plan(actual, source)
    moved = actual.exports.with_name('original-exports')
    actual.exports.rename(moved)
    actual.exports.mkdir()
    with pytest.raises((ValueError, AudioError)):
        actual.service.publish_metadata(reviewed)
    assert list(actual.exports.iterdir()) == []
    assert (moved / 'occupied' / 'keep').read_bytes() == b'existing bytes'


@pytest.mark.parametrize('which', ['source', 'cover', 'output', 'receipt'])
def test_last_real_caller_callback_cannot_mutate_authorized_bytes(actual, which):
    source = encoded(actual)
    reviewed = plan(actual, source, changes=MetadataChanges({'title': 'Reviewed'},
        'replace', str(actual.cover)))
    attempted, blocked = [], []
    before = {source: source.read_bytes(), actual.cover: actual.cover.read_bytes()}
    def cancelled():
        if attempted:
            return False
        receipts = list(actual.exports.glob('.media-metadata-*/publication/metadata.json'))
        if not receipts:
            return False
        receipt, = receipts
        selected = {'source': source, 'cover': actual.cover,
                    'output': receipt.parent / source.name, 'receipt': receipt}[which]
        attempted.append(selected)
        raw = selected.read_bytes()
        try:
            with selected.open('r+b') as stream:
                stream.seek(len(raw)-1)
                stream.write(bytes((raw[-1] ^ 1,)))
                stream.flush()
                os.fsync(stream.fileno())
        except PermissionError:
            blocked.append(True)  # Actual held Windows READ-only sharing.
        return False
    try:
        result = actual.service.publish_metadata(reviewed, cancelled=cancelled)
    except (AudioError, ValueError, RuntimeError):
        assert attempted and not blocked
        assert not reviewed.destination.target.exists()
    else:
        assert attempted and blocked == [True] and os.name == 'nt'
        assert all(path.read_bytes() == value for path, value in before.items())
        assert_complete(actual, result)


def test_precancel_and_actual_completed_remux_cancel_never_publish(actual, monkeypatch):
    source = encoded(actual, '.mp3')
    reviewed = plan(actual, source)
    with pytest.raises((AudioCancelled, InterruptedError)):
        actual.service.publish_metadata(reviewed, cancelled=lambda: True)
    assert not reviewed.destination.target.exists()
    stopped, completed = Event(), []
    original = metadata._Context.run
    def run_after_real(self, command, **kwargs):
        result = original(self, command, **kwargs)
        if Path(command[-1]).name == 'tagged.mp3':
            completed.append(result)
            stopped.set()
        return result
    monkeypatch.setattr(metadata._Context, 'run', run_after_real)
    with pytest.raises((AudioCancelled, InterruptedError)):
        actual.service.publish_metadata(reviewed, cancelled=stopped.is_set)
    assert len(completed) == 1 and not reviewed.destination.target.exists()
    assert not list(actual.exports.glob('.media-metadata-*'))


@pytest.mark.parametrize('failure', [OSError, KeyboardInterrupt, SystemExit])
def test_genuine_committed_directory_survives_final_move_exception(actual, monkeypatch, failure):
    source = encoded(actual)
    reviewed = plan(actual, source)
    original, committed = metadata.publish_noreplace, []
    def publish_then_fail(stage, destination, **kwargs):
        result = original(stage, destination, **kwargs)
        if Path(destination) == reviewed.destination.target:
            committed.append(Path(destination))
            raise failure('actual post-move boundary')
        return result
    monkeypatch.setattr(metadata, 'publish_noreplace', publish_then_fail)
    if issubclass(failure, Exception):
        result = actual.service.publish_metadata(reviewed)
        assert 'committed' in result.warning.lower()
    else:
        with pytest.raises(failure) as caught:
            actual.service.publish_metadata(reviewed)
        result = caught.value.publication_result
    assert committed == [reviewed.destination.target]
    assert_complete(actual, result)


def test_equal_bytes_in_foreign_directory_do_not_authenticate_a_failed_move(actual, monkeypatch):
    source = encoded(actual)
    reviewed = plan(actual, source)
    original, foreign = metadata.publish_noreplace, []
    def foreign_destination(stage, destination, **kwargs):
        if Path(destination) == reviewed.destination.target:
            shutil.copytree(stage, destination)
            foreign.append(Path(destination).stat().st_ino)
            raise OSError('foreign destination won publication')
        return original(stage, destination, **kwargs)
    monkeypatch.setattr(metadata, 'publish_noreplace', foreign_destination)
    with pytest.raises(OSError) as caught:
        actual.service.publish_metadata(reviewed)
    assert not hasattr(caught.value, 'publication_result')
    assert reviewed.destination.target.stat().st_ino == foreign[0]
    assert not list(actual.exports.glob('.media-metadata-*'))


@pytest.mark.parametrize('bad', ['not-image', 'truncated', 'too-wide'])
def test_cover_requires_a_complete_actual_still_image(actual, bad):
    source = encoded(actual)
    actual.cover.write_bytes({'not-image': b'not an image', 'truncated': png()[:-16],
                              'too-wide': png(8193, 1)}[bad])
    with pytest.raises((ValueError, AudioError)):
        plan(actual, source, changes=MetadataChanges({}, 'replace', str(actual.cover)))
    assert list(actual.exports.iterdir()) == []


def test_unsupported_audio_container_is_refused_without_conversion(actual):
    before = actual.original.read_bytes()
    with pytest.raises(ValueError, match='MP3'):
        plan(actual, actual.original)
    assert actual.original.read_bytes() == before and list(actual.exports.iterdir()) == []


def test_processor_bytes_are_rechecked_after_the_final_real_caller_callback(actual):
    private = actual.original.parent / 'private-reviewed-processor'
    private.mkdir()
    copied = private / actual.binary.name
    shutil.copyfile(actual.binary, copied)
    copied.chmod(0o700)
    original_probe = actual.binary.with_name('ffprobe.exe' if actual.binary.suffix == '.exe' else 'ffprobe')
    probe = private / original_probe.name
    shutil.copyfile(original_probe, probe)
    probe.chmod(0o700)
    service = MediaConversionService(actual.app.root, ffmpeg=copied)
    source = encoded(actual)
    reviewed = service.review_metadata(source, actual.exports / 'processor-proof',
        MetadataChanges({'title': 'Exact processor proof'}), budget=actual.budget)
    prior = sha256(probe.read_bytes()).hexdigest()
    attempted, blocked = [], []
    def cancelled():
        if not attempted and list(actual.exports.glob('.media-metadata-*/publication/metadata.json')):
            attempted.append(True)
            try:
                with probe.open('r+b') as stream:
                    stream.seek(-1, 2)
                    byte = stream.read(1)
                    stream.seek(-1, 1)
                    stream.write(bytes((byte[0] ^ 1,)))
                    stream.flush()
                    os.fsync(stream.fileno())
            except PermissionError:
                blocked.append(True)
        return False
    try:
        result = service.publish_metadata(reviewed, cancelled=cancelled)
    except (ValueError, AudioError, RuntimeError):
        assert attempted == [True] and not blocked
        assert not reviewed.destination.target.exists()
        assert sha256(probe.read_bytes()).hexdigest() != prior
    else:
        assert attempted == blocked == [True] and os.name == 'nt'
        assert sha256(probe.read_bytes()).hexdigest() == prior
        assert_complete(actual, result)


def test_late_cancel_keeps_the_genuine_completed_folder_and_receipt(actual, monkeypatch):
    source = encoded(actual)
    reviewed = plan(actual, source)
    committed, calls_after = Event(), []
    original = metadata.publish_noreplace
    def publish(stage, destination, **kwargs):
        value = original(stage, destination, **kwargs)
        if Path(destination) == reviewed.destination.target:
            committed.set()
        return value
    def cancelled():
        if committed.is_set():
            calls_after.append(True)
        return committed.is_set()
    monkeypatch.setattr(metadata, 'publish_noreplace', publish)
    result = actual.service.publish_metadata(reviewed, cancelled=cancelled)
    assert committed.is_set() and calls_after == [] and result.warning == ''
    assert_complete(actual, result)


def test_final_group_holds_earlier_file_until_later_real_descriptor_read(tmp_path, monkeypatch):
    from contextlib import contextmanager
    first, second = tmp_path / 'first', tmp_path / 'second'
    first.write_bytes(b'A' * 4096)
    second.write_bytes(b'B' * 4096)
    records = tuple(metadata.BoundFile(path, sha256(path.read_bytes()).hexdigest(), 4096,
                metadata.file_identity(path.stat())) for path in (first, second))
    reader, attempted, blocked = metadata.verified_reader, [], []
    class Observed:
        def __init__(self, raw):
            self.raw = raw
        def read(self, size=-1):
            value = self.raw.read(size)
            if value and not attempted:
                attempted.append(True)
                try:
                    with first.open('r+b') as output:
                        output.write(b'Z')
                        output.flush()
                        os.fsync(output.fileno())
                except PermissionError:
                    blocked.append(True)
            return value
        def __getattr__(self, name):
            return getattr(self.raw, name)
    @contextmanager
    def observed(path, **kwargs):
        with reader(path, **kwargs) as stream:
            yield Observed(stream) if Path(path) == second else stream
    monkeypatch.setattr(metadata, 'verified_reader', observed)
    try:
        metadata._verify_files(records)
    except (AudioError, ValueError, RuntimeError):
        assert attempted == [True] and blocked == []
        assert first.read_bytes().startswith(b'Z')
    else:
        assert attempted == blocked == [True] and os.name == 'nt'
        assert first.read_bytes() == b'A' * 4096

@pytest.mark.parametrize('boundary', ['eof', 'reader-close', 'last-stat'])
@pytest.mark.parametrize('reason', ['stop', 'deadline'])
@pytest.mark.parametrize('copy_input', [False, True])
def test_metadata_input_settles_stop_and_deadline(tmp_path, monkeypatch, boundary, reason, copy_input):
    from contextlib import contextmanager
    from hashlib import sha256
    source = tmp_path / 'selected.bin'
    data = b'reviewed audio bytes' * 4096
    source.write_bytes(data)
    target = tmp_path / 'staged.bin' if copy_input else None
    interrupted = False
    reads = 0
    stats = 0
    class Context:
        def _input(self, path):
            return path
        def current(self):
            if interrupted and reason == 'deadline':
                raise TimeoutError('Selected deadline expired')
    def stopping():
        return interrupted and reason == 'stop'
    real_reader, real_regular = metadata.verified_reader, metadata.regular
    class Reader:
        def __init__(self, stream):
            self.stream = stream
        def read(self, size):
            nonlocal interrupted, reads
            block = self.stream.read(size)
            if not block:
                reads += 1
                if boundary == 'eof':
                    interrupted = True
            return block
    @contextmanager
    def reader(*args, **kwargs):
        nonlocal interrupted
        with real_reader(*args, **kwargs) as stream:
            yield Reader(stream)
        if boundary == 'reader-close':
            interrupted = True
    def regular(path):
        nonlocal stats, interrupted
        result = real_regular(path)
        stats += 1
        if boundary == 'last-stat' and stats == 2:
            interrupted = True
        return result
    monkeypatch.setattr(metadata, 'verified_reader', reader)
    monkeypatch.setattr(metadata, 'regular', regular)
    with pytest.raises(AudioCancelled if reason == 'stop' else TimeoutError):
        metadata._file(Context(), source, len(data), stopping, copy_to=target)
    assert source.read_bytes() == data
    assert reads == 1
    monkeypatch.setattr(metadata, 'verified_reader', real_reader)
    monkeypatch.setattr(metadata, 'regular', real_regular)
    interrupted = False
    retry = tmp_path / 'retry.bin' if copy_input else None
    result = metadata._file(Context(), source, len(data), stopping, copy_to=retry)
    assert (result.sha256, result.size) == (sha256(data).hexdigest(), len(data))
    if retry is not None:
        assert retry.read_bytes() == data
