"""Build a distinct application successor from the accepted complete payload.

Recover runs in the unchanged sealed 6556 CORE driver. Reseal runs in the
build-host interpreter with the unchanged source-wheel verifier. Build returns
to that sealed driver, compiles a new Setup and executes the complete unchanged
native lifecycle. Historical full application acceptance stays historical.
No stage downloads, publishes, signs, rewrites model output or claims NVDA.
"""
from __future__ import annotations
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ORIGINAL_APP = "6556e370c7b179161148c03ee74c375ccdf99be5"
ORIGINAL_TREE = "9e9e9ff2c419461e5584fe6059311dcd2d69f464"
APP = "48f08eea2b57d42e83d45493fda24c9df9db3898"
APP_TREE = "9cc9e4fdd5bf4fc45bc0c988042891531b76edeb"
MANIFEST_SHA256 = "c1a697090db3ec0171033c8f80de9cbeb71591ae44d2d093d3ff185826c15c69"
REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
LEGACY = "carr-library/scripts/rebuild_standard_setup_progress.py"
DRIVER = "carr-library/scripts/qualify_setup_nvda_installed_identity.py"
RESEAL = "carr-library/scripts/qualification/reseal_application_payload.py"
TEMPLATE = "carr-library/packaging/windows_installer/setup.iss.in"
APP_CHANGED = {
    "carr-library/src/carr_library/assistant/translation.py": "732563c8c34108cd33702894375cf8c27c5001a5",
    "carr-library/src/carr_library/assistant/translation_state.py": "29c1fdbca9fde300d9b2f850a4dc3a4cd0e63cef",
    TEMPLATE: "ec76a937afaf5b8288e93e556de9bcdf6bf22da3",
}
PINS = {
    LEGACY: "e837a7dca757d700f2fdc89c2efb57c40b230805",
    DRIVER: "09f5183b17831999103db472617bca8ebb149a7d",
    RESEAL: "7458e54e101a45017adcc6d3a57291e5bf4c3e56",
    "carr-library/scripts/windows_setup_nvda_smoke.py": "af2cb391272f626422368370e0eda2c6f6e27c03",
    "carr-library/packaging/windows_installer/build_setup.py": "7546c3c8b2601a5099143ab1d2231a3c02fd704b",
    "carr-library/packaging/windows_installer/maintenance.py": "3bd7ea6138102ef68d6bfb03779b1c7b2ed9cd90",
    "carr-library/packaging/install_windows.py": "d1d9314fd78cec4ece69398949018e8b79977ca9",
    "carr-library/packaging/source_wheel.py": "8e74ae23a7f299824dcee67c326580738be98651",
    "carr-library/src/carr_library/file_publication.py": "9bdc1b301d6c1d71126a9db1db6730e97e7a4dc8",
    "carr-library/packaging/windows_installer/prepare_inno.ps1": "8222437089386c87599299d45bf4ea2ce84f2db9",
    "carr-library/packaging/windows_installer/toolchain.lock.json": "5092ad9c032b5b497f00b841295263a997534f9c",
    "carr-library/scripts/windows_standard_installer_smoke.py": "f7ad5d260eb4c30809cbcb536094c13cc7b4c023",
    "carr-library/scripts/retain_standard_setup.py": "6b47aa300106252ddb693b04cd9560151d440c9e",
    "carr-library/scripts/publish_owner_draft.py": "7abbd74f15771e593894add35c5b6873ea5d23b0",
}
SOURCE_SCHEMA = "resonance-qualified-windows-application-wheel/1"
SETUP_SCHEMA = "resonance-application-successor-setup-qualification/1"
SETUP_STATUS = "PASS_NATIVE_LIFECYCLE_NVDA_PENDING"


def require(value, message):
    if not value:
        raise ValueError(message)


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def module(name, path, expected=None):
    raw = path.read_bytes()
    if expected is not None:
        require(git_blob(raw) == expected, "A required helper differs from its exact reviewed bytes.")
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    spec.loader.exec_module(value)
    return value


def source_identity(args, legacy):
    original = legacy.ordinary(args.source_root.parent, directory=True)
    successor = legacy.ordinary(args.successor_root, directory=True)
    qualification = legacy.ordinary(args.qualification_root, directory=True)
    old = legacy.source_tree(original, ORIGINAL_APP)
    new = legacy.source_tree(successor, APP)
    tools = legacy.source_tree(qualification, args.qualification_commit)
    require(legacy.git(original, "rev-parse", "HEAD^{tree}").decode().strip() == ORIGINAL_TREE
            and legacy.git(successor, "rev-parse", "HEAD^{tree}").decode().strip() == APP_TREE,
            "The original or successor application tree differs.")
    require(len(old) == 3258 and len(new) == 3259
            and set(old).issubset(new), "The exact successor source inventory differs.")
    package_changes = {path for path in old if path.startswith("carr-library/src/")
                       and old[path] != new[path]}
    require(package_changes == set(APP_CHANGED) - {TEMPLATE},
            "The successor changes an additional runtime package source.")
    require(all(tools.get(path) == row for path, row in new.items()),
            "The qualification changes a frozen successor application file.")
    for path, expected in APP_CHANGED.items():
        require(new[path] == ("100644", "blob", expected), "A reviewed application change differs.")
        legacy.checked_source(successor, path, expected)
        legacy.checked_source(qualification, path, expected)
    for path, expected in PINS.items():
        require(tools.get(path) == ("100644", "blob", expected),
                "A required qualification helper identity differs.")
        legacy.checked_source(qualification, path, expected)
        if path in old:
            require(old[path] == new[path] == ("100644", "blob", expected),
                    "A reused payload API changed.")
            legacy.checked_source(original, path, expected)
            legacy.checked_source(successor, path, expected)
    own = Path(__file__).resolve(strict=True)
    relative = own.relative_to(qualification).as_posix()
    require(git_blob(own.read_bytes()) == tools[relative][2],
            "The successor builder is not the exact committed caller.")
    return {"original": original, "successor": successor, "qualification": qualification,
            "application_files": new, "qualification_files": tools,
            "qualification_tree": legacy.git(qualification, "rev-parse", "HEAD^{tree}").decode().strip()}


def copied_sources(source, root, legacy, *, create):
    prefixes = ("carr-library/src/carr_library/", "carr-library/packaging/")
    if create:
        root.mkdir()
    else:
        legacy.ordinary(root, directory=True)
    records = {}
    for relative, row in source["application_files"].items():
        if not relative.startswith(prefixes):
            continue
        raw = legacy.checked_source(source["successor"], relative, row[2])
        path = root / relative
        if create:
            path.parent.mkdir(parents=True, exist_ok=True)
            legacy.write_new(path, raw)
        else:
            require(legacy.ordinary(path).read_bytes() == raw,
                    "A copied successor build source changed.")
        records[relative] = {"git_blob": row[2], "bytes": len(raw),
                            "sha256": hashlib.sha256(raw).hexdigest()}
    require(len(records) >= 530 and TEMPLATE in records,
            "The complete actual build source copy is missing.")
    return records


def original_authority(args, source, legacy):
    inputs = legacy.exact_inputs(args)
    retention = module("successor_original_retention",
        source["original"] / "carr-library/scripts/retain_standard_setup.py",
        PINS["carr-library/scripts/retain_standard_setup.py"])
    record, raw, manifest, delivery_raw, delivery = legacy.original_bindings(args, inputs, retention)
    require(record["bundle_manifest_sha256"] == MANIFEST_SHA256
            and len(manifest["files"]) == 4418,
            "The original complete accepted payload identity differs.")
    return inputs, record, raw, manifest, delivery_raw, retention


def wheel_authority(args, legacy):
    require(re.fullmatch("[0-9a-f]{64}", args.qualified_wheel_sha256 or "") is not None
            and re.fullmatch("[0-9a-f]{64}", args.wheel_receipt_sha256 or "") is not None,
            "Pin the actual consumed wheel and its separate qualification receipt.")
    raw = legacy.ordinary(args.wheel_receipt).read_bytes()
    require(0 < len(raw) <= 8 * 1024**2
            and hashlib.sha256(raw).hexdigest() == args.wheel_receipt_sha256,
            "The exact actual wheel qualification receipt changed.")
    receipt = json.loads(raw, object_pairs_hook=legacy.unique)
    require(receipt.get("schema") == SOURCE_SCHEMA and receipt.get("status") == "PASS"
            and receipt.get("stage") == "INSTALLED_CORE_SOURCE_IDENTITY_PASS"
            and receipt.get("application_commit") == APP
            and receipt.get("application_tree") == APP_TREE,
            "The wheel must have actual Windows installed CORE source admission.")
    wheel = legacy.ordinary(args.wheel)
    expected = receipt.get("wheel")
    require(type(expected) is dict and set(expected) == {"name", "bytes", "sha256"}
            and expected["name"] == wheel.name
            and expected["sha256"] == args.qualified_wheel_sha256
            and legacy.hashed(wheel, 64 * 1024**2) ==
                {key: expected[key] for key in ("bytes", "sha256")},
            "The supplied file is not the exact wheel consumed by Windows CORE.")
    proof = receipt.get("source_proof")
    require(type(proof) is dict and proof.get("source_commit") == APP
            and proof.get("source_tree") == APP_TREE
            and proof.get("wheel_sha256") == expected["sha256"]
            and proof.get("payload_files") == 547
            and proof.get("required_runtime_files") == 475,
            "The complete qualified first-party source proof differs.")
    return receipt, raw


def driver(args, legacy):
    require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode,
            "Use the unchanged sealed Windows CORE driver with -I -B.")
    require(not os.environ.get("GH_TOKEN") and not os.environ.get("GITHUB_TOKEN"),
            "Native children must not inherit API credentials.")
    admission = module("successor_original_driver",
        args.qualification_root / DRIVER, PINS[DRIVER])
    admission.source_identity(args)
    return admission, admission.installed_identity(args)


def recover(args, source, legacy):
    admission, before = driver(args, legacy)
    inputs, original, manifest_raw, manifest, _, _ = original_authority(args, source, legacy)
    work = legacy.ordinary(args.work, exists=False)
    require(work.is_relative_to(legacy.ordinary(args.artifact_dir, directory=True))
            and all(not work.is_relative_to(source[key]) for key in ("original", "successor", "qualification"))
            and shutil.disk_usage(work.parent).free >= 20 * 1024**3,
            "Use a separate fresh temporary build root with twenty GiB free.")
    work.mkdir()
    copied = copied_sources(source, work / "source", legacy, create=True)
    builder = module("successor_recovery_builder",
        work / "source/carr-library/packaging/windows_installer/build_setup.py",
        PINS["carr-library/packaging/windows_installer/build_setup.py"])
    standard = module("successor_recovery_native",
        source["original"] / "carr-library/scripts/windows_standard_installer_smoke.py",
        PINS["carr-library/scripts/windows_standard_installer_smoke.py"])
    target, capture = work / "original-recovery", work / "original-capture"
    require(standard.registry() is None and not target.exists(),
            "The isolated account must have no Resonance installation.")
    recovered = False
    try:
        standard.owned_process([inputs["setup"], "/VERYSILENT", "/SUPPRESSMSGBOXES",
            "/NORESTART", "/SP-", "/DIR=" + str(target),
            "/LOG=" + str(work / "recovery-install.log")], cwd=work,
            log=work / "recovery-install-process.log", timeout=1200)
        registered = standard.registry()
        require(registered and Path(registered["InstallLocation"]).resolve() == target.resolve(),
                "Original payload recovery registered another location.")
        installed = target / "app"
        require((installed / "bundle-manifest.json").read_bytes() == manifest_raw,
                "Installed original manifest differs from its retained source.")
        prepared = builder.prepare(installed, capture, manifest_sha256=MANIFEST_SHA256,
                                   installed_bundle=True)
        require(builder.maintenance.bundle(capture / "payload", MANIFEST_SHA256) == manifest
                and prepared["source_commit"] == ORIGINAL_APP
                and (capture / "payload/bundle-manifest.json").read_bytes() == manifest_raw,
                "The recovered complete original payload differs.")
        recovered = True
    finally:
        legacy.remove_recovery_install(standard, target, work)
    require(recovered, "The original sealed payload was not recovered.")
    after = admission.installed_identity(args)
    require(before == after, "The separate original CORE driver changed during recovery.")
    source_identity(args, legacy)
    value = {"schema": "resonance-successor-original-payload-recovery/1", "status": "PASS",
        "original_source_commit": ORIGINAL_APP, "original_source_tree": ORIGINAL_TREE,
        "manifest_sha256": MANIFEST_SHA256, "sealed_files": len(manifest["files"]),
        "original_assets": legacy.INPUTS, "original_owned_uninstall": "PASS",
        "every_sealed_payload_file_reverified": True,
        "installed_venv_and_mutable_data_copied": False,
        "driver_before": before, "driver_after": after, "copied_sources": copied}
    legacy.write_new(work / "recovery.json", legacy.encoded(value))
    return {"status": "RECOVERED_NOT_RESEALED", "original_manifest_sha256": MANIFEST_SHA256}


def reseal(args, source, legacy):
    require(sys.flags.isolated and sys.dont_write_bytecode
            and not os.environ.get("GH_TOKEN") and not os.environ.get("GITHUB_TOKEN"),
            "Use an isolated credential-free build host without bytecode writes.")
    work = legacy.ordinary(args.work, directory=True)
    recovery = legacy.read_json(work / "recovery.json")
    require(recovery.get("status") == "PASS" and recovery.get("manifest_sha256") == MANIFEST_SHA256,
            "The prior owned original payload recovery is required.")
    require(copied_sources(source, work / "source", legacy, create=False) == recovery["copied_sources"],
            "The exact build source copy changed after recovery.")
    receipt, _ = wheel_authority(args, legacy)
    maintenance = module("successor_reseal_maintenance",
        work / "source/carr-library/packaging/windows_installer/maintenance.py",
        PINS["carr-library/packaging/windows_installer/maintenance.py"])
    verifier = module("successor_reseal_source_wheel",
        source["successor"] / "carr-library/packaging/source_wheel.py",
        PINS["carr-library/packaging/source_wheel.py"])
    publication = module("successor_reseal_publication",
        work / "source/carr-library/src/carr_library/file_publication.py",
        PINS["carr-library/src/carr_library/file_publication.py"])
    helper = module("successor_exact_reseal", args.qualification_root / RESEAL, PINS[RESEAL])
    result = helper.reseal(work / "original-capture/payload", args.wheel,
        source["successor"], APP, APP_TREE, args.qualified_wheel_sha256,
        work / "successor-payload", maintenance=maintenance, source_wheel=verifier,
        publish=publication.publish_directory_no_replace)
    require(result["source_wheel"] == receipt["source_proof"]
            and result["unchanged_payload_files"] == 4415
            and result["original_payload_unchanged"] is True,
            "Resealing did not preserve the complete actual qualified wheel proof.")
    source_identity(args, legacy)
    wheel_authority(args, legacy)
    legacy.write_new(work / "reseal.json", legacy.encoded(result))
    return result


def validate_successor(build, lifecycle, manifest, proof, resealed, retention):
    require(build.get("schema") == 1 and build.get("status") == "BUILT_NOT_INSTALLED"
            and build.get("source_commit") == lifecycle.get("source_commit")
                == manifest.get("source_commit") == proof.get("source_commit") == APP,
            "The newly compiled and installed application identities differ.")
    require(manifest.get("source_tree") == proof.get("source_tree") == APP_TREE
            and resealed.get("source_commit") == APP and resealed.get("source_tree") == APP_TREE,
            "The successor source tree differs.")
    require(build.get("bundle_manifest_sha256") == lifecycle.get("bundle_manifest_sha256")
                == resealed.get("manifest_sha256")
            and lifecycle.get("setup_sha256") == build.get("setup_sha256"),
            "The native lifecycle ran another executable or payload.")
    require(lifecycle.get("status") == "PASS"
            and all(lifecycle.get(name) is True for name in retention.LIFECYCLE),
            "Every unchanged actual native lifecycle check must pass.")
    for record in (build, lifecycle):
        require(record.get("release_status") == "unsigned-private-candidate"
                and record.get("authenticode_verified") is False
                and record.get("nvda_verified") is False,
                "Do not relabel signing or screen-reader acceptance.")
    require(lifecycle.get("unprivileged_account_qualification") == "NOT_RUN"
            and lifecycle.get("native_network_trace") == "NOT_RUN",
            "Keep the native lifecycle's original qualification boundaries.")
    require(resealed.get("status") == "RESEALED_NOT_INSTALLED"
            and resealed.get("source_wheel") == proof
            and resealed.get("original_source_commit") == ORIGINAL_APP
            and resealed.get("original_source_tree") == ORIGINAL_TREE
            and resealed.get("original_manifest_sha256") == MANIFEST_SHA256
            and resealed.get("all_other_payload_files_byte_identical") is True
            and resealed.get("original_payload_unchanged") is True
            and resealed.get("installed_venv_or_mutable_data_copied") is False
            and resealed.get("inherited_acceptance_relabelled") is False
            and resealed.get("unchanged_payload_files") == 4415,
            "The strict three-file application payload delta is missing.")
    expected_wheel = [name for name in manifest["files"]
        if name.startswith("wheelhouse/universal_research_library-") and name.endswith(".whl")]
    require(len(expected_wheel) == 1 and len(manifest["files"]) == 4418
            and set(resealed.get("changed_payload_files", ())) ==
                {expected_wheel[0], "application-source.json", "install.lock"}
            and manifest["files"][expected_wheel[0]] == proof["wheel_sha256"]
            and proof["wheel_sha256"] == resealed["qualified_wheel_sha256"],
            "The final source wheel or exact changed payload inventory differs.")


def collect(args, source, legacy, original, inputs, original_delivery_raw,
            retention, build_root, lifecycle_root, recovery, resealed, wheel_receipt, wheel_raw):
    build = legacy.read_json(build_root / "setup-build.json")
    lifecycle = legacy.read_json(lifecycle_root / "result.json")
    manifest_raw = (build_root / "payload/bundle-manifest.json").read_bytes()
    manifest = json.loads(manifest_raw, object_pairs_hook=legacy.unique)
    proof = wheel_receipt["source_proof"]
    require(hashlib.sha256(manifest_raw).hexdigest() == resealed["manifest_sha256"],
            "The compiled successor manifest changed.")
    validate_successor(build, lifecycle, manifest, proof, resealed, retention)
    setup = legacy.ordinary(build_root / "compiled/ResonanceSetup.exe")
    require(legacy.hashed(setup) == {"bytes": build["setup_bytes"], "sha256": build["setup_sha256"]}
            and build["setup_sha256"] != legacy.INPUTS["setup"]["sha256"],
            "Use the actual newly compiled executable.")
    tool = legacy.read_json(args.toolchain_receipt)
    require(tool == build["toolchain"] and tool.get("version") == "6.7.4"
            and tool.get("upstream_signature") == "Valid" and tool.get("publisher") == "Pyrsys B.V.",
            "The pinned upstream compiler authority changed.")
    output = args.work / "owner"
    output.mkdir()
    setup_name = "ResonanceSetup-" + APP[:12] + ".exe"
    qualification_name = "ResonanceSetup-Qualification-" + APP[:12] + ".zip"
    authority = {
        "schema": "resonance-reviewed-application-successor-build-source/1",
        "repository": REPOSITORY, "source_commit": APP, "source_tree": APP_TREE,
        "qualification_commit": args.qualification_commit,
        "qualification_tree": source["qualification_tree"],
        "original_source_commit": ORIGINAL_APP, "original_source_tree": ORIGINAL_TREE,
        "original_manifest_sha256": MANIFEST_SHA256,
        "manifest_sha256": resealed["manifest_sha256"],
        "original_full_application_run": 47258194135,
        "original_full_application_qualification": "PRESERVED_ORIGINAL_ONLY",
        "current_native_lifecycle": "PASS",
        "current_translation_quality": "SEPARATE_ACCEPTANCE_REQUIRED",
        "current_visible_nvda": "PENDING_SEPARATE_FULL16",
        "reviewed_runtime_source_changes": APP_CHANGED,
        "consumed_sources": recovery["copied_sources"],
        "reseal_helper": {"path": RESEAL, "blob": PINS[RESEAL]},
        "qualified_windows_wheel_receipt_sha256": args.wheel_receipt_sha256,
        "inherited_acceptance_relabelled": False,
    }
    authority_path = output / "successor-source-authority.json"
    legacy.write_new(authority_path, legacy.encoded(authority))
    source_readme = output / "SOURCE_IDENTITIES.txt"
    legacy.write_new(source_readme, (
        "Current application: " + APP + "\nCurrent tree: " + APP_TREE +
        "\nCurrent Setup build source: " + args.qualification_commit +
        "\nOriginal complete payload source: " + ORIGINAL_APP +
        "\nThe original Sources ZIP is unchanged and supplies corresponding third-party sources.\n"
        "successor-application.zip contains the complete current carr-library source.\n"
        "successor-qualification.zip contains the exact current build tooling and its contracts.\n"
        "Only the two reviewed translation package modules and wheel RECORD change inside the application wheel.\n"
        "All other sealed payload components retain their original bytes. The new manifest, application\n"
        "source proof and exact application lock hash describe the actual successor; no old full gate is relabelled.\n"
        ).encode("utf-8"))
    app_zip, qual_zip = output / "successor-application.zip", output / "successor-qualification.zip"
    git_executable = str(Path(shutil.which("git")).resolve(strict=True))
    for root, commit, path, selected in (
        (source["successor"], APP, app_zip, ["carr-library"]),
        (source["qualification"], args.qualification_commit, qual_zip,
         ["carr-library/scripts", "carr-library/tests/packaging",
          ".github/workflows/resonance-application-successor-setup.yml"]),
    ):
        subprocess.run([git_executable, "--no-replace-objects", "-C", str(root),
            "archive", "--format=zip", "--output=" + str(path), commit, *selected],
            check=True, timeout=90)
        legacy.ordinary(path)
    sources = output / ("Resonance-Sources-" + APP[:12] + "-setup-" +
                        args.qualification_commit[:12] + ".zip")
    sources_inventory = legacy.pack_checked(sources, {
        "original/" + legacy.INPUTS["sources"]["name"]: inputs["sources"],
        "successor-application.zip": app_zip, "successor-qualification.zip": qual_zip,
        "successor-source-authority.json": authority_path, "SOURCE_IDENTITIES.txt": source_readme,
    }, 512 * 1024**2)
    original_delivery = output / "original-application-installation-qualification.json"
    legacy.write_new(original_delivery, original_delivery_raw)
    qualified_wheel = output / "qualified-windows-wheel.json"
    legacy.write_new(qualified_wheel, wheel_raw)
    evidence = {
        "bundle-manifest.json": build_root / "payload/bundle-manifest.json",
        "application-source.json": build_root / "payload/application-source.json",
        "setup-build.json": build_root / "setup-build.json",
        "toolchain-receipt.json": args.toolchain_receipt,
        "ResonanceSetup.iss": build_root / "ResonanceSetup.iss",
        "successor/source-authority.json": authority_path,
        "successor/recovery.json": args.work / "recovery.json",
        "successor/reseal.json": args.work / "reseal.json",
        "successor/qualified-windows-wheel.json": qualified_wheel,
        "original/application-installation-qualification.json": original_delivery,
        "original/" + legacy.INPUTS["qualification"]["name"]: inputs["qualification"],
    }
    for name, checksum in build["maintenance_sha256"].items():
        path = legacy.ordinary(build_root / "helpers" / name)
        require(re.fullmatch("[A-Za-z0-9_.-]+", name)
                and legacy.hashed(path)["sha256"] == checksum,
                "A captured maintenance helper changed.")
        evidence["maintenance/" + name] = path
    for path in sorted(lifecycle_root.rglob("*")):
        if path.is_dir():
            legacy.ordinary(path, directory=True)
        else:
            evidence["gates/ci-results/standard-installer/" +
                     path.relative_to(lifecycle_root).as_posix()] = legacy.ordinary(path)
    evidence_meta = {name: legacy.hashed(path, legacy.MAX_MEMBER) for name, path in evidence.items()}
    require(sum(row["bytes"] for row in evidence_meta.values()) <= legacy.MAX_EVIDENCE,
            "The complete retained evidence exceeds its allowance.")
    receipt = {
        "schema": SETUP_SCHEMA, "status": SETUP_STATUS,
        "source_commit": APP, "source_tree": APP_TREE,
        "qualification_commit": args.qualification_commit,
        "qualification_tree": source["qualification_tree"],
        "driver_source_commit": ORIGINAL_APP, "driver_source_tree": ORIGINAL_TREE,
        "release_status": "unsigned-private-candidate", "authenticode_verified": False,
        "installer_nvda_verified": False, "human_nvda_acceptance": "NOT_RUN",
        "audio_listening": "NOT_RUN", "unprivileged_account_qualification": "NOT_RUN",
        "installer_native_network_trace": "NOT_RUN",
        "complete_bundle_manifest_sha256": resealed["manifest_sha256"],
        "source_wheel": proof, "reseal": resealed, "source_authority": authority,
        "setup": {"name": setup_name, **legacy.hashed(setup)},
        "corresponding_sources": {"name": sources.name, **legacy.hashed(sources),
                                  "members": sources_inventory},
        "current_native_lifecycle": lifecycle,
        "original_full_application": {
            "source_commit": ORIGINAL_APP, "source_tree": ORIGINAL_TREE,
            "manifest_sha256": MANIFEST_SHA256, "run": 47258194135,
            "qualification_asset": legacy.INPUTS["qualification"],
            "evidence_scope": "PRESERVED_ORIGINAL_NOT_REEXECUTED_OR_RELABELLED"},
        "translation_acceptance": "REQUIRED_SEPARATELY_BEFORE_FINAL_DELIVERY",
        "inherited_acceptance_relabelled": False, "evidence": evidence_meta,
    }
    receipt_path = output / "setup-owner-qualification.json"
    legacy.write_new(receipt_path, legacy.encoded(receipt))
    qualification = output / qualification_name
    legacy.pack_checked(qualification, {"setup-owner-qualification.json": receipt_path, **evidence},
                        legacy.MAX_EVIDENCE)
    guides = {
        "START_SETUP_UK.txt": (
            "Resonance: оновлений інсталятор\n\nЗапустіть " + setup_name +
            ". Типовий каталог: %LOCALAPPDATA%\\Programs\\Resonance.\n"
            "Відкрийте Resonance з меню Пуск. Пакет містить локальні компоненти програми.\n"
            "Збірка містить нову обробку довгих текстів для локального перекладача.\n"
            "Цей інсталятор пройшов встановлення, ремонт і видалення зі збереженням бібліотеки.\n"
            "Фінальний допуск перекладача та перевірка цього інсталятора з NVDA ще виконуються.\n"
            "Це приватна непідписана збірка; фінальна видача ще не завершена.\n\n"
            "SHA256: " + build["setup_sha256"] + "\nКод програми: " + APP + "\n"),
        "START_SETUP_EN.txt": (
            "Resonance: successor installer\n\nRun " + setup_name +
            ". Default: %LOCALAPPDATA%\\Programs\\Resonance.\n"
            "Open Resonance from the Start menu. The application components are included locally.\n"
            "This build includes lossless long-text sizing for the local translator.\n"
            "Actual install, repair and uninstall retained the external synthetic library.\n"
            "Final translator acceptance and this exact Setup's separate NVDA qualification remain pending.\n"
            "This is an unsigned private candidate; final owner delivery is not yet complete.\n\n"
            "SHA256: " + build["setup_sha256"] + "\nApplication source: " + APP + "\n"),
    }
    assets = [(setup_name, setup), (qualification_name, qualification), (sources.name, sources)]
    for name, text in guides.items():
        path = output / name
        legacy.write_new(path, text.encode("utf-8"))
        assets.append((name, path))
    artifact_root = legacy.ordinary(args.artifact_dir, directory=True)
    rows = []
    for name, path in assets:
        require(path.is_relative_to(artifact_root), "A private owner asset escaped the artifact root.")
        rows.append({"name": name, "file": path.relative_to(artifact_root).as_posix(), **legacy.hashed(path)})
    owner_manifest = output / "owner-files.json"
    legacy.write_new(owner_manifest, legacy.encoded({"schema": 1, "application_commit": APP, "files": rows}))
    publisher = module("successor_private_manifest_reader",
        source["original"] / "carr-library/scripts/publish_owner_draft.py",
        PINS["carr-library/scripts/publish_owner_draft.py"])
    require(len(publisher.read_manifest(artifact_root, owner_manifest, APP)) == 5,
            "The private owner asset inventory is not exactly five.")
    return {
        "schema": SETUP_SCHEMA, "status": SETUP_STATUS,
        "application_commit": APP, "application_tree": APP_TREE,
        "qualification_commit": args.qualification_commit,
        "qualification_tree": source["qualification_tree"],
        "driver_source_commit": ORIGINAL_APP, "owner_manifest": str(owner_manifest),
        "owner_assets": rows, "source_wheel": proof,
        "bundle_manifest_sha256": resealed["manifest_sha256"],
        "actual_lifecycle": lifecycle, "payload_rebuilt": True,
        "inherited_acceptance_relabelled": False,
        "installer_nvda": "PENDING_SEPARATE_FULL16",
        "translation_acceptance": "REQUIRED_SEPARATELY_BEFORE_FINAL_DELIVERY"}


def build(args, source, legacy):
    admission, before = driver(args, legacy)
    inputs, original, _, _, delivery_raw, retention = original_authority(args, source, legacy)
    wheel_receipt, wheel_raw = wheel_authority(args, legacy)
    work = legacy.ordinary(args.work, directory=True)
    recovery = legacy.read_json(work / "recovery.json")
    require(copied_sources(source, work / "source", legacy, create=False) == recovery["copied_sources"],
            "The copied build sources changed.")
    resealed = legacy.read_json(work / "reseal.json")
    builder = module("successor_final_builder",
        work / "source/carr-library/packaging/windows_installer/build_setup.py",
        PINS["carr-library/packaging/windows_installer/build_setup.py"])
    require(resealed["source_wheel"] == wheel_receipt["source_proof"],
            "The actual consumed wheel proof differs after resealing.")
    builder.maintenance.bundle(work / "original-capture/payload", MANIFEST_SHA256)
    builder.maintenance.bundle(work / "successor-payload", resealed["manifest_sha256"])
    build_root = work / "build"
    builder.prepare(work / "successor-payload", build_root,
                    manifest_sha256=resealed["manifest_sha256"])
    builder.compile_setup(build_root, iscc=args.iscc, toolchain_receipt=args.toolchain_receipt)
    standard = module("successor_final_native",
        source["original"] / "carr-library/scripts/windows_standard_installer_smoke.py",
        PINS["carr-library/scripts/windows_standard_installer_smoke.py"])
    lifecycle_root = work / "lifecycle-evidence"
    standard.probe(build_root / "compiled/ResonanceSetup.exe", build_root / "setup-build.json",
                   work / "lifecycle-work", lifecycle_root)
    result = collect(args, source, legacy, original, inputs, delivery_raw, retention,
                     build_root, lifecycle_root, recovery, resealed, wheel_receipt, wheel_raw)
    require(admission.installed_identity(args) == before, "The separate original CORE driver changed.")
    source_identity(args, legacy)
    wheel_authority(args, legacy)
    original_authority(args, source, legacy)
    legacy.write_new(args.report, legacy.encoded(result))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--stage", choices=("Recover", "Reseal", "Build"), required=True)
    for name in ("source-root", "successor-root", "qualification-root", "bundle", "source-proof",
                 "inputs", "inputs-receipt", "artifact-dir", "work", "wheel", "wheel-receipt",
                 "iscc", "toolchain-receipt", "report"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("qualification-commit", "source-proof-sha256", "qualified-wheel-sha256",
                 "wheel-receipt-sha256"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args()
    for name, value in vars(args).items():
        if isinstance(value, Path):
            setattr(args, name, value.absolute())
    legacy = module("successor_preserved_original_build_tools",
                    args.qualification_root / LEGACY, PINS[LEGACY])
    source = source_identity(args, legacy)
    result = {"Recover": recover, "Reseal": reseal, "Build": build}[args.stage](args, source, legacy)
    print(json.dumps({"status": result["status"], "stage": args.stage,
        "application_commit": APP, "original_driver_commit": ORIGINAL_APP}, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
