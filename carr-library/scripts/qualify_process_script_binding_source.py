"""Require complete portable script/synth/PCM binding and ownership contracts.

This is a stdlib-only source gate. Native COM/MMDevice/NVDA boundaries in the
tests are explicit fixtures. No device, driver, NVDA or application process is
prepared or invoked. Tests may own a stdlib-only Python fixture child; the
controller's other external commands are read-only Git queries.
"""
from __future__ import annotations

import argparse
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from hashlib import sha1, sha256
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import traceback
import unittest

SOURCE = {
    "commit": "6583ec3004143d215c15b65778f9629778914321",
    "tree": "46788a2b2fd43f3c9cc1bd2a75fef2087a5e36e7",
    "source_tree": "9207fb96499aad93f979c244e86d41a4e3c56dd0",
    "bootstrap_tree": "f0122ae5349f55ccf39137ca85961e230bfc2212",
}
MODULES = (
    ("carr-library/tests/ui/test_windows_process_loopback.py", 26),
    ("carr-library/tests/ui/test_windows_render_endpoints.py", 27),
    ("carr-library/tests/ui/test_windows_wasapi_capture.py", 27),
    ("carr-library/tests/ui/test_nvda_paired_audio.py", 24),
    ("carr-library/tests/ui/test_nvda_process_loopback_binding.py", 37),
    ("carr-library/tests/ui/test_nvda_process_job_ownership.py", 13),
)
PYTHON_FILES = (
    "carr-library/scripts/windows_process_loopback.py",
    "carr-library/scripts/windows_render_endpoints.py",
    "carr-library/scripts/windows_wasapi_capture.py",
    "carr-library/scripts/windows_nvda_paired_audio.py",
    "carr-library/scripts/windows_nvda_reader_smoke.py",
    "carr-library/tests/ui/test_windows_process_loopback.py",
    "carr-library/tests/ui/test_windows_render_endpoints.py",
    "carr-library/tests/ui/test_windows_wasapi_capture.py",
    "carr-library/tests/ui/test_nvda_paired_audio.py",
    "carr-library/scripts/nvda_process_loopback_evidence.py",
    "carr-library/scripts/nvda_process_loopback_observer.py",
    "carr-library/scripts/windows_nvda_process_loopback_smoke.py",
    "carr-library/tests/ui/test_nvda_process_loopback_binding.py",
    "carr-library/scripts/nvda_owned_process.py",
    "carr-library/tests/ui/test_nvda_process_job_ownership.py",
    "carr-library/src/carr_library/audio/capture_types.py",
    "carr-library/src/carr_library/audio/cleanup.py",
    "carr-library/src/carr_library/audio/windows_job.py",
    "carr-library/src/carr_library/audio/capture_process.py",
)
MANIFEST = "carr-library/tests/res02_process_script_binding_source_cases.json"
COUNT = 154
MAX_LOG_BYTES = 8 * 1024 * 1024


def require(value, message):
    if not value:
        raise ValueError(message)


def keep(first, error, label):
    if first is None:
        return error
    if error is not first:
        first.add_note(label + ": " + repr(error))
    return first


def git(root, *arguments):
    environment = {key: value for key, value in os.environ.items()
                   if not key.upper().startswith("GIT_")}
    environment.update(GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    result = subprocess.run(
        ["git", "--no-replace-objects", "-c", "core.fsmonitor=false",
         "-C", str(root), *arguments],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        timeout=30, env=environment)
    require(len(result.stdout) <= 1024 * 1024 and len(result.stderr) <= 1024 * 1024,
            "The read-only Git observation exceeded its bound.")
    return result.stdout.decode("utf-8")


def identity(root, expected):
    value = {
        key: git(root, "rev-parse", "--verify", suffix).strip()
        for key, suffix in (
            ("commit", "HEAD"), ("tree", "HEAD^{tree}"),
            ("source_tree", "HEAD:carr-library/src"),
            ("bootstrap_tree", "HEAD:carr-library/bootstrap"))
    }
    require(all(value[key] == item for key, item in expected.items()),
            "The checked source differs from its literal immutable identity.")
    require(not git(root, "status", "--porcelain=v1", "--untracked-files=all",
                    "--ignored=matching", "--", "."),
            "The checkout contains changed, untracked or ignored files.")
    return value


def no_application():
    require(not list(importlib.metadata.distributions()),
            "Use a fresh standard-library-only venv with no installed distributions.")
    require(not any(name == family or name.startswith(family + ".")
                    for name in sys.modules for family in ("carr_library", "bootstrap")),
            "Portable contracts imported an application package.")


def bounded_bytes(path, limit):
    require(path.is_file() and not path.is_symlink(), "A source/evidence file is absent or indirect.")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    require(len(raw) <= limit, "A source/evidence file exceeded its byte bound.")
    return raw


def blob_id(raw):
    return sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def test_names(suite):
    result = []
    for item in suite:
        result.extend(test_names(item) if isinstance(item, unittest.TestSuite) else [item.id()])
    return result


def write_original(path, raw):
    stream, first = None, None
    try:
        stream = path.open("xb")
        require(stream.write(raw) == len(raw), "The original evidence write was short.")
    except BaseException as error:
        first = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                first = keep(first, error, "Evidence close also failed")
    if first is not None:
        raise first


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    parser.add_argument("--control-commit", required=True)
    args = parser.parse_args(argv)
    source = args.source.resolve(strict=True)
    control = Path(__file__).resolve().parents[2]
    evidence = args.evidence.parent.resolve(strict=True) / args.evidence.name
    require(len(args.control_commit) == 40
            and all(char in "0123456789abcdef" for char in args.control_commit),
            "Provide the exact verification commit.")
    require(source != control and not source.is_relative_to(control)
            and not control.is_relative_to(source), "Use independent source and control checkouts.")
    require(not evidence.exists() and evidence.parent.is_dir()
            and not evidence.is_relative_to(source) and not evidence.is_relative_to(control)
            and not source.is_relative_to(evidence) and not control.is_relative_to(evidence),
            "Use fresh evidence outside both checked sources.")
    require(sys.flags.isolated == 1 and sys.dont_write_bytecode and sys.flags.utf8_mode == 1,
            "Run the interpreter with -I -B -X utf8.")
    expected_python = (3, 11, 9) if sys.platform == "win32" else (3, 11, 18)
    require(sys.platform in ("linux", "win32")
            and platform.python_implementation() == "CPython"
            and sys.version_info[:3] == expected_python
            and sys.maxsize == 2**63 - 1
            and platform.machine().lower() in ("amd64", "x86_64")
            and sys.prefix != sys.base_prefix,
            "Use the explicit platform-specific x64 CPython source venv.")
    evidence.mkdir()
    record = {
        "schema": "carr-process-script-binding-portable-contracts/1", "status": "FAIL",
        "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "runtime": {"python": sys.version, "executable": sys.executable,
                    "prefix": sys.prefix, "base_prefix": sys.base_prefix,
                    "machine": platform.machine(), "isolated": sys.flags.isolated,
                    "dont_write_bytecode": sys.dont_write_bytecode,
                    "utf8_mode": sys.flags.utf8_mode},
        "source_only": True, "application_build": "NOT_RUN", "application_install": "NOT_RUN",
        "native_audio": "NOT_RUN", "native_nvda": "NOT_RUN", "driver_preparation": "NOT_RUN",
        "keyboard_utterance_binding": "NOT_ESTABLISHED", "physical_hearing": "NOT_RUN",
        "native_script_synth_pcm": "NOT_RUN", "acoustic_text_identity": "NOT_ESTABLISHED",
        "semantic_listening": "NOT_RUN", "product_reader_acceptance": "NOT_RUN",
        "required_methods": COUNT,
        "driver_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    failure, log = None, None
    try:
        no_application()
        record["identity_before"] = {
            "control": identity(control, {"commit": args.control_commit}),
            "source": identity(source, SOURCE),
        }
        raw = bounded_bytes(control / MANIFEST, 65536)
        manifest = json.loads(raw)
        require(manifest["schema"] == "carr-process-script-binding-source-cases/1"
                and manifest["source"] == SOURCE
                and manifest["required_methods"] == COUNT
                and [(row["path"], row["required_methods"]) for row in manifest["modules"]] == list(MODULES)
                and manifest["compile_files"] == list(PYTHON_FILES),
                "The complete module manifest differs from the reviewed immutable inventory.")
        record["manifest"] = {"bytes": len(raw), "sha256": sha256(raw).hexdigest(),
                              "git_blob_sha1": blob_id(raw)}
        files = {}
        for name in PYTHON_FILES:
            raw = bounded_bytes(source / name, 256 * 1024)
            compile(raw, str(source / name), "exec", dont_inherit=True)
            files[name] = {"bytes": len(raw), "sha256": sha256(raw).hexdigest(),
                           "git_blob_sha1": blob_id(raw)}
        # Compile the complete control source too, without writing bytecode.
        compile(Path(__file__).read_bytes(), str(Path(__file__)), "exec", dont_inherit=True)
        record["compiled_source_files"] = files
        # No test module is imported until every complete selected file compiled.
        suite, inventories = unittest.TestSuite(), []
        for index, row in enumerate(manifest["modules"]):
            path, count = row["path"], row["required_methods"]
            require(files[path]["git_blob_sha1"] == row["git_blob_sha1"],
                    "A complete test module differs from its reviewed Git blob.")
            name = "_process_script_binding_portable_contracts_" + str(index)
            spec = importlib.util.spec_from_file_location(name, source / path)
            require(spec is not None and spec.loader is not None, "An exact contract module cannot load.")
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            no_application()
            selected = unittest.defaultTestLoader.loadTestsFromModule(module)
            names = sorted(test_names(selected))
            expected = [name + "." + method for method in row["test_methods"]]
            require(names == expected and len(names) == count and len(set(names)) == count,
                    "A complete module differs from its exact reviewed test-method inventory.")
            inventories.append({"module": path, "required_methods": count, "test_methods": names})
            suite.addTests(selected)
        names = test_names(suite)
        require(len(names) == COUNT and len(set(names)) == COUNT,
                "The six complete modules must contribute all 154 unique methods.")
        record["module_inventories"] = inventories
        log = (evidence / "unittest-original.log").open("x", encoding="utf-8", newline="\n")
        with redirect_stdout(log), redirect_stderr(log):
            result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
        record["tests"] = {
            "run": result.testsRun, "failures": len(result.failures), "errors": len(result.errors),
            "skipped": len(result.skipped), "expected_failures": len(result.expectedFailures),
            "unexpected_successes": len(result.unexpectedSuccesses),
        }
        require(result.testsRun == COUNT and result.wasSuccessful()
                and not result.skipped and not result.expectedFailures and not result.unexpectedSuccesses,
                "The complete 26+27+27+24+37+13-method gate did not pass without skips.")
    except BaseException as error:
        failure = error
        record["traceback"] = traceback.format_exc()
    finally:
        if log is not None:
            try:
                log.close()
            except BaseException as error:
                failure = keep(failure, error, "The original test log close also failed")
        try:
            no_application()
            record["identity_after"] = {
                "control": identity(control, {"commit": args.control_commit}),
                "source": identity(source, SOURCE),
            }
            require(record["identity_after"] == record.get("identity_before"),
                    "The checked source identity changed during the portable gate.")
        except BaseException as error:
            failure = keep(failure, error, "Final source/runtime admission also failed")
        try:
            path = evidence / "unittest-original.log"
            if path.exists():
                raw = bounded_bytes(path, MAX_LOG_BYTES)
                record["original_log"] = {"bytes": len(raw), "sha256": sha256(raw).hexdigest()}
                # Original test output is retained on disk and also visible in the job log.
                sys.stdout.write(raw.decode("utf-8"))
                sys.stdout.flush()
        except BaseException as error:
            failure = keep(failure, error, "Original test log observation also failed")
    if failure is None:
        record["status"] = "PASS"
    else:
        record["error"] = type(failure).__name__ + ": " + str(failure)
        record["secondary_notes"] = list(getattr(failure, "__notes__", ()))
    record["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    try:
        write_original(evidence / "qualification.json",
                       (json.dumps(record, ensure_ascii=True, indent=2) + "\n").encode("utf-8"))
    except BaseException as error:
        failure = keep(failure, error, "Qualification receipt writing also failed")
        record["status"] = "FAIL"
        record["error"] = type(failure).__name__ + ": " + str(failure)
        record["secondary_notes"] = list(getattr(failure, "__notes__", ()))
    try:
        print("PROCESS_SCRIPT_BINDING_SOURCE_QUALIFICATION " + json.dumps(record, ensure_ascii=True), flush=True)
    except BaseException as error:
        failure = keep(failure, error, "Qualification console output also failed")
    if failure is not None:
        raise failure
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
