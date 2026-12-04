"""Actual owned harmless children and local setup boundaries; no model claim."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from carr_library import local_hymt_runtime as runtime
from carr_library.providers import ProfileStore, ProviderProfile

PIN = "a" * 64


def test_an_unknown_selected_inventory_cannot_execute_a_helper(tmp_path, monkeypatch):
    root = tmp_path / "external"
    root.mkdir()
    (root / "companion-manifest.json").write_text('{"unqualified":true}')
    calls = []
    monkeypatch.setattr(runtime, "_tools", lambda: calls.append("executed"))
    with pytest.raises(runtime.LocalHymtUnavailable, match="qualified"):
        runtime.choose_companion(root)
    assert calls == []


def test_remembered_locator_cannot_add_an_execution_authority(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "selected_companion",
        lambda kind, *, settings: {"root": str(tmp_path), "manifest_sha256": PIN})
    with pytest.raises(runtime.LocalHymtUnavailable, match="qualified"):
        runtime.HymtOwner.selected()


def test_local_profile_reuses_exact_settings_without_overwriting_an_existing_account(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "QUALIFIED_MANIFESTS", frozenset((PIN,)))
    store = ProfileStore(tmp_path / "api-connections.json")
    original = ProviderProfile("planner-" + PIN[:20], "User account", "openai-compatible",
                               "https://example.invalid/v1", "other-model", ("llm",))
    store.save(original)
    ready = {"status": "READY", "origin": runtime.ORIGIN, "model_id": runtime.MODEL,
             "manifest_sha256": PIN}
    profile = runtime.ensure_translation_profile(store, ready)
    assert runtime.ensure_translation_profile(store, ready) == profile
    assert profile.id != original.id
    assert profile.local and profile.credential_ref is None
    assert profile.provider == "hymt3-local-translation"
    assert profile.capabilities == ("translation",)
    assert store.profiles() == (original, profile)


@pytest.mark.parametrize("change", [{"status": "STARTING"}, {"origin": "http://127.0.0.1:6000/v1"},
                                    {"model_id": "different-model"}])
def test_profile_is_not_created_from_unready_or_different_owner(tmp_path, monkeypatch, change):
    monkeypatch.setattr(runtime, "QUALIFIED_MANIFESTS", frozenset((PIN,)))
    store = ProfileStore(tmp_path / "api-connections.json")
    with pytest.raises(ValueError, match="not ready"):
        runtime.ensure_translation_profile(store, {"status": "READY", "origin": runtime.ORIGIN,
            "model_id": runtime.MODEL, "manifest_sha256": PIN, **change})
    assert not store.path.exists()


@pytest.fixture
def owner_fixture(tmp_path, monkeypatch):
    from carr_library import local_companion_host
    monkeypatch.setattr(runtime, "QUALIFIED_MANIFESTS", frozenset((PIN,)))
    root = tmp_path / "package"
    root.mkdir()
    controller = root / "synthetic_controller.py"
    controller.write_text(
        "import argparse,json,os,pathlib,sys\n"
        "p=argparse.ArgumentParser();p.add_argument('action');p.add_argument('--state');"
        "p.add_argument('--manifest-sha256');a=p.parse_args();s=pathlib.Path(a.state);s.mkdir()\n"
        "def write(name,row):\n"
        " with (s/name).open('x',encoding='utf-8') as f:json.dump(row,f)\n"
        "write('ready.json',{'status':'READY','pid':os.getpid(),"
        "'manifest_sha256':a.manifest_sha256,'origin':'http://127.0.0.1:18090',"
        "'model_id':'hy-mt3-7b-q4_k_m'})\n"
        "print('Синтетичний процес Ω',flush=True);sys.stdin.readline()\n"
        "write('stopped.json',{'status':'STOPPED','pid':os.getpid(),'family_quiescent':True})\n",
        encoding="utf-8")
    events, launched = [], []
    value = SimpleNamespace(root=root, controller=controller, events=events, launched=launched,
                            corrupt=False, exit_failure=False, owner=None)
    @contextmanager
    def host(kind, selected, *, expected_manifest_sha256, cancelled):
        assert kind == "translation-hymt" and selected == root and expected_manifest_sha256 == PIN
        events.append("host-enter")
        try:
            yield {"python": Path(sys.executable).resolve(), "controller": controller}
        finally:
            events.append(("host-exit", value.owner.process is not None,
                           None if value.owner.process is None else value.owner.process.poll()))
            if value.exit_failure:
                raise RuntimeError("synthetic retained reader changed")
    monkeypatch.setattr(local_companion_host, "admitted_companion_host", host)
    def owners(port):
        assert port == 18090
        if value.owner is None or value.owner.process is None or value.owner.process.poll() is not None:
            return set()
        return {("127.0.0.1", value.owner.process.pid + int(value.corrupt))}
    @contextmanager
    def tools():
        events.append("tools-enter")
        try:
            yield {"modules": {"hymt_companion.py": {
                       "verify": lambda root, **kwargs: {"manifest_sha256": PIN}},
                   "windows_companion_process.py": {
                       "refuse_occupied_port": lambda port: None, "listener_owners": owners}}}
        finally:
            events.append("tools-exit")
    monkeypatch.setattr(runtime, "_tools", tools)
    original = runtime.start_owned_process
    def start(*args, **kwargs):
        child = original(*args, **kwargs)
        launched.append(child)
        return child
    monkeypatch.setattr(runtime, "start_owned_process", start)
    value.owner = runtime.HymtOwner(root, PIN, state_parent=tmp_path / "sessions")
    return value


def test_actual_ready_controller_stops_by_stdin_and_retains_unicode_diagnostics(owner_fixture):
    value, owner = owner_fixture, owner_fixture.owner
    try:
        row = owner.start()
        assert row["pid"] == value.launched[0].pid and owner.running()
        assert value.events[-2:] == [("host-exit", True, None), "tools-exit"]
        process = value.launched[0]
        assert process.args[1:6] == ["-I", "-B", "-X", "utf8", str(value.controller)]
        owner.stop()
        assert owner.process is None and process.poll() == 0
        assert getattr(process, "_carr_family_quiescent", False)
        assert all(not thread.is_alive() for thread in owner.readers)
        assert json.loads((owner.state / "stopped.json").read_text()) == {
            "status": "STOPPED", "pid": process.pid, "family_quiescent": True}
        log = owner.state.parent / (owner.state.name + "-controller") / "stdout.log"
        assert "Синтетичний процес Ω" in log.read_text(encoding="utf-8")
    finally:
        owner.stop(force=True)


def test_cancel_after_spawn_stops_the_real_family_before_releasing_host(owner_fixture):
    value, owner = owner_fixture, owner_fixture.owner
    with pytest.raises(InterruptedError):
        owner.start(cancelled=lambda: owner.process is not None)
    assert len(value.launched) == 1 and value.launched[0].poll() is not None
    assert getattr(value.launched[0], "_carr_family_quiescent", False)
    assert owner.process is None and ("host-exit", False, None) in value.events
    assert all(not thread.is_alive() for thread in owner.readers)


def test_wrong_native_listener_identity_stops_only_the_new_child(owner_fixture):
    value, owner = owner_fixture, owner_fixture.owner
    value.corrupt = True
    with pytest.raises(RuntimeError, match="identity"):
        owner.start()
    assert owner.process is None and value.launched[0].poll() is not None
    assert getattr(value.launched[0], "_carr_family_quiescent", False)


def test_context_exit_rejection_does_not_leave_the_ready_owner_running(owner_fixture):
    value, owner = owner_fixture, owner_fixture.owner
    value.exit_failure = True
    with pytest.raises(RuntimeError, match="retained reader"):
        owner.start()
    assert owner.process is None and value.launched[0].poll() is not None
    assert getattr(value.launched[0], "_carr_family_quiescent", False)


def test_deadline_is_checked_after_final_readiness_read(owner_fixture, monkeypatch):
    import time as real_time
    owner, clock = owner_fixture.owner, [0.0]
    monkeypatch.setattr(runtime, "time", SimpleNamespace(monotonic=lambda: clock[0], sleep=real_time.sleep))
    original = runtime._record
    def read(*args, **kwargs):
        result = original(*args, **kwargs)
        clock[0] = runtime.STARTUP_SECONDS
        return result
    monkeypatch.setattr(runtime, "_record", read)
    with pytest.raises(TimeoutError, match="startup boundary"):
        owner.start()
    assert owner.process is None
    assert getattr(owner_fixture.launched[0], "_carr_family_quiescent", False)


def test_foreign_owned_child_is_not_stopped(owner_fixture):
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    import subprocess
    foreign = start_owned_process([sys.executable, "-I", "-B", "-c", "import sys;sys.stdin.readline()"],
                                  stdin_pipe=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    owner = owner_fixture.owner
    try:
        owner.start()
        owner.stop()
        assert foreign.poll() is None
    finally:
        owner.stop(force=True)
        stop_owned_process(foreign)


@pytest.mark.parametrize("consents", [{}, {"accept_downloads": True},
                                    {"accept_model_license": True, "trust_reviewed_runtime": True}])
def test_first_party_acquisition_requires_all_explicit_consents(tmp_path, monkeypatch, consents):
    calls = []
    monkeypatch.setattr(runtime, "_tools", lambda: calls.append("tools"))
    with pytest.raises(ValueError, match="explicitly"):
        runtime.prepare_companion(tmp_path / "new", **consents)
    assert not calls and not (tmp_path / "new").exists()


def test_unqualified_profile_cannot_download_or_write_a_new_package(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(runtime, "_tools", lambda: calls.append("tools"))
    with pytest.raises(runtime.LocalHymtUnavailable, match="qualification"):
        runtime.prepare_companion(tmp_path / "new", accept_downloads=True,
                                  accept_model_license=True, trust_reviewed_runtime=True)
    assert not calls and not (tmp_path / "new").exists()


@pytest.fixture
def preparation(tmp_path, monkeypatch):
    """Model/build seams are synthetic; publication and cancellation use real paths."""
    from carr_library import local_companion_host
    raw_manifest = b'{"fixture":"complete owned synthetic package"}'
    checksum = sha256(raw_manifest).hexdigest()
    monkeypatch.setattr(runtime, "QUALIFIED_MANIFESTS", frozenset((checksum,)))
    setup = tmp_path / "installed" / "builder"
    setup.mkdir(parents=True)
    source = {
        "python_archive_sha256": "1" * 64,
        "runtime": {"url": "https://example.invalid/server", "sha256": "2" * 64, "bytes": 3},
        "native_package": {"url": "https://example.invalid/native", "sha256": "3" * 64, "bytes": 3},
        "model": {"repository": "Example/Model", "revision": "4" * 40,
                  "files": {"part.gguf": {"bytes": 3, "sha256": "5" * 64}}},
    }
    events, acquired = [], []
    value = SimpleNamespace(parent=tmp_path, pin=checksum, events=events, acquired=acquired,
                            cancel=False, wrong=None, replace_parent=False)
    def verify(root, *, expected_sha256, cancelled):
        runtime._cancel(cancelled)
        assert expected_sha256 == checksum
        assert sha256((root / "companion-manifest.json").read_bytes()).hexdigest() == checksum
        assert (root / "payload.bin").read_bytes() == b"verified payload"
        events.append("verify")
        return {"manifest_sha256": checksum, "files": 1}
    @contextmanager
    def tools():
        yield {"directory": setup, "installation_root": setup.parent, "modules": {
            "hymt_companion.py": {"verify": verify}}, "raw": {
            "packaging/hymt-owner-inputs.json": json.dumps(source).encode(),
            "packaging/windows-python.json": json.dumps({"download": {
                "url": "https://example.invalid/python", "sha256": "1" * 64}}).encode()}}
    monkeypatch.setattr(runtime, "_tools", tools)
    monkeypatch.setattr(runtime.shutil, "disk_usage", lambda path: SimpleNamespace(free=20 * 1024**3))
    def acquire(pin, path, **kwargs):
        assert set(pin) <= {"url", "sha256", "maximum_bytes", "bytes"}
        path.write_bytes(b"fixture")
        acquired.append((pin, path.name))
        return {"path": path, "sha256": pin["sha256"], "bytes": 7, "source": "download"}
    monkeypatch.setattr(runtime, "acquire_pinned", acquire)
    def wheels(python, pins, target, **kwargs):
        assert python == sys.executable
        target.mkdir()
        events.append("tools")
        return {"target": target}
    monkeypatch.setattr(runtime, "install_setup_wheels", wheels)
    def run(command, **kwargs):
        assert command[:6] == [sys.executable, "-I", "-B", "-X", "utf8", "-c"]
        assert "import carr_library" in command[6]
        assert command[-2:] == ["--accept-model-license", "--trust-reviewed-runtime"]
        assert kwargs["watch"] == (kwargs["cwd"],)
        assert kwargs["max_output_bytes"] == runtime.MAX_WORK_BYTES
        prepared = Path(command[command.index("--output") + 1])
        prepared.mkdir()
        (prepared / "companion-manifest.json").write_bytes(raw_manifest if value.wrong is None else value.wrong)
        (prepared / "payload.bin").write_bytes(b"verified payload")
        events.append("build")
        value.prepared = prepared
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(runtime, "run_setup", run)
    @contextmanager
    def host(kind, root, *, expected_manifest_sha256, cancelled):
        assert kind == "translation-hymt" and expected_manifest_sha256 == checksum
        events.append("host-enter")
        yield {}
        events.append("host-exit")
        if value.cancel:
            value.cancelled = True
    monkeypatch.setattr(local_companion_host, "admitted_companion_host", host)
    def choose(root, *, cancelled):
        runtime._cancel(cancelled)
        assert (root / "payload.bin").read_bytes() == b"verified payload"
        events.append("choose")
        return {"root": str(root), "manifest_sha256": checksum}
    monkeypatch.setattr(runtime, "choose_companion", choose)
    value.cancelled = False
    value.destination = tmp_path / "new-hymt"
    value.invoke = lambda: runtime.prepare_companion(value.destination,
        accept_downloads=True, accept_model_license=True, trust_reviewed_runtime=True,
        cancelled=lambda: value.cancelled)
    return value


def test_first_party_setup_uses_original_pins_before_real_no_replace_publication(preparation):
    value = preparation
    result = value.invoke()
    assert result["root"] == str(value.destination) and result["manifest_sha256"] == value.pin
    assert result["status"] == "VERIFIED" and result["outcome"] == "PREPARED"
    assert result["runtime_started"] is False
    assert value.events == ["tools", "build", "host-enter", "verify", "host-exit", "choose"]
    assert len(value.acquired) == len(runtime.SETUP_WHEELS) + 4
    assert (value.destination / "payload.bin").read_bytes() == b"verified payload"
    assert not list(value.parent.glob("resonance-hymt-setup-*"))


@pytest.mark.parametrize("manifest,error,message", [
    (b'{"fixture":"complete but unqualified synthetic package"}',
     runtime.LocalHymtUnavailable, "qualified"),
    (b"changed", json.JSONDecodeError, "Expecting value"),
])
def test_unknown_built_manifest_never_publishes_or_becomes_selected(preparation, manifest, error, message):
    value = preparation
    value.wrong = manifest
    with pytest.raises(error, match=message):
        value.invoke()
    assert "choose" not in value.events and not value.destination.exists()
    assert not list(value.parent.glob("resonance-hymt-setup-*"))


def test_cancellation_after_verification_never_publishes_or_selects(preparation):
    value = preparation
    value.cancel = True
    with pytest.raises(InterruptedError):
        value.invoke()
    assert "verify" in value.events and "host-exit" in value.events
    assert "choose" not in value.events and not value.destination.exists()


def test_existing_destination_is_preserved_before_any_acquisition(preparation):
    value = preparation
    value.destination.mkdir()
    (value.destination / "keep").write_text("original")
    with pytest.raises(FileExistsError):
        value.invoke()
    assert not value.acquired and (value.destination / "keep").read_text() == "original"


# Existing synthetic installed-layout fixture; no inert interpreter is executed.
from tests.test_local_companion_host import installation


@pytest.fixture
def installed_tools(installation):
    source = Path(__file__).resolve().parents[1]
    for name in runtime.SETUP_FILES:
        relative = name.removeprefix("retained-product/")
        path = installation.root / runtime.DIRECTORY / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = (source / relative).read_bytes()
        path.write_bytes(raw)
        installation.manifest["files"][runtime.DIRECTORY + "/" + name] = sha256(raw).hexdigest()
    (installation.root / "bundle-manifest.json").write_text(json.dumps(installation.manifest), encoding="utf-8")
    return installation


def test_complete_shipped_owner_source_is_loaded_without_starting_it(installed_tools):
    with runtime._tools() as tools:
        assert tools["modules"]["hymt_companion.py"]["PRODUCT_SHA"] == "8090f6d3b5edfff9bbc0870c8898456e9a6fe815"
        api = tools["modules"]["hymt_companion.py"]
        assert callable(api["verify"])
        assert api["MANIFEST_SCHEMA"] == "resonance-hymt3-companion/1"
        assert api["LAUNCH_PROFILE"] == "hymt3-b6100-relative-model-path/1"
        assert api["PORT"] == 18090 and api["STARTUP_SECONDS"] == 90
        assert len(tools["raw"]) == 38
        assert sha256(tools["raw"]["packaging/hymt-notices/Hy-MT3-LICENSE.txt"]).hexdigest() == api["MODEL_LICENSE_SHA256"]
        assert (tools["directory"] / "src/carr_library/file_publication.py").is_file()


@pytest.mark.parametrize("name", ["scripts/hymt_companion.py", "scripts/windows_companion_process.py",
                                 "packaging/build_hymt_companion.py", "packaging/hymt-owner-inputs.json"])
def test_rehashed_shipped_owner_or_builder_source_cannot_be_executed(installed_tools, name):
    path = installed_tools.root / runtime.DIRECTORY / name
    raw = path.read_bytes() + b"\n# changed source\n"
    path.write_bytes(raw)
    installed_tools.manifest["files"][runtime.DIRECTORY + "/" + name] = sha256(raw).hexdigest()
    (installed_tools.root / "bundle-manifest.json").write_text(json.dumps(installed_tools.manifest))
    with pytest.raises(runtime.LocalHymtUnavailable, match="reviewed"):
        with runtime._tools():
            pytest.fail("Changed independently pinned source was loaded.")


def test_actual_download_bytes_and_file_count_reach_existing_bound_progress(tmp_path, monkeypatch):
    from carr_library.progress import ProgressHub
    from tests.test_local_companion_install import transport, record
    raw = b"small exact original"
    transport(monkeypatch, raw)
    hub = ProgressHub()
    parent = hub.start("Preparing the local Hy-MT3 translator")
    with parent.bind(), runtime._PreparationProgress(1, None) as progress:
        progress.phase("Downloading original Hy-MT3 inputs")
        report = progress.acquire(record(raw), tmp_path / "input.bin", cancelled=lambda: False)
        progress.downloaded()
    assert report["bytes"] == len(raw)
    children = [row for row in hub.snapshot() if row.operation_id != parent.operation_id]
    by_unit = {row.unit: row for row in children}
    assert by_unit["files"].state == "complete" and by_unit["files"].completed == by_unit["files"].total == 1
    assert by_unit["bytes"].state == "complete"
    assert by_unit["bytes"].completed == by_unit["bytes"].total == len(raw)
    assert parent.event.total is None


def test_ambiguous_work_parent_is_retained_instead_of_deleted(tmp_path):
    parent = tmp_path / "chosen"
    parent.mkdir()
    moved = tmp_path / "moved"
    foreign = None
    with pytest.raises(RuntimeError, match="ambiguous"):
        with runtime._owned_work(parent) as work:
            (work / "owned").write_text("original")
            parent.rename(moved)
            parent.mkdir()
            foreign = parent / work.name
            foreign.mkdir()
            (foreign / "must-stay").write_text("unrelated")
    assert (foreign / "must-stay").read_text() == "unrelated"
    assert (moved / foreign.name / "owned").read_text() == "original"


def test_directory_replacement_after_verification_is_not_adopted_for_publication(preparation, monkeypatch):
    original = runtime.publish_noreplace
    def replace(stage, destination, **kwargs):
        retained = stage.with_name("retained-original")
        stage.rename(retained)
        stage.mkdir()
        (stage / "unexpected").write_text("replacement")
        return original(stage, destination, **kwargs)
    monkeypatch.setattr(runtime, "publish_noreplace", replace)
    with pytest.raises(ValueError, match="stage changed"):
        preparation.invoke()
    assert not preparation.destination.exists()
    assert "choose" not in preparation.events


@pytest.mark.parametrize("name", ["unlisted.py", ".no-manifest"])
def test_no_unlisted_setup_source_is_exempt_from_complete_inventory(installed_tools, name):
    path = installed_tools.root / runtime.DIRECTORY / name
    path.write_bytes(b"not part of the reviewed source closure")
    with pytest.raises(runtime.LocalHymtUnavailable, match="incomplete or contains extra"):
        with runtime._tools():
            pytest.fail("An unlisted setup source was admitted.")


@pytest.mark.parametrize("failure", ["replaced-parent", "missing-work", "delete-error"])
@pytest.mark.parametrize("operation", ["cancel", "build"])
def test_work_cleanup_cannot_replace_the_original_operation_error(tmp_path, monkeypatch, failure, operation):
    parent = tmp_path / "chosen"
    parent.mkdir()
    original = (InterruptedError("actual preparation cancellation") if operation == "cancel"
                else RuntimeError("actual builder failure"))
    retained = None
    with pytest.raises(type(original)) as caught:
        with runtime._owned_work(parent) as work:
            marker = work / "owned-input"
            marker.write_bytes(b"original owned input")
            if failure == "replaced-parent":
                moved = tmp_path / "moved"
                parent.rename(moved)
                parent.mkdir()
                foreign = parent / work.name
                foreign.mkdir()
                (foreign / "unrelated").write_bytes(b"retain foreign data")
                retained = moved / work.name / "owned-input"
            elif failure == "missing-work":
                runtime.shutil.rmtree(work)
            else:
                def refuse(path):
                    assert path == work
                    raise OSError("actual cleanup refusal")
                monkeypatch.setattr(runtime.shutil, "rmtree", refuse)
                retained = marker
            raise original
    assert caught.value is original
    assert any("cleanup also failed" in note for note in original.__notes__)
    if retained is not None:
        assert retained.read_bytes() == b"original owned input"
    if failure == "replaced-parent":
        assert (foreign / "unrelated").read_bytes() == b"retain foreign data"


@pytest.mark.parametrize("failure", ["hub", "setup-status"])
def test_progress_failure_does_not_hide_the_actual_verified_publication(preparation, monkeypatch, failure):
    from carr_library.progress import ProgressHub, finish_result
    value = preparation
    def unavailable(*args, **kwargs):
        raise RuntimeError("synthetic observer failure")
    if failure == "hub":
        monkeypatch.setattr(runtime, "report_progress", unavailable)
    original_run = runtime.run_setup
    def run(command, **kwargs):
        kwargs["on_status"]("setup_started")
        result = original_run(command, **kwargs)
        kwargs["on_status"]("setup_finished")
        return result
    monkeypatch.setattr(runtime, "run_setup", run)
    parent = ProgressHub().start("Preparing the local Hy-MT3 translator")
    with parent.bind():
        result = runtime.prepare_companion(value.destination, accept_downloads=True,
            accept_model_license=True, trust_reviewed_runtime=True,
            cancelled=lambda: value.cancelled,
            on_status=unavailable if failure == "setup-status" else lambda value: None)
    assert result["status"] == "VERIFIED" and result["outcome"] == "PREPARED"
    assert result["progress_observation"] == "UNAVAILABLE"
    assert (value.destination / "payload.bin").read_bytes() == b"verified payload"
    assert value.events[-1] == "choose" and value.events.count("choose") == 1
    assert finish_result(parent, result).state == "complete"


def test_failed_download_observer_does_not_discard_verified_actual_bytes(tmp_path, monkeypatch):
    from carr_library.progress import ProgressHub
    from tests.test_local_companion_install import transport, record
    raw = b"exact original despite presentation failure"
    transport(monkeypatch, raw)
    def unavailable(row):
        raise RuntimeError("native dispatch unavailable")
    parent = ProgressHub().start("Preparing the local Hy-MT3 translator")
    with parent.bind(), runtime._PreparationProgress(1, unavailable) as progress:
        report = progress.acquire(record(raw), tmp_path / "input.bin", cancelled=lambda: False)
        progress.downloaded()
    assert (tmp_path / "input.bin").read_bytes() == raw
    assert report["sha256"] == sha256(raw).hexdigest()
    assert progress.errors and len(progress.errors) <= 4
    assert progress.batch.event.state == "complete" and progress.batch.event.completed == 1
    assert parent.event.total is None


def test_progress_child_cleanup_failure_keeps_the_actual_cancellation(tmp_path, monkeypatch):
    from carr_library.progress import ProgressHub
    from tests.test_local_companion_install import record
    original = InterruptedError("actual input cancellation")
    def acquire(pin, path, **kwargs):
        raise original
    monkeypatch.setattr(runtime, "acquire_pinned", acquire)
    parent = ProgressHub().start("Preparing the local Hy-MT3 translator")
    with parent.bind():
        progress = runtime._PreparationProgress(1, None)
        child = progress.batch.child
        def create(*args, **kwargs):
            reporter = child(*args, **kwargs)
            def refuse(*args, **kwargs):
                raise RuntimeError("observer cleanup unavailable")
            monkeypatch.setattr(reporter, "cancel", refuse)
            return reporter
        monkeypatch.setattr(progress.batch, "child", create)
        with pytest.raises(InterruptedError) as caught:
            with progress:
                progress.acquire(record(b"unused"), tmp_path / "input.bin", cancelled=lambda: False)
    assert caught.value is original and progress.errors
    assert not (tmp_path / "input.bin").exists()


def test_translation_profile_is_separate_inert_and_reuses_exact_selected_model(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "QUALIFIED_MANIFESTS", frozenset((PIN,)))
    store = ProfileStore(tmp_path / "api-connections.json")
    ready = {"status": "READY", "origin": runtime.ORIGIN, "model_id": runtime.MODEL,
             "manifest_sha256": PIN}
    planner = store.save(ProviderProfile("old-planner", "Existing Qwen planner",
        "openai-compatible", "http://127.0.0.1:18089/v1",
        "qwen2.5-7b-instruct-q4_k_m", ("llm",), local=True))
    translation = store.save(ProviderProfile("old-translation", "Existing Qwen translation",
        "qwen-local-translation", "http://127.0.0.1:18089",
        "qwen2.5-7b-instruct-q4_k_m", ("translation",), local=True))
    before = tuple(item.fingerprint for item in store.profiles())
    profile = runtime.ensure_translation_profile(store, ready)
    assert profile.id not in (planner.id, translation.id)
    assert profile.provider == "hymt3-local-translation"
    assert profile.endpoint == "http://127.0.0.1:18090"
    assert profile.model == runtime.MODEL and profile.capabilities == ("translation",)
    assert profile.local and profile.credential_ref is None
    assert runtime.ensure_translation_profile(store, ready) == profile
    assert store.profiles() == (planner, translation, profile)
    assert tuple(item.fingerprint for item in store.profiles()[:2]) == before
    assert not (tmp_path / "api-operations.sqlite").exists()


@pytest.mark.parametrize("change", [
    {"status": "STARTING"}, {"origin": "http://127.0.0.1:18090/v1"},
    {"origin": "http://127.0.0.1:6000/v1"}, {"model_id": "different-model"},
    {"manifest_sha256": "b" * 64},
])
def test_translation_profile_cannot_relax_owner_readiness_or_manifest_authority(tmp_path, monkeypatch, change):
    monkeypatch.setattr(runtime, "QUALIFIED_MANIFESTS", frozenset((PIN,)))
    store = ProfileStore(tmp_path / "api-connections.json")
    with pytest.raises((ValueError, runtime.LocalHymtUnavailable)):
        runtime.ensure_translation_profile(store, {"status": "READY", "origin": runtime.ORIGIN,
            "model_id": runtime.MODEL, "manifest_sha256": PIN, **change})
    assert not store.path.exists()


def test_translation_profile_handoff_keeps_the_real_owned_child_running(owner_fixture, tmp_path):
    value, owner = owner_fixture, owner_fixture.owner
    store = ProfileStore(tmp_path / "api-connections.json")
    try:
        ready = owner.start()
        process = owner.process
        profile = owner.translation_profile(store)
        assert profile.provider == "hymt3-local-translation"
        assert profile.model == ready["model_id"] and profile.local
        assert owner.process is process and process.poll() is None
        assert owner.ready == ready and len(value.launched) == 1
        assert not (tmp_path / "api-operations.sqlite").exists()
        owner.stop()
        assert process.poll() == 0 and getattr(process, "_carr_family_quiescent", False)
    finally:
        owner.stop(force=True)


@pytest.mark.parametrize("change", ["unstarted", "foreign-listener", "stopped", "cancelled"])
def test_translation_handoff_refuses_changed_owner_without_stopping_other_work(owner_fixture, tmp_path, change):
    value, owner = owner_fixture, owner_fixture.owner
    store = ProfileStore(tmp_path / "api-connections.json")
    process = None
    try:
        if change != "unstarted":
            owner.start()
            process = owner.process
        if change == "foreign-listener":
            value.corrupt = True
        if change == "stopped":
            owner.stop()
        error = InterruptedError if change == "cancelled" else runtime.LocalHymtUnavailable
        with pytest.raises(error):
            owner.translation_profile(store, cancelled=lambda: change == "cancelled")
        assert not store.path.exists()
        if change in ("foreign-listener", "cancelled"):
            assert owner.process is process and process.poll() is None
    finally:
        value.corrupt = False
        owner.stop(force=True)


def test_cancel_after_profile_save_leaves_only_an_inert_connection_and_retains_owner(owner_fixture, tmp_path, monkeypatch):
    owner = owner_fixture.owner
    store = ProfileStore(tmp_path / "api-connections.json")
    cancelled = [False]
    save = store.save
    def saved(profile):
        result = save(profile)
        cancelled[0] = True
        return result
    monkeypatch.setattr(store, "save", saved)
    try:
        owner.start()
        process = owner.process
        with pytest.raises(InterruptedError):
            owner.translation_profile(store, cancelled=lambda: cancelled[0])
        profile, = store.profiles()
        assert profile.provider == "hymt3-local-translation"
        assert owner.process is process and process.poll() is None
        assert not (tmp_path / "api-operations.sqlite").exists()
    finally:
        owner.stop(force=True)


@pytest.mark.parametrize("field", ["accept_downloads", "accept_model_license", "trust_reviewed_runtime"])
@pytest.mark.parametrize("not_explicit", [1, "YES", None])
def test_truthy_or_missing_consent_never_starts_setup(tmp_path, monkeypatch, field, not_explicit):
    calls = []
    monkeypatch.setattr(runtime, "_tools", lambda: calls.append("tools"))
    options = dict(accept_downloads=True, accept_model_license=True, trust_reviewed_runtime=True)
    options[field] = not_explicit
    with pytest.raises(ValueError, match="explicitly"):
        runtime.prepare_companion(tmp_path / "new-hymt", **options)
    assert calls == [] and not (tmp_path / "new-hymt").exists()


def test_selected_hymt_locator_is_separate_from_existing_madlad_and_planner(tmp_path, monkeypatch):
    from carr_library import local_companion_settings as settings
    preferences = tmp_path / "preferences" / "preferences.json"
    preferences.parent.mkdir()
    monkeypatch.setattr(runtime, "preference_file", lambda: preferences)
    legacy = preferences.with_name("local-companions.json")
    current = preferences.with_name("local-hymt-companion.json")
    roots = {}
    for kind in ("madlad", "planner", "hymt"):
        roots[kind] = tmp_path / kind
        roots[kind].mkdir()
    settings.remember_companion("translation", roots["madlad"], "b" * 64, settings=legacy)
    settings.remember_companion("planner", roots["planner"], "c" * 64, settings=legacy)
    before = legacy.read_bytes()
    def forbidden():
        pytest.fail("Reading a selected locator must not load owner helpers.")
    monkeypatch.setattr(runtime, "_tools", forbidden)
    assert runtime.selection() is None
    with pytest.raises(runtime.LocalHymtUnavailable, match="Choose or prepare"):
        runtime.HymtOwner.selected()
    assert not current.exists()
    settings.remember_companion("translation", roots["hymt"], PIN, settings=current)
    assert runtime.selection() == {"root": str(roots["hymt"]), "manifest_sha256": PIN}
    with pytest.raises(runtime.LocalHymtUnavailable, match="qualified"):
        runtime.HymtOwner.selected()
    monkeypatch.setattr(runtime, "QUALIFIED_MANIFESTS", frozenset((PIN,)))
    owner = runtime.HymtOwner.selected()
    assert owner.root == roots["hymt"].absolute() and owner.checksum == PIN
    assert owner.process is None and owner.state is None and owner.ready is None
    assert legacy.read_bytes() == before
    assert settings.selected_companion("translation", settings=legacy)["manifest_sha256"] == "b" * 64
    assert settings.selected_companion("planner", settings=legacy)["manifest_sha256"] == "c" * 64


@pytest.mark.parametrize("cancel_after_verify", [False, True])
def test_choose_uses_translation_host_then_separate_locator_only_after_verification(
        tmp_path, monkeypatch, cancel_after_verify):
    from carr_library import local_companion_host, local_companion_settings as settings
    root = tmp_path / "hymt"
    root.mkdir()
    raw = b'{"fixture":"inert complete selection"}'
    (root / "companion-manifest.json").write_bytes(raw)
    pin = sha256(raw).hexdigest()
    monkeypatch.setattr(runtime, "QUALIFIED_MANIFESTS", frozenset((pin,)))
    preferences = tmp_path / "preferences" / "preferences.json"
    preferences.parent.mkdir()
    monkeypatch.setattr(runtime, "preference_file", lambda: preferences)
    legacy = preferences.with_name("local-companions.json")
    current = preferences.with_name("local-hymt-companion.json")
    old = tmp_path / "old-madlad"
    old.mkdir()
    settings.remember_companion("translation", old, "b" * 64, settings=legacy)
    before = legacy.read_bytes()
    events, cancelled = [], [False]
    def verify(selected, *, expected_sha256, cancelled):
        assert selected == root and expected_sha256 == pin and not cancelled()
        events.append("verify")
        state[0] = cancel_after_verify
        return {"manifest_sha256": pin}
    state = cancelled
    @contextmanager
    def tools():
        events.append("tools-enter")
        try:
            yield {"modules": {"hymt_companion.py": {"verify": verify}}}
        finally:
            events.append("tools-exit")
    @contextmanager
    def host(kind, selected, *, expected_manifest_sha256, cancelled):
        assert kind == "translation-hymt" and selected == root and expected_manifest_sha256 == pin
        assert not cancelled()
        events.append("host-enter")
        try:
            yield {}
        finally:
            events.append("host-exit")
    monkeypatch.setattr(runtime, "_tools", tools)
    monkeypatch.setattr(local_companion_host, "admitted_companion_host", host)
    if cancel_after_verify:
        with pytest.raises(InterruptedError):
            runtime.choose_companion(root, cancelled=lambda: state[0])
        assert not current.exists()
    else:
        result = runtime.choose_companion(root, cancelled=lambda: state[0])
        assert result == {"root": str(root), "manifest_sha256": pin,
                          "status": "VERIFIED", "outcome": "SELECTED"}
        assert settings.selected_companion("translation", settings=current) == {
            "root": str(root), "manifest_sha256": pin}
        owner = runtime.HymtOwner.selected()
        assert owner.checksum == pin and owner.process is None
    assert events == ["tools-enter", "host-enter", "verify", "host-exit", "tools-exit"]
    assert legacy.read_bytes() == before


def test_startup_error_survives_real_forced_stop_then_observation_failure(owner_fixture, monkeypatch):
    value, owner = owner_fixture, owner_fixture.owner
    value.corrupt = True
    original_stop = owner.stop
    calls = []
    def stop(*, force=False):
        calls.append(force)
        original_stop(force=force)
        raise RuntimeError("post-stop observation failed after the real child settled")
    monkeypatch.setattr(owner, "stop", stop)
    try:
        with pytest.raises(RuntimeError, match="identity") as caught:
            owner.start()
        assert calls == [True]
        assert owner.process is None and value.launched[0].poll() is not None
        assert getattr(value.launched[0], "_carr_family_quiescent", False)
        assert all(not thread.is_alive() for thread in owner.readers)
        assert any("post-stop observation failed" in note for note in caught.value.__notes__)
        assert ("host-exit", False, None) in value.events
    finally:
        original_stop(force=True)
