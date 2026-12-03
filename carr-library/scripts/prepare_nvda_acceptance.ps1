param(
    [Parameter(Mandatory = $true)][string]$WorkDirectory,
    [Parameter(Mandatory = $true)][string]$EvidenceDirectory
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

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
    (Test-Path -LiteralPath $work)) {
    throw 'Use a new, absent work directory inside RUNNER_TEMP.'
}
function Assert-NoNvdaProcess {
    $existing = @(Get-CimInstance Win32_Process -Filter "Name = 'nvda.exe' OR Name = 'nvda_noUIAccess.exe' OR Name = 'nvda_slave.exe'")
    if ($existing.Count -ne 0) {
        throw 'An NVDA process already exists. No instance or configuration will be replaced.'
    }
}
Assert-NoNvdaProcess

# Immutable official release asset; release API was checked on 2026-12-03.
# https://api.github.com/repos/nvaccess/nvda/releases/tags/release-2026.3.2
$version = '2026.3.2'
$url = 'https://github.com/nvaccess/nvda/releases/download/release-2026.3.2/nvda_2026.3.2.exe'
$size = 70215952
$digest = 'daf2abfe6f94ba4cb842d39f1a65224a6c6954ad1cb965332d554b70169bd13e'
$null = New-Item -ItemType Directory -Path $work
$null = New-Item -ItemType Directory -Force -Path $EvidenceDirectory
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
    existing_nvda = 'ABSENT'
    run_id = $env:GITHUB_RUN_ID
    run_attempt = $env:GITHUB_RUN_ATTEMPT
} | ConvertTo-Json | Set-Content -Encoding utf8 -LiteralPath (Join-Path $EvidenceDirectory 'nvda-runtime.json')
