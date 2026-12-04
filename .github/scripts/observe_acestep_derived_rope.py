"""Observe original ACE initialization and six derived RoPE modules only.

Only the byte-identical original initialization prefix runs. No GenerationParams,
model forward, encode, decode, sampler, audio conversion, or render is invoked.
The earlier 987 persistent-value result remains separate and is not repeated.
"""
from __future__ import annotations

import argparse
import ast
from contextlib import contextmanager
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import runpy
import stat
import struct
import sys
import time

PRODUCT = "763b4589646bb92a1cfdcfecb939874535f32a58"
PRODUCT_TREE = "4cd8b84137fd054684780d70d4d48ef72e5e97f2"
MUSIC_BLOB = "345515381aa159d3d9c5ba74c7ac9a555742aa77"
WORKER_SHA = "000a4f8e5b870cb802fbfb153eeeac9688cdec691f0717d09bb64418cd09e212"
ORIGINAL_WORKER_SHA = "5864d427eb048914ef46386c2e5b9ce6214326d566c2f56a394f0b2be1fd5d75"
PREFIX_BYTES = 7874
PREFIX_SHA = "d2d16fd9cfc157ed3b02d6f00aa7972682a6fe2c970fdbb8684e0aa01ed6dc2c"
CORE_BLOB = "eed0db4979cf0a265cd58a6bcc2b66a1c0eda5d4"
CHECKER_BLOB = "c8e3e02a3cd3f8223d82b7e216f37c7e7a8756ce"
QUALIFIER_BLOB = "48e08e8cdda3d813630c2d4674c6de08b9920768"
SOURCE_PINS = {
    "acestep/core/generation/handler/init_service_loader.py": "040c5ce114c7c25b03e3d1b0a3afa15e8eb1cc35",
    "acestep/core/generation/handler/init_service_loader_components.py": "8d8b19d86299b58709c7d5de806af16005de937b",
    "acestep/models/turbo/modeling_acestep_v15_turbo.py": "013217ac1978b8a44c160df682997dc15f78238c",
    "acestep/models/common/configuration_acestep_v15.py": "e54e1c82f004851d356a0589c8ea94227ed61274",
    "transformers/models/qwen3/modeling_qwen3.py": "81b16c4ee6b6eb30acc531bf8cddd31d07065ac1",
    "transformers/models/qwen3/configuration_qwen3.py": "0b642913dce51c2b398bfbe0c25c4183821eb2f6",
    "transformers/modeling_rope_utils.py": "c0070df6ee17ae08c4ddcd6294379bf207867e03",
}
ROLE_COUNTS = {"dit": 5, "text": 1}
REPORT_NAMES = {"derived-rope.json"}
MAX_SOURCE = 262144
MAX_REPORT = 2 * 1024**2
MAX_TOTAL_REPORTS = 5 * 1024**2
MAX_STDERR = 65536
OWNED_TIMEOUT = 2400


def require(value, message):
    if not value:
        raise ValueError(message)


def stamp(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_nlink, getattr(info, "st_file_attributes", 0))


def directory(path):
    path = Path(os.path.abspath(path))
    for item in (path, *path.parents):
        value = item.lstat()
        require(stat.S_ISDIR(value.st_mode) and not item.is_symlink()
                and not getattr(value, "st_file_attributes", 0) & 0x400,
                "Use ordinary nonredirected diagnostic directories.")
    return path.resolve(strict=True)


def read_bytes(path, maximum):
    path = Path(path)
    directory(path.parent)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and not getattr(before, "st_file_attributes", 0) & 0x400
            and 0 <= before.st_size <= maximum, "Use one bounded ordinary input file.")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb", buffering=0) as stream:
        held = os.fstat(stream.fileno())
        raw = stream.read(maximum + 1)
        after = os.fstat(stream.fileno())
    require(stamp(before) == stamp(held) == stamp(after) == stamp(path.lstat())
            and len(raw) == before.st_size, "The held diagnostic input changed.")
    return raw


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def write_new(path, raw):
    require(type(raw) is bytes and len(raw) <= MAX_REPORT, "Bounded evidence bytes required.")
    path = Path(path)
    parent = directory(path.parent)
    retained = (parent.stat().st_dev, parent.stat().st_ino)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    require((parent.stat().st_dev, parent.stat().st_ino) == retained
            and read_bytes(path, MAX_REPORT) == raw, "New evidence changed during publication.")
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def write_json(path, value):
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")
    return write_new(path, raw)


def load_source(path, expected, name):
    raw = read_bytes(path, MAX_SOURCE)
    require(blob(raw) == expected, "A separately reviewed diagnostic source changed.")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    exec(compile(raw, str(path), "exec", dont_inherit=True, optimize=sys.flags.optimize), module.__dict__)
    return module


def initializer_source(worker):
    """Return only the exact shared initialization prefix, never a rewritten body."""
    require(type(worker) is str and hashlib.sha256(worker.encode("utf-8")).hexdigest()
            in {WORKER_SHA, ORIGINAL_WORKER_SHA}, "The original whole worker text changed.")
    marker = "    params = GenerationParams("
    require(worker.count(marker) == 1, "The original generation boundary is ambiguous.")
    prefix = worker[:worker.index(marker)]
    raw = prefix.encode("utf-8")
    require(len(raw) == PREFIX_BYTES and hashlib.sha256(raw).hexdigest() == PREFIX_SHA,
            "The shared original initialization prefix changed.")
    tree = ast.parse(prefix, mode="exec")
    tail = tree.body[-1]
    require(isinstance(tail, ast.With) and isinstance(tail.body[-1], ast.If)
            and ast.dump(tail.body[-1].test, include_attributes=False) ==
                "UnaryOp(op=Not(), operand=Name(id='ready', ctx=Load()))",
            "The prefix must end at the actual original ready check.")
    require(not any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id in {"GenerationParams", "GenerationConfig", "generate_music"}
                    for node in ast.walk(tree)),
            "No generation constructor or invocation belongs in this observation.")
    return prefix


def execute_initializer(worker):
    namespace = {"__name__": "__main__"}
    prefix = initializer_source(worker)
    exec(compile(prefix, "<string>", "exec", dont_inherit=True, optimize=sys.flags.optimize), namespace)
    require(namespace["ready"] is True, "The original initializer did not return actual ready=True.")
    require("params" not in namespace and "config" not in namespace and "result" not in namespace,
            "No generation boundary may have been entered.")
    return namespace


def source_contract(package):
    package = directory(package)
    result = {}
    for name, expected in SOURCE_PINS.items():
        raw = read_bytes(package / name, MAX_SOURCE)
        require(blob(raw) == expected, "Original ACE loader or model source differs: " + name)
        result[name] = {"git_blob": expected, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    return result


def loaded_code_origin(role, model, package, stage):
    module = sys.modules[type(model).__module__]
    origin = Path(module.__file__)
    if role == "text":
        expected = package / "transformers/models/qwen3/modeling_qwen3.py"
        require(origin.resolve(strict=True) == expected.resolve(strict=True),
                "The original text class did not load from the held package.")
    else:
        expected = package / "acestep/models/turbo/modeling_acestep_v15_turbo.py"
        require(origin.resolve(strict=True).is_relative_to(stage),
                "The original dynamic DiT code must be in the owned stage cache.")
    actual = read_bytes(origin, MAX_SOURCE)
    original = read_bytes(expected, MAX_SOURCE)
    require(actual == original, "The actual loaded class source differs from the original package.")
    if role == "dit":
        require(blob(actual) == SOURCE_PINS["acestep/models/turbo/modeling_acestep_v15_turbo.py"],
                "The actual dynamic DiT code differs from its fixed source.")
    return {"loaded_relative_to": "PACKAGE" if role == "text" else "OWNED_STAGE",
            "loaded_path": str(origin.relative_to(package if role == "text" else stage)),
            "bytes": len(actual), "git_blob": blob(actual), "sha256": hashlib.sha256(actual).hexdigest()}


def require_derived_report(value, checker):
    require(type(value) is dict and type(value.get("schema")) is int and value["schema"] == 1
            and value.get("status") == "EXACT_DERIVED_ROPE"
            and value.get("scope") == "SIX_NONPERSISTENT_ROPE_MODULES_ONLY"
            and type(value.get("model_forwards")) is int and value["model_forwards"] == 0
            and type(value.get("repairs")) is int and value["repairs"] == 0
            and value.get("quality") == "NOT_ATTESTED"
            and value.get("configs") == checker.CONFIGS
            and value.get("original_config_final_hashes") == "UNCHANGED"
            and value.get("current") is None,
            "Require the complete original-config-bound no-forward derived-state result.")
    rows = value.get("modules")
    expected = [(role, path) for role in ("dit", "text") for path in checker.PATHS[role]]
    require(type(rows) is list and len(rows) == 6
            and [(row.get("role"), row.get("path")) for row in rows] == expected,
            "Require all six distinct original derived-state records.")
    for row in rows:
        require(row.get("exact") is True, "An original derived vector differs.")
        fresh = row["fresh"]
        for name in ("inv_freq", "original_inv_freq"):
            actual = row[name]
            require(actual.get("exact_fresh_bits") is True and actual.get("finite") is True
                    and actual.get("float32_le_hex") == fresh["float32_le_hex"]
                    and actual.get("sha256") == fresh["sha256"]
                    and actual.get("values") == fresh["values"],
                    "The complete raw actual vector differs from its fresh reference.")
    return {"dit": sum(row["role"] == "dit" for row in rows),
            "text": sum(row["role"] == "text" for row in rows)}


def child(worker, root, stage, core_path):
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 18)
            and struct.calcsize("P") == 8 and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode, "Use the original full f317 isolated native interpreter.")
    root, stage = directory(root), directory(stage)
    package = directory(root / "runtime/Lib/site-packages")
    require(Path(sys.executable).resolve(strict=True) == (root / "runtime/python.exe").resolve(strict=True),
            "The actual native interpreter is not the held original runtime.")
    require(Path.cwd().resolve(strict=True) == stage and not stage.is_relative_to(root),
            "Keep the real child stage separate from the held original companion.")
    core_path = Path(core_path)
    core = load_source(core_path, CORE_BLOB, "_ace_exact_loaded_value_core")
    checker_path = core_path.with_name("verify_acestep_derived_rope.py")
    checker = load_source(checker_path, CHECKER_BLOB, "_ace_exact_derived_rope")
    sources = source_contract(package)
    output = stage / ".derived-rope"
    output.mkdir()
    report = {"schema": "resonance-acestep-initializer-derived-rope/1", "status": "FAIL",
              "scope": "ORIGINAL_INITIALIZATION_PREFIX_ONLY", "product_sha": PRODUCT,
              "worker_sha256": hashlib.sha256(worker.encode("utf-8")).hexdigest(),
              "original_worker_sha256": ORIGINAL_WORKER_SHA,
              "initializer_prefix_bytes": PREFIX_BYTES, "initializer_prefix_sha256": PREFIX_SHA,
              "value_core_git_blob": CORE_BLOB, "derived_checker_git_blob": CHECKER_BLOB,
              "source_files": sources, "files": {}, "models": {},
              "persistent_value_audit": {"run_id": 47235301654, "status": "PREVIOUS_SEPARATE_EXACT_987"},
              "generation": "NOT_RUN", "audio": "NOT_PRODUCED", "quality": "NOT_ATTESTED",
              "loader_kwargs_changed": False, "model_state_changed": False}
    primary = None
    started = time.monotonic()
    try:
        namespace = execute_initializer(worker)
        job, handler, torch = namespace["job"], namespace["handler"], namespace["torch"]
        require(job == {"root": str(root), "stage": str(stage), "package_dir": str(package),
                        "model_name": "acestep-v15-turbo", "device": "cpu", "seed": 42, "threads": 2},
                "The initialization request differs from the original observed settings.")
        require(torch.__version__ == "2.7.1+cpu" and torch.version.cuda is None
                and not torch.cuda.is_available() and torch.get_num_threads() == 2,
                "The original CPU runtime or selected thread count changed.")
        report["initialization_returned"] = True
        report["initialization_status"] = str(namespace["status"])[:4096]
        report["request"] = job
        from transformers.models.qwen3.modeling_qwen3 import Qwen3RotaryEmbedding
        for role, model in (("dit", handler.model), ("text", handler.text_encoder)):
            report["models"][role] = {
                "class": type(model).__module__ + "." + type(model).__name__,
                "origin": loaded_code_origin(role, model, package, stage)}
        try:
            value = checker.audit_original_models(
                handler.model, handler.text_encoder, root, core, torch, Qwen3RotaryEmbedding)
        except checker.DerivedStateMismatch as error:
            report["files"]["derived-rope.json"] = write_json(output / "derived-rope.json", error.report)
            raise
        report["files"]["derived-rope.json"] = write_json(output / "derived-rope.json", value)
        report["derived_modules"] = require_derived_report(value, checker)
        require(source_contract(package) == sources
                and blob(read_bytes(core_path, MAX_SOURCE)) == CORE_BLOB
                and blob(read_bytes(checker_path, MAX_SOURCE)) == CHECKER_BLOB,
                "Original loader, formula or diagnostic source changed during the audit.")
        report["source_unchanged"] = True
        report["status"] = "OBSERVED_EXACT_DERIVED_ROPE"
    except BaseException as error:
        primary = error
        report["error"] = {"type": type(error).__name__, "message": str(error)[:4096]}
        raise
    finally:
        report["elapsed_seconds"] = time.monotonic() - started
        try:
            info = write_json(output / "derived-rope-child.json", report)
        except BaseException as error:
            if primary is None:
                raise
            primary.add_note("Derived-state receipt retention failed: " + type(error).__name__)
    print(json.dumps({"status": report["status"], "scope": report["scope"],
                      "child_report": info, "generation": "NOT_RUN"}, sort_keys=True), flush=True)


def bootstrap(worker, root, stage, path, expected, core_path):
    return ("from pathlib import Path as _P\nfrom hashlib import sha256 as _H\n"
            "_p=" + repr(str(path)) + "\n_r=_P(_p).read_bytes()\n"
            "if len(_r)>262144 or _H(_r).hexdigest()!=" + repr(expected) +
            ": raise ValueError('Derived-state runner source changed')\n"
            "_n={'__name__':'ace_values_child','__file__':_p}\n"
            "exec(compile(_r,_p,'exec',dont_inherit=True),_n)\n"
            "_n['child'](" + repr(worker) + "," + repr(str(root)) + "," +
            repr(str(stage)) + "," + repr(str(core_path)) + ")\n")


def copy_reports(stage, destination):
    source = Path(stage) / ".derived-rope"
    if not source.exists():
        return {"status": "NOT_PRODUCED"}
    source = directory(source)
    retained = (source.stat().st_dev, source.stat().st_ino)
    names = {row.name for row in source.iterdir()}
    require(names <= REPORT_NAMES | {"derived-rope-child.json"} and len(names) <= 2,
            "Unexpected child output is not derived-state evidence.")
    require("derived-rope-child.json" in names, "The original child observation is incomplete.")
    raw = read_bytes(source / "derived-rope-child.json", MAX_REPORT)
    child_report = json.loads(raw)
    files = child_report["files"]
    require(type(files) is dict and set(files) == names - {"derived-rope-child.json"}
            and set(files) <= REPORT_NAMES, "The exact child report inventory differs.")
    all_raw = {"derived-rope-child.json": raw}
    for name, row in files.items():
        value = read_bytes(source / name, MAX_REPORT)
        require(set(row) == {"bytes", "sha256"} and row["bytes"] == len(value)
                and row["sha256"] == hashlib.sha256(value).hexdigest(),
                "Original complete derived-state evidence differs from its child receipt.")
        all_raw[name] = value
    require(sum(map(len, all_raw.values())) <= MAX_TOTAL_REPORTS, "Complete derived-state evidence is too large.")
    destination = Path(destination)
    destination.mkdir()
    for name, value in all_raw.items():
        write_new(destination / name, value)
    require((source.stat().st_dev, source.stat().st_ino) == retained
            and {row.name for row in source.iterdir()} == names
            and all(read_bytes(source / name, MAX_REPORT) == value for name, value in all_raw.items()),
            "Original child evidence changed during retention.")
    return {"status": "RETAINED", "files": {name: {"bytes": len(value), "sha256": hashlib.sha256(value).hexdigest()}
                                            for name, value in all_raw.items()}, "child": child_report}


@contextmanager
def observe_owned_launch(engines, command, rows):
    original_start, original_stop = engines.start_owned_process, engines.stop_owned_process
    expected = tuple(str(item) for item in command)
    selected = {}
    def start(argv, **options):
        match = tuple(argv) == expected
        if match:
            require(not selected and not rows, "Only one exact original owned child is allowed.")
        process = original_start(argv, **options)
        if match:
            selected[id(process)] = (process, options["stderr"], time.monotonic())
        return process
    def stop(process, *args, **kwargs):
        result = original_stop(process, *args, **kwargs)
        saved = selected.pop(id(process), None)
        if saved is not None:
            _, stream, began = saved
            row = {"returncode": process.returncode, "owned_cleanup_completed": result is True,
                   "elapsed_seconds": time.monotonic() - began, "errors": []}
            try:
                position = stream.tell()
                try:
                    size = os.fstat(stream.fileno()).st_size
                    stream.seek(max(0, size - MAX_STDERR))
                    tail = stream.read(MAX_STDERR)
                finally:
                    stream.seek(position)
                row.update(stderr_bytes=size, retained_stderr_bytes=len(tail),
                           stderr_tail_sha256=hashlib.sha256(tail).hexdigest(),
                           stderr_tail=tail.decode("utf-8", "backslashreplace"))
            except Exception as error:
                row["errors"].append({"type": type(error).__name__, "message": str(error)[:2048]})
            rows.append(row)
        return result
    engines.start_owned_process, engines.stop_owned_process = start, stop
    try:
        yield
    finally:
        engines.start_owned_process, engines.stop_owned_process = original_start, original_stop


def installed_identity(product):
    namespace = {}
    exec(runpy.run_path(str(product / "scripts/ci_check.py"))["INSTALLED_IDENTITY"], namespace)
    packages = {name: Path(importlib.import_module(name).__file__).resolve().parent
                for name in ("carr_library", "bootstrap")}
    return namespace["verify_packaged_python"](product, packages)


def observe(args):
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 9)
            and struct.calcsize("P") == 8 and sys.flags.isolated and sys.dont_write_bytecode,
            "Use the original installed product controller role.")
    qualifier = load_source(args.qualifier, QUALIFIER_BLOB, "_ace_values_original_qualifier")
    source = qualifier.source_record(args.product)
    require(source["tree"] == PRODUCT_TREE, "The original product tree differs.")
    count = installed_identity(args.product)
    from carr_library.audio import engines, music
    from carr_library.audio.model_manifest import LocalModelManifest, offline_environment
    from carr_library.audio.runtime import verify_runtime
    require(blob(read_bytes(args.product / "src/carr_library/audio/music.py", MAX_SOURCE)) == MUSIC_BLOB
            and hashlib.sha256(music._ACESTEP_WORKER.encode("utf-8")).hexdigest() == WORKER_SHA,
            "The actual installed original worker differs.")
    worker = music._ACESTEP_WORKER
    initializer_source(worker)
    manifest = LocalModelManifest.load(args.root / "runtime-manifest.json", engine="ace-step",
                                      expected_sha256=args.manifest_sha256)
    admitted = manifest.verify(require_complete=True, require_unlinked=True)
    audio = verify_runtime(args.audio)
    root, work, evidence = directory(args.root), directory(args.work), directory(args.evidence)
    require(manifest.root == root, "The admitted manifest root differs.")
    options = manifest.settings
    require(options["model_name"] == "acestep-v15-turbo" and options.get("device", "cpu") == "cpu"
            and options.get("threads", 2) == 2, "Retain the original initialized model/device/thread settings.")
    package = directory(manifest.directory(options["package_dir"]))
    require(package == root / "runtime/Lib/site-packages", "The original package path differs.")
    stage = work / "derived-rope-stage"
    stage.mkdir()
    stage = directory(stage)
    require(not stage.is_relative_to(root), "The stage must not modify the original companion.")
    runner = Path(__file__).resolve(strict=True)
    runner_raw = read_bytes(runner, MAX_SOURCE)
    core_path = runner.with_name("verify_acestep_loaded_values.py")
    require(blob(read_bytes(core_path, MAX_SOURCE)) == CORE_BLOB, "The held value core differs.")
    checker_path = runner.with_name("verify_acestep_derived_rope.py")
    checker = load_source(checker_path, CHECKER_BLOB, "_ace_parent_derived_rope")
    request = {"root": str(root), "stage": str(stage), "package_dir": str(package),
               "model_name": "acestep-v15-turbo", "device": "cpu", "seed": 42, "threads": 2}
    data = json.dumps(request, ensure_ascii=True).encode("ascii")
    code = bootstrap(worker, root, stage, runner, hashlib.sha256(runner_raw).hexdigest(), core_path)
    command = [engines._binary(manifest.asset(options["python"])), "-I", "-S", "-B", "-u", "-c", code]
    environment = {k: v for k, v in offline_environment().items() if not k.upper().startswith("ACESTEP_")}
    environment.update(ACESTEP_CHECKPOINTS_DIR=str(root / "checkpoints"), ACESTEP_DISABLE_TQDM="1",
        HF_HOME=str(stage / "hf-cache"), TORCH_HOME=str(stage / "torch-cache"),
        TRANSFORMERS_CACHE=str(stage / "transformers-cache"), TMPDIR=str(stage), TEMP=str(stage), TMP=str(stage))
    rows = []
    report = {"schema": "resonance-acestep-derived-rope-native/1", "status": "FAIL",
              "product_sha": PRODUCT, "source": source, "verified_packaged_python_files": count,
              "worker_sha256": WORKER_SHA, "initializer_prefix_sha256": PREFIX_SHA,
              "initializer_prefix_bytes": PREFIX_BYTES, "value_core_git_blob": CORE_BLOB,
              "derived_checker_git_blob": CHECKER_BLOB,
              "persistent_value_audit": {"run_id": 47235301654, "status": "PREVIOUS_SEPARATE_EXACT_987"},
              "runner_sha256": hashlib.sha256(runner_raw).hexdigest(),
              "stdin_sha256": hashlib.sha256(data).hexdigest(), "request": request,
              "scope": "ORIGINAL_INITIALIZATION_PREFIX_ONLY", "owned_workers": rows,
              "runtime_manifest_sha256": manifest.manifest_sha256, "owned_timeout_seconds": OWNED_TIMEOUT,
              "generation": "NOT_RUN", "audio": "NOT_PRODUCED", "quality": "NOT_ATTESTED",
              "product_qualification": "NOT_RUN", "distribution": "NOT_CLEARED",
              "prior_shift_comparison": {"run_id": 47220553464, "mechanical_status": "SUCCESS",
                                         "observed_pcm16_peak": 7, "nonquiet_audio": "NOT_ATTESTED"}}
    primary = None
    try:
        with observe_owned_launch(engines, command, rows):
            result = engines._run(command, data=data, timeout=OWNED_TIMEOUT,
                                  cancelled=lambda: music._stage_budget(stage, lambda: False),
                                  env=environment, cwd=stage)
        require(type(result) is bytes and len(result) <= 4096, "A bounded actual child receipt is required.")
        report["child_stdout"] = json.loads(result)
        require(len(rows) == 1 and rows[0]["returncode"] == 0 and rows[0]["owned_cleanup_completed"]
                and not rows[0]["errors"], "The actual original owned child did not settle successfully.")
        report["child_exit_observed"] = True
    except BaseException as error:
        primary = error
        report["error"] = {"type": type(error).__name__, "message": str(error)[:4096]}
    finally:
        try:
            report["evidence"] = copy_reports(stage, evidence / "derived-rope")
            require(manifest.verify(require_complete=True, require_unlinked=True) == admitted
                    and verify_runtime(args.audio) == audio, "The complete original runtime or audio closure changed.")
            require(installed_identity(args.product) == count
                    and read_bytes(runner, MAX_SOURCE) == runner_raw
                    and blob(read_bytes(core_path, MAX_SOURCE)) == CORE_BLOB
                    and blob(read_bytes(checker_path, MAX_SOURCE)) == CHECKER_BLOB,
                    "The installed product or diagnostic source changed.")
            report["runtime_unchanged"] = True
            report["audio_runtime_unchanged"] = True
            report["installed_product_unchanged"] = True
        except BaseException as error:
            report["finalization_error"] = {"type": type(error).__name__, "message": str(error)[:4096]}
            if primary is None:
                primary = error
            else:
                primary.add_note("Derived-state finalization failed: " + type(error).__name__)
    try:
        if primary is None:
            child_report = report["evidence"]["child"]
            require(child_report["status"] == "OBSERVED_EXACT_DERIVED_ROPE"
                    and child_report["worker_sha256"] == WORKER_SHA
                    and child_report["initializer_prefix_sha256"] == PREFIX_SHA
                    and child_report["value_core_git_blob"] == CORE_BLOB
                    and child_report["derived_checker_git_blob"] == CHECKER_BLOB
                    and set(child_report["models"]) == set(ROLE_COUNTS)
                    and set(child_report["files"]) == REPORT_NAMES
                    and child_report["derived_modules"] == ROLE_COUNTS
                    and child_report["source_unchanged"] is True
                    and child_report["generation"] == "NOT_RUN"
                    and child_report["audio"] == "NOT_PRODUCED",
                    "Require all six exact derived RoPE modules and complete no-forward reports.")
            complete = json.loads(read_bytes(evidence / "derived-rope/derived-rope.json", MAX_REPORT))
            require(require_derived_report(complete, checker) == ROLE_COUNTS,
                    "The retained complete derived-state report differs.")
            receipt = report["child_stdout"]
            require(receipt == {"status": "OBSERVED_EXACT_DERIVED_ROPE", "scope": "ORIGINAL_INITIALIZATION_PREFIX_ONLY",
                                "child_report": report["evidence"]["files"]["derived-rope-child.json"],
                                "generation": "NOT_RUN"}, "Actual stdout differs from the retained child receipt.")
            report["status"] = "OBSERVED_EXACT_DERIVED_ROPE"
    except BaseException as error:
        primary = error
        report["error"] = {"type": type(error).__name__, "message": str(error)[:4096]}
    finally:
        try:
            write_json(evidence / "derived-rope-native.json", report)
            print(json.dumps(report, ensure_ascii=True, sort_keys=True), flush=True)
        except BaseException as error:
            if primary is None:
                raise
            primary.add_note("Native derived-state receipt retention failed: " + type(error).__name__)
    if primary is not None:
        raise primary
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("qualifier", "root", "product", "audio", "work", "evidence"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    return observe(parser.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
