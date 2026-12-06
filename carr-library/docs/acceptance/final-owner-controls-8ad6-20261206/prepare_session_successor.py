"""Generate a frozen reviewed source successor of the verified 7acd controls.

No Git writes, branch changes, network operations, or CI activation occur here.
Inputs are complete GitHub readbacks at explicitly frozen immutable revisions.
"""
from __future__ import annotations

import argparse
import ast
import base64
import hashlib
import re
import json
from pathlib import Path

OLD_OWNER = "7acd8a97b8ca0a0e3fc51ca42e3be1c02c9eec6e"
OLD_TREE = "eaacdea9a1c146c7750df4200d652de81af2a355"
OLD_SOURCE = "81137205780ec6dd7892229c28b4eea633828b63"
BINDING = ".github/scripts/canonical_product_source_binding.ps1"
RUNNER = ".github/scripts/run_canonical_focused_cohort.py"
WORKFLOW = ".github/workflows/resonance-owner-install.yml"
CONTROLS = (BINDING, RUNNER, WORKFLOW)
OLD_BLOBS = {
    BINDING: "bd91707ec7846700561793b6fcc0ac7855e024fb",
    RUNNER: "3c9d294f4ae371c1dbd2082d9cf2e0d1785032b5",
    WORKFLOW: "0ef786e70f25f78083173453f9a0c4d47e217367",
}
BODY_PREFIX = "$binding = @'\n"
BODY_SUFFIX = "\n'@\n$binding | python -I -B -X utf8 -\nif ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n"
FROZEN_CASES = 3441
FROZEN_NODES = "dcf4a50bca9041d33a977059148d1b48e0489837617524cf26dd6d0c3bc80fc3"
CURRENT_CASES = 3566
EXPECTED_ORDINARY_ADDITIONS = json.loads("{\"source\":[{\"module\":\"tests/assistant/test_library_search_pages.py\",\"blob\":\"b871f6475dc47550b78732bd2af7282cec27d9c5\",\"cases\":21},{\"module\":\"tests/search/test_res11_large_catalog_complete.py\",\"blob\":\"67202b28501d74fb2a50b74c08eb27948c11146b\",\"cases\":28},{\"module\":\"tests/assistant/test_res06_modal_proposal_authority.py\",\"blob\":\"10fbeaf7930de59f16be1f433a11c3363520bb2f\"},{\"module\":\"tests/assistant/test_res06_review_display_controls.py\",\"blob\":\"01b8a60174e0d1d7e0eca282006a1cdb14a41d1f\"},{\"module\":\"tests/assistant/test_res06_strict_plan_clarification_receiver.py\",\"blob\":\"fe74dcb1e3aa2aedd6e085c0f07e8e77df04fae4\"},{\"module\":\"tests/assistant/test_res06_voice_availability.py\",\"blob\":\"0a69b7a6483a9df45d84155c7d08f1afda2d7203\"},{\"module\":\"tests/assistant/test_res06_voice_review_metadata.py\",\"blob\":\"ced9cd50acb79001e054c2afef2c988239de544c\"},{\"module\":\"tests/audio/test_bounded_seek.py\",\"blob\":\"2af5f497950ad79dde33fbc4d86640a20dd5151e\"},{\"module\":\"tests/audio/test_clip_render.py\",\"blob\":\"6433dfacbebf61f28295c35ff12338130ef0a67c\"},{\"module\":\"tests/audio/test_res03_export_receipt_identity.py\",\"blob\":\"93e996e35c1b3cad13cbe891feac9b0002a7ed7d\"},{\"module\":\"tests/audio/test_res04_implicit_clip_identity.py\",\"blob\":\"a9d7597a05e4bb67b212f161a41dffd090231f87\"},{\"module\":\"tests/audio/test_res04_loudness_measurement.py\",\"blob\":\"829b5241812db0b9b43520e2e396255e760bcd02\"},{\"module\":\"tests/audio/test_res05_acestep_weight_preflight.py\",\"blob\":\"d14eee983a4f6ab02a09cf7d9d1a5422b732faa9\"},{\"module\":\"tests/audio/test_res05_musicgen_strict_receipt.py\",\"blob\":\"1abe8a6560a8850e81b7299b7442713ebbcc329a\"},{\"module\":\"tests/audio/test_res05_neural_checkpoint_revision.py\",\"blob\":\"53b96fae50b98cf319f813c444133b64d29a661f\"},{\"module\":\"tests/audio/test_res08_adts_partial_id3.py\",\"blob\":\"10cd08c060b0f194b623608d81f8036bc1a7dca9\"},{\"module\":\"tests/audio/test_res08_repeat_arming.py\",\"blob\":\"095ec85bcdfba2aaa76886fb434e7f3cde71c023\"},{\"module\":\"tests/audio/test_res12_cache_final_digest.py\",\"blob\":\"25f5446811183f0c01039ad2d3701c3370ab023d\"},{\"module\":\"tests/audio/test_res12_cache_native_stamps.py\",\"blob\":\"ee681455c71f28fb2ea166f77e22e94a6a314ba3\"},{\"module\":\"tests/e2e/test_streamed_import_cli.py\",\"blob\":\"76285a5374021bed1c9cc5783c6198eac90427b8\"},{\"module\":\"tests/storage/test_res12_combined_final_settlement.py\",\"blob\":\"297c6a30dfb7e76a1dba0298e7315562bc4f2eb0\"},{\"module\":\"tests/storage/test_res12_library_digest_settlement.py\",\"blob\":\"d301da3bb47ebe9f30cdb514b37432167301ece3\"},{\"module\":\"tests/storage/test_res12_library_final_native_stamps.py\",\"blob\":\"9d825e6dd7449da4bbeb23f5034eb75ba2e32046\"},{\"module\":\"tests/storage/test_res12_pending_digest_settlement.py\",\"blob\":\"cd0fc8b5c78b606675a1815cdf79dfb398821533\"},{\"module\":\"tests/storage/test_res12_pending_final_native_stamps.py\",\"blob\":\"851d6e21684b1456c0866103c9f038af79db1628\"},{\"module\":\"tests/ui/test_transcription_subtitle_editor.py\",\"blob\":\"54828818cbb6756408ee51cc850ae74da96691ad\"},{\"module\":\"tests/audio/test_res12_cache_io_failure.py\",\"blob\":\"392319ba116fcf1be9545d9d4934ca729455d1e3\"},{\"module\":\"tests/audio/test_res12_snapshot_native_stamp.py\",\"blob\":\"bd7c262f6229c9afb136e1f773bd5dd8b7236132\"},{\"module\":\"tests/packaging/test_res15_check_junit.py\",\"blob\":\"87f371cbf1bc0de14bc831969126204962f84160\"},{\"module\":\"tests/packaging/test_res15_strict_lifecycle.py\",\"blob\":\"5dee552dac1e266b32a8e8f3550823ef9ff046eb\",\"cases\":25}],\"installed\":[{\"module\":\"tests/assistant/test_library_search_pages.py\",\"blob\":\"b871f6475dc47550b78732bd2af7282cec27d9c5\",\"cases\":21},{\"module\":\"tests/search/test_res11_large_catalog_complete.py\",\"blob\":\"67202b28501d74fb2a50b74c08eb27948c11146b\",\"cases\":28},{\"module\":\"tests/assistant/test_res06_modal_proposal_authority.py\",\"blob\":\"10fbeaf7930de59f16be1f433a11c3363520bb2f\"},{\"module\":\"tests/assistant/test_res06_review_display_controls.py\",\"blob\":\"01b8a60174e0d1d7e0eca282006a1cdb14a41d1f\"},{\"module\":\"tests/assistant/test_res06_strict_plan_clarification_receiver.py\",\"blob\":\"fe74dcb1e3aa2aedd6e085c0f07e8e77df04fae4\"},{\"module\":\"tests/assistant/test_res06_voice_availability.py\",\"blob\":\"0a69b7a6483a9df45d84155c7d08f1afda2d7203\"},{\"module\":\"tests/assistant/test_res06_voice_review_metadata.py\",\"blob\":\"ced9cd50acb79001e054c2afef2c988239de544c\"},{\"module\":\"tests/audio/test_bounded_seek.py\",\"blob\":\"2af5f497950ad79dde33fbc4d86640a20dd5151e\"},{\"module\":\"tests/audio/test_clip_render.py\",\"blob\":\"6433dfacbebf61f28295c35ff12338130ef0a67c\"},{\"module\":\"tests/audio/test_res03_export_receipt_identity.py\",\"blob\":\"93e996e35c1b3cad13cbe891feac9b0002a7ed7d\"},{\"module\":\"tests/audio/test_res04_implicit_clip_identity.py\",\"blob\":\"a9d7597a05e4bb67b212f161a41dffd090231f87\"},{\"module\":\"tests/audio/test_res04_loudness_measurement.py\",\"blob\":\"829b5241812db0b9b43520e2e396255e760bcd02\"},{\"module\":\"tests/audio/test_res05_acestep_weight_preflight.py\",\"blob\":\"d14eee983a4f6ab02a09cf7d9d1a5422b732faa9\"},{\"module\":\"tests/audio/test_res05_musicgen_strict_receipt.py\",\"blob\":\"1abe8a6560a8850e81b7299b7442713ebbcc329a\"},{\"module\":\"tests/audio/test_res05_neural_checkpoint_revision.py\",\"blob\":\"53b96fae50b98cf319f813c444133b64d29a661f\"},{\"module\":\"tests/audio/test_res08_adts_partial_id3.py\",\"blob\":\"10cd08c060b0f194b623608d81f8036bc1a7dca9\"},{\"module\":\"tests/audio/test_res08_repeat_arming.py\",\"blob\":\"095ec85bcdfba2aaa76886fb434e7f3cde71c023\"},{\"module\":\"tests/audio/test_res12_cache_final_digest.py\",\"blob\":\"25f5446811183f0c01039ad2d3701c3370ab023d\"},{\"module\":\"tests/audio/test_res12_cache_native_stamps.py\",\"blob\":\"ee681455c71f28fb2ea166f77e22e94a6a314ba3\"},{\"module\":\"tests/e2e/test_streamed_import_cli.py\",\"blob\":\"76285a5374021bed1c9cc5783c6198eac90427b8\"},{\"module\":\"tests/extract/test_runtime_identity.py\",\"blob\":\"094146aebafefd6b39133b29425f5e6727a20bd2\"},{\"module\":\"tests/storage/test_res12_combined_final_settlement.py\",\"blob\":\"297c6a30dfb7e76a1dba0298e7315562bc4f2eb0\"},{\"module\":\"tests/storage/test_res12_library_digest_settlement.py\",\"blob\":\"d301da3bb47ebe9f30cdb514b37432167301ece3\"},{\"module\":\"tests/storage/test_res12_library_final_native_stamps.py\",\"blob\":\"9d825e6dd7449da4bbeb23f5034eb75ba2e32046\"},{\"module\":\"tests/storage/test_res12_pending_digest_settlement.py\",\"blob\":\"cd0fc8b5c78b606675a1815cdf79dfb398821533\"},{\"module\":\"tests/storage/test_res12_pending_final_native_stamps.py\",\"blob\":\"851d6e21684b1456c0866103c9f038af79db1628\"},{\"module\":\"tests/ui/test_transcription_subtitle_editor.py\",\"blob\":\"54828818cbb6756408ee51cc850ae74da96691ad\"},{\"module\":\"tests/audio/test_res12_cache_io_failure.py\",\"blob\":\"392319ba116fcf1be9545d9d4934ca729455d1e3\"},{\"module\":\"tests/audio/test_res12_snapshot_native_stamp.py\",\"blob\":\"bd7c262f6229c9afb136e1f773bd5dd8b7236132\"},{\"module\":\"tests/packaging/test_res15_check_junit.py\",\"blob\":\"87f371cbf1bc0de14bc831969126204962f84160\"},{\"module\":\"tests/packaging/test_res15_strict_lifecycle.py\",\"blob\":\"5dee552dac1e266b32a8e8f3550823ef9ff046eb\",\"cases\":25}]}")
CURRENT_NODES = "197ec6363bf3a1fd87ec8973af71f0ed434a4722297f9579a3044e26376c98fa"
DRIVER_PATH = "carr-library/scripts/ci_check.py"
OLD_DRIVER_BLOB = "daae210d5b34f516da18a874d323db65fcafeb25"
PREVIOUS_DRIVER_BLOB = "c711f22fc45f92f80f45735b4276d2c397a08b93"
CURRENT_DRIVER_BLOB = "31dc0af937c946d2cca84ba129e4897b1713968d"
DRIVER_CONFIGURE_ADDITION = "    def pytest_configure(self, config):\n        if config.getoption('runxfail'):\n            self.seen = True\n            print('FAIL: --runxfail disables required XFAIL/XPASS detection', flush=True)\n\n    @pytest.hookimpl(trylast=True)\n"
DRIVER_COLLECTION_CALL = "        self.pytest_configure(session.config)\n"
DRIVER_SESSION_ADDITION = "\n    def pytest_keyboard_interrupt(self, excinfo):\n        self.seen = True\n        print('FAIL: interrupted pytest session', flush=True)\n\n    def pytest_internalerror(self, excrepr, excinfo):\n        self.seen = True\n        print('FAIL: internal pytest error', flush=True)\n"
REVIEWED_CASE_MODULES = {
    "tests/reader/test_utterance_boundaries.py": {
        "blob": "fdb02e33a7c6693c4745565d190aab91954550a6", "added_cases": 103,
    },
    "tests/audio/test_kx47_omnivoice.py": {
        "blob": "ec35a1cf8cdce693da4e42387913bc42054417cd", "added_cases": 22,
    },
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def canonical_digest(value):
    return sha(json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode("ascii"))


def once(text, before, after):
    require(text.count(before) == 1, "Ambiguous transformation: " + before[:90])
    return text.replace(before, after)


def historical_driver_bytes(raw):
    assert type(raw) is bytes and 0 < len(raw) <= 64 * 1024
    assert blob(raw) == CURRENT_DRIVER_BLOB
    text = raw.decode("utf-8")
    text = once(text, DRIVER_SESSION_ADDITION, "")
    assert blob(text.encode("utf-8")) == PREVIOUS_DRIVER_BLOB
    text = once(text, DRIVER_CONFIGURE_ADDITION, "")
    text = once(text, DRIVER_COLLECTION_CALL, "")
    historical = text.encode("utf-8")
    assert blob(historical) == OLD_DRIVER_BLOB
    return historical


def assignment(source, name):
    rows = [n for n in ast.parse(source).body
            if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
    require(len(rows) == 1, "Expected exactly one assignment: " + name)
    return rows[0]


def literal(source, name):
    node = assignment(source, name)
    if isinstance(node.value, ast.Call):
        require(isinstance(node.value.func, ast.Attribute)
                and isinstance(node.value.func.value, ast.Name)
                and node.value.func.value.id == "json"
                and node.value.func.attr == "loads"
                and len(node.value.args) == 1 and not node.value.keywords,
                "Unsupported assignment: " + name)
        return json.loads(ast.literal_eval(node.value.args[0]))
    return ast.literal_eval(node.value)


def replace_literal(source, name, value):
    node = assignment(source, name)
    require(node.lineno == node.end_lineno, "Only the original one-line literal may change")
    lines = source.splitlines(keepends=True)
    lines[node.lineno - 1] = name + " = " + repr(value) + "\n"
    return "".join(lines)


def current_case_block(extension):
    definition = "\nCURRENT_CASE_EXTENSION = json.loads(" + repr(
        json.dumps(extension, separators=(",", ":"), ensure_ascii=True)) + ")\n"
    return definition + r"""

def verify_current_case_identity(nodes):
    # Require exact additions and independently retain the complete 7acd cohort.
    current = set(nodes)
    extension = CURRENT_CASE_EXTENSION
    encode = lambda values: json.dumps(sorted(values), ensure_ascii=True, separators=(',', ':')).encode('ascii')
    check = lambda values, expected: hashlib.sha256(encode(values)).hexdigest() == expected
    assert len(current) == len(nodes) == EXPECTED_COHORT_CASES == extension['current_cases']
    assert check(current, extension['current_sha256'])
    added = set(extension['added_nodes'])
    assert len(added) == len(extension['added_nodes']) and added <= current
    retained = current - added
    assert len(retained) == extension['previous_cases'] == CASE_RETENTION['current_cases'] == 3441
    assert extension['previous_sha256'] == CASE_RETENTION['current_sha256']
    assert check(retained, extension['previous_sha256'])
    return verify_retained_case_identity(sorted(retained))

"""


def extend_runner_cases(text, extension, reverse=False):
    block = current_case_block(extension)
    marker = "\nSOURCE_ONLY_CONTRACTS = "
    old_call = "        predecessor_nodes = verify_retained_case_identity(nodes)\n"
    new_call = "        predecessor_nodes = verify_current_case_identity(nodes)\n"
    old_hash = "        report['current_cohort_node_sha256'] = CASE_RETENTION['current_sha256']\n"
    new_hash = "        report['current_cohort_node_sha256'] = CURRENT_CASE_EXTENSION['current_sha256']\n"
    retained_line = "        report['retained_immediate_owner_cohort_cases'] = 3441\n"
    report_marker = "        report['retained_predecessor_cohort_cases'] = 3420\n"
    if reverse:
        text = once(text, block + marker, marker)
        text = once(text, new_call, old_call)
        text = once(text, new_hash, old_hash)
        text = once(text, report_marker + retained_line, report_marker)
        return replace_literal(text, "EXPECTED_COHORT_CASES", 3441)
    text = once(text, marker, block + marker)
    text = once(text, old_call, new_call)
    text = once(text, old_hash, new_hash)
    text = once(text, report_marker, report_marker + retained_line)
    return replace_literal(text, "EXPECTED_COHORT_CASES", extension["current_cases"])


def ordinary_selection(workflow, mode):
    suffix = " 2>&1 | Tee-Object 'owner-install-results/" + mode + "-contracts.txt'"
    rows = [line for line in workflow.splitlines() if line.endswith(suffix)]
    assert len(rows) == 1
    prefixes = {
        "source": "python -B scripts/ci_check.py --jobs 2 ",
        "installed": "& $installed -I -B -X utf8 scripts/ci_check.py --installed --jobs 2 ",
    }
    text = rows[0].strip()
    assert text.startswith(prefixes[mode])
    modules = text[len(prefixes[mode]):-len(suffix)].split(" ")
    assert len(modules) == len(set(modules))
    assert all(p.startswith(("tests/", "scripts/")) and p.endswith(".py")
               and not any(c.isspace() for c in p) for p in modules)
    return rows[0], suffix, modules


def transform_current_workflow(text, depth, extension, additions, reverse=False):
    assert additions == EXPECTED_ORDINARY_ADDITIONS
    assert set(additions) == {"source", "installed"}
    old_depth, new_depth = "          fetch-depth: 20\n", "          fetch-depth: " + str(depth) + "\n"
    old_collected = "$record.collected -ne 3441"
    new_collected = "$record.collected -ne " + str(extension["current_cases"])
    old_passed = "$record.passed -ne (3441 - 6)"
    new_passed = "$record.passed -ne (" + str(extension["current_cases"]) + " - 6)"
    if reverse:
        text = once(text, new_depth, old_depth)
        assert text.count(new_collected) == text.count(new_passed) == 2
        text = text.replace(new_collected, old_collected).replace(new_passed, old_passed)
        for mode, count in (("source", 270), ("installed", 300)):
            paths = [row["module"] for row in additions[mode]]
            assert len(paths) == len(set(paths)) == (30 if mode == "source" else 31)
            added_text = " " + " ".join(paths)
            line, suffix, modules = ordinary_selection(text, mode)
            assert len(modules) == count + len(paths) and modules[-len(paths):] == paths
            replacement = once(line, added_text + suffix, suffix)
            text = once(text, line + "\n", replacement + "\n")
        return text
    text = once(text, old_depth, new_depth)
    assert text.count(old_collected) == text.count(old_passed) == 2
    text = text.replace(old_collected, new_collected).replace(old_passed, new_passed)
    for mode, count in (("source", 270), ("installed", 300)):
        paths = [row["module"] for row in additions[mode]]
        assert len(paths) == len(set(paths)) == (30 if mode == "source" else 31)
        added_text = " " + " ".join(paths)
        line, suffix, modules = ordinary_selection(text, mode)
        assert len(modules) == count and not set(paths) & set(modules)
        replacement = once(line, suffix, added_text + suffix)
        text = once(text, line + "\n", replacement + "\n")
    return text


BODY = r'''import ast, copy, hashlib, json, os, pathlib, re, stat, subprocess, sys, tempfile

REPAIR = json.loads(@CONFIG@)
EXPECTED_ORDINARY_ADDITIONS = json.loads("{\"source\":[{\"module\":\"tests/assistant/test_library_search_pages.py\",\"blob\":\"b871f6475dc47550b78732bd2af7282cec27d9c5\",\"cases\":21},{\"module\":\"tests/search/test_res11_large_catalog_complete.py\",\"blob\":\"67202b28501d74fb2a50b74c08eb27948c11146b\",\"cases\":28},{\"module\":\"tests/assistant/test_res06_modal_proposal_authority.py\",\"blob\":\"10fbeaf7930de59f16be1f433a11c3363520bb2f\"},{\"module\":\"tests/assistant/test_res06_review_display_controls.py\",\"blob\":\"01b8a60174e0d1d7e0eca282006a1cdb14a41d1f\"},{\"module\":\"tests/assistant/test_res06_strict_plan_clarification_receiver.py\",\"blob\":\"fe74dcb1e3aa2aedd6e085c0f07e8e77df04fae4\"},{\"module\":\"tests/assistant/test_res06_voice_availability.py\",\"blob\":\"0a69b7a6483a9df45d84155c7d08f1afda2d7203\"},{\"module\":\"tests/assistant/test_res06_voice_review_metadata.py\",\"blob\":\"ced9cd50acb79001e054c2afef2c988239de544c\"},{\"module\":\"tests/audio/test_bounded_seek.py\",\"blob\":\"2af5f497950ad79dde33fbc4d86640a20dd5151e\"},{\"module\":\"tests/audio/test_clip_render.py\",\"blob\":\"6433dfacbebf61f28295c35ff12338130ef0a67c\"},{\"module\":\"tests/audio/test_res03_export_receipt_identity.py\",\"blob\":\"93e996e35c1b3cad13cbe891feac9b0002a7ed7d\"},{\"module\":\"tests/audio/test_res04_implicit_clip_identity.py\",\"blob\":\"a9d7597a05e4bb67b212f161a41dffd090231f87\"},{\"module\":\"tests/audio/test_res04_loudness_measurement.py\",\"blob\":\"829b5241812db0b9b43520e2e396255e760bcd02\"},{\"module\":\"tests/audio/test_res05_acestep_weight_preflight.py\",\"blob\":\"d14eee983a4f6ab02a09cf7d9d1a5422b732faa9\"},{\"module\":\"tests/audio/test_res05_musicgen_strict_receipt.py\",\"blob\":\"1abe8a6560a8850e81b7299b7442713ebbcc329a\"},{\"module\":\"tests/audio/test_res05_neural_checkpoint_revision.py\",\"blob\":\"53b96fae50b98cf319f813c444133b64d29a661f\"},{\"module\":\"tests/audio/test_res08_adts_partial_id3.py\",\"blob\":\"10cd08c060b0f194b623608d81f8036bc1a7dca9\"},{\"module\":\"tests/audio/test_res08_repeat_arming.py\",\"blob\":\"095ec85bcdfba2aaa76886fb434e7f3cde71c023\"},{\"module\":\"tests/audio/test_res12_cache_final_digest.py\",\"blob\":\"25f5446811183f0c01039ad2d3701c3370ab023d\"},{\"module\":\"tests/audio/test_res12_cache_native_stamps.py\",\"blob\":\"ee681455c71f28fb2ea166f77e22e94a6a314ba3\"},{\"module\":\"tests/e2e/test_streamed_import_cli.py\",\"blob\":\"76285a5374021bed1c9cc5783c6198eac90427b8\"},{\"module\":\"tests/storage/test_res12_combined_final_settlement.py\",\"blob\":\"297c6a30dfb7e76a1dba0298e7315562bc4f2eb0\"},{\"module\":\"tests/storage/test_res12_library_digest_settlement.py\",\"blob\":\"d301da3bb47ebe9f30cdb514b37432167301ece3\"},{\"module\":\"tests/storage/test_res12_library_final_native_stamps.py\",\"blob\":\"9d825e6dd7449da4bbeb23f5034eb75ba2e32046\"},{\"module\":\"tests/storage/test_res12_pending_digest_settlement.py\",\"blob\":\"cd0fc8b5c78b606675a1815cdf79dfb398821533\"},{\"module\":\"tests/storage/test_res12_pending_final_native_stamps.py\",\"blob\":\"851d6e21684b1456c0866103c9f038af79db1628\"},{\"module\":\"tests/ui/test_transcription_subtitle_editor.py\",\"blob\":\"54828818cbb6756408ee51cc850ae74da96691ad\"},{\"module\":\"tests/audio/test_res12_cache_io_failure.py\",\"blob\":\"392319ba116fcf1be9545d9d4934ca729455d1e3\"},{\"module\":\"tests/audio/test_res12_snapshot_native_stamp.py\",\"blob\":\"bd7c262f6229c9afb136e1f773bd5dd8b7236132\"},{\"module\":\"tests/packaging/test_res15_check_junit.py\",\"blob\":\"87f371cbf1bc0de14bc831969126204962f84160\"},{\"module\":\"tests/packaging/test_res15_strict_lifecycle.py\",\"blob\":\"5dee552dac1e266b32a8e8f3550823ef9ff046eb\",\"cases\":25}],\"installed\":[{\"module\":\"tests/assistant/test_library_search_pages.py\",\"blob\":\"b871f6475dc47550b78732bd2af7282cec27d9c5\",\"cases\":21},{\"module\":\"tests/search/test_res11_large_catalog_complete.py\",\"blob\":\"67202b28501d74fb2a50b74c08eb27948c11146b\",\"cases\":28},{\"module\":\"tests/assistant/test_res06_modal_proposal_authority.py\",\"blob\":\"10fbeaf7930de59f16be1f433a11c3363520bb2f\"},{\"module\":\"tests/assistant/test_res06_review_display_controls.py\",\"blob\":\"01b8a60174e0d1d7e0eca282006a1cdb14a41d1f\"},{\"module\":\"tests/assistant/test_res06_strict_plan_clarification_receiver.py\",\"blob\":\"fe74dcb1e3aa2aedd6e085c0f07e8e77df04fae4\"},{\"module\":\"tests/assistant/test_res06_voice_availability.py\",\"blob\":\"0a69b7a6483a9df45d84155c7d08f1afda2d7203\"},{\"module\":\"tests/assistant/test_res06_voice_review_metadata.py\",\"blob\":\"ced9cd50acb79001e054c2afef2c988239de544c\"},{\"module\":\"tests/audio/test_bounded_seek.py\",\"blob\":\"2af5f497950ad79dde33fbc4d86640a20dd5151e\"},{\"module\":\"tests/audio/test_clip_render.py\",\"blob\":\"6433dfacbebf61f28295c35ff12338130ef0a67c\"},{\"module\":\"tests/audio/test_res03_export_receipt_identity.py\",\"blob\":\"93e996e35c1b3cad13cbe891feac9b0002a7ed7d\"},{\"module\":\"tests/audio/test_res04_implicit_clip_identity.py\",\"blob\":\"a9d7597a05e4bb67b212f161a41dffd090231f87\"},{\"module\":\"tests/audio/test_res04_loudness_measurement.py\",\"blob\":\"829b5241812db0b9b43520e2e396255e760bcd02\"},{\"module\":\"tests/audio/test_res05_acestep_weight_preflight.py\",\"blob\":\"d14eee983a4f6ab02a09cf7d9d1a5422b732faa9\"},{\"module\":\"tests/audio/test_res05_musicgen_strict_receipt.py\",\"blob\":\"1abe8a6560a8850e81b7299b7442713ebbcc329a\"},{\"module\":\"tests/audio/test_res05_neural_checkpoint_revision.py\",\"blob\":\"53b96fae50b98cf319f813c444133b64d29a661f\"},{\"module\":\"tests/audio/test_res08_adts_partial_id3.py\",\"blob\":\"10cd08c060b0f194b623608d81f8036bc1a7dca9\"},{\"module\":\"tests/audio/test_res08_repeat_arming.py\",\"blob\":\"095ec85bcdfba2aaa76886fb434e7f3cde71c023\"},{\"module\":\"tests/audio/test_res12_cache_final_digest.py\",\"blob\":\"25f5446811183f0c01039ad2d3701c3370ab023d\"},{\"module\":\"tests/audio/test_res12_cache_native_stamps.py\",\"blob\":\"ee681455c71f28fb2ea166f77e22e94a6a314ba3\"},{\"module\":\"tests/e2e/test_streamed_import_cli.py\",\"blob\":\"76285a5374021bed1c9cc5783c6198eac90427b8\"},{\"module\":\"tests/extract/test_runtime_identity.py\",\"blob\":\"094146aebafefd6b39133b29425f5e6727a20bd2\"},{\"module\":\"tests/storage/test_res12_combined_final_settlement.py\",\"blob\":\"297c6a30dfb7e76a1dba0298e7315562bc4f2eb0\"},{\"module\":\"tests/storage/test_res12_library_digest_settlement.py\",\"blob\":\"d301da3bb47ebe9f30cdb514b37432167301ece3\"},{\"module\":\"tests/storage/test_res12_library_final_native_stamps.py\",\"blob\":\"9d825e6dd7449da4bbeb23f5034eb75ba2e32046\"},{\"module\":\"tests/storage/test_res12_pending_digest_settlement.py\",\"blob\":\"cd0fc8b5c78b606675a1815cdf79dfb398821533\"},{\"module\":\"tests/storage/test_res12_pending_final_native_stamps.py\",\"blob\":\"851d6e21684b1456c0866103c9f038af79db1628\"},{\"module\":\"tests/ui/test_transcription_subtitle_editor.py\",\"blob\":\"54828818cbb6756408ee51cc850ae74da96691ad\"},{\"module\":\"tests/audio/test_res12_cache_io_failure.py\",\"blob\":\"392319ba116fcf1be9545d9d4934ca729455d1e3\"},{\"module\":\"tests/audio/test_res12_snapshot_native_stamp.py\",\"blob\":\"bd7c262f6229c9afb136e1f773bd5dd8b7236132\"},{\"module\":\"tests/packaging/test_res15_check_junit.py\",\"blob\":\"87f371cbf1bc0de14bc831969126204962f84160\"},{\"module\":\"tests/packaging/test_res15_strict_lifecycle.py\",\"blob\":\"5dee552dac1e266b32a8e8f3550823ef9ff046eb\",\"cases\":25}]}")
BINDING_PATH = ".github/scripts/canonical_product_source_binding.ps1"
RUNNER_PATH = ".github/scripts/run_canonical_focused_cohort.py"
WORKFLOW_PATH = ".github/workflows/resonance-owner-install.yml"
CONTROL_PATHS = (BINDING_PATH, RUNNER_PATH, WORKFLOW_PATH)
DRIVER_PATH = "carr-library/scripts/ci_check.py"
OLD_DRIVER_BLOB = "daae210d5b34f516da18a874d323db65fcafeb25"
PREVIOUS_DRIVER_BLOB = "c711f22fc45f92f80f45735b4276d2c397a08b93"
CURRENT_DRIVER_BLOB = "31dc0af937c946d2cca84ba129e4897b1713968d"
DRIVER_CONFIGURE_ADDITION = "    def pytest_configure(self, config):\n        if config.getoption('runxfail'):\n            self.seen = True\n            print('FAIL: --runxfail disables required XFAIL/XPASS detection', flush=True)\n\n    @pytest.hookimpl(trylast=True)\n"
DRIVER_COLLECTION_CALL = "        self.pytest_configure(session.config)\n"
DRIVER_SESSION_ADDITION = "\n    def pytest_keyboard_interrupt(self, excinfo):\n        self.seen = True\n        print('FAIL: interrupted pytest session', flush=True)\n\n    def pytest_internalerror(self, excrepr, excinfo):\n        self.seen = True\n        print('FAIL: internal pytest error', flush=True)\n"
project = pathlib.Path.cwd().resolve(strict=True)
root = project.parent
output = project / "owner-install-results"
output.mkdir(exist_ok=True)


def git_bytes(*arguments, cwd=root):
    return subprocess.check_output(["git", *arguments], cwd=cwd)


def git(*arguments, cwd=root):
    return git_bytes(*arguments, cwd=cwd).decode("utf-8").strip()


def tree(ref):
    result = {}
    for raw in git_bytes("ls-tree", "-r", "-z", ref).split(b"\0"):
        if not raw:
            continue
        metadata, name = raw.split(b"\t", 1)
        mode, kind, digest = metadata.decode("ascii").split(" ")
        name = name.decode("utf-8")
        assert mode == "100644" and kind == "blob" and name not in result, name
        assert re.fullmatch("[0-9a-f]{40}", digest)
        result[name] = digest
    return result


def blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=True,
        separators=(",", ":")).encode("ascii")).hexdigest()


def identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_mode, info.st_nlink)


def path_matches_descriptor(path, path_info, descriptor_info):
    expected = list(identity(descriptor_info))
    if os.name == "nt" and path.suffix.lower() in (".exe", ".bat", ".cmd", ".com"):
        expected[5] |= 0o111
    return identity(path_info) == tuple(expected)


def source_bytes(path):
    before = path.lstat()
    assert stat.S_ISREG(before.st_mode) and before.st_nlink == 1
    assert not getattr(before, "st_file_attributes", 0) & 0x400
    assert 0 <= before.st_size <= 2 * 1024 * 1024, str(path)
    with path.open("rb", buffering=0) as stream:
        held = os.fstat(stream.fileno())
        assert path_matches_descriptor(path, before, held)
        raw = stream.read(2 * 1024 * 1024 + 1)
        assert len(raw) == before.st_size
        assert identity(os.fstat(stream.fileno())) == identity(held)
        assert identity(path.lstat()) == identity(before)
    return raw


def write_new(path, raw):
    assert len(raw) <= 2 * 1024 * 1024
    with path.open("xb", buffering=0) as stream:
        assert stream.write(raw) == len(raw)
        stream.flush()
        os.fsync(stream.fileno())
    assert source_bytes(path) == raw


def once(text, before, after):
    assert text.count(before) == 1, before
    return text.replace(before, after)


def historical_driver_bytes(raw):
    assert type(raw) is bytes and 0 < len(raw) <= 64 * 1024
    assert blob(raw) == CURRENT_DRIVER_BLOB
    text = raw.decode("utf-8")
    text = once(text, DRIVER_SESSION_ADDITION, "")
    assert blob(text.encode("utf-8")) == PREVIOUS_DRIVER_BLOB
    text = once(text, DRIVER_CONFIGURE_ADDITION, "")
    text = once(text, DRIVER_COLLECTION_CALL, "")
    historical = text.encode("utf-8")
    assert blob(historical) == OLD_DRIVER_BLOB
    return historical


def replace_literal(text, name, value):
    rows = [n for n in ast.parse(text).body if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
    assert len(rows) == 1 and rows[0].lineno == rows[0].end_lineno
    lines = text.splitlines(keepends=True)
    lines[rows[0].lineno - 1] = name + " = " + repr(value) + "\n"
    return "".join(lines)


def current_case_block(extension):
    definition = "\nCURRENT_CASE_EXTENSION = json.loads(" + repr(
        json.dumps(extension, separators=(",", ":"), ensure_ascii=True)) + ")\n"
    return definition + r"""

def verify_current_case_identity(nodes):
    # Require exact additions and independently retain the complete 7acd cohort.
    current = set(nodes)
    extension = CURRENT_CASE_EXTENSION
    encode = lambda values: json.dumps(sorted(values), ensure_ascii=True, separators=(',', ':')).encode('ascii')
    check = lambda values, expected: hashlib.sha256(encode(values)).hexdigest() == expected
    assert len(current) == len(nodes) == EXPECTED_COHORT_CASES == extension['current_cases']
    assert check(current, extension['current_sha256'])
    added = set(extension['added_nodes'])
    assert len(added) == len(extension['added_nodes']) and added <= current
    retained = current - added
    assert len(retained) == extension['previous_cases'] == CASE_RETENTION['current_cases'] == 3441
    assert extension['previous_sha256'] == CASE_RETENTION['current_sha256']
    assert check(retained, extension['previous_sha256'])
    return verify_retained_case_identity(sorted(retained))

"""


def extend_runner_cases(text, extension, reverse=False):
    block = current_case_block(extension)
    marker = "\nSOURCE_ONLY_CONTRACTS = "
    old_call = "        predecessor_nodes = verify_retained_case_identity(nodes)\n"
    new_call = "        predecessor_nodes = verify_current_case_identity(nodes)\n"
    old_hash = "        report['current_cohort_node_sha256'] = CASE_RETENTION['current_sha256']\n"
    new_hash = "        report['current_cohort_node_sha256'] = CURRENT_CASE_EXTENSION['current_sha256']\n"
    retained_line = "        report['retained_immediate_owner_cohort_cases'] = 3441\n"
    report_marker = "        report['retained_predecessor_cohort_cases'] = 3420\n"
    if reverse:
        text = once(text, block + marker, marker)
        text = once(text, new_call, old_call)
        text = once(text, new_hash, old_hash)
        text = once(text, report_marker + retained_line, report_marker)
        return replace_literal(text, "EXPECTED_COHORT_CASES", 3441)
    text = once(text, marker, block + marker)
    text = once(text, old_call, new_call)
    text = once(text, old_hash, new_hash)
    text = once(text, report_marker, report_marker + retained_line)
    return replace_literal(text, "EXPECTED_COHORT_CASES", extension["current_cases"])


def ordinary_selection(workflow, mode):
    suffix = " 2>&1 | Tee-Object 'owner-install-results/" + mode + "-contracts.txt'"
    rows = [line for line in workflow.splitlines() if line.endswith(suffix)]
    assert len(rows) == 1
    prefixes = {
        "source": "python -B scripts/ci_check.py --jobs 2 ",
        "installed": "& $installed -I -B -X utf8 scripts/ci_check.py --installed --jobs 2 ",
    }
    text = rows[0].strip()
    assert text.startswith(prefixes[mode])
    modules = text[len(prefixes[mode]):-len(suffix)].split(" ")
    assert len(modules) == len(set(modules))
    assert all(p.startswith(("tests/", "scripts/")) and p.endswith(".py")
               and not any(c.isspace() for c in p) for p in modules)
    return rows[0], suffix, modules


def transform_current_workflow(text, depth, extension, additions, reverse=False):
    assert additions == EXPECTED_ORDINARY_ADDITIONS
    assert set(additions) == {"source", "installed"}
    old_depth, new_depth = "          fetch-depth: 20\n", "          fetch-depth: " + str(depth) + "\n"
    old_collected = "$record.collected -ne 3441"
    new_collected = "$record.collected -ne " + str(extension["current_cases"])
    old_passed = "$record.passed -ne (3441 - 6)"
    new_passed = "$record.passed -ne (" + str(extension["current_cases"]) + " - 6)"
    if reverse:
        text = once(text, new_depth, old_depth)
        assert text.count(new_collected) == text.count(new_passed) == 2
        text = text.replace(new_collected, old_collected).replace(new_passed, old_passed)
        for mode, count in (("source", 270), ("installed", 300)):
            paths = [row["module"] for row in additions[mode]]
            assert len(paths) == len(set(paths)) == (30 if mode == "source" else 31)
            added_text = " " + " ".join(paths)
            line, suffix, modules = ordinary_selection(text, mode)
            assert len(modules) == count + len(paths) and modules[-len(paths):] == paths
            replacement = once(line, added_text + suffix, suffix)
            text = once(text, line + "\n", replacement + "\n")
        return text
    text = once(text, old_depth, new_depth)
    assert text.count(old_collected) == text.count(old_passed) == 2
    text = text.replace(old_collected, new_collected).replace(old_passed, new_passed)
    for mode, count in (("source", 270), ("installed", 300)):
        paths = [row["module"] for row in additions[mode]]
        assert len(paths) == len(set(paths)) == (30 if mode == "source" else 31)
        added_text = " " + " ".join(paths)
        line, suffix, modules = ordinary_selection(text, mode)
        assert len(modules) == count and not set(paths) & set(modules)
        replacement = once(line, suffix, added_text + suffix)
        text = once(text, line + "\n", replacement + "\n")
    return text


current = os.environ["GITHUB_SHA"]
source = REPAIR["source"]["commit"]
previous = REPAIR["previous_owner"]
assert re.fullmatch("[0-9a-f]{40}", current)
assert git("rev-parse", "HEAD") == current
assert git("show", "-s", "--format=%P", current).split() == [source]
assert git("rev-parse", previous["commit"] + "^{tree}") == previous["tree"]
assert git("show", "-s", "--format=%P", previous["commit"]).split() == previous["parents"]
assert git("rev-parse", previous["commit"] + ":carr-library") == previous["product_tree"]
baseline = tree(previous["commit"])
assert len(baseline) == REPAIR["baseline_file_count"]
assert digest([[p, baseline[p]] for p in sorted(baseline)]) == REPAIR["baseline_map_sha256"]
last = previous["commit"]
last_entries = baseline
for revision in REPAIR["source_chain"]:
    assert revision["parents"] and revision["parents"][0] == last
    assert git("show", "-s", "--format=%P", revision["commit"]).split() == revision["parents"]
    assert git("rev-parse", revision["commit"] + "^{tree}") == revision["tree"]
    assert [row["commit"] for row in revision["merge_parents"]] == revision["parents"][1:]
    for parent in revision["merge_parents"]:
        assert git("rev-parse", parent["commit"] + "^{tree}") == parent["tree"]
        assert git("show", "-s", "--format=%P", parent["commit"]).split() == parent["parents"]
    entries = tree(revision["commit"])
    changed = {p: {"before": last_entries.get(p), "after": entries.get(p)}
               for p in sorted(set(entries) | set(last_entries))
               if last_entries.get(p) != entries.get(p)}
    assert changed == revision["delta"]
    assert not set(changed) & set(CONTROL_PATHS)
    assert digest([[p, entries[p]] for p in sorted(entries)]) == revision["map_sha256"]
    last, last_entries = revision["commit"], entries
assert last == source
assert REPAIR["source_chain"][-1]["parents"] == REPAIR["source"]["parents"]
assert git("rev-parse", source + "^{tree}") == REPAIR["source"]["tree"]
assert git("rev-parse", source + ":carr-library") == REPAIR["source"]["product_tree"]
original = last_entries
assert digest([[p, original[p]] for p in sorted(original)]) == REPAIR["source_map_sha256"]
source_delta = {p: {"before": baseline.get(p), "after": original.get(p)}
                for p in sorted(set(baseline) | set(original))
                if baseline.get(p) != original.get(p)}
assert source_delta == REPAIR["source_delta"]
assert {p: original[p] for p in CONTROL_PATHS} == REPAIR["old_control_blobs"]
actual = tree("HEAD")
assert len(actual) == len(original) == REPAIR["source_file_count"]
assert set(actual) == set(original)
assert {p for p in actual if actual[p] != original[p]} == set(CONTROL_PATHS)
unchanged = [[p, actual[p]] for p in sorted(actual) if p not in CONTROL_PATHS]
assert unchanged == [[p, original[p]] for p in sorted(original) if p not in CONTROL_PATHS]
assert digest(unchanged) == REPAIR["noncontrol_source_map_sha256"]
assert git("rev-parse", "HEAD:carr-library") == REPAIR["source"]["product_tree"]

old_controls = {p: git_bytes("show", previous["commit"] + ":" + p) for p in CONTROL_PATHS}
for name, raw in old_controls.items():
    assert blob(raw) == REPAIR["old_control_blobs"][name]
    assert hashlib.sha256(raw).hexdigest() == REPAIR["old_control_sha256"][name]
    assert git_bytes("show", source + ":" + name) == raw
old_workflow = old_controls[WORKFLOW_PATH].decode("utf-8")
workflow = source_bytes(root / WORKFLOW_PATH).decode("utf-8")
old_depth = "          fetch-depth: 20\n"
new_depth = "          fetch-depth: " + str(REPAIR["checkout_depth"]) + "\n"
assert REPAIR["checkout_depth"] == previous["checkout_depth"] + len(REPAIR["source_chain"]) + 1
assert workflow == transform_current_workflow(old_workflow, REPAIR["checkout_depth"],
    REPAIR["focused_case_extension"], REPAIR["ordinary_additions"])
assert transform_current_workflow(workflow, REPAIR["checkout_depth"],
    REPAIR["focused_case_extension"], REPAIR["ordinary_additions"], reverse=True) == old_workflow
for mode in ("source", "installed"):
    original_modules = ordinary_selection(old_workflow, mode)[2]
    current_modules = ordinary_selection(workflow, mode)[2]
    assert current_modules == original_modules + [row["module"] for row in REPAIR["ordinary_additions"][mode]]
    assert REPAIR["ordinary_allocation"][mode] == {
        "previous_count": len(original_modules), "current_count": len(current_modules),
        "previous_selector_sha256": digest(original_modules),
        "current_selector_sha256": digest(current_modules),
    }
for mode in ("source", "installed"):
    for row in REPAIR["ordinary_additions"][mode]:
        assert original["carr-library/" + row["module"]] == row["blob"]
assert sum(line.startswith("      - ") for line in workflow.splitlines()) == 23
for marker in (
    "    timeout-minutes: 240\n",
    "      - name: Qualify SAPI voice identity against real prepared Windows audio\n        timeout-minutes: 20\n",
    "      - name: Exercise installed native desktop and real local runtime with egress blocked\n        timeout-minutes: 90\n",
):
    assert workflow.count(marker) == old_workflow.count(marker) == 1

old_runner = old_controls[RUNNER_PATH].decode("utf-8")
runner = source_bytes(root / RUNNER_PATH).decode("utf-8")
driver_raw = source_bytes(root / DRIVER_PATH)
historical_driver = historical_driver_bytes(driver_raw)
assert baseline[DRIVER_PATH] == OLD_DRIVER_BLOB and original[DRIVER_PATH] == CURRENT_DRIVER_BLOB
assert historical_driver == git_bytes("show", previous["commit"] + ":" + DRIVER_PATH)
assert REPAIR["driver_change"] == {
    "path": DRIVER_PATH, "before": OLD_DRIVER_BLOB, "after": CURRENT_DRIVER_BLOB,
    "before_bytes": len(historical_driver), "after_bytes": len(driver_raw),
    "before_sha256": hashlib.sha256(historical_driver).hexdigest(),
    "after_sha256": hashlib.sha256(driver_raw).hexdigest(),
    "inverse": "EXACT_SEVEN_RUNXFAIL_AND_EIGHT_SESSION_HOOK_LINES_ONLY",
}
def replace_json_literal(text, name, value):
    rows = [n for n in ast.parse(text).body if isinstance(n, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
    assert len(rows) == 1 and rows[0].lineno == rows[0].end_lineno
    node = rows[0].value
    assert isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
    assert isinstance(node.func.value, ast.Name) and node.func.value.id == "json"
    assert node.func.attr == "loads" and len(node.args) == 1 and not node.keywords
    lines = text.splitlines(keepends=True)
    lines[rows[0].lineno - 1] = name + " = json.loads(" + repr(
        json.dumps(value, separators=(",", ":"), ensure_ascii=True)) + ")\n"
    return "".join(lines)

expected_runner = replace_literal(old_runner, "PRODUCT", source)
expected_runner = replace_literal(expected_runner, "PRODUCT_TREE", REPAIR["source"]["tree"])
expected_runner = replace_literal(expected_runner, "DRIVER_BLOB", CURRENT_DRIVER_BLOB)
expected_runner = replace_json_literal(expected_runner, "MODULES", REPAIR["focused_modules"])
expected_runner = extend_runner_cases(expected_runner, REPAIR["focused_case_extension"])
assert runner == expected_runner
assert len(REPAIR["focused_modules"]) == 69
assert set(REPAIR["focused_modules"]) == set(REPAIR["historical_focused_modules"])
for path, expected in REPAIR["focused_modules"].items():
    assert original["carr-library/" + path] == expected
focused_delta = {p: {"before": REPAIR["historical_focused_modules"][p],
                     "after": REPAIR["focused_modules"][p]}
                 for p in REPAIR["focused_modules"]
                 if REPAIR["historical_focused_modules"][p] != REPAIR["focused_modules"][p]}
assert focused_delta == REPAIR["focused_module_delta"]
restored_runner = extend_runner_cases(runner, REPAIR["focused_case_extension"], reverse=True)
restored_runner = replace_literal(restored_runner, "PRODUCT", REPAIR["historical_source"])
restored_runner = replace_literal(restored_runner, "PRODUCT_TREE", REPAIR["historical_source_tree"])
restored_runner = replace_literal(restored_runner, "DRIVER_BLOB", OLD_DRIVER_BLOB)
restored_runner = replace_json_literal(restored_runner, "MODULES", REPAIR["historical_focused_modules"])
assert restored_runner == old_runner
assert len(runner.encode("utf-8")) <= 128 * 1024
assert blob(source_bytes(root / BINDING_PATH)) == actual[BINDING_PATH]
assert not git("status", "--porcelain", "--untracked-files=no")

# Run the unchanged original binder on a real detached historical worktree.
# The historical child cannot alter this job's command files or current binding.
# Its old source receipt is retained as historical evidence only.
old_raw = old_controls[BINDING_PATH]
old_text = old_raw.decode("utf-8")
prefix = "$binding = @'\n"
suffix = "\n'@\n$binding | python -I -B -X utf8 -\nif ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }\n"
assert old_text.startswith(prefix) and old_text.endswith(suffix)
old_body = old_text[len(prefix):-len(suffix)]
assert old_body and old_body.encode("utf-8").startswith(b"import hashlib")
historical_raw = None
historical_log = None
with tempfile.TemporaryDirectory(prefix="rsh-", dir=os.environ.get("RUNNER_TEMP")) as owned:
    owned_root = pathlib.Path(owned).resolve(strict=True)
    worktree = owned_root / "r"
    private_commands = owned_root / "commands"
    private_commands.mkdir()
    environment = dict(os.environ)
    environment["GITHUB_SHA"] = previous["commit"]
    environment["GITHUB_WORKSPACE"] = str(worktree)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    command_files = []
    for name in ("GITHUB_ENV", "GITHUB_OUTPUT", "GITHUB_PATH", "GITHUB_STEP_SUMMARY", "GITHUB_STATE"):
        private = private_commands / name
        private.touch(exist_ok=False)
        environment[name] = str(private)
        command_files.append(private)
    primary_error = None
    try:
        # --detach creates no branch and touches no active worktree.
        subprocess.run(["git", "worktree", "add", "--detach", str(worktree), previous["commit"]],
                       cwd=root, check=True, timeout=60, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert git("rev-parse", "HEAD", cwd=worktree) == previous["commit"]
        try:
            result = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-"],
                input=old_body.encode("utf-8"), cwd=worktree / "carr-library", env=environment,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
        except subprocess.TimeoutExpired as error:
            partial = (error.stdout or b"") + b"\nHISTORICAL_STDERR\n" + (error.stderr or b"")
            write_new(output / "historical-7acd-binding-original.log", partial[:2 * 1024 * 1024])
            raise
        historical_log = result.stdout + b"\nHISTORICAL_STDERR\n" + result.stderr
        assert len(historical_log) <= 2 * 1024 * 1024
        write_new(output / "historical-7acd-binding-original.log", historical_log)
        assert result.returncode == 0, "Original historical binder failed; its log is retained"
        assert all(p.read_bytes() == b"" for p in command_files), "Historical command-file write refused"
        historical_raw = source_bytes(worktree / "carr-library/owner-install-results/focused-source-binding.json")
        assert not git("status", "--porcelain", "--untracked-files=no", cwd=worktree)
    except BaseException as error:
        primary_error = error
        raise
    finally:
        try:
            assert worktree.parent == owned_root and worktree.name == "r"
            registrations = git_bytes("worktree", "list", "--porcelain", "-z")
            registered = any(
                os.path.normcase(os.path.abspath(row[len(b"worktree "):].decode("utf-8")))
                == os.path.normcase(str(worktree))
                for row in registrations.split(b"\0") if row.startswith(b"worktree "))
            if registered:
                # Remove only this newly owned registration, including partial add.
                # No branch update, reset, force push, or global prune is performed.
                subprocess.run(["git", "worktree", "remove", "--force", str(worktree)],
                               cwd=root, check=True, timeout=60, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except BaseException as cleanup_error:
            if primary_error is None:
                raise
            primary_error.add_note("Owned historical worktree cleanup also failed: " + repr(cleanup_error))
assert historical_raw is not None
write_new(output / "historical-7acd-focused-source-binding.json", historical_raw)
historical = json.loads(historical_raw)
assert historical["schema"] == "resonance.owner-focused-source/1"
assert historical["status"] == "SOURCE_BOUND"
assert historical["producer_commit"] == previous["commit"]
assert historical["producer_tree"] == previous["tree"]
assert historical["composed_parent"] == REPAIR["historical_source"]
assert historical["composed_tree"] == REPAIR["historical_source_tree"]
assert historical["focused_modules"] == 69 and historical["focused_expected_cases"] == 3441
assert historical["retained_owner_steps"] == 23
assert len(historical["source_pins"]) == REPAIR["baseline_pin_count"]

prefixes = ("carr-library/src/carr_library/", "carr-library/bootstrap/")
production = {p: actual[p] for p in actual if p.startswith(prefixes)}
historical_production = {p: baseline[p] for p in baseline if p.startswith(prefixes)}
assert set(production) == set(historical_production)
production_delta = {p: {"before": historical_production[p], "after": production[p]}
                    for p in sorted(production) if production[p] != historical_production[p]}
assert production_delta == REPAIR["production_delta"]
assert len(production) == historical["production_count"] == 566
assert sum(p.endswith(".py") for p in production) == historical["production_python_count"] == 491
product_files = {}
for path, expected in sorted(production.items()):
    raw = source_bytes(root / path)
    assert blob(raw) == expected
    product_files[path] = {"blob": expected, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
for path, descriptor in product_files.items():
    if path in production_delta:
        assert descriptor == REPAIR["production_postimages"][path]
    else:
        assert descriptor == historical["production_files"][path]
assert set(REPAIR["production_postimages"]) == set(production_delta)
pin_prefixes = prefixes + ("carr-library/scripts/", "carr-library/tests/", "carr-library/packaging/")
pin_suffixes = (".py", ".json", ".lock", ".toml", ".in", ".c", ".h", ".rc", ".cmd", ".sql", ".txt")
pins = {p: actual[p] for p in actual if p in CONTROL_PATHS
        or p in ("carr-library/pyproject.toml", "carr-library/MANIFEST.in")
        or (p.startswith(pin_prefixes) and p.endswith(pin_suffixes))}
assert len(pins) == REPAIR["source_pin_count"]
assert digest([[p, pins[p]] for p in sorted(pins) if p not in CONTROL_PATHS]) == REPAIR["source_pins_without_controls_sha256"]
pin_delta = {p: {"before": historical["source_pins"].get(p), "after": pins.get(p)}
             for p in sorted(set(pins) | set(historical["source_pins"]))
             if pins.get(p) != historical["source_pins"].get(p)}
assert {p: value for p, value in pin_delta.items() if p not in CONTROL_PATHS} == REPAIR["source_pin_delta"]
assert set(CONTROL_PATHS) <= set(pin_delta)
for path, expected in sorted(pins.items()):
    raw = source_bytes(root / path)
    assert blob(raw) == expected, path
    if path.endswith(".py"):
        compile(raw, path, "exec", dont_inherit=True)
assert git("rev-parse", "HEAD") == current
assert not git("status", "--porcelain", "--untracked-files=no")

# Preserve the old detailed history, but refresh every current identity and map.
# The 8113 collection is explicitly historical: no old execution is transferred.
record = copy.deepcopy(historical)
record.update({
    "producer_commit": current, "producer_tree": git("rev-parse", "HEAD^{tree}"),
    "producer_parents": [source], "composed_parent": source,
    "composed_tree": REPAIR["source"]["tree"], "source_parents": REPAIR["source"]["parents"],
    "product_tree": REPAIR["source"]["product_tree"],
    "previous_owner": previous, "current_control_predecessor": previous,
    "immediate_previous_owner": previous,
    "current_control_correction_delta": {p: {"before": original[p], "after": actual[p]} for p in CONTROL_PATHS},
    "current_source_correction_delta": source_delta,
    "current_source_chain": historical["current_source_chain"] + [previous] + REPAIR["source_chain"],
    "source_predecessor": REPAIR["source_chain"][-2] if len(REPAIR["source_chain"]) > 1 else previous,
    "source_collection": {
        "status": "HISTORICAL_ONLY_NOT_CURRENT_EXECUTION",
        "source": REPAIR["historical_source"], "source_tree": REPAIR["historical_source_tree"],
        "original_collection": historical["source_collection"],
        "current_full_collection": "NOT_CLAIMED_BY_BINDER",
    },
    "focused_expected_cases": REPAIR["focused_case_extension"]["current_cases"],
    "focused_current_case_extension": REPAIR["focused_case_extension"],
    "current_focused_collection": REPAIR["focused_collection"],
    "current_ordinary_allocation": REPAIR["ordinary_allocation"],
    "current_ordinary_additions": REPAIR["ordinary_additions"],
    "source_pins": pins, "production_files": product_files,
    "production_count": len(product_files), "production_python_count": 491,
    "installed_python_files": 489,
    "noncontrol_source_files": len(unchanged), "noncontrol_source_map_sha256": digest(unchanged),
    "owner_original_workflow": {
        "blob": original[WORKFLOW_PATH], "bytes": len(old_controls[WORKFLOW_PATH]),
        "sha256": hashlib.sha256(old_controls[WORKFLOW_PATH]).hexdigest(),
    },
    "owner_control_workflow": {
        "blob": actual[WORKFLOW_PATH], "bytes": len(workflow.encode("utf-8")),
        "sha256": hashlib.sha256(workflow.encode("utf-8")).hexdigest(),
    },
    "finite_source_successor": {
        "schema": "resonance.finite-reviewed-source-successor-binding/1",
        "source_chain": REPAIR["source_chain"], "source_delta": source_delta,
        "checkout_depth": REPAIR["checkout_depth"],
        "production_unchanged": not production_delta,
        "production_delta": production_delta,
        "focused_module_delta": focused_delta,
        "focused_case_identity": "EXACT_REVIEWED_CURRENT_AND_ALL_ORIGINAL_3441_REQUIRED",
        "focused_case_extension": REPAIR["focused_case_extension"],
        "ordinary_additions": REPAIR["ordinary_additions"],
        "ordinary_allocation": REPAIR["ordinary_allocation"],
        "review_manifest_sha256": REPAIR["review_manifest_sha256"],
        "runner_inverse": "EXACT_EXCEPT_IDENTITIES_NAMED_PINS_AND_EXACT_ADDITIVE_CASE_LAYER",
        "workflow_inverse": "EXACT_EXCEPT_DEPTH_CURRENT_FOCUSED_COUNTS_AND_NAMED_PER_MODE_APPENDS",
        "historical_original_binder_blob": REPAIR["old_control_blobs"][BINDING_PATH],
        "historical_original_binder_sha256": REPAIR["old_control_sha256"][BINDING_PATH],
        "historical_receipt_path": "historical-7acd-focused-source-binding.json",
        "historical_receipt_sha256": hashlib.sha256(historical_raw).hexdigest(),
        "historical_log_path": "historical-7acd-binding-original.log",
        "historical_log_sha256": hashlib.sha256(historical_log).hexdigest(),
        "historical_command_files": "PRIVATE_EMPTY_UNCHANGED",
        "historical_worktree": "OWNED_DETACHED_REMOVED",
        "historical_scope": "ORIGINAL_SOURCE_BINDING_ONLY_NO_RUNTIME_EXECUTION_TRANSFER",
    },
    "historical_execution": "NOT_TRANSFERRED", "current_native_execution": "NOT_RUN",
    "python": sys.version, "platform": sys.platform,
})
raw = (json.dumps(record, sort_keys=True, indent=2) + "\n").encode("utf-8")
write_new(output / "focused-source-binding.json", raw)
print(json.dumps({
    "schema": record["schema"], "status": record["status"],
    "producer_commit": current, "composed_parent": source,
    "production_files": len(product_files), "production_python_files": 491,
    "installed_python_files": 489, "source_pins": len(pins),
    "focused_modules": 69, "focused_cases": REPAIR["focused_case_extension"]["current_cases"], "owner_steps": 23,
    "current_native_execution": "NOT_RUN",
    "historical_receipt_sha256": hashlib.sha256(historical_raw).hexdigest(),
    "binding_bytes": len(raw), "binding_sha256": hashlib.sha256(raw).hexdigest(),
}, sort_keys=True))
'''


def replace_json_literal(source, name, value):
    node = assignment(source, name)
    require(node.lineno == node.end_lineno, "Only the original one-line JSON literal may change")
    require(isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Attribute)
            and isinstance(node.value.func.value, ast.Name) and node.value.func.value.id == "json"
            and node.value.func.attr == "loads" and len(node.value.args) == 1
            and not node.value.keywords, "Original JSON literal shape changed")
    lines = source.splitlines(keepends=True)
    lines[node.lineno - 1] = name + " = json.loads(" + repr(
        json.dumps(value, separators=(",", ":"), ensure_ascii=True)) + ")\n"
    return "".join(lines)


def reconstruct_trees(entries):
    """Independently reconstruct regular-file Git tree objects from all leaves."""
    root = {}
    for path, digest in entries.items():
        require(isinstance(path, str) and path and "\0" not in path and "\\" not in path,
                "Invalid tree path")
        names = path.split("/")
        require(all(name not in ("", ".", "..", ".git") for name in names), "Unsafe tree component")
        require(isinstance(digest, str) and re.fullmatch("[0-9a-f]{40}", digest), "Invalid blob ID")
        here = root
        for name in names[:-1]:
            if name not in here:
                here[name] = {}
            require(isinstance(here[name], dict), "File/directory collision")
            here = here[name]
        require(names[-1] not in here, "Duplicate path")
        here[names[-1]] = digest
    identities = {}

    def encode(here, prefix):
        records = []
        for name, value in here.items():
            raw_name = name.encode("utf-8")
            if isinstance(value, dict):
                child = encode(value, prefix + name + "/")
                mode, key = b"40000", raw_name + b"/"
            else:
                child = value
                mode, key = b"100644", raw_name
            records.append((key, mode + b" " + raw_name + b"\0" + bytes.fromhex(child)))
        raw = b"".join(row for key, row in sorted(records))
        digest = hashlib.sha1(b"tree " + str(len(raw)).encode() + b"\0" + raw).hexdigest()
        identities[prefix.rstrip("/")] = digest
        return digest

    encode(root, "")
    return identities


def source_pins(entries):
    prefixes = ("carr-library/src/carr_library/", "carr-library/bootstrap/",
                "carr-library/scripts/", "carr-library/tests/", "carr-library/packaging/")
    suffixes = (".py", ".json", ".lock", ".toml", ".in", ".c", ".h", ".rc", ".cmd", ".sql", ".txt")
    return {p: entries[p] for p in entries if p in CONTROLS
            or p in ("carr-library/pyproject.toml", "carr-library/MANIFEST.in")
            or (p.startswith(prefixes) and p.endswith(suffixes))}


def difference(before, after):
    return {p: {"before": before.get(p), "after": after.get(p)}
            for p in sorted(set(before) | set(after)) if before.get(p) != after.get(p)}


def reviewed_collection(inputs, review, source, modules, old_runner):
    """Admit actual collection IDs only when every addition has an explicit review."""
    collection = inputs["focused_collection"]
    require(collection["phase"] == "COLLECT_ONLY"
            and collection["source_commit"] == source["commit"]
            and collection["exit_code"] == 0
            and collection["collection_failed"] is False
            and collection["adverse_collection"] == [], "Current source collection did not complete")
    require(collection["module_blobs"] == modules, "Collection modules are not the exact source inputs")
    old = inputs["historical_focused_nodes"]
    nodes = collection["nodes"]
    require(type(old) is list and type(nodes) is list
            and all(type(n) is str and "::" in n for n in old + nodes), "Invalid collected node IDs")
    require(old == sorted(set(old)) and len(old) == FROZEN_CASES
            and canonical_digest(old) == FROZEN_NODES, "Original 3441-case identity changed")
    require(len(nodes) == len(set(nodes)) == CURRENT_CASES and set(old) <= set(nodes),
            "Original cases were removed or duplicated, or unreviewed cases were added")
    require(canonical_digest(sorted(nodes)) == CURRENT_NODES,
            "Current complete focused case identity changed")
    require({n.split("::", 1)[0] for n in nodes} == set(modules), "Collected module selection changed")
    additions = sorted(set(nodes) - set(old))
    changes = review["focused_case_additions"]
    require(type(changes) is dict and set(changes) == set(REVIEWED_CASE_MODULES),
            "Unexpected case-addition scope")
    reviewed = []
    for path, addition in changes.items():
        added = addition["nodes"]
        expected = REVIEWED_CASE_MODULES[path]
        require(addition["module_blob"] == modules[path] == expected["blob"]
                and type(added) is list and len(added) == len(set(added)) == expected["added_cases"]
                and all(type(n) is str and n.startswith(path + "::") for n in added)
                and canonical_digest(sorted(added)) == addition["nodes_sha256"],
                "Reviewed added-case identity changed: " + path)
        reviewed.extend(added)
    require(len(reviewed) == len(set(reviewed)) and sorted(reviewed) == additions,
            "Collected additions are not the exact reviewed additions")
    known = literal(old_runner, "KNOWN_COUNTS")
    require(all(sum(n.startswith(path + "::") for n in nodes) == count
                for path, count in known.items()), "An existing exact per-module count changed")
    historical = literal(old_runner, "CASE_RETENTION")
    require(historical["current_cases"] == FROZEN_CASES
            and historical["current_sha256"] == FROZEN_NODES, "Frozen runner case identity changed")
    extension = {
        "previous_owner": OLD_OWNER, "previous_cases": FROZEN_CASES,
        "previous_sha256": FROZEN_NODES, "current_cases": CURRENT_CASES,
        "current_sha256": CURRENT_NODES, "added_nodes": additions,
    }
    require(review["focused_case_extension"] == extension,
            "Case extension does not preserve the exact historical cohort")
    summary = {
        "source_commit": source["commit"], "phase": "COLLECT_ONLY_NOT_RUNTIME_EXECUTION",
        "historical_cases": FROZEN_CASES, "historical_nodes_sha256": FROZEN_NODES,
        "current_cases": CURRENT_CASES, "current_nodes_sha256": CURRENT_NODES,
        "added_cases": len(additions), "added_nodes_sha256": canonical_digest(additions),
        "module_blobs": modules, "report_sha256": collection["report_sha256"],
        "log_sha256": collection["log_sha256"], "python": collection["python"],
        "pytest": collection["pytest"],
    }
    require(review["focused_collection"] == summary, "Current collected inventory is not the reviewed inventory")
    require(all(re.fullmatch("[0-9a-f]{64}", collection[key])
                for key in ("report_sha256", "log_sha256")), "Invalid collection evidence hashes")
    return extension, summary


def generate(inputs, review, expected_source, output):
    require(inputs["schema"] == "resonance.finite-reviewed-source-inputs/1", "Wrong input schema")
    require(review["schema"] == "resonance.finite-reviewed-source-manifest/1", "Wrong review schema")
    require(inputs["repository"] == review["repository"] == "Oleksii-debug/AudioTacticalFPS",
            "Wrong repository")
    require(inputs["previous_owner"]["commit"] == review["previous_owner"] == OLD_OWNER
            and inputs["previous_owner"]["tree"] == OLD_TREE
            and inputs["previous_owner"]["parents"] == [OLD_SOURCE]
            and inputs["previous_owner"]["checkout_depth"] == 20, "Wrong predecessor")
    source = inputs["source"]
    require(re.fullmatch("[0-9a-f]{40}", expected_source)
            and source["commit"] == review["source"]["commit"] == expected_source,
            "The explicit frozen source does not match the reviewed manifest")
    require(source == review["source"], "Frozen source identities changed")
    baseline, entries = inputs["baseline_entries"], inputs["source_entries"]
    require(len(baseline) == 6025 and set(baseline) <= set(entries),
            "An original source path was removed")
    baseline_trees, source_trees = reconstruct_trees(baseline), reconstruct_trees(entries)
    require(baseline_trees[""] == OLD_TREE
            and baseline_trees["carr-library"] == inputs["previous_owner"]["product_tree"],
            "Baseline tree does not reconstruct")
    require(source_trees[""] == source["tree"]
            and source_trees["carr-library"] == source["product_tree"], "Source tree does not reconstruct")
    chain = inputs["source_chain"]
    require(chain and chain == review["source_chain"], "Exact reviewed source DAG changed")
    current = dict(baseline)
    parent = OLD_OWNER
    seen = {OLD_OWNER}
    checked_chain = []
    for revision in chain:
        require(set(revision) == {"commit", "tree", "parents", "delta", "merge_parents", "map_sha256"},
                "Unexpected source revision schema")
        require(re.fullmatch("[0-9a-f]{40}", revision["commit"])
                and revision["commit"] not in seen, "Repeated or invalid source revision")
        require(revision["parents"] and revision["parents"][0] == parent
                and len(revision["parents"]) == len(set(revision["parents"]))
                and all(re.fullmatch("[0-9a-f]{40}", p) for p in revision["parents"]),
                "The source first-parent path does not continue the frozen predecessor")
        require([p["commit"] for p in revision["merge_parents"]] == revision["parents"][1:],
                "Merge parent identity list changed")
        for merge_parent in revision["merge_parents"]:
            require(set(merge_parent) == {"commit", "tree", "parents"}
                    and re.fullmatch("[0-9a-f]{40}", merge_parent["tree"])
                    and all(re.fullmatch("[0-9a-f]{40}", p) for p in merge_parent["parents"]),
                    "Invalid finite merge-parent identity")
        before = dict(current)
        require(not set(revision["delta"]) & set(CONTROLS), "Owner control changed within the source DAG")
        for path, change in revision["delta"].items():
            require(set(change) == {"before", "after"} and current.get(path) == change["before"],
                    "Source delta preimage changed: " + path)
            require(change["after"] is not None, "Original files cannot be removed")
            require(re.fullmatch("[0-9a-f]{40}", change["after"]), "Invalid source postimage")
            current[path] = change["after"]
        require(difference(before, current) == revision["delta"], "Empty or ambiguous source delta")
        require(reconstruct_trees(current)[""] == revision["tree"], "Source DAG tree does not reconstruct")
        require(canonical_digest([[p, current[p]] for p in sorted(current)]) == revision["map_sha256"],
                "Source DAG full map changed")
        checked_chain.append(revision)
        parent = revision["commit"]
        seen.add(parent)
    require(parent == expected_source and chain[-1]["tree"] == source["tree"]
            and chain[-1]["parents"] == source["parents"] and current == entries,
            "Source DAG does not terminate at the exact reviewed source")
    source_delta = difference(baseline, entries)
    require(source_delta == review["source_delta"], "Reviewed complete source delta changed")
    controls = inputs["controls"]
    require(set(controls) == set(CONTROLS), "Exactly three original controls required")
    for path in CONTROLS:
        require(blob(controls[path].encode("utf-8")) == OLD_BLOBS[path]
                == baseline[path] == entries[path], "Original control bytes changed: " + path)
    require(baseline[DRIVER_PATH] == OLD_DRIVER_BLOB
            and entries[DRIVER_PATH] == CURRENT_DRIVER_BLOB,
            "The reviewed driver preimage/postimage changed")
    require(type(inputs["driver_postimage"]) is str, "Raw current driver text required")
    driver_raw = inputs["driver_postimage"].encode("utf-8")
    historical_driver = historical_driver_bytes(driver_raw)
    driver_change = {
        "path": DRIVER_PATH, "before": OLD_DRIVER_BLOB, "after": CURRENT_DRIVER_BLOB,
        "before_bytes": len(historical_driver), "after_bytes": len(driver_raw),
        "before_sha256": sha(historical_driver), "after_sha256": sha(driver_raw),
        "inverse": "EXACT_SEVEN_RUNXFAIL_AND_EIGHT_SESSION_HOOK_LINES_ONLY",
    }
    require(review["driver_change"] == driver_change, "Reviewed driver inverse changed")
    require(literal(controls[RUNNER], "DRIVER_BLOB") == OLD_DRIVER_BLOB,
            "Original runner driver binding changed")
    old_binding = controls[BINDING]
    require(old_binding.startswith(BODY_PREFIX) and old_binding.endswith(BODY_SUFFIX), "Binder envelope changed")
    old_body = old_binding[len(BODY_PREFIX):-len(BODY_SUFFIX)]
    old_config = literal(old_body, "CONFIG")
    require(old_config["source_commit"] == OLD_SOURCE and old_config["checkout_depth"] == 20,
            "Original binder does not match the admitted owner")
    require(old_config["source_pin_count"] == 2618 and old_config["cohort_cases"] == 3441,
            "Original pins/cohort changed")
    require(literal(controls[RUNNER], "PRODUCT") == OLD_SOURCE
            and literal(controls[RUNNER], "PRODUCT_TREE") == old_config["source_tree"],
            "Original runner identities changed")
    original_modules = literal(controls[RUNNER], "MODULES")
    require(len(original_modules) == 69, "Original focused module set changed")
    modules = {p: entries["carr-library/" + p] for p in original_modules}
    module_delta = difference(original_modules, modules)
    require(module_delta == review["focused_module_delta"], "Focused module postimages not reviewed")
    require(review["focused_case_policy"] == "RETAIN_ALL_ORIGINAL_3441_IDS_PLUS_EXACT_REVIEWED_ADDITIONS",
            "Focused current-case policy changed")
    require(literal(controls[RUNNER], "EXPECTED_COHORT_CASES") == 3441,
            "Original focused case requirement changed")
    extension, collection = reviewed_collection(inputs, review, source, modules, controls[RUNNER])
    ordinary_additions = review["ordinary_additions"]
    require(ordinary_additions == EXPECTED_ORDINARY_ADDITIONS,
            "Only the explicitly reviewed source and installed appends are admitted")
    for mode in ("source", "installed"):
        for row in ordinary_additions[mode]:
            require(entries["carr-library/" + row["module"]] == row["blob"],
                    "Ordinary module postimage changed")
    prefixes = ("carr-library/src/carr_library/", "carr-library/bootstrap/")
    old_production = {p: baseline[p] for p in baseline if p.startswith(prefixes)}
    production = {p: entries[p] for p in entries if p.startswith(prefixes)}
    require(set(production) == set(old_production) and len(production) == 566
            and sum(p.endswith(".py") for p in production) == 491,
            "Production path inventory requires a separately reviewed successor")
    production_delta = difference(old_production, production)
    require(production_delta == review["production_delta"], "Production delta is not the reviewed delta")
    raw_postimages = inputs["changed_production_files"]
    require(set(raw_postimages) == set(production_delta), "Exact raw production postimages required")
    postimages = {}
    for path, value in raw_postimages.items():
        require(value["blob"] == production[path], "Raw production file names another blob")
        if value["encoding"] == "utf-8":
            raw = value["content"].encode("utf-8")
        else:
            require(value["encoding"] == "base64", "Unsupported production input encoding")
            raw = base64.b64decode(value["content"], validate=True)
        require(blob(raw) == production[path] and len(raw) <= 2 * 1024 * 1024,
                "Raw production postimage failed its Git identity")
        postimages[path] = {"blob": production[path], "bytes": len(raw), "sha256": sha(raw)}
    require(postimages == review["production_postimages"], "Reviewed raw production descriptors changed")
    pins, old_pins = source_pins(entries), source_pins(baseline)
    require(len(old_pins) == 2618 and set(old_pins) <= set(pins), "Original source pin inventory changed")
    pin_delta = difference(old_pins, pins)
    require(not set(pin_delta) & set(CONTROLS), "Source contains changed owner control pins")
    depth = 20 + len(checked_chain) + 1
    require(review["checkout_depth"] == depth, "Finite reviewed history depth changed")
    config = {
        "schema": "resonance.finite-reviewed-source-successor-controls/1",
        "previous_owner": inputs["previous_owner"], "source": source,
        "source_chain": checked_chain, "source_delta": source_delta,
        "historical_source": OLD_SOURCE, "historical_source_tree": old_config["source_tree"],
        "baseline_file_count": len(baseline), "source_file_count": len(entries),
        "baseline_pin_count": len(old_pins), "source_pin_count": len(pins),
        "checkout_depth": depth, "old_control_blobs": OLD_BLOBS,
        "old_control_sha256": {p: sha(controls[p].encode("utf-8")) for p in CONTROLS},
        "baseline_map_sha256": canonical_digest([[p, baseline[p]] for p in sorted(baseline)]),
        "source_map_sha256": canonical_digest([[p, entries[p]] for p in sorted(entries)]),
        "noncontrol_source_map_sha256": canonical_digest(
            [[p, entries[p]] for p in sorted(entries) if p not in CONTROLS]),
        "source_pins_without_controls_sha256": canonical_digest(
            [[p, pins[p]] for p in sorted(pins) if p not in CONTROLS]),
        "source_pin_delta": pin_delta,
        "historical_focused_modules": original_modules, "focused_modules": modules,
        "focused_module_delta": module_delta, "production_delta": production_delta,
        "production_postimages": postimages, "review_manifest_sha256": canonical_digest(review),
        "focused_case_extension": extension, "ordinary_additions": ordinary_additions,
        "focused_collection": collection, "driver_change": driver_change,
    }
    workflow = transform_current_workflow(controls[WORKFLOW], depth, extension, ordinary_additions)
    require(transform_current_workflow(workflow, depth, extension, ordinary_additions, reverse=True)
            == controls[WORKFLOW], "Workflow inverse is not byte-exact")
    allocation = {}
    for mode in ("source", "installed"):
        old_selection = ordinary_selection(controls[WORKFLOW], mode)[2]
        new_selection = ordinary_selection(workflow, mode)[2]
        allocation[mode] = {
            "previous_count": len(old_selection), "current_count": len(new_selection),
            "previous_selector_sha256": canonical_digest(old_selection),
            "current_selector_sha256": canonical_digest(new_selection),
        }
    require(allocation == review["ordinary_allocation"], "Reviewed exact ordinary allocation changed")
    config["ordinary_allocation"] = allocation
    body = BODY.replace("@CONFIG@", repr(json.dumps(config, separators=(",", ":"), ensure_ascii=True)))
    require("@CONFIG@" not in body, "Unbound configuration")
    compile(body, BINDING + ":embedded-python", "exec", dont_inherit=True)
    runner = replace_literal(controls[RUNNER], "PRODUCT", source["commit"])
    runner = replace_literal(runner, "PRODUCT_TREE", source["tree"])
    runner = replace_literal(runner, "DRIVER_BLOB", CURRENT_DRIVER_BLOB)
    runner = replace_json_literal(runner, "MODULES", modules)
    runner = extend_runner_cases(runner, extension)
    restored = extend_runner_cases(runner, extension, reverse=True)
    restored = replace_literal(restored, "PRODUCT", OLD_SOURCE)
    restored = replace_literal(restored, "PRODUCT_TREE", old_config["source_tree"])
    restored = replace_literal(restored, "DRIVER_BLOB", OLD_DRIVER_BLOB)
    restored = replace_json_literal(restored, "MODULES", original_modules)
    require(restored == controls[RUNNER], "Runner inverse is not byte-exact")
    require(sum(line.startswith("      - ") for line in workflow.splitlines()) == 23,
            "Owner step selection changed")
    compile(runner, RUNNER, "exec", dont_inherit=True)
    generated = {BINDING: BODY_PREFIX + body + BODY_SUFFIX, RUNNER: runner, WORKFLOW: workflow}
    require(not output.exists(), "Use a new output directory")
    for name, text in generated.items():
        path = output / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
    report = {
        "schema": "resonance.finite-reviewed-source-successor-preparation/1",
        "status": "GENERATED_NOT_PUBLISHED_NOT_EXECUTED", "source": source,
        "previous_owner": inputs["previous_owner"], "source_chain": checked_chain,
        "source_delta": source_delta, "checkout_depth": depth,
        "controls": {name: {"path": str(output / name), "blob": blob(text.encode("utf-8")),
                           "sha256": sha(text.encode("utf-8")), "bytes": len(text.encode("utf-8"))}
                     for name, text in generated.items()},
        "review_manifest_sha256": canonical_digest(review),
        "runner_inverse": "EXACT_IDENTITIES_NAMED_PINS_AND_ADDITIVE_CASE_LAYER_ONLY",
        "workflow_inverse": "EXACT_DEPTH_CURRENT_COUNTS_AND_NAMED_PER_MODE_APPENDS_ONLY", "owner_steps": 23,
        "focused_modules": 69, "focused_cases": extension["current_cases"], "focused_module_delta": module_delta,
        "focused_case_identity": "EXACT_CURRENT_3566_AND_RETAINED_3441_REQUIRED_NOT_EXECUTED",
        "focused_case_extension": extension,
        "focused_collection": collection,
        "ordinary_additions": ordinary_additions, "ordinary_allocation": allocation,
        "production_files": 566, "production_python_files": 491, "installed_python_files": 489,
        "production_delta": production_delta, "source_pins": len(pins), "driver_change": driver_change,
        "historical_binder": "EXECUTED_UNCHANGED_IN_REAL_DETACHED_WORKTREE_AT_RUNTIME",
        "current_execution": "NOT_RUN", "owner_ref_advanced": False,
    }
    (output / "preparation-receipt.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (output / "binding-config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--expected-source", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raw, reviewed_raw = args.inputs.read_bytes(), args.review.read_bytes()
    require(len(raw) < 8 * 1024 * 1024 and len(reviewed_raw) < 2 * 1024 * 1024,
            "Source/review packet too large")
    report = generate(json.loads(raw), json.loads(reviewed_raw), args.expected_source, args.output)
    print(json.dumps({key: value for key, value in report.items()
                      if key not in ("source_chain", "source_delta")}, indent=2))


if __name__ == "__main__":
    main()
