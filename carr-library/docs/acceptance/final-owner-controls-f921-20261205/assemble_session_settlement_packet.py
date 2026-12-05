"""Join the elected two-commit correction to the already accepted source packet.

Read-only with respect to source checkouts, prior packets, refs and test runtimes.
Preparing maps does not admit a collection. Joining accepts only the designated
new source's actual collection originals; it never invokes pytest or a binder.
"""
import argparse
import base64
import hashlib
import importlib.util
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKETS = HERE.parent
PRIOR = PACKETS / "final-aacc-packet"
PRIOR_SOURCE = "aaccdd5f63ea6331143737bdf7e7168035bfd9b9"
PRIOR_TREE = "ab38f6e79ef6889b04c75256119e42a1484bf98b"
PRIOR_INPUT_SHA = "a260d73414118fa31f855e938879793ba613b0cfafe0d09b473b01e40f49e478"
PRIOR_REVIEW_SHA = "e80dc1e8ad1cb3037a3bf4893a06467d3fd6cb418699c6710942d01eabb71674"
PRIOR_OWNER = "c36269a6d02db726fda0b03150ab6b9961c232fd"
PRIOR_OWNER_TREE = "ef8e9ef34bf6999a8db1a7567a81c9d9898c1d86"
CANDIDATE = "16d533145f8997ac6fbb28775cc2b27fbaa14175"
CORRECTED_TREE = "2818afbbbae786ccfe74806a87159ea213df5cd1"
POSTIMAGES = {
    "carr-library/scripts/ci_check.py": "31dc0af937c946d2cca84ba129e4897b1713968d",
    "carr-library/scripts/res15_check_junit.py": "9149f1ea4542011f6c88b9afdc6773b20f81279b",
    "carr-library/tests/packaging/test_res15_strict_lifecycle.py": "5dee552dac1e266b32a8e8f3550823ef9ff046eb",
}
NEW_MODULE = "tests/packaging/test_res15_strict_lifecycle.py"
DRIVER_INVERSE = "EXACT_SEVEN_RUNXFAIL_AND_EIGHT_SESSION_HOOK_LINES_ONLY"
PRIOR_INVENTORY_SHA = "e1dc2af6dd03200b53b587b66b5b6bf3cf32aaf8f7f719507d63a425b66ddf7c"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path, value):
    with path.open("x", encoding="ascii", newline="\n") as stream:
        stream.write(json.dumps(value, ensure_ascii=True, separators=(",", ":")) + "\n")


def load_generator(path, expected_sha):
    assert sha(path.read_bytes()) == expected_sha, "Unreviewed generator bytes"
    spec = importlib.util.spec_from_file_location("reviewed_session_successor", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.CURRENT_DRIVER_BLOB == POSTIMAGES[module.DRIVER_PATH]
    return module


def prepare(output, primary_path, postimages_path, gen, generator_sha):
    assert not output.exists(), "Use a new owned packet directory"
    raw = (PRIOR / "source-inputs.json").read_bytes()
    assert sha(raw) == PRIOR_INPUT_SHA
    inputs = json.loads(raw)
    review = read(PRIOR / "reviewed-source-manifest.json")
    assert gen.canonical_digest(review) == PRIOR_REVIEW_SHA
    assert inputs["source"]["commit"] == PRIOR_SOURCE
    assert inputs["source"]["tree"] == PRIOR_TREE
    assert len(inputs["source_chain"]) == 40
    previous_chain = list(inputs["source_chain"])
    previous_focus = inputs["focused_collection"]
    previous_additions = review["ordinary_additions"]
    primary = read(primary_path)
    assert primary["schema"] == "resonance.session-settlement-composer-primary-delta-inputs/1"
    assert primary["previous_source"] == PRIOR_SOURCE
    metadata = primary["metadata"]
    corrected, joined = primary["merge"]["merge_commit"], primary["source"]
    assert primary["merge"]["pr"] == 2543 and primary["merge"]["state"] == "MERGED"
    assert corrected != joined and metadata[corrected]["parents"] == [PRIOR_SOURCE, CANDIDATE]
    assert metadata[joined]["parents"] == [corrected, PRIOR_OWNER]
    assert metadata[corrected]["tree"] == metadata[joined]["tree"] == CORRECTED_TREE
    assert metadata[CANDIDATE] == {
        "commit": CANDIDATE, "tree": CORRECTED_TREE, "parents": [PRIOR_SOURCE]}
    assert metadata[PRIOR_OWNER] == {
        "commit": PRIOR_OWNER, "tree": PRIOR_OWNER_TREE, "parents": [PRIOR_SOURCE]}
    for key, record in metadata.items():
        assert set(record) == {"commit", "tree", "parents"} and record["commit"] == key
    publication = read(postimages_path)
    assert publication["parent"] == PRIOR_SOURCE and publication["base_tree"] == PRIOR_TREE
    assert publication["expected_tree"] == CORRECTED_TREE
    assert {row["path"]: row["expected_blob"] for row in publication["files"]} == POSTIMAGES
    assert len(publication["files"]) == 3
    raw_postimages = {}
    for row in publication["files"]:
        assert row["mode"] == "100644" and row["type"] == "blob"
        data = row["content"].encode("utf-8")
        assert gen.blob(data) == row["expected_blob"]
        raw_postimages[row["path"]] = data
    entries = dict(inputs["source_entries"])
    before_entries = dict(entries)
    assert len(primary["source_delta"]) == 3
    assert {row["path"]: row["new"] for row in primary["source_delta"]} == POSTIMAGES
    for row in primary["source_delta"]:
        assert row["mode"] == "100644" and entries[row["path"]] == row["old"]
    for index, commit in enumerate((corrected, joined)):
        record = dict(metadata[commit])
        before = dict(entries)
        if index == 0:
            entries.update(POSTIMAGES)
        record["delta"] = gen.difference(before, entries)
        assert len(record["delta"]) == (3 if index == 0 else 0)
        assert not set(record["delta"]) & set(gen.CONTROLS)
        record["merge_parents"] = [metadata[parent] for parent in record["parents"][1:]]
        record["map_sha256"] = gen.canonical_digest([[p, entries[p]] for p in sorted(entries)])
        assert gen.reconstruct_trees(entries)[""] == record["tree"]
        inputs["source_chain"].append(record)
    assert inputs["source_chain"][:40] == previous_chain
    assert len(inputs["source_chain"]) == 42 and len(entries) == 6130
    assert set(gen.difference(before_entries, entries)) == set(POSTIMAGES)
    assert all(entries[p] == before_entries[p] for p in gen.CONTROLS)
    trees = gen.reconstruct_trees(entries)
    assert trees[""] == primary["root_tree"] == CORRECTED_TREE
    assert trees["carr-library"] == primary["product_tree"]
    source = dict(metadata[joined]); source["product_tree"] = trees["carr-library"]
    inputs["source"], inputs["source_entries"] = source, entries
    # All production bytes were already accepted; this correction changes only
    # two strict drivers and their existing test module.
    prefixes = ("carr-library/src/carr_library/", "carr-library/bootstrap/")
    assert not any(p.startswith(prefixes) for p in POSTIMAGES)
    assert len(inputs["changed_production_files"]) == 77
    for path, row in inputs["changed_production_files"].items():
        data = row["content"].encode("utf-8") if row["encoding"] == "utf-8" else base64.b64decode(row["content"], validate=True)
        assert gen.blob(data) == row["blob"] == entries[path]
    driver = raw_postimages[gen.DRIVER_PATH]
    historical = gen.historical_driver_bytes(driver)
    inputs["driver_postimage"] = driver.decode("utf-8")
    driver_change = {
        "path": gen.DRIVER_PATH, "before": gen.OLD_DRIVER_BLOB, "after": gen.CURRENT_DRIVER_BLOB,
        "before_bytes": len(historical), "after_bytes": len(driver),
        "before_sha256": sha(historical), "after_sha256": sha(driver), "inverse": DRIVER_INVERSE}
    modules = {p: entries["carr-library/" + p] for p in previous_focus["module_blobs"]}
    assert modules == previous_focus["module_blobs"] and len(modules) == 69
    depth = 20 + len(inputs["source_chain"]) + 1
    assert depth == 63 and len(gen.source_pins(entries)) == 2667
    additions = gen.EXPECTED_ORDINARY_ADDITIONS
    for mode in ("source", "installed"):
        assert additions[mode][:-1] == previous_additions[mode]
        assert additions[mode][-1] == {"module": NEW_MODULE, "blob": POSTIMAGES["carr-library/" + NEW_MODULE], "cases": 25}
    workflow = gen.transform_current_workflow(inputs["controls"][gen.WORKFLOW], depth,
                                              review["focused_case_extension"], additions)
    assert gen.transform_current_workflow(workflow, depth, review["focused_case_extension"], additions, reverse=True) == inputs["controls"][gen.WORKFLOW]
    allocation = {}
    for mode, expected in (("source", 300), ("installed", 331)):
        previous = gen.ordinary_selection(inputs["controls"][gen.WORKFLOW], mode)[2]
        selected = gen.ordinary_selection(workflow, mode)[2]
        assert len(selected) == len(set(selected)) == expected
        allocation[mode] = {"previous_count": len(previous), "current_count": len(selected),
                            "previous_selector_sha256": gen.canonical_digest(previous),
                            "current_selector_sha256": gen.canonical_digest(selected)}
    review.update(source=source, source_chain=inputs["source_chain"],
                  source_delta=gen.difference(inputs["baseline_entries"], entries), checkout_depth=depth,
                  driver_change=driver_change, ordinary_additions=additions, ordinary_allocation=allocation)
    inputs.pop("focused_collection")
    review.pop("focused_collection")
    output.mkdir()
    save(output / "source-inputs-unbound.json", inputs)
    save(output / "reviewed-source-manifest-unbound.json", review)
    save(output / "primary-inputs.json", primary)
    summary = {"status": "SOURCE_MAP_PREPARED_AWAITING_ACTUAL_NEW_COLLECTION", "source": source,
               "prior_source": PRIOR_SOURCE, "prior_input_sha256": PRIOR_INPUT_SHA,
               "retained_prefix_steps": 40, "source_chain": 42, "checkout_depth": depth,
               "source_files": len(entries), "source_delta": len(review["source_delta"]),
               "production_delta": 77, "source_pins": 2667, "ordinary_allocation": allocation,
               "driver_change": driver_change, "generator_sha256": generator_sha,
               "source_map_sha256": gen.canonical_digest([[p, entries[p]] for p in sorted(entries)]),
               "collection": "NOT_ADMITTED"}
    save(output / "map-preparation.json", summary)
    print(json.dumps(summary, indent=2))


def read_collection(directory, source, entries, gen, external=False):
    inventory = read(directory / "source-inventory.json")
    report_raw = (directory / "pytest-collection.json").read_bytes()
    report = json.loads(report_raw)
    log_raw = (directory / "collection-original.log").read_bytes()
    assert inventory["source"] == source["commit"] and inventory["source_tree"] == source["tree"]
    assert inventory["product_tree"] == source["product_tree"] and inventory["tracked_source_files"] == 6130
    assert inventory["source_bytes_before"] == inventory["source_bytes_after"] == "MATCH_GIT_TREE"
    assert inventory["phase"] == "COLLECT_ONLY" and inventory["test_execution"] == "NOT_RUN"
    assert inventory["exit_code"] == report["exit_code"] == 0
    assert report["collection_failed"] is inventory["collection_failed"] is False
    assert report["adverse_collection"] == []
    nodes = report["nodes"]
    assert len(nodes) == len(set(nodes)) == (33 if external else 14743)
    assert inventory["nodes"] == sorted(nodes)
    assert inventory["log_sha256"] == sha(log_raw)
    assert inventory["nodes_sha256"] == sha(("\n".join(inventory["nodes"]) + "\n").encode("utf-8"))
    node_set = set(nodes)
    assert [line for line in log_raw.decode("utf-8").splitlines() if line in node_set] == nodes
    assert inventory["python"] == report["python"] and inventory["pytest"] == report["pytest"]
    assert inventory["pytest_argv"] == report["pytest_argv"] == read(directory / "arguments.json")
    assert "--collect-only" in report["pytest_argv"] and "--import-mode=importlib" in report["pytest_argv"]
    assert len(inventory["requested_modules"]) == len(set(inventory["requested_modules"])) == (1 if external else 369)
    assert set(inventory["module_blobs"]) == set(inventory["requested_modules"])
    assert inventory["module_counts"] == dict(Counter(n.split("::", 1)[0] for n in nodes))
    for path, digest in inventory["module_blobs"].items():
        assert entries[("" if external else "carr-library/") + path] == digest, path
    if external:
        assert inventory["requested_modules"] == [".github/scripts/test_windows_nvda_audio_sessions.py"]
        assert gen.canonical_digest(inventory["nodes"]) == "9fd13cddedf22c7f12ee373c43475fd6b4012342e043b3a38aa8f21751e65276"
    return inventory, report_raw, log_raw


def join(output, collection_dir, external_dir, prior_inventory_path, gen, generator_sha):
    inputs = read(output / "source-inputs-unbound.json")
    review = read(output / "reviewed-source-manifest-unbound.json")
    summary = read(output / "map-preparation.json")
    assert summary["generator_sha256"] == generator_sha and summary["source"] == inputs["source"]
    source, entries = inputs["source"], inputs["source_entries"]
    inventory, report_raw, log_raw = read_collection(collection_dir, source, entries, gen)
    external, external_report, external_log = read_collection(external_dir, source, entries, gen, external=True)
    prior_raw = prior_inventory_path.read_bytes()
    assert sha(prior_raw) == PRIOR_INVENTORY_SHA
    prior = json.loads(prior_raw)
    assert prior["source"] == PRIOR_SOURCE and len(prior["nodes"]) == 14718
    assert set(inventory["requested_modules"]) - set(prior["requested_modules"]) == {NEW_MODULE}
    assert set(prior["requested_modules"]) <= set(inventory["requested_modules"])
    assert set(prior["nodes"]) <= set(inventory["nodes"])
    added = set(inventory["nodes"]) - set(prior["nodes"])
    assert len(added) == 25 and all(n.startswith(NEW_MODULE + "::") for n in added)
    modules = {p: entries["carr-library/" + p] for p in gen.literal(inputs["controls"][gen.RUNNER], "MODULES")}
    assert set(modules) <= set(inventory["requested_modules"])
    nodes = [n for n in inventory["nodes"] if n.split("::", 1)[0] in modules]
    inputs["focused_collection"] = {
        "phase": "COLLECT_ONLY", "source_commit": source["commit"], "exit_code": 0,
        "collection_failed": False, "adverse_collection": [], "module_blobs": modules,
        "nodes": nodes, "report_sha256": sha(report_raw), "log_sha256": sha(log_raw),
        "python": inventory["python"], "pytest": inventory["pytest"]}
    focused_added = review["focused_case_extension"]["added_nodes"]
    review["focused_collection"] = {
        "source_commit": source["commit"], "phase": "COLLECT_ONLY_NOT_RUNTIME_EXECUTION",
        "historical_cases": gen.FROZEN_CASES, "historical_nodes_sha256": gen.FROZEN_NODES,
        "current_cases": len(nodes), "current_nodes_sha256": gen.canonical_digest(nodes),
        "added_cases": len(focused_added), "added_nodes_sha256": gen.canonical_digest(focused_added),
        "module_blobs": modules, "report_sha256": sha(report_raw), "log_sha256": sha(log_raw),
        "python": inventory["python"], "pytest": inventory["pytest"]}
    gen.reviewed_collection(inputs, review, source, modules, inputs["controls"][gen.RUNNER])
    save(output / "source-inputs.json", inputs)
    save(output / "reviewed-source-manifest.json", review)
    receipt = {"status": "ACTUAL_NEW_COLLECTION_JOINED_NOT_RUNTIME_EXECUTION", "source": source["commit"],
               "collection_directory": str(collection_dir), "external_directory": str(external_dir),
               "requested_modules": 369, "collected_cases": len(inventory["nodes"]), "external_cases": 33,
               "prior_source": PRIOR_SOURCE, "prior_inventory_sha256": sha(prior_raw), "prior_nodes_retained": 14718,
               "added_module": NEW_MODULE, "added_cases": 25, "focused_cases": len(nodes),
               "focused_sha256": gen.canonical_digest(nodes), "report_sha256": sha(report_raw),
               "log_sha256": sha(log_raw), "external_report_sha256": sha(external_report),
               "external_log_sha256": sha(external_log),
               "inputs_sha256": sha((output / "source-inputs.json").read_bytes()),
               "review_file_sha256": sha((output / "reviewed-source-manifest.json").read_bytes()),
               "review_manifest_sha256": gen.canonical_digest(review)}
    save(output / "collection-join.json", receipt)
    print(json.dumps(receipt, indent=2))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--generator", type=Path, required=True)
    parser.add_argument("--generator-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--primary", type=Path)
    parser.add_argument("--postimages", type=Path)
    parser.add_argument("--join-collection", type=Path)
    parser.add_argument("--external-collection", type=Path)
    parser.add_argument("--prior-inventory", type=Path)
    args = parser.parse_args()
    gen = load_generator(args.generator, args.generator_sha256)
    if args.join_collection:
        assert args.external_collection and args.prior_inventory
        join(args.output, args.join_collection, args.external_collection, args.prior_inventory,
             gen, args.generator_sha256)
    else:
        assert args.primary and args.postimages
        prepare(args.output, args.primary, args.postimages, gen, args.generator_sha256)


if __name__ == "__main__":
    main()
