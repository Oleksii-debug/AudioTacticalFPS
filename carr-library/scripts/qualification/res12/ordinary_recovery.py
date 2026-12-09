"""Owned Windows/NVDA ordinary Save All, process-death and backup recovery.

This source-only qualification creates disposable synthetic material. It never
patches the application services, dialog factories, key handlers or run_job.
The coordinator owns NVDA and audio capture outside the killed application
process. Each of the two desktop processes uses actual native keyboard input.
Human listening, physical input and final installed-package acceptance remain
separate. Run only with the existing signed, owned NVDA prerequisite receipt.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import ctypes
import faulthandler
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
import traceback


ROOT = Path(__file__).resolve().parents[3]
SAVE_ONE = "First durable note saved with Control S."
SAVE_ALL = "Second durable note saved with Save All and recovered after process death."
SOURCE = "Railway libraries support exact original citations. Український оригінал."
CRASH_EXIT = 73
PHASE_LIMIT = 175


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def research_support():
    return load("ordinary_recovery_research_support", ROOT / "tests/ui/native_nvda_research_smoke.py")


def write_json(path, value):
    """Publish the witness before the intentional abrupt application exit."""
    raw = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def inventory(root):
    return {path.relative_to(root).as_posix(): sha256(path.read_bytes()).hexdigest()
            for path in root.rglob("*") if path.is_file()}


def native_source_identity(expected):
    if sys.platform != "win32":
        raise RuntimeError("The ordinary recovery journey requires actual Windows.")
    if re.fullmatch("[0-9a-f]{40}", expected or "") is None:
        raise ValueError("An exact source commit is required.")
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if actual != expected:
        raise ValueError("The source checkout changed before ordinary recovery.")
    support = research_support().owned_source_support()
    research_support().bind_owned_imports(support, "source")
    return support


def assert_phase_witness(witness, *, phase, source, challenge, process_id, exit_code):
    """Fail closed for a stale witness, graceful exit or wrong desktop process."""
    if (phase not in ("save-crash", "restore") or type(exit_code) is not int
            or witness.get("phase") != phase or witness.get("source_commit") != source
            or witness.get("challenge") != challenge
            or type(process_id) is not int or process_id <= 0
            or witness.get("product_pid") != process_id
            or witness.get("status") != ("CRASH_READY" if phase == "save-crash" else "PASS")
            or exit_code != (CRASH_EXIT if phase == "save-crash" else 0)
            or witness.get("failures") != []
            or witness.get("services_patched") is not False
            or witness.get("native_keyboard") is not True
            or witness.get("network_attempts") != []
            or not witness.get("keyboard_events") or not witness.get("speech_assertions")):
        raise AssertionError("The exact ordinary desktop phase did not complete.")
    if phase == "save-crash":
        if (witness.get("durable_notes") != [SAVE_ONE, SAVE_ALL]
                or witness.get("crash_method") != "os._exit from the live DesktopFrame process"
                or witness.get("desktop_alive_at_crash") is not True
                or witness.get("backup_via_native_menu") is not True):
            raise AssertionError("Abrupt exit must follow both actual native durable saves and UI backup.")
    elif (witness.get("default_no_refused_switch") is not True
            or witness.get("explicit_native_open") is not True
            or witness.get("recovered_note") != SAVE_ALL
            or witness.get("exact_originals") is not True
            or witness.get("credentials_excluded") is not True
            or witness.get("original_root_absent") is not True
            or witness.get("normal_close") != {"native_alt_f4": True, "close_event": True, "frame_destroyed": True}
            or witness.get("restored_job_permission") != dict(completed_offline=True,
                queued_requires_new_consent=True, original_job_bytes=True, empty_operation_ledger=True,
                provider_fixture="synthetic archived receipts")):
        raise AssertionError("Ordinary restore, explicit consent or recovered data are unproven.")


def fixture(root, *, source_test_vault=None):
    from carr_library.application import LibraryApp
    from carr_library.providers import (ProfileStore, ProviderProfile, WindowsCredentialVault,
        GOOGLE_TRANSLATION_ENDPOINT)

    app = LibraryApp(root / "original-library")
    workspace = app.create_workspace("Ordinary recovery library")
    topic = app.create_topic(workspace, "Durable recovery topic")
    book = app.add_text(workspace, "Exact recovery source", SOURCE, language="en")
    hit, = app.search(workspace, "Railway")
    evidence = app.save_hit(workspace, topic, hit.ref, hit.revision, "Initial saved note.")
    originals = {book["asset"]: sha256(app.assets.resolve(book["asset"]).read_bytes()).hexdigest()}
    # Keep a nontrivial independent collection, while the separate 520/5000
    # edition gates retain their own scale evidence.
    for index in range(7):
        row = app.add_text(workspace, f"Independent recovery source {index}",
                           f"Independent immutable source {index}. Незмінний текст {index}.")
        originals[row["asset"]] = sha256(app.assets.resolve(row["asset"]).read_bytes()).hexdigest()
    # Injection is confined to source fixture contract tests. Native CLI calls
    # this with no override and therefore always uses the actual Windows vault.
    vault = WindowsCredentialVault() if source_test_vault is None else source_test_vault
    store = ProfileStore(app.root / "api-connections.json", vault)
    synthetic_secret = "synthetic-recovery-" + secrets.token_hex(24)
    profile = store.save(ProviderProfile("ordinary-recovery", "Synthetic recovery profile",
        "google-translation-v2", GOOGLE_TRANSLATION_ENDPOINT, "nmt", ("translation",)),
        secret=synthetic_secret)
    try:
        return fixture_after_profile(root, app, workspace, topic, book, evidence, originals,
                                     profile, store, vault, synthetic_secret)
    except BaseException:
        vault.delete(profile.credential_ref, profile.credential_binding)
        raise


def fixture_after_profile(root, app, workspace, topic, book, evidence, originals,
                          profile, store, vault, synthetic_secret):
    from carr_library.providers import BudgetLedger, ProviderGateway
    from carr_library.assistant.translation import TranslationService, language_approval
    from carr_library.assistant.translation_structure import capture_library
    from tests.assistant.test_translation import Transport
    from tests.assistant.test_translation_structure import submit

    if vault.get(profile.credential_ref, profile.credential_binding) != synthetic_secret:
        raise AssertionError("Actual Windows Vault did not retain the synthetic key.")
    if synthetic_secret.encode() in (app.root / "api-connections.json").read_bytes():
        raise AssertionError("The profile exposed its synthetic secret.")
    # These archived derivatives are synthetic fixtures prepared through the
    # real typed service before either native phase. The existing test transport
    # supplies no network and is never installed in either desktop process.
    transport = Transport()
    service = TranslationService(app.root, profiles=store, gateway=ProviderGateway(
        BudgetLedger(app.root / "api-operations.sqlite"), vault=vault, transport=transport))
    service.refresh_languages(profile, approval=language_approval(profile))
    document = capture_library(app, [{"workspace": workspace, "edition": book["edition"],
        "kind": "document", "first": 1, "last": None}], markdown=True)
    complete = submit(service, profile, document)
    if service.resume(complete)["status"] != "complete":
        raise AssertionError("Synthetic archived derivative was not completed.")
    queued = submit(service, profile, document)
    before_jobs = {job: sha256(service.jobs.path(job).read_bytes()).hexdigest()
                   for job in (complete, queued)}
    exported = root / "translation-baseline"
    if service.export(complete, exported)["status"] != "complete":
        raise AssertionError("Synthetic complete derivative was not exported.")
    original_export_hashes = inventory(exported)
    provenance = json.loads((exported / "translation-provenance.json").read_text(encoding="utf-8"))
    if not all(value in ("literal", "ledger-bound") for value in provenance["decoded_receipt_evidence"]):
        raise AssertionError("Synthetic baseline must have its actual local ledger binding.")
    # Content stays byte-for-byte identical. The restored provenance must
    # truthfully downgrade remote receipt authority from live ledger binding
    # to the archived checkpoint, because the ledger is deliberately excluded.
    provenance["decoded_receipt_evidence"] = ["literal" if value == "literal" else "checkpoint-only"
                                             for value in provenance["decoded_receipt_evidence"]]
    expected_export_hashes = dict(original_export_hashes)
    expected_export_hashes["translation-provenance.json"] = sha256((json.dumps(provenance,
        ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")).hexdigest()
    for name in ("backup-parent", "restore-parent"):
        (root / name).mkdir()
    return dict(original_root=str(app.root), workspace=workspace, topic=topic,
                evidence_id=evidence, originals=originals,
                translation_complete=complete, translation_queued=queued,
                translation_job_hashes=before_jobs, translation_export_hashes=expected_export_hashes,
                translation_baseline_export_hashes=original_export_hashes,
                backup_parent=str(root / "backup-parent"), restore_parent=str(root / "restore-parent"),
                receiver_root=str(root / "empty-receiver")), profile, vault, synthetic_secret


def run_worker(config_path, phase, output):
    config = json.loads(config_path.read_text(encoding="utf-8"))
    support = native_source_identity(config["source_commit"])
    import wx
    from carr_library.application import LibraryApp
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui.backup_dialog_labels import backup_caption

    report = dict(phase=phase, source_commit=config["source_commit"], challenge=config["challenge"],
        ui_language=config["language"],
        product_pid=os.getpid(), status="FAIL", failures=[], checks=[], keyboard_events=[],
        speech_assertions=[], services_patched=False, native_keyboard=True,
        physical_keyboard="NOT_RUN", manual_listening="NOT_RUN", application_install="NOT_RUN")
    report["network_attempts"] = []
    def network_observer(event, values):
        if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
            # Observe and refuse any unintended traffic, without replacing an
            # application service or supplying a successful provider reply.
            report["network_attempts"].append(event)
            raise RuntimeError("Network access is not authorized in ordinary recovery.")
    sys.addaudithook(network_observer)
    result_path = output / "desktop.json"
    events_path = Path(config["events_path"])
    nvda_pid = config["nvda_pid"]
    language = config["language"]
    actions = report["keyboard_events"]
    timers, pending, marks = [], [None], {}
    frame = None
    gui = None
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    user32.GetFocus.restype = ctypes.c_void_p
    user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    user32.GetWindowThreadProcessId.restype = ctypes.c_ulong
    user32.GetDlgItem.argtypes = [ctypes.c_void_p, ctypes.c_int]
    user32.GetDlgItem.restype = ctypes.c_void_p
    user32.GetDlgCtrlID.argtypes = [ctypes.c_void_p]
    user32.GetDlgCtrlID.restype = ctypes.c_int
    user32.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.GetWindowTextW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    simulator = None
    closed = dict(native_alt_f4=False, close_event=False, frame_destroyed=False)

    def caption(value):
        return backup_caption(language, value)

    def check(label, condition):
        if not condition:
            raise AssertionError(label)
        report["checks"].append(label)
        print("PASS: " + label, flush=True)

    def wait(predicate, label, timeout=12):
        yield predicate, label, timeout

    def after_delivery():
        deadline = monotonic() + .2
        yield from wait(lambda: monotonic() >= deadline, "native key delivery", 2)

    def foreground():
        hwnd = user32.GetForegroundWindow()
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not hwnd or pid.value != os.getpid():
            raise RuntimeError("The ordinary desktop does not own foreground keyboard input.")
        return hwnd

    def foreground_title():
        hwnd = foreground()
        text = ctypes.create_unicode_buffer(2048)
        user32.GetWindowTextW(hwnd, text, len(text))
        return text.value

    def press(key, modifiers=wx.MOD_NONE):
        hwnd = foreground()
        accepted = simulator.Char(key, modifiers)
        actions.append(dict(key=key, modifiers=modifiers, foreground_hwnd=int(hwnd), accepted=bool(accepted)))
        if not accepted:
            raise RuntimeError("Windows refused an ordinary keyboard event.")

    def paste(value):
        foreground()
        if not wx.TheClipboard.Open():
            raise RuntimeError("Could not stage synthetic text for an ordinary native Paste.")
        try:
            if not wx.TheClipboard.SetData(wx.TextDataObject(value)):
                raise RuntimeError("Synthetic clipboard staging was refused.")
        finally:
            wx.TheClipboard.Close()
        actions.append(dict(clipboard_synthetic_sha256=sha256(value.encode("utf-8")).hexdigest(),
                            characters=len(value)))
        press(ord("V"), wx.MOD_CONTROL)

    def modal(title):
        return next((w for w in wx.GetTopLevelWindows()
            if isinstance(w, wx.Dialog) and w.IsShown() and w.GetTitle() == title), None)

    def mark(name):
        marks[name] = len(support.read_events(events_path))

    def speech_rows(name):
        return [r for r in support.read_events(events_path)[marks[name]:]
                if r.get("kind") == "synth_speech" and r.get("pid") == nvda_pid
                and r.get("synth") == "espeak" and r.get("focus", {}).get("process_id") == os.getpid()]

    def speech(name, required):
        def heard():
            joined = " ".join(r["text"] for r in speech_rows(name)).casefold()
            return all(part.casefold() in joined for part in required)
        yield from wait(heard, "NVDA: " + name)
        rows = speech_rows(name)
        report["speech_assertions"].append(dict(name=name, required_text=required,
            sequences=[r["sequence"] for r in rows], actual_text=[r["text"] for r in rows]))

    def menu(canonical):
        matching = [(native_menu, item) for native_menu, title, items in frame._canonical_menu_labels
                    for item, identity, label in items if label == canonical]
        check("one live menu route: " + canonical, len(matching) == 1)
        native_menu, item = matching[0]
        live = [candidate for candidate in native_menu.GetMenuItems()
                if not candidate.IsSeparator() and candidate.IsEnabled()]
        check("ordinary Library route is enabled", item in live and item.GetSubMenu() is None)
        observed = {"id": None}
        def highlight(event):
            observed["id"] = event.GetId()
            event.Skip()
        frame.Bind(wx.EVT_MENU_HIGHLIGHT, highlight)
        try:
            press(ord("L"), wx.MOD_ALT)
            yield from after_delivery()
            press(wx.WXK_HOME)
            yield from after_delivery()
            for _ in range(live.index(item)):
                press(wx.WXK_DOWN)
                yield from after_delivery()
            yield from wait(lambda: observed["id"] == item.GetId(), "native menu highlights " + canonical)
            report.setdefault("menu_routes", []).append(dict(canonical=canonical,
                native_label=item.GetItemLabel(), native_id=item.GetId(), highlighted_id=observed["id"]))
            press(wx.WXK_RETURN)
        finally:
            frame.Unbind(wx.EVT_MENU_HIGHLIGHT, handler=highlight)

    def choose_directory(path, label):
        # Windows' real IFileDialog belongs to this desktop process but may not
        # expose wx child wrappers. Inspect native ownership, navigate its
        # address bar and use Tab/Space on its actual IDOK button.
        yield from wait(lambda: foreground() != frame.GetHandle(), label + " native folder picker")
        hwnd = foreground()
        text = ctypes.create_unicode_buffer(2048)
        user32.GetWindowTextW(hwnd, text, len(text))
        report.setdefault("directory_pickers", []).append(dict(step=label, hwnd=int(hwnd), title=text.value))
        press(ord("D"), wx.MOD_ALT)
        yield from after_delivery()
        press(ord("A"), wx.MOD_CONTROL)
        paste(str(path))
        yield from after_delivery()
        press(wx.WXK_RETURN)
        settled = monotonic() + .6
        yield from wait(lambda: monotonic() >= settled, label + " address navigation", 3)
        button = user32.GetDlgItem(hwnd, 1)
        check(label + " has an actual native folder confirmation button", bool(button))
        for _ in range(32):
            if user32.GetFocus() == button:
                break
            press(wx.WXK_TAB)
            yield from after_delivery()
        check(label + " Tab reaches the real folder confirmation", user32.GetFocus() == button)
        press(wx.WXK_SPACE)
        yield from wait(lambda: user32.GetForegroundWindow() != hwnd, label + " folder picker accepted")

    def tab_to(control, label):
        for _ in range(64):
            if wx.Window.FindFocus() == control:
                return
            press(wx.WXK_TAB)
            yield from after_delivery()
        raise AssertionError("Native Tab did not reach " + label)

    def evidence_page():
        book = frame.book
        index = next(i for i in range(book.GetPageCount()) if book.GetPage(i) is frame.evidence)
        for _ in range(book.GetPageCount()):
            if book.GetSelection() == index:
                break
            press(wx.WXK_TAB, wx.MOD_CONTROL)
            yield from after_delivery()
        check("native keyboard opens the real Evidence and Notes page", book.GetSelection() == index)

    def read_note(name):
        note = frame.evidence.note
        check("recovered note control contains the independently expected text", note.GetValue() == SAVE_ALL)
        yield from evidence_page()
        yield from tab_to(note, "saved research note")
        mark(name)
        # The existing NativeReadAll helper intentionally accepts read-only
        # source text only. Here the product's saved note is an editable native
        # control; preserve its exact value while issuing the same key edges.
        held = []
        try:
            for key in (wx.WXK_CONTROL, wx.WXK_HOME):
                foreground()
                held.append(key)
                if not simulator.KeyDown(key):
                    raise RuntimeError("Native note key down failed.")
                actions.append(dict(event="key_down", key=key))
                yield from after_delivery()
            for key in reversed(tuple(held)):
                if not simulator.KeyUp(key):
                    raise RuntimeError("Native note key up failed.")
                actions.append(dict(event="key_up", key=key))
                held.remove(key)
                yield from after_delivery()
            for key in (wx.WXK_INSERT, wx.WXK_DOWN):
                check("saved note retains exact native focus and bytes", wx.Window.FindFocus() == note and note.GetValue() == SAVE_ALL)
                foreground()
                held.append(key)
                if not simulator.KeyDown(key):
                    raise RuntimeError("Native NVDA note reading key down failed.")
                actions.append(dict(event="key_down", key=key))
                yield from after_delivery()
            for key in reversed(tuple(held)):
                if not simulator.KeyUp(key):
                    raise RuntimeError("Native NVDA note reading key up failed.")
                actions.append(dict(event="key_up", key=key))
                held.remove(key)
                yield from after_delivery()
            yield from speech(name, [SAVE_ALL])
        finally:
            for key in reversed(held):
                simulator.KeyUp(key)
                actions.append(dict(event="key_up", key=key, cleanup=True))
        check("NVDA reading does not edit the saved note", note.GetValue() == SAVE_ALL and not frame._dirty())

    def saved_note():
        values = frame.library.evidence(config["workspace"], config["topic"])
        return next(value for value in values if value.evidence_id == config["evidence_id"]).note

    def recover_sequence():
        source_root = Path(config["original_root"])
        check("original library root is unavailable before recovery", not source_root.exists())
        old_root = frame.library.root
        yield from wait(lambda: not frame.working, "empty receiver ready")
        mark("restore menu")
        yield from menu("Restore backup to a new folder")
        yield from choose_directory(Path(config["backup_directory"]), "backup source")
        title = caption("Verify backup")
        yield from wait(lambda: modal(title) is not None, "ordinary checksum dialog")
        checksum_dialog = modal(title)
        yield from speech("restore menu", [title])
        control = wx.Window.FindFocus()
        check("checksum uses an actual focused native text control", isinstance(control, wx.TextCtrl))
        press(ord("A"), wx.MOD_CONTROL)
        paste(config["manifest_sha256"])
        yield from wait(lambda: control.GetValue() == config["manifest_sha256"], "native checksum paste")
        press(wx.WXK_RETURN)
        yield from wait(lambda: modal(title) is None, "checksum explicitly accepted")
        mark("restore consent")
        yield from choose_directory(Path(config["restore_parent"]), "restore destination")
        title = caption("Restore complete")
        yield from wait(lambda: foreground_title() == title and not frame.working, "real restore completes", 90)
        hwnd = foreground()
        check("restored-library question is an actual separate native window", hwnd != frame.GetHandle())
        focus = user32.GetFocus()
        default = user32.SendMessageW(hwnd, 0x0400, 0, 0)  # DM_GETDEFID
        native_id = user32.GetDlgCtrlID(focus)
        focused_name = ctypes.create_unicode_buffer(1024)
        user32.GetWindowTextW(focus, focused_name, len(focused_name))
        report["default_no"] = dict(focus_id=native_id, default_id=default & 0xFFFF,
                                    label=focused_name.value)
        # A Windows TaskDialog does not implement DM_GETDEFID; both backend
        # forms still expose the real focused No button. Enter below separately
        # proves which choice the actual default performs.
        check("actual restore confirmation focuses No", native_id in (7, wx.ID_NO))
        check("any exposed native default button is No", not default or (default & 0xFFFF) in (7, wx.ID_NO))
        check("native default No has the explicit localized Open later label",
              focused_name.value.replace("&", "") == caption("Open later"))
        yield from speech("restore consent", [caption("Open later")])
        press(wx.WXK_RETURN)
        yield from wait(lambda: modal(title) is not None and foreground() != hwnd,
                        "No opens the restore report without changing library")
        report_dialog = modal(title)
        readers = [c for c in report_dialog.GetChildren() if isinstance(c, wx.TextCtrl)]
        check("restore result has one real readable report", len(readers) == 1)
        candidates = [p for p in Path(config["restore_parent"]).iterdir() if p.is_dir()]
        check("exactly one new restored directory was published", len(candidates) == 1)
        restored = candidates[0]
        check("ordinary report identifies the actual restored directory", str(restored) in readers[0].GetValue())
        check("default No kept the original active library", frame.library.root == old_root)
        report["default_no_refused_switch"] = True
        press(wx.WXK_ESCAPE)
        yield from wait(lambda: modal(title) is None, "restore report closed")
        yield from menu("Open existing library folder")
        yield from choose_directory(restored, "explicit restored library")
        yield from wait(lambda: not frame.working and frame.library.root == restored,
                        "ordinary Open existing library completes", 40)
        report["explicit_native_open"] = True
        yield from tab_to(frame.choice, "library and topic selection")
        index = frame.scopes.index((config["workspace"], config["topic"]))
        press(wx.WXK_HOME)
        yield from after_delivery()
        for _ in range(index):
            press(wx.WXK_DOWN)
            yield from after_delivery()
        check("native keys select the saved topic", frame.choice.GetSelection() == index)
        open_button = next(button for button, name in frame._shell_buttons if name == "Open selected scope")
        yield from tab_to(open_button, "Open selected scope")
        press(wx.WXK_SPACE)
        yield from wait(lambda: frame.active == (config["workspace"], config["topic"])
                        and not frame.working and frame.evidence is not None
                        and frame.evidence.displayed is not None
                        and frame.evidence.displayed.evidence_id == config["evidence_id"],
                        "restored saved topic and evidence appear")
        check("both durable writes survive the actual process death", saved_note() == SAVE_ALL)
        restored_originals = {asset: sha256(frame.library.assets.resolve(asset).read_bytes()).hexdigest()
                              for asset in config["originals"]}
        check("every immutable original survives ordinary UI restore", restored_originals == config["originals"])
        check("no credentials or provider approvals were copied into the restored root",
              not (restored / "api-connections.json").exists()
              and not (restored / "api-operations.sqlite").exists())
        from carr_library.providers import ProfileStore, WindowsCredentialVault
        check("restored API connections are empty", ProfileStore(restored / "api-connections.json", WindowsCredentialVault()).profiles() == ())
        from carr_library.assistant.translation import TranslationService
        translation = TranslationService(restored)
        check("completed and queued translations retain their exact archived bytes",
            {job: sha256(translation.jobs.path(job).read_bytes()).hexdigest()
             for job in config["translation_job_hashes"]} == config["translation_job_hashes"])
        completed, queued = config["translation_complete"], config["translation_queued"]
        check("completed derivative reopens without new execution", translation.resume(completed)["status"] == "complete")
        export = output / "offline-translation-export"
        check("completed derivative exports fully offline", translation.export(completed, export)["status"] == "complete"
              and inventory(export) == config["translation_export_hashes"])
        try:
            translation.resume(queued)
        except PermissionError as error:
            check("queued external work requires fresh authority after restore", "moved/restored" in str(error))
        else:
            raise AssertionError("A restored pending external job resumed without fresh consent.")
        check("refusal leaves both saved job receipts unchanged",
            {job: sha256(translation.jobs.path(job).read_bytes()).hexdigest()
             for job in config["translation_job_hashes"]} == config["translation_job_hashes"])
        check("no old provider budget or operation authority was inherited",
              translation.gateway.ledger.report(completed) == [] and translation.gateway.ledger.report(queued) == [])
        check("ordinary restore and offline derivative access made no network attempt", not report["network_attempts"])
        report["restored_job_permission"] = dict(completed_offline=True, queued_requires_new_consent=True,
            original_job_bytes=True, empty_operation_ledger=True, provider_fixture="synthetic archived receipts")
        check("original root remains unavailable", not source_root.exists())
        yield from read_note("recovered saved note")
        report.update(recovered_note=SAVE_ALL, exact_originals=True, credentials_excluded=True,
                      original_root_absent=True, restored_directory=str(restored),
                      manifest_sha256=config["manifest_sha256"])
        report["status"] = "CLOSE_REQUESTED"
        closed["native_alt_f4"] = True
        press(wx.WXK_F4, wx.MOD_ALT)

    def save_sequence():
        yield from wait(lambda: not frame.working and frame.evidence is not None
                        and frame.evidence.displayed is not None
                        and frame.evidence.displayed.evidence_id == config["evidence_id"], "initial saved topic")
        yield from evidence_page()
        yield from tab_to(frame.evidence.note, "initial saved research note")
        report["durable_notes"] = []
        for text, modifiers in ((SAVE_ONE, wx.MOD_CONTROL), (SAVE_ALL, wx.MOD_CONTROL | wx.MOD_SHIFT)):
            yield from tab_to(frame.evidence.note, "editable research note after save status")
            press(ord("A"), wx.MOD_CONTROL)
            paste(text)
            yield from wait(lambda: frame.evidence.note.GetValue() == text and frame._dirty(), "native note edit")
            press(ord("S"), modifiers)
            yield from wait(lambda: not frame.working and not frame._dirty() and saved_note() == text,
                            "actual Ctrl+S or Save All persists the exact note", 25)
            report["durable_notes"].append(text)
        yield from read_note("saved note before crash")
        mark("backup capacity")
        yield from menu("Back up all libraries")
        title = caption("Complete-backup capacity")
        yield from wait(lambda: modal(title) is not None, "ordinary capacity dialog")
        capacity = modal(title)
        check("ordinary backup capacity begins at its real ordinary option", capacity.GetSelection() == 0)
        yield from speech("backup capacity", [title])
        press(wx.WXK_RETURN)
        yield from wait(lambda: modal(title) is None, "capacity explicitly accepted")
        yield from choose_directory(Path(config["backup_parent"]), "complete backup")
        title = caption("Backup complete")
        yield from wait(lambda: modal(title) is not None and not frame.working, "real complete backup finishes", 90)
        dialog = modal(title)
        readers = [child for child in dialog.GetChildren() if isinstance(child, wx.TextCtrl)]
        check("backup completion is an ordinary native report", len(readers) == 1 and not readers[0].IsEditable())
        body = readers[0].GetValue()
        hashes = re.findall(r"(?m)^([0-9a-f]{64})$", body)
        candidates = [path for path in Path(config["backup_parent"]).iterdir() if path.is_dir()]
        check("ordinary report exposes exactly one saved manifest checksum", len(hashes) == 1 and len(candidates) == 1)
        archive = candidates[0]
        check("ordinary report names the actual backup destination", str(archive) in body)
        from carr_library.library_backup import verify_backup
        manifest = verify_backup(archive, hashes[0])
        check("UI-created complete archive contains all exact originals", len(manifest["assets"]) == len(config["originals"]))
        report.update(backup_directory=str(archive), manifest_sha256=hashes[0],
                      archive_inventory=inventory(archive), backup_via_native_menu=True)
        press(wx.WXK_ESCAPE)
        yield from wait(lambda: modal(title) is None and not frame.working, "backup report dismissed before process death")
        report.update(status="CRASH_READY", crash_method="os._exit from the live DesktopFrame process",
            desktop_alive_at_crash=bool(frame.IsShown() and frame.GetHandle()),
            product_module_sha256=support.module_origins("source", required_modules=(
                "bootstrap", "carr_library.application", "carr_library.ui.desktop_app")))
        write_json(result_path, report)
        # This deliberately bypasses wx close, Python finally blocks and normal
        # application cleanup. The parent owns NVDA/capture and verifies exit 73.
        os._exit(CRASH_EXIT)

    def fail(reason):
        report["failures"].append(reason)
        report["status"] = "FAIL"
        for timer in timers:
            timer.Stop()
        for window in list(wx.GetTopLevelWindows()):
            if isinstance(window, wx.Dialog) and window.IsModal():
                window.EndModal(wx.ID_CANCEL)
        if frame is not None and not closed["frame_destroyed"]:
            wx.CallAfter(frame.Close, force=True)
        if gui is not None:
            timers.append(wx.CallLater(3000, gui.ExitMainLoop))

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            fail(traceback.format_exc())
            return False

    driver = None
    try:
        gui = ProbeApp(False)
        simulator = wx.UIActionSimulator()
        library = LibraryApp(Path(config["original_root"] if phase == "save-crash" else config["receiver_root"]))
        frame = DesktopFrame(library, ui_language=language)
        def closing(event):
            closed["close_event"] = True
            event.Skip()
        def destroyed(event):
            if event.GetEventObject() is frame:
                closed["frame_destroyed"] = True
            event.Skip()
        frame.Bind(wx.EVT_CLOSE, closing)
        frame.Bind(wx.EVT_WINDOW_DESTROY, destroyed)
        if phase == "save-crash":
            frame._open_workspace(config["workspace"], config["topic"])
        frame.SetSize((1180, 980))
        gui.SetTopWindow(frame)
        frame.Show()
        frame.Raise()
        driver = save_sequence() if phase == "save-crash" else recover_sequence()
        def step():
            if report["failures"] or report["status"] == "CLOSE_REQUESTED":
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
                if report["status"] != "CLOSE_REQUESTED":
                    fail("Ordinary native scenario ended without its required verdict.")
            except BaseException:
                fail(traceback.format_exc())
        timers.append(wx.CallLater(300, step))
        timers.append(wx.CallLater((PHASE_LIMIT - 5) * 1000, fail, "Ordinary native phase exceeded its time limit."))
        gui.MainLoop()
        if phase == "restore":
            report["normal_close"] = dict(closed)
            if report["status"] == "CLOSE_REQUESTED" and all(closed.values()):
                report["status"] = "PASS"
            else:
                raise AssertionError("The restored desktop did not complete its ordinary native close lifecycle.")
    except BaseException:
        report["failures"].append(traceback.format_exc())
    finally:
        if driver is not None:
            try:
                driver.close()
            except BaseException:
                report["failures"].append(traceback.format_exc())
        for timer in timers:
            timer.Stop()
        if report["failures"]:
            report["status"] = "FAIL"
        report["product_module_sha256"] = support.module_origins("source", required_modules=(
            "bootstrap", "carr_library.application", "carr_library.ui.desktop_app"))
        write_json(result_path, report)
    return 0 if report["status"] == "PASS" else 1


def validate_speech(witness, events, nvda_pid):
    from carr_library.ui.backup_dialog_labels import backup_caption

    rows = {row["sequence"]: row for row in events}
    if len(rows) != len(events):
        raise AssertionError("Duplicate speech sequence identities.")
    language = witness["ui_language"]
    if language not in ("en", "uk"):
        raise AssertionError("Unknown native speech locale.")
    expected = ({"saved note before crash": [SAVE_ALL],
                 "backup capacity": [backup_caption(language, "Complete-backup capacity")]}
                if witness["phase"] == "save-crash" else
                {"restore menu": [backup_caption(language, "Verify backup")],
                 "restore consent": [backup_caption(language, "Open later")],
                 "recovered saved note": [SAVE_ALL]})
    assertions = witness["speech_assertions"]
    if len(assertions) != len(expected) or {a["name"] for a in assertions} != set(expected):
        raise AssertionError("A required native speech checkpoint is missing or duplicated.")
    for assertion in witness["speech_assertions"]:
        if assertion["required_text"] != expected[assertion["name"]]:
            raise AssertionError("A speech checkpoint must retain its actual required words.")
        selected = [rows[seq] for seq in assertion["sequences"]]
        if not selected or any(row.get("kind") != "synth_speech" or row.get("pid") != nvda_pid
                or row.get("synth") != "espeak"
                or row.get("focus", {}).get("process_id") != witness["product_pid"] for row in selected):
            raise AssertionError("Speech did not come from owned NVDA and the actual desktop focus.")
        if [r["text"] for r in selected] != assertion["actual_text"]:
            raise AssertionError("Speech witness differs from the original transcript.")
        joined = " ".join(assertion["actual_text"]).casefold()
        if not all(text.casefold() in joined for text in assertion["required_text"]):
            raise AssertionError("Required native speech was not observed.")


def run_phase(args, config, phase, support, receipt, endpoint, native):
    from carr_library.audio.capture_process import stop_owned_process
    directory = args.output / phase
    directory.mkdir()
    capture = process = desktop = None
    row = {"phase": phase, "status": "FAIL", "failures": []}
    try:
        process, events, identity = research_support().start_nvda(args.nvda_root,
            directory / "profile", directory / "nvda.log", "espeak", event_reader=support.read_events,
            output_device=endpoint["endpoint_id"], ui_language=args.ui_language)
        row["nvda"] = identity
        config = {**config, "events_path": str(events), "nvda_pid": process.pid,
                  "challenge": secrets.token_hex(32)}
        request = directory / "request.json"
        write_json(request, config)
        capture = support.create_render_capture(receipt, directory / "synthetic-output.wav")
        capture.__enter__()
        support.record_capture_boundary(row, "start")
        with (directory / "desktop-console.txt").open("x", encoding="utf-8") as log:
            desktop = subprocess.Popen([sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()),
                "--worker", phase, "--config", str(request), "--output", str(directory)],
                stdout=log, stderr=subprocess.STDOUT)
            exit_code = desktop.wait(timeout=PHASE_LIMIT)
        row.update(product_pid=desktop.pid, exit_code=exit_code)
        witness = json.loads((directory / "desktop.json").read_text(encoding="utf-8"))
        assert_phase_witness(witness, phase=phase, source=args.source_commit,
            challenge=config["challenge"], process_id=desktop.pid, exit_code=exit_code)
        row["desktop"] = witness
        row["status"] = "PASS"
    except BaseException:
        row["failures"].append(traceback.format_exc())
    finally:
        if desktop is not None and desktop.poll() is None:
            desktop.kill()
            desktop.wait(timeout=20)
            row["failures"].append("Timed-out owned desktop was terminated; this is not accepted process-death evidence.")
        if capture is not None:
            try:
                support.record_capture_boundary(row, "end")
                capture.__exit__(None, None, None)
                row["audio"] = capture.evidence()
                support.require(capture.error is None and capture.packet_count >= 10
                    and capture.nonzero_packets >= 10 and capture.path.is_file(),
                    "Each actual native phase requires non-silent owned audio.")
            except BaseException:
                row["failures"].append(traceback.format_exc())
        if process is not None:
            try:
                row["nvda_shutdown"] = {}
                support.shutdown_owned_nvda(process, native, row["nvda_shutdown"])
            except BaseException:
                row["failures"].append(traceback.format_exc())
            finally:
                try:
                    stop_owned_process(process)
                except BaseException:
                    row["failures"].append(traceback.format_exc())
            try:
                all_events = support.read_events(events, complete=True)
                if not all_events or all_events[-1].get("kind") != "observer_stopped":
                    raise AssertionError("The owned NVDA observer did not finish normally.")
                validate_speech(row["desktop"], all_events, process.pid)
                row["transcript_sha256"] = sha256(events.read_bytes()).hexdigest()
            except BaseException:
                row["failures"].append(traceback.format_exc())
        if row["failures"]:
            row["status"] = "FAIL"
        write_json(directory / "phase.json", row)
    if row["status"] != "PASS":
        raise AssertionError("Ordinary native phase failed: " + phase)
    return row


def qualify(args):
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=False)
    args.nvda_root = args.nvda_root.resolve(strict=True)
    report = dict(status="FAIL", failures=[], source_commit=args.source_commit,
        ui_language=args.ui_language, mode="source", phases=[],
        application_build="NOT_RUN", application_install="NOT_RUN",
        physical_keyboard="NOT_RUN", physical_hearing="NOT_RUN", manual_listening="NOT_RUN",
        qualification_scope="ordinary native UI save, app process death, backup restore and owned NVDA",
        probe_sha256=sha256(Path(__file__).read_bytes()).hexdigest())
    profile = vault = secret = None
    try:
        support = native_source_identity(args.source_commit)
        receipt, runner_temp, executable = support.admit_owned_runtime(args.owned_source_receipt, args.source_commit)
        if args.nvda_root != executable.parent or args.source.resolve(strict=True) != ROOT:
            raise ValueError("Use the exact admitted source and official portable NVDA.")
        endpoint = support.selected_render_endpoint(receipt)
        if endpoint is None:
            raise ValueError("This native scenario requires the admitted WASAPI endpoint.")
        native = support.native_functions()
        support.require_no_nvda(native)
        report.update(support.application_identity("source", require_uninstalled=True))
        report.update(owned_source_runtime=receipt, selected_render_endpoint=endpoint,
                      owned_source_contract=True, source_override=str(ROOT),
                      owned_support_sha256=sha256((ROOT / "scripts/windows_nvda_reader_smoke.py").read_bytes()).hexdigest(),
                      research_support_sha256=sha256((ROOT / "tests/ui/native_nvda_research_smoke.py").read_bytes()).hexdigest(),
                      observer_sha256=sha256((ROOT / "tests/ui/nvda_capture_plugin.py").read_bytes()).hexdigest())
        with ExitStack() as stack:
            private = Path(stack.enter_context(TemporaryDirectory(prefix="res12-ordinary-", dir=runner_temp)))
            stack.enter_context(support.isolated_product_locations(private))
            report["profile_isolation"] = {key: os.environ[key] for key in ("APPDATA", "LOCALAPPDATA")}
            root = private / "Синтетичне відновлення"
            root.mkdir()
            config, profile, vault, secret = fixture(root)
            config.update(source_commit=args.source_commit, language=args.ui_language)
            saved = run_phase(args, config, "save-crash", support, receipt, endpoint, native)
            report["phases"].append(saved)
            snapshot = saved["desktop"]
            archive = Path(snapshot["backup_directory"])
            from carr_library.library_backup import verify_backup
            from carr_library.application import LibraryApp
            verify_backup(archive, snapshot["manifest_sha256"])
            if inventory(archive) != snapshot["archive_inventory"]:
                raise AssertionError("UI backup changed after abrupt application death.")
            # Inspect the uncleanly exited original before making it physically
            # unavailable. Only generated synthetic data is ever removed.
            original = LibraryApp(Path(config["original_root"]))
            evidence = original.evidence(config["workspace"], config["topic"])
            if next(row for row in evidence if row.evidence_id == config["evidence_id"]).note != SAVE_ALL:
                raise AssertionError("Abrupt death lost an acknowledged durable note.")
            shutil.rmtree(original.root)
            if original.root.exists():
                raise AssertionError("Original live library was not removed.")
            config.update(backup_directory=str(archive), manifest_sha256=snapshot["manifest_sha256"])
            restored = run_phase(args, config, "restore", support, receipt, endpoint, native)
            report["phases"].append(restored)
            if inventory(archive) != snapshot["archive_inventory"]:
                raise AssertionError("Ordinary recovery mutated its source archive.")
            recovered = Path(restored["desktop"]["restored_directory"])
            if any(secret.encode() in path.read_bytes() for path in recovered.rglob("*") if path.is_file()):
                raise AssertionError("A synthetic vault secret was copied into restored data.")
            if vault.get(profile.credential_ref, profile.credential_binding) != secret:
                raise AssertionError("Restoration modified the independent original vault entry.")
            report.update(original_root_removed=True, archive_unchanged=True,
                          exact_original_count=len(config["originals"]), vault_secret_not_exported=True,
                          original_vault_unchanged=True, status="PASS")
    except BaseException:
        report["failures"].append(traceback.format_exc())
    finally:
        if profile is not None and vault is not None:
            try:
                vault.delete(profile.credential_ref, profile.credential_binding)
                from carr_library.providers import ProviderError
                try:
                    vault.get(profile.credential_ref, profile.credential_binding)
                except ProviderError:
                    report["synthetic_vault_cleanup"] = "PASS"
                else:
                    raise AssertionError("Synthetic Windows credential was not deleted.")
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if report["failures"]:
            report["status"] = "FAIL"
        write_json(args.output / "result.json", report)
        print(json.dumps({"status": report["status"], "failures": report["failures"]}, ensure_ascii=False), flush=True)
    return 0 if report["status"] == "PASS" else 1


def validate_artifacts(directory, *, source_commit, language, run_id, run_attempt, runner_temp):
    """Independently reopen the original bounded files before CI admits a pass.

    This verifies the actual two-process, focus/speech and render receipts; a
    successful source test or a synthesized witness never substitutes for them.
    The prerequisite receipt is admitted against the signed runtime before the
    journey; its exact current run identity is checked again here.
    """
    def require(condition, message):
        if not condition:
            raise AssertionError(message)

    def read(path):
        return json.loads(path.read_text(encoding="utf-8-sig"))

    report = read(directory / "result.json")
    require(report["status"] == "PASS" and report["failures"] == [], "Ordinary native result did not pass.")
    require(report["source_commit"] == source_commit and report["ui_language"] == language,
            "Ordinary native evidence belongs to another source or locale.")
    require(report["mode"] == "source" and report["application_installed"] is False
            and report["source_uninstalled_required"] is True and report["owned_source_contract"] is True,
            "Actual uninstalled source mode is required.")
    require(Path(report["source_override"]).resolve() == ROOT, "Source origin changed.")
    for key in ("application_build", "application_install", "physical_keyboard", "physical_hearing", "manual_listening"):
        require(report[key] == "NOT_RUN", "This automated gate cannot claim physical or installed acceptance.")
    helpers = dict(probe_sha256=Path(__file__), owned_support_sha256=ROOT / "scripts/windows_nvda_reader_smoke.py",
                   research_support_sha256=ROOT / "tests/ui/native_nvda_research_smoke.py",
                   observer_sha256=ROOT / "tests/ui/nvda_capture_plugin.py")
    for key, path in helpers.items():
        require(report[key] == sha256(path.read_bytes()).hexdigest(), "Qualification or observer bytes changed: " + key)
    for path in report["profile_isolation"].values():
        require(Path(path).resolve().is_relative_to(Path(runner_temp).resolve()), "Product profile escaped owned scratch.")
    receipt = report["owned_source_runtime"]
    require(receipt["run_id"] == str(run_id) and receipt["run_attempt"] == str(run_attempt),
            "Signed prerequisite receipt belongs to another runner attempt.")
    selected = receipt["render_capture"]
    require(selected["schema"] == 1 and selected["backend"] == "wasapi-loopback", "Real WASAPI selection is required.")
    endpoint = selected["endpoint"]
    require(report["selected_render_endpoint"] == endpoint
            and endpoint["adapter_instance_id"] == receipt["audio_endpoint"]["device_ids"][0],
            "Audio endpoint is not bound to the admitted owned device.")
    require([p["phase"] for p in report["phases"]] == ["save-crash", "restore"], "Both actual desktop phases are required.")
    pids, challenges = set(), set()
    for row in report["phases"]:
        phase = row["phase"]
        child = directory / phase
        require(row == read(child / "phase.json"), "Embedded phase differs from its original evidence.")
        require(row["status"] == "PASS" and row["failures"] == [], "A desktop phase did not pass.")
        request, witness = read(child / "request.json"), read(child / "desktop.json")
        require(witness == row["desktop"], "Desktop witness differs from the original child file.")
        require(request["source_commit"] == source_commit and request["language"] == witness["ui_language"] == language,
                "Child request belongs to another source or locale.")
        require(re.fullmatch("[0-9a-f]{64}", request["challenge"]) is not None, "Missing independent phase challenge.")
        require(witness["product_pid"] not in pids and request["challenge"] not in challenges,
                "Process death must be followed by a fresh separately witnessed desktop.")
        pids.add(witness["product_pid"])
        challenges.add(request["challenge"])
        assert_phase_witness(witness, phase=phase, source=source_commit, challenge=request["challenge"],
                             process_id=row["product_pid"], exit_code=row["exit_code"])
        expected_routes = (["Back up all libraries"] if phase == "save-crash" else
                           ["Restore backup to a new folder", "Open existing library folder"])
        require([route["canonical"] for route in witness["menu_routes"]] == expected_routes,
                "An ordinary native menu route is missing.")
        require(all(route["native_id"] == route["highlighted_id"] for route in witness["menu_routes"]),
                "Native menu highlight did not identify the invoked product command.")
        expected_pickers = (["complete backup"] if phase == "save-crash" else
                            ["backup source", "restore destination", "explicit restored library"])
        require([picker["step"] for picker in witness["directory_pickers"]] == expected_pickers,
                "Real native folder selection is incomplete.")
        require(all(type(picker["hwnd"]) is int and picker["hwnd"] > 0 and picker["title"]
                    for picker in witness["directory_pickers"]), "A native folder picker has no actual window identity.")
        require(all(event.get("accepted", True) is True for event in witness["keyboard_events"]),
                "A recorded native key was refused.")
        for key in ("physical_keyboard", "manual_listening", "application_install"):
            require(witness[key] == "NOT_RUN", "Child cannot claim human or installed acceptance.")
        modules = witness["product_module_sha256"]
        require({"bootstrap", "carr_library.application", "carr_library.ui.desktop_app"}.issubset(modules),
                "Actual product module origins are incomplete.")
        for name, digest in modules.items():
            pieces = name.split(".")
            require(pieces[0] in ("bootstrap", "carr_library"), "Unexpected module namespace.")
            path = ROOT / ("bootstrap" if pieces[0] == "bootstrap" else "src/carr_library")
            path = path.joinpath(*pieces[1:])
            path = path / "__init__.py" if path.is_dir() else path.with_suffix(".py")
            require(sha256(path.read_bytes()).hexdigest() == digest, "Product source module changed: " + name)
        nvda, shutdown = row["nvda"], row["nvda_shutdown"]
        require(nvda["synth"] == "espeak" and nvda["configured_output_device"] == endpoint["endpoint_id"],
                "Actual eSpeak was not configured for the admitted endpoint.")
        require(request["nvda_pid"] == nvda["pid"] and nvda["pid"] != row["product_pid"],
                "NVDA must be owned separately from the desktop that dies.")
        require(shutdown["status"] == "PASS" and shutdown["forced_termination"] is False
                and shutdown["owned_pid"] == nvda["pid"] and shutdown["exit_code"] == 0,
                "Owned NVDA did not complete its normal shutdown.")
        transcript = child / "profile/resonance-speech.jsonl"
        require(Path(request["events_path"]).resolve() == transcript.resolve(), "Unexpected transcript path.")
        raw = transcript.read_bytes()
        require(raw.endswith(b"\n") and sha256(raw).hexdigest() == row["transcript_sha256"],
                "Original transcript is incomplete or changed.")
        events = [json.loads(line) for line in raw.splitlines()]
        require(events[-1]["kind"] == "observer_stopped"
                and events[-1]["configured_output_device"] == endpoint["endpoint_id"],
                "Observer did not complete on the admitted endpoint.")
        validate_speech(witness, events, nvda["pid"])
        audio = row["audio"]
        require(audio["status"] == "PASS" and audio["backend"] == "wasapi-loopback"
                and audio["actual_native"] == "WASAPI_CAPTURED" and audio["binding_status"] == "PASS",
                "Actual native bound render capture did not pass.")
        require(audio["selected_endpoint"] == audio["binding_before"] == audio["binding_after"] == endpoint
                and audio["endpoint_id"] == endpoint["endpoint_id"], "Capture endpoint binding changed.")
        require(audio["cleanup"] == "OWNED_RESOURCES_CLOSED" and audio["ended_by"] == "owner_stop"
                and audio["capture_error"] is None and audio["capture_errors"] == [], "Capture or cleanup failed.")
        require(audio["signal_packets"] >= 10 and audio["nonzero_samples"] > 0
                and audio["packet_count"] == len(audio["packets"]) >= 10
                and audio["nonzero_packets"] >= 10 and audio["captured_bytes"] > 0,
                "Each native phase requires actual non-silent render packets.")
        require(audio["physical_hearing"] == "NOT_RUN" and audio["speaker_or_process_identity"] == "NOT_ESTABLISHED",
                "Loopback packets cannot establish human hearing or per-speaker identity.")
        source_helpers = audio["source_helper_sha256"]
        require(set(source_helpers) == {"nvda_render_capture.py", "windows_render_endpoints.py", "windows_wasapi_capture.py"},
                "Render source helper identity is incomplete.")
        for name, digest in source_helpers.items():
            require(sha256((ROOT / "scripts" / name).read_bytes()).hexdigest() == digest, "Render helper changed.")
        wave = child / "synthetic-output.wav"
        require(wave.stat().st_size == audio["wav_bytes"]
                and sha256(wave.read_bytes()).hexdigest() == audio["wav_sha256"], "Actual waveform changed.")
    require(report["exact_original_count"] == 8 and report["synthetic_vault_cleanup"] == "PASS",
            "Complete originals or actual Windows credential cleanup are unproven.")
    for key in ("original_root_removed", "archive_unchanged", "vault_secret_not_exported", "original_vault_unchanged"):
        require(report[key] is True, "Recovery did not preserve its required boundary: " + key)
    return dict(status="PASS", source_commit=source_commit, language=language,
                actual_desktop_processes=2, actual_nvda_phases=2, source_only=True,
                manual_listening="NOT_RUN", physical_keyboard="NOT_RUN", installed_package="NOT_RUN")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", choices=("save-crash", "restore"))
    parser.add_argument("--verify-artifacts", action="store_true")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--nvda-root", type=Path)
    parser.add_argument("--owned-source-receipt", type=Path)
    parser.add_argument("--source-commit")
    parser.add_argument("--source", type=Path)
    parser.add_argument("--ui-language", choices=("en", "uk"), default="en")
    args = parser.parse_args()
    if args.verify_artifacts:
        if args.worker or not args.source_commit:
            parser.error("Artifact verification requires an exact source commit and no worker mode.")
        native_source_identity(args.source_commit)
        verified = validate_artifacts(args.output, source_commit=args.source_commit, language=args.ui_language,
            run_id=os.environ["GITHUB_RUN_ID"], run_attempt=os.environ["GITHUB_RUN_ATTEMPT"],
            runner_temp=os.environ["RUNNER_TEMP"])
        write_json(args.output / "verified.json", verified)
        print(json.dumps(verified), flush=True)
        return 0
    if args.worker:
        if args.config is None:
            parser.error("--worker requires its exact prepared --config")
        return run_worker(args.config, args.worker, args.output)
    if any(value is None for value in (args.nvda_root, args.owned_source_receipt, args.source_commit, args.source)):
        parser.error("The ordinary journey requires the complete owned source prerequisite identity.")
    return qualify(args)


if __name__ == "__main__":
    faulthandler.enable(all_threads=True)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
