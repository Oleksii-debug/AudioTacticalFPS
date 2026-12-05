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
ESPEAK_VOICES = {"en": "en", "uk": "uk"}


def expected_short_quotation(library, workspace, imported):
    """The native Search Center defaults to phrase retrieval and short excerpts."""
    hit, = library.search(workspace, "Railway", mode="phrase", result_mode="short")
    if (hit.quote != QUOTE or hit.verified is not True or hit.workspace != workspace
            or hit.revision != imported["id"] or hit.edition_id != imported["edition"]):
        raise AssertionError("The native short quotation fixture is not exact and source-bound.")
    return hit


class OwnedSpeechWait:
    """Exact observed text, bounded by real driver progress and the whole run.

    A long source has to pass through the unmodified speech queue. Fresh owned
    synth delivery/completion can renew the 12-second inactivity allowance;
    generated text alone, foreign events and replayed records cannot do so.
    The existing absolute native deadline always remains authoritative.
    """
    def __init__(self, events, *, after, nvda_pid, target_pid, synth, kind,
                 required, label, deadline, clock=monotonic):
        self.events, self.after = events, after
        self.nvda_pid, self.target_pid = nvda_pid, target_pid
        self.synth, self.kind = synth, kind
        self.required, self.label = tuple(required), label
        self.deadline, self.clock = deadline, clock
        self.last_progress = clock()
        self.last_sequence = 0
        self.owned_delivery = False
        self.rows = []

    def __call__(self):
        now = self.clock()
        if now >= self.deadline:
            raise TimeoutError("Native absolute deadline: " + self.label)
        rows = self.events()[self.after:]
        delivered = []
        for row in rows:
            if row.get("pid") != self.nvda_pid:
                continue
            sequence = row.get("sequence")
            if type(sequence) is not int or sequence <= 0:
                continue
            focus = row.get("focus")
            owned = (row.get("synth") == self.synth and row.get("kind") == self.kind and type(focus) is dict
                     and focus.get("process_id") == self.target_pid
                     and type(row.get("text")) is str)
            if owned:
                delivered.append(row)
            if sequence <= self.last_sequence:
                continue
            self.last_sequence = sequence
            if row.get("kind") == self.kind:
                # A completion carries no target identity. It can extend the
                # allowance only once, for the most recent owned delivery;
                # intervening foreign-focus/driver speech withdraws eligibility.
                self.owned_delivery = owned
                if owned:
                    self.last_progress = now
            elif self.kind == "synth_speech" and row.get("kind") == "synth_done":
                if self.owned_delivery and row.get("synth") == self.synth:
                    self.last_progress = now
                self.owned_delivery = False
        self.rows = delivered
        text = " ".join(row["text"] for row in delivered).casefold()
        if all(part.casefold() in text for part in self.required):
            return True
        if now - self.last_progress >= 12:
            raise TimeoutError("NVDA speech made no owned progress for 12 seconds: " + self.label)
        return False


def fail_native_sequence(wx, gui, timers, failures, reason, *, owned_keys=None):
    """Schedule the exact outer loop to exit, then unwind its owned modals.

    ExitMainLoop dispatches through the active-loop state, which may still be a
    native modal even in CallAfter. GetMainLoop identifies the application's
    actual outer loop; ScheduleExit retains that request through modal unwind.
    """
    if failures:
        return
    failures.append(reason)
    for timer in timers:
        try:
            timer.Stop()
        except BaseException:
            failures.append("Owned timer cleanup also failed: " + traceback.format_exc())
    if owned_keys is not None:
        try:
            owned_keys.close()
        except BaseException:
            failures.append("Owned native key cleanup also failed: " + traceback.format_exc())
    try:
        outer = gui.GetMainLoop()
        if outer is None:
            raise RuntimeError("The owned application's outer event loop is absent.")
        outer.ScheduleExit()
    except BaseException:
        failures.append("Owned outer event-loop cleanup also failed: " + traceback.format_exc())
    for window in list(wx.GetTopLevelWindows()):
        try:
            if isinstance(window, wx.Dialog) and window.IsModal():
                window.EndModal(wx.ID_CANCEL)
        except BaseException:
            failures.append("Owned modal cleanup also failed: " + traceback.format_exc())


def read_events(path):
    if not path.is_file():
        return []
    raw = path.read_bytes()
    # A writer may have flushed a prefix while the last record is still being
    # written. Completed malformed records fail; an incomplete tail is retried.
    return [json.loads(line) for line in raw.split(b"\n")[:-1] if line]


def start_nvda(root, profile, log, requested_synth, *, event_reader=read_events,
               output_device=None, voice=None):
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    if voice is not None and (requested_synth != "espeak" or voice not in ESPEAK_VOICES.values()):
        raise ValueError("Select an exact bundled eSpeak voice for the private acceptance profile.")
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
        "volume = 100\n" + ("" if voice is None else "voice = " + voice + "\n") +
        "[keyboard]\n"
        "speakTypedCharacters = False\n"
        "speakTypedWords = False\n" + (owned_source_support().render_capture_support()
            .profile_audio_section(output_device) if output_device is not None else ""),
        encoding="utf-8")
    process = start_owned_process([str(executable), "--minimal", "--ease-of-access", "--no-sr-flag",
                                "--config-path=" + str(profile),
                                "--log-file=" + str(log), "--log-level=12"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
                if voice is not None and (type(ready[0].get("voice")) is not str
                                           or ready[0]["voice"] != voice):
                    raise RuntimeError("Requested private eSpeak voice was not selected: " + repr(ready))
                if output_device is not None and ready[0].get("configured_output_device") != output_device:
                    raise RuntimeError("The actual NVDA configuration did not retain the literal endpoint ID.")
                return process, events_path, ready[0]
            sleep(0.1)
        raise TimeoutError("NVDA did not start its speech observer within 40 seconds.")
    except BaseException as error:
        # A launcher may already have exited while its owned descendants live.
        try:
            stop_owned_process(process)
        except BaseException as cleanup:
            error.add_note('NVDA startup cleanup also failed: ' + str(cleanup))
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


# Both native probes use the same owned, one-edge-per-tick keyboard contract.
NativeKeyChord = owned_source_support().NativeKeyChord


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
        voice = ESPEAK_VOICES[args.ui_language] if requested_synth == "espeak" else None
        process, events_path, identity = start_nvda(args.nvda_root.resolve(), output / "profile",
                                                  output / "nvda.log", requested_synth,
                                                  event_reader=event_reader,
                                                  output_device=endpoint['endpoint_id'] if endpoint else None,
                                                  voice=voice)
        report["nvda"] = identity
        report["requested_espeak_voice"] = voice
        report["nvda_profile_sha256"] = sha256((output / "profile" / "nvda.ini").read_bytes()).hexdigest()
        report["observer_sha256"] = sha256(Path(identity["observer_path"]).read_bytes()).hexdigest()
        if support is not None:
            capture = support.create_render_capture(receipt, output / "synthetic-research-output.wav")
            capture.__enter__()
            capture_started = True
        failures = report["failures"]
        timers = []
        marks = {}
        actions = []
        state = {}

        def fail(reason):
            fail_native_sequence(wx, gui, timers, failures, reason,
                                 owned_keys=state.get("native_chord"))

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
            return [row for row in event_reader(events_path)[marks[mark]:]
                    if row["kind"] == event_kind
                    and row.get("focus", {}).get("process_id") == os.getpid()]

        def mark(name):
            marks[name] = len(event_reader(events_path))

        def spoken(mark_name, required):
            text = " ".join(row["text"] for row in speech_since(mark_name))
            return all(part.casefold() in text.casefold() for part in required)

        def require_foreground(control=None):
            focus = wx.Window.FindFocus()
            owner = wx.GetTopLevelParent(focus) if focus is not None else None
            if (owner is None or foreground() != owner.GetHandle()
                    or control is not None and focus != control):
                raise RuntimeError("The tested window does not own native foreground input.")

        def press(code, modifiers=wx.MOD_NONE):
            require_foreground()
            if not simulator.Char(code, modifiers):
                raise RuntimeError("Windows did not accept the requested keyboard event.")
            actions.append({"key": code, "modifiers": modifiers})

        def reading_chord(control, keys, label):
            hwnd, source = int(control.GetHandle()), control.GetValue()

            def guard():
                require_foreground(control)
                if (not isinstance(control, wx.TextCtrl) or control.IsEditable()
                        or int(control.GetHandle()) != hwnd or control.GetValue() != source):
                    raise RuntimeError("Native reading lost its exact immutable text control.")

            chord = NativeKeyChord(simulator, keys, guard, actions)
            state["native_chord"] = chord
            report.setdefault("native_reading_chords", []).append(dict(
                command=label, hwnd=hwnd, source_sha256=sha256(source.encode("utf-8")).hexdigest()))
            yield from wait(chord, label)
            state.pop("native_chord")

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
            observed = OwnedSpeechWait(lambda: event_reader(events_path), after=marks[mark_name],
                nvda_pid=identity["pid"], target_pid=os.getpid(), synth=requested_synth,
                kind=event_kind, required=parts, label=label, deadline=native_deadline)
            yield from wait(observed, "NVDA speech: " + label,
                            max(0, native_deadline - monotonic()))
            rows = observed.rows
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
            hit, = library.search(workspace, "Railway")
            expected_hit = expected_short_quotation(library, workspace, imported)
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
                check("details contain the exact immutable quotation", expected_hit.quote in details.GetValue())
                check("source details are native read-only text", not details.IsEditable())
                # Selection is still an actual native keyboard action. Long
                # selections report their length; request genuine NVDA reading
                # from the native caret before requiring the exact quotation.
                yield from reading_chord(details, (wx.WXK_CONTROL, ord("A")),
                                         "native Ctrl+A in details")
                yield from wait(lambda: details.GetSelection() == (0, details.GetLastPosition()),
                                "Ctrl+A selects the exact native details")
                yield from reading_chord(details, (wx.WXK_CONTROL, wx.WXK_HOME),
                                         "native Ctrl+Home in details")
                yield from wait(lambda: details.GetInsertionPoint() == 0,
                                "Ctrl+Home anchors native details reading")
                mark("excerpt")
                # Pinned globalCommands.py binds desktop NVDA+Down to Say All.
                yield from reading_chord(details, (wx.WXK_INSERT, wx.WXK_DOWN),
                                         "native NVDA Say All in details")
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
                yield from reading_chord(reader, (wx.WXK_CONTROL, ord("A")),
                                         "native Ctrl+A in original context")
                yield from wait(lambda: reader.GetSelection() == (0, reader.GetLastPosition()),
                                "Ctrl+A selects the exact native original context")
                yield from reading_chord(reader, (wx.WXK_CONTROL, wx.WXK_HOME),
                                         "native Ctrl+Home in original context")
                yield from wait(lambda: reader.GetInsertionPoint() == 0,
                                "Ctrl+Home anchors native original reading")
                mark("context_text")
                yield from reading_chord(reader, (wx.WXK_INSERT, wx.WXK_DOWN),
                                         "native NVDA Say All in original context")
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
                    received = wx.TheClipboard.GetData(clipboard)
                    report["quotation_clipboard"] = dict(received=bool(received),
                        expected=expected_hit.quote, actual=clipboard.GetText(),
                        source_revision=expected_hit.revision, source_edition=expected_hit.edition_id)
                    check("native copy publishes the exact source quotation",
                          received and clipboard.GetText() == expected_hit.quote)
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

            native_deadline = monotonic() + 180
            timers.append(wx.CallLater(300, step))
            timers.append(wx.CallLater(180000, fail, "NVDA keyboard acceptance exceeded 180 seconds."))
            gui.MainLoop()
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
                shutdown_support = support if support is not None else owned_source_support()
                shutdown_native = native if support is not None else shutdown_support.native_functions()
                report["nvda_shutdown"] = {}
                shutdown_support.shutdown_owned_nvda(process, shutdown_native, report["nvda_shutdown"])
            except BaseException:
                report["failures"].append(traceback.format_exc())
            finally:
                try:
                    from carr_library.audio.capture_process import stop_owned_process
                    stop_owned_process(process)
                except BaseException:
                    report["failures"].append(traceback.format_exc())
        if support is not None and events_path is not None:
            try:
                captured = support.read_events(events_path, complete=True)
                support.require(captured and captured[-1].get("kind") == "observer_stopped"
                                and all(row.get("pid") == process.pid for row in captured),
                                "The owned research observer did not close its exact transcript.")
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
