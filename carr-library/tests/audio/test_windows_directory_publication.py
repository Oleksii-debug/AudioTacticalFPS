"""Real-file publication contracts with explicit Windows syscall failure seams.

The portable cases inject only the native rename result and a module-local clock.
Native open-scandir behavior is separately required by the Windows diagnostic.
"""
import os
from pathlib import Path
import sys

import pytest

from carr_library import file_publication as publication
from carr_library.audio import capture_process, jobs
from carr_library.audio.capture_types import AudioBudget, AudioError


class WindowsCalls:
    name = "nt"

    def __init__(self, rename):
        self.rename = rename

    def __getattr__(self, name):
        return getattr(os, name)


class Clock:
    def __init__(self, after_sleep=None):
        self.now = 0.0
        self.sleeps = []
        self.after_sleep = after_sleep

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        assert 0 < seconds <= .025
        self.sleeps.append(seconds)
        self.now += seconds
        if self.after_sleep is not None:
            self.after_sleep()


def denied(code=5):
    error = PermissionError(13, "explicit native failure seam")
    error.winerror = code
    return error


def prepare(tmp_path):
    root = tmp_path.resolve(strict=True)
    source, target = root / "input/stage", root / "output/complete"
    source.mkdir(parents=True)
    target.parent.mkdir()
    (source / "payload").write_bytes(b"unchanged staged bytes")
    return source, target


def native(monkeypatch, rename, clock=None, *, audio=False):
    proxy = WindowsCalls(rename)
    monkeypatch.setattr(publication, "os", proxy)
    clock = clock or Clock()
    monkeypatch.setattr(publication, "time", clock)
    if audio:
        monkeypatch.setattr(jobs, "os", proxy)
    return clock


@pytest.mark.parametrize("audio", [False, True])
def test_transient_directory_denial_then_actual_exclusive_move(tmp_path, monkeypatch, audio):
    source, target = prepare(tmp_path)
    before = source.stat()
    calls = []
    guard = []
    def rename(src, dst):
        calls.append((src, dst))
        if len(calls) == 1:
            raise denied()
        os.rename(src, dst)
    clock = native(monkeypatch, rename, audio=audio)
    if audio:
        jobs.publish_noreplace(source, target, cancelled=lambda: guard.append(1) or False)
        assert len(guard) == 3  # Initial admission, final flush and the retry.
    else:
        publication._windows_rename_no_replace(source, target, before_retry=lambda: guard.append(1))
        assert guard == [1]
    assert len(calls) == 2 and len(clock.sleeps) == 1
    assert not source.exists() and os.path.samestat(before, target.stat())
    assert (target / "payload").read_bytes() == b"unchanged staged bytes"


@pytest.mark.parametrize("clock_moves", [False, True])
def test_permanent_directory_denial_keeps_first_error_and_bounded_attempts(
        tmp_path, monkeypatch, clock_moves):
    source, target = prepare(tmp_path)
    errors = []
    def rename(src, dst):
        error = denied()
        errors.append(error)
        raise error
    clock = Clock()
    if not clock_moves:
        clock.monotonic = lambda: 0.0
    native(monkeypatch, rename, clock)
    with pytest.raises(PermissionError) as failure:
        publication._windows_rename_no_replace(source, target)
    assert failure.value is errors[0]
    assert 1 < len(errors) <= 40 and len(clock.sleeps) == len(errors) - 1
    assert sum(clock.sleeps) <= 1.0
    assert (source / "payload").read_bytes() == b"unchanged staged bytes"
    assert not target.exists()


@pytest.mark.parametrize("mode", ["file", "other-winerror", "untyped-permission", "other-oserror"])
def test_non_transient_or_file_errors_are_never_retried(tmp_path, monkeypatch, mode):
    source, target = prepare(tmp_path)
    if mode == "file":
        source = source / "payload"
    error = (denied(32) if mode == "other-winerror" else
             PermissionError("not a native WinError") if mode == "untyped-permission" else
             OSError("unrelated native failure") if mode == "other-oserror" else denied())
    calls = []
    def rename(src, dst):
        calls.append((src, dst))
        raise error
    clock = native(monkeypatch, rename)
    with pytest.raises(type(error)) as failure:
        publication._windows_rename_no_replace(source, target)
    assert failure.value is error and len(calls) == 1 and not clock.sleeps
    assert source.exists() and not target.exists()


@pytest.mark.parametrize("changed", ["stage", "source-parent", "target-parent", "directory-contents"])
def test_replaced_or_mutated_paths_are_not_retried(tmp_path, monkeypatch, changed):
    source, target = prepare(tmp_path)
    calls = []
    retained = tmp_path / "retained-original"
    def rename(src, dst):
        calls.append((src, dst))
        if changed == "directory-contents":
            (source / "new-unadmitted-file").write_bytes(b"foreign")
            # Explicitly make the metadata change observable even on coarse filesystems.
            stamp = source.stat()
            os.utime(source, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 1000000000))
        else:
            victim = source if changed == "stage" else source.parent if changed == "source-parent" else target.parent
            os.rename(victim, retained)
            victim.mkdir()
            (victim / "foreign").write_bytes(b"never delete")
        raise denied()
    native(monkeypatch, rename)
    with pytest.raises(ValueError, match="changed"):
        publication._windows_rename_no_replace(source, target)
    assert len(calls) == 1 and not target.exists()
    if changed == "stage":
        assert (retained / "payload").read_bytes() == b"unchanged staged bytes"
        assert (source / "foreign").read_bytes() == b"never delete"
    elif changed == "source-parent":
        assert (retained / "stage/payload").read_bytes() == b"unchanged staged bytes"
        assert (source.parent / "foreign").read_bytes() == b"never delete"
    elif changed == "target-parent":
        assert (source / "payload").read_bytes() == b"unchanged staged bytes"
        assert (target.parent / "foreign").read_bytes() == b"never delete"
    else:
        assert (source / "payload").read_bytes() == b"unchanged staged bytes"
        assert (source / "new-unadmitted-file").read_bytes() == b"foreign"


@pytest.mark.parametrize("kind", ["file", "directory"])
def test_destination_created_during_denial_is_never_replaced(tmp_path, monkeypatch, kind):
    source, target = prepare(tmp_path)
    calls = []
    def rename(src, dst):
        calls.append((src, dst))
        if kind == "directory":
            target.mkdir()
        else:
            target.write_bytes(b"other publisher")
        raise denied()
    native(monkeypatch, rename)
    with pytest.raises(FileExistsError):
        publication._windows_rename_no_replace(source, target)
    assert len(calls) == 1 and (source / "payload").read_bytes() == b"unchanged staged bytes"
    assert target.is_dir() if kind == "directory" else target.read_bytes() == b"other publisher"


def test_audio_retry_observes_actual_cancellation_before_another_native_call(tmp_path, monkeypatch):
    source, target = prepare(tmp_path)
    calls = []
    def rename(src, dst):
        calls.append((src, dst))
        raise denied()
    native(monkeypatch, rename, audio=True)
    with pytest.raises(jobs.RenderCancelled):
        jobs.publish_noreplace(source, target, cancelled=lambda: bool(calls))
    assert len(calls) == 1 and not target.exists()
    assert (source / "payload").read_bytes() == b"unchanged staged bytes"


@pytest.mark.parametrize("replacement", ["stage", "parent"])
def test_audio_retry_retains_its_original_admission(tmp_path, monkeypatch, replacement):
    source, target = prepare(tmp_path)
    calls = []
    def rename(src, dst):
        calls.append((src, dst))
        raise denied()
    native(monkeypatch, rename, audio=True)
    displaced = tmp_path / "old-owned"
    def cancelled():
        if calls:
            victim = source if replacement == "stage" else target.parent
            os.rename(victim, displaced)
            victim.mkdir()
            (victim / "foreign").write_bytes(b"not ours")
        return False
    with pytest.raises(ValueError, match="changed"):
        jobs.publish_noreplace(source, target, cancelled=cancelled)
    assert len(calls) == 1 and not target.exists()
    assert (source if replacement == "stage" else target.parent).joinpath("foreign").read_bytes() == b"not ours"


def test_expired_retry_budget_refuses_another_syscall_after_caller_validation(tmp_path, monkeypatch):
    source, target = prepare(tmp_path)
    calls = []
    def rename(src, dst):
        calls.append((src, dst))
        raise denied()
    clock = native(monkeypatch, rename)
    def guard():
        clock.now += 1.0
    with pytest.raises(PermissionError):
        publication._windows_rename_no_replace(source, target, before_retry=guard)
    assert len(calls) == 1 and not target.exists()


def test_success_has_no_post_commit_read_sleep_or_callback(tmp_path, monkeypatch):
    source, target = prepare(tmp_path)
    calls = []
    def forbidden(*args, **kwargs):
        raise AssertionError("No fallible operation belongs after commit.")
    with monkeypatch.context() as patch:
        clock = Clock()
        def rename(src, dst):
            calls.append((src, dst))
            os.rename(src, dst)
            patch.setattr(Path, "lstat", forbidden)
            clock.monotonic = clock.sleep = forbidden
        native(patch, rename, clock)
        publication._windows_rename_no_replace(source, target, before_retry=forbidden)
    assert len(calls) == 1 and (target / "payload").read_bytes() == b"unchanged staged bytes"


@pytest.mark.parametrize("condition", ["moved", "denied", "not-directory", "budget"])
def test_actual_owned_child_scan_handles_only_disappearance(tmp_path, monkeypatch, condition):
    root = tmp_path.resolve(strict=True)
    watched = root / "watched"
    watched.mkdir()
    stage = watched / "stage"
    stage.mkdir()
    (stage / "payload").write_bytes(b"bounded")
    if condition == "budget":
        (watched / "large").write_bytes(b"x" * 4097)
    moved = root / "moved-out"
    calls = []
    class ScanCalls:
        def __getattr__(self, name):
            return getattr(os, name)
        def scandir(self, path):
            if Path(path) == stage and not calls:
                calls.append(path)
                if condition in ("moved", "budget"):
                    os.rename(stage, moved)
                elif condition == "denied":
                    raise PermissionError("native denied")
                else:
                    raise NotADirectoryError("native path changed kind")
            return os.scandir(path)
    monkeypatch.setattr(capture_process, "os", ScanCalls())
    def run():
        return capture_process.run_process(
            [str(Path(sys.executable).resolve()), "-I", "-B", "-c", "print('owned completed')"],
            owned_tree=True, watch=(watched,),
            budget=AudioBudget(timeout=10, max_output_bytes=4096, reserve_disk_bytes=0))
    if condition == "moved":
        result = run()
        assert result.returncode == 0 and result.stdout.strip() == b"owned completed"
        assert (moved / "payload").read_bytes() == b"bounded" and not stage.exists()
        assert len(calls) == 1
    else:
        expected = PermissionError if condition == "denied" else NotADirectoryError if condition == "not-directory" else AudioError
        with pytest.raises(expected):
            run()
        if condition == "budget":
            assert (watched / "large").stat().st_size == 4097
        else:
            assert len(calls) == 1 and (stage / "payload").read_bytes() == b"bounded"
