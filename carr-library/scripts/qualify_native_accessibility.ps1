# This file is qualification tooling. The application checkout remains exact 52d8e37.
$ErrorActionPreference = 'Stop'
$source = (git --no-replace-objects rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or $source -ne '52d8e377992ac68c86cf598cdc3f69d15e66c726') { throw 'Use the exact 52d8e37 application checkout.' }
$applicationCheckout = (Get-Location).Path
$qualification = (Resolve-Path (Join-Path $env:GITHUB_WORKSPACE 'qualification/carr-library')).Path
$qualificationCommit = (git --no-replace-objects -C $qualification rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or $qualificationCommit -ne $env:GITHUB_SHA) { throw 'Qualification tooling differs from the workflow commit.' }
$work = $env:CARR_NATIVE_SETUP_WORK
$nvdaInstaller = Join-Path $work 'nvda_2026.3.2.exe'
$nvdaWork = Join-Path $work 'nvda-private-qualification'
$ErrorActionPreference = 'Stop'
$bundle = Join-Path $env:CARR_NATIVE_SETUP_WORK 'prepared'
$bootstrap = Join-Path $bundle 'runtime/python.exe'
$installed = Join-Path $bundle '.venv/Scripts/python.exe'
$env:CARR_PROGRAM_DIR = $bundle
$env:CARR_OCR_DIR = Join-Path $bundle 'ocr'
$env:TESSDATA_PREFIX = Join-Path $bundle 'ocr/tessdata'
$env:PIP_CONFIG_FILE = 'NUL'
Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue
# source_wheel.py is build tooling and uses packaging from the build host.
# The sealed CORE runtime verifies its immutable JSON result with stdlib only.
$sourceProof = Join-Path (Resolve-Path ci-results).Path 'native-current-source-wheel-before.json'
$checkSourceWheel = @'
import hashlib, json, pathlib, runpy, subprocess, sys
bundle = pathlib.Path(sys.argv[1]).resolve(strict=True)
project = pathlib.Path.cwd().resolve(strict=True)
commit = sys.argv[2]
target = pathlib.Path(sys.argv[3]).resolve()
assert sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode
assert sys.version_info[:2] == (3, 11)
assert commit == '52d8e377992ac68c86cf598cdc3f69d15e66c726'
assert subprocess.check_output(['git', '--no-replace-objects', 'rev-parse', 'HEAD'], text=True, timeout=10).strip() == commit
assert subprocess.check_output(['git', '--no-replace-objects', 'rev-parse', 'HEAD^{tree}'], text=True, timeout=10).strip() == 'c9abece6d9dd8a49a3280aff2ab9ad623427b492'
manifest_bytes = (bundle / 'bundle-manifest.json').read_bytes()
manifest = json.loads(manifest_bytes)
assert manifest['source_commit'] == commit
wheels = [name for name in manifest['files'] if name.startswith('wheelhouse/universal_research_library-') and name.endswith('.whl')]
assert len(wheels) == 1
wheel = (bundle / wheels[0]).resolve(strict=True)
assert wheel.is_relative_to(bundle) and wheel.is_file()
verifier = project / 'packaging/source_wheel.py'
proof = runpy.run_path(str(verifier))['verify_application_wheel'](wheel, project.parent, commit)
assert proof['source_commit'] == commit
assert proof['wheel_sha256'] == manifest['files'][wheels[0]]
assert proof['source_tree'] == manifest['source_tree'] == 'c9abece6d9dd8a49a3280aff2ab9ad623427b492'
proof.update(status='PASS', wheel_relative=wheels[0],
             manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest(),
             verifier_sha256=hashlib.sha256(verifier.read_bytes()).hexdigest())
target.write_text(json.dumps(proof, indent=2, sort_keys=True) + '\n', encoding='utf-8')
print(json.dumps(proof, sort_keys=True))
'@
$checkSourceWheel | & python -I -B -X utf8 - $bundle $source $sourceProof 2>&1 | Tee-Object ci-results/native-current-source-wheel-before.txt
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$sourceProofHash = (Get-FileHash -LiteralPath $sourceProof -Algorithm SHA256).Hash.ToLowerInvariant()
$checkInstalled = @'
import hashlib, importlib.metadata, json, pathlib, runpy, subprocess, sys, zipfile
bundle = pathlib.Path(sys.argv[1]).resolve(strict=True)
project = pathlib.Path.cwd().resolve(strict=True)
commit = sys.argv[2]
target = pathlib.Path(sys.argv[3]).resolve()
proof_bytes = pathlib.Path(sys.argv[4]).resolve(strict=True).read_bytes()
assert hashlib.sha256(proof_bytes).hexdigest() == sys.argv[5]
assert sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode
assert pathlib.Path(sys.prefix).resolve(strict=True) == (bundle / '.venv').resolve(strict=True)
assert pathlib.Path(sys.executable).resolve(strict=True) == (bundle / '.venv/Scripts/python.exe').resolve(strict=True)
assert (bundle / '.venv/.installation-complete').is_file()
assert commit == '52d8e377992ac68c86cf598cdc3f69d15e66c726'
assert subprocess.check_output(['git', '--no-replace-objects', 'rev-parse', 'HEAD'], text=True, timeout=10).strip() == commit
assert subprocess.check_output(['git', '--no-replace-objects', 'rev-parse', 'HEAD^{tree}'], text=True, timeout=10).strip() == 'c9abece6d9dd8a49a3280aff2ab9ad623427b492'
import carr_library, bootstrap
site = (bundle / '.venv/Lib/site-packages').resolve(strict=True)
origins = {name: pathlib.Path(module.__file__).resolve(strict=True).parent
           for name, module in (('carr_library', carr_library), ('bootstrap', bootstrap))}
assert all(path == (site / name).resolve(strict=True) for name, path in origins.items())
assert str(project / 'src') not in sys.path and str(project) not in sys.path
checker = runpy.run_path(str(project / 'scripts/ci_check.py'))
identity = {}
exec(checker['INSTALLED_IDENTITY'], identity)
assert identity['verify_packaged_python'](project, origins) == 474
manifest_bytes = (bundle / 'bundle-manifest.json').read_bytes()
manifest = json.loads(manifest_bytes)
assert manifest['source_commit'] == commit
wheels = [name for name in manifest['files'] if name.startswith('wheelhouse/universal_research_library-') and name.endswith('.whl')]
assert len(wheels) == 1
wheel = (bundle / wheels[0]).resolve(strict=True)
assert wheel.is_relative_to(bundle) and wheel.is_file()
proof = json.loads(proof_bytes)
assert proof['status'] == 'PASS' and proof['source_commit'] == commit
assert proof['wheel_relative'] == wheels[0]
assert proof['manifest_sha256'] == hashlib.sha256(manifest_bytes).hexdigest()
assert proof['verifier_sha256'] == hashlib.sha256((project / 'packaging/source_wheel.py').read_bytes()).hexdigest()
assert proof['wheel_sha256'] == hashlib.sha256(wheel.read_bytes()).hexdigest() == manifest['files'][wheels[0]]
assert proof['source_tree'] == manifest['source_tree'] == 'c9abece6d9dd8a49a3280aff2ab9ad623427b492'
distribution = importlib.metadata.distribution('universal-research-library')
assert pathlib.Path(distribution.locate_file('')).resolve(strict=True) == site
count = 0
with zipfile.ZipFile(wheel) as archive:
    members = [info for info in archive.infolist() if not info.is_dir()]
    assert len(members) == len({info.filename for info in members}) == 563
    for info in members:
        if info.filename.endswith('.dist-info/RECORD'):
            continue
        installed = pathlib.Path(distribution.locate_file(info.filename)).resolve(strict=True)
        assert installed.is_relative_to(site)
        assert installed.read_bytes() == archive.read(info.filename), info.filename
        count += 1
assert count == 562
result = dict(status='PASS', source_commit=commit, source_tree=proof['source_tree'],
              wheel_sha256=proof['wheel_sha256'], manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest(),
              source_wheel_proof_sha256=hashlib.sha256(proof_bytes).hexdigest(),
              installed_python_files=474, installed_wheel_members=count, archive_wheel_members=len(members),
              python=sys.executable, prefix=sys.prefix, isolated=True,
              package_origins={name: str(path) for name, path in origins.items()},
              profile='Existing sealed core native accessibility qualification; not full55 or installer lifecycle acceptance.')
target.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n', encoding='utf-8')
print(json.dumps(result, sort_keys=True))
'@
$programs = @($bootstrap, (Join-Path $bundle 'runtime/pythonw.exe'), $installed, (Join-Path $bundle '.venv/Scripts/pythonw.exe'), (Join-Path $bundle 'ocr/tesseract.exe')) | ForEach-Object { [System.IO.Path]::GetFullPath($_) }
$programs += [System.IO.Path]::GetFullPath($nvdaInstaller)
$rules = @()
$profilesBefore = @(Get-NetFirewallProfile -ErrorAction Stop | Select-Object Name, Enabled)
try {
  Set-NetFirewallProfile -Profile Domain, Private, Public -Enabled True -ErrorAction Stop
  if (@(Get-NetFirewallProfile | Where-Object { $_.Enabled -ne 'True' }).Count -ne 0) { throw 'Offline qualification requires enabled firewall profiles.' }
  foreach ($program in $programs) {
    $rule = 'resonance-native-preinstall-' + [Guid]::NewGuid().ToString('N')
    New-NetFirewallRule -Name $rule -DisplayName $rule -Direction Outbound -Action Block -Program $program -Profile Any -ErrorAction Stop | Out-Null
    $rules += $rule
  }
  $active = @(Get-NetFirewallRule -PolicyStore ActiveStore -Name $rules -ErrorAction Stop)
  if ($active.Count -ne $programs.Count -or @($active | Where-Object { $_.Enabled -ne 'True' -or $_.Direction -ne 'Outbound' -or $_.Action -ne 'Block' }).Count -ne 0) { throw 'The offline runtime block is not active.' }
  $filters = @($active | Get-NetFirewallApplicationFilter -ErrorAction Stop | Select-Object -ExpandProperty Program | ForEach-Object { [System.IO.Path]::GetFullPath($_) })
  if (@(Compare-Object ($programs | Sort-Object) ($filters | Sort-Object)).Count -ne 0) { throw 'The offline block does not match the bootstrap, installed interpreters and OCR executable.' }
  & $bootstrap -I -B -X utf8 (Join-Path $bundle 'install_windows.py') 2>&1 | Tee-Object ci-results/native-offline-install.txt
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  $checkInstalled | & $installed -I -B -X utf8 - $bundle $source (Join-Path (Resolve-Path ci-results).Path 'native-current-installed-before.json') $sourceProof $sourceProofHash 2>&1 | Tee-Object ci-results/native-current-installed-before.txt
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & $installed -I -B -m pip check 2>&1 | Tee-Object ci-results/native-installed-dependencies.txt
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & $installed -I -B -m carr_library.native_checks --bundle-root $bundle 2>&1 | Tee-Object ci-results/native-installed-load.txt
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & $installed -I -B -m carr_library --self-test 2>&1 | Tee-Object ci-results/native-installed-self-test.txt
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & $installed -I -B scripts/windows_installer_launchers_smoke.py --bundle $bundle 2>&1 | Tee-Object ci-results/native-installed-launchers.txt
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  $commit = (git rev-parse HEAD).Trim()
  & $installed -I -B -X utf8 scripts/windows_installed_desktop_smoke.py --bundle $bundle --source-commit $commit --report ci-results/native-installed-desktop.json 2>&1 | Tee-Object ci-results/native-installed-desktop.txt
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  & $installed -I -B -X utf8 scripts/windows_transcription_smoke.py --native --output ci-results/native-gate-transcription.json 2>&1 | Tee-Object ci-results/native-gate-transcription.txt
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  # The verified installer itself is already covered by $programs.
  & $installed -I -B -X utf8 scripts/windows_installed_nvda_smoke.py --prepare --bundle $bundle --source-commit $source --installer $nvdaInstaller --work-dir $nvdaWork --report ci-results/native-gate-nvda-prepare.json 2>&1 | Tee-Object ci-results/native-gate-nvda-prepare.txt
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  $nvdaPrepared = Get-Content ci-results/native-gate-nvda-prepare.json -Raw | ConvertFrom-Json
  if ($nvdaPrepared.status -ne 'PREPARED' -or $nvdaPrepared.source_commit -ne $source -or @($nvdaPrepared.executables).Count -eq 0) { throw 'The private NVDA preparation did not produce its verified executable inventory.' }
  $nvdaPrefix = [System.IO.Path]::GetFullPath((Join-Path $nvdaWork 'portable')) + [System.IO.Path]::DirectorySeparatorChar
  foreach ($candidate in $nvdaPrepared.executables) {
    $program = [System.IO.Path]::GetFullPath($candidate)
    if (-not $program.StartsWith($nvdaPrefix, [StringComparison]::OrdinalIgnoreCase) -or -not (Test-Path -LiteralPath $program -PathType Leaf)) { throw 'An NVDA executable escaped the private portable tree.' }
    $rule = 'resonance-nvda-generated-speech-' + [Guid]::NewGuid().ToString('N')
    $rules += $rule
    $programs += $program
    New-NetFirewallRule -Name $rule -DisplayName $rule -Direction Outbound -Action Block -Program $program -Profile Any -Enabled True -ErrorAction Stop | Out-Null
  }
  $active = @(Get-NetFirewallRule -PolicyStore ActiveStore -Name $rules -ErrorAction Stop)
  if ($active.Count -ne $programs.Count -or @($active | Where-Object { $_.Enabled -ne 'True' -or $_.Direction -ne 'Outbound' -or $_.Action -ne 'Block' }).Count -ne 0) { throw 'Application and private NVDA outbound blocks are not active.' }
  $filters = @($active | Get-NetFirewallApplicationFilter -ErrorAction Stop | Select-Object -ExpandProperty Program | ForEach-Object { [System.IO.Path]::GetFullPath($_) })
  if (@(Compare-Object ($programs | Sort-Object) ($filters | Sort-Object)).Count -ne 0) { throw 'Offline execution rules do not cover the exact application and NVDA programs.' }
  & $installed -I -B -X utf8 scripts/windows_installed_nvda_smoke.py --run --bundle $bundle --source-commit $source --work-dir $nvdaWork --report ci-results/native-gate-nvda.json 2>&1 | Tee-Object ci-results/native-gate-nvda.txt
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  $runInstalledResearch = @'
import hashlib, importlib.util, json, pathlib, runpy, subprocess, sys
root = pathlib.Path(sys.argv[1]).resolve(strict=True)
commit = sys.argv[2]
report_path = pathlib.Path(sys.argv[3]).resolve()
qualification = pathlib.Path(sys.argv[4]).resolve(strict=True)
qualification_commit = sys.argv[5]
script = pathlib.Path(sys.argv[6]).resolve(strict=True)
arguments = sys.argv[6:]
project = pathlib.Path.cwd().resolve(strict=True)
expected_qualification = (project.parent.parent / 'qualification/carr-library').resolve(strict=True)
if (qualification != expected_qualification or qualification == project
        or qualification.is_relative_to(project) or project.is_relative_to(qualification)):
    raise ValueError('Native qualification requires separate exact application and tooling checkouts.')
if (subprocess.check_output(['git', '--no-replace-objects', '-C', str(qualification),
                             'rev-parse', 'HEAD'], text=True, timeout=10).strip() != qualification_commit
        or subprocess.check_output(['git', '--no-replace-objects', '-C', str(project),
                                    'rev-parse', 'HEAD'], text=True, timeout=10).strip() != commit
        or commit != '52d8e377992ac68c86cf598cdc3f69d15e66c726'):
    raise ValueError('Native qualification checkout identities changed.')
modes = {'native_res11_academic_edition_smoke.py': 'academic_edition',
         'native_nvda_research_smoke.py': 'nvda_research'}
mode = modes[script.name]
if script != qualification / 'tests/ui' / script.name or not report_path.is_relative_to(project / 'ci-results'):
    raise ValueError('Native research qualification requires its exact tooling helper and application evidence directory.')
def no_checkout_import_paths():
    for value in sys.path:
        path = pathlib.Path(value or '.').resolve()
        if any(path.is_relative_to(checkout) for checkout in (project, qualification)):
            raise ValueError('A source checkout is present on the installed qualification import path.')
no_checkout_import_paths()
if (not sys.flags.isolated or not sys.dont_write_bytecode
        or pathlib.Path(sys.prefix).resolve(strict=True) != (root / '.venv').resolve(strict=True)):
    raise ValueError('Native research qualification requires the isolated installed interpreter.')
input_specs = [
    ('tests/ui/native_res11_academic_edition_smoke.py',
     '27f550ef6389dd533a133e110bf271aa2d3f57b6', '27f550ef6389dd533a133e110bf271aa2d3f57b6'),
]
if mode == 'nvda_research':
    input_specs += [
        ('tests/ui/native_nvda_research_smoke.py',
         'f51b0afdb7dab4a2e406b6a5c0da9b400868492b', '6ff36f7772d4b38ef5239602bfcde8496776c9eb'),
        ('tests/ui/nvda_capture_plugin.py',
         '81461ceb09294396ce7ccbc39954719a38c2ab31', '81461ceb09294396ce7ccbc39954719a38c2ab31'),
        ('scripts/windows_installed_nvda_smoke.py',
         'b522f8f3aead468577110d6cba392d27e1a5fc67', 'b522f8f3aead468577110d6cba392d27e1a5fc67'),
    ]
def bound_inputs():
    records = {}
    for relative, expected, baseline in input_specs:
        path = (qualification / relative).resolve(strict=True)
        source = (project / relative).resolve(strict=True)
        if not path.is_relative_to(qualification) or not source.is_relative_to(project):
            raise ValueError('Native qualification helper escaped its declared checkout.')
        payload, source_payload = path.read_bytes(), source.read_bytes()
        git_blob = lambda data: hashlib.sha1(b'blob ' + str(len(data)).encode('ascii') + b'\0' + data).hexdigest()
        if git_blob(payload) != expected or git_blob(source_payload) != baseline:
            raise ValueError('Native qualification helper or immutable source baseline differs: ' + relative)
        records[relative] = dict(qualification_git_blob=expected, source_baseline_git_blob=baseline,
            qualification_sha256=hashlib.sha256(payload).hexdigest(),
            source_baseline_sha256=hashlib.sha256(source_payload).hexdigest())
    return records
input_records = bound_inputs()
origin_guard = runpy.run_path(str(qualification / 'tests/ui/native_res11_academic_edition_smoke.py'))[
    'require_installed_origins']
import carr_library, bootstrap
from carr_library.native_runtime import activate_bundled_runtime
native_handle = activate_bundled_runtime(bundle_root=root)
if native_handle is None:
    raise ValueError('Native research qualification requires the locally prepared runtime.')
origins = {name: pathlib.Path(module.__file__).resolve(strict=True).parent
           for name, module in (('carr_library', carr_library), ('bootstrap', bootstrap))}
if not all(path.is_relative_to(root / '.venv') for path in origins.values()):
    raise ValueError('Native research qualification must load the actual installed application.')
origin_records = {name: dict(path=str(path / '__init__.py'),
                            sha256=hashlib.sha256((path / '__init__.py').read_bytes()).hexdigest())
                  for name, path in origins.items()}
loaded_before = origin_guard(sys.prefix, (project, qualification), origin_records)
spec = importlib.util.spec_from_file_location('research_existing_ci', project / 'scripts/ci_check.py')
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)
identity = {}
exec(checker.INSTALLED_IDENTITY, identity)
checked_before = identity['verify_packaged_python'](project, origins)
manifest_bytes = (root / 'bundle-manifest.json').read_bytes()
if json.loads(manifest_bytes)['source_commit'] != commit:
    raise ValueError('Native research qualification received a different source installation.')
input_hashes = {name: record['qualification_sha256'] for name, record in input_records.items()}
sys.argv = arguments
try:
    runpy.run_path(str(script), run_name='__main__')
except SystemExit as finished:
    if finished.code not in (None, 0):
        raise
checked_after = identity['verify_packaged_python'](project, origins)
if checked_after != checked_before or (root / 'bundle-manifest.json').read_bytes() != manifest_bytes:
    raise ValueError('The installed research candidate changed during native execution.')
no_checkout_import_paths()
loaded_after = origin_guard(sys.prefix, (project, qualification), origin_records)
if bound_inputs() != input_records:
    raise ValueError('A native research observation helper or source baseline changed while running.')
raw = report_path.read_bytes()
result = json.loads(raw)
if result.get('status') != 'PASS':
    raise ValueError('The native research helper did not produce an actual PASS report.')
binding = dict(status='PASS', mode=mode, source_commit=commit,
               qualification_commit=qualification_commit, qualification_root=str(qualification),
               manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest(),
               bundle=str(root), application_pid=__import__('os').getpid(),
               installed_python_files=checked_after, package_bytes_before_and_after='PASS',
               origins={name: str(path) for name, path in origins.items()},
               loaded_origins_before=loaded_before, loaded_origins_after=loaded_after,
               helper_sha256=input_hashes, helper_source_baselines=input_records,
               report_sha256=hashlib.sha256(raw).hexdigest(), report_bytes=len(raw))
report_path.with_name(report_path.stem + '-installed-binding.json').write_text(
    json.dumps(binding, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
print('PASS: exact installed research bytes remained unchanged before and after native execution.', flush=True)
'@
  foreach ($language in @('en', 'uk')) {
    $academicReport = Join-Path (Resolve-Path 'ci-results').Path "native-gate-academic-edition-$language.json"
    $academicScript = Join-Path $qualification 'tests/ui/native_res11_academic_edition_smoke.py'
    $runInstalledResearch | & $installed -I -B -X utf8 - $bundle $source $academicReport $qualification $qualificationCommit $academicScript --installed --application-checkout $applicationCheckout --language $language --timeout 90 --report $academicReport 2>&1 | Tee-Object "ci-results/native-gate-academic-edition-$language.txt"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $researchOutput = Join-Path (Resolve-Path 'ci-results').Path "native-gate-nvda-research-$language"
    $researchReport = Join-Path $researchOutput 'result.json'
    $researchScript = Join-Path $qualification 'tests/ui/native_nvda_research_smoke.py'
    $runInstalledResearch | & $installed -I -B -X utf8 - $bundle $source $researchReport $qualification $qualificationCommit $researchScript --nvda-root (Join-Path $nvdaWork 'portable') --output $researchOutput --ui-language $language --speech-output text 2>&1 | Tee-Object "ci-results/native-gate-nvda-research-$language.txt"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  }
  # The existing voice/corpus helper deliberately requires source imports.
  # Keep that guard and report its result separately from installed observations.
  $previousPythonPath = $env:PYTHONPATH
  try {
    $env:PYTHONPATH = (Join-Path (Get-Location).Path 'src') + [IO.Path]::PathSeparator + (Get-Location).Path
    & $installed -B -X utf8 -c "import runpy,sys; from carr_library.native_runtime import activate_bundled_runtime; handle=activate_bundled_runtime(); assert handle is not None; script=sys.argv[1]; sys.argv=sys.argv[1:]; runpy.run_path(script,run_name='__main__')" scripts/windows_dialog_locale_smoke.py --voice-only --expected-source-root (Join-Path (Get-Location).Path 'src') --expected-source-commit $source --output ci-results/native-gate-source-voice-corpus.json 2>&1 | Tee-Object ci-results/native-gate-source-voice-corpus.txt
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  } finally {
    if ($null -eq $previousPythonPath) { Remove-Item Env:PYTHONPATH -ErrorAction SilentlyContinue }
    else { $env:PYTHONPATH = $previousPythonPath }
  }
  $checkInstalled | & $installed -I -B -X utf8 - $bundle $source (Join-Path (Resolve-Path ci-results).Path 'native-current-installed-after.json') $sourceProof $sourceProofHash 2>&1 | Tee-Object ci-results/native-current-installed-after.txt
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  if ((Get-FileHash ci-results/native-current-installed-before.json -Algorithm SHA256).Hash -ne (Get-FileHash ci-results/native-current-installed-after.json -Algorithm SHA256).Hash) { throw 'Installed candidate or sealed manifest changed during native observation.' }
  $sourceProofAfter = Join-Path (Resolve-Path ci-results).Path 'native-current-source-wheel-after.json'
  $checkSourceWheel | & python -I -B -X utf8 - $bundle $source $sourceProofAfter 2>&1 | Tee-Object ci-results/native-current-source-wheel-after.txt
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  if ((Get-FileHash -LiteralPath $sourceProofAfter -Algorithm SHA256).Hash.ToLowerInvariant() -ne $sourceProofHash) { throw 'Exact committed source-wheel verification changed during native observation.' }
  if ((Get-FileHash -LiteralPath $sourceProof -Algorithm SHA256).Hash.ToLowerInvariant() -ne $sourceProofHash) { throw 'The source-wheel proof changed during native observation.' }
  @{ status='PASS'; source_commit=$source; profile='existing sealed core'; offline_install='PASS'; native_dependencies='PASS'; self_test='PASS'; desktop='PASS'; installed_transcription_uia_msaa_tab='PASS'; installed_nvda_landing='PASS'; installed_nvda_research_studio_en_uk='PASS'; source_voice_corpus_uia_msaa_tab='PASS'; installed_python_files=474; installed_wheel_members=562; archive_wheel_members=563; actual_model_inference='NOT_RUN'; human_listening='NOT_RUN'; physical_keyboard='NOT_RUN'; full55_bundle='NOT_RUN'; installer_lifecycle='NOT_RUN'; public_distribution='NOT_RUN' } | ConvertTo-Json | Set-Content ci-results/native-accessibility-qualification.json
} finally {
  foreach ($rule in $rules) { Remove-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue }
  foreach ($profile in $profilesBefore) {
    Set-NetFirewallProfile -Profile $profile.Name -Enabled $profile.Enabled -ErrorAction SilentlyContinue
  }
}
