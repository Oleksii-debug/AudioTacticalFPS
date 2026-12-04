param(
    [Parameter(Mandatory=$true)][string]$Product,
    [Parameter(Mandatory=$true)][string]$Work,
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{64}$')][string]$PlanSha256,
    [Parameter(Mandatory=$true)][string]$Controller,
    [switch]$RestoreOnly
)
$ErrorActionPreference = 'Stop'
$SourceCommit = 'a4427b6336b4315a3153900d48a19e3015873470'
$SourceTree = 'a65b906376c57d0d0be422ea772a28691186d09c'
$Product = (Resolve-Path -LiteralPath $Product -ErrorAction Stop).Path
$Work = (Resolve-Path -LiteralPath $Work -ErrorAction Stop).Path
$Controller = (Resolve-Path -LiteralPath $Controller -ErrorAction Stop).Path
$Evidence = Join-Path $Work 'evidence'
$head = & git --no-replace-objects -C $Product rev-parse HEAD
if ($LASTEXITCODE -ne 0 -or $head -cne $SourceCommit) { throw 'The exact canonical product commit differs.' }
$tree = & git --no-replace-objects -C $Product rev-parse 'HEAD^{tree}'
if ($LASTEXITCODE -ne 0 -or $tree -cne $SourceTree) { throw 'The exact canonical product tree differs.' }
function Read-BoundedJson([string]$Path, [long]$Maximum = 2097152, [string]$ExpectedSha256 = '') {
    $file = Get-Item -LiteralPath $Path -ErrorAction Stop
    if ($file.PSIsContainer -or $file.Length -gt $Maximum -or $file.Length -lt 0 -or
        ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Expected an ordinary bounded same-run JSON record.'
    }
    $length = $file.Length
    $created = $file.CreationTimeUtc.Ticks
    $modified = $file.LastWriteTimeUtc.Ticks
    $stream = [IO.FileStream]::new($file.FullName, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    try {
        if ($stream.Length -ne $length) { throw 'The original JSON length changed before holding.' }
        $raw = [byte[]]::new([int]$length)
        $offset = 0
        while ($offset -lt $raw.Length) {
            $count = $stream.Read($raw, $offset, $raw.Length - $offset)
            if ($count -le 0) { throw 'The held JSON record ended prematurely.' }
            $offset += $count
        }
        if ($stream.ReadByte() -ne -1 -or $stream.Length -ne $length) { throw 'The held JSON length changed.' }
        if ($ExpectedSha256 -cne '') {
            if ($ExpectedSha256 -cnotmatch '^[0-9a-f]{64}$') { throw 'The independent JSON digest is invalid.' }
            $hasher = [Security.Cryptography.SHA256]::Create()
            try { $digest = [BitConverter]::ToString($hasher.ComputeHash($raw)).Replace('-', '').ToLowerInvariant() }
            finally { $hasher.Dispose() }
            if ($digest -cne $ExpectedSha256) { throw 'The same bytes used for JSON differ from the admitted plan digest.' }
        }
        $value = [Text.UTF8Encoding]::new($false, $true).GetString($raw) | ConvertFrom-Json -AsHashtable
        $after = Get-Item -LiteralPath $Path -ErrorAction Stop
        if ($after.PSIsContainer -or $after.Length -ne $length -or
            $after.CreationTimeUtc.Ticks -ne $created -or $after.LastWriteTimeUtc.Ticks -ne $modified -or
            ($after.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'The ordinary JSON path changed while its source handle was held.'
        }
        return $value
    } finally { $stream.Dispose() }
}
$planPath = Join-Path $Work 'plan.json'
$plan = Read-BoundedJson $planPath 2097152 $PlanSha256
if ($plan.schema -cne 'resonance.public-installed-hymt3-plan/1' -or
    $plan.application_commit -cne $SourceCommit -or $plan.application_tree -cne $SourceTree -or
    $plan.work -cne $Work -or $plan.product -cne $Product -or
    $plan.control.workflow_commit -cne $env:GITHUB_SHA) {
    throw 'The exact public preparation plan is not this product, control or owned work.'
}
$programs = @($plan.firewall_programs | ForEach-Object { [IO.Path]::GetFullPath([string]$_) })
if ($programs.Count -ne 29 -or @($programs | Sort-Object -Unique).Count -ne 29) {
    throw 'The original 29-interpreter/PowerShell/native executable inventory differs.'
}
$remote = @('0.0.0.0-126.255.255.255', '128.0.0.0-255.255.255.255',
    '::2-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff')
$requestPath = Join-Path $Evidence 'firewall-owned-request.json'
function Get-RequiredPackagePolicy {
    param([string[]]$Programs, [string[]]$RuleNames, [string[]]$RemoteAddresses)
    if ((Get-Service MpsSvc).Status -ne 'Running') { throw 'Windows Firewall stopped during qualification.' }
    $active = @(Get-NetFirewallProfile -PolicyStore ActiveStore)
    if ($active.Count -ne 3 -or @($active | Where-Object { $_.Enabled -ne 'True' }).Count -ne 0 -or
        @((Compare-Object @('Domain','Private','Public') @($active | ForEach-Object { [string]$_.Name }))).Count -ne 0) {
        throw 'An active Windows Firewall profile is no longer enabled.'
    }
    if ($Programs.Count -ne $RuleNames.Count) { throw 'The owned firewall program inventory changed.' }
    $observed = @()
    for ($index = 0; $index -lt $Programs.Count; $index++) {
        $rules = @(Get-NetFirewallRule -PolicyStore ActiveStore -Name $RuleNames[$index] -ErrorAction Stop)
        if ($rules.Count -ne 1) { throw 'The exact owned firewall rule is missing or ambiguous.' }
        $rule = $rules[0]
        $application = $rule | Get-NetFirewallApplicationFilter -ErrorAction Stop
        $addressFilter = $rule | Get-NetFirewallAddressFilter -ErrorAction Stop
        $addresses = @($addressFilter.RemoteAddress)
        $ports = $rule | Get-NetFirewallPortFilter -ErrorAction Stop
        if (@($addressFilter.LocalAddress).Count -ne 1 -or [string]$addressFilter.LocalAddress -cne 'Any' -or
            [string]$ports.Protocol -cne 'Any' -or [string]$ports.LocalPort -cne 'Any' -or [string]$ports.RemotePort -cne 'Any') {
            throw 'The exact all-protocol egress rule acquired a local address or port restriction.'
        }
        if ($rule.Enabled -ne 'True' -or $rule.Direction -ne 'Outbound' -or $rule.Action -ne 'Block' -or [string]$rule.Profile -cne 'Any' -or $application.Program -ne $Programs[$index]) {
            throw 'The observed native egress rule differs from its required program.'
        }
        if (@(Compare-Object ($RemoteAddresses | Sort-Object) ($addresses | Sort-Object)).Count -ne 0) {
            throw 'The observed egress rule differs from the exact phase address ranges.'
        }
        $observed += @{ name=$rule.Name; program=$application.Program; enabled=[string]$rule.Enabled
                        direction=[string]$rule.Direction; action=[string]$rule.Action; profile=[string]$rule.Profile; remote_address=$addresses
                        local_address=@($addressFilter.LocalAddress); protocol=[string]$ports.Protocol
                        local_port=@($ports.LocalPort); remote_port=@($ports.RemotePort) }
    }
    return @{ firewall_service=[string](Get-Service MpsSvc).Status; active_profiles=@($active | Sort-Object Name | ForEach-Object { @{name=$_.Name; enabled=[string]$_.Enabled} })
              programs=$observed }
}

function Read-PersistentProfiles {
    $rows = @(Get-NetFirewallProfile -PolicyStore PersistentStore -ErrorAction Stop |
        Sort-Object Name | ForEach-Object { [ordered]@{ name=[string]$_.Name; enabled=[string]$_.Enabled } })
    if ($rows.Count -ne 3 -or (($rows | ForEach-Object { $_.name }) -join ',') -cne 'Domain,Private,Public') {
        throw 'The original three persistent firewall profiles are required.'
    }
    return $rows
}


function Assert-OwnedRequest($Request) {
    if ($Request.schema -cne 'resonance.canonical-hymt-owned-firewall/1' -or
        $Request.source_commit -cne $SourceCommit -or $Request.source_tree -cne $SourceTree -or
        $Request.workflow_commit -cne $env:GITHUB_SHA -or $Request.run -cne $env:GITHUB_RUN_ID -or
        $Request.attempt -cne $env:GITHUB_RUN_ATTEMPT -or $Request.plan_sha256 -cne $PlanSha256 -or
        $Request.work -cne $Work -or @($Request.names).Count -ne 29 -or
        (($Request.programs | ConvertTo-Json -Compress) -cne ($programs | ConvertTo-Json -Compress))) {
        throw 'Only this exact run, plan and program set may be cleaned up.'
    }
    $prefixPattern = '^resonance-canonical-hymt-' + [regex]::Escape($env:GITHUB_RUN_ID) + '-' +
        [regex]::Escape($env:GITHUB_RUN_ATTEMPT) + '-[0-9a-f]{32}$'
    if ($Request.prefix -cnotmatch $prefixPattern) { throw 'The owned rule prefix belongs to another run.' }
    for ($index = 0; $index -lt 29; $index++) {
        if ($Request.names[$index] -cne ($Request.prefix + '-' + $index.ToString('D2'))) {
            throw 'The ordered owned rule identity changed.'
        }
    }
    $profiles = @($Request.original_persistent_profiles)
    if ($profiles.Count -ne 3 -or (($profiles | ForEach-Object { $_.name }) -join ',') -cne 'Domain,Private,Public' -or
        @($profiles | Where-Object { $_.enabled -cnotin @('True','False','NotConfigured') }).Count -ne 0) {
        throw 'The original persistent profile record is invalid.'
    }
}
function Remove-OnlyOwnedRules($Request) {
    Assert-OwnedRequest $Request
    for ($index = 0; $index -lt 29; $index++) {
        $name = $Request.names[$index]
        foreach ($store in @('ActiveStore','PersistentStore')) {
            $rows = @(Get-NetFirewallRule -PolicyStore $store -Name $name -ErrorAction SilentlyContinue)
            if ($rows.Count -gt 1) { throw 'An owned rule identity became ambiguous.' }
            foreach ($rule in $rows) {
                $app = $rule | Get-NetFirewallApplicationFilter -ErrorAction Stop
                $address = $rule | Get-NetFirewallAddressFilter -ErrorAction Stop
                $port = $rule | Get-NetFirewallPortFilter -ErrorAction Stop
                if ($rule.Group -cne $Request.prefix -or $rule.Direction -ne 'Outbound' -or $rule.Action -ne 'Block' -or
                    [string]$rule.Profile -cne 'Any' -or $app.Program -ne $programs[$index] -or
                    @($address.LocalAddress).Count -ne 1 -or [string]$address.LocalAddress -cne 'Any' -or
                    [string]$port.Protocol -cne 'Any' -or [string]$port.LocalPort -cne 'Any' -or
                    [string]$port.RemotePort -cne 'Any' -or
                    @(Compare-Object ($remote | Sort-Object) (@($address.RemoteAddress) | Sort-Object)).Count -ne 0) {
                    throw 'A current rule no longer matches the exact owned scope; refuse removal.'
                }
            }
        }
        if (@(Get-NetFirewallRule -PolicyStore PersistentStore -Name $name -ErrorAction SilentlyContinue).Count -ne 0) {
            Remove-NetFirewallRule -PolicyStore PersistentStore -Name $name -ErrorAction Stop
        }
        foreach ($store in @('ActiveStore','PersistentStore')) {
            if (@(Get-NetFirewallRule -PolicyStore $store -Name $name -ErrorAction SilentlyContinue).Count -ne 0) {
                throw 'The exact owned rule remains in a firewall store.'
            }
        }
    }
    $finalProfiles = @(Read-PersistentProfiles)
    if (($Request.original_persistent_profiles | ConvertTo-Json -Depth 5 -Compress) -cne
        ($finalProfiles | ConvertTo-Json -Depth 5 -Compress)) {
        throw 'The original persistent profile states were not preserved.'
    }
    return $finalProfiles
}
if ($RestoreOnly) {
    if (-not (Test-Path -LiteralPath $requestPath)) {
        Write-Output 'NOT_STARTED: no owned firewall request exists.'
        exit 0
    }
    $request = Read-BoundedJson $requestPath
    $profiles = @(Remove-OnlyOwnedRules $request)
    @{ schema='resonance.canonical-hymt-firewall-cleanup/1'; status='PASS'; restore_only=$true
       plan_sha256=$PlanSha256; owned_rule_names=$request.names
       original_persistent_profiles=$request.original_persistent_profiles; final_persistent_profiles=$profiles
       profiles_modified_by_probe=$false } | ConvertTo-Json -Depth 10 |
        Set-Content -LiteralPath (Join-Path $Evidence 'firewall-always-cleanup.json') -Encoding utf8NoBOM
    exit 0
}
if (Test-Path -LiteralPath $requestPath) { throw 'A firewall request from an earlier invocation already exists.' }
$prefix = 'resonance-canonical-hymt-' + $env:GITHUB_RUN_ID + '-' + $env:GITHUB_RUN_ATTEMPT + '-' + [guid]::NewGuid().ToString('N')
$names = @(0..28 | ForEach-Object { $prefix + '-' + $_.ToString('D2') })
$before = $null
$after = $null
$primary = $null
$originalProfiles = $null
$finalProfiles = $null
$request = $null
$socketProof = @()
$cleanupErrors = [System.Collections.Generic.List[string]]::new()
try {
    $originalProfiles = @(Read-PersistentProfiles)
    $request = @{ schema='resonance.canonical-hymt-owned-firewall/1'; source_commit=$SourceCommit; source_tree=$SourceTree
        workflow_commit=$env:GITHUB_SHA; run=$env:GITHUB_RUN_ID; attempt=$env:GITHUB_RUN_ATTEMPT
        plan_sha256=$PlanSha256; work=$Work; prefix=$prefix; names=$names; programs=$programs
        original_persistent_profiles=$originalProfiles }
    Assert-OwnedRequest $request
    $request | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $requestPath -Encoding utf8NoBOM
    for ($index = 0; $index -lt 29; $index++) {
        New-NetFirewallRule -Name $names[$index] -DisplayName $names[$index] -Group $prefix -Direction Outbound -Program $programs[$index] -RemoteAddress $remote -Action Block -Profile Any -Enabled True -ErrorAction Stop | Out-Null
    }
    $before = Get-RequiredPackagePolicy -Programs $programs -RuleNames $names -RemoteAddresses $remote
    @{ schema='resonance.canonical-hymt-workstation-egress/1'; status='ENFORCED_BEFORE'
       source_commit=$SourceCommit; source_tree=$SourceTree; plan_sha256=$PlanSha256; observed=$before
       original_persistent_profiles=$originalProfiles; profiles_modified_by_probe=$false } |
       ConvertTo-Json -Depth 12 | Set-Content -LiteralPath (Join-Path $Evidence 'firewall-before.json') -Encoding utf8NoBOM
    $env:HYMT_OFFLINE_ENFORCED = $PlanSha256
    & python -I -B -X utf8 $Controller execute --product $Product --work $Work --plan-sha256 $PlanSha256 2>&1 |
        Tee-Object (Join-Path $Evidence 'workstation-controller.txt')
    if ($LASTEXITCODE -ne 0) { throw 'The actual installed workstation failed; retain its primary raw evidence.' }
    $result = Read-BoundedJson (Join-Path $Evidence 'acceptance.json') 8388608
    if ($result.status -cne 'PASS' -or $result.application_commit -cne $SourceCommit -or
        $result.application_tree -cne $SourceTree -or $result.source_after_equal -ne $true -or
        $result.bundle_after_equal -ne $true -or $result.original_inputs_after_equal -ne $true -or
        $result.installed_python_files -ne 474) {
        throw 'An actual source/installation/input identity predicate is missing.'
    }
    $socketProof = @($result.external_sockets)
    if ($socketProof.Count -ne 2 -or (($socketProof | ForEach-Object { $_.role } | Sort-Object) -join ',') -cne 'bootstrap,installed') {
        throw 'Both actual bound bootstrap and installed external socket observations are required.'
    }
    foreach ($row in $socketProof) {
        $expected = $(if ($row.role -ceq 'bootstrap') { Join-Path $Work 'bundle/runtime/python.exe' }
                     else { Join-Path $Work 'bundle/.venv/Scripts/python.exe' })
        if ($row.program -ne $expected -or $row.observation.external_socket -cne 'DENIED' -or $row.observation.winerror -ne 10013) {
            throw 'The exact program did not observe Windows access denied.'
        }
    }
} catch {
    $primary = $_
} finally {
    Remove-Item Env:HYMT_OFFLINE_ENFORCED -ErrorAction SilentlyContinue
    try {
        $after = Get-RequiredPackagePolicy -Programs $programs -RuleNames $names -RemoteAddresses $remote
        if (($before | ConvertTo-Json -Depth 12 -Compress) -cne ($after | ConvertTo-Json -Depth 12 -Compress)) {
            throw 'The exact active policy changed during the installed phase.'
        }
    } catch { $cleanupErrors.Add('Post-execution policy: ' + $_.Exception.Message) }
    if ($null -ne $request) {
        try { $finalProfiles = @(Remove-OnlyOwnedRules $request) }
        catch { $cleanupErrors.Add('Owned-only cleanup: ' + $_.Exception.Message) }
    }
    try {
        @{ schema='resonance.canonical-hymt-workstation-egress/1'; source_commit=$SourceCommit; source_tree=$SourceTree
           status=$(if ($null -eq $primary -and $cleanupErrors.Count -eq 0) { 'ENFORCED_BEFORE_AND_AFTER' } else { 'FAIL' })
           plan_sha256=$PlanSha256; before=$before; after=$after; external_sockets=$socketProof
           original_persistent_profiles=$originalProfiles; final_persistent_profiles=$finalProfiles
           profiles_modified_by_probe=$false; primary_error=$(if ($null -eq $primary) { $null } else { [string]$primary })
           cleanup_errors=@($cleanupErrors) } | ConvertTo-Json -Depth 12 |
            Set-Content -LiteralPath (Join-Path $Evidence 'firewall-final.json') -Encoding utf8NoBOM
        @{ schema='resonance.canonical-hymt-firewall-cleanup/1'
           status=$(if ($cleanupErrors.Count -eq 0) { 'PASS' } else { 'FAIL' })
           owned_rule_names=$names; errors=@($cleanupErrors); original_persistent_profiles=$originalProfiles
           final_persistent_profiles=$finalProfiles; profiles_modified_by_probe=$false } | ConvertTo-Json -Depth 10 |
            Set-Content -LiteralPath (Join-Path $Evidence 'firewall-cleanup.json') -Encoding utf8NoBOM
    } catch { $cleanupErrors.Add('Policy receipt: ' + $_.Exception.Message) }
}
if ($null -ne $primary) { throw $primary }
if ($cleanupErrors.Count -ne 0) { throw ('Required policy observation or cleanup failed: ' + ($cleanupErrors -join '; ')) }
