"""Actual installed CORE / private MusicGen owner-kit relocation qualification.

This is qualification tooling, not an application installer or another backend.
The owner kit is prepared through its shipped setup before this offline stage.
"""
from __future__ import annotations

import argparse
import ast
from dataclasses import asdict
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import runpy
import shutil
import struct
import subprocess
import sys
import time
import traceback
import zipfile

APP_COMMIT = "016373a0dbb7270d5f2da8ba45112a91b4d784fa"
APP_TREE = "a3f2de3c828f153484be9fb28efb37d6c1051203"
MUSICGEN_REVISION = "4c8334b02c6ec4e8664a91979669a501ec497792"
AUDIOCRAFT_REVISION = "896ec7c47f5e5d1e5aa1e4b260c4405328bf009d"
LOG_BYTES = 16 * 1024 * 1024
OWNER_SECONDS = 1200


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def read_json(path, limit=8 * 1024 * 1024):
    raw = Path(path).read_bytes()
    require(0 < len(raw) <= limit, "JSON evidence exceeds its bound.")
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def save(path, value):
    path = Path(path)
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    require(len(raw) <= 8 * 1024 * 1024, "Evidence exceeds its bound.")
    temporary = path.with_name(path.name + ".partial")
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def git(root, *arguments):
    executable = shutil.which("git")
    require(executable is not None and Path(executable).is_absolute(), "Git requires an absolute executable.")
    result = subprocess.run([str(Path(executable).resolve(strict=True)), "--no-replace-objects",
                             "-C", str(root), *arguments],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=15, check=True)
    require(len(result.stdout) <= 4 * 1024 * 1024 and len(result.stderr) <= 1024 * 1024,
            "Git identity output exceeds its bound.")
    return result.stdout


def committed(root, commit, relative):
    path = root / relative
    actual = path.read_bytes()
    require(actual == git(root, "show", commit + ":" + relative),
            "A qualification or application source file differs from its committed bytes.")
    return actual


def source_identity(args):
    project = args.source_root
    repository = project.parent
    require(git(repository, "rev-parse", "HEAD").decode().strip() == APP_COMMIT
            and git(repository, "rev-parse", "HEAD^{tree}").decode().strip() == APP_TREE,
            "The application checkout is not the exact accepted candidate.")
    git(repository, "diff", "--exit-code", "HEAD", "--")
    require(git(args.qualification_root, "rev-parse", "HEAD").decode().strip()
            == args.qualification_commit, "The qualification checkout changed.")
    git(args.qualification_root, "diff", "--exit-code", "HEAD", "--")
    here = Path(__file__).resolve(strict=True)
    relative = here.relative_to(args.qualification_root).as_posix()
    committed(args.qualification_root, args.qualification_commit, relative)
    return {"commit": APP_COMMIT, "tree": APP_TREE, "qualification_commit": args.qualification_commit,
            "helper_sha256": digest(here)}


QUALIFIED_FULL_SETUP = {
    "manifest_bytes": 552748,
    "manifest_sha256": "57bb7b758f45604091d0b84617da96ae2fbed9f69dd86e0c94f2e2d01d9a0e0d",
    "payload_files": 4418,
    "application_commit": "016373a0dbb7270d5f2da8ba45112a91b4d784fa",
    "application_tree": "a3f2de3c828f153484be9fb28efb37d6c1051203",
    "wheel_relative": "wheelhouse/universal_research_library-0.2.0.dev3-py3-none-any.whl",
    "wheel_bytes": 2737463,
    "wheel_sha256": "24099299ef97b68aef58129c2f2faab49bb934a9a0e2805cdaba1b6d3a556b46"
}
FULL_SETUP_FLAGS = ("bundled_python", "bundled_ocr", "bundled_model", "bundled_launcher",
                    "bundled_native_runtime", "bundled_audio_runtime")


def installed_bundle_profile(raw, manifest):
    """Admit the original CORE predicate or this one complete qualified Setup."""
    require(type(raw) is bytes and type(manifest) is dict,
            "The installed bundle profile requires its original manifest bytes.")
    expected = QUALIFIED_FULL_SETUP
    if (len(raw) == expected["manifest_bytes"]
            and hashlib.sha256(raw).hexdigest() == expected["manifest_sha256"]):
        require(type(manifest.get("schema")) is int and manifest["schema"] == 1
                and manifest.get("source_commit") == expected["application_commit"]
                and manifest.get("source_tree") == expected["application_tree"]
                and manifest.get("target") == "Windows x64 / CPython 3.11"
                and all(manifest.get(name) is True for name in FULL_SETUP_FLAGS)
                and type(manifest.get("files")) is dict
                and len(manifest["files"]) == expected["payload_files"]
                and manifest["files"].get(expected["wheel_relative"]) == expected["wheel_sha256"],
                "The exact qualified full Setup profile changed.")
        return "QUALIFIED_FULL_SETUP55"
    require(manifest.get("bundled_native_runtime") is True
            and manifest.get("bundled_model", False) is False,
            "Use the prepared CORE18 or the exact qualified full Setup55.")
    return "PREPARED_CORE18"


def installed_dependency_versions(project, profile):
    if profile == "QUALIFIED_FULL_SETUP55":
        relative, expected = "carr-library/packaging/windows-semantic-sbom.cdx.json", 55
    else:
        require(profile == "PREPARED_CORE18", "Unknown installed bundle dependency profile.")
        relative, expected = "carr-library/packaging/windows-sbom.cdx.json", 18
    sbom = json.loads(committed(project.parent, APP_COMMIT, relative))
    components = sbom["components"]
    require(type(components) is list and len(components) == expected,
            "The committed installed dependency inventory changed.")
    pins = {row["name"]: row["version"] for row in components}
    require(len(pins) == expected
            and all(type(name) is str and name and type(version) is str and version
                    for name, version in pins.items()),
            "The exact installed dependency profile changed.")
    for name, version in pins.items():
        require(importlib.metadata.version(name) == version,
                "An installed dependency version changed: " + name)
    return pins


def installed_identity(args):
    source = source_identity(args)
    bundle, project = args.bundle, args.source_root
    require(sys.platform == "win32" and struct.calcsize("P") == 8
            and sys.version_info[:3] == (3, 11, 18) and sys.flags.isolated
            and sys.dont_write_bytecode, "Use the sealed x64 CORE Python3.11.18 with -I -B.")
    require(Path(sys.prefix).resolve(strict=True) == (bundle / ".venv").resolve(strict=True)
            and Path(sys.executable).resolve(strict=True)
            == (bundle / ".venv/Scripts/python.exe").resolve(strict=True)
            and Path(sys._base_executable).resolve(strict=True)
            == (bundle / "runtime/python.exe").resolve(strict=True),
            "The installed CORE interpreter and base executable differ from the sealed bundle.")
    require((bundle / ".venv/.installation-complete").is_file(), "Complete the ordinary offline installer.")
    require(str(project) not in sys.path and str(project / "src") not in sys.path,
            "Source packages must not shadow the installed application.")
    proof, proof_sha = read_json(args.source_proof)
    require(proof_sha == args.source_proof_sha256 and proof.get("status") == "PASS"
            and proof.get("source_commit") == APP_COMMIT and proof.get("source_tree") == APP_TREE,
            "The build-host source-wheel proof changed.")
    raw = (bundle / "bundle-manifest.json").read_bytes()
    manifest = json.loads(raw)
    require(hashlib.sha256(raw).hexdigest() == proof["manifest_sha256"]
            and manifest["source_commit"] == APP_COMMIT and manifest["source_tree"] == APP_TREE,
            "The sealed bundle source identity changed.")
    installer = committed(project.parent, APP_COMMIT, "carr-library/packaging/install_windows.py")
    require((bundle / "install_windows.py").read_bytes() == installer,
            "The sealed verifier differs from the exact application source.")
    scope = {"__name__": "owner_kit_installer_verification", "__file__": str(bundle / "install_windows.py")}
    exec(compile(installer, str(bundle / "install_windows.py"), "exec"), scope)
    scope["verify"](bundle, manifest_bytes=raw)
    profile = installed_bundle_profile(raw, manifest)
    wheels = [name for name in manifest["files"]
              if name.startswith("wheelhouse/universal_research_library-") and name.endswith(".whl")]
    require(len(wheels) == 1 and proof["wheel_relative"] == wheels[0],
            "The installed application wheel is ambiguous.")
    wheel = (bundle / wheels[0]).resolve(strict=True)
    require(wheel.is_relative_to(bundle) and digest(wheel) == proof["wheel_sha256"]
            == manifest["files"][wheels[0]]
            and (profile == "PREPARED_CORE18" or wheel.stat().st_size == QUALIFIED_FULL_SETUP["wheel_bytes"]),
            "The installed application wheel changed.")
    require(proof["verifier_sha256"] == digest(project / "packaging/source_wheel.py"),
            "The build-host verifier source changed.")
    site = (bundle / ".venv/Lib/site-packages").resolve(strict=True)
    distribution = importlib.metadata.distribution("universal-research-library")
    require(Path(distribution.locate_file("")).resolve(strict=True) == site,
            "The application distribution is outside CORE.")
    count = 0
    with zipfile.ZipFile(wheel) as archive:
        members = [row for row in archive.infolist() if not row.is_dir()]
        require(len(members) == len({row.filename for row in members}), "Duplicate wheel members.")
        require(len(members) == 564 and sum(row.filename.endswith(".dist-info/RECORD") for row in members) == 1,
                "The measured complete wheel archive inventory changed.")
        for row in members:
            if row.filename.endswith(".dist-info/RECORD"):
                continue
            target = Path(distribution.locate_file(row.filename)).resolve(strict=True)
            require(target.is_relative_to(site) and target.read_bytes() == archive.read(row.filename),
                    "An installed wheel member differs from its admitted archive.")
            count += 1
    require(count == 563, "The complete installed wheel-member count changed.")
    checker = committed(project.parent, APP_COMMIT, "carr-library/scripts/ci_check.py")
    declarations = [node for node in ast.parse(checker).body if isinstance(node, ast.Assign)
                    and any(isinstance(target, ast.Name) and target.id == "INSTALLED_IDENTITY"
                            for target in node.targets)]
    require(len(declarations) == 1, "The existing installed-byte verifier is ambiguous.")
    identity = {}
    exec(ast.literal_eval(declarations[0].value), identity)
    selected = {name: site / name for name in ("carr_library", "bootstrap")}
    require(identity["verify_packaged_python"](project, selected) == 475,
            "The complete declared application Python inventory changed.")
    # CORE imports are admitted only after all source and wheel members match.
    import carr_library
    import bootstrap
    for name, module in (("carr_library", carr_library), ("bootstrap", bootstrap)):
        require(Path(module.__file__).resolve(strict=True).parent == selected[name],
                "An application module came from another environment.")
    pins = installed_dependency_versions(project, profile)
    require(all(importlib.util.find_spec(name) is None for name in ("torch", "audiocraft", "transformers")),
            "The model closure must remain separate from CORE.")
    return {**source, "source_proof_sha256": proof_sha, "wheel_sha256": proof["wheel_sha256"],
            "manifest_sha256": proof["manifest_sha256"], "installed_python_files": 475,
            "installed_wheel_members": count, "wheel_archive_members": len(members),
            "core_versions": pins, "bundle_profile": profile, "python": sys.version,
            "executable": sys.executable, "base_executable": sys._base_executable}


def kit_identity(args):
    expected = committed(args.qualification_root, args.qualification_commit,
                         "carr-library/packaging/setup_musicgen.py")
    helper = args.kit / "tools/setup_musicgen.py"
    require(helper.read_bytes() == expected, "The owner setup differs from its reviewed source.")
    module = runpy.run_path(str(helper), run_name="owner_setup_verifier")
    record, checksum = module["kit_record"](args.kit)
    module["verify_kit"](args.kit, record, deadline=time.monotonic() + 180)
    return record, {"manifest_sha256": checksum, "files": len(record["files"]),
                    "runtime_python_version": record["runtime_python_version"],
                    "source_lock_sha256": record["files"]["source-lock.json"]["sha256"]}


def firewall_identity(args):
    record, checksum = read_json(args.firewall_report)
    paths = [args.bundle / relative for relative in
             ("runtime/python.exe", "runtime/pythonw.exe", ".venv/Scripts/python.exe", ".venv/Scripts/pythonw.exe")]
    paths += [root / relative for root in (args.kit, args.installation, args.moved)
              for relative in ("runtime/python.exe", "runtime/pythonw.exe")]
    paths += [args.ffmpeg, args.ffmpeg.with_name("ffprobe.exe")]
    expected = {os.path.normcase(os.path.abspath(path)) for path in paths}
    observed = {os.path.normcase(os.path.abspath(path)) for path in record.get("programs", ())}
    require(record.get("status") == "APPLIED" and observed == expected
            and record.get("directions") == ["Inbound", "Outbound"]
            and set(record.get("profiles_enabled", ())) == {"Domain", "Private", "Public"}
            and record.get("active_rule_count") == 2 * len(expected),
            "Every actual CORE, kit, original/moved model and FFmpeg process requires active native firewall denial.")
    return {"sha256": checksum, "programs": sorted(expected), "active_rule_count": 2 * len(expected)}


def network_probe(python):
    from carr_library.audio.capture_process import run_process
    from carr_library.audio.capture_types import AudioBudget
    program = ("import json,socket,sys\n"
               "s=socket.socket();s.settimeout(3)\n"
               "try:\n s.connect(('1.1.1.1',443))\n"
               "except OSError as e:\n print(json.dumps({'blocked':True,'python':sys.version,'errno':e.errno}))\n"
               "else:\n raise SystemExit('Native egress unexpectedly available')\n"
               "finally:\n s.close()\n")
    result = run_process([str(python), "-I", "-B", "-X", "utf8", "-c", program],
                         budget=AudioBudget(timeout=15, max_log_bytes=65536), owned_tree=True)
    output = result.stdout.decode("utf-8") if isinstance(result.stdout, bytes) else result.stdout
    value = json.loads(output)
    require(value["blocked"] is True, "The explicit native egress observation failed.")
    return value


def run_child(args):
    from carr_library.audio import ffmpeg, music, runtime
    from carr_library.audio.model_manifest import LocalModelManifest
    from carr_library.audio.models import MusicCue
    from carr_library.runtime_settings import EngineProfileStore, profile_reference

    report = {"status": "IN_PROGRESS", "human_listening": "NOT_RUN", "long_form_generation": "NOT_RUN"}
    target = args.output / "consumer.json"
    try:
        report["installed_before"] = installed_identity(args)
        record, kit_before = kit_identity(args)
        report["kit_before"] = kit_before
        report["firewall"] = firewall_identity(args)
        verified_audio = runtime.verify_runtime(args.ffmpeg.parent)
        require(runtime.FFMPEG_VERSION == "9.1", "Use the existing reviewed FULL9.1 runtime.")
        require(args.ffmpeg.name == "ffmpeg.exe", "Use the explicit reviewed FFmpeg executable.")
        report["ffmpeg"] = {"version": runtime.FFMPEG_VERSION, "sha256": digest(args.ffmpeg),
                            "runtime_manifest_sha256": digest(args.ffmpeg.parent / "ffmpeg-runtime.json")}
        require(not os.path.lexists(args.moved), "The moved installation must be a new path.")
        original_manifest = args.installation / "local-model.json"
        original_bytes = original_manifest.read_bytes()
        manifest = LocalModelManifest.load(original_manifest, engine="musicgen")
        before_inventory = manifest.verify(require_complete=True)
        require(manifest.revision == MUSICGEN_REVISION
                and manifest.settings["source_revision"] == AUDIOCRAFT_REVISION
                and manifest.settings["python"] == "runtime/python.exe"
                and manifest.settings["device"] == "cpu"
                and manifest.settings["timeout_seconds"] == 600,
                "The owner setup changed the ordinary qualified runtime settings.")
        setup_receipt, setup_sha = read_json(args.installation / "owner-setup-receipt.json")
        require(setup_receipt["kit_manifest_sha256"] == kit_before["manifest_sha256"]
                and setup_receipt["runtime_source_lock_sha256"] == kit_before["source_lock_sha256"]
                and setup_receipt["assets"] == record["assets"]
                and setup_receipt["personal_noncommercial_accepted"] is True
                and setup_receipt["reviewed_runtime_and_checkpoint_accepted"] is True,
                "The completed owner setup does not bind this exact kit and six assets.")
        args.library.mkdir(exist_ok=False)
        store = EngineProfileStore(args.library)
        profile = store.register(original_manifest, name="MusicGen для збереженої сцени",
                                 expected_sha256=manifest.manifest_sha256, enabled=True)
        reference = profile_reference(profile)
        cue = MusicCue(engine="musicgen", model_manifest=reference, mood="bright", tempo=100, seed=107, gain=.18)
        saved_scene = args.library / "saved-music-cue.json"
        save(saved_scene, cue.to_dict())
        saved_bytes = saved_scene.read_bytes()
        report["registered_profile"] = asdict(profile)
        report["saved_reference"] = reference
        report["setup_receipt_sha256"] = setup_sha
        save(target, report)
        require(args.installation.parent.stat().st_dev == args.moved.parent.stat().st_dev,
                "Move the complete installation on the same local volume.")
        args.installation.rename(args.moved)
        require(not os.path.lexists(args.installation), "The original installation is still available.")
        moved_manifest = args.moved / "local-model.json"
        require(moved_manifest.read_bytes() == original_bytes, "Moving changed the manifest.")
        moved = store.relocate(profile, moved_manifest)
        require(moved.id == profile.id and moved.name == profile.name and moved.enabled is profile.enabled
                and moved.engine == profile.engine and moved.manifest_sha256 == profile.manifest_sha256
                and profile_reference(moved) == reference, "Relocation changed the saved profile identity.")
        reopened = EngineProfileStore(args.library)
        require(reopened.snapshot().profiles == (moved,) and saved_scene.read_bytes() == saved_bytes,
                "Relocation rewrote a saved scene or lost the registered profile.")
        retained_cue = MusicCue(**json.loads(saved_bytes))
        selected = reopened.music_manifest(retained_cue.model_manifest, retained_cue.engine)
        require(selected.path == moved_manifest and selected.manifest_sha256 == profile.manifest_sha256,
                "The old scene reference did not resolve the moved complete installation.")
        report["moved_profile"] = asdict(moved)
        report["manifest_sha256"] = selected.manifest_sha256
        report["inventory_before"] = before_inventory
        report["network_probes"] = {"core": network_probe(Path(sys.executable)),
                                    "model": network_probe(selected.asset(selected.settings["python"]))}
        require(report["network_probes"]["model"]["python"].startswith("3.11.9 "),
                "The moved physical runtime is not the reviewed Python3.11.9.")
        save(target, report)
        started = time.monotonic()
        result = music.render_music(args.output / "moved-musicgen.wav", engine=retained_cue.engine,
                                    manifest=selected, duration=2.0, mood=retained_cue.mood,
                                    tempo=retained_cue.tempo, seed=retained_cue.seed, gain=retained_cue.gain,
                                    sample_rate=48000, ffmpeg=args.ffmpeg, max_output_bytes=1024 * 1024,
                                    on_status=lambda message: print(message, flush=True))
        report["render_seconds"] = round(time.monotonic() - started, 3)
        peak = ffmpeg.measure_peak(result["path"])
        loudness = ffmpeg.measure_loudness(result["path"], ffmpeg=args.ffmpeg)
        require((peak["frames"], peak["sample_rate"], peak["channels"]) == (96000, 48000, 1)
                and 0 < peak["peak"] < 1 and peak["clipped"] is False,
                "The moved runtime did not produce exact nonzero unclipped two-second mono PCM16.")
        require(all(value is not None and math.isfinite(value) for key, value in loudness.items()
                    if key != "measurement") and loudness["true_peak_dbfs"] < 0,
                "The generated PCM does not have finite, unclipped measurements.")
        require(result["provenance"]["engine"] == "musicgen" and result["midi"] is None
                and digest(result["path"]) == result["provenance"]["sha256"],
                "The generated waveform and actual engine provenance disagree.")
        report["render"] = {"path": str(result["path"]), "sha256": digest(result["path"]),
                            "peak": peak, "loudness": loudness, "provenance": result["provenance"]}
        report["inventory_after"] = selected.verify(require_complete=True)
        require(report["inventory_after"] == before_inventory, "The moved runtime inventory changed.")
        require(saved_scene.read_bytes() == saved_bytes and reopened.snapshot().profiles == (moved,)
                and not os.path.lexists(args.installation), "The saved reference or moved runtime changed.")
        runtime.verify_runtime(args.ffmpeg.parent)
        _, report["kit_after"] = kit_identity(args)
        require(report["kit_after"] == kit_before, "The owner kit changed during consumption.")
        report["installed_after"] = installed_identity(args)
        require(report["installed_after"] == report["installed_before"],
                "The installed application or source changed during consumption.")
        report["status"] = "PASS"
        report["actual_moved_musicgen_inference"] = "PASS"
    except BaseException as error:
        report.update(status="FAIL", error_type=type(error).__name__, error=str(error))
        raise
    finally:
        save(target, report)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source-root", "qualification-root", "bundle", "kit", "installation", "moved",
                 "library", "output", "ffmpeg", "source-proof", "firewall-report"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    parser.add_argument("--source-proof-sha256", required=True)
    parser.add_argument("--child", action="store_true")
    args = parser.parse_args()
    for name in ("source_root", "qualification_root", "bundle", "kit", "ffmpeg", "source_proof", "firewall_report"):
        setattr(args, name, getattr(args, name).resolve(strict=True))
    for name in ("installation", "moved", "library", "output"):
        setattr(args, name, getattr(args, name).absolute())
    roots = (args.bundle, args.kit, args.installation, args.moved, args.library, args.output)
    require(all(left != right and not left.is_relative_to(right) and not right.is_relative_to(left)
                for index, left in enumerate(roots) for right in roots[index + 1:]),
            "Keep all prepared installations, library and evidence roots separate.")
    before = installed_identity(args)
    from carr_library.native_runtime import activate_bundled_runtime
    native = activate_bundled_runtime(bundle_root=args.bundle)
    require(native is not None, "The prepared CORE native runtime was not activated.")
    try:
        if args.child:
            require(args.output.is_dir(), "The supervisor must create its new evidence directory.")
            run_child(args)
            return 0
        from carr_library.audio.capture_process import start_owned_process, stop_owned_process
        args.output.mkdir(exist_ok=False)
        report = {"status": "IN_PROGRESS", "installed_before": before, "seconds_limit": OWNER_SECONDS,
                  "log_limit_bytes": LOG_BYTES, "model_worker_seconds": 600}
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
                        require(time.monotonic() - started < OWNER_SECONDS, "The owned integration deadline expired.")
                        require(os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size <= LOG_BYTES,
                                "The owned integration logs exceeded their byte budget.")
                        time.sleep(.25)
                    report["returncode"] = process.returncode
                finally:
                    if process is not None:
                        require(stop_owned_process(process), "The owned integration family did not settle.")
                require(os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size <= LOG_BYTES,
                        "The settled integration logs exceeded their byte budget.")
            child, _ = read_json(args.output / "consumer.json")
            require(report["returncode"] == 0 and child.get("status") == "PASS"
                    and child.get("actual_moved_musicgen_inference") == "PASS",
                    "The actual installed owner-kit consumer failed.")
            report["installed_after"] = installed_identity(args)
            require(report["installed_after"] == before, "The complete installed application changed.")
            report["consumer_sha256"] = digest(args.output / "consumer.json")
            report["stdout_sha256"] = digest(args.output / "stdout.log")
            report["stderr_sha256"] = digest(args.output / "stderr.log")
            report["status"] = "PASS"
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
