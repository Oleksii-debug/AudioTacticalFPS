#!/usr/bin/env python3
"""Verify an already-downloaded ordinary-EXE artifact and saved GitHub API JSON.

No network, extraction, executable loading, subprocess, or secret input.
Exit 0 means the exact core artifact and its public execution gates verified.
Exit 3 means valid artifact bytes but incomplete/failed execution gates.
Exit 2 means invalid inputs or bytes. No exit code qualifies the entire product:
installed private ASR/OpenVoice, translation quality, signing, and physical or
manual acceptance remain distinct and are never inferred from core verification.

The caller supplies independently fetched, unmodified REST responses; offline
consistency checks cannot authenticate invented or altered API records.
Required source/tree arguments are the actual independently reviewed release.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import sys
import zipfile

REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
REVIEWED_RUNTIME_ANCESTOR = "529e61f332099ec4ac52152be857ac38752dcad0"
PRODUCER_WORKFLOW_BLOB = "8252c9e4eeb64913b698a36ed3c249cbefb98f9a"
STANDARD_PROBE_BLOB = "da251b082390564d3277e0d6a1be8442eb084642"
GUIDE_BLOB = "435e8858e9cee0b80de83df0142b85d24e40452e"
CHUNK = 1024 * 1024
MAX_EXE = 2 * 1024 ** 3
MAX_ARCHIVE = MAX_EXE + 8 * CHUNK
MAX_JSON = 256 * 1024
MAX_INPUT = 16 * CHUNK
MEMBERS = {
    "ResonanceSetup.exe": MAX_EXE,
    "START_HERE_UK.txt": 64 * 1024,
    "setup-build.json": 128 * 1024,
    "standard-installer-qualification.json": 128 * 1024,
    "standard-ukrainian-voice-qualification.json": MAX_JSON,
    "standard-nvda-qualification.json": MAX_JSON,
    "core-installation-qualification.json": MAX_JSON,
    "standard-delivery-verification.json": MAX_JSON,
}
STANDARD_TRUE = (
    "actual_inno_install", "actual_offline_runtime_bootstrap", "per_user_start_menu",
    "per_user_repair_uninstall_registration", "fresh_shortcut_collision_refused",
    "uninstaller_wrapper_removed", "native_launcher_prelaunch_lease",
    "live_job_preserved", "repair_retains_modified_and_foreign_files",
    "actual_repair", "actual_uninstall", "populated_library_bytes_preserved",
    "actual_ordinary_native_launch", "actual_saved_ukrainian_restart",
)
MANUAL_NOT_RUN = ("manual_nvda", "physical_keyboard", "physical_audio", "braille")
CARR_JOBS = {
    "Windows x64 / CPython 3.11 / integrated desktop",
    "Windows x64 / native commands and draft recovery",
    "Linux / portable shared state and process boundaries",
    "Windows x64 / complete semantic, OCR and native installer delivery",
}
PRODUCER_JOB = "Windows x64 / complete semantic, OCR and native installer delivery"
PRODUCER_STEPS = {
    "Require shipped Setup help to stop before installation",
    "Create the verified complete installer and transferable core",
    "Make the qualified standard Windows product available to download",
}
MODEL_IDENTITY = {
    "repo": "Qdrant/paraphrase-multilingual-MiniLM-L12-v2-onnx-Q",
    "revision": "faf4aa4225822f3bc6376869cb1164e8e3feedd0",
    "license": "Apache-2.0",
    "hashes": {
        ".gitattributes": "f7dedb2d755f02ca56e95bd4eaa8bc5588742f97d8537dc5294aa995bade538f",
        "README.md": "c96c17d91a9e83ec840da5a517277f5164315bd765e21da4216a568008c4f74e",
        "config.json": "c8ec081fdad2df991bf5abbf18418fec7a5cdaa421f60ffb060a30040b8c376f",
        "model_optimized.onnx": "634d0f66c29dc934c8fa72b8a4fe91dd4d420a22f1d82a241058d4316e659a99",
        "ort_config.json": "99881c45e073696289224931dd48694398bc6bcd1fe7cb7018bca1e0cc00e1fc",
        "special_tokens_map.json": "8c785abebea9ae3257b61681b4e6fd8365ceafde980c21970d001e834cf10835",
        "tokenizer.json": "fa685fc160bbdbab64058d4fc91b60e62d207e8dc60b9af5c002c5ab946ded00",
        "tokenizer_config.json": "0666eebf692422757e1dddf3c9fb1ded73ba3dc726c5828671fc89e45bf3609f",
        "unigram.json": "da145b5e7700ae40f16691ec32a0b1fdc1ee3298db22a31ea55f57a966c4a65d"
    }
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def object_value(value, label):
    require(type(value) is dict, label + " must be an object.")
    return value


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key: " + key)
        result[key] = value
    return result


def reject_constant(_):
    raise ValueError("Non-finite JSON number.")


def decode(raw, limit, label):
    require(len(raw) <= limit, label + " exceeds its byte limit.")
    return object_value(json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object,
                                   parse_constant=reject_constant), label)


def hex_digest(value, size=64):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{" + str(size) + "}", value) is not None


def positive(value):
    return type(value) is int and value > 0


def digest_field(document, key):
    value = document.get(key)
    require(hex_digest(value), "Missing or invalid digest: " + key)
    return value


def source_receipt(value, source, *, schema=1, status="PASS"):
    require(value.get("schema") == schema and type(value.get("schema")) is type(schema),
            "Receipt schema mismatch.")
    require(value.get("source_commit") == source, "Receipt belongs to another source.")
    require(value.get("status") == status, "Receipt does not have its required status.")


def git_blob_sha(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def file_stamp(value):
    return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns)


@contextlib.contextmanager
def held_file(path, maximum):
    before = os.lstat(path)
    require(stat.S_ISREG(before.st_mode)
            and not getattr(before, "st_file_attributes", 0) & 0x400,
            "Input must be a regular file, not a link or reparse point.")
    require(0 < before.st_size <= maximum, "Input file is empty or oversized.")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(fd, "rb") as stream:
        stamp = file_stamp(os.fstat(stream.fileno()))
        require(stamp == file_stamp(before), "Input changed while opening.")
        yield stream, before.st_size
        require(file_stamp(os.fstat(stream.fileno())) == stamp
                and file_stamp(os.lstat(path)) == stamp, "Input changed during verification.")


def read_input(path):
    with held_file(path, MAX_INPUT) as (stream, size):
        raw = stream.read(MAX_INPUT + 1)
        require(len(raw) == size, "Metadata input changed size.")
    return decode(raw, MAX_INPUT, "API metadata envelope"), hashlib.sha256(raw).hexdigest()


def read_artifact(path):
    """Stream every member through zipfile's CRC check, without extraction."""
    hashes, payload = {}, {}
    with held_file(path, MAX_ARCHIVE) as (stream, size):
        outer = hashlib.sha256()
        while block := stream.read(CHUNK):
            outer.update(block)
        stream.seek(0)
        # Same bounded stdlib end-record admission as the earlier receiver.
        end = zipfile._EndRecData(stream)
        require(end is not None and end[zipfile._ECD_ENTRIES_TOTAL] == 8
                and end[zipfile._ECD_ENTRIES_THIS_DISK] == 8
                and end[zipfile._ECD_SIZE] <= 64 * 1024
                and end[zipfile._ECD_DISK_NUMBER] == 0 and end[zipfile._ECD_DISK_START] == 0,
                "Archive directory is split, oversized, or not eight entries.")
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            infos = archive.infolist()
            require(len(infos) == 8 and {row.filename for row in infos} == set(MEMBERS),
                    "Artifact must contain exactly the eight flat declared files.")
            require(len({row.filename.casefold() for row in infos}) == 8,
                    "Duplicate or ambiguous artifact name.")
            require(min(row.header_offset for row in infos) == 0
                    and len({row.header_offset for row in infos}) == 8,
                    "Unexpected archive prefix or duplicate member offset.")
            require(sum(row.file_size for row in infos) <= MAX_ARCHIVE,
                    "Artifact expands beyond its byte limit.")
            for row in infos:
                require(row.orig_filename == row.filename and not row.is_dir()
                        and stat.S_IFMT(row.external_attr >> 16) in (0, stat.S_IFREG)
                        and not row.external_attr & (0x10 | 0x400)
                        and not row.flag_bits & (1 | 0x40 | 0x2000)
                        and row.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                        "Linked, encrypted, or unsupported ZIP member.")
                require(0 < row.file_size <= MEMBERS[row.filename],
                        "ZIP member is empty or exceeds its byte limit.")
                digest, consumed, kept = hashlib.sha256(), 0, []
                with archive.open(row) as member:
                    while block := member.read(CHUNK):
                        consumed += len(block)
                        require(consumed <= row.file_size, "ZIP member exceeded its declared length.")
                        digest.update(block)
                        if row.filename != "ResonanceSetup.exe":
                            kept.append(block)
                require(consumed == row.file_size, "Truncated ZIP member.")
                hashes[row.filename] = {"sha256": digest.hexdigest(), "bytes": consumed}
                if row.filename != "ResonanceSetup.exe":
                    payload[row.filename] = b"".join(kept)
        require(os.fstat(stream.fileno()).st_size == size, "Artifact length changed.")
    return {"sha256": outer.hexdigest(), "bytes": size, "files": hashes}, payload


def bound_hash(document, key, observed):
    require(digest_field(document, key) == observed, "Digest mismatch: " + key)


def windows_path(value, label):
    require(isinstance(value, str) and "\0" not in value, label + " is not a Windows path.")
    result = PureWindowsPath(value)
    require(result.is_absolute() and ".." not in result.parts, label + " is not an absolute Windows path.")
    return result


BASE_SBOM_BLOB = "a48f8fc90f7b2a42cac79c7ac88b9f59a7a91415"
SPELLING_SBOM_BLOB = "512da9a43eaf2f0c9e7ab58ffdf55cea3b82851c"
SPELLING_WHEEL_SHA256 = "10b65cc18b2166c2fe4ae2aba1ee0839e7a0a4a0f5aa2a76d13ec653f9c71b66"


def expected_runtime_sbom(metadata):
    """Reproduce canonical builder.spellcheck_sbom_bytes from pinned source data."""
    inputs = object_value(metadata.get("sbom_sources"), "Pinned source SBOM input")
    bodies = {}
    for key, blob in (("base_sbom_base64", BASE_SBOM_BLOB),
                      ("spelling_sbom_base64", SPELLING_SBOM_BLOB)):
        raw = decoded_base64(inputs.get(key), CHUNK, key)
        require(git_blob_sha(raw) == blob, "SBOM source bytes differ from the reviewed source: " + key)
        bodies[key] = raw
    base = decode(bodies["base_sbom_base64"], CHUNK, "Base runtime SBOM")
    spelling = decode(bodies["spelling_sbom_base64"], CHUNK, "Spelling SBOM")
    require(base.get("bomFormat") == spelling.get("bomFormat") == "CycloneDX"
            and base.get("specVersion") == spelling.get("specVersion") == "1.5"
            and len(base.get("components", [])) == 55
            and len(spelling.get("components", [])) == 1
            and len(spelling.get("dependencies", [])) == 1,
            "Unexpected reviewed source SBOM inventory.")
    component, dependency = spelling["components"][0], spelling["dependencies"][0]
    reference = component["bom-ref"]
    require(component.get("name") == "spylls" and component.get("version") == "0.1.7+carr.1"
            and component.get("hashes") == [{"alg": "SHA-256", "content": SPELLING_WHEEL_SHA256}]
            and component.get("licenses") == [{"license": {"id": "MPL-2.0"}}]
            and dependency == {"ref": reference, "dependsOn": []},
            "Spelling SBOM differs from the admitted code-only component.")
    require(all(row.get("bom-ref") != reference and row.get("name") != "spylls"
                for row in base["components"])
            and all(row.get("ref") != reference for row in base.get("dependencies", [])),
            "The source base already has a spelling component.")
    # Exact data transform and JSON serialization in builder04244's
    # spellcheck_sbom_bytes. No code from an archive or API response executes.
    merged = dict(base, components=base["components"] + [component],
                  dependencies=base.get("dependencies", []) + [dependency])
    encoded = (json.dumps(merged, sort_keys=True, indent=2) + "\n").encode("utf-8")
    return {
        "runtime_sbom_sha256": hashlib.sha256(encoded).hexdigest(),
        "base_runtime_sbom_sha256": hashlib.sha256(bodies["base_sbom_base64"]).hexdigest(),
        "base_runtime_components": 55, "sealed_runtime_components": 56,
        "spellcheck_wheel_sha256": SPELLING_WHEEL_SHA256,
    }


def verify_receipts(raw, archive, source, tree, sbom_expected):
    docs = {name: decode(body, MEMBERS[name], name)
            for name, body in raw.items() if name.endswith(".json")}
    setup = docs["setup-build.json"]
    standard = docs["standard-installer-qualification.json"]
    voice = docs["standard-ukrainian-voice-qualification.json"]
    nvda = docs["standard-nvda-qualification.json"]
    core = docs["core-installation-qualification.json"]
    delivery = docs["standard-delivery-verification.json"]
    files = archive["files"]
    for value in (core, delivery):
        require(all(type(value.get(key)) is type(expected) and value[key] == expected
                    for key, expected in sbom_expected.items()),
                "Sealed runtime SBOM must match the exact source-derived 55+1 inventory.")
    for value in (standard, nvda, core, delivery):
        source_receipt(value, source)
    source_receipt(setup, source, status="BUILT_NOT_INSTALLED")
    source_receipt(voice, source, schema="res02-installed-ukrainian-voice-setup/1")
    require(core.get("source_tree") == delivery.get("source_tree") == tree,
            "Receipt source tree differs from the independently selected tree.")

    # Data-only field contract from security/managed_installation.py.
    setup_fields = {
        "schema", "status", "source_commit", "bundle_manifest_sha256",
        "application_version", "template_sha256", "maintenance_sha256",
        "release_status", "authenticode_verified", "windows_installation_verified",
        "nvda_verified", "setup_sha256", "setup_bytes", "toolchain", "managed_upgrade_protocol",
    }
    helpers = {"maintenance.py", "installation_lease.py", "bundle_verifier.py",
               "windows_job.py", "cleanup.py", "capture_types.py", "managed_installation.py"}
    require(set(setup) == setup_fields and setup.get("managed_upgrade_protocol") == "carr-managed-upgrade/1",
            "Setup receipt differs from the canonical fixed-field contract.")
    require(isinstance(setup.get("application_version"), str)
            and re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}(?:[a-z0-9.]*)?", setup["application_version"]),
            "Invalid setup application version.")
    require(setup.get("release_status") == "unsigned-private-candidate"
            and all(setup.get(key) is False for key in (
                "authenticode_verified", "windows_installation_verified", "nvda_verified")),
            "Build-only receipt must retain its unsigned and not-yet-installed truth.")
    helper_hashes = object_value(setup.get("maintenance_sha256"), "Setup helpers")
    require(set(helper_hashes) == helpers and all(hex_digest(v) for v in helper_hashes.values()),
            "Installer helper inventory is incomplete.")
    digest_field(setup, "template_sha256")
    toolchain = object_value(setup.get("toolchain"), "Toolchain")
    require(toolchain.get("schema") == 1 and type(toolchain.get("schema")) is int
            and toolchain.get("version") == "6.7.4"
            and toolchain.get("archive_sha256") ==
                "a549929319f9120716677c685535ca4671e4b937b5fdc87e2585f32d8eb30e8c",
            "Setup toolchain differs from its reviewed source lock.")
    digest_field(toolchain, "iscc_sha256")
    core_hash = digest_field(setup, "bundle_manifest_sha256")
    exe_hash, exe_bytes = files["ResonanceSetup.exe"]["sha256"], files["ResonanceSetup.exe"]["bytes"]
    for value in (setup, standard, nvda, delivery):
        bound_hash(value, "setup_sha256", exe_hash)
        bound_hash(value, "bundle_manifest_sha256", core_hash)
    require(type(setup.get("setup_bytes")) is int and type(delivery.get("setup_bytes")) is int
            and setup["setup_bytes"] == delivery["setup_bytes"] == exe_bytes,
            "Installer byte count differs from its receipts.")
    bound_hash(core, "transferred_manifest_sha256", core_hash)
    bound_hash(voice, "installed_bundle_manifest_sha256", core_hash)
    require(voice.get("commit") == source, "Voice receipt commit mismatch.")
    require(delivery.get("kind") == "qualified-standard-windows-installer"
            and delivery.get("installer") == "ResonanceSetup.exe",
            "Wrong ordinary-installer delivery kind.")
    for name, key in (
        ("standard-installer-qualification.json", "standard_qualification_sha256"),
        ("standard-ukrainian-voice-qualification.json", "standard_ukrainian_voice_qualification_sha256"),
        ("standard-nvda-qualification.json", "standard_nvda_qualification_sha256"),
        ("core-installation-qualification.json", "core_qualification_sha256"),
        ("START_HERE_UK.txt", "instructions_sha256"),
    ):
        bound_hash(delivery, key, files[name]["sha256"])
    require(git_blob_sha(raw["START_HERE_UK.txt"]) == GUIDE_BLOB,
            "First-launch instructions differ from the reviewed exact source.")
    raw["START_HERE_UK.txt"].decode("utf-8")
    bound_hash(standard, "ukrainian_voice_receipt_sha256",
               files["standard-ukrainian-voice-qualification.json"]["sha256"])
    bound_hash(standard, "nvda_qualification_sha256", files["standard-nvda-qualification.json"]["sha256"])
    bound_hash(core, "standard_ukrainian_voice_receipt_sha256",
               files["standard-ukrainian-voice-qualification.json"]["sha256"])
    bound_hash(core, "first_party_wheel_sha256", digest_field(delivery, "first_party_wheel_sha256"))
    bound_hash(core, "native_launcher_sha256", digest_field(delivery, "native_launcher_sha256"))
    digest_field(delivery, "model_manifest_sha256")
    digest_field(delivery, "guarded_target_sha256")

    require(all(standard.get(key) is True for key in STANDARD_TRUE),
            "The actual standard-install lifecycle is incomplete.")
    require(standard.get("desktop_semantic_inference") == standard.get("ukrainian_voice_setup") == "PASS"
            and standard.get("installed_ukrainian_voices") == 3
            and standard.get("voice_native_runtime_admission") == "system32",
            "Standard installed model or three-voice acceptance is incomplete.")
    require(standard.get("release_status") == "unsigned-private-candidate"
            and standard.get("authenticode_verified") is False
            and standard.get("nvda_verified") is True
            and standard.get("actual_installed_nvda") == "PASS"
            and standard.get("nvda_languages") == ["en", "uk"]
            and all(standard.get(key) == "NOT_RUN" for key in (*MANUAL_NOT_RUN,
                    "unprivileged_account_qualification", "native_network_trace")),
            "Standard receipt changes its measured or unmeasured acceptance scope.")

    program = windows_path(nvda.get("installed_program"), "NVDA program")
    require(program.name == "app" and program.parent.name == "Resonance installed Ω"
            and program.parent.parent.name == "standard-lifecycle",
            "NVDA did not exercise the standard-lifecycle installation.")
    require(windows_path(nvda.get("installed_python"), "NVDA Python") ==
                program / ".venv" / "Scripts" / "python.exe"
            and windows_path(voice.get("installed_program"), "Voice program") == program,
            "Voice and NVDA evidence refer to different installations.")
    require(nvda.get("actual_installed_nvda") == "PASS"
            and all(nvda.get(key) == "NOT_RUN" for key in MANUAL_NOT_RUN),
            "NVDA automation must preserve manual and physical limits.")
    languages = object_value(nvda.get("languages"), "NVDA languages")
    require(set(languages) == {"en", "uk"}, "Both installed NVDA languages are required.")
    for language, result in languages.items():
        object_value(result, "NVDA locale")
        require(result.get("status") == "PASS" and type(result.get("checks")) is int
                and result["checks"] == 36 and positive(result.get("product_modules")),
                "NVDA locale did not complete its 36 checks.")
        for key in ("result_sha256", "observations_sha256", "observer_sha256", "installer_sha256"):
            digest_field(result, key)
        require(isinstance(result.get("nvda_version"), str) and result["nvda_version"],
                "NVDA version is missing.")
    require(languages["en"]["observer_sha256"] == "0683dcd49e403987ca350bce22198f0f0fd5c40ad6f4861d98357dd1c1200ead",
            "Installed NVDA observer differs from its reviewed source.")
    for key in ("observer_sha256", "installer_sha256", "nvda_version"):
        require(languages["en"][key] == languages["uk"][key],
                "NVDA locales used different observer/runtime identities.")

    required_voices = {f"speaker-{i}/{kind}" for i in range(3) for kind in ("plain", "stress-a", "stress-o")}
    required_voices.update({"installed-helper-download-prepare-register",
                           "actual-reader-pcm-cursor-release-resume"})
    rows = voice.get("results")
    require(type(rows) is list and all(type(row) is dict for row in rows), "Voice cases are missing.")
    cases = [row.get("case") for row in rows]
    require(all(isinstance(case, str) for case in cases) and len(set(cases)) == len(cases)
            and required_voices.issubset(cases) and all(row.get("status") == "PASS" for row in rows)
            and voice.get("helper_layout") == "actual-prepared-installed-bundle"
            and voice.get("native_runtime_admission") == "system32",
            "Actual standard-installed three-voice acceptance is incomplete.")
    require(all(voice.get(key) == "NOT_RUN" for key in (
                "listening_quality", "stress_acoustic_quality", "physical_keyboard",
                "nvda", "physical_audio_device"))
            and voice.get("native_egress") == "NOT_MEASURED"
            and voice.get("public_redistribution") == "NOT_CLEARED",
            "Voice receipt must retain its unmeasured/uncleared scope.")

    require(all(core.get(key) == "PASS" for key in (
        "local_native_preparation", "offline_installation", "native_dependencies",
        "actual_ukrainian_desktop", "launchers", "ordinary_native_launch",
        "saved_ukrainian_restart", "standard_install_repair_uninstall",
        "standard_ukrainian_voice_setup", "archive_union_verification",
        "ukrainian_voice_setup", "semantic_inference", "ocr_language_detection")),
        "Core installation gates are incomplete.")
    require(type(core.get("third_party_dependencies")) is int and core["third_party_dependencies"] == 55
            and core.get("actual_ukrainian_desktop_checks") == 14
            and core.get("ukrainian_voices") == 3
            and core.get("every_transferred_file_identical_in_tested_installation") is True
            and positive(core.get("transferred_files")) and positive(core.get("local_native_files"))
            and core.get("semantic_model") == "INCLUDED_AND_EXECUTED"
            and core.get("semantic_model_identity") == MODEL_IDENTITY,
            "Core inventory or actual model identity is incomplete.")
    require(core.get("spelling_component") == "INCLUDED_CODE_ONLY"
            and all(core.get(key) == "NOT_RUN" for key in (
                "nvda", "signed_release", "ukrainian_voice_physical_listening")),
            "Core receipt conflates its own scope with later standard-install checks.")
    digest_field(core, "locally_prepared_manifest_sha256")
    digest_field(core, "shipped_setup_help_receipt_sha256")
    help_result = object_value(core.get("shipped_setup_help"), "Shipped Setup help")
    require(help_result.get("status") == "PASS" and help_result.get("source_commit") == source
            and help_result.get("bundle_manifest_sha256") == core_hash
            and type(help_result.get("exit_code")) is int
            and type(help_result.get("expected_exit_code")) is int
            and help_result["exit_code"] == help_result["expected_exit_code"] == 130
            and all(help_result.get(key) is True for key in (
                "application_environment_absent", "sealed_payload_unchanged", "file_inventory_unchanged")),
            "Actual shipped Setup help did not preserve the uninstalled core.")
    for key in ("command_sha256", "helper_sha256", "stdout_sha256"):
        digest_field(help_result, key)
    for value in (core, delivery):
        require(value.get("ffmpeg_payload") == value.get("supplemental_native_payload") == "NOT_INCLUDED",
                "Installer must not claim a bundled supplemental native or FFmpeg payload.")
    require(all(delivery.get(key) == "PASS" for key in (
                "actual_standard_lifecycle", "ordinary_native_launch",
                "saved_ukrainian_restart", "desktop_semantic_inference", "nvda"))
            and delivery.get("actual_installed_ukrainian_voices") == 3
            and delivery.get("voice_native_runtime_admission") == "system32"
            and delivery.get("nvda_scope") == "actual-standard-installed-keyboard-speech-and-focus"
            and delivery.get("nvda_languages") == ["en", "uk"]
            and delivery.get("authenticode_verified") is False
            and all(delivery.get(key) == "NOT_RUN" for key in (
                "manual_nvda", "braille", "physical_voice_listening")),
            "Delivery qualification scope is incomplete or overstated.")

    proofs = {
        "ci-results/native-setup-help.json": digest_field(core, "shipped_setup_help_receipt_sha256"),
        "ci-results/shipped-setup-help.log": help_result["stdout_sha256"],
        "ci-results/delivery-standard-installer/ordinary-native-launcher.json":
            digest_field(standard, "ordinary_launch_sha256"),
        "ci-results/delivery-standard-installer/desktop-first-run.json":
            digest_field(standard, "desktop_first_run_sha256"),
    }
    for language, result in languages.items():
        prefix = "ci-results/delivery-standard-installer/nvda-installed-" + language + "/"
        proofs[prefix + "result.json"] = result["result_sha256"]
        proofs[prefix + "nvda-observations.jsonl"] = result["observations_sha256"]
    return {
        "bundle_manifest_sha256": core_hash,
        "first_party_wheel_sha256": delivery["first_party_wheel_sha256"],
        "model_manifest_sha256": delivery["model_manifest_sha256"],
        "native_launcher_sha256": delivery["native_launcher_sha256"],
        "source_derived_runtime_sbom": sbom_expected,
        "standard_installed_program_observed_on_runner": str(program),
        "external_proof_hashes": proofs,
        "external_proof_scope": "Bound by receipts; checked by producer; not present or rehashed in this eight-file ZIP.",
        "unsigned": True,
        "manual_nvda": "NOT_RUN", "physical_keyboard": "NOT_RUN",
        "physical_audio": "NOT_RUN", "braille": "NOT_RUN",
        "voice_listening_quality": "NOT_RUN", "product_authenticode": "NOT_VERIFIED",
    }


PUBLIC_GATES = {
    "carr": (".github/workflows/carr-windows.yml", PRODUCER_WORKFLOW_BLOB, CARR_JOBS),
    "nvda": (".github/workflows/res02-actual-nvda.yml",
             "b9d48dc7054e580005634d5a3ecd0f8060dcad74",
             {"Actual NVDA with en application", "Actual NVDA with uk application"}),
    "voices": (".github/workflows/res02-installed-ukrainian-voices.yml",
               "29084e0b170f42643052da62a725955e8810b586",
               {"Windows installed setup, three actual Piper voices and reader cursor"}),
    "editions": (".github/workflows/res11-bibliographic-edition-runtime.yml",
                 "7ed50855a502d7b65bdedb498b2804d12f392745", {"windows-runtime"}),
}
PRIVATE_REPOSITORY = "Oleksii-debug/kx-47"
PRIVATE_WORKFLOW = ".github/workflows/res07-private-product.yml"
PRIVATE_WORKFLOW_BLOB = "669338a93d97c84b246ee30f594b65b12cd31731"
PRIVATE_QUALIFIER = "qualification/res07/qualify_supplied_runtime.py"
PRIVATE_QUALIFIER_BLOB = "9531cf1236656db6f428ba12645d71e89a65a1fe"
PRIVATE_PRODUCT = "c0bfd771de73bd113e899069323fc66914475e09"
OWNER_RUNTIME_SHA256 = "f11b02d48b45470213bdffcc8e9f19cc49b1986679101bb374ac8f8d342d6b32"
PRIVATE_CONSUMERS = {
    "scripts/prepare_supplied_asr.py": "c49028e44f6dbb83f8dc90973e5c1bd26fd6e7a4",
    "scripts/supplied_asr_v43_bridge.py": "c874820df429274e8433d67e549ff46bd82aac4d",
    "src/carr_library/transcription_service.py": "48be6440d287c311a8a5543e73d3d93f03a8fb0d",
    "src/carr_library/transcription_receipt.py": "59d1099caefc936c21802d6a3fb5d23d741aba27",
    "scripts/qualification/res07/run_product_smoke.py": "49ddfee1987bec97e7bdc367d23778f693301e69",
    "scripts/prepare_piper_studio_runtime.py": "e7a5da286fb1e5ba07b8cf6472544b4ddf193db3",
}


def decoded_base64(value, maximum, label):
    require(isinstance(value, str) and len(value) <= maximum * 2, label + " base64 is oversized.")
    encoded = "".join(value.split())
    result = base64.b64decode(encoded, validate=True)
    require(len(result) <= maximum, label + " decoded bytes are oversized.")
    return result


def source_tree_paths(commit, tree_response, repository, source, tree):
    object_value(commit, "Git commit response")
    require(commit.get("sha") == source and commit.get("tree", {}).get("sha") == tree
            and commit.get("url") == f"https://api.github.com/repos/{repository}/git/commits/{source}",
            "Git API commit/tree does not match its independently selected identity.")
    object_value(tree_response, "Recursive source tree API response")
    require(tree_response.get("sha") == tree and tree_response.get("truncated") is False
            and tree_response.get("url") == f"https://api.github.com/repos/{repository}/git/trees/{tree}",
            "Wrong or truncated recursive source tree API response.")
    rows = tree_response.get("tree")
    require(type(rows) is list and all(type(row) is dict and isinstance(row.get("path"), str) for row in rows),
            "Missing recursive source tree entries.")
    paths = {row["path"]: row for row in rows}
    require(len(paths) == len(rows), "Duplicate recursive source tree path.")
    return paths


def require_blob(paths, path, blob):
    row = paths.get(path, {})
    require(row.get("sha") == blob and row.get("type") == "blob",
            "Selected source does not contain the reviewed blob: " + path)


def workflow_gate(entry, *, repository, source, path, blob, names):
    if entry is None:
        return {"status": "PENDING", "reason": "API_RECORDS_NOT_PROVIDED"}
    object_value(entry, "Workflow evidence")
    run = object_value(entry.get("run"), "Workflow run")
    require(positive(run.get("id")) and positive(run.get("run_attempt"))
            and run.get("head_sha") == source and run.get("path") == path
            and run.get("repository", {}).get("full_name") == repository
            and run.get("html_url") == f"https://github.com/{repository}/actions/runs/{run['id']}",
            "Workflow API run has another source, path, or repository.")
    response = object_value(entry.get("jobs"), "Workflow jobs response")
    jobs = response.get("jobs")
    require(type(jobs) is list and all(type(job) is dict for job in jobs)
            and type(response.get("total_count")) is int and response["total_count"] == len(jobs),
            "Workflow jobs response is incomplete; supply every current-attempt job.")
    require(len({job.get("id") for job in jobs}) == len(jobs)
            and all(positive(job.get("id")) and job.get("run_id") == run["id"]
                    and job.get("head_sha") == source and job.get("run_attempt") == run["run_attempt"]
                    for job in jobs), "Workflow jobs are duplicated or belong to another attempt/source.")
    observed = {job.get("name") for job in jobs}
    if jobs:
        require(len(observed) == len(jobs) and observed.issubset(names), "Unexpected workflow job inventory.")
    status = "PENDING"
    if run.get("status") == "completed":
        status = "FAIL" if run.get("conclusion") != "success" else "PENDING"
        if run.get("conclusion") == "success" and observed == names:
            if all(job.get("status") == "completed" and job.get("conclusion") == "success"
                   and positive(job.get("runner_id")) and job.get("runner_name")
                   and job.get("started_at") and job.get("completed_at") for job in jobs):
                status = "PASS"
            elif any(job.get("status") == "completed" and job.get("conclusion") != "success" for job in jobs):
                status = "FAIL"
    else:
        require(run.get("status") in {"queued", "in_progress", "waiting", "pending", "requested"},
                "Unknown workflow run status.")
    return {
        "status": status, "run_id": run["id"], "run_attempt": run["run_attempt"],
        "run_status": run.get("status"), "conclusion": run.get("conclusion"),
        "source_commit": source, "workflow_path": path, "workflow_blob": blob,
        "jobs": [{"id": job["id"], "name": job.get("name"),
                  "status": job.get("status"), "conclusion": job.get("conclusion"),
                  "runner_id": job.get("runner_id"), "runner_name": job.get("runner_name")}
                 for job in jobs],
    }


def verify_private_component(entry, public_source, public_tree, tree_response):
    pending = {"native_component": "PENDING", "installed_product": "NOT_RUN",
               "static_consumer_binding": "NOT_CHECKED", "reason": "PRIVATE_API_OR_REPORT_NOT_PROVIDED"}
    if entry is None:
        return pending
    object_value(entry, "Private component evidence")
    run = object_value(entry.get("run"), "Private workflow run")
    private_source = run.get("head_sha")
    require(hex_digest(private_source, 40), "Invalid private workflow source.")
    private_commit = object_value(entry.get("source_commit_response"), "Private commit API response")
    private_tree = private_commit.get("tree", {}).get("sha")
    require(hex_digest(private_tree, 40), "Invalid private tree identity.")
    private_paths = source_tree_paths(private_commit, entry.get("source_tree_response"),
                                      PRIVATE_REPOSITORY, private_source, private_tree)
    require_blob(private_paths, PRIVATE_WORKFLOW, PRIVATE_WORKFLOW_BLOB)
    require_blob(private_paths, PRIVATE_QUALIFIER, PRIVATE_QUALIFIER_BLOB)
    gate = workflow_gate(entry, repository=PRIVATE_REPOSITORY, source=private_source,
                         path=PRIVATE_WORKFLOW, blob=PRIVATE_WORKFLOW_BLOB,
                         names={"supplied-worker-product"})
    pending["workflow"] = gate
    if gate["status"] != "PASS":
        pending["native_component"] = gate["status"]
        return pending
    if entry.get("report_base64") is None:
        return pending
    report_raw = decoded_base64(entry["report_base64"], CHUNK, "Private qualification report")
    bound_hash(entry, "report_sha256", hashlib.sha256(report_raw).hexdigest())
    report = decode(report_raw, CHUNK, "Private qualification report")
    require(report.get("schema") == "res07-private-native-product-qualification/1"
            and report.get("phase") == "qualify", "Wrong private component report.")
    # Preserve a genuine failed receipt, even when other workflow jobs succeeded.
    if any(report.get(key) != "PASS" for key in (
            "status", "inference", "native_product_route", "owner_component_manifest_match")):
        pending.update(native_component="FAIL", reason="PRIVATE_QUALIFICATION_DID_NOT_PASS",
                       report_sha256=entry["report_sha256"])
        return pending
    sources = object_value(report.get("sources"), "Private report sources")
    require(sources.get("private_commit") == private_source
            and sources.get("product", {}).get("commit") == PRIVATE_PRODUCT
            and sources["product"].get("blobs") == PRIVATE_CONSUMERS
            and report.get("runtime_manifest_sha256") == OWNER_RUNTIME_SHA256
            and sources.get("owner_runtime_manifest_sha256") == OWNER_RUNTIME_SHA256
            and report.get("execution_platform") == "win32",
            "Private native result has another reviewed worker or consumer identity.")
    bound_hash(sources, "helper_sha256", "89e7f7fd46be565e8cc2c1da824cdd95b5b48dce5307305ba912d46b7ce571d3")
    require(report.get("installed_product") == "NOT_RUN"
            and report.get("quality") == "NOT_QUALIFIED"
            and all(report.get(key) == "NOT_RUN" for key in ("listening", "nvda", "diarization")),
            "Component receipt overstates its installed, quality, or accessibility scope.")
    actual = object_value(report.get("actual_smoke"), "Private product smoke")
    stop = object_value(report.get("cancellation_and_restart"), "Private cancellation/restart")
    restore = object_value(report.get("independent_restore"), "Private independent restore")
    require(actual.get("status") == "PASS" and actual.get("exported_files") == 12
            and stop.get("status") == "PASS" and stop.get("observed_worker_status")
            and positive(stop.get("history_records"))
            and restore.get("status") == "PASS" and restore.get("jobs") == 2
            and restore.get("old_input_runtime_and_library_paths_absent") is True
            and restore.get("child_processes_allowed") is False
            and restore.get("restored_exported_files") == 12,
            "Private component lacks actual export, stop/restart, or independent recovery proof.")
    digest_field(stop, "restart_completion_sha256")
    digest_field(restore, "backup_sha256")
    result = {
        "native_component": "PASS", "workflow": gate, "report_sha256": entry["report_sha256"],
        "actual_product_source": PRIVATE_PRODUCT, "runtime_manifest_sha256": OWNER_RUNTIME_SHA256,
        "selected_public_source": public_source, "installed_product": "NOT_RUN",
        "static_consumer_binding": "NOT_CHECKED", "quality": "NOT_QUALIFIED",
        "listening": "NOT_RUN", "nvda": "NOT_RUN", "diarization": "NOT_RUN",
    }
    if tree_response is not None:
        object_value(tree_response, "Recursive source tree API response")
        require(tree_response.get("sha") == public_tree and tree_response.get("truncated") is False
                and tree_response.get("url") ==
                    f"https://api.github.com/repos/{REPOSITORY}/git/trees/{public_tree}",
                "Static consumer map refers to another or truncated source tree.")
        rows = tree_response.get("tree")
        require(type(rows) is list and all(type(row) is dict for row in rows),
                "Missing recursive source tree entries.")
        paths = {row.get("path"): row for row in rows}
        require(len(paths) == len(rows), "Duplicate recursive tree path.")
        require(all(paths.get("carr-library/" + path, {}).get("sha") == sha
                    and paths["carr-library/" + path].get("type") == "blob"
                    for path, sha in PRIVATE_CONSUMERS.items()),
                "Private consumer/probe files differ from the selected public source.")
        result["static_consumer_binding"] = "SIX_BLOBS_IDENTICAL_ONLY"
    return result


def verify_api(metadata, archive, source, tree):
    require(metadata.get("schema") == "resonance-standard-installer-verification-input/1",
            "Wrong saved API envelope schema.")
    paths = source_tree_paths(metadata.get("source_commit_response"), metadata.get("source_tree_response"),
                              REPOSITORY, source, tree)
    for path, blob, _names in PUBLIC_GATES.values():
        require_blob(paths, path, blob)
    for path, blob in {
        "carr-library/scripts/windows_standard_installer_smoke.py": STANDARD_PROBE_BLOB,
        "carr-library/scripts/nvda_observer.py": "ba7336a75e1a88cff611c73cdcdc5f6600848e67",
        "carr-library/packaging/build_windows_bundle.py": "04244a04b55daea3953e269b4a2e5863e20ce3ed",
        "carr-library/packaging/windows-semantic-sbom.cdx.json": BASE_SBOM_BLOB,
        "carr-library/packaging/spellcheck-sbom.json": SPELLING_SBOM_BLOB,
        "carr-library/docs/INSTALL_STANDARD_UK.txt": GUIDE_BLOB,
        "carr-library/src/carr_library/semantic.py": "05c2db2a2815617a73fd68167d80144e0d5e8256",
        "carr-library/src/carr_library/security/managed_installation.py": "2adc9461c4426ea648e2e8cd2c403ea36f626b60",
        "carr-library/packaging/windows_installer/build_setup.py": "7546c3c8b2601a5099143ab1d2231a3c02fd704b",
        "carr-library/packaging/windows_installer/create_update_target.py": "a8a706b177e0013578612ce97c74e21f485c6cd5",
    }.items():
        require_blob(paths, path, blob)
    public = object_value(metadata.get("public"), "Public workflow evidence")
    require(set(public).issubset(PUBLIC_GATES) and "carr" in public, "Unknown/missing public workflow role.")
    gates = {
        key: workflow_gate(public.get(key), repository=REPOSITORY, source=source,
                           path=path, blob=blob, names=names)
        for key, (path, blob, names) in PUBLIC_GATES.items()
    }
    run = public["carr"]["run"]
    artifact = object_value(metadata.get("artifact"), "Artifact API response")
    owner = object_value(artifact.get("workflow_run"), "Artifact workflow binding")
    require(positive(artifact.get("id")) and artifact.get("expired") is False
            and artifact.get("name") == "Resonance-Windows-complete-" + source
            and type(artifact.get("size_in_bytes")) is int
            and artifact["size_in_bytes"] == archive["bytes"]
            and owner.get("id") == run["id"] and owner.get("head_sha") == source,
            "Downloaded artifact differs from the selected source/run API identity or size.")
    api_digest = artifact.get("digest")
    if api_digest is not None:
        require(isinstance(api_digest, str) and api_digest == "sha256:" + archive["sha256"],
                "Downloaded ZIP does not match GitHub's artifact SHA256.")
    producer_jobs = public["carr"]["jobs"]["jobs"]
    producers = [job for job in producer_jobs if job.get("name") == PRODUCER_JOB]
    require(len(producers) == 1, "Artifact producer job is missing or ambiguous.")
    producer = producers[0]
    producer_status = "PENDING"
    if producer.get("status") == "completed":
        producer_status = "PASS" if producer.get("conclusion") == "success" else "FAIL"
    steps = producer.get("steps") or []
    require(type(steps) is list and all(type(step) is dict for step in steps),
            "Invalid producer step evidence.")
    step_results = {}
    for name in PRODUCER_STEPS:
        matches = [step for step in steps if step.get("name") == name]
        require(len(matches) <= 1, "Duplicate artifact-production step.")
        if not matches or matches[0].get("status") != "completed":
            step_results[name] = "PENDING"
        else:
            step_results[name] = "PASS" if matches[0].get("conclusion") == "success" else "FAIL"
    if any(value == "FAIL" for value in step_results.values()):
        producer_status = "FAIL"
    elif producer_status == "PASS" and any(value != "PASS" for value in step_results.values()):
        producer_status = "PENDING"
    private = verify_private_component(metadata.get("private_asr"), source, tree,
                                       metadata.get("source_tree_response"))
    return {
        "artifact_id": artifact["id"], "producer_run_id": run["id"],
        "producer_job_id": producers[0]["id"],
        "github_artifact_digest": "MATCH" if api_digest is not None else "NOT_PROVIDED",
        "artifact_origin_binding": "PASS" if api_digest is not None else "PENDING_MISSING_GITHUB_DIGEST",
        "api_record_authentication": "Caller-supplied REST records; not refetched by this offline helper.",
        "public_execution_gates": gates, "private_asr_component": private,
        "artifact_producer": {"status": producer_status, "steps": step_results},
        "core_execution_gates": "PASS" if producer_status == "PASS" and api_digest is not None
            and all(g["status"] == "PASS" for g in gates.values()) else "NOT_COMPLETE",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--source-tree", required=True)
    args = parser.parse_args(argv)
    try:
        require(hex_digest(args.source_commit, 40) and hex_digest(args.source_tree, 40),
                "Expected full lowercase 40-character source commit/tree pins.")
        metadata, metadata_hash = read_input(args.metadata)
        archive, raw = read_artifact(args.artifact)
        sbom_expected = expected_runtime_sbom(metadata)
        content = verify_receipts(raw, archive, args.source_commit, args.source_tree, sbom_expected)
        api = verify_api(metadata, archive, args.source_commit, args.source_tree)
        result = {
            "schema": "resonance-standard-installer-offline-verification/1",
            "artifact_verification": "PASS", "source_commit": args.source_commit,
            "source_tree": args.source_tree, "reviewed_runtime_ancestor": REVIEWED_RUNTIME_ANCESTOR,
            "runtime_ancestry": "Selected source requires independent review; ancestry is not inferred here.",
            "producer_workflow_blob": PRODUCER_WORKFLOW_BLOB, "standard_probe_blob": STANDARD_PROBE_BLOB,
            "verified_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "metadata_input_sha256": metadata_hash, "archive": archive,
            "receipt_binding": content, "execution": api,
            "whole_product_readiness": "NOT_ESTABLISHED_BY_CORE_ARTIFACT_VERIFICATION",
            "remaining_scope": {
                "installed_final_private_asr": "NOT_RUN",
                "installed_final_openvoice": "NOT_RUN",
                "professional_translation_quality": "NOT_QUALIFIED_BY_THIS_RECEIVER",
                "authenticode_signed_release": "NOT_VERIFIED",
                "manual_and_physical_accessibility": "NOT_RUN",
            },
            "opaque_installer_payload": "Not executed or unpacked; exact digest is bound to the source-qualified producer.",
        }
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
        return 0 if api["core_execution_gates"] == "PASS" else 3
    except (OSError, ValueError, KeyError, TypeError, AttributeError, EOFError, zipfile.BadZipFile, RuntimeError) as error:
        print(json.dumps({"schema": "resonance-standard-installer-offline-verification/1",
                          "artifact_verification": "FAIL",
                          "error_type": type(error).__name__, "error": str(error)},
                         ensure_ascii=False, sort_keys=True, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
