"""Exercise preserved dev4 with its explicit DLL companion through unchanged CORE.

Three unchanged selected profiles use Ukrainian, English and Russian; actual
post-PCM cancellation and recovery retain the existing ten-case qualification.
Only a separately verified private owner draft may retain the pack or evidence.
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

APP_COMMIT = "f07e394bbcdb731d62d7df84d6f918a5e4bef162"
APP_TREE = "f00a52ed397723c3234d51fd11d5e1a6d393b731"
SHARED_PATH = "carr-library/scripts/qualify_musicgen_owner_kit.py"
SHARED_BLOB = "0a23d0da3164cd93e60d0bc36744ccfdb3d6576d"
PREPARER_PATH = "carr-library/scripts/prepare_dev4_owner_pack.py"
OBSERVER_COMMIT = "99f6912092d55d31381a2c7fca9b6b6b4e27c008"
OBSERVER_TREE = "239d4fea02d62f610cc6f990435626900c96e893"
OBSERVER_PATH = "dordiai-voices/tools/research/resonance_adapter_qualification.py"
OBSERVER_BLOB = "6406deaf7ad1bc60be9cc5f9a17fbbb3cdf57744"
OWNER_SECONDS = 2400
LOG_BYTES = 32 * 1024**2
EXECUTION_MODE = "ORIGINAL_DEV4_WITH_DLL_DIRECTORY_COMPANION"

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



def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def tooling(args):
    require(git(args.qualification_root, "rev-parse", "HEAD").decode().strip() == args.qualification_commit,
            "The qualification checkout changed.")
    git(args.qualification_root, "diff", "--exit-code", "HEAD", "--")
    paths = (Path(__file__).resolve(strict=True).relative_to(args.qualification_root).as_posix(),
             SHARED_PATH, PREPARER_PATH, "carr-library/scripts/qualify_dev4_owner_pack.ps1",
             "carr-library/packaging/dev4_dll_directory_companion.py")
    records = {}
    for relative in paths:
        raw = (args.qualification_root / relative).read_bytes()
        require(raw == git(args.qualification_root, "show", args.qualification_commit + ":" + relative),
                "Qualification helper bytes changed.")
        records[relative] = hashlib.sha256(raw).hexdigest()
    require(blob((args.qualification_root / SHARED_PATH).read_bytes()) == SHARED_BLOB,
            "The exact current installed CORE verifier changed.")
    require(git(args.observer_root, "rev-parse", "HEAD").decode().strip() == OBSERVER_COMMIT
            and git(args.observer_root, "rev-parse", "HEAD^{tree}").decode().strip() == OBSERVER_TREE,
            "The unchanged original ten-case observer checkout changed.")
    git(args.observer_root, "diff", "--exit-code", "HEAD", "--")
    observer_path = args.observer_root / OBSERVER_PATH
    observer_raw = observer_path.read_bytes()
    require(blob(observer_raw) == OBSERVER_BLOB and observer_raw ==
            git(args.observer_root, "show", OBSERVER_COMMIT + ":" + OBSERVER_PATH),
            "The unchanged original observer bytes changed.")
    records["original_observer"] = hashlib.sha256(observer_raw).hexdigest()
    def load(name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        value = importlib.util.module_from_spec(spec)
        sys.modules[name] = value
        spec.loader.exec_module(value)
        return value
    shared = load("dev4_installed_core", args.qualification_root / SHARED_PATH)
    preparer = load("dev4_prepared_pack", args.qualification_root / PREPARER_PATH)
    observer = load("dev4_original_native_observer", observer_path)
    require((shared.APP_COMMIT, shared.APP_TREE, preparer.APP, preparer.TREE) ==
            (APP_COMMIT, APP_TREE, APP_COMMIT, APP_TREE), "Application identities differ.")
    return shared, preparer, observer, records


def prepared_identity(args, preparer):
    record, checksum = read_json(args.prepared)
    require(checksum == args.prepared_sha256
            and record.get("status") == "PACK_READY_FOR_INSTALLED_QUALIFICATION"
            and record.get("application") == {"commit": APP_COMMIT, "tree": APP_TREE}
            and record.get("qualification_commit") == args.qualification_commit
            and record.get("original_file_bytes_unchanged") is True
            and record.get("original_prepared_and_extracted_paths_absent") is True
            and record.get("model_overlay") == "NONE"
            and record.get("execution_mode") == EXECUTION_MODE
            and record.get("nvda_addon_launcher") == "NOT_RUN"
            and record.get("python_resource_version") == "3.14.5"
            and record["addon"]["original_files"] == 10220
            and record["addon"]["sha256"] == preparer.full.ADDON_SHA,
            "The original private pack preparation is not this exact candidate.")
    require(Path(record["moved"]["root"]).resolve(strict=True) == args.pack
            and Path(record["archive"]["path"]).resolve(strict=True) == args.archive
            and Path(record["moved"]["manifest"]).resolve(strict=True) == args.pack / preparer.MANIFEST,
            "The selected moved original pack differs.")
    deadline = time.monotonic() + 300
    expected = record["files"]
    require(preparer.inventory(args.pack, deadline) == expected,
            "The complete moved pack differs from the builder receipt.")
    observed = preparer.verify_archive(args.archive, expected, deadline)
    require(observed == (record["archive"]["sha256"], record["archive"]["bytes"]),
            "The retained archive changed.")
    require(all(expected[name] == value for name, value in record["original_files"].items())
            and len(record["original_files"]) == 10220
            and len(expected) == 10225
            and sha(args.pack / preparer.MANIFEST) == record["moved"]["manifest_sha256"],
            "An original byte, guide, provenance or manifest changed.")
    compatibility = record.get("runtime_compatibility")
    manifest, manifest_sha = read_json(args.pack / preparer.MANIFEST)
    public_source = args.qualification_root / preparer.COMPANION
    require(type(compatibility) is dict and compatibility.get("execution_mode") == EXECUTION_MODE
            and compatibility.get("status") == "EXACT_ADDITIONAL_COMPANION_BOUND"
            and compatibility.get("source_git_blob") == preparer.COMPANION_BLOB
            and compatibility.get("verification") == "GetDllDirectoryW_buffer_value"
            and compatibility.get("settings_changed") == ["worker"]
            and compatibility.get("original_file_bytes_unchanged") is True
            and compatibility.get("model_weights_changed") is False
            and blob(public_source.read_bytes()) == preparer.COMPANION_BLOB
            and compatibility.get("source_sha256") == sha(public_source)
            and compatibility.get("added_worker") == manifest["settings"]["worker"]
            and manifest_sha == record["moved"]["manifest_sha256"],
            "The explicit dev4 compatibility execution is not the reviewed companion.")
    original_worker = preparer.checked_name(compatibility["original_worker"])
    added_worker = preparer.checked_name(compatibility["added_worker"])
    require(Path(original_worker).name == "nvda_worker.py"
            and Path(added_worker) == Path(original_worker).with_name("resonance_dev4_worker.py")
            and expected[added_worker] == {"bytes":compatibility["source_bytes"],
                                          "sha256":compatibility["source_sha256"]}
            and sha(args.pack / added_worker) == sha(public_source),
            "The added worker did not preserve the original worker directory.")
    pins = {Path(original_worker).with_name(name).as_posix():pin
            for name,pin in preparer.ORIGINAL_BOOTSTRAP_SOURCES.items()}
    require(compatibility.get("original_source_pins") == pins
            and all(record["original_files"].get(name) == pin for name,pin in pins.items())
            and all(manifest["files"].get(name) == pin["sha256"] for name,pin in pins.items()),
            "An original worker or bootstrap source is not the hash-bound preserved input.")
    require(not os.path.lexists(args.pack.parent / "prepared-original")
            and not os.path.lexists(args.pack.parent / "extracted-companion"),
            "Original staging or old extraction remains.")
    return record, {"prepared_sha256":checksum, "archive_sha256":observed[0],
        "archive_bytes":observed[1], "manifest_sha256":record["moved"]["manifest_sha256"],
        "original_files":10220, "ready_files":len(expected),
        "execution_mode":EXECUTION_MODE, "companion_sha256":compatibility["source_sha256"]}


def firewall_identity(args, prepared):
    paths = [args.bundle / relative for relative in
        ("runtime/python.exe", "runtime/pythonw.exe", ".venv/Scripts/python.exe", ".venv/Scripts/pythonw.exe")]
    executables = sorted(name for name in prepared["files"] if name.lower().endswith(".exe"))
    require(1 <= len(executables) <= 256, "The native executable inventory exceeds its bound.")
    for folder in ("prepared-original", "extracted-companion", "moved-companion"):
        paths.extend(args.pack.parent / folder / name for name in executables)
    paths.append(Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe")
    expected = {os.path.normcase(os.path.abspath(path)) for path in paths}
    value, checksum = read_json(args.firewall_report)
    observed = {os.path.normcase(os.path.abspath(path)) for path in value.get("programs", ())}
    require(value.get("status") == "APPLIED" and observed == expected
            and value.get("directions") == ["Inbound", "Outbound"]
            and set(value.get("profiles_enabled", ())) == {"Domain", "Private", "Public"}
            and value.get("active_rule_count") == 2 * len(expected),
            "Every CORE and original/extracted/moved executable requires native egress denial.")
    return {"sha256":checksum, "programs":sorted(expected), "active_rule_count":2*len(expected)}


def install_private_worker_stderr(observer, result, path, sink):
    """Retain only already-settled native stderr in the supervisor's private file."""
    expected = Path(path).lstat()
    opened = os.fstat(sink.fileno())
    require(stat.S_ISREG(expected.st_mode) and stat.S_ISREG(opened.st_mode)
            and expected.st_nlink == opened.st_nlink == 1
            and (expected.st_dev,expected.st_ino) == (opened.st_dev,opened.st_ino),
            "Native diagnostics require the exact private supervisor stderr file.")
    original = observer.worker_diagnostic
    captures = []
    result["private_worker_stderr"] = captures

    def capture(process, stream, phase_name, before_state, before_exit):
        record = original(process,stream,phase_name,before_state,before_exit)
        if (record.get("status") != "OBSERVED" or record.get("family_settled") is not True
                or getattr(process,"_carr_family_quiescent",False) is not True
                or process.poll() is None):
            return record
        if record["tail_bytes"] == 0:
            captures.append({"status":"EMPTY","bytes":0,"sha256":record["tail_sha256"]})
            return record
        try:
            require(len(captures) < 32 and type(record["tail_bytes"]) is int
                    and 0 < record["tail_bytes"] <= 65536, "Private native diagnostic bound.")
            info = os.fstat(stream.fileno())
            require(stat.S_ISREG(info.st_mode) and info.st_size == record["stderr_bytes"],
                    "The settled native diagnostic changed.")
            position = stream.tell()
            try:
                stream.seek(info.st_size-record["tail_bytes"])
                raw = stream.read(record["tail_bytes"])
            finally:
                stream.seek(position)
            require(type(raw) is bytes and len(raw) == record["tail_bytes"]
                    and hashlib.sha256(raw).hexdigest() == record["tail_sha256"]
                    and os.fstat(stream.fileno()).st_size == info.st_size,
                    "The private native tail differs from the unchanged observer.")
            current = os.fstat(sink.fileno())
            require((current.st_dev,current.st_ino) == (opened.st_dev,opened.st_ino),
                    "The private native diagnostic destination changed.")
            payload = b"\nPRIVATE_SETTLED_NATIVE_STDERR_BEGIN\n"+raw+b"\nPRIVATE_SETTLED_NATIVE_STDERR_END\n"
            require(sink.write(payload) == len(payload), "The private native tail was incomplete.")
            sink.flush()
            captures.append({"status":"RETAINED","bytes":len(raw),"sha256":record["tail_sha256"]})
        except Exception:
            # Observation must not replace the actual synthesis or cleanup verdict.
            captures.append({"status":"FAIL","code":"PRIVATE_CAPTURE_FAILED"})
        return record

    observer.worker_diagnostic = capture
    def restore():
        selected = observer.worker_diagnostic
        observer.worker_diagnostic = original
        require(selected is capture, "The private native diagnostic observer changed.")
    return restore


def run_child(args, shared, preparer, observer, helpers):
    result = {"status":"IN_PROGRESS", "phase":"installed_identity",
        "worker_diagnostics":[], "observed_chunks":0, "completed_cases":0,
        "minimum_frames":0, "maximum_frames":0, "selected_profiles":0,
        "human_listening":"NOT_RUN", "full_catalogue_quality":"NOT_CLAIMED",
        "original_dev4_assets_only":True, "model_overlay":"NONE", "nvda_addon_launcher":"NOT_RUN",
        "execution_mode":EXECUTION_MODE}
    target = args.output / "consumer.json"
    processes, hooks = [], None
    try:
        result["installed_before"] = shared.installed_identity(args)
        prepared, result["delivery_before"] = prepared_identity(args, preparer)
        result["runtime_compatibility"] = prepared["runtime_compatibility"]
        result["firewall"] = firewall_identity(args, prepared)
        observer.negative_egress(read_json(args.network_control)[0], observer.host_image())
        result["outbound_negative_control"] = True
        from carr_library.application import LibraryApp
        from carr_library.audio import engines
        from carr_library.audio.capture_process import stop_owned_process
        from carr_library.audio.model_manifest import LocalModelManifest
        from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry
        manifest = LocalModelManifest.load(args.pack / preparer.MANIFEST, engine="dordiai-voices",
            expected_sha256=prepared["moved"]["manifest_sha256"])
        manifest.verify(require_complete=True, require_unlinked=True)
        result["network_probes"] = {"core":shared.network_probe(Path(sys.executable)),
            "original_python":shared.network_probe(manifest.asset(manifest.settings["python"]))}
        require(result["network_probes"]["original_python"]["python"].startswith("3.14.5 "),
                "The original native Python is not the metadata-admitted version.")
        observed = dict(cancel=False, cancel_at=None, chunks=0)
        def renderer(row, request, raw):
            observer.selected_renderer(row, request)
            require(type(raw) is bytes and bool(raw) and len(raw) % 2 == 0,
                    "The observed accepted PCM geometry differs.")
            observed["chunks"] += 1
            result["observed_chunks"] += 1
            if observed["cancel"]:
                observed["cancel_at"] = time.monotonic()
                observed["cancel"] = False
        restore_private = install_private_worker_stderr(observer,result,args.output / "stderr.log",sys.stderr.buffer)
        hooks = None, None, restore_private
        restore_workers = observer.install_worker_observer(engines, result, processes)
        hooks = restore_workers, None, restore_private
        restore_trace = observer.install_pcm_observer(engines.DordiaiVoicesEngine._stream, renderer)
        hooks = restore_workers, restore_trace, restore_private
        result["phase"] = "registration"
        LibraryApp(args.library)
        store = EngineProfileStore(args.library)
        profile = store.register(manifest.path, name="Локальні голоси Dordiai",
                                 expected_sha256=manifest.manifest_sha256)
        require(EngineProfileStore(args.library).snapshot().profile(profile.id) == profile,
                "The selected original profile did not reopen.")
        result["registered_profile_reopened"] = True
        result["saved_profile"] = asdict(profile)
        registry = configured_voice_registry(args.library)
        engine = registry.engines["local-" + profile.id]
        result["phase"] = "discovery"
        voices = engine.voices()
        # These exclusions are the original owner contract, unchanged.
        blocked = {"kostia", "inna", "dina", "vira", "innesa", "veronika_classmate", "anatolii", "veronika"}
        require(all(voice.id.split(":", 1)[1] not in blocked for voice in voices),
                "An excluded original profile became active.")
        candidates = sorted((voice for voice in voices
            if voice.available and {"uk", "en", "ru"} <= set(voice.languages)), key=lambda row:row.id)
        require(len(candidates) >= 3, "The original complete three-language selection is unavailable.")
        selected = candidates[:3]
        result["selected_profiles"] = 3
        outputs = args.output / "audio"
        outputs.mkdir()
        result["phase"] = "synthesis"
        for voice in selected:
            for language in ("uk", "en", "ru"):
                output = outputs / ("case-" + str(result["completed_cases"] + 1) + ".wav")
                before = observed["chunks"]
                engine.synthesize(observer.TEXT[language], output, voice=voice.id, language=language)
                require(observed["chunks"] > before, "No accepted native PCM was observed.")
                frames = observer.pcm_measure(output)
                result["completed_cases"] += 1
                result["minimum_frames"] = frames if not result["minimum_frames"] else min(result["minimum_frames"],frames)
                result["maximum_frames"] = max(result["maximum_frames"],frames)
                require(all(process.poll() is not None and getattr(process,"_carr_family_quiescent",False)
                    for process in processes), "An owned native family remains live.")
                save(target,result)
        result["phase"] = "cancellation"
        cancelled_output = outputs / "cancelled.wav"
        observed.update(cancel=True,cancel_at=None)
        before = observed["chunks"]
        try:
            engine.synthesize(observer.TEXT["uk"]*5, cancelled_output, voice=selected[0].id, language="uk",
                              cancelled=lambda:observed["cancel_at"] is not None)
        except InterruptedError:
            require(observed["chunks"] > before and observed["cancel_at"] is not None,
                    "Cancellation did not occur after accepted native PCM.")
        else:
            raise ValueError("Actual cancellation did not interrupt the original worker.")
        require(time.monotonic()-observed["cancel_at"] <= 15 and not cancelled_output.exists(),
                "Cancelled output or an unsettled cancellation remains.")
        result.update(cancellation_after_pcm=True,cancelled_output_absent=True)
        require(all(process.poll() is not None and getattr(process,"_carr_family_quiescent",False)
            for process in processes), "A cancelled owned native family remains live.")
        observer.native_processes_absent(args.pack)
        observed.update(cancel=False,cancel_at=None)
        result["phase"] = "recovery"
        output = outputs / "recovery.wav"
        before = observed["chunks"]
        engine.synthesize(observer.TEXT["uk"], output, voice=selected[0].id, language="uk")
        require(observed["chunks"] > before, "Recovery produced no accepted native PCM.")
        frames = observer.pcm_measure(output)
        result["completed_cases"] += 1
        result["minimum_frames"] = min(result["minimum_frames"],frames)
        result["maximum_frames"] = max(result["maximum_frames"],frames)
        result["recovery"] = True
        result["phase"] = "final_identity"
        _, result["delivery_after"] = prepared_identity(args,preparer)
        require(result["delivery_after"] == result["delivery_before"], "The complete original pack changed.")
        result["installed_after"] = shared.installed_identity(args)
        require(result["installed_before"] == result["installed_after"], "The installed CORE changed.")
        manifest.verify(require_complete=True,require_unlinked=True)
        require(EngineProfileStore(args.library).snapshot().profile(profile.id) == profile,
                "The persisted original profile changed.")
        require(all(process.poll() is not None and getattr(process,"_carr_family_quiescent",False)
            for process in processes), "An owned native family remains after recovery.")
        observer.native_processes_absent(args.pack)
        _, _, _, after = tooling(args)
        require(after == helpers, "The exact qualification tooling changed.")
        result["loaded_origins"] = loaded_origins(args.bundle)
        require(result["completed_cases"] == 10 and result["selected_profiles"] == 3,
                "The unchanged complete native matrix did not finish.")
        result.update(worker_processes=len(processes), owned_processes_settled=True,
            complete_runtime_identity=True,phase="complete",status="PASS",
            actual_dev4_compatibility_execution="PASS")
    except BaseException as error:
        result.update(status="FAIL",error_type=type(error).__name__,error=str(error))
        raise
    finally:
        try:
            if hooks is not None:
                try:
                    if hooks[1] is not None:
                        hooks[1]()
                finally:
                    try:
                        if hooks[0] is not None:
                            hooks[0]()
                    finally:
                        hooks[2]()
            if processes:
                from carr_library.audio.capture_process import stop_owned_process
                for process in processes:
                    require(stop_owned_process(process), "The final owned family did not settle.")
        except BaseException as error:
            result.update(status="FAIL",owned_processes_settled=False,error_type=type(error).__name__,error=str(error))
            raise
        finally:
            save(target,result)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source-root", "qualification-root", "bundle", "pack", "archive", "prepared",
                 "observer-root", "network-control", "library", "output", "source-proof", "firewall-report"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("qualification-commit", "source-proof-sha256", "prepared-sha256"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--child", action="store_true")
    args = parser.parse_args()
    for name in ("source_root", "qualification_root", "bundle", "pack", "archive", "prepared",
                 "observer_root", "network_control", "source_proof", "firewall_report", "library", "output"):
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
                 "observer_root", "network_control", "source_proof", "firewall_report"):
        setattr(args, name, getattr(args, name).resolve(strict=True))
    for name in ("library", "output"):
        setattr(args, name, getattr(args, name).absolute())
    shared, preparer, observer, helpers = tooling(args)
    for name in ("source_root", "qualification_root", "bundle", "pack", "archive", "prepared",
                 "observer_root", "network_control", "source_proof", "firewall_report", "library", "output"):
        preparer.local(getattr(args, name), exists=name not in {"library", "output"})
    roots = (args.bundle, args.pack, args.observer_root, args.library, args.output)
    require(all(left != right and not left.is_relative_to(right) and not right.is_relative_to(left)
                for index, left in enumerate(roots) for right in roots[index + 1:]),
            "Keep selected runtime, observer, library and output roots separate.")
    before = shared.installed_identity(args)
    from carr_library.native_runtime import activate_bundled_runtime
    native = activate_bundled_runtime(bundle_root=args.bundle)
    require(native is not None, "The sealed CORE native supplement was not activated.")
    try:
        if args.child:
            require(args.output.is_dir(), "The supervisor must create its new evidence directory.")
            run_child(args, shared, preparer, observer, helpers)
            return 0
        from carr_library.audio.capture_process import start_owned_process, stop_owned_process
        args.output.mkdir(exist_ok=False)
        report = {"status": "IN_PROGRESS", "installed_before": before,
                  "seconds_limit": OWNER_SECONDS, "log_limit_bytes": LOG_BYTES,
                  "complete_native_matrix_cases": 10, "execution_mode":EXECUTION_MODE}
        process, started = None, time.monotonic()
        try:
            with (args.output / "stdout.log").open("xb", buffering=0) as stdout, (
                    args.output / "stderr.log").open("xb", buffering=0) as stderr:
                try:
                    process = start_owned_process([sys.executable, "-I", "-B", "-X", "utf8",
                        str(Path(__file__).resolve(strict=True)), *sys.argv[1:], "--child"],
                        cwd=str(args.output), stdout=stdout, stderr=stderr)
                    while process.poll() is None:
                        require(time.monotonic() - started < OWNER_SECONDS, "The owned original dev4 integration deadline expired.")
                        require(os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size <= LOG_BYTES,
                                "The owned original dev4 integration logs exceeded their byte budget.")
                        time.sleep(.25)
                    report["returncode"] = process.returncode
                finally:
                    if process is not None:
                        require(stop_owned_process(process), "The owned original dev4 family did not settle.")
                require(os.fstat(stdout.fileno()).st_size + os.fstat(stderr.fileno()).st_size <= LOG_BYTES,
                        "The settled original dev4 integration logs exceeded their byte budget.")
            child, _ = read_json(args.output / "consumer.json")
            require(report["returncode"] == 0 and child.get("status") == "PASS"
                    and child.get("actual_dev4_compatibility_execution") == "PASS"
                    and child.get("completed_cases") == 10
                    and child.get("execution_mode") == EXECUTION_MODE,
                    "The actual installed dev4 compatibility consumer failed.")
            report["installed_after"] = shared.installed_identity(args)
            require(report["installed_after"] == before, "The installed CORE changed.")
            _, _, _, after_helpers = tooling(args)
            require(after_helpers == helpers, "The committed original dev4 qualification tooling changed.")
            report.update(status="PASS", consumer_sha256=sha(args.output / "consumer.json"),
                          stdout_sha256=sha(args.output / "stdout.log"), stderr_sha256=sha(args.output / "stderr.log"),
                          helpers=helpers, actual_dev4_compatibility_execution="PASS", completed_cases=10,
                          runtime_compatibility=child["runtime_compatibility"])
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
