# Actual source reference and installed CORE observations on the moved NeMo owner pack.
param(
  [Parameter(Mandatory=$true)][string]$ApplicationCheckout,
  [Parameter(Mandatory=$true)][string]$QualificationRoot,
  [Parameter(Mandatory=$true)][string]$QualificationCommit,
  [Parameter(Mandatory=$true)][string]$CoreWork,
  [Parameter(Mandatory=$true)][string]$CoreEvidence,
  [Parameter(Mandatory=$true)][string]$QAWork,
  [Parameter(Mandatory=$true)][string]$QAHash,
  [Parameter(Mandatory=$true)][string]$PackRoot,
  [Parameter(Mandatory=$true)][string]$PackReceipt,
  [Parameter(Mandatory=$true)][string]$Evidence
)
$ErrorActionPreference = 'Stop'
foreach ($name in @('ApplicationCheckout','QualificationRoot','CoreWork','CoreEvidence','QAWork','PackRoot','PackReceipt','Evidence')) {
  Set-Variable -Name $name -Value ((Resolve-Path -LiteralPath (Get-Variable -Name $name -ValueOnly)).Path)
}
if ($QAHash -notmatch '^[0-9a-f]{64}$') { throw 'Require the exact prepared QA manifest hash.' }
$project = Join-Path $ApplicationCheckout 'carr-library'
$bundle = Join-Path $CoreWork 'prepared'
$installed = Join-Path $bundle '.venv/Scripts/python.exe'
$core = Get-Content -LiteralPath (Join-Path $CoreEvidence 'core-state.json') -Raw | ConvertFrom-Json
if ($core.status -ne 'READY' -or $core.application_commit -ne '52d8e377992ac68c86cf598cdc3f69d15e66c726' -or
    $core.application_tree -ne 'c9abece6d9dd8a49a3280aff2ab9ad623427b492' -or
    [System.IO.Path]::GetFullPath($core.bundle) -cne [System.IO.Path]::GetFullPath($bundle)) {
  throw 'The sealed current CORE preparation is not ready.'
}
$relativeExe = 'runtime/nemo-speech-0.3.1-windows-x86_64-cpu/bin/nemo-speech.exe'
$qaExe = Join-Path (Join-Path $QAWork 'pack') $relativeExe
$movedExe = Join-Path (Join-Path $PackRoot 'moved-companion') $relativeExe
$programs = @()
foreach ($relative in @('runtime/python.exe','runtime/pythonw.exe','.venv/Scripts/python.exe','.venv/Scripts/pythonw.exe')) {
  $programs += Join-Path $bundle $relative
}
$programs += @($qaExe,$movedExe)
$programs = @($programs | ForEach-Object { [System.IO.Path]::GetFullPath($_) } | Sort-Object -Unique)
if ($programs.Count -ne 6) { throw 'The exact CORE/QA/moved NeMo program inventory changed.' }
foreach ($program in $programs) {
  if (-not (Test-Path -LiteralPath $program -PathType Leaf)) { throw 'An admitted native program is missing.' }
}
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONUNBUFFERED = '1'
$env:PIP_CONFIG_FILE = 'NUL'
$env:CARR_PROGRAM_DIR = $bundle
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
Remove-Item Env:SSLKEYLOGFILE -ErrorAction SilentlyContinue
$rules = @()
$qaRule = $null
$profilesBefore = @(Get-NetFirewallProfile -ErrorAction Stop | Select-Object Name, Enabled)
try {
  Set-NetFirewallProfile -Profile Domain, Private, Public -Enabled True -ErrorAction Stop
  if (@(Get-NetFirewallProfile | Where-Object { $_.Enabled -ne 'True' }).Count -ne 0) {
    throw 'All native firewall profiles must be enabled.'
  }
  foreach ($direction in @('Inbound','Outbound')) {
    foreach ($program in $programs) {
      $rulePrefix = if ($direction -eq 'Outbound' -and $program -ieq [System.IO.Path]::GetFullPath($qaExe)) { 'RES07-Native-' } else { 'resonance-nemo-owner-' }
      $rule = $rulePrefix + [Guid]::NewGuid().ToString('N')
      New-NetFirewallRule -Name $rule -DisplayName $rule -Direction $direction -Action Block `
        -Program $program -Profile Any -Enabled True -ErrorAction Stop | Out-Null
      $rules += $rule
      if ($direction -eq 'Outbound' -and $program -ieq [System.IO.Path]::GetFullPath($qaExe)) { $qaRule = $rule }
    }
  }
  $active = @(Get-NetFirewallRule -PolicyStore ActiveStore -Name $rules -ErrorAction Stop)
  if ($active.Count -ne 12 -or @($active | Where-Object { $_.Enabled -ne 'True' -or $_.Action -ne 'Block' }).Count -ne 0) {
    throw 'The exact native program rules are not active.'
  }
  foreach ($direction in @('Inbound','Outbound')) {
    $selected = @($active | Where-Object { $_.Direction -eq $direction })
    $filters = @($selected | Get-NetFirewallApplicationFilter -ErrorAction Stop |
      Select-Object -ExpandProperty Program | ForEach-Object { [System.IO.Path]::GetFullPath($_) })
    if ($selected.Count -ne 6 -or @(Compare-Object ($programs | Sort-Object) ($filters | Sort-Object)).Count -ne 0) {
      throw 'The native firewall program/direction inventory differs.'
    }
  }
  if (-not $qaRule) { throw 'The original native probe rule was not identified.' }
  $firewall = Join-Path $Evidence 'firewall.json'
  @{ status='APPLIED'; programs=$programs; directions=@('Inbound','Outbound');
     profiles_enabled=@('Domain','Private','Public'); active_rule_count=12 } |
    ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $firewall -Encoding utf8
  $native = Join-Path $project 'scripts/qualification/res07/native_diarization_probe.py'
  & $installed -B -X utf8 $native qualify --work-dir $QAWork --evidence-dir (Join-Path $Evidence 'native') `
    --source-commit '52d8e377992ac68c86cf598cdc3f69d15e66c726' --manifest-sha256 $QAHash --firewall-rule $qaRule `
    2>&1 | Tee-Object (Join-Path $Evidence 'native-qualification.txt')
  if ($LASTEXITCODE -ne 0) { throw 'The unchanged actual native 30-second reference workload failed.' }
  $consumer = Join-Path $QualificationRoot 'carr-library/scripts/qualify_nemo_owner_pack.py'
  $receiptSHA = (Get-FileHash -LiteralPath $PackReceipt -Algorithm SHA256).Hash.ToLowerInvariant()
  & $installed -I -B -X utf8 $consumer --source-root $project --qualification-root $QualificationRoot `
    --qualification-commit $QualificationCommit --bundle $bundle --source-proof $core.source_proof `
    --source-proof-sha256 $core.source_proof_sha256 --pack-root $PackRoot --pack-receipt $PackReceipt `
    --pack-receipt-sha256 $receiptSHA --qa-work $QAWork --qa-manifest-sha256 $QAHash `
    --firewall-report $firewall --output (Join-Path $Evidence 'installed') `
    2>&1 | Tee-Object (Join-Path $Evidence 'installed-supervisor.txt')
  if ($LASTEXITCODE -ne 0) { throw 'The complete installed moved-companion workload failed.' }
  $result = Get-Content -LiteralPath (Join-Path $Evidence 'installed/owner.json') -Raw | ConvertFrom-Json
  if ($result.status -ne 'PASS' -or $result.returncode -ne 0 -or $result.owned_family_settled -ne $true) {
    throw 'The owned installed process did not return a complete success receipt.'
  }
  $after = @(Get-NetFirewallRule -PolicyStore ActiveStore -Name $rules -ErrorAction Stop)
  if ($after.Count -ne 12 -or @($after | Where-Object { $_.Enabled -ne 'True' -or $_.Action -ne 'Block' }).Count -ne 0) {
    throw 'The native offline boundary changed during execution.'
  }
  foreach ($direction in @('Inbound','Outbound')) {
    $selected = @($after | Where-Object { $_.Direction -eq $direction })
    $filters = @($selected | Get-NetFirewallApplicationFilter -ErrorAction Stop |
      Select-Object -ExpandProperty Program | ForEach-Object { [System.IO.Path]::GetFullPath($_) })
    if ($selected.Count -ne 6 -or @(Compare-Object ($programs | Sort-Object) ($filters | Sort-Object)).Count -ne 0) {
      throw 'A final native program/direction no longer matches.'
    }
  }
  if (@(Get-NetFirewallProfile | Where-Object { $_.Enabled -ne 'True' }).Count -ne 0) {
    throw 'A native firewall profile changed during execution.'
  }
  @{ status='VERIFIED_AFTER'; programs=$programs; directions=@('Inbound','Outbound');
     profiles_enabled=@('Domain','Private','Public'); active_rule_count=12 } |
    ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $Evidence 'firewall-after.json') -Encoding utf8
} finally {
  $cleanupErrors = @()
  foreach ($rule in $rules) {
    try { Remove-NetFirewallRule -Name $rule -ErrorAction Stop } catch { $cleanupErrors += 'An owned firewall rule could not be removed.' }
  }
  foreach ($profile in $profilesBefore) {
    try { Set-NetFirewallProfile -Profile $profile.Name -Enabled $profile.Enabled -ErrorAction Stop }
    catch { $cleanupErrors += 'An original firewall profile could not be restored.' }
  }
  foreach ($rule in $rules) {
    if (@(Get-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue).Count -ne 0) {
      $cleanupErrors += 'An owned firewall rule remains after cleanup.'
    }
  }
  foreach ($profile in $profilesBefore) {
    $current = Get-NetFirewallProfile -Name $profile.Name -ErrorAction Stop
    if ($current.Enabled -ne $profile.Enabled) { $cleanupErrors += 'A firewall profile differs after cleanup.' }
  }
  @{ status=$(if ($cleanupErrors.Count -eq 0) { 'PASS' } else { 'FAIL' });
     removed_rules=$rules.Count; profiles_restored=$($cleanupErrors.Count -eq 0); errors=$cleanupErrors } |
    ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $Evidence 'firewall-cleanup.json') -Encoding utf8
  if ($cleanupErrors.Count) { throw 'The owned native firewall cleanup did not settle.' }
}
& (Join-Path $QualificationRoot 'carr-library/scripts/prepare_owner_engine_core.ps1') `
  -ApplicationCheckout $project -Work $CoreWork -Evidence $CoreEvidence -Stage Verify
if ($LASTEXITCODE -ne 0) { throw 'The final complete CORE source-wheel proof changed.' }
