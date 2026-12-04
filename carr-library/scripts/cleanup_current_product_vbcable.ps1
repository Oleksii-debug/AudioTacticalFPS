# Explicit current-control successor for the newly owned VBCABLE endpoint only.
# The original helper023/ece0 functions remain unchanged and are only reused.
# This entry has no installer, trust, stop, reboot, registry-delete or extra target.
param()
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
Set-StrictMode -Version Latest
if ($args.Count -ne 0 -or -not $IsWindows -or $env:GITHUB_ACTIONS -cne 'true' -or
    $env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or $env:RUNNER_OS -cne 'Windows') {
    throw 'The exact owned service cleanup requires this disposable hosted Windows receiver.'
}
$runnerRoot = [IO.Path]::GetFullPath($env:RUNNER_TEMP).TrimEnd('\') + '\'
$work = [IO.Path]::GetFullPath($env:PROCESS_NATIVE_WORK)
$evidence = [IO.Path]::GetFullPath($env:PROCESS_NATIVE_EVIDENCE)
$helperScripts = Join-Path ([IO.Path]::GetFullPath($env:CURRENT_PRODUCT_HELPERS)) 'carr-library/scripts'
$PythonExecutable = [IO.Path]::GetFullPath($env:PROCESS_NATIVE_PYTHON)
$sourcePython = [IO.Path]::GetFullPath($env:PROCESS_SOURCE_PYTHON)
$controller = [IO.Path]::GetFullPath($env:CURRENT_PRODUCT_NVDA_CONTROLLER)
if (-not $work.StartsWith($runnerRoot, [StringComparison]::OrdinalIgnoreCase) -or
    -not $evidence.StartsWith($runnerRoot, [StringComparison]::OrdinalIgnoreCase) -or
    -not $PythonExecutable.StartsWith($runnerRoot, [StringComparison]::OrdinalIgnoreCase) -or
    -not $sourcePython.StartsWith($runnerRoot, [StringComparison]::OrdinalIgnoreCase) -or
    $env:GITHUB_SHA -cne '023ae371d42e5ea43ffcec931ff1a79437132387' -or
    $env:HELPER_SOURCE_COMMIT -cne $env:GITHUB_SHA -or
    $env:CONTROL_COMMIT -cnotmatch '^[0-9a-f]{40}$') {
    throw 'The cleanup inputs are not the separate current control and original helper checkouts.'
}
$audioReceipt = Join-Path $evidence 'nvda-audio.json'
$serviceDirectory = Join-Path $evidence 'owned-service'
if (-not (Test-Path -LiteralPath (Join-Path $serviceDirectory 'cleanup.request.json') -PathType Leaf)) {
    throw 'The exact source-bound outer cleanup owner did not retain its creation request.'
}
# The Python outer owner holds this script, the exact helper and its process
# bridge through whole-family settlement. Do not dot-source the old preparer:
# it contains an independent install/default-Scream entry, which is not selected.
. (Join-Path $helperScripts 'vbcable_audio.ps1')

function Save-AudioReceipt($receipt) {
    $receipt | ConvertTo-Json -Depth 8 | Set-Content -Encoding utf8 -LiteralPath $audioReceipt
}
function Assert-CurrentServiceDeadline($Clock) {
    if ($Clock.clock -cne 'WINDOWS_QPC' -or $Clock.maximum_seconds -ne 15 -or
        $Clock.frequency -ne [Diagnostics.Stopwatch]::Frequency -or
        $Clock.started_ticks -lt 0 -or
        $Clock.deadline_ticks - $Clock.started_ticks -ne 15 * $Clock.frequency) {
        throw 'The original post-package QPC deadline changed.'
    }
    [long]$tick = [Diagnostics.Stopwatch]::GetTimestamp()
    if ($tick -lt $Clock.started_ticks -or $tick -ge $Clock.deadline_ticks) {
        throw 'The original post-package 15-second deadline expired.'
    }
    return $tick
}
function Write-CurrentServiceHandoff($Receipt, $Clock) {
    $record = [ordered]@{
        schema = 'resonance-owned-vbcable-service-handoff/1'
        phase = 'finalize'
        control = $env:CONTROL_COMMIT
        helper_commit = $env:HELPER_SOURCE_COMMIT
        run_id = $env:GITHUB_RUN_ID
        run_attempt = $env:GITHUB_RUN_ATTEMPT
        work_directory = $work
        deadline = $Clock
        package_removal_receipt = $Receipt.package_removal.owner.receipt
        baseline_phase = $Receipt.service_baseline.phase_receipt
    }
    $raw = [Text.UTF8Encoding]::new($false).GetBytes((ConvertTo-Json -InputObject $record -Depth 8 -Compress))
    if ($raw.Length -gt 65536) { throw 'The exact service handoff exceeded its bound.' }
    $path = Join-Path $serviceDirectory 'finalize.handoff.json'
    $stream = $null; $first = $null
    try {
        $stream = [IO.FileStream]::new($path, [IO.FileMode]::CreateNew,
            [IO.FileAccess]::Write, [IO.FileShare]::None)
        $stream.Write($raw, 0, $raw.Length)
        $stream.Flush($true)
    } catch { $first = $_ }
    finally { Close-VbCableResources @($stream) $first }
    if ($null -ne $first) { throw $first }
    $null = Assert-CurrentServiceDeadline $Clock
}
function Invoke-CurrentServicePhase([string]$Phase) {
    if ($Phase -cnotin @('owned-service-baseline', 'owned-service-finalize')) {
        throw 'Only the two literal current service phases are available.'
    }
    & $sourcePython -I -B -X utf8 $controller --phase $Phase --product $env:CURRENT_PRODUCT_ROOT --helpers $env:CURRENT_PRODUCT_HELPERS --evidence $evidence --control-commit $env:CONTROL_COMMIT
    [int]$code = $LASTEXITCODE
    $path = Join-Path $evidence ($Phase + '.json')
    $file = Get-VbCableFile $path
    if ($file.bytes -lt 1 -or $file.bytes -gt 8388608) { throw 'The complete service phase original is missing or oversized.' }
    $record = [IO.File]::ReadAllText($path) | ConvertFrom-Json
    if ($record.schema -cne 'resonance-current-product-nvda-qualification/1' -or
        $record.phase -cne $Phase -or $record.control -cne $env:CONTROL_COMMIT -or
        $record.run_id -cne $env:GITHUB_RUN_ID -or $record.run_attempt -cne $env:GITHUB_RUN_ATTEMPT -or
        $record.helpers.commit -cne $env:HELPER_SOURCE_COMMIT -or
        (ConvertTo-Json -InputObject $record.identity_before -Depth 8 -Compress) -cne
        (ConvertTo-Json -InputObject $record.identity_after -Depth 8 -Compress)) {
        throw 'The service phase is not this source-bound current attempt.'
    }
    $operation = $record.owned_service_observation
    if ($operation.family_settlement -cne 'SETTLED' -or
        -not ($operation.original_receipts_rechecked -is [bool]) -or -not $operation.original_receipts_rechecked) {
        throw 'The exact service worker and its retained originals have no positive settlement.'
    }
    [ordered]@{ code = $code; record = $record; operation = $operation; phase_receipt = $file }
}
function Wait-CurrentVbCableRegistrySettlement($Owned, $Clock) {
    $observations = [Collections.Generic.List[object]]::new()
    [double]$elapsed = 0
    $status = 'RESIDUE_AT_DEADLINE'
    while ($observations.Count -lt 64) {
        [long]$before = [Diagnostics.Stopwatch]::GetTimestamp()
        $elapsed = ($before - $Clock.started_ticks) / [double]$Clock.frequency
        if ($before -lt $Clock.started_ticks -or $before -ge $Clock.deadline_ticks) { break }
        $servicePresent = Test-Path -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Services\VBAudioVACMME'
        $softwarePresent = Test-Path -LiteralPath ('HKLM:\SYSTEM\CurrentControlSet\Control\Class\' + $Owned.driver_key)
        [long]$after = [Diagnostics.Stopwatch]::GetTimestamp()
        $elapsed = ($after - $Clock.started_ticks) / [double]$Clock.frequency
        $observations.Add([ordered]@{
            elapsed_seconds = $elapsed; service_key_present = [bool]$servicePresent
            software_key_present = [bool]$softwarePresent; qpc_ticks = $after })
        if ($after -lt $Clock.started_ticks -or $after -ge $Clock.deadline_ticks) { break }
        if (-not $servicePresent -and -not $softwarePresent) {
            $status = 'OBSERVED_ABSENCE'
            break
        }
        [double]$remaining = ($Clock.deadline_ticks - $after) / [double]$Clock.frequency
        [int]$milliseconds = [Math]::Min(250, [Math]::Floor(1000 * $remaining))
        if ($milliseconds -gt 0) { Start-Sleep -Milliseconds $milliseconds }
    }
    [ordered]@{
        schema = 1; status = $status; maximum_seconds = 15
        maximum_observations = 64; elapsed_seconds = $elapsed
        observations = @($observations.ToArray()); deadline = $Clock
        additional_removal = 'SEPARATELY_RECORDED_EXACT_SERVICE_FINALIZATION'
        scope = 'EXACT_PREVIOUSLY_OWNED_SERVICE_AND_SOFTWARE_KEYS'
    }
}

function Remove-CurrentOwnedVbCableEndpoint($Receipt) {
    if ($Receipt.preparation -cne 'ordinary_signed_vbcable_pack46_x64_driver' -or
        $Receipt.run_id -cne $env:GITHUB_RUN_ID -or $Receipt.run_attempt -cne $env:GITHUB_RUN_ATTEMPT -or
        $Receipt.work_directory -cne $work -or $Receipt.initial_state -cne 'ABSENT' -or
        -not ($Receipt.install_started -is [bool])) {
        throw 'Refusing VBCABLE cleanup without exact current-run ownership.'
    }
    $pending = Join-Path $work 'vbcable-cleanup-pending.json'
    if (Test-Path -LiteralPath $pending -PathType Leaf) {
        $state = [IO.File]::ReadAllText($pending) | ConvertFrom-Json
        if ($state.schema -ne 1 -or $state.status -cne 'SETTLED' -or
            $state.source_commit -cne $env:GITHUB_SHA -or $state.run_id -cne $env:GITHUB_RUN_ID -or
            $state.run_attempt -cne $env:GITHUB_RUN_ATTEMPT -or $state.work_directory -cne $work) {
            throw 'An exact native command owner remains unconfirmed; retaining its device and package.'
        }
        $request = Get-VbCableFile $state.request.path
        if ($request.path -cne $state.request.path -or $request.bytes -ne $state.request.bytes -or
            $request.sha256 -cne $state.request.sha256 -or
            [IO.Path]::GetDirectoryName($request.path) -cne $work -or
            [IO.Path]::GetFileName($request.path) -cnotmatch '^vbcable-(kernel-[0-3]|install|remove-device|delete-package)\.log\.request\.json$') {
            throw 'The retained cleanup marker no longer identifies its exact owned command.'
        }
        $response = $request.path.Substring(0, $request.path.Length - '.request.json'.Length) + '.process.json'
        $null = Get-VbCableSettlement $response $request.path (Join-Path $helperScripts 'windows_prerequisite_command.py')
    }
    $primary = $null; $baselinePrimary = $null
    try {
        if (-not $Receipt.install_started) {
            Assert-VbCableAbsent (Get-VbCableInventory)
            $Receipt | Add-Member -NotePropertyName cleanup -NotePropertyValue 'PASS_NO_INSTALL' -Force
            return
        }
        if ($null -eq $Receipt.ownership -or @($Receipt.device_ids).Count -ne 1 -or
            $Receipt.device_ids[0] -cne $Receipt.ownership.device_id -or
            @($Receipt.initial_device_ids) -ccontains $Receipt.ownership.device_id) {
            throw 'The partial installation has no complete new-device ownership; retaining it.'
        }
        $owned = $Receipt.ownership
        $actual = Get-VbCableOwnership $owned.device_id -AllowUnhealthy
        Assert-VbCableOwnershipEqual $owned $actual
        Assert-VbCableExclusivePackage $owned.package.published_inf $owned.device_id
        $baseline = Invoke-CurrentServicePhase 'owned-service-baseline'
        $Receipt | Add-Member -NotePropertyName service_baseline -NotePropertyValue ([ordered]@{
            phase_receipt = $baseline.phase_receipt
            status = $baseline.operation.status
            ordinary_cleanup_admission = $baseline.operation.ordinary_cleanup_admission
            worker_receipt = $baseline.operation.worker_receipt
        }) -Force
        if ($baseline.operation.ordinary_cleanup_admission -ceq 'EXACT_ORDINARY_SCOPE_AND_SINGLE_SERVICE_FINALIZATION') {
            if ($baseline.code -ne 0 -or $baseline.record.status -cne 'COMPLETE_BASELINE' -or
                $baseline.operation.native_result.status -cne 'COMPLETE_BASELINE' -or
                -not $baseline.operation.native_result.all_opened_handles_closed -or
                -not $baseline.operation.native_result.handle_closes_within_deadline -or
                -not $baseline.operation.native_result.completed_within_deadline) {
                throw 'The complete service baseline is inconsistent.'
            }
        } elseif ($baseline.operation.ordinary_cleanup_admission -ceq 'EXACT_ORDINARY_SCOPE_ONLY_AFTER_FRESH_LEGACY_READMISSION') {
            if ($baseline.code -eq 0 -or $baseline.record.status -cne 'FAIL' -or
                $baseline.operation.baseline_failure_class -cne 'COMPLETE_TECHNICAL_READ_FAILURE' -or
                -not $baseline.operation.native_result.all_opened_handles_closed -or
                -not $baseline.operation.native_result.handle_closes_within_deadline -or
                -not $baseline.operation.native_result.completed_within_deadline) {
                throw 'A failed baseline has no narrowly retained ordinary-cleanup authority.'
            }
            $baselinePrimary = [System.Management.Automation.ErrorRecord]::new(
                [InvalidOperationException]::new([string]$baseline.operation.error),
                'CurrentServiceBaselineFailure', [Management.Automation.ErrorCategory]::ReadError, $null)
        } else {
            throw ('The service baseline refused all cleanup: ' + [string]$baseline.operation.error)
        }
        # No failed observation overrides a contradictory identity. The receiver
        # permits only a fully decoded technical API failure here, after its
        # actual handles/worker settled. Re-admit the original exact legacy
        # device/package predicates before any ordinary command in either case.
        $actual = Get-VbCableOwnership $owned.device_id -AllowUnhealthy
        Assert-VbCableOwnershipEqual $owned $actual
        Assert-VbCableExclusivePackage $owned.package.published_inf $owned.device_id
        $pnputil = Join-Path $env:SystemRoot 'System32\pnputil.exe'
        $removed = Invoke-VbCableProcess $pnputil @('/remove-device', $owned.device_id) (Join-Path $work 'vbcable-remove-device.log') 30
        $Receipt | Add-Member -NotePropertyName device_removal -NotePropertyValue $removed -Force
        if ($removed.exit_code -ne 0 -or
            @(Get-CimInstance Win32_PnPEntity | Where-Object { $_.PNPDeviceID -ceq $owned.device_id }).Count -ne 0) {
            throw 'The exact owned VBCABLE device was not removed normally.'
        }
        # Recheck package bytes after device removal, then ask Windows to delete
        # this one published INF without /force, /uninstall, wildcard or reboot.
        $package = Get-VbCablePackageEvidence $owned.package.published_inf
        if ((ConvertTo-Json -InputObject $package -Depth 8 -Compress) -cne
            (ConvertTo-Json -InputObject $owned.package -Depth 8 -Compress)) { throw 'The owned package changed during cleanup.' }
        Assert-VbCableExclusivePackage $owned.package.published_inf $owned.device_id
        $deleted = Invoke-VbCableProcess $pnputil @('/delete-driver', $owned.package.published_inf) (Join-Path $work 'vbcable-delete-package.log') 30
        [long]$packageReturnTicks = [Diagnostics.Stopwatch]::GetTimestamp()
        $Receipt | Add-Member -NotePropertyName package_removal -NotePropertyValue $deleted -Force
        if ($deleted.exit_code -eq 0) {
            # The one original 15-second allowance begins here, immediately
            # after positive package-command settlement, before receipt work.
            [long]$started = $packageReturnTicks
            [long]$frequency = [Diagnostics.Stopwatch]::Frequency
            $clock = [ordered]@{ clock = 'WINDOWS_QPC'; frequency = $frequency
                started_ticks = $started; deadline_ticks = $started + 15 * $frequency; maximum_seconds = 15 }
            $Receipt | Add-Member -NotePropertyName service_finalization_deadline -NotePropertyValue $clock -Force
            if ($null -eq $baselinePrimary) {
                Save-AudioReceipt $Receipt
                Write-CurrentServiceHandoff $Receipt $clock
                $finalized = Invoke-CurrentServicePhase 'owned-service-finalize'
                $Receipt | Add-Member -NotePropertyName service_finalization -NotePropertyValue ([ordered]@{
                    phase_receipt = $finalized.phase_receipt
                    status = $finalized.operation.status
                    worker_receipt = $finalized.operation.worker_receipt
                    disposition = $finalized.operation.native_result.disposition
                    delete_calls = $finalized.operation.native_result.delete_calls
                }) -Force
                if ($finalized.code -ne 0 -or $finalized.record.status -cne 'READY_FOR_ORIGINAL_ABSENCE_GATE' -or
                    $finalized.operation.native_result.status -cne 'READY_FOR_ORIGINAL_ABSENCE_GATE' -or
                    -not $finalized.operation.native_result.all_opened_handles_closed -or
                    -not $finalized.operation.native_result.handle_closes_within_deadline -or
                    -not $finalized.operation.native_result.completed_within_deadline -or
                    -not $finalized.operation.native_result.absence_gate_authorized) {
                    throw ('The single owned service finalization failed: ' + [string]$finalized.operation.error)
                }
            } else {
                $Receipt | Add-Member -NotePropertyName service_finalization -NotePropertyValue ([ordered]@{
                    status = 'NOT_ATTEMPTED'; reason = 'EARLIER_TECHNICAL_BASELINE_FAILURE'; delete_calls = 0
                }) -Force
            }
            $null = Assert-CurrentServiceDeadline $clock
            $settlement = Wait-CurrentVbCableRegistrySettlement $owned $clock
            $Receipt | Add-Member -NotePropertyName cleanup_registry_settlement -NotePropertyValue $settlement -Force
            if ($settlement.status -cne 'OBSERVED_ABSENCE') {
                throw (New-VbCableCleanupMismatch $deleted $owned)
            }
        }
        if ($deleted.exit_code -ne 0) { throw (New-VbCableCleanupMismatch $deleted $owned) }
        $null = Assert-CurrentServiceDeadline $clock
        $packageCount = @(Get-WindowsDriver -Online | Where-Object { $_.Driver -ceq $owned.package.published_inf }).Count
        $servicePresent = Test-Path -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Services\VBAudioVACMME'
        $softwarePresent = Test-Path -LiteralPath ('HKLM:\SYSTEM\CurrentControlSet\Control\Class\' + $owned.driver_key)
        [long]$finalTicks = [Diagnostics.Stopwatch]::GetTimestamp()
        $Receipt | Add-Member -NotePropertyName cleanup_final_absence -NotePropertyValue ([ordered]@{
            published_inf = $owned.package.published_inf; matching_packages = $packageCount
            service_key_present = [bool]$servicePresent; software_key_present = [bool]$softwarePresent
            qpc_ticks = $finalTicks; frequency = $clock.frequency
        }) -Force
        $null = Assert-CurrentServiceDeadline $clock
        if ($packageCount -ne 0 -or $servicePresent -or $softwarePresent) {
            throw (New-VbCableCleanupMismatch $deleted $owned)
        }
        if ($null -ne $baselinePrimary) { throw $baselinePrimary }
        $Receipt | Add-Member -NotePropertyName cleanup -NotePropertyValue 'PASS' -Force
    } catch {
        $primary = $_
        if ($null -ne $baselinePrimary -and $primary -ne $baselinePrimary) {
            $baselinePrimary.Exception.Data['CURRENT_ORDINARY_CLEANUP_SECONDARY'] = $primary.Exception.ToString()
            $primary = $baselinePrimary
        }
        $Receipt | Add-Member -NotePropertyName cleanup -NotePropertyValue 'FAIL' -Force
        $Receipt | Add-Member -NotePropertyName cleanup_error -NotePropertyValue $primary.Exception.ToString() -Force
        throw $primary
    } finally {
        try { Save-AudioReceipt $Receipt }
        catch {
            if ($null -eq $primary) { throw }
            Write-Warning ('Saving owned cleanup failure also failed: ' + $_.Exception.Message)
        }
    }
}

if (-not (Test-Path -LiteralPath $audioReceipt -PathType Leaf)) {
    throw 'The explicit successor has no original audio ownership receipt.'
}
$existing = @(Get-CimInstance Win32_Process -Filter "Name = 'nvda.exe' OR Name = 'nvda_noUIAccess.exe' OR Name = 'nvda_slave.exe'")
if ($existing.Count -ne 0) { throw 'An NVDA process remains; endpoint cleanup is refused.' }
$receipt = [IO.File]::ReadAllText($audioReceipt) | ConvertFrom-Json
if ($receipt.preparation -cne 'ordinary_signed_vbcable_pack46_x64_driver') {
    throw 'The explicit successor selects only the newly owned VBCABLE preparation.'
}
Remove-CurrentOwnedVbCableEndpoint $receipt
