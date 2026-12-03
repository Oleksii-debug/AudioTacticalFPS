$bundleWork = Join-Path $env:RUNNER_TEMP 'carr-bundle-ci'
$wheelhouse = Join-Path $bundleWork 'wheelhouse'
$applicationWheels = Join-Path $bundleWork 'application'
$baseBundle = Join-Path $bundleWork 'base bundle'
$bundle = Join-Path $bundleWork 'complete bundle'
New-Item -ItemType Directory -Force $wheelhouse, $applicationWheels | Out-Null
& $env:CARR_PYTHON -m pip download --only-binary=:all: --no-deps --require-hashes -r packaging/windows-semantic-cp311.lock --dest $wheelhouse
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $env:CARR_PYTHON -m pip wheel --no-deps --wheel-dir $applicationWheels .
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$wheels = @(Get-ChildItem -LiteralPath $applicationWheels -Filter '*.whl')
if ($wheels.Count -ne 1) { throw 'Expected exactly one application wheel.' }
$applicationWheel = $wheels[0].FullName
$runtime = Get-Content packaging/windows-python.json -Raw | ConvertFrom-Json
$pythonArchive = Join-Path $bundleWork 'windows-python.tar.gz'
Invoke-WebRequest -Uri $runtime.download.url -OutFile $pythonArchive
$archiveHash = (Get-FileHash -LiteralPath $pythonArchive -Algorithm SHA256).Hash.ToLowerInvariant()
if ($archiveHash -ne $runtime.download.sha256) { throw 'Pinned Python archive checksum mismatch.' }
$ocr = Join-Path $bundleWork 'ocr'
$ocrSource = Join-Path $bundleWork 'ocr-corresponding-source.tar'
if (!(Test-Path -LiteralPath $ocrSource -PathType Leaf) -or $ocr -ne $env:CARR_CI_OCR_DIR) { throw 'Verified source-test OCR runtime is missing.' }
$nativeLock = Get-Content packaging/native-runtime/source-lock.json -Raw | ConvertFrom-Json
$nativePackage = Join-Path $bundleWork 'native-runtime.conda'
Invoke-WebRequest -Uri $nativeLock.package.url -OutFile $nativePackage
if ((Get-Item -LiteralPath $nativePackage).Length -ne $nativeLock.package.size) { throw 'Pinned native package size mismatch.' }
if ((Get-FileHash -LiteralPath $nativePackage -Algorithm SHA256).Hash.ToLowerInvariant() -ne $nativeLock.package.sha256) { throw 'Pinned native package checksum mismatch.' }
$nativeRuntime = Join-Path $bundleWork 'native-runtime'
& $env:CARR_PYTHON packaging/prepare_native_runtime.py --package $nativePackage --output $nativeRuntime | Tee-Object 'ci-results/native-runtime-preparation.json'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$sourceCommit = (git rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $env:CARR_PYTHON packaging/build_windows_bundle.py --wheel $applicationWheel --wheelhouse $wheelhouse --lock packaging/windows-semantic-cp311.lock --sbom packaging/windows-semantic-sbom.cdx.json --python-archive $pythonArchive --model-dir $env:CARR_CI_MODEL_DIR --model-manifest $env:CARR_CI_MODEL_MANIFEST --ocr-dir $ocr --ocr-source-archive $ocrSource --audio-dir $env:CARR_CI_AUDIO_DIR --launcher-dir $env:CARR_CI_LAUNCHER --spellcheck-wheel $env:CARR_SPELLCHECK_WHEEL --source-commit $sourceCommit --output $baseBundle | Tee-Object 'ci-results/full-bundle-build.json'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
# Exercise the shipped pre-install route with only the bundled Python.
# The exact setup-only decompressor is acquired into a disposable
# child workspace; it is never part of the application wheel lock.
$corePython = Join-Path $baseBundle 'runtime/python.exe'
$nativeSetup = Join-Path $baseBundle 'tools/native-copy/setup_local_native_copy.py'
& $corePython -I -B -X utf8 $nativeSetup --output $bundle 2>&1 | Tee-Object 'ci-results/local-native-setup-plan.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if (Test-Path -LiteralPath $bundle) { throw 'The read-only native setup plan created an output.' }
& $corePython -I -B -X utf8 $nativeSetup --download --output $bundle 2>&1 | Tee-Object 'ci-results/full-bundle-native-runtime.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$manifest = Join-Path $bundle 'bundle-manifest.json'
# The selected spelling wheel extends the 55-pin source SBOM.
$baseSbom = (Get-FileHash -Algorithm SHA256 -LiteralPath 'packaging/windows-semantic-sbom.cdx.json').Hash.ToLowerInvariant()
$deriveSbom = @'
import hashlib, importlib.util, json, pathlib, sys
project = pathlib.Path.cwd()
spec = importlib.util.spec_from_file_location('bundle_sbom_source', project / 'packaging/build_windows_bundle.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
base = json.loads((project / 'packaging/windows-semantic-sbom.cdx.json').read_bytes())
pins = builder.read_lock(project / 'packaging/windows-semantic-cp311.lock')
actual = {(builder.canonicalize_name(row['name']), row['version']) for row in base['components']}
assert base['bomFormat'] == 'CycloneDX' and base['specVersion'] == '1.5'
assert len(pins) == len(base['components']) == len(actual) == 55
assert actual == {(name, version) for name, (version, _hashes) in pins.items()}
spelling = builder.spellcheck_snapshot(pathlib.Path(sys.argv[1]))
expected = builder.spellcheck_sbom_bytes(base, spelling)
print(hashlib.sha256(expected).hexdigest())
'@
$expectedSbom = $deriveSbom | & $env:CARR_PYTHON -I -B - $env:CARR_SPELLCHECK_WHEEL
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if ($expectedSbom -isnot [string] -or $expectedSbom -notmatch '^[0-9a-f]{64}$') { throw 'Invalid derived SBOM checksum.' }
$sealedSbom = Join-Path $bundle 'runtime-sbom.cdx.json'
if (!(Test-Path -LiteralPath $sealedSbom -PathType Leaf)) { throw 'Missing sealed SBOM' }
$actualSbom = (Get-FileHash -Algorithm SHA256 -LiteralPath $sealedSbom).Hash.ToLowerInvariant()
$sbomManifest = Get-Content -Raw -LiteralPath $manifest | ConvertFrom-Json
if ($actualSbom -ne $expectedSbom -or $sbomManifest.files.'runtime-sbom.cdx.json' -ne $expectedSbom) { throw 'SBOM seal mismatch' }
@{ status='PASS'; sha256=$actualSbom; base_sha256=$baseSbom; base_components=55; optional_component='spylls==0.1.7+carr.1'; sealed_components=56 } | ConvertTo-Json | Set-Content 'ci-results/sealed-sbom.json'
# Keep the existing final seal and generated metadata before executing
# the installation. These exact bytes are needed to reconstruct the
# Windows payload later; hashes alone cannot reproduce CRLF metadata,
# native FFmpeg observations or the source-bound launcher receipt.
# This fixed metadata allowlist never captures runtime/model binaries,
# the installed environment, private inputs or arbitrary JSON files.
$captureBundleMetadata = @'
import hashlib, importlib.util, json, pathlib, subprocess, sys, tempfile
from carr_library.file_publication import publish_directory_no_replace

def capture_bundle_metadata(bundle, output, commit, *, project=None):
    project = pathlib.Path.cwd() if project is None else pathlib.Path(project)
    bundle, output = pathlib.Path(bundle).absolute(), pathlib.Path(output).absolute()
    spec = importlib.util.spec_from_file_location('trusted_metadata_verifier', project / 'packaging/install_windows.py')
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    raw = verifier._read_metadata(bundle, bundle / 'bundle-manifest.json', verifier.MAX_MANIFEST)
    manifest = verifier._manifest(bundle, raw)
    tree = subprocess.check_output(['git', 'rev-parse', commit + '^{tree}'], cwd=project.parent, text=True).strip()
    if manifest.get('source_commit') != commit or manifest.get('source_tree') != tree:
        raise ValueError('The retained bundle must match the exact selected source and tree.')
    if any(manifest.get(flag) is not True for flag in verifier._OPTIONAL_FLAGS):
        raise ValueError('The complete Windows profile is required for this metadata capture.')
    metadata = {'bundle-manifest.json': raw}
    for name in ('application-source.json', 'install.lock', 'runtime-sbom.cdx.json',
                 'python-provenance.json', 'native-launcher-build.json', 'spelling-component.json',
                 'models/minilm-manifest.json', 'ocr/ocr-manifest.json',
                 'native-runtime/native-manifest.json', 'audio-runtime/ffmpeg-runtime.json',
                 'notices/wheels/SOURCES.json', 'notices/spelling/spellcheck-sbom.json'):
        if name not in manifest['files']:
            raise ValueError('Missing sealed reconstruction metadata: ' + name)
        metadata[name] = verifier._read_metadata(bundle, bundle / name, verifier.MAX_MANIFEST,
                                                 expected=manifest['files'][name])
    proof = verifier._decode_metadata(metadata['application-source.json'])
    wheels = [name for name in manifest['files']
              if name.startswith('wheelhouse/universal_research_library-') and name.endswith('.whl')]
    if (len(wheels) != 1 or type(proof) is not dict or proof.get('source_commit') != commit
            or proof.get('source_tree') != tree
            or proof.get('wheel_sha256') != manifest['files'][wheels[0]]
            or verifier._file_digest(bundle, bundle / wheels[0]) != proof['wheel_sha256']):
        raise ValueError('The retained application source and wheel identity differ.')
    with tempfile.TemporaryDirectory(prefix='bundle-metadata-', dir=output.parent) as temporary:
        stage = pathlib.Path(temporary) / 'metadata'
        stage.mkdir()
        for name, content in metadata.items():
            destination = stage / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(content)
            if destination.read_bytes() != content:
                raise ValueError('Retained metadata differs from its sealed bytes: ' + name)
        if verifier._read_metadata(bundle, bundle / 'bundle-manifest.json', verifier.MAX_MANIFEST) != raw:
            raise ValueError('The bundle manifest changed during metadata capture.')
        publish_directory_no_replace(stage, output)
    return dict(status='SEALED_NOT_INSTALLED', source_commit=commit, source_tree=tree,
                manifest_sha256=hashlib.sha256(raw).hexdigest(),
                wheel_sha256=proof['wheel_sha256'], metadata_files=len(metadata))

if __name__ == '__main__':
    print(json.dumps(capture_bundle_metadata(*sys.argv[1:4]), sort_keys=True))
'@
$captureBundleMetadata | & $env:CARR_PYTHON -I -B - $bundle 'ci-results/tested-bundle-metadata' $sourceCommit | Tee-Object 'ci-results/sealed-bundle-metadata.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$manifestBefore = (Get-FileHash -LiteralPath $manifest -Algorithm SHA256).Hash
$bundledPython = Join-Path $bundle 'runtime/python.exe'
$installedPython = Join-Path $bundle '.venv/Scripts/python.exe'
# Finish test-only acquisition before the offline execution boundary.
$testWheels = Join-Path $env:RUNNER_TEMP 'carr-test-wheels'
New-Item -ItemType Directory -Force $testWheels | Out-Null
& $env:CARR_PYTHON -m pip download --only-binary=:all: --dest $testWheels pytest==9.0.2 reportlab==4.4.9
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
# Optional trusted-client test tooling stays outside the sealed 55-pin wheelhouse.
& $env:CARR_PYTHON -m pip download --only-binary=:all: --no-deps --require-hashes -r packaging/trusted-client.lock --dest $testWheels
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
# Keep the approved Piper/model qualification runtime outside the sealed bundle.
$piperRuntime = Join-Path $bundleWork 'piper-studio-runtime'
$piperOutput = Join-Path $bundleWork 'piper-studio-result'
& $env:CARR_PYTHON -I -B -X utf8 scripts/prepare_piper_studio_runtime.py --destination $piperRuntime 2>&1 | Tee-Object 'ci-results/full-bundle-piper-preparation.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$programs = @($bundledPython, (Join-Path $bundle 'runtime/pythonw.exe'), $installedPython, (Join-Path $bundle '.venv/Scripts/pythonw.exe'), (Join-Path $bundle 'ocr/tesseract.exe'), (Join-Path $bundle 'audio-runtime/ffmpeg.exe'), (Join-Path $piperRuntime 'piper.exe'), (Join-Path $bundle 'audio-runtime/ffprobe.exe'), (Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'), (Join-Path $env:SystemRoot 'SysWOW64/WindowsPowerShell/v1.0/powershell.exe')) | ForEach-Object { [System.IO.Path]::GetFullPath($_) }
$rulePrefix = 'CARR-offline-' + [guid]::NewGuid().ToString('N')
$ruleNames = @()
$profilesBefore = @(Get-NetFirewallProfile -ErrorAction Stop | Select-Object Name, Enabled)
try {
# Temporary rules on this disposable CI VM. Fail before execution if
# Windows Firewall cannot enforce every runtime program's outbound block.
Set-NetFirewallProfile -Profile Domain, Private, Public -Enabled True -ErrorAction Stop
foreach ($program in $programs) {
  $ruleName = $rulePrefix + '-' + $ruleNames.Count
  $ruleNames += $ruleName
  New-NetFirewallRule -Name $ruleName -DisplayName $ruleName -Direction Outbound -Action Block -Profile Any -Program $program -Enabled True -ErrorAction Stop | Out-Null
}
$profiles = @(Get-NetFirewallProfile -ErrorAction Stop)
if (@($profiles | Where-Object { $_.Enabled -ne 'True' }).Count -ne 0) { throw 'Offline checks require enabled Windows Firewall profiles.' }
$active = @(Get-NetFirewallRule -PolicyStore ActiveStore -Name $ruleNames -ErrorAction Stop)
if ($active.Count -ne $programs.Count -or @($active | Where-Object { $_.Enabled -ne 'True' -or $_.Direction -ne 'Outbound' -or $_.Action -ne 'Block' }).Count -ne 0) { throw 'Offline execution rules are not active.' }
$filters = @($active | Get-NetFirewallApplicationFilter -ErrorAction Stop | Select-Object -ExpandProperty Program | ForEach-Object { [System.IO.Path]::GetFullPath($_) })
if (@(Compare-Object ($programs | Sort-Object) ($filters | Sort-Object)).Count -ne 0) { throw 'Offline execution rules do not cover the intended programs.' }
@{ status='PASS'; profiles_enabled=@($profiles.Name); outbound_blocked_programs=$filters; phase='installation, native desktop, multilingual inference and scanned-source research' } | ConvertTo-Json -Depth 4 | Set-Content 'ci-results/full-bundle-firewall.json'
& $bundledPython -I -B (Join-Path $bundle 'install_windows.py') 2>&1 | Tee-Object 'ci-results/core-bundle-install.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -m carr_library --self-test | Tee-Object 'ci-results/core-bundle-self-test.json'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
# Run the exact sealed source helper with installed-package isolation
# and the existing outbound firewall block. Plan mode must not acquire
# or prepare audio and must not create its proposed external folder.
$localAudioPlan = Join-Path $bundleWork 'local-audio-plan-only'
if (Test-Path -LiteralPath $localAudioPlan) { throw 'The local audio plan target must start absent.' }
& $installedPython -I -B -X utf8 (Join-Path $bundle 'tools/audio-setup/setup_local_audio.py') --output $localAudioPlan 2>&1 | Tee-Object 'ci-results/full-bundle-local-audio-plan.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if (Test-Path -LiteralPath $localAudioPlan) { throw 'Plan-only local audio setup created an output directory.' }
# Retain the default English plan and exercise both explicit shipped languages.
$audioSourceLock = Get-Content -Raw -LiteralPath (Join-Path $bundle 'tools/audio-setup/audio-runtime/source-lock.json') | ConvertFrom-Json
$defaultPlanText = Get-Content -Raw -Encoding utf8 -LiteralPath 'ci-results/full-bundle-local-audio-plan.txt'
$planTitles = @{ en='Resonance: local FFmpeg FULL setup'; uk='Resonance: локальне налаштування FFmpeg FULL' }
$planNotices = @{ en='Plan only: no archive is downloaded and no runtime folder is created.'; uk='Це лише план: архів не завантажується, папка аудіокомпонентів не створюється.' }
$versionLabels = @{ en='Version: '; uk='Версія: ' }
foreach ($value in @($planTitles.en, $planNotices.en, ($versionLabels.en + $audioSourceLock.release), $audioSourceLock.archive.sha256, $audioSourceLock.archive.url, $audioSourceLock.archive.size_bytes, $localAudioPlan, '--interactive', '--download')) {
  if (!$defaultPlanText.Contains([string]$value)) { throw 'The default English plan omitted a required instruction or exact runtime pin.' }
}
foreach ($language in @('uk', 'en')) {
  $localizedPlan = Join-Path $bundleWork ('local-audio-plan-only-' + $language)
  $localizedLog = 'ci-results/full-bundle-local-audio-plan-' + $language + '.txt'
  if (Test-Path -LiteralPath $localizedPlan) { throw 'The localized plan target must start absent.' }
  & $installedPython -I -B -X utf8 (Join-Path $bundle 'tools/audio-setup/setup_local_audio.py') --language $language --output $localizedPlan 2>&1 | Tee-Object $localizedLog
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
  if (Test-Path -LiteralPath $localizedPlan) { throw 'A localized plan created its proposed runtime folder.' }
  $localizedText = Get-Content -Raw -Encoding utf8 -LiteralPath $localizedLog
  foreach ($value in @($planTitles[$language], $planNotices[$language], ($versionLabels[$language] + $audioSourceLock.release), $audioSourceLock.archive.sha256, $audioSourceLock.archive.url, $audioSourceLock.archive.size_bytes, $localizedPlan, '--interactive', '--download')) {
    if (!$localizedText.Contains([string]$value)) { throw 'A localized plan omitted a required instruction or changed the approved runtime pins.' }
  }
}
@{ status='PASS'; default_language='en'; explicit_languages=@('uk','en'); plan_only=$true; outputs_created=$false; archive_sha256=$audioSourceLock.archive.sha256 } | ConvertTo-Json | Set-Content 'ci-results/full-bundle-local-audio-language-plans.json'
& $installedPython -I -B scripts/ocr_catalog_smoke.py --model-directory (Join-Path $bundle 'ocr/tessdata') | Tee-Object 'ci-results/offline-bundle-ocr-catalogue.json'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_installer_launchers_smoke.py --bundle $bundle 2>&1 | Tee-Object 'ci-results/installed-launchers.json'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_installed_desktop_smoke.py --bundle $bundle --source-commit $sourceCommit --report ci-results/full-bundle-installed-desktop.json 2>&1 | Tee-Object 'ci-results/full-bundle-installed-desktop.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
# This probe imports wx first: hold the application's verified DLL
# directory handle before loading that native extension.
& $installedPython -I -B -c "import runpy,sys; from carr_library.native_runtime import activate_bundled_runtime; handle=activate_bundled_runtime(); assert handle is not None; runpy.run_path(sys.argv[1],run_name='__main__')" (Resolve-Path tests/ui/probe_source_open_native.py).Path 2>&1 | Tee-Object 'ci-results/core-bundle-native.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -c "import runpy,sys; from carr_library.native_runtime import activate_bundled_runtime; handle=activate_bundled_runtime(); assert handle is not None; runpy.run_path(sys.argv[1],run_name='__main__')" (Resolve-Path scripts/windows_academic_smoke.py).Path 2>&1 | Tee-Object 'ci-results/full-bundle-academic-native.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_citation_styles_smoke.py 2>&1 | Tee-Object 'ci-results/full-bundle-citation-styles.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_book_batch_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-book-batch.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_assistant_schedule_smoke.py --output ci-results/full-bundle-native-schedule.json 2>&1 | Tee-Object 'ci-results/full-bundle-native-schedule.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_managed_queue_smoke.py --native --output ci-results/full-bundle-native-managed-queue.json 2>&1 | Tee-Object 'ci-results/full-bundle-native-managed-queue.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_legacy_playlist_smoke.py --native --output ci-results/full-bundle-native-legacy-queue.json 2>&1 | Tee-Object 'ci-results/full-bundle-native-legacy-queue.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_assistant_templates_smoke.py --output ci-results/full-bundle-native-templates.json 2>&1 | Tee-Object 'ci-results/full-bundle-native-templates.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B tests/ui/probe_large_source_import_native.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-large-source.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_translation_smoke.py --output ci-results/full-bundle-translation-native.json 2>&1 | Tee-Object 'ci-results/full-bundle-translation-native.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_translation_smoke.py --local --output ci-results/full-bundle-translation-native-local.json 2>&1 | Tee-Object 'ci-results/full-bundle-translation-native-local.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_language_matrix_smoke.py 2>&1 | Tee-Object 'ci-results/full-bundle-language-matrix.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B tests/audio/native_playback_probe.py 2>&1 | Tee-Object 'ci-results/full-bundle-native-playback.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B tests/ui/native_save_all_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-save-all.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_audio_effects_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-audio-effects.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_clip_editor_smoke.py 2>&1 | Tee-Object 'ci-results/full-bundle-native-clip-editing.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_live_reading_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-live-reading.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_media_overlay_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-recorded-reading.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_playback_controls_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-playback-controls.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_media_conversion_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-media-conversion.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_spellcheck_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-spelling-review.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_reader_appearance_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-reader-appearance.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_speech_preparation_smoke.py --native --output ci-results/full-bundle-native-speech-preparation.json 2>&1 | Tee-Object 'ci-results/full-bundle-native-speech-preparation.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_incremental_backup_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-incremental-backup.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_progress_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-progress.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_transcription_smoke.py --native --output ci-results/full-bundle-native-transcription.json 2>&1 | Tee-Object 'ci-results/full-bundle-native-transcription.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_legacy_transcription_smoke.py --native --output ci-results/full-bundle-native-legacy-transcription.json 2>&1 | Tee-Object 'ci-results/full-bundle-native-legacy-transcription.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Remove-Item Env:CARR_FFMPEG -ErrorAction SilentlyContinue
& $installedPython -I -B -c "import runpy,sys; from carr_library.native_runtime import activate_bundled_runtime; handle=activate_bundled_runtime(); assert handle is not None; from carr_library.audio.runtime import resolve_ffmpeg; from pathlib import Path; assert resolve_ffmpeg().samefile(Path(sys.prefix).parent/'audio-runtime/ffmpeg.exe'); runpy.run_path(sys.argv[1],run_name='__main__')" (Resolve-Path scripts/windows_audio_smoke.py).Path 2>&1 | Tee-Object 'ci-results/full-bundle-audio-native.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
# The unchanged real Piper scenario now imports only this installed application.
# Reuse the established process owner, 16 MiB log caps and a five-minute child bound.
$runInstalledPiper = @'
import os, pathlib, runpy, sys
project = pathlib.Path.cwd().resolve(strict=True)
runner = runpy.run_path(str(project / 'scripts/ci_check.py'))
child = runner['NETWORK_POLICY'] + runner['INSTALLED_IDENTITY'] + r"""
import hashlib, importlib, json, pathlib, runpy, sys
project, bundle, runtime, output = [pathlib.Path(p).resolve() for p in sys.argv[1:5]]
source_commit = sys.argv[5]
assert sys.platform == 'win32' and sys.flags.isolated and sys.dont_write_bytecode
assert pathlib.Path(sys.executable).resolve(strict=True) == (bundle / '.venv/Scripts/python.exe').resolve(strict=True)
assert pathlib.Path(sys.prefix).resolve(strict=True) == (bundle / '.venv').resolve(strict=True)
assert (bundle / '.venv/.installation-complete').is_file()
manifest_path = bundle / 'bundle-manifest.json'
manifest_bytes = manifest_path.read_bytes()
manifest = json.loads(manifest_bytes)
assert manifest['source_commit'] == source_commit
site = (bundle / '.venv/Lib/site-packages').resolve(strict=True)
selected = {}
for name in ('carr_library', 'bootstrap'):
    package = importlib.import_module(name)
    selected[name] = pathlib.Path(package.__file__).resolve(strict=True).parent
    assert selected[name] == (site / name).resolve(strict=True), name
checked = verify_packaged_python(project, selected)
wheel_names = [name for name in manifest['files']
               if name.startswith('wheelhouse/universal_research_library-') and name.endswith('.whl')]
assert len(wheel_names) == 1
wheel = bundle / wheel_names[0]
wheel_source = runpy.run_path(str(project / 'packaging/source_wheel.py'))
proof = wheel_source['verify_application_wheel'](wheel, project.parent, source_commit)
assert proof['wheel_sha256'] == manifest['files'][wheel_names[0]]
assert proof['source_tree'] == manifest['source_tree']
helpers = ('scripts/qualify_piper_studio.py', 'scripts/prepare_piper_studio_runtime.py',
           'scripts/ci_check.py', 'packaging/source_wheel.py')
helper_hashes = {}
for relative in helpers:
    current = (project / relative).read_bytes()
    committed = wheel_source['_git'](project.parent, 'show', source_commit + ':carr-library/' + relative)
    assert current == committed, relative
    helper_hashes[relative] = hashlib.sha256(current).hexdigest()
from carr_library.native_runtime import activate_bundled_runtime
native_handle = activate_bundled_runtime(bundle_root=bundle)
assert native_handle is not None
from carr_library.audio.runtime import resolve_ffmpeg
ffmpeg = (bundle / 'audio-runtime/ffmpeg.exe').resolve(strict=True)
assert resolve_ffmpeg().samefile(ffmpeg)
assert (ffmpeg.parent / 'ffprobe.exe').is_file()
harness = project / 'scripts/qualify_piper_studio.py'
sys.argv = [str(harness), '--manifest', str(runtime / 'manifest.json'),
            '--ffmpeg', str(ffmpeg), '--output', str(output)]
runpy.run_path(str(harness), run_name='__main__')
raw_result = (output / 'result.json').read_bytes()
result = json.loads(raw_result)
required = ['register_and_discover', 'unsupported_mixed_text_rejected', 'save_and_reopen_exact_scene',
            'real_three_speaker_bilingual_render', 'completed_render_reuse',
            'selective_real_speech_rerender', 'backup_restore_and_cache_reuse']
assert result['status'] == 'PASS' and result['source_commit'] == source_commit
assert [phase['name'] for phase in result['phases']] == required
assert all(phase['status'] == 'PASS' for phase in result['phases'])
assert result['harness_sha256'] == helper_hashes['scripts/qualify_piper_studio.py']
assert verify_packaged_python(project, selected) == checked
assert manifest_path.read_bytes() == manifest_bytes
assert hashlib.sha256(wheel.read_bytes()).hexdigest() == proof['wheel_sha256']
for relative, digest in helper_hashes.items():
    assert hashlib.sha256((project / relative).read_bytes()).hexdigest() == digest, relative
# Retain every generated file separately from the application/model inventories.
import os, stat, zipfile
from carr_library.audio.jobs import file_identity, publish_noreplace, verified_reader
assert not output.is_relative_to(runtime) and not runtime.is_relative_to(output)
assert not output.is_relative_to(bundle) and not bundle.is_relative_to(output)
max_bytes, max_entries = 256 * 1024 * 1024, 4096
def production_snapshot():
    pending, files, names, total, entries = [output], {}, set(), 0, 0
    while pending:
        directory = pending.pop()
        info = directory.lstat()
        assert stat.S_ISDIR(info.st_mode) and not (getattr(info, 'st_file_attributes', 0) & 0x400)
        with os.scandir(directory) as children:
            for entry in children:
                entries += 1
                assert entries <= max_entries, 'Piper output exceeded its archive entry budget'
                path = pathlib.Path(entry.path)
                relative = path.relative_to(output).as_posix()
                assert relative and not relative.startswith('/') and '\\' not in relative
                assert '..' not in pathlib.PurePosixPath(relative).parts and ':' not in relative
                assert len(relative) <= 1024 and relative.casefold() not in names
                names.add(relative.casefold())
                info = path.lstat()
                assert not stat.S_ISLNK(info.st_mode) and not (getattr(info, 'st_file_attributes', 0) & 0x400)
                if stat.S_ISDIR(info.st_mode):
                    pending.append(path)
                    continue
                assert stat.S_ISREG(info.st_mode), 'Piper archive accepts only ordinary files'
                total += info.st_size
                assert total <= max_bytes, 'Piper output exceeded its 256 MiB archive budget'
                files[relative] = (path, info.st_size, file_identity(info))
    assert files and total
    return files, total, entries
files, total, entry_count = production_snapshot()
archive = project / 'ci-results/full-bundle-piper-production.zip'
stage = archive.with_suffix('.zip.partial')
assert not archive.exists() and not stage.exists()
inventory = []
with zipfile.ZipFile(stage, 'x', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as retained:
    for relative, (path, expected_size, identity) in sorted(files.items()):
        digest, copied = hashlib.sha256(), 0
        with verified_reader(path, expected_identity=identity) as source, retained.open(relative, 'w') as target:
            while block := source.read(1024 * 1024):
                copied += len(block)
                assert copied <= expected_size
                digest.update(block)
                target.write(block)
        assert copied == expected_size
        inventory.append(dict(path=relative, bytes=copied, sha256=digest.hexdigest()))
after_files, after_total, after_entries = production_snapshot()
assert files == after_files and total == after_total and entry_count == after_entries
assert stage.stat().st_size <= max_bytes + 16 * 1024 * 1024
with zipfile.ZipFile(stage) as retained:
    assert retained.namelist() == [row['path'] for row in inventory]
    for row in inventory:
        assert retained.getinfo(row['path']).file_size == row['bytes']
        with retained.open(row['path']) as member:
            assert hashlib.file_digest(member, 'sha256').hexdigest() == row['sha256']
publish_noreplace(stage, archive)
with archive.open('rb') as stream:
    archive_digest = hashlib.file_digest(stream, 'sha256').hexdigest()
archive_record = dict(status='PASS', source_commit=source_commit, source_tree=proof['source_tree'],
                      application_wheel_sha256=proof['wheel_sha256'],
                      piper_result_sha256=hashlib.sha256(raw_result).hexdigest(),
                      archive=archive.name, archive_bytes=archive.stat().st_size,
                      archive_sha256=archive_digest, source_files=len(inventory),
                      source_bytes=total, source_entry_limit=max_entries, source_byte_limit=max_bytes,
                      contents='Complete successful qualifier output; no external runtime or model tree',
                      files=inventory)
inventory_path = archive.with_suffix('.json')
inventory_bytes = (json.dumps(archive_record, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
with inventory_path.open('xb') as stream:
    stream.write(inventory_bytes)
production_archive = {key: value for key, value in archive_record.items() if key != 'files'}
production_archive['inventory'] = inventory_path.name
production_archive['inventory_sha256'] = hashlib.sha256(inventory_bytes).hexdigest()
modules = {}
for name, module in tuple(sys.modules.items()):
    package = name.split('.')[0]
    if package not in selected:
        continue
    filename = getattr(module, '__file__', None)
    if filename is None:
        assert all(pathlib.Path(p).resolve(strict=True).is_relative_to(selected[package])
                   for p in module.__path__), name
        continue
    path = pathlib.Path(filename).resolve(strict=True)
    assert path.is_relative_to(selected[package]), name
    modules[name] = {'relative_file': path.relative_to(site).as_posix(),
                     'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
receipt = dict(status='PASS', source_commit=source_commit, source_tree=proof['source_tree'],
               installed_python=str(pathlib.Path(sys.executable).resolve()),
               installed_package_files=checked, installed_modules=modules,
               source_wheel=proof, helper_sha256=helper_hashes,
               bundle_manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest(),
               piper_result_sha256=hashlib.sha256(raw_result).hexdigest(),
               runtime_manifest_sha256=result['runtime_manifest_sha256'],
               production_archive=production_archive,
               real_piper_phases=len(required), network_boundary='verified Windows exact-program outbound rules',
               human_listening='NOT_RUN', physical_playback='NOT_RUN', nvda='NOT_RUN')
assert verify_packaged_python(project, selected) == checked
(output / 'installed-origin.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n',
                                             encoding='utf-8')
print(json.dumps({key: value for key, value in receipt.items() if key != 'installed_modules'},
                 ensure_ascii=False), flush=True)
"""
environment = {key: value for key, value in os.environ.items()
               if key.upper() not in ('PYTHONPATH', 'PYTHONHOME', 'SSLKEYLOGFILE', 'FFREPORT')}
command = [sys.executable, '-I', '-B', '-X', 'utf8', '-c', child,
           'offline', str(project), *sys.argv[1:]]
raise SystemExit(runner['_run_test_process'](command, cwd=project, env=environment, timeout=300))
'@
try {
  $runInstalledPiper | & $installedPython -I -B -X utf8 - $bundle $piperRuntime $piperOutput $sourceCommit 2>&1 | Tee-Object 'ci-results/full-bundle-piper-installed.txt'
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
  foreach ($name in @('result.json', 'installed-origin.json', 'failure.txt')) {
    $evidence = Join-Path $piperOutput $name
    if (Test-Path -LiteralPath $evidence -PathType Leaf) {
      Copy-Item -LiteralPath $evidence -Destination (Join-Path 'ci-results' ('full-bundle-piper-' + $name))
    }
  }
}
& $installedPython -I -B -c "import runpy,sys; from carr_library.native_runtime import activate_bundled_runtime; handle=activate_bundled_runtime(); assert handle is not None; sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0],run_name='__main__')" (Resolve-Path tests/ui/probe_portable_sync_native.py).Path --native --encrypted 2>&1 | Tee-Object 'ci-results/full-bundle-encrypted-native.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B tests/ui/probe_advanced_search_native.py 2>&1 | Tee-Object 'ci-results/full-bundle-advanced-search.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B tests/ui/probe_search_pages_native.py 2>&1 | Tee-Object 'ci-results/full-bundle-search-pages.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B tests/ui/probe_streamed_import_native.py 2>&1 | Tee-Object 'ci-results/full-bundle-streamed-import.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $installedPython -I -B scripts/windows_v3_reading_smoke.py 2>&1 | Tee-Object 'ci-results/full-bundle-v3-reading-native.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/windows_ocr_languages_smoke.py --require-bundled 2>&1 | Tee-Object 'ci-results/full-bundle-ocr-languages-native.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if ((Get-FileHash -LiteralPath $manifest -Algorithm SHA256).Hash -ne $manifestBefore) { throw 'Bundle manifest changed during installation or startup.' }
& $bundledPython -I -B -c "import hashlib,importlib.util,json,pathlib,sys; root=pathlib.Path(sys.argv[1]); spec=importlib.util.spec_from_file_location('bundle_verifier',root/'install_windows.py'); module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module); module.verify(root); manifest=json.loads((root/'bundle-manifest.json').read_text()); assert manifest['bundled_model'] and manifest['bundled_ocr'] and manifest['bundled_native_runtime'] and manifest['bundled_audio_runtime']; assert 'runtime-sbom.cdx.json' in manifest['files']; assert hashlib.sha256((root/'runtime-sbom.cdx.json').read_bytes()).hexdigest()==manifest['files']['runtime-sbom.cdx.json']==sys.argv[2]; print(json.dumps(dict(status='PASS',runtime_sbom='VERIFIED',python=sys.version,manifest_unchanged=True,sealed_files_verified=True,model='INCLUDED',ocr='INCLUDED',private_native_runtime='INCLUDED',audio_runtime='INCLUDED',nvda='NOT_RUN')))" $bundle $expectedSbom | Tee-Object 'ci-results/full-bundle-verified.json'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
"CARR_CI_BUNDLE=$bundle" | Out-File -FilePath $env:GITHUB_ENV -Encoding utf8 -Append

$python = Join-Path $bundle '.venv/Scripts/python.exe'
# Test dependencies are installed only after production installation passes.
& $python -I -B -m pip install --no-index --find-links $testWheels pytest==9.0.2 reportlab==4.4.9
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $python -I -B -m pip install --no-index --only-binary=:all: --require-hashes --find-links $testWheels -r packaging/trusted-client.lock
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $python -I -B -m pip check
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
# Run the five previously failing cases in this unmasked embedded interpreter.
$checkEmbeddedFixtures = @'
import importlib, json, locale, os, pathlib, sys
import xml.etree.ElementTree as ET
import carr_library
from carr_library.native_runtime import activate_bundled_runtime
root = pathlib.Path(sys.argv[1]).resolve(strict=True)
assert pathlib.Path(carr_library.__file__).resolve().is_relative_to(root / '.venv')
runtime_handle = activate_bundled_runtime(bundle_root=root)
assert runtime_handle is not None
os.environ['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
import pytest
nodes = [
    'tests/audio/test_managed_projects.py::test_relocated_project_and_recovery_cannot_write_into_old_library',
    'tests/audio/test_managed_projects.py::test_managed_save_as_detaches_output_without_touching_original',
    'tests/audio/test_managed_projects.py::test_project_id_must_match_saved_directory_before_state_changes',
    'tests/audio/test_media_conversion.py::test_playlist_and_video_without_audio_are_not_silent_audio_defaults',
    'tests/citations/test_csl.py::test_all_pinned_resources_and_license_notices_match_manifest',
]
class ExactCases:
    collected = None
    rejected = False
    def pytest_collection_finish(self, session):
        self.collected = [item.nodeid for item in session.items]
        if self.collected != nodes:
            raise pytest.UsageError('The embedded fixture gate must collect exactly the five reviewed cases.')
    def pytest_runtest_logreport(self, report):
        if report.skipped or hasattr(report, 'wasxfail'):
            self.rejected = True
policy = ExactCases()
report = 'ci-results/full-bundle-embedded-fixtures.xml'
status = pytest.main(['-o', 'addopts=', '-o', 'pythonpath=', '-o', 'xfail_strict=true',
                     '--import-mode=importlib', '--junitxml=' + report, *nodes], plugins=[policy])
if status:
    raise SystemExit(status)
cases = list(ET.parse(report).iter('testcase'))
assert policy.collected == nodes and not policy.rejected and len(cases) == 5
assert {case.get('name') for case in cases} == {node.split('::')[1] for node in nodes}
assert all(case.find(tag) is None for case in cases for tag in ('failure', 'error', 'skipped'))
origins = {}
for name in ('carr_library', 'carr_library.ui.audio_studio',
             'carr_library.audio.media_conversion', 'carr_library.citations.csl'):
    path = pathlib.Path(importlib.import_module(name).__file__).resolve(strict=True)
    assert path.is_relative_to(root / '.venv'), name
    origins[name] = str(path)
print(json.dumps(dict(status='PASS', passed=5, failed=0, skipped=0,
                      preferred_encoding=locale.getpreferredencoding(False),
                      utf8_mode=sys.flags.utf8_mode, installed_origins=origins)), flush=True)
'@
$checkEmbeddedFixtures | & $python -I -B - $bundle 2>&1 | Tee-Object 'ci-results/full-bundle-embedded-fixtures.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B scripts/ci_check.py --installed --allow-loopback tests/loopback/test_translation_local_adapter.py tests/security/test_update_https.py 2>&1 | Tee-Object 'ci-results/full-bundle-local-translation-http.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if (!(Select-String -Path 'ci-results/full-bundle-local-translation-http.txt' -Pattern '^PASS: tests/security/test_update_https[.]py: junit_passed=24, failed=0, skipped=0, pytest_exit=0,' -Quiet)) { throw 'The complete installed HTTPS module did not pass all 24 cases.' }
& $python -I -B scripts/installed_sync_probe.py 2>&1 | Tee-Object 'ci-results/full-bundle-encrypted-transfer.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& (Join-Path $bundle 'runtime/python.exe') -I -B -c "import importlib.util,pathlib,sys; root=pathlib.Path(sys.argv[1]); spec=importlib.util.spec_from_file_location('bundle_verifier',root/'install_windows.py'); module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module); module.verify(root); print('PASS: sealed bundle unchanged before installed bulk workflows')" $bundle
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$env:CARR_TEST_MODEL_DIR = Join-Path $bundle 'models/minilm'
$env:CARR_OCR_DIR = Join-Path $bundle 'ocr'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$runInstalledTests = @'
import ctypes, json, os, pathlib, sys
from ctypes import wintypes
import carr_library
from carr_library.native_runtime import activate_bundled_runtime
root = pathlib.Path(sys.argv[1]).resolve()
# Tests that invoke the actual CLI use only the selected bundle's engine
# and model directory. This environment change is confined to this child.
os.environ['PATH'] = str(root / 'ocr') + os.pathsep + os.environ.get('PATH', '')
os.environ['TESSDATA_PREFIX'] = str(root / 'ocr' / 'tessdata')
assert pathlib.Path(carr_library.__file__).resolve().is_relative_to(root / '.venv')
manifest = json.loads((root / 'bundle-manifest.json').read_text())
assert manifest['bundled_model'] and manifest['bundled_ocr'] and manifest['bundled_native_runtime']
runtime_handle = activate_bundled_runtime(bundle_root=root)
assert runtime_handle is not None
import carr_library.acquisition.service, carr_library.acquisition.transport
import carr_library.acquisition.providers, carr_library.ui.acquisition_dialog
for component in (carr_library.acquisition.service, carr_library.acquisition.transport,
                  carr_library.acquisition.providers, carr_library.ui.acquisition_dialog):
    assert pathlib.Path(component.__file__).resolve().is_relative_to(root / '.venv')
import carr_library.extract.ocr_runtime
assert pathlib.Path(carr_library.extract.ocr_runtime.__file__).resolve().is_relative_to(root / '.venv')
import importlib
streamed_modules = ('carr_library.ingest.streamed_text', 'carr_library.ingest.streamed_ingest',
                    'carr_library.citations.streamed_text_attestation', 'carr_library.streamed_import_cli',
                    'carr_library.pending_backup', 'carr_library.ui.import_center',
                    'carr_library.reader.source_file', 'carr_library.ui.source_launch',
                    'carr_library.reader.appearance', 'carr_library.ui.reader_appearance',
                    'carr_library.reader.pacing', 'carr_library.ui.paced_reading',
                    'carr_library.reader.book_source',
                    'carr_library.assistant.translation_structure', 'carr_library.translation_cli',
                    'carr_library.assistant.translation_local',
                    'carr_library.audio.book_cli', 'carr_library.audio.measured_audio',
                    'carr_library.audio.playlist', 'carr_library.ui.playback_queue',
                    'carr_library.assistant.templates', 'carr_library.ui.assistant_templates',
                    'carr_library.assistant.transcription', 'carr_library.assistant.transcription_model',
                    'carr_library.ingest.source_profiles', 'carr_library.backup_capacity',
                    'carr_library.ui.backup_capacity', 'carr_library.large_import_cli',
                    'carr_library.ui.translation_sources',
                    'carr_library.audio.book_audio', 'carr_library.audio.book_batch',
                    'carr_library.audio.book_plan', 'carr_library.audio.book_store',
                    'carr_library.audio.book_export', 'carr_library.ui.book_batch_dialog',
                    'carr_library.conversion.calibre', 'carr_library.assistant.local_tools',
                    'carr_library.assistant.scheduling', 'carr_library.assistant.schedule_model',
                    'carr_library.reader.speech_normalization', 'carr_library.ui.speech_preparation',
                    'carr_library.transcription_cli', 'carr_library.transcription_exports',
                    'carr_library.audio.playback_devices', 'carr_library.audio.recording_monitor',
                    'carr_library.legacy_transcription', 'carr_library.legacy_transcription_schema',
                    'carr_library.legacy_transcription_values', 'carr_library.ui.legacy_transcription',
                    'carr_library.audio.playback_processing', 'carr_library.ui.playback_controls',
                    'carr_library.reader.live_speech', 'carr_library.reader.media_overlay',
                    'carr_library.ui.live_reading', 'carr_library.ui.media_overlay_dialog',
                    'carr_library.incremental_backup', 'carr_library.incremental_backup_cli',
                    'carr_library.ui.incremental_backup_dialog', 'carr_library.sync.vault',
                    'carr_library.sync.service',
                    'bootstrap.vendor.cairn_extractors.hasher')
for name in streamed_modules:
    component = importlib.import_module(name)
    assert pathlib.Path(component.__file__).resolve().is_relative_to(root / '.venv'), name
print(json.dumps({'installed_package': True, 'source_commit': manifest['source_commit']}), flush=True)
import pytest
# Keep the shared workflow list intact while exercising the additive
# contents reader in this same installed-package/native-runtime process.
contents_suites = ['tests/reader/test_ebook_contents.py',
                  'tests/audio/test_dordiai_native_child.py',
                  'tests/audio/test_res03_receipt_provenance.py',
                  'tests/audio/test_res03_stem_inventory.py',
                  'tests/research/test_academic_editions.py',
                  'tests/research/test_academic_library.py',
                  'tests/research/test_bibtex_import.py',
                  'tests/research/test_res11_export_preflight.py',
                  'tests/storage/test_academic_edition_backup.py',
                  'tests/storage/test_academic_migration.py',
                  'tests/storage/test_legacy_state_portability.py',
                  'tests/storage/test_publication_migration.py',
                  'tests/storage/test_res11_bibliographic_edition_compat.py',
                  'tests/ui/test_federated_labels.py',
                  'tests/ui/test_res11_academic_edition.py',
                  'tests/ui/test_res13_academic_locale.py',
                  'tests/ui/test_search_panel_accessibility.py',
                  'tests/test_transcription_receipt.py',
                  'tests/test_transcription_service.py',
                  'tests/test_transcription_stdio.py',
                  'tests/test_transcription_cli.py',
                  'tests/test_transcription_exports.py',
                  'tests/test_transcription_subtitles.py',
                  'tests/test_transcription_subtitle_safety.py',
                  'tests/test_transcription_timing.py',
                  'tests/test_res07_timing_cancellation.py',
                  'tests/test_res07_runtime_finalization.py',
                  'tests/ui/test_transcription_subtitle_editor.py',
                  'tests/ui/test_transcription_dialog_language.py',
                  'tests/storage/test_transcription_backup.py',
                  'tests/storage/test_legacy_transcription_recovery.py',
                  'tests/ui/test_legacy_transcription_recovery.py',
                  'tests/ui/test_transcription_dialog.py',
                  'tests/e2e/test_epub_library.py', 'tests/e2e/test_epub_reading_desk.py',
                  'tests/reader/test_narration.py', 'tests/ui/test_narration_editor.py',
                  'tests/ui/test_save_all.py',
                  'tests/ui/test_save_all_current_drafts.py',
                  'tests/ui/test_shared_progress.py',
                  'tests/ui/test_operation_progress.py',
                  'tests/e2e/test_import_progress.py',
                  'tests/ui/test_productivity.py', 'tests/storage/test_backup_reading_state.py',
                  'tests/storage/test_backup_source_binding_review.py',
                  'tests/extract/test_ocr_languages.py', 'tests/ui/test_ocr_language_dialog.py',
                  'tests/extract/test_ocr_model_catalog.py', 'tests/extract/test_ocr_model_cli.py',
                  'tests/extract/test_ocr_model_store.py', 'tests/extract/test_managed_ocr.py',
                  'tests/extract/test_ocr_runtime.py::test_unreadable_directory_rejects_entire_inventory',
                  'tests/extract/test_ocr_runtime.py::test_empty_directory_inventory_has_a_bound',
                  'tests/extract/test_ocr_runtime.py::test_directory_inventory_checks_budget_between_entries',
                  'tests/e2e/test_managed_ocr_import.py',
                  'tests/ingest/test_import_metadata_shape.py',
                  'tests/ui/test_ocr_selection.py', 'tests/ui/test_ocr_model_manager.py',
                  'tests/acquisition/test_providers.py',
                  'tests/acquisition/test_acquisition_security.py',
                  'tests/acquisition/test_acquisition_workflow.py',
                  'tests/acquisition/test_acquisition_cli.py',
                  'tests/ui/test_native_acquisition.py',
                  'tests/extract/test_ocr_packs.py',
                  'tests/audio/test_audio_backup.py',
                  'tests/audio/test_managed_projects.py',
                  'tests/audio/test_canonical_project_import.py',
                  'tests/ui/test_legacy_studio_import.py',
                  'tests/audio/test_audio_signal_measurements.py',
                  'tests/audio/test_extended_effects.py',
                  'tests/audio/test_clips.py',
                  'tests/ui/test_audio_clips.py',
                  'tests/reader/test_live_speech.py',
                  'tests/ui/test_live_reading.py',
                  'tests/ui/test_media_overlay.py',
                  'tests/reader/test_publication_state.py',
                  'tests/reader/test_appearance.py',
                  'tests/ui/test_reader_appearance.py',
                  'tests/reader/test_pacing.py',
                  'tests/reader/test_book_source.py',
                  'tests/reader/test_speech_normalization.py',
                  'tests/ui/test_speech_preparation.py',
                  'tests/ui/test_speech_preparation_hooks.py',
                  'tests/ui/test_voice_corpus_dialog_language.py',
                  'tests/ui/test_paced_reading.py',
                  'tests/ui/test_paced_reader_hooks.py',
                  'tests/storage/test_incremental_backup.py',
                  'tests/storage/test_incremental_backup_cli.py',
                  'tests/ui/test_incremental_backup_dialog.py',
                  'tests/sync/test_vault.py',
                  'tests/sync/test_service_commit_boundaries.py',
                  'tests/spelling/test_component.py',
                  'tests/spelling/test_spellcheck.py',
                  'tests/spelling/test_session.py',
                  'tests/spelling/test_handlers.py',
                  'tests/spelling/test_reader_hook.py',
                  'tests/storage/test_live_reading_backup.py',
                  'tests/storage/test_optional_backup_roots.py',
                  'tests/audio/test_effect_editing.py',
                  'tests/audio/test_master_effects.py',
                  'tests/reader/test_media_overlay.py',
                  'tests/audio/test_playback_processing.py',
                  'tests/audio/test_playback_configuration.py',
                  'tests/ui/test_playback_controls.py',
                  'tests/reader/test_live_playback_controls.py',
                  'tests/reader/test_recorded_playback_controls.py',
                  'tests/audio/test_recording_controls.py',
                  'tests/ui/test_recording_dialog.py::test_pause_request_is_not_acknowledged_until_actual_worker_notice',
                  'tests/audio/test_recording_monitor.py',
                  'tests/audio/test_playback_devices.py',
                  'tests/ui/test_reader_playback_controls.py',
                  'tests/audio/test_media_conversion.py',
                  'tests/storage/test_media_conversion_backup.py',
                  'tests/ui/test_media_conversion.py',
                  'tests/audio/test_clip_input_ownership.py',
                  'tests/audio/test_clip_consolidation.py',
                  'tests/ui/test_audio_effect_editing.py',
                  'tests/storage/test_backup_unified_audio.py',
                  'tests/storage/test_backup_content_revalidation.py',
                  'tests/citations/test_csl.py',
                  'tests/citations/test_custom_csl.py',
                  'tests/citations/test_documents.py',
                  'tests/citations/test_bibliography_workbench.py',
                  'tests/citations/test_custom_workbench.py',
                  'tests/citations/test_csl_contexts.py',
                  'tests/ui/test_citation_styles_jobs.py',
                  'tests/reader/test_export_no_clobber.py',
                  'tests/reader/test_export_change_time.py',
                  'tests/reader/test_export_publication_boundary.py',
                  'tests/reader/test_export_reconciliation.py',
                  'tests/storage/test_pending_backup.py',
                  'tests/storage/test_complete_pending_backup.py',
                  'tests/storage/test_canonical_common_backup.py',
                  'tests/storage/test_backup_pending_integration.py',
                  'tests/storage/test_pending_backup_ocr.py',
                  'tests/assistant/test_local_llm.py',
                  'tests/assistant/test_execution_deadline.py',
                  'tests/assistant/test_translation.py',
                  'tests/assistant/test_translation_structure.py',
                  'tests/ui/test_translation_structure.py',
                  'tests/test_translation_cli.py',
                  'tests/storage/test_translation_structure_backup.py',
                  'tests/test_open_existing_library.py',
                  'tests/assistant/test_workflow_templates.py',
                  'tests/assistant/test_workflow_template_handlers.py',
                  'tests/assistant/test_transcription_tool.py',
                  'tests/audio/test_book_cli.py',
                  'tests/audio/test_managed_playback_queue.py',
                  'tests/storage/test_legacy_playlist_backup.py',
                  'tests/audio/test_legacy_playlist.py',
                  'tests/ui/test_legacy_playlist_controls.py',
                  'tests/storage/test_legacy_playlist_acceptance.py',
                  'tests/ui/test_managed_playback_queue.py',
                  'tests/ui/test_measured_book_dialog.py',
                  'tests/ingest/test_large_source_profiles.py',
                  'tests/storage/test_large_source_backup.py',
                  'tests/e2e/test_large_import_cli.py',
                  'tests/e2e/test_large_source_fixture.py',
                  'tests/ui/test_large_source_import.py',
                  'tests/ui/test_backup_capacity.py',
                  'tests/audio/test_measured_book_audio.py',
                  'tests/audio/test_publication_cleanup.py',
                  'tests/audio/test_book_duration_cli.py',
                  'tests/audio/test_book_plans.py',
                  'tests/storage/test_book_audio_backup.py',
                  'tests/ui/test_book_batch_dialog.py',
                  'tests/conversion/test_calibre_selection.py',
                  'tests/conversion/test_calibre_process_ownership.py',
                  'tests/assistant/test_typed_local_tools.py',
                  'tests/assistant/test_scheduling.py',
                  'tests/assistant/test_scheduling_cli.py',
                  'tests/assistant/test_scheduling_handlers.py',
                  'tests/storage/test_scoped_locator_capacity.py',
                  'tests/packaging/test_library_corpus_benchmark.py',
                  'tests/audio/test_book_batch.py',
                  'tests/e2e/test_google_translation_gateway.py',
                  'tests/ui/test_translation_dialog.py',
                  'tests/test_delivery_contract.py',
                  'tests/ui/test_export_destination_approval.py',
                  'tests/citations/test_regeneration.py',
                  'tests/conversion/test_conversion.py',
                  'tests/conversion/test_selected_adapters.py',
                  'tests/conversion/test_office_selection.py',
                  'tests/audio/test_publication_fsync.py',
                  'tests/conversion/test_selected_adapters_native.py::test_real_existing_ocr_bridge_reads_every_selected_image_frame',
                  'tests/conversion/test_selected_adapters_native.py::test_cancel_settles_existing_ocr_family_before_removing_its_private_files',
                  'tests/storage/test_legacy_ui_preferences.py',
                  'tests/ingest/test_worker_publication_boundary.py',
                  'tests/conversion/test_conversion_ui.py',
                  'tests/search/test_semantic_cache.py',
                  'tests/search/test_semantic_cache_boundary.py']
status = pytest.main([*sys.argv[2:], *contents_suites])
if status:
    raise SystemExit(status)
for name in streamed_modules:
    component = importlib.import_module(name)
    assert pathlib.Path(component.__file__).resolve().is_relative_to(root / '.venv'), name
kernel = ctypes.WinDLL('kernel32', use_last_error=True)
kernel.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel.GetModuleHandleW.restype = wintypes.HMODULE
kernel.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
kernel.GetModuleFileNameW.restype = wintypes.DWORD
for name in ('msvcp140.dll', 'msvcp140_1.dll'):
    module = kernel.GetModuleHandleW(name)
    assert module, name + ' was not loaded by the native workflow'
    actual = ctypes.create_unicode_buffer(32768)
    length = kernel.GetModuleFileNameW(module, actual, len(actual))
    assert 0 < length < len(actual)
    assert pathlib.Path(actual.value).samefile(root / 'native-runtime' / 'bin' / name), name + ' loaded outside the private bundle'
print(json.dumps({'status': 'PASS', 'private_native_dll_paths': 'PASS'}), flush=True)
'@
$runInstalledTests | & $python -I -B - $bundle -o addopts= -o pythonpath= -o xfail_strict=true --import-mode=importlib --junitxml=ci-results/full-bundle-workflows.xml tests/e2e/test_research_search_cli.py::test_legacy_pipe_json_preserves_unicode_library_and_exact_source tests/e2e/test_semantic_runtime.py tests/e2e/test_import_worker.py tests/e2e/test_import_batches_ocr.py tests/e2e/test_notebook_research_workflow.py tests/e2e/test_epub_import.py tests/e2e/test_extended_document_workflows.py tests/reader/test_ebook_reader.py tests/e2e/test_catalog_insights_workflow.py tests/e2e/test_academic_workflows.py tests/e2e/test_academic_workflow.py tests/e2e/test_academic_document_export.py tests/e2e/test_result_presentation.py tests/e2e/test_advanced_research_search.py tests/search/test_advanced_search.py tests/search/test_source_pagination.py tests/search/test_federated_pagination.py tests/e2e/test_search_pages_cli.py tests/ui/test_search_paging.py tests/ingest/test_scan_pagination.py tests/e2e/test_import_scan_pages.py tests/storage/test_scan_pages_backup.py tests/ui/test_import_scan_pages.py tests/ingest/test_streamed_text.py tests/ingest/test_streamed_ingest.py tests/citations/test_streamed_text_attestation.py tests/reader/test_streamed_source_view.py tests/ui/test_source_launch.py tests/ui/test_source_open_handler.py tests/e2e/test_streamed_source_import.py tests/storage/test_streamed_source_backup.py tests/e2e/test_streamed_import_cli.py tests/ui/test_streamed_import.py tests/ui/test_academic_actions.py tests/ui/test_academic_library_dialog.py tests/ui/test_catalog_tools_dialog.py tests/ui/test_reading_desk_actions.py tests/ui/test_import_center.py tests/ui/test_academic_export_handler.py tests/ui/probe_catalog_insights_actions.py 2>&1 | Tee-Object 'ci-results/full-bundle-workflows.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $python -I -B -c "import json,xml.etree.ElementTree as E; cases=list(E.parse('ci-results/full-bundle-workflows.xml').iter('testcase')); failed=sum(any(c.find(t) is not None for t in ('failure','error')) for c in cases); skipped=sum(c.find('skipped') is not None for c in cases); passed=len(cases)-failed-skipped; required={'test_actual_owned_cli_and_new_export_complete_then_verify_without_runtime','test_prepare_commit_before_assistant_checkpoint_recovers_the_same_job','test_templates_and_complete_backup_preserve_bindings_but_never_activate_archived_runtime','test_post_move_directory_sync_failure_requires_successful_verified_retry','test_guided_native_help_and_cli_explain_the_exact_runtime_contract','test_actual_owned_copies_cursor_controls_restart_and_inert_review','test_complete_backup_different_root_rebackup_and_inert_copies','test_save_all_acknowledges_only_after_actual_commit_and_ui_settlement','test_destroyed_native_window_cannot_receive_save_all_failure_focus','test_real_release_failure_returns_exact_committed_receipt_with_warning[project-lock-measured-pcm]','test_actual_pcm_parts_exact_concatenation_original_unchanged_and_offline_receipt','test_restored_measured_archive_verifies_without_engine_or_old_paths','test_isolated_review_publish_verify_and_offline_batch_reexport','test_large_v6_real_restore_resume_keeps_exact_owned_source[prepared]','test_large_v6_real_restore_resume_keeps_exact_owned_source[partial]','test_large_v6_real_restore_resume_keeps_exact_owned_source[complete]','test_current_pdf_parsers_use_independent_held_cursors_and_original_hash','test_loaded_workflow_requires_fresh_preview_and_separate_actual_run','test_late_queued_save_cannot_cross_changed_or_closed_owner[scope]','test_late_queued_save_cannot_cross_changed_or_closed_owner[same_root_app]','test_late_queued_save_cannot_cross_changed_or_closed_owner[root]','test_late_queued_save_cannot_cross_changed_or_closed_owner[close]','test_actual_render_resume_independent_export_and_recorded_status','test_restored_completed_books_export_without_any_live_engine_or_ffmpeg','test_source_revoked_after_engine_work_blocks_final_publication','test_scoped_locator_validation_does_not_scan_unrelated_books','test_fixture_creates_distinct_retained_books_and_exact_source_segments','test_real_corpus_search_reopens_cursor_reaches_tail_and_keeps_exact_source_views','test_isolated_installed_small_corpus_executes_owned_worker_recovery_and_records_limits','test_shared_operation_cancel_stops_the_real_retained_source_capture','test_sigint_returns_130_with_the_durable_paused_job_and_without_remote_text','test_exact_markdown_boundaries_and_literal_code_survive_real_job_export','test_accepted_structured_chunks_resume_without_repeating_remote_calls','test_library_batch_preserves_selected_order_and_revalidates_original_authority','test_advanced_structured_job_keeps_glossary_receipts_only_on_remote_sections','test_current_catalog_pages_and_selected_order_reach_the_exact_immutable_sources','test_actual_cli_preview_queue_inspect_run_and_export_keep_explicit_transfer','test_isolated_installed_translation_origin_matches_exact_source','test_complete_structured_backup_restores_exact_sources_and_offline_exports_only','test_rehashed_structured_history_must_match_the_copied_database[metadata]','test_rehashed_structured_history_must_match_the_copied_database[workspace]','test_existing_reader_never_constructs_storage_or_takes_writer','test_real_protocol_cli_run_restart_and_read_after_original_runtime_removal','test_manifest_replacement_after_cli_selection_is_not_implicitly_accepted','test_exact_saved_outputs_export_offline_as_independent_files','test_post_move_sync_failure_is_explicit_and_retains_published_directory','test_stop_after_commit_does_not_relabel_completed_export','test_top_level_route_and_isolated_installed_origin','test_explicit_profile_and_selected_scope_apply_and_undo_current_history','test_actual_hook_preserves_original_and_outside_text_through_apply_and_undo[crlf-native]','test_actual_hook_preserves_original_and_outside_text_through_apply_and_undo[lf-native]','test_forged_shared_replacements_are_bounded_before_reconstruction','test_actual_pause_closes_capture_then_resume_retains_exact_segment_frames','test_monitor_taps_actual_same_pcm_with_bounded_blocks_and_no_second_input','test_unconfirmed_monitor_close_retains_owned_state_and_blocks_another_capture','test_pause_request_is_not_acknowledged_until_actual_worker_notice','test_paused_live_resume_rechecks_source_and_controlled_pcm_without_losing_stop_owner[revoked-source]','test_paused_live_resume_rechecks_source_and_controlled_pcm_without_losing_stop_owner[invalid-derivative]','test_common_v4_keeps_exact_old_manifest_and_all_results_without_old_runtime','test_explicit_old_subset_uses_actual_current_prepare_and_never_adopts_old_completion','test_actual_prepare_commit_survives_a_following_definition_read_failure','test_explicit_capture_and_selected_import_use_current_worker_boundary','test_actual_controlled_utterance_keeps_original_bytes_exact_range_and_completion_cursor','test_controlled_pcm_cleanup_failure_retains_exact_owner_and_never_advances_cursor','test_validation_failure_is_sticky_and_a_retry_cannot_acknowledge_changed_speech','test_cancellation_after_real_derivative_preparation_releases_both_pcm_owners','test_recorded_reader_maps_observed_frames_to_original_intervals_and_saves_original_time','test_failed_native_stop_retains_both_verified_readers_and_controlled_pcm','test_live_play_and_seek_use_controlled_pcm_and_original_coordinates','test_recorded_controls_stay_pinned_through_deferred_native_action_and_close','test_full_library_backup_restores_exact_preferences_without_active_lock','test_other_window_save_is_rejected_without_changing_current_view','test_unicode_crlf_selection_is_exact_and_original_bytes_never_change','test_slow_gui_never_skips_groups_or_catches_up_without_display_time','test_native_owner_destruction_stops_timer_before_late_callbacks','test_unchanged_payloads_are_reused_without_rewriting_or_hardlinking','test_actual_process_death_preserves_older_snapshot_and_commit_boundary[head-73]','test_prepared_pending_source_restores_without_external_original','test_current_completed_translation_remains_passive_and_exports_after_incremental_restore','test_shared_resource_cleanup_failure_cannot_hide_committed_snapshot','test_actual_cli_creates_lists_verifies_exports_and_restores_successive_revisions','test_ui_actions_use_real_canonical_repository_and_never_switch_library','test_restore_flush_failure_keeps_exact_destination_and_recovery_code','test_history_read_rejects_foreign_folder_without_adding_vault_files','test_capture_cancelled_before_open','test_native_export_handler_retains_text_return_and_cleanup_notice','test_reading_export_honours_cancellation_during_final_staging','test_import_report_preserves_success_and_cleanup_notice','test_optional_preseal_builder_seals_exact_component_and_preserves_base_inputs','test_original_profile_pins_and_sbom_are_unchanged_when_optional_component_is_extended[windows]','test_original_profile_pins_and_sbom_are_unchanged_when_optional_component_is_extended[windows-semantic]','test_actual_large_original_view_streams_retries_preserves_edits_and_rechecks_authority','test_actual_byte_validation_stays_on_worker_and_readers_survive_gui_handoff','test_actual_worker_waits_and_native_action_runs_only_on_driving_thread','test_source_worker_never_reads_native_selection_controls_or_opens_the_viewer','test_expired_event_is_refused_before_worker_poll_observes_timeout[exact-deadline]','test_actual_video_extraction_uses_explicit_selected_audio_stream','test_prepared_snapshot_preserves_owned_sources_and_resumes_after_originals_are_lost','test_modal_close_waits_for_settled_operation_and_discards_late_callbacks','test_actual_publication_prepares_exact_text_timeline_and_only_owned_pcm[epub]','test_actual_publication_prepares_exact_text_timeline_and_only_owned_pcm[daisy]','test_complete_backup_restores_external_publication_positions_without_reopening_audio','test_close_waits_for_actual_worker_and_disposes_late_prepared_result','test_revoked_frame_guard_still_releases_actual_reader_and_finishes_close','test_snapshot_rechecks_earlier_component_after_last_hash','test_real_over_64_mib_source_has_bounded_python_memory_and_exact_identity','test_streamed_resume_uses_existing_journal_and_atomic_logical_fragments','test_same_timestamp_change_outside_quote_invalidates_an_already_warm_action','test_actual_over_64_mib_source_imports_without_the_legacy_byte_api','test_real_worker_cancellation_can_resume_from_owned_bytes_after_source_is_deleted','test_actual_large_prepared_request_restore_resume_rebackup_and_verified_quote','test_mixed_streamed_request_and_folder_cursor_restore_keep_external_scan_inactive','test_cli_import_and_reopened_resume_keep_profile_and_original','test_native_handler_captures_profile_and_waits_for_real_worker_completion','test_completed_playback_stops_its_owner_before_advancing_and_saving_cursor','test_verified_pcm_stays_owned_through_delayed_media_handoff','test_live_reading_checkpoint_roundtrips_source_page_and_exact_text_cursor','test_real_master_delay_crosses_chapters_once_and_partitions_are_byte_exact','test_completed_master_survives_full_library_backup_and_exported_publication','test_positive_available_budget_still_completes_a_real_operation[1e+300]', 'test_empty_directory_inventory_has_a_bound', 'test_exact_deadline_before_dispatch_expires_inclusively', 'test_scanned_pdf_requires_explicit_review_for_each_exact_page_before_publication', 'test_valid_unicode_metadata_is_stored_by_real_import[tuple]', 'test_real_managed_batch_quarantines_reopens_reviews_and_resumes_without_source_changes', 'test_quarantined_batch_waits_for_explicit_review_and_refreshes_external_completion', 'test_cancel_settles_existing_ocr_family_before_removing_its_private_files', 'test_completed_step_is_retained_and_resumed_without_duplicate_mutation', 'test_actual_multilingual_ranker_and_complete_token_coverage', 'test_actual_semantic_snapshot_survives_concurrent_membership_revocation', 'test_isolated_cli_reopens_and_reaches_every_retained_source_segment', 'test_real_601_edition_catalog_all_results_reachable_and_exact', 'test_subnanosecond_budget_cannot_authorize_a_same_tick_mutation', 'test_real_desktop_handlers_reach_all_segments_and_go_back_to_exact_page', 'test_actual_5003_files_form_finite_saved_successors_after_reopen', 'test_tampered_managed_model_blocks_reviewed_resume_without_publication', 'test_positive_available_budget_still_completes_a_real_operation[1.0]', 'test_cli_pages_all_twenty_five_explicitly_selected_libraries', 'test_unreadable_directory_rejects_entire_inventory', 'test_reviewed_import_rejects_changed_approval_without_publishing', 'test_positive_available_budget_still_completes_a_real_operation[1]', 'test_real_existing_ocr_bridge_reads_every_selected_image_frame[unicode-png]', 'test_academic_reference_roundtrip_preserves_source_evidence', 'test_academic_import_is_atomic_and_exports_preserve_metadata', 'test_explicit_first_page_uses_captured_budgets_and_existing_deferred_worker', 'test_progress_cannot_spend_the_deadline_then_admit_a_new_mutation', 'test_valid_unicode_metadata_is_stored_by_real_import[list]', 'test_actual_application_semantic_scope_and_original_quotes', 'test_notebook_search_fresh_navigation_and_backup_restore', 'test_directory_inventory_checks_budget_between_entries', 'test_restore_rebackup_preserves_saved_inputs_but_never_reactivates_external_cursor', 'test_real_existing_ocr_bridge_reads_every_selected_image_frame[two-frame-tiff]'} | {'test_long_ascii_source_search_copy_and_context_use_exact_tail['+mode+'-'+retrieval+']' for mode in ('short','thematic') for retrieval in ('thematic','semantic')} | {'test_application_exports_the_selected_topic_with_readable_title['+format+']' for format in ('docx','html')}; assert required<={c.get('name') for c in cases} and failed==skipped==0; print(json.dumps(dict(status='PASS',passed=passed,failed=failed,skipped=skipped,semantic_inference='PASS',scanned_source_workflow='PASS',import_batch_review='PASS',academic_workflow='PASS',notebook_research='PASS',large_source_presentation='PASS',streamed_original_import='PASS',streamed_cross_root_recovery='PASS',academic_documents='PASS',nvda='NOT_RUN')))" | Tee-Object 'ci-results/full-bundle-workflows.json'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& (Join-Path $bundle 'runtime/python.exe') -I -B -c "import importlib.util,pathlib,sys; root=pathlib.Path(sys.argv[1]); spec=importlib.util.spec_from_file_location('bundle_verifier',root/'install_windows.py'); module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module); module.verify(root); print('PASS: sealed bundle unchanged after native inference and OCR workflows')" $bundle
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
# Retain the exact public source wheel used by the verified installed
# bundle. Private delivery must reuse these tested bytes, not rebuild.
$wheelKey = 'wheelhouse/' + $wheels[0].Name
$sealedWheel = Join-Path $bundle $wheelKey
$verifyWheel = @'
import importlib.util, json, pathlib, subprocess, sys
project = pathlib.Path.cwd()
spec = importlib.util.spec_from_file_location('source_wheel', project / 'packaging/source_wheel.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
proof = module.verify_application_wheel(sys.argv[1], project.parent, sys.argv[2])
tree = subprocess.run(['git', 'rev-parse', sys.argv[2] + '^{tree}'], cwd=project.parent,
                      check=True, capture_output=True, text=True).stdout.strip()
assert proof['source_tree'] == tree
retained = project / 'ci-results/tested-bundle-metadata'
bundle = pathlib.Path(sys.argv[1]).parent.parent
assert (bundle / 'bundle-manifest.json').read_bytes() == (retained / 'bundle-manifest.json').read_bytes()
assert proof == json.loads((retained / 'application-source.json').read_bytes())
print(json.dumps(dict(status='PASS', **proof)))
'@
$verifyWheel | & $env:CARR_PYTHON -I -B - $sealedWheel $sourceCommit | Tee-Object 'ci-results/source-wheel-proof.json'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$wheelProof = Get-Content -LiteralPath 'ci-results/source-wheel-proof.json' -Raw | ConvertFrom-Json
$sealedWheelHash = $sbomManifest.files.PSObject.Properties[$wheelKey].Value
if (!$sealedWheelHash -or $wheelProof.wheel_sha256 -ne $sealedWheelHash) { throw 'Verified source wheel differs from the installed bundle seal.' }
$testedWheelDirectory = Join-Path 'ci-results' 'tested-application-wheel'
New-Item -ItemType Directory -Force $testedWheelDirectory | Out-Null
$testedWheel = Join-Path $testedWheelDirectory $wheels[0].Name
Copy-Item -LiteralPath $sealedWheel -Destination $testedWheel
if ((Get-FileHash -LiteralPath $testedWheel -Algorithm SHA256).Hash.ToLowerInvariant() -ne $wheelProof.wheel_sha256) {
  Remove-Item -LiteralPath $testedWheel -Force
  throw 'Tested application wheel copy differs.'
}
@{ status='PASS'; source_commit=$sourceCommit; source_tree=$wheelProof.source_tree; wheel=$wheels[0].Name; sha256=$wheelProof.wheel_sha256; installed_bundle='PASS' } | ConvertTo-Json | Set-Content 'ci-results/tested-application-wheel.json'
} finally {
  foreach ($ruleName in $ruleNames) { Remove-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue }
  foreach ($profile in $profilesBefore) { Set-NetFirewallProfile -Profile $profile.Name -Enabled $profile.Enabled -ErrorAction Stop }
}
