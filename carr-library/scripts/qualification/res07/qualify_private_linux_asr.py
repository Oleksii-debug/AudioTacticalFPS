"""Seal and exercise the exact private V4.3 worker on an explicitly Linux runtime.

No source/model substitution and no Windows qualification is performed here.
Runtime/preparer pins remain frozen. Each run binds the actual installed wheel
to its explicitly selected clean application-source checkout independently.
Keep all arguments, generated manifests and evidence outside public Git.
"""
from __future__ import annotations
import argparse, ast, contextlib, hashlib, importlib.util, io, json, os
from pathlib import Path, PurePosixPath
import re, shutil, stat, sys, time, wave, zipfile

import carr_library
from carr_library import transcription_cli
from carr_library.audio.jobs import verified_reader, regular_file, file_identity
from carr_library.audio.model_manifest import LocalModelManifest, _complete_inventory, _digest_snapshot, local_path
from carr_library.transcription_quality import review_recognized_words

SOURCE = "da31db140372d516362a42b0d638c6a2b9514fd3"
ORIGINAL_SIZE = 37974
ORIGINAL_SHA = "1df2a1694b35bdf69dab614f91f1e8dea99716dfb039182ef5b83ca5ccb46ec9"
PREPARED_SHA = "992f88f3442512afb08be9154210a71d0a3200561e6ae46c1c17b9829ad62a08"
PROTOCOL = "supplied-whisper-v43-hardened-1"
BRIDGE = "carr-library/scripts/supplied_asr_v43_bridge.py"
PREPARATION_SHA256 = "4cd6ce36323e26b9b321e95293c843f2be32728dff15d81a958f08afd06ec9fb"
SOURCE_WHEEL = "carr-library/packaging/source_wheel.py"
SOURCE_WHEEL_SHA256 = "cb970e3ab12efe612dfc12e4afa168211f6a3b32a341129428108e60150e7b1c"

def snapshot(path, maximum):
    path = local_path(path)
    before = regular_file(path)
    if before.st_nlink != 1 or before.st_size > maximum:
        raise ValueError("Expected a bounded independent private input.")
    with verified_reader(path, expected_identity=file_identity(before)) as stream:
        raw = stream.read(maximum + 1)
    if len(raw) != before.st_size or len(raw) > maximum:
        raise ValueError("Private input changed or exceeded its allowance.")
    return raw

def reviewed_module(name, path, expected):
    """Execute only the same bounded helper bytes whose identity was reviewed."""
    path = local_path(path)
    raw = snapshot(path, 256 * 1024)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("A qualification helper differs from its reviewed source identity.")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module

helper = reviewed_module("private_linux_runtime_preparation",
    Path(__file__).with_name("prepare_private_linux_runtime.py"), PREPARATION_SHA256)

def write_bytes(path, raw):
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())

def constants(repo):
    raw = helper.git_bytes(repo, helper.PROBE)
    result = helper.literals(raw)
    for node in ast.parse(raw).body:
        if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "KEYWORDS" for target in node.targets):
            result["KEYWORDS"] = ast.literal_eval(node.value)
    if (result["MODEL_REPOSITORY"] != "Systran/faster-whisper-small"
            or result["MODEL_REVISION"] != "536b0662742c02347bc0e980a01041f333bce120"):
        raise ValueError("The selected public model identity differs.")
    return result

def work_paths(value):
    work = local_path(value)
    marker = json.loads(snapshot(work / "OWNED-WORK.json", 65536))
    if marker.get("source_commit") != SOURCE or marker.get("platform") != "linux":
        raise ValueError("Expected this frozen private Linux workspace.")
    if (sys.platform != "linux" or sys.version_info[:3] != (3,12,16)
            or helper.SOURCE != SOURCE):
        raise ValueError("This is the actual Linux CPython3.12.16 qualification only.")
    return work, local_path(work / "companion")

def current_size(root):
    total = 0
    for directory, children, files in os.walk(root, followlinks=False):
        for name in children:
            info = (Path(directory) / name).lstat()
            if not stat.S_ISDIR(info.st_mode):
                raise ValueError("Private workspace contains a linked directory.")
        for name in files:
            path = Path(directory) / name
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise ValueError("Private workspace contains a linked or special file.")
            total += info.st_size
            if total > helper.LIMIT:
                raise ValueError("The actual private workspace exceeds its1.4GB allowance.")
    return total

def source_git(repository, *arguments):
    executable = shutil.which("git")
    if not executable:
        raise ValueError("The existing Git executable is required.")
    result = helper.run_process(
        [str(Path(executable).resolve(strict=True)), "--no-replace-objects",
         "-C", str(repository), *arguments],
        env=dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL=""),
        owned_tree=True, budget=helper.AudioBudget(timeout=30, max_log_bytes=2 * 1024**2))
    return result.stdout

def require_application_checkout(repository, source_commit):
    if not re.fullmatch("[0-9a-f]{40}", source_commit):
        raise ValueError("Supply the exact full application source commit.")
    root = source_git(repository, "rev-parse", "--show-toplevel").decode("utf-8").strip()
    head = source_git(repository, "rev-parse", "--verify", "HEAD^{commit}").decode("ascii").strip()
    if (local_path(root) != repository or head != source_commit
            or source_git(repository, "status", "--porcelain=v1", "--untracked-files=all")):
        raise ValueError("Use a clean checkout at the selected exact application source commit.")

def application_source_proof(wheel, expected, repository, source_commit):
    repository = local_path(repository)
    require_application_checkout(repository, source_commit)
    frozen = helper.git_bytes(repository, SOURCE_WHEEL)
    selected = source_git(repository, "show", source_commit + ":" + SOURCE_WHEEL)
    if (hashlib.sha256(frozen).hexdigest() != SOURCE_WHEEL_SHA256 or selected != frozen):
        raise ValueError("The selected candidate changes the reviewed source-wheel verifier.")
    verifier = reviewed_module("private_linux_application_source_wheel",
                               repository / SOURCE_WHEEL, SOURCE_WHEEL_SHA256)
    proof = verifier.verify_application_wheel(wheel, repository, source_commit)
    if (proof["source_commit"] != source_commit or proof["wheel_sha256"] != expected
            or not re.fullmatch("[0-9a-f]{40}", proof["source_tree"])):
        raise ValueError("The final application wheel is not bound to the selected source.")
    require_application_checkout(repository, source_commit)
    return proof

def installed_application(wheel, expected, repository, source_commit):
    if not re.fullmatch("[0-9a-f]{64}", expected):
        raise ValueError("Supply the independently recorded final application wheel SHA256.")
    raw = snapshot(wheel, 64 * 1024**2)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("The application wheel differs from its selected final identity.")
    source_proof = application_source_proof(wheel, expected, repository, source_commit)
    package = Path(carr_library.__file__).resolve(strict=True).parent
    if not package.is_relative_to(Path(sys.prefix).resolve(strict=True)) or "site-packages" not in package.parts:
        raise ValueError("The harness must use the actual installed final application.")
    records = {}
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        members = archive.infolist()
        if len(members) > 20000 or sum(item.file_size for item in members) > 128 * 1024**2:
            raise ValueError("Application wheel exceeds its qualification allowance.")
        for item in members:
            if item.is_dir() or not item.filename.startswith("carr_library/"):
                continue
            relative = PurePosixPath(item.filename)
            if (item.orig_filename != item.filename or "\\" in item.filename
                    or any(part in ("", ".", "..") for part in item.filename.split("/"))
                    or relative.is_absolute() or item.filename in records):
                raise ValueError("Unsafe application package member.")
            expected_file = hashlib.sha256(archive.read(item)).hexdigest()
            installed = package.parent.joinpath(*relative.parts)
            actual, _size = _digest_snapshot(installed, require_unlinked=True)
            if actual != expected_file:
                raise ValueError("Installed application package differs from the selected wheel.")
            records[item.filename[len("carr_library/"):]] = actual
    if not records or not {"transcription_cli.py","transcription_service.py","audio/model_manifest.py"} <= set(records):
        raise ValueError("The selected wheel does not contain the current transcription boundary.")
    actual = set()
    for directory, children, files in os.walk(package, followlinks=False):
        children[:] = [name for name in children if name != "__pycache__"]
        for name in children:
            if not stat.S_ISDIR((Path(directory) / name).lstat().st_mode):
                raise ValueError("Installed application package contains a linked directory.")
        for name in files:
            if name.endswith((".pyc", ".pyo")):
                continue
            actual.add((Path(directory) / name).relative_to(package).as_posix())
    if actual != set(records):
        raise ValueError("Installed application package has additional or missing members.")
    return dict(source_commit=source_proof["source_commit"], source_tree=source_proof["source_tree"],
                source_wheel_proof=source_proof, source_wheel_verifier_sha256=SOURCE_WHEEL_SHA256,
                wheel_sha256=expected, package_root=str(package), files=len(records),
                package_inventory_sha256=hashlib.sha256(
                    json.dumps(records, sort_keys=True, separators=(",",":")).encode()).hexdigest())

def seal(args):
    if not args.reviewed_local_inputs:
        raise ValueError("Explicit reviewed-local-inputs acknowledgement is required by the existing manifest contract.")
    work, companion = work_paths(args.work)
    if companion.is_relative_to(args.repo.resolve(strict=True)):
        raise ValueError("Private inputs and runtime must stay outside the public repository.")
    pins = constants(args.repo)
    original, prepared = snapshot(args.original_worker, 512 * 1024), snapshot(args.prepared_worker, 512 * 1024)
    if len(original) != ORIGINAL_SIZE or hashlib.sha256(original).hexdigest() != ORIGINAL_SHA:
        raise ValueError("The original private worker identity differs.")
    if hashlib.sha256(prepared).hexdigest() != PREPARED_SHA:
        raise ValueError("The prepared private worker identity differs.")
    bridge = helper.git_bytes(args.repo, BRIDGE)
    model = local_path(companion / "models/small")
    names = _complete_inventory(model, companion / "runtime-manifest.json", cancelled=lambda: False)
    if names != set(pins["MODEL_FILES"]):
        raise ValueError("The actual Small model contains additional or missing files.")
    for name, (size, expected) in pins["MODEL_FILES"].items():
        actual, measured = _digest_snapshot(model / name, require_unlinked=True)
        if actual != expected or measured != size:
            raise ValueError("The actual Small model differs from the unchanged public pins.")
    provenance = companion / "provenance"
    preparation = json.loads(snapshot(provenance / "linux-runtime-preparation.json", 2 * 1024**2))
    if (preparation.get("source_commit") != SOURCE
            or preparation.get("status") != "DEPENDENCIES_IMPORTED"
            or preparation.get("selected_revision") != pins["MODEL_REVISION"]
            or preparation.get("imports",{}).get("platform") != "linux"):
        raise ValueError("The reviewed Linux runtime preparation is missing.")
    manifest_path = companion / "runtime-manifest.json"
    for path in (manifest_path, companion / "supplied_v43.py", companion / "supplied_asr_v43_bridge.py",
                 provenance / "owner-original.py", provenance / "linux-input-review.json"):
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
    write_bytes(companion / "supplied_v43.py", prepared)
    write_bytes(companion / "supplied_asr_v43_bridge.py", bridge)
    write_bytes(provenance / "owner-original.py", original)
    helper.write_json(provenance / "linux-input-review.json", dict(source_commit=SOURCE,
        original_worker_bytes=ORIGINAL_SIZE, original_worker_sha256=ORIGINAL_SHA,
        prepared_worker_sha256=PREPARED_SHA, bridge_sha256=hashlib.sha256(bridge).hexdigest(),
        model=pins["MODEL_REPOSITORY"], revision=pins["MODEL_REVISION"], model_files=pins["MODEL_FILES"],
        reviewed_local_inputs=True, redistribution_permission="not_granted_by_this_helper",
        supplied_worker_execution="NOT_RUN", windows_execution="NOT_RUN"))
    names = _complete_inventory(companion, manifest_path, cancelled=lambda: False)
    inventory = {name:_digest_snapshot(companion / name, require_unlinked=True)[0] for name in sorted(names)}
    helper.write_json(manifest_path, dict(schema_version=1, engine="supplied-whisper",
        model_id=pins["MODEL_REPOSITORY"], revision=pins["MODEL_REVISION"],
        license="Private owner-supplied V4.3; model: MIT; dependency licenses included",
        files=inventory, license_accepted=True, trusted_weights=True,
        settings=dict(protocol=PROTOCOL, interpreter=preparation["interpreter"],
            worker="supplied_asr_v43_bridge.py", models_dir="models", model="small",
            languages=["en","uk"], devices=["cpu"], compute_types=["int8"], tasks=["transcribe"])))
    manifest = LocalModelManifest.load(manifest_path, engine="supplied-whisper")
    verified = manifest.verify(require_complete=True, require_unlinked=True)
    report = dict(status="SEALED_NOT_EXECUTED", source_commit=SOURCE,
        manifest=str(manifest_path), manifest_sha256=manifest.manifest_sha256, inventory=verified,
        actual_workspace_bytes=current_size(work), supplied_worker_execution="NOT_RUN", windows_execution="NOT_RUN")
    helper.write_json(work / "linux-sealed-preparation.json", report)
    print(json.dumps(report, indent=2))

class BoundedText(io.StringIO):
    def __init__(self, limit=4 * 1024**2):
        super().__init__()
        self.limit, self.total = limit, 0
    def write(self, text):
        self.total += len(text.encode("utf-8"))
        if self.total > self.limit:
            raise ValueError("CLI diagnostic allowance exceeded.")
        return super().write(text)

def admitted_speech_fixture(args, work):
    if (args.speech_fixture_manifest is None or args.speech_fixture_sha256 is None
            or not re.fullmatch("[0-9a-f]{64}", args.speech_fixture_sha256)):
        raise ValueError("Select both the reviewed public speech-fixture manifest and its SHA256.")
    manifest_path = local_path(args.speech_fixture_manifest)
    raw = snapshot(manifest_path, 4 * 1024**2)
    if hashlib.sha256(raw).hexdigest() != args.speech_fixture_sha256:
        raise ValueError("The selected public speech-fixture manifest differs.")
    value = json.loads(raw)
    archive_sha = "a50cb45f355b7af1f6d758c1b360717877ba0a398cc8cbe6d2a7a3a26e225992"
    executable_sha = "62434b91590bd22b7245a9838160d79d2b24339341a79d2ee52fd3692893ed3a"
    library_sha = "a18ed1133dd1594f9d076ecdf8eec51c87d9138d879de0f1516417a2679d5ecf"
    if (not isinstance(value,dict)
            or set(value) != {"schema","source_archive_sha256","source_archive_bytes",
                "native_file_count","native_bytes","executable","library","data_directory","files"}
            or value.get("schema") != "res07-espeak-fixture-v1"
            or value.get("source_archive_sha256") != archive_sha
            or value.get("source_archive_bytes") != 26460462
            or value.get("native_file_count") != 367 or value.get("native_bytes") != 72531467
            or value.get("executable") != "espeak-ng"
            or value.get("library") != "libespeak-ng.so.1"
            or value.get("data_directory") != "espeak-ng-data"):
        raise ValueError("The selected public fixture differs from the reviewed native release.")
    base = local_path(manifest_path.parent)
    native = local_path(base / "native")
    archive = local_path(base / "downloads/piper_linux_x86_64.tar.gz")
    actual, size = _digest_snapshot(archive, require_unlinked=True)
    if actual != archive_sha or size != 26460462:
        raise ValueError("The actual public fixture archive differs from the immutable release.")
    files = value["files"]
    if not isinstance(files,dict) or len(files) != 367:
        raise ValueError("The public fixture inventory is incomplete.")
    names = _complete_inventory(native, manifest_path, cancelled=lambda: False)
    if names != set(files):
        raise ValueError("The public fixture has additional or missing native files.")
    total = 0
    for name in sorted(names):
        row = files[name]
        if (not isinstance(row,dict) or set(row) != {"bytes","sha256"}
                or type(row["bytes"]) is not int or row["bytes"] < 0
                or not isinstance(row["sha256"],str)
                or not re.fullmatch("[0-9a-f]{64}",row["sha256"])):
            raise ValueError("Invalid public fixture inventory entry.")
        actual, size = _digest_snapshot(native / name, require_unlinked=True)
        if actual != row["sha256"] or size != row["bytes"]:
            raise ValueError("The actual public speech-fixture bytes differ.")
        total += size
    executable = local_path(native / "espeak-ng")
    library = local_path(native / "libespeak-ng.so.1")
    data = local_path(native / "espeak-ng-data")
    if (total != 72531467 or _digest_snapshot(executable,require_unlinked=True) != (executable_sha,32776)
            or _digest_snapshot(library,require_unlinked=True) != (library_sha,580648)
            or not os.access(executable,os.X_OK) or not data.is_dir()):
        raise ValueError("The public speech-fixture executable, library or data directory differs.")
    peak = current_size(work) + total + 26460462 + len(raw) + helper.RESERVE
    if peak > helper.LIMIT:
        raise ValueError("The joint ASR and public speech-fixture peak exceeds the unchanged allowance.")
    # Scope native loader/data settings to this public fixture process only.
    # The parent and the later private ASR worker keep the existing loader-variable scrub.
    environment = dict(os.environ)
    environment.update(LD_LIBRARY_PATH=str(native), ESPEAK_DATA_PATH=str(data))
    receipt = dict(schema=value["schema"], manifest=str(manifest_path),
        manifest_sha256=args.speech_fixture_sha256, source_archive_sha256=archive_sha,
        source_archive_bytes=26460462, native_files=len(files), native_bytes=total,
        inventory_sha256=hashlib.sha256(
            json.dumps(files,sort_keys=True,separators=(",",":")).encode()).hexdigest(),
        executable=str(executable), executable_sha256=executable_sha,
        library_sha256=library_sha, data_directory=str(data),
        fixture_only_loader_environment=True, joint_peak_reserved_bytes=peak)
    return executable, environment, receipt

def run(args):
    work, companion = work_paths(args.work)
    pins = constants(args.repo)
    app = installed_application(args.application_wheel, args.application_sha256,
                                args.repo, args.application_source_commit)
    app["frozen_boundary_source_commit"] = SOURCE
    app["source_bound_files"] = []
    for relative in ("transcription_cli.py","transcription_service.py","transcription_receipt.py",
                     "audio/model_manifest.py","audio/capture_process.py"):
        frozen = helper.git_bytes(args.repo, "carr-library/src/carr_library/" + relative)
        if snapshot(Path(app["package_root"]) / relative, 2 * 1024**2) != frozen:
            raise ValueError("Installed transcription boundary differs from the frozen final source.")
        app["source_bound_files"].append(relative)
    evidence = work / "actual-linux-qualification"
    evidence.mkdir(mode=0o700)
    data, temp = evidence / "library", evidence / "temporary"
    data.mkdir(mode=0o700)
    temp.mkdir(mode=0o700)
    for key in tuple(os.environ):
        if key in {"PYTHONHOME","PYTHONPATH","LD_PRELOAD","LD_LIBRARY_PATH","LD_AUDIT"}:
            os.environ.pop(key)
    os.environ.update(TMPDIR=str(temp), TEMP=str(temp), TMP=str(temp),
        HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
        DO_NOT_TRACK="1", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
    import tempfile
    tempfile.tempdir = None
    manifest_path = companion / "runtime-manifest.json"
    manifest = LocalModelManifest.load(manifest_path, engine="supplied-whisper",
                                       expected_sha256=args.runtime_sha256)
    preparation = json.loads(snapshot(companion / "provenance/linux-runtime-preparation.json", 2 * 1024**2))
    expected_settings = dict(protocol=PROTOCOL, interpreter=preparation["interpreter"],
        worker="supplied_asr_v43_bridge.py", models_dir="models", model="small",
        languages=["en","uk"], devices=["cpu"], compute_types=["int8"], tasks=["transcribe"])
    expected_files = {"supplied_v43.py":PREPARED_SHA, "provenance/owner-original.py":ORIGINAL_SHA,
        "supplied_asr_v43_bridge.py":hashlib.sha256(helper.git_bytes(args.repo,BRIDGE)).hexdigest()}
    expected_files.update({"models/small/" + name:checksum
                          for name, (_size,checksum) in pins["MODEL_FILES"].items()})
    listed = dict(manifest.files)
    if (manifest.model_id != pins["MODEL_REPOSITORY"] or manifest.revision != pins["MODEL_REVISION"]
            or manifest.settings != expected_settings
            or any(listed.get(name) != expected for name,expected in expected_files.items())):
        raise ValueError("The sealed runtime substitutes a worker, model or protocol.")
    manifest.verify(require_complete=True, require_unlinked=True)
    sequence = 0
    calls = []
    def cli(arguments, expected=0):
        nonlocal sequence
        sequence += 1
        output, errors = BoundedText(), BoundedText()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = transcription_cli.main(["--data-dir",str(data),*arguments])
        prefix = evidence / ("%02d-%s" % (sequence,arguments[0]))
        write_bytes(prefix.with_suffix(".stdout.json"), output.getvalue().encode("utf-8"))
        write_bytes(prefix.with_suffix(".stderr.jsonl"), errors.getvalue().encode("utf-8"))
        calls.append(dict(command=arguments[0], returncode=code))
        if code != expected:
            raise RuntimeError("The actual installed CLI returned an unexpected result: " + arguments[0])
        return json.loads(output.getvalue()) if output.getvalue().strip() else None, errors.getvalue()
    report = dict(status="RUNNING", application_source_commit=app["source_commit"],
        application_source_tree=app["source_tree"], runtime_source_commit=SOURCE, application=app,
        platform=sys.platform, manifest_sha256=manifest.manifest_sha256,
        original_worker_sha256=ORIGINAL_SHA, prepared_worker_sha256=PREPARED_SHA,
        selected_model=pins["MODEL_REPOSITORY"], selected_revision=pins["MODEL_REVISION"],
        supplied_worker_execution="NOT_RUN", windows_execution="NOT_RUN",
        ukrainian_acoustic_qualification="NOT_RUN", cuda="NOT_RUN", nvda="NOT_RUN",
        network_scope="Existing bridge audit and offline flags; no kernel-level egress claim")
    started = time.monotonic()
    try:
        inspected, _ = cli(["inspect-runtime","--manifest",str(manifest_path)])
        if inspected["manifest_sha256"] != manifest.manifest_sha256 or inspected["executed"] is not False:
            raise ValueError("Runtime inspection did not preserve the explicit selection.")
        registered, _ = cli(["register-runtime","--manifest",str(manifest_path),
            "--reviewed-sha256",manifest.manifest_sha256,"--name","Private Linux same-worker qualification"])
        profile = registered["id"]
        if args.speech_fixture_manifest is not None or args.speech_fixture_sha256 is not None:
            executable, fixture_environment, fixture_receipt = admitted_speech_fixture(args, work)
            report["speech_fixture"] = fixture_receipt
        else:
            espeak = shutil.which("espeak")
            if not espeak:
                raise RuntimeError("Existing local eSpeak is required for the harmless public speech fixture.")
            executable = local_path(Path(espeak).resolve(strict=True))
            fixture_environment = dict(os.environ)
        audio = evidence / "public-english-speech.wav"
        helper.run_checked([str(executable),"-v","en-us","-s","145","-w",str(audio),pins["PHRASE"]],
                           fixture_environment, evidence / "speech-generation.log")
        with wave.open(str(audio),"rb") as stream:
            channels, width, rate, frames = (stream.getnchannels(),stream.getsampwidth(),
                                            stream.getframerate(),stream.getnframes())
            if channels != 1 or width != 2 or not 8000 <= rate <= 48000 or not 1 < frames/rate <= 120:
                raise ValueError("The generated public audio is not the expected bounded PCM speech.")
            pcm = stream.readframes(frames)
            if len(pcm) != frames * channels * width or not any(pcm):
                raise ValueError("The public speech fixture is empty or truncated.")
        report["public_audio"] = dict(sha256=helper.digest(audio), bytes=audio.stat().st_size,
            seconds=frames/rate, phrase=pins["PHRASE"], generator_sha256=helper.digest(executable))
        prepared, _ = cli(["submit",str(audio),"--profile",profile,"--model","small","--language","en",
            "--device","cpu","--compute-type","int8","--task","transcribe","--beam-size","1",
            "--parallel-files","1","--output-mode","separate","--no-vad","--no-previous-text",
            "--format","txt","--format","srt","--format","vtt","--format","json"])
        identity = prepared["id"]
        completed, _ = cli(["run",identity,"--profile",profile,"--timeout","900"])
        status, _ = cli(["status",identity])
        verified, _ = cli(["verify",identity])
        outputs, _ = cli(["outputs",identity])
        if (status["recorded_state"] != "complete" or completed["input_count"] != 1
                or completed["output_count"] != 4
                or {row["format"] for row in outputs["outputs"]} != {"txt","srt","vtt","json"}):
            raise ValueError("The real worker did not complete all requested outputs.")
        if completed["completion_sha256"] != verified["completion_sha256"]:
            raise ValueError("Independent retained verification differs.")
        txt = next(row["path"] for row in outputs["outputs"] if row["format"] == "txt")
        reading, _ = cli(["read",identity,"--output",txt])
        matched = sorted(pins["KEYWORDS"] & set(re.findall("[a-z]+",reading["text"].lower())))
        if not reading["text"].strip() or len(matched) < 5:
            raise ValueError("Actual private-worker recognition did not recover the public phrase.")
        report.update(supplied_worker_execution="PASS", model_inference="PASS", job_id=identity,
            completion_sha256=completed["completion_sha256"], matched_keywords=matched, minimum_keywords=5,
            word_comparison=review_recognized_words(pins["PHRASE"],reading["text"]))
        before, _ = cli(["jobs"])
        config = companion / "models/small/config.json"
        raw, stamp = snapshot(config, 65536), config.stat()
        try:
            with config.open("r+b") as stream:
                stream.write(bytes([raw[0] ^ 1]))
                stream.flush()
                os.fsync(stream.fileno())
            os.utime(config, ns=(stamp.st_atime_ns,stamp.st_mtime_ns))
            _result, denied = cli(["submit",str(audio),"--profile",profile], expected=1)
            if "Checksum mismatch for local asset" not in denied:
                raise ValueError("The changed-model negative case failed for an unrelated reason.")
        finally:
            with config.open("r+b") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.utime(config, ns=(stamp.st_atime_ns,stamp.st_mtime_ns))
        after, _ = cli(["jobs"])
        if before != after:
            raise ValueError("A changed model unexpectedly prepared a new job.")
        manifest.verify(require_complete=True, require_unlinked=True)
        report["changed_model_rejected_before_prepare"] = "PASS"
        hidden = work / "companion-temporarily-unavailable"
        if hidden.exists() or hidden.is_symlink():
            raise FileExistsError(hidden)
        companion.rename(hidden)
        try:
            saved, _ = cli(["read",identity,"--output",txt])
            if saved["text"] != reading["text"] or saved["runtime_current_verified"] is not False:
                raise ValueError("Saved text did not remain independent of the absent runtime.")
            exported, _ = cli(["export",identity,"--output",str(evidence / "independent-export")])
            if exported["status"] != "complete" or exported["files"] != 4:
                raise ValueError("Saved output export was incomplete.")
        finally:
            hidden.rename(companion)
        manifest.verify(require_complete=True, require_unlinked=True)
        report.update(status="PASS", saved_read_export_without_runtime="PASS",
            runtime_unchanged_after_execution="PASS", elapsed_seconds=time.monotonic()-started,
            calls=calls, actual_workspace_bytes=current_size(work),
            scope="Actual original prepared worker, declared Linux CPU/int8 runtime, generated English speech, four formats and admission/history negatives")
    except BaseException as error:
        report.update(status="FAIL", failure_type=type(error).__name__, message=str(error),
                      calls=calls, elapsed_seconds=time.monotonic()-started)
        helper.write_json(evidence / "qualification.json", report)
        raise
    helper.write_json(evidence / "qualification.json", report)
    print(json.dumps({key:report[key] for key in ("status","scope","application_source_commit","application_source_tree","runtime_source_commit","manifest_sha256",
        "completion_sha256","supplied_worker_execution","windows_execution","elapsed_seconds")},indent=2))

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command",required=True)
    for name in ("seal","run"):
        command = commands.add_parser(name)
        command.add_argument("--repo",type=Path,required=True)
        command.add_argument("--work",type=Path,required=True)
        if name == "seal":
            command.add_argument("--original-worker",type=Path,required=True)
            command.add_argument("--prepared-worker",type=Path,required=True)
            command.add_argument("--reviewed-local-inputs",action="store_true")
        else:
            command.add_argument("--application-wheel",type=Path,required=True)
            command.add_argument("--application-sha256",required=True)
            command.add_argument("--application-source-commit",required=True)
            command.add_argument("--runtime-sha256",required=True)
            command.add_argument("--speech-fixture-manifest",type=Path)
            command.add_argument("--speech-fixture-sha256")
    args = parser.parse_args()
    return seal(args) if args.command == "seal" else run(args)

if __name__ == "__main__":
    main()
