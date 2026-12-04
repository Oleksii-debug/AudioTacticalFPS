"""Package the actually qualified installed MusicGen code companion.

This source-controller tool preserves the original public setup and acquisition
route. It never executes an input runtime, downloads models, or reuses the older
two-second qualification schema. The new archive contains code and corresponding
source; weights, current-run audio and the FFmpeg command-line runtime are absent.
"""
from __future__ import annotations
import argparse
from contextlib import ExitStack
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import zipfile

PRODUCT = "14003785610c18b625a24cdd12f6ce65115f8159"
PRODUCT_TREE = "bb836a361fb1afee0854ca05186c9cfb8a31fb56"
CARRIER_BLOB = "c40d501139af1fd9c33bc15f74d9603e13d05ce0"
PACKAGER_BLOB = "7a0775c648386aeea682732023d63a4700b32346"
PUBLISHER_BLOB = "a6b1dbe00e48d887924c8780531898431fb40138"
GUIDE_BLOB = "595293b0b493a2583c77cec4d0333be04f9b4d28"
LAUNCHER_BLOB = "8d3b3535a59d9b5fad5761854bbb0a197c33a173"
SCHEMA = "resonance.musicgen-installed-companion/1"
DELIVERY_SCHEMA = "resonance.musicgen-installed-companion-delivery/1"
MIB = 1024**2
MAX_ARCHIVE = 2 * 1024**3 - 1
MAX_EVIDENCE = 64 * MIB
MAX_SOURCE_EXPANDED = 192 * MIB
SOURCE_CASES = 48
DIAGNOSTICS = frozenset((
    ".github/scripts/musicgen_continuation_carrier.py",
    ".github/scripts/invoke-musicgen-continuation-offline.ps1",
    ".github/scripts/retain_musicgen_continuation.py",
    ".github/scripts/package_musicgen_installed_companion.py",
    ".github/scripts/invoke-canonical-receiver-offline.ps1",
    "carr-library/scripts/qualify_musicgen_continuation.py",
    "carr-library/scripts/res09_installed_hymt3_service.py",
    "carr-library/scripts/receive_canonical_core.py",
    "carr-library/scripts/qualify_hymt3_workstation_public.py",
    "carr-library/tests/packaging/test_musicgen_continuation_probe.py",
    "carr-library/tests/packaging/test_musicgen_continuation_installed.py",
    "carr-library/tests/packaging/test_musicgen_continuation_carrier.py",
    "carr-library/tests/packaging/test_musicgen_installed_companion.py",
    "carr-library/packaging/SetupMusicGenOnThisPC.cmd",
    "carr-library/tests/packaging/test_musicgen_owner_local_launcher_windows.py",
))
BOUNDARIES = {
    "payload": "COMPILED_CODE_AND_CORRESPONDING_SOURCE",
    "native_acquisition": "ORIGINAL_THREE_WHEEL_MEMBER_SETS_AFTER_EXPLICIT_CONSENT",
    "models": "NOT_INCLUDED",
    "model_acquisition": "ORIGINAL_SIX_PUBLIC_ASSETS_AFTER_EXPLICIT_CONSENT",
    "generated_audio": "CURRENT_QUALIFICATION_AUDIO_NOT_INCLUDED",
    "command_line_ffmpeg": "NOT_INCLUDED",
    "installed_continuation": "ORIGINAL_25_SECONDS_CANCEL_THEN_FRESH_5_SECONDS",
    "installed_gui": "NOT_ESTABLISHED_BY_THIS_QUALIFIER",
    "owner_local_launcher": "REAL_WINDOWS_CMD_TEMPORARY_VENV_INERT_SETUP_ROUTE_ONLY",
    "manual_listening": "NOT_RUN",
    "rights_review": "SEPARATE_FROM_BYTE_AND_EXECUTION_QUALIFICATION",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def row(raw):
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def encode(value):
    return (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2,
                       allow_nan=False) + "\n").encode("utf-8")


def load_bound(path, expected):
    path = Path(path).resolve(strict=True)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and not getattr(before, "st_file_attributes", 0) & 0x400
            and 0 < before.st_size <= MIB, "A bounded ordinary source helper is required.")
    with path.open("rb", buffering=0) as stream:
        raw = stream.read(MIB + 1)
    require(len(raw) == before.st_size
            and hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest() == expected,
            "The independently pinned source helper changed.")
    name = "_musicgen_delivery_" + path.stem
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None, "Cannot describe the pinned source helper.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    exec(compile(raw, str(path), "exec", dont_inherit=True), module.__dict__)
    require(path.read_bytes() == raw, "Source helper changed during loading.")
    return module, raw


class HeldInputs:
    def __init__(self, package, stack):
        self.package, self.stack, self.rows = package, stack, {}

    def read(self, path, maximum=16 * MIB):
        path = self.package.model_manifest.local_path(path)
        if path in self.rows:
            raw = self.rows[path][2]
            require(len(raw) <= maximum, "A repeated input exceeds its caller's bound.")
            return raw
        before = self.package.plain(path)
        require(before.st_nlink == 1 and 0 <= before.st_size <= maximum,
                "A bounded independent original input is required.")
        held = self.stack.enter_context(self.package.verified_reader(
            path, expected_identity=self.package.file_identity(before)))
        raw = held.read(maximum + 1)
        require(len(raw) == before.st_size, "A held original changed length.")
        self.rows[path] = (held, self.package.file_identity(before), raw)
        return raw

    def recheck(self, carrier):
        for path, (held, identity, raw) in self.rows.items():
            require(carrier.held_hash(held, len(raw)) == row(raw)["sha256"]
                    and self.package.file_identity(self.package.plain(path)) == identity,
                    "An original input changed before companion publication.")


def installed_versions(value):
    require(type(value) is list and 1 <= len(value) <= 512,
            "The actual original pip-list array is required.")
    found, normalized = {}, set()
    for item in value:
        require(type(item) is dict and set(item) == {"name", "version"}
                and type(item["name"]) is str and type(item["version"]) is str
                and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}", item["name"])
                and 0 < len(item["version"]) <= 200
                and all(32 < ord(c) < 127 for c in item["version"]),
                "Incomplete actual distribution identity.")
        key = re.sub(r"[-_.]+", "-", item["name"]).lower()
        require(key not in normalized, "The actual pip-list contains a normalized duplicate.")
        normalized.add(key)
        found[item["name"]] = item["version"]
    return found


def bind_provenance(code, provenance, sdk, provenance_raw, sdk_raw):
    require(code.get("schema") == "resonance.musicgen-code/1"
            and code.get("source_commit") == PRODUCT and code.get("python") == "3.11.18"
            and code.get("platform") == "win_amd64"
            and code.get("audiocraft_revision") == "896ec7c47f5e5d1e5aa1e4b260c4405328bf009d",
            "The original code receipt belongs to another source or interpreter.")
    require(provenance.get("schema") == "carr-musicgen-windows-runtime/1"
            and provenance.get("source_commit") == PRODUCT
            and provenance.get("upstream_source") == code["audiocraft_revision"]
            and provenance.get("sdk", {}).get("profile") == "source-msvc"
            and provenance["sdk"].get("source_commit") == PRODUCT
            and code["files"].get("windows-runtime-provenance.json") == row(provenance_raw),
            "Original source-MSVC provenance is not bound to the complete code receipt.")
    require(sdk.get("builder", {}).get("source_commit") == PRODUCT
            and sdk["builder"].get("source_tree") == PRODUCT_TREE
            and provenance["sdk"].get("manifest_sha256") == row(sdk_raw)["sha256"]
            and code["files"].get("notices/ffmpeg6-sdk/ffmpeg6-msvc-sdk.json") == row(sdk_raw),
            "The retained source SDK belongs to another exact source or code tree.")
    return installed_versions(provenance.get("installed_versions"))


def source_gate(qualification, tests_raw):
    require(qualification.get("schema") == "resonance.musicgen-continuation-source/1"
            and qualification.get("status") == "PASS"
            and qualification.get("product_commit") == PRODUCT
            and qualification.get("source_commit") == os.environ["SOURCE_SHA"]
            and qualification.get("workflow_commit") == os.environ["GITHUB_SHA"]
            and all(type(qualification.get(key)) is int for key in ("passed", "failed", "skipped", "pytest_exit"))
            and qualification.get("passed") == SOURCE_CASES
            and qualification.get("failed") == 0 and qualification.get("skipped") == 0
            and qualification.get("pytest_exit") == 0
            and qualification.get("production_files_unchanged") == 556
            and qualification.get("log_bytes") == len(tests_raw)
            and qualification.get("log_sha256") == row(tests_raw)["sha256"],
            "The complete same-source pre-acquisition contract gate did not pass.")


def closed_phase(value, before):
    require(value.get("production_before") == value.get("production_after") == before
            and value.get("held_contexts_exited") is True
            and all(c.get("status") == "PASS" and c.get("family_quiescent") is True
                    for c in value.get("commands", [])),
            "A phase did not close its actual source and owned process lifetimes.")


def write_archive(path, entries, package, carrier):
    """Stream exact held files; never collect a native binary in a byte array."""
    package._rows({name: expected for name, (_source, expected) in entries.items()})
    with path.open("xb", buffering=0) as destination:
        with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED,
                             compresslevel=6, allowZip64=True) as archive:
            for name, (source, expected) in sorted(entries.items()):
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | 0o644) << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                info.file_size = expected["bytes"]
                if type(source) is bytes:
                    require(row(source) == expected, "Metadata changed before archive publication.")
                    incoming = io.BytesIO(source)
                    context = incoming
                else:
                    before = package.plain(source)
                    require(before.st_nlink == 1 and before.st_size == expected["bytes"],
                            "A code source differs from its original receipt.")
                    context = package.verified_reader(source,
                        expected_identity=package.file_identity(before))
                with context as incoming, archive.open(info, "w", force_zip64=True) as outgoing:
                    digest, count = hashlib.sha256(), 0
                    while block := incoming.read(MIB):
                        count += len(block)
                        require(count <= expected["bytes"], "Archive input grew.")
                        digest.update(block)
                        outgoing.write(block)
                    require(count == expected["bytes"] and digest.hexdigest() == expected["sha256"],
                            "Archive input differs from its exact admitted bytes.")
                    if type(source) is not bytes:
                        require(carrier.held_hash(incoming, count) == expected["sha256"]
                                and package.file_identity(package.plain(source)) == package.file_identity(before),
                                "An archive input changed while its original handle was held.")
                require(destination.tell() <= MAX_ARCHIVE, "The code companion ZIP exceeds its transfer bound.")
        destination.flush()
        os.fsync(destination.fileno())
    require(path.stat().st_size <= MAX_ARCHIVE, "The complete ZIP exceeds its transfer bound.")


def verify_archive(path, expected, package, carrier):
    """Require the original physical ZIP closure and every raw member's inverse."""
    package._rows(expected)
    layout, _ = load_bound(package.SOURCE / "packaging/create_delivery.py", PUBLISHER_BLOB)
    info = package.plain(path)
    require(info.st_nlink == 1 and 0 < info.st_size <= MAX_ARCHIVE,
            "The complete ZIP is not a bounded independent file.")
    with package.verified_reader(path, expected_identity=package.file_identity(info)) as held:
        checksum = carrier.held_hash(held, info.st_size)
        end = zipfile._EndRecData(held)
        require(end is not None and end[zipfile._ECD_SIZE] <= 32 * MIB
                and end[zipfile._ECD_ENTRIES_TOTAL] <= package.MAX_FILES
                and not end[zipfile._ECD_DISK_NUMBER] and not end[zipfile._ECD_DISK_START],
                "The physical ZIP directory exceeds its fixed bound.")
        held.seek(0)
        with zipfile.ZipFile(held, "r") as archive:
            members = archive.infolist()
            require(len(members) == len(expected)
                    and len({entry.filename for entry in members}) == len(members),
                    "The ZIP contains missing, duplicate or extra files.")
            package._names([entry.filename for entry in members])
            require({entry.filename for entry in members} == set(expected),
                    "The ZIP file set differs from its complete manifest.")
            for entry in members:
                wanted = expected[entry.filename]
                require(entry.orig_filename == entry.filename and not entry.is_dir()
                        and entry.create_system == 3
                        and stat.S_ISREG(entry.external_attr >> 16)
                        and entry.external_attr & 0xffff == 0
                        and entry.flag_bits & ~0x800 == 0
                        and entry.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                        and entry.file_size == wanted["bytes"],
                        "A ZIP member has an alias, unsupported type, flags or length.")
            # Exact existing public producer functions close local/central
            # headers, ZIP64 local sizes, inter-member gaps and deflate tails.
            offsets = layout._zip_layout(held, end, members, lambda: False)
            for entry in members:
                layout._compressed_frame(held, entry, offsets[entry.filename], lambda: False)
                wanted = expected[entry.filename]
                digest, count = hashlib.sha256(), 0
                with archive.open(entry, "r") as incoming:
                    while block := incoming.read(MIB):
                        count += len(block)
                        require(count <= wanted["bytes"], "A ZIP member expanded past its bound.")
                        digest.update(block)
                require(count == wanted["bytes"] and digest.hexdigest() == wanted["sha256"],
                        "A ZIP member differs from the exact retained original.")
        require(carrier.held_hash(held, info.st_size) == checksum
                and package.file_identity(package.plain(path)) == package.file_identity(info),
                "The complete ZIP changed during inverse verification.")
    return {"bytes": info.st_size, "sha256": checksum,
            "files": len(expected), "expanded_bytes": sum(r["bytes"] for r in expected.values())}



def bind_installed_receipts(installed, originals, phases):
    """Bind the held envelopes, held raw originals and owning phase receipts."""
    for name, phase in (("check", "install"), ("prepare", "models"),
                        ("first", "first"), ("resume", "resume")):
        require(phases[phase].get("installed_phase") == row(installed[name]),
                "A carrier phase no longer binds the held installed envelope.")
    for name in ("first", "resume"):
        envelope = json.loads(installed[name])
        require(envelope.get("original_continuation_receipt") == row(originals[name]),
                "A held installed envelope does not bind the held original continuation.")


def source_archive(path, product, listing, package, carrier, observer):
    """Preserve every Git-bound file; current source exceeds the old TAR cap."""
    require(1 <= len(listing) <= 10000, "The complete source listing is outside its bound.")
    files, entries, total = {}, {}, 0
    for name, identity in sorted(listing.items()):
        require(identity.get("mode") == "100644", "Unexpected committed source mode.")
        raw, observed = observer.snapshot(product / name, 8 * MIB)
        require(observer.blob(raw) == identity["git_blob"],
                "A source file differs from its exact committed Git blob.")
        total += len(raw)
        require(total <= MAX_SOURCE_EXPANDED, "Complete corresponding source exceeds its expanded bound.")
        files[name] = {**observed, **identity}
        entries["Resonance-source/" + name] = (product / name, observed)
    source_manifest = encode({"schema": "resonance.musicgen-corresponding-source/1",
        "source_commit": PRODUCT, "source_tree": PRODUCT_TREE, "files": files})
    require(total + len(source_manifest) <= MAX_SOURCE_EXPANDED,
            "Source metadata exceeds the complete expanded source bound.")
    entries["source-manifest.json"] = (source_manifest, row(source_manifest))
    write_archive(path, entries, package, carrier)
    require(path.stat().st_size <= MAX_SOURCE_EXPANDED, "The corresponding-source ZIP is oversized.")
    expected = {name: value[1] for name, value in entries.items()}
    inverse = verify_archive(path, expected, package, carrier)
    return {**inverse, "source_files": len(files), "source_bytes": total,
            "source_manifest": row(source_manifest)}, expected


def publish_delivery(stage, output, delivery, delivery_raw, archive_name,
                     archive_expected, source_name, source_expected, package, carrier):
    """Hold every committed file across inverse checks and the final hash sweep."""
    package.publish_directory_no_replace(stage, output)
    package.checked_directory(package.model_manifest.local_path(output))
    expected_files = {**delivery["files"], "delivery.json": row(delivery_raw)}
    require(package._inventory(output, lambda: False) == set(expected_files),
            "The published transfer has missing or unexpected files.")
    with ExitStack() as stack:
        held = []
        for name, expected in expected_files.items():
            path = output / name
            before = package.plain(path)
            require(before.st_nlink == 1 and before.st_size == expected["bytes"],
                    "A published transfer file changed length or identity.")
            identity = package.file_identity(before)
            stream = stack.enter_context(package.verified_reader(path, expected_identity=identity))
            require(carrier.held_hash(stream, expected["bytes"]) == expected["sha256"],
                    "A published transfer file changed.")
            held.append((path, stream, identity, expected))
        require(verify_archive(output / archive_name, archive_expected, package, carrier)
                == delivery["complete_zip_inverse"], "Published code ZIP inverse changed.")
        require(verify_archive(output / source_name, source_expected, package, carrier)
                == delivery["source_zip_inverse"], "Published source ZIP inverse changed.")
        for path, stream, identity, expected in held:
            require(carrier.held_hash(stream, expected["bytes"]) == expected["sha256"]
                    and package.file_identity(package.plain(path)) == identity,
                    "An earlier published transfer file changed during later verification.")
        require(package._inventory(output, lambda: False) == set(expected_files),
                "The published transfer inventory changed before context exit.")


def guide(original):
    prefix = (
        "# Готовий MusicGen-CPU для перевіреного портативного Резонансу\n\n"
        "Код Python, PyAV та AudioCraft у цьому комплекті вже зібраний для Windows x64 CPU. "
        "Компілятор MSVC, MSYS2 та самостійне збирання користувачу не потрібні.\n\n"
        "Використовуйте відповідний Application ZIP основної програми з джерела " + PRODUCT + ". "
        "У його вихідній папці Universal-Research-Library запустіть SetupOnThisPC.cmd і виберіть "
        "нову папку результату встановлення. Майстер створить у ній окрему папку bundle "
        "з установленою програмою та її .venv; вихідний комплект залишиться окремо.\n\n"
        "Після завершення встановлення розпакуйте MusicGen-CPU у ту саму папку результату: "
        "папки bundle і MusicGen-CPU мають лежати поруч. Наприклад, якщо вибрано D:\\Resonance, "
        "встановлена програма лежить у D:\\Resonance\\bundle, а цей комплект — у "
        "D:\\Resonance\\MusicGen-CPU. Не переміщуйте й не перейменовуйте встановлену .venv. "
        "Відкрийте MusicGen-CPU\\SetupMusicGenOnThisPC.cmd. Він використовує тільки "
        "завершене встановлення в сусідній bundle і делегує незмінений майстер MusicGen.\n\n"
        "Незмінені SetupMusicGenModels.cmd та оригінальна інструкція нижче збережені для старого "
        "розташування Universal-Research-Library і команди Setup.cmd. Для цього маршруту потрібні "
        "описані вище bundle та SetupMusicGenOnThisPC.cmd. Умови згоди, вибір нової папки моделі "
        "й подальші кроки MusicGen залишаються тими самими.\n\n"
        "Архів не містить ваг MusicGen/T5, аудіо цієї перевірки чи окремих команд FFmpeg. "
        "Після вашої явної згоди незмінений майстер завантажить шість точно визначених файлів моделей "
        "та три оригінальні набори нативних компонентів. Умови моделей, оригінальні ліцензії й картки "
        "містяться в tools/musicgen-setup. FFmpeg для Аудіостудії готується звичайним майстром програми.\n\n"
        "qualification містить фактичні машинні записи встановленої генерації: 25 секунд, звичайне "
        "скасування після прийнятого фрагмента та продовження ще на 5 секунд у новому процесі. "
        "Це перевірка виконання й збереження фрагментів; людське прослуховування тут не заявляється. "
        "source-build містить відповідний повний вихідний архів і точні джерела перевірки, "
        "а qualification/distribution-notices.json індексує збережені ліцензійні матеріали.\n\n"
        "## Оригінальна інструкція продукту\n\n")
    return prefix.encode("utf-8") + original


def assemble(args):
    require(sys.platform == "win32" and sys.version_info[:3] == (3, 11, 9)
            and sys.flags.isolated and sys.dont_write_bytecode
            and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
            "Use the original isolated hosted source controller.")
    carrier, carrier_raw = load_bound(Path(__file__).with_name("musicgen_continuation_carrier.py"), CARRIER_BLOB)
    observer, helper_raw = carrier.load_observer(args.helper)
    require((carrier.PRODUCT, carrier.PRODUCT_TREE) == (PRODUCT, PRODUCT_TREE), "Carrier source changed.")
    product, work = observer.directory(args.product), observer.directory(args.work)
    temporary = observer.directory(Path(os.environ["RUNNER_TEMP"]).resolve(strict=True))
    run = os.environ["GITHUB_RUN_ID"] + "-" + os.environ["GITHUB_RUN_ATTEMPT"]
    require(work == temporary / ("resonance-musicgen-continuation-" + run),
            "Use this operation's exact qualified work tree.")
    output = temporary / ("musicgen-companion-delivery-" + run)
    require(not os.path.lexists(output), "The companion delivery destination already exists.")
    source = product / "carr-library"
    before = observer.source_snapshot(product)
    package, package_raw = load_bound(source / "packaging/package_musicgen_companion.py", PACKAGER_BLOB)
    preparer = observer.load_script("_musicgen_delivery_original_preparer",
        source / "scripts/prepare_musicgen_windows_runtime.py", carrier.PINS["scripts/prepare_musicgen_windows_runtime.py"])
    setup = observer.load_script("_musicgen_delivery_original_setup",
        source / "packaging/setup_musicgen_models.py", carrier.PINS["packaging/setup_musicgen_models.py"])
    shared = observer.load_script("_musicgen_delivery_original_shared",
        source / "scripts/musicgen_qualification.py", carrier.PINS["scripts/musicgen_qualification.py"])
    core = carrier.admitted_core(args, observer)
    bundle = Path(core[2]["bundle"])
    manifest_sha256 = core[2]["bundle_manifest_sha256"]
    git = package.GitSource(product)
    listing = git.files(PRODUCT)
    require(git.tree(PRODUCT) == PRODUCT_TREE and len(listing) == 4143, "The complete product source changed.")
    tooling = observer.directory(Path(__file__).resolve().parents[2])
    control_git = package.GitSource(tooling)
    control_commit = os.environ["SOURCE_SHA"]
    control_tree = control_git.tree(control_commit)
    control_listing = control_git.files(control_commit)
    require(control_tree == os.environ["SOURCE_TREE"]
            and set(control_listing) - set(listing) == DIAGNOSTICS
            and len(control_listing) == len(listing) + len(DIAGNOSTICS)
            and all(control_listing.get(name) == value for name, value in listing.items()),
            "The qualification checkout changes original product source.")
    code_root = observer.directory(work / "code-companion/code")
    if shutil.disk_usage(temporary).free < MAX_ARCHIVE + MAX_SOURCE_EXPANDED + MAX_EVIDENCE + 512 * MIB:
        raise OSError("Insufficient free space for the bounded independent companion archive.")
    with tempfile.TemporaryDirectory(prefix=".musicgen-delivery-", dir=temporary) as scratch:
        stage = Path(scratch) / "delivery"
        stage.mkdir()
        with ExitStack() as stack:
            held = HeldInputs(package, stack)
            selected = {}
            def retain(name, path, maximum=16 * MIB):
                raw = held.read(path, maximum)
                require(name not in selected, "A fixed qualification path was repeated.")
                selected[name] = raw
                require(sum(len(value) for key, value in selected.items() if key.startswith("qualification/"))
                        <= MAX_EVIDENCE, "The complete selected qualification exceeds its bound.")
                return raw
            code_raw = retain("runtime-code.json", work / "code-companion/runtime-code.json")
            code = observer.decode(code_raw)
            require(row(code_raw)["sha256"] == args.code_sha256,
                    "The independent pre-weight code receipt changed.")
            current_code = preparer.code_inventory(code_root, package.model_manifest)
            require(code == preparer.code_payload(code_root, current_code, PRODUCT, shared),
                    "Only the complete original model-free code tree may be packaged.")
            package._rows(code["files"], maximum=package.MAX_CODE,
                          count=package.model_manifest.MAX_MODEL_FILES - 32)
            provenance_raw = held.read(code_root / "windows-runtime-provenance.json", MIB)
            sdk_raw = held.read(code_root / "notices/ffmpeg6-sdk/ffmpeg6-msvc-sdk.json", 16 * MIB)
            provenance, sdk = observer.decode(provenance_raw), observer.decode(sdk_raw)
            versions = bind_provenance(code, provenance, sdk, provenance_raw, sdk_raw)
            package._source_sdk(code_root, git, PRODUCT, listing, {"provenance": provenance, "sdk": sdk})
            setup_files, _lock, native_raw = package._setup(git, PRODUCT)
            acquisition = package._native_plan(native_raw, code["files"])
            package._native_metadata(code_root, code["files"], acquisition)
            package._verify_deferred_originals(code_root, acquisition, lambda: False)
            profile_raw = held.read(code_root / package.PROFILE, MIB)
            require(row(profile_raw) == code["files"][package.PROFILE], "The inference profile bytes changed.")
            package._profile(profile_raw)
            reports = {}
            for phase in carrier.PHASES:
                raw = retain("qualification/carrier-" + phase + ".json", work / "evidence" / ("carrier-" + phase + ".json"))
                value, captured = carrier.receipt(observer, work, phase)
                require(captured == row(raw), "A phase receipt changed during admission.")
                closed_phase(value, before)
                reports[phase] = value
            require(reports["finalize"].get("received_core_authority_unchanged") is True
                    and reports["finalize"].get("core_plan_sha256") == args.core_plan_sha256
                    and reports["finalize"].get("bundle_manifest_sha256") == manifest_sha256
                    and reports["audit"].get("code_receipt") == row(code_raw),
                    "No same-core, pre-weight and final installed qualification exists.")
            held_originals = {phase: retain("qualification/continuation-" + phase + ".json",
                work / "evidence" / ("continuation-" + phase + ".json")) for phase in ("first", "resume")}
            held_installed = {}
            for phase in ("check", "prepare", "first", "resume"):
                raw = retain("qualification/continuation-" + phase + "-installed.json",
                    work / "evidence" / ("continuation-" + phase + "-installed.json"))
                held_installed[phase] = raw
                require(carrier.installed_receipt(observer, work, phase, bundle, manifest_sha256) == row(raw),
                        "An installed envelope changed during admission.")
            bind_installed_receipts(held_installed, held_originals, reports)
            originals = {}
            model_raw = retain("qualification/qualified-local-model.json", work / "prepared-musicgen/local-model.json")
            for phase in ("first", "resume"):
                raw = held_originals[phase]
                value = observer.decode(raw)
                require(value.get("execution_context") == "INSTALLED_FINAL_CORE"
                        and value.get("manifest") == row(model_raw) and value.get("code_receipt") == row(code_raw)
                        and value.get("runtime_before") == value.get("runtime_after")
                        and value.get("production_before") == value.get("production_after") == before
                        and value.get("observer_restored") is True and "observer_error" not in value
                        and len(value.get("workers", [])) == 1,
                        "The original installed worker or complete runtime did not settle unchanged.")
                observer.validate_worker(value["workers"][0])
                originals[phase] = value
            require(originals["first"]["status"] == "CANCELLED_WITH_ACCEPTED_FIRST_CHUNK"
                    and originals["resume"]["status"] == "CONTINUATION_MECHANICS_PASS"
                    and originals["first"]["controller_pid"] != originals["resume"]["controller_pid"]
                    and originals["resume"]["first_receipt"] == row(selected["qualification/continuation-first.json"])
                    and originals["resume"]["final_audio"]["frames"] == 30 * 48000,
                    "Actual accepted 25-second cancellation and fresh-process continuation are required.")
            model_verified = setup.verify(work / "prepared-musicgen/local-model.json")
            require(held.read(work / "prepared-musicgen/model-setup/runtime-code.json") == code_raw,
                    "The qualified model copy has another code receipt.")
            for phase in ("audit", "install", "first", "resume"):
                for suffix in ("before", "after", "cleanup"):
                    raw = retain("qualification/firewall-" + phase + "-" + suffix + ".json",
                        work / "evidence" / ("firewall-" + phase + "-" + suffix + ".json"))
                    if suffix == "cleanup":
                        value = observer.decode(raw)
                        require(value.get("status") == "PASS" and value.get("source_commit") == PRODUCT
                                and value.get("source_tree") == PRODUCT_TREE and value.get("phase") == phase
                                and value.get("workflow_commit") == os.environ["GITHUB_SHA"]
                                and value.get("run_id") == os.environ["GITHUB_RUN_ID"]
                                and value.get("run_attempt") == os.environ["GITHUB_RUN_ATTEMPT"]
                                and value.get("before_sha256") == reports[phase]["policy_before"]["sha256"]
                                and len(value.get("removed_rule_names", [])) == (7 if phase == "audit" else 11 if phase == "install" else 13),
                                "The original exact owned policy did not close.")
            for name in ("audit-profile", "audit-worker-import", "audit-ffmpeg", "capture-code"):
                for suffix in (".stdout", ".stderr"):
                    retain("qualification/" + name + suffix, work / "evidence" / (name + suffix))
            source_results = Path(os.environ["GITHUB_WORKSPACE"]) / "musicgen-continuation-source-results"
            source_originals = {}
            for name in ("source-before.json", "dependencies.json", "source-tests.txt", "qualification.json"):
                source_originals[name] = retain("qualification/source/" + name, source_results / name)
            source_gate(observer.decode(source_originals["qualification.json"]), source_originals["source-tests.txt"])
            retain("qualification/core-plan.json", core[1].plan)
            require(row(selected["qualification/core-plan.json"])["sha256"] == args.core_plan_sha256,
                    "The original core plan differs from the independently passed digest.")
            retain("qualification/core-bundle-manifest.json", bundle / "bundle-manifest.json")
            require(row(selected["qualification/core-bundle-manifest.json"])["sha256"] == manifest_sha256,
                    "The actual core manifest changed.")
            retain("qualification/toolchain.json", work / "evidence/toolchain.json")
            selected.update(setup_files)
            launcher_source = "carr-library/packaging/SetupMusicGenOnThisPC.cmd"
            launcher_raw = held.read(tooling / launcher_source, 65536)
            require(observer.blob(launcher_raw) == LAUNCHER_BLOB
                    and control_listing[launcher_source]["git_blob"] == LAUNCHER_BLOB,
                    "The exact owner-local launcher source changed.")
            selected["SetupMusicGenOnThisPC.cmd"] = launcher_raw
            original_guide = git.blob(GUIDE_BLOB)
            require(listing.get("carr-library/docs/START_MUSICGEN_UK.md", {}).get("git_blob") == GUIDE_BLOB,
                    "The original product guide changed.")
            guide_raw = guide(original_guide)
            selected["START_MUSICGEN_UK.txt"] = guide_raw
            selected["qualification/distribution-notices.json"] = encode(
                package.distribution_notices(code_root, code["files"], versions))
            selected["source-build/package_musicgen_companion.py"] = package_raw
            for name in sorted(DIAGNOSTICS):
                raw = held.read(tooling / name, MIB)
                require(observer.blob(raw) == control_listing[name]["git_blob"],
                        "A retained qualification source differs from its immutable object.")
                selected["source-build/qualification/" + name] = raw
            require(sum(len(value) for key, value in selected.items() if key.startswith("qualification/"))
                    <= MAX_EVIDENCE, "The complete generated evidence exceeds its bound.")
            archive_name = "MusicGen-source-" + PRODUCT[:12] + ".zip"
            source_path = stage / archive_name
            source_record, source_expected = source_archive(source_path, product, listing, package, carrier, observer)
            source_id = {key: source_record[key] for key in ("bytes", "sha256")}
            delivered_code = {name: value for name, value in code["files"].items()
                              if name not in acquisition["deferred"]}
            payload = {"code/" + name: (code_root / name, value)
                       for name, value in delivered_code.items()}
            payload["source-build/" + archive_name] = (source_path, source_id)
            for name, raw in selected.items():
                require(name not in payload, "Qualification metadata collides with delivered code.")
                payload[name] = (raw, row(raw))
            manifest = {"schema": SCHEMA, "source_commit": PRODUCT, "source_tree": PRODUCT_TREE,
                "qualification_source_commit": control_commit, "qualification_source_tree": control_tree,
                "workflow_commit": os.environ["GITHUB_SHA"], "run_id": os.environ["GITHUB_RUN_ID"],
                "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"], "core_plan_sha256": args.core_plan_sha256,
                "bundle_manifest_sha256": manifest_sha256, "code_receipt": row(code_raw),
                "native_finalize": row(selected["qualification/carrier-finalize.json"]),
                "source_archive": {"path": "source-build/" + archive_name, **source_record},
                "native_acquisitions": acquisition["receipt"], "boundaries": dict(BOUNDARIES),
                "owner_local_launcher": {"path": "SetupMusicGenOnThisPC.cmd",
                    "git_blob": LAUNCHER_BLOB, **row(launcher_raw), "application_directory": "../bundle",
                    "setup_helper": "tools/setup_musicgen_models.py",
                    "source_path": "source-build/qualification/" + launcher_source},
                "files": {name: expected for name, (_source, expected) in payload.items()}}
            package._rows(manifest["files"])
            manifest_raw = encode(manifest)
            require(len(manifest_raw) <= 16 * MIB, "The complete companion manifest is oversized.")
            payload["companion-manifest.json"] = (manifest_raw, row(manifest_raw))
            entries = {"MusicGen-CPU/" + name: value for name, value in payload.items()}
            zip_name = "MusicGen-CPU-" + PRODUCT[:12] + ".zip"
            zip_path = stage / zip_name
            write_archive(zip_path, entries, package, carrier)
            inverse = verify_archive(zip_path, {name: value[1] for name, value in entries.items()}, package, carrier)
            source_inverse = {key: source_record[key] for key in ("bytes", "sha256", "files", "expanded_bytes")}
            require(verify_archive(source_path, source_expected, package, carrier) == source_inverse,
                    "The complete source ZIP changed after code assembly.")
            require(preparer.code_inventory(code_root, package.model_manifest) == code["files"],
                    "Qualified original code changed during assembly.")
            package._verify_deferred_originals(code_root, acquisition, lambda: False)
            require(setup.verify(work / "prepared-musicgen/local-model.json") == model_verified,
                    "The actual qualified model inventory changed during assembly.")
            require(observer.source_snapshot(product) == before
                    and Path(args.helper).read_bytes() == helper_raw
                    and Path(__file__).with_name("musicgen_continuation_carrier.py").read_bytes() == carrier_raw,
                    "Source/observer bytes changed during packaging.")
            _control, _publisher, plan_after, source_after, manifest_after = core[0].read_plan(core[1])
            require((plan_after, source_after, manifest_after) == (core[2], core[3], core[4]),
                    "The original received core authority changed during packaging.")
            held.recheck(carrier)
        # A PASS delivery is published only after original held input contexts exit.
        package._write(stage / "companion-manifest.json", manifest_raw)
        package._write(stage / "START_MUSICGEN_UK.txt", guide_raw)
        delivery = {"schema": DELIVERY_SCHEMA, "status": "PASS", "source_commit": PRODUCT,
            "source_tree": PRODUCT_TREE, "workflow_commit": os.environ["GITHUB_SHA"],
            "run_id": os.environ["GITHUB_RUN_ID"], "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"],
            "held_inputs_exited": True, "source_and_core_unchanged": True,
            "complete_zip_inverse": inverse, "source_zip_inverse": source_inverse,
            "manifest_sha256": row(manifest_raw)["sha256"],
            "files": {zip_name: {key: inverse[key] for key in ("bytes", "sha256")},
                      archive_name: source_id, "companion-manifest.json": row(manifest_raw),
                      "START_MUSICGEN_UK.txt": row(guide_raw)}, "boundaries": dict(BOUNDARIES)}
        delivery_raw = encode(delivery)
        require(sum(value["bytes"] for value in delivery["files"].values()) + len(delivery_raw)
                <= MAX_ARCHIVE - MIB, "The five-file transfer exceeds its aggregate allowance.")
        package._write(stage / "delivery.json", delivery_raw)
        require(package._inventory(stage, lambda: False) == set(delivery["files"]) | {"delivery.json"},
                "Unexpected files entered the dedicated transfer directory.")
        for name, expected in delivery["files"].items():
            checksum, size = package.model_manifest._digest_snapshot(stage / name,
                max_bytes=expected["bytes"], expected_root=stage, require_unlinked=True)
            require(expected == {"bytes": size, "sha256": checksum}, "A final transfer file changed.")
        require(package._read(stage / "delivery.json") == encode(delivery), "The final delivery receipt changed.")
        publish_delivery(stage, output, delivery, delivery_raw, zip_name,
            {name: value[1] for name, value in entries.items()}, archive_name, source_expected, package, carrier)
    observer.write_new(work / "evidence/companion-delivery.json", delivery)
    print(json.dumps({"status": "PASS", "delivery_directory": str(output), "manifest_sha256": delivery["manifest_sha256"],
                      "archive": delivery["files"][zip_name], "models_included": False}, sort_keys=True), flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("product", "work", "helper"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("code-sha256", "core-plan-sha256"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    try:
        return assemble(args)
    except BaseException as error:
        try:
            print(json.dumps({"schema": DELIVERY_SCHEMA, "status": "FAIL",
                "error_type": type(error).__name__, "error": str(error)[:4096]}, ensure_ascii=True), flush=True)
        except BaseException as secondary:
            error.add_note("Bounded delivery failure output also failed: " + str(secondary)[:1024])
        raise


if __name__ == "__main__":
    raise SystemExit(main())
