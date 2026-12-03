"""First-party preparation and owned Qwen startup for the installed planner.

Qualified complete manifests are independent execution authority. Remembered
paths alone never authorize a model, and starting the owner grants no task
approval. Every hash, acquisition and process operation belongs on a worker.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import stat
import threading
import time
from types import ModuleType
from uuid import uuid4

from .audio.capture_process import start_owned_process, stop_owned_process
from .audio.jobs import (_replacement_identity, checked_directory, file_identity,
                         publish_noreplace, verified_reader)
from .audio.model_manifest import _complete_inventory, _read_json_snapshot, local_path, offline_environment
from .installation_lease import application_lease, plain
from .local_companion_install import acquire_pinned, install_setup_wheels, run_setup
from .local_companion_settings import remember_companion, selected_companion
from .native_checks import _manifest
from .preferences import preference_file
from .progress import current_progress, report_progress
from .providers import ProviderProfile

# Candidate-only admission for the independently observed relative-path whole
# companion from actual full-f317 Windows run 47176625806 on source 5705f152.
# Raw native receipt: 9adecfea90fec54cacebfb35478ec53b4dfecf1f365f0373a0efb3d0986a4ba1.
# Current installed GUI and the frozen bilingual matrix remain separate gates.
# A selected folder or a regenerated inventory cannot extend this exact set.
QUALIFIED_MANIFESTS = frozenset((
    "064c755b43e0e243aaa2a1ac8991ec4266d414a638788cb6f84dd649b055cdc6",
))
DIRECTORY = "tools/planner-setup/builder"
CONTROLLER_BLOB = "55553bfa69c7066d45e7e7ff69eb4612acbf842f"
PROCESS_HELPER_BLOB = "b5ebe9e69ac0374a6708114f57648bf0804c38e0"
BUILDER_BLOB = "ef53941adf8fe0d652262c9a75d2c1ebb62d476d"
INPUT_LOCK_SHA256 = "426e86d4a46ccf3b7aede47c2d2ca5653f9a0080e53db33cdf6ca38ab5f9f97a"
ORIGIN = "http://127.0.0.1:18089/v1"
MODEL = "qwen2.5-7b-instruct-q4_k_m"
STARTUP_SECONDS = 210  # Same outer allowance as the actual native launcher probe.
MAX_LOG = 1024**2
MAX_WORK_BYTES = 12 * 1024**3
SETUP_FILES = (
    "packaging/build_qwen_companion.py",
    "packaging/build_supplied_asr_companion.py",
    "packaging/build_windows_bundle.py",
    "packaging/prepare_native_runtime.py",
    "packaging/windows-python.json",
    "packaging/setup-dependencies.json",
    "packaging/qwen-owner-inputs.json",
    "packaging/qwen-notices/llama.cpp-LICENSE.txt",
    "packaging/native-runtime/source-lock.json",
    "packaging/native-runtime/pe-compatibility.json",
    "packaging/native-runtime/README.txt",
    "scripts/prepare_supplied_asr.py",
    "scripts/qwen_companion.py",
    "scripts/windows_companion_process.py",
    "src/carr_library/file_publication.py",
    "packaging/runtime-notices/LICENSE.bzip2.txt",
    "packaging/runtime-notices/LICENSE.cpython.txt",
    "packaging/runtime-notices/LICENSE.libffi.txt",
    "packaging/runtime-notices/LICENSE.liblzma.txt",
    "packaging/runtime-notices/LICENSE.libuuid.txt",
    "packaging/runtime-notices/LICENSE.openssl-3.txt",
    "packaging/runtime-notices/LICENSE.sqlite.txt",
    "packaging/runtime-notices/LICENSE.tcl.txt",
    "packaging/runtime-notices/LICENSE.tix.txt",
    "packaging/runtime-notices/SOURCES.json",
    "retained-product/src/carr_library/__init__.py",
    "retained-product/src/carr_library/offline_policy.py",
    "retained-product/src/carr_library/native_file_metadata.py",
    "retained-product/src/carr_library/audio/__init__.py",
    "retained-product/src/carr_library/audio/model_manifest.py",
    "retained-product/src/carr_library/audio/jobs.py",
    "retained-product/src/carr_library/audio/paths.py",
    "retained-product/src/carr_library/audio/capture_process.py",
    "retained-product/src/carr_library/audio/capture_types.py",
    "retained-product/src/carr_library/audio/windows_job.py",
    "retained-product/src/carr_library/audio/cleanup.py",
    "retained-product/src/carr_library/native_runtime.py",
)
SETUP_WHEELS = (
    {"filename": "zstandard-0.25.0-cp311-cp311-win_amd64.whl",
     "url": "https://files.pythonhosted.org/packages/43/a3/c6155f5c1cce691cb80dfd38627046e50af3ee9ddc5d0b45b9b063bfb8c9/zstandard-0.25.0-cp311-cp311-win_amd64.whl",
     "sha256": "daab68faadb847063d0c56f361a289c4f268706b598afbf9ad113cbe5c38b6b2",
     "bytes": 506183, "maximum_bytes": 506183},
    {"filename": "packaging-26.4-py3-none-any.whl",
     "url": "https://files.pythonhosted.org/packages/ba/7b/5504f91c9c2733f693d7759e50ede5d27119d4da7e5836c46d3b5ff81d56/packaging-26.4-py3-none-any.whl",
     "sha256": "81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2",
     "maximum_bytes": 1024**2},
)
_SETUP_BOOTSTRAP = """import pathlib,runpy,sys
import carr_library
app=pathlib.Path(carr_library.__file__).resolve()
tools,script,*arguments=sys.argv[1:]
sys.path.insert(0,tools)
sys.argv=[script,*arguments]
assert pathlib.Path(carr_library.__file__).resolve()==app
runpy.run_path(script,run_name='__main__')
"""


class LocalPlannerUnavailable(RuntimeError):
    """The selected package has not been qualified for this installed product."""


def _cancel(cancelled):
    if cancelled():
        raise InterruptedError("Local planner operation cancelled.")


def _qualified(checksum):
    if type(checksum) is not str or checksum not in QUALIFIED_MANIFESTS:
        raise LocalPlannerUnavailable("This local planner package has not been qualified for this copy.")
    return checksum


def _blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


@contextmanager
def _tools():
    """Hold the installed source closure; load only its two fixed owner helpers."""
    from .installed_setup import _running_installation
    root, environment = _running_installation()
    with application_lease(prefix=environment), ExitStack() as held:
        held.enter_context(verified_reader(root / "bundle-manifest.json"))
        manifest = _manifest(root)
        directory = checked_directory(root / DIRECTORY)
        if _complete_inventory(directory, None, cancelled=lambda: False) != set(SETUP_FILES):
            raise LocalPlannerUnavailable("The shipped planner setup source is incomplete or contains extra files.")
        raw_files = {}
        for name in SETUP_FILES:
            path = directory / name
            info = plain(path)
            if info.st_size > 2 * 1024**2:
                raise LocalPlannerUnavailable("The shipped planner source exceeds its bound.")
            stream = held.enter_context(verified_reader(path, expected_identity=file_identity(info)))
            raw = stream.read(2 * 1024**2 + 1)
            if len(raw) != info.st_size or sha256(raw).hexdigest() != manifest["files"].get(DIRECTORY + "/" + name):
                raise LocalPlannerUnavailable("The shipped planner setup changed. Repair this installation.")
            raw_files[name] = raw
        for name, pin in (("scripts/qwen_companion.py", CONTROLLER_BLOB),
                          ("scripts/windows_companion_process.py", PROCESS_HELPER_BLOB),
                          ("packaging/build_qwen_companion.py", BUILDER_BLOB)):
            if _blob(raw_files[name]) != pin:
                raise LocalPlannerUnavailable("The planner source differs from its reviewed owner and builder.")
        if sha256(raw_files["packaging/qwen-owner-inputs.json"]).hexdigest() != INPUT_LOCK_SHA256:
            raise LocalPlannerUnavailable("The reviewed planner input record changed.")
        modules = {}
        for name in ("qwen_companion.py", "windows_companion_process.py"):
            path = directory / "scripts" / name
            module = ModuleType("resonance_installed_" + name.removesuffix(".py"))
            module.__file__ = str(path)
            exec(compile(raw_files["scripts/" + name], str(path), "exec"), module.__dict__)
            modules[name] = module.__dict__
        yield {"directory": directory, "modules": modules, "raw": raw_files,
               "installation_root": root, "environment": environment}


def choose_companion(root, *, cancelled=lambda: False):
    """Select an exact previously qualified package without running its model."""
    from .local_companion_host import admitted_companion_host
    root = local_path(root)
    _, checksum = _read_json_snapshot(root / "companion-manifest.json", max_bytes=16 * 1024**2)
    _qualified(checksum)
    _observe(lambda: report_progress(phase="Verifying the complete local planner"))
    with _tools() as tools, admitted_companion_host(
            "planner", root, expected_manifest_sha256=checksum, cancelled=cancelled):
        report = tools["modules"]["qwen_companion.py"]["verify"](
            root, expected_sha256=checksum, cancelled=cancelled)
        _cancel(cancelled)
    _cancel(cancelled)
    remember_companion("planner", root, checksum)
    return {"root": str(root), **report, "status": "VERIFIED", "outcome": "SELECTED"}


def _record_for(pin):
    return {name: pin[name] for name in ("url", "sha256", "maximum_bytes", "bytes") if name in pin}



@contextmanager
def _owned_work(parent):
    """Clean only the admitted private directory under its unchanged parent."""
    parent = checked_directory(parent)
    parent_info = parent.stat()
    work = Path(tempfile.mkdtemp(prefix="resonance-planner-setup-", dir=parent))
    info = work.lstat()
    identity = (info.st_dev, info.st_ino)
    primary = None
    try:
        yield work
    except BaseException as error:
        primary = error
        raise
    finally:
        try:
            current_parent = checked_directory(parent).stat()
            current = work.lstat()
            if ((current_parent.st_dev, current_parent.st_ino) != (parent_info.st_dev, parent_info.st_ino)
                    or not stat.S_ISDIR(current.st_mode)
                    or getattr(current, "st_file_attributes", 0) & 0x400
                    or (current.st_dev, current.st_ino) != identity):
                raise RuntimeError("The local setup directory moved or changed; ambiguous files were retained.")
            shutil.rmtree(work)
        except Exception as cleanup:
            if primary is None:
                raise
            primary.add_note("Owned planner staging cleanup also failed: " +
                             type(cleanup).__name__ + ": " + str(cleanup))


def _observe(callback):
    # Presentation is an observer. A broken native progress surface cannot
    # discard verified bytes or turn a completed publication into a retry.
    try:
        return callback()
    except Exception:
        return None


class _PreparationProgress:
    def __init__(self, count, callback):
        self.callback, self.completed = callback, 0
        self.errors = []
        parent = self.observe(current_progress)
        self.batch = (self.observe(lambda: parent.child("Downloading original planner inputs",
                      total=count, unit="files")) if parent is not None else None)

    def observe(self, callback):
        try:
            return callback()
        except Exception as error:
            if len(self.errors) < 4:
                self.errors.append(type(error).__name__ + ": " + str(error)[:256])
            return None

    def __enter__(self):
        return self

    def __exit__(self, kind, error, traceback):
        if error is not None and self.batch is not None:
            self.observe(lambda: self.batch.cancel(str(error)) if isinstance(error, InterruptedError) else self.batch.fail(str(error)))
        return False

    def phase(self, value):
        self.observe(lambda: report_progress(phase=value))

    def acquire(self, pin, path, *, cancelled):
        child = (self.observe(lambda: self.batch.child(path.name, total=pin.get("bytes"), unit="bytes"))
                 if self.batch is not None else None)
        def observed(row):
            if child is not None:
                self.observe(lambda: child.update(completed=row["received_bytes"], phase=row["phase"]))
            if self.callback is not None:
                self.observe(lambda: self.callback(row))
        try:
            result = acquire_pinned(pin, path, cancelled=cancelled, progress=observed)
        except BaseException as error:
            if child is not None:
                self.observe(lambda: child.cancel(str(error)) if isinstance(error, InterruptedError) else child.fail(str(error)))
            if self.batch is not None:
                self.observe(lambda: self.batch.cancel(str(error)) if isinstance(error, InterruptedError) else self.batch.fail(str(error)))
            raise
        if child is not None:
            self.observe(lambda: child.complete(verified=True))
        self.completed += 1
        if self.batch is not None:
            self.observe(lambda: self.batch.update(completed=self.completed))
        return result

    def downloaded(self):
        if self.batch is not None:
            self.observe(lambda: self.batch.complete(verified=True))


def prepare_companion(destination, *, accept_downloads=False, accept_model_license=False,
                      trust_reviewed_runtime=False, cancelled=lambda: False, progress=None, on_status=None):
    """Acquire pinned originals and reuse the reviewed builder on an owned worker.

    No developer Python, model request, supplied executable archive or manual SHA
    is needed. A complete native-qualified inventory must match before the new
    local package is published and remembered.
    """
    from .local_companion_host import admitted_companion_host
    if (accept_downloads is not True or accept_model_license is not True
            or trust_reviewed_runtime is not True):
        raise ValueError("Review and explicitly accept the original downloads, model license and local runtime.")
    if not QUALIFIED_MANIFESTS:
        raise LocalPlannerUnavailable("Local planner preparation awaits its actual Windows qualification.")
    _cancel(cancelled)
    destination = local_path(destination, must_exist=False)
    parent = checked_directory(destination.parent)
    if os.path.lexists(destination):
        raise FileExistsError("Choose a new local planner installation folder.")
    parent_info = parent.stat()
    with _tools() as tools:
        directory, api = tools["directory"], tools["modules"]["qwen_companion.py"]
        if destination.is_relative_to(tools["installation_root"]) or tools["installation_root"].is_relative_to(destination):
            raise ValueError("Keep the local planner separate from the installed application.")
        lock = json.loads(tools["raw"]["packaging/qwen-owner-inputs.json"])
        python_pin = json.loads(tools["raw"]["packaging/windows-python.json"])["download"]
        if python_pin["sha256"] != lock["python_archive_sha256"]:
            raise ValueError("The original interpreter identity changed.")
        model_bytes = sum(row["bytes"] for row in lock["model"]["files"].values())
        if shutil.disk_usage(parent).free < 2 * model_bytes + 1024**3:
            raise ValueError("The selected drive needs space for both original model shards and the prepared copy.")
        observations = _PreparationProgress(len(SETUP_WHEELS) + 3 + len(lock["model"]["files"]), progress)
        observations.phase("Downloading original planner inputs")
        with observations, _owned_work(parent) as work:
            inputs, outputs = work / "inputs", work / "output"
            inputs.mkdir()
            outputs.mkdir()
            wheel_inputs = inputs / "wheels"
            wheel_inputs.mkdir()
            wheel_records = []
            for spec in SETUP_WHEELS:
                result = observations.acquire(_record_for(spec), wheel_inputs / spec["filename"],
                                              cancelled=cancelled)
                wheel_records.append({"path": result["path"], "sha256": spec["sha256"],
                                      "maximum_bytes": spec["maximum_bytes"],
                                      **({"bytes": spec["bytes"]} if "bytes" in spec else {})})
            setup_tools = work / "tools"
            observations.phase("Preparing temporary setup tools")
            install_setup_wheels(sys.executable, wheel_records, setup_tools, cancelled=cancelled)
            observations.phase("Downloading original planner inputs")
            acquired = {}
            for name, pin in (("python.tar.gz", {**python_pin, "maximum_bytes": 512 * 1024**2}),
                              ("llama-b6000.zip", {**lock["runtime"], "maximum_bytes": lock["runtime"]["bytes"]}),
                              ("vc14.conda", {**lock["native_package"], "maximum_bytes": lock["native_package"]["bytes"]})):
                acquired[name] = observations.acquire(_record_for(pin), inputs / name,
                                                     cancelled=cancelled)["path"]
            model = inputs / "model"
            model.mkdir()
            origin = "https://huggingface.co/" + lock["model"]["repository"] + "/resolve/" + lock["model"]["revision"] + "/"
            for name, pin in lock["model"]["files"].items():
                observations.acquire({"url": origin + name, **pin, "maximum_bytes": pin["bytes"]},
                                     model / name, cancelled=cancelled)
            observations.downloaded()
            observations.phase("Preparing the local planner")
            prepared = outputs / "companion"
            environment = offline_environment()
            command = [sys.executable, "-I", "-B", "-X", "utf8", "-c", _SETUP_BOOTSTRAP,
                       str(setup_tools), str(directory / "packaging/build_qwen_companion.py"),
                       "--product-root", str(directory / "retained-product"),
                       "--python-archive", str(acquired["python.tar.gz"]),
                       "--server-archive", str(acquired["llama-b6000.zip"]),
                       "--native-package", str(acquired["vc14.conda"]),
                       "--model", str(model), "--output", str(prepared),
                       "--accept-model-license", "--trust-reviewed-runtime"]
            run_setup(command, cwd=work, env=environment, cancelled=cancelled,
                      timeout=900, max_output_bytes=MAX_WORK_BYTES, watch=(work,),
                      max_staging_files=40960,
                      on_status=(lambda value: observations.observe(lambda: on_status(value))) if on_status is not None else None)
            observations.phase("Verifying the complete local planner")
            identity = _replacement_identity(prepared.lstat())
            _, checksum = _read_json_snapshot(prepared / "companion-manifest.json", max_bytes=16 * 1024**2)
            _qualified(checksum)
            with admitted_companion_host("planner", prepared,
                    expected_manifest_sha256=checksum, cancelled=cancelled):
                report = api["verify"](prepared, expected_sha256=checksum, cancelled=cancelled)
                _cancel(cancelled)
            # Held handles are closed before moving the complete directory on
            # Windows. Publication re-admits that exact stage and destination.
            def publication_cancelled():
                _cancel(cancelled)
                return False
            publish_noreplace(prepared, destination, cancelled=publication_cancelled,
                expected_stage_identity=identity,
                expected_parent_identity=(parent_info.st_dev, parent_info.st_ino))
        _cancel(cancelled)
    # A complete verified publication may survive Stop. It is never selected
    # after cancellation, and a subsequent Choose operation revalidates it.
    chosen = choose_companion(destination, cancelled=cancelled)
    return {**report, **chosen, "status": "VERIFIED", "outcome": "PREPARED", "runtime_started": False,
            **({"progress_observation": "UNAVAILABLE"} if observations.errors else {})}


def ensure_profile(store, ready):
    """Create or reuse an exact local profile; this grants no task approval."""
    checksum = _qualified(ready["manifest_sha256"])
    if ready.get("status") != "READY" or ready.get("origin") != ORIGIN or ready.get("model_id") != MODEL:
        raise ValueError("The admitted local planner is not ready.")
    for profile in store.profiles():
        if (profile.provider == "openai-compatible" and profile.local
                and profile.endpoint == ORIGIN and profile.model == MODEL
                and profile.capabilities == ("llm",) and not profile.credential_ref):
            return profile
    return store.save(ProviderProfile("planner-" + uuid4().hex, "Local Qwen planner",
        "openai-compatible", ORIGIN, MODEL, ("llm",), local=True))


def ensure_translation_profile(store, ready):
    """Save only an inert translation connection for the same qualified server."""
    from .providers import QWEN_TRANSLATION_PROVIDER
    _qualified(ready["manifest_sha256"])
    if ready.get("status") != "READY" or ready.get("origin") != ORIGIN or ready.get("model_id") != MODEL:
        raise ValueError("The admitted local planner is not ready.")
    origin = "http://127.0.0.1:18089"
    for profile in store.profiles():
        if (profile.provider == QWEN_TRANSLATION_PROVIDER and profile.local
                and profile.endpoint == origin and profile.model == MODEL
                and profile.capabilities == ("translation",) and not profile.credential_ref):
            return profile
    return store.save(ProviderProfile("translation-" + uuid4().hex, "Local Qwen translation",
        QWEN_TRANSLATION_PROVIDER, origin, MODEL, ("translation",), local=True))


def _record(path):
    return _read_json_snapshot(path, max_bytes=65536)[0]


class PlannerOwner:
    """Own the fixed console controller and its native server through JobProcess."""
    def __init__(self, root, checksum, *, state_parent=None):
        self.root, self.checksum = Path(root).absolute(), _qualified(checksum)
        self.state_parent = state_parent
        self.state = self.process = self.ready = self.native = None
        self.readers, self.read_errors = [], []

    @classmethod
    def selected(cls):
        value = selected_companion("planner")
        if value is None:
            raise LocalPlannerUnavailable("Choose or prepare a local planner first.")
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
            raise RuntimeError("Use a fresh owner for each local planner session.")
        _cancel(cancelled)
        _observe(lambda: report_progress(phase="Verifying the complete local planner"))
        try:
            with _tools() as tools, admitted_companion_host(
                    "planner", self.root, expected_manifest_sha256=self.checksum,
                    cancelled=cancelled) as host:
                api = tools["modules"]["qwen_companion.py"]
                self.native = tools["modules"]["windows_companion_process.py"]
                self.native["refuse_occupied_port"](18089)
                api["verify"](self.root, expected_sha256=self.checksum, cancelled=cancelled)
                parent = local_path(self.state_parent if self.state_parent is not None
                                    else preference_file().parent / "PlannerSessions", must_exist=False)
                if parent.is_relative_to(self.root) or self.root.is_relative_to(parent):
                    raise ValueError("Planner state must be outside the selected package.")
                parent.mkdir(parents=True, exist_ok=True)
                checked_directory(parent)
                self.state = parent / ("qwen-" + uuid4().hex)
                logs = parent / (self.state.name + "-controller")
                logs.mkdir()
                command = [str(host["python"]), "-I", "-B", "-X", "utf8", str(host["controller"]),
                           "start", "--state", str(self.state), "--manifest-sha256", self.checksum]
                try:
                    _cancel(cancelled)
                    _observe(lambda: report_progress(phase="Loading the local planner"))
                    self.process = start_owned_process(command, cwd=logs, env=offline_environment(), stdin_pipe=True)
                    for name in ("stdout", "stderr"):
                        reader = threading.Thread(target=self._drain,
                            args=(getattr(self.process, name), logs / (name + ".log")), daemon=True)
                        self.readers.append(reader)
                        reader.start()
                    deadline = time.monotonic() + STARTUP_SECONDS
                    while True:
                        _cancel(cancelled)
                        if time.monotonic() >= deadline:
                            raise TimeoutError("The local planner controller did not become ready.")
                        if self.process.poll() is not None:
                            raise RuntimeError("The local planner controller exited before readiness.")
                        if self.read_errors:
                            raise RuntimeError("Local planner diagnostics could not be retained.")
                        path = self.state / "ready.json"
                        if path.exists():
                            try:
                                row = _record(path)
                            except (OSError, ValueError):
                                time.sleep(.05)
                                continue
                            if (type(row) is not dict or row.get("status") != "READY"
                                    or row.get("manifest_sha256") != self.checksum
                                    or row.get("origin") != ORIGIN or row.get("model_id") != MODEL
                                    or type(row.get("pid")) is not int or row["pid"] <= 0
                                    or self.native["listener_owners"](18089) != {("127.0.0.1", row["pid"])}):
                                raise RuntimeError("The local planner identity differs from its admitted owner.")
                            _cancel(cancelled)
                            if time.monotonic() >= deadline or self.process.poll() is not None:
                                raise TimeoutError("The local planner lost its startup boundary.")
                            self.ready = row
                            return dict(row)
                        time.sleep(.05)
                except BaseException:
                    self.stop(force=True)
                    raise
        except BaseException:
            self.stop(force=True)
            raise

    def running(self):
        return self.process is not None and self.process.poll() is None and self.ready is not None

    def translation_profile(self, store, *, cancelled=lambda: False):
        """Keep native ownership; selecting this profile does not contact the model."""
        def owned():
            _cancel(cancelled)
            if (not self.running() or self.ready.get("manifest_sha256") != self.checksum
                    or self.native["listener_owners"](18089) != {("127.0.0.1", self.ready["pid"])}):
                raise LocalPlannerUnavailable("Start the owned local planner before translation.")
        owned()
        profile = ensure_translation_profile(store, self.ready)
        owned()
        return profile

    def stop(self, *, force=False):
        process = self.process
        if process is None:
            return
        failure = None
        try:
            if not force:
                if process.poll() is not None:
                    raise RuntimeError("The local planner stopped unexpectedly.")
                process.stdin.write(b"\r\n")
                process.stdin.flush()
                process.stdin.close()
                if process.wait(timeout=20) != 0:
                    raise RuntimeError("The local planner controller did not stop normally.")
        except BaseException as error:
            failure = error
        finally:
            stop_owned_process(process)
            for reader in self.readers:
                reader.join(timeout=2)
                if reader.is_alive():
                    raise RuntimeError("Local planner diagnostics have not reached EOF.")
            if process.poll() is None or not getattr(process, "_carr_family_quiescent", False):
                raise RuntimeError("The owned local planner family has not stopped.")
            if self.ready is not None and ("127.0.0.1", self.ready["pid"]) in self.native["listener_owners"](18089):
                raise RuntimeError("The owned local planner listener has not stopped.")
            self.process = None
        if self.read_errors:
            raise RuntimeError("Local planner diagnostics could not be retained.")
        if not force and self.ready is not None:
            if _record(self.state / "stopped.json") != {
                    "status": "STOPPED", "pid": self.ready["pid"], "family_quiescent": True}:
                raise RuntimeError("The local planner has no exact normal-stop receipt.")
        if failure is not None:
            raise failure
