"""Run the frozen RES09 application probe against one pinned diagnostic NLLB server.

The unchanged probe supplies all synthetic text and writes raw reviews. This
helper proves installed origins/owned lifetimes, not human linguistic quality.
"""
from pathlib import Path
import argparse
import ast
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request
import zipfile

APP_COMMIT = "47616c6d0940060fe7286db22a475fbfc279778b"
APP_TREE = "9ad575d2cc2aacbd1bb2fc1aa6091e7b70dd4142"
EXPECTED_PYTHON = 457
EXPECTED_MEMBERS = 544
SOURCE_HELPERS = {
    "packaging/source_wheel.py": "cb970e3ab12efe612dfc12e4afa168211f6a3b32a341129428108e60150e7b1c",
    "scripts/ci_check.py": "3680021d5295154e53a36d8adb0a082175235989663d16bc814a6ef6b28f654f",
    "scripts/res09_local_runtime_probe.py": "26a748926ce78ea2efd823ba7d7c09337b8fdadd047515daf3da0a4f11d3bb4e",
    "scripts/res09_quality_cases.py": "970e226431845579362eac8db501abca9db467d019fe96d31c6ee7109c2a15ee",
}
QUALIFICATION_FILES = (
    "carr-library/scripts/res09_madlad_diagnostic.py",
    "carr-library/scripts/qualification/res09/convert_nllb600.py",
    "carr-library/scripts/qualification/res09/prepare_nllb600.py",
    "carr-library/scripts/qualification/res09/run_nllb600_comparison.py",
    "carr-library/scripts/qualification/res09/conversion-input-wheels.lock",
    "carr-library/scripts/qualification/res09/conversion-input-metadata.json",
    "carr-library/scripts/qualification/res09/nllb-input-metadata.json",
)
MODEL_LABEL = "nllb200-distilled600M-official-f8d333a-ct2-int8-beam2-en-uk-diagnostic"
LOG_LIMIT = 16 * 1024**2


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while block := stream.read(1024 * 1024):
            result.update(block)
    return result.hexdigest()


def write_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def load_script(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    spec.loader.exec_module(value)
    return value


def qualification_identity(args):
    root = args.qualification.resolve(strict=True)
    actual = subprocess.check_output(["git", "-C", str(root), "rev-parse", "HEAD"],
                                     text=True, timeout=20).strip()
    require(actual == args.qualification_commit, "Wrong qualification checkout")
    files = {}
    for relative in QUALIFICATION_FILES:
        committed = subprocess.check_output(
            ["git", "-C", str(root), "show", actual + ":" + relative], timeout=20)
        path = root / relative
        require(not path.is_symlink() and path.read_bytes() == committed,
                "Changed qualification helper or input identity: " + relative)
        files[relative] = {"bytes": len(committed),
                           "sha256": hashlib.sha256(committed).hexdigest()}
    return {"commit": actual, "files": files}


def loaded_origins():
    roots = {}
    prefix = Path(sys.prefix).resolve(strict=True)
    for name, module in sorted(sys.modules.items()):
        if name.split(".")[0] not in {"carr_library", "bootstrap"}:
            continue
        path = getattr(module, "__file__", None)
        if path:
            selected = Path(path).resolve(strict=True)
            require(selected.is_relative_to(prefix), "Source-shadowed module: " + name)
            roots[name] = {"path": str(selected), "sha256": sha(selected)}
        else:
            locations = [Path(p).resolve(strict=True)
                         for p in getattr(module, "__path__", ())]
            require(locations and all(p.is_relative_to(prefix) for p in locations),
                    "Source-shadowed namespace: " + name)
            roots[name] = {"namespace_paths": list(map(str, locations))}
    return roots


def verify_installed(source, wheel):
    require(sys.flags.isolated and sys.dont_write_bytecode, "Use installed Python -I -B")
    require(sys.platform == "linux" and sys.version_info[:2] == (3, 12),
            "This qualification is the accepted Linux Python 3.12 route")
    source, wheel = source.resolve(strict=True), wheel.resolve(strict=True)
    commit = subprocess.check_output(
        ["git", "-C", str(source.parent), "rev-parse", "HEAD"], text=True).strip()
    tree = subprocess.check_output(
        ["git", "-C", str(source.parent), "rev-parse", "HEAD^{tree}"], text=True).strip()
    require((commit, tree) == (APP_COMMIT, APP_TREE), "Wrong application checkout")
    for name, digest in SOURCE_HELPERS.items():
        require(sha(source / name) == digest, "Changed source verifier: " + name)
    spec = importlib.util.spec_from_file_location(
        "_nllb_source_wheel", source / "packaging/source_wheel.py")
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    proof = verifier.verify_application_wheel(wheel, source.parent, APP_COMMIT)
    require(proof["required_runtime_files"] == EXPECTED_PYTHON
            and proof["payload_files"] == 528, "Wrong source payload inventory")
    dist = importlib.metadata.distribution("universal-research-library")
    prefix = Path(sys.prefix).resolve(strict=True)
    members = []
    with zipfile.ZipFile(wheel) as archive:
        for entry in archive.infolist():
            if entry.is_dir() or entry.filename.endswith(".dist-info/RECORD"):
                continue
            target = Path(dist.locate_file(entry.filename)).resolve(strict=True)
            require(target.is_relative_to(prefix) and target.is_file(),
                    "Wheel member outside installed prefix")
            raw = archive.read(entry)
            require(target.read_bytes() == raw, "Installed wheel member changed: " + entry.filename)
            members.append({"path": entry.filename, "bytes": len(raw),
                            "sha256": hashlib.sha256(raw).hexdigest()})
    require(len(members) == EXPECTED_MEMBERS, "Incomplete installed wheel inventory")
    constants = {}
    parsed = ast.parse((source / "scripts/ci_check.py").read_text(encoding="utf-8"))
    for node in parsed.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in {"INSTALLED_IDENTITY", "NETWORK_POLICY"}:
                    constants[target.id] = ast.literal_eval(node.value)
    namespace = {}
    exec(constants["INSTALLED_IDENTITY"], namespace)
    packages = {name: Path(dist.locate_file(name)).resolve(strict=True)
                for name in ("carr_library", "bootstrap")}
    require(namespace["verify_packaged_python"](source, packages) == EXPECTED_PYTHON,
            "Declared installed Python bytes differ")
    return {"source_wheel": proof, "installed_prefix": str(prefix),
            "installed_python_files": EXPECTED_PYTHON, "installed_wheel_members": members,
            "loaded_origins": loaded_origins()}, constants["NETWORK_POLICY"]



def numeric_policy(policy):
    saved = list(sys.argv)
    try:
        sys.argv.insert(1, "numeric-loopback")
        exec(policy, {})
    finally:
        sys.argv[:] = saved


def client(args):
    before, policy = verify_installed(args.source, args.wheel)
    write_json(args.evidence / "client-installed-before.json", before)
    qualification = qualification_identity(args)
    numeric_policy(policy)
    load_script(args.source / "scripts/res09_quality_cases.py", "res09_quality_cases")
    probe = load_script(args.source / "scripts/res09_local_runtime_probe.py",
                        "res09_local_runtime_probe")
    result = probe.run("http://127.0.0.1:18091", MODEL_LABEL,
                       args.evidence / "application-probe", quality_review=True)
    require(result["status"] == "APPLICATION_PATH_PASS"
            and sum(row["posts"] for row in result["directions"]) == 80
            and sum(len(row["files"]) for row in result["directions"]) == 12
            and sum(row["quality_review"]["cases"] for row in result["directions"]) == 64,
            "Unchanged application probe did not complete its full matrix")
    after, _ = verify_installed(args.source, args.wheel)
    write_json(args.evidence / "client-installed-after.json", after)
    require(before["source_wheel"] == after["source_wheel"]
            and before["installed_wheel_members"] == after["installed_wheel_members"]
            and qualification_identity(args) == qualification,
            "Client inputs changed during the matrix")
    write_json(args.evidence / "client-qualification.json", {
        "status": "INSTALLED_APPLICATION_PATH_PASS", "posts": 80, "exports": 12,
        "quality_rows": 64, "quality_verdict": "NOT_REVIEWED",
        "source_commit": APP_COMMIT, "wheel_sha256": before["source_wheel"]["wheel_sha256"],
        "application_probe": sha(args.evidence / "application-probe/runtime-evidence.json"),
        "loaded_origins": loaded_origins(), "qualification": qualification,
    })
    return 0


def orchestrate(args):
    require(os.name == "posix" and sys.platform == "linux", "Linux qualification route only")
    args.evidence.mkdir(parents=True, exist_ok=False)
    args.scratch.mkdir(parents=True, exist_ok=False)
    active, logs = {}, {}
    old_alarm, old_term = signal.getsignal(signal.SIGALRM), signal.getsignal(signal.SIGTERM)
    started = time.monotonic()
    report = {"status": "FAIL", "application_commit": APP_COMMIT,
              "application_tree": APP_TREE, "translation_backend": "Diagnostic stock CTranslate2",
              "stock_libretranslate": False, "linguistic_quality": "NOT_REVIEWED",
              "windows": "NOT_RUN", "nvda": "NOT_RUN", "model_redistribution": "NOT_CLAIMED"}
    report["server_interpreter"] = {"invoked": str(args.server_python),
                                    "physical_target": str(args.server_python.resolve(strict=True))}
    def terminate(_number, _frame):
        raise SystemExit("Owned qualification controller stopped")

    def watchdog(_number=None, _frame=None):
        if time.monotonic() - started >= 2400:
            raise SystemExit("Qualification exceeded its 2400-second controller bound")
        for label, stream in logs.items():
            if os.fstat(stream.fileno()).st_size > LOG_LIMIT:
                raise SystemExit("Owned log exceeded its allowance: " + label)

    def run(label, command, seconds):
        path = args.evidence / (label + ".log")
        process = None
        with path.open("xb") as stream:
            logs[label] = stream
            try:
                process = start_owned_process(command, cwd=str(args.scratch),
                                              env=environment, stdout=stream, stderr=stream)
                active[label] = process
                deadline = time.monotonic() + seconds
                while process.poll() is None:
                    watchdog()
                    require(time.monotonic() < deadline, "Owned child deadline: " + label)
                    time.sleep(.1)
                status = process.wait(timeout=1)
                watchdog()
            finally:
                if process is not None:
                    stop_owned_process(process)
                    active.pop(label, None)
                logs.pop(label, None)
        require(status == 0, "Owned child failed: " + label + " exit " + str(status))

    environment = {key: value for key, value in os.environ.items()
                   if key not in ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE",
                                  "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
                                  "http_proxy", "https_proxy", "all_proxy")}
    environment.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                       HF_HUB_DISABLE_TELEMETRY="1", DO_NOT_TRACK="1",
                       TORCH_FORCE_WEIGHTS_ONLY_LOAD="1", OMP_NUM_THREADS="2",
                       OPENBLAS_NUM_THREADS="2", MKL_NUM_THREADS="2", NUMEXPR_NUM_THREADS="2",
                       TOKENIZERS_PARALLELISM="false")
    try:
        signal.signal(signal.SIGTERM, terminate)
        signal.signal(signal.SIGALRM, watchdog)
        signal.setitimer(signal.ITIMER_REAL, 1, 1)
        before, policy = verify_installed(args.source, args.wheel)
        write_json(args.evidence / "controller-installed-before.json", before)
        from carr_library.audio.capture_process import start_owned_process, stop_owned_process
        qualification = qualification_identity(args)
        write_json(args.evidence / "qualification-source.json", qualification)
        report["wheel_sha256"] = before["source_wheel"]["wheel_sha256"]
        require(os.readlink("/proc/self/ns/net") != args.host_netns,
                "Qualification did not enter its private network namespace")
        require(socket.if_nameindex() == [(1, "lo")],
                "Qualification namespace exposes a non-loopback interface")
        helper_root = args.qualification / "carr-library/scripts/qualification/res09"
        converter_path = helper_root / "convert_nllb600.py"
        converter = load_script(converter_path, "_nllb_converter_data")
        report["native_external_connects"] = converter.verify_offline()
        numeric_policy(policy)
        model_before = converter.verify_assets(args.inputs / "official-model")
        write_json(args.evidence / "official-model-before.json", model_before)
        prefix = [str(args.server_python), "-I", "-B", "-X", "utf8"]
        audit = prefix + [str(helper_root / "prepare_nllb600.py"), "installed",
                          "--lock", str(helper_root / "conversion-input-wheels.lock"),
                          "--metadata", str(helper_root / "conversion-input-metadata.json"),
                          "--wheels", str(args.inputs / "wheels")]
        run("runtime-before", audit + ["--output", str(args.evidence / "runtime-before.json")], 120)
        run("conversion", prefix + [str(converter_path),
            "--source", str(args.inputs / "official-model"),
            "--output", str(args.scratch / "converted-model"),
            "--receipt", str(args.evidence / "conversion.json")], 900)
        conversion = json.loads((args.evidence / "conversion.json").read_text(encoding="utf-8"))
        require(conversion["status"] == "PASS" and conversion["conversion"] == "PASS",
                "No complete stock safe conversion")
        converted = {path.name: converter.file_receipt(path)
                     for path in sorted((args.scratch / "converted-model").iterdir())}
        require(converted == conversion["converted_files"], "Converted output changed")
        gateway = args.qualification / "carr-library/scripts/res09_madlad_diagnostic.py"
        server_log = (args.evidence / "server.log").open("xb")
        logs["server"] = server_log
        server = start_owned_process(prefix + [str(gateway),
            "--model", str(args.scratch / "converted-model"), "--model-family", "nllb",
            "--tokenizer", str(args.inputs / "official-model"), "--port", "18091",
            "--evidence", str(args.evidence / "server-startup-smokes.json")],
            cwd=str(args.scratch), env=environment, stdout=server_log, stderr=server_log)
        active["server"] = server
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        ready_deadline = time.monotonic() + 180
        while True:
            watchdog()
            require(server.poll() is None, "Diagnostic server exited before readiness")
            try:
                with opener.open("http://127.0.0.1:18091/languages", timeout=2) as response:
                    raw = response.read(4097)
                require(len(raw) <= 4096 and json.loads(raw) ==
                        [{"code": "en", "name": "English", "targets": ["uk"]},
                         {"code": "uk", "name": "Ukrainian", "targets": ["en"]}],
                        "Unexpected diagnostic language catalog")
                break
            except OSError:
                require(time.monotonic() < ready_deadline, "Diagnostic server startup deadline")
                time.sleep(.2)
        command = [sys.executable, "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()),
                   "--client", "--source", str(args.source), "--wheel", str(args.wheel),
                   "--qualification", str(args.qualification),
                   "--qualification-commit", args.qualification_commit,
                   "--inputs", str(args.inputs), "--server-python", str(args.server_python),
                   "--evidence", str(args.evidence), "--scratch", str(args.scratch),
                   "--host-netns", args.host_netns]
        run("client", command, 900)
        require(server.poll() is None, "Diagnostic server exited during the application matrix")
        stop_owned_process(server)
        active.pop("server")
        logs.pop("server")
        server_log.close()
        report["server_cleanup_settled"] = True
        run("runtime-after", audit + ["--output", str(args.evidence / "runtime-after.json")], 120)
        runtime_before = json.loads((args.evidence / "runtime-before.json").read_text())
        runtime_after = json.loads((args.evidence / "runtime-after.json").read_text())
        require(runtime_before == runtime_after, "Conversion runtime bytes changed")
        model_after = converter.verify_assets(args.inputs / "official-model")
        write_json(args.evidence / "official-model-after.json", model_after)
        require(model_before == model_after, "Official model bytes changed")
        require(converted == {path.name: converter.file_receipt(path)
                              for path in sorted((args.scratch / "converted-model").iterdir())},
                "Converted model bytes changed during the matrix")
        after, _ = verify_installed(args.source, args.wheel)
        write_json(args.evidence / "controller-installed-after.json", after)
        require(before["source_wheel"] == after["source_wheel"]
                and before["installed_wheel_members"] == after["installed_wheel_members"]
                and qualification_identity(args) == qualification,
                "Application or qualification inputs changed")
        client_receipt = json.loads((args.evidence / "client-qualification.json").read_text())
        require(client_receipt["status"] == "INSTALLED_APPLICATION_PATH_PASS",
                "No complete installed application receipt")
        report.update(status="NLLB_INSTALLED_APPLICATION_PATH_PASS", posts=80, exports=12,
                      quality_rows=64, installed_python_files=EXPECTED_PYTHON,
                      source_binding="MATCH_BEFORE_AFTER", runtime_binding="MATCH_BEFORE_AFTER",
                      model_binding="MATCH_BEFORE_AFTER", loaded_origins=loaded_origins())
    except BaseException as error:
        import traceback
        report.update(error_type=type(error).__name__, error=str(error),
                      traceback=traceback.format_exc())
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        cleanup_errors = []
        for label, process in reversed(list(active.items())):
            try:
                stop_owned_process(process)
            except BaseException as error:
                cleanup_errors.append({"label": label, "error": repr(error)})
        for stream in logs.values():
            stream.close()
        report["owned_cleanup_settled"] = not cleanup_errors
        if cleanup_errors:
            report.update(status="FAIL", cleanup_errors=cleanup_errors)
        signal.signal(signal.SIGALRM, old_alarm)
        signal.signal(signal.SIGTERM, old_term)
        report["elapsed_seconds"] = round(time.monotonic() - started, 3)
        write_json(args.evidence / "qualification.json", report)
    print(json.dumps({k: v for k, v in report.items()
                      if k not in {"loaded_origins", "traceback"}}, ensure_ascii=False), flush=True)
    return 0 if report["status"] == "NLLB_INSTALLED_APPLICATION_PATH_PASS" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "wheel", "qualification", "inputs", "server-python",
                 "evidence", "scratch"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    parser.add_argument("--host-netns", required=True)
    parser.add_argument("--client", action="store_true")
    args = parser.parse_args()
    for name in ("source", "wheel", "qualification", "inputs"):
        setattr(args, name, getattr(args, name).resolve(strict=True))
    # Keep the venv path: resolving bin/python would bypass its pyvenv.cfg.
    args.server_python = args.server_python.absolute()
    require(args.server_python.is_file() and args.server_python.parent.name == "bin"
            and (args.server_python.parent.parent / "pyvenv.cfg").is_file(),
            "Use the explicit private server venv interpreter")
    args.evidence = args.evidence.absolute()
    args.scratch = args.scratch.absolute()
    return client(args) if args.client else orchestrate(args)


if __name__ == "__main__":
    raise SystemExit(main())
