[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$Bundle,
    [Parameter(Mandatory=$true)][string]$Evidence,
    [Parameter(Mandatory=$true)][scriptblock]$Action
)
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Path $Evidence -Force | Out-Null
$python = Join-Path $Bundle '.venv/Scripts/python.exe'
$programs = @('runtime/python.exe', 'runtime/pythonw.exe', '.venv/Scripts/python.exe', '.venv/Scripts/pythonw.exe') | ForEach-Object { [System.IO.Path]::GetFullPath((Join-Path $Bundle $_)) }
foreach ($program in $programs) {
    if (!(Test-Path -LiteralPath $program -PathType Leaf)) { throw 'A firewall-covered interpreter is missing.' }
}
# The supported Any keyword avoids the rejected composite address list.
# Actual complete loopback contracts must pass under this same boundary before setup.
$addresses = @('Any')
$prefix = 'CARR-res09-managed-' + [guid]::NewGuid().ToString('N')
$rules = @()
$profilesBefore = @(Get-NetFirewallProfile -ErrorAction Stop | Select-Object Name, Enabled)
if ($profilesBefore.Count -ne 3) { throw 'Cannot snapshot all Windows Firewall profiles.' }
$runFailure = $null
$cleanupErrors = @()
function Save-ActiveBoundary([string]$Path) {
    $profiles = @(Get-NetFirewallProfile -ErrorAction Stop)
    if ($profiles.Count -ne 3 -or @($profiles | Where-Object { $_.Enabled -ne 'True' }).Count -ne 0) { throw 'Windows Firewall profiles are not all active.' }
    $active = @(Get-NetFirewallRule -PolicyStore ActiveStore -Name $rules -ErrorAction Stop)
    if ($active.Count -ne $programs.Count -or @($active | Where-Object { $_.Enabled -ne 'True' -or $_.Direction -ne 'Outbound' -or $_.Action -ne 'Block' -or $_.Profile -ne 'Any' }).Count -ne 0) { throw 'Owned outbound rules are not active.' }
    $observedPrograms = @($active | Get-NetFirewallApplicationFilter -ErrorAction Stop | Select-Object -ExpandProperty Program | ForEach-Object { [System.IO.Path]::GetFullPath($_) })
    if (@(Compare-Object ($programs | Sort-Object) ($observedPrograms | Sort-Object)).Count -ne 0) { throw 'Outbound rules cover different executables.' }
    foreach ($rule in $active) {
        $filter = $rule | Get-NetFirewallAddressFilter -ErrorAction Stop
        if (@(Compare-Object ($addresses | Sort-Object) (@($filter.RemoteAddress) | Sort-Object)).Count -ne 0) { throw 'The outbound address boundary differs.' }
    }
    @{ status='PASS'; profiles_enabled=@($profiles.Name); owned_rule_names=$rules; programs=$observedPrograms; blocked_remote_addresses=$addresses; allowed_inference_origin='http://127.0.0.1:5091'; scope='owned Python interpreters on disposable hosted Windows'; boundary_script_sha256=(Get-FileHash -LiteralPath $PSCommandPath -Algorithm SHA256).Hash.ToLowerInvariant() } | ConvertTo-Json -Depth 6 | Set-Content -Encoding utf8 $Path
}
try {
    Set-NetFirewallProfile -Profile Domain, Private, Public -Enabled True -ErrorAction Stop
    foreach ($program in $programs) {
        $rule = $prefix + '-' + $rules.Count
        $rules += $rule
        New-NetFirewallRule -Name $rule -DisplayName $rule -Direction Outbound -Action Block -Program $program -RemoteAddress $addresses -Profile Any -Enabled True -ErrorAction Stop | Out-Null
    }
    Save-ActiveBoundary (Join-Path $Evidence 'firewall-before.json')
    $egressCheck = @'
import json, socket, sys
try:
    connection = socket.create_connection(('1.1.1.1', 443), timeout=3)
except OSError as error:
    print(json.dumps({'status': 'REFUSED', 'program': sys.executable,
                      'address': '1.1.1.1:443', 'error_type': type(error).__name__}))
else:
    connection.close()
    raise RuntimeError('The firewall-covered interpreter reached a non-loopback address.')
'@
    $checks = @()
    foreach ($probePython in @((Join-Path $Bundle 'runtime/python.exe'), $python)) {
        $negative = $egressCheck | & $probePython -I -B -X utf8 - 2>&1
        if ($LASTEXITCODE -ne 0) {
            $negative | Out-File -Encoding utf8 (Join-Path $Evidence 'outbound-negative-failure.log') -Append
            throw 'Non-loopback negative control failed.'
        }
        $checked = ($negative -join [Environment]::NewLine) | ConvertFrom-Json
        if ($checked.status -ne 'REFUSED') { throw 'Missing negative control refusal.' }
        $checks += $checked
    }
    @{status='REFUSED'; checks=$checks} | ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 (Join-Path $Evidence 'outbound-negative-control.json')
    & $Action $python $Evidence
    Save-ActiveBoundary (Join-Path $Evidence 'firewall-after.json')
} catch {
    $runFailure = $_
} finally {
    foreach ($rule in $rules) {
        try { Remove-NetFirewallRule -Name $rule -ErrorAction Stop } catch { $cleanupErrors += $_.Exception.Message }
    }
    foreach ($profile in $profilesBefore) {
        try { Set-NetFirewallProfile -Profile $profile.Name -Enabled $profile.Enabled -ErrorAction Stop } catch { $cleanupErrors += $_.Exception.Message }
    }
    try {
        $remaining = @(Get-NetFirewallRule -ErrorAction Stop | Where-Object { $_.Name.StartsWith($prefix, [System.StringComparison]::Ordinal) })
        if ($remaining.Count -ne 0) { $cleanupErrors += 'Owned firewall rules remain after cleanup.' }
        $profilesAfter = @(Get-NetFirewallProfile -ErrorAction Stop | Select-Object Name, Enabled)
        if (@(Compare-Object $profilesBefore $profilesAfter -Property Name, Enabled).Count -ne 0) { $cleanupErrors += 'Original firewall profile state was not restored.' }
    } catch { $cleanupErrors += $_.Exception.Message }
    @{ status=$(if ($cleanupErrors.Count -eq 0) { 'PASS' } else { 'FAIL' }); removed_rule_names=$rules; profiles_before=$profilesBefore; errors=$cleanupErrors } | ConvertTo-Json -Depth 5 | Set-Content -Encoding utf8 (Join-Path $Evidence 'firewall-cleanup.json')
}
if ($runFailure) { throw $runFailure }
if ($cleanupErrors.Count -ne 0) { throw 'Owned firewall cleanup did not complete.' }
