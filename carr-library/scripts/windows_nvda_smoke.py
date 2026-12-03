"""Actual NVDA speech/focus and native-keyboard acceptance of synthetic reading.

Runs the unmodified portable NVDA binary with one read-only observer plugin.
The application is the actual DesktopFrame, with a temporary synthetic library.
After initial focus every application action uses native keyboard injection;
application handlers, NVDA objects and speech functions are never substituted.
Automated software input/output does not claim human listening, physical input,
Braille, neural-model quality, or complete installed-platform acceptance.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import time
import traceback

CHECKOUT = Path(__file__).resolve().parents[1]
MAX_TRANSCRIPT_BYTES = 8 * 1024 * 1024
MAX_FAILURE_ROWS = 128
MAX_FAILURE_ROW_BYTES = 256 * 1024
NVDA_VERSION = "2026.3.1"
NVDA_INSTALLER_SHA256 = "6f80a5b0ca720a7d0d314b5be212f37388bbe81a1107ac3298c1821a1cd3f052"
NVDA_UPSTREAM_COMMIT = "08788e99cd9db570966063b549d2cd1f7496493a"


def spoken_nonce():
    """Keep all 192 random bits without NVDA word-to-digit boundaries."""
    return secrets.token_hex(24).translate(str.maketrans(
        "0123456789abcdef", "abcdefghijklmnop"))


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def records(path, nonce, *, complete=False):
    if not path.exists():
        return []
    if path.stat().st_size > MAX_TRANSCRIPT_BYTES:
        raise ValueError("NVDA observations exceed their bound.")
    raw = path.read_bytes()
    if len(raw) > MAX_TRANSCRIPT_BYTES:
        raise ValueError("NVDA observations exceed their bound.")
    if complete and raw and not raw.endswith(b"\n"):
        raise ValueError("NVDA observations end with an incomplete record.")
    # The observer can be between write and close. A partial record is not evidence.
    rows = [json.loads(line) for line in raw.split(b"\n")[:-1] if line]
    if len(rows) > 10000 or any(type(row) is not dict for row in rows):
        raise ValueError("Invalid or unbounded NVDA observation records.")
    if any(row.get("nonce") != nonce for row in rows):
        raise ValueError("An observation belongs to another NVDA session.")
    if any(type(row.get("sequence")) is not int or row["sequence"] != index
           for index, row in enumerate(rows, start=1)):
        raise ValueError("NVDA observations have missing or repeated sequence numbers.")
    return rows


def fresh_speech(rows, after, process_id):
    return [row for row in rows if row.get("kind") == "speech_queued"
            and row.get("sequence", 0) > after and type(row.get("text")) is str
            and row.get("focus", {}).get("process_id") == process_id]


def native_text_matches(actual, expected):
    # Windows TextInfo and wx can expose different native line-end sequences.
    return type(actual) is str and actual.replace("\r\n", "\n") == expected.replace("\r\n", "\n")


def observed_native_text(rows, after, process_id, name, expected):
    return any(row.get("sequence", 0) > after
               and row.get("focus", {}).get("process_id") == process_id
               and row.get("focus", {}).get("name") == name
               and native_text_matches(row.get("focus", {}).get("text_info"), expected)
               for row in rows if row.get("kind") in ("focus", "speech_queued"))


def failure_diagnostics(step, *, after, process_id, read_rows, read_focus):
    """Observe a failed step; none of these values can qualify acceptance.

    Capture before UI teardown. Keep the original transcript authoritative:
    this bounded diagnostic prefix never replaces its nonce/sequence checks.
    """
    result = dict(
        diagnostic_only=True, snapshot_phase="after_exception",
        step=step["label"], after_sequence=after, process_id=process_id,
        predicate_matched=None, native_text_matched=None, speech_matched=None,
        focus_name=None, expected_speech=list(step["expected"]),
        native_text_expectation=None, raw_rows=[], raw_rows_total=None,
        raw_rows_omitted=None, raw_rows_json_bytes=2, diagnostic_errors=[],
    )

    def capture(field, read):
        try:
            return read()
        except Exception as error:
            result["diagnostic_errors"].append(dict(
                field=field, error_type=type(error).__name__, message=str(error)[:2048]))
            return None

    result["focus_name"] = capture("focus_name", read_focus)
    result["predicate_matched"] = capture("predicate_matched", lambda: bool(step["predicate"]()))
    rows = capture("raw_rows", read_rows)
    native_expected = step["native_text"]
    if native_expected is None:
        result["native_text_matched"] = True
    else:
        name, value = native_expected
        result["native_text_expectation"] = dict(name=name, text=None)

        def read_native():
            expected = value() if callable(value) else value
            result["native_text_expectation"]["text"] = expected
            if rows is None:
                return None
            return observed_native_text(rows, after, process_id, name, expected)

        result["native_text_matched"] = capture("native_text_matched", read_native)

    if rows is not None:
        def read_speech():
            spoken = "\n".join(row["text"] for row in
                               fresh_speech(rows, after, process_id)).casefold()
            return all(part.casefold() in spoken for part in step["expected"])

        result["speech_matched"] = capture("speech_matched", read_speech)

        def copy_rows():
            fresh = [row for row in rows if row.get("sequence", 0) > after]
            result["raw_rows_total"] = len(fresh)
            for row in fresh:
                size = len(json.dumps(row, ensure_ascii=False,
                                      separators=(",", ":")).encode("utf-8"))
                size += bool(result["raw_rows"])
                if (len(result["raw_rows"]) >= MAX_FAILURE_ROWS
                        or result["raw_rows_json_bytes"] + size > MAX_FAILURE_ROW_BYTES):
                    break
                result["raw_rows"].append(row)
                result["raw_rows_json_bytes"] += size
            result["raw_rows_omitted"] = len(fresh) - len(result["raw_rows"])

        capture("raw_rows_copy", copy_rows)
    return result


def validate_startup(row, *, pid, target_pid, profile, observer):
    expected = dict(kind="startup_complete", nvda_version=NVDA_VERSION,
                    nvda_pid=pid, target_pid=target_pid)
    if any(row.get(key) != value for key, value in expected.items()):
        raise ValueError("Unexpected actual NVDA startup identity: " + repr(row))
    if (Path(row.get("config_path", "")).resolve() != profile.resolve()
            or Path(row.get("observer_path", "")).resolve() != observer.resolve()):
        raise ValueError("NVDA used another profile or observer: " + repr(row))
    if row.get("synthesizer") not in ("espeak", "oneCore", "silence"):
        raise ValueError("Unexpected synthesizer in the unmodified official NVDA runtime: " + repr(row))
    # A hosted VM can lack an audio endpoint. Official NVDA may then select
    # silence. Real pre_speechQueued text/focus remains measurable; synthesis
    # and physical audio are reported separately and never inferred from it.


def no_existing_nvda(executable):
    # Normal NVDA launch replaces an existing instance. Never do so, even in CI.
    command = ("@(Get-CimInstance Win32_Process -Filter \"Name = 'nvda.exe' OR "
               "Name = 'nvda_noUIAccess.exe' OR Name = 'nvda_slave.exe'\").Count")
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                            capture_output=True, text=True, timeout=15, check=True)
    if result.stdout.strip() != "0":
        raise RuntimeError("An NVDA process already exists; no instance will be replaced.")
    running = subprocess.run([str(executable), "--check-running"], timeout=15,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
    if running.returncode != 1:
        raise RuntimeError("An existing or unidentifiable NVDA instance owns this desktop.")


def module_identities(mode):
    source = (CHECKOUT / "src/carr_library").resolve()
    expected = source if mode == "source" else (
        Path(sysconfig.get_paths()["purelib"]) / "carr_library").resolve()
    imported = {}
    for name, module in tuple(sys.modules.items()):
        if name != "carr_library" and not name.startswith("carr_library."):
            continue
        relative = Path(*name.split(".")[1:])
        filename = getattr(module, "__file__", None)
        if filename is None:
            if [Path(path).resolve() for path in module.__path__] != [expected / relative]:
                raise ValueError("Namespace product package escaped the selected runtime: " + name)
            continue
        relative = relative / "__init__.py" if hasattr(module, "__path__") else relative.with_suffix(".py")
        origin = Path(filename).resolve(strict=True)
        if origin != expected / relative or sha256(origin) != sha256(source / relative):
            raise ValueError("Executed product bytes differ from the selected exact source: " + name)
        imported[name] = dict(path=str(origin), sha256=sha256(origin))
    required = ("carr_library.application", "carr_library.ui.desktop_app",
                "carr_library.ui.reading_desk", "carr_library.ui.reading_shortcuts",
                "carr_library.reader.reading_desk", "carr_library.reader.reading_state")
    if any(name not in imported for name in required):
        raise ValueError("A required production reader module did not execute.")
    return imported


def run(args):
    if (sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") != "true"
            or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
            or os.environ.get("RUNNER_OS") != "Windows"):
        raise RuntimeError("Actual NVDA acceptance requires a disposable GitHub-hosted Windows runner.")
    if not sys.flags.isolated or not sys.dont_write_bytecode:
        raise RuntimeError("Run actual NVDA acceptance with Python -I -B.")
    if args.mode == "source":
        sys.path.insert(0, str(CHECKOUT / "src"))
    import wx
    from carr_library.application import LibraryApp
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.reader.reading_state import ReadingState

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    observer = Path(__file__).with_name("nvda_observer.py").resolve(strict=True)
    executable = args.nvda_exe.resolve(strict=True)
    installer = args.nvda_installer.resolve(strict=True)
    if sha256(installer) != NVDA_INSTALLER_SHA256:
        raise ValueError("NVDA installer differs from the official reviewed release.")
    commit = subprocess.check_output(["git", "--no-replace-objects", "rev-parse", "HEAD"],
                                     cwd=CHECKOUT, text=True, timeout=10).strip()
    if args.expected_commit and commit != args.expected_commit:
        raise ValueError("The tested source is not the requested commit.")
    observation_path = output / "nvda-observations.jsonl"
    nonce = spoken_nonce()
    report = dict(schema="resonance-actual-nvda/1", status="FAIL", commit=commit,
                  ui_language=args.ui_language, mode=args.mode, python=sys.version, platform=platform.platform(),
                  product_version=importlib.metadata.version("universal-research-library"),
                  nvda_version=NVDA_VERSION, nvda_source=NVDA_UPSTREAM_COMMIT,
                  installer_sha256=sha256(installer), executable_sha256=sha256(executable),
                  observer_sha256=sha256(observer), keyboard_input="native wx.UIActionSimulator",
                  observation="NVDA pre_speechQueued and gainFocus events",
                  manual_nvda="NOT_RUN", physical_keyboard="NOT_RUN", physical_audio="NOT_RUN",
                  braille="NOT_RUN", nvda_synthesized_audio="NOT_RUN",
                  application_installation="PENDING" if args.mode == "installed" else "NOT_RUN",
                  installation_kind="wheel" if args.mode == "installed" else "source",
                  complete_windows_bundle_acceptance="NOT_RUN", checks=[])
    errors = []
    frame = None
    process = None
    temporary = tempfile.TemporaryDirectory(prefix="resonance-nvda-", dir=os.environ["RUNNER_TEMP"])
    private = Path(temporary.name)
    profile = private / "nvda-profile"
    plugin_dir = profile / "scratchpad" / "globalPlugins"
    plugin_dir.mkdir(parents=True)
    shutil.copyfile(observer, plugin_dir / "resonanceObserver.py")
    (profile / "nvda.ini").write_text(
        "[general]\nlanguage = en\nshowWelcomeDialogAtStartup = False\n"
        "askToExit = False\nsaveConfigurationOnExit = False\n"
        "[update]\naskedAllowUsageStats = True\nautoCheck = False\n"
        "startupNotification = False\nallowUsageStats = False\n"
        "[speech]\nsynth = espeak\n"
        "[development]\nenableScratchpadDir = True\n"
        "[virtualBuffers]\nautoSayAllOnPageLoad = False\n", encoding="utf-8")
    env = dict(os.environ, RESONANCE_NVDA_TARGET_PID=str(os.getpid()),
               RESONANCE_NVDA_OBSERVATIONS=str(observation_path), RESONANCE_NVDA_NONCE=nonce)
    app = wx.App(False)
    timers = []
    current = None
    scenarios = None
    deadline = None
    recorder_start = 0
    app_finished = False
    native = ctypes.WinDLL('user32', use_last_error=True)
    native.GetForegroundWindow.restype = wintypes.HWND
    native.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    native.GetWindowThreadProcessId.restype = wintypes.DWORD
    native.SetForegroundWindow.argtypes = (wintypes.HWND,)
    native.SetForegroundWindow.restype = wintypes.BOOL
    native.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
    native.FindWindowW.restype = wintypes.HWND
    native.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    native.PostMessageW.restype = wintypes.BOOL
    input_checks = []
    # platformdirs 4.10 queries the native shell by default; its explicit
    # overrides isolate product preferences as well as environment-based caches.
    old_locations = {key: os.environ.get(key) for key in (
        "APPDATA", "LOCALAPPDATA", "WIN_PD_OVERRIDE_APPDATA", "WIN_PD_OVERRIDE_LOCAL_APPDATA")}
    for key in old_locations:
        location = private / key.lower()
        location.mkdir()
        os.environ[key] = env[key] = str(location)

    def own_foreground():
        handle = native.GetForegroundWindow()
        pid = wintypes.DWORD()
        if not handle or not native.GetWindowThreadProcessId(handle, ctypes.byref(pid)):
            raise RuntimeError('Cannot identify the foreground window before keyboard input.')
        if pid.value != os.getpid():
            raise RuntimeError('Refusing to send acceptance keys to another process: ' + str(pid.value))
        input_checks.append(dict(window=int(handle), process_id=pid.value))

    def all_rows():
        return records(observation_path, nonce)

    def speech_since(index, expected):
        spoken = "\n".join(row["text"] for row in
                            fresh_speech(all_rows(), index, os.getpid())).casefold()
        return all(part.casefold() in spoken for part in expected)

    def focus_name():
        focus = wx.Window.FindFocus()
        return focus.GetName() if focus is not None else ""

    def modal(title):
        return next((window for window in wx.GetTopLevelWindows()
                     if isinstance(window, wx.Dialog) and window.IsModal()
                     and title in window.GetTitle()), None)

    def keys(*parts):
        own_foreground()
        codes = {"CTRL": wx.WXK_CONTROL, "SHIFT": wx.WXK_SHIFT,
                 "ALT": wx.WXK_ALT, "TAB": wx.WXK_TAB, "ENTER": wx.WXK_RETURN,
                 "ESC": wx.WXK_ESCAPE, "F1": wx.WXK_F1, "HOME": wx.WXK_HOME,
                 "PAGEUP": wx.WXK_PAGEUP, "PAGEDOWN": wx.WXK_PAGEDOWN}
        values = [codes[part] if part in codes else ord(part) for part in parts]
        pressed = []
        try:
            for value in values:
                if not simulator.KeyDown(value):
                    raise RuntimeError("Native key-down injection failed.")
                pressed.append(value)
        finally:
            for value in reversed(pressed):
                if not simulator.KeyUp(value):
                    raise RuntimeError("Native key-up injection failed.")

    def write_text(value):
        own_foreground()
        if not value.isascii() or not simulator.Text(value):
            raise RuntimeError("Native synthetic text input failed.")

    def wait(label, predicate, expected=(), timeout=20, native_text=None):
        return dict(label=label, predicate=predicate, expected=expected, native_text=native_text,
                    timeout=timeout, start=len(all_rows()))

    def do(label, action, predicate, expected=(), timeout=20, native_text=None):
        item = wait(label, predicate, expected, timeout, native_text)
        action()
        return item

    def scenario():
        nonlocal recorder_start
        reader_labels = {
            'Read book': 'Читання книжки',
            'Full source page or text segment': 'Повна сторінка або фрагмент тексту джерела',
            'Go to reading position': 'Перехід до місця читання',
            'Reading operation status': 'Стан операції читання',
            'Add page bookmark': 'Додавання закладки сторінки',
            'Page bookmark saved': 'Закладку сторінки збережено',
            'Page bookmarks': 'Закладки сторінок',
            'Reader keyboard guide': 'Посібник з клавіатури читача',
            'Current source location and verification status': 'Поточне місце в джерелі та стан перевірки',
        }
        def rd(value):
            return reader_labels[value] if args.ui_language == "uk" else value

        query = frame.book.GetPage(0).query
        # Capture the observation boundary before the single initial focus.
        # A fast external NVDA process may handle SetFocus before it returns.
        yield do("NVDA observes the initial search field", query.SetFocus,
                 lambda: focus_name() == query.GetName(), (query.GetName(),))
        yield do("Tab reaches advanced-query button", lambda: keys("TAB"),
                 lambda: focus_name() == frame.book.GetPage(0).advanced_builder.GetName(),
                 (frame.book.GetPage(0).advanced_builder.GetName(), "button"))
        yield do("Shift+Tab returns to the search edit", lambda: keys("SHIFT", "TAB"),
                 lambda: focus_name() == query.GetName(), (query.GetName(), "edit"))
        help_title = "Посібник з керування клавіатурою" if args.ui_language == "uk" else "Keyboard guide"
        yield do("F1 opens the main keyboard guide", lambda: keys("F1"),
                 lambda: modal(help_title) is not None, (help_title,))
        yield do("Escape closes the main guide", lambda: keys("ESC"),
                 lambda: modal(help_title) is None)
        # The real catalogue selects its first book on refresh. Ctrl+R opens
        # that selected book directly; do not manufacture an unselected state.
        yield do("Ctrl+R opens the selected source reader", lambda: keys("CTRL", "R"),
                 lambda: modal(rd("Read book")) is not None and focus_name() == rd("Full source page or text segment"),
                 (rd("Full source page or text segment"), "Resonance fixture text", nonce),
                 native_text=(rd("Full source page or text segment"), first_source))
        yield do("Ctrl+PageDown reads the next exact source", lambda: keys("CTRL", "PAGEDOWN"),
                 lambda: focus_name() == rd("Full source page or text segment")
                         and wx.Window.FindFocus().GetValue() == second_source,
                 (rd("Full source page or text segment"), "Second exact source", nonce),
                 native_text=(rd("Full source page or text segment"), second_source))
        yield do("Where am I exposes the current source location", lambda: keys("CTRL", "SHIFT", "L"),
                 lambda: focus_name() == rd("Current source location and verification status"),
                 (rd("Current source location and verification status"),),
                 native_text=(rd("Current source location and verification status"),
                              lambda: wx.Window.FindFocus().GetValue()))
        yield do("Ctrl+PageUp returns to the first exact source", lambda: keys("CTRL", "PAGEUP"),
                 lambda: focus_name() == rd("Full source page or text segment")
                         and wx.Window.FindFocus().GetValue() == first_source,
                 (rd("Full source page or text segment"), "Resonance fixture text", nonce),
                 native_text=(rd("Full source page or text segment"), first_source))
        yield do("Ctrl+G opens reading position", lambda: keys("CTRL", "G"),
                 lambda: modal(rd("Go to reading position")) is not None, (rd("Go to reading position"),))
        yield do("Invalid reading position remains accessible",
                 lambda: (keys("CTRL", "A"), write_text("0"), keys("ENTER")),
                 lambda: focus_name() == rd("Reading operation status"), (rd("Reading operation status"),))
        yield do("Ctrl+G can recover after validation", lambda: keys("CTRL", "G"),
                 lambda: modal(rd("Go to reading position")) is not None, (rd("Go to reading position"),))
        yield do("A valid position returns to original text",
                 lambda: (keys("CTRL", "A"), write_text("1"), keys("ENTER")),
                 lambda: focus_name() == rd("Full source page or text segment"),
                 (rd("Full source page or text segment"), "Resonance fixture text", nonce),
                 native_text=(rd("Full source page or text segment"), first_source))
        yield do("Ctrl+B opens named bookmark", lambda: keys("CTRL", "B"),
                 lambda: modal(rd("Add page bookmark")) is not None, (rd("Add page bookmark"),))
        yield do("Bookmark saves through real keyboard input",
                 lambda: (keys("CTRL", "A"), write_text("NVDA keyboard bookmark"), keys("ENTER")),
                 lambda: focus_name() == rd("Reading operation status"), (rd("Page bookmark saved"),))
        yield do("Ctrl+Shift+B reads the saved bookmark", lambda: keys("CTRL", "SHIFT", "B"),
                 lambda: modal(rd("Page bookmarks")) is not None, (rd("Page bookmarks"), "NVDA keyboard bookmark"))
        yield do("Escape from bookmarks restores source focus", lambda: keys("ESC"),
                 lambda: modal(rd("Page bookmarks")) is None and focus_name() == rd("Full source page or text segment"),
                 (rd("Full source page or text segment"),))
        yield do("F1 opens contextual reader keyboard guide", lambda: keys("F1"),
                 lambda: modal(rd("Reader keyboard guide")) is not None, (rd("Reader keyboard guide"),))
        yield do("Escape from reader guide restores source focus", lambda: keys("ESC"),
                 lambda: modal(rd("Reader keyboard guide")) is None and focus_name() == rd("Full source page or text segment"),
                 (rd("Full source page or text segment"),))
        yield do("Escape closes reader and returns to main desktop", lambda: keys("ESC"),
                 lambda: modal(rd("Read book")) is None and frame.IsEnabled())

    def unwind():
        # Only the probe's own wx windows exist in this isolated process.
        for window in reversed(wx.GetTopLevelWindows()):
            try:
                if window and isinstance(window, wx.Dialog) and window.IsModal():
                    window.EndModal(wx.ID_CANCEL)
                    timers.append(wx.CallLater(50, unwind))
                    return
            except RuntimeError:
                continue  # A modal wrapper can outlive its native window.
        try:
            if frame:
                frame.cancel_event.set()
                frame.Close()
        except RuntimeError:
            pass
        app.ExitMainLoop()

    def tick():
        nonlocal current, scenarios, deadline, recorder_start, app_finished
        try:
            rows = all_rows()
            if process.poll() is not None:
                raise RuntimeError("NVDA exited before acceptance finished.")
            if scenarios is None:
                ready = [row for row in rows if row.get("kind") == "startup_complete"]
                if not ready:
                    if time.monotonic() > started + 45:
                        raise TimeoutError("Actual NVDA startup was not observed.")
                    timers.append(wx.CallLater(100, tick))
                    return
                # Preserve actual identity even when a readiness check fails.
                report["nvda_startup"] = ready[-1]
                report["nvda_synthesis_driver"] = ready[-1].get("synthesizer")
                report["nvda_espeak_driver"] = (
                    "ACTIVE" if ready[-1].get("synthesizer") == "espeak" else "UNAVAILABLE")
                validate_startup(ready[-1], pid=process.pid, target_pid=os.getpid(),
                                 profile=profile, observer=plugin_dir / "resonanceObserver.py")
                frame.Show()
                frame.Raise()
                native.SetForegroundWindow(frame.GetHandle())
                scenarios = scenario()
            if current is None:
                current = next(scenarios)
                deadline = time.monotonic() + current["timeout"]
                recorder_start = current["start"]
            native_expected = current["native_text"]
            native_observed = native_expected is None
            if native_expected is not None and current["predicate"]():
                name, value = native_expected
                native_observed = observed_native_text(all_rows(), recorder_start, os.getpid(),
                                                       name, value() if callable(value) else value)
            if current["predicate"]() and native_observed and speech_since(recorder_start, current["expected"]):
                accepted = all_rows()[recorder_start:]
                report["checks"].append(dict(name=current["label"], result="PASS",
                    focus=focus_name(), first_sequence=recorder_start + 1,
                    last_sequence=len(all_rows()), expected_speech=list(current["expected"]),
                    native_text_verified=native_expected is not None,
                    observed_speech=[row["text"] for row in accepted if row["kind"] == "speech_queued"]))
                current = None
            elif time.monotonic() > deadline:
                raise TimeoutError(f"{current['label']}: focus={focus_name()!r}; required speech={current['expected']!r}")
            timers.append(wx.CallLater(150, tick))
        except StopIteration:
            app_finished = True
            report["status"] = "PASS"
            report["nvda_automated_speech_and_focus"] = "PASS"
            unwind()
        except BaseException:
            errors.append(traceback.format_exc())
            if current is not None:
                try:
                    report["failure_diagnostics"] = failure_diagnostics(
                        current, after=recorder_start, process_id=os.getpid(),
                        read_rows=all_rows, read_focus=focus_name)
                except BaseException:
                    # Diagnostics must never replace the original exception.
                    report["failure_diagnostics"] = dict(
                        diagnostic_only=True, step=current["label"],
                        diagnostic_error=traceback.format_exc())
            unwind()

    try:
        library = LibraryApp(private / "synthetic-library")
        workspace = library.create_workspace("NVDA keyboard acceptance")
        first_source = "Resonance fixture text " + nonce + ". Український оригінал збережено.\n"
        first_source += "This source is synthetic, local and unchanged by bookmarks."
        second_source = "Second exact source " + nonce + ". Slovenská citácia."
        added = library.add_text(workspace, "Resonance fixture", first_source + "\f" + second_source,
                                 authors=("Synthetic acceptance",))
        source_path = library.assets.resolve(added["asset"])
        source_digest = sha256(source_path)
        if added["state"] != "complete":
            raise RuntimeError("Synthetic source import did not complete.")
        frame = DesktopFrame(library, ui_language=args.ui_language)
        simulator = wx.UIActionSimulator()
        no_existing_nvda(executable)
        process = subprocess.Popen([str(executable), "--minimal", "--no-sr-flag",
                                    "--config-path", str(profile), "--log-file", str(output / "nvda.log"),
                                    "--debug-logging"], env=env)
        started = time.monotonic()
        timers.append(wx.CallLater(150, tick))
        app.MainLoop()
        if app_finished:
            if sha256(source_path) != source_digest:
                raise ValueError("Keyboard reading or bookmark changes modified original source bytes.")
            state = ReadingState(library.root)
            resume = state.resume(workspace, added["edition"])
            bookmarks = state.bookmarks(workspace, added["edition"])
            if resume is None or resume.index != 1:
                raise ValueError("The actual reader did not persist its accepted source position.")
            if len(bookmarks) != 1 or bookmarks[0].label != "NVDA keyboard bookmark" or bookmarks[0].location != resume:
                raise ValueError("The actual keyboard workflow did not persist the exact bookmark.")
            report["source_sha256"] = source_digest
            report["source_nonce"] = nonce
            report["source_unchanged"] = True
            report["resume_persisted"] = True
            report["bookmark_persisted"] = True
    except BaseException:
        errors.append(traceback.format_exc())
    finally:
        for timer in timers:
            timer.Stop()
        if process is not None and process.poll() is None:
            try:
                handle = native.FindWindowW("wxWindowClassNR", "NVDA")
                owner = wintypes.DWORD()
                native.GetWindowThreadProcessId(handle, ctypes.byref(owner))
                if not handle or owner.value != process.pid:
                    raise RuntimeError("Refusing to quit an NVDA window not owned by this probe.")
                if not native.PostMessageW(handle, 0x0012, 0, 0):
                    raise RuntimeError("The owned NVDA window could not accept its quit message.")
                process.wait(timeout=15)
                if process.returncode:
                    raise RuntimeError("The owned NVDA did not exit successfully.")
            except (subprocess.SubprocessError, OSError, RuntimeError):
                errors.append("Owned NVDA cleanup: " + traceback.format_exc())
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=15)
        if frame is not None:
            try:
                frame.cancel_event.set()
                frame.executor.shutdown(wait=True, cancel_futures=True)
                if frame and not frame.IsBeingDeleted():
                    frame.Destroy()
            except Exception:
                errors.append('Desktop cleanup: ' + traceback.format_exc())
        try:
            report["module_identities"] = module_identities(args.mode)
            if args.mode == "installed":
                report["application_installation"] = "EXECUTED"
        except Exception:
            errors.append("Executed module verification: " + traceback.format_exc())
        try:
            final_rows = records(observation_path, nonce, complete=True)
            if not final_rows or final_rows[-1].get("kind") != "observer_stopped":
                raise ValueError("The actual NVDA observer did not close its transcript.")
        except Exception:
            errors.append("Final observation verification: " + traceback.format_exc())
        report["errors"] = errors
        report["foreground_input_checks"] = input_checks
        report["observations_sha256"] = sha256(observation_path) if observation_path.exists() else None
        report["status"] = "PASS" if app_finished and not errors else "FAIL"
        if report["status"] != "PASS":
            report["nvda_automated_speech_and_focus"] = "FAIL"
        (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for key, value in old_locations.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        temporary.cleanup()
        app.Destroy()
    print(json.dumps({key: value for key, value in report.items() if key != "module_identities"}, ensure_ascii=False))
    return 0 if report["status"] == "PASS" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nvda-exe", type=Path, required=True)
    parser.add_argument("--nvda-installer", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ui-language", choices=("en", "uk"), default="en")
    parser.add_argument("--expected-commit", required=True)
    parser.add_argument("--mode", choices=("source", "installed"), default="source")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.exit(2, "NOT_RUN: actual Windows, native wx and portable NVDA are required.\n")
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
