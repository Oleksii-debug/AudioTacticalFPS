"""Preparation-only checks for one exact collection-provenance exception.

Synthetic collection metadata is created only in a temporary directory, removed
on exit. No product, final owner, real collection, producer or renderer is run.
"""
from __future__ import annotations

import ast
import copy
import hashlib
import json
from pathlib import Path
import tempfile


HERE = Path(__file__).resolve().parent
BASELINE = HERE.parent / "nvda-source-expectation-preparation/prepare_consumer_binding.py"
UTILITY = HERE / "prepare_consumer_binding.py"
TEMPLATE = HERE.parent / "nvda-installed-pcm-consumer/control"
BASELINE_SHA256 = "10390b45d15789f3a6a4510749bc6550c3585c16d872af3066ab3e54556cafe2"
WORKFLOW_SHA256 = "d67a5102644193b2101153ccc11d29e063657ea64b70f4f3408f8a08ddba9ac0"
PROBE = "tests/ui/probe_workspace_shell.py"
PROBE_BLOB = "54e50ce6a6c64a408080b4b67182444a7be11e65"
SYNTHETIC_SOURCE = "1" * 40
SYNTHETIC_TREE = "2" * 40


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def main():
    checks = []
    baseline, current = BASELINE.read_bytes(), UTILITY.read_bytes()
    assert sha(baseline) == BASELINE_SHA256
    declaration = (b"# Collection provenance only; the consumer's paired-contract grammar stays unchanged.\n"
                   b'EXACT_PRODUCT_COLLECTION_PROBES = ("tests/ui/probe_workspace_shell.py",)\n')
    before = b'                 all(helper["contract_module_path"](name) for name in modules))\n'
    after = (b'                 all(helper["contract_module_path"](name)\n'
             b'                     or name in EXACT_PRODUCT_COLLECTION_PROBES for name in modules))\n')
    assert current.count(declaration) == current.count(after) == 1
    assert current.replace(declaration, b"", 1).replace(after, before, 1) == baseline
    checks.append("exact_full_byte_inverse_to_published_10390_baseline")

    old_ast, new_ast = ast.parse(baseline), ast.parse(current)
    def unchanged_nodes(module):
        return [ast.dump(node, include_attributes=False) for node in module.body
                if not (isinstance(node, ast.FunctionDef) and node.name == "collection")
                and not (isinstance(node, ast.Assign) and any(
                    isinstance(target, ast.Name) and target.id == "EXACT_PRODUCT_COLLECTION_PROBES"
                    for target in node.targets))]
    assert unchanged_nodes(old_ast) == unchanged_nodes(new_ast)
    functions = [node.name for node in new_ast.body
                 if isinstance(node, ast.FunctionDef) and node.name != "collection"]
    checks.append("all_other_top_level_asts_and_functions_unchanged")

    utility = {"__name__": "_probe_provenance_utility", "__file__": str(UTILITY)}
    exec(compile(current, str(UTILITY), "exec"), utility)
    templates, helper = utility["templates"](TEMPLATE, WORKFLOW_SHA256)
    assert utility["EXACT_PRODUCT_COLLECTION_PROBES"] == (PROBE,)
    assert not helper["contract_module_path"](PROBE)
    assert helper["SOURCE_EXPECTATIONS"] is None
    checks.append("c91_helper_and_main_paired_contract_grammar_remain_unchanged_and_unbound")

    nodes = [PROBE + "::Tests::test_synthetic_preparation_case"]
    original_log = b"SYNTHETIC UTILITY INPUT ONLY; no product collection or execution occurred.\n"
    record = {
        "schema": "resonance.control-source-collection/1", "phase": "COLLECT_ONLY",
        "test_execution": "NOT_RUN", "exit_code": 0,
        "source": SYNTHETIC_SOURCE, "source_tree": SYNTHETIC_TREE,
        "source_bytes_before": "MATCH_GIT_TREE", "source_bytes_after": "MATCH_GIT_TREE",
        "requested_modules": [PROBE], "nodes": nodes,
        "module_counts": {PROBE: 1}, "module_blobs": {PROBE: PROBE_BLOB},
        "nodes_sha256": helper["nodes_digest"](nodes), "windows_acceptance": "NOT_RUN",
        "pytest_argv": ["--collect-only", "--import-mode=importlib", "-q", "-p", "no:cacheprovider", PROBE],
        "log": {"filename": "collection-original.log", "bytes": len(original_log), "sha256": sha(original_log)},
        "fixture_scope": "SYNTHETIC_UTILITY_INPUT_ONLY_NOT_AN_ACTUAL_SOURCE_RECEIPT",
    }
    entries = {"carr-library/" + PROBE: ("100644", "blob", PROBE_BLOB)}
    with tempfile.TemporaryDirectory(prefix="resonance-probe-provenance-check-") as temporary:
        path = Path(temporary) / "source-inventory.json"
        log_path = path.parent / "collection-original.log"
        def verify(value):
            path.write_bytes(json_bytes(value))
            log_path.write_bytes(original_log)
            return utility["collection"](helper, path, SYNTHETIC_SOURCE, SYNTHETIC_TREE, entries)
        def rejected(name, value):
            try:
                verify(value)
            except (ValueError, KeyError, TypeError):
                checks.append(name)
            else:
                raise AssertionError("Unexpected admission: " + name)

        _, admitted, originals = verify(record)
        assert admitted == record and originals["collection-original.log"] == helper["identity"](original_log)
        checks.append("exact_probe_admitted_only_as_canonical_collect_only_provenance")

        explicit = copy.deepcopy(record)
        cwd = str(path.parent / "carr-library")
        argv = ["--collect-only", "-q", "--color=no", "-o", "addopts=", "-o", "xfail_strict=true",
                "-o", "pythonpath=", "--import-mode=importlib", "--rootdir=" + cwd, PROBE]
        explicit.update(schema=1, collection_failed=False, windows_acceptance="NOT_GRANTED_BY_COLLECTION",
                        collection_namespace="product", working_directory=cwd, log_file="collection-original.log",
                        log_sha256=sha(original_log), nodes_sha256=sha(("\n".join(nodes) + "\n").encode()),
                        pytest_argv=argv)
        (path.parent / "arguments.json").write_bytes(json_bytes(argv))
        (path.parent / "pytest-collection.json").write_bytes(json_bytes({
            "pytest_argv": argv, "nodes": nodes, "exit_code": 0,
            "collection_failed": False, "adverse_collection": []}))
        _, admitted, originals = verify(explicit)
        assert admitted == explicit and set(originals) == {
            "source-inventory.json", "collection-original.log", "arguments.json", "pytest-collection.json"}
        checks.append("exact_probe_admitted_in_original_explicit_product_collection_profile")

        near_misses = ["tests/ui/probe_workspace_shell_other.py", "tests/ui/probe_workspaceshell.py",
                       "tests/ui/../ui/probe_workspace_shell.py", "tests/other/probe_workspace_shell.py",
                       "scripts/probe_workspace_shell.py", "/tests/ui/probe_workspace_shell.py"]
        for near in near_misses:
            value = copy.deepcopy(record)
            value["requested_modules"] = [near]
            rejected("near_miss_path_rejected:" + near, value)

        wrong_blob = copy.deepcopy(record)
        wrong_blob["module_blobs"][PROBE] = "f" * 40
        rejected("exact_probe_wrong_immutable_module_blob_rejected", wrong_blob)
        wrong_nodes = copy.deepcopy(record)
        wrong_nodes["nodes"] = [near_misses[0] + "::Tests::test_synthetic_preparation_case"]
        rejected("exact_probe_wrong_raw_node_prefix_rejected", wrong_nodes)
        wrong_log = copy.deepcopy(record)
        wrong_log["log"]["sha256"] = "0" * 64
        rejected("exact_probe_modified_original_log_rejected", wrong_log)
        wrong_scope = copy.deepcopy(record)
        wrong_scope["test_execution"] = "PASS"
        rejected("execution_result_cannot_replace_collect_only_provenance", wrong_scope)
        wrong_command = copy.deepcopy(record)
        wrong_command["pytest_argv"] += ["-k", "selected"]
        rejected("exact_probe_filtered_collection_command_rejected", wrong_command)

    assert BASELINE.read_bytes() == baseline and UTILITY.read_bytes() == current
    assert helper["SOURCE_EXPECTATIONS"] is None
    report = {
        "schema": "consumer-exact-probe-provenance-preparation/1",
        "status": "PREPARATION_ONLY_CHECKS_COMPLETE",
        "baseline_sha256": sha(baseline), "utility_sha256": sha(current),
        "verifier_sha256": sha(Path(__file__).read_bytes()),
        "template_helper_sha256": sha(templates[utility["HELPER"]]),
        "template_workflow_sha256": sha(templates[utility["WORKFLOW"]]),
        "checks": checks, "check_count": len(checks),
        "unchanged_functions": functions,
        "only_changed_function": "collection", "only_added_constant": "EXACT_PRODUCT_COLLECTION_PROBES",
        "synthetic_inputs": "TEMPORARY_ONLY_REMOVED",
        "actual_owner_freeze": "NOT_RUN", "producer_bound": False,
        "renderer_changes": "NONE", "application_execution": "NOT_RUN",
        "native_execution": "NOT_RUN", "activation": "NOT_RUN", "remote_mutation": "NOT_RUN",
    }
    (HERE / "probe-provenance-preparation-review.json").write_bytes(json_bytes(report))
    print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
