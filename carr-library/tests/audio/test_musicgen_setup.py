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


def _cleanup_native_loops(probe, *, busy=False, close_error=False, deferred_destroy=False):
    """Model ShowModal return, scheduled top-level Destroy, and its later event."""
    queued, closed, errors, active, timers = [], [], [], [], []
    wx = SimpleNamespace(EVT_WINDOW_DESTROY=object())
    wx.CallAfter = lambda callback, *args: queued.append(lambda: callback(*args))
    wx.CallLater = lambda delay, callback: timers.append((delay, callback))
    wx.GetApp = lambda: SimpleNamespace(
        IsScheduledForDestruction=lambda window: window.scheduled and not window.deleted)

    class CleanupFrame:
        def GetParent(self):
            return None

        def GetHandle(self):
            return 401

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
            self.scheduled = False
            self.handlers, self.close_attempts = [], 0

        def GetParent(self):
            return self.parent

        def GetHandle(self):
            return 402 if self.name == "EngineSettings" else 502

        def GetTitle(self):
            return self.name

        def IsBeingDeleted(self):
            return self.deleted

        def IsModal(self):
            if self.deleted:
                raise RuntimeError("wrapped C/C++ object has been deleted")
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
            self.busy = False
            # MSW IsModal stays true until ShowModal's scoped state returns.
            queued.append(self.unwind_then_destroy)

        def unwind_then_destroy(self):
            assert active.pop() is self
            closed.append(self.name)
            self.modal, self.scheduled = False, True
            if not deferred_destroy:
                self.complete_destroy()

        def complete_destroy(self):
            self.deleted, self.scheduled = True, False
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
    native_windows = {window.GetHandle(): window for window in windows}

    class CleanupNativeWindows:
        def IsWindow(self, handle):
            window = native_windows.get(handle)
            return window is not None and not getattr(window, "deleted", False)

        def IsWindowEnabled(self, handle):
            return self.IsWindow(handle) and (not active or native_windows[handle] is active[-1])

        def GetWindow(self, handle, flag):
            assert flag == 4
            parent = native_windows[handle].GetParent()
            return parent.GetHandle() if parent is not None else 0

        def GetWindowThreadProcessId(self, handle, output):
            assert self.IsWindow(handle)
            output._obj.value = probe.os.getpid()
            return 17

    cleanup = probe.CleanupOwnedModals(wx, frame, frame.Close, errors.append)
    cleanup.native_user = CleanupNativeWindows()

    def drain():
        for _ in range(20):
            if not queued:
                return
            queued.pop(0)()
        raise AssertionError("Owned cleanup did not settle within its finite event sequence.")

    def tick_timers():
        current = list(timers)
        timers.clear()
        for delay, callback in current:
            assert delay == 50
            callback()

    return SimpleNamespace(cleanup=cleanup, wx=wx, frame=frame, engines=engines, musicgen=musicgen,
        queued=queued, closed=closed, errors=errors, active=active, event_type=CleanupEvent,
        drain=drain, timers=timers, tick_timers=tick_timers)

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


def _musicgen_native_picker_probe(*, folder=False):
    """Exercise the real picker helper with only the OS/UIA boundary controlled."""
    import ctypes
    import os

    module, controls, values, _, _, _ = _musicgen_window_probe([
        {"window": 10, "pid": os.getpid(), "title": "Native picker", "owner": 20},
        {"window": 20, "pid": os.getpid(), "title": "Owned parent", "enabled": False},
    ])
    module.wintypes = SimpleNamespace(WORD=ctypes.c_uint16, DWORD=ctypes.c_uint32,
                                     LONG=ctypes.c_int32, UINT=ctypes.c_uint32)
    controls.types.UIA_EditControlTypeId = 50004
    path = r"D:\Music Ω\selected-runtime.zip"
    state = dict(closed=False, foreground=10, pid=os.getpid(), owner_pid=os.getpid(), focus=True,
                 send_count=2, keep_open=False, caption="Folder:" if folder else "File name:")
    pattern = SimpleNamespace(CurrentIsReadOnly=False, CurrentValue=path)

    def set_value(value):
        pattern.CurrentValue = value

    pattern.SetValue = set_value

    class Field:
        CurrentProcessId = os.getpid()
        CurrentIsOffscreen = False
        CurrentIsEnabled = True
        CurrentHasKeyboardFocus = False

        @property
        def CurrentName(self):
            assert not state["closed"], "Do not read the filename control after native acceptance."
            return state["caption"]

        def SetFocus(self):
            self.CurrentHasKeyboardFocus = state["focus"]

    field = Field()
    window = SimpleNamespace(CurrentNativeWindowHandle=10, CurrentProcessId=os.getpid(),
                             CurrentIsOffscreen=False, CurrentIsEnabled=True, CurrentName="Native picker")

    def one(actual_window, kind, names, _label):
        assert actual_window is window and kind == 50004
        assert state["caption"] in names
        return field

    def pid(handle, destination):
        ctypes.cast(destination, ctypes.POINTER(ctypes.c_uint32))[0] = state["owner_pid"] if handle == 20 else state["pid"]
        return 1

    packets, unicode_packets = [], []

    def send_input(count, events, size):
        if events[0].payload.keyboard.flags == 0x0004:
            assert count == len(events) and count % 2 == 0 and size == 40
            keyboard = [(event.kind, event.payload.keyboard.vk, event.payload.keyboard.scan,
                         event.payload.keyboard.flags) for event in events]
            assert all(down[:3] == up[:3] and down[:2] == (1, 0)
                       and (down[3], up[3]) == (0x0004, 0x0006)
                       for down, up in zip(keyboard[::2], keyboard[1::2]))
            unicode_packets.append(keyboard)
            typed = b"".join(row[2].to_bytes(2, "little") for row in keyboard[::2]).decode("utf-16-le")
            pattern.CurrentValue += typed
            state["dialog_filename"] = pattern.CurrentValue
            return count
        assert count == 2 and size == 40
        packets.append([(event.kind, event.payload.keyboard.vk, event.payload.keyboard.flags)
                        for event in events])
        if state["send_count"] == 2 and not state["keep_open"]:
            state["accepted_filename"] = state.get("dialog_filename", "music.wav")
            state["closed"] = True
        return state["send_count"]

    controls.window = lambda title: window
    controls.one = one
    controls.ready_path_field = lambda actual_window, names, _metadata: controls.one(
        actual_window, controls.types.UIA_EditControlTypeId, names, "native Windows path field")
    controls.pattern = lambda _field, name: pattern if name == "Value" else None
    controls.controls = Mock(side_effect=AssertionError("Do not require a UIA Button in a native file picker."))
    controls.user.IsWindowVisible = lambda handle: handle == 20 or (handle == 10 and not state["closed"])
    controls.user.IsWindowEnabled = lambda handle: handle == 10
    controls.user.SetForegroundWindow = lambda handle: handle == 10
    controls.user.GetForegroundWindow = lambda: state["foreground"]
    controls.user.GetWindowThreadProcessId = pid
    controls.user.SendInput = Mock(side_effect=send_input)
    return SimpleNamespace(module=module, controls=controls, window=window, field=field,
                           pattern=pattern, path=path, state=state, packets=packets, values=values,
                           unicode_packets=unicode_packets)


@pytest.mark.parametrize("save", (False, True), ids=("open", "save"))
def test_musicgen_native_file_picker_uses_real_default_key_and_waits_for_close(save):
    import os

    fixture = _musicgen_native_picker_probe()
    fixture.controls.picker("Native picker", fixture.path, save=save)
    assert fixture.packets == [[(1, 0x0D, 0), (1, 0x0D, 2)]]
    assert fixture.state["closed"] is True
    assert fixture.controls.active_picker is None
    fixture.controls.controls.assert_not_called()
    assert fixture.controls.actions[-1] == {
        "action": "native-return-file-picker", "name": "File name:", "value": fixture.path,
        "process_id": os.getpid(), "window": 10,
    }


@pytest.mark.parametrize("boundary", (
    "foreign-field", "changed-path", "missing-focus", "foreign-foreground",
    "different-owned-window", "partial-input",
))
def test_musicgen_native_file_picker_keeps_owner_value_focus_and_input_guards(boundary):
    import os

    fixture = _musicgen_native_picker_probe()
    if boundary == "foreign-field":
        fixture.field.CurrentProcessId = os.getpid() + 1000
    elif boundary == "changed-path":
        fixture.pattern.CurrentValue = fixture.path + ".unreviewed"
    elif boundary == "missing-focus":
        fixture.state["focus"] = False
    elif boundary == "foreign-foreground":
        fixture.state["pid"] = os.getpid() + 1000
    elif boundary == "different-owned-window":
        fixture.state["foreground"] = 11
    elif boundary == "partial-input":
        fixture.state["send_count"] = 1
    with pytest.raises(AssertionError):
        fixture.controls.accept_file_picker(fixture.window, fixture.field, fixture.path)
    assert fixture.controls.user.SendInput.call_count == (1 if boundary == "partial-input" else 0)
    assert fixture.controls.actions == []
    assert fixture.state["closed"] is False


def test_musicgen_native_file_picker_retains_active_identity_if_dialog_stays_open():
    import os

    fixture = _musicgen_native_picker_probe()
    fixture.state["keep_open"] = True
    with pytest.raises(TimeoutError, match="closed actual native picker"):
        fixture.controls.picker("Native picker", fixture.path)
    assert fixture.packets == [[(1, 0x0D, 0), (1, 0x0D, 2)]]
    assert fixture.controls.active_picker == {
        "window": 10, "process_id": os.getpid(), "title": "Native picker", "owner_window": 20,
    }
    assert fixture.state["closed"] is False


def test_musicgen_native_folder_picker_preserves_existing_selection_action():
    fixture = _musicgen_native_picker_probe(folder=True)

    def select(actual_window, names):
        assert actual_window is fixture.window
        assert names == ("Select Folder", "Select folder")
        fixture.state["closed"] = True

    fixture.controls.button = Mock(side_effect=select)
    fixture.controls.accept_file_picker = Mock(side_effect=AssertionError("Folder action must remain explicit."))
    fixture.controls.picker("Native picker", fixture.path, folder=True)
    fixture.controls.button.assert_called_once()
    fixture.controls.accept_file_picker.assert_not_called()
    fixture.controls.user.SendInput.assert_not_called()
    assert fixture.controls.active_picker is None


def test_musicgen_native_picker_tracks_owned_identity_before_path_lookup():
    import os

    fixture = _musicgen_native_picker_probe()
    fixture.controls.one = Mock(side_effect=LookupError("missing filename field"))
    with pytest.raises(LookupError, match="missing filename field"):
        fixture.controls.picker("Native picker", fixture.path)
    assert fixture.controls.active_picker == {
        "window": 10, "process_id": os.getpid(), "title": "Native picker", "owner_window": 20,
    }
    fixture.controls.user.SendInput.assert_not_called()


@pytest.mark.parametrize("boundary", ("wrong-native-title", "missing-owner", "foreign-owner"))
def test_musicgen_native_picker_registration_refuses_changed_native_identity(boundary):
    import os

    fixture = _musicgen_native_picker_probe()
    if boundary == "wrong-native-title":
        fixture.values[10]["title"] = "A different dialog"
    elif boundary == "missing-owner":
        fixture.values[10]["owner"] = 0
    elif boundary == "foreign-owner":
        fixture.state["owner_pid"] = os.getpid() + 1000
    with pytest.raises(AssertionError):
        fixture.controls.track_picker(fixture.window, "Native picker")
    assert getattr(fixture.controls, "active_picker", None) is None
    fixture.controls.user.SendInput.assert_not_called()


def _cleanup_with_native_picker(probe, monkeypatch):
    """A native common dialog suspends the deepest wx loop until Cancel returns."""
    import threading

    state = _cleanup_native_loops(probe)
    captured = {"window": 501, "process_id": probe.os.getpid(),
                "title": "Owned native file picker", "owner_window": 502}
    observer = SimpleNamespace(active_picker=captured, api=None, stop=threading.Event())
    observer.stop.set()  # Failure cleanup must not use the cancelled UIA until().
    clock = [100.0]
    monkeypatch.setattr(probe, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    state.wx.CallLater = lambda milliseconds, callback: state.queued.append(callback)
    native_loop = object()
    state.active.append(native_loop)
    closed = []

    class NativePickerUser:
        exists = visible = enabled = True
        owner_enabled = False
        process_id = captured["process_id"]
        owner_process_id = captured["process_id"]
        title, owner = captured["title"], captured["owner_window"]
        post_result = True

        def IsWindow(self, handle):
            return self.exists if handle == captured["window"] else parent_windows.IsWindow(handle)

        def IsWindowVisible(self, handle):
            assert handle == captured["window"]
            return self.visible

        def IsWindowEnabled(self, handle):
            if handle == captured["window"]:
                return self.enabled
            if handle == captured["owner_window"]:
                return self.owner_enabled
            return parent_windows.IsWindowEnabled(handle)

        def GetWindowThreadProcessId(self, handle, output):
            if handle not in (captured["window"], captured["owner_window"]):
                return parent_windows.GetWindowThreadProcessId(handle, output)
            output._obj.value = (self.process_id if handle == captured["window"]
                                 else self.owner_process_id)
            return 17

        def GetWindowTextW(self, handle, output, capacity):
            assert handle == captured["window"] and capacity == 513
            output.value = self.title
            return len(self.title)

        def GetWindow(self, handle, flag):
            assert flag == 4
            return self.owner if handle == captured["window"] else parent_windows.GetWindow(handle, flag)

        def PostMessageW(self, handle, message, first, second):
            closed.append((handle, message, first, second))
            if self.post_result:
                state.queued.append(self.dismiss)
            return self.post_result

        def dismiss(self):
            self.exists = self.visible = False
            # The HWND vanished; the native ShowModal has not returned yet.
            state.queued.append(self.unwind)

        def unwind(self):
            assert state.active.pop() is native_loop
            self.owner_enabled = True
            state.closed.append("native-picker")

    user = NativePickerUser()
    parent_windows = state.cleanup.native_user
    cleanup = probe.CleanupOwnedModals(state.wx, state.frame, state.frame.Close,
        state.errors.append, native_picker=lambda: observer.active_picker)
    cleanup.native_user = user
    state.cleanup = cleanup
    return SimpleNamespace(state=state, user=user, observer=observer, captured=captured,
                           clock=clock, posted=closed, native_loop=native_loop)


def test_cleanup_native_picker_precedes_wx_parent_even_after_observer_stop(monkeypatch):
    probe, traces = _cleanup_probe(monkeypatch)
    case = _cleanup_with_native_picker(probe, monkeypatch)
    state = case.state
    state.errors.append("Original native action failure")
    state.cleanup.request()
    state.cleanup.request()
    assert case.observer.stop.is_set() and case.observer.api is None
    assert case.posted == [(501, 0x0010, 0, 0)]
    assert state.musicgen.close_attempts == state.engines.close_attempts == 0
    state.queued.pop(0)()  # Native HWND disappears; parent remains suspended.
    state.queued.pop(0)()  # The readiness poll must wait for native loop unwind.
    assert state.active[-1] is case.native_loop
    assert state.musicgen.close_attempts == 0
    state.queued.pop(0)()  # Actual native ShowModal returns and enables its owner.
    assert state.closed == ["native-picker"]
    assert state.musicgen.close_attempts == 0
    state.drain()
    assert state.closed == ["native-picker", "MusicGen", "EngineSettings", "frame"]
    assert state.errors == ["Original native action failure"]
    assert state.cleanup.finished is True and state.cleanup.native_pending is None
    assert case.observer.active_picker == case.captured  # Retained plain metadata is enough.
    assert len(case.posted) == 1
    assert any(event == "cleanup-native-picker-settled" for event, _values in traces)


@pytest.mark.parametrize("boundary", ["foreign-process", "rebound-title", "rebound-owner",
    "foreign-owner", "suspended-picker", "post-refused"])
def test_cleanup_native_picker_refusal_never_closes_outer_loop(monkeypatch, boundary):
    probe, _traces = _cleanup_probe(monkeypatch)
    case = _cleanup_with_native_picker(probe, monkeypatch)
    if boundary == "foreign-process":
        case.user.process_id += 1
    elif boundary == "rebound-title":
        case.user.title = "Another native window"
    elif boundary == "rebound-owner":
        case.user.owner += 1
    elif boundary == "foreign-owner":
        case.user.owner_process_id += 1
    elif boundary == "suspended-picker":
        case.user.enabled = False
    else:
        case.user.post_result = False
    case.state.cleanup.request()
    case.state.cleanup.request()
    assert case.state.cleanup.native_failed is True
    assert len(case.state.errors) == 1
    assert case.state.musicgen.close_attempts == case.state.engines.close_attempts == 0
    assert case.state.closed == case.state.queued == []
    assert case.posted == ([(501, 0x0010, 0, 0)] if boundary == "post-refused" else [])


def test_cleanup_native_picker_deadline_cannot_advance_suspended_parent(monkeypatch):
    probe, _traces = _cleanup_probe(monkeypatch)
    case = _cleanup_with_native_picker(probe, monkeypatch)
    case.state.cleanup.request()
    assert case.state.cleanup.native_deadline == 145.0
    case.clock[0] = 145.0
    case.state.cleanup.request()
    assert case.state.cleanup.native_failed is True
    assert len(case.state.errors) == 1 and "45-second allowance" in case.state.errors[0]
    assert case.posted == [(501, 0x0010, 0, 0)]
    assert case.state.musicgen.close_attempts == case.state.engines.close_attempts == 0
    assert case.state.active[-1] is case.native_loop


def test_cleanup_advances_after_actual_showmodal_return_and_scheduled_destroy(monkeypatch):
    probe, traces = _cleanup_probe(monkeypatch)
    state = _cleanup_native_loops(probe, deferred_destroy=True)
    state.cleanup.request()
    state.tick_timers()  # EndModal alone is not ShowModal return/finally Destroy.
    assert state.cleanup.pending is state.musicgen
    assert state.musicgen.IsModal() is True
    assert state.musicgen.scheduled is False
    assert state.engines.close_attempts == 0
    state.queued.pop(0)()  # ShowModal returns; finally schedules, but does not destroy.
    assert state.musicgen.scheduled and not state.musicgen.IsModal()
    assert state.musicgen.IsBeingDeleted() is False
    state.tick_timers()
    assert state.cleanup.pending is None
    assert state.engines.close_attempts == 0  # Parent close belongs to the next event turn.
    state.drain()
    assert state.cleanup.pending is state.engines
    assert state.engines.scheduled and state.engines.IsBeingDeleted() is False
    state.tick_timers()
    state.drain()
    assert state.closed == ["MusicGen", "EngineSettings", "frame"]
    assert state.errors == [] and state.cleanup.finished is True
    settled = [values for event, values in traces if event == "cleanup-modal-settled"]
    assert [value["destruction"] for value in settled] == ["scheduled", "scheduled"]


def test_cleanup_late_inner_destroy_and_timer_cannot_clear_busy_outer(monkeypatch):
    probe, _traces = _cleanup_probe(monkeypatch)
    state = _cleanup_native_loops(probe, deferred_destroy=True)
    state.engines.busy = True
    state.cleanup.request()
    late_inner_poll = state.timers[-1][1]
    state.queued.pop(0)()
    state.tick_timers()
    state.drain()  # The outer Close is vetoed until its own worker settles.
    assert state.cleanup.pending is state.engines
    assert state.engines.close_attempts == 1
    assert state.closed == ["MusicGen"]
    state.musicgen.complete_destroy()  # Delayed inner event arrives after outer became pending.
    late_inner_poll()
    assert state.cleanup.pending is state.engines
    assert state.engines.close_attempts == 1
    assert state.closed == ["MusicGen"] and state.queued == []
    state.engines.finish_worker()
    state.drain()
    state.tick_timers()
    state.drain()
    assert state.closed == ["MusicGen", "EngineSettings", "frame"]
    assert state.errors == [] and state.cleanup.finished is True


@pytest.mark.parametrize("boundary", ("still-modal", "disabled-owner"))
def test_cleanup_scheduled_destroy_requires_modal_return_and_enabled_owner(monkeypatch, boundary):
    probe, _traces = _cleanup_probe(monkeypatch)
    state = _cleanup_native_loops(probe, deferred_destroy=True)
    state.cleanup.request()
    user = state.cleanup.native_user
    original_enabled = user.IsWindowEnabled
    if boundary == "still-modal":
        state.musicgen.scheduled = True  # A Destroy request cannot release an active ShowModal.
        assert state.musicgen.IsModal() is True
    else:
        state.queued.pop(0)()
        owner = state.engines.GetHandle()
        monkeypatch.setattr(user, "IsWindowEnabled",
            lambda handle: False if handle == owner else original_enabled(handle))
        assert state.musicgen.scheduled and not state.musicgen.IsModal()
    state.tick_timers()
    assert state.cleanup.pending is state.musicgen
    assert state.engines.close_attempts == 0 and state.errors == []
    if boundary == "still-modal":
        state.queued.pop(0)()
    else:
        monkeypatch.setattr(user, "IsWindowEnabled", original_enabled)
    state.tick_timers()
    state.drain()
    state.tick_timers()
    state.drain()
    assert state.closed == ["MusicGen", "EngineSettings", "frame"]
    assert state.cleanup.finished is True and state.errors == []


def test_cleanup_live_native_window_does_not_turn_readiness_error_into_destruction(monkeypatch):
    probe, _traces = _cleanup_probe(monkeypatch)
    state = _cleanup_native_loops(probe, deferred_destroy=True)
    state.cleanup.request()
    state.queued.pop(0)()
    assert state.musicgen.scheduled
    assert state.cleanup.native_user.IsWindow(state.musicgen.GetHandle())

    def broken_modal_query():
        raise RuntimeError("Readiness query failed while the native window is alive.")

    monkeypatch.setattr(state.musicgen, "IsModal", broken_modal_query)
    state.tick_timers()
    assert state.cleanup.pending is state.musicgen
    assert state.engines.close_attempts == 0
    assert state.closed == ["MusicGen"]
    assert len(state.errors) == 1 and "Readiness query failed" in state.errors[0]
    assert state.cleanup.finished is False


def test_periodic_traceback_uses_real_python_thread_and_direct_all_thread_dumps(tmp_path, monkeypatch):
    probe, traces = _cleanup_probe(monkeypatch)
    threading = probe.threading
    original_dump = probe.faulthandler.dump_traceback
    calls, ready, release = [], threading.Event(), threading.Event()

    def forbidden_native_timer(*args, **kwargs):
        raise AssertionError("The asynchronous C watchdog must not be armed or cancelled.")

    def direct_dump(*, file, all_threads):
        calls.append((threading.current_thread(), all_threads))
        original_dump(file=file, all_threads=all_threads)

    monkeypatch.setattr(probe, "faulthandler", SimpleNamespace(
        dump_traceback=direct_dump, dump_traceback_later=forbidden_native_timer,
        cancel_dump_traceback_later=forbidden_native_timer))

    def known_waiting_worker():
        ready.set()
        release.wait(5)

    worker = threading.Thread(target=known_waiting_worker, name="diagnostic-contract-worker", daemon=True)
    worker.start()
    target = tmp_path / "thread-traces.log"
    try:
        assert ready.wait(2)
        with target.open("wb") as stream:
            watcher = probe.PeriodicTraceback(interval=0.01, dump_limit=2, file=stream)
            try:
                watcher.thread.join(timeout=2)
                assert not watcher.thread.is_alive()  # The actual dump cap terminates the watcher.
            finally:
                watcher.close()
        assert calls == [(watcher.thread, True), (watcher.thread, True)]
        assert watcher.thread is not threading.current_thread()
        text = target.read_text(encoding="ascii")
        assert text.count("in known_waiting_worker") == 2
        assert "in test_periodic_traceback_uses_real_python_thread_and_direct_all_thread_dumps" in text
        assert [values["dump"] for event, values in traces
                if event == "traceback-watchdog-dump-complete"] == [1, 2]
        assert watcher.errors == []
    finally:
        release.set()
        worker.join(timeout=2)
        assert not worker.is_alive()


def test_periodic_traceback_stop_interrupts_original_cadence_without_a_dump(monkeypatch):
    probe, traces = _cleanup_probe(monkeypatch)

    def forbidden_dump(*args, **kwargs):
        raise AssertionError("A cancelled waiting watcher must not dump or arm a native timer.")

    monkeypatch.setattr(probe, "faulthandler", SimpleNamespace(
        dump_traceback=forbidden_dump, dump_traceback_later=forbidden_dump,
        cancel_dump_traceback_later=forbidden_dump))
    watcher = probe.PeriodicTraceback()
    assert watcher.interval == 120 and watcher.dump_limit == 20
    assert watcher.thread.ident is not None and watcher.thread.daemon
    watcher.close()
    watcher.close()  # Repeated cleanup never starts or retains another thread.
    assert watcher.stop_event.is_set() and not watcher.thread.is_alive()
    assert watcher.errors == []
    assert [event for event, _values in traces] == [
        "traceback-watchdog-cancelled", "traceback-watchdog-cancelled"]


def test_periodic_traceback_close_joins_an_in_progress_real_dump(tmp_path, monkeypatch):
    probe, traces = _cleanup_probe(monkeypatch)
    threading = probe.threading
    entered, release, closed = threading.Event(), threading.Event(), threading.Event()
    close_errors = []
    target = tmp_path / "held-thread-trace.log"
    with target.open("wb") as stream:
        class HeldDestination:
            def fileno(self):
                entered.set()
                assert release.wait(5), "The test must release the retained diagnostic destination."
                return stream.fileno()

            def flush(self):
                stream.flush()

        watcher = probe.PeriodicTraceback(interval=0.01, dump_limit=2, file=HeldDestination())

        def close_watcher():
            try:
                watcher.close()
            except BaseException as error:
                close_errors.append(error)
            finally:
                closed.set()

        closer = threading.Thread(target=close_watcher, name="diagnostic-contract-close", daemon=True)
        try:
            assert entered.wait(2)  # Entered by the actual faulthandler.dump_traceback call.
            closer.start()
            assert watcher.stop_event.wait(2)
            assert not closed.is_set() and watcher.thread.is_alive()
            release.set()
            assert closed.wait(2)
            closer.join(timeout=2)
            assert not closer.is_alive() and not watcher.thread.is_alive()
            assert close_errors == [] and watcher.errors == []
        finally:
            release.set()
            if closer.ident is not None:
                closer.join(timeout=2)
            watcher.close()
    assert target.read_bytes()  # The real all-thread dump completed before close returned.
    assert [values["dump"] for event, values in traces
            if event == "traceback-watchdog-dump-complete"] == [1]


def test_periodic_traceback_retains_real_dump_error_and_fails_clean_shutdown(monkeypatch):
    probe, traces = _cleanup_probe(monkeypatch)

    class FailedDestination:
        def fileno(self):
            raise OSError("Owned diagnostic descriptor unavailable")

    watcher = probe.PeriodicTraceback(interval=0.01, dump_limit=2, file=FailedDestination())
    watcher.thread.join(timeout=2)
    assert not watcher.thread.is_alive()
    with pytest.raises(AssertionError, match="Owned diagnostic descriptor unavailable"):
        watcher.close()
    assert watcher.stop_event.is_set()
    assert len(watcher.errors) == 1 and "OSError" in watcher.errors[0]
    assert [event for event, _values in traces] == [
        "traceback-watchdog-dump-begin", "traceback-watchdog-error"]


def _musicgen_caption_controls(captions):
    import os
    _probe, controls, _, _, _, _ = _musicgen_window_probe([])
    controls.types.UIA_ButtonControlTypeId = 50000
    controls.types.UIA_EditControlTypeId = 50004
    rows = [SimpleNamespace(CurrentName=name, CurrentAutomationId=str(index),
        CurrentProcessId=os.getpid(), CurrentIsOffscreen=False, CurrentIsEnabled=True)
        for index, name in enumerate(captions)]

    def native_controls(_window, kind, names=None):
        assert kind in (50000, 50004)
        return [row for row in rows if names is None or row.CurrentName in names]

    controls.controls = native_controls
    return controls, rows


@pytest.mark.parametrize("native_caption,requested_caption", [
    ("Вибрати ZIP і встановити… (I)", "Вибрати ZIP і встановити…"),
    ("Вибрати ZIP і встановити… (&I)", "Вибрати ZIP і встановити…"),
    ("Choose ZIP and install... (I)", "Choose ZIP and &install..."),
    ("Choose ZIP and install...", "Choose ZIP and &install..."),
])
def test_musicgen_setup_readiness_matches_native_button_mnemonic(native_caption, requested_caption):
    controls, rows = _musicgen_caption_controls([native_caption])
    window = object()
    assert controls.matching_buttons(window, (requested_caption,)) == rows
    assert controls.ready_button(window, (requested_caption,), "settled setup button") is rows[0]
    assert rows[0].CurrentName == native_caption
    assert controls.actions == []  # Readiness never activates the install action again.


def test_musicgen_setup_readiness_waits_for_enabled_native_button():
    controls, rows = _musicgen_caption_controls(["Вибрати ZIP і встановити… (I)"])
    rows[0].CurrentIsEnabled = False
    names = ("Вибрати ZIP і встановити…",)
    assert controls.ready_button(object(), names, "settled setup button") is None
    rows[0].CurrentIsEnabled = True
    assert controls.ready_button(object(), names, "settled setup button") is rows[0]
    assert controls.actions == []


@pytest.mark.parametrize("captions", [[], ["Choose ZIP and install...", "Choose ZIP and install... (I)"]])
def test_musicgen_setup_readiness_rejects_missing_or_ambiguous_button(captions):
    controls, _rows = _musicgen_caption_controls(captions)
    with pytest.raises(AssertionError, match="Expected exactly one settled setup button"):
        controls.ready_button(object(), ("Choose ZIP and install...",), "settled setup button")
    assert controls.actions == []


@pytest.mark.parametrize("boundary", ["foreign-process", "offscreen"])
def test_musicgen_setup_readiness_keeps_owned_visible_control_guards(boundary):
    controls, rows = _musicgen_caption_controls(["Choose ZIP and install... (I)"])
    if boundary == "foreign-process":
        rows[0].CurrentProcessId += 1
        message = "outside the owned application"
    else:
        rows[0].CurrentIsOffscreen = True
        message = "not visible"
    with pytest.raises(AssertionError, match=message):
        controls.ready_button(object(), ("Choose ZIP and install...",), "settled setup button")
    assert controls.actions == []


def test_musicgen_native_button_matching_never_normalizes_profile_field_names():
    controls, rows = _musicgen_caption_controls(["Music (I)"])
    with pytest.raises(AssertionError, match="Expected exactly one profile name"):
        controls.one(object(), controls.types.UIA_EditControlTypeId, ("Music",), "profile name")
    assert controls.one(object(), controls.types.UIA_EditControlTypeId,
                        ("Music (I)",), "profile name") is rows[0]
    assert rows[0].CurrentName == "Music (I)" and controls.actions == []


@pytest.mark.parametrize("path", [
    r"D:\target\relocated-musicgen.wav",
    r"D:\Київ Ω 🎵\новий.wav",
], ids=("ascii-path", "utf16-surrogate-path"))
def test_musicgen_save_replaces_prefilled_filename_through_native_keyboard(path):
    fixture = _musicgen_native_picker_probe()
    fixture.state["dialog_filename"] = "music.wav"
    fixture.pattern.CurrentValue = "music.wav"
    values = []
    original_set = fixture.pattern.SetValue

    def set_value(value):
        values.append(value)
        original_set(value)  # UIA Value alone does not update the dialog's filename state.

    fixture.pattern.SetValue = set_value
    fixture.controls.picker("Native picker", path, save=True)
    assert values == [path, ""]
    assert fixture.state["accepted_filename"] == path
    assert fixture.state["closed"] is True and fixture.controls.active_picker is None
    assert len(fixture.unicode_packets) == 1
    packets = fixture.unicode_packets[0]
    assert len(packets) == len(path.encode("utf-16-le"))
    units = [packet[2] for packet in packets[::2]]
    assert b"".join(unit.to_bytes(2, "little") for unit in units).decode("utf-16-le") == path
    assert all(packet[0:2] == (1, 0) for packet in packets)
    assert [packet[3] for packet in packets] == [0x0004, 0x0006] * len(units)
    assert fixture.packets == [[(1, 0x0D, 0), (1, 0x0D, 2)]]
    assert fixture.controls.user.SendInput.call_count == 2
    entry = next(action for action in fixture.controls.actions
                 if action["action"] == "native-unicode-save-filename")
    assert entry["value"] == path and entry["input_events"] == 2 * entry["utf16_units"]
    assert fixture.controls.actions[-1]["action"] == "native-return-file-picker"


@pytest.mark.parametrize("boundary", (
    "foreign-field", "foreign-window", "read-only", "disabled-field",
    "missing-focus", "foreign-foreground", "different-owned-window",
))
def test_musicgen_save_rechecks_owned_target_after_clearing_before_unicode_input(boundary):
    import os

    fixture = _musicgen_native_picker_probe()
    original_set = fixture.pattern.SetValue

    def set_value(value):
        original_set(value)
        if value != "":
            return
        if boundary == "foreign-field":
            fixture.field.CurrentProcessId = os.getpid() + 1000
        elif boundary == "foreign-window":
            fixture.window.CurrentProcessId = os.getpid() + 1000
        elif boundary == "read-only":
            fixture.pattern.CurrentIsReadOnly = True
        elif boundary == "disabled-field":
            fixture.field.CurrentIsEnabled = False
        elif boundary == "missing-focus":
            fixture.field.CurrentHasKeyboardFocus = False
        elif boundary == "foreign-foreground":
            fixture.state["pid"] = os.getpid() + 1000
        else:
            fixture.state["foreground"] = 11

    fixture.pattern.SetValue = set_value
    with pytest.raises(AssertionError):
        fixture.controls.picker("Native picker", fixture.path, save=True)
    fixture.controls.user.SendInput.assert_not_called()
    assert fixture.unicode_packets == fixture.packets == []
    assert fixture.controls.active_picker["window"] == 10 and not fixture.state["closed"]


@pytest.mark.parametrize("partial", (False, True), ids=("no-input", "partial-input"))
def test_musicgen_save_refuses_incomplete_unicode_batch_without_enter(partial):
    fixture = _musicgen_native_picker_probe()

    def incomplete(count, events, size):
        assert size == 40 and count == len(fixture.path.encode("utf-16-le"))
        assert all(event.payload.keyboard.vk == 0 for event in events)
        return count - 1 if partial else 0

    fixture.controls.user.SendInput.side_effect = incomplete
    with pytest.raises(AssertionError, match="every Unicode keyboard event"):
        fixture.controls.picker("Native picker", fixture.path, save=True)
    assert fixture.controls.user.SendInput.call_count == 1
    assert fixture.packets == [] and not fixture.state["closed"]
    assert fixture.controls.active_picker["window"] == 10
    assert not any(action["action"] == "native-return-file-picker" for action in fixture.controls.actions)


def test_musicgen_save_refuses_uncleared_filename_before_unicode_input():
    fixture = _musicgen_native_picker_probe()
    original_set = fixture.pattern.SetValue
    fixture.pattern.SetValue = lambda value: original_set(value) if value else None
    with pytest.raises(AssertionError, match="did not retain its entered value"):
        fixture.controls.picker("Native picker", fixture.path, save=True)
    fixture.controls.user.SendInput.assert_not_called()
    assert fixture.pattern.CurrentValue == fixture.path
    assert fixture.controls.active_picker["window"] == 10 and not fixture.state["closed"]


@pytest.mark.parametrize("boundary", ("incomplete-value", "lost-focus"))
def test_musicgen_save_waits_for_exact_committed_text_under_same_focus_guard(boundary):
    fixture = _musicgen_native_picker_probe()
    original_send = fixture.controls.user.SendInput.side_effect

    def changed_after_input(count, events, size):
        result = original_send(count, events, size)
        if boundary == "incomplete-value":
            fixture.pattern.CurrentValue = fixture.path[:-1]
        else:
            fixture.field.CurrentHasKeyboardFocus = False
        return result

    fixture.controls.user.SendInput.side_effect = changed_after_input
    expected_error = TimeoutError if boundary == "incomplete-value" else AssertionError
    with pytest.raises(expected_error):
        fixture.controls.picker("Native picker", fixture.path, save=True)
    assert len(fixture.unicode_packets) == 1 and fixture.packets == []
    assert fixture.controls.user.SendInput.call_count == 1
    assert fixture.controls.active_picker["window"] == 10 and not fixture.state["closed"]


def test_musicgen_open_does_not_use_save_filename_clear_or_unicode_input():
    fixture = _musicgen_native_picker_probe()
    original_set = fixture.pattern.SetValue
    fixture.pattern.SetValue = Mock(side_effect=original_set)
    fixture.controls.picker("Native picker", fixture.path)
    fixture.pattern.SetValue.assert_called_once_with(fixture.path)
    assert fixture.unicode_packets == []
    assert fixture.packets == [[(1, 0x0D, 0), (1, 0x0D, 2)]]
    assert fixture.controls.user.SendInput.call_count == 1


def _musicgen_launch_observer(tmp_path, monkeypatch):
    probe, traces = _cleanup_probe(monkeypatch)
    root = tmp_path / "relocated-component"
    executable = root / "runtime/python.exe"
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"fixture identity; the mock delegate never executes this file")
    worker = "print('worker fixture')"
    command = [str(executable), "-I", "-B", "-u", "-c", worker]
    process = SimpleNamespace(pid=31415)
    delegate = Mock(return_value=process)
    engines = SimpleNamespace(start_owned_process=delegate)
    observer = probe.MusicGenLaunchObserver(engines, lambda: (executable, worker))
    options = dict(cwd=root, env={"HF_HUB_OFFLINE": "1", "retained": "literal"},
                   stdin_file=object(), stdout=object(), stderr=object())
    return SimpleNamespace(probe=probe, traces=traces, root=root, executable=executable,
        worker=worker, command=command, process=process, delegate=delegate,
        engines=engines, observer=observer, options=options)


def test_musicgen_launch_observer_returns_exact_owner_and_preserves_argument_objects(tmp_path, monkeypatch):
    fixture = _musicgen_launch_observer(tmp_path, monkeypatch)
    try:
        returned = fixture.engines.start_owned_process(fixture.command, **fixture.options)
        assert returned is fixture.process
        fixture.delegate.assert_called_once()
        args, kwargs = fixture.delegate.call_args
        assert args == (fixture.command,) and args[0] is fixture.command
        assert set(kwargs) == set(fixture.options)
        assert all(kwargs[key] is value for key, value in fixture.options.items())
        report = {}
        fixture.observer.verify(report)
        assert report["worker_launch_count"] == 1 and report["worker_launch_errors"] == []
        assert report["worker_launches"] == [{"executable": str(fixture.executable),
            "cwd": str(fixture.root), "worker_sha256": hashlib.sha256(fixture.worker.encode()).hexdigest(),
            "pid": fixture.process.pid}]
        assert report["worker_launch_route"] == "carr_library.audio.engines.start_owned_process"
        assert fixture.traces == [("musicgen-worker-launches-observed", {"count": 1, "errors": 0})]
    finally:
        fixture.observer.close()
    assert fixture.engines.start_owned_process is fixture.delegate
    fixture.observer.close()  # An already-restored observer cannot replace a later alias.
    assert fixture.engines.start_owned_process is fixture.delegate


def test_musicgen_launch_observer_leaves_other_engine_commands_transparent(tmp_path, monkeypatch):
    fixture = _musicgen_launch_observer(tmp_path, monkeypatch)
    command, extra = [str(tmp_path / "ffmpeg.exe"), "-version"], object()
    try:
        returned = fixture.engines.start_owned_process(command, extra, unrelated=extra)
        assert returned is fixture.process
        args, kwargs = fixture.delegate.call_args
        assert args[0] is command and args[1] is extra and kwargs["unrelated"] is extra
        assert fixture.observer.launches == fixture.observer.errors == []
    finally:
        fixture.observer.close()


@pytest.mark.parametrize("boundary", (
    "isolated-argv", "different-worker", "foreign-executable", "missing-executable",
    "builder-cwd", "offline-missing", "offline-disabled", "pythonpath",
))
def test_musicgen_launch_observer_refuses_changed_worker_before_delegate(tmp_path, monkeypatch, boundary):
    fixture = _musicgen_launch_observer(tmp_path, monkeypatch)
    if boundary == "isolated-argv":
        fixture.command.remove("-I")
    elif boundary == "different-worker":
        fixture.command[-1] += "\nprint('different')"
    elif boundary == "foreign-executable":
        fixture.command[0] = str(tmp_path / "foreign-python.exe")
    elif boundary == "missing-executable":
        fixture.executable.unlink()
    elif boundary == "builder-cwd":
        fixture.options["cwd"] = tmp_path
    elif boundary == "offline-missing":
        fixture.options["env"] = None
    elif boundary == "offline-disabled":
        fixture.options["env"]["HF_HUB_OFFLINE"] = "0"
    else:
        fixture.options["env"]["PYTHONPATH"] = str(tmp_path)
    try:
        with pytest.raises((AssertionError, FileNotFoundError)):
            fixture.engines.start_owned_process(fixture.command, **fixture.options)
        fixture.delegate.assert_not_called()
        assert fixture.observer.launches == [] and len(fixture.observer.errors) == 1
        report = {}
        with pytest.raises(AssertionError, match="observation failed"):
            fixture.observer.verify(report)
        assert report["worker_launch_count"] == 0 and len(report["worker_launch_errors"]) == 1
    finally:
        fixture.observer.close()


def test_musicgen_launch_observer_propagates_delegate_failure_without_inventing_launch(tmp_path, monkeypatch):
    fixture = _musicgen_launch_observer(tmp_path, monkeypatch)
    failure = OSError("native creation refused")
    fixture.delegate.side_effect = failure
    try:
        with pytest.raises(OSError) as caught:
            fixture.engines.start_owned_process(fixture.command, **fixture.options)
        assert caught.value is failure
        fixture.delegate.assert_called_once()
        assert fixture.observer.launches == fixture.observer.errors == []
    finally:
        fixture.observer.close()
    assert fixture.engines.start_owned_process is fixture.delegate


@pytest.mark.parametrize("pid", (0, True, "31415"), ids=("zero", "boolean", "text"))
def test_musicgen_launch_observer_defers_invalid_pid_until_owner_is_returned(tmp_path, monkeypatch, pid):
    fixture = _musicgen_launch_observer(tmp_path, monkeypatch)
    fixture.process.pid = pid
    try:
        assert fixture.engines.start_owned_process(fixture.command, **fixture.options) is fixture.process
        assert len(fixture.observer.launches) == len(fixture.observer.errors) == 1
        assert fixture.observer.launches[0]["pid"] is None
        report = {}
        with pytest.raises(AssertionError, match="positive process ID"):
            fixture.observer.verify(report)
        assert report["worker_launch_count"] == 1 and report["worker_launch_errors"]
    finally:
        fixture.observer.close()


@pytest.mark.parametrize("count", (0, 2), ids=("missing", "duplicate"))
def test_musicgen_launch_observer_retains_actual_count_before_strict_failure(tmp_path, monkeypatch, count):
    fixture = _musicgen_launch_observer(tmp_path, monkeypatch)
    try:
        for _ in range(count):
            assert fixture.engines.start_owned_process(fixture.command, **fixture.options) is fixture.process
        report = {}
        with pytest.raises(AssertionError, match="exactly one actual relocated"):
            fixture.observer.verify(report)
        assert report["worker_launch_count"] == len(report["worker_launches"]) == count
        assert fixture.delegate.call_count == count and report["worker_launch_errors"] == []
        assert fixture.traces[-1] == ("musicgen-worker-launches-observed", {"count": count, "errors": 0})
    finally:
        fixture.observer.close()


def test_musicgen_launch_observer_refuses_overwriting_a_changed_factory_alias(tmp_path, monkeypatch):
    fixture = _musicgen_launch_observer(tmp_path, monkeypatch)
    foreign = fixture.engines.start_owned_process = Mock()
    with pytest.raises(AssertionError, match="alias changed"):
        fixture.observer.close()
    assert fixture.engines.start_owned_process is foreign
    fixture.engines.start_owned_process = fixture.observer.wrapper
    fixture.observer.close()
    assert fixture.engines.start_owned_process is fixture.delegate


@pytest.mark.parametrize("failure", ("pid-read", "worker-exit"))
def test_musicgen_launch_observer_preserves_real_run_cleanup_after_launch(tmp_path, monkeypatch, failure):
    from carr_library.audio import engines

    fixture = _musicgen_launch_observer(tmp_path, monkeypatch)
    fixture.observer.close()

    class Owner:
        returncode = 1 if failure == "worker-exit" else 0

        @property
        def pid(self):
            if failure == "pid-read":
                raise RuntimeError("PID observation failed after native launch")
            return 31415

        def poll(self):
            return self.returncode

    process = Owner()
    delegate = Mock(return_value=process)
    stop = Mock()
    monkeypatch.setattr(engines, "start_owned_process", delegate)
    monkeypatch.setattr(engines, "_stop", stop)
    observer = fixture.probe.MusicGenLaunchObserver(engines, lambda: (fixture.executable, fixture.worker))
    try:
        if failure == "worker-exit":
            with pytest.raises(engines.EngineUnavailable, match="exit code 1"):
                engines._run(fixture.command, env=fixture.options["env"], cwd=fixture.root)
        else:
            assert engines._run(fixture.command, env=fixture.options["env"], cwd=fixture.root) == b""
        stop.assert_called_once_with(process)
        assert len(observer.launches) == 1
        if failure == "pid-read":
            with pytest.raises(AssertionError, match="PID observation failed"):
                observer.verify({})
        else:
            assert observer.errors == []
    finally:
        observer.close()
    assert engines.start_owned_process is delegate


def _musicgen_actual_audit(probe, phase):
    import ast
    tree = ast.parse(Path(probe.__file__).read_text(encoding="utf-8"))
    run_ui = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "run_ui")
    audit = next(node for node in run_ui.body if isinstance(node, ast.FunctionDef) and node.name == "audit")
    namespace = {"args": SimpleNamespace(phase=phase), "audit_errors": []}
    exec(compile(ast.Module(body=[audit], type_ignores=[]), probe.__file__, "exec"), namespace)
    return namespace["audit"], namespace["audit_errors"]


def test_musicgen_setup_audit_keeps_executable_prohibition(monkeypatch):
    probe, _traces = _cleanup_probe(monkeypatch)
    audit, errors = _musicgen_actual_audit(probe, "setup")
    audit("open", ())
    with pytest.raises(AssertionError, match="setup attempted to launch"):
        audit("subprocess.Popen", ())
    assert errors == ["MusicGen user setup attempted to launch an executable."]


def test_musicgen_launch_observer_counts_real_owned_child_once_and_matches_child_pid(monkeypatch):
    import sys
    from carr_library.audio import engines

    probe, _traces = _cleanup_probe(monkeypatch)
    expected = Path(sys._base_executable)
    worker = "import json, os; print(json.dumps({'pid': os.getpid(), 'cwd': os.getcwd()}))"
    command = [str(expected), "-I", "-B", "-u", "-c", worker]
    original = engines.start_owned_process
    owners = []
    audit, audit_errors = _musicgen_actual_audit(probe, "generate")

    def capture(command, **options):
        # The actual generation audit must not double-count POSIX Popen after
        # the native-owned alias has already been selected for observation.
        audit("subprocess.Popen", (command[0], command, options["cwd"], options["env"]))
        owner = original(command, **options)
        owners.append(owner)
        return owner

    monkeypatch.setattr(engines, "start_owned_process", capture)
    observer = probe.MusicGenLaunchObserver(engines, lambda: (expected, worker))
    try:
        raw = engines._run(command, env={"HF_HUB_OFFLINE": "1"}, cwd=expected.parent.parent, timeout=10)
        child = json.loads(raw)
        assert len(owners) == 1 and owners[0].poll() == 0
        assert child["pid"] == owners[0].pid == observer.launches[0]["pid"]
        assert Path(child["cwd"]).resolve() == expected.parent.parent.resolve()
        report = {}
        observer.verify(report)
        assert report["worker_launch_count"] == 1 and report["worker_launch_errors"] == []
        assert audit_errors == []
    finally:
        observer.close()
    assert engines.start_owned_process is capture



def _musicgen_path_readiness_probe(monkeypatch):
    """Run the actual readiness, controls and until methods over OS/UIA fixtures."""
    fixture = _musicgen_native_picker_probe()
    controls, module = fixture.controls, fixture.module
    state = SimpleNamespace(rows=[fixture.field], before_find=None, finds=0,
                            pattern_reads=0, waits=[], clock=0.0, advance=.1,
                            stopped=False, stop_on_wait=False)
    controls.types.UIA_ControlTypePropertyId = 30003
    controls.types.TreeScope_Descendants = 4
    controls.types.UIA_ValuePatternId = 10002
    controls.types.IUIAutomationValuePattern = object()
    fixture.field.CurrentControlType = 50004
    fixture.field.CurrentAutomationId = "FileNameControlHost"

    def condition(property_id, value):
        assert (property_id, value) == (30003, 50004)
        return property_id, value

    def find_all(scope, requested):
        assert scope == 4 and requested == (30003, 50004)
        state.finds += 1
        if state.before_find:
            state.before_find(state.finds)
        rows = [row for row in state.rows if row.CurrentControlType == requested[1]]
        return SimpleNamespace(Length=len(rows), GetElement=lambda index: rows[index])

    def query_interface(interface):
        assert interface is controls.types.IUIAutomationValuePattern
        return fixture.pattern

    def current_pattern(pattern_id):
        assert pattern_id == 10002
        state.pattern_reads += 1
        return SimpleNamespace(QueryInterface=query_interface)

    class Stop:
        def is_set(self):
            return state.stopped

        def wait(self, seconds):
            assert seconds == .1
            state.waits.append(seconds)
            state.clock += state.advance
            if state.stop_on_wait:
                state.stopped = True
            return state.stopped

    controls.api.CreatePropertyCondition = condition
    fixture.window.FindAll = find_all
    fixture.field.GetCurrentPattern = current_pattern
    controls.stop = Stop()
    monkeypatch.setattr(module, "time", SimpleNamespace(monotonic=lambda: state.clock))
    for name in ("ready_path_field", "controls", "pattern", "until"):
        setattr(controls, name, getattr(module.NativeControls, name).__get__(controls))
    return fixture, state


@pytest.mark.parametrize("initial", ("missing", "disabled"))
def test_musicgen_picker_waits_for_actual_path_descendant_before_native_input(monkeypatch, initial):
    fixture, state = _musicgen_path_readiness_probe(monkeypatch)
    original_pattern = fixture.field.GetCurrentPattern

    def enabled_pattern(pattern_id):
        if not fixture.field.CurrentIsEnabled:
            raise OSError("The disabled native Edit has no usable Value pattern yet.")
        return original_pattern(pattern_id)

    fixture.field.GetCurrentPattern = enabled_pattern

    def present_after_one_wait(attempt):
        assert fixture.controls.user.SendInput.call_count == 0
        assert state.pattern_reads == 0
        if initial == "missing":
            state.rows = [] if attempt == 1 else [fixture.field]
        else:
            fixture.field.CurrentIsEnabled = attempt > 1

    state.before_find = present_after_one_wait
    fixture.controls.picker("Native picker", fixture.path, save=True)
    assert state.finds == 2 and state.waits == [.1]
    assert fixture.state["accepted_filename"] == fixture.path
    assert len(fixture.unicode_packets) == 1
    assert fixture.packets == [[(1, 0x0D, 0), (1, 0x0D, 2)]]
    assert fixture.controls.active_picker is None
    assert fixture.state["closed"] is True


@pytest.mark.parametrize("unready", ("missing", "disabled"))
def test_musicgen_picker_missing_or_disabled_path_keeps_existing_45_second_bound(monkeypatch, unready):
    fixture, state = _musicgen_path_readiness_probe(monkeypatch)
    state.advance = 45.0
    if unready == "missing":
        state.rows = []
    else:
        fixture.field.CurrentIsEnabled = False
    with pytest.raises(TimeoutError, match="native Windows path field"):
        fixture.controls.picker("Native picker", fixture.path, save=True)
    assert state.clock == 45.0 and state.waits == [.1]
    assert state.pattern_reads == 0
    assert fixture.controls.active_picker["window"] == 10
    assert fixture.state["closed"] is False
    fixture.controls.user.SendInput.assert_not_called()
    assert fixture.controls.actions == []


def test_musicgen_picker_ambiguous_path_refuses_without_retry_or_input(monkeypatch):
    fixture, state = _musicgen_path_readiness_probe(monkeypatch)
    state.rows = [fixture.field, fixture.field]
    with pytest.raises(AssertionError, match="Ambiguous native Windows path field"):
        fixture.controls.picker("Native picker", fixture.path, save=True)
    assert state.waits == [] and state.clock == 0
    assert fixture.controls.active_picker["window"] == 10
    fixture.controls.user.SendInput.assert_not_called()
    assert state.pattern_reads == 0


@pytest.mark.parametrize("boundary", ("foreign-field", "offscreen-field"))
def test_musicgen_path_readiness_rechecks_field_after_matching(monkeypatch, boundary):
    fixture, state = _musicgen_path_readiness_probe(monkeypatch)
    field_type = type(fixture.field)

    class ChangedAfterName(field_type):
        @property
        def CurrentName(self):
            if boundary == "foreign-field":
                self.CurrentProcessId += 1
            else:
                self.CurrentIsOffscreen = True
            return fixture.state["caption"]

    fixture.field.__class__ = ChangedAfterName
    with pytest.raises(AssertionError, match="outside the owned application|not visible"):
        fixture.controls.picker("Native picker", fixture.path, save=True)
    assert state.waits == []
    assert state.pattern_reads == 0
    fixture.controls.user.SendInput.assert_not_called()
    assert fixture.controls.active_picker["window"] == 10


def test_musicgen_path_readiness_readonly_field_is_hard_refusal(monkeypatch):
    fixture, state = _musicgen_path_readiness_probe(monkeypatch)
    fixture.pattern.CurrentIsReadOnly = True
    with pytest.raises(AssertionError, match="path field is read-only"):
        fixture.controls.picker("Native picker", fixture.path, save=True)
    assert state.waits == [] and state.pattern_reads == 1
    fixture.controls.user.SendInput.assert_not_called()
    assert fixture.controls.active_picker["window"] == 10


@pytest.mark.parametrize("boundary", (
    "uia-handle", "uia-title", "native-title", "native-pid", "native-owner",
    "parent-pid", "active-picker",
))
def test_musicgen_path_readiness_revalidates_captured_picker_each_attempt(monkeypatch, boundary):
    fixture, state = _musicgen_path_readiness_probe(monkeypatch)
    metadata = fixture.controls.track_picker(fixture.window, "Native picker")
    assert fixture.controls.ready_path_field(
        fixture.window, ("File name:", "File name"), metadata) is fixture.field
    prior_finds = state.finds
    if boundary == "uia-handle":
        fixture.window.CurrentNativeWindowHandle = 11
    elif boundary == "uia-title":
        fixture.window.CurrentName = "Different owned window"
    elif boundary == "native-title":
        fixture.values[10]["title"] = "Different native title"
    elif boundary == "native-pid":
        fixture.state["pid"] += 1
    elif boundary == "native-owner":
        fixture.values[10]["owner"] = 99
    elif boundary == "parent-pid":
        fixture.state["owner_pid"] += 1
    else:
        fixture.controls.active_picker = dict(metadata)
    with pytest.raises(AssertionError, match="picker|owned parent"):
        fixture.controls.ready_path_field(
            fixture.window, ("File name:", "File name"), metadata)
    assert state.finds == prior_finds
    assert state.waits == []
    fixture.controls.user.SendInput.assert_not_called()


@pytest.mark.parametrize("boundary", ("different-caption", "different-control-type"))
def test_musicgen_path_readiness_does_not_broaden_caption_or_control_type(monkeypatch, boundary):
    fixture, state = _musicgen_path_readiness_probe(monkeypatch)
    state.advance = 45.0
    if boundary == "different-caption":
        fixture.state["caption"] = "File name: (I)"
    else:
        fixture.field.CurrentControlType = 50003
    with pytest.raises(TimeoutError, match="native Windows path field"):
        fixture.controls.picker("Native picker", fixture.path, save=True)
    assert state.pattern_reads == 0
    fixture.controls.user.SendInput.assert_not_called()
    assert fixture.controls.active_picker["window"] == 10


def test_musicgen_path_readiness_stop_preserves_owned_picker_for_cleanup(monkeypatch):
    fixture, state = _musicgen_path_readiness_probe(monkeypatch)
    state.rows = []
    state.stop_on_wait = True
    with pytest.raises(InterruptedError, match="native acceptance was stopped"):
        fixture.controls.picker("Native picker", fixture.path, save=True)
    assert state.waits == [.1] and state.stopped is True
    assert fixture.controls.active_picker["window"] == 10
    fixture.controls.user.SendInput.assert_not_called()


def test_musicgen_path_failure_inventory_is_bounded_and_never_reads_value_or_foreign_text(monkeypatch, capsys):
    import os

    fixture, state = _musicgen_path_readiness_probe(monkeypatch)
    state.advance = 45.0

    class InventoryEdit:
        CurrentControlType = 50004
        CurrentProcessId = os.getpid()
        CurrentIsOffscreen = False
        CurrentIsEnabled = True
        CurrentName = "Other " + "n" * 300
        CurrentAutomationId = "id" * 200

        @property
        def CurrentValue(self):
            raise AssertionError("Do not read UIA Value for diagnostics.")

        def GetCurrentPattern(self, _kind):
            raise AssertionError("Do not read patterns of unmatched fields.")

    class ForeignEdit(InventoryEdit):
        CurrentProcessId = os.getpid() + 1000

        @property
        def CurrentName(self):
            raise AssertionError("Do not read foreign control text.")

        @property
        def CurrentAutomationId(self):
            raise AssertionError("Do not read foreign control identifiers.")

    state.rows = [InventoryEdit() for _ in range(70)] + [ForeignEdit()]
    with pytest.raises(TimeoutError, match="native Windows path field"):
        fixture.controls.picker("Native picker", fixture.path, save=True)
    records = [json.loads(line.removeprefix("RES05_NATIVE_UI_TRACE "))
               for line in capsys.readouterr().out.splitlines()
               if line.startswith("RES05_NATIVE_UI_TRACE ")]
    failures = [row for row in records if row["event"] == "native-path-field-lookup-failed"]
    assert len(failures) == 1
    failure = failures[0]
    assert failure["observed_total"] == 70
    assert len(failure["observed"]) == 64 and failure["truncated"] is True
    assert failure["inventory_error"] is None and failure["error"] == "TimeoutError"
    assert all(set(row) == {"name", "automation_id", "control_type", "enabled"}
               and len(row["name"]) <= 256 and len(row["automation_id"]) <= 256
               and row["control_type"] == 50004 and row["enabled"] is True
               for row in failure["observed"])
    assert state.pattern_reads == 0
    fixture.controls.user.SendInput.assert_not_called()


def test_musicgen_path_failure_inventory_error_cannot_replace_admission_failure(monkeypatch, capsys):
    fixture, state = _musicgen_path_readiness_probe(monkeypatch)
    state.rows = [fixture.field, fixture.field]

    def unavailable_on_diagnostic(attempt):
        if attempt > 1:
            raise OSError("Diagnostic-only inventory unavailable")

    state.before_find = unavailable_on_diagnostic
    with pytest.raises(AssertionError, match="Ambiguous native Windows path field"):
        fixture.controls.picker("Native picker", fixture.path, save=True)
    records = [json.loads(line.removeprefix("RES05_NATIVE_UI_TRACE "))
               for line in capsys.readouterr().out.splitlines()
               if line.startswith("RES05_NATIVE_UI_TRACE ")]
    failure = next(row for row in records if row["event"] == "native-path-field-lookup-failed")
    assert failure["error"] == "AssertionError" and failure["inventory_error"] == "OSError"
    assert state.waits == []
    fixture.controls.user.SendInput.assert_not_called()
