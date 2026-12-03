"""Prepare the predetermined local native bundle for the existing Inno installer.

Only the transferable core and this source are embedded in setup. The original
sealed SetupLocalNative helper performs its two explicit pinned downloads; repair
can instead reuse the exact already owned supplement. The unchanged maintenance
transaction installs the fully verified result only after this process returns.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import types


HERE = Path(__file__).absolute().parent
TOOLKIT = "tools/native-setup/"
SOURCE_LOCK_SHA256 = "3785f3f70973df00b4bde67191e67d094fbb0d58b9f2065dcc919a6e1df1a3ad"
MAX_MANIFEST = 32 * 1024**2
MAX_LOG = 4 * 1024**2
PREPARATION_SECONDS = 2 * 180 + 600
SELECTED = {
    "Library/bin/msvcp140.dll": "bin/msvcp140.dll",
    "Library/bin/msvcp140_1.dll": "bin/msvcp140_1.dll",
    "info/licenses/LICENSE.DOCX": "licenses/LICENSE.DOCX",
    "info/licenses/LICENSE.RTF": "licenses/LICENSE.RTF",
    "info/licenses/LICENSE.TXT": "licenses/LICENSE.TXT",
}


def _maintenance():
    spec = importlib.util.spec_from_file_location("resonance_local_native_maintenance", HERE / "maintenance.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


maintenance = _maintenance()


class PreparationCancelled(RuntimeError):
    pass


def _cancel(cancelled):
    if cancelled():
        raise PreparationCancelled("Local preparation was cancelled; the existing application was retained.")


def _decode(raw):
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=maintenance.unique)
    if type(value) is not dict:
        raise ValueError("A bounded setup manifest object is required.")
    return value


def _bytes(path, expected, maximum=MAX_MANIFEST):
    raw = maintenance.read(Path(path), maximum)
    if hashlib.sha256(raw).hexdigest() != maintenance.digest(expected):
        raise ValueError("The predetermined setup input changed: " + Path(path).name)
    return raw


def _directory(path):
    path = Path(path).absolute()
    maintenance.plain(path, directory=True)
    return path.resolve(strict=True)


def _overlap(first, second):
    return first.is_relative_to(second) or second.is_relative_to(first)


def validate_plan(core, core_sha256, target_raw, target_sha256, native_raw, native_sha256):
    """Bind the exact augmented result to the unchanged core and original lock."""
    core = _directory(core)
    document = maintenance.bundle(core, core_sha256)
    if document.get("bundled_native_runtime", False) is not False or any(
            name.split("/", 1)[0].casefold() == "native-runtime" for name in document["files"]):
        raise ValueError("Only the transferable core may be embedded in this setup.")
    for raw, expected in ((target_raw, target_sha256), (native_raw, native_sha256)):
        if len(raw) > MAX_MANIFEST or hashlib.sha256(raw).hexdigest() != maintenance.digest(expected):
            raise ValueError("The independently predetermined manifest identity differs.")
    files = document["files"]
    lock_name = TOOLKIT + "native-runtime/source-lock.json"
    if files.get(lock_name) != SOURCE_LOCK_SHA256:
        raise ValueError("The transferred core selects another native source lock.")
    lock = _decode(_bytes(core / lock_name, SOURCE_LOCK_SHA256))
    selected = lock.get("selected_original_files")
    if type(selected) is not dict or set(selected) != set(SELECTED):
        raise ValueError("The original five-file native selection changed.")
    native_files = {}
    for source, destination in SELECTED.items():
        row = selected[source]
        if (type(row) is not dict or row.get("destination") != destination
                or type(row.get("size")) is not int or row["size"] <= 0):
            raise ValueError("A selected native member changed.")
        native_files[destination] = maintenance.digest(row["sha256"])
    for destination, original in {
            "README.txt": "native-runtime/README.txt",
            "provenance/source-lock.json": "native-runtime/source-lock.json",
            "provenance/pe-compatibility.json": "native-runtime/pe-compatibility.json"}.items():
        name = TOOLKIT + original
        native_files[destination] = maintenance.digest(files[name])
        _bytes(core / name, files[name])
    native = _decode(native_raw)
    expected_native = dict(schema=1, target="Windows x64", use_scope="private-local-installation",
                           source_lock_sha256=SOURCE_LOCK_SHA256, files=native_files)
    if (type(native.get("schema")) is not int
            or json.dumps(native, sort_keys=True) != json.dumps(expected_native, sort_keys=True)):
        raise ValueError("The native manifest exceeds the original eight files and retained notices.")
    expected = dict(document, files=dict(files), bundled_native_runtime=True)
    expected.setdefault("bundled_ocr", False)
    expected["files"].update({"native-runtime/" + name: checksum for name, checksum in
                             dict(native_files, **{"native-manifest.json": native_sha256}).items()})
    target = _decode(target_raw)
    if (type(target.get("schema")) is not int
            or json.dumps(target, sort_keys=True) != json.dumps(expected, sort_keys=True)):
        raise ValueError("Only the exact nine-file native supplement may augment the transferred core.")
    return dict(core=core, core_sha256=core_sha256, core_manifest=document,
                target_raw=target_raw, target_sha256=target_sha256, target_manifest=target,
                native_raw=native_raw, native_sha256=native_sha256,
                native_files=dict(native_files, **{"native-manifest.json": native_sha256}))


def _setup(plan):
    path = plan["core"] / TOOLKIT / "setup_local_native.py"
    checksum = plan["core_manifest"]["files"][TOOLKIT + path.name]
    raw = _bytes(path, checksum, 1024**2)
    module = types.ModuleType("resonance_installer_original_native_setup")
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


def reusable_runtime(plan, root, *, approve_download=False):
    """Reuse exact owned files, or allow an explicitly approved fresh replacement."""
    root = maintenance.location(root)
    info = maintenance.marker(root)
    if info["state"] != "complete":
        return None
    maintenance.owned(root, info["bundle_sha256"], info["setup_sha256"])
    source = root / "app/native-runtime"
    if not os.path.lexists(source):
        return None
    source = _directory(source)
    if maintenance.inventory(source)[0] != plan["native_files"]:
        # Ownership and ordinary-file admission have already succeeded. Never
        # execute or copy this changed supplement into the replacement bundle.
        # The existing repair transaction retains the previous application.
        if approve_download is True:
            return None
        raise ValueError("The installed native supplement changed; approve a fresh download of the original files.")
    _bytes(source / "native-manifest.json", plan["native_sha256"])
    return source


@contextmanager
def owned_work(parent):
    parent = _directory(parent)
    parent_info = parent.stat()
    work = Path(tempfile.mkdtemp(prefix="resonance-inno-native-", dir=parent))
    info = work.stat()
    primary = None
    try:
        yield work
    except BaseException as error:
        primary = error
        raise
    finally:
        try:
            if (not os.path.samestat(parent_info, maintenance.plain(parent, directory=True))
                    or not os.path.samestat(info, maintenance.plain(work, directory=True))):
                raise RuntimeError("The owned preparation directory changed; retain ambiguous paths.")
            shutil.rmtree(work)
        except BaseException as error:
            if primary is None:
                raise
            primary.add_note("Owned preparation cleanup also failed; retained files: " + str(error)[:2048])


def _run_owned(command, work, cancelled, *, process_api=None):
    """Use the existing Job owner; never release its caller's lease while live."""
    _cancel(cancelled)
    api = maintenance._process_api() if process_api is None else process_api
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith(("PYTHON", "PIP_"))}
    environment.update(PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
        PIP_CONFIG_FILE=os.devnull, HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", DO_NOT_TRACK="1")
    log = Path(work) / "preparation.log"
    with log.open("x+b") as output:
        try:
            child = api.JobProcess(command, cwd=str(work), env=environment,
                                   stdin_pipe=False, stdout=output, stderr=output)
        except api.AudioCleanupPending as error:
            maintenance._wait_for_cleanup(error.cleanup_owner)
            raise
        deadline = time.monotonic() + PREPARATION_SECONDS
        primary = None
        try:
            while child.poll() is None:
                _cancel(cancelled)
                if time.monotonic() >= deadline:
                    raise TimeoutError("Local preparation exceeded the original download and worker bounds.")
                if os.fstat(output.fileno()).st_size > MAX_LOG:
                    raise ValueError("Local preparation diagnostics exceed their byte bound.")
                try:
                    child.wait(timeout=.1)
                except subprocess.TimeoutExpired:
                    pass
            _cancel(cancelled)
            if os.fstat(output.fileno()).st_size > MAX_LOG:
                raise ValueError("Local preparation diagnostics exceed their byte bound.")
            if child.returncode:
                output.seek(max(0, os.fstat(output.fileno()).st_size - 8192))
                raise RuntimeError("Original local native preparation failed: " +
                                   output.read(8192).decode("utf-8", "backslashreplace"))
        except BaseException as error:
            primary = error
            raise
        finally:
            try:
                maintenance._close_owned_process(child, api)
            except BaseException as error:
                if primary is None:
                    raise
                primary.add_note("Owned process cleanup also reported: " + str(error)[:2048])
        return child.pid


def _new_path(path, *, parent=None):
    path = Path(path).absolute()
    directory = _directory(path.parent)
    if parent is not None and directory != parent:
        raise ValueError("Preparation control files must share the owned output parent.")
    path = directory / path.name
    if os.path.lexists(path):
        raise FileExistsError("Use a fresh preparation path: " + path.name)
    return path


def prepare(core, core_sha256, target_manifest, target_sha256, native_manifest, native_sha256,
            output, root, setup_sha256, *, owner=None, approve_download=False,
            cancelled=lambda: False, process_api=None):
    _cancel(cancelled)
    target_raw = _bytes(target_manifest, target_sha256)
    native_raw = _bytes(native_manifest, native_sha256)
    plan = validate_plan(core, core_sha256, target_raw, target_sha256, native_raw, native_sha256)
    original = _setup(plan)
    original._require_windows(plan["core"])
    output = _new_path(output)
    root = _directory(maintenance.location(root))
    maintenance.digest(setup_sha256)
    if any(_overlap(output, value) for value in (plan["core"], root)):
        raise ValueError("Prepare a new temporary bundle outside the core and installed application.")
    with maintenance.installation_lease(root, exclusive=True, owner=owner):
        source = reusable_runtime(plan, root, approve_download=approve_download)
        if source is None and approve_download is not True:
            raise ValueError("Explicit approval is required for the two original local setup downloads.")
        _cancel(cancelled)
        with owned_work(output.parent) as work:
            command = [str(plan["core"] / "runtime/python.exe"), "-I", "-B", "-X", "utf8"]
            if source is None:
                command += [str(plan["core"] / TOOLKIT / "setup_local_native.py"),
                            "--bundle", str(plan["core"]), "--output", str(output), "--download"]
            else:
                request = dict(core=str(plan["core"]), core_sha256=core_sha256,
                    target_manifest=str(Path(target_manifest).absolute()), target_sha256=target_sha256,
                    native_manifest=str(Path(native_manifest).absolute()), native_sha256=native_sha256,
                    source=str(source), output=str(output))
                request_path = work / "reuse.json"
                with request_path.open("xb") as stream:
                    stream.write((json.dumps(request, ensure_ascii=True, sort_keys=True) + "\n").encode())
                command += [str(HERE / "local_native_bootstrap.py"), "reuse", "--request", str(request_path)]
            pid = _run_owned(command, work, cancelled, process_api=process_api)
            _cancel(cancelled)
            actual = maintenance.bundle(output, target_sha256)
            if actual != plan["target_manifest"] or maintenance.read(output / "bundle-manifest.json") != target_raw:
                raise ValueError("The local prepared bundle differs from its predetermined identity.")
            _bytes(output / "native-runtime/native-manifest.json", native_sha256)
            maintenance.bundle(plan["core"], core_sha256)
            _cancel(cancelled)
    return dict(schema=1, status="PREPARED_NOT_INSTALLED", output=str(output),
        core_manifest_sha256=core_sha256, bundle_manifest_sha256=target_sha256,
        native_manifest_sha256=native_sha256, reused_installed_runtime=source is not None,
        owned_pid=pid, owned_cleanup="PASS", original_core_unchanged=True,
        installed_application_modified=False)


def reuse(request_path):
    value = _decode(maintenance.read(Path(request_path), 65536))
    if set(value) != {"core", "core_sha256", "target_manifest", "target_sha256",
                     "native_manifest", "native_sha256", "source", "output"}:
        raise ValueError("The private reuse request has unexpected fields.")
    plan = validate_plan(value["core"], value["core_sha256"],
        _bytes(value["target_manifest"], value["target_sha256"]), value["target_sha256"],
        _bytes(value["native_manifest"], value["native_sha256"]), value["native_sha256"])
    original = _setup(plan)
    original._require_windows(plan["core"])
    output = _new_path(value["output"])
    source = _directory(value["source"])
    if any(_overlap(output, item) for item in (plan["core"], source)):
        raise ValueError("The reused supplement and transferred core must remain unchanged.")
    if maintenance.inventory(source)[0] != plan["native_files"]:
        raise ValueError("The exact owned native supplement changed before reuse.")
    apps = [name for name in plan["core_manifest"]["files"]
            if name.startswith("wheelhouse/universal_research_library-") and name.endswith(".whl")]
    if len(apps) != 1:
        raise ValueError("The transferred core has no single application wheel.")
    with original._application(plan["core"] / apps[0]):
        path = plan["core"] / TOOLKIT / "add_native_runtime.py"
        raw = _bytes(path, plan["core_manifest"]["files"][TOOLKIT + path.name], 1024**2)
        attachment = original._module("resonance_installer_original_attachment", path, raw)
        attachment.attach_runtime(plan["core"], source, output)
    maintenance.bundle(output, value["target_sha256"])
    if maintenance.inventory(source)[0] != plan["native_files"]:
        raise ValueError("The original installed supplement changed during reuse.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="operation", required=True)
    reused = sub.add_parser("reuse")
    reused.add_argument("--request", type=Path, required=True)
    prepared = sub.add_parser("prepare")
    for name in ("core", "target-manifest", "native-manifest", "output", "root", "cancel-file", "result"):
        prepared.add_argument("--" + name, type=Path, required=True)
    for name in ("core-sha256", "target-sha256", "native-sha256", "setup-sha256"):
        prepared.add_argument("--" + name, required=True)
    prepared.add_argument("--lease-owner", type=int, nargs=2, required=True)
    prepared.add_argument("--approve-download", action="store_true")
    args = parser.parse_args(argv)
    if not sys.flags.isolated or not sys.flags.utf8_mode or not sys.dont_write_bytecode:
        raise ValueError("Use the fixed isolated UTF-8 setup bootstrap.")
    if args.operation == "reuse":
        return reuse(args.request)
    output = _new_path(args.output)
    result_path = _new_path(args.result, parent=output.parent)
    cancel_path = Path(args.cancel_file).absolute()
    if _directory(cancel_path.parent) != output.parent:
        raise ValueError("The cancellation request must share the owned control parent.")
    cancel_path = output.parent / cancel_path.name
    if os.path.lexists(cancel_path) and maintenance.read(cancel_path, 32) != b"cancel\n":
        raise ValueError("The early cancellation request changed.")
    if len({output, result_path, cancel_path}) != 3:
        raise ValueError("Use three distinct preparation and control paths.")
    for protected in (_directory(args.core), _directory(maintenance.location(args.root))):
        if any(_overlap(path, protected) for path in (output, result_path, cancel_path)):
            raise ValueError("Temporary setup control paths overlap protected application files.")
    parent_info = maintenance.plain(output.parent, directory=True)
    def cancelled():
        if not os.path.lexists(cancel_path):
            return False
        if maintenance.read(cancel_path, 32) != b"cancel\n":
            raise ValueError("The owned cancellation request changed.")
        return True
    code = 0
    try:
        result = prepare(args.core, args.core_sha256, args.target_manifest, args.target_sha256,
            args.native_manifest, args.native_sha256, output, args.root, args.setup_sha256,
            owner=tuple(args.lease_owner), approve_download=args.approve_download, cancelled=cancelled)
    except BaseException as error:
        code = 130 if isinstance(error, PreparationCancelled) else 1
        result = dict(schema=1, status="CANCELLED" if code == 130 else "FAIL",
                      error=type(error).__name__ + ": " + str(error)[:8192],
                      notes=[str(note)[:2048] for note in getattr(error, "__notes__", ())][:8])
    if not os.path.samestat(parent_info, maintenance.plain(output.parent, directory=True)):
        raise RuntimeError("The owned result directory changed; retain all prepared files.")
    with result_path.open("xb") as stream:
        stream.write((json.dumps(result, ensure_ascii=True, sort_keys=True) + "\n").encode())
    return code


if __name__ == "__main__":
    raise SystemExit(main())
