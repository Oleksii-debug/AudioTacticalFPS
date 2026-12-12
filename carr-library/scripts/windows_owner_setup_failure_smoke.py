"""Exercise localized setup failures with native Windows CMD and Python.

All inputs are synthetic. Recipe/source checksum refusal happens before the
download stage; the fixture also has an unusable Python URL as a second stop.
The interrupt harness raises KeyboardInterrupt inside the real CLI handler.
It does not claim a physical Ctrl+C key press or any product installation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys


PROJECT = Path(__file__).resolve().parents[1]
SOURCES = (
    "packaging/SetupResonance.cmd.in", "packaging/setup_owner.py",
    "scripts/windows_owner_setup_failure_smoke.py",
    "src/carr_library/__init__.py", "src/carr_library/offline_policy.py",
    "src/carr_library/audio/__init__.py", "src/carr_library/audio/capture_process.py",
    "src/carr_library/audio/capture_types.py", "src/carr_library/audio/windows_job.py",
    "src/carr_library/audio/cleanup.py",
)
FOOTERS = {
    "uk": "Встановлення не завершено. Прочитайте повідомлення вище.",
    "en": "Installation did not complete. Read the message above.",
}
INTERRUPTS = {
    "uk": "Встановлення перервано. Вихідні файли та підготовлену папку програми збережено.",
    "en": "Installation interrupted. Existing inputs and any prepared application folder were retained.",
}
INTERRUPT_HARNESS = b'''import importlib.util, pathlib, sys
path = pathlib.Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("selected_owner_setup", path)
setup = importlib.util.module_from_spec(spec)
exec(compile(path.read_bytes(), str(path), "exec"), setup.__dict__)
def interrupt(*args, **kwargs):
    raise KeyboardInterrupt
setup.prepare = interrupt
raise SystemExit(setup.main(sys.argv[2:]))
'''


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def source_snapshot():
    return {name: {"bytes": len(raw), "sha256": sha(raw),
                   "git_blob": hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()}
            for name in SOURCES for raw in [(PROJECT / name).read_bytes()]}


def source_identity(expected, snapshot):
    require(re.fullmatch(r"[0-9a-f]{40}", expected), "An exact source commit is required.")
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=PROJECT.parent, timeout=15).decode("utf-8").strip()
    require(git("rev-parse", "HEAD") == expected, "The checkout is not the selected source commit.")
    entries = git("ls-tree", "HEAD", "--", *("carr-library/" + name for name in SOURCES))
    blobs = {line.partition("\t")[2]: line.partition("\t")[0].split()[2]
             for line in entries.splitlines()}
    require(blobs == {"carr-library/" + name: row["git_blob"] for name, row in snapshot.items()},
            "A qualification input differs from its exact committed source.")
    return git("rev-parse", "HEAD^{tree}")


def run_owned(command, cwd, environment, evidence, name):
    from carr_library.audio.capture_process import run_process, wait_for_cleanup
    from carr_library.audio.capture_types import AudioBudget, AudioCleanupPending
    try:
        result = run_process(command, cwd=cwd, env=environment, owned_tree=True,
                             allow_failure=True, budget=AudioBudget(timeout=40, max_log_bytes=65536))
    except AudioCleanupPending as error:
        wait_for_cleanup(error)
        raise
    for label, raw in (("stdout", result.stdout), ("stderr", result.stderr)):
        with (evidence / (name + "." + label + ".txt")).open("xb") as stream:
            stream.write(raw)
    return result


def checksum_case(template, work, evidence, language, failure):
    name = language + "-" + failure
    root = work / (name + " Резонанс Ω")
    root.mkdir()
    temporary = root / "Порожні тимчасові файли Ω"
    temporary.mkdir()
    package = root / "Пакет Ω"
    package.mkdir()
    original = b"raise AssertionError('No bootstrap execution is permitted.')\n"
    actual = original if failure == "recipe" else original.replace(b"No bootstrap", b"XX bootstrap")
    recipe = {"files": {"setup_owner.py": {"bytes": len(original), "sha256": sha(original)}},
              "python": {"url": "https://example.invalid/no-download", "bytes": 1, "sha256": "0" * 64}}
    raw = (json.dumps(recipe, sort_keys=True) + "\n").encode("utf-8")
    digest = "0" * 64 if failure == "recipe" else sha(raw)
    files = {"owner-bootstrap.json": raw, "setup_owner.py": actual,
             "SetupResonance.cmd": template.replace(b"__RECIPE_SHA256__", digest.encode())}
    for filename, data in files.items():
        (package / filename).write_bytes(data)
    environment = dict(os.environ, TEMP=str(temporary), TMP=str(temporary))
    command = [str(Path(os.environ["SystemRoot"]) / "System32/cmd.exe"),
               "/d", "/v:on", "/c", ".\\SetupResonance.cmd", "--yes"]
    if language == "en":
        command.append("--english")
    result = run_owned(command, package, environment, evidence, name)
    stdout, stderr = result.stdout.decode("utf-8"), result.stderr.decode("utf-8")
    expected_error = ("Owner recipe checksum mismatch." if failure == "recipe"
                      else "Owner setup source checksum mismatch.")
    require(result.returncode == 1, "The checksum refusal did not retain exit code 1.")
    require(stdout.splitlines().count(FOOTERS[language]) == 1, "The selected-language CMD footer is absent or repeated.")
    require(FOOTERS["en" if language == "uk" else "uk"] not in stdout,
            "The CMD footer used the other interface language.")
    require(expected_error in stderr, "The original checksum failure diagnostic was not retained.")
    require(not any(line.startswith("1/9.") for line in stdout.splitlines()), "The download stage was entered.")
    require({p.name: p.read_bytes() for p in package.iterdir()} == files, "A synthetic package input changed.")
    require(not list(temporary.iterdir()), "The refused setup created temporary tools or downloads.")
    require(set(p.name for p in root.iterdir()) == {temporary.name, package.name}, "The refused setup created another output.")
    return {"status": "PASS", "language": language, "failure": failure, "exit_code": result.returncode,
            "expected_diagnostic": expected_error, "stdout_sha256": sha(result.stdout),
            "stderr_sha256": sha(result.stderr), "inputs_unchanged": True, "temporary_directory_empty": True,
            "download_stage_entered": False, "fixture_python_url_usable": False,
            "owned_family_cleanup": "CONFIRMED", "seconds": result.elapsed}


def interrupt_case(work, evidence, language):
    name = language + "-interrupt"
    root = work / (name + " Переривання Ω")
    root.mkdir()
    harness = root / "interrupt.py"
    harness.write_bytes(INTERRUPT_HARNESS)
    command = [sys.executable, "-I", "-B", "-X", "utf8", str(harness),
               str(PROJECT / "packaging/setup_owner.py"), "--download", "--package", str(root / "package"),
               "--work", str(root / "work"), "--output", str(root / "application")]
    if language == "en":
        command.extend(("--ui-language", "en"))
    result = run_owned(command, root, dict(os.environ), evidence, name)
    require(result.returncode == 130, "The real CLI did not retain the interrupted exit code.")
    require(result.stdout == b"", "The interrupted CLI emitted unexpected success output.")
    require(result.stderr.decode("utf-8").replace("\r\n", "\n") == INTERRUPTS[language] + "\n",
            "The interrupted CLI did not use the selected language.")
    require({p.name: p.read_bytes() for p in root.iterdir()} == {harness.name: INTERRUPT_HARNESS},
            "The synthetic interruption created or changed setup inputs.")
    return {"status": "PASS", "language": language, "exit_code": result.returncode,
            "synthetic_KeyboardInterrupt": True, "physical_ctrl_c": "NOT_RUN",
            "stderr_sha256": sha(result.stderr), "inputs_unchanged": True,
            "owned_family_cleanup": "CONFIRMED", "seconds": result.elapsed}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    require(sys.platform == "win32", "This qualification requires actual Windows.")
    require(sys.flags.isolated and sys.dont_write_bytecode, "Use Python -I -B -X utf8.")
    work, report = args.work.absolute(), args.report.absolute()
    require(not os.path.lexists(work) and work.parent.is_dir(), "Use a fresh work directory with an existing parent.")
    require(not os.path.lexists(report) and report.parent.is_dir(), "Use a fresh report filename with an existing parent.")
    require(not report.is_relative_to(work), "Keep evidence outside synthetic setup inputs.")
    require(not any(c in str(work) for c in '"&|<>^%!\r\n'), "Use a fixture root without CMD metacharacters.")
    before = source_snapshot()
    tree = source_identity(args.source_commit, before)
    template = (PROJECT / "packaging/SetupResonance.cmd.in").read_bytes()
    require(template.count(b"__RECIPE_SHA256__") == 1 and template.count(b"\n") == template.count(b"\r\n"),
            "The shipped template must have its one recipe token and original CRLF format.")
    sys.path.insert(0, str(PROJECT / "src"))
    work.mkdir()
    result = {"schema": 1, "status": "RUNNING", "source_commit": args.source_commit,
              "source_tree": tree, "source_files": before, "platform": sys.platform,
              "python": sys.version, "cases": [], "product_installation": "NOT_RUN",
              "physical_ctrl_c": "NOT_RUN", "network_trace": "NOT_RUN"}
    try:
        for language in ("uk", "en"):
            for failure in ("recipe", "source"):
                result["cases"].append(checksum_case(template, work, report.parent, language, failure))
            result["cases"].append(interrupt_case(work, report.parent, language))
        require(source_snapshot() == before, "A qualification source file changed during execution.")
        result.update(status="PASS", source_files_unchanged=True)
    except BaseException as error:
        result.update(status="FAIL", error=type(error).__name__ + ": " + str(error))
        raise
    finally:
        with report.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
