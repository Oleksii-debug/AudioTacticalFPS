param(
    [Parameter(Mandatory = $true)][string]$WorkDirectory,
    [Parameter(Mandatory = $true)][string]$EvidenceDirectory,
    [string]$PythonExecutable = $env:NVDA_SOURCE_PYTHON,
    [string]$SourceCommit = $env:GITHUB_SHA,
    [switch]$CleanupAudio
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
. (Join-Path $PSScriptRoot 'wdk_devcon.ps1')

# The official executable replaces an existing NVDA instance on normal launch.
# This preparer therefore runs only on a fresh hosted CI VM and fails before
# invoking the installer if any NVDA process already exists. Never use it on a
# person's desktop or their normal NVDA configuration.
if (-not $IsWindows -or $env:GITHUB_ACTIONS -cne 'true' -or
    $env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or $env:RUNNER_OS -cne 'Windows') {
    throw 'NVDA acceptance preparation requires a disposable GitHub-hosted Windows runner.'
}
$runnerRoot = [IO.Path]::GetFullPath($env:RUNNER_TEMP).TrimEnd('\') + '\'
$work = [IO.Path]::GetFullPath($WorkDirectory)
if (-not $work.StartsWith($runnerRoot, [StringComparison]::OrdinalIgnoreCase) -or
    (-not $CleanupAudio -and (Test-Path -LiteralPath $work))) {
    throw 'Use a new, absent work directory inside RUNNER_TEMP.'
}
function Assert-NoNvdaProcess {
    $existing = @(Get-CimInstance Win32_Process -Filter "Name = 'nvda.exe' OR Name = 'nvda_noUIAccess.exe' OR Name = 'nvda_slave.exe'")
    if ($existing.Count -ne 0) {
        throw 'An NVDA process already exists. No instance or configuration will be replaced.'
    }
}
Assert-NoNvdaProcess
if (-not $CleanupAudio) {
    if ($SourceCommit -cnotmatch '^[0-9a-f]{40}$') {
        throw 'Use an exact product source commit for NVDA preparation.'
    }
    $productCheckout = Split-Path -Parent $PSScriptRoot
    $actualSource = @(& git --no-replace-objects -C $productCheckout rev-parse HEAD)
    if ($LASTEXITCODE -ne 0 -or $actualSource.Count -ne 1 -or
        $actualSource[0] -cne $SourceCommit) {
        throw 'The NVDA preparation checkout differs from the admitted product source.'
    }
}

# GitHub Windows VMs have no render hardware. Give this disposable test VM an
# actual Windows audio endpoint; never replace NVDA's synthesizer or WavePlayer.
# The official VB-CABLE Pack46 archive and all members are pinned. Both exact
# Win10 x64 catalog members must pass the current host's normal kernel policy
# before installation. No trust store or signing policy is changed.
$audioReceipt = Join-Path ([IO.Path]::GetFullPath($EvidenceDirectory)) 'nvda-audio.json'
$audioServiceKey = 'HKLM:\SYSTEM\CurrentControlSet\Services\VBAudioVACMME'
function Save-AudioReceipt($receipt) {
    $receipt | ConvertTo-Json -Depth 8 | Set-Content -Encoding utf8 -LiteralPath $audioReceipt
}
# The pinned SYS reads this native-view DWORD during driver initialization.
# Its default is zero; the vendor installer writes one. Prepare only an absent
# Cable configuration before our first DevCon install, never a live device.
$loopbackParentKey = 'SOFTWARE\VB-Audio'
$loopbackPreferredKey = 'SOFTWARE\VB-Audio\Cable'
$loopbackFallbackKey = 'SYSTEM\CurrentControlSet\Services\VB-Cable'
$loopbackValueName = 'VBAudioCableWDM_LoopBack'
function Get-VbCableDevices {
    @(Get-CimInstance Win32_PnPEntity | Where-Object {
        $_.Service -ceq 'VBAudioVACMME' -or @($_.HardwareID) -ccontains 'VBAudioVACWDM'
    })
}
function Open-LoopbackRegistry {
    [Microsoft.Win32.RegistryKey]::OpenBaseKey(
        [Microsoft.Win32.RegistryHive]::LocalMachine, [Microsoft.Win32.RegistryView]::Registry64)
}
function Save-LoopbackOwnership($receipt) {
    Save-AudioReceipt $receipt
    # Complete the ownership journal before the corresponding registry change.
    $stream = [IO.FileStream]::new($audioReceipt, [IO.FileMode]::Open,
        [IO.FileAccess]::ReadWrite, [IO.FileShare]::Read)
    try { $stream.Flush($true) } finally { $stream.Dispose() }
}
function New-OwnedLoopbackKey($root, [string]$path, $receipt) {
    if (-not ('ResonanceOwnedLoopbackRegistry' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;
using Microsoft.Win32;
using Microsoft.Win32.SafeHandles;
public static class ResonanceOwnedLoopbackRegistry {
    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
    private static extern int RegCreateKeyExW(IntPtr parent, string path, uint reserved,
        string keyClass, uint options, int access, IntPtr security,
        out SafeRegistryHandle result, out uint disposition);
    public static RegistryKey CreateNew(RegistryKey parent, string path) {
        SafeRegistryHandle handle;
        uint disposition;
        // KEY_READ | KEY_WRITE | KEY_WOW64_64KEY; no default registry view.
        int error = RegCreateKeyExW(parent.Handle.DangerousGetHandle(), path, 0,
            null, 0, 0x20019 | 0x20006 | 0x0100, IntPtr.Zero, out handle, out disposition);
        if (error != 0) {
            if (handle != null) handle.Dispose();
            throw new Win32Exception(error, "Cannot create the owned loopback key.");
        }
        if (disposition != 1) {
            handle.Dispose();
            throw new InvalidOperationException("Refusing a pre-existing loopback key.");
        }
        try { return RegistryKey.FromHandle(handle, RegistryView.Registry64); }
        catch { handle.Dispose(); throw; }
    }
}
'@
    }
    $receipt.loopback_registry.pending_key = $path
    Save-LoopbackOwnership $receipt
    $key = [ResonanceOwnedLoopbackRegistry]::CreateNew($root, $path)
    $receipt.loopback_registry.created_keys += $path
    $receipt.loopback_registry.pending_key = $null
    try { Save-LoopbackOwnership $receipt } catch { $key.Dispose(); throw }
    return $key
}
function Initialize-OwnedLoopbackRegistry($receipt) {
    if ((Test-Path -LiteralPath $audioServiceKey) -or @(Get-VbCableDevices).Count -ne 0) {
        throw 'The previously absent VB-CABLE driver appeared before loopback preparation.'
    }
    Assert-NoNvdaProcess
    $root = Open-LoopbackRegistry
    try {
        $software = $root.OpenSubKey('SOFTWARE')
        if ($null -eq $software) { throw 'The existing native SOFTWARE registry root is absent.' }
        $software.Dispose()
        foreach ($path in @($loopbackPreferredKey, $loopbackFallbackKey)) {
            $existing = $root.OpenSubKey($path)
            if ($null -ne $existing) {
                $existing.Dispose()
                throw 'A vendor Cable configuration already exists; it will not be changed.'
            }
        }
        $parent = $root.OpenSubKey($loopbackParentKey)
        $parentExisted = $null -ne $parent
        if ($null -ne $parent) { $parent.Dispose() }
        $receipt.loopback_registry = [ordered]@{
            schema = 1; hive = 'LocalMachine'; view = 'Registry64'
            preferred_key = $loopbackPreferredKey; fallback_key = $loopbackFallbackKey
            value_name = $loopbackValueName; value_kind = 'DWord'; value = 1
            preferred_before = 'ABSENT'; fallback_before = 'ABSENT'
            parent_existed = $parentExisted; created_keys = @(); pending_key = $null
            value_intent = $false; value_written = $false; status = 'PREPARING'
            readback = $null
            cleanup = 'NOT_RUN'; cleanup_error = $null; cleanup_verified_absent = @()
        }
        Save-LoopbackOwnership $receipt
        if (-not $parentExisted) {
            $createdParent = New-OwnedLoopbackKey $root $loopbackParentKey $receipt
            $createdParent.Dispose()
        }
        $key = New-OwnedLoopbackKey $root $loopbackPreferredKey $receipt
        try {
            if ($key.GetValueNames().Count -ne 0 -or $key.GetSubKeyNames().Count -ne 0) {
                throw 'The newly owned Cable key received unexpected data.'
            }
            $receipt.loopback_registry.value_intent = $true
            Save-LoopbackOwnership $receipt
            $key.SetValue($loopbackValueName, [int]1, [Microsoft.Win32.RegistryValueKind]::DWord)
            $key.Flush()
            $actual = $key.GetValue($loopbackValueName, $null,
                [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
            if ($key.GetValueKind($loopbackValueName) -ne [Microsoft.Win32.RegistryValueKind]::DWord -or
                $actual -isnot [int] -or $actual -ne 1 -or $key.GetValueNames().Count -ne 1 -or
                $key.GetSubKeyNames().Count -ne 0) {
                throw 'The exact native loopback DWORD did not retain its prepared value.'
            }
            $receipt.loopback_registry.value_written = $true
            $receipt.loopback_registry.readback = [ordered]@{
                key = $key.Name; view = $key.View.ToString()
                value_kind = $key.GetValueKind($loopbackValueName).ToString(); value = $actual
                before_first_device_install = $true
            }
            $receipt.loopback_registry.status = 'PREPARED'
            Save-LoopbackOwnership $receipt
        } finally { $key.Dispose() }
    } finally { $root.Dispose() }
}
function Remove-OwnedLoopbackRegistry($receipt) {
    # Historical receipts did not prepare registry state and own no such data.
    if ($receipt.PSObject.Properties.Name -cnotcontains 'loopback_registry' -or
        $null -eq $receipt.loopback_registry) { return }
    $journal = $receipt.loopback_registry
    try {
        if ($journal.schema -ne 1 -or $journal.hive -cne 'LocalMachine' -or
            $journal.view -cne 'Registry64' -or $journal.preferred_key -cne $loopbackPreferredKey -or
            $journal.fallback_key -cne $loopbackFallbackKey -or $journal.value_name -cne $loopbackValueName -or
            $journal.value_kind -cne 'DWord' -or $journal.value -ne 1 -or
            $journal.preferred_before -cne 'ABSENT' -or $journal.fallback_before -cne 'ABSENT' -or
            $journal.parent_existed -isnot [bool] -or $journal.value_intent -isnot [bool] -or
            $journal.value_written -isnot [bool]) {
            throw 'The loopback ownership journal does not describe this fixed preparation.'
        }
        $order = @()
        if (-not $journal.parent_existed) { $order += $loopbackParentKey }
        $order += $loopbackPreferredKey
        $created = @($journal.created_keys)
        if ($created.Count -gt $order.Count) { throw 'Unexpected loopback key ownership.' }
        for ($index = 0; $index -lt $created.Count; $index++) {
            if ($created[$index] -cne $order[$index]) { throw 'Loopback key ownership changed.' }
        }
        if ($null -ne $journal.pending_key -and
            ($created.Count -ge $order.Count -or $journal.pending_key -cne $order[$created.Count])) {
            throw 'Unexpected pending loopback key creation.'
        }
        if ($journal.value_written -and -not $journal.value_intent) {
            throw 'Loopback value ownership is inconsistent.'
        }
        # PnP removal can precede the corresponding CIM inventory refresh.
        # Wait only for exact rows already owned by this receipt, never another
        # device, and keep zero devices mandatory before changing registry data.
        $settlementDeadline = [DateTime]::UtcNow.AddSeconds(5)
        do {
            $remainingDevices = @(Get-VbCableDevices)
            if ($remainingDevices.Count -eq 0) { break }
            foreach ($device in $remainingDevices) {
                if ($receipt.installation_started -ne $true -or
                    @($receipt.device_ids) -cnotcontains $device.PNPDeviceID -or
                    $device.Service -cne 'VBAudioVACMME' -or
                    @($device.HardwareID) -cnotcontains 'VBAudioVACWDM') {
                    throw 'A foreign audio device prevents owned registry cleanup.'
                }
            }
            if ([DateTime]::UtcNow -ge $settlementDeadline) {
                throw 'The owned VB-CABLE device remains in CIM after bounded removal settlement.'
            }
            Start-Sleep -Milliseconds 250
        } while ($true)
        $journal.cleanup = 'PENDING'
        Save-LoopbackOwnership $receipt
        $root = Open-LoopbackRegistry
        try {
            if ($null -ne $journal.pending_key) {
                $pending = $root.OpenSubKey($journal.pending_key)
                if ($null -ne $pending) {
                    $pending.Dispose()
                    throw 'A pending key has no confirmed creation ownership; refusing to remove it.'
                }
            }
            for ($index = $created.Count - 1; $index -ge 0; $index--) {
                $path = $created[$index]
                $key = $root.OpenSubKey($path, $true)
                if ($null -ne $key) {
                    try {
                        if ($key.GetSubKeyNames().Count -ne 0) { throw 'An owned key now contains foreign subkeys.' }
                        $names = @($key.GetValueNames())
                        if ($path -ceq $loopbackPreferredKey -and $names.Count -eq 1 -and
                            $names[0] -ceq $loopbackValueName -and $journal.value_intent) {
                            $actual = $key.GetValue($loopbackValueName, $null,
                                [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
                            if ($key.GetValueKind($loopbackValueName) -ne [Microsoft.Win32.RegistryValueKind]::DWord -or
                                $actual -isnot [int] -or $actual -ne 1) {
                                throw 'The owned loopback value changed; it will not be deleted.'
                            }
                            $key.DeleteValue($loopbackValueName, $false)
                        } elseif ($names.Count -ne 0) {
                            throw 'An owned key contains unexpected registry values.'
                        }
                        if ($key.GetValueNames().Count -ne 0 -or $key.GetSubKeyNames().Count -ne 0) {
                            throw 'The owned key is not empty after value cleanup.'
                        }
                    } finally { $key.Dispose() }
                    $root.DeleteSubKey($path, $false)
                }
                $remaining = $root.OpenSubKey($path)
                if ($null -ne $remaining) {
                    $remaining.Dispose()
                    throw 'An owned loopback key remains after cleanup.'
                }
                $journal.cleanup_verified_absent += $path
                Save-LoopbackOwnership $receipt
            }
        } finally { $root.Dispose() }
        $journal.cleanup = 'PASS'
        Save-LoopbackOwnership $receipt
    } catch {
        $primary = $_
        $journal.cleanup = 'FAIL'
        $journal.cleanup_error = $_.Exception.ToString()
        try { Save-AudioReceipt $receipt } catch {
            $primary.Exception.Data['loopback_cleanup_receipt_error'] = $_.Exception.ToString()
        }
        throw $primary
    }
}
function Invoke-OwnedProcess([string]$executablePath, [string[]]$processArguments,
                            [string]$logPath, [int]$seconds = 60) {
    $invoke = @{
        FilePath = $executablePath
        ArgumentList = $processArguments
        PassThru = $true
        RedirectStandardOutput = $logPath
        RedirectStandardError = ($logPath + '.stderr')
    }
    $ownedProcess = Start-Process @invoke
    if (-not $ownedProcess.WaitForExit($seconds * 1000)) {
        & taskkill.exe /PID $ownedProcess.Id /T /F | Out-Null
        throw 'The owned audio preparation process exceeded its deadline.'
    }
    Get-Content -LiteralPath $logPath -ErrorAction SilentlyContinue
    Get-Content -LiteralPath ($logPath + '.stderr') -ErrorAction SilentlyContinue
    if ($ownedProcess.ExitCode -ne 0) {
        throw "The owned audio preparation process failed: $($ownedProcess.ExitCode)"
    }
}
function Remove-OwnedAudioEndpoint {
    if (-not (Test-Path -LiteralPath $audioReceipt -PathType Leaf)) { return }
    $receipt = Get-Content -LiteralPath $audioReceipt -Raw | ConvertFrom-Json
    if ($receipt.run_id -cne $env:GITHUB_RUN_ID -or $receipt.run_attempt -cne $env:GITHUB_RUN_ATTEMPT -or
        $receipt.work_directory -cne $work -or $receipt.initial_state -cne 'ABSENT') {
        throw 'Refusing to remove an audio device not owned by this exact runner attempt.'
    }
    $legacy = $receipt.schema -eq 1 -and $receipt.preparation -ceq 'ordinary_signed_scream_4.0_driver'
    $vbcable = $receipt.schema -eq 2 -and $receipt.preparation -ceq 'ordinary_signed_vbcable_pack46_win10_x64'
    if (-not $legacy -and -not $vbcable) { throw 'Unknown owned audio cleanup contract.' }
    $primaryCleanup = $null
    $cleanupErrors = [Collections.Generic.List[string]]::new()
    try {
    foreach ($instance in @($receipt.device_ids)) {
        $device = Get-PnpDevice -InstanceId $instance -ErrorAction SilentlyContinue
        if ($null -ne $device) {
            $service = Get-PnpDeviceProperty -InstanceId $instance -KeyName 'DEVPKEY_Device_Service' -ErrorAction SilentlyContinue
            $serviceName = if ($null -eq $service) { '' } else { [string]$service.Data }
            if ($legacy) {
                if ($serviceName -cne 'Scream') { throw 'Owned legacy audio device identity changed.' }
            } else {
                $hardware = Get-PnpDeviceProperty -InstanceId $instance -KeyName 'DEVPKEY_Device_HardwareIds'
                if ($receipt.installation_started -ne $true -or
                    @($hardware.Data) -cnotcontains 'VBAudioVACWDM' -or
                    (-not [string]::IsNullOrEmpty($serviceName) -and $serviceName -cne 'VBAudioVACMME')) {
                    throw 'Owned VB-CABLE device identity changed.'
                }
            }
            Invoke-OwnedProcess (Join-Path $env:SystemRoot 'System32\pnputil.exe') @('/remove-device', $instance) (Join-Path $work 'audio-remove.log') 30
            if ($null -ne (Get-PnpDevice -InstanceId $instance -PresentOnly -ErrorAction SilentlyContinue)) {
                throw 'The owned temporary audio device remains present after removal.'
            }
        }
    }
    $legacyOptions = 'HKLM:\SYSTEM\CurrentControlSet\Services\Scream\Options'
    if ($legacy -and (Test-Path -LiteralPath $legacyOptions)) {
        Remove-Item -LiteralPath $legacyOptions -Recurse
    }
    } catch {
        $primaryCleanup = $_
        $cleanupErrors.Add($_.Exception.ToString())
    }
    if ($vbcable) {
        try { Remove-OwnedLoopbackRegistry $receipt } catch {
            if ($null -eq $primaryCleanup) { $primaryCleanup = $_ }
            $cleanupErrors.Add($_.Exception.ToString())
        }
    }
    if ($null -ne $primaryCleanup) {
        $receipt | Add-Member -NotePropertyName cleanup -NotePropertyValue 'FAIL' -Force
        $receipt | Add-Member -NotePropertyName cleanup_errors -NotePropertyValue ($cleanupErrors.ToArray()) -Force
        try { Save-AudioReceipt $receipt } catch {
            $primaryCleanup.Exception.Data['audio_cleanup_receipt_error'] = $_.Exception.ToString()
        }
        throw $primaryCleanup
    }
    $receipt | Add-Member -NotePropertyName cleanup -NotePropertyValue 'PASS' -Force
    Save-AudioReceipt $receipt
}
if ($CleanupAudio) {
    Remove-OwnedAudioEndpoint
    exit 0
}
function Initialize-OwnedAudioEndpoint {
    if ((Test-Path -LiteralPath $audioServiceKey) -or @(Get-VbCableDevices).Count -ne 0) {
        throw 'A VB-CABLE device already exists; no existing audio device will be changed.'
    }
    $audio = [ordered]@{
        schema = 2
        status = 'FAIL'
        preparation = 'ordinary_signed_vbcable_pack46_win10_x64'
        official_source = 'https://vb-audio.com/Cable/'
        download = [ordered]@{
            url = 'https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip'
            bytes = 1324680
            sha256 = 'bc44e8974191a5a2427d6c979e2dab08dbb09925f3f435dfa2f0ba3e45b6eb90'
        }
        work_directory = $work
        initial_state = 'ABSENT'
        capture = 'wasapi-loopback'
        signing_policy = 'UNCHANGED'
        trust_store_changes = 'NOT_RUN'
        vendor_installers_executed = 'NOT_RUN'
        kernel_policy = 'CURRENT_HOST_DEFAULT_WITH_EXPLICIT_KP_AND_MATCHING_CATALOG'
        operating_system = [Environment]::OSVersion.VersionString
        physical_hearing = 'NOT_RUN'
        run_id = $env:GITHUB_RUN_ID
        run_attempt = $env:GITHUB_RUN_ATTEMPT
        files = @()
        signatures = @()
        signtool = $null
        help = $null
        kernel_verifications = @()
        devcon = $null
        installation_started = $false
        loopback_registry = $null
        installed_driver = $null
        device_ids = @()
        device_status = @()
    }
    Save-AudioReceipt $audio
    $receipt = $audio
    $audioDirectory = Join-Path $work 'audio'
    $evidence = Join-Path ([IO.Path]::GetFullPath($EvidenceDirectory)) 'vb-cable-signatures'
    $null = New-Item -ItemType Directory -Path $audioDirectory
    $null = New-Item -ItemType Directory -Path $evidence
    function Emit-Record([string]$kind, [object]$value) {
        $json = ConvertTo-Json -InputObject $value -Depth 16 -Compress
        if ([Text.Encoding]::UTF8.GetByteCount($json) -gt 524288) { throw 'A native audio record exceeded its output bound.' }
        Write-Output ($kind + ' ' + $json)
    }
$inventoryJson = @'
{
  "pin_in.ico": {
    "bytes": 7358,
    "sha256": "934865449455103c1c5997d8220acd160c3891f8a870f8e745b743d12681ac42"
  },
  "pin_out.ico": {
    "bytes": 7358,
    "sha256": "e8728a811e1f1af7d2ba31f77e47d449d5bba091e3e89a0df325ac7a3e67652c"
  },
  "readme.txt": {
    "bytes": 3846,
    "sha256": "f865f3e78e37006d48e56c93f51eff4ca79acda9969854400d79bfa3db38a8d5"
  },
  "vbaudio_cable_2003.cat": {
    "bytes": 8868,
    "sha256": "23a10e3bcd6ffe0de6d3d67830be4c447724b3299e13e954dd6bd2257cf55da1"
  },
  "vbaudio_cable_2003.sys": {
    "bytes": 34024,
    "sha256": "9650e20c38429d4680a7e603ecbe6601914ec4c94f8473112f21515bf53b84cf"
  },
  "vbaudio_cable_vista.cat": {
    "bytes": 8872,
    "sha256": "810b30193a400b1559302c23f81ef8aaadf038b3caf3aff9bf200b59688a2def"
  },
  "vbaudio_cable_vista.sys": {
    "bytes": 34024,
    "sha256": "8b02c26313b75ceb8fb9bd16b6b167cf70d7f3bc977dfc1986c0859f8c72b49f"
  },
  "vbaudio_cable_win7.cat": {
    "bytes": 8868,
    "sha256": "1c38afacf115818c925bc26faf216e3563e85bbc4d6d793e5f76f2aa670d08e7"
  },
  "vbaudio_cable_win7.sys": {
    "bytes": 34024,
    "sha256": "d047e3ee66e3ee023e598232ea22aa28dbb39adeabe818adfb2a72ab738df0b9"
  },
  "vbaudio_cable_xp.cat": {
    "bytes": 8860,
    "sha256": "51434ebbda13caf3c7617ef3035126baacca3e523feaf6828b398d52503d70d2"
  },
  "vbaudio_cable_xp.sys": {
    "bytes": 34024,
    "sha256": "9f9bc80a96cc94c761887749e51d9b4fb7ee6741ce624b8b2f9f85cd2e3fb02e"
  },
  "vbaudio_cable64_2003.cat": {
    "bytes": 8876,
    "sha256": "70f88e34c857c999367eb5b0303e23f5676b15a79ed4054f374749232baa0e3a"
  },
  "vbaudio_cable64_2003.sys": {
    "bytes": 41192,
    "sha256": "5a726f3f1616f587c9f118bf337fd359df3f7cb9fc967a14229d59a31f2a9720"
  },
  "vbaudio_cable64_vista.cat": {
    "bytes": 8880,
    "sha256": "cc17731e91f2f071e4a108bba34a2b8dcb69ea5975f4b9c39fcbc670e5cf15fb"
  },
  "vbaudio_cable64_vista.sys": {
    "bytes": 41192,
    "sha256": "703572fa9e8aa1616e6b2abd36b91a4718de77eadc02ae05ed2c8f304d058afc"
  },
  "vbaudio_cable64_win10.cat": {
    "bytes": 12993,
    "sha256": "5d24c17858b49ad83bb856c66c24c5c2aecdb89cbaae2f8179c15d351124fa9f"
  },
  "vbaudio_cable64_win10.sys": {
    "bytes": 144632,
    "sha256": "7ebcbbe7004d185f7b29613cd27fdc2dd71c1712224b767a74d2f66bdc33a7ef"
  },
  "vbaudio_cable64_win7.cat": {
    "bytes": 8876,
    "sha256": "800b541f06bba3925ba058e7cc7ca837cfd4d845e073309eb2a9d36a2626403a"
  },
  "vbaudio_cable64_win7.sys": {
    "bytes": 41192,
    "sha256": "c7f3be383c81ab9aa642479f95872e40e19a4cfd72d4c8d7de80abc11b713e21"
  },
  "vbaudio_cable64arm_win10.sys": {
    "bytes": 152824,
    "sha256": "85c217af826c2e1d478b52afc7c2248889c8478030d44e8134bd4c23b8915216"
  },
  "VBCABLE_ControlPanel.exe": {
    "bytes": 930848,
    "sha256": "057d0965a633924acbb6bf6f74f3920e7abc65920f56976bb1d8d1e9fb8c43a1"
  },
  "VBCABLE_Setup_x64.exe": {
    "bytes": 937728,
    "sha256": "734c35dfa6d98f48782a451633ceb471166ec70d60482fd89a1123d0ee3c4f41"
  },
  "VBCABLE_Setup.exe": {
    "bytes": 914176,
    "sha256": "01ffc86b623ff3c75a883aa900c0215a89482988e1c8e55988fc0a9fb513dbed"
  },
  "vbMmeCable_2003.inf": {
    "bytes": 4586,
    "sha256": "64b67f80535d92a1a8625b4c9b9f7302ed959cb375947ca993b8cbaf205d3569"
  },
  "vbMmeCable_vista.inf": {
    "bytes": 4142,
    "sha256": "50761a7e817b3a5e96a4eb8e3d31fbc249b0601343dcb732dd3cbe0b0a70f232"
  },
  "vbMmeCable_win7.inf": {
    "bytes": 4138,
    "sha256": "5664f33116c1021f4280cfde1c571554fbb70b5480bd58a4fd53b281cd4f515c"
  },
  "vbMmeCable_xp.inf": {
    "bytes": 4576,
    "sha256": "58d9737fa732c11c8cc52839a3f61ecf2cb2a98a7dfffe423e3e591de7f56d46"
  },
  "vbMmeCable64_2003.inf": {
    "bytes": 4596,
    "sha256": "73aa40eef245da221c6fc6ea3299983421c9a9051df8da7414652304f01bb835"
  },
  "vbMmeCable64_vista.inf": {
    "bytes": 4150,
    "sha256": "340feb0ce66ffb7922595a763bf23d2fec07bed9e50b6cb6327e559174c515d4"
  },
  "vbMmeCable64_win10.inf": {
    "bytes": 11361,
    "sha256": "cecf9181b6c85842d707330efc594824a749a1d9e01db46eba0e60e72f0a66ee"
  },
  "vbMmeCable64_win7.inf": {
    "bytes": 4146,
    "sha256": "da35387ccfe813f5c553bb7e0caf4e67adbb4429e742c2bd3c2014f80e6ec516"
  }
}
'@
$pins = $inventoryJson | ConvertFrom-Json -AsHashtable
function Assert-Ordinary([string]$path) {
    $item = Get-Item -LiteralPath $path -Force
    if (-not ($item -is [IO.FileInfo]) -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'A selected verifier input is not an ordinary file.'
    }
    return $item
}
function Held-Hash([IO.FileStream]$stream) {
    $stream.Position = 0
    $algorithm = [Security.Cryptography.SHA256]::Create()
    try {
        return [BitConverter]::ToString($algorithm.ComputeHash($stream)).Replace('-', '').ToLowerInvariant()
    } finally {
        $algorithm.Dispose()
        $stream.Position = 0
    }
}
function Signature-Row([string]$path, [string]$name) {
    $signature = Get-AuthenticodeSignature -LiteralPath $path
    return [ordered]@{
        path = $name
        status = [string]$signature.Status
        status_message = $signature.StatusMessage
        signature_type = [string]$signature.SignatureType
        subject = if ($null -eq $signature.SignerCertificate) { $null } else { $signature.SignerCertificate.Subject }
        thumbprint = if ($null -eq $signature.SignerCertificate) { $null } else { $signature.SignerCertificate.Thumbprint }
        timestamp_thumbprint = if ($null -eq $signature.TimeStamperCertificate) { $null } else { $signature.TimeStamperCertificate.Thumbprint }
    }
}
function Log-Row([string]$path) {
    $item = Assert-Ordinary $path
    if ($item.Length -gt 65536) { throw 'The native verifier log exceeded 64 KiB.' }
    $raw = [IO.File]::ReadAllBytes($path)
    if ($raw.Length -ne $item.Length) { throw 'A native verifier log changed during readback.' }
    return [ordered]@{
        bytes = $raw.Length
        sha256 = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
        base64 = [Convert]::ToBase64String($raw)
        utf8_preview = [Text.Encoding]::UTF8.GetString($raw)
    }
}
function Invoke-ExactSignTool([string]$tool, [string[]]$argumentVector, [string]$name) {
    # Only the admitted installed Microsoft verifier is executed. Quoted literal
    # argv and the returned process object retain this one finite child owner.
    $quoted = foreach ($argument in $argumentVector) {
        if ($argument.Contains('"') -or $argument.Contains([string][char]0) -or
            $argument.Contains([string][char]13) -or $argument.Contains([string][char]10) -or
            $argument.EndsWith('\')) { throw 'A verifier argument cannot be represented literally.' }
        '"' + $argument + '"'
    }
    $stdout = Join-Path $evidence ($name + '.stdout.txt')
    $stderr = Join-Path $evidence ($name + '.stderr.txt')
    $process = $null
    $deadline = [DateTime]::UtcNow.AddSeconds(45)
    try {
        $process = Start-Process -FilePath $tool -ArgumentList ($quoted -join ' ') -PassThru -NoNewWindow -RedirectStandardOutput $stdout -RedirectStandardError $stderr
        while (-not $process.WaitForExit(100)) {
            if ([DateTime]::UtcNow -ge $deadline -or
                ((Test-Path -LiteralPath $stdout) -and (Get-Item -LiteralPath $stdout).Length -gt 65536) -or
                ((Test-Path -LiteralPath $stderr) -and (Get-Item -LiteralPath $stderr).Length -gt 65536)) {
                throw 'The owned verifier exceeded its time or log bound.'
            }
        }
        $process.WaitForExit()
        $exitCode = $process.ExitCode
        if ($null -eq $exitCode -or -not ($exitCode -is [int])) { throw 'The actual verifier exit status is absent.' }
        return [ordered]@{
            executable = $tool
            argv = @($argumentVector)
            exit_code = $exitCode
            stdout = Log-Row $stdout
            stderr = Log-Row $stderr
        }
    } finally {
        if ($null -ne $process) {
            if (-not $process.HasExited) {
                $process.Kill($true)
                if (-not $process.WaitForExit(5000)) { throw 'The owned verifier did not settle.' }
            }
            $process.Dispose()
        }
    }
}
$holds = [Collections.Generic.List[IO.FileStream]]::new()
$heldRows = [Collections.Generic.List[object]]::new()
$client = $null; $handler = $null; $response = $null; $incoming = $null; $outgoing = $null; $cancel = $null
try {
    $archive = Join-Path $audioDirectory 'VBCABLE_Driver_Pack46.zip'
    $handler = [Net.Http.HttpClientHandler]::new()
    $handler.AllowAutoRedirect = $false
    $handler.UseProxy = $false
    $client = [Net.Http.HttpClient]::new($handler)
    $client.Timeout = [TimeSpan]::FromSeconds(90)
    $cancel = [Threading.CancellationTokenSource]::new([TimeSpan]::FromSeconds(90))
    $response = $client.GetAsync($receipt.download.url, [Net.Http.HttpCompletionOption]::ResponseHeadersRead, $cancel.Token).GetAwaiter().GetResult()
    if ([int]$response.StatusCode -ne 200 -or
        ($null -ne $response.Content.Headers.ContentLength -and $response.Content.Headers.ContentLength -ne $receipt.download.bytes)) {
        throw 'The fixed official package returned a different status or length.'
    }
    $incoming = $response.Content.ReadAsStreamAsync($cancel.Token).GetAwaiter().GetResult()
    $outgoing = [IO.FileStream]::new($archive, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    $buffer = [byte[]]::new(65536); [long]$total = 0
    while (($count = $incoming.ReadAsync($buffer, 0, $buffer.Length, $cancel.Token).GetAwaiter().GetResult()) -ne 0) {
        $total += $count
        if ($total -gt $receipt.download.bytes) { throw 'The official package exceeds its exact bound.' }
        $outgoing.Write($buffer, 0, $count)
    }
    $outgoing.Flush($true); $outgoing.Dispose(); $outgoing = $null
    if ($total -ne $receipt.download.bytes) { throw 'The official package is truncated.' }
    $archiveOwner = [IO.FileStream]::new($archive, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    $holds.Add($archiveOwner)
    if ((Held-Hash $archiveOwner) -cne $receipt.download.sha256) { throw 'The exact observed official package digest differs.' }
    $heldRows.Add([ordered]@{ stream = $archiveOwner; sha256 = $receipt.download.sha256; path = $archive })
    $package = Join-Path $audioDirectory 'package'
    $null = New-Item -ItemType Directory -Path $package
    $zip = [IO.Compression.ZipArchive]::new($archiveOwner, [IO.Compression.ZipArchiveMode]::Read, $true)
    try {
        if ($zip.Entries.Count -ne $pins.Count -or $pins.Count -ne 31) { throw 'The exact package member count changed.' }
        $names = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
        foreach ($entry in $zip.Entries) {
            $name = $entry.FullName
            $type = ($entry.ExternalAttributes -shr 16) -band 61440
            if ($pins.Keys -cnotcontains $name -or -not $names.Add($name) -or
                $name.Contains('/') -or $name.Contains('\') -or
                $type -notin @(0, 32768) -or $entry.Length -ne $pins[$name].bytes) {
                throw 'An official package member differs from its exact ordinary root-file inventory.'
            }
        }
        foreach ($entry in $zip.Entries) {
            $target = Join-Path $package $entry.FullName
            $memberInput = $null; $memberOutput = $null
            try {
                $memberInput = $entry.Open()
                $memberOutput = [IO.FileStream]::new($target, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
                [long]$counted = 0
                while (($count = $memberInput.Read($buffer, 0, $buffer.Length)) -ne 0) {
                    $counted += $count
                    if ($counted -gt $pins[$entry.FullName].bytes) { throw 'A package member exceeds its exact size.' }
                    $memberOutput.Write($buffer, 0, $count)
                }
                if ($counted -ne $pins[$entry.FullName].bytes) { throw 'A package member is truncated.' }
                $memberOutput.Flush($true)
            } finally {
                if ($null -ne $memberOutput) { $memberOutput.Dispose() }
                if ($null -ne $memberInput) { $memberInput.Dispose() }
            }
            $file = Assert-Ordinary $target
            $digest = (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($file.Length -ne $pins[$entry.FullName].bytes -or $digest -cne $pins[$entry.FullName].sha256) {
                throw 'An extracted original member differs from its observed bytes.'
            }
            $receipt.files += [ordered]@{ path = $entry.FullName; bytes = $file.Length; sha256 = $digest }
        }
    } finally { $zip.Dispose() }
    # The same SDK executable was independently observed in the original run.
    $tool = Join-Path ([Environment]::GetEnvironmentVariable('ProgramFiles(x86)')) 'Windows Kits\10\bin\10.0.26100.0\x64\signtool.exe'
    if (-not (Test-Path -LiteralPath $tool -PathType Leaf)) { throw 'The exact previously observed SDK verifier is absent.' }
    $toolFile = Assert-Ordinary $tool
    $toolOwner = [IO.FileStream]::new($tool, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    $holds.Add($toolOwner)
    $toolHash = Held-Hash $toolOwner
    if ($toolFile.Length -ne 543184 -or $toolHash -cne '0d0189af3356554a462c2a60d0d59f6006b68d743f5c0cc93c530b083706f075') {
        throw 'The installed verifier differs from the exact original observed SDK bytes.'
    }
    $toolSignature = Signature-Row $tool 'installed-sdk-signtool.exe'
    if ($toolSignature.status -cne 'Valid' -or $toolSignature.subject -notmatch '(^|,\s*)O=Microsoft Corporation(,|$)') {
        throw 'The installed SDK verifier lacks ordinary valid Microsoft trust.'
    }
    $receipt.signtool = [ordered]@{ path = $tool; bytes = $toolFile.Length; sha256 = $toolHash; signature = $toolSignature }
    $heldRows.Add([ordered]@{ stream = $toolOwner; sha256 = $toolHash; path = $tool })
    foreach ($name in @('vbaudio_cable64_win10.cat', 'vbMmeCable64_win10.inf', 'vbaudio_cable64_win10.sys')) {
        $path = Join-Path $package $name
        $owner = [IO.FileStream]::new($path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
        $holds.Add($owner)
        if ((Held-Hash $owner) -cne $pins[$name].sha256) { throw 'A selected catalog member changed before verification.' }
        $heldRows.Add([ordered]@{ stream = $owner; sha256 = $pins[$name].sha256; path = $path })
    }
    foreach ($name in @('vbaudio_cable64_win10.cat', 'vbaudio_cable64_win10.sys')) {
        $signature = Signature-Row (Join-Path $package $name) $name
        $receipt.signatures += $signature
        Emit-Record 'VBCABLE_AUTHENTICODE' $signature
        if ($signature.status -cne 'Valid') { throw 'Ordinary Windows Authenticode trust rejected a selected original file.' }
        if ($name.EndsWith('.cat') -and ($signature.thumbprint -cne '6022340C9F4CB00307DF8DB036D392ADAC766212' -or
            $signature.subject -notmatch '^CN=Microsoft Windows Hardware Compatibility Publisher,')) {
            throw 'The catalog does not have the exact originally observed Microsoft publisher.'
        }
    }
    $receipt.help = Invoke-ExactSignTool $tool @('verify', '/?') 'signtool-help'
    Emit-Record 'VBCABLE_SIGNTOOL_HELP' $receipt.help
    $catalog = Join-Path $package 'vbaudio_cable64_win10.cat'
    foreach ($member in @('vbMmeCable64_win10.inf', 'vbaudio_cable64_win10.sys')) {
        # This is Microsoft's release-signature example: explicit /kp and /c,
        # no Authenticode-policy substitution and no alternate OS target.
        $vector = @('verify', '/kp', '/v', '/c', $catalog, (Join-Path $package $member))
        $result = Invoke-ExactSignTool $tool $vector ($member + '-kernel')
        $receipt.kernel_verifications += [ordered]@{ member = $member; catalog = 'vbaudio_cable64_win10.cat'; result = $result }
        Emit-Record 'VBCABLE_KERNEL' $receipt.kernel_verifications[-1]
    }
    foreach ($held in $heldRows) {
        if ((Held-Hash $held.stream) -cne $held.sha256) { throw 'A held package, selected member or verifier changed.' }
    }
    if ($receipt.kernel_verifications.Count -ne 2 -or
        @($receipt.kernel_verifications | Where-Object { $_.result.exit_code -ne 0 }).Count -ne 0) {
        throw 'Both exact matching-catalog kernel checks must succeed.'
    }
    # Both current-host catalog checks have succeeded before native installation.
    # DevCon creates only this previously absent root-enumerated hardware ID.
    $devconPath = Join-Path $audioDirectory 'devcon-x64.exe'
    $audio.devcon = Copy-InstalledWdkDevCon $devconPath
    Start-Service AudioEndpointBuilder
    Start-Service Audiosrv
    $usedDevCon = Open-QualifiedDevCon $devconPath
    try {
        Assert-DevConCopyIdentity $audio.devcon.copied $usedDevCon.Observation
        $audio.devcon.used = $usedDevCon.Observation
        Initialize-OwnedLoopbackRegistry $audio
        $audio.installation_started = $true
        Save-AudioReceipt $audio
        $inf = Join-Path $package 'vbMmeCable64_win10.inf'
        Invoke-OwnedProcess $devconPath @('install', ('"' + $inf + '"'), 'VBAudioVACWDM') (Join-Path $work 'audio-install.log') 60
    } finally { $usedDevCon.Stream.Dispose() }
    $deadline = [DateTime]::UtcNow.AddSeconds(20)
    do {
        $devices = @(Get-VbCableDevices)
        if ($devices.Count -eq 1 -and $devices[0].ConfigManagerErrorCode -eq 0 -and
            $devices[0].Service -ceq 'VBAudioVACMME') { break }
        Start-Sleep -Milliseconds 250
    } while ([DateTime]::UtcNow -lt $deadline)
    if ($devices.Count -ne 1 -or $devices[0].ConfigManagerErrorCode -ne 0 -or
        $devices[0].Service -cne 'VBAudioVACMME' -or
        @($devices[0].HardwareID) -cnotcontains 'VBAudioVACWDM') {
        throw 'The normally signed package did not create one healthy exact VB-CABLE device.'
    }
    $drivers = @(Get-CimInstance Win32_SystemDriver -Filter "Name = 'VBAudioVACMME'")
    if ($drivers.Count -ne 1 -or $drivers[0].State -cne 'Running') {
        throw 'The admitted native audio service is not running.'
    }
    $driverPath = [string]$drivers[0].PathName
    if ($driverPath.StartsWith('\SystemRoot\', [StringComparison]::OrdinalIgnoreCase)) {
        $driverPath = Join-Path $env:SystemRoot $driverPath.Substring('\SystemRoot\'.Length)
    } elseif ($driverPath.StartsWith('\??\', [StringComparison]::Ordinal)) {
        $driverPath = $driverPath.Substring(4)
    }
    $driverPath = [IO.Path]::GetFullPath($driverPath)
    $driverStore = [IO.Path]::GetFullPath((Join-Path $env:SystemRoot 'System32\DriverStore\FileRepository')).TrimEnd('\') + '\'
    if (-not $driverPath.StartsWith($driverStore, [StringComparison]::OrdinalIgnoreCase) -or
        [IO.Path]::GetFileName($driverPath) -cne 'vbaudio_cable64_win10.sys') {
        throw 'The running audio service does not use its normal DriverStore package.'
    }
    $driverFile = Assert-Ordinary $driverPath
    $driverOwner = [IO.FileStream]::new($driverPath, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    $holds.Add($driverOwner)
    $driverHash = Held-Hash $driverOwner
    if ($driverFile.Length -ne $pins['vbaudio_cable64_win10.sys'].bytes -or
        $driverHash -cne $pins['vbaudio_cable64_win10.sys'].sha256) {
        throw 'The running native audio service differs from the verified original SYS.'
    }
    $heldRows.Add([ordered]@{ stream = $driverOwner; sha256 = $driverHash; path = $driverPath })
    $driverInf = Get-PnpDeviceProperty -InstanceId $devices[0].PNPDeviceID -KeyName 'DEVPKEY_Device_DriverInfPath'
    $driverVersion = Get-PnpDeviceProperty -InstanceId $devices[0].PNPDeviceID -KeyName 'DEVPKEY_Device_DriverVersion'
    if (-not ($driverInf.Data -is [string]) -or $driverInf.Data -cnotmatch '^oem[0-9]+\.inf$' -or
        $driverVersion.Data -cne '3.5.2.0') {
        throw 'The actual device does not identify the admitted installed driver version and INF.'
    }
    $audio.installed_driver = [ordered]@{
        service = 'VBAudioVACMME'; state = 'Running'; hardware_id = 'VBAudioVACWDM'
        path = $driverPath; bytes = $driverFile.Length; sha256 = $driverHash
        system_root = [IO.Path]::GetFullPath($env:SystemRoot)
        inf_name = $driverInf.Data; version = $driverVersion.Data
    }
    $audio.device_ids = @($devices | ForEach-Object PNPDeviceID)
    $audio.device_status = @($devices | Select-Object Name, Status, ConfigManagerErrorCode, PNPDeviceID, Service, HardwareID)
    foreach ($held in $heldRows) {
        if ((Held-Hash $held.stream) -cne $held.sha256) { throw 'A held audio prerequisite changed during installation.' }
    }
    $audio.held_inputs_unchanged = 'PASS'
    $audio.status = 'PASS'
} catch {
    $receipt.error = $_.Exception.ToString()
    throw
} finally {
    if ($null -ne $outgoing) { $outgoing.Dispose() }
    if ($null -ne $incoming) { $incoming.Dispose() }
    if ($null -ne $response) { $response.Dispose() }
    if ($null -ne $client) { $client.Dispose() }
    if ($null -ne $handler) { $handler.Dispose() }
    if ($null -ne $cancel) { $cancel.Dispose() }
    foreach ($stream in $holds) { $stream.Dispose() }
    if ($audio.installation_started) {
        $audio.device_ids = @(Get-VbCableDevices | ForEach-Object PNPDeviceID)
    }
    Save-AudioReceipt $audio
    Emit-Record 'VBCABLE_AUDIO_PREPARATION_RESULT' $audio
}

}


function Get-OwnedRenderCapture([string]$runtimePath) {
    if ([string]::IsNullOrWhiteSpace($runtimePath)) {
        throw 'The endpoint observer requires the exact prepared source-test Python.'
    }
    $python = [IO.Path]::GetFullPath($runtimePath)
    if (-not $python.StartsWith($runnerRoot, [StringComparison]::OrdinalIgnoreCase) -or
        -not (Test-Path -LiteralPath $python -PathType Leaf)) {
        throw 'The endpoint observer runtime must be an existing file inside RUNNER_TEMP.'
    }
    $audio = Get-Content -LiteralPath $audioReceipt -Raw | ConvertFrom-Json
    $devices = @($audio.device_ids)
    if ($audio.status -cne 'PASS' -or $devices.Count -ne 1 -or
        -not ($devices[0] -is [string]) -or [string]::IsNullOrWhiteSpace($devices[0])) {
        throw 'One admitted healthy owned audio adapter is required before endpoint observation.'
    }
    $observer = Join-Path $PSScriptRoot 'windows_render_endpoints.py'
    $observationFile = Join-Path ([IO.Path]::GetFullPath($EvidenceDirectory)) 'nvda-render-endpoints.json'
    foreach ($argument in @($observer, $observationFile, $devices[0])) {
        if ($argument.Contains('"') -or $argument.Contains([string][char]0) -or
            $argument.Contains([string][char]13) -or $argument.Contains([string][char]10) -or
            $argument.EndsWith('\')) {
            throw 'A native observer argument cannot be represented as one literal process argument.'
        }
    }
    Invoke-OwnedProcess $python @('-I', '-B', '-X', 'utf8', ('"' + $observer + '"'),
        '--output', ('"' + $observationFile + '"'), '--adapter-instance-id',
        ('"' + $devices[0] + '"'), '--form-factor', 'speakers') (Join-Path $work 'render-endpoint-observation.log') 30 | Out-Host
    $observation = Get-Content -LiteralPath $observationFile -Raw | ConvertFrom-Json
    $observerHash = (Get-FileHash -LiteralPath $observer -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($observation.status -cne 'PASS' -or $observation.schema -ne 1 -or
        $observation.kind -cne 'carr-render-endpoint-inventory' -or
        $observation.actual_native -cne 'MMDEVICE_TOPOLOGY_OBSERVED' -or
        $observation.observation_passes -ne 2 -or
        $observation.source_script_sha256 -cne $observerHash -or
        $observation.requested_adapter_instance_id -cne $devices[0] -or
        -not ($observation.requested_form_factor -is [int] -or $observation.requested_form_factor -is [long]) -or
        $observation.requested_form_factor -ne 1 -or
        $observation.default_routing_changed -ne $false -or
        $observation.driver_operations -cne 'NOT_RUN' -or
        $observation.audio_capture -cne 'NOT_RUN' -or $observation.nvda -cne 'NOT_RUN') {
        throw 'The native endpoint observation is incomplete or belongs to another source or adapter.'
    }
    $rows = @($observation.endpoints)
    $selected = $observation.selected_endpoint
    if ($null -eq $selected -or $rows.Count -lt 1 -or $rows.Count -gt 64 -or
        $observation.endpoint_count -ne $rows.Count -or
        $selected.adapter_instance_id -cne $devices[0] -or
        $selected.state -ne 1 -or $selected.data_flow -cne 'eRender' -or
        -not ($selected.form_factor -is [int] -or $selected.form_factor -is [long]) -or
        $selected.form_factor -ne 1 -or
        $selected.connector_count -ne 1) {
        throw 'Exactly one active native render endpoint must belong to the admitted adapter.'
    }
    foreach ($field in @('endpoint_id', 'adapter_device_id', 'adapter_instance_id')) {
        $value = $selected.$field
        if (-not ($value -is [string]) -or [string]::IsNullOrEmpty($value) -or
            $value.Contains([string][char]0) -or $value.Length -gt 4096) {
            throw 'The native endpoint selection has an invalid bounded identity.'
        }
    }
    # Pack46 exposes both Speakers and LineLevel pins on the same owned adapter.
    # Bind the explicit native Speakers property; never choose by name or order.
    $matching = @($rows | Where-Object {
        $_.adapter_instance_id -ceq $devices[0] -and
        ($_.form_factor -is [int] -or $_.form_factor -is [long]) -and $_.form_factor -eq 1
    })
    if ($matching.Count -ne 1) { throw 'The admitted adapter has an ambiguous render endpoint.' }
    foreach ($field in @('endpoint_id', 'adapter_device_id', 'adapter_instance_id',
                         'state', 'data_flow', 'connector_count', 'form_factor')) {
        if ($matching[0].$field -cne $selected.$field) {
            throw 'The selected endpoint differs from the complete native topology row.'
        }
    }
    return [ordered]@{ schema = 1; backend = 'wasapi-loopback'; endpoint = $selected }
}

# Immutable official release asset; release API was checked on 2026-12-03.
# https://api.github.com/repos/nvaccess/nvda/releases/tags/release-2026.3.2
$version = '2026.3.2'
$url = 'https://github.com/nvaccess/nvda/releases/download/release-2026.3.2/nvda_2026.3.2.exe'
$size = 70215952
$digest = 'daf2abfe6f94ba4cb842d39f1a65224a6c6954ad1cb965332d554b70169bd13e'
$null = New-Item -ItemType Directory -Path $work
$null = New-Item -ItemType Directory -Force -Path $EvidenceDirectory
Initialize-OwnedAudioEndpoint
$renderCapture = Get-OwnedRenderCapture $PythonExecutable
Assert-NoNvdaProcess
$archive = Join-Path $work 'nvda_2026.3.2.exe'
$portable = Join-Path $work 'portable'
Invoke-WebRequest -Uri $url -OutFile $archive -TimeoutSec 120
if ((Get-Item -LiteralPath $archive).Length -ne $size -or
    (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant() -cne $digest) {
    throw 'Official pinned NVDA asset size or SHA256 mismatch.'
}
Assert-NoNvdaProcess
$setupLog = Join-Path ([IO.Path]::GetFullPath($EvidenceDirectory)) 'nvda-portable-setup.log'
& $PythonExecutable -I -B -X utf8 (Join-Path $PSScriptRoot 'prepare_nvda_portable.py') --source-commit $SourceCommit --installer $archive --portable $portable --log $setupLog
if ($LASTEXITCODE -ne 0) { throw 'Owned portable NVDA preparation failed.' }
$setupInfo = Get-Item -LiteralPath $setupLog
if ($setupInfo.Length -le 0 -or $setupInfo.Length -gt 4194304) {
    throw 'The complete portable preparation receipt is missing or unbounded.'
}
$prepared = Get-Content -LiteralPath $setupLog -Raw | ConvertFrom-Json
if ($prepared.schema -ne 1 -or $prepared.status -cne 'PREPARED' -or
    $prepared.preparation -cne 'pinned_distribution_portable_copy' -or
    $prepared.source_commit -cne $SourceCommit -or $prepared.version -cne $version -or
    $prepared.installer_bytes -ne $size -or $prepared.installer_sha256 -cne $digest -or
    $prepared.owned_family -cne 'SETTLED' -or $prepared.temporary_stage -cne 'REMOVED' -or
    $prepared.nvda_started -isnot [bool] -or $prepared.nvda_started -ne $false -or
    $prepared.runtime_acceptance -cne 'NOT_RUN') {
    throw 'The exact data-only portable preparation did not complete with owned cleanup.'
}
$portablePreparation = [ordered]@{}
foreach ($property in $prepared.PSObject.Properties) {
    if ($property.Name -cne 'manifest') { $portablePreparation[$property.Name] = $property.Value }
}
$portablePreparation['receipt_sha256'] = (Get-FileHash -LiteralPath $setupLog -Algorithm SHA256).Hash.ToLowerInvariant()
$portablePreparation['receipt_bytes'] = [long]$setupInfo.Length
Assert-NoNvdaProcess
$executable = Join-Path $portable 'nvda.exe'
if (-not (Test-Path -LiteralPath $executable -PathType Leaf)) {
    throw 'The pinned official installer did not create portable nvda.exe.'
}
if ($prepared.executable -cne $executable -or
    (Get-FileHash -LiteralPath $executable -Algorithm SHA256).Hash.ToLowerInvariant() -cne $prepared.executable_sha256) {
    throw 'The prepared portable executable changed before its runtime receipt was written.'
}
[ordered]@{
    schema = 1
    version = $version
    download_url = $url
    download_bytes = $size
    download_sha256 = $digest
    official_release = 'https://github.com/nvaccess/nvda/releases/tag/release-2026.3.2'
    executable = $executable
    executable_sha256 = (Get-FileHash -LiteralPath $executable -Algorithm SHA256).Hash.ToLowerInvariant()
    source_commit = $SourceCommit
    preparation = 'pinned_distribution_portable_copy'
    portable_preparation = $portablePreparation
    audio_endpoint = (Get-Content -LiteralPath $audioReceipt -Raw | ConvertFrom-Json)
    render_capture = $renderCapture
    existing_nvda = 'ABSENT'
    run_id = $env:GITHUB_RUN_ID
    run_attempt = $env:GITHUB_RUN_ATTEMPT
} | ConvertTo-Json -Depth 12 | Set-Content -Encoding utf8 -LiteralPath (Join-Path $EvidenceDirectory 'nvda-runtime.json')
