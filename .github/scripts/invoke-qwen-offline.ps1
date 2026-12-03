param(
    [Parameter(Mandatory=$true)][string]$HostPython,
    [Parameter(Mandatory=$true)][string]$Diagnostic,
    [Parameter(Mandatory=$true)][string]$Product,
    [Parameter(Mandatory=$true)][string]$Companion,
    [Parameter(Mandatory=$true)][string]$ManifestSHA256,
    [Parameter(Mandatory=$true)][string]$Evidence,
    [Parameter(Mandatory=$true)][string]$ReportDirectory
)
$ErrorActionPreference = 'Stop'
$nativePython = Join-Path $Companion 'runtime/python.exe'
$probe = Join-Path $Diagnostic 'carr-library/scripts/windows_qwen_companion_smoke.py'
$programs = @($HostPython, $nativePython, (Join-Path $Companion 'runtime/pythonw.exe'),
    (Join-Path $Companion 'server/llama-server.exe')) |
    ForEach-Object { (Resolve-Path -LiteralPath $_ -ErrorAction Stop).Path } | Select-Object -Unique
if ((Get-Service MpsSvc).Status -ne 'Running') { throw 'Windows Firewall must be running.' }
$profiles = @(Get-NetFirewallProfile -PolicyStore ActiveStore)
if ($profiles.Count -ne 3 -or @($profiles | Where-Object { $_.Enabled -ne 'True' }).Count -ne 0) {
    throw 'Every active Windows Firewall profile must be enabled.'
}
# Numeric localhost remains usable; every non-loopback IPv4/IPv6 destination
# is denied for both actual inference and the installed client processes.
$outside = @('0.0.0.0-126.255.255.255', '128.0.0.0-255.255.255.255',
    '::2-ffff:ffff:ffff:ffff:ffff:ffff:ffff:ffff')
function Get-RequiredQwenPolicy {
    param([string[]]$Programs, [string[]]$RuleNames, [string[]]$RemoteAddresses)
    if ((Get-Service MpsSvc).Status -ne 'Running') { throw 'Windows Firewall stopped during qualification.' }
    $active = @(Get-NetFirewallProfile -PolicyStore ActiveStore)
    if ($active.Count -ne 3 -or @($active | Where-Object { $_.Enabled -ne 'True' }).Count -ne 0) {
        throw 'An active Windows Firewall profile is no longer enabled.'
    }
    if ($Programs.Count -ne $RuleNames.Count) { throw 'The owned firewall program inventory changed.' }
    $observed = @()
    for ($index = 0; $index -lt $Programs.Count; $index++) {
        $rules = @(Get-NetFirewallRule -PolicyStore ActiveStore -Name $RuleNames[$index] -ErrorAction Stop)
        if ($rules.Count -ne 1) { throw 'The exact owned firewall rule is missing or ambiguous.' }
        $rule = $rules[0]
        $application = $rule | Get-NetFirewallApplicationFilter -ErrorAction Stop
        $addresses = @(($rule | Get-NetFirewallAddressFilter -ErrorAction Stop).RemoteAddress)
        if ($rule.Enabled -ne 'True' -or $rule.Direction -ne 'Outbound' -or $rule.Action -ne 'Block' -or $application.Program -ne $Programs[$index]) {
            throw 'The observed native egress rule differs from its required program.'
        }
        if (@(Compare-Object ($RemoteAddresses | Sort-Object) ($addresses | Sort-Object)).Count -ne 0) {
            throw 'The observed egress rule differs from the exact non-loopback ranges.'
        }
        $observed += @{ name=$rule.Name; program=$application.Program; enabled=[string]$rule.Enabled
                        direction=[string]$rule.Direction; action=[string]$rule.Action; remote_address=$addresses }
    }
    return @{ active_profiles=@($active | Sort-Object Name | ForEach-Object { @{name=$_.Name; enabled=[string]$_.Enabled} })
              programs=$observed }
}
$group = 'Resonance Qwen ' + [guid]::NewGuid().ToString('N')
$owned = @()
$rows = @()
try {
    foreach ($program in $programs) {
        $name = 'Resonance-Qwen-' + [guid]::NewGuid().ToString('N')
        New-NetFirewallRule -Name $name -DisplayName $name -Group $group -Direction Outbound -Program $program -RemoteAddress $outside -Action Block -Profile Any -Enabled True | Out-Null
        $owned += $name
        $rule = Get-NetFirewallRule -PolicyStore ActiveStore -Name $name -ErrorAction Stop
        $application = $rule | Get-NetFirewallApplicationFilter -ErrorAction Stop
        $addresses = @(($rule | Get-NetFirewallAddressFilter -ErrorAction Stop).RemoteAddress)
        if ($rule.Enabled -ne 'True' -or $rule.Direction -ne 'Outbound' -or $rule.Action -ne 'Block' -or $application.Program -ne $program) {
            throw 'The active egress rule differs from its exact required program.'
        }
        if (@(Compare-Object ($outside | Sort-Object) ($addresses | Sort-Object)).Count -ne 0) {
            throw 'The active egress rule differs from the exact non-loopback ranges.'
        }
        $rows += @{ program=$program; enabled=[string]$rule.Enabled; direction=[string]$rule.Direction; action=[string]$rule.Action; remote_address=$addresses }
    }
    $socketCode = @'
import json, socket
value = socket.socket()
value.settimeout(3)
try:
    value.connect(("1.1.1.1", 443))
except OSError as error:
    print(json.dumps({"external_socket": "DENIED", "errno": error.errno, "winerror": getattr(error, "winerror", None)}))
else:
    raise SystemExit("An external socket succeeded despite the required firewall.")
finally:
    value.close()
'@
    & $nativePython -I -S -B -X utf8 -c $socketCode 2>&1 | Tee-Object (Join-Path $ReportDirectory 'external-socket.txt')
    if ($LASTEXITCODE -ne 0) { throw 'The actual external socket denial failed.' }
    $before = Get-RequiredQwenPolicy -Programs $programs -RuleNames $owned -RemoteAddresses $outside
    @{ schema='resonance-qwen-native-egress/1'; status='ENFORCED_BEFORE'; product_sha='0eb9fa05721885e83b79dd007ed70ddc49909e71'
       observed=$before; actual_external_socket='DENIED'; loopback='ALLOWED' } |
       ConvertTo-Json -Depth 10 | Set-Content -Encoding utf8 (Join-Path $ReportDirectory 'firewall-before.json')
    & $HostPython -I -B -X utf8 $probe --companion $Companion --evidence $Evidence --product $Product --manifest-sha256 $ManifestSHA256 2>&1 |
        Tee-Object (Join-Path $ReportDirectory 'native-qualification.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Actual Windows Qwen qualification failed.' }
    $after = Get-RequiredQwenPolicy -Programs $programs -RuleNames $owned -RemoteAddresses $outside
    if (($before.active_profiles | ConvertTo-Json -Compress) -cne ($after.active_profiles | ConvertTo-Json -Compress)) {
        throw 'The active Windows Firewall profile set changed during native qualification.'
    }
    @{ schema='resonance-qwen-native-egress/1'; status='ENFORCED_BEFORE_AND_AFTER'
       product_sha='0eb9fa05721885e83b79dd007ed70ddc49909e71'
       before=$before; after=$after; actual_external_socket='DENIED'; loopback='ALLOWED' } |
       ConvertTo-Json -Depth 10 | Set-Content -Encoding utf8 (Join-Path $ReportDirectory 'firewall.json')
} finally {
    $cleanupErrors = @()
    foreach ($name in $owned) {
        try {
            Remove-NetFirewallRule -Name $name -ErrorAction Stop
        } catch {
            $cleanupErrors += @{ name=$name; error=$_.Exception.Message }
        }
    }
    @{ status=$(if ($cleanupErrors.Count -eq 0) { 'PASS' } else { 'FAIL' })
       owned_rule_names=$owned; errors=$cleanupErrors } |
       ConvertTo-Json -Depth 6 | Set-Content -Encoding utf8 (Join-Path $ReportDirectory 'firewall-cleanup.json')
    if ($cleanupErrors.Count -ne 0) { throw 'An owned Qwen firewall rule could not be removed.' }
}
