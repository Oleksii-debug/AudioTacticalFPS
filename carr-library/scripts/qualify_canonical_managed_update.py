"""Reuse two retained installers with the original actual managed-update probe.

This diagnostic never compiles a setup, builds an application, downloads a model,
configures a production publisher or replaces the primary receiver installation.
It runs only in its own disposable Windows job after the exact current core has
passed the unchanged receiver. The legacy overall failure remains explicit.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import types
import unittest
import zipfile

HERE = Path(__file__).resolve().parent
SOURCE_COMMIT = "14003785610c18b625a24cdd12f6ce65115f8159"
SOURCE_TREE = "bb836a361fb1afee0854ca05186c9cfb8a31fb56"
RECEIVER_BLOB = "a630beaca662425033a67902b4347205682a30ba"
IDENTITY_BLOB = "dccdbc8e1fd2ad90d9ff47a254c0b88e2c65db7f"
SOURCE_FILES = 4143
INSTALLED_FILES = 480
SOURCE_CASES = 10
OLD_SOURCE = "4633cfb4791dc081e58efd66fd77a0ae21f1c521"
OLD_TREE = "e1bea9c1614ef31c2ca944059edf3dd816b3c79c"
OLD_RUN = 47244949850
OLD_JOB = 144745737102
OLD_ARTIFACT = {"id": 15797520786,
    "name": "Resonance-Windows-complete-" + OLD_SOURCE,
    "bytes": 664927224,
    "sha256": "3a969d622260bcbafbf513f696979760f6ed579fb1652d6a0368fd8af23f3026"}
OLD_FILES = {
    "ResonanceSetup.exe": {
        "bytes": 664882522,
        "sha256": "d9c9cf06eafab56d851c5792ebd799d798398221a51a42c77a1360cd49ffe0aa"
    },
    "START_HERE_UK.txt": {
        "bytes": 17158,
        "sha256": "e6dd4f42960c237bce5fea5646ef174e90497fdcb604baea440a305f18515a15"
    },
    "setup-build.json": {
        "bytes": 1678,
        "sha256": "9d325b5b1f59631d70eb4676b0e84bc50309fce6fce41bacb2463a7c607c796f"
    },
    "standard-installer-qualification.json": {
        "bytes": 2379,
        "sha256": "dd2be87d21b8a7ed0aff0256fcadc517ac5ab3fa1833fc7366729a8acdaf7ad6"
    },
    "standard-ukrainian-voice-qualification.json": {
        "bytes": 8825,
        "sha256": "631dbbda6c1ebec35c4cff7d04705ba4cf3e71b025efa17ac1d7d24ad9303c0e"
    },
    "standard-nvda-qualification.json": {
        "bytes": 1757,
        "sha256": "e7ca1cb5e5e2b1b6ec6523ef6d636c76ab87a21ff266cc48e6d4a381ce4a6606"
    },
    "standard-musicgen-qualification.json": {
        "bytes": 4140,
        "sha256": "facab7ed963ee0d1d64e191f040a9c1c0cc3d490081bd175ae9609508056bc9b"
    },
    "core-installation-qualification.json": {
        "bytes": 4510,
        "sha256": "c07184dfda504645118850515c8bebaa457cdfdc8cf5f954d991cb79537ae692"
    },
    "standard-delivery-verification.json": {
        "bytes": 2865,
        "sha256": "3fcbd0a30331c918ee6f1490d5ed2b8ac46c508b6cb882b501488bd1661ad710"
    }
}
PRODUCT_PINS = {
    "carr-library/src/carr_library/security/managed_installation.py": "bd76ab73512254e4efda06b2722ee3080f924f11",
    "carr-library/src/carr_library/security/anchors.py": "df49603b28a3011dd7d06d599a07d6c087004fee",
    "carr-library/src/carr_library/security/updates.py": "0db5d3e3335510967fc4d5f40faaa87e411b53cd",
    "carr-library/src/carr_library/installation_lease.py": "0114cc74398d3846d64babf8eb8cf3996b46e99d",
    "carr-library/packaging/windows_installer/setup.iss.in": "4b8ad93718e4e04e088478648247552ca1969ac8",
    "carr-library/packaging/windows_installer/managed_update.py": "e24bfc423ae1d714ade5ebfb5e9e4f841f59aad4",
    "carr-library/packaging/source_wheel.py": "8e74ae23a7f299824dcee67c326580738be98651",
    "carr-library/packaging/build_windows_bundle.py": "a3853716f2db5edfc91a981d748eef1ad3342adb",
    "carr-library/packaging/windows-semantic-cp311.lock": "1179b719c5e61dd8098ffe353d3160ddc5599b8e",
    "carr-library/scripts/windows_managed_update_smoke.py": "76f89c293248411365cfa468011db10d9822502f",
    "carr-library/scripts/windows_standard_installer_smoke.py": "f7ad5d260eb4c30809cbcb536094c13cc7b4c023",
    "carr-library/packaging/windows_installer/build_setup.py": "7546c3c8b2601a5099143ab1d2231a3c02fd704b",
    "carr-library/packaging/windows_installer/create_update_target.py": "a8a706b177e0013578612ce97c74e21f485c6cd5",
    "carr-library/packaging/windows_installer/maintenance.py": "3bd7ea6138102ef68d6bfb03779b1c7b2ed9cd90",
    "carr-library/packaging/create_delivery.py": "a6b1dbe00e48d887924c8780531898431fb40138",
    "carr-library/packaging/install_windows.py": "cf4c47db526c68b820ea7630cb9ecaa3b55db9f8",
    "carr-library/packaging/trusted-client.lock": "6c4b48ac09572dc259d62d0d801057ab47c04583",
    "carr-library/packaging/trusted-client-dependencies.json": "64891aff3bdc46a7d92f26a7d620ec8c1ef8fbb7",
    "carr-library/scripts/ci_check.py": "edbfc9f09d45ad5ba93bd3cd4f4b741e8df41bb5"
}
PASS_FIELDS = ("status", "actual_inno", "actual_windows_registration",
    "actual_windows_vault", "live_app_exclusion", "full_wrapper_rollback",
    "actual_backup_restore", "update", "repair", "uninstall", "user_source_preserved")
MAX_TEXT = 16 * 1024**2
MAX_RETAINED = 96 * 1024**2


def require(value, message):
    if not value:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def decode(raw):
    def pairs(items):
        value = {}
        for key, item in items:
            require(key not in value, "Duplicate JSON field.")
            value[key] = item
        return value
    return json.loads(raw, object_pairs_hook=pairs)


def load_receiver():
    path = HERE / "receive_canonical_core.py"
    raw = path.read_bytes()
    require(blob(raw) == RECEIVER_BLOB, "The independently reviewed receiver changed.")
    module = types.ModuleType("_managed_original_receiver")
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    require(module.read_bound(path) == raw, "The receiver changed during import.")
    return module


def digest_held(stream, size):
    # Drop BufferedReader read-ahead; reread the same descriptor, not its name.
    stream.seek(0, os.SEEK_END)
    os.lseek(stream.fileno(), 0, os.SEEK_SET)
    total, value = 0, hashlib.sha256()
    try:
        while block := os.read(stream.fileno(), min(1024**2, size - total + 1)):
            total += len(block)
            require(total <= size, "A held input grew.")
            value.update(block)
        require(total == size, "A held input was truncated.")
        return value.hexdigest()
    finally:
        stream.seek(0, os.SEEK_END)
        stream.seek(0)


def hold(stack, publisher, path, expected, rows):
    path = Path(path)
    require(path.lstat().st_nlink == 1, "Hard-linked execution inputs are not admitted.")
    stream = stack.enter_context(publisher._file(path))
    require(os.fstat(stream.fileno()).st_size == expected["bytes"]
            and digest_held(stream, expected["bytes"]) == expected["sha256"],
            "The held original differs: " + path.name)
    rows.append((stream, dict(expected)))
    return stream


def sweep(rows):
    for stream, expected in rows:
        require(digest_held(stream, expected["bytes"]) == expected["sha256"],
                "An earlier held original changed before completion.")


def row(raw):
    return {"bytes": len(raw), "sha256": sha(raw)}


def admit(args):
    receiver = load_receiver()
    args.plan = args.work / "native-core-plan.json"
    control, publisher, plan, before, manifest_raw = receiver.read_plan(args,
        controller_process=args.phase != "installed")
    require(plan["operation"] == "native-core" and before["file_count"] == SOURCE_FILES,
            "Use this separate job's original complete core receiver plan.")
    for name, expected in PRODUCT_PINS.items():
        require(receiver.git_blob(receiver.read_bound(args.product / name)) == expected,
                "A fixed original managed-update dependency changed: " + name)
    run, attempt = os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"]
    require(re.fullmatch("[0-9]+", run) and re.fullmatch("[0-9]+", attempt), "Invalid owned attempt.")
    volume = Path(os.environ["SystemDrive"] + os.sep).resolve(strict=True)
    root = volume / ("resonance-canonical-managed-update-" + run + "-" + attempt)
    publisher._directories(root.parent)
    require(root != args.work and not root.is_relative_to(args.work)
            and not args.work.is_relative_to(root), "Managed and receiver work must be separate.")
    return receiver, control, publisher, plan, before, manifest_raw, root


def validate_legacy_metadata(run, job, artifact):
    require(run.get("id") == OLD_RUN and run.get("head_sha") == OLD_SOURCE
            and run.get("run_attempt") == 1 and run.get("event") == "push"
            and run.get("status") == "completed" and run.get("conclusion") == "failure"
            and run.get("path") == ".github/workflows/carr-windows.yml"
            and run.get("head_branch") == "resonance/res02-complete-integrated-20261203-0f16"
            and run.get("repository", {}).get("full_name") == "Oleksii-debug/AudioTacticalFPS",
            "The legacy overall FAIL is an immutable historical input, not current qualification.")
    require(job.get("id") == OLD_JOB and job.get("run_id") == OLD_RUN
            and job.get("head_sha") == OLD_SOURCE
            and job.get("name") == "Windows x64 / complete semantic, OCR and native installer delivery"
            and job.get("status") == "completed" and job.get("conclusion") == "success",
            "The separate actual legacy native job did not succeed.")
    require(artifact.get("id") == OLD_ARTIFACT["id"]
            and artifact.get("name") == OLD_ARTIFACT["name"]
            and artifact.get("size_in_bytes") == OLD_ARTIFACT["bytes"]
            and artifact.get("digest") == "sha256:" + OLD_ARTIFACT["sha256"]
            and artifact.get("expired") is False
            and artifact.get("workflow_run", {}).get("id") == OLD_RUN
            and artifact["workflow_run"].get("head_sha") == OLD_SOURCE,
            "The exact legacy archive is unavailable or changed.")


def legacy_inverse(publisher, path, *, expected=OLD_FILES, outer=OLD_ARTIFACT):
    """One fixed whole-SHA Actions envelope, nine original flat members."""
    with publisher._file(path) as held:
        require(os.fstat(held.fileno()).st_size == outer["bytes"]
                and digest_held(held, outer["bytes"]) == outer["sha256"],
                "The original legacy whole archive changed.")
        end = zipfile._EndRecData(held)
        require(end is not None and end[zipfile._ECD_ENTRIES_TOTAL] == len(expected)
                and end[zipfile._ECD_SIZE] <= 32768
                and not end[zipfile._ECD_DISK_NUMBER] and not end[zipfile._ECD_DISK_START],
                "The legacy ZIP central directory is not the exact bounded inventory.")
        held.seek(0)
        with zipfile.ZipFile(held) as archive:
            infos = archive.infolist()
            require(len(infos) == len(expected)
                    and {info.filename for info in infos} == set(expected)
                    and len({info.header_offset for info in infos}) == len(infos),
                    "The legacy ZIP must contain exactly the nine independent flat members.")
            for info in infos:
                declared = expected[info.filename]
                kind = stat.S_IFMT(info.external_attr >> 16)
                require(info.orig_filename == info.filename
                        and "/" not in info.filename and "\\" not in info.filename
                        and not info.is_dir() and kind in (0, stat.S_IFREG)
                        and not info.external_attr & (0x10 | 0x400)
                        and not info.flag_bits & (1 | 0x40 | 0x2000)
                        and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        and info.file_size == declared["bytes"]
                        and 0 <= info.header_offset < outer["bytes"]
                        and 0 <= info.compress_size <= outer["bytes"],
                        "A legacy ZIP member is aliased, linked, encrypted or oversized.")
                with archive.open(info) as stream:
                    digest, count = publisher._stream(stream, lambda: False, limit=declared["bytes"])
                require((count, digest) == (declared["bytes"], declared["sha256"]),
                        "An original legacy member differs from its raw byte declaration.")
        require(digest_held(held, outer["bytes"]) == outer["sha256"],
                "The admitted legacy ZIP changed during its inverse.")
        stamp = publisher._stamp(os.fstat(held.fileno()))
    return {"sha256": outer["sha256"], "bytes": outer["bytes"],
            "entries": len(expected), "files": expected, "_verified_stamp": stamp}


def setup_matches(prepared, original):
    require(type(prepared) is dict and type(original) is dict
            and prepared.get("status") == "SOURCE_PREPARED"
            and original.get("status") == "BUILT_NOT_INSTALLED"
            and set(original) == set(prepared) | {"setup_bytes", "setup_sha256", "toolchain"},
            "Only the original compiled receipt may complete the reconstructed inputs.")
    require(all(original[key] == value for key, value in prepared.items() if key != "status"),
            "The regenerated .iss, helper bytes, manifest or source differs from the compiled B receipt.")
    require(original["source_commit"] == SOURCE_COMMIT
            and original["managed_upgrade_protocol"] == "carr-managed-upgrade/1"
            and original["release_status"] == "unsigned-private-candidate"
            and original["authenticode_verified"] is False
            and original["windows_installation_verified"] is False
            and original["nvda_verified"] is False,
            "The original B compiler record has an unsupported identity or claim.")


def require_result(result, old, current, installed):
    require(type(result) is dict and all(result.get(name) == "PASS" for name in PASS_FIELDS),
            "An original real managed-update criterion did not pass.")
    require(result.get("schema") == 1 and result.get("source_a") == OLD_SOURCE
            and result.get("source_b") == SOURCE_COMMIT and OLD_SOURCE != SOURCE_COMMIT
            and old["bundle_manifest_sha256"] != current["bundle_manifest_sha256"]
            and result.get("setup_a_sha256") == old["setup_sha256"]
            and result.get("setup_b_sha256") == current["setup_sha256"]
            and re.fullmatch("[0-9a-f]{64}", result.get("target_sha256", ""))
            and Path(result["host_package"]).is_relative_to(Path(installed["carr_library"]))
            and result.get("production_publisher") == "NOT_CONFIGURED"
            and result.get("authenticode") == "NOT_CLAIMED" and result.get("nvda") == "NOT_RUN",
            "The original native result has a mismatched source, host or unsupported claim.")


def trusted_wheels(receiver, publisher, product, folder):
    review = decode(receiver.read_bound(product / "carr-library/packaging/trusted-client-dependencies.json"))
    expected = {item["filename"]: item["sha256"] for item in review["dependencies"]}
    require(len(expected) == 6 and {path.name for path in folder.iterdir()} == set(expected),
            "Only the original six hash-locked trusted-client wheels are allowed.")
    rows = {}
    for name, digest in expected.items():
        with publisher._file(folder / name) as stream:
            size = os.fstat(stream.fileno()).st_size
            require(0 < size <= 32 * 1024**2 and digest_held(stream, size) == digest,
                    "An original trusted-client wheel changed.")
        rows[name] = {"bytes": size, "sha256": digest}
    return rows


def received_python(stack, receiver, publisher, bundle, manifest_raw, rows, *, installed):
    manifest = decode(manifest_raw)
    for relative in ("runtime/python.exe", "runtime/Lib/venv/scripts/nt/python.exe"):
        path = bundle / relative
        hold(stack, publisher, path, {"bytes": path.stat().st_size,
            "sha256": manifest["files"][relative]}, rows)
    base = (bundle / "runtime/python.exe").resolve(strict=True)
    if not installed:
        require(not os.path.lexists(bundle / ".venv"), "Use a fresh independent host installation.")
        return base
    environment = (bundle / ".venv").resolve(strict=True)
    publisher._directories(environment)
    redirector = bundle / "runtime/Lib/venv/scripts/nt/python.exe"
    python = environment / "Scripts/python.exe"
    hold(stack, publisher, python, {"bytes": redirector.stat().st_size,
        "sha256": manifest["files"]["runtime/Lib/venv/scripts/nt/python.exe"]}, rows)
    cfg = receiver.read_bound(environment / "pyvenv.cfg", 8192)
    expected = {"home": str((bundle / "runtime").resolve(strict=True)), "include-system-site-packages": "false",
        "version": "3.11.18", "executable": str(base),
        "command": str(base) + " -m venv --without-pip " + str(environment)}
    values = {}
    for line in cfg.decode("utf-8").splitlines():
        key, separator, value = line.partition(" = ")
        require(separator == " = " and key in expected and key not in values,
                "The installed redirector has ambiguous configuration.")
        values[key] = value
    require(values == expected, "The installed host redirects outside this received core.")
    held = hold(stack, publisher, environment / "pyvenv.cfg", row(cfg), rows)
    require(held.read(len(cfg) + 1) == cfg, "The held venv configuration changed.")
    hold(stack, publisher, environment / ".installation-complete", row(b""), rows)
    return python


def finish_identity(receiver, control, publisher, args, plan, before, manifest_raw, report, evidence, primary):
    try:
        require(control.source_snapshot(args.product) == before, "Current source changed during the phase.")
        publisher._trusted_verify(Path(plan["bundle"]), manifest_bytes=manifest_raw)
        report["source_unchanged"] = report["complete_bundle_unchanged"] = True
    except BaseException as error:
        report["status"] = "FAIL"
        if primary is None:
            primary = error
        else:
            primary.add_note("Final original identity: " + repr(error)[:1000])
    primary = receiver.publish_final(evidence, report, primary)
    if primary is not None:
        raise primary


def disk_admission(publisher, plan, manifest_raw, root):
    bundle = Path(plan["bundle"])
    document = decode(manifest_raw)
    core_bytes = sum((bundle / name).stat().st_size for name in document["files"])
    require(0 < core_bytes < 8 * 1024**3, "The original core size is outside its finite allowance.")
    native_need = 8 * core_bytes + 4 * OLD_ARTIFACT["bytes"] + 4 * 1024**3
    setup_parent = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    setup_need = core_bytes + 1024**3
    selected = {"native_volume": str(root.parent), "native_free": shutil.disk_usage(root.parent).free,
        "native_required": native_need, "exact_setup_volume": str(setup_parent),
        "setup_free": shutil.disk_usage(setup_parent).free, "setup_required": setup_need,
        "core_sealed_bytes": core_bytes, "foreign_cleanup": False}
    selected["status"] = ("PASS" if selected["native_free"] >= native_need
                          and selected["setup_free"] >= setup_need else "REFUSED")
    return selected


def old_a(args):
    receiver, control, publisher, plan, before, manifest_raw, root = admit(args)
    require(not os.path.lexists(root), "Never reuse a prior managed acceptance directory.")
    root.mkdir()
    (root / "evidence").mkdir()
    report = {"schema": "resonance.canonical-managed-inputs/1", "status": "FAIL",
        "source_a": OLD_SOURCE, "source_b": SOURCE_COMMIT,
        "legacy_overall": "FAIL", "legacy_native_job": "PASS_LEGACY_FIXTURE_ONLY"}
    primary = None
    try:
        report["disk_admission"] = disk_admission(publisher, plan, manifest_raw, root)
        require(report["disk_admission"]["status"] == "PASS",
                "The separate native/rollback volume or exact template volume lacks free space.")
        client = receiver.GitHub(os.environ["GH_TOKEN"])
        run = client.get(receiver.API + "/actions/runs/" + str(OLD_RUN))
        job = client.get(receiver.API + "/actions/jobs/" + str(OLD_JOB))
        artifact = client.get(receiver.API + "/actions/artifacts/" + str(OLD_ARTIFACT["id"]))
        validate_legacy_metadata(run, job, artifact)
        receiver.write(root / "evidence/legacy-a-api.json", {"run": run, "job": job, "artifact": artifact})
        archive = root / "legacy-a.zip"
        client.download(receiver.API + "/actions/artifacts/" + str(OLD_ARTIFACT["id"]) + "/zip",
                        archive, OLD_ARTIFACT)
        del client
        os.environ.pop("GH_TOKEN", None)
        os.environ.pop("GITHUB_TOKEN", None)
        proof = legacy_inverse(publisher, archive)
        receiver.extract_verified(publisher, archive, root / "legacy-a",
            {name: item["sha256"] for name, item in OLD_FILES.items()}, proof)
        receiver.write(root / "evidence/legacy-a-inverse.json", proof)
        wheelhouse = root / "trusted-wheels"
        wheelhouse.mkdir()
        commands = control.Commands(args.product, root, root / "evidence", report)
        commands.env.pop("GH_TOKEN", None)
        commands.env.pop("GITHUB_TOKEN", None)
        commands.run("download-original-trusted-wheels", [sys.executable, "-I", "-B", "-X", "utf8",
            "-m", "pip", "--isolated", "--disable-pip-version-check", "download",
            "--only-binary=:all:", "--no-deps", "--require-hashes", "-r",
            args.product / "carr-library/packaging/trusted-client.lock", "--dest", wheelhouse], timeout=300)
        report["trusted_wheels"] = trusted_wheels(receiver, publisher, args.product, wheelhouse)
        report["legacy_members"] = OLD_FILES
        report["reconstructed_expected_text"] = ["core-installation-qualification.json",
                                                 "standard-delivery-verification.json"]
        report["all_nine_confirmed_in_fixed_original_zip"] = True
        report["status"] = "PASS"
    except BaseException as error:
        primary = error
        report["error"] = {"class": type(error).__name__, "message": str(error)[:2000]}
    finally:
        finish_identity(receiver, control, publisher, args, plan, before, manifest_raw, report,
                        root / "evidence/legacy-inputs.json", primary)


def worker_args(args, phase, wrapper_sha):
    return [Path(__file__).resolve(), "installed", "--product", args.product,
            "--work", args.work, "--plan-sha256", args.plan_sha256,
            "--worker-phase", phase, "--wrapper-sha256", wrapper_sha]


def host(args):
    receiver, control, publisher, plan, before, manifest_raw, root = admit(args)
    require(decode(receiver.read_bound(root / "evidence/legacy-inputs.json")).get("status") == "PASS",
            "Admit the exact legacy inputs before preparing a separate host.")
    report = {"schema": "resonance.canonical-managed-host/1", "status": "FAIL"}
    primary, rows = None, []
    try:
        commands = control.Commands(args.product, root, root / "evidence", report)
        bundle = Path(plan["bundle"])
        raw = receiver.read_bound(Path(__file__).resolve())
        with ExitStack() as stack:
            hold(stack, publisher, Path(__file__).resolve(), row(raw), rows)
            base = received_python(stack, receiver, publisher, bundle, manifest_raw, rows, installed=False)
            commands.run("install-separate-managed-host", [base, "-I", "-B", "-X", "utf8",
                bundle / "install_windows.py"], timeout=600, cwd=bundle)
            python = received_python(stack, receiver, publisher, bundle, manifest_raw, rows, installed=True)
            commands.run("managed-host-before-pip", [python, "-I", "-B", "-X", "utf8",
                *worker_args(args, "observe-before", sha(raw))], timeout=120)
            observed_before = decode(receiver.read_bound(root / "evidence/installed-observe-before.json"))
            require(observed_before["status"] == "PASS"
                    and observed_before["installed_before"]["python_files"] == INSTALLED_FILES,
                    "The original application must qualify before optional dependency installation.")
            wheels = trusted_wheels(receiver, publisher, args.product, root / "trusted-wheels")
            for name, expected in wheels.items():
                hold(stack, publisher, root / "trusted-wheels" / name, expected, rows)
            commands.run("install-original-trusted-client", [python, "-I", "-B", "-X", "utf8",
                "-m", "pip", "--isolated", "--disable-pip-version-check", "install",
                "--no-index", "--only-binary=:all:", "--no-deps", "--no-compile", "--require-hashes",
                "--find-links", root / "trusted-wheels", "-r",
                args.product / "carr-library/packaging/trusted-client.lock"], timeout=300)
            commands.run("managed-host-pip-check", [python, "-I", "-B", "-X", "utf8",
                "-m", "pip", "--isolated", "--disable-pip-version-check", "check"], timeout=60)
            commands.run("managed-host-origin", [python, "-I", "-B", "-X", "utf8",
                *worker_args(args, "observe-after", sha(raw))], timeout=120)
            report["installed"] = decode(receiver.read_bound(root / "evidence/installed-observe-after.json"))
            require(report["installed"]["status"] == "PASS"
                    and report["installed"]["installed_before"]["python_files"] == INSTALLED_FILES
                    and report["installed"]["installed_before"] == observed_before["installed_before"],
                    "The external host is not the exact current installed application.")
            sweep(rows)
        report["held_contexts_exited"] = True
        report["status"] = "PASS"
    except BaseException as error:
        primary = error
        report["error"] = {"class": type(error).__name__, "message": str(error)[:2000]}
    finally:
        finish_identity(receiver, control, publisher, args, plan, before, manifest_raw, report,
                        root / "evidence/host.json", primary)


def reconstructed_b(receiver, publisher, product, bundle, manifest_raw, root, plan):
    output = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True) / "carr-canonical-transferable" / "setup"
    require(not os.path.lexists(output.parent),
            "Reconstruction requires the original compiler path in this fresh job.")
    output.parent.mkdir()
    builder = receiver.load_checked("_managed_original_setup_builder",
        product / "carr-library/packaging/windows_installer/build_setup.py",
        PRODUCT_PINS["carr-library/packaging/windows_installer/build_setup.py"])
    target = receiver.load_checked("_managed_original_target_builder",
        product / "carr-library/packaging/windows_installer/create_update_target.py",
        PRODUCT_PINS["carr-library/packaging/windows_installer/create_update_target.py"])
    delivery = Path(plan["work"]) / "delivery"
    raw = receiver.read_bound(delivery / "setup-build.json", 128 * 1024)
    original = decode(raw)
    records = plan["retained_files"]
    rows = []
    with ExitStack() as stack:
        hold(stack, publisher, delivery / "setup-build.json", records["setup-build.json"], rows)
        executable = hold(stack, publisher, delivery / "ResonanceSetup.exe",
                          records["ResonanceSetup.exe"], rows)
        prepared = builder.prepare(bundle, output, manifest_sha256=sha(manifest_raw),
                                   installed_bundle=True)
        setup_matches(prepared, original)
        require(original["setup_bytes"] == records["ResonanceSetup.exe"]["bytes"]
                and original["setup_sha256"] == records["ResonanceSetup.exe"]["sha256"],
                "The compiled B receipt differs from the independently retained EXE.")
        prepared_raw = receiver.read_bound(output / "setup-build.json", 128 * 1024)
        require(decode(prepared_raw) == prepared, "The original preparer returned another record.")
        (root / "evidence/reconstructed-b-source-prepared.json").write_bytes(prepared_raw)
        (root / "evidence/original-b-setup-build.json").write_bytes(raw)
        (output / "compiled").mkdir()
        executable.seek(0)
        with (output / "compiled/ResonanceSetup.exe").open("xb") as written:
            digest, count = publisher._stream(executable, lambda: False,
                destination=written, limit=original["setup_bytes"])
            written.flush()
            os.fsync(written.fileno())
        require((count, digest) == (original["setup_bytes"], original["setup_sha256"]),
                "The copied original B setup changed.")
        # Keep the exact original compiler receipt; no new compilation is claimed.
        (output / "setup-build.json").write_bytes(raw)
        checked_raw, checked, _ = target._checked_source(output, SOURCE_COMMIT)
        require(checked_raw == raw and checked == original,
                "The unchanged original compiled-source admission refused reconstructed B.")
        sweep(rows)
    return {"path": str(output), "original_receipt": row(raw),
            "source_prepared": row(prepared_raw), "template_sha256": original["template_sha256"],
            "maintenance_sha256": original["maintenance_sha256"],
            "setup": records["ResonanceSetup.exe"], "compiler_executed": False,
            "original_checked_source": "PASS"}


def installed(args):
    receiver, control, publisher, plan, before, manifest_raw, root = admit(args)
    raw = receiver.read_bound(Path(__file__).resolve())
    require(sha(raw) == args.wrapper_sha256, "The installed callback differs from its held controller.")
    identity = receiver.load_checked("_managed_installed_identity",
        HERE / "res09_installed_hymt3_service.py", IDENTITY_BLOB)
    bundle = Path(plan["bundle"])
    report = {"schema": "resonance.canonical-managed-installed/1", "status": "FAIL",
        "phase": args.worker_phase, "source_commit": SOURCE_COMMIT, "source_tree": SOURCE_TREE}
    primary = None

    @identity.installed_entrypoint
    def operation(_arguments):
        rows = []
        with ExitStack() as stack:
            hold(stack, publisher, Path(__file__).resolve(), row(raw), rows)
            before_installed = identity.installed_identity(bundle, args.product,
                SOURCE_COMMIT, SOURCE_TREE, sha(manifest_raw))
            require(before_installed[1]["python_files"] == INSTALLED_FILES,
                    "The current installed application file count differs.")
            report["installed_before"] = before_installed[1]
            if args.worker_phase != "observe-before":
                import importlib.metadata
                import carr_library
                import tuf
                import securesystemslib
                purelib = bundle / ".venv/Lib/site-packages"
                require(Path(carr_library.__file__).resolve().is_relative_to(purelib)
                        and all(Path(module.__file__).resolve().is_relative_to(purelib)
                                for module in (tuf, securesystemslib)),
                        "A source or foreign trusted-client package shadowed the external host.")
                require(importlib.metadata.version("tuf") == "7.0.1"
                        and importlib.metadata.version("securesystemslib") == "1.6.0",
                        "The original trusted-client dependency versions changed.")
            operation_error = None
            try:
                if args.worker_phase == "prepare-b":
                    report["prepared_b"] = reconstructed_b(receiver, publisher, args.product,
                        bundle, manifest_raw, root, plan)
                elif args.worker_phase == "native":
                    prepared = decode(receiver.read_bound(root / "evidence/installed-prepare-b.json"))
                    require(prepared["status"] == "PASS"
                            and prepared["prepared_b"]["original_checked_source"] == "PASS",
                            "Exact original B reconstruction must pass before native execution.")
                    probe = receiver.load_checked("_managed_existing_native_probe",
                        args.product / "carr-library/scripts/windows_managed_update_smoke.py",
                        PRODUCT_PINS["carr-library/scripts/windows_managed_update_smoke.py"])
                    report["original_result"] = probe.probe(
                        root / "legacy-a/ResonanceSetup.exe", root / "legacy-a/setup-build.json",
                        Path(prepared["prepared_b"]["path"]), OLD_SOURCE, SOURCE_COMMIT,
                        root / "actual-native-work", root / "native")
                    old = decode(receiver.read_bound(root / "legacy-a/setup-build.json"))
                    current = decode(receiver.read_bound(Path(prepared["prepared_b"]["path"]) / "setup-build.json"))
                    require_result(report["original_result"], old, current, before_installed[1])
                else:
                    require(args.worker_phase in ("observe-before", "observe-after"), "Unknown fixed installed operation.")
            except BaseException as error:
                operation_error = error
            finally:
                try:
                    after_installed = identity.installed_identity(bundle, args.product,
                        SOURCE_COMMIT, SOURCE_TREE, sha(manifest_raw))
                    require(after_installed == before_installed, "The external installed host changed.")
                    report["installed_after"] = after_installed[1]
                    sweep(rows)
                except BaseException as error:
                    if operation_error is None:
                        operation_error = error
                    else:
                        operation_error.add_note("Installed identity after original failure: " + repr(error)[:1000])
            if operation_error is not None:
                raise operation_error
        return 0

    try:
        require(operation([]) == 0, "The original installed application lease did not complete.")
        report["held_contexts_exited"] = True
        report["status"] = "PASS"
    except BaseException as error:
        primary = error
        report["error"] = {"class": type(error).__name__, "message": str(error)[:2000]}
    finally:
        finish_identity(receiver, control, publisher, args, plan, before, manifest_raw, report,
            root / ("evidence/installed-" + args.worker_phase + ".json"), primary)


def phase(args):
    receiver, control, publisher, plan, before, manifest_raw, root = admit(args)
    require(decode(receiver.read_bound(root / "evidence/host.json")).get("status") == "PASS",
            "The separate exact installed current host must qualify first.")
    selected = "prepare-b" if args.phase == "prepare-b" else "native"
    report = {"schema": "resonance.canonical-managed-phase/1", "status": "FAIL",
        "phase": selected, "source_a": OLD_SOURCE, "source_b": SOURCE_COMMIT,
        "run_id": os.environ["GITHUB_RUN_ID"], "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"],
        "workflow_commit": os.environ["GITHUB_SHA"], "plan_sha256": args.plan_sha256,
        "production_publisher": "NOT_CONFIGURED", "authenticode": "NOT_CLAIMED", "nvda": "NOT_RUN"}
    primary, rows = None, []
    try:
        commands = control.Commands(args.product, root, root / "evidence", report)
        with ExitStack() as stack:
            raw = receiver.read_bound(Path(__file__).resolve())
            hold(stack, publisher, Path(__file__).resolve(), row(raw), rows)
            python = received_python(stack, receiver, publisher, Path(plan["bundle"]),
                                     manifest_raw, rows, installed=True)
            for name, expected in OLD_FILES.items():
                hold(stack, publisher, root / "legacy-a" / name, expected, rows)
            for name in ("ResonanceSetup.exe", "setup-build.json"):
                hold(stack, publisher, args.work / "delivery" / name, plan["retained_files"][name], rows)
            if selected == "native":
                prepared = decode(receiver.read_bound(root / "evidence/installed-prepare-b.json"))
                b = Path(prepared["prepared_b"]["path"])
                expected_path = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True) / "carr-canonical-transferable/setup"
                require(b == expected_path and prepared["status"] == "PASS", "The exact prepared B path changed.")
                record_raw = receiver.read_bound(b / "setup-build.json", 128 * 1024)
                require(row(record_raw) == prepared["prepared_b"]["original_receipt"]
                        == plan["retained_files"]["setup-build.json"], "The prepared B raw receipt changed.")
                record = decode(record_raw)
                hold(stack, publisher, b / "setup-build.json", row(record_raw), rows)
                hold(stack, publisher, b / "compiled/ResonanceSetup.exe",
                     plan["retained_files"]["ResonanceSetup.exe"], rows)
                for path, digest in [(b / "ResonanceSetup.iss", record["template_sha256"]),
                        *((b / "helpers" / name, value) for name, value in record["maintenance_sha256"].items())]:
                    hold(stack, publisher, path, {"bytes": path.stat().st_size, "sha256": digest}, rows)
            commands.run("managed-" + selected, [python, "-I", "-B", "-X", "utf8",
                *worker_args(args, selected, sha(raw))], timeout=300 if selected == "prepare-b" else 1860)
            installed_path = root / ("evidence/installed-" + selected + ".json")
            installed_raw = receiver.read_bound(installed_path)
            original = decode(installed_raw)
            hold(stack, publisher, installed_path, row(installed_raw), rows)
            require(original["status"] == "PASS" and original["held_contexts_exited"] is True
                    and original["installed_before"] == original["installed_after"]
                    and original["installed_before"]["python_files"] == INSTALLED_FILES,
                    "The original installed phase did not settle with an unchanged host.")
            report["installed"] = original
            report["installed_receipt"] = row(installed_raw)
            if selected == "native":
                report["native_records"] = {}
                for name, path in (("managed-update.json", root / "native/managed-update.json"),
                        ("target-build.json", root / "actual-native-work/prepared-target/target-build.json")):
                    captured = receiver.read_bound(path)
                    hold(stack, publisher, path, row(captured), rows)
                    report["native_records"][name] = row(captured)
                    actual = decode(captured)
                    if name == "managed-update.json":
                        require(actual == original["original_result"],
                                "The retained original managed result differs from its actual return.")
                    else:
                        require(actual["source_commit"] == SOURCE_COMMIT
                                and actual["sha256"] == original["original_result"]["target_sha256"]
                                and actual["setup_sha256"] == original["original_result"]["setup_b_sha256"],
                                "The actual original update target receipt differs from the native result.")
            sweep(rows)
        report["held_contexts_exited"] = True
        report["status"] = "PASS"
    except BaseException as error:
        primary = error
        report["error"] = {"class": type(error).__name__, "message": str(error)[:2000]}
    finally:
        finish_identity(receiver, control, publisher, args, plan, before, manifest_raw, report,
                        root / ("evidence/" + selected + "-phase.json"), primary)

def retain(args):
    """Copy only fixed text diagnostics; never traverse synthetic TUF/vault/data."""
    receiver = load_receiver()
    control = receiver.support()
    publisher = receiver.load_checked("_managed_text_publisher",
        args.product / "carr-library/packaging/create_delivery.py",
        PRODUCT_PINS["carr-library/packaging/create_delivery.py"])
    run, attempt = os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"]
    require(re.fullmatch("[0-9]+", run) and re.fullmatch("[0-9]+", attempt), "Invalid owned attempt.")
    root = Path(os.environ["SystemDrive"] + os.sep).resolve(strict=True) / (
        "resonance-canonical-managed-update-" + run + "-" + attempt)
    output = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True) / "canonical-managed-text-evidence"
    require(not os.path.lexists(output), "Never overwrite an earlier managed evidence directory.")
    output.mkdir()
    originals = {
        "receiver/received-core.json": args.work / "evidence/received-core.json",
        "receiver/native-core-plan.json": args.work / "native-core-plan.json",
        "receiver/binding.json": args.work / "evidence/binding.json",
    }
    for name in ("legacy-a-api.json", "legacy-a-inverse.json", "legacy-inputs.json", "host.json",
            "installed-observe-before.json", "installed-observe-after.json", "installed-prepare-b.json",
            "installed-native.json", "reconstructed-b-source-prepared.json", "original-b-setup-build.json",
            "prepare-b-phase.json", "native-phase.json", "commands.json"):
        originals["evidence/" + name] = root / "evidence" / name
    for label in ("download-original-trusted-wheels", "install-separate-managed-host",
            "managed-host-before-pip", "install-original-trusted-client", "managed-host-pip-check",
            "managed-host-origin", "managed-prepare-b", "managed-native"):
        for suffix in (".stdout.txt", ".stderr.txt"):
            originals["evidence/" + label + suffix] = root / "evidence" / (label + suffix)
    for name in OLD_FILES:
        if name != "ResonanceSetup.exe":
            originals["legacy-a/" + name] = root / "legacy-a" / name
    for name in ("managed-update.json", "retained-native-recovery.json", "install-A.log",
            "install-A-process.log", "inspect-shortcuts.ps1", "shortcuts.json", "shortcuts-process.log",
            "restored-A-native-check.log", "installed-B-native-check.log",
            "B-shortcuts/inspect-shortcuts.ps1", "B-shortcuts/shortcuts.json",
            "B-shortcuts/shortcuts-process.log", "repair-B.log", "repair-B-process.log",
            "uninstall-B.log", "uninstall-B-process.log"):
        originals["native/" + name] = root / "native" / name
    originals["native/target-build.json"] = root / "actual-native-work/prepared-target/target-build.json"
    require(len(originals) < 96, "The fixed text selection unexpectedly expanded.")
    record = {"schema": "resonance.canonical-managed-text-retention/1",
        "scope": "EXACT_ORIGINAL_TEXT_DIAGNOSTICS_ONLY", "qualification": "NOT_INFERRED",
        "source_a": OLD_SOURCE, "source_b": SOURCE_COMMIT, "run_id": run, "run_attempt": attempt,
        "private_tuf_keys_or_vault_bytes": False, "files": {}, "missing": []}
    rows, total, inline = [], 0, 0
    with ExitStack() as stack:
        for name, path in originals.items():
            if not os.path.lexists(path):
                record["missing"].append(name)
                continue
            publisher._directories(path.parent)
            require(path.lstat().st_nlink == 1 and path.stat().st_size <= MAX_TEXT,
                    "An original text diagnostic is linked or exceeds its allowance.")
            stream = stack.enter_context(publisher._file(path))
            size = os.fstat(stream.fileno()).st_size
            digest = digest_held(stream, size)
            total += size
            require(total <= MAX_RETAINED, "The original text evidence exceeds its total allowance.")
            raw = stream.read(size + 1)
            require(len(raw) == size and sha(raw) == digest, "Original diagnostic read changed.")
            rows.append((stream, {"bytes": size, "sha256": digest}))
            target = output / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as written:
                written.write(raw)
                written.flush()
                os.fsync(written.fileno())
            record["files"][name] = {"bytes": size, "sha256": digest}
            if name in ("evidence/native-phase.json", "native/managed-update.json",
                        "evidence/installed-native.json", "evidence/prepare-b-phase.json",
                        "evidence/legacy-inputs.json", "evidence/host.json") and inline + size <= 2 * 1024**2:
                import base64
                message = {"managed_original": name, "bytes": size, "sha256": digest}
                try:
                    message["raw_text"] = raw.decode("utf-8")
                except UnicodeDecodeError:
                    message["raw_base64"] = base64.b64encode(raw).decode("ascii")
                print(json.dumps(message, ensure_ascii=True), flush=True)
                inline += size
        sweep(rows)
        require({str(path.relative_to(output)).replace(os.sep, "/")
                 for path in output.rglob("*") if path.is_file()} == set(record["files"]),
                "The fixed retained output inventory changed.")
        for name, expected in record["files"].items():
            with publisher._file(output / name) as stream:
                require(digest_held(stream, expected["bytes"]) == expected["sha256"],
                        "A retained original changed before final inventory publication.")
        sweep(rows)
    phase_path = output / "evidence/native-phase.json"
    if phase_path.is_file():
        try:
            actual = decode(receiver.read_bound(phase_path))
        except (ValueError, UnicodeDecodeError):
            actual = {}
        if actual.get("status") == "PASS":
            require(actual.get("source_a") == OLD_SOURCE and actual.get("source_b") == SOURCE_COMMIT
                    and actual.get("run_id") == run and actual.get("run_attempt") == attempt
                    and actual.get("workflow_commit") == os.environ["GITHUB_SHA"],
                    "The native phase receipt belongs to another immutable attempt.")
            require(record["files"].get("evidence/installed-native.json") == actual["installed_receipt"]
                    and record["files"].get("native/managed-update.json")
                        == actual["native_records"]["managed-update.json"]
                    and record["files"].get("native/target-build.json")
                        == actual["native_records"]["target-build.json"],
                    "An actual managed receipt was lost or changed before retention.")
    record["status"] = "RETAINED_EXACT_TEXT"
    receiver.write(output / "retention.json", record)
    print(json.dumps({"retained_text": str(output), "files": len(record["files"]),
                      "bytes": total, "qualification": "NOT_INFERRED"}, sort_keys=True))
    return 0


def contracts(args):
    """Small actual-file contracts for this adapter, without native/application imports."""
    receiver = load_receiver()
    publisher = receiver.load_checked("_managed_contract_publisher",
        args.product / "carr-library/packaging/create_delivery.py",
        PRODUCT_PINS["carr-library/packaging/create_delivery.py"])

    class Contracts(unittest.TestCase):
        def fixture(self, root, *, alias=False, extra=False):
            contents = {"setup.exe": b"original tiny inert non-executable fixture",
                        "build.json": b'{"status":"fixture"}\n'}
            expected = {name: row(raw) for name, raw in contents.items()}
            archive_path = root / "fixture.zip"
            with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_STORED) as archive:
                for name, raw in contents.items():
                    archive.writestr(name, raw)
                if extra:
                    archive.writestr("unexpected.txt", b"unlisted")
            raw = archive_path.read_bytes()
            if alias:
                # Mutate both serialized names; ZipInfo itself would normalize a NUL.
                raw = raw.replace(b"build.json", b"build.j\x00on")
                archive_path.write_bytes(raw)
            return archive_path, expected, row(raw)

        def test_fixed_actions_inverse_reads_every_actual_member(self):
            with tempfile.TemporaryDirectory() as temp:
                path, expected, outer = self.fixture(Path(temp))
                actual = legacy_inverse(publisher, path, expected=expected, outer=outer)
                self.assertEqual(actual["files"], expected)
                self.assertEqual(actual["entries"], 2)

        def test_whole_archive_mutation_refuses_before_member_admission(self):
            with tempfile.TemporaryDirectory() as temp:
                path, expected, outer = self.fixture(Path(temp))
                raw = path.read_bytes()
                path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
                with self.assertRaisesRegex(ValueError, "whole archive"):
                    legacy_inverse(publisher, path, expected=expected, outer=outer)

        def test_same_size_member_substitution_refuses_exact_original_hash(self):
            with tempfile.TemporaryDirectory() as temp:
                path, expected, outer = self.fixture(Path(temp))
                expected["build.json"]["sha256"] = sha(b"another same authority")
                with self.assertRaisesRegex(ValueError, "original legacy member"):
                    legacy_inverse(publisher, path, expected=expected, outer=outer)

        def test_raw_wire_name_alias_is_refused(self):
            with tempfile.TemporaryDirectory() as temp:
                path, expected, outer = self.fixture(Path(temp), alias=True)
                with self.assertRaises(ValueError):
                    legacy_inverse(publisher, path, expected=expected, outer=outer)

        def test_unlisted_member_is_refused(self):
            with tempfile.TemporaryDirectory() as temp:
                path, expected, outer = self.fixture(Path(temp), extra=True)
                with self.assertRaisesRegex(ValueError, "inventory"):
                    legacy_inverse(publisher, path, expected=expected, outer=outer)

        def records(self):
            prepared = {"schema": 1, "status": "SOURCE_PREPARED",
                "source_commit": SOURCE_COMMIT, "bundle_manifest_sha256": "a" * 64,
                "application_version": "0.2.0.dev3", "managed_upgrade_protocol": "carr-managed-upgrade/1",
                "template_sha256": "b" * 64, "maintenance_sha256": {"maintenance.py": "c" * 64},
                "release_status": "unsigned-private-candidate", "authenticode_verified": False,
                "windows_installation_verified": False, "nvda_verified": False}
            original = {**prepared, "status": "BUILT_NOT_INSTALLED",
                        "setup_sha256": "d" * 64, "setup_bytes": 100, "toolchain": {"actual": True}}
            return prepared, original

        def test_actual_raw_receipts_preserve_compiled_original_bytes(self):
            with tempfile.TemporaryDirectory() as temp:
                prepared, original = self.records()
                path = Path(temp) / "original-build.json"
                raw = (json.dumps(original, indent=2) + "\r\n").encode("utf-8")
                path.write_bytes(raw)
                observed = receiver.read_bound(path)
                setup_matches(prepared, decode(observed))
                self.assertEqual(observed, raw)
                self.assertEqual(path.read_bytes(), raw)
                self.assertNotEqual(row(raw), row(json.dumps(original).encode()))

        def test_changed_template_or_helper_never_admits_a_compiled_receipt(self):
            prepared, original = self.records()
            for key, value in (("template_sha256", "e" * 64),
                               ("maintenance_sha256", {"maintenance.py": "e" * 64})):
                changed = {**prepared, key: value}
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, "regenerated"):
                    setup_matches(changed, original)

        def test_legacy_overall_failure_cannot_be_relabelled_success(self):
            run = {"id": OLD_RUN, "head_sha": OLD_SOURCE, "run_attempt": 1, "event": "push",
                "status": "completed", "conclusion": "success",
                "path": ".github/workflows/carr-windows.yml",
                "head_branch": "resonance/res02-complete-integrated-20261203-0f16",
                "repository": {"full_name": "Oleksii-debug/AudioTacticalFPS"}}
            with self.assertRaisesRegex(ValueError, "overall FAIL"):
                validate_legacy_metadata(run, {}, {})

        def test_primed_earlier_held_file_cannot_change_before_final_sweep(self):
            with tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / "earlier.txt"
                path.write_bytes(b"original")
                with path.open("rb") as stream:
                    stream.read(1)
                    path.write_bytes(b"replaced")
                    with self.assertRaisesRegex(ValueError, "earlier held"):
                        sweep([(stream, row(b"original"))])

        def test_missing_actual_backup_criterion_is_not_accepted(self):
            result = {name: "PASS" for name in PASS_FIELDS}
            result["actual_backup_restore"] = "NOT_RUN"
            with self.assertRaisesRegex(ValueError, "criterion"):
                require_result(result, {}, {}, {})

    suite = unittest.defaultTestLoader.loadTestsFromTestCase(Contracts)
    require(suite.countTestCases() == SOURCE_CASES, "The adapter contract count changed.")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    record = {"schema": "resonance.canonical-managed-wrapper-source/1",
        "cases": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
        "skipped": len(result.skipped), "expectedFailures": len(result.expectedFailures),
        "unexpectedSuccesses": len(result.unexpectedSuccesses),
        "source_commit": SOURCE_COMMIT, "source_tree": SOURCE_TREE,
        "native": "NOT_RUN", "models": "NONE", "compiled": False}
    print(json.dumps(record, sort_keys=True), flush=True)
    require(result.wasSuccessful() and result.testsRun == SOURCE_CASES
            and not result.skipped and not result.expectedFailures and not result.unexpectedSuccesses,
            "Every original adapter contract must pass without skips.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("old-a", "host", "prepare-b", "native", "installed", "retain", "contracts"))
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--work", type=Path)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--worker-phase", choices=("observe-before", "observe-after", "prepare-b", "native"))
    parser.add_argument("--wrapper-sha256")
    args = parser.parse_args(argv)
    args.product = args.product.resolve(strict=True)
    if args.phase == "contracts":
        return contracts(args)
    require(args.work is not None, "The exact original receiver work directory is required.")
    args.work = args.work.absolute()
    if args.phase == "retain":
        return retain(args)
    require(type(args.plan_sha256) is str and re.fullmatch("[0-9a-f]{64}", args.plan_sha256),
            "Supply the independently captured receiver plan hash.")
    if args.phase == "installed":
        require(args.worker_phase is not None and type(args.wrapper_sha256) is str
                and re.fullmatch("[0-9a-f]{64}", args.wrapper_sha256),
                "Installed callbacks require the exact held wrapper and fixed operation.")
        return installed(args)
    require(args.worker_phase is None and args.wrapper_sha256 is None, "Unexpected installed-only arguments.")
    if args.phase == "old-a":
        return old_a(args)
    if args.phase == "host":
        return host(args)
    return phase(args)


if __name__ == "__main__":
    raise SystemExit(main())
