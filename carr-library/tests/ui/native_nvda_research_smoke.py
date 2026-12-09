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
The opt-in owned contract requires signed CI prerequisites, genuine eSpeak and
actual loopback PCM. Source mode requires exact source origins and no installed
application. Explicit installed mode uses the admitted checkout only as a byte
reference and verifies actual installed origins without adding source paths.
"""
from argparse import ArgumentParser
from contextlib import ExitStack
from dataclasses import replace
import ctypes
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import traceback


NVDA_VERSION = "2026.3.2"
QUOTE = "Railway libraries support academic research."
RAW_SOURCE = QUOTE + " Український оригінал залишається незмінним."
DRAFT = "Unsaved NVDA research note remains separate."
# Catalog source pages use edition identity order, not creation order. Keep the
# wanted source after every "nvda-archive-..." fixture so continuation is always
# exercised, instead of randomly assuming it falls in the first 500 segments.
SOURCE_EDITION = "nvda-source-edition"


def await_search_result(wx, frame, results, next_page, press, mark, wait, receipt,
                        *, restored, clock=monotonic):
    """Follow the native bounded-source continuation within the original 20 s."""
    deadline = clock() + 20

    def remaining():
        value = deadline - clock()
        if value <= 0:
            raise TimeoutError("source search and result focus")
        return value

    if restored:
        yield from wait(lambda: not frame.working and results.GetCount() == 0
                        and next_page.IsEnabled(), "empty source page exposes native continuation",
                        remaining())
        receipt["empty_first_page"] = True
        receipt["first_page_results"] = results.GetCount()
        remaining()  # Never send another key after the original search deadline.
        mark("results")
        # Both localized production buttons have the P mnemonic. This must be
        # a genuine OS key event; calling next_page's handler would skip the UI.
        press(ord("P"), wx.MOD_ALT)
        receipt["native_next_page_key"] = "Alt+P"
    yield from wait(lambda: not frame.working and results.GetCount() == 1
                    and wx.Window.FindFocus() == results, "source search and result focus",
                    remaining())
    receipt["result_count"] = results.GetCount()
    receipt["result_focus"] = True
    receipt["shared_deadline_seconds"] = 20


def fresh_copy_status(before, current, language, library):
    """Require this action's exact localized publication status for its library."""
    if language == "en":
        success = f"Quote copied from {library}."
        suffix = " Keep the application open while pasting."
    elif language == "uk":
        success = f"Цитату скопійовано з бібліотеки {library}."
        suffix = " Не закривайте застосунок, доки не вставите текст."
    else:
        raise ValueError("Unsupported copy acceptance language.")
    accepted = (success, success + suffix)
    return type(before) is str and type(current) is str and before not in accepted and current in accepted


def focus_initial_library(wx, libraries, mark, press, wait, speech):
    """Wait for native focus speech before sending any redundant navigation."""
    mark("libraries")
    press(wx.WXK_TAB, wx.MOD_SHIFT)
    yield from wait(lambda: wx.Window.FindFocus() == libraries, "Shift+Tab to libraries")
    # A native report list already focuses its initial row on entry. Home in
    # that state is redundant and may interrupt the pending eSpeak utterance
    # without causing another focus announcement. Retain Home when needed for
    # a different row or the legacy control.
    focused_item = getattr(libraries, "GetFocusedItem", None)
    if focused_item is None or focused_item() != 0:
        press(wx.WXK_HOME)
    yield from speech("libraries", ["NVDA synthetic library"], "selected source library")


def read_events(path):
    if not path.is_file():
        return []
    raw = path.read_bytes()
    # A writer may have flushed a prefix while the last record is still being
    # written. Completed malformed records fail; an incomplete tail is retried.
    return [json.loads(line) for line in raw.split(b"\n")[:-1] if line]


def start_nvda(root, profile, log, requested_synth, *, event_reader=read_events,
                output_device=None, ui_language="en"):
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    voice, _language = owned_source_support().espeak_voice(ui_language)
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
    if requested_synth == 'espeak':
        shutil.copyfile(Path(__file__).resolve().parents[2] / 'scripts/nvda_pcm_observer.py',
                       profile / 'scratchpad/nvda_pcm_observer.py')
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
        f"voice = {voice}\n"
        "rate = 100\n"
        "volume = 100\n"
        "[keyboard]\n"
        "keyboardLayout = desktop\n"
        "NVDAModifierKeys = 6\n"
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
                if requested_synth == "espeak":
                    owned_source_support().validate_voice(ready[0], ui_language)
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
    mode = getattr(args, "mode", None)
    if mode not in (None, "source", "installed"):
        raise ValueError("Unknown owned application import mode.")
    owned = args.owned_source_receipt is not None
    if not owned:
        if args.source_commit is not None or mode is not None:
            raise ValueError("An exact source commit requires the owned runtime receipt.")
        return False
    if args.source is None or args.source_commit is None:
        raise ValueError("Owned source acceptance requires its checkout and exact commit.")
    if type(args.source_commit) is not str or re.fullmatch(r"[0-9a-f]{40}", args.source_commit) is None:
        raise ValueError("Owned acceptance requires an exact product source commit.")
    if args.speech_output != "espeak":
        raise ValueError("Owned source acceptance requires genuine eSpeak output.")
    return True


def bind_owned_imports(support, mode):
    """Keep source injection exclusive to source mode; attest installed roots."""
    support.require(mode in ("source", "installed"), "Unknown owned application import mode.")
    support.application_identity(mode, require_uninstalled=mode == "source")
    checkout = support.CHECKOUT.resolve(strict=True)
    sources = {"bootstrap": checkout / "bootstrap", "carr_library": checkout / "src/carr_library"}
    if mode == "source":
        sys.path[:0] = [str(checkout / "src"), str(checkout)]
        expected = sources
    else:
        installed = Path(sysconfig.get_paths()["purelib"]).resolve(strict=True)
        support.require(installed.is_relative_to(Path(sys.prefix).resolve(strict=True))
                        and not installed.is_relative_to(checkout),
                        "Owned installed imports must come from the selected interpreter environment.")
        expected = {name: installed / name for name in sources}
    # Inspect both regular package specifications before executing either root.
    for name, directory in expected.items():
        spec = importlib.util.find_spec(name)
        support.require(spec is not None and type(spec.origin) is str
                        and Path(spec.origin).resolve(strict=True) == directory / "__init__.py"
                        and spec.submodule_search_locations is not None
                        and [Path(path).resolve(strict=True) for path in spec.submodule_search_locations]
                            == [directory],
                        "Owned application package origin differs: " + name)
        support.require(sha256(Path(spec.origin).read_bytes()).digest()
                        == sha256((sources[name] / "__init__.py").read_bytes()).digest(),
                        "Owned application package bytes differ: " + name)
    for name in expected:
        importlib.import_module(name)
    return support.module_origins(mode, required_modules=("bootstrap", "carr_library"))


def owned_source_support():
    script = Path(__file__).resolve().parents[2] / "scripts/windows_nvda_reader_smoke.py"
    spec = importlib.util.spec_from_file_location("research_owned_nvda_contract", script)
    support = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(support)
    return support


# Both native probes use the same guarded key-edge implementation.
NativeReadAll = owned_source_support().NativeReadAll


def retire_source_desktop(wx, gui, frame):
    """Use the production close handler before detaching its data root."""
    retired = {"destroyed": False}

    def observe_destroy(event):
        if event.GetEventObject() is frame:
            retired["destroyed"] = True
        event.Skip()

    frame.Bind(wx.EVT_WINDOW_DESTROY, observe_destroy)
    gui.SetTopWindow(None)
    if not frame.Close():
        raise AssertionError("The source desktop refused normal close.")
    progress = frame.operation_progress
    progress_closed = bool(progress.closed)
    progress_timer_stopped = not progress.timer.IsRunning()
    if not frame._closing or not progress_closed or not progress_timer_stopped:
        raise AssertionError("The source desktop did not retire its progress timer before destruction.")
    yield (lambda: retired["destroyed"], "source desktop completed native retirement", 20)
    lifetime = {"source_destroyed": retired["destroyed"],
                "progress_closed": progress_closed,
                "progress_timer_stopped": progress_timer_stopped,
                "main_loop_running": bool(gui.IsMainLoopRunning()),
                "exit_on_frame_delete": bool(gui.GetExitOnFrameDelete())}
    if (not all(lifetime[key] for key in ("source_destroyed", "progress_closed",
                                         "progress_timer_stopped", "main_loop_running"))
            or lifetime["exit_on_frame_delete"]):
        raise AssertionError("The source desktop did not finish bounded native retirement.")
    return lifetime


def import_synthetic_scan(library, workspace, root, output):
    """Actual PDF OCR; independent synthetic oracle, not human acceptance."""
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas
    from carr_library.extract.ocr_runtime import verify_ocr_bundle
    from carr_library.extract.page_ocr import Config
    from carr_library.ingest.worker import load_request

    runtime = verify_ocr_bundle(Path(os.environ["CARR_OCR_DIR"]))
    runtime.require_languages("eng+ukr")
    runtime.assert_unchanged()
    font_path = Path(os.environ["WINDIR"]) / "Fonts/arial.ttf"
    font = ImageFont.truetype(str(font_path), 56)
    width = int(font.getlength(RAW_SOURCE)) + 200
    height = 250
    image = Image.new("RGB", (width, height), "white")
    ImageDraw.Draw(image).text((100, 65), RAW_SOURCE, font=font, fill="black")
    source = root / "Український synthetic scanned document.pdf"
    pdf = Canvas(str(source), pagesize=(width * 72 / 200, height * 72 / 200))
    pdf.drawImage(ImageReader(image), 0, 0, width * 72 / 200, height * 72 / 200)
    pdf.save()
    original = source.read_bytes()
    asset = sha256(original).hexdigest()
    (output / "synthetic-ocr-input.pdf").write_bytes(original)
    config = Config(languages="eng+ukr", dpi=200, timeout=90)
    candidate = library.import_file(
        workspace, source, title="NVDA source title",
        authors=("NVDA synthetic author",), language="en", config=config,
        edition_id=SOURCE_EDITION)
    request_id = candidate["request_id"]
    assert candidate["state"] == "quarantined" and not candidate["verified"], candidate
    assert library.browse(workspace) == () and library.search(workspace, "Railway") == ()
    pending = library.pending_review(workspace, request_id)
    (output / "synthetic-ocr-candidate.json").write_text(
        json.dumps(pending, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert pending["method"] == "ocr_candidate" and pending["physical"] == 1
    assert pending["asset_sha256"] == asset
    raw = pending["raw_text"]
    assert raw.rstrip("\r\n") == RAW_SOURCE, repr(raw)
    assert sha256(raw.encode("utf-8")).hexdigest() == pending["raw_sha256"]
    library.confirm_import_review(
        workspace, request_id, "Automated independent synthetic ground truth",
        confirmed=True, expected_checksum=pending["checksum"])
    imported = library.resume_import(workspace, request_id)
    assert imported["state"] == "complete" and imported["id"] == candidate["id"]
    assert imported["asset"] == asset and not imported["verified"]
    assert library.pending_review(workspace, request_id) is None
    assert library.assets.resolve(asset).read_bytes() == original
    assert source.read_bytes() == original
    source.unlink()
    assert not source.exists()
    runtime.assert_unchanged()
    receipt = dict(
        status="PASS", input_sha256=asset, font_sha256=sha256(font_path.read_bytes()).hexdigest(),
        expected_text=RAW_SOURCE, raw_sha256=pending["raw_sha256"], raw_text=raw,
        review_checksum=pending["checksum"], render_sha256=pending["render_sha256"],
        checkpoint_sha256=pending["checkpoint_sha256"], physical=pending["physical"],
        method=pending["method"], request_id=request_id, job=imported["id"],
        external_source_removed=True, verified_runtime=runtime.fingerprint(),
        review="AUTOMATED_SYNTHETIC_ORACLE", human_quality="NOT_RUN")
    (output / "synthetic-ocr-receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    assert load_request(library.root, request_id)["state"] == "complete"
    return imported, receipt


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--nvda-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ui-language", choices=("en", "uk"), default="en")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--mode", choices=("source", "installed"),
                        help="Owned application import mode; source is the default. Requires the owned runtime receipt.")
    parser.add_argument("--owned-source-receipt", type=Path,
                        help="Require an exact product checkout and its owned signed CI runtime.")
    parser.add_argument("--source-commit",
                        help="Exact checkout SHA; requires --owned-source-receipt and --source.")
    parser.add_argument("--speech-output", choices=("espeak", "text"), default="espeak",
                        help="text observes actual NVDA-generated text with its bundled No speech driver; it does not qualify audio")
    parser.add_argument("--restored-library", action="store_true",
                        help="Use a physically restored 520-edition synthetic library in the owned native journey.")
    parser.add_argument("--ocr-restored-library", action="store_true",
                        help="Use a real scanned PDF as the searched/restored source instead of the TXT fixture.")
    parser.add_argument("--save-crash-reopen", action="store_true",
                        help="After native research, save two note revisions by keyboard and recover from abrupt restore-worker death.")
    args = parser.parse_args()
    if args.save_crash_reopen and (not args.restored_library or args.speech_output != "espeak"
                                   or args.ocr_restored_library):
        parser.error("--save-crash-reopen requires restored TXT library and actual eSpeak")
    if args.ocr_restored_library and not args.restored_library:
        parser.error("--ocr-restored-library requires --restored-library")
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
    support = native = capture = events_path = sampler = None
    endpoint = None
    capture_started = False
    resources = ExitStack()
    event_reader = read_events
    try:
        if sys.platform != "win32":
            raise RuntimeError("This acceptance requires actual Windows.")
        owned = owned_source_options(args)
        if args.restored_library and (not owned or args.mode == "installed"):
            raise ValueError("Restored-library acceptance requires the exact owned source runtime.")
        if owned:
            mode = args.mode or "source"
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
            identity = support.application_identity(mode, require_uninstalled=mode == "source")
            private = Path(resources.enter_context(
                TemporaryDirectory(prefix="resonance-nvda-research-", dir=runner_temp)))
            resources.enter_context(support.isolated_product_locations(private))
            native = support.native_functions()
            support.require_no_nvda(native)
            report.update(identity, mode=mode, source_commit=args.source_commit,
                          owned_source_runtime=receipt, application_build="NOT_RUN",
                          selected_render_endpoint=endpoint,
                          application_install="NOT_RUN", owned_source_contract=mode == "source",
                          owned_installed_contract=mode == "installed",
                          product_pid=os.getpid(),
                          probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                          owned_support_sha256=sha256(Path(support.__file__).read_bytes()).hexdigest(),
                          profile_isolation={key: os.environ[key] for key in ("APPDATA", "LOCALAPPDATA")})
        if support is not None:
            report["initial_product_module_sha256"] = bind_owned_imports(support, mode)
        elif args.source is not None:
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
        if (args.source is None or (support is not None and mode == "installed")) and any(
                Path(v["path"]).is_relative_to(checkout) for v in origins.values()):
            raise AssertionError("Installed acceptance imported application code from the checkout.")
        report.update(python=sys.version, windows=platform.platform(), wx=wx.version(),
                      source_override=(str(args.source) if args.source is not None
                                       and (support is None or mode == "source") else None),
                      source_reference=str(args.source) if args.source is not None else None,
                      origins=origins)
        failures = report["failures"]
        timers = []
        marks = {}
        actions = []
        state = {}

        def fail(reason):
            if state.get("failed"):
                return
            state["failed"] = True
            failures.append(reason)
            reader = state.get("native_reader")
            if reader is not None:
                try:
                    reader.close()
                except BaseException:
                    failures.append("Native key cleanup also failed: " + traceback.format_exc())
            for timer in timers:
                try:
                    timer.Stop()
                except BaseException:
                    failures.append("Scenario timer cleanup also failed: " + traceback.format_exc())
            # ExitMainLoop does nothing while a modal loop is active in the
            # pinned wxWidgets 3.2.8. Schedule the actual outer loop explicitly.
            try:
                outer = gui.GetMainLoop()
                if outer is not None:
                    outer.ScheduleExit()
            except BaseException:
                failures.append("Outer event-loop cleanup also failed: " + traceback.format_exc())
            for window in list(wx.GetTopLevelWindows()):
                try:
                    if isinstance(window, wx.Dialog) and window.IsModal():
                        window.EndModal(wx.ID_CANCEL)
                except BaseException:
                    failures.append("Native modal cleanup also failed: " + traceback.format_exc())

        class ProbeApp(wx.App):
            def OnExceptionInMainLoop(self):
                fail(traceback.format_exc())
                return False

        gui = ProbeApp(False)
        if args.save_crash_reopen:
            # The recovery probe deliberately retires its last desktop before
            # asynchronous restoration creates the next one. Keep the wx event
            # loop owned by the probe across that interval, as in the existing
            # native incremental-backup gate. Final acceptance/cleanup exits it
            # explicitly; closing the old frame must not tear down the loop
            # while the sequence still owns timers and a restore future.
            gui.SetExitOnFrameDelete(False)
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
            record_speech(mark_name, parts, label)

        def record_speech(mark_name, parts, label):
            rows = speech_since(mark_name)
            report.setdefault("speech_assertions", []).append({
                "name": label, "required_text": parts,
                "sequences": [r["sequence"] for r in rows],
                "actual_text": [r["text"] for r in rows],
            })

        def read_source(control, target, mark_name, parts, label):
            mark(mark_name)
            reader = NativeReadAll(wx, simulator, foreground, actions, control, target, True)
            state["native_reader"] = reader
            completed = False
            try:
                # The gesture and its genuine synth observation share the
                # original 12-second checkpoint; neither gets a fresh budget.
                yield from wait(lambda: reader() and spoken(mark_name, parts), "NVDA speech: " + label)
                record_speech(mark_name, parts, label)
                completed = True
            finally:
                state.pop("native_reader", None)
                reader.close(suppress_errors=not completed)

        with TemporaryDirectory(prefix="resonance-nvda-fixture-") as temporary:
            root = Path(temporary)
            library = LibraryApp(root / "library")
            library_name = "NVDA synthetic library"
            workspace = library.create_workspace(library_name)
            topic = library.create_topic(workspace, "NVDA synthetic topic")
            if args.ocr_restored_library:
                imported, report["ocr_source"] = import_synthetic_scan(library, workspace, root, output)
            else:
                imported = library.add_text(workspace, "NVDA source title", RAW_SOURCE,
                                            authors=("NVDA synthetic author",), language="en",
                                            edition_id=SOURCE_EDITION)
            hit, = library.search(workspace, "Railway")
            if args.ocr_restored_library:
                assert hit.verified, "OCR publication did not grant reviewed quotation authority."
            evidence_id = library.save_hit(workspace, topic, hit.ref, hit.revision, "Saved note.")
            before_evidence = library.evidence(workspace, topic)
            before_source = library.assets.resolve(imported["asset"]).read_bytes()
            if args.restored_library:
                # The earlier mixed-format source route proves bulk import and
                # notebook exports. Here the actual native search must use a
                # restored catalog above the old 500-edition literal ceiling.
                from carr_library.library_backup import restore_backup, verify_backup
                before_context = library.context(workspace, hit.ref, hit.revision)
                before_copy = library.copy(workspace, hit.ref, hit.revision)
                if ((before_context.page(0).raw_text.rstrip("\r\n") if args.ocr_restored_library
                     else before_context.page(0).raw_text) != RAW_SOURCE
                        or before_context.page(0).quote != hit.quote
                        or hit.quote not in QUOTE
                        or before_copy != hit.quote + '\n\nCitation: ' + hit.citation):
                    raise AssertionError("Original context or copy does not match the independent source.")
                originals = {imported["asset"]: sha256(before_source).hexdigest()}
                for index in range(519):
                    other = library.add_text(
                        workspace, f"Independent synthetic edition {index:04d}",
                        f"Restored independent archive document {index:04d}.",
                        language="en", edition_id=f"nvda-archive-{index:04d}")
                    asset = other["asset"]
                    originals[asset] = sha256(library.assets.resolve(asset).read_bytes()).hexdigest()
                if len(originals) != 520:
                    raise AssertionError("Native restored fixture must contain 520 distinct original assets.")
                archive = root / "checked-backup"
                manifest_sha = library.backup(archive)
                manifest = verify_backup(archive, manifest_sha)
                if len(manifest["assets"]) != 520:
                    raise AssertionError("Backup did not contain every original asset.")
                def archive_inventory():
                    return {str(p.relative_to(archive)): sha256(p.read_bytes()).hexdigest()
                            for p in archive.rglob("*") if p.is_file()}
                before_archive = archive_inventory()
                deleted = library.root
                shutil.rmtree(deleted)
                if deleted.exists():
                    raise AssertionError("The original live library was not removed.")
                library = LibraryApp(restore_backup(archive, root / "restored-library", manifest_sha))
                restored_assets = {asset: sha256(library.assets.resolve(asset).read_bytes()).hexdigest()
                                   for asset in originals}
                with library.read(workspace) as db:
                    count = db.execute("SELECT count(*) FROM catalog_edition").fetchone()[0]
                    integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
                if (restored_assets != originals or count != 520 or integrity != "ok"
                        or library.evidence(workspace, topic) != before_evidence
                        or archive_inventory() != before_archive):
                    raise AssertionError("Restored source, edition, evidence or archive identity differs.")
                restored_hit, = library.search(workspace, "Railway")
                if restored_hit.ref == hit.ref or replace(restored_hit, ref=hit.ref) != hit:
                    raise AssertionError("Restored stable result differs or reused an ephemeral handle.")
                if (library.context(workspace, restored_hit.ref, restored_hit.revision) != before_context
                        or library.copy(workspace, restored_hit.ref, restored_hit.revision) != before_copy):
                    raise AssertionError("Restored original context or exact citation copy differs.")
                if args.ocr_restored_library:
                    replay = library.resume_import(workspace, imported["request_id"])
                    assert replay["state"] == "complete" and replay["id"] == imported["id"]
                    assert replay["asset"] == imported["asset"]
                    assert library.pending_review(workspace, imported["request_id"]) is None
                    with library.read(workspace) as db:
                        assert db.execute("SELECT count(*) FROM catalog_edition").fetchone()[0] == 520
                    assert library.evidence(workspace, topic) == before_evidence
                    report["ocr_source"]["restored_replay"] = "PASS"
                report["restored_library"] = {
                    "status": "PASS", "editions": count, "originals": len(originals),
                    "original_root_removed": True, "source_hashes_equal": True,
                    "archive_unchanged": True, "evidence_equal": True,
                    "result_equal": True, "distinct_ephemeral_refs": True,
                    "context_equal": True, "copy_equal": True, "manifest_sha256": manifest_sha,
                    "sqlite_integrity": integrity,
                    "corpus": ("one scanned PDF and 519 TXT originals" if args.ocr_restored_library
                               else "520 distinct synthetic TXT originals"),
                }
            # Bulk fixture preparation is not part of the bounded audio journey.
            # Start the owned NVDA and capture only after the actual restore checks.
            process, events_path, identity = start_nvda(args.nvda_root.resolve(), output / "profile",
                                                      output / "nvda.log", requested_synth,
                                                      event_reader=event_reader,
                                                       output_device=endpoint['endpoint_id'] if endpoint else None,
                                                       ui_language=args.ui_language)
            report["nvda"] = identity
            report.setdefault("audio_session_diagnostics", {})["after_ready"] = (
                owned_source_support().observe_owned_audio(endpoint['endpoint_id'] if endpoint else None, process))
            report["nvda_profile_sha256"] = sha256((output / "profile" / "nvda.ini").read_bytes()).hexdigest()
            report["observer_sha256"] = sha256(Path(identity["observer_path"]).read_bytes()).hexdigest()
            if support is not None:
                capture = support.create_render_capture(receipt, output / "synthetic-research-output.wav")
                capture.__enter__()
                capture_started = True
                support.record_capture_boundary(report, 'start')
                sampler = support.start_audio_sampler(process, endpoint["endpoint_id"] if endpoint else None,
                                                      private, output, report)
            frame = DesktopFrame(library, ui_language=args.ui_language)
            frame._open_workspace(workspace, topic)
            frame.SetSize((1180, 980))
            gui.SetTopWindow(frame)
            frame.Show()
            frame.Raise()

            def sequence():
                nonlocal frame, library, capture, capture_started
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
                status_control = named(center, captions["status"])
                check("native accelerator opens the production Search Center", center.IsModal())
                yield from wait(lambda: wx.Window.FindFocus() == query, "initial query focus")
                yield from speech("open", [captions["center"], captions["query"]], "dialog and search input")
                yield from focus_initial_library(wx, libraries, mark, press, wait, speech)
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
                next_page = named(center, "Next source search page" if en
                                  else "Наступна сторінка пошуку джерел")
                report["native_source_search"] = {}
                yield from await_search_result(
                    wx, frame, results, next_page, press, mark, wait,
                    report["native_source_search"], restored=args.restored_library)
                yield from speech("results", ["NVDA source title", "NVDA synthetic author"], "source result identity")
                mark("details")
                press(wx.WXK_TAB)
                yield from wait(lambda: wx.Window.FindFocus() == details, "Tab to source details")
                yield from speech("details", [captions["details"]], "read-only details name")
                check("details contain the exact immutable quotation", QUOTE in details.GetValue())
                check("source details are native read-only text", not details.IsEditable())
                # Reach the exact excerpt using native cursor keys. Reading
                # from that caret avoids spending the fixed speech checkpoint
                # on preceding metadata; the native provider remains unchanged.
                yield from read_source(details, QUOTE, "excerpt", [QUOTE], "exact quotation in native details")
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
                yield from read_source(reader, RAW_SOURCE, "context_text", [QUOTE, "Український оригінал"],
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
                copy_status_before = status_control.GetValue()
                press(wx.WXK_SPACE)
                yield from wait(lambda: not frame.working and wx.Window.FindFocus() == results
                                and fresh_copy_status(copy_status_before, status_control.GetValue(),
                                                      args.ui_language, library_name),
                                "verified copy completes and restores selected result", 20)
                report['copy_completion'] = dict(before=copy_status_before,
                    after=status_control.GetValue(), library=library_name, workspace=workspace)
                if not wx.TheClipboard.Open():
                    raise RuntimeError("Native clipboard could not be opened for verification.")
                try:
                    clipboard = wx.TextDataObject()
                    loaded = wx.TheClipboard.GetData(clipboard)
                    actual_quote = clipboard.GetText()
                    report['clipboard'] = dict(expected_text=QUOTE, actual_text=actual_quote,
                                               data_loaded=bool(loaded))
                    # The UI's Short quotations mode selects the complete
                    # authored sentence. The saved-note fixture's default
                    # search hit is only the matched word "Railway".
                    check("native copy publishes the exact source quotation",
                          loaded and actual_quote == QUOTE)
                finally:
                    wx.TheClipboard.Close()
                yield from speech("copy", ["NVDA source title"], "result after copying source")
                # Retain actual owner/child state before the final native Escape.
                report["modal_owner_state"] = {
                    "owner_enabled": frame.IsEnabled(),
                    "book_intrinsic": frame.book.IsThisEnabled(),
                    "book_effective": frame.book.IsEnabled(),
                    "note_intrinsic": frame.evidence.note.IsThisEnabled(),
                    "note_effective": frame.evidence.note.IsEnabled(),
                }
                print("MODAL_OWNER_STATE: " + json.dumps(report["modal_owner_state"]), flush=True)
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
                if args.restored_library:
                    check("restored archive remains byte-identical after native research",
                          archive_inventory() == before_archive and not deleted.exists())
                    check("all 520 restored original bytes remain exact after native research",
                          {asset: sha256(library.assets.resolve(asset).read_bytes()).hexdigest()
                           for asset in originals} == originals)
                    report["restored_library"]["native_postcheck"] = "PASS"
                if args.save_crash_reopen:
                    # Use real foreground keyboard events, not synthetic wx menu events.
                    # The prior source-only Save All tests exercise cross-draft/failure
                    # boundaries. This route composes durable notes with process death.
                    press(ord("S"), wx.MOD_CONTROL)
                    yield from wait(lambda: not frame.working and not frame.evidence._dirty()
                                    and library.evidence(workspace, topic)[0].note == DRAFT,
                                    "Ctrl+S committed the original dirty note", 20)
                    final_note = "Native Save All restored note."
                    press(ord("A"), wx.MOD_CONTROL)
                    type_query(final_note)
                    yield from wait(lambda: frame.evidence.note.GetValue() == final_note
                                    and frame.evidence._dirty(), "typed second dirty revision")
                    press(ord("S"), wx.MOD_CONTROL | wx.MOD_SHIFT)
                    yield from wait(lambda: not frame.working and not frame._save_coordinator.busy
                                    and not frame.evidence._dirty()
                                    and library.evidence(workspace, topic)[0].note == final_note,
                                    "Ctrl+Shift+S committed the second dirty note", 20)
                    saved_evidence = library.evidence(workspace, topic)
                    check("both keyboard saves preserved the retained source",
                          library.assets.resolve(imported["asset"]).read_bytes() == before_source)
                    # Complete the original native capture before bulk disk I/O.
                    # Each speech phase independently meets the same hard
                    # duration, byte, endpoint, cleanup and PCM gates.
                    support.record_capture_boundary(report, "end")
                    capture.__exit__(None, None, None)
                    report["loopback_render_audio"] = capture.evidence()
                    support.require(capture_started and capture.error is None
                                    and capture.packet_count >= 10 and capture.nonzero_packets >= 10
                                    and capture.path.is_file(), "Original native capture failed.")
                    capture = None
                    capture_started = False
                    second_archive = root / "post-native-save-backup"
                    def second_inventory():
                        return {str(p.relative_to(second_archive)): sha256(p.read_bytes()).hexdigest()
                                for p in second_archive.rglob("*") if p.is_file()}
                    def prepare_second_archive():
                        digest = library.backup(second_archive)
                        verify_backup(second_archive, digest)
                        return digest, second_inventory()
                    archive_future = frame.executor.submit(prepare_second_archive)
                    yield from wait(archive_future.done, "bounded second backup and verification", 120)
                    second_digest, saved_archive = archive_future.result()
                    interrupted = root / "interrupted-native-recovery"
                    # Same real no-replace database publication boundary as
                    # the accepted D15-B process-death test. Separate process;
                    # exit 73 cannot be produced by normal restore completion.
                    crash_script = """
import os, sys
from pathlib import Path
checkout = Path(sys.argv[1]).resolve(strict=True)
sys.path[:0] = [str(checkout / "src"), str(checkout)]
import bootstrap
from carr_library import library_backup
if (Path(bootstrap.__file__).resolve().parent != checkout / "bootstrap"
        or Path(library_backup.__file__).resolve() != checkout / "src/carr_library/library_backup.py"):
    raise RuntimeError("Restore worker did not import the admitted checkout.")
destination = Path(sys.argv[3]).resolve()
original = library_backup.file_jobs.publish_noreplace
def publish(source, target, **kwargs):
    result = original(source, target, **kwargs)
    if Path(target).resolve() == destination / library_backup.DATABASE:
        os._exit(73)
    return result
library_backup.file_jobs.publish_noreplace = publish
library_backup.restore_backup(sys.argv[2], destination, sys.argv[4])
os._exit(74)
"""
                    # Keep the native event loop responsive while the separate
                    # process completes or hits its existing hard deadline.
                    child_future = frame.executor.submit(
                        subprocess.run,
                        [sys.executable, "-I", "-B", "-c", crash_script,
                         str(checkout), str(second_archive), str(interrupted), second_digest],
                        timeout=120, check=False, capture_output=True,
                        encoding="utf-8", errors="replace")
                    yield from wait(child_future.done, "bounded restore worker exit", 125)
                    child = child_future.result()
                    from carr_library import library_backup as recovery
                    report["restore_worker"] = {
                        "exit_code": child.returncode,
                        "incomplete_marker": (interrupted / recovery.INCOMPLETE).is_file(),
                        "database_published": (interrupted / recovery.DATABASE).is_file(),
                        "stdout_tail": child.stdout[-2000:], "stderr_tail": child.stderr[-4000:],
                    }
                    print("RESTORE_WORKER: " + json.dumps(report["restore_worker"]), flush=True)
                    check("restore worker exited abruptly after actual database publication",
                          child.returncode == 73 and report["restore_worker"]["incomplete_marker"]
                          and report["restore_worker"]["database_published"])
                    try:
                        LibraryApp(interrupted)
                    except ValueError as exc:
                        check("incomplete restored root refuses ordinary open",
                              "restore is incomplete" in str(exc))
                    else:
                        raise AssertionError("Incomplete restored root opened.")
                    verify_future = frame.executor.submit(verify_backup, second_archive, second_digest)
                    yield from wait(verify_future.done, "bounded retained archive verification", 120)
                    verify_future.result()
                    # Explicitly retire the source window and detach its data
                    # before creating a second ordinary desktop on recovered data.
                    frame.cancel_event.set()
                    frame.executor.shutdown(wait=True, cancel_futures=True)
                    old_frame = frame
                    report["recovery_frame_lifetime"] = yield from retire_source_desktop(wx, gui, old_frame)
                    check("source desktop close stopped progress callbacks before native destruction",
                          report["recovery_frame_lifetime"]["source_destroyed"])
                    frame = None
                    old_root = library.root
                    old_root.rename(root / "detached-post-save-library")
                    target = root / "recovered-after-native-save"
                    from concurrent.futures import ThreadPoolExecutor
                    def recover_and_verify():
                        restored = LibraryApp(restore_backup(second_archive, target, second_digest))
                        exact = (not old_root.exists() and restored.evidence(workspace, topic) == saved_evidence
                                 and {asset: sha256(restored.assets.resolve(asset).read_bytes()).hexdigest()
                                      for asset in originals} == originals
                                 and second_inventory() == saved_archive)
                        return restored, exact
                    with ThreadPoolExecutor(max_workers=1) as restore_executor:
                        restored_future = restore_executor.submit(recover_and_verify)
                        yield from wait(restored_future.done, "bounded clean restore and byte verification", 120)
                        library, exact_restore = restored_future.result()
                    check("post-save recovery retained exact note and all original bytes", exact_restore)
                    capture = support.create_render_capture(receipt, output / "synthetic-recovered-note-output.wav")
                    capture.__enter__()
                    capture_started = True
                    report["recovered_note_capture_window"] = {}
                    support.record_capture_boundary(report["recovered_note_capture_window"], "start")
                    frame = DesktopFrame(library, ui_language=args.ui_language)
                    frame._open_workspace(workspace, topic)
                    frame.SetSize((1180, 980))
                    gui.SetTopWindow(frame)
                    frame.Show()
                    frame.Raise()
                    yield from wait(lambda: not frame.working and frame.evidence is not None
                                    and frame.evidence.displayed is not None
                                    and frame.evidence.displayed.evidence_id == evidence_id,
                                    "recovered desktop loaded the exact saved evidence", 20)
                    check("reopened native editor contains the durable second note",
                          frame.evidence.note.GetValue() == final_note and not frame.evidence._dirty())
                    mark("recovered_note")
                    frame.evidence.note.SetFocus()
                    yield from wait(lambda: wx.Window.FindFocus() == frame.evidence.note,
                                    "recovered note focus")
                    yield from speech("recovered_note", [final_note], "recovered saved note")
                    check("reopened desktop did not alter the backup or revive the detached root",
                          second_inventory() == saved_archive and not old_root.exists())
                    report["save_crash_reopen"] = {
                        "status": "PASS", "worker_exit": child.returncode,
                        "ctrl_s": "PASS", "save_all": "PASS",
                        "source_root_detached": True, "exact_saved_evidence": True,
                        "originals": len(originals), "archive_unchanged": True,
                        "manifest_sha256": second_digest,
                        "scope_open": "programmatic initial workspace anchor, then actual NVDA focus",
                        "crash_boundary": "restore worker database publication",
                        "permission_ui": "NOT_RUN",
                    }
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

            timers.append(wx.CallLater(300, step))
            timers.append(wx.CallLater(360000 if args.save_crash_reopen else 180000, fail,
                                       "NVDA keyboard acceptance exceeded its bounded scenario."))
            try:
                gui.MainLoop()
            finally:
                try:
                    driver.close()
                except BaseException:
                    failures.append("Native scenario cleanup also failed: " + traceback.format_exc())
                for timer in timers:
                    try:
                        timer.Stop()
                    except BaseException:
                        failures.append("Scenario timer cleanup also failed: " + traceback.format_exc())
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
                    mode, required_modules=("bootstrap", "carr_library.application",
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
                    support.record_capture_boundary(report.get('recovered_note_capture_window', report), 'end')
                    capture.__exit__(None, None, None)
            except BaseException:
                report["failures"].append(traceback.format_exc())
            try:
                audio_key = ("recovered_note_render_audio" if "recovered_note_capture_window" in report
                             else "loopback_render_audio")
                report[audio_key] = capture.evidence()
                support.require(capture_started and capture.error is None
                                and capture.packet_count >= 10 and capture.nonzero_packets >= 10
                                and capture.path.is_file(),
                                "The actual research/NVDA flow did not produce non-silent loopback PCM.")
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if sampler is not None:
            try:
                sampler.collect()
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if process is not None:
            try:
                report.setdefault("audio_session_diagnostics", {})["before_shutdown"] = (
                    owned_source_support().observe_owned_audio(
                        endpoint['endpoint_id'] if endpoint else None, process))
            except BaseException:
                report["failures"].append(traceback.format_exc())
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
                support.validate_voice(captured[-1], args.ui_language)
                report.update(transcript_sha256=sha256(events_path.read_bytes()).hexdigest(),
                              transcript_records=len(captured))
                support.application_identity(mode, require_uninstalled=mode == "source")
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
    import faulthandler
    faulthandler.enable()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
