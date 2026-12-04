"""Rebuild only the visible-progress Setup wrapper over the exact accepted CORE.

The original private Setup is admitted byte-for-byte and installed in a fresh,
owned temporary location solely to recover its complete sealed payload. That
payload is copied through the unchanged builder and verified against the
original manifest, then the temporary original installation is uninstalled.
The new compiled wrapper must pass the unchanged native lifecycle. Original
CORE acceptance remains original evidence; wrapper source identity is separate.
No network request, publication, signing or model operation occurs here.
"""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import runpy
import shutil
import stat
import subprocess
import sys
from types import SimpleNamespace
import zipfile

APP = "6556e370c7b179161148c03ee74c375ccdf99be5"
APP_TREE = "9e9e9ff2c419461e5584fe6059311dcd2d69f464"
BASE = "86ea7a00f2f1d8f923ff3fc0e7d965d6dc6dba6f"
BASE_TREE = "7eb4b4d5e43e10180c6868da31986fdf1965ccba"
REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
TEMPLATE = "carr-library/packaging/windows_installer/setup.iss.in"
TEMPLATE_BASE = "4b8ad93718e4e04e088478648247552ca1969ac8"
TEMPLATE_FIXED = "ec76a937afaf5b8288e93e556de9bcdf6bf22da3"
TEMPLATE_SHA256 = "bcd8f927f88bf1f0d5d2bf2c1cb11a84d3ddc00ee5fa585a157239de76d14bf3"
ADMISSION = "carr-library/scripts/qualify_setup_nvda_installed_identity.py"
ADMISSION_BLOB = "09f5183b17831999103db472617bca8ebb149a7d"
ORIGINAL_OBSERVER = "carr-library/scripts/windows_setup_nvda_smoke.py"
ORIGINAL_OBSERVER_BLOB = "af2cb391272f626422368370e0eda2c6f6e27c03"
SOURCE_PINS = {
    "carr-library/packaging/windows_installer/build_setup.py": "7546c3c8b2601a5099143ab1d2231a3c02fd704b",
    "carr-library/packaging/windows_installer/maintenance.py": "3bd7ea6138102ef68d6bfb03779b1c7b2ed9cd90",
    "carr-library/packaging/windows_installer/prepare_inno.ps1": "8222437089386c87599299d45bf4ea2ce84f2db9",
    "carr-library/packaging/windows_installer/toolchain.lock.json": "5092ad9c032b5b497f00b841295263a997534f9c",
    "carr-library/scripts/windows_standard_installer_smoke.py": "f7ad5d260eb4c30809cbcb536094c13cc7b4c023",
    "carr-library/scripts/retain_standard_setup.py": "6b47aa300106252ddb693b04cd9560151d440c9e",
    "carr-library/scripts/publish_owner_draft.py": "7abbd74f15771e593894add35c5b6873ea5d23b0",
}
INPUTS = {
    "setup": {"id": 830705444, "name": "ResonanceSetup-6556e370c7b1.exe", "bytes": 898966510,
              "sha256": "54f0b6fa8837568c436b2b6d2a6f23fa1b78c405396469f758ccfe391dfa8212"},
    "qualification": {"id": 830707440, "name": "ResonanceSetup-Qualification-6556e370c7b1.zip",
                      "bytes": 707262, "sha256": "7cb14e0eff5fa2a19d9d1f3d86cff77401411aee03606739307e1010b8e86b69"},
    "sources": {"id": 830706798, "name": "Universal-Research-Library-Sources-6556e370c7b1.zip",
                "bytes": 311594934, "sha256": "65ae1363e5f264887121f64ac7d64e659a720fd96678c5a6bd9fc89e857ce243"},
}
RELEASE = {"id": 468746270, "asset_count": 5, "container_commit": "576c60ad86bae377cf5645908ad18e2c86aa72b8",
           "tag": "resonance-owner-47258194135-1-31b7f68e"}
MANIFEST_SHA256 = "c1a697090db3ec0171033c8f80de9cbeb71591ae44d2d093d3ff185826c15c69"
MAX_EVIDENCE = 130 * 1024**2
MAX_MEMBER = 32 * 1024**2
GIB = 1024**3


def require(value, message):
    if not value:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate structured field.")
        result[key] = value
    return result


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2,
                       allow_nan=False) + "\n").encode("utf-8")


def git(root, *arguments):
    executable = shutil.which("git")
    require(executable and Path(executable).is_absolute(), "Use the installed absolute Git executable.")
    return subprocess.check_output([str(Path(executable).resolve(strict=True)),
        "--no-replace-objects", "-C", str(root), *arguments], timeout=30)


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def ordinary(path, *, exists=True, directory=False):
    path = Path(path).absolute()
    require(all(part not in (".", "..") for part in path.parts), "Path traversal is not admitted.")
    for parent in path.parents:
        info = parent.lstat()
        require(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Use ordinary, unlinked parent directories.")
    if not exists:
        require(not os.path.lexists(path), "Use a new output path.")
        return path
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
            "Linked input or output is not admitted.")
    if directory:
        require(stat.S_ISDIR(info.st_mode), "Expected an ordinary directory.")
    else:
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "Expected one ordinary file.")
    return path


def identity(path):
    info = ordinary(path).stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def hashed(path, maximum=None):
    before = identity(path)
    require(maximum is None or 0 <= before[2] <= maximum, "File exceeds its finite byte bound.")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    require(identity(path) == before, "File changed while hashing.")
    return {"bytes": before[2], "sha256": digest}


def read_json(path, maximum=MAX_MEMBER):
    ordinary(path)
    require(0 < path.stat().st_size <= maximum, "Structured input exceeds its bound.")
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def write_new(path, raw):
    ordinary(path, exists=False)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def source_tree(root, commit):
    require(git(root, "rev-parse", "HEAD").decode().strip() == commit, "Source checkout changed.")
    require(not git(root, "status", "--porcelain", "--untracked-files=no").strip(),
            "Tracked source differs from its commit.")
    values = {}
    for line in git(root, "ls-tree", "-rz", "--full-tree", commit).split(b"\0"):
        if not line:
            continue
        header, name = line.split(b"\t", 1)
        mode, kind, sha = header.decode("ascii").split(" ")
        name = name.decode("utf-8")
        require(kind == "blob" and mode in ("100644", "100755"), "Source requires regular Git blobs.")
        values[name] = (mode, kind, sha)
    return values


def checked_source(root, relative, expected):
    path = ordinary(root / relative)
    raw = path.read_bytes()
    require(git_blob(raw) == expected, "Committed source bytes differ: " + relative)
    return raw


def source_identity(args):
    application = ordinary(args.source_root.parent, directory=True)
    qualification = ordinary(args.qualification_root, directory=True)
    app_files = source_tree(application, APP)
    qual_files = source_tree(qualification, args.qualification_commit)
    require(git(application, "rev-parse", "HEAD^{tree}").decode().strip() == APP_TREE,
            "Application tree differs.")
    require(git(qualification, "rev-parse", "HEAD^").decode().strip() == BASE
            and git(qualification, "rev-parse", "HEAD^^{tree}").decode().strip() == BASE_TREE,
            "Wrapper qualification must be one reviewed successor of the preserved source.")
    for relative, row in app_files.items():
        require(relative in qual_files and (qual_files[relative] == row or relative == TEMPLATE),
                "A CORE source or unrelated application file changed: " + relative)
    require(app_files[TEMPLATE][2] == TEMPLATE_BASE and qual_files[TEMPLATE][2] == TEMPLATE_FIXED,
            "Only the reviewed visible-progress template replacement is admitted.")
    for relative, expected in SOURCE_PINS.items():
        require(app_files[relative][2] == expected and qual_files[relative][2] == expected,
                "A reused builder or ownership helper changed.")
        checked_source(application, relative, expected)
        checked_source(qualification, relative, expected)
    template = checked_source(qualification, TEMPLATE, TEMPLATE_FIXED)
    require(len(template) == 12117 and hashlib.sha256(template).hexdigest() == TEMPLATE_SHA256,
            "The exact six-line template differs.")
    own = Path(__file__).resolve(strict=True)
    relative = own.relative_to(qualification).as_posix()
    require(git_blob(own.read_bytes()) == qual_files[relative][2], "The rebuilding caller is not committed.")
    for path, sha in ((ADMISSION, ADMISSION_BLOB), (ORIGINAL_OBSERVER, ORIGINAL_OBSERVER_BLOB)):
        checked_source(qualification, path, sha)
    return {"application": application, "qualification": qualification,
            "application_files": app_files, "qualification_files": qual_files,
            "qualification_tree": git(qualification, "rev-parse", "HEAD^{tree}").decode().strip()}


def exact_inputs(args):
    receipt = read_json(args.inputs_receipt)
    require(receipt.get("schema") == 1 and receipt.get("status") == "PASS"
            and receipt.get("repository") == REPOSITORY and receipt.get("application_commit") == APP
            and receipt.get("application_tree") == APP_TREE
            and receipt.get("qualification_commit") == args.qualification_commit
            and receipt.get("release") == RELEASE and set(receipt.get("inputs", {})) == set(INPUTS),
            "Use the complete original three-asset acquisition receipt.")
    root = ordinary(args.inputs, directory=True)
    rows = {}
    for key, expected in INPUTS.items():
        row = receipt["inputs"][key]
        require(set(row) == {"path", *expected} and all(row[name] == value for name, value in expected.items()),
                "Original private asset authority differs.")
        path = ordinary(Path(row["path"]))
        require(path == root / expected["name"], "Input asset escaped its fresh acquisition root.")
        require(hashed(path, expected["bytes"]) == {name: expected[name] for name in ("bytes", "sha256")},
                "Exact original private asset bytes changed.")
        rows[key] = path
    return rows


def original_bindings(args, inputs, retention):
    observer = runpy.run_path(str(args.qualification_root / ORIGINAL_OBSERVER))
    selected = SimpleNamespace(setup=inputs["setup"], qualification=inputs["qualification"],
        setup_sha256=INPUTS["setup"]["sha256"], setup_bytes=INPUTS["setup"]["bytes"],
        qualification_sha256=INPUTS["qualification"]["sha256"],
        qualification_bytes=INPUTS["qualification"]["bytes"])
    record = observer["retained_inputs"](selected, {"validate_bindings": retention.validate_bindings})
    require(record["bundle_manifest_sha256"] == MANIFEST_SHA256, "Original complete CORE identity differs.")
    with zipfile.ZipFile(inputs["qualification"]) as archive:
        manifest_raw = archive.read("bundle-manifest.json")
        delivery_raw = archive.read("delivery/application-installation-qualification.json")
    manifest = json.loads(manifest_raw, object_pairs_hook=unique)
    delivery = json.loads(delivery_raw, object_pairs_hook=unique)
    expected = record["original"]["corresponding_sources"]
    require(expected == {"name": INPUTS["sources"]["name"], "bytes": INPUTS["sources"]["bytes"],
                         "sha256": INPUTS["sources"]["sha256"]}, "Original corresponding source differs.")
    return record, manifest_raw, manifest, delivery_raw, delivery


def copy_wrapper_sources(args, source, destination):
    destination.mkdir()
    prefixes = ("carr-library/src/carr_library/", "carr-library/packaging/")
    records = {}
    for relative, row in source["application_files"].items():
        if not relative.startswith(prefixes):
            continue
        origin = source["qualification"] if relative == TEMPLATE else source["application"]
        expected = TEMPLATE_FIXED if relative == TEMPLATE else row[2]
        raw = checked_source(origin, relative, expected)
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        write_new(target, raw)
        records[relative] = {"git_blob": expected, "bytes": len(raw),
                            "sha256": hashlib.sha256(raw).hexdigest()}
    require(TEMPLATE in records and len(records) >= 530, "The complete consumed source copy is missing.")
    return records


def remove_recovery_install(standard, target, work):
    registered = standard.registry()
    if registered is not None:
        require(Path(registered["InstallLocation"]).resolve() == target.resolve(),
                "Refuse cleanup of another installation.")
        uninstaller = ordinary(target / "unins000.exe")
        standard.owned_process([uninstaller, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-",
            "/LOG=" + str(work / "recovery-uninstall.log")], cwd=work,
            log=work / "recovery-uninstall-process.log", timeout=300)
    require(standard.registry() is None, "Temporary original registration remains.")
    require(not (target / "app").exists() and not (target / "unins000.exe").exists(),
            "Temporary original application was not removed.")


def pack_checked(destination, members, maximum):
    require(len(members) == len({name.casefold() for name in members}), "Ambiguous archive paths.")
    expected = {}
    for name, path in members.items():
        relative = PurePosixPath(name)
        require(name and "\x00" not in name and "\\" not in name and ":" not in name and not relative.is_absolute()
                and all(part not in ("", ".", "..") for part in name.split("/")),
                "Unsafe archive member.")
        expected[name] = hashed(path)
    require(sum(row["bytes"] for row in expected.values()) <= maximum, "Archive payload exceeds its bound.")
    ordinary(destination, exists=False)
    with zipfile.ZipFile(destination, "x", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
        for name, path in sorted(members.items()):
            archive.write(path, name)
            require(hashed(path) == expected[name], "Source changed during archival.")
    with zipfile.ZipFile(destination) as archive:
        require(len(archive.infolist()) == len(expected) and set(archive.namelist()) == set(expected),
                "Final archive inventory differs.")
        for info in archive.infolist():
            checksum, count = hashlib.sha256(), 0
            require(not info.is_dir() and not info.flag_bits & 1 and info.file_size == expected[info.filename]["bytes"],
                    "Invalid final archive member.")
            with archive.open(info) as stream:
                for block in iter(lambda: stream.read(1024**2), b""):
                    count += len(block)
                    require(count <= info.file_size, "Final archive expanded unexpectedly.")
                    checksum.update(block)
            require({"bytes": count, "sha256": checksum.hexdigest()} == expected[info.filename],
                    "Final archive content differs.")
    return expected


def successor_bindings(build, lifecycle, original, manifest, delivery, proof, retention):
    retention.validate_bindings(build, lifecycle, delivery, manifest, proof, APP, APP_TREE, MANIFEST_SHA256)
    require(original["bundle_manifest_sha256"] == MANIFEST_SHA256
            and build["setup_sha256"] != INPUTS["setup"]["sha256"],
            "Do not relabel the original executable as a rebuilt wrapper.")
    require(proof["required_runtime_files"] == 475 and proof["payload_files"] == 547
            and proof["wheel_sha256"] == original["original"]["source_wheel"]["wheel_sha256"],
            "The accepted first-party payload changed.")


def collect(args, source, inputs, original, manifest_raw, manifest, delivery_raw, delivery,
            build_root, lifecycle_root, work, recovered, copied_sources):
    retention = load("progress_retention", source["application"] / "carr-library/scripts/retain_standard_setup.py")
    publisher = load("progress_publisher", source["application"] / "carr-library/scripts/publish_owner_draft.py")
    build = read_json(build_root / "setup-build.json")
    lifecycle = read_json(lifecycle_root / "result.json")
    require((build_root / "payload/bundle-manifest.json").read_bytes() == manifest_raw,
            "Rebuilt wrapper captured a different CORE manifest.")
    wheels = [name for name in manifest["files"]
              if name.startswith("wheelhouse/universal_research_library-") and name.endswith(".whl")]
    require(len(wheels) == 1, "Expected the exact single first-party wheel.")
    # Exact whole-wheel equality carries the original source proof forward; no
    # build-host tooling is imported into or installed in the sealed CORE driver.
    proof = original["original"]["source_wheel"]
    require(hashed(build_root / "payload" / wheels[0], 64 * 1024**2)["sha256"]
            == proof["wheel_sha256"] == manifest["files"][wheels[0]],
            "Recovered first-party wheel differs from its original full source proof.")
    successor_bindings(build, lifecycle, original, manifest, delivery, proof, retention)
    setup = ordinary(build_root / "compiled/ResonanceSetup.exe")
    require(hashed(setup) == {"bytes": build["setup_bytes"], "sha256": build["setup_sha256"]}
            and 0 < build["setup_bytes"] <= publisher.MAX_ASSET, "Compiled executable identity differs.")
    tool = read_json(args.toolchain_receipt)
    require(tool == build["toolchain"] and tool.get("version") == "6.7.4"
            and tool.get("upstream_signature") == "Valid" and tool.get("publisher") == "Pyrsys B.V.",
            "Compiler authority changed.")
    output = work / "owner"
    output.mkdir()
    wrapper = {"schema": "resonance-visible-progress-wrapper-source/1", "repository": REPOSITORY,
        "wrapper_commit": args.qualification_commit, "wrapper_tree": source["qualification_tree"],
        "qualification_parent": BASE, "payload_commit": APP, "payload_tree": APP_TREE,
        "payload_manifest_sha256": MANIFEST_SHA256,
        "template": {"path": TEMPLATE, "base_blob": TEMPLATE_BASE, "git_blob": TEMPLATE_FIXED,
                     "bytes": 12117, "sha256": TEMPLATE_SHA256, "added_lines": 6},
        "consumed_sources": copied_sources, "original_release": RELEASE, "original_assets": INPUTS,
        "original_full_application_run": 47258194135,
        "original_acceptance": "Preserved original CORE acceptance; no new full application test claim.",
        "source_wheel_proof": "Original source proof carried by exact whole-wheel SHA256 and complete sealed manifest equality.",
        "actual_current_acceptance": "Current unchanged install/repair/uninstall lifecycle passed.",
        "installer_nvda": "PENDING_SEPARATE_FULL16"}
    wrapper_path = output / "wrapper-source-authority.json"
    write_new(wrapper_path, encoded(wrapper))
    recovery_path = output / "core-recovery.json"
    write_new(recovery_path, encoded(recovered))
    delivery_path = output / "original-application-installation-qualification.json"
    write_new(delivery_path, delivery_raw)

    source_zip = output / "wrapper-source.zip"
    source_paths = [
        "carr-library/packaging",
        "carr-library/scripts",
        "carr-library/tests/packaging",
        ".github/workflows/resonance-setup-progress-rebuild.yml",
    ]
    require(all(any(name == p or name.startswith(p + "/") for name in source["qualification_files"])
                for p in source_paths), "Corresponding wrapper source inventory is incomplete.")
    subprocess.run([str(Path(shutil.which("git")).resolve(strict=True)), "--no-replace-objects",
        "-C", str(source["qualification"]), "archive", "--format=zip", "--output=" + str(source_zip),
        args.qualification_commit, *source_paths], check=True, timeout=60)
    ordinary(source_zip)
    source_readme = output / "SOURCE_IDENTITIES.txt"
    write_new(source_readme, (
        "CORE application source: " + APP + "\nCORE tree: " + APP_TREE +
        "\nThe nested original Sources ZIP is byte-identical to the accepted CORE source archive.\n"
        "Wrapper source: " + args.qualification_commit + "\nWrapper tree: " + source["qualification_tree"] +
        "\nwrapper-source.zip contains the corrected six-line progress template and exact building caller.\n"
        "The CORE wheel, dependencies, runtime and model bytes were not rebuilt or relabelled.\n").encode("utf-8"))
    sources = output / ("Resonance-Sources-" + APP[:12] + "-setup-" + args.qualification_commit[:12] + ".zip")
    source_inventory = pack_checked(sources, {
        "core/" + INPUTS["sources"]["name"]: inputs["sources"],
        "wrapper-source.zip": source_zip, "wrapper-source-authority.json": wrapper_path,
        "SOURCE_IDENTITIES.txt": source_readme}, 512 * 1024**2)
    source_digest = hashed(sources)

    evidence = {
        "bundle-manifest.json": build_root / "payload/bundle-manifest.json",
        "setup-build.json": build_root / "setup-build.json",
        "toolchain-receipt.json": args.toolchain_receipt,
        "ResonanceSetup.iss": build_root / "ResonanceSetup.iss",
        "delivery/application-installation-qualification.json": delivery_path,
        "wrapper/setup.iss.in": source["qualification"] / TEMPLATE,
        "wrapper/source-authority.json": wrapper_path,
        "wrapper/core-recovery.json": recovery_path,
        "original/" + INPUTS["qualification"]["name"]: inputs["qualification"],
    }
    for name, digest in build["maintenance_sha256"].items():
        path = ordinary(build_root / "helpers" / name)
        require(re.fullmatch(r"[A-Za-z0-9_.-]+", name) and hashed(path)["sha256"] == digest,
                "Captured maintenance helper differs.")
        evidence["maintenance/" + name] = path
    for path in sorted(lifecycle_root.rglob("*")):
        if path.is_dir():
            ordinary(path, directory=True)
        else:
            relative = path.relative_to(lifecycle_root).as_posix()
            evidence["gates/ci-results/standard-installer/" + relative] = ordinary(path)
    evidence_meta = {name: hashed(path, MAX_MEMBER) for name, path in evidence.items()}
    require(sum(row["bytes"] for row in evidence_meta.values()) <= MAX_EVIDENCE,
            "Bound evidence exceeds its allowance.")
    setup_name = INPUTS["setup"]["name"]
    receipt = {"schema": 1, "status": "PASS",
        "scope": "Rebuilt visible-progress wrapper with byte-identical accepted CORE payload",
        "source_commit": APP, "source_tree": APP_TREE, "wrapper_source": wrapper,
        "release_status": "unsigned-private-candidate", "authenticode_verified": False,
        "installer_nvda_verified": False, "unprivileged_account_qualification": "NOT_RUN",
        "installer_native_network_trace": "NOT_RUN", "human_nvda_acceptance": "NOT_RUN",
        "audio_listening": "NOT_RUN", "full_application_native_generated_speech": "ORIGINAL_PASS",
        "full_application_semantic_inference": "ORIGINAL_PASS",
        "complete_bundle_manifest_sha256": MANIFEST_SHA256, "source_wheel": proof,
        "setup": {"name": setup_name, **hashed(setup)},
        "corresponding_sources": {"name": sources.name, **source_digest,
                                  "members": source_inventory},
        "original_lifecycle": lifecycle, "evidence": evidence_meta}
    owner_receipt = output / "setup-owner-qualification.json"
    write_new(owner_receipt, encoded(receipt))
    qualification = output / INPUTS["qualification"]["name"]
    pack_checked(qualification, {"setup-owner-qualification.json": owner_receipt, **evidence}, MAX_EVIDENCE)
    guides = {
        "START_SETUP_UK.txt": (
            "Resonance: стандартний інсталятор\n\nЗапустіть " + setup_name +
            ". Типовий каталог: %LOCALAPPDATA%\\Programs\\Resonance.\n"
            "Після завершення відкрийте Resonance з меню Пуск. Компоненти програми вбудовано;\n"
            "встановлення використовує локальні перевірені файли. Бібліотеки залишаються окремо.\n"
            "Повідомлення про встановлення й оновлення тепер видиме та підлаштовує висоту під текст.\n"
            "Новий майстер пройшов реальні встановлення, ремонт і видалення зі збереженням бібліотеки.\n"
            "Окрема повна перевірка цього майстра з NVDA ще очікується.\n\n"
            "Збірку не підписано Authenticode. Ручне прослуховування не заявлено.\n"
            "SHA256 інсталятора: " + build["setup_sha256"] + "\nКод програми: " + APP +
            "\nКод майстра: " + args.qualification_commit +
            "\nАрхів Sources містить первісні вихідні тексти програми та окремі тексти виправленого майстра.\n"),
        "START_SETUP_EN.txt": (
            "Resonance: standard installer\n\nRun " + setup_name +
            ". Default: %LOCALAPPDATA%\\Programs\\Resonance.\n"
            "Open Resonance from the Start menu. Installation uses included verified local components.\n"
            "Libraries remain separate. Installation and update progress text is now visible and fitted.\n"
            "This rebuilt wrapper passed actual installation, repair and uninstall while retaining a library.\n"
            "Its separate complete visible-wizard NVDA qualification remains pending.\n\n"
            "This is an unsigned private candidate. Authenticode and human listening are not claimed.\n"
            "Installer SHA256: " + build["setup_sha256"] + "\nCORE source: " + APP +
            "\nWrapper source: " + args.qualification_commit +
            "\nThe Sources archive contains original CORE source and separate corrected wrapper source.\n"),
    }
    assets = [(setup_name, setup), (sources.name, sources), (qualification.name, qualification)]
    for name, text in guides.items():
        path = output / name
        write_new(path, text.encode("utf-8"))
        assets.append((name, path))
    artifact_root = ordinary(args.artifact_dir, directory=True)
    rows = []
    for name, path in assets:
        require(path.is_relative_to(artifact_root), "Owner asset escaped the temporary artifact root.")
        rows.append({"name": name, "file": path.relative_to(artifact_root).as_posix(), **hashed(path)})
    manifest_path = output / "owner-files.json"
    write_new(manifest_path, encoded({"schema": 1, "application_commit": APP, "files": rows}))
    require(len(publisher.read_manifest(artifact_root, manifest_path, APP)) == 5,
            "The successor private owner asset inventory is not exactly five.")
    return {"schema": 1, "status": "PASS", "application_commit": APP, "application_tree": APP_TREE,
        "wrapper_commit": args.qualification_commit, "wrapper_tree": source["qualification_tree"],
        "owner_manifest": str(manifest_path), "owner_assets": rows, "source_wheel": proof,
        "bundle_manifest_sha256": MANIFEST_SHA256, "actual_lifecycle": lifecycle,
        "payload_rebuilt": False, "installer_nvda": "PENDING_SEPARATE_FULL16"}


def rebuild(args):
    require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode,
            "Run from the admitted isolated Windows CORE driver without bytecode writes.")
    require(not os.environ.get("GH_TOKEN") and not os.environ.get("GITHUB_TOKEN"),
            "Native children must not inherit API credentials.")
    source = source_identity(args)
    admission = runpy.run_path(str(args.qualification_root / ADMISSION))
    admission["source_identity"](args)
    before = admission["installed_identity"](args)
    inputs = exact_inputs(args)
    retention = load("progress_original_retention", source["application"] / "carr-library/scripts/retain_standard_setup.py")
    original, manifest_raw, manifest, delivery_raw, delivery = original_bindings(args, inputs, retention)
    work = ordinary(args.work, exists=False)
    require(work.is_relative_to(ordinary(args.artifact_dir, directory=True))
            and not work.is_relative_to(source["application"]) and not work.is_relative_to(source["qualification"]),
            "Use a fresh dedicated temporary build root outside Git worktrees.")
    sealed_bytes = sum(path["bytes"] for path in original["archive_inventory"].values())
    require(sealed_bytes <= MAX_EVIDENCE and shutil.disk_usage(work.parent).free >= 20 * GIB,
            "Insufficient fresh disk space for exact payload recovery and wrapper compilation.")
    work.mkdir()
    wrapper_root = work / "wrapper-source"
    copied_sources = copy_wrapper_sources(args, source, wrapper_root)
    builder = load("progress_exact_builder", wrapper_root / "carr-library/packaging/windows_installer/build_setup.py")
    standard = load("progress_exact_lifecycle", source["application"] / "carr-library/scripts/windows_standard_installer_smoke.py")
    target, build_root, recovered = work / "original-recovery", work / "build", None
    require(standard.registry() is None and not target.exists(),
            "The isolated account must have no Resonance installation.")
    try:
        standard.owned_process([inputs["setup"], "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
            "/SP-", "/DIR=" + str(target), "/LOG=" + str(work / "recovery-install.log")],
            cwd=work, log=work / "recovery-install-process.log", timeout=1200)
        registered = standard.registry()
        require(registered and Path(registered["InstallLocation"]).resolve() == target.resolve(),
                "Original payload recovery registered another location.")
        installed = target / "app"
        require((installed / "bundle-manifest.json").read_bytes() == manifest_raw,
                "Installed original manifest differs from its sealed source.")
        builder.maintenance.bundle(installed, MANIFEST_SHA256, allow_installed=True)
        prepared = builder.prepare(installed, build_root, manifest_sha256=MANIFEST_SHA256, installed_bundle=True)
        builder.maintenance.bundle(build_root / "payload", MANIFEST_SHA256)
        require((build_root / "payload/bundle-manifest.json").read_bytes() == manifest_raw
                and prepared["source_commit"] == APP, "Captured payload identity changed.")
        recovered = {"schema": 1, "status": "PASS", "original_setup": INPUTS["setup"],
            "original_qualification": INPUTS["qualification"], "application_commit": APP,
            "application_tree": APP_TREE, "manifest_sha256": MANIFEST_SHA256,
            "sealed_files": len(manifest["files"]), "every_sealed_payload_file_reverified": True,
            "installed_venv_and_mutable_data_copied": False, "payload_bytes_rebuilt": False}
    finally:
        remove_recovery_install(standard, target, work)
    require(recovered is not None, "Original sealed payload was not recovered.")
    recovered["original_owned_uninstall"] = "PASS"
    compiled = builder.compile_setup(build_root, iscc=args.iscc, toolchain_receipt=args.toolchain_receipt)
    require(compiled["template_sha256"] != original["build"]["template_sha256"],
            "The generated wrapper did not change.")
    lifecycle_root = work / "lifecycle-evidence"
    standard.probe(build_root / "compiled/ResonanceSetup.exe", build_root / "setup-build.json",
                   work / "lifecycle-work", lifecycle_root)
    result = collect(args, source, inputs, original, manifest_raw, manifest, delivery_raw, delivery,
                     build_root, lifecycle_root, work, recovered, copied_sources)
    require(admission["installed_identity"](args) == before, "The separate CORE driver changed.")
    source_identity(args)
    for key, path in inputs.items():
        require(hashed(path, INPUTS[key]["bytes"]) == {name: INPUTS[key][name] for name in ("bytes", "sha256")},
                "An original accepted input changed during the rebuild.")
    write_new(args.report, encoded(result))
    print(json.dumps({"status": "PASS", "payload_commit": APP,
        "wrapper_commit": args.qualification_commit, "owner_manifest": result["owner_manifest"],
        "actual_lifecycle": "PASS", "installer_nvda": result["installer_nvda"]}, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--qualification-root", type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--source-proof", type=Path, required=True)
    parser.add_argument("--source-proof-sha256", required=True)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--inputs-receipt", type=Path, required=True)
    parser.add_argument("--artifact-dir", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--iscc", type=Path, required=True)
    parser.add_argument("--toolchain-receipt", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    rebuild(args)


if __name__ == "__main__":
    main()
