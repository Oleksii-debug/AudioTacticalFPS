"""Actual NVDA speech and native keyboard acceptance on disposable research data.

Run with Windows and the pinned portable NVDA created by the accompanying CI:
  python -I -B tests/nvda/native_nvda_research_smoke.py --nvda-root DIR --output DIR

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
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import traceback


NVDA_VERSION = "2026.3.2"
QUOTE = "Railway libraries support academic research."
RAW_SOURCE = QUOTE + " Український оригінал залишається незмінним."
DRAFT = "Unsaved NVDA research note remains separate."


class NativeSelectionReader:
    """Read a short native selection through the real NVDA desktop gesture.

    Each normal call submits one key edge. The existing 120 ms native timer
    separates our key releases from NVDA's asynchronous gesture reinjection.
    No text, selection range, speech sequence or NVDA threshold is set directly.
    """
    MAX_CHARACTERS = 512  # Pinned NVDA requires selected text to be shorter.
    MAX_EXTENSIONS = 64

    def __init__(self, wx, simulator, foreground, actions, control, target):
        self.wx, self.simulator, self.foreground = wx, simulator, foreground
        self.actions, self.control, self.target = actions, control, target
        self.hwnd = int(control.GetHandle())
        self.started = self.reporting = self.reported = self.closed = False
        self.extensions = self.tick = 0
        self.selection = ""
        self.pending, self.held = [], []

    def _guard(self):
        wx, control = self.wx, self.control
        focus = wx.Window.FindFocus()
        owner = wx.GetTopLevelParent(focus) if focus is not None else None
        if (not isinstance(control, wx.TextCtrl) or control.IsEditable()
                or focus != control or int(control.GetHandle()) != self.hwnd
                or owner is None or self.foreground() != owner.GetHandle()):
            raise RuntimeError("Native reading lost its exact read-only control or foreground owner.")

    def _emit(self, event, key, *, cleanup=False):
        row = {"event": event, "key": key, "hwnd": self.hwnd,
               "tick": self.tick, "cleanup": cleanup}
        try:
            method = self.simulator.KeyDown if event == "key_down" else self.simulator.KeyUp
            accepted = method(key)
        except BaseException as error:
            row["error"] = type(error).__name__
            self.actions.append(row)
            raise
        row["wx_accepted"] = bool(accepted)
        self.actions.append(row)
        if not accepted:
            raise RuntimeError("Windows key-edge request was rejected.")

    def close(self, *, suppress_errors=False):
        """Release only this reader's attempted, still-owned keys."""
        self.closed = True
        self.pending.clear()
        errors = []
        for key in reversed(self.held):
            try:
                self._emit("key_up", key, cleanup=True)
            except BaseException as error:
                errors.append(error)
        self.held.clear()
        if errors and not suppress_errors:
            raise RuntimeError("Owned native reading keys could not all be released.") from errors[0]

    def _begin(self, *keys):
        if self.pending or self.held:
            raise RuntimeError("A native reading chord is still active.")
        self.pending = ([("key_down", key) for key in keys]
                        + [("key_up", key) for key in reversed(keys)])

    def _step(self):
        if self.reported:
            return True
        if self.pending:
            event, key = self.pending.pop(0)
            if event == "key_down":
                # A failing injection may already have delivered this edge.
                self.held.append(key)
            self._emit(event, key)
            if event == "key_up":
                self.held.remove(key)
            return False
        if self.reporting:
            if self.control.GetStringSelection() != self.selection:
                raise AssertionError("The exact native selection changed during its report gesture.")
            self.reported = True
            return True
        wx = self.wx
        if not self.started:
            self._begin(wx.WXK_CONTROL, wx.WXK_END)
            self.started = True
            return self._step()
        selected = self.control.GetStringSelection()
        # wx can normalize CRLF. Budget the Windows-expanded selection, never
        # shorten the source or increase NVDA's selection-reporting threshold.
        native_length = len(selected.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n"))
        if native_length >= self.MAX_CHARACTERS:
            raise AssertionError("Native selection exceeds NVDA's text-reporting limit.")
        if self.target in selected:
            self.selection = selected
            self.reporting = True
            self._begin(wx.WXK_INSERT, wx.WXK_SHIFT, wx.WXK_UP)
            return self._step()
        if self.extensions >= self.MAX_EXTENSIONS:
            raise TimeoutError("Native keyboard selection did not reach the exact source text.")
        self._begin(wx.WXK_SHIFT, wx.WXK_UP)
        self.extensions += 1
        return self._step()

    def __call__(self):
        self.tick += 1
        completed = False
        try:
            if self.closed:
                raise RuntimeError("Native reading has already been closed.")
            self._guard()
            result = self._step()
            completed = True
            return result
        finally:
            if not completed:
                # Preserve the primary failure and record every cleanup outcome.
                self.close(suppress_errors=True)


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
    state, actions = {}, []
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
        from carr_library.application import LibraryApp
        from carr_library.ui.desktop_app import DesktopFrame

        checkout = Path(__file__).resolve().parents[2]
        modules = (app_module, desktop_module, federated_module)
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

        def fail(reason):
            failures.append(reason)
            reader = state.get("native_reader")
            if reader is not None:
                try:
                    reader.close()
                except BaseException:
                    failures.append("Native reading key cleanup failed:\n" + traceback.format_exc())
            for window in list(wx.GetTopLevelWindows()):
                try:
                    if isinstance(window, wx.Dialog) and window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
                except RuntimeError:
                    pass
            gui.ExitMainLoop()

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

        def spoken(mark_name, required, *, forbidden=()):
            text = " ".join(row["text"] for row in speech_since(mark_name)).casefold()
            return (all(part.casefold() in text for part in required)
                    and not any(part.casefold() in text for part in forbidden))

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
        }

        # Each yielded condition is bounded independently; modal windows run
        # their real native event loops while wx timers drive subsequent keys.
        def wait(predicate, label, timeout=12):
            yield (predicate, label, timeout)

        def speech(mark_name, parts, label, *, timeout=12, forbidden=()):
            yield from wait(lambda: spoken(mark_name, parts, forbidden=forbidden),
                            "NVDA speech: " + label, timeout)
            rows = speech_since(mark_name)
            report.setdefault("speech_assertions", []).append({
                "name": label, "required_text": parts,
                "sequences": [r["sequence"] for r in rows],
                "actual_text": [r["text"] for r in rows],
            })

        def read_selected_text(control, target, mark_name, parts, label):
            deadline = monotonic() + 12
            reader = NativeSelectionReader(wx, simulator, foreground, actions, control, target)
            state["native_reader"] = reader
            try:
                yield from wait(reader, "Native bounded selection: " + label)
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError("NVDA speech: " + label)
                report.setdefault("native_reading_selections", []).append({
                    "name": label, "hwnd": reader.hwnd, "extension_steps": reader.extensions,
                    "selected_text": reader.selection,
                })
                yield from speech(mark_name, parts, label, timeout=remaining)
            finally:
                try:
                    reader.close(suppress_errors=sys.exc_info()[0] is not None)
                finally:
                    state.pop("native_reader", None)

        with TemporaryDirectory(prefix="resonance-nvda-fixture-") as temporary:
            root = Path(temporary)
            library = LibraryApp(root / "library")
            workspace = library.create_workspace("NVDA synthetic library")
            topic = library.create_topic(workspace, "NVDA synthetic topic")
            imported = library.add_text(workspace, "NVDA source title", RAW_SOURCE,
                                        authors=("NVDA synthetic author",), language="en")
            hit, = library.search(workspace, "Railway")
            expected_hit, = library.search(workspace, "Railway", mode="phrase", result_mode="short")
            check("synthetic short result is exact and source-bound",
                  expected_hit.quote == QUOTE and expected_hit.verified is True
                  and expected_hit.workspace == workspace
                  and expected_hit.revision == imported["id"]
                  and expected_hit.edition_id == imported["edition"])
            evidence_id = library.save_hit(workspace, topic, hit.ref, hit.revision, "Saved note.")
            before_evidence = library.evidence(workspace, topic)
            before_source = library.assets.resolve(imported["asset"]).read_bytes()
            frame = DesktopFrame(library, ui_language=args.ui_language)
            frame._open_workspace(workspace, topic)
            frame.SetSize((1180, 980))
            gui.SetTopWindow(frame)
            frame.Show()
            frame.Raise()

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
                check("native accelerator opens the production Search Center", center.IsModal())
                yield from wait(lambda: wx.Window.FindFocus() == query, "initial query focus")
                yield from speech("open", [captions["center"], captions["query"]], "dialog and search input")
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
                mark("checked")
                press(wx.WXK_SPACE)
                yield from wait(lambda: libraries.IsChecked(0), "Space checks source")
                yield from speech("checked", ["checked"], "checked source state",
                                  forbidden=("not checked",))
                press(wx.WXK_TAB)
                yield from wait(lambda: wx.Window.FindFocus() == query, "Tab returns to query")
                type_query("Railway")
                yield from wait(lambda: query.GetValue() == "Railway", "typed query")
                mark("results")
                press(wx.WXK_RETURN)
                yield from wait(lambda: not frame.working and results.GetCount() == 1
                                and wx.Window.FindFocus() == results, "source search and result focus", 20)
                yield from speech("results", ["NVDA source title", "NVDA synthetic author"], "source result identity")
                mark("details")
                press(wx.WXK_TAB)
                yield from wait(lambda: wx.Window.FindFocus() == details, "Tab to source details")
                yield from speech("details", [captions["details"]], "read-only details name")
                check("details contain the exact immutable quotation", expected_hit.quote in details.GetValue())
                check("source details are native read-only text", not details.IsEditable())
                # NVDA reports only a character count for selections >=512.
                # Select the actual quotation with native keys, then use its
                # ordinary report-selection command; keep the exact predicate.
                mark("excerpt")
                yield from read_selected_text(details, QUOTE, "excerpt", [QUOTE],
                                              "exact quotation in native details")
                press(wx.WXK_TAB)
                yield from wait(lambda: isinstance(wx.Window.FindFocus(), wx.Button), "Tab to source context")
                mark("context")
                press(wx.WXK_SPACE)
                yield from wait(lambda: modal(captions["context"]), "fresh original context", 20)
                context = modal(captions["context"])
                reader = next(child for child in context.GetChildren() if isinstance(child, wx.TextCtrl))
                yield from wait(lambda: wx.Window.FindFocus() == reader, "context reading focus")
                yield from speech("context", [captions["context"]], "original context window")
                check("original context is unmodified and read-only", RAW_SOURCE in reader.GetValue() and not reader.IsEditable())
                mark("context_text")
                yield from read_selected_text(reader, RAW_SOURCE, "context_text",
                                              [QUOTE, "Український оригінал"],
                                              "original English and Ukrainian source text")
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
                yield from wait(lambda: not frame.working and wx.Window.FindFocus() == results,
                                "verified copy completes and restores selected result", 20)
                if not wx.TheClipboard.Open():
                    raise RuntimeError("Native clipboard could not be opened for verification.")
                try:
                    clipboard = wx.TextDataObject()
                    check("native copy publishes the exact source quotation",
                          wx.TheClipboard.GetData(clipboard) and clipboard.GetText() == expected_hit.quote)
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
                yield from speech("close", [DRAFT], "original unsaved research note")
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
        reader = state.pop("native_reader", None)
        if reader is not None:
            try:
                reader.close()
            except BaseException:
                report["failures"].append("Native reading key cleanup failed:\n" + traceback.format_exc())
        report["keyboard_events"] = actions
        if process is not None:
            try:
                stopped = subprocess.run([str(args.nvda_root.resolve() / "nvda.exe"), "--quit"],
                                         timeout=15, check=False, capture_output=True)
                process.wait(timeout=15)
                if stopped.returncode != 0:
                    raise RuntimeError(f"Owned NVDA quit returned {stopped.returncode}.")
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
