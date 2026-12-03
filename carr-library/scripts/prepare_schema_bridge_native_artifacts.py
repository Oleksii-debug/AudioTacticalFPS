"""Prepare the exact three native bridge roles after actual source qualification.

This builds source-bound private test artifacts and separate A operator hosts.
It never launches a Resonance setup, updater, uninstall command or database.
The build action requires explicit consent and the complete original source
proofs. Its output is input to the separately invoked native receiver.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
import importlib.metadata as metadata
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import stat
import sys
import tarfile
import time
from types import SimpleNamespace
import urllib.parse
import urllib.request
from zipfile import ZipFile, ZIP_STORED, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
CONTROL = HERE.parent.parent
INPUT_SCHEMA = "carr-schema-bridge-preparation-input/1"
RESULT_SCHEMA = "carr-schema-bridge-artifacts/1"
MIN_FREE = 16 * 1024**3
RESERVE = 2 * 1024**3
MAX_ARCHIVE = 512 * 1024**2
MAX_EXPANDED = 2 * 1024**3
BUILD_TOOLS = {"setuptools": "84.2.1", "wheel": "0.48.0", "packaging": "26.4"}
OPERATOR_LOCK_BLOB = "e3f6eda5976e867abe7267c04e0b867b1fd16f7a"
OPERATOR_REQUIREMENT = (b"packaging==26.4 "
    b"--hash=sha256:81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2\n")
TOOL_BLOBS = {
    "packaging/windows-python.json": "3945fc762a831fcf59c66a5f8afe88f7fef6c97a",
    "packaging/native-launcher/toolchain.lock.json": "75e7cc434ef2a50ab3f08fd1d0ab1a5b9eaedf91",
    "packaging/windows_installer/toolchain.lock.json": "5092ad9c032b5b497f00b841295263a997534f9c",
}
BUILD_FILES = ("pyproject.toml", "bootstrap", "src", "docs/RUNNING.md")
PHASES = ("tools", "a0-build", "a5-build", "b6-build", "a0-host", "a5-host", "input-admission")
HELPER_PATHS = {
    "launcher": "packaging/native-launcher/build_launcher.py",
    "launcher-probe": "packaging/native-launcher/probe_windows.py",
    "bundle": "packaging/build_windows_bundle.py",
    "setup": "packaging/windows_installer/build_setup.py",
    "target": "packaging/windows_installer/create_update_target.py",
}
HELPER_BOOTSTRAP = (
    "import runpy,sys;from pathlib import Path;"
    "project=Path(sys.argv[1]);script=Path(sys.argv[2]);"
    "sys.path[:0]=[str(script.parent),str(project / 'src'),str(project)];"
    "sys.argv=sys.argv[2:];runpy.run_path(str(script),run_name='__main__')"
)
ALLOWED_HOSTS = {
    "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com",
    "github-releases.githubusercontent.com", "ziglang.org",
}


def load_local(name, filename):
    path = HERE / filename
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


native = load_local("_schema_artifacts_native", "windows_schema_bridge_native_smoke.py")
c = native.contract()


@contextmanager
def closing_primary(stream):
    first = None
    try:
        yield stream
    except BaseException as error:
        first = error
        raise
    finally:
        try:
            stream.close()
        except BaseException as error:
            if first is None:
                raise
            first.add_note("Secondary owned file close failure: " + repr(error))


@dataclass(frozen=True)
class SourceInputs:
    repositories: tuple[tuple[str, Path], ...]
    qualifications: tuple
    qualification_value: dict
    input_sha256: str

    def build(self, role):
        # This is a source view for the unchanged source-owned process loader.
        # It is deliberately not a BuildInput, VerifiedPackage or install permit.
        return SimpleNamespace(repository=dict(self.repositories)[role])


def admit_request(raw):
    value = c.decode(raw)
    c.object_fields(value, ("schema", "authority", "repositories", "qualification"),
                    "artifact preparation input")
    c.require(value["schema"] == INPUT_SCHEMA
              and value["authority"] == "ISOLATED_SYNTHETIC_TEST_ONLY",
              "Select the exact isolated artifact preparation contract.")
    c.object_fields(value["repositories"], c.SOURCES, "exact source repositories")
    paths = []
    for role in c.SOURCES:
        text = value["repositories"][role]
        c.require(type(text) is str and "\x00" not in text, "Invalid exact source path.")
        path = Path(text)
        c.plain(path, directory=True)
        paths.append((role, path))
    native._separate(c, [path for _, path in paths])
    # All missing, rebound or incomplete source proofs stop before any command.
    qualifications = c.admit_qualifications(value["qualification"])
    return SourceInputs(tuple(paths), qualifications, value["qualification"], sha256(raw).hexdigest())


def artifact(path, maximum=16 * 1024**3):
    result = c.file_digest(path, maximum)
    c.require(result["bytes"] > 0, "A required prepared artifact is empty.")
    return dict(path=str(path), **result)


def save(path, value):
    return c.write_new(path, c.json_bytes(value), 8 * 1024**2)


def source_admission(inputs, control_commit):
    result = {"control": native.source_identity(c, CONTROL, {"commit": control_commit}), "roles": {}}
    for role, repository in inputs.repositories:
        result["roles"][role] = native.source_identity(c, repository, c.SOURCES[role])
        for relative, expected in TOOL_BLOBS.items():
            _, blob = native._committed(c, repository, c.SOURCES[role]["commit"], "carr-library/" + relative)
            c.require(blob == expected, "A selected role changes a reviewed public tool pin.")
        _, blob = native._committed(c, repository, c.SOURCES[role]["commit"],
                                    "carr-library/packaging/source_wheel.py")
        c.require(blob == native.ORACLES[role], "The selected role has another wheel oracle.")
        _, blob = native._committed(c, repository, c.SOURCES[role]["commit"],
                                    "carr-library/packaging/windows-sync-test-cp311.lock")
        c.require(blob == OPERATOR_LOCK_BLOB, "The exact independent-host tool pin changed.")
    return result


def allowed_url(value):
    item = urllib.parse.urlsplit(value)
    c.require(item.scheme == "https" and item.hostname in ALLOWED_HOSTS
              and not item.username and not item.password and item.port in (None, 443)
              and not item.fragment, "Public tool acquisition left its fixed HTTPS hosts.")
    return value


class Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, newurl):
        return super().redirect_request(request, response, code, message, headers, allowed_url(newurl))


def download(row, destination, deadline, *, opener=None):
    c.require(type(row) is dict and type(row.get("sha256")) is str,
              "A fixed public archive digest is required.")
    expected = c.checksum(row["sha256"])
    exact = row.get("bytes")
    if exact is not None:
        c.integer(exact, 1, MAX_ARCHIVE)
    bound = exact if exact is not None else MAX_ARCHIVE
    opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), Redirects())
    request = urllib.request.Request(allowed_url(row["url"]), headers={"Accept-Encoding": "identity"})
    response = opener.open(request, timeout=30)
    count, digest = 0, sha256()
    with closing_primary(response), closing_primary(Path(destination).open("xb")) as output:
        c.require(response.status == 200
                  and response.headers.get("Content-Encoding", "identity") == "identity",
                  "Expected the complete unencoded public archive.")
        allowed_url(response.geturl())
        while True:
            c.require(time.monotonic() < deadline, "Public archive acquisition exceeded its deadline.")
            block = response.read(min(1024**2, bound - count + 1))
            if not block:
                break
            count += len(block)
            c.require(count <= bound, "The public archive exceeded its fixed byte bound.")
            c.require(output.write(block) == len(block), "Incomplete public archive write.")
            digest.update(block)
        output.flush()
        os.fsync(output.fileno())
    c.require(count > 0 and (exact is None or count == exact) and digest.hexdigest() == expected,
              "Public archive bytes differ from the selected source pin.")
    observed = artifact(Path(destination), bound)
    c.require((observed["bytes"], observed["sha256"]) == (count, expected),
              "The retained archive differs from its verified download bytes.")
    return observed


def member_path(name):
    c.require(type(name) is str and name and "\\" not in name and ":" not in name
              and "\x00" not in name and not name.startswith("/") and "//" not in name,
              "An archive member has an unsafe local name.")
    parts = name.rstrip("/").split("/")
    reserved = {"con", "prn", "aux", "nul",
                *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
    c.require(all(part not in ("", ".", "..") and not part.endswith((" ", "."))
                  and part.split(".")[0].casefold() not in reserved
                  and not any(char in '<>"|?*' or ord(char) < 32 or 127 <= ord(char) < 160
                              for char in part) for part in parts),
              "An archive member aliases a Windows path.")
    return PurePosixPath(*parts)


def expand_archive(archive, destination, *, kind, expected, root=None):
    """Extract only bounded ordinary members from one already admitted archive."""
    c.require(c.file_digest(archive, MAX_ARCHIVE) == expected,
              "The admitted archive changed before extraction.")
    destination.mkdir()
    seen, files, total = {}, {}, 0
    if kind == "zip":
        packed = ZipFile(archive)
    elif kind == "tar":
        packed = tarfile.open(archive, "r:*")
    else:
        raise ValueError("Only the fixed ZIP or tar format is supported.")
    with closing_primary(packed):
        entries = packed.infolist() if kind == "zip" else packed.getmembers()
        c.require(1 <= len(entries) <= 50000, "Archive member count exceeds its bound.")
        for entry in entries:
            name = entry.filename if kind == "zip" else entry.name
            relative = member_path(name)
            if root is not None:
                c.require(relative.parts[0] == root, "The archive has an unexpected top-level directory.")
            directory = entry.is_dir() if kind == "zip" else entry.isdir()
            size = entry.file_size if kind == "zip" else entry.size
            if kind == "zip":
                mode = stat.S_IFMT(entry.external_attr >> 16)
                c.require(not entry.flag_bits & 1 and entry.orig_filename == name
                          and mode in (0, stat.S_IFDIR if directory else stat.S_IFREG)
                          and entry.compress_type in (ZIP_STORED, ZIP_DEFLATED),
                          "Linked, encrypted or unsupported ZIP payload.")
            else:
                c.require(entry.isdir() or entry.isfile(), "Linked or special tar payload.")
            key = relative.as_posix().casefold()
            c.require(key not in seen and type(size) is int and 0 <= size <= 256 * 1024**2
                      and not any(seen.get("/".join(relative.parts[:index]).casefold()) == "file"
                                  for index in range(1, len(relative.parts))),
                      "Duplicate, aliased or oversized archive member.")
            c.require(directory or not any(existing.startswith(key + "/") for existing in seen),
                      "An archive file replaces a previously admitted directory.")
            seen[key] = "directory" if directory else "file"
            total += size
            c.require(total <= MAX_EXPANDED, "Archive expansion exceeds its bound.")
            target = destination.joinpath(*relative.parts)
            if directory:
                c.require(size == 0, "A directory cannot contain hidden archive bytes.")
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            incoming = packed.open(entry) if kind == "zip" else packed.extractfile(entry)
            c.require(incoming is not None, "An archive member could not be opened.")
            copied, hashed = 0, sha256()
            with closing_primary(incoming), closing_primary(target.open("xb")) as output:
                while block := incoming.read(1024**2):
                    copied += len(block)
                    c.require(copied <= size, "An archive member exceeded its declared size.")
                    c.require(output.write(block) == len(block), "Incomplete archive member write.")
                    hashed.update(block)
                output.flush()
            c.require(copied == size, "An archive member is incomplete.")
            files[relative.as_posix()] = dict(bytes=copied, sha256=hashed.hexdigest())
    c.require(c.file_digest(archive, MAX_ARCHIVE) == expected,
              "The admitted archive changed during extraction.")
    verify_files(destination, files)
    return files


def observed_files(root, *, maximum_files=50000, maximum_bytes=MAX_EXPANDED):
    c.plain(root, directory=True)
    actual, total = {}, 0
    for path in sorted(root.rglob("*")):
        info = path.lstat()
        if stat.S_ISDIR(info.st_mode):
            c.plain(path, directory=True)
        else:
            row = c.file_digest(path, maximum_bytes)
            total += row["bytes"]
            c.require(len(actual) < maximum_files and total <= maximum_bytes,
                      "An observed file inventory exceeded its finite bound.")
            actual[path.relative_to(root).as_posix()] = row
    return actual


def verify_files(root, expected):
    actual = observed_files(root)
    c.require(actual == expected, "An extracted tool/source file inventory changed.")
    return actual


def require_prepared_sequence(completed, processes):
    c.require(tuple(completed) == PHASES[:-1], "Every fixed build/host phase must complete before input publication.")
    c.require(type(processes) is list and len(processes) > 0 and all(
        type(row) is dict and row.get("quiescent") is True
        and type(row.get("exit_code")) is int and row["exit_code"] == 0
        and type(row.get("pid")) is int and row["pid"] > 0
        and row.get("cleanup_error") is None
        and type(row.get("operator_runtime_before")) is dict and bool(row["operator_runtime_before"])
        and row.get("operator_runtime_after") == row["operator_runtime_before"]
        and row.get("runtime_error") is None
        for row in processes), "Every real preparation family must have settled with its fixed runtime intact.")


def load_committed(role, repository, relative):
    raw, blob = native._committed(c, repository, c.SOURCES[role]["commit"], "carr-library/" + relative)
    module = SimpleNamespace(__file__=str(repository / "carr-library" / relative))
    namespace = {"__file__": module.__file__, "__name__": "_schema_build_" + role + "_" + Path(relative).stem}
    exec(compile(raw, module.__file__, "exec", dont_inherit=True), namespace)
    return SimpleNamespace(**namespace), blob


class Preparation:
    def __init__(self, inputs, identities, root, control_commit, timeout):
        self.c, self.inputs, self.identities = c, inputs, identities
        self.root, self.control_commit = root, control_commit
        self.deadline = time.monotonic() + timeout
        self.process, _ = native._runtime(c, inputs)
        self.processes, self.completed, self.builds, self.hosts = [], [], {}, {}
        self.archives, self.extracted = {}, {}
        self.runtime, self.host_configs = None, {}
        self.repositories = dict(inputs.repositories)
        self.report = root / "logs"
        self.report.mkdir()
        for name in ("tools", "archives", "sources", "artifacts", "receipts", "hosts", "proofs"):
            (root / name).mkdir()
        self.environment = {key: value for key, value in os.environ.items()
                            if not key.upper().startswith(("PYTHON", "PIP_", "GIT_"))
                            and key.upper() not in ("GH_TOKEN", "GITHUB_TOKEN", "GH_READ_TOKEN")}
        self.environment.update(PIP_CONFIG_FILE=os.devnull, PIP_DISABLE_PIP_VERSION_CHECK="1",
                                PIP_NO_INPUT="1", PYTHONDONTWRITEBYTECODE="1",
                                DO_NOT_TRACK="1", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
        self.ordinal = 0

    def validate_runtime(self):
        c.require(self.runtime is not None, "An owned preparation command requires the pinned base.")
        observed = self.runtime.recheck()
        rows = []
        for role, (prefix, cfg) in sorted(self.host_configs.items()):
            checked = c.host_configuration(prefix, self.runtime, cfg)
            row = dict(role=role, prefix=str(prefix), pyvenv_cfg_sha256=checked.sha256)
            if role in self.hosts:
                build = c.admit_build(role, self.repositories[role], self.builds[role])
                host = c.admit_host(role, self.hosts[role], build, self.runtime)
                row.update(receipt_sha256=host.receipt.sha256,
                           payload_sha256=host.payload_sha256, python_sha256=host.python_sha256)
            rows.append(row)
        c.require(self.runtime.recheck() == observed, "The preparation base changed during host checks.")
        return dict(runtime=observed, hosts=rows)

    def remaining(self, maximum):
        remaining = self.deadline - time.monotonic()
        c.require(remaining > 1, "The complete preparation deadline expired.")
        c.require(shutil.disk_usage(self.root).free >= RESERVE,
                  "Preparation reached its retained-artifact disk reserve.")
        return min(remaining, maximum)

    def sources_unchanged(self):
        c.require(source_admission(self.inputs, self.control_commit) == self.identities,
                  "A source/helper identity changed during preparation.")
        for proof in self.inputs.qualifications:
            proof.recheck(4 * 1024**2)

    def run(self, arguments, label, *, cwd=None, maximum=900):
        self.remaining(maximum)
        self.ordinal += 1
        label = str(self.ordinal).zfill(2) + "-" + label
        view = SimpleNamespace(c=c, report=self.report, work=cwd or self.root,
            environment=self.environment, process=self.process, processes=self.processes,
            remaining=self.remaining, validate_runtime=self.validate_runtime)
        owner = native.Owner(view, arguments, label, maximum)
        first, result = None, None
        try:
            with owner:
                code = owner.wait()
            c.require(code == 0, "An actual preparation command failed: " + label)
            result = c.read_file(owner.path, native.MAX_LOG)
        except BaseException as error:
            first = error
        finally:
            try:
                save(self.report / (label + ".json"), owner.record)
            except BaseException as error:
                if first is None:
                    first = error
                else:
                    first.add_note("Preparation command receipt also failed: " + repr(error))
        if first is not None:
            raise first
        return result

    def python(self, *arguments, executable=None, label, cwd=None, maximum=900):
        return self.run([str(executable or sys.executable), "-I", "-B", "-X", "utf8", *arguments],
                        label, cwd=cwd, maximum=maximum)

    def passed(self, phase, observation):
        save(self.root / "receipts" / (phase + ".json"), observation)
        self.completed.append(phase)
        print("SCHEMA_ARTIFACT_PHASE " + json.dumps(
            dict(phase=phase, status="PASS", source_only=False,
                 managed_installation="NOT_RUN"), ensure_ascii=True), flush=True)



    def helper(self, role, name, *arguments, maximum=900):
        self.sources_unchanged()
        project = self.repositories[role] / "carr-library"
        script = project / HELPER_PATHS[name]
        raw = self.python("-c", HELPER_BOOTSTRAP, str(project), str(script),
                          *(str(item) for item in arguments),
                          label=role + "-" + name, maximum=maximum)
        self.sources_unchanged()
        return raw

    def tools(self):
        repository = self.repositories["b6"]
        project = repository / "carr-library"
        pins = {}
        for relative, expected in TOOL_BLOBS.items():
            raw, observed = native._committed(c, repository, c.SOURCES["b6"]["commit"],
                                              "carr-library/" + relative)
            c.require(observed == expected, "The public tool lock changed.")
            pins[relative] = c.decode(raw)
        python_pin = pins["packaging/windows-python.json"]["download"]
        zig_pin = pins["packaging/native-launcher/toolchain.lock.json"]["x86_64-windows"]
        self.python_archive = self.root / "archives/cpython.tar.gz"
        self.zig_archive = self.root / "archives/zig.zip"
        for label, pin, path in (("python", python_pin, self.python_archive),
                                 ("zig", zig_pin, self.zig_archive)):
            self.remaining(900)
            self.archives[label] = download(pin, path, self.deadline)
        python_root, zig_root = self.root / "tools/python", self.root / "tools/zig"
        for label, path, root, kind, prefix in (
            ("python", self.python_archive, python_root, "tar", "python"),
            ("zig", self.zig_archive, zig_root, "zip", "zig-x86_64-windows-0.14.1"),
        ):
            row = self.archives[label]
            files = expand_archive(path, root, kind=kind,
                expected={key: row[key] for key in ("bytes", "sha256")}, root=prefix)
            self.extracted[label] = (root, files)
            save(self.root / "receipts" / (label + "-extracted.json"),
                 dict(archive=row, root=str(root), files=files))
        self.base_python = python_root / "python/python.exe"
        self.runtime = c.admit_runtime(dict(archive=self.archives["python"],
                                           root=str(self.base_python.parent)))
        self.zig = zig_root / "zig-x86_64-windows-0.14.1/zig.exe"
        observed = c.decode(self.python("-c",
            "import json,sys,struct;print(json.dumps(dict(version=list(sys.version_info[:3]),"
            "bits=struct.calcsize('P')*8,implementation=sys.implementation.name,"
            "isolated=bool(sys.flags.isolated),utf8=bool(sys.flags.utf8_mode),"
            "dont_write_bytecode=sys.dont_write_bytecode)))",
            executable=self.base_python, label="pinned-python-observation"))
        c.require(observed == dict(version=[3, 11, 18], bits=64, implementation="cpython",
                    isolated=True, utf8=True, dont_write_bytecode=True), "The admitted Python does not execute as pinned.")
        self.inno_root = self.root / "tools/inno"
        powershell = shutil.which("pwsh.exe")
        c.require(powershell is not None, "The existing PowerShell 7 host is required.")
        self.run([powershell, "-NoLogo", "-NoProfile", "-NonInteractive", "-File",
                  project / "packaging/windows_installer/prepare_inno.ps1",
                  "-OutputDirectory", self.inno_root],
                 "pinned-inno-preparation", maximum=900)
        inno_pin = pins["packaging/windows_installer/toolchain.lock.json"]
        inno_archive = artifact(self.inno_root / "innosetup.exe", MAX_ARCHIVE)
        c.require((inno_archive["bytes"], inno_archive["sha256"]) ==
                  (inno_pin["bytes"], inno_pin["sha256"]), "The retained Inno archive changed.")
        self.archives["inno"] = inno_archive
        self.iscc = self.inno_root / "tools/ISCC.exe"
        self.inno_receipt = self.inno_root / "toolchain-receipt.json"
        inno = c.decode(c.read_file(self.inno_receipt, 64 * 1024))
        c.require(inno.get("schema") == 1 and inno.get("version") == inno_pin["version"]
                  and inno.get("archive_sha256") == inno_pin["sha256"]
                  and inno.get("upstream_signature") == "Valid"
                  and inno.get("publisher") == "Pyrsys B.V."
                  and inno.get("iscc_sha256") == artifact(self.iscc)["sha256"],
                  "The existing signed-tool preparation did not bind the actual compiler.")
        self.operator_lock = self.root / "tools/operator-requirements.txt"
        c.write_new(self.operator_lock, OPERATOR_REQUIREMENT, 1024)
        self.operator_wheels = self.root / "tools/operator-wheels"
        self.operator_wheels.mkdir()
        self.python("-m", "pip", "download", "--index-url", "https://pypi.org/simple",
            "--no-cache-dir", "--only-binary=:all:", "--no-deps", "--require-hashes",
            "-r", str(self.operator_lock), "--dest", str(self.operator_wheels),
            label="independent-host-tool", maximum=300)
        operator_files = observed_files(self.operator_wheels, maximum_files=1, maximum_bytes=8 * 1024**2)
        c.require(len(operator_files) == 1 and all(name.startswith("packaging-26.4-")
                    and name.endswith(".whl") and row["sha256"] ==
                    "81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2"
                    for name, row in operator_files.items()),
                  "The independent host requires exactly the reviewed packaging wheel.")
        self.extracted["operator-wheel"] = (self.operator_wheels, operator_files)
        self.operator_observation = artifact(self.operator_lock, 1024)
        self.sources_unchanged()
        self.passed("tools", dict(public_pins=pins, archives=self.archives, python=observed,
            independent_host_tool=dict(lock=self.operator_observation, files=operator_files,
                                       source_lock_blob=OPERATOR_LOCK_BLOB),
            operator_runtime=self.runtime.recheck(),
            python_executable=artifact(self.base_python), zig_executable=artifact(self.zig),
            inno_receipt=artifact(self.inno_receipt), powershell=artifact(Path(powershell)),
            managed_installation="NOT_RUN"))

    def build_role(self, role):
        self.sources_unchanged()
        repository, expected = self.repositories[role], c.SOURCES[role]
        project = repository / "carr-library"
        target = self.root / "artifacts" / role
        target.mkdir()
        source_tar = self.root / "sources" / (role + ".tar")
        self.run(["git", "--no-replace-objects", "-C", repository, "archive", "--format=tar",
                  "--output", source_tar, expected["commit"],
                  *("carr-library/" + path for path in BUILD_FILES)],
                 role + "-committed-wheel-input", maximum=120)
        source_bytes = artifact(source_tar, MAX_ARCHIVE)
        source_root = self.root / "sources" / role
        source_inventory = expand_archive(source_tar, source_root, kind="tar", root="carr-library",
            expected={key: source_bytes[key] for key in ("bytes", "sha256")})
        save(target / "wheel-input.json", dict(source=expected, archive=source_bytes,
                                               files=source_inventory))
        wheels = target / "application-wheel"
        wheels.mkdir()
        self.python("-m", "pip", "wheel", "--no-index", "--no-deps", "--no-build-isolation",
                    "--no-cache-dir", "--wheel-dir", str(wheels), ".",
                    label=role + "-application-wheel", cwd=source_root / "carr-library")
        selected = list(wheels.iterdir())
        c.require(len(selected) == 1 and selected[0].suffix == ".whl",
                  "The source build must produce exactly one application wheel.")
        wheel = selected[0]
        oracle, oracle_blob = load_committed(role, repository, "packaging/source_wheel.py")
        c.require(oracle_blob == native.ORACLES[role], "Wrong committed wheel oracle.")
        wheel_result = oracle.verify_application_wheel(wheel, repository, expected["commit"])
        wheel_receipt = target / "wheel-source.json"
        save(wheel_receipt, wheel_result)
        wheel_row = artifact(wheel, 64 * 1024**2)
        c.require(wheel_result["wheel_sha256"] == wheel_row["sha256"],
                  "The wheel changed after its committed-source check.")

        for name, lock_relative in (("core", "packaging/windows-cp311.lock"),
                                    ("trusted", "packaging/trusted-client.lock")):
            destination = target / (name + "-wheelhouse")
            destination.mkdir()
            self.python("-m", "pip", "download", "--index-url", "https://pypi.org/simple",
                "--disable-pip-version-check", "--no-cache-dir", "--only-binary=:all:",
                "--no-deps", "--require-hashes", "-r", str(project / lock_relative),
                "--dest", str(destination), label=role + "-" + name + "-wheels", maximum=1200)
            c.require(any(destination.iterdir())
                      and all(path.suffix == ".whl" for path in destination.iterdir()),
                      "Dependency acquisition may contain only locked wheels.")
            save(target / (name + "-wheelhouse.json"),
                 dict(lock=artifact(project / lock_relative, 1024**2),
                      files=observed_files(destination, maximum_files=128, maximum_bytes=2 * 1024**3)))
        launcher = target / "launcher"
        self.helper(role, "launcher", "--zig", self.zig, "--toolchain-archive", self.zig_archive,
                    "--output-dir", launcher, "--build-probe", maximum=1200)
        launcher_report = target / "native-launcher.json"
        self.helper(role, "launcher-probe", "--launcher", launcher / "ResearchLibrary.exe",
            "--child", launcher / "windows_child_probe.exe", "--report", launcher_report,
            maximum=300)
        launcher_result = c.decode(c.read_file(launcher_report, 128 * 1024))
        c.require(launcher_result.get("status") == "passed"
                  and launcher_result.get("native_launcher_execution_verified") is True
                  and launcher_result.get("actual_python_installation_verified") is False,
                  "The actual launcher probe did not complete.")

        bundle = target / "bundle"
        self.helper(role, "bundle", "--wheel", wheel, "--wheelhouse", target / "core-wheelhouse",
            "--lock", project / "packaging/windows-cp311.lock", "--output", bundle,
            "--python-archive", self.python_archive, "--sbom", project / "packaging/windows-sbom.cdx.json",
            "--source-commit", expected["commit"], "--launcher-dir", launcher, maximum=1200)
        bundle_manifest = artifact(bundle / "bundle-manifest.json", 8 * 1024**2)
        bundle_document = c.decode(c.read_file(bundle / "bundle-manifest.json", 8 * 1024**2), 8 * 1024**2)
        c.require(bundle_document.get("source_commit") == expected["commit"]
                  and bundle_document.get("bundled_model") is False
                  and bundle_document.get("bundled_ocr") is False
                  and bundle_document.get("bundled_audio_runtime") is False,
                  "The native bridge uses only the exact transferable core bundle.")
        prepared = target / "setup"
        self.helper(role, "setup", "--bundle", bundle, "--bundle-manifest-sha256",
            bundle_manifest["sha256"], "--output", prepared, "--iscc", self.iscc,
            "--toolchain-receipt", self.inno_receipt, maximum=1500)
        values = dict(wheel=wheel_row, wheel_receipt=artifact(wheel_receipt, 128 * 1024),
            setup=artifact(prepared / "compiled/ResonanceSetup.exe"),
            setup_receipt=artifact(prepared / "setup-build.json", 128 * 1024),
            target=None, target_receipt=None)
        if role != "a0":
            update = target / "update-target"
            self.helper(role, "target", "--prepared", prepared, "--source-commit", expected["commit"],
                        "--output", update, maximum=900)
            values.update(target=artifact(update / "managed-update.zip", 2 * 1024**3),
                          target_receipt=artifact(update / "target-build.json", 128 * 1024))
        build = c.admit_build(role, repository, values)
        # Repeat the independent helper-byte and whole-wheel oracle, not merely
        # this controller's own serialised build fields.
        native.verify_sources(c, SimpleNamespace(builds=(build,)), self.control_commit)
        self.builds[role] = values
        self.sources_unchanged()
        self.passed(role + "-build", dict(role=role, source=expected, artifacts=values,
            native_launcher=launcher_result, app_setup_execution="NOT_RUN",
            production_publisher="NOT_PROVISIONED", authenticode_qualification="NOT_RUN"))

    def prepare_host(self, role):
        c.require(role in ("a0", "a5"), "Only the two independent A operator hosts are prepared.")
        self.sources_unchanged()
        project = self.repositories[role] / "carr-library"
        artifacts = self.root / "artifacts" / role
        prefix = self.root / "hosts" / role
        self.python("-m", "venv", "--without-pip", str(prefix), executable=self.base_python,
                    label=role + "-host-venv", maximum=300)
        interpreter = prefix / "Scripts/python.exe"
        cfg = artifact(prefix / "pyvenv.cfg", 16 * 1024)
        c.host_configuration(prefix, self.runtime, cfg)
        self.host_configs[role] = (prefix, cfg)
        for name, lock, wheels in (
            ("core", project / "packaging/windows-cp311.lock", artifacts / "core-wheelhouse"),
            ("trusted", project / "packaging/trusted-client.lock", artifacts / "trusted-wheelhouse"),
            ("operator", self.operator_lock, self.operator_wheels),
        ):
            # The pip from the exact standalone archive manages a fresh venv;
            # no pip resolver or source build occurs in the target host.
            self.python("-m", "pip", "--python", str(interpreter), "install",
                "--no-index", "--no-deps", "--no-compile", "--require-hashes",
                "--find-links", str(wheels), "-r", str(lock),
                "--report", str(artifacts / (name + "-host-install.json")),
                executable=self.base_python, label=role + "-" + name + "-host", maximum=900)
        wheel = c.admit_file(self.builds[role]["wheel"], 64 * 1024**2)
        self.python("-m", "pip", "--python", str(interpreter), "install",
            "--no-index", "--no-deps", "--no-compile", str(wheel.path),
            "--report", str(artifacts / "application-host-install.json"),
            executable=self.base_python, label=role + "-wheel-host", maximum=300)
        wheel.recheck(64 * 1024**2)
        self.python("-m", "pip", "--python", str(interpreter), "check",
                    executable=self.base_python, label=role + "-host-dependencies", maximum=120)
        receipt = artifacts / "operator-host.json"
        request = artifacts / "operator-host-request.json"
        request_value = dict(schema="carr-schema-bridge-host-observation/2", role=role,
            repository=str(self.repositories[role]), wheel=self.builds[role]["wheel"],
            wheel_receipt=self.builds[role]["wheel_receipt"], prefix=str(prefix),
            operator_runtime=self.runtime.value(), pyvenv_cfg=cfg, control_commit=self.control_commit,
            output=str(receipt))
        request_sha = save(request, request_value)
        self.python(str(Path(__file__).resolve()), "observe-host", "--request", str(request),
            "--request-sha256", request_sha, executable=interpreter,
            label=role + "-host-observation", maximum=300)
        self.hosts[role] = artifact(receipt, 128 * 1024)
        c.admit_host(role, self.hosts[role],
                     c.admit_build(role, self.repositories[role], self.builds[role]), self.runtime)
        self.sources_unchanged()
        self.passed(role + "-host", dict(role=role, receipt=self.hosts[role],
            installation="ISOLATED_OPERATOR_VENV_ONLY", managed_application_installation="NOT_RUN"))

    def final_input(self):
        copied = {}
        def copy_proof(value, labels):
            if type(value) is dict and set(value) == {"path", "bytes", "sha256"}:
                source = c.admit_file(value, 4 * 1024**2)
                destination = self.root / "proofs" / ("-".join(labels) + ".json")
                raw = c.read_file(source.path, 4 * 1024**2, expected=source.sha256)
                c.write_new(destination, raw, 4 * 1024**2)
                source.recheck(4 * 1024**2)
                return artifact(destination, 4 * 1024**2)
            c.require(type(value) is dict, "Unexpected source proof shape.")
            return {key: copy_proof(item, (*labels, key)) for key, item in value.items()}
        copied = copy_proof(self.inputs.qualification_value, ())
        values = dict(schema=c.INPUT_SCHEMA, authority="ISOLATED_SYNTHETIC_TEST_ONLY",
            repositories={role: str(path) for role, path in self.inputs.repositories},
            builds=self.builds, hosts=self.hosts, qualification=copied,
            operator_runtime=self.runtime.value())
        raw = c.json_bytes(values)
        admitted = c.admit_inputs(raw)
        actual = native.verify_sources(c, admitted, self.control_commit)
        for name, row in self.archives.items():
            c.admit_file(row, MAX_ARCHIVE)
        c.admit_file(self.operator_observation, 1024)
        for root, inventory in self.extracted.values():
            verify_files(root, inventory)
        self.sources_unchanged()
        require_prepared_sequence(self.completed, self.processes)
        output = self.root / "native-input.json"
        c.write_new(output, raw, 2 * 1024**2)
        self.passed("input-admission", dict(input=artifact(output, 2 * 1024**2),
            independently_repeated_sources=actual, artifact_hashes="OBSERVED_AFTER_BUILD",
            native_update="NOT_RUN", production_publisher="NOT_PROVISIONED"))
        c.require(tuple(self.completed) == PHASES, "Preparation did not finish its complete fixed sequence.")
        return artifact(output, 2 * 1024**2)


def observe_host(request, expected_digest):
    """Executed by the actual new host; observe packages without importing them."""
    raw = c.read_file(request, 256 * 1024, expected=expected_digest)
    value = c.decode(raw, 256 * 1024)
    c.object_fields(value, ("schema", "role", "repository", "wheel", "wheel_receipt", "prefix",
                            "operator_runtime", "pyvenv_cfg", "control_commit", "output"), "host observation request")
    c.require(value["schema"] == "carr-schema-bridge-host-observation/2"
              and value["role"] in ("a0", "a5"), "Invalid host observation role.")
    c.require(os.name == "nt" and sys.flags.isolated and sys.flags.utf8_mode
              and sys.dont_write_bytecode and sys.version_info[:3] == (3, 11, 18),
              "Use the actual isolated pinned Windows host.")
    role, repository = value["role"], Path(value["repository"])
    runtime = c.admit_runtime(value["operator_runtime"])
    prefix = Path(value["prefix"])
    cfg = c.host_configuration(prefix, runtime, value["pyvenv_cfg"])
    python, site = prefix / "Scripts/python.exe", prefix / "Lib/site-packages"
    c.require(Path(sys.prefix) == prefix and Path(sys.executable) == python
              and Path(sys.base_prefix) == runtime.root
              and Path(sys._base_executable) == runtime.root / "python.exe",
              "The new operator process is not running from its selected fixed base and independent venv.")
    source = native.source_identity(c, repository, c.SOURCES[role])
    control = native.source_identity(c, CONTROL, {"commit": value["control_commit"]})
    wheel = c.admit_file(value["wheel"], 64 * 1024**2)
    receipt = c.admit_file(value["wheel_receipt"], 128 * 1024)
    oracle, blob = load_committed(role, repository, "packaging/source_wheel.py")
    c.require(blob == native.ORACLES[role], "Wrong committed host wheel oracle.")
    source_result = oracle.verify_application_wheel(wheel.path, repository, c.SOURCES[role]["commit"])
    c.require(source_result == c.decode(c.read_file(receipt.path, 128 * 1024), 128 * 1024),
              "The observed host wheel receipt differs from the complete committed oracle.")
    expected = c.wheel_payload(wheel)
    actual = {family + "/" + name: row for family in ("carr_library", "bootstrap")
              for name, row in c.inventory(site / family).items()}
    c.require(actual == expected, "The actual installed operator packages differ from the selected wheel.")
    for family in ("carr_library", "bootstrap"):
        spec = importlib.util.find_spec(family)
        c.require(spec is not None and spec.origin is not None
                  and Path(spec.origin) == site / family / "__init__.py",
                  "An operator package would resolve outside the admitted host.")
    distribution = metadata.distribution("universal-research-library")
    c.require(distribution.version == source_result["project_version"]
              and Path(distribution.locate_file("")) == site,
              "The actual operator distribution metadata came from another host.")
    c.require(native.source_identity(c, repository, c.SOURCES[role]) == source
              and native.source_identity(c, CONTROL, {"commit": value["control_commit"]}) == control,
              "Source changed during host observation.")
    result = dict(schema=c.HOST_SCHEMA, source_commit=c.SOURCES[role]["commit"],
        wheel_sha256=wheel.sha256, python=str(python), prefix=str(prefix), site_packages=str(site),
        python_sha256=artifact(python)["sha256"], python_version=list(sys.version_info[:3]),
        payload_sha256=sha256(c.json_bytes(actual)).hexdigest(), runtime_root=str(runtime.root),
        pyvenv_cfg=dict(path=str(cfg.path), bytes=cfg.bytes, sha256=cfg.sha256))
    runtime.recheck()
    cfg.recheck(16 * 1024)
    c.require(c.read_file(request, 256 * 1024, expected=expected_digest) == raw,
              "The observed host request changed.")
    save(Path(value["output"]), result)
    print(json.dumps(result, ensure_ascii=True), flush=True)
    return result


def build(arguments):
    c.require(arguments.allow_application_build_and_host_preparation is True,
              "Explicit source-qualified application build and isolated host preparation is required.")
    raw = c.read_file(arguments.input, 2 * 1024**2, expected=arguments.input_sha256)
    inputs = admit_request(raw)
    # This is still read-only admission; no acquisition/build command precedes it.
    identities = source_admission(inputs, arguments.control_commit)
    c.require({name: metadata.version(name) for name in BUILD_TOOLS} == BUILD_TOOLS,
              "Use the existing exact first-party wheel build tool versions.")
    root = native._future(c, arguments.output)
    native._separate(c, [root, CONTROL, *(path for _, path in inputs.repositories)])
    c.require(not any(os.path.lexists(path / ".git") for path in (root, *root.parents)),
              "All new build artifacts and hosts must remain outside Git worktrees.")
    c.require(shutil.disk_usage(root.parent).free >= MIN_FREE,
              "Reserve at least 16 GiB for retained three-role native preparation.")
    c.integer(arguments.timeout, 600, 9000)
    root.mkdir(mode=0o700)
    preparation, first, result, ready_input = None, None, None, None
    try:
        c.write_new(root / "request.json", raw, 2 * 1024**2)
        preparation = Preparation(inputs, identities, root, arguments.control_commit, arguments.timeout)
        preparation.tools()
        for role in c.SOURCES:
            preparation.build_role(role)
        for role in ("a0", "a5"):
            preparation.prepare_host(role)
        ready_input = preparation.final_input()
        result = dict(schema=RESULT_SCHEMA, status="ARTIFACTS_PREPARED",
            request_sha256=inputs.input_sha256, source_identity=identities,
            native_input=ready_input, completed=list(preparation.completed),
            process_records=preparation.processes, managed_installation="NOT_RUN",
            database_access="NOT_RUN", native_update="NOT_RUN",
            production_publisher="NOT_PROVISIONED", authenticode_qualification="NOT_RUN")
    except BaseException as error:
        first = error
    try:
        c.require(source_admission(inputs, arguments.control_commit) == identities,
                  "The original source changed before preparation returned.")
        for proof in inputs.qualifications:
            proof.recheck(4 * 1024**2)
    except BaseException as error:
        if first is None:
            first = error
        else:
            first.add_note("Final source/input observation also failed: " + repr(error))
    if first is not None:
        result = dict(schema=RESULT_SCHEMA, status="FAIL", request_sha256=inputs.input_sha256,
            source_identity=identities, completed=[] if preparation is None else preparation.completed,
            process_records=[] if preparation is None else preparation.processes,
            error=dict(type=type(first).__name__, message=str(first),
                       notes=list(getattr(first, "__notes__", ()))),
            partial_artifacts="RETAINED_AT_OWNED_OUTPUT", managed_installation="NOT_RUN",
            native_update="NOT_RUN", production_publisher="NOT_PROVISIONED")
    try:
        save(root / "preparation.json", result)
    except BaseException as error:
        if first is None:
            first = error
        else:
            first.add_note("Final preparation evidence also failed: " + repr(error))
    if first is not None:
        raise first
    print("SCHEMA_ARTIFACT_PREPARATION " + json.dumps(result, ensure_ascii=True), flush=True)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    prepare = commands.add_parser("build", help="Build only after the exact source proof gate.")
    prepare.add_argument("--input", type=Path, required=True)
    prepare.add_argument("--input-sha256", required=True)
    prepare.add_argument("--control-commit", required=True)
    prepare.add_argument("--output", type=Path, required=True)
    prepare.add_argument("--timeout", type=int, default=7200)
    prepare.add_argument("--allow-application-build-and-host-preparation", action="store_true")
    observe = commands.add_parser("observe-host", help=argparse.SUPPRESS)
    observe.add_argument("--request", type=Path, required=True)
    observe.add_argument("--request-sha256", required=True)
    arguments = parser.parse_args(argv)
    if arguments.action == "observe-host":
        observe_host(arguments.request, arguments.request_sha256)
    else:
        build(arguments)


if __name__ == "__main__":
    main()
