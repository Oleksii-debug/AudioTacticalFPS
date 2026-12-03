"""Real native MusicGen ZIP setup and saved-profile generation on an installed app.

Run setup and generate in separate installed Python processes. The caller binds
the final application source to its workflow commit, preserves the qualified
runtime builder source/run independently, and blocks outbound native programs
between phases. No product dialog, download, registry, renderer or worker is
replaced. UI Automation is confined to this process and a windowless MTA thread.
"""
from __future__ import annotations

import argparse
from array import array
import ctypes
from ctypes import wintypes
from dataclasses import asdict
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import wave

CHECKOUT = Path(__file__).resolve().parents[1]
PROFILE_NAME = "Music"
SCHEMA = "res05-installed-musicgen-setup-generation/1"


def require(value, message):
    if not value:
        raise AssertionError(message)


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load_script(relative):
    spec = importlib.util.spec_from_file_location("_res05_" + Path(relative).stem, CHECKOUT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


def admit_native_runtime(bundle, report):
    # Reuse the shipped admission before wx/ONNX or other native extensions.
    # A transferable CORE deliberately has no private supplement; None is the
    # correct result in that supported System32-runtime configuration.
    from carr_library.native_runtime import activate_bundled_runtime
    verifier = load_script("packaging/install_windows.py")
    raw = verifier._read_metadata(bundle, bundle / "bundle-manifest.json", verifier.MAX_MANIFEST)
    require(hashlib.sha256(raw).hexdigest() == report["bundle_manifest_sha256"],
            "The installed native admission belongs to another CORE manifest.")
    declared = json.loads(raw).get("bundled_native_runtime", False)
    require(type(declared) is bool, "Invalid private native-runtime declaration.")
    handle = activate_bundled_runtime(bundle)
    try:
        require((handle is not None) == declared,
                "Native activation disagrees with the sealed private-runtime declaration.")
        if declared:
            require(Path(handle.path).resolve(strict=True) == (bundle / "native-runtime/bin").resolve(strict=True),
                    "The active private DLL directory belongs to another installation.")
        report["native_runtime_admission"] = "bundled-private" if declared else "system32"
        report["private_native_directory"] = str(bundle / "native-runtime/bin") if declared else None
        return handle
    except BaseException:
        if handle is not None:
            handle.close()
        raise


class NativeControls:
    """All automation objects remain on one non-UI MTA thread."""
    def __init__(self, stop, actions):
        import comtypes
        import comtypes.client
        self.comtypes, self.stop, self.actions = comtypes, stop, actions
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        comtypes.client.gen_dir = None
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetSystemDirectoryW.argtypes = (wintypes.LPWSTR, wintypes.UINT)
        kernel.GetSystemDirectoryW.restype = wintypes.UINT
        directory = ctypes.create_unicode_buffer(32768)
        count = kernel.GetSystemDirectoryW(directory, len(directory))
        require(0 < count < len(directory), "The actual System32 directory is unavailable.")
        self.types = comtypes.client.GetModule(str(Path(directory.value) / "UIAutomationCore.dll"))
        self.api = comtypes.client.CreateObject(self.types.CUIAutomation, interface=self.types.IUIAutomation)
        self.desktop = self.api.GetRootElement()
        self.owner = self.api.CreatePropertyCondition(self.types.UIA_ProcessIdPropertyId, os.getpid())
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.user.GetForegroundWindow.restype = wintypes.HWND
        self.user.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
        self.user.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.user.SetForegroundWindow.argtypes = (wintypes.HWND,)
        self.user.SetForegroundWindow.restype = wintypes.BOOL

    def close(self):
        self.api = self.desktop = None
        self.comtypes.CoUninitialize()

    def all(self, parent, scope, condition):
        values = parent.FindAll(scope, condition)
        require(0 <= values.Length <= 2048, "The bounded owned control inventory overflowed.")
        return [values.GetElement(index) for index in range(values.Length)]

    def owned(self, element):
        require(element.CurrentProcessId == os.getpid(), "Refusing automation outside the owned application.")
        require(not element.CurrentIsOffscreen, "The owned native control is not visible.")
        return element

    def until(self, function, label, timeout=45):
        deadline = time.monotonic() + timeout
        while not self.stop.is_set():
            value = function()
            if value is not None:
                return value
            if time.monotonic() >= deadline:
                raise TimeoutError("The native UI did not reach " + label)
            self.stop.wait(.1)
        raise InterruptedError("The native acceptance was stopped.")

    def window(self, title):
        def find():
            rows = [row for row in self.all(self.desktop, self.types.TreeScope_Children, self.owner)
                    if row.CurrentName == title and not row.CurrentIsOffscreen]
            require(len(rows) <= 1, "Ambiguous owned native window: " + title)
            return self.owned(rows[0]) if rows else None
        return self.until(find, title)

    def controls(self, window, kind, names=None):
        self.owned(window)
        condition = self.api.CreatePropertyCondition(self.types.UIA_ControlTypePropertyId, kind)
        rows = [row for row in self.all(window, self.types.TreeScope_Descendants, condition)
                if row.CurrentProcessId == os.getpid() and not row.CurrentIsOffscreen]
        if names is not None:
            rows = [row for row in rows if row.CurrentName in names]
        return rows

    def one(self, window, kind, names, label):
        rows = self.controls(window, kind, names)
        require(len(rows) == 1, "Expected exactly one " + label + "; observed " + repr(
            [(row.CurrentName, row.CurrentAutomationId) for row in rows]))
        return self.owned(rows[0])

    def pattern(self, element, name):
        self.owned(element)
        return element.GetCurrentPattern(getattr(self.types, "UIA_" + name + "PatternId")).QueryInterface(
            getattr(self.types, "IUIAutomation" + name + "Pattern"))

    def value(self, element, value):
        require(element.CurrentIsEnabled, "The native text control is disabled.")
        pattern = self.pattern(element, "Value")
        require(not pattern.CurrentIsReadOnly, "The native text control is read-only.")
        pattern.SetValue(value)
        require(pattern.CurrentValue == value, "The native text field did not retain its entered value.")
        self.actions.append({"action": "native-value", "name": element.CurrentName, "value": value,
                             "process_id": element.CurrentProcessId})

    def button(self, window, names):
        def caption(value):
            # Owned native button captions may expose the displayed mnemonic;
            # user profile names are never normalized by this routine.
            return re.sub(r" \([A-Za-zА-Яа-яІіЇїЄєҐґ]\)$", "", value.replace("&", ""))
        rows = [row for row in self.controls(window, self.types.UIA_ButtonControlTypeId)
                if any(caption(row.CurrentName) == caption(name) for name in names)]
        require(len(rows) == 1, "Expected one owned native button for " + repr(names))
        control = self.owned(rows[0])
        require(control.CurrentIsEnabled, "The native button is disabled.")
        self.user.SetForegroundWindow(window.CurrentNativeWindowHandle)
        control.SetFocus()
        require(control.CurrentHasKeyboardFocus, "The native button did not receive keyboard focus.")
        handle, pid = self.user.GetForegroundWindow(), wintypes.DWORD()
        require(handle and self.user.GetWindowThreadProcessId(handle, ctypes.byref(pid))
                and pid.value == os.getpid(), "Refusing acceptance input outside the owned foreground process.")
        # Real asynchronous keyboard messages avoid blocking this observer in
        # a nested FileDialog or MessageBox opened by the button handler.
        class Keyboard(ctypes.Structure):
            _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                        ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]
        class Mouse(ctypes.Structure):
            _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
                        ("flags", wintypes.DWORD), ("time", wintypes.DWORD), ("extra", ctypes.c_size_t)]
        class Hardware(ctypes.Structure):
            _fields_ = [("message", wintypes.DWORD), ("low", wintypes.WORD), ("high", wintypes.WORD)]
        class Payload(ctypes.Union):
            _fields_ = [("keyboard", Keyboard), ("mouse", Mouse), ("hardware", Hardware)]
        class Input(ctypes.Structure):
            _fields_ = [("kind", wintypes.DWORD), ("payload", Payload)]
        require(ctypes.sizeof(Input) == 40, "This probe requires native Windows x64 INPUT layout.")
        self.user.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(Input), ctypes.c_int)
        self.user.SendInput.restype = wintypes.UINT
        events = (Input * 2)(Input(1, Payload(keyboard=Keyboard(0x20, 0, 0, 0, 0))),
                             Input(1, Payload(keyboard=Keyboard(0x20, 0, 2, 0, 0))))
        require(self.user.SendInput(2, events, ctypes.sizeof(Input)) == 2,
                "Native button activation did not enqueue both keyboard events.")
        self.actions.append({"action": "native-space-button", "name": control.CurrentName,
                             "process_id": pid.value, "window": int(handle)})

    def choose(self, title, item, ok):
        window = self.window(title)
        control = self.one(window, self.types.UIA_ListItemControlTypeId, (item,), "literal choice item")
        pattern = self.pattern(control, "SelectionItem")
        pattern.Select()
        require(pattern.CurrentIsSelected, "The actual native choice did not become selected.")
        self.actions.append({"action": "native-selection", "dialog": title, "literal_item": control.CurrentName})
        self.button(window, (ok,))

    def picker(self, title, path, *, folder=False, save=False):
        window = self.window(title)
        # Stock qualification runners use the ordinary English Windows shell;
        # product captions are independently selected Ukrainian strings.
        names = ("Folder:", "Folder") if folder else ("File name:", "File name")
        field = self.one(window, self.types.UIA_EditControlTypeId, names, "native Windows path field")
        self.value(field, str(path))
        self.button(window, ("Select Folder", "Select folder") if folder else (("Save",) if save else ("Open",)))


def owned_origins(report):
    import carr_library
    verifier = load_script("scripts/windows_automatic_ocr_smoke.py")
    root = verifier._installed_package_root(importlib.metadata.distributions(), carr_library.__file__, CHECKOUT)
    expected = CHECKOUT / "src/carr_library"
    hashes = {}
    for name, module in tuple(sys.modules.items()):
        if name != "carr_library" and not name.startswith("carr_library."):
            continue
        filename = getattr(module, "__file__", None)
        if filename is None:
            continue
        relative = Path(*name.split(".")[1:])
        relative = relative / "__init__.py" if hasattr(module, "__path__") else relative.with_suffix(".py")
        actual = Path(filename).resolve(strict=True)
        require(actual == root / relative and digest(actual) == digest(expected / relative),
                "Product source was shadowed or differs from the installed candidate: " + name)
        hashes[name] = digest(actual)
    required = ("carr_library.ui.desktop_app", "carr_library.audio.musicgen_assets",
                "carr_library.audio.musicgen_setup", "carr_library.runtime_settings")
    require(all(name in hashes for name in required), "Required installed setup modules were not used.")
    report["installed_module_sha256"] = hashes


def absence(args):
    paths = [Path(value).absolute() for value in args.retired_path]
    require(paths, "Provide the retired builder/component/acquisition paths explicitly.")
    require(all(not os.path.lexists(path) for path in paths), "An original build or asset path is still reachable.")
    return [str(path) for path in paths]


def collect_generation(args, profile, report):
    from carr_library.audio.model_manifest import LocalModelManifest
    from carr_library.audio.ffmpeg import measure_loudness
    output = args.work / "outputs/relocated-musicgen.wav"
    require(output.is_file(), "The actual saved-profile UI did not publish a WAV.")
    with wave.open(str(output), "rb") as audio:
        geometry = (audio.getnframes(), audio.getframerate(), audio.getnchannels(), audio.getsampwidth())
        require(geometry == (96000, 48000, 1, 2), "The actual generated PCM geometry differs from the request.")
        samples = array("h", audio.readframes(96000))
    if sys.byteorder != "little":
        samples.byteswap()
    peak = max(map(abs, samples))
    require(0 < peak < 32768, "The saved-profile MusicGen output is silent or sample-clipped.")
    metadata = output.with_suffix(".music.json")
    require(metadata.is_file(), "The renderer did not publish its real music provenance.")
    receipt = json.loads(metadata.read_bytes())
    require(receipt["engine"] == "musicgen" and receipt["sha256"] == digest(output)
            and receipt["frames"] == 96000 and receipt["sample_rate"] == 48000
            and receipt["seed"] == 107 and receipt["tempo"] == 100 and receipt["mood"] == "bright"
            and receipt["chunks"] == 1 and receipt["reused_chunks"] == 0
            and receipt["description"] == "Original instrumental music, no vocals.",
            "The generated WAV does not match the actual saved-profile UI settings and neural provenance.")
    require(not output.with_suffix(".mid").exists(), "A procedural MIDI result cannot qualify MusicGen.")
    measurement = measure_loudness(output, ffmpeg=args.ffmpeg)
    require(all(type(measurement[key]) in (int, float) and math.isfinite(measurement[key])
                for key in ("integrated_lufs", "true_peak_dbfs", "loudness_range_lu"))
            and measurement["true_peak_dbfs"] < 0, "Neural output loudness measurement is invalid.")
    manifest = LocalModelManifest.load(profile.manifest_path, engine="musicgen", expected_sha256=profile.manifest_sha256)
    require(receipt["model"] == manifest.cache_identity(), "Neural provenance belongs to another registered model.")
    require(digest(output) == receipt["sha256"], "The actual WAV changed during production measurement.")
    report.update(audio={"path": str(output), "sha256": digest(output), "frames": geometry[0],
                         "sample_rate": geometry[1], "peak_pcm16": peak, **measurement},
                  music_provenance=receipt,
                  current_model_inventory=manifest.verify(require_complete=True, require_unlinked=True))


def run_ui(args, report):
    import comtypes.client
    comtypes.client.gen_dir = None
    import wx
    from carr_library.application import LibraryApp
    from carr_library.runtime_settings import EngineProfileStore
    from carr_library.audio import musicgen_setup as setup, music
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.engine_settings_labels import engine_translator
    from carr_library.ui.musicgen_setup import UK
    from carr_library.ui.studio_dialog_language import accessible_caption, dialog_translator
    from carr_library.ui.studio_labels import studio_text
    from carr_library.ui.audio_studio import AudioStudioDialog, StudioController
    require(wx.Platform == "__WXMSW__", "A real wxMSW application is required.")
    library_root = args.work / "library"
    model_parent = args.work / "relocated-components"
    output_parent = args.work / "outputs"
    app = wx.App(False)
    library = LibraryApp(library_root)
    frame = DesktopFrame(library, ui_language="uk")
    store = EngineProfileStore(library_root)
    captured_plan = setup.plan()
    report["runtime_builder_binding"] = captured_plan["runtime"]
    report["original_paths_absent"] = absence(args)
    require(not any(Path(path).is_relative_to(args.work) or args.work.is_relative_to(Path(path))
                    for path in report["original_paths_absent"]),
            "Retired builder paths must not overlap the active qualification workspace.")
    en, mt = engine_translator(frame), dialog_translator(frame, UK)
    st = lambda message: studio_text("uk", message)
    # Use the product's own fixed confirmation translation, not OS locale.
    from carr_library.ui.research_actions import _DIALOG_UK
    app_ok = accessible_caption(_DIALOG_UK["&OK"])
    stop, errors = threading.Event(), []
    objects = {}
    worker_calls, audit_errors = [], []
    phase_deadline = time.monotonic() + (2400 if args.phase == "setup" else 900)

    def audit(event, values):
        if event == "subprocess.Popen" and args.phase == "setup":
            audit_errors.append("MusicGen user setup attempted to launch an executable.")
            raise AssertionError(audit_errors[-1])
        if event == "subprocess.Popen" and args.phase == "generate":
            executable, command, cwd, environment = values
            profiles = store.snapshot().profiles
            require(len(profiles) == 1, "The generation registry must retain one exact selected profile.")
            expected = Path(profiles[0].manifest_path).parent / "runtime/python.exe"
            expected_command = [str(expected), "-I", "-B", "-u", "-c", music._MUSICGEN_WORKER]
            # Windows CPython audits the already encoded CreateProcess command
            # line and may leave the separate executable argument as None.
            matches = (list(command) == expected_command if isinstance(command, (list, tuple))
                       else command == subprocess.list2cmdline(expected_command))
            if matches:
                require(executable is None or Path(executable).resolve(strict=True) == expected.resolve(strict=True),
                        "Neural generation launched outside the relocated component.")
                require(Path(cwd).resolve(strict=True) == expected.parent.parent.resolve(strict=True),
                        "Neural generation used the original builder working directory.")
                require(environment is not None and environment.get("HF_HUB_OFFLINE") == "1"
                        and not environment.get("PYTHONPATH"), "The MusicGen child lost its offline isolated environment.")
                worker_calls.append({"executable": str(expected), "cwd": str(cwd),
                                     "worker_sha256": hashlib.sha256(music._MUSICGEN_WORKER.encode()).hexdigest()})
    sys.addaudithook(audit)

    def close_frame():
        if errors:
            frame.cancel_event.set()
            if "studio" in objects:
                objects["studio"].cancel()
            for window in wx.GetTopLevelWindows():
                if isinstance(window, wx.Dialog) and window.IsModal():
                    window.Close()
        if frame and not frame.IsBeingDeleted():
            frame.Close()
        if errors:
            wx.CallLater(10000, app.ExitMainLoop)

    def dispatch(function):
        wx.CallAfter(function)

    def observe():
        controls = None
        try:
            controls = NativeControls(stop, report["native_actions"])
            if args.phase == "setup":
                require(not store.snapshot().profiles, "Setup acceptance requires a fresh private registry.")
                model_parent.mkdir()
                output_parent.mkdir()
                dispatch(frame.engine_settings_actions)
                engines = controls.window(en("Local engine profiles"))
                controls.button(engines, (accessible_caption(en("Install &MusicGen...")).replace("...", ""),))
                setup_window = controls.window(mt("Install MusicGen"))
                edits = [row for row in controls.controls(setup_window, controls.types.UIA_EditControlTypeId)
                         if not controls.pattern(row, "Value").CurrentIsReadOnly]
                require(len(edits) == 1, "The actual setup must have exactly one editable profile name.")
                controls.value(edits[0], PROFILE_NAME)
                controls.button(setup_window, (accessible_caption(mt("Choose ZIP and &install...")),))
                controls.picker(mt("Choose the reviewed MusicGen runtime ZIP"), args.archive)
                controls.picker(mt("Choose the parent folder for a new MusicGen installation"), model_parent, folder=True)
                consent = controls.window(mt("Approve local MusicGen setup"))
                words = [row.CurrentName for row in controls.controls(consent, controls.types.UIA_TextControlTypeId)]
                require(any("CC-BY-NC-4.0" in value and PROFILE_NAME in value for value in words),
                        "The actual personal-use approval did not display the selected profile and license.")
                controls.button(consent, ("Yes",))
                def registered():
                    require(not audit_errors, "\n".join(audit_errors))
                    values = store.snapshot().profiles
                    require(len(values) <= 1, "Setup published an unexpected extra profile.")
                    if values:
                        return values[0]
                    starts = controls.controls(setup_window, controls.types.UIA_ButtonControlTypeId,
                        (accessible_caption(mt("Choose ZIP and &install...")),))
                    if len(starts) == 1 and starts[0].CurrentIsEnabled:
                        status = controls.pattern(controls.one(setup_window, controls.types.UIA_EditControlTypeId,
                            (mt("MusicGen setup status"),), "actual setup status"), "Value").CurrentValue
                        initial = mt("No files are changed until you approve the selected ZIP and model downloads.")
                        require(status == initial, "The actual setup settled without a profile: " + status)
                    return None
                profile = controls.until(registered, "actual completed MusicGen profile", timeout=2200)
                require(profile.name == PROFILE_NAME and profile.engine == "musicgen" and profile.enabled,
                        "The actual setup registered a different profile.")
                root = Path(profile.manifest_path).parent
                require(root.parent == model_parent and root.name.startswith("MusicGen-"),
                        "Setup did not use a new relocated model directory.")
                controls.until(lambda: controls.one(setup_window, controls.types.UIA_ButtonControlTypeId,
                    (accessible_caption(mt("Choose ZIP and &install...")),), "settled setup button").CurrentIsEnabled or None,
                    "settled actual setup worker", timeout=45)
                report["profile"] = asdict(profile)
                report["completed_setup_status"] = controls.pattern(controls.one(
                    setup_window, controls.types.UIA_EditControlTypeId, (mt("MusicGen setup status"),),
                    "actual setup status"), "Value").CurrentValue
                require(PROFILE_NAME in report["completed_setup_status"]
                        and str(profile.manifest_path) in report["completed_setup_status"],
                        "The actual setup UI did not acknowledge the retained profile and manifest.")
                controls.button(setup_window, (accessible_caption(mt("C&lose")),))
                engines = controls.window(en("Local engine profiles"))
                controls.button(engines, (accessible_caption(en("&Close")),))
                report["setup"] = "PASS"
                report["setup_executable_launches"] = 0
            else:
                previous = json.loads(args.setup_report.read_bytes())
                require(previous["status"] == "PASS" and previous["phase"] == "setup"
                        and previous["application_source_commit"] == args.source_commit
                        and previous["bundle_manifest_sha256"] == report["bundle_manifest_sha256"]
                        and previous["schema"] == SCHEMA and previous["work"] == str(args.work),
                        "Generation requires the exact installed application's completed setup receipt.")
                profile = store.snapshot().profile(previous["profile"]["id"])
                require(asdict(profile) == previous["profile"] and profile.name == PROFILE_NAME,
                        "The saved profile did not survive the separate application process.")
                require(captured_plan["runtime"] == previous["runtime_builder_binding"],
                        "Runtime builder identity changed between setup and generation.")
                require(not os.path.lexists(args.archive), "Remove the owned acquisition ZIP before generation.")
                def open_studio():
                    controller = StudioController(private_root=library_root)
                    studio = objects["studio"] = AudioStudioDialog(frame, controller)
                    studio.show()
                dispatch(open_studio)
                studio_window = controls.window(st("Audio Studio — Local only"))
                tab = controls.one(studio_window, controls.types.UIA_TabItemControlTypeId,
                                   (st("Production"),), "Audio Studio Production page")
                controls.pattern(tab, "SelectionItem").Select()
                controls.until(lambda: controls.pattern(tab, "SelectionItem").CurrentIsSelected or None,
                               "selected actual Production page")
                controls.button(studio_window, (st("Choose FFmpeg executable"),))
                controls.picker(st("Choose reviewed local FFmpeg executable"), args.ffmpeg)
                def selected_ffmpeg():
                    studio = objects.get("studio")
                    value = studio.controller.ffmpeg if studio is not None else None
                    return (str(value) if value is not None
                            and Path(value).resolve(strict=True) == args.ffmpeg.resolve(strict=True)
                            else None)
                selected = controls.until(selected_ffmpeg, "actual selected local FFmpeg executable")
                report["native_ffmpeg_selection"] = {"status": "PASS", "path": selected,
                    "entrypoint": "Audio Studio Production / Choose FFmpeg executable / native FileDialog"}
                progress = controls.one(studio_window, controls.types.UIA_EditControlTypeId,
                                        (st("Audio Studio status and render progress"),), "actual Studio status")
                previous_status = controls.pattern(progress, "Value").CurrentValue
                controls.button(studio_window, (st("Generate local audio..."),))
                controls.choose(st("Generate local audio"), st("Music"), app_ok)
                controls.choose(st("Local music engine"), "MusicGen", app_ok)
                controls.choose(st("Music mood"), st("bright"), app_ok)
                controls.choose(st("Saved MusicGen profile"), PROFILE_NAME, app_ok)
                settings = controls.window(st("Local music settings"))
                for label, value in (("Duration in seconds", "2"), ("Seed for reproducible generation", "107"),
                                     ("Tempo in beats per minute", "100"), ("Source level from 0 to 1", "0.18"),
                                     ("Description of the instrumental music", "Original instrumental music, no vocals.")):
                    controls.value(controls.one(settings, controls.types.UIA_EditControlTypeId,
                                                (st(label),), "actual music setting"), value)
                controls.button(settings, (app_ok,))
                output = output_parent / "relocated-musicgen.wav"
                controls.picker(st("Save generated audio to a new WAV"), output, save=True)
                def published():
                    if output.is_file():
                        return output
                    studio = objects.get("studio")
                    if studio is not None and not studio.busy:
                        status = controls.pattern(progress, "Value").CurrentValue
                        require(status == previous_status, "The actual generation settled without a WAV: " + status)
                    return None
                controls.until(published, "actual neural WAV publication", timeout=780)
                def settled():
                    value = objects.get("studio")
                    return value if value is not None and not value.busy else None
                studio = controls.until(settled, "settled native generation worker", timeout=30)
                require(len(worker_calls) == 1, "Expected exactly one actual relocated MusicGen worker launch.")
                report["profile"] = asdict(profile)
                report["worker_launches"] = worker_calls
                report["generation"] = "PASS"
                controls.button(studio_window, (st("Close Audio Studio"),))
            report["ui_path"] = "PASS"
        except BaseException:
            errors.append(traceback.format_exc())
            print(json.dumps({"native_ui_error": errors[-1]}, ensure_ascii=False), flush=True)
        finally:
            if controls is not None:
                controls.close()
            dispatch(close_frame)

    watcher = threading.Thread(target=observe, name="musicgen-native-uia", daemon=True)
    watcher.start()
    def deadline():
        if time.monotonic() >= phase_deadline:
            errors.append("The owned native acceptance exceeded its phase deadline.")
            stop.set()
            if "studio" in objects:
                objects["studio"].cancel()
            frame.cancel_event.set()
            close_frame()
            return
        wx.CallLater(500, deadline)
    wx.CallLater(500, deadline)
    try:
        app.MainLoop()
    finally:
        stop.set()
        watcher.join(timeout=10)
    require(not watcher.is_alive(), "The owned native observer did not settle.")
    require(not errors, "\n".join(errors))
    require(report.get("ui_path") == "PASS", "The actual UI sequence did not complete.")
    require(not wx.GetTopLevelWindows(), "The actual application retained a native window.")
    owned_origins(report)
    require(not library_root.joinpath(".restore-incomplete").exists(), "The private library is incomplete.")
    with sqlite3.connect(library_root / "library.sqlite") as database:
        require(database.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
                "The private setup/generation library failed SQLite integrity.")
    if args.phase == "generate":
        collect_generation(args, store.snapshot().profile(report["profile"]["id"]), report)
    report["status"] = "PASS"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("setup", "generate"))
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--ffmpeg", type=Path, required=True)
    parser.add_argument("--retired-path", action="append", required=True)
    parser.add_argument("--setup-report", type=Path)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = {"schema": SCHEMA, "status": "FAIL", "phase": args.phase, "application_source_commit": args.source_commit,
              "native_actions": [], "execution_platform": sys.platform, "native_file_picker": "PENDING",
              "physical_keyboard": "NOT_RUN", "nvda": "NOT_RUN", "listening": "NOT_RUN",
              "multi_hour_neural_generation": "NOT_RUN", "native_egress_measurement": "NOT_MEASURED"}
    native_handle = None
    try:
        require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
                "Use native Windows installed Python with -I -B -X utf8.")
        require(os.environ.get("GITHUB_SHA") == args.source_commit,
                "Bind the installed consumer to this workflow's exact final application source.")
        require(re.fullmatch("[0-9a-f]{40}", args.source_commit), "Use an immutable final application source.")
        for name in ("bundle", "work", "archive", "ffmpeg", "report"):
            setattr(args, name, getattr(args, name).absolute())
        require(not args.report.exists(), "Use a new result path.")
        report["work"] = str(args.work)
        if args.phase == "setup":
            args.work.mkdir(exist_ok=True)
            require(not any((args.work / name).exists() for name in ("library", "relocated-components", "outputs")),
                    "Setup requires an unused owned library/component/output workspace.")
            require(args.archive.is_file(), "The qualified runtime ZIP is missing.")
        else:
            require(args.work.is_dir() and args.setup_report is not None and args.setup_report.is_file(),
                    "Generation requires the completed owned setup workspace and receipt.")
        require(args.ffmpeg.is_file(), "The exact installed FFmpeg executable is missing.")
        desktop = load_script("scripts/windows_installed_desktop_smoke.py")
        args.bundle, manifest_sha = desktop.admit(args)
        report["bundle_manifest_sha256"] = manifest_sha
        native_handle = admit_native_runtime(args.bundle, report)
        report["interpreter"] = str(Path(sys.executable).resolve(strict=True))
        # The caller uses the existing isolated native-launcher environment for
        # the same workspace in both processes. No user library is opened.
        from platformdirs import user_data_path
        from carr_library import preferences
        require(user_data_path("Universal Research Library", appauthor=False, roaming=False).resolve().is_relative_to(args.work)
                and preferences.preference_file().resolve().is_relative_to(args.work),
                "The native acceptance environment must isolate its real preferences and data.")
        if args.phase == "setup":
            require(not preferences.preference_file().exists(), "Setup requires fresh private application preferences.")
        report["ffmpeg"] = {"path": str(args.ffmpeg), "sha256": digest(args.ffmpeg)}
        run_ui(args, report)
        report["native_file_picker"] = "PASS"
        report["native_runtime_retained_through_ui"] = True
    except BaseException as error:
        report.update(status="FAIL", error=type(error).__name__ + ": " + str(error), traceback=traceback.format_exc())
    finally:
        if native_handle is not None:
            try:
                native_handle.close()
                report["private_native_handle_closed"] = True
            except BaseException as error:
                report.update(status="FAIL", native_cleanup_error=type(error).__name__ + ": " + str(error))
    write(args.report, report)
    print(json.dumps(report, ensure_ascii=False, allow_nan=False), flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
