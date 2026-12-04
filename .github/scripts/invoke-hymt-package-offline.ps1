param(
    [Parameter(Mandatory=$true)][ValidateSet('install','native')][string]$Phase,
    [Parameter(Mandatory=$true)][string]$Bundle,
    [Parameter(Mandatory=$true)][string]$Companion,
    [Parameter(Mandatory=$true)][string]$Product,
    [Parameter(Mandatory=$true)][string]$Helper,
    [Parameter(Mandatory=$true)][string]$Evidence
)
$ErrorActionPreference = 'Stop'
$SourceCommit = 'ff015675ea3d52b1f4291b9b1f4d8ca53ca5065d'
$SourceTree = '87864b401d2f86e93f8886eea75571171fa9ce58'
$Bundle = (Resolve-Path -LiteralPath $Bundle -ErrorAction Stop).Path
$Product = (Resolve-Path -LiteralPath $Product -ErrorAction Stop).Path
$Evidence = (Resolve-Path -LiteralPath $Evidence -ErrorAction Stop).Path
$repository = Split-Path -Parent $Product
$head = & git --no-replace-objects -C $repository rev-parse HEAD
if ($LASTEXITCODE -ne 0 -or $head -cne $SourceCommit) { throw 'The package host source commit differs.' }
$tree = & git --no-replace-objects -C $repository rev-parse 'HEAD^{tree}'
if ($LASTEXITCODE -ne 0 -or $tree -cne $SourceTree) { throw 'The package host source tree differs.' }
$tracked = & git --no-replace-objects -C $repository status --porcelain --untracked-files=no
if ($LASTEXITCODE -ne 0 -or @($tracked).Count -ne 0) { throw 'The package host source is modified.' }
$bootstrap = Join-Path $Bundle 'runtime/python.exe'
$installed = Join-Path $Bundle '.venv/Scripts/python.exe'
$programs = @($bootstrap, (Join-Path $Bundle 'runtime/pythonw.exe'), $installed,
    (Join-Path $Bundle '.venv/Scripts/pythonw.exe'))
$remote = @('Any')
if ($Phase -ceq 'native') {
    $Companion = (Resolve-Path -LiteralPath $Companion -ErrorAction Stop).Path
    $Helper = (Resolve-Path -LiteralPath $Helper -ErrorAction Stop).Path
    $companionPython = Join-Path $Companion 'runtime/python.exe'
    $programs += @($companionPython, (Join-Path $Companion 'runtime/pythonw.exe'),
        (Join-Path $Companion 'server/llama-server.exe'))
    $remote = @('0.0.0.0-126.255.255.255', '128.0.0.0-255.255.255.255',
        '::2-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff')
    if (Test-Path -LiteralPath (Join-Path $Evidence 'native')) { throw 'Native evidence must be a new owned directory.' }
}
$programs = @($programs | ForEach-Object { [IO.Path]::GetFullPath($_) })
$expectedPrograms = $(if ($Phase -ceq 'install') { 4 } else { 7 })
if ($programs.Count -ne $expectedPrograms -or @($programs | Select-Object -Unique).Count -ne $expectedPrograms) {
    throw 'The exact distinct package interpreter and server inventory is required.'
}
foreach ($suffix in @('before','final','cleanup')) {
    if (Test-Path -LiteralPath (Join-Path $Evidence ("package-firewall-$Phase-$suffix.json"))) {
        throw 'A policy receipt from an earlier attempt already exists.'
    }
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

$owned = @()
$before = $null
$after = $null
$primary = $null
$originalProfiles = $null
$finalProfiles = $null
$socketProof = @()
$cleanupErrors = [System.Collections.Generic.List[string]]::new()
$group = 'Resonance Hy-MT3 package ' + $Phase + ' ' + [guid]::NewGuid().ToString('N')
$socketCode = @'
import json, socket
value = socket.socket()
value.settimeout(3)
try:
    value.connect(("1.1.1.1", 443))
except OSError as error:
    result = {"external_socket": "DENIED", "errno": error.errno, "winerror": getattr(error, "winerror", None)}
    print(json.dumps(result, ensure_ascii=True))
    if result["winerror"] != 10013:
        raise SystemExit("The socket did not fail with Windows access denied.")
else:
    raise SystemExit("An external socket succeeded despite the required firewall.")
finally:
    value.close()
'@
try {
    $originalProfiles = @(Read-PersistentProfiles)
    foreach ($program in $programs) {
        $name = 'resonance-hymt3-package-' + [guid]::NewGuid().ToString('N')
        New-NetFirewallRule -Name $name -DisplayName $name -Group $group -Direction Outbound -Program $program -RemoteAddress $remote -Action Block -Profile Any -Enabled True -ErrorAction Stop | Out-Null
        $owned += $name
    }
    $before = Get-RequiredPackagePolicy -Programs $programs -RuleNames $owned -RemoteAddresses $remote
    @{ schema='resonance-hymt3-package-egress/1'; phase=$Phase; status='ENFORCED_BEFORE'
       source_commit=$SourceCommit; source_tree=$SourceTree; observed=$before
       original_persistent_profiles=$originalProfiles; profiles_modified_by_probe=$false } |
       ConvertTo-Json -Depth 12 | Set-Content -LiteralPath (Join-Path $Evidence "package-firewall-$Phase-before.json") -Encoding utf8NoBOM
    if ($Phase -ceq 'install') {
        & $bootstrap -I -B -X utf8 (Join-Path $Bundle 'install_windows.py') 2>&1 |
            Tee-Object (Join-Path $Evidence 'offline-install.txt')
        if ($LASTEXITCODE -ne 0) { throw 'The original offline full-f317 installer failed.' }
        & $installed -I -B -X utf8 -m pip check 2>&1 |
            Tee-Object (Join-Path $Evidence 'installed-pip-check.txt')
        if ($LASTEXITCODE -ne 0) { throw 'The actual installed dependency closure failed.' }
        & $installed -I -B -X utf8 -m carr_library.native_checks --bundle-root $Bundle 2>&1 |
            Tee-Object (Join-Path $Evidence 'installed-native-checks.txt')
        if ($LASTEXITCODE -ne 0) { throw 'Actual installed native imports failed.' }
        & $installed -I -B -X utf8 -m carr_library --self-test 2>&1 |
            Tee-Object (Join-Path $Evidence 'installed-self-test.txt')
        if ($LASTEXITCODE -ne 0) { throw 'The actual installed self-test failed.' }
        $socketPrograms = @(@{ name='bootstrap'; path=$bootstrap }, @{ name='installed'; path=$installed })
    } else {
        # The qualifier admits and holds both interpreters before observing their sockets.
        $socketPrograms = @()
    }
    foreach ($socketProgram in $socketPrograms) {
        $socketPython = $socketProgram.path
        $socketRows = @(& $socketPython -I -S -B -X utf8 -c $socketCode 2>&1)
        $socketExit = $LASTEXITCODE
        $socketRows | Tee-Object (Join-Path $Evidence ("package-$Phase-" + $socketProgram.name + '-external-socket.txt'))
        if ($socketExit -ne 0) { throw ('Actual external denial failed for ' + $socketProgram.name) }
        $observedSocket = ($socketRows -join [Environment]::NewLine) | ConvertFrom-Json -AsHashtable
        if ($observedSocket.external_socket -cne 'DENIED' -or $observedSocket.winerror -ne 10013) {
            throw 'The actual socket receipt is not Windows access denied.'
        }
        $socketProof += @{ program=$socketPython; role=$socketProgram.name; observation=$observedSocket }
    }
    if ($Phase -ceq 'native') {
        $manifest = Join-Path $Companion 'companion-manifest.json'
        $manifestSha = (Get-FileHash -LiteralPath $manifest -Algorithm SHA256 -ErrorAction Stop).Hash.ToLowerInvariant()
        & $installed -I -B -X utf8 $Helper --product $Product --companion $Companion --evidence (Join-Path $Evidence 'native') --manifest-sha256 $manifestSha 2>&1 |
            Tee-Object (Join-Path $Evidence 'package-native-process.txt')
        if ($LASTEXITCODE -ne 0) { throw 'The candidate package and owned runtime probe failed.' }
        $nativeReportPath = Join-Path $Evidence 'native/qualification.json'
        $nativeReportFile = Get-Item -LiteralPath $nativeReportPath -ErrorAction Stop
        if ($nativeReportFile.PSIsContainer -or $nativeReportFile.Length -gt 2MB -or
            ($nativeReportFile.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw 'The owned native receipt is not an ordinary bounded file.'
        }
        $nativeReport = Get-Content -LiteralPath $nativeReportPath -Raw -Encoding utf8 | ConvertFrom-Json -AsHashtable
        $socketProof = @($nativeReport.native_external_sockets)
        if ($nativeReport.status -cne 'PASS' -or $socketProof.Count -ne 2 -or
            (($socketProof | ForEach-Object { $_.role } | Sort-Object) -join ',') -cne 'companion,installed') {
            throw 'Both held native interpreter socket observations are required.'
        }
        foreach ($row in $socketProof) {
            $expectedProgram = $(if ($row.role -ceq 'installed') { $installed } else { $companionPython })
            if ($row.program -ne $expectedProgram -or $row.observation.external_socket -cne 'DENIED' -or
                $row.observation.winerror -ne 10013) {
                throw 'A held native socket observation differs from its exact interpreter or access-denied result.'
            }
        }
    }
    $tracked = & git --no-replace-objects -C $repository status --porcelain --untracked-files=no
    if ($LASTEXITCODE -ne 0 -or @($tracked).Count -ne 0) { throw 'The package host source changed during execution.' }
} catch {
    $primary = $_
} finally {
    try {
        $after = Get-RequiredPackagePolicy -Programs $programs -RuleNames $owned -RemoteAddresses $remote
        if (($before | ConvertTo-Json -Depth 12 -Compress) -cne ($after | ConvertTo-Json -Depth 12 -Compress)) {
            throw 'The exact active policy changed during this phase.'
        }
    } catch {
        $cleanupErrors.Add('Post-execution policy observation: ' + $_.Exception.Message)
    }
    foreach ($name in $owned) {
        try {
            Remove-NetFirewallRule -PolicyStore PersistentStore -Name $name -ErrorAction Stop
            foreach ($policyStore in @('ActiveStore','PersistentStore')) {
                if (@(Get-NetFirewallRule -PolicyStore $policyStore -Name $name -ErrorAction SilentlyContinue).Count -ne 0) {
                    throw 'The exact owned rule remains in a firewall store.'
                }
            }
        } catch {
            $cleanupErrors.Add('Owned rule cleanup: ' + $_.Exception.Message)
        }
    }
    try {
        $finalProfiles = @(Read-PersistentProfiles)
        if ($null -eq $originalProfiles -or
            ($originalProfiles | ConvertTo-Json -Depth 5 -Compress) -cne ($finalProfiles | ConvertTo-Json -Depth 5 -Compress)) {
            throw 'The original persistent profile states were not preserved.'
        }
    } catch {
        $cleanupErrors.Add('Original profile preservation: ' + $_.Exception.Message)
    }
    try {
        @{ schema='resonance-hymt3-package-egress/1'; phase=$Phase
           source_commit=$SourceCommit; source_tree=$SourceTree
           status=$(if ($null -eq $primary -and $cleanupErrors.Count -eq 0) { 'ENFORCED_BEFORE_AND_AFTER' } else { 'FAIL' })
           before=$before; after=$after; external_sockets=$socketProof; product_admission=$false
           original_persistent_profiles=$originalProfiles; final_persistent_profiles=$finalProfiles
           profiles_modified_by_probe=$false
           primary_error=$(if ($null -eq $primary) { $null } else { [string]$primary })
           cleanup_errors=@($cleanupErrors) } |
           ConvertTo-Json -Depth 12 | Set-Content -LiteralPath (Join-Path $Evidence "package-firewall-$Phase-final.json") -Encoding utf8NoBOM
    } catch {
        $cleanupErrors.Add('Final policy receipt: ' + $_.Exception.Message)
    }
    try {
        @{ schema='resonance-hymt3-package-egress-cleanup/1'; phase=$Phase
           status=$(if ($cleanupErrors.Count -eq 0) { 'PASS' } else { 'FAIL' })
           owned_rule_names=$owned; errors=@($cleanupErrors)
           original_persistent_profiles=$originalProfiles; final_persistent_profiles=$finalProfiles
           profiles_modified_by_probe=$false } |
           ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $Evidence "package-firewall-$Phase-cleanup.json") -Encoding utf8NoBOM
    } catch {
        $cleanupErrors.Add('Cleanup policy receipt: ' + $_.Exception.Message)
    }
}
if ($null -ne $primary) { throw $primary }
if ($cleanupErrors.Count -ne 0) { throw ('Required policy observation or cleanup failed: ' + ($cleanupErrors -join '; ')) }
