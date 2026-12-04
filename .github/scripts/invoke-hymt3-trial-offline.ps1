param(
    [Parameter(Mandatory=$true)][string]$HostPython,
    [Parameter(Mandatory=$true)][string]$Product,
    [Parameter(Mandatory=$true)][string]$Helper,
    [Parameter(Mandatory=$true)][string]$Work
)
$ErrorActionPreference = 'Stop'
$Phase = 'trial'
$SourceCommit = '8090f6d3b5edfff9bbc0870c8898456e9a6fe815'
$SourceTree = '9df4b94b3ddb2e6f8decfc8be7c18bec17c9198e'
$evidence = Join-Path $Work 'evidence'
$server = Join-Path $Work 'Кандидат Hy-MT3 — Ω/server/llama-server.exe'
$programs = @($HostPython, $server) | ForEach-Object { (Resolve-Path -LiteralPath $_ -ErrorAction Stop).Path }
if (@($programs | Select-Object -Unique).Count -ne 2) { throw 'The two exact trial executables are required.' }
$outside = @('0.0.0.0-126.255.255.255', '128.0.0.0-255.255.255.255',
    '::2-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff')
function Get-RequiredTrialPolicy {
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
            throw 'The observed egress rule differs from the exact non-loopback ranges.'
        }
        $observed += @{ name=$rule.Name; program=$application.Program; enabled=[string]$rule.Enabled
                        direction=[string]$rule.Direction; action=[string]$rule.Action; profile=[string]$rule.Profile; remote_address=$addresses
                        local_address=@($addressFilter.LocalAddress); protocol=[string]$ports.Protocol
                        local_port=@($ports.LocalPort); remote_port=@($ports.RemotePort) }
    }
    return @{ firewall_service=[string](Get-Service MpsSvc).Status; active_profiles=@($active | Sort-Object Name | ForEach-Object { @{name=$_.Name; enabled=[string]$_.Enabled} })
              programs=$observed }
}

$owned = @()
$before = $null
$after = $null
$primary = $null
$socketProof = @()
$cleanupErrors = [System.Collections.Generic.List[string]]::new()
$group = 'Resonance Hy-MT3 fixed trial ' + [guid]::NewGuid().ToString('N')
try {
    foreach ($program in $programs) {
        $name = 'resonance-hymt3-fixed-trial-' + [guid]::NewGuid().ToString('N')
        New-NetFirewallRule -Name $name -DisplayName $name -Group $group -Direction Outbound -Program $program -RemoteAddress $outside -Action Block -Profile Any -Enabled True -ErrorAction Stop | Out-Null
        $owned += $name
    }
    $before = Get-RequiredTrialPolicy -Programs $programs -RuleNames $owned -RemoteAddresses $outside
    @{ schema='resonance-hymt3-trial-egress/1'; status='ENFORCED_BEFORE'
       source_commit=$SourceCommit; source_tree=$SourceTree; observed=$before } |
       ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $evidence 'trial-firewall-before.json') -Encoding utf8NoBOM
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
        raise SystemExit("The socket did not fail with the required Windows access-denied result.")
else:
    raise SystemExit("An external socket succeeded despite the required firewall.")
finally:
    value.close()
'@
    $socketRows = @(& $HostPython -I -S -B -X utf8 -c $socketCode 2>&1)
    $socketExit = $LASTEXITCODE
    $socketRows | Tee-Object (Join-Path $evidence 'external-socket.txt')
    if ($socketExit -ne 0) { throw 'Actual native non-loopback denial failed.' }
    $socketProof += (($socketRows -join [Environment]::NewLine) | ConvertFrom-Json -AsHashtable)
    & $HostPython -I -B -X utf8 $Helper run --product $Product --work $Work 2>&1 |
        Tee-Object (Join-Path $evidence 'trial-process.log')
    if ($LASTEXITCODE -ne 0) { throw 'The fixed native translation investigation did not complete.' }
} catch {
    $primary = $_
} finally {
    try {
        $after = Get-RequiredTrialPolicy -Programs $programs -RuleNames $owned -RemoteAddresses $outside
        if (($before | ConvertTo-Json -Depth 10 -Compress) -cne ($after | ConvertTo-Json -Depth 10 -Compress)) {
            throw 'The exact active policy changed during this native phase.'
        }
    } catch {
        $cleanupErrors.Add('Post-execution policy observation: ' + $_.Exception.Message)
    }
    foreach ($name in $owned) {
        try {
            Remove-NetFirewallRule -Name $name -ErrorAction Stop
            if (@(Get-NetFirewallRule -PolicyStore ActiveStore -Name $name -ErrorAction SilentlyContinue).Count -ne 0 -or
                @(Get-NetFirewallRule -PolicyStore PersistentStore -Name $name -ErrorAction SilentlyContinue).Count -ne 0) {
                throw 'The exact owned rule remains active.'
            }
        } catch {
            $cleanupErrors.Add('Owned rule cleanup: ' + $_.Exception.Message)
        }
    }
    try {
        @{ schema='resonance-hymt3-trial-egress/1'; source_commit=$SourceCommit; source_tree=$SourceTree
           status=$(if ($null -eq $primary -and $cleanupErrors.Count -eq 0) { 'ENFORCED_BEFORE_AND_AFTER' } else { 'FAIL' })
           before=$before; after=$after; external_sockets=$socketProof; product_admission=$false
           primary_error=$(if ($null -eq $primary) { $null } else { [string]$primary })
           cleanup_errors=@($cleanupErrors) } |
           ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $evidence 'trial-firewall.json') -Encoding utf8NoBOM
    } finally {
        @{ status=$(if ($cleanupErrors.Count -eq 0) { 'PASS' } else { 'FAIL' })
           owned_rule_names=$owned; errors=@($cleanupErrors) } |
           ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $evidence 'trial-firewall-cleanup.json') -Encoding utf8NoBOM
    }
}
if ($null -ne $primary) { throw $primary }
if ($cleanupErrors.Count -ne 0) { throw ('Required policy observation or cleanup failed: ' + ($cleanupErrors -join '; ')) }
