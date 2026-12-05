"""Complete source and native controller for the exact current-product Reader.

Three independent checkouts remain explicit. The original helper source163,
native-controller12, prerequisite190, process binding and cleanup predicates
are reused from their unchanged reviewed controller. New evidence adds actual
current-product source/state/widget/worker origins and read-only diagnostics.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from hashlib import sha1, sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import stat
import sys
import traceback
from types import SimpleNamespace
import unittest
from uuid import uuid4

CONTROL = Path(__file__).resolve().parents[2]
DRIVER_PATH = "carr-library/scripts/windows_current_product_nvda_reader.py"
DIAGNOSTIC_PATH = "carr-library/scripts/observe_owned_endpoint_cleanup.py"
SETUPAPI_PATH = "carr-library/scripts/observe_owned_setupapi_removal.py"
SETUPAPI_BLOB = "0a85351093936a5f0d0a396471e8cac92c56a7c4"
PNP_PATH = "carr-library/scripts/observe_owned_devnode_cleanup.py"
PNP_BLOB = "aac8d38d1de0649406d112ac7702a4ca4bcb56e9"
LOADED_DRIVER_PATH = "carr-library/scripts/observe_owned_loaded_driver.py"
LOADED_DRIVER_BLOB = "50971ca50108d92accd09ce7c983ee2666ab778f"
OWNED_SERVICE_CORE_PATH = "carr-library/scripts/owned_vbcable_service.py"
OWNED_SERVICE_CORE_BLOB = "f34765646e867af04a87aa4d1c81b32f229ec3f7"
OWNED_SERVICE_PATH = "carr-library/scripts/qualify_owned_vbcable_cleanup.py"
OWNED_SERVICE_BLOB = "8c6d97b1e9e38ce445226f92607a2146c4d05c9a"
OWNED_SERVICE_CLEANUP_PATH = "carr-library/scripts/cleanup_current_product_vbcable.ps1"
OWNED_SERVICE_CLEANUP_BLOB = "13cd686ba859d780f09f42ed84cc89255016cebc"
MANIFEST_PATH = "carr-library/tests/current_product_nvda_source_cases.json"
DRIVER_BLOB = "40db3ba87f22c1f608afdc560b0a4fceed51892e"
DIAGNOSTIC_BLOB = "ee5d30ecf35b5debf359e0d780f77c15f731f694"
MANIFEST_BLOB = "cfec6fd060ea5bc622996c9751e5519139d0f843"
SUPPORT_BLOB = "021aae187fb401c925abb80724737f90def8e393"
METHOD_COUNT = 266
PRIOR_PRODUCT_GATE = {
    "product": {
        "commit": "0c5c8fa6a22f7456a960084a8d4980a20575bb2d",
        "tree": "8d4b269947af3c62dc3a5014f4f1b0f0cdab32b3",
        "source_tree": "1464dcdd4e47c9a48332ddd58ce7ce174c28fe7c",
        "bootstrap_tree": "f0122ae5349f55ccf39137ca85961e230bfc2212"
    },
    "control": "3cf08eec61e5512f6df20089e62a5780b5a79f8d",
    "run_id": "47263274923", "run_attempt": "1",
    "original_proof_commit": "289755e3b62e0815d8b6a5938444969e8345f91c",
    "original_proof_tree": "887f2b4956a9d5116a40ba3e0c77bd4d4a225f67",
    "original_proof_prefix": "review/source-gate-3cf08e-originals-20261204/",
    "manifest_sha256": "f008f0de898cbf9faa14cae061e96108be241fa7ec151a714f6959cee1a85c16",
    "scope": "ROOT_REVIEWED_FULL317_HISTORICAL_0c_PRODUCT_SOURCE",
    "proof_readmission_in_this_run": "NOT_RUN",
    "native_product_acceptance": "SEPARATE_GATE",
}
CURRENT_PRODUCT_SOURCE_GATE_REFERENCE = {
    "source_repository": "Oleksii-debug/AudioTacticalFPS",
    "execution_repository": "Oleksii-debug/AudioTacticalFPS",
    "product": {
        "commit": "4fbf6ead8c7d9d531e9a4fb5b91c88fef5732525",
        "tree": "a35cc0a0b54092396bd28f4dd2815b5a8451c625",
        "source_tree": "9e2d381fa8d26d5a1a050a0b8c24f6d48c848c12",
        "bootstrap_tree": "f0122ae5349f55ccf39137ca85961e230bfc2212"
    },
    "control": "c927a4313e4f2290641ea9f7e72b5bfd8152812f",
    "control_tree": "1a5fbca75f2c6d042e9241ca81f0b9fef67046c6",
    "workflow_path": ".github/workflows/current-product-hymt3-source.yml",
    "controller_git_blob": "9fdfe2340442efeb5998887662c92588992e5d8c",
    "manifest_git_blob": "bf6dfd59419d42138e2bb7156c37fae71f166480",
    "run_id": "UNBOUND",
    "run_attempt": "UNBOUND",
    "original_proof_commit": "UNBOUND",
    "original_proof_tree": "UNBOUND",
    "scope": "SEPARATE_FULL383_INSTALLER_PRODUCT_SOURCE",
    "status": "UNBOUND_NOT_ACCEPTED",
    "proof_readmission_in_this_run": "NOT_RUN",
    "native_publication_authority": "SEPARATE_ROOT_REVIEW_OF_FULL383_AND_CURRENT429_ORIGINALS",
    "native_execution_repository": "UNBOUND",
    "native_execution_visibility": "PRIVATE_REQUIRED",
    "native_execution_workflow": "UNBOUND",
    "native_execution_head": "UNBOUND",
    "native_execution_run_id": "UNBOUND",
    "native_execution_run_attempt": "UNBOUND",
    "native_original_proof": "UNBOUND"
}
MAX_JSON, CHUNK, MAX_FRAME = 8 * 1024 * 1024, 6144, 16384
SOURCE_CLAIMS = dict(source_only=True, application_build="NOT_RUN", application_install="NOT_RUN",
    native_nvda="NOT_RUN", native_audio="NOT_RUN", driver_preparation="NOT_RUN",
    semantic_listening="NOT_RUN", acoustic_text_identity="NOT_ESTABLISHED",
    complete_product_acceptance="NOT_RUN", physical_hearing="NOT_RUN")
EXTRA_ORIGINALS = {
    "owned-service-baseline.json": MAX_JSON, "owned-service-finalize.json": MAX_JSON,
    "owned-endpoint-cleanup.json": MAX_JSON,
    **{"owned-service/" + mode + suffix: (MAX_JSON if suffix in (".audio.json", ".json")
        else 65536 if suffix == ".request.json" else 256 * 1024)
       for mode in ("baseline", "finalize")
       for suffix in (".audio.json", ".request.json", ".json", ".stdout.bin", ".stderr.bin")},
    "owned-service/cleanup.audio.json": MAX_JSON,
    "owned-service/cleanup.request.json": 65536,
    "owned-service/cleanup.owner.json": MAX_JSON,
    "owned-service/cleanup.final-audio.json": MAX_JSON,
    "owned-service/cleanup.stderr.bin": 256 * 1024,
    "owned-service/finalize.handoff.json": 65536,
    "product-source/qualification.json": MAX_JSON,
    "product-source/unittest-original.log": MAX_JSON,
    "current-product-reader.json": MAX_JSON,
    "device-relations.json": MAX_JSON, "service-after-refusal.json": MAX_JSON,
    "cleanup-readonly-admission.json": MAX_JSON,
    "setupapi-after-refusal.json": MAX_JSON,
    "readonly-endpoint/setupapi-after-refusal.json": 512 * 1024,
    "devnodes-before-removal.json": MAX_JSON, "devnodes-after-refusal.json": MAX_JSON,
    **{"readonly-endpoint/" + mode + suffix: (MAX_JSON if suffix == ".audio.json" else 65536)
       for mode in ("devnodes-before-removal", "devnodes-after-refusal")
       for suffix in (".json", ".request.json", ".audio.json", ".stdout.bin", ".stderr.bin")},

    "loaded-driver-before-removal.json": MAX_JSON, "loaded-driver-after-refusal.json": MAX_JSON,
    **{"readonly-endpoint/" + mode + suffix: (MAX_JSON if suffix == ".audio.json" else 65536)
       for mode in ("loaded-driver-before-removal", "loaded-driver-after-refusal")
       for suffix in (".json", ".request.json", ".audio.json", ".stdout.bin", ".stderr.bin")},
    "native/reader-source.txt": 16384,
    "native/reader-state-before.json": 65536,
    "native/reader-state-after.json": 65536,
    **{"readonly-endpoint/" + mode + suffix: (65536 if suffix.endswith(".bin") else MAX_JSON)
       for mode in ("device-relations", "service-after-refusal")
       for suffix in (".json", ".request.json", ".audio.json", ".stdout.bin", ".stderr.bin")},
}


def require(value, message):
    if not value:
        raise ValueError(message)


def keep(first, error, label):
    if first is None:
        return error
    if error is not first and len(getattr(first, "__notes__", ())) < 16:
        first.add_note(label + ": " + repr(error))
    return first


def same(left, right):
    return json.dumps(left, sort_keys=True, ensure_ascii=True, allow_nan=False) == json.dumps(
        right, sort_keys=True, ensure_ascii=True, allow_nan=False)


def blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def load_file(path, name, expected):
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and not path.is_symlink()
            and not getattr(before, "st_file_attributes", 0) & 0x400
            and 0 < before.st_size <= 512 * 1024,
            "A pinned controller source is absent, indirect, empty or oversized.")
    identity = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns)
    with path.open("rb") as stream:
        require(identity(os.fstat(stream.fileno())) == identity(before),
                "A pinned controller source changed before opening.")
        raw = stream.read(before.st_size + 1)
        require(identity(os.fstat(stream.fileno())) == identity(before),
                "A pinned controller source changed while reading.")
    require(identity(path.lstat()) == identity(before) and len(raw) == before.st_size
            and blob(raw) == expected and name not in sys.modules,
            "A complete pinned controller/helper changed or its namespace is occupied.")
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, "The explicit controller cannot load.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        exec(compile(raw, str(path), "exec", dont_inherit=True), module.__dict__)
    except BaseException:
        if sys.modules.get(name) is module:
            del sys.modules[name]
        raise
    return module



@contextmanager
def service_receiver():
    name = "_current_reader_owned_service_" + uuid4().hex
    module, first = None, None
    try:
        module = load_file(CONTROL / OWNED_SERVICE_PATH, name, OWNED_SERVICE_BLOB)
        require(sys.modules.get(name) is module, "The exact service receiver has another module owner.")
        yield module
    except BaseException as error:
        first = error
    finally:
        if module is not None:
            try:
                require(sys.modules.get(name) is module, "The private service receiver changed before close.")
                del sys.modules[name]
            except BaseException as error:
                first = keep(first, error, "Owned service receiver namespace close")
    if first is not None:
        raise first


def context(args):
    driver = load_file(CONTROL / DRIVER_PATH, "_current_reader_controller_driver", DRIVER_BLOB)
    support = load_file(CONTROL / "carr-library/scripts/qualify_process_script_binding_native.py",
                        "_current_reader_original_native_control", SUPPORT_BLOB)
    product, helpers, control = driver.independent_roots(args.product, args.helpers, CONTROL)
    evidence = args.evidence.resolve(strict=True)
    temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    require(evidence.is_relative_to(temp) and evidence != temp
            and all(not evidence.is_relative_to(root) and not root.is_relative_to(evidence)
                    for root in (product, helpers, control))
            and re.fullmatch(r"[0-9a-f]{40}", args.control_commit) is not None
            and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode == 1,
            "Use fresh current-run evidence outside all three exact isolated checkouts.")
    identities = dict(product=driver.identity(product, driver.PRODUCT),
                      helpers=driver.identity(helpers, driver.HELPERS),
                      control=driver.identity(control, {"commit": args.control_commit}))
    gate = None
    if args.phase == "source-contracts":
        expected = (3, 11, 9) if sys.platform == "win32" else (3, 11, 18)
        require(sys.platform in ("win32", "linux") and platform.python_implementation() == "CPython"
                and sys.version_info[:3] == expected and sys.maxsize == 2**63 - 1
                and platform.machine().lower() in ("amd64", "x86_64")
                and sys.prefix != sys.base_prefix and not list(importlib.metadata.distributions()),
                "Use the exact platform-specific stdlib-only source venv.")
    else:
        _, _, gate, old_identity = support.context(SimpleNamespace(
            source=helpers, evidence=evidence, control_commit=args.control_commit))
        require(old_identity["source"] == identities["helpers"]
                and old_identity["control"] == identities["control"],
                "The unchanged native controller observes another helper/control checkout.")
    require(Path(os.environ["CURRENT_PRODUCT_ROOT"]).resolve(strict=True) == product
            and Path(os.environ["CURRENT_PRODUCT_HELPERS"]).resolve(strict=True) == helpers,
            "The source fixture roots must match these exact independent product/helper roots.")
    return product, helpers, evidence, driver, support, gate, identities


def test_names(suite):
    result = []
    for item in suite:
        result.extend(test_names(item) if isinstance(item, unittest.TestSuite) else [item.id()])
    return result


def manifest_value(support):
    raw = support.original(CONTROL / MANIFEST_PATH, 65536)
    require(blob(raw) == MANIFEST_BLOB, "The complete new source manifest changed.")
    value = support.decode(raw)
    require(value.get("schema") == "resonance-current-product-nvda-source-cases/1"
            and value.get("required_methods") == METHOD_COUNT,
            "The complete current Reader source inventory differs.")
    return value, raw


def expected_inventories(manifest):
    return [dict(module=row["path"], required_methods=row["required_methods"],
                 test_methods=["_current_product_nvda_source_" + str(index) + "." + method
                               for method in row["test_methods"]])
            for index, row in enumerate(manifest["modules"])]


def require_product_source(record, raw_log, manifest, controller_raw, manifest_raw,
                           control_commit, product, helpers, run_id, run_attempt):
    expected = expected_inventories(manifest)
    tests = dict(run=METHOD_COUNT, failures=0, errors=0, skipped=0,
                 expected_failures=0, unexpected_successes=0)
    require(type(record) is dict and record.get("schema") == "resonance-current-product-nvda-source/1"
            and record.get("status") == "PASS" and record.get("tests") == tests
            and record.get("required_methods") == METHOD_COUNT
            and record.get("source_only") is True
            and record.get("source163", {}).get("status") == "PASS"
            and record["source163"].get("methods") == 163,
            "Every complete new current-product source contract must pass with zero skips.")
    identities = record.get("identity_before")
    require(type(identities) is dict and set(identities) == {"product", "helpers", "control"}
            and identities["product"] == product and identities["helpers"] == helpers
            and identities["control"].get("commit") == control_commit
            and identities == record.get("identity_after")
            and record.get("run_id") == run_id and record.get("run_attempt") == run_attempt,
            "The new source receipt belongs to another product/helper/control/run.")
    require(record.get("controller_sha256") == sha256(controller_raw).hexdigest()
            and record.get("manifest") == dict(bytes=len(manifest_raw), sha256=sha256(manifest_raw).hexdigest(),
                                              git_blob_sha1=blob(manifest_raw))
            and manifest.get("product") == product and manifest.get("helpers") == helpers
            and record.get("original_log") == dict(bytes=len(raw_log), sha256=sha256(raw_log).hexdigest())
            and record.get("module_inventories") == expected,
            "The complete new source methods or original log/driver identity changed.")
    compiled = record.get("compiled_sources")
    require(type(compiled) is dict and set(compiled) == {
                row["root"] + ":" + row["path"] for row in manifest["compile_files"]},
            "A complete current Reader source file was omitted.")
    for row in manifest["compile_files"]:
        observed = compiled[row["root"] + ":" + row["path"]]
        require(type(observed) is dict and observed.get("git_blob_sha1") == row["git_blob_sha1"]
                and type(observed.get("bytes")) is int and observed["bytes"] == row["bytes"]
                and type(observed.get("sha256")) is str and re.fullmatch(r"[0-9a-f]{64}", observed["sha256"]),
                "A compiled current Reader source differs from its complete immutable inventory.")

    interpreted = record.get("interpreted_sources")
    rows = manifest.get("interpreted_files")
    require(type(rows) is list and len(rows) == 2
            and {(row["root"], row["path"], row["git_blob_sha1"]) for row in rows} == {
                ("control", OWNED_SERVICE_CLEANUP_PATH, OWNED_SERVICE_CLEANUP_BLOB),
                ("helpers", "carr-library/scripts/vbcable_audio.ps1", "ece0ea4366c1da1a4d83b3744640887bf257cbc7")}
            and type(interpreted) is dict and set(interpreted) == {
                row["root"] + ":" + row["path"] for row in rows},
            "Both complete interpreted cleanup sources must be retained separately from Python compilation.")
    for row in rows:
        value = interpreted[row["root"] + ":" + row["path"]]
        require(type(value) is dict and set(value) == {"bytes", "sha256", "git_blob_sha1"}
                and type(value["bytes"]) is int and 0 < value["bytes"] == row["bytes"] <= 512 * 1024
                and value["git_blob_sha1"] == row["git_blob_sha1"]
                and type(value["sha256"]) is str and re.fullmatch(r"[0-9a-f]{64}", value["sha256"]),
                "A complete interpreted service cleanup source changed.")
    text = raw_log.decode("utf-8")
    actual = re.findall(r"^(test_\S+) \(([^)]+)\) \.\.\. (.*)$", text, re.MULTILINE)
    wanted = sorted(name for row in expected for name in row["test_methods"])
    require(len(actual) == METHOD_COUNT
            and sorted(owner for _, owner, _ in actual) == wanted
            and all(owner.endswith("." + name) for name, owner, _ in actual)
            and all(status == "ok" for _, _, status in actual)
            and re.search(r"\nRan " + str(METHOD_COUNT) + r" tests in [0-9.]+s\n\nOK\n\Z", text) is not None,
            "The original unittest stream omitted, skipped or replaced an actual required method.")
    return dict(status="PASS", methods=METHOD_COUNT, product=product, helpers=helpers,
                original_log=record["original_log"], manifest=record["manifest"])


def source_gate(evidence, driver, support, control_commit):
    manifest, raw = manifest_value(support)
    return require_product_source(
        support.decode(support.original(evidence / "product-source/qualification.json", MAX_JSON)),
        support.original(evidence / "product-source/unittest-original.log", MAX_JSON),
        manifest, support.original(Path(__file__), 512 * 1024), raw, control_commit,
        driver.PRODUCT, driver.HELPERS, os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"])


def source_contracts(args, product, helpers, evidence, driver, support, record):
    record["source163"] = support.source_gate(evidence, None, args.control_commit)
    require(not any(name.split(".", 1)[0] in {"carr_library", "bootstrap"} for name in sys.modules),
            "The new source gate starts without ambient product application modules.")
    manifest, manifest_raw = manifest_value(support)
    require(manifest.get("product") == driver.PRODUCT and manifest.get("helpers") == driver.HELPERS,
            "The new source manifest conflates independent product and helper identities.")
    roots = dict(product=product, helpers=helpers, control=CONTROL)
    compiled = {}
    for row in manifest["compile_files"]:
        require(row["root"] in roots, "The source manifest names an unadmitted checkout.")
        path = roots[row["root"]] / row["path"]
        raw = driver.source_bytes(path)
        require(driver.blob(raw) == row["git_blob_sha1"] and len(raw) == row["bytes"],
                "A complete selected new source differs from its literal Git blob.")
        compile(raw, str(path), "exec", dont_inherit=True)
        compiled[row["root"] + ":" + row["path"]] = dict(
            bytes=len(raw), sha256=sha256(raw).hexdigest(), git_blob_sha1=blob(raw))
    interpreted = {}
    for row in manifest["interpreted_files"]:
        require(row["root"] in roots, "An interpreted source names an unadmitted checkout.")
        path = roots[row["root"]] / row["path"]
        raw = driver.source_bytes(path)
        require(driver.blob(raw) == row["git_blob_sha1"] and len(raw) == row["bytes"],
                "A complete interpreted service cleanup source differs from its immutable pin.")
        interpreted[row["root"] + ":" + row["path"]] = dict(
            bytes=len(raw), sha256=sha256(raw).hexdigest(), git_blob_sha1=blob(raw))
    controller = driver.source_bytes(Path(__file__))
    compile(controller, str(Path(__file__)), "exec", dont_inherit=True)
    record.update(required_methods=METHOD_COUNT, compiled_sources=compiled, interpreted_sources=interpreted,
        controller_sha256=sha256(controller).hexdigest(),
        manifest=dict(bytes=len(manifest_raw), sha256=sha256(manifest_raw).hexdigest(),
                      git_blob_sha1=blob(manifest_raw)))
    suite, inventories = unittest.TestSuite(), []
    for index, row in enumerate(manifest["modules"]):
        module = load_file(CONTROL / row["path"], "_current_product_nvda_source_" + str(index),
                           row["git_blob_sha1"])
        selected = unittest.defaultTestLoader.loadTestsFromModule(module)
        actual = sorted(test_names(selected))
        expected = ["_current_product_nvda_source_" + str(index) + "." + name
                    for name in row["test_methods"]]
        require(actual == expected and len(actual) == row["required_methods"],
                "A complete current-product contract module changed its actual method inventory.")
        inventories.append(dict(module=row["path"], required_methods=row["required_methods"], test_methods=actual))
        suite.addTests(selected)
    require(sum(row["required_methods"] for row in inventories) == METHOD_COUNT
            and len(test_names(suite)) == len(set(test_names(suite))) == METHOD_COUNT,
            "Every complete new method must appear exactly once.")
    record["module_inventories"] = inventories
    folder = evidence / "product-source"
    folder.mkdir()
    path = folder / "unittest-original.log"
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        with redirect_stdout(stream), redirect_stderr(stream):
            result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    raw = support.original(path, MAX_JSON)
    record["original_log"] = dict(bytes=len(raw), sha256=sha256(raw).hexdigest())
    record["tests"] = dict(run=result.testsRun, failures=len(result.failures), errors=len(result.errors),
        skipped=len(result.skipped), expected_failures=len(result.expectedFailures),
        unexpected_successes=len(result.unexpectedSuccesses))
    require(not any(name.split(".", 1)[0] in {"carr_library", "bootstrap"} for name in sys.modules),
            "A source fixture leaked an ambient product module into the controller.")
    require(record["tests"] == dict(run=METHOD_COUNT, failures=0, errors=0, skipped=0,
                                    expected_failures=0, unexpected_successes=0),
            "The complete new current-product source contracts did not pass.")
    # Re-read both interpreted inputs after every actual AST/child contract.
    for row in manifest["interpreted_files"]:
        raw = driver.source_bytes(roots[row["root"]] / row["path"])
        require(interpreted[row["root"] + ":" + row["path"]] == dict(
            bytes=len(raw), sha256=sha256(raw).hexdigest(), git_blob_sha1=blob(raw)),
            "An interpreted service cleanup source changed during complete source qualification.")
    record["status"] = "PASS"


def product_settlement(report):
    value = report.get("product_owner_lifetime")
    require(type(value) is dict and set(value) == {"schema", "gui", "desktop", "reader"}
            and type(value["schema"]) is int and value["schema"] == 1
            and all(value[name] in ("NOT_ENTERED", "SETTLED") for name in ("gui", "desktop", "reader")),
            "A current-product native window or worker owner is pending or unconfirmed.")
    if any(value[name] == "SETTLED" for name in ("gui", "desktop", "reader")):
        route = report.get("current_product_reader", {})
        require(value["gui"] == "SETTLED" and route.get("gui_closed") is True,
                "A product native owner closed without positive GUI ownership settlement.")
        for name in ("desktop", "reader"):
            if value[name] == "SETTLED":
                observed = route.get("executors", {}).get(name, {})
                require(route.get(name + "_window_closed") is True
                        and observed.get("status") in ("SETTLED", "SETTLED_AFTER_DEADLINE")
                        and observed.get("retained_until_stopped") is True
                        and type(observed.get("live_threads")) is int and observed["live_threads"] == 0,
                        "An actual current-product executor or window remains pending.")
    return dict(status="CURRENT_PRODUCT_OWNERS_SETTLED", owners=value)


def verify_product(product, helpers, evidence, driver, support, control_commit):
    raw = support.original(evidence / "native/report.json", MAX_JSON)
    report = support.decode(raw)
    caller = driver.load_exact(helpers / "carr-library/scripts/windows_nvda_process_loopback_smoke.py",
                              "_current_reader_final_helper_caller", driver.CALLER_BLOB)
    legacy = support.verify_native(helpers, evidence, caller, control_commit)
    rows = caller.read_events(evidence / "native/nvda-events.ndjson", complete=True)
    originals = {name: support.original(evidence / "native" / name, bound)
                 for name, bound in (("reader-source.txt", 16384),
                                     ("reader-state-before.json", 65536), ("reader-state-after.json", 65536))}
    value = driver.validate_product_observation(report, product, driver.source_catalog(product),
                                               caller, rows, originals, control_commit)
    value["original_report"] = dict(bytes=len(raw), sha256=sha256(raw).hexdigest())
    value["helper_native_observation"] = legacy
    value["product_owner_settlement"] = product_settlement(report)
    return value


def native(args, product, helpers, evidence, driver, support, gate, record):
    record["source163"] = support.source_gate(evidence, gate, args.control_commit)
    record["current_product_source"] = source_gate(evidence, driver, support, args.control_commit)
    support.require_receiver_contracts(
        support.decode(support.original(evidence / "control-contracts.json", MAX_JSON)),
        support.original(evidence / "control-contracts-original.log", MAX_JSON), args.control_commit)
    support.require_prerequisites(support.decode(support.original(evidence / "prerequisites.json", MAX_JSON)),
        support.original(evidence / "prerequisites-original.log", MAX_JSON), args.control_commit)
    attempt = dict(schema=1, source=driver.HELPERS, control=args.control_commit,
        run_id=os.environ["GITHUB_RUN_ID"], run_attempt=os.environ["GITHUB_RUN_ATTEMPT"],
        nonce=uuid4().hex, caller_pid=os.getpid())
    support.write_new(evidence / "native-attempt.json", attempt)
    first = None
    try:
        require(driver.main(["--product", str(product), "--helpers", str(helpers),
            "--control-commit", args.control_commit, "--nvda-receipt", str(evidence / "nvda-runtime.json"),
            "--report", str(evidence / "native/report.json")]) == 0,
            "The exact current product Reader caller returned a failure.")
    except BaseException as error:
        first = error
    finally:
        try:
            raw = support.original(evidence / "native/report.json", MAX_JSON)
            report = support.decode(raw)
            settled = support.family_receipt(report, attempt, raw)
            support.write_new(evidence / "family-settlement.json", settled)
            record["family_settlement"] = settled
            record["product_owner_settlement"] = product_settlement(report)
        except BaseException as error:
            first = keep(first, error, "Positive exact product/native family settlement")
    if first is not None:
        raise first
    value = verify_product(product, helpers, evidence, driver, support, args.control_commit)
    support.write_new(evidence / "current-product-reader.json", value)
    record["current_product_reader"] = value
    record["status"] = "CURRENT_PRODUCT_READER_SCRIPT_SYNTH_PCM_OBSERVED"


def cleanup_admission(args, evidence, driver, support, record):
    support.cleanup_admission(SimpleNamespace(control_commit=args.control_commit), evidence, record)
    if (evidence / "native-attempt.json").exists():
        report = support.decode(support.original(evidence / "native/report.json", MAX_JSON))
        require(report.get("product") == driver.PRODUCT and report.get("helpers") == driver.HELPERS
                and report.get("control") == args.control_commit,
                "Cleanup cannot adopt another current product/helper/controller attempt.")
        record["product_owner_settlement"] = product_settlement(report)



def require_readonly_settlement(record, request, request_raw, streams, spec, report_raw,
                                prepared_raw, audio_raw, executable, product, helpers, control_commit,
                                run_id, run_attempt, family_sources):
    """A diagnostic result never adopts another command family or cleanup scope."""
    require(type(record) is dict and record.get("schema") == "resonance-readonly-owned-endpoint-observation/1"
            and record.get("product") == product and record.get("helpers") == helpers
            and record.get("control") == control_commit
            and record.get("run_id") == run_id and record.get("run_attempt") == run_attempt
            and record.get("endpoint_cleanup_authority") == "UNCHANGED"
            and same(record.get("request"), spec)
            and type(record.get("attempts")) is int and record["attempts"] == 1
            and record.get("family_settlement") == "SETTLED"
            and type(record.get("owned_pid")) is int and 0 < record["owned_pid"] <= 0xFFFFFFFF
            and type(record.get("settled_exit_code")) is int
            and record.get("process_family_sources") == family_sources,
            "The exact read-only diagnostic family has no positive same-attempt settlement.")
    require(record.get("status") in ("COMPLETE_READ_ONLY_OBSERVATION", "INCOMPLETE_READ_ONLY_OBSERVATION")
            and same(request, dict(spec, executable=executable))
            and record.get("system_executable", {}).get("path") == executable
            and type(record["system_executable"].get("bytes")) is int
            and 0 < record["system_executable"]["bytes"] <= 8 * 1024 * 1024
            and type(record["system_executable"].get("sha256")) is str
            and re.fullmatch(r"[0-9a-f]{64}", record["system_executable"]["sha256"]) is not None,
            "The read-only diagnostic cannot adopt another system executable or argument vector.")
    for name, raw in (("native_report", report_raw), ("original_preparation", prepared_raw),
                      ("original_audio", audio_raw)):
        require(same(record.get(name), dict(bytes=len(raw), sha256=sha256(raw).hexdigest())),
                "The read-only command belongs to another original native/preparation/ownership receipt.")
    mode = spec["mode"]
    require(same(record.get("original_audio_file"), dict(path=mode + ".audio.json",
                bytes=len(audio_raw), sha256=sha256(audio_raw).hexdigest())),
            "The exact original audio ownership bytes were not retained for this query.")
    require(same(record.get("request_file"), dict(path=mode + ".request.json",
                bytes=len(request_raw), sha256=sha256(request_raw).hexdigest())),
            "The exact original read-only request changed before cleanup.")
    for name in ("stdout", "stderr"):
        raw = streams[name]
        original = record.get(name + "_original")
        observed = record.get(name)
        require(type(raw) is bytes and len(raw) <= 65536
                and same(original, dict(path=mode + "." + name + ".bin",
                                        bytes=len(raw), sha256=sha256(raw).hexdigest()))
                and type(observed) is dict and type(observed.get("observed_total_bytes")) is int
                and observed["observed_total_bytes"] >= len(raw)
                and type(observed.get("retained_bytes")) is int and observed["retained_bytes"] == len(raw)
                and observed.get("sha256") == sha256(raw).hexdigest()
                and type(observed.get("complete")) is bool
                and record.get(name + "_complete") is observed["complete"],
                "An original read-only diagnostic stream is missing, changed or incorrectly labelled.")
        require((observed["complete"] and observed["observed_total_bytes"] == len(raw))
                or (not observed["complete"] and len(raw) == 65536 and observed["observed_total_bytes"] > 65536),
                "An incomplete diagnostic prefix cannot masquerade as a complete original.")
    if record["status"] == "COMPLETE_READ_ONLY_OBSERVATION":
        require(type(record.get("exit_code")) is int and record["exit_code"] == record["settled_exit_code"]
                and record["stdout_complete"] is True and record["stderr_complete"] is True,
                "A complete diagnostic requires its actual exit and complete bounded originals.")
    else:
        require(type(record.get("error")) is str and bool(record["error"]),
                "An incomplete diagnostic must retain its original error.")
    return dict(status="READ_ONLY_QUERY_FAMILY_SETTLED", query_status=record["status"],
                owned_pid=record["owned_pid"], settled_exit_code=record["settled_exit_code"],
                request_file=record["request_file"], endpoint_cleanup_authority="UNCHANGED")


def readonly_admission(args, product, helpers, evidence, driver, support, record):
    cleanup_admission(args, evidence, driver, support, record)
    directory = evidence / "readonly-endpoint"
    request_path = directory / "device-relations.request.json"
    receipt_path = directory / "device-relations.json"
    if not request_path.exists():
        require(not receipt_path.exists(), "A read-only receipt exists without its original exclusive request.")
        # The exact command implementation writes this request before creation.
        # Its absence in this fresh owned directory means no query was entered.
        record["readonly_family_settlement"] = dict(status="NOT_STARTED", endpoint_cleanup_authority="UNCHANGED")
        return
    diagnostic = load_file(CONTROL / DIAGNOSTIC_PATH, "_current_reader_readonly_receiver", DIAGNOSTIC_BLOB)
    caller = driver.load_exact(helpers / "carr-library/scripts/windows_nvda_process_loopback_smoke.py",
                              "_current_reader_readonly_receipt_caller", driver.CALLER_BLOB)
    reader = caller.load_source("windows_nvda_reader_smoke")
    family = caller.load_source("windows_process_loopback").owned_job_support()
    prepared_raw = support.original(evidence / "nvda-runtime.json", MAX_JSON)
    audio_raw = support.original(evidence / "nvda-audio.json", MAX_JSON)
    prepared, audio = support.decode(prepared_raw), support.decode(audio_raw)
    spec = diagnostic.query_spec("device-relations", audio, prepared, reader, driver.HELPERS,
                                os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"])
    require(support.original(directory / "device-relations.audio.json", MAX_JSON) == audio_raw,
            "The query audio-ownership snapshot differs from the original before ordinary cleanup.")
    request_raw = support.original(request_path, MAX_JSON)
    request, receipt = support.decode(request_raw), support.decode(support.original(receipt_path, MAX_JSON))
    streams = {name: support.original(directory / ("device-relations." + name + ".bin"), 65536, allow_empty=True)
               for name in ("stdout", "stderr")}
    executable = str((Path(prepared["audio_endpoint"]["windows_directory"]) / "System32" / "pnputil.exe").resolve(strict=True))
    record["readonly_family_settlement"] = require_readonly_settlement(
        receipt, request, request_raw, streams, spec, support.original(evidence / "native/report.json", MAX_JSON),
        prepared_raw, audio_raw, executable, driver.PRODUCT, driver.HELPERS, args.control_commit,
        os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"], list(family.records))

def final(args, product, helpers, evidence, driver, support, gate, record):
    first = None
    try:
        support.final(SimpleNamespace(control_commit=args.control_commit), helpers, evidence, gate, record)
    except BaseException as error:
        first = error
    try:
        record["current_product_source_outcome"] = os.environ.get("OUTCOME_CURRENT_PRODUCT_SOURCE", "absent")
        require(record["current_product_source_outcome"] == "success",
                "The complete current-product source gate step did not finish successfully.")
        record["current_product_source"] = source_gate(evidence, driver, support, args.control_commit)
        current = verify_product(product, helpers, evidence, driver, support, args.control_commit)
        saved = support.decode(support.original(evidence / "current-product-reader.json", MAX_JSON))
        require(current == saved, "The current-product native receipt differs from complete original readmission.")
        record["current_product_reader"] = current
    except BaseException as error:
        first = keep(first, error, "Independent current-product original readmission")
    try:
        with service_receiver() as receiver:
            record["owned_endpoint_cleanup"] = receiver.verify_cleanup(
                evidence, product, helpers, args.control_commit, driver, support, sys.modules[__name__])
    except BaseException as error:
        first = keep(first, error, "Independent exact-owned service cleanup readmission")
    if first is not None:
        raise first
    record["status"] = "CURRENT_PRODUCT_READER_SCRIPT_SYNTH_PCM_OBSERVED_WITH_OWNED_CLEANUP"


def emit(kind, value):
    require(kind in ("CURRENT_PRODUCT_NVDA_ORIGINAL", "CURRENT_PRODUCT_NVDA_CHUNK",
                     "CURRENT_PRODUCT_NVDA_ORIGINAL_INVENTORY", "CURRENT_PRODUCT_NVDA_INVENTORY_CHUNK",
                     "CURRENT_PRODUCT_NVDA_QUALIFICATION"),
            "Only complete fixed current-product evidence frames may be emitted.")
    line = kind + " " + json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":")) + "\n"
    require(len(line.encode("ascii")) <= MAX_FRAME, "A complete primary evidence frame exceeds its bound.")
    require(sys.stdout.write(line) == len(line), "A complete primary evidence frame write was short.")
    sys.stdout.flush()


def emit_original(name, raw, allowed):
    require(name in allowed and type(raw) is bytes and len(raw) <= allowed[name],
            "An original current-product evidence file is outside its fixed inventory or bound.")
    count = (len(raw) + CHUNK - 1) // CHUNK
    value = dict(path=name, bytes=len(raw), sha256=sha256(raw).hexdigest(), chunks=count)
    emit("CURRENT_PRODUCT_NVDA_ORIGINAL", value)
    for number in range(count):
        emit("CURRENT_PRODUCT_NVDA_CHUNK", dict(path=name, number=number,
            data_base64=base64.b64encode(raw[number * CHUNK:(number + 1) * CHUNK]).decode("ascii")))
    return value


def emit_inventory(inventory):
    raw = json.dumps(inventory, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("ascii")
    require(len(raw) <= MAX_JSON, "The complete original inventory exceeds its retained JSON bound.")
    count = (len(raw) + CHUNK - 1) // CHUNK
    emit("CURRENT_PRODUCT_NVDA_ORIGINAL_INVENTORY",
         dict(schema=1, rows=len(inventory), bytes=len(raw), sha256=sha256(raw).hexdigest(), chunks=count))
    for number in range(count):
        emit("CURRENT_PRODUCT_NVDA_INVENTORY_CHUNK", dict(number=number,
            data_base64=base64.b64encode(raw[number * CHUNK:(number + 1) * CHUNK]).decode("ascii")))


def retain_originals(evidence, support, record):
    allowed = dict(support.ORIGINALS, **EXTRA_ORIGINALS)
    inventory, total = [], 0
    for name, bound in allowed.items():
        path = evidence / name
        if not path.exists():
            inventory.append(dict(path=name, status="ABSENT"))
            continue
        raw = support.original(path, bound, allow_empty=True)
        total += len(raw)
        require(total <= 64 * 1024 * 1024, "The complete original current-product evidence exceeds its total bound.")
        inventory.append(dict(path=name, status="PRESENT", bytes=len(raw), sha256=sha256(raw).hexdigest()))
    # Publish only a complete scan to the final receipt before any output can fail.
    record["original_evidence"] = inventory
    emit_inventory(inventory)
    for row in inventory:
        if row["status"] == "PRESENT":
            raw = support.original(evidence / row["path"], allowed[row["path"]], allow_empty=True)
            require(row["bytes"] == len(raw) and row["sha256"] == sha256(raw).hexdigest(),
                    "An original changed between complete inventory and emission.")
            emit_original(row["path"], raw, allowed)
    return inventory


def devnode_worker(phase):
    require(phase in ("devnodes-before-removal", "devnodes-after-refusal"),
            "Only the two literal read-only devnode worker modes exist.")
    args = SimpleNamespace(phase=phase, product=Path(os.environ["CURRENT_PRODUCT_ROOT"]),
        helpers=Path(os.environ["CURRENT_PRODUCT_HELPERS"]),
        evidence=Path(os.environ["PROCESS_NATIVE_EVIDENCE"]), control_commit=os.environ["CONTROL_COMMIT"])
    product, helpers, evidence, driver, support, gate, before = context(args)
    first, result = None, None
    try:
        support.source_gate(evidence, gate, args.control_commit)
        source_gate(evidence, driver, support, args.control_commit)
        cleanup_admission(args, evidence, driver, support, {})
        observer = load_file(CONTROL / PNP_PATH, "_current_reader_devnode_worker", PNP_BLOB)
        result = observer.worker(phase, evidence, product, helpers, args.control_commit,
                                 driver, support, sys.modules[__name__])
    except BaseException as error:
        first = error
    finally:
        try:
            after = dict(product=driver.identity(product, driver.PRODUCT),
                         helpers=driver.identity(helpers, driver.HELPERS),
                         control=driver.identity(CONTROL, {"commit": args.control_commit}))
            require(before == after, "An independent worker checkout changed during read-only observation.")
        except BaseException as error:
            first = keep(first, error, "Read-only worker final source identity")
    if first is not None:
        raise first
    require(type(result) is int and result == 0, "The exact read-only worker did not complete.")
    return result


def loaded_driver_worker(phase):
    require(phase in ("loaded-driver-before-removal", "loaded-driver-after-refusal"),
            "Only the two literal read-only loaded-image worker modes exist.")
    args = SimpleNamespace(phase=phase, product=Path(os.environ["CURRENT_PRODUCT_ROOT"]),
        helpers=Path(os.environ["CURRENT_PRODUCT_HELPERS"]),
        evidence=Path(os.environ["PROCESS_NATIVE_EVIDENCE"]), control_commit=os.environ["CONTROL_COMMIT"])
    product, helpers, evidence, driver, support, gate, before = context(args)
    first, result = None, None
    try:
        support.source_gate(evidence, gate, args.control_commit)
        source_gate(evidence, driver, support, args.control_commit)
        cleanup_admission(args, evidence, driver, support, {})
        observer = load_file(CONTROL / LOADED_DRIVER_PATH, "_current_reader_loaded_driver_worker", LOADED_DRIVER_BLOB)
        result = observer.worker(phase, evidence, product, helpers, args.control_commit,
                                 driver, support, sys.modules[__name__])
    except BaseException as error:
        first = error
    finally:
        try:
            after = dict(product=driver.identity(product, driver.PRODUCT),
                         helpers=driver.identity(helpers, driver.HELPERS),
                         control=driver.identity(CONTROL, {"commit": args.control_commit}))
            require(before == after, "An independent worker checkout changed during read-only observation.")
        except BaseException as error:
            first = keep(first, error, "Read-only worker final source identity")
    if first is not None:
        raise first
    require(type(result) is int and result == 0, "The exact read-only worker did not complete.")
    return result




def owned_service_worker(phase):
    require(phase in ("baseline", "finalize"), "Only the two literal exact-owned service worker modes exist.")
    args = SimpleNamespace(phase="owned-service-" + phase, product=Path(os.environ["CURRENT_PRODUCT_ROOT"]),
        helpers=Path(os.environ["CURRENT_PRODUCT_HELPERS"]),
        evidence=Path(os.environ["PROCESS_NATIVE_EVIDENCE"]), control_commit=os.environ["CONTROL_COMMIT"])
    product, helpers, evidence, driver, support, gate, before = context(args)
    first, result = None, None
    try:
        support.source_gate(evidence, gate, args.control_commit)
        source_gate(evidence, driver, support, args.control_commit)
        cleanup_admission(args, evidence, driver, support, {})
        with service_receiver() as receiver:
            result = receiver.worker(phase, evidence, product, helpers, args.control_commit,
                                     driver, support, sys.modules[__name__])
    except BaseException as error:
        first = error
    finally:
        try:
            after = dict(product=driver.identity(product, driver.PRODUCT),
                         helpers=driver.identity(helpers, driver.HELPERS),
                         control=driver.identity(CONTROL, {"commit": args.control_commit}))
            require(before == after, "An exact service worker source checkout changed during its owned operation.")
        except BaseException as error:
            first = keep(first, error, "Owned service worker final source identity")
    if first is not None:
        raise first
    require(type(result) is int and result == 0, "The exact service worker did not complete normally.")
    return result


def main(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments[:1] == ["--owned-service-worker"]:
        require(len(arguments) == 2, "The service worker accepts exactly one literal phase.")
        return owned_service_worker(arguments[1])
    if arguments[:1] == ["--loaded-driver-worker"]:
        require(len(arguments) == 2, "The loaded-image worker accepts only its one literal phase argument.")
        return loaded_driver_worker(arguments[1])
    if arguments[:1] == ["--devnode-worker"]:
        require(len(arguments) == 2, "The native worker accepts only its one literal phase argument.")
        return devnode_worker(arguments[1])
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", required=True, choices=(
        "source-contracts", "native", "cleanup-admission", "cleanup-readonly-admission",
        "device-relations", "service-after-refusal", "setupapi-after-refusal",
        "devnodes-before-removal", "devnodes-after-refusal",
        "loaded-driver-before-removal", "loaded-driver-after-refusal",
        "owned-service-baseline", "owned-service-finalize", "owned-endpoint-cleanup", "final"))
    parser.add_argument("--product", required=True, type=Path)
    parser.add_argument("--helpers", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--control-commit", required=True)
    args = parser.parse_args(argv)
    record = dict(schema="resonance-current-product-nvda-source/1" if args.phase == "source-contracts"
                  else "resonance-current-product-nvda-qualification/1", status="FAIL",
                  phase=args.phase, control=args.control_commit,
                  run_id=os.environ.get("GITHUB_RUN_ID"), run_attempt=os.environ.get("GITHUB_RUN_ATTEMPT"),
                  started_at_utc=datetime.now(timezone.utc).isoformat(),
                  runtime=dict(python=sys.version, executable=sys.executable, prefix=sys.prefix,
                      base_prefix=sys.base_prefix, machine=platform.machine(), isolated=sys.flags.isolated,
                      dont_write_bytecode=sys.dont_write_bytecode, utf8_mode=sys.flags.utf8_mode),
                  native_acceptance="SEPARATE_CURRENT_PRODUCT_AND_HELPER_RECEIPTS",
                  prior_product_source_gate_reference=PRIOR_PRODUCT_GATE,
                  current_product_source_gate_reference=CURRENT_PRODUCT_SOURCE_GATE_REFERENCE)
    if args.phase == "source-contracts":
        record.update(SOURCE_CLAIMS)
    first = support = driver = gate = None
    product, helpers, evidence = args.product.resolve(), args.helpers.resolve(), args.evidence.resolve()
    try:
        product, helpers, evidence, driver, support, gate, before = context(args)
        record.update(identity_before=before, product=driver.PRODUCT, helpers=driver.HELPERS)
        if args.phase == "source-contracts":
            source_contracts(args, product, helpers, evidence, driver, support, record)
        elif args.phase == "native":
            native(args, product, helpers, evidence, driver, support, gate, record)
        elif args.phase == "cleanup-admission":
            cleanup_admission(args, evidence, driver, support, record)
        elif args.phase == "cleanup-readonly-admission":
            readonly_admission(args, product, helpers, evidence, driver, support, record)
            observer = load_file(CONTROL / PNP_PATH, "_current_reader_devnode_cleanup_admission", PNP_BLOB)
            record["devnode_family_settlement"] = observer.require_before_settlement(
                evidence, product, helpers, args.control_commit, driver, support, sys.modules[__name__])
            observer = load_file(CONTROL / LOADED_DRIVER_PATH,
                                 "_current_reader_loaded_driver_cleanup_admission", LOADED_DRIVER_BLOB)
            record["loaded_driver_family_settlement"] = observer.require_before_settlement(
                evidence, product, helpers, args.control_commit, driver, support, sys.modules[__name__])

        elif args.phase in ("device-relations", "service-after-refusal"):
            cleanup_admission(args, evidence, driver, support, record)
            diagnostic = load_file(CONTROL / DIAGNOSTIC_PATH, "_current_reader_readonly_endpoint", DIAGNOSTIC_BLOB)
            record["readonly_observation"] = diagnostic.observe(
                args.phase, evidence, product, helpers, args.control_commit, driver, support)
            record["status"] = record["readonly_observation"]["status"]
        elif args.phase in ("devnodes-before-removal", "devnodes-after-refusal"):
            cleanup_admission(args, evidence, driver, support, record)
            record["source163"] = support.source_gate(evidence, gate, args.control_commit)
            record["current_product_source"] = source_gate(evidence, driver, support, args.control_commit)
            observer = load_file(CONTROL / PNP_PATH, "_current_reader_owned_devnodes", PNP_BLOB)
            record["devnode_observation"] = observer.observe(
                args.phase, evidence, product, helpers, args.control_commit, driver, support, sys.modules[__name__])
            record["status"] = record["devnode_observation"]["status"]
        elif args.phase in ("loaded-driver-before-removal", "loaded-driver-after-refusal"):
            cleanup_admission(args, evidence, driver, support, record)
            record["source163"] = support.source_gate(evidence, gate, args.control_commit)
            record["current_product_source"] = source_gate(evidence, driver, support, args.control_commit)
            observer = load_file(CONTROL / LOADED_DRIVER_PATH,
                                 "_current_reader_owned_loaded_driver", LOADED_DRIVER_BLOB)
            record["loaded_driver_observation"] = observer.observe(
                args.phase, evidence, product, helpers, args.control_commit,
                driver, support, sys.modules[__name__])
            record["status"] = record["loaded_driver_observation"]["status"]
        elif args.phase in ("owned-service-baseline", "owned-service-finalize", "owned-endpoint-cleanup"):
            cleanup_admission(args, evidence, driver, support, record)
            record["source163"] = support.source_gate(evidence, gate, args.control_commit)
            record["current_product_source"] = source_gate(evidence, driver, support, args.control_commit)
            with service_receiver() as receiver:
                if args.phase == "owned-endpoint-cleanup":
                    value = receiver.cleanup(evidence, product, helpers, args.control_commit,
                                             driver, support, sys.modules[__name__])
                    record["owned_endpoint_cleanup"] = value
                    expected = "COMPLETE_OWNED_CLEANUP"
                else:
                    phase = "baseline" if args.phase == "owned-service-baseline" else "finalize"
                    value = receiver.operation(phase, evidence, product, helpers, args.control_commit,
                                               driver, support, sys.modules[__name__])
                    record["owned_service_observation"] = value
                    expected = "COMPLETE_BASELINE" if phase == "baseline" else "READY_FOR_ORIGINAL_ABSENCE_GATE"
                record["status"] = value["status"]
                require(value["status"] == expected, value.get("error") or
                        "The exact owned service/endpoint operation did not complete.")
        elif args.phase == "setupapi-after-refusal":
            cleanup_admission(args, evidence, driver, support, record)
            observer = load_file(CONTROL / SETUPAPI_PATH, "_current_reader_owned_setupapi", SETUPAPI_BLOB)
            record["setupapi_observation"] = observer.observe(
                evidence, product, helpers, args.control_commit, driver, support, sys.modules[__name__])
            record["status"] = record["setupapi_observation"]["status"]
        elif args.phase == "final":
            final(args, product, helpers, evidence, driver, support, gate, record)
        if record["status"] == "FAIL":
            record["status"] = "PASS"
    except BaseException as error:
        first = error
        record["traceback"] = traceback.format_exc()
    finally:
        if driver is not None:
            try:
                record["identity_after"] = dict(product=driver.identity(product, driver.PRODUCT),
                    helpers=driver.identity(helpers, driver.HELPERS),
                    control=driver.identity(CONTROL, {"commit": args.control_commit}))
                require(record.get("identity_before") == record["identity_after"],
                        "An independent current-product checkout changed during this phase.")
            except BaseException as error:
                first = keep(first, error, "Final current-product source identities")
        if args.phase == "final" and support is not None:
            try:
                retain_originals(evidence, support, record)
            except BaseException as error:
                first = keep(first, error, "Complete original current-product primary retention")
    if first is not None:
        record.update(status="FAIL", error=type(first).__name__ + ": " + str(first),
                      secondary_notes=list(getattr(first, "__notes__", ())))
    receipt, complete = None, False
    try:
        require(support is not None, "The original evidence writer could not be admitted.")
        name = "product-source/qualification.json" if args.phase == "source-contracts" else args.phase + ".json"
        if args.phase == "source-contracts":
            (evidence / "product-source").mkdir(exist_ok=True)
        receipt = support.write_new(evidence / name, record)
        allowed = {**support.ORIGINALS, **EXTRA_ORIGINALS, "final.json": MAX_JSON}
        raw = support.original(evidence / name, MAX_JSON)
        if args.phase == "source-contracts" and (evidence / "product-source/unittest-original.log").exists():
            emit_original("product-source/unittest-original.log",
                support.original(evidence / "product-source/unittest-original.log", MAX_JSON), allowed)
        emit_original(name, raw, allowed)
        complete = True
    except BaseException as error:
        first = keep(first, error, "Complete current-product phase receipt retention")
    summary = dict(schema=1, phase=args.phase, status="FAIL" if first is not None else record["status"],
                   control=args.control_commit, receipt=receipt, complete_original_receipt_emitted=complete)
    if driver is not None:
        summary.update(product=driver.PRODUCT, helpers=driver.HELPERS)
    if first is not None:
        summary["error"] = (type(first).__name__ + ": " + str(first))[:256]
    try:
        emit("CURRENT_PRODUCT_NVDA_QUALIFICATION", summary)
    except BaseException as error:
        first = keep(first, error, "Current-product phase completion output")
    if first is not None:
        raise first
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
