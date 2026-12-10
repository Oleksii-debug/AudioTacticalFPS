"""Verify the original owner handoff bytes and optionally flatten unchanged payloads."""
import argparse
import base64
import csv
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import zipfile


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_names(names):
    require(len(names) == len(set(names)), "Duplicate archive member")
    require(len(names) == len({n.casefold() for n in names}), "Case-colliding archive member")
    for name in names:
        p = PurePosixPath(name)
        require(not p.is_absolute() and ".." not in p.parts and "\\" not in name,
                "Unsafe archive member: " + name)


def run(args):
    raw = args.archive.read_bytes()
    require(len(raw) == args.bytes, "Original artifact size differs")
    require(sha256(raw) == args.sha256, "Original artifact digest differs")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        validate_names(archive.namelist())
        require(archive.testzip() is None, "Original artifact CRC failure")
        package = {
            name.removeprefix("owner-package/"): archive.read(name)
            for name in archive.namelist() if name.startswith("owner-package/")
        }
        require(package and all("/" not in name for name in package), "Unexpected handoff hierarchy")
        external = set(archive.namelist()) - {"owner-package/" + n for n in package}
        require(external == {"bootstrap-results/bootstrap-qualification.json"},
                "Unexpected original artifact payload")
        qualification = json.loads(archive.read("bootstrap-results/bootstrap-qualification.json"))
    recipe = json.loads(package["owner-bootstrap.json"])
    binding = json.loads(package["core-installation-binding.json"])
    windows = json.loads(package["windows-qualification.json"])
    require(recipe["schema"] == 2 and qualification["schema"] == 1, "Unsupported recipe schema")
    require(recipe["source_commit"] == args.application, "Application source mismatch")
    require(recipe["bootstrap_source_commit"] == args.controller, "Controller source mismatch")
    require(qualification["application_source_commit"] == args.application, "Qualified application mismatch")
    require(qualification["bootstrap_source_commit"] == args.controller, "Qualified controller mismatch")
    require(qualification["qualification_run"] == args.run, "Application run mismatch")
    require(qualification["status"] == "PASS", "Bootstrap qualification is not PASS")
    for name in ("owner_cmd", "installed_launchers", "installed_desktop", "persistent_native_audio",
                 "unchanged_handoff", "ukrainian_voice_registration", "three_speaker_synthesis",
                 "windows_bootstrap_source", "declined_cmd_consent", "start_menu_shortcut",
                 "exact_piper_crt", "outer_semantic_launcher", "installed_semantic_suite"):
        require(qualification[name] == "PASS", "Missing required bootstrap result: " + name)
    require(qualification["prior_voice_profile"] == "PRESERVED_UNCHANGED", "Existing voice profile changed")
    require(qualification["third_party_handoff"] == "NONE", "Unexpected third-party handoff")
    require(recipe["third_party_payloads"] == "OWNER_LOCAL_DOWNLOAD_ONLY", "Unexpected payload policy")
    require(recipe["signed_release"] == "NOT_CLAIMED", "Unexpected signing assertion")
    require(set(qualification["handoff_files"]) == set(package), "Incomplete original handoff inventory")
    for name, item in qualification["handoff_files"].items():
        require(len(package[name]) == item["bytes"] and sha256(package[name]) == item["sha256"],
                "Qualified handoff inventory mismatch: " + name)
    require(set(recipe["files"]) | {"owner-bootstrap.json", "SetupResonance.cmd"} == set(package),
            "Incomplete recipe inventory")
    for name, item in recipe["files"].items():
        require(len(package[name]) == item["bytes"] and sha256(package[name]) == item["sha256"],
                "Recipe inventory mismatch: " + name)
    recipe_hash = sha256(package["owner-bootstrap.json"])
    require(recipe_hash == qualification["recipe_sha256"], "Recipe digest not qualified")
    require(recipe_hash in package["SetupResonance.cmd"].decode("utf-8-sig"), "CMD recipe binding differs")
    for doc in (binding, windows):
        require(doc["status"] == "PASS" and doc["source_commit"] == args.application,
                "Installation source/result differs")
    for key, name in (("core_manifest_sha256", "core-bundle-manifest.json"),
                      ("local_manifest_sha256", "local-bundle-manifest.json")):
        require(recipe[key] == binding[key] == qualification[key] == sha256(package[name]),
                "Installation manifest binding differs: " + name)
    require(binding["windows_qualification_sha256"] == sha256(package["windows-qualification.json"]),
            "Windows qualification digest differs")
    require(binding["native_manifest_sha256"] == sha256(package["native-runtime-manifest.json"]),
            "Native runtime manifest digest differs")
    wheel_bytes = package[recipe["application_wheel"]]
    with zipfile.ZipFile(io.BytesIO(wheel_bytes)) as wheel:
        validate_names(wheel.namelist())
        require(wheel.testzip() is None, "Wheel CRC failure")
        records = [name for name in wheel.namelist() if name.endswith(".dist-info/RECORD")]
        require(len(records) == 1, "Wheel RECORD is not unique")
        rows = list(csv.reader(io.StringIO(wheel.read(records[0]).decode("utf-8"))))
        require({row[0] for row in rows} == set(wheel.namelist()), "Wheel RECORD inventory differs")
        hashes = 0
        for name, digest, size in rows:
            content = wheel.read(name)
            if name == records[0]:
                require(digest == size == "", "RECORD self entry differs")
                continue
            require(digest.startswith("sha256=") and int(size) == len(content), "Wheel RECORD metadata differs")
            calculated = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).decode().rstrip("=")
            require(digest == "sha256=" + calculated, "Wheel RECORD digest differs: " + name)
            hashes += 1
    result = {
        "status": "PASS", "original_artifact": {"bytes": len(raw), "sha256": sha256(raw)},
        "application_source_commit": args.application, "bootstrap_source_commit": args.controller,
        "application_qualification_run": args.run, "zip_members": len(package) + 1,
        "handoff_inventory_hashes": len(package), "recipe_inventory_hashes": len(recipe["files"]),
        "wheel_record_hashes": hashes, "wheel_sha256": sha256(wheel_bytes),
        "recipe_sha256": recipe_hash, "cmd_recipe_binding": "PASS",
        "physical_listening": qualification["physical_listening"], "signed_release": recipe["signed_release"],
        "qualification_kind": "independent verification of original artifact bytes; not a new Windows run",
    }
    if args.flat:
        with zipfile.ZipFile(args.flat, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as output:
            for name in sorted(package):
                info = zipfile.ZipInfo(name, date_time=(2026, 12, 10, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                output.writestr(info, package[name])
        with zipfile.ZipFile(args.flat) as output:
            require(output.testzip() is None and set(output.namelist()) == set(package), "Flat handoff inventory differs")
            require(all(output.read(name) == content for name, content in package.items()), "Flattening changed payload bytes")
        flattened = args.flat.read_bytes()
        result["flat_delivery"] = {"name": args.flat.name, "bytes": len(flattened), "sha256": sha256(flattened),
                                   "unchanged_payload_files": len(package)}
    if args.receipt:
        args.receipt.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    parser.add_argument("--bytes", type=int, required=True)
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--application", required=True)
    parser.add_argument("--controller", required=True)
    parser.add_argument("--run", type=int, required=True)
    parser.add_argument("--flat", type=Path)
    parser.add_argument("--receipt", type=Path)
    run(parser.parse_args())
