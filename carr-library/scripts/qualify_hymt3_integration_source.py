"""Require both complete Hy3 integration helper modules without building or running a model."""
from __future__ import annotations

import argparse
import ast
import base64
from contextlib import contextmanager
from hashlib import sha1, sha256
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import sys
import types
from time import monotonic_ns
from uuid import uuid4
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "tests/hymt3_integration_source_cases.json"
MANIFEST_BLOB = "88a3044041c5f5d09a101a076e356a5c84345c47"
PROBE_BLOB = "fc6e73e7490e7df45b406bbcca74f3dac52eb76e"
SOURCE_BRANCH = "verification/hymt3-installed-final-ui-source-copies-20261205"
NATIVE_BRANCH = "verification/hymt3-installed-final-ui-native-20261205"
TOTAL_SECONDS = 1800
MAX_FRAME = 16384
CHUNK = 6144
MAX_ORIGINALS = 32 * 1024**2
SOURCE_LABELS = ("carrier", "qualifier")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def retain(first, later, label):
    if first is None:
        return later
    if first is not later:
        first.add_note(label + ": " + type(later).__name__ + ": " + str(later))
    return first


def blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def bootstrap_read(path, maximum):
    path = Path(path)
    require(path.is_absolute() and path.resolve(strict=True) == path,
            "The source bootstrap must use an existing canonical path.")
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and not getattr(before, "st_file_attributes", 0) & 0x400
            and 0 <= before.st_size <= maximum, "The source bootstrap file is not admitted.")
    first, opened, raw = None, None, None
    try:
        opened = path.open("rb")
        info = os.fstat(opened.fileno())
        require((info.st_dev, info.st_ino, info.st_size) == (before.st_dev, before.st_ino, before.st_size),
                "The source bootstrap identity changed during open.")
        raw = opened.read(maximum + 1)
        after = path.lstat()
        require(len(raw) == before.st_size and
                (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) ==
                (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns),
                "The source bootstrap original changed.")
    except BaseException as error:
        first = error
    finally:
        if opened is not None:
            try:
                opened.close()
            except BaseException as error:
                first = retain(first, error, "Source bootstrap close")
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    return raw


@contextmanager
def probe_scope():
    path = ROOT / "scripts/qualify_hymt3_product_integration.py"
    raw = bootstrap_read(path, 512 * 1024)
    require(blob(raw) == PROBE_BLOB, "The complete reviewed helper source changed.")
    name = "_hy3_source60_" + uuid4().hex
    require(name not in sys.modules, "The helper namespace is already owned.")
    module, first = types.ModuleType(name), None
    module.__file__, module.__package__ = str(path), ""
    sys.modules[name] = module
    try:
        exec(compile(raw, str(path), "exec"), module.__dict__)
        yield module
    except BaseException as error:
        first = error
    finally:
        try:
            require(bootstrap_read(path, 512 * 1024) == raw, "The complete helper source changed after the gate.")
        except BaseException as error:
            first = retain(first, error, "Final source helper bytes")
        try:
            require(sys.modules.get(name) is module, "The owned source helper module was replaced.")
            del sys.modules[name]
        except BaseException as error:
            first = retain(first, error, "Source helper namespace close")
    if first is not None:
        raise first.with_traceback(first.__traceback__)


def runtime(probe, manifest):
    require(platform.python_implementation() == "CPython" and platform.python_version() == "3.11.18"
            and sys.maxsize > 2**32 and sys.flags.isolated == 1 and sys.flags.utf8_mode == 1
            and sys.dont_write_bytecode is True, "Require the exact isolated CPython3.11.18 source runtime.")
    require(not any(key.upper() in ("PYTHONEXECUTABLE", "__PYVENV_LAUNCHER__") for key in os.environ),
            "A source runtime entry override remains ambient.")
    packages = {}
    for name, version in manifest["dependencies"].items():
        observed = metadata.version(name)
        require(observed == version, "The exact source dependency changed: " + name)
        packages[name] = observed
    paths = {}
    for name, value in (("logical", sys.executable), ("physical", sys._base_executable)):
        path = Path(value).resolve(strict=True)
        paths[name] = dict(path=str(path), **probe.identity(probe.read_original(path, 32 * 1024**2)))
    return dict(implementation=platform.python_implementation(), version=platform.python_version(),
        version_text=sys.version, platform=sys.platform, machine=platform.machine(),
        isolated=sys.flags.isolated, utf8_mode=sys.flags.utf8_mode,
        dont_write_bytecode=sys.dont_write_bytecode, prefix=sys.prefix,
        base_prefix=sys.base_prefix, executables=paths, dependencies=packages)


def inventory(probe, physical_root):
    raw = probe.read_original(MANIFEST, 128 * 1024)
    require(blob(raw) == MANIFEST_BLOB, "The complete source60 manifest changed.")
    manifest = probe.decode(raw)
    require(manifest["schema"] == "carr-hymt3-integration-source-cases/1"
            and manifest["scope"] == "SOURCE60_ONLY_NO_BUILD_INSTALL_MODEL"
            and manifest["total_tests"] == 60
            and manifest["module_counts"] == dict(carrier=38, qualifier=22)
            and manifest["product"]["commit"] == probe.PRODUCT_COMMIT
            and manifest["product"]["tree"] == probe.PRODUCT_TREE
            and manifest["product"]["source_tree"] == probe.SOURCE_TREE,
            "The complete source60 inventory or product authority changed.")
    require([row["name"] for row in manifest["whole_modules"]] == list(SOURCE_LABELS),
            "Require both whole source modules in their fixed order.")
    files = {}
    for row in manifest["source_files"]:
        require(set(row) == {"path", "bytes", "git_blob"} and row["path"] not in files
                and not Path(row["path"]).is_absolute() and ".." not in Path(row["path"]).parts,
                "A fixed source row changed.")
        path = ROOT / row["path"]
        value = probe.read_original(path, row["bytes"])
        require(len(value) == row["bytes"] and blob(value) == row["git_blob"],
                "A complete source or fixture file changed: " + row["path"])
        files[row["path"]] = dict(path=str(path), **probe.identity(value))
    plan_raw = probe.read_original(ROOT / "scripts/hymt3_integration_carrier_inputs.json", 512 * 1024)
    plan = probe.decode(plan_raw)
    require(plan["product"] == manifest["product"] and len(plan["payloads"]) == 591
            and sum(row["required_runtime"] is True for row in plan["payloads"]) == 500,
            "The complete current source payload catalog changed.")
    catalog = []
    for row in plan["payloads"]:
        path = ROOT.parent / row["source_relative"]
        value = probe.read_original(path, row["bytes"])
        require(len(value) == row["bytes"] and blob(value) == row["git_blob"],
                "A fixed product source payload changed.")
        catalog.append(dict(row, path=str(path), sha256=sha256(value).hexdigest()))
    for row in plan["fixed_source_files"]:
        path = ROOT.parent / row["path"]
        value = probe.read_original(path, row["bytes"])
        require(len(value) == row["bytes"] and blob(value) == row["git_blob"],
                "A real carrier source input changed.")
        relative = path.relative_to(ROOT).as_posix()
        files.setdefault(relative, dict(path=str(path), **probe.identity(value)))
    for row in manifest["whole_modules"]:
        path = ROOT / row["path"]
        tree = ast.parse(probe.read_original(path, 128 * 1024), filename=str(path))
        nodes = [row["path"] + "::" + item.name for item in tree.body
                 if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test_")]
        require(nodes == row["node_ids"] and len(nodes) == manifest["module_counts"][row["name"]],
                "The manifest must declare every literal whole-module method.")
        require(row["network"] == ("offline" if row["name"] == "carrier" else "numeric-loopback")
                and row["seconds"] == 600, "Source network policy or module deadline changed.")
    physical = physical_root / manifest["physical"]["path"]
    value = probe.read_original(physical, manifest["physical"]["bytes"])
    require(len(value) == manifest["physical"]["bytes"] and blob(value) == manifest["physical"]["git_blob"],
            "The immutable physical-entry donor changed.")
    files["@physical"] = dict(path=str(physical), **probe.identity(value))
    for key, path, limit in (("@driver", Path(__file__).resolve(strict=True), 128 * 1024),
                             ("@manifest", MANIFEST, 128 * 1024)):
        files[key] = dict(path=str(path), **probe.identity(probe.read_original(path, limit)))
    return manifest, raw, plan, catalog, files


def compile_inputs(probe, catalog, files):
    unique = {row["path"]: row for row in catalog if row["required_runtime"]}
    unique.update({row["path"]: row for row in files.values() if row["path"].endswith(".py")})
    result = []
    for path, row in sorted(unique.items()):
        raw = probe.read_original(Path(path), row["bytes"])
        require(blob(raw) == row["git_blob"] and sha256(raw).hexdigest() == row["sha256"],
                "An actual compilation input changed.")
        compile(raw, path, "exec", dont_inherit=True)
        result.append(dict(path=path, **probe.identity(raw)))
    require(len(result) == 515, "All 515 exact compilation inputs are required.")
    return result


def command_environment():
    allowed = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP",
               "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "SYSTEMDRIVE",
               "LANG", "LC_ALL", "HOME", "USERPROFILE"}
    env = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONUNBUFFERED="1",
        PYTHONNOUSERSITE="1", PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", HF_HUB_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1", TRANSFORMERS_OFFLINE="1", ORT_DISABLE_TELEMETRY="1",
        DO_NOT_TRACK="1", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0", GIT_NO_REPLACE_OBJECTS="1")
    return env


def git_snapshot(probe, owner, root, role, phase, manifest, environment, git):
    if role == "control":
        revisions = ["HEAD", "HEAD^{tree}", "HEAD:carr-library/src", "HEAD:carr-library/bootstrap",
            "HEAD:carr-library/scripts/ci_check.py",
            "HEAD:carr-library/scripts/qualify_hymt3_integration_source.py",
            "HEAD:carr-library/tests/hymt3_integration_source_cases.json"]
    else:
        revisions = ["HEAD", "HEAD^{tree}", "HEAD:" + manifest["physical"]["path"]]
    record = owner(role + "-" + phase, [git, "--no-replace-objects", "rev-parse", *revisions],
                   cwd=root, environment=environment, timeout=30)
    raw = probe.owned_stream_original(record, "stdout")
    require(probe.owned_stream_original(record, "stderr") == b"", "Unexpected Git identity stderr.")
    values = raw.decode("ascii").splitlines()
    require(len(values) == len(revisions) and all(re.fullmatch("[0-9a-f]{40}", x) for x in values),
            "The exact checkout identity response changed.")
    if role == "control":
        own = probe.read_original(Path(__file__).resolve(strict=True), 128 * 1024)
        require(values[0] == os.environ["GITHUB_SHA"]
                and values[2:] == [manifest["product"]["source_tree"], manifest["product"]["bootstrap_tree"],
                    manifest["product"]["ci_check_blob"], blob(own), MANIFEST_BLOB],
                "The actual control or compiled product trees do not match their fixed authorities.")
    else:
        require(values == [manifest["physical"]["commit"], manifest["physical"]["tree"],
                           manifest["physical"]["git_blob"]], "The actual donor checkout changed.")
    dirty = owner(role + "-clean-" + phase,
        [git, "--no-replace-objects", "status", "--porcelain=v1", "--untracked-files=all",
         "--ignored=matching"], cwd=root, environment=environment, timeout=30)
    require(probe.owned_stream_original(dirty, "stdout") == b""
            and probe.owned_stream_original(dirty, "stderr") == b"",
            "A checkout contains modified, extra or ignored source files.")
    return dict(revisions=dict(zip(revisions, values)), clean=True)


CHILD_PREFIX = r'''
import json, os, stat, sys
from pathlib import Path
from hashlib import sha1, sha256
from uuid import uuid4

def gate_require(value, message):
    if not value:
        raise ValueError(message)

def gate_read(path, maximum):
    gate_require(path.is_absolute() and path.resolve(strict=True) == path,
                 "The child helper must have one canonical source path.")
    before = path.lstat()
    gate_require(stat.S_ISREG(before.st_mode)
        and not getattr(before, "st_file_attributes", 0) & 0x400
        and 0 <= before.st_size <= maximum, "The child helper original exceeds its bound.")
    first, stream, raw = None, None, None
    try:
        stream = path.open("rb")
        opened = os.fstat(stream.fileno())
        gate_require((before.st_dev, before.st_ino, before.st_size) ==
                     (opened.st_dev, opened.st_ino, opened.st_size),
                     "The child helper changed during bounded open.")
        raw = stream.read(maximum + 1)
        after = path.lstat()
        gate_require(len(raw) == before.st_size and
                     (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
                     (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
                     "The actual child helper original changed during read.")
    except BaseException as error:
        first = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                if first is None:
                    first = error
                else:
                    first.add_note("Child helper reader close: " + type(error).__name__ + ": " + str(error))
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    return raw

gate_require(len(sys.argv) >= 4, "The full source child has no exact source root.")
source_root = Path(sys.argv[3]).resolve(strict=True)
gate_require(Path.cwd().resolve(strict=True) == source_root,
             "The full source child is not in its fixed source root.")
helper_path = source_root / "scripts/qualify_hymt3_product_integration.py"
helper_raw = gate_read(helper_path, 512 * 1024)
helper_blob = sha1(b"blob " + str(len(helper_raw)).encode("ascii") + b"\0" + helper_raw).hexdigest()
gate_require(helper_blob == EXPECTED_HELPER_BLOB,
             "The exact source helper changed before the child.")
helper = dict(__name__="_hy3_source_observer_" + uuid4().hex,
              __file__=str(helper_path), __package__="")
# Execute only the bytes just boundedly read and hash-admitted; no second path open.
exec(compile(helper_raw, str(helper_path), "exec", dont_inherit=True), helper)
contract_path = Path(os.environ["HY3_SOURCE_CONTRACT"]).resolve(strict=True)
contract_raw = helper["read_original"](contract_path, 1024 * 1024)
gate_require(sha256(contract_raw).hexdigest() == os.environ["HY3_SOURCE_CONTRACT_SHA256"],
             "The actual source contract changed before execution.")
contract = helper["decode"](contract_raw)
gate_require(contract["source_root"] == str(source_root)
             and contract["helper_blob"] == EXPECTED_HELPER_BLOB,
             "The exact complete source contract authority changed.")
sys.path[:0] = [str(source_root / "src"), str(source_root)]
import carr_library, bootstrap
origins_before = helper["collect_product_origins"](contract["catalog"])
REQUIRE_ALL_COLLECTED = True
'''

CHILD_SUFFIX = r'''
# The original product policy has already finished every traceback observer,
# restored pytest's fatal-handler adapter and checked every selected lifecycle.
first = None
if status != pytest.ExitCode.OK or policy.seen:
    first = RuntimeError("The actual whole source module did not pass its original policy.")
receipt = dict(schema="carr-hymt3-source-whole-module/1", module=contract["module"],
    source_root=str(source_root), contract=helper["identity"](contract_raw),
    selected=list(policy.selected.elements()),
    passed_phases=[dict(node_id=node, phase=phase, count=count)
                   for (node, phase), count in policy.completed.items()],
    original_pytest_exit=int(status), original_policy_refused=bool(policy.seen),
    runtime=dict(version=sys.version, executable=sys.executable,
                 base_executable=sys._base_executable, prefix=sys.prefix,
                 isolated=sys.flags.isolated, utf8_mode=sys.flags.utf8_mode),
    status="FAIL", origins_before=origins_before, origins=None, error=None)
try:
    expected = contract["node_ids"]
    helper["require"](receipt["selected"] == expected and len(expected) == contract["count"],
        "The actual ordered collection differs from the complete literal inventory.")
    helper["require"](policy.completed == Counter((node, phase) for node in expected
        for phase in ("setup", "call", "teardown")),
        "Every literal test requires exactly one actual passing setup, call and teardown.")
    receipt["origins"] = helper["collect_product_origins"](contract["catalog"])
    helper["require"](helper["read_original"](contract_path, 1024 * 1024) == contract_raw
        and helper["read_original"](helper_path, 512 * 1024) == helper_raw,
        "The child source or exact selection contract changed after execution.")
except BaseException as error:
    first = helper["keep"](first, error, "Complete source child readmission")
receipt["status"] = "PASS" if first is None else "FAIL"
receipt["error"] = None if first is None else dict(type=type(first).__name__, message=str(first),
    notes=list(getattr(first, "__notes__", ())))
try:
    helper["write_new"](Path(contract["receipt"]), helper["packed"](receipt))
except BaseException as error:
    first = helper["keep"](first, error, "Actual whole-module receipt retention")
if first is not None:
    status = pytest.ExitCode.TESTS_FAILED
    print("FAIL: complete integration source receipt: " + type(first).__name__ + ": " + str(first), flush=True)
'''


def child_program(probe, ci):
    original = ci.PYTEST_CHILD
    needle = "raise SystemExit(status)\n"
    require(original.count(needle) == 1 and ci.SUITE_TIMEOUT_SECONDS == 600
            and ci.PROCESS_LOG_LIMIT_BYTES == 16 * 1024**2,
            "The reviewed product's complete pytest policy changed.")
    # Preserve all existing product policy/observer bytes, adding only exact
    # whole-module collection/origin receipt observation before its final exit.
    source = ("EXPECTED_HELPER_BLOB = " + repr(PROBE_BLOB) + "\n" + CHILD_PREFIX
              + original.replace(needle, CHILD_SUFFIX + "\n" + needle))
    compile(source, "<complete-hy3-source-child>", "exec", dont_inherit=True)
    return source.encode("utf-8")


def require_junit(raw, nodes):
    root = ET.fromstring(raw)
    suites = [root] if root.tag == "testsuite" else list(root) if root.tag == "testsuites" else []
    require(suites and all(row.tag == "testsuite" for row in suites), "The complete JUnit original is absent.")
    selected = []
    for suite in suites:
        require(all(int(suite.attrib[key]) == 0 for key in ("failures", "errors", "skipped"))
                and not any(row.tag in ("failure", "error", "skipped") for row in suite.iter()),
                "A complete source module failed or skipped an actual JUnit phase.")
        cases = suite.findall("testcase")
        require(len(cases) == int(suite.attrib["tests"])
                and len(list(suite.iter("testcase"))) == len(cases)
                and len(list(suite.iter("testsuite"))) == 1, "The whole JUnit inventory changed.")
        selected.extend(row.attrib["name"] for row in cases)
    require(selected == [node.split("::", 1)[1] for node in nodes],
            "Every complete literal method must appear in the actual JUnit original.")


def run_group(probe, owner, ci, public, work, row, catalog, physical, environment):
    name, first = row["name"], None
    receipt, junit = work / (name + ".receipt.json"), work / (name + ".junit.xml")
    contract = dict(module=row["path"], source_root=str(ROOT), node_ids=row["node_ids"],
        count=len(row["node_ids"]), helper_blob=PROBE_BLOB, catalog=catalog,
        receipt=str(receipt), network=row["network"])
    raw = probe.packed(contract, 1024 * 1024)
    contract_path, child = work / (name + ".contract.json"), work / (name + ".child.py")
    probe.write_new(contract_path, raw)
    probe.write_new(child, child_program(probe, ci))
    env = dict(environment, HY3_SOURCE_CONTRACT=str(contract_path),
        HY3_SOURCE_CONTRACT_SHA256=sha256(raw).hexdigest(),
        HY3_PHYSICAL_DONOR=str(physical), HYMT3_PRODUCT_PROJECT=str(ROOT))
    # Keep the exact logical venv entry: resolving its POSIX symlink selects the
    # base interpreter and silently loses this gate's pinned source dependencies.
    command = [sys.executable, "-I", "-B", "-X", "utf8", str(child),
        row["network"], "source", str(ROOT), "-o", "addopts=", "-o", "xfail_strict=true",
        "-o", "faulthandler_timeout=120", "-o", "cache_dir=" + str(work / (name + ".cache")),
        "-vv", "--durations=5", "--junitxml", str(junit), "--basetemp", str(work / (name + ".pytest")),
        "--", str(ROOT / row["path"])]
    result = dict(module=row["path"], count=len(row["node_ids"]), network=row["network"],
                  status="FAIL", receipt=None, command=None, error=None)
    try:
        result["command"] = owner("source-" + name, command, cwd=ROOT, environment=env, timeout=600)
    except BaseException as error:
        first = error
        result["command"] = owner.records.get("source-" + name)
    try:
        record = result["command"]
        require(type(record) is dict and record["owned_family_settled"] is True,
                "The exact source child family is not positively settled.")
        for kind in ("stdout", "stderr"):
            public.add(name + "." + kind + ".log", probe.owned_stream_original(record, kind),
                maximum=8 * 1024**2, origin="ACTUAL_WHOLE_MODULE_STREAM")
        for label, path, maximum in (("receipt.json", receipt, 2 * 1024**2),
                                    ("junit.txt", junit, 2 * 1024**2)):
            public.original(name + "." + label, path, maximum)
        raw_receipt = probe.read_original(receipt, 2 * 1024**2)
        value = probe.decode(raw_receipt)
        expected_phases = [dict(node_id=node, phase=phase, count=1)
                           for node in row["node_ids"] for phase in ("setup", "call", "teardown")]
        require(value["schema"] == "carr-hymt3-source-whole-module/1"
                and value["status"] == "PASS" and value["module"] == row["path"]
                and value["contract"] == probe.identity(raw)
                and value["selected"] == row["node_ids"] and value["passed_phases"] == expected_phases
                and value["original_pytest_exit"] == 0 and value["original_policy_refused"] is False
                and value["error"] is None, "The complete actual source lifecycle did not pass.")
        require(value["runtime"] == dict(version=sys.version, executable=sys.executable,
                    base_executable=sys._base_executable, prefix=sys.prefix,
                    isolated=sys.flags.isolated, utf8_mode=sys.flags.utf8_mode),
                "The actual source child escaped its exact parent interpreter or virtual environment.")
        origin_files, origin_namespaces = probe.origin_catalog(catalog)
        probe.require_origin_rows(value["origins_before"], origin_files, origin_namespaces)
        probe.require_origin_rows(value["origins"], origin_files, origin_namespaces)
        require_junit(probe.read_original(junit, 2 * 1024**2), row["node_ids"])
        require(probe.read_original(contract_path, 1024 * 1024) == raw
                and probe.read_original(child, 128 * 1024) == child_program(probe, ci),
                "The actual source child or complete collection contract changed.")
        result["receipt"] = probe.identity(raw_receipt)
    except BaseException as error:
        first = retain(first, error, "Whole source original admission")
    result["status"] = "PASS" if first is None else "FAIL"
    result["error"] = None if first is None else dict(type=type(first).__name__, message=str(first),
                                                   notes=list(getattr(first, "__notes__", ())))
    return result, first


def emit_originals(probe, public):
    observed = public.verify()
    require(observed["bytes"] <= MAX_ORIGINALS, "The complete source originals exceed 32 MiB.")
    for row in observed["files"]:
        raw = probe.read_original(public.root / row["path"], row["maximum"])
        chunks = (len(raw) + CHUNK - 1) // CHUNK
        value = dict(schema="carr-hymt3-source-original/1", path=row["path"],
                     bytes=len(raw), sha256=sha256(raw).hexdigest(), git_blob=blob(raw), chunks=chunks)
        frame = b"HY3_SOURCE_ORIGINAL " + probe.packed(value, MAX_FRAME - 64)
        require(len(frame) <= MAX_FRAME and sys.stdout.buffer.write(frame) == len(frame),
                "The complete source original header write failed.")
        for index in range(chunks):
            value = dict(schema="carr-hymt3-source-original-chunk/1", path=row["path"], index=index,
                chunks=chunks, offset=index * CHUNK,
                base64=base64.b64encode(raw[index * CHUNK:(index + 1) * CHUNK]).decode("ascii"))
            frame = b"HY3_SOURCE_CHUNK " + probe.packed(value, MAX_FRAME - 64)
            require(len(frame) <= MAX_FRAME and sys.stdout.buffer.write(frame) == len(frame),
                    "The complete source original chunk write failed.")
    sys.stdout.buffer.flush()
    return observed


def qualify(physical_root, output_root):
    first, terminal = None, None
    with probe_scope() as probe:
        physical_root = physical_root.resolve(strict=True)
        probe.plain(physical_root, directory=True)
        runner = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
        output_root = output_root.absolute()
        require(not output_root.exists() and output_root.parent.resolve(strict=True) == runner
                and not output_root.is_relative_to(ROOT.parent)
                and not output_root.is_relative_to(physical_root),
                "Use a fresh separate fixed runner-temporary source directory.")
        output_root.mkdir()
        output_root = output_root.resolve(strict=True)
        work, text_root = output_root / "private-fixtures", output_root / "text-originals"
        work.mkdir()
        text_root.mkdir()
        public = probe.TextInventory(text_root)
        start = monotonic_ns()
        window = probe.Window(start, start + TOTAL_SECONDS * 10**9)
        manifest, raw_manifest, plan, catalog, files = inventory(probe, physical_root)
        before_runtime = runtime(probe, manifest)
        require(os.environ.get("GITHUB_REPOSITORY") == "Oleksii-debug/AudioTacticalFPS"
                and os.environ.get("GITHUB_EVENT_NAME") == "push"
                and os.environ.get("GITHUB_REF") in ("refs/heads/" + SOURCE_BRANCH, "refs/heads/" + NATIVE_BRANCH)
                and re.fullmatch("[0-9a-f]{40}", os.environ.get("GITHUB_SHA", ""))
                and re.fullmatch("[1-9][0-9]*", os.environ.get("GITHUB_RUN_ID", ""))
                and re.fullmatch("[1-9][0-9]*", os.environ.get("GITHUB_RUN_ATTEMPT", "")),
                "Only the two exact reviewed public push entrances are admitted.")
        environment = command_environment()
        git = str(Path(shutil.which("git") or "").resolve(strict=True))
        probe.plain(Path(git))
        limits = {role + middle + phase: 30 for role in ("control", "physical")
                  for middle in ("-", "-clean-") for phase in ("before", "after")}
        limits.update({"source-carrier": 600, "source-qualifier": 600})
        owner, groups, before, after, compiled = None, [], None, None, []
        try:
            with probe.pinned_module(ROOT / "scripts/ci_check.py", manifest["product"]["ci_check_blob"]) as ci:
                with probe.current_source_capture(ROOT, plan, window) as capture:
                    from carr_library.audio.jobs import verified_reader
                    with probe.held_inputs(list(files.values()), verified_reader, window.check):
                        owner = probe.OwnedCommands(work / "owners", capture, window, limits)
                        before = {role: git_snapshot(probe, owner, root, role, "before", manifest, environment, git)
                                  for role, root in (("control", ROOT.parent), ("physical", physical_root))}
                        compiled = compile_inputs(probe, catalog, files)
                        public.json("inputs.before.json", dict(runtime=before_runtime, checkouts=before,
                            files=files, complete_payloads=catalog, compiled=compiled))
                        public.add("source-cases.json", raw_manifest, origin="EXACT_SOURCE60_MANIFEST")
                        physical = physical_root / manifest["physical"]["path"]
                        for row in manifest["whole_modules"]:
                            outcome, error = run_group(probe, owner, ci, public, work, row, catalog, physical, environment)
                            groups.append(outcome)
                            if error is not None:
                                first = retain(first, error, "Whole " + row["name"] + " source module")
                            require(outcome["command"] is not None
                                    and outcome["command"]["owned_family_settled"] is True,
                                    "Unsettled source ownership forbids a subsequent module.")
                            window.check()
                        after = {role: git_snapshot(probe, owner, root, role, "after", manifest, environment, git)
                                 for role, root in (("control", ROOT.parent), ("physical", physical_root))}
                        current_manifest, current_raw, current_plan, current_catalog, current_files = inventory(probe, physical_root)
                        require(current_manifest == manifest and current_raw == raw_manifest
                                and current_plan == plan and current_catalog == catalog and current_files == files
                                and after == before and runtime(probe, manifest) == before_runtime,
                                "The complete source/runtime/checkout originals changed during execution.")
                        public.json("inputs.after.json", dict(runtime=before_runtime, checkouts=after,
                            files=current_files, complete_payloads=current_catalog,
                            compiled=compile_inputs(probe, current_catalog, current_files)))
        except BaseException as error:
            first = retain(first, error, "Complete source gate ownership")
        try:
            require(len(groups) == 2 and all(row["status"] == "PASS" for row in groups)
                    and sum(row["count"] for row in groups) == 60 and before == after and before is not None,
                    "All 60 actual methods and both immutable before/after identities are required.")
            window.check()
        except BaseException as error:
            first = retain(first, error, "Complete source gate acceptance")
        if owner is not None:
            for label in limits:
                for suffix in ("request.json", "owner.json"):
                    path = owner.directory / (label + "." + suffix)
                    try:
                        if path.exists():
                            public.original("owners/" + label + "." + suffix, path, 2 * 1024**2)
                    except BaseException as error:
                        first = retain(first, error, "Exact source owner original")
        record = dict(schema="carr-hymt3-source60/1",
            status="SOURCE60_COMPLETE_PENDING_RETENTION" if first is None else "FAIL",
            scope=manifest["scope"], control_commit=os.environ["GITHUB_SHA"],
            run_id=int(os.environ["GITHUB_RUN_ID"]), run_attempt=int(os.environ["GITHUB_RUN_ATTEMPT"]),
            product=manifest["product"], manifest=probe.identity(raw_manifest),
            declared_total=60, admitted_total=sum(row["count"] for row in groups if row["status"] == "PASS"), groups=groups,
            whole_modules=2, compiled_count=len(compiled), runtime=before_runtime,
            checkouts_before=before, checkouts_after=after, commands={} if owner is None else owner.records,
            application_build="NOT_RUN", application_install="NOT_RUN", model_acquisition="NOT_RUN",
            native_inference="NOT_RUN", complete_product_acceptance="UNBOUND_SEPARATE_FULL380",
            error=None if first is None else dict(type=type(first).__name__, message=str(first),
                                                notes=list(getattr(first, "__notes__", ()))))
        try:
            public.json("final.json", record)
            observed = public.verify()
            require(observed["bytes"] <= MAX_ORIGINALS, "The exact source originals exceed their bound.")
            probe.github_output("text_artifact", "true")
            emit_originals(probe, public)
            if first is None:
                window.check()
                terminal = dict(schema="carr-hymt3-source60-terminal/1", status="PASS",
                    control_commit=os.environ["GITHUB_SHA"], actual_tests=60, whole_modules=2,
                    final=probe.identity(probe.read_original(text_root / "final.json", 2 * 1024**2)),
                    original_files=len(observed["files"]), original_bytes=observed["bytes"], clock=window.receipt())
        except BaseException as error:
            first = retain(first, error, "Complete source original transport")
        if first is not None:
            raise first.with_traceback(first.__traceback__)
    # The pinned helper namespace/source close is part of source success.
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    require(terminal is not None and monotonic_ns() < start + TOTAL_SECONDS * 10**9,
            "Source final retention exceeded the original 1800-second gate.")
    return terminal


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--physical-root", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args(argv)
    value = qualify(args.physical_root, args.output_root)
    raw = (json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True,
                      separators=(",", ":")) + "\n").encode("ascii")
    require(len(raw) <= MAX_FRAME and sys.stdout.buffer.write(b"HY3_SOURCE_TERMINAL " + raw) == len(raw) + 20,
            "The final source terminal write failed.")
    sys.stdout.buffer.flush()
    require(monotonic_ns() < value["clock"]["deadline_ns"],
            "The final source terminal retention exceeded its original deadline.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as error:
        sys.stderr.write("HY3_SOURCE60_FAILED: " + type(error).__name__ + ": " + str(error) + "\n")
        raise SystemExit(1)
