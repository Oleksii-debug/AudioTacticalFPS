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
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import runpy
import shutil
import subprocess
import sys
import threading
from tempfile import TemporaryDirectory
from time import monotonic, sleep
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


def _stop_native_probe(wx, gui, timers):
    """Unwind modal callbacks and request exit from the actual outer loop."""
    for timer in timers:
        timer.Stop()
    for window in list(wx.GetTopLevelWindows()):
        try:
            if isinstance(window, wx.Dialog) and window.IsModal():
                window.EndModal(wx.ID_CANCEL)
        except RuntimeError:
            # Native dialog destruction can finish while enumerating windows.
            continue
    # ExitMainLoop is a no-op while a modal loop is active. ScheduleExit is
    # explicitly valid for a started outer loop that is temporarily inactive.
    main_loop = gui.GetMainLoop()
    if main_loop is not None:
        main_loop.ScheduleExit(1)



def native_input_names(raw):
    """Keep only the actual complete desktop gesture records from NVDA's IO log."""
    prefix = "Input: kb(desktop):"
    return [line[len(prefix):].strip().casefold()
            for line in raw.decode("utf-8", "replace").split("\n")[:-1]
            if line.startswith(prefix)]


def release_native_control(wx, simulator, foreground):
    """Release our completed Control gesture after NVDA has acknowledged it."""
    focus = wx.Window.FindFocus()
    owner = wx.GetTopLevelParent(focus) if focus is not None else None
    if owner is None or foreground() != owner.GetHandle():
        raise RuntimeError("The tested window does not own native foreground input.")
    if not simulator.KeyUp(wx.WXK_CONTROL):
        raise RuntimeError("Windows did not accept release of the owned Control key.")


def read_native_lines(wx, control, press, rows, required, foreground, *, release_control, input_events,
                      timeout=12, clock=monotonic):
    """Read through the real native caret; long selections are only counted by NVDA."""
    deadline = clock() + timeout
    original = control.GetValue()
    owner = wx.GetTopLevelParent(control)
    handle = int(control.GetHandle())
    name = control.GetName()

    def remaining():
        value = deadline - clock()
        if value <= 0:
            raise TimeoutError("NVDA speech: exact quotation in native details")
        return value

    def live():
        remaining()
        if (wx.Window.FindFocus() != control
                or wx.GetTopLevelParent(control) != owner
                or foreground() != owner.GetHandle()
                or not control.IsEnabled() or not control.IsShownOnScreen()
                or control.IsEditable() or control.GetValue() != original):
            raise AssertionError("Native source reading lost its unchanged focused read-only field.")

    def field_rows(start=0):
        return [row for row in rows()[start:]
                if row.get("focus", {}).get("process_id") == os.getpid()
                and row.get("focus", {}).get("window_handle") == handle
                and row.get("focus", {}).get("name") == name]

    def heard():
        text = " ".join(row["text"] for row in field_rows())
        return all(part.casefold() in text.casefold() for part in required)

    def observed(start, input_start, previous, *, home=False):
        expected = "control+home" if home else "downarrow"
        def ready():
            live()
            actual = input_events()[input_start:]
            if actual and actual != [expected]:
                raise AssertionError("NVDA received an unexpected native reading gesture: " + repr(actual))
            position = control.GetInsertionPoint()
            moved = position == 0 if home else position > previous
            return actual == [expected] and moved and bool(field_rows(start))
        return ready

    live()
    start = len(rows())
    input_start = len(input_events())
    press(wx.WXK_HOME, wx.MOD_CONTROL)
    yield (observed(start, input_start, None, home=True),
           "native source reading starts at the first line", remaining())
    # NVDA speaks after replaying Home. Its replay can swallow the simulator's
    # earlier Ctrl-up while ignoring injected keys, leaving a stale modifier.
    # Release that owned modifier only after fresh input and field speech.
    live()
    release_control()
    for _ in range(64):
        live()
        if heard():
            return
        previous = control.GetInsertionPoint()
        start = len(rows())
        input_start = len(input_events())
        press(wx.WXK_DOWN)
        yield (observed(start, input_start, previous),
               "native Down reads the next source line", remaining())
    raise AssertionError("The exact source quotation was not read within64 native lines.")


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
        import carr_library.ui.audio_studio as studio_module
        import carr_library.ui.studio_labels as studio_labels
        from carr_library.application import LibraryApp
        from carr_library.ui.desktop_app import DesktopFrame

        checkout = Path(__file__).resolve().parents[2]
        modules = (app_module, desktop_module, federated_module, studio_module, studio_labels)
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
        io_path = checkout / "scripts/windows_installed_nvda_smoke.py"
        report["io_observer_sha256"] = sha256(io_path.read_bytes()).hexdigest()
        io_observer = runpy.run_path(str(io_path))
        native_api = io_observer["user32"]()
        failures = report["failures"]
        timers = []
        marks = {}
        actions = []
        state = {}

        def fail(reason):
            failures.append(reason)
            waiting = state.pop("studio_wait", None)
            if waiting is not None:
                # Read-only failure evidence: no widget action, source text or frame locals.
                try:
                    studio, reload_voices = waiting
                    native_api.GetFocus.argtypes = []
                    native_api.GetFocus.restype = ctypes.c_void_p
                    focus_handle = int(native_api.GetFocus() or 0)
                    front_handle = int(foreground() or 0)
                    wx_focus = wx.Window.FindFocus()
                    observation = {
                        "app_pid": os.getpid(), "dialog_hwnd": int(studio.GetHandle()),
                        "dialog_enabled": bool(studio.IsEnabled()),
                        "dialog_intrinsic_enabled": bool(studio.IsThisEnabled()),
                        "reload_hwnd": int(reload_voices.GetHandle()),
                        "reload_enabled": bool(reload_voices.IsEnabled()),
                        "reload_intrinsic_enabled": bool(reload_voices.IsThisEnabled()),
                        "foreground_hwnd": front_handle,
                        "foreground_pid": io_observer["owner_pid"](native_api, front_handle),
                        "native_focus_hwnd": focus_handle,
                        "native_focus_pid": io_observer["owner_pid"](native_api, focus_handle),
                        "wx_focus_hwnd": int(wx_focus.GetHandle()) if wx_focus is not None else 0,
                        "worker_stacks": [],
                    }
                    package_root = Path(studio_module.__file__).resolve().parents[1]
                    frames = sys._current_frames()
                    workers = [thread for thread in threading.enumerate()
                               if thread.name.startswith("audio-studio")]
                    observation["worker_thread_count"] = len(workers)
                    for thread in workers[:16]:
                        locations = []
                        current = frames.get(thread.ident)
                        while current is not None and len(locations) < 24:
                            filename = Path(current.f_code.co_filename)
                            module = (filename.relative_to(package_root).as_posix()
                                      if filename.is_relative_to(package_root) else filename.name)
                            locations.append({"module": module, "function": current.f_code.co_name,
                                              "line": current.f_lineno})
                            current = current.f_back
                        observation["worker_stacks"].append({
                            "thread_name": thread.name[:80], "thread_id": thread.ident,
                            "locations": locations, "truncated": current is not None,
                        })
                    report["studio_wait_diagnostics"] = observation
                except Exception as error:
                    report["studio_wait_diagnostics"] = {"capture_error": type(error).__name__}
            _stop_native_probe(wx, gui, timers)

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

        def press(code, modifiers=wx.MOD_NONE):
            focus = wx.Window.FindFocus()
            owner = wx.GetTopLevelParent(focus) if focus is not None else None
            if owner is None or foreground() != owner.GetHandle():
                raise RuntimeError("The tested window does not own native foreground input.")
            if not simulator.Char(code, modifiers):
                raise RuntimeError("Windows did not accept the requested keyboard event.")
            actions.append({"key": code, "modifiers": modifiers})

        def release_control():
            release_native_control(wx, simulator, foreground)
            actions.append({"release_key": wx.WXK_CONTROL})

        def input_events():
            return native_input_names(io_observer["read_log"](output / "nvda.log"))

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

        def speech(mark_name, parts, label):
            yield from wait(lambda: spoken(mark_name, parts), "NVDA speech: " + label)
            rows = speech_since(mark_name)
            report.setdefault("speech_assertions", []).append({
                "name": label, "required_text": parts,
                "sequences": [r["sequence"] for r in rows],
                "actual_text": [r["text"] for r in rows],
            })


        def studio_live(dialog, control):
            if (foreground() != dialog.GetHandle()
                    or wx.Window.FindFocus() != control
                    or wx.GetTopLevelParent(control) != dialog
                    or not control.IsEnabled() or not control.IsShownOnScreen()
                    or io_observer["owner_pid"](native_api, control.GetHandle()) != os.getpid()):
                raise AssertionError("The actual Studio field lost native focus or foreground ownership.")

        def studio_tab_to(dialog, control, label):
            seen = set()
            for _ in range(32):
                if wx.Window.FindFocus() == control:
                    studio_live(dialog, control)
                    return
                previous = wx.Window.FindFocus()
                if (previous is None or wx.GetTopLevelParent(previous) != dialog
                        or foreground() != dialog.GetHandle()
                        or not control.IsShownOnScreen() or not control.IsEnabled()):
                    raise AssertionError("Studio Tab navigation left its visible owned dialog.")
                handle = int(previous.GetHandle())
                if handle in seen:
                    raise AssertionError("Studio Tab navigation cycled before " + label)
                seen.add(handle)
                press(wx.WXK_TAB)
                yield from wait(lambda: wx.Window.FindFocus() is not None
                                and wx.Window.FindFocus() != previous,
                                "native Studio Tab reaches a following control", 5)
            raise AssertionError("Studio Tab navigation exceeded its bound before " + label)

        def studio_speech(dialog, control, key, caption, navigation):
            # Settle native focus, then require an actual fresh NVDA+Tab IO event.
            studio_live(dialog, control)
            settled = monotonic() + .35
            yield from wait(lambda: monotonic() >= settled, "Studio focus settles before NVDA query", 2)
            studio_live(dialog, control)
            mark_name = "studio-" + key
            mark(mark_name)
            log_path = output / "nvda.log"
            start = len(io_observer["read_log"](log_path))
            if not simulator.KeyDown(wx.WXK_INSERT):
                raise RuntimeError("Windows did not accept the Studio NVDA modifier.")
            try:
                press(wx.WXK_TAB)
            finally:
                if not simulator.KeyUp(wx.WXK_INSERT):
                    raise RuntimeError("Windows did not release the Studio NVDA modifier.")
            def matching_events():
                return [row for row in speech_since(mark_name)
                        if row.get("pid") == identity["pid"]
                        and row.get("synth") == requested_synth
                        and row.get("focus", {}).get("window_handle") == int(control.GetHandle())
                        and row.get("focus", {}).get("name") == caption]
            def heard():
                studio_live(dialog, control)
                raw = io_observer["read_log"](log_path)
                return (any(caption in text for text in io_observer["captured_speech"](raw[start:]))
                        and bool(matching_events()))
            yield from wait(heard, "actual Studio NVDA+Tab announcement: " + key, 10)
            studio_live(dialog, control)
            raw = io_observer["read_log"](log_path)
            rows = matching_events()
            spoken = io_observer["captured_speech"](raw[start:])
            if not rows or not any(caption in text for text in spoken):
                raise AssertionError("The retained Studio announcement changed before capture.")
            report.setdefault("studio_observations", []).append({
                "control": key, "expected_name": caption, "ui_language": args.ui_language,
                "navigation": navigation, "query": "NVDA+Tab", "speech": spoken,
                "log_start": start, "log_end": len(raw),
                "hwnd": int(control.GetHandle()), "app_pid": os.getpid(),
                "dialog_hwnd": int(dialog.GetHandle()), "native_focus": "PASS",
                "foreground_owner": "PASS", "sequences": [row["sequence"] for row in rows],
                "actual_text": [row["text"] for row in rows],
            })
            # Rapid repeat queries are spelled by NVDA; use the existing observer interval.
            settled = monotonic() + .9
            yield from wait(lambda: monotonic() >= settled, "Studio NVDA query interval", 2)


        with TemporaryDirectory(prefix="resonance-nvda-fixture-") as temporary:
            root = Path(temporary)
            library = LibraryApp(root / "library")
            workspace = library.create_workspace("NVDA synthetic library")
            topic = library.create_topic(workspace, "NVDA synthetic topic")
            imported = library.add_text(workspace, "NVDA source title", RAW_SOURCE,
                                        authors=("NVDA synthetic author",), language="en")
            hit, = library.search(workspace, "Railway", result_mode="short")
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
                yield from speech("checked", ["checked"], "checked source state")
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
                check("details contain the exact immutable quotation", hit.quote in details.GetValue())
                check("source details are native read-only text", not details.IsEditable())
                # NVDA summarizes selections of512+ characters as a count.
                # Read the unchanged native text with ordinary caret keys instead.
                mark("excerpt")
                yield from read_native_lines(wx, details, press,
                    lambda: speech_since("excerpt"), [QUOTE], foreground,
                    release_control=release_control, input_events=input_events)
                yield from speech("excerpt", [QUOTE], "exact quotation in native details")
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
                yield from wait(lambda: not frame.working and wx.Window.FindFocus() == results,
                                "verified copy completes and restores selected result", 20)
                if not wx.TheClipboard.Open():
                    raise RuntimeError("Native clipboard could not be opened for verification.")
                try:
                    clipboard = wx.TextDataObject()
                    check("native copy publishes the exact source quotation",
                          wx.TheClipboard.GetData(clipboard) and clipboard.GetText() == hit.quote)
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

                # Use the ordinary Studio action and native keys; never focus fields directly.
                studio_title = studio_labels.studio_text(args.ui_language, "Audio Studio — Local only")
                studio_caption = lambda value: studio_labels.studio_text(args.ui_language, value)
                press(ord("A"), wx.MOD_CONTROL | wx.MOD_ALT)
                yield from wait(lambda: modal(studio_title), "Audio Studio native accelerator")
                studio = state["studio"] = modal(studio_title)
                if not studio.IsModal():
                    raise AssertionError("The production Audio Studio did not open modally.")
                book = named(studio, studio_caption("Audio Studio pages: Script, Preparation, Production, Playback"))
                plan = named(studio, studio_caption("Production plan; exact roles, directions and local output"))
                differences = named(studio, studio_caption("Reading-copy changes; original source remains unchanged"))
                status = named(studio, studio_caption("Audio Studio status and render progress"))
                reload_voices = named(studio, studio_caption("Reload local voices"))
                state["studio_wait"] = (studio, reload_voices)
                yield from wait(lambda: reload_voices.IsEnabled()
                                and foreground() == studio.GetHandle(),
                                "Studio local voice discovery is idle", 20)
                state.pop("studio_wait", None)
                press(wx.WXK_F6)
                yield from wait(lambda: book.GetSelection() == 2, "F6 selects the Production page")
                yield from studio_tab_to(studio, plan, "production plan")
                yield from studio_speech(studio, plan, "plan",
                    studio_caption("Production plan; exact roles, directions and local output"), "F6 + Tab")
                press(wx.WXK_TAB, wx.MOD_CONTROL | wx.MOD_SHIFT)
                yield from wait(lambda: book.GetSelection() == 1, "Ctrl+Shift+Tab selects Preparation")
                yield from studio_tab_to(studio, differences, "reading-copy differences")
                yield from studio_speech(studio, differences, "differences",
                    studio_caption("Reading-copy changes; original source remains unchanged"), "Ctrl+Shift+Tab + Tab")
                yield from studio_tab_to(studio, status, "Studio status")
                yield from studio_speech(studio, status, "status",
                    studio_caption("Audio Studio status and render progress"), "Tab")
                press(wx.WXK_ESCAPE)
                yield from wait(lambda: modal(studio_title) is None
                                and wx.Window.FindFocus() == frame.evidence.note
                                and foreground() == frame.GetHandle(),
                                "Escape returns from Studio to the original note")
                check("Studio keyboard observation preserves the original unsaved note and source",
                      frame.evidence.note.GetValue() == DRAFT and frame._dirty()
                      and frame.active == (workspace, topic)
                      and library.assets.resolve(imported["asset"]).read_bytes() == before_source
                      and library.evidence(workspace, topic) == before_evidence)
                if [row["control"] for row in report["studio_observations"]] != ["plan", "differences", "status"]:
                    raise AssertionError("All three actual Studio observations are required.")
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
            for timer in timers:
                timer.Stop()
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
