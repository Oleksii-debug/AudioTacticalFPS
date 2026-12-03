"""Small application adapter for the unmodified upstream NVDA Robot harness."""
import ctypes
import importlib.util
from ctypes import wintypes
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from uuid import uuid4

from receipt import LIMITATIONS, validate_focus, validate_observation, validate_report


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND), ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]


class ResonanceNvda:
    ROBOT_LIBRARY_SCOPE = "SUITE"

    def __init__(self):
        self.project = Path(os.environ["RESONANCE_NVDA_PROJECT"]).resolve()
        self.output = Path(os.environ["RESONANCE_NVDA_RESULTS"]).resolve()
        self.source = os.environ["RESONANCE_NVDA_SOURCE_SHA"]
        self.app_python = Path(os.environ["RESONANCE_NVDA_APP_PYTHON"]).resolve()
        self.pins = json.loads((self.project / "tests/nvda/pins.json").read_text(encoding="utf-8"))
        self.report = {
            "schema": "resonance-nvda-announcements/1", "status": "FAIL",
            "source_sha": self.source, "nvda_version": self.pins["version"],
            "nvda_source": self.pins["source_commit"],
            "installer_sha256": self.pins["installer_sha256"],
            "scope": "Actual NVDA announcement text for real installed literature dialog controls",
            "capture": "Unmodified upstream SpeechSpySynthDriver; no acoustic output",
            "cases": [], **LIMITATIONS,
        }
        self.host = None
        self.fixture_pid = None
        self.nonce = None
        self.case = None
        self.streams = []

    def prepare_qualification(self):
        if sys.platform != "win32" or os.environ.get("RESONANCE_NVDA_DISPOSABLE") != "1":
            raise RuntimeError("Run only in the explicitly disposable Windows qualification job")
        if re.fullmatch(r"[0-9a-f]{40}", self.source) is None:
            raise AssertionError("Missing exact tested application source")
        self.output.mkdir(parents=True, exist_ok=True)
        helper_path = self.project / "scripts/windows_fixture_ownership.py"
        spec = importlib.util.spec_from_file_location("_nvda_owned_fixture", helper_path)
        self.process_owner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.process_owner)
        self.ownership, origins = self.process_owner.installed_owner(self.project)
        self.report["ownership_origins"] = origins
        self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        self.user32.GetForegroundWindow.restype = wintypes.HWND
        self.user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        self.user32.GetWindowThreadProcessId.restype = wintypes.DWORD
        self.user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]
        self.user32.GetGUIThreadInfo.restype = wintypes.BOOL
        self.user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        self.user32.GetAncestor.restype = wintypes.HWND
        for name in ("IsWindowVisible", "IsWindowEnabled", "SetForegroundWindow"):
            function = getattr(self.user32, name)
            function.argtypes = [wintypes.HWND]
            function.restype = wintypes.BOOL
        self.user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        self.user32.SendMessageW.restype = ctypes.c_ssize_t

    def _save(self):
        destination = self.output / "nvda-announcements.json"
        temporary = destination.with_suffix(".pending")
        temporary.write_text(json.dumps(self.report, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, destination)

    def _focus(self):
        foreground = int(self.user32.GetForegroundWindow() or 0)
        foreground_pid = wintypes.DWORD()
        thread = self.user32.GetWindowThreadProcessId(foreground, ctypes.byref(foreground_pid))
        info = GUITHREADINFO()
        info.cbSize = ctypes.sizeof(info)
        if not foreground or not thread or not self.user32.GetGUIThreadInfo(thread, ctypes.byref(info)):
            raise OSError("Cannot observe the actual foreground GUI thread")
        focus = int(info.hwndFocus or 0)
        focus_pid = wintypes.DWORD()
        if not focus or not self.user32.GetWindowThreadProcessId(focus, ctypes.byref(focus_pid)):
            raise OSError("Cannot observe the actual focused HWND")
        return {
            "foreground_hwnd": foreground, "foreground_pid": int(foreground_pid.value),
            "focus_hwnd": focus, "focus_pid": int(focus_pid.value),
            "focus_root": int(self.user32.GetAncestor(focus, 2) or 0),
            "visible": bool(self.user32.IsWindowVisible(focus)),
            "enabled": bool(self.user32.IsWindowEnabled(focus)),
        }

    @staticmethod
    def _server_identity():
        command = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$rows = @(Get-NetTCPConnection -LocalPort 8270 -State Listen)
if ($rows.Count -ne 1 -or $rows[0].LocalAddress -ne '127.0.0.1') { throw 'Unexpected NVDA RPC listener' }
$process = Get-Process -Id $rows[0].OwningProcess
$expected = Join-Path $env:ProgramFiles 'nvda\nvda.exe'
if (![string]::Equals($process.Path, $expected, [StringComparison]::OrdinalIgnoreCase)) { throw 'RPC owner is not the installed pinned NVDA' }
$item = Get-Item -LiteralPath $process.Path
$stream = [IO.File]::Open($process.Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
$hasher = $null
try {
  $hasher = [Security.Cryptography.SHA256]::Create()
  $digest = [BitConverter]::ToString($hasher.ComputeHash($stream)).Replace('-', '').ToLowerInvariant()
} finally {
  if ($null -ne $hasher) { $hasher.Dispose() }
  $stream.Dispose()
}
[ordered]@{
  pid = $process.Id; address = $rows[0].LocalAddress; port = 8270
  exe_path = $process.Path
  exe_sha256 = $digest
  product_version = $item.VersionInfo.ProductVersion
} | ConvertTo-Json -Compress
"""
        value = json.loads(subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            text=True, encoding="utf-8", timeout=30))
        if not re.match(r"^2026\.3\.2(?:[.\s-]|$)", value.get("product_version", "")):
            raise AssertionError("The running NVDA executable has an unexpected product version")
        return value

    def _wait_state(self, phase, seconds=20):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self.host.poll() is not None:
                raise RuntimeError("Native fixture exited before phase " + phase)
            if self.state_path.is_file():
                value = self.process_owner.read_state(self.state_path)
                if value.get("phase") == "failed":
                    raise RuntimeError(value.get("error", "Native fixture failed"))
                if value.get("phase") == phase:
                    self.fixture_pid = self.process_owner.admit_fixture_state(
                        self.host, value, nonce=self.nonce, expected_pid=self.fixture_pid)
                    return value
            time.sleep(0.05)
        raise TimeoutError("Native fixture did not reach phase " + phase)

    def _wait_focus(self, root, control, seconds=8):
        deadline = time.monotonic() + seconds
        last = None
        while time.monotonic() < deadline:
            try:
                self.process_owner.require_live_member(self.host, self.fixture_pid)
                last = self._focus()
                validate_focus(last, pid=self.fixture_pid, root=root, control=control)
                return last
            except (AssertionError, OSError):
                time.sleep(0.05)
        raise AssertionError("Native focus was not established: " + repr(last))

    def _observe(self, step, key):
        from NvdaLib import getSpyLib
        spy = getSpyLib()
        identity = self.case["identity"]
        dialog = identity["dialog_hwnd"]
        check, choice = identity["check_hwnd"], identity["choice_hwnd"]
        before_control = choice if step == "shift_tab" else check
        spy.wait_for_speech_to_finish()
        before = self._wait_focus(dialog, before_control)
        start = spy.get_next_speech_index()
        spy.emulateKeyPress(key)
        if step == "escape_owner":
            self._wait_state("returned")
            self._wait_focus(identity["frame_hwnd"], identity["owner_hwnd"])
        else:
            self._wait_focus(dialog, choice if step == "tab_choice" else check)
        spy.wait_for_speech_to_finish(speechStartedIndex=start)
        after = self._focus()
        row = {
            "step": step, "gesture": key, "before": before, "after": after,
            "speech_start": start, "speech_end": spy.get_next_speech_index(),
            "speech": spy.get_speech_at_index_until_now(start),
        }
        if step in ("toggle_off", "toggle_on"):
            row["native_check_state"] = int(self.user32.SendMessageW(check, 0x00F0, 0, 0))
        self.case["observations"].append(row)
        self._save()
        validate_observation(row, identity, self.case["language"])

    def qualify_literature_dialog(self, language):
        if language not in ("en", "uk") or self.host is not None:
            raise AssertionError("Unexpected qualification lifecycle")
        directory = self.output / ("fixture-" + language)
        directory.mkdir(exist_ok=False)
        self.state_path, self.stop_path = directory / "state.json", directory / "stop"
        self.streams = [
            (directory / "stdout.txt").open("wb"),
            (directory / "stderr.txt").open("wb"),
        ]
        self.case = {"language": language, "status": "FAIL", "observations": [],
                     "nvda_server": self._server_identity()}
        self.report["cases"].append(self.case)
        self.fixture_pid = None
        self.nonce = uuid4().hex
        self.host = self.ownership.start_owned_process(
            [str(self.app_python), "-I", "-B", "-X", "utf8",
             str(self.project / "tests/nvda/fixture_host.py"),
             "--project", str(self.project), "--state", str(self.state_path),
             "--stop", str(self.stop_path), "--language", language, "--nonce", self.nonce],
            stdout=self.streams[0], stderr=self.streams[1])
        self.case["launcher_pid"] = int(self.host.pid)
        state = self._wait_state("ready")
        self.case["identity"] = {key: state[key] for key in
            ("pid", "nonce", "dialog_hwnd", "frame_hwnd", "owner_hwnd", "check_hwnd", "choice_hwnd", "owner_name")}
        self.case["fixture_job_membership"] = True
        self.case["installed_origins"] = state["installed_origins"]
        self.case["fixture_sha256"] = state["fixture_sha256"]
        self.case["app_python"] = state["python"]
        self.case["wx_version"] = state["wx_version"]
        if state.get("initial_check_state") is not True:
            raise AssertionError("The existing literature fixture did not start checked")
        dialog = state["dialog_hwnd"]
        if int(self.user32.GetForegroundWindow() or 0) != dialog:
            self.user32.SetForegroundWindow(dialog)
        self._wait_focus(dialog, state["check_hwnd"])
        for step, gesture in (
            ("report_check", "NVDA+tab"),
            ("toggle_off", "space"),
            ("toggle_on", "space"),
            ("tab_choice", "tab"),
            ("shift_tab", "shift+tab"),
            ("escape_owner", "escape"),
        ):
            self._observe(step, gesture)
        self.case["status"] = "PASS"

    def stop_qualification_case(self):
        from robot.libraries.BuiltIn import BuiltIn
        errors = []
        try:
            if self.host is not None:
                self.stop_path.touch()
                try:
                    code = self.host.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    self.ownership.stop_owned_process(self.host)
                    raise AssertionError("Owned fixture needed forced termination")
                self.case["fixture_launcher_exit"] = code
                if code != 0:
                    raise AssertionError("Owned fixture launcher exited with code " + str(code))
                if self.fixture_pid is not None:
                    actual = self.process_owner.completed_member_exit(self.host, self.fixture_pid)
                    self.case["fixture_exit"] = actual
                    if actual != 0:
                        raise AssertionError("Admitted fixture exited with code " + str(actual))
        except Exception as error:
            errors.append(str(error))
        finally:
            if self.host is not None:
                # The existing synchronous owner retains every process handle
                # and these logs until the complete Job is confirmed quiet.
                self.ownership.stop_owned_process(self.host)
                self.case["fixture_job_cleanup"] = "CONFIRMED"
                self.host = None
            self.fixture_pid = None
            for stream in self.streams:
                stream.close()
            self.streams = []
            try:
                BuiltIn().get_library_instance("NvdaLib").quit_NVDA()
            except Exception as error:
                errors.append("NVDA teardown: " + str(error))
        if self.case is not None:
            if BuiltIn().get_variable_value("${TEST STATUS}") != "PASS" or errors:
                self.case["status"] = "FAIL"
            if errors:
                self.case["cleanup_errors"] = errors
        self._save()
        self.case = None
        if errors:
            raise AssertionError("; ".join(errors))

    def finish_qualification(self):
        from robot.libraries.BuiltIn import BuiltIn
        try:
            if BuiltIn().get_variable_value("${SUITE STATUS}") != "PASS":
                raise AssertionError("The actual NVDA Robot suite did not pass")
            self.report["status"] = "PASS"
            validate_report(self.report, self.source)
        except Exception as error:
            self.report["status"] = "FAIL"
            self.report["error"] = str(error)
            raise
        finally:
            self._save()
