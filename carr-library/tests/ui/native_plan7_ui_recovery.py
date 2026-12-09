"""Owned Windows Plan 7: real keyboard backup, application death and UI restore.

This source-only acceptance starts two separate production DesktopFrame processes
and one admitted portable NVDA. It kills only its own writer process after real
Ctrl+S, Save All and the ordinary backup UI have published durable synthetic data.
The fresh process uses the ordinary restore/checksum and Open library folder UI.
No application handler, worker, backup result, permission, speech or PCM is faked.
Initial workspace/focus and native picker paths are fixture anchors, explicitly
recorded. Physical power loss, real documents and human listening are NOT_RUN.
"""
from argparse import ArgumentParser
from contextlib import closing, contextmanager
import ctypes
from hashlib import sha256
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import traceback


SCHEMA = 1
APPLICATION_CRASH_EXIT_CODE = 73
QUOTE = "Railway libraries support academic research."
SOURCE = QUOTE + " Український оригінал залишається незмінним."
FIRST_NOTE = "Plan 7 note committed through Control S."
FINAL_NOTE = "Plan 7 final note committed through Save All."
REQUIRED_CHECKS = {
    "writer": {"Ctrl+S durably saved the typed note", "Save All durably saved the final note",
               "ordinary backup UI published the exact displayed checksum"},
    "recovery": {"native restore confirmation defaults to No", "Enter kept the landing library active",
                 "ordinary Open library folder selected the restored root",
                 "restored originals and database graph are exact", "restored assistant scope requires fresh review"},
}
REQUIRED_MODULES = ("bootstrap", "carr_library.application", "carr_library.ui.desktop_app",
                    "carr_library.library_backup")


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def speech_contains(text, required_parts):
    """Match observed words across native visual wraps, preserving raw evidence.

    NVDA introduces extra whitespace at wrapped lines. Only whitespace and case
    are folded; paths, punctuation, digits and every required word stay literal.
    """
    require(type(text) is str and required_parts and all(type(part) is str and part.strip()
            for part in required_parts), "Speech matching requires actual text and nonempty phrases")
    normalize = lambda value: " ".join(value.split()).casefold()
    observed = normalize(text)
    return all(normalize(part) in observed for part in required_parts)


def later_open_spoken_instruction(instruction, language):
    """Keep the complete instruction while accounting for observed UK quotes.

    The pinned Ukrainian NVDA voice omits the four guillemets around the two
    menu captions and leaves spaces in their places. This is specific to the
    later-open instruction, whose exact original line is checked in the UI.
    All words, ordering, comma and period remain required in actual speech.
    """
    require(language in ("en", "uk") and type(instruction) is str and instruction,
            "Expected the complete localized later-open instruction")
    if language == "uk":
        require(instruction.count("«") == instruction.count("»") == 2,
                "The Ukrainian instruction's quoted menu captions changed")
        return instruction.replace("«", " ").replace("»", " ")
    return instruction


def load_helper(name):
    path = Path(__file__).with_name(name + ".py")
    spec = importlib.util.spec_from_file_location("plan7_" + name, path)
    require(spec is not None and spec.loader is not None, "Missing acceptance helper: " + name)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def atomic_receipt(path, value):
    """Publish the handshake only after all bytes and their file are flushed."""
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def file_inventory(root):
    root = Path(root)
    return {path.relative_to(root).as_posix(): {"size": path.stat().st_size,
             "sha256": sha256(path.read_bytes()).hexdigest()}
            for path in sorted(root.rglob("*")) if path.is_file()}


def database_graph(root):
    """Observe semantic SQLite state, including every user table, without writes."""
    path = Path(root) / "library.sqlite"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)],
                "The actual library database failed integrity_check")
        require(not db.execute("PRAGMA foreign_key_check").fetchall(),
                "The actual library database failed foreign_key_check")
        names = [row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        result = {}
        for name in names:
            escaped = '"' + name.replace('"', '""') + '"'
            rows = db.execute("SELECT * FROM " + escaped).fetchall()
            encode = lambda value: {"blob": value.hex()} if isinstance(value, bytes) else value
            canonical = [json.dumps([encode(value) for value in row], ensure_ascii=False,
                                    separators=(",", ":")) for row in rows]
            result[name] = {"rows": len(rows), "sha256": sha256(
                "\n".join(sorted(canonical)).encode("utf-8")).hexdigest()}
    return result


def prepare_library(root):
    """Small actual saved research/reader/assistant fixture; no model claim."""
    from carr_library.application import LibraryApp
    from carr_library.assistant import AssistantService, Plan, Scope, Step
    from carr_library.reader.reading_desk import ReadingDesk
    from carr_library.reader.reading_state import ReadingState
    root = Path(root)
    library = LibraryApp(root / "original-library")
    workspace = library.create_workspace("NVDA synthetic library")
    topic = library.create_topic(workspace, "NVDA synthetic topic")
    imported = library.add_text(workspace, "NVDA source title", SOURCE,
                                authors=("NVDA synthetic author",), language="en")
    hit, = library.search(workspace, "Railway")
    evidence = library.save_hit(workspace, topic, hit.ref, hit.revision, "Initial saved note.")
    page = ReadingDesk(library, workspace, imported["edition"]).page(1)
    state = ReadingState(library.root)
    state.remember(page.location)
    bookmark = state.add_bookmark(page.location, "Plan 7 saved bilingual source")
    inputs, output = root / "old-approved-inputs", root / "old-approved-output"
    inputs.mkdir()
    output.mkdir()
    service = AssistantService(library)
    plan = Plan(Scope(workspace, (inputs,), output), (
        Step("library.search", {"query": "Railway"}),
        Step("library.extract", {"edition": imported["edition"], "name": "reading.txt"}),
    ))
    job = service.submit(plan)
    require(service.run(job).status == "complete", "Synthetic assistant fixture did not complete")
    service.store.control(job, "pause")
    fixture = {"root": str(library.root), "workspace": workspace, "topic": topic,
               "evidence": evidence, "asset": imported["asset"], "edition": imported["edition"],
               "source_sha256": sha256(library.assets.resolve(imported["asset"]).read_bytes()).hexdigest(),
               "assistant_job": job, "assistant_record_sha256": sha256(service.store.path(job).read_bytes()).hexdigest(),
               "old_inputs": str(inputs), "old_output": str(output), "bookmark": bookmark.id}
    return library, fixture


def verify_restored(library, fixture, expected_graph, expected_sidecars):
    from carr_library.assistant import AssistantService
    from carr_library.reader.reading_state import ReadingState
    require(Path(library.root).resolve() != Path(fixture["root"]).resolve(),
            "The recovery opened the old library")
    require(database_graph(library.root) == expected_graph, "Restored database rows differ")
    raw = library.assets.resolve(fixture["asset"]).read_bytes()
    require(sha256(raw).hexdigest() == fixture["source_sha256"], "Restored original bytes differ")
    row, = library.evidence(fixture["workspace"], fixture["topic"])
    require(row.evidence_id == fixture["evidence"] and row.note == FINAL_NOTE,
            "The restored note or its identity differs")
    for relative, expected in expected_sidecars.items():
        path = Path(library.root) / relative
        require(path.is_file() and sha256(path.read_bytes()).hexdigest() == expected,
                "Restored saved state differs: " + relative)
    bookmarks = ReadingState(library.root).bookmarks(fixture["workspace"], fixture["edition"])
    require(len(bookmarks) == 1 and bookmarks[0].id == fixture["bookmark"], "Saved bookmark differs")
    service = AssistantService(library)
    require(service.get(fixture["assistant_job"]).status == "attention",
            "Restored assistant did not require attention")
    try:
        service.resume(fixture["assistant_job"])
    except PermissionError as error:
        require("review and submit" in str(error), "Unexpected restored permission refusal")
    else:
        raise AssertionError("Restored assistant silently reused its old filesystem approval")
    require(sha256(service.store.path(fixture["assistant_job"]).read_bytes()).hexdigest()
            == fixture["assistant_record_sha256"], "Permission refusal rewrote the retained intent")
    return {"database_integrity": "ok", "foreign_keys": "ok", "exact_tables": len(expected_graph),
            "original_sha256": fixture["source_sha256"], "saved_note": FINAL_NOTE,
            "saved_state_files": sorted(expected_sidecars), "assistant_status": "attention",
            "old_scope_resume": "PermissionError; fresh review and submit required"}


def validate_phase(row, *, phase, source_commit, language, pid):
    require(type(row) is dict and row.get("schema") == SCHEMA, "Invalid child receipt schema")
    require(row.get("phase") == phase and row.get("source_commit") == source_commit
            and row.get("ui_language") == language and row.get("pid") == pid,
            "Child phase, source, language or owned process identity differs")
    expected = "READY_FOR_CRASH" if phase == "writer" else "PASS"
    require(row.get("status") == expected, "The native " + phase + " phase did not complete")
    require(REQUIRED_CHECKS[phase] <= set(row.get("checks", [])), "Required native phase checks are absent")
    require(row.get("ordinary_ui") is True, "The phase is not ordinary native UI evidence")
    require(row.get("speech_assertions") and all(item.get("sequences")
            and type(item.get("actual_text")) is list and item["actual_text"]
            and all(type(value) is str for value in item["actual_text"])
            and all(type(value) is int and value > 0 for value in item["sequences"])
            for item in row["speech_assertions"]), "Native phase lacks actual NVDA speech evidence")
    require(row.get("native_key_events") and row.get("menu_commands"), "Actual native menu/key evidence is absent")
    require(all(event.get("foreground_pid") == pid and event.get("wx_accepted") is True
                for event in row["native_key_events"]), "A native key was not admitted to the owned application")
    origins = row.get("module_origins", {})
    require(all(re.fullmatch("[0-9a-f]{64}", origins.get(name, "")) for name in REQUIRED_MODULES),
            "The native phase lacks loaded production source-module byte identities")
    return row


def validate_capture(evidence, endpoint, path):
    """Require the real capture adapter's identity, closed ownership and bytes."""
    require(evidence.get("status") == "PASS" and evidence.get("actual_native") == "WASAPI_CAPTURED"
            and evidence.get("cleanup") == "OWNED_RESOURCES_CLOSED"
            and evidence.get("ended_by") == "owner_stop" and evidence.get("binding_status") == "PASS",
            "Native capture identity, binding or cleanup did not pass")
    require(evidence.get("endpoint_id") == endpoint["endpoint_id"]
            and evidence.get("selected_endpoint") == endpoint
            and evidence.get("binding_before") == evidence.get("binding_after") == endpoint,
            "The actual capture did not retain the admitted endpoint topology")
    require(evidence.get("packet_count", 0) >= 10 and evidence.get("nonzero_packets", 0) >= 10
            and evidence.get("nonzero_samples", 0) > 0 and not evidence.get("capture_errors")
            and evidence.get("capture_error") is None,
            "The actual capture has missing signal evidence or reported failures")
    path = Path(path)
    require(path.is_file() and path.stat().st_size == evidence.get("wav_bytes")
            and sha256(path.read_bytes()).hexdigest() == evidence.get("wav_sha256"),
            "The actual recorded WAV bytes do not match their retained evidence")
    return True


def loaded_python_image():
    """The Windows image hosting Python, independent of the venv redirector."""
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    kernel.GetModuleFileNameW.restype = wintypes.DWORD
    buffer = ctypes.create_unicode_buffer(32768)
    count = kernel.GetModuleFileNameW(None, buffer, len(buffer))
    require(0 < count < len(buffer), "Cannot identify the actual loaded Python executable")
    return Path(buffer.value).resolve(strict=True)


class OwnedApplication:
    """Hold the real interpreter identity inside the exact launcher-owned job.

    Windows venv python.exe is a redirector: the production JobProcess owns its
    child interpreter, whose PID differs from the launcher's. A PID in a JSON
    receipt alone is not ownership evidence. Retain the exact native process
    handle, verify IsProcessInJob and executable identity, and observe that same
    handle through normal exit or the whole job's abrupt termination.
    """
    def __init__(self, process, startup, *, phase, source_commit, language):
        from ctypes import wintypes
        from carr_library.audio.windows_job import JobProcess
        require(isinstance(process, JobProcess) and process._job,
                "Application identity requires the production owned Windows job")
        require(startup.get("status") == "APPLICATION_STARTED" and startup.get("schema") == SCHEMA
                and startup.get("phase") == phase and startup.get("source_commit") == source_commit
                and startup.get("ui_language") == language,
                "Application startup phase or source identity differs")
        self.pid = startup.get("pid")
        require(type(self.pid) is int and 0 < self.pid <= 0xffffffff, "Invalid application PID")
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
        self.kernel.IsProcessInJob.restype = wintypes.BOOL
        self.kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self.kernel.WaitForSingleObject.restype = wintypes.DWORD
        self.kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        self.kernel.GetExitCodeProcess.restype = wintypes.BOOL
        self.kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
        self.kernel.TerminateProcess.restype = wintypes.BOOL
        self.kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD,
                                                         wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        self.kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel.CloseHandle.restype = wintypes.BOOL
        # No termination request is sent until the ownership/image checks below
        # complete. No process is selected again by PID at the crash boundary.
        self.handle = self.kernel.OpenProcess(0x00101001, False, self.pid)  # SYNCHRONIZE | QUERY_LIMITED_INFORMATION | TERMINATE
        require(bool(self.handle), "Cannot retain the actual application process identity")
        try:
            belongs = wintypes.BOOL()
            require(self.kernel.IsProcessInJob(self.handle, process._job, ctypes.byref(belongs)) and belongs.value,
                    "Reported application PID is not inside the exact owned launcher job")
            require(self.poll() is None, "Reported application was not live at identity admission")
            buffer, length = ctypes.create_unicode_buffer(32768), wintypes.DWORD(32768)
            require(self.kernel.QueryFullProcessImageNameW(self.handle, 0, buffer, ctypes.byref(length)),
                    "Cannot observe the actual owned application executable")
            image = Path(buffer.value).resolve(strict=True)
            require(image == loaded_python_image() == Path(startup["loaded_python_image"]).resolve(strict=True)
                    and Path(startup["logical_python_executable"]).resolve(strict=True) == Path(sys.executable).resolve(strict=True),
                    "The actual application interpreter differs from the selected source environment")
            self.observation = {"launcher_pid": process.pid, "application_pid": self.pid,
                "member_of_exact_owned_job": True, "live_on_admission": True,
                "loaded_python_image": str(image), "loaded_python_image_sha256": sha256(image.read_bytes()).hexdigest(),
                "logical_python_executable": str(Path(sys.executable).resolve(strict=True)),
                "identity_handle_retained": True}
        except BaseException:
            self.close()
            raise

    def poll(self):
        from ctypes import wintypes
        result = self.kernel.WaitForSingleObject(self.handle, 0)
        if result == 0x102:
            return None
        require(result == 0, "Cannot observe the exact application process exit")
        code = wintypes.DWORD()
        require(self.kernel.GetExitCodeProcess(self.handle, ctypes.byref(code)), "Cannot read the exact application exit code")
        return code.value

    def wait(self, timeout=15):
        result = self.kernel.WaitForSingleObject(self.handle, int(timeout * 1000))
        require(result == 0, "The exact owned application process did not exit within its bound")
        return self.poll()

    def terminate(self):
        require(self.handle and self.poll() is None,
                "The exact owned application was not live at abrupt termination")
        require(self.kernel.TerminateProcess(self.handle, APPLICATION_CRASH_EXIT_CODE),
                "Cannot abruptly terminate the exact retained application process")

    def close(self):
        if self.handle:
            require(self.kernel.CloseHandle(self.handle), "Could not release the retained application identity handle")
            self.handle = None


def validate_journey(writer, recovery, crash, *, source_commit, language):
    validate_phase(writer, phase="writer", source_commit=source_commit, language=language, pid=crash.get("pid"))
    validate_phase(recovery, phase="recovery", source_commit=source_commit, language=language, pid=recovery.get("pid"))
    require(type(writer["pid"]) is int and type(recovery["pid"]) is int
            and writer["pid"] > 0 and recovery["pid"] > 0 and writer["pid"] != recovery["pid"],
            "Application recovery did not use a distinct fresh process")
    require(crash.get("alive_before_termination") is True and crash.get("terminated_owned_family") is True
            and crash.get("exit_code") not in (None, 0) and crash.get("graceful_close_requested") is False
            and crash.get("writer_normal_exit_receipt") is False,
            "The required abrupt owned application death was not established")
    identity = crash.get("process_identity", {})
    require(identity.get("application_pid") == writer["pid"]
            and identity.get("launcher_pid") == crash.get("launcher_pid")
            and type(identity.get("launcher_pid")) is int and identity["launcher_pid"] > 0
            and identity.get("member_of_exact_owned_job") is True
            and identity.get("live_on_admission") is True and identity.get("identity_handle_retained") is True
            and re.fullmatch("[0-9a-f]{64}", identity.get("loaded_python_image_sha256", "")),
            "The actual application identity was not bound to its retained owned-job handle")
    require(writer.get("manifest_sha256") == recovery.get("manifest_sha256")
            and re.fullmatch("[0-9a-f]{64}", writer.get("manifest_sha256", "")),
            "Recovery did not use the separately retained original checksum")
    require(writer.get("backup_inventory") and writer.get("database_graph")
            and writer.get("backup_inventory") == recovery.get("backup_inventory")
            and writer.get("database_graph") == recovery.get("database_graph"),
            "Archive bytes or restored data changed across application death")
    require(recovery.get("optional_provider_route", {}).get("status") == "PASS",
            "The restored ordinary provider/permission route is incomplete")
    return {"status": "PASS", "writer_pid": writer["pid"], "recovery_pid": recovery["pid"],
            "crash_boundary": "whole owned DesktopFrame application process after durable ordinary UI backup",
            "manifest_sha256": writer["manifest_sha256"], "data_graph_tables": len(writer["database_graph"]),
            "physical_power_loss": "NOT_RUN", "human_listening": "NOT_RUN"}


class NativeDriver:
    """Real OS keys, production menus and passive owned-NVDA observations."""
    def __init__(self, wx, frame, events, nvda_pid, report, helper):
        self.wx, self.frame, self.events = wx, frame, Path(events)
        self.nvda_pid, self.report, self.helper = nvda_pid, report, helper
        self.simulator, self.marks = wx.UIActionSimulator(), {}
        from ctypes import wintypes
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.user.GetForegroundWindow.restype = wintypes.HWND
        self.user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        self.user.GetWindowTextW.restype = ctypes.c_int
        self.user.IsWindowVisible.argtypes = [wintypes.HWND]
        self.user.IsWindowVisible.restype = wintypes.BOOL
        self.readers = []

    def foreground(self):
        return int(self.user.GetForegroundWindow() or 0)

    def foreground_pid(self):
        from ctypes import wintypes
        value = wintypes.DWORD()
        self.user.GetWindowThreadProcessId(self.foreground(), ctypes.byref(value))
        return value.value

    def native_title(self, hwnd):
        buffer = ctypes.create_unicode_buffer(2048)
        self.user.GetWindowTextW(hwnd, buffer, len(buffer))
        return buffer.value

    def native_dialog(self, title):
        hwnd = self.foreground()
        return (hwnd if hwnd and self.foreground_pid() == os.getpid()
                and self.user.IsWindowVisible(hwnd) and self.native_title(hwnd) == title else None)

    def press(self, key, mods=0):
        pid = self.foreground_pid()
        require(pid == os.getpid(), "Refusing keyboard input outside the owned application")
        accepted = bool(self.simulator.Char(key, mods))
        self.report["native_key_events"].append({"key": key, "modifiers": mods,
            "foreground_hwnd": self.foreground(), "foreground_pid": pid, "wx_accepted": accepted})
        require(accepted, "Windows rejected the actual native key event")

    def type_ascii(self, text):
        raw = text.encode("ascii")
        pid = self.foreground_pid()
        require(pid == os.getpid(), "Refusing keyboard text outside the owned application")
        accepted = bool(self.simulator.Text(raw))
        self.report["native_key_events"].append({"text_length": len(raw),
            "foreground_hwnd": self.foreground(), "foreground_pid": pid, "wx_accepted": accepted})
        require(accepted, "Windows rejected native typed text")

    @staticmethod
    def wait(predicate, label, timeout=12):
        return predicate, label, timeout

    def pause(self, label):
        deadline = monotonic() + 0.18
        yield self.wait(lambda: monotonic() >= deadline, label, 2)

    def check(self, name, condition):
        require(condition, name)
        self.report["checks"].append(name)

    def mark(self, name):
        self.marks[name] = len(self.helper.read_events(self.events))

    def observed_focus(self, mark, control):
        # wx can receive focus before NVDA processes the accessibility event.
        # Ctrl+A sent in that interval cancels the queued focus announcement
        # without producing the separate selection speech this journey needs.
        rows = [row for row in self.helper.read_events(self.events)[self.marks[mark]:]
                if row.get("kind") == "focus"]
        if self.wx.Window.FindFocus() != control or not rows:
            return None
        row = rows[-1]
        if (row.get("pid") == self.nvda_pid and row.get("process_id") == os.getpid()
                and row.get("window_handle") == int(control.GetHandle())
                and row.get("role") == "EDITABLETEXT"
                and "FOCUSED" in row.get("states", [])
                and "INVISIBLE" not in row.get("states", [])):
            return row
        return None

    def spoken(self, mark, parts):
        rows = [row for row in self.helper.read_events(self.events)[self.marks[mark]:]
                if row.get("kind") == "synth_speech" and row.get("pid") == self.nvda_pid
                and row.get("focus", {}).get("process_id") == os.getpid()]
        text = " ".join(row.get("text", "") for row in rows)
        return speech_contains(text, parts), rows, text

    def speech(self, mark, parts, label):
        yield self.wait(lambda: self.spoken(mark, parts)[0], "NVDA speech: " + label, 15)
        _, rows, _ = self.spoken(mark, parts)
        self.report["speech_assertions"].append({"name": label, "required_text": parts,
            "sequences": [row.get("sequence", row.get("seq")) for row in rows],
            "actual_text": [row.get("text", "") for row in rows],
            "matching": "casefold and Unicode whitespace collapse only; raw events retained",
            "nvda_pid": self.nvda_pid, "application_pid": os.getpid()})

    def read_control(self, control, text, mark, label, *, required_parts=None):
        require(not control.IsEditable(), "Read-all evidence must use a real read-only control")
        # A caller must have navigated here; anchoring each read would hide focus defects.
        yield self.wait(lambda: self.wx.Window.FindFocus() == control, "native focus: " + label)
        self.mark(mark)
        value = control.GetValue()
        index = value.find(text)
        # A long bilingual result can precede its important restore instruction
        # with paths and several paragraphs. Navigate its real caret to the
        # unique complete line before say-all, using the existing immutable
        # native reader; no speech or source text is substituted.
        seek = (value != text and value.count(text) == 1 and index >= 0
                and (index == 0 or value[index - 1] == "\n"))
        reader = self.helper.NativeReadAll(self.wx, self.simulator, self.foreground,
            self.report["native_read_key_edges"], control, text, seek)
        self.readers.append(reader)
        try:
            yield self.wait(reader, "native NVDA read-all: " + label, 12)
            yield from self.speech(mark, [text] if required_parts is None else required_parts, label)
        finally:
            reader.close(suppress_errors=sys.exc_info()[0] is not None)

    def modal(self, title):
        matches = [window for window in self.wx.GetTopLevelWindows()
                   if isinstance(window, self.wx.Dialog) and window.IsShown()
                   and window.GetTitle() == title]
        require(len(matches) <= 1, "Ambiguous native dialog: " + title)
        return matches[0] if matches else None

    def activate_menu(self, command):
        if isinstance(command, str):
            binding = self.frame.keyboard_commands.bindings.get(command)
            require(binding is not None, "Unknown production menu command: " + command)
            item_id = binding.item.GetId()
        else:
            item_id = int(command)

        def find(menu, path):
            index = 0
            for item in menu.GetMenuItems():
                if item.IsSeparator() or not item.IsEnabled():
                    continue
                current = (*path, index)
                if item.GetId() == item_id:
                    return current
                if item.GetSubMenu() is not None:
                    found = find(item.GetSubMenu(), current)
                    if found is not None:
                        return found
                index += 1
            return None

        found = None
        for index in range(self.frame.menu_bar.GetMenuCount()):
            found = find(self.frame.menu_bar.GetMenu(index), (index,))
            if found is not None:
                break
        require(found is not None, "Production menu item is absent or disabled")
        self.report["menu_commands"].append({"command": command, "item_id": item_id,
                                             "native_keyboard_path": list(found)})
        self.press(self.wx.WXK_F10)
        yield from self.pause("activate native menu bar")
        self.press(self.wx.WXK_HOME)
        yield from self.pause("first native menu")
        for _ in range(found[0]):
            self.press(self.wx.WXK_RIGHT)
            yield from self.pause("next native top menu")
        self.press(self.wx.WXK_DOWN)
        yield from self.pause("open native menu")
        for depth, index in enumerate(found[1:]):
            self.press(self.wx.WXK_HOME)
            yield from self.pause("first native menu action")
            for _ in range(index):
                self.press(self.wx.WXK_DOWN)
                yield from self.pause("next native menu action")
            self.press(self.wx.WXK_RETURN if depth == len(found) - 2 else self.wx.WXK_RIGHT)
            yield from self.pause("activate production menu command")


@contextmanager
def anchored_directories(wx, selections, report):
    """Keep the real picker, native result and GetPath; anchor initial fixture path."""
    original = wx.DirDialog
    pending = list(selections)
    opened = []

    def factory(parent, message, *args, **kwargs):
        require(bool(pending), "Unexpected native directory picker")
        title, path = pending.pop(0)
        require(message == title, "Unexpected directory picker title: " + message)
        dialog = original(parent, message, *args, **kwargs)
        dialog.SetPath(str(path))
        opened.append(dialog)
        report["fixture_anchors"].append({"kind": "native-directory-initial-path", "title": title,
                                         "path": str(path), "show_modal_and_result": "original native"})
        return dialog

    wx.DirDialog = factory
    try:
        yield opened
        require(not pending, "An expected ordinary native directory picker was not opened")
    finally:
        wx.DirDialog = original


def read_only_text(wx, dialog):
    pending, matches = list(dialog.GetChildren()), []
    while pending:
        child = pending.pop()
        if isinstance(child, wx.TextCtrl) and not child.IsEditable():
            matches.append(child)
        pending.extend(child.GetChildren())
    require(len(matches) == 1, "Expected one real read-only result control")
    return matches[0]


def accept_directory(driver, opened, index, label):
    yield driver.wait(lambda: len(opened) > index and driver.foreground_pid() == os.getpid()
                      and driver.foreground() != driver.frame.GetHandle(), label)
    driver.press(driver.wx.WXK_RETURN)
    yield from driver.pause("accept native directory selection")


def writer_sequence(driver, library, config):
    wx, frame, report = driver.wx, driver.frame, driver.report
    fixture, root = config["fixture"], Path(config["root"])
    from carr_library.ui.backup_dialog_labels import backup_caption
    tr = lambda value: backup_caption(config["ui_language"], value)
    frame._open_workspace(fixture["workspace"], fixture["topic"])
    report["fixture_anchors"].append({"kind": "initial-saved-workspace-and-topic"})
    yield driver.wait(lambda: not frame.working and frame.evidence is not None
        and frame.evidence.displayed is not None
        and frame.evidence.displayed.evidence_id == fixture["evidence"], "initial saved evidence")
    frame._restore_note_focus()
    frame.evidence.note.SetFocus()
    report["fixture_anchors"].append({"kind": "initial-note-focus", "text_set_by_driver": False})
    yield driver.wait(lambda: wx.Window.FindFocus() == frame.evidence.note, "initial native note focus")
    for note, mods, check in ((FIRST_NOTE, wx.MOD_CONTROL, "Ctrl+S durably saved the typed note"),
                              (FINAL_NOTE, wx.MOD_CONTROL | wx.MOD_SHIFT, "Save All durably saved the final note")):
        driver.press(ord("A"), wx.MOD_CONTROL)
        driver.type_ascii(note)
        yield driver.wait(lambda: frame.evidence.note.GetValue() == note and frame.evidence._dirty(),
                          "native typed pending note")
        driver.press(ord("S"), mods)
        yield driver.wait(lambda: not frame.working and not frame.evidence._dirty()
            and not getattr(getattr(frame, "_save_coordinator", None), "busy", False)
            and library.evidence(fixture["workspace"], fixture["topic"])[0].note == note,
            check, 20)
        driver.check(check, True)
    parent = root / "backup-parent"
    parent.mkdir()
    capacity = tr("Complete-backup capacity")
    select_parent = tr("Choose a parent folder for a backup of libraries and retained import jobs")
    with anchored_directories(wx, [(select_parent, parent)], report) as opened:
        driver.mark("capacity")
        yield from driver.activate_menu("library.backup")
        yield driver.wait(lambda: driver.modal(capacity), "ordinary backup capacity dialog")
        dialog = driver.modal(capacity)
        driver.check("ordinary native backup capacity defaults to bounded profile", dialog.GetSelection() == 0)
        yield from driver.speech("capacity", [capacity], "backup capacity dialog")
        driver.press(wx.WXK_RETURN)
        yield from accept_directory(driver, opened, 0, "native backup folder picker")
        complete = tr("Backup complete")
        yield driver.wait(lambda: driver.modal(complete), "ordinary backup completion and checksum", 35)
        result = read_only_text(wx, driver.modal(complete))
        checksum, = re.findall(r"(?m)^[0-9a-f]{64}$", result.GetValue())
        folders = list(parent.glob("ResearchLibrary-backup-*"))
        require(len(folders) == 1, "Ordinary backup did not publish exactly one new folder")
        folder = folders[0]
        driver.check("ordinary backup UI published the exact displayed checksum",
                     sha256((folder / "manifest.json").read_bytes()).hexdigest() == checksum)
        yield from driver.read_control(result, tr("Keep this checksum separately; it is needed to verify a restore:"),
                                       "checksum", "displayed independent checksum instruction")
        driver.press(wx.WXK_ESCAPE)
        yield driver.wait(lambda: driver.modal(complete) is None and not frame.working, "backup result closes")
    manifest = json.loads((folder / "manifest.json").read_bytes())
    sidecars = {entry["path"]: entry["sha256"] for entry in manifest.get("sidecars", [])}
    report.update(manifest_sha256=checksum, backup_folder=str(folder), backup_inventory=file_inventory(folder),
                  database_graph=database_graph(library.root), expected_sidecars=sidecars)
    require(sha256(library.assets.resolve(fixture["asset"]).read_bytes()).hexdigest()
            == fixture["source_sha256"], "Native saves changed an original")
    report["module_origins"] = driver.helper.owned_source_support().module_origins(
        "source", required_modules=(*REQUIRED_MODULES, "carr_library.ui.backup_capacity"))
    report["status"] = "READY_FOR_CRASH"
    atomic_receipt(config["phase_receipt"], report)
    # Keep the actual GUI and executor alive. The coordinator must kill this
    # process; reaching this checkpoint does not request any normal shutdown.
    yield driver.wait(lambda: False, "coordinator-owned abrupt application termination", 45)


def recovery_sequence(driver, library, config):
    wx, frame, report = driver.wx, driver.frame, driver.report
    fixture, writer = config["fixture"], config["writer"]
    root, folder = Path(config["root"]), Path(writer["backup_folder"])
    from carr_library.ui.backup_dialog_labels import backup_caption
    from carr_library.ui.library_lifecycle_labels import library_text
    tr = lambda value: backup_caption(config["ui_language"], value)
    parent = root / "restore-parent"
    parent.mkdir()
    source_title = tr("Select the backup folder")
    target_title = tr("Choose a parent folder for the restored libraries")
    with anchored_directories(wx, [(source_title, folder), (target_title, parent)], report) as opened:
        yield from driver.activate_menu("library.restore_backup")
        yield from accept_directory(driver, opened, 0, "native backup source picker")
        verify = tr("Verify backup")
        yield driver.wait(lambda: driver.modal(verify), "ordinary restore checksum dialog")
        dialog = driver.modal(verify)
        pending, edits = list(dialog.GetChildren()), []
        while pending:
            child = pending.pop()
            if isinstance(child, wx.TextCtrl) and child.IsEditable():
                edits.append(child)
            pending.extend(child.GetChildren())
        require(len(edits) == 1, "Expected the actual native checksum text editor")
        editor = edits[0]
        yield driver.wait(lambda: wx.Window.FindFocus() == editor,
                          "native initial checksum editor focus")
        driver.mark("verify-checksum")
        driver.press(ord("A"), wx.MOD_CONTROL)
        driver.type_ascii(writer["manifest_sha256"])
        # TextEntryDialog.GetValue is the validator's accepted modal result.
        # Observe the actual live edit before Enter, then let the production
        # dialog transfer and verify that value through its ordinary handler.
        yield driver.wait(lambda: editor.GetValue() == writer["manifest_sha256"], "independently retained checksum typed")
        driver.press(wx.WXK_RETURN)
        driver.mark("restore-confirmation")
        yield from accept_directory(driver, opened, 1, "native fresh restore destination picker")
        complete = tr("Restore complete")
        yield driver.wait(lambda: driver.native_dialog(complete), "ordinary native restore confirmation", 35)
        provider = load_helper("native_plan7_provider_route")
        # Native TaskDialog push buttons can have ID 0. Bind the real focused
        # owned/visible/enabled button by its exact product caption instead of
        # assuming that its internal HWND control ID is the response value.
        yield driver.wait(lambda: provider.focused_native_button(tr("Open later"), 7) is not None,
                          "native initial Open later button focus")
        observation = provider.focused_native_button(tr("Open later"), 7)
        driver.check("native restore confirmation defaults to No", observation is not None)
        report["restore_confirmation_default"] = observation
        yield from driver.speech("restore-confirmation", [complete, tr("Open later")], "restore default-No choice")
        driver.press(wx.WXK_RETURN)
        yield driver.wait(lambda: driver.modal(complete), "declined automatic open result")
        driver.check("Enter kept the landing library active", frame.library is library)
        result = read_only_text(wx, driver.modal(complete))
        instruction = tr("You can open it later through Library, Open existing library folder.")
        require(result.GetValue().splitlines().count(instruction) == 1,
                "The complete localized later-open instruction is absent or ambiguous")
        spoken_instruction = later_open_spoken_instruction(instruction, config["ui_language"])
        report["later_open_instruction"] = {"exact_ui_line": instruction,
            "required_spoken_text": spoken_instruction,
            "quote_pronunciation": "UK guillemets omitted by pinned NVDA; all words and other punctuation retained"
                if config["ui_language"] == "uk" else "exact original instruction"}
        yield from driver.read_control(result, instruction, "open-later", "ordinary later-open instruction",
                                       required_parts=[spoken_instruction])
        folders = list(parent.glob("ResearchLibrary-restored-*"))
        require(len(folders) == 1, "Ordinary restore did not publish exactly one new root")
        restored = folders[0]
        driver.press(wx.WXK_ESCAPE)
        yield driver.wait(lambda: driver.modal(complete) is None and not frame.working, "restore result closes")
    title = library_text(frame, "Choose an existing research-library data folder")
    with anchored_directories(wx, [(title, restored)], report) as opened:
        yield from driver.activate_menu("library.open")
        yield from accept_directory(driver, opened, 0, "ordinary Open library folder picker")
        yield driver.wait(lambda: not frame.working and frame.library.root.resolve() == restored.resolve(),
                          "production restored-library validation and open", 25)
        driver.check("ordinary Open library folder selected the restored root", frame.library is not library)
    library = frame.library
    report["recovered_data"] = verify_restored(library, fixture, writer["database_graph"], writer["expected_sidecars"])
    driver.check("restored originals and database graph are exact", True)
    driver.check("restored assistant scope requires fresh review", True)
    report.update(manifest_sha256=writer["manifest_sha256"], backup_inventory=file_inventory(folder),
                  database_graph=database_graph(library.root))
    driver.check("ordinary restoration did not modify the source backup", report["backup_inventory"] == writer["backup_inventory"])
    driver.mark("restored-note-focus")
    frame._open_workspace(fixture["workspace"], fixture["topic"])
    report["fixture_anchors"].append({"kind": "restored-saved-workspace-and-topic"})
    yield driver.wait(lambda: not frame.working and frame.evidence is not None
        and frame.evidence.displayed is not None
        and frame.evidence.displayed.evidence_id == fixture["evidence"], "restored saved evidence loaded")
    frame._restore_note_focus()
    frame.evidence.note.SetFocus()
    report["fixture_anchors"].append({"kind": "restored-note-initial-focus", "text_set_by_driver": False})
    yield driver.wait(lambda: driver.observed_focus("restored-note-focus", frame.evidence.note),
                      "restored note focus")
    focus = driver.observed_focus("restored-note-focus", frame.evidence.note)
    require(focus is not None, "Owned NVDA note focus changed before selection")
    report["restored_note_focus"] = focus
    driver.mark("restored-note")
    driver.press(ord("A"), wx.MOD_CONTROL)
    yield from driver.speech("restored-note", [FINAL_NOTE], "actual restored saved note selection")
    driver.check("native restored note selection did not edit saved data", frame.evidence.note.GetValue() == FINAL_NOTE
                 and not frame.evidence._dirty())
    context = {"wx": wx, "frame": frame, "library": library, "language": config["ui_language"],
        "root": root, "output": Path(config["output"]), "report": report,
        "provider_fixture": config["provider_fixture"], "check": driver.check, "mark": driver.mark,
        "press": driver.press, "type_ascii": driver.type_ascii, "wait": driver.wait,
        "speech": driver.speech, "read_control": driver.read_control, "modal": driver.modal,
        "activate_menu": driver.activate_menu, "native_dialog": driver.native_dialog,
        "native_title": driver.native_title}
    yield from provider.exercise_provider_route(context)
    report["module_origins"] = driver.helper.owned_source_support().module_origins(
        "source", required_modules=(*REQUIRED_MODULES, "carr_library.providers"))
    report["status"] = "PASS"


def child_main(config_path):
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    helper = load_helper("native_nvda_research_smoke")
    support = helper.owned_source_support()
    receipt, _, _ = support.admit_owned_runtime(Path(config["owned_source_receipt"]), config["source_commit"])
    helper.bind_owned_imports(support, "source")
    require(config["parent_pid"] != os.getpid(), "Child application was not restarted")
    atomic_receipt(config["application_started_receipt"], {
        "schema": SCHEMA, "status": "APPLICATION_STARTED", "phase": config["phase"],
        "source_commit": config["source_commit"], "ui_language": config["ui_language"],
        "pid": os.getpid(), "loaded_python_image": str(loaded_python_image()),
        "logical_python_executable": str(Path(sys.executable).resolve(strict=True)),
    })
    import wx
    from carr_library.application import LibraryApp
    from carr_library.ui.desktop_app import DesktopFrame
    require(wx.Platform == "__WXMSW__", "Actual native Windows wx is required")
    report = {"schema": SCHEMA, "status": "FAIL", "phase": config["phase"], "pid": os.getpid(),
        "source_commit": config["source_commit"], "ui_language": config["ui_language"], "checks": [],
        "native_key_events": [], "native_read_key_edges": [], "menu_commands": [], "fixture_anchors": [],
        "speech_assertions": [], "ordinary_ui": True, "physical_power_loss": "NOT_RUN", "human_listening": "NOT_RUN"}
    failure = []

    class ProbeApp(wx.App):
        def OnExceptionInMainLoop(self):
            failure.append(traceback.format_exc())
            report.update(status="FAIL", error=failure[0])
            atomic_receipt(config["phase_receipt"], report)
            loop = self.GetMainLoop()
            if loop is not None:
                loop.ScheduleExit()
            return False

    gui = ProbeApp(False)
    root = Path(config["fixture"]["root"]) if config["phase"] == "writer" else Path(config["root"]) / "landing-library"
    library = LibraryApp(root)
    frame = DesktopFrame(library, ui_language=config["ui_language"])
    frame.SetSize((1180, 980))
    gui.SetTopWindow(frame)
    frame.Show()
    frame.Raise()
    driver = NativeDriver(wx, frame, config["events"], config["nvda_pid"], report, helper)
    sequence = (writer_sequence if config["phase"] == "writer" else recovery_sequence)(driver, library, config)
    state = {"pending": None, "timer": None}
    overall_deadline = monotonic() + (130 if config["phase"] == "writer" else 170)

    def tick():
        try:
            require(monotonic() < overall_deadline, "Native child phase exceeded its bounded lifetime")
            pending = state["pending"]
            if pending is not None:
                predicate, label, deadline = pending
                if not predicate():
                    require(monotonic() < deadline, "Timed out: " + label)
                    state["timer"] = wx.CallLater(120, tick)
                    return
            predicate, label, seconds = next(sequence)
            report["last_step"] = label
            state["pending"] = predicate, label, monotonic() + seconds
            state["timer"] = wx.CallLater(120, tick)
        except StopIteration:
            require(report["status"] == "PASS", "Native sequence ended without its acceptance result")
            frame.Close()
        except BaseException:
            failure.append(traceback.format_exc())
            # A native modal loop need not return merely because the outer
            # wx loop was asked to exit. Publish the primary failure first so
            # the coordinator can terminate its owned family and retain it.
            report.update(status="FAIL", error=failure[0])
            atomic_receipt(config["phase_receipt"], report)
            loop = gui.GetMainLoop()
            if loop is not None:
                loop.ScheduleExit()

    state["timer"] = wx.CallLater(350, tick)
    try:
        gui.MainLoop()
        if failure:
            report.update(status="FAIL", error=failure[0])
        require(report["status"] == "PASS", "Native child did not reach a normal completed recovery")
        report["module_origins"] = support.module_origins("source", required_modules=REQUIRED_MODULES)
    except BaseException:
        report.update(status="FAIL", error=report.get("error") or traceback.format_exc())
    finally:
        for reader in driver.readers:
            reader.close(suppress_errors=True)
        atomic_receipt(config["phase_receipt"], report)
        atomic_receipt(config["normal_exit_receipt"], {"pid": os.getpid(), "status": report["status"]})
    return 0 if report["status"] == "PASS" else 1


def wait_child(process, path, *, status, timeout):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        if path.is_file():
            row = json.loads(path.read_text(encoding="utf-8"))
            require(row.get("status") == status, "Native child failed: " + str(row.get("error", row.get("status"))))
            return row
        require(process.poll() is None, "Owned application exited before publishing native phase evidence")
        sleep(0.1)
    raise TimeoutError("Owned application phase did not publish bounded completion evidence")


def crash_writer(application, process, normal):
    crash = {"pid": application.pid, "launcher_pid": process.pid,
             "process_identity": application.observation,
             "alive_before_termination": application.poll() is None,
             "graceful_close_requested": False, "writer_normal_exit_receipt": normal.exists()}
    require(crash["alive_before_termination"] and not normal.exists(),
            "Writer had already exited; this is not an application crash")
    # A venv redirector can own another kill-on-close job. Retiring its launcher
    # first can end the real interpreter with exit zero. Kill and observe the
    # exact admitted application handle before draining the remaining family.
    application.terminate()
    crash["exit_code"] = application.wait(timeout=15)
    require(crash["exit_code"] == APPLICATION_CRASH_EXIT_CODE,
            "The exact application did not retain the requested abrupt exit code")
    process.terminate()
    process.wait(timeout=15)
    crash.update(launcher_exit_code=process.returncode, terminated_owned_family=True,
                 writer_normal_exit_receipt=normal.exists())
    return crash


def run(args, report):
    helper = load_helper("native_nvda_research_smoke")
    support = helper.owned_source_support()
    receipt, runner_temp, executable = support.admit_owned_runtime(args.owned_source_receipt, args.source_commit)
    require(args.source.resolve() == support.CHECKOUT.resolve(), "Source checkout identity differs")
    require(args.nvda_root.resolve() == executable.parent.resolve(), "NVDA directory differs from admitted owned runtime")
    helper.bind_owned_imports(support, "source")
    from carr_library.audio.capture_process import start_owned_process, stop_owned_process
    provider = load_helper("native_plan7_provider_route")
    native = support.native_functions()
    support.require_no_nvda(native)
    endpoint = support.selected_render_endpoint(receipt)
    require(endpoint is not None, "A selected actual Windows render endpoint is required")
    report.update(source_commit=args.source_commit, ui_language=args.ui_language, nvda_runtime=receipt,
                  selected_render_endpoint=endpoint, mode="source", phase_reports={})
    args.output.mkdir(parents=True, exist_ok=False)
    args._owned_output = True
    with TemporaryDirectory(prefix="plan7-ui-", dir=runner_temp) as temporary:
        root = Path(temporary)
        with support.isolated_product_locations(root):
            library, fixture = prepare_library(root)
            provider_fixture, nvda, events = None, None, None
            primary = None
            try:
                provider_fixture = provider.prepare_source_fixture(library, root)
                nvda, events, identity = helper.start_nvda(executable.parent, args.output / "profile",
                    args.output / "nvda.log", "espeak", output_device=endpoint["endpoint_id"], ui_language=args.ui_language)
                report["nvda"] = identity
                report["observer_sha256"] = sha256(Path(identity["observer_path"]).read_bytes()).hexdigest()
                report["nvda_profile_sha256"] = sha256((args.output / "profile/nvda.ini").read_bytes()).hexdigest()
                writer = None
                for phase in ("writer", "recovery"):
                    phase_path = args.output / (phase + ".json")
                    normal = root / (phase + "-normal-exit.json")
                    started_path = root / (phase + "-application-started.json")
                    config = {"phase": phase, "root": str(root), "output": str(args.output), "parent_pid": os.getpid(),
                        "source_commit": args.source_commit, "ui_language": args.ui_language,
                        "owned_source_receipt": str(args.owned_source_receipt.resolve()), "fixture": fixture,
                        "provider_fixture": provider_fixture, "phase_receipt": str(phase_path),
                        "application_started_receipt": str(started_path),
                        "normal_exit_receipt": str(normal), "events": str(events), "nvda_pid": nvda.pid, "writer": writer}
                    config_path = root / (phase + "-private-config.json")
                    atomic_receipt(config_path, config)
                    phase_audio = {"status": "FAIL"}
                    capture = support.create_render_capture(receipt, args.output / (phase + "-render.wav"))
                    process = application = None
                    with (args.output / (phase + "-stdout.log")).open("wb") as stdout, (
                            args.output / (phase + "-stderr.log")).open("wb") as stderr:
                        try:
                            with capture:
                                support.record_capture_boundary(phase_audio, "start")
                                process = start_owned_process([sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()),
                                    "--child-config", str(config_path)], cwd=str(support.CHECKOUT), stdout=stdout, stderr=stderr)
                                started = wait_child(process, started_path, status="APPLICATION_STARTED", timeout=25)
                                application = OwnedApplication(process, started, phase=phase,
                                    source_commit=args.source_commit, language=args.ui_language)
                                report["phase_reports"][phase] = {"receipt": phase_path.name, "pid": application.pid,
                                    "process_identity": application.observation, "audio": phase_audio}
                                row = wait_child(process, phase_path, status="READY_FOR_CRASH" if phase == "writer" else "PASS",
                                                 timeout=125 if phase == "writer" else 175)
                                validate_phase(row, phase=phase, source_commit=args.source_commit,
                                               language=args.ui_language, pid=application.pid)
                                if phase == "writer":
                                    writer = row
                                    report["application_crash"] = crash_writer(application, process, normal)
                                else:
                                    process.wait(timeout=15)
                                    require(application.wait() == process.returncode == 0 and normal.is_file(),
                                            "Recovery did not exit normally")
                                support.record_capture_boundary(phase_audio, "end")
                            phase_audio["capture"] = capture.evidence()
                            validate_capture(phase_audio["capture"], endpoint, capture.path)
                            require(capture.error is None and capture.packet_count >= 10 and capture.nonzero_packets >= 10
                                    and capture.path.is_file(), "Actual render capture is absent or silent")
                            phase_audio["status"] = "PASS"
                        finally:
                            try:
                                if process is not None:
                                    stop_owned_process(process)
                            finally:
                                if application is not None:
                                    application.close()
                    if phase == "writer":
                        # The old source and approved filesystem locations are
                        # absent before the fresh app attempts its ordinary restore.
                        Path(fixture["root"]).rename(root / "detached-original-library")
                        shutil.rmtree(fixture["old_inputs"])
                        shutil.rmtree(fixture["old_output"])
                report["journey"] = validate_journey(writer, row, report["application_crash"],
                    source_commit=args.source_commit, language=args.ui_language)
                report["status"] = "PASS"
            except BaseException as error:
                primary = error
                report.update(status="FAIL", error=traceback.format_exc())
            finally:
                cleanup_errors = []
                if nvda is not None:
                    try:
                        report["nvda_shutdown"] = {}
                        support.shutdown_owned_nvda(nvda, native, report["nvda_shutdown"])
                    except BaseException as error:
                        cleanup_errors.append(str(error))
                    finally:
                        try:
                            stop_owned_process(nvda)
                        except BaseException as error:
                            cleanup_errors.append(str(error))
                if events is not None and events.exists():
                    shutil.copyfile(events, args.output / "nvda-events.ndjson")
                    rows = helper.read_events(events)
                    try:
                        require(rows and all(item.get("pid") == nvda.pid for item in rows), "NVDA transcript identity differs")
                        require(rows[-1].get("kind") == "observer_stopped", "NVDA transcript lacks orderly observer closure")
                        report["nvda_event_count"] = len(rows)
                    except BaseException as error:
                        cleanup_errors.append(str(error))
                try:
                    provider.cleanup_source_fixture(provider_fixture)
                except BaseException as error:
                    cleanup_errors.append(str(error))
                if cleanup_errors:
                    report.update(status="FAIL", cleanup_errors=cleanup_errors)
                if primary is not None:
                    raise primary
                require(not cleanup_errors, "Owned native cleanup did not complete")


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--child-config", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--source-commit")
    parser.add_argument("--owned-source-receipt", type=Path)
    parser.add_argument("--nvda-root", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--ui-language", choices=("en", "uk"), default="en")
    args = parser.parse_args(argv)
    if args.child_config:
        return child_main(args.child_config)
    require(all((args.source, args.source_commit, args.owned_source_receipt, args.nvda_root, args.output)),
            "Exact source, admitted NVDA runtime, output and checkout are required")
    require(bool(re.fullmatch("[0-9a-f]{40}", args.source_commit)), "An exact source SHA is required")
    args.output = args.output.resolve()
    report = {"schema": SCHEMA, "status": "FAIL", "scope": "Plan 7 ordinary native recovery and optional provider route",
              "physical_power_loss": "NOT_RUN", "human_listening": "NOT_RUN"}
    try:
        run(args, report)
    except BaseException:
        report.setdefault("error", traceback.format_exc())
        report["status"] = "FAIL"
    finally:
        if getattr(args, "_owned_output", False):
            atomic_receipt(args.output / "report.json", report)
    if report["status"] != "PASS" and report.get("error"):
        # Failures concern this owned synthetic fixture. Keep the primary
        # Python stack readable in CI even when JSON artifact tails omit it;
        # never print private config/provider credential dictionaries.
        print(str(report["error"])[-10000:], file=sys.stderr, flush=True)
    print(json.dumps({key: report.get(key) for key in ("status", "scope", "source_commit", "ui_language")}, ensure_ascii=False))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    import faulthandler
    faulthandler.enable()
    raise SystemExit(main())
