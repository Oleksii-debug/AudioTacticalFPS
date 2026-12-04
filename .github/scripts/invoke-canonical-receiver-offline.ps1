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
$SourceCommit = '5b56783f2dd51f487f63f9a2bc7a83c9eaa4a3ec'
$SourceTree = '9693dd478440b531950d87b06655c2620129a6c7'
$ServerBytes = 5690880
$ServerSha256 = '9691cccc62823a54330bae6564d3ad6a8df20d8cfe0361f49f8a56921ae77699'
$QwenLockSha256 = 'de3bdfb9c60d8e05f356960ac5e62ae6e0ab0b81fe78c86d2b0de1efebd4ba0e'
$remote = @('0.0.0.0-126.255.255.255', '128.0.0.0-255.255.255.255',
    '::2-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff')
$heldFiles = [System.Collections.Generic.List[object]]::new()
function Assert-Ordinary([string]$Path, [bool]$Directory = $false) {
    if ([string]::IsNullOrEmpty($Path) -or -not [IO.Path]::IsPathRooted($Path)) { throw 'An absolute owned path is required.' }
    $full = [IO.Path]::GetFullPath($Path)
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
    $stream = [IO.FileStream]::new($item.FullName, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    $held = [pscustomobject]@{ path=$item.FullName; bytes=$item.Length; sha256=$ExpectedSha256
        created=$item.CreationTimeUtc.Ticks; modified=$item.LastWriteTimeUtc.Ticks; stream=$stream }
    try { $raw = Read-HeldBytes $held }
    catch { $stream.Dispose(); throw }
    $heldFiles.Add($held)
    return [pscustomobject]@{ held=$held; raw=$raw }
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
    $stream = [IO.FileStream]::new($item.FullName, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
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
        active_profiles=@($Value.active_profiles | Sort-Object name | ForEach-Object {
            [ordered]@{ name=[string]$_.name; enabled=[string]$_.enabled } })
        programs=@($Value.programs | Sort-Object name | ForEach-Object { [ordered]@{
            name=[string]$_.name; program=[string]$_.program; enabled=[string]$_.enabled
            direction=[string]$_.direction; action=[string]$_.action; profile=[string]$_.profile
            remote_address=@($_.remote_address | Sort-Object); local_address=@($_.local_address | Sort-Object)
            protocol=[string]$_.protocol; local_port=@($_.local_port | Sort-Object)
            remote_port=@($_.remote_port | Sort-Object) } })
    } | ConvertTo-Json -Depth 16 -Compress)
}
function Assert-ChildLineage([int]$QualifierPid, [int]$OuterPid, [string]$ExpectedImage, [string]$OuterCreated) {
    $selfRow = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $PID) -ErrorAction Stop
    if ([int]$selfRow.ParentProcessId -ne $QualifierPid) { throw 'AdmitServer was not called by the actual qualifier child.' }
    $current = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $QualifierPid) -ErrorAction Stop
    if ($null -eq $current -or $current.ExecutablePath -ine $ExpectedImage) { throw 'The live qualifier is not the admitted installed interpreter.' }
    $seen = @{}; $childCreated = $current.CreationDate
    for ($index = 0; $index -lt 16; $index++) {
        $id = [int]$current.ProcessId
        if ($seen.ContainsKey($id)) { throw 'The live process ancestry is cyclic.' }
        $seen[$id] = $true
        if ($id -eq $OuterPid) {
            if ($current.CreationDate.ToUniversalTime().ToString('o') -cne $OuterCreated) { throw 'The outer policy process identity was replaced.' }
            return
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
    if (Test-Path -LiteralPath $serverIntentPath) {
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

throw 'DRAFT_ONLY: receiver execution and native admission dispatch are not sealed; no policy mutation is enabled.'
