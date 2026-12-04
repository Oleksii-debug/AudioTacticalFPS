"""Fixed public source-Msvc MusicGen preparation and continuation carrier.

The original SDK builder, model setup, worker and 3600-second worker limits remain
unchanged. The final installed core is received by the original public archive
verifier; no second application build or model/runtime/audio upload is made.
"""
from __future__ import annotations
import argparse
from contextlib import ExitStack
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tarfile
from types import SimpleNamespace

PRODUCT = "14003785610c18b625a24cdd12f6ce65115f8159"
PRODUCT_TREE = "bb836a361fb1afee0854ca05186c9cfb8a31fb56"
HELPER_BLOB = "f1536cccbe0a5aba87ef6bd64cca673f82f88009"
RECEIVER_BLOB = "a630beaca662425033a67902b4347205682a30ba"
PYTHON_SHA = "f31751f4a8483f5ac7cd77ad83f8dfb80d9f2a7245bff1585e27516c777fb46f"
PINS = {
    "scripts/prepare_musicgen_windows_runtime.py": "80dfea28d6b38324f2b93090ec6f95e20326a032",
    "scripts/musicgen_qualification.py": "cb0daea3d373dcbfd843b598145cfb97ff93946c",
    "scripts/build_ffmpeg6_msvc_sdk.py": "cb86df9254a7227f9f3792cbd2a8bdbadeccd58f",
    "scripts/check_ffmpeg6_msvc_sdk.py": "07735d09ff6d972c4fca33d4589a03e649f921e1",
    "scripts/ffmpeg6-msvc-source.json": "575d4bb17d562133118c242a238224fb3ec0ec31",
    "scripts/musicgen-windows-build.json": "a463c9b78ea9a73d3ed6496bc87a11c96839076a",
    "scripts/repack_audiocraft_inference.py": "9fef9adeac70489749ab95714f3e743923cc4204",
    "packaging/setup_musicgen_models.py": "4cf8932531fab87f0cd7cd00450e3da230f59373",
    "packaging/musicgen-setup/source-lock.json": "a18621cfc5131be99e3a30d8e7ffcc3f72386420",
    "packaging/musicgen-setup/native-acquisitions.json": "75aa639241c08507c93daf448477364563c91c0b",
    "packaging/prepare_ffmpeg_runtime.py": "d8b2fbef5defb741a12f553bd5555e0bdbd94bd8",
    "packaging/windows-python.json": "3945fc762a831fcf59c66a5f8afe88f7fef6c97a",
}
PHASES = ("prepare-audio", "prepare-code", "audit", "install", "models", "first", "resume", "finalize")
SCHEMA = "resonance.musicgen-continuation-carrier/1"
SOCKET = """import json,socket
s=socket.socket();s.settimeout(3)
try:
 try:s.connect(('1.1.1.1',443))
 except OSError as e:
  assert type(getattr(e,'winerror',None)) is int and e.winerror==10013,repr(e)
  print(json.dumps({'external_socket':'DENIED','winerror':e.winerror,'errno':e.errno},sort_keys=True))
 else:raise RuntimeError('External socket unexpectedly connected.')
finally:s.close()
"""


def require(value, message):
    if not value:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load_observer(path):
    path = Path(path).resolve(strict=True)
    raw = path.read_bytes()
    require(len(raw) <= 128 * 1024 and
            hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() == HELPER_BLOB,
            "The original continuation observer changed.")
    spec = importlib.util.spec_from_file_location("_original_musicgen_continuation", path)
    require(spec is not None and spec.loader is not None, "Cannot describe the exact observer.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    exec(compile(raw, str(path), "exec", dont_inherit=True), module.__dict__)
    require((module.PRODUCT, module.PRODUCT_TREE) == (PRODUCT, PRODUCT_TREE), "Source identities differ.")
    return module, raw


def write_raw(path, raw):
    require(type(raw) is bytes and len(raw) <= 16 * 1024**2, "Original diagnostic bytes exceeded their bound.")
    with path.open("xb", buffering=0) as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return {"path": path.name, "bytes": len(raw), "sha256": sha(raw)}


def owned(command, name, work, report, *, timeout, expected=0):
    """Original owned runner; preserve first error if recording also fails."""
    from carr_library.audio.capture_process import run_process, wait_for_cleanup
    from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending
    row = {"name": name, "argv": list(map(str, command)), "timeout_seconds": timeout,
           "expected_exit": expected, "status": "FAIL"}
    report.setdefault("commands", []).append(row)
    result, primary = None, None
    try:
        result = run_process(row["argv"], cwd=work, env=os.environ.copy(),
            budget=AudioBudget(timeout=timeout, max_log_bytes=16 * 1024**2),
            owned_tree=True, allow_failure=True)
        row.update(returncode=result.returncode, elapsed_seconds=result.elapsed, family_quiescent=True)
        require(result.returncode == expected and result.stopped is False,
                "The original command returned a different exit: " + name)
        row["status"] = "PASS"
    except BaseException as error:
        primary = error
        row["error"] = type(error).__name__ + ": " + str(error)
        if isinstance(error, AudioCleanupPending):
            # Original synchronous boundary retains these scopes until the family settles.
            try:
                wait_for_cleanup(error)
            except BaseException as cleanup:
                primary.add_note("Original pending cleanup also reported: " + str(cleanup)[:1024])
                if not error.cleanup_owner.quiescent_event.is_set():
                    raise
            row["family_quiescent"] = error.cleanup_owner.quiescent_event.is_set()
    finally:
        if result is not None:
            for stream_name in ("stdout", "stderr"):
                try:
                    row[stream_name] = write_raw(work / "evidence" / (name + "." + stream_name),
                                                getattr(result, stream_name))
                except BaseException as error:
                    row["status"] = "FAIL"
                    if primary is None:
                        primary = error
                    else:
                        primary.add_note("Original stream retention also failed: " + str(error)[:1024])
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return result


def held_hash(stream, size):
    stream.seek(0, os.SEEK_END)
    os.lseek(stream.fileno(), 0, os.SEEK_SET)
    value, count = hashlib.sha256(), 0
    try:
        while block := os.read(stream.fileno(), min(1024**2, size - count + 1)):
            count += len(block)
            require(count <= size, "A held original input grew.")
            value.update(block)
        require(count == size, "A held original input was truncated.")
        return value.hexdigest()
    finally:
        stream.seek(0, os.SEEK_END)
        stream.seek(0)


def hold(stack, path, expected, observer, rows):
    from carr_library.audio.jobs import verified_reader
    observer.directory(path.parent)
    stream = stack.enter_context(verified_reader(path))
    require(os.fstat(stream.fileno()).st_size == expected["bytes"]
            and held_hash(stream, expected["bytes"]) == expected["sha256"],
            "A held original execution input differs: " + path.name)
    rows.append((stream, dict(expected)))
    return stream


def stock_python(stack, work, observer, rows):
    archive = work / "runtime-build/archives/python.tar.gz"
    identity = observer.fingerprint(archive, 512 * 1024**2)
    require(identity["sha256"] == PYTHON_SHA, "The original pinned whole Python archive differs.")
    held = hold(stack, archive, identity, observer, rows)
    selected = {}
    with tarfile.open(fileobj=held, mode="r:gz") as original:
        for role, name in (("base", "python/python.exe"),
                           ("venv_redirector", "python/Lib/venv/scripts/nt/python.exe")):
            members = [row for row in original.getmembers() if row.name == name]
            require(len(members) == 1 and members[0].isfile() and 0 < members[0].size <= 16 * 1024**2,
                    "The fixed archive has no unique ordinary interpreter image.")
            with original.extractfile(members[0]) as stream:
                raw = stream.read(16 * 1024**2 + 1)
            require(len(raw) == members[0].size, "The original interpreter member is incomplete.")
            selected[role] = {"bytes": len(raw), "sha256": sha(raw)}
    expected = {**selected["base"], "venv_redirector": selected["venv_redirector"]}
    hold(stack, work / "code-companion/code/runtime/python.exe", expected, observer, rows)
    return expected



def admitted_venv_configuration(stack, bundle, observer, rows):
    """Bind the original CPython 3.11.18 redirector to this received base."""
    runtime = observer.directory(bundle / "runtime")
    environment = observer.directory(bundle / ".venv")
    base = (runtime / "python.exe").resolve(strict=True)
    path = environment / "pyvenv.cfg"
    raw, identity = observer.snapshot(path, 8192)
    lines = raw.decode("utf-8").splitlines()
    expected = {
        "home": str(runtime),
        "include-system-site-packages": "false",
        "version": "3.11.18",
        "executable": str(base),
        "command": str(base) + " -m venv --without-pip " + str(environment),
    }
    values = {}
    require(len(lines) == len(expected), "The original venv configuration field count differs.")
    for line in lines:
        key, separator, value = line.partition(" = ")
        require(separator == " = " and key not in values and key in expected,
                "The original venv configuration has duplicate or unknown fields.")
        values[key] = value
    require(values == expected, "The stock venv redirector points outside the admitted received runtime.")
    held = hold(stack, path, identity, observer, rows)
    require(held.read(len(raw) + 1) == raw, "The held original venv configuration changed.")
    return identity


def receipt(observer, work, phase):
    raw, identity = observer.snapshot(work / "evidence" / ("carrier-" + phase + ".json"), 8 * 1024**2)
    value = observer.decode(raw)
    require(value.get("schema") == SCHEMA and value.get("status") == "PASS" and value.get("phase") == phase
            and value.get("source_commit") == PRODUCT and value.get("source_tree") == PRODUCT_TREE
            and value.get("workflow_commit") == os.environ["GITHUB_SHA"]
            and value.get("run_id") == os.environ["GITHUB_RUN_ID"]
            and value.get("run_attempt") == os.environ["GITHUB_RUN_ATTEMPT"],
            "An original phase failed or belongs to another operation.")
    return value, identity


def fixed_programs(work, phase):
    control = Path(sys.executable).resolve(strict=True)
    programs = [control, control.with_name("pythonw.exe"),
                work / "code-companion/code/runtime/python.exe",
                work / "code-companion/code/runtime/pythonw.exe"]
    programs += [work / "audio-bin" / name for name in ("ffmpeg.exe", "ffplay.exe", "ffprobe.exe")]
    if phase != "audit":
        bundle = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True) / "resonance-canonical-receiver/received/Universal-Research-Library"
        programs += [bundle / "runtime" / name for name in ("python.exe", "pythonw.exe")]
        programs += [bundle / ".venv/Scripts" / name for name in ("python.exe", "pythonw.exe")]
    if phase in ("first", "resume"):
        programs += [work / "prepared-musicgen/runtime" / name for name in ("python.exe", "pythonw.exe")]
    return list(map(str, programs))


def policy_before(args, observer):
    expected = args.work / "evidence" / ("firewall-" + args.phase + "-before.json")
    require(args.policy_before == expected and re.fullmatch(r"[0-9a-f]{64}", args.policy_sha256 or ""),
            "The exact preceding OS policy record is required.")
    raw, row = observer.snapshot(expected)
    require(row["sha256"] == args.policy_sha256, "The independently bound policy bytes changed.")
    value = observer.decode(raw)
    require(value.get("schema") == "resonance.musicgen-continuation-firewall/1"
            and value.get("status") == "ENFORCED_BEFORE" and value.get("phase") == args.phase
            and value.get("source_commit") == PRODUCT and value.get("source_tree") == PRODUCT_TREE
            and value.get("workflow_commit") == os.environ["GITHUB_SHA"]
            and value.get("run_id") == os.environ["GITHUB_RUN_ID"]
            and value.get("run_attempt") == os.environ["GITHUB_RUN_ATTEMPT"]
            and value.get("work") == str(args.work)
            and value.get("programs") == fixed_programs(args.work, args.phase),
            "The actual policy is not the exact same phase and program set.")
    return row



def admitted_core(args, observer):
    """Consume the original same-run receiver plan and complete archive admission."""
    require(re.fullmatch(r"[0-9a-f]{64}", args.core_plan_sha256 or ""),
            "The independently captured original core-plan hash is required.")
    root = observer.directory(Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
                              / "resonance-canonical-receiver")
    path = Path(args.helper).resolve(strict=True).with_name("receive_canonical_core.py")
    receiver = observer.load_script("_musicgen_original_core_receiver", path, RECEIVER_BLOB)
    require((receiver.SOURCE_COMMIT, receiver.SOURCE_TREE) == (PRODUCT, PRODUCT_TREE),
            "The public core receiver belongs to another final source.")
    selected = SimpleNamespace(product=args.product, work=root,
        plan=root / "native-core-plan.json", plan_sha256=args.core_plan_sha256)
    control, publisher, plan, before, manifest_raw = receiver.read_plan(selected)
    return receiver, selected, plan, before, manifest_raw


def installed_command(args, bundle, manifest_sha256, phase):
    return [bundle / ".venv/Scripts/python.exe", "-I", "-B", "-X", "utf8",
        args.helper, phase, "--product", args.product, "--work", args.work,
        "--code-sha256", args.code_sha256, "--ffmpeg", args.work / "audio-bin/ffmpeg.exe",
        "--bundle", bundle, "--bundle-manifest-sha256", manifest_sha256]


def installed_receipt(observer, work, phase, bundle, manifest_sha256):
    raw, row = observer.snapshot(work / "evidence" / ("continuation-" + phase + "-installed.json"),
                                 8 * 1024**2)
    result = observer.decode(raw)
    require(result.get("schema") == observer.INSTALLED_SCHEMA and result.get("status") == "PASS"
            and result.get("phase") == phase and result.get("source_commit") == PRODUCT
            and result.get("source_tree") == PRODUCT_TREE and result.get("bundle") == str(bundle)
            and result.get("bundle_manifest_sha256") == manifest_sha256
            and result.get("workflow_commit") == os.environ["GITHUB_SHA"]
            and result.get("run_id") == os.environ["GITHUB_RUN_ID"]
            and result.get("run_attempt") == os.environ["GITHUB_RUN_ATTEMPT"]
            and result.get("installed_entrypoint_returned") is True and result.get("held_verifier_exited") is True
            and result.get("returncode") == (130 if phase == "first" else 0)
            and result.get("installed_before") == result.get("installed_after")
            and result.get("installed_before", {}).get("python_files") == 480,
            "The actual installed application phase did not close its complete identity.")
    if phase in ("first", "resume"):
        original_raw, original_id = observer.snapshot(
            work / "evidence" / ("continuation-" + phase + ".json"), 8 * 1024**2)
        require(result.get("original_continuation_receipt") == original_id,
                "The installed envelope no longer binds the original continuation receipt.")
        original = observer.decode(original_raw)
        require(original.get("execution_context") == "INSTALLED_FINAL_CORE",
                "A source-only continuation receipt cannot qualify the installed application.")
    return row



def sockets(args, observer, report, suffix, code_python, model_python, bundle=None):
    roles = [("control", Path(sys.executable).resolve(strict=True)), ("code", code_python)]
    if bundle is not None:
        roles.append(("received-base", bundle / "runtime/python.exe"))
        if args.phase != "install" or suffix == "after":
            roles.append(("received-installed", bundle / ".venv/Scripts/python.exe"))
    if model_python is not None:
        roles.append(("model", model_python))
    rows = []
    for role, python in roles:
        result = owned([python, "-I", "-B", "-X", "utf8", "-c", SOCKET],
            "socket-" + args.phase + "-" + role + "-" + suffix, args.work, report, timeout=15)
        value = observer.decode(result.stdout)
        require(value.get("external_socket") == "DENIED" and type(value.get("winerror")) is int
                and value["winerror"] == 10013, "Actual Windows access denial was not observed.")
        rows.append({"role": role, "program": str(python), **value})
    report["external_sockets_" + suffix] = rows


def execute(args):
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 9)
            and sys.flags.isolated and sys.dont_write_bytecode
            and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
            "Use the original isolated ordinary Windows controller.")
    observer, helper_raw = load_observer(args.helper)
    product, work = observer.directory(args.product), observer.directory(args.work)
    expected_work = observer.directory(Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)) / (
        "resonance-musicgen-continuation-" + os.environ["GITHUB_RUN_ID"] + "-" + os.environ["GITHUB_RUN_ATTEMPT"])
    require(work == expected_work, "The fixed work path belongs to another run.")
    args.work = work
    evidence = observer.directory(work / "evidence")
    source = product / "carr-library"
    before = observer.source_snapshot(product)
    for relative, pin in PINS.items():
        require(observer.blob(observer.snapshot(source / relative)[0]) == pin,
                "An original public source recipe changed: " + relative)
    sys.path.insert(0, str(source / "src"))
    from carr_library.audio import model_manifest, runtime
    preparer = observer.load_script("_original_musicgen_preparer", source / "scripts/prepare_musicgen_windows_runtime.py",
                                   PINS["scripts/prepare_musicgen_windows_runtime.py"])
    report = {"schema": SCHEMA, "status": "FAIL", "phase": args.phase, "source_commit": PRODUCT,
              "source_tree": PRODUCT_TREE, "workflow_commit": os.environ["GITHUB_SHA"],
              "run_id": os.environ["GITHUB_RUN_ID"], "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"],
              "production_before": before, "model_native_audio_uploads": "NONE", "listening": "NOT_RUN",
              "product_admission": False, "commands": []}
    primary, rows, core, bundle = None, [], None, None
    code = work / "code-companion/code"
    code_python = code / "runtime/python.exe"
    control = [Path(sys.executable).resolve(strict=True), "-I", "-B", "-X", "utf8"]
    common = ["--source-root", source, "--source-commit", PRODUCT, "--root", code, "--work", work / "runtime-build"]
    command = [code_python, "-I", "-B", "-X", "utf8", source / "scripts/prepare_musicgen_windows_runtime.py", *common]
    stack = ExitStack()
    try:
        if args.phase in ("audit", "install", "first", "resume"):
            report["policy_before"] = policy_before(args, observer)
        else:
            require(args.policy_before is None and args.policy_sha256 is None, "Unexpected OS phase binding.")
        if args.phase in ("install", "models", "first", "resume", "finalize"):
            core = admitted_core(args, observer)
            bundle = Path(core[2]["bundle"])
            report["core_plan_sha256"] = args.core_plan_sha256
            report["bundle_manifest_sha256"] = core[2]["bundle_manifest_sha256"]
        else:
            require(args.core_plan_sha256 is None, "Unexpected received-core plan binding.")
        if args.phase == "prepare-audio":
            require(not (work / "audio-bin").exists(), "The audio runtime already exists.")
            archive = work / "ffmpeg-9.1-full_build.zip"
            preparer.download({"url": runtime.FFMPEG_ARCHIVE_URL, "size": runtime.FFMPEG_ARCHIVE_BYTES,
                               "sha256": runtime.FFMPEG_ARCHIVE_SHA256}, archive)
            module = observer.load_script("_original_musicgen_ffmpeg", source / "packaging/prepare_ffmpeg_runtime.py",
                                          PINS["packaging/prepare_ffmpeg_runtime.py"])
            report["ffmpeg"] = module.prepare(archive, work / "audio-bin", verify_native=False)
        elif args.phase == "prepare-code":
            (work / "code-companion").mkdir()
            owned(control + [source / "scripts/prepare_musicgen_windows_runtime.py", *common,
                  "--sdk-profile", "source-msvc", "--msys2-root", r"C:\msys64"],
                  "prepare-code", work, report, timeout=5880)
        elif args.phase in ("audit", "install", "models", "first", "resume"):
            report["stock_python"] = stock_python(stack, work, observer, rows)
            if args.phase != "audit":
                audited, report["audit_receipt"] = receipt(observer, work, "audit")
                raw, code_id = observer.snapshot(work / "code-companion/runtime-code.json",
                                                model_manifest.MAX_MODEL_MANIFEST_BYTES)
                require(re.fullmatch(r"[0-9a-f]{64}", args.code_sha256 or "")
                        and code_id["sha256"] == args.code_sha256 == audited["code_receipt"]["sha256"],
                        "The independent pre-weight code digest differs.")
                record = observer.decode(raw)
                require(record["source_commit"] == PRODUCT
                        and preparer.code_inventory(code, model_manifest) == record["files"],
                        "The complete separate code companion changed.")
                report["code_receipt"] = code_id
            if bundle is not None:
                hold(stack, bundle / "runtime/python.exe", report["stock_python"], observer, rows)
                hold(stack, bundle / "runtime/Lib/venv/scripts/nt/python.exe",
                     report["stock_python"]["venv_redirector"], observer, rows)
                if args.phase != "install":
                    receipt(observer, work, "install")
                    hold(stack, bundle / ".venv/Scripts/python.exe",
                         report["stock_python"]["venv_redirector"], observer, rows)
                    report["venv_configuration"] = admitted_venv_configuration(stack, bundle, observer, rows)
            if args.phase == "models":
                require(not (work / "prepared-musicgen").exists(), "Prepared models already exist.")
                owned(installed_command(args, bundle, report["bundle_manifest_sha256"], "prepare"),
                      "prepare-models", work, report, timeout=4380)
                report["installed_phase"] = installed_receipt(observer, work, "prepare", bundle,
                                                               report["bundle_manifest_sha256"])
                require(preparer.code_inventory(code, model_manifest) == record["files"],
                        "Original code changed during model preparation.")
            else:
                runtime.verify_runtime(work / "audio-bin")
                for name, (_, size, checksum) in runtime.ARCHIVE_MEMBERS.items():
                    if name.endswith(".exe"):
                        hold(stack, work / "audio-bin" / name, {"bytes": size, "sha256": checksum}, observer, rows)
                model_python = None
                if args.phase in ("first", "resume"):
                    receipt(observer, work, "models")
                    setup = observer.load_script("_original_musicgen_setup", source / "packaging/setup_musicgen_models.py",
                                                 PINS["packaging/setup_musicgen_models.py"])
                    report["prepared_model"] = setup.verify(work / "prepared-musicgen/local-model.json")
                    require(observer.snapshot(work / "prepared-musicgen/model-setup/runtime-code.json",
                            model_manifest.MAX_MODEL_MANIFEST_BYTES)[0] == raw, "The copied code receipt differs.")
                    model_python = work / "prepared-musicgen/runtime/python.exe"
                    hold(stack, model_python, report["stock_python"], observer, rows)
                sockets(args, observer, report, "before", code_python, model_python, bundle)
                if args.phase == "audit":
                    owned(command + ["--audit-inference"], "audit-profile", work, report, timeout=300)
                    owned(control + [source / "scripts/musicgen_qualification.py", "audit-import",
                          "--source-root", source, "--root", code], "audit-worker-import", work, report, timeout=180)
                    owned(control + [source / "packaging/prepare_ffmpeg_runtime.py", "--archive",
                          work / "ffmpeg-9.1-full_build.zip", "--destination", work / "audio-bin", "--verify-native"],
                          "audit-ffmpeg", work, report, timeout=180)
                    owned(command + ["--capture-code", work / "code-companion/runtime-code.json"],
                          "capture-code", work, report, timeout=300)
                    _, report["code_receipt"] = observer.snapshot(work / "code-companion/runtime-code.json",
                                                               model_manifest.MAX_MODEL_MANIFEST_BYTES)
                elif args.phase == "install":
                    require(not os.path.lexists(bundle / ".venv"), "The received core must start genuinely uninstalled.")
                    owned([bundle / "runtime/python.exe", "-I", "-B", "-X", "utf8", bundle / "install_windows.py"],
                          "received-original-offline-install", work, report, timeout=600)
                    hold(stack, bundle / ".venv/Scripts/python.exe",
                         report["stock_python"]["venv_redirector"], observer, rows)
                    report["venv_configuration"] = admitted_venv_configuration(stack, bundle, observer, rows)
                    owned(installed_command(args, bundle, report["bundle_manifest_sha256"], "check"),
                          "received-installed-identity", work, report, timeout=120)
                    report["installed_phase"] = installed_receipt(observer, work, "check", bundle,
                                                                   report["bundle_manifest_sha256"])
                else:
                    owned(installed_command(args, bundle, report["bundle_manifest_sha256"], args.phase),
                          args.phase, work, report, timeout=4080, expected=130 if args.phase == "first" else 0)
                    report["installed_phase"] = installed_receipt(observer, work, args.phase, bundle,
                                                                   report["bundle_manifest_sha256"])
                    native = observer.decode(observer.snapshot(evidence / ("continuation-" + args.phase + ".json"),
                                                              8 * 1024**2)[0])
                    require(native["status"] == ("CANCELLED_WITH_ACCEPTED_FIRST_CHUNK" if args.phase == "first"
                                                else "CONTINUATION_MECHANICS_PASS"),
                            "The actual original continuation phase did not pass.")
                    report["original_status"] = native["status"]
                    require(preparer.code_inventory(code, model_manifest) == record["files"],
                            "The original separate code changed during inference.")
                sockets(args, observer, report, "after", code_python, model_python, bundle)
        else:
            for phase in ("prepare-audio", "prepare-code", "audit", "install", "models", "first", "resume"):
                receipt(observer, work, phase)
            for phase in ("audit", "install", "first", "resume"):
                value, _ = receipt(observer, work, phase)
                policy = observer.decode(observer.snapshot(evidence / ("firewall-" + phase + "-cleanup.json"))[0])
                require(policy["status"] == "PASS" and policy["source_commit"] == PRODUCT
                        and policy["source_tree"] == PRODUCT_TREE and policy["phase"] == phase
                        and policy["workflow_commit"] == os.environ["GITHUB_SHA"]
                        and policy["run_id"] == os.environ["GITHUB_RUN_ID"]
                        and policy["run_attempt"] == os.environ["GITHUB_RUN_ATTEMPT"]
                        and policy["before_sha256"] == value["policy_before"]["sha256"]
                        and len(policy["removed_rule_names"]) == (7 if phase == "audit" else 11 if phase == "install" else 13),
                        "Exact owned OS policy cleanup is absent.")
            for phase in ("check", "prepare", "first", "resume"):
                installed_receipt(observer, work, phase, bundle, report["bundle_manifest_sha256"])
            final = observer.decode(observer.snapshot(evidence / "continuation-resume.json", 8 * 1024**2)[0])
            require(final["status"] == "CONTINUATION_MECHANICS_PASS", "No actual continuation result exists.")
            report["continuation"] = {"status": final["status"], "final_audio": final["final_audio"],
                                      "original_provenance": final["original_provenance"]}
    except BaseException as error:
        primary = error
    finally:
        try:
            for stream, expected in rows:
                require(held_hash(stream, expected["bytes"]) == expected["sha256"], "A held original input changed.")
        except BaseException as error:
            if primary is None:
                primary = error
            else:
                primary.add_note("Final held-input readback also failed: " + str(error)[:1024])
        try:
            stack.close()
            report["held_contexts_exited"] = True
        except BaseException as error:
            if primary is None:
                primary = error
            else:
                primary.add_note("Original held-input cleanup also failed: " + str(error)[:1024])
    try:
        if core is not None:
            _, _, after_plan, after_source, after_manifest = core[0].read_plan(core[1])
            require((after_plan, after_source, after_manifest) == (core[2], core[3], core[4]),
                    "The independently received core authority changed during the phase.")
            report["received_core_authority_unchanged"] = True
        report["production_after"] = observer.source_snapshot(product)
        require(report["production_after"] == before and Path(args.helper).read_bytes() == helper_raw,
                "Source/observer bytes changed during the phase.")
    except BaseException as error:
        if primary is None:
            primary = error
        else:
            primary.add_note("Final source verification also failed: " + str(error)[:1024])
    report["status"] = "PASS" if primary is None else "FAIL"
    if primary is not None:
        report["error"] = type(primary).__name__ + ": " + str(primary)
        report["notes"] = list(getattr(primary, "__notes__", ()))[:16]
    try:
        observer.write_new(evidence / ("carrier-" + args.phase + ".json"), report)
    except BaseException as error:
        if primary is None:
            primary = error
        else:
            primary.add_note("Phase receipt publication also failed: " + str(error)[:1024])
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    print(json.dumps({"phase": args.phase, "status": report["status"], "source_commit": PRODUCT,
                      "model_native_audio_uploads": "NONE"}, sort_keys=True), flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=PHASES)
    for name in ("product", "work", "helper", "policy-before"):
        parser.add_argument("--" + name, type=Path, required=name != "policy-before")
    parser.add_argument("--code-sha256")
    parser.add_argument("--core-plan-sha256")
    parser.add_argument("--policy-sha256")
    return execute(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
