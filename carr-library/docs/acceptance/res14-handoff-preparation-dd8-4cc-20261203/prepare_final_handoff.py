"""Validate the actual qualified owner artifact and flatten its unchanged payload.

This delivery helper never creates or substitutes qualification evidence. It
requires the original completed-success run and artifact metadata saved from
GitHub, plus the actual Windows-produced receipt inside the downloaded ZIP.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import stat
import zipfile

APP = "dd8a0e0cb69b77332df775fb854232e89c971c67"
TREE = "b4f4193c48ca139a1ac6a7812dc67226df32ad97"
BOOTSTRAP = "4cc3e6eb2d28863608d5b5506af6020dd3fea0a5"
APPLICATION_RUN = 47107258303
BOOTSTRAP_RUN = 47112730008
REPOSITORY = "Oleksii-debug/AudioTacticalFPS"
ARTIFACT = f"resonance-owner-setup-{BOOTSTRAP}-app-{APP}"
PASS_KEYS = (
    "owner_cmd", "installed_launchers", "installed_desktop",
    "persistent_native_audio", "unchanged_handoff", "ukrainian_voice_registration",
    "three_speaker_synthesis", "windows_bootstrap_source", "declined_cmd_consent",
    "start_menu_shortcut", "exact_piper_crt", "outer_semantic_launcher",
    "installed_semantic_suite",
)
SOURCE_BLOBS = {
    "setup_owner.py": "cbce292e771182f4411ab4eca752716c2a111d86",
    "SetupResonance.cmd.in": "efa845f90d0748a07d1e8a26eed4ead0294a3346",
    "OWNER_SETUP.txt": "81ff622824e9e405ff84c3265926ebb950048b04",
    "owner-bootstrap-tools.json": "d1fa9bb15f0579579c28849f277c809a2bcfa088",
}
PROOFS = {
    "core-bundle-manifest.json", "local-bundle-manifest.json",
    "native-runtime-manifest.json", "windows-qualification.json",
    "core-installation-binding.json",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def document(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, f"Duplicate JSON key: {key}")
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=unique)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact", required=True, type=Path)
    parser.add_argument("--provenance", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args()
    require(not args.output.exists() and not args.receipt.exists(), "Fresh outputs required")
    provenance = document(args.provenance.read_bytes())
    for key, run_id, head, path in (
        ("application_run", APPLICATION_RUN, APP, ".github/workflows/res14-owner-local-package.yml"),
        ("bootstrap_run", BOOTSTRAP_RUN, BOOTSTRAP, ".github/workflows/res14-owner-bootstrap.yml"),
    ):
        run = provenance[key]
        require(run["id"] == run_id and run["head_sha"] == head and run["path"] == path,
                f"Wrong {key} identity")
        require(run["repository"]["full_name"] == REPOSITORY, "Wrong repository")
        require(run["status"] == "completed" and run["conclusion"] == "success",
                f"{key} has not succeeded")
    artifact = provenance["artifact"]
    require(artifact["name"] == ARTIFACT and artifact["expired"] is False, "Wrong artifact")
    require(artifact["workflow_run"]["id"] == BOOTSTRAP_RUN, "Wrong artifact run")
    require(artifact["workflow_run"]["head_sha"] == BOOTSTRAP, "Wrong artifact head")
    raw_archive = args.artifact.read_bytes()
    require(0 < len(raw_archive) <= 128 * 1024 * 1024, "Unexpected artifact size")
    archive_sha = sha(raw_archive)
    if artifact.get("digest"):
        require(artifact["digest"] == "sha256:" + archive_sha, "Artifact digest mismatch")
    payload = {}
    receipt_raw = None
    names = set()
    with zipfile.ZipFile(args.artifact) as archive:
        entries = archive.infolist()
        require(len(entries) <= 15, "Unexpected archive inventory")
        require(sum(entry.file_size for entry in entries) <= 128 * 1024 * 1024,
                "Unexpected expanded size")
        for entry in entries:
            name = entry.filename
            require(entry.orig_filename == name and "\\" not in name and "\0" not in name,
                    "Unsafe archive name")
            require(name.casefold() not in names, "Duplicate archive name")
            names.add(name.casefold())
            if entry.is_dir():
                require(name in ("owner-package/", "bootstrap-results/"), "Unexpected directory")
                continue
            require(not entry.flag_bits & 1, "Encrypted archive member")
            require(stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG),
                    "Non-ordinary archive member")
            parts = PurePosixPath(name).parts
            require(len(parts) == 2 and parts[1] not in (".", ".."), "Unsafe member path")
            raw = archive.read(entry)
            if parts[0] == "owner-package":
                payload[parts[1]] = raw
            else:
                require(name == "bootstrap-results/bootstrap-qualification.json", "Unexpected member")
                receipt_raw = raw
    require(receipt_raw is not None, "Missing Windows qualification receipt")
    receipt = document(receipt_raw)
    require(type(receipt.get("schema")) is int and receipt["schema"] == 1, "Wrong receipt schema")
    require(receipt.get("status") == "PASS", "Owner qualification failed")
    for key in PASS_KEYS:
        require(receipt.get(key) == "PASS", f"Missing actual Windows gate: {key}")
    for key, expected in {
        "bootstrap_source_commit": BOOTSTRAP, "application_source_commit": APP,
        "qualification_run": APPLICATION_RUN, "prior_voice_profile": "PRESERVED_UNCHANGED",
        "third_party_handoff": "NONE", "physical_listening": "NOT_RUN",
        "signed_release": "NOT_CLAIMED",
    }.items():
        require(receipt.get(key) == expected, f"Wrong receipt field: {key}")
    recipe = document(payload["owner-bootstrap.json"])
    require(recipe["source_commit"] == APP and recipe["source_tree"] == TREE
            and recipe["bootstrap_source_commit"] == BOOTSTRAP, "Wrong recipe identities")
    require(recipe["repository"] == "https://github.com/" + REPOSITORY + ".git",
            "Wrong recipe repository")
    wheel = recipe["application_wheel"]
    require(re.fullmatch(r"universal_research_library-[A-Za-z0-9_.+-]+-py3-none-any\.whl", wheel),
            "Unexpected application wheel name")
    captured = set(SOURCE_BLOBS) | PROOFS | {wheel}
    require(set(recipe["files"]) == captured, "Wrong recipe inventory")
    require(set(payload) == captured | {"owner-bootstrap.json", "SetupResonance.cmd"},
            "Wrong handoff inventory")
    hashes = {name: {"bytes": len(raw), "sha256": sha(raw)} for name, raw in payload.items()}
    require(receipt["handoff_files"] == hashes, "Windows-tested handoff bytes differ")
    require(recipe["files"] == {name: hashes[name] for name in captured}, "Recipe bytes differ")
    for name, blob in SOURCE_BLOBS.items():
        raw = payload[name]
        actual = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        require(actual == blob, f"Bootstrap source changed: {name}")
    recipe_sha = sha(payload["owner-bootstrap.json"])
    require(receipt["recipe_sha256"] == recipe_sha, "Recipe hash mismatch")
    for field, name in (("core_manifest_sha256", "core-bundle-manifest.json"),
                        ("local_manifest_sha256", "local-bundle-manifest.json")):
        require(receipt[field] == recipe[field] == sha(payload[name]), "Manifest hash mismatch")
    template = payload["SetupResonance.cmd.in"]
    require(template.count(b"__RECIPE_SHA256__") == 1, "Wrong launcher template")
    require(template.replace(b"__RECIPE_SHA256__", recipe_sha.encode()) == payload["SetupResonance.cmd"],
            "Launcher differs from qualified recipe")
    with zipfile.ZipFile(args.output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as target:
        for name in sorted(payload):
            target.writestr(name, payload[name])
    with zipfile.ZipFile(args.output) as result:
        require(set(result.namelist()) == set(payload), "Delivery inventory mismatch")
        require(all(result.read(name) == raw for name, raw in payload.items()), "Delivery bytes mismatch")
    report = dict(schema=1, status="PASS", application_source_commit=APP,
                  bootstrap_source_commit=BOOTSTRAP, artifact_id=artifact["id"],
                  original_artifact_sha256=archive_sha, delivery_sha256=sha(args.output.read_bytes()),
                  delivery_bytes=args.output.stat().st_size, handoff_files=hashes,
                  qualification=receipt, changes="Only removed the owner-package directory prefix")
    with args.receipt.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps({key: report[key] for key in ("status", "artifact_id", "delivery_sha256", "delivery_bytes")}))


if __name__ == "__main__":
    main()
