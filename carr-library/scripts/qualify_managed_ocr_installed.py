"""Run the complete managed-OCR regression against one retained installed CORE.

Diagnostic only: a successful native producer job authorizes this exact input,
not promotion of its failed overall CARR run or of a final product manifest.
No model, OCR engine, application wheel, or installer is rebuilt here.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import traceback
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[1]
REPO = "Oleksii-debug/AudioTacticalFPS"
API = "/repos/" + REPO
SOURCE = "816536c0bd69af53e38300d38fb120150e289d31"
RUN = 47223651651
JOB = 144672207335
ARTIFACT = 15785453879
ARCHIVE = {"bytes": 664927219, "sha256": "1688ba8a7b0437dbf281fd606b9bca65a6fe7d96b4686efb54f94bf627ae7f91"}
SETUP = {"bytes": 664882518, "sha256": "3a7c4af9ecf173e4236e461af1661cc3536727d0989de08743314d89acb40a66"}
MANIFEST = "108767405968bccae698417d905fa29d3805bec1bf927c92dd2514782e0e7cf2"
TEST = "tests/e2e/test_managed_ocr_import.py"
PINS = {
    TEST: "4cb26a9d859dffe379ca73f05027daa5a2dd2e5c",
    "scripts/ci_check.py": "c97435cdd5f2bd61cc8426016a8323c4efc69a89",
    "scripts/acquire_qualified_musicgen_runtime.py": "ee7fbc4f5f44f8268d512828df5ce11ef2d53f2d",
    "scripts/windows_standard_installer_smoke.py": "d11f493e3257f281eb97eb8f4e380426fe7d4205",
    "pyproject.toml": "af9a5c2571cb9577740fdaacc2d67e560893ecf0",
    "packaging/windows-semantic-cp311.lock": "1179b719c5e61dd8098ffe353d3160ddc5599b8e",
}
TREES = {"src": "09293022ae86c5a045855228f064884604fd7ebf",
         "bootstrap": "f0122ae5349f55ccf39137ca85961e230bfc2212"}
NAMES = frozenset((
    "ResonanceSetup.exe", "START_HERE_UK.txt", "setup-build.json",
    "standard-installer-qualification.json", "standard-ukrainian-voice-qualification.json",
    "standard-nvda-qualification.json", "standard-musicgen-qualification.json",
    "core-installation-qualification.json", "standard-delivery-verification.json",
))
EXPECTED = {
    "test_real_managed_batch_quarantines_reopens_reviews_and_resumes_without_source_changes",
    "test_tampered_managed_model_blocks_reviewed_resume_without_publication",
    "test_real_managed_ocr_survives_v5_backup_review_publication_and_second_restore",
} | {"test_real_managed_orientation_is_separate_from_source_evidence[" + str(a) + "]"
     for a in (0, 90, 180, 270)}


def require(value, message):
    if not value:
        raise RuntimeError(message)


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def write(path, value):
    with Path(path).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")


def check_source():
    checked = {}
    for relative, expected in PINS.items():
        path = ROOT / relative
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "The selected diagnostic source must be an ordinary unlinked file.")
        actual = git_blob(path.read_bytes())
        require(actual == expected, "Source blob differs: " + relative)
        checked[relative] = actual
    for relative, expected in TREES.items():
        actual = subprocess.check_output(
            ["git", "rev-parse", "HEAD:carr-library/" + relative],
            cwd=ROOT, text=True, timeout=15).strip()
        require(actual == expected, "The diagnostic changed production source: " + relative)
    tracked = subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, timeout=15)
    require(not tracked.strip(), "Tracked checkout content changed.")
    return checked


def load(relative, name):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def identity(path, expected):
    require(path.stat().st_size == expected["bytes"] and digest(path) == expected["sha256"],
            "Retained input bytes differ: " + path.name)


def check_inputs(work):
    archive = work / "original-artifact.zip"
    identity(archive, ARCHIVE)
    payload = work / "payload"
    require(set(p.name for p in payload.iterdir()) == NAMES, "The exact nine-file input is incomplete.")
    identity(payload / "ResonanceSetup.exe", SETUP)
    build = json.loads((payload / "setup-build.json").read_bytes())
    delivery = json.loads((payload / "standard-delivery-verification.json").read_bytes())
    require(build["status"] == "BUILT_NOT_INSTALLED" and build["source_commit"] == SOURCE
            and build["setup_sha256"] == SETUP["sha256"]
            and build["bundle_manifest_sha256"] == MANIFEST,
            "The compiled installer receipt does not match the selected original.")
    require(delivery["status"] == "PASS" and delivery["source_commit"] == SOURCE
            and delivery["setup_sha256"] == SETUP["sha256"]
            and delivery["setup_bytes"] == SETUP["bytes"]
            and delivery["bundle_manifest_sha256"] == MANIFEST,
            "The native producer receipt does not match the selected original.")


def acquire(work, evidence):
    require(not work.exists(), "The diagnostic work directory must be new.")
    work.mkdir(parents=False)
    client_module = load("scripts/acquire_qualified_musicgen_runtime.py", "_ocr_transport")
    client = client_module.GitHub(os.environ["GITHUB_TOKEN"])
    run = client.get(API + "/actions/runs/" + str(RUN) + "/attempts/1")
    jobs = client.get(API + "/actions/runs/" + str(RUN) + "/attempts/1/jobs?per_page=100")
    artifact = client.get(API + "/actions/artifacts/" + str(ARTIFACT))
    require(run.get("id") == RUN and run.get("run_attempt") == 1
            and run.get("head_sha") == SOURCE and run.get("event") == "push"
            and run.get("path") == ".github/workflows/carr-windows.yml",
            "The original producing run identity differs.")
    selected = [j for j in jobs.get("jobs", []) if j.get("id") == JOB]
    require(len(selected) == 1 and selected[0].get("run_id") == RUN
            and selected[0].get("head_sha") == SOURCE
            and selected[0].get("conclusion") == "success"
            and len(selected[0].get("steps", [])) == 20
            and all(s.get("conclusion") == "success" for s in selected[0]["steps"]),
            "The exact native producer job did not succeed.")
    require(artifact.get("id") == ARTIFACT and artifact.get("expired") is False
            and artifact.get("size_in_bytes") == ARCHIVE["bytes"]
            and artifact.get("digest") == "sha256:" + ARCHIVE["sha256"]
            and artifact.get("name") == "Resonance-Windows-complete-" + SOURCE
            and artifact.get("workflow_run", {}).get("id") == RUN
            and artifact["workflow_run"].get("head_sha") == SOURCE,
            "The original artifact metadata differs.")
    write(evidence / "producer-api.json", {"run": run, "native_job": selected[0], "artifact": artifact})
    client.download(API + "/actions/artifacts/" + str(ARTIFACT) + "/zip",
                    work / "original-artifact.zip", ARCHIVE)
    os.environ.pop("GITHUB_TOKEN", None)
    payload = work / "payload"
    payload.mkdir()
    inventory = {}
    with zipfile.ZipFile(work / "original-artifact.zip") as packed:
        rows = packed.infolist()
        require(len(rows) == 9 and {x.filename for x in rows} == NAMES,
                "The original nine-file artifact has unexpected members.")
        for row in rows:
            maximum = SETUP["bytes"] if row.filename == "ResonanceSetup.exe" else 1024 * 1024
            mode = row.external_attr >> 16
            require(not row.is_dir() and not row.flag_bits & 1
                    and stat.S_IFMT(mode) in (0, stat.S_IFREG)
                    and row.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    and 0 < row.file_size <= maximum,
                    "Unsafe or oversized original artifact member.")
            count, checksum = 0, hashlib.sha256()
            with packed.open(row) as source, (payload / row.filename).open("xb") as target:
                while chunk := source.read(1024 * 1024):
                    count += len(chunk)
                    require(count <= row.file_size, "An artifact member exceeded its declared bytes.")
                    checksum.update(chunk)
                    target.write(chunk)
            require(count == row.file_size, "An original member was truncated.")
            inventory[row.filename] = {"bytes": count, "sha256": checksum.hexdigest(), "crc": "PASS"}
    check_inputs(work)
    write(evidence / "acquisition.json", {
        "status": "PASS", "artifact": ARTIFACT, "outer": ARCHIVE, "files": inventory,
        "producer_native_job": "PASS", "producer_overall_carr_conclusion": run.get("conclusion"),
        "final_qualification": "NOT_INFERRED", "remote_operations": "GET_ONLY",
    })


VERIFY_BUNDLE = r"""
import hashlib, importlib.util, json, pathlib, sys
root = pathlib.Path(sys.argv[1]).resolve(strict=True)
expected = sys.argv[2]
raw = (root/'bundle-manifest.json').read_bytes()
assert hashlib.sha256(raw).hexdigest() == expected
spec = importlib.util.spec_from_file_location('_ocr_seal', root/'install_windows.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
module.verify(root, manifest_bytes=raw)
manifest = json.loads(raw)
assert manifest['bundled_ocr'] and manifest['bundled_model']
print(json.dumps(dict(status='PASS', bundle_manifest_sha256=expected, sealed_payload='UNCHANGED')))
"""
LOCK_CHECK = r"""
import importlib.metadata as m, json, pathlib, re, sys
pins = dict(re.findall(r'^([A-Za-z0-9_.-]+)==([^\s]+)', pathlib.Path(sys.argv[1]).read_text(), re.M))
actual = {name:m.version(name) for name in pins}
assert len(pins) == 55 and actual == pins
from carr_library.storage.revisions import CURRENT_SCHEMA_VERSION
assert CURRENT_SCHEMA_VERSION == 6
print(json.dumps(dict(status='PASS', pinned_runtime_components=55, storage_schema=CURRENT_SCHEMA_VERSION)))
"""


def qualify(work, evidence):
    require(os.name == "nt" and sys.maxsize > 2**32, "Actual Windows x64 is required.")
    require("GITHUB_TOKEN" not in os.environ, "A download credential must not enter native execution.")
    check_inputs(work)
    # Controller-only import of the exact source process owner; the test process
    # below uses -I and verifies both installed package roots before collection.
    sys.path.insert(0, str(ROOT / "src"))
    standard = load("scripts/windows_standard_installer_smoke.py", "_ocr_standard_owner")
    ci = load("scripts/ci_check.py", "_ocr_required_suite")
    require(standard.registry() is None, "Preserve any pre-existing Resonance installation.")
    shortcuts = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Resonance"
    require(not os.path.lexists(shortcuts), "Preserve any pre-existing Resonance shortcuts.")
    installation = work / "Resonance installed Ω"
    common = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-"]
    standard.owned_process([work / "payload/ResonanceSetup.exe", *common,
        "/DIR=" + str(installation), "/LOG=" + str(evidence / "inno-install.log")],
        cwd=work, log=evidence / "inno-process.log", timeout=1200)
    app = installation / "app"
    python = app / ".venv/Scripts/python.exe"
    require(python.is_file() and (app / ".venv/.installation-complete").is_file(),
            "The real offline bootstrap did not finish.")
    registered = standard.registry()
    require(registered is not None and Path(registered["InstallLocation"]).resolve() == installation.resolve(),
            "The native installer registered another target.")
    standard.owned_process([python, "-I", "-B", "-X", "utf8", "-c", VERIFY_BUNDLE, app, MANIFEST],
        cwd=work, log=evidence / "sealed-before.log", timeout=300)
    standard.owned_process([python, "-I", "-B", "-X", "utf8", "-m", "pip", "install", "--no-index",
        "--find-links", work.parent / "test-wheels", "pytest==9.0.2", "reportlab==4.4.9"],
        cwd=work, log=evidence / "test-tools.log", timeout=180)
    standard.owned_process([python, "-I", "-B", "-X", "utf8", "-m", "pip", "check"],
        cwd=work, log=evidence / "dependencies.log", timeout=60)
    standard.owned_process([python, "-I", "-B", "-X", "utf8", "-c", LOCK_CHECK,
        ROOT / "packaging/windows-semantic-cp311.lock"],
        cwd=work, log=evidence / "runtime-pins.log", timeout=60)
    environment = dict(os.environ)
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "CARR_CI_ALLOW_LOOPBACK"):
        environment.pop(key, None)
    environment.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", CARR_OCR_DIR=str(app / "ocr"),
        TESSDATA_PREFIX=str(app / "ocr/tessdata"),
        PATH=str(app / "ocr") + os.pathsep + environment.get("PATH", ""),
        ORT_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_TELEMETRY="1",
        HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", DO_NOT_TRACK="1")
    junit = evidence / "managed-ocr.xml"
    command = [str(python), "-I", "-B", "-X", "utf8", "-c",
        "REQUIRE_ALL_COLLECTED = True\n" + ci.PYTEST_CHILD, "offline", "installed", str(ROOT),
        "-o", "pythonpath=.", "--import-mode=importlib", "-o", "addopts=",
        "-o", "tmp_path_retention_policy=failed", "-o", "xfail_strict=true",
        "-o", "faulthandler_timeout=0", "-vv", "--durations=5", "--junitxml", str(junit),
        "--basetemp", str(work / "pytest"), "--", str(ROOT / TEST)]
    code = ci._run_test_process(command, env=environment, cwd=ROOT, timeout=ci.SUITE_TIMEOUT_SECONDS)
    cases = list(ET.parse(junit).iter("testcase"))
    failures = sum(any(c.find(t) is not None for t in ("failure", "error")) for c in cases)
    skips = sum(c.find("skipped") is not None for c in cases)
    write(evidence / "module-result.json", {
        "pytest_exit": code, "cases": len(cases), "failed": failures, "skipped": skips,
        "names": [c.get("name") for c in cases], "junit_sha256": digest(junit),
    })
    require(code == 0 and len(cases) == 7 and failures == skips == 0
            and {c.get("name") for c in cases} == EXPECTED,
            "The complete seven-case installed OCR module did not pass.")
    standard.owned_process([python, "-I", "-B", "-X", "utf8", "-c", VERIFY_BUNDLE, app, MANIFEST],
        cwd=work, log=evidence / "sealed-after.log", timeout=300)
    return {"status": "PASS_DIAGNOSTIC_INSTALLED_MODULE", "cases": 7, "failed": 0, "skipped": 0,
            "installed_python": str(python), "installed_package_byte_identity": "CHECKED_BY_UNCHANGED_CI_CHILD",
            "actual_ocr_and_managed_models": "PASS", "both_backup_container_version_5_assertions": "PASS",
            "canonical_storage_schema": 6, "second_independent_restore": "PASS",
            "sealed_payload": "UNCHANGED", "suite_timeout_seconds": ci.SUITE_TIMEOUT_SECONDS,
            "final_carr_qualification": "NOT_SUBSTITUTED", "final_manifest_promotion": "NOT_PERFORMED",
            "test_tools": "Added only to this disposable diagnostic installation after bootstrap",
            "uninstall_lifecycle": "NOT_QUALIFIED_HERE"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("acquire", "qualify"))
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    evidence = args.evidence.resolve()
    evidence.mkdir(parents=True, exist_ok=True)
    report = {"schema": "res02-managed-ocr-installed-diagnostic/1", "status": "FAIL",
              "phase": args.phase, "application_source": SOURCE, "candidate_core_manifest": MANIFEST,
              "test_blob": PINS[TEST], "source_before": check_source()}
    try:
        if args.phase == "acquire":
            acquire(args.work.resolve(), evidence)
            report["status"] = "PASS_ACQUISITION_ONLY"
        else:
            report.update(qualify(args.work.resolve(), evidence))
        report["source_after"] = check_source()
        require(report["source_before"] == report["source_after"], "Diagnostic source changed.")
    except Exception as error:
        report["error"] = {"type": type(error).__name__, "message": str(error)}
        traceback.print_exc()
        return 1
    finally:
        write(evidence / (args.phase + "-result.json"), report)
        print(json.dumps(report, ensure_ascii=False, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
