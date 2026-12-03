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
    @{ schema='resonance-qwen-native-egress/1'; status='ENFORCED'; product_sha='0eb9fa05721885e83b79dd007ed70ddc49909e71'
       active_profiles=$profiles.Name; programs=$rows; actual_external_socket='DENIED'; loopback='ALLOWED' } |
       ConvertTo-Json -Depth 8 | Set-Content -Encoding utf8 (Join-Path $ReportDirectory 'firewall.json')
    & $HostPython -I -B -X utf8 $probe --companion $Companion --evidence $Evidence --product $Product --manifest-sha256 $ManifestSHA256 2>&1 |
        Tee-Object (Join-Path $ReportDirectory 'native-qualification.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Actual Windows Qwen qualification failed.' }
} finally {
    foreach ($name in $owned) {
        Remove-NetFirewallRule -Name $name -ErrorAction Stop
    }
}
