"""Prepare the exact retained current Setup for a separately qualified owner.

This is a temporary installed-CORE input driver, not a lifecycle/NVDA rerun.
The historical6556 CORE only owns the exact current Inno child and its uninstall.
The current target is admitted independently by the stock source-wheel verifier
on the build host and the exact current installed_identity under its venv.
No owner, model, translation, export or quality operation is performed here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import stat
import subprocess
import sys
import time
from types import SimpleNamespace

APP = "016373a0dbb7270d5f2da8ba45112a91b4d784fa"
TREE = "a3f2de3c828f153484be9fb28efb37d6c1051203"
DRIVER_APP = "6556e370c7b179161148c03ee74c375ccdf99be5"
DRIVER_TREE = "9e9e9ff2c419461e5584fe6059311dcd2d69f464"
SETUP_QUALIFICATION = "ba7d1f056e747907f6c1207ca61103910a2c75e0"
SETUP_QUALIFICATION_TREE = "2d54abc499848ecd2b72f89c569453dead28dc7c"
HERE = "carr-library/scripts/qualification/application/prepare_retained_setup_core.py"
NATIVE = "carr-library/scripts/windows_setup_nvda_smoke.py"
NATIVE_BLOB = "25f00c2d30a803b92e562665a1107367588fbb47"
CONTRACT = "carr-library/packaging/successor-setup-nvda-owner-inputs.json"
CONTRACT_BLOB = "1d49b650b129946041f3ee7607eb57edf30ab382"
CURRENT_IDENTITY = "carr-library/scripts/qualification/application/installed_core_identity.py"
CURRENT_IDENTITY_BLOB = "b7f54dbcf4fb560db410516d7230cff74e5c4991"
SOURCE_WHEEL_BLOB = "8e74ae23a7f299824dcee67c326580738be98651"
MANIFEST_SHA256 = "57bb7b758f45604091d0b84617da96ae2fbed9f69dd86e0c94f2e2d01d9a0e0d"
WHEEL_BYTES = 2737463
WHEEL_SHA256 = "24099299ef97b68aef58129c2f2faab49bb934a9a0e2805cdaba1b6d3a556b46"
SCHEMA = "resonance-current-setup-installed-owner-core/1"
COMMON = ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-")
# The exact executed d58 stock source-proof body is inserted below.
SOURCE_PROOF_CODE = "import hashlib, json, pathlib, runpy, shutil, subprocess, sys\nbundle, project, target = (pathlib.Path(value).resolve() for value in sys.argv[1:4])\ncommit, tree = sys.argv[4:6]\ngit = pathlib.Path(shutil.which('git')).resolve(strict=True)\nassert git.is_absolute() and sys.flags.isolated and sys.dont_write_bytecode\ndef current(*args):\n    return subprocess.check_output([str(git), '--no-replace-objects', '-C', str(project), *args], timeout=15)\nassert current('rev-parse', 'HEAD').decode().strip() == commit\nassert current('rev-parse', 'HEAD^{tree}').decode().strip() == tree\ncurrent('diff', '--exit-code', 'HEAD', '--')\nraw = (bundle / 'bundle-manifest.json').read_bytes()\nmanifest = json.loads(raw)\nassert manifest['source_commit'] == commit and manifest['source_tree'] == tree\nwheels = [name for name in manifest['files'] if name.startswith('wheelhouse/universal_research_library-') and name.endswith('.whl')]\nassert len(wheels) == 1\nwheel = (bundle / wheels[0]).resolve(strict=True)\nassert wheel.is_relative_to(bundle)\nverifier = project / 'packaging/source_wheel.py'\nassert verifier.read_bytes() == current('show', commit + ':carr-library/packaging/source_wheel.py')\nproof = runpy.run_path(str(verifier))['verify_application_wheel'](wheel, project.parent, commit)\nassert proof['source_commit'] == commit and proof['source_tree'] == tree\nassert proof['wheel_sha256'] == manifest['files'][wheels[0]]\nassert proof['required_runtime_files'] == 475\nproof.update(status='PASS', wheel_relative=wheels[0], manifest_sha256=hashlib.sha256(raw).hexdigest(),\n             verifier_sha256=hashlib.sha256(verifier.read_bytes()).hexdigest())\ntarget.write_text(json.dumps(proof, indent=2, sort_keys=True) + '\\n', encoding='utf-8')\nprint(json.dumps(proof, sort_keys=True))\n"

CURRENT_IDENTITY_CODE = r'''import hashlib,json,pathlib,runpy,sys
from types import SimpleNamespace
root,commit,application,bundle,proof,proof_sha,output = sys.argv[1:]
root,application,bundle,proof = (pathlib.Path(value).resolve(strict=True)
    for value in (root,application,bundle,proof))
output=pathlib.Path(output)
path = root / "carr-library/scripts/qualification/application/installed_core_identity.py"
raw=path.read_bytes()
assert hashlib.sha1(b"blob "+str(len(raw)).encode("ascii")+b"\0"+raw).hexdigest()=="b7f54dbcf4fb560db410516d7230cff74e5c4991"
scope=runpy.run_path(str(path),run_name="_current_owner_core_identity")
args=SimpleNamespace(source_root=application/"carr-library",qualification_root=root,
    qualification_commit=commit,bundle=bundle,source_proof=proof,source_proof_sha256=proof_sha)
value=scope["installed_identity"](args)
data=(json.dumps(value,ensure_ascii=True,sort_keys=True,indent=2)+"\n").encode("ascii")
assert len(data)<=8*1024**2
with output.open("xb") as stream:
    stream.write(data)
print(json.dumps({"status":"PASS","commit":value["commit"],"wheel_sha256":value["wheel_sha256"],
    "manifest_sha256":value["manifest_sha256"]},sort_keys=True))
'''


def require(value, message):
    if not value:
        raise AssertionError(message)


def git(root, *arguments):
    executable = shutil.which("git")
    require(executable and Path(executable).is_absolute(), "Use absolute Git.")
    value = subprocess.check_output([executable, "--no-replace-objects", "-C", str(root), *arguments], timeout=30)
    require(len(value) <= 8 * 1024**2, "Git data exceeds its bound.")
    return value


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def ordinary(value, *, exists=True, directory=False):
    path = Path(value).absolute()
    require(path.drive and not str(path).startswith(("\\\\", "//")) and ".." not in path.parts,
            "Use ordinary absolute Windows paths.")
    for item in (path, *path.parents):
        if not os.path.lexists(item):
            continue
        info = item.lstat()
        require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Linked or reparse paths are not admitted.")
    if exists:
        info = path.stat()
        require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                "A required ordinary file or directory is missing.")
    return path


def read(path, maximum=8 * 1024**2):
    path = ordinary(path)
    before = path.stat()
    require(0 < before.st_size <= maximum, "A metadata file exceeds its bound.")
    raw = path.read_bytes()
    after = path.stat()
    require(len(raw) == before.st_size
            and (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
                (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
            "Metadata changed during reading.")
    return raw


def decode(raw):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            require(key not in value, "Duplicate evidence JSON key.")
            value[key] = item
        return value
    return json.loads(raw.decode("utf-8-sig", errors="strict"), object_pairs_hook=unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite evidence JSON.")))


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, indent=2) + "\n").encode("ascii")


def save(path, value):
    raw = encoded(value)
    require(len(raw) <= 8 * 1024**2, "Evidence exceeds its bound.")
    with Path(path).open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def row(path):
    raw = read(path)
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def source_file(root, commit, relative, expected):
    path = ordinary(root / relative)
    raw = read(path)
    require(blob(raw) == expected and raw == git(root, "show", commit + ":" + relative),
            "A pinned source file differs.")
    return path


def source_checkout(root, commit, tree=None):
    require(git(root, "rev-parse", "HEAD").decode().strip() == commit
            and (tree is None or git(root, "rev-parse", "HEAD^{tree}").decode().strip() == tree),
            "A declared checkout has another exact identity.")
    git(root, "diff", "--exit-code", "HEAD", "--")


def paths(args):
    for name in ("driver_state", "host_python"):
        setattr(args, name, ordinary(getattr(args, name)).resolve(strict=True))
    for name in ("source_root", "application", "setup_qualification", "qualification", "inputs"):
        setattr(args, name, ordinary(getattr(args, name), directory=True).resolve(strict=True))
    for name in ("work", "evidence"):
        setattr(args, name, ordinary(getattr(args, name), exists=False))
    require(re.fullmatch("[0-9a-f]{40}", args.qualification_commit), "Use one exact owner qualification commit.")
    roots = [args.source_root.parent, args.application, args.setup_qualification, args.qualification]
    require(all(a != b and not a.is_relative_to(b) and not b.is_relative_to(a)
                for index, a in enumerate(roots) for b in roots[index + 1:]),
            "Keep all four source checkouts separate.")
    data_roots = (args.work, args.evidence, args.inputs)
    require(all(a != b and not a.is_relative_to(b) and not b.is_relative_to(a)
                for index, a in enumerate(data_roots) for b in data_roots[index + 1:]),
            "Keep immutable inputs, installed work and retained evidence separate.")
    for path in (args.work, args.evidence, args.inputs):
        require(not any(path == root or path.is_relative_to(root) or root.is_relative_to(path) for root in roots),
                "Installation inputs/work/evidence must stay outside all source checkouts.")
    source_checkout(args.source_root.parent, DRIVER_APP, DRIVER_TREE)
    source_checkout(args.application, APP, TREE)
    source_checkout(args.setup_qualification, SETUP_QUALIFICATION, SETUP_QUALIFICATION_TREE)
    source_checkout(args.qualification, args.qualification_commit)
    own = ordinary(Path(__file__).resolve(strict=True))
    require(own == args.qualification / HERE and read(own) == git(args.qualification, "show", args.qualification_commit + ":" + HERE),
            "The input driver is not its committed owner source.")
    source_file(args.qualification, args.qualification_commit, CURRENT_IDENTITY, CURRENT_IDENTITY_BLOB)
    source_file(args.application, APP, "carr-library/packaging/source_wheel.py", SOURCE_WHEEL_BLOB)
    return {name: str(getattr(args, name)) for name in (
        "driver_state", "host_python", "source_root", "application", "setup_qualification",
        "qualification", "inputs", "work", "evidence")} | {"qualification_commit": args.qualification_commit}


def tools(args):
    require(not any(os.environ.get(name) for name in
        ("GITHUB_TOKEN", "GH_TOKEN", "HF_TOKEN", "HUGGING_FACE_HUB_TOKEN")),
        "The installed input driver must not receive acquisition credentials.")
    selected = paths(args)
    driver = decode(read(args.driver_state))
    require(driver.get("status") == "READY" and driver.get("application_commit") == DRIVER_APP
            and driver.get("application_tree") == DRIVER_TREE and driver.get("core_dependencies") == 18
            and driver.get("model_inference") == "NOT_RUN",
            "Use the separate original sealed CORE driver state.")
    bundle = ordinary(driver["bundle"], directory=True).resolve(strict=True)
    proof = ordinary(driver["source_proof"]).resolve(strict=True)
    require(Path(sys.executable).resolve(strict=True) == ordinary(driver["installed_python"]).resolve(strict=True)
            and sys.flags.isolated and sys.dont_write_bytecode,
            "Run this helper through the original driver venv.")
    native_path = source_file(args.setup_qualification, SETUP_QUALIFICATION, NATIVE, NATIVE_BLOB)
    native = runpy.run_path(str(native_path), run_name="_retained_current_setup_core_input")
    contract_path = source_file(args.setup_qualification, SETUP_QUALIFICATION, CONTRACT, CONTRACT_BLOB)
    contract = decode(read(contract_path))
    require(contract["application_commit"] == APP and contract["application_tree"] == TREE
            and set(contract["files"]) == {"setup", "qualification"}, "The current input authority changed.")
    delegated = SimpleNamespace(source_root=args.source_root, successor_root=args.application,
        qualification_root=args.setup_qualification, qualification_commit=SETUP_QUALIFICATION,
        bundle=bundle, source_proof=proof, source_proof_sha256=driver["source_proof_sha256"])
    for name in ("setup", "qualification"):
        item = contract["files"][name]
        setattr(delegated, name, ordinary(args.inputs / item["name"]).resolve(strict=True))
        setattr(delegated, name + "_bytes", item["bytes"])
        setattr(delegated, name + "_sha256", item["sha256"])
    shared, unused_nvda, standard, retention, before = native["load_tools"](delegated)
    successor, checked = native["successor_tools"](delegated, shared)
    admitted = native["successor_retained_inputs"](delegated, retention, successor, checked)
    require(admitted["bundle_manifest_sha256"] == MANIFEST_SHA256
            and admitted["successor_admission"]["current_source_wheel"]["wheel_sha256"] == WHEEL_SHA256,
            "The current retained manifest or qualified wheel identity changed.")
    return selected, driver, delegated, native, shared, standard, checked, admitted, before


def target_paths(args):
    target = args.work / "Resonance owner CORE"
    bundle = target / "app"
    return target, bundle, bundle / ".venv/Scripts/python.exe"


def registered_location(standard):
    """Read only the ownership location, including an incomplete failed install."""
    import winreg
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, standard["REGISTRY"], 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY)
    except FileNotFoundError:
        return None
    with key:
        value = winreg.QueryValueEx(key, "InstallLocation")[0]
    require(type(value) is str and value, "An existing installation has no safe ownership location.")
    return Path(value).resolve(strict=False)


def registration(target, standard):
    value = standard["registry"]()
    require(value is not None and Path(value["InstallLocation"]).resolve(strict=True) == target.resolve(strict=True)
            and value["NoModify"] == 0
            and str(target / "maintenance/ResonanceSetup.exe") in value["ModifyPath"],
            "The current quiet installation registration is incomplete or foreign.")
    return value


def target_admission(args, standard, admitted, label):
    target, bundle, python = target_paths(args)
    manifest_raw = read(bundle / "bundle-manifest.json")
    manifest = decode(manifest_raw)
    require(hashlib.sha256(manifest_raw).hexdigest() == MANIFEST_SHA256
            and manifest["source_commit"] == APP and manifest["source_tree"] == TREE,
            "The installed target manifest differs from the exact current Setup authority.")
    require(decode(read(bundle / "application-source.json")) ==
            admitted["successor_admission"]["current_source_wheel"],
            "The installed application source proof differs from the retained current authority.")
    proof_path = args.evidence / ("source-wheel-" + label + ".json")
    require(not os.path.lexists(proof_path), "The fresh source-wheel proof path must be new.")
    code = "import importlib.metadata,sys\nassert sys.version_info[:2] == (3,11)\nassert importlib.metadata.version('packaging') == '26.4'\n" + SOURCE_PROOF_CODE
    standard["owned_process"]([args.host_python, "-I", "-B", "-X", "utf8", "-c", code,
        bundle, args.application / "carr-library", proof_path, APP, TREE],
        cwd=args.work, log=args.evidence / ("source-wheel-" + label + "-process.log"), timeout=300)
    proof_raw = read(proof_path)
    proof = decode(proof_raw)
    expected = dict(admitted["successor_admission"]["current_source_wheel"])
    wheels = [name for name in manifest["files"]
              if name.startswith("wheelhouse/universal_research_library-") and name.endswith(".whl")]
    require(len(wheels) == 1, "The current first-party wheel is ambiguous.")
    expected.update(status="PASS", wheel_relative=wheels[0], manifest_sha256=MANIFEST_SHA256,
        verifier_sha256=hashlib.sha256(read(args.application / "carr-library/packaging/source_wheel.py")).hexdigest())
    require(proof == expected and manifest["files"][wheels[0]] == WHEEL_SHA256
            and (bundle / wheels[0]).stat().st_size == WHEEL_BYTES,
            "The fresh stock source proof differs from the exact current retained wheel.")
    identity_path = args.evidence / ("installed-" + label + ".json")
    proof_sha = hashlib.sha256(proof_raw).hexdigest()
    standard["owned_process"]([python, "-I", "-B", "-X", "utf8", "-c", CURRENT_IDENTITY_CODE,
        args.qualification, args.qualification_commit, args.application, bundle,
        proof_path, proof_sha, identity_path],
        cwd=args.work, log=args.evidence / ("installed-" + label + "-process.log"), timeout=300)
    current = decode(read(identity_path))
    require(current["commit"] == APP and current["tree"] == TREE
            and current["manifest_sha256"] == MANIFEST_SHA256
            and current["wheel_sha256"] == WHEEL_SHA256
            and current["source_proof_sha256"] == proof_sha
            and current["installed_python_files"] == 475 and current["installed_wheel_members"] == 563
            and current["wheel_archive_members"] == 564
            and current["bundle_profile"] == "QUALIFIED_FULL_SETUP55"
            and len(current["core_versions"]) == 55,
            "The actual target qualified full Setup admission is incomplete.")
    registration(target, standard)
    return {"bundle": str(bundle), "python": str(python), "source_proof": str(proof_path),
        "source_proof_sha256": proof_sha, "installed_identity": current,
        "manifest": {"bytes": len(manifest_raw), "sha256": MANIFEST_SHA256},
        "stock_source_wheel_proof": proof}


def prepare(args, selected, delegated, standard, checked, admitted, driver_before):
    require(not os.path.lexists(args.work) and not os.path.lexists(args.evidence),
            "Prepare requires new work and evidence directories.")
    require(registered_location(standard) is None, "Do not replace an existing Resonance installation.")
    shortcuts = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Resonance"
    require(not os.path.lexists(shortcuts), "Do not modify existing Resonance shortcuts.")
    args.work.mkdir()
    args.evidence.mkdir()
    args.evidence_owned = True
    target, bundle, python = target_paths(args)
    require(not os.path.lexists(target), "The current installation target must be new.")
    parent = args.work.stat()
    intent = {"schema": SCHEMA, "status": "OWNED_INSTALL_INTENT", "paths": selected,
        "work_identity": {"device": parent.st_dev, "inode": parent.st_ino},
        "target": str(target), "setup": {
            "path": str(delegated.setup), "bytes": delegated.setup_bytes, "sha256": delegated.setup_sha256},
        "qualification": {"path": str(delegated.qualification), "bytes": delegated.qualification_bytes,
                          "sha256": delegated.qualification_sha256},
        "registration_and_shortcuts_absent_before": True,
        "application_commit": APP, "application_tree": TREE,
        "driver_application_commit": DRIVER_APP, "driver_application_tree": DRIVER_TREE}
    save(args.evidence / "prepare-intent.json", intent)
    save(args.evidence / "input-admission.json", admitted)
    save(args.evidence / "source-before.json", checked)
    save(args.evidence / "driver-before.json", driver_before)
    standard["owned_process"]([delegated.setup, *COMMON, "/DIR=" + str(target),
        "/LOG=" + str(args.evidence / "install.log")],
        cwd=args.work, log=args.evidence / "install-process.log", timeout=1200)
    require(python.is_file() and (bundle / ".venv/.installation-complete").is_file(),
            "The actual current quiet Setup did not complete offline installation.")
    current = target_admission(args, standard, admitted, "before")
    return {"schema": SCHEMA, "status": "READY", "application_commit": APP, "application_tree": TREE,
        "setup_qualification_commit": SETUP_QUALIFICATION,
        "owner_qualification_commit": args.qualification_commit,
        "setup": intent["setup"], "qualification": intent["qualification"],
        "target": str(target), **current,
        "source_before_sha256": row(args.evidence / "source-before.json")["sha256"],
        "original_driver": driver_before, "driver_scope": "PROCESS_LAUNCH_AND_CLEANUP_ONLY_NOT_CURRENT_APP",
        "scope": "Fresh current Setup install and exact current source/installed CORE admission",
        "setup_lifecycle12": "ORIGINAL_ACCEPTED_NOT_REEXECUTED",
        "nvda16": "SEPARATE_RETAINED_GATE_NOT_REEXECUTED_BY_THIS_HELPER", "model": "NOT_RUN", "owner": "NOT_RUN"}


def owned_intent(args, selected):
    value = decode(read(args.evidence / "prepare-intent.json"))
    require(value.get("schema") == SCHEMA and value.get("status") == "OWNED_INSTALL_INTENT"
            and value.get("paths") == selected and value.get("registration_and_shortcuts_absent_before") is True,
            "The current owned installation intent differs.")
    parent = ordinary(args.work, directory=True).stat()
    require(value["work_identity"] == {"device": parent.st_dev, "inode": parent.st_ino}
            and value["target"] == str(target_paths(args)[0]), "The owned work directory changed.")
    return value


def verify(args, selected, standard, checked, admitted):
    owned_intent(args, selected)
    before = decode(read(args.evidence / "current-core-state.json"))
    require(before["status"] == "READY" and before["application_commit"] == APP
            and before["application_tree"] == TREE, "The current installed state is not ready.")
    current = target_admission(args, standard, admitted, "after")
    require(read(args.evidence / "source-wheel-after.json") == read(args.evidence / "source-wheel-before.json")
            and current["installed_identity"] == before["installed_identity"]
            and checked == decode(read(args.evidence / "source-before.json")),
            "Current source, complete stock wheel proof or actual installed CORE changed after owner use.")
    return {"schema": SCHEMA, "status": "PASS", "phase": "Verify",
        "application_commit": APP, "application_tree": TREE, "current": current,
        "source_before_after_equal": True, "model_operation": "NOT_RUN"}


def cleanup(args, selected, standard):
    intent = owned_intent(args, selected)
    target, bundle, python = target_paths(args)
    location = registered_location(standard)
    require(location is None or location == target.resolve(strict=False),
            "Do not uninstall a foreign registered target.")
    uninstaller = target / "unins000.exe"
    did_uninstall = False
    if os.path.lexists(uninstaller):
        ordinary(uninstaller)
        require(ordinary(target, directory=True).parent == args.work,
                "The uninstaller is outside the owned new target.")
        standard["owned_process"]([uninstaller, *COMMON,
            "/LOG=" + str(args.evidence / "uninstall.log")],
            cwd=args.work, log=args.evidence / "uninstall-process.log", timeout=300)
        did_uninstall = True
    else:
        require(location is None and not bundle.exists() and not (target / "maintenance").exists(),
                "An incomplete owned install has no usable ordinary uninstaller.")
    require(standard["registry"]() is None and not bundle.exists() and not (target / "maintenance").exists()
            and not uninstaller.exists() and not (target / "unins000.dat").exists(),
            "Stock uninstall left current program files or registration.")
    if target.exists():
        require({path.name for path in target.iterdir()} <= {"managed-install.ini", "installation.lease"},
                "The owned target has unexpected residual files.")
    shortcuts = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Resonance"
    require(not shortcuts.exists() or not any(shortcuts.iterdir()),
            "Stock uninstall left current Start-menu entries.")
    return {"schema": SCHEMA, "status": "PASS", "phase": "Cleanup",
        "target": intent["target"], "actual_uninstall": did_uninstall,
        "current_program_files_absent": True, "registration_absent": True,
        "source_data_model_payload_deleted": False}


def run(args):
    selected, driver, delegated, native, shared, standard, checked, admitted, before = tools(args)
    args.evidence_owned = False
    if args.stage == "Prepare":
        require(not os.path.lexists(args.work) and not os.path.lexists(args.evidence),
                "Prepare must not write into existing work or evidence.")
    else:
        ordinary(args.evidence, directory=True)
        owned_intent(args, selected)
        args.evidence_owned = True
    result, primary = None, None
    started = time.monotonic()
    try:
        if args.stage == "Prepare":
            result = prepare(args, selected, delegated, standard, checked, admitted, before)
        elif args.stage == "Verify":
            result = verify(args, selected, standard, checked, admitted)
        else:
            result = cleanup(args, selected, standard)
    except BaseException as error:
        primary = error
        raise
    finally:
        if args.evidence_owned:
            pending = primary
            try:
                after = shared["installed_identity"](delegated)
                require(after == before, "The unchanged historical process driver was modified.")
                save(args.evidence / ("driver-after-" + args.stage.lower() + ".json"), after)
            except BaseException as error:
                if pending is not None:
                    pending.add_note("Original driver after-check also failed: " + type(error).__name__)
                else:
                    pending = error
            try:
                save(args.evidence / (args.stage.lower() + "-result.json"), {
                    "schema": SCHEMA, "phase": args.stage,
                    "status": "PASS" if pending is None else "FAIL",
                    "seconds": round(time.monotonic() - started, 3),
                    "error_type": type(pending).__name__ if pending is not None else None,
                    "result": result, "current_app": APP, "historical_driver": DRIVER_APP,
                    "model_operation": "NOT_RUN"})
            except BaseException as error:
                if pending is not None:
                    pending.add_note("Input-driver evidence retention also failed: " + type(error).__name__)
                else:
                    pending = error
            if primary is None and pending is not None:
                raise pending
    if args.stage == "Prepare":
        save(args.evidence / "current-core-state.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("Prepare", "Verify", "Cleanup"), required=True)
    for name in ("driver-state", "source-root", "application", "setup-qualification", "qualification",
                 "inputs", "work", "evidence", "host-python"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    args = parser.parse_args()
    value = run(args)
    print(json.dumps({"status": value["status"], "stage": args.stage,
        "application_commit": APP, "historical_driver_commit": DRIVER_APP,
        "model_operation": "NOT_RUN"}, sort_keys=True))


if __name__ == "__main__":
    main()
