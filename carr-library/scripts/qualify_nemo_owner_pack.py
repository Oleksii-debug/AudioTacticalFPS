"""Installed CORE speaker detection using the exact moved NeMo companion.

The three original product observation functions are loaded byte-for-byte from
the committed application as isolated function definitions. Their source-path
bootstrap is never executed. The timed text is synthetic; no ASR, Ukrainian
quality, general speaker accuracy, or public model redistribution is claimed.
"""
from __future__ import annotations

import argparse
import ast
from copy import deepcopy
import hashlib
import importlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import runpy
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
from uuid import uuid4
import wave

APP = "52d8e377992ac68c86cf598cdc3f69d15e66c726"
TREE = "c9abece6d9dd8a49a3280aff2ab9ad623427b492"
HERE = "carr-library/scripts/qualify_nemo_owner_pack.py"
SHARED = "carr-library/scripts/qualify_musicgen_owner_kit.py"
SHARED_BLOB = "63b9ead3e1032272b469a0ec94e6cfefd0963c0f"
BUILDER = "carr-library/packaging/build_nemo_owner_pack.py"
BUILDER_BLOB = "ef0dc76ad7b1022ccb0537129bd923fa33df0f2c"
PRODUCT = "carr-library/scripts/qualification/res07/product_diarization_probe.py"
NATIVE = "carr-library/scripts/qualification/res07/native_diarization_probe.py"
SCORER = "carr-library/scripts/qualification/res07/score_observation.py"
OBSERVATION = "carr-library/scripts/qualification/res07/observation_file.py"
PINS = {
    PRODUCT: "f5e57c69cdbbb23ebafd1ae90382f59d8ea343e4",
    NATIVE: "fea0a8354f881c96510dd3f14ef1973eaee27b9e",
    SCORER: "6def34797c7170dc2b1eb417d7d0a3324483d35a",
    OBSERVATION: "e21c51115d527e9269957d1342eeeb7dda859b24",
}
CARD_SHA = "5fe88ca4020d2ee134f806a0a02c52c19855b73047bc2e6f25b9171e1abeebfd"
MEDIA_SHA = "4527ce02cf8b2e6e219882fafabe42b2f38f631eb039f2d05012e00c3646440e"
OWNER_SECONDS = 900
LOG_BYTES = 16 * 1024**2
MAX_EVIDENCE = 64 * 1024**2
EXPORT_NAMES = {"transcript.txt", "transcript.srt", "transcript.vtt", "transcript.json",
                "subtitle-project.json", "edited-export.json"}


def require(value, message):
    if not value:
        raise ValueError(message)


def local(value, *, exists=True):
    path = Path(value).absolute()
    require(path.drive and not str(path).startswith(("\\\\", "//")) and ".." not in path.parts,
            "Use ordinary absolute Windows paths.")
    for part in (path, *path.parents):
        if os.path.lexists(part):
            info = part.lstat()
            require(not stat.S_ISLNK(info.st_mode)
                    and not getattr(info, "st_file_attributes", 0) & 0x400,
                    "Linked or reparse paths are not admitted.")
    require(not exists or path.exists(), "An admitted path is missing.")
    return path


def digest(path):
    local(path)
    info = Path(path).lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "Require an ordinary independent file.")
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_json(path):
    local(path)
    require(Path(path).stat().st_size <= 8 * 1024**2, "JSON evidence exceeds its bound.")
    raw = Path(path).read_bytes()
    def unique(pairs):
        value = {}
        for key, item in pairs:
            require(key not in value, "Duplicate JSON field.")
            value[key] = item
        return value
    value = json.loads(raw, object_pairs_hook=unique,
                       parse_constant=lambda value: (_ for _ in ()).throw(ValueError("Nonfinite JSON.")))
    return value, hashlib.sha256(raw).hexdigest()


def save(path, value):
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, allow_nan=False, indent=2) + "\n").encode()
    require(len(raw) <= 8 * 1024**2, "Evidence exceeds its bound.")
    with Path(path).open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def committed(root, commit, relative, expected=None):
    path = local(root / relative)
    raw = path.read_bytes()
    require(0 < len(raw) <= 2 * 1024**2, "Source file exceeds its bound.")
    program = shutil.which("git")
    require(program and Path(program).is_absolute(), "Require absolute Git.")
    original = subprocess.check_output([program, "--no-replace-objects", "-C", str(root),
                                       "show", commit + ":" + relative], timeout=20)
    blob = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
    require(raw == original and (expected is None or blob == expected), "Committed helper identity differs.")
    return raw, {"blob": blob, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def shared_admission(args):
    require(Path(__file__).resolve(strict=True) == (args.qualification_root / HERE).resolve(strict=True),
            "Use the committed installed consumer.")
    records = {}
    for relative, expected in ((HERE, None), (SHARED, SHARED_BLOB), (BUILDER, BUILDER_BLOB)):
        _, records[relative] = committed(args.qualification_root, args.qualification_commit, relative, expected)
    source = {}
    for relative, expected in PINS.items():
        raw, records[relative] = committed(args.source_root.parent, APP, relative, expected)
        source[relative] = raw
    shared = runpy.run_path(str(args.qualification_root / SHARED), run_name="nemo_shared_installed_admission")
    before = shared["installed_identity"](args)
    require(before["commit"] == APP and before["tree"] == TREE
            and before["installed_python_files"] == 474
            and before["installed_wheel_members"] == 562
            and before["wheel_archive_members"] == 563, "The complete CORE identity differs.")
    for entry in sys.path:
        if entry:
            path = Path(entry).absolute()
            require(all(not path.is_relative_to(root) for root in
                        (args.source_root.parent, args.qualification_root)),
                    "Application and qualification checkouts must not shadow installed modules.")
    return shared, before, source, records


def definitions(raw, path, functions, constants, namespace):
    """Compile only the exact committed definitions; do not run source bootstrap."""
    parsed = ast.parse(raw.decode("utf-8"), filename=str(path))
    selected, seen = [], set()
    for node in parsed.body:
        name = node.name if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) else None
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
        if name in functions | constants:
            require(name not in seen, "A frozen definition is duplicated.")
            if name in functions:
                require(isinstance(node, ast.FunctionDef) and not node.decorator_list,
                        "Expected an ordinary original function.")
            else:
                require(isinstance(node, ast.Assign), "Expected a frozen source constant.")
            seen.add(name)
            selected.append(node)
    require(seen == functions | constants, "An original observation definition is missing.")
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), "exec"), namespace)
    return {node.name: hashlib.sha256(ast.get_source_segment(raw.decode("utf-8"), node).encode()).hexdigest()
            for node in selected if isinstance(node, ast.FunctionDef)}


def original_observers(args, source):
    from carr_library import transcription_diarization as native
    from carr_library import transcription_subtitles as subtitles
    from carr_library.file_publication import publish_file_no_replace
    from carr_library.operations import ResourceBroker, ResourceLimits
    namespace = {"__name__": "installed_nemo_original_observations", "hashlib": hashlib, "json": json,
                 "os": os, "Path": Path, "PurePosixPath": PurePosixPath, "stat": stat,
                 "tempfile": tempfile, "time": time, "re": re,
                 "publish_file_no_replace": publish_file_no_replace}
    fragments = {}
    fragments[OBSERVATION] = definitions(source[OBSERVATION], args.source_root.parent / OBSERVATION,
        {"ordinary", "_opener", "open_observation"}, set(), namespace)
    fragments[SCORER] = definitions(source[SCORER], args.source_root.parent / SCORER,
        {"check", "identity", "read_bound"}, set(), namespace)
    fragments[NATIVE] = definitions(source[NATIVE], args.source_root.parent / NATIVE,
        {"_ordinary", "_relative", "_digest", "_publish", "_json", "_unique", "inventory", "review_pack"},
        {"UPSTREAM", "MODEL_REVISION", "LICENSE_REVISION", "REFERENCE_REVISION", "ARCHIVE_NAME",
         "EXE", "MODEL_FILE", "PCM_FILE", "REFERENCE_FILE", "RECORDING_ID", "DURATION_MS",
         "MAX_FILE", "MAX_INVENTORY", "MAX_PACK", "MAX_RTTM", "SCHEMA", "RUNTIME", "MODEL", "FIXTURE"},
        namespace)
    admitted = SimpleNamespace(**namespace)
    namespace.update(deepcopy=deepcopy, uuid4=uuid4, wave=wave, native=native, subtitles=subtitles,
                     ResourceBroker=ResourceBroker, ResourceLimits=ResourceLimits, admitted=admitted)
    fragments[PRODUCT] = definitions(source[PRODUCT], args.source_root.parent / PRODUCT,
        {"synthetic_project", "observe_case", "observe_cases"}, set(), namespace)
    return namespace, fragments


def origins(args):
    site = (args.bundle / ".venv/Lib/site-packages").resolve(strict=True)
    result = {}
    for name in ("carr_library.transcription_diarization", "carr_library.transcription_subtitles",
                 "carr_library.audio.capture_process", "carr_library.audio.model_manifest",
                 "carr_library.audio.media_worker", "carr_library.operations",
                 "carr_library.file_publication"):
        module = importlib.import_module(name)
        path = Path(module.__file__).resolve(strict=True)
        relative = "carr_library/operations/__init__.py" if name == "carr_library.operations" else name.replace(".", "/") + ".py"
        require(path == site / relative, "An installed module was shadowed.")
        result[name] = {"path": str(path), "sha256": digest(path)}
    return result


def companion(args, observer):
    report, checksum = read_json(args.pack_receipt)
    require(checksum == args.pack_receipt_sha256 and report["schema"] == "resonance-nemo-owner-pack/1"
            and report["status"] == "PACK_READY_FOR_INSTALLED_QUALIFICATION"
            and report["application"] == {"commit": APP, "tree": TREE}
            and report["qa"]["manifest_sha256"] == args.qa_manifest_sha256
            and Path(report["qa"]["root"]) == args.qa_work
            and report["qa"]["inventory_unchanged"] is True
            and report["original_prepared_and_extracted_paths_absent"] is True
            and report["inference"] == "NOT_RUN", "The exact prepared companion receipt differs.")
    root = args.pack_root / "moved-companion"
    manifest = root / "runtime-manifest.json"
    require(Path(report["moved"]["root"]) == root and Path(report["moved"]["runtime_manifest"]) == manifest
            and Path(report["archive"]["path"]) == args.pack_root / "companion.zip"
            and report["archive"]["all_member_bytes_rechecked"] is True,
            "The consumer must use the moved ZIP extraction at its fixed paths.")
    archive = args.pack_root / "companion.zip"
    require(archive.stat().st_size == report["archive"]["bytes"]
            and digest(archive) == report["archive"]["sha256"], "The complete deliverable ZIP changed.")
    actual = observer["inventory"](root)
    files = {name: row for name, row in actual.items() if row != {"kind": "directory"}}
    require(files == report["files"] and len(files) == report["moved"]["files"]
            and sum(row["bytes"] for row in files.values()) == report["moved"]["bytes"]
            and files["licenses/model-card.md"]["sha256"] == CARD_SHA,
            "The complete moved companion inventory changed.")
    from carr_library import transcription_diarization as native
    reviewed = native.inspect_runtime(manifest, expected_sha256=report["moved"]["manifest_sha256"])
    reviewed.manifest.verify(require_complete=True, require_unlinked=True)
    qa = observer["review_pack"](args.qa_work, args.qa_manifest_sha256, APP)
    media = args.qa_work / "pack" / observer["PCM_FILE"]
    require(observer["_digest"](media) == MEDIA_SHA, "The exact attributed AMI crop changed.")
    return reviewed, {"receipt_sha256": checksum, "manifest_sha256": reviewed.manifest.manifest_sha256,
                      "archive_sha256": report["archive"]["sha256"], "files": files,
                      "qa_manifest_sha256": args.qa_manifest_sha256, "qa_inventory": qa["files"]}, media


def firewall(args, runtime):
    record, checksum = read_json(args.firewall_report)
    programs = [args.bundle / path for path in
                ("runtime/python.exe", "runtime/pythonw.exe", ".venv/Scripts/python.exe", ".venv/Scripts/pythonw.exe")]
    programs += [runtime.executable, args.qa_work / "pack" / (
        "runtime/nemo-speech-0.3.1-windows-x86_64-cpu/bin/nemo-speech.exe")]
    expected = sorted(os.path.normcase(os.path.abspath(path)) for path in programs)
    actual = sorted(os.path.normcase(os.path.abspath(path)) for path in record["programs"])
    require(len(set(expected)) == 6 and actual == expected and record["status"] == "APPLIED"
            and record["directions"] == ["Inbound", "Outbound"]
            and set(record["profiles_enabled"]) == {"Domain", "Private", "Public"}
            and record["active_rule_count"] == 12, "The complete native offline boundary differs.")
    return {"sha256": checksum, "programs": expected, "active_rule_count": 12,
            "scope": "Active exact program rules; direct egress probes are executed only by CORE Python."}


def retained_outputs(args, observer):
    from carr_library import transcription_subtitles as subtitles
    rows = []
    for name in ("ami-public", "silence-control"):
        folder = args.output / "cases" / name
        project, checksum = subtitles.load_project(folder / "saved-project.json")
        report, _ = read_json(folder / "case-report.json")
        require(report["status"] == "PASS" and report["project_sha256"] == checksum
                and report["save_reopen_export"] == "PASS" and report["export_files"] == 6
                and report["synthetic_timed_text"] is True and report["asr_inference"] == "NOT_RUN",
                "The original complete product observation did not pass.")
        exported = folder / "exports"
        require({path.name for path in exported.iterdir()} == EXPORT_NAMES,
                "The complete subtitle export inventory differs.")
        receipt, _ = read_json(exported / "edited-export.json")
        require(len(receipt["outputs"]) == 5
                and {row["path"] for row in receipt["outputs"]} == EXPORT_NAMES - {"edited-export.json"},
                "The subtitle export marker inventory differs.")
        for row in receipt["outputs"]:
            path = exported / observer["_relative"](row["path"])
            require(path.stat().st_size == row["bytes"] and observer["_digest"](path) == row["sha256"],
                    "A retained subtitle export changed.")
        reopened, reopened_sha = subtitles.load_project(exported / "subtitle-project.json")
        require(reopened == project and reopened_sha == checksum, "Historical portable project differs.")
        rows += [{"path": path.relative_to(args.output).as_posix(), "bytes": path.stat().st_size,
                  "sha256": observer["_digest"](path)} for path in sorted(exported.iterdir())]
    require(len(rows) == 12, "The complete two-case export set differs.")
    return rows


def execute_child(args, shared, before, source, records):
    observer, fragments = original_observers(args, source)
    loaded = origins(args)
    reviewed, pack, media = companion(args, observer)
    boundary = firewall(args, reviewed)
    report = {"schema": "resonance-installed-nemo-owner-consumer/1", "status": "FAIL",
              "application_commit": APP, "application_tree": TREE, "source": records,
              "installed_before": before, "loaded_origins": loaded, "original_function_sha256": fragments,
              "pack_before": pack, "firewall": boundary, "synthetic_timed_text": True,
              "asr_inference": "NOT_RUN", "ukrainian_quality": "NOT_RUN",
              "quality_gate": "NOT_DEFINED", "general_acceptance": "NOT_CERTIFIED",
              "native_worker_seconds": 300, "cases": []}
    started = time.monotonic()
    try:
        report["core_egress"] = [shared["network_probe"](Path(sys.executable)),
                                shared["network_probe"](Path(sys._base_executable))]
        report["cases"] = observer["observe_cases"](reviewed, media, args.output / "library", args.output / "cases")
        report["exports"] = retained_outputs(args, observer)
        _, after, _ = companion(args, observer)
        require(after == pack and origins(args) == loaded, "The admitted runtime, QA assets or installed modules changed.")
        report["pack_after"] = after
        report["installed_after"] = shared["installed_identity"](args)
        require(report["installed_after"] == before, "The complete installed CORE changed.")
        report.update(status="PASS", native_inference="ACTUAL_NATIVE_MODEL",
                      actual_moved_companion_inference="PASS", export_files=12,
                      scope="Installed CORE52 speaker service on fixed 30s English AMI and 5s silence; original timed text is synthetic.")
    except BaseException as error:
        report.update(error_type=type(error).__name__, error=str(error))
        raise
    finally:
        report["elapsed_seconds"] = round(time.monotonic() - started, 3)
        save(args.output / "consumer.json", report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source-root", "qualification-root", "bundle", "source-proof", "pack-root",
                 "pack-receipt", "qa-work", "firewall-report", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("qualification-commit", "source-proof-sha256", "pack-receipt-sha256", "qa-manifest-sha256"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--child", action="store_true")
    args = parser.parse_args()
    for name in ("source_root", "qualification_root", "bundle", "source_proof", "pack_root",
                 "pack_receipt", "qa_work", "firewall_report"):
        setattr(args, name, local(getattr(args, name)).resolve(strict=True))
    args.output = local(args.output, exists=args.child)
    roots = (args.source_root.parent, args.qualification_root, args.bundle, args.pack_root, args.qa_work, args.output)
    require(all(left != right and not left.is_relative_to(right) and not right.is_relative_to(left)
                for index, left in enumerate(roots) for right in roots[index + 1:]),
            "Keep source, CORE, model, QA and owned evidence roots separate.")
    shared, before, source, records = shared_admission(args)
    from carr_library.native_runtime import activate_bundled_runtime
    activation = activate_bundled_runtime(bundle_root=args.bundle)
    require(activation is not None, "Activate the sealed CORE native dependencies.")
    try:
        if args.child:
            require(args.output.is_dir(), "The supervisor must create its owned output.")
            execute_child(args, shared, before, source, records)
            return 0
        args.output.mkdir(exist_ok=False)
        from carr_library.audio.capture_process import start_owned_process, stop_owned_process
        report = {"schema": "resonance-installed-nemo-owner/1", "status": "FAIL",
                  "application_commit": APP, "application_tree": TREE, "installed_before": before,
                  "source": records, "seconds_limit": OWNER_SECONDS, "log_limit_bytes": LOG_BYTES}
        process = None
        started = time.monotonic()
        try:
            with (args.output / "stdout.log").open("xb", buffering=0) as stdout, (
                    args.output / "stderr.log").open("xb", buffering=0) as stderr:
                try:
                    process = start_owned_process([sys.executable, "-I", "-B", "-X", "utf8",
                        str(Path(__file__).resolve(strict=True)), *sys.argv[1:], "--child"],
                        cwd=str(args.output), stdout=stdout, stderr=stderr)
                    while process.poll() is None:
                        require(time.monotonic() - started < OWNER_SECONDS, "The owned NeMo integration deadline expired.")
                        require(os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size <= LOG_BYTES,
                                "The owned logs exceeded their byte budget.")
                        time.sleep(.25)
                    report["returncode"] = process.returncode
                finally:
                    if process is not None:
                        report["owned_family_settled"] = stop_owned_process(process)
                        require(report["owned_family_settled"], "The owned NeMo process family did not settle.")
                require(os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size <= LOG_BYTES,
                        "The settled logs exceeded their byte budget.")
            child, checksum = read_json(args.output / "consumer.json")
            require(report["returncode"] == 0 and child["status"] == "PASS"
                    and child["actual_moved_companion_inference"] == "PASS", "The actual installed companion failed.")
            observer, fragments = original_observers(args, source)
            _, pack, _ = companion(args, observer)
            require(pack == child["pack_after"] and fragments == child["original_function_sha256"],
                    "Post-exit companion or original observer identity changed.")
            report["exports"] = retained_outputs(args, observer)
            require(report["exports"] == child["exports"] and origins(args) == child["loaded_origins"],
                    "Post-exit exports or installed origins differ.")
            report["installed_after"] = shared["installed_identity"](args)
            require(report["installed_after"] == before, "The complete installed application changed.")
            report["consumer_sha256"] = checksum
            report["stdout_sha256"] = digest(args.output / "stdout.log")
            report["stderr_sha256"] = digest(args.output / "stderr.log")
            evidence_files = [path for path in args.output.rglob("*") if path.is_file()]
            require(len(evidence_files) <= 2048 and sum(path.stat().st_size for path in evidence_files) <= MAX_EVIDENCE,
                    "Owned evidence exceeds its bounded retention scope.")
            report["status"] = "PASS"
            return 0
        except BaseException as error:
            report.update(error_type=type(error).__name__, error=str(error))
            raise
        finally:
            report["elapsed_seconds"] = round(time.monotonic() - started, 3)
            save(args.output / "owner.json", report)
    finally:
        activation.close()


if __name__ == "__main__":
    raise SystemExit(main())
