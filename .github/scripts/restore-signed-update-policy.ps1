param(
  [Parameter(Mandatory=$true)][string]$Work,
  [Parameter(Mandatory=$true)][string]$RequestSha256
)
$ErrorActionPreference='Stop'
$Work=[IO.Path]::GetFullPath($Work)
$path=Join-Path $Work 'evidence/ca/cleanup-request.json'
$item=Get-Item -LiteralPath $path -Force -ErrorAction Stop
if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $item.Length -gt 262144) {
  throw 'Use the admitted ordinary bounded restoration record.'
}
$raw=[IO.File]::ReadAllBytes($path)
$algorithm=[Security.Cryptography.SHA256]::Create()
try { $actual=[Convert]::ToHexString($algorithm.ComputeHash($raw)).ToLowerInvariant() }
finally { $algorithm.Dispose() }
if ($RequestSha256 -cnotmatch '^[0-9a-f]{64}$' -or $actual -cne $RequestSha256 -or $raw.Length -ne $item.Length) {
  throw 'The independently admitted platform restoration bytes changed.'
}
$value=[Text.Encoding]::UTF8.GetString($raw) | ConvertFrom-Json
if ($value.schema -cne 'resonance-installed-update-owned-restoration/1' -or
    $value.source_commit -cne $env:PRODUCT_SHA -or $value.source_tree -cne $env:PRODUCT_TREE -or
    $value.tooling_commit -cne $env:GITHUB_SHA -or $value.platform_blob -cne $env:PLATFORM_BLOB -or
    $value.consent_helper_blob -cne $env:CONSENT_BLOB -or $value.fixture_sha256 -cne $env:UPDATE_NATIVE_FIXTURE_SHA256) {
  throw 'The restoration record belongs to another exact owned driver.'
}
$expected=@('runtime/python.exe','runtime/pythonw.exe','.venv/Scripts/python.exe','.venv/Scripts/pythonw.exe') |
  ForEach-Object { [IO.Path]::GetFullPath((Join-Path (Join-Path $Work 'bundle') $_)) }
$rules=@($value.platform.rules); $programs=@($value.platform.programs); $profiles=@($value.platform.original_profiles)
if ($rules.Count -ne 4 -or @($rules | Select-Object -Unique).Count -ne 4 -or $programs.Count -ne 4 -or
    @($rules | Where-Object { $_ -cnotmatch '^resonance-update-native-[0-9a-f]{32}$' }).Count -ne 0 -or
    $profiles.Count -ne 3 -or
    @(Compare-Object @('Domain','Private','Public') @($profiles | ForEach-Object { [string]$_.name })).Count -ne 0 -or
    @($profiles | Where-Object { [string]$_.enabled -cnotin @('True','False','NotConfigured') }).Count -ne 0) {
  throw 'Only the complete original owned rule/profile record may be restored.'
}
for ($index=0; $index -lt 4; $index++) {
  if ([IO.Path]::GetFullPath($programs[$index]) -ine $expected[$index]) {
    throw 'A restoration record names another executable.'
  }
}
$errors=[Collections.Generic.List[string]]::new()
foreach ($index in 0..3) {
  try {
    $existing=@(Get-NetFirewallRule -PolicyStore PersistentStore -ErrorAction Stop | Where-Object { $_.Name -ceq $rules[$index] })
    if ($existing.Count -gt 1) { throw 'The exact owned rule is ambiguous.' }
    if ($existing.Count -eq 1) {
      $rule=$existing[0]
      $application=$rule | Get-NetFirewallApplicationFilter -ErrorAction Stop
      $address=$rule | Get-NetFirewallAddressFilter -ErrorAction Stop
      $port=$rule | Get-NetFirewallPortFilter -ErrorAction Stop
      if ($application.Program -ine $expected[$index] -or $rule.Direction -cne 'Outbound' -or
          $rule.Action -cne 'Block' -or [string]$rule.Profile -cne 'Any' -or
          (@($address.LocalAddress) -join ',') -cne 'Any' -or
          (@($address.RemoteAddress) -join ',') -cne 'Any' -or
          [string]$port.Protocol -cne 'Any' -or (@($port.LocalPort) -join ',') -cne 'Any' -or
          (@($port.RemotePort) -join ',') -cne 'Any') {
        throw 'Preserve an ambiguous rule whose actual program or scope changed.'
      }
      Remove-NetFirewallRule -PolicyStore PersistentStore -Name $rules[$index] -ErrorAction Stop
    }
  } catch { $errors.Add('Owned rule: ' + $_.Exception.Message) }
}
foreach ($profile in $profiles) {
  try { Set-NetFirewallProfile -Profile ([string]$profile.name) -Enabled ([string]$profile.enabled) -ErrorAction Stop }
  catch { $errors.Add('Original profile: ' + $_.Exception.Message) }
}
$restored=$null
try {
  $active=@(Get-NetFirewallRule -PolicyStore ActiveStore -ErrorAction Stop | Where-Object { $_.Name -in $rules })
  $persistent=@(Get-NetFirewallRule -PolicyStore PersistentStore -ErrorAction Stop | Where-Object { $_.Name -in $rules })
  if ($active.Count -ne 0 -or $persistent.Count -ne 0) { throw 'An exact owned rule remains after restoration.' }
  $restored=@(Get-NetFirewallProfile -PolicyStore PersistentStore -ErrorAction Stop |
    ForEach-Object { @{ name=[string]$_.Name; enabled=[string]$_.Enabled } })
  $wanted=@($profiles | ForEach-Object { [string]$_.name + ':' + [string]$_.enabled } | Sort-Object)
  $actual=@($restored | ForEach-Object { [string]$_.name + ':' + [string]$_.enabled } | Sort-Object)
  if (($wanted -join ',') -cne ($actual -join ',')) { throw 'The complete original persistent profile states differ.' }
} catch { $errors.Add('Independent policy readback: ' + $_.Exception.Message) }
$report=@{
  schema='resonance-installed-update-owned-policy-restoration/1'
  source_commit=$env:PRODUCT_SHA; source_tree=$env:PRODUCT_TREE; tooling_commit=$env:GITHUB_SHA
  request_sha256=$RequestSha256; original_profiles=$profiles; restored_profiles=$restored
  owned_rule_names=$rules; errors=@($errors)
  status=$(if ($errors.Count -eq 0) {'PASS'} else {'FAIL'})
}
$destination=Join-Path $Work 'evidence/ca/independent-firewall.json'
$bytes=[Text.UTF8Encoding]::new($false).GetBytes(($report | ConvertTo-Json -Depth 10))
$stream=[IO.File]::Open($destination,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
try { $stream.Write($bytes,0,$bytes.Length); $stream.Flush($true) }
finally { $stream.Dispose() }
if ($errors.Count -ne 0) { throw ('Independent original-policy restoration failed: ' + ($errors -join '; ')) }
