param(
    [Parameter(Mandatory=$true)][ValidateSet('Native','AdmitServer','RestoreOnly')][string]$Phase,
    [Parameter(Mandatory=$true)][string]$Bundle,
    [Parameter(Mandatory=$true)][string]$Product,
    [Parameter(Mandatory=$true)][string]$Work,
    [string]$Plan,
    [ValidatePattern('^[0-9a-f]{64}$')][string]$PlanSha256,
    [string]$Request,
    [ValidatePattern('^[0-9a-f]{64}$')][string]$RequestSha256,
    [string]$Response,
    [string]$PolicyPrefix
)
$ErrorActionPreference = 'Stop'
$SourceCommit = '14003785610c18b625a24cdd12f6ce65115f8159'
$SourceTree = 'bb836a361fb1afee0854ca05186c9cfb8a31fb56'
$ServerBytes = 5690880
$ServerSha256 = '9691cccc62823a54330bae6564d3ad6a8df20d8cfe0361f49f8a56921ae77699'
$QwenLockSha256 = 'de3bdfb9c60d8e05f356960ac5e62ae6e0ab0b81fe78c86d2b0de1efebd4ba0e'
$remote = @('0.0.0.0-126.255.255.255', '128.0.0.0-255.255.255.255',
    '::2-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff')
$heldFiles = [System.Collections.Generic.List[object]]::new()
function Assert-Ordinary([string]$Path, [bool]$Directory = $false) {
    if ([string]::IsNullOrEmpty($Path) -or -not [IO.Path]::IsPathRooted($Path)) { throw 'An absolute owned path is required.' }
    $full = [IO.Path]::GetFullPath($Path)
    if ($Path -ine $full) { throw 'A canonical absolute path spelling is required.' }
    $item = Get-Item -LiteralPath $full -Force -ErrorAction Stop
    if ([bool]$item.PSIsContainer -ne $Directory -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'The exact ordinary file or directory is required.'
    }
    $parent = $(if ($Directory) { $item.Parent } else { $item.Directory })
    while ($null -ne $parent) {
        if (-not $parent.Exists -or ($parent.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'An owned path contains a missing or reparse parent.'
        }
        $parent = $parent.Parent
    }
    return $item
}
function Hash-Bytes([byte[]]$Raw) {
    $hash = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($hash.ComputeHash($Raw)).Replace('-', '').ToLowerInvariant() }
    finally { $hash.Dispose() }
}
function Read-HeldBytes($Held) {
    $Held.stream.Position = 0
    if ($Held.stream.Length -ne $Held.bytes) { throw 'The original held file length changed.' }
    $raw = [byte[]]::new([int]$Held.bytes)
    $offset = 0
    while ($offset -lt $raw.Length) {
        $count = $Held.stream.Read($raw, $offset, $raw.Length - $offset)
        if ($count -le 0) { throw 'The original held bytes ended prematurely.' }
        $offset += $count
    }
    if ($Held.stream.ReadByte() -ne -1 -or $Held.stream.Length -ne $Held.bytes) { throw 'The held file grew.' }
    $after = Assert-Ordinary $Held.path
    if ($after.Length -ne $Held.bytes -or $after.CreationTimeUtc.Ticks -ne $Held.created -or
        $after.LastWriteTimeUtc.Ticks -ne $Held.modified) { throw 'The original held path identity changed.' }
    if ((Hash-Bytes $raw) -cne $Held.sha256) { throw 'The same held file bytes changed.' }
    return ,$raw
}
function Open-Held([string]$Path, [long]$Maximum, [string]$ExpectedSha256, [long]$ExpectedBytes = -1) {
    if ($ExpectedSha256 -cnotmatch '^[0-9a-f]{64}$') { throw 'An independently bound exact digest is required.' }
    $item = Assert-Ordinary $Path
    if ($item.Length -gt $Maximum -or $item.Length -lt 0 -or
        ($ExpectedBytes -ge 0 -and $item.Length -ne $ExpectedBytes)) { throw 'The exact bounded file length differs.' }
    $stream = [IO.FileStream]::new($item.FullName, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read, 1, [IO.FileOptions]::SequentialScan)
    $held = [pscustomobject]@{ path=$item.FullName; bytes=$item.Length; sha256=$ExpectedSha256
        created=$item.CreationTimeUtc.Ticks; modified=$item.LastWriteTimeUtc.Ticks; stream=$stream }
    try { $raw = Read-HeldBytes $held }
    catch { $stream.Dispose(); throw }
    $heldFiles.Add($held)
    return [pscustomobject]@{ held=$held; raw=$raw }
}
function Read-HeldStream($Held) {
    if ($Held.stream -isnot [IO.FileStream] -or -not $Held.stream.CanRead -or
        -not $Held.stream.CanSeek -or $Held.stream.CanWrite -or
        (-not (($Held.bytes -is [int]) -or ($Held.bytes -is [long]))) -or
        $Held.bytes -le 0 -or $Held.bytes -gt 232610304 -or
        $Held.sha256 -cnotmatch '^[0-9a-f]{64}$') {
        throw 'The fixed native executable stream bound differs.'
    }
    $before = Assert-Ordinary $Held.path
    if ($before.Length -ne $Held.bytes -or $before.CreationTimeUtc.Ticks -ne $Held.created -or
        $before.LastWriteTimeUtc.Ticks -ne $Held.modified -or $Held.stream.Length -ne $Held.bytes) {
        throw 'The original executable identity changed before hashing.'
    }
    $Held.stream.Position = 0
    $buffer = [byte[]]::new(1048576)
    $hash = [Security.Cryptography.SHA256]::Create()
    $primaryError = $null
    try {
        [long]$total = 0
        while ($total -lt $Held.bytes) {
            $wanted = [int][Math]::Min([long]$buffer.Length, [long]($Held.bytes - $total))
            $count = $Held.stream.Read($buffer, 0, $wanted)
            if ($count -le 0) { throw 'The original executable stream ended prematurely.' }
            $null = $hash.TransformBlock($buffer, 0, $count, $buffer, 0)
            $total += $count
        }
        if ($Held.stream.ReadByte() -ne -1 -or $Held.stream.Length -ne $Held.bytes) {
            throw 'The original executable stream grew.'
        }
        $null = $hash.TransformFinalBlock([byte[]]::new(0), 0, 0)
        $actual = [BitConverter]::ToString($hash.Hash).Replace('-', '').ToLowerInvariant()
        if ($actual -cne $Held.sha256) { throw 'The same held executable bytes changed.' }
        $after = Assert-Ordinary $Held.path
        if ($after.Length -ne $Held.bytes -or $after.CreationTimeUtc.Ticks -ne $Held.created -or
            $after.LastWriteTimeUtc.Ticks -ne $Held.modified) {
            throw 'The original executable path identity changed after hashing.'
        }
    } catch { $primaryError = $_ }
    finally {
        try { $hash.Dispose() }
        catch {
            if ($null -eq $primaryError) { $primaryError = $_ }
            else { $primaryError.Exception.Data['ExecutableHashDispose'] = $_.Exception.Message }
        }
        try { $Held.stream.Position = 0 }
        catch {
            if ($null -eq $primaryError) { $primaryError = $_ }
            else { $primaryError.Exception.Data['ExecutableStreamReset'] = $_.Exception.Message }
        }
    }
    if ($null -ne $primaryError) { throw $primaryError }
}
function Open-HeldStream([string]$Path, [long]$ExpectedBytes, [string]$ExpectedSha256) {
    if ($ExpectedBytes -le 0 -or $ExpectedBytes -gt 232610304 -or
        $ExpectedSha256 -cnotmatch '^[0-9a-f]{64}$') {
        throw 'An independently fixed bounded executable identity is required.'
    }
    $item = Assert-Ordinary $Path
    if ($item.Length -ne $ExpectedBytes) { throw 'The fixed executable length differs.' }
    $stream = [IO.FileStream]::new($item.FullName, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read, 1, [IO.FileOptions]::SequentialScan)
    $held = [pscustomobject]@{ path=$item.FullName; bytes=$ExpectedBytes; sha256=$ExpectedSha256
        created=$item.CreationTimeUtc.Ticks; modified=$item.LastWriteTimeUtc.Ticks
        stream=$stream; stream_only=$true }
    try { Read-HeldStream $held }
    catch {
        $openError = $_
        try { $stream.Dispose() }
        catch { $openError.Exception.Data['ExecutableOpenClose'] = $_.Exception.Message }
        throw $openError
    }
    $heldFiles.Add($held)
    return $held
}
function Decode-Json([byte[]]$Raw) {
    return ([Text.UTF8Encoding]::new($false, $true).GetString($Raw) | ConvertFrom-Json)
}
function Write-NewJson([string]$Path, $Value) {
    $parent = Assert-Ordinary (Split-Path -Parent $Path) $true
    $raw = [Text.UTF8Encoding]::new($false, $true).GetBytes(($Value | ConvertTo-Json -Depth 20) + [Environment]::NewLine)
    if ($raw.Length -gt 2097152) { throw 'An owned policy record exceeds its fixed byte bound.' }
    $stream = [IO.FileStream]::new($Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::Read)
    try { $stream.Write($raw, 0, $raw.Length); $stream.Flush($true) }
    finally { $stream.Dispose() }
    return [pscustomobject]@{ path=[IO.Path]::GetFullPath($Path); bytes=$raw.Length; sha256=(Hash-Bytes $raw) }
}
function Read-ObservedJson([string]$Path, [long]$Maximum = 2097152) {
    $item = Assert-Ordinary $Path
    if ($item.Length -gt $Maximum -or $item.Length -lt 0) { throw 'An observed policy record is too large.' }
    $stream = [IO.FileStream]::new($item.FullName, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read, 1, [IO.FileOptions]::SequentialScan)
    try {
        $raw = [byte[]]::new([int]$item.Length); $offset = 0
        while ($offset -lt $raw.Length) {
            $count = $stream.Read($raw, $offset, $raw.Length - $offset)
            if ($count -le 0) { throw 'The original policy record ended prematurely.' }
            $offset += $count
        }
        if ($stream.ReadByte() -ne -1 -or $stream.Length -ne $raw.Length) { throw 'The original policy length changed.' }
        $after = Assert-Ordinary $Path
        if ($after.Length -ne $item.Length -or $after.CreationTimeUtc.Ticks -ne $item.CreationTimeUtc.Ticks -or
            $after.LastWriteTimeUtc.Ticks -ne $item.LastWriteTimeUtc.Ticks) { throw 'The original policy path changed.' }
        return Decode-Json $raw
    } finally { $stream.Dispose() }
}
function Assert-Fields($Value, [string[]]$Expected) {
    $actual = @($Value.PSObject.Properties | ForEach-Object { $_.Name })
    if (@(Compare-Object -CaseSensitive ($actual | Sort-Object) ($Expected | Sort-Object)).Count -ne 0) {
        throw 'The fixed source-bound record fields differ.'
    }
}
function Normalize-Policy($Value) {
    return ([ordered]@{
        firewall_service=[string]$Value.firewall_service
        active_profiles=@($Value.active_profiles | Sort-Object { [string]$_.name } | ForEach-Object {
            [ordered]@{ name=[string]$_.name; enabled=[string]$_.enabled } })
        programs=@($Value.programs | Sort-Object { [string]$_.name } | ForEach-Object { [ordered]@{
            name=[string]$_.name; program=[string]$_.program; enabled=[string]$_.enabled
            direction=[string]$_.direction; action=[string]$_.action; profile=[string]$_.profile
            remote_address=@($_.remote_address | Sort-Object); local_address=@($_.local_address | Sort-Object)
            protocol=[string]$_.protocol; local_port=@($_.local_port | Sort-Object)
            remote_port=@($_.remote_port | Sort-Object) } })
    } | ConvertTo-Json -Depth 16 -Compress)
}
function Assert-ChildLineage([int]$QualifierPid, [int]$OuterPid, [string[]]$ExpectedImages, [string]$OuterCreated) {
    $selfRow = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $PID) -ErrorAction Stop
    if ([int]$selfRow.ParentProcessId -ne $QualifierPid) { throw 'AdmitServer was not called by the actual qualifier child.' }
    $current = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $QualifierPid) -ErrorAction Stop
    if ($null -eq $current -or @($ExpectedImages | Where-Object { $_ -ieq $current.ExecutablePath }).Count -ne 1) { throw 'The live qualifier is not one of the two exact console images of the installed runtime.' }
    $qualifierImage = [string]$current.ExecutablePath
    $qualifierCreated = $current.CreationDate.ToUniversalTime().ToString('o')
    $seen = @{}; $childCreated = $current.CreationDate
    for ($index = 0; $index -lt 16; $index++) {
        $id = [int]$current.ProcessId
        if ($seen.ContainsKey($id)) { throw 'The live process ancestry is cyclic.' }
        $seen[$id] = $true
        if ($id -eq $OuterPid) {
            if ($current.CreationDate.ToUniversalTime().ToString('o') -cne $OuterCreated) { throw 'The outer policy process identity was replaced.' }
            return [ordered]@{ qualifier_pid=$QualifierPid; qualifier_image=$qualifierImage; qualifier_created=$qualifierCreated
                direct_parent_confirmed=$true; outer_pid=$OuterPid; outer_created=$OuterCreated; observed_ancestry_hops=$index }
        }
        $parentId = [int]$current.ParentProcessId
        if ($parentId -le 0) { break }
        $current = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $parentId) -ErrorAction Stop
        if ($null -eq $current -or $current.CreationDate -gt $childCreated) { throw 'The original parent process is absent or replaced.' }
        $childCreated = $current.CreationDate
    }
    throw 'The qualifier is outside the retained outer policy process ancestry.'
}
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



function Assert-FileDeclaration($Declaration, [string]$ExpectedPath, [long]$Maximum) {
    Assert-Fields $Declaration @('path','bytes','sha256')
    if ($Declaration.path -ine $ExpectedPath -or
        -not (($Declaration.bytes -is [int]) -or ($Declaration.bytes -is [long])) -or
        $Declaration.bytes -le 0 -or $Declaration.bytes -gt $Maximum -or
        $Declaration.sha256 -cnotmatch '^[0-9a-f]{64}$') {
        throw 'An exact reviewed source, executable or policy declaration differs.'
    }
    return Open-Held $Declaration.path $Maximum $Declaration.sha256 $Declaration.bytes
}
function Prefix-Pattern {
    return ('^resonance-canonical-receiver-' + [regex]::Escape($env:GITHUB_RUN_ID) + '-' +
        [regex]::Escape($env:GITHUB_RUN_ATTEMPT) + '-[0-9a-f]{32}$')
}
function Assert-Phase($Record) {
    if ($Record.schema -cne 'resonance.canonical-receiver.firewall-phase/1' -or
        $Record.operation -cne $binding.operation -or
        $Record.source_commit -cne $SourceCommit -or $Record.source_tree -cne $SourceTree -or
        $Record.workflow_commit -cne $env:GITHUB_SHA -or $Record.run_id -cne $env:GITHUB_RUN_ID -or
        $Record.run_attempt -cne $env:GITHUB_RUN_ATTEMPT -or
        $Record.work -ine $outerWork -or $Record.bundle -ine $Bundle -or
        $Record.plan_path -ine $Plan -or $Record.plan_sha256 -cne $PlanSha256 -or
        $Record.policy_sha256 -cne $binding.policy.sha256 -or $Record.prefix -cnotmatch (Prefix-Pattern) -or
        -not (($Record.owner_pid -is [int]) -or ($Record.owner_pid -is [long])) -or
        $Record.owner_pid -le 0 -or @($Record.programs).Count -ne $programs.Count) {
        throw 'The original policy phase belongs to another source, run, plan or owned process.'
    }
    if (($Record.programs | ConvertTo-Json -Compress) -cne ($programs | ConvertTo-Json -Compress)) {
        throw 'The exact derived program set changed.'
    }
    for ($index = 0; $index -lt $programs.Count; $index++) {
        if ($Record.names[$index] -cne ($Record.prefix + '-fixed-' + $index)) {
            throw 'The ordered owned rule identity differs.'
        }
    }
    if (@($Record.names).Count -ne $programs.Count -or
        $Record.server_rule_name -cne ($Record.prefix + '-qwen-server')) { throw 'The reserved owned rule names differ.' }
    $profiles = @($Record.original_persistent_profiles)
    if ($profiles.Count -ne 3 -or (($profiles | ForEach-Object { $_.name }) -join ',') -cne 'Domain,Private,Public' -or
        @($profiles | Where-Object { $_.enabled -cnotin @('True','False','NotConfigured') }).Count -ne 0) {
        throw 'The original persistent profile baseline is invalid.'
    }
}
function Assert-ServerIntent($Value, $Outer) {
    if ($binding.operation -cne 'qwen-selected-fields' -or
        $Value.schema -cne 'resonance.canonical-receiver.server-intent/1' -or
        $Value.source_commit -cne $SourceCommit -or $Value.source_tree -cne $SourceTree -or
        $Value.plan_sha256 -cne $PlanSha256 -or $Value.policy_prefix -cne $Outer.prefix -or
        $Value.rule_name -cne $Outer.server_rule_name -or
        $Value.program_sha256 -cne $ServerSha256 -or $Value.program_bytes -ne $ServerBytes -or
        $Value.original_lock_sha256 -cne $QwenLockSha256 -or
        $Value.request_sha256 -cnotmatch '^[0-9a-f]{64}$') {
        throw 'The dynamic rule intent differs from the one original Qwen image.'
    }
    $relative = [IO.Path]::GetFullPath([string]$Value.program).Substring($temporaryRoot.Length + 1)
    if (-not ([string]$Value.program).StartsWith($temporaryRoot + '\', [StringComparison]::OrdinalIgnoreCase) -or
        $relative -cnotmatch '^resonance-qwen-owned-[a-z0-9_]{8}\\native\\llama-server\.exe$') {
        throw 'The dynamic native image escaped the exact fresh Qwen TEMP subtree.'
    }
}
function Remove-OwnedPolicy($Outer) {
    Assert-Phase $Outer
    $removePrograms = @($programs); $removeNames = @($Outer.names)
    if ($binding.operation -ceq 'qwen-selected-fields' -and (Test-Path -LiteralPath $serverIntentPath)) {
        $intent = Read-ObservedJson $serverIntentPath 131072
        Assert-ServerIntent $intent $Outer
        $removePrograms += [string]$intent.program
        $removeNames += [string]$Outer.server_rule_name
    } else {
        foreach ($store in @('ActiveStore','PersistentStore')) {
            if (@(Get-NetFirewallRule -PolicyStore $store -Name $Outer.server_rule_name -ErrorAction SilentlyContinue).Count -ne 0) {
                throw 'A reserved native rule exists without this original owned admission intent.'
            }
        }
    }
    for ($index = 0; $index -lt $removeNames.Count; $index++) {
        $name = $removeNames[$index]
        foreach ($store in @('ActiveStore','PersistentStore')) {
            $rows = @(Get-NetFirewallRule -PolicyStore $store -Name $name -ErrorAction SilentlyContinue)
            if ($rows.Count -gt 1) { throw 'An owned firewall identity became ambiguous.' }
            foreach ($rule in $rows) {
                $app = $rule | Get-NetFirewallApplicationFilter -ErrorAction Stop
                $address = $rule | Get-NetFirewallAddressFilter -ErrorAction Stop
                $ports = $rule | Get-NetFirewallPortFilter -ErrorAction Stop
                if ($rule.Group -cne $Outer.prefix -or $rule.Direction -ne 'Outbound' -or $rule.Action -ne 'Block' -or
                    [string]$rule.Profile -cne 'Any' -or $app.Program -ine $removePrograms[$index] -or
                    @($address.LocalAddress).Count -ne 1 -or [string]$address.LocalAddress -cne 'Any' -or
                    [string]$ports.Protocol -cne 'Any' -or [string]$ports.LocalPort -cne 'Any' -or [string]$ports.RemotePort -cne 'Any' -or
                    @(Compare-Object ($remote | Sort-Object) (@($address.RemoteAddress) | Sort-Object)).Count -ne 0) {
                    throw 'A current rule no longer has exactly the admitted owned scope; refuse removal.'
                }
            }
        }
        if (@(Get-NetFirewallRule -PolicyStore PersistentStore -Name $name -ErrorAction SilentlyContinue).Count -ne 0) {
            Remove-NetFirewallRule -PolicyStore PersistentStore -Name $name -ErrorAction Stop
        }
        foreach ($store in @('ActiveStore','PersistentStore')) {
            if (@(Get-NetFirewallRule -PolicyStore $store -Name $name -ErrorAction SilentlyContinue).Count -ne 0) {
                throw 'An exact owned rule remains after removal.'
            }
        }
    }
    $profiles = @(Read-PersistentProfiles)
    if (($profiles | ConvertTo-Json -Compress) -cne
        ($Outer.original_persistent_profiles | ConvertTo-Json -Compress)) {
        throw 'The original persistent firewall profile states changed.'
    }
    return [pscustomobject]@{ profiles=$profiles; removed_rule_names=$removeNames }
}
function Assert-Denial($Value) {
    if ($Value.external_socket -cne 'DENIED' -or
        -not (($Value.winerror -is [int]) -or ($Value.winerror -is [long])) -or $Value.winerror -ne 10013) {
        throw 'The actual admitted interpreter did not observe Windows access denied.'
    }
}

$primary = $null
$cleanupErrors = [System.Collections.Generic.List[string]]::new()
$owned = $null
$before = $null
$after = $null
$nativeAfter = $null
$finalProfiles = $null
$removedNames = @()
$controllerPassed = $false
$pendingPath = $null
$pendingValue = $null
$outerWork = $null
$binding = $null
$programs = @()
$temporaryRoot = $null
$serverIntentPath = $null
$oldTemp = $env:TEMP
$oldTmp = $env:TMP
$tempChanged = $false
try {
    $Product = (Assert-Ordinary $Product $true).FullName
    $Bundle = (Assert-Ordinary $Bundle $true).FullName
    $Work = (Assert-Ordinary $Work $true).FullName
    $controlRoot = (Assert-Ordinary ([IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../..'))) $true).FullName
    $policyPath = (Assert-Ordinary $PSCommandPath).FullName
    $head = & git --no-replace-objects -C $Product rev-parse HEAD
    if ($LASTEXITCODE -ne 0 -or $head -cne $SourceCommit) { throw 'The exact product source differs.' }
    $tree = & git --no-replace-objects -C $Product rev-parse 'HEAD^{tree}'
    if ($LASTEXITCODE -ne 0 -or $tree -cne $SourceTree) { throw 'The exact product tree differs.' }
    $controlHead = & git --no-replace-objects -C $controlRoot rev-parse HEAD
    if ($LASTEXITCODE -ne 0 -or $controlHead -cne $env:GITHUB_SHA) { throw 'The diagnostic source is not the current fixed run.' }
    $requestValue = $null
    $admittedBefore = $null
    if ($Phase -ceq 'AdmitServer') {
        if ($RequestSha256 -cnotmatch '^[0-9a-f]{64}$' -or $PolicyPrefix -cnotmatch (Prefix-Pattern)) {
            throw 'The original bounded request and current owned policy prefix are required.'
        }
        $requestRead = Open-Held $Request 131072 $RequestSha256
        $requestValue = Decode-Json $requestRead.raw
        Assert-Fields $requestValue @('schema','program','size','sha256','native_root','temporary_root',
            'original_lock_sha256','qualifier_pid','policy_prefix','outer_phase_record','outer_phase_sha256')
        if ($requestValue.schema -cne 'resonance.qwen-selected.native-rule-request/1' -or
            $requestValue.policy_prefix -cne $PolicyPrefix -or $requestValue.outer_phase_sha256 -cnotmatch '^[0-9a-f]{64}$') {
            throw 'The original native admission request differs.'
        }
        $phaseRead = Open-Held $requestValue.outer_phase_record 131072 $requestValue.outer_phase_sha256
        $admittedBefore = Decode-Json $phaseRead.raw
        $outerWork = (Assert-Ordinary ([string]$admittedBefore.work) $true).FullName
        $Plan = [string]$admittedBefore.plan_path
        $PlanSha256 = [string]$admittedBefore.plan_sha256
    } else {
        $outerWork = $Work
        if ($PlanSha256 -cnotmatch '^[0-9a-f]{64}$') { throw 'Use the independently bound immutable receiver plan.' }
    }
    $planRead = Open-Held $Plan 2097152 $PlanSha256
    $binding = Decode-Json $planRead.raw
    if ($binding.schema -cne 'resonance.canonical-core-receiver-plan/1' -or
        $binding.operation -cnotin @('native-core','qwen-selected-fields','omnivoice-drafts') -or
        $binding.application_commit -cne $SourceCommit -or $binding.application_tree -cne $SourceTree -or
        $binding.workflow_commit -cne $env:GITHUB_SHA -or $binding.run_id -cne $env:GITHUB_RUN_ID -or
        $binding.run_attempt -cne $env:GITHUB_RUN_ATTEMPT -or
        $binding.product -ine $Product -or $binding.work -ine $outerWork -or $binding.bundle -ine $Bundle -or
        $Bundle -ine (Join-Path $outerWork 'received/Universal-Research-Library') -or
        [IO.Path]::GetFullPath($Plan) -ine (Join-Path $outerWork ($binding.operation + '-plan.json')) -or
        $binding.bundle_manifest_sha256 -cnotmatch '^[0-9a-f]{64}$') {
        throw 'The exact source, operation, run or received-core plan path differs.'
    }
    $evidence = (Assert-Ordinary (Join-Path $outerWork 'evidence') $true).FullName
    $controllerPath = Join-Path $controlRoot 'carr-library/scripts/receive_canonical_core.py'
    $controllerRead = Assert-FileDeclaration $binding.controller $controllerPath 1048576
    $policyRead = Assert-FileDeclaration $binding.policy $policyPath 1048576
    $controllerPython = Assert-FileDeclaration $binding.controller_python ([string]$binding.controller_python.path) 16777216
    $programs = @((Join-Path $Bundle 'runtime/python.exe'), (Join-Path $Bundle 'runtime/pythonw.exe'),
        (Join-Path $Bundle '.venv/Scripts/python.exe'), (Join-Path $Bundle '.venv/Scripts/pythonw.exe'))
    if ($null -ne $binding.nvda) {
        $nvdaRead = Assert-FileDeclaration $binding.nvda (Join-Path $outerWork 'nvda/nvda.exe') 134217728
        $programs += [string]$binding.nvda.path
    }
    if (@($programs | Sort-Object -Unique).Count -ne $programs.Count -or $programs.Count -notin @(4,5)) {
        throw 'The derived four Python paths and optional exact NVDA path are ambiguous.'
    }
    $qwenWork = Join-Path $outerWork 'qwen-selected'
    $temporaryRoot = Join-Path $qwenWork 'native-temp'
    if ($binding.operation -ceq 'qwen-selected-fields') {
        if ($binding.qwen_work -ine $qwenWork) { throw 'The Qwen work root is not the fixed sibling of the received core.' }
        $null = Assert-Ordinary $qwenWork $true
    }
    $voiceWork = Join-Path $outerWork 'voice-selected'
    if ($binding.operation -ceq 'omnivoice-drafts') {
        if ($binding.voice_work -ine $voiceWork) {
            throw 'The voice work root is not the fixed sibling of the received core.'
        }
        # Payload damage cannot broaden or prevent exact owned-rule restoration.
        # Only Native reads these prepared inputs; RestoreOnly uses the held plan.
        if ($Phase -ceq 'Native') {
            $null = Assert-Ordinary $voiceWork $true
            $null = Assert-FileDeclaration $binding.toolkit_manifest (Join-Path $voiceWork 'toolkit/toolkit.json') 65536
            $null = Assert-FileDeclaration $binding.ffmpeg_manifest (Join-Path $voiceWork 'ffmpeg/ffmpeg-runtime.json') 1048576
            $null = Assert-FileDeclaration $binding.qwen_qualification (Join-Path $qwenWork 'selected-fields-qualify/qualification.json') 2097152
        }
        $voiceExecutables = @(
            [pscustomobject]@{ relative='toolkit/native/capability.exe'; bytes=[long]23040; sha256='653ffbfbf3b43dbb613a7483a149707642fd10c335333ddf6d2b2da95773849e' },
            [pscustomobject]@{ relative='ffmpeg/ffmpeg.exe'; bytes=[long]231078400; sha256='3ab4a9c404504ebff6662d6a48661db952f88ee7fb7d5949a711cad7a763b2cf' },
            [pscustomobject]@{ relative='ffmpeg/ffplay.exe'; bytes=[long]232610304; sha256='35fa7c57b0c9e7fe64991f70dff52c5a273fce47d0fc329e7820362108590700' },
            [pscustomobject]@{ relative='ffmpeg/ffprobe.exe'; bytes=[long]230862848; sha256='ff181a5b52664aae7a9f673c3a718440706b33511e8a3e38064ff4f21f1a7bed' }
        )
        foreach ($executable in $voiceExecutables) {
            $program = Join-Path $voiceWork $executable.relative
            if ($Phase -ceq 'Native') {
                $null = Open-HeldStream $program $executable.bytes $executable.sha256
            }
            $programs += $program
        }
        if (@($programs | Sort-Object -Unique).Count -ne $programs.Count -or $programs.Count -notin @(8,9)) {
            throw 'The exact voice Python, capability, FFmpeg and optional NVDA paths differ.'
        }
    }
    $ownedPath = Join-Path $evidence ('firewall-' + $binding.operation + '-owned.json')
    $beforePath = Join-Path $evidence ('firewall-' + $binding.operation + '-before.json')
    $serverIntentPath = Join-Path $evidence 'firewall-qwen-selected-fields-server-intent.json'
    if ($Phase -ceq 'AdmitServer') {
        if ($binding.operation -cne 'qwen-selected-fields' -or $Work -ine $qwenWork -or
            $Request -ine (Join-Path $qwenWork 'selected-fields-qualify/native-rule-request.json') -or
            $Response -ine (Join-Path $qwenWork 'selected-fields-qualify/native-rule-response.json') -or
            $requestValue.outer_phase_record -ine $beforePath -or $admittedBefore.status -cne 'ENFORCED_BEFORE') {
            throw 'The native admission is outside this exact receiver/qualifier phase.'
        }
        Assert-Phase $admittedBefore
        if ($admittedBefore.prefix -cne $PolicyPrefix -or
            $requestValue.size -ne $ServerBytes -or $requestValue.sha256 -cne $ServerSha256 -or
            $requestValue.original_lock_sha256 -cne $QwenLockSha256 -or
            $requestValue.temporary_root -ine $temporaryRoot -or
            -not (($requestValue.qualifier_pid -is [int]) -or ($requestValue.qualifier_pid -is [long]))) {
            throw 'The exact original native image or live caller binding differs.'
        }
        $lineage = Assert-ChildLineage $requestValue.qualifier_pid $admittedBefore.owner_pid @($programs[0],$programs[2]) $admittedBefore.owner_created
        $intent = [ordered]@{ schema='resonance.canonical-receiver.server-intent/1'
            source_commit=$SourceCommit; source_tree=$SourceTree; plan_sha256=$PlanSha256
            policy_prefix=$PolicyPrefix; rule_name=$admittedBefore.server_rule_name
            program=[IO.Path]::GetFullPath([string]$requestValue.program)
            program_bytes=$ServerBytes; program_sha256=$ServerSha256
            original_lock_sha256=$QwenLockSha256; request_sha256=$RequestSha256 }
        Assert-ServerIntent $intent $admittedBefore
        $null = Assert-Ordinary $temporaryRoot $true
        $nativeRoot = (Assert-Ordinary (Split-Path -Parent $intent.program) $true).FullName
        if ($nativeRoot -ine $requestValue.native_root) { throw 'The original extracted native directory changed.' }
        $serverRead = Open-Held $intent.program $ServerBytes $ServerSha256 $ServerBytes
        $baseNow = Get-RequiredPackagePolicy -Programs $programs -RuleNames $admittedBefore.names -RemoteAddresses $remote
        if ((Normalize-Policy $baseNow) -cne (Normalize-Policy $admittedBefore.observed)) {
            throw 'The original fixed program policy changed before native admission.'
        }
        foreach ($store in @('ActiveStore','PersistentStore')) {
            if (@(Get-NetFirewallRule -PolicyStore $store -Name $intent.rule_name -ErrorAction SilentlyContinue).Count -ne 0) {
                throw 'The original native rule is already present.'
            }
        }
        $null = Write-NewJson $serverIntentPath $intent
        New-NetFirewallRule -Name $intent.rule_name -DisplayName $intent.rule_name -Group $PolicyPrefix -Direction Outbound -Program $intent.program -RemoteAddress $remote -Action Block -Profile Any -Enabled True -ErrorAction Stop | Out-Null
        $allPolicy = Get-RequiredPackagePolicy -Programs @($programs + $intent.program) -RuleNames @($admittedBefore.names + $intent.rule_name) -RemoteAddresses $remote
        $null = Read-HeldBytes $serverRead.held
        $pendingPath = $Response
        $pendingValue = [ordered]@{ schema='resonance.qwen-selected.native-rule/1'; status='PASS'
            program=$intent.program; program_sha256=$ServerSha256; request_sha256=$RequestSha256
            policy_prefix=$PolicyPrefix; plan_sha256=$PlanSha256
            phase_sha256=$requestValue.outer_phase_sha256; policy=$allPolicy; caller=$lineage
            original_persistent_profiles=$admittedBefore.original_persistent_profiles }
    } elseif ($Phase -ceq 'RestoreOnly') {
        if (-not (Test-Path -LiteralPath $ownedPath)) {
            $pendingValue = [ordered]@{ schema='resonance.canonical-receiver.firewall-cleanup/1'
                status='NOT_STARTED'; operation=$binding.operation; plan_sha256=$PlanSha256 }
        } else {
            $restore = Read-ObservedJson $ownedPath 131072
            Assert-Phase $restore
            $removed = Remove-OwnedPolicy $restore
            $pendingValue = [ordered]@{ schema='resonance.canonical-receiver.firewall-cleanup/1'
                status='PASS'; operation=$binding.operation; restore_only=$true; plan_sha256=$PlanSha256
                removed_rule_names=$removed.removed_rule_names
                original_persistent_profiles=$restore.original_persistent_profiles
                final_persistent_profiles=$removed.profiles; profiles_modified_by_probe=$false }
        }
        $pendingPath = Join-Path $evidence ('firewall-' + $binding.operation + '-always-cleanup.json')
    } else {

        if (Test-Path -LiteralPath $ownedPath) { throw 'This immutable operation already owns a policy attempt.' }
        $prefix = 'resonance-canonical-receiver-' + $env:GITHUB_RUN_ID + '-' + $env:GITHUB_RUN_ATTEMPT + '-' + [guid]::NewGuid().ToString('N')
        $names = @(0..($programs.Count - 1) | ForEach-Object { $prefix + '-fixed-' + $_ })
        $ownProcess = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $PID) -ErrorAction Stop
        $declaration = [ordered]@{ schema='resonance.canonical-receiver.firewall-phase/1'
            status='OWNED_DECLARED'; operation=$binding.operation; source_commit=$SourceCommit; source_tree=$SourceTree
            workflow_commit=$env:GITHUB_SHA; run_id=$env:GITHUB_RUN_ID; run_attempt=$env:GITHUB_RUN_ATTEMPT
            work=$outerWork; bundle=$Bundle; plan_path=$Plan; plan_sha256=$PlanSha256
            policy_sha256=$binding.policy.sha256; prefix=$prefix; names=$names; programs=$programs
            server_rule_name=($prefix + '-qwen-server'); original_persistent_profiles=@(Read-PersistentProfiles)
            owner_pid=$PID; owner_created=$ownProcess.CreationDate.ToUniversalTime().ToString('o') }
        Assert-Phase $declaration
        $null = Write-NewJson $ownedPath $declaration
        $owned = $declaration
        for ($index = 0; $index -lt $programs.Count; $index++) {
            New-NetFirewallRule -Name $names[$index] -DisplayName $names[$index] -Group $prefix -Direction Outbound -Program $programs[$index] -RemoteAddress $remote -Action Block -Profile Any -Enabled True -ErrorAction Stop | Out-Null
        }
        $before = Get-RequiredPackagePolicy -Programs $programs -RuleNames $names -RemoteAddresses $remote
        $phaseRecord = [ordered]@{}
        foreach ($key in $declaration.Keys) { $phaseRecord[$key] = $declaration[$key] }
        $phaseRecord.status = 'ENFORCED_BEFORE'
        $phaseRecord.observed = $before
        $beforeInfo = Write-NewJson $beforePath $phaseRecord
        $beforeRead = Open-Held $beforePath 131072 $beforeInfo.sha256 $beforeInfo.bytes
        if ($binding.operation -ceq 'qwen-selected-fields') {
            if (-not (Test-Path -LiteralPath $temporaryRoot)) { $null = [IO.Directory]::CreateDirectory($temporaryRoot) }
            $null = Assert-Ordinary $temporaryRoot $true
            if (@(Get-ChildItem -LiteralPath $temporaryRoot -Force).Count -ne 0) { throw 'The admitted Qwen native TEMP root is not empty.' }
            $env:TEMP = $temporaryRoot; $env:TMP = $temporaryRoot; $tempChanged = $true
        }
        $command = @('-I','-B','-X','utf8',$controllerPath,'execute','--product',$Product,'--work',$outerWork,
            '--plan',$Plan,'--plan-sha256',$PlanSha256,'--policy-script',$policyPath,
            '--policy-prefix',$prefix,'--policy-phase-record',$beforePath,'--policy-phase-sha256',$beforeInfo.sha256)
        & ([string]$binding.controller_python.path) @command 2>&1 |
            Tee-Object (Join-Path $evidence ($binding.operation + '-controller.txt'))
        if ($LASTEXITCODE -ne 0) { throw 'The exact received-core controller failed; preserve its original receipts and logs.' }
        if ($binding.operation -ceq 'native-core') {
            $result = Read-ObservedJson (Join-Path $evidence 'native-core.json')
            if ($result.schema -cne 'resonance.canonical-core-native/1' -or $result.status -cne 'PASS' -or
                $result.source_commit -cne $SourceCommit -or $result.source_tree -cne $SourceTree -or
                $result.plan_sha256 -cne $PlanSha256 -or $result.policy_phase_sha256 -cne $beforeInfo.sha256 -or
                $result.source_unchanged -ne $true -or $result.complete_bundle_unchanged -ne $true -or
                $result.desktop.status -cne 'PASS' -or $result.NVDA.status -cne 'PASS' -or
                (($result.NVDA.languages | Sort-Object) -join ',') -cne 'en,uk') {
                throw 'The exact installed desktop, NVDA or received-core identity did not pass.'
            }
            $labels = @('received-base-socket','received-original-offline-install','received-installed-before',
                'received-installed-desktop','received-actual-nvda','received-installed-after')
            if (($result.commands.label -join ',') -cne ($labels -join ',') -or
                @($result.commands | Where-Object { $_.status -cne 'PASS' -or $_.returncode -ne 0 -or $_.family_quiescent -ne $true }).Count -ne 0) {
                throw 'An original owned controller command did not settle successfully.'
            }
            Assert-Denial $result.base_external_socket
            foreach ($identity in @($result.installed_identity_before,$result.installed_identity_after)) {
                if ($identity.status -cne 'PASS' -or $identity.full_shipped_python_files -ne 480 -or
                    $identity.identity.python_files -ne 480 -or $identity.source_commit -cne $SourceCommit -or
                    $identity.source_tree -cne $SourceTree) { throw 'The original complete installed byte identity is missing.' }
                Assert-Denial $identity.external_socket
            }
            if (($result.installed_identity_before | ConvertTo-Json -Depth 16 -Compress) -cne
                ($result.installed_identity_after | ConvertTo-Json -Depth 16 -Compress)) { throw 'Installed identity changed between original observations.' }
        } elseif ($binding.operation -ceq 'qwen-selected-fields') {
            $result = Read-ObservedJson (Join-Path $qwenWork 'selected-fields-qualify/qualification.json')
            if ($result.schema -cne 'resonance.qwen-selected-fields.installed/1' -or $result.status -cne 'PASS' -or
                $result.mode -cne 'qualify' -or $result.source_commit -cne $SourceCommit -or $result.source_tree -cne $SourceTree -or
                $result.held_contexts_exited -ne $true -or $result.source_after_equal -ne $true -or
                $result.native_owner.owned_family_stopped -ne $true -or
                $result.native_owner.native_reader_released_after_family -ne $true -or
                $result.native_owner.original_start_delegations -ne 1 -or $result.native_owner.original_stop_delegations -ne 1 -or
                $result.original_run.status -cne 'STOPPED' -or $result.original_run.owned_family_stopped -ne $true) {
                throw 'The exact original Qwen process and held qualification did not complete.'
            }
            Assert-Denial $result.external_socket_before
            Assert-Denial $result.external_socket_after
            if (@(Get-ChildItem -LiteralPath $temporaryRoot -Force).Count -ne 0) { throw 'The original temporary native family did not clean up its files.' }
        } else {
            $result = Read-ObservedJson (Join-Path $evidence 'voice-native.json')
            if ($result.schema -cne 'resonance.canonical-voice-native/1' -or $result.status -cne 'PASS' -or
                $result.source_commit -cne $SourceCommit -or $result.source_tree -cne $SourceTree -or
                $result.plan_sha256 -cne $PlanSha256 -or $result.policy_phase_sha256 -cne $beforeInfo.sha256) {
                throw 'The exact received-core voice operation did not pass.'
            }
            foreach ($value in @($result.source_unchanged, $result.complete_bundle_unchanged)) {
                if ($value -isnot [bool] -or $value -ne $true) {
                    throw 'The source or complete received bundle changed during the voice operation.'
                }
            }
            $voiceRead = Assert-FileDeclaration $result.qualification (Join-Path $voiceWork 'voice-qualify/qualification.json') 2097152
            $voice = Decode-Json $voiceRead.raw
            if ($voice.schema -cne 'resonance.omnivoice-drafts.installed/1' -or $voice.status -cne 'PASS' -or
                $voice.source_commit -cne $SourceCommit -or $voice.source_tree -cne $SourceTree) {
                throw 'The fixed installed voice qualification belongs to another source or did not pass.'
            }
            foreach ($identity in @($voice.installed_before, $voice.installed_after)) {
                if (-not (($identity.python_files -is [int]) -or ($identity.python_files -is [long])) -or
                    $identity.python_files -ne 480) {
                    throw 'The complete installed 480-file voice source identity is missing.'
                }
            }
            if (($voice.installed_before | ConvertTo-Json -Depth 16 -Compress) -cne
                ($voice.installed_after | ConvertTo-Json -Depth 16 -Compress)) {
                throw 'The complete installed voice identity changed.'
            }
            Assert-Fields $voice.qwen_qualification @('path','bytes','sha256')
            if ($voice.qwen_qualification.path -ine $binding.qwen_qualification.path -or
                $voice.qwen_qualification.bytes -ne $binding.qwen_qualification.bytes -or
                $voice.qwen_qualification.sha256 -cne $binding.qwen_qualification.sha256) {
                throw 'The original saved Qwen qualification changed between preparation and voice rendering.'
            }
            foreach ($value in @($voice.held_contexts_exited, $voice.source_after_equal,
                    $voice.prior_qwen_projects_unchanged, $voice.owned_families_settled,
                    $voice.toolkit_unchanged, $voice.ffmpeg_unchanged,
                    $voice.reader.stop_owned_family_settled, $voice.reader.state_reopen_without_synthesis)) {
                if ($value -isnot [bool] -or $value -ne $true) {
                    throw 'An original voice input, saved project, Reader state or owned lifetime did not remain valid.'
                }
            }
            if ($voice.reader.status -cne 'PASS') { throw 'The original Reader operation did not pass.' }
            $drafts = @($voice.drafts)
            if ($drafts.Count -ne 2 -or (($drafts.locale | Sort-Object) -join ',') -cne 'en,uk') {
                throw 'The exact English and Ukrainian saved drafts are missing.'
            }
            foreach ($draft in $drafts) {
                if ($draft.status -cne 'PASS') { throw 'An original saved draft did not render successfully.' }
                foreach ($value in @($draft.render_completed, $draft.cached_reopen_no_native,
                        $draft.source_project_unchanged)) {
                    if ($value -isnot [bool] -or $value -ne $true) {
                        throw 'An original draft render, cached reopen or source-project identity did not pass.'
                    }
                }
            }
            Assert-Denial $voice.external_socket_before
            Assert-Denial $voice.external_socket_after
        }
        $controllerPassed = $true
    }
} catch { $primary = $_ }
finally {
    if ($Phase -ceq 'Native' -and $null -ne $owned) {
        try {
            $after = Get-RequiredPackagePolicy -Programs $programs -RuleNames $owned.names -RemoteAddresses $remote
            if ($null -eq $before -or (Normalize-Policy $before) -cne (Normalize-Policy $after)) {
                throw 'The actual fixed policy changed across execution.'
            }
            if ($binding.operation -ceq 'qwen-selected-fields' -and (Test-Path -LiteralPath $serverIntentPath)) {
                $intent = Read-ObservedJson $serverIntentPath 131072
                Assert-ServerIntent $intent $owned
                $reply = Read-ObservedJson (Join-Path $qwenWork 'selected-fields-qualify/native-rule-response.json') 131072
                if ($reply.schema -cne 'resonance.qwen-selected.native-rule/1' -or $reply.status -cne 'PASS' -or
                    $reply.program -ine $intent.program -or $reply.program_sha256 -cne $ServerSha256 -or
                    $reply.request_sha256 -cne $intent.request_sha256 -or $reply.policy_prefix -cne $owned.prefix) {
                    throw 'The original pre-spawn native policy response changed.'
                }
                $nativeAfter = Get-RequiredPackagePolicy -Programs @($programs + $intent.program) -RuleNames @($owned.names + $intent.rule_name) -RemoteAddresses $remote
                if ((Normalize-Policy $reply.policy) -cne (Normalize-Policy $nativeAfter)) {
                    throw 'The original pre-spawn native policy changed before family settlement.'
                }
            } elseif ($binding.operation -ceq 'qwen-selected-fields' -and $controllerPassed) {
                throw 'No actual pre-spawn native image admission was recorded.'
            }
        } catch { $cleanupErrors.Add(('Post-execution policy: ' + $_.Exception.Message)) }
        try {
            $removed = Remove-OwnedPolicy $owned
            $finalProfiles = $removed.profiles; $removedNames = $removed.removed_rule_names
        } catch { $cleanupErrors.Add(('Owned-only cleanup: ' + $_.Exception.Message)) }
        $pendingPath = Join-Path $evidence ('firewall-' + $binding.operation + '-final.json')
        $pendingValue = [ordered]@{ schema='resonance.canonical-receiver.firewall/1'; status='FAIL'
            operation=$binding.operation; source_commit=$SourceCommit; source_tree=$SourceTree
            plan_sha256=$PlanSha256; before=$before; after=$after; controller_passed=$controllerPassed
            original_persistent_profiles=$owned.original_persistent_profiles; final_persistent_profiles=$finalProfiles
            removed_rule_names=$removedNames; profiles_modified_by_probe=$false
            covered_programs=$programs; controller_network_coverage='NOT_ATTESTED'
            native_server=$nativeAfter }
    }
    if ($tempChanged) { $env:TEMP = $oldTemp; $env:TMP = $oldTmp }
    for ($index = $heldFiles.Count - 1; $index -ge 0; $index--) {
        try {
            if ($heldFiles[$index].stream_only -eq $true) { Read-HeldStream $heldFiles[$index] }
            else { $null = Read-HeldBytes $heldFiles[$index] }
        }
        catch { $cleanupErrors.Add(('Final held input: ' + $_.Exception.Message)) }
        finally {
            try { $heldFiles[$index].stream.Dispose() }
            catch { $cleanupErrors.Add(('Held input close: ' + $_.Exception.Message)) }
        }
    }
}
if ($null -ne $pendingValue) {
    if ($null -ne $primary -or $cleanupErrors.Count -ne 0) { $pendingValue.status = 'FAIL' }
    elseif ($Phase -ceq 'Native') { $pendingValue.status = 'ENFORCED_BEFORE_AND_AFTER' }
    $pendingValue['primary_error'] = $(if ($null -eq $primary) { $null } else { [string]$primary })
    $pendingValue['cleanup_errors'] = @($cleanupErrors)
    try { $null = Write-NewJson $pendingPath $pendingValue }
    catch {
        if ($null -eq $primary) { $primary = $_ }
        else { $cleanupErrors.Add(('Final policy receipt: ' + $_.Exception.Message)) }
    }
}
if ($null -ne $primary) {
    if ($cleanupErrors.Count -ne 0) { $primary.Exception.Data['CanonicalPolicyCleanup'] = @($cleanupErrors) }
    throw $primary
}
if ($cleanupErrors.Count -ne 0) { throw ('Required original policy or cleanup failed: ' + ($cleanupErrors -join '; ')) }
