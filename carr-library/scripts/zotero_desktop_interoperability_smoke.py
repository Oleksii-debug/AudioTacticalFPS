"""Real Zotero Desktop bibliography interchange in an isolated Windows profile.

The official signed runtime is extracted by the companion workflow. This uses
its shipped connector import and read-only local API exports, a real visible
desktop window, and its actual persisted SQLite database. No client plugin,
API authorization key, direct database write, personal profile, or cloud account
is used. Native Zotero keyboard usability and Microsoft Word are separate.
"""
from argparse import ArgumentParser
from contextlib import closing
import ctypes
from ctypes import wintypes
from hashlib import sha256
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import traceback
from urllib.parse import urlencode
from urllib.request import build_opener, ProxyHandler, Request

VERSION = "10.0.8"
TITLE = "Дослідження {залізниць} – source study"
PRIVATE = "PrivateNoteNeverInBibliography"
MAX_RESPONSE = 8 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def powershell(script, **values):
    environment = dict(os.environ)
    environment.update({key: str(value) for key, value in values.items()})
    result = subprocess.run(
        ["pwsh", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
        env=environment, capture_output=True, timeout=20, check=True,
        encoding="utf-8")
    return json.loads(result.stdout.lstrip("\ufeff")) if result.stdout.strip() else None


def zotero_processes():
    result = powershell(
        "$ErrorActionPreference='Stop'; "
        "@(Get-CimInstance Win32_Process -Filter \"Name='zotero.exe'\" | "
        "Select-Object ProcessId,ParentProcessId,ExecutablePath,CommandLine) | "
        "ConvertTo-Json -Compress")
    return result if isinstance(result, list) else [result] if result else []


def listeners(port):
    result = powershell(
        "$ErrorActionPreference='Stop'; "
        "@(Get-NetTCPConnection -LocalPort ([int]$env:RESONANCE_TEST_PORT) "
        "-State Listen -ErrorAction SilentlyContinue | "
        "Select-Object LocalAddress,LocalPort,OwningProcess) | ConvertTo-Json -Compress",
        RESONANCE_TEST_PORT=port)
    return result if isinstance(result, list) else [result] if result else []


def visible_windows(pid):
    user32 = ctypes.windll.user32
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    windows = []

    @callback_type
    def collect(handle, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(handle):
            length = user32.GetWindowTextLengthW(handle)
            title = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(handle, title, len(title))
            windows.append({"handle": int(handle), "title": title.value})
        return True

    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.EnumWindows(collect, 0)
    return windows


def command_arguments(command):
    require(isinstance(command, str) and 0 < len(command) <= 32768 and "\x00" not in command,
            "The owned process command line is absent or invalid.")
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    parse = shell32.CommandLineToArgvW
    parse.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    parse.restype = ctypes.POINTER(wintypes.LPWSTR)
    free = kernel32.LocalFree
    free.argtypes, free.restype = [ctypes.c_void_p], ctypes.c_void_p
    count = ctypes.c_int()
    values = parse(command, ctypes.byref(count))
    if not values:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        require(0 < count.value <= 256, "The owned process argument list is excessive.")
        return tuple(values[index] for index in range(count.value))
    finally:
        if free(ctypes.cast(values, ctypes.c_void_p)):
            raise ctypes.WinError(ctypes.get_last_error())


def exact_scope_arguments(command, executable, profile, data):
    arguments = command_arguments(command)
    require(Path(arguments[0]).resolve() == executable,
            "The admitted application command names a different executable.")
    require("contentproc" not in {value.lstrip("-/").casefold() for value in arguments},
            "A content subprocess cannot own the desktop API.")
    for flag, expected in (("-profile", profile), ("-datadir", data)):
        aliases = (flag, "-" + flag, "/" + flag[1:])
        matches = [index for index, value in enumerate(arguments) if value.casefold() in aliases]
        require(not any(value.lstrip("-/").casefold().startswith(flag[1:] + "=")
                        for value in arguments), "Inline scope options are not admitted.")
        require(len(matches) == 1 and matches[0] + 1 < len(arguments)
                and Path(arguments[matches[0] + 1]).resolve() == expected,
                "The admitted application does not name exactly the private " + flag + ".")
    return arguments


class BoundJobProcess:
    """Keep one authenticated job member's read-only handle across PID use."""
    def __init__(self, family, pid, executable):
        require(type(pid) is int and pid in family._process_ids(),
                "The API process is not a member of the private job.")
        self.family, self.pid, self.returncode = family, pid, None
        self._api = family._api
        self._handle = self._api.OpenProcess(0x00101000, False, pid)  # query + synchronize
        if not self._handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            belongs = wintypes.BOOL()
            if not self._api.IsProcessInJob(self._handle, family._job, ctypes.byref(belongs)):
                raise ctypes.WinError(ctypes.get_last_error())
            require(bool(belongs.value), "The opened API process is outside the private job.")
            process_id = self._api.GetProcessId
            process_id.argtypes, process_id.restype = [wintypes.HANDLE], wintypes.DWORD
            require(process_id(self._handle) == pid and self.poll() is None,
                    "The admitted process identity is no longer live.")
            query_image = self._api.QueryFullProcessImageNameW
            query_image.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                    ctypes.POINTER(wintypes.DWORD)]
            query_image.restype = wintypes.BOOL
            size = wintypes.DWORD(32768)
            image = ctypes.create_unicode_buffer(size.value)
            if not query_image(self._handle, 0, image, ctypes.byref(size)):
                raise ctypes.WinError(ctypes.get_last_error())
            require(Path(image.value).resolve() == executable,
                    "The retained process handle names a different executable.")
        except BaseException:
            self.release()
            raise

    def poll(self):
        if self.returncode is not None:
            return self.returncode
        require(self._handle is not None, "The admitted process handle was already released.")
        outcome = self._api.WaitForSingleObject(self._handle, 0)
        if outcome == 0x102:
            return None
        if outcome != 0:
            raise ctypes.WinError(ctypes.get_last_error())
        code = wintypes.DWORD()
        if not self._api.GetExitCodeProcess(self._handle, ctypes.byref(code)):
            raise ctypes.WinError(ctypes.get_last_error())
        self.returncode = int(code.value)
        return self.returncode

    def wait(self, timeout):
        outcome = self._api.WaitForSingleObject(self._handle, max(0, int(timeout * 1000)))
        if outcome == 0x102:
            raise TimeoutError("The authenticated application did not exit within its time limit.")
        if outcome != 0:
            raise ctypes.WinError(ctypes.get_last_error())
        return self.poll()

    def release(self):
        if self._handle is not None:
            if not self._api.CloseHandle(self._handle):
                raise ctypes.WinError(ctypes.get_last_error())
            self._handle = None


def close_owned(process, window):
    require(process.poll() is None, "Owned Zotero exited before its requested normal shutdown.")
    if window is not None:
        owner = wintypes.DWORD()
        get_owner = ctypes.windll.user32.GetWindowThreadProcessId
        get_owner.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        get_owner.restype = wintypes.DWORD
        require(bool(get_owner(window["handle"], ctypes.byref(owner)))
                and owner.value == process.pid,
                "The stored window no longer belongs to the owned Zotero process.")
        close = ctypes.windll.user32.PostMessageW
        close.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        close.restype = wintypes.BOOL
        require(bool(close(window["handle"], 0x0010, 0, 0)), "Owned Zotero window refused WM_CLOSE.")
        process.wait(timeout=30)
        require(process.returncode == 0, "Owned Zotero did not shut down normally.")
        return
    raise RuntimeError("Owned Zotero did not expose a window for normal shutdown.")


def configure(profile, data, port):
    profile.mkdir()
    data.mkdir()
    preferences = {
        "extensions.zotero.useDataDir": True,
        "extensions.zotero.dataDir": str(data),
        "extensions.zotero.firstRun2": False,
        "extensions.zotero.firstRunGuidance": False,
        "extensions.zotero.showPostUpgradeBanner": False,
        "extensions.zotero.httpServer.enabled": True,
        "extensions.zotero.httpServer.port": port,
        "extensions.zotero.httpServer.localAPI.enabled": True,
        "extensions.zotero.sync.autoSync": False,
        "extensions.zotero.sync.storage.enabled": False,
        "extensions.zotero.sync.storage.groups.enabled": False,
        "extensions.zotero.streaming.enabled": False,
        "extensions.zotero.automaticScraperUpdates": False,
        "extensions.zotero.reportTranslationFailure": False,
        "extensions.zotero.sync.reminder.setUp.enabled": False,
        "app.update.enabled": False,
        "app.update.auto": False,
        "datareporting.healthreport.uploadEnabled": False,
        "toolkit.telemetry.enabled": False,
    }
    text = "".join("user_pref(" + json.dumps(key) + ", " + json.dumps(value) + ");\n"
                   for key, value in sorted(preferences.items()))
    (profile / "user.js").write_text(text, encoding="utf-8")
    return digest(profile / "user.js")


class LocalDesktop:
    def __init__(self, executable, profile, data, port, log):
        self.executable, self.profile, self.data, self.port, self.log = executable, profile, data, port, log
        self.process = self.family = self.window = self.server_id = None
        self.lifecycle = []
        self.http = build_opener(ProxyHandler({}))

    def request(self, path, *, payload=None, content_type="text/plain"):
        require(path.startswith(("/api/", "/connector/import")), "Unexpected local endpoint.")
        self._live_endpoint()
        headers = {"User-Agent": "Resonance-Disposable-Desktop-Acceptance",
                   "Zotero-API-Version": "3", "Content-Type": content_type}
        if self.server_id and path.startswith("/api/"):
            headers["Zotero-Server-ID"] = self.server_id
        request = Request("http://127.0.0.1:" + str(self.port) + path,
                          data=payload.encode("utf-8") if payload is not None else None,
                          headers=headers, method="POST" if payload is not None else "GET")
        with self.http.open(request, timeout=30) as response:
            require(response.headers.get("X-Zotero-Version") == VERSION,
                    "Local endpoint did not identify the pinned Zotero Desktop.")
            if path.startswith("/api/"):
                identity = response.headers.get("Zotero-Server-ID")
                require(bool(identity) and (self.server_id is None or self.server_id == identity),
                        "The local Zotero database identity changed.")
                self.server_id = identity
            raw = response.read(MAX_RESPONSE + 1)
            require(len(raw) <= MAX_RESPONSE, "Local API response exceeded its bounded test budget.")
            return raw.decode("utf-8"), response.status

    def _live_endpoint(self):
        require(self.process is not None and self.process.poll() is None
                and self.family is not None and self.process.pid in self.family._process_ids(),
                "The authenticated desktop process is no longer live in its owned job.")
        endpoints = listeners(self.port)
        require(bool(endpoints)
                and all(row["OwningProcess"] == self.process.pid
                        and row["LocalAddress"] in ("127.0.0.1", "::1") for row in endpoints),
                "The desktop API listener no longer belongs exclusively to its admitted process.")
        return endpoints

    def start(self):
        from carr_library.audio.windows_job import JobProcess

        require(self.family is None and self.process is None, "The previous owned job is not closed.")
        require(not zotero_processes(), "An existing Zotero process will not be reused or stopped.")
        require(not listeners(self.port), "The private local test port is already in use.")
        self.window = None
        # The signed Gecko launcher normally hands off to a distinct browser
        # PID. This documented flag waits for that child without disabling the
        # launcher. The existing job owner contains descendants from creation.
        self.family = JobProcess(
            [str(self.executable), "-wait-for-browser", "-no-remote",
             "-profile", str(self.profile), "-datadir", str(self.data), "-ZoteroDebugText"],
            stdout=self.log, stderr=self.log)
        self.lifecycle.append({"stage": "launch", "launcher_pid": self.family.pid,
                               "arguments": self.family.args,
                               "owned_members": list(self.family._process_ids())})
        deadline = monotonic() + 75
        last_error = None
        while monotonic() < deadline:
            launcher_code = self.family.poll()
            members = self.family._process_ids()
            require(launcher_code in (None, 0),
                    "The owned Zotero launcher exited unsuccessfully: " + str(launcher_code))
            require(bool(members), "The entire owned Zotero family stopped before startup completed.")
            try:
                endpoints = listeners(self.port)
                if not endpoints:
                    sleep(0.25)
                    continue
                owners = {row["OwningProcess"] for row in endpoints}
                require(len(owners) == 1 and next(iter(owners)) in members
                        and all(row["LocalAddress"] in ("127.0.0.1", "::1") for row in endpoints),
                        "The local API is not exclusively owned on loopback by one job member.")
                pid = next(iter(owners))
                if self.process is None:
                    # Bind the native handle before inspecting a PID-based CIM
                    # snapshot; that retained object prevents accepting a
                    # recycled foreign PID between the identity observations.
                    candidate = BoundJobProcess(self.family, pid, self.executable)
                    try:
                        rows = [row for row in zotero_processes() if row["ProcessId"] == pid]
                        require(len(rows) == 1
                                and Path(rows[0]["ExecutablePath"]).resolve() == self.executable,
                                "The admitted application executable differs from the private release.")
                        arguments = exact_scope_arguments(rows[0]["CommandLine"], self.executable,
                                                          self.profile, self.data)
                    except BaseException:
                        candidate.release()
                        raise
                    self.process = candidate
                    self.lifecycle.append({"stage": "application_admitted",
                        "launcher_pid": self.family.pid, "application_pid": pid,
                        "launcher_exit_at_admission": launcher_code,
                        "distinct_launcher_pid": pid != self.family.pid,
                        "process": rows[0], "arguments": arguments,
                        "owned_members": list(members)})
                require(self.process.pid == pid, "The startup API moved to another process.")
                self._live_endpoint()
                windows = visible_windows(self.process.pid)
                self.window = next((row for row in windows if "zotero" in row["title"].casefold()), None)
                if self.window is None:
                    sleep(0.25)
                    continue
                bundled = {name: self.data / "translators" / name
                           for name in ("RIS.js", "CSL JSON.js", "BibTeX.js")}
                if not all(path.is_file() for path in bundled.values()):
                    sleep(0.25)
                    continue
                text, status = self.request("/api/users/0/items/top?format=json")
                require(status == 200 and isinstance(json.loads(text), list), "Desktop API is not ready.")
                return {"pid": self.process.pid, "launcher_pid": self.family.pid,
                        "launcher_exit_at_ready": self.family.poll(),
                        "owned_members": list(self.family._process_ids()),
                        "profile": str(self.profile), "executable": str(self.executable),
                        "window": self.window, "listeners": endpoints, "server_id": self.server_id,
                        "bundled_translators": {name: digest(path) for name, path in bundled.items()}}
            except (OSError, ValueError) as error:
                last_error = repr(error)
                sleep(0.25)
        raise TimeoutError("Zotero Desktop did not become ready: " + repr(last_error))

    def stop(self, *, normal=True):
        if self.family is None:
            require(self.process is None, "An admitted process handle lost its job owner.")
            return
        completed_normally = False
        family = self.family
        process = self.process
        try:
            if normal:
                require(process is not None, "No desktop application was admitted for normal shutdown.")
                close_owned(process, self.window)
                launcher_code = family.wait(timeout=30)
                require(launcher_code == 0, "The waiting Zotero launcher reported an application failure.")
                deadline = monotonic() + 15
                while (family._process_ids() or family._active_processes()) and monotonic() < deadline:
                    sleep(0.05)
                require(not family._process_ids() and family._active_processes() == 0,
                        "Owned Zotero descendants survived normal shutdown.")
                completed_normally = True
                self.lifecycle.append({"stage": "normal_shutdown", "application_pid": process.pid,
                    "application_exit": process.returncode, "launcher_pid": family.pid,
                    "launcher_exit": launcher_code, "owned_job_empty": True})
        finally:
            # close() is the reviewed exact-handle drain, never a substitute for
            # the normal-exit assertions above. It also owns startup failures.
            family.close()
            if process is not None:
                process.release()
            self.lifecycle.append({"stage": "job_closed", "launcher_pid": family.pid,
                                   "forced_cleanup": not completed_normally})
            self.family = self.process = self.window = None


def returned_metadata(payload, format):
    from carr_library.catalog.reference_exchange import preview_references
    hints = preview_references(payload.encode("utf-8"), format=format)
    require(len(hints) == 2 and all(h.titles == (TITLE,) for h in hints),
            "Desktop round-trip did not preserve the exact Unicode title.")
    require({h.editions for h in hints} == {("First",), ("Second",)},
            "Desktop round-trip did not preserve distinct editions.")
    require(all(h.volumes == ("II",) and h.languages == ("uk",)
                and h.authors == ("Олена",) and not h.metadata_verified for h in hints),
            "Desktop round-trip changed volume/language/author or promoted metadata approval.")
    return hints


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--zotero-executable", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = {"status": "FAIL", "scope": "real Zotero Desktop local import/export and persistence",
              "zotero_version": VERSION, "native_zotero_window": "NOT_RUN",
              "zotero_manual_keyboard": "NOT_RUN", "microsoft_word": "NOT_RUN",
              "checks": [], "formats": {}, "failures": []}
    client = None
    try:
        require(sys.platform == "win32", "This gate requires actual Windows.")
        import carr_library
        from carr_library.application import LibraryApp
        from carr_library.catalog.reference_exchange import preview_references
        installed = Path(carr_library.__file__).resolve().parent
        source = args.source_root.resolve()
        require(not installed.is_relative_to(source), "The installed wheel must not resolve into the checkout.")
        report["installed_origin"] = str(installed)
        report["application_commit"] = subprocess.check_output(
            ["git", "-C", str(source.parent), "rev-parse", "HEAD"], text=True).strip()
        report["source_sha256"] = {}
        for relative in ("application.py", "catalog/bibliography.py", "catalog/reference_exchange.py",
                         "catalog/bibliographic_metadata.py", "catalog/ris_preview.py",
                         "research/evidence_export.py", "audio/windows_job.py", "audio/cleanup.py"):
            require(digest(installed / relative) == digest(source / "src/carr_library" / relative),
                    "Installed source identity differs: " + relative)
            report["source_sha256"][relative] = digest(installed / relative)
        executable = args.zotero_executable.resolve()
        require(executable.is_file() and executable.name.casefold() == "zotero.exe",
                "The isolated official Zotero executable is absent.")
        report["zotero_executable_sha256"] = digest(executable)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reservation:
            reservation.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        profile, data = output / "owned-profile", output / "owned-data"
        report["initial_profile_sha256"] = configure(profile, data, port)
        with (output / "zotero-desktop.log").open("wb") as log:
            client = LocalDesktop(executable, profile, data, port, log)
            report["process_lifecycle"] = client.lifecycle
            report["runtime"] = client.start()
            report["native_zotero_window"] = "PASS"
            ris_header, _ = json.JSONDecoder().raw_decode(
                (data / "translators/RIS.js").read_text(encoding="utf-8-sig").lstrip())
            require(ris_header.get("displayOptions", {}).get("exportNotes") is True,
                    "The actual bundled Zotero RIS export must retain its default notes option.")
            report["ris_export_notes_default"] = True
            initial, _ = client.request("/api/users/0/items/top?format=json")
            initial_keys = {row["key"] for row in json.loads(initial)}
            imported_keys = set()
            keys_by_format = {}
            with TemporaryDirectory(prefix="resonance-desktop-interchange-") as work:
                library = LibraryApp(Path(work) / "library")
                workspace = library.create_workspace("Synthetic desktop interchange")
                collection = library.create_collection(workspace, "Selected editions")
                topic = library.create_topic(workspace, "Private research notes")
                sources = []
                for number, edition in enumerate(("First", "Second"), start=1):
                    raw = "Retained immutable synthetic source " + str(number) + "."
                    imported = library.add_text(workspace, TITLE, raw, authors=("Олена",),
                                                language="uk", edition=edition, volume="II",
                                                collections=(collection,))
                    require(imported["state"] == "complete", "Synthetic source import did not complete.")
                    sources.append((imported, raw.encode("utf-8")))
                library.add_text(workspace, "Excluded collection marker", "Unselected source.")
                other = library.create_workspace("Excluded workspace")
                library.add_text(other, "Excluded workspace marker", "Unselected source.")
                hits = library.search(workspace, "Retained", collection=collection)
                require(len(hits) == 2, "Two distinct edition source matches are required.")
                library.save_hit(workspace, topic, hits[0].ref, hits[0].revision, PRIVATE)
                evidence_before = library.evidence(workspace, topic)
                outline_before = library.export_outline(workspace, topic)
                for format in ("ris", "csl-json", "bibtex"):
                    payload = library.export_bibliography(workspace, collection=collection, format=format)
                    require(all(value not in payload for value in
                                (PRIVATE, "Excluded collection marker", "Excluded workspace marker")),
                            "The source export disclosed an unselected source or private research note.")
                    (output / ("resonance-export." + format)).write_text(payload, encoding="utf-8")
                    imported, status = client.request("/connector/import", payload=payload)
                    (output / ("desktop-import-" + format + ".json")).write_text(imported, encoding="utf-8")
                    require(status == 201, "Desktop connector import did not create real items.")
                    items = json.loads(imported)
                    require(isinstance(items, list) and len(items) == 2,
                            "The actual desktop must import exactly two selected editions.")
                    keys = {item["key"] for item in items}
                    require(len(keys) == 2 and not keys.intersection(initial_keys | imported_keys),
                            "Desktop import merged editions or reused an unrelated item.")
                    imported_keys.update(keys)
                    keys_by_format[format] = keys
                    return_format = "ris" if format == "bibtex" else "csl-json"
                    api_format = "ris" if return_format == "ris" else "csljson"
                    extension = ".ris" if return_format == "ris" else ".json"
                    exported, status = client.request("/api/users/0/items?" + urlencode({
                        "itemKey": ",".join(sorted(keys)), "format": api_format}))
                    require(status == 200, "The real desktop did not export its saved items.")
                    (output / ("desktop-returned-" + format + extension)).write_text(exported, encoding="utf-8")
                    returned_metadata(exported, return_format)
                    report["formats"][format] = {"status": "PASS", "keys": sorted(keys),
                                                  "returned_format": return_format,
                                                  "returned_preview": "PASS",
                                                  "source_approval": "UNCHANGED"}
                require(library.evidence(workspace, topic) == evidence_before
                        and library.export_outline(workspace, topic) == outline_before,
                        "Interchange changed saved source identities or private research notes.")
                require(all(library.assets.resolve(item["asset"]).read_bytes() == raw
                            for item, raw in sources), "Interchange changed retained source bytes.")
                report["checks"].extend(["all three formats through actual desktop",
                                         "private notes and unselected sources excluded",
                                         "retained source bytes and saved evidence unchanged"])
            client.stop()
            report["checks"].append("owned Zotero closed through its real native window")
            database = data / "zotero.sqlite"
            require(database.is_file(), "The private desktop database was not persisted.")
            with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
                rows = db.execute(
                    "SELECT i.key,v.value FROM items i "
                    "JOIN itemData d ON d.itemID=i.itemID "
                    "JOIN fields f ON f.fieldID=d.fieldID "
                    "JOIN itemDataValues v ON v.valueID=d.valueID "
                    "WHERE f.fieldName='title' AND i.key IN (" +
                    ",".join("?" for _ in imported_keys) + ")", tuple(sorted(imported_keys))).fetchall()
                require(dict(rows) == {key: TITLE for key in imported_keys},
                        "The real Zotero SQLite database did not persist the exact imported identities.")
            report["database_before_restart_sha256"] = digest(database)
            report["checks"].append("six real item keys and Unicode titles persisted in Zotero SQLite")
            first_server = client.server_id
            report["restarted_runtime"] = client.start()
            require(client.server_id == first_server, "Restart used a different desktop database.")
            returned, _ = client.request("/api/users/0/items?" + urlencode({
                "itemKey": ",".join(sorted(imported_keys)), "format": "json"}))
            require({row["key"] for row in json.loads(returned)} == imported_keys,
                    "Actual desktop restart did not recover all imported items.")
            persisted = []
            for format, keys in keys_by_format.items():
                return_format = "ris" if format == "bibtex" else "csl-json"
                api_format = "ris" if return_format == "ris" else "csljson"
                extension = ".ris" if return_format == "ris" else ".json"
                exported, status = client.request("/api/users/0/items?" + urlencode({
                    "itemKey": ",".join(sorted(keys)), "format": api_format}))
                require(status == 200, "Restarted desktop could not export its persisted metadata.")
                (output / ("desktop-returned-after-restart-" + format + extension)).write_text(
                    exported, encoding="utf-8")
                persisted.extend(returned_metadata(exported, return_format))
            require(len(persisted) == 6
                    and sum(h.editions == ("First",) for h in persisted) == 3
                    and sum(h.editions == ("Second",) for h in persisted) == 3,
                    "Restart lost one of the six persisted edition identities.")
            client.stop()
            report["database_sha256"] = digest(database)
            report["checks"].append("actual desktop restart recovered all six items and exact metadata")
            report["status"] = "PASS"
    except BaseException:
        report["failures"].append(traceback.format_exc())
    finally:
        if client is not None and client.family is not None:
            try:
                client.stop(normal=False)
            except BaseException:
                report["failures"].append(traceback.format_exc())
        if report["failures"]:
            report["status"] = "FAIL"
        (output / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                            encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
