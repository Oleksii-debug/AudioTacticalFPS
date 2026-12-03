"""First-party preparation of the admitted local translator, outside the app.

The GUI worker downloads only reviewed original inputs. The existing native
preparer and companion builder run in owned children with temporary setup tools.
A prepared directory is not published until its whole manifest is qualified.
"""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

from .audio.jobs import (checked_directory, file_identity, verified_reader,
                         _replacement_identity, publish_noreplace)
from .audio.model_manifest import _complete_inventory, _unique_object, local_path, offline_environment
from .installation_lease import application_lease, plain
from .native_checks import _manifest
from . import local_translation_runtime as runtime

DIRECTORY = runtime.DIRECTORY + "/builder"
MINIMUM_FREE_BYTES = 7 * 1024**3
MAX_STAGING_BYTES = 8 * 1024**3
MAX_SOURCE_BYTES = 2 * 1024**2
BOOTSTRAP = (
    "import carr_library,runpy,sys; "
    "sys.path.insert(0,sys.argv.pop(1)); "
    "sys.argv=sys.argv[1:]; "
    "runpy.run_path(sys.argv[0],run_name='__main__')"
)
# The original builders, input locks and retained service sources are copied
# unchanged. The general bundle publisher remains sealed by the installation.
SOURCE_PINS = {
    "packaging/build_madlad_companion.py": "da7963058de0ca4e3507ccf3a351733a918ea97e",
    "packaging/build_supplied_asr_companion.py": "da5acc4d94d260e12c4fe9475732d4858e6570f5",
    "packaging/prepare_native_runtime.py": "535b8c03046e3b803cb2411cb47fb4c80d7421c2",
    "packaging/windows-python.json": "3945fc762a831fcf59c66a5f8afe88f7fef6c97a",
    "packaging/madlad-owner-inputs.json": "ef8682990210316ac5bcb5356b0591d39d1f17db",
    "packaging/windows-madlad-cp311.lock": "377a5f0332fd44404b55761f5292039dc946c733",
    "packaging/native-runtime/source-lock.json": "f6452ed7bd1c13da81b04835edf546038e4ee1b6",
    "packaging/native-runtime/pe-compatibility.json": "62ba1121ae932c7fb7b24e0f853bf3f15dfa7f32",
    "packaging/native-runtime/README.txt": "3c1a278382b212452c98d6faf80b1eddaff15800",
    "scripts/prepare_supplied_asr.py": "c49028e44f6dbb83f8dc90973e5c1bd26fd6e7a4",
    "scripts/madlad_companion.py": runtime.CONTROLLER_BLOB,
    "scripts/windows_companion_process.py": runtime.PROCESS_HELPER_BLOB,
    "scripts/res09_madlad_diagnostic.py": "2a13e731a382ff84d70bb2eefd12600094ae154d",
    # The retained bundle publisher loads this source by its original relative path.
    "src/carr_library/file_publication.py": "d8671cc9b10b29472359f716f20d475100a5d34a",
}
NOTICE_PINS = {
    "LICENSE.bzip2.txt": "cf96e1cb95cfcee7d762ba176bc5a953060e7003",
    "LICENSE.cpython.txt": "2308494de96a4a483e9aa7e9e1eb8dddb03f099d",
    "LICENSE.libffi.txt": "ad3c09a2dc506f8cdd6ef35cc11daa276c8d662c",
    "LICENSE.liblzma.txt": "71bace856d56870590508924bea22e7c361ebb6b",
    "LICENSE.libuuid.txt": "77dfae44b7606110a5535148c924f140c9e21086",
    "LICENSE.openssl-3.txt": "3e705150955c622ca1e9d2c71a9c3dfe2c830fcb",
    "LICENSE.sqlite.txt": "f43ea61f9d596168ad892459091c8377dc4e2892",
    "LICENSE.tcl.txt": "393489a07af7eccf240029f62ce513e6fdc1e96e",
    "LICENSE.tix.txt": "e9d1a6164d3d76c4c16637a8ecb50e13ca6745b6",
    "SOURCES.json": "145181f42f418ebb70624de52407ac85401e0756",
}
# Public PyPI release file identities. Bounds are explicit; only counts recorded
# by the original admission are exact counts. Hashes always identify exact bytes.
SETUP_WHEELS = (
    {
        "url": "https://files.pythonhosted.org/packages/e5/ca/1172b6638d52f2d6caa2dd262ec4c811ba59eee96d54a7701930726bce18/installer-0.7.0-py3-none-any.whl",
        "sha256": "05d1933f0a5ba7d8d6296bb6d5018e7c94fa473ceb10cf198a92ccea19c27b53",
        "maximum_bytes": 512 * 1024,
    },
    {
        "url": "https://files.pythonhosted.org/packages/ba/7b/5504f91c9c2733f693d7759e50ede5d27119d4da7e5836c46d3b5ff81d56/packaging-26.4-py3-none-any.whl",
        "sha256": "81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2",
        "maximum_bytes": 256 * 1024,
    },
    {
        "url": "https://files.pythonhosted.org/packages/43/a3/c6155f5c1cce691cb80dfd38627046e50af3ee9ddc5d0b45b9b063bfb8c9/zstandard-0.25.0-cp311-cp311-win_amd64.whl",
        "sha256": "daab68faadb847063d0c56f361a289c4f268706b598afbf9ad113cbe5c38b6b2",
        "maximum_bytes": 506183, "bytes": 506183,
    },
)
WHEEL_URLS = {
    "ctranslate2": ("https://files.pythonhosted.org/packages/56/0b/ff6c26d55f0a2d7ded8be4b9d183952d7568be94240a3227df00c9fed453/ctranslate2-4.9.1-cp311-cp311-win_amd64.whl", 32 * 1024**2),
    "sentencepiece": ("https://files.pythonhosted.org/packages/c1/ed/8c25ed68a0e9380813f880b0bc3d986f232191e0989d035253c8deb8cfbf/sentencepiece-0.2.3-cp311-cp311-win_amd64.whl", 4 * 1024**2),
    "numpy": ("https://files.pythonhosted.org/packages/c5/31/7fc6239c12bce7e931463251cca4426c465e1876ba3cc785402ef4dd8f4e/numpy-2.4.6-cp311-cp311-win_amd64.whl", 16 * 1024**2),
    "pyyaml": ("https://files.pythonhosted.org/packages/7f/c6/ffe94f3159f3543b1ea1702519e1e0a74a67f3a255c286c1f00d51780b82/pyyaml-6.0.4-cp311-cp311-win_amd64.whl", 256 * 1024),
}


def _host():
    if sys.platform != "win32" or sys.version_info[:3] != (3, 11, 18):
        raise runtime.LocalTranslationUnavailable(
            "Use the installed Windows edition to prepare this local translator.")


def _qualified_release():
    # The application selects its one current admitted profile; the user never
    # enters or approves a digest supplied by an external package.
    if len(runtime.QUALIFIED_MANIFESTS) != 1:
        raise runtime.LocalTranslationUnavailable(
            "Automatic local translation setup is awaiting its qualified Windows package.")
    return runtime._qualified(next(iter(runtime.QUALIFIED_MANIFESTS)))


@contextmanager
def _sources(cancelled):
    from .installed_setup import _running_installation
    root, environment = _running_installation()
    with application_lease(prefix=environment), ExitStack() as held:
        held.enter_context(verified_reader(root / "bundle-manifest.json"))
        manifest = _manifest(root)
        directory = checked_directory(root / DIRECTORY)
        files = {name[len(DIRECTORY) + 1:]: checksum
                 for name, checksum in manifest["files"].items()
                 if name.startswith(DIRECTORY + "/")}
        if not 20 <= len(files) <= 100:
            raise runtime.LocalTranslationUnavailable("The shipped translator builder is incomplete.")
        if _complete_inventory(directory, None, cancelled=cancelled) != set(files):
            raise runtime.LocalTranslationUnavailable("The shipped translator builder has unexpected files.")
        raw_files = {}
        total = 0
        for name, checksum in sorted(files.items()):
            runtime._cancel(cancelled)
            path = directory / name
            info = plain(path)
            if not 0 <= info.st_size <= MAX_SOURCE_BYTES:
                raise runtime.LocalTranslationUnavailable("A shipped translator source exceeds its size limit.")
            stream = held.enter_context(verified_reader(path, expected_identity=file_identity(info)))
            raw = stream.read(MAX_SOURCE_BYTES + 1)
            total += len(raw)
            if (len(raw) != info.st_size or total > 8 * 1024**2
                    or sha256(raw).hexdigest() != checksum):
                raise runtime.LocalTranslationUnavailable("The shipped translator source changed.")
            raw_files[name] = raw
        pins = {**SOURCE_PINS,
                **{"packaging/runtime-notices/" + name: pin for name, pin in NOTICE_PINS.items()}}
        for name, pin in pins.items():
            if name not in raw_files or runtime._blob(raw_files[name]) != pin:
                raise runtime.LocalTranslationUnavailable("A translator setup source differs from its admitted original.")
        lock = json.loads(raw_files["packaging/madlad-owner-inputs.json"], object_pairs_hook=_unique_object)
        pins.update({"src/carr_library/" + name: pin for name, pin in lock["support_blobs"].items()})
        if set(raw_files) != set(pins) | {"packaging/build_windows_bundle.py"}:
            raise runtime.LocalTranslationUnavailable("The translator setup source closure differs.")
        if any(runtime._blob(raw_files[name]) != pin for name, pin in pins.items()):
            raise runtime.LocalTranslationUnavailable("The retained translator service or support source changed.")
        python = json.loads(raw_files["packaging/windows-python.json"], object_pairs_hook=_unique_object)
        native_raw = raw_files["packaging/native-runtime/source-lock.json"]
        native = json.loads(native_raw, object_pairs_hook=_unique_object)
        if (python["download"]["sha256"] != lock["python_archive_sha256"]
                or sha256(native_raw).hexdigest() != lock["native_source_lock_sha256"]
                or lock["model"]["repository"] != runtime.MODEL
                or lock["model"]["revision"] != runtime.REVISION):
            raise runtime.LocalTranslationUnavailable("The translator setup input admission changed.")
        yield {"root": root, "environment": environment, "directory": directory,
               "lock": lock, "python": python, "native": native}


def _records(source):
    """Return only the fixed original acquisitions for this admitted profile."""
    lock = source["lock"]
    rows = []
    for pin in SETUP_WHEELS:
        rows.append(("setup-wheels/" + pin["url"].rsplit("/", 1)[1], dict(pin)))
    python = source["python"]["download"]
    rows.append(("python.tar.gz", {
        "url": python["url"], "sha256": lock["python_archive_sha256"],
        "maximum_bytes": 512 * 1024**2}))
    native = source["native"]["package"]
    rows.append(("native.conda", {"url": native["url"], "sha256": native["sha256"],
                                "maximum_bytes": native["size"], "bytes": native["size"]}))
    for name, pin in sorted(lock["wheels"].items()):
        url, maximum = WHEEL_URLS[name]
        if url.rsplit("/", 1)[1] != pin["filename"]:
            raise runtime.LocalTranslationUnavailable("A reviewed inference wheel filename changed.")
        rows.append(("wheels/" + pin["filename"],
                     {"url": url, "sha256": pin["sha256"], "maximum_bytes": maximum}))
    origin = "https://huggingface.co/" + runtime.MODEL + "/resolve/" + runtime.REVISION + "/"
    for name, pin in sorted(lock["model"]["files"].items()):
        record = {"url": origin + name, "sha256": pin["sha256"],
                  "maximum_bytes": pin["maximum_bytes"]}
        if name in ("model.bin", "spiece.model"):
            record["bytes"] = pin["maximum_bytes"]
        rows.append(("model/" + name, record))
    return rows


def progress_message(row, *, translate=None):
    """Describe real acquisition bytes or named work phases, without fake percentages."""
    def t(value, **values):
        return translate(value, **values) if translate is not None else value.format(**values)
    if row.get("phase") in ("download", "verified"):
        return t("Downloading local translator: file {index} of {count}; {received} MiB received.",
                 index=row["file_index"], count=row["file_count"],
                 received=f'{row["received_bytes"] / 1024**2:.1f}')
    messages = {
        "setup-tools": "Preparing temporary installation tools",
        "native-runtime": "Preparing the local translation runtime",
        "assembling": "Preparing the local translator",
        "verifying": "Verifying the complete local translator",
        "installed": "Local translator installed; start it when needed",
    }
    return t(messages[row["phase"]])


@contextmanager
def _working_directory(parent, parent_identity):
    """Clean only our retained directory under its unchanged admitted parent."""
    def identity(path):
        info = checked_directory(path).lstat()
        return info.st_dev, info.st_ino
    if identity(parent) != parent_identity:
        raise ValueError("The translation installation parent changed before preparation.")
    work = Path(tempfile.mkdtemp(prefix=".resonance-translation-", dir=parent))
    owned = identity(work)
    primary = None
    try:
        if identity(parent) != parent_identity:
            raise ValueError("The translation installation parent changed during preparation.")
        yield work
    except BaseException as error:
        primary = error
        raise
    finally:
        try:
            unchanged = identity(parent) == parent_identity and identity(work) == owned
        except (OSError, ValueError):
            unchanged = False
        # A moved/replaced parent must never redirect recursive cleanup into an
        # unrelated tree. Ambiguous staging is retained for explicit recovery.
        if unchanged:
            try:
                shutil.rmtree(work)
            except Exception as cleanup:
                if primary is None:
                    raise
                primary.add_note("Owned translation staging cleanup also failed: " +
                                 type(cleanup).__name__ + ": " + str(cleanup))


def prepare(destination, *, approved=False, cancelled=lambda: False, progress=lambda row: None):
    """Acquire, build and select a new qualified owner-local package."""
    if approved is not True:
        raise PermissionError("Approve this local runtime and model download before preparation.")
    checksum = _qualified_release()
    runtime._cancel(cancelled)
    _host()
    from . import local_companion_install as setup
    from .local_companion_host import admitted_companion_host
    destination = local_path(destination, must_exist=False)
    parent_info = checked_directory(destination.parent).lstat()
    parent_identity = parent_info.st_dev, parent_info.st_ino
    if os.path.lexists(destination):
        raise FileExistsError("Use a new local translation folder.")
    with _sources(cancelled) as source, runtime._tools() as tools:
        installation = source["root"]
        if destination.is_relative_to(installation) or installation.is_relative_to(destination):
            raise ValueError("Keep the local translator outside the application installation.")
        if shutil.disk_usage(destination.parent).free < MINIMUM_FREE_BYTES:
            raise OSError("Local translation setup needs at least seven GiB of free working space.")
        with _working_directory(destination.parent, parent_identity) as work:
            inputs = work / "inputs"
            inputs.mkdir()
            rows = _records(source)
            downloaded = {}
            for index, (name, pin) in enumerate(rows, 1):
                runtime._cancel(cancelled)
                path = inputs / name
                path.parent.mkdir(parents=True, exist_ok=True)
                def observed(row, index=index, name=name):
                    progress({**row, "file_index": index, "file_count": len(rows), "input_name": name})
                downloaded[name] = setup.acquire_pinned(
                    pin, path, cancelled=cancelled, progress=observed)
            controller = work / "setup-tools"
            wheel_rows = []
            for pin in SETUP_WHEELS:
                wheel_rows.append({key: value for key, value in pin.items() if key != "url"} |
                                  {"path": inputs / "setup-wheels" / pin["url"].rsplit("/", 1)[1]})
            progress({"phase": "setup-tools"})
            setup.install_setup_wheels(sys.executable, wheel_rows, controller, cancelled=cancelled)
            runtime._cancel(cancelled)
            environment = offline_environment()
            environment["PYTHONDONTWRITEBYTECODE"] = "1"
            prefix = [sys.executable, "-I", "-B", "-X", "utf8", "-c", BOOTSTRAP, str(controller)]
            packaging = source["directory"] / "packaging"
            progress({"phase": "native-runtime"})
            setup.run_setup(prefix + [str(packaging / "prepare_native_runtime.py"),
                "--package", str(inputs / "native.conda"), "--output", str(work / "native-runtime")],
                cwd=work, env=environment, cancelled=cancelled, timeout=120,
                max_output_bytes=MAX_STAGING_BYTES, watch=(work,), max_staging_files=40960,
                on_status=lambda value: progress({"phase": "native-runtime"}))
            runtime._cancel(cancelled)
            progress({"phase": "assembling"})
            prepared = work / "prepared"
            setup.run_setup(prefix + [str(packaging / "build_madlad_companion.py"),
                "--product-root", str(source["directory"]),
                "--python-archive", str(inputs / "python.tar.gz"),
                "--native-runtime", str(work / "native-runtime"),
                "--wheelhouse", str(inputs / "wheels"), "--model", str(inputs / "model"),
                "--output", str(prepared), "--accept-model-license", "--trust-reviewed-runtime"],
                cwd=work, env=environment, cancelled=cancelled, timeout=900,
                max_output_bytes=MAX_STAGING_BYTES, watch=(work,), max_staging_files=40960,
                on_status=lambda value: progress({"phase": "assembling"}))
            runtime._cancel(cancelled)
            progress({"phase": "verifying"})
            stage_identity = _replacement_identity(checked_directory(prepared).lstat())
            with admitted_companion_host("translation", prepared,
                    expected_manifest_sha256=checksum, cancelled=cancelled):
                report = tools["madlad_companion.py"]["verify"](
                    prepared, expected_sha256=checksum, cancelled=cancelled)
                if report.get("manifest_sha256") != checksum:
                    raise runtime.LocalTranslationUnavailable("Preparation differs from the qualified package.")
            # All Windows readers and children are closed before the exclusive
            # directory rename. The final directory is never an overwrite target.
            def publication_cancelled():
                runtime._cancel(cancelled)
                return False
            publish_noreplace(prepared, destination, cancelled=publication_cancelled,
                expected_parent_identity=parent_identity, expected_stage_identity=stage_identity)
    # Cancellation after the commit leaves only the fully verified package;
    # it never silently selects it or starts its model.
    runtime._cancel(cancelled)
    selected = runtime.choose_companion(destination, cancelled=cancelled)
    progress({"phase": "installed"})
    return {**report, **selected, "status": "VERIFIED", "outcome": "INSTALLED",
            "downloaded_files": len(downloaded),
            "runtime_started": False}
