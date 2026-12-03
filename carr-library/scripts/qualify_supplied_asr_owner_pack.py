"""Use a delivered private Small companion through the actual installed CORE.

Only the ordinary supplied-worker service performs inference. The independent
owner observes exact natural inputs, saved jobs and all four export formats;
this is a bounded execution check, not a full-corpus quality certificate.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import time
import zipfile

APP_COMMIT = "47616c6d0940060fe7286db22a475fbfc279778b"
APP_TREE = "9ad575d2cc2aacbd1bb2fc1aa6091e7b70dd4142"
SHARED_PATH = "carr-library/scripts/qualify_musicgen_owner_kit.py"
SHARED_SHA = "04e9dc93cee9023ce706413aee825eb7a0e8171bf8c55a0053d00d5691b6a210"
PREPARER_PATH = "carr-library/scripts/prepare_supplied_asr_owner_pack.py"
OWNER_SECONDS = 1500
SERVICE_SECONDS = 600
LOG_BYTES = 16 * 1024**2


def require(value, message):
    if not value:
        raise ValueError(message)


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_json(path, maximum=16 * 1024**2):
    info = Path(path).lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= maximum,
            "Use a bounded independent JSON record.")
    raw = Path(path).read_bytes()
    require(len(raw) == info.st_size, "A JSON record changed during reading.")
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def save(path, value):
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf-8")
    require(len(raw) <= 16 * 1024**2, "An owner record exceeds its allowance.")
    path = Path(path)
    temporary = path.with_name(path.name + ".partial")
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def git(root, *arguments):
    selected = shutil.which("git")
    require(selected and Path(selected).is_absolute(), "Use an absolute installed Git executable.")
    return subprocess.check_output([str(Path(selected).resolve(strict=True)), "--no-replace-objects",
                                    "-C", str(root), *arguments], timeout=20)


def tooling(args):
    require(git(args.qualification_root, "rev-parse", "HEAD").decode().strip() == args.qualification_commit,
            "The selected qualification checkout changed.")
    git(args.qualification_root, "diff", "--exit-code", "HEAD", "--")
    here = Path(__file__).resolve(strict=True)
    paths = (here.relative_to(args.qualification_root).as_posix(), SHARED_PATH, PREPARER_PATH)
    records = {}
    for name in paths:
        raw = (args.qualification_root / name).read_bytes()
        require(raw == git(args.qualification_root, "show", args.qualification_commit + ":" + name),
                "An admitted owner helper differs from its committed bytes.")
        records[name] = hashlib.sha256(raw).hexdigest()
    require(records[SHARED_PATH] == SHARED_SHA, "Use the exact reviewed installed CORE admission helper.")

    def load(name, relative):
        path = args.qualification_root / relative
        spec = importlib.util.spec_from_file_location(name, path)
        result = importlib.util.module_from_spec(spec)
        sys.modules[name] = result
        spec.loader.exec_module(result)
        return result

    shared = load("asr_owner_installed_core_admission", SHARED_PATH)
    preparer = load("asr_owner_pack_verifier", PREPARER_PATH)
    require((shared.APP_COMMIT, shared.APP_TREE, preparer.APP_COMMIT, preparer.APP_TREE)
            == (APP_COMMIT, APP_TREE, APP_COMMIT, APP_TREE), "Owner tooling application identities differ.")
    return shared, preparer, records


def loaded_origins(bundle):
    site = (bundle / ".venv/Lib/site-packages").resolve(strict=True)
    result = {}
    for name, module in sorted(sys.modules.items()):
        if name.split(".")[0] not in {"carr_library", "bootstrap"}:
            continue
        selected = getattr(module, "__file__", None)
        if selected:
            path = Path(selected).resolve(strict=True)
            require(path.is_relative_to(site), "An application import escaped the installed CORE.")
            result[name] = {"path": str(path.relative_to(site)), "sha256": sha(path)}
        else:
            paths = [Path(value).resolve(strict=True) for value in getattr(module, "__path__", ())]
            require(paths and all(path.is_relative_to(site) for path in paths),
                    "An application namespace escaped the installed CORE.")
            result[name] = {"namespace": [str(path.relative_to(site)) for path in paths]}
    return result


def prepared_identity(args, preparer):
    record, checksum = read_json(args.prepared)
    require(checksum == args.prepared_sha256 and record.get("status") == "PREPARED"
            and record.get("application_commit") == APP_COMMIT and record.get("application_tree") == APP_TREE
            and record.get("qualification_commit") == args.qualification_commit
            and Path(record["selected_pack"]).resolve(strict=True) == args.pack,
            "The prepared owner pack is not this exact source-bound delivery.")
    archive, proof = preparer.audit_archive(args.archive, expected_sha=record["archive"]["sha256"])
    require(proof == record["archive"], "The retained delivery ZIP differs from the builder receipt.")
    manifest, inventory, files = preparer.inventory(args.pack / "installation")
    require(manifest.manifest_sha256 == record["runtime_manifest_sha256"]
            == archive["runtime_manifest_sha256"] and inventory == record["runtime_inventory"],
            "The selected extracted companion differs from the sealed ZIP.")
    for name, pin in archive["files"].items():
        path = args.pack.joinpath(*preparer.relative(name).parts)
        info = preparer.local(path).lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                and info.st_size == pin["bytes"] and sha(path) == pin["sha256"],
                "An extracted delivery file differs from its sealed archive member.")
    require(sha(args.pack / "asr-owner-pack.json") == proof["pack_manifest_sha256"],
            "The extracted pack record differs from its sealed ZIP.")
    require(record["move_before_registration"] == "PASS"
            and not os.path.lexists(args.pack.with_name("extracted-pack")),
            "Use the independently extracted pack at its new selected location.")
    natural = preparer.verify_natural(args.fixtures)
    require(Path(record["natural_fixture"]["root"]).resolve(strict=True) == args.fixtures
            and all(record["natural_fixture"][key] == value for key, value in natural.items()),
            "The selected natural fixtures differ from their preparation receipt.")
    return manifest, record, {"prepared_sha256": checksum, "archive": proof,
        "runtime_manifest_sha256": manifest.manifest_sha256, "runtime_inventory": inventory,
        "natural_fixture": natural, "selected_manifest": str(manifest.path)}


def firewall_identity(args, record):
    work = args.pack.parent
    paths = [args.bundle / relative for relative in
             ("runtime/python.exe", "runtime/pythonw.exe", ".venv/Scripts/python.exe", ".venv/Scripts/pythonw.exe")]
    paths += [root / relative for root in
              (work / "delivery/companion", work / "extracted-pack/installation",
               args.pack / "installation")
              for relative in ("runtime/python.exe", "runtime/pythonw.exe")]
    paths += [work / "public-inputs/extracted/python" / name for name in ("python.exe", "pythonw.exe")]
    expected = {os.path.normcase(os.path.abspath(path)) for path in paths}
    value, checksum = read_json(args.firewall_report)
    observed = {os.path.normcase(os.path.abspath(path)) for path in value.get("programs", ())}
    require(value.get("status") == "APPLIED" and observed == expected
            and value.get("directions") == ["Inbound", "Outbound"]
            and set(value.get("profiles_enabled", ())) == {"Domain", "Private", "Public"}
            and value.get("active_rule_count") == 2 * len(expected),
            "Every actual CORE and original/extracted/moved companion Python requires active native egress denial.")
    require(Path(record["builder"]["output"]).resolve(strict=True) == work / "delivery/companion",
            "The original builder runtime path changed.")
    return {"sha256": checksum, "programs": sorted(expected), "active_rule_count": 2 * len(expected)}


def job_diagnostics(service, identity, destination):
    """Preserve job-owned records; no process, setting or worker mutation."""
    root = service._job(identity)
    destination.mkdir(parents=True, exist_ok=True)
    records = {}
    for name in ("job.json", "job_config.json", "job_status.json", "execution.json"):
        path = root / name
        if not path.exists():
            continue
        before = path.lstat()
        require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
                and before.st_size <= 16 * 1024**2, "A job diagnostic exceeds its ordinary-file allowance.")
        raw = path.read_bytes()
        require(len(raw) == before.st_size, "A job diagnostic changed while copying.")
        target = destination / name
        with target.open("xb") as output:
            output.write(raw)
            output.flush()
            os.fsync(output.fileno())
        records[name] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    return records


def run_child(args, shared, preparer, helpers):
    report = {"status": "IN_PROGRESS", "full_corpus_quality": "NOT_CLAIMED",
              "human_listening": "NOT_RUN", "modes": [], "service_seconds": SERVICE_SECONDS}
    target = args.output / "consumer.json"
    try:
        report["installed_before"] = shared.installed_identity(args)
        manifest, prepared, report["delivery_before"] = prepared_identity(args, preparer)
        report["firewall"] = firewall_identity(args, prepared)
        report["network_probes"] = {
            "core": shared.network_probe(Path(sys.executable)),
            "companion": shared.network_probe(manifest.asset(manifest.settings["interpreter"]))}
        require(report["network_probes"]["companion"]["python"].startswith("3.11.18 "),
                "Use the pinned physical Windows companion Python3.11.18.")

        from carr_library.runtime_settings import EngineProfileStore
        from carr_library.transcription_service import TranscriptionService
        from carr_library.transcription_receipt import DEFAULT_SETTINGS
        from carr_library.transcription_exports import export_results
        from carr_library.transcription_quality import review_recognized_words

        args.library.mkdir(exist_ok=False)
        registry = EngineProfileStore(args.library)
        profile = registry.register(manifest.path, name="Whisper Small — локальне розпізнавання",
                                    expected_sha256=manifest.manifest_sha256, enabled=True)
        reopened = EngineProfileStore(args.library)
        selected = reopened.admit(profile.id, engine="supplied-whisper").manifest
        require(selected.path == manifest.path and selected.manifest_sha256 == profile.manifest_sha256
                and reopened.snapshot().profiles == (profile,), "The selected ASR profile did not survive reopening.")
        report["saved_profile"] = asdict(profile)
        cases = json.loads((args.fixtures / "fleurs-uk-cases.json").read_bytes())
        audio = [args.fixtures / ("fleurs-uk-row-" + str(index).zfill(3) + ".wav") for index in range(3)]
        service = TranscriptionService(args.library)
        for mode in ("uk", "auto"):
            settings = dict(DEFAULT_SETTINGS, language=mode, output_txt=True,
                            output_srt=True, output_vtt=True, output_json=True)
            identity = service.prepare(audio, selected.path, settings,
                title="Three retained natural Ukrainian rows — " + mode,
                expected_manifest_sha256=selected.manifest_sha256)
            row = {"mode": mode, "job_id": identity, "settings": settings, "status": "IN_PROGRESS"}
            report["modes"].append(row)
            save(target, report)
            started = time.monotonic()
            try:
                summary = service.run(identity, selected.path, timeout=SERVICE_SECONDS,
                    progress=lambda done, total, state: save(args.output / ("progress-" + mode + ".json"),
                                                            {"done": done, "total": total, "state": state}))
                require(summary["input_count"] == 3 and summary["output_count"] == 12
                        and summary["runtime_current_verified"] is True,
                        "The supplied worker did not complete all three inputs and12 requested exports.")
                retained = service.completed(identity)
                require(all(retained[key] == summary[key] for key in
                    ("run_id", "completion_sha256", "job_config_sha256", "runtime_manifest_sha256",
                     "model_sha256", "outputs")), "The reopened saved completion differs from the accepted execution.")
                destination = args.output / ("exports-" + mode)
                exported = export_results(service, identity, destination)
                require(exported["status"] == "complete" and exported["files"] == 12
                        and exported["completion_sha256"] == summary["completion_sha256"],
                        "The complete saved four-format export failed.")
                export_receipt, export_sha = read_json(destination / "transcription-export.json")
                require(export_receipt["outputs"] == summary["outputs"]
                        and export_receipt["completion_sha256"] == summary["completion_sha256"],
                        "The exported receipt differs from its accepted completion.")
                scores, formats = [], {name: 0 for name in ("txt", "srt", "vtt", "json")}
                for output in summary["outputs"]:
                    formats[output["format"]] += 1
                    path = destination.joinpath("files", *preparer.relative(output["path"]).parts)
                    require(path.stat().st_size == output["bytes"] and sha(path) == output["sha256"],
                            "An exported transcript differs from its accepted bytes.")
                    if output["format"] == "txt":
                        require(len(output["source_indexes"]) == 1, "Use separate natural input transcripts.")
                        index = output["source_indexes"][0]
                        require(type(index) is int and 0 <= index < 3, "Invalid natural input source index.")
                        transcript = path.read_text(encoding="utf-8-sig").strip()
                        require(transcript, "A natural input produced an empty accepted transcript.")
                        scores.append({"row_index": index, "reference": cases[index]["reference"],
                            "transcript": transcript,
                            "review": review_recognized_words(cases[index]["reference"], transcript)})
                require(formats == {"txt": 3, "srt": 3, "vtt": 3, "json": 3}
                        and sorted(value["row_index"] for value in scores) == [0, 1, 2],
                        "The natural results did not preserve every requested source and format.")
                row.update(status="PASS", elapsed_seconds=round(time.monotonic() - started, 3),
                           completion_sha256=summary["completion_sha256"], runtime_manifest_sha256=summary["runtime_manifest_sha256"],
                           model_sha256=summary["model_sha256"], export_receipt_sha256=export_sha,
                           outputs=summary["outputs"], word_observations=scores)
            except BaseException as error:
                row.update(status="FAIL", error_type=type(error).__name__, error=str(error),
                           elapsed_seconds=round(time.monotonic() - started, 3))
                raise
            finally:
                try:
                    row["job_diagnostics"] = job_diagnostics(service, identity, args.output / ("job-" + mode))
                except BaseException as diagnostic_error:
                    row["diagnostic_error_type"] = type(diagnostic_error).__name__
                    if row["status"] == "PASS":
                        raise
                finally:
                    save(target, report)

        require(sum(len(row["outputs"]) for row in report["modes"]) == 24
                and all(row["status"] == "PASS" for row in report["modes"]), "The complete two-mode owner matrix failed.")
        _, _, report["delivery_after"] = prepared_identity(args, preparer)
        require(report["delivery_after"] == report["delivery_before"], "The delivered runtime or fixture bytes changed.")
        report["installed_after"] = shared.installed_identity(args)
        require(report["installed_after"] == report["installed_before"], "The installed application changed.")
        _, _, after_helpers = tooling(args)
        require(after_helpers == helpers, "The qualification source changed.")
        report["loaded_origins"] = loaded_origins(args.bundle)
        report.update(status="PASS", actual_supplied_worker_execution="PASS",
                      inference_count=6, input_count=3, exported_files=24)
    except BaseException as error:
        report.update(status="FAIL", error_type=type(error).__name__, error=str(error))
        raise
    finally:
        save(target, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source-root", "qualification-root", "bundle", "pack", "archive", "prepared",
                 "fixtures", "library", "output", "source-proof", "firewall-report"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("qualification-commit", "source-proof-sha256", "prepared-sha256"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--child", action="store_true")
    args = parser.parse_args()
    for name in ("source_root", "qualification_root", "bundle", "pack", "archive", "prepared",
                 "fixtures", "source_proof", "firewall_report", "library", "output"):
        chosen = getattr(args, name).absolute()
        require(not str(chosen).startswith(("\\\\", "//")) and ".." not in chosen.parts,
                "Use ordinary local owner paths.")
        for path in (chosen, *chosen.parents):
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            require(not stat.S_ISLNK(info.st_mode)
                    and not getattr(info, "st_file_attributes", 0) & 0x400,
                    "Linked or reparse owner paths are not admitted.")
    for name in ("source_root", "qualification_root", "bundle", "pack", "archive", "prepared",
                 "fixtures", "source_proof", "firewall_report"):
        setattr(args, name, getattr(args, name).resolve(strict=True))
    for name in ("library", "output"):
        setattr(args, name, getattr(args, name).absolute())
    shared, preparer, helpers = tooling(args)
    for name in ("source_root", "qualification_root", "bundle", "pack", "archive", "prepared",
                 "fixtures", "source_proof", "firewall_report", "library", "output"):
        preparer.local(getattr(args, name), exists=name not in {"library", "output"})
    roots = (args.bundle, args.pack, args.fixtures, args.library, args.output)
    require(all(left != right and not left.is_relative_to(right) and not right.is_relative_to(left)
                for index, left in enumerate(roots) for right in roots[index + 1:]),
            "Keep selected runtime, fixture, library and output roots separate.")
    before = shared.installed_identity(args)
    from carr_library.native_runtime import activate_bundled_runtime
    native = activate_bundled_runtime(bundle_root=args.bundle)
    require(native is not None, "The sealed CORE native supplement was not activated.")
    try:
        if args.child:
            require(args.output.is_dir(), "The supervisor must create its new evidence directory.")
            run_child(args, shared, preparer, helpers)
            return 0
        from carr_library.audio.capture_process import start_owned_process, stop_owned_process
        args.output.mkdir(exist_ok=False)
        report = {"status": "IN_PROGRESS", "installed_before": before,
                  "seconds_limit": OWNER_SECONDS, "log_limit_bytes": LOG_BYTES,
                  "worker_seconds_per_mode": SERVICE_SECONDS}
        process, started = None, time.monotonic()
        try:
            with (args.output / "stdout.log").open("xb", buffering=0) as stdout, (
                    args.output / "stderr.log").open("xb", buffering=0) as stderr:
                try:
                    process = start_owned_process([sys.executable, "-I", "-B", "-X", "utf8",
                        str(Path(__file__).resolve(strict=True)), *sys.argv[1:], "--child"],
                        cwd=str(args.output), stdout=stdout, stderr=stderr)
                    while process.poll() is None:
                        require(time.monotonic() - started < OWNER_SECONDS, "The owned ASR integration deadline expired.")
                        require(os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size <= LOG_BYTES,
                                "The owned ASR integration logs exceeded their byte budget.")
                        time.sleep(.25)
                    report["returncode"] = process.returncode
                finally:
                    if process is not None:
                        require(stop_owned_process(process), "The owned ASR family did not settle.")
                require(os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size <= LOG_BYTES,
                        "The settled ASR integration logs exceeded their byte budget.")
            child, _ = read_json(args.output / "consumer.json")
            require(report["returncode"] == 0 and child.get("status") == "PASS"
                    and child.get("actual_supplied_worker_execution") == "PASS"
                    and child.get("exported_files") == 24, "The actual installed ASR owner consumer failed.")
            report["installed_after"] = shared.installed_identity(args)
            require(report["installed_after"] == before, "The installed CORE changed.")
            _, _, after_helpers = tooling(args)
            require(after_helpers == helpers, "The committed ASR qualification tooling changed.")
            report.update(status="PASS", consumer_sha256=sha(args.output / "consumer.json"),
                          stdout_sha256=sha(args.output / "stdout.log"), stderr_sha256=sha(args.output / "stderr.log"),
                          helpers=helpers, actual_supplied_worker_execution="PASS", exported_files=24)
            return 0
        except BaseException as error:
            report.update(status="FAIL", error_type=type(error).__name__, error=str(error))
            raise
        finally:
            report["elapsed_seconds"] = round(time.monotonic() - started, 3)
            save(args.output / "owner.json", report)
    finally:
        native.close()


if __name__ == "__main__":
    raise SystemExit(main())
