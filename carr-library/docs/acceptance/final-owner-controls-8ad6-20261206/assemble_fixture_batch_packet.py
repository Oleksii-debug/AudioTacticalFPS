"""Prepare the three received fixture corrections against the accepted f921 packet.

This program reads actual primary commit metadata and qualified raw postimages.
It never changes source checkouts or refs, and never invokes tests or a binder.
The prepare phase deliberately removes the old collection binding. Only join
can bind the designated new source's own successful collection originals.
"""
import argparse
import base64
import hashlib
import importlib.util
import json
import re
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKETS = HERE.parent
PRIOR = PACKETS / "session-settlement-f921-packet"
PRIOR_SOURCE = "f9217cfcffeeb334183ad1d571b83bb01010f947"
PRIOR_TREE = "2818afbbbae786ccfe74806a87159ea213df5cd1"
PRIOR_INPUT_SHA = "28dc7812721581566d815a1a2ff3a0a63b44e2d873d39f4e484de407f6f621ad"
PRIOR_REVIEW_SHA = "b91f895bbd468415ae23aaa3dfe4e748be6db475a6b57edf4bdfd987d40a5cb1"
PRIOR_INVENTORY_SHA = "1b168c1434046e35ba4cc138476c4bde09e99461175342d4516fb708ee6eb144"
GENERATOR_SHA = "3f37c1bf5d9bc7788cac06d94dd921d50515b5579344136ca2f2cbe4a2745064"
CURRENT_DRIVER = "31dc0af937c946d2cca84ba129e4897b1713968d"
PLANNING_MODULE = "tests/assistant/test_planning_handlers.py"
ATTESTATION_MODULE = "tests/citations/test_res10_attestation_cancellation.py"
INDEPENDENT_REVIEW_MODULE = "tests/security/test_independent_review_boundaries.py"
PLANNING_PATH = "carr-library/" + PLANNING_MODULE
ATTESTATION_PATH = "carr-library/" + ATTESTATION_MODULE
INDEPENDENT_REVIEW_PATH = "carr-library/" + INDEPENDENT_REVIEW_MODULE
PLANNING_BEFORE = "3178c8149f24cc820848ac0f3f77220a18de8056"
PLANNING_AFTER = "a14ce57eaf5ec23ce5354934d5ba5130775d418a"
ATTESTATION_BEFORE = "079cc2f235548dfd1bf32aff4b8d8238cd261d8a"
ATTESTATION_AFTER = "05080ec153b7458ad17c659a51556246d72b09f5"
INDEPENDENT_REVIEW_BEFORE = "0b2a6b987947d7c9b43de8af03082cc69c1084e3"
PLANNING_CANDIDATE = "74cce665374dd057f0366b5bd2f590bb5775c21e"
PLANNING_MERGE = "a5601aed1a2cb7f46eca1a5df5cba4fbe182aa76"
PLANNING_TREE = "d89d935730e663790d07a887407057646669e40b"
ATTESTATION_CANDIDATE = "d88574a5ba2d69022e5cb0c6cf7edc06b771f1c7"
ATTESTATION_CANDIDATE_TREE = "1cc51f5ce972d3e2f4b8822a15c0d6cc17d4cca5"
ATTESTATION_MERGE = "e6779df021e53c6b85315e7c269cf039ed415663"
ATTESTATION_MERGE_TREE = "2448d790528b261555d234829c3a3fb56a62a7b1"
EXPECTED_PATHS = (PLANNING_PATH, ATTESTATION_PATH, INDEPENDENT_REVIEW_PATH)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path, value):
    with path.open("x", encoding="ascii", newline="\n") as stream:
        stream.write(json.dumps(value, ensure_ascii=True, separators=(",", ":")) + "\n")


def load_generator(path, expected_sha):
    assert expected_sha == GENERATOR_SHA == sha(path.read_bytes()), "Unreviewed generator bytes"
    spec = importlib.util.spec_from_file_location("reviewed_fixture_batch_successor", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.CURRENT_DRIVER_BLOB == CURRENT_DRIVER
    return module


def prior_packet(gen):
    raw = (PRIOR / "source-inputs.json").read_bytes()
    assert sha(raw) == PRIOR_INPUT_SHA
    inputs = json.loads(raw)
    review = read(PRIOR / "reviewed-source-manifest.json")
    assert gen.canonical_digest(review) == PRIOR_REVIEW_SHA
    assert inputs["source"]["commit"] == PRIOR_SOURCE
    assert inputs["source"]["tree"] == PRIOR_TREE
    assert len(inputs["source_chain"]) == 42
    assert len(inputs["source_entries"]) == 6130
    return inputs, review


def prepare(output, primary_path, postimages_path, gen, generator_sha):
    assert not output.exists(), "Use a new owned packet directory"
    inputs, review = prior_packet(gen)
    previous_chain = list(inputs["source_chain"])
    previous_focus = inputs["focused_collection"]
    previous_module_delta = dict(review["focused_module_delta"])
    before_entries = dict(inputs["source_entries"])
    primary = read(primary_path)
    assert primary["schema"] == "resonance.fixture-batch-composer-primary-delta-inputs/1"
    assert primary["previous_source"] == PRIOR_SOURCE
    metadata, receivers = primary["metadata"], primary["receivers"]
    assert len(receivers) == 3
    assert [row["kind"] for row in receivers] == ["planning", "attestation", "independent_review"]
    assert [row["path"] for row in receivers] == list(EXPECTED_PATHS)
    planning, attestation, independent_review = receivers
    assert planning["pr"] == 2544
    assert planning["candidate"] == PLANNING_CANDIDATE
    assert planning["merge_commit"] == PLANNING_MERGE
    assert planning["before"] == PLANNING_BEFORE and planning["after"] == PLANNING_AFTER
    assert attestation["before"] == ATTESTATION_BEFORE
    assert attestation["pr"] == 2545 and attestation["after"] == ATTESTATION_AFTER
    assert attestation["candidate"] == ATTESTATION_CANDIDATE
    assert attestation["merge_commit"] == ATTESTATION_MERGE
    assert independent_review["before"] == INDEPENDENT_REVIEW_BEFORE
    assert isinstance(independent_review["pr"], int) and independent_review["pr"] > 0
    assert re.fullmatch(r"[0-9a-f]{40}", independent_review["after"])
    assert independent_review["after"] != INDEPENDENT_REVIEW_BEFORE
    assert primary["source"] == independent_review["merge_commit"]
    for key, record in metadata.items():
        assert set(record) == {"commit", "tree", "parents"} and record["commit"] == key
        assert re.fullmatch(r"[0-9a-f]{40}", key)
        assert re.fullmatch(r"[0-9a-f]{40}", record["tree"])
        assert all(re.fullmatch(r"[0-9a-f]{40}", parent) for parent in record["parents"])
    assert metadata[PLANNING_CANDIDATE] == {
        "commit": PLANNING_CANDIDATE, "tree": PLANNING_TREE, "parents": [PRIOR_SOURCE]}
    assert metadata[PLANNING_MERGE] == {
        "commit": PLANNING_MERGE, "tree": PLANNING_TREE,
        "parents": [PRIOR_SOURCE, PLANNING_CANDIDATE]}
    assert metadata[ATTESTATION_CANDIDATE] == {
        "commit": ATTESTATION_CANDIDATE, "tree": ATTESTATION_CANDIDATE_TREE,
        "parents": [PRIOR_SOURCE]}
    assert metadata[ATTESTATION_MERGE] == {
        "commit": ATTESTATION_MERGE, "tree": ATTESTATION_MERGE_TREE,
        "parents": [PLANNING_MERGE, ATTESTATION_CANDIDATE]}
    assert metadata[primary["source"]]["parents"] == [ATTESTATION_MERGE, independent_review["candidate"]]
    postimages = {row["path"]: row["after"] for row in receivers}
    publication = read(postimages_path)
    assert publication["previous_source"] == PRIOR_SOURCE
    assert len(publication["files"]) == 3
    assert {row["path"]: row["expected_blob"] for row in publication["files"]} == postimages
    raw_postimages = {}
    for row in publication["files"]:
        assert row["mode"] == "100644" and row["type"] == "blob"
        data = row["content"].encode("utf-8")
        assert gen.blob(data) == row["expected_blob"]
        raw_postimages[row["path"]] = data
    assert len(primary["source_delta"]) == 3
    assert {row["path"]: row["new"] for row in primary["source_delta"]} == postimages
    for row in primary["source_delta"]:
        assert row["mode"] == "100644" and before_entries[row["path"]] == row["old"]
    entries = dict(before_entries)
    parent_maps = {PRIOR_SOURCE: before_entries}
    previous_commit = PRIOR_SOURCE
    for row in receivers:
        commit, candidate = row["merge_commit"], row["candidate"]
        record = dict(metadata[commit])
        assert record["parents"] == [previous_commit, candidate]
        candidate_record = metadata[candidate]
        assert len(candidate_record["parents"]) == 1
        candidate_parent = candidate_record["parents"][0]
        assert candidate_parent in parent_maps
        candidate_entries = dict(parent_maps[candidate_parent])
        assert candidate_entries[row["path"]] == row["before"]
        candidate_entries[row["path"]] = row["after"]
        assert gen.reconstruct_trees(candidate_entries)[""] == candidate_record["tree"]
        before = dict(entries)
        assert before[row["path"]] == row["before"]
        entries[row["path"]] = row["after"]
        record["delta"] = gen.difference(before, entries)
        assert record["delta"] == {row["path"]: {"before": row["before"], "after": row["after"]}}
        assert not set(record["delta"]) & set(gen.CONTROLS)
        record["merge_parents"] = [candidate_record]
        record["map_sha256"] = gen.canonical_digest([[p, entries[p]] for p in sorted(entries)])
        assert gen.reconstruct_trees(entries)[""] == record["tree"]
        inputs["source_chain"].append(record)
        parent_maps[commit] = dict(entries)
        previous_commit = commit
    assert inputs["source_chain"][:42] == previous_chain
    assert len(inputs["source_chain"]) == 45 and len(entries) == 6130
    assert set(gen.difference(before_entries, entries)) == set(EXPECTED_PATHS)
    assert all(entries[p] == before_entries[p] for p in gen.CONTROLS)
    trees = gen.reconstruct_trees(entries)
    assert trees[""] == primary["root_tree"] == metadata[primary["source"]]["tree"]
    assert trees["carr-library"] == primary["product_tree"]
    source = dict(metadata[primary["source"]])
    source["product_tree"] = trees["carr-library"]
    inputs["source"], inputs["source_entries"] = source, entries
    # All three raw changes are fixtures. The accepted production bytes and driver
    # remain unchanged, including the driver's already reviewed exact inverse.
    assert len(inputs["changed_production_files"]) == 77
    for path, row in inputs["changed_production_files"].items():
        data = row["content"].encode("utf-8") if row["encoding"] == "utf-8" else base64.b64decode(row["content"], validate=True)
        assert gen.blob(data) == row["blob"] == entries[path]
    driver = inputs["driver_postimage"].encode("utf-8")
    assert gen.blob(driver) == entries[gen.DRIVER_PATH] == CURRENT_DRIVER
    historical = gen.historical_driver_bytes(driver)
    assert gen.blob(historical) == gen.OLD_DRIVER_BLOB
    assert review["driver_change"]["after"] == CURRENT_DRIVER
    assert review["driver_change"]["after_sha256"] == sha(driver)
    modules = {p: entries["carr-library/" + p] for p in previous_focus["module_blobs"]}
    assert len(modules) == 69 and ATTESTATION_MODULE not in modules
    assert INDEPENDENT_REVIEW_MODULE not in modules
    assert gen.difference(previous_focus["module_blobs"], modules) == {
        PLANNING_MODULE: {"before": PLANNING_BEFORE, "after": PLANNING_AFTER}}
    historical_modules = gen.literal(inputs["controls"][gen.RUNNER], "MODULES")
    assert historical_modules[PLANNING_MODULE] == PLANNING_BEFORE
    module_delta = gen.difference(historical_modules, modules)
    assert module_delta == {
        **previous_module_delta,
        PLANNING_MODULE: {"before": PLANNING_BEFORE, "after": PLANNING_AFTER}}
    assert len(module_delta) == 5
    depth = 20 + len(inputs["source_chain"]) + 1
    assert depth == 66 and len(gen.source_pins(entries)) == 2667
    assert review["ordinary_additions"] == gen.EXPECTED_ORDINARY_ADDITIONS
    workflow = gen.transform_current_workflow(inputs["controls"][gen.WORKFLOW], depth,
                                              review["focused_case_extension"], review["ordinary_additions"])
    assert gen.transform_current_workflow(workflow, depth, review["focused_case_extension"],
                                          review["ordinary_additions"], reverse=True) == inputs["controls"][gen.WORKFLOW]
    allocation = {}
    for mode, expected in (("source", 300), ("installed", 331)):
        previous = gen.ordinary_selection(inputs["controls"][gen.WORKFLOW], mode)[2]
        selected = gen.ordinary_selection(workflow, mode)[2]
        assert len(selected) == len(set(selected)) == expected
        assert PLANNING_MODULE not in selected and ATTESTATION_MODULE not in selected
        assert INDEPENDENT_REVIEW_MODULE not in selected
        allocation[mode] = {"previous_count": len(previous), "current_count": len(selected),
                            "previous_selector_sha256": gen.canonical_digest(previous),
                            "current_selector_sha256": gen.canonical_digest(selected)}
    assert allocation == review["ordinary_allocation"]
    review.update(source=source, source_chain=inputs["source_chain"],
                  source_delta=gen.difference(inputs["baseline_entries"], entries),
                  checkout_depth=depth, focused_module_delta=module_delta)
    assert len(review["source_delta"]) == 275
    assert len(gen.difference(gen.source_pins(inputs["baseline_entries"]), gen.source_pins(entries))) == 194
    inputs.pop("focused_collection")
    review.pop("focused_collection")
    output.mkdir()
    save(output / "source-inputs-unbound.json", inputs)
    save(output / "reviewed-source-manifest-unbound.json", review)
    save(output / "primary-inputs.json", primary)
    save(output / "qualified-postimages.json", publication)
    summary = {"status": "SOURCE_MAP_PREPARED_AWAITING_ACTUAL_NEW_COLLECTION", "source": source,
               "prior_source": PRIOR_SOURCE, "prior_input_sha256": PRIOR_INPUT_SHA,
               "retained_prefix_steps": 42, "source_chain": 45, "checkout_depth": depth,
               "source_files": len(entries), "source_delta": len(review["source_delta"]),
               "production_delta": 77, "source_pins": 2667, "ordinary_allocation": allocation,
               "focused_module_delta": module_delta, "generator_sha256": generator_sha,
               "source_map_sha256": gen.canonical_digest([[p, entries[p]] for p in sorted(entries)]),
               "fixture_postimages": {p: {"blob": postimages[p], "bytes": len(raw), "sha256": sha(raw)}
                                      for p, raw in raw_postimages.items()},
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
    assert not any((output / name).exists() for name in (
        "source-inputs.json", "reviewed-source-manifest.json", "collection-join.json"))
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
    assert prior["source"] == PRIOR_SOURCE and len(prior["nodes"]) == 14743
    assert inventory["requested_modules"] == prior["requested_modules"]
    assert inventory["nodes"] == prior["nodes"]
    assert inventory["module_counts"] == prior["module_counts"]
    assert inventory["module_counts"][PLANNING_MODULE] == 42
    assert ATTESTATION_MODULE not in inventory["requested_modules"]
    assert INDEPENDENT_REVIEW_MODULE not in inventory["requested_modules"]
    assert gen.difference(prior["module_blobs"], inventory["module_blobs"]) == {
        PLANNING_MODULE: {"before": PLANNING_BEFORE, "after": PLANNING_AFTER}}
    previous_inputs, previous_review = prior_packet(gen)
    modules = {p: entries["carr-library/" + p] for p in gen.literal(inputs["controls"][gen.RUNNER], "MODULES")}
    assert set(modules) <= set(inventory["requested_modules"])
    nodes = [n for n in inventory["nodes"] if n.split("::", 1)[0] in modules]
    assert nodes == previous_inputs["focused_collection"]["nodes"] and len(nodes) == 3566
    assert review["focused_case_extension"] == previous_review["focused_case_extension"]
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
               "prior_source": PRIOR_SOURCE, "prior_inventory_sha256": sha(prior_raw), "prior_nodes_retained": 14743,
               "added_modules": [], "added_cases": 0, "focused_cases": len(nodes),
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
