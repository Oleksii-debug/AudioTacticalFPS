"""The last native directory-rename boundary must see the sealed output set."""
from pathlib import Path

import pytest
from carr_library.audio import jobs, production
from carr_library.audio.jobs import RenderCancelled
from tests.audio.test_res04_completed_output_set import ARTIFACTS, change, make_output

TARGETS = ('complete.json', *ARTIFACTS)


def stage_output(tmp_path):
    stage = tmp_path/'stage'; stage.mkdir()
    plan, receipt = make_output(stage, 48000)
    marker = stage/'complete.json'; marker.unlink()
    records, snapshots = production._collect_output_records(stage, cancelled=lambda: False)
    receipt['files'] = records
    snapshots.append(production._write_output_receipt(marker, receipt, cancelled=lambda: False))
    return stage, tmp_path/'published', plan, receipt, snapshots


@pytest.mark.parametrize('target', TARGETS)
@pytest.mark.parametrize('mode', ['overwrite', 'replace', 'overwrite_metadata_collision'])
@pytest.mark.parametrize('boundary', ['first_guard', 'second_guard', 'directory_sync'])
def test_mutated_stage_never_reaches_native_rename(tmp_path, monkeypatch, target, mode, boundary):
    if mode == 'overwrite_metadata_collision':
        # Reproduce a timestamp collision deterministically, including the
        # first_guard/complete.json case missed by the Windows source run.
        from carr_library import native_file_metadata

        def observed_identity(info):
            return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, 0

        monkeypatch.setattr(jobs, 'file_identity', observed_identity)
        monkeypatch.setattr(production, 'file_identity', observed_identity)
        monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 0)
        monkeypatch.setattr(production, 'stream_change_time', lambda stream: 0)
    stage, output, _, _, snapshots = stage_output(tmp_path)
    changes = []
    calls = 0
    def corrupt():
        if mode == 'overwrite_metadata_collision':
            before = production.file_identity((stage/target).stat())
            change(stage/target, 'overwrite')
            assert production.file_identity((stage/target).stat()) == before
        else:
            change(stage/target, mode)
        changes.append(target)
    def source_guard():
        nonlocal calls
        calls += 1
        if (boundary == 'first_guard' and calls == 1) or (boundary == 'second_guard' and calls == 2):
            corrupt()
    original_sync = jobs._sync_directory
    def sync(path):
        original_sync(path)
        if boundary == 'directory_sync' and Path(path) == stage:
            corrupt()
    monkeypatch.setattr(jobs, '_sync_directory', sync)
    with pytest.raises(RuntimeError, match='changed'):
        production._publish_verified_output(stage, output, snapshots, cancelled=lambda: False,
                                            source_guard=source_guard)
    assert changes == [target]
    assert stage.is_dir() and not output.exists()


@pytest.mark.parametrize('mode', ['add', 'delete'])
def test_changed_stage_inventory_is_not_published(tmp_path, mode):
    stage, output, _, _, snapshots = stage_output(tmp_path)
    calls = 0
    def source_guard():
        nonlocal calls
        calls += 1
        if calls == 2:
            if mode == 'add':
                (stage/'unrecorded.wav').write_bytes(b'extra')
            else:
                (stage/'stem-001.wav').unlink()
    with pytest.raises(RuntimeError, match='inventory changed'):
        production._publish_verified_output(stage, output, snapshots, cancelled=lambda: False,
                                            source_guard=source_guard)
    assert stage.is_dir() and not output.exists()


@pytest.mark.parametrize('target', sorted(ARTIFACTS)[:-1])
def test_stage_hashes_do_not_seal_earlier_mutation(tmp_path, monkeypatch, target):
    stage = tmp_path/'stage'; stage.mkdir()
    _, receipt = make_output(stage, 48000)
    marker = stage/'complete.json'; marker.unlink()
    # Force the chosen target to be checked before the last alphabetic artifact.
    trigger = sorted(ARTIFACTS)[-1]
    original = production.sha256_file
    changed = False
    def hash_then_change(path, **kwargs):
        nonlocal changed
        if path.name == trigger and not changed:
            change(stage/target, 'overwrite')
            changed = True
        return original(path, **kwargs)
    monkeypatch.setattr(production, 'sha256_file', hash_then_change)
    records, snapshots = production._collect_output_records(stage, cancelled=lambda: False)
    receipt['files'] = records
    snapshots.append(production._write_output_receipt(marker, receipt, cancelled=lambda: False))
    output = tmp_path/'published'
    with pytest.raises(RuntimeError, match='changed'):
        production._publish_verified_output(stage, output, snapshots, cancelled=lambda: False,
                                            source_guard=lambda: None)
    assert changed and not output.exists()


def test_completion_marker_must_match_exact_written_receipt(tmp_path, monkeypatch):
    original = production.atomic_json
    marker = tmp_path/'complete.json'
    def write_then_change(path, value):
        original(path, value)
        change(path, 'overwrite')
    monkeypatch.setattr(production, 'atomic_json', write_then_change)
    with pytest.raises(RuntimeError, match='receipt changed'):
        production._write_output_receipt(marker, {'status': 'complete'}, cancelled=lambda: False)


@pytest.mark.parametrize('boundary', ['first_guard', 'second_guard', 'directory_sync'])
def test_cancellation_before_native_rename_keeps_stage(tmp_path, monkeypatch, boundary):
    stage, output, _, _, snapshots = stage_output(tmp_path)
    stopped = False
    calls = 0
    def source_guard():
        nonlocal calls, stopped
        calls += 1
        if (boundary == 'first_guard' and calls == 1) or (boundary == 'second_guard' and calls == 2):
            stopped = True
    original_sync = jobs._sync_directory
    def sync(path):
        nonlocal stopped
        original_sync(path)
        if boundary == 'directory_sync' and Path(path) == stage:
            stopped = True
    monkeypatch.setattr(jobs, '_sync_directory', sync)
    with pytest.raises(RenderCancelled):
        production._publish_verified_output(stage, output, snapshots, cancelled=lambda: stopped,
                                            source_guard=source_guard)
    assert stopped and stage.is_dir() and not output.exists()


def test_valid_stage_publishes_and_reopens(tmp_path):
    stage, output, plan, receipt, snapshots = stage_output(tmp_path)
    production._publish_verified_output(stage, output, snapshots, cancelled=lambda: False,
                                        source_guard=lambda: None)
    assert not stage.exists()
    assert production._verified_output(output, 'test-run', lambda: False, plan=plan) == receipt


def test_existing_destination_is_never_replaced(tmp_path):
    stage, output, _, _, snapshots = stage_output(tmp_path)
    output.mkdir()
    (output/'owner.txt').write_text('existing destination', encoding='utf-8')
    with pytest.raises(OSError):
        production._publish_verified_output(stage, output, snapshots, cancelled=lambda: False,
                                            source_guard=lambda: None)
    assert stage.is_dir()
    assert (output/'owner.txt').read_text('utf-8') == 'existing destination'


@pytest.mark.parametrize('target', TARGETS)
@pytest.mark.parametrize('boundary', [1, 2])
def test_stage_mutation_during_final_input_recheck_is_refused(tmp_path, target, boundary):
    import os

    stage, output, _, _, snapshots = stage_output(tmp_path)
    calls = 0
    changed = []

    def input_guard():
        def recheck_inputs(*, _observe=True):
            nonlocal calls
            # Keep the original mutation at each observer boundary. The new
            # final content pass explicitly excludes arbitrary observers.
            if not _observe:
                assert calls < boundary
                return
            calls += 1
            if calls == boundary:
                path = stage / target
                before = path.stat()
                directory_before = production.file_identity(stage.lstat())
                data = path.read_bytes()
                path.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
                os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 2_000_000_000))
                assert path.stat().st_size == before.st_size
                assert path.stat().st_mtime_ns != before.st_mtime_ns
                assert production.file_identity(stage.lstat()) == directory_before
                changed.append(target)
        return recheck_inputs

    with pytest.raises(RuntimeError, match='changed'):
        production._publish_verified_output(stage, output, snapshots, cancelled=lambda: False,
            source_guard=lambda: None, input_guard=input_guard)
    assert changed == [target] and calls == boundary
    assert stage.is_dir() and not output.exists()


def test_unchanged_stage_with_final_input_recheck_publishes(tmp_path):
    stage, output, _, _, snapshots = stage_output(tmp_path)
    calls = []
    rechecks = []
    before = {p.name: p.read_bytes() for p in stage.iterdir()}

    def input_guard():
        def recheck_inputs(*, _observe=True):
            rechecks.append(_observe)
            if _observe:
                calls.append(True)
        return recheck_inputs

    production._publish_verified_output(stage, output, snapshots, cancelled=lambda: False,
        source_guard=lambda: None, input_guard=input_guard)
    assert calls == [True, True]
    assert rechecks == [True, False, True, False]
    assert not stage.exists()
    assert {p.name: p.read_bytes() for p in output.iterdir()} == before


@pytest.mark.parametrize('boundary', [1, 2])
def test_cancel_during_final_input_recheck_retains_stage(tmp_path, boundary):
    stage, output, _, _, snapshots = stage_output(tmp_path)
    calls = 0
    stopped = False

    def input_guard():
        def recheck_inputs(*, _observe=True):
            nonlocal calls, stopped
            if not _observe:
                assert not stopped
                return
            calls += 1
            if calls == boundary:
                stopped = True
        return recheck_inputs

    with pytest.raises(RenderCancelled):
        production._publish_verified_output(stage, output, snapshots, cancelled=lambda: stopped,
            source_guard=lambda: None, input_guard=input_guard)
    assert calls == boundary and stopped
    assert stage.is_dir() and not output.exists()
