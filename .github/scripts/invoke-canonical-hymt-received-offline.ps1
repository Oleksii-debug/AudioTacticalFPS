param(
    [Parameter(Mandatory=$true)][string]$Product,
    [Parameter(Mandatory=$true)][string]$Work,
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{64}$')][string]$PlanSha256,
    [Parameter(Mandatory=$true)][string]$Controller,
    [switch]$RestoreOnly
)
$ErrorActionPreference = 'Stop'
$SourceCommit = '14003785610c18b625a24cdd12f6ce65115f8159'
$SourceTree = 'bb836a361fb1afee0854ca05186c9cfb8a31fb56'
$ReceiverBlob = 'a630beaca662425033a67902b4347205682a30ba'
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

function Get-ReceivedProgramBinding($Plan) {
    $core = $Plan.received_core
    if ($core -isnot [System.Collections.IDictionary] -or $core.Count -ne 4 -or
        @('work','plan_sha256','proofs','receiver_blob' | Where-Object { -not $core.Contains($_) }).Count -ne 0 -or
        $core.receiver_blob -cne $ReceiverBlob -or $core.plan_sha256 -cnotmatch '^[0-9a-f]{64}$' -or
        $core.work -isnot [string] -or -not [IO.Path]::IsPathRooted($core.work) -or
        $core.work -cne [IO.Path]::GetFullPath($core.work)) {
        throw 'The same exact public received-core authority is required.'
    }
    $coreWork = [IO.Path]::GetFullPath($core.work)
    $bundle = [IO.Path]::GetFullPath((Join-Path $coreWork 'received/Universal-Research-Library'))
    if ($Plan.bundle -cne $bundle -or $Plan.bundle_manifest_sha256 -cnotmatch '^[0-9a-f]{64}$' -or
        $Work -ieq $coreWork -or $Work.StartsWith($coreWork + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase) -or
        $coreWork.StartsWith($Work + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'The Hy-MT input area and exact received bundle must remain separate.'
    }
    $controllerPython = [IO.Path]::GetFullPath((@(Get-Command python -CommandType Application -ErrorAction Stop)[0]).Source)
    $expected = [System.Collections.Generic.List[string]]::new()
    foreach ($relative in @('runtime/python.exe','runtime/pythonw.exe','.venv/Scripts/python.exe','.venv/Scripts/pythonw.exe')) {
        $expected.Add([IO.Path]::GetFullPath((Join-Path $bundle $relative)))
    }
    $expected.Add($controllerPython)
    $expected.Add([IO.Path]::GetFullPath((Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe')))
    $expected.Add([IO.Path]::GetFullPath((Join-Path $env:SystemRoot 'SysWOW64/WindowsPowerShell/v1.0/powershell.exe')))
    if ($Plan.native_files -isnot [System.Collections.IDictionary] -or
        $Plan.native_files.Count -lt 22 -or $Plan.native_files.Count -gt 512) {
        throw 'The original bounded native archive inventory is required.'
    }
    $aliases = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    $executableCount = 0
    foreach ($name in $Plan.native_files.Keys) {
        if ($name -isnot [string] -or -not $name.StartsWith('native/', [StringComparison]::Ordinal) -or
            $name -match '[<>:"\\|?*\x00-\x1f]' -or $name.EndsWith('/') -or
            @($name.Split('/') | Where-Object { $_ -in @('','.','..') -or $_.EndsWith('.') -or $_.EndsWith(' ') }).Count -ne 0 -or
            -not $aliases.Add($name)) {
            throw 'A native executable path is not an exact ordinary archive name.'
        }
        $pin = $Plan.native_files[$name]
        if ($pin -isnot [System.Collections.IDictionary] -or $pin.Count -ne 2 -or
            -not $pin.Contains('bytes') -or -not $pin.Contains('sha256') -or
            (-not (($pin.bytes -is [int]) -or ($pin.bytes -is [long]))) -or
            $pin.bytes -le 0 -or $pin.bytes -gt 536870912 -or $pin.sha256 -cnotmatch '^[0-9a-f]{64}$') {
            throw 'An original native file identity differs from the admitted plan.'
        }
        if ($name.EndsWith('.exe', [StringComparison]::OrdinalIgnoreCase)) {
            $expected.Add([IO.Path]::GetFullPath((Join-Path (Join-Path $Work 'prepared') $name)))
            $executableCount++
        }
    }
    $programs = @($Plan.firewall_programs)
    if ($executableCount -ne 22 -or $expected.Count -ne 29 -or $programs.Count -ne 29 -or
        @($programs | Sort-Object -Unique).Count -ne 29) {
        throw 'The original four received interpreters plus native/control inventory must have 29 entries.'
    }
    foreach ($program in $programs) {
        if ($program -isnot [string] -or -not [IO.Path]::IsPathRooted($program) -or
            $program -cne [IO.Path]::GetFullPath($program) -or
            @($expected | Where-Object { $_ -ceq $program }).Count -ne 1) {
            throw 'A firewall program is outside the exact same-core or original native set.'
        }
    }
    return [pscustomobject]@{ bundle=$bundle; controller_python=$controllerPython
        receiver_work=$coreWork; core=$core; programs=$programs }
}
function Read-ReceivedCoreProof($Binding) {
    $names = @('native-core-plan.json','evidence/native-core.json','evidence/firewall-native-core-final.json')
    $proofs = $Binding.core.proofs
    if ($proofs -isnot [System.Collections.IDictionary] -or $proofs.Count -ne 3 -or
        @($names | Where-Object { -not $proofs.Contains($_) }).Count -ne 0) {
        throw 'All three exact original core proof identities are required.'
    }
    $records = @{}
    foreach ($name in $names) {
        $pin = $proofs[$name]
        if ($pin -isnot [System.Collections.IDictionary] -or $pin.Count -ne 2 -or
            -not $pin.Contains('bytes') -or -not $pin.Contains('sha256') -or
            (-not (($pin.bytes -is [int]) -or ($pin.bytes -is [long]))) -or
            $pin.bytes -le 0 -or $pin.bytes -gt 2097152 -or $pin.sha256 -cnotmatch '^[0-9a-f]{64}$') {
            throw 'A fixed original core proof bound is invalid.'
        }
        $path = Join-Path $Binding.receiver_work $name
        $records[$name] = Read-BoundedJson $path $pin.bytes $pin.sha256
        if ((Get-Item -LiteralPath $path -ErrorAction Stop).Length -ne $pin.bytes) {
            throw 'The original core proof length differs from the exact plan.'
        }
    }
    $corePlan = $records['native-core-plan.json']
    if ($proofs['native-core-plan.json'].sha256 -cne $Binding.core.plan_sha256 -or
        $corePlan.schema -cne 'resonance.canonical-core-receiver-plan/1' -or
        $corePlan.operation -cne 'native-core' -or $corePlan.application_commit -cne $SourceCommit -or
        $corePlan.application_tree -cne $SourceTree -or $corePlan.workflow_commit -cne $env:GITHUB_SHA -or
        $corePlan.run_id -cne $env:GITHUB_RUN_ID -or $corePlan.run_attempt -cne $env:GITHUB_RUN_ATTEMPT -or
        $corePlan.product -cne $Product -or $corePlan.work -cne $Binding.receiver_work -or
        $corePlan.bundle -cne $Binding.bundle -or $corePlan.bundle_manifest_sha256 -cne $plan.bundle_manifest_sha256 -or
        $corePlan.controller_python.path -cne $Binding.controller_python) {
        throw 'The original core plan belongs to another run, source, interpreter or installation.'
    }
    $native = $records['evidence/native-core.json']
    if ($native.schema -cne 'resonance.canonical-core-native/1' -or $native.status -cne 'PASS' -or
        $native.source_commit -cne $SourceCommit -or $native.source_tree -cne $SourceTree -or
        $native.plan_sha256 -cne $Binding.core.plan_sha256 -or
        $native.bundle_manifest_sha256 -cne $plan.bundle_manifest_sha256 -or
        $native.source_unchanged -isnot [bool] -or $native.source_unchanged -ne $true -or
        $native.complete_bundle_unchanged -isnot [bool] -or $native.complete_bundle_unchanged -ne $true -or
        $native.installed_identity_after.full_shipped_python_files -ne 480 -or
        $native.installed_identity_after.identity.python_files -ne 480 -or
        (($native.installed_identity_before | ConvertTo-Json -Depth 20 -Compress) -cne
         ($native.installed_identity_after | ConvertTo-Json -Depth 20 -Compress))) {
        throw 'The same received core lacks its complete installed-byte qualification.'
    }
    $policy = $records['evidence/firewall-native-core-final.json']
    if ($policy.schema -cne 'resonance.canonical-receiver.firewall/1' -or
        $policy.status -cne 'ENFORCED_BEFORE_AND_AFTER' -or $policy.operation -cne 'native-core' -or
        $policy.source_commit -cne $SourceCommit -or $policy.source_tree -cne $SourceTree -or
        $policy.plan_sha256 -cne $Binding.core.plan_sha256 -or
        $policy.controller_passed -isnot [bool] -or $policy.controller_passed -ne $true -or
        $null -ne $policy.primary_error -or @($policy.cleanup_errors).Count -ne 0 -or
        $policy.profiles_modified_by_probe -isnot [bool] -or $policy.profiles_modified_by_probe -ne $false -or
        @($policy.original_persistent_profiles).Count -ne 3 -or
        (($policy.original_persistent_profiles | ConvertTo-Json -Depth 5 -Compress) -cne
         ($policy.final_persistent_profiles | ConvertTo-Json -Depth 5 -Compress)) -or
        @($policy.removed_rule_names).Count -notin @(4,5)) {
        throw 'The original received-core firewall qualification and cleanup must have completed.'
    }
    return [ordered]@{ work=$Binding.receiver_work; bundle=$Binding.bundle
        plan_sha256=$Binding.core.plan_sha256; proofs=$proofs; receiver_blob=$ReceiverBlob }
}

$planPath = Join-Path $Work 'plan.json'
$plan = Read-BoundedJson $planPath 2097152 $PlanSha256
if ($plan.schema -cne 'resonance.received-core-hymt3-plan/1' -or
    $plan.application_commit -cne $SourceCommit -or $plan.application_tree -cne $SourceTree -or
    $plan.work -cne $Work -or $plan.product -cne $Product -or
    $plan.control.workflow_commit -cne $env:GITHUB_SHA) {
    throw 'The exact public preparation plan is not this product, control or owned work.'
}
$receivedBinding = Get-ReceivedProgramBinding $plan
$programs = @($receivedBinding.programs)
$controllerPython = $receivedBinding.controller_python
$receivedProof = $null
# Cleanup derives the original fixed program names without reopening payloads or requiring a completed child.
if (-not $RestoreOnly) { $receivedProof = Read-ReceivedCoreProof $receivedBinding }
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
       original_persistent_profiles=$originalProfiles; profiles_modified_by_probe=$false
       received_core=$receivedProof } |
       ConvertTo-Json -Depth 12 | Set-Content -LiteralPath (Join-Path $Evidence 'firewall-before.json') -Encoding utf8NoBOM
    $env:HYMT_OFFLINE_ENFORCED = $PlanSha256
    & $controllerPython -I -B -X utf8 $Controller execute --product $Product --work $Work --plan-sha256 $PlanSha256 2>&1 |
        Tee-Object (Join-Path $Evidence 'workstation-controller.txt')
    if ($LASTEXITCODE -ne 0) { throw 'The actual installed workstation failed; retain its primary raw evidence.' }
    $result = Read-BoundedJson (Join-Path $Evidence 'acceptance.json') 8388608
    if ($result.status -cne 'PASS' -or $result.application_commit -cne $SourceCommit -or
        $result.application_tree -cne $SourceTree -or $result.source_after_equal -ne $true -or
        $result.bundle_after_equal -ne $true -or $result.original_inputs_after_equal -ne $true -or
        $result.installed_python_files -ne 480 -or $result.additional_installations -ne 0 -or
        $result.received_installed_after_equal -ne $true -or
        $result.bundle_manifest_sha256 -cne $plan.bundle_manifest_sha256 -or
        (($result.received_core | ConvertTo-Json -Depth 12 -Compress) -cne
         ($plan.received_core | ConvertTo-Json -Depth 12 -Compress))) {
        throw 'An actual source/installation/input identity predicate is missing.'
    }
    $socketProof = @($result.external_sockets)
    if ($socketProof.Count -ne 2 -or (($socketProof | ForEach-Object { $_.role } | Sort-Object) -join ',') -cne 'bootstrap,installed') {
        throw 'Both actual bound bootstrap and installed external socket observations are required.'
    }
    foreach ($row in $socketProof) {
        $expected = $(if ($row.role -ceq 'bootstrap') { Join-Path $receivedBinding.bundle 'runtime/python.exe' }
                     else { Join-Path $receivedBinding.bundle '.venv/Scripts/python.exe' })
        if ($row.program -ne $expected -or $row.observation.external_socket -cne 'DENIED' -or $row.observation.winerror -ne 10013) {
            throw 'The exact program did not observe Windows access denied.'
        }
    }
} catch {
    $primary = $_
} finally {
    Remove-Item Env:HYMT_OFFLINE_ENFORCED -ErrorAction SilentlyContinue
    try { $null = Read-ReceivedCoreProof $receivedBinding }
    catch { $cleanupErrors.Add('Original received-core proof readback: ' + $_.Exception.Message) }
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
           received_core=$receivedProof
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
