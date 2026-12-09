param(
    [string]$BootstrapDirectory = '',
    [Parameter(Mandatory=$true)][string]$ReportPath
)

# Native prerequisites only. Keep CI admission intact: never call the owner-only
# assembler, setup helper, launcher, a model or a physical audio/NVDA operation.
$ErrorActionPreference = 'Stop'
# PowerShell 5.1 can bind advanced script defaults before PSScriptRoot is set.
if (-not $BootstrapDirectory) {
    $BootstrapDirectory = Join-Path $PSScriptRoot '..\..\packaging\owner-bootstrap'
}
if ([Environment]::OSVersion.Platform -ne [PlatformID]::Win32NT -or
    -not [Environment]::Is64BitOperatingSystem -or [IntPtr]::Size -ne 8) {
    throw 'This prerequisite check requires native Windows x64 PowerShell.'
}
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = [Console]::OutputEncoding
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$BootstrapDirectory = [IO.Path]::GetFullPath($BootstrapDirectory)
$ReportPath = [IO.Path]::GetFullPath($ReportPath)
if (Test-Path -LiteralPath $ReportPath) { throw 'Choose a new text report path.' }
New-Item -ItemType Directory -Path (Split-Path -Parent $ReportPath) -Force | Out-Null
. (Join-Path $BootstrapDirectory 'InstallResonanceOnThisPC.ps1')
$lock = Read-BootstrapLock (Join-Path $BootstrapDirectory 'bootstrap.lock.json')
$work = Join-Path ([IO.Path]::GetTempPath()) ('resonance-перевірка-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
$saved = @{}
$environment = @{
    GIT_CONFIG_NOSYSTEM='1'; GIT_CONFIG_GLOBAL=(Join-Path $work 'empty-git-config')
    GIT_CONFIG_COUNT='0'; GIT_TERMINAL_PROMPT='0'; GIT_ASKPASS=''; SSH_ASKPASS=''
    PYTHONUTF8='1'; PYTHONDONTWRITEBYTECODE='1'
    TEMP=$work; TMP=$work
}
$checks = New-Object System.Collections.Generic.List[string]
$result = @{
    status='FAIL'; scope='NATIVE_BOOTSTRAP_PREREQUISITES'
    source_commit=$lock.source_commit; powershell=$PSVersionTable.PSVersion.ToString()
    checks=@(); actual_owner_install='NOT_RUN'; assembler='NOT_RUN'
    sealed_setup='NOT_RUN'; nvda='NOT_RUN'; physical_audio='NOT_RUN'
    runtime_distribution='NOT_PERFORMED'; fixture_directory=$work
}
try {
    foreach ($key in $environment.Keys) {
        $saved[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
        [Environment]::SetEnvironmentVariable($key, $environment[$key], 'Process')
    }
    [IO.File]::WriteAllText($environment.GIT_CONFIG_GLOBAL, '')
    $gitArchive = Join-Path $work 'MinGit.zip'
    $pythonArchive = Join-Path $work 'python.tar.gz'
    # One combined five-minute acquisition budget. The production downloader
    # verifies SHA-256, exact Git size, HTTPS and the body-read timeout.
    $acquisition = [Diagnostics.Stopwatch]::StartNew()
    Get-VerifiedDownload $lock.git $gitArchive -TimeoutSeconds 300
    $remaining = 300 - [int][Math]::Ceiling($acquisition.Elapsed.TotalSeconds)
    if ($remaining -le 0) { throw 'Prerequisite downloads exceeded five minutes.' }
    Get-VerifiedDownload $lock.python $pythonArchive -TimeoutSeconds $remaining
    $checks.Add('Official pinned MinGit and Python bytes acquired by production downloader.')
    $result.downloads = @(
        @{name='MinGit'; url=$lock.git.url; sha256=(Get-FileHash -LiteralPath $gitArchive -Algorithm SHA256).Hash.ToLowerInvariant(); bytes=(Get-Item -LiteralPath $gitArchive).Length},
        @{name='Python'; url=$lock.python.url; sha256=(Get-FileHash -LiteralPath $pythonArchive -Algorithm SHA256).Hash.ToLowerInvariant(); bytes=(Get-Item -LiteralPath $pythonArchive).Length}
    )
    $gitDirectory = Join-Path $work 'git'
    $pythonDirectory = Join-Path $work 'python'
    Expand-Archive -LiteralPath $gitArchive -DestinationPath $gitDirectory
    New-Item -ItemType Directory -Path $pythonDirectory | Out-Null
    # Exercise production's ASCII-relative tar arguments from a Unicode cwd.
    Invoke-BootstrapProcess (Join-Path $env:SystemRoot 'System32\tar.exe') @('-xzf', 'python.tar.gz', '-C', 'python') $work
    $git = Join-Path $gitDirectory 'cmd\git.exe'
    $python = Join-Path $pythonDirectory 'python\python.exe'
    if (-not (Test-Path -LiteralPath $git -PathType Leaf) -or
        -not (Test-Path -LiteralPath $python -PathType Leaf)) {
        throw 'The downloaded archives do not have the production executable layout.'
    }
    $checks.Add('Native Git/Python archive layouts extracted under a Unicode directory.')
    $source = Join-Path $work 'source'
    Invoke-BootstrapProcess $git @('init', $source) $work
    Invoke-BootstrapProcess $git @('-C', $source, 'config', 'core.autocrlf', 'false') $work
    Invoke-BootstrapProcess $git @('-C', $source, 'remote', 'add', 'origin', $lock.repository) $work
    Invoke-BootstrapProcess $git @('-C', $source, '-c', 'credential.helper=', '-c', 'core.askpass=',
        '-c', 'http.extraHeader=', 'fetch', '--depth=1', 'origin', $lock.source_commit) $work
    Invoke-BootstrapProcess $git @('-C', $source, 'checkout', '--detach', $lock.source_commit) $work
    Invoke-BootstrapProcess $git @('-C', $source, 'fsck', '--strict', '--no-reflogs') $work
    $actualCommit = & $git -C $source rev-parse HEAD
    if ($global:LASTEXITCODE -ne 0 -or $actualCommit -cne $lock.source_commit) {
        throw 'The anonymous checkout differs from the selected exact source.'
    }
    $dirty = @(& $git -C $source status --porcelain=v1 -z --untracked-files=all --ignore-submodules=none --ignored=matching)
    if ($global:LASTEXITCODE -ne 0 -or $dirty.Count -ne 0) { throw 'The fetched checkout is not clean.' }
    $sourceLock = Join-Path $source 'carr-library\packaging\windows-python.json'
    $sourceLockHash = (Get-FileHash -LiteralPath $sourceLock -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($sourceLockHash -cne $lock.python_source_lock_sha256) {
        throw 'The bootstrap Python pin does not match the actual selected source lock.'
    }
    $checks.Add('Anonymous public Git fetch reaches the exact clean source and matching Python lock.')
    $result.python_source_lock_sha256 = $sourceLockHash
    $venv = Join-Path $work 'build-environment'
    Invoke-BootstrapProcess $python @('-I', '-B', '-X', 'utf8', '-m', 'venv', '--copies', $venv) $work
    $probe = Join-Path $work 'verify_python.py'
    $probeText = @'
import json
from pathlib import Path
import sys

expected = tuple(map(int, sys.argv[1].split('.')))
assert sys.version_info[:3] == expected, (sys.version, expected)
assert Path(sys.prefix).resolve() == Path(sys.argv[2]).resolve(), sys.prefix
assert sys.prefix != sys.base_prefix, 'A separate build environment was not created.'
path = Path(sys.argv[3])
path.write_text('Resonance Unicode path works\n', encoding='utf-8')
assert path.read_text(encoding='utf-8') == 'Resonance Unicode path works\n'
print(json.dumps({'status': 'PASS', 'python': sys.version, 'separate_venv': True}))
'@
    [IO.File]::WriteAllText($probe, $probeText, (New-Object System.Text.UTF8Encoding($false)))
    $expectedVersion = '{0}.{1}.{2}' -f $lock.python.major, $lock.python.minor, $lock.python.patch
    Invoke-BootstrapProcess (Join-Path $venv 'Scripts\python.exe') @('-I', '-B', '-X', 'utf8',
        $probe, $expectedVersion, $venv, (Join-Path $work 'перевірка.txt')) $work
    $checks.Add('Pinned native Python creates a separate venv and reads/writes Unicode paths.')
    $result.python_version = $expectedVersion
    $result.status = 'PASS'
}
catch {
    $result.error = $_.Exception.Message
    throw
}
finally {
    foreach ($key in $saved.Keys) {
        [Environment]::SetEnvironmentVariable($key, $saved[$key], 'Process')
    }
    $result.checks = @($checks)
    $json = $result | ConvertTo-Json -Depth 7
    [IO.File]::WriteAllText($ReportPath, ($json + [Environment]::NewLine), (New-Object System.Text.UTF8Encoding($false)))
    Write-Host $json
}
