"""Finite ordinary-child contracts for the exact PowerShell phase function.

Actual phase and cleanup function definitions are extracted with PowerShell's
real parser. The phase uses the original read-only Get-VbCableFile. The refused
baseline exercises the real cleanup function with inert ownership/phase stubs;
all device/service boundaries fail if reached. The complete script entry,
preparation, driver APIs, service mutation, model and product GUI are never run.
The existing source gate owns this test process family. Each fixed PowerShell
child has a 30-second limit and writes only within its canonical temporary root.
PowerShell 7 is an explicit test prerequisite; absence is a failure, never a skip.
"""
from __future__ import annotations

from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "scripts/cleanup_current_product_vbcable.ps1"
HELPER_COMMIT = "023ae371d42e5ea43ffcec931ff1a79437132387"
HELPER_BLOB = "ece0ea4366c1da1a4d83b3744640887bf257cbc7"
CONTROL = "c" * 40
OUTPUT_CAP = 128 * 1024
SOURCE_CAP = 512 * 1024
TIMEOUT = 30
RESULT_PREFIX = "OWNED_SERVICE_PHASE_FIXTURE "

CHILD = r"""
import argparse
import json
import os
from pathlib import Path
import sys

parser = argparse.ArgumentParser()
parser.add_argument("--phase", choices=("owned-service-baseline", "owned-service-finalize"), required=True)
parser.add_argument("--product", required=True)
parser.add_argument("--helpers", required=True)
parser.add_argument("--evidence", required=True)
parser.add_argument("--control-commit", required=True)
args = parser.parse_args()
settings = json.loads(Path(os.environ["SCM_PHASE_FIXTURE_CONFIG"]).read_bytes())
assert args.phase == "owned-service-baseline"
assert str(Path(args.evidence).resolve(strict=True)) == settings["evidence"]
assert args.product == os.environ["CURRENT_PRODUCT_ROOT"]
assert args.helpers == os.environ["CURRENT_PRODUCT_HELPERS"]
assert args.control_commit == os.environ["CONTROL_COMMIT"]
print("FINITE_PHASE_STDOUT", flush=True)
print("FINITE_PHASE_STDERR", file=sys.stderr, flush=True)
target = Path(args.evidence) / (args.phase + ".json")
if settings["receipt"] == "valid":
    identity = {"explicit_inert_fixture": True}
    record = {
        "schema": "resonance-current-product-nvda-qualification/1",
        "phase": args.phase,
        "status": "COMPLETE_BASELINE" if settings["exit_code"] == 0 else "FAIL",
        "control": args.control_commit,
        "run_id": os.environ["GITHUB_RUN_ID"],
        "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"],
        "helpers": {"commit": os.environ["HELPER_SOURCE_COMMIT"]},
        "identity_before": identity,
        "identity_after": identity,
        "owned_service_observation": {
            "family_settlement": "SETTLED",
            "original_receipts_rechecked": True,
            "error": None if settings["exit_code"] == 0 else "finite original native reason",
        },
    }
    raw = (json.dumps(record, ensure_ascii=True) + "\n").encode("ascii")
    with target.open("xb") as stream:
        assert stream.write(raw) == len(raw)
elif settings["receipt"] == "malformed":
    with target.open("xb") as stream:
        assert stream.write(b'{"unfinished":') == 14
else:
    assert settings["receipt"] == "missing"
raise SystemExit(settings["exit_code"])
"""

HARNESS = r"""
param(
    [Parameter(Mandatory)][string]$SourceFile,
    [Parameter(Mandatory)][string]$HelperFile,
    [Parameter(Mandatory)][string]$PythonPath,
    [Parameter(Mandatory)][string]$FixtureController,
    [Parameter(Mandatory)][string]$EvidenceDirectory
)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
Set-StrictMode -Version Latest
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
if ($PSVersionTable.PSVersion.Major -ne 7) {
    throw 'These ordinary source contracts require PowerShell 7.'
}
function Get-ExactFunctionBlock([string]$File, [string]$Name) {
    $tokens = $null; $parseErrors = $null
    $tree = [Management.Automation.Language.Parser]::ParseFile(
        $File, [ref]$tokens, [ref]$parseErrors)
    if (@($parseErrors).Count -ne 0) { throw 'The complete source has a PowerShell parse error.' }
    $found = @($tree.FindAll({
        param($item)
        $item -is [Management.Automation.Language.FunctionDefinitionAst]
    }, $true) | Where-Object { $_.Name -ceq $Name })
    if ($found.Count -ne 1) { throw 'Exactly one original function definition is required.' }
    return [ScriptBlock]::Create($found[0].Extent.Text)
}
$sourceBefore = (Get-FileHash -LiteralPath $SourceFile -Algorithm SHA256).Hash.ToLowerInvariant()
$helperBefore = (Get-FileHash -LiteralPath $HelperFile -Algorithm SHA256).Hash.ToLowerInvariant()
# Dot-source each extracted definition in this harness scope. Running the whole
# production cleanup script, or defining these inside a transient helper scope,
# would exercise a different operation.
. (Get-ExactFunctionBlock $HelperFile 'Get-VbCableFile')
. (Get-ExactFunctionBlock $SourceFile 'Invoke-CurrentServicePhase')
$sourcePython = $PythonPath
$controller = $FixtureController
$evidence = $EvidenceDirectory
$results = @()
$failure = $null
try {
    $results = @(Invoke-CurrentServicePhase 'owned-service-baseline')
} catch {
    $failure = $_
}
$notes = [ordered]@{}
if ($null -ne $failure) {
    foreach ($key in @('CURRENT_SERVICE_PHASE_EXIT', 'CURRENT_SERVICE_NATIVE_ERROR',
                       'CURRENT_SERVICE_PHASE_READ_SECONDARY')) {
        if ($failure.Exception.Data.Contains($key)) {
            $notes[$key] = $failure.Exception.Data[$key]
        }
    }
}
$mapping = $results.Count -eq 1 -and $results[0] -is [Collections.IDictionary]
$summary = $null
if ($mapping) {
    $summary = [ordered]@{
        code = $results[0].code
        schema = $results[0].record.schema
        phase = $results[0].record.phase
        status = $results[0].record.status
        family_settlement = $results[0].operation.family_settlement
        original_receipts_rechecked = $results[0].operation.original_receipts_rechecked
        phase_receipt = $results[0].phase_receipt
    }
}
$sourceAfter = (Get-FileHash -LiteralPath $SourceFile -Algorithm SHA256).Hash.ToLowerInvariant()
$helperAfter = (Get-FileHash -LiteralPath $HelperFile -Algorithm SHA256).Hash.ToLowerInvariant()
$result = [ordered]@{
    schema = 'ordinary-owned-service-phase-fixture/1'
    powershell_major = $PSVersionTable.PSVersion.Major
    powershell_version = $PSVersionTable.PSVersion.ToString()
    function_name = 'Invoke-CurrentServicePhase'
    helper_function = 'Get-VbCableFile'
    source_before = $sourceBefore; source_after = $sourceAfter
    helper_before = $helperBefore; helper_after = $helperAfter
    result_count = $results.Count; result_is_mapping = [bool]$mapping
    returned = $summary
    threw = $null -ne $failure
    error_id = if ($null -ne $failure) { [string]$failure.FullyQualifiedErrorId } else { $null }
    error_message = if ($null -ne $failure) { [string]$failure.Exception.Message } else { $null }
    error_data = $notes
}
[Console]::Out.WriteLine('OWNED_SERVICE_PHASE_FIXTURE ' + (ConvertTo-Json -InputObject $result -Depth 8 -Compress))
exit 0
"""


# Reuse only the parser/prologue, then load the actual cleanup and receipt writer.
# No production script entry, Windows cmdlet, service API or command bridge runs.
BASELINE_HARNESS = HARNESS[:HARNESS.index("# Dot-source each extracted definition")] + r"""
. (Get-ExactFunctionBlock $SourceFile 'Remove-CurrentOwnedVbCableEndpoint')
. (Get-ExactFunctionBlock $SourceFile 'Save-AudioReceipt')
$work = $EvidenceDirectory
$audioReceipt = Join-Path $work 'nvda-audio.json'
$script:ordinaryCalls = 0
$script:ownershipCalls = 0
$script:equalityCalls = 0
$script:exclusiveCalls = 0
$script:phaseCalls = [Collections.Generic.List[string]]::new()
$script:ownedFixture = [pscustomobject]@{
    device_id = 'ROOT\MEDIA\0007'
    package = [pscustomobject]@{ published_inf = 'oem7.inf' }
}
function Get-VbCableOwnership([string]$DeviceId, [switch]$AllowUnhealthy) {
    $script:ownershipCalls++
    if ($DeviceId -cne $script:ownedFixture.device_id -or -not $AllowUnhealthy) {
        throw 'The finite ownership arguments changed.'
    }
    return $script:ownedFixture
}
function Assert-VbCableOwnershipEqual($Expected, $Actual) {
    $script:equalityCalls++
    if ((ConvertTo-Json -InputObject $Expected -Depth 8 -Compress) -cne
        (ConvertTo-Json -InputObject $script:ownedFixture -Depth 8 -Compress) -or
        (ConvertTo-Json -InputObject $Actual -Depth 8 -Compress) -cne
        (ConvertTo-Json -InputObject $script:ownedFixture -Depth 8 -Compress)) {
        throw 'The finite ownership identity changed.'
    }
}
function Assert-VbCableExclusivePackage([string]$PublishedInf, [string]$DeviceId) {
    $script:exclusiveCalls++
    if ($PublishedInf -cne 'oem7.inf' -or $DeviceId -cne 'ROOT\MEDIA\0007') {
        throw 'The finite exclusive arguments changed.'
    }
}
function Invoke-CurrentServicePhase([string]$Phase) {
    $script:phaseCalls.Add($Phase)
    if ($Phase -cne 'owned-service-baseline') { throw 'A finalizer was reached after a refused baseline.' }
    [ordered]@{
        code = 0
        record = [pscustomobject]@{ status = 'FAIL' }
        phase_receipt = [ordered]@{ explicit_inert_fixture = $true }
        operation = [pscustomobject]@{
            status = 'FAIL'
            ordinary_cleanup_admission = 'REFUSED'
            worker_receipt = [ordered]@{ explicit_inert_fixture = $true }
            error = 'finite original baseline refusal'
            native_result = [pscustomobject]@{
                status = 'FAIL'; all_opened_handles_closed = $true
                handle_closes_within_deadline = $true; completed_within_deadline = $true
            }
        }
    }
}
function Invoke-VbCableProcess {
    $script:ordinaryCalls++
    throw 'No ordinary device or package command may run in this inert fixture.'
}
function Get-CimInstance { throw 'No Windows device query may run in this inert fixture.' }
function Get-WindowsDriver { throw 'No Windows package query may run in this inert fixture.' }
function Get-VbCablePackageEvidence { throw 'No package query may follow a refused baseline.' }
function Write-CurrentServiceHandoff { throw 'No finalization handoff may follow a refused baseline.' }
function Wait-CurrentVbCableRegistrySettlement { throw 'No registry poll may follow a refused baseline.' }
function Assert-CurrentServiceDeadline { throw 'No finalization clock may follow a refused baseline.' }
function Get-VbCableInventory { throw 'No inventory query may run in this inert fixture.' }
function Assert-VbCableAbsent { throw 'No absence predicate may run in this inert fixture.' }
$receipt = [pscustomobject]@{
    preparation = 'ordinary_signed_vbcable_pack46_x64_driver'
    run_id = $env:GITHUB_RUN_ID; run_attempt = $env:GITHUB_RUN_ATTEMPT
    work_directory = $work; initial_state = 'ABSENT'; install_started = $true
    ownership = $script:ownedFixture; device_ids = @($script:ownedFixture.device_id)
    initial_device_ids = @()
}
$results = @()
$failure = $null
try { $results = @(Remove-CurrentOwnedVbCableEndpoint $receipt) }
catch { $failure = $_ }
$saved = [IO.File]::ReadAllText($audioReceipt) | ConvertFrom-Json
$result = [ordered]@{
    schema = 'ordinary-owned-service-phase-fixture/1'
    powershell_major = $PSVersionTable.PSVersion.Major
    powershell_version = $PSVersionTable.PSVersion.ToString()
    function_name = 'Remove-CurrentOwnedVbCableEndpoint'
    helper_function = 'Save-AudioReceipt'
    source_before = $sourceBefore
    source_after = (Get-FileHash -LiteralPath $SourceFile -Algorithm SHA256).Hash.ToLowerInvariant()
    helper_before = $helperBefore
    helper_after = (Get-FileHash -LiteralPath $HelperFile -Algorithm SHA256).Hash.ToLowerInvariant()
    result_count = $results.Count; result_is_mapping = $false; returned = $null
    threw = $null -ne $failure
    error_message = if ($null -ne $failure) { [string]$failure.Exception.Message } else { $null }
    ordinary_calls = $script:ordinaryCalls
    ownership_calls = $script:ownershipCalls
    equality_calls = $script:equalityCalls
    exclusive_calls = $script:exclusiveCalls
    phase_calls = @($script:phaseCalls.ToArray())
    saved = $saved
}
[Console]::Out.WriteLine('OWNED_SERVICE_PHASE_FIXTURE ' + (ConvertTo-Json -InputObject $result -Depth 10 -Compress))
exit 0
"""


def bounded(path, maximum):
    with path.open("rb") as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise AssertionError("An ordinary fixture exceeded its fixed file/output allowance.")
    return raw


def source_inputs():
    source = SOURCE.resolve(strict=True)
    helpers = Path(os.environ["CURRENT_PRODUCT_HELPERS"]).resolve(strict=True)
    helper = (helpers / "carr-library/scripts/vbcable_audio.ps1").resolve(strict=True)
    source_raw, helper_raw = bounded(source, SOURCE_CAP), bounded(helper, SOURCE_CAP)
    actual = sha1(b"blob " + str(len(helper_raw)).encode("ascii") + b"\0" + helper_raw).hexdigest()
    if actual != HELPER_BLOB:
        raise AssertionError("The read-only helper is not the exact immutable helper023 source.")
    if os.name == "nt":
        executable = Path(os.environ["ProgramFiles"]) / "PowerShell/7/pwsh.exe"
        executable = executable.resolve(strict=True)
    else:
        selected = shutil.which("pwsh")
        if selected is None:
            raise AssertionError("The complete source gate requires its existing PowerShell 7 tool.")
        executable = Path(selected).resolve(strict=True)
    return source, helper, helpers, executable, source_raw, helper_raw


class OwnedServicePhasePowerShellContracts(unittest.TestCase):
    def run_case(self, receipt, exit_code, *, refused_baseline=False):
        source, helper, helpers, executable, source_raw, helper_raw = source_inputs()
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve(strict=True)
            evidence = root / "evidence"
            evidence.mkdir()
            product = root / "explicit-inert-product"
            product.mkdir()
            child, harness, config = root / "finite_child.py", root / "phase_harness.ps1", root / "case.json"
            child.write_text(CHILD, encoding="utf-8", newline="\n")
            harness.write_text(BASELINE_HARNESS if refused_baseline else HARNESS,
                               encoding="utf-8", newline="\n")
            config.write_text(json.dumps({"receipt": receipt, "exit_code": exit_code,
                                         "evidence": str(evidence)}, ensure_ascii=True), encoding="ascii")
            environment = {key: value for key, value in os.environ.items()
                           if key not in ("GITHUB_TOKEN", "GH_TOKEN", "ACTIONS_RUNTIME_TOKEN")}
            environment.update(CONTROL_COMMIT=CONTROL, HELPER_SOURCE_COMMIT=HELPER_COMMIT,
                GITHUB_RUN_ID="700000001", GITHUB_RUN_ATTEMPT="1",
                CURRENT_PRODUCT_ROOT=str(product), CURRENT_PRODUCT_HELPERS=str(helpers),
                SCM_PHASE_FIXTURE_CONFIG=str(config), PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
            stdout_path, stderr_path = root / "powershell.stdout", root / "powershell.stderr"
            command = [str(executable), "-NoLogo", "-NoProfile", "-NonInteractive", "-File", str(harness),
                       "-SourceFile", str(source), "-HelperFile", str(helper),
                       "-PythonPath", str(Path(sys.executable).resolve(strict=True)),
                       "-FixtureController", str(child), "-EvidenceDirectory", str(evidence)]
            with stdout_path.open("xb") as stdout, stderr_path.open("xb") as stderr:
                completed = subprocess.run(command, cwd=root, env=environment,
                    stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                    timeout=TIMEOUT, check=False)
            stdout = bounded(stdout_path, OUTPUT_CAP)
            stderr = bounded(stderr_path, OUTPUT_CAP)
            self.assertEqual(completed.returncode, 0, (stdout + b"\n" + stderr).decode("utf-8", "replace"))
            rows = [line[len(RESULT_PREFIX):] for line in stdout.decode("utf-8").splitlines()
                    if line.startswith(RESULT_PREFIX)]
            self.assertEqual(len(rows), 1, "One complete actual PowerShell fixture result is required.")
            report = json.loads(rows[0])
            self.assertEqual(report["schema"], "ordinary-owned-service-phase-fixture/1")
            self.assertEqual(report["powershell_major"], 7)
            self.assertEqual(report["function_name"], "Remove-CurrentOwnedVbCableEndpoint"
                             if refused_baseline else "Invoke-CurrentServicePhase")
            self.assertEqual(report["helper_function"], "Save-AudioReceipt"
                             if refused_baseline else "Get-VbCableFile")
            self.assertEqual(report["source_before"], sha256(source_raw).hexdigest())
            self.assertEqual(report["source_after"], report["source_before"])
            self.assertEqual(report["helper_before"], sha256(helper_raw).hexdigest())
            self.assertEqual(report["helper_after"], report["helper_before"])
            self.assertEqual(bounded(source, SOURCE_CAP), source_raw)
            self.assertEqual(bounded(helper, SOURCE_CAP), helper_raw)
            if refused_baseline:
                self.assertNotIn(b"FINITE_PHASE_STDOUT", stdout)
                self.assertNotIn(b"FINITE_PHASE_STDERR", stdout)
                saved = bounded(evidence / "nvda-audio.json", OUTPUT_CAP)
                self.assertEqual(json.loads(saved.decode("utf-8-sig")), report["saved"])
            else:
                self.assertIn(b"FINITE_PHASE_STDOUT", stdout)
                self.assertIn(b"FINITE_PHASE_STDERR", stdout)
            self.assertEqual(stderr, b"")
            target = evidence / "owned-service-baseline.json"
            receipt_raw = bounded(target, OUTPUT_CAP) if target.exists() else None
            if report["returned"] is not None:
                actual = report["returned"]["phase_receipt"]
                self.assertEqual(Path(actual["path"]).resolve(strict=True), target)
                self.assertEqual(actual["bytes"], len(receipt_raw))
                self.assertEqual(actual["sha256"], sha256(receipt_raw).hexdigest())
            return report, receipt_raw

    def test_native_stdout_and_stderr_are_console_text_and_only_one_mapping_is_returned(self):
        report, raw = self.run_case("valid", 0)
        self.assertFalse(report["threw"])
        self.assertEqual(report["result_count"], 1)
        self.assertTrue(report["result_is_mapping"])
        self.assertEqual(report["error_data"], {})
        returned = report["returned"]
        self.assertEqual(returned["code"], 0)
        self.assertEqual(returned["phase"], "owned-service-baseline")
        self.assertEqual(returned["status"], "COMPLETE_BASELINE")
        self.assertEqual(returned["family_settlement"], "SETTLED")
        self.assertIs(returned["original_receipts_rechecked"], True)
        self.assertEqual(json.loads(raw)["phase"], returned["phase"])

    def test_nonzero_exit_stays_primary_when_the_original_receipt_is_missing(self):
        report, raw = self.run_case("missing", 7)
        self.assertIsNone(raw)
        self.assertTrue(report["threw"])
        self.assertEqual(report["result_count"], 0)
        self.assertIn("CurrentServicePhaseExit", report["error_id"])
        self.assertIn("exited 7", report["error_message"])
        self.assertEqual(report["error_data"]["CURRENT_SERVICE_PHASE_EXIT"], 7)
        self.assertTrue(report["error_data"]["CURRENT_SERVICE_PHASE_READ_SECONDARY"])
        self.assertNotIn("CURRENT_SERVICE_NATIVE_ERROR", report["error_data"])

    def test_nonzero_exit_stays_primary_when_the_original_receipt_json_is_malformed(self):
        report, raw = self.run_case("malformed", 7)
        self.assertEqual(raw, b'{"unfinished":')
        self.assertTrue(report["threw"])
        self.assertIn("CurrentServicePhaseExit", report["error_id"])
        self.assertIn("exited 7", report["error_message"])
        self.assertEqual(report["error_data"]["CURRENT_SERVICE_PHASE_EXIT"], 7)
        self.assertTrue(report["error_data"]["CURRENT_SERVICE_PHASE_READ_SECONDARY"])

    def test_zero_exit_keeps_a_malformed_receipt_as_the_primary_error(self):
        report, raw = self.run_case("malformed", 0)
        self.assertEqual(raw, b'{"unfinished":')
        self.assertTrue(report["threw"])
        self.assertEqual(report["result_count"], 0)
        self.assertNotIn("CurrentServicePhaseExit", report["error_id"])
        self.assertNotIn("CURRENT_SERVICE_PHASE_EXIT", report["error_data"])
        self.assertNotIn("CURRENT_SERVICE_PHASE_READ_SECONDARY", report["error_data"])
        self.assertTrue(report["error_message"])

    def test_nonzero_exit_keeps_the_native_reason_separate_from_the_phase_failure(self):
        report, raw = self.run_case("valid", 7)
        self.assertTrue(report["threw"])
        self.assertEqual(report["result_count"], 0)
        self.assertIn("CurrentServicePhaseExit", report["error_id"])
        self.assertIn("exited 7", report["error_message"])
        self.assertEqual(report["error_data"]["CURRENT_SERVICE_PHASE_EXIT"], 7)
        self.assertEqual(report["error_data"]["CURRENT_SERVICE_NATIVE_ERROR"], "finite original native reason")
        self.assertNotIn("CURRENT_SERVICE_PHASE_READ_SECONDARY", report["error_data"])
        self.assertEqual(json.loads(raw)["status"], "FAIL")


    def test_refused_complete_baseline_prevents_every_ordinary_command_and_saves_failure(self):
        report, raw = self.run_case("missing", 0, refused_baseline=True)
        self.assertIsNone(raw)
        self.assertTrue(report["threw"])
        self.assertEqual(report["result_count"], 0)
        self.assertEqual(report["ordinary_calls"], 0)
        self.assertEqual(report["ownership_calls"], 1)
        self.assertEqual(report["equality_calls"], 1)
        self.assertEqual(report["exclusive_calls"], 1)
        self.assertEqual(report["phase_calls"], ["owned-service-baseline"])
        self.assertIn("finite original baseline refusal", report["error_message"])
        saved = report["saved"]
        self.assertEqual(saved["cleanup"], "FAIL")
        self.assertIn("finite original baseline refusal", saved["cleanup_error"])
        self.assertEqual(saved["service_baseline"]["status"], "FAIL")
        self.assertEqual(saved["service_baseline"]["ordinary_cleanup_admission"], "REFUSED")
        self.assertNotIn("device_removal", saved)
        self.assertNotIn("package_removal", saved)
        self.assertNotIn("service_finalization", saved)
        self.assertNotIn("cleanup_final_absence", saved)


if __name__ == "__main__":
    unittest.main()
