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
The opt-in owned-source contract requires signed CI prerequisites, exact source
origins, no installed application, genuine eSpeak, and actual loopback PCM.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
import ctypes
from hashlib import sha256
import importlib.util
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


def read_events(path):
    if not path.is_file():
        return []
    raw = path.read_bytes()
    # A writer may have flushed a prefix while the last record is still being
    # written. Completed malformed records fail; an incomplete tail is retried.
    return [json.loads(line) for line in raw.split(b"\n")[:-1] if line]


def observed_check_states(rows, *, event_kind, process_id, window_handle, checked):
    """Select actual owned NVDA event states, never an application fallback."""
    if type(checked) is not bool or event_kind not in {"synth_speech", "generated_speech"}:
        raise ValueError("An explicit observed checkbox state and speech path are required.")
    matches = []
    for row in rows:
        focus = row.get("focus", {})
        states = focus.get("states")
        if (row.get("kind") == event_kind
                and focus.get("process_id") == process_id
                and focus.get("window_handle") == window_handle
                and focus.get("name") == "NVDA synthetic library"
                and focus.get("role") == "CHECKBOX"
                and type(states) is list
                and "FOCUSED" in states
                and ("CHECKED" in states) is checked):
            matches.append(row)
    return matches


class OwnedEventLoops:
    """Track owned active/started loops until their wx exit notification.

    The notification can precede Run() returning. Normal caller/finally scope,
    not this callback, proves physical loop unwind and resource cleanup.
    """

    def __init__(self, failures, defer):
        self._failures = failures
        self._defer = defer
        self._loops = []
        self._deferred = False

    def enter(self, loop):
        # wxEventLoopActivator also restores a null active loop. It is not an
        # owned loop and must never be retained or scheduled for exit.
        if loop is None:
            return
        if not any(owner is loop for owner in self._loops):
            self._loops.append(loop)
        if self._failures and not self._deferred:
            # wx calls OnEventLoopEnter before a new Run() clears shouldExit.
            # Defer this case until that initialization has completed.
            self._deferred = True
            self._defer(self._after_enter)

    def leave(self, loop):
        self._loops[:] = [owner for owner in self._loops if owner is not loop]

    def _after_enter(self):
        self._deferred = False
        if self._failures:
            self.stop()

    def stop(self):
        # EndModal -> Exit requires the *active* modal loop. ScheduleExit also
        # admits a started parent while a child is active, and normal ShowModal
        # finally blocks destroy each dialog only after its own loop unwinds.
        for loop in reversed(tuple(self._loops)):
            try:
                loop.ScheduleExit(1)
            except BaseException as exc:
                try:
                    detail = type(exc).__name__ + ": " + str(exc)
                except BaseException:
                    detail = type(exc).__name__
                self._failures.append("Owned event-loop exit also failed: " + detail)


def observed_native_gestures(rows, *, process_id, window_handle, script):
    """Match the command selected by actual NVDA, independently of speech text."""
    if script not in {"script_sayAll", "script_reportCurrentFocus"}:
        raise ValueError("Only the explicit probe read/focus gestures are admitted.")
    expected_identifier = {
        "script_sayAll": "kb(desktop):nvda+downarrow",
        "script_reportCurrentFocus": "kb(desktop):nvda+tab",
    }[script]
    matches = []
    for row in rows:
        focus = row.get("focus", {})
        identifiers = row.get("identifiers")
        if (row.get("kind") == "input_gesture" and row.get("script") == script
                and focus.get("process_id") == process_id
                and focus.get("window_handle") == window_handle
                and type(identifiers) is list and 1 <= len(identifiers) <= 8
                and all(type(value) is str and 0 < len(value) <= 256
                        for value in identifiers)
                and expected_identifier in {value.casefold() for value in identifiers}):
            matches.append(row)
    return matches


def start_nvda(root, profile, log, requested_synth, *, event_reader=read_events,
               output_device=None):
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
        "askToExit = False\n"
        "[update]\n"
        "askedAllowUsageStats = True\n"
        "allowUsageStats = False\n"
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
        "keyboardLayout = desktop\n"
        "NVDAModifierKeys = 4\n"
        "speakTypedCharacters = False\n"
        "speakTypedWords = False\n" + (owned_source_support().render_capture_support()
            .profile_audio_section(output_device) if output_device is not None else ""),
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
            ready = [row for row in event_reader(events_path) if row["kind"] == "ready"]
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
                if output_device is not None and ready[0].get("configured_output_device") != output_device:
                    raise RuntimeError("The actual NVDA configuration did not retain the literal endpoint ID.")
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



def owned_source_options(args):
    """An incomplete owned request cannot silently become legacy acceptance."""
    owned = args.owned_source_receipt is not None
    if not owned:
        if args.source_commit is not None:
            raise ValueError("An exact source commit requires the owned runtime receipt.")
        return False
    if args.source is None or args.source_commit is None:
        raise ValueError("Owned source acceptance requires its checkout and exact commit.")
    if args.speech_output != "espeak":
        raise ValueError("Owned source acceptance requires genuine eSpeak output.")
    return True


def owned_source_support():
    script = Path(__file__).resolve().parents[2] / "scripts/windows_nvda_reader_smoke.py"
    spec = importlib.util.spec_from_file_location("research_owned_nvda_contract", script)
    support = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(support)
    return support


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--nvda-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ui-language", choices=("en", "uk"), default="en")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--owned-source-receipt", type=Path,
                        help="Require an exact uninstalled source on its owned signed CI runtime.")
    parser.add_argument("--source-commit",
                        help="Exact checkout SHA; requires --owned-source-receipt and --source.")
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
    support = native = capture = events_path = None
    endpoint = None
    capture_started = False
    resources = ExitStack()
    event_reader = read_events
    try:
        if sys.platform != "win32":
            raise RuntimeError("This acceptance requires actual Windows.")
        owned = owned_source_options(args)
        if owned:
            support = owned_source_support()
            event_reader = support.read_events
            receipt, runner_temp, executable = support.admit_owned_runtime(
                args.owned_source_receipt, args.source_commit)
            endpoint = support.selected_render_endpoint(receipt)
            checkout = support.CHECKOUT.resolve(strict=True)
            support.require(args.source.resolve(strict=True) == checkout,
                            "The research probe must use the admitted exact checkout.")
            support.require(args.nvda_root.resolve(strict=True) == executable.parent,
                            "The research probe must use the admitted official portable NVDA.")
            identity = support.application_identity("source", require_uninstalled=True)
            private = Path(resources.enter_context(
                TemporaryDirectory(prefix="resonance-nvda-research-", dir=runner_temp)))
            resources.enter_context(support.isolated_product_locations(private))
            native = support.native_functions()
            support.require_no_nvda(native)
            report.update(identity, mode="source", source_commit=args.source_commit,
                          owned_source_runtime=receipt, application_build="NOT_RUN",
                          selected_render_endpoint=endpoint,
                          application_install="NOT_RUN", owned_source_contract=True,
                          product_pid=os.getpid(),
                          probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                          owned_support_sha256=sha256(Path(support.__file__).read_bytes()).hexdigest(),
                          profile_isolation={key: os.environ[key] for key in ("APPDATA", "LOCALAPPDATA")})
        if args.source is not None:
            args.source = args.source.resolve()
            sys.path[:0] = [str(args.source / "src"), str(args.source)]
        if support is not None:
            importlib.import_module("bootstrap")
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
                                                  output / "nvda.log", requested_synth,
                                                  event_reader=event_reader,
                                                  output_device=endpoint['endpoint_id'] if endpoint else None)
        report["nvda"] = identity
        report["nvda_profile_sha256"] = sha256((output / "profile" / "nvda.ini").read_bytes()).hexdigest()
        report["observer_sha256"] = sha256(Path(identity["observer_path"]).read_bytes()).hexdigest()
        if support is not None:
            capture = support.create_render_capture(receipt, output / "synthetic-research-output.wav",
                                                    observed_process_id=process.pid)
            capture.__enter__()
            capture_started = True
        failures = report["failures"]
        timers = []
        marks = {}
        actions = []
        state = {}

        event_loops = OwnedEventLoops(failures, wx.CallAfter)

        def fail(reason):
            failures.append(reason)
            event_loops.stop()

        class ProbeApp(wx.App):
            def OnEventLoopEnter(self, loop):
                event_loops.enter(loop)

            def OnEventLoopExit(self, loop):
                event_loops.leave(loop)

            def OnExceptionInMainLoop(self):
                fail(traceback.format_exc())
                return False

        gui = ProbeApp(False)
        probe_loop = wx.GUIEventLoop()
        native_keys = support if support is not None else owned_source_support()
        simulator = wx.UIActionSimulator()
        foreground = ctypes.windll.user32.GetForegroundWindow
        foreground.restype = ctypes.c_void_p

        def check(name, condition):
            if not condition:
                raise AssertionError(name)
            report["checks"].append(name)
            print("PASS: " + name, flush=True)

        def speech_since(mark):
            return [row for row in event_reader(events_path)[marks[mark]:]
                    if row["kind"] == event_kind
                    and row.get("focus", {}).get("process_id") == os.getpid()]

        def mark(name):
            marks[name] = len(event_reader(events_path))

        def spoken(mark_name, required):
            text = " ".join(row["text"] for row in speech_since(mark_name))
            return all(part.casefold() in text.casefold() for part in required)

        def verify_foreground():
            focus = wx.Window.FindFocus()
            owner = wx.GetTopLevelParent(focus) if focus is not None else None
            if owner is None or foreground() != owner.GetHandle():
                raise RuntimeError("The tested window does not own native foreground input.")

        def press(code, modifiers=wx.MOD_NONE):
            verify_foreground()
            if not simulator.Char(code, modifiers):
                raise RuntimeError("Windows did not accept the requested keyboard event.")
            actions.append({"key": code, "modifiers": modifiers})

        def nvda_key(code, command):
            native_keys.press_nvda_key(simulator, code, insert_key=wx.WXK_INSERT,
                                       verify_foreground=verify_foreground)
            actions.append({"key": code, "nvda_modifier": "extended_insert", "command": command})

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

        def gesture(mark_name, control, script, label):
            def locate():
                return observed_native_gestures(
                    event_reader(events_path)[marks[mark_name]:],
                    process_id=os.getpid(), window_handle=int(control.GetHandle()),
                    script=script)
            yield from wait(locate, "Actual NVDA gesture: " + label)
            report.setdefault("gesture_assertions", []).append({
                "name": label, "expected_script": script,
                "actual_events": locate(),
            })

        def checked_state(mark_name, libraries, expected):
            rows = observed_check_states(
                speech_since(mark_name), event_kind=event_kind,
                process_id=os.getpid(), window_handle=int(libraries.GetHandle()),
                checked=expected)
            check("actual NVDA checkbox role and " + ("checked" if expected else "unchecked") + " state",
                  bool(rows))
            report.setdefault("native_checkbox_observations", []).append({
                "phase": mark_name, "expected_checked": expected,
                "actual_nvda_events": rows,
            })

        with TemporaryDirectory(prefix="resonance-nvda-fixture-") as temporary:
            root = Path(temporary)
            library = LibraryApp(root / "library")
            workspace = library.create_workspace("NVDA synthetic library")
            topic = library.create_topic(workspace, "NVDA synthetic topic")
            imported = library.add_text(workspace, "NVDA source title", RAW_SOURCE,
                                        authors=("NVDA synthetic author",), language="en")
            hit, = library.search(workspace, "Railway")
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
                yield from speech("open", [captions["center"]], "dialog title")
                # The opening instruction can still be speaking. Request the
                # focused edit through NVDA's normal desktop command rather
                # than count generated-but-not-yet-queued query speech.
                mark("query_report")
                nvda_key(wx.WXK_TAB, "report_current_focus")
                yield from gesture("query_report", query, "script_reportCurrentFocus",
                                   "report focused search input")
                yield from speech("query_report", [captions["query"]], "requested search input")
                mark("libraries")
                press(wx.WXK_TAB, wx.MOD_SHIFT)
                yield from wait(lambda: wx.Window.FindFocus() == libraries, "Shift+Tab to libraries")
                press(wx.WXK_HOME)
                yield from speech("libraries", ["NVDA synthetic library"], "selected source library")
                check("the current library alone starts checked", list(libraries.GetCheckedItems()) == [0])
                checked_state("libraries", libraries, True)
                mark("unchecked")
                press(wx.WXK_SPACE)
                yield from wait(lambda: not libraries.IsChecked(0), "Space unchecks source")
                yield from speech("unchecked", ["not checked"], "unchecked source state")
                checked_state("unchecked", libraries, False)
                mark("checked")
                press(wx.WXK_SPACE)
                yield from wait(lambda: libraries.IsChecked(0), "Space checks source")
                yield from speech("checked", ["checked"], "checked source state")
                checked_state("checked", libraries, True)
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
                # NVDA deliberately reports only the character count for a
                # selection of at least 512 characters. Read the real native
                # text provider with its normal desktop say-all command.
                press(wx.WXK_HOME, wx.MOD_CONTROL)
                yield from wait(lambda: details.GetInsertionPoint() == 0, "details caret at start")
                mark("excerpt")
                nvda_key(wx.WXK_DOWN, "say_all")
                yield from gesture("excerpt", details, "script_sayAll", "read native source details")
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
                # NativeDialogs.show has already placed this fresh reader at
                # offset zero. Keep that actual product assertion; an extra
                # Ctrl+Home here preceded the observed NVDA Ctrl+Down/rate command.
                yield from wait(lambda: reader.GetInsertionPoint() == 0, "initial context caret at start")
                mark("context_text")
                nvda_key(wx.WXK_DOWN, "say_all")
                yield from gesture("context_text", reader, "script_sayAll", "read fresh original context")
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
                captured = event_reader(events_path)
                check("observed text came from the owned NVDA and the requested bundled driver",
                      all(row["pid"] == identity["pid"] and row["synth"] == requested_synth
                          for row in captured if row["kind"] == event_kind))
                check("NVDA observed the application's actual native focus objects",
                      any(row["kind"] == "focus" and row.get("process_id") == os.getpid()
                          for row in captured))
                report["status"] = "PASS"
                probe_loop.ScheduleExit(0)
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
            try:
                report["owned_event_loop_exit_code"] = probe_loop.Run()
            finally:
                for timer in timers:
                    timer.Stop()
            report["keyboard_events"] = actions
            report["speech_event_count"] = len([r for r in event_reader(events_path)
                                                if r["kind"] == event_kind])
            if frame is not None:
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                frame.Destroy()
                frame = None
                gui.Yield()
            if support is not None:
                report["product_module_sha256"] = support.module_origins(
                    "source", required_modules=("bootstrap", "carr_library.application",
                                                "carr_library.ui.desktop_app",
                                                "carr_library.ui.federated_search"))
    except BaseException:
        report["failures"].append(traceback.format_exc())
    finally:
        if support is not None and frame is not None:
            try:
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                frame.Destroy()
                frame = None
                if gui is not None:
                    gui.Yield()
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if capture is not None:
            try:
                if capture_started:
                    capture.__exit__(None, None, None)
            except BaseException:
                report["failures"].append(traceback.format_exc())
            try:
                report["loopback_render_audio"] = capture.evidence()
                support.require(capture_started and capture.error is None
                                and capture.packet_count >= 10 and capture.nonzero_packets >= 10
                                and capture.path.is_file(),
                                "The actual research/NVDA flow did not produce non-silent loopback PCM.")
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if process is not None:
            try:
                if support is not None:
                    report["nvda_shutdown"] = {}
                    support.shutdown_owned_nvda(process, native, report["nvda_shutdown"])
                else:
                    # Preserve the historical standalone CLI. The owned source
                    # contract above always uses the verified process/window path.
                    stopped = subprocess.run([str(args.nvda_root.resolve() / "nvda.exe"), "--quit"],
                                             timeout=15, check=False, capture_output=True)
                    process.wait(timeout=15)
                    if stopped.returncode != 0:
                        raise RuntimeError(f"Owned NVDA quit returned {stopped.returncode}.")
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if support is not None and events_path is not None:
            try:
                captured = support.read_events(events_path, complete=True)
                support.require(captured and captured[-1].get("kind") == "observer_stopped"
                                and all(row.get("pid") == process.pid for row in captured),
                                "The owned research observer did not close its exact transcript.")
                support.require(captured[-1].get("gesture_observation_errors") == []
                                and captured[-1].get("gesture_observation_error_count") == 0,
                                "The passive NVDA gesture observer did not complete cleanly.")
                support.require(endpoint is None
                    or captured[-1].get("configured_output_device") == endpoint['endpoint_id'],
                    "The actual NVDA configuration changed the selected render endpoint.")
                report.update(transcript_sha256=sha256(events_path.read_bytes()).hexdigest(),
                              transcript_records=len(captured))
                support.application_identity("source", require_uninstalled=True)
            except BaseException:
                report["failures"].append(traceback.format_exc())
        try:
            resources.close()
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
