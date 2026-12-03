"""Bind the passed exact Piper owner ZIP and installed consumer for private transfer."""
import argparse
import hashlib
import json
from pathlib import Path
import runpy
import shutil
import subprocess

APP = "47616c6d0940060fe7286db22a475fbfc279778b"
TREE = "9ad575d2cc2aacbd1bb2fc1aa6091e7b70dd4142"
PACKER_BLOB = "019dd72684162917a9850ed89cbc37d29691d4cc"
PHASES = ("register_and_discover", "unsupported_mixed_text_rejected",
          "save_and_reopen_exact_scene", "real_three_speaker_bilingual_render",
          "completed_render_reuse", "selective_real_speech_rerender",
          "backup_restore_and_cache_reuse")


def require(value, message):
    if not value:
        raise ValueError(message)


def read(path):
    raw = path.read_bytes()
    require(0 < len(raw) <= 8 * 1024 * 1024, "A receipt exceeds its bound.")
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("qualification-root", "work", "evidence", "core-evidence", "handoff"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--qualification-commit", required=True)
    args = parser.parse_args()
    root = args.qualification_root.resolve(strict=True)
    git = shutil.which("git")
    require(git is not None and Path(git).is_absolute(), "Use absolute Git.")
    def checked(*values):
        return subprocess.check_output([git, "--no-replace-objects", "-C", str(root), *values],
                                       timeout=15)
    require(checked("rev-parse", "HEAD").decode().strip() == args.qualification_commit,
            "The qualification checkout changed.")
    checked("diff", "--exit-code", "HEAD", "--")
    packer = root / "carr-library/packaging/build_piper_owner_pack.py"
    require(checked("rev-parse", args.qualification_commit + ":carr-library/packaging/build_piper_owner_pack.py").decode().strip() == PACKER_BLOB,
            "The reviewed packer changed.")
    require(packer.read_bytes() == checked("show", args.qualification_commit
            + ":carr-library/packaging/build_piper_owner_pack.py"), "The executed packer changed.")
    own = Path(__file__).resolve(strict=True).relative_to(root).as_posix()
    require(Path(__file__).read_bytes() == checked("show", args.qualification_commit + ":" + own),
            "The handoff binder changed.")
    pack = runpy.run_path(str(packer), run_name="piper_handoff_data_verifier")
    work = pack["local"](args.work)
    evidence = pack["local"](args.evidence)
    core = pack["local"](args.core_evidence)
    handoff = pack["local"](args.handoff, exists=False)
    require(not handoff.exists() and handoff.parent.is_dir(), "Use a new owner handoff directory.")
    for other in (work, evidence, core, root):
        require(not handoff.is_relative_to(other) and not other.is_relative_to(handoff),
                "Keep the owner handoff separate from work and evidence.")
    prepared, prepared_sha = read(work / "prepared.json")
    prepared_stage, prepared_stage_sha = read(evidence / "prepare/stage-result.json")
    prepared_owner, prepared_owner_sha = read(evidence / "prepare/owner.json")
    result, result_sha = read(evidence / "run/stage-result.json")
    consumer, consumer_sha = read(evidence / "run/consumer.json")
    owner, owner_sha = read(evidence / "run/owner.json")
    before, before_sha = read(core / "source-wheel-before.json")
    after, after_sha = read(core / "source-wheel-after.json")
    require(prepared == prepared_stage and prepared_sha == prepared_stage_sha
            and prepared["status"] == "PREPARED", "The prepared ZIP receipt differs.")
    require(prepared["application_commit"] == APP and prepared["application_tree"] == TREE
            and prepared["qualification_commit"] == args.qualification_commit,
            "The owner preparation source changed.")
    require(prepared_owner["status"] == owner["status"] == "PASS"
            and prepared_owner["returncode"] == owner["returncode"] == 0
            and prepared_owner["result_sha256"] == prepared_stage_sha
            and owner["result_sha256"] == result_sha, "The owned process receipts did not pass.")
    require(result == consumer and result_sha == consumer_sha
            and consumer["status"] == "PASS" and consumer["native_inference"] == "PASS"
            and consumer["prepared_sha256"] == prepared_sha
            and tuple(consumer["studio_phases"]) == PHASES
            and consumer["actual_synthesis_calls"] == 5, "The exact seven-phase Studio workload differs.")
    require(before == after and before_sha == after_sha
            and after["source_commit"] == APP and after["source_tree"] == TREE,
            "The full source-wheel proof changed.")
    installed = owner["installed_after"]
    require(installed == owner["installed_before"] == consumer["installed_before"]
            == consumer["installed_after"] == prepared_owner["installed_before"]
            == prepared_owner["installed_after"], "The complete installed CORE changed.")
    require(installed["commit"] == APP and installed["tree"] == TREE
            and installed["installed_python_files"] == 457
            and installed["installed_wheel_members"] == 544, "The installed application is not exact.")
    require(not (work / "extracted-pack").exists(), "The original extracted pack returned.")
    record, pack_sha = pack["verify_pack"](work / "moved-pack")
    require(pack_sha == prepared["pack_manifest_sha256"], "The moved pack manifest changed.")
    archive = work / "Resonance-Piper-UK-Windows.zip"
    _, proof = pack["audit_archive"](archive, expected_sha=prepared["archive"]["sha256"])
    require(proof == prepared["archive"] == consumer["archive"]
            and proof["all_member_bytes_rechecked"] is True, "The retained ZIP changed.")
    studio, studio_sha = read(evidence / "run/studio/result.json")
    require(studio_sha == consumer["studio_result_sha256"] and studio["status"] == "PASS"
            and studio["source_commit"] == APP
            and tuple(row["name"] for row in studio["phases"]) == PHASES
            and all(row["status"] == "PASS" for row in studio["phases"]), "The original Studio receipt changed.")
    handoff.mkdir()
    targets = []
    for source, name in (
        (archive, "Resonance_Piper_UK_Windows_47616c6.zip"),
        (work / "moved-pack/START_UK.txt", "Resonance_Piper_START_UK.txt"),
        (work / "moved-pack/START_EN.txt", "Resonance_Piper_START_EN.txt"),
    ):
        target = handoff / name
        with source.open("rb") as incoming, target.open("xb") as outgoing:
            shutil.copyfileobj(incoming, outgoing, 1024 * 1024)
        require(pack["bound_file"](source) == pack["bound_file"](target), "A copied handoff file differs.")
        targets.append(target)
    receipt = dict(schema=1, status="PASS", application_commit=APP, application_tree=TREE,
                   qualification_commit=args.qualification_commit, prepared=prepared,
                   prepare_owner=prepared_owner, owner=owner, consumer=consumer, studio=studio,
                   source_wheel=after, private_owner_delivery=True, human_listening="NOT_RUN",
                   receipts=dict(prepared=prepared_sha, prepare_owner=prepared_owner_sha,
                                 owner=owner_sha, consumer=consumer_sha, studio=studio_sha,
                                 source_wheel=after_sha), archive=proof)
    target = handoff / "Resonance_Piper_Owner_Qualification_47616c6.json"
    with target.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2, sort_keys=True)
        stream.write("\n")
    targets.append(target)
    files = []
    for target in targets:
        require(target.is_file() and not target.is_symlink() and target.stat().st_nlink == 1
                and 0 < target.stat().st_size <= 1_900_000_000, "Invalid owner handoff file.")
        files.append(dict(file=target.name, name=target.name, bytes=target.stat().st_size,
                          sha256=digest(target)))
    manifest = dict(schema=1, application_commit=APP, files=files)
    with (evidence / "owner-draft-manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, indent=2, sort_keys=True)
        stream.write("\n")
    print(json.dumps(dict(status="PASS", application_commit=APP, files=files), sort_keys=True))


if __name__ == "__main__":
    main()
