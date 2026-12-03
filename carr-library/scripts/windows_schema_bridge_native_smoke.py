"""Actual source-bound A0 -> A5 bridge -> B6 native qualification.

This receiver consumes already-produced exact artifacts and already-prepared
independent operator hosts. It has no build, wheel install, runtime download or
workflow entry. Run only in an explicitly disposable Windows account after both
selected source lanes have actually passed their complete platform gates.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from hashlib import sha1, sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import traceback
import types
import uuid

HERE = Path(__file__).resolve().parent
CONTROL = HERE.parent.parent
MAX_LOG = 32 * 1024**2
MAX_SECONDS = 7200
ORACLES = {
    "a0": "daf1b6ad2cd6d7efe1d34349a59745c8b41f6fd0",
    "a5": "daf1b6ad2cd6d7efe1d34349a59745c8b41f6fd0",
    "b6": "8e74ae23a7f299824dcee67c326580738be98651",
}
CHECKED = ("carr-library/src", "carr-library/bootstrap", "carr-library/scripts",
           "carr-library/packaging", "carr-library/tests", "carr-library/pyproject.toml")


def contract():
    path = HERE / "schema_bridge_native_contract.py"
    raw = path.read_bytes()
    module = types.ModuleType("_native_bridge_contract")
    module.__file__ = str(path)
    sys.modules[module.__name__] = module
    exec(compile(raw, str(path), "exec", dont_inherit=True), module.__dict__)
    return module


def git(repository, *arguments):
    environment = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    environment.update(GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    command = ["git", "--no-replace-objects", "-c", "core.fsmonitor=false",
               "-C", str(repository), *arguments]
    result = subprocess.run(command, check=True, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, timeout=30, env=environment)
    if len(result.stdout) > 32 * 1024**2 or len(result.stderr) > 1024**2:
        raise ValueError("Read-only source identity exceeded its finite output bound.")
    return result.stdout


def source_identity(c, repository, expected):
    c.plain(repository, directory=True)
    for key, suffix in (("commit", "HEAD"), ("tree", "HEAD^{tree}"),
                        ("source_tree", "HEAD:carr-library/src")):
        actual = git(repository, "rev-parse", "--verify", suffix).decode("ascii").strip()
        if key in expected:
            c.require(actual == expected[key], "The exact native source checkout changed: " + key)
    c.require(not git(repository, "status", "--porcelain=v1", "--untracked-files=all",
                      "--ignored=matching", "--", *CHECKED),
              "Executable source contains changed, untracked or ignored files.")
    return {key: git(repository, "rev-parse", suffix).decode("ascii").strip()
            for key, suffix in (("commit", "HEAD"), ("tree", "HEAD^{tree}"),
                                ("source_tree", "HEAD:carr-library/src"))}


def _committed(c, repository, source, relative):
    raw = c.read_file(repository / relative, 16 * 1024**2)
    blob = sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
    identity = git(repository, "rev-parse", source + ":" + relative).decode("ascii").strip()
    c.require(identity == blob, "A source helper differs from its exact committed blob.")
    return raw, blob


def verify_sources(c, inputs, control_commit):
    """Only read-only Git admission runs before any native application command."""
    c.require(type(control_commit) is str and len(control_commit) == 40
              and all(x in "0123456789abcdef" for x in control_commit),
              "Bind the receiver to one full control commit.")
    control = source_identity(c, CONTROL, {"commit": control_commit})
    result = {"control": control, "builds": {}}
    for build in inputs.builds:
        expected = c.SOURCES[build.role]
        observed = source_identity(c, build.repository, expected)
        raw, identity = _committed(c, build.repository, expected["commit"],
                                   "carr-library/packaging/source_wheel.py")
        c.require(identity == ORACLES[build.role], "The committed wheel oracle is not the reviewed oracle.")
        oracle = types.ModuleType("_native_bridge_wheel_oracle_" + build.role)
        oracle.__file__ = str(build.repository / "carr-library/packaging/source_wheel.py")
        exec(compile(raw, oracle.__file__, "exec", dont_inherit=True), oracle.__dict__)
        actual = oracle.verify_application_wheel(build.wheel.path, build.repository, expected["commit"])
        saved = c.decode(c.read_file(build.wheel_receipt.path, 128 * 1024), 128 * 1024)
        c.require(actual == saved, "The actual committed wheel oracle differs from the supplied receipt.")
        setup = c.decode(c.read_file(build.setup_receipt.path, 128 * 1024), 128 * 1024)
        helpers = {}
        for name, relative in c.HELPERS.items():
            content, _ = _committed(c, build.repository, expected["commit"], relative)
            checksum = sha256(content).hexdigest()
            c.require(checksum == setup["maintenance_sha256"][name],
                      "The installer captured a helper from another source.")
            helpers[name] = dict(path=str(build.repository / relative), sha256=checksum)
        result["builds"][build.role] = dict(source=observed, wheel=actual, helpers=helpers,
                                           oracle_sha256=sha256(raw).hexdigest())
    return result


def _future(c, path):
    path = Path(path).absolute()
    c.require(path != Path(path.anchor) and ".." not in path.parts
              and not str(path).startswith(("\\\\", "//")) and not os.path.lexists(path),
              "Choose a new direct local receiver directory.")
    c.plain(path.parent, directory=True)
    return path


def _separate(c, paths):
    for index, first in enumerate(paths):
        for second in paths[index + 1:]:
            c.require(not first.is_relative_to(second) and not second.is_relative_to(first),
                      "Source, host, runtime input, work and evidence trees must be separate.")


def save(c, path, value):
    return c.write_new(path, c.json_bytes(value), 8 * 1024**2)


def _runtime(c, inputs):
    c.require(os.name == "nt" and sys.flags.isolated and sys.dont_write_bytecode
              and sys.flags.utf8_mode and sys.version_info[:3] == (3, 11, 18),
              "Use Windows x64 CPython 3.11.18 with -I -B -X utf8.")
    import struct
    c.require(struct.calcsize("P") == 8, "Use the actual Windows x64 controller.")
    for name in ("universal-research-library", "carr-library"):
        try:
            importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            continue
        raise ValueError("The independent controller must not contain an installed application.")
    c.require(not any(name == family or name.startswith(family + ".")
                      for name in sys.modules for family in ("carr_library", "bootstrap")),
              "No product module may be imported before exact source admission.")
    expected_dependencies = {"cffi": "2.1.1", "cryptography": "50.0.2", "pycparser": "3.12",
                             "securesystemslib": "1.6.0", "tuf": "7.0.1", "urllib3": "2.8.0",
                             "filelock": "3.29.0"}
    c.require({name: importlib.metadata.version(name) for name in expected_dependencies}
              == expected_dependencies, "Use the existing pinned trusted-client/native-lock closure.")
    root = inputs.build("b6").repository / "carr-library"
    sys.path[:0] = [str(root / "src"), str(root)]
    from carr_library.audio import capture_process
    from carr_library.audio.capture_types import AudioCleanupPending
    path = Path(capture_process.__file__).resolve(strict=True)
    c.require(path == root / "src/carr_library/audio/capture_process.py",
              "The native family owner came from another source.")
    return capture_process, AudioCleanupPending


class Owner:
    """One real native Job family, retained through natural completion or cleanup."""
    def __init__(self, receiver, command, label, maximum):
        self.r, self.command, self.label = receiver, [str(x) for x in command], label
        self.maximum = maximum
        self.child = self.stream = None
        self.path = receiver.report / (label + ".log")
        self.record = dict(label=label, command=self.command, pid=None, exit_code=None,
                           quiescent=False, cleanup_error=None, native_job=True)

    def __enter__(self):
        c = self.r.c
        c.require(not self.path.exists(), "Owned command labels must be unique.")
        self.deadline = time.monotonic() + self.r.remaining(self.maximum)
        # No command, including installers and the staged-lock child, can
        # bypass the fixed base-runtime and both venv bindings.
        self.record["operator_runtime_before"] = self.r.validate_runtime()
        c.require(time.monotonic() < self.deadline, "Runtime admission exhausted the command deadline.")
        try:
            self.stream = self.path.open("xb")
            self.r.processes.append(self.record)
            self.child = self.r.process.start_owned_process(
                self.command, cwd=self.r.work, env=self.r.environment,
                stdout=self.stream, stderr=self.stream)
            self.record["pid"] = self.child.pid
        except BaseException as error:
            # A child already returned by the constructor stays owned even if
            # the following PID/receipt operation fails.
            self.record["error"] = type(error).__name__ + ": " + str(error)
            self.__exit__(type(error), error, error.__traceback__)
            raise
        return self

    def check(self):
        self.r.c.require(time.monotonic() < self.deadline, "The owned command deadline expired.")
        self.r.c.require(self.path.stat().st_size <= MAX_LOG, "The owned command log exceeded its bound.")

    def wait(self):
        while self.child.poll() is None:
            self.check()
            try:
                self.child.wait(timeout=.05)
            except subprocess.TimeoutExpired:
                pass
        # Inno may leave a legitimate descendant after its first phase exits.
        # Keep the actual private Job until that complete family finishes.
        while self.child._active_processes():
            self.check()
            time.sleep(.05)
        self.check()
        self.record["exit_code"] = self.child.returncode
        return self.child.returncode

    def __exit__(self, kind, primary, tb):
        failure = primary
        try:
            if self.child is not None:
                self.r.c.require(self.r.process.stop_owned_process(self.child) is True,
                                  "The actual native family cleanup is incomplete.")
                self.record["quiescent"] = True
        except BaseException as error:
            self.record["cleanup_error"] = type(error).__name__ + ": " + str(error)
            if failure is None:
                failure = error
            else:
                failure.add_note("Native family cleanup also failed: " + repr(error))
        try:
            observed = self.r.validate_runtime()
            self.record["operator_runtime_after"] = observed
            self.r.c.require(observed == self.record["operator_runtime_before"],
                             "The fixed operator runtime changed across an actual native command.")
        except BaseException as error:
            self.record["runtime_error"] = type(error).__name__ + ": " + str(error)
            if failure is None:
                failure = error
            else:
                failure.add_note("Final fixed runtime identity also failed: " + repr(error))
        try:
            if self.stream is not None:
                self.stream.close()
        except BaseException as error:
            self.record["cleanup_error"] = type(error).__name__ + ": " + str(error)
            if failure is None:
                failure = error
            else:
                failure.add_note("Owned command log close also failed: " + repr(error))
        if self.path.exists():
            try:
                self.record["log"] = self.r.c.file_digest(self.path, MAX_LOG)
            except BaseException as error:
                if failure is None:
                    failure = error
                else:
                    failure.add_note("Final owned log observation also failed: " + repr(error))
        if failure is not None and failure is not primary:
            raise failure
        return False


class Receiver:
    def __init__(self, c, inputs, identities, work, report, control_commit, timeout):
        self.c, self.inputs, self.identities = c, inputs, identities
        self.work, self.report, self.control_commit = work, report, control_commit
        self.deadline = time.monotonic() + timeout
        self.process, self.pending_type = _runtime(c, inputs)
        self.processes, self.completed, self.observations = [], [], {}
        self.program, self.data = work / "Installed Україна Ω", work / "Research Україна Ω"
        self.token = uuid.uuid4().hex
        self.owner = dict(schema="carr-native-schema-owner/1", root=str(work), token=self.token,
                          authority="ISOLATED_SYNTHETIC_TEST_ONLY")
        self.environment = {k: v for k, v in os.environ.items()
                            if not k.upper().startswith(("PYTHON", "PIP_"))}
        self.environment.update(PIP_NO_INDEX="1", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                                DO_NOT_TRACK="1", ORT_DISABLE_TELEMETRY="1")
        self.worker = HERE / "schema_bridge_native_worker.py"
        self.worker_sha = sha256(c.read_file(self.worker, 256 * 1024)).hexdigest()
        self.contract_sha = sha256(c.read_file(HERE / "schema_bridge_native_contract.py",
                                              256 * 1024)).hexdigest()
        self.seed = None
        self.before_edits = self.after_recovery = None
        self.install_attempted = False
        self.ordinal = 0

    def validate_runtime(self):
        return self.inputs.recheck_runtime()

    def remaining(self, maximum):
        remaining = self.deadline - time.monotonic()
        self.c.require(remaining > 1, "The complete native scenario deadline expired.")
        return min(maximum, remaining)

    def passed(self, name, value=None):
        index = len(self.completed)
        self.c.require(index < len(self.c.REQUIRED_STEPS) and self.c.REQUIRED_STEPS[index] == name,
                       "The native scenario skipped or reordered a required boundary.")
        self.completed.append(name)
        if value is not None:
            self.observations[name] = value
        save(self.c, self.report / ("phase-" + str(index + 1).zfill(2) + ".json"),
             dict(step=name, status="PASS", observation=value))
        print("SCHEMA_NATIVE_PASS " + name, flush=True)

    def run(self, command, label, maximum=300, expected=0):
        with Owner(self, command, label, maximum) as owner:
            code = owner.wait()
        raw = self.c.read_file(owner.path, MAX_LOG)
        if expected is not None:
            self.c.require(code == expected, "Actual native command failed: " + label)
        return code, raw

    def base_configuration(self):
        return dict(product="res11-native-bridge-" + self.token,
                    anchor_profile="bridge-native-" + self.token,
                    anchor_reference="carr/provider/bridge-native-" + self.token + "/" + self.token,
                    a0_setup_sha256=self.inputs.build("a0").setup.sha256,
                    a5_target_sha256=self.inputs.build("a5").target.sha256,
                    b6_target_sha256=self.inputs.build("b6").target.sha256)

    def worker_request(self, mode, role, label, *, installed=False, configuration=None):
        build = self.inputs.build(role)
        payload = self.c.wheel_payload(build.wheel)
        if installed:
            prefix = self.program / "app/.venv"
            python = prefix / "Scripts/python.exe"
            site = prefix / "Lib/site-packages"
            python_sha = self.c.file_digest(python, 64 * 1024**2)["sha256"]
        else:
            host = self.inputs.host(role)
            python, prefix, site, python_sha = host.python, host.prefix, host.site_packages, host.python_sha256
        cfg = dict(self.base_configuration(), helpers=self.identities["builds"][role]["helpers"])
        if self.seed is not None:
            cfg["seed"] = self.seed
        cfg.update(configuration or {})
        request = dict(schema="carr-native-schema-worker/2", mode=mode, role=role,
                       operator_runtime=None if installed else self.inputs.runtime.value(),
                       pyvenv_cfg=None if installed else dict(path=str(host.pyvenv_cfg.path),
                           bytes=host.pyvenv_cfg.bytes, sha256=host.pyvenv_cfg.sha256),
                       worker_sha256=self.worker_sha, contract_sha256=self.contract_sha,
                       python=str(python), prefix=str(prefix), site_packages=str(site),
                       python_sha256=python_sha, version=build.version, payload=payload,
                       payload_sha256=sha256(self.c.json_bytes(payload)).hexdigest(),
                       source_commit=self.c.SOURCES[role]["commit"], root=str(self.work),
                       owner_sha256=self.owner_sha, owner_token=self.token,
                       program=str(self.program), data=str(self.data),
                       output=str(self.work / "worker-results" / (label + ".json")),
                       configuration=cfg)
        path = self.work / "requests" / (label + ".json")
        checksum = save(self.c, path, request)
        command = [python, "-I", "-B", "-X", "utf8", self.worker, path, checksum]
        return command, request, checksum

    def worker_result(self, request, checksum, label):
        path = Path(request["output"])
        raw = self.c.read_file(path, 4 * 1024**2)
        result = self.c.decode(raw, 4 * 1024**2)
        self.c.require(result.get("schema") == "carr-native-schema-worker-result/1"
                       and result.get("status") == "PASS" and result.get("mode") == request["mode"]
                       and result.get("source_commit") == request["source_commit"]
                       and result.get("request_sha256") == checksum
                       and result.get("payload_sha256") == request["payload_sha256"],
                       "An actual native worker result is absent or mismatched.")
        self.c.write_new(self.report / (label + "-result.json"), raw, 4 * 1024**2)
        return result["result"]

    def worker_run(self, mode, role, label, *, installed=False, configuration=None, maximum=300):
        command, request, checksum = self.worker_request(
            mode, role, label, installed=installed, configuration=configuration)
        self.run(command, label, maximum=maximum)
        return self.worker_result(request, checksum, label)

    def program_identity(self, role, label):
        build = self.inputs.build(role)
        return self.worker_run("program", "a5", label, configuration=dict(
            expected_source=self.c.SOURCES[role]["commit"],
            expected_bundle_sha256=build.bundle_sha256,
            expected_setup_sha256=build.setup.sha256))

    def _bridge_command(self, action, recovery, cache, *, review=None, describe=False):
        host, build = self.inputs.host("a5"), self.inputs.build("a5")
        cfg = self.base_configuration()
        command = [
            host.python, "-I", "-B", "-X", "utf8",
            build.repository / "carr-library/packaging/windows_installer/schema_bridge.py",
            action, "--program", self.program, "--data", self.data,
            "--recovery", recovery, "--cache", cache, "--bridge-source-commit", self.c.A5,
            "--host-wheel", build.wheel.path, "--bootstrap", self.bootstrap,
            "--bootstrap-sha256", self.bootstrap_sha, "--product", cfg["product"],
            "--channel", "synthetic", "--current-build", "2",
            "--anchor-profile", cfg["anchor_profile"], "--anchor-reference", cfg["anchor_reference"],
            "--health-timeout", "300",
        ]
        if action != "recover":
            command += ["--repository", self.repository, "--plan-target", self.plan_target]
        if action == "apply":
            self.c.require(review is not None and review.get("status") == "review-only",
                           "An actual external review is required before apply.")
            command += ["--plan-sha256", review["plan_sha256"],
                        "--package-sha256", review["application"]["sha256"],
                        "--library-sha256", review["library"]["database_sha256"]]
        if describe:
            command.append("--describe-host")
        return command

    def bridge(self, action, recovery, cache, label, *, review=None, status):
        code, raw = self.run(self._bridge_command(action, recovery, cache, review=review),
                             label, maximum=2100 if action == "apply" else 600)
        result, host = self.c.bridge_success(code, raw, action, wheel_sha256=self.inputs.build("a5").wheel.sha256,
                                             expected_status=status)
        save(self.c, self.report / (label + "-parsed.json"), dict(operation=result, host=host))
        return result

    def describe_host(self, recovery, cache, label):
        code, raw = self.run(self._bridge_command("review", recovery, cache, describe=True), label)
        rows = self.c.command_records(raw)
        self.c.require(code == 0 and len(rows) == 1 and rows[0].get("status") == "host-review-only"
                       and rows[0].get("source_commit") == self.c.A5
                       and rows[0].get("wheel_sha256") == self.inputs.build("a5").wheel.sha256
                       and rows[0].get("executable_authority") is False,
                       "The real external bridge host was not independently bound.")
        return rows[0]

    def prepare(self):
        self.work.mkdir(exist_ok=False)
        self.report.mkdir(exist_ok=False)
        (self.work / "requests").mkdir()
        (self.work / "worker-results").mkdir()
        self.owner_sha = save(self.c, self.work / "native-owner.json", self.owner)
        self.repository = self.work / "synthetic publisher"
        self.bootstrap, self.bootstrap_sha, self.plan_target, self.plan_sha = publisher(self)
        save(self.c, self.report / "admission.json",
             dict(input_sha256=self.inputs.input_sha256, identities=self.identities,
                  authority="ISOLATED_SYNTHETIC_TEST_ONLY", a0_kind="source-baseline",
                  production_publisher="NOT_QUALIFIED", application_build="NOT_RUN",
                  host_install="PREEXISTING_REQUIRED"))
        self.passed("all_inputs_admitted")

    def install_baseline(self):
        from_file = self.inputs.build("a0").setup
        copied = self.work / "A0-source-baseline-setup.exe"
        copy_exact(self.c, from_file, copied)
        before = self.c.plain(copied)
        retained, failure = None, None
        try:
            retained = self.c._open_reader(copied)
            for phase in ("before", "after"):
                try:
                    self.c.require(self.c.stamp(os.fstat(retained.fileno())) == self.c.stamp(before)
                                   and self.c.stamp(self.c.plain(copied)) == self.c.stamp(before),
                                   "The retained A0 installer identity changed " + phase + " execution.")
                    retained.seek(0)
                    digest, total = sha256(), 0
                    while block := retained.read(1024 * 1024):
                        total += len(block)
                        self.c.require(total <= from_file.bytes, "The retained A0 installer grew.")
                        digest.update(block)
                    self.c.require((total, digest.hexdigest()) == (from_file.bytes, from_file.sha256)
                                   and self.c.stamp(os.fstat(retained.fileno())) == self.c.stamp(before)
                                   and self.c.stamp(self.c.plain(copied)) == self.c.stamp(before),
                                   "The retained A0 installer bytes changed " + phase + " execution.")
                    if phase == "before":
                        self.install_attempted = True
                        self.run([copied, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-",
                                  "/DIR=" + str(self.program),
                                  "/LOG=" + str(self.report / "install-A0-inno.log")],
                                 "install-A0", maximum=1800)
                except BaseException as error:
                    if failure is None:
                        failure = error
                    else:
                        failure.add_note("Retained installer revalidation also failed: " + repr(error))
        except BaseException as error:
            if failure is None:
                failure = error
            else:
                failure.add_note("Retained installer scope also failed: " + repr(error))
        finally:
            try:
                if retained is not None:
                    retained.close()
            except BaseException as error:
                if failure is None:
                    failure = error
                else:
                    failure.add_note("Retained installer close also failed: " + repr(error))
        if failure is not None:
            raise failure
        observed = self.program_identity("a0", "installed-A0")
        self.passed("a0_source_baseline_installed", observed)
        self.seed = self.worker_run("seed", "a0", "A0-public-seed", installed=True)["data"]
        self.passed("a0_public_data_created", self.seed)
        self.worker_run("anchor-provision", "a0", "test-anchor-provision")

    def ordinary_hop(self):
        source_before = self.worker_run("data-bytes", "a5", "before-ordinary-data")
        result = self.worker_run("ordinary-update", "a0", "ordinary-A0-to-A5", maximum=2100,
            configuration=dict(repository=str(self.repository), bootstrap=str(self.bootstrap),
                               bootstrap_sha256=self.bootstrap_sha,
                               cache=str(self.work / "ordinary cache"),
                               recovery=str(self.work / "ordinary recovery")))
        self.program_identity("a5", "installed-A5")
        self.worker_run("check-old", "a5", "A5-public-after-ordinary", installed=True)
        source_after = self.worker_run("data-bytes", "a5", "after-ordinary-data")
        self.c.require(source_after == source_before, "The same-schema hop changed the original V5 data bytes.")
        self.worker_run("anchor-check", "a5", "anchor-after-ordinary",
                        configuration=dict(expected_sequence=2))
        self.passed("ordinary_a0_to_a5_complete", result)
        refusal = self.worker_run("ordinary-refusal", "a5", "ordinary-A5-refuses-B6",
            configuration=dict(repository=str(self.repository), bootstrap=str(self.bootstrap),
                               bootstrap_sha256=self.bootstrap_sha,
                               cache=str(self.work / "ordinary schema refusal cache")))
        self.passed("ordinary_a5_refuses_schema6", refusal)

    def fault_case(self):
        recovery, cache = self.work / "failed transition", self.work / "failed cache"
        host_before = self.describe_host(recovery, cache, "exact-A5-host-before-fault")
        self.passed("a5_external_host_bound", host_before)
        program_before = self.program_identity("a5", "before-fault-program")
        data_before = self.worker_run("data-bytes", "a5", "before-fault-data")
        review = self.bridge("review", recovery, cache, "review-failed-attempt", status="review-only")
        self.c.require(review["plan_sha256"] == self.plan_sha
                       and review["library"]["database_sha256"] == data_before["database"]["sha256"],
                       "The actual external review is not bound to the original V5 image.")
        ready = self.work / "staged-writer-ready.json"
        release = self.work / "staged-writer-release.json"
        blocker_command, blocker_request, blocker_sha = self.worker_request(
            "stage-lock", "a5", "owned-staged-writer", configuration=dict(
                recovery=str(recovery), ready=str(ready), release=str(release), plan_sha256=self.plan_sha))
        handshake = None
        with Owner(self, blocker_command, "owned-staged-writer", 2400) as blocker:
            with Owner(self, self._bridge_command("apply", recovery, cache, review=review),
                       "actual-precommit-health-refusal", 2100) as attempt:
                while not ready.exists():
                    blocker.check()
                    attempt.check()
                    self.c.require(blocker.child.poll() is None and attempt.child.poll() is None,
                                   "The observed staged writer handshake was missed.")
                    time.sleep(.02)
                handshake = self.c.decode(self.c.read_file(ready, 16384), 16384)
                self.c.require(blocker.child.poll() is None and handshake.get("pid") == blocker.child.pid,
                               "The actual staged writer exited before its handshake.")
                self.passed("staged_writer_handshake", handshake)
                code = attempt.wait()
                self.c.require(blocker.child.poll() is None,
                               "The fault writer did not remain alive through apply-family completion.")
            raw = self.c.read_file(attempt.path, MAX_LOG)
            stage = self.data.parent / (".resonance-schema-" + handshake["transaction"]) / "staged-data"
            observed = self.c.fault_observation(code, raw, handshake,
                transaction=handshake["transaction"], live=self.data, stage=stage, plan_sha256=self.plan_sha)
            self.passed("fixed_staged_helper_nonzero", observed)
            save(self.c, release, dict(schema="carr-native-schema-stage-release/1",
                                      transaction=handshake["transaction"], owner_token=self.token))
            self.c.require(blocker.wait() == 0, "The real staged writer did not release normally.")
        self.worker_result(blocker_request, blocker_sha, "owned-staged-writer")
        host_after = self.describe_host(recovery, cache, "exact-A5-host-after-fault")
        self.c.require(host_after == host_before, "The independent A host changed during the failed command.")
        program_after = self.program_identity("a5", "after-fault-program")
        data_after = self.worker_run("data-bytes", "a5", "after-fault-data")
        self.c.require(program_after == program_before and data_after == data_before,
                       "The precommit refusal did not restore exact A program and genuine V5 data bytes.")
        self.worker_run("anchor-check", "a5", "anchor-after-fault",
                        configuration=dict(expected_sequence=2))
        self.passed("precommit_a5_and_v5_restored", dict(program=program_after, data=data_after))
        self.worker_run("check-old", "a5", "restored-A5-reopens", installed=True)
        self.passed("a5_reopens_restored_data")
        recovered = self.bridge("recover", recovery, cache, "recover-rolled-back", status="rolled-back")
        self.passed("rollback_recovery_verified", recovered)
        backup = self.worker_run("backup", "a5", "genuine-pre-migration-backup",
            configuration=dict(backup=recovered["backup"], backup_sha256=recovered["backup_sha256"]))
        self.passed("pre_migration_backup_verified", backup)

    def successful_case(self):
        recovery, cache = self.work / "successful transition", self.work / "successful cache"
        review = self.bridge("review", recovery, cache, "review-fresh-success", status="review-only")
        applied = self.bridge("apply", recovery, cache, "apply-fresh-success", review=review, status="complete")
        self.program_identity("b6", "installed-B6")
        self.worker_run("anchor-check", "a5", "anchor-committed-B6", configuration=dict(expected_sequence=3))
        self.passed("fresh_signed_transition_complete", applied)
        edited = self.worker_run("edit-b", "b6", "actual-installed-B-edits", installed=True)
        self.before_edits = self.worker_run("data-bytes", "a5", "current-B-bytes-before-recovery")
        self.passed("installed_b_public_edits", dict(public=edited, bytes=self.before_edits))
        recovered = self.bridge("recover", recovery, cache, "recover-current-B", status="complete")
        self.after_recovery = self.worker_run("data-bytes", "a5", "current-B-bytes-after-recovery")
        self.c.require(self.before_edits == self.after_recovery,
                       "Committed recovery discarded or changed later B data.")
        self.passed("committed_recovery_preserves_current_bytes",
                    dict(recovered=recovered, current=self.after_recovery))
        reopened = self.worker_run("check-b", "b6", "actual-B-reopens", installed=True)
        self.c.require(reopened == edited, "The reopened installed B did not retain all later edits.")
        self.passed("installed_b_reopens_current_data", reopened)

    def cleanup(self, *, success):
        failures = []
        # Only the exact owned installation may invoke its standard uninstaller.
        try:
            present = registry()
            if present is not None:
                self.c.require(self.install_attempted
                               and Path(present["InstallLocation"]).resolve() == self.program.resolve(),
                               "A foreign installation cannot be removed by this receiver.")
                self.c.plain(self.program / "unins000.exe")
                self.run([self.program / "unins000.exe", "/VERYSILENT", "/SUPPRESSMSGBOXES",
                          "/NORESTART", "/SP-", "/LOG=" + str(self.report / "uninstall-inno.log")],
                         "owned-standard-uninstall", maximum=900)
            self.c.require(registry() is None and not (self.program / "app").exists()
                           and not any((menu_folder() / name).exists()
                                       for name in ("Resonance.lnk", "Repair Resonance.lnk",
                                                    "Uninstall Resonance.lnk")),
                           "The owned standard installation did not uninstall completely.")
            if success:
                self.passed("standard_uninstall_complete")
        except BaseException as error:
            failures.append(error)
        if not failures:
            try:
                if (self.work / "anchor-ownership.json").exists():
                    removed = self.worker_run("anchor-remove", "a5", "remove-owned-test-anchor")
                    self.c.require(removed["removed"] is True, "The owned protected identity remains.")
                if success:
                    self.passed("owned_credential_removed")
            except BaseException as error:
                failures.append(error)
        elif (self.work / "anchor-ownership.json").exists():
            # A failed owned uninstall may still require the genuine protected
            # identity for recovery. Never orphan it by deleting that anchor.
            failures[0].add_note(
                "The owned protected anchor was retained because installation cleanup did not complete.")
        if failures:
            first = failures[0]
            for secondary in failures[1:]:
                first.add_note("Additional receiver cleanup failure: " + repr(secondary))
            raise first


def copy_exact(c, source, destination):
    source.recheck(16 * 1024**3)
    incoming = output = None
    failure = None
    try:
        incoming = c._open_reader(source.path)
        output = Path(destination).open("xb")
        shutil.copyfileobj(incoming, output, 1024 * 1024)
        output.flush()
        os.fsync(output.fileno())
    except BaseException as error:
        failure = error
    for stream in (output, incoming):
        try:
            if stream is not None:
                stream.close()
        except BaseException as error:
            if failure is None:
                failure = error
            else:
                failure.add_note("Owned artifact stream close also failed: " + repr(error))
    if failure is not None:
        raise failure
    c.require(c.file_digest(destination, 16 * 1024**3) ==
              dict(bytes=source.bytes, sha256=source.sha256), "The owned artifact copy changed.")
    source.recheck(16 * 1024**3)


def publisher(receiver):
    """Fresh test keys sign both exact targets and the separate fixed plan."""
    from securesystemslib.signer import CryptoSigner
    from tuf.api.metadata import Metadata, MetaFile, Root, Snapshot, TargetFile, Targets, Timestamp
    c, root = receiver.c, receiver.repository
    (root / "metadata").mkdir(parents=True, exist_ok=False)
    (root / "targets").mkdir()
    signers = {role: CryptoSigner.generate_ed25519()
               for role in ("root", "targets", "snapshot", "timestamp")}
    expires = datetime.now(timezone.utc) + timedelta(days=1)
    md = dict(root=Metadata(Root(expires=expires, consistent_snapshot=True)),
              targets=Metadata(Targets(expires=expires)),
              snapshot=Metadata(Snapshot(expires=expires)),
              timestamp=Metadata(Timestamp(expires=expires)))
    for role, signer in signers.items():
        md["root"].signed.add_key(signer.public_key, role)

    def encode(role):
        md[role].signatures.clear()
        md[role].sign(signers[role])
        return md[role].to_bytes()

    product = receiver.base_configuration()["product"]
    for role, target_name, build_number, schema in (
            ("a5", "bridge.zip", 2, 5), ("b6", "application.zip", 3, 6)):
        build = receiver.inputs.build(role)
        path = root / "targets" / (build.target.sha256 + "." + target_name)
        copy_exact(c, build.target, path)
        target = TargetFile.from_file(target_name, str(path), ["sha256"])
        c.require((target.length, target.hashes["sha256"]) == (build.target.bytes, build.target.sha256),
                  "The signed synthetic application target changed.")
        target.unrecognized_fields["custom"] = dict(
            schema=1, kind="carr-application", product=product, channel="synthetic",
            version=build.version, build=build_number, source_commit=c.SOURCES[role]["commit"],
            data_schema=schema, notes="Isolated native bridge test; no production publisher authority.")
        md["targets"].signed.targets[target_name] = target
    b = receiver.inputs.build("b6")
    plan = dict(schema=1, kind="carr-schema-transition-plan", migration="academic-edition-v5-v6",
        product=product, channel="synthetic",
        bridge=dict(review_protocol=1, build=2, source_commit=c.A5),
        source=dict(schema=5, fingerprint=c.FINGERPRINTS[5]),
        destination=dict(schema=6, fingerprint=c.FINGERPRINTS[6]),
        application=dict(target="application.zip", length=b.target.bytes, sha256=b.target.sha256,
                         version=b.version, build=3, source_commit=c.B6),
        notes="Fresh isolated synthetic signer; source baseline A0 is not a claimed released installer.")
    raw = c.json_bytes(plan)
    plan_target = "transitions/academic-edition-v5-v6.json"
    target = TargetFile.from_data(plan_target, raw)
    target.unrecognized_fields["custom"] = dict(schema=1, kind="carr-schema-transition-plan")
    md["targets"].signed.targets[plan_target] = target
    folder = root / "targets/transitions"
    folder.mkdir()
    (folder / (target.hashes["sha256"] + ".academic-edition-v5-v6.json")).write_bytes(raw)
    bootstrap = encode("root")
    (root / "metadata/1.root.json").write_bytes(bootstrap)
    targets = encode("targets")
    (root / "metadata/1.targets.json").write_bytes(targets)
    md["snapshot"].signed.meta = {"targets.json": MetaFile.from_data(1, targets, ["sha256"])}
    snapshot = encode("snapshot")
    (root / "metadata/1.snapshot.json").write_bytes(snapshot)
    md["timestamp"].signed.snapshot_meta = MetaFile.from_data(1, snapshot, ["sha256"])
    (root / "metadata/timestamp.json").write_bytes(encode("timestamp"))
    bootstrap_path = receiver.work / "synthetic-bootstrap-root.json"
    bootstrap_path.write_bytes(bootstrap)
    save(c, receiver.report / "synthetic-publisher.json", dict(
        authority="ISOLATED_SYNTHETIC_TEST_ONLY", production_publisher=False,
        public_keyids={role: signer.public_key.keyid for role, signer in signers.items()},
        bootstrap_sha256=sha256(bootstrap).hexdigest(), plan_target=plan_target,
        plan_sha256=sha256(raw).hexdigest(), plan=plan))
    return bootstrap_path, sha256(bootstrap).hexdigest(), plan_target, sha256(raw).hexdigest()


def registry():
    import winreg
    name = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{7421E0E1-9394-4A8D-8AF8-DAD3CF947D18}_is1"
    try:
        handle = winreg.OpenKey(winreg.HKEY_CURRENT_USER, name, 0,
                               winreg.KEY_READ | winreg.KEY_WOW64_64KEY)
    except FileNotFoundError:
        return None
    with handle:
        return {key: winreg.QueryValueEx(handle, key)[0]
                for key in ("InstallLocation", "UninstallString", "ModifyPath", "NoModify")}


def menu_folder():
    return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Resonance"


def execute(c, inputs, identities, work, report, control_commit, timeout):
    c.require(registry() is None and not os.path.lexists(menu_folder()),
              "Use a disposable account with no existing Resonance installation or shortcuts.")
    c.require(shutil.disk_usage(work.parent).free >= 8 * 1024**3,
              "The bounded native scenario requires at least 8 GiB free runner disk.")
    receiver = Receiver(c, inputs, identities, work, report, control_commit, timeout)
    failure, result, prepared, scenario_complete = None, None, False, False
    try:
        receiver.prepare()
        prepared = True
        receiver.install_baseline()
        receiver.ordinary_hop()
        receiver.fault_case()
        receiver.successful_case()
        scenario_complete = True
    except BaseException as error:
        failure = error
    if prepared:
        try:
            receiver.cleanup(success=scenario_complete and failure is None)
        except BaseException as error:
            if failure is None:
                failure = error
            else:
                failure.add_note("Receiver cleanup also failed: " + repr(error))
    if failure is None:
        try:
            c.require(all(p.get("quiescent") is True and p.get("cleanup_error") is None
                          for p in receiver.processes), "An owned native family is not settled.")
            receiver.passed("all_owned_children_quiescent")
            repeated = verify_sources(c, inputs, control_commit)
            c.require(repeated == identities, "Exact source/host helpers changed during the native test.")
            for build in inputs.builds:
                for item in (build.wheel, build.wheel_receipt, build.setup, build.setup_receipt,
                             build.target, build.target_receipt):
                    if item is not None:
                        item.recheck(16 * 1024**3)
            inputs.recheck_runtime()
            receiver.passed("inputs_unchanged")
            result = c.final_result(receiver.completed, processes=receiver.processes,
                                    before_edits=receiver.before_edits,
                                    after_recovery=receiver.after_recovery)
        except BaseException as error:
            failure = error
    report_value = dict(result or {}, schema=c.RESULT_SCHEMA, status="FAIL" if failure else "PASS",
                        control_commit=control_commit, input_sha256=inputs.input_sha256,
                        completed=receiver.completed, processes=receiver.processes,
                        observations=receiver.observations,
                        owned_work_retained_for_review=str(work),
                        application_build="NOT_RUN", host_install="PREEXISTING_REQUIRED")
    if failure is not None:
        report_value["error"] = dict(type=type(failure).__name__, message=str(failure),
                                    notes=list(getattr(failure, "__notes__", ())))
    if report.exists():
        try:
            save(c, report / "native-schema-bridge.json", report_value)
        except BaseException as error:
            if failure is None:
                failure = error
            else:
                failure.add_note("Final native receiver evidence also failed: " + repr(error))
    if failure is not None:
        raise failure
    print(json.dumps(dict(schema=c.RESULT_SCHEMA, status="PASS", source_bridge=c.A5,
                          source_b=c.B6, criteria=len(receiver.completed)), ensure_ascii=True), flush=True)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", required=True, type=Path)
    parser.add_argument("--inputs-sha256", required=True)
    parser.add_argument("--control-commit", required=True)
    parser.add_argument("--work", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--timeout", type=int, default=7200)
    parser.add_argument("--disposable-windows-account", action="store_true")
    args = parser.parse_args(argv)
    c = contract()
    # All supplied receipt/byte/host failures stop here before any subprocess.
    raw = c.read_file(args.inputs.absolute(), 2 * 1024**2, expected=args.inputs_sha256)
    inputs = c.admit_inputs(raw)
    c.require(args.disposable_windows_account and type(args.timeout) is int
              and 600 <= args.timeout <= MAX_SECONDS, "Select the explicit bounded disposable native test.")
    work, report = _future(c, args.work), _future(c, args.evidence)
    roots = [work, report, CONTROL.resolve(strict=True),
             *(build.repository.resolve(strict=True) for build in inputs.builds),
             *(host.prefix.resolve(strict=True) for host in inputs.hosts),
             inputs.runtime.root.resolve(strict=True)]
    _separate(c, roots)
    for build in inputs.builds:
        for item in (build.wheel, build.wheel_receipt, build.setup, build.setup_receipt,
                     build.target, build.target_receipt):
            if item is not None:
                c.require(not any(item.path.is_relative_to(path) for path in roots),
                          "Prepared artifacts must be outside source, host, work and evidence trees.")
    c.require(not any(inputs.runtime.archive.path.is_relative_to(path) for path in roots),
              "The fixed archive must stay outside all source, runtime, host and native work roots.")
    identities = verify_sources(c, inputs, args.control_commit)
    execute(c, inputs, identities, work, report, args.control_commit, args.timeout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
