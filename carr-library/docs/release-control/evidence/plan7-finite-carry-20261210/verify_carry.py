#!/usr/bin/env python3
"""Verify the finite carry from complete immutable Git tree inventories.

Offline Python standard library only. Does not execute product code or claim
behavioral equivalence; source/native acceptance remains in the cited receipts.
"""
from __future__ import annotations

import lzma
import hashlib
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PREFIX = "carr-library/src/carr_library/"


def read(name: str):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def git_tree_identity(inventory: dict) -> dict:
    assert inventory["truncated"] is False
    entries = inventory["entries"]
    by_path = {item["path"]: item for item in entries}
    assert len(entries) == len(by_path), "duplicate inventory path"
    children = defaultdict(list)
    for entry in entries:
        path = entry["path"]
        assert path and not path.startswith("/") and "\x00" not in path
        assert all(part not in ("", ".", "..") for part in path.split("/"))
        parent, _, name = path.rpartition("/")
        if parent:
            assert by_path[parent]["type"] == "tree", (parent, "missing parent")
        assert entry["type"] in ("tree", "blob", "commit")
        assert len(entry["sha"]) == 40
        bytes.fromhex(entry["sha"])
        assert entry["mode"] in ("040000", "100644", "100755", "120000", "160000")
        assert (entry["type"] == "tree") == (entry["mode"] == "040000")
        children[parent].append((name, entry))
    directories = [p for p, e in by_path.items() if e["type"] == "tree"]
    roots = {}
    for directory in sorted(directories, key=lambda p: p.count("/"), reverse=True) + [""]:
        items = sorted(
            children[directory],
            key=lambda item: item[0].encode("utf-8") +
            (b"/" if item[1]["type"] == "tree" else b""),
        )
        payload = b"".join(
            format(int(entry["mode"], 8), "o").encode("ascii") + b" " +
            name.encode("utf-8") + b"\x00" + bytes.fromhex(entry["sha"])
            for name, entry in items
        )
        actual = hashlib.sha1(
            b"tree " + str(len(payload)).encode("ascii") + b"\x00" + payload
        ).hexdigest()
        expected = by_path[directory]["sha"] if directory else inventory["tree"]
        assert actual == expected, (directory, actual, expected)
        roots[directory] = actual
    return {"commit": inventory["commit"], "tree": roots[""],
            "entries": len(entries), "tree_objects_checked": len(roots)}


def main():
    archive = ROOT / "inventories.json.xz"
    bundle = json.loads(lzma.decompress(archive.read_bytes()))
    report = read("carry.json")
    primary = read("primary-log-readback.json")
    inventories = bundle["inventories"]
    verified = {name: git_tree_identity(inv) for name, inv in inventories.items()}
    maps = {name: {e["path"]: e["sha"] for e in inv["entries"]}
            for name, inv in inventories.items()}
    base, target = maps["base"], maps["target"]
    for name in ("base", "target"):
        assert report[name]["commit"] == verified[name]["commit"]
        assert report[name]["tree"] == verified[name]["tree"]
        assert report[name]["entries"] == verified[name]["entries"]
    critical = report["critical_paths"]
    assert len(critical) == len({x["path"] for x in critical}) == 47
    exact = 0
    successor = 0
    for row in critical:
        assert base[row["path"]] == row["base_blob"]
        assert target[row["path"]] == row["target_blob"]
        if row["base_blob"] == row["target_blob"]:
            exact += 1
            assert row["classification"] == "EXACT_BLOB"
            assert row["proof"] == "elected_956"
        else:
            successor += 1
            assert row["classification"] == "QUALIFIED_EXACT_SUCCESSOR"
            proof = report["qualified_successors"][row["proof"]]
            assert proof["verified_postimages"][row["path"]] == row["target_blob"]
    assert (exact, successor) == (41, 6)
    for row in report["document_core_exact_postimages"]:
        assert base[row["path"]] == row["base_blob"] == target[row["path"]]
        assert row["target_blob"] == row["base_blob"] and row["exact"] is True
    assert len(report["document_core_exact_postimages"]) == 97
    support = report["supporting_existing_acceptance"]
    for key in ("ingest", "scan_backup"):
        for row in support[key]["exact_postimages"]:
            assert maps[key][row["path"]] == row["source_blob"] == target[row["path"]]
            assert row["target_blob"] == row["source_blob"]
    assert len(support["ingest"]["exact_postimages"]) == 177
    assert len(support["scan_backup"]["exact_postimages"]) == 6
    sync = maps["installed_sync"]
    changed = [
        {"path": path, "old": sync.get(path), "current": target.get(path)}
        for path in sorted(sync.keys() | target.keys())
        if path.startswith(PREFIX)
        and sync.get(path) != target.get(path)
        and not any(e["path"] == path and e["type"] == "tree"
                    for e in inventories["target"]["entries"])
        and not any(e["path"] == path and e["type"] == "tree"
                    for e in inventories["installed_sync"]["entries"])
    ]
    expected = [
        {"path": x["path"], "old": x.get("old"), "current": x.get("current")}
        for x in support["installed_sync"]["complete_production_delta_to_target"]
    ]
    assert changed == sorted(expected, key=lambda x: x["path"])
    assert len(changed) == 5
    p = report["qualified_successors"]["provider_translation"]
    assert len(p["primary_receipt_references"]) == 2
    for receipt in p["primary_receipt_references"]:
        assert receipt["status"] == "PASS" and receipt["failures"] == []
        assert receipt["source_commit"] == inventories["ingest"]["commit"]
        assert receipt["source_tree"] == inventories["ingest"]["tree"]
        assert receipt["checks"] == 232 and receipt["nvda_observations"] == 4
        assert receipt["restore"]["source_detached"] is True
        assert receipt["restore"]["live_profile_authority_transferred"] is False
        assert receipt["restore"]["queued_resume"] == "REFUSED"
        for item in receipt["exact_three_source_modules"].values():
            path = "carr-library/" + item["path"]
            assert item["git_blob"] == maps["ingest"][path] == target[path]
    for job in primary:
        if job["strict"]:
            assert sum(x["passed"] for x in job["strict"]) == job["strict_total"]
            assert all(x["failed"] == x["skipped"] == x["exit"] == 0
                       for x in job["strict"])
            assert len(job["strict"]) == len({x["module"] for x in job["strict"]})
    assert report["remaining_in_this_47_path_scope"] == []
    assert report["whole_candidate_election"] is False
    assert report["whole_plan_status_changes"] is False
    summary = {
        "status": "PASS_FINITE_INVENTORY_AND_RECEIPT_BINDINGS",
        "inventories": verified,
        "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        "archive_bytes": archive.stat().st_size,
        "critical_exact": exact, "critical_qualified": successor,
        "document_core_exact": 97, "accepted_ingest_core_exact": 177,
        "accepted_scan_backup_exact": 6, "installed_sync_production_deltas": 5,
        "provider_native_exact_postimages": 3,
        "scope": "Offline object-identity consistency only; no new runtime acceptance",
    }
    (ROOT / "verification.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

