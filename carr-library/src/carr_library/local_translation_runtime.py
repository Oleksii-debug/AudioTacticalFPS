"""Installed, qualified MADLAD setup and ownership for the translation window.

Only complete manifests admitted from actual Windows qualification may launch.
Remembered paths are locators. All model reads and process work run on a worker.
The existing companion controller retains inference, native child and stop rules.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import subprocess
import threading
import time
from types import ModuleType
from uuid import uuid4

from .audio.capture_process import start_owned_process, stop_owned_process
from .audio.jobs import checked_directory, file_identity, verified_reader
from .audio.model_manifest import _read_json_snapshot, local_path, offline_environment
from .installation_lease import application_lease, plain
from .local_companion_settings import remember_companion, selected_companion
from .native_checks import _manifest
from .preferences import preference_file
from .providers import LOCAL_TRANSLATION_PROVIDER, ProviderProfile

# Filled only with the complete manifest from a reviewed actual Windows run.
# Neither the selected package nor a remembered hash can add an admitted value.
QUALIFIED_MANIFESTS = frozenset()
DIRECTORY = "tools/translation-setup"
CONTROLLER_BLOB = "9a3a37a6586e9133e28d0bbf174b7ed8766ad5c3"
PROCESS_HELPER_BLOB = "b5ebe9e69ac0374a6708114f57648bf0804c38e0"
TOOLS = ("madlad_companion.py", "madlad_companion_delivery.py", "windows_companion_process.py")
ORIGIN = "http://127.0.0.1:5000"
MODEL = "Nextcloud-AI/madlad400-3b-mt-ct2-int8"
REVISION = "aa32bbdeba7880eff2096ec044cb155a340a9400"
STARTUP_SECONDS = 420
MAX_LOG = 1024**2


class LocalTranslationUnavailable(RuntimeError):
    """The selected local package is not execution authority for this copy."""


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError("Local translation operation cancelled.")


def _qualified(checksum):
    if type(checksum) is not str or checksum not in QUALIFIED_MANIFESTS:
        raise LocalTranslationUnavailable(
            "This local translation package has not been qualified for this copy.")
    return checksum


def _blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


@contextmanager
def _tools():
    """Read only the fixed sealed tools shipped with this running installation."""
    from .installed_setup import _running_installation
    root, environment = _running_installation()
    with application_lease(prefix=environment), ExitStack() as held:
        manifest_path = root / "bundle-manifest.json"
        held.enter_context(verified_reader(manifest_path))
        manifest = _manifest(root)
        directory = checked_directory(root / DIRECTORY)
        modules = {}
        for name in TOOLS:
            path = directory / name
            info = plain(path)
            if info.st_size > 512 * 1024:
                raise LocalTranslationUnavailable("The shipped translation setup is too large.")
            stream = held.enter_context(verified_reader(path, expected_identity=file_identity(info)))
            raw = stream.read(512 * 1024 + 1)
            if len(raw) != info.st_size or sha256(raw).hexdigest() != manifest["files"].get(DIRECTORY + "/" + name):
                raise LocalTranslationUnavailable("The shipped translation setup changed. Repair this installation.")
            pin = {"madlad_companion.py": CONTROLLER_BLOB,
                   "windows_companion_process.py": PROCESS_HELPER_BLOB}.get(name)
            if pin is not None and _blob(raw) != pin:
                raise LocalTranslationUnavailable("The shipped translation owner differs from its qualified source.")
            module = ModuleType("resonance_installed_" + name.removesuffix(".py"))
            module.__file__ = str(path)
            exec(compile(raw, str(path), "exec"), module.__dict__)
            modules[name] = module.__dict__
        yield modules


def choose_companion(root, *, cancelled=lambda: False):
    """Verify a selected existing package before remembering its machine-local path."""
    from .local_companion_host import admitted_companion_host
    root = local_path(root)
    _, checksum = _read_json_snapshot(root / "companion-manifest.json", max_bytes=16 * 1024**2)
    _qualified(checksum)
    with _tools() as tools, admitted_companion_host(
            "translation", root, expected_manifest_sha256=checksum, cancelled=cancelled):
        report = tools["madlad_companion.py"]["verify"](
            root, expected_sha256=checksum, cancelled=cancelled)
        _cancel(cancelled)
    _cancel(cancelled)
    remember_companion("translation", root, checksum)
    return {"root": str(root), **report, "status": "VERIFIED", "outcome": "SELECTED"}


def install_companion(parts_manifest, destination, *, cancelled=lambda: False):
    """Automatically read the ordered parts and publish a fresh external package."""
    parts_manifest = local_path(parts_manifest)
    with _tools() as tools:
        api = tools["madlad_companion.py"]
        delivery = tools["madlad_companion_delivery.py"]
        record, _ = delivery["_part_record"](parts_manifest, api)
        _qualified(record["companion_manifest_sha256"])
        _cancel(cancelled)
        report = delivery["install"](parts_manifest, destination, cancelled=cancelled)
    # A verified output can survive cancellation, but is never silently selected.
    _cancel(cancelled)
    chosen = choose_companion(destination, cancelled=cancelled)
    return {**report, **chosen, "status": "VERIFIED", "outcome": "INSTALLED"}


def acquire_companion(destination, *, approved=False, cancelled=lambda: False, progress=lambda row: None):
    """Prepare the current qualified profile from its fixed original public inputs."""
    from .local_translation_setup import prepare
    return prepare(destination, approved=approved, cancelled=cancelled, progress=progress)


def ensure_profile(store, ready):
    """Create or reuse one exact local profile without changing other accounts."""
    checksum = _qualified(ready["manifest_sha256"])
    if ready.get("status") != "READY" or ready.get("origin") != ORIGIN:
        raise ValueError("The local translation service is not ready.")
    model = MODEL + "@" + REVISION + "#" + checksum
    for profile in store.profiles():
        if (profile.provider == LOCAL_TRANSLATION_PROVIDER and profile.local
                and profile.endpoint == ORIGIN and profile.model == model
                and profile.capabilities == ("translation",) and not profile.credential_ref):
            return profile
    profile = ProviderProfile("translation-" + uuid4().hex, "MADLAD English ↔ Ukrainian",
                              LOCAL_TRANSLATION_PROVIDER, ORIGIN, model,
                              ("translation",), local=True)
    return store.save(profile)


def _record(path, maximum=65536):
    value, _ = _read_json_snapshot(path, max_bytes=maximum)
    return value


class TranslationOwner:
    """Own the exact console controller through the existing native family API."""
    def __init__(self, root, checksum, *, state_parent=None):
        self.root = Path(root).absolute()
        self.checksum = _qualified(checksum)
        self.state_parent = state_parent
        self.state = self.process = self.ready = self.native = None
        self.readers = []
        self.read_errors = []

    @classmethod
    def selected(cls):
        value = selected_companion("translation")
        if value is None:
            raise LocalTranslationUnavailable("Choose an installed local translation package first.")
        return cls(value["root"], value["manifest_sha256"])

    def _drain(self, pipe, path):
        try:
            with path.open("xb") as stream:
                remaining = MAX_LOG
                read = getattr(pipe, "read1", pipe.read)
                while block := read(4096):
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
        from .local_companion_host import admitted_companion_host
        if self.process is not None or self.state is not None:
            raise RuntimeError("Use one new owner for each translation session.")
        _cancel(cancelled)
        try:
            with _tools() as tools, admitted_companion_host(
                    "translation", self.root, expected_manifest_sha256=self.checksum,
                    cancelled=cancelled) as host:
                api = tools["madlad_companion.py"]
                self.native = tools["windows_companion_process.py"]
                self.native["refuse_occupied_port"](5000)
                api["verify"](self.root, expected_sha256=self.checksum, cancelled=cancelled)
                parent = local_path(self.state_parent if self.state_parent is not None
                                    else preference_file().parent / "TranslationSessions", must_exist=False)
                if parent.is_relative_to(self.root) or self.root.is_relative_to(parent):
                    raise ValueError("Local translation state must be outside its package.")
                parent.mkdir(parents=True, exist_ok=True)
                checked_directory(parent)
                self.state = parent / ("madlad-" + uuid4().hex)
                logs = parent / (self.state.name + "-controller")
                logs.mkdir()
                environment = offline_environment()
                environment.update(OMP_NUM_THREADS="4", OPENBLAS_NUM_THREADS="1")
                command = [str(host["python"]), "-I", "-B", "-X", "utf8", str(host["controller"]),
                           "start", "--state", str(self.state), "--manifest-sha256", self.checksum]
                try:
                    _cancel(cancelled)
                    self.process = start_owned_process(command, cwd=logs, env=environment, stdin_pipe=True)
                    for name in ("stdout", "stderr"):
                        reader = threading.Thread(target=self._drain,
                            args=(getattr(self.process, name), logs / (name + ".log")), daemon=True)
                        self.readers.append(reader)
                        reader.start()
                    deadline = time.monotonic() + STARTUP_SECONDS
                    while True:
                        _cancel(cancelled)
                        if time.monotonic() >= deadline:
                            raise TimeoutError("The local translation controller did not become ready.")
                        if self.process.poll() is not None:
                            raise RuntimeError("The local translation controller exited before readiness.")
                        if self.read_errors:
                            raise RuntimeError("Local translation diagnostics could not be retained.")
                        path = self.state / "ready.json"
                        if path.exists():
                            try:
                                row = _record(path)
                                identity = _record(self.state / "worker-identity.json")
                            except (OSError, ValueError):
                                # The trusted controller writes these bounded
                                # records before closing them. Admit only a
                                # complete stable snapshot, within the same deadline.
                                time.sleep(.05)
                                continue
                            if (type(row) is not dict or row.get("status") != "READY"
                                    or row.get("manifest_sha256") != self.checksum or row.get("origin") != ORIGIN
                                    or type(row.get("pid")) is not int or row["pid"] <= 0
                                    or row.get("languages") != api["CATALOG"]
                                    or identity.get("pid") != row["pid"]
                                    or identity.get("manifest_sha256") != self.checksum
                                    or Path(identity.get("python", "")).resolve() != host["python"].resolve()
                                    or identity.get("device") != "cpu" or identity.get("compute_type") != "int8"
                                    or self.native["listener_owners"](5000) != {("127.0.0.1", row["pid"])}):
                                raise RuntimeError("The local translation owner identity differs from its admitted package.")
                            _cancel(cancelled)
                            if time.monotonic() >= deadline or self.process.poll() is not None:
                                raise TimeoutError("The local translation owner lost its startup boundary.")
                            self.ready = row
                            return dict(row)
                        time.sleep(.05)
                except BaseException:
                    # Keep all admission readers and the host lease until this
                    # exact spawned family is quiescent, including failed startup.
                    self.stop(force=True)
                    raise

        except BaseException:
            # A held-reader close can itself reject a changed installation.
            # It must not strand an already ready external child.
            self.stop(force=True)
            raise

    def running(self):
        return self.process is not None and self.process.poll() is None and self.ready is not None

    def stop(self, *, force=False):
        process = self.process
        if process is None:
            return
        failure = None
        try:
            if not force:
                if process.poll() is not None:
                    raise RuntimeError("The local translator stopped unexpectedly.")
                process.stdin.write(b"\r\n")
                process.stdin.flush()
                process.stdin.close()
                if process.wait(timeout=20) != 0:
                    raise RuntimeError("The local translation controller did not stop normally.")
        except BaseException as error:
            failure = error
        finally:
            stop_owned_process(process)
            for reader in self.readers:
                reader.join(timeout=2)
                if reader.is_alive():
                    raise RuntimeError("Local translation diagnostics have not reached EOF.")
            if process.poll() is None or not getattr(process, "_carr_family_quiescent", False):
                raise RuntimeError("The owned local translation family has not stopped.")
            if self.ready is not None and ("127.0.0.1", self.ready["pid"]) in self.native["listener_owners"](5000):
                raise RuntimeError("The owned local translation listener has not stopped.")
            self.process = None
        if self.read_errors:
            raise RuntimeError("Local translation diagnostics could not be retained.")
        if not force and self.ready is not None:
            stopped = _record(self.state / "stopped.json")
            if stopped != {"status": "STOPPED", "pid": self.ready["pid"], "family_quiescent": True}:
                raise RuntimeError("The local translation controller has no exact normal-stop receipt.")
        if failure is not None:
            raise failure


def main(argv=None):
    """Interactive first-party setup; offline package import is optional."""
    import argparse
    from .local_translation_setup import progress_message
    parser = argparse.ArgumentParser(description="Install the qualified local translator.")
    parser.add_argument("--input", type=Path, help="Optional offline madlad-parts.json.")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--accept-runtime-and-model-licenses", action="store_true")
    parser.add_argument("--interactive", action="store_true")
    args = parser.parse_args(argv)
    if args.input is not None and args.download:
        parser.error("Choose either first-party download or offline package import.")
    if args.interactive:
        if args.output is None:
            args.output = Path(input("Нова окрема папка перекладача: ").strip().strip('"'))
        if args.input is None:
            print("Програма завантажить приблизно 3 ГБ перевірених компонентів і моделі MADLAD.")
            print("Потрібно щонайменше 7 ГіБ вільного місця. Текст бібліотеки не надсилається.")
            print("Оригінальні ліцензії зберігаються в пакеті; модель має відомі мовні помилки.")
            accepted = input("Установити для локального використання на цих умовах? [так/ні]: ").strip().casefold()
            if accepted not in ("так", "т", "yes", "y"):
                print("Установлення скасовано.")
                return 1
            args.download = args.accept_runtime_and_model_licenses = True
    if args.output is None:
        parser.error("--output is required")
    if args.input is not None:
        result = install_companion(args.input, args.output)
    elif args.download and args.accept_runtime_and_model_licenses:
        result = acquire_companion(args.output, approved=True,
            progress=lambda row: print(progress_message(row), flush=True))
    else:
        parser.error("Approve --download --accept-runtime-and-model-licenses or supply --input.")
    print(json.dumps(result, ensure_ascii=True, indent=2))
    print("Локальний перекладач вибрано. Відкрийте переклад у Резонансі й натисніть «Запустити локальний перекладач».")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
