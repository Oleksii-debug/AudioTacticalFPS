param(
    [Parameter(Mandatory = $true)][string]$WorkDirectory,
    [Parameter(Mandatory = $true)][string]$EvidenceDirectory,
    [switch]$CleanupAudio
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if (-not $IsWindows -or $env:GITHUB_ACTIONS -cne 'true' -or
    $env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or $env:RUNNER_OS -cne 'Windows') {
    throw 'NVDA preparation requires a disposable GitHub-hosted Windows runner.'
}
$runnerRoot = [IO.Path]::GetFullPath($env:RUNNER_TEMP).TrimEnd('\') + '\'
$work = [IO.Path]::GetFullPath($WorkDirectory)
if (-not $work.StartsWith($runnerRoot, [StringComparison]::OrdinalIgnoreCase) -or
    (-not $CleanupAudio -and (Test-Path -LiteralPath $work))) {
    throw 'Use an absent owned directory inside RUNNER_TEMP.'
}
function Assert-NoNvdaProcess {
    if (@(Get-CimInstance Win32_Process -Filter "Name = 'nvda.exe' OR Name = 'nvda_noUIAccess.exe' OR Name = 'nvda_slave.exe'").Count -ne 0) {
        throw 'An NVDA instance already exists. No instance or profile will be replaced.'
    }
}
Assert-NoNvdaProcess
$audioReceipt = Join-Path ([IO.Path]::GetFullPath($EvidenceDirectory)) 'nvda-audio.json'
$audioClass = [Guid]'4d36e96c-e325-11ce-bfc1-08002be10318'
$audioHardware = 'VBAudioVACWDM'
$audioRegistration = Join-Path $work 'audio\registered-device.txt'
function Save-AudioReceipt($receipt) {
    $receipt | ConvertTo-Json -Depth 8 | Set-Content -Encoding utf8 -LiteralPath $audioReceipt
}
function Read-OwnedAudioRegistration {
    if (-not (Test-Path -LiteralPath $audioRegistration -PathType Leaf)) { return $null }
    $rows = @(Get-Content -LiteralPath $audioRegistration)
    if ($rows.Count -ne 3 -or $rows[0] -notmatch '^ROOT\\RESONANCE_NVDA_AUDIO\\[A-Za-z0-9_&{}-]+$' -or
        [Guid]::Parse($rows[1]) -ne $audioClass -or $rows[2] -cne $audioHardware) {
        throw 'The owned audio registration receipt has an unexpected identity.'
    }
    return [pscustomobject]@{ instance_id = $rows[0]; class_guid = $rows[1]; hardware_id = $rows[2] }
}
function Get-OwnedAudioDevice([string]$instance) {
    if ($instance -notmatch '^ROOT\\RESONANCE_NVDA_AUDIO\\[A-Za-z0-9_&{}-]+$') {
        throw 'Refusing an audio instance outside this preparer namespace.'
    }
    $device = Get-PnpDevice -InstanceId $instance -PresentOnly -ErrorAction SilentlyContinue
    if ($null -eq $device) { return $null }
    $class = Get-PnpDeviceProperty -InstanceId $instance -KeyName 'DEVPKEY_Device_ClassGuid'
    $hardware = Get-PnpDeviceProperty -InstanceId $instance -KeyName 'DEVPKEY_Device_HardwareIds'
    if ([Guid]::Parse([string]$class.Data) -ne $audioClass -or @($hardware.Data) -notcontains $audioHardware) {
        throw 'The exact registered device no longer has the owned class and hardware ID.'
    }
    return $device
}
function Invoke-OwnedProcess([string]$executablePath, [string[]]$processArguments,
                            [string]$logPath, [int]$seconds = 60) {
    $invoke = @{
        FilePath = $executablePath; ArgumentList = $processArguments; PassThru = $true
        RedirectStandardOutput = $logPath; RedirectStandardError = ($logPath + '.stderr')
    }
    $ownedProcess = Start-Process @invoke
    if (-not $ownedProcess.WaitForExit($seconds * 1000)) {
        & taskkill.exe /PID $ownedProcess.Id /T /F | Out-Null
        throw 'The owned audio installation exceeded its deadline.'
    }
    Get-Content -LiteralPath $logPath -ErrorAction SilentlyContinue
    Get-Content -LiteralPath ($logPath + '.stderr') -ErrorAction SilentlyContinue
    if ($ownedProcess.ExitCode -ne 0) { throw "The owned audio installer failed: $($ownedProcess.ExitCode)" }
}
function Remove-OwnedAudioEndpoint {
    if (-not (Test-Path -LiteralPath $audioReceipt -PathType Leaf)) { return }
    $receipt = Get-Content -LiteralPath $audioReceipt -Raw | ConvertFrom-Json
    if ($receipt.run_id -cne $env:GITHUB_RUN_ID -or $receipt.run_attempt -cne $env:GITHUB_RUN_ATTEMPT -or
        $receipt.work_directory -cne $work -or $receipt.initial_state -cne 'ABSENT') {
        throw 'Refusing to remove an audio device not owned by this runner attempt.'
    }
    $registered = Read-OwnedAudioRegistration
    $instances = @($receipt.device_ids)
    if ($null -ne $registered -and $instances -notcontains $registered.instance_id) {
        $instances += $registered.instance_id
    }
    foreach ($instance in $instances) {
        if ($null -ne (Get-OwnedAudioDevice $instance)) {
            # The exact identity is recorded before installation, so this also
            # removes a partially registered node without an installed service.
            Invoke-OwnedProcess (Join-Path $env:SystemRoot 'System32\pnputil.exe') @('/remove-device', $instance) (Join-Path $work 'audio-remove.log') 30
            if ($null -ne (Get-OwnedAudioDevice $instance)) {
                throw 'The exact owned audio device remains present after removal.'
            }
        }
    }
    $receipt.device_ids = $instances
    $receipt | Add-Member -NotePropertyName cleanup -NotePropertyValue 'PASS' -Force
    Save-AudioReceipt $receipt
}
if ($CleanupAudio) { Remove-OwnedAudioEndpoint; exit 0 }

function Initialize-OwnedAudioEndpoint {
    $matching = @(Get-CimInstance Win32_PnPEntity -Filter "ClassGuid = '{$audioClass}'" |
        Where-Object { @($_.HardwareID) -contains $audioHardware })
    $endpoints = @(Get-PnpDevice -Class AudioEndpoint -PresentOnly -ErrorAction SilentlyContinue |
        Where-Object { $_.FriendlyName -match '^CABLE (Input|Output|In ?16 ?Ch)( |$)' })
    if ($matching.Count -ne 0 -or $endpoints.Count -ne 0 -or
        (Test-Path -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Services\VBAudioVACMME')) {
        throw 'A VB-CABLE device already exists. No existing device will be changed.'
    }
    # Vendor Pack46 NOV2026, independently hashed from a matching retained
    # archive; only the official vendor URL is fetched and accepted at runtime.
    # VB-CABLE is used only on this disposable CI VM, never redistributed in the
    # product. Windows validates current signatures and normal kernel policy.
    $url = 'https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip'
    $audio = [ordered]@{
        schema = 1; status = 'FAIL'; preparation = 'ordinary_signed_vbcable_pack46_driver'
        official_source = 'https://vb-audio.com/Cable/'
        download_url = $url; download_bytes = 1324680
        download_sha256 = 'bc44e8974191a5a2427d6c979e2dab08dbb09925f3f435dfa2f0ba3e45b6eb90'
        version = 'Pack46 NOV2026'; driver_version = '3.5.2.0'
        license = 'VB-Audio donationware; CI-only installation; no product redistribution'
        installer = 'system_SetupAPI_NewDev_noninteractive'; third_party_installer = 'NONE'
        work_directory = $work; initial_state = 'ABSENT'; destination = 'local_virtual_audio_cable'
        signing_policy = 'UNCHANGED'; physical_hearing = 'NOT_RUN'
        run_id = $env:GITHUB_RUN_ID; run_attempt = $env:GITHUB_RUN_ATTEMPT
        files = @(); signatures = @(); device_ids = @()
    }
    Save-AudioReceipt $audio
    $audioDirectory = Join-Path $work 'audio'
    $null = New-Item -ItemType Directory -Path $audioDirectory
    $archivePath = Join-Path $work 'VBCABLE_Driver_Pack46.zip'
    $pins = @(
        @('vbMmeCable64_win10.inf', 11361, 'cecf9181b6c85842d707330efc594824a749a1d9e01db46eba0e60e72f0a66ee'),
        @('vbaudio_cable64_win10.sys', 144632, '7ebcbbe7004d185f7b29613cd27fdc2dd71c1712224b767a74d2f66bdc33a7ef'),
        @('vbaudio_cable64_win10.cat', 12993, '5d24c17858b49ad83bb856c66c24c5c2aecdb89cbaae2f8179c15d351124fa9f'),
        @('vbaudio_cable64arm_win10.sys', 152824, '85c217af826c2e1d478b52afc7c2248889c8478030d44e8134bd4c23b8915216')
    )
    try {
        Invoke-WebRequest -Uri $url -OutFile $archivePath -TimeoutSec 120
        if ((Get-Item -LiteralPath $archivePath).Length -ne $audio.download_bytes -or
            (Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash.ToLowerInvariant() -cne $audio.download_sha256) {
            throw 'The official VB-CABLE archive differs from the exact package pin.'
        }
        $archive = [IO.Compression.ZipFile]::OpenRead($archivePath)
        try {
            foreach ($pin in $pins) {
                $entry = $archive.GetEntry($pin[0])
                if ($null -eq $entry -or $entry.FullName -cne $pin[0] -or $entry.Length -ne $pin[1]) {
                    throw "Unexpected pinned driver ZIP entry: $($pin[0])"
                }
                $destination = Join-Path $audioDirectory $pin[0]
                $inputStream = $entry.Open()
                try {
                    $outputStream = [IO.File]::Open($destination, [IO.FileMode]::CreateNew)
                    try { $inputStream.CopyTo($outputStream) } finally { $outputStream.Dispose() }
                } finally { $inputStream.Dispose() }
                if ((Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash.ToLowerInvariant() -cne $pin[2]) {
                    throw "Pinned driver file hash mismatch: $($pin[0])"
                }
                $audio.files += [ordered]@{ file = $pin[0]; bytes = $pin[1]; sha256 = $pin[2] }
            }
        } finally { $archive.Dispose() }
        # Collect both actual trust outcomes before failing, without admitting a
        # merely present, expired, invalid, or untrusted signature.
        foreach ($leaf in @('vbaudio_cable64_win10.sys', 'vbaudio_cable64_win10.cat')) {
            $signature = Get-AuthenticodeSignature -LiteralPath (Join-Path $audioDirectory $leaf)
            $audio.signatures += [ordered]@{
                file = $leaf; status = [string]$signature.Status
                subject = if ($null -ne $signature.SignerCertificate) { $signature.SignerCertificate.Subject } else { $null }
                thumbprint = if ($null -ne $signature.SignerCertificate) { $signature.SignerCertificate.Thumbprint } else { $null }
                timestamp_subject = if ($null -ne $signature.TimeStamperCertificate) { $signature.TimeStamperCertificate.Subject } else { $null }
            }
        }
        $rejected = @($audio.signatures | Where-Object { $_.status -cne 'Valid' })
        if ($rejected.Count -ne 0) {
            throw ('Normal Windows driver trust rejected: ' +
                (($rejected | ForEach-Object { $_.file + '=' + $_.status }) -join ', '))
        }
        if ($audio.signatures[1].subject -notmatch 'CN=Microsoft Windows Hardware Compatibility Publisher(?:,|$)') {
            throw 'The pinned driver catalog is not signed by the expected Microsoft hardware publisher.'
        }
        $audio.audio_services_before_start = @(Get-CimInstance Win32_Service -Filter "Name = 'AudioEndpointBuilder' OR Name = 'Audiosrv'" |
            Select-Object Name, State, StartMode)
        Start-Service AudioEndpointBuilder
        Start-Service Audiosrv
        $installer = Join-Path $PSScriptRoot 'install_owned_nvda_audio.ps1'
        $inf = Join-Path $audioDirectory 'vbMmeCable64_win10.inf'
        $audio.installer_script_sha256 = (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash.ToLowerInvariant()
        $arguments = @('-NoLogo', '-NoProfile', '-NonInteractive', '-File', ('"' + $installer + '"'),
            '-InfPath', ('"' + $inf + '"'), '-RegistrationPath', ('"' + $audioRegistration + '"'))
        Invoke-OwnedProcess (Join-Path $PSHOME 'pwsh.exe') $arguments (Join-Path $work 'audio-install.log') 60
        $registered = Read-OwnedAudioRegistration
        if ($null -eq $registered) { throw 'The owned installer did not record its exact registered instance.' }
        $audio.device_ids = @($registered.instance_id)
        $audio.registration = $registered
        $deadline = [DateTime]::UtcNow.AddSeconds(20)
        $healthy = $false
        do {
            $device = Get-OwnedAudioDevice $registered.instance_id
            $render = @(Get-PnpDevice -Class AudioEndpoint -PresentOnly -ErrorAction SilentlyContinue |
                Where-Object { $_.FriendlyName -match '^CABLE Input(?: \(|$)' -and $_.Status -ceq 'OK' })
            if ($null -ne $device -and $render.Count -eq 1) {
                $problem = Get-PnpDeviceProperty -InstanceId $registered.instance_id -KeyName 'DEVPKEY_Device_ProblemCode'
                $healthy = $device.Status -ceq 'OK' -and [int]$problem.Data -eq 0
                $audio.device_status = @([ordered]@{
                    Name = $device.FriendlyName; Status = $device.Status
                    ConfigManagerErrorCode = $problem.Data; PNPDeviceID = $device.InstanceId
                })
            }
            if ($healthy) { break }
            Start-Sleep -Milliseconds 250
        } while ([DateTime]::UtcNow -lt $deadline)
        if (-not $healthy) { throw 'The exact owned driver and CABLE Input render endpoint did not become healthy.' }
        # Windows' AudioEndpoint PnP identifier contains the IMMDevice endpoint
        # identifier after this fixed SWD\MMDEVAPI prefix. Pass that exact render
        # ID to NVDA, explicitly excluding the separate 16-channel endpoint.
        if ($render[0].InstanceId -notmatch '^SWD\\MMDEVAPI\\(\{0\.0\.0\.00000000\}\.\{[0-9A-Fa-f-]{36}\})$') {
            throw 'The owned render endpoint does not expose a canonical Windows MMDevice ID.'
        }
        $audio.render_endpoint_id = $Matches[1]
        $audio.render_endpoint_name = $render[0].FriendlyName
        $audio.capture_endpoint_name = 'CABLE Output'
        $audio.capture_backend = 'WinMM paired VB-CABLE capture'
        $audio.status = 'PASS'
    } catch {
        $audio.error = $_.Exception.Message
        throw
    } finally {
        $registered = Read-OwnedAudioRegistration
        if ($null -ne $registered) {
            $audio.device_ids = @($registered.instance_id)
            $audio.registration = $registered
        }
        Save-AudioReceipt $audio
        $audio | ConvertTo-Json -Depth 8
    }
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
    existing_nvda = 'ABSENT'
    run_id = $env:GITHUB_RUN_ID
    run_attempt = $env:GITHUB_RUN_ATTEMPT
} | ConvertTo-Json -Depth 8 | Set-Content -Encoding utf8 -LiteralPath (Join-Path $EvidenceDirectory 'nvda-runtime.json')
