#!/usr/bin/env python3
"""Exercise the standard RIS bridge against a disposable, real Zotero process.

This qualification helper never opens an existing profile, signs in, or writes to
the user's library.  It imports through Zotero's supported Connector endpoint and
reads the actual local API/export translators.  It does not imitate a translator
or count the product's own format parser as external interoperability evidence.

On Linux run with a display (``xvfb-run -a ...`` in CI) or MOZ_HEADLESS support.
The official portable Zotero directory must remain intact beside its executable.
"""

from __future__ import annotations

import argparse
import configparser
import contextlib
import hashlib
import json
import os
from pathlib import Path
import platform
import signal
import socket
import subprocess
import sys
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request
import uuid


EXPECTED_VERSION = "10.0.10"
MAX_RESPONSE_BYTES = 16 * 1024 * 1024
MAX_ITEMS = 200


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def identity(executable: Path) -> dict[str, Any]:
    candidates = (
        executable.parent / "app" / "application.ini",
        executable.parent / "application.ini",
        executable.parent.parent / "Resources" / "application.ini",
    )
    ini = next((path for path in candidates if path.is_file()), None)
    if ini is None:
        raise RuntimeError("No application.ini beside the supplied Zotero executable")
    config = configparser.ConfigParser(interpolation=None)
    config.read(ini, encoding="utf-8")
    application = dict(config["App"])
    if application.get("name") != "Zotero" or application.get("version") != EXPECTED_VERSION:
        raise RuntimeError(f"This qualification requires Zotero {EXPECTED_VERSION}: {application}")
    paths = [executable, ini]
    for relative in ("zotero-bin", "app/omni.ja", "omni.ja", "xul.dll", "libxul.so"):
        path = executable.parent / relative
        if path.is_file() and path not in paths:
            paths.append(path)
    return {
        "application": application,
        "executable": str(executable),
        "files": [
            {"path": str(path), "bytes": path.stat().st_size, "sha256": sha256(path)}
            for path in paths
        ],
    }


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str,
                         headers: Any, newurl: str) -> None:
        raise RuntimeError(f"Unexpected redirect from disposable local Zotero: HTTP {code}")


class LocalAPI:
    def __init__(self, port: int, events: list[dict[str, Any]]) -> None:
        self.base = f"http://127.0.0.1:{port}"
        self.server_id: str | None = None
        self.events = events
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(self, path: str, *, data: bytes | None = None,
                content_type: str = "application/json", record: bool = True,
                timeout: float = 30) -> tuple[bytes, dict[str, str]]:
        if not path.startswith("/") or path.startswith("//"):
            raise ValueError("Only paths on the disposable loopback instance are accepted")
        headers = {
            "User-Agent": "Resonance-Zotero-Qualification/1",
            "Zotero-API-Version": "3",
            "Zotero-Allowed-Request": "1",
        }
        if self.server_id and path.startswith("/api/"):
            headers["Zotero-Server-ID"] = self.server_id
        if data is not None:
            headers["Content-Type"] = content_type
        request = urllib.request.Request(self.base + path, data=data, headers=headers)
        status = 0
        started = time.monotonic()
        try:
            with self.opener.open(request, timeout=timeout) as response:
                status = response.status
                response_headers = {key.lower(): value for key, value in response.headers.items()}
                body = response.read(MAX_RESPONSE_BYTES + 1)
            if len(body) > MAX_RESPONSE_BYTES:
                raise RuntimeError("Zotero response exceeded qualification size limit")
            if not 200 <= status < 300:
                raise RuntimeError(f"Zotero returned HTTP {status} for {path}")
        except urllib.error.HTTPError as error:
            status = error.code
            detail = error.read(2048).decode("utf-8", errors="replace")
            if record:
                self.events.append({"method": request.get_method(), "path": path,
                                    "status": status, "error": detail})
            raise RuntimeError(f"Zotero returned HTTP {status} for {path}: {detail}") from error
        except (OSError, RuntimeError) as error:
            if record:
                self.events.append({"method": request.get_method(), "path": path,
                                    "status": status, "error": str(error),
                                    "elapsed_seconds": round(time.monotonic() - started, 3)})
            raise
        if record:
            self.events.append({
                "method": request.get_method(), "path": path, "status": status,
                "elapsed_seconds": round(time.monotonic() - started, 3),
                "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest(),
                "headers": {key: value for key, value in response_headers.items()
                            if key.startswith(("zotero-", "x-zotero-")) or key in (
                                "content-type", "total-results", "last-modified-version")},
            })
        return body, response_headers

    def json(self, path: str, **kwargs: Any) -> Any:
        body, _ = self.request(path, **kwargs)
        return json.loads(body)


class OwnedProcess:
    def __init__(self, executable: Path, profile: Path, data: Path,
                 output: Path, phase: str, proof: dict[str, Any]) -> None:
        self.command = [str(executable), "-no-remote", "-profile", str(profile),
                        "-datadir", str(data), "-ZoteroDebugText", "-skip-feed-updates"]
        if os.name == "nt":
            self.command.append("--wait-for-browser")
        env = os.environ.copy()
        env.update({"MOZ_NO_REMOTE": "1", "NO_EM_RESTART": "1"})
        temporary = profile.parent / "temp"
        temporary.mkdir(exist_ok=True)
        # Zotero unpacks bundled translators into its OS temporary directory.
        # Concurrent disposable profiles need separate temporary directories too.
        env.update({"TMPDIR": str(temporary), "TEMP": str(temporary), "TMP": str(temporary)})
        if sys.platform.startswith("linux") and not env.get("DISPLAY") and not env.get("WAYLAND_DISPLAY"):
            env["MOZ_HEADLESS"] = "1"
        self.log_path = output / f"zotero-{phase}.log"
        self.log = self.log_path.open("wb")
        self.observation: dict[str, Any] = {
            "phase": phase, "command": self.command,
            "headless": env.get("MOZ_HEADLESS") == "1",
        }
        proof["processes"].append(self.observation)
        try:
            self.process = subprocess.Popen(
                self.command, cwd=executable.parent, env=env,
                stdin=subprocess.DEVNULL, stdout=self.log, stderr=subprocess.STDOUT,
                start_new_session=os.name != "nt",
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
            )
        except BaseException:
            self.log.close()
            raise
        self.observation["pid"] = self.process.pid

    def wait_ready(self, api: LocalAPI, timeout: float) -> None:
        deadline = time.monotonic() + timeout
        last_error = "Zotero has not opened its local API"
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(f"Owned Zotero exited before readiness: {self.process.returncode}")
            # Zotero 10 exposes /api/ before its creator cache is ready.  Asking
            # that API to load items during startup can poison the library load
            # promise.  Its own debug event is emitted after core initialization;
            # wait for the real event before making any local API requests.
            if b'Triggering "zotero-loaded" event' not in self.log_path.read_bytes():
                time.sleep(0.1)
                continue
            self.observation["native_initialization_event_observed"] = True
            try:
                _, headers = api.request("/api/", record=False, timeout=2)
                current_id = headers.get("zotero-server-id")
                if not current_id:
                    raise RuntimeError("Zotero API did not identify its database")
                version = headers.get("x-zotero-version")
                if version != EXPECTED_VERSION:
                    raise RuntimeError(f"Native API version {version!r} is not {EXPECTED_VERSION}")
                if api.server_id and current_id != api.server_id:
                    raise RuntimeError("Reopened API belongs to a different Zotero database")
                api.server_id = current_id
                # The local API starts before the library tree is necessarily
                # ready.  The normal Connector's target query is the readiness
                # check for an import; merely finding a listening port is not.
                target = api.json("/connector/getSelectedCollection", data=b"{}",
                                  record=False, timeout=2)
                if not target.get("libraryEditable") or not target.get("editable"):
                    raise RuntimeError("Zotero's selected import target is not ready")
                api.request("/api/")
                api.request("/connector/ping")
                api.json("/connector/getSelectedCollection", data=b"{}")
                # This supported Connector query awaits Zotero's translator
                # cache.  A freshly opened API can otherwise precede that cache.
                translators = api.json("/connector/getTranslators", data=b"{}", timeout=60)
                required = {"RIS", "CSL JSON", "BibTeX"}
                selected = [translator for translator in translators
                            if translator.get("label") in required]
                if {translator["label"] for translator in selected} != required:
                    raise RuntimeError("The native RIS/CSL JSON/BibTeX translators are not all available")
                self.observation["ready"] = True
                self.observation["server_id"] = current_id
                self.observation["api_application_version"] = version
                self.observation["import_target"] = target
                self.observation["translators"] = selected
                return
            except (OSError, RuntimeError) as error:
                last_error = str(error)
                time.sleep(0.25)
        raise RuntimeError(f"Zotero startup timed out: {last_error}")

    def group_running(self) -> bool:
        if sys.platform.startswith("linux"):
            # Ignore exited children awaiting reaping, but require every live
            # process in our own group to stop before reopening the database.
            for entry in Path("/proc").iterdir():
                if not entry.name.isdecimal():
                    continue
                try:
                    stat = (entry / "stat").read_text()
                    fields = stat[stat.rfind(")") + 2:].split()
                    if int(fields[2]) == self.process.pid and fields[0] != "Z":
                        return True
                except (FileNotFoundError, ProcessLookupError, PermissionError):
                    continue
            return False
        return self.process.poll() is None

    def stop(self) -> None:
        try:
            if os.name == "nt":
                if self.process.poll() is None:
                    # Restrict the request to this freshly launched process tree.
                    result = subprocess.run(
                        ["taskkill", "/PID", str(self.process.pid), "/T"],
                        capture_output=True, timeout=15, check=False,
                    )
                    self.observation["stop_request_returncode"] = result.returncode
                    try:
                        self.process.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        subprocess.run(["taskkill", "/F", "/PID", str(self.process.pid), "/T"],
                                       capture_output=True, timeout=15, check=True)
                        self.observation["forced_stop"] = True
                        self.process.wait(timeout=10)
            else:
                # The official Linux shell launcher owns a child browser.  Its new
                # process group is ours, so signal only that group, never all Zotero.
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(self.process.pid, signal.SIGTERM)
                try:
                    self.process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(self.process.pid, signal.SIGKILL)
                    self.observation["forced_stop"] = True
                    self.process.wait(timeout=10)
                deadline = time.monotonic() + 10
                while self.group_running() and time.monotonic() < deadline:
                    time.sleep(0.1)
                if self.group_running():
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(self.process.pid, signal.SIGKILL)
                    self.observation["forced_stop"] = True
                    deadline = time.monotonic() + 5
                    while self.group_running() and time.monotonic() < deadline:
                        time.sleep(0.1)
                if self.group_running():
                    raise RuntimeError("An owned Zotero process remained alive after cleanup")
            self.observation["exit_code"] = self.process.poll()
            self.observation["launcher_exited"] = self.process.poll() is not None
            self.observation["owned_processes_stopped"] = not self.group_running()
        finally:
            self.log.close()


def prepare_profile(root: Path, port: int) -> tuple[Path, Path]:
    root.mkdir(parents=True, exist_ok=True)
    if any(root.iterdir()):
        raise RuntimeError("--profile-root must be new or empty; existing profiles are never opened")
    profile, data = root / "profile", root / "data"
    profile.mkdir()
    data.mkdir()
    write_json(root / "qualification-owner.json", {
        "purpose": "Disposable Resonance academic exchange qualification",
        "created_by_pid": os.getpid(), "version": EXPECTED_VERSION,
    })
    prefs = {
        "app.update.enabled": False,
        "app.update.auto": False,
        "extensions.zotero.automaticScraperUpdates": False,
        "extensions.zotero.streaming.enabled": False,
        "extensions.zotero.firstRun.skipFirefoxProfileAccessCheck": True,
        "extensions.zotero.firstRunGuidance": False,
        "extensions.zotero.firstRun2": False,
        "extensions.zotero.reportTranslationFailure": False,
        "extensions.zotero.debug.log": True,
        "extensions.zotero.httpServer.enabled": True,
        "extensions.zotero.httpServer.port": port,
        "extensions.zotero.httpServer.localAPI.enabled": True,
        "extensions.zotero.sync.autoSync": False,
        "extensions.zotero.backup.numBackups": 0,
        "extensions.zoteroMacWordIntegration.skipInstallation": True,
        "extensions.zoteroWinWordIntegration.skipInstallation": True,
        "extensions.zoteroOpenOfficeIntegration.skipInstallation": True,
    }
    (profile / "user.js").write_text(
        "// Only this freshly created qualification profile is configured.\n"
        + "".join(f"user_pref({json.dumps(key)}, {json.dumps(value)});\n"
                  for key, value in prefs.items()), encoding="utf-8",
    )
    return profile, data


def item_path(keys: list[str], format: str | None = None) -> str:
    query = {"itemKey": ",".join(keys), "limit": str(MAX_ITEMS), "sort": "title", "direction": "asc"}
    if format:
        query["format"] = format
    if format == "bib":
        query.update({"style": "apa", "locale": "en-US"})
    return "/api/users/0/items/top?" + urllib.parse.urlencode(query)


def snapshot(api: LocalAPI, keys: list[str], output: Path) -> dict[str, Any]:
    output.mkdir(parents=True, exist_ok=True)
    items = api.json(item_path(keys))
    if not isinstance(items, list) or sorted(item["key"] for item in items) != keys:
        raise RuntimeError("API did not return every imported record exactly once")
    write_json(output / "references.json", items)
    formats = {"csljson": "export.csl.json", "ris": "export.ris", "bibtex": "export.bib", "bib": "bibliography.html"}
    exports: dict[str, Any] = {}
    for format, filename in formats.items():
        body, headers = api.request(item_path(keys, format))
        if not body.strip():
            raise RuntimeError(f"Real Zotero {format} export was empty")
        if format == "csljson":
            records = json.loads(body)
            if not isinstance(records, list) or len(records) != len(keys):
                raise RuntimeError("CSL export did not include every imported reference")
        (output / filename).write_bytes(body)
        exports[format] = {"file": filename, "bytes": len(body),
                           "sha256": hashlib.sha256(body).hexdigest(),
                           "content_type": headers.get("content-type")}
    # Actual Zotero citeproc output and native item data in the same API response.
    citation_path = item_path(keys) + "&include=data,citation,bib&style=apa&locale=en-US"
    citations = api.json(citation_path)
    if (not isinstance(citations, list) or len(citations) != len(keys)
            or sorted(item["key"] for item in citations) != keys):
        raise RuntimeError("Formatted response did not contain every imported reference exactly once")
    if not all(isinstance(item.get(field), str) and item[field].strip()
               for item in citations for field in ("citation", "bib")):
        raise RuntimeError("Zotero did not format a citation and bibliography for every reference")
    write_json(output / "citations.json", citations)
    write_json(output / "exports.json", exports)
    return {"items": items, "exports": exports, "citations": citations}


def run(args: argparse.Namespace, proof: dict[str, Any]) -> None:
    executable = args.executable.expanduser().resolve(strict=True)
    source = args.input_ris.expanduser().resolve(strict=True)
    root = args.profile_root.expanduser().resolve()
    output = args.output_dir.expanduser().resolve()
    if root == output or root in output.parents or output in root.parents:
        raise RuntimeError("Profile and output directories must be separate")
    proof["zotero"] = identity(executable)
    source_bytes = source.read_bytes()
    if not source_bytes or len(source_bytes) > MAX_RESPONSE_BYTES:
        raise RuntimeError("RIS input is empty or exceeds the qualification limit")
    proof["input"] = {"path": str(source), "bytes": len(source_bytes), "sha256": sha256(source)}
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1", 0))
        port = reserve.getsockname()[1]
    profile, data = prepare_profile(root, port)
    proof["profile_root"] = str(root)
    proof["data_directory"] = str(data)
    proof["loopback_url"] = f"http://127.0.0.1:{port}"
    proof["isolation"] = {"fresh_profile": True, "fresh_data_directory": True,
                          "sync_enabled": False, "account_configured": False,
                          "local_api_enabled_in_disposable_profile": True}
    api = LocalAPI(port, proof["requests"])
    process: OwnedProcess | None = None
    try:
        process = OwnedProcess(executable, profile, data, output, "import", proof)
        process.wait_ready(api, args.startup_timeout)
        baseline = api.json(f"/api/users/0/items?limit={MAX_ITEMS}")
        if not isinstance(baseline, list):
            raise RuntimeError("Expected Zotero items array before import")
        write_json(output / "initial-items.json", baseline)
        original_keys = {item["key"] for item in baseline}
        proof["initial_item_keys"] = sorted(original_keys)
        session = str(uuid.uuid4())
        imported = api.json("/connector/import?session=" + session, data=source_bytes,
                            content_type="text/plain", timeout=60)
        if not isinstance(imported, list) or not imported:
            raise RuntimeError("Connector import did not return its created references")
        write_json(output / "import-response.json", imported)
        after = api.json(f"/api/users/0/items?limit={MAX_ITEMS}")
        if len(after) >= MAX_ITEMS:
            raise RuntimeError("Fixture exceeds bounded native library read")
        new_items = [item for item in after if item["key"] not in original_keys]
        keys = sorted(item["key"] for item in new_items
                      if item["data"]["itemType"] not in ("attachment", "note", "annotation"))
        if not keys:
            raise RuntimeError("Connector import created no bibliography references")
        if sorted(item["key"] for item in imported) != keys:
            raise RuntimeError("Connector import response differs from the native persisted references")
        proof["imported_item_keys"] = keys
        proof["imported_child_keys"] = sorted(item["key"] for item in new_items if item["key"] not in keys)
        write_json(output / "items.json", new_items)
        first = snapshot(api, keys, output)
        process.stop()
        process = None
        # A new process with the same explicit profile/data is the persistence oracle.
        # No import or database edit occurs on this second launch.
        process = OwnedProcess(executable, profile, data, output, "reopen", proof)
        process.wait_ready(api, args.startup_timeout)
        second = snapshot(api, keys, output / "reopened")
        after_reopen = api.json(f"/api/users/0/items?limit={MAX_ITEMS}")
        imported_reopened = [item for item in after_reopen if item["key"] not in original_keys]
        write_json(output / "reopened" / "items.json", imported_reopened)
        stable_items = sorted((item["key"], item["data"]) for item in new_items)
        stable_reopened = sorted((item["key"], item["data"]) for item in imported_reopened)
        stable_exports = first["exports"] == second["exports"]
        proof["persistence"] = {
            "new_process": proof["processes"][0]["pid"] != proof["processes"][1]["pid"],
            "same_database_server_id": proof["processes"][0]["server_id"] == proof["processes"][1]["server_id"],
            "all_imported_item_data_equal": stable_items == stable_reopened,
            "all_export_bytes_equal": stable_exports,
            "citations_equal": first["citations"] == second["citations"],
            "reimported": False,
        }
        if not all(value for key, value in proof["persistence"].items() if key != "reimported"):
            raise RuntimeError("Actual Zotero reopen did not preserve the imported reference state")
    finally:
        if process is not None:
            process.stop()
    # Both launches have stopped before this run can be reported successful.
    try:
        api.request("/api/", record=False, timeout=1)
    except (OSError, RuntimeError):
        proof["owned_server_stopped"] = True
    else:
        raise RuntimeError("Owned Zotero server remained running after process cleanup")
    proof["native_resources"] = [
        {"file": relative, "bytes": (data / relative).stat().st_size,
         "sha256": sha256(data / relative)}
        for relative in ("translators/RIS.js", "translators/CSL JSON.js",
                         "translators/BibTeX.js", "styles/apa.csl")
    ]
    proof["formatting"] = {"style": "apa", "locale": "en-US"}
    proof["status"] = "PASS"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", type=Path, required=True)
    parser.add_argument("--profile-root", type=Path, required=True)
    parser.add_argument("--input-ris", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--startup-timeout", type=float, default=120)
    args = parser.parse_args(argv)
    output = args.output_dir.expanduser().resolve()
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        parser.error("--output-dir must be new or empty to exclude stale evidence")
    proof: dict[str, Any] = {
        "schema": "resonance.zotero-native-bridge.v1", "status": "FAIL",
        "platform": platform.platform(), "python": sys.version,
        "helper_sha256": sha256(Path(__file__).resolve()),
        "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "processes": [], "requests": [],
    }
    try:
        run(args, proof)
    except (Exception, KeyboardInterrupt) as error:
        proof["error"] = f"{type(error).__name__}: {error}"
    finally:
        proof["finished_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        write_json(output / "proof.json", proof)
        write_json(output / "summary.json", {
            "status": proof["status"],
            "version": proof.get("zotero", {}).get("application", {}).get("version"),
            "imported_items": len(proof.get("imported_item_keys", [])),
            "reopened": proof.get("persistence", {}).get("all_imported_item_data_equal", False)
                        and proof.get("persistence", {}).get("new_process", False)
                        and proof.get("owned_server_stopped", False),
            "proof": "proof.json", "error": proof.get("error"),
        })
    print(json.dumps({"status": proof["status"], "proof": str(output / "proof.json"),
                      "error": proof.get("error")}, ensure_ascii=False))
    return 0 if proof["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
