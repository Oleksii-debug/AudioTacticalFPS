"""Synthetic product-pack boundary checks; no PE or model is executed.

Native resource writes and signature observations are injected. The real
preparation receipts, byte audits, no-replace publication and retained-owner
wait run unchanged. These tests do not claim native Windows qualification.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import threading
from types import SimpleNamespace

import pytest

from carr_library.audio.capture_types import AudioCleanupPending

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pack = load("tested_nemo_utf8_pack", ROOT / "packaging/nemo_utf8_pack.py")
fixtures = load("nemo_utf8_pack_pe_fixtures", Path(__file__).with_name("test_nemo_utf8_manifest.py"))


def record(path):
    raw = Path(path).read_bytes()
    return dict(bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())


def signed_observation(path):
    return dict(path=str(path), file=record(path),
        observed=dict(path=str(path), status="NotSigned", signer_present=False,
                      timestamp_present=False, signature_type="None"),
        observer=dict(authority=pack.OBSERVER,
                      executable=dict(bytes=1024, sha256="4" * 64)))


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    root = tmp_path / "Українська-бібліотека-😀"
    root.mkdir()
    source = root / "original.exe"
    source.write_bytes(fixtures.image())
    target = root / "prepared" / "nemo-speech.exe"
    target.parent.mkdir()
    monkeypatch.setattr(pack, "_windows_required", lambda: None)
    writes, signatures, stages, commands = [], [], [], []

    def update(path, language, manifest):
        writes.append(Path(path))
        parsed = pack.utility._pe(path.read_bytes())
        resources = dict(parsed["resources"])
        assert parsed["manifest_key"] == (24, 1, language)
        resources[parsed["manifest_key"]] = (1252, manifest)
        path.write_bytes(fixtures.image(resources))
        return (1252, 1252)

    def observe(path):
        signatures.append(Path(path))
        return signed_observation(path)

    def run(command, **options):
        commands.append((command, options))
        assert options["owned_tree"] is True
        assert Path(command[0]) == Path(pack.sys.executable)
        assert command[1:5] == ["-I", "-B", "-X", "utf8"]
        assert Path(command[5]) == Path(pack.__file__).resolve()
        assert command[6] == "--worker"
        assert options["allow_failure"] is True
        request = Path(command[7])
        stages.append(request.parent)
        assert options["watch"] == (request.parent,)
        assert options["cwd"] == str(request.parent)
        budget = options["budget"]
        assert budget.timeout == pack.WORKER_TIMEOUT
        assert budget.max_output_bytes == 2 * pack.utility.MAX_PE_BYTES + 2 * pack.MAX_RECORD
        assert budget.max_log_bytes == pack.MAX_LOG
        assert budget.max_staging_files == 4
        pack._worker(request)
        return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")

    monkeypatch.setattr(pack.utility, "_native_update", update)
    monkeypatch.setattr(pack, "_native_signature", observe)
    monkeypatch.setattr(pack.capture_process, "run_process", run)
    original = record(source)
    return SimpleNamespace(source=source, target=target, original=original, writes=writes,
        signatures=signatures, stages=stages, commands=commands, run=run,
        kwargs=dict(expected_sha256=original["sha256"], expected_bytes=original["bytes"]))


def prepare(inputs, target=None):
    return pack.prepare_utf8_executable(inputs.source, target or inputs.target, **inputs.kwargs)


def test_two_equal_copies_are_rechecked_and_published_with_relocatable_evidence(inputs):
    receipt = prepare(inputs)
    assert receipt["status"] == "DERIVED_ONLY"
    assert receipt["original"] == inputs.original == record(inputs.source)
    assert receipt["derived"] == record(inputs.target)
    assert receipt["derived"] != receipt["original"]
    assert receipt["two_independent_copies_equal"] is True
    assert receipt["native_execution"] == receipt["unicode_model_path"] == "NOT_RUN"
    assert receipt["manifest"]["codepage"] == {
        "original": 0, "native_before": 1252, "native_after": 1252, "derived": 1252}
    assert receipt["sources"] == pack._sources()
    assert len(inputs.writes) == 2 and len(inputs.signatures) == 3
    assert inputs.signatures == [inputs.source, *inputs.writes]
    assert len(inputs.commands) == 1
    assert all(not stage.exists() for stage in inputs.stages)
    assert str(inputs.source.parent) not in json.dumps(receipt, ensure_ascii=False)
    second = inputs.target.with_name("second.exe")
    assert prepare(inputs, second) == receipt
    assert second.read_bytes() == inputs.target.read_bytes()


@pytest.mark.parametrize("mutation", [
    "receipt-missing", "copy-missing", "copy-different", "receipt-incomplete",
    "request-mismatch", "extra-output", "changed-audit", "wrong-writer-codepage",
    "wrong-signature-path", "signed-copy", "missing-signature", "changed-observer",
    "boolean-schema", "duplicate-json-key", "oversized-receipt",
])
def test_incomplete_or_mismatched_worker_output_never_publishes(inputs, monkeypatch, mutation):
    def run(command, **options):
        result = inputs.run(command, **options)
        root = Path(command[-1]).parent
        path = root / pack.RECEIPT_NAME
        row = json.loads(path.read_text(encoding="utf-8"))
        if mutation == "receipt-missing":
            path.unlink()
        elif mutation == "copy-missing":
            (root / pack.COPY_NAMES[1]).unlink()
        elif mutation == "copy-different":
            with (root / pack.COPY_NAMES[1]).open("ab") as stream:
                stream.write(b"unadmitted extra bytes")
        elif mutation == "extra-output":
            (root / "unexpected.bin").write_bytes(b"unlisted")
        elif mutation == "duplicate-json-key":
            path.write_text('{"schema":1,"schema":1}', encoding="utf-8")
        elif mutation == "oversized-receipt":
            path.write_bytes(b"x" * (pack.MAX_RECORD + 1))
        else:
            if mutation == "receipt-incomplete":
                row["status"] = "PARTIAL"
            elif mutation == "request-mismatch":
                row["request_sha256"] = "0" * 64
            elif mutation == "changed-audit":
                row["copies"][0]["derived_pe"]["entry_point"] += 1
            elif mutation == "wrong-writer-codepage":
                row["copies"][0]["manifest"]["codepage"]["native_before"] = 65001
            elif mutation == "wrong-signature-path":
                row["signatures"][2]["observed"]["path"] = str(inputs.source)
            elif mutation == "signed-copy":
                row["signatures"][1]["observed"]["status"] = "Valid"
                row["signatures"][1]["observed"]["signer_present"] = True
            elif mutation == "missing-signature":
                row["signatures"].pop()
            elif mutation == "changed-observer":
                row["signatures"][2]["observer"]["executable"]["sha256"] = "5" * 64
            elif mutation == "boolean-schema":
                row["schema"] = True
            path.write_bytes(pack._json_bytes(row))
        return result

    monkeypatch.setattr(pack.capture_process, "run_process", run)
    with pytest.raises((ValueError, FileNotFoundError)):
        prepare(inputs)
    assert not inputs.target.exists()
    assert record(inputs.source) == inputs.original
    assert inputs.stages and all(not stage.exists() for stage in inputs.stages)


def test_late_original_change_refuses_the_otherwise_complete_receipt(inputs, monkeypatch):
    after_child = []
    read = pack._locked_bytes

    def run(command, **options):
        result = inputs.run(command, **options)
        after_child.append(True)
        return result

    def changed_snapshot(path, stream, before, maximum):
        raw = read(path, stream, before, maximum)
        # The injected snapshot is portable; a real Windows writer is refused
        # by the descriptor held throughout this same admission interval.
        return raw + b"late source change" if path == inputs.source and after_child else raw

    monkeypatch.setattr(pack.capture_process, "run_process", run)
    monkeypatch.setattr(pack, "_locked_bytes", changed_snapshot)
    with pytest.raises(ValueError, match="retained original changed"):
        prepare(inputs)
    assert not inputs.target.exists()
    assert record(inputs.source) == inputs.original
    assert all(not stage.exists() for stage in inputs.stages)


def test_hard_linked_worker_copy_is_not_admitted(inputs, monkeypatch, tmp_path):
    def run(command, **options):
        result = inputs.run(command, **options)
        os.link(Path(command[-1]).parent / pack.COPY_NAMES[0], tmp_path / "alias.exe")
        return result

    monkeypatch.setattr(pack.capture_process, "run_process", run)
    with pytest.raises(ValueError, match="single-link"):
        prepare(inputs)
    assert not inputs.target.exists()
    assert record(inputs.source) == inputs.original


@pytest.mark.parametrize("failure", ["hash", "bytes", "linked-source", "existing-target"])
def test_bad_original_or_existing_destination_is_rejected_before_child(inputs, tmp_path, failure):
    if failure == "hash":
        inputs.kwargs["expected_sha256"] = "0" * 64
    elif failure == "bytes":
        inputs.kwargs["expected_bytes"] += 1
    elif failure == "linked-source":
        os.link(inputs.source, tmp_path / "source-alias.exe")
    elif failure == "existing-target":
        inputs.target.write_bytes(b"keep existing owner bytes")
    with pytest.raises((ValueError, FileExistsError)):
        prepare(inputs)
    assert not inputs.commands
    if failure == "existing-target":
        assert inputs.target.read_bytes() == b"keep existing owner bytes"
    else:
        assert not inputs.target.exists()


def test_non_windows_preparation_refuses_before_stage_or_child(tmp_path, monkeypatch):
    monkeypatch.setattr(pack, "os", SimpleNamespace(name="posix"))
    with pytest.raises(ValueError, match="requires Windows"):
        pack.prepare_utf8_executable(tmp_path / "absent.exe", tmp_path / "target.exe",
                                     expected_sha256="0" * 64, expected_bytes=1)
    assert not list(tmp_path.iterdir())


def test_publication_failure_preserves_original_and_cleans_only_owned_stage(inputs, monkeypatch):
    actual_temporary = pack.TemporaryDirectory
    cleaned = []

    class CleanupFailure:
        def __init__(self, *args, **kwargs):
            self.actual = actual_temporary(*args, **kwargs)
            self.name = self.actual.name
        def cleanup(self):
            self.actual.cleanup()
            cleaned.append(True)
            raise OSError("secondary private stage cleanup failure")

    def refuse(source, target):
        assert Path(source).is_file()
        assert Path(target) == inputs.target
        raise OSError("synthetic exclusive publication refusal")

    monkeypatch.setattr(pack, "TemporaryDirectory", CleanupFailure)
    monkeypatch.setattr(pack, "publish_file_no_replace", refuse)
    with pytest.raises(OSError, match="exclusive publication") as caught:
        prepare(inputs)
    assert any("secondary private stage cleanup failure" in note for note in caught.value.__notes__)
    assert cleaned == [True]
    assert record(inputs.source) == inputs.original
    assert not inputs.target.exists()
    assert all(not stage.exists() for stage in inputs.stages)


def test_destination_created_during_child_is_never_replaced(inputs, monkeypatch):
    def run(command, **options):
        result = inputs.run(command, **options)
        inputs.target.write_bytes(b"another owner's completed file")
        return result

    monkeypatch.setattr(pack.capture_process, "run_process", run)
    with pytest.raises(FileExistsError):
        prepare(inputs)
    assert inputs.target.read_bytes() == b"another owner's completed file"
    assert record(inputs.source) == inputs.original


def test_uncertain_update_stays_inside_worker_without_receipt_or_cleanup(inputs, monkeypatch, tmp_path):
    root = tmp_path / "worker-owned-stage"
    root.mkdir()
    request = dict(schema=1, kind="nemo-utf8-pack-request", source=str(inputs.source),
                   pin=inputs.original, sources=pack._sources())
    pack._write_json(root / pack.REQUEST_NAME, request)
    error = OSError("synthetic uncertain native End")
    error.retained_resource_update = dict(lifecycle="UNCERTAIN_AFTER_END_FAILURE",
                                         retry_permitted=False)
    attempted, reads_after_failure = [], []
    read = pack.utility._read

    def fail(path, language, raw):
        attempted.append(Path(path))
        assert Path(path).exists()
        raise error

    def observe_read(path):
        if attempted:
            reads_after_failure.append(Path(path))
        return read(path)

    monkeypatch.setattr(pack.utility, "_native_update", fail)
    monkeypatch.setattr(pack.utility, "_read", observe_read)
    with pytest.raises(OSError) as caught:
        pack._worker(root / pack.REQUEST_NAME)
    assert caught.value is error
    assert attempted == [root / pack.COPY_NAMES[0]]
    assert not reads_after_failure
    assert (root / pack.COPY_NAMES[0]).is_file()
    assert not (root / pack.COPY_NAMES[1]).exists()
    assert not (root / pack.RECEIPT_NAME).exists()
    assert inputs.signatures == [inputs.source]
    assert record(inputs.source) == inputs.original


def test_pending_family_keeps_private_stage_until_actual_quiescent_event(inputs, monkeypatch):
    allowed, entered, done, quiescent = (threading.Event() for _ in range(4))
    seen, caught, readers = [], [], []
    real_open = pack.utility._open_reader

    def open_reader(path):
        stream = real_open(path)
        if Path(path) == inputs.source:
            readers.append(stream)
        return stream

    monkeypatch.setattr(pack.utility, "_open_reader", open_reader)

    class Owner:
        quiescent_event = quiescent

        def close(self):
            entered.set()
            if allowed.is_set():
                quiescent.set()
            return quiescent.is_set()

    pending = AudioCleanupPending("synthetic retained helper family", cleanup_owner=Owner())

    def run(command, **options):
        root = Path(command[-1]).parent
        (root / pack.COPY_NAMES[0]).write_bytes(b"unfinished owned target")
        seen.append(root)
        raise pending

    def operate():
        try:
            prepare(inputs)
        except BaseException as error:
            caught.append(error)
        finally:
            done.set()

    monkeypatch.setattr(pack.capture_process, "run_process", run)
    worker = threading.Thread(target=operate, daemon=True)
    worker.start()
    try:
        assert entered.wait(5)
        assert not done.is_set() and not quiescent.is_set()
        assert len(seen) == 1 and (seen[0] / pack.COPY_NAMES[0]).is_file()
        assert readers and any(not reader.closed for reader in readers)
        assert not inputs.target.exists()
        allowed.set()
        worker.join(5)
        assert not worker.is_alive()
        assert caught == [pending] and quiescent.is_set()
        assert all(reader.closed for reader in readers)
        assert not seen[0].exists() and not inputs.target.exists()
    finally:
        allowed.set()
        worker.join(5)


@pytest.mark.parametrize("interruption", [KeyboardInterrupt, SystemExit, OSError])
def test_cleanup_errors_never_release_stage_before_confirmed_settlement(inputs, monkeypatch, interruption):
    quiescent = threading.Event()
    stages, attempts = [], []

    class Owner:
        quiescent_event = quiescent

        def close(self):
            attempts.append(True)
            assert stages[0].is_dir()
            if len(attempts) == 1:
                raise interruption("synthetic retained-owner interruption")
            quiescent.set()
            return True

    pending = AudioCleanupPending("synthetic pending helper", cleanup_owner=Owner())

    def run(command, **options):
        stages.append(Path(command[-1]).parent)
        raise pending

    monkeypatch.setattr(pack.capture_process, "run_process", run)
    with pytest.raises(AudioCleanupPending) as caught:
        prepare(inputs)
    assert caught.value is pending
    assert quiescent.is_set() and len(attempts) == 2
    assert any("synthetic retained-owner interruption" in note for note in pending.__notes__)
    assert not stages[0].exists() and not inputs.target.exists()


def test_native_signature_uses_only_fixed_system_observer_and_child_environment(tmp_path, monkeypatch):
    source = tmp_path / "Оригінал-😀.exe"
    system = tmp_path / "powershell.exe"
    source.write_bytes(fixtures.image())
    system.write_bytes(b"synthetic system observer; never executed")
    monkeypatch.setattr(pack, "_system_powershell", lambda: (system, system.stat()))
    parent_environment = {"PSModulePath": "must not enter the child",
                          "PsMoDuLePaTh": "also must not enter the child"}
    monkeypatch.setattr(pack, "os", SimpleNamespace(environ=parent_environment, fstat=os.fstat))
    seen = []

    def run(command, **options):
        seen.append((command, options))
        assert options["owned_tree"] is True
        assert command[0] == str(system)
        assert command[1:4] == ["-NoLogo", "-NoProfile", "-NonInteractive"]
        assert source.as_posix() not in command
        assert options["env"]["RESONANCE_NEMO_SIGNATURE_INPUT"] == str(source)
        assert not any(key.casefold() == "psmodulepath" for key in options["env"])
        return SimpleNamespace(returncode=0,
            stdout=pack._json_bytes(signed_observation(source)["observed"]), stderr=b"")

    monkeypatch.setattr(pack.capture_process, "run_process", run)
    row = pack._native_signature(source)
    assert row["file"] == record(source)
    assert row["observed"]["status"] == "NotSigned"
    assert row["observer"] == dict(authority=pack.OBSERVER, executable=record(system))
    assert len(seen) == 1
    assert parent_environment == {"PSModulePath": "must not enter the child",
                                  "PsMoDuLePaTh": "also must not enter the child"}


def test_native_signature_retains_both_readers_while_family_cleanup_is_pending(tmp_path, monkeypatch):
    source, system = tmp_path / "source.exe", tmp_path / "powershell.exe"
    source.write_bytes(fixtures.image())
    system.write_bytes(b"synthetic system signature observer")
    monkeypatch.setattr(pack, "_system_powershell", lambda: (system, system.stat()))
    allowed, entered, quiescent = (threading.Event() for _ in range(3))
    streams, caught = [], []
    real_open = pack.utility._open_reader

    class Owner:
        quiescent_event = quiescent

        def close(self):
            entered.set()
            if allowed.is_set():
                quiescent.set()
            return quiescent.is_set()

    pending = AudioCleanupPending("synthetic pending signature observer", cleanup_owner=Owner())

    def open_reader(path):
        stream = real_open(path)
        streams.append(stream)
        return stream

    def run(command, **options):
        raise pending

    def operate():
        try:
            pack._native_signature(source)
        except BaseException as error:
            caught.append(error)

    monkeypatch.setattr(pack.utility, "_open_reader", open_reader)
    monkeypatch.setattr(pack.capture_process, "run_process", run)
    worker = threading.Thread(target=operate, daemon=True)
    worker.start()
    try:
        assert entered.wait(5)
        assert worker.is_alive() and not quiescent.is_set()
        assert len(streams) == 2 and all(not stream.closed for stream in streams)
        allowed.set()
        worker.join(5)
        assert not worker.is_alive() and caught == [pending] and quiescent.is_set()
        assert all(stream.closed for stream in streams)
    finally:
        allowed.set()
        worker.join(5)


def test_failed_helper_exit_retains_original_diagnostics_and_never_publishes(inputs, monkeypatch):
    def run(command, **options):
        result = inputs.run(command, **options)
        return SimpleNamespace(returncode=1, stdout=result.stdout,
            stderr=b'{"error":{"type":"OSError","message":"original native End refusal"}}\n')

    monkeypatch.setattr(pack.capture_process, "run_process", run)
    with pytest.raises(RuntimeError, match="exit 1") as caught:
        prepare(inputs)
    assert any("original native End refusal" in note for note in caught.value.__notes__)
    assert not inputs.target.exists()
    assert record(inputs.source) == inputs.original
    assert all(not stage.exists() for stage in inputs.stages)


def test_worker_failure_frame_keeps_primary_error_and_marks_unicode_truncation(capsys):
    error = OSError("original native refusal " + "😀" * 10000)
    error.retained_resource_update = dict(lifecycle="UNCERTAIN_AFTER_END_FAILURE")
    for _ in range(8):
        error.add_note("Україна " * 1000)
    pack._worker_failure(error)
    captured = capsys.readouterr()
    assert not captured.out
    assert len(captured.err.encode("utf-8")) <= 24 * 1024
    row = json.loads(captured.err)
    assert row["error"]["type"] == "OSError"
    assert row["error"]["message"].startswith("original native refusal")
    assert row["error"]["message_truncated"] is True
    assert row["error"]["notes_truncated"] is True
    assert row["uncertain_resource_update"] is True
    assert row["failed_outputs"] == "UNACCEPTED"


def test_broken_failure_output_does_not_replace_primary_or_touch_files(monkeypatch):
    class Broken:
        def write(self, value):
            raise KeyboardInterrupt("secondary failure while reporting")
        def flush(self):
            raise AssertionError("write failed first")

    error = OSError("original native error")
    monkeypatch.setattr(pack, "sys", SimpleNamespace(stderr=SimpleNamespace(buffer=Broken())))
    assert pack._worker_failure(error) is None
    assert str(error) == "original native error"


def test_receipt_close_failure_cannot_replace_original_write_error(tmp_path, monkeypatch):
    original = OSError("original receipt write failure")
    closed = []

    class Stream:
        def write(self, raw):
            raise original
        def close(self):
            closed.append(True)
            raise OSError("secondary receipt close failure")

    monkeypatch.setattr(Path, "open", lambda path, *args, **kwargs: Stream())
    with pytest.raises(OSError) as caught:
        pack._write_json(tmp_path / "receipt.json", {"schema": 1})
    assert caught.value is original and closed == [True]
    assert any("secondary receipt close failure" in note for note in original.__notes__)


def test_retained_original_reader_close_failure_prevents_publication(inputs, monkeypatch):
    actual_open, opened = pack.utility._open_reader, []

    class FailingClose:
        def __init__(self, wrapped):
            self.wrapped = wrapped
        def __getattr__(self, name):
            return getattr(self.wrapped, name)
        def close(self):
            self.wrapped.close()
            raise OSError("retained original reader close failed")

    def open_reader(path):
        stream = actual_open(path)
        if Path(path) == inputs.source:
            opened.append(stream)
            if len(opened) == 2:
                return FailingClose(stream)
        return stream

    monkeypatch.setattr(pack.utility, "_open_reader", open_reader)
    with pytest.raises(OSError, match="retained original reader close failed"):
        prepare(inputs)
    assert len(opened) > 2 and all(stream.closed for stream in opened)
    assert not inputs.target.exists()
    assert record(inputs.source) == inputs.original
    assert all(not stage.exists() for stage in inputs.stages)
