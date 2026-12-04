"""Independent live native evidence and exact owned-process observations.

Reads bounded private loopback diagnostics and existing process handles only.
Native protocol checking replays retained data through the pinned pure core;
it performs no inference, retries, response edits or application mutation.
"""
from __future__ import annotations
import ctypes
from ctypes import wintypes
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import stat

GEOMETRY_BLOB = "87c51b0af5e7844f04bd6a0d5db1714125b2b763"
GEOMETRY_SHA256 = "5c2ec4dc58b32badf31847969f356f09bd65febc6eb73ef38281db52b2e77e56"
LIVE_LIMIT = 26 * 1024**2
TRACE_LIMIT = 24 * 1024**2
HOST, PORT = "127.0.0.1", 18091


def require(value, message):
    if not value:
        raise AssertionError(message)


def decode(raw):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            require(key not in value, "Ambiguous evidence JSON.")
            value[key] = item
        return value
    return json.loads(raw.decode("utf-8", errors="strict"), object_pairs_hook=unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite evidence JSON.")))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def ordinary_bytes(path, *, maximum=16 * 1024**2, system=False):
    path = Path(path)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and not path.is_symlink()
            and not getattr(before, "st_file_attributes", 0) & 0x400
            and (system or before.st_nlink == 1)
            and 0 < before.st_size <= maximum, "Evidence input is not a bounded ordinary file.")
    stamp = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns)
    with path.open("rb") as stream:
        require(stamp(os.fstat(stream.fileno())) == stamp(before), "Evidence input changed before reading.")
        raw = stream.read(maximum + 1)
        require(len(raw) == before.st_size and stamp(os.fstat(stream.fileno())) == stamp(before)
                and stamp(path.lstat()) == stamp(before), "Evidence input changed during reading.")
    return raw


def geometry(path):
    raw = ordinary_bytes(path)
    require(sha(raw) == GEOMETRY_SHA256
            and hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() == GEOMETRY_BLOB,
            "The independently source-derived complete request inventory changed.")
    value = decode(raw)
    require(value["status"] == "SOURCE_DERIVED_FROM_PINNED_APPLICATION_ONLY"
            and value["model"] == "gemma4-12b-qat-q4_0-29d0977-translation-v1"
            and value["source_cause"]["all_directions"] ==
                {"translatable_sections": 80, "required_posts": 93,
                 "one_discovery_get": 1, "required_wire_records": 94}
            and value["source_cause"]["native"] ==
                {"startup_calls": 6, "calls_per_translation": 3, "total_calls": 285}
            and len(value["all_expected_ordered_requests"]) == 93,
            "The complete original source geometry is missing.")
    for index, row in enumerate(value["all_expected_ordered_requests"], 2):
        require(row["index"] == index and row["characters"] == len(row["q"])
                and 0 < row["characters"] <= 1000 and row["q"].strip()
                and row["source_sha256"] == sha(row["q"].encode("utf-8")),
                "The frozen original source request changed.")
    return value


def fixture_identity(probe, original):
    """Check the original authored inputs before any actual model request."""
    require(len(probe.quality.CASES) == 32, "The complete frozen authored corpus is required.")
    for row in original["directions"]:
        source = row["direction"].split("-")[0]
        note = probe.FIXTURES[source][0] + "\n" + probe.quality.render_cases(source)
        long_text = probe.FIXTURES[source][1]
        require(len(note) == row["note_characters"] and sha(note.encode("utf-8")) == row["note_sha256"]
                and len(long_text) == row["long_characters"]
                and sha(long_text.encode("utf-8")) == row["long_sha256"],
                "An original corpus, long source or note byte changed.")
    return {"source_geometry_blob": GEOMETRY_BLOB, "source_geometry_sha256": GEOMETRY_SHA256,
            "directions": 2, "quality_cases": 64, "long_sources": 2,
            "expected_posts": 93, "expected_wire_records": 94}


def read_live(info):
    require(type(info.get("nonce")) is str and re.fullmatch("[0-9a-f]{32}", info["nonce"])
            and info.get("endpoint") == "http://127.0.0.1:18091",
            "Use only the observed owned bridge identity.")
    connection = http.client.HTTPConnection(HOST, PORT, timeout=15)
    try:
        connection.request("GET", "/diagnostics/" + info["nonce"],
                           headers={"Accept": "application/json", "Connection": "close"})
        response = connection.getresponse()
        require(response.status == 200
                and response.getheader("Content-Encoding") in (None, "identity")
                and response.getheader("Content-Type", "").split(";", 1)[0] == "application/json",
                "The owned live diagnostic response is not complete JSON.")
        raw = response.read(LIVE_LIMIT + 1)
        require(0 < len(raw) <= LIVE_LIMIT, "The owned live trace exceeds its bound.")
        value = decode(raw)
        require(type(value) is dict, "The owned live trace is not an object.")
        return raw, value
    finally:
        connection.close()


def check_live(value, info, core, *, completed):
    require(value["schema"] == "resonance-gemma4-native-diagnostics/1"
            and value["protocol"] == core.PROTOCOL and value["revision"] == core.REVISION
            and value["manifest_sha256"] == info["manifest_sha256"]
            and value["model"] == core.MODEL and value["native"] == core.NATIVE
            and value["startup_admission"] == "PASS"
            and value["native_alive"] is True and value["native_cleanup_complete"] is False
            and value["native_reader_failed"] is False,
            "The live native identity or lifecycle differs.")
    require(type(value["native_pid"]) is int and value["native_pid"] > 0
            and value["native_pid"] != info["pid"], "The distinct native descendant identity is missing.")
    frame = value["frame_token_ids"]
    require(type(frame) is dict and set(frame) == set(core.Frame._fields)
            and all(type(frame[name]) is list for name in core.Frame._fields),
            "The live native identity lacks its admitted immutable frame.")
    try:
        core.checked_frame(core.Frame(*(tuple(frame[name]) for name in core.Frame._fields)))
    except core.ProtocolError:
        raise AssertionError("The live native identity has an invalid role/channel frame.") from None
    tape = value["native_wire"]
    expected = 285 if completed else 6
    require(tape["dropped_records"] == 0
            and tape["total_records"] == tape["retained_records"] == len(tape["records"]) == expected
            and 0 < tape["retained_bytes"] <= TRACE_LIMIT
            and tape["readiness_poll_bodies_retained"] is False,
            "The complete native trace is missing, truncated or has extra requests.")
    for index, row in enumerate(tape["records"], 1):
        require(row["sequence"] == index and row["status"] == 200
                and row["response_complete"] is True and row["connection_closed"] is True
                and row["response_utf8_complete"] is True and row["error_type"] is None,
                "A native request was incomplete, repeated or refused.")
        for kind in ("request", "response"):
            raw = row[kind + "_utf8"].encode("utf-8", errors="strict")
            require(row[kind + "_bytes"] == len(raw) and row[kind + "_sha256"] == sha(raw),
                    "A retained native body differs from its exact bytes.")
    return tape["records"]


def verify_native_matrix(core, live, info, original, result, matrix, model_path):
    """Data-only replay of all fixed native identities and all93 source requests."""
    rows = check_live(live, info, core, completed=True)
    cursor = 0

    def call(method, route, value):
        nonlocal cursor
        require(cursor < len(rows), "The native trace ended before its admitted call.")
        row = rows[cursor]
        cursor += 1
        raw = b"" if value is None else core.encoded(value)
        require(row["method"] == method and row["route"] == route
                and row["request_utf8"].encode("utf-8") == raw,
                "A native call differs from the exact fixed core request.")
        return core.decode(row["response_utf8"].encode("utf-8"))

    frame, identity = core.admit(call, model_path)
    require(live["frame_token_ids"] ==
                {name: list(part) for name, part in frame._asdict().items()}
            and live["native_admission"] == identity,
            "The original native startup admission changed.")
    wire = result["raw_wire"]
    require(len(wire) == 94 and wire[0]["method"] == "GET" and wire[0]["route"] == "/languages"
            and [row["index"] for row in wire] == list(range(1, 95))
            and all(row["method"] == "POST" and row["route"] == "/translate" for row in wire[1:]),
            "The complete source-derived generic wire inventory differs.")
    discovery = ordinary_bytes(matrix / "wire/response-1.json", maximum=1024**2)
    require(sha(discovery) == wire[0]["response_sha256"] and decode(discovery) == core.CATALOG,
            "The actual stock language discovery differs from the exact two supported directions.")
    native_bindings = []
    for row, expected in zip(wire[1:], original["all_expected_ordered_requests"], strict=True):
        suffix = str(row["index"]) + ".json"
        request = ordinary_bytes(matrix / "wire" / ("request-" + suffix), maximum=1024**2)
        response = ordinary_bytes(matrix / "wire" / ("response-" + suffix), maximum=1024**2)
        body = decode(request)
        require(sha(request) == row["request_sha256"] and sha(response) == row["response_sha256"]
                and type(body) is dict and set(body) == {"q", "source", "target", "format"}
                and body["format"] == "text"
                and body["q"] == expected["q"] and body["source"] == expected["source"]
                and body["target"] == expected["target"]
                and row["source_sha256"] == expected["source_sha256"]
                and row["source"] == expected["source"] and row["target"] == expected["target"],
                "An actual generic request differs from its complete frozen source.")
        before = cursor
        translated = core.translate(call, {name: body[name] for name in ("q", "source", "target")},
                                    frame=frame)
        require(cursor - before == 3 and decode(response) == {"translatedText": translated},
                "The stock generic response differs from the exact native output bytes.")
        native_bindings.append({"wire_index": row["index"], "source_sha256": expected["source_sha256"],
            "native_sequences": [item["sequence"] for item in rows[before:cursor]],
            "derivative_sha256": sha(translated.encode("utf-8"))})
    for actual, expected in zip(result["directions"], original["directions"], strict=True):
        require(actual["direction"] == expected["direction"]
                and actual["posts"] == expected["posts"] == {"en-uk": 47, "uk-en": 46}[expected["direction"]]
                and actual["source_sha256"] == expected["source_sha256"]
                and actual["source_characters"] == expected["source_characters"],
                "A complete original direction or long-source geometry changed.")
    require(cursor == len(rows) == 285, "The complete native transcript has an unexplained call.")
    return {"schema": "resonance-gemma4-native-wire-binding/1", "status": "PASS",
            "source_geometry_blob": GEOMETRY_BLOB, "source_geometry_sha256": GEOMETRY_SHA256,
            "generic_wire_records": 94, "translation_posts": 93, "native_calls": 285,
            "native_completions": 93, "native_admission_calls": 6,
            "sampling_recipe": core.RECIPE, "raw_output_rewriting": False,
            "raw_native_bodies_preserved": True, "documented_empty_framing_only": True,
            "translation_wording_rewriting": False,
            "model_suppressed_token_ids": list(core.MODEL_SUPPRESSED_TOKEN_IDS),
            "extra_inference_or_retry": False, "all_bindings": native_bindings}


def windows_api():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    signatures = {
        "OpenProcess": ([wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
        "CloseHandle": ([wintypes.HANDLE], wintypes.BOOL),
        "IsProcessInJob": ([wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)], wintypes.BOOL),
        "WaitForSingleObject": ([wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD),
        "QueryFullProcessImageNameW": ([wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                        ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL),
        "K32EnumProcessModulesEx": ([wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE), wintypes.DWORD,
                                    ctypes.POINTER(wintypes.DWORD), wintypes.DWORD], wintypes.BOOL),
        "K32GetModuleFileNameExW": ([wintypes.HANDLE, wintypes.HMODULE, wintypes.LPWSTR,
                                    wintypes.DWORD], wintypes.DWORD),
        "GetSystemDirectoryW": ([wintypes.LPWSTR, wintypes.UINT], wintypes.UINT),
    }
    for name, (arguments, result) in signatures.items():
        function = getattr(kernel, name)
        function.argtypes, function.restype = arguments, result
    return kernel


class NativeWitness:
    """Keep one membership-checked native handle until the stock Job settles."""
    def __init__(self, owner, native_pid, runtime, runtime_files, *, api=None):
        require(type(native_pid) is int and 0 < native_pid <= 0xffffffff
                and native_pid != owner.pid and owner.poll() is None
                and owner._job and native_pid in owner._process_ids(),
                "The live native PID is not in this exact owned Job.")
        self.owner, self.pid, self.runtime = owner, native_pid, Path(runtime).resolve(strict=True)
        self.files = runtime_files
        self.api = windows_api() if api is None else api
        self.handle = None
        try:
            self.handle = self.api.OpenProcess(0x00100410, False, native_pid)
            require(self.handle, "Cannot retain the exact native process handle.")
            belongs = wintypes.BOOL()
            require(self.api.IsProcessInJob(self.handle, owner._job, ctypes.byref(belongs)) and belongs.value,
                    "The retained native process is not in the owned Job.")
            require(self.api.WaitForSingleObject(self.handle, 0) == 0x102,
                    "The retained native process is not alive.")
            path = ctypes.create_unicode_buffer(32768)
            size = wintypes.DWORD(len(path))
            require(self.api.QueryFullProcessImageNameW(self.handle, 0, path, ctypes.byref(size))
                    and 0 < size.value < len(path), "Cannot identify the native executable.")
            self.executable = Path(path.value).resolve(strict=True)
            require(self.executable == self.runtime / "native/llama-server.exe",
                    "The owned native PID executes a different file.")
            self._local_identity(self.executable)
            system = ctypes.create_unicode_buffer(32768)
            length = self.api.GetSystemDirectoryW(system, len(system))
            require(0 < length < len(system), "Cannot identify the Windows system directory.")
            self.system = Path(system.value).resolve(strict=True)
            require(self.system.is_absolute() and self.system.name.casefold() == "system32",
                    "The Windows system directory is not the native x64 directory.")
        except BaseException:
            self.close()
            raise

    def _local_identity(self, path):
        observed = path.relative_to(self.runtime).as_posix()
        matches = [name for name in self.files if name.casefold() == observed.casefold()]
        require(len(matches) == 1, "An unlisted or ambiguous local native module was loaded.")
        relative = matches[0]
        require((self.runtime / relative).resolve(strict=True) == path,
                "The local native module does not resolve to its exact declared file.")
        raw = ordinary_bytes(path, maximum=128 * 1024**2)
        require(self.files[relative] == {"bytes": len(raw), "sha256": sha(raw)},
                "A loaded local module differs from the complete runtime inventory.")
        return {"path": str(path), "scope": "EXACT_SHIPPED_RUNTIME", "relative": relative,
                "bytes": len(raw), "sha256": sha(raw)}

    def modules(self):
        require(self.handle and self.api.WaitForSingleObject(self.handle, 0) == 0x102,
                "The native process exited before its loaded-module observation.")
        buffer = (wintypes.HMODULE * 1024)()
        needed = wintypes.DWORD()
        require(self.api.K32EnumProcessModulesEx(self.handle, buffer, ctypes.sizeof(buffer),
                    ctypes.byref(needed), 3)
                and 0 < needed.value <= ctypes.sizeof(buffer)
                and needed.value % ctypes.sizeof(wintypes.HMODULE) == 0,
                "The actual native module inventory exceeds its bound.")
        declared_names = {Path(name).name.casefold() for name in self.files
                          if name.startswith("native/") and name.lower().endswith((".exe", ".dll"))}
        result, seen = [], set()
        for handle in buffer[:needed.value // ctypes.sizeof(wintypes.HMODULE)]:
            name = ctypes.create_unicode_buffer(32768)
            length = self.api.K32GetModuleFileNameExW(self.handle, handle, name, len(name))
            require(0 < length < len(name), "Cannot identify an actual native module.")
            path = Path(name.value).resolve(strict=True)
            key = str(path).casefold()
            require(key not in seen, "The native module inventory contains duplicate paths.")
            seen.add(key)
            if path.is_relative_to(self.runtime):
                result.append(self._local_identity(path))
            else:
                require(path.parent == self.system and path.name.casefold() not in declared_names,
                        "A host or foreign module substituted for a packaged native dependency.")
                raw = ordinary_bytes(path, maximum=128 * 1024**2, system=True)
                result.append({"path": str(path), "scope": "WINDOWS_SYSTEM32",
                               "bytes": len(raw), "sha256": sha(raw)})
        require(any(row["path"] == str(self.executable) for row in result)
                and self.api.WaitForSingleObject(self.handle, 0) == 0x102,
                "The primary native image or live identity disappeared.")
        return {"pid": self.pid, "same_private_job": True, "module_count": len(result),
                "modules": result, "host_visual_studio_dependency": False}

    def settlement(self):
        require(self.handle and self.api.WaitForSingleObject(self.handle, 0) == 0,
                "The exact native descendant has not become signaled.")
        require(getattr(self.owner, "_carr_family_quiescent", False) is True
                and self.owner._job is None and not self.owner._members
                and not self.owner._verified_members and self.owner.returncode is not None
                and self.owner._process.hProcess is None and self.owner._process.hThread is None,
                "The stock owner has not closed its complete Job and process handles.")
        return {"native_pid": self.pid, "exact_native_handle_signaled": True,
                "stock_family_quiescent": True, "job_handle_closed": True,
                "captured_member_handles_empty": True, "stock_owner_returncode": self.owner.returncode}

    def close(self):
        if self.handle:
            require(self.api.CloseHandle(self.handle), "Cannot close the retained native witness handle.")
            self.handle = None
