"""Observe two real Qwen proposals from one exact source candidate.

This is a source-only prompt and typed-draft diagnostic. It reuses the original
prepared model, launch arguments, one-call observer, two cases and Studio
persistence checks. Installed application and OS external-denial qualification
are explicitly not run here and remain required in the final received-core lane.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types

PRODUCT = "6e578d0dff34f74a9c34ee298084995011814e70"
PRODUCT_TREE = "e26e9f90a235d734dfcc698dc26300d30d99cc33"
PRODUCT_FILES = 4143
NATIVE_SECONDS = 1680  # Original startup300 + two actual requests600 + closure180.
PREPARE_SECONDS = 1800
SOURCE_TARGETS_JSON = "{\"tests/assistant/test_local_llm.py\":124,\"tests/assistant/test_planning_handlers.py\":42,\"tests/assistant/test_res06_proposal_review_source.py\":33,\"tests/assistant/test_res06_final_model_review.py\":12,\"tests/assistant/test_dialog_lifecycle.py\":1,\"tests/assistant/test_res06_review_to_studio.py\":1}"
CONTROL = {
    "qwen_source_original_cases.py": "32263a81a253e5b8a92a70ed30f5e6d060c715de",
    "qwen_source_stock_runtime.py": "6bb0b67992eee9b9a5f913b8b0f8714c7afd6567",
    "res09_installed_hymt3_service.py": "dccdbc8e1fd2ad90d9ff47a254c0b88e2c65db7f",
}
PINS = {
    "scripts/ci_check.py": "edbfc9f09d45ad5ba93bd3cd4f4b741e8df41bb5",
    "packaging/setup_local_model.py": "4368425132eb7ac37d9b7e6fd3889ea1f71b1982",
    "packaging/qwen-setup/source-lock.json": "fe41486242086f745062a45c06d460fbad36c749",
    "packaging/qwen-setup/LLAMA_LICENSE.txt": "acb96ce78e0486e9dc7602cdcdd2f491c34f335a",
    "packaging/qwen-setup/LLVM_LICENSE.txt": "fa6ac540007032cbd0ec772a1c72e6cb5527a4fe",
    "packaging/qwen-setup/QWEN_LICENSE.txt": "6634c8cc3133b3848ec74b9f275acaaa1ea618ab",
    "packaging/qwen-setup/QWEN_MODEL_CARD.md": "4e9536cebaeb5cac673952ad5d0eeae469900f81",
    "packaging/windows-python.json": "3945fc762a831fcf59c66a5f8afe88f7fef6c97a",
    "pyproject.toml": "af9a5c2571cb9577740fdaacc2d67e560893ecf0",
    "src/carr_library/assistant/llm.py": "09b00e690693d4c69476e10c3a802c050aadd730",
    "src/carr_library/providers.py": "db31a91791933bb8138d31f2f08c6e3d0c768dd3",
    "src/carr_library/assistant/production.py": "8d9c769d2edd23b3bead4c976629d3ee224d6a5d",
    "src/carr_library/assistant/service.py": "ff9203a0223b673d546b940462882ac9c4a59bdf",
    "src/carr_library/assistant/studio_handoff.py": "703a79fa37b4d5475c71349780830f918cbee886",
    "src/carr_library/ui/audio_studio.py": "15bd4bf27ef23871e754f2e26b4bb105a66edd4e",
    "src/carr_library/audio/capture_process.py": "ab51ef39e38ef55577d4c631ef22f66b0cff67f8",
    "src/carr_library/audio/windows_job.py": "64953a31f6949c9f85ff5a2c6426f6126715e473",
}
FIXED_RECORDS = (
    "targeted-host-requirements.json", "targeted-host-dependencies.json",
    "targeted-source-before.json", "targeted-source-after.json",
    "targeted-source-stdout.txt", "targeted-source-stderr.txt", "targeted-source-results.json",
    "bootstrap.json", "runtime-original-inventory.json", "dependency-requirements.json",
    "dependencies.json", "prepare.json", "prepared-runtime-manifest.json",
    "prepare-source-before.json", "prepare-source-after.json",
    "qualify.json", "qualify-source-before.json", "qualify-source-after.json",
    "native-output.bin", "native-owner.json",
    "en-request.json", "en-response.bin", "en-result.json", "en-project.json", "en-job.json",
    "uk-request.json", "uk-response.bin", "uk-result.json", "uk-project.json", "uk-job.json",
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def git_blob(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


def load(name, path, raw):
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


def control():
    root = Path(__file__).absolute().parent
    data = (root / "qwen_source_stock_runtime.py").read_bytes()
    require(git_blob(data) == CONTROL["qwen_source_stock_runtime.py"], "Original stock runtime reader changed.")
    donor = load("qwen_source_stock_runtime", root / "qwen_source_stock_runtime.py", data)
    for name, expected in CONTROL.items():
        require(git_blob(donor.raw(root / name)) == expected, "Original diagnostic dependency changed: " + name)
    expected = os.environ.get("QWEN_SOURCE_DRIVER_BLOB", "")
    require(re.fullmatch("[0-9a-f]{40}", expected or "")
            and git_blob(donor.raw(Path(__file__))) == expected, "The source driver is not independently pinned.")
    return donor


def snapshot(product, donor):
    product = donor.ordinary(product, directory=True)
    git = shutil.which("git")
    require(git is not None, "Git is required for immutable source identity.")
    def command(*args):
        result = subprocess.run([git, "-c", "core.fsmonitor=false", "-C", str(product), *args],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
            env=dict(os.environ, GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0"))
        require(result.returncode == 0 and len(result.stdout) <= 2 * 1024**2
                and len(result.stderr) <= 128 * 1024, "Exact source read failed.")
        return result.stdout
    require(command("rev-parse", "HEAD").decode().strip() == PRODUCT
            and command("rev-parse", "HEAD^{tree}").decode().strip() == PRODUCT_TREE,
            "Use the one exact source candidate.")
    rows, total = {}, 0
    for item in command("ls-tree", "-r", "-z", "--full-tree", "HEAD").split(b"\0"):
        if not item:
            continue
        metadata, encoded = item.split(b"\t", 1)
        mode, kind, oid = metadata.decode("ascii").split()
        name = encoded.decode("utf-8")
        require(mode == "100644" and kind == "blob" and name not in rows
                and not Path(name).is_absolute() and ".." not in Path(name).parts,
                "Unexpected source tree member.")
        raw = donor.raw(product / name)
        total += len(raw)
        require(git_blob(raw) == oid and total <= 256 * 1024**2 and len(rows) < PRODUCT_FILES,
                "Source inventory differs or exceeds its bound.")
        rows[name] = {"git_blob": oid, "bytes": len(raw), "sha256": digest(raw)}
    require(len(rows) == PRODUCT_FILES, "The complete product file population changed.")
    for name, expected in PINS.items():
        require(rows["carr-library/" + name]["git_blob"] == expected, "Fixed source dependency changed: " + name)
    return rows


def preserve(primary, error, label):
    if primary is None:
        return error
    if primary is error:
        return primary
    primary.add_note((label + ": " + type(error).__name__ + ": " + str(error))[:2048])
    return primary


def origins(product, donor):
    root = product / "carr-library"
    result = {}
    for name, module in tuple(sys.modules.items()):
        if name == "carr_library" or name.startswith("carr_library.") or name == "bootstrap" or name.startswith("bootstrap."):
            path = getattr(module, "__file__", None)
            if path:
                path = donor.ordinary(path)
                required = root / ("src/carr_library" if name == "carr_library" or name.startswith("carr_library.") else "bootstrap")
                require(path.is_relative_to(required), "An installed or unrelated application shadowed source: " + name)
                result[name] = {"path": str(path), "sha256": digest(donor.raw(path))}
    require("carr_library" in result and "bootstrap" in result, "Both original source packages must be loaded.")
    return result


def bootstrap(args, donor):
    require(os.name == "nt" and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
            "Use the ordinary hosted Windows source-diagnostic host.")
    before = snapshot(args.product, donor)
    work = donor.new_directory(args.work)
    reports = donor.new_directory(work / "reports")
    donor.new_directory(work / "native-temp")
    donor.new_directory(work / "libraries")
    require(shutil.disk_usage(work).free >= 12 * 1024**3, "Twelve GiB of fresh working space is required.")
    archive = donor.download(work)
    runtime = donor.extract(archive, work)
    inventory = donor.inventory(runtime)
    require(len(inventory) == 4019, "The original full f317 runtime population changed.")
    donor.write_json(reports / "runtime-original-inventory.json", inventory)
    import tomllib
    project = tomllib.loads(donor.raw(args.product / "carr-library/pyproject.toml").decode("utf-8"))["project"]
    requirements = project["dependencies"] + project["optional-dependencies"]["sync"]
    require(all(type(x) is str and "==" in x and ";" not in x for x in requirements),
            "Only the original exact declared base and sync packages are prepared.")
    donor.write_json(reports / "dependency-requirements.json", requirements)
    require(snapshot(args.product, donor) == before, "Source changed while preparing the original Python runtime.")
    donor.write_json(reports / "bootstrap.json", {
        "status": "PASS", "source_commit": PRODUCT, "source_tree": PRODUCT_TREE,
        "scope": "SOURCE_ONLY", "original_python_archive": donor.digest(archive),
        "runtime_files": len(inventory), "application_installed": False,
        "installed480": "NOT_RUN", "os_external_denial": "NOT_RUN"})


def source_context(args, donor):
    work = donor.ordinary(args.work, directory=True)
    runtime = donor.ordinary(work / "runtime", directory=True)
    dependencies = donor.ordinary(work / "dependencies", directory=True)
    require(os.name == "nt" and sys.version_info[:3] == (3, 11, 18)
            and Path(sys.executable).resolve() == runtime / "python.exe"
            and Path(sys.prefix).resolve() == runtime and Path(sys.base_prefix).resolve() == runtime
            and sys.flags.isolated == 1 and sys.dont_write_bytecode and sys.flags.utf8_mode == 1,
            "Use the original isolated f317 source controller.")
    require(Path(tempfile.gettempdir()).resolve() == work / "native-temp", "Native TEMP is not the fixed owned subtree.")
    inventory = json.loads(donor.raw(work / "reports/runtime-original-inventory.json", 8 * 1024**2))
    require(donor.inventory(runtime) == inventory, "The original stock runtime changed before this phase.")
    before = snapshot(args.product, donor)
    sys.path[:0] = [str(args.product / "carr-library/src"), str(args.product / "carr-library"), str(dependencies)]
    try:
        importlib.metadata.distribution("universal-research-library")
    except importlib.metadata.PackageNotFoundError:
        pass
    else:
        raise ValueError("This source diagnostic must not install the application distribution.")
    here = Path(__file__).absolute().parent
    identity = load("qwen_source_identity", here / "res09_installed_hymt3_service.py",
                    donor.raw(here / "res09_installed_hymt3_service.py"))
    cases = load("qwen_source_original_cases", here / "qwen_source_original_cases.py",
                 donor.raw(here / "qwen_source_original_cases.py"))
    helper_path = args.product / "carr-library/packaging/setup_local_model.py"
    helper = identity.load_bytes("qwen_source_original_setup", helper_path, donor.raw(helper_path))
    from carr_library.providers import LOCAL_LLM_TOTAL_SECONDS
    require(LOCAL_LLM_TOTAL_SECONDS == 600 and helper.START_SECONDS == 300
            and helper.MODEL == cases.MODEL and helper.ENDPOINT + "/v1" == cases.ENDPOINT,
            "Original request/model/startup identities changed.")
    lock, raw = helper.inputs()
    require(digest(raw) == cases.LOCK_SHA256 and len(lock["runtime"]["files"]) == 36
            and lock["runtime"]["files"]["llama-server.exe"] ==
                {"bytes": cases.SERVER_BYTES, "sha256": cases.SERVER_SHA256},
            "The original model/runtime input authority changed.")
    return work, runtime, inventory, before, identity, cases, helper


def contracts(args, donor):
    """Run only the fixed whole source modules through the original CI owner."""
    require(os.name == "nt" and sys.version_info[:3] == (3, 11, 9)
            and sys.flags.isolated == 1 and sys.dont_write_bytecode and sys.flags.utf8_mode == 1,
            "Use the separate original hosted source-test interpreter.")
    work = donor.ordinary(args.work, directory=True)
    reports = donor.ordinary(work / "reports", directory=True)
    require(not Path(sys.executable).resolve().is_relative_to(work / "runtime"),
            "Targeted tests must not install dependencies into or use the stock model controller.")
    expected = json.loads(SOURCE_TARGETS_JSON)
    require(type(expected) is dict and len(expected) == 6
            and all(type(name) is str and name.startswith("tests/assistant/")
                    and name.endswith(".py") and "::" not in name and ".." not in Path(name).parts
                    and type(count) is int and count > 0 for name, count in expected.items()),
            "Bind all six complete targeted source modules and their exact case counts.")
    require(importlib.metadata.version("pytest") == "9.0.2",
            "Use the exact pytest version declared in the product.")
    before = snapshot(args.product, donor)
    donor.write_json(reports / "targeted-source-before.json", before)
    stock = json.loads(donor.raw(reports / "runtime-original-inventory.json", 8 * 1024**2))
    require(donor.inventory(work / "runtime") == stock, "The separate stock runtime changed before source tests.")
    runner_path = args.product / "carr-library/scripts/ci_check.py"
    runner_raw = donor.raw(runner_path)
    require(git_blob(runner_raw) == PINS["scripts/ci_check.py"], "Original CI runner changed.")
    runner = load("qwen_source_targeted_ci", runner_path, runner_raw)
    require(runner.ROOT == (args.product / "carr-library").resolve()
            and runner.SUITE_TIMEOUT_SECONDS == 600,
            "The original whole-module root or deadline changed.")
    owner = runner._process_owner()
    from importlib import import_module
    pending_type = import_module(owner.__package__ + ".capture_types").AudioCleanupPending
    command = [str(Path(sys.executable).resolve()), "-I", "-B", "-X", "utf8",
               str(runner_path), "--jobs", "2", *expected]
    environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1",
                       PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    report = {"schema": "resonance.qwen-selected-targeted-source/1", "status": "FAIL",
              "source_commit": PRODUCT, "source_tree": PRODUCT_TREE,
              "scope": "HOSTED_SOURCE_CONTRACTS_ONLY", "python_version": sys.version,
              "pytest_version": "9.0.2", "runner_blob": PINS["scripts/ci_check.py"],
              "source_modules": {name: {"expected_cases": count,
                  "git_blob": before["carr-library/" + name]["git_blob"]}
                  for name, count in expected.items()},
              "jobs": 2, "module_seconds": 600, "outer_seconds": 1920,
              "models": "NOT_ACQUIRED", "installed480": "NOT_RUN",
              "os_external_denial": "NOT_RUN"}
    primary, outcome = None, None
    try:
        outcome = owner.run_process(command, cwd=str(args.product / "carr-library"),
            env=environment, owned_tree=True, allow_failure=True,
            budget=owner.AudioBudget(timeout=1920, max_log_bytes=8 * 1024**2))
        for name, raw in (("targeted-source-stdout.txt", outcome.stdout),
                          ("targeted-source-stderr.txt", outcome.stderr)):
            require(type(raw) is bytes and len(raw) <= 8 * 1024**2,
                    "Original source output exceeds its fixed bound.")
            with (reports / name).open("xb") as stream:
                stream.write(raw)
            require(donor.raw(reports / name, 8 * 1024**2) == raw,
                    "Original source output did not read back exactly.")
        pattern = (r"^(PASS|FAIL): (tests/assistant/[^:\r\n]+\.py): junit_passed=(\d+), "
                   r"failed=(\d+), skipped=(\d+), pytest_exit=(\d+), elapsed_seconds=([0-9.]+)\r?$")
        rows = re.findall(pattern, outcome.stdout.decode("utf-8", errors="strict"), re.MULTILINE)
        require(len(rows) == len(expected) and len({row[1] for row in rows}) == len(expected),
                "Every fixed whole module must publish exactly one original strict result.")
        actual = {name: {"status": state, "passed": int(passed), "failed": int(failed),
                         "skipped": int(skipped), "pytest_exit": int(exit_code),
                         "elapsed_seconds": float(seconds)}
                  for state, name, passed, failed, skipped, exit_code, seconds in rows}
        report.update(actual=actual, returncode=outcome.returncode,
                      elapsed_seconds=outcome.elapsed, owned_family_settled=True)
        require(set(actual) == set(expected) and outcome.returncode == 0,
                "Original targeted CI runner failed or selected another module.")
        for name, count in expected.items():
            row = actual[name]
            require(row["status"] == "PASS" and row["passed"] == count
                    and row["failed"] == row["skipped"] == row["pytest_exit"] == 0,
                    "A complete targeted source module failed, skipped or changed its case count: " + name)
        report.update(status="PASS", passed=sum(row["passed"] for row in actual.values()),
                      failed=0, skipped=0)
    except BaseException as error:
        primary = error
        if isinstance(error, pending_type):
            try:
                owner.wait_for_cleanup(error)
            except BaseException as cleanup:
                primary = preserve(primary, cleanup, "Targeted source owned-family settlement")
    finally:
        try:
            after = snapshot(args.product, donor)
            donor.write_json(reports / "targeted-source-after.json", after)
            require(after == before, "Source changed during targeted contracts.")
            require(donor.inventory(work / "runtime") == stock,
                    "Targeted host contracts changed the separate stock runtime.")
            report.update(source_after_equal=True, stock_runtime_after_equal=True)
        except BaseException as error:
            primary = preserve(primary, error, "Targeted source identity closure")
    if outcome is not None:
        try:
            sys.stdout.buffer.write(outcome.stdout)
            sys.stdout.buffer.flush()
            sys.stderr.buffer.write(outcome.stderr)
            sys.stderr.buffer.flush()
        except BaseException as error:
            primary = preserve(primary, error, "Original targeted source output display")
    if primary is not None:
        report.update(status="FAIL", error=type(primary).__name__ + ": " + str(primary),
                      notes=list(getattr(primary, "__notes__", ())))
    try:
        donor.write_json(reports / "targeted-source-results.json", report)
    except BaseException as error:
        primary = preserve(primary, error, "Targeted source result publication")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)

def phase(args, donor):
    work, runtime, inventory, before, identity, cases, helper = source_context(args, donor)
    reports = work / "reports"
    report = {"schema": "resonance.qwen-selected-fields.source/1", "status": "FAIL",
              "mode": args.mode, "source_commit": PRODUCT, "source_tree": PRODUCT_TREE,
              "installed480": "NOT_RUN", "os_external_denial": "NOT_RUN",
              "application_installed": False, "scope": "SOURCE_PROMPT_AND_TYPED_DRAFT_ONLY",
              "whole_product_acceptance": "NOT_CLAIMED", "speech_or_audio_render": "NOT_RUN",
              "automatic_retry": False}
    primary = None
    cases.write_json(reports / (args.mode + "-source-before.json"), before)
    try:
        if args.mode == "prepare":
            started = time.monotonic()
            result = helper.prepare(work / "qwen-runtime", cancelled=lambda: time.monotonic() - started >= PREPARE_SECONDS)
            require(result["status"] == "PREPARED" and result["registered"] is False
                    and Path(result["manifest"]) == work / "qwen-runtime" / helper.MANIFEST,
                    "Original preparation did not publish its exact new runtime.")
            report["original_preparation"] = result
            report["prepared_manifest"] = cases.write_bytes(
                reports / "prepared-runtime-manifest.json", identity.read(Path(result["manifest"])))
        else:
            manifest = work / "qwen-runtime" / helper.MANIFEST
            require(identity.read(manifest) == identity.read(reports / "prepared-runtime-manifest.json"),
                    "The original prepared model manifest changed.")
            args.runtime_manifest = manifest
            # Reuse the entire original start/stop/held-image/native-handle implementation.
            # Only admission is explicitly SOURCE-only; no received-core or firewall claim.
            class SourceOwner(cases.ObservedServer):
                def admit(self, command, options):
                    require(type(command) is list and command and all(type(x) is str for x in command)
                            and set(options) == {"cwd", "env"}, "Original native launch shape changed.")
                    program = Path(command[0])
                    native = identity.checked_directory(program.parent)
                    temporary = identity.checked_directory(native.parent)
                    require(program.name == "llama-server.exe" and native.name == "native"
                            and temporary.parent == work / "native-temp"
                            and re.fullmatch(r"resonance-qwen-owned-[a-z0-9_]{8}", temporary.name)
                            and command == helper._command(program, manifest.parent)
                            and options["cwd"] == native
                            and options["env"] == helper._environment(native, temporary),
                            "The source probe changed the original argv/environment or owned path.")
                    self.native_stream = self.native_holds.enter_context(identity.verified_reader(program))
                    cases.held_bytes(self.native_stream, cases.SERVER_BYTES, cases.SERVER_SHA256)
                    self.row.update(program=str(program), argv=list(command), cwd=str(native),
                                    environment=dict(options["env"]), original_server_sha256=cases.SERVER_SHA256,
                                    os_external_denial="NOT_RUN", admission_scope="SOURCE_ONLY")
                    return program
            stop = threading.Event()
            started, outcomes, failures, ready = time.monotonic(), [], [], []
            cancelled = lambda: stop.is_set() or time.monotonic() - started >= NATIVE_SECONDS
            owner = SourceOwner(identity, helper, args, reports, None, None)
            def on_ready(info):
                require(not ready and info["pid"] == owner.child.pid and info["endpoint"] == helper.ENDPOINT
                        and info["model_alias"] == cases.MODEL and info["source_lock_sha256"] == cases.LOCK_SHA256
                        and info["api_weight_attestation"] is False, "Readiness belongs to another native server.")
                ready.append(dict(info))
                try:
                    for case in cases.cases():
                        row, error = cases.actual_case(identity, work / "libraries" / ("library-" + case["locale"]),
                                                       reports, case, cancelled)
                        outcomes.append(row)
                        if error is not None:
                            failures.append(error)
                        if isinstance(error, (KeyboardInterrupt, SystemExit)):
                            raise error
                finally:
                    stop.set()
            def diagnostics(raw):
                report["original_native_output"] = cases.write_bytes(reports / "native-output.bin", raw)
            try:
                with owner:
                    report["original_run"] = helper.run(manifest, cancelled=cancelled,
                                                        on_ready=on_ready, diagnostics=diagnostics)
                    require(report["original_run"] == {"status": "STOPPED", "endpoint": helper.ENDPOINT,
                            "owned_family_stopped": True}, "Original native family did not settle.")
            except BaseException as error:
                primary = preserve(primary, error, "Original native run or owned context exit")
            finally:
                report.update(cases=outcomes, ready=ready, native_owner=owner.row,
                              elapsed_seconds=time.monotonic() - started)
                try:
                    cases.write_json(reports / "native-owner.json", owner.row)
                except BaseException as error:
                    primary = preserve(primary, error, "Native owner evidence")
            for error in failures:
                primary = preserve(primary, error, "Independent actual proposal")
            require(owner.starts == owner.stops == 1 and owner.row["owned_family_stopped"]
                    and owner.row["native_reader_released_after_family"], "Original one-server ownership is incomplete.")
            if primary is not None:
                raise primary.with_traceback(primary.__traceback__)
            require(len(ready) == 1 and len(outcomes) == 2 and [x["locale"] for x in outcomes] == ["en", "uk"]
                    and all(x["status"] == "PASS" and x["model_calls"] == 1 for x in outcomes),
                    "Both actual one-call responses and typed persisted drafts must pass.")
    except BaseException as error:
        primary = preserve(primary, error, "Source diagnostic phase")
    finally:
        try:
            report["loaded_source_modules"] = origins(args.product, donor)
            after = snapshot(args.product, donor)
            require(after == before and donor.inventory(runtime) == inventory,
                    "Source or original stock runtime changed during the source diagnostic.")
            cases.write_json(reports / (args.mode + "-source-after.json"), after)
            report.update(source_after_equal=True, runtime_after_equal=True)
        except BaseException as error:
            primary = preserve(primary, error, "Final source/runtime identity")
    report.update(status="PASS" if primary is None else "FAIL",
                  held_contexts_exited=(args.mode == "prepare" and "original_preparation" in report)
                      or bool(report.get("native_owner", {}).get("native_reader_released_after_family")))
    if primary is not None:
        report["error"] = type(primary).__name__ + ": " + str(primary)
        report["notes"] = list(getattr(primary, "__notes__", ()))
    try:
        cases.write_json(reports / (args.mode + ".json"), report)
    except BaseException as error:
        primary = preserve(primary, error, "Final source-phase evidence")
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def retain(args, donor):
    import base64
    reports = donor.ordinary(args.work / "reports", directory=True)
    actual = {p.name for p in reports.iterdir()}
    require(actual <= set(FIXED_RECORDS), "Unexpected source-probe evidence file.")
    records, total = {}, 0
    for name in FIXED_RECORDS:
        path = reports / name
        if not path.exists():
            records[name] = {"status": "NOT_CREATED"}
            continue
        raw = donor.raw(path, 8 * 1024**2)
        total += len(raw)
        require(total <= 32 * 1024**2, "Fixed source-probe evidence exceeds its total bound.")
        row = {"path": name, "bytes": len(raw), "sha256": digest(raw)}
        records[name] = dict(row)
        try:
            row["content"] = raw.decode("utf-8")
            row["encoding"] = "EXACT_UTF8"
        except UnicodeDecodeError:
            row["base64"] = base64.b64encode(raw).decode("ascii")
            row["encoding"] = "EXACT_RAW_BASE64"
        print(json.dumps({"original": row}, ensure_ascii=True, sort_keys=True, allow_nan=False), flush=True)
    print(json.dumps({"retention": {"schema": "resonance.qwen-source-retention/1", "files": records,
        "total_bytes": total, "models_or_runtime_uploaded": False}}, ensure_ascii=True, sort_keys=True), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("bootstrap", "contracts", "prepare", "qualify", "retain"))
    parser.add_argument("--product", required=True, type=Path)
    parser.add_argument("--work", required=True, type=Path)
    args = parser.parse_args()
    args.product, args.work = args.product.absolute(), args.work.absolute()
    donor = control()
    require(not args.work.is_relative_to(args.product) and not args.product.is_relative_to(args.work),
            "Source and owned work must be disjoint.")
    if args.mode == "bootstrap":
        bootstrap(args, donor)
    elif args.mode == "contracts":
        contracts(args, donor)
    elif args.mode == "retain":
        retain(args, donor)
    else:
        phase(args, donor)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
