param([string]$BootstrapDirectory = (Join-Path $PSScriptRoot '..\..\packaging\owner-bootstrap'))

# Native Windows PowerShell checks only. No package/model acquisition, genuine
# owner installation, UI/NVDA, or real playback is claimed by this diagnostic.
$ErrorActionPreference = 'Stop'
$BootstrapDirectory = [IO.Path]::GetFullPath($BootstrapDirectory)
$scriptFile = Join-Path $BootstrapDirectory 'InstallResonanceOnThisPC.ps1'
$errors = $null
$tokens = $null
[System.Management.Automation.Language.Parser]::ParseFile($scriptFile, [ref]$tokens, [ref]$errors) | Out-Null
if ($errors.Count -ne 0) { throw ($errors | Out-String) }
$raw = [IO.File]::ReadAllBytes($scriptFile)
if ($raw.Length -lt 3 -or $raw[0] -ne 239 -or $raw[1] -ne 187 -or $raw[2] -ne 191) {
    throw 'Windows PowerShell Ukrainian source must retain its UTF-8 BOM.'
}
. $scriptFile

function Expect-Error([scriptblock]$Action, [string]$Message) {
    try { & $Action | Out-Null }
    catch { return }
    throw $Message
}

$work = Join-Path ([IO.Path]::GetTempPath()) ('resonance-bootstrap-test-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
$passed = New-Object System.Collections.Generic.List[string]
$lockPath = Join-Path $BootstrapDirectory 'bootstrap.lock.json'
$lock = Read-BootstrapLock $lockPath
$passed.Add('Locked source and HTTPS tools parse on native Windows PowerShell.')

# Genuine command-line execution: ordinary stderr must not turn a zero native
# exit into failure, and a nonzero exit must propagate to the caller.
$command = Join-Path $env:SystemRoot 'System32\cmd.exe'
Invoke-BootstrapProcess $command @('/d', '/c', 'echo diagnostic progress 1>&2 & exit /b 0') $work
Expect-Error { Invoke-BootstrapProcess $command @('/d', '/c', 'exit /b 7') $work } 'A native failure was ignored.'
Invoke-BootstrapProcess $command @('/d', '/c', 'exit /b 0') $work
Expect-Error { Invoke-BootstrapProcess (Join-Path $work 'missing.exe') @() $work } 'Missing executable inherited a successful exit code.'
$passed.Add('Actual native stderr, nonzero process-exit, and missing executable handling.')

$output = Join-Path $work 'installation'
$bundle = Join-Path $output 'bundle'
New-Item -ItemType Directory -Path $bundle -Force | Out-Null
$launcher = Join-Path $bundle 'ResearchLibrary.exe'
[IO.File]::WriteAllText($launcher, 'SYNTHETIC RECEIPT FIXTURE; NOT AN EXECUTABLE')
$receiptPath = Join-Path $output 'local-install-receipt.json'
$good = @{
    status='PASS'; installation='PASS'; audio='PASS'; process_cleanup='CONFIRMED'
    source_commit=$lock.source_commit; bundle=$bundle; launcher=$launcher
}
function Save-Receipt($Value) {
    $Value | ConvertTo-Json | Set-Content -LiteralPath $receiptPath -Encoding UTF8
}
Save-Receipt $good
$accepted = Assert-InstallationReceipt $output $lock.source_commit
if ($accepted -ine $launcher) { throw 'The verified launcher was not returned.' }
$passed.Add('Exact synthetic installation receipt resolves the expected owned launcher.')
foreach ($key in @('status', 'installation', 'audio', 'process_cleanup', 'source_commit')) {
    $bad = $good.Clone()
    $bad[$key] = 'FAIL'
    Save-Receipt $bad
    Expect-Error { Assert-InstallationReceipt $output $lock.source_commit } ('Invalid receipt accepted: ' + $key)
}
$bad = $good.Clone()
$outside = Join-Path $work 'foreign.exe'
[IO.File]::WriteAllText($outside, 'SYNTHETIC FIXTURE')
$bad.launcher = $outside
Save-Receipt $bad
Expect-Error { Assert-InstallationReceipt $output $lock.source_commit } 'An external launcher was accepted.'
$passed.Add('Failed audio/setup/source/cleanup and foreign launcher receipts are refused.')

# Keep the actual CI environment intact. CI must stop before any destination
# directory, download, source checkout or executable installation is created.
if ($env:CI -or $env:GITHUB_ACTIONS) {
    $forbidden = Join-Path $work 'must-not-be-created'
    Expect-Error {
        Invoke-ResonanceBootstrap -LockPath $lockPath -DestinationRoot $forbidden -NoLaunch
    } 'CI was incorrectly admitted as the owner PC.'
    if (Test-Path -LiteralPath $forbidden) { throw 'CI refusal created installation state.' }
    $passed.Add('Actual CI environment is refused before mutation; environment not removed.')
}

$result = @{
    status='PASS'; scope='NATIVE_POWERSHELL_BOOTSTRAP_BOUNDARIES'
    powershell=$PSVersionTable.PSVersion.ToString(); checks=@($passed)
    actual_owner_install='NOT_RUN'; network_download='NOT_RUN'
    nvda='NOT_RUN'; physical_audio='NOT_RUN'; fixture_directory=$work
}
$result | ConvertTo-Json -Depth 6
