"""Exercise the literal online bootstrap in the actual Windows PowerShell host.

This build-only probe downloads nothing and runs no installer. It checks the
shipped streaming hash with module autoload disabled, rejects changed bytes,
and verifies every remaining required cmdlet in a child with a poisoned inherited
module path. The nested download-job preamble is exercised as a real Start-Job.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def fragments(template):
    lines = [line for line in template.splitlines() if "powershell.exe" in line]
    if len(lines) != 1 or '-Command "' not in lines[0] or not lines[0].endswith('"'):
        raise ValueError("The literal Windows bootstrap command is missing.")
    command = lines[0].split('-Command "', 1)[1][:-1]
    prefix = command.split("$kit=", 1)[0]
    nested = command.split("-ScriptBlock {param($url,$path) ", 1)[1].split("Invoke-WebRequest", 1)[0]
    if "function Hash(" not in prefix or "PSModulePath" not in prefix or "PSModulePath" not in nested:
        raise ValueError("The bootstrap lacks the isolated hash or module-path preamble.")
    return prefix, nested


def _run(executable, script, environment):
    process = subprocess.run(
        [str(executable), "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script],
        env=environment, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        encoding="utf-8", errors="replace", timeout=60, check=False)
    return process


def probe(template, parent):
    if sys.platform != "win32":
        raise RuntimeError("This native bootstrap probe requires Windows.")
    executable = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    if not executable.is_file():
        raise RuntimeError("The supplied bootstrap's Windows PowerShell host is missing.")
    prefix, nested = fragments(template)
    with tempfile.TemporaryDirectory(prefix=".resonance-bootstrap-probe-", dir=parent) as temporary:
        root = Path(temporary)
        subject = root / "дані-λ.bin"
        raw = bytes(range(256)) * 4096 + b"bootstrap hash boundary"
        subject.write_bytes(raw)
        expected = hashlib.sha256(raw).hexdigest()
        environment = {key: value for key, value in os.environ.items() if key.upper() != "PSMODULEPATH"}
        environment.update(PSMODULEPATH=str(root / "unavailable-parent-modules"),
                           RESONANCE_HASH_PROBE=str(subject))
        # No PowerShell module can supply the hash implementation in this run.
        hashing = ("$PSModuleAutoLoadingPreference='None';"
                   "function Get-FileHash {throw 'The unavailable legacy command was called.'};"
                   + prefix
                   + "$observed=Hash $env:RESONANCE_HASH_PROBE;"
                   + "if($observed -cne '" + expected + "'){exit 17};"
                   + "$s=[IO.File]::Open($env:RESONANCE_HASH_PROBE,[IO.FileMode]::Open,"
                     "[IO.FileAccess]::ReadWrite,[IO.FileShare]::None);$s.Dispose();"
                     "[Console]::WriteLine($observed)")
        result = _run(executable, hashing, environment)
        if result.returncode or result.stdout.strip() != expected:
            raise RuntimeError("Windows bootstrap streaming SHA256 failed: " + result.stderr[-8192:])
        subject.write_bytes(b"changed bytes must be rejected")
        changed = _run(executable, hashing, environment)
        if changed.returncode != 17:
            raise RuntimeError("Windows bootstrap did not reject changed input bytes.")
        commands = ("Get-Item", "Test-Path", "Join-Path", "New-Item", "Copy-Item", "Remove-Item",
                    "Write-Host", "Out-Null", "Start-Job", "Wait-Job", "Receive-Job",
                    "Stop-Job", "Remove-Job", "Invoke-WebRequest")
        names = ",".join("'" + name + "'" for name in commands)
        lookup = (prefix
                  + "if($PSVersionTable.PSEdition -ne 'Desktop' -or $PSVersionTable.PSVersion.Major -ne 5)"
                    "{throw 'The probe did not use Windows PowerShell 5.'};"
                  + "$null=Get-Command -Name " + names + " -CommandType Cmdlet -ErrorAction Stop;"
                  + "$job=Start-Job -ScriptBlock {" + nested
                  + "$null=Get-Command Invoke-WebRequest -CommandType Cmdlet -ErrorAction Stop;'CHILD_READY'};"
                    "try {$null=Wait-Job -Job $job -Timeout 20;"
                    "if($job.State -ne 'Completed'){throw 'Bootstrap download host did not complete.'};"
                    "$value=Receive-Job -Job $job -ErrorAction Stop;"
                    "if($value -cne 'CHILD_READY'){throw 'Bootstrap download host did not verify.'};"
                    "[Console]::WriteLine('MODULES_PASS')}"
                    "finally {Stop-Job -Job $job -ErrorAction SilentlyContinue;"
                    "Remove-Job -Job $job -Force -ErrorAction SilentlyContinue}")
        result = _run(executable, lookup, environment)
        if result.returncode or result.stdout.strip() != "MODULES_PASS":
            raise RuntimeError("Windows bootstrap cmdlet discovery failed: " + result.stderr[-8192:])
    return dict(status="PASS", host="WindowsPowerShell-5", streaming_sha256="PASS",
                changed_bytes_rejected="PASS", hash_handles_closed="PASS",
                isolated_system_modules="PASS", nested_download_host="PASS",
                network="NOT_USED", installation="NOT_RUN")
