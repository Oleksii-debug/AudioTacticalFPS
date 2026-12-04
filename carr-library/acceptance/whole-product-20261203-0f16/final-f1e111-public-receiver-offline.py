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
PRODUCER_WORKFLOW_BLOB = "235ea34c2743ba82c621071859e090c342181f75"
STANDARD_PROBE_BLOB = "d11f493e3257f281eb97eb8f4e380426fe7d4205"
GUIDE_BLOB = "0066ac70a5baceb8e8a5ba64774a7bef78fb161d"
# Filled only from the actually retained, qualified runtime and final source.
# An unbound draft must refuse qualification, never accept a receipt as authority.
MUSICGEN_RUNTIME_BINDING = {
    "archive_sha256": "375ae824c2ad7ca97488f4286403e07101de754524e47bfeacd1a49f39b921d3",
    "archive_bytes": 738210079,
    "manifest_sha256": "eb84be824fe6976016cdda310e8acf6c1ebbd1940710d9bc084e37972a098b00",
    "source_commit": "9a31f57fd68ca2f1bf777e18b9bf295df2e6bfd3",
    "workflow_run_id": 47083884069,
    "files": 32764,
    "unpacked_bytes": 2441528207
}
MUSICGEN_ASSETS_BLOB = "7a92768dcf21380fcd223db6239b9673fedba225"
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
    "standard-musicgen-qualification.json": 1024 * 1024,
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
    "Build and qualify standard setup from the unchanged transferable core",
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
        require(end is not None and end[zipfile._ECD_ENTRIES_TOTAL] == len(MEMBERS)
                and end[zipfile._ECD_ENTRIES_THIS_DISK] == len(MEMBERS)
                and end[zipfile._ECD_SIZE] <= 64 * 1024
                and end[zipfile._ECD_DISK_NUMBER] == 0 and end[zipfile._ECD_DISK_START] == 0,
                "Archive directory is split, oversized, or not nine entries.")
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            infos = archive.infolist()
            require(len(infos) == len(MEMBERS) and {row.filename for row in infos} == set(MEMBERS),
                    "Artifact must contain exactly the nine flat declared files.")
            require(len({row.filename.casefold() for row in infos}) == len(MEMBERS),
                    "Duplicate or ambiguous artifact name.")
            require(min(row.header_offset for row in infos) == 0
                    and len({row.header_offset for row in infos}) == len(MEMBERS),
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


def verify_musicgen_receipt(value, standard, delivery, source, core_hash, program):
    """Validate the actual installed MusicGen proof; do not execute its runtime."""
    object_value(value, "Standard-installed MusicGen")
    require(value.get("schema") == "res05-standard-installed-musicgen/1"
            and value.get("status") == "PASS"
            and value.get("application_source_commit") == source,
            "MusicGen receipt is missing or belongs to another application source.")
    bound_hash(value, "bundle_manifest_sha256", core_hash)
    require(windows_path(value.get("installed_program"), "MusicGen program") == program
            and windows_path(value.get("installed_python"), "MusicGen Python") ==
                program / ".venv" / "Scripts" / "python.exe",
            "MusicGen did not run inside this exact ordinary installation.")
    require(all(value.get(key) == "PASS" for key in (
                "standard_installed_product", "actual_native_setup",
                "restarted_saved_profile_generation", "native_ffmpeg_picker", "owned_egress_cleanup"))
            and standard.get("actual_installed_musicgen") == delivery.get("actual_installed_musicgen") == "PASS",
            "Actual MusicGen setup, restart, native generation or cleanup did not complete.")
    expected_numbers = {
        "setup_exit": 0, "generation_exit": 0, "actual_neural_seconds": 2,
        "worker_launches": 1, "setup_executable_launches": 0,
        "configured_native_programs": 5, "actual_python_denial_probes": 3,
    }
    require(all(type(value.get(key)) is int and value[key] == expected
                for key, expected in expected_numbers.items()),
            "MusicGen receipt does not retain its actual bounded execution counts.")
    require(value.get("native_runtime_admission") == "system32"
            and value.get("private_native_directory") is None
            and value.get("selected_profile_name") == "Music"
            and value.get("native_program_egress") == "ENFORCED"
            and value.get("selected_archive_absent_before_restart") is True,
            "MusicGen proof used another runtime, profile, acquisition path or egress scope.")
    require(type(MUSICGEN_RUNTIME_BINDING) is dict and hex_digest(MUSICGEN_ASSETS_BLOB, 40),
            "The receiver still needs the actual qualified runtime and final asset declaration.")
    require(value.get("runtime_builder_binding") == standard.get("musicgen_runtime_builder")
            == delivery.get("musicgen_runtime_builder") == MUSICGEN_RUNTIME_BINDING,
            "Runtime builder identity differs from the independently bound application declaration.")
    require(all(value.get(key) == "NOT_RUN" for key in (
                "physical_keyboard", "nvda", "listening", "multi_hour_neural_generation"))
            and value.get("native_syscall_trace") == "NOT_MEASURED",
            "MusicGen receipt overstates physical, listening or network observations.")
    observations = object_value(value.get("observations"), "MusicGen observations")
    require(set(observations) == {"setup.json", "generation.json", "egress.json", "setup.log", "generation.log"}
            and all(hex_digest(digest) for digest in observations.values()),
            "MusicGen retained native observations are incomplete or malformed.")
    return {"ci-results/delivery-standard-installer/musicgen-installed/" + name: digest
            for name, digest in observations.items()}


def verify_receipts(raw, archive, source, tree, sbom_expected):
    docs = {name: decode(body, MEMBERS[name], name)
            for name, body in raw.items() if name.endswith(".json")}
    setup = docs["setup-build.json"]
    standard = docs["standard-installer-qualification.json"]
    voice = docs["standard-ukrainian-voice-qualification.json"]
    nvda = docs["standard-nvda-qualification.json"]
    musicgen = docs["standard-musicgen-qualification.json"]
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
        ("standard-musicgen-qualification.json", "standard_musicgen_qualification_sha256"),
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
    bound_hash(standard, "musicgen_qualification_sha256", files["standard-musicgen-qualification.json"]["sha256"])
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

    musicgen_proofs = verify_musicgen_receipt(musicgen, standard, delivery, source, core_hash, program)
    proofs = {
        "ci-results/native-setup-help.json": digest_field(core, "shipped_setup_help_receipt_sha256"),
        "ci-results/shipped-setup-help.log": help_result["stdout_sha256"],
        "ci-results/delivery-standard-installer/ordinary-native-launcher.json":
            digest_field(standard, "ordinary_launch_sha256"),
        "ci-results/delivery-standard-installer/desktop-first-run.json":
            digest_field(standard, "desktop_first_run_sha256"),
    }
    proofs.update(musicgen_proofs)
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
        "external_proof_scope": "Bound by receipts; checked by producer; not present or rehashed in this nine-file ZIP.",
        "actual_standard_installed_musicgen": "PASS",
        "musicgen_runtime_builder_binding": MUSICGEN_RUNTIME_BINDING,
        "musicgen_native_audio_seconds": 2,
        "musicgen_physical_listening": "NOT_RUN",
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
                 "216b8cbd882510ecdcd2434213e85db2ce1dfb94", {"windows-runtime"}),
}
PRIVATE_REPOSITORY = "Oleksii-debug/kx-47"
PRIVATE_WORKFLOW = ".github/workflows/res01-res07-installed-join.yml"
# This trusted source literal is completed only after independent review of the
# final private commit, exact CORE M and actual public/private workflow runs.
# Caller-supplied metadata cannot fill or override it.
PRIVATE_JOIN_APPROVAL = None
PRIVATE_JOIN_BLOBS = {
    "qualification/res07/reviewed_delivery.py": "e93262063abce06454fd7aa2d5f6cedb4e3b1bda",
    "qualification/res07/test_reviewed_delivery.py": "fec4fbb4daeb3e17980cd66e79efc1d0d6b5ece3",
    "qualification/res07/qualify_supplied_runtime.py": "cbe95225db788121ba11ff4ad7c41dd498184f1d",
    "qualification/installed_core/finalize_join.py": "4916234301be218d9efd8239f21bef03a28be4a1",
    "qualification/res01_windows/qualify_windows_openvoice.py": "31bbe6faf873342a734317f5320ce08f91c9a0d3",
    "qualification/res01_owner/package_owner_openvoice.py": "3c5071a106ff3cbd6e5f0dafb386ddf29a95d8c6",
    "qualification/res01_owner/test_package_owner_openvoice.py": "421df165869d653b2131c56126c239057b3f6ade",
    "qualification/installed_core/store_private_release_assets.py": "9f1e5c2932e046a6ca282b228de74dfc740a65ec",
}
PRIVATE_CONSUMERS = {
    "scripts/prepare_supplied_asr.py": "c49028e44f6dbb83f8dc90973e5c1bd26fd6e7a4",
    "scripts/supplied_asr_v43_bridge.py": "c874820df429274e8433d67e549ff46bd82aac4d",
    "src/carr_library/transcription_service.py": "9f40f692cf990223d3eda7104251b9570d2f9f5a",
    "src/carr_library/transcription_receipt.py": "59d1099caefc936c21802d6a3fb5d23d741aba27",
    "scripts/qualification/res07/run_product_smoke.py": "49ddfee1987bec97e7bdc367d23778f693301e69",
    "scripts/prepare_piper_studio_runtime.py": "e7a5da286fb1e5ba07b8cf6472544b4ddf193db3",
}
PRIVATE_ORIGINAL_WORKER = "1df2a1694b35bdf69dab614f91f1e8dea99716dfb039182ef5b83ca5ccb46ec9"
PRIVATE_PREPARED_WORKER = "992f88f3442512afb08be9154210a71d0a3200561e6ae46c1c17b9829ad62a08"
PRIVATE_QUALIFIER_SHA256 = "e60291a073569cc1e91b87163e7dff9a238232bdcf9668179c74b8a96ae68986"
PRIVATE_REVIEWED_HELPER_SHA256 = "70a98e6781107e6918d0999e2482ec8ec5adad9945036bd5d60c5ffb40d4d2e1"
PRIVATE_REVIEWED_PROFILE = {
    "profile": "reviewed-delivery",
    "repository": "Oleksii-debug/kx-47",
    "run_id": 47053701345,
    "run_attempt": 1,
    "private_source_commit": "b730b735ef13a93ec3f4896414b68f11f0105537",
    "product_source_commit": "0eb9fa05721885e83b79dd007ed70ddc49909e71",
    "workflow_path": ".github/workflows/resonance-owner-asr.yml",
    "release_id": 467491981,
    "release_tag": "private-artifacts-delivery-47053701345-1",
    "storage_anchor": "1a80ed397d494bcf2c6b2e4ac53de98153a1f047",
    "runtime_manifest_sha256": "1b0cf0b09aa47a43792c18826afaa82146378f4fab34f535272f61d23f40e3d1",
    "archive": {
        "id": 826427875,
        "name": "Resonance-ASR-Windows-0eb9fa057218.zip",
        "bytes": 560754534,
        "sha256": "751c0ab7e7cc3a88b10886e164dcfb85a64f345669973b61a81769ebe8bb0548"
    },
    "receipt": {
        "id": 826429886,
        "name": "private-product-qualification.json",
        "bytes": 19069,
        "sha256": "46df2bc4523594332e39f099fd8502bc919582c0a01980da1effacd71afba457"
    }
}
PRIVATE_PROCESS_PHASES = ("core-install", "openvoice-prepare", "openvoice-qualify",
                          "asr-prepare", "asr-qualify")
PRIVATE_SOURCE_MODULES = {"test_owner_openvoice": 25, "test_owner_discovery_windows": 9,
                         "test_windows_openvoice": 14, "test_owner_component_recipe": 11,
                         "test_reviewed_delivery": 9, "test_package_owner_openvoice": 9}
PRIVATE_VOICE_PHASES = ("source_and_program_egress_admission", "input_admission",
    "actual_onnx_abi", "fresh_public_piper_inputs", "existing_enrollment_and_transfer",
    "registered_openvoice_synthesis", "input_preservation")

PRIVATE_VOICE_MODELS = {
    "revision": "34d010c192c97f763207f488f6057fd07fee42ad", "license": "MIT",
    "files": {
        "tone_ref_encoder_q8.onnx": {"bytes": 2315304,
            "sha256": "8e46097e46a68a2137acf105b58bc67cf686ec0d811c1c45ada28557a608c0e3"},
        "tone_converter_q8.onnx": {"bytes": 40804625,
            "sha256": "54ea73764c46cdbb74af2124e30cce42007045f1f5a60bd7520472f155eb6f4c"},
    },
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


def verify_private_component(entry, public_source, public_tree, tree_response, *,
                             public_run_id, core_manifest_sha256):
    pending = {"native_component": "PENDING", "installed_product": "PENDING",
               "installed_openvoice": "PENDING", "static_consumer_binding": "NOT_CHECKED",
               "historical_f11_identity": "NOT_ASSERTED",
               "reason": "FINAL_PRIVATE_JOIN_NOT_BOUND"}
    if PRIVATE_JOIN_APPROVAL is None:
        return pending
    approval = object_value(PRIVATE_JOIN_APPROVAL, "Trusted private join approval")
    private_source = approval.get("private_source_commit")
    private_tree = approval.get("private_source_tree")
    for value in (private_source, private_tree, approval.get("workflow_blob"),
                  approval.get("core_binding_blob"), approval.get("owner_setup_blob")):
        require(hex_digest(value, 40), "Incomplete trusted private source pin.")
    require(positive(approval.get("private_run_id")) and positive(approval.get("private_run_attempt")),
            "Incomplete trusted private workflow pin.")
    expected = object_value(approval.get("binding"), "Trusted final CORE binding")
    require(set(expected) == {"source_commit", "source_tree", "product_tree",
                             "manifest_sha256", "public_run_id"}
            and expected["source_commit"] == public_source and expected["source_tree"] == public_tree
            and expected["public_run_id"] == public_run_id
            and expected["manifest_sha256"] == core_manifest_sha256
            and hex_digest(expected["product_tree"], 40) and hex_digest(core_manifest_sha256),
            "Private approval does not bind this verified final public CORE/run.")
    tree_response = object_value(tree_response, "Final public recursive tree")
    require(tree_response.get("sha") == public_tree and tree_response.get("truncated") is False
            and tree_response.get("url") ==
                f"https://api.github.com/repos/{REPOSITORY}/git/trees/{public_tree}",
            "Private consumer binding has another public source tree.")
    rows = tree_response.get("tree")
    require(type(rows) is list and all(type(row) is dict and isinstance(row.get("path"), str)
                                      for row in rows), "Missing public source entries.")
    paths = {row["path"]: row for row in rows}
    require(len(paths) == len(rows) and paths.get("carr-library", {}).get("type") == "tree"
            and paths["carr-library"].get("sha") == expected["product_tree"],
            "Private approval differs from the actual public product tree.")
    for path, blob in PRIVATE_CONSUMERS.items():
        require_blob(paths, "carr-library/" + path, blob)
    pending["static_consumer_binding"] = "SIX_BLOBS_IDENTICAL_ONLY"
    pending["reason"] = "PRIVATE_API_OR_JOIN_REPORT_NOT_PROVIDED"
    if entry is None:
        return pending
    entry = object_value(entry, "Private installed join evidence")
    run = object_value(entry.get("run"), "Private installed workflow run")
    require(run.get("id") == approval["private_run_id"]
            and run.get("run_attempt") == approval["private_run_attempt"]
            and run.get("head_sha") == private_source,
            "Private result is not the independently selected final installed join.")
    private_paths = source_tree_paths(entry.get("source_commit_response"),
        entry.get("source_tree_response"), PRIVATE_REPOSITORY, private_source, private_tree)
    for path, blob in PRIVATE_JOIN_BLOBS.items():
        require_blob(private_paths, path, blob)
    for path, blob in {
            PRIVATE_WORKFLOW: approval["workflow_blob"],
            "qualification/installed_core/core_binding.py": approval["core_binding_blob"],
            "qualification/res01_owner/setup_owner_openvoice.py": approval["owner_setup_blob"],
    }.items():
        require_blob(private_paths, path, blob)
    gate = workflow_gate(entry, repository=PRIVATE_REPOSITORY, source=private_source,
                         path=PRIVATE_WORKFLOW, blob=approval["workflow_blob"],
                         names={"installed-owner-components"})
    pending["workflow"] = gate
    if gate["status"] != "PASS":
        pending["native_component"] = gate["status"]
        return pending
    if entry.get("report_base64") is None:
        return pending
    raw = decoded_base64(entry["report_base64"], CHUNK, "Private installed joined report")
    bound_hash(entry, "report_sha256", hashlib.sha256(raw).hexdigest())
    report = decode(raw, CHUNK, "Private installed joined report")
    require(report.get("schema") == "resonance-private-installed-components/1"
            and report.get("private_commit") == private_source and report.get("source_commit") == public_source,
            "Wrong installed join report or private/public source.")
    if report.get("status") != "PASS":
        pending.update(native_component="FAIL", installed_product="FAIL", installed_openvoice="FAIL",
                       reason="PRIVATE_JOIN_DID_NOT_PASS", report_sha256=entry["report_sha256"])
        return pending
    require(report.get("binding") == expected and report.get("core_manifest_sha256") == core_manifest_sha256
            and report.get("same_core_rebuild") == "PASS",
            "Installed private consumers did not use the exact qualified public CORE M.")
    identities = object_value(report.get("observations"), "Private original observation identities")
    observations = object_value(entry.get("observations"), "Private original observation bytes")
    required = {"binding-admission.json", "source-contracts.json", "rebuilt-core-equality.json",
                "installed-core.json", "openvoice/acquisition.json", "openvoice/result.json",
                "asr/prepare-result.json", "asr/qualify-result.json",
                "asr/prior-companion-qualification.json", "openvoice/bootstrap-package.json"}
    required.update("process/" + phase + ".json" for phase in PRIVATE_PROCESS_PHASES)
    require(set(identities) == set(observations) == required,
            "The installed join lacks its exact original observation inventory.")
    records, total = {}, 0
    for name in sorted(required):
        item = object_value(observations[name], "Private observation " + name)
        observed = decoded_base64(item.get("base64"), 512 * 1024, "Private observation " + name)
        digest = hashlib.sha256(observed).hexdigest()
        bound_hash(item, "sha256", digest)
        require(identities[name] == {"bytes": len(observed), "sha256": digest},
                "An original private observation differs from the joined report: " + name)
        total += len(observed)
        require(total <= 6 * CHUNK, "Combined private observations are oversized.")
        records[name] = decode(observed, 512 * 1024, "Private observation " + name)
    prior = identities["asr/prior-companion-qualification.json"]
    require(prior == {"bytes": PRIVATE_REVIEWED_PROFILE["receipt"]["bytes"],
                      "sha256": PRIVATE_REVIEWED_PROFILE["receipt"]["sha256"]},
            "The previous companion receipt is not the qualified original bytes.")
    admitted = records["binding-admission.json"]
    rebuilt = records["rebuilt-core-equality.json"]
    require(admitted.get("status") == rebuilt.get("status") == "PASS"
            and admitted.get("binding") == rebuilt.get("binding") == expected
            and admitted.get("public_run", {}).get("status") == "PASS"
            and admitted["public_run"].get("run_id") == public_run_id
            and admitted["public_run"].get("head_sha") == public_source
            and admitted["public_run"].get("conclusion") == "success"
            and rebuilt.get("rebuilt_manifest_equals_public_M") is True,
            "The actual rebuild was not equal to the independently successful public CORE before installation.")
    for phase in PRIVATE_PROCESS_PHASES:
        process = records["process/" + phase + ".json"]
        require(process.get("phase") == phase and process.get("returned") is True
                and type(process.get("exit_code")) is int and process["exit_code"] == 0,
                "Required actual private process did not return successfully: " + phase)
    source = records["source-contracts.json"]
    require(source.get("status") == "PASS" and source.get("private_commit") == private_source
            and source.get("tests") == source.get("passed") == 77
            and all(source.get(key) == 0 for key in
                    ("failures", "errors", "skipped", "expected_failures", "unexpected_successes"))
            and set(source.get("modules", {})) == set(PRIVATE_SOURCE_MODULES),
            "Complete retained source tests and reviewed-input regressions are missing.")
    for name, count in PRIVATE_SOURCE_MODULES.items():
        item = source["modules"][name]
        require(item.get("required") == item.get("collected") == item.get("passed") == count
                and item.get("nonpassing") == [], "Incomplete private source test module: " + name)
    core = PureWindowsPath(report.get("core", ""))
    python = PureWindowsPath(report.get("installed_python", ""))
    require(core.is_absolute() and python == core / ".venv/Scripts/python.exe",
            "Private qualification did not use the actual installed CORE interpreter.")
    inventory = object_value(report.get("installed_source_inventory"), "Complete installed source inventory")
    prefix = "carr-library/src/carr_library/"
    expected_names = {path[len(prefix):] for path, item in paths.items()
                      if path.startswith(prefix) and path.endswith(".py") and item.get("type") == "blob"}
    require(bool(inventory) and set(inventory) == expected_names
            and all(hex_digest(digest) for digest in inventory.values()),
            "Installed source inventory does not cover the complete selected public source.")
    initial = records["installed-core.json"]
    require(initial.get("status") == "PASS" and initial.get("binding") == expected,
            "Initial installed-prefix admission did not pass.")
    initial = object_value(initial.get("installed"), "Initial installed-prefix observation")
    voice = records["openvoice/result.json"]
    voice_prepared = records["openvoice/acquisition.json"]
    asr = records["asr/qualify-result.json"]
    asr_prepared = records["asr/prepare-result.json"]
    dependencies = object_value(initial.get("dependencies"), "Installed private-join dependencies")
    require(len(dependencies) == 55, "Installed private join lacks the complete reviewed dependency profile.")
    for item in (initial, voice_prepared.get("installed_core"), voice.get("installed_core"), asr.get("installed_core")):
        item = object_value(item, "Executed installed CORE identity")
        require(item.get("status") == "PASS" and item.get("binding") == expected
                and item.get("manifest_sha256") == core_manifest_sha256
                and PureWindowsPath(item.get("core", "")) == core
                and PureWindowsPath(item.get("installed_python", "")) == python
                and PureWindowsPath(item.get("installed_prefix", "")) == core / ".venv"
                and item.get("native_runtime_admission") == "system32"
                and item.get("source_inventory") == inventory and item.get("dependencies") == dependencies,
                "Private consumers did not execute the same complete installed CORE.")
    require(voice_prepared.get("status") == "PREPARED_NOT_QUALIFIED"
            and voice_prepared.get("mode") == "owner-installed"
            and voice_prepared.get("owner_setup", {}).get("status") == "READY_FOR_LOCAL_VOICE_PROFILES"
            and voice_prepared["owner_setup"].get("core_manifest_sha256") == core_manifest_sha256
            and voice_prepared["owner_setup"].get("core_source_commit") == public_source
            and voice_prepared["owner_setup"].get("core_source_tree") == public_tree,
            "Owner OpenVoice setup did not prepare this bound installed CORE.")
    phases = voice.get("phases")
    require(voice.get("schema") == "res01-private-installed-openvoice-windows/1"
            and voice.get("status") == voice.get("installed_product") == "PASS"
            and voice.get("mode") == "owner-installed" and voice.get("host_native_activation_called") is True
            and voice.get("native_runtime_mode") == "system32" and voice.get("product_commit") == public_source
            and voice.get("product_tree") == public_tree
            and voice.get("program_egress", {}).get("status") == "ENFORCED"
            and type(phases) is list and all(type(item) is dict for item in phases)
            and [item.get("name") for item in phases] == list(PRIVATE_VOICE_PHASES)
            and all(item.get("status") == "PASS" for item in phases)
            and type(phases[-1].get("child_native_activation_count")) is int
            and phases[-1]["child_native_activation_count"] >= 4,
            "The seven actual installed OpenVoice phases did not pass.")
    bootstrap = records["openvoice/bootstrap-package.json"]
    command = object_value(bootstrap.get("actual_user_setup"), "Actual owner bootstrap CMD")
    binding = {key: expected[key] for key in ("source_commit", "source_tree", "manifest_sha256")}
    require(bootstrap.get("schema") == "res01-owner-bootstrap-package/1"
            and bootstrap.get("status") == "ACTUAL_SETUP_PASS_INFERENCE_NOT_RUN"
            and bootstrap.get("private_commit") == private_source
            and bootstrap.get("source_commit") == public_source and bootstrap.get("binding") == binding
            and bootstrap.get("private_handoff_commit") == "00010261552b7868d61de503fd56a00a26b69d3b"
            and bootstrap.get("recipient_setup") == "ACTUAL_CMD_PASS"
            and voice_prepared.get("bootstrap") == bootstrap
            and command.get("entry") == "SetupOpenVoice.cmd" and command.get("status") == "PASS"
            and type(command.get("exit_code")) is int and command["exit_code"] == 0
            and command.get("explicit_consent") == "YES"
            and command.get("owned_standard_discovery") is True
            and command.get("source_or_runtime_substitution") is False
            and command.get("owned_tree_quiescent") is True,
            "Actual owner setup was not run from the unchanged packaged user CMD.")
    digest_field(command, "ready_receipt_sha256")
    source_names = ("setup_owner_openvoice.py", "SetupOpenVoice.cmd", "README_UK.txt")
    setup_blobs = {}
    for name in source_names:
        row = private_paths.get("qualification/res01_owner/" + name, {})
        require(row.get("type") == "blob" and hex_digest(row.get("sha"), 40),
                "An exact packaged owner source is absent from the private commit.")
        setup_blobs[name] = row["sha"]
    require(bootstrap.get("source_blobs") == setup_blobs and bootstrap.get("public_models") == PRIVATE_VOICE_MODELS
            and bootstrap.get("payload") == {
                "owner_source_files": 8, "runtime_binaries": "NOT_INCLUDED", "model_weights": "NOT_INCLUDED",
                "recordings": "NOT_INCLUDED", "voice_profiles": "NOT_INCLUDED"},
            "The owner setup package has a different source closure or model recipe.")
    files = object_value(bootstrap.get("files"), "Bootstrap complete member inventory")
    originals = object_value(bootstrap.get("original_owner_sources"), "Eight original owner source identities")
    require(len(originals) == 8 and set(files) == set(source_names) | {"handoff/" + name for name in originals}
            and all(name.startswith("source/") and "\\" not in name and ":" not in name
                    and ".." not in name.split("/") for name in originals),
            "The downloadable bootstrap does not contain exactly the eleven reviewed files.")
    for name, item in files.items():
        item = object_value(item, "Bootstrap member identity")
        require(set(item) == {"bytes", "sha256"} and positive(item.get("bytes")) and item["bytes"] <= 256 * 1024,
                "A bootstrap member exceeds the exact bounded file identity.")
        digest_field(item, "sha256")
    require(all(files["handoff/" + name] == item for name, item in originals.items()),
            "Original owner source identities differ from the packaged members.")
    archive = object_value(bootstrap.get("archive"), "Qualified owner bootstrap archive")
    require(set(archive) == {"file", "bytes", "sha256"}
            and archive.get("file") == "Resonance-OpenVoice-Setup-" + public_source[:12] + ".zip"
            and positive(archive.get("bytes")) and archive["bytes"] <= 2 * CHUNK,
            "Unexpected downloadable owner bootstrap archive identity.")
    digest_field(archive, "sha256")
    recipient = PureWindowsPath(bootstrap.get("extracted_setup", ""))
    archive_path = PureWindowsPath(bootstrap.get("archive_path", ""))
    require(recipient.is_absolute() and recipient.name == "Resonance-OpenVoice-Setup"
            and archive_path.is_absolute() and archive_path.name == archive["file"]
            and voice.get("bootstrap") == {
                "status": "PASS", "archive": archive,
                "package_receipt_sha256": identities["openvoice/bootstrap-package.json"]["sha256"],
                "actual_user_cmd": True, "component": str(recipient / "OpenVoice")},
            "The actual registered voice did not use the component created by the shipped user entry.")
    expected_bootstrap = {"status": "PASS", "archive": archive,
        "package_receipt_sha256": identities["openvoice/bootstrap-package.json"]["sha256"],
        "members": 11, "original_owner_source_files": 8, "actual_user_cmd_exit": 0,
        "same_qualified_core": True, "same_component_registered_inference": True}
    runtime = PRIVATE_REVIEWED_PROFILE["runtime_manifest_sha256"]
    for item in (asr_prepared, asr):
        require(item.get("runtime_profile") == "reviewed-delivery"
                and item.get("reviewed_companion") == PRIVATE_REVIEWED_PROFILE
                and item.get("runtime_manifest_sha256") == runtime
                and item.get("reviewed_delivery_manifest_match") == "PASS"
                and item.get("owner_component_manifest_match") == "NOT_ASSERTED"
                and item.get("historical_f11_identity") == "NOT_ASSERTED",
                "The actual ASR input is not the exact reviewed companion profile.")
    admission = object_value(asr_prepared.get("reviewed_delivery_admission"), "Prior companion admission")
    require(asr_prepared.get("status") == "PREPARED"
            and asr_prepared.get("preparation_execution") == "HOST_ACQUISITION_ONLY"
            and asr_prepared.get("installed_product") == "NOT_RUN"
            and admission.get("status") == "VERIFIED_INPUT_NOT_EXECUTED"
            and admission.get("profile") == PRIVATE_REVIEWED_PROFILE
            and admission.get("provider_previous_run") == {
                "id": PRIVATE_REVIEWED_PROFILE["run_id"], "attempt": 1,
                "head_sha": PRIVATE_REVIEWED_PROFILE["private_source_commit"], "conclusion": "success"}
            and asr_prepared.get("sources") == asr.get("sources"),
            "Prior companion preparation differs from current installed inference.")
    sources = object_value(asr.get("sources"), "Current installed ASR sources")
    require(sources.get("private_commit") == private_source
            and sources.get("product", {}).get("commit") == public_source
            and sources["product"].get("blobs") == PRIVATE_CONSUMERS
            and sources.get("installed_core_binding") == expected
            and sources.get("reviewed_companion") == PRIVATE_REVIEWED_PROFILE
            and sources.get("original_worker_sha256") == PRIVATE_ORIGINAL_WORKER
            and sources.get("prepared_worker_sha256") == PRIVATE_PREPARED_WORKER,
            "The current installed ASR consumer or original worker identity differs.")
    bound_hash(sources, "helper_sha256", PRIVATE_QUALIFIER_SHA256)
    bound_hash(sources, "reviewed_delivery_helper_sha256", PRIVATE_REVIEWED_HELPER_SHA256)
    require(asr.get("schema") == "res07-private-native-product-qualification/1"
            and asr.get("phase") == "qualify" and asr.get("execution_platform") == "win32"
            and all(asr.get(key) == "PASS" for key in
                    ("status", "inference", "native_product_route", "installed_product"))
            and asr.get("egress_policy", {}).get("status") == "ENFORCED"
            and len(asr["egress_policy"].get("rules", [])) == 4,
            "Original supplied worker did not run through the actual installed product with outbound blocks.")
    actual = object_value(asr.get("actual_smoke"), "Current ASR actual smoke")
    stop = object_value(asr.get("cancellation_and_restart"), "Current ASR stop/restart")
    restore = object_value(asr.get("independent_restore"), "Current ASR independent restore")
    content = object_value(asr.get("synthetic_content_check"), "Current ASR retained content check")
    require(actual.get("status") == "PASS" and actual.get("exported_files") == 12
            and content.get("minimum") == 3 and type(content.get("matched")) is list and len(content["matched"]) >= 3
            and stop.get("status") == "PASS" and stop.get("observed_worker_status")
            and positive(stop.get("history_records"))
            and restore.get("status") == "PASS" and restore.get("jobs") == 2
            and restore.get("old_input_runtime_and_library_paths_absent") is True
            and restore.get("child_processes_allowed") is False and restore.get("restored_exported_files") == 12,
            "Current installed ASR lacks actual exports, retained content, Stop/restart or independent recovery.")
    digest_field(stop, "restart_completion_sha256")
    digest_field(restore, "backup_sha256")
    installed_package = core / ".venv/Lib/site-packages/carr_library"
    for item in (voice, asr):
        modules = object_value(item.get("installed_modules"), "Actually executed installed modules")
        require(bool(modules), "No installed consumer module origins were observed.")
        for name, module in modules.items():
            require(name == "carr_library" or name.startswith("carr_library."), "Unexpected installed module name.")
            path = PureWindowsPath(module.get("path", ""))
            require(path.is_relative_to(installed_package), "A private consumer imported product source outside CORE.")
            relative = path.relative_to(installed_package).as_posix()
            require(inventory.get(relative) == module.get("sha256"),
                    "An executed installed module differs from the complete current source inventory.")
    joined_asr = object_value(report.get("supplied_asr"), "Joined current ASR result")
    require(joined_asr == {"status": "PASS", "runtime_profile": "reviewed-delivery",
        "runtime_manifest_sha256": runtime, "reviewed_companion": PRIVATE_REVIEWED_PROFILE,
        "historical_f11_identity": "NOT_ASSERTED", "original_worker_sha256": PRIVATE_ORIGINAL_WORKER,
        "original_exports": 12, "restored_exports": 12, "stop_and_explicit_restart": "PASS",
        "independent_restore_without_runtime": "PASS"}, "Joined ASR summary differs from its actual observations.")
    joined_voice = object_value(report.get("openvoice"), "Joined current OpenVoice result")
    require(joined_voice.get("status") == "PASS" and joined_voice.get("phases") == 7
            and joined_voice.get("child_native_activation_count") == phases[-1]["child_native_activation_count"]
            and joined_voice.get("bootstrap") == expected_bootstrap,
            "Joined OpenVoice summary differs from its actual observations.")
    require(report.get("private_standard_exe_lifecycle") == "NOT_RUN"
            and all(report.get(key) == "NOT_RUN" for key in
                    ("nvda", "physical_audio", "human_listening", "speaker_similarity"))
            and report.get("acoustic_quality") == report.get("native_language_quality") == "NOT_QUALIFIED"
            and report.get("distribution") == "NOT_CLEARED"
            and asr.get("quality") == "NOT_QUALIFIED"
            and all(asr.get(key) == "NOT_RUN" for key in ("listening", "nvda", "diarization")),
            "Private inference evidence overstates manual, acoustic, EXE or distribution acceptance.")
    return {"native_component": "PASS", "installed_product": "PASS", "installed_openvoice": "PASS",
            "workflow": gate, "report_sha256": entry["report_sha256"], "actual_product_source": public_source,
            "selected_public_source": public_source, "core_manifest_sha256": core_manifest_sha256,
            "runtime_manifest_sha256": runtime, "runtime_profile": "reviewed-delivery",
            "static_consumer_binding": "SIX_BLOBS_IDENTICAL_ONLY",
            "installed_origin_binding": "COMPLETE_SOURCE_INVENTORY_AND_ACTUAL_MODULES",
            "historical_f11_identity": "NOT_ASSERTED", "observations": identities,
            "openvoice_bootstrap": expected_bootstrap,
            "openvoice_bootstrap_storage": "REQUIRES_SEPARATE_PRIVATE_PROVIDER_RECEIPT",
            "private_standard_exe_lifecycle": "NOT_RUN", "quality": "NOT_QUALIFIED",
            "listening": "NOT_RUN", "nvda": "NOT_RUN", "diarization": "NOT_RUN"}


def verify_api(metadata, archive, source, tree, verified_content):
    require(metadata.get("schema") == "resonance-standard-installer-verification-input/1",
            "Wrong saved API envelope schema.")
    paths = source_tree_paths(metadata.get("source_commit_response"), metadata.get("source_tree_response"),
                              REPOSITORY, source, tree)
    for path, blob, _names in PUBLIC_GATES.values():
        require_blob(paths, path, blob)
    for path, blob in {
        "carr-library/scripts/windows_standard_installer_smoke.py": STANDARD_PROBE_BLOB,
        "carr-library/scripts/windows_musicgen_setup_smoke.py": "1dd37a20c176d62b66832636258b6a99a4b7ee82",
        "carr-library/scripts/windows_musicgen_setup_qualification.py": "153ec691b4687ef6acbf7631134e269bdb6b4d47",
        "carr-library/src/carr_library/audio/musicgen_assets.py": MUSICGEN_ASSETS_BLOB,
        "carr-library/scripts/nvda_observer.py": "ba7336a75e1a88cff611c73cdcdc5f6600848e67",
        "carr-library/scripts/windows_nvda_smoke.py": "2d76eb40b7a97de81d8785a2248be009d4c72c2e",
        "carr-library/tests/ui/test_nvda_observation_contract.py": "44f2007db16ecc956d008b3bc531be13f867c0c8",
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
                                       metadata.get("source_tree_response"),
                                       public_run_id=run["id"],
                                       core_manifest_sha256=verified_content["bundle_manifest_sha256"])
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
        api = verify_api(metadata, archive, args.source_commit, args.source_tree, content)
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
                "installed_final_private_asr": api["private_asr_component"]["installed_product"],
                "installed_final_openvoice": api["private_asr_component"]["installed_openvoice"],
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
