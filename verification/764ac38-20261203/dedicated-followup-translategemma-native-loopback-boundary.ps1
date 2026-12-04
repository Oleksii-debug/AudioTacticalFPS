# Exact numeric loopback boundary for the already-owned stock Qwen session.
param(
  [Parameter(Mandatory=$true)][ValidateSet('Apply','Check','Cleanup')][string]$Action,
  [Parameter(Mandatory=$true)][string]$Config
)
$ErrorActionPreference = 'Stop'
$Config = (Resolve-Path -LiteralPath $Config).Path
$raw = [System.IO.File]::ReadAllBytes($Config)
if ($raw.Length -lt 1 -or $raw.Length -gt 65536) { throw 'Firewall configuration size differs.' }
$configHash = (Get-FileHash -LiteralPath $Config -Algorithm SHA256).Hash.ToLowerInvariant()
$c = [System.Text.Encoding]::UTF8.GetString($raw) | ConvertFrom-Json
if ($c.schema -ne 1 -or $c.group -notmatch '^resonance-qwen64-[0-9a-f]{32}$') { throw 'Unexpected owned firewall configuration.' }
$programs = @($c.programs)
$addresses = @('0.0.0.0/2','64.0.0.0/3','96.0.0.0/4','112.0.0.0/5','120.0.0.0/6',
  '124.0.0.0/7','126.0.0.0/8','128.0.0.0/1','::/1','8000::/1')
if ($programs.Count -lt 2 -or $programs.Count -gt 64) { throw 'Unexpected owned program count.' }
$normalized = @()
foreach ($program in $programs) {
  if ($program -isnot [string] -or $program -notmatch '^[A-Za-z]:\\' -or
      $program.StartsWith('\\') -or $program.Split('\').Contains('..')) { throw 'Use exact local program paths.' }
  $normalized += [System.IO.Path]::GetFullPath($program)
}
if (@($normalized | Sort-Object -Unique).Count -ne $programs.Count) { throw 'Duplicate owned program.' }
$programs = $normalized
$statePath = Join-Path ([System.IO.Path]::GetDirectoryName($Config)) 'firewall-state.json'
$names = @(for ($i = 0; $i -lt $programs.Count; $i++) { $c.group + '-' + $i })
function Save-NewJson([string]$Path, $Value) {
  $stream = [System.IO.File]::Open($Path, [System.IO.FileMode]::CreateNew,
    [System.IO.FileAccess]::Write, [System.IO.FileShare]::None)
  try {
    $encoded = [System.Text.UTF8Encoding]::new($false).GetBytes(($Value | ConvertTo-Json -Depth 12 -Compress) + [char]10)
    $stream.Write($encoded, 0, $encoded.Length)
    $stream.Flush($true)
  } finally { $stream.Dispose() }
}
function Observe-Boundary {
  $profiles = @(Get-NetFirewallProfile -ErrorAction Stop)
  if ($profiles.Count -ne 3 -or @($profiles | Where-Object { $_.Enabled -ne 'True' }).Count) {
    throw 'All three Windows Firewall profiles must remain active.'
  }
  $active = @(Get-NetFirewallRule -PolicyStore ActiveStore -Name $names -ErrorAction Stop)
  if ($active.Count -ne $programs.Count) { throw 'Owned rule inventory changed.' }
  $rows = @()
  for ($i = 0; $i -lt $names.Count; $i++) {
    $rule = @($active | Where-Object { $_.Name -eq $names[$i] })
    if ($rule.Count -ne 1 -or $rule[0].Enabled -ne 'True' -or
        $rule[0].Direction -ne 'Outbound' -or $rule[0].Action -ne 'Block') {
      throw 'An exact owned outbound rule is not active.'
    }
    $program = @($rule | Get-NetFirewallApplicationFilter -ErrorAction Stop)
    $address = @($rule | Get-NetFirewallAddressFilter -ErrorAction Stop)
    if ($program.Count -ne 1 -or $address.Count -ne 1 -or
        [System.IO.Path]::GetFullPath($program[0].Program) -ine $programs[$i]) {
      throw 'An owned rule names another executable.'
    }
    $observed = @($address[0].RemoteAddress)
    if ($observed.Count -lt 1 -or $observed.Count -gt 64 -or
        @($observed | Where-Object { $_ -isnot [string] -or $_.Length -gt 128 }).Count) {
      throw 'The native address readback exceeds its bound.'
    }
    $rows += @{ name=$names[$i]; program=$programs[$i]; direction='Outbound';
      action='Block'; enabled=$true; expected=$addresses; observed=$observed }
  }
  return @{ status='PASS'; config_sha256=$configHash; group=$c.group;
    profiles_enabled=@($profiles.Name); rules=$rows; origin='http://127.0.0.1:18092';
    scope='Exact owned executable rules; numeric address sets are independently verified by the existing Python helper.' }
}
$result = $null
if ($Action -eq 'Apply') {
  if (Test-Path -LiteralPath $statePath) { throw 'Owned firewall state already exists.' }
  if (@(Get-NetFirewallRule -Name ($c.group + '*') -ErrorAction SilentlyContinue).Count) { throw 'Owned rule names already exist.' }
  foreach ($program in $programs) {
    if (-not (Test-Path -LiteralPath $program -PathType Leaf)) { throw 'A selected owned executable is missing before launch.' }
  }
  $profilesBefore = @(Get-NetFirewallProfile -ErrorAction Stop | ForEach-Object {
    @{ Name=$_.Name; Enabled=[string]$_.Enabled }
  })
  if ($profilesBefore.Count -ne 3) { throw 'Unexpected firewall profile inventory.' }
  Save-NewJson $statePath @{ schema=1; config_sha256=$configHash; group=$c.group;
    names=$names; programs=$programs; profiles_before=$profilesBefore }
  Set-NetFirewallProfile -Profile Domain,Private,Public -Enabled True -ErrorAction Stop
  for ($i = 0; $i -lt $names.Count; $i++) {
    New-NetFirewallRule -Name $names[$i] -DisplayName $names[$i] -Group $c.group -Direction Outbound -Action Block -Program $programs[$i] -RemoteAddress $addresses -Profile Any -Enabled True -ErrorAction Stop | Out-Null
  }
  $result = Observe-Boundary
} elseif ($Action -eq 'Check') {
  if (-not (Test-Path -LiteralPath $statePath -PathType Leaf)) { throw 'Owned firewall state is missing.' }
  $state = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
  if ($state.config_sha256 -cne $configHash -or $state.group -cne $c.group) { throw 'Owned firewall state changed.' }
  $result = Observe-Boundary
} else {
  $errors = @()
  if (Test-Path -LiteralPath $statePath -PathType Leaf) {
    $state = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
    if ($state.config_sha256 -cne $configHash -or $state.group -cne $c.group -or
        @(Compare-Object @($state.names) $names).Count) { throw 'Refuse cleanup of a different owner.' }
    foreach ($name in $names) {
      try {
        $existing = @(Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue)
        if ($existing.Count) { $existing | Remove-NetFirewallRule -ErrorAction Stop }
      } catch { $errors += $_.Exception.Message }
    }
    foreach ($profile in $state.profiles_before) {
      try { Set-NetFirewallProfile -Profile $profile.Name -Enabled $profile.Enabled -ErrorAction Stop }
      catch { $errors += $_.Exception.Message }
    }
    $remaining = @(Get-NetFirewallRule -Name ($c.group + '*') -ErrorAction SilentlyContinue)
    if ($remaining.Count) { $errors += 'Owned firewall rules remain.' }
    $profilesAfter = @(Get-NetFirewallProfile -ErrorAction Stop)
    foreach ($profile in $state.profiles_before) {
      $matching = @($profilesAfter | Where-Object { $_.Name -eq $profile.Name })
      if ($matching.Count -ne 1 -or [string]$matching[0].Enabled -cne $profile.Enabled) {
        $errors += 'An original firewall profile was not restored.'
      }
    }
  }
  $result = @{ status=$(if ($errors.Count) {'FAIL'} else {'PASS'});
    config_sha256=$configHash; group=$c.group; removed_rule_names=$names; errors=$errors }
}
$receipt = Join-Path ([System.IO.Path]::GetDirectoryName($Config)) ('firewall-' + $Action.ToLowerInvariant() + '-' + [Guid]::NewGuid().ToString('N') + '.json')
Save-NewJson $receipt $result
$result | ConvertTo-Json -Depth 12 -Compress
if ($result.status -ne 'PASS') { throw 'Owned firewall cleanup failed; original receipt retained.' }
