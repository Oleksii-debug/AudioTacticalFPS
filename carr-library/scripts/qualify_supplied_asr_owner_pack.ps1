# Run the delivered private supplied-ASR companion through the unchanged installed CORE.
param(
  [Parameter(Mandatory=$true)][string]$ApplicationCheckout,
  [Parameter(Mandatory=$true)][string]$QualificationRoot,
  [Parameter(Mandatory=$true)][string]$QualificationCommit,
  [Parameter(Mandatory=$true)][string]$CoreWork,
  [Parameter(Mandatory=$true)][string]$CoreEvidence,
  [Parameter(Mandatory=$true)][string]$Work,
  [Parameter(Mandatory=$true)][string]$Evidence
)
$ErrorActionPreference = 'Stop'
$ApplicationCheckout = (Resolve-Path -LiteralPath $ApplicationCheckout).Path
$QualificationRoot = (Resolve-Path -LiteralPath $QualificationRoot).Path
$CoreWork = (Resolve-Path -LiteralPath $CoreWork).Path
$CoreEvidence = (Resolve-Path -LiteralPath $CoreEvidence).Path
$Work = (Resolve-Path -LiteralPath $Work).Path
$Evidence = (Resolve-Path -LiteralPath $Evidence).Path
$bundle = Join-Path $CoreWork 'prepared'
$installed = Join-Path $bundle '.venv/Scripts/python.exe'
$pack = Join-Path $Work 'selected-pack'
$archive = Join-Path $Work 'Resonance-Whisper-Small-Windows.zip'
$fixtures = Join-Path $Work 'natural-inputs'
$library = Join-Path $Work 'saved-library'
$preparedPath = Join-Path $Evidence 'prepared.json'
$consumer = Join-Path $QualificationRoot 'carr-library/scripts/qualify_supplied_asr_owner_pack.py'
$prepareCore = Join-Path $QualificationRoot 'carr-library/scripts/prepare_owner_engine_core.ps1'
$coreState = Get-Content -LiteralPath (Join-Path $CoreEvidence 'core-state.json') -Raw | ConvertFrom-Json
$prepared = Get-Content -LiteralPath $preparedPath -Raw | ConvertFrom-Json
if ($coreState.status -ne 'READY' -or $coreState.application_commit -ne '47616c6d0940060fe7286db22a475fbfc279778b' -or [System.IO.Path]::GetFullPath($coreState.bundle) -cne [System.IO.Path]::GetFullPath($bundle)) { throw 'The exact CORE preparation is not ready.' }
if ($prepared.status -ne 'PREPARED' -or $prepared.application_commit -ne $coreState.application_commit -or $prepared.qualification_commit -ne $QualificationCommit) { throw 'The private companion preparation is not ready.' }
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant() -cne $prepared.archive.sha256 -or (Get-FileHash -LiteralPath (Join-Path $pack 'installation/runtime-manifest.json') -Algorithm SHA256).Hash.ToLowerInvariant() -cne $prepared.runtime_manifest_sha256) { throw 'The complete delivered companion changed.' }
$checkTools = @'
import pathlib, shutil, subprocess, sys
root = pathlib.Path(sys.argv[1]).resolve(strict=True)
commit = sys.argv[2]
git = pathlib.Path(shutil.which('git')).resolve(strict=True)
def checked(*args):
    return subprocess.check_output([str(git), '--no-replace-objects', '-C', str(root), *args], timeout=15)
assert checked('rev-parse', 'HEAD').decode().strip() == commit
checked('diff', '--exit-code', 'HEAD', '--')
for name in ('scripts/qualify_supplied_asr_owner_pack.py', 'scripts/prepare_supplied_asr_owner_pack.py',
             'scripts/qualify_supplied_asr_owner_pack.ps1', 'scripts/qualify_musicgen_owner_kit.py',
             'scripts/prepare_owner_engine_core.ps1'):
    path = root / 'carr-library' / name
    assert path.read_bytes() == checked('show', commit + ':carr-library/' + name), name
print('PASS: exact private companion and CORE qualification tooling')
'@
$checkTools | & python -I -B -X utf8 - $QualificationRoot $QualificationCommit
if ($LASTEXITCODE -ne 0) { throw 'An ASR owner qualification helper changed.' }
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONUNBUFFERED = '1'
$env:PIP_CONFIG_FILE = 'NUL'
$env:CARR_PROGRAM_DIR = $bundle
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
Remove-Item Env:SSLKEYLOGFILE -ErrorAction SilentlyContinue
$programs = @()
foreach ($relative in @('runtime/python.exe','runtime/pythonw.exe','.venv/Scripts/python.exe','.venv/Scripts/pythonw.exe')) { $programs += Join-Path $bundle $relative }
foreach ($root in @((Join-Path $Work 'delivery/companion'),(Join-Path $Work 'extracted-pack/installation'),(Join-Path $pack 'installation'))) {
  foreach ($relative in @('runtime/python.exe','runtime/pythonw.exe')) { $programs += Join-Path $root $relative }
}
foreach ($name in @('python.exe','pythonw.exe')) { $programs += Join-Path (Join-Path $Work 'public-inputs/extracted/python') $name }
$programs = @($programs | ForEach-Object { [System.IO.Path]::GetFullPath($_) } | Sort-Object -Unique)
if ($programs.Count -ne 12) { throw 'The exact native ASR firewall inventory changed.' }
$rules = @()
$profilesBefore = @(Get-NetFirewallProfile -ErrorAction Stop | Select-Object Name, Enabled)
try {
  Set-NetFirewallProfile -Profile Domain, Private, Public -Enabled True -ErrorAction Stop
  if (@(Get-NetFirewallProfile | Where-Object { $_.Enabled -ne 'True' }).Count -ne 0) { throw 'The actual ASR gate requires enabled native firewall profiles.' }
  foreach ($direction in @('Inbound','Outbound')) {
    foreach ($program in $programs) {
      $rule = 'resonance-private-asr-owner-' + [Guid]::NewGuid().ToString('N')
      New-NetFirewallRule -Name $rule -DisplayName $rule -Direction $direction -Action Block -Program $program -Profile Any -ErrorAction Stop | Out-Null
      $rules += $rule
    }
  }
  $active = @(Get-NetFirewallRule -PolicyStore ActiveStore -Name $rules -ErrorAction Stop)
  if ($active.Count -ne 2 * $programs.Count -or @($active | Where-Object { $_.Enabled -ne 'True' -or $_.Action -ne 'Block' }).Count -ne 0) { throw 'The exact ASR firewall rules are not active.' }
  foreach ($direction in @('Inbound','Outbound')) {
    $selected = @($active | Where-Object { $_.Direction -eq $direction })
    $filters = @($selected | Get-NetFirewallApplicationFilter -ErrorAction Stop | Select-Object -ExpandProperty Program | ForEach-Object { [System.IO.Path]::GetFullPath($_) })
    if ($selected.Count -ne $programs.Count -or @(Compare-Object ($programs | Sort-Object) ($filters | Sort-Object)).Count -ne 0) { throw 'An actual ASR native program/direction differs.' }
  }
  $firewall = Join-Path $Evidence 'owner-firewall.json'
  @{ status='APPLIED'; programs=$programs; directions=@('Inbound','Outbound'); profiles_enabled=@('Domain','Private','Public'); active_rule_count=$active.Count } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $firewall -Encoding utf8
  $output = Join-Path $Evidence 'consumer'
  $preparedHash = (Get-FileHash -LiteralPath $preparedPath -Algorithm SHA256).Hash.ToLowerInvariant()
  # Native diagnostics can contain supplied source excerpts. Keep every stream private.
  & $installed -I -B -X utf8 $consumer --source-root $ApplicationCheckout --qualification-root $QualificationRoot --qualification-commit $QualificationCommit --bundle $bundle --pack $pack --archive $archive --prepared $preparedPath --prepared-sha256 $preparedHash --fixtures $fixtures --library $library --output $output --source-proof $coreState.source_proof --source-proof-sha256 $coreState.source_proof_sha256 --firewall-report $firewall *> (Join-Path $Evidence 'private-owner-driver.log')
  if ($LASTEXITCODE -ne 0) { throw 'The actual installed private ASR consumer failed; retain its private diagnostics.' }
  $owner = Get-Content -LiteralPath (Join-Path $output 'owner.json') -Raw | ConvertFrom-Json
  if ($owner.status -ne 'PASS' -or $owner.actual_supplied_worker_execution -ne 'PASS' -or $owner.exported_files -ne 24) { throw 'The owned supplied-ASR consumer has not accepted the complete matrix.' }
} finally {
  foreach ($rule in $rules) { Remove-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue }
  foreach ($profile in $profilesBefore) { Set-NetFirewallProfile -Profile $profile.Name -Enabled $profile.Enabled -ErrorAction SilentlyContinue }
}
& $prepareCore -ApplicationCheckout $ApplicationCheckout -Work $CoreWork -Evidence $CoreEvidence -Stage Verify
if ($LASTEXITCODE -ne 0) { throw 'The final exact source-wheel verification failed.' }
@{ status='PASS'; application_commit=$coreState.application_commit; application_tree=$coreState.application_tree; core_python='3.11.18'; companion_python='3.11.18'; selected_archive_sha256=$prepared.archive.sha256; runtime_manifest_sha256=$prepared.runtime_manifest_sha256; registration_reopen='PASS'; moved_before_registration='PASS'; actual_supplied_worker_execution='PASS'; modes=@('uk','auto'); input_count=3; inference_count=6; exported_files=24; owner_receipt_sha256=(Get-FileHash -LiteralPath (Join-Path $output 'owner.json') -Algorithm SHA256).Hash.ToLowerInvariant(); source_proof_after_sha256=(Get-FileHash -LiteralPath (Join-Path $CoreEvidence 'source-wheel-after.json') -Algorithm SHA256).Hash.ToLowerInvariant(); private_handoff='SEPARATE_DRAFT_ONLY_PUBLISHER_REQUIRED'; human_listening='NOT_RUN'; full_corpus_quality='NOT_CLAIMED' } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $Evidence 'qualification.json') -Encoding utf8
Write-Output 'PASS: delivered private ASR runtime; two modes, six inferences and24 verified exports.'
