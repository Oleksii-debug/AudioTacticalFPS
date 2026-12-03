"""Inspect a three-way source merge in an isolated disposable worktree only."""
from pathlib import Path
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys

OURS = "47616c6d0940060fe7286db22a475fbfc279778b"
THEIRS = "62c396a1c1af69085c65035ac886a73ff7db4ca6"
BASE = "e92a00910715c4f86d49d9cce5c8b75adf4515dd"
TREES = {
    OURS: "9ad575d2cc2aacbd1bb2fc1aa6091e7b70dd4142",
    THEIRS: "9aa04882776eb48730123db1b7a432b6471c896b",
    BASE: "52328f5d00b1e5ed5fae9785490ad73faf976df4",
}


def require(value, message):
    if not value:
        raise RuntimeError(message)


def main():
    root = Path.cwd().resolve(strict=True)
    work = Path(os.environ["RUNNER_TEMP"]) / "resonance-three-way-source"
    evidence = Path(os.environ["RUNNER_TEMP"]) / "resonance-three-way-evidence"
    require(not work.exists() and not evidence.exists(), "Diagnostic paths must be new")
    executable = Path(shutil.which("git")).resolve(strict=True)

    def git(*args, cwd=root, accepted=(0,), timeout=120):
        result = subprocess.run([str(executable), "-c", "core.hooksPath=/dev/null",
            "-c", "core.autocrlf=false", "-c", "user.name=Resonance source inspection",
            "-c", "user.email=source-inspection@users.noreply.github.com",
            *args], cwd=cwd, capture_output=True, timeout=timeout)
        require(result.returncode in accepted,
                "git command failed: " + args[0] + ": " + result.stderr.decode("utf-8", "replace")[:2000])
        return result

    head = git("rev-parse", "HEAD").stdout.decode().strip()
    require(head == os.environ["GITHUB_SHA"], "Exact inspection source required")
    git("fetch", "--no-tags", "--depth=128", "origin", OURS, THEIRS, timeout=300)
    for commit, tree in TREES.items():
        require(git("rev-parse", commit + "^{tree}").stdout.decode().strip() == tree,
                "Pinned source tree differs")
    require(git("merge-base", OURS, THEIRS).stdout.decode().strip() == BASE,
            "Unexpected source ancestry")

    def tree(commit):
        rows = {}
        for entry in git("ls-tree", "-r", "-z", "--full-tree", commit).stdout.split(b"\0"):
            if not entry:
                continue
            attributes, name = entry.split(b"\t", 1)
            mode, kind, sha = attributes.decode("ascii").split()
            path = name.decode("utf-8")
            require(path not in rows, "Duplicate source path")
            rows[path] = {"mode": mode, "type": kind, "sha": sha}
        return rows

    sources = {name: tree(commit) for name, commit in (("base", BASE), ("ours", OURS), ("theirs", THEIRS))}
    remote_blobs = {row["sha"] for source in sources.values() for row in source.values()}
    changed = sorted(name for name in set().union(*(source.keys() for source in sources.values()))
                     if sources["base"].get(name) != sources["ours"].get(name)
                     or sources["base"].get(name) != sources["theirs"].get(name))
    evidence.mkdir()
    git("worktree", "add", "--detach", str(work), OURS)
    try:
        result = git("merge", "--no-commit", "--no-ff", THEIRS, cwd=work, accepted=(0, 1), timeout=180)
        entries = {}
        for raw in git("ls-files", "--stage", "-z", cwd=work).stdout.split(b"\0"):
            if not raw:
                continue
            attributes, name = raw.split(b"\t", 1)
            mode, sha, stage = attributes.decode("ascii").split()
            entries.setdefault(name.decode("utf-8"), {})[int(stage)] = {"mode": mode, "sha": sha}
        conflicts = {}
        clean_changes = []
        new_blobs = {}
        for name in changed:
            stages = entries.get(name, {})
            if any(stage != 0 for stage in stages):
                record = {"stages": stages}
                path = work / name
                if path.is_file() and not path.is_symlink():
                    raw = path.read_bytes()
                    require(len(raw) <= 2 * 1024**2, "Conflict text exceeds review bound")
                    record["working_bytes"] = len(raw)
                    record["working_sha256"] = hashlib.sha256(raw).hexdigest()
                    record["working_base64"] = base64.b64encode(raw).decode("ascii")
                conflicts[name] = record
                continue
            merged = stages.get(0)
            original = sources["ours"].get(name)
            if merged is None:
                if original is not None:
                    clean_changes.append({"path": name, "deleted": True, "before": original})
                continue
            kind = "commit" if merged["mode"] == "160000" else "blob"
            value = {**merged, "type": kind}
            if value != original:
                clean_changes.append({"path": name, **value, "before": original})
            if kind == "blob" and merged["sha"] not in remote_blobs:
                raw = git("cat-file", "blob", merged["sha"], cwd=work).stdout
                require(len(raw) <= 2 * 1024**2, "Merged text exceeds review bound")
                actual = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
                require(actual == merged["sha"], "Merged blob identity differs")
                new_blobs[actual] = {"bytes": len(raw), "base64": base64.b64encode(raw).decode("ascii")}
        require(bool(conflicts) == (result.returncode == 1), "Merge verdict differs from index")
        report = {
            "schema": 1, "status": "SOURCE_MERGE_INSPECTED",
            "inspection_commit": head, "base": BASE, "ours": OURS, "theirs": THEIRS,
            "input_trees": TREES, "git_version": git("--version").stdout.decode().strip(),
            "source_leaf_counts": {key: len(value) for key, value in sources.items()},
            "changed_union_count": len(changed), "index_paths": len(entries),
            "clean_changes": clean_changes, "conflicts": conflicts, "new_merged_blobs": new_blobs,
            "merge_returncode": result.returncode,
            "merge_stdout": result.stdout.decode("utf-8", "replace"),
            "merge_stderr": result.stderr.decode("utf-8", "replace"),
            "application_execution": "NOT_RUN", "remote_branch_mutations": "NONE",
        }
        output = evidence / "three-way-source.json"
        output.write_text(json.dumps(report, ensure_ascii=True, sort_keys=True) + "\n", encoding="ascii")
        print("THREE_WAY_SOURCE_JSON_BEGIN", flush=True)
        print(json.dumps(report, ensure_ascii=True, sort_keys=True), flush=True)
        print("THREE_WAY_SOURCE_JSON_END", flush=True)
        print(json.dumps({"status": report["status"], "clean_changes": len(clean_changes),
            "conflicts": list(conflicts), "new_merged_blobs": len(new_blobs)}), flush=True)
    finally:
        git("worktree", "remove", "--force", str(work))
    require(git("rev-parse", "HEAD").stdout.decode().strip() == head,
            "Inspection checkout changed")
    git("diff", "--exit-code", "HEAD", "--")


if __name__ == "__main__":
    main()
