"""MusicGen setup admission/atomicity tests; no model or executable is run."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import zipfile

import pytest

from carr_library.audio import musicgen_setup as setup
from carr_library.audio.model_manifest import ModelManifestError
from carr_library.runtime_settings import EngineProfileStore


def make_runtime(root, payload=b"qualified runtime fixture"):
    archive = root / "runtime.zip"
    contents = {"runtime/python.exe": payload, "runtime/pythonw.exe": b"windowed fixture",
                "SOURCE-MATERIALS.json": b'{"scope":"unit fixture; no inference"}\n'}
    rows = {name: {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()} for name, raw in contents.items()}
    document = {"schema": setup.PACK_SCHEMA, "platform": "windows-x64", "engine": "musicgen",
                "source_commit": "a" * 40, "workflow_run_id": 123, "audiocraft_source": setup.AUDIOCRAFT_REVISION,
                "model_revision": setup.MODEL_REVISION, "model_id": "facebook/musicgen-small",
                "model_files_included": False, "generated_audio_included": False,
                "unpacked_bytes": sum(len(raw) for raw in contents.values()), "files": rows}
    raw = (json.dumps(document, sort_keys=True, separators=(",", ":")) + "\n").encode()
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED) as stream:
        for name, value in contents.items():
            stream.writestr(name, value)
        stream.writestr("runtime-pack.json", raw)
    runtime = {"archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
               "archive_bytes": archive.stat().st_size, "manifest_sha256": hashlib.sha256(raw).hexdigest(),
               "source_commit": "a" * 40, "workflow_run_id": 123, "files": len(rows),
               "unpacked_bytes": document["unpacked_bytes"]}
    return archive, runtime, contents


def selected_plan(monkeypatch, runtime):
    monkeypatch.setattr(setup, "WINDOWS_RUNTIME", runtime)
    monkeypatch.setattr(setup, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(setup.platform, "machine", lambda: "AMD64")
    return setup.plan()


def test_no_unqualified_runtime_identity_can_be_used(monkeypatch):
    monkeypatch.setattr(setup, "WINDOWS_RUNTIME", None)
    with pytest.raises(ModelManifestError, match="no qualified"):
        setup._runtime()


def test_plan_retains_all_six_original_model_pins_and_no_automatic_runtime_url(tmp_path, monkeypatch):
    _, runtime, _ = make_runtime(tmp_path)
    value = selected_plan(monkeypatch, runtime)
    assert len(value["files"]) == 6
    assert [row["sha256"] for row in value["files"]] == [row[5] for row in setup.ASSETS]
    assert value["download_bytes"] == sum(row[4] for row in setup.ASSETS)
    assert value["personal_noncommercial"] is True
    assert value["automatic_runtime_download"] is False


def test_exact_runtime_zip_is_verified_and_extracted_without_execution(tmp_path):
    archive, runtime, contents = make_runtime(tmp_path)
    stage = tmp_path / "stage"
    stage.mkdir()
    progress = Mock()
    result = setup._extract(archive, stage, runtime, cancelled=lambda: False, progress=progress)
    assert set(result) == set(contents) | {"runtime-pack.json"}
    for name, value in contents.items():
        assert (stage / name).read_bytes() == value
        assert result[name] == hashlib.sha256(value).hexdigest()
    assert progress.call_count >= len(contents)


def test_different_self_consistent_zip_cannot_replace_the_pinned_runtime(tmp_path):
    original = tmp_path / "original"
    other = tmp_path / "other"
    original.mkdir()
    other.mkdir()
    _, runtime, _ = make_runtime(original, b"AAAAAAAA")
    replacement, _, _ = make_runtime(other, b"BBBBBBBB")
    assert replacement.stat().st_size == runtime["archive_bytes"]
    stage = tmp_path / "stage"
    stage.mkdir()
    with pytest.raises(ModelManifestError, match="SHA-256"):
        setup._extract(replacement, stage, runtime, cancelled=lambda: False, progress=lambda *_: None)
    assert not list(stage.iterdir())


def test_inner_manifest_identity_is_required_even_with_the_right_archive_bytes(tmp_path):
    archive, runtime, _ = make_runtime(tmp_path)
    runtime["manifest_sha256"] = "0" * 64
    stage = tmp_path / "stage"
    stage.mkdir()
    with pytest.raises(ModelManifestError, match="manifest differs"):
        setup._extract(archive, stage, runtime, cancelled=lambda: False, progress=lambda *_: None)
    assert not list(stage.iterdir())


def test_cancelled_archive_review_never_extracts_files(tmp_path):
    archive, runtime, _ = make_runtime(tmp_path)
    stage = tmp_path / "stage"
    stage.mkdir()
    with pytest.raises(InterruptedError):
        setup._extract(archive, stage, runtime, cancelled=lambda: True, progress=lambda *_: None)
    assert not list(stage.iterdir())


def test_unsafe_windows_archive_members_are_rejected():
    for name in ("../escape", "runtime/../escape", "runtime/CON.txt", "runtime/stream:payload",
                 "runtime\\python.exe", "/runtime/python.exe", "runtime/trailing."):
        with pytest.raises((ValueError, ModelManifestError)):
            setup._name(name)


def test_declined_installation_does_not_touch_files_or_registration(tmp_path):
    with pytest.raises(PermissionError):
        setup.install(tmp_path / "library", tmp_path / "output", tmp_path / "runtime.zip", {},
                      approved=False)
    assert not list(tmp_path.iterdir())


def installation_fixture(tmp_path, monkeypatch):
    from carr_library import native_runtime
    archive, runtime, _ = make_runtime(tmp_path)
    library = tmp_path / "library"
    library.mkdir()
    database = library / "library.sqlite"
    database.write_bytes(b"owned synthetic library identity; no inference")
    value = selected_plan(monkeypatch, runtime)
    # Exercise the real archive, inventory and registry code using small model
    # fixtures. This is an installation protocol test, never an inference claim.
    fake_assets = tuple(("unit/model", setup.MODEL_REVISION, name, name, 5,
                         hashlib.sha256(b"model").hexdigest())
                        for name in ("state_dict.bin", "compression_state_dict.bin"))
    monkeypatch.setattr(setup, "ASSETS", fake_assets)
    value = setup.plan()
    monkeypatch.setattr(native_runtime, "_discover", lambda: None)
    @contextmanager
    def reserve(request, **kwargs):
        assert request.disk_bytes == value["disk_allowance_bytes"]
        yield SimpleNamespace(cancelled=kwargs["cancelled"])
    monkeypatch.setattr(setup.ResourceBroker, "for_app", lambda *args, **kwargs: SimpleNamespace(reserve=reserve))
    return archive, library, database, value


def test_cancelled_model_download_cleans_only_stage_and_publishes_no_profile(tmp_path, monkeypatch):
    archive, library, _, value = installation_fixture(tmp_path, monkeypatch)
    def cancelled_download(*args, **kwargs):
        raise InterruptedError("cancelled fixture download")
    monkeypatch.setattr(setup, "_download", cancelled_download)
    output = tmp_path / "new-musicgen"
    with pytest.raises(InterruptedError):
        setup.install(library, output, archive, value, approved=True)
    assert not output.exists()
    assert not list(tmp_path.glob(".musicgen-*"))
    assert not EngineProfileStore(library).snapshot().profiles


def test_library_replacement_during_setup_prevents_runtime_publication(tmp_path, monkeypatch):
    archive, library, database, value = installation_fixture(tmp_path, monkeypatch)
    def changed_library(row, target, **kwargs):
        target.write_bytes(b"model")
        previous = database.with_suffix(".old")
        if not previous.exists():
            database.rename(previous)
            database.write_bytes(b"replacement library")
    monkeypatch.setattr(setup, "_download", changed_library)
    output = tmp_path / "new-musicgen"
    with pytest.raises(ModelManifestError, match="library changed"):
        setup.install(library, output, archive, value, approved=True)
    assert not output.exists()
    assert not EngineProfileStore(library).snapshot().profiles
    assert (library / "library.old").read_bytes() == b"owned synthetic library identity; no inference"


def test_complete_small_installation_registers_only_the_verified_manifest(tmp_path, monkeypatch):
    archive, library, _, value = installation_fixture(tmp_path, monkeypatch)
    def local_model_fixture(row, target, **kwargs):
        target.write_bytes(b"model")
    monkeypatch.setattr(setup, "_download", local_model_fixture)
    output = tmp_path / "new-musicgen"
    profile = setup.install(library, output, archive, value, approved=True)
    assert profile.engine == "musicgen" and profile.enabled
    assert profile.manifest_path == str(output / "local-model.json")
    assert EngineProfileStore(library).snapshot().profile(profile.id) == profile
    manifest = EngineProfileStore(library).admit(profile.id, engine="musicgen").manifest
    assert manifest.trusted_weights and manifest.personal_noncommercial and manifest.license_accepted
    assert set(dict(manifest.files)) >= {"state_dict.bin", "compression_state_dict.bin", "runtime-pack.json"}
    assert not list(tmp_path.glob(".musicgen-*"))


def test_active_restore_marker_prevents_publication_before_database_replacement(tmp_path, monkeypatch):
    archive, library, _, value = installation_fixture(tmp_path, monkeypatch)
    def restore_started(row, target, **kwargs):
        target.write_bytes(b"model")
        (library / ".restore-incomplete").write_bytes(b"restore is active")
    monkeypatch.setattr(setup, "_download", restore_started)
    output = tmp_path / "new-musicgen"
    with pytest.raises(ModelManifestError, match="library changed"):
        setup.install(library, output, archive, value, approved=True)
    assert not output.exists()
    assert not EngineProfileStore(library).snapshot().profiles
    assert (library / ".restore-incomplete").read_bytes() == b"restore is active"


@pytest.mark.parametrize("change", ("restore-marker", "database-identity"))
def test_library_change_during_registration_retains_runtime_without_registering_profile(tmp_path, monkeypatch, change):
    archive, library, database, value = installation_fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(setup, "_download", lambda row, target, **kwargs: target.write_bytes(b"model"))
    output = tmp_path / "new-musicgen"
    original_verify = setup.LocalModelManifest.verify
    changes = []
    def change_during_registration(manifest, *args, **kwargs):
        if manifest.root == output:
            changes.append(change)
            if change == "restore-marker":
                (library / ".restore-incomplete").write_bytes(b"restore began during registry verification")
            else:
                database.rename(database.with_suffix(".old"))
                database.write_bytes(b"replacement during registry verification")
        return original_verify(manifest, *args, **kwargs)
    monkeypatch.setattr(setup.LocalModelManifest, "verify", change_during_registration)
    with pytest.raises(ModelManifestError, match="retained at .*Registration did not finish: .*library changed"):
        setup.install(library, output, archive, value, approved=True)
    assert changes == [change]
    assert (output / "runtime/python.exe").is_file()
    assert (output / "local-model.json").is_file()
    assert not EngineProfileStore(library).snapshot().profiles
    assert not list(tmp_path.glob(".musicgen-*"))


# These tests load the actual native probe module; only Win32/UIA boundaries
# are small fixtures. They are not native Windows or MusicGen inference proof.
def _musicgen_window_probe(rows, overrides=None):
    import ctypes
    from ctypes import wintypes
    import importlib.util
    import os

    path = Path(__file__).resolve().parents[2] / "scripts" / "windows_musicgen_setup_smoke.py"
    spec = importlib.util.spec_from_file_location("_musicgen_window_probe_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    values = {row["window"]: dict(row) for row in rows}
    title_reads, api_calls = [], []

    class Windows:
        def EnumWindows(self, callback, parameter):
            return all(callback(handle, parameter) for handle in values)

        def GetWindowThreadProcessId(self, handle, destination):
            ctypes.cast(destination, ctypes.POINTER(wintypes.DWORD))[0] = values[handle]["pid"]
            return 1

        def IsWindowVisible(self, handle):
            return values[handle].get("visible", True)

        def IsWindowEnabled(self, handle):
            return values[handle].get("enabled", True)

        def GetWindowTextLengthW(self, handle):
            title_reads.append(handle)
            assert values[handle]["pid"] == os.getpid(), "Do not read a foreign window title."
            return len(values[handle]["title"])

        def GetWindowTextW(self, handle, buffer, capacity):
            buffer.value = values[handle]["title"][:capacity - 1]
            return len(buffer.value)

        def GetWindow(self, handle, flag):
            assert flag == 4  # GW_OWNER
            return values[handle].get("owner", 0)

    elements = {
        handle: SimpleNamespace(CurrentProcessId=row["pid"], CurrentIsOffscreen=False,
            CurrentName=row["title"], CurrentNativeWindowHandle=handle,
            CurrentIsEnabled=row.get("enabled", True))
        for handle, row in values.items()
    }
    for handle, fields in (overrides or {}).items():
        for field, value in fields.items():
            setattr(elements[handle], field, value)

    def element_from_handle(handle):
        api_calls.append(handle)
        return elements[handle]

    # Only ownerless windows occur directly below this simulated UIA desktop.
    # The nested target is available by its native HWND, just as a modal child.
    roots = [elements[row["window"]] for row in rows if not row.get("owner")]
    desktop = SimpleNamespace(FindAll=lambda *_: SimpleNamespace(
        Length=len(roots), GetElement=lambda index: roots[index]))
    controls = module.NativeControls.__new__(module.NativeControls)
    controls.user = Windows()
    controls._window_callback = lambda callback: callback
    controls.api = SimpleNamespace(ElementFromHandle=element_from_handle)
    controls.desktop, controls.owner = desktop, object()
    controls.types = SimpleNamespace(TreeScope_Children=2)
    controls.actions = []

    def one_attempt(function, label, timeout=45):
        value = function()
        if value is None:
            raise TimeoutError("The native UI did not reach " + label)
        return value

    controls.until = one_attempt
    return module, controls, values, elements, title_reads, api_calls


def _musicgen_window(handle, title, *, owner=0, pid=None, **state):
    import os
    return dict(window=handle, title=title, owner=owner,
                pid=os.getpid() if pid is None else pid, **state)


def test_native_musicgen_finds_owned_nested_window_without_desktop_child_assumption():
    import os
    title = "Встановлення MusicGen"
    rows = [
        _musicgen_window(90, title, pid=os.getpid() + 1),
        _musicgen_window(10, "Профілі локальних рушіїв", enabled=False),
        _musicgen_window(91, title, visible=False),
        _musicgen_window(11, title, owner=10),
    ]
    _, controls, _, elements, title_reads, api_calls = _musicgen_window_probe(rows)
    assert controls.window(title) is elements[11]
    assert title_reads == [10, 11]
    assert api_calls == [11]
    assert controls.actions[-1]["owner_window"] == 10
    assert controls.actions[-1]["title"] == title


def test_native_musicgen_refuses_ambiguous_owned_dialogs_before_uia_targeting():
    title = "Встановлення MusicGen"
    _, controls, _, _, _, api_calls = _musicgen_window_probe([
        _musicgen_window(11, title, owner=10),
        _musicgen_window(12, title, owner=10),
    ])
    with pytest.raises(AssertionError, match="Ambiguous owned native window"):
        controls.window(title)
    assert not api_calls
    assert not controls.actions


@pytest.mark.parametrize("field,value,message", (
    ("CurrentProcessId", -1, "outside the owned application"),
    ("CurrentNativeWindowHandle", 999, "identities differ"),
    ("CurrentName", "Another dialog", "identities differ"),
    ("CurrentIsOffscreen", True, "not visible"),
))
def test_native_musicgen_refuses_rebound_uia_target(field, value, message):
    title = "Встановлення MusicGen"
    _, controls, _, _, _, _ = _musicgen_window_probe(
        [_musicgen_window(11, title, owner=10)], {11: {field: value}})
    with pytest.raises(AssertionError, match=message):
        controls.window(title)
    assert not controls.actions


def test_native_musicgen_missing_dialog_preserves_timeout_and_owned_inventory(capsys):
    import os
    title = "Встановлення MusicGen"
    _, controls, _, _, _, api_calls = _musicgen_window_probe([
        _musicgen_window(10, "Профілі локальних рушіїв"),
        _musicgen_window(90, "Foreign private caption", pid=os.getpid() + 1),
    ])
    with pytest.raises(TimeoutError, match="The native UI did not reach " + title):
        controls.window(title)
    record = json.loads(capsys.readouterr().out)["native_window_lookup_failure"]
    assert record["requested_title"] == title
    assert record["last_complete_owned_visible_windows"] == [{
        "window": 10, "owner_window": 0, "process_id": os.getpid(),
        "title": "Профілі локальних рушіїв", "enabled": True,
    }]
    assert "Foreign private caption" not in json.dumps(record)
    assert not api_calls


@pytest.mark.parametrize("limit", ("owned", "global", "title"))
def test_native_musicgen_window_inventory_is_bounded_and_callback_errors_propagate(limit):
    import os
    if limit == "owned":
        rows = [_musicgen_window(index + 1, "Owned dialog") for index in range(65)]
    elif limit == "global":
        rows = [_musicgen_window(index + 1, "Do not read", pid=os.getpid() + 1)
                for index in range(2049)]
    else:
        rows = [_musicgen_window(11, "X" * 513)]
    _, controls, _, _, _, api_calls = _musicgen_window_probe(rows)
    with pytest.raises(AssertionError, match="overflowed|allowance"):
        controls.window("Встановлення MusicGen")
    assert not api_calls


@pytest.mark.parametrize("disabled_boundary", ("native", "uia"))
def test_native_musicgen_waits_for_outer_dialog_to_become_interactive(disabled_boundary):
    title = "Профілі локальних рушіїв"
    _, controls, values, elements, _, _ = _musicgen_window_probe([
        _musicgen_window(10, title),
    ])
    if disabled_boundary == "native":
        values[10]["enabled"] = False
    else:
        elements[10].CurrentIsEnabled = False

    class Unwind:
        calls = 0

        def is_set(self):
            return False

        def wait(self, seconds):
            assert seconds == .1
            self.calls += 1
            values[10]["enabled"] = True
            elements[10].CurrentIsEnabled = True

    stop = controls.stop = Unwind()
    del controls.until  # Exercise the real unchanged bounded poll loop.
    assert controls.window(title) is elements[10]
    assert stop.calls == 1
    assert values[10]["enabled"] and elements[10].CurrentIsEnabled


def test_native_musicgen_button_diagnostic_does_not_read_closed_control():
    import ctypes
    import os

    module, controls, _, _, _, _ = _musicgen_window_probe([])
    # Native Windows x64 field widths are explicit for this portable boundary.
    module.wintypes = SimpleNamespace(WORD=ctypes.c_uint16, DWORD=ctypes.c_uint32,
                                     LONG=ctypes.c_int32, UINT=ctypes.c_uint32)
    closed = []

    class Button:
        CurrentProcessId = os.getpid()
        CurrentIsOffscreen = False
        CurrentIsEnabled = True
        CurrentHasKeyboardFocus = True

        @property
        def CurrentName(self):
            assert not closed, "No COM name query after a close-button activation."
            return "Close"

        def SetFocus(self):
            return None

    button = Button()
    controls.types.UIA_ButtonControlTypeId = 50000
    controls.controls = lambda *_: [button]

    def pid(_handle, destination):
        ctypes.cast(destination, ctypes.POINTER(ctypes.c_uint32))[0] = os.getpid()
        return 1

    def send_input(count, _events, size):
        assert count == 2 and size == 40
        closed.append(True)
        return 2

    controls.user = SimpleNamespace(
        SetForegroundWindow=lambda _: True, GetForegroundWindow=lambda: 10,
        GetWindowThreadProcessId=pid, SendInput=Mock(side_effect=send_input))
    controls.button(SimpleNamespace(CurrentNativeWindowHandle=10), ("Close",))
    assert closed == [True]
    assert controls.actions == [{
        "action": "native-space-button", "name": "Close", "process_id": os.getpid(), "window": 10,
    }]


def _musicgen_bridge_probe():
    import importlib.util
    path = Path(__file__).resolve().parents[2] / "scripts" / "windows_musicgen_setup_qualification.py"
    spec = importlib.util.spec_from_file_location("_musicgen_bridge_probe_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_musicgen_failure_diagnostic_reads_only_bounded_original_tail(tmp_path, capsys):
    probe = _musicgen_bridge_probe()
    raw = b"OMITTED-PREFIX" * 7000 + b"\xff" + b"T" * (64 * 1024 - 1)
    path = tmp_path / "setup.log"
    path.write_bytes(raw)
    probe.print_phase_log_tails(tmp_path)
    rows = [json.loads(row) for row in capsys.readouterr().out.splitlines()]
    assert len(rows) == 1
    observed = rows[0]["native_phase_log"]
    tail = raw[-64 * 1024:]
    assert observed["name"] == "setup.log"
    assert observed["scope"] == "TAIL_ONLY"
    assert observed["original_bytes"] == len(raw)
    assert observed["displayed_bytes"] == len(tail) == 64 * 1024
    assert observed["displayed_sha256"] == hashlib.sha256(tail).hexdigest()
    assert observed["text"] == tail.decode("utf-8", errors="backslashreplace")
    assert "OMITTED-PREFIX" not in observed["text"]
    assert path.read_bytes() == raw


def test_musicgen_failure_diagnostic_refuses_linked_log_without_displaying_content(tmp_path, capsys):
    import os
    probe = _musicgen_bridge_probe()
    source = tmp_path / "not-an-owned-log.txt"
    source.write_bytes(b"NON_LOG_CONTENT_MUST_NOT_BE_DISPLAYED")
    path = tmp_path / "setup.log"
    os.link(source, path)
    probe.print_phase_log_tails(tmp_path)
    text = capsys.readouterr().out
    rows = [json.loads(row) for row in text.splitlines()]
    assert len(rows) == 1
    assert rows[0]["native_phase_log_unavailable"]["name"] == "setup.log"
    assert "independent ordinary file" in rows[0]["native_phase_log_unavailable"]["error"]
    assert "NON_LOG_CONTENT_MUST_NOT_BE_DISPLAYED" not in text
    assert source.read_bytes() == path.read_bytes() == b"NON_LOG_CONTENT_MUST_NOT_BE_DISPLAYED"


def test_musicgen_failure_diagnostic_distinguishes_absent_phase_from_empty_log(tmp_path, capsys):
    probe = _musicgen_bridge_probe()
    probe.print_phase_log_tails(tmp_path)
    assert capsys.readouterr().out == ""
    (tmp_path / "setup.log").write_bytes(b"")
    probe.print_phase_log_tails(tmp_path)
    rows = [json.loads(row) for row in capsys.readouterr().out.splitlines()]
    assert len(rows) == 1
    observed = rows[0]["native_phase_log"]
    assert observed["name"] == "setup.log"
    assert observed["original_bytes"] == observed["displayed_bytes"] == 0
    assert observed["scope"] == "FULL"
    assert observed["displayed_sha256"] == hashlib.sha256(b"").hexdigest()
    assert observed["text"] == ""
    assert not (tmp_path / "generation.log").exists()


def _cleanup_probe(monkeypatch):
    """Load the complete real QA module without starting wx or a native process."""
    import importlib.util

    path = Path(__file__).resolve().parents[2] / "scripts/windows_musicgen_setup_smoke.py"
    spec = importlib.util.spec_from_file_location("_res05_cleanup_probe", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    traces = []
    monkeypatch.setattr(module, "trace_native_ui", lambda event, **values: traces.append((event, values)))
    return module, traces


def _cleanup_native_loops(probe, *, busy=False, close_error=False):
    """Model wx's active modal loop and its later ShowModal/finally destruction."""
    queued, closed, errors, active = [], [], [], []
    wx = SimpleNamespace(EVT_WINDOW_DESTROY=object())
    wx.CallAfter = lambda callback, *args: queued.append(lambda: callback(*args))

    class CleanupFrame:
        def GetParent(self):
            return None

        def Close(self):
            assert not active, "The main frame was closed before its modal loops unwound."
            closed.append("frame")
            return True

    class CleanupEvent:
        def __init__(self, window):
            self.window, self.skipped = window, False

        def GetWindow(self):
            return self.window

        def Skip(self):
            self.skipped = True

    class CleanupDialog:
        def __init__(self, name, parent):
            self.name, self.parent = name, parent
            self.modal, self.deleted, self.busy = True, False, False
            self.handlers, self.close_attempts = [], 0

        def GetParent(self):
            return self.parent

        def GetTitle(self):
            return self.name

        def IsBeingDeleted(self):
            return self.deleted

        def IsModal(self):
            return self.modal

        def Bind(self, event_type, handler):
            assert event_type is wx.EVT_WINDOW_DESTROY
            self.handlers.append(handler)

        def Close(self):
            self.close_attempts += 1
            assert active[-1] is self, "EndModal cannot exit a suspended outer loop."
            if self.name == "MusicGen" and close_error:
                raise RuntimeError("owned modal close failed")
            if self.busy:
                return False
            self.finish_worker()
            return True

        def finish_worker(self):
            assert active[-1] is self
            self.modal, self.busy = False, False
            # EndModal returned, but its ShowModal has not unwound yet.
            queued.append(self.unwind_then_destroy)

        def unwind_then_destroy(self):
            assert active.pop() is self
            closed.append(self.name)
            self.deleted = True
            event = CleanupEvent(self)
            for handler in self.handlers:
                handler(event)
            assert event.skipped
            windows.remove(self)

    frame = CleanupFrame()
    engines = CleanupDialog("EngineSettings", frame)
    musicgen = CleanupDialog("MusicGen", engines)
    musicgen.busy = busy
    windows = [frame, engines, musicgen]  # Native creation order is outer first.
    active.extend((engines, musicgen))
    wx.Dialog = CleanupDialog
    wx.GetTopLevelWindows = lambda: tuple(windows)
    cleanup = probe.CleanupOwnedModals(wx, frame, frame.Close, errors.append)

    def drain():
        for _ in range(20):
            if not queued:
                return
            queued.pop(0)()
        raise AssertionError("Owned cleanup did not settle within its finite event sequence.")

    return SimpleNamespace(cleanup=cleanup, wx=wx, frame=frame, engines=engines, musicgen=musicgen,
        queued=queued, closed=closed, errors=errors, active=active, event_type=CleanupEvent, drain=drain)


class TestCleanupOwnedModalLifecycle:
    def test_cleanup_destroys_inner_before_closing_suspended_parent(self, monkeypatch):
        probe, _traces = _cleanup_probe(monkeypatch)
        state = _cleanup_native_loops(probe)
        state.cleanup.request()
        assert state.musicgen.close_attempts == 1
        assert state.engines.close_attempts == 0
        assert state.closed == []
        assert state.active[-1] is state.musicgen
        # The next close is queued only by the actual destroy notification.
        state.queued.pop(0)()
        assert state.closed == ["MusicGen"]
        assert state.engines.close_attempts == 0
        state.drain()
        assert state.closed == ["MusicGen", "EngineSettings", "frame"]
        assert state.errors == []
        assert state.cleanup.finished is True

    def test_cleanup_ignores_child_destroy_and_repeated_shutdown_request(self, monkeypatch):
        probe, _traces = _cleanup_probe(monkeypatch)
        state = _cleanup_native_loops(probe)
        state.cleanup.request()
        unrelated_event = state.event_type(SimpleNamespace())
        state.musicgen.handlers[0](unrelated_event)
        state.cleanup.request()
        assert unrelated_event.skipped is True
        assert state.cleanup.pending is state.musicgen
        assert state.musicgen.close_attempts == 1
        assert state.engines.close_attempts == 0
        state.drain()
        assert state.closed == ["MusicGen", "EngineSettings", "frame"]
        assert state.errors == []

    def test_cleanup_keeps_busy_modal_until_owned_worker_settles(self, monkeypatch):
        probe, _traces = _cleanup_probe(monkeypatch)
        state = _cleanup_native_loops(probe, busy=True)
        state.cleanup.request()
        state.cleanup.request()
        assert state.musicgen.close_attempts == 1
        assert state.engines.close_attempts == 0
        assert state.closed == state.queued == []
        assert state.cleanup.pending is state.musicgen
        state.musicgen.finish_worker()
        state.drain()
        assert state.closed == ["MusicGen", "EngineSettings", "frame"]
        assert state.errors == []

    def test_cleanup_close_failure_never_advances_to_outer_loop(self, monkeypatch):
        probe, traces = _cleanup_probe(monkeypatch)
        state = _cleanup_native_loops(probe, close_error=True)
        state.cleanup.request()
        state.cleanup.request()
        assert state.musicgen.close_attempts == 1
        assert state.engines.close_attempts == 0
        assert state.closed == state.queued == []
        assert state.cleanup.pending is state.musicgen
        assert len(state.errors) == 1 and "owned modal close failed" in state.errors[0]
        assert any(event == "cleanup-error" for event, _values in traces)
