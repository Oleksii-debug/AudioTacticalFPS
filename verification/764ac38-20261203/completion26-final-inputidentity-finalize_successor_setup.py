"""Finalize the already qualified successor Setup using retained data only.

This module never starts Setup, NVDA, a model or a native application. It keeps
the original executable and Sources bytes, re-derives the complete actual NVDA
observations, and combines the independently accepted translation evidence with
the final owner guides. Original build and component qualifications stay intact.
"""
from __future__ import annotations

import argparse
from hashlib import sha1, sha256
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import runpy
import shutil
import stat
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import zlib

APP = "016373a0dbb7270d5f2da8ba45112a91b4d784fa"
APP_TREE = "a3f2de3c828f153484be9fb28efb37d6c1051203"
ORIGINAL_APP = "6556e370c7b179161148c03ee74c375ccdf99be5"
ORIGINAL_TREE = "9e9e9ff2c419461e5584fe6059311dcd2d69f464"
BUILD_COMMIT = "0a11ef212be7a6f93ca5e236248fd6a2d869ea69"
BUILD_TREE = "8e0d0423baf5a427a4027c07580a66e92628c169"
NATIVE_COMMIT = "ba7d1f056e747907f6c1207ca61103910a2c75e0"
NATIVE_TREE = "2d54abc499848ecd2b72f89c569453dead28dc7c"
REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
NATIVE_INDEX = "carr-library/packaging/final-setup-evidence/native36-index.json"
NATIVE_INDEX_BLOB = "42831df411e13a59d75d7fe8d4133d4703a91c6e"
ACCEPTANCE = "carr-library/packaging/final-setup-evidence/translation-acceptance.json"
ACCEPTANCE_BLOB = "99d960f8c57dd1bcd0b61be5f3c849702b661b97"
GUIDE = "carr-library/packaging/final-setup-evidence/START_SETUP_UK.base.txt"
GUIDE_BLOB = "04ec0b95eef8011ac022b65c2caa9cd5d806721c"
CHUNK_ROOT = "carr-library/packaging/final-setup-evidence/native36"
GUIDE_SLOT = "@@ACCEPTED_MADLAD7_V2_OWNER_URL@@"
WHEEL = {"bytes": 2737463, "sha256": "24099299ef97b68aef58129c2f2faab49bb934a9a0e2805cdaba1b6d3a556b46"}
RECIPE = {
    "alias": "madlad7b-mt-bt-int8_float32-3a41f00-translation-v1",
    "protocol": "madlad7b-ct2-translation/2",
    "engine": "madlad7-ct2-cpu-v2",
    "profile_id": "madlad7-local-v2",
    "endpoint": "http://127.0.0.1:18093",
    "model_repository": "Nextcloud-AI/madlad400-7b-mt-bt-ct2-int8_float32",
    "model_revision": "3a41f00d28a9018ca7106a47c5bb789f1b237718",
    "model_name": "model.bin",
    "model_bytes": 8312279065,
    "model_sha256": "028675a47ec8a287161d24c01a62796595124d48e9972eacba4b08150ef09ba5",
    "ctranslate2": "4.9.1",
    "sentencepiece": "0.2.3",
    "numpy": "2.4.6",
    "pyyaml": "6.0.4",
    "device": "cpu",
    "compute_type": "int8_float32",
    "intra_threads": 2,
    "inter_threads": 1,
    "max_request_characters": 1000,
    "core_sha256": "ced48052532214f63c62468261cd9dd0ebd64b62038fecb74ead1feb094fb508",
    "backend_sha256": "6ac0342e341e5fd006eeb4f72ad53cb3997ef7ddb52376ce6b8eacd7e3e8b1c6",
    "recipe_sha256": "9b87f6a61af2d572090c4f58a5035e72f5c4b054aef8afbd7e39d8a216352efb",
    "policy": {
        "id": "madlad7b-bt-sentence-beam4-dual-score-v2",
        "segmentation": "sentence-first-existing-generic-boundaries-v2",
        "segment_characters": 200,
        "segment_input_tokens": 256,
        "reverse_input_tokens": 1024,
        "beam_size": 4,
        "num_hypotheses": 4,
        "max_input_length": 0,
        "return_end_token": True,
        "return_scores": True,
        "max_decoding_length": "min(768,max(64,3*segment_input_tokens))",
        "forward_weight": 0.5,
        "reverse_weight": 0.5,
        "normalization": "mean native per-token log-probabilities including one EOS",
        "tie_break": "first original native candidate index",
        "scoring_batch_size": 1,
        "aggregate_selected_output_tokens": 4096,
        "sampling": False,
        "output_repair": False
    }
}
PINS = {
    "carr-library/scripts/windows_setup_nvda_smoke.py": "25f00c2d30a803b92e562665a1107367588fbb47",
    "carr-library/scripts/qualify_setup_nvda_installed_identity.py": "09f5183b17831999103db472617bca8ebb149a7d",
    "carr-library/scripts/rebuild_application_successor_setup.py": "bf1d803900648938926a53467e1b1fee755580f5",
    "carr-library/scripts/rebuild_standard_setup_progress.py": "e837a7dca757d700f2fdc89c2efb57c40b230805",
    "carr-library/scripts/read_successor_setup_finalization_inputs.py": "c076c08ade8a123759138534e7339348abc760ec",
    "carr-library/scripts/read_successor_setup_owner_assets.py": "7efefa20b00a6ffce1f85230eaf4adeec84ede36",
    "carr-library/scripts/read_setup_asset_bytes.py": "267df4222b79fc6e9e975a62bb308dc1348e3445",
    "carr-library/scripts/publish_owner_draft.py": "7abbd74f15771e593894add35c5b6873ea5d23b0",
    "carr-library/scripts/observe_owner_publisher.py": "2b42f92e6ce47808215ae489dc9aacddb8a35f2e",
    "carr-library/scripts/wait_owner_publisher.py": "f1bb4ff8b29dcf924e2ffb1d7127102037ca64cf",
    "carr-library/packaging/successor-setup-nvda-owner-inputs.json": "1d49b650b129946041f3ee7607eb57edf30ab382",
    "carr-library/scripts/qualification/setup_nvda_window_capture.py": "20733328fb80a8e8b2cff86b55e74c390aeaaedf",
    "carr-library/scripts/qualification/setup_nvda_speech_spy.py": "994865f480671d1037ff8e2526063e5df74592a3",
    "carr-library/scripts/qualification/COPYING": "014d8f7e9f95474cfa4e2705dee0486acf262700",
}

def require(value, message):
    if not value:
        raise ValueError(message)

def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate retained JSON field.")
        result[key] = value
    return result

def bad_constant(value):
    raise ValueError("Nonfinite retained JSON value.")

def decoded(raw):
    return json.loads(raw, object_pairs_hook=unique, parse_constant=bad_constant)

def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2,
                       allow_nan=False) + "\n").encode("utf-8")

def git_blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()

def safe_member(name):
    require(type(name) is str and name and "\0" not in name and "\\" not in name
            and ":" not in name and not PurePosixPath(name).is_absolute()
            and all(part not in ("", ".", "..") for part in name.split("/")),
            "Use an exact ordinary relative evidence path.")
    return name

def ordinary(path, *, directory=False, new=False):
    path = Path(path).absolute()
    require(all(part not in (".", "..") for part in path.parts), "Path traversal is refused.")
    for parent in path.parents:
        row = parent.lstat()
        require(stat.S_ISDIR(row.st_mode) and not stat.S_ISLNK(row.st_mode)
                and not getattr(row, "st_file_attributes", 0) & 0x400, "A parent is linked or not a directory.")
    if new:
        require(not os.path.lexists(path), "The output must be new.")
    else:
        row = path.lstat()
        require(not stat.S_ISLNK(row.st_mode) and not getattr(row, "st_file_attributes", 0) & 0x400
                and (stat.S_ISDIR(row.st_mode) if directory else
                     stat.S_ISREG(row.st_mode) and row.st_nlink == 1), "Use one ordinary unlinked path.")
    return path

def read_data(path, maximum):
    path = ordinary(path)
    before = path.stat()
    require(0 <= before.st_size <= maximum, "Retained data exceeds its bound.")
    raw = path.read_bytes()
    after = path.stat()
    require(len(raw) == before.st_size
            and (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) ==
                (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns),
            "Retained data changed during reading.")
    return raw

def write_new(path, raw):
    path = ordinary(path, new=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())

def source_records(args):
    root = ordinary(args.qualification_root, directory=True).resolve(strict=True)
    executable = shutil.which("git")
    require(executable and Path(executable).is_absolute(), "Use an absolute Git executable.")
    def git(*argv):
        return subprocess.check_output([str(Path(executable).resolve(strict=True)), "--no-replace-objects",
                                        "-C", str(root), *argv], timeout=30)
    require(re.fullmatch("[0-9a-f]{40}", args.qualification_commit)
            and git("rev-parse", "HEAD").decode().strip() == args.qualification_commit,
            "The finalizer source checkout identity differs.")
    git("diff", "--exit-code", "HEAD", "--")
    own = Path(__file__).resolve(strict=True)
    require(own.is_relative_to(root), "The finalizer is not in its reviewed checkout.")
    expected = dict(PINS)
    expected.update({NATIVE_INDEX: NATIVE_INDEX_BLOB, ACCEPTANCE: ACCEPTANCE_BLOB, GUIDE: GUIDE_BLOB})
    require(all(re.fullmatch("[0-9a-f]{40}", identity) for identity in expected.values()),
            "Final native and translation acceptance must be concretely bound.")
    rows = {}
    for relative in [own.relative_to(root).as_posix(), *expected]:
        safe_member(relative)
        raw = read_data(root / relative, 8 * 1024**2)
        require(raw == git("show", args.qualification_commit + ":" + relative),
                "A current committed finalizer source changed.")
        identity = git_blob(raw)
        require(relative not in expected or identity == expected[relative], "A pinned finalizer source changed.")
        rows[relative] = {"git_blob": identity, "bytes": len(raw), "sha256": sha256(raw).hexdigest()}
    return root, rows, git

def reassemble_native(root, index, committed):
    require(type(index) is dict and index.get("schema") == "resonance-original-native-evidence-chunks/1"
            and index.get("status") == "PASS" and index.get("inspection") == "COMPLETE_ALL_ORIGINAL36_BYTES"
            and index.get("original_qualification_commit") == NATIVE_COMMIT
            and index.get("original_run") == 47420155399 and index.get("original_job") == 145346249362
            and index.get("original_attempt") == 1 and index.get("original_status") == "SUCCESS"
            and index.get("new_native_execution") == "NOT_RUN"
            and index.get("artifact_id") == 15890305305 and index.get("artifact_bytes") == 444720
            and index.get("artifact_sha256") == "ef4b78582df4dc76acef50ea8279160f750f9c3feb4e3adecb28524c64c7094e"
            and index.get("max_chunk_bytes") == 190000 and index.get("original_file_count") == 36
            and index.get("complete_original_text") ==
                "REASSEMBLE_ALL_CHUNKS_IN_PART_ORDER; no truncation or projections",
            "The complete actual native36 authority differs.")
    rows = index.get("chunks")
    require(type(rows) is list and 1 <= len(rows) <= 89
            and type(index.get("whole_bytes")) is int and 0 < index["whole_bytes"] <= 16 * 1024**2,
            "The native chunk geometry is invalid.")
    parts, source_files = [], {}
    for number, row in enumerate(rows):
        require(type(row) is dict and set(row) == {"part", "bytes", "sha256", "git_blob"}
                and type(row["part"]) is int and row["part"] == number
                and type(row["bytes"]) is int and 0 < row["bytes"] <= 190000
                and re.fullmatch("[0-9a-f]{64}", row["sha256"])
                and re.fullmatch("[0-9a-f]{40}", row["git_blob"]),
                "An exact native chunk record differs.")
        relative = CHUNK_ROOT + "/part-" + str(number).zfill(3) + ".txt"
        raw = read_data(root / relative, 190000)
        require(raw == committed(relative) and len(raw) == row["bytes"]
                and sha256(raw).hexdigest() == row["sha256"] and git_blob(raw) == row["git_blob"],
                "A complete original native chunk changed.")
        raw.decode("utf-8")
        parts.append(raw)
        source_files[relative] = raw
    raw = b"".join(parts)
    require(len(raw) == index["whole_bytes"] and sha256(raw).hexdigest() == index["whole_sha256"]
            and git_blob(raw) == index["whole_git_identity"], "The full native evidence does not reassemble.")
    return raw, source_files

def validate_acceptance(value):
    require(type(value) is dict and value.get("schema") == "resonance-final-translation-acceptance/2"
            and value.get("status") == "ACCEPTED_FOR_OWNER_DELIVERY"
            and value.get("application_commit") == APP and value.get("application_tree") == APP_TREE
            and value.get("application_wheel") == WHEEL and encoded(value.get("recipe")) == encoded(RECIPE),
            "Current translation acceptance must bind the exact application, wheel, model and recipe.")
    run = value.get("actual")
    require(type(run) is dict and set(run) == {"qualifier", "tree", "run_id", "job_id", "attempt"}
            and re.fullmatch("[0-9a-f]{40}", run["qualifier"])
            and re.fullmatch("[0-9a-f]{40}", run["tree"])
            and all(type(run[key]) is int and run[key] > 0 for key in ("run_id", "job_id"))
            and run["attempt"] == 1, "The accepted actual translation run is not fixed.")
    require(value.get("coverage") == {"short_cases": 64, "directions": ["en-to-uk", "uk-to-en"],
                "note_sources": 2, "long_sources": 2, "source_parts": 464,
                "export_files": 14, "provider_posts": 93, "retained_wire": 94,
                "native_generation_calls": 328, "native_scoring_calls": 2624}
            and value.get("semantic_review") == "INDEPENDENT_COMPLETE_SOURCE_AND_OUTPUT_REVIEW_PASS"
            and value.get("prior_failed_results") == "PRESERVED_SEPARATELY_NOT_RELABELLED",
            "Complete observed translation and independent semantic coverage are required.")
    owner = value.get("owner")
    require(type(owner) is dict and set(owner) ==
                {"release_id", "tag", "container_commit", "url", "publication", "publication_evidence"}
            and type(owner["release_id"]) is int and owner["release_id"] > 0
            and type(owner["tag"]) is str and re.fullmatch("resonance-owner-[0-9]+-1-[0-9a-f]{8}", owner["tag"])
            and re.fullmatch("[0-9a-f]{40}", owner["container_commit"])
            and re.fullmatch(r"https://github\.com/Oleksii-debug/AudioTacticalFPS/releases/tag/(?:untagged-[0-9a-f]+|resonance-owner-[0-9]+-1-[0-9a-f]{8})", owner["url"])
            and owner["publication"] == "PASS_GUARDED_PRIVATE_DRAFT_AND_GENUINE_ANONYMOUS404",
            "Use the actual guarded private MADLAD7 v2 package owner URL.")
    evidence = value.get("evidence")
    require(type(evidence) is dict and set(evidence) ==
                {"full64_source_output", "both_long_source_output", "all14_exports",
                 "actual_wire_and_runtime", "review_en_to_uk", "review_uk_to_en", "private_publication"},
            "Every full source/output, runtime, export and independent review authority is required.")
    paths = set()
    for row in evidence.values():
        require(type(row) is dict and set(row) == {"path", "bytes", "sha256", "git_blob"}
                and type(row["bytes"]) is int and 0 < row["bytes"] <= 8 * 1024**2
                and re.fullmatch("[0-9a-f]{64}", row["sha256"])
                and re.fullmatch("[0-9a-f]{40}", row["git_blob"]),
                "A complete accepted evidence identity is not finite data.")
        safe_member(row["path"])
        require(row["path"].startswith("carr-library/packaging/final-setup-evidence/translation/")
                and row["path"].casefold() not in paths, "Accepted evidence paths must be distinct and local.")
        paths.add(row["path"].casefold())
    require(owner["publication_evidence"] == evidence["private_publication"],
            "The final owner URL must be bound to its original guarded publication.")
    return value

def acceptance_files(root, value, committed):
    validate_acceptance(value)
    records = {}
    for key, row in value["evidence"].items():
        raw = read_data(root / row["path"], 8 * 1024**2)
        require(raw == committed(row["path"]) and len(raw) == row["bytes"]
                and sha256(raw).hexdigest() == row["sha256"] and git_blob(raw) == row["git_blob"],
                "Accepted complete translation evidence changed.")
        records[key] = raw
    return records

def guides(base, owner_url, setup):
    require(type(base) is bytes and git_blob(base) == GUIDE_BLOB,
            "The reviewed complete Ukrainian guide changed.")
    text = base.decode("utf-8")
    require(text.count(GUIDE_SLOT) == 1 and "@@CURRENT_SETUP_OWNER_URL@@" not in text,
            "The final guide must contain exactly the reviewed model URL binding.")
    require(re.fullmatch(r"https://github\.com/Oleksii-debug/AudioTacticalFPS/releases/tag/(?:untagged-[0-9a-f]+|resonance-owner-[0-9]+-1-[0-9a-f]{8})", owner_url),
            "A final model download URL is not an admitted owner package.")
    require(set(setup) == {"name", "bytes", "sha256"}
            and setup["name"] == "ResonanceSetup-" + APP[:12] + ".exe"
            and type(setup["bytes"]) is int and setup["bytes"] > 0
            and re.fullmatch("[0-9a-f]{64}", setup["sha256"]), "The final Setup identity differs.")
    uk = text.replace(GUIDE_SLOT, owner_url)
    require("@@" not in uk, "A final owner guide still contains an unbound instruction.")
    uk += ("\n\nПеревірена збірка\nІнсталятор: " + setup["name"] +
           "\nSHA256: " + setup["sha256"] + "\nКод програми: " + APP +
           "\nЦей самий файл пройшов встановлення, ремонт і видалення та 16 перевірок "
           "клавіатурного керування й згенерованого мовлення NVDA. Використано незмінений "
           "тестовий синтезатор із самого NVDA; відтворення голосу, дисплей Брайля та "
           "перевірку людиною цим сценарієм не виконували.\n")
    en = ("Resonance: qualified owner package\n\nFrom this same package, download and run " +
          setup["name"] + ". Default installation: %LOCALAPPDATA%\\Programs\\Resonance.\n"
          "Open Resonance from the Start menu. START_SETUP_UK.txt contains the complete component "
          "setup and use guide, with the accepted local translation package at:\n" + owner_url +
          "\n\nThis identical Setup passed actual install, repair and uninstall plus all 16 native "
          "keyboard/generated-speech observations with pinned NVDA and its unchanged upstream "
          "system-test synthesizer. Human screen-reader acceptance, voice playback, physical "
          "keyboard and Braille were not run. The private executable remains unsigned; this "
          "evidence does not claim a SmartScreen or unprivileged-account test.\n\nSHA256: " +
          setup["sha256"] + "\nApplication source: " + APP + "\n")
    return {"START_SETUP_UK.txt": uk.encode("utf-8"), "START_SETUP_EN.txt": en.encode("utf-8")}

def native_evidence(raw, authority, helper, retained, checked_sources):
    """Re-derive the complete, already executed native result from retained data."""
    require(type(raw) is bytes and 0 < len(raw) <= 16 * 1024**2,
            "The complete native evidence is not bounded bytes.")
    require(len(raw) == authority["report_bytes"]
            and sha256(raw).hexdigest() == authority["report_sha256"]
            and git_blob(raw) == authority["report_git_identity"],
            "The complete original native evidence differs from its source pin.")
    original = json.loads(raw, object_pairs_hook=unique, parse_constant=bad_constant)
    require(original.get("inspection") == "COMPLETE"
            and original.get("original_status") == "SUCCESS"
            and original.get("new_native_execution") == "NOT_RUN",
            "Use the complete recovery of an actually successful native run.")
    for field, expected in (
        ("original_run", authority["run_id"]),
        ("original_job", authority["job_id"]),
        ("original_attempt", authority["attempt"]),
        ("original_qualification_commit", authority["qualification_commit"]),
        ("artifact_id", authority["artifact_id"]),
        ("artifact_bytes", authority["artifact_bytes"]),
        ("artifact_sha256", authority["artifact_sha256"]),
        ("original_full_job_log", {
    "chunk_index_blob": "cae0b771a1f31f396e9ec05486a7c3534117f155",
    "whole_bytes": 1489784,
    "whole_git_blob_created": False,
    "whole_git_identity": "4b0191e08255e2604830364f5c3d7a94d022ed0b",
    "whole_sha256": "4dba5740e00a0f2817c6cab7e1b9069df0a0f9616577787f7ced156b95746521"
}),
    ):
        require(original.get(field) == expected, "The retained native run or artifact identity differs.")
    steps = original.get("original_steps")
    require(type(steps) is list and steps
            and all(type(row) is dict and row.get("status") == "completed"
                    and row.get("conclusion") == "success" for row in steps),
            "The original native job must have completed every declared step successfully.")
    names = [row.get("name") for row in steps]
    for expected in (
        "Admit historical source75 and run the complete current source65",
        "Use native keys and generated NVDA speech through the actual visible Setup",
        "Recheck the complete source wheel and separate driver after native execution",
        "Retain only bounded source and authored native observations",
    ):
        require(names.count(expected) == 1, "The original native caller is missing a required completed stage.")
    files, texts = original.get("files"), original.get("retained_original_text")
    require(type(files) is dict and type(texts) is dict and set(files) == set(texts)
            and len(files) == 36 and "inventory.json" in files,
            "Every original native member must be retained exactly once.")
    decoded, seen, total = {}, set(), 0
    for name, record in files.items():
        safe_member(name)
        require(name.casefold() not in seen and Path(name).suffix.casefold() in
                {".json", ".jsonl", ".txt", ".log"}, "An original native member has an unsafe identity.")
        seen.add(name.casefold())
        require(type(record) is dict and set(record) == {"bytes", "compressed_bytes", "crc32", "sha256"}
                and type(record["bytes"]) is int and 0 <= record["bytes"] <= 32 * 1024**2
                and type(record["compressed_bytes"]) is int and 0 <= record["compressed_bytes"] <= authority["artifact_bytes"]
                and type(record["crc32"]) is str and re.fullmatch("[0-9a-f]{8}", record["crc32"])
                and type(record["sha256"]) is str and re.fullmatch("[0-9a-f]{64}", record["sha256"])
                and type(texts[name]) is str,
                "An original native member record is not exact bounded data.")
        data = texts[name].encode("utf-8")
        total += len(data)
        require(total <= 130 * 1024**2 and len(data) == record["bytes"]
                and sha256(data).hexdigest() == record["sha256"]
                and format(zlib.crc32(data) & 0xffffffff, "08x") == record["crc32"],
                "The original native text bytes, complete hash or CRC differ.")
        decoded[name] = data

    def record(name):
        require(name in decoded, "A required original native record is missing.")
        return json.loads(decoded[name], object_pairs_hook=unique, parse_constant=bad_constant)

    inventory = record("inventory.json")
    require((inventory.get("application_commit"), inventory.get("application_tree")) == (APP, APP_TREE)
            and (inventory.get("driver_application_commit"), inventory.get("driver_application_tree")) ==
                (ORIGINAL_APP, ORIGINAL_TREE)
            and inventory.get("qualification_commit") == authority["qualification_commit"],
            "The native inventory confused target and original driver identities.")
    expected_inventory = {name: {key: row[key] for key in ("bytes", "sha256")}
                          for name, row in files.items() if name != "inventory.json"}
    require(inventory.get("files") == expected_inventory,
            "The native collector's complete file inventory differs from the recovered bytes.")

    report = record("execution/nvda-run.json")
    require(report.get("status") == "PASS"
            and report.get("source_commit") == APP and report.get("source_tree") == APP_TREE
            and report.get("driver_source_commit") == ORIGINAL_APP
            and report.get("driver_source_tree") == ORIGINAL_TREE
            and report.get("qualification_commit") == authority["qualification_commit"]
            and report.get("setup") == retained["current"]["setup"]
            and report.get("input_archive_sha256") == authority["setup_qualification_sha256"]
            and report.get("current_retention_scope") == retained["current"]
            and report.get("successor_admission") == retained["successor_admission"],
            "The actual native result does not bind the current Setup and separately admitted driver.")
    for key in ("native_default_no_and_cancel", "actual_visible_install", "installed_native_identity_and_selftest",
                "installer_nvda_generated_speech", "installer_native_keyboard",
                "owned_nvda_cleanup", "native_uninstall_cleanup"):
        require(report.get(key) == "PASS", "A required actual native result is not PASS.")
    require(not any(key in report for key in ("error", "error_type", "traceback", "cleanup_error"))
            and report.get("authenticode_verified") is False,
            "Do not conceal a native error or relabel signing.")
    for key in ("human_nvda_acceptance", "audio_listening", "physical_keyboard", "braille",
                "windows_shell_or_smartscreen", "installer_network_trace",
                "unprivileged_account_qualification"):
        require(report.get(key) == "NOT_RUN", "Do not extend the actual native qualification scope.")
    require(report.get("speech_scope") == "GENERATED-SPEECH_INTEGRATION"
            and report.get("synthesizer") == helper["WIZARD_SYNTH"]
            and report.get("wizard_ui_language") == "en (only bundled installer language)"
            and report.get("nvda_ui_language") == "uk"
            and report.get("observer", {}).get("git_blob") == helper["WINDOW_OBSERVER_BLOB"],
            "The actual generated-speech observer or language scope differs.")
    synth = report.get("system_test_synth", {})
    require(synth.get("git_blob") == helper["SYSTEM_TEST_SYNTH_BLOB"]
            and synth.get("upstream_commit") == "4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42"
            and synth.get("name") == helper["WIZARD_SYNTH"]
            and synth.get("source_unchanged") is True
            and synth.get("scope") == "GENERATED-SPEECH_INTEGRATION"
            and synth.get("voice_playback") == "NOT_RUN"
            and synth.get("audio_endpoint_required") is False,
            "Use the unchanged upstream test synthesizer with its actual bounded scope.")
    require("wizard/nvda.log" in decoded and "wizard/resonance-speech.jsonl" in decoded,
            "The complete original NVDA log and passive event stream are required.")
    with tempfile.TemporaryDirectory(prefix="resonance-retained-nvda-data-") as temporary:
        events = Path(temporary) / "events.jsonl"
        with events.open("xb") as stream:
            stream.write(decoded["wizard/resonance-speech.jsonl"])
        rows = helper["event_rows"](events)
    helper["verify_observations"](report, decoded["wizard/nvda.log"], rows)
    require(len(report["observations"]) == 16, "All original native observations are required.")
    ready = report.get("nvda_ready", {})
    require(ready.get("nvda_version") == "2026.3.2" and type(ready.get("pid")) is int
            and ready["pid"] > 0
            and helper["synth_preflight"](rows, nvda_pid=ready["pid"]) == report.get("synth_preflight")
            and report.get("synth_preflight"), "The genuine stock index-completion preflight does not rederive.")

    before, after = record("source/result.json"), record("source/after.json")
    historical_raw = decoded.get("source/source140-actual.json")
    require(type(historical_raw) is bytes
            and git_blob(historical_raw) == "c45e921f83c21e22581d25c696414ad5a2adb227"
            and sha256(historical_raw).hexdigest() ==
                "418807de435ed2fd15c1e04042e3f2d35f57869f3b8e15cc3e9a87a564ee3a49",
            "The complete original historical140 receipt changed.")
    historical = record("source/source140-actual.json")
    expected_fresh = (("carr-library/tests/packaging/test_standard_setup_nvda.py", 61),
                      ("carr-library/tests/packaging/test_successor_setup_inputs.py", 4))
    for value, stage in ((before, "BEFORE_ACQUISITION"), (after, "AFTER_NATIVE")):
        require(value.get("schema") == "resonance-current-application-setup-nvda-source-binding/1"
                and value.get("status") == "PASS" and value.get("stage") == stage
                and value.get("application_commit") == APP and value.get("application_tree") == APP_TREE
                and value.get("driver_commit") == ORIGINAL_APP and value.get("driver_tree") == ORIGINAL_TREE
                and value.get("qualification_commit") == authority["qualification_commit"]
                and value.get("qualification_tree") == NATIVE_TREE
                and value.get("build_commit") == BUILD_COMMIT and value.get("build_tree") == BUILD_TREE
                and value.get("exact_normalization_count") == 19
                and value.get("checked_target_sources") == checked_sources
                and len(checked_sources["target_sources"]) == 651
                and len(checked_sources["original_package_sources"]) == 2
                and value.get("contract_blob") == "1d49b650b129946041f3ee7607eb57edf30ab382"
                and value.get("contract_sha256") ==
                    "5baf54793c5f743836a9d055db50c90dd56c48cb67c468baff46e3609d3d7380"
                and type(value.get("source_sha256")) is dict and len(value["source_sha256"]) == 30
                and value.get("source_unchanged") is True
                and value.get("source_before") == value.get("source_after") == value["source_sha256"],
                "The complete current source admission before or after native execution differs.")
        require(value.get("actual_source140") == {
            "receipt_blob": "c45e921f83c21e22581d25c696414ad5a2adb227",
            "receipt_sha256": "418807de435ed2fd15c1e04042e3f2d35f57869f3b8e15cc3e9a87a564ee3a49",
            "run_id": 47335909906, "job_id": 145051089199,
            "qualification_commit": "8fd51cb1f76a170e366843344c2fc571f93f92bb",
            "qualification_tree": "d0fb32d792efcc5e7f1ee32f79af983df854d2bc",
            "application_commit": "48f08eea2b57d42e83d45493fda24c9df9db3898",
            "application_tree": "9cc9e4fdd5bf4fc45bc0c988042891531b76edeb",
            "status": "PRESERVED_ORIGINAL_PASS", "full_contracts": 140, "rerun": False,
            "historical_checked_sources": historical["checked_sources"]}
            and value.get("normalized_historical_source") == historical["source_before"]
            and value.get("reused_unchanged_source75") == {
                "status": "PRESERVED_ORIGINAL_PASS", "contracts": 75,
                "modules": historical["modules"][1:-1], "rerun": False},
            "Historical140 and unchanged75 cannot be relabelled as current execution.")
        fresh = value.get("fresh_source65")
        require(type(fresh) is dict and fresh.get("status") == "PASS"
                and fresh.get("contracts") == 65 and type(fresh.get("modules")) is list
                and len(fresh["modules"]) == 2,
                "The complete current65 result is required.")
        for row, (module, count) in zip(fresh["modules"], expected_fresh):
            require(row.get("module") == module and row.get("run") == count
                    and all(row.get(key) == 0 for key in
                        ("failed", "errors", "skipped", "expected_failures", "unexpected_successes", "returncode")),
                    "A current source module did not pass every original contract.")
            name = "source/" + PurePosixPath(module).stem + ".log"
            require(name in decoded and type(row.get("complete_output")) is str
                    and decoded[name] == row["complete_output"].encode("utf-8")
                    and sha256(decoded[name]).hexdigest() == row.get("log_sha256"),
                    "The complete original current65 module output changed.")
    for key in ("source_sha256", "checked_target_sources", "current_target_sources_sha256",
                "fresh_source65", "actual_source140", "reused_unchanged_source75",
                "exact_normalization_count", "normalized_historical_source",
                "contract_sha256", "contract_blob"):
        require(before.get(key) == after.get(key),
                "The current source, historical proof or input authority changed after native execution.")
    return {"files": decoded, "inventory": expected_inventory, "report": report,
            "source_before": before, "source_after": after, "event_count": len(rows),
            "observations_rederived": 16, "original_bytes_rederived": total}


def verified_inputs(args, admitted, receipt, observation, reader, publisher):
    require(receipt.get("schema") == 1 and receipt.get("status") == "PASS"
            and receipt.get("repository") == REPOSITORY and receipt.get("application_commit") == APP
            and receipt.get("application_tree") == APP_TREE
            and receipt.get("qualification_commit") == args.qualification_commit
            and receipt.get("release") == admitted["release"]
            and receipt.get("purpose") == "successor-setup-native-finalization"
            and receipt.get("selected_asset_count") == 5 and receipt.get("original_contract_asset_count") == 2
            and receipt.get("anonymous_draft_asset_denial") == "PASS"
            and receipt.get("setup_execution") == "NOT_RUN"
            and receipt.get("source_pinned_extra_assets") == reader["EXTRA_ASSETS"]
            and type(receipt.get("inputs")) is dict
            and set(receipt["inputs"]) == set(admitted["files"]),
            "The exact current private-five materialization receipt differs.")
    before = reader["source_records"](args.qualification_root, args.qualification_commit)
    require(observation.get("schema") == "resonance-successor-setup-finalization-input-observation/1"
            and observation.get("status") == "PASS_EXACT_PRIVATE_SETUP_FINALIZATION_INPUTS_WITH_SERVER_WAIT"
            and observation.get("application_commit") == APP and observation.get("application_tree") == APP_TREE
            and observation.get("qualification_commit") == args.qualification_commit
            and observation.get("publisher_class_restored") is True
            and observation.get("source_before") == observation.get("source_after") == before
            and observation.get("contract_sha256") == receipt.get("contract_sha256")
            and observation.get("active_transfer_seconds") == 900
            and observation.get("response_bodies_retained") is False,
            "The actual guarded private-five source, wait scope or restoration differs.")
    root = ordinary(args.inputs_dir, directory=True).resolve(strict=True)
    paths, hashes = {}, {}
    for key, expected in admitted["files"].items():
        row = receipt["inputs"][key]
        require(type(row) is dict and set(row) == {"path", "id", "name", "bytes", "sha256"}
                and {name: row[name] for name in ("id", "name", "bytes", "sha256")} ==
                    {name: expected[name] for name in ("id", "name", "bytes", "sha256")},
                "An acquired owner asset differs from its immutable authority.")
        path = ordinary(row["path"]).resolve(strict=True)
        require(path.parent == root and path.name == expected["name"],
                "An acquired owner asset escaped its new input directory.")
        digest, count, _ = publisher["hash_file"](path)
        require((digest, count) == (expected["sha256"], expected["bytes"]),
                "An original private asset changed before finalization.")
        paths[key], hashes[key] = path, {"bytes": count, "sha256": digest}
    require(len(paths) == 5 and len({str(path).casefold() for path in paths.values()}) == 5,
            "All five original assets must be distinct.")
    return paths, hashes

def finalize(args):
    require(sys.flags.isolated and sys.dont_write_bytecode, "Use isolated, bytecode-free finalization.")
    require(not os.environ.get("GH_TOKEN") and not os.environ.get("GITHUB_TOKEN"),
            "The data-only finalizer must not inherit API credentials.")
    root, before, git = source_records(args)
    committed = lambda relative: git("show", args.qualification_commit + ":" + safe_member(relative))
    def load(relative):
        return runpy.run_path(str(root / relative), run_name="_retained_finalizer_data_api")
    helper = load("carr-library/scripts/windows_setup_nvda_smoke.py")
    shared = load("carr-library/scripts/qualify_setup_nvda_installed_identity.py")
    legacy = load("carr-library/scripts/rebuild_standard_setup_progress.py")
    reader = load("carr-library/scripts/read_successor_setup_finalization_inputs.py")
    materializer = load("carr-library/scripts/read_successor_setup_owner_assets.py")
    publisher = load("carr-library/scripts/publish_owner_draft.py")
    require((helper["TARGET_APP"], helper["TARGET_TREE"], helper["APP_COMMIT"], helper["APP_TREE"]) ==
            (APP, APP_TREE, ORIGINAL_APP, ORIGINAL_TREE), "The actual NVDA admission source identity differs.")
    shared["source_identity"](args)
    successor, checked = helper["successor_tools"](args, shared)
    old_retention_path = args.source_root / "scripts/retain_standard_setup.py"
    old_retention = shared["committed"](args.source_root.parent, ORIGINAL_APP,
                                        "carr-library/scripts/retain_standard_setup.py")
    require(git_blob(old_retention) == "6b47aa300106252ddb693b04cd9560151d440c9e",
            "The original historical validator changed.")
    retention = runpy.run_path(str(old_retention_path), run_name="_finalizer_original_retention")
    contract_raw = read_data(root / materializer["CONTRACT"], 65536)
    admitted, contract_hash = reader["finalization_contract"](
        SimpleNamespace(contract=materializer["contract"]), contract_raw)
    receipt = decoded(read_data(args.inputs_receipt, 1024**2))
    observation = decoded(read_data(args.inputs_observation, 8 * 1024**2))
    require(receipt.get("contract_sha256") == contract_hash, "The private input contract changed.")
    inputs, initial_hashes = verified_inputs(args, admitted, receipt, observation, reader, publisher)
    native_args = SimpleNamespace(**vars(args),
        setup=inputs["setup"], setup_sha256=initial_hashes["setup"]["sha256"],
        setup_bytes=initial_hashes["setup"]["bytes"], qualification=inputs["qualification"],
        qualification_sha256=initial_hashes["qualification"]["sha256"],
        qualification_bytes=initial_hashes["qualification"]["bytes"])
    retained = helper["successor_retained_inputs"](native_args, retention, successor, checked)
    require(retained["current"]["source_wheel"]["wheel_sha256"] == WHEEL["sha256"]
            and retained["current"]["corresponding_sources"] ==
                {"name": inputs["sources"].name, **initial_hashes["sources"],
                 "members": retained["current"]["corresponding_sources"]["members"]},
            "The exact accepted Windows wheel or immutable Sources capsule differs.")
    index_raw = read_data(root / NATIVE_INDEX, 65536)
    index = decoded(index_raw)
    native_raw, chunk_files = reassemble_native(root, index, committed)
    authority = {
        "report_bytes": index["whole_bytes"], "report_sha256": index["whole_sha256"],
        "report_git_identity": index["whole_git_identity"],
        "run_id": 47420155399, "job_id": 145346249362, "attempt": 1,
        "qualification_commit": NATIVE_COMMIT, "artifact_id": 15890305305,
        "artifact_bytes": 444720,
        "artifact_sha256": "ef4b78582df4dc76acef50ea8279160f750f9c3feb4e3adecb28524c64c7094e",
        "setup_qualification_sha256": initial_hashes["qualification"]["sha256"],
    }
    native = native_evidence(native_raw, authority, helper, retained, checked)
    acceptance_raw = read_data(root / ACCEPTANCE, 1024**2)
    acceptance = validate_acceptance(decoded(acceptance_raw))
    accepted_files = acceptance_files(root, acceptance, committed)
    final_guides = guides(read_data(root / GUIDE, 65536), acceptance["owner"]["url"], retained["current"]["setup"])
    artifact_root = ordinary(args.artifact_dir, directory=True).resolve(strict=True)
    output = ordinary(args.output, new=True)
    output = output.parent.resolve(strict=True) / output.name
    require(output.is_relative_to(artifact_root) and not output.is_relative_to(root)
            and not output.is_relative_to(args.source_root.resolve(strict=True))
            and not output.is_relative_to(args.successor_root.resolve(strict=True))
            and not output.is_relative_to(args.inputs_dir.resolve(strict=True))
            and all(path.is_relative_to(artifact_root) for path in inputs.values()),
            "Final output and original inputs must stay in the separate owned artifact directory.")
    output.mkdir()
    members = {}
    def add(name, raw):
        safe_member(name)
        require(name not in members and name.casefold() not in {item.casefold() for item in members},
                "A final qualification evidence path is duplicated.")
        path = output / "evidence" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        write_new(path, raw)
        members[name] = path

    members["original-build/" + inputs["qualification"].name] = inputs["qualification"]
    members["original-guides/START_SETUP_UK.txt"] = inputs["guide_uk"]
    members["original-guides/START_SETUP_EN.txt"] = inputs["guide_en"]
    add("native-recovery/index.json", index_raw)
    for relative, raw in chunk_files.items():
        add("native-recovery/" + Path(relative).name, raw)
    for name, raw in native["files"].items():
        add("native/" + name, raw)
    add("translation/acceptance.json", acceptance_raw)
    for name, raw in accepted_files.items():
        add("translation/" + name + ".json", raw)
    add("current-build-admission.json", encoded(retained))
    add("final-inputs/materialization.json", read_data(args.inputs_receipt, 1024**2))
    add("final-inputs/requests.json", read_data(args.inputs_observation, 8 * 1024**2))
    for relative in before:
        add("finalizer-source/" + relative, committed(relative))
    source_after = source_records(args)[1]
    require(source_after == before, "Finalizer sources changed during data admission.")
    replay = {
        "schema": "resonance-current-native16-retained-replay/1", "status": "PASS",
        "application_commit": APP, "application_tree": APP_TREE,
        "driver_commit": ORIGINAL_APP, "driver_tree": ORIGINAL_TREE,
        "actual_native_qualification_commit": NATIVE_COMMIT, "actual_native_qualification_tree": NATIVE_TREE,
        "actual_run": 47420155399, "actual_job": 145346249362,
        "original36_index_git_blob": NATIVE_INDEX_BLOB,
        "original36_whole_sha256": index["whole_sha256"], "original_file_count": len(native["files"]),
        "original_bytes_rederived": native["original_bytes_rederived"],
        "passive_event_count": native["event_count"], "observations_rederived": 16,
        "startup_real_index_preflight_rederived": True,
        "source140": native["source_before"]["actual_source140"],
        "current_source65": native["source_before"]["fresh_source65"],
        "unchanged_historical75": native["source_before"]["reused_unchanged_source75"],
        "current_visible_install": "PASS", "installed_native_identity_and_selftest": "PASS",
        "owned_nvda_cleanup": "PASS", "native_uninstall_cleanup": "PASS",
        "new_native_execution": "NOT_RUN", "speech_scope": "GENERATED-SPEECH_INTEGRATION",
        "source_before": before, "source_after": source_after,
    }
    add("current-native-replay.json", encoded(replay))
    guide_paths = {}
    for name, raw in final_guides.items():
        path = output / name
        write_new(path, raw)
        guide_paths[name] = path
        members["final-guides/" + name] = path
    evidence_meta = {name: legacy["hashed"](path, 32 * 1024**2) for name, path in members.items()}
    require(sum(row["bytes"] for row in evidence_meta.values()) <= 128 * 1024**2,
            "Complete final qualification evidence exceeds its fixed bound.")
    final_receipt = {
        "schema": "resonance-final-owner-setup-qualification/1",
        "status": "PASS_CURRENT_NATIVE16_AND_ACCEPTED_TRANSLATION",
        "source_commit": APP, "source_tree": APP_TREE,
        "finalizer_commit": args.qualification_commit,
        "driver_source_commit": ORIGINAL_APP, "driver_source_tree": ORIGINAL_TREE,
        "build_commit": BUILD_COMMIT, "build_tree": BUILD_TREE,
        "native_commit": NATIVE_COMMIT, "native_tree": NATIVE_TREE,
        "original_private_release": admitted["release"],
        "original_private_assets": admitted["files"],
        "setup": retained["current"]["setup"],
        "corresponding_sources": retained["current"]["corresponding_sources"],
        "setup_bytes_changed": False, "corresponding_sources_bytes_changed": False,
        "current_native_lifecycle": "PRESERVED_ACTUAL_PASS",
        "current_visible_nvda": replay,
        "current_translation_acceptance": acceptance,
        "original_full_application": retained["current"]["original_full_application"],
        "historical_acceptance_relabelled": False,
        "original_build_qualification": {"name": inputs["qualification"].name, **initial_hashes["qualification"]},
        "original_pending_guides": "PRESERVED_BYTE_EXACT_UNDER_ORIGINAL_GUIDES",
        "release_status": "unsigned-private-owner-package",
        "authenticode_verified": False, "installer_nvda_verified": True,
        "nvda_scope": "GENERATED-SPEECH_INTEGRATION_WITH_UNCHANGED_UPSTREAM_SYSTEM_TEST_SYNTH",
        "human_nvda_acceptance": "NOT_RUN", "audio_listening": "NOT_RUN",
        "physical_keyboard": "NOT_RUN", "braille": "NOT_RUN",
        "windows_shell_or_smartscreen": "NOT_RUN", "installer_native_network_trace": "NOT_RUN",
        "unprivileged_account_qualification": "NOT_RUN",
        "new_model_execution": "NOT_RUN", "new_native_execution": "NOT_RUN",
        "evidence": evidence_meta,
    }
    final_receipt_path = output / "setup-owner-final-qualification.json"
    write_new(final_receipt_path, encoded(final_receipt))
    final_zip = output / ("ResonanceSetup-Qualification-" + APP[:12] + ".zip")
    legacy["pack_checked"](final_zip, {"setup-owner-final-qualification.json": final_receipt_path, **members},
                           128 * 1024**2)
    require(verified_inputs(args, admitted, receipt, observation, reader, publisher)[1] == initial_hashes,
            "Original private assets changed during final archival.")
    require(source_records(args)[1] == before, "Finalizer source changed after archival.")
    final_assets = [(retained["current"]["setup"]["name"], inputs["setup"]),
                    (final_zip.name, final_zip),
                    (inputs["sources"].name, inputs["sources"]),
                    *guide_paths.items()]
    rows = []
    for name, path in final_assets:
        require(path.is_relative_to(artifact_root), "A final owner asset escaped its root.")
        rows.append({"name": name, "file": path.relative_to(artifact_root).as_posix(),
                     **legacy["hashed"](path)})
    manifest_path = output / "owner-files.json"
    write_new(manifest_path, encoded({"schema": 1, "application_commit": APP, "files": rows}))
    require(len(publisher["read_manifest"](artifact_root, manifest_path, APP)) == 5,
            "The unchanged stock publisher must admit exactly five final assets.")
    return {"schema": "resonance-final-owner-setup-finalization/1", "status": "PASS_DATA_ONLY_FINALIZATION",
        "source_commit": APP, "source_tree": APP_TREE, "finalizer_commit": args.qualification_commit,
        "original_private_release": admitted["release"], "owner_manifest": str(manifest_path),
        "owner_assets": rows, "current_native16": replay, "translation_authority": acceptance,
        "setup_bytes_changed": False, "corresponding_sources_bytes_changed": False,
        "new_native_execution": "NOT_RUN", "new_model_execution": "NOT_RUN",
        "private_publication": "NOT_RUN_BY_FINALIZER"}

def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for option in ("qualification-root", "source-root", "successor-root", "inputs-dir",
                   "inputs-receipt", "inputs-observation", "artifact-dir", "output", "report"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--qualification-commit", required=True)
    args = parser.parse_args()
    result = finalize(args)
    write_new(args.report, encoded(result))
    print(json.dumps({"status": result["status"], "application_commit": APP,
                      "original_native16_rederived": 16, "owner_assets": 5,
                      "new_native_execution": "NOT_RUN", "private_publication": "NOT_RUN"}, sort_keys=True))

if __name__ == "__main__":
    main()
