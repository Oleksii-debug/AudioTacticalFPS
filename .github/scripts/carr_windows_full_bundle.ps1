$installedStepDeadlineMs = [DateTimeOffset]::UtcNow.AddMinutes(75).ToUnixTimeMilliseconds()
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
& $env:CARR_PYTHON packaging/add_native_runtime.py --bundle $baseBundle --native-runtime $nativeRuntime --output $bundle | Tee-Object 'ci-results/full-bundle-native-runtime.json'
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
expected = builder.spellcheck_sbom_bytes(base, spelling, pins)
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
& $env:CARR_PYTHON -m pip download --only-binary=:all: --dest $testWheels pytest==9.0.2 reportlab==4.4.9 rapidfuzz==3.14.6
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$programs = @($bundledPython, (Join-Path $bundle 'runtime/pythonw.exe'), $installedPython, (Join-Path $bundle '.venv/Scripts/pythonw.exe'), (Join-Path $bundle 'ocr/tesseract.exe'), (Join-Path $bundle 'audio-runtime/ffmpeg.exe'), (Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'), (Join-Path $env:SystemRoot 'SysWOW64/WindowsPowerShell/v1.0/powershell.exe')) | ForEach-Object { [System.IO.Path]::GetFullPath($_) }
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
& $installedPython -I -B -X utf8 -m carr_library --self-test | Tee-Object 'ci-results/core-bundle-self-test.json'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
# Run the exact sealed source helper with installed-package isolation
# and the existing outbound firewall block. Plan mode must not acquire
# or prepare audio and must not create its proposed external folder.
$localAudioPlan = Join-Path $bundleWork 'local-audio-plan-only'
if (Test-Path -LiteralPath $localAudioPlan) { throw 'The local audio plan target must start absent.' }
& $installedPython -I -B -X utf8 (Join-Path $bundle 'tools/audio-setup/setup_local_audio.py') --output $localAudioPlan 2>&1 | Tee-Object 'ci-results/full-bundle-local-audio-plan.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if (Test-Path -LiteralPath $localAudioPlan) { throw 'Plan-only local audio setup created an output directory.' }
& $installedPython -I -B -X utf8 scripts/ocr_catalog_smoke.py --model-directory (Join-Path $bundle 'ocr/tessdata') | Tee-Object 'ci-results/offline-bundle-ocr-catalogue.json'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_installer_launchers_smoke.py --bundle $bundle --local-model-helpers 2>&1 | Tee-Object 'ci-results/installed-launchers.json'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_installed_desktop_smoke.py --bundle $bundle --source-commit $sourceCommit --report ci-results/full-bundle-installed-desktop.json 2>&1 | Tee-Object 'ci-results/full-bundle-installed-desktop.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
# This probe imports wx first: hold the application's verified DLL
# directory handle before loading that native extension.
& $installedPython -I -B -X utf8 -c "import runpy,sys; from carr_library.native_runtime import activate_bundled_runtime; handle=activate_bundled_runtime(); assert handle is not None; runpy.run_path(sys.argv[1],run_name='__main__')" (Resolve-Path tests/ui/probe_source_open_native.py).Path 2>&1 | Tee-Object 'ci-results/core-bundle-native.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 -c "import runpy,sys; from carr_library.native_runtime import activate_bundled_runtime; handle=activate_bundled_runtime(); assert handle is not None; runpy.run_path(sys.argv[1],run_name='__main__')" (Resolve-Path scripts/windows_academic_smoke.py).Path 2>&1 | Tee-Object 'ci-results/full-bundle-academic-native.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_citation_styles_smoke.py 2>&1 | Tee-Object 'ci-results/full-bundle-citation-styles.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_book_batch_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-book-batch.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_assistant_schedule_smoke.py --output ci-results/full-bundle-native-schedule.json 2>&1 | Tee-Object 'ci-results/full-bundle-native-schedule.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_managed_queue_smoke.py --native --output ci-results/full-bundle-native-managed-queue.json 2>&1 | Tee-Object 'ci-results/full-bundle-native-managed-queue.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_legacy_playlist_smoke.py --native --output ci-results/full-bundle-native-legacy-queue.json 2>&1 | Tee-Object 'ci-results/full-bundle-native-legacy-queue.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_assistant_templates_smoke.py --output ci-results/full-bundle-native-templates.json 2>&1 | Tee-Object 'ci-results/full-bundle-native-templates.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 tests/ui/probe_large_source_import_native.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-large-source.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_translation_smoke.py --output ci-results/full-bundle-translation-native.json 2>&1 | Tee-Object 'ci-results/full-bundle-translation-native.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_translation_smoke.py --local --output ci-results/full-bundle-translation-native-local.json 2>&1 | Tee-Object 'ci-results/full-bundle-translation-native-local.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_language_matrix_smoke.py 2>&1 | Tee-Object 'ci-results/full-bundle-language-matrix.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 tests/audio/native_playback_probe.py 2>&1 | Tee-Object 'ci-results/full-bundle-native-playback.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 tests/ui/native_save_all_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-save-all.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_audio_effects_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-audio-effects.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_clip_editor_smoke.py 2>&1 | Tee-Object 'ci-results/full-bundle-native-clip-editing.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_live_reading_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-live-reading.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_document_conversion_smoke.py --expect-installed --report ci-results/full-bundle-document-reading.json 2>&1 | Tee-Object 'ci-results/full-bundle-document-reading.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_media_overlay_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-recorded-reading.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_playback_controls_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-playback-controls.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_media_conversion_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-media-conversion.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_spellcheck_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-spelling-review.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_reader_appearance_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-reader-appearance.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_speech_preparation_smoke.py --native --output ci-results/full-bundle-native-speech-preparation.json 2>&1 | Tee-Object 'ci-results/full-bundle-native-speech-preparation.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_incremental_backup_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-incremental-backup.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_progress_smoke.py --native 2>&1 | Tee-Object 'ci-results/full-bundle-native-progress.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_transcription_smoke.py --native --output ci-results/full-bundle-native-transcription.json 2>&1 | Tee-Object 'ci-results/full-bundle-native-transcription.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_legacy_transcription_smoke.py --native --output ci-results/full-bundle-native-legacy-transcription.json 2>&1 | Tee-Object 'ci-results/full-bundle-native-legacy-transcription.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Remove-Item Env:CARR_FFMPEG -ErrorAction SilentlyContinue
& $installedPython -I -B -X utf8 -c "import runpy,sys; from carr_library.native_runtime import activate_bundled_runtime; handle=activate_bundled_runtime(); assert handle is not None; from carr_library.audio.runtime import resolve_ffmpeg; from pathlib import Path; assert resolve_ffmpeg().samefile(Path(sys.prefix).parent/'audio-runtime/ffmpeg.exe'); runpy.run_path(sys.argv[1],run_name='__main__')" (Resolve-Path scripts/windows_audio_smoke.py).Path 2>&1 | Tee-Object 'ci-results/full-bundle-audio-native.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 -c "import runpy,sys; from carr_library.native_runtime import activate_bundled_runtime; handle=activate_bundled_runtime(); assert handle is not None; sys.argv=sys.argv[1:]; runpy.run_path(sys.argv[0],run_name='__main__')" (Resolve-Path tests/ui/probe_portable_sync_native.py).Path --native --encrypted 2>&1 | Tee-Object 'ci-results/full-bundle-encrypted-native.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 tests/ui/probe_advanced_search_native.py 2>&1 | Tee-Object 'ci-results/full-bundle-advanced-search.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 tests/ui/probe_search_pages_native.py 2>&1 | Tee-Object 'ci-results/full-bundle-search-pages.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 tests/ui/probe_streamed_import_native.py 2>&1 | Tee-Object 'ci-results/full-bundle-streamed-import.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $installedPython -I -B -X utf8 scripts/windows_v3_reading_smoke.py 2>&1 | Tee-Object 'ci-results/full-bundle-v3-reading-native.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/windows_ocr_languages_smoke.py --require-bundled 2>&1 | Tee-Object 'ci-results/full-bundle-ocr-languages-native.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
if ((Get-FileHash -LiteralPath $manifest -Algorithm SHA256).Hash -ne $manifestBefore) { throw 'Bundle manifest changed during installation or startup.' }
& $bundledPython -I -B -c "import hashlib,importlib.util,json,pathlib,sys; root=pathlib.Path(sys.argv[1]); spec=importlib.util.spec_from_file_location('bundle_verifier',root/'install_windows.py'); module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module); module.verify(root); manifest=json.loads((root/'bundle-manifest.json').read_text()); assert manifest['bundled_model'] and manifest['bundled_ocr'] and manifest['bundled_native_runtime'] and manifest['bundled_audio_runtime']; assert 'runtime-sbom.cdx.json' in manifest['files']; assert hashlib.sha256((root/'runtime-sbom.cdx.json').read_bytes()).hexdigest()==manifest['files']['runtime-sbom.cdx.json']==sys.argv[2]; print(json.dumps(dict(status='PASS',runtime_sbom='VERIFIED',python=sys.version,manifest_unchanged=True,sealed_files_verified=True,model='INCLUDED',ocr='INCLUDED',private_native_runtime='INCLUDED',audio_runtime='INCLUDED',nvda='NOT_RUN')))" $bundle $expectedSbom | Tee-Object 'ci-results/full-bundle-verified.json'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
"CARR_CI_BUNDLE=$bundle" | Out-File -FilePath $env:GITHUB_ENV -Encoding utf8 -Append

$python = Join-Path $bundle '.venv/Scripts/python.exe'
# Test dependencies are installed only after production installation passes.
& $python -I -B -m pip install --no-index --find-links $testWheels pytest==9.0.2 reportlab==4.4.9 rapidfuzz==3.14.6
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& (Join-Path $bundle 'runtime/python.exe') -I -B -c "import importlib.util,pathlib,sys; root=pathlib.Path(sys.argv[1]); spec=importlib.util.spec_from_file_location('bundle_verifier',root/'install_windows.py'); module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module); module.verify(root); print('PASS: sealed bundle unchanged after test dependency installation')" $bundle 2>&1 | Tee-Object 'ci-results/full-bundle-after-test-dependencies-seal.txt'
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
& (Join-Path $bundle 'runtime/python.exe') -I -B -c "import importlib.util,pathlib,sys; root=pathlib.Path(sys.argv[1]); spec=importlib.util.spec_from_file_location('bundle_verifier',root/'install_windows.py'); module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module); module.verify(root); print('PASS: sealed bundle unchanged after five unmasked embedded fixtures')" $bundle 2>&1 | Tee-Object 'ci-results/full-bundle-after-embedded-fixtures-seal.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/ci_check.py --installed tests/assistant/test_resume_control_ownership.py 2>&1 | Tee-Object 'ci-results/full-bundle-resume-control-ownership.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/ci_check.py --installed tests/test_transcription_setup.py 2>&1 | Tee-Object 'ci-results/full-bundle-transcription-setup.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $installedPython -I -B -X utf8 scripts/ci_check.py --installed --jobs 2 tests/audio/test_clip_consolidation.py tests/audio/test_res04_consolidation_receipt_bounds.py tests/audio/test_pcm_windows_source.py tests/test_supplied_asr_v43_bridge.py tests/audio/test_omnivoice_output_authority.py tests/audio/test_native_stream_cleanup.py 2>&1 | Tee-Object 'ci-results/full-bundle-consolidation-contracts.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
# The existing bulk retains the language catalogue and dialog modules. Run the
# seven new OCR selectors sequentially against this installed bundle as well.
$manualOcrSuites = @(
    'tests/extract/test_manual_ocr_rotation.py',
    'tests/extract/test_ocr_language_detection.py',
    'tests/ui/test_res13_ocr_selector_locale.py',
    'tests/conversion/test_automatic_ocr.py',
    'tests/extract/test_manual_ocr_rotation_native.py',
    'tests/conversion/test_manual_rotation_conversion.py',
    'tests/storage/test_manual_ocr_rotation_replay.py'
)
$previousOcrPath = $env:PATH
$previousOcrDirectory = $env:CARR_OCR_DIR
$previousOcrTessdata = $env:TESSDATA_PREFIX
try {
    $env:CARR_OCR_DIR = Join-Path $bundle 'ocr'
    $env:PATH = $env:CARR_OCR_DIR + [IO.Path]::PathSeparator + $previousOcrPath
    $env:TESSDATA_PREFIX = Join-Path $env:CARR_OCR_DIR 'tessdata'
    & $installedPython -I -B -X utf8 -c "import importlib.metadata as m,os,pathlib; from carr_library.extract.ocr_runtime import verify_ocr_bundle; runtime=verify_ocr_bundle(pathlib.Path(os.environ['CARR_OCR_DIR'])); runtime.require_languages('eng+ukr',orientation=True); assert m.version('py3langid')=='0.4.0'; print('Verified installed OCR runtime and pinned language detector admitted for strict manual rotation cases.')"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & $installedPython -I -B -X utf8 scripts/ci_check.py --installed --jobs 1 @manualOcrSuites 2>&1 | Tee-Object 'ci-results/full-bundle-manual-ocr-rotation.txt'
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
} finally {
    $env:PATH = $previousOcrPath
    $env:CARR_OCR_DIR = $previousOcrDirectory
    $env:TESSDATA_PREFIX = $previousOcrTessdata
}
& $installedPython -I -B -X utf8 scripts/ci_check.py --installed --allow-loopback tests/loopback/test_translation_local_adapter.py tests/loopback/test_translation_qwen_adapter.py tests/loopback/test_translation_schema_convergence.py tests/packaging/test_local_model_setup.py 2>&1 | Tee-Object 'ci-results/full-bundle-local-translation-http.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& (Join-Path $bundle 'runtime/python.exe') -I -B -c "import importlib.util,pathlib,sys; root=pathlib.Path(sys.argv[1]); spec=importlib.util.spec_from_file_location('bundle_verifier',root/'install_windows.py'); module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module); module.verify(root); print('PASS: sealed bundle unchanged after installed loopback and setup contracts')" $bundle 2>&1 | Tee-Object 'ci-results/full-bundle-after-local-translation-seal.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $python -I -B scripts/installed_sync_probe.py 2>&1 | Tee-Object 'ci-results/full-bundle-encrypted-transfer.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& (Join-Path $bundle 'runtime/python.exe') -I -B -c "import importlib.util,pathlib,sys; root=pathlib.Path(sys.argv[1]); spec=importlib.util.spec_from_file_location('bundle_verifier',root/'install_windows.py'); module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module); module.verify(root); print('PASS: sealed bundle unchanged before installed bulk workflows')" $bundle
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$env:CARR_TEST_MODEL_DIR = Join-Path $bundle 'models/minilm'
$env:CARR_OCR_DIR = Join-Path $bundle 'ocr'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
& $python -I -B scripts/installed_bulk_qualification.py --deadline-ms $installedStepDeadlineMs --work-root $bundleWork -- $bundle -o addopts= -o pythonpath= -o xfail_strict=true --import-mode=importlib --junitxml=ci-results/full-bundle-workflows.xml tests/e2e/test_research_search_cli.py::test_legacy_pipe_json_preserves_unicode_library_and_exact_source tests/e2e/test_semantic_runtime.py tests/e2e/test_import_worker.py tests/e2e/test_import_batches_ocr.py tests/e2e/test_notebook_research_workflow.py tests/e2e/test_epub_import.py tests/e2e/test_extended_document_workflows.py tests/reader/test_ebook_reader.py tests/e2e/test_catalog_insights_workflow.py tests/e2e/test_academic_workflows.py tests/e2e/test_academic_workflow.py tests/e2e/test_academic_document_export.py tests/e2e/test_result_presentation.py tests/e2e/test_advanced_research_search.py tests/search/test_advanced_search.py tests/search/test_source_pagination.py tests/search/test_federated_pagination.py tests/e2e/test_search_pages_cli.py tests/ui/test_search_paging.py tests/ingest/test_scan_pagination.py tests/e2e/test_import_scan_pages.py tests/storage/test_scan_pages_backup.py tests/ui/test_import_scan_pages.py tests/ingest/test_streamed_text.py tests/ingest/test_streamed_ingest.py tests/citations/test_streamed_text_attestation.py tests/reader/test_streamed_source_view.py tests/ui/test_source_launch.py tests/ui/test_source_open_handler.py tests/e2e/test_streamed_source_import.py tests/storage/test_streamed_source_backup.py tests/e2e/test_streamed_import_cli.py tests/ui/test_streamed_import.py tests/ui/test_academic_actions.py tests/ui/test_academic_library_dialog.py tests/ui/test_catalog_tools_dialog.py tests/ui/test_reading_desk_actions.py tests/ui/test_import_center.py tests/ui/test_academic_export_handler.py tests/ui/probe_catalog_insights_actions.py tests/e2e/test_import_worker_publication.py 2>&1 | Tee-Object 'ci-results/full-bundle-workflows.txt'
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $python -I -B -c "import json,xml.etree.ElementTree as E; cases=list(E.parse('ci-results/full-bundle-workflows.xml').iter('testcase')); failed=sum(any(c.find(t) is not None for t in ('failure','error')) for c in cases); skipped=sum(c.find('skipped') is not None for c in cases); passed=len(cases)-failed-skipped; required={'test_rollback_preserves_replaced_component[.wav]','test_rollback_preserves_replaced_component[.mid]','test_rollback_preserves_replaced_cache_directory','test_rollback_preserves_foreign_hardlink','test_rollback_preserves_foreign_output_after_write_conflict','test_precommit_rollback_continues_and_preserves_enospc','test_accounting_error_does_not_replace_receipt_failure[False]','test_accounting_error_does_not_replace_receipt_failure[True]','test_stop_remains_primary_after_rollback_error','test_stopped_child_without_candidate_recovers_hot_journal_before_reading[cancel]','test_stopped_child_without_candidate_recovers_hot_journal_before_reading[crash]','test_stopped_child_without_candidate_recovers_hot_journal_before_reading[timeout]','test_actual_owned_cli_and_new_export_complete_then_verify_without_runtime','test_prepare_commit_before_assistant_checkpoint_recovers_the_same_job','test_templates_and_complete_backup_preserve_bindings_but_never_activate_archived_runtime','test_post_move_directory_sync_failure_requires_successful_verified_retry','test_guided_native_help_and_cli_explain_the_exact_runtime_contract','test_actual_owned_copies_cursor_controls_restart_and_inert_review','test_complete_backup_different_root_rebackup_and_inert_copies','test_save_all_acknowledges_only_after_actual_commit_and_ui_settlement','test_destroyed_native_window_cannot_receive_save_all_failure_focus','test_real_release_failure_returns_exact_committed_receipt_with_warning[project-lock-measured-pcm]','test_actual_pcm_parts_exact_concatenation_original_unchanged_and_offline_receipt','test_restored_measured_archive_verifies_without_engine_or_old_paths','test_isolated_review_publish_verify_and_offline_batch_reexport','test_large_v6_real_restore_resume_keeps_exact_owned_source[prepared]','test_large_v6_real_restore_resume_keeps_exact_owned_source[partial]','test_large_v6_real_restore_resume_keeps_exact_owned_source[complete]','test_current_pdf_parsers_use_independent_held_cursors_and_original_hash','test_loaded_workflow_requires_fresh_preview_and_separate_actual_run','test_late_queued_save_cannot_cross_changed_or_closed_owner[scope]','test_late_queued_save_cannot_cross_changed_or_closed_owner[same_root_app]','test_late_queued_save_cannot_cross_changed_or_closed_owner[root]','test_late_queued_save_cannot_cross_changed_or_closed_owner[close]','test_actual_render_resume_independent_export_and_recorded_status','test_restored_completed_books_export_without_any_live_engine_or_ffmpeg','test_source_revoked_after_engine_work_blocks_final_publication','test_scoped_locator_validation_does_not_scan_unrelated_books','test_fixture_creates_distinct_retained_books_and_exact_source_segments','test_real_corpus_search_reopens_cursor_reaches_tail_and_keeps_exact_source_views','test_isolated_installed_small_corpus_executes_owned_worker_recovery_and_records_limits','test_shared_operation_cancel_stops_the_real_retained_source_capture','test_sigint_returns_130_with_the_durable_paused_job_and_without_remote_text','test_exact_markdown_boundaries_and_literal_code_survive_real_job_export','test_accepted_structured_chunks_resume_without_repeating_remote_calls','test_library_batch_preserves_selected_order_and_revalidates_original_authority','test_advanced_structured_job_keeps_glossary_receipts_only_on_remote_sections','test_current_catalog_pages_and_selected_order_reach_the_exact_immutable_sources','test_actual_cli_preview_queue_inspect_run_and_export_keep_explicit_transfer','test_isolated_installed_translation_origin_matches_exact_source','test_complete_structured_backup_restores_exact_sources_and_offline_exports_only','test_rehashed_structured_history_must_match_the_copied_database[metadata]','test_rehashed_structured_history_must_match_the_copied_database[workspace]','test_existing_reader_never_constructs_storage_or_takes_writer','test_real_protocol_cli_run_restart_and_read_after_original_runtime_removal','test_manifest_replacement_after_cli_selection_is_not_implicitly_accepted','test_exact_saved_outputs_export_offline_as_independent_files','test_post_move_sync_failure_is_explicit_and_retains_published_directory','test_stop_after_commit_does_not_relabel_completed_export','test_top_level_route_and_isolated_installed_origin','test_explicit_profile_and_selected_scope_apply_and_undo_current_history','test_actual_hook_preserves_original_and_outside_text_through_apply_and_undo[crlf-native]','test_actual_hook_preserves_original_and_outside_text_through_apply_and_undo[lf-native]','test_forged_shared_replacements_are_bounded_before_reconstruction','test_actual_pause_closes_capture_then_resume_retains_exact_segment_frames','test_monitor_taps_actual_same_pcm_with_bounded_blocks_and_no_second_input','test_unconfirmed_monitor_close_retains_owned_state_and_blocks_another_capture','test_pause_request_is_not_acknowledged_until_actual_worker_notice','test_paused_live_resume_rechecks_source_and_controlled_pcm_without_losing_stop_owner[revoked-source]','test_paused_live_resume_rechecks_source_and_controlled_pcm_without_losing_stop_owner[invalid-derivative]','test_common_v4_keeps_exact_old_manifest_and_all_results_without_old_runtime','test_explicit_old_subset_uses_actual_current_prepare_and_never_adopts_old_completion','test_actual_prepare_commit_survives_a_following_definition_read_failure','test_explicit_capture_and_selected_import_use_current_worker_boundary','test_actual_controlled_utterance_keeps_original_bytes_exact_range_and_completion_cursor','test_controlled_pcm_cleanup_failure_retains_exact_owner_and_never_advances_cursor','test_validation_failure_is_sticky_and_a_retry_cannot_acknowledge_changed_speech','test_cancellation_after_real_derivative_preparation_releases_both_pcm_owners','test_recorded_reader_maps_observed_frames_to_original_intervals_and_saves_original_time','test_failed_native_stop_retains_both_verified_readers_and_controlled_pcm','test_live_play_and_seek_use_controlled_pcm_and_original_coordinates','test_recorded_controls_stay_pinned_through_deferred_native_action_and_close','test_full_library_backup_restores_exact_preferences_without_active_lock','test_other_window_save_is_rejected_without_changing_current_view','test_unicode_crlf_selection_is_exact_and_original_bytes_never_change','test_slow_gui_never_skips_groups_or_catches_up_without_display_time','test_native_owner_destruction_stops_timer_before_late_callbacks','test_unchanged_payloads_are_reused_without_rewriting_or_hardlinking','test_actual_process_death_preserves_older_snapshot_and_commit_boundary[head-73]','test_prepared_pending_source_restores_without_external_original','test_current_completed_translation_remains_passive_and_exports_after_incremental_restore','test_shared_resource_cleanup_failure_cannot_hide_committed_snapshot','test_actual_cli_creates_lists_verifies_exports_and_restores_successive_revisions','test_ui_actions_use_real_canonical_repository_and_never_switch_library','test_restore_flush_failure_keeps_exact_destination_and_recovery_code','test_history_read_rejects_foreign_folder_without_adding_vault_files','test_capture_cancelled_before_open','test_native_export_handler_retains_text_return_and_cleanup_notice','test_reading_export_honours_cancellation_during_final_staging','test_import_report_preserves_success_and_cleanup_notice','test_optional_preseal_builder_seals_exact_component_and_preserves_base_inputs','test_original_profile_pins_and_sbom_are_unchanged_when_optional_component_is_extended[windows]','test_original_profile_pins_and_sbom_are_unchanged_when_optional_component_is_extended[windows-semantic]','test_actual_large_original_view_streams_retries_preserves_edits_and_rechecks_authority','test_actual_byte_validation_stays_on_worker_and_readers_survive_gui_handoff','test_actual_worker_waits_and_native_action_runs_only_on_driving_thread','test_source_worker_never_reads_native_selection_controls_or_opens_the_viewer','test_expired_event_is_refused_before_worker_poll_observes_timeout[exact-deadline]','test_actual_video_extraction_uses_explicit_selected_audio_stream','test_prepared_snapshot_preserves_owned_sources_and_resumes_after_originals_are_lost','test_modal_close_waits_for_settled_operation_and_discards_late_callbacks','test_actual_publication_prepares_exact_text_timeline_and_only_owned_pcm[epub]','test_actual_publication_prepares_exact_text_timeline_and_only_owned_pcm[daisy]','test_complete_backup_restores_external_publication_positions_without_reopening_audio','test_close_waits_for_actual_worker_and_disposes_late_prepared_result','test_revoked_frame_guard_still_releases_actual_reader_and_finishes_close','test_snapshot_rechecks_earlier_component_after_last_hash','test_real_over_64_mib_source_has_bounded_python_memory_and_exact_identity','test_streamed_resume_uses_existing_journal_and_atomic_logical_fragments','test_same_timestamp_change_outside_quote_invalidates_an_already_warm_action','test_actual_over_64_mib_source_imports_without_the_legacy_byte_api','test_real_worker_cancellation_can_resume_from_owned_bytes_after_source_is_deleted','test_actual_large_prepared_request_restore_resume_rebackup_and_verified_quote','test_mixed_streamed_request_and_folder_cursor_restore_keep_external_scan_inactive','test_cli_import_and_reopened_resume_keep_profile_and_original','test_native_handler_captures_profile_and_waits_for_real_worker_completion','test_completed_playback_stops_its_owner_before_advancing_and_saving_cursor','test_verified_pcm_stays_owned_through_delayed_media_handoff','test_live_reading_checkpoint_roundtrips_source_page_and_exact_text_cursor','test_real_master_delay_crosses_chapters_once_and_partitions_are_byte_exact','test_completed_master_survives_full_library_backup_and_exported_publication','test_positive_available_budget_still_completes_a_real_operation[1e+300]', 'test_empty_directory_inventory_has_a_bound', 'test_exact_deadline_before_dispatch_expires_inclusively', 'test_scanned_pdf_requires_explicit_review_for_each_exact_page_before_publication', 'test_valid_unicode_metadata_is_stored_by_real_import[tuple]', 'test_real_managed_batch_quarantines_reopens_reviews_and_resumes_without_source_changes', 'test_quarantined_batch_waits_for_explicit_review_and_refreshes_external_completion', 'test_cancel_settles_existing_ocr_family_before_removing_its_private_files', 'test_completed_step_is_retained_and_resumed_without_duplicate_mutation', 'test_actual_multilingual_ranker_and_complete_token_coverage', 'test_actual_semantic_snapshot_survives_concurrent_membership_revocation', 'test_isolated_cli_reopens_and_reaches_every_retained_source_segment', 'test_real_601_edition_catalog_all_results_reachable_and_exact', 'test_subnanosecond_budget_cannot_authorize_a_same_tick_mutation', 'test_real_desktop_handlers_reach_all_segments_and_go_back_to_exact_page', 'test_actual_5003_files_form_finite_saved_successors_after_reopen', 'test_tampered_managed_model_blocks_reviewed_resume_without_publication', 'test_positive_available_budget_still_completes_a_real_operation[1.0]', 'test_cli_pages_all_twenty_five_explicitly_selected_libraries', 'test_unreadable_directory_rejects_entire_inventory', 'test_reviewed_import_rejects_changed_approval_without_publishing', 'test_positive_available_budget_still_completes_a_real_operation[1]', 'test_real_existing_ocr_bridge_reads_every_selected_image_frame[unicode-png]', 'test_academic_reference_roundtrip_preserves_source_evidence', 'test_academic_import_is_atomic_and_exports_preserve_metadata', 'test_explicit_first_page_uses_captured_budgets_and_existing_deferred_worker', 'test_progress_cannot_spend_the_deadline_then_admit_a_new_mutation', 'test_valid_unicode_metadata_is_stored_by_real_import[list]', 'test_actual_application_semantic_scope_and_original_quotes', 'test_notebook_search_fresh_navigation_and_backup_restore', 'test_directory_inventory_checks_budget_between_entries', 'test_restore_rebackup_preserves_saved_inputs_but_never_reactivates_external_cursor', 'test_real_existing_ocr_bridge_reads_every_selected_image_frame[two-frame-tiff]'} | {'test_long_ascii_source_search_copy_and_context_use_exact_tail['+mode+'-'+retrieval+']' for mode in ('short','thematic') for retrieval in ('thematic','semantic')} | {'test_application_exports_the_selected_topic_with_readable_title['+format+']' for format in ('docx','html')}; required |= {'test_modal_parent_does_not_latch_intrinsically_enabled_controls['+outcome+'-'+str(mask)+']' for outcome in ('success','failure','submit_error') for mask in (0,1,4,5)}; job_cases=[c for c in cases if c.get('classname','').split('.')[-1]=='test_res13_job_control_state']; assert len(job_cases)==271; assert required<={c.get('name') for c in cases} and failed==skipped==0; print(json.dumps(dict(status='PASS',passed=passed,failed=failed,skipped=skipped,semantic_inference='PASS',scanned_source_workflow='PASS',import_batch_review='PASS',academic_workflow='PASS',notebook_research='PASS',large_source_presentation='PASS',streamed_original_import='PASS',streamed_cross_root_recovery='PASS',academic_documents='PASS',nvda='NOT_RUN')))" | Tee-Object 'ci-results/full-bundle-workflows.json'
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
