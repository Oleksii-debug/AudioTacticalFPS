param(
    [Parameter(Mandatory = $true)][string]$WorkDirectory,
    [Parameter(Mandatory = $true)][string]$EvidenceDirectory,
    [string]$PythonExecutable = $env:NVDA_SOURCE_PYTHON,
    [ValidateSet('scream-4.0', 'vbcable-pack46-x64')][string]$AudioDriver = 'scream-4.0',
    [switch]$CleanupAudio
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
. (Join-Path $PSScriptRoot 'wdk_devcon.ps1')
. (Join-Path $PSScriptRoot 'vbcable_audio.ps1')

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

# GitHub Windows VMs have no render hardware. Give this disposable test VM an
# actual Windows audio endpoint; never replace NVDA's synthesizer or WavePlayer.
# The primary MS-PL Scream 4.0 sources are pinned per file. Ordinary Windows
# driver signing enforcement remains in effect; there is no test signing,
# Secure Boot change, Code Integrity exception or new trust root.
$audioReceipt = Join-Path ([IO.Path]::GetFullPath($EvidenceDirectory)) 'nvda-audio.json'
$audioServiceKey = 'HKLM:\SYSTEM\CurrentControlSet\Services\Scream'
function Save-AudioReceipt($receipt) {
    $receipt | ConvertTo-Json -Depth 8 | Set-Content -Encoding utf8 -LiteralPath $audioReceipt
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
    if ($receipt.preparation -ceq 'ordinary_signed_vbcable_pack46_x64_driver') {
        Remove-OwnedVbCableEndpoint $receipt
        return
    }
    if ($receipt.preparation -cne 'ordinary_signed_scream_4.0_driver') {
        throw 'The audio cleanup receipt names an unknown preparation contract.'
    }
    foreach ($instance in @($receipt.device_ids)) {
        $device = Get-PnpDevice -InstanceId $instance -ErrorAction SilentlyContinue
        if ($null -ne $device) {
            $service = Get-PnpDeviceProperty -InstanceId $instance -KeyName 'DEVPKEY_Device_Service'
            if ($service.Data -cne 'Scream') { throw 'Owned audio device identity changed.' }
            Invoke-OwnedProcess (Join-Path $env:SystemRoot 'System32\pnputil.exe') @('/remove-device', $instance) (Join-Path $work 'audio-remove.log') 30
            if ($null -ne (Get-PnpDevice -InstanceId $instance -PresentOnly -ErrorAction SilentlyContinue)) {
                throw 'The owned temporary audio device remains present after removal.'
            }
        }
    }
    if (Test-Path -LiteralPath ($audioServiceKey + '\Options')) {
        Remove-Item -LiteralPath ($audioServiceKey + '\Options') -Recurse
    }
    $receipt | Add-Member -NotePropertyName cleanup -NotePropertyValue 'PASS' -Force
    Save-AudioReceipt $receipt
}
if ($CleanupAudio) {
    Remove-OwnedAudioEndpoint
    exit 0
}
function Initialize-OwnedAudioEndpoint {
    if ((Test-Path -LiteralPath $audioServiceKey) -or
        @(Get-CimInstance Win32_PnPEntity -Filter "Service = 'Scream'").Count -ne 0) {
        throw 'A Scream device already exists; no existing audio device will be changed.'
    }
    $revision = 'aa11ca9127c52dbd84879547ce6609b4ba02522a'
    $audio = [ordered]@{
        schema = 1
        status = 'FAIL'
        preparation = 'ordinary_signed_scream_4.0_driver'
        official_source = "https://github.com/duncanthrax/scream/tree/$revision"
        source_commit = $revision
        license = 'MS-PL'
        work_directory = $work
        initial_state = 'ABSENT'
        destination = '127.0.0.1:4010'
        signing_policy = 'UNCHANGED'
        physical_hearing = 'NOT_RUN'
        run_id = $env:GITHUB_RUN_ID
        run_attempt = $env:GITHUB_RUN_ATTEMPT
        files = @()
        signatures = @()
        devcon = $null
        device_ids = @()
    }
    Save-AudioReceipt $audio
    $audioDirectory = Join-Path $work 'audio'
    $null = New-Item -ItemType Directory -Path $audioDirectory
    $pins = @(
        @('Install/driver/x64/Scream.inf', 2467, 'fa8680796299d8e67fb3336577b92f1562974c1e90f3c81fe2ab6ad7cb0f540c'),
        @('Install/driver/x64/Scream.sys', 37592, '2a904d9b09162beac9e975330f29712e009a710828e8cb6c63a6c2eff9152ce1'),
        @('Install/driver/x64/scream.cat', 7270, '7154ae3ac1a65b1bcf400f1eedb3074c4c018b44a66e3230fc3943b02ceb0737'),
        @('LICENSE', 2667, '474efa5ba118453c1f35231db3c3b351f7fbf3575aed105263ddb4e82f8a72b4')
    )
    $publisherStore = $null
    $temporaryPublisher = $null
    $catalogSigner = $null
    try {
        foreach ($pin in $pins) {
            $downloadUrl = "https://raw.githubusercontent.com/duncanthrax/scream/$revision/$($pin[0])"
            $downloadPath = Join-Path $audioDirectory ([IO.Path]::GetFileName($pin[0]))
            Invoke-WebRequest -Uri $downloadUrl -OutFile $downloadPath -TimeoutSec 60
            if ((Get-Item -LiteralPath $downloadPath).Length -ne $pin[1] -or
                (Get-FileHash -LiteralPath $downloadPath -Algorithm SHA256).Hash.ToLowerInvariant() -cne $pin[2]) {
                throw "Pinned audio prerequisite differs from its official source: $($pin[0])"
            }
            $audio.files += [ordered]@{ source = $downloadUrl; bytes = $pin[1]; sha256 = $pin[2] }
        }
        $devconPath = Join-Path $audioDirectory 'devcon-x64.exe'
        $audio.devcon = Copy-InstalledWdkDevCon $devconPath
        foreach ($leaf in @('Scream.sys', 'scream.cat')) {
            $signature = Get-AuthenticodeSignature -LiteralPath (Join-Path $audioDirectory $leaf)
            $audio.signatures += [ordered]@{
                file = $leaf
                status = [string]$signature.Status
                subject = if ($null -ne $signature.SignerCertificate) { $signature.SignerCertificate.Subject } else { $null }
                thumbprint = if ($null -ne $signature.SignerCertificate) { $signature.SignerCertificate.Thumbprint } else { $null }
            }
            if ($signature.Status -ne [System.Management.Automation.SignatureStatus]::Valid) {
                throw "Ordinary Windows signature validation rejected $leaf : $($signature.Status)"
            }
            if ($leaf -ceq 'scream.cat') { $catalogSigner = $signature.SignerCertificate }
        }
        # The catalog has already passed normal Windows trust validation. Only
        # its publisher leaf may need consent for unattended driver installation.
        # This is not a trusted-root import and does not relax kernel signing.
        $publisherStore = [Security.Cryptography.X509Certificates.X509Store]::new('TrustedPublisher', 'LocalMachine')
        $publisherStore.Open([Security.Cryptography.X509Certificates.OpenFlags]::ReadWrite)
        if (@($publisherStore.Certificates | Where-Object Thumbprint -CEQ $catalogSigner.Thumbprint).Count -eq 0) {
            $publisherStore.Add($catalogSigner)
            $temporaryPublisher = $catalogSigner
        }
        # Set both ends before the driver is activated, so no multicast PCM can
        # leave the VM. The pinned driver's normal Options API reads these keys.
        $options = $audioServiceKey + '\Options'
        $null = New-Item -Path $options -Force
        $null = New-ItemProperty -LiteralPath $options -Name UnicastIPv4 -PropertyType String -Value '127.0.0.1'
        $null = New-ItemProperty -LiteralPath $options -Name UnicastSrcIPv4 -PropertyType String -Value '127.0.0.1'
        $null = New-ItemProperty -LiteralPath $options -Name UnicastPort -PropertyType DWord -Value 4010
        Start-Service AudioEndpointBuilder
        Start-Service Audiosrv
        $inf = Join-Path $audioDirectory 'Scream.inf'
        $usedDevCon = Open-QualifiedDevCon $devconPath
        try {
            Assert-DevConCopyIdentity $audio.devcon.copied $usedDevCon.Observation
            $audio.devcon.used = $usedDevCon.Observation
            Save-AudioReceipt $audio
            Invoke-OwnedProcess $devconPath @('install', ('"' + $inf + '"'), '*Scream') (Join-Path $work 'audio-install.log') 60
        } finally { $usedDevCon.Stream.Dispose() }
        $deadline = [DateTime]::UtcNow.AddSeconds(15)
        do {
            $devices = @(Get-CimInstance Win32_PnPEntity -Filter "Service = 'Scream'")
            if ($devices.Count -eq 1 -and $devices[0].ConfigManagerErrorCode -eq 0) { break }
            Start-Sleep -Milliseconds 250
        } while ([DateTime]::UtcNow -lt $deadline)
        if ($devices.Count -ne 1 -or $devices[0].ConfigManagerErrorCode -ne 0) {
            throw 'The normally signed audio driver did not create one healthy native device.'
        }
        $audio.device_ids = @($devices | ForEach-Object PNPDeviceID)
        $audio.device_status = @($devices | Select-Object Name, Status, ConfigManagerErrorCode, PNPDeviceID)
        $audio.status = 'PASS'
    } catch {
        $audio.error = $_.Exception.Message
        throw
    } finally {
        if ($null -ne $temporaryPublisher) { $publisherStore.Remove($temporaryPublisher) }
        if ($null -ne $publisherStore) { $publisherStore.Close() }
        $audio.device_ids = @(Get-CimInstance Win32_PnPEntity -Filter "Service = 'Scream'" | ForEach-Object PNPDeviceID)
        Save-AudioReceipt $audio
        $audio | ConvertTo-Json -Depth 8
    }
}



function Get-OwnedSpeakerSelection($Observation, [string]$AdapterInstanceId) {
    if ($Observation.selection_policy -cne 'owned-speakers-v1' -or
        -not ($Observation.observation_passes -is [int] -or $Observation.observation_passes -is [long]) -or
        $Observation.observation_passes -ne 2) {
        throw 'The explicit native speaker policy or observation count differs.'
    }
    $owned = @($Observation.endpoints | Where-Object { $_.adapter_instance_id -ceq $AdapterInstanceId })
    $passes = @($Observation.selection_observations)
    if ($owned.Count -lt 1 -or $owned.Count -gt 64 -or $passes.Count -ne 2) {
        throw 'The typed speaker observations must cover the exact owned adapter.'
    }
    $prior = $null
    $selected = $null
    foreach ($pass in $passes) {
        $rows = @($pass)
        if ($rows.Count -ne $owned.Count) { throw 'A complete speaker observation is missing an owned endpoint.' }
        $ids = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
        $speakers = [Collections.Generic.List[object]]::new()
        foreach ($row in $rows) {
            $endpoint = $row.endpoint
            if (-not ($endpoint.endpoint_id -is [string]) -or -not $ids.Add($endpoint.endpoint_id)) {
                throw 'A typed speaker observation repeats or omits an endpoint ID.'
            }
            $actual = @($owned | Where-Object { $_.endpoint_id -ceq $endpoint.endpoint_id })
            if ($actual.Count -ne 1) { throw 'A speaker observation belongs to another native endpoint.' }
            foreach ($field in @('endpoint_id', 'adapter_device_id', 'adapter_instance_id',
                                 'state', 'data_flow', 'connector_count')) {
                if ($actual[0].$field -cne $endpoint.$field) {
                    throw 'A typed speaker observation differs from the complete native topology.'
                }
            }
            if ($endpoint.state -ne 1 -or $endpoint.data_flow -cne 'eRender' -or
                $endpoint.connector_count -ne 1 -or
                -not ($row.form_factor.vartype -is [int] -or $row.form_factor.vartype -is [long]) -or
                $row.form_factor.vartype -ne 19 -or
                -not ($row.form_factor.value -is [int] -or $row.form_factor.value -is [long]) -or
                $row.form_factor.value -lt 0 -or $row.form_factor.value -gt 10 -or
                -not ($row.jack_subtype.vartype -is [int] -or $row.jack_subtype.vartype -is [long]) -or
                $row.jack_subtype.vartype -ne 31 -or
                -not ($row.jack_subtype.value -is [string]) -or
                -not ($row.connected_connector_id -is [string]) -or
                [string]::IsNullOrEmpty($row.connected_connector_id) -or
                $row.connected_connector_id.Length -gt 4096 -or
                $row.connected_connector_id.Contains([string][char]0)) {
                throw 'The native speaker properties have the wrong type or bounded identity.'
            }
            $category = [guid]::Empty
            if (-not [guid]::TryParse($row.jack_subtype.value, [ref]$category)) {
                throw 'The native speaker jack subtype is not a category GUID.'
            }
            if ($row.form_factor.value -eq 1 -and
                $category -eq [guid]'dff21ce1-f70f-11d0-b917-00a0c9223196') {
                $speakers.Add($endpoint)
            }
        }
        if ($speakers.Count -ne 1) { throw 'Exactly one owned Speakers/KSNODETYPE_SPEAKER route is required.' }
        $current = $rows | ConvertTo-Json -Depth 12 -Compress
        if ($null -ne $prior -and $current -cne $prior) {
            throw 'The native speaker properties or opaque connected part changed between observations.'
        }
        $prior = $current
        $selected = $speakers[0]
    }
    if ($selected.endpoint_id -cne $Observation.selected_endpoint.endpoint_id) {
        throw 'The selected endpoint is not the unique typed owned speaker route.'
    }
    $selected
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
    $selectionPolicy = $null
    if ($audio.preparation -ceq 'ordinary_signed_vbcable_pack46_x64_driver') {
        $selectionPolicy = 'owned-speakers-v1'
    }
    $observerArguments = @('-I', '-B', '-X', 'utf8', ('"' + $observer + '"'),
        '--output', ('"' + $observationFile + '"'), '--adapter-instance-id',
        ('"' + $devices[0] + '"'))
    if ($null -ne $selectionPolicy) {
        $observerArguments += @('--selection-policy', $selectionPolicy)
    }
    Invoke-OwnedProcess $python $observerArguments (Join-Path $work 'render-endpoint-observation.log') 30 | Out-Host
    $observation = Get-Content -LiteralPath $observationFile -Raw | ConvertFrom-Json
    $observerHash = (Get-FileHash -LiteralPath $observer -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($observation.status -cne 'PASS' -or $observation.schema -ne 1 -or
        $observation.kind -cne 'carr-render-endpoint-inventory' -or
        $observation.actual_native -cne 'MMDEVICE_TOPOLOGY_OBSERVED' -or
        $observation.observation_passes -ne 2 -or
        $observation.source_script_sha256 -cne $observerHash -or
        $observation.requested_adapter_instance_id -cne $devices[0] -or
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
    if ($null -ne $selectionPolicy) {
        $matching = @(Get-OwnedSpeakerSelection $observation $devices[0])
    } else {
        if ($observation.PSObject.Properties.Name -contains 'selection_policy') {
            throw 'A legacy exact-one receipt cannot introduce a native selection policy.'
        }
        $matching = @($rows | Where-Object { $_.adapter_instance_id -ceq $devices[0] })
        if ($matching.Count -ne 1) { throw 'The admitted adapter has an ambiguous render endpoint.' }
    }
    foreach ($field in @('endpoint_id', 'adapter_device_id', 'adapter_instance_id',
                         'state', 'data_flow', 'connector_count')) {
        if ($matching[0].$field -cne $selected.$field) {
            throw 'The selected endpoint differs from the complete native topology row.'
        }
    }
    $result = [ordered]@{ schema = 1; backend = 'wasapi-loopback'; endpoint = $selected }
    if ($null -ne $selectionPolicy) { $result['selection_policy'] = $selectionPolicy }
    return $result
}

# Immutable official release asset; release API was checked on 2026-12-03.
# https://api.github.com/repos/nvaccess/nvda/releases/tags/release-2026.3.2
$version = '2026.3.2'
$url = 'https://github.com/nvaccess/nvda/releases/download/release-2026.3.2/nvda_2026.3.2.exe'
$size = 70215952
$digest = 'daf2abfe6f94ba4cb842d39f1a65224a6c6954ad1cb965332d554b70169bd13e'
$null = New-Item -ItemType Directory -Path $work
$null = New-Item -ItemType Directory -Force -Path $EvidenceDirectory
if ($AudioDriver -eq 'vbcable-pack46-x64') { Initialize-OwnedVbCableEndpoint }
else { Initialize-OwnedAudioEndpoint }
$renderCapture = Get-OwnedRenderCapture $PythonExecutable
Assert-NoNvdaProcess
$archive = Join-Path $work 'nvda_2026.3.2.exe'
$portable = Join-Path $work 'portable'
$bootstrap = Join-Path $work 'bootstrap-config'
$null = New-Item -ItemType Directory -Path $bootstrap
@'
[general]
language = en
showWelcomeDialogAtStartup = False
saveConfigurationOnExit = False
[update]
askedAllowUsageStats = True
autoCheck = False
startupNotification = False
allowUsageStats = False
'@ | Set-Content -Encoding utf8 -LiteralPath (Join-Path $bootstrap 'nvda.ini')
Invoke-WebRequest -Uri $url -OutFile $archive -TimeoutSec 120
if ((Get-Item -LiteralPath $archive).Length -ne $size -or
    (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant() -cne $digest) {
    throw 'Official pinned NVDA asset size or SHA256 mismatch.'
}
Assert-NoNvdaProcess
$setupLog = Join-Path ([IO.Path]::GetFullPath($EvidenceDirectory)) 'nvda-portable-setup.log'
$arguments = @('--create-portable-silent', '--minimal', '--no-sr-flag',
    "--portable-path=`"$portable`"", "--config-path=`"$bootstrap`"", "--log-file=`"$setupLog`"")
$process = Start-Process -FilePath $archive -ArgumentList $arguments -PassThru
if (-not $process.WaitForExit(120000)) {
    # This is the exact process returned by our own Start-Process, never a
    # process-name kill and never nvda --quit (which can affect another copy).
    # The self-extracting installer may own an extraction child. /T is bounded
    # to this still-live process ID, never a machine-wide NVDA process name.
    & taskkill.exe /PID $process.Id /T /F | Out-Null
    throw 'The owned portable NVDA extraction exceeded its deadline.'
}
if ($process.ExitCode -ne 0) { throw "Portable NVDA extraction failed: $($process.ExitCode)" }
Assert-NoNvdaProcess
$executable = Join-Path $portable 'nvda.exe'
if (-not (Test-Path -LiteralPath $executable -PathType Leaf)) {
    throw 'The pinned official installer did not create portable nvda.exe.'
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
    preparation = 'official_create_portable_silent'
    audio_endpoint = (Get-Content -LiteralPath $audioReceipt -Raw | ConvertFrom-Json)
    render_capture = $renderCapture
    existing_nvda = 'ABSENT'
    run_id = $env:GITHUB_RUN_ID
    run_attempt = $env:GITHUB_RUN_ATTEMPT
} | ConvertTo-Json -Depth 12 | Set-Content -Encoding utf8 -LiteralPath (Join-Path $EvidenceDirectory 'nvda-runtime.json')
