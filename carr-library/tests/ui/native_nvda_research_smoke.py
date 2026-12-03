"""Actual NVDA speech and native keyboard acceptance on disposable research data.

Run with Windows and the pinned portable NVDA created by the accompanying CI:
  python -I -B tests/ui/native_nvda_research_smoke.py --nvda-root DIR --output DIR

The default imports the installed application. --source is an explicit checkout
debugging mode, recorded separately. This starts its own temporary NVDA profile
and refuses to run while any NVDA instance is already active. The observer sees
the screen reader's own focus and pre-synthesizer speech events; no application
label is substituted for speech. No real user material or external API is used.
Automated speech output is distinct from human listening and physical devices.
The explicit text mode observes NVDA-generated text with its bundled No speech
output driver. It does not qualify audio synthesis or replace the eSpeak mode.
"""
from argparse import ArgumentParser
import ctypes
from ctypes import wintypes
import gc
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from types import SimpleNamespace
import traceback


NVDA_VERSION = "2026.3.2"
QUOTE = "Railway libraries support academic research."
RAW_SOURCE = QUOTE + " Український оригінал залишається незмінним."
DRAFT = "Unsaved NVDA research note remains separate."


def read_events(path):
    if not path.is_file():
        return []
    raw = path.read_bytes()
    # A writer may have flushed a prefix while the last record is still being
    # written. Completed malformed records fail; an incomplete tail is retried.
    return [json.loads(line) for line in raw.split(b"\n")[:-1] if line]


def start_nvda(root, profile, log, requested_synth):
    executable = root / "nvda.exe"
    if not executable.is_file():
        raise FileNotFoundError("Portable NVDA executable is absent.")
    running = subprocess.run([str(executable), "--check-running"], timeout=15,
                             check=False, capture_output=True)
    if running.returncode == 0:
        raise RuntimeError("Another NVDA instance is active; it will not be stopped or reconfigured.")
    if running.returncode != 1:
        raise RuntimeError(f"NVDA running-state check failed: {running.returncode}.")
    profile.mkdir()
    plugin_dir = profile / "scratchpad" / "globalPlugins"
    plugin_dir.mkdir(parents=True)
    shutil.copyfile(Path(__file__).with_name("nvda_capture_plugin.py"),
                    plugin_dir / "resonanceAcceptance.py")
    (profile / "nvda.ini").write_text(
        "[general]\n"
        "language = en\n"
        "showWelcomeDialogAtStartup = False\n"
        "saveConfigurationOnExit = False\n"
        "[update]\n"
        "autoCheck = False\n"
        "startupNotification = False\n"
        "[development]\n"
        "enableScratchpadDir = True\n"
        "[speech]\n"
        f"synth = {requested_synth}\n"
        "[[espeak]]\n"
        "rate = 100\n"
        "volume = 100\n"
        "[keyboard]\n"
        "speakTypedCharacters = False\n"
        "speakTypedWords = False\n",
        encoding="utf-8")
    process = subprocess.Popen([str(executable), "--minimal", "--no-sr-flag",
                                "--config-path=" + str(profile),
                                "--log-file=" + str(log), "--log-level=12"])
    events_path = profile / "resonance-speech.jsonl"
    deadline = monotonic() + 40
    try:
        while monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"Owned NVDA exited during startup: {process.returncode}.")
            ready = [row for row in read_events(events_path) if row["kind"] == "ready"]
            if ready:
                if (len(ready) != 1 or ready[0]["nvda_version"] != NVDA_VERSION
                        or ready[0]["pid"] != process.pid
                        or Path(ready[0]["executable_path"]).resolve() != executable.resolve()
                        or Path(ready[0]["config_path"]).resolve() != profile.resolve()
                        or Path(ready[0]["observer_path"]).resolve() !=
                        (plugin_dir / "resonanceAcceptance.py").resolve()):
                    raise RuntimeError("Unexpected or duplicated owned NVDA identity: " + repr(ready))
                if ready[0]["synth"] != requested_synth:
                    raise RuntimeError("Requested bundled NVDA driver was not selected: " + repr(ready))
                return process, events_path, ready[0]
            sleep(0.1)
        raise TimeoutError("NVDA did not start its speech observer within 40 seconds.")
    except BaseException:
        # Startup ownership was not established. Stop this process handle only,
        # without sending NVDA's global quit command to any unrelated process.
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=15)
        raise


def stop_owned_nvda(process):
    """Use NVDA's normal WM_QUIT route only for this process's actual window."""
    if process.poll() is not None:
        raise RuntimeError(f"Owned NVDA exited before normal shutdown: {process.returncode}.")
    user32 = ctypes.windll.user32
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    try:
        handle = user32.FindWindowW("wxWindowClassNR", "NVDA")
        owner = wintypes.DWORD()
        if (not handle or not user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
                or owner.value != process.pid):
            raise RuntimeError("The live NVDA window is not owned by this acceptance process.")
        # This is the same normal shutdown message used by the pinned NVDA
        # --quit command, with the target PID checked before dispatch.
        if not user32.PostMessageW(handle, 0x0012, 0, 0):
            raise RuntimeError("Owned NVDA did not accept its normal shutdown message.")
        process.wait(timeout=15)
        if process.returncode != 0:
            raise RuntimeError(f"Owned NVDA shutdown returned {process.returncode}.")
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=15)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--nvda-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ui-language", choices=("en", "uk"), default="en")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--speech-output", choices=("espeak", "text"), default="espeak",
                        help="text observes actual NVDA-generated text with its bundled No speech driver; it does not qualify audio")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    requested_synth = "espeak" if args.speech_output == "espeak" else "silence"
    event_kind = "synth_speech" if args.speech_output == "espeak" else "generated_speech"
    report = {"status": "FAIL", "ui_language": args.ui_language,
              "nvda_ui_language": "en", "manual_listening": "NOT_RUN",
              "physical_audio": "NOT_RUN", "physical_keyboard": "NOT_RUN",
              "speech_output": args.speech_output, "requested_synth": requested_synth,
              "acceptance_scope": ("native keyboard and NVDA synthesizer input"
                                   if args.speech_output == "espeak" else
                                   "native keyboard and NVDA generated text; audio synthesis excluded"),
              "speech_observation": ("NVDA pre_synthSpeak with unchanged eSpeak driver"
                                     if args.speech_output == "espeak" else
                                     "NVDA pre_speech with unchanged bundled No speech driver"),
              "checks": [], "failures": []}
    process = None
    gui = frame = None
    try:
        if sys.platform != "win32":
            raise RuntimeError("This acceptance requires actual Windows.")
        if args.source is not None:
            args.source = args.source.resolve()
            sys.path[:0] = [str(args.source / "src"), str(args.source)]
        import wx
        import carr_library.application as app_module
        import carr_library.ui.desktop_app as desktop_module
        import carr_library.ui.federated_search as federated_module
        import carr_library.ui.checked_list_accessibility as checked_module
        import carr_library.ui.academic_library_dialog as academic_module
        import carr_library.ui.word_citations_dialog as word_module
        import carr_library.ui.ocr_model_manager as ocr_module
        import carr_library.ui.search_panel as search_panel_module
        import carr_library.ui.evidence_panel as evidence_module
        import carr_library.ui.research_actions as research_module
        import carr_library.ui.reading_desk as reader_module
        import carr_library.ui.audio_studio as studio_module
        import carr_library.ui.topic_panel as topic_module
        import carr_library.ui.workspace_shell as workspace_module
        import carr_library.ui.catalog_panel as catalog_module
        from carr_library.citations.bibliography_workbench import BibliographyWorkbench, StylePreview
        from carr_library.extract.ocr_model_store import OcrModelStore
        from carr_library.application import LibraryApp
        from carr_library.ui.desktop_app import DesktopFrame

        checkout = Path(__file__).resolve().parents[2]
        modules = (app_module, desktop_module, federated_module, checked_module,
                   academic_module, word_module, ocr_module, search_panel_module,
                   evidence_module, research_module, reader_module, studio_module,
                   topic_module, workspace_module, catalog_module)
        origins = {m.__name__: {"path": str(Path(m.__file__).resolve()),
                   "sha256": sha256(Path(m.__file__).read_bytes()).hexdigest()} for m in modules}
        if args.source is None and any(Path(v["path"]).is_relative_to(checkout) for v in origins.values()):
            raise AssertionError("Installed acceptance imported application code from the checkout.")
        report.update(python=sys.version, windows=platform.platform(), wx=wx.version(),
                      source_override=str(args.source) if args.source else None, origins=origins)
        process, events_path, identity = start_nvda(args.nvda_root.resolve(), output / "profile",
                                                  output / "nvda.log", requested_synth)
        report["nvda"] = identity
        report["nvda_profile_sha256"] = sha256((output / "profile" / "nvda.ini").read_bytes()).hexdigest()
        report["observer_sha256"] = sha256(Path(identity["observer_path"]).read_bytes()).hexdigest()
        failures = report["failures"]
        timers = []
        marks = {}
        actions = []
        state = {}

        def fail(reason):
            failures.append(reason)
            for timer in timers:
                timer.Stop()
            timers.clear()
            for window in reversed(list(wx.GetTopLevelWindows())):
                try:
                    if isinstance(window, wx.Dialog) and window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
                except RuntimeError:
                    pass
            # ExitMainLoop targets the currently active modal loop. Schedule the
            # outer loop's exit so it also stops immediately after modal unwind.
            main_loop = gui.GetMainLoop()
            if main_loop is not None:
                main_loop.ScheduleExit(1)

        class ProbeApp(wx.App):
            def OnExceptionInMainLoop(self):
                fail(traceback.format_exc())
                return False

        gui = ProbeApp(False)
        simulator = wx.UIActionSimulator()
        foreground = ctypes.windll.user32.GetForegroundWindow
        foreground.restype = ctypes.c_void_p

        def check(name, condition):
            if not condition:
                raise AssertionError(name)
            report["checks"].append(name)
            print("PASS: " + name, flush=True)

        def speech_since(mark):
            return [row for row in read_events(events_path)[marks[mark]:]
                    if row["kind"] == event_kind
                    and row.get("focus", {}).get("process_id") == os.getpid()]

        def mark(name):
            marks[name] = len(read_events(events_path))

        def spoken(mark_name, required):
            text = " ".join(row["text"] for row in speech_since(mark_name))
            return all(part.casefold() in text.casefold() for part in required)

        def affirmative_checked(mark_name):
            # A "not checked" utterance must never satisfy the checked oracle.
            return any(re.search(r"\bchecked\b",
                                 re.sub(r"\bnot\s+checked\b", "", row["text"].casefold()))
                       for row in speech_since(mark_name))

        def press(code, modifiers=wx.MOD_NONE):
            focus = wx.Window.FindFocus()
            owner = wx.GetTopLevelParent(focus) if focus is not None else None
            if owner is None or foreground() != owner.GetHandle():
                raise RuntimeError("The tested window does not own native foreground input.")
            if not simulator.Char(code, modifiers):
                raise RuntimeError("Windows did not accept the requested keyboard event.")
            actions.append({"key": code, "modifiers": modifiers})

        def type_query(text):
            if not simulator.Text(text.encode("ascii")):
                raise RuntimeError("Windows did not accept typed synthetic query text.")
            actions.append({"typed_ascii": text})

        def named(window, name):
            pending = [window]
            found = []
            while pending:
                current = pending.pop()
                if current.GetName() == name:
                    found.append(current)
                pending.extend(current.GetChildren())
            if len(found) != 1:
                raise AssertionError(f"Expected exactly one native control named {name!r}, got {len(found)}.")
            return found[0]

        def modal(title):
            return next((w for w in wx.GetTopLevelWindows()
                         if isinstance(w, wx.Dialog) and w.IsShown() and w.GetTitle() == title), None)

        en = args.ui_language == "en"
        captions = {
            "center": "Research Search Center" if en else "Центр наукового пошуку",
            "query": "Search query (Enter starts search)" if en else "Пошуковий запит (Enter запускає пошук)",
            "libraries": "Libraries to search (Space selects)" if en else "Бібліотеки для пошуку (пробіл позначає)",
            "results": "Search results with library and verification status" if en else "Результати пошуку з бібліотекою та станом перевірки",
            "details": "Selected source details, excerpt and verification status" if en else "Відомості про джерело, уривок і стан перевірки",
            "context": "Verified original source context" if en else "Перевірений контекст оригінального джерела",
            "quote": "Copy quotation" if en else "Копіювати цитату",
            "status": "Search Center status" if en else "Стан центру пошуку",
        }

        # Each yielded condition is bounded independently; modal windows run
        # their real native event loops while wx timers drive subsequent keys.
        def wait(predicate, label, timeout=12):
            yield (predicate, label, timeout)

        def speech(mark_name, parts, label):
            yield from wait(lambda: spoken(mark_name, parts), "NVDA speech: " + label)
            rows = speech_since(mark_name)
            report.setdefault("speech_assertions", []).append({
                "name": label, "required_text": parts,
                "sequences": [r["sequence"] for r in rows],
                "actual_text": [r["text"] for r in rows],
            })

        with TemporaryDirectory(prefix="resonance-nvda-fixture-") as temporary:
            root = Path(temporary)
            library = LibraryApp(root / "library")
            workspace = library.create_workspace("NVDA synthetic library")
            topic = library.create_topic(workspace, "NVDA synthetic topic")
            imported = library.add_text(workspace, "NVDA source title", RAW_SOURCE,
                                        authors=("NVDA synthetic author",), language="en")
            hit, = library.search(workspace, "Railway", result_mode="short")
            check("fixture short quotation is the exact immutable source sentence", hit.quote == QUOTE)
            evidence_id = library.save_hit(workspace, topic, hit.ref, hit.revision, "Saved note.")
            before_evidence = library.evidence(workspace, topic)
            before_source = library.assets.resolve(imported["asset"]).read_bytes()
            academic = academic_module.AcademicController(library, workspace)
            reference = academic.create({"title": "NVDA bibliography source", "authors": ("Олена",)})
            reference_snapshot = academic.export(identity=reference.id, format="csl-json", include_notes=False)
            style_preview = StylePreview(workspace, reference.id,
                sha256(reference_snapshot.encode("utf-8")).hexdigest(),
                "apa", "en-US", "literal", (reference.title,), None)
            workbench = BibliographyWorkbench(academic)
            frame = DesktopFrame(library, ui_language=args.ui_language)
            frame._open_workspace(workspace, topic)
            frame.SetSize((1180, 980))
            gui.SetTopWindow(frame)
            frame.Show()
            frame.Raise()


            def secondary_scope():
                if frame.library is not library or frame.active != (workspace, topic):
                    raise RuntimeError("The live research scope changed before opening a native checklist.")

            def dialog_action(key, factory):
                def show():
                    secondary_scope()
                    dialog = factory()
                    state[key + "_dialog"] = dialog
                    try:
                        return dialog.ShowModal()
                    finally:
                        dialog.Destroy()
                return show

            def check_dialog(key, show, find_dialog, get_control, *, cancel_result):
                # These are actual production dialogs over isolated fixture
                # metadata. We only change local selections and then cancel;
                # no Word operation, import, approval or model install is run.
                state[key + "_closed"] = False
                def present():
                    try:
                        state[key + "_return"] = show()
                    except BaseException:
                        fail(traceback.format_exc())
                    finally:
                        state[key + "_closed"] = True
                wx.CallAfter(present)
                yield from wait(lambda: find_dialog() is not None
                                and find_dialog().IsShown(), key + " native dialog")
                dialog = find_dialog()
                control = get_control(dialog)
                check(key + " uses its actual checked-state provider",
                      isinstance(control, wx.CheckListBox)
                      and bool(getattr(control, "_research_checked_accessible", None)))
                for _ in range(24):
                    if wx.Window.FindFocus() == control:
                        break
                    previous = wx.Window.FindFocus()
                    press(wx.WXK_TAB)
                    yield from wait(lambda: wx.Window.FindFocus() != previous,
                                    key + " native Tab focus delivery", 3)
                check(key + " checklist is reachable by Tab", wx.Window.FindFocus() == control)
                press(wx.WXK_HOME)
                yield from wait(lambda: control.GetSelection() == 0, key + " first native item")
                check(key + " has no automatic first-item approval", not control.IsChecked(0))
                item_name = control.GetString(0)
                for checked in (True, False):
                    phase = key + ("_checked" if checked else "_unchecked")
                    mark(phase)
                    press(wx.WXK_SPACE)
                    yield from wait(lambda: control.IsChecked(0) == checked,
                                    key + " Space updates the owned native value")
                    yield from speech(phase, ["checked" if checked else "not checked"],
                                      key + (" checked" if checked else " unchecked"))
                    if checked:
                        yield from wait(lambda: affirmative_checked(phase),
                                        key + " affirmative checked announcement")
                    check(key + " NVDA sees the exact item and checked state " + str(checked),
                          any(row["focus"]["role"] == "CHECKBOX"
                              and row["focus"]["name"] == item_name
                              and ("CHECKED" in row["focus"]["states"]) == checked
                              for row in speech_since(phase)))
                check(key + " selection returns to its original unchecked state",
                      tuple(control.GetCheckedItems()) == ())
                if key == "ocr_models":
                    for attribute, caption in (
                            ("summary", "Selected models and disk-size estimate"),
                            ("details", "Selected model details and verified catalogue identity"),
                            ("source", "Offline model source folder"),
                            ("status", "OCR model installation status and errors")):
                        field = getattr(dialog, attribute)
                        phase = key + "_" + attribute
                        mark(phase)
                        for _ in range(20):
                            if wx.Window.FindFocus() == field:
                                break
                            previous = wx.Window.FindFocus()
                            press(wx.WXK_TAB)
                            yield from wait(lambda: wx.Window.FindFocus() != previous,
                                            phase + " native Tab delivery", 3)
                        check(phase + " is a keyboard-reachable read-only field",
                              wx.Window.FindFocus() == field and not field.IsEditable())
                        yield from speech(phase, [caption], phase + " field name")
                        check(phase + " has its exact NVDA edit-field name",
                              any(row["focus"]["role"] == "EDITABLETEXT"
                                  and row["focus"]["name"] == caption
                                  for row in speech_since(phase)))
                press(wx.WXK_ESCAPE)
                yield from wait(lambda: state[key + "_closed"], key + " native Escape")
                check(key + " closes without an operation or approval",
                      state[key + "_return"] == cancel_result)
                report.setdefault("checklist_dialogs", []).append(key)

            def tab_to(control, label):
                for _ in range(64):
                    if wx.Window.FindFocus() == control:
                        return
                    previous = wx.Window.FindFocus()
                    press(wx.WXK_TAB)
                    yield from wait(lambda: wx.Window.FindFocus() != previous,
                                    label + " native Tab delivery", 3)
                raise AssertionError(label + " is not reachable by native Tab.")

            def select_section(page, label):
                for _ in range(frame.book.GetPageCount()):
                    selected = frame.book.GetSelection()
                    if frame.book.GetPage(selected) == page:
                        return
                    press(wx.WXK_TAB, wx.MOD_CONTROL)
                    yield from wait(lambda: frame.book.GetSelection() != selected,
                                    label + " native Ctrl+Tab section change", 3)
                raise AssertionError(label + " is not reachable by native Ctrl+Tab.")

            def field_observed(phase, control, caption, role, readonly=None):
                check(phase + " has its exact focused application control",
                      wx.Window.FindFocus() == control and control.GetName() == caption)
                if readonly is not None:
                    check(phase + " has its actual editability",
                          control.IsEditable() == (not readonly))
                yield from speech(phase, [caption], phase + " native field name")
                check(phase + " has its exact NVDA name, role and state",
                      any(row["focus"]["role"] == role
                          and row["focus"]["name"] == caption
                          and (readonly is None or
                               ("READONLY" in row["focus"]["states"]) == readonly)
                          for row in speech_since(phase)))

            def sequence():
                yield from wait(lambda: not frame.working and frame.evidence is not None
                                and frame.evidence.displayed is not None
                                and frame.evidence.displayed.evidence_id == evidence_id,
                                "initial evidence load")
                frame._restore_note_focus()
                frame.evidence.note.SetValue(DRAFT)
                # Set one initial focus anchor. Every later navigation and
                # activation is an OS keyboard event, not a handler invocation.
                frame.evidence.note.SetFocus()
                yield from wait(lambda: wx.Window.FindFocus() == frame.evidence.note,
                                "initial unsaved research note")
                mark("open")
                press(ord("F"), wx.MOD_CONTROL | wx.MOD_ALT)
                yield from wait(lambda: modal(captions["center"]), "Search Center accelerator")
                center = state["center"] = modal(captions["center"])
                query = named(center, captions["query"])
                libraries = named(center, captions["libraries"])
                results = named(center, captions["results"])
                details = named(center, captions["details"])
                status = named(center, captions["status"])
                # Read the live production owner without replacing any factory,
                # event handler, selection or source operation. The action keeps
                # this ordinary Python instance alive during its real ShowModal.
                owners = tuple(obj for obj in gc.get_objects()
                               if type(obj) is federated_module.NativeSearchCenter
                               and obj.window is center)
                check("the native Search Center has one exact production owner", len(owners) == 1)
                native = owners[0]
                controller = native.controller
                check("source observation belongs to the actual native controls",
                      controller.view is native and controller.frame is frame
                      and native.query is query and native.results is results
                      and native.details is details and native.status is status)
                check("native accelerator opens the production Search Center", center.IsModal())
                yield from wait(lambda: wx.Window.FindFocus() == query, "initial query focus")
                yield from speech("open", [captions["center"], captions["query"]], "dialog and search input")
                check("NVDA names the actual query edit field exactly",
                      any(row["focus"]["role"] == "EDITABLETEXT"
                          and row["focus"]["name"] == captions["query"]
                          for row in speech_since("open")))
                mark("libraries")
                press(wx.WXK_TAB, wx.MOD_SHIFT)
                yield from wait(lambda: wx.Window.FindFocus() == libraries, "Shift+Tab to libraries")
                press(wx.WXK_HOME)
                yield from speech("libraries", ["NVDA synthetic library"], "selected source library")
                check("the current library alone starts checked", list(libraries.GetCheckedItems()) == [0])
                mark("unchecked")
                press(wx.WXK_SPACE)
                yield from wait(lambda: not libraries.IsChecked(0), "Space unchecks source")
                yield from speech("unchecked", ["not checked"], "unchecked source state")
                check("NVDA observes an actual unchecked checkbox item",
                      any(row["focus"]["role"] == "CHECKBOX"
                          and row["focus"]["name"] == libraries.GetString(0)
                          and "CHECKED" not in row["focus"]["states"]
                          for row in speech_since("unchecked")))
                mark("checked")
                press(wx.WXK_SPACE)
                yield from wait(lambda: libraries.IsChecked(0), "Space checks source")
                yield from speech("checked", ["checked"], "checked source state")
                yield from wait(lambda: affirmative_checked("checked"),
                                "NVDA explicitly announces the checked state")
                check("NVDA observes the actual checked checkbox state",
                      any(row["focus"]["role"] == "CHECKBOX"
                          and row["focus"]["name"] == libraries.GetString(0)
                          and "CHECKED" in row["focus"]["states"]
                          for row in speech_since("checked")))
                press(wx.WXK_TAB)
                yield from wait(lambda: wx.Window.FindFocus() == query, "Tab returns to query")
                type_query("Railway")
                yield from wait(lambda: query.GetValue() == "Railway", "typed query")
                mark("results")
                press(wx.WXK_RETURN)
                yield from wait(lambda: not frame.working and results.GetCount() == 1
                                and wx.Window.FindFocus() == results, "source search and result focus", 20)
                yield from speech("results", ["NVDA source title", "NVDA synthetic author"], "source result identity")
                session = controller.service.current
                check("the selected native row belongs to the completed short-quotation search",
                      not controller.running and results.GetSelection() == 0
                      and len(controller.rows) == 1 and session is not None
                      and session.query == "Railway" and session.mode == "phrase"
                      and session.result_mode == "short" and session.workspaces == (workspace,)
                      and len(session.hits) == 1 and session.hits[0] is controller.rows[0])
                native_hit = controller.rows[0]

                def selected_identity():
                    result = native_hit.result
                    return {"session": native_hit.session_id, "workspace": result.workspace,
                            "ref": result.ref, "revision": result.revision,
                            "edition_id": result.edition_id, "quote": result.quote,
                            "verified": result.verified}

                selected_source = selected_identity()
                check("the selected native source has the exact quotation and fixture identity",
                      selected_source["session"] == session.id
                      and selected_source["workspace"] == workspace
                      and isinstance(selected_source["ref"], str) and bool(selected_source["ref"])
                      and selected_source["revision"] == hit.revision
                      and selected_source["edition_id"] == hit.edition_id
                      and selected_source["quote"] == QUOTE
                      and selected_source["verified"] is True)
                report["selected_native_source"] = selected_source
                mark("details")
                press(wx.WXK_TAB)
                yield from wait(lambda: wx.Window.FindFocus() == details, "Tab to source details")
                yield from speech("details", [captions["details"]], "read-only details name")
                check("NVDA names the actual source details field exactly",
                      any(row["focus"]["role"] == "EDITABLETEXT"
                          and row["focus"]["name"] == captions["details"]
                          for row in speech_since("details")))
                check("details contain the exact immutable quotation", hit.quote in details.GetValue())
                check("source details are native read-only text", not details.IsEditable())
                # NVDA deliberately announces only the character count for a
                # selection of 512 or more characters. Read through the normal
                # native caret instead; keep the exact-quotation speech oracle.
                def details_speech(mark_name):
                    return [row for row in speech_since(mark_name)
                            if row["focus"]["role"] == "EDITABLETEXT"
                            and row["focus"]["name"] == captions["details"]
                            and "READONLY" in row["focus"]["states"]]

                def quotation_read():
                    # A wrapped native line may span multiple speech events.
                    text = " ".join(row["text"] for row in details_speech("excerpt"))
                    return QUOTE.casefold() in text.casefold()

                mark("excerpt")
                mark("excerpt_home")
                press(wx.WXK_HOME, wx.MOD_CONTROL)
                yield from wait(lambda: details.GetInsertionPoint() == 0
                                and bool(details_speech("excerpt_home")),
                                "Ctrl+Home reaches the source origin and NVDA reads its line")
                for _ in range(64):
                    if quotation_read():
                        break
                    check("line reading keeps the actual read-only details focused",
                          wx.Window.FindFocus() == details and not details.IsEditable())
                    previous_position = details.GetInsertionPoint()
                    mark("excerpt_line")
                    press(wx.WXK_DOWN)
                    yield from wait(
                        lambda: details.GetInsertionPoint() != previous_position
                        and bool(details_speech("excerpt_line")),
                        "native Down moves the caret and NVDA reads the source line")
                yield from speech("excerpt", [QUOTE], "exact quotation in native details")
                check("the exact quotation is read from the actual native details field",
                      quotation_read())
                press(wx.WXK_TAB)
                yield from wait(lambda: isinstance(wx.Window.FindFocus(), wx.Button), "Tab to source context")
                mark("context")
                press(wx.WXK_SPACE)
                yield from wait(lambda: modal(captions["context"]), "fresh original context", 20)
                context = modal(captions["context"])
                reader = next(child for child in context.GetChildren() if isinstance(child, wx.TextCtrl))
                yield from wait(lambda: wx.Window.FindFocus() == reader, "context reading focus")
                yield from speech("context", [captions["context"]], "original context window")
                check("NVDA names the actual original context reader exactly",
                      any(row["focus"]["role"] == "EDITABLETEXT"
                          and row["focus"]["name"] == captions["context"]
                          for row in speech_since("context")))
                check("original context is unmodified and read-only", RAW_SOURCE in reader.GetValue() and not reader.IsEditable())
                mark("context_text")
                press(ord("A"), wx.MOD_CONTROL)
                yield from speech("context_text", [QUOTE, "Український оригінал"], "original English and Ukrainian source text")
                mark("return")
                press(wx.WXK_ESCAPE)
                yield from wait(lambda: modal(captions["context"]) is None and not frame.working
                                and wx.Window.FindFocus() == results, "context closes to exact result")
                yield from speech("return", ["NVDA source title"], "result after context dismissal")
                # Tab passes through details and context to the quote command.
                for _ in range(3):
                    press(wx.WXK_TAB)
                    yield from wait(lambda: True, "native Tab delivery", 2)
                quote_button = wx.Window.FindFocus()
                check("three Tab keys reach the verified quotation action",
                      isinstance(quote_button, wx.Button) and quote_button.GetName() == captions["quote"]
                      and quote_button.IsEnabled())
                mark("copy")
                press(wx.WXK_SPACE)
                copied = ("Quote copied from NVDA synthetic library." if en else
                          "Цитату скопійовано з бібліотеки NVDA synthetic library.")
                paste_note = (" Keep the application open while pasting." if en else
                              " Не закривайте застосунок, доки не вставите текст.")
                yield from wait(lambda: not frame.working and not controller.running
                                and wx.Window.FindFocus() == results
                                and status.GetValue() in (copied, copied + paste_note),
                                "verified copy completes and restores selected result", 20)
                check("copy preserves the exact selected native row and source session",
                      frame.library is library and frame.active == (workspace, topic)
                      and controller.service.current is session
                      and results.GetSelection() == 0 and len(controller.rows) == 1
                      and controller.rows[0] is native_hit and session.hits[0] is native_hit
                      and selected_identity() == selected_source)
                observation = report["clipboard_observation"] = {
                    "expected": QUOTE, "source": selected_source,
                    "status": status.GetValue(), "opened": False}
                if not wx.TheClipboard.Open():
                    raise RuntimeError("Native clipboard could not be opened for verification.")
                observation["opened"] = True
                try:
                    clipboard = wx.TextDataObject()
                    observation["get_data"] = bool(wx.TheClipboard.GetData(clipboard))
                    observation["actual"] = clipboard.GetText()
                    print(json.dumps({"native_clipboard": observation}, ensure_ascii=False), flush=True)
                    check("native copy publishes the exact source quotation",
                          observation["get_data"] and observation["actual"] == QUOTE
                          and observation["actual"] == native_hit.result.quote == hit.quote)
                finally:
                    wx.TheClipboard.Close()
                yield from speech("copy", ["NVDA source title"], "result after copying source")
                mark("close")
                press(wx.WXK_ESCAPE)
                yield from wait(lambda: modal(captions["center"]) is None
                                and wx.Window.FindFocus() == frame.evidence.note,
                                "Escape restores the original unsaved editor")
                check("unsaved note and active source scope are preserved",
                      frame.evidence.note.GetValue() == DRAFT and frame._dirty()
                      and frame.active == (workspace, topic))
                check("source bytes and saved evidence remain exact",
                      library.assets.resolve(imported["asset"]).read_bytes() == before_source
                      and library.evidence(workspace, topic) == before_evidence)
                yield from speech("close", ["Research note (editable)", DRAFT],
                                  "original unsaved research note")
                check("NVDA names the actual editable research note exactly",
                      any(row["focus"]["role"] == "EDITABLETEXT"
                          and row["focus"]["name"] == "Research note (editable)"
                          for row in speech_since("close")))
                _, _, import_dialog, _, _, _ = academic_module._native_types()
                import_preview = academic.preview(json.dumps([{
                    "type": "document", "title": "NVDA import preview source",
                    "author": [{"literal": "Олена"}]
                }], ensure_ascii=False).encode("utf-8"), "csl-json")
                yield from check_dialog("bibliography_import",
                    dialog_action("bibliography_import",
                        lambda: import_dialog(frame, academic, import_preview)),
                    lambda: state.get("bibliography_import_dialog"),
                    lambda dialog: dialog.entries, cancel_result=wx.ID_CANCEL)
                yield from check_dialog("word_references",
                    dialog_action("word_references",
                        lambda: word_module.create_word_citation_dialog(
                            frame, workbench, style_preview,
                            executor=frame.executor, guard=secondary_scope)),
                    lambda: state.get("word_references_dialog"),
                    lambda dialog: dialog.references, cancel_result=wx.ID_CANCEL)
                pinpoint_title = word_module.dialog_translator(frame, word_module.WORD_UK)(
                    "Recheck changed Word pinpoints")
                pinpoint_review = SimpleNamespace(
                    labels=("NVDA individual pinpoint source",),
                    explanation="Synthetic source occurrence for native checkbox acceptance.")
                yield from check_dialog("word_pinpoints",
                    lambda: word_module._review_pinpoint_rows(wx, frame, pinpoint_review),
                    lambda: modal(pinpoint_title), lambda dialog: dialog.pinpoints,
                    cancel_result=False)
                yield from check_dialog("ocr_models",
                    dialog_action("ocr_models",
                        lambda: ocr_module.create_ocr_model_manager(
                            frame, OcrModelStore(root / "empty-ocr-packs"), executor=frame.executor)),
                    lambda: state.get("ocr_models_dialog"),
                    lambda dialog: dialog.entries, cancel_result=wx.ID_CANCEL)
                check("cancelled checklist dialogs preserve the original draft and source evidence",
                      frame.evidence.note.GetValue() == DRAFT
                      and library.evidence(workspace, topic) == before_evidence
                      and library.assets.resolve(imported["asset"]).read_bytes() == before_source
                      and tuple(academic.list()) == (reference,))

                # Exercise the existing notebook and outer workspace with real
                # keys. Do not open another scope or change any source metadata.
                yield from tab_to(frame.evidence.note, "original evidence note")
                topics = next(page for page, _ in frame._shell_pages
                              if isinstance(page, topic_module.TopicPanel))
                catalog = next(page for page, _ in frame._shell_pages
                               if isinstance(page, catalog_module.CatalogPanel))
                mark("topic_name")
                yield from select_section(topics, "Topics and Sections")
                yield from tab_to(topics.name, "topic name")
                yield from field_observed("topic_name", topics.name,
                                          "Topic name" if en else "Назва теми", "EDITABLETEXT", readonly=False)
                mark("topic_destination")
                yield from tab_to(topics.destination, "topic destination")
                yield from field_observed("topic_destination", topics.destination,
                                          "Move to parent topic" if en else "Перемістити до батьківської теми", "COMBOBOX")
                mark("topic_status")
                yield from tab_to(topics.status, "topic status")
                yield from field_observed("topic_status", topics.status,
                                          "Topic operation status" if en else "Стан операцій із темами", "EDITABLETEXT", readonly=True)
                mark("catalog_status")
                yield from select_section(catalog, "Books and Collections")
                yield from tab_to(catalog.status, "catalog status")
                yield from field_observed("catalog_status", catalog.status,
                    "Catalog operation status" if en else "Стан операції каталогу",
                    "EDITABLETEXT", readonly=True)
                mark("workspace_scope")
                yield from tab_to(frame.choice, "workspace scope")
                yield from field_observed("workspace_scope", frame.choice,
                    "Library and research topic" if en else "Бібліотека й тема дослідження",
                    "COMBOBOX")
                mark("workspace_status")
                yield from tab_to(frame.status, "workspace status")
                yield from field_observed("workspace_status", frame.status,
                    "Library operation status" if en else "Стан операцій бібліотеки",
                    "EDITABLETEXT", readonly=True)
                # Return through the notebook's own keyboard route, preserving
                # the original draft and the already-open authorized workspace.
                yield from tab_to(catalog.filter, "catalog keyboard return")
                yield from select_section(frame.evidence, "Evidence and Notes")
                yield from tab_to(frame.evidence.note, "original note keyboard return")
                check("core workspace navigation preserves the original scope and draft",
                      frame.active == (workspace, topic)
                      and frame.evidence.note.GetValue() == DRAFT and frame._dirty()
                      and library.evidence(workspace, topic) == before_evidence
                      and library.assets.resolve(imported["asset"]).read_bytes() == before_source)
                report["word_automation"] = "NOT_RUN"
                report["checklist_approvals_and_installs"] = "NOT_RUN"
                captured = read_events(events_path)
                check("observed text came from the owned NVDA and the requested bundled driver",
                      all(row["pid"] == identity["pid"] and row["synth"] == requested_synth
                          for row in captured if row["kind"] == event_kind))
                check("NVDA observed the application's actual native focus objects",
                      any(row["kind"] == "focus" and row.get("process_id") == os.getpid()
                          for row in captured))
                report["status"] = "PASS"
                gui.ExitMainLoop()
                yield from ()

            driver = sequence()
            pending = [None]

            def step():
                if failures or report["status"] == "PASS":
                    return
                try:
                    if pending[0] is not None:
                        predicate, label, deadline = pending[0]
                        if predicate():
                            report["checks"].append(label)
                            pending[0] = None
                        elif monotonic() >= deadline:
                            raise TimeoutError(label)
                    if pending[0] is None:
                        predicate, label, seconds = next(driver)
                        pending[0] = predicate, label, monotonic() + seconds
                    timers.append(wx.CallLater(120, step))
                except StopIteration:
                    if report["status"] != "PASS":
                        fail("Native sequence ended without its acceptance verdict.")
                except BaseException:
                    fail(traceback.format_exc())

            timers.append(wx.CallLater(300, step))
            timers.append(wx.CallLater(180000, fail, "NVDA keyboard acceptance exceeded 180 seconds."))
            gui.MainLoop()
            report["keyboard_events"] = actions
            report["speech_event_count"] = len([r for r in read_events(events_path)
                                                if r["kind"] == event_kind])
            if frame is not None:
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                frame.Destroy()
                frame = None
                gui.Yield()
    except BaseException:
        report["failures"].append(traceback.format_exc())
    finally:
        if process is not None:
            try:
                stop_owned_nvda(process)
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if report["failures"]:
            report["status"] = "FAIL"
        (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                            encoding="utf-8")
        print(json.dumps({"status": report["status"], "checks": len(report["checks"]),
                          "failures": report["failures"], "report": str(output / "result.json")},
                         ensure_ascii=False), flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
