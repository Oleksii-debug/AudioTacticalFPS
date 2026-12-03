# Run the exact retained Piper owner ZIP through the current sealed CORE.
param(
  [Parameter(Mandatory=$true)][string]$ApplicationCheckout,
  [Parameter(Mandatory=$true)][string]$QualificationRoot,
  [Parameter(Mandatory=$true)][string]$QualificationCommit,
  [Parameter(Mandatory=$true)][string]$CoreWork,
  [Parameter(Mandatory=$true)][string]$CoreEvidence,
  [Parameter(Mandatory=$true)][string]$Work,
  [Parameter(Mandatory=$true)][string]$Evidence,
  [Parameter(Mandatory=$true)][string]$Audio,
  [string]$OwnerArchive,
  [ValidateSet('Prepare','Run')][string]$Stage = 'Prepare'
)
$ErrorActionPreference = 'Stop'
$ApplicationCheckout = (Resolve-Path -LiteralPath $ApplicationCheckout).Path
$QualificationRoot = (Resolve-Path -LiteralPath $QualificationRoot).Path
$CoreWork = (Resolve-Path -LiteralPath $CoreWork).Path
$CoreEvidence = (Resolve-Path -LiteralPath $CoreEvidence).Path
$Audio = (Resolve-Path -LiteralPath $Audio).Path
$Work = [System.IO.Path]::GetFullPath($Work)
$Evidence = [System.IO.Path]::GetFullPath($Evidence)
$bundle = Join-Path $CoreWork 'prepared'
$installed = Join-Path $bundle '.venv/Scripts/python.exe'
$ffmpeg = Join-Path $Audio 'runtime/ffmpeg.exe'
$consumer = Join-Path $QualificationRoot 'carr-library/scripts/qualify_piper_owner_pack.py'
$core = Get-Content -LiteralPath (Join-Path $CoreEvidence 'core-state.json') -Raw | ConvertFrom-Json
if ($core.status -ne 'READY' -or $core.application_commit -ne '52d8e377992ac68c86cf598cdc3f69d15e66c726' -or $core.application_tree -ne 'c9abece6d9dd8a49a3280aff2ab9ad623427b492' -or [System.IO.Path]::GetFullPath($core.bundle) -cne [System.IO.Path]::GetFullPath($bundle)) { throw 'The exact current CORE preparation is not ready.' }
if (-not (Test-Path -LiteralPath $ffmpeg -PathType Leaf)) { throw 'Prepare the shipped FULL9.1 audio runtime first.' }
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONUNBUFFERED = '1'
$env:PIP_CONFIG_FILE = 'NUL'
$env:CARR_PROGRAM_DIR = $bundle
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
Remove-Item Env:SSLKEYLOGFILE -ErrorAction SilentlyContinue
Remove-Item Env:FFREPORT -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force $Evidence | Out-Null
$common = @('--source-root', $ApplicationCheckout, '--qualification-root', $QualificationRoot,
            '--qualification-commit', $QualificationCommit, '--bundle', $bundle,
            '--source-proof', $core.source_proof, '--source-proof-sha256', $core.source_proof_sha256,
            '--work', $Work, '--ffmpeg', $ffmpeg)
if ($Stage -eq 'Prepare') {
  if (Test-Path -LiteralPath $Work) { throw 'The Piper owner payload directory must be new.' }
  if (-not $OwnerArchive -or -not (Test-Path -LiteralPath $OwnerArchive -PathType Leaf)) { throw 'Select the exact existing private owner ZIP.' }
  $OwnerArchive = (Resolve-Path -LiteralPath $OwnerArchive).Path
  $output = Join-Path $Evidence 'prepare'
  & $installed -I -B -X utf8 $consumer prepare @common --output $output --owner-archive $OwnerArchive 2>&1 | Tee-Object (Join-Path $Evidence 'prepare-supervisor.txt')
  if ($LASTEXITCODE -ne 0) { throw 'The exact Piper ZIP preparation, extraction or moved registration failed.' }
  $result = Get-Content -LiteralPath (Join-Path $output 'owner.json') -Raw | ConvertFrom-Json
  if ($result.status -ne 'PASS' -or $result.stage -ne 'prepare' -or $result.returncode -ne 0) { throw 'No accepted Piper preparation receipt is available.' }
} else {
  $programs = @()
  foreach ($relative in @('runtime/python.exe','runtime/pythonw.exe','.venv/Scripts/python.exe','.venv/Scripts/pythonw.exe')) { $programs += Join-Path $bundle $relative }
  $programs += @((Join-Path $Work 'prepared-runtime/piper.exe'), (Join-Path $Work 'extracted-pack/installation/piper.exe'), (Join-Path $Work 'moved-pack/installation/piper.exe'))
  $programs += @($ffmpeg, (Join-Path $Audio 'runtime/ffprobe.exe'))
  foreach ($relative in @('System32/WindowsPowerShell/v1.0/powershell.exe','SysWOW64/WindowsPowerShell/v1.0/powershell.exe')) { $programs += Join-Path $env:SystemRoot $relative }
  $programs = @($programs | ForEach-Object { [System.IO.Path]::GetFullPath($_) } | Sort-Object -Unique)
  if ($programs.Count -ne 11) { throw 'The Piper/CORE/audio process inventory changed.' }
  $rules = @()
  $profilesBefore = @(Get-NetFirewallProfile -ErrorAction Stop | Select-Object Name, Enabled)
  try {
    Set-NetFirewallProfile -Profile Domain, Private, Public -Enabled True -ErrorAction Stop
    if (@(Get-NetFirewallProfile | Where-Object { $_.Enabled -ne 'True' }).Count -ne 0) { throw 'The owner Piper gate requires enabled native firewall profiles.' }
    foreach ($direction in @('Inbound','Outbound')) {
      foreach ($program in $programs) {
        $rule = 'resonance-piper-owner-' + [Guid]::NewGuid().ToString('N')
        New-NetFirewallRule -Name $rule -DisplayName $rule -Direction $direction -Action Block -Program $program -Profile Any -ErrorAction Stop | Out-Null
        $rules += $rule
      }
    }
    $active = @(Get-NetFirewallRule -PolicyStore ActiveStore -Name $rules -ErrorAction Stop)
    if ($active.Count -ne 22 -or @($active | Where-Object { $_.Enabled -ne 'True' -or $_.Action -ne 'Block' }).Count -ne 0) { throw 'The Piper process rules are not active.' }
    foreach ($direction in @('Inbound','Outbound')) {
      $selected = @($active | Where-Object { $_.Direction -eq $direction })
      $filters = @($selected | Get-NetFirewallApplicationFilter -ErrorAction Stop | Select-Object -ExpandProperty Program | ForEach-Object { [System.IO.Path]::GetFullPath($_) })
      if ($selected.Count -ne $programs.Count -or @(Compare-Object ($programs | Sort-Object) ($filters | Sort-Object)).Count -ne 0) { throw 'The exact Piper firewall programs or directions changed.' }
    }
    $firewall = Join-Path $Evidence 'firewall.json'
    @{ status='APPLIED'; programs=$programs; directions=@('Inbound','Outbound'); profiles_enabled=@('Domain','Private','Public'); active_rule_count=22 } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $firewall -Encoding utf8
    $output = Join-Path $Evidence 'run'
    & $installed -I -B -X utf8 $consumer run @common --output $output --firewall-report $firewall 2>&1 | Tee-Object (Join-Path $Evidence 'run-supervisor.txt')
    if ($LASTEXITCODE -ne 0) { throw 'The unchanged seven-phase Studio workload failed with the exact moved Piper ZIP.' }
    $result = Get-Content -LiteralPath (Join-Path $output 'owner.json') -Raw | ConvertFrom-Json
    if ($result.status -ne 'PASS' -or $result.stage -ne 'run' -or $result.returncode -ne 0) { throw 'No accepted owned Piper inference receipt is available.' }
  } finally {
    foreach ($rule in $rules) { Remove-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue }
    foreach ($profile in $profilesBefore) { Set-NetFirewallProfile -Profile $profile.Name -Enabled $profile.Enabled -ErrorAction SilentlyContinue }
  }
  & (Join-Path $QualificationRoot 'carr-library/scripts/prepare_owner_engine_core.ps1') -ApplicationCheckout $ApplicationCheckout -Work $CoreWork -Evidence $CoreEvidence -Stage Verify
  if ($LASTEXITCODE -ne 0) { throw 'The final full CORE source-wheel proof differs.' }
}
