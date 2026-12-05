"""Finite integration oracles; no model, installer, network or native server.

The job tests use the existing explicit inert runtime fixture while preserving
real TranslationService, ProfileStore, EngineProfileStore, BudgetLedger, atomic
job publication and ResourceBroker native file leases. Separate controller
contracts exercise actual ordinary children. These fixtures cannot enter the
native qualification entry or grant installed-origin acceptance.
"""
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha1, sha256
import importlib.util
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import threading

import pytest

from carr_library.assistant import translation_hymt3 as hy
from carr_library.assistant import translation_hymt3_assets as assets
from carr_library.assistant import translation_hymt3_evidence as evidence
from carr_library.assistant import translation_hymt3_job as owned_job
from carr_library.assistant import translation_state as state
from carr_library.assistant.models import canonical
from carr_library.operations.broker import ResourceBroker

PROJECT = Path(os.environ.get("HYMT3_PRODUCT_PROJECT", Path(__file__).resolve().parents[2])).resolve(strict=True)
SCRIPT = Path(__file__).resolve().parents[2] / "scripts/qualify_hymt3_product_integration.py"
spec = importlib.util.spec_from_file_location("_hymt3_integration_oracles_test", SCRIPT)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)
SCENE_PATH = PROJECT / "tests/assistant/test_translation_hymt3_job.py"
SCENE_RAW = SCENE_PATH.read_bytes()
assert sha1(b"blob " + str(len(SCENE_RAW)).encode("ascii") + b"\0" + SCENE_RAW).hexdigest() == "627434cab98d782c1fd7992de7ac69b8b60e8aeb"
EXISTING = runpy.run_path(str(SCENE_PATH))


class Scene:
    def __init__(self, root, monkeypatch):
        self.base = EXISTING["Scene"](root, monkeypatch)
        self.service, self.profile, self.root = self.base.service, self.base.profile, self.base.root
        self.inventory_path = root / "public-text"
        self.inventory_path.mkdir()
        self.inventory = probe.TextInventory(self.inventory_path.resolve(strict=True))
        self.clock_value = 1_000_000_000
        self.window = probe.Window(self.clock_value, self.clock_value + 14400 * 10**9,
                                   clock=lambda: self.clock_value)
        self.window.begin_inference()
        previous_closed = EXISTING["SUPPORT"]["closed_record"]

        def text_closed(*args, **kwargs):
            if kwargs.get("final") is None:
                observed = EXISTING["SUPPORT"]["observation"]()
                plan = EXISTING["SUPPORT"]["model"].effective_tokens(observed)
                kwargs["final"] = {
                    "stderr": evidence.original(EXISTING["SUPPORT"]["loaded"](plan)
                        + b"finite explicitly inert source fixture\n", complete=True),
                    "stdout": evidence.original(b"ordinary source-contract stdout\n", complete=True)}
            value = previous_closed(*args, **kwargs)
            value["metadata"]["pid"] = os.getpid()  # fixture identity; no native acceptance
            return value
        monkeypatch.setitem(EXISTING["SUPPORT"], "closed_record", text_closed)

        scene = self.base
        class InertLeasedOwner(EXISTING["InertOwner"]):
            def __enter__(self):
                self.lease_scope = assets.reservation(scene.root, cancelled=self.cancelled,
                    disk_bytes=0, label="finite-contract")
                self.lease_check, self.lease_record = self.lease_scope.__enter__()
                try:
                    return super().__enter__()
                except BaseException:
                    self.lease_scope.__exit__(None, None, None)
                    raise

            def checkpoint(self):
                super().checkpoint()
                if hasattr(self, "lease_check"):
                    self.lease_check()
                return False

            def __exit__(self, kind, error, trace):
                first = None
                try:
                    super().__exit__(kind, error, trace)
                    self.originals["metadata"]["reservation"] = deepcopy(self.lease_record)
                except BaseException as failure:
                    first = failure
                try:
                    self.lease_scope.__exit__(None, None, None)
                except BaseException as later:
                    first = probe.keep(first, later, "Fixture lease close")
                if first is not None:
                    raise first
                return False
        monkeypatch.setattr(owned_job, "open_runtime",
            lambda root, binding, **options: InertLeasedOwner(scene, root, binding, **options))
        actual_submit = self.service.submit
        def submit(*args, **kwargs):
            result = actual_submit(*args, **kwargs)
            scene.current_id = result
            return result
        monkeypatch.setattr(self.service, "submit", submit)

    def run(self):
        return probe.run_job(self.service, self.profile, probe.ENGLISH, "en", "uk",
            inventory=self.inventory, label="en-uk", window=self.window, stop_after_first=True)


def test_real_saved_job_stop_resume_keeps_first_original_and_only_two_logical_operations(tmp_path, monkeypatch):
    scene = Scene(tmp_path, monkeypatch)
    result = scene.run()
    job = scene.service.jobs.load(result["id"])
    assert job["status"] == "complete" and job["pending"] is None
    assert [row["originals"]["status"] for row in job["runtime_attempts"]] == ["STOPPED", "COMPLETE"]
    assert len(scene.base.owners) == 2 and all(owner.settled and owner.adopted for owner in scene.base.owners)
    assert [row[0] for row in scene.base.transport.calls] == ["/tokenize", "/completion"] * 2
    assert len(scene.service.gateway.ledger.report(result["id"])) == 2
    assert scene.inventory_path.joinpath("en-uk.first-receipt-before.json").read_bytes() == scene.inventory_path.joinpath("en-uk.first-receipt-after.json").read_bytes()
    paused = probe.decode(scene.inventory_path.joinpath("en-uk-paused.job.json").read_bytes())
    assert paused["status"] == "paused" and paused["pending"] is None
    assert len(paused["receipts"]) == 1
    assert probe.decode(scene.inventory_path.joinpath("en-uk.paused-broker.json").read_bytes())["leases"] == []
    stop = probe.decode(scene.inventory_path.joinpath("en-uk.stop.json").read_bytes())
    assert len(stop["broker"]["leases"]) == 1
    assert stop["broker"]["leases"][0]["request"]["cpu_slots"] == 2
    assert stop["broker"]["leases"][0]["request"]["memory_bytes"] == 9 * 1024**3
    assert "".join(row["text"] for row in job["receipts"]) == probe.ENGLISH
    assert scene.inventory.verify()["binary_members"] == 0


def test_actual_reading_copy_works_after_owned_profile_disable_without_new_wires(tmp_path, monkeypatch):
    scene = Scene(tmp_path, monkeypatch)
    result = scene.run()
    before = scene.service.jobs.path(result["id"]).read_bytes()
    calls = deepcopy(scene.base.transport.calls)
    rows = scene.base.engines.snapshot()
    assert rows.profile(scene.profile.id).enabled is True
    scene.base.engines.set_enabled(scene.profile.id, False)
    assert scene.base.engines.snapshot().profile(scene.profile.id).enabled is False
    with pytest.raises((ValueError, PermissionError)):
        scene.service.runtime_binding(scene.profile)
    drafts = probe.reading_copies(scene.service, [result], scene.inventory, scene.window)
    assert drafts[0]["semantic_approval"] is False
    assert drafts[0]["quotation_authority"] is False
    assert scene.service.jobs.path(result["id"]).read_bytes() == before
    assert scene.base.transport.calls == calls
    value = probe.decode(scene.inventory_path.joinpath("en-uk.reading-copy.json").read_bytes())
    assert value["job_id"] == result["id"]
    assert scene.inventory_path.joinpath("en-uk.source.txt").read_text(encoding="utf-8") == probe.ENGLISH
    assert scene.inventory_path.joinpath("en-uk.machine.txt").read_text(encoding="utf-8") == probe.ENGLISH


def test_progress_observer_failure_stops_before_remainder_and_keeps_original_failure(tmp_path, monkeypatch):
    scene = Scene(tmp_path, monkeypatch)
    actual = probe.saved_job
    injected = []
    def fail_after_first(service, identity):
        value, raw = actual(service, identity)
        if value["status"] == "running" and value["receipts"] and not injected:
            injected.append(value["receipts"][0]["operation_id"])
            raise OSError("finite first-receipt observation failure")
        return value, raw
    monkeypatch.setattr(probe, "saved_job", fail_after_first)
    with pytest.raises(OSError, match="finite first-receipt observation failure"):
        scene.run()
    assert len(injected) == 1
    job = scene.service.jobs.load(scene.base.current_id)
    assert job["status"] == "paused" and job["pending"] is None
    assert len([row for row in job["receipts"] if row["operation_id"] is not None]) == 1
    assert [row[0] for row in scene.base.transport.calls] == ["/tokenize", "/completion"]
    assert scene.base.owners[0].settled and scene.base.owners[0].adopted


def test_altered_first_receipt_is_refused_before_any_remainder_replay(tmp_path, monkeypatch):
    scene = Scene(tmp_path, monkeypatch)
    actual_resume = scene.service.resume
    calls = []
    def changed_after_stop(*args, **kwargs):
        result = actual_resume(*args, **kwargs)
        calls.append(result["status"])
        if result["status"] == "paused":
            job = scene.service.jobs.load(result["id"])
            job["receipts"][0]["text"] += " foreign"
            # Invalid direct bytes remain an original failure, never a valid save.
            scene.service.jobs.path(result["id"]).write_text(canonical(job), encoding="utf-8")
        return result
    monkeypatch.setattr(scene.service, "resume", changed_after_stop)
    with pytest.raises(ValueError):
        scene.run()
    assert calls == ["paused"]
    assert [row[0] for row in scene.base.transport.calls] == ["/tokenize", "/completion"]


def test_loaded_role_or_pending_family_cannot_be_reclassified_as_closed(tmp_path, monkeypatch):
    scene = Scene(tmp_path, monkeypatch)
    result = scene.run()
    job = scene.service.jobs.load(result["id"])
    original = job["runtime_attempts"][0]["originals"]
    cases = []
    for key, replacement in (("owned_family_settled", False),
                             ("native_admitted", False), ("pid", True)):
        changed = deepcopy(original)
        changed["metadata"][key] = replacement
        cases.append(changed)
    changed = deepcopy(original)
    changed["metadata"]["loaded_after"] = {}
    cases.append(changed)
    changed = deepcopy(original)
    changed["metadata"]["token_plan"]["argv_overrides"] = []
    cases.append(changed)
    for changed in cases:
        with pytest.raises(ValueError):
            probe.closed_runtime(changed, "STOPPED", job["runtime_binding"])


def append_opaque_stdout(record, suffix):
    """Keep real loaded-role observations coherent with finite opaque log bytes."""
    before = deepcopy(record["metadata"]["loaded_before"])
    previous = deepcopy(record["metadata"]["loaded_after"])
    final = evidence.bytes_from(record["streams"]["stdout"]) + suffix
    record["streams"]["stdout"] = evidence.original(final, complete=True)
    loaded = EXISTING["SUPPORT"]["model"].loaded_tokens(
        evidence.bytes_from(record["streams"]["stderr"]) + b"\n" + final,
        record["metadata"]["token_plan"])
    assert all(loaded[key] == previous[key] for key in ("roles", "eog", "authority"))
    assert loaded["original_log_bytes"] == previous["original_log_bytes"] + len(suffix)
    assert loaded["original_log_sha256"] != previous["original_log_sha256"]
    record["metadata"]["loaded_after"] = loaded
    assert record["metadata"]["loaded_before"] == before
    evidence.validate(record)


def test_nested_binary_original_refuses_before_enclosing_job_enters_public_inventory(tmp_path, monkeypatch):
    scene = Scene(tmp_path, monkeypatch)
    result = scene.run()
    job = scene.service.jobs.load(result["id"])
    changed = deepcopy(job)
    record = changed["runtime_attempts"][0]["originals"]
    append_opaque_stdout(record, b"\xff\x00binary-test-only")
    # Existing runtime validator permits lossless opaque logs. The public text
    # boundary is stricter and must check nested raw bytes before its job copy.
    state.validate_translation_job(changed)
    output = tmp_path / "binary-refusal"
    output.mkdir()
    inventory = probe.TextInventory(output.resolve(strict=True))
    with pytest.raises((ValueError, UnicodeError)):
        probe.retain_job_texts(inventory, "bad", changed, canonical(changed).encode("utf-8"))
    assert list(output.iterdir()) == [] and inventory.rows == {}


def test_text_inventory_is_exact_create_only_and_refuses_links_nontext_and_unlisted_files(tmp_path):
    root = tmp_path.resolve(strict=True) / "public"
    root.mkdir()
    inventory = probe.TextInventory(root)
    raw = b'{"exact":true}\n'
    inventory.add("receipt.json", raw)
    row = inventory.verify()["files"][0]
    assert row["bytes"] == len(raw) and row["sha256"] == sha256(raw).hexdigest()
    assert row["git_blob"] == sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    for name, body in (("receipt.json", raw), ("../outside.txt", b"x"),
                       ("native.exe", b"MZ"), ("binary.txt", b"\xff\x00"),
                       ("duplicate.json", b'{"a":1,"a":2}')):
        with pytest.raises((ValueError, UnicodeError)):
            inventory.add(name, body)
    assert not (tmp_path / "outside.txt").exists()
    (root / "foreign.dll").write_bytes(b"MZ")
    with pytest.raises(ValueError, match="unlisted"):
        inventory.verify()
    assert (root / "foreign.dll").read_bytes() == b"MZ"


def test_text_retention_readback_failure_preserves_written_original_and_never_admits_row(tmp_path, monkeypatch):
    root = tmp_path.resolve(strict=True) / "public"
    root.mkdir()
    inventory = probe.TextInventory(root)
    actual = probe.read_original
    reached = []
    def fail(path, maximum):
        if Path(path).name == "receipt.json":
            reached.append(Path(path).read_bytes())
            raise OSError("finite retained readback failure")
        return actual(path, maximum)
    monkeypatch.setattr(probe, "read_original", fail)
    with pytest.raises(OSError, match="finite retained readback failure"):
        inventory.add("receipt.json", b'{"original":7}\n')
    assert reached == [b'{"original":7}\n']
    assert (root / "receipt.json").read_bytes() == reached[0]
    assert inventory.rows == {}


def test_same_total_and_inference_deadlines_include_final_observation_without_reset():
    tick = [10**9]
    window = probe.Window(tick[0], tick[0] + 14400 * 10**9, clock=lambda: tick[0])
    window.begin_inference()
    original = window.receipt()
    with pytest.raises(ValueError, match="cannot restart"):
        window.begin_inference()
    tick[0] = original["inference_deadline_ns"] - 1
    assert window.check() is False
    tick[0] += 1
    with pytest.raises(TimeoutError):
        window.check()
    with pytest.raises(ValueError):
        window.receipt()
    second = probe.Window(1, 10, clock=lambda: 9)
    assert second.receipt()["observed_ns"] == 9
    second.clock = lambda: 10
    with pytest.raises(ValueError):
        second.receipt()


def test_later_native_error_cannot_replace_first_progress_observation_failure(tmp_path, monkeypatch):
    scene = Scene(tmp_path, monkeypatch)
    actual_saved, actual_resume = probe.saved_job, scene.service.resume
    injected = []
    def fail_saved(service, identity):
        job, raw = actual_saved(service, identity)
        if job["status"] == "running" and job["receipts"] and not injected:
            injected.append(True)
            raise OSError("finite first observer failure")
        return job, raw
    def fail_later(*args, **kwargs):
        actual_resume(*args, **kwargs)
        raise RuntimeError("finite later settlement caller failure")
    monkeypatch.setattr(probe, "saved_job", fail_saved)
    monkeypatch.setattr(scene.service, "resume", fail_later)
    with pytest.raises(OSError, match="finite first observer failure") as caught:
        scene.run()
    assert injected == [True]
    assert any("finite later settlement caller failure" in note
               for note in getattr(caught.value, "__notes__", ()))
    assert len(scene.base.transport.calls) == 2
    assert scene.base.owners[0].settled and scene.base.owners[0].adopted


def ordinary_command(code):
    logical = Path(sys.executable).resolve(strict=True)
    physical = Path(sys._base_executable).resolve(strict=True)
    environment = dict(os.environ)
    assert not any(key.upper() in ("PYTHONEXECUTABLE", "__PYVENV_LAUNCHER__")
                   for key in environment)
    if os.name == "nt" and physical != logical:
        environment["__PYVENV_LAUNCHER__"] = str(logical)
    return [str(physical), "-I", "-B", "-X", "utf8", "-c", code], environment


def ordinary_owner(tmp_path, *, seconds=30, clock=None):
    from carr_library.audio import capture_process
    selected = probe.monotonic_ns if clock is None else clock
    started = selected()
    window = probe.Window(started, started + 60 * 10**9, clock=selected)
    owner = probe.OwnedCommands(tmp_path.resolve(strict=True) / "private-commands",
                               capture_process, window, {"finite": seconds}, clock=selected)
    return owner


def test_real_ordinary_child_has_exact_direct_pid_and_positive_family_before_output_admission(tmp_path):
    owner = ordinary_owner(tmp_path)
    command, environment = ordinary_command(
        "import json,os,sys; print(json.dumps(dict(pid=os.getpid(),executable=sys.executable,"
        "base_executable=sys._base_executable,prefix=sys.prefix,version=list(sys.version_info[:3]),"
        "isolated=sys.flags.isolated,utf8=sys.flags.utf8_mode))); print('finite stderr',file=sys.stderr)")
    record = owner("finite", command, cwd=tmp_path.resolve(strict=True),
                   environment=environment, timeout=30)
    child = probe.decode(Path(record["stdout"]["path"]).read_bytes())
    assert child["pid"] == record["owned_pid"]
    assert Path(child["base_executable"]).resolve(strict=True) == Path(command[0])
    if os.name == "nt":
        assert Path(child["executable"]).resolve(strict=True) == Path(sys.executable).resolve(strict=True)
        assert Path(child["prefix"]).resolve(strict=True) == Path(sys.prefix).resolve(strict=True)
    assert child["isolated"] == child["utf8"] == 1
    assert record["returncode"] == 0 and record["owned_family_settled"] is True
    assert record["created_ns"] <= record["exit_observed_ns"] <= record["family_settled_ns"] <= record["completed_ns"] < record["deadline_ns"]
    assert Path(record["stderr"]["path"]).read_bytes() == b"finite stderr\n" or Path(record["stderr"]["path"]).read_bytes() == b"finite stderr\r\n"
    receipt_raw = (owner.directory / "finite.owner.json").read_bytes()
    receipt = probe.decode(receipt_raw)
    assert receipt["status"] == "PROCESS_SETTLED_PENDING_RECEIPT_RETENTION"
    assert receipt["completed_ns"] is None and receipt["receipt"] is None
    assert record["receipt"] == {"path": str(owner.directory / "finite.owner.json"),
                                 **probe.identity(receipt_raw)}
    expected = deepcopy(record)
    expected.update(status=receipt["status"], completed_ns=None, receipt=None)
    assert receipt == expected
    assert record["before_receipt_ns"] <= record["completed_ns"] < record["deadline_ns"]
    with pytest.raises(ValueError):
        owner("finite", command, cwd=tmp_path.resolve(strict=True),
              environment=environment, timeout=30)


def test_actual_nonzero_exit_remains_primary_over_later_retained_stream_failure(tmp_path, monkeypatch):
    owner = ordinary_owner(tmp_path)
    command, environment = ordinary_command(
        "import sys; print('finite original stdout',flush=True); "
        "print('finite original stderr',file=sys.stderr,flush=True); raise SystemExit(7)")
    actual = owner._retained_stream
    reached = []
    def fail_stderr(stream, path):
        if path.name.endswith(".stderr.bin"):
            assert owner.records["finite"]["owned_family_settled"] is True
            reached.append(path.read_bytes())
            raise OSError("finite secondary held-stream read")
        return actual(stream, path)
    monkeypatch.setattr(owner, "_retained_stream", fail_stderr)
    with pytest.raises(RuntimeError, match="exited 7") as caught:
        owner("finite", command, cwd=tmp_path.resolve(strict=True),
              environment=environment, timeout=30)
    assert len(reached) == 1 and b"finite original stderr" in reached[0]
    assert any("finite secondary held-stream read" in note for note in caught.value.__notes__)
    record = caught.value._owned_command_record
    assert record["returncode"] == 7 and record["owned_family_settled"] is True
    assert record["stdout"]["complete"] is True and record["stderr"] is None
    assert (owner.directory / "finite.stderr.bin").read_bytes() == reached[0]



def test_real_completed_wait_exit_is_retained_before_later_close_or_clock_error(tmp_path, monkeypatch):
    from carr_library.audio import capture_process
    actual_start = capture_process.start_owned_process
    for failure in ("retention", "observation-clock"):
        directory = tmp_path / failure
        directory.mkdir()
        waited, reading, clock_errors = [], [], []
        def clock():
            if failure == "observation-clock" and waited and not clock_errors:
                clock_errors.append(waited[:])
                raise OSError("finite immediately after observed wait clock failure")
            return probe.monotonic_ns()
        owner = ordinary_owner(directory, clock=clock)
        actual_retained = owner._retained_stream
        with monkeypatch.context() as patch:
            def start(*args, **kwargs):
                process = actual_start(*args, **kwargs)
                real_poll, real_wait = process.poll, process.wait
                inside = [False]
                def poll():
                    if not inside[0] and not waited:
                        return None
                    return real_poll()
                def wait(*, timeout):
                    inside[0] = True
                    try:
                        code = real_wait(timeout=timeout)
                    finally:
                        inside[0] = False
                    waited.append(code)
                    return code
                patch.setattr(process, "poll", poll)
                patch.setattr(process, "wait", wait)
                return process
            def retained(stream, path):
                if failure == "retention" and not reading:
                    reading.append(path.name)
                    assert waited == [7]
                    raise OSError("finite after-wait retention failure")
                return actual_retained(stream, path)
            patch.setattr(capture_process, "start_owned_process", start)
            patch.setattr(owner, "_retained_stream", retained)
            command, environment = ordinary_command("print('finite wait original',flush=True); raise SystemExit(7)")
            with pytest.raises(RuntimeError, match="exited 7") as caught:
                owner("finite", command, cwd=directory.resolve(strict=True),
                      environment=environment, timeout=30)
        assert waited == [7]
        record = caught.value._owned_command_record
        assert record["returncode"] == 7 and record["owned_family_settled"] is True
        assert record["status"] == "FAIL" and "exited 7" in record["error"]
        if failure == "retention":
            assert len(reading) == 1 and clock_errors == []
            assert any("finite after-wait retention failure" in note for note in caught.value.__notes__)
        else:
            assert reading == [] and clock_errors == [[7]]
            assert record["exit_observed_ns"] is None
            assert any("finite immediately after observed wait clock failure" in note
                       for note in caught.value.__notes__)



def test_successful_child_and_physical_closure_cannot_pass_a_late_final_read(tmp_path, monkeypatch):
    for failure in ("stream", "receipt-late", "receipt-read-error"):
        directory = tmp_path / failure
        directory.mkdir()
        tick = [1_000_000_000]
        owner = ordinary_owner(directory, seconds=30, clock=lambda: tick[0])
        actual_stream, actual_read = owner._retained_stream, probe.read_original
        reached = []
        with monkeypatch.context() as patch:
            def late_stream(stream, path):
                row = actual_stream(stream, path)
                if failure == "stream" and path.name.endswith(".stderr.bin"):
                    reached.append(path.name)
                    tick[0] = owner.records["finite"]["deadline_ns"]
                return row
            def receipt_read(path, limit):
                raw = actual_read(path, limit)
                if failure.startswith("receipt-") and Path(path).name == "finite.owner.json":
                    reached.append(raw)
                    original = probe.decode(raw)
                    assert original["status"] == "PROCESS_SETTLED_PENDING_RECEIPT_RETENTION"
                    assert original["completed_ns"] is None
                    if failure == "receipt-read-error":
                        raise OSError("finite final owner receipt read failure")
                    tick[0] = owner.records["finite"]["deadline_ns"]
                return raw
            patch.setattr(owner, "_retained_stream", late_stream)
            patch.setattr(probe, "read_original", receipt_read)
            command, environment = ordinary_command("print('complete finite original')")
            expected_error = OSError if failure == "receipt-read-error" else TimeoutError
            with pytest.raises(expected_error) as caught:
                owner("finite", command, cwd=directory.resolve(strict=True),
                      environment=environment, timeout=30)
        record = caught.value._owned_command_record
        assert len(reached) == 1 and record["returncode"] == 0
        assert record["owned_family_settled"] is True and record["status"] == "FAIL"
        assert record["stdout"]["complete"] is True and record["stderr"]["complete"] is True
        assert record["completed_ns"] is None and record["error"].startswith(expected_error.__name__ + ":")
        if failure.startswith("receipt-"):
            assert (owner.directory / "finite.owner.json").read_bytes() == reached[0]
            assert record["before_receipt_ns"] < record["deadline_ns"]
            if failure == "receipt-read-error":
                assert record["receipt"] is None and "final owner receipt read failure" in record["error"]
            else:
                assert record["receipt"]["sha256"] == probe.identity(reached[0])["sha256"]


def test_fast_finished_child_output_limit_retains_actual_file_without_false_complete_digest(tmp_path, monkeypatch):
    owner = ordinary_owner(tmp_path)
    monkeypatch.setattr(owner, "STREAM_BYTES", 1024)
    command, environment = ordinary_command("import sys; sys.stdout.buffer.write(b'x'*2049); sys.stdout.buffer.flush()")
    with pytest.raises(ValueError) as caught:
        owner("finite", command, cwd=tmp_path.resolve(strict=True),
              environment=environment, timeout=30)
    record = caught.value._owned_command_record
    assert record["owned_family_settled"] is True and record["status"] == "FAIL"
    assert record["stdout"] is None
    assert (owner.directory / "finite.stdout.bin").read_bytes() == b"x" * 2049


def test_real_appended_log_bytes_keep_each_original_digest_but_same_validated_roles(tmp_path):
    from carr_library.assistant import translation_hymt3_model as model
    from carr_library.assistant import translation_hymt3_runtime as runtime
    support = EXISTING["SUPPORT"]
    observation = support["observation"]()
    plan = model.effective_tokens(observation)
    prefix = support["loaded"](plan)
    path = tmp_path.resolve(strict=True) / "finite-runtime.log"
    with path.open("x+b") as writer:
        writer.write(prefix)
        writer.flush()
        before, error = runtime.held_log_original(writer)
        assert error is None
        writer.seek(0, 2)
        writer.write(b"completion request finished; owned family is now closed\n")
        writer.flush()
        final, error = runtime.held_log_original(writer)
        assert error is None
    source = support["binding"](tmp_path.resolve(strict=True))
    initial = evidence.initial("d" * 32, source,
        str(tmp_path.resolve(strict=True) / "runtime/hymt3" / ("d" * 32)))
    empty = evidence.original(b"", complete=True)
    original = support["closed_record"](tmp_path.resolve(strict=True), source=source,
        final={"stderr": final, "stdout": empty})
    metadata = deepcopy(original["metadata"])
    metadata["pid"] = os.getpid()  # explicit finite fixture, no model or process authority
    metadata["loaded_before"] = model.loaded_tokens(evidence.bytes_from(before) + b"\n", plan)
    metadata["loaded_after"] = model.loaded_tokens(evidence.bytes_from(final) + b"\n", plan)
    record = evidence.completed(initial, metadata=metadata,
        before={"stderr": before, "stdout": empty},
        final={"stderr": final, "stdout": empty}, readiness=original["readiness"])
    assert metadata["loaded_before"]["original_log_sha256"] != metadata["loaded_after"]["original_log_sha256"]
    assert metadata["loaded_before"]["original_log_bytes"] < metadata["loaded_after"]["original_log_bytes"]
    assert probe.closed_runtime(record, "COMPLETE", source) == record
    for name, field, value in (("loaded_before", "original_log_bytes", 0),
                               ("loaded_after", "original_log_sha256", "0" * 64),
                               ("loaded_after", "roles", {}),
                               ("loaded_before", "eog", [])):
        changed = deepcopy(record)
        changed["metadata"][name][field] = value
        with pytest.raises(ValueError):
            probe.closed_runtime(changed, "COMPLETE", source)


def test_actual_namespace_import_uses_only_catalog_directory_and_refuses_foreign_paths(tmp_path):
    root = tmp_path.resolve(strict=True)
    source = root / "ordinary-namespace"
    package = source / "carr_library"
    namespace = package / "ingest"
    foreign = package / "foreign"
    namespace.mkdir(parents=True)
    foreign.mkdir()
    originals = {
        "carr_library/__init__.py": b'"""Explicit inert namespace fixture."""\n',
        "carr_library/ingest/writer_guard.py": b"VALUE = 7\n",
    }
    rows = []
    for name, raw in originals.items():
        path = source / name
        path.write_bytes(raw)
        rows.append(dict(path=str(path), installed_relative=name, required_runtime=True,
                         **probe.identity(raw)))
    code = (
        "import importlib,importlib.util,json,os,sys; from pathlib import Path; "
        "payload=json.loads(sys.argv[1]); "
        "spec=importlib.util.spec_from_file_location('_ordinary_origin_probe',payload['script']); "
        "probe=importlib.util.module_from_spec(spec); spec.loader.exec_module(probe); "
        "sys.path.insert(0,payload['source']); "
        "import carr_library.ingest.writer_guard; import carr_library.ingest as ns; "
        "rows=payload['rows']; before=probe.collect_product_origins(rows); refused=[]; "
        "original_path=ns.__path__; original_spec=ns.__spec__.submodule_search_locations;\n"
        "for kind in ('additional_path','foreign_path','additional_spec'):\n"
        "    ns.__path__=original_path; ns.__spec__.submodule_search_locations=original_spec\n"
        "    if kind=='additional_path': ns.__path__=[str(Path(payload['source'])/'carr_library/ingest'),payload['foreign']]\n"
        "    elif kind=='foreign_path': ns.__path__=[payload['foreign']]; ns.__spec__.submodule_search_locations=[payload['foreign']]\n"
        "    else: ns.__spec__.submodule_search_locations=list(original_spec)+[payload['foreign']]\n"
        "    try: probe.collect_product_origins(rows)\n"
        "    except ValueError: refused.append(kind)\n"
        "    else: raise AssertionError('foreign namespace accepted')\n"
        "ns.__path__=original_path; ns.__spec__.submodule_search_locations=original_spec\n"
        "importlib.import_module('carr_library.foreign')\n"
        "try: probe.collect_product_origins(rows)\n"
        "except ValueError: refused.append('undeclared_namespace')\n"
        "else: raise AssertionError('undeclared namespace accepted')\n"
        "del sys.modules['carr_library.foreign']\n"
        "files,namespaces=probe.origin_catalog(rows)\n"
        "old=Path(payload['source'])/'carr_library/ingest'; old.rename(old.with_name('retired')); old.mkdir()\n"
        "try: probe.require_origin_rows(before,files,namespaces)\n"
        "except ValueError: refused.append('replaced_directory')\n"
        "else: raise AssertionError('replacement namespace accepted')\n"
        "print(json.dumps(dict(pid=os.getpid(),before=before,refused=refused)))\n"
    )
    owner = ordinary_owner(root)
    command, environment = ordinary_command(code)
    command.append(json.dumps(dict(script=str(SCRIPT.resolve(strict=True)), source=str(source),
                                   foreign=str(foreign), rows=rows)))
    record = owner("finite", command, cwd=root, environment=environment, timeout=30)
    observed = probe.decode(Path(record["stdout"]["path"]).read_bytes())
    assert observed["pid"] == record["owned_pid"]
    assert [row["kind"] for row in observed["before"]] == ["FILE", "NAMESPACE", "FILE"]
    assert observed["before"][1]["module"] == "carr_library.ingest"
    assert observed["before"][1]["search_locations"] == [str(namespace)]
    assert observed["refused"] == ["additional_path", "foreign_path", "additional_spec",
                                   "undeclared_namespace", "replaced_directory"]
    declared = json.loads((SCRIPT.parent / probe.INPUT_NAME).read_text(encoding="utf-8"))["payloads"]
    actual_rows = [dict(row, path=str(PROJECT.parent / row["source_relative"])) for row in declared]
    files, namespaces = probe.origin_catalog(actual_rows)
    assert len(files) == 500 and len(namespaces) == 13
    assert namespaces["carr_library.ingest"] == str(PROJECT / "src/carr_library/ingest")


def test_real_child_claim_remains_exact_pid_request_clock_and_runtime_without_descendant_adoption(tmp_path):
    root = tmp_path.resolve(strict=True)
    owner = ordinary_owner(root)
    request = dict(window=dict(start_ns=owner.window.start_ns, deadline_ns=owner.window.deadline_ns),
                   clock=probe.clock_domain())
    raw_request = probe.packed(request)
    code = (
        "import importlib.util,json,os,sys; "
        "value=json.loads(sys.argv[1]); spec=importlib.util.spec_from_file_location('_ordinary_claim_probe',value['script']); "
        "probe=importlib.util.module_from_spec(spec); spec.loader.exec_module(probe); "
        "raw=value['request'].encode('ascii'); request=probe.decode(raw); "
        "window=probe.Window(request['window']['start_ns'],request['window']['deadline_ns']); "
        "claim=probe.worker_claim(request,raw,window); "
        "print(json.dumps(dict(claim=claim,runtime=dict(executable=sys.executable,"
        "base_executable=sys._base_executable,prefix=sys.prefix))))"
    )
    command, environment = ordinary_command(code)
    command.append(json.dumps(dict(script=str(SCRIPT.resolve(strict=True)),
                                   request=raw_request.decode("ascii"))))
    record = owner("finite", command, cwd=root, environment=environment, timeout=30)
    observed = probe.decode(Path(record["stdout"]["path"]).read_bytes())
    claim, runtime = observed["claim"], observed["runtime"]
    probe.require_direct_claim(claim, request, raw_request, record, runtime)
    assert claim["pid"] == record["owned_pid"] and claim["native_model_calls_started"] is False
    cases = []
    for key, value in (("pid", record["owned_pid"] + 1), ("pid", True),
                       ("observed_ns", record["exit_observed_ns"] + 1),
                       ("executable", str(root / "foreign.exe")),
                       ("native_model_calls_started", True)):
        changed = deepcopy(claim)
        changed[key] = value
        cases.append(changed)
    changed = deepcopy(claim)
    changed["window"]["deadline_ns"] += 1
    cases.append(changed)
    changed = deepcopy(claim)
    changed["request"]["sha256"] = "0" * 64
    cases.append(changed)
    changed = deepcopy(claim)
    changed["clock"]["implementation"] = "different clock"
    cases.append(changed)
    for changed in cases:
        with pytest.raises(ValueError):
            probe.require_direct_claim(changed, request, raw_request, record, runtime)


def test_actual_held_source_inputs_include_empty_file_and_preserve_first_body_error_through_close(tmp_path):
    from carr_library.audio.jobs import verified_reader
    root = tmp_path.resolve(strict=True)
    rows = []
    for name, raw in (("empty.py", b""), ("source.py", b"VALUE = 9\n")):
        path = root / name
        path.write_bytes(raw)
        rows.append(dict(path=str(path), **probe.identity(raw)))
    opened, closed = [], []
    @contextmanager
    def reader(path):
        with verified_reader(path) as stream:
            opened.append((path.name, stream))
            yield stream
        closed.append(path.name)
        if path.name == "empty.py":
            raise OSError("finite secondary original reader close")
    with pytest.raises(RuntimeError, match="finite first worker operation") as caught:
        with probe.held_inputs(rows, reader, lambda: False) as held:
            assert held["files"] == 2 and held["bytes"] == len(b"VALUE = 9\n")
            assert all(not stream.closed for _, stream in opened)
            raise RuntimeError("finite first worker operation")
    assert closed == ["source.py", "empty.py"]
    assert all(stream.closed for _, stream in opened)
    assert any("finite secondary original reader close" in note for note in caught.value.__notes__)
    for row in rows:
        Path(row["path"]).write_bytes(b"actual readers are now closed")

    # Hold the complete final product boundary using real ordinary files and
    # the unchanged verified_reader, including simultaneous live descriptors.
    complete_root = root / "complete-inputs"
    complete_root.mkdir()
    complete_rows = []
    for index in range(604):
        path = complete_root / ("input-" + str(index) + ".bin")
        raw = b"" if index % 2 == 0 else b"held\n"
        path.write_bytes(raw)
        complete_rows.append(dict(path=str(path), **probe.identity(raw)))
    complete_opened, complete_closed = [], []

    @contextmanager
    def complete_reader(path):
        with verified_reader(path) as stream:
            complete_opened.append((str(path), stream))
            yield stream
        complete_closed.append(str(path))

    with probe.held_inputs(complete_rows, complete_reader, lambda: False) as held:
        assert held["files"] == 604
        assert held["bytes"] == 302 * len(b"held\n")
        assert len(complete_opened) == 604 and complete_closed == []
        assert all(not stream.closed for _, stream in complete_opened)
    assert complete_closed == [row["path"] for row in reversed(complete_rows)]
    assert all(stream.closed for _, stream in complete_opened)

    # One additional unique row is refused before any check or reader starts.
    extra = dict(path=str(complete_root / "extra.bin"), **probe.identity(b""))
    unexpected = []

    def forbidden_reader(path):
        unexpected.append(("reader", str(path)))
        raise AssertionError("The over-limit inventory must not open a file.")

    def forbidden_check():
        unexpected.append(("check", None))
        raise AssertionError("The over-limit inventory must stop before work.")

    with pytest.raises(ValueError, match="held-input inventory"):
        with probe.held_inputs(complete_rows + [extra], forbidden_reader, forbidden_check):
            raise AssertionError("The 605-row inventory was accepted.")
    assert unexpected == [] and not Path(extra["path"]).exists()


def test_inherited_worker_request_refuses_changed_source_paths_or_clock_before_any_admission(tmp_path):
    root = tmp_path.resolve(strict=True)
    work, evidence_dir = root / "work", root / "evidence"
    work.mkdir()
    (work / "program").mkdir()
    evidence_dir.mkdir()
    donor = Path(os.environ["HY3_PHYSICAL_DONOR"]).resolve(strict=True)
    source = root / "unbound-source-original.json"
    source.write_bytes(b'{"fixture":"not an accepted native source proof"}\n')
    now = probe.monotonic_ns()
    request = dict(schema=probe.WORKER_SCHEMA, scope=probe.SCOPE,
        product_commit=probe.PRODUCT_COMMIT, product_tree=probe.PRODUCT_TREE, source_tree=probe.SOURCE_TREE,
        control_files=dict(qualifier=probe.task_file(SCRIPT.resolve(strict=True)),
            carrier=probe.task_file(SCRIPT.parent / probe.CARRIER_NAME),
            inputs=probe.task_file(SCRIPT.parent / probe.INPUT_NAME),
            physical_donor=probe.task_file(donor), source_admission=probe.task_file(source)),
        program=str(work / "program"), work=str(work), library=str(work / "hy3-library"),
        model=str(work / "hy3-model"), evidence=str(evidence_dir), authority={},
        window=dict(start_ns=now, deadline_ns=now + probe.TOTAL_SECONDS * 10**9),
        clock=probe.clock_domain())
    path = root / "request.json"
    path.write_bytes(probe.packed(request))
    admitted, original, window = probe.request_file(path)
    assert admitted == request and original == path.read_bytes()
    assert not (work / "hy3-library").exists() and not (work / "hy3-model").exists()
    # This checks only a raw request; UNBOUND source proof and empty installed
    # authority deliberately cannot pass the installed worker's next boundary.
    cases = []
    changed = deepcopy(request)
    changed["window"]["deadline_ns"] += 1
    cases.append(changed)
    changed = deepcopy(request)
    changed["control_files"]["qualifier"]["sha256"] = "0" * 64
    cases.append(changed)
    changed = deepcopy(request)
    changed["control_files"]["carrier"]["path"] = str(root / probe.CARRIER_NAME)
    cases.append(changed)
    changed = deepcopy(request)
    changed["clock"]["implementation"] = "foreign clock domain"
    cases.append(changed)
    changed = deepcopy(request)
    changed["library"] = str(work / "different-library")
    cases.append(changed)
    for changed in cases:
        path.write_bytes(probe.packed(changed))
        with pytest.raises(ValueError):
            probe.request_file(path)
    assert list(evidence_dir.iterdir()) == [] and not (work / "hy3-library").exists()


def test_failed_job_retention_uses_actual_submitted_ids_and_never_promotes_or_replays(tmp_path, monkeypatch):
    scene = Scene(tmp_path, monkeypatch)
    observed = []
    actual = scene.service.resume
    def failure(*args, **kwargs):
        actual(*args, **kwargs)
        raise RuntimeError("finite failure after actual paused original")
    monkeypatch.setattr(scene.service, "resume", failure)
    with pytest.raises(RuntimeError, match="finite failure after actual paused original"):
        probe.run_job(scene.service, scene.profile, probe.ENGLISH, "en", "uk",
            inventory=scene.inventory, label="en-uk", window=scene.window,
            stop_after_first=True, owned_jobs=observed)
    assert len(observed) == 1 and observed[0]["label"] == "en-uk"
    before_calls = list(scene.base.transport.calls)
    probe.retain_failed_jobs(dict(service=scene.service, jobs=observed), scene.inventory)
    original = scene.service.jobs.path(observed[0]["id"]).read_bytes()
    selected = scene.inventory_path / "diagnostic/en-uk.job.json"
    assert selected.read_bytes() == original
    assert probe.decode(original)["status"] == "paused"
    assert scene.base.transport.calls == before_calls
    assert scene.inventory.rows["diagnostic/en-uk.job.json"]["origin"] == "EXACT_FAILED_ATTEMPT_ORIGINAL_NOT_NATIVE_ACCEPTANCE"
    changed = deepcopy(probe.decode(original))
    record = changed["runtime_attempts"][0]["originals"]
    append_opaque_stdout(record, b"\xff\x00finite-opaque-original")
    state.validate_translation_job(changed)
    with pytest.raises((ValueError, UnicodeError)):
        probe.safe_job_envelope(canonical(changed).encode("utf-8"))
    assert set(probe.diagnostic_originals()) == {"diagnostic/en-uk.job.json", "diagnostic/uk-en.job.json"}
    assert set(probe.worker_originals()).isdisjoint(probe.diagnostic_originals())

    # An already observed total deadline remains first when subsequent bounded
    # original retention fails. Use the actual first two fixed carrier leaves.
    for fault in ("read", "write"):
        case = tmp_path / ("selected-original-" + fault)
        case.mkdir()
        carrier_dir, worker_dir, public_dir, owner_dir = (
            case / name for name in ("carrier", "worker", "public", "owners"))
        for path in (carrier_dir, worker_dir, public_dir, owner_dir):
            path.mkdir()
        raw = b'{"finite":"actual selected original"}\n'
        for name in probe.CARRIER_TEXT[:2]:
            (carrier_dir / name).write_bytes(raw)
        target = carrier_dir / probe.CARRIER_TEXT[1]
        public = probe.TextInventory(public_dir.resolve(strict=True))
        clock_calls, reached = [], []
        def clock():
            clock_calls.append(True)
            return 0 if len(clock_calls) <= 2 else 100
        window = probe.Window(0, 100, clock=clock)
        owner = type("FiniteOwner", (), {"directory": owner_dir, "records": {}})()
        original_read, original_open = probe.read_original, Path.open
        def read_failure(path, maximum):
            if Path(path) == target:
                reached.append("read")
                raise OSError("finite secondary selected original read")
            return original_read(path, maximum)
        class FailedWriter:
            def __init__(self, actual):
                self.actual = actual
            def __getattr__(self, name):
                return getattr(self.actual, name)
            def write(self, value):
                reached.append("write")
                raise OSError("finite secondary selected original write")
        def selected_open(path, *args, **kwargs):
            stream = original_open(path, *args, **kwargs)
            if (path == public_dir / probe.carrier_public_name(probe.CARRIER_TEXT[1])
                    and args == ("xb",)):
                return FailedWriter(stream)
            return stream
        with monkeypatch.context() as scoped:
            if fault == "read":
                scoped.setattr(probe, "read_original", read_failure)
            else:
                scoped.setattr(Path, "open", selected_open)
            with pytest.raises(TimeoutError, match="total window expired") as caught:
                probe.retain_selected_texts(public, carrier_dir, worker_dir, owner,
                                           success=True, window=window)
        assert reached == [fault] and len(clock_calls) == 3
        assert any("finite secondary selected original " + fault in note
                   for note in caught.value.__notes__)
        assert caught.value._original_presence == [dict(producer="carrier",
            path=probe.CARRIER_TEXT[0], status="PRESENT", **probe.identity(raw))]
        assert set(public.rows) == {probe.carrier_public_name(probe.CARRIER_TEXT[0])}
        assert (public_dir / probe.carrier_public_name(probe.CARRIER_TEXT[0])).read_bytes() == raw
        assert not (public_dir / "original-presence.json").exists()
    # The fixed upload flag remains append-only, but its later writer close
    # cannot replace an actual write/flush failure already observed.
    for fault in ("write", "flush"):
        output = tmp_path / ("github-output-" + fault + ".txt")
        output.write_text("preexisting=true\n", encoding="utf-8")
        actual_open = Path.open
        closed, writers = [], []
        class FlagWriter:
            def __init__(self, actual):
                self.actual = actual
                writers.append(actual)
            def write(self, text):
                if fault == "write":
                    raise OSError("finite first artifact flag write")
                return self.actual.write(text)
            def flush(self):
                if fault == "flush":
                    raise OSError("finite first artifact flag flush")
                return self.actual.flush()
            def fileno(self):
                return self.actual.fileno()
            def close(self):
                self.actual.close()
                closed.append(True)
                raise RuntimeError("finite secondary artifact flag close")
        def flag_open(path, *args, **kwargs):
            opened = actual_open(path, *args, **kwargs)
            if path == output and args == ("a",):
                return FlagWriter(opened)
            return opened
        with monkeypatch.context() as scoped:
            scoped.setenv("GITHUB_OUTPUT", str(output))
            scoped.setattr(Path, "open", flag_open)
            with pytest.raises(OSError, match="finite first artifact flag " + fault) as caught:
                probe.github_output("text_artifact", "true")
        assert closed == [True] and len(writers) == 1 and writers[0].closed
        assert any("finite secondary artifact flag close" in note for note in caught.value.__notes__)
        expected = "preexisting=true\n" + ("text_artifact=true\n" if fault == "flush" else "")
        assert output.read_text(encoding="utf-8") == expected


def test_real_family_and_outer_sources_stay_owned_through_escaped_cleanup_interrupt(tmp_path, monkeypatch):
    from carr_library.audio import capture_process
    from carr_library.audio.jobs import verified_reader
    actual_start, actual_stop = capture_process.start_owned_process, capture_process.stop_owned_process
    cases = (("pre-keyboard", KeyboardInterrupt), ("pre-system-exit", SystemExit),
             ("delayed-keyboard", KeyboardInterrupt), ("pre-late", KeyboardInterrupt))
    for label, error_type in cases:
        directory = tmp_path / label
        directory.mkdir()
        source = directory / "held-source.py"
        source.write_bytes(b"FINITE_OWNED_SOURCE = True\n")
        raw = source.read_bytes()
        tick = [1_000_000_000]
        owner = ordinary_owner(directory, clock=lambda: tick[0])
        holders, spools, stops, processes = [], [], [], []
        @contextmanager
        def actual_reader(path):
            with verified_reader(path) as stream:
                holders.append(stream)
                yield stream
        first_error = error_type("finite escaped exact cleanup " + label)
        def start(*args, **kwargs):
            spools.extend((kwargs["stdout"], kwargs["stderr"]))
            result = actual_start(*args, **kwargs)
            processes.append(result)
            return result
        def stop(process):
            assert process is processes[0]
            assert all(not stream.closed for stream in holders + spools)
            stops.append(process.pid)
            assert owner.records["finite"]["owned_family_settled"] is False
            if label.startswith("pre-") and len(stops) == 1:
                assert getattr(process, "_carr_family_quiescent", False) is not True
                raise first_error
            assert actual_stop(process) is True
            assert process._carr_family_quiescent is True
            if label == "pre-late":
                tick[0] = owner.records["finite"]["deadline_ns"]
            if label == "delayed-keyboard":
                raise first_error
            return True
        with monkeypatch.context() as patch:
            patch.setattr(capture_process, "start_owned_process", start)
            patch.setattr(capture_process, "stop_owned_process", stop)
            with probe.held_inputs([dict(path=str(source.resolve(strict=True)), **probe.identity(raw))],
                                   actual_reader, lambda: False):
                command, environment = ordinary_command(
                    "print('finite cleanup stdout',flush=True); "
                    "import sys; print('finite cleanup stderr',file=sys.stderr,flush=True)")
                with pytest.raises(error_type) as caught:
                    owner("finite", command, cwd=directory.resolve(strict=True),
                          environment=environment, timeout=30)
                assert caught.value is first_error
                assert holders and all(not stream.closed for stream in holders)
                assert spools and all(stream.closed for stream in spools)
                assert processes[0]._carr_family_quiescent is True
        assert all(stream.closed for stream in holders)
        assert len(stops) == (1 if label == "delayed-keyboard" else 2)
        assert len(set(stops)) == 1 and len(processes) == 1
        record = first_error._owned_command_record
        assert record["returncode"] == 0 and record["owned_family_settled"] is True
        assert record["status"] == "FAIL" and record["error"].startswith(error_type.__name__ + ":")
        assert record["stdout"]["complete"] is True and record["stderr"]["complete"] is True
        assert b"finite cleanup stdout" in Path(record["stdout"]["path"]).read_bytes()
        assert b"finite cleanup stderr" in Path(record["stderr"]["path"]).read_bytes()
        if label == "pre-late":
            assert record["family_settled_ns"] == record["deadline_ns"]
            assert record["completed_ns"] is None
            assert any("original deadline" in note for note in first_error.__notes__)
        else:
            assert record["family_settled_ns"] < record["deadline_ns"]
        source.write_bytes(b"actual source reader released only after positive family settlement")
