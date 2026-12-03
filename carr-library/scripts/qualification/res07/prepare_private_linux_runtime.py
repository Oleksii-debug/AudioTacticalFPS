"""Private Linux qualification staging; does not run the supplied worker or alter the product."""
from __future__ import annotations
import argparse, ast, email.parser, email.policy, hashlib, importlib.metadata, json, os
from pathlib import Path, PurePosixPath
import platform, re, shutil, stat, subprocess, sys, time, urllib.parse, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor
from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.tags import sys_tags
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version
from carr_library.audio.capture_process import run_process
from carr_library.audio.capture_types import AudioBudget
from carr_library.audio.jobs import verified_reader, regular_file, file_identity
from carr_library.audio.model_manifest import local_path, _digest_snapshot

SOURCE = "da31db140372d516362a42b0d638c6a2b9514fd3"
LIMIT = 1_400_000_000
MODEL_BYTES, MODEL_ZIP_BYTES = 486214370, 446457696
RESERVE = 64 * 1024**2
MAX_WHEEL, MAX_WHEELS = 128 * 1024**2, 384 * 1024**2
PROBE = "carr-library/scripts/public_windows_asr_probe.py"
SHARED = "carr-library/packaging/windows-semantic-cp311.lock"

def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()

def write_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")

def git_bytes(repo, relative):
    executable = shutil.which("git")
    if not executable:
        raise ValueError("The existing Git executable is required.")
    environment = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
    result = run_process([str(Path(executable).resolve(strict=True)), "--no-replace-objects",
        "-C", str(repo), "show", SOURCE + ":" + relative], env=environment, owned_tree=True,
        budget=AudioBudget(timeout=30, max_log_bytes=2 * 1024**2))
    return result.stdout

def literals(raw):
    found = {}
    for node in ast.parse(raw).body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id in {
                    "WHEELS", "MODEL_REPOSITORY", "MODEL_REVISION", "MODEL_FILES", "PHRASE"}:
                    found[target.id] = ast.literal_eval(node.value)
    return found

def request_bytes(url, maximum):
    request = urllib.request.Request(url, headers={"User-Agent": "Resonance-private-Linux-qualification"})
    with urllib.request.urlopen(request, timeout=30) as stream:
        final = urllib.parse.urlsplit(stream.geturl())
        if final.scheme != "https" or final.hostname != urllib.parse.urlsplit(url).hostname:
            raise ValueError("Unexpected public metadata redirect.")
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError("Public metadata exceeds allowance.")
    return raw

def select_wheel(item):
    name, version, ranks, target = item
    url = "https://pypi.org/pypi/" + name + "/" + version + "/json"
    raw = request_bytes(url, 4 * 1024**2)
    metadata = json.loads(raw)
    if (canonicalize_name(metadata["info"]["name"]) != name
            or Version(metadata["info"]["version"]) != Version(version)):
        raise ValueError("PyPI version identity differs.")
    candidates = []
    for row in metadata["urls"]:
        if row.get("packagetype") != "bdist_wheel" or row.get("yanked"):
            continue
        try:
            actual, ver, _build, tags = parse_wheel_filename(row["filename"])
        except ValueError:
            continue
        compatible = [ranks[tag] for tag in tags if tag in ranks]
        if (actual == name and ver == Version(version) and compatible
                and (not row.get("requires_python") or target in SpecifierSet(row["requires_python"]))):
            candidates.append((min(compatible), row))
    if not candidates:
        raise ValueError("No approved compatible Linux wheel for " + name + "==" + version)
    best = min(rank for rank, _ in candidates)
    winners = [row for rank, row in candidates if rank == best]
    if len(winners) != 1:
        raise ValueError("Ambiguous compatible wheel for " + name)
    row = winners[0]
    parsed = urllib.parse.urlsplit(row["url"])
    if (parsed.scheme != "https" or parsed.hostname != "files.pythonhosted.org"
            or parsed.username or parsed.password or parsed.fragment):
        raise ValueError("Wheel download is not the official public host.")
    if (Path(row["filename"]).name != row["filename"]
            or type(row["size"]) is not int or not 0 < row["size"] <= MAX_WHEEL
            or not re.fullmatch("[0-9a-f]{64}", row["digests"]["sha256"])):
        raise ValueError("Invalid approved wheel metadata.")
    return dict(name=name, version=version, filename=row["filename"], url=row["url"],
                bytes=row["size"], sha256=row["digests"]["sha256"],
                metadata_url=url, metadata_sha256=hashlib.sha256(raw).hexdigest()), raw

def acquire(item):
    row, directory = item
    destination = directory / row["filename"]
    partial = destination.with_suffix(destination.suffix + ".part")
    total, checksum = 0, hashlib.sha256()
    try:
        request = urllib.request.Request(row["url"], headers={"User-Agent": "Resonance-private-Linux-qualification"})
        with urllib.request.urlopen(request, timeout=30) as incoming, partial.open("xb") as outgoing:
            final = urllib.parse.urlsplit(incoming.geturl())
            if final.scheme != "https" or final.hostname != "files.pythonhosted.org":
                raise ValueError("Unexpected wheel redirect.")
            while True:
                block = incoming.read(1024**2)
                if not block:
                    break
                total += len(block)
                if total > row["bytes"]:
                    raise ValueError("Wheel exceeded its approved size.")
                outgoing.write(block)
                checksum.update(block)
        if total != row["bytes"] or checksum.hexdigest() != row["sha256"]:
            raise ValueError("Wheel differs from official release bytes.")
        if destination.exists():
            raise FileExistsError(destination)
        partial.rename(destination)
    finally:
        if partial.exists():
            partial.unlink()
    return row

def wheel_metadata(path, expected):
    with zipfile.ZipFile(path) as archive:
        members = archive.infolist()
        if len(members) > 40000:
            raise ValueError("Wheel member allowance exceeded.")
        names, files, total = set(), set(), 0
        roots = []
        for member in members:
            name = member.filename.rstrip("/")
            p = PurePosixPath(name)
            kind = stat.S_IFMT(member.external_attr >> 16)
            if (not name or member.orig_filename != member.filename or "\\" in name
                    or ":" in name or "\0" in name or p.is_absolute()
                    or any(part in ("", ".", "..") for part in name.split("/"))
                    or name.casefold() in names
                    or (member.create_system == 3 and kind not in (0, stat.S_IFDIR, stat.S_IFREG))
                    or (not member.is_dir() and kind == stat.S_IFDIR)):
                raise ValueError("Unsafe or aliased wheel member.")
            names.add(name.casefold())
            if not member.is_dir():
                files.add(name.casefold())
            total += member.file_size
            if total > 512 * 1024**2:
                raise ValueError("Expanded wheel exceeds allowance.")
            if name.count("/") == 1 and name.endswith(".dist-info/METADATA"):
                roots.append(member)
        for name in names:
            parts = name.split("/")
            if any("/".join(parts[:i]) in files for i in range(1, len(parts))):
                raise ValueError("Wheel file/directory conflict.")
        if len(roots) != 1 or roots[0].file_size > 2 * 1024**2:
            raise ValueError("Expected one bounded root distribution identity.")
        header = email.parser.Parser(policy=email.policy.default).parsestr(
            archive.read(roots[0]).decode("utf-8"))
        if header.defects:
            raise ValueError("Malformed wheel metadata headers.")
        for field in ("Name", "Version"):
            if len(header.get_all(field, [])) != 1:
                raise ValueError("Ambiguous wheel identity.")
        if (canonicalize_name(header["Name"]) != expected["name"]
                or Version(header["Version"]) != Version(expected["version"])
                or len(header.get_all("Requires-Python", [])) > 1):
            raise ValueError("Wheel metadata identity differs.")
        return header, total

def check_closure(records, metadata, python_version):
    environment = default_environment()
    extras = {name: {""} for name in records}
    pending, edges = list(records), set()
    while pending:
        name = pending.pop()
        header = metadata[name]
        if header["Requires-Python"] and python_version not in SpecifierSet(header["Requires-Python"]):
            raise ValueError("Requires-Python excludes this actual host: " + name)
        for text in header.get_all("Requires-Dist", []):
            requirement = Requirement(text)
            if requirement.marker and not any(requirement.marker.evaluate(
                    dict(environment, extra=extra)) for extra in extras[name]):
                continue
            child = canonicalize_name(requirement.name)
            if (requirement.url or child not in records
                    or Version(records[child]["version"]) not in requirement.specifier):
                raise ValueError("Unsatisfied actual Linux dependency: " + text)
            edges.add((name, text))
            activated = requirement.extras - extras[child]
            if activated:
                extras[child].update(activated)
                pending.append(child)
    return [list(edge) for edge in sorted(edges)]

def clone_plan(base):
    plan, total = [], 0
    def visit(actual, relative, ancestors):
        nonlocal total
        actual = actual.resolve(strict=True)
        if not actual.is_relative_to(base):
            raise ValueError("Host runtime link escapes its approved base.")
        info = actual.stat()
        if stat.S_ISDIR(info.st_mode):
            identity = (info.st_dev, info.st_ino)
            if identity in ancestors:
                raise ValueError("Host runtime directory cycle.")
            for child in sorted(actual.iterdir()):
                if child.name in {"site-packages", "dist-packages", "__pycache__"} or child.suffix in {".pyc", ".pyo"}:
                    continue
                visit(child, relative / child.name, ancestors | {identity})
        elif stat.S_ISREG(info.st_mode):
            total += info.st_size
            if total > 512 * 1024**2 or len(plan) >= 30000:
                raise ValueError("Host interpreter clone exceeds allowance.")
            plan.append((actual, relative, info))
        else:
            raise ValueError("Host runtime contains a special file.")
    visit(base, Path(), set())
    return plan, total

def copy_runtime(plan, destination):
    result = {}
    for source, relative, expected in plan:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        checksum, count = hashlib.sha256(), 0
        def identity(info):
            return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns
        with source.open("rb") as incoming, target.open("xb") as outgoing:
            if identity(os.fstat(incoming.fileno())) != identity(expected):
                raise ValueError("Host interpreter changed before copying.")
            for block in iter(lambda: incoming.read(1024**2), b""):
                count += len(block)
                if count > expected.st_size:
                    raise ValueError("Host interpreter grew during copying.")
                outgoing.write(block)
                checksum.update(block)
            if identity(os.fstat(incoming.fileno())) != identity(expected) or identity(source.stat()) != identity(expected):
                raise ValueError("Host interpreter changed during copying.")
        if count != expected.st_size or target.stat().st_nlink != 1:
            raise ValueError("Incomplete or linked runtime copy.")
        target.chmod(0o755 if expected.st_mode & 0o111 else 0o644)
        result[relative.as_posix()] = dict(bytes=count, sha256=checksum.hexdigest())
    return result

ORIGIN_CHECK = r"""
import encodings, json, os, pathlib, sys, sysconfig
root = pathlib.Path(sys.argv[1]).resolve(strict=True)
assert pathlib.Path(sys.prefix).resolve() == root
assert pathlib.Path(sys.base_prefix).resolve() == root
for name in ('stdlib','platstdlib','purelib','platlib'):
    assert pathlib.Path(sysconfig.get_path(name)).resolve().is_relative_to(root)
for path in sys.path:
    assert path and pathlib.Path(path).resolve().is_relative_to(root), path
for row in pathlib.Path('/proc/self/maps').read_text().splitlines():
    if '/libpython' in row:
        assert pathlib.Path(row.split()[-1]).resolve().is_relative_to(root), row
print(json.dumps(dict(executable=sys.executable, prefix=sys.prefix, base_prefix=sys.base_prefix,
    version=sys.version, sys_path=sys.path, stdlib=sysconfig.get_path('stdlib'),
    platlib=sysconfig.get_path('platlib'))))
"""

IMPORT_CHECK = r"""
import importlib, importlib.metadata, json, pathlib, platform, sys
root = pathlib.Path(sys.argv[1]).resolve(strict=True)
result = {}
for name in ('faster_whisper','ctranslate2','av','numpy','onnxruntime','tokenizers','huggingface_hub'):
    module = importlib.import_module(name)
    origin = pathlib.Path(module.__file__).resolve(strict=True)
    assert origin.is_relative_to(root), (name, str(origin))
    result[name] = str(origin)
for name, module in tuple(sys.modules.items()):
    path = getattr(module, '__file__', None)
    if path and not str(path).startswith('<'):
        assert pathlib.Path(path).resolve().is_relative_to(root), (name, path)
import ctranslate2
compute = sorted(ctranslate2.get_supported_compute_types('cpu'))
assert 'int8' in compute
loaded = []
for row in pathlib.Path('/proc/self/maps').read_text().splitlines():
    tail = row.split()[-1]
    if tail.startswith('/') and ('.so' in tail or '/libpython' in tail):
        actual = pathlib.Path(tail).resolve(strict=True)
        assert (actual.is_relative_to(root) or actual.is_relative_to(pathlib.Path('/usr/lib'))
                or actual.is_relative_to(pathlib.Path('/lib').resolve())), tail
        loaded.append(str(actual))
print("RES07_NATIVE_IMPORTS_JSON=" + json.dumps(dict(platform=sys.platform, machine=platform.machine(), libc=platform.libc_ver(),
    origins=result, cpu_compute_types=compute, loaded_native_paths=sorted(set(loaded)),
    distributions={d.metadata['Name']:d.version for d in importlib.metadata.distributions()})))
"""

def run_checked(arguments, environment, log=None):
    result = run_process(arguments, env=environment, owned_tree=True, allow_failure=True,
                         budget=AudioBudget(timeout=600, max_log_bytes=2 * 1024**2))
    if log is not None:
        with log.open("xb") as stream:
            stream.write(result.stdout + result.stderr)
    if result.returncode:
        raise RuntimeError("Private staging command failed; inspect its retained log.")
    return result.stdout


# This opt-in recovery is bound to the actual failed, privately owned checkpoint.
# The ordinary fresh-root path and its original acquisition/peak checks stay intact.
RESUME_WORK_MARKER_SHA256 = "9d663b7e7b9b8e551b059e48522d8f3f3b1ec6199fe55441d7ae782c5f100b4d"
RESUME_RELEASE_ROWS_SHA256 = "958c71addbe04ca6b02277f71a05f325d11beb2c5086b6c5628391701e2a0346"

def private_inventory(root):
    root = local_path(root)
    root_info = root.lstat()
    if (not stat.S_ISDIR(root_info.st_mode) or root_info.st_uid != os.geteuid()
            or stat.S_IMODE(root_info.st_mode) != 0o700):
        raise ValueError("Resume requires the ordinary owned0700 private root.")
    names, directories, total = set(), set(), 0
    for directory, children, files in os.walk(root, followlinks=False):
        current = Path(directory)
        if current != root:
            directories.add(current.relative_to(root).as_posix())
        for name in children:
            info = (current / name).lstat()
            if (not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid()
                    or info.st_dev != root_info.st_dev):
                raise ValueError("Private recovery contains a linked, foreign or mounted directory.")
        for name in files:
            path = current / name
            info = path.lstat()
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_uid != os.geteuid() or info.st_dev != root_info.st_dev):
                raise ValueError("Private recovery contains a linked, foreign or special file.")
            total += info.st_size
            if total > LIMIT:
                raise ValueError("Actual private recovery exceeds its1.4GB allowance.")
            names.add(path.relative_to(root).as_posix())
    return names, directories, total

def admitted_bytes(path, maximum, expected=None):
    path = local_path(path)
    before = regular_file(path)
    if (before.st_uid != os.geteuid() or before.st_nlink != 1
            or before.st_size > maximum):
        raise ValueError("Expected a bounded independent owned recovery input.")
    with verified_reader(path, expected_identity=file_identity(before)) as stream:
        raw = stream.read(maximum + 1)
    if (len(raw) != before.st_size or len(raw) > maximum
            or (expected is not None and hashlib.sha256(raw).hexdigest() != expected)):
        raise ValueError("Private recovery input differs from its recorded identity.")
    return raw

def admit_prepared_resume(work, base, probe, shared, pins, ranks, version, constants):
    names, directories, total = private_inventory(work)
    expected_directories = {"acquisition", "wheels", "tmp", "companion",
        "companion/provenance", "companion/models", "companion/models/small"}
    if directories != expected_directories:
        raise ValueError("Resume requires only the acquisition and prepared-model directories; no runtime yet.")
    marker = json.loads(admitted_bytes(work / "OWNED-WORK.json", 65536,
                                      RESUME_WORK_MARKER_SHA256))
    if marker != dict(schema="private-linux-asr-work-v1", source_commit=SOURCE,
            platform=sys.platform, python=version, base_prefix=str(base),
            native_windows_execution="NOT_RUN"):
        raise ValueError("Original work marker differs from this frozen source and actual host.")
    failure_raw = admitted_bytes(work / "preparation-failure-inspection.json", 256 * 1024)
    failure = json.loads(failure_raw)
    if (failure.get("status") != "PREPARATION_FAILED_BEFORE_RUNTIME_COPY"
            or failure.get("helper_commit") != "20f08956d87849850f798b58bfa9fffa25245281"
            or failure.get("helper_sha256") != "de2b94d80f35c2ede480155d5d82d5f5b51897f055252adf729ad66518b4e3c9"
            or failure.get("wheel_count") != 35
            or failure.get("limit_bytes") != LIMIT or failure.get("reserve_bytes") != RESERVE
            or failure.get("model_bytes") != MODEL_BYTES
            or failure.get("model_zip_bytes") != MODEL_ZIP_BYTES):
        raise ValueError("The original preserved failed acquisition differs.")
    staged_raw = admitted_bytes(work / "model-staging-receipt.json", 65536)
    staged = json.loads(staged_raw)
    if (staged.get("schema") != "private-asr-model-staging-v1"
            or staged.get("status") != "VERIFIED_MODEL_READY_ARCHIVE_RETIRED"
            or staged.get("source_commit") != SOURCE
            or staged.get("model_repository") != constants["MODEL_REPOSITORY"]
            or staged.get("model_revision") != constants["MODEL_REVISION"]
            or staged.get("model_files") != {name:list(row) for name,row in constants["MODEL_FILES"].items()}
            or staged.get("model_bytes") != MODEL_BYTES
            or staged.get("archive_owned_relative_path") != "model-input.zip"
            or staged.get("archive_bytes") != MODEL_ZIP_BYTES
            or staged.get("archive_sha256") != "a10a8baa1012f1aaa5bf96362f8e6f2072f4919aa975e88cbd77337ba15159c1"
            or staged.get("archive_retired") is not True
            or staged.get("reserve_bytes") != RESERVE or staged.get("limit_bytes") != LIMIT
            or type(staged.get("measured_model_phase_peak_with_reserve")) is not int
            or staged["measured_model_phase_peak_with_reserve"] > LIMIT):
        raise ValueError("Expected the independently verified model-first phase and retired owned ZIP.")
    before_model = total - MODEL_BYTES - len(staged_raw)
    external = staged.get("external_input_metadata_bytes")
    if (type(external) is not int or not 0 <= external <= 1024**2
            or staged.get("work_bytes_before_model") != before_model
            or staged["measured_model_phase_peak_with_reserve"] !=
                before_model + MODEL_ZIP_BYTES + MODEL_BYTES + external + RESERVE):
        raise ValueError("Model-first phase accounting differs from the actual retained inventory.")
    expected_names = {"OWNED-WORK.json", "preparation-failure-inspection.json",
        "model-staging-receipt.json", "companion/provenance/public_windows_asr_probe.py",
        "companion/provenance/windows-semantic-cp311.lock"}
    for relative, raw in (("public_windows_asr_probe.py",probe),
                          ("windows-semantic-cp311.lock",shared)):
        if admitted_bytes(work / "companion/provenance" / relative, 2 * 1024**2,
                          hashlib.sha256(raw).hexdigest()) != raw:
            raise ValueError("Frozen recovery provenance differs.")
    retained = failure.get("wheels")
    if not isinstance(retained,list) or len(retained) != 35:
        raise ValueError("Expected the complete retained35-wheel acquisition.")
    normalized = json.dumps(sorted(retained,key=lambda row:row["name"]),
                            sort_keys=True,separators=(",",":")).encode()
    if hashlib.sha256(normalized).hexdigest() != RESUME_RELEASE_ROWS_SHA256:
        raise ValueError("The exact normalized retained35-release admission differs.")
    # Revalidate authority through the unchanged official selector, without downloading wheels again.
    with ThreadPoolExecutor(max_workers=4) as pool:
        official = list(pool.map(select_wheel, [(n,v,ranks,version) for n,v in sorted(pins.items())]))
    selected_by_name = {row["name"]:(row,raw) for row,raw in official}
    rows, seen, metadata_bytes = [], set(), 0
    for recorded in retained:
        name = recorded.get("name")
        if name not in pins or name in seen or recorded.get("version") != pins[name]:
            raise ValueError("Retained recovery distribution identity differs.")
        seen.add(name)
        metadata_path = work / "acquisition" / (name + ".json")
        raw = admitted_bytes(metadata_path, 4 * 1024**2, recorded["metadata_sha256"])
        if len(raw) != recorded["metadata_bytes"]:
            raise ValueError("Retained official metadata size differs.")
        selected, current_metadata = selected_by_name[name]
        if (raw != current_metadata
                or set(recorded) != set(selected) | {"metadata_bytes","expanded_bytes"}
                or any(recorded.get(key) != value for key,value in selected.items())):
            raise ValueError("The retained wheel is not the original official compatible selection.")
        wheel = work / "wheels" / selected["filename"]
        checksum, size = _digest_snapshot(wheel, require_unlinked=True)
        if checksum != selected["sha256"] or size != selected["bytes"]:
            raise ValueError("Retained wheel bytes differ from the official admission.")
        _header, expanded = wheel_metadata(wheel, selected)
        if expanded != recorded["expanded_bytes"]:
            raise ValueError("A retained wheel's measured expansion differs.")
        expected_names.update({metadata_path.relative_to(work).as_posix(),
                               wheel.relative_to(work).as_posix()})
        metadata_bytes += len(raw)
        rows.append(selected)
    if seen != set(pins):
        raise ValueError("The retained private closure is incomplete.")
    for name,(size,expected) in constants["MODEL_FILES"].items():
        relative = "companion/models/small/" + name
        checksum, measured = _digest_snapshot(work / relative, require_unlinked=True)
        if checksum != expected or measured != size:
            raise ValueError("Prepared recovery model differs from an unchanged frozen pin.")
        expected_names.add(relative)
    if names != expected_names:
        raise ValueError("Recovery contains additional/missing files or an unretired model archive.")
    if (metadata_bytes != failure["metadata_bytes"]
            or sum(row["bytes"] for row in rows) != failure["downloaded_wheel_bytes"]):
        raise ValueError("Retained acquisition totals differ.")
    return dict(rows=rows, metadata_bytes=metadata_bytes, initial_workspace_bytes=total,
        expected_expanded_bytes=failure["expanded_wheel_bytes"],
        model_phase_peak=staged["measured_model_phase_peak_with_reserve"],
        original_failure_sha256=hashlib.sha256(failure_raw).hexdigest(),
        model_staging_receipt_sha256=hashlib.sha256(staged_raw).hexdigest(),
        normalized_release_rows_sha256=RESUME_RELEASE_ROWS_SHA256,
        fresh_official_metadata_revalidated=True)

def framed_native_imports(raw):
    prefix = b"RES07_NATIVE_IMPORTS_JSON="
    frames = [line[len(prefix):] for line in raw.splitlines() if line.startswith(prefix)]
    if len(frames) != 1:
        raise ValueError("Expected exactly one native-import evidence frame.")
    result = json.loads(frames[0])
    if not isinstance(result,dict) or set(result) != {
            "platform","machine","libc","origins","cpu_compute_types",
            "loaded_native_paths","distributions"}:
        raise ValueError("Native-import evidence frame has an unexpected schema.")
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path, help="New private direct child of /home/agent or /tmp")
    parser.add_argument("--resume-with-prepared-model", action="store_true",
        help="Resume only the recorded owned acquisition after verified model staging and ZIP retirement")
    args = parser.parse_args()
    if (sys.platform != "linux" or sys.implementation.name != "cpython"
            or sys.version_info[:3] != (3,12,16) or platform.machine() != "x86_64"):
        raise ValueError("This qualification recipe requires the observed actual Linux CPython3.12.16 x86_64 host.")
    base = Path(sys.base_prefix).resolve(strict=True)
    base_python = Path(sys._base_executable).resolve(strict=True)
    if not base_python.is_relative_to(base):
        raise ValueError("The base executable is outside the admitted host prefix.")
    work = args.work.absolute()
    parent = work.parent.resolve(strict=True)
    allowed_parents = {Path("/home/agent").resolve(strict=True), Path("/tmp").resolve(strict=True)}
    if (work.parent != parent or parent not in allowed_parents
            or (work.exists() and not args.resume_with_prepared_model)):
        raise ValueError("Use a new private ordinary direct child of /home/agent or /tmp.")
    if args.resume_with_prepared_model:
        private_inventory(work)
    probe, shared = git_bytes(args.repo, PROBE), git_bytes(args.repo, SHARED)
    constants = literals(probe)
    if (constants["MODEL_REVISION"] != "536b0662742c02347bc0e980a01041f333bce120"
            or constants["MODEL_REPOSITORY"] != "Systran/faster-whisper-small"):
        raise ValueError("Frozen selected model differs.")
    pins = {}
    for filename in constants["WHEELS"]:
        name, version, _build, _tags = parse_wheel_filename(filename)
        if name in pins:
            raise ValueError("Duplicate public closure identity.")
        pins[name] = str(version)
    if len(pins) != 35 or any(pins.get(n) != v for n,v in {
            "faster-whisper":"1.2.1","ctranslate2":"4.8.0","av":"17.1.0"}.items()):
        raise ValueError("Frozen ASR closure differs.")
    shared_pins = dict(re.findall(r"^([A-Za-z0-9_.-]+)==([^\s\\;]+)", shared.decode(), re.M))
    for name, version in shared_pins.items():
        if canonicalize_name(name) in pins and pins[canonicalize_name(name)] != version:
            raise ValueError("A shared inference version differs.")
    plan, clone_bytes = clone_plan(base)
    if clone_bytes + MODEL_BYTES + MODEL_ZIP_BYTES + RESERVE >= LIMIT:
        raise ValueError("Interpreter leaves insufficient bounded space for the selected model.")
    if shutil.disk_usage(parent).free < LIMIT + RESERVE:
        raise ValueError("Private output volume lacks the reserved peak allowance.")
    ranks = {tag:index for index,tag in enumerate(sys_tags())}
    version = platform.python_version()
    resume = None
    if args.resume_with_prepared_model:
        resume = admit_prepared_resume(work, base, probe, shared, pins, ranks, version, constants)
        rows, metadata_bytes = resume["rows"], resume["metadata_bytes"]
        companion, acquisition, wheels = work / "companion", work / "acquisition", work / "wheels"
    else:
        with ThreadPoolExecutor(max_workers=4) as pool:
            selected = list(pool.map(select_wheel, [(n,v,ranks,version) for n,v in sorted(pins.items())]))
        rows = [row for row, _raw in selected]
        metadata_bytes = sum(len(raw) for _row, raw in selected)
        if sum(row["bytes"] for row in rows) > MAX_WHEELS:
            raise ValueError("Approved wheel download allowance exceeded.")
        work.mkdir(mode=0o700)
        companion, acquisition, wheels = work / "companion", work / "acquisition", work / "wheels"
        for path in (companion, acquisition, wheels, work / "tmp", companion / "provenance"):
            path.mkdir(mode=0o700)
        (companion / "provenance/public_windows_asr_probe.py").write_bytes(probe)
        (companion / "provenance/windows-semantic-cp311.lock").write_bytes(shared)
        write_json(work / "OWNED-WORK.json", dict(schema="private-linux-asr-work-v1", source_commit=SOURCE,
            platform=sys.platform, python=version, base_prefix=str(base), native_windows_execution="NOT_RUN"))
        for row, raw in selected:
            (acquisition / (row["name"] + ".json")).write_bytes(raw)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(acquire, [(row,wheels) for row in rows]))
    if sum(row["bytes"] for row in rows) > MAX_WHEELS:
        raise ValueError("Approved wheel download allowance exceeded.")
    records, metadata, expanded = {}, {}, 0
    for row in rows:
        header, size = wheel_metadata(wheels / row["filename"], row)
        records[row["name"]], metadata[row["name"]] = row, header
        expanded += size
    edges = check_closure(records, metadata, version)
    if resume is None:
        peak = clone_bytes + expanded + MODEL_BYTES + MODEL_ZIP_BYTES + metadata_bytes + RESERVE
        install_peak = clone_bytes + expanded + sum(row["bytes"] for row in rows) + metadata_bytes + RESERVE
    else:
        if expanded != resume["expected_expanded_bytes"]:
            raise ValueError("Retained wheel expansion differs from the original acquisition.")
        _names, _directories, actual_bytes = private_inventory(work)
        install_peak = actual_bytes + clone_bytes + expanded + RESERVE
        peak = max(resume["model_phase_peak"], install_peak)
    if max(peak, install_peak) > LIMIT:
        raise ValueError("Measured wheel expansion exceeds the1.4GB private peak allowance.")
    provenance = companion / "provenance"
    write_json(provenance / "linux-wheel-admission.json", dict(source_commit=SOURCE,
        target=dict(os=sys.platform, architecture=platform.machine(), python=version, libc=platform.libc_ver()),
        wheels=rows, active_linux_requirements=edges, peak_reserved_bytes=max(peak,install_peak),
        extra_inactive_windows_names_retained=True))
    lock = provenance / "linux-asr-cp312.lock"
    with lock.open("x", encoding="ascii") as stream:
        for row in sorted(rows,key=lambda r:r["name"]):
            stream.write(row["name"] + "==" + row["version"] + " --hash=sha256:" + row["sha256"] + "\n")
    if resume is not None:
        # Include every retained/new receipt, lock and provenance byte immediately before copying.
        _names, _directories, actual_bytes = private_inventory(work)
        install_peak = actual_bytes + clone_bytes + expanded + RESERVE
        if install_peak > LIMIT:
            raise ValueError("Measured complete model-first installation exceeds the1.4GB allowance.")
        resume.update(preclone_workspace_bytes=actual_bytes, clone_bytes=clone_bytes,
                      expanded_wheel_bytes=expanded, preclone_peak_reserved_bytes=install_peak)
        peak = max(resume["model_phase_peak"], install_peak)
    runtime = companion / "runtime"
    runtime.mkdir(mode=0o700)
    host_files = copy_runtime(plan, runtime)
    write_json(provenance / "host-interpreter-copy.json", dict(base_prefix=str(base),
        interpreter_source="Preinstalled execution-host CPython; local byte inventory, not an upstream archive approval",
        files=host_files, python=version, platform=sys.platform))
    python = runtime / base_python.relative_to(base)
    environment = {k:v for k,v in os.environ.items()
                   if not any(x in k.upper() for x in ("TOKEN","SECRET","PASSWORD","CREDENTIAL","API_KEY"))
                   and k not in {"PYTHONHOME","PYTHONPATH","LD_PRELOAD","LD_LIBRARY_PATH","LD_AUDIT"}}
    environment.update(TMPDIR=str(work / "tmp"), TEMP=str(work / "tmp"), TMP=str(work / "tmp"),
        PIP_CONFIG_FILE=os.devnull, PIP_NO_CACHE_DIR="1", PIP_DISABLE_PIP_VERSION_CHECK="1",
        HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
        DO_NOT_TRACK="1", PYTHONDONTWRITEBYTECODE="1", OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1", TOKENIZERS_PARALLELISM="false")
    origin = json.loads(run_checked([str(python),"-I","-B","-c",ORIGIN_CHECK,str(runtime)], environment,
                                   provenance / "interpreter-origin.log"))
    site = Path(origin["platlib"])
    site.mkdir(parents=True,exist_ok=True)
    if list(site.iterdir()):
        raise ValueError("Copied interpreter unexpectedly contains preexisting site packages.")
    run_checked([sys.executable,"-I","-B","-m","pip","--python",str(python),"install","--no-index",
        "--no-deps","--no-compile","--require-hashes","--find-links",str(wheels),"-r",str(lock)],
        environment, provenance / "offline-install.log")
    installed = {}
    for distribution in importlib.metadata.distributions(path=[str(site)]):
        name = canonicalize_name(distribution.metadata["Name"])
        if name in installed:
            raise ValueError("Duplicate installed distribution.")
        installed[name] = distribution.version
    if installed != pins:
        raise ValueError("Installed private SDK differs from the exact35-version closure.")
    imports = framed_native_imports(run_checked([str(python),"-I","-B","-c",IMPORT_CHECK,str(runtime)], environment,
                                    provenance / "native-imports.log"))
    preparation = dict(source_commit=SOURCE,
        status="DEPENDENCIES_IMPORTED", interpreter=python.relative_to(companion).as_posix(),
        origin=origin, imports=imports, supplied_worker_execution="NOT_RUN", acoustic_acceptance="NOT_RUN",
        windows_runtime_execution="NOT_RUN", selected_model=constants["MODEL_REPOSITORY"],
        selected_revision=constants["MODEL_REVISION"], model_files=constants["MODEL_FILES"])
    if resume is not None:
        preparation["model_first_resume"] = {key:value for key,value in resume.items() if key != "rows"}
    write_json(provenance / "linux-runtime-preparation.json", preparation)
    for row in rows:
        path = wheels / row["filename"]
        if path.is_symlink() or path.stat().st_nlink != 1 or digest(path) != row["sha256"]:
            raise ValueError("Owned wheel cache changed before retirement.")
        path.unlink()
    wheels.rmdir()
    print(json.dumps(dict(status="LINUX_DEPENDENCIES_READY", companion=str(companion),
        interpreter=str(python), model_destination=str(companion / "models/small"),
        supplied_worker_execution="NOT_RUN", native_windows_execution="NOT_RUN",
        model_peak_reserved_bytes=peak),indent=2))

if __name__ == "__main__":
    main()
