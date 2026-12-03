param(
  [Parameter(Mandatory=$true)][string]$Work,
  [Parameter(Mandatory=$true)][string]$Product,
  [Parameter(Mandatory=$true)][string]$Tooling,
  [Parameter(Mandatory=$true)][string]$FixtureSha256
)
$ErrorActionPreference = 'Stop'
$Work = [IO.Path]::GetFullPath($Work)
$Product = [IO.Path]::GetFullPath($Product)
$Tooling = [IO.Path]::GetFullPath($Tooling)
$bundle = Join-Path $Work 'bundle'
$fixture = Join-Path $Work 'synthetic-authority'
$evidence = Join-Path $Work 'evidence'
$bootstrap = Join-Path $bundle 'runtime/python.exe'
$installed = Join-Path $bundle '.venv/Scripts/python.exe'
$expectedPrograms = @($bootstrap, (Join-Path $bundle 'runtime/pythonw.exe'),
  $installed, (Join-Path $bundle '.venv/Scripts/pythonw.exe')) |
  ForEach-Object { [IO.Path]::GetFullPath($_) }
$rules = @()
$primary = $null
$cleanup = [Collections.Generic.List[string]]::new()
$before = $null
$after = $null
$certificateAdded = $false
$mayOwnCertificate = $false
$rootAfter = $null
$locales = @{}
$policyCleanup = $null
$originalLocal = $env:LOCALAPPDATA
$originalOverride = $env:WIN_PD_OVERRIDE_LOCAL_APPDATA
$profilesBefore = @(Get-NetFirewallProfile -PolicyStore PersistentStore -ErrorAction Stop | Select-Object Name,Enabled)

function Hash-Bytes([byte[]]$Bytes) {
  $algorithm = [Security.Cryptography.SHA256]::Create()
  try { return [Convert]::ToHexString($algorithm.ComputeHash($Bytes)).ToLowerInvariant() }
  finally { $algorithm.Dispose() }
}
function Read-CurrentUserRoots {
  $store = [Security.Cryptography.X509Certificates.X509Store]::new('Root','CurrentUser')
  try {
    $store.Open([Security.Cryptography.X509Certificates.OpenFlags]::ReadOnly)
    return @($store.Certificates | ForEach-Object {
      @{ thumbprint=$_.Thumbprint.ToUpperInvariant(); sha256=(Hash-Bytes $_.RawData) }
    } | Sort-Object { $_.thumbprint })
  } finally { $store.Close(); $store.Dispose() }
}
function Root-Keys($Rows) {
  return @($Rows | ForEach-Object { $_.thumbprint + ':' + $_.sha256 } | Sort-Object)
}
function Same-RootInventory($Left, $Right) {
  return ((@(Root-Keys $Left) -join "`n") -ceq (@(Root-Keys $Right) -join "`n"))
}

function Write-OwnedCaJson([string]$Name, $Value) {
  $path = Join-Path $evidence ('ca/' + $Name)
  $raw = [Text.UTF8Encoding]::new($false).GetBytes(($Value | ConvertTo-Json -Depth 12))
  if ($raw.Length -gt 262144) { throw 'The owned certificate phase record exceeds its bound.' }
  $temporary = $path + '.part'
  $stream = [IO.File]::Open($temporary,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
  try { $stream.Write($raw,0,$raw.Length); $stream.Flush($true) }
  finally { $stream.Dispose() }
  [IO.File]::Move($temporary,$path)
  return (Hash-Bytes $raw)
}
function Write-OwnedCaPhase([string]$Mode, [string]$Phase, $BeforeRoots, $AfterRoots) {
  $row = @{
    schema='resonance-owned-current-user-ca-child/1'; mode=$Mode; pid=$PID
    scope='CurrentUser/Root'; thumbprint=$state.tls_thumbprint
    der_sha256=$state.tls_der_sha256; subject=$certificate.Subject
    before=@($BeforeRoots); after=$AfterRoots
    status=$(if ($Phase -ceq 'start') {'STARTED'} else {'PASS'})
    source_commit=$env:PRODUCT_SHA; source_tree=$env:PRODUCT_TREE; tooling_commit=$env:GITHUB_SHA
    fixture_sha256=$FixtureSha256; baseline_sha256=$caBaselineSha256
    platform_script_blob=$env:PLATFORM_BLOB
    platform=@{ rules=@($rules); programs=@($expectedPrograms)
      original_profiles=@($profilesBefore | ForEach-Object { @{ name=[string]$_.Name; enabled=[string]$_.Enabled } }) }
  }
  Write-OwnedCaJson ($Mode + '-' + $Phase + '.json') $row | Out-Null
}

function Observe-OwnFirewall([string]$HostPython) {
  if ((Get-Service MpsSvc -ErrorAction Stop).Status -ne 'Running') { throw 'The actual Windows firewall service is not running.' }
  $profiles = @(Get-NetFirewallProfile -PolicyStore ActiveStore -ErrorAction Stop | Select-Object Name,Enabled)
  $names = @($profiles | ForEach-Object { [string]$_.Name } | Sort-Object)
  if ($profiles.Count -ne 3 -or @(Compare-Object @('Domain','Private','Public') $names).Count -ne 0 -or
      @($profiles | Where-Object { $_.Enabled -ne 'True' }).Count -ne 0) {
    throw 'All three exact active-store firewall profiles must remain enabled.'
  }
  $active = @(Get-NetFirewallRule -PolicyStore ActiveStore -Name $rules -ErrorAction Stop)
  if ($active.Count -ne 4 -or
      @($active | Where-Object { $_.Enabled -ne 'True' -or $_.Direction -ne 'Outbound' -or
        $_.Action -ne 'Block' -or [string]$_.Profile -cne 'Any' }).Count -ne 0) {
    throw 'The exact application interpreter rules are not active.'
  }
  $programs = @($active | Get-NetFirewallApplicationFilter -ErrorAction Stop |
    Select-Object -ExpandProperty Program | ForEach-Object { [IO.Path]::GetFullPath($_) })
  if (@(Compare-Object ($expectedPrograms | Sort-Object) ($programs | Sort-Object)).Count -ne 0) {
    throw 'The observed firewall program inventory changed.'
  }
  $addresses = @($active | Get-NetFirewallAddressFilter -ErrorAction Stop)
  if ($addresses.Count -ne 4 -or
      @($addresses | Where-Object { (@($_.RemoteAddress) -join ',') -cne 'Any' -or
        (@($_.LocalAddress) -join ',') -cne 'Any' }).Count -ne 0) {
    throw 'The actual outbound rule address scope changed.'
  }
  $ports = @($active | Get-NetFirewallPortFilter -ErrorAction Stop)
  if ($ports.Count -ne 4 -or @($ports | Where-Object {
      [string]$_.Protocol -cne 'Any' -or (@($_.LocalPort) -join ',') -cne 'Any' -or
      (@($_.RemotePort) -join ',') -cne 'Any'
    }).Count -ne 0) {
    throw 'The actual outbound protocol or port scope changed.'
  }
  $socket = @'
import json,socket
connection=socket.socket()
connection.settimeout(2)
try:
    connection.connect(('1.1.1.1',443))
except OSError as error:
    if getattr(error,'winerror',None)!=10013:
        raise SystemExit('No actual Windows access-denied observation: '+str(error))
    print(json.dumps({'status':'DENIED','winerror':error.winerror,'errno':error.errno}))
else:
    raise SystemExit('The actual interpreter unexpectedly reached an external socket.')
finally:
    connection.close()
'@
  $observed = $socket | & $HostPython -I -B -X utf8 -
  if ($LASTEXITCODE -ne 0) { throw 'The actual external socket denial failed.' }
  $denial = ($observed -join [Environment]::NewLine) | ConvertFrom-Json
  if ($denial.status -cne 'DENIED' -or $denial.winerror -ne 10013) { throw 'The socket result is not a genuine OS denial.' }
  return @{
    policy_store='ActiveStore'; profiles=$profiles; programs=$programs; rules=$rules
    rule_profiles=@($active | ForEach-Object { [string]$_.Profile })
    mps_service_status='Running'; local_address='Any'; remote_address='Any'
    protocol='Any'; local_port='Any'; remote_port='Any'; socket=$denial
    scope='FOUR_ACTUAL_APP_INTERPRETERS_EXTERNAL_DENIAL_WITH_REAL_LOOPBACK_TLS_REQUIRED'
  }
}
$stateFile = Join-Path $fixture 'fixture.json'
if ($FixtureSha256 -cnotmatch '^[0-9a-f]{64}$' -or
    (Get-FileHash -LiteralPath $stateFile -Algorithm SHA256).Hash.ToLowerInvariant() -cne $FixtureSha256) {
  throw 'The independently retained synthetic fixture receipt changed.'
}
$state = Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json
if ($state.source_commit -cne $env:PRODUCT_SHA -or $state.source_tree -cne $env:PRODUCT_TREE -or
    $state.authority -cne 'SYNTHETIC_LOCAL_QUALIFICATION_ONLY') {
  throw 'The synthetic authority does not belong to the exact product.'
}
$der = [IO.File]::ReadAllBytes((Join-Path $fixture 'tls.der'))
if ((Hash-Bytes $der) -cne $state.tls_der_sha256) { throw 'The exact generated TLS certificate changed.' }
$certificate = [Security.Cryptography.X509Certificates.X509Certificate2]::new($der)
if ($certificate.Thumbprint.ToUpperInvariant() -cne $state.tls_thumbprint) { throw 'The generated TLS thumbprint changed.' }
$rootBefore = @(Read-CurrentUserRoots)
if (@($rootBefore | Where-Object { $_.thumbprint -ceq $state.tls_thumbprint }).Count -ne 0) {
  $certificate.Dispose()
  throw 'Refuse to adopt or remove an already existing user trust root.'
}
$caBaseline = @{
  schema='resonance-owned-current-user-ca-baseline/1'
  thumbprint=$state.tls_thumbprint; der_sha256=$state.tls_der_sha256; roots=$rootBefore
}
$caBaselineSha256 = Write-OwnedCaJson 'baseline.json' $caBaseline
Push-Location $Product
try {
  Set-NetFirewallProfile -Profile Domain,Private,Public -Enabled True -ErrorAction Stop
  foreach ($program in $expectedPrograms) {
    $rule = 'resonance-update-native-' + [Guid]::NewGuid().ToString('N')
    New-NetFirewallRule -Name $rule -DisplayName $rule -Direction Outbound -Action Block -Program $program -Profile Any -ErrorAction Stop | Out-Null
    $rules += $rule
  }
  $before = Observe-OwnFirewall $bootstrap
  & $bootstrap -I -B -X utf8 (Join-Path $bundle 'install_windows.py') 2>&1 | Tee-Object (Join-Path $evidence 'offline-install.txt')
  if ($LASTEXITCODE -ne 0) { throw 'The existing full f317 offline installation failed.' }
  & $installed -I -B -X utf8 -m pip check 2>&1 | Tee-Object (Join-Path $evidence 'production-pip-check.txt')
  if ($LASTEXITCODE -ne 0) { throw 'The actual trusted-client dependency closure failed.' }
  & $installed -I -B -X utf8 -m carr_library.native_checks --bundle-root $bundle 2>&1 | Tee-Object (Join-Path $evidence 'production-native-checks.txt')
  if ($LASTEXITCODE -ne 0) { throw 'The actual installed native runtime checks failed.' }
  & $installed -I -B -X utf8 -m carr_library --self-test 2>&1 | Tee-Object (Join-Path $evidence 'production-self-test.txt')
  if ($LASTEXITCODE -ne 0) { throw 'The actual installed product self-test failed.' }

  # Only this newly generated disposable CurrentUser root is added and removed.
  # The application keeps its ordinary ssl.create_default_context(), sealed TUF
  # root and explicit installed profile. No verification hook is replaced.
  $store = [Security.Cryptography.X509Certificates.X509Store]::new('Root','CurrentUser')
  try {
    $store.Open([Security.Cryptography.X509Certificates.OpenFlags]::ReadWrite)
    if ($store.Certificates.Find([Security.Cryptography.X509Certificates.X509FindType]::FindByThumbprint,$state.tls_thumbprint,$false).Count -ne 0) {
      throw 'The synthetic root appeared before the owned add operation.'
    }
    $mayOwnCertificate = $true
    Write-OwnedCaPhase 'add' 'start' $rootBefore $null
    $store.Add($certificate)
  } finally { $store.Close(); $store.Dispose() }
  $admitted = @(Read-CurrentUserRoots)
  $own = @($admitted | Where-Object { $_.thumbprint -ceq $state.tls_thumbprint })
  if ($own.Count -ne 1 -or $own[0].sha256 -cne $state.tls_der_sha256 -or
      -not (Same-RootInventory $rootBefore @($admitted | Where-Object { $_.thumbprint -cne $state.tls_thumbprint }))) {
    throw 'CurrentUser trust changed beyond the exact owned synthetic root.'
  }
  $certificateAdded = $true
  Write-OwnedCaPhase 'add' 'done' $rootBefore $admitted
  foreach ($language in @('en','uk')) {
    $account = Join-Path $Work ('account-' + $language)
    if (Test-Path -LiteralPath $account) { throw 'Use a new isolated locale account.' }
    New-Item -ItemType Directory -Path $account | Out-Null
    $env:LOCALAPPDATA = $account
    $env:WIN_PD_OVERRIDE_LOCAL_APPDATA = $account
    & $installed -I -B -X utf8 -c "import os,pathlib,platformdirs; root=pathlib.Path(os.environ['LOCALAPPDATA']).resolve(); paths=[platformdirs.user_data_path('Resonance','Sceneria'),platformdirs.user_cache_path('Universal Research Library',appauthor=False)]; assert all(pathlib.Path(p).resolve().is_relative_to(root) for p in paths); print('PASS: real data and signed-update cache use the new locale account.')"
    if ($LASTEXITCODE -ne 0) { throw 'Actual platformdirs data/cache escaped the disposable locale account.' }
    $helper = Join-Path $Tooling 'scripts/windows_signed_update_gui_smoke.py'
    $arguments = @('--checkout',$Product,'--fixture',$fixture,
      '--utility',(Join-Path $Product 'scripts/windows_local_companion_gui_smoke.py'),
      '--unwind',(Join-Path $Product 'tests/ui/native_nvda_research_smoke.py'),
      '--work',(Join-Path $Work ('native-' + $language)),
      '--output',(Join-Path $evidence $language),
      '--source-commit',$env:PRODUCT_SHA,'--source-tree',$env:PRODUCT_TREE,'--language',$language)
    & $installed -I -B -X utf8 $helper @arguments 2>&1 | Tee-Object (Join-Path $evidence ($language + '.txt'))
    if ($LASTEXITCODE -ne 0) { throw ('Actual installed signed-update GUI failed: ' + $language) }
    $receipt = Get-Content -LiteralPath (Join-Path $evidence ($language + '/qualification.json')) -Raw | ConvertFrom-Json
    if ($receipt.status -cne 'PASS' -or $receipt.source_commit -cne $env:PRODUCT_SHA -or
        $receipt.source_tree -cne $env:PRODUCT_TREE -or $receipt.language -cne $language -or
        $receipt.fixture.profile_sha256 -cne $state.profile_sha256 -or
        $receipt.review_cancellation -cne 'PASS' -or $receipt.download_cancellation.status -cne 'PASS' -or
        $receipt.download_cancellation.owned_child_exited -ne $true -or
        $receipt.download_resume.status -cne 'PASS' -or $receipt.prepared.status -cne 'PASS' -or
        $receipt.prepared.activation -cne 'NOT_RUN' -or $receipt.prepared.candidate_code_execution -cne 'NOT_RUN' -or
        $receipt.offline_review -cne 'PASS' -or $receipt.owned_cleanup -cne 'PASS' -or
        @($receipt.errors).Count -ne 0 -or @($receipt.cleanup_errors).Count -ne 0 -or
        $receipt.owner_authority -cne 'EXPLICIT_SYNTHETIC_PROFILE' -or
        $receipt.live_publisher -cne 'NOT_QUALIFIED' -or $receipt.production_update_activation -cne 'NOT_RUN') {
      throw 'The exact native UI receipt is incomplete or exceeds its synthetic scope.'
    }
    $locales[$language] = @{
      status=$receipt.status; native_checks=@($receipt.checks).Count
      report_sha256=(Get-FileHash -LiteralPath (Join-Path $evidence ($language + '/qualification.json')) -Algorithm SHA256).Hash.ToLowerInvariant()
      review_cancel=$receipt.review_cancellation; download_cancel=$receipt.download_cancellation.status
      range_resume=$receipt.download_resume.status; new_folder=$receipt.prepared.status
      offline=$receipt.offline_review; owned_cleanup=$receipt.owned_cleanup
    }
  }
  $integrity = @'
import hashlib,json,os,pathlib,runpy,sys
bundle,source,original=map(lambda value:pathlib.Path(value).resolve(strict=True),sys.argv[1:4])
raw=(bundle/'bundle-manifest.json').read_bytes()
assert raw==original.read_bytes()
manifest=json.loads(raw)
assert manifest['source_commit']==os.environ['PRODUCT_SHA'] and manifest['source_tree']==os.environ['PRODUCT_TREE']
runpy.run_path(str(source/'packaging/install_windows.py'))['verify'](bundle,manifest_bytes=raw)
print(json.dumps({'status':'PASS','source_commit':os.environ['PRODUCT_SHA'],'source_tree':os.environ['PRODUCT_TREE'],'manifest_sha256':hashlib.sha256(raw).hexdigest(),'complete_original_bundle_unchanged':True},sort_keys=True))
'@
  $integrity | & $installed -I -B -X utf8 - $bundle $Product (Join-Path $Work 'original-bundle-manifest.json') 2>&1 | Tee-Object (Join-Path $evidence 'installed-integrity.json')
  if ($LASTEXITCODE -ne 0) { throw 'The complete original installed bundle changed.' }
  git diff --exit-code
  if ($LASTEXITCODE -ne 0) { throw 'The installed qualification changed tracked product source.' }
} catch {
  $primary = $_
} finally {
  $env:LOCALAPPDATA = $originalLocal
  $env:WIN_PD_OVERRIDE_LOCAL_APPDATA = $originalOverride
  try {
    $hostPython = if (Test-Path -LiteralPath $installed) { $installed } else { $bootstrap }
    $after = Observe-OwnFirewall $hostPython
  } catch { $cleanup.Add('Post-native firewall observation: ' + $_.Exception.Message) }
  if ($mayOwnCertificate) {
    $store = [Security.Cryptography.X509Certificates.X509Store]::new('Root','CurrentUser')
    try {
      $store.Open([Security.Cryptography.X509Certificates.OpenFlags]::ReadWrite)
      $own = $store.Certificates.Find([Security.Cryptography.X509Certificates.X509FindType]::FindByThumbprint,$state.tls_thumbprint,$false)
      if ($own.Count -gt 1) { throw 'More than one certificate matches the owned thumbprint.' }
      if ($own.Count -eq 1) {
        if ((Hash-Bytes $own[0].RawData) -cne $state.tls_der_sha256) { throw 'The owned certificate bytes changed; preserve ambiguous state.' }
        $removeBefore = @(Read-CurrentUserRoots)
        Write-OwnedCaPhase 'remove' 'start' $removeBefore $null
        $store.Remove($own[0])
        Write-OwnedCaPhase 'remove' 'done' $removeBefore @(Read-CurrentUserRoots)
      }
    } catch { $cleanup.Add('Owned CurrentUser root removal: ' + $_.Exception.Message) }
    finally { $store.Close(); $store.Dispose() }
  }
  try {
    $rootAfter = @(Read-CurrentUserRoots)
    if (-not (Same-RootInventory $rootBefore $rootAfter)) {
      throw 'The exact original CurrentUser root inventory was not retained.'
    }
  } catch { $cleanup.Add('CurrentUser root readback: ' + $_.Exception.Message) }
  foreach ($rule in $rules) {
    try { Remove-NetFirewallRule -Name $rule -ErrorAction Stop }
    catch { $cleanup.Add('Owned firewall rule removal: ' + $_.Exception.Message) }
  }
  foreach ($profile in $profilesBefore) {
    try { Set-NetFirewallProfile -Profile $profile.Name -Enabled $profile.Enabled -ErrorAction Stop }
    catch { $cleanup.Add('Original firewall profile restoration: ' + $_.Exception.Message) }
  }
  try {
    $remainingActive = @(Get-NetFirewallRule -PolicyStore ActiveStore -ErrorAction Stop |
      Where-Object { $_.Name -in $rules })
    $remainingPersistent = @(Get-NetFirewallRule -PolicyStore PersistentStore -ErrorAction Stop |
      Where-Object { $_.Name -in $rules })
    if ($remainingActive.Count -ne 0 -or $remainingPersistent.Count -ne 0) {
      throw 'An owned temporary rule remains after cleanup.'
    }
    $profilesAfter = @(Get-NetFirewallProfile -PolicyStore PersistentStore -ErrorAction Stop | Select-Object Name,Enabled)
    $originalStates = @($profilesBefore | ForEach-Object { [string]$_.Name + ':' + [string]$_.Enabled } | Sort-Object)
    $restoredStates = @($profilesAfter | ForEach-Object { [string]$_.Name + ':' + [string]$_.Enabled } | Sort-Object)
    if (($originalStates -join ',') -cne ($restoredStates -join ',')) {
      throw 'The exact original persistent firewall profile states were not restored.'
    }
    $policyCleanup = @{ status='PASS'; owned_active_rules=0; owned_persistent_rules=0
      original_profiles=$profilesBefore; restored_profiles=$profilesAfter }
  } catch { $cleanup.Add('Native firewall cleanup readback: ' + $_.Exception.Message) }
  $certificate.Dispose()
  $proof = @{
    schema='resonance-installed-signed-update-platform/1'
    source_commit=$env:PRODUCT_SHA; source_tree=$env:PRODUCT_TREE; tooling_commit=$env:GITHUB_SHA
    fixture_sha256=$FixtureSha256; owner_authority='EXPLICIT_SYNTHETIC_PROFILE'
    live_publisher='NOT_QUALIFIED'; production_update_activation='NOT_RUN'
    before=$before; after=$after; locales=$locales; cleanup_errors=@($cleanup)
    policy_cleanup=$policyCleanup
    current_user_certificate=@{
      added=$certificateAdded; thumbprint=$state.tls_thumbprint; sha256=$state.tls_der_sha256
      store='CurrentUser/Root'; original=$rootBefore; restored=$rootAfter
    }
    status=$(if ($null -eq $primary -and $cleanup.Count -eq 0 -and $null -ne $before -and $null -ne $after -and $locales.Count -eq 2 -and $certificateAdded -and $null -ne $policyCleanup) {'PASS'} else {'FAIL'})
  }
  $proof | ConvertTo-Json -Depth 12 | Set-Content -LiteralPath (Join-Path $evidence 'native-platform.json') -Encoding utf8NoBOM
  Pop-Location
}
if ($null -ne $primary) { throw $primary }
if ($cleanup.Count -ne 0) { throw ('Native environment cleanup failed: ' + ($cleanup -join '; ')) }
if ($proof.status -cne 'PASS') { throw 'The complete observed native platform qualification did not pass.' }
