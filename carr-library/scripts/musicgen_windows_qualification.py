"""Windows qualification of the existing two-second local MusicGen adapter.

This controller prepares a separate physical CPython runtime from exact public
inputs. It reuses the reviewed PyAV build, the original six assets, stock
AudioCraft and the existing MusicGen qualification/measurement functions.
Only evidence is retained; weights, runtime binaries and generated audio are
not uploaded. The application dependency sets are not changed.
"""
from __future__ import annotations

import argparse
import ast
import contextlib
from email.parser import BytesParser
import hashlib
import importlib.metadata
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import ssl
import struct
import subprocess
import sys
import time
import urllib.request
import zipfile

PROJECT = Path(__file__).resolve().parents[1]
LOCK = PROJECT / "packaging/musicgen-windows-qualification-lock.json"
APP_COMMIT = "79a7a49197f9400184aceb567b2a54c003c2b473"
APP_TREE = "3a1c10c95125a78848c3ceaa72d5bf8d8bc95705"
PYAV_SCRIPT_SHA = "b448e65335a606f42ab8c496aa9c72bca46da8eeceea7fea6afc6594f4624114"
SHARED_SCRIPT_SHA = "47a0fd4caa6a9d84c5ca5afced27fc65bfd03fa8af57df65c1d8e473490ef521"
RUNTIME_PYTHON_FILES = 457
WHEEL_MEMBERS = 544


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True,
                      allow_nan=False, indent=2) + "\n").encode("utf-8")
    with Path(path).open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def load_file(name, path, expected=None):
    if expected is not None:
        require(digest(path) == expected, "Changed reviewed helper: " + str(path))
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def shared():
    return load_file("_musicgen_shared", PROJECT / "scripts/musicgen_qualification.py",
                     SHARED_SCRIPT_SHA)


def pyav():
    return load_file("_pyav_preparation", PROJECT / "scripts/qualify_pyav11_windows.py",
                     PYAV_SCRIPT_SHA)


def pins():
    data = json.loads(LOCK.read_bytes())
    require(data["schema"] == "resonance-musicgen-windows-qualification/1",
            "Unexpected Windows runtime lock.")
    require(len(data["runtime_versions"]) == 144 and len(data["runtime_artifacts"]) == 142
            and len(data["controller_core"]) == 18, "Incomplete reviewed dependency set.")
    return data


def git(source, *arguments):
    env = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0",
               GIT_ALLOW_PROTOCOL="")
    return subprocess.check_output(["git", "--no-replace-objects", "-C", str(source.parent),
                                    *arguments], env=env, timeout=20)


def source_identity(source):
    require(git(source, "rev-parse", "HEAD").decode().strip() == APP_COMMIT
            and git(source, "rev-parse", "HEAD^{tree}").decode().strip() == APP_TREE,
            "Application checkout is not the selected immutable source.")
    return {"commit": APP_COMMIT, "tree": APP_TREE}


def committed_helper(source, relative, name):
    path = source / relative
    require(path.read_bytes() == git(source, "show", APP_COMMIT + ":carr-library/" + relative),
            "The source verifier differs from the selected commit.")
    return load_file(name, path)


def loaded_origins():
    prefix = Path(sys.prefix).resolve(strict=True)
    result = {}
    for name, module in sorted(sys.modules.items()):
        if name.split(".")[0] not in {"carr_library", "bootstrap"}:
            continue
        file = getattr(module, "__file__", None)
        if file:
            path = Path(file).resolve(strict=True)
            require(path.is_relative_to(prefix), "Source-shadowed installed module: " + name)
            result[name] = {"path": str(path), "sha256": digest(path)}
        else:
            paths = [Path(p).resolve(strict=True) for p in getattr(module, "__path__", ())]
            require(paths and all(p.is_relative_to(prefix) for p in paths),
                    "Source-shadowed installed namespace: " + name)
            result[name] = {"namespace_paths": list(map(str, paths))}
    return result


def verify_installed(args):
    source_identity(args.source_root)
    wheel = args.work / "application-wheel/universal_research_library-0.2.0.dev3-py3-none-any.whl"
    verifier = committed_helper(args.source_root, "packaging/source_wheel.py",
                                "_musicgen_source_wheel")
    proof = verifier.verify_application_wheel(wheel, args.source_root.parent, APP_COMMIT)
    require(proof["required_runtime_files"] == RUNTIME_PYTHON_FILES
            and proof["payload_files"] == 528, "Wrong application source inventory.")
    dist = importlib.metadata.distribution("universal-research-library")
    prefix = Path(sys.prefix).resolve(strict=True)
    files = []
    with zipfile.ZipFile(wheel) as archive:
        for entry in archive.infolist():
            if entry.is_dir() or entry.filename.endswith(".dist-info/RECORD"):
                continue
            target = Path(dist.locate_file(entry.filename)).resolve(strict=True)
            require(target.is_relative_to(prefix) and target.is_file()
                    and target.read_bytes() == archive.read(entry),
                    "Installed application member differs: " + entry.filename)
            files.append({"path": entry.filename, "sha256": digest(target)})
    require(len(files) == WHEEL_MEMBERS, "Incomplete installed application wheel.")
    identity_script = args.source_root / "scripts/ci_check.py"
    require(identity_script.read_bytes() == git(args.source_root, "show",
            APP_COMMIT + ":carr-library/scripts/ci_check.py"), "Installed verifier source changed.")
    constants = {}
    for node in ast.parse(identity_script.read_bytes()).body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "INSTALLED_IDENTITY":
                    constants[target.id] = ast.literal_eval(node.value)
    namespace = {}
    exec(constants["INSTALLED_IDENTITY"], namespace)
    packages = {name: Path(dist.locate_file(name)).resolve(strict=True)
                for name in ("carr_library", "bootstrap")}
    require(namespace["verify_packaged_python"](args.source_root, packages) == RUNTIME_PYTHON_FILES,
            "Declared installed Python bytes differ.")
    return {"source_wheel": proof, "installed_prefix": str(prefix),
            "installed_python_files": RUNTIME_PYTHON_FILES,
            "installed_wheel_members": files, "loaded_origins": loaded_origins()}


def download(item, destination):
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / item["filename"]
    require(target.name == item["filename"] and "/" not in item["filename"]
            and "\\" not in item["filename"], "Invalid reviewed artifact filename.")
    if target.exists():
        require(target.stat().st_size == item["bytes"] and digest(target) == item["sha256"],
                "Existing preparation input differs.")
        return target
    require(item["url"].startswith(("https://files.pythonhosted.org/",
                                   "https://download.pytorch.org/whl/cpu/",
                                   "https://download-r2.pytorch.org/whl/cpu/")),
            "Unexpected reviewed dependency origin.")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                        urllib.request.HTTPSHandler(context=context))
    observed, count, started = hashlib.sha256(), 0, time.monotonic()
    request = urllib.request.Request(item["url"], headers={"User-Agent": "Resonance-MusicGen-Qualification/1"})
    with opener.open(request, timeout=60) as response, target.open("xb") as output:
        require(response.url.startswith("https://"), "Non-HTTPS dependency redirect.")
        while block := response.read(1024 * 1024):
            count += len(block)
            require(count <= item["bytes"] and time.monotonic() - started <= 300,
                    "Pinned dependency exceeded its byte/time allowance.")
            observed.update(block)
            output.write(block)
        output.flush()
        os.fsync(output.fileno())
    require(count == item["bytes"] and observed.hexdigest() == item["sha256"],
            "Pinned dependency size/SHA256 mismatch.")
    return target


def pyav_binding(args):
    root = args.pyav_work
    report = json.loads((root / "evidence/qualification.json").read_bytes())
    require(report["status"] == "PASS" and report["native_import_decode"]["status"] == "PASS",
            "Complete the actual Windows PyAV import/PCM/FLAC qualification first.")
    built = report["built_wheel"]
    require(built["filename"] == "av-11.0.0-cp311-cp311-win_amd64.whl",
            "Wrong repaired PyAV wheel.")
    wheel = root / "repaired-wheel" / built["filename"]
    require(wheel.stat().st_size == built["bytes"] and digest(wheel) == built["sha256"],
            "Qualified PyAV wheel changed.")
    sdk = json.loads((root / "evidence/sdk-inventory.json").read_bytes())
    require(sdk["regular_files"] == 569, "Incomplete upstream FFmpeg SDK.")
    expected = {row["path"]: row for row in sdk["files"]}
    actual = {path.relative_to(root / "sdk").as_posix(): path
              for path in (root / "sdk").rglob("*") if path.is_file()}
    require(set(actual) == set(expected), "Qualified SDK inventory changed.")
    for name, path in actual.items():
        require(path.stat().st_size == expected[name]["bytes"]
                and digest(path) == expected[name]["sha256"], "Qualified SDK bytes changed.")
    require("bin/ffmpeg.exe" in actual, "SDK lacks the required actual measurement executable.")
    return {"qualification_sha256": digest(root / "evidence/qualification.json"),
            "wheel": built, "sdk_inventory_sha256": digest(root / "evidence/sdk-inventory.json"),
            "ffmpeg_sha256": digest(actual["bin/ffmpeg.exe"])}


def requirements(items):
    return "".join(f"{row['name']}=={row['version']} --hash=sha256:{row['sha256']}\n"
                   for row in items)


def prepare(args):
    data, native = pins(), pyav()
    source_identity(args.source_root)
    binding = pyav_binding(args)
    require(not args.work.exists(), "Use a new Windows MusicGen work directory.")
    require(shutil.disk_usage(args.work.parent).free >= 10 * 1024**3,
            "Retain the existing10GiB preparation admission requirement.")
    args.work.mkdir()
    for name in ("evidence", "wheelhouse", "sources", "controller-inputs", "application-wheel"):
        (args.work / name).mkdir()
    root = args.work / "model"
    root.mkdir()
    require(not (Path(sys.base_prefix) / "pyvenv.cfg").exists(), "Copy the physical base interpreter.")
    shutil.copytree(Path(sys.base_prefix), root / "runtime", symlinks=False)
    write_json(args.work / "evidence/source.json", {
        "application": source_identity(args.source_root),
        "qualification_commit": subprocess.check_output(
            ["git", "-C", str(PROJECT.parent), "rev-parse", "HEAD"], text=True).strip(),
        "controller_sha256": digest(__file__), "shared_helper_sha256": SHARED_SCRIPT_SHA,
        "lock_sha256": digest(LOCK), "python": sys.version,
        "pyav": binding, "inference": "NOT_RUN", "payload_uploads": "NONE"})
    for item in data["runtime_artifacts"]:
        destination = args.work / ("wheelhouse" if item["kind"] == "wheel" else "sources")
        download(item, destination)
    for item in data["controller_tools"] + data["controller_core"] + data["extra_build_tools"]:
        download(item, args.work / "controller-inputs")
    shutil.copy2(args.pyav_work / "repaired-wheel" / binding["wheel"]["filename"],
                 args.work / "wheelhouse" / binding["wheel"]["filename"])
    build_python = args.pyav_work / "build-env/Scripts/python.exe"
    extra = args.work / "extra-build.lock"
    extra.write_text(requirements(data["extra_build_tools"]), encoding="ascii")
    native.run(args.work, "extra-source-build-tools", native.pip(build_python, "install",
        "--no-index", "--no-deps", "--no-compile", "--require-hashes",
        "--find-links", args.work / "controller-inputs", "-r", extra))
    native.run(args.work, "source-build-tools-pip-check", native.pip(build_python, "check"))
    controller = args.work / "controller/Scripts/python.exe"
    native.run(args.work, "create-controller", [sys.executable, "-I", "-B", "-m", "venv",
                                              args.work / "controller"])
    selected = data["controller_tools"] + data["controller_core"]
    controller_lock = args.work / "controller.lock"
    controller_lock.write_text(requirements(selected), encoding="ascii")
    native.run(args.work, "install-controller-dependencies", native.pip(controller, "install",
        "--no-index", "--no-deps", "--no-compile", "--require-hashes",
        "--find-links", args.work / "controller-inputs", "-r", controller_lock))
    native.run(args.work, "build-current-application", native.pip(controller, "wheel",
        "--no-index", "--no-deps", "--no-build-isolation", "--no-cache-dir",
        "--wheel-dir", args.work / "application-wheel", args.source_root))
    app_wheels = list((args.work / "application-wheel").glob("*.whl"))
    require(len(app_wheels) == 1, "Expected one current application wheel.")
    native.run(args.work, "install-current-application", native.pip(controller, "install",
        "--no-index", "--no-deps", "--no-compile", app_wheels[0]))
    native.run(args.work, "controller-pip-check", native.pip(controller, "check"))
    upstream = args.work / "audiocraft-source"
    selected_git = shutil.which("git")
    require(selected_git is not None, "The reviewed source acquisition requires installed Git.")
    git_executable = Path(selected_git).resolve(strict=True)
    require(git_executable.is_file() and git_executable.is_absolute(), "Use an absolute local Git executable.")
    native.run(args.work, "upstream-init", [git_executable, "init", upstream], timeout=20)
    native.run(args.work, "upstream-fetch", [git_executable, "-C", upstream, "-c", "credential.helper=",
        "-c", "core.askpass=", "fetch", "--depth=1",
        "https://github.com/facebookresearch/audiocraft.git", data["audiocraft_revision"]], timeout=120)
    native.run(args.work, "upstream-checkout", [git_executable, "-C", upstream, "checkout", "--detach", "FETCH_HEAD"],
               timeout=30)
    actual = subprocess.check_output(["git", "-C", str(upstream), "rev-parse", "HEAD"], text=True).strip()
    require(actual == data["audiocraft_revision"], "AudioCraft source revision differs.")
    write_json(args.work / "evidence/prepared.json", {"status": "PASS", "pyav": binding,
        "runtime_dependency_inputs": len(data["runtime_artifacts"]), "inference": "NOT_RUN"})


def wheel_closure(args):
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name, parse_wheel_filename
    from packaging.version import Version
    data = pins()
    expected = data["runtime_versions"]
    rows, dependencies = {}, {}
    for path in sorted((args.work / "wheelhouse").glob("*.whl")):
        name, version, _, _ = parse_wheel_filename(path.name)
        require(name not in rows and expected.get(name) == str(version), "Unexpected runtime wheel.")
        with zipfile.ZipFile(path) as archive:
            records = [entry for entry in archive.namelist() if entry.endswith(".dist-info/METADATA")]
            require(len(records) == 1, "Ambiguous wheel metadata.")
            info = BytesParser().parsebytes(archive.read(records[0]))
        require(canonicalize_name(info["Name"]) == name and Version(info["Version"]) == version,
                "Runtime wheel filename/metadata mismatch.")
        rows[name] = {"name": name, "version": str(version), "filename": path.name,
                      "bytes": path.stat().st_size, "sha256": digest(path)}
        dependencies[name] = [Requirement(raw) for raw in info.get_all("Requires-Dist", [])]
    require(set(rows) == set(expected), "The complete144-distribution runtime closure is missing.")
    extras = {name: {""} for name in rows}
    changed = True
    while changed:
        changed = False
        for name, requests in dependencies.items():
            for request in requests:
                if request.marker and not any(request.marker.evaluate({"extra": extra})
                                              for extra in extras[name]):
                    continue
                target = canonicalize_name(request.name)
                require(request.url is None and target in rows
                        and Version(rows[target]["version"]) in request.specifier,
                        "Unsatisfied exact Windows runtime dependency: " + name + " -> " + str(request))
                previous = len(extras[target])
                extras[target].update(request.extras)
                changed |= len(extras[target]) != previous
    return [rows[name] for name in sorted(rows)]


def build_runtime(args):
    data, native, helper = pins(), pyav(), shared()
    require(json.loads((args.work / "evidence/prepared.json").read_bytes())["status"] == "PASS",
            "Prepare the exact reviewed inputs first.")
    require(os.environ.get("VSCMD_ARG_TGT_ARCH") == "x64", "Initialize the real MSVC x64 toolchain.")
    python = args.pyav_work / "build-env/Scripts/python.exe"
    for item in data["runtime_artifacts"]:
        if item["kind"] != "sdist":
            continue
        archive = args.work / "sources" / item["filename"]
        require(digest(archive) == item["sha256"], "Source build input changed.")
        native.run(args.work, "build-" + item["name"], native.pip(python, "wheel",
            "--no-index", "--no-deps", "--no-build-isolation", "--no-cache-dir",
            "--wheel-dir", args.work / "wheelhouse", archive), timeout=600)
    native.run(args.work, "build-stock-audiocraft", native.pip(python, "wheel",
        "--no-index", "--no-deps", "--no-build-isolation", "--no-cache-dir",
        "--wheel-dir", args.work / "wheelhouse", args.work / "audiocraft-source"), timeout=120)
    rows = wheel_closure(args)
    write_json(args.work / "evidence/runtime-wheel-closure.json", {"status": "PASS", "wheels": rows})
    runtime_lock = args.work / "runtime.lock"
    runtime_lock.write_text(requirements(rows), encoding="ascii")
    runtime = helper.runtime_python(args.work / "model")
    native.run(args.work, "install-complete-model-runtime", native.pip(runtime, "install",
        "--no-index", "--no-deps", "--no-compile", "--require-hashes",
        "--find-links", args.work / "wheelhouse", "-r", runtime_lock), timeout=600)
    cleaned = helper.remove_redundant_bytecode(args.work / "model/runtime")
    native.run(args.work, "model-runtime-pip-check", native.pip(runtime, "check"))
    code = ("import importlib.metadata,json;print(json.dumps({"
            "d.metadata['Name'].lower().replace('_','-'):d.version "
            "for d in importlib.metadata.distributions()},sort_keys=True))")
    native.run(args.work, "model-runtime-versions", [runtime, "-I", "-B", "-c", code])
    versions = json.loads((args.work / "evidence/model-runtime-versions.log").read_bytes())
    require(versions == data["runtime_versions"], "Actual runtime contains different or extra distributions.")
    write_json(args.work / "evidence/runtime-ready.json", {"status": "PASS", "versions": versions,
        "redundant_bytecode_cleanup": cleaned, "inference": "NOT_RUN"})


def firewall_admission(args):
    record = json.loads(args.firewall_report.read_bytes())
    selected = shutil.which("ffmpeg")
    measured_ffmpeg = (args.pyav_work / "sdk/bin/ffmpeg.exe").resolve(strict=True)
    require(selected is not None and Path(selected).resolve(strict=True) == measured_ffmpeg,
            "The actual renderer must select the same hashed SDK FFmpeg covered by the firewall.")
    expected = {
        str(Path(sys.executable).resolve(strict=True)).casefold(),
        str(Path(sys._base_executable).resolve(strict=True)).casefold(),
        str((args.work / "model/runtime/python.exe").resolve(strict=True)).casefold(),
        str((args.work / "model/runtime/pythonw.exe").resolve(strict=True)).casefold(),
        str((args.pyav_work / "sdk/bin/ffmpeg.exe").resolve(strict=True)).casefold(),
    }
    require(record["status"] == "APPLIED"
            and {str(Path(p).resolve(strict=True)).casefold() for p in record["programs"]} == expected
            and record["directions"] == ["Inbound", "Outbound"]
            and set(record["profiles_enabled"]) == {"Domain", "Private", "Public"}
            and record["active_rule_count"] == 2 * len(expected),
            "The exact controller, model interpreter and FFmpeg require active rules and enabled firewall profiles.")
    return {"report_sha256": digest(args.firewall_report), "programs": sorted(expected),
            "selected_ffmpeg": str(measured_ffmpeg), "ffmpeg_sha256": digest(measured_ffmpeg)}


class RecordedOutput(io.StringIO):
    def write(self, text):
        require(self.tell() + len(text) <= 128 * 1024, "Qualification output exceeds its existing bound.")
        sys.__stdout__.write(text)
        sys.__stdout__.flush()
        return super().write(text)


def installed_stage(args):
    helper = shared()
    args.root = args.work / "model"
    args.installed = True
    args.output = args.work / "generated/sample.wav"
    os.environ.pop("SSLKEYLOGFILE", None)
    os.environ.pop("FFREPORT", None)
    before = verify_installed(args)
    write_json(args.work / "evidence" / (args.stage + "-installed-before.json"), before)
    if args.stage == "audit":
        firewall = firewall_admission(args)
        require(json.loads((args.work / "evidence/runtime-ready.json").read_bytes())["status"] == "PASS",
                "The exact runtime was not prepared.")
        helper.audit_import(args)
        observation = {"status": "PASS", "actual_musicgen_inference": "NOT_RUN", "firewall": firewall}
    elif args.stage == "assets":
        require(args.accept_personal_noncommercial and
                json.loads((args.work / "evidence/audit.json").read_bytes())["status"] == "PASS",
                "Complete stock offline framework imports before downloading the six approved assets.")
        helper.prepare_assets(args)
        helper.make_manifest(args)
        observation = {"status": "PASS", "actual_musicgen_inference": "NOT_RUN",
                       "assets": len(helper.ASSETS), "payload_uploads": "NONE"}
    else:
        firewall = firewall_admission(args)
        require(json.loads((args.work / "evidence/assets.json").read_bytes())["status"] == "PASS",
                "Prepare the complete reviewed runtime/model manifest first.")
        capture = RecordedOutput()
        with contextlib.redirect_stdout(capture):
            helper.render(args)
        raw = capture.getvalue()
        with (args.work / "evidence/render-observation.log").open("x", encoding="utf-8") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        values = [json.loads(line) for line in raw.splitlines() if line.strip()]
        results = [row for row in values if row.get("actual_musicgen_inference") == "PASS"]
        require(len(results) == 1 and results[0].get("status") == "PASS"
                and results[0].get("windows_inference") == "PASS"
                and results[0].get("frames") == 96000, "The actual two-second Windows inference did not qualify.")
        observation = results[0]
        observation["firewall"] = firewall
    after = verify_installed(args)
    write_json(args.work / "evidence" / (args.stage + "-installed-after.json"), after)
    require(before["source_wheel"] == after["source_wheel"]
            and before["installed_wheel_members"] == after["installed_wheel_members"],
            "The installed application changed during qualification.")
    observation.update(application_commit=APP_COMMIT, application_tree=APP_TREE,
                       installed_python_files=RUNTIME_PYTHON_FILES,
                       installed_wheel_members=WHEEL_MEMBERS,
                       wheel_sha256=before["source_wheel"]["wheel_sha256"],
                       helper_sha256=SHARED_SCRIPT_SHA, controller_sha256=digest(__file__),
                       loaded_origins=loaded_origins(), pyav=pyav_binding(args),
                       generated_audio_uploads="NONE", model_runtime_uploads="NONE",
                       application55_dependency_changes=False)
    write_json(args.work / "evidence" / (args.stage + ".json"), observation)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "build-runtime", "audit", "assets", "render"))
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--pyav-work", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--firewall-report", type=Path)
    parser.add_argument("--accept-personal-noncommercial", action="store_true")
    args = parser.parse_args()
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 9)
            and struct.calcsize("P") == 8 and sys.flags.isolated and sys.dont_write_bytecode,
            "Use the exact native x64 CPython3.11.9 with -I -B.")
    args.work = args.work.absolute()
    args.pyav_work = args.pyav_work.resolve(strict=True)
    args.source_root = args.source_root.resolve(strict=True)
    require(args.accept_personal_noncommercial, "This is the explicit approved personal noncommercial profile.")
    if args.stage in ("audit", "render"):
        require(args.firewall_report is not None, "The offline stage requires its exact firewall receipt.")
    head = subprocess.check_output(["git", "-C", str(PROJECT.parent), "rev-parse", "HEAD"], text=True).strip()
    require(head == os.environ["GITHUB_SHA"], "Qualification checkout differs from its triggering source.")
    try:
        if args.stage == "prepare":
            prepare(args)
        elif args.stage == "build-runtime":
            build_runtime(args)
        else:
            installed_stage(args)
    except BaseException as error:
        directory = args.work / "evidence"
        if directory.is_dir():
            import traceback
            write_json(directory / (args.stage + "-failure.json"), {
                "status": "FAIL", "stage": args.stage, "error_type": type(error).__name__,
                "error": str(error), "traceback": traceback.format_exc(),
                "actual_musicgen_inference": "NOT_ACCEPTED", "payload_uploads": "NONE"})
        raise


if __name__ == "__main__":
    main()
