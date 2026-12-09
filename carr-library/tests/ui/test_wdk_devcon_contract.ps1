param([Parameter(Mandatory = $true)][string]$EvidenceDirectory)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if (-not $IsWindows) { throw 'The DevCon contract requires actual Windows Authenticode APIs.' }
. (Join-Path $PSScriptRoot '..\..\scripts\wdk_devcon.ps1')

$checks = [Collections.Generic.List[string]]::new()
function Check([bool]$Condition, [string]$Label) {
    if (-not $Condition) { throw $Label }
    $checks.Add($Label)
}
function Reject([scriptblock]$Action, [string]$Label) {
    $rejected = $false
    try { & $Action | Out-Null } catch { $rejected = $true }
    Check $rejected $Label
}

# These X.500 names exercise OID parsing only, never native signature trust.
$name = [Security.Cryptography.X509Certificates.X500DistinguishedName]::new(
    'CN=Windows, O=Microsoft Corporation, C=US')
Check ((Get-DevConSignerOrganization $name) -ceq 'Microsoft Corporation') 'actual organization attribute is parsed'
foreach ($subject in @('CN=Microsoft Corporation, O=Another Corporation, C=US',
                        'CN="O=Microsoft Corporation", O=Another Corporation, C=US',
                        'CN=Microsoft Corporation, C=US')) {
    $name = [Security.Cryptography.X509Certificates.X500DistinguishedName]::new($subject)
    Reject { Get-DevConSignerOrganization $name } 'a misleading subject is not Microsoft publisher evidence'
}

$originalProgramFiles = ${env:ProgramFiles(x86)}
$root = Join-Path $env:RUNNER_TEMP ('wdk-devcon-contract-' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $root
$observed = $null
try {
    $fakeRoot = Join-Path $root 'absent-kit'
    ${env:ProgramFiles(x86)} = $fakeRoot
    $candidates = @(Get-WdkDevConCandidates)
    Check ($candidates.Count -eq 2 -and
           $candidates[0] -ceq (Join-Path $fakeRoot 'Windows Kits\10\Tools\10.0.26100.0\x64\devcon.exe') -and
           $candidates[1] -ceq (Join-Path $fakeRoot 'Windows Kits\10\Tools\x64\devcon.exe')) 'only the two bounded WDK candidates are searched'
    $missingCopy = Join-Path $root 'missing.exe'
    Reject { Copy-InstalledWdkDevCon $missingCopy } 'absent installed candidates fail without a download or PATH fallback'
    Check (-not (Test-Path -LiteralPath $missingCopy)) 'missing candidate failure creates no executable'
    ${env:ProgramFiles(x86)} = $originalProgramFiles

    $bad = Join-Path $root 'bad.exe'
    [IO.File]::WriteAllBytes($bad, [byte[]]::new(256))
    Reject { Open-QualifiedDevCon $bad } 'non-PE input is rejected'
    $bytes = [byte[]]::new(256)
    $bytes[0] = 0x4d; $bytes[1] = 0x5a; $bytes[0x3c] = 0x80
    $bytes[0x80] = 0x50; $bytes[0x81] = 0x45
    $bytes[0x84] = 0x4c; $bytes[0x85] = 0x01
    [IO.File]::WriteAllBytes($bad, $bytes)
    Reject { Open-QualifiedDevCon $bad } 'x86 PE input is rejected'
    $bytes[0x84] = 0x64; $bytes[0x85] = 0x86
    [IO.File]::WriteAllBytes($bad, $bytes)
    Check ((Get-AuthenticodeSignature -LiteralPath $bad).Status -ne
           [System.Management.Automation.SignatureStatus]::Valid) 'synthetic x64 input does not have native Valid trust'
    Reject { Open-QualifiedDevCon $bad } 'untrusted x64 input is rejected without execution'

    $destination = Join-Path $root 'devcon-x64.exe'
    $observed = Copy-InstalledWdkDevCon $destination
    Check ($observed.selection -ceq 'installed_wdk_x64' -and
           $observed.source.sha256 -ceq $observed.copied.sha256) 'actual installed and copied DevCon identity agrees'
    $locked = Open-QualifiedDevCon $destination
    try {
        Assert-DevConCopyIdentity $observed.copied $locked.Observation
        $observed.used = $locked.Observation
        Reject { [IO.File]::WriteAllText($destination, 'replacement') } 'qualified read lock prevents mutation before use'
    } finally { $locked.Stream.Dispose() }
    Reject { Copy-InstalledWdkDevCon $destination } 'an existing owned copy is never overwritten'
    Check ((Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash.ToLowerInvariant() -ceq
           $observed.copied.sha256) 'failed overwrite preserves the qualified bytes'
    $stream = [IO.File]::Open($destination, [IO.FileMode]::Append, [IO.FileAccess]::Write)
    try { $stream.WriteByte(1) } finally { $stream.Dispose() }
    Reject {
        $changed = Open-QualifiedDevCon $destination
        try { Assert-DevConCopyIdentity $observed.copied $changed.Observation }
        finally { $changed.Stream.Dispose() }
    } 'modified copied bytes fail native qualification or exact identity recheck'
} finally {
    ${env:ProgramFiles(x86)} = $originalProgramFiles
    # This unique directory was created by this process; no installed WDK file,
    # driver, certificate or existing NVDA instance was modified or executed.
    Remove-Item -LiteralPath $root -Recurse -Force
}
$null = New-Item -ItemType Directory -Force -Path $EvidenceDirectory
[ordered]@{
    schema = 1
    test = 'installed_wdk_devcon_contract'
    checks = $checks.ToArray()
    observed_devcon = $observed
    devcon_execution = 'NOT_RUN'
    driver_installation = 'NOT_RUN'
    native_nvda_acceptance = 'NOT_RUN'
} | ConvertTo-Json -Depth 12 | Set-Content -Encoding utf8 -LiteralPath (Join-Path $EvidenceDirectory 'devcon-contract.json')
Write-Output ("DevCon prerequisite contract passed: {0} checks; no DevCon execution or driver installation." -f $checks.Count)
