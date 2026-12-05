"""Final input freshness and atomic publication, without FFmpeg or a voice model."""
import hashlib
import os
import wave

import pytest
from carr_library.audio import production
from carr_library.audio.jobs import RenderCancelled, file_identity, regular_file, verified_reader


def pcm(path, value):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((1, 2, 8000, 800, 'NONE', 'not compressed'))
        stream.writeframes(bytes((value, 0)) * 800)


def fixture(root):
    root = root.resolve()
    folder = root / 'assets'
    folder.mkdir()
    for name in ('take.wav', 'reaction.wav'):
        pcm(folder / name, 1)
    files = tuple(folder.iterdir())
    digests = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    identities = {p.name: file_identity(regular_file(p)) for p in files}
    return root, folder / 'take.wav', folder / 'reaction.wav', digests, identities


def stage(root):
    directory = root / 'staged'
    directory.mkdir()
    output = directory / 'master.wav'
    pcm(output, 3)
    stamp = file_identity(regular_file(output))
    with verified_reader(output, expected_identity=stamp) as stream:
        native_time = production.stream_change_time(stream)
    checksum = hashlib.sha256(output.read_bytes()).hexdigest()
    return directory, output, [(output, stamp, native_time, checksum)]


def review(root, digests, identities, cancelled=lambda: False):
    return production._verify_render_assets(root, digests, identities, cancelled=cancelled)


def test_unchanged_files_need_only_one_full_hash_each(tmp_path, monkeypatch):
    root, take, reaction, digests, identities = fixture(tmp_path)
    original = production.sha256_file
    calls = []
    # Keep the original initial-hash assertion and node ID. Final freshness
    # now requires additional bounded content reads; count those explicitly
    # rather than treating a metadata-only cache as a content guarantee.
    original_content = production._sha256_stream
    rereads = []
    def content_read(stream, size, **kwargs):
        requests, consumed = [], []
        class Reader:
            def read(self, count):
                requests.append(count)
                value = stream.read(count)
                consumed.append(len(value))
                return value
        value = original_content(Reader(), size, **kwargs)
        rereads.append((size, requests, sum(consumed)))
        return value
    monkeypatch.setattr(production, '_sha256_stream', content_read)
    def counted(path, **kwargs):
        calls.append(path.name)
        return original(path, **kwargs)
    monkeypatch.setattr(production, 'sha256_file', counted)
    check = review(root, digests, identities)
    check()
    check()
    assert sorted(calls) == sorted(digests)
    assert len(rereads) == 2 * len(digests)
    assert sum(size for size, _, _ in rereads) == 2 * sum(identity[2] for identity in identities.values())
    assert all(consumed == size and requests[-1] == 1 and max(requests) <= 1024 * 1024
               for size, requests, consumed in rereads)
    assert hashlib.sha256(take.read_bytes()).hexdigest() == digests[take.name]
    assert hashlib.sha256(reaction.read_bytes()).hexdigest() == digests[reaction.name]


def test_wrong_hash_with_current_identity_is_rejected(tmp_path):
    root, take, _, digests, identities = fixture(tmp_path)
    digests[take.name] = '0' * 64
    with pytest.raises(RuntimeError, match='audio input changed'):
        review(root, digests, identities)


def test_change_between_inventory_and_review(tmp_path):
    root, take, _, digests, identities = fixture(tmp_path)
    pcm(take, 2)
    with pytest.raises(RuntimeError, match='audio input changed'):
        review(root, digests, identities)


def test_same_size_edit_with_restored_mtime_after_review(tmp_path):
    root, take, _, digests, identities = fixture(tmp_path)
    check = review(root, digests, identities)
    before = take.stat()
    pcm(take, 2)
    os.utime(take, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert take.stat().st_size == before.st_size
    assert take.stat().st_mtime_ns == before.st_mtime_ns
    with pytest.raises(RuntimeError, match='audio input changed'):
        check()


def test_earlier_input_changed_while_later_input_hashed(tmp_path, monkeypatch):
    root, take, reaction, digests, identities = fixture(tmp_path)
    # Fix order independently of directory iteration.
    digests = {name: digests[name] for name in (take.name, reaction.name)}
    original = production.sha256_file
    def change_first(path, **kwargs):
        if path == reaction:
            pcm(take, 2)
        return original(path, **kwargs)
    monkeypatch.setattr(production, 'sha256_file', change_first)
    check = review(root, digests, identities)
    with pytest.raises(RuntimeError, match='audio input changed'):
        check()


def test_stop_after_review(tmp_path):
    root, _, _, digests, identities = fixture(tmp_path)
    stopped = False
    check = review(root, digests, identities, lambda: stopped)
    stopped = True
    with pytest.raises(RenderCancelled):
        check()


def test_empty_inventory_without_assets_directory(tmp_path):
    stopped = False
    check = review(tmp_path.resolve(), {}, {}, lambda: stopped)
    check()
    stopped = True
    with pytest.raises(RenderCancelled):
        check()


@pytest.mark.parametrize('fault', ['none', 'input-after-output-review', 'output-during-input-review', 'stop-after-output-review'])
def test_final_atomic_directory_boundary(tmp_path, monkeypatch, fault):
    root, take, _, digests, identities = fixture(tmp_path)
    directory, output, snapshots = stage(root)
    destination = root / 'published'
    original_output = output.read_bytes()
    stopped = False
    check = None
    calls = 0
    def input_guard():
        nonlocal check, calls
        if check is None:
            calls += 1
            check = review(root, digests, identities, lambda: stopped)
            if fault == 'output-during-input-review':
                pcm(output, 4)
        check()
        return check
    original = production._verify_output_snapshots
    def output_review(*args, **kwargs):
        nonlocal stopped
        result = original(*args, **kwargs)
        if fault == 'input-after-output-review':
            pcm(take, 2)
        elif fault == 'stop-after-output-review':
            stopped = True
        return result
    monkeypatch.setattr(production, '_verify_output_snapshots', output_review)
    def publish():
        production._publish_verified_output(directory, destination, snapshots,
            cancelled=lambda: stopped, source_guard=lambda: None, input_guard=input_guard)
    if fault == 'none':
        publish()
        assert not directory.exists()
        assert (destination / 'master.wav').read_bytes() == original_output
    else:
        expected = RenderCancelled if fault == 'stop-after-output-review' else RuntimeError
        with pytest.raises(expected):
            publish()
        assert not destination.exists()
        assert directory.is_dir()
    assert calls == 1


@pytest.mark.parametrize('fault', ['wrong-checksum', 'extra-file'])
def test_final_atomic_directory_rejects_unsealed_output(tmp_path, fault):
    root = tmp_path.resolve()
    directory, output, snapshots = stage(root)
    destination = root / 'published'
    original = output.read_bytes()
    if fault == 'wrong-checksum':
        path, identity, native_time, _ = snapshots[0]
        snapshots[0] = (path, identity, native_time, '0' * 64)
    else:
        pcm(directory / 'unexpected.wav', 5)
    with pytest.raises(RuntimeError, match='(?:staged|completed) production artifact'):
        production._publish_verified_output(directory, destination, snapshots,
            cancelled=lambda: False, source_guard=lambda: None)
    assert not destination.exists()
    assert output.read_bytes() == original
