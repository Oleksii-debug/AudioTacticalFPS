"""Own the pinned local Qwen planner server with the existing process owner.

This launcher adds no planning or execution authority. Proposals still pass the
application's existing per-request approval, typed review and explicit run flow.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import threading
import time
import types

PRODUCT_SHA = "0eb9fa05721885e83b79dd007ed70ddc49909e71"
MODEL_REPOSITORY = "Qwen/Qwen2.5-7B-Instruct-GGUF"
MODEL_REVISION = "293ca9a10157b0e5fc5cb32af8b636a88bede891"
MODEL_ID = "qwen2.5-7b-instruct-q4_k_m"
MODEL_FIRST = "qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf"
INPUT_LOCK_SHA256 = "426e86d4a46ccf3b7aede47c2d2ca5653f9a0080e53db33cdf6ca38ab5f9f97a"
PROCESS_HELPER_BLOB = "b5ebe9e69ac0374a6708114f57648bf0804c38e0"
LLAMA_LICENSE_SHA256 = "e562a2ddfaf8280537795ac5ecd34e3012b6582a147ef69ba6a6a5c08c84757d"
MANIFEST = "companion-manifest.json"
MANIFEST_SCHEMA = "resonance-qwen-companion/2"
LAUNCH_PROFILE = "qwen-b6000-relative-model-path/1"
ORIGINAL_CONTROLLER_BLOB = "89e26b288c200c99c31c6493bd9553f74c0132aa"
MAX_MANIFEST = 16 * 1024**2
MAX_TOTAL = 8 * 1024**3
MAX_LOG = 1024**2
STARTUP_SECONDS = 90
SUPPORT_BLOBS = {
    "__init__.py": "e1c00d8eef35e3406c7bf4240adea8fd61a2793f",
    "offline_policy.py": "8af7970729ebdbad82c2ebc6888b78efd140bbe5",
    "native_file_metadata.py": "148a20112a70b0543d14782061c83a9426246a18",
    "audio/__init__.py": "fa4f87daacff1691f322fa3f67ea92bf0983dd50",
    "audio/model_manifest.py": "22fcd73486767360686e86471c5a1e7909d988f3",
    "audio/jobs.py": "39899fe69875b473fdce823efc2bf52fd90692cd",
    "audio/paths.py": "232c3ab4368962433fa17c4cc2487776cbf76c8f",
    "audio/capture_process.py": "f55ee680c0d1e0924f030c60e1532dcd14670da6",
    "audio/capture_types.py": "a94b63e644f800b80b0cb507d52377c8416052bb",
    "audio/windows_job.py": "64953a31f6949c9f85ff5a2c6426f6126715e473",
    "audio/cleanup.py": "f73a023a1078cce32138bfe0d8ba88076f40da4c",
    "native_runtime.py": "ae95261fc5d49c6df6deb3e5ca8575ee9de8beaa"
}

def _blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def _ordinary_bytes(path, maximum):
    """Small bootstrap source admission before importing the retained helpers."""
    path = Path(path).absolute()
    if str(path).startswith(("\\\\", "//")) or ".." in path.parts:
        raise ValueError("Choose an ordinary local companion path.")
    for parent in (path, *path.parents):
        info = parent.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("Companion paths must not contain links or reparse points.")
    before = path.stat()
    identity = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > maximum:
        raise ValueError("Companion source must be a bounded independent regular file.")
    with path.open("rb") as stream:
        if identity(os.fstat(stream.fileno())) != identity(before):
            raise ValueError("Companion source changed before it was opened.")
        raw = stream.read(maximum + 1)
        if identity(os.fstat(stream.fileno())) != identity(before):
            raise ValueError("Companion source changed while reading.")
    after = path.stat()
    if identity(after) != identity(before) or after.st_nlink != 1 or len(raw) != before.st_size:
        raise ValueError("Companion source changed after admission.")
    return raw


def bootstrap(root):
    """Import only the unchanged, explicitly pinned product support closure."""
    root = Path(root).absolute()
    support = root / "support/carr_library"
    for name, pin in SUPPORT_BLOBS.items():
        if _blob(_ordinary_bytes(support / name, 2 * 1024**2)) != pin:
            raise ValueError("The retained product support source changed: " + name)
    if "carr_library" in sys.modules:
        actual = Path(sys.modules["carr_library"].__file__).resolve()
        if actual != (support / "__init__.py").resolve():
            raise ValueError("A different application package is already loaded.")
    sys.path.insert(0, str(support.parent))
    import carr_library
    if Path(carr_library.__file__).resolve() != (support / "__init__.py").resolve():
        raise ValueError("The admitted product support package was not loaded.")

def input_lock(root):
    raw = _ordinary_bytes(Path(root) / "provenance/qwen-owner-inputs.json", 128 * 1024)
    if hashlib.sha256(raw).hexdigest() != INPUT_LOCK_SHA256:
        raise ValueError("The pinned Qwen owner input record changed.")
    return json.loads(raw.decode("utf-8"))


def verify(root, *, expected_sha256=None, cancelled=lambda: False):
    """Reuse the complete file/path admission used by the existing companions."""
    from carr_library import native_runtime
    from carr_library.audio.model_manifest import (
        _complete_inventory, _digest_snapshot, _read_json_snapshot, _relative, local_path,
    )
    root = local_path(root)
    lock = input_lock(root)
    path = root / MANIFEST
    raw, checksum = _read_json_snapshot(path, max_bytes=MAX_MANIFEST)
    if expected_sha256 is not None and checksum != expected_sha256:
        raise ValueError("The selected planner companion manifest changed.")
    fields = {"schema", "product_sha", "runtime_revision", "model_repository",
              "model_revision", "files", "license_accepted", "trusted_runtime", "distribution", "launch_profile"}
    if (type(raw) is not dict or set(raw) != fields
            or raw["schema"] != MANIFEST_SCHEMA
            or raw["launch_profile"] != LAUNCH_PROFILE
            or raw["product_sha"] != PRODUCT_SHA
            or raw["runtime_revision"] != "b6000"
            or raw["model_repository"] != MODEL_REPOSITORY
            or raw["model_revision"] != MODEL_REVISION
            or raw["license_accepted"] is not True or raw["trusted_runtime"] is not True
            or raw["distribution"] != "owner-local-only"):
        raise ValueError("The selected planner is not the reviewed owner profile.")
    files = raw["files"]
    if type(files) is not dict or not 1 <= len(files) <= 40960:
        raise ValueError("A complete planner inventory is required.")
    for name, digest in files.items():
        _relative(name)
        if type(digest) is not str or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            raise ValueError("Every planner file needs an exact SHA256.")
    if _complete_inventory(root, path, cancelled=cancelled) != set(files):
        raise ValueError("The planner contains missing or unlisted files.")
    for name, pin in lock["model"]["files"].items():
        if files.get("model/" + name) != pin["sha256"]:
            raise ValueError("The Qwen model differs from the pinned original shards.")
    if {name for name in files if name.startswith("model/")} != {
            "model/" + name for name in lock["model"]["files"]}:
        raise ValueError("The planner model directory differs from its two reviewed shards.")
    expected_server = {name: pin["sha256"] for name, pin in lock["runtime"]["files"].items()}
    expected_server.update(native_runtime.HOST_DLLS)
    expected_server.update({name: pin[1] for name, pin in native_runtime.DLLS.items()})
    extra = lock["native_extra"]
    expected_server[extra["destination"]] = extra["sha256"]
    if {name[7:]: digest for name, digest in files.items() if name.startswith("server/")} != expected_server:
        raise ValueError("The native planner server differs from its complete pinned closure.")
    for name in ("runtime/python.exe", "runtime/Lib/os.py", "qwen_companion.py",
                 "windows_companion_process.py", "StartPlanner.cmd"):
        if name not in files:
            raise ValueError("The planner executable closure is incomplete.")
    if files.get("notices/llama.cpp-LICENSE.txt") != LLAMA_LICENSE_SHA256:
        raise ValueError("The original llama.cpp license must be retained.")
    total = 0
    for name, expected in sorted(files.items()):
        actual, size = _digest_snapshot(root / name, cancelled=cancelled,
            max_bytes=MAX_TOTAL - total, expected_root=root, require_unlinked=True)
        if actual != expected:
            raise ValueError("Planner checksum mismatch: " + name)
        total += size
        if name.startswith("model/") and size != lock["model"]["files"][name[6:]]["bytes"]:
            raise ValueError("The original Qwen shard size changed.")
    native_report = native_runtime.verify_native_runtime(root / "provenance/native-runtime")
    if native_report["source_lock_sha256"] != lock["native_source_lock_sha256"]:
        raise ValueError("The unchanged native supplement source differs.")
    for name, pin in SUPPORT_BLOBS.items():
        if _blob(_ordinary_bytes(root / "support/carr_library" / name, 2 * 1024**2)) != pin:
            raise ValueError("The retained product support source changed: " + name)
    if _blob(_ordinary_bytes(root / "windows_companion_process.py", 128 * 1024)) != PROCESS_HELPER_BLOB:
        raise ValueError("The reviewed native process ownership helper changed.")
    if (_complete_inventory(root, path, cancelled=cancelled) != set(files)
            or _digest_snapshot(path, cancelled=cancelled, require_unlinked=True)[0] != checksum):
        raise ValueError("The planner manifest or inverse inventory changed during verification.")
    return {"manifest_sha256": checksum, "files": len(files), "bytes": total,
            "launch_profile": LAUNCH_PROFILE}


def _host(root):
    if os.name != "nt" or sys.version_info[:3] != (3, 11, 18):
        raise RuntimeError("Use the bundled Windows CPython 3.11.18 interpreter.")
    if Path(sys.executable).resolve() != (Path(root) / "runtime/python.exe").resolve():
        raise RuntimeError("The planner owner must use its admitted interpreter.")


def _ownership():
    """Execute the admitted shared native primitive, not a second process manager."""
    path = Path(__file__).with_name("windows_companion_process.py")
    raw = _ordinary_bytes(path, 128 * 1024)
    if _blob(raw) != PROCESS_HELPER_BLOB:
        raise ValueError("The native process ownership helper changed.")
    module = types.ModuleType("qwen_native_ownership")
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


def listener_owners(port):
    return _ownership().listener_owners(port)


def refuse_occupied_port(port):
    return _ownership().refuse_occupied_port(port)


def server_command(root, port):
    root = Path(root)
    # Original b6000 narrows Unicode command-line arguments before GGUF loading.
    # Native observation 47163580307 read both inert shards through this ASCII
    # relative path with the verified Unicode root as cwd, without binary edits.
    # The complete two-shard inventory is independently verified before launch.
    # b6000 clamps each request to this server ceiling. The unchanged translation
    # contract requests 1536 output tokens within its 4096-token context.
    return [str(root / "server/llama-server.exe"), "--host", "127.0.0.1", "--port", str(port),
            "--model", "model/" + MODEL_FIRST, "--alias", MODEL_ID,
            "--ctx-size", "4096", "--threads", "2", "--n-gpu-layers", "0",
            "--temp", "0", "--seed", "42", "--n-predict", "1536"]


def server_environment(root):
    from carr_library.audio.model_manifest import offline_environment
    environment = offline_environment()
    # llama.cpp parses these inherited names as command-line defaults. Removing
    # them binds startup to this owner's reviewed arguments and local paths.
    for name in list(environment):
        if name.upper().startswith(("LLAMA_", "GGML_", "GGUF_", "HF_")):
            del environment[name]
    system_root = environment.get("SystemRoot") or environment.get("SYSTEMROOT")
    if not system_root:
        raise RuntimeError("The native Windows system directory is unavailable.")
    environment["PATH"] = os.pathsep.join((str(Path(root) / "server"), str(Path(system_root) / "System32")))
    environment.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                       OMP_NUM_THREADS="2", OPENBLAS_NUM_THREADS="1")
    return environment


def _get_json(port, route, *, timeout=.5):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        connection.request("GET", route)
        response = connection.getresponse()
        raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError("The owned planner returned an oversized readiness record.")
        return response.status, json.loads(raw.decode("utf-8"))
    finally:
        connection.close()


def readiness(port, *, timeout=.5):
    """Only b6000's documented model-loaded health can declare readiness."""
    status, health = _get_json(port, "/health", timeout=timeout)
    loading = {"error": {"code": 503, "message": "Loading model", "type": "unavailable_error"}}
    if status == 503 and health == loading:
        return None
    if status != 200 or health != {"status": "ok"}:
        raise ValueError("The owned planner did not report the reviewed health contract.")
    status, models = _get_json(port, "/v1/models", timeout=timeout)
    if (status != 200 or type(models) is not dict or models.get("object") != "list"
            or type(models.get("data")) is not list or len(models["data"]) != 1):
        raise ValueError("The owned planner model catalog is invalid.")
    model = models["data"][0]
    meta = model.get("meta") if type(model) is dict else None
    if (type(model) is not dict or model.get("id") != MODEL_ID
            or model.get("object") != "model" or model.get("owned_by") != "llamacpp"
            or type(meta) is not dict
            or any(type(meta.get(key)) is not int or meta[key] <= 0
                   for key in ("n_vocab", "n_ctx_train", "n_embd", "n_params", "size"))):
        raise ValueError("The owned planner has not loaded the selected model.")
    return model


def _json_new(path, value):
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


class CompanionSession:
    """One new owned native server; usable from the existing background jobs."""
    def __init__(self, root, state, *, port=18089, expected_sha256=None):
        self.root, self.state = Path(root).absolute(), Path(state).absolute()
        self.port, self.expected_sha256 = port, expected_sha256
        self.child = None
        self.readers = []
        self.read_errors = []
        self.receipt = None
        self.stopped = None

    def _drain(self, pipe, target):
        try:
            with target.open("xb") as stream:
                remaining = MAX_LOG
                read = getattr(pipe, "read1", pipe.read)
                while True:
                    block = read(4096)
                    if not block:
                        break
                    if remaining:
                        kept = block[:remaining]
                        stream.write(kept)
                        stream.flush()
                        remaining -= len(kept)
        except Exception as error:
            self.read_errors.append(error)
        finally:
            pipe.close()

    @property
    def origin(self):
        return "http://127.0.0.1:" + str(self.port) + "/v1"

    def health(self, *, timeout=.5):
        if self.child is None or self.child.poll() is not None:
            raise RuntimeError("The owned planner is not running.")
        expected = {("127.0.0.1", self.child.pid)}
        if listener_owners(self.port) != expected:
            raise RuntimeError("The planner lost its exact native socket ownership.")
        value = readiness(self.port, timeout=timeout)
        if value is None or self.child.poll() is not None or listener_owners(self.port) != expected:
            raise RuntimeError("The owned planner is no longer ready.")
        return value

    def start(self, *, cancelled=lambda: False):
        from carr_library.audio.capture_process import start_owned_process
        from carr_library.audio.model_manifest import local_path
        if self.child is not None or self.readers or self.stopped is not None:
            raise RuntimeError("Use one fresh owner for each planner session.")
        _host(self.root)
        if cancelled():
            raise InterruptedError("Local planner startup cancelled.")
        refuse_occupied_port(self.port)
        self.receipt = verify(self.root, expected_sha256=self.expected_sha256, cancelled=cancelled)
        self.root = local_path(self.root)
        self.state = local_path(self.state, must_exist=False)
        if (self.state.exists() or self.state.is_relative_to(self.root)
                or self.root.is_relative_to(self.state) or not self.state.parent.is_dir()):
            raise ValueError("Use a new external local planner session directory.")
        self.state.mkdir()
        try:
            environment = server_environment(self.root)
            # Native temporary files and captured logs remain outside the sealed
            # cwd; the original model and all companion files stay immutable.
            environment.update(TMP=str(self.state), TEMP=str(self.state), TMPDIR=str(self.state))
            self.child = start_owned_process(server_command(self.root, self.port),
                                             cwd=self.root, env=environment)
            for name in ("stdout", "stderr"):
                reader = threading.Thread(target=self._drain,
                    args=(getattr(self.child, name), self.state / (name + ".log")), daemon=True)
                self.readers.append(reader)
                reader.start()
            deadline = time.monotonic() + STARTUP_SECONDS
            while True:
                if cancelled():
                    raise InterruptedError("Local planner startup cancelled.")
                if self.child.poll() is not None:
                    raise RuntimeError("The owned planner exited before readiness.")
                if self.read_errors:
                    raise RuntimeError("The owned planner diagnostics could not be captured.")
                if time.monotonic() >= deadline:
                    raise TimeoutError("The owned planner did not load the model within its startup limit.")
                expected = {("127.0.0.1", self.child.pid)}
                owners = listener_owners(self.port)
                if owners and owners != expected:
                    raise RuntimeError("The local planner port belongs to another process.")
                if owners == expected:
                    model = readiness(self.port, timeout=min(.5, max(.001, deadline - time.monotonic())))
                    if self.child.poll() is not None or listener_owners(self.port) != expected:
                        raise RuntimeError("The planner lost native socket ownership during readiness.")
                    if model is not None:
                        # Recheck the exact sealed bytes after the native loader has
                        # opened the model; a changed installation is never READY.
                        verify(self.root, expected_sha256=self.receipt["manifest_sha256"], cancelled=cancelled)
                        if cancelled():
                            raise InterruptedError("Local planner startup cancelled.")
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise TimeoutError("The owned planner readiness exceeded its startup limit.")
                        self.health(timeout=min(.5, remaining / 2))
                        if cancelled():
                            raise InterruptedError("Local planner startup cancelled.")
                        if time.monotonic() >= deadline:
                            raise TimeoutError("The owned planner readiness exceeded its startup limit.")
                        result = {**self.receipt, "pid": self.child.pid, "origin": self.origin,
                                  "model_id": MODEL_ID, "status": "READY",
                                  "semantic_acceptance": "NOT_ATTESTED",
                                  "api_loaded_weight_attestation": "NOT_ATTESTED"}
                        _json_new(self.state / "ready.json", result)
                        return result
                time.sleep(.05)
        except BaseException:
            self.stop()
            raise

    def stop(self):
        from carr_library.audio.capture_process import stop_owned_process
        child = self.child
        if child is None:
            return self.stopped
        stop_owned_process(child)
        if child.poll() is None or ("127.0.0.1", child.pid) in listener_owners(self.port):
            raise RuntimeError("The owned planner family has not stopped.")
        for reader in self.readers:
            reader.join(timeout=2)
            if reader.is_alive():
                raise RuntimeError("Owned planner diagnostics have not reached EOF.")
        if self.read_errors:
            raise RuntimeError("Owned planner diagnostic capture failed.")
        self.stopped = {"status": "STOPPED", "pid": child.pid, "family_quiescent": True}
        _json_new(self.state / "stopped.json", self.stopped)
        self.child = None
        return self.stopped


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("verify", "start"))
    parser.add_argument("--state", type=Path)
    parser.add_argument("--port", type=int, default=18089)
    parser.add_argument("--manifest-sha256")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parent
    bootstrap(root)
    if args.action == "verify":
        print(json.dumps(verify(root, expected_sha256=args.manifest_sha256), ensure_ascii=True))
        return 0
    _host(root)
    if args.state is None:
        parent = Path(os.environ["LOCALAPPDATA"]) / "Sceneria/Resonance/PlannerSessions"
        from carr_library.audio.model_manifest import local_path
        local_path(parent, must_exist=False)
        parent.mkdir(parents=True, exist_ok=True)
        local_path(parent)
        temporary = tempfile.mkdtemp(prefix="qwen-", dir=parent)
        Path(temporary).rmdir()
        args.state = Path(temporary)
    session = CompanionSession(root, args.state, port=args.port,
                               expected_sha256=args.manifest_sha256)
    try:
        print("Перевірка локального планувальника й запуск Qwen. Зупинка — Ctrl+C.", flush=True)
        ready = session.start()
        print("Готово: " + ready["origin"], flush=True)
        print("Планувальник працює. Натисніть Enter, щоб зупинити його.", flush=True)
        done = threading.Event()
        def read_stop():
            try:
                sys.stdin.readline()
            finally:
                done.set()
        threading.Thread(target=read_stop, daemon=True).start()
        while not done.wait(.1):
            if session.child.poll() is not None:
                raise RuntimeError("The owned planner stopped unexpectedly.")
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        session.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
