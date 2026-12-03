"""Qualify the exact private Piper ZIP through the installed CORE application.

The stock seven-phase Studio/cache/edit/restore workload remains unchanged.
Only new, owned preparation/registration folders are touched. No owner payload
is uploaded here; a separately verified authenticated handoff is required.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import time

APP_COMMIT = "52d8e377992ac68c86cf598cdc3f69d15e66c726"
APP_TREE = "c9abece6d9dd8a49a3280aff2ab9ad623427b492"
DONOR_COMMIT = "47616c6d0940060fe7286db22a475fbfc279778b"
DONOR_TREE = "9ad575d2cc2aacbd1bb2fc1aa6091e7b70dd4142"
DONOR_QUALIFICATION = "42986ac535a2d3957ad13cfd6fb9df0b4301ab98"
OWNER_ARCHIVE_SHA = "85e1804b2340d8db7da4efcb0397b4b7fbc96a2e0ef194009cd00c5346b4e9de"
OWNER_ARCHIVE_BYTES = 116100702
SHARED_SHA = "0156567da5d3dc231123ccef1a2f7f26a303225d340c89722ff23cb9a18933c4"
PACKER_SHA = "c973c4c77880bf7930bb2ddd518ecf5627d0a1c5d3352ad9beb350cae0fcb076"
PREPARER_SHA = "9cfa3f086119e42aba9c243626cf3be10a5808a9a36d2eaf70bca88394bef414"
STUDIO_SHA = "e00e7646bbfee47e4e5fa4d7b95c4b2bd704476caeb80ef1e7dbef7cba651c4e"
OWNER_SECONDS = 1200
LOG_BYTES = 16 * 1024 * 1024
PHASES = (
    "register_and_discover", "unsupported_mixed_text_rejected", "save_and_reopen_exact_scene",
    "real_three_speaker_bilingual_render", "completed_render_reuse",
    "selective_real_speech_rerender", "backup_restore_and_cache_reuse",
)


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def git(root, *arguments):
    executable = shutil.which("git")
    require(executable is not None and Path(executable).is_absolute(), "Use an absolute local Git.")
    value = subprocess.check_output([str(Path(executable).resolve(strict=True)), "--no-replace-objects",
                                     "-C", str(root), *arguments], timeout=15)
    require(len(value) <= 4 * 1024 * 1024, "Git identity output exceeded its bound.")
    return value


def bound_source(root, commit, relative, checksum=None):
    path = root / relative
    require(path.stat().st_size <= 4 * 1024 * 1024, "A helper exceeds its source budget.")
    raw = path.read_bytes()
    require(raw == git(root, "show", commit + ":" + relative),
            "A qualification helper differs from its committed bytes.")
    require(checksum is None or hashlib.sha256(raw).hexdigest() == checksum,
            "An exact reviewed helper changed.")
    return path


def load_tools(args):
    require(sys.flags.isolated and sys.dont_write_bytecode, "Use isolated Python with -I -B.")
    require(git(args.qualification_root, "rev-parse", "HEAD").decode().strip() == args.qualification_commit,
            "The qualification checkout changed.")
    git(args.qualification_root, "diff", "--exit-code", "HEAD", "--")
    require(Path(__file__).resolve(strict=True) == bound_source(
        args.qualification_root, args.qualification_commit,
        "carr-library/scripts/qualify_piper_owner_pack.py").resolve(strict=True),
        "Use the committed Piper owner qualifier.")
    shared_path = bound_source(args.qualification_root, args.qualification_commit,
        "carr-library/scripts/qualify_musicgen_owner_kit.py", SHARED_SHA)
    shared = runpy.run_path(str(shared_path), run_name="piper_core_admission")
    before = shared["installed_identity"](args)
    pack_path = bound_source(args.qualification_root, args.qualification_commit,
        "carr-library/packaging/build_piper_owner_pack.py", PACKER_SHA)
    pack = runpy.run_path(str(pack_path), run_name="piper_pack_inventory")
    require(pack["APP_COMMIT"] == DONOR_COMMIT and pack["APP_TREE"] == DONOR_TREE,
            "The original delivered pack provenance differs.")
    return shared, pack, before


def loaded_origins(args):
    site = (args.bundle / ".venv/Lib/site-packages").resolve(strict=True)
    origins = {}
    for name, module in tuple(sys.modules.items()):
        if not (name in ("carr_library", "bootstrap")
                or name.startswith(("carr_library.", "bootstrap."))):
            continue
        if getattr(module, "__file__", None):
            path = Path(module.__file__).resolve(strict=True)
            require(path.is_relative_to(site), "A loaded application module escaped installed CORE: " + name)
            origins[name] = {"file": path.relative_to(site).as_posix(), "sha256": digest(path)}
        else:
            expected = site.joinpath(*name.split(".")).resolve(strict=True)
            locations = tuple(Path(path).resolve(strict=True) for path in getattr(module, "__path__", ()))
            require(locations == (expected,) and expected.is_relative_to(site),
                    "A namespace escaped its exact single installed directory: " + name)
            origins[name] = {"namespace": expected.relative_to(site).as_posix()}
    require("carr_library" in origins and "bootstrap" in origins, "Installed roots are missing.")
    return origins


def invoke(path, arguments):
    previous = sys.argv
    try:
        sys.argv = [str(path), *map(str, arguments)]
        runpy.run_path(str(path), run_name="__main__")
    finally:
        sys.argv = previous


def paths(args):
    return {
        "assets": args.work / "assets",
        "runtime": args.work / "prepared-runtime",
        "archive": args.work / "Resonance-Piper-UK-Windows.zip",
        "extracted": args.work / "extracted-pack",
        "moved": args.work / "moved-pack",
        "library": args.work / "registration-library",
    }


def prepare(args, shared, pack):
    from carr_library.audio.model_manifest import LocalModelManifest
    from carr_library.runtime_settings import EngineProfileStore
    require(args.owner_archive is not None, "Select the exact already delivered private owner archive.")
    require(not os.path.lexists(args.work), "The Piper preparation root must be new.")
    args.work.mkdir()
    selected = paths(args)
    donor_record, donor_archive = pack["audit_archive"](args.owner_archive, expected_sha=OWNER_ARCHIVE_SHA)
    require(donor_archive["bytes"] == OWNER_ARCHIVE_BYTES
            and donor_record["qualification_commit"] == DONOR_QUALIFICATION,
            "The retained donor archive or original qualification changed.")
    with selected["archive"].open("xb") as target:
        copied = pack["bound_file"](args.owner_archive, target=target)
        target.flush()
        os.fsync(target.fileno())
    require(copied == {"bytes": OWNER_ARCHIVE_BYTES, "sha256": OWNER_ARCHIVE_SHA},
            "The original owner archive changed during its private copy.")
    copied_record, archive = pack["audit_archive"](selected["archive"], expected_sha=OWNER_ARCHIVE_SHA)
    require(copied_record == donor_record and archive["pack_manifest_sha256"] == donor_archive["pack_manifest_sha256"],
            "The exact retained archive provenance changed during its private copy.")
    extracted = pack["extract"](selected["archive"], selected["extracted"], OWNER_ARCHIVE_SHA)
    manifest = selected["extracted"] / "installation/manifest.json"
    original = LocalModelManifest.load(manifest, engine="piper")
    original_inventory = original.verify(require_complete=True)
    require(original.manifest_sha256 == pack["RUNTIME_SHA"]
            and original_inventory["files"] == 365 and original_inventory["bytes"] == 115585224,
            "The complete delivered runtime inventory changed.")
    inputs = {"owner_archive": copied}
    selected["library"].mkdir()
    store = EngineProfileStore(selected["library"])
    profile = store.register(manifest, name="Piper — три українські голоси",
                             expected_sha256=pack["RUNTIME_SHA"])
    require(not os.path.lexists(selected["moved"]), "The moved pack path must be new.")
    selected["extracted"].rename(selected["moved"])
    require(not os.path.lexists(selected["extracted"]), "The original extracted pack is still available.")
    record, checksum = pack["verify_pack"](selected["moved"])
    require(checksum == archive["pack_manifest_sha256"], "Moving changed the complete extracted pack.")
    relocated = store.register(selected["moved"] / "installation/manifest.json",
                               name=profile.name, expected_sha256=profile.manifest_sha256)
    require(relocated.id == profile.id and relocated.name == profile.name
            and relocated.engine == profile.engine and relocated.enabled == profile.enabled
            and relocated.manifest_sha256 == profile.manifest_sha256
            and EngineProfileStore(selected["library"]).snapshot().profiles == (relocated,),
            "Re-registering the identical moved Piper changed its saved voice profile.")
    require(LocalModelManifest.load(selected["moved"] / "installation/manifest.json",
                                    engine="piper").verify(require_complete=True) == original_inventory,
            "The original delivered runtime changed during relocation.")
    report = {
        "status": "PREPARED", "application_commit": APP_COMMIT, "application_tree": APP_TREE,
        "qualification_commit": args.qualification_commit, "inputs": inputs,
        "donor_application_commit": DONOR_COMMIT, "donor_application_tree": DONOR_TREE,
        "donor_qualification_commit": DONOR_QUALIFICATION, "private_archive_reuse": "BYTE_IDENTICAL",
        "archive": archive, "extraction": extracted, "runtime_manifest_sha256": pack["RUNTIME_SHA"],
        "runtime_inventory": original_inventory, "registered_profile": asdict(profile),
        "moved_profile": asdict(relocated), "profile_identity_after_move": "PASS",
        "pack_manifest_sha256": checksum, "files": len(record["files"]) + 1,
        "inference": "NOT_RUN", "public_payload_upload": "NONE",
    }
    shared["save"](args.work / "prepared.json", report)
    return report


def firewall(args, selected):
    record, checksum = shared_json(args.firewall_report)
    expected = [args.bundle / path for path in
                ("runtime/python.exe", "runtime/pythonw.exe", ".venv/Scripts/python.exe", ".venv/Scripts/pythonw.exe")]
    expected += [selected["runtime"] / "piper.exe",
                 selected["extracted"] / "installation/piper.exe", selected["moved"] / "installation/piper.exe"]
    expected += [args.ffmpeg, args.ffmpeg.with_name("ffprobe.exe")]
    expected += [Path(os.environ["SystemRoot"]) / path for path in
                 ("System32/WindowsPowerShell/v1.0/powershell.exe", "SysWOW64/WindowsPowerShell/v1.0/powershell.exe")]
    normalize = lambda value: os.path.normcase(os.path.abspath(value))
    paths_expected = {normalize(path) for path in expected}
    require(len(paths_expected) == 11 and record.get("status") == "APPLIED"
            and {normalize(path) for path in record.get("programs", ())} == paths_expected
            and record.get("directions") == ["Inbound", "Outbound"]
            and set(record.get("profiles_enabled", ())) == {"Domain", "Private", "Public"}
            and record.get("active_rule_count") == 22, "The actual Piper/CORE/FFmpeg process firewall inventory changed.")
    return {"sha256": checksum, "programs": sorted(paths_expected), "active_rule_count": 22}


def shared_json(path):
    require(path is not None and Path(path).stat().st_size <= 8 * 1024 * 1024, "Missing or oversized evidence.")
    raw = Path(path).read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def consume(args, shared, pack):
    from carr_library.audio.model_manifest import LocalModelManifest
    from carr_library.audio.runtime import verify_runtime, FFMPEG_VERSION
    from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry
    selected = paths(args)
    prepared, prepared_sha = shared_json(args.work / "prepared.json")
    require(prepared.get("status") == "PREPARED" and prepared.get("application_commit") == APP_COMMIT
            and prepared.get("application_tree") == APP_TREE
            and prepared.get("qualification_commit") == args.qualification_commit,
            "Use this exact current prepared owner pack.")
    require(not os.path.lexists(selected["extracted"]), "The old extracted pack path must remain absent.")
    record, checksum = pack["verify_pack"](selected["moved"])
    require(checksum == prepared["pack_manifest_sha256"], "The moved pack identity changed.")
    _, archive = pack["audit_archive"](selected["archive"], expected_sha=prepared["archive"]["sha256"])
    require(archive == prepared["archive"], "The exact delivery ZIP changed.")
    manifest = LocalModelManifest.load(selected["moved"] / "installation/manifest.json", engine="piper")
    require(manifest.manifest_sha256 == pack["RUNTIME_SHA"]
            and manifest.verify(require_complete=True) == prepared["runtime_inventory"], "The extracted runtime changed.")
    store = EngineProfileStore(selected["library"])
    profiles = store.snapshot().profiles
    require(len(profiles) == 1 and asdict(profiles[0]) == prepared["moved_profile"],
            "The saved moved Piper registration changed.")
    verify_runtime(args.ffmpeg.parent)
    require(FFMPEG_VERSION == "9.1" and args.ffmpeg.name == "ffmpeg.exe", "Use the existing FULL9.1 audio runtime.")
    report = {"status": "IN_PROGRESS", "prepared_sha256": prepared_sha, "archive": archive,
              "firewall": firewall(args, selected), "installed_before": shared["installed_identity"](args),
              "network_probe": shared["network_probe"](Path(sys.executable)),
              "native_inference": "NOT_RUN", "human_listening": "NOT_RUN", "public_payload_upload": "NONE"}
    shared["save"](args.output / "consumer.json", report)
    registry = configured_voice_registry(selected["library"], ffmpeg=args.ffmpeg)
    voices = [voice for voice in registry.voices(refresh=True) if voice.engine == "local-" + profiles[0].id]
    require(len(voices) == 3 and all(voice.languages == ("uk-UA",) for voice in voices),
            "The registered extracted pack does not expose all three Ukrainian voices.")
    report["registered_voices"] = [{"id": voice.id, "name": voice.name, "languages": voice.languages} for voice in voices]
    harness = bound_source(args.source_root.parent, APP_COMMIT,
                          "carr-library/scripts/qualify_piper_studio.py", STUDIO_SHA)
    studio = args.output / "studio"
    started = time.monotonic()
    invoke(harness, ["--manifest", manifest.path, "--ffmpeg", args.ffmpeg, "--output", studio,
                     "--bundle", args.bundle, "--source-commit", APP_COMMIT])
    result, result_sha = shared_json(studio / "result.json")
    require(result.get("status") == "PASS" and result.get("source_commit") == APP_COMMIT
            and result.get("harness_sha256") == STUDIO_SHA
            and result.get("runtime_manifest_sha256") == pack["RUNTIME_SHA"]
            and tuple(phase["name"] for phase in result["phases"]) == PHASES + ("installed_studio_module_origins",)
            and all(phase["status"] == "PASS" for phase in result["phases"])
            and len(result["actual_synthesis_calls"]) == 5,
            "The unchanged actual seven-phase Piper Studio workload did not pass.")
    require(pack["verify_pack"](selected["moved"]) == (record, checksum)
            and pack["audit_archive"](selected["archive"], expected_sha=archive["sha256"])[1] == archive,
            "The complete delivery pack changed during Studio consumption.")
    require(manifest.verify(require_complete=True) == prepared["runtime_inventory"]
            and not os.path.lexists(selected["extracted"]), "The extracted runtime or old-path absence changed.")
    require(asdict(EngineProfileStore(selected["library"]).snapshot().profiles[0]) == prepared["moved_profile"],
            "Studio consumption changed the saved profile.")
    verify_runtime(args.ffmpeg.parent)
    report.update(status="PASS", native_inference="PASS", studio_phases=list(PHASES),
                  actual_synthesis_calls=5, studio_result_sha256=result_sha,
                  installed_origin_phase="PASS", donor_application_commit=DONOR_COMMIT,
                  donor_qualification_commit=DONOR_QUALIFICATION,
                  studio_seconds=round(time.monotonic() - started, 3), origins=loaded_origins(args),
                  installed_after=shared["installed_identity"](args))
    require(report["installed_after"] == report["installed_before"], "Installed CORE changed during consumption.")
    shared["save"](args.output / "consumer.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("prepare", "run"))
    for name in ("source-root", "qualification-root", "bundle", "source-proof", "work", "output", "ffmpeg"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    parser.add_argument("--source-proof-sha256", required=True)
    parser.add_argument("--firewall-report", type=Path)
    parser.add_argument("--owner-archive", type=Path)
    parser.add_argument("--child", action="store_true")
    args = parser.parse_args()
    for name in ("source_root", "qualification_root", "bundle", "source_proof", "ffmpeg"):
        setattr(args, name, getattr(args, name).resolve(strict=True))
    for name in ("work", "output"):
        setattr(args, name, getattr(args, name).absolute())
    if args.owner_archive is not None:
        args.owner_archive = args.owner_archive.absolute()
    if args.firewall_report is not None:
        args.firewall_report = args.firewall_report.resolve(strict=True)
    shared, pack, before = load_tools(args)
    for root in (args.work, args.output):
        pack["local"](root, exists=False)
        for other in (args.bundle, args.source_root.parent, args.qualification_root):
            require(root != other and not root.is_relative_to(other) and not other.is_relative_to(root),
                    "Keep private work/evidence outside the application and qualification checkouts.")
    require(args.work != args.output and not args.output.is_relative_to(args.work)
            and not args.work.is_relative_to(args.output), "Keep owner payload and evidence roots separate.")
    from carr_library.native_runtime import activate_bundled_runtime
    native = activate_bundled_runtime(bundle_root=args.bundle)
    require(native is not None, "The exact prepared CORE native runtime was not activated.")
    try:
        if args.child:
            require(args.output.is_dir(), "The owner supervisor must create the new evidence directory.")
            result = prepare(args, shared, pack) if args.stage == "prepare" else consume(args, shared, pack)
            loaded_origins(args)
            require(shared["installed_identity"](args) == before, "Installed CORE changed.")
            shared["save"](args.output / "stage-result.json", result)
            return 0
        from carr_library.audio.capture_process import start_owned_process, stop_owned_process
        args.output.mkdir(exist_ok=False)
        process = None
        started = time.monotonic()
        report = {"status": "IN_PROGRESS", "stage": args.stage, "installed_before": before,
                  "seconds_limit": OWNER_SECONDS, "log_limit_bytes": LOG_BYTES}
        try:
            with (args.output / "stdout.log").open("xb", buffering=0) as stdout, (
                    args.output / "stderr.log").open("xb", buffering=0) as stderr:
                try:
                    process = start_owned_process([sys.executable, "-I", "-B", "-X", "utf8",
                        str(Path(__file__).resolve(strict=True)), *sys.argv[1:], "--child"],
                        cwd=str(args.output), stdout=stdout, stderr=stderr)
                    while process.poll() is None:
                        require(time.monotonic() - started < OWNER_SECONDS, "The owned Piper qualification deadline expired.")
                        require(os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size <= LOG_BYTES,
                                "The owned Piper logs exceeded their bound.")
                        time.sleep(.25)
                    report["returncode"] = process.returncode
                finally:
                    if process is not None:
                        require(stop_owned_process(process), "The owned Piper process family did not settle.")
                require(os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size <= LOG_BYTES,
                        "The settled Piper logs exceeded their bound.")
            result, checksum = shared_json(args.output / "stage-result.json")
            require(report["returncode"] == 0 and result.get("status") ==
                    ("PREPARED" if args.stage == "prepare" else "PASS"), "The actual Piper owner stage failed.")
            if args.stage == "run":
                require(result.get("native_inference") == "PASS", "The extracted owner pack was not rendered.")
            report.update(status="PASS", result_sha256=checksum,
                          installed_after=shared["installed_identity"](args),
                          stdout_sha256=digest(args.output / "stdout.log"),
                          stderr_sha256=digest(args.output / "stderr.log"))
            require(report["installed_after"] == before, "The installed application changed.")
            return 0
        except BaseException as error:
            report.update(status="FAIL", error_type=type(error).__name__, error=str(error))
            raise
        finally:
            report["elapsed_seconds"] = round(time.monotonic() - started, 3)
            shared["save"](args.output / "owner.json", report)
    finally:
        native.close()


if __name__ == "__main__":
    raise SystemExit(main())
