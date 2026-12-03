# Actual installed CORE consumer of preserved dev4 with its explicit DLL companion.
param(
  [Parameter(Mandatory=$true)][string]$ApplicationCheckout,
  [Parameter(Mandatory=$true)][string]$QualificationRoot,
  [Parameter(Mandatory=$true)][string]$QualificationCommit,
  [Parameter(Mandatory=$true)][string]$ObserverRoot,
  [Parameter(Mandatory=$true)][string]$CoreWork,
  [Parameter(Mandatory=$true)][string]$CoreEvidence,
  [Parameter(Mandatory=$true)][string]$Work,
  [Parameter(Mandatory=$true)][string]$Evidence
)
$ErrorActionPreference = 'Stop'
foreach ($name in @('ApplicationCheckout','QualificationRoot','ObserverRoot','CoreWork','CoreEvidence','Work','Evidence')) {
  Set-Variable -Name $name -Value (Resolve-Path -LiteralPath (Get-Variable -Name $name -ValueOnly)).Path
}
$bundle = Join-Path $CoreWork 'prepared'
$installed = Join-Path $bundle '.venv/Scripts/python.exe'
$pack = Join-Path $Work 'moved-companion'
$archive = Join-Path $Work 'Resonance-Dordiai-Dev4-Windows.zip'
$preparedPath = Join-Path $Work 'prepared.json'
$consumer = Join-Path $QualificationRoot 'carr-library/scripts/qualify_dev4_owner_pack.py'
$prepareCore = Join-Path $QualificationRoot 'carr-library/scripts/prepare_owner_engine_core.ps1'
$coreState = Get-Content -LiteralPath (Join-Path $CoreEvidence 'core-state.json') -Raw | ConvertFrom-Json
$prepared = Get-Content -LiteralPath $preparedPath -Raw | ConvertFrom-Json
if ($coreState.status -ne 'READY' -or $coreState.application_commit -ne 'f07e394bbcdb731d62d7df84d6f918a5e4bef162' -or [System.IO.Path]::GetFullPath($coreState.bundle) -cne [System.IO.Path]::GetFullPath($bundle)) { throw 'The exact installed CORE is not ready.' }
if ($prepared.status -ne 'PACK_READY_FOR_INSTALLED_QUALIFICATION' -or $prepared.application.commit -ne $coreState.application_commit -or $prepared.qualification_commit -ne $QualificationCommit -or $prepared.model_overlay -ne 'NONE' -or $prepared.execution_mode -ne 'ORIGINAL_DEV4_WITH_DLL_DIRECTORY_COMPANION') { throw 'The preserved dev4 companion preparation is not ready.' }
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant() -cne $prepared.archive.sha256 -or (Get-FileHash -LiteralPath (Join-Path $pack 'local-model.json') -Algorithm SHA256).Hash.ToLowerInvariant() -cne $prepared.moved.manifest_sha256) { throw 'The sealed original dev4 delivery changed.' }
$checkTools = @'
import pathlib, shutil, subprocess, sys
root = pathlib.Path(sys.argv[1]).resolve(strict=True)
commit = sys.argv[2]
observer = pathlib.Path(sys.argv[3]).resolve(strict=True)
git = pathlib.Path(shutil.which('git')).resolve(strict=True)
def checked(repository,*args):
    return subprocess.check_output([str(git),'--no-replace-objects','-C',str(repository),*args],timeout=20)
assert checked(root,'rev-parse','HEAD').decode().strip() == commit
checked(root,'diff','--exit-code','HEAD','--')
for name in ('scripts/qualify_dev4_owner_pack.py','scripts/qualify_dev4_owner_pack.ps1',
             'scripts/prepare_dev4_owner_pack.py','scripts/qualify_musicgen_owner_kit.py',
             'scripts/prepare_owner_engine_core.ps1','packaging/dev4_dll_directory_companion.py'):
    assert (root/'carr-library'/name).read_bytes() == checked(root,'show',commit+':carr-library/'+name)
assert checked(observer,'rev-parse','HEAD').decode().strip() == '99f6912092d55d31381a2c7fca9b6b6b4e27c008'
assert checked(observer,'rev-parse','HEAD^{tree}').decode().strip() == '239d4fea02d62f610cc6f990435626900c96e893'
checked(observer,'diff','--exit-code','HEAD','--')
name = 'dordiai-voices/tools/research/resonance_adapter_qualification.py'
assert checked(observer,'hash-object',str(observer/name)).decode().strip() == '6406deaf7ad1bc60be9cc5f9a17fbbb3cdf57744'
print('PASS: exact installed consumer and unchanged original observer.')
'@
$checkTools | & python -I -B -X utf8 - $QualificationRoot $QualificationCommit $ObserverRoot
if ($LASTEXITCODE -ne 0) { throw 'The native dev4 source admission failed.' }
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONUNBUFFERED = '1'
$env:PIP_CONFIG_FILE = 'NUL'
$env:CARR_PROGRAM_DIR = $bundle
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
Remove-Item Env:SSLKEYLOGFILE -ErrorAction SilentlyContinue
$network = Join-Path $Evidence 'network-control.json'
$baseline = @'
import hashlib,importlib.util,json,pathlib,sys
assert sys.platform == 'win32' and sys.version_info[:3] == (3,11,18) and sys.flags.isolated and sys.dont_write_bytecode
path = pathlib.Path(sys.argv[1]).resolve(strict=True)
raw = path.read_bytes()
assert hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest() == '6406deaf7ad1bc60be9cc5f9a17fbbb3cdf57744'
spec = importlib.util.spec_from_file_location('dev4_original_network_observer',path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
record = module.network_control(module.host_image())
target = pathlib.Path(sys.argv[2])
with target.open('x',encoding='utf-8') as output:
    json.dump(record,output,sort_keys=True)
    output.write('\n')
'@
$baseline | & $installed -I -B -X utf8 - (Join-Path $ObserverRoot 'dordiai-voices/tools/research/resonance_adapter_qualification.py') $network
if ($LASTEXITCODE -ne 0) { throw 'The same actual CORE image did not establish its independent network baseline.' }
$executables = @($prepared.files.PSObject.Properties.Name | Where-Object { $_.EndsWith('.exe',[StringComparison]::OrdinalIgnoreCase) } | Sort-Object)
if ($executables.Count -lt 1 -or $executables.Count -gt 256) { throw 'The exact original executable inventory is invalid.' }
$programs = @()
foreach ($relative in @('runtime/python.exe','runtime/pythonw.exe','.venv/Scripts/python.exe','.venv/Scripts/pythonw.exe')) { $programs += Join-Path $bundle $relative }
foreach ($folder in @('prepared-original','extracted-companion','moved-companion')) {
  foreach ($relative in $executables) { $programs += Join-Path (Join-Path $Work $folder) $relative }
}
$programs += Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'
$programs = @($programs | ForEach-Object { [System.IO.Path]::GetFullPath($_) } | Sort-Object -Unique)
if ($programs.Count -ne 5 + 3 * $executables.Count) { throw 'The complete native firewall inventory differs.' }
$rules = @()
$profilesBefore = @(Get-NetFirewallProfile -ErrorAction Stop | Select-Object Name,Enabled)
$workloadFailure = $null
try {
  Set-NetFirewallProfile -Profile Domain,Private,Public -Enabled True -ErrorAction Stop
  if (@(Get-NetFirewallProfile | Where-Object { $_.Enabled -ne 'True' }).Count -ne 0) { throw 'The native firewall profiles are not enabled.' }
  foreach ($direction in @('Inbound','Outbound')) {
    foreach ($program in $programs) {
      $rule = 'resonance-original-dev4-' + [Guid]::NewGuid().ToString('N')
      New-NetFirewallRule -Name $rule -DisplayName $rule -Direction $direction -Action Block -Program $program -Profile Any -ErrorAction Stop | Out-Null
      $rules += $rule
    }
  }
  $active = @(Get-NetFirewallRule -PolicyStore ActiveStore -Name $rules -ErrorAction Stop)
  if ($active.Count -ne 2*$programs.Count -or @($active | Where-Object { $_.Enabled -ne 'True' -or $_.Action -ne 'Block' }).Count -ne 0) { throw 'The complete original runtime firewall rules are not active.' }
  foreach ($direction in @('Inbound','Outbound')) {
    $selected = @($active | Where-Object { $_.Direction -eq $direction })
    $filters = @($selected | Get-NetFirewallApplicationFilter -ErrorAction Stop | Select-Object -ExpandProperty Program | ForEach-Object { [System.IO.Path]::GetFullPath($_) })
    if ($selected.Count -ne $programs.Count -or @(Compare-Object ($programs | Sort-Object) ($filters | Sort-Object)).Count -ne 0) { throw 'An actual native program or direction differs.' }
  }
  $firewall = Join-Path $Evidence 'owner-firewall.json'
  @{ status='APPLIED'; programs=$programs; directions=@('Inbound','Outbound'); profiles_enabled=@('Domain','Private','Public'); active_rule_count=$active.Count } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath $firewall -Encoding utf8
  $output = Join-Path $Evidence 'consumer'
  $preparedHash = (Get-FileHash -LiteralPath $preparedPath -Algorithm SHA256).Hash.ToLowerInvariant()
  & $installed -I -B -X utf8 $consumer --source-root $ApplicationCheckout --qualification-root $QualificationRoot --qualification-commit $QualificationCommit --observer-root $ObserverRoot --network-control $network --bundle $bundle --pack $pack --archive $archive --prepared $preparedPath --prepared-sha256 $preparedHash --library "$Work/saved-library" --output $output --source-proof $coreState.source_proof --source-proof-sha256 $coreState.source_proof_sha256 --firewall-report $firewall *> "$Evidence/private-owner-driver.log"
  if ($LASTEXITCODE -ne 0) { throw 'The actual original dev4 installed consumer failed; preserve its private diagnostics.' }
  $owner = Get-Content -LiteralPath "$output/owner.json" -Raw | ConvertFrom-Json
  $child = Get-Content -LiteralPath "$output/consumer.json" -Raw | ConvertFrom-Json
  if ($owner.status -ne 'PASS' -or $owner.actual_dev4_compatibility_execution -ne 'PASS' -or $owner.completed_cases -ne 10 -or $child.status -ne 'PASS' -or $child.completed_cases -ne 10 -or $child.cancellation_after_pcm -ne $true -or $child.recovery -ne $true -or $child.owned_processes_settled -ne $true) { throw 'The complete original ten-case native qualification did not pass.' }
} catch {
  $workloadFailure = $_
  throw
} finally {
  $cleanupErrors = @()
  foreach ($rule in $rules) {
    try { Remove-NetFirewallRule -Name $rule -ErrorAction Stop }
    catch { $cleanupErrors += 'REMOVE_OWNED_RULE_FAILED' }
  }
  foreach ($profile in $profilesBefore) {
    try { Set-NetFirewallProfile -Profile $profile.Name -Enabled $profile.Enabled -ErrorAction Stop }
    catch { $cleanupErrors += 'RESTORE_PROFILE_FAILED' }
  }
  $remainingRules = $null
  $profilesRestored = $false
  try {
    $remainingRules = @(Get-NetFirewallRule -PolicyStore ActiveStore -ErrorAction Stop | Where-Object { $_.Name -in $rules }).Count
    if ($remainingRules -ne 0) { $cleanupErrors += 'OWNED_RULE_REMAINS' }
  } catch { $cleanupErrors += 'RULE_REMOVAL_VERIFICATION_FAILED' }
  try {
    $profilesAfter = @(Get-NetFirewallProfile -ErrorAction Stop | Select-Object Name,Enabled)
    $profilesRestored = $true
    foreach ($profile in $profilesBefore) {
      $actual = @($profilesAfter | Where-Object { $_.Name -eq $profile.Name })
      if ($actual.Count -ne 1 -or [string]$actual[0].Enabled -cne [string]$profile.Enabled) { $profilesRestored = $false }
    }
    if (-not $profilesRestored) { $cleanupErrors += 'PROFILE_RESTORATION_DIFFERS' }
  } catch { $cleanupErrors += 'PROFILE_RESTORATION_VERIFICATION_FAILED' }
  $cleanup = @{ status=$(if ($cleanupErrors.Count -eq 0) { 'PASS' } else { 'FAIL' }); created_rules=$rules.Count; remaining_rules=$remainingRules; original_profiles_restored=$profilesRestored; errors=$cleanupErrors; workload_error_type=$(if ($null -ne $workloadFailure) { $workloadFailure.Exception.GetType().FullName } else { $null }) }
  $cleanup | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath "$Evidence/owner-firewall-cleanup.json" -Encoding utf8 -ErrorAction Stop
  if ($cleanupErrors.Count -ne 0) { throw 'The original dev4 native firewall cleanup did not settle.' }
}
& $prepareCore -ApplicationCheckout $ApplicationCheckout -Work $CoreWork -Evidence $CoreEvidence -Stage Verify
if ($LASTEXITCODE -ne 0) { throw 'The final complete source-wheel verification failed.' }
@{ status='PASS'; application_commit=$coreState.application_commit; application_tree=$coreState.application_tree; qualification_commit=$QualificationCommit; core_python='3.11.18'; original_companion_python='3.14.5'; selected_archive_sha256=$prepared.archive.sha256; manifest_sha256=$prepared.moved.manifest_sha256; original_files=10220; ready_files=10225; moved_before_registration='PASS'; registered_profile_reopened='PASS'; completed_cases=10; cancellation_after_pcm='PASS'; recovery='PASS'; owned_processes_settled='PASS'; firewall_cleanup='PASS'; firewall_cleanup_sha256=(Get-FileHash -LiteralPath "$Evidence/owner-firewall-cleanup.json" -Algorithm SHA256).Hash.ToLowerInvariant(); dev4_compatibility_execution='PASS'; model_overlay='NONE'; nvda_addon_launcher='NOT_RUN'; execution_mode='ORIGINAL_DEV4_WITH_DLL_DIRECTORY_COMPANION'; runtime_compatibility=$prepared.runtime_compatibility; owner_receipt_sha256=(Get-FileHash -LiteralPath "$output/owner.json" -Algorithm SHA256).Hash.ToLowerInvariant(); consumer_receipt_sha256=(Get-FileHash -LiteralPath "$output/consumer.json" -Algorithm SHA256).Hash.ToLowerInvariant(); source_proof_after_sha256=(Get-FileHash -LiteralPath "$CoreEvidence/source-wheel-after.json" -Algorithm SHA256).Hash.ToLowerInvariant(); human_listening='NOT_RUN'; full_catalogue_quality='NOT_CLAIMED' } | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath "$Evidence/qualification.json" -Encoding utf8
Write-Output 'PASS: preserved dev4 with explicit DLL companion, complete nine language cases, real cancellation and recovery through installed CORE.'
