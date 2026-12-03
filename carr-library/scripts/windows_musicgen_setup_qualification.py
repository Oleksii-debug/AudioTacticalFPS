"""Two actual MusicGen GUI processes inside one standard-installed CORE.

The caller is the ordinary installer lifecycle gate, before repair/uninstall.
Only the qualified runtime ZIP is relocated; no model, application or inference
is replaced. Runtime builder identity stays separate from the final app source.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
import traceback
import uuid

CHECKOUT = Path(__file__).resolve().parents[1]
SCHEMA = "res05-standard-installed-musicgen/1"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def load(relative):
    name = "_musicgen_join_" + Path(relative).stem
    spec = importlib.util.spec_from_file_location(name, CHECKOUT / relative)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def read(path, maximum=1024 * 1024):
    with Path(path).open("rb") as stream:
        raw = stream.read(maximum + 1)
    require(0 < len(raw) <= maximum, "A native MusicGen observation exceeds its allowance.")
    return json.loads(raw.decode("utf-8-sig"))


def write(path, value):
    with Path(path).open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")


def print_phase_log_tails(evidence):
    """Expose bounded original child diagnostics without changing the verdict."""
    maximum = 64 * 1024

    def stamp(value):
        return (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns, value.st_ctime_ns)

    for name in ("setup.log", "generation.log"):
        path = evidence / name
        try:
            try:
                before = path.lstat()
            except FileNotFoundError:
                continue
            require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
                    and not getattr(before, "st_file_attributes", 0) & 0x400,
                    "The owned phase log is not an independent ordinary file.")
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
            with os.fdopen(fd, "rb") as stream:
                require(stamp(os.fstat(stream.fileno())) == stamp(before),
                        "The phase log changed while opening.")
                stream.seek(max(0, before.st_size - maximum))
                value = stream.read(maximum + 1)
                require(len(value) == min(before.st_size, maximum)
                        and stamp(os.fstat(stream.fileno())) == stamp(before)
                        and stamp(path.lstat()) == stamp(before),
                        "The phase log changed during its bounded read.")
            print(json.dumps({"native_phase_log": {
                "name": name, "original_bytes": before.st_size,
                "displayed_bytes": len(value),
                "scope": "FULL" if before.st_size <= maximum else "TAIL_ONLY",
                "displayed_sha256": hashlib.sha256(value).hexdigest(),
                "text_encoding": "UTF-8; invalid bytes displayed with backslash escapes",
                "text": value.decode("utf-8", errors="backslashreplace")}},
                ensure_ascii=False, sort_keys=True), flush=True)
        except Exception as error:
            # Diagnostic failure never replaces the original failed verdict.
            print(json.dumps({"native_phase_log_unavailable": {
                "name": name, "error": type(error).__name__ + ": " + str(error)}},
                ensure_ascii=False, sort_keys=True), flush=True)


def host_powershell():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetSystemDirectoryW.argtypes = (wintypes.LPWSTR, wintypes.UINT)
    kernel.GetSystemDirectoryW.restype = wintypes.UINT
    path = ctypes.create_unicode_buffer(32768)
    count = kernel.GetSystemDirectoryW(path, len(path))
    require(0 < count < len(path), "The actual System32 directory is unavailable.")
    result = Path(path.value) / "WindowsPowerShell/v1.0/powershell.exe"
    require(result.is_file(), "The native Windows firewall controller is missing.")
    return result


FIREWALL = r'''
param([ValidateSet('configure','remove')][string]$Mode,
      [string]$Plan,[string]$Evidence)
$ErrorActionPreference='Stop'
$inputPlan=Get-Content -LiteralPath $Plan -Raw -Encoding UTF8 | ConvertFrom-Json
if ($inputPlan.schema -cne 'res05-owned-program-egress/1' -or
    $inputPlan.prefix -cnotmatch '^Res05-User-[0-9]+-[0-9]+-[a-f0-9]{32}$' -or
    @($inputPlan.programs).Count -ne 5) { throw 'Invalid owned MusicGen egress plan.' }
$names=@(0..4 | ForEach-Object { $inputPlan.prefix + '-' + $_ })
if ($Mode -ceq 'remove') {
    foreach ($name in $names) {
        $present=@(Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue)
        if ($present.Count -gt 1) { throw 'An owned firewall rule name is ambiguous.' }
        if ($present.Count -eq 1) {
            Remove-NetFirewallRule -Name $name -ErrorAction Stop
        }
    }
    if (@(Get-NetFirewallRule -Name $names -ErrorAction SilentlyContinue).Count -ne 0) {
        throw 'Owned MusicGen egress rules did not finish removal.'
    }
    exit 0
}
if (@(Get-NetFirewallProfile | Where-Object { $_.Enabled -ne 'True' }).Count -ne 0) {
    throw 'All existing firewall profiles must be enabled before qualification.'
}
$rules=@()
$probes=@()
for ($index=0;$index -lt 5;$index++) {
    $program=(Resolve-Path -LiteralPath $inputPlan.programs[$index]).Path
    $name=$names[$index]
    if (@(Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue).Count -ne 0) {
        throw 'Refusing an existing firewall rule.'
    }
    New-NetFirewallRule -Name $name -DisplayName $name -Direction Outbound -Action Block -Program $program -Profile Any -Enabled True | Out-Null
    $active=@(Get-NetFirewallRule -Name $name -PolicyStore ActiveStore -ErrorAction Stop)
    $filters=@($active | Get-NetFirewallApplicationFilter -ErrorAction Stop)
    if ($active.Count -ne 1 -or $filters.Count -ne 1 -or
        $active[0].Enabled -ne 'True' -or $active[0].Direction -ne 'Outbound' -or
        $active[0].Action -ne 'Block' -or $filters[0].Program -ine $program) {
        throw 'The exact native program outbound block is not active.'
    }
    $rules+=@{name=$name;program=$program;direction='Outbound';action='Block';enabled=$true}
}
$negative=@'
import json,socket,sys
connection=socket.socket()
connection.settimeout(2)
try:
    connection.connect(('1.1.1.1',443))
except OSError as error:
    print(json.dumps({'status':'DENIED','python':sys.executable,'error':type(error).__name__}))
else:
    raise SystemExit('FAIL: actual interpreter connected under the required outbound block')
finally:
    connection.close()
'@
# Probe the three actual console interpreters. FFmpeg and pythonw rules are
# verified above; this does not claim a native syscall trace or machine sandbox.
foreach ($program in @($inputPlan.programs[0],$inputPlan.programs[1],$inputPlan.programs[2])) {
    $output=& $program -I -S -B -X utf8 -c $negative
    $exitCode=$LASTEXITCODE
    if ($exitCode -ne 0) { throw 'An actual owned interpreter outbound probe failed.' }
    $observed=$output | ConvertFrom-Json
    if ($observed.status -cne 'DENIED' -or $observed.python -ine $program) {
        throw 'The outbound probe does not belong to the declared interpreter.'
    }
    $probes+=@{program=$program;exit_code=$exitCode;status='DENIED';observed=$observed}
}
@{schema='res05-owned-program-egress/1';status='ENFORCED';prefix=$inputPlan.prefix;
  rules=$rules;negative_probes=$probes;
  scope='Five exact native program rules and three actual Python connect probes';
  native_syscall_trace='NOT_MEASURED';machine_wide_sandbox='NOT_CLAIMED'} |
  ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $Evidence -Encoding UTF8
'''


def child(command, *, cwd, log, env, timeout):
    # Reuse the actual existing owned-process lifecycle without a second owner
    # implementation or an untracked subprocess on timeout.
    owner = load("scripts/windows_standard_installer_smoke.py")
    with Path(log).open("xb") as output:
        try:
            process = owner.JobProcess([str(item) for item in command], cwd=cwd, env=env,
                stdin_pipe=False, stdout=output, stderr=output)
        except owner.AudioCleanupPending as error:
            owner.wait_cleanup_owner(error.cleanup_owner)
            raise
        try:
            deadline = time.monotonic() + timeout
            result = process.wait(timeout=timeout)
            owner.wait_owned_tree(process, deadline=deadline)
        finally:
            owner.stop_owned_process(process)
    return result


def environment(private):
    launcher = load("packaging/native-launcher/probe_installed_windows.py")
    value = launcher.profile_environment(private)
    for key in tuple(value):
        upper = key.upper()
        if (upper.startswith(("PYTHON", "PIP_", "AWS_", "AZURE_", "GOOGLE_"))
                or upper.endswith(("_TOKEN", "_PROXY"))
                or upper in ("GH_TOKEN", "GITHUB_TOKEN", "SSLKEYLOGFILE")):
            value.pop(key, None)
    value.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1",
                 HF_HUB_DISABLE_TELEMETRY="1", ORT_DISABLE_TELEMETRY="1",
                 PIP_NO_INDEX="1", DO_NOT_TRACK="1", PYTHONUTF8="1")
    return value


def qualify(args):
    report = {"schema": SCHEMA, "status": "FAIL",
        "application_source_commit": args.source_commit,
        "bundle_manifest_sha256": args.bundle_manifest_sha256,
        "standard_installed_product": "PENDING",
        "physical_keyboard": "NOT_RUN", "nvda": "NOT_RUN", "listening": "NOT_RUN",
        "multi_hour_neural_generation": "NOT_RUN", "native_syscall_trace": "NOT_MEASURED"}
    started = time.monotonic()
    args.evidence.mkdir(parents=False, exist_ok=False)
    firewall_started, cleanup, native_handle = False, None, None
    plan_path = args.evidence / "egress-plan.json"
    firewall_path = args.evidence / "musicgen-egress.ps1"
    try:
        require(sys.platform == "win32" and sys.flags.isolated and sys.dont_write_bytecode
                and sys.flags.utf8_mode, "Use installed Windows Python with -I -B -X utf8.")
        require(re.fullmatch("[0-9a-f]{40}", args.source_commit) is not None
                and args.source_commit == os.environ.get("GITHUB_SHA"),
                "Use this workflow's immutable final application source.")
        require(re.fullmatch("[0-9a-f]{64}", args.bundle_manifest_sha256) is not None,
                "Require the exact transferred CORE manifest hash.")
        desktop = load("scripts/windows_installed_desktop_smoke.py")
        args.bundle, observed = desktop.admit(args)
        require(observed == args.bundle_manifest_sha256,
                "The actual standard installation differs from the transferred CORE.")
        ui_probe = load("scripts/windows_musicgen_setup_smoke.py")
        native_handle = ui_probe.admit_native_runtime(args.bundle, report)
        report["installed_program"] = str(args.bundle)
        report["installed_python"] = str(Path(sys.executable).resolve(strict=True))
        from carr_library.audio import musicgen_setup
        from carr_library.audio.jobs import checked_directory, regular_file
        from carr_library.audio.model_manifest import LocalModelManifest
        from carr_library.runtime_settings import EngineProfileStore
        selected = musicgen_setup.plan()["runtime"]
        report["runtime_builder_binding"] = selected
        source = args.runtime_archive.resolve(strict=True)
        runner = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
        require(source.is_relative_to(runner) and source.name == "MusicGenRuntime-Windows-x64.zip"
                and not source.is_relative_to(args.bundle)
                and not source.is_relative_to(CHECKOUT),
                "Only the explicitly acquired owned runtime ZIP may be relocated.")
        checked_directory(source.parent)
        before = regular_file(source)
        require(before.st_nlink == 1 and before.st_size == selected["archive_bytes"]
                and sha(source) == selected["archive_sha256"],
                "The actual runtime ZIP differs from the installed application's hard pin.")
        args.work.mkdir(parents=False, exist_ok=False)
        private = args.work / "private"
        private.mkdir()
        acquisition = args.work / "selected-runtime"
        acquisition.mkdir()
        archive = acquisition / source.name
        require(source.stat().st_dev == acquisition.stat().st_dev,
                "Acquire the runtime ZIP on the same owned volume as standard lifecycle work.")
        source.rename(archive)
        require(not os.path.lexists(source) and sha(archive) == selected["archive_sha256"],
                "Runtime relocation did not preserve the qualified ZIP.")
        builder = runner / "res05-musicgen-windows-0f16"
        require(not os.path.lexists(builder), "The original runtime-builder workspace is still present.")
        report["original_paths_absent"] = [str(source), str(builder)]
        env = environment(private)
        helper = CHECKOUT / "scripts/windows_musicgen_setup_smoke.py"
        common = [Path(sys.executable), "-I", "-B", "-X", "utf8", helper,
                  "--bundle", args.bundle, "--source-commit", args.source_commit,
                  "--work", private, "--archive", archive, "--ffmpeg", args.ffmpeg,
                  "--retired-path", source, "--retired-path", builder]
        setup_report = args.evidence / "setup.json"
        setup_exit = child([*common, "setup", "--report", setup_report],
            cwd=CHECKOUT, log=args.evidence / "setup.log", env=env, timeout=2460)
        report["setup_exit"] = setup_exit
        require(setup_exit == 0, "Actual native MusicGen setup failed; preserve its original log.")
        setup = read(setup_report)
        require(setup["status"] == "PASS" and setup["phase"] == "setup"
                and setup["setup"] == "PASS" and setup["ui_path"] == "PASS"
                and setup["native_file_picker"] == "PASS" and setup["setup_executable_launches"] == 0,
                "Actual setup must finish through native file pickers with no executable launches.")
        component = Path(setup["profile"]["manifest_path"]).parent.resolve(strict=True)
        require(component.parent == (private / "relocated-components").resolve(strict=True),
                "Setup registered a component outside its selected new parent.")
        retained = args.work / "retained-input"
        retained.mkdir()
        archive.rename(retained / archive.name)
        require(not os.path.lexists(archive), "Retire the selected acquisition path before the second process.")
        programs = [Path(sys.executable).resolve(strict=True), Path(sys._base_executable).resolve(strict=True),
                    (component / "runtime/python.exe").resolve(strict=True),
                    (component / "runtime/pythonw.exe").resolve(strict=True), args.ffmpeg.resolve(strict=True)]
        require(len({str(path).casefold() for path in programs}) == 5
                and programs[1] == (args.bundle / "runtime/python.exe").resolve(strict=True),
                "The egress identity must include the standard CORE's actual base interpreter.")
        for path in programs:
            require(regular_file(path).st_nlink == 1, "A native program unexpectedly has another file link.")
        prefix = "Res05-User-" + os.environ["GITHUB_RUN_ID"] + "-" + os.environ["GITHUB_RUN_ATTEMPT"] + "-" + uuid.uuid4().hex
        write(plan_path, {"schema": "res05-owned-program-egress/1", "prefix": prefix,
                         "programs": [str(path) for path in programs]})
        firewall_path.write_text(FIREWALL, encoding="utf-8", newline="\n")
        ps = [host_powershell(), "-NoLogo", "-NoProfile", "-NonInteractive",
              "-ExecutionPolicy", "Bypass", "-File", firewall_path]
        cleanup = [*ps, "-Mode", "remove", "-Plan", plan_path, "-Evidence", args.evidence / "egress.json"]
        firewall_started = True
        exit_code = child([*ps, "-Mode", "configure", "-Plan", plan_path,
                           "-Evidence", args.evidence / "egress.json"],
            cwd=args.work, log=args.evidence / "egress-configure.log", env=env, timeout=90)
        require(exit_code == 0, "The actual offline generation rules/probes did not complete.")
        egress = read(args.evidence / "egress.json")
        require(egress["status"] == "ENFORCED" and egress["prefix"] == prefix
                and len(egress["rules"]) == 5 and len(egress["negative_probes"]) == 3
                and {row["program"].casefold() for row in egress["negative_probes"]}
                    == {str(path).casefold() for path in programs[:3]}
                and {row["program"].casefold() for row in egress["rules"]}
                    == {str(path).casefold() for path in programs}
                and all(row["status"] == "DENIED" and row["exit_code"] == 0
                        for row in egress["negative_probes"]),
                "The actual egress observations do not cover all executed native programs.")
        generation_report = args.evidence / "generation.json"
        generation_exit = child([*common, "generate", "--setup-report", setup_report,
                                "--report", generation_report],
            cwd=CHECKOUT, log=args.evidence / "generation.log", env=env, timeout=960)
        report["generation_exit"] = generation_exit
        require(generation_exit == 0, "The separate saved-profile native generation failed.")
        generation = read(generation_report)
        for value in (setup, generation):
            require(value["schema"] == "res05-installed-musicgen-setup-generation/1"
                    and value["status"] == value["ui_path"] == value["native_file_picker"] == "PASS"
                    and value["application_source_commit"] == args.source_commit
                    and value["bundle_manifest_sha256"] == args.bundle_manifest_sha256
                    and value["runtime_builder_binding"] == selected
                    and value["native_runtime_admission"] == report["native_runtime_admission"]
                    and value["private_native_directory"] == report["private_native_directory"]
                    and value.get("native_runtime_retained_through_ui") is True,
                    "A native phase belongs to another application or runtime identity.")
        require(generation["phase"] == "generate" and generation["generation"] == "PASS"
                and generation["profile"] == setup["profile"]
                and generation["profile"]["name"] == "Music"
                and generation["native_ffmpeg_selection"]["status"] == "PASS"
                and Path(generation["native_ffmpeg_selection"]["path"]).resolve(strict=True) == programs[-1]
                and len(generation["worker_launches"]) == 1,
                "Generation must use the persisted literal profile and actual selected FFmpeg.")
        profile = EngineProfileStore(private / "library").snapshot().profile(setup["profile"]["id"])
        model = LocalModelManifest.load(profile.manifest_path, engine="musicgen",
                                         expected_sha256=profile.manifest_sha256)
        inventory = model.verify(require_complete=True, require_unlinked=True)
        require(inventory == generation["current_model_inventory"],
                "The relocated runtime/model changed after actual native generation.")
        require(sha(args.bundle / "bundle-manifest.json") == args.bundle_manifest_sha256
                and sha(retained / archive.name) == selected["archive_sha256"]
                and not any(os.path.lexists(path) for path in (source, builder, archive)),
                "The transferred CORE, qualified ZIP or retired-path boundary changed.")
        report.update(status="PASS", standard_installed_product="PASS",
            actual_native_setup="PASS", restarted_saved_profile_generation="PASS",
            native_ffmpeg_picker="PASS", selected_profile_name="Music",
            actual_neural_seconds=2, worker_launches=1, setup_executable_launches=0,
            runtime_model_inventory=inventory,
            audio=generation["audio"], music_provenance=generation["music_provenance"],
            native_program_egress="ENFORCED", configured_native_programs=5,
            actual_python_denial_probes=3, selected_archive_absent_before_restart=True,
            qualified_zip_retained_at=str(retained / archive.name),
            observations={name: sha(args.evidence / name) for name in
                          ("setup.json", "generation.json", "egress.json", "setup.log", "generation.log")})
    except BaseException as error:
        report.update(status="FAIL", error=type(error).__name__ + ": " + str(error),
                      traceback=traceback.format_exc())
    finally:
        if firewall_started:
            try:
                result = child(cleanup, cwd=args.work, log=args.evidence / "egress-cleanup.log",
                               env=env, timeout=45)
                report["owned_egress_cleanup"] = "PASS" if result == 0 else "FAIL"
                require(result == 0, "Owned MusicGen egress rules did not finish removal.")
            except BaseException as error:
                report.update(status="FAIL", owned_egress_cleanup="FAIL",
                              cleanup_error=type(error).__name__ + ": " + str(error))
        if native_handle is not None:
            try:
                native_handle.close()
                report["private_native_handle_closed"] = True
            except BaseException as error:
                report.update(status="FAIL", native_cleanup_error=type(error).__name__ + ": " + str(error))
        report["seconds"] = time.monotonic() - started
        write(args.evidence / "qualification.json", report)
        if report["status"] == "FAIL":
            print_phase_log_tails(args.evidence)
        print(json.dumps(report, ensure_ascii=False, sort_keys=True, allow_nan=False), flush=True)
    return 0 if report["status"] == "PASS" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bundle", "runtime-archive", "ffmpeg", "work", "evidence"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--bundle-manifest-sha256", required=True)
    args = parser.parse_args()
    for name in ("bundle", "runtime_archive", "ffmpeg", "work", "evidence"):
        setattr(args, name, getattr(args, name).absolute())
    return qualify(args)


if __name__ == "__main__":
    raise SystemExit(main())
