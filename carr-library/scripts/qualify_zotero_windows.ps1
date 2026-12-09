param(
    [Parameter(Mandatory = $true)][string]$Python,
    [Parameter(Mandatory = $true)][string]$Results
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

if (-not $IsWindows) { throw 'This qualification requires native Windows.' }
$source = (git rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or $source -cne $env:GITHUB_SHA) { throw 'Source identity mismatch' }
$Results = [IO.Path]::GetFullPath($Results)
$lock = Get-Content -Raw scripts/zotero_qualification/source-lock.json | ConvertFrom-Json
$root = Join-Path $env:RUNNER_TEMP "res11-zotero-$env:GITHUB_RUN_ID-$env:GITHUB_RUN_ATTEMPT"
if (Test-Path -LiteralPath $root) { throw 'Native qualification directory must be new.' }
New-Item -ItemType Directory -Path $root | Out-Null
$installer = Join-Path $root 'Zotero-7.0.15_x64_setup.exe'
$runtime = Join-Path $root 'runtime'
$work = Join-Path $root 'synthetic-interchange'
$sevenzip = Join-Path $env:ProgramFiles '7-Zip/7z.exe'
if (-not (Test-Path -LiteralPath $sevenzip)) { throw 'Runner has no declared 7-Zip extractor.' }

# Extract the fixed official archive only. No installer is executed and no
# existing Zotero installation, registry entry, library or profile is used.
Invoke-WebRequest -Uri $lock.windows_x64.url -OutFile $installer -TimeoutSec 180
$archiveHash = (Get-FileHash -LiteralPath $installer -Algorithm SHA256).Hash.ToLowerInvariant()
if ($archiveHash -cne $lock.windows_x64.sha256) { throw 'Zotero archive hash mismatch.' }
$signature = Get-AuthenticodeSignature -LiteralPath $installer
if ($signature.Status -ne 'Valid' -or -not $signature.SignerCertificate) {
    throw "Official Zotero installer signature is not valid: $($signature.Status)"
}
& $sevenzip x -y "-o$runtime" $installer | Set-Content (Join-Path $Results 'runtime-extraction.txt')
if ($LASTEXITCODE -ne 0) { throw 'Zotero archive extraction failed.' }
$executables = @(Get-ChildItem -LiteralPath $runtime -Recurse -File -Filter '*.exe')
$zotero = @($executables | Where-Object { $_.Name -ieq 'zotero.exe' })
if ($zotero.Count -ne 1) { throw 'Expected exactly one extracted Zotero executable.' }
$exe = $zotero[0].FullName
$runtimeReceipt = [ordered]@{
    schema = 'resonance-zotero-acquisition/1'
    candidate_sha = $source
    official_url = $lock.windows_x64.url
    archive_sha256 = $archiveHash
    signature_status = [string]$signature.Status
    signer = $signature.SignerCertificate.Subject
    signer_thumbprint = $signature.SignerCertificate.Thumbprint
    runtime_installed = $false
    executables = @($executables | Sort-Object FullName | ForEach-Object {
        [ordered]@{ path = $_.FullName; sha256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant() }
    })
}
$runtimeReceipt | ConvertTo-Json -Depth 8 | Set-Content (Join-Path $Results 'runtime-acquisition.json')

$basePython = (& $Python -B -c 'import sys; print(sys._base_executable)').Trim()
if ($LASTEXITCODE -ne 0) { throw 'Cannot identify the owned Python interpreter.' }
$programs = @(@($Python, $basePython) + @($executables.FullName) | Sort-Object -Unique)
$group = "RES11-Zotero-$env:GITHUB_RUN_ID-$env:GITHUB_RUN_ATTEMPT"
$profilesBefore = @(Get-NetFirewallProfile -ErrorAction Stop | Sort-Object Name | ForEach-Object {
    [ordered]@{ Name = [string]$_.Name; Enabled = [string]$_.Enabled }
})
if ($profilesBefore.Count -ne 3 -or @(Compare-Object @('Domain', 'Private', 'Public') @($profilesBefore | ForEach-Object { $_.Name })).Count -ne 0) {
    throw 'The complete original firewall profile inventory is required.'
}
[ordered]@{ profiles = $profilesBefore } | ConvertTo-Json -Depth 5 |
    Set-Content (Join-Path $Results 'firewall-profiles-original.json')
if (@(Get-NetFirewallRule -Group $group -ErrorAction SilentlyContinue).Count -ne 0) {
    throw 'An owned qualification firewall group already exists.'
}
$windowsReceipt = $null

function Confirm-OutboundBlock([string]$Phase) {
    $rules = @(Get-NetFirewallRule -PolicyStore ActiveStore -Group $group)
    $actualPrograms = @($rules | Get-NetFirewallApplicationFilter | ForEach-Object { $_.Program } | Sort-Object -Unique)
    $currentProfiles = @(Get-NetFirewallProfile -PolicyStore ActiveStore)
    if ($rules.Count -ne $programs.Count -or
        @($rules | Where-Object { $_.Enabled -ne 'True' -or $_.Direction -ne 'Outbound' -or $_.Action -ne 'Block' }).Count -ne 0 -or
        @(Compare-Object $programs $actualPrograms).Count -ne 0 -or
        $currentProfiles.Count -ne 3 -or
        @($currentProfiles | Where-Object { $_.Enabled -ne 'True' -or $_.AllowLocalFirewallRules -eq 'False' }).Count -ne 0) {
        throw 'Exact outbound program block is not active.'
    }
    [ordered]@{
        schema = 'resonance-zotero-process-firewall/1'
        candidate_sha = $source
        phase = $Phase
        status = 'ACTIVE_SCOPED_OUTBOUND_BLOCK'
        programs = $actualPrograms
        profiles = @($currentProfiles | Select-Object Name, Enabled, AllowLocalFirewallRules)
        packet_capture = 'NOT_RUN'
    } | ConvertTo-Json -Depth 8 | Set-Content (Join-Path $Results "firewall-$Phase.json")
}

try {
    Set-NetFirewallProfile -Profile Domain, Private, Public -Enabled True -ErrorAction Stop
    for ($index = 0; $index -lt $programs.Count; $index++) {
        $program = $programs[$index]
        New-NetFirewallRule -Name "$group-$index" -DisplayName "$group-$index" -Group $group `
            -Direction Outbound -Action Block -Program $program -Profile Any -RemoteAddress Any -Enabled True -ErrorAction Stop | Out-Null
    }
    Confirm-OutboundBlock 'before'
    & $Python -B scripts/qualify_zotero_interchange.py --zotero $exe --work $work --timeout 180 2>&1 |
        Tee-Object (Join-Path $Results 'native-driver.txt')
    $nativeResult = $LASTEXITCODE
    Confirm-OutboundBlock 'after'
    if ($nativeResult -ne 0) { throw "Actual Zotero interchange failed: exit $nativeResult" }
    $qualification = Get-Content -Raw (Join-Path $work 'qualification.json') | ConvertFrom-Json
    if ($qualification.status -cne 'PASS' -or $qualification.candidate_sha -cne $source -or
        $qualification.platform -cne 'WINNT' -or -not $qualification.native_process_restarted -or
        $qualification.native_saved_items -ne 4 -or $qualification.native_export_roundtrips.Count -ne 8) {
        throw 'Native Windows qualification receipt is incomplete.'
    }
    foreach ($record in $runtimeReceipt.executables) {
        if ((Get-FileHash -LiteralPath $record.path -Algorithm SHA256).Hash.ToLowerInvariant() -cne $record.sha256) {
            throw 'Runtime executable changed during qualification.'
        }
    }
    $windowsReceipt = [ordered]@{
        schema = 'resonance-zotero-windows-qualification/1'
        status = 'PASS'
        candidate_sha = $source
        source_tree = (git rev-parse HEAD:carr-library/src).Trim()
        qualification_sha256 = (Get-FileHash -LiteralPath (Join-Path $work 'qualification.json') -Algorithm SHA256).Hash.ToLowerInvariant()
        native_process_firewall = 'VERIFIED_BEFORE_AND_AFTER'
        actual_runtime = 'Zotero 7.0.15 Windows x64, official SHA256 and Authenticode verified'
        actual_interchange = 'RIS and CSL JSON, native database save/restart, native APA bibliography, product reimport'
        word_com = 'NOT_RUN'
        physical_keyboard_nvda = 'NOT_RUN'
        personal_profile_access = $false
    }
} finally {
    $cleanupFailures = [System.Collections.Generic.List[string]]::new()
    # Preserve synthetic text even when the real process or a check fails.
    try {
        if (Test-Path -LiteralPath $work) {
            $evidence = Join-Path $Results 'native'
            New-Item -ItemType Directory -Force -Path $evidence | Out-Null
            Get-ChildItem -LiteralPath $work -File | Where-Object { $_.Extension -in @('.json', '.txt') } |
                Copy-Item -Destination $evidence
            foreach ($child in @('inputs', 'exports', 'originals')) {
                $path = Join-Path $work $child
                if (Test-Path -LiteralPath $path) { Copy-Item -LiteralPath $path -Destination $evidence -Recurse }
            }
        }
    } catch { $cleanupFailures.Add($_.Exception.Message) }
    $ownedRules = @(Get-NetFirewallRule -Group $group -ErrorAction SilentlyContinue)
    foreach ($rule in $ownedRules) {
        try {
            if (-not $rule.Name.StartsWith("$group-")) { throw 'Foreign rule in owned cleanup.' }
            Remove-NetFirewallRule -Name $rule.Name -ErrorAction Stop
        } catch { $cleanupFailures.Add($_.Exception.Message) }
    }
    $remaining = @(Get-NetFirewallRule -Group $group -ErrorAction SilentlyContinue).Count
    if ($remaining -ne 0) { $cleanupFailures.Add('An owned firewall rule remains.') }
    $restored = @()
    foreach ($profile in $profilesBefore) {
        try {
            Set-NetFirewallProfile -Profile $profile.Name -Enabled $profile.Enabled -ErrorAction Stop
            $after = Get-NetFirewallProfile -Name $profile.Name -ErrorAction Stop
            if ([string]$after.Enabled -cne $profile.Enabled) { throw 'Original firewall profile was not restored.' }
            $restored += [ordered]@{ Name = $profile.Name; Enabled = [string]$after.Enabled }
        } catch { $cleanupFailures.Add($_.Exception.Message) }
    }
    [ordered]@{
        status = $(if ($cleanupFailures.Count -eq 0) { 'PASS' } else { 'FAIL' })
        restored_profiles = $restored
        remaining_owned_rules = $remaining
        failures = $cleanupFailures.ToArray()
    } | ConvertTo-Json -Depth 6 | Set-Content (Join-Path $Results 'firewall-cleanup.json')
    if ($cleanupFailures.Count -ne 0) { throw 'Owned firewall cleanup or profile restoration failed.' }
}
$windowsReceipt | ConvertTo-Json -Depth 6 | Set-Content (Join-Path $Results 'windows-qualification.json')
