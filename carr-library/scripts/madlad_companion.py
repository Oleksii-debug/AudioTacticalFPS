"""Own one admitted local MADLAD service; no model or translation fallback.

The copied service implements the existing HTTP and inference contract unchanged.
This launcher admits its sealed external installation, owns only its new native
process family, and verifies the listening socket belongs to that exact child.
"""
from __future__ import annotations

import argparse
import hashlib
import http.client
import importlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import runpy
import socket
import stat
import sys
import tempfile
import threading
import time

PRODUCT_SHA = "0eb9fa05721885e83b79dd007ed70ddc49909e71"
MODEL_REPOSITORY = "Nextcloud-AI/madlad400-3b-mt-ct2-int8"
MODEL_REVISION = "aa32bbdeba7880eff2096ec044cb155a340a9400"
SERVER_BLOB = "d6c482b18576baf26df6a320f9ae0f97f24bbfda"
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
    "audio/cleanup.py": "f73a023a1078cce32138bfe0d8ba88076f40da4c"
}
MODEL_FILES = {
    "model.bin": "77b9fd9ab97c1259d07089b5f854393dad81bc5fb5647d3f9a5d101c94f40daa",
    "spiece.model": "ef11ac9a22c7503492f56d48dce53be20e339b63605983e9f27d2cd0e0f3922c",
    "config.json": "90fb54962455a4e0a0bc7235c0f063d7e46d9c1a1ae003af8059809abd6aeece",
    "shared_vocabulary.json": "c327551ce3ca6efc7b437e11a267f79979893332dda8a1d146e2c950815193f8",
    "README.md": "2eff7bccfc46f4d54591fcc34a0bed496407cfc104df5e5b883b4d5332ee62b0"
}
PACKAGES = {"ctranslate2": "4.9.1", "sentencepiece": "0.2.3", "numpy": "2.4.6", "pyyaml": "6.0.4"}
CATALOG = [{"code": "en", "name": "English", "targets": ["uk"]},
           {"code": "uk", "name": "Ukrainian", "targets": ["en"]}]
MANIFEST = "companion-manifest.json"
MAX_MANIFEST = 16 * 1024**2
MAX_TOTAL = 8 * 1024**3
MAX_LOG = 1024**2
STARTUP_SECONDS = 300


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


def verify(root, *, expected_sha256=None, cancelled=lambda: False):
    """Verify the complete independent installation with existing product code."""
    from carr_library.audio.model_manifest import (
        _complete_inventory, _digest_snapshot, _read_json_snapshot, _relative, local_path,
    )
    root = local_path(root)
    path = root / MANIFEST
    raw, checksum = _read_json_snapshot(path, max_bytes=MAX_MANIFEST)
    if expected_sha256 is not None and checksum != expected_sha256:
        raise ValueError("The selected companion manifest changed.")
    required = {"schema", "product_sha", "model_repository", "model_revision", "files",
                "license_accepted", "trusted_runtime", "distribution"}
    if (type(raw) is not dict or set(raw) != required
            or raw["schema"] != "resonance-madlad-companion/1"
            or raw["product_sha"] != PRODUCT_SHA
            or raw["model_repository"] != MODEL_REPOSITORY
            or raw["model_revision"] != MODEL_REVISION
            or raw["license_accepted"] is not True or raw["trusted_runtime"] is not True
            or raw["distribution"] != "owner-local-only"):
        raise ValueError("The owner companion admission record is not the reviewed profile.")
    files = raw["files"]
    if type(files) is not dict or not 1 <= len(files) <= 40960:
        raise ValueError("The complete companion inventory is required.")
    for name, digest in files.items():
        _relative(name)
        if type(digest) is not str or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
            raise ValueError("Every companion file needs its exact SHA256.")
    if _complete_inventory(root, path, cancelled=cancelled) != set(files):
        raise ValueError("The companion contains missing or unlisted files.")
    for name, digest in MODEL_FILES.items():
        if files.get("model/" + name) != digest:
            raise ValueError("The model identity differs from the original admitted inputs.")
    for name in ("runtime/python.exe", "madlad_companion.py", "service/res09_madlad_diagnostic.py"):
        if name not in files:
            raise ValueError("The companion executable closure is incomplete.")
    total = 0
    for name, expected in sorted(files.items()):
        actual, size = _digest_snapshot(root / name, cancelled=cancelled,
            max_bytes=MAX_TOTAL - total, expected_root=root, require_unlinked=True)
        if actual != expected:
            raise ValueError("Companion checksum mismatch: " + name)
        total += size
    if _digest_snapshot(path, cancelled=cancelled, require_unlinked=True)[0] != checksum:
        raise ValueError("The companion manifest changed during verification.")
    if _blob(_ordinary_bytes(root / "service/res09_madlad_diagnostic.py", 128 * 1024)) != SERVER_BLOB:
        raise ValueError("The original MADLAD inference service changed.")
    for name, pin in SUPPORT_BLOBS.items():
        if _blob(_ordinary_bytes(root / "support/carr_library" / name, 2 * 1024**2)) != pin:
            raise ValueError("The retained product support source changed: " + name)
    if _blob(_ordinary_bytes(root / "windows_companion_process.py", 128 * 1024)) != "b5ebe9e69ac0374a6708114f57648bf0804c38e0":
        raise ValueError("The shared native socket ownership helper changed.")
    return {"manifest_sha256": checksum, "files": len(files), "bytes": total}


def _host(root):
    if os.name != "nt" or sys.version_info[:3] != (3, 11, 18):
        raise RuntimeError("Use the bundled Windows CPython 3.11.18 interpreter.")
    if Path(sys.executable).resolve() != (Path(root) / "runtime/python.exe").resolve():
        raise RuntimeError("The companion must run in its own admitted interpreter.")


def _ownership():
    path = Path(__file__).with_name("windows_companion_process.py")
    raw = _ordinary_bytes(path, 128 * 1024)
    if _blob(raw) != "b5ebe9e69ac0374a6708114f57648bf0804c38e0":
        raise ValueError("The shared native socket ownership helper changed.")
    module = type(sys)("resonance_companion_native_ownership")
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


def listener_owners(port):
    return _ownership().listener_owners(port)


def refuse_occupied_port(port):
    return _ownership().refuse_occupied_port(port)


def languages(port, *, timeout=.5):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        connection.request("GET", "/languages")
        response = connection.getresponse()
        raw = response.read(65537)
        if response.status != 200 or len(raw) > 65536:
            raise ValueError("The owned service returned invalid discovery data.")
        value = json.loads(raw.decode("utf-8"))
        if value != CATALOG:
            raise ValueError("The owned service language inventory differs.")
        return value
    finally:
        connection.close()


def _json_new(path, value):
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


class CompanionSession:
    """Synchronous owner usable by an existing background job or console."""
    def __init__(self, root, state, *, port=5000, expected_sha256=None):
        self.root, self.state = Path(root).absolute(), Path(state).absolute()
        self.port, self.expected_sha256 = port, expected_sha256
        self.child = None
        self.readers = []
        self.read_errors = []
        self.receipt = None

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

    def start(self, *, cancelled=lambda: False):
        from carr_library.audio.capture_process import start_owned_process
        from carr_library.audio.model_manifest import local_path, offline_environment
        if self.child is not None or self.readers:
            raise RuntimeError("Use one fresh owner for each service session.")
        _host(self.root)
        if cancelled():
            raise InterruptedError("Local translation startup cancelled.")
        refuse_occupied_port(self.port)
        self.receipt = verify(self.root, expected_sha256=self.expected_sha256, cancelled=cancelled)
        self.root = local_path(self.root)
        self.state = local_path(self.state, must_exist=False)
        if (self.state.exists() or self.state.is_relative_to(self.root)
                or self.root.is_relative_to(self.state) or not self.state.parent.is_dir()):
            raise ValueError("Use a new external local session directory.")
        self.state.mkdir()
        environment = offline_environment()
        environment.update(OMP_NUM_THREADS="4", OPENBLAS_NUM_THREADS="1")
        command = [str(self.root / "runtime/python.exe"), "-I", "-B", "-X", "utf8",
                   str(self.root / "madlad_companion.py"), "_worker",
                   "--state", str(self.state), "--port", str(self.port),
                   "--manifest-sha256", self.receipt["manifest_sha256"]]
        try:
            self.child = start_owned_process(command, cwd=self.state, env=environment)
            for name in ("stdout", "stderr"):
                reader = threading.Thread(target=self._drain,
                    args=(getattr(self.child, name), self.state / (name + ".log")), daemon=True)
                self.readers.append(reader)
                reader.start()
            deadline = time.monotonic() + STARTUP_SECONDS
            def require_active():
                if cancelled():
                    raise InterruptedError("Local translation startup cancelled.")
                if time.monotonic() >= deadline:
                    raise TimeoutError("The owned local translation service did not become ready.")
            while True:
                require_active()
                if self.child.poll() is not None:
                    raise RuntimeError("The owned translation service exited before readiness.")
                if self.read_errors:
                    raise RuntimeError("The owned service diagnostics could not be captured.")
                owners = listener_owners(self.port)
                expected = {("127.0.0.1", self.child.pid)}
                if owners and owners != expected:
                    raise RuntimeError("The local port belongs to another process.")
                if owners == expected:
                    catalog = languages(self.port, timeout=min(.5, max(.001, deadline - time.monotonic())))
                    if self.child.poll() is not None or listener_owners(self.port) != expected:
                        raise RuntimeError("The service lost native socket ownership during readiness.")
                    evidence = json.loads(_ordinary_bytes(self.state / "direct-smoke.json", 65536).decode("utf-8"))
                    if (type(evidence) is not list or len(evidence) != 2
                            or [(row.get("source"), row.get("target")) for row in evidence] != [("en", "uk"), ("uk", "en")]
                            or any(type(row.get("output")) is not str or not row["output"].strip()
                                   or row["output"] == row.get("original") for row in evidence)):
                        raise RuntimeError("The actual bilingual startup probe is incomplete.")
                    require_active()
                    result = {**self.receipt, "pid": self.child.pid, "origin": self.origin,
                              "languages": catalog, "status": "READY",
                              "professional_linguistic_acceptance": "FAIL",
                              "api_loaded_weight_attestation": "NOT_ATTESTED"}
                    _json_new(self.state / "ready.json", result)
                    return result
                time.sleep(.05)
        except BaseException:
            self.stop()
            raise

    @property
    def origin(self):
        return "http://127.0.0.1:" + str(self.port)

    def stop(self):
        from carr_library.audio.capture_process import stop_owned_process
        child = self.child
        if child is None:
            return
        stop_owned_process(child)
        if child.poll() is None or ("127.0.0.1", child.pid) in listener_owners(self.port):
            raise RuntimeError("The owned translation service has not stopped.")
        for reader in self.readers:
            reader.join(timeout=2)
            if reader.is_alive():
                raise RuntimeError("Owned service diagnostics have not reached EOF.")
        if self.read_errors:
            raise RuntimeError("Owned service diagnostic capture failed.")
        _json_new(self.state / "stopped.json", {"status": "STOPPED", "pid": child.pid,
                                              "family_quiescent": True})
        self.child = None


def worker(root, state, port, expected_sha256):
    from carr_library.audio.model_manifest import local_path
    _host(root)
    state = local_path(state)
    if state.is_relative_to(root) or root.is_relative_to(state):
        raise ValueError("Worker diagnostics require an external session directory.")
    receipt = verify(root, expected_sha256=expected_sha256)
    actual = {}
    for name, version in PACKAGES.items():
        if importlib.metadata.version(name) != version:
            raise RuntimeError("An installed model dependency differs: " + name)
        module = importlib.import_module("yaml" if name == "pyyaml" else name)
        path = Path(module.__file__).resolve()
        if not path.is_relative_to(root / "runtime"):
            raise RuntimeError("A model dependency escaped the admitted interpreter.")
        actual[name] = {"version": version, "module": str(path)}
    import ctranslate2
    if "int8" not in ctranslate2.get_supported_compute_types("cpu"):
        raise RuntimeError("The admitted CPU int8 runtime is unavailable.")
    _json_new(state / "worker-identity.json", {
        **receipt, "pid": os.getpid(), "python": str(Path(sys.executable).resolve()),
        "packages": actual, "device": "cpu", "compute_type": "int8",
    })
    # Run the exact existing service, including its real bilingual startup
    # inference and unchanged segmentation/EOS/disconnection handling.
    sys.argv = [str(root / "service/res09_madlad_diagnostic.py"),
                "--model", str(root / "model"), "--evidence", str(state / "direct-smoke.json"),
                "--port", str(port)]
    runpy.run_path(sys.argv[0], run_name="__main__")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("verify", "start", "_worker"))
    parser.add_argument("--state", type=Path)
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--manifest-sha256")
    args = parser.parse_args(argv)
    root = Path(__file__).resolve().parent
    bootstrap(root)
    if args.action == "verify":
        print(json.dumps(verify(root, expected_sha256=args.manifest_sha256), ensure_ascii=True))
        return 0
    _host(root)
    if args.action == "_worker":
        if args.state is None or args.manifest_sha256 is None:
            raise ValueError("An owned worker requires its exact session admission.")
        worker(root, args.state, args.port, args.manifest_sha256)
        return 0
    if args.state is None:
        parent = Path(os.environ["LOCALAPPDATA"]) / "Sceneria/Resonance/TranslationSessions"
        from carr_library.audio.model_manifest import local_path
        local_path(parent, must_exist=False)
        parent.mkdir(parents=True, exist_ok=True)
        local_path(parent)
        temporary = tempfile.mkdtemp(prefix="madlad-", dir=parent)
        Path(temporary).rmdir()
        args.state = Path(temporary)
    session = CompanionSession(root, args.state, port=args.port,
                               expected_sha256=args.manifest_sha256)
    try:
        print("Перевірка локального перекладача й запуск моделі. Зупинка — Ctrl+C.", flush=True)
        ready = session.start()
        print("Готово: " + ready["origin"], flush=True)
        print("Англійська ↔ українська. Натисніть Enter, щоб зупинити перекладач.", flush=True)
        done = threading.Event()
        def read_stop():
            try:
                sys.stdin.readline()
            finally:
                done.set()
        threading.Thread(target=read_stop, daemon=True).start()
        while not done.wait(.1):
            if session.child.poll() is not None:
                raise RuntimeError("The owned translation service stopped unexpectedly.")
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        session.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
