$ErrorActionPreference = 'Stop'
$work = $env:CARR_FULL_DELIVERY_WORK
$core = Join-Path $work 'core'
$prepared = Join-Path $work 'prepared'
$destination = Join-Path $work 'delivery'
$source = (git rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$deliver = @'
import hashlib, importlib.util, json, pathlib, sys
project = pathlib.Path.cwd()
core, prepared, destination = map(pathlib.Path, sys.argv[1:4])
commit = sys.argv[4]
def load(name):
    path = project / 'packaging' / (name + '.py')
    spec = importlib.util.spec_from_file_location('core_delivery_' + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
def require(condition, message):
    if not condition:
        raise ValueError(message)
verifier, publisher = load('install_windows'), load('create_delivery')
raw = verifier._read_metadata(core, core / 'bundle-manifest.json', verifier.MAX_MANIFEST)
source_manifest = verifier._manifest(core, raw)
local_raw = verifier._read_metadata(prepared, prepared / 'bundle-manifest.json', verifier.MAX_MANIFEST)
local_manifest = verifier._manifest(prepared, local_raw)
require(source_manifest['source_commit'] == local_manifest['source_commit'] == commit,
        'Core, prepared installation and checkout must share one exact source commit.')
require(source_manifest['source_tree'] == local_manifest['source_tree'],
        'Prepared installation changed the source tree.')
require(all(source_manifest.get(name) is True for name in
            ('bundled_python', 'bundled_ocr', 'bundled_model', 'bundled_launcher')),
        'Transfer requires the tested Python, OCR, approved model and source-bound native launcher.')
require(all(source_manifest.get(name, False) is False for name in
            ('bundled_native_runtime', 'bundled_audio_runtime', 'bundled_audio')),
        'This delivery profile excludes supplemental native and FFmpeg payloads.')
publisher._require_transferable_runtime_inventory(source_manifest)
verifier.verify(core, manifest_bytes=raw)
verifier.verify(prepared, manifest_bytes=local_raw)
original_files, local_files = source_manifest['files'], local_manifest['files']
require(local_manifest.get('bundled_native_runtime') is True and
        all(local_files.get(name) == digest for name, digest in original_files.items()),
        'The actual installed local copy must retain every transferred byte unchanged.')
extra = set(local_files) - set(original_files)
require(extra and all(name.startswith('native-runtime/') for name in extra),
        'The local installation may add only its separately acquired native supplement.')
core_digest = hashlib.sha256(raw).hexdigest()
prepared_digest = hashlib.sha256(local_raw).hexdigest()
qualification = json.loads((project / 'ci-results/full-transfer-installation.json').read_bytes())
desktop = json.loads((project / 'ci-results/full-transfer-desktop.json').read_bytes())
require(qualification.get('status') == 'PASS' and qualification.get('source_commit') == commit and
        all(qualification.get(name) == 'PASS' for name in
            ('offline_install', 'native_dependencies', 'self_test', 'launchers',
             'native_academic_editions', 'nvda_research_generated_text')),
        'The actual pre-install, offline installation and native launch gates must pass first.')
require(desktop.get('status') == 'PASS' and desktop.get('source_commit') == commit and
        desktop.get('manifest_sha256') == prepared_digest and len(desktop.get('checks', [])) == 8,
        'The actual Ukrainian desktop qualification must match this prepared manifest.')
nvda = json.loads((project / 'ci-results/full-transfer-nvda.json').read_bytes())
require(nvda.get('status') == 'PASS' and nvda.get('source_commit') == commit and
        nvda.get('manifest_sha256') == prepared_digest and
        nvda.get('nvda_generated_speech') == 'PASS' and nvda.get('native_keyboard') == 'PASS' and
        nvda.get('owned_process_cleanup') == 'PASS' and len(nvda.get('observations', [])) == 5 and
        nvda.get('audio_listening') == nvda.get('human_nvda_acceptance') == 'NOT_RUN' and
        nvda.get('nvda', {}).get('version') == '2026.3.2' and
        nvda['nvda'].get('source_commit') == '4bdd1e4cacb85f9c9d04bcfd465341abaa53cd42' and
        nvda['nvda'].get('sha256') == 'daf2abfe6f94ba4cb842d39f1a65224a6c6954ad1cb965332d554b70169bd13e',
        'Actual private NVDA generated-speech observations must bind this exact installation.')
nvda_log = nvda['logs']['nvda.log']
log_bytes = (project / nvda_log['path']).read_bytes()
require(len(log_bytes) == nvda_log['bytes'] and
        hashlib.sha256(log_bytes).hexdigest() == nvda_log['sha256'],
        'The retained NVDA IO log differs from the observed result.')
require((prepared / '.venv/.installation-complete').is_file(),
        'The prepared installation is incomplete.')
require(not (core / '.venv').exists(), 'The transferred core must remain uninstalled.')
builder = load('build_windows_bundle')
pins = builder.read_lock(project / 'packaging/windows-semantic-cp311.lock')
require(len(pins) == 55, 'The full application requires its reviewed 55-pin inventory.')
base_sbom = json.loads((project / 'packaging/windows-semantic-sbom.cdx.json').read_bytes())
spelling = builder.spellcheck_snapshot(pathlib.Path(sys.argv[5]))
expected_sbom = builder.spellcheck_sbom_bytes(base_sbom, spelling)
require(original_files.get('runtime-sbom.cdx.json') == hashlib.sha256(expected_sbom).hexdigest(),
        'The delivery must retain the same 55-pin SBOM and admitted optional spelling component.')
semantic = json.loads((project / 'ci-results/full-transfer-semantic.json').read_bytes())
launcher = json.loads((project / 'ci-results/full-transfer-launcher.json').read_bytes())
require(semantic.get('status') == 'PASS' and semantic.get('source_commit') == commit and
        semantic.get('manifest_sha256') == prepared_digest and semantic.get('passed') == 10 and
        semantic.get('failed') == 0 and semantic.get('skipped') == 0 and
        semantic.get('private_native_dll_paths_verified') is True,
        'Actual installed MiniLM inference must match this exact locally prepared installation.')
require(launcher.get('status') == 'passed' and
        launcher.get('actual_installed_app_self_test_verified') is True and
        launcher.get('launcher_sha256') == original_files['ResearchLibrary.exe'],
        'The transferred native launcher must have passed against this actual installed copy.')
require(semantic['model_revision'] == 'faf4aa4225822f3bc6376869cb1164e8e3feedd0' and
        semantic['model_sha256'] == original_files['models/minilm/model_optimized.onnx'],
        'The tested inference model differs from the transferred pinned model.')
complete = pathlib.Path(sys.argv[6])
def retained_file(path):
    raw = path.read_bytes()
    return dict(path=path.relative_to(project).as_posix(), bytes=len(raw),
                sha256=hashlib.sha256(raw).hexdigest())
academic_required = {"native dialog finished with an explicit successful save", "new reference starts with title keyboard focus", "publication edition has its localized native accessible name", "publication edition follows its associated native static label", "From book copies the explicitly selected publication edition", "changing the local source link keeps publication text independent", "native edition control accepts keyboard focus", "Shift+Tab reaches publication year", "Tab returns to publication edition", "invalid save keeps edition and notes with focus on readable status", "asynchronous save prevents conflicting edition edits", "real native form saved publication edition and independent source link", "native Save ran outside the wx UI thread", "reopened native editor restores publication edition and personal notes", "declined discard retains the edited edition and readable status focus", "updated publication edition survives application reopen", "reference details and list distinguish publication edition in selected language", "native import opens with focus on selectable references", "preview list distinguishes publications that have the same title", "native selection presents exact publication edition without moving focus", "viewing import metadata saves no reference", "only the explicitly checked edition is imported without a source link", "all original catalog metadata remains unchanged", "all retained original source bytes remain unchanged", "text export retains public edition and excludes private notes", "ris export retains public edition and excludes private notes", "bibtex export retains public edition and excludes private notes", "csl-json export retains public edition and excludes private notes", "csv export retains public edition and excludes private notes"}
research_required = {"native accelerator opens the production Search Center", "the current library alone starts checked", "details contain the exact immutable quotation", "source details are native read-only text", "original context is unmodified and read-only", "three Tab keys reach the verified quotation action", "native copy publishes the exact source quotation", "unsaved note and active source scope are preserved", "source bytes and saved evidence remain exact", "observed text came from the owned NVDA and the requested bundled driver", "NVDA observed the application's actual native focus objects"}
speech_required = {"dialog and search input", "selected source library", "unchecked source state", "checked source state", "source result identity", "read-only details name", "exact quotation in native details", "original context window", "original English and Ukrainian source text", "result after context dismissal", "result after copying source", "original unsaved research note"}
native_research = {'academic_editions': {}, 'nvda_generated_text': {}}
for language in ('en', 'uk'):
    for mode in ('academic_edition', 'nvda_research'):
        if mode == 'academic_edition':
            prefix = 'full-transfer-academic-edition-' + language
            report_path = project / 'ci-results' / (prefix + '.json')
            expected_helper = 'tests/ui/native_res11_academic_edition_smoke.py'
            source_files = {
                'carr_library': project / 'src/carr_library/__init__.py',
                'bootstrap': project / 'bootstrap/__init__.py',
                'carr_library.application': project / 'src/carr_library/application.py',
                'carr_library.ui.academic_library_dialog': project / 'src/carr_library/ui/academic_library_dialog.py'}
        else:
            prefix = 'full-transfer-nvda-research-' + language
            report_path = project / 'ci-results' / prefix / 'result.json'
            expected_helper = 'tests/ui/native_nvda_research_smoke.py'
            source_files = {
                'carr_library.application': project / 'src/carr_library/application.py',
                'carr_library.ui.desktop_app': project / 'src/carr_library/ui/desktop_app.py',
                'carr_library.ui.federated_search': project / 'src/carr_library/ui/federated_search.py',
                'carr_library.ui.audio_studio': project / 'src/carr_library/ui/audio_studio.py',
                'carr_library.ui.studio_labels': project / 'src/carr_library/ui/studio_labels.py'}
        binding_path = report_path.with_name(report_path.stem + '-installed-binding.json')
        binding = json.loads(binding_path.read_bytes())
        report_raw = report_path.read_bytes()
        report = json.loads(report_raw)
        require(binding.get('status') == 'PASS' and binding.get('mode') == mode and
                binding.get('source_commit') == commit and binding.get('manifest_sha256') == prepared_digest and
                pathlib.Path(binding.get('bundle', '')).resolve() == prepared.resolve() and
                binding.get('package_bytes_before_and_after') == 'PASS' and
                binding.get('installed_python_files') == semantic['installed_python_files'] and
                binding.get('report_sha256') == hashlib.sha256(report_raw).hexdigest() and
                binding.get('report_bytes') == len(report_raw),
                'Native research evidence is not bound to this exact unchanged installed candidate.')
        require(set(binding.get('origins', {})) == {'carr_library', 'bootstrap'} and
                all(pathlib.Path(value).resolve().is_relative_to(prepared.resolve() / '.venv')
                    for value in binding['origins'].values()),
                'Native research package roots must belong to the installed preparation.')
        expected_helpers = {expected_helper}
        if mode == 'nvda_research':
            expected_helpers.add('tests/ui/nvda_capture_plugin.py')
            expected_helpers.add('scripts/windows_installed_nvda_smoke.py')
        require(set(binding.get('helper_sha256', {})) == expected_helpers and
                all(hashlib.sha256((project / name).read_bytes()).hexdigest() == digest
                    for name, digest in binding['helper_sha256'].items()),
                'The retained native research result used different observation helpers.')
        origins = report.get('package_origins' if mode == 'academic_edition' else 'origins', {})
        require(set(origins) == set(source_files), 'Native research omitted its exact package origins.')
        for name, source_file in source_files.items():
            actual = pathlib.Path(origins[name]['path']).resolve(strict=True)
            require(actual.is_relative_to(prepared.resolve() / '.venv') and
                    origins[name]['sha256'] == hashlib.sha256(actual.read_bytes()).hexdigest() ==
                    hashlib.sha256(source_file.read_bytes()).hexdigest(),
                    'A reported native research module differs from the installed/source candidate.')
        paths = [report_path, binding_path, project / 'ci-results' / (prefix + '.txt')]
        require(report.get('status') == 'PASS', 'Native research did not complete.')
        if mode == 'academic_edition':
            require(report.get('language') == language and report.get('installed_package') == 'PASS' and
                    report.get('errors') == [] and academic_required <= set(report.get('checks', [])) and
                    report.get('nvda') == report.get('manual_keyboard') == 'NOT_RUN',
                    'Both installed academic edition locales must retain every native check and its scope.')
            native_research['academic_editions'][language] = dict(
                status='PASS', installed_package='PASS', checks=report['checks'],
                nvda='NOT_RUN', manual_keyboard='NOT_RUN',
                evidence=[retained_file(path) for path in paths])
        else:
            require(report.get('ui_language') == language and report.get('source_override') is None and
                    report.get('speech_output') == 'text' and report.get('requested_synth') == 'silence' and
                    report.get('failures') == [] and research_required <= set(report.get('checks', [])) and
                    report.get('manual_listening') == report.get('physical_audio') ==
                    report.get('physical_keyboard') == 'NOT_RUN',
                    'Research NVDA must use actual installed text observations without audio/listening claims.')
            identity = report['nvda']
            portable = prepared.parent / 'nvda-private-qualification/portable'
            observer = report_path.parent / 'profile/scratchpad/globalPlugins/resonanceAcceptance.py'
            require(identity.get('nvda_version') == '2026.3.2' and identity.get('synth') == 'silence' and
                    pathlib.Path(identity.get('executable_path', '')).samefile(portable / 'nvda.exe') and
                    pathlib.Path(identity.get('config_path', '')).samefile(report_path.parent / 'profile') and
                    pathlib.Path(identity.get('observer_path', '')).samefile(observer) and
                    report.get('observer_sha256') == hashlib.sha256(observer.read_bytes()).hexdigest() ==
                    binding['helper_sha256']['tests/ui/nvda_capture_plugin.py'] and
                    report.get('io_observer_sha256') == binding['helper_sha256']['scripts/windows_installed_nvda_smoke.py'],
                    'Research NVDA did not use the already pinned private portable instance and exact observer.')
            events_path = report_path.parent / 'profile/resonance-speech.jsonl'
            events = [json.loads(line) for line in events_path.read_bytes().splitlines() if line]
            require([row.get('sequence') for row in events] == list(range(1, len(events) + 1)) and
                    all(row.get('pid') == identity['pid'] for row in events),
                    'The retained NVDA observer stream has an incomplete or foreign sequence.')
            by_sequence = {row['sequence']: row for row in events}
            assertions = report.get('speech_assertions', [])
            require(len(assertions) == len(speech_required) and
                    {item.get('name') for item in assertions} == speech_required,
                    'Both research locales must retain every required actual NVDA announcement.')
            for observed in assertions:
                rows = [by_sequence[number] for number in observed['sequences']]
                require(rows and all(row.get('kind') == 'generated_speech' and
                        row.get('synth') == 'silence' and
                        row.get('focus', {}).get('process_id') == binding['application_pid'] for row in rows) and
                        observed['actual_text'] == [row['text'] for row in rows] and
                        all(part.casefold() in ' '.join(observed['actual_text']).casefold()
                            for part in observed['required_text']),
                        'A research announcement cannot be rederived from owned NVDA text events.')
            # Admit the three real Studio fields separately; preserve all research announcements.
            import runpy
            studio_required = {
                'plan': ('Production plan; exact roles, directions and local output'
                         if language == 'en' else 'План виробництва; точні ролі, вказівки й локальний результат'),
                'differences': ('Reading-copy changes; original source remains unchanged'
                                if language == 'en' else 'Зміни копії для читання; оригінальне джерело незмінне'),
                'status': ('Audio Studio status and render progress'
                           if language == 'en' else 'Стан аудіостудії та перебіг рендерингу')}
            studio_navigation = {'plan': 'F6 + Tab', 'differences': 'Ctrl+Shift+Tab + Tab', 'status': 'Tab'}
            studio = report.get('studio_observations', [])
            require([item.get('control') for item in studio] == list(studio_required) and
                    'Studio keyboard observation preserves the original unsaved note and source' in report.get('checks', []),
                    'Both locales must complete all Studio fields and return to the unchanged research note.')
            io_observer = runpy.run_path(str(project / 'scripts/windows_installed_nvda_smoke.py'))
            io_raw = io_observer['read_log'](report_path.parent / 'nvda.log')
            previous_log_end, previous_sequence = 0, 0
            for observed in studio:
                key = observed['control']
                caption = studio_required[key]
                start, end = observed.get('log_start'), observed.get('log_end')
                require(type(start) is int and type(end) is int and
                        previous_log_end <= start < end <= len(io_raw),
                        'Studio NVDA IO-log ranges must be fresh, ordered and retained.')
                actual_speech = io_observer['captured_speech'](io_raw[start:end])
                require(observed.get('ui_language') == language and
                        observed.get('expected_name') == caption and
                        observed.get('navigation') == studio_navigation[key] and
                        observed.get('query') == 'NVDA+Tab' and
                        observed.get('native_focus') == observed.get('foreground_owner') == 'PASS' and
                        observed.get('app_pid') == binding['application_pid'] and
                        type(observed.get('hwnd')) is int and observed['hwnd'] > 0 and
                        type(observed.get('dialog_hwnd')) is int and observed['dialog_hwnd'] > 0 and
                        observed['hwnd'] != observed['dialog_hwnd'] and
                        observed.get('speech') == actual_speech and
                        any(caption in text for text in actual_speech),
                        'A Studio name must follow actual NVDA+Tab on its native owned field.')
                numbers = observed.get('sequences', [])
                require(numbers and all(type(number) is int for number in numbers) and
                        numbers == sorted(set(numbers)) and numbers[0] > previous_sequence,
                        'Studio native observer sequences must be fresh and ordered.')
                rows = [by_sequence[number] for number in numbers]
                require(all(row.get('kind') == 'generated_speech' and
                            row.get('synth') == 'silence' and
                            row.get('focus', {}).get('process_id') == binding['application_pid'] and
                            row.get('focus', {}).get('window_handle') == observed['hwnd'] and
                            row.get('focus', {}).get('name') == caption for row in rows) and
                        observed.get('actual_text') == [row['text'] for row in rows] and
                        any(caption in row['text'] for row in rows),
                        'The same Studio announcement must match the owned NVDA native focus object.')
                previous_log_end, previous_sequence = end, numbers[-1]
            paths.extend(path for path in report_path.parent.rglob('*')
                         if path.is_file() and path not in paths)
            native_research['nvda_generated_text'][language] = dict(
                status='PASS', speech_output='text', synthesizer='silence', nvda_version='2026.3.2',
                scope='native Search Center, selection, original context, verified copy, unsaved-note return and Studio plan, differences and status',
                manual_listening='NOT_RUN', physical_audio='NOT_RUN', physical_keyboard='NOT_RUN',
                speech_assertions=assertions, studio_observations=studio,
                evidence=[retained_file(path) for path in sorted(set(paths))])
complete_raw = verifier._read_metadata(complete, complete / 'bundle-manifest.json', verifier.MAX_MANIFEST)
complete_manifest = verifier._manifest(complete, complete_raw)
require(complete_manifest['source_commit'] == commit and
        complete_manifest['source_tree'] == source_manifest['source_tree'] and
        all(complete_manifest['files'].get(name) == digest for name, digest in original_files.items()),
        'Transferable payload bytes must be the same as the full accepted platform payload.')

apps = [name for name in original_files
        if name.startswith('wheelhouse/universal_research_library-') and name.endswith('-py3-none-any.whl')]
require(len(apps) == 1, 'Expected one exact source-qualified first-party wheel.')
proof = load('source_wheel').verify_application_wheel(core / apps[0], project.parent, commit)
require(proof['source_tree'] == source_manifest['source_tree'] and
        proof['wheel_sha256'] == original_files[apps[0]],
        'The transferred application differs from the exact tested source.')
# The unchanged publisher rejects native/FFmpeg payloads, requires the
# OCR source archive, and verifies every member of both delivery ZIPs.
result = publisher.create_delivery(core, commit, destination)
archives = result['archives']
verified = publisher.verify_archives(destination / archives['application']['path'],
                                     destination / archives['sources']['path'], raw, commit)
for name, actual in verified.items():
    require(all(actual[key] == archives[name][key]
                for key in ('sha256', 'bytes', 'entries', 'payload_bytes')),
            'Published archives differ from their exact delivery verification.')
receipt = dict(
    schema=1, status='PASS', scope='Windows application with all 55 pinned dependencies, OCR and approved local MiniLM',
    source_commit=commit, source_tree=source_manifest['source_tree'],
    transferred_manifest_sha256=core_digest,
    locally_prepared_manifest_sha256=prepared_digest,
    first_party_wheel_sha256=proof['wheel_sha256'], third_party_dependencies=len(pins),
    optional_spelling_component='spylls==0.1.7+carr.1',
    prior_full_platform_manifest_sha256=hashlib.sha256(complete_raw).hexdigest(),
    every_transferred_file_identical_in_accepted_full_platform=True,
    transferred_files=len(original_files), local_native_files=len(extra),
    every_transferred_file_identical_in_tested_installation=True,
    local_native_preparation='PASS', offline_installation='PASS',
    native_dependencies='PASS', actual_ukrainian_desktop='PASS',
    actual_ukrainian_desktop_checks=len(desktop['checks']),
    launchers='PASS', native_exe_launcher='PASS', archive_union_verification='PASS',
    installed_semantic_inference='PASS', installed_semantic_cases=semantic['passed'],
    model_revision=semantic['model_revision'], model_sha256=semantic['model_sha256'],
    model_publisher_declared_license='Apache-2.0',
    model_notice_sha256=original_files['models/minilm/README.md'],
    nvda='NOT_RUN', signed_release='NOT_RUN',
    nvda_generated_speech='PASS', nvda_version=nvda['nvda']['version'],
    nvda_installer_sha256=nvda['nvda']['sha256'],
    nvda_generated_speech_scope='four Ukrainian landing controls and native Shift+Tab focus return',
    nvda_synthesizer=nvda['synthesizer'], nvda_audio_listening='NOT_RUN',
    human_nvda_acceptance='NOT_RUN', nvda_speech_log_sha256=nvda_log['sha256'],
    nvda_generated_announcements=[{key: item[key] for key in
        ('control', 'expected_name', 'navigation', 'query', 'speech', 'native_focus')}
        for item in nvda['observations']],
    native_academic_publication_editions=native_research['academic_editions'],
    nvda_research_generated_text=native_research['nvda_generated_text'],
    semantic_model='INCLUDED_AND_TESTED', ffmpeg_payload='NOT_INCLUDED',
    supplemental_native_payload='NOT_INCLUDED',
    archives={name: {key: archives[name][key]
                     for key in ('path', 'sha256', 'bytes', 'entries', 'payload_bytes')}
              for name in ('application', 'sources')})
publisher._write_verified_bytes(destination / 'application-installation-qualification.json',
    (json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode('utf-8'),
    lambda: False)
expected = {archives['application']['path'], archives['sources']['path'],
            'START_HERE_UK.txt', 'delivery-verification.json', 'application-installation-qualification.json'}
require({path.name for path in destination.iterdir()} == expected,
        'Delivery must contain only the two verified ZIPs, instructions and receipts.')
print(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True))
'@
$deliver | & $env:CARR_PYTHON -I -B -X utf8 - $core $prepared $destination $source $env:CARR_SPELLCHECK_WHEEL $env:CARR_CI_BUNDLE 2>&1 | Tee-Object ci-results/full-application-delivery.txt
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
