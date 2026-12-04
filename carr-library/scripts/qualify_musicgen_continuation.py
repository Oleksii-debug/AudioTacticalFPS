"""Observe the original canonical MusicGen 25s checkpoint and 5s continuation.

This qualification uses two separate controller processes. The original worker,
model/runtime bytes, callback cancellation, per-worker limit and PCM conversion
remain unchanged. It does not attest listening, live-worker cancellation, a GUI,
distribution eligibility, or a completed installer.
"""
from __future__ import annotations

import argparse
from array import array
import base64
from contextlib import contextmanager, ExitStack
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time

PRODUCT = "2d67f6b5c4ab429462bb3185cb9462656551ef73"
PRODUCT_TREE = "e480786e9cec0792e767a251bcd83f42cb8402de"
PREPARER = "80dfea28d6b38324f2b93090ec6f95e20326a032"
SETUP = "4cf8932531fab87f0cd7cd00450e3da230f59373"
MUSIC = "2918ce6962e3f017f4cd40d359ac4bba4d785c9e"
RATE = 48000
FIRST_FRAMES = 25 * RATE
FINAL_FRAMES = 30 * RATE
SEED = 107
MAX_SMALL = 2 * 1024**2
MAX_PCM = 8 * 1024**2
SCHEMA = "resonance.canonical-musicgen-continuation/1"
IDENTITY_BLOB = "dccdbc8e1fd2ad90d9ff47a254c0b88e2c65db7f"
INSTALLED_SCHEMA = "resonance.musicgen-continuation-installed/1"
INSTALLED_FILES = 480


def require(value, message):
    if not value:
        raise ValueError(message)


def decode(raw):
    def pairs(rows):
        value = {}
        for key, item in rows:
            require(key not in value, "Duplicate JSON field.")
            value[key] = item
        return value
    return json.loads(raw, object_pairs_hook=pairs,
        parse_constant=lambda item: (_ for _ in ()).throw(ValueError("Nonfinite JSON.")))


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_nlink)


def directory(path):
    path = Path(path).absolute()
    for item in (*reversed(path.parents), path):
        info = item.lstat()
        require(stat.S_ISDIR(info.st_mode) and not item.is_symlink()
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Expected an ordinary owned directory.")
    return path


def snapshot(path, maximum=MAX_SMALL):
    path = Path(path).absolute()
    directory(path.parent)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and not path.is_symlink() and not getattr(before, "st_file_attributes", 0) & 0x400
            and 0 <= before.st_size <= maximum, "Expected a bounded ordinary file.")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb", buffering=0) as held:
        require(identity(os.fstat(held.fileno())) == identity(before), "Input changed before read.")
        raw = held.read(maximum + 1)
        require(len(raw) == before.st_size, "Input length changed during read.")
        held.seek(0)
        second = hashlib.sha256()
        count = 0
        while block := held.read(65536):
            count += len(block)
            require(count <= before.st_size, "Held input grew.")
            second.update(block)
        require(count == len(raw) and second.hexdigest() == hashlib.sha256(raw).hexdigest()
                and identity(os.fstat(held.fileno())) == identity(before)
                and identity(path.lstat()) == identity(before), "Held input bytes changed.")
    return raw, {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def fingerprint(path, maximum):
    path = Path(path).absolute()
    directory(path.parent)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and not path.is_symlink()
            and not getattr(before, "st_file_attributes", 0) & 0x400
            and 0 < before.st_size <= maximum, "Expected a bounded ordinary executable.")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb", buffering=0) as held:
        require(identity(os.fstat(held.fileno())) == identity(before), "Executable changed before read.")
        hashes = []
        for _ in range(2):
            held.seek(0)
            digest, count = hashlib.sha256(), 0
            while block := held.read(65536):
                count += len(block)
                require(count <= before.st_size, "Held executable grew.")
                digest.update(block)
            require(count == before.st_size, "Held executable was truncated.")
            hashes.append(digest.hexdigest())
        require(hashes[0] == hashes[1]
                and identity(os.fstat(held.fileno())) == identity(before)
                and identity(path.lstat()) == identity(before), "Held executable changed.")
    return {"bytes": before.st_size, "sha256": hashes[0]}


def write_new(path, value):
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2,
                      allow_nan=False) + "\n").encode("utf-8")
    require(len(raw) <= 8 * 1024**2, "The bounded native observation is oversized.")
    directory(Path(path).parent)
    with Path(path).open("xb", buffering=0) as output:
        output.write(raw)
        output.flush()
        os.fsync(output.fileno())
    require(snapshot(path, 8 * 1024**2)[0] == raw, "Written observation changed.")


def source_snapshot(product):
    product = directory(product)
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=product, timeout=20)
    require(git("rev-parse", "HEAD").decode().strip() == PRODUCT
            and git("rev-parse", "HEAD^{tree}").decode().strip() == PRODUCT_TREE,
            "Use the original canonical product, not the diagnostic checkout.")
    require(not git("status", "--porcelain", "--untracked-files=normal").strip(),
            "The original product checkout changed.")
    entries = {}
    for item in git("ls-tree", "--full-tree", "-r", "-z", "HEAD").split(b"\0"):
        if item:
            header, name = item.split(b"\t", 1)
            mode, kind, sha = header.decode("ascii").split()
            require(mode == "100644" and kind == "blob", "Unexpected original source entry.")
            entries[name.decode("utf-8")] = sha
    require(len(entries) == 4143, "The complete canonical source inventory changed.")
    selected = {p: sha for p, sha in entries.items()
                if p.startswith(("carr-library/src/carr_library/", "carr-library/bootstrap/"))}
    require(len(selected) == 556 and sum(p.endswith(".py") for p in selected) == 482,
            "The complete canonical production inventory changed.")
    rows = {}
    for relative, sha in sorted(selected.items()):
        raw, row = snapshot(product / relative)
        require(blob(raw) == sha, "An original production source file changed: " + relative)
        rows[relative] = row
    for relative, sha in (
            ("scripts/prepare_musicgen_windows_runtime.py", PREPARER),
            ("packaging/setup_musicgen_models.py", SETUP),
            ("src/carr_library/audio/music.py", MUSIC)):
        require(blob(snapshot(product / "carr-library" / relative)[0]) == sha,
                "A required original MusicGen source helper changed.")
    return rows


def load_script(name, path, expected):
    raw, _ = snapshot(path)
    require(blob(raw) == expected, "The original preparation helper changed.")
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None, "Cannot describe the original helper.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    exec(compile(raw, str(path), "exec", dont_inherit=True), module.__dict__)
    require(snapshot(path)[0] == raw, "The original helper changed while imported.")
    return module


def pcm_snapshot(path, ffmpeg, *, frames=None, rate=RATE):
    raw, row = snapshot(path, MAX_PCM)
    info = ffmpeg.wav_info(path)
    require(info.channels == 1 and info.rate == rate
            and info.data_size == info.frames * 2
            and (frames is None or info.frames == frames),
            "The original PCM geometry differs from the selected phase.")
    require(snapshot(path, MAX_PCM)[0] == raw, "PCM changed during its original parser check.")
    pcm = raw[info.data_offset:info.data_offset + info.data_size]
    require(len(pcm) == info.data_size, "PCM payload was truncated.")
    values = array("h")
    values.frombytes(pcm)
    if sys.byteorder != "little":
        values.byteswap()
    mean = sum(values) / len(values) if values else 0.0
    square = sum(value * value for value in values) / len(values) if values else 0.0
    return {**row, "frames": info.frames, "sample_rate": info.rate, "channels": 1,
        "pcm_sha256": hashlib.sha256(pcm).hexdigest(),
        "peak_pcm16": max(map(abs, values), default=0),
        "rms_pcm16": math.sqrt(square), "mean_pcm16": mean,
        "ac_rms_pcm16": math.sqrt(max(0.0, square - mean * mean))}, pcm


def checked_checkpoint(output, ffmpeg, *, complete):
    workspace = directory(output.with_name(output.stem + ".music-work"))
    state_raw, state_identity = snapshot(workspace / "state.json")
    state = decode(state_raw)
    count = 2 if complete else 1
    require(type(state) is dict and set(state) == {"schema_version", "settings_sha256", "settings", "chunks"}
            and type(state["schema_version"]) is int and state["schema_version"] == 1
            and set(state["chunks"]) == {str(i) for i in range(count)},
            "The original checkpoint does not contain exactly the accepted chunks.")
    settings = state["settings"]
    require(state["settings_sha256"] == hashlib.sha256(json.dumps(settings, sort_keys=True,
                separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
            and settings["engine"] == "musicgen" and settings["frames"] == FINAL_FRAMES
            and settings["sample_rate"] == RATE and settings["seed"] == SEED
            and type(settings) is dict and set(settings) == {
                "version", "engine", "frames", "sample_rate", "mood", "tempo", "seed",
                "gain", "ffmpeg_sha256", "build_sha256", "model",
                "musicgen_receipt_revision", "musicgen_context_revision"}
            and settings["version"] == "procedural-score-1"
            and settings["mood"] == "bright" and settings["tempo"] == 100
            and settings["gain"] == .18
            and settings["musicgen_receipt_revision"] == 2
            and settings["musicgen_context_revision"] == 1,
            "The retained checkpoint belongs to another original render request.")
    allowed = {"state.json"} | {"part-%08d.wav" % i for i in range(count)}
    require({p.name for p in workspace.iterdir()} == allowed,
            "The accepted checkpoint contains an unexpected residual file.")
    chunks, payloads, parent = [], [], None
    for number in range(count):
        name = "part-%08d.wav" % number
        observed, payload = pcm_snapshot(workspace / name, ffmpeg,
            frames=FIRST_FRAMES if number == 0 else FINAL_FRAMES - FIRST_FRAMES)
        row = state["chunks"][str(number)]
        require(type(row) is dict and set(row) == {"frames", "sha256", "parent_sha256"}
                and type(row["frames"]) is int and row["frames"] == observed["frames"]
                and row["sha256"] == observed["sha256"] and row["parent_sha256"] == parent,
                "Accepted chunk bytes or continuation parent differ from original state.")
        chunks.append({"name": name, **observed, "parent_sha256": parent})
        payloads.append(payload)
        parent = observed["sha256"]
    return {"state": state, "state_file": state_identity, "chunks": chunks}, payloads


def record_error(error):
    return {"class": type(error).__name__, "message": str(error)[:4096]}


def stream_record(stream, maximum):
    position = stream.tell()
    try:
        stream.seek(0, os.SEEK_END)
        stream.seek(0)
        raw = stream.read(maximum + 1)
        require(len(raw) <= maximum, "Original worker diagnostics exceed their original cap.")
        return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                "encoding": "EXACT_RAW_BASE64", "base64": base64.b64encode(raw).decode("ascii")}
    finally:
        stream.seek(position)


@contextmanager
def observe_worker(music, engines, executable, root, phase, expected_context, ffmpeg, report):
    """Delegate exact argv/kwargs once; read original streams only after owned stop."""
    original_run = music._run
    original_start, original_stop = engines.start_owned_process, engines._stop
    require(original_run is engines._run, "Original synchronous worker alias changed.")
    expected = (str(executable), "-I", "-B", "-u", "-c", music._MUSICGEN_WORKER)
    active = [None]
    records = report["workers"]

    def started(command, **kwargs):
        process = original_start(command, **kwargs)
        if active[0] is not None and tuple(command) == expected:
            try:
                active[0]["process"] = process
                active[0]["streams"] = (kwargs["stdout"], kwargs["stderr"])
                active[0]["row"]["pid"] = process.pid
                active[0]["row"]["owner_class"] = type(process).__module__ + "." + type(process).__name__
            except BaseException as error:
                active[0]["row"]["observation_error"] = record_error(error)
        return process

    def stopped(process):
        result = original_stop(process)
        selected = active[0]
        if selected is not None and selected.get("process") is process:
            row = selected["row"]
            row["owned_family_quiescent"] = result is True
            row["exit_code"] = process.returncode
            try:
                row["stdout"] = stream_record(selected["streams"][0], engines.MAX_LOG_BYTES)
                row["stderr"] = stream_record(selected["streams"][1], engines.MAX_LOG_BYTES)
            except BaseException as error:
                row["observation_error"] = record_error(error)
        return result

    def observed(command, **kwargs):
        if tuple(map(str, command)) != expected:
            return original_run(command, **kwargs)
        require(active[0] is None and len(records) == 0,
                "Each independent phase may launch exactly one original MusicGen worker.")
        data = kwargs.get("data")
        require(type(data) is bytes and len(data) <= 65536, "Unexpected original worker input.")
        request = decode(data)
        require(type(request) is dict and set(request) == {
                    "root", "device", "seed", "duration", "previous", "prompt", "output"}
                and request["root"] == str(root) and request["device"] == "cpu"
                and type(request["seed"]) is int and request["seed"] == SEED + (phase == "resume")
                and request["duration"] == (25.0 if phase == "first" else 5.0)
                and request["prompt"] == music._prompt("bright", 100, None)
                and kwargs.get("timeout") == 3600 and Path(kwargs["cwd"]) == root,
                "The original worker request differs from this fixed continuation case.")
        row = {"request": request, "stdin_bytes": len(data),
               "stdin_sha256": hashlib.sha256(data).hexdigest(), "pid": None,
               "owned_family_quiescent": False, "streams_closed": False}
        records.append(row)
        if phase == "first":
            require(request["previous"] is None and expected_context is None,
                    "The initial worker must have no continuation input.")
        else:
            require(type(request["previous"]) is str and expected_context is not None,
                    "The resumed worker must use the original bounded continuation input.")
            context, payload = pcm_snapshot(Path(request["previous"]), ffmpeg, frames=5 * RATE)
            require(payload == expected_context,
                    "The actual worker context differs from the last five seconds of the accepted parent.")
            row["context"] = context
        selected = {"row": row}
        active[0] = selected
        started_at = time.monotonic()
        try:
            result = original_run(command, **kwargs)
            if type(result) is bytes and len(result) <= 1024:
                row["returned_receipt"] = {"bytes": len(result), "sha256": hashlib.sha256(result).hexdigest(),
                    "encoding": "EXACT_RAW_BASE64", "base64": base64.b64encode(result).decode("ascii")}
            else:
                row["observation_error"] = {"class": "ReceiptObservationRefused",
                    "message": "Original worker result is not at most1024 bytes; original receiver still validates it."}
            return result
        except BaseException as error:
            row["original_error"] = record_error(error)
            raise
        finally:
            row["elapsed_seconds"] = time.monotonic() - started_at
            row["streams_closed"] = all(s.closed for s in selected.get("streams", ())) \
                and len(selected.get("streams", ())) == 2
            active[0] = None

    music._run, engines.start_owned_process, engines._stop = observed, started, stopped
    try:
        yield
    finally:
        altered = (music._run is not observed or engines.start_owned_process is not started
                   or engines._stop is not stopped)
        music._run, engines.start_owned_process, engines._stop = original_run, original_start, original_stop
        report["observer_restored"] = True
        if altered:
            report["observer_error"] = "A scoped diagnostic binding was replaced."
            if sys.exception() is None:
                raise ValueError(report["observer_error"])


def validate_worker(row):
    require(row.get("pid") is not None and row.get("exit_code") == 0
            and row.get("owned_family_quiescent") is True and row.get("streams_closed") is True
            and "original_error" not in row and "observation_error" not in row
            and row.get("owner_class") == "carr_library.audio.windows_job.JobProcess",
            "The actual original worker did not return with closed streams and native-owned cleanup.")


def qualify(args):
    require(sys.platform == "win32" and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and sys.flags.isolated and sys.dont_write_bytecode,
            "Use the explicitly isolated owned Windows qualification process.")
    product = directory(args.product)
    temporary = directory(Path(os.environ["RUNNER_TEMP"]).resolve(strict=True))
    expected_work = temporary / ("resonance-musicgen-continuation-" + os.environ["GITHUB_RUN_ID"]
                                  + "-" + os.environ["GITHUB_RUN_ATTEMPT"])
    work = directory(args.work)
    require(work == expected_work, "Use this run's exact existing disposable work directory.")
    evidence = directory(work / "evidence")
    output = work / "authored/continuation30.wav"
    if args.phase == "first":
        require(not os.path.lexists(output.parent), "The initial authored output directory already exists.")
        output.parent.mkdir(mode=0o700)
    else:
        directory(output.parent)
    require(not os.path.lexists(output) and not os.path.lexists(output.with_suffix(".music.json")),
            "The fixed final output must not exist before either controlled phase.")
    report = {"schema": SCHEMA, "status": "FAIL", "phase": args.phase,
        "product_commit": PRODUCT, "product_tree": PRODUCT_TREE,
        "workflow_commit": os.environ["GITHUB_SHA"], "run_id": os.environ["GITHUB_RUN_ID"],
        "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"], "controller_pid": os.getpid(),
        "workers": [], "listening": "NOT_RUN", "gui": "NOT_RUN",
        "live_worker_cancellation": "NOT_RUN", "distribution": "NOT_QUALIFIED",
        "retained_audio": "NOT_SELECTED", "model_native_payload_uploads": "NONE"}
    primary = None
    before = None
    setup = None
    manifest = None
    code_raw = None
    input_baseline = False
    source = product / "carr-library"
    try:
        before = source_snapshot(product)
        report["production_before"] = before
        installed_bundle = getattr(args, "bundle", None)
        if installed_bundle is None:
            sys.path.insert(0, str(source / "src"))
        from carr_library.audio import engines, ffmpeg, model_manifest, music
        if installed_bundle is None:
            require(Path(music.__file__).resolve() == (source / "src/carr_library/audio/music.py").resolve(),
                    "The active music module is not the original product.")
        else:
            require(Path(music.__file__).resolve() == (
                    installed_bundle / ".venv/Lib/site-packages/carr_library/audio/music.py").resolve(),
                    "A source module shadowed the actual installed MusicGen adapter.")
        report["execution_context"] = "INSTALLED_FINAL_CORE" if installed_bundle is not None else "PRODUCT_SOURCE"
        preparer = load_script("_canonical_musicgen_original_preparer",
            source / "scripts/prepare_musicgen_windows_runtime.py", PREPARER)
        setup = load_script("_canonical_musicgen_original_model_setup",
            source / "packaging/setup_musicgen_models.py", SETUP)
        companion = directory(work / "code-companion")
        code_root = directory(companion / "code")
        model_root = directory(work / "prepared-musicgen")
        code_raw, code_id = snapshot(companion / "runtime-code.json", model_manifest.MAX_MODEL_MANIFEST_BYTES)
        require(re.fullmatch(r"[0-9a-f]{64}", args.code_sha256 or "")
                and code_id["sha256"] == args.code_sha256,
                "The complete code receipt differs from the hash retained before weight acquisition.")
        code = decode(code_raw)
        require(code.get("schema") == "resonance.musicgen-code/1" and code.get("source_commit") == PRODUCT
                and preparer.code_inventory(code_root, model_manifest) == code["files"],
                "Original prepared code differs from its complete pre-weight receipt.")
        manifest = model_manifest.LocalModelManifest.load(model_root / "local-model.json", engine="musicgen")
        setup.verify(manifest.path)
        require(snapshot(model_root / "model-setup/runtime-code.json", model_manifest.MAX_MODEL_MANIFEST_BYTES)[0] == code_raw,
                "Prepared model code does not match the original independently retained code receipt.")
        manifest_raw, manifest_id = snapshot(manifest.path, model_manifest.MAX_MODEL_MANIFEST_BYTES)
        report["code_receipt"] = code_id
        report["manifest"] = manifest_id
        report["runtime_files"] = len(manifest.files)
        report["runtime_before"] = manifest.verify(require_complete=True, require_unlinked=True)
        binary = Path(args.ffmpeg).resolve(strict=True)
        require(binary == directory(work / "audio-bin") / "ffmpeg.exe",
                "Use the separately prepared original FFmpeg command-line runtime.")
        report["ffmpeg"] = fingerprint(binary, 512 * 1024**2)
        input_baseline = True
        first = None
        expected_context = None
        if args.phase == "first":
            require(not os.path.lexists(output.with_name(output.stem + ".music-work")),
                    "The initial checkpoint directory already exists.")
        else:
            first_raw, first_id = snapshot(evidence / "continuation-first.json", 8 * 1024**2)
            first = decode(first_raw)
            require(first.get("schema") == SCHEMA and first.get("phase") == "first"
                    and first.get("status") == "CANCELLED_WITH_ACCEPTED_FIRST_CHUNK"
                    and first.get("product_commit") == PRODUCT and first.get("product_tree") == PRODUCT_TREE
                    and first.get("workflow_commit") == report["workflow_commit"]
                    and first.get("run_id") == report["run_id"]
                    and first.get("run_attempt") == report["run_attempt"]
                    and first.get("controller_pid") != os.getpid()
                    and first.get("manifest") == manifest_id and first.get("code_receipt") == code_id
                    and first.get("production_before") == before and first.get("production_after") == before
                    and len(first.get("workers", [])) == 1,
                    "The actual first controller phase is missing or belongs to another operation.")
            validate_worker(first["workers"][0])
            accepted, payloads = checked_checkpoint(output, ffmpeg, complete=False)
            require(accepted == first["checkpoint"], "The accepted original checkpoint changed between processes.")
            expected_context = payloads[0][-5 * RATE * 2:]
            report["first_receipt"] = first_id
            report["checkpoint_before_resume"] = accepted

        requested = [False]
        def status(message):
            report.setdefault("progress", []).append(str(message)[:1024])
            require(len(report["progress"]) <= 4, "Unexpected number of original chunk notifications.")
            if args.phase == "first":
                require(not requested[0], "Original first phase reported another accepted chunk.")
                checkpoint, _ = checked_checkpoint(output, ffmpeg, complete=False)
                report["checkpoint_at_cancel_request"] = checkpoint
                requested[0] = True

        try:
            with observe_worker(music, engines, model_root / "runtime/python.exe", model_root,
                                args.phase, expected_context, ffmpeg, report):
                result = music.render_music(output, engine="musicgen", duration=30.0,
                    mood="bright", tempo=100, seed=SEED, sample_rate=RATE,
                    manifest=manifest, ffmpeg=binary, cancelled=lambda: requested[0],
                    on_status=status, max_output_bytes=4 * 1024**2)
        except InterruptedError as error:
            if not (args.phase == "first" and requested[0]
                    and str(error) == "Music generation cancelled; accepted chunks are saved for resume."):
                raise
            report["expected_original_cancellation"] = record_error(error)
            require(not output.exists() and not output.with_suffix(".music.json").exists(),
                    "Controlled first-phase cancellation published a final output.")
            checkpoint, _ = checked_checkpoint(output, ffmpeg, complete=False)
            require(checkpoint == report["checkpoint_at_cancel_request"],
                    "Accepted bytes changed after the original cancellation.")
            report["checkpoint"] = checkpoint
            report["status"] = "CANCELLED_WITH_ACCEPTED_FIRST_CHUNK"
        else:
            require(args.phase == "resume" and first is not None,
                    "The original first phase completed without honoring the requested cancellation.")
            checkpoint, payloads = checked_checkpoint(output, ffmpeg, complete=True)
            require(checkpoint["chunks"][0] == first["checkpoint"]["chunks"][0]
                    and checkpoint["state"]["settings"] == first["checkpoint"]["state"]["settings"],
                    "The fresh process failed to preserve the accepted parent or settings.")
            final, payload = pcm_snapshot(output, ffmpeg, frames=FINAL_FRAMES)
            require(payload == b"".join(payloads), "Original final PCM is not the exact two accepted chunks.")
            require(result["path"] == output and result["midi"] is None
                    and result["provenance"]["engine"] == "musicgen"
                    and result["provenance"]["frames"] == FINAL_FRAMES
                    and result["provenance"]["sample_rate"] == RATE
                    and result["provenance"]["chunks"] == 2 and result["provenance"]["reused_chunks"] == 1
                    and result["provenance"]["sha256"] == final["sha256"],
                    "Original render provenance does not establish one genuine continuation.")
            require(decode(snapshot(output.with_suffix(".music.json"))[0]) == result["provenance"],
                    "The original saved music provenance differs from its returned result.")
            report.update(status="CONTINUATION_MECHANICS_PASS", checkpoint=checkpoint,
                final_audio=final, original_provenance=result["provenance"])
        require(len(report["workers"]) == 1 and report.get("observer_restored") is True
                and "observer_error" not in report, "The phase did not observe exactly one original worker.")
        validate_worker(report["workers"][0])
    except BaseException as error:
        primary = error
        report["status"] = "FAIL"
        report["error"] = record_error(error)
    finally:
        try:
            if input_baseline:
                require(snapshot(manifest.path, model_manifest.MAX_MODEL_MANIFEST_BYTES)[0] == manifest_raw, "The original complete manifest changed.")
                require(snapshot(companion / "runtime-code.json", model_manifest.MAX_MODEL_MANIFEST_BYTES)[0] == code_raw,
                        "The original pre-weight code receipt changed.")
                require(preparer.code_inventory(code_root, model_manifest) == code["files"],
                        "The separate original code preparation changed during inference.")
                setup.verify(manifest.path)
                report["runtime_after"] = manifest.verify(require_complete=True, require_unlinked=True)
                require(report["runtime_after"] == report["runtime_before"], "Original runtime inventory changed.")
                require(fingerprint(binary, 512 * 1024**2) == report["ffmpeg"],
                        "Original FFmpeg executable changed during the phase.")
        except BaseException as error:
            report["status"] = "FAIL"
            report["input_finalization_error"] = record_error(error)
            if primary is None:
                primary = error
                report["error"] = record_error(error)
            else:
                primary.add_note("Final input observation also failed: " + str(error)[:1024])
        try:
            if before is not None:
                report["production_after"] = source_snapshot(product)
                require(report["production_after"] == before, "Original product source changed.")
        except BaseException as error:
            report["status"] = "FAIL"
            if primary is None:
                primary = error
                report["error"] = record_error(error)
            else:
                primary.add_note("Final source observation also failed: " + str(error)[:1024])
        try:
            write_new(evidence / ("continuation-" + args.phase + ".json"), report)
        except BaseException as error:
            if primary is None:
                primary = error
            else:
                primary.add_note("Native receipt retention also failed: " + str(error)[:1024])
    if primary is not None:
        raise primary
    print(json.dumps({"phase": args.phase, "status": report["status"], "workers": 1,
        "controller_pid": os.getpid(), "audio_uploaded": False}, sort_keys=True), flush=True)
    return 130 if args.phase == "first" else 0



def _preserve_primary(primary, error, label):
    if primary is None:
        return error
    if error is not primary:
        primary.add_note(label + ": " + str(error)[:1024])
    return primary


def installed_qualify(args):
    """Run the unchanged two-phase oracle through the actual installed entrypoint."""
    require(args.bundle is not None and re.fullmatch(r"[0-9a-f]{64}", args.bundle_manifest_sha256 or ""),
            "Installed qualification requires the exact received bundle and manifest digest.")
    args.bundle = directory(args.bundle)
    args.work = directory(args.work)
    temporary = directory(Path(os.environ["RUNNER_TEMP"]).resolve(strict=True))
    require(args.work == temporary / ("resonance-musicgen-continuation-" + os.environ["GITHUB_RUN_ID"]
                                      + "-" + os.environ["GITHUB_RUN_ATTEMPT"]),
            "Use the exact current run and attempt continuation directory.")
    source_snapshot(args.product)
    path = Path(__file__).resolve().with_name("res09_installed_hymt3_service.py")
    identity_raw, _ = snapshot(path)
    identity = load_script("_musicgen_original_installed_identity", path, IDENTITY_BLOB)
    evidence = directory(args.work / "evidence")
    report = {"schema": INSTALLED_SCHEMA, "status": "FAIL", "phase": args.phase,
        "source_commit": PRODUCT, "source_tree": PRODUCT_TREE,
        "workflow_commit": os.environ["GITHUB_SHA"], "run_id": os.environ["GITHUB_RUN_ID"],
        "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"], "bundle": str(args.bundle),
        "bundle_manifest_sha256": args.bundle_manifest_sha256,
        "installed_entrypoint_returned": False, "held_verifier_exited": False,
        "gui": "NOT_RUN", "manual_listening": "NOT_RUN", "audio_uploads": "NONE"}
    primary, baseline, result = None, None, None

    @identity.installed_entrypoint
    def entered(_arguments):
        nonlocal primary, baseline, result
        stack = ExitStack()
        stream = None
        resume_inputs = []
        try:
            stream = stack.enter_context(identity.verified_reader(path))
            require(stream.read(len(identity_raw) + 1) == identity_raw,
                    "The held original installed-byte verifier differs.")
            baseline = identity.installed_identity(args.bundle, args.product, PRODUCT, PRODUCT_TREE,
                                                   args.bundle_manifest_sha256)
            require(baseline[1]["python_files"] == INSTALLED_FILES,
                    "The complete final installed Python population differs.")
            report["installed_before"] = baseline[1]
            if args.phase == "resume":
                first_raw, first_id = snapshot(evidence / "continuation-first-installed.json")
                first = decode(first_raw)
                require(first.get("schema") == INSTALLED_SCHEMA and first.get("status") == "PASS"
                        and first.get("phase") == "first" and first.get("returncode") == 130
                        and first.get("source_commit") == PRODUCT and first.get("source_tree") == PRODUCT_TREE
                        and first.get("workflow_commit") == report["workflow_commit"]
                        and first.get("run_id") == report["run_id"] and first.get("run_attempt") == report["run_attempt"]
                        and first.get("bundle") == str(args.bundle)
                        and first.get("bundle_manifest_sha256") == args.bundle_manifest_sha256
                        and first.get("installed_entrypoint_returned") is True
                        and first.get("held_verifier_exited") is True
                        and first.get("installed_before") == first.get("installed_after") == baseline[1],
                        "The first accepted checkpoint was not qualified in this same installed core.")
                original_path = evidence / "continuation-first.json"
                original_raw, original_id = snapshot(original_path, 8 * 1024**2)
                require(first.get("original_continuation_receipt") == original_id,
                        "The first installed envelope does not bind these original continuation bytes.")
                for admitted_path, admitted_raw in (
                        (evidence / "continuation-first-installed.json", first_raw),
                        (original_path, original_raw)):
                    admitted = stack.enter_context(identity.verified_reader(admitted_path))
                    require(admitted.read(len(admitted_raw) + 1) == admitted_raw,
                            "An accepted first-phase receipt changed before resume.")
                    resume_inputs.append((admitted, admitted_path, admitted_raw))
                report["first_installed_receipt"] = first_id
                report["first_original_receipt"] = original_id
            if args.phase == "check":
                result = 0
            elif args.phase == "prepare":
                code_path = args.work / "code-companion/runtime-code.json"
                code_raw, code_id = snapshot(code_path, 16 * 1024**2)
                require(re.fullmatch(r"[0-9a-f]{64}", args.code_sha256 or "")
                        and code_id["sha256"] == args.code_sha256,
                        "The original pre-weight code receipt differs.")
                setup = load_script("_musicgen_installed_original_model_setup",
                    args.product / "carr-library/packaging/setup_musicgen_models.py", SETUP)
                result = setup.main(["--companion", str(args.work / "code-companion"),
                    "--prepare", "--output", str(args.work / "prepared-musicgen"),
                    "--accept-personal-noncommercial"])
                require(type(result) is int and result == 0, "The original installed model setup failed.")
                report["model_preparation"] = setup.verify(args.work / "prepared-musicgen/local-model.json")
                require(snapshot(code_path, 16 * 1024**2)[0] == code_raw,
                        "Original model setup changed the independent pre-weight code receipt.")
                report["code_receipt"] = code_id
            else:
                result = qualify(args)
        except BaseException as error:
            primary = error
        finally:
            for admitted, admitted_path, admitted_raw in resume_inputs:
                try:
                    admitted.seek(0, os.SEEK_END)
                    admitted.seek(0)
                    require(admitted.read(len(admitted_raw) + 1) == admitted_raw
                            and snapshot(admitted_path, 8 * 1024**2)[0] == admitted_raw,
                            "An accepted first-phase receipt changed during resume.")
                except BaseException as error:
                    primary = _preserve_primary(primary, error, "First-phase held receipt readback also failed")
            if baseline is not None:
                try:
                    after = identity.installed_identity(args.bundle, args.product, PRODUCT, PRODUCT_TREE,
                                                        args.bundle_manifest_sha256)
                    require(after == baseline, "The installed application changed during continuation.")
                    report["installed_after"] = after[1]
                    report["loaded_origins"] = identity.loaded_origins(args.bundle / ".venv")
                except BaseException as error:
                    primary = _preserve_primary(primary, error, "Final installed origin verification also failed")
            if stream is not None:
                try:
                    stream.seek(0, os.SEEK_END)
                    stream.seek(0)
                    require(stream.read(len(identity_raw) + 1) == identity_raw,
                            "The held original installed-byte verifier changed.")
                except BaseException as error:
                    primary = _preserve_primary(primary, error, "Final held verifier readback also failed")
            try:
                stack.close()
                report["held_verifier_exited"] = True
            except BaseException as error:
                primary = _preserve_primary(primary, error, "Original verifier context cleanup also failed")
        if primary is not None:
            raise primary.with_traceback(primary.__traceback__)
        return result

    try:
        returned = entered([])
        require(returned == (130 if args.phase == "first" else 0),
                "The actual installed continuation returned a different exit.")
        report["installed_entrypoint_returned"] = True
        report["returncode"] = returned
        if args.phase in ("first", "resume"):
            raw, original_id = snapshot(evidence / ("continuation-" + args.phase + ".json"), 8 * 1024**2)
            original = decode(raw)
            require(original.get("status") == ("CANCELLED_WITH_ACCEPTED_FIRST_CHUNK" if args.phase == "first"
                                              else "CONTINUATION_MECHANICS_PASS")
                    and original.get("execution_context") == "INSTALLED_FINAL_CORE",
                    "The actual installed original continuation oracle did not pass.")
            report["original_continuation_receipt"] = original_id
        else:
            report["model_inference"] = "NOT_RUN"
    except BaseException as error:
        primary = _preserve_primary(primary, error, "Installed entrypoint close or final receipt also failed")
    report["status"] = "PASS" if primary is None else "FAIL"
    if primary is not None:
        report["error"] = record_error(primary)
        report["notes"] = list(getattr(primary, "__notes__", ()))[:16]
    try:
        write_new(evidence / ("continuation-" + args.phase + "-installed.json"), report)
    except BaseException as error:
        primary = _preserve_primary(primary, error, "Installed phase receipt publication also failed")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("first", "resume", "check", "prepare"))
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--code-sha256", required=True)
    parser.add_argument("--ffmpeg", type=Path, required=True)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--bundle-manifest-sha256")
    args = parser.parse_args()
    require((args.bundle is None) == (args.bundle_manifest_sha256 is None),
            "Supply both installed-context arguments together.")
    require(args.phase in ("first", "resume") or args.bundle is not None,
            "Identity and original model preparation require an installed context.")
    return installed_qualify(args) if args.bundle is not None else qualify(args)


if __name__ == "__main__":
    raise SystemExit(main())
