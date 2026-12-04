"""Run only both complete startup-ownership modules through the original source CI owner."""
from __future__ import annotations
import argparse
import ast
import base64
from collections import Counter
from contextlib import contextmanager
from hashlib import sha1, sha256
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys
import time
import types
from uuid import uuid4
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve(strict=True).parents[1]
SCOPE = "STARTUP_OWNERSHIP53_ONLY_NOT_FULL332"
MANIFEST_RELATIVE = "tests/startup_ownership_source_cases.json"
SCRIPT_RELATIVE = "scripts/qualify_startup_ownership_source.py"
WORKFLOW_RELATIVE = ".github/workflows/startup-ownership-source.yml"
MANIFEST_BLOB = "fe73ac03ef34f02d45064874e32b6f812362f256"
CI_BLOB = "67fe07711fbac9685945ef806ec3abab2b3bad39"
MAX_FILE = 2 * 1024**2
MAX_LOG = 16 * 1024**2
MAX_TOTAL = 64 * 1024**2
MAX_FRAME = 16384
CHUNK = 6144

def require(value, message):
    if not value:
        raise ValueError(message)

def retain(first, later, label):
    if first is None:
        return later
    if later is not first:
        try:
            first.add_note(label + ": " + type(later).__name__)
        except BaseException:
            pass
    return first


def blob(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()

def read(path, maximum=MAX_FILE):
    stream, first, raw = None, None, None
    try:
        stream = Path(path).open("rb")
        raw = stream.read(maximum + 1)
        require(len(raw) <= maximum, "The fixed original file bound was exceeded.")
    except BaseException as error:
        first = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                first = retain(first, error, "Original reader close")
    if first is not None:
        raise first
    return raw


def identity(raw):
    return dict(bytes=len(raw), sha256=sha256(raw).hexdigest(), git_blob=blob(raw))


@contextmanager
def module(path, expected):
    path = Path(path).resolve(strict=True)
    raw = read(path)
    require(blob(raw) == expected, "The exact startup source module is required.")
    name = "_startup_ownership_source_" + uuid4().hex
    require(name not in sys.modules, "The private startup module name is occupied.")
    value = types.ModuleType(name)
    value.__file__, value.__package__ = str(path), ""
    first = None
    sys.modules[name] = value
    try:
        exec(compile(raw, str(path), "exec", dont_inherit=True), value.__dict__)
        yield value
    except BaseException as error:
        first = error
    finally:
        try:
            require(sys.modules.get(name) is value, "The private startup module was replaced.")
            del sys.modules[name]
            require(read(path) == raw, "The startup source changed during use.")
        except BaseException as error:
            first = retain(first, error, "Startup module close")
    if first is not None:
        raise first

def environment(project):
    env = dict(os.environ)
    for key in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "CARR_CI_ALLOW_LOOPBACK"):
        env.pop(key, None)
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUTF8"] = "1"
    env["PYTHONPATH"] = os.pathsep.join((str(project / "src"), str(project)))
    env.update(ORT_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_TELEMETRY="1",
               HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", DO_NOT_TRACK="1")
    return env


def git(project, *arguments):
    result = subprocess.run(["git", "--no-replace-objects", "-C", str(project), *arguments],
                            capture_output=True, timeout=15, check=False)
    require(result.returncode == 0 and len(result.stdout) <= 65536 and len(result.stderr) <= 65536,
            "The bounded read-only source identity command failed.")
    return result.stdout.decode("utf-8", errors="strict").strip()

CHECKED = ("src", "bootstrap", "scripts", "tests", "packaging", "pyproject.toml",
           "docs/reference/kx47/studio-fixture")

def clean_source(project):
    git(project, "diff", "--exit-code", "HEAD", "--", *CHECKED)
    require(not git(project, "status", "--porcelain=v1", "--untracked-files=all",
                    "--ignored=matching", "--", *CHECKED),
            "Executable source contains changed, untracked or ignored files.")

def write_original(path, raw):
    require(len(raw) <= MAX_FILE, "The diagnostic JSON original exceeds its bound.")
    stream, first = None, None
    try:
        stream = Path(path).open("xb")
        require(stream.write(raw) == len(raw), "The diagnostic original was not completely written.")
        stream.flush()
        os.fsync(stream.fileno())
    except BaseException as error:
        first = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                first = retain(first, error, "Diagnostic writer close")
    if first is not None:
        raise first
    require(read(path) == raw, "The diagnostic original readback differs.")


def save(path, value):
    raw = (json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")
    write_original(path, raw)


@contextmanager
def relay_files(directory):
    """Retain the exact existing owner's post-settlement relay, without wrapping its APIs."""
    streams, saved, first = [], [], None
    try:
        sys.stdout.flush()
        sys.stderr.flush()
        for descriptor, name in ((1, "stdout.log"), (2, "stderr.log")):
            stream = (directory / name).open("xb")
            streams.append(stream)
            saved.append((descriptor, os.dup(descriptor)))
            os.dup2(stream.fileno(), descriptor)
        yield
    except BaseException as error:
        first = error
    finally:
        for target, previous in reversed(saved):
            try:
                os.dup2(previous, target)
            except BaseException as error:
                first = retain(first, error, "Original relay descriptor restoration")
            try:
                os.close(previous)
            except BaseException as error:
                first = retain(first, error, "Original relay descriptor close")
        for stream in reversed(streams):
            try:
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException as error:
                first = retain(first, error, "Original relay flush")
            try:
                stream.close()
            except BaseException as error:
                first = retain(first, error, "Original relay file close")
    if first is not None:
        raise first


def runtime(manifest):
    require(sys.platform == "linux" and platform.python_implementation() == "CPython"
            and sys.version_info[:3] == (3, 11, 18)
            and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode
            and sys.prefix != sys.base_prefix, "Use the exact isolated Linux CPython 3.11.18 venv.")
    release = read(Path("/etc/os-release"), 65536).decode("utf-8", errors="strict")
    fields = dict(line.split("=", 1) for line in release.splitlines() if "=" in line)
    require(fields.get("ID", "").strip('"') == "ubuntu"
            and fields.get("VERSION_ID", "").strip('"') == "24.04", "Ubuntu 24.04 is required.")
    for name in ("universal-research-library", "carr-library"):
        try:
            metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue
        raise ValueError("The application must not be installed in this source environment.")
    versions = {name: metadata.version(name) for name in manifest["dependencies"]}
    require(versions == manifest["dependencies"], "The exact nine existing source tools changed.")
    return dict(python=sys.version, executable=sys.executable, prefix=sys.prefix,
                base_prefix=sys.base_prefix, isolated=sys.flags.isolated,
                dont_write_bytecode=sys.dont_write_bytecode, utf8_mode=sys.flags.utf8_mode,
                ubuntu_release=identity(release.encode("utf-8")), dependencies=versions,
                application_distribution="ABSENT")


def inventory():
    raw = read(ROOT / MANIFEST_RELATIVE)
    require(blob(raw) == MANIFEST_BLOB, "The exact whole-module case manifest changed.")
    value = json.loads(raw)
    require(value["scope"] == SCOPE and value["total_cases"] == 53 and value["total_methods"] == 21
            and [row["name"] for row in value["whole_modules"]] == ["owned", "startup"]
            and [row["cases"] for row in value["whole_modules"]] == [43, 10]
            and all(row["network"] == "offline" and row["seconds"] == 600
                    for row in value["whole_modules"]), "The fixed source53 scope changed.")
    require(value["policy"]["ci_blob"] == CI_BLOB
            and value["lock"]["git_blob"] == "c9d0b46e18b3b5ceb843992ac3ec8aadc60ed30c",
            "The existing process policy or nine-tool authority changed.")
    return value, raw


def source_identity(project, manifest):
    expected = manifest["product"]
    require(git(project, "rev-parse", "HEAD") == expected["commit"]
            and git(project, "rev-parse", "HEAD^{tree}") == expected["tree"]
            and git(project, "rev-parse", "HEAD:carr-library/src") == expected["source_tree"]
            and git(project, "rev-parse", "HEAD:carr-library/bootstrap") == expected["bootstrap_tree"],
            "The exact source-only product checkout is required.")
    require(git(ROOT, "rev-parse", "HEAD") == os.environ["GITHUB_SHA"]
            and git(ROOT, "rev-parse", "HEAD:carr-library/src") == expected["source_tree"]
            and git(ROOT, "rev-parse", "HEAD:carr-library/bootstrap") == expected["bootstrap_tree"],
            "The actual controller must preserve the same product source.")
    clean_source(project)
    clean_source(ROOT)
    inputs = {}
    for row in manifest["inputs"]:
        raw = read(project / row["path"])
        require(len(raw) == row["bytes"] and blob(raw) == row["git_blob"],
                "A fixed product input changed: " + row["path"])
        inputs["product/" + row["path"]] = identity(raw)
        if row["path"].endswith(".py"):
            compile(raw, str(project / row["path"]), "exec", dont_inherit=True)
    lock = manifest["lock"]
    raw_lock = read(ROOT / lock["path"])
    require(len(raw_lock) == lock["bytes"] and blob(raw_lock) == lock["git_blob"],
            "The exact existing nine-tool lock changed.")
    for relative in (SCRIPT_RELATIVE, MANIFEST_RELATIVE, lock["path"]):
        raw = read(ROOT / relative)
        require(blob(raw) == git(ROOT, "rev-parse", "HEAD:carr-library/" + relative),
                "An actual controller original changed: " + relative)
        inputs["control/" + relative] = identity(raw)
    workflow = read(ROOT.parent / WORKFLOW_RELATIVE)
    require(blob(workflow) == git(ROOT, "rev-parse", "HEAD:" + WORKFLOW_RELATIVE),
            "The actual source workflow changed.")
    inputs["control/" + WORKFLOW_RELATIVE] = identity(workflow)
    for row in manifest["whole_modules"]:
        tree = ast.parse(read(project / row["path"]), filename=row["path"])
        names = [item.name for item in tree.body
                 if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                 and item.name.startswith("test_")]
        require(names == [item["name"] for item in row["methods"]]
                and sum(item["cases"] for item in row["methods"]) == row["cases"],
                "The whole literal module inventory changed.")
    return dict(scope=SCOPE, product=expected,
                control_head=git(ROOT, "rev-parse", "HEAD"),
                control_tree=git(ROOT, "rev-parse", "HEAD^{tree}"),
                runtime=runtime(manifest), inputs=inputs)


def require_junit(path, row):
    raw = read(path)
    raw.decode("utf-8", errors="strict")
    root = ET.fromstring(raw)
    suites = [root] if root.tag == "testsuite" else list(root) if root.tag == "testsuites" else []
    require(suites and all(item.tag == "testsuite" for item in suites), "A whole-module JUnit is absent.")
    cases = []
    for suite in suites:
        current = suite.findall("testcase")
        require(len(current) == int(suite.attrib["tests"])
                and len(list(suite.iter("testcase"))) == len(current)
                and len(list(suite.iter("testsuite"))) == 1
                and all(int(suite.attrib[key]) == 0 for key in ("errors", "failures", "skipped"))
                and not any(node.tag in ("error", "failure", "skipped") for node in suite.iter()),
                "A complete required JUnit phase failed, skipped or changed.")
        cases.extend(current)
    names = [case.attrib["name"] for case in cases]
    require(len(names) == row["cases"] and len(set(names)) == len(names)
            and Counter(name.split("[", 1)[0] for name in names) ==
                Counter({item["name"]: item["cases"] for item in row["methods"]})
            and all(case.attrib["classname"].split(".")[-1] == Path(row["path"]).stem for case in cases),
            "The complete 43/10 actual case inventory changed.")
    return dict(original=identity(raw), cases=len(names), actual_names=names)


def run_module(ci, project, public, work, row):
    directory = public / row["name"]
    directory.mkdir()
    record = dict(scope=SCOPE, module=row["path"], network="offline", suite_seconds=600,
                  traceback_seconds=120, declared_cases=row["cases"], returncode=None,
                  process_start_attempted=False, owner_returned=False, owned_family_settled=None)
    first = None
    command = [sys.executable, "-B", "-X", "utf8", "-c",
        "REQUIRE_ALL_COLLECTED = True\n" + ci.PYTEST_CHILD, "offline", "source", str(project),
        "-c", str(project / "pyproject.toml"), "--confcutdir", str(project),
        "-o", "addopts=", "-o", "xfail_strict=true", "-o", "faulthandler_timeout=120",
        "-o", "cache_dir=" + str(work / (row["name"] + "-cache")),
        "-vv", "--durations=5", "--junitxml", str(directory / "junit.xml"),
        "--basetemp", str(work / (row["name"] + "-pytest")), "--", str(project / row["path"])]
    record["command_sha256"] = sha256(json.dumps(command, ensure_ascii=True).encode("ascii")).hexdigest()
    record["pytest_child"] = identity(ci.PYTEST_CHILD.encode("utf-8"))
    started = time.monotonic()
    try:
        with relay_files(directory):
            record["process_start_attempted"] = True
            record["returncode"] = ci._run_test_process(
                command, env=environment(project), cwd=project, timeout=600)
            record["owner_returned"] = True
            record["owned_family_settled"] = True
            require(record["returncode"] == 0, "The unchanged CI process owner returned a nonzero status.")
    except BaseException as error:
        first = error
    try:
        record["junit"] = require_junit(directory / "junit.xml", row)
    except BaseException as error:
        first = retain(first, error, "Whole-module JUnit admission")
    record["elapsed_seconds"] = time.monotonic() - started
    record["status"] = "PASS" if first is None else "FAIL"
    record["error"] = None if first is None else dict(
        type=type(first).__name__, message=str(first)[:4096],
        notes=list(getattr(first, "__notes__", ())))
    try:
        save(directory / "process.json", record)
    except BaseException as error:
        first = retain(first, error, "Original process record retention")
    return record, first


def frame(kind, value):
    raw = (kind + " " + json.dumps(value, ensure_ascii=True, sort_keys=True,
            separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")
    require(len(raw) <= MAX_FRAME and sys.stdout.buffer.write(raw) == len(raw),
            "The bounded original frame was not completely written.")


def originals(public):
    allowed = {"case-inventory.json": MAX_FILE, "source-before.json": MAX_FILE,
               "source-after.json": MAX_FILE, "result.json": MAX_FILE}
    for name in ("owned", "startup"):
        for leaf in ("stdout.log", "stderr.log", "junit.xml", "process.json"):
            allowed[name + "/" + leaf] = MAX_LOG if leaf.endswith(".log") else MAX_FILE
    seen = set()
    for entry in public.iterdir():
        require(not entry.is_symlink(), "An original output link is not admitted.")
        if entry.name in ("owned", "startup"):
            require(entry.is_dir(), "The fixed module original directory changed.")
            for child in entry.iterdir():
                key = entry.name + "/" + child.name
                require(key in allowed and key not in seen, "An unlisted source output appeared.")
                seen.add(key)
        else:
            require(entry.name in allowed and entry.name not in seen, "An unlisted source output appeared.")
            seen.add(entry.name)
    rows, total = [], 0
    for relative, maximum in allowed.items():
        if relative not in seen:
            rows.append(dict(path=relative, status="ABSENT"))
            continue
        path = public / relative
        before = path.lstat()
        require(stat.S_ISREG(before.st_mode) and not getattr(before, "st_file_attributes", 0) & 0x400
                and 0 <= before.st_size <= maximum, "An original is not a bounded ordinary file.")
        raw = read(path, maximum)
        raw.decode("utf-8", errors="strict")
        after = path.lstat()
        require(len(raw) == before.st_size
                and (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
                    (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
                "An original changed during its bounded read.")
        total += len(raw)
        require(total <= MAX_TOTAL, "The aggregate text originals exceed their finite bound.")
        chunks = (len(raw) + CHUNK - 1) // CHUNK
        row = dict(path=relative, status="PRESENT", **identity(raw), chunks=chunks)
        frame("STARTUP53_ORIGINAL", row)
        for number in range(chunks):
            frame("STARTUP53_CHUNK", dict(path=relative, number=number, offset=number * CHUNK,
                chunks=chunks, base64=base64.b64encode(raw[number * CHUNK:(number + 1) * CHUNK]).decode("ascii")))
        rows.append(row)
    frame("STARTUP53_ORIGINALS_END", dict(scope=SCOPE, files=rows, bytes=total))
    sys.stdout.buffer.flush()
    return rows


def qualify(project, output):
    manifest, raw_manifest = inventory()
    require(os.environ.get("GITHUB_REPOSITORY") == "Oleksii-debug/AudioTacticalFPS"
            and os.environ.get("GITHUB_EVENT_NAME") == "push"
            and os.environ.get("GITHUB_REF") == "refs/heads/" + manifest["branch"]
            and re.fullmatch("[0-9a-f]{40}", os.environ.get("GITHUB_SHA", "")),
            "Use only the reviewed exact source53 push entrance.")
    project = Path(project).resolve(strict=True)
    output = Path(output).absolute()
    runner = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    require(output.parent.resolve(strict=True) == runner and not output.exists()
            and not output.is_relative_to(project) and not output.is_relative_to(ROOT),
            "Use a fresh separate runner-temporary output directory.")
    output.mkdir()
    public, work = output / "text-originals", output / "private-fixtures"
    public.mkdir()
    work.mkdir()
    before, after, first, records = None, None, None, []
    try:
        before = source_identity(project, manifest)
        save(public / "source-before.json", before)
        # Copy the exact existing manifest as an original, without reserialization.
        write_original(public / "case-inventory.json", raw_manifest)
        with module(project / "scripts/ci_check.py", CI_BLOB) as ci:
            require(ci.SUITE_TIMEOUT_SECONDS == 600 and ci.PROCESS_LOG_LIMIT_BYTES == MAX_LOG,
                    "The original CI owner limits changed.")
            for row in manifest["whole_modules"]:
                record, error = run_module(ci, project, public, work, row)
                records.append(record)
                if error is not None:
                    first = retain(first, error, "Complete startup source module")
    except BaseException as error:
        first = retain(first, error, "Startup source execution")
    finally:
        try:
            after = source_identity(project, manifest)
            save(public / "source-after.json", after)
            require(before is not None and before == after, "The before/after source identity differs.")
        except BaseException as error:
            first = retain(first, error, "Source identity re-admission")
    try:
        require(len(records) == 2 and all(row["status"] == "PASS" for row in records)
                and sum(row["junit"]["cases"] for row in records) == 53,
                "Both complete required modules must pass all 53 cases.")
    except BaseException as error:
        first = retain(first, error, "Whole source53 result")
    result = dict(scope=SCOPE, status="CASES_PASSED_PENDING_RETENTION" if first is None else "FAIL",
        product=manifest["product"], control_commit=os.environ["GITHUB_SHA"],
        declared_cases=53, modules=records, before=before, after=after,
        error=None if first is None else dict(type=type(first).__name__, message=str(first)[:4096],
                                              notes=list(getattr(first, "__notes__", ()))),
        windows_constructor="UNSUPPORTED_PLATFORM_ASSERTION_ONLY",
        source332_acceptance="NOT_GRANTED", application_build="NOT_RUN",
        application_install="NOT_RUN", model_execution="NOT_RUN", native_windows="NOT_RUN")
    try:
        save(public / "result.json", result)
    except BaseException as error:
        first = retain(first, error, "Final source53 original retention")
    emitted = False
    try:
        rows = originals(public)
        emitted = True
        require(all(row["status"] == "PRESENT" for row in rows), "A fixed source original is absent.")
    except BaseException as error:
        first = retain(first, error, "Bounded original framing")
    if emitted:
        # The workflow uploads only this fixed UTF-8 inventory, never fixture files.
        output_path = os.environ.get("GITHUB_OUTPUT")
        if output_path:
            stream = None
            try:
                stream = open(output_path, "a", encoding="utf-8")
                require(stream.write("text_artifact=true\n") == len("text_artifact=true\n"),
                        "The text-artifact flag was incompletely written.")
                stream.flush()
            except BaseException as error:
                first = retain(first, error, "Artifact flag retention")
            finally:
                if stream is not None:
                    try:
                        stream.close()
                    except BaseException as error:
                        first = retain(first, error, "Artifact flag close")
    if first is not None:
        raise first
    frame("STARTUP53_TERMINAL", dict(scope=SCOPE, status="PASS", actual_cases=53,
          complete_modules=2, control_commit=os.environ["GITHUB_SHA"], product=manifest["product"]))
    sys.stdout.buffer.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    qualify(args.product, args.output)


if __name__ == "__main__":
    main()
