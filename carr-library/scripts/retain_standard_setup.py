"""Retain the already tested unsigned Setup and exact binding for owner delivery.

This collector performs no build, install, signing, network request or upload.
It runs only after the unchanged full delivery gate, and keeps the original
compiled executable and source archive in place for the private draft publisher.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import stat
import subprocess
import sys
import zipfile

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
REPOSITORY = PROJECT.parent
PUBLISHER_BLOB = "7abbd74f15771e593894add35c5b6873ea5d23b0"
MAX_EVIDENCE = 128 * 1024 * 1024
MAX_SINGLE_EVIDENCE = 32 * 1024 * 1024
LIFECYCLE = (
    "actual_inno_install", "actual_offline_runtime_bootstrap", "per_user_start_menu",
    "per_user_repair_uninstall_registration", "fresh_shortcut_collision_refused",
    "uninstaller_wrapper_removed", "native_launcher_prelaunch_lease",
    "live_job_preserved", "repair_retains_modified_and_foreign_files", "actual_repair",
    "actual_uninstall", "populated_library_bytes_preserved",
)
DELIVERY = (
    "local_native_preparation", "offline_installation", "native_dependencies",
    "actual_ukrainian_desktop", "launchers", "native_exe_launcher",
    "archive_union_verification", "installed_semantic_inference", "nvda_generated_speech",
)


def require(value, message):
    if not value:
        raise ValueError(message)


def unique(pairs):
    result = {}
    for name, value in pairs:
        require(name not in result, "Duplicate evidence key.")
        result[name] = value
    return result


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def metadata(path, maximum=MAX_SINGLE_EVIDENCE):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not (getattr(info, "st_file_attributes", 0) & 0x400)
            and 0 < info.st_size <= maximum, "Evidence is not one ordinary bounded file.")
    raw = path.read_bytes()
    require(len(raw) == info.st_size, "Evidence changed while reading.")
    return raw, json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)


def validate_bindings(build, lifecycle, delivery, manifest, proof, commit, tree, manifest_hash):
    require(build.get("schema") == 1 and build.get("status") == "BUILT_NOT_INSTALLED",
            "The original compiled Setup receipt is required.")
    require(build.get("source_commit") == lifecycle.get("source_commit") ==
            delivery.get("source_commit") == manifest.get("source_commit") ==
            proof.get("source_commit") == commit, "Setup and accepted application source differ.")
    require(delivery.get("source_tree") == manifest.get("source_tree") ==
            proof.get("source_tree") == tree, "Setup and accepted application tree differ.")
    require(build.get("bundle_manifest_sha256") == lifecycle.get("bundle_manifest_sha256") ==
            delivery.get("prior_full_platform_manifest_sha256") == manifest_hash,
            "Setup is not bound to the original accepted complete bundle.")
    require(lifecycle.get("status") == "PASS"
            and all(lifecycle.get(name) is True for name in LIFECYCLE),
            "Every original actual Setup lifecycle check must have passed.")
    require(lifecycle.get("setup_sha256") == build.get("setup_sha256"),
            "Lifecycle ran a different compiled Setup.")
    for record in (build, lifecycle):
        require(record.get("release_status") == "unsigned-private-candidate"
                and record.get("authenticode_verified") is False
                and record.get("nvda_verified") is False,
                "Do not relabel the unsigned private installer qualification.")
    require(lifecycle.get("unprivileged_account_qualification") == "NOT_RUN"
            and lifecycle.get("native_network_trace") == "NOT_RUN",
            "Do not relabel separate account or installer network qualifications.")
    require(delivery.get("status") == "PASS"
            and delivery.get("third_party_dependencies") == 55
            and all(delivery.get(name) == "PASS" for name in DELIVERY),
            "The original full55 transfer and native gates must pass before retention.")
    require(delivery.get("installed_semantic_cases") == 10
            and delivery.get("actual_ukrainian_desktop_checks") == 8
            and delivery.get("every_transferred_file_identical_in_accepted_full_platform") is True
            and delivery.get("every_transferred_file_identical_in_tested_installation") is True,
            "The current complete application qualification is missing.")
    require(delivery.get("signed_release") == "NOT_RUN"
            and delivery.get("nvda_audio_listening") == "NOT_RUN"
            and delivery.get("human_nvda_acceptance") == "NOT_RUN",
            "Preserve signing and human listening boundaries.")
    for group in ("native_academic_publication_editions", "nvda_research_generated_text"):
        values = delivery.get(group)
        require(type(values) is dict and set(values) == {"en", "uk"}
                and all(values[locale].get("status") == "PASS" for locale in ("en", "uk")),
                "Both original installed native research locales must pass.")
    require(all(manifest.get(name) is True for name in
                ("bundled_python", "bundled_ocr", "bundled_model", "bundled_launcher",
                 "bundled_native_runtime", "bundled_audio_runtime")),
            "The original complete private installer payload is required.")
    require(delivery.get("first_party_wheel_sha256") == proof.get("wheel_sha256"),
            "The standard installer application differs from the accepted transferred wheel.")


def native_receipt_relative(value):
    """Accept only an ordinary relative spelling from a Windows native receipt."""
    require(type(value) is str and value and "\0" not in value, "Invalid native evidence path.")
    windows = PureWindowsPath(value)
    parts = value.replace("\\", "/").split("/")
    require(not windows.drive and not windows.root and not windows.is_absolute()
            and ":" not in value and all(part not in ("", ".", "..") for part in parts),
            "Native evidence must remain a closed relative path.")
    return PurePosixPath(*parts).as_posix()


def collect(args):
    root = args.artifact_dir.absolute()
    require(root.is_dir() and not root.is_symlink(), "Use the existing runner temporary root.")
    publisher_path = HERE / "publish_owner_draft.py"
    require(blob(publisher_path.read_bytes()) == PUBLISHER_BLOB, "Private publisher source differs.")
    publisher = load("setup_owner_publisher", publisher_path)
    commit = subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(REPOSITORY), "rev-parse", "HEAD"],
        text=True, timeout=15).strip()
    require(commit == args.source_commit and re.fullmatch(r"[0-9a-f]{40}", commit),
            "Use the exact successful application checkout.")
    tree = subprocess.check_output(
        ["git", "--no-replace-objects", "-C", str(REPOSITORY), "rev-parse", commit + "^{tree}"],
        text=True, timeout=15).strip()
    source_wheel = load("setup_owner_source_wheel", PROJECT / "packaging/source_wheel.py")

    def ordinary(base, relative):
        return publisher.ordinary_path(base, relative)

    def read(base, relative):
        return metadata(ordinary(base, relative))

    build_root, complete, delivery_root = (value.absolute() for value in
                                           (args.build_root, args.complete_bundle, args.delivery))
    for value in (build_root, complete, delivery_root, args.output.absolute()):
        require(value.is_relative_to(root) and value != root, "Keep retained payloads in runner temporary storage.")
        for parent in (value, *value.parents):
            require(not os.path.lexists(parent / ".git"), "Keep installer payloads outside every Git worktree.")
    output = args.output.absolute()
    require(not os.path.lexists(output), "Use a new owner evidence directory.")
    original_manifest, manifest = read(complete, "bundle-manifest.json")
    manifest_hash = hashlib.sha256(original_manifest).hexdigest()
    build_raw, build = read(build_root, "setup-build.json")
    lifecycle_raw, lifecycle = read(PROJECT, "ci-results/standard-installer/result.json")
    accepted_raw, accepted = read(delivery_root, "application-installation-qualification.json")
    captured_raw, captured = read(build_root, "payload/bundle-manifest.json")
    require(captured_raw == original_manifest and captured == manifest,
            "The compiled payload manifest differs from the complete accepted bundle.")
    setup = ordinary(build_root, "compiled/ResonanceSetup.exe")
    setup_hash, setup_size, setup_identity = publisher.hash_file(setup)
    require(setup_hash == build.get("setup_sha256") and setup_size == build.get("setup_bytes")
            and 0 < setup_size <= publisher.MAX_ASSET, "The exact tested compiled Setup is unavailable.")
    wheels = [name for name in manifest["files"]
              if name.startswith("wheelhouse/universal_research_library-") and name.endswith(".whl")]
    require(len(wheels) == 1, "Expected one complete sealed application wheel.")
    wheel = ordinary(build_root / "payload", wheels[0])
    proof = source_wheel.verify_application_wheel(wheel, REPOSITORY, commit)
    require(proof["wheel_sha256"] == manifest["files"][wheels[0]],
            "Compiled payload wheel differs from its sealed manifest.")
    validate_bindings(build, lifecycle, accepted, manifest, proof, commit, tree, manifest_hash)

    tool_raw, tool = read(PROJECT, "ci-results/standard-installer/toolchain-receipt.json")
    _lock_raw, tool_lock = read(PROJECT, "packaging/windows_installer/toolchain.lock.json")
    require(tool == build.get("toolchain") and tool.get("schema") == 1
            and tool.get("version") == tool_lock["version"]
            and tool.get("archive_sha256") == tool_lock["sha256"]
            and tool.get("upstream_signature") == "Valid" and tool.get("publisher") == "Pyrsys B.V.",
            "Preserve the exact admitted Inno compiler receipt.")
    copied_build_raw, _copied_build = read(PROJECT, "ci-results/standard-installer/setup-build.json")
    require(copied_build_raw == build_raw, "Retained compiler evidence differs.")
    sources = accepted["archives"]["sources"]
    source_archive = ordinary(delivery_root, sources["path"])
    source_hash, source_size, source_identity = publisher.hash_file(source_archive)
    require((source_hash, source_size) == (sources["sha256"], sources["bytes"]),
            "The already verified corresponding source archive changed.")
    for kind in ("application", "sources"):
        row = accepted["archives"][kind]
        digest, size, _identity = publisher.hash_file(ordinary(delivery_root, row["path"]))
        require((digest, size) == (row["sha256"], row["bytes"]),
                "The original final archive gate no longer matches its output.")

    evidence = {}
    total = 0

    def add(name, path, expected=None, expected_bytes=None):
        nonlocal total
        require(name not in evidence and "\\" not in name
                and not PurePosixPath(name).is_absolute() and ".." not in PurePosixPath(name).parts,
                "Duplicate or unsafe evidence path.")
        digest, size, identity = publisher.hash_file(path)
        require(0 <= size <= MAX_SINGLE_EVIDENCE
                and (expected is None or digest == expected)
                and (expected_bytes is None or size == expected_bytes),
                "A retained gate's original evidence changed.")
        total += size
        require(total <= MAX_EVIDENCE, "The evidence archive exceeds its bound.")
        evidence[name] = dict(path=path, bytes=size, sha256=digest, identity=identity)

    add("bundle-manifest.json", ordinary(complete, "bundle-manifest.json"), manifest_hash)
    add("setup-build.json", ordinary(build_root, "setup-build.json"), hashlib.sha256(build_raw).hexdigest())
    add("toolchain-receipt.json", ordinary(PROJECT, "ci-results/standard-installer/toolchain-receipt.json"),
        hashlib.sha256(tool_raw).hexdigest())
    add("ResonanceSetup.iss", ordinary(build_root, "ResonanceSetup.iss"), build["template_sha256"])
    for name, digest in build["maintenance_sha256"].items():
        require(re.fullmatch(r"[A-Za-z0-9_.-]+", name), "Unsafe captured maintenance name.")
        add("maintenance/" + name, ordinary(build_root, "helpers/" + name), digest)
    for current, directories, names in os.walk(PROJECT / "ci-results/standard-installer", followlinks=False):
        require(not any((Path(current) / name).is_symlink() for name in directories),
                "Linked native lifecycle evidence.")
        for name in names:
            path = Path(current) / name
            relative = path.relative_to(PROJECT).as_posix()
            add("gates/" + relative, ordinary(PROJECT, relative))
    for relative in (
        "ci-results/source-wheel-proof.json", "ci-results/tested-application-wheel.json",
        "ci-results/full-transfer-installation.json", "ci-results/full-transfer-desktop.json",
        "ci-results/full-transfer-nvda.json", "ci-results/full-transfer-semantic.json",
        "ci-results/full-transfer-launcher.json",
    ):
        add("gates/" + relative, ordinary(PROJECT, relative))
    add("delivery/application-installation-qualification.json",
        ordinary(delivery_root, "application-installation-qualification.json"), hashlib.sha256(accepted_raw).hexdigest())
    add("delivery/delivery-verification.json", ordinary(delivery_root, "delivery-verification.json"))
    for group in ("native_academic_publication_editions", "nvda_research_generated_text"):
        for locale in ("en", "uk"):
            for row in accepted[group][locale]["evidence"]:
                name = "gates/" + row["path"]
                path = ordinary(PROJECT, row["path"])
                if name in evidence:
                    require(evidence[name]["sha256"] == row["sha256"]
                            and evidence[name]["bytes"] == row["bytes"], "Conflicting gate evidence.")
                else:
                    add(name, path, row["sha256"], row["bytes"])
    _nvda_raw, nvda = read(PROJECT, "ci-results/full-transfer-nvda.json")
    for row in nvda["logs"].values():
        if type(row) is dict and {"path", "bytes", "sha256"} <= row.keys():
            relative = native_receipt_relative(row["path"])
            name = "gates/" + relative
            if name not in evidence:
                add(name, ordinary(PROJECT, relative), row["sha256"], row["bytes"])

    output.mkdir()
    setup_name = "ResonanceSetup-" + commit[:12] + ".exe"
    receipt = dict(
        schema=1, status="PASS", scope="Retention of the exact already tested private standard Setup",
        source_commit=commit, source_tree=tree, release_status="unsigned-private-candidate",
        authenticode_verified=False, installer_nvda_verified=False,
        unprivileged_account_qualification="NOT_RUN", installer_native_network_trace="NOT_RUN",
        human_nvda_acceptance="NOT_RUN", audio_listening="NOT_RUN",
        full_application_native_generated_speech="PASS", full_application_semantic_inference="PASS",
        complete_bundle_manifest_sha256=manifest_hash, source_wheel=proof,
        setup=dict(name=setup_name, bytes=setup_size, sha256=setup_hash),
        corresponding_sources=dict(name=sources["path"], bytes=source_size, sha256=source_hash),
        original_lifecycle=lifecycle,
        evidence={name: {key: row[key] for key in ("bytes", "sha256")}
                  for name, row in sorted(evidence.items())})
    receipt_raw = (json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    archive = output / ("ResonanceSetup-Qualification-" + commit[:12] + ".zip")
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED) as packed:
        packed.writestr("setup-owner-qualification.json", receipt_raw)
        for name, row in sorted(evidence.items()):
            require(publisher.local_identity(row["path"].stat()) == row["identity"], "Gate evidence changed before capture.")
            packed.write(row["path"], name)
            digest, size, _identity = publisher.hash_file(row["path"])
            require((digest, size) == (row["sha256"], row["bytes"]), "Gate evidence changed during capture.")
    with zipfile.ZipFile(archive) as packed:
        expected = {**receipt["evidence"], "setup-owner-qualification.json":
                    dict(bytes=len(receipt_raw), sha256=hashlib.sha256(receipt_raw).hexdigest())}
        require(len(packed.infolist()) == len(expected)
                and set(packed.namelist()) == set(expected), "Evidence ZIP inventory differs.")
        for name, row in expected.items():
            raw = packed.read(name)
            require(len(raw) == row["bytes"] and hashlib.sha256(raw).hexdigest() == row["sha256"],
                    "Evidence ZIP bytes differ.")
    guides = {
        "START_SETUP_UK.txt": (
            "Resonance: приватний стандартний інсталятор\n\n"
            "Запустіть " + setup_name + ". Типовий каталог програми:\n"
            "%LOCALAPPDATA%\\Programs\\Resonance. Після завершення відкрийте Resonance\n"
            "з меню Пуск. Встановлення використовує вбудовані перевірені компоненти.\n\n"
            "Ваші бібліотеки зберігаються окремо від каталогу програми. Для ремонту\n"
            "використовуйте саме цей інсталятор; для видалення — запис Resonance\n"
            "у встановлених програмах Windows. Перевірено реальне встановлення,\n"
            "ремонт і видалення зі збереженням заповненої бібліотеки.\n\n"
            "Це непідписаний приватний кандидат: Authenticode не перевірено.\n"
            "Результати автоматичної перевірки NVDA стосуються програми;\n"
            "ручне прослуховування й окрему перевірку інсталятора NVDA не заявлено.\n\n"
            "SHA256 інсталятора: " + setup_hash + "\n"
            "Точний код: " + commit + "\n"
            "Архів Sources містить відповідні вихідні тексти. Архів Qualification\n"
            "зберігає початкові докази та контрольні суми; він не запускається.\n"),
        "START_SETUP_EN.txt": (
            "Resonance: private standard installer\n\n"
            "Run " + setup_name + ". The default program directory is\n"
            "%LOCALAPPDATA%\\Programs\\Resonance. Open Resonance from the Start menu\n"
            "after installation. Setup uses the included verified components.\n\n"
            "Research libraries remain separate from the program directory. Use this\n"
            "exact installer for repair; use the Resonance Windows installed-program\n"
            "entry to uninstall. Actual installation, repair and uninstall have passed\n"
            "while preserving a populated external library.\n\n"
            "This is an unsigned private candidate; Authenticode is not verified.\n"
            "Automated NVDA evidence concerns the application. Manual listening and\n"
            "a separate NVDA qualification of the installer are not claimed.\n\n"
            "Installer SHA256: " + setup_hash + "\n"
            "Exact source: " + commit + "\n"
            "The Sources archive contains corresponding source. The Qualification\n"
            "archive retains original evidence and hashes; it is not executable.\n"),
    }
    assets = [(setup_name, setup), (sources["path"], source_archive), (archive.name, archive)]
    for name, value in guides.items():
        path = output / name
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(value)
        assets.append((name, path))
    require(publisher.local_identity(setup.stat()) == setup_identity
            and publisher.local_identity(source_archive.stat()) == source_identity,
            "Original payload changed during retention.")
    rows = []
    for name, path in assets:
        digest, size, _identity = publisher.hash_file(path)
        rows.append(dict(name=name, file=path.relative_to(root).as_posix(), bytes=size, sha256=digest))
    manifest_path = output / "owner-files.json"
    with manifest_path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(dict(schema=1, application_commit=commit, files=rows), stream, indent=2, sort_keys=True)
        stream.write("\n")
    admitted = publisher.read_manifest(root, manifest_path, commit)
    require(len(admitted) == 5, "Retain only Setup, sources, bound evidence and two guides.")
    return dict(status="PASS", application_commit=commit, release_status="unsigned-private-candidate",
                setup_sha256=setup_hash, source_archive_sha256=source_hash,
                qualification_archive_sha256=next(row["sha256"] for row in rows if row["name"] == archive.name),
                owner_asset_count=len(admitted), manifest=str(manifest_path))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact-dir", type=Path, required=True)
    parser.add_argument("--build-root", type=Path, required=True)
    parser.add_argument("--complete-bundle", type=Path, required=True)
    parser.add_argument("--delivery", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    args = parser.parse_args()
    require(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true",
            "Retain this candidate only in its actual Windows qualification job.")
    print(json.dumps(collect(args), sort_keys=True))


if __name__ == "__main__":
    main()
