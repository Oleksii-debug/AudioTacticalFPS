# Qualification tooling: reuse the existing sealed CORE18 / CPython3.11.18 route.
param(
  [Parameter(Mandatory=$true)][string]$ApplicationCheckout,
  [Parameter(Mandatory=$true)][string]$Work,
  [Parameter(Mandatory=$true)][string]$Evidence,
  [ValidateSet('Prepare','Verify')][string]$Stage = 'Prepare',
  [string]$QualifiedApplicationWheel = ''
)
$ErrorActionPreference = 'Stop'
$ApplicationCheckout = (Resolve-Path -LiteralPath $ApplicationCheckout).Path
$Work = [System.IO.Path]::GetFullPath($Work)
$Evidence = [System.IO.Path]::GetFullPath($Evidence)
$expectedCommit = '48f08eea2b57d42e83d45493fda24c9df9db3898'
$expectedTree = '9cc9e4fdd5bf4fc45bc0c988042891531b76edeb'
$qualifiedWheelName = 'universal_research_library-0.2.0.dev3-py3-none-any.whl'
$qualifiedWheelBytes = 2737344
$qualifiedWheelSha = 'a0f4875d8270975b1e2b52e946963eb2d06c3afe7d950a2678671cf4aa68e580'
Push-Location -LiteralPath $ApplicationCheckout
try {
  $source = (git --no-replace-objects rev-parse HEAD).Trim()
  if ($LASTEXITCODE -ne 0 -or $source -ne $expectedCommit) { throw 'Use the exact accepted application checkout.' }
  $tree = (git --no-replace-objects rev-parse 'HEAD^{tree}').Trim()
  if ($LASTEXITCODE -ne 0 -or $tree -ne $expectedTree) { throw 'The application tree changed.' }
  git --no-replace-objects diff --exit-code HEAD --
  if ($LASTEXITCODE -ne 0) { throw 'Tracked application files changed.' }
  $core = Join-Path $Work 'core'
  $prepared = Join-Path $Work 'prepared'
  $bootstrap = Join-Path $prepared 'runtime/python.exe'
  $installed = Join-Path $prepared '.venv/Scripts/python.exe'
  New-Item -ItemType Directory -Force $Evidence | Out-Null
  if ($Stage -eq 'Prepare') {
    if (Test-Path -LiteralPath $Work) { throw 'The CORE preparation directory must be new.' }
    $wheelhouse = Join-Path $Work 'wheelhouse'
    $firstParty = Join-Path $Work 'application'
    New-Item -ItemType Directory -Force $wheelhouse, $firstParty | Out-Null
    python -m pip install --only-binary=:all: setuptools==84.2.1 wheel==0.48.0 'packaging>=25,<27'
    if ($LASTEXITCODE -ne 0) { throw 'The existing build tools failed to install.' }
    python -m pip download --only-binary=:all: --no-deps --require-hashes -r packaging/windows-cp311.lock --dest $wheelhouse
    if ($LASTEXITCODE -ne 0) { throw 'The exact CORE18 wheel acquisition failed.' }
    if ($QualifiedApplicationWheel) {
      if (-not [System.IO.Path]::IsPathFullyQualified($QualifiedApplicationWheel)) { throw 'Use an absolute qualified application wheel path.' }
      $retainedWheel = Get-Item -LiteralPath $QualifiedApplicationWheel -Force
      if ($retainedWheel -isnot [System.IO.FileInfo] -or ($retainedWheel.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0 -or [string]$retainedWheel.LinkType -ne '') { throw 'The qualified application wheel must be an ordinary unlinked file.' }
      if ($retainedWheel.Name -cne $qualifiedWheelName -or $retainedWheel.Length -ne $qualifiedWheelBytes -or (Get-FileHash -LiteralPath $retainedWheel.FullName -Algorithm SHA256).Hash.ToLowerInvariant() -cne $qualifiedWheelSha) { throw 'The exact retained Windows application wheel differs.' }
      $retainedCopy = Join-Path $firstParty $qualifiedWheelName
      if (Test-Path -LiteralPath $retainedCopy) { throw 'The first-party wheel copy must be new.' }
      [System.IO.File]::Copy($retainedWheel.FullName, $retainedCopy, $false)
      $copiedWheel = Get-Item -LiteralPath $retainedCopy -Force
      if ($copiedWheel.Length -ne $qualifiedWheelBytes -or (Get-FileHash -LiteralPath $retainedCopy -Algorithm SHA256).Hash.ToLowerInvariant() -cne $qualifiedWheelSha) { throw 'The retained wheel changed during its exclusive copy.' }
    } else {
      python -m pip wheel --no-build-isolation --no-deps --wheel-dir $firstParty .
      if ($LASTEXITCODE -ne 0) { throw 'Application wheel creation failed.' }
    }
    $app = @(Get-ChildItem -LiteralPath $firstParty -Filter '*.whl')
    if ($app.Count -ne 1) { throw 'Expected exactly one first-party application wheel.' }
    $pythonLock = Get-Content packaging/windows-python.json -Raw | ConvertFrom-Json
    $archive = Join-Path $Work 'python.tar.gz'
    Invoke-WebRequest -Uri $pythonLock.download.url -OutFile $archive
    if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant() -ne $pythonLock.download.sha256) { throw 'The pinned Python archive checksum differs.' }
    python -B packaging/build_windows_bundle.py --wheel $app[0].FullName --wheelhouse $wheelhouse --lock packaging/windows-cp311.lock --sbom packaging/windows-sbom.cdx.json --python-archive $archive --source-commit $source --output $core
    if ($LASTEXITCODE -ne 0) { throw 'The existing sealed CORE builder failed.' }
    $corePython = Join-Path $core 'runtime/python.exe'
    $helper = Join-Path $core 'tools/native-copy/setup_local_native_copy.py'
    $sourceManifest = (Get-FileHash -LiteralPath (Join-Path $core 'bundle-manifest.json') -Algorithm SHA256).Hash
    if (Test-Path (Join-Path $core '.venv')) { throw 'The source core is already installed.' }
    & $corePython -I -B -X utf8 $helper --output $prepared --ui-language uk 2>&1 | Tee-Object (Join-Path $Evidence 'core-native-plan.txt')
    if ($LASTEXITCODE -ne 0 -or (Test-Path -LiteralPath $prepared)) { throw 'Plan mode failed or wrote an output.' }
    & $corePython -I -B -X utf8 $helper --download --output $prepared --ui-language uk 2>&1 | Tee-Object (Join-Path $Evidence 'core-native-prepare.txt')
    if ($LASTEXITCODE -ne 0) { throw 'The shipped local native-copy preparation failed.' }
    if ((Get-FileHash -LiteralPath (Join-Path $core 'bundle-manifest.json') -Algorithm SHA256).Hash -ne $sourceManifest) { throw 'The source bundle changed.' }
    if ((Test-Path (Join-Path $core '.venv')) -or (Test-Path (Join-Path $prepared '.venv'))) { throw 'Preparation unexpectedly installed an environment.' }
    if (@(Get-ChildItem -LiteralPath $Work -Directory -Filter 'resonance-native-setup-*').Count -ne 0) { throw 'The setup worker retained temporary native files.' }
    $programs = @($bootstrap, (Join-Path $prepared 'runtime/pythonw.exe'), $installed, (Join-Path $prepared '.venv/Scripts/pythonw.exe')) | ForEach-Object { [System.IO.Path]::GetFullPath($_) }
    $rules = @()
    $profilesBefore = @(Get-NetFirewallProfile -ErrorAction Stop | Select-Object Name, Enabled)
    try {
      Set-NetFirewallProfile -Profile Domain, Private, Public -Enabled True -ErrorAction Stop
      if (@(Get-NetFirewallProfile | Where-Object { $_.Enabled -ne 'True' }).Count -ne 0) { throw 'Offline installation requires enabled firewall profiles.' }
      foreach ($direction in @('Inbound','Outbound')) {
        foreach ($program in $programs) {
          $rule = 'resonance-owner-core-' + [Guid]::NewGuid().ToString('N')
          New-NetFirewallRule -Name $rule -DisplayName $rule -Direction $direction -Action Block -Program $program -Profile Any -ErrorAction Stop | Out-Null
          $rules += $rule
        }
      }
      $active = @(Get-NetFirewallRule -PolicyStore ActiveStore -Name $rules -ErrorAction Stop)
      if ($active.Count -ne 2 * $programs.Count -or @($active | Where-Object { $_.Enabled -ne 'True' -or $_.Action -ne 'Block' }).Count -ne 0) { throw 'The installed CORE firewall rules are not active.' }
      foreach ($direction in @('Inbound','Outbound')) {
        $selected = @($active | Where-Object { $_.Direction -eq $direction })
        $filters = @($selected | Get-NetFirewallApplicationFilter -ErrorAction Stop | Select-Object -ExpandProperty Program | ForEach-Object { [System.IO.Path]::GetFullPath($_) })
        if ($selected.Count -ne $programs.Count -or @(Compare-Object ($programs | Sort-Object) ($filters | Sort-Object)).Count -ne 0) { throw 'A CORE firewall program/direction differs.' }
      }
      $env:PIP_CONFIG_FILE = 'NUL'
      Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
      & $bootstrap -I -B -X utf8 (Join-Path $prepared 'install_windows.py') 2>&1 | Tee-Object (Join-Path $Evidence 'core-offline-install.txt')
      if ($LASTEXITCODE -ne 0) { throw 'The ordinary offline CORE installation failed.' }
      & $installed -I -B -m pip check 2>&1 | Tee-Object (Join-Path $Evidence 'core-pip-check.txt')
      if ($LASTEXITCODE -ne 0) { throw 'The installed CORE dependency closure is inconsistent.' }
      & $installed -I -B -m carr_library.native_checks --bundle-root $prepared 2>&1 | Tee-Object (Join-Path $Evidence 'core-native-checks.txt')
      if ($LASTEXITCODE -ne 0) { throw 'The installed CORE native load check failed.' }
      & $installed -I -B -m carr_library --self-test 2>&1 | Tee-Object (Join-Path $Evidence 'core-self-test.txt')
      if ($LASTEXITCODE -ne 0) { throw 'The actual installed CORE self-test failed.' }
    } finally {
      foreach ($rule in $rules) { Remove-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue }
      foreach ($profile in $profilesBefore) { Set-NetFirewallProfile -Profile $profile.Name -Enabled $profile.Enabled -ErrorAction SilentlyContinue }
    }
  }
  $proofName = if ($Stage -eq 'Prepare') { 'source-wheel-before.json' } else { 'source-wheel-after.json' }
  $sourceProof = Join-Path $Evidence $proofName
  $checkSourceWheel = @'
import hashlib, json, pathlib, runpy, shutil, subprocess, sys
bundle, project, target = (pathlib.Path(value).resolve() for value in sys.argv[1:4])
commit, tree = sys.argv[4:6]
git = pathlib.Path(shutil.which('git')).resolve(strict=True)
assert git.is_absolute() and sys.flags.isolated and sys.dont_write_bytecode
def current(*args):
    return subprocess.check_output([str(git), '--no-replace-objects', '-C', str(project), *args], timeout=15)
assert current('rev-parse', 'HEAD').decode().strip() == commit
assert current('rev-parse', 'HEAD^{tree}').decode().strip() == tree
current('diff', '--exit-code', 'HEAD', '--')
raw = (bundle / 'bundle-manifest.json').read_bytes()
manifest = json.loads(raw)
assert manifest['source_commit'] == commit and manifest['source_tree'] == tree
wheels = [name for name in manifest['files'] if name.startswith('wheelhouse/universal_research_library-') and name.endswith('.whl')]
assert len(wheels) == 1
wheel = (bundle / wheels[0]).resolve(strict=True)
assert wheel.is_relative_to(bundle)
verifier = project / 'packaging/source_wheel.py'
assert verifier.read_bytes() == current('show', commit + ':carr-library/packaging/source_wheel.py')
proof = runpy.run_path(str(verifier))['verify_application_wheel'](wheel, project.parent, commit)
assert proof['source_commit'] == commit and proof['source_tree'] == tree
assert proof['wheel_sha256'] == manifest['files'][wheels[0]]
assert proof['required_runtime_files'] == 475
proof.update(status='PASS', wheel_relative=wheels[0], manifest_sha256=hashlib.sha256(raw).hexdigest(),
             verifier_sha256=hashlib.sha256(verifier.read_bytes()).hexdigest())
target.write_text(json.dumps(proof, indent=2, sort_keys=True) + '\n', encoding='utf-8')
print(json.dumps(proof, sort_keys=True))
'@
  $checkSourceWheel | & python -I -B -X utf8 - $prepared $ApplicationCheckout $sourceProof $source $tree 2>&1 | Tee-Object (Join-Path $Evidence ($proofName + '.txt'))
  if ($LASTEXITCODE -ne 0) { throw 'The full build-host source-wheel verification failed.' }
  if ($QualifiedApplicationWheel) {
    $qualifiedProof = Get-Content -LiteralPath $sourceProof -Raw | ConvertFrom-Json
    if ($qualifiedProof.wheel_sha256 -cne $qualifiedWheelSha -or $qualifiedProof.wheel_relative -cne ('wheelhouse/' + $qualifiedWheelName)) { throw 'The installed CORE did not consume the exact retained Windows wheel.' }
  }
  if ($Stage -eq 'Verify') {
    $before = Get-Content -LiteralPath (Join-Path $Evidence 'source-wheel-before.json') -Raw
    $after = Get-Content -LiteralPath $sourceProof -Raw
    if ($before -cne $after) { throw 'The full source-wheel proof changed after engine consumption.' }
  } else {
    @{ status='READY'; application_commit=$source; application_tree=$tree; bundle=$prepared; installed_python=$installed; source_proof=$sourceProof; source_proof_sha256=(Get-FileHash -LiteralPath $sourceProof -Algorithm SHA256).Hash.ToLowerInvariant(); core_dependencies=18; model_inference='NOT_RUN' } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $Evidence 'core-state.json') -Encoding utf8
  }
} finally {
  Pop-Location
}
