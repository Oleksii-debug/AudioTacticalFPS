param(
    [Parameter(Mandatory=$true)][ValidateSet('audit','install','first','resume')][string]$Phase,
    [Parameter(Mandatory=$true)][string]$Product,
    [Parameter(Mandatory=$true)][string]$Work,
    [Parameter(Mandatory=$true)][string]$ControlPython,
    [Parameter(Mandatory=$true)][string]$Driver,
    [Parameter(Mandatory=$true)][string]$Helper,
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{64}$')][string]$DriverSha256,
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{64}$')][string]$HelperSha256,
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{64}$')][string]$PolicySha256,
    [ValidatePattern('^[0-9a-f]{64}$')][string]$CodeSha256,
    [ValidatePattern('^[0-9a-f]{64}$')][string]$CorePlanSha256,
    [switch]$RestoreOnly,
    [ValidatePattern('^[0-9a-f]{64}$')][string]$IntentSha256
)
$ErrorActionPreference = 'Stop'
$SourceCommit = '2d67f6b5c4ab429462bb3185cb9462656551ef73'
$SourceTree = 'e480786e9cec0792e767a251bcd83f42cb8402de'
$remote = @('Any')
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

function Assert-Intent($Value) {
    if ($Value.schema -cne 'resonance.musicgen-continuation-firewall/1' -or $Value.status -cne 'INTENT' -or
        $Value.phase -cne $Phase -or $Value.source_commit -cne $SourceCommit -or $Value.source_tree -cne $SourceTree -or
        $Value.workflow_commit -cne $env:GITHUB_SHA -or $Value.run_id -cne $env:GITHUB_RUN_ID -or
        $Value.run_attempt -cne $env:GITHUB_RUN_ATTEMPT -or $Value.work -ine $Work -or
        $Value.policy_sha256 -cne $PolicySha256 -or
        $Value.prefix -cnotmatch ('^resonance-musicgen-' + [regex]::Escape($env:GITHUB_RUN_ID) + '-' +
             [regex]::Escape($env:GITHUB_RUN_ATTEMPT) + '-' + $Phase + '-[0-9a-f]{32}$') -or
        @($Value.programs).Count -ne $programs.Count -or @($Value.names).Count -ne $programs.Count -or
        ($Value.programs | ConvertTo-Json -Compress) -cne ($programs | ConvertTo-Json -Compress)) {
        throw 'The original phase intent belongs to another exact operation.'
    }
    for ($index = 0; $index -lt $programs.Count; $index++) {
        if ($Value.names[$index] -cne ($Value.prefix + '-' + $index)) { throw 'The original owned rule names differ.' }
    }
    $profiles = @($Value.original_persistent_profiles)
    if ($profiles.Count -ne 3 -or (($profiles | ForEach-Object { $_.name }) -join ',') -cne 'Domain,Private,Public' -or
        @($profiles | Where-Object { $_.enabled -cnotin @('True','False','NotConfigured') }).Count -ne 0) {
        throw 'The exact original persistent profile inventory differs.'
    }
}
function Remove-Owned($Value) {
    Assert-Intent $Value
    for ($index = 0; $index -lt $programs.Count; $index++) {
        $name = $Value.names[$index]
        foreach ($store in @('ActiveStore','PersistentStore')) {
            $found = @(Get-NetFirewallRule -PolicyStore $store -Name $name -ErrorAction SilentlyContinue)
            if ($found.Count -gt 1) { throw 'An owned firewall identity became ambiguous.' }
            foreach ($rule in $found) {
                $app = $rule | Get-NetFirewallApplicationFilter -ErrorAction Stop
                $address = $rule | Get-NetFirewallAddressFilter -ErrorAction Stop
                $ports = $rule | Get-NetFirewallPortFilter -ErrorAction Stop
                if ($rule.Group -cne $Value.prefix -or $rule.Direction -ne 'Outbound' -or $rule.Action -ne 'Block' -or
                    [string]$rule.Profile -cne 'Any' -or $app.Program -ine $programs[$index] -or
                    @($address.LocalAddress).Count -ne 1 -or [string]$address.LocalAddress -cne 'Any' -or
                    [string]$ports.Protocol -cne 'Any' -or [string]$ports.LocalPort -cne 'Any' -or
                    [string]$ports.RemotePort -cne 'Any' -or @($address.RemoteAddress).Count -ne 1 -or
                    [string]$address.RemoteAddress -cne 'Any') {
                    throw 'An exact owned rule changed; refuse removal of another scope.'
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
    if (($profiles | ConvertTo-Json -Compress) -cne ($Value.original_persistent_profiles | ConvertTo-Json -Compress)) {
        throw 'The original persistent firewall profiles changed.'
    }
    return $profiles
}
$primary = $null
$owned = $null
$beforeRecord = $null
$before = $null
$after = $null
$profiles = $null
$cleanupErrors = [System.Collections.Generic.List[string]]::new()
try {
    $Product = (Assert-Ordinary $Product $true).FullName
    $Work = (Assert-Ordinary $Work $true).FullName
    $temporary = (Assert-Ordinary $env:RUNNER_TEMP $true).FullName
    if ($Work -ine (Join-Path $temporary ('resonance-musicgen-continuation-' + $env:GITHUB_RUN_ID + '-' + $env:GITHUB_RUN_ATTEMPT))) {
        throw 'Use this original run and attempt disposable work directory.'
    }
    $evidence = (Assert-Ordinary (Join-Path $Work 'evidence') $true).FullName
    $head = & git --no-replace-objects -C $Product rev-parse HEAD
    if ($LASTEXITCODE -ne 0 -or $head -cne $SourceCommit) { throw 'The original product source differs.' }
    $tree = & git --no-replace-objects -C $Product rev-parse 'HEAD^{tree}'
    if ($LASTEXITCODE -ne 0 -or $tree -cne $SourceTree) { throw 'The original product tree differs.' }
    $ControlPython = [IO.Path]::GetFullPath($ControlPython)
    if ([IO.Path]::GetFileName($ControlPython) -cne 'python.exe') { throw 'The fixed hosted console interpreter is required.' }
    $programs = @($ControlPython, (Join-Path (Split-Path -Parent $ControlPython) 'pythonw.exe'),
        (Join-Path $Work 'code-companion\code\runtime\python.exe'),
        (Join-Path $Work 'code-companion\code\runtime\pythonw.exe'),
        (Join-Path $Work 'audio-bin\ffmpeg.exe'), (Join-Path $Work 'audio-bin\ffplay.exe'),
        (Join-Path $Work 'audio-bin\ffprobe.exe'))
    $receiverWork = Join-Path $temporary 'resonance-canonical-receiver'
    $bundle = Join-Path $receiverWork 'received\Universal-Research-Library'
    $futureVenv = @((Join-Path $bundle '.venv\Scripts\python.exe'),
                    (Join-Path $bundle '.venv\Scripts\pythonw.exe'))
    if ($Phase -cne 'audit') {
        $programs += @((Join-Path $bundle 'runtime\python.exe'),
                       (Join-Path $bundle 'runtime\pythonw.exe'))
        $programs += $futureVenv
    }
    if ($Phase -cin @('first','resume')) {
        $programs += @((Join-Path $Work 'prepared-musicgen\runtime\python.exe'),
                       (Join-Path $Work 'prepared-musicgen\runtime\pythonw.exe'))
    }
    if (@($programs | Sort-Object -Unique).Count -ne $programs.Count -or
        $programs.Count -ne $(if ($Phase -ceq 'audit') {7} elseif ($Phase -ceq 'install') {11} else {13})) {
        throw 'The fixed phase program set differs.'
    }
    $intentPath = Join-Path $evidence ('firewall-' + $Phase + '-intent.json')
    if ($RestoreOnly) {
        if ($IntentSha256 -cnotmatch '^[0-9a-f]{64}$') { throw 'Independent original intent SHA256 is required for restoration.' }
        $owned = Decode-Json (Open-Held $intentPath 2097152 $IntentSha256).raw
        Assert-Intent $owned
    } else {
        if ($Phase -cne 'audit') {
            if ($CorePlanSha256 -cnotmatch '^[0-9a-f]{64}$') { throw 'The original independently captured core-plan hash is required.' }
            $null = Assert-Ordinary $receiverWork $true
            $null = Assert-Ordinary $bundle $true
            $corePlan = Decode-Json (Open-Held (Join-Path $receiverWork 'native-core-plan.json') 2097152 $CorePlanSha256).raw
            if ($corePlan.schema -cne 'resonance.canonical-core-receiver-plan/1' -or $corePlan.operation -cne 'native-core' -or
                $corePlan.application_commit -cne $SourceCommit -or $corePlan.application_tree -cne $SourceTree -or
                $corePlan.workflow_commit -cne $env:GITHUB_SHA -or $corePlan.run_id -cne $env:GITHUB_RUN_ID -or
                $corePlan.run_attempt -cne $env:GITHUB_RUN_ATTEMPT -or $corePlan.product -ine $Product -or
                $corePlan.work -ine $receiverWork -or $corePlan.bundle -ine $bundle -or
                $corePlan.bundle_manifest_sha256 -cnotmatch '^[0-9a-f]{64}$') {
                throw 'The held original received-core plan belongs to another source, run or fixed core.'
            }
        } elseif (-not [string]::IsNullOrEmpty($CorePlanSha256)) { throw 'The audit has no received-core authority.' }
        if ($Phase -ceq 'install' -and (Test-Path -LiteralPath (Join-Path $bundle '.venv'))) {
            throw 'The actual received core must begin without an installed environment.'
        }
        foreach ($program in $programs) {
            if ($Phase -ceq 'install' -and $program -cin $futureVenv) { continue }
            $null = Assert-Ordinary $program
        }
        $null = Open-Held $Driver 262144 $DriverSha256
        $null = Open-Held $Helper 131072 $HelperSha256
        $null = Open-Held $PSCommandPath 131072 $PolicySha256
        $prefix = 'resonance-musicgen-' + $env:GITHUB_RUN_ID + '-' + $env:GITHUB_RUN_ATTEMPT + '-' + $Phase + '-' + [guid]::NewGuid().ToString('N')
        $names = @(); for ($index = 0; $index -lt $programs.Count; $index++) { $names += ($prefix + '-' + $index) }
        $owned = [ordered]@{
            schema='resonance.musicgen-continuation-firewall/1'; status='INTENT'; phase=$Phase
            source_commit=$SourceCommit; source_tree=$SourceTree; workflow_commit=$env:GITHUB_SHA
            run_id=$env:GITHUB_RUN_ID; run_attempt=$env:GITHUB_RUN_ATTEMPT; work=$Work
            policy_sha256=$PolicySha256; core_plan_sha256=$CorePlanSha256; prefix=$prefix; programs=$programs; names=$names
            original_persistent_profiles=@(Read-PersistentProfiles)
        }
        Assert-Intent $owned
        $saved = Write-NewJson $intentPath $owned
        ('MUSICGEN_' + $Phase.ToUpperInvariant() + '_INTENT_SHA256=' + $saved.sha256) |
            Out-File -FilePath $env:GITHUB_ENV -Encoding utf8 -Append
        for ($index = 0; $index -lt $programs.Count; $index++) {
            foreach ($store in @('ActiveStore','PersistentStore')) {
                if (@(Get-NetFirewallRule -PolicyStore $store -Name $names[$index] -ErrorAction SilentlyContinue).Count -ne 0) {
                    throw 'A fresh owned rule already exists.'
                }
            }
            New-NetFirewallRule -PolicyStore PersistentStore -Name $names[$index] -DisplayName $names[$index] -Group $prefix -Program $programs[$index] -Direction Outbound -Action Block -Enabled True -Profile Any -Protocol Any -LocalAddress Any -RemoteAddress Any -LocalPort Any -RemotePort Any -ErrorAction Stop | Out-Null
        }
        $before = Get-RequiredPackagePolicy -Programs $programs -RuleNames $names -RemoteAddresses $remote
        $record = [ordered]@{
            schema='resonance.musicgen-continuation-firewall/1'; status='ENFORCED_BEFORE'; phase=$Phase
            source_commit=$SourceCommit; source_tree=$SourceTree; workflow_commit=$env:GITHUB_SHA
            run_id=$env:GITHUB_RUN_ID; run_attempt=$env:GITHUB_RUN_ATTEMPT; work=$Work; programs=$programs
            policy_sha256=$PolicySha256; core_plan_sha256=$CorePlanSha256; prefix=$prefix; names=$names; policy=$before
        }
        $beforeRecord = Write-NewJson (Join-Path $evidence ('firewall-' + $Phase + '-before.json')) $record
        $arguments = @('-I','-B','-X','utf8',$Driver,$Phase,'--product',$Product,'--work',$Work,'--helper',$Helper,
            '--policy-before',$beforeRecord.path,'--policy-sha256',$beforeRecord.sha256)
        if ($Phase -cne 'audit') {
            if ($CodeSha256 -cnotmatch '^[0-9a-f]{64}$') { throw 'The original pre-weight code hash is required.' }
            $arguments += @('--code-sha256',$CodeSha256,'--core-plan-sha256',$CorePlanSha256)
        }
        & $ControlPython @arguments
        if ($LASTEXITCODE -ne 0) { throw "The original $Phase controller failed with exit $LASTEXITCODE." }
        $result = Read-ObservedJson (Join-Path $evidence ('carrier-' + $Phase + '.json')) 8388608
        if ($result.status -cne 'PASS' -or $result.phase -cne $Phase -or $result.source_commit -cne $SourceCommit -or
            $result.source_tree -cne $SourceTree -or $result.workflow_commit -cne $env:GITHUB_SHA -or
            $result.run_id -cne $env:GITHUB_RUN_ID -or $result.run_attempt -cne $env:GITHUB_RUN_ATTEMPT -or
            $result.held_contexts_exited -ne $true -or $result.policy_before.sha256 -cne $beforeRecord.sha256) {
            throw 'The actual same-phase controller receipt did not finish.'
        }
        if ($Phase -cne 'audit' -and ($result.core_plan_sha256 -cne $CorePlanSha256 -or
            $result.received_core_authority_unchanged -ne $true)) {
            throw 'The original received-core authority was not preserved through the installed phase.'
        }
        foreach ($field in @('external_sockets_before','external_sockets_after')) {
            $socketPrograms = @($programs[0],$programs[2]); $roles = @('control','code')
            if ($Phase -cne 'audit') {
                $socketPrograms += $programs[7]; $roles += 'received-base'
                if ($Phase -cne 'install' -or $field -ceq 'external_sockets_after') {
                    $socketPrograms += $programs[9]; $roles += 'received-installed'
                }
            }
            if ($Phase -cin @('first','resume')) { $socketPrograms += $programs[11]; $roles += 'model' }
            $observed = @($result.$field)
            if ($observed.Count -ne $roles.Count) { throw 'The exact before/after socket proof is incomplete.' }
            for ($index = 0; $index -lt $roles.Count; $index++) {
                $row = $observed[$index]
                if ($row.role -cne $roles[$index] -or $row.program -ine $socketPrograms[$index] -or
                    $row.external_socket -cne 'DENIED' -or -not (($row.winerror -is [int]) -or ($row.winerror -is [long])) -or
                    $row.winerror -ne 10013) { throw 'A required actual interpreter did not observe strict Windows access denied.' }
            }
        }
        $after = Get-RequiredPackagePolicy -Programs $programs -RuleNames $names -RemoteAddresses $remote
        if ((Normalize-Policy $before) -cne (Normalize-Policy $after)) { throw 'The actual policy changed during the original controller.' }
        $null = Write-NewJson (Join-Path $evidence ('firewall-' + $Phase + '-after.json')) ([ordered]@{
            schema='resonance.musicgen-continuation-firewall/1'; status='ENFORCED_AFTER'; phase=$Phase
            source_commit=$SourceCommit; source_tree=$SourceTree; before_sha256=$beforeRecord.sha256; policy=$after
        })
    }
} catch {
    $primary = $_
} finally {
    if ($null -ne $owned) {
        try { $profiles = @(Remove-Owned $owned) }
        catch { $cleanupErrors.Add($_.Exception.Message); if ($null -eq $primary) { $primary = $_ } }
    }
    foreach ($held in $heldFiles) {
        try { $null = Read-HeldBytes $held }
        catch { $cleanupErrors.Add($_.Exception.Message); if ($null -eq $primary) { $primary = $_ } }
        finally { $held.stream.Dispose() }
    }
    if ($null -ne $owned -and $evidence) {
        try {
            $suffix = $(if ($RestoreOnly) {'restore'} else {'cleanup'})
            $null = Write-NewJson (Join-Path $evidence ('firewall-' + $Phase + '-' + $suffix + '.json')) ([ordered]@{
                schema='resonance.musicgen-continuation-firewall/1'; status=$(if ($null -eq $primary) {'PASS'} else {'FAIL'})
                phase=$Phase; source_commit=$SourceCommit; source_tree=$SourceTree; workflow_commit=$env:GITHUB_SHA
                run_id=$env:GITHUB_RUN_ID; run_attempt=$env:GITHUB_RUN_ATTEMPT; work=$Work
                before_sha256=$(if ($beforeRecord) {$beforeRecord.sha256} else {$null})
                removed_rule_names=@($owned.names); original_persistent_profiles=@($owned.original_persistent_profiles)
                final_persistent_profiles=$profiles; cleanup_errors=@($cleanupErrors)
                primary_error=$(if ($primary) {$primary.Exception.Message} else {$null})
            })
        } catch { if ($null -eq $primary) { $primary = $_ } else { Write-Warning $_.Exception.Message } }
    }
}
if ($null -ne $primary) { throw $primary }
