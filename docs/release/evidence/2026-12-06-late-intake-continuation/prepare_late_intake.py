"""Finite continuation of the accepted f8bb source packet.

This program edits only new owned preparation files. It does not collect tests,
execute tests or controls, create Git objects/refs, run a binder, or freeze a
consumer. Future identities enter only through root's hash-pinned manifests.
"""
from __future__ import annotations

import argparse
import ast
import base64
from collections import Counter
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import re

PRIOR_SOURCE = "f8bbfd126940ae02a6b8c641ee86dc44bf97b3c6"
PRIOR_TREE = "24ac9a71e6b63464d3775bea87e33b84ccae1185"
PRIOR_PRODUCT = "1b7324a073683c8b303f01796bf087055c9b40b7"
BASE_GENERATOR_SHA = "b1168bea2b501406ac11bf3dfaae2e5ad2cde978020335ee915c139cb068b95e"
PRIOR_INPUT_SHA = "634cc83d00b6902ee13fbbcdb464a2d88f6f5e837285477b9eb836dae36db0cc"
PRIOR_REVIEW_FILE_SHA = "7dac9ab011a7f10747788d44f0bfbd39263359cfd0311ee8d937c244f0cfb8d1"
PRIOR_REVIEW_SHA = "8a1f10eafaef0aa2c75f37fcb3b2e187dc6f520014db587d770b39bcec5a33f1"
PRIOR_INVENTORY_SHA = "2b3d8a5b5dd9676a7d35272fcd1b45b997f397fd108abe12ccc1af14005ef64b"
PRIOR_REPORT_SHA = "54d81a8428fa1067394ecd76fd299acaaef6777a9305ca8c9b6e1784f7e8b285"
PRIOR_LOG_SHA = "3bc031173a753cc81e888f7bf5b4e4db5826537e922da2b6f1befb11352ee33f"
SOURCE_CONTROLS = {
    ".github/scripts/canonical_product_source_binding.ps1": "bd91707ec7846700561793b6fcc0ac7855e024fb",
    ".github/scripts/run_canonical_focused_cohort.py": "3c9d294f4ae371c1dbd2082d9cf2e0d1785032b5",
    ".github/workflows/resonance-owner-install.yml": "0ef786e70f25f78083173453f9a0c4d47e217367",
}
PRIOR_GENERATED_CONTROLS = {
    ".github/scripts/canonical_product_source_binding.ps1": "a60e842c0f8d469c55e6cd4829de4629a8d1ff63",
    ".github/scripts/run_canonical_focused_cohort.py": "e077e111c100da50167735c7e068e19806b70526",
    ".github/workflows/resonance-owner-install.yml": "5a076e8e00e214344c6cb07df09ae89a92253b38",
}
DRIVER = "carr-library/scripts/ci_check.py"
DRIVER_BLOB = "31dc0af937c946d2cca84ba129e4897b1713968d"
BULK = "carr-library/scripts/installed_bulk_qualification.py"
BULK_BLOB = "d25827c51f633d9e68fc3654bd16bf343d731fd7"
BULK_CURRENT_BLOB = "714507bc0cd318c9030e553a3bf26dfe0aa4a5e6"
FOCUSED_SHA = "197ec6363bf3a1fd87ec8973af71f0ed434a4722297f9579a3044e26376c98fa"
EXTERNAL_MODULE = ".github/scripts/test_windows_nvda_audio_sessions.py"
EXTERNAL_NODES_SHA = "9fd13cddedf22c7f12ee373c43475fd6b4012342e043b3a38aa8f21751e65276"
REQUIRED_NEW_UNITS = (
    "tests/extract/test_res10_html_admission.py",
    "tests/extract/test_res10_mime_admission.py",
    "tests/ui/test_res13_query_locale.py",
    "tests/test_res08_prepare_cancellation.py",
)
KNOWN_CHANGED_COLLECTION = frozenset((
    "tests/assistant/test_res09_chunk_separators.py",
    "tests/assistant/test_res09_qwen_receipt_json.py",
    "tests/assistant/test_res09_qwen_control_preflight.py",
    "tests/loopback/test_translation_local_adapter.py",
    "tests/loopback/test_translation_qwen_adapter.py",
    "tests/loopback/test_translation_schema_convergence.py",
    "tests/ui/probe_workspace_shell.py",
    "tests/audio/test_media_conversion.py",
))
PRODUCTION_PREFIXES = ("carr-library/src/carr_library/", "carr-library/bootstrap/")
ELECTION_SCHEMA = "resonance.final-late-intake-election/1"
PRIMARY_SCHEMA = "resonance.final-late-intake-primary/1"
POSTIMAGES_SCHEMA = "resonance.final-late-intake-postimages/1"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def canonical(value):
    # Same insertion-order serialization as the accepted b116 generator.
    return sha(json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode("ascii"))


def safe_path(path):
    require(isinstance(path, str) and path and "\\" not in path and "\0" not in path
            and all(part not in ("", ".", "..", ".git") for part in path.split("/")),
            "Unsafe finite manifest path")
    return path


def oid(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{40}", value), "Invalid Git object ID")
    return value


def read(path):
    return json.loads(path.read_bytes())


def pinned_json(path, expected):
    raw = path.read_bytes()
    require(re.fullmatch(r"[0-9a-f]{64}", expected or "") and sha(raw) == expected,
            "Root-frozen input hash changed: " + str(path))
    require(len(raw) < 16 * 1024 * 1024, "Finite input is unexpectedly large")
    return json.loads(raw)


def save(path, value):
    with path.open("x", encoding="ascii", newline="\n") as stream:
        stream.write(json.dumps(value, ensure_ascii=True, separators=(",", ":")) + "\n")


def literal_assignment(text, name):
    rows = [node for node in ast.parse(text).body if isinstance(node, ast.Assign)
            and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == name]
    require(len(rows) == 1, "Expected one named literal: " + name)
    return rows[0]


def json_assignment(text, name):
    node = literal_assignment(text, name)
    require(isinstance(node.value, ast.Call) and len(node.value.args) == 1
            and isinstance(node.value.func, ast.Attribute)
            and isinstance(node.value.func.value, ast.Name)
            and node.value.func.value.id == "json" and node.value.func.attr == "loads",
            "Expected the unchanged json.loads literal")
    return json.loads(ast.literal_eval(node.value.args[0])), ast.get_source_segment(text, node)


def election(path, expected):
    value = pinned_json(path, expected)
    require(value["schema"] == ELECTION_SCHEMA and value["previous_source"] == PRIOR_SOURCE,
            "Wrong finite source election")
    oid(value["source"])
    require(value["source"] != PRIOR_SOURCE and value["root_election"], "Future source is not elected")
    additions = value["ordinary_appends"]
    require(isinstance(additions, list) and len(additions) == 4, "Exactly four elected whole units required")
    require(tuple(row["module"] for row in additions) == REQUIRED_NEW_UNITS,
            "The four elected unit modules/order changed")
    require(additions[-1]["blob"] == "90f9980dc7b1ff891cd0c1ce11478c7cff144fdb",
            "The qualified Stop unit postimage changed")
    names = []
    for row in additions:
        require(set(row) == {"module", "blob"}, "Case counts are not election inputs")
        module = safe_path(row["module"])
        require(module.startswith("tests/") and module.endswith(".py"), "Only whole unit modules")
        oid(row["blob"])
        names.append(module)
    require(len(names) == len(set(names)), "Repeated ordinary append")
    allowed = value["allowed_source_paths"]
    require(allowed == sorted(set(allowed)) and allowed, "Root must freeze the exact finite path set")
    for path in allowed:
        safe_path(path)
    changed = value["changed_collection_modules"]
    require(changed == sorted(set(changed)) and KNOWN_CHANGED_COLLECTION <= set(changed),
            "Changed existing collection modules must be explicitly elected")
    require(not set(changed) & set(names), "Changed and newly selected modules overlap")
    for module in changed:
        require(safe_path(module).endswith(".py") and "carr-library/" + module in allowed,
                "A changed collection module is outside the frozen path set")
    return value


def extended_generator(base_path, elected):
    original = base_path.read_bytes()
    require(sha(original) == BASE_GENERATOR_SHA, "Expected the accepted exact b116 generator")
    text = original.decode("utf-8")
    old, old_line = json_assignment(text, "EXPECTED_ORDINARY_ADDITIONS")
    body = ast.literal_eval(literal_assignment(text, "BODY").value)
    inside, inside_line = json_assignment(body.replace("@CONFIG@", "'{}'"), "EXPECTED_ORDINARY_ADDITIONS")
    require(old == inside and old_line == inside_line and text.count(old_line) == 2,
            "The outer and embedded tables must be identical")
    require(len(old["source"]) == 32 and len(old["installed"]) == 33, "Prior appended-table cardinality changed")
    new = copy.deepcopy(old)
    append = elected["ordinary_appends"]
    for mode in ("source", "installed"):
        require(not {row["module"] for row in old[mode]} & {row["module"] for row in append},
                "New unit was already in the appended table")
        new[mode].extend(copy.deepcopy(append))
    encoded = json.dumps(new, ensure_ascii=True, separators=(",", ":"))
    new_line = "EXPECTED_ORDINARY_ADDITIONS = json.loads(" + json.dumps(encoded, ensure_ascii=True) + ")"
    before_guard = '(32 if mode == "source" else 33)'
    after_guard = '(%d if mode == "source" else %d)' % (len(new["source"]), len(new["installed"]))
    require(text.count(before_guard) == 4, "Expected exactly four prior cardinality guards")
    changed = text.replace(old_line, new_line).replace(before_guard, after_guard)
    require(changed.count(new_line) == 2 and changed.count(after_guard) == 4, "Finite replacement cardinality differs")
    require(changed.replace(new_line, old_line).replace(after_guard, before_guard) == text,
            "Generator full-byte inverse differs")
    compile(changed, "late-intake-generator", "exec", dont_inherit=True)
    new_body = ast.literal_eval(literal_assignment(changed, "BODY").value)
    compile(new_body.replace("@CONFIG@", "'{}'"), "late-intake-embedded-binder", "exec", dont_inherit=True)
    return changed.encode("utf-8"), new


def load_generator(path, expected):
    require(sha(path.read_bytes()) == expected, "Prepared generator identity changed")
    spec = importlib.util.spec_from_file_location("finite_late_intake_generator", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    require(module.CURRENT_DRIVER_BLOB == DRIVER_BLOB, "Unrelated driver amendment")
    return module


def prior_packet(directory, gen):
    inputs = pinned_json(directory / "packet/source-inputs.json", PRIOR_INPUT_SHA)
    review = pinned_json(directory / "packet/reviewed-source-manifest.json", PRIOR_REVIEW_FILE_SHA)
    require(canonical(review) == PRIOR_REVIEW_SHA, "Prior review identity changed")
    require(inputs["source"]["commit"] == PRIOR_SOURCE and inputs["source"]["tree"] == PRIOR_TREE
            and inputs["source"]["product_tree"] == PRIOR_PRODUCT, "Prior source identity changed")
    require(len(inputs["source_chain"]) == 53 and len(inputs["source_entries"]) == 6132
            and len(inputs["changed_production_files"]) == 78, "Prior actual map differs")
    require(len(inputs["focused_collection"]["module_blobs"]) == 69
            and len(inputs["focused_collection"]["nodes"]) == 3566
            and canonical(inputs["focused_collection"]["nodes"]) == FOCUSED_SHA, "Prior focused identity differs")
    require({path: inputs["source_entries"][path] for path in SOURCE_CONTROLS} == SOURCE_CONTROLS,
            "Source controls were replaced by an unpublished candidate")
    for path, digest in SOURCE_CONTROLS.items():
        require(git_blob(inputs["controls"][path].encode("utf-8")) == digest, "Historical control text differs")
    for path, digest in PRIOR_GENERATED_CONTROLS.items():
        require(git_blob((directory / "controls" / path).read_bytes()) == digest,
                "The actual f8bb generated prefix baseline changed")
    inventory = pinned_json(directory / "product-collection/source-inventory.json", PRIOR_INVENTORY_SHA)
    report = pinned_json(directory / "product-collection/pytest-collection.json", PRIOR_REPORT_SHA)
    require(sha((directory / "product-collection/collection-original.log").read_bytes()) == PRIOR_LOG_SHA,
            "The prior original collection log changed")
    require(inventory["source"] == PRIOR_SOURCE and len(inventory["requested_modules"]) == 371
            and len(inventory["nodes"]) == 14778 and inventory["nodes"] == sorted(report["nodes"]),
            "Prior actual 371/14778 collection changed")
    return inputs, review, inventory, report


def delta_rows(rows, entries, allowed):
    delta = {}
    for row in rows:
        path, before, after = row["path"], row["old"], row["new"]
        require(path in allowed and path not in delta and row["mode"] == "100644"
                and row.get("type", "blob") == "blob", "Unowned source delta or mode change")
        require(entries.get(path) == before and after != before, "Source delta preimage differs")
        delta[path] = {"before": before, "after": oid(after)}
    return delta


def apply_delta(entries, delta):
    result = dict(entries)
    for path, change in delta.items():
        require(result.get(path) == change["before"], "Delta replay changed")
        result[path] = change["after"]
    return result


def reviewed_bulk(raw):
    require(git_blob(raw) == BULK_CURRENT_BLOB, "The qualified bulk postimage changed")
    text = raw.decode("utf-8")
    cases = literal_assignment(text, "EXPECTED_CASES")
    total = literal_assignment(text, "EXPECTED_TOTAL")
    require(ast.literal_eval(cases.value) == {"A": 7112, "B": 126}
            and ast.literal_eval(total.value) == 7238, "The elected bulk arithmetic changed")
    current_cases = ast.get_source_segment(text, cases)
    current_total = ast.get_source_segment(text, total)
    require(text.count(current_cases) == text.count(current_total) == 1,
            "Bulk declarations are ambiguous")
    original = text.replace(current_cases, "EXPECTED_CASES = {'A': 7112, 'B': 121}")
    original = original.replace(current_total, "EXPECTED_TOTAL = 7233")
    require(git_blob(original.encode("utf-8")) == BULK_BLOB,
            "The complete bulk inverse must preserve every other byte and selector")
    return {"before": BULK_BLOB, "after": BULK_CURRENT_BLOB,
            "inverse": "EXACT_TWO_DECLARATIONS_ONLY", "A": 7112,
            "previous_B": 121, "current_B": 126, "previous_total": 7233, "current_total": 7238}


def prepare(args, elected, gen, additions):
    require(not args.output.exists(), "Use a fresh owned packet directory")
    inputs, review, prior_inventory, _ = prior_packet(args.prior_evidence, gen)
    original_chain = copy.deepcopy(inputs["source_chain"])
    old_focus = copy.deepcopy(inputs["focused_collection"])
    before_entries = dict(inputs["source_entries"])
    primary = pinned_json(args.primary, args.primary_sha256)
    publication = pinned_json(args.postimages, args.postimages_sha256)
    require(primary["schema"] == PRIMARY_SCHEMA and publication["schema"] == POSTIMAGES_SCHEMA,
            "Wrong root-frozen manifest schema")
    require(primary["previous_source"] == publication["previous_source"] == PRIOR_SOURCE
            and primary["source"] == publication["source"] == elected["source"] == args.expected_source,
            "Actual source election disagrees")
    allowed = set(elected["allowed_source_paths"])
    final_delta = delta_rows(primary["source_delta"], before_entries, allowed)
    require(set(final_delta) == allowed, "Root's finite path set is not exact")
    protected = set(SOURCE_CONTROLS) | {DRIVER, EXTERNAL_MODULE}
    protected.update("carr-library/" + path for path in old_focus["module_blobs"])
    require(not allowed & protected, "Focused cohort, driver, external probe, or source controls changed")
    require(final_delta.get(BULK) == {"before": BULK_BLOB, "after": BULK_CURRENT_BLOB},
            "Only the elected two-declaration bulk correction is permitted")
    rows = publication["files"]
    require(len(rows) == len(final_delta) and {row["path"] for row in rows} == set(final_delta),
            "Qualified postimages do not cover the exact finite delta")
    raw_postimages = {}
    for row in rows:
        path = row["path"]
        require(row["mode"] == "100644" and row["type"] == "blob" and path not in raw_postimages,
                "Invalid qualified source file")
        raw = row["content"].encode("utf-8")
        require(git_blob(raw) == row["expected_blob"] == final_delta[path]["after"],
                "Qualified source postimage hash changed")
        raw_postimages[path] = raw
    bulk_review = reviewed_bulk(raw_postimages[BULK])
    metadata, steps = primary["metadata"], primary["steps"]
    require(steps and steps[-1]["commit"] == args.expected_source, "Missing actual source continuation")
    for key, record in metadata.items():
        require(set(record) == {"commit", "tree", "parents"} and oid(key) == record["commit"],
                "Invalid actual metadata shape")
        oid(record["tree"])
        require(record["parents"] and len(record["parents"]) == len(set(record["parents"])), "Invalid parents")
        for parent in record["parents"]:
            oid(parent)
    entries, previous = dict(before_entries), PRIOR_SOURCE
    known_maps = {PRIOR_SOURCE: dict(before_entries)}
    seen = {row["commit"] for row in original_chain}
    for step in steps:
        commit = oid(step["commit"])
        require(commit not in seen and step["kind"] == "receiver", "Only actual finite receiver descendants")
        record = copy.deepcopy(metadata[commit])
        require(record["parents"][0] == previous and len(record["parents"]) in (1, 2),
                "The accepted source prefix is not retained")
        delta = delta_rows(step["delta"], entries, allowed)
        require(delta, "No new owner join or synthetic empty source step is elected")
        if len(record["parents"]) == 2:
            candidate = metadata[record["parents"][1]]
            require(len(candidate["parents"]) == 1 and candidate["parents"][0] in known_maps,
                    "Candidate must be an actual child of a verified source map")
            base = known_maps[candidate["parents"][0]]
            candidate_delta = delta_rows(step.get("candidate_delta", step["delta"]), base, allowed)
            candidate_entries = apply_delta(base, candidate_delta)
            require(gen.reconstruct_trees(candidate_entries)[""] == candidate["tree"], "Candidate tree differs")
            known_maps[candidate["commit"]] = candidate_entries
        before = entries
        entries = apply_delta(before, delta)
        require(gen.difference(before, entries) == delta and gen.reconstruct_trees(entries)[""] == record["tree"],
                "Actual receiver tree does not reconstruct")
        record["delta"] = delta
        record["merge_parents"] = [metadata[parent] for parent in record["parents"][1:]]
        record["map_sha256"] = canonical([[path, entries[path]] for path in sorted(entries)])
        inputs["source_chain"].append(record)
        known_maps[commit], previous = dict(entries), commit
        seen.add(commit)
    require(inputs["source_chain"][:53] == original_chain and gen.difference(before_entries, entries) == final_delta,
            "Historical source rows or complete finite delta changed")
    added_paths = {path for path, value in final_delta.items() if value["before"] is None}
    require(len(entries) == 6132 + len(added_paths), "Unexpected source deletion")
    tree = gen.reconstruct_trees(entries)
    require(tree[""] == primary["root_tree"] == metadata[args.expected_source]["tree"]
            and tree["carr-library"] == primary["product_tree"], "Final source tree disagrees")
    source = dict(metadata[args.expected_source]); source["product_tree"] = tree["carr-library"]
    inputs["source"], inputs["source_entries"] = source, entries
    for path in final_delta:
        if path.startswith(PRODUCTION_PREFIXES):
            if entries[path] == inputs["baseline_entries"].get(path):
                inputs["changed_production_files"].pop(path, None)
            else:
                inputs["changed_production_files"][path] = {"blob": entries[path], "encoding": "utf-8",
                                                           "content": raw_postimages[path].decode("utf-8")}
    descriptors = {}
    for path, row in inputs["changed_production_files"].items():
        raw = row["content"].encode("utf-8") if row["encoding"] == "utf-8" else base64.b64decode(row["content"], validate=True)
        require(git_blob(raw) == row["blob"] == entries[path], "Production postimage identity differs")
        descriptors[path] = {"blob": row["blob"], "bytes": len(raw), "sha256": sha(raw)}
    baseline_production = {p:v for p,v in inputs["baseline_entries"].items() if p.startswith(PRODUCTION_PREFIXES)}
    production = {p:v for p,v in entries.items() if p.startswith(PRODUCTION_PREFIXES)}
    production_delta = gen.difference(baseline_production, production)
    require(set(production_delta) == set(descriptors) and set(production) == set(baseline_production)
            and len(production) == 566 and sum(path.endswith(".py") for path in production) == 491,
            "Full production identity checks changed")
    require(entries[DRIVER] == DRIVER_BLOB and entries[BULK] == BULK_CURRENT_BLOB
            and git_blob(inputs["driver_postimage"].encode()) == DRIVER_BLOB,
            "Driver or elected bulk identity changed")
    focused = {p:entries["carr-library/" + p] for p in old_focus["module_blobs"]}
    require(focused == old_focus["module_blobs"], "A focused module byte changed")
    new_modules = [row["module"] for row in elected["ordinary_appends"]]
    require(not set(new_modules) & set(prior_inventory["requested_modules"]), "New unit already selected")
    changed_modules = {p for p,v in prior_inventory["module_blobs"].items() if entries["carr-library/" + p] != v}
    require(changed_modules == set(elected["changed_collection_modules"]), "Undeclared existing collection byte change")
    depth = 20 + len(inputs["source_chain"]) + 1
    old_workflow = (args.prior_evidence / "controls" / gen.WORKFLOW).read_text(encoding="utf-8")
    for mode in ("source", "installed"):
        require(additions[mode][:-len(new_modules)] == review["ordinary_additions"][mode], "Prior named additions changed")
        for row in additions[mode]:
            require(entries["carr-library/" + row["module"]] == row["blob"], "Ordinary appended pin drift")
    workflow = gen.transform_current_workflow(inputs["controls"][gen.WORKFLOW], depth,
                                              review["focused_case_extension"], additions)
    require(gen.transform_current_workflow(workflow, depth, review["focused_case_extension"], additions, reverse=True)
            == inputs["controls"][gen.WORKFLOW], "Full workflow inverse changed")
    allocation = {}
    for mode, old_count in (("source", 302), ("installed", 333)):
        historical = gen.ordinary_selection(inputs["controls"][gen.WORKFLOW], mode)[2]
        prior = gen.ordinary_selection(old_workflow, mode)[2]
        selected = gen.ordinary_selection(workflow, mode)[2]
        require(len(prior) == old_count and selected == prior + new_modules
                and canonical(prior) == review["ordinary_allocation"][mode]["current_selector_sha256"],
                "The actual f8bb generated workflow selector prefix changed")
        allocation[mode] = {"previous_count": len(historical), "current_count": len(selected),
                            "previous_selector_sha256": canonical(historical), "current_selector_sha256": canonical(selected)}
    review.update(source=source, source_chain=inputs["source_chain"],
                  source_delta=gen.difference(inputs["baseline_entries"], entries), checkout_depth=depth,
                  production_delta=production_delta, production_postimages=descriptors,
                  ordinary_additions=additions, ordinary_allocation=allocation)
    inputs.pop("focused_collection"); review.pop("focused_collection")
    requested = sorted(prior_inventory["requested_modules"] + new_modules)
    args.output.mkdir(parents=True)
    for name,value in (("source-inputs-unbound.json", inputs), ("reviewed-source-manifest-unbound.json", review),
                       ("requested-product-modules.json", requested)):
        save(args.output / name, value)
    for name,path,digest in (("primary-inputs.json", args.primary, args.primary_sha256),
                             ("qualified-postimages.json", args.postimages, args.postimages_sha256),
                             ("election.json", args.election, args.election_sha256)):
        raw = path.read_bytes()
        require(sha(raw) == digest, "Root input changed during preparation")
        with (args.output / name).open("xb") as stream:
            stream.write(raw)
    summary = {"status": "PREPARED_AWAITING_ACTUAL_NEW_SOURCE_COLLECTION", "source": source,
               "prior_source": PRIOR_SOURCE, "prior_input_sha256": PRIOR_INPUT_SHA,
               "retained_chain_rows": 53, "source_chain": len(inputs["source_chain"]), "checkout_depth": depth,
               "source_files": len(entries), "added_source_paths": sorted(added_paths),
               "source_pins": len(gen.source_pins(entries)), "production_delta": len(production_delta),
               "ordinary_allocation": allocation, "new_modules": new_modules,
               "changed_collection_modules": sorted(changed_modules), "requested_modules": requested,
               "retained_old_cases": 14778, "focused_modules": 69, "focused_cases": 3566,
               "generator_sha256": args.generator_sha256, "election_sha256": args.election_sha256,
               "primary_sha256": args.primary_sha256, "postimages_sha256": args.postimages_sha256,
               "source_map_sha256": canonical([[path, entries[path]] for path in sorted(entries)]),
               "bulk_correction": bulk_review,
               "prepared_files": {name: {"bytes": len((args.output / name).read_bytes()),
                                           "sha256": sha((args.output / name).read_bytes())}
                                  for name in ("source-inputs-unbound.json", "reviewed-source-manifest-unbound.json",
                                               "primary-inputs.json", "qualified-postimages.json", "election.json",
                                               "requested-product-modules.json")},
               "current_collected_cases": "UNBOUND", "proof": "NOT_RUN", "owner": "UNBOUND"}
    save(args.output / "map-preparation.json", summary)
    print(json.dumps({k:v for k,v in summary.items() if k != "requested_modules"}, indent=2))


def read_collection(directory, source, entries, requested, external=False):
    inventory = read(directory / "source-inventory.json")
    report_raw = (directory / "pytest-collection.json").read_bytes()
    report = json.loads(report_raw)
    log_raw = (directory / "collection-original.log").read_bytes()
    require(inventory["source"] == source["commit"] and inventory["source_tree"] == source["tree"]
            and inventory["product_tree"] == source["product_tree"], "Collection belongs to another source")
    require(inventory["tracked_source_files"] == len(entries)
            and inventory["source_bytes_before"] == inventory["source_bytes_after"] == "MATCH_GIT_TREE",
            "Complete source-byte admission is missing")
    require(inventory["phase"] == "COLLECT_ONLY" and inventory["test_execution"] == "NOT_RUN"
            and inventory["exit_code"] == report["exit_code"] == 0
            and inventory["collection_failed"] is report["collection_failed"] is False
            and report["adverse_collection"] == [], "Collection had an adverse outcome")
    nodes = report["nodes"]
    require(nodes and len(nodes) == len(set(nodes)) and inventory["nodes"] == sorted(nodes), "Node inventory differs")
    require(inventory["log_sha256"] == sha(log_raw)
            and inventory["nodes_sha256"] == sha(("\n".join(inventory["nodes"]) + "\n").encode()),
            "Original collection hash differs")
    node_set = set(nodes)
    require([line for line in log_raw.decode("utf-8").splitlines() if line in node_set] == nodes,
            "Original raw-log node order differs")
    require(inventory["python"] == report["python"] and inventory["pytest"] == report["pytest"]
            and inventory["pytest_argv"] == report["pytest_argv"] == read(directory / "arguments.json")
            and "--collect-only" in report["pytest_argv"] and "--import-mode=importlib" in report["pytest_argv"],
            "Collection interpreter or exact invocation differs")
    expected = [EXTERNAL_MODULE] if external else requested
    require(inventory["requested_modules"] == expected and len(expected) == len(set(expected))
            and set(inventory["module_blobs"]) == set(expected)
            and inventory["module_counts"] == dict(Counter(node.split("::", 1)[0] for node in nodes))
            and set(inventory["module_counts"]) == set(expected), "Module allocation differs")
    for path, digest in inventory["module_blobs"].items():
        require(entries[("" if external else "carr-library/") + path] == digest, "Collected module bytes differ")
    if external:
        require(len(nodes) == 33 and canonical(inventory["nodes"]) == EXTERNAL_NODES_SHA,
                "The separate existing external33 identity changed")
    return inventory, report, report_raw, log_raw


def join(args, elected, gen, additions):
    require(not any((args.output / name).exists() for name in (
        "source-inputs.json", "reviewed-source-manifest.json", "collection-join.json",
        "collection-originals-manifest.json")), "A collection join cannot be repeated")
    old_inputs, old_review, prior, prior_report = prior_packet(args.prior_evidence, gen)
    inputs = read(args.output / "source-inputs-unbound.json")
    review = read(args.output / "reviewed-source-manifest-unbound.json")
    summary = read(args.output / "map-preparation.json")
    prepared_names = {"source-inputs-unbound.json", "reviewed-source-manifest-unbound.json", "primary-inputs.json",
                      "qualified-postimages.json", "election.json", "requested-product-modules.json"}
    require(set(summary["prepared_files"]) == prepared_names, "Prepared file admission differs")
    for name, descriptor in summary["prepared_files"].items():
        raw = (args.output / name).read_bytes()
        require(len(raw) == descriptor["bytes"] and sha(raw) == descriptor["sha256"],
                "A previously prepared packet file changed: " + name)
    require(summary["source"] == inputs["source"] and inputs["source"]["commit"] == elected["source"] == args.expected_source
            and summary["generator_sha256"] == args.generator_sha256
            and summary["election_sha256"] == args.election_sha256
            and read(args.output / "election.json") == elected, "Prepared current packet election differs")
    new_modules = [row["module"] for row in elected["ordinary_appends"]]
    requested = sorted(prior["requested_modules"] + new_modules)
    require(requested == summary["requested_modules"] == read(args.output / "requested-product-modules.json"),
            "Prepared requested-module order differs")
    entries, source = inputs["source_entries"], inputs["source"]
    require(review["source"] == source and inputs["source_chain"][:53] == old_inputs["source_chain"]
            and review["source_chain"] == inputs["source_chain"]
            and canonical([[path, entries[path]] for path in sorted(entries)]) == summary["source_map_sha256"],
            "The admitted prepared source map or historical prefix changed")
    inventory, report, report_raw, log_raw = read_collection(args.collection, source, entries, requested)
    external, external_report, external_raw, external_log = read_collection(args.external_collection, source, entries, requested, True)
    old_nodes = set(prior["nodes"])
    require([node for node in inventory["nodes"] if node in old_nodes] == prior["nodes"]
            and [node for node in report["nodes"] if node in old_nodes] == prior_report["nodes"],
            "All14778 prior IDs must survive as ordered subsets in both inventories and raw reports")
    added_nodes = [node for node in inventory["nodes"] if node not in old_nodes]
    allowed_additions = set(new_modules) | set(elected["changed_collection_modules"])
    require(added_nodes and all(node.split("::", 1)[0] in allowed_additions for node in added_nodes),
            "New cases appeared outside the explicitly elected changed/new modules")
    changed = {path for path, digest in prior["module_blobs"].items() if inventory["module_blobs"][path] != digest}
    require(changed == set(elected["changed_collection_modules"]), "Changed selected-module set differs")
    for path, digest in prior["module_blobs"].items():
        if path not in changed:
            require(inventory["module_blobs"][path] == digest
                    and inventory["module_counts"][path] == prior["module_counts"][path],
                    "An unchanged module lost its exact byte/count identity")
    require(len(inventory["nodes"]) == 14778 + len(added_nodes), "Current node arithmetic differs")
    focused = old_inputs["focused_collection"]["module_blobs"]
    require({path:entries["carr-library/" + path] for path in focused} == focused, "Focused module bytes changed")
    nodes = [node for node in inventory["nodes"] if node.split("::", 1)[0] in focused]
    require(nodes == old_inputs["focused_collection"]["nodes"] and len(nodes) == 3566
            and canonical(nodes) == FOCUSED_SHA, "Focused69/3566 case identity changed")
    require(review["focused_case_extension"] == old_review["focused_case_extension"]
            and review["ordinary_additions"] == additions, "Existing focused/ordinary policy changed")
    inputs["focused_collection"] = {
        "phase": "COLLECT_ONLY", "source_commit": source["commit"], "exit_code": 0,
        "collection_failed": False, "adverse_collection": [], "module_blobs": focused, "nodes": nodes,
        "report_sha256": sha(report_raw), "log_sha256": sha(log_raw),
        "python": inventory["python"], "pytest": inventory["pytest"]}
    focused_added = review["focused_case_extension"]["added_nodes"]
    review["focused_collection"] = {
        "source_commit": source["commit"], "phase": "COLLECT_ONLY_NOT_RUNTIME_EXECUTION",
        "historical_cases": gen.FROZEN_CASES, "historical_nodes_sha256": gen.FROZEN_NODES,
        "current_cases": len(nodes), "current_nodes_sha256": canonical(nodes),
        "added_cases": len(focused_added), "added_nodes_sha256": canonical(focused_added),
        "module_blobs": focused, "report_sha256": sha(report_raw), "log_sha256": sha(log_raw),
        "python": inventory["python"], "pytest": inventory["pytest"]}
    gen.reviewed_collection(inputs, review, source, focused, inputs["controls"][gen.RUNNER])
    originals = {}
    for kind, directory in (("product", args.collection), ("external", args.external_collection)):
        for name in ("source-inventory.json", "pytest-collection.json", "collection-original.log", "arguments.json"):
            raw = (directory / name).read_bytes()
            originals[kind + "/" + name] = {"path": str(directory / name), "bytes": len(raw), "sha256": sha(raw)}
    save(args.output / "source-inputs.json", inputs)
    save(args.output / "reviewed-source-manifest.json", review)
    save(args.output / "collection-originals-manifest.json", {"source": source, "phase": "COLLECT_ONLY", "originals": originals})
    receipt = {"status": "ACTUAL_NEW_SOURCE_COLLECTION_JOINED_NOT_RUNTIME_EXECUTION", "source": source["commit"],
               "prior_source": PRIOR_SOURCE, "prior_inventory_sha256": PRIOR_INVENTORY_SHA,
               "retained_prior_cases": 14778, "prior_id_order_retained": True, "prior_raw_report_order_retained": True,
               "requested_modules": len(requested), "collected_cases": len(inventory["nodes"]), "external_cases": 33,
               "added_modules": new_modules, "changed_modules": sorted(changed), "added_cases": len(added_nodes),
               "added_nodes": added_nodes, "added_nodes_sha256": canonical(added_nodes),
               "current_changed_module_counts": {path:inventory["module_counts"][path] for path in sorted(allowed_additions)},
               "focused_modules": 69, "focused_cases": 3566, "focused_sha256": FOCUSED_SHA,
               "report_sha256": sha(report_raw), "log_sha256": sha(log_raw),
               "external_report_sha256": sha(external_raw), "external_log_sha256": sha(external_log),
               "inputs_sha256": sha((args.output / "source-inputs.json").read_bytes()),
               "review_file_sha256": sha((args.output / "reviewed-source-manifest.json").read_bytes()),
               "review_manifest_sha256": canonical(review), "election_sha256": args.election_sha256}
    save(args.output / "collection-join.json", receipt)
    print(json.dumps({k:v for k,v in receipt.items() if k != "added_nodes"}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("extend-generator", "prepare", "join"))
    parser.add_argument("--base-generator", type=Path, required=True)
    parser.add_argument("--election", type=Path, required=True)
    parser.add_argument("--election-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--generator", type=Path)
    parser.add_argument("--generator-sha256")
    parser.add_argument("--expected-source")
    parser.add_argument("--prior-evidence", type=Path)
    parser.add_argument("--primary", type=Path)
    parser.add_argument("--primary-sha256")
    parser.add_argument("--postimages", type=Path)
    parser.add_argument("--postimages-sha256")
    parser.add_argument("--collection", type=Path)
    parser.add_argument("--external-collection", type=Path)
    args = parser.parse_args()
    elected = election(args.election, args.election_sha256)
    raw, additions = extended_generator(args.base_generator, elected)
    if args.operation == "extend-generator":
        require(not args.output.exists(), "Use a new owned generator output")
        args.output.mkdir(parents=True)
        with (args.output / "prepare_late_intake_successor.py").open("xb") as stream:
            stream.write(raw)
        save(args.output / "generator-extension.json", {
            "status": "PREPARED_NOT_EXECUTED", "source": elected["source"],
            "before_sha256": BASE_GENERATOR_SHA, "after_sha256": sha(raw),
            "election_sha256": args.election_sha256, "table_replacements": 2, "cardinality_guard_replacements": 4,
            "full_byte_inverse": "EXACT", "ordinary_appends": elected["ordinary_appends"],
            "focused_policy": "UNCHANGED_69_3566", "driver": DRIVER_BLOB})
        return
    require(args.generator and args.generator_sha256 and args.prior_evidence and args.expected_source,
            "Actual packet inputs must be explicit")
    require(oid(args.expected_source) == elected["source"] and args.generator.read_bytes() == raw
            and sha(raw) == args.generator_sha256, "The exact data-only generator extension differs")
    gen = load_generator(args.generator, args.generator_sha256)
    if args.operation == "prepare":
        require(args.primary and args.primary_sha256 and args.postimages and args.postimages_sha256,
                "Actual primary metadata/postimages must be hash-pinned")
        prepare(args, elected, gen, additions)
    else:
        require(args.collection and args.external_collection, "Both actual new collection originals are required")
        join(args, elected, gen, additions)


if __name__ == "__main__":
    main()
