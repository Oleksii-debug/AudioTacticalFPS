"""Build a manifest-ready NeMo companion from the exact admitted QA assets.

Data-only source-bound preparation. No asset acquisition, native model process,
registration, artifact publication, or installed-application claim occurs here.
The original QA pack is read-only; the consumer receives a fresh moved ZIP copy.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import zipfile

SCHEMA = "resonance-nemo-owner-pack/1"
APP_COMMIT = "52d8e377992ac68c86cf598cdc3f69d15e66c726"
APP_TREE = "c9abece6d9dd8a49a3280aff2ab9ad623427b492"
MODEL_FILE = "model/Nemotron-3-Diarization.q8_0.gguf"
MODEL_PIN = {"bytes": 107012128, "sha256": "08456d9e22cd9a323c0364d98375f3746d6e68507ebb705cd46438c534c7a3a1"}
RUNTIME_PIN = {"bytes": 8704456, "sha256": "18b422adc6866fcc0778c6505a5ea0bd5d4e10e4916cde6b8687b63ac25ae3c8"}
CARD_FILE = "licenses/model-card.md"
CARD_PIN = {"bytes": 43239, "sha256": "5fe88ca4020d2ee134f806a0a02c52c19855b73047bc2e6f25b9171e1abeebfd"}
LICENSE_FILE = "licenses/OpenMDW-1.1.txt"
LICENSE_PIN = {"bytes": 2619, "sha256": "2ab44b68365473c112f5092211a38f231cb23e50de68b75a13369adbd76a74df"}
PREPARER = "carr-library/packaging/prepare_nemo_diarization.py"
NATIVE = "carr-library/scripts/qualification/res07/native_diarization_probe.py"
SOURCE_PINS = {
    PREPARER: "51d5513449150122b776e821a1280ea28fcf7681",
    NATIVE: "fea0a8354f881c96510dd3f14ef1973eaee27b9e",
    "carr-library/scripts/qualification/res07/rttm_observation.py": "ed3e7ed109417df5fe0a21c7ce63bd6d3d4987e6",
    "carr-library/scripts/qualification/res07/score_observation.py": "6def34797c7170dc2b1eb417d7d0a3324483d35a",
    "carr-library/scripts/qualification/res07/score_pcm_observation.py": "2f173b6947fdfe42064b0c619a482717d079c701",
    "carr-library/scripts/qualification/res07/verify_pcm_observation.py": "2bf5c656ed78f7e8f0307d7622619d69600c6aa8",
}
MAX_BYTES = 512 * 1024 * 1024
MAX_FILES = 1500
MAX_ENTRIES = 3000
MAX_JSON = 1024 * 1024
SECONDS = 600

def require(value, message):
    if not value:
        raise ValueError(message)


def unique(items):
    result = {}
    for key, value in items:
        require(key not in result, "Duplicate JSON field.")
        result[key] = value
    return result


def decode(raw):
    require(len(raw) <= MAX_JSON, "Metadata exceeds its byte limit.")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def encoded(value):
    raw = (json.dumps(value, ensure_ascii=False, sort_keys=True,
                      indent=2, allow_nan=False) + "\n").encode("utf-8")
    require(len(raw) <= MAX_JSON, "Metadata exceeds its byte limit.")
    return raw


def relative(value):
    require(type(value) is str and 0 < len(value) <= 1024
            and not any(ch in value for ch in "\\:\x00"), "Unsafe pack member.")
    path = PurePosixPath(value)
    require(not path.is_absolute() and str(path) == value
            and all(part not in ("", ".", "..") and not part.endswith((" ", "."))
                    and part.split(".")[0].upper() not in
                    {"CON", "PRN", "AUX", "NUL", *("COM" + str(i) for i in range(1, 10)),
                     *("LPT" + str(i) for i in range(1, 10))}
                    for part in value.split("/")), "Unsafe Windows pack member.")
    return path


def local(value, *, exists=True):
    path = Path(value).absolute()
    require(not str(path).startswith(("\\\\", "//")) and ".." not in path.parts,
            "Use an ordinary absolute local path.")
    for parent in (path, *path.parents):
        try:
            info = parent.lstat()
        except FileNotFoundError:
            continue
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Linked or reparse paths are not accepted.")
    require(not exists or path.exists(), "The selected input is missing.")
    return path


def identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def ordinary(path):
    info = local(path).lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
            "Expected an ordinary single-link file.")
    return info


def bound_file(path, *, target=None, deadline=None):
    before = ordinary(path)
    checksum, size = hashlib.sha256(), 0
    with Path(path).open("rb") as incoming:
        require(identity(os.fstat(incoming.fileno())) == identity(before), "Input changed before reading.")
        while block := incoming.read(1024 * 1024):
            require(deadline is None or time.monotonic() < deadline, "The pack operation exceeded its deadline.")
            size += len(block)
            require(size <= before.st_size and size <= MAX_BYTES, "An input grew or exceeded its byte budget.")
            checksum.update(block)
            if target is not None:
                target.write(block)
        require(identity(os.fstat(incoming.fileno())) == identity(before)
                and identity(ordinary(path)) == identity(before)
                and size == before.st_size, "An input changed while reading.")
    return {"bytes": size, "sha256": checksum.hexdigest()}


def tree(root):
    root = local(root)
    require(root.is_dir(), "The selected pack root is not a directory.")
    pending, result, folded, entries, total = [root], {}, set(), 0, 0
    while pending:
        directory = local(pending.pop())
        with os.scandir(directory) as children:
            for entry in children:
                entries += 1
                require(entries <= MAX_ENTRIES, "Too many pack entries.")
                path = Path(entry.path)
                name = path.relative_to(root).as_posix()
                relative(name)
                require(name.casefold() not in folded, "Case-colliding pack entries.")
                folded.add(name.casefold())
                info = path.lstat()
                require(not stat.S_ISLNK(info.st_mode)
                        and not getattr(info, "st_file_attributes", 0) & 0x400,
                        "A pack entry is linked or a reparse point.")
                if stat.S_ISDIR(info.st_mode):
                    pending.append(path)
                else:
                    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "A pack entry is not ordinary.")
                    total += info.st_size
                    require(len(result) < MAX_FILES and total <= MAX_BYTES, "Pack inventory budget exceeded.")
                    result[name] = (path, identity(info))
    return result


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def read_small(path):
    info = ordinary(path)
    require(info.st_size <= MAX_JSON, "Source metadata exceeds its bound.")
    raw = Path(path).read_bytes()
    require(len(raw) == info.st_size and identity(ordinary(path)) == identity(info),
            "Source metadata changed while reading.")
    return raw


def source_tools(application_checkout, source_commit):
    """Load only unchanged preparation code from the exact application tree."""
    require(source_commit == APP_COMMIT, "Select the exact reviewed application commit.")
    repository = local(application_checkout)
    require(repository.is_dir() and (repository / "carr-library").is_dir(),
            "Application checkout must be the repository root.")
    binary = shutil.which("git")
    require(binary is not None and Path(binary).is_absolute(), "An absolute Git executable is required.")
    binary = str(local(binary))

    def git(*args):
        result = subprocess.run([binary, "-C", str(repository), *args],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                check=False, timeout=20, shell=False)
        require(result.returncode == 0 and len(result.stdout) <= 2 * 1024**2
                and len(result.stderr) <= 65536, "The exact source check failed.")
        return result.stdout

    require(git("rev-parse", "HEAD").decode("ascii").strip() == APP_COMMIT
            and git("rev-parse", "HEAD^{tree}").decode("ascii").strip() == APP_TREE,
            "The application checkout identity differs.")
    roots = ("carr-library/src", "carr-library/scripts/qualification/res07", PREPARER)
    git("diff", "--quiet", APP_COMMIT, "--", *roots)
    require(not git("ls-files", "--others", "--exclude-standard", "--", *roots),
            "Unexpected source files could shadow the pinned preparation imports.")
    tracked = {}
    for entry in git("ls-tree", "-rz", "--full-tree", APP_COMMIT, "--", *roots).split(b"\0"):
        if not entry:
            continue
        head, name = entry.split(b"\t", 1)
        mode, kind, digest = head.decode("ascii").split()
        require(kind == "blob" and mode in ("100644", "100755"), "Unexpected source file kind.")
        tracked[name.decode("utf-8")] = digest
    for name, expected in SOURCE_PINS.items():
        require(tracked.get(name) == expected and git_blob(read_small(repository / name)) == expected,
                "A fixed preparation source changed: " + name)
    require(not any(name == "carr_library" or name.startswith("carr_library.") for name in sys.modules),
            "Use a fresh source-only packaging process before importing the application.")
    helper_names = {Path(name).stem for name in tracked
                    if name.startswith("carr-library/scripts/qualification/res07/") and name.endswith(".py")}
    for name in helper_names:
        require(name not in sys.modules, "A preparation helper was imported before source admission.")
    path = repository / PREPARER
    spec = importlib.util.spec_from_file_location("resonance_nemo_owner_preparer", path)
    require(spec is not None and spec.loader is not None, "Preparation source cannot be loaded.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    def audit():
        for name, expected in SOURCE_PINS.items():
            require(git_blob(read_small(repository / name)) == expected,
                    "A fixed preparation source changed during packaging.")
        selected = [(name, value) for name, value in tuple(sys.modules.items())
                    if name == "carr_library" or name.startswith("carr_library.")
                    or name in helper_names]
        selected.extend((("preparer", module), ("native", module.PUBLIC)))
        origins = {}
        for name, value in selected:
            location = getattr(value, "__file__", None)
            if location is None:
                paths = list(getattr(value, "__path__", ()))
                expected = repository / "carr-library/src" / name.replace(".", "/")
                require(len(paths) == 1 and local(paths[0]) == expected and expected.is_dir(),
                        "A namespace import escaped the exact source tree.")
                continue
            source = local(location)
            require(source.is_relative_to(repository), "A packaging import escaped the source checkout.")
            relative_name = source.relative_to(repository).as_posix()
            raw = read_small(source)
            require(tracked.get(relative_name) == git_blob(raw),
                    "A loaded packaging module differs from the exact application source.")
            origins[relative_name] = {"git_blob": tracked[relative_name],
                                      "sha256": hashlib.sha256(raw).hexdigest()}
        return origins

    audit()
    return module, audit


def file_inventory(root, *, deadline=None):
    original = tree(root)
    result = {name: bound_file(path, deadline=deadline)
              for name, (path, _) in sorted(original.items())}
    require(tree(root) == original, "The complete file inventory changed during reading.")
    return result


def selected_assets(meta, model_card_sha256):
    require(model_card_sha256 == CARD_PIN["sha256"], "Use the independently recovered original model card.")
    files = meta.get("files") if type(meta) is dict else None
    require(type(files) is dict and files.get("runtime.zip") == RUNTIME_PIN
            and files.get(MODEL_FILE) == MODEL_PIN and files.get(CARD_FILE) == CARD_PIN
            and files.get(LICENSE_FILE) == LICENSE_PIN, "The reviewed native/model/notice pins differ.")
    chosen = {}
    for name, pin in files.items():
        relative(name)
        if name.startswith("runtime/") and type(pin) is dict and set(pin) == {"bytes", "sha256"}:
            chosen[name] = dict(pin)
    require(bool(chosen), "The admitted runtime files are missing.")
    chosen.update({MODEL_FILE: dict(MODEL_PIN), CARD_FILE: dict(CARD_PIN),
                   LICENSE_FILE: dict(LICENSE_PIN)})
    for name, pin in chosen.items():
        require(type(pin["bytes"]) is int and 0 <= pin["bytes"] <= MAX_BYTES
                and type(pin["sha256"]) is str and re.fullmatch("[0-9a-f]{64}", pin["sha256"]),
                "Invalid selected file identity.")
    return chosen


def write_json(path, value):
    raw = encoded(value)
    with Path(path).open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def copy_selected(source, destination, records, *, deadline):
    source, destination = local(source), local(destination, exists=False)
    require(not os.path.lexists(destination) and destination.parent.is_dir(),
            "Use a new stage separate from the original QA pack.")
    destination.mkdir(mode=0o700)
    for name, pin in sorted(records.items()):
        target = destination.joinpath(*relative(name).parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            require(bound_file(source / name, target=stream, deadline=deadline) == pin,
                    "An admitted input changed during copying.")
            stream.flush()
            os.fsync(stream.fileno())
    require(file_inventory(destination, deadline=deadline) == records, "The selected stage is incomplete.")


def archive_members(container, records):
    require(type(records) is dict and 0 < len(records) <= MAX_FILES, "Unexpected expected archive inventory.")
    members = container.infolist()
    require(len(members) == len(records), "The ZIP member count differs.")
    names, folded, total = {}, set(), 0
    for item in members:
        relative(item.filename)
        mode = item.external_attr >> 16
        require(not item.is_dir() and not item.flag_bits & 1
                and stat.S_ISREG(mode) and item.compress_type == zipfile.ZIP_DEFLATED
                and item.filename.casefold() not in folded, "The ZIP contains a nonordinary or duplicate member.")
        pin = records.get(item.filename)
        require(type(pin) is dict and set(pin) == {"bytes", "sha256"}
                and type(pin["bytes"]) is int and 0 <= pin["bytes"] <= MAX_BYTES
                and item.file_size == pin["bytes"], "A ZIP member identity or length differs.")
        folded.add(item.filename.casefold())
        names[item.filename] = item
        total += item.file_size
    require(set(names) == set(records) and total <= MAX_BYTES, "The ZIP expanded inventory differs.")
    return names


def audit_archive(path, records, *, expected_sha=None, deadline=None):
    whole = bound_file(path, deadline=deadline)
    require(expected_sha is None or whole["sha256"] == expected_sha, "The complete ZIP checksum differs.")
    with zipfile.ZipFile(path) as container:
        members = archive_members(container, records)
        for name, item in sorted(members.items()):
            digest, count = hashlib.sha256(), 0
            with container.open(item) as incoming:
                while block := incoming.read(1024 * 1024):
                    require(deadline is None or time.monotonic() < deadline, "ZIP verification deadline exceeded.")
                    count += len(block)
                    require(count <= records[name]["bytes"], "A ZIP member grew.")
                    digest.update(block)
            require(count == records[name]["bytes"] and digest.hexdigest() == records[name]["sha256"],
                    "A ZIP member checksum differs: " + name)
    require(bound_file(path, deadline=deadline) == whole, "The ZIP changed during verification.")
    return {"path": str(Path(path).absolute()), **whole, "files": len(records),
            "all_member_bytes_rechecked": True}


def seal_archive(root, path, records, *, deadline):
    root, path = local(root), local(path, exists=False)
    require(path.parent.is_dir() and not os.path.lexists(path) and not path.is_relative_to(root),
            "Use a new ZIP outside the prepared companion.")
    require(file_inventory(root, deadline=deadline) == records, "The source companion differs before sealing.")
    with path.open("xb") as stream:
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as container:
            for name, pin in sorted(records.items()):
                relative(name)
                item = zipfile.ZipInfo(name, date_time=(2026, 12, 3, 0, 0, 0))
                item.create_system = 3
                item.external_attr = (stat.S_IFREG | 0o644) << 16
                item.compress_type = zipfile.ZIP_DEFLATED
                with container.open(item, "w", force_zip64=True) as outgoing:
                    require(bound_file(root / name, target=outgoing, deadline=deadline) == pin,
                            "A companion file changed while sealing.")
        stream.flush()
        os.fsync(stream.fileno())
    require(file_inventory(root, deadline=deadline) == records, "The source companion changed while sealing.")
    return audit_archive(path, records, deadline=deadline)


def extract_archive(path, destination, records, *, expected_sha, deadline):
    path, destination = local(path), local(destination, exists=False)
    require(destination.parent.is_dir() and not os.path.lexists(destination)
            and not path.is_relative_to(destination), "Use a new extraction root.")
    audit_archive(path, records, expected_sha=expected_sha, deadline=deadline)
    destination.mkdir(mode=0o700)
    with zipfile.ZipFile(path) as container:
        members = archive_members(container, records)
        for name, item in sorted(members.items()):
            target = destination.joinpath(*relative(name).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            digest, count = hashlib.sha256(), 0
            with container.open(item) as incoming, target.open("xb") as outgoing:
                while block := incoming.read(1024 * 1024):
                    require(time.monotonic() < deadline, "The extraction deadline expired.")
                    count += len(block)
                    require(count <= records[name]["bytes"], "An extracted member grew.")
                    digest.update(block)
                    outgoing.write(block)
                require(count == records[name]["bytes"] and digest.hexdigest() == records[name]["sha256"],
                        "An extracted member differs.")
                outgoing.flush()
                os.fsync(outgoing.fileno())
    require(file_inventory(destination, deadline=deadline) == records, "The extracted companion differs.")
    require(bound_file(path, deadline=deadline)["sha256"] == expected_sha, "The ZIP changed during extraction.")
    return records


def build(args):
    deadline = time.monotonic() + SECONDS
    repository = local(args.application_checkout)
    qa_work = local(args.qa_work)
    output = local(args.output, exists=False)
    receipt_path = local(args.receipt, exists=False)
    require(output.parent.is_dir() and not os.path.lexists(output)
            and receipt_path.parent.is_dir() and not os.path.lexists(receipt_path),
            "Use new output and receipt destinations with existing ordinary parents.")
    qualification = local(Path(__file__).resolve().parents[2])
    require(not output.is_relative_to(qualification) and not qualification.is_relative_to(output)
            and not receipt_path.is_relative_to(qualification),
            "Keep prepared payloads outside the qualification checkout.")
    require(not output.is_relative_to(repository) and not repository.is_relative_to(output)
            and not output.is_relative_to(qa_work) and not qa_work.is_relative_to(output)
            and not receipt_path.is_relative_to(repository) and not receipt_path.is_relative_to(qa_work)
            and not receipt_path.is_relative_to(output), "Keep output and receipt separate from every input.")
    module, audit_source = source_tools(repository, args.source_commit)
    original = module.PUBLIC.review_pack(qa_work, args.qa_manifest_sha256, args.source_commit)
    selected = selected_assets(original, args.model_card_sha256)
    require(bound_file(qa_work / "pack/runtime.zip", deadline=deadline) == RUNTIME_PIN,
            "The original native archive differs.")
    with tempfile.TemporaryDirectory(prefix=".nemo-owner-", dir=output.parent) as temporary:
        scratch = local(temporary)
        stage, prepared = scratch / "assets", scratch / "prepared"
        copy_selected(qa_work / "pack", stage, selected, deadline=deadline)
        preparation = module.prepare(stage=stage, runtime_archive=qa_work / "pack/runtime.zip",
            reviewed_model_card_sha256=args.model_card_sha256, output=prepared,
            license_reviewed=True, assets_reviewed=True)
        require(preparation["status"] == "PREPARED"
                and preparation["native_execution_by_preparer"] == "NOT_RUN"
                and preparation["product_adapter_execution"] == "NOT_RUN",
                "The original preparer did not return its unchanged preparation-only result.")
        files = file_inventory(prepared, deadline=deadline)
        require(files["runtime-manifest.json"]["sha256"] == preparation["manifest_sha256"],
                "The prepared manifest identity differs.")
        delivery = scratch / "delivery"
        delivery.mkdir(mode=0o700)
        archive_path = delivery / "companion.zip"
        archive = seal_archive(prepared, archive_path, files, deadline=deadline)
        extracted = scratch / "extracted"
        extract_archive(archive_path, extracted, files, expected_sha=archive["sha256"], deadline=deadline)
        admitted = module.inspect_runtime(extracted / "runtime-manifest.json",
                                         expected_sha256=preparation["manifest_sha256"])
        admitted.manifest.verify(require_complete=True, require_unlinked=True)
        moved = delivery / "moved-companion"
        module.publish_directory_no_replace(extracted, moved)
        require(not os.path.lexists(extracted), "The original extracted path is still present.")
        moved_runtime = module.inspect_runtime(moved / "runtime-manifest.json",
                                               expected_sha256=preparation["manifest_sha256"])
        moved_runtime.manifest.verify(require_complete=True, require_unlinked=True)
        require(file_inventory(moved, deadline=deadline) == files
                and file_inventory(stage, deadline=deadline) == selected,
                "The moved companion or original selected stage changed.")
        require(module.PUBLIC.review_pack(qa_work, args.qa_manifest_sha256, args.source_commit) == original,
                "The original complete QA pack changed during packaging.")
        write_json(delivery / "prepared.json", preparation)
        origins = audit_source()
        module.publish_directory_no_replace(delivery, output)
    # The original prepared and extracted locations have now been removed.
    final_root = output / "moved-companion"
    final_runtime = module.inspect_runtime(final_root / "runtime-manifest.json",
                                          expected_sha256=preparation["manifest_sha256"])
    final_runtime.manifest.verify(require_complete=True, require_unlinked=True)
    require(file_inventory(final_root, deadline=deadline) == files, "The published moved companion changed.")
    archive = audit_archive(output / "companion.zip", files, expected_sha=archive["sha256"], deadline=deadline)
    require(module.PUBLIC.review_pack(qa_work, args.qa_manifest_sha256, args.source_commit) == original,
            "The complete original QA pack changed before the final receipt.")
    require(audit_source() == origins, "The loaded packaging origins changed.")
    report = {
        "schema": SCHEMA, "status": "PACK_READY_FOR_INSTALLED_QUALIFICATION",
        "application": {"commit": APP_COMMIT, "tree": APP_TREE},
        "source_origins": origins,
        "qa": {"root": str(qa_work), "manifest_sha256": args.qa_manifest_sha256,
               "inventory_unchanged": True, "selected_files": len(selected)},
        "runtime_archive": RUNTIME_PIN, "model": MODEL_PIN, "model_card": CARD_PIN,
        "model_license": LICENSE_PIN, "archive": archive,
        "moved": {"root": str(final_root), "runtime_manifest": str(final_root / "runtime-manifest.json"),
                  "manifest_sha256": preparation["manifest_sha256"], "files": len(files),
                  "bytes": sum(row["bytes"] for row in files.values())},
        "prepared_receipt": {"path": str(output / "prepared.json"),
                             **bound_file(output / "prepared.json", deadline=deadline)},
        "files": files, "original_prepared_and_extracted_paths_absent": True,
        "inference": "NOT_RUN", "installed_application_qualification": "NOT_RUN",
        "handoff": "REQUIRES_SEPARATE_PRIVATE_OWNER_PUBLICATION",
    }
    write_json(receipt_path, report)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("application-checkout", "qa-work", "output", "receipt"):
        parser.add_argument("--" + name, type=Path, required=True)
    for name in ("source-commit", "qa-manifest-sha256", "model-card-sha256"):
        parser.add_argument("--" + name, required=True)
    args = parser.parse_args(argv)
    report = build(args)
    print(json.dumps({"schema": SCHEMA, "status": report["status"], "receipt": str(args.receipt),
                      "archive": report["archive"], "moved": report["moved"], "inference": "NOT_RUN"},
                     ensure_ascii=True, sort_keys=True))


if __name__ == "__main__":
    main()
