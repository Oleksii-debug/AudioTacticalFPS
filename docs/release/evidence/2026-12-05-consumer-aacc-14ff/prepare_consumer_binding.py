"""Freeze source-owned NVDA expectations, then render only admitted binding data.

No network, Git mutation, application execution, build, test, model or CI activation.
The source phase accepts collection evidence only. The later renderer reuses the
reviewed consumer's validators on original successful run/job/artifact metadata.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import pprint
import re
import subprocess
import tomllib


HELPER = ".github/scripts/admit_owner_nvda_wheel.py"
WORKFLOW = ".github/workflows/resonance-owner-wheel-nvda.yml"
OWNER_WORKFLOW = ".github/workflows/resonance-owner-install.yml"
OWNER_CONTROLS = {
    ".github/scripts/canonical_product_source_binding.ps1",
    ".github/scripts/run_canonical_focused_cohort.py",
    OWNER_WORKFLOW,
}
SUCCESSOR_ANCHOR = "7acd8a97b8ca0a0e3fc51ca42e3be1c02c9eec6e"
SUCCESSOR_ANCHOR_TREE = "eaacdea9a1c146c7750df4200d652de81af2a355"
SUCCESSOR_ANCHOR_SOURCE = "81137205780ec6dd7892229c28b4eea633828b63"
SUCCESSOR_CONTROL_BLOBS = {
    ".github/scripts/canonical_product_source_binding.ps1": "bd91707ec7846700561793b6fcc0ac7855e024fb",
    ".github/scripts/run_canonical_focused_cohort.py": "3c9d294f4ae371c1dbd2082d9cf2e0d1785032b5",
    OWNER_WORKFLOW: "0ef786e70f25f78083173453f9a0c4d47e217367",
}
PREDECESSOR = "0ccfb475fa6c341ec730a9ac75d21e0f1227d8ba"
PREDECESSOR_TREE = "c2b37f6691e37bb495683a735c99d62e09c9fb7c"
EC_COMMIT = "ec5903c2f8613d1c1b4c3f55ad05784ec645731f"
EC_TREE = "721b46cae1076a529223983162077cf61ece1f98"
EC_SOURCE = "2eddc3e96118b06758ee24a91d76ed70565a289e"
INTEGRATION_WORKFLOW = ".github/workflows/res03-source-audio.yml"
INTEGRATION_WORKFLOW_BLOB = "b2d4dd0ce56dc92fe718f32c01f66a6c23bea107"
EC_CONTROL_BLOBS = {
    ".github/scripts/canonical_product_source_binding.ps1": "855124facf0ad3e6e90906826ca1f9079790ffc9",
    ".github/scripts/run_canonical_focused_cohort.py": "caaa3c9458c89bb2a567ed30ec395674589d3788",
    ".github/workflows/resonance-owner-install.yml": "4a8766105c8d364dbb5db281e4c1ff359c8e8185",
}
FINAL_PREDECESSOR = "70fb26ae2cac8bca0a3583f19dc70c360cf1db37"
RETAINED_SUCCESSOR_CHAIN = ({'changes': {'carr-library/scripts/installed_sync_probe.py': {'after': ('100644',
                                                                         'blob',
                                                                         '19f879d8fa9a8630552f896d9afcb05fb06555e0'),
                                                               'before': ('100644',
                                                                          'blob',
                                                                          'e2c4a6650a32719e63afd5e1e1f4e63089afca0d')},
              'carr-library/src/carr_library/assistant/service.py': {'after': ('100644',
                                                                               'blob',
                                                                               '8f1ebf52e7ae6c969a81c28500525477249410e3'),
                                                                     'before': ('100644',
                                                                                'blob',
                                                                                'f7a2ded0a23d8ff6d5187e597a58c2198f11476a')},
              'carr-library/src/carr_library/audio/jobs.py': {'after': ('100644',
                                                                        'blob',
                                                                        '1464400cb888b7ea538e49db0ff6036a9ac0c008'),
                                                              'before': ('100644',
                                                                         'blob',
                                                                         '0530e5c0022767a48ba5213a3853f05b66c6d3fc')},
              'carr-library/src/carr_library/native_file_metadata.py': {'after': ('100644',
                                                                                  'blob',
                                                                                  'a7280f8b0975c99d7ed6e8beccdda5451c187f65'),
                                                                        'before': ('100644',
                                                                                   'blob',
                                                                                   '148a20112a70b0543d14782061c83a9426246a18')},
              'carr-library/tests/assistant/test_res06_artifact_receipts.py': {'after': ('100644',
                                                                                         'blob',
                                                                                         '657798d2aab980f68354a046599a0d38b0e71ca9'),
                                                                               'before': ('100644',
                                                                                          'blob',
                                                                                          '0dd645403426ff16b7d17cb63264544f259c33d4')}},
  'commit': '64bbc03bdecf9461c4376dfb1c5540489fb3c1c5',
  'role': 'RETAINED_SOURCE',
  'sole_parent': '0ccfb475fa6c341ec730a9ac75d21e0f1227d8ba',
  'tree': 'b5c6bd9d48679c78bb154c91497cf2d71dc5b471'},
 {'changes': {'.github/scripts/canonical_product_source_binding.ps1': {'after': ('100644',
                                                                                 'blob',
                                                                                 '272c1ff0f386d16a4b0665e542bb12de96617a4a'),
                                                                       'before': ('100644',
                                                                                  'blob',
                                                                                  '855124facf0ad3e6e90906826ca1f9079790ffc9')},
              '.github/scripts/run_canonical_focused_cohort.py': {'after': ('100644',
                                                                            'blob',
                                                                            '55b96a02ef6f586c39ef7f42fa59b50179365213'),
                                                                  'before': ('100644',
                                                                             'blob',
                                                                             'caaa3c9458c89bb2a567ed30ec395674589d3788')},
              '.github/workflows/resonance-owner-install.yml': {'after': ('100644',
                                                                          'blob',
                                                                          '06d735e7f57e26c6aee38461d22688bfb19f231d'),
                                                                'before': ('100644',
                                                                           'blob',
                                                                           '4a8766105c8d364dbb5db281e4c1ff359c8e8185')}},
  'commit': '995dfdb74761146a0601be25c520ddd82dd0987b',
  'role': 'FAILED_OWNER',
  'sole_parent': '64bbc03bdecf9461c4376dfb1c5540489fb3c1c5',
  'tree': '0b4890ec8ac9c20f775f5ca030e3ea9c9bb91f7b'},
 {'changes': {'carr-library/tests/packaging/test_full_bundle_evidence.py': {'after': ('100644',
                                                                                      'blob',
                                                                                      '35246069ae9a22f3b0d409af211607af82b8744a'),
                                                                            'before': ('100644',
                                                                                       'blob',
                                                                                       '665d2d58d722bddafe5b034172d7830ff1c30b25')}},
  'commit': '980addec8fd351c1b2bb7957b5e9a402676b35c0',
  'role': 'PR_ONLY_FIXTURE',
  'sole_parent': '995dfdb74761146a0601be25c520ddd82dd0987b',
  'tree': 'f9c4405cae1dfd3fd416c9e172e9522447af8d4b'},
 {'changes': {'.github/workflows/carr-audio.yml': {'after': ('100644',
                                                             'blob',
                                                             'fb41045e4ce4f6926d236a6f533bfaf8ad24c291'),
                                                   'before': ('100644',
                                                              'blob',
                                                              'f6cc06b29b87603a32acdc913c98222c590b057c')}},
  'commit': '70fb26ae2cac8bca0a3583f19dc70c360cf1db37',
  'role': 'PR_ONLY_STUDIO_AGGREGATE',
  'sole_parent': '980addec8fd351c1b2bb7957b5e9a402676b35c0',
  'tree': '0249b8a76da2177e10cd73dad617995e38e742a3'})
HELPER_SHA256 = "c91f4d1503c66dc3f80dec128a2a758e6a9be19c24a88b6e4e2199d613779ec1"
WHEEL_INVENTORY = "carr-library/packaging/source_wheel.py"
WHEEL_INVENTORY_SHA256 = "cb970e3ab12efe612dfc12e4afa168211f6a3b32a341129428108e60150e7b1c"
PRODUCTION_PREFIXES = ("carr-library/src/carr_library/", "carr-library/bootstrap/")
EXTERNAL_TEST = ".github/scripts/test_windows_nvda_audio_sessions.py"
EXTERNAL_HELPER = ".github/scripts/windows_nvda_audio_sessions.py"
# Collection provenance only; the consumer's paired-contract grammar stays unchanged.
EXACT_PRODUCT_COLLECTION_PROBES = ("tests/ui/probe_workspace_shell.py",)
# These two committed package markers are intentionally empty. Receipts and all
# other source inputs still use the unchanged nonempty bounded reader.
EXACT_EMPTY_PRODUCTION_FILES = frozenset({
    "carr-library/src/carr_library/ui/__init__.py",
    "carr-library/src/carr_library/ui/_vendor/wx_grid/__init__.py",
})
FROZEN_SCHEMA = "resonance.source-owned-consumer-expectations/1"
ENV_FIELDS = {
    "PRODUCT_SOURCE_SHA": ("source_commit", "UNBOUND_FINAL_PRODUCER_SOURCE"),
    "PRODUCT_SOURCE_TREE": ("source_tree", "UNBOUND_FINAL_PRODUCER_TREE"),
    "PRODUCT_PRODUCER_RUN": ("run_id", "'0'"),
    "PRODUCT_PRODUCER_ATTEMPT": ("run_attempt", "'0'"),
    "PRODUCT_PRODUCER_JOB": ("job_id", "'0'"),
    "PRODUCT_PRODUCER_WORKFLOW": ("workflow_id", "'0'"),
    "PRODUCT_SOURCE_COHORT_SHA256": (None, "''"),
}
API_FILES = ("owner-producer-run.json", "owner-producer-attempt-jobs.json",
             "owner-producer-artifacts.json")


def require(value, message):
    if not value:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def identity(raw):
    return {"bytes": len(raw), "sha256": sha(raw),
            "git_blob": hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()}


def assignment(source, name):
    rows = [node for node in ast.parse(source).body if isinstance(node, ast.Assign)
            and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
            and node.targets[0].id == name]
    require(len(rows) == 1, "One literal assignment is required: " + name)
    return rows[0]


def value_of(source, name):
    """Same bounded constant forms used by the existing owner preparer."""
    value = assignment(source, name).value
    if isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute):
        require(ast.unparse(value.func) == "json.loads" and len(value.args) == 1
                and not value.keywords, "Unexpected constant expression: " + name)
        return json.loads(ast.literal_eval(value.args[0]))
    if isinstance(value, ast.Call) and isinstance(value.func, ast.Name):
        require(value.func.id in ("tuple", "frozenset") and len(value.args) == 1
                and not value.keywords, "Unexpected constant expression: " + name)
        inner = value.args[0]
        if isinstance(inner, ast.Call):
            require(ast.unparse(inner.func) == "json.loads" and len(inner.args) == 1
                    and not inner.keywords, "Unexpected wrapped constant: " + name)
            return tuple(json.loads(ast.literal_eval(inner.args[0])))
        return tuple(ast.literal_eval(inner))
    return ast.literal_eval(value)


def templates(root, workflow_sha256):
    require(re.fullmatch("[0-9a-f]{64}", workflow_sha256 or ""), "Explicit reviewed workflow SHA256 required.")
    # Execute only the already reviewed, fixed helper bytes. Its held-read and
    # duplicate-key JSON guards handle every subsequent input.
    with (root / HELPER).open("rb") as stream:
        raw = stream.read(2 * 1024 * 1024 + 1)
    require(sha(raw) == HELPER_SHA256, "The reviewed stronger helper changed.")
    helper = {"__name__": "_reviewed_consumer_validator", "__file__": str(root / HELPER)}
    exec(compile(raw, str(root / HELPER), "exec"), helper)
    require(helper["read"](root / HELPER, 2 * helper["MIB"]) == raw, "Helper changed while loading.")
    workflow = helper["read"](root / WORKFLOW, 2 * helper["MIB"])
    require(sha(workflow) == workflow_sha256, "The explicitly pinned workflow changed.")
    require(helper["SOURCE_EXPECTATIONS"] is None, "Template expectations must remain unbound.")
    profile = helper["PROFILE"]
    require(profile["source_commit"] == "UNBOUND_FINAL_PRODUCER_SOURCE"
            and profile["source_tree"] == "UNBOUND_FINAL_PRODUCER_TREE"
            and all(type(profile[k]) is int and profile[k] == 0
                    for k in ("run_id", "run_attempt", "workflow_id", "job_id")),
            "Template producer identities must remain unbound.")
    text = workflow.decode("utf-8")
    for key, (_, old) in ENV_FIELDS.items():
        require(len(re.findall(r"^  " + key + ": " + re.escape(old) + r"$", text, re.M)) == 1,
                "Unbound workflow environment location differs: " + key)
    return {HELPER: raw, WORKFLOW: workflow}, helper


def git(root, *args):
    env = dict(os.environ, GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0",
               GIT_ALLOW_PROTOCOL="", GIT_OPTIONAL_LOCKS="0")
    return subprocess.run(["git", "--no-replace-objects", "-C", str(root), *args],
                          check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=30, env=env).stdout


def git_text(root, *args):
    return git(root, *args).decode("utf-8").strip()


def tree(root, commit):
    result = {}
    for row in git(root, "ls-tree", "-rz", "--full-tree", commit).split(b"\0"):
        if row:
            header, name = row.split(b"\t", 1)
            result[name.decode("utf-8")] = tuple(header.decode("ascii").split())
    return result


def read_json(helper, path, limit=32):
    raw = helper["read"](path, limit * helper["MIB"])
    return raw, helper["decoded"](raw)


def collection(helper, path, source, source_tree, source_entries, *, external=False):
    raw, record = read_json(helper, path)
    require(record.get("phase") == "COLLECT_ONLY" and record.get("test_execution") == "NOT_RUN"
            and type(record.get("exit_code")) is int and record["exit_code"] == 0
            and record.get("source") == source and record.get("source_tree") == source_tree
            and record.get("source_bytes_before") == record.get("source_bytes_after") == "MATCH_GIT_TREE",
            "Independent exact-source collection evidence is required.")
    modules, nodes = record.get("requested_modules"), record.get("nodes")
    require(type(modules) is list and modules == sorted(set(modules))
            and (modules == [EXTERNAL_TEST] if external else
                 all(helper["contract_module_path"](name)
                     or name in EXACT_PRODUCT_COLLECTION_PROBES for name in modules))
            and type(nodes) is list and all(type(n) is str and "::" in n for n in nodes)
            and nodes == sorted(set(nodes)), "Whole-module collection identities differ.")
    counts = dict(sorted(Counter(n.split("::")[0] for n in nodes).items()))
    require(set(counts) == set(modules) and type(record.get("module_counts")) is dict
            and all(type(value) is int for value in record["module_counts"].values())
            and record["module_counts"] == counts, "Original collection counts differ.")
    require(record.get("module_blobs") == {
        name: source_entries[name if external else "carr-library/" + name][2] for name in modules},
        "Original collection module blobs differ from S.")
    originals = {path.name: helper["identity"](raw)}
    if record.get("schema") == "resonance.control-source-collection/1":
        require(not external, "Canonical product collection cannot stand in for external scripts.")
        require(record.get("nodes_sha256") == helper["nodes_digest"](nodes),
                "Canonical collection fingerprint differs.")
        log = record.get("log", {})
        require(log.get("filename") == "collection-original.log", "Unexpected canonical original log.")
        log_raw = helper["read"](path.parent / log["filename"], 64 * helper["MIB"])
        require(helper["identity"](log_raw) == {"bytes": log.get("bytes"), "sha256": log.get("sha256")},
                "Original canonical collection log differs.")
        prefix = ["--collect-only", "--import-mode=importlib", "-q", "-p", "no:cacheprovider"]
        require(record.get("pytest_argv") == prefix + modules
                and record.get("windows_acceptance") == "NOT_RUN",
                "Canonical collection command or acceptance scope differs.")
    else:
        require(type(record.get("schema")) is int and record["schema"] == 1
                and record.get("collection_failed") is False
                and record.get("windows_acceptance") == "NOT_GRANTED_BY_COLLECTION",
                "Unknown independent collection profile.")
        require(record.get("nodes_sha256") == sha(("\n".join(nodes) + "\n").encode("utf-8")),
                "Original CI newline-delimited collection fingerprint differs.")
        log_raw = helper["read"](path.parent / "collection-original.log", 64 * helper["MIB"])
        require(sha(log_raw) == record.get("log_sha256"), "Original CI collection log differs.")
        detail_raw, detail = read_json(helper, path.parent / "pytest-collection.json")
        args_raw = helper["read"](path.parent / "arguments.json", 2 * helper["MIB"])
        args = json.loads(args_raw)
        prefix = ["--collect-only", "-q", "--color=no", "-o", "addopts=", "-o",
                  "xfail_strict=true"]
        namespace = record.get("collection_namespace")
        if external or namespace == "product":
            cwd = record.get("working_directory")
            require(namespace == ("external" if external else "product")
                    and record.get("log_file") == "collection-original.log"
                    and type(cwd) is str and Path(cwd).is_absolute() and ".." not in Path(cwd).parts
                    and (external or Path(cwd).name == "carr-library"),
                    "Namespaced collection must declare its exact absolute source root.")
            prefix += ["-o", "pythonpath=", "--import-mode=importlib", "--rootdir=" + cwd]
        else:
            require(namespace is None,
                    "External inventory cannot enter the product namespace.")
            prefix += ["--import-mode=importlib"]
        require(args == detail.get("pytest_argv") == prefix + modules
                and type(detail.get("nodes")) is list
                and all(type(node) is str for node in detail["nodes"])
                and sorted(detail["nodes"]) == nodes and type(detail.get("exit_code")) is int
                and detail["exit_code"] == 0 and detail.get("collection_failed") is False
                and detail.get("adverse_collection") == [],
                "Original CI collection command/result differs.")
        originals.update({"pytest-collection.json": helper["identity"](detail_raw),
                          "arguments.json": helper["identity"](args_raw)})
    originals["collection-original.log"] = helper["identity"](log_raw)
    return raw, record, originals


def reviewed_ec_predecessor_tree(root):
    """Admit the actual finite ec-to-C integration; never infer owner success."""
    require(git_text(root, "rev-parse", EC_COMMIT + "^{tree}") == EC_TREE
            and git_text(root, "show", "-s", "--format=%P", EC_COMMIT).split() == [EC_SOURCE],
            "The exact historical ec owner identity changed.")
    require(git_text(root, "rev-parse", PREDECESSOR + "^{tree}") == PREDECESSOR_TREE
            and git_text(root, "show", "-s", "--format=%P", PREDECESSOR).split() == [EC_COMMIT],
            "The exact PR integration C identity changed.")
    before, after = tree(root, EC_COMMIT), tree(root, PREDECESSOR)
    require(set(before) == set(after)
            and {p for p in before if before[p] != after[p]} == {INTEGRATION_WORKFLOW},
            "C must retain every ec entry and change only the reviewed RES03 workflow.")
    require(after[INTEGRATION_WORKFLOW] == ("100644", "blob", INTEGRATION_WORKFLOW_BLOB)
            and {p: after[p] for p in OWNER_CONTROLS}
                == {p: ("100644", "blob", blob) for p, blob in EC_CONTROL_BLOBS.items()},
            "The exact C workflow or inherited ec control bytes changed.")
    require(git_text(root, "rev-parse", PREDECESSOR + ":carr-library")
                == git_text(root, "rev-parse", EC_COMMIT + ":carr-library"),
            "C must preserve the complete ec product tree.")
    old = git(root, "show", EC_COMMIT + ":" + INTEGRATION_WORKFLOW)
    new = git(root, "show", PREDECESSOR + ":" + INTEGRATION_WORKFLOW)
    count20 = b"assert sum(int(x.get('tests', '0')) for x in suites) == 20, suites"
    count28 = b"assert sum(int(x.get('tests', '0')) for x in suites) == 28, suites"
    require(old.count(count20) == new.count(count28) == 1
            and old.replace(count20, count28) == new,
            "C must be the exact one-line 20-to-28 correction.")
    return after, {
        "canonical_predecessor": {"commit": EC_COMMIT, "tree": EC_TREE, "sole_parent": EC_SOURCE,
                                  "execution_result": "FAILURE_RETAINED_NOT_ACCEPTED"},
        "source_predecessor": {"commit": PREDECESSOR, "tree": PREDECESSOR_TREE,
                               "sole_parent": EC_COMMIT,
                               "role": "PR_ONLY_WORKFLOW_INTEGRATION_NOT_CANONICAL_OWNER"},
        "exact_workflow_inverse": True, "inherited_control_blobs": EC_CONTROL_BLOBS,
        "source_only_git_review": True, "owner_success_receipts_used": False,
    }


def reviewed_predecessor_tree(root):
    """Retain exact failed-owner and PR-only layers without outcome inference."""
    before, ec_review = reviewed_ec_predecessor_tree(root)
    previous = PREDECESSOR
    reviewed = []
    for link in RETAINED_SUCCESSOR_CHAIN:
        commit = link["commit"]
        require(link["sole_parent"] == previous
                and git_text(root, "show", "-s", "--format=%P", commit).split() == [previous]
                and git_text(root, "rev-parse", commit + "^{tree}") == link["tree"],
                "A retained predecessor parent or tree changed.")
        after = tree(root, commit)
        changed = {p for p in set(before) | set(after) if before.get(p) != after.get(p)}
        require(set(before) == set(after) and changed == set(link["changes"])
                and all(before.get(p) == tuple(row["before"])
                        and after.get(p) == tuple(row["after"])
                        for p, row in link["changes"].items()),
                "A retained predecessor differs from its finite exact blob/mode map.")
        if link["role"] == "RETAINED_SOURCE":
            require({p: before[p] for p in OWNER_CONTROLS}
                    == {p: after[p] for p in OWNER_CONTROLS},
                    "The retained S64 source changed inherited owner controls.")
        elif link["role"] == "FAILED_OWNER":
            require(changed == OWNER_CONTROLS
                    and git_text(root, "rev-parse", previous + ":carr-library")
                        == git_text(root, "rev-parse", commit + ":carr-library"),
                    "The retained failed O995 changed product bytes.")
        elif link["role"] in ("PR_ONLY_FIXTURE", "PR_ONLY_STUDIO_AGGREGATE"):
            require({p: row for p, row in before.items() if p.startswith(PRODUCTION_PREFIXES)}
                    == {p: row for p, row in after.items() if p.startswith(PRODUCTION_PREFIXES)}
                    and {p: before[p] for p in OWNER_CONTROLS}
                        == {p: after[p] for p in OWNER_CONTROLS},
                    "A PR-only layer changed production or owner control bytes.")
            if link["role"] == "PR_ONLY_STUDIO_AGGREGATE":
                path = ".github/workflows/carr-audio.yml"
                old, new = git(root, "show", previous + ":" + path), git(root, "show", commit + ":" + path)
                old_limit, new_limit = b"    timeout-minutes: 90\n", b"    timeout-minutes: 180\n"
                require(old.count(old_limit) == new.count(new_limit) == 1
                        and old.replace(old_limit, new_limit) == new,
                        "The PR-only Studio layer is not the exact aggregate allowance correction.")
        else:
            raise ValueError("Unknown retained predecessor role.")
        reviewed.append({"commit": commit, "tree": link["tree"], "sole_parent": previous,
                         "role": link["role"], "exact_changed_paths": sorted(changed),
                         "execution_acceptance": "NOT_GRANTED_BY_GIT_REVIEW"})
        before, previous = after, commit
    require(previous == FINAL_PREDECESSOR, "The final reviewed predecessor is not G70.")
    return before, {
        "retained_ec_predecessor": ec_review,
        "source_predecessor": reviewed[-1],
        "retained_layers": reviewed,
        "failed_owner_995": "FAILURE_RETAINED_NOT_ACCEPTED",
        "source_only_git_review": True, "owner_success_receipts_used": False,
    }


def reviewed_successor_tree(root, owner, source, ot, st, helper, reviewed_source,
                            binding_path, binding_sha256):
    """Admit one reviewed merge DAG and its original successful source-binding proof."""
    require(re.fullmatch("[0-9a-f]{40}", reviewed_source or "")
            and reviewed_source == source, "The explicit reviewed successor source differs.")
    require(binding_path is not None and re.fullmatch("[0-9a-f]{64}", binding_sha256 or ""),
            "The original successor binding proof and its reviewed hash are required.")
    proof_raw, proof = read_json(helper, binding_path, 8)
    require(sha(proof_raw) == binding_sha256, "The reviewed successor binding proof changed.")
    binder_path = ".github/scripts/canonical_product_source_binding.ps1"
    binder_raw = helper["read"](root / binder_path, 2 * helper["MIB"])
    require(identity(binder_raw)["git_blob"] == ot[binder_path][2], "Successor binder bytes differ.")
    opening = b"$binding = @'\n"
    closing = b"\n'@\n$binding | python -I -B -X utf8 -\nif ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n"
    require(binder_raw.startswith(opening) and binder_raw.endswith(closing),
            "The reviewed successor binder envelope differs.")
    repair = value_of(binder_raw[len(opening):-len(closing)], "REPAIR")
    require(type(repair) is dict
            and repair.get("schema") == "resonance.finite-reviewed-source-successor-controls/1",
            "Unknown reviewed successor binding recipe.")
    owner_tree = git_text(root, "rev-parse", owner + "^{tree}")
    source_tree = git_text(root, "rev-parse", source + "^{tree}")
    source_parents = git_text(root, "show", "-s", "--format=%P", source).split()
    require(repair["source"] == {
        "commit": source, "tree": source_tree, "parents": source_parents,
        "product_tree": git_text(root, "rev-parse", source + ":carr-library")},
        "The generated recipe names another source DAG.")
    require(repair["previous_owner"]["commit"] == SUCCESSOR_ANCHOR
            and repair["previous_owner"]["tree"] == SUCCESSOR_ANCHOR_TREE
            and repair["previous_owner"]["parents"] == [SUCCESSOR_ANCHOR_SOURCE]
            and repair["old_control_blobs"] == SUCCESSOR_CONTROL_BLOBS,
            "The generated recipe changed the retained failed-owner anchor.")
    # Keep the existing detailed predecessor checks. This extends their exact
    # historical anchor; it does not replace them with a generic ancestor test.
    historical_entries, historical_review = reviewed_predecessor_tree(root)
    require(git_text(root, "show", "-s", "--format=%P", SUCCESSOR_ANCHOR_SOURCE).split()
            == [FINAL_PREDECESSOR]
            and git_text(root, "show", "-s", "--format=%P", SUCCESSOR_ANCHOR).split()
            == [SUCCESSOR_ANCHOR_SOURCE]
            and git_text(root, "rev-parse", SUCCESSOR_ANCHOR + "^{tree}") == SUCCESSOR_ANCHOR_TREE,
            "The retained failed-owner ancestry differs.")
    anchor_source = tree(root, SUCCESSOR_ANCHOR_SOURCE)
    anchor = tree(root, SUCCESSOR_ANCHOR)
    require(all(anchor_source[p] == historical_entries[p] for p in OWNER_CONTROLS)
            and {p for p in set(anchor_source) | set(anchor) if anchor_source.get(p) != anchor.get(p)}
                == OWNER_CONTROLS
            and {p: anchor[p][2] for p in OWNER_CONTROLS} == SUCCESSOR_CONTROL_BLOBS,
            "The retained failed owner is not its exact three-control child.")
    def blobs(entries):
        return {p: row[2] for p, row in entries.items()}
    def delta(before, after):
        return {p: {"before": before.get(p), "after": after.get(p)}
                for p in sorted(set(before) | set(after)) if before.get(p) != after.get(p)}
    def map_digest(entries):
        return sha(json.dumps([[p, entries[p][2]] for p in sorted(entries)],
                              ensure_ascii=True, separators=(",", ":")).encode("ascii"))
    previous, current, seen = SUCCESSOR_ANCHOR, anchor, {SUCCESSOR_ANCHOR}
    chain = repair["source_chain"]
    require(type(chain) is list and bool(chain), "The exact reviewed source DAG is absent.")
    for link in chain:
        require(type(link) is dict and set(link) == {
            "commit", "tree", "parents", "delta", "merge_parents", "map_sha256"},
            "Unexpected reviewed source DAG entry.")
        commit = link["commit"]
        require(type(commit) is str and re.fullmatch("[0-9a-f]{40}", commit)
                and commit not in seen and link["parents"] and link["parents"][0] == previous
                and git_text(root, "show", "-s", "--format=%P", commit).split() == link["parents"]
                and git_text(root, "rev-parse", commit + "^{tree}") == link["tree"],
                "A reviewed source DAG parent or tree differs.")
        require([row["commit"] for row in link["merge_parents"]] == link["parents"][1:],
                "A reviewed merge-parent identity is missing.")
        for parent in link["merge_parents"]:
            require(set(parent) == {"commit", "tree", "parents"}
                    and git_text(root, "rev-parse", parent["commit"] + "^{tree}") == parent["tree"]
                    and git_text(root, "show", "-s", "--format=%P", parent["commit"]).split()
                        == parent["parents"], "A reviewed merge-parent tree differs.")
        after = tree(root, commit)
        require(set(current) <= set(after)
                and all(after[p][:2] == current[p][:2] for p in current)
                and all(row[:2] in (("100644", "blob"), ("100755", "blob")) for row in after.values())
                and all(after[p] == anchor[p] for p in OWNER_CONTROLS)
                and delta(blobs(current), blobs(after)) == link["delta"]
                and map_digest(after) == link["map_sha256"],
                "The complete reviewed source delta, modes or control preimages differ.")
        previous, current = commit, after
        seen.add(commit)
    require(previous == source and current == st
            and delta(blobs(anchor), blobs(st)) == repair["source_delta"]
            and repair["source_file_count"] == len(st), "The reviewed DAG does not end at exact S.")
    expected_delta = {p: {"before": st[p][2], "after": ot[p][2]} for p in OWNER_CONTROLS}
    require(proof.get("schema") == "resonance.owner-focused-source/1"
            and proof.get("status") == "SOURCE_BOUND"
            and proof.get("producer_commit") == owner and proof.get("producer_tree") == owner_tree
            and proof.get("producer_parents") == [source] and proof.get("composed_parent") == source
            and proof.get("composed_tree") == source_tree and proof.get("source_parents") == source_parents
            and proof.get("product_tree") == repair["source"]["product_tree"]
            and proof.get("current_control_correction_delta") == expected_delta
            and proof.get("current_source_correction_delta") == repair["source_delta"]
            and proof.get("historical_execution") == "NOT_TRANSFERRED"
            and proof.get("current_native_execution") == "NOT_RUN",
            "The primary source-binding proof belongs to another O/S or outcome.")
    prefixes = PRODUCTION_PREFIXES + ("carr-library/scripts/", "carr-library/tests/", "carr-library/packaging/")
    suffixes = (".py", ".json", ".lock", ".toml", ".in", ".c", ".h", ".rc", ".cmd", ".sql", ".txt")
    pins = {p: row[2] for p, row in ot.items() if p in OWNER_CONTROLS
            or p in ("carr-library/pyproject.toml", "carr-library/MANIFEST.in")
            or (p.startswith(prefixes) and p.endswith(suffixes))}
    require(proof.get("source_pins") == pins and len(pins) == repair["source_pin_count"]
            and proof.get("focused_modules") == 69
            and proof.get("current_focused_collection") == repair["focused_collection"]
            and proof.get("current_ordinary_allocation") == repair["ordinary_allocation"]
            and proof.get("current_ordinary_additions") == repair["ordinary_additions"],
            "The successful successor proof has stale source or allocation pins.")
    finite = proof.get("finite_source_successor", {})
    require(finite.get("source_chain") == chain and finite.get("source_delta") == repair["source_delta"]
            and finite.get("review_manifest_sha256") == repair["review_manifest_sha256"]
            and finite.get("historical_original_binder_blob") == SUCCESSOR_CONTROL_BLOBS[binder_path]
            and finite.get("historical_scope") == "ORIGINAL_SOURCE_BINDING_ONLY_NO_RUNTIME_EXECUTION_TRANSFER",
            "The successful proof does not retain its exact historical binding.")
    require(helper["read"](binding_path, 8 * helper["MIB"]) == proof_raw,
            "The original successor proof changed during admission.")
    return anchor, {
        "retained_predecessor": historical_review, "retained_owner": SUCCESSOR_ANCHOR,
        "reviewed_source": repair["source"], "reviewed_source_chain": chain,
        "original_successor_binding": identity(proof_raw),
        "original_successor_binding_file": binding_path.name,
        "source_only_git_review": True, "owner_success_receipts_used": False,
    }


def freeze(root, owner, inventory, originals, helper, external_inventory=None,
           reviewed_source=None, successor_binding=None, successor_binding_sha256=None):
    require(re.fullmatch("[0-9a-f]{40}", owner or ""), "An immutable reviewed owner commit is required.")
    require(Path(git_text(root, "rev-parse", "--show-toplevel")).resolve() == root.resolve()
            and git_text(root, "rev-parse", "HEAD") == owner
            and not git_text(root, "status", "--porcelain", "--untracked-files=no"),
            "The reviewed owner checkout is not exact and clean.")
    parents = git_text(root, "show", "-s", "--format=%P", owner).split()
    require(len(parents) == 1, "O must have exactly one source parent.")
    source = parents[0]
    ot, st = tree(root, owner), tree(root, source)
    require({p for p in set(ot) | set(st) if ot.get(p) != st.get(p)} == OWNER_CONTROLS,
            "O must change exactly the three owner controls.")
    if any((reviewed_source, successor_binding, successor_binding_sha256)):
        pt, predecessor_review = reviewed_successor_tree(
            root, owner, source, ot, st, helper, reviewed_source,
            successor_binding, successor_binding_sha256)
        product_ancestry = {"parents": git_text(root, "show", "-s", "--format=%P", source).split()}
    else:
        require(git_text(root, "show", "-s", "--format=%P", source).split() == [FINAL_PREDECESSOR],
                "S must be a direct sole child of the reviewed PR integration G70.")
        pt, predecessor_review = reviewed_predecessor_tree(root)
        product_ancestry = {"sole_parent": FINAL_PREDECESSOR}
    require(all(st.get(p) == pt.get(p) for p in OWNER_CONTROLS),
            "S must preserve all three inherited failed-O995 controls.")

    def source_file(path):
        require(ot.get(path, ())[:2] in (("100644", "blob"), ("100755", "blob")),
                "A regular immutable source blob is required: " + path)
        if path in EXACT_EMPTY_PRODUCTION_FILES:
            named = root / path
            before = named.lstat()
            require(ot[path][2] == "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"
                    and helper["stat"].S_ISREG(before.st_mode) and before.st_nlink == 1
                    and not getattr(before, "st_file_attributes", 0) & 0x400
                    and before.st_size == 0, "An exact empty source marker is required: " + path)
            with named.open("rb", buffering=0) as stream:
                require(helper["stamp"](os.fstat(stream.fileno())) == helper["stamp"](before),
                        "Empty source marker changed before read: " + path)
                data = stream.read(1)
                stream.seek(0)
                require(data == stream.read(1) == b""
                        and helper["stamp"](os.fstat(stream.fileno())) == helper["stamp"](before)
                        and helper["stamp"](named.lstat()) == helper["stamp"](before),
                        "Held empty source marker changed: " + path)
        else:
            data = helper["read"](root / path, 2 * helper["MIB"])
        require(identity(data)["git_blob"] == ot[path][2], "Checkout bytes differ: " + path)
        return data

    owner_tree = git_text(root, "rev-parse", owner + "^{tree}")
    source_tree = git_text(root, "rev-parse", source + "^{tree}")
    for path in OWNER_CONTROLS:
        source_file(path)
    inv_raw, inv, collection_originals = collection(helper, inventory, source, source_tree, st)
    external_record = None
    require(bool(external_inventory) == (EXTERNAL_TEST in st),
            "The exact external script requires its own separate original collection.")
    if external_inventory:
        ext_raw, ext, ext_originals = collection(
            helper, external_inventory, source, source_tree, st, external=True)
        source_file(EXTERNAL_TEST)
        source_file(EXTERNAL_HELPER)
        external_record = {
            "namespace": "EXACT_EXTERNAL_ROOT_SCRIPT",
            "source": source, "source_tree": source_tree,
            "module": EXTERNAL_TEST, "module_blob": st[EXTERNAL_TEST][2],
            "helper": EXTERNAL_HELPER, "helper_blob": st[EXTERNAL_HELPER][2],
            "collected": len(ext["nodes"]), "nodes": ext["nodes"],
            "nodeids_sha256": helper["nodes_digest"](ext["nodes"]),
            "original_nodes_sha256": ext["nodes_sha256"],
            "collection_sha256": sha(ext_raw), "originals": ext_originals,
            "focused_or_product_contract_membership": False,
            "execution_acceptance": "NOT_GRANTED_BY_COLLECTION",
        }
    for name in inv["requested_modules"]:
        source_file("carr-library/" + name)
    controller_path, driver_path = helper["CONTROLLER_PATH"], helper["DRIVER_PATH"]
    control_raw = source_file(controller_path)
    control = lambda name: value_of(control_raw, name)
    require(control("PRODUCT") == source and control("PRODUCT_TREE") == source_tree
            and control("DRIVER_BLOB") == ot[driver_path][2], "Controller product or driver binding differs.")
    source_file(driver_path)
    modules = control("MODULES")
    require(set(modules) == set(helper["RETAINED_MODULES"])
            and modules == {name: ot["carr-library/" + name][2] for name in modules}
            and set(modules) <= set(inv["requested_modules"]), "The complete original focused map differs.")
    selected_nodes = {name: [n for n in inv["nodes"] if n.startswith(name + "::")] for name in modules}
    focused_nodes = sorted(n for rows in selected_nodes.values() for n in rows)
    require(control("EXPECTED_COHORT_CASES") == len(focused_nodes)
            and control("EXPECTED_SKIPS") == helper["EXACT_POSIX_SKIPS"]
            and set(helper["EXACT_POSIX_SKIPS"]) <= set(focused_nodes),
            "Actual focused inventory or original POSIX exceptions differ.")
    known = control("KNOWN_COUNTS")
    require(set(known) <= set(modules) and all(known[m] == len(selected_nodes[m]) for m in known),
            "Controller known counts differ from independent collection.")
    production = {p: row for p, row in ot.items() if p.startswith(PRODUCTION_PREFIXES)}
    for path in production:
        source_file(path)
    require(control("EXPECTED_PRODUCTION_FILES") == len(production)
            and control("EXPECTED_PRODUCTION_PYTHON_FILES") == sum(p.endswith(".py") for p in production),
            "Controller production inventory differs from the immutable tree.")
    inventory_raw = source_file(WHEEL_INVENTORY)
    require(sha(inventory_raw) == WHEEL_INVENTORY_SHA256, "The reviewed pure wheel inventory recipe changed.")
    wheel = {"__name__": "_pure_source_wheel_inventory", "__file__": str(root / WHEEL_INVENTORY)}
    exec(compile(inventory_raw, str(root / WHEEL_INVENTORY), "exec"), wheel)
    config = tomllib.loads(source_file("carr-library/pyproject.toml").decode("utf-8"))
    payload, runtime = wheel["_inventory"](config, ot)
    require(control("EXPECTED_INSTALLED_PYTHON_FILES") == len(runtime), "Declared installed inventory differs.")
    lock = source_file("carr-library/packaging/windows-semantic-cp311.lock").decode("utf-8")
    expected = {
        "source_commit": owner, "source_tree": owner_tree,
        "controller_blob": ot[controller_path][2], "driver_blob": ot[driver_path][2],
        "collection_sha256": sha(inv_raw), "collected": len(focused_nodes),
        "nodeids_sha256": helper["nodes_digest"](focused_nodes),
        "production_files": len(production),
        "production_python_files": sum(p.endswith(".py") for p in production),
        "runtime_python_files": len(runtime), "wheel_payload_files": len(payload),
        "locked_dependencies": len(re.findall(r"^([A-Za-z0-9_.-]+)==([^\s]+)", lock, re.M)),
        "modules": {name: {"blob": modules[name], "case_count": len(selected_nodes[name]),
                           "nodeids_sha256": helper["nodes_digest"](selected_nodes[name])}
                    for name in sorted(modules)},
        "subsets": {},
    }
    for key, (module_key, digest_key) in helper["SUBSETS"].items():
        names = list(control(module_key))
        require(set(names) <= set(modules), "Unknown focused subset module.")
        nodes = [node for name in names for node in selected_nodes[name]]
        digest = helper["nodes_digest"](nodes)
        require(digest == control(digest_key), "Actual source subset fingerprint differs.")
        expected["subsets"][key] = {"modules": names, "case_count": len(nodes), "nodeids_sha256": digest}
    workflow = source_file(OWNER_WORKFLOW)
    workflow_text = workflow.decode("utf-8")
    headers = list(re.finditer(r"^      - name: (.+)$", workflow_text, re.M))
    gates = {}
    for mode in ("source", "installed"):
        suffix = " 2>&1 | Tee-Object 'owner-install-results/" + mode + "-contracts.txt'"
        lines = [row for row in re.finditer(r"^.*$", workflow_text, re.M)
                 if "scripts/ci_check.py " in row.group() and row.group().rstrip().endswith(suffix)]
        require(len(lines) == 1, "The original paired owner contract command is not unique.")
        preceding = [row for row in headers if row.start() < lines[0].start()]
        require(preceding, "The paired command has no named owner step.")
        name = preceding[-1].group(1)
        block = helper["owner_contract_step"](workflow, name)
        selectors, digest = helper["owner_contract_command"](block, mode)
        gates[mode] = {"step_name": name, "step_sha256": sha(block),
                       "command_sha256": digest, "selectors": selectors}
    common = set(gates["source"]["selectors"]) & set(gates["installed"]["selectors"])
    require(set(helper["MANDATORY_CONTRACT_MODULES"]) | set(helper["EXACT_SCRIPT_CONTRACT_MODULES"]) <= common,
            "A mandatory paired module or finite RES07 fixture is absent.")
    for name in set(gates["source"]["selectors"]) | set(gates["installed"]["selectors"]):
        source_file("carr-library/" + name)
    expected["paired_contracts"] = {
        "workflow_blob": ot[OWNER_WORKFLOW][2],
        "module_blobs": {name: ot["carr-library/" + name][2] for name in sorted(common)},
        "gates": gates,
    }
    helper["SOURCE_EXPECTATIONS"] = expected
    helper["source_expectations"]({"source_commit": owner, "source_tree": owner_tree})
    require(git_text(root, "rev-parse", "HEAD") == owner
            and not git_text(root, "status", "--porcelain", "--untracked-files=no")
            and helper["read"](inventory, 32 * helper["MIB"]) == inv_raw
            and (not external_inventory or helper["read"](
                external_inventory, 32 * helper["MIB"]) == ext_raw),
            "Reviewed source or collection changed during the freeze.")
    return {
        "schema": FROZEN_SCHEMA, "status": "SOURCE_EXPECTATIONS_FROZEN_PRODUCER_IDS_UNBOUND",
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
        "owner": {"commit": owner, "tree": owner_tree, "sole_parent": source},
        "product": {"commit": source, "tree": source_tree, **product_ancestry},
        "predecessor_review": predecessor_review,
        "owner_control_blobs": {p: ot[p][2] for p in sorted(OWNER_CONTROLS)},
        "template_files": {p: identity(raw) for p, raw in originals.items()},
        "source_collection_originals": collection_originals,
        "external_collection": external_record,
        "collection_scope": {"whole_modules": len(inv["requested_modules"]), "whole_nodes": len(inv["nodes"]),
                             "focused_modules": len(modules), "focused_nodes": len(focused_nodes)},
        "source_wheel_inventory_helper": identity(inventory_raw),
        "expectations": expected, "expectations_sha256": helper["expectations_digest"](expected),
        "run_id": None, "run_attempt": None, "workflow_id": None, "job_id": None,
        "owner_success_receipts_used": False, "native_execution": "NOT_RUN", "activation": "NOT_RUN",
    }


def render(frozen_path, frozen_sha256, admission_path, api_root, originals, helper):
    frozen_raw, frozen = read_json(helper, frozen_path)
    require(re.fullmatch("[0-9a-f]{64}", frozen_sha256 or "") and sha(frozen_raw) == frozen_sha256,
            "The independently retained frozen expectation file changed.")
    require(frozen.get("schema") == FROZEN_SCHEMA
            and frozen.get("status") == "SOURCE_EXPECTATIONS_FROZEN_PRODUCER_IDS_UNBOUND"
            and frozen.get("owner_success_receipts_used") is False
            and all(frozen.get(k) is None for k in ("run_id", "run_attempt", "workflow_id", "job_id"))
            and type(frozen.get("template_files")) is dict
            and set(frozen["template_files"]) == {HELPER, WORKFLOW}
            and frozen["template_files"][HELPER] == identity(originals[HELPER]),
            "Unknown, bound or differently guarded expectation freeze.")
    expected = frozen["expectations"]
    helper["SOURCE_EXPECTATIONS"] = expected
    require(helper["expectations_digest"](expected) == frozen.get("expectations_sha256"),
            "Frozen expectation digest differs.")
    admission_raw, admission = read_json(helper, admission_path, 2)
    require(type(admission.get("schema")) is int and admission["schema"] == 1
            and admission.get("status") == "EXACT_SUCCESSFUL_OWNER_PRODUCER",
            "A genuine successful owner admission record is required.")
    profile = helper["binding"](admission.get("binding", {}))
    require(set(profile) == set(helper["PROFILE"])
            and profile["source_commit"] == frozen["owner"]["commit"]
            and profile["source_tree"] == frozen["owner"]["tree"],
            "Admitted producer differs from the independently frozen owner.")
    metadata = {name: read_json(helper, api_root / name, 2) for name in API_FILES}
    require(admission.get("original_api_metadata") == {
        name: helper["identity"](raw) for name, (raw, _) in metadata.items()},
        "Original run, attempt-job or artifact metadata hashes differ.")
    run, jobs, artifacts = (metadata[name][1] for name in API_FILES)
    require(helper["admit_run"](run, jobs, profile) == admission.get("owner_job")
            and helper["admit_artifact"](artifacts, profile) == admission.get("artifact"),
            "Original successful producer metadata was not admitted.")
    frozen_time = datetime.fromisoformat(frozen["frozen_at_utc"])
    completed = datetime.fromisoformat(jobs["jobs"][0]["completed_at"].replace("Z", "+00:00"))
    require(frozen_time.tzinfo is not None and completed.tzinfo is not None and frozen_time <= completed,
            "Source expectations were not frozen before owner completion.")
    changes = {p: [] for p in originals}
    text = originals[HELPER].decode("utf-8")
    for name, value in (("PROFILE", profile), ("SOURCE_EXPECTATIONS", expected)):
        old = ast.get_source_segment(text, assignment(text, name))
        changes[HELPER].append((old, name + " = " + pprint.pformat(value, sort_dicts=True, width=100)))
    for key, (field, old) in ENV_FIELDS.items():
        value = helper["expectations_digest"](expected) if field is None else profile[field]
        new = "'" + str(value) + "'" if field in ("run_id", "run_attempt", "workflow_id", "job_id") else str(value)
        changes[WORKFLOW].append(("  " + key + ": " + old, "  " + key + ": " + new))
    result, receipts = {}, []
    for path, raw in originals.items():
        text = raw.decode("utf-8")
        for old, new in changes[path]:
            require(text.count(old) == 1, "An exact binding location changed.")
            text = text.replace(old, new, 1)
        inverse = text
        for old, new in reversed(changes[path]):
            require(inverse.count(new) == 1, "The binding inverse is ambiguous.")
            inverse = inverse.replace(new, old, 1)
        require(inverse.encode("utf-8") == raw and "UNBOUND_FINAL_PRODUCER" not in text,
                "Nonbinding template bytes changed or producer data remains unbound.")
        result[path] = text.encode("utf-8")
        receipts.append({"path": path, "before": identity(raw), "after": identity(result[path]),
                         "exact_inverse": True, "binding_replacements": len(changes[path])})
    def nonbinding_ast(raw):
        body = ast.parse(raw)
        body.body = [n for n in body.body if not (isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id in ("PROFILE", "SOURCE_EXPECTATIONS")
                             for t in n.targets))]
        return ast.dump(body, include_attributes=False)
    require(nonbinding_ast(originals[HELPER]) == nonbinding_ast(result[HELPER]),
            "A helper function or nonbinding AST changed.")
    require(value_of(result[HELPER], "PROFILE") == profile
            and value_of(result[HELPER], "SOURCE_EXPECTATIONS") == expected,
            "Rendered binding data differs.")
    require(helper["read"](frozen_path, 32 * helper["MIB"]) == frozen_raw
            and helper["read"](admission_path, 2 * helper["MIB"]) == admission_raw
            and all(helper["read"](api_root / name, 2 * helper["MIB"]) == raw
                    for name, (raw, _) in metadata.items()), "An admitted input changed while rendering.")
    return result, {
        "schema": "resonance.source-owned-consumer-render/1",
        "status": "ADMITTED_BINDING_DATA_RENDERED_NOT_ACTIVATED",
        "required_sole_parent": profile["source_commit"], "profile": profile,
        "frozen_file": helper["identity"](frozen_raw),
        "expectations_sha256": helper["expectations_digest"](expected),
        "producer_admission": helper["identity"](admission_raw),
        "original_api_metadata": admission["original_api_metadata"],
        "freeze_template_files": frozen["template_files"],
        "render_template_files": {p: identity(raw) for p, raw in originals.items()},
        "separate_external_collection": frozen.get("external_collection"),
        "files": receipts, "all_helper_functions_unchanged": True,
        "artifact_download": "NOT_RUN", "owner_wheel_admission": "REQUIRED_BY_UNCHANGED_CONSUMER",
        "native_execution": "NOT_RUN", "activation": "NOT_RUN",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("check-template", "freeze", "render"))
    parser.add_argument("--template-root", type=Path, required=True)
    parser.add_argument("--workflow-sha256", required=True)
    parser.add_argument("--owner-checkout", type=Path)
    parser.add_argument("--owner")
    parser.add_argument("--source-inventory", type=Path)
    parser.add_argument("--external-inventory", type=Path)
    parser.add_argument("--reviewed-source")
    parser.add_argument("--successor-binding", type=Path)
    parser.add_argument("--successor-binding-sha256")
    parser.add_argument("--frozen", type=Path)
    parser.add_argument("--frozen-sha256")
    parser.add_argument("--admission", type=Path)
    parser.add_argument("--api-directory", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    originals, helper = templates(args.template_root.resolve(strict=True), args.workflow_sha256)
    if args.operation == "check-template":
        require(not any((args.owner_checkout, args.owner, args.source_inventory, args.external_inventory, args.frozen,
                         args.frozen_sha256, args.admission, args.api_directory, args.output, args.report,
                         args.reviewed_source, args.successor_binding, args.successor_binding_sha256)),
                "Template inspection takes no source, producer or output inputs.")
        print(json.dumps({"status": "PINNED_UNBOUND_TEMPLATES_CHECKED",
                          "files": {p: identity(raw) for p, raw in originals.items()},
                          "source_expectations": None, "activation": "NOT_RUN"}, indent=2))
        return 0
    require(args.output and not args.output.exists(), "A fresh output path is required.")
    if args.operation == "freeze":
        require(all((args.owner_checkout, args.owner, args.source_inventory))
                and not any((args.frozen, args.frozen_sha256, args.admission, args.api_directory, args.report)),
                "Freeze requires only reviewed owner source and original independent collection.")
        root = args.owner_checkout.resolve(strict=True)
        require(not args.output.resolve().is_relative_to(root)
                and not args.output.resolve().is_relative_to(args.template_root.resolve()),
                "Freeze output must be outside source and templates.")
        record = freeze(root, args.owner, args.source_inventory.resolve(strict=True), originals, helper,
                        args.external_inventory.resolve(strict=True) if args.external_inventory else None,
                        args.reviewed_source,
                        args.successor_binding.resolve(strict=True) if args.successor_binding else None,
                        args.successor_binding_sha256)
        helper["write_new"](args.output, record)
        print(json.dumps({"status": record["status"], "output": str(args.output),
                          "frozen_sha256": sha(args.output.read_bytes()),
                          "expectations_sha256": record["expectations_sha256"],
                          "scope": record["collection_scope"], "activation": "NOT_RUN"}, indent=2))
        return 0
    require(all((args.frozen, args.frozen_sha256, args.admission, args.api_directory, args.report))
            and not any((args.owner_checkout, args.owner, args.source_inventory, args.external_inventory,
                         args.reviewed_source, args.successor_binding, args.successor_binding_sha256))
            and not args.report.exists() and not args.report.resolve().is_relative_to(args.output.resolve()),
            "Render needs retained freeze hash, original successful admission/API metadata and fresh separate outputs.")
    require(not args.output.resolve().is_relative_to(args.template_root.resolve()),
            "Rendered controls must be outside templates.")
    files, report = render(args.frozen, args.frozen_sha256, args.admission,
                           args.api_directory, originals, helper)
    args.output.mkdir()
    for name, raw in files.items():
        path = args.output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        helper["write_raw"](path, raw)
    require({p.relative_to(args.output).as_posix() for p in args.output.rglob("*") if p.is_file()}
            == {HELPER, WORKFLOW}, "Exactly two generated controls are required.")
    helper["write_new"](args.report, report)
    print(json.dumps({"status": report["status"], "required_sole_parent": report["required_sole_parent"],
                      "report": str(args.report), "activation": "NOT_RUN"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
