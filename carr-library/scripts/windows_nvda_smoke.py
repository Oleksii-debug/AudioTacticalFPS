"""Actual NVDA speech/focus and native-keyboard acceptance of reading and search.

Runs the unmodified portable NVDA binary with one read-only observer plugin.
The application is the actual DesktopFrame, with a temporary synthetic library.
After initial focus every application action uses native keyboard injection;
application handlers, NVDA objects and speech functions are never substituted.
Automated software input/output does not claim human listening, physical input,
Braille, neural-model quality, or complete installed-platform acceptance.
Optional --bundle binds the same scenario to the exact installed candidate.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

NVDA_VERSION = "2026.3.1"
NVDA_INSTALLER_SHA256 = "6f80a5b0ca720a7d0d314b5be212f37388bbe81a1107ac3298c1821a1cd3f052"
NVDA_UPSTREAM_COMMIT = "08788e99cd9db570966063b549d2cd1f7496493a"


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def records(path, nonce):
    if not path.exists():
        return []
    raw = path.read_bytes()
    # A writer can be between write and close. Only complete JSONL records count.
    lines = raw.split(b"\n")[:-1]
    rows = [json.loads(line) for line in lines if line]
    if any(row.get("nonce") != nonce for row in rows):
        raise ValueError("An observation belongs to another NVDA session.")
    if [row["sequence"] for row in rows] != list(range(1, len(rows) + 1)):
        raise ValueError("NVDA observations have missing or repeated sequence numbers.")
    return rows


def run(args):
    if args.bundle is None:
        return run_scenario(args)
    # Isolated Python deliberately cannot import checkout helper modules by
    # name. Load the shared acceptance helper without changing sys.path.
    import runpy
    checkout = Path(__file__).resolve().parents[1]
    helper_path = checkout / "scripts/installed_qualification.py"
    checks = runpy.run_path(str(helper_path))
    package, binding = checks["admit_installed"](args.bundle, args.expected_commit, checkout)
    checks["installed_modules"](package, checkout)
    from carr_library.native_runtime import activate_bundled_runtime
    handle = activate_bundled_runtime()
    if handle is None:
        raise AssertionError("The installed NVDA probe requires its verified native runtime.")
    try:
        # Keep this owned DLL directory handle alive before importing wx and
        # through all native UI work, teardown and final origin verification.
        return run_scenario(args, installed=(checks, package, binding, checkout, helper_path))
    finally:
        handle.close()


def run_scenario(args, *, installed=None):
    import wx
    from carr_library.application import LibraryApp
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.search_labels import search_caption
    if installed is not None:
        checks, package, binding, checkout, helper_path = installed
        checks["installed_modules"](package, checkout)

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    observer = Path(__file__).with_name("nvda_observer.py").resolve(strict=True)
    executable = args.nvda_exe.resolve(strict=True)
    installer = args.nvda_installer.resolve(strict=True)
    if sha256(installer) != NVDA_INSTALLER_SHA256:
        raise ValueError("NVDA installer differs from the official reviewed release.")
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    if args.expected_commit and commit != args.expected_commit:
        raise ValueError("The tested source is not the requested commit.")
    observation_path = output / "nvda-observations.jsonl"
    nonce = secrets.token_hex(24)
    report = dict(schema="resonance-actual-nvda/1", status="FAIL", commit=commit,
                  ui_language=args.ui_language, python=sys.version, platform=platform.platform(),
                  nvda_version=NVDA_VERSION, nvda_source=NVDA_UPSTREAM_COMMIT,
                  installer_sha256=sha256(installer), executable_sha256=sha256(executable),
                  observer_sha256=sha256(observer), keyboard_input="native wx.UIActionSimulator",
                  observation="NVDA pre_speechQueued and gainFocus events",
                  manual_nvda="NOT_RUN", physical_keyboard="NOT_RUN", physical_audio="NOT_RUN",
                  braille="NOT_RUN", application_installation="NOT_RUN", checks=[])
    if installed is not None:
        report["installed_binding"] = binding
        report["installed_qualification_sha256"] = sha256(helper_path)
    errors = []
    frame = None
    process = None
    temporary = tempfile.TemporaryDirectory(prefix="resonance-nvda-")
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
    input_checks = []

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
        spoken = "\n".join(row.get("text", "") for row in all_rows()[index:]
                            if row.get("kind") == "speech_queued").casefold()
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
                 "ESC": wx.WXK_ESCAPE, "F1": wx.WXK_F1, "HOME": wx.WXK_HOME}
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
        if not value.isascii() or not simulator.Text(value.encode('ascii')):
            raise RuntimeError("Native synthetic text input failed.")

    def wait(label, predicate, expected=(), timeout=20):
        return dict(label=label, predicate=predicate, expected=expected,
                    timeout=timeout, start=len(all_rows()))

    def do(label, action, predicate, expected=(), timeout=20):
        item = wait(label, predicate, expected, timeout)
        action()
        return item

    def scenario():
        nonlocal recorder_start
        query = frame.book.GetPage(0).query
        query.SetFocus()  # One initial focus, before all subsequent native input.
        # The startup check separately verifies the application's labelled edit.
        yield wait("NVDA observes the initial search field", lambda: focus_name() == query.GetName(),
                   (query.GetName(),))
        yield do("Tab reaches advanced-query button", lambda: keys("TAB"),
                 lambda: focus_name() == frame.book.GetPage(0).advanced_builder.GetName(),
                 (frame.book.GetPage(0).advanced_builder.GetName(), "button"))
        yield do("Shift+Tab returns to the search edit", lambda: keys("SHIFT", "TAB"),
                 lambda: focus_name() == query.GetName(), (query.GetName(), "edit"))
        # Fixed acceptance captions are independent of the application's translator.
        # A translated product field must actually be named and spoken in that language.
        reader_captions = {
            "Read a book": "Вибір книжки для читання",
            "Read book — Resonance fixture": "Читання книжки — Resonance fixture",
            "Full source page or text segment": "Повна сторінка або фрагмент тексту джерела",
            "Go to reading position": "Перехід до місця читання",
            "Reading operation status": "Стан операції читання",
            "Add page bookmark": "Додавання закладки сторінки",
            "Page bookmarks": "Закладки сторінок",
            "Reader keyboard guide": "Посібник з клавіатури читача",
            "Page bookmark saved.": "Закладку сторінки збережено.",
        }

        def reader_caption(message):
            return reader_captions[message] if args.ui_language == "uk" else message

        help_title = "Посібник з керування клавіатурою" if args.ui_language == "uk" else "Keyboard guide"
        yield do("F1 opens the main keyboard guide", lambda: keys("F1"),
                 lambda: modal(help_title) is not None, (help_title,))
        yield do("Escape closes the main guide", lambda: keys("ESC"),
                 lambda: modal(help_title) is None)
        if frame.book.GetPage(1)._selection()[2] is not None:
            raise AssertionError("The chooser fixture unexpectedly selected a catalog edition.")
        yield do("Ctrl+R opens the real book chooser", lambda: keys("CTRL", "R"),
                 lambda: modal(reader_caption("Read a book")) is not None, (reader_caption("Read a book"), "Resonance fixture"))
        if modal(reader_caption("Read a book")).GetSelection() != 0:
            raise AssertionError("The real chooser did not select the first fixture edition.")
        yield do("Enter opens the selected source reader", lambda: keys("ENTER"),
                 lambda: modal(reader_caption("Read book — Resonance fixture")) is not None and focus_name() == reader_caption("Full source page or text segment"),
                 (reader_caption("Full source page or text segment"), "Resonance fixture text"))
        yield do("Ctrl+G opens reading position", lambda: keys("CTRL", "G"),
                 lambda: modal(reader_caption("Go to reading position")) is not None, (reader_caption("Go to reading position"),))
        yield do("Invalid reading position remains accessible",
                 lambda: (keys("CTRL", "A"), write_text("0"), keys("ENTER")),
                 lambda: focus_name() == reader_caption("Reading operation status"), (reader_caption("Reading operation status"),))
        yield do("Ctrl+G can recover after validation", lambda: keys("CTRL", "G"),
                 lambda: modal(reader_caption("Go to reading position")) is not None, (reader_caption("Go to reading position"),))
        yield do("A valid position returns to original text",
                 lambda: (keys("CTRL", "A"), write_text("1"), keys("ENTER")),
                 lambda: focus_name() == reader_caption("Full source page or text segment"),
                 (reader_caption("Full source page or text segment"), "Resonance fixture text"))
        yield do("Ctrl+B opens named bookmark", lambda: keys("CTRL", "B"),
                 lambda: modal(reader_caption("Add page bookmark")) is not None, (reader_caption("Add page bookmark"),))
        yield do("Bookmark saves through real keyboard input",
                 lambda: (keys("CTRL", "A"), write_text("NVDA keyboard bookmark"), keys("ENTER")),
                 lambda: focus_name() == reader_caption("Reading operation status"), (reader_caption("Page bookmark saved."),))
        yield do("Ctrl+Shift+B reads the saved bookmark", lambda: keys("CTRL", "SHIFT", "B"),
                 lambda: modal(reader_caption("Page bookmarks")) is not None, (reader_caption("Page bookmarks"), "NVDA keyboard bookmark"))
        yield do("Escape from bookmarks restores source focus", lambda: keys("ESC"),
                 lambda: modal(reader_caption("Page bookmarks")) is None and focus_name() == reader_caption("Full source page or text segment"),
                 (reader_caption("Full source page or text segment"),))
        yield do("F1 opens contextual reader keyboard guide", lambda: keys("F1"),
                 lambda: modal(reader_caption("Reader keyboard guide")) is not None, (reader_caption("Reader keyboard guide"),))
        yield do("Escape from reader guide restores source focus", lambda: keys("ESC"),
                 lambda: modal(reader_caption("Reader keyboard guide")) is None and focus_name() == reader_caption("Full source page or text segment"),
                 (reader_caption("Full source page or text segment"),))
        yield do("Escape closes reader and returns to main desktop", lambda: keys("ESC"),
                 lambda: modal(reader_caption("Read book — Resonance fixture")) is None and frame.IsEnabled())

        # Reproduce the actual Windows label-association regression through the
        # production Search Center. SetName alone is not the acceptance signal:
        # the owned NVDA must expose and queue the focused field's actual name.
        def caption(text):
            return search_caption(text, args.ui_language)

        center_title = caption("Research Search Center")
        query_name = caption("Search query (Enter starts search)")

        def search_field(label, action, name, extra=()):
            step = wait(label, lambda: (
                modal(center_title) is not None and focus_name() == name
                and any(row.get("kind") == "focus"
                        and row.get("focus", {}).get("name") == name
                        and row.get("focus", {}).get("process_id") == os.getpid()
                        for row in all_rows()[step["start"]:])), (name, *extra))
            action()
            return step

        yield search_field("NVDA names the actual Search Center query",
                           lambda: keys("CTRL", "ALT", "F"), query_name, (center_title,))
        sibling_fields = ("Retrieval method", "Result presentation",
                          "Maximum results per library", "Author contains", "Title contains",
                          "Language code (exact)", "Edition (exact)")
        for field in sibling_fields:
            yield search_field("NVDA names Search Center field: " + field,
                               lambda: keys("TAB"), caption(field))

        def back_to_query():
            for _ in sibling_fields:
                keys("SHIFT", "TAB")

        yield search_field("Shift+Tab restores the spoken Search Center query",
                           back_to_query, query_name)
        result_name = caption("Search results with library and verification status")
        result_step = do("Native Enter searches the selected library and announces its source",
                         lambda: (write_text("Resonance fixture"), keys("ENTER")),
                         lambda: not frame.working and focus_name() == result_name
                         and any(row.get("kind") == "speech_queued"
                                 and row.get("focus", {}).get("process_id") == os.getpid()
                                 and row.get("focus", {}).get("role") in {"LIST", "LISTITEM"}
                                 and "Resonance fixture" in row.get("text", "")
                                 for row in all_rows()[result_step["start"]:]),
                         ("Resonance fixture",))
        yield result_step
        yield do("Escape closes Search Center and restores the desktop", lambda: keys("ESC"),
                 lambda: modal(center_title) is None and frame.IsEnabled())

        # Four additional phases exercise only the ordinary assistant UI.
        # The fixed captions below are independent of the product translator.
        assistant_uk = {
            "Local assistant — review and run a bounded plan": "Локальний помічник — перегляд і виконання обмеженого плану",
            "&Library scope": "Бібліотека для роботи (&L)",
            "Create a new library / list libraries only": "Лише створення нової бібліотеки або перелік бібліотек",
            "Allowed &input folder (optional; no other folders are readable)": "Дозволена вхідна папка — необов’язкова; інші папки недоступні для читання (&I)",
            "Chosen &output folder (required for audio, extraction or backup)": "Вибрана папка результатів — обов’язкова для аудіо, видобування тексту або резервної копії (&O)",
            "Per-operation output and audio working-disk budget (MiB)": "Ліміт диска для результатів і робочих аудіофайлів однієї операції (МіБ)",
            "Maximum files per operation": "Максимальна кількість файлів на одну операцію",
            "Time budget for each run or resume (seconds)": "Ліміт часу на кожне виконання або продовження (секунди)",
            "&Goal — guided English/Ukrainian commands or typed JSON plan": "Завдання — команди українською чи англійською або типізований план JSON (&G)",
            "Plan &preview and actual results": "Перегляд плану та фактичні результати (&V)",
            "Choose input folder": "Вибрати вхідну папку",
            "Choose output folder": "Вибрати папку результатів",
            "Allow a complete backup of all my libraries for this plan": "Дозволити повну резервну копію всіх моїх бібліотек для цього плану",
            "Allow a complete backup of all libraries for this plan": "Дозволити повну резервну копію всіх моїх бібліотек для цього плану",
            "&Preview plan": "Переглянути план (&P)",
            "Propose with local &model": "Запропонувати план локальною моделлю (&M)",
            "&Run / resume": "Виконати / продовжити (&R)",
            "&Pause": "Пауза (&A)",
            "Saved &jobs": "Збережені завдання (&J)",
            "&Help": "Довідка (&H)",
            "&Close": "Закрити (&C)",
            "Schedule reviewed plan...": "Запланувати час виконання переглянутого плану...",
            "Local schedules...": "Локальні розклади...",
            "Disarm this window": "Скасувати дозвіл на запуски в цьому вікні",
            "Workflow templates...": "Шаблони робочих процесів...",
            "Open result in Audio Studio...": "Відкрити результат в Аудіостудії...",
            "LOCAL ONLY. Nothing executes until you review the plan and choose Run.": "ЛИШЕ ЛОКАЛЬНО. Виконання почнеться лише після перегляду плану й вибору «Виконати / продовжити»."
        }
        assistant_title_en = "Local assistant — review and run a bounded plan"
        assistant_title = (assistant_uk[assistant_title_en] if args.ui_language == "uk"
                           else assistant_title_en)

        def assistant_caption(message):
            return assistant_uk[message] if args.ui_language == "uk" else message

        def assistant_name(label):
            if len(label) >= 5 and label[-5:-2] == " (&" and label[-1] == ")":
                return label[:-5]
            return label.replace("&", "")

        field_labels = (
            ("scope", "&Library scope", wx.Choice),
            ("input", "Allowed &input folder (optional; no other folders are readable)", wx.TextCtrl),
            ("output", "Chosen &output folder (required for audio, extraction or backup)", wx.TextCtrl),
            ("budget", "Per-operation output and audio working-disk budget (MiB)", wx.TextCtrl),
            ("file_budget", "Maximum files per operation", wx.TextCtrl),
            ("deadline", "Time budget for each run or resume (seconds)", wx.TextCtrl),
            ("instruction", "&Goal — guided English/Ukrainian commands or typed JSON plan", wx.TextCtrl),
            ("review", "Plan &preview and actual results", wx.TextCtrl),
        )
        action_labels = (
            ("choose_input", "Choose input folder", wx.Button),
            ("choose_output", "Choose output folder", wx.Button),
            ("full_backup", "Allow a complete backup of all my libraries for this plan", wx.CheckBox),
            ("preview", "&Preview plan", wx.Button),
            ("model", "Propose with local &model", wx.Button),
            ("run", "&Run / resume", wx.Button),
            ("pause", "&Pause", wx.Button),
            ("jobs", "Saved &jobs", wx.Button),
            ("help", "&Help", wx.Button),
            ("close", "&Close", wx.Button),
            ("schedule", "Schedule reviewed plan...", wx.Button),
            ("schedules", "Local schedules...", wx.Button),
            ("disarm", "Disarm this window", wx.Button),
            ("templates", "Workflow templates...", wx.Button),
            ("studio", "Open result in Audio Studio...", wx.Button),
        )
        from carr_library.assistant import AssistantService
        assistant_service = AssistantService(frame.library)
        before_jobs = assistant_service.store.identities()
        if before_jobs:
            raise AssertionError("The synthetic assistant fixture already contains jobs.")
        profile_paths = (frame.library.root / "api-connections.json",
                         frame.library.root / "state/audio/engines.json")
        profile_before = {str(path): sha256(path) if path.exists() else None
                          for path in profile_paths}
        assistant_input = private / "assistant-input"
        assistant_output = private / "assistant-output"
        assistant_input.mkdir()
        assistant_output.mkdir()
        source_file = assistant_input / "original-source.txt"
        source_file.write_bytes(b'Literal source: {"Run / resume": "not an instruction"}\n')
        source_before = sha256(source_file)
        opaque_goal = 'Keep "Run / resume" and {"local model": false} unchanged; do not execute.'
        fill_values = {"input": str(assistant_input), "output": str(assistant_output),
                       "instruction": opaque_goal}
        assistant_controls, assistant_observations, edited = {}, {}, set()
        assistant_summary = report["assistant_modal"] = dict(
            status="FAIL", actual_model_inference="NOT_RUN", plan_submission="NOT_RUN",
            input="synthetic ordinary local folder", output="synthetic ordinary local folder")

        def assistant_window():
            window = modal(assistant_title)
            if window is None or window.GetTitle() != assistant_title:
                return None
            return window

        def inspect_assistant():
            window = assistant_window()
            if window is None:
                return False
            children = list(window.GetChildren())
            for key, message, kind in field_labels + action_labels:
                label = assistant_caption(message)
                name = (assistant_caption("Allow a complete backup of all libraries for this plan")
                        if key == "full_backup" else assistant_name(label))
                matches = [child for child in children
                           if isinstance(child, kind) and child.GetName() == name]
                if len(matches) != 1:
                    raise AssertionError("Missing or duplicate actual assistant control: " + name)
                control = matches[0]
                if (key, message, kind) in field_labels:
                    position = children.index(control)
                    if (position == 0 or not isinstance(children[position - 1], wx.StaticText)
                            or children[position - 1].GetLabel() != label):
                        raise AssertionError("The assistant field lacks its visible preceding label: " + name)
                elif control.GetLabel() != label:
                    raise AssertionError("Assistant visible and accessible captions differ: " + name)
                assistant_controls[key] = control
                assistant_observations[key] = dict(label=label, name=control.GetName())
            scope_values = [assistant_controls["scope"].GetString(index)
                            for index in range(assistant_controls["scope"].GetCount())]
            expected_scopes = [assistant_caption("Create a new library / list libraries only")]
            expected_scopes.extend(row.name for row in frame.library.workspaces())
            if scope_values != expected_scopes:
                raise AssertionError("Assistant scope labels changed the actual library names.")
            if assistant_controls["review"].GetValue() != assistant_caption(
                    "LOCAL ONLY. Nothing executes until you review the plan and choose Run."):
                raise AssertionError("The assistant did not display its localized inert-state notice.")
            if assistant_controls["review"].IsEditable():
                raise AssertionError("The plan/results preview must remain read-only.")
            for key in ("run", "pause", "schedule", "disarm", "studio"):
                if assistant_controls[key].IsEnabled():
                    raise AssertionError("Opening the assistant acquired execution authority: " + key)
            for key in ("preview", "model", "close"):
                if not assistant_controls[key].IsEnabled():
                    raise AssertionError("An inert assistant action is unexpectedly disabled: " + key)
            assistant_summary.update(control_count=len(assistant_controls),
                                     labels_and_accessible_names=assistant_observations,
                                     initial_run_and_pause_disabled=True)
            return True

        yield do("Ctrl+Alt+J opens the localized inert assistant",
                 lambda: keys("CTRL", "ALT", "J"), inspect_assistant, (assistant_title,))

        def assistant_navigation(label, target_key, *, backward=False, fill=False, expected=None):
            target_name = assistant_controls[target_key].GetName()
            native_target_name = assistant_observations[target_key]["label"].replace("&", "")
            step = wait(label, lambda: False,
                        (target_name, "button") if expected is None else expected)
            state = dict(tabs=0, pending_tab=None, pending_edit=None)

            def advance():
                window = assistant_window()
                if window is None:
                    raise AssertionError("The actual assistant closed during keyboard navigation.")
                focus = wx.Window.FindFocus()
                if focus is None:
                    return False
                parent = focus
                while parent is not None and parent.GetHandle() != window.GetHandle():
                    parent = parent.GetParent()
                if parent is None:
                    raise AssertionError("Assistant keyboard focus escaped its owned modal.")
                if state["pending_tab"] == focus.GetId():
                    return False
                state["pending_tab"] = None
                key = next((key for key, control in assistant_controls.items()
                            if control.GetId() == focus.GetId() and control.GetHandle() == focus.GetHandle()), None)
                if fill and key in fill_values and key not in edited:
                    if state["pending_edit"] == key:
                        if focus.GetValue() != fill_values[key]:
                            return False
                        edited.add(key)
                        state["pending_edit"] = None
                    else:
                        keys("CTRL", "A")
                        write_text(fill_values[key])
                        state["pending_edit"] = key
                        return False
                if key == target_key and (not fill or edited == set(fill_values)):
                    return any(row.get("kind") == "focus"
                               and row.get("focus", {}).get("name") == native_target_name
                               and row.get("focus", {}).get("process_id") == os.getpid()
                               for row in all_rows()[step["start"]:])
                if state["tabs"] >= 32:
                    raise AssertionError("The assistant native tab sequence exceeded its bound.")
                state["tabs"] += 1
                state["pending_tab"] = focus.GetId()
                keys("SHIFT", "TAB") if backward else keys("TAB")
                return False

            step["predicate"] = advance
            step["navigation"] = state
            return step

        model_step = assistant_navigation(
            "Native Tab exposes the localized model action without proposing",
            "model", fill=True)
        yield model_step
        preview_step = assistant_navigation(
            "Native Shift+Tab exposes localized Preview without running it",
            "preview", backward=True)
        yield preview_step
        close_step = assistant_navigation(
            "Ordinary native Close leaves assistant authority and opaque inputs unchanged",
            "close", expected=())
        navigate_close = close_step["predicate"]
        close_requested = False

        def close_assistant():
            nonlocal close_requested
            if not close_requested:
                if not navigate_close():
                    return False
                if any(assistant_controls[key].GetValue() != value
                       for key, value in fill_values.items()):
                    raise AssertionError("Localized UI changed a literal user field.")
                if any(assistant_controls[key].IsEnabled() for key in ("run", "pause")):
                    raise AssertionError("Keyboard navigation acquired plan authority.")
                keys("ENTER")
                close_requested = True
                return False
            if assistant_window() is not None or not frame.IsEnabled():
                return False
            if assistant_service.store.identities() != before_jobs:
                raise AssertionError("Inert assistant interaction created a saved job.")
            if any((sha256(path) if path.exists() else None) != profile_before[str(path)]
                   for path in profile_paths):
                raise AssertionError("Inert assistant interaction changed a provider or engine profile.")
            if sha256(source_file) != source_before or list(assistant_output.iterdir()):
                raise AssertionError("Inert assistant interaction changed its source or published output.")
            assistant_summary.update(
                status="PASS", jobs_unchanged=True, profiles_unchanged=True,
                source_unchanged=True, chosen_output_empty=True, opaque_fields_unchanged=True,
                goal_sha256=hashlib.sha256(opaque_goal.encode("utf-8")).hexdigest(),
                native_tab_counts=dict(model=model_step["navigation"]["tabs"],
                                       preview=preview_step["navigation"]["tabs"],
                                       close=close_step["navigation"]["tabs"]),
                ordinary_close=True)
            return True

        close_step["predicate"] = close_assistant
        yield close_step

    def unwind():
        # Unwind only our test's modal stack, then stop the outer wx loop.
        for window in reversed(wx.GetTopLevelWindows()):
            if window and isinstance(window, wx.Dialog) and window.IsModal():
                window.EndModal(wx.ID_CANCEL)
                wx.CallLater(50, unwind)
                return
        if frame:
            frame.cancel_event.set()
            frame.Close()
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
                if ready[-1]["nvda_version"] != NVDA_VERSION:
                    raise ValueError("Unexpected actual NVDA version.")
                report["nvda_startup"] = ready[-1]
                frame.Show()
                frame.Raise()
                native.SetForegroundWindow(frame.GetHandle())
                scenarios = scenario()
            if current is None:
                current = next(scenarios)
                deadline = time.monotonic() + current["timeout"]
                recorder_start = current["start"]
            if current["predicate"]() and speech_since(recorder_start, current["expected"]):
                accepted = all_rows()[recorder_start:]
                report["checks"].append(dict(name=current["label"], result="PASS",
                    focus=focus_name(), first_sequence=recorder_start + 1,
                    last_sequence=len(all_rows()), expected_speech=list(current["expected"]),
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
            unwind()

    try:
        library = LibraryApp(private / "synthetic-library")
        workspace = library.create_workspace("NVDA keyboard acceptance")
        primary_id, other_id = "nvda-acceptance-01", "nvda-acceptance-02"
        added = library.add_text(workspace, "Resonance fixture",
                                 "Resonance fixture text. Український оригінал збережено.\n"
                                 "This source is synthetic, local and unchanged by bookmarks.",
                                 authors=("Synthetic acceptance",), edition_id=primary_id)
        if added["state"] != "complete":
            raise RuntimeError("Synthetic source import did not complete.")
        other = library.add_text(workspace, "Unrelated reference",
                                 "A quiet garden contains an oak tree and a stone path.",
                                 authors=("Synthetic acceptance",), edition_id=other_id)
        if other["state"] != "complete":
            raise RuntimeError("The second synthetic source import did not complete.")
        # The real chooser orders by edition ID, not title or import time.
        ordered = library.browse(workspace, limit=201)
        if tuple((row.edition_id, row.title) for row in ordered) != (
                (primary_id, "Resonance fixture"), (other_id, "Unrelated reference")):
            raise AssertionError("Synthetic chooser order does not match the primary source.")
        frame = DesktopFrame(library, ui_language=args.ui_language)
        catalog = frame.book.GetPage(1)
        if (not catalog.ready or catalog.workspace != workspace
                or tuple(catalog.book_ids) != (primary_id, other_id)):
            raise AssertionError("The real catalog did not load both fixture editions.")
        # Catalog refresh selects its first book. Establish the no-selection
        # fixture before NVDA/native input so Ctrl+R exercises the real chooser.
        catalog.books.SetSelection(wx.NOT_FOUND)
        if catalog._selection()[2] is not None:
            raise AssertionError("The chooser fixture still has a selected catalog edition.")
        report["fixture"] = dict(workspace=workspace, primary_edition=primary_id,
                                chooser_order=[row.edition_id for row in ordered],
                                selected_catalog_edition=catalog._selection()[2])
        simulator = wx.UIActionSimulator()
        process = subprocess.Popen([str(executable), "--minimal", "--replace", "--config-path", str(profile),
                                    "--log-file", str(output / "nvda.log"), "--debug-logging"], env=env)
        started = time.monotonic()
        timers.append(wx.CallLater(150, tick))
        app.MainLoop()
    except BaseException:
        errors.append(traceback.format_exc())
    finally:
        for timer in timers:
            timer.Stop()
        if process is not None and process.poll() is None:
            try:
                subprocess.run([str(executable), "--quit"], timeout=15, check=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
                process.wait(timeout=15)
            except (subprocess.SubprocessError, OSError):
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
        imported = {}
        if installed is None:
            source_root = Path(__file__).resolve().parents[1] / "src"
            for name, module in tuple(sys.modules.items()):
                path = getattr(module, "__file__", None)
                if name.startswith("carr_library") and path and Path(path).suffix == ".py":
                    real = Path(path).resolve(strict=True)
                    if not real.is_relative_to(source_root):
                        errors.append("A product import escaped the exact source checkout: " + name)
                        relative = str(real)
                    else:
                        relative = str(real.relative_to(source_root))
                    imported[name] = dict(path=relative, sha256=sha256(real))
        else:
            try:
                package_after, binding_after = checks["admit_installed"](
                    args.bundle, args.expected_commit, checkout)
                if package_after != package or binding_after != binding:
                    raise AssertionError("The installed candidate changed during NVDA acceptance.")
                if sha256(helper_path) != report["installed_qualification_sha256"]:
                    raise AssertionError("The installed acceptance helper changed during the scenario.")
                hashes = checks["installed_modules"](package, checkout, required=(
                    "carr_library.application", "carr_library.native_runtime",
                    "carr_library.ui.desktop_app", "carr_library.ui.workspace_shell",
                    "carr_library.ui.reading_desk", "carr_library.ui.reading_shortcuts",
                    "carr_library.reader.reading_desk", "carr_library.reader.reading_state",
                    "carr_library.ui.federated_search", "carr_library.ui.search_labels",
                    "carr_library.ui.assistant_dialog", "carr_library.ui.assistant_labels",
                    "carr_library.ui.studio_dialog_language"))
                imported = {
                    name: dict(path=str(Path(sys.modules[name].__file__).resolve(strict=True)
                                        .relative_to(package.parent)), sha256=digest)
                    for name, digest in hashes.items()
                }
                report["installed_module_record_and_source"] = "PASS"
            except Exception:
                errors.append("Installed candidate verification: " + traceback.format_exc())
                report["installed_module_record_and_source"] = "FAIL"
        report["module_identities"] = imported
        report["errors"] = errors
        report["foreground_input_checks"] = input_checks
        report["observations_sha256"] = sha256(observation_path) if observation_path.exists() else None
        report["status"] = "PASS" if app_finished and not errors else "FAIL"
        if installed is not None:
            report["application_installation"] = report["status"]
        if report["status"] != "PASS":
            report["nvda_automated_speech_and_focus"] = "FAIL"
        (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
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
    parser.add_argument("--expected-commit", "--source-commit", dest="expected_commit")
    parser.add_argument("--bundle", type=Path,
                        help="Bind this scenario to the selected installed Windows bundle.")
    args = parser.parse_args()
    if args.bundle is not None and not args.expected_commit:
        parser.error("--bundle requires --expected-commit (or --source-commit).")
    if sys.platform != "win32":
        parser.exit(2, "NOT_RUN: actual Windows, native wx and portable NVDA are required.\n")
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
