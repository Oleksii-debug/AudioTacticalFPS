"""Actual installed Windows recognition-package import and selection.

Use the full f317 per-user installation with -I -B -X utf8. The real desktop,
native file/folder/permission dialogs, existing background session, complete
archive/runtime admission, no-replace publication and profile store run unchanged.
No worker, model, admission function, native dialog or owner is substituted.
This test never selects an audio input, prepares a job or starts recognition.

The actual qualified private archive is supplied by the private carrier. Model
and runtime copies stay in --work; --output contains bounded text evidence only.
The separate private seven-input/28-export qualification is not repeated here.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import asdict
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import re
import shutil
import sys
import threading
import time
import traceback
from zipfile import ZipFile

ARCHIVE_BYTES = 560754534
ARCHIVE_SHA256 = "751c0ab7e7cc3a88b10886e164dcfb85a64f345669973b61a81769ebe8bb0548"
MANIFEST_SHA256 = "1b0cf0b09aa47a43792c18826afaa82146378f4fab34f535272f61d23f40e3d1"
UTILITY_GIT_BLOB = "2791de9b993ce9ac3f583e5312af509939dabfb9"
UNWIND_GIT_BLOB = "c88ce3e36a60f9de1ef16062d19a36fb3bb5ab82"
TOTAL_SECONDS = 900


def utilities():
    path = Path(__file__).with_name("windows_local_companion_gui_smoke.py")
    raw = path.read_bytes()
    # Git checkouts may use CRLF; accept only the same canonical Python source.
    canonical = raw.replace(b"\r\n", b"\n")
    identity = sha1(b"blob " + str(len(canonical)).encode("ascii") + b"\0" + canonical).hexdigest()
    if identity != UTILITY_GIT_BLOB:
        raise ValueError("Use the exact reviewed native window and installation utilities.")
    # Execute that held source snapshot, never a second read of the pathname.
    namespace = {"__name__": "resonance_native_window_utilities", "__file__": str(path)}
    exec(compile(canonical, str(path), "exec"), namespace)
    return namespace["NativeWindows"], namespace["installed_identity"]


def modal_failure_utilities():
    """Reuse the reviewed loop-unwind implementation from this tooling checkout."""
    path = Path(__file__).resolve().parents[1] / "tests/ui/native_nvda_research_smoke.py"
    canonical = path.read_bytes().replace(b"\r\n", b"\n")
    identity = sha1(b"blob " + str(len(canonical)).encode("ascii") + b"\0" + canonical).hexdigest()
    if identity != UNWIND_GIT_BLOB:
        raise ValueError("Use the exact reviewed native modal failure utilities.")
    namespace = {"__name__": "resonance_native_modal_utilities", "__file__": str(path)}
    exec(compile(canonical, str(path), "exec"), namespace)
    return namespace["native_window_belongs_to"], namespace["NativeModalFailureUnwind"]


def native_directory_ready(native, handle, address, expected_path):
    """Use the same exact owned native navigation observation as the model panels."""
    return native.directory_ready(handle, address, expected_path)


def taskdialog_button_pair(rows, handle, expected_pid):
    """Accept the actual observed zero-ID native Yes/No shape, never positions."""
    buttons = [row for row in rows
               if row.get("class_name") == "Button" and row.get("pid") == expected_pid
               and row.get("root") == handle and row.get("visible") is True
               and row.get("enabled") is True]
    if len(buttons) != 2 or any(row.get("control_id") != 0 for row in buttons):
        return None
    yes = [row for row in buttons if row.get("title") in ("&Yes", "Yes")]
    no = [row for row in buttons if row.get("title") in ("&No", "No")]
    if (len(yes) != 1 or len(no) != 1 or yes[0]["hwnd"] == no[0]["hwnd"]
            or type(yes[0].get("style")) is not int or type(no[0].get("style")) is not int
            or yes[0]["style"] & 0xF != 0 or no[0]["style"] & 0xF != 1):
        return None  # The native No must remain BS_DEFPUSHBUTTON.
    return yes[0]["hwnd"], no[0]["hwnd"]


def native_taskdialog_buttons(native, handle):
    """Read bounded same-process descendants; no focus or input is changed."""
    c, w, user = native.c, native.w, native.user
    callback_type = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    user.EnumChildWindows.argtypes, user.EnumChildWindows.restype = [w.HWND, callback_type, w.LPARAM], w.BOOL
    user.GetDlgCtrlID.argtypes, user.GetDlgCtrlID.restype = [w.HWND], c.c_int
    user.GetWindowLongPtrW.argtypes, user.GetWindowLongPtrW.restype = [w.HWND, c.c_int], c.c_ssize_t
    rows, errors, seen = [], [], set()

    @callback_type
    def observe(window, _):
        try:
            window = int(window)
            if window in seen or len(seen) >= 128:
                errors.append("ambiguous_or_excess_descendants")
                return False
            seen.add(window)
            pid = native.process_id(window)
            if pid != os.getpid():
                errors.append("foreign_descendant")
                return False  # Do not read another process's title or controls.
            kind = native.text(window, class_name=True)
            if kind == "Button":
                rows.append({"hwnd": window, "pid": pid, "class_name": kind,
                    "title": native.text(window), "control_id": int(user.GetDlgCtrlID(window)),
                    "root": int(user.GetAncestor(window, 2) or 0),
                    "visible": bool(user.IsWindowVisible(window)),
                    "enabled": bool(user.IsWindowEnabled(window)),
                    "style": int(user.GetWindowLongPtrW(window, -16))})
            return True
        except BaseException as error:
            errors.append(type(error).__name__)
            return False

    user.EnumChildWindows(handle, observe, 0)
    if errors:
        return None
    return taskdialog_button_pair(rows, handle, os.getpid())


def native_consent_buttons(native, handle):
    """Readiness only: invisible or incomplete native choices remain unready."""
    if (not handle or native.process_id(handle) != os.getpid()
            or not native.user.IsWindowVisible(handle)
            or not native.user.IsWindowEnabled(handle)):
        return None
    buttons = tuple(native.user.GetDlgItem(handle, identifier) for identifier in (6, 7))
    if not any(buttons):
        # Actual Windows2022 wx TaskDialog keeps both nested Button IDs at zero.
        # The separate production-consent probe observed this in EN and UK,
        # including the real default No, False return and owned-window cleanup.
        return native_taskdialog_buttons(native, handle)
    for button in buttons:
        if (not button or native.process_id(button) != os.getpid()
                or native.text(button, class_name=True).casefold() != "button"
                or not native.user.IsWindowVisible(button)
                or not native.user.IsWindowEnabled(button)
                or native.user.GetAncestor(button, 2) != handle):
            return None
    return buttons


def failure_worker_acknowledged(frame, view, parents):
    """A modal-loop exit cannot stand in for the real worker's stop/settlement."""
    if frame.working or any(parent == os.getpid() for parent in parents.values()):
        return False
    if view is None:
        return True
    session = view.session
    # A closed session may retain busy=True after its acknowledged operation.
    return not session.busy or session.operation_finished is True


def unwind_after_worker_acknowledgement(unwind, frame, view, parents, reason):
    if not failure_worker_acknowledged(frame, view, parents):
        return False
    unwind.fail(reason)
    return True


def native_window_snapshot(native, expected_owner):
    """Bounded observation only; this never admits a window or sends input."""
    row = {"expected_owner": int(expected_owner or 0), "foreground": None,
           "owner_chain": []}
    try:
        window = native.user.GetForegroundWindow()
        row["foreground"] = int(window or 0)
        seen = set()
        while window and len(row["owner_chain"]) < 8:
            handle = int(window)
            if handle in seen:
                row["owner_cycle"] = True
                break
            seen.add(handle)
            pid = native.process_id(window)
            item = {"hwnd": handle, "pid": pid}
            row["owner_chain"].append(item)
            if pid != os.getpid():
                item["foreign_process"] = True
                break  # Do not read another process's title or controls.
            item.update(class_name=native.text(window, class_name=True)[:128],
                        title=native.text(window)[:512],
                        enabled=bool(native.user.IsWindowEnabled(window)),
                        visible=bool(native.user.IsWindowVisible(window)))
            window = native.user.GetWindow(window, 4)  # GW_OWNER, read-only.
        if window and len(row["owner_chain"]) == 8:
            row["owner_chain_truncated"] = True
        if row["owner_chain"] and row["owner_chain"][0]["pid"] == os.getpid():
            row["focus"] = int(native.focus() or 0)
    except Exception as error:
        row["observation_error"] = (type(error).__name__ + ": " + str(error))[:1024]
    return row


def retain_window_snapshot(locale, observation):
    """Keep changed observations bounded without replacing the first failure."""
    rows = locale.setdefault("window_observations", [])
    if rows and rows[-1] == observation:
        return
    if len(rows) >= 64:
        locale["window_observations_truncated"] = True
        return
    rows.append(observation)



@contextmanager
def held_qualified_package(path, *, expected_identity, observation):
    """Hold the fixed original ZIP through native chooser metadata updates.

    This qualification-only reader keeps the original Windows read handle with
    FILE_SHARE_READ (no write/delete sharing), exact file/path identity and the
    independently qualified complete byte hash before and after the GUI. The
    ordinary production verified_reader is unchanged. Native FileDialog was
    observed to update only ChangeTime in run 47164233582; retain that fact as
    metadata, never as authority for changed archive bytes.
    """
    from carr_library.audio.jobs import _open_payload_file, file_identity, regular_file
    from carr_library.native_file_metadata import stream_change_time

    path = Path(path)
    initial = regular_file(path)
    if (file_identity(initial) != expected_identity or initial.st_nlink != 1
            or initial.st_size != ARCHIVE_BYTES):
        raise ValueError("The independently qualified ZIP identity changed before opening.")
    observation.update(schema="resonance-qualified-asr-held-bytes/1", status="IN_PROGRESS",
        open_contract="WINDOWS_FILE_SHARE_READ" if os.name == "nt" else "POSIX_NOFOLLOW_READ_ONLY",
        production_verified_reader="UNCHANGED",
        native_change_time_scope="OBSERVED_METADATA_ONLY",
        causal_observation_run=47164233582, causal_observation_job=144459772856,
        causal_receipt_sha256="4cbace6d5e3233beb1da691d2aac1bef083d023647dfde62b66f655e02b1b266")

    with _open_payload_file(path) as stream:
        def snapshot():
            opened, named = os.fstat(stream.fileno()), regular_file(path)
            if (file_identity(opened) != expected_identity or file_identity(named) != expected_identity
                    or opened.st_nlink != 1 or named.st_nlink != 1):
                raise ValueError("The independently qualified ZIP handle or path changed.")
            native_before = stream_change_time(stream)
            stream.seek(0)
            digest, count = sha256(), 0
            while block := stream.read(min(1024**2, ARCHIVE_BYTES + 1 - count)):
                count += len(block)
                digest.update(block)
                if count > ARCHIVE_BYTES:
                    raise ValueError("The independently qualified ZIP grew during verification.")
            opened_after, named_after = os.fstat(stream.fileno()), regular_file(path)
            native_after = stream_change_time(stream)
            if (file_identity(opened_after) != expected_identity
                    or file_identity(named_after) != expected_identity
                    or opened_after.st_nlink != 1 or named_after.st_nlink != 1
                    or native_after != native_before):
                raise ValueError("The independently qualified ZIP changed during its bounded hash read.")
            if count != ARCHIVE_BYTES or digest.hexdigest() != ARCHIVE_SHA256:
                raise ValueError("The private archive differs from its independently retained original.")
            stream.seek(0)
            return {"bytes": count, "sha256": digest.hexdigest(),
                    "identity": list(expected_identity), "native_change_time": native_after}

        observation["before"] = snapshot()
        failure = None
        try:
            yield stream
        except BaseException as error:
            failure = error
            raise
        finally:
            try:
                observation["after"] = snapshot()
                observation["native_change_time_changed"] = (
                    observation["after"]["native_change_time"] != observation["before"]["native_change_time"])
                observation["status"] = "PASS"
            except BaseException as error:
                observation["status"] = "REFUSED"
                observation["error"] = type(error).__name__ + ": " + str(error)[:1024]
                if failure is None:
                    raise
                failure.add_note("The final held-package proof also refused: " + observation["error"])


def require_report(report):
    """A partial sequence or a recognition request can never become GUI PASS."""
    if (report.get("package_sha256") != ARCHIVE_SHA256 or report.get("package_bytes") != ARCHIVE_BYTES
            or report.get("runtime_manifest_sha256") != MANIFEST_SHA256):
        raise AssertionError("The native GUI evidence belongs to another private package.")
    package_proof = report.get("held_package", {})
    if (package_proof.get("status") != "PASS"
            or package_proof.get("schema") != "resonance-qualified-asr-held-bytes/1"
            or package_proof.get("open_contract") != "WINDOWS_FILE_SHARE_READ"
            or package_proof.get("production_verified_reader") != "UNCHANGED"):
        raise AssertionError("The final independently pinned held-package proof is missing.")
    first, last = package_proof.get("before", {}), package_proof.get("after", {})
    if (any(row.get("sha256") != ARCHIVE_SHA256 or row.get("bytes") != ARCHIVE_BYTES
            for row in (first, last))
            or type(first.get("identity")) is not list or len(first["identity"]) != 5
            or first["identity"] != last.get("identity")):
        raise AssertionError("The fixed original ZIP bytes or identity changed during the actual GUI.")
    before = report.get("installed_before")
    if (type(before) is not dict or before.get("source_commit") != report.get("source_commit")
            or before.get("source_tree") != report.get("source_tree")
            or type(before.get("python_files")) is not int or before["python_files"] < 1):
        raise AssertionError("The actual installed product source proof is missing.")
    if set(report.get("locales", {})) != {"en", "uk"}:
        raise AssertionError("Both actual interface locales must complete.")
    expected = {
        "declined_install": 1, "installed": 1, "declined_select": 1,
        "selected": 2, "stopped_install": 1, "closed_active_install": 1,
    }
    for language, row in report["locales"].items():
        if (row.get("status") != "PASS" or row.get("actions") != expected
                or row.get("recognition_jobs") != 0 or row.get("owned_cleanup") != "PASS"
                or row.get("displayed") != {"model": "small", "device": "cpu", "compute_type": "int8"}
                or row.get("errors") or not row.get("keys") or not row.get("checks")):
            raise AssertionError("The complete actual native sequence did not pass: " + language)
        profile = row.get("profile", {})
        if (profile.get("engine") != "supplied-whisper" or profile.get("enabled") is not True
                or profile.get("manifest_sha256") != MANIFEST_SHA256
                or not re.fullmatch("[0-9a-f]{32}", profile.get("id", ""))):
            raise AssertionError("The real saved ASR profile is missing: " + language)
    if report.get("installed_after") != report.get("installed_before"):
        raise AssertionError("The installed application changed during GUI qualification.")


def run_probe(args, report, persist):
    from carr_library.audio.jobs import checked_directory, file_identity, regular_file
    from carr_library.audio.model_manifest import LocalModelManifest, local_path
    from carr_library.native_runtime import activate_bundled_runtime
    from carr_library import local_transcription_setup as setup
    from carr_library.installation_lease import application_lease

    native_runtime_handle = activate_bundled_runtime()
    import wx
    from carr_library.application import LibraryApp
    from carr_library.preferences import preference_file
    from carr_library.runtime_settings import EngineProfileStore
    from carr_library.transcription_service import TranscriptionService
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.transcription_dialog import show_transcription, settings_from_controls
    from carr_library.ui.transcription_labels import transcription_translator
    from carr_library.ui.studio_dialog_language import accessible_caption

    NativeWindows, installed_identity = utilities()
    native_window_belongs_to, NativeModalFailureUnwind = modal_failure_utilities()
    if (not sys.dont_write_bytecode or not sys.flags.utf8_mode
            or wx.Platform != "__WXMSW__"):
        raise RuntimeError("Use actual wxMSW and the isolated UTF-8 installed interpreter.")
    report["installed_before"] = installed_identity(args.checkout, args.source_commit, args.source_tree)
    identity = report["installed_before"]
    if (MANIFEST_SHA256 not in setup.QUALIFIED_MANIFESTS
            or setup.QUALIFIED_ARCHIVES.get(ARCHIVE_SHA256) != {
                "bytes": ARCHIVE_BYTES, "manifest_sha256": MANIFEST_SHA256}):
        raise AssertionError("The actual product has not admitted this independently qualified archive.")
    package = local_path(args.package)
    info = regular_file(package)
    if info.st_size != ARCHIVE_BYTES or info.st_nlink != 1:
        raise ValueError("Use the complete independent private ASR ZIP.")
    for candidate in (args.output, args.work):
        for retained in (Path(identity["installation_root"]), args.checkout, package):
            if candidate.is_relative_to(retained) or retained.is_relative_to(candidate):
                raise ValueError("GUI work/evidence must remain separate from product, source and input.")
    if args.output.is_relative_to(args.work) or args.work.is_relative_to(args.output):
        raise ValueError("Keep text evidence separate from the actual package-copy work directory.")

    native = NativeWindows()
    global_deadline = time.monotonic() + TOTAL_SECONDS
    complete = threading.Event()
    active = {"failure": None, "locale": None, "phase": "preflight"}
    settings_path = preference_file()
    preferences_before = settings_path.read_bytes() if settings_path.exists() else None

    def watchdog():
        if not complete.wait(TOTAL_SECONDS + 30):
            failure = {"status": "FAIL", "phase": active["phase"], "locale": active["locale"],
                       "owned_cleanup": "NOT_CONFIRMED", "error": "Actual native GUI deadline exceeded."}
            try:
                with (args.output / "watchdog-failure.json").open("x", encoding="utf-8") as stream:
                    json.dump(failure, stream, ensure_ascii=True)
                print(json.dumps(failure), flush=True)
            finally:
                # Failure only. The private carrier must retain its normal owned gate.
                os._exit(124)

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            if active["failure"] is None:
                raise
            active["failure"](traceback.format_exc())
            return True

    gui = ProbeApp(False)
    gui.SetExitOnFrameDelete(False)
    simulator = wx.UIActionSimulator()
    report["wx"] = wx.version()
    report["utility_git_blob"] = UTILITY_GIT_BLOB
    report["unwind_git_blob"] = UNWIND_GIT_BLOB
    threading.Thread(target=watchdog, daemon=True, name="native-ASR-GUI-watchdog").start()

    def run_locale(language):
        locale = {"status": "FAIL", "checks": [], "errors": [], "keys": [],
                  "actions": {"declined_install": 0, "installed": 0, "declined_select": 0,
                              "selected": 0, "stopped_install": 0, "closed_active_install": 0},
                  "owned_cleanup": "NOT_CONFIRMED", "recognition_jobs": None}
        report["locales"][language] = locale
        active["locale"] = language
        base = checked_directory(args.work / language, create=True)
        parent = checked_directory(base / "Пакети розпізнавання 🧪", create=True)
        destinations = {
            name: parent / folder for name, folder in (
                ("declined", "Відхилене встановлення 🧪"),
                ("installed", "Готове розпізнавання 🧪"),
                ("stopped", "Зупинення 🧪"),
                ("closed", "Закриття 🧪"),
            )
        }
        sentinel = parent / "existing-owner-file.txt"
        sentinel.write_bytes(b"Existing qualification-owned file; retain unchanged.")
        library = LibraryApp(base / "Бібліотека 🧪")
        workspace = library.create_workspace("Recognition setup preserves source")
        topic = library.create_topic(workspace, "Synthetic retained research")
        book = library.add_text(workspace, "Оригінал — Ω",
            "Synthetic research source. Українські дані залишаються незмінними.",
            authors=("Synthetic qualifier",), language="uk")
        source_path = library.assets.resolve(book["asset"])
        original = source_path.read_bytes()
        store = EngineProfileStore(library.root)
        if store.snapshot().profiles:
            raise AssertionError("Use a fresh library without existing engine registrations.")
        service = TranscriptionService(library.root)
        if service.jobs():
            raise AssertionError("Use a fresh library without recognition jobs.")
        frame = DesktopFrame(library, ui_language=language)
        frame._open_workspace(workspace, topic)
        frame.SetSize((1180, 1020))
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        translate = transcription_translator(frame)
        state = {"view": None, "returned": True, "done": False, "failed": False,
                 "phase": "desktop", "cleanup_deadline": None, "close_requested": False,
                 "cancelled_dialogs": set()}
        unwind = NativeModalFailureUnwind(wx, [],
            lambda window: native_window_belongs_to(window, frame))
        timer = [None]
        profile = [None]

        def checked(label, condition):
            if not condition:
                raise AssertionError(label)
            locale["checks"].append(label)
            print(language + " PASS: " + label, flush=True)

        def phase(label):
            state["phase"] = active["phase"] = label
            locale["phase"] = label
            persist()

        def panel_alive():
            view = state["view"]
            try:
                return view is not None and bool(view.dialog) and not view.dialog.IsBeingDeleted()
            except (RuntimeError, ReferenceError):
                return False

        def closed():
            return state["returned"] and not panel_alive()

        def idle():
            return (panel_alive() and not state["view"].session.busy and not frame.working)

        def no_recognition():
            view = state["view"]
            return (view is not None and view.current_job is None and view.sources == ()
                    and view.summary is None and service.jobs() == ())

        def require_unstarted():
            checked("no input preparation or recognition job was requested", no_recognition())
            checked("no recognition control is available without explicit inputs",
                    not state["view"].buttons["prepare"].IsEnabled()
                    and not state["view"].buttons["start"].IsEnabled())
            children = [pid for pid, parent_pid in native.parents().items() if parent_pid == os.getpid()]
            checked("no child process is present at the setup checkpoint", children == [])
            checked("the retained original source bytes remain exact", source_path.read_bytes() == original)

        def cleanup_state(name):
            checked(name + " left no final destination", not destinations[name].exists())
            checked(name + " removed only its owned staging tree",
                    not tuple(parent.glob(".resonance-recognition-*"))
                    and sentinel.read_bytes() == b"Existing qualification-owned file; retain unchanged.")
            checked(name + " left the verified saved profile unchanged",
                    store.snapshot().profiles == (profile[0],))

        def observe_windows(label):
            observation = {"phase": label}
            try:
                owner = state["view"].dialog.GetHandle() if panel_alive() else frame.GetHandle()
                observation.update(native_window_snapshot(native, owner))
                if panel_alive():
                    observation["transcription_status"] = state["view"].status.GetValue()[:2048]
            except Exception as error:
                observation["observation_error"] = (type(error).__name__ + ": " + str(error))[:1024]
            retain_window_snapshot(locale, observation)
            return observation

        def fail(message):
            if state["failed"]:
                if len(locale["errors"]) < 16:
                    locale["errors"].append(str(message)[:2048])
                return
            locale["failure_window"] = observe_windows("failure: " + state["phase"])
            locale["errors"].append(str(message)[:16384])
            state["failed"] = True
            state["cleanup_deadline"] = time.monotonic() + 60
            phase("normal-close-after-failure")

        def close_after_failure():
            if panel_alive():
                view = state["view"]
                owner, foreground = view.dialog.GetHandle(), native.user.GetForegroundWindow()
                if foreground != owner:
                    if not foreground or native.process_id(foreground) != os.getpid():
                        return False  # Never send cleanup input to another process.
                    title = native.text(foreground)
                    allowed = tuple(translate(value) for value in (
                        "Local recognition package", "Choose the supplied recognition ZIP",
                        "Choose the parent folder for the recognition installation",
                        "Choose the installed recognition folder"))
                    if title not in allowed:
                        return False
                    handle = native.chooser(owner, title)
                    if (not handle or not native.user.IsWindowVisible(handle)
                            or not native.user.IsWindowEnabled(handle)
                            or handle in state["cancelled_dialogs"]):
                        return False
                    if title == translate("Local recognition package"):
                        buttons = native_consent_buttons(native, handle)
                        if buttons is not None:
                            # YES_NO has no Cancel: decline through its actual No button.
                            expected = focus(buttons[1], handle)
                            if native.focus() != expected:
                                return False
                            key(wx.WXK_SPACE, handle)
                        else:
                            prompts = [window for window in wx.GetTopLevelWindows()
                                if isinstance(window, wx.Dialog)
                                and native_window_belongs_to(window, view.dialog)
                                and window.GetHandle() == handle and window.IsModal()
                                and any(isinstance(child, wx.TextCtrl)
                                    and child.GetName() == translate("Name of the new recognition folder")
                                    for child in window.GetChildren())]
                            if len(prompts) != 1:
                                return False  # Do not guess a consent button before it exists.
                            key(wx.WXK_ESCAPE, handle)
                    else:
                        key(wx.WXK_ESCAPE, handle)
                    state["cancelled_dialogs"].add(handle)
                    return False  # Let the real child dialog return before closing its parent.
                if not state["close_requested"]:
                    state["close_requested"] = True
                    view.dialog.Close()  # Production requests stop and waits for its own worker.
                    return False
                if not view.session.close_requested:
                    return False
            if unwind_after_worker_acknowledgement(unwind, frame, state["view"],
                    native.parents(), locale["errors"][0]):
                locale["failure_unwind"] = unwind.info
                persist()
                return True
            return False

        active["failure"] = fail

        def wait(predicate, label, timeout=20):
            yield predicate, label, timeout

        def focus(target, owner):
            native.require_foreground(owner)
            if hasattr(target, "SetFocus"):
                if not target.IsEnabled() or not target.IsShown():
                    raise AssertionError("The intended native control is not available.")
                target.SetFocus()
                return target.GetHandle()
            native.user.SetFocus(target)
            return target

        def key(code, owner, modifiers=wx.MOD_NONE):
            native.require_foreground(owner)
            if not simulator.Char(code, modifiers):
                raise RuntimeError("Windows refused the real keyboard event.")
            locale["keys"].append({"key": code, "modifiers": modifiers, "window": int(owner)})

        def clipboard(value):
            if not wx.TheClipboard.Open():
                raise RuntimeError("The native clipboard is unavailable.")
            try:
                if not wx.TheClipboard.SetData(wx.TextDataObject(value)):
                    raise RuntimeError("The native Unicode value could not be placed on the clipboard.")
            finally:
                wx.TheClipboard.Close()

        def paste(control, owner, value):
            expected = focus(control, owner)
            yield from wait(lambda: native.focus() == expected, "native text focus")
            clipboard(value)
            key(ord("A"), owner, wx.MOD_CONTROL)
            key(ord("V"), owner, wx.MOD_CONTROL)
            if hasattr(control, "GetValue"):
                yield from wait(lambda: control.GetValue() == value, "exact native Unicode text")
            else:
                yield from wait(lambda: native.text(control) == value, "exact common-dialog Unicode text")

        def activate(name):
            view = state["view"]
            target, owner = view.buttons[name], view.dialog.GetHandle()
            expected = focus(target, owner)
            yield from wait(lambda: native.focus() == expected, "native button focus: " + name)
            observe_windows("activate: " + name)
            key(wx.WXK_SPACE, owner)
            yield from wait(lambda: True, "native button action: " + name)

        def open_panel():
            state["view"], state["returned"] = None, False
            def ready(view):
                state["view"] = view
                view.dialog.SetSize((1100, 980))
                view.dialog.Raise()
            def show():
                try:
                    show_transcription(frame, on_ready=ready)
                except BaseException:
                    fail(traceback.format_exc())
                finally:
                    state["returned"] = True
            wx.CallAfter(show)

        def panel_ready():
            return (idle() and native.user.GetForegroundWindow() == state["view"].dialog.GetHandle()
                    and state["view"].dialog.IsModal())

        def chooser(title, *, ready=None):
            found = {}
            def present():
                observe_windows("chooser: " + title)
                handle = native.chooser(state["view"].dialog.GetHandle(), translate(title))
                if handle and (ready is None or ready(handle)):
                    found["handle"] = handle
                    return True
                return False
            yield from wait(present, "actual owned chooser: " + title)
            return found["handle"]

        def choose_archive():
            handle = yield from chooser("Choose the supplied recognition ZIP")
            # The common file picker owns the normal File name edit (Alt+N).
            key(ord("N"), handle, wx.MOD_ALT)
            yield from wait(lambda: native.address(handle) is not None, "native file-name edit")
            edit = native.address(handle)
            yield from paste(edit, handle, str(package))
            confirmation = native.confirmation(handle)
            expected = focus(confirmation, handle)
            yield from wait(lambda: native.focus() == expected, "native file Open focus")
            key(wx.WXK_SPACE, handle)

        def choose_directory(title, path):
            path = path.resolve(strict=True)
            selected_identity = path.stat()
            handle = yield from chooser(title)
            key(ord("D"), handle, wx.MOD_ALT)
            yield from wait(lambda: native.address(handle) is not None, "native directory address edit")
            address = native.address(handle)
            yield from paste(address, handle, str(path))
            key(wx.WXK_RETURN, handle)
            yield from wait(lambda: native_directory_ready(native, handle, address, path),
                            "native directory navigation finished")
            checked("the requested directory identity is unchanged before native confirmation",
                    os.path.samestat(selected_identity, path.stat()))
            confirmation = native.confirmation(handle)
            expected = focus(confirmation, handle)
            yield from wait(lambda: native.focus() == expected, "native directory confirmation focus")
            key(wx.WXK_SPACE, handle)

        def folder_name(destination):
            found = {}
            def present():
                matches = [window for window in wx.GetTopLevelWindows()
                    if isinstance(window, wx.Dialog) and window.GetParent() is state["view"].dialog
                    and window.GetTitle() == translate("Local recognition package")
                    and window.IsModal()]
                matches = [window for window in matches if any(
                    isinstance(child, wx.TextCtrl)
                    and child.GetName() == translate("Name of the new recognition folder")
                    for child in window.GetChildren())]
                if len(matches) > 1:
                    raise AssertionError("More than one native folder-name dialog appeared.")
                if not matches:
                    return False
                found["dialog"] = matches[0]
                return native.user.GetForegroundWindow() == matches[0].GetHandle()
            yield from wait(present, "real new-folder name dialog")
            dialog = found["dialog"]
            fields = [child for child in dialog.GetChildren() if isinstance(child, wx.TextCtrl)
                      and child.GetName() == translate("Name of the new recognition folder")]
            checked("the native new-folder prompt has one correctly labelled text input", len(fields) == 1)
            yield from paste(fields[0], dialog.GetHandle(), destination.name)
            button = dialog.FindWindow(wx.ID_OK)
            if not isinstance(button, wx.Button):
                raise AssertionError("The native folder-name prompt has no ordinary OK button.")
            expected = focus(button, dialog.GetHandle())
            yield from wait(lambda: native.focus() == expected, "native new-folder OK focus")
            key(wx.WXK_SPACE, dialog.GetHandle())

        def permission(approved):
            found = {}
            def ready(handle):
                buttons = native_consent_buttons(native, handle)
                if buttons is None:
                    return False
                found["buttons"] = buttons
                return True
            # Readiness shares the original single 20-second chooser deadline.
            handle = yield from chooser("Local recognition package", ready=ready)
            yes, no = found["buttons"]
            checked("the actual consent dialog defaults to No", native.focus() == no)
            expected = focus(yes if approved else no, handle)
            yield from wait(lambda: native.focus() == expected, "explicit native permission choice")
            key(wx.WXK_SPACE, handle)

        def install(destination, approved=True):
            yield from activate("package_install")
            yield from choose_archive()
            yield from choose_directory("Choose the parent folder for the recognition installation", parent)
            yield from folder_name(destination)
            yield from permission(approved)

        def select(approved=True):
            yield from activate("package_select")
            yield from choose_directory("Choose the installed recognition folder", destinations["installed"])
            yield from permission(approved)

        def require_selected():
            view = state["view"]
            profiles = store.snapshot().profiles
            checked("the real registry contains one enabled qualified ASR profile",
                    len(profiles) == 1 and profiles[0].enabled
                    and profiles[0].engine == "supplied-whisper"
                    and profiles[0].manifest_sha256 == MANIFEST_SHA256
                    and Path(profiles[0].manifest_path) == destinations["installed"] / setup.MANIFEST)
            if profile[0] is not None:
                checked("explicit reselection preserves the original profile identity", profiles[0] == profile[0])
            profile[0] = profiles[0]
            settings = settings_from_controls(view.fields)
            displayed = {name: settings[name] for name in ("model", "device", "compute_type")}
            checked("the native controls display Small/CPU/int8", displayed == {
                "model": "small", "device": "cpu", "compute_type": "int8"})
            checked("the displayed and saved runtime identities agree",
                    view.runtime_profile == (profiles[0].id, MANIFEST_SHA256)
                    and view.manifest.GetValue() == profiles[0].manifest_path
                    and view.runtime_identity.GetValue() == MANIFEST_SHA256)
            locale["displayed"] = displayed
            locale["profile"] = asdict(profiles[0])
            require_unstarted()

        def active_copy():
            if not panel_alive():
                return False
            view = state["view"]
            stamp = getattr(view, "_package_progress_stamp", None)
            if (not frame.working or not view.session.busy or view.session.kind != "install"
                    or view.session.operation_finished or stamp is None
                    or stamp[0] not in ("checking", "extracting")):
                return False
            prefix = translate("Checking recognition archive" if stamp[0] == "checking"
                               else "Installing recognition files")
            return (view.status.GetValue().startswith(prefix)
                    and view.buttons["stop"].IsEnabled()
                    and not destinations["stopped"].exists() and not destinations["closed"].exists())

        def alter_current_settings():
            view, owner = state["view"], state["view"].dialog.GetHandle()
            yield from paste(view.fields["model"], owner, "large-v3")
            for name, index in (("device", 1), ("compute_type", 2)):
                field = view.fields[name]
                expected = focus(field, owner)
                yield from wait(lambda: native.focus() == expected, "native processing choice focus")
                key(wx.WXK_HOME, owner)
                for _ in range(index):
                    key(wx.WXK_DOWN, owner)
                yield from wait(lambda field=field, index=index: field.GetSelection() == index,
                                "actual nondefault processing choice")
            selected = settings_from_controls(view.fields)
            checked("native input selected explicit nondefault model/device before package admission",
                    (selected["model"], selected["device"], selected["compute_type"]) == (
                        "large-v3", "cuda", "float16"))

        def sequence():
            yield from wait(lambda: native.user.GetForegroundWindow() == frame.GetHandle(),
                            "real desktop foreground")
            open_panel()
            yield from wait(panel_ready, "localized modal transcription panel and initial worker settlement")
            checked("actual transcription workspace has both named native package actions",
                    all(state["view"].buttons[name].GetName() == accessible_caption(translate(label)).replace("...", "")
                        for name, label in (("package_install", "Install recognition package... (&Z)"),
                                            ("package_select", "Select installed recognition package... (&Y)"))))
            require_unstarted()
            generation = state["view"].session.generation
            yield from install(destinations["declined"], approved=False)
            yield from wait(panel_ready, "declined install returned to the real workspace")
            checked("declined native permission submitted no installation worker",
                    state["view"].session.generation == generation
                    and store.snapshot().profiles == () and not destinations["declined"].exists()
                    and not tuple(parent.glob(".resonance-recognition-*")))
            locale["actions"]["declined_install"] += 1
            yield from alter_current_settings()
            generation = state["view"].session.generation
            yield from install(destinations["installed"])
            yield from wait(lambda: idle() and state["view"].runtime_profile is not None,
                            "genuine archive installation and saved profile", timeout=180)
            checked("installation used exactly one ordinary background submission",
                    state["view"].session.generation == generation + 1
                    and state["view"].session.operation_finished)
            require_selected()
            locale["actions"]["installed"] += 1
            generation = state["view"].session.generation
            yield from select(approved=False)
            yield from wait(panel_ready, "declined existing-folder selection returned")
            checked("declined selection did not start verification or change registration",
                    state["view"].session.generation == generation
                    and store.snapshot().profiles == (profile[0],))
            locale["actions"]["declined_select"] += 1
            generation = state["view"].session.generation
            yield from select()
            yield from wait(lambda: idle() and state["view"].session.operation_finished
                            and state["view"].session.generation == generation + 1,
                            "real existing-folder verification and selection", timeout=180)
            require_selected()
            locale["actions"]["selected"] += 1

            yield from install(destinations["stopped"])
            yield from wait(active_copy, "actual archive worker entered before native Stop", timeout=30)
            yield from activate("stop")
            yield from wait(lambda: idle() and state["view"].session.operation_finished,
                            "normal Stop acknowledges worker settlement", timeout=60)
            checked("Stop retained the visible modal and actual cancellation request",
                    panel_alive() and state["view"].session.cancel.is_set())
            cleanup_state("stopped")
            require_selected()
            locale["actions"]["stopped_install"] += 1

            yield from install(destinations["closed"])
            yield from wait(active_copy, "actual archive worker entered before normal Close", timeout=30)
            view = state["view"]
            checked("normal Close is requested with the real worker still active",
                    view.session.busy and frame.working and not view.session.operation_finished)
            view.dialog.Close()
            checked("Close waits for the actual background operation",
                    panel_alive() and view.session.close_requested and view.session.cancel.is_set())
            yield from wait(lambda: closed() and not frame.working and view.session.operation_finished,
                            "normal close and owned cleanup complete", timeout=60)
            cleanup_state("closed")
            locale["actions"]["closed_active_install"] += 1
            yield from wait(lambda: native.user.GetForegroundWindow() == frame.GetHandle(),
                            "desktop regains foreground after owned close")
            open_panel()
            yield from wait(panel_ready, "new modal reads the original saved library")
            checked("reopening does not start recognition or silently choose a runtime",
                    state["view"].runtime_profile is None and not state["view"].manifest_path
                    and store.snapshot().profiles == (profile[0],))
            generation = state["view"].session.generation
            yield from select()
            yield from wait(lambda: idle() and state["view"].runtime_profile is not None
                            and state["view"].session.operation_finished
                            and state["view"].session.generation == generation + 1,
                            "reopened native folder selection", timeout=180)
            require_selected()
            locale["actions"]["selected"] += 1
            state["view"].dialog.Close()
            yield from wait(lambda: closed() and not frame.working, "normal final modal close")
            checked("all original source bytes and the actual desktop scope survived",
                    source_path.read_bytes() == original and frame.library is library
                    and frame.active == (workspace, topic) and not frame._closing)
            checked("completed setup retained only the intended final installation",
                    destinations["installed"].is_dir()
                    and all(not destinations[name].exists() for name in ("declined", "stopped", "closed"))
                    and not tuple(parent.glob(".resonance-recognition-*")))
            locale["recognition_jobs"] = len(service.jobs())
            checked("no recognition job was created by any setup action", locale["recognition_jobs"] == 0)
            state["done"] = True
            gui.ExitMainLoop()

        pending = {"item": None, "deadline": None}
        script = iter(sequence())

        def tick():
            try:
                if state["failed"]:
                    if time.monotonic() >= state["cleanup_deadline"]:
                        locale["owned_cleanup"] = "NOT_CONFIRMED"
                        persist()
                        return
                    if close_after_failure():
                        return  # The bounded reviewed unwind owns the next callback.
                else:
                    if time.monotonic() >= global_deadline:
                        raise TimeoutError("The actual native ASR package sequence exceeded its deadline.")
                    waiting = pending["item"]
                    if waiting is not None:
                        if waiting[0]():
                            pending["item"] = None
                        elif time.monotonic() >= pending["deadline"]:
                            raise TimeoutError("Timed out: " + waiting[1])
                    if pending["item"] is None:
                        try:
                            item = next(script)
                        except StopIteration:
                            gui.ExitMainLoop()
                            return
                        pending["item"], pending["deadline"] = item, time.monotonic() + item[2]
                        phase(item[1])
            except BaseException:
                fail(traceback.format_exc())
            timer[0] = wx.CallLater(25, tick)

        try:
            wx.CallAfter(tick)
            try:
                gui.MainLoop()
            finally:
                unwind.stop([timer[0]] if timer[0] is not None else [])
            if not state["done"] or locale["errors"]:
                raise AssertionError("The complete native ASR sequence did not pass.")
            checked("the exact profile inventory remains complete after cancel/close",
                    LocalModelManifest.load(destinations["installed"] / setup.MANIFEST,
                        engine="supplied-whisper", expected_sha256=MANIFEST_SHA256).verify(
                            require_complete=True, require_unlinked=True)["manifest_sha256"] == MANIFEST_SHA256)
            checked("the fresh registry reopens the same verified profile",
                    EngineProfileStore(library.root).review(profile[0].id).manifest.manifest_sha256 == MANIFEST_SHA256)
            frame.Close()
            gui.ProcessPendingEvents()
            checked("desktop normal close succeeds after real worker settlement", frame._closing)
            locale["owned_cleanup"] = "PASS"
            locale["status"] = "PASS"
        finally:
            if timer[0] is not None:
                timer[0].Stop()
            settled = failure_worker_acknowledged(frame, state["view"], native.parents())
            if (not settled or (panel_alive() and not state["done"])
                    or (state["failed"] and not closed())
                    or (unwind.info["started"] and not unwind.info["finished"])):
                locale["owned_cleanup"] = "NOT_CONFIRMED"
            else:
                if bool(frame) and not frame.IsBeingDeleted() and not frame._closing:
                    frame.Close()
                    gui.ProcessPendingEvents()
                if state["failed"] and frame._closing:
                    locale["owned_cleanup"] = "PASS"
            persist()
            active["failure"] = None

    package_proof = report["held_package"] = {}
    with held_qualified_package(package, expected_identity=file_identity(info),
                                observation=package_proof) as held:
        with ZipFile(held) as archive:
            expanded = sum(row.file_size for row in archive.infolist())
        if not 0 < expanded <= setup.MAX_EXPANDED_BYTES:
            raise ValueError("The fixed package has an unexpected expanded byte count.")
        if shutil.disk_usage(args.work).free < 2 * expanded + 512 * 1024**2:
            raise OSError("The native two-locale qualification lacks space for both real installations.")
        report["package_sha256"], report["package_bytes"] = ARCHIVE_SHA256, ARCHIVE_BYTES
        report["expanded_bytes_per_installation"] = expanded
        persist()
        with application_lease(prefix=Path(sys.prefix)):
            for language in ("en", "uk"):
                run_locale(language)
            report["installed_after"] = installed_identity(args.checkout, args.source_commit, args.source_tree)
            if (settings_path.read_bytes() if settings_path.exists() else None) != preferences_before:
                raise AssertionError("Recognition setup changed unrelated application preferences.")
    require_report(report)
    complete.set()
    del native_runtime_handle


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "package", "work", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--source-tree", required=True)
    args = parser.parse_args(argv)
    if any(re.fullmatch("[0-9a-f]{40}", value) is None for value in (args.source_commit, args.source_tree)):
        parser.error("Use exact complete source commit and tree identities.")
    args.checkout = args.checkout.resolve(strict=True)
    args.package = args.package.absolute()
    args.output, args.work = args.output.absolute(), args.work.absolute()
    args.output.mkdir(parents=False, exist_ok=False)
    args.work.mkdir(parents=False, exist_ok=False)
    report = {"schema": "resonance-transcription-package-gui/1", "status": "FAIL",
              "source_commit": args.source_commit, "source_tree": args.source_tree,
              "runtime_manifest_sha256": MANIFEST_SHA256, "locales": {},
              "native_gui": "NOT_RUN", "recognition_inference": "NOT_RUN_BY_THIS_GUI_QUALIFICATION",
              "owner_inference_qualification": "REQUIRED_SEPARATELY",
              "nvda": "NOT_RUN", "physical_audio": "NOT_RUN", "errors": []}
    target = args.output / "qualification.json"
    writing = threading.RLock()

    def persist():
        with writing:
            raw = json.dumps(report, ensure_ascii=True, indent=2, default=str) + "\n"
            if len(raw.encode("utf-8")) > 512 * 1024:
                raise RuntimeError("The actual native GUI evidence exceeds its bound.")
            target.write_text(raw, encoding="utf-8")

    persist()
    try:
        run_probe(args, report, persist)
        report["native_gui"] = report["status"] = "PASS"
    except BaseException:
        report["errors"].append(traceback.format_exc()[:32768])
        report["status"] = "FAIL"
    finally:
        persist()
    print(json.dumps(report, ensure_ascii=True, default=str), flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
