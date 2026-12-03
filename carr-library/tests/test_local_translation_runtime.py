"""Real local files and owned subprocesses; no model/native Windows claim."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from carr_library import local_translation_runtime as runtime
from carr_library.providers import ProfileStore, ProviderProfile, GOOGLE_TRANSLATION_ENDPOINT

PIN = "a" * 64


def test_a_selected_or_rehashed_manifest_is_not_execution_authority(tmp_path, monkeypatch):
    root = tmp_path / "external"
    root.mkdir()
    (root / "companion-manifest.json").write_text('{"schema":"unqualified"}')
    touched = []
    monkeypatch.setattr(runtime, "_tools", lambda: touched.append("executed"))
    with pytest.raises(runtime.LocalTranslationUnavailable, match="qualified"):
        runtime.choose_companion(root)
    assert touched == []


def test_remembered_locator_cannot_add_a_qualified_manifest(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "selected_companion",
        lambda kind: {"root": str(tmp_path), "manifest_sha256": PIN})
    with pytest.raises(runtime.LocalTranslationUnavailable, match="qualified"):
        runtime.TranslationOwner.selected()


def test_local_profile_preserves_existing_accounts_and_reuses_exact_identity(tmp_path, monkeypatch):
    monkeypatch.setattr(runtime, "QUALIFIED_MANIFESTS", frozenset((PIN, "b" * 64)))
    store = ProfileStore(tmp_path / "api-connections.json")
    original = ProviderProfile("existing", "Existing Google account", "google-translation-v2",
        GOOGLE_TRANSLATION_ENDPOINT, "nmt", ("translation",))
    store.save(original)
    ready = {"status": "READY", "origin": runtime.ORIGIN, "manifest_sha256": PIN}
    selected = runtime.ensure_profile(store, ready)
    same = runtime.ensure_profile(store, ready)
    assert same == selected and selected.local and selected.credential_ref is None
    assert selected.model.endswith("#" + PIN)
    assert store.profiles() == (original, selected)
    different = runtime.ensure_profile(store, {**ready, "manifest_sha256": "b" * 64})
    assert different.id != selected.id
    assert store.profiles()[:2] == (original, selected)


@pytest.mark.parametrize("change", [{"status": "STARTING"}, {"origin": "http://127.0.0.1:6000"}])
def test_a_profile_is_never_created_before_exact_readiness(tmp_path, monkeypatch, change):
    monkeypatch.setattr(runtime, "QUALIFIED_MANIFESTS", frozenset((PIN,)))
    store = ProfileStore(tmp_path / "api-connections.json")
    with pytest.raises(ValueError, match="not ready"):
        runtime.ensure_profile(store, {"status": "READY", "origin": runtime.ORIGIN,
                                      "manifest_sha256": PIN, **change})
    assert not store.path.exists()


@pytest.fixture
def owner_fixture(tmp_path, monkeypatch):
    """Only model/Windows admission seams are synthetic; process ownership is real."""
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
        "write('worker-identity.json',{'pid':os.getpid(),'manifest_sha256':a.manifest_sha256,"
        "'python':str(pathlib.Path(sys.executable).resolve()),'device':'cpu','compute_type':'int8'})\n"
        "write('ready.json',{'status':'READY','pid':os.getpid(),"
        "'manifest_sha256':a.manifest_sha256,'origin':'http://127.0.0.1:5000',"
        "'languages':[{'code':'en','targets':['uk']} ]})\n"
        "print('Синтетичний процес Ω',flush=True);sys.stdin.readline()\n"
        "write('stopped.json',{'status':'STOPPED','pid':os.getpid(),'family_quiescent':True})\n",
        encoding="utf-8")
    events, launched = [], []
    value = SimpleNamespace(root=root, controller=controller, events=events, launched=launched,
                            corrupt=False, late=False, exit_failure=False, owner=None)
    @contextmanager
    def host(kind, selected, *, expected_manifest_sha256, cancelled):
        assert kind == "translation" and selected == root and expected_manifest_sha256 == PIN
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
        assert port == 5000
        if value.owner is None or value.owner.process is None or value.owner.process.poll() is not None:
            return set()
        return {("127.0.0.1", value.owner.process.pid + int(value.corrupt))}
    @contextmanager
    def tools():
        events.append("tools-enter")
        try:
            yield {"madlad_companion.py": {
                       "verify": lambda root, **kwargs: {"manifest_sha256": PIN},
                       "CATALOG": [{"code": "en", "targets": ["uk"]}]},
                   "windows_companion_process.py": {
                       "refuse_occupied_port": lambda port: None, "listener_owners": owners}}
        finally:
            events.append("tools-exit")
    monkeypatch.setattr(runtime, "_tools", tools)
    original = runtime.start_owned_process
    def start(*args, **kwargs):
        child = original(*args, **kwargs)
        launched.append(child)
        return child
    monkeypatch.setattr(runtime, "start_owned_process", start)
    value.owner = runtime.TranslationOwner(root, PIN, state_parent=tmp_path / "sessions")
    return value


def test_ready_owner_is_started_isolated_and_stopped_by_its_actual_stdin(owner_fixture):
    value, owner = owner_fixture, owner_fixture.owner
    try:
        ready = owner.start()
        assert ready["pid"] == value.launched[0].pid
        assert owner.running() and value.events[-2:] == [("host-exit", True, None), "tools-exit"]
        child = value.launched[0]
        assert child.args[1:6] == ["-I", "-B", "-X", "utf8", str(value.controller)]
        owner.stop()
        assert owner.process is None and child.poll() == 0
        assert getattr(child, "_carr_family_quiescent", False)
        assert all(not thread.is_alive() for thread in owner.readers)
        assert json.loads((owner.state / "stopped.json").read_text()) == {
            "status": "STOPPED", "pid": child.pid, "family_quiescent": True}
        logs = owner.state.parent / (owner.state.name + "-controller") / "stdout.log"
        assert "Синтетичний процес Ω" in logs.read_text(encoding="utf-8")
    finally:
        owner.stop(force=True)


def test_cancel_after_real_spawn_stops_family_before_admission_is_released(owner_fixture):
    value, owner = owner_fixture, owner_fixture.owner
    with pytest.raises(InterruptedError):
        owner.start(cancelled=lambda: owner.process is not None)
    assert len(value.launched) == 1
    child = value.launched[0]
    assert child.poll() is not None and getattr(child, "_carr_family_quiescent", False)
    assert owner.process is None and all(not thread.is_alive() for thread in owner.readers)
    assert ("host-exit", False, None) in value.events


def test_changed_native_listener_identity_refuses_and_settles_actual_child(owner_fixture):
    value, owner = owner_fixture, owner_fixture.owner
    value.corrupt = True
    with pytest.raises(RuntimeError, match="owner identity"):
        owner.start()
    assert owner.process is None
    assert value.launched[0].poll() is not None
    assert getattr(value.launched[0], "_carr_family_quiescent", False)


def test_reader_rejection_on_context_exit_does_not_strand_a_ready_child(owner_fixture):
    value, owner = owner_fixture, owner_fixture.owner
    value.exit_failure = True
    with pytest.raises(RuntimeError, match="retained reader"):
        owner.start()
    assert owner.process is None and value.launched[0].poll() is not None
    assert getattr(value.launched[0], "_carr_family_quiescent", False)


def test_stop_never_terminates_an_unrelated_owned_process(owner_fixture):
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    import subprocess
    unrelated = start_owned_process([sys.executable, "-I", "-c",
        "import sys;sys.stdin.readline()"], stdin_pipe=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    owner = owner_fixture.owner
    try:
        owner.start()
        owner.stop()
        assert unrelated.poll() is None
    finally:
        owner.stop(force=True)
        stop_owned_process(unrelated)


def test_final_readiness_cannot_cross_its_deadline(owner_fixture, monkeypatch):
    import time as real_time
    value, owner = owner_fixture, owner_fixture.owner
    clock = [0.0]
    monkeypatch.setattr(runtime, "time", SimpleNamespace(
        monotonic=lambda: clock[0], sleep=real_time.sleep))
    original = runtime._record
    def read(path, *args, **kwargs):
        row = original(path, *args, **kwargs)
        if path.name == "worker-identity.json":
            clock[0] = runtime.STARTUP_SECONDS
        return row
    monkeypatch.setattr(runtime, "_record", read)
    with pytest.raises(TimeoutError, match="startup boundary"):
        owner.start()
    assert owner.process is None
    assert getattr(value.launched[0], "_carr_family_quiescent", False)


def test_incomplete_ready_record_is_never_accepted_as_success(owner_fixture, monkeypatch):
    value, owner = owner_fixture, owner_fixture.owner
    original = runtime._record
    seen = []
    def read(path, *args, **kwargs):
        if path.name == "ready.json" and not seen:
            seen.append(path)
            raise json.JSONDecodeError("incomplete write", "", 0)
        return original(path, *args, **kwargs)
    monkeypatch.setattr(runtime, "_record", read)
    try:
        owner.start()
        assert len(seen) == 1 and owner.running()
    finally:
        owner.stop(force=True)


def test_unknown_delivery_manifest_cannot_write_or_select_an_installation(tmp_path, monkeypatch):
    from unittest.mock import Mock
    parts = tmp_path / "madlad-parts.json"
    parts.write_text("{}")
    installer = Mock()
    @contextmanager
    def tools():
        yield {"madlad_companion.py": {},
               "madlad_companion_delivery.py": {
                   "_part_record": lambda *args: ({"companion_manifest_sha256": PIN}, "b" * 64),
                   "install": installer}}
    monkeypatch.setattr(runtime, "_tools", tools)
    with pytest.raises(runtime.LocalTranslationUnavailable, match="qualified"):
        runtime.install_companion(parts, tmp_path / "new")
    installer.assert_not_called()
    assert not (tmp_path / "new").exists()


# Reuse the reviewed real installed-layout fixture; it never executes its inert
# synthetic interpreter. All tool files below are actual current source bytes.
from tests.test_local_companion_host import installation


@pytest.fixture
def installed_tools(installation):
    root = Path(__file__).resolve().parents[1]
    sources = {
        "madlad_companion.py": root / "scripts/madlad_companion.py",
        "madlad_companion_delivery.py": root / "packaging/madlad_companion_delivery.py",
        "windows_companion_process.py": root / "scripts/windows_companion_process.py"}
    for name, source in sources.items():
        path = installation.root / runtime.DIRECTORY / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = source.read_bytes()
        path.write_bytes(raw)
        installation.manifest["files"][runtime.DIRECTORY + "/" + name] = sha256(raw).hexdigest()
    (installation.root / "bundle-manifest.json").write_text(
        json.dumps(installation.manifest), encoding="utf-8")
    return installation


def test_only_current_sealed_setup_source_is_loaded(installed_tools):
    with runtime._tools() as tools:
        assert set(tools) == set(runtime.TOOLS)
        assert tools["madlad_companion.py"]["PRODUCT_SHA"] == "0eb9fa05721885e83b79dd007ed70ddc49909e71"
        assert callable(tools["madlad_companion_delivery.py"]["install"])


@pytest.mark.parametrize("name", runtime.TOOLS)
def test_changed_shipped_helper_is_refused_before_its_code_runs(installed_tools, name):
    marker = installed_tools.root / "must-not-exist"
    path = installed_tools.root / runtime.DIRECTORY / name
    path.write_text("from pathlib import Path\nPath(" + repr(str(marker)) + ").touch()\n")
    with pytest.raises(runtime.LocalTranslationUnavailable, match="setup changed"):
        with runtime._tools():
            pytest.fail("Changed helper was admitted.")
    assert not marker.exists()


@pytest.mark.parametrize("name", ("madlad_companion.py", "windows_companion_process.py"))
def test_resealing_cannot_replace_the_qualified_owner_source(installed_tools, name):
    path = installed_tools.root / runtime.DIRECTORY / name
    raw = path.read_bytes() + b"\n# different source\n"
    path.write_bytes(raw)
    installed_tools.manifest["files"][runtime.DIRECTORY + "/" + name] = sha256(raw).hexdigest()
    (installed_tools.root / "bundle-manifest.json").write_text(json.dumps(installed_tools.manifest))
    with pytest.raises(runtime.LocalTranslationUnavailable, match="qualified source"):
        with runtime._tools():
            pytest.fail("Different owner code was admitted.")
