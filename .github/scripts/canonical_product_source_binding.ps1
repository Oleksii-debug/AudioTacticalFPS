$binding = @'
import hashlib, json, os, pathlib, platform, re, stat, subprocess, sys

CONFIG = json.loads('{"source_commit":"d9f48171cd5232461a041cd34ca207f6231af93d","source_tree":"94a5eb3bbe250935466c916c99ed5649b8e226dd","product_tree":"33f741bca0d30a18a72e7546a2c114e261a6c195","source_parents":["41b763ab7c0505612e157567e8568eccd46f6ae8"],"source_successor_delta":{".github/scripts/carr_windows_full_bundle.ps1":{"before":"74a1e1fc49f94b36c818531974a9046b9935580b","after":"a6dade71c300fa24848fe96e5672e6f6951f7d51"},".github/workflows/carr-windows.yml":{"before":"577171077761bc9b70f1957ae63a7e1ee7a02008","after":"c8fb66a0d11f270fef00021a0912579beb546dbb"},".github/workflows/resonance-owner-install.yml":{"before":"e485e5ac2263615bfe2f168217f9a39f113115a9","after":"8aac354153636ac3a8bf1e9db8479528c3a19098"},"carr-library/src/carr_library/audio/engines.py":{"before":"221439f27eff8f0f334ed467331630ea1153df31","after":"b8be804f1654580fd434c90bee715fd452596519"},"carr-library/tests/audio/test_native_stream_cleanup.py":{"before":null,"after":"7ca8e13a373edd4e8c8ea6a6ddd84619e7397894"}},"source_file_count":5981,"noncontrol_source_map_sha256":"e7f293fbaf96713737deb9301e6c4a57866842d4181ceda8aa96e2438d94e021","production_files":566,"production_python_files":491,"installed_python_files":489,"source_pin_count":2577,"cohort_cases":3408,"previous_qualified_product":{"commit":"41b763ab7c0505612e157567e8568eccd46f6ae8","tree":"ed7129a4d6a5001a8b8d9e90277faea2f5aa4cef","product_tree":"154e653914eb8981885710d43869137547271850"},"previous_owner":{"commit":"16f7bcbb512a7355bf555a53433530ca0d19dba3","tree":"e07b4bf9e51577846a6aacd0aefaed67bc30b415"},"observed_ci_correction_delta":{".github/workflows/carr-windows.yml":{"before":"c8fb66a0d11f270fef00021a0912579beb546dbb","after":"4b0bf44cea86a924a1b0c846964e1a92d9287f1b"},".github/workflows/resonance-owner-install.yml":{"before":"8aac354153636ac3a8bf1e9db8479528c3a19098","after":"86ceef4be8fe0ddb2065475ec394a0edd6c5ca9c"},"carr-library/scripts/windows_media_conversion_smoke.py":{"before":"41a811a772f6a07144a63f8c2ca1bd15858ea61e","after":"960e56dc5e2eb2e7a183d93020c4e8f31c5da3b0"}}}')
"""Finite insertion/inverse recipe for the existing nineteen-step owner workflow."""

WORKFLOW_PATH = '.github/workflows/resonance-owner-install.yml'
CONTROL_PATHS = (
    '.github/scripts/run_canonical_focused_cohort.py',
    '.github/scripts/canonical_product_source_binding.ps1',
    WORKFLOW_PATH,
)
RETIRE_PREVIOUS = '46a5165e5217344e69c39a75285f7856e664366e'
RETIRE_PREDICATE = ("github.repository == 'Oleksii-debug/AudioTacticalFPS' && github.event_name == 'push' "
                    "&& github.ref == 'refs/heads/resonance/owner-canonical-convergence-20261204' "
                    "&& github.event.before == '" + RETIRE_PREVIOUS + "'")
CONCURRENCY = ("concurrency:\n"
    "  # One reviewed fast-forward replaces only the obsolete owner-source group.\n"
    "  # Every other event retains its original SHA group and non-cancelling policy.\n"
    "  group: resonance-owner-install-${{ " + RETIRE_PREDICATE + " && '" + RETIRE_PREVIOUS + "' || github.sha }}\n"
    "  cancel-in-progress: ${{ " + RETIRE_PREDICATE + " }}\n")
NORMALIZE = '''      - name: Preserve the exact original LF source bytes
        timeout-minutes: 2
        working-directory: ${{ runner.temp }}
        run: git config --global core.autocrlf false

'''
BIND = '''      - name: Bind the exact unified source and owner qualification controls
        timeout-minutes: 3
        run: |
          . (Join-Path $env:GITHUB_WORKSPACE '.github/scripts/canonical_product_source_binding.ps1')

'''


def focused_step(mode, expected_cases, expected_python, expected_files):
    assert mode in ('source', 'installed')
    installed = mode == 'installed'
    name = ('Require all 69 source modules against the admitted owner inputs' if not installed else
            'Require all 69 installed modules and exact source outcome parity')
    executable = 'python' if not installed else "& (Join-Path $bundle '.venv/Scripts/python.exe')"
    bundle_option = '' if not installed else ' --bundle $bundle'
    checks = ("if ($record.installed_identity.declared_python_files -ne " + str(expected_python)
              + " -or $record.exact_source_installed_case_identity -ne $true "
              "-or $record.installed_package_and_original_complete_seal -cne 'UNCHANGED') "
              "{ throw 'The installed whole-cohort identity, outcomes or original seal changed.' }") if installed else ''
    checks_line = '          ' + checks + '\n' if checks else ''
    return f'''      - name: {name}
        timeout-minutes: 20
        run: |
          $ErrorActionPreference = 'Stop'
          $build = $env:RESONANCE_OWNER_BUILD
          $work = $env:RESONANCE_OWNER_WORK
          $bundle = Join-Path $work 'bundle'
          $driver = Join-Path $env:GITHUB_WORKSPACE '.github/scripts/run_canonical_focused_cohort.py'
          {executable} -I -B -X utf8 $driver --project (Get-Location).Path --mode {mode}{bundle_option} --owner-build $build --owner-work $work 2>&1 | Tee-Object 'owner-install-results/focused-{mode}.txt'
          if ($LASTEXITCODE -ne 0) {{ exit $LASTEXITCODE }}
          $record = Get-Content 'owner-install-results/focused-{mode}-cohort.json' -Raw | ConvertFrom-Json
          if ($record.status -cne 'PASS' -or $record.mode -cne '{mode}' -or $record.producer_commit -cne $env:GITHUB_SHA -or @($record.records).Count -ne 69 -or $record.collected -ne {expected_cases} -or $record.skipped -ne 6 -or $record.passed -ne ({expected_cases} - 6) -or $record.unchanged_production_files -ne {expected_files}) {{ throw 'The exact complete focused cohort did not pass.' }}
          if ($record.owner_before.scope -cne 'ORIGINAL_TRANSFER_B_TO_ACTUAL_OWNER_INSTALLED_I' -or $record.owner_after.base_manifest.sha256 -cne $record.owner_before.base_manifest.sha256 -or $record.owner_after.installed_manifest.sha256 -cne $record.owner_before.installed_manifest.sha256) {{ throw 'The owner transfer and installed receipt binding changed.' }}
{checks_line}\

'''


ARCHIVE_ADMISSION = '''          $focusedSource = Get-Content 'owner-install-results/focused-source-cohort.json' -Raw | ConvertFrom-Json
          $focusedInstalled = Get-Content 'owner-install-results/focused-installed-cohort.json' -Raw | ConvertFrom-Json
          if ($focusedSource.status -cne 'PASS' -or $focusedInstalled.status -cne 'PASS' -or $focusedSource.producer_commit -cne $env:GITHUB_SHA -or $focusedInstalled.producer_commit -cne $env:GITHUB_SHA -or $focusedInstalled.exact_source_installed_case_identity -ne $true) { throw 'Final delivery requires both exact current 69-module focused receipts.' }
          $ownerCommand = Get-Content 'owner-install-results/actual-owner-cmd/receipt.json' -Raw | ConvertFrom-Json
          if ($ownerCommand.status -cne 'PASS' -or $ownerCommand.source_commit -cne $env:GITHUB_SHA -or $ownerCommand.entrypoint -cne 'SetupOnThisPC.cmd' -or $ownerCommand.exit_code -ne 0 -or $ownerCommand.process_cleanup -cne 'CONFIRMED' -or $ownerCommand.transfer_base_unchanged -ne $true) { throw 'The actual shipped owner CMD did not qualify this unchanged transfer base.' }
'''
WHEEL_RETENTION = '''          $driver = Join-Path $env:GITHUB_WORKSPACE '.github/scripts/run_canonical_focused_cohort.py'
          python -I -B -X utf8 $driver --project (Get-Location).Path --mode retain-wheel --owner-build $env:RESONANCE_OWNER_BUILD --owner-work $env:RESONANCE_OWNER_WORK 2>&1 | Tee-Object 'owner-install-results/tested-application-wheel.txt'
          if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
          $wheelReceipt = Get-Content 'owner-install-results/tested-application-wheel.json' -Raw | ConvertFrom-Json
          if ($wheelReceipt.schema -cne 'resonance.owner-tested-wheel/1' -or $wheelReceipt.status -cne 'PASS' -or $wheelReceipt.source_commit -cne $env:GITHUB_SHA -or $wheelReceipt.source_run_id -ne [long]$env:GITHUB_RUN_ID -or $wheelReceipt.source_run_attempt -ne [int]$env:GITHUB_RUN_ATTEMPT -or $wheelReceipt.base_manifest_sha256 -cne $original.manifest_sha256 -or $wheelReceipt.installed_manifest_sha256 -cne $ownerCommand.installed_manifest_sha256 -or $wheelReceipt.wheel_rebuilt_for_retention -ne $false) { throw 'The retained original wheel is not bound to this actual owner installation.' }
'''
ORIGINAL_SETUP_INVOCATION = "          & $bootstrap -I -B -X utf8 $helper --download --with-audio --output $work 2>&1 | Tee-Object 'owner-install-results/actual-owner-setup.txt'\n"
OWNED_SETUP_INVOCATION = "          $driver = Join-Path $env:GITHUB_WORKSPACE '.github/scripts/run_canonical_focused_cohort.py'\n" \
    "          python -I -B -X utf8 $driver --project (Get-Location).Path --mode owner-cmd --owner-build $env:RESONANCE_OWNER_BUILD --owner-work $work 2>&1 | Tee-Object 'owner-install-results/actual-owner-setup.txt'\n"


def once(source, old, new):
    assert source.count(old) == 1, (old[:100], source.count(old))
    return source.replace(old, new)


def transform_workflow(original, *, expected_cases, expected_python, expected_files):
    assert '    timeout-minutes: 90\n' in original
    result = once(original, '    timeout-minutes: 90\n', '    timeout-minutes: 240\n')
    result = once(result, 'concurrency:\n  group: resonance-owner-install-${{ github.sha }}\n  cancel-in-progress: false\n', CONCURRENCY)
    result = once(result, "      PYTHONUNBUFFERED: '1'\n",
                  "      PYTHONUNBUFFERED: '1'\n      SOURCE_DATE_EPOCH: '315532800'\n      PYTHONHASHSEED: '0'\n")
    result = once(result, '    steps:\n', '    steps:\n' + NORMALIZE)
    result = once(result, '          persist-credentials: false\n',
                  '          persist-credentials: false\n          fetch-depth: 5\n')
    first_native = '      - name: Require native CMD argument routing before assembling the delivery\n'
    result = once(result, first_native, BIND + first_native)
    nvda = '      - name: Qualify installed Search Center with actual NVDA text in both languages\n'
    focused = ''.join(focused_step(mode, expected_cases, expected_python, expected_files)
                      for mode in ('source', 'installed'))
    result = once(result, nvda, focused + nvda)
    result = once(result, ORIGINAL_SETUP_INVOCATION, OWNED_SETUP_INVOCATION)
    archive = '      - name: Archive only the unchanged transferable base after native acceptance\n'
    index = result.index(archive)
    before, tail = result[:index], result[index:]
    tail = once(tail, "          $original = Get-Content 'owner-install-results/assembly.json' -Raw | ConvertFrom-Json\n",
                ARCHIVE_ADMISSION + "          $original = Get-Content 'owner-install-results/assembly.json' -Raw | ConvertFrom-Json\n")
    boundary = '\n      - name: Retain the exact complete ZIP for one extraction\n'
    tail = once(tail, boundary, WHEEL_RETENTION + boundary)
    return before + tail


INTEGRATION_BASE = 'a5c642dd660bb69ca9af97e051085cf5c8aa9b9f'
INTEGRATION_TREE = '2c68267cd0e00f18a36f4b1b3ed27b5c0811d8ce'
INTEGRATION_PARENTS = ('62a77972c8e1c34ccf568e73a21b8a76685d4271',
                       '2adac96b248a8069cb4827fdd2613ec084357b9d')
SUCCESSOR_REQUIRED = frozenset(('carr-library/src/carr_library/audio/engines.py',
                               'carr-library/tests/audio/test_native_stream_cleanup.py'))
SUCCESSOR_ALLOWED = SUCCESSOR_REQUIRED | frozenset((
    '.github/workflows/carr-windows.yml', '.github/scripts/carr_windows_full_bundle.ps1',
    '.github/workflows/resonance-owner-install.yml'))

project = pathlib.Path.cwd().resolve(strict=True)
root = project.parent
output = project / 'owner-install-results'
output.mkdir(exist_ok=True)


def git(*arguments):
    return subprocess.check_output(['git', *arguments], cwd=root).decode('utf-8').strip()


def tree(ref):
    rows = {}
    for encoded in subprocess.check_output(['git', 'ls-tree', '-r', '-z', ref], cwd=root).split(b'\0'):
        if not encoded:
            continue
        metadata, name = encoded.split(b'\t', 1)
        mode, kind, digest = metadata.decode('ascii').split(' ')
        name = name.decode('utf-8')
        assert mode == '100644' and kind == 'blob' and name not in rows, name
        rows[name] = digest
    return rows


def blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_mode, info.st_nlink)


def path_matches_descriptor(path, path_info, descriptor_info):
    expected = list(identity(descriptor_info))
    if os.name == 'nt' and path.suffix.lower() in ('.exe', '.bat', '.cmd', '.com'):
        expected[5] |= 0o111
    return identity(path_info) == tuple(expected)


def source_bytes(path):
    before = path.lstat()
    assert stat.S_ISREG(before.st_mode) and before.st_nlink == 1
    assert not getattr(before, 'st_file_attributes', 0) & 0x400
    assert 0 <= before.st_size <= 2 * 1024 * 1024, str(path)
    with path.open('rb', buffering=0) as stream:
        held = os.fstat(stream.fileno())
        assert path_matches_descriptor(path, before, held)
        raw = stream.read(2 * 1024 * 1024 + 1)
        assert len(raw) == before.st_size
        assert identity(os.fstat(stream.fileno())) == identity(held)
        assert identity(path.lstat()) == identity(before)
    return raw


current = os.environ['GITHUB_SHA']
source = CONFIG['source_commit']
assert re.fullmatch('[0-9a-f]{40}', current) and git('rev-parse', 'HEAD') == current
assert isinstance(source, str) and re.fullmatch('[0-9a-f]{40}', source)
assert git('rev-parse', 'HEAD^') == source
previous_owner = CONFIG['previous_owner']
previous_product = CONFIG['previous_qualified_product']
assert git('show', '-s', '--format=%P', 'HEAD').split() == [source, previous_owner['commit']]
assert git('rev-parse', source + '^{tree}') == CONFIG['source_tree']
assert git('show', '-s', '--format=%P', source).split() == CONFIG['source_parents']
assert CONFIG['source_parents'] == [previous_product['commit']]
assert git('rev-parse', previous_product['commit'] + '^{tree}') == previous_product['tree']
assert git('show', '-s', '--format=%P', previous_product['commit']).split() == [INTEGRATION_BASE]
assert git('rev-parse', previous_product['commit'] + ':carr-library') == previous_product['product_tree']
assert git('rev-parse', previous_owner['commit'] + '^{tree}') == previous_owner['tree']
assert git('show', '-s', '--format=%P', previous_owner['commit']).split() == [previous_product['commit']]
assert git('rev-parse', INTEGRATION_BASE + '^{tree}') == INTEGRATION_TREE
assert git('show', '-s', '--format=%P', INTEGRATION_BASE).split() == list(INTEGRATION_PARENTS)
assert git('rev-parse', source + ':carr-library') == CONFIG['product_tree']
actual, original = tree('HEAD'), tree(source)
previous = tree(previous_product['commit'])
old_owner = tree(previous_owner['commit'])
integration = tree(INTEGRATION_BASE)
successor_changed = {name for name in set(previous) | set(integration)
                     if previous.get(name) != integration.get(name)}
assert successor_changed == SUCCESSOR_ALLOWED
assert set(integration) <= set(previous)
assert set(previous) - set(integration) == {'carr-library/tests/audio/test_native_stream_cleanup.py'}
successor_delta = {name: {'before': integration.get(name), 'after': previous[name]}
                   for name in sorted(successor_changed)}
assert successor_delta == CONFIG['source_successor_delta']
assert set(old_owner) == set(previous) == set(original)
assert {name for name in previous if old_owner[name] != previous[name]} == set(CONTROL_PATHS)
correction_paths = frozenset(('.github/workflows/carr-windows.yml',
    WORKFLOW_PATH, 'carr-library/scripts/windows_media_conversion_smoke.py'))
correction_changed = {name for name in previous if original[name] != previous[name]}
assert correction_changed == correction_paths
correction_delta = {name: {'before': previous[name], 'after': original[name]}
                    for name in sorted(correction_changed)}
assert correction_delta == CONFIG['observed_ci_correction_delta']
assert len(actual) == len(original) == CONFIG['source_file_count']
assert set(actual) == set(original)
assert {path for path in actual if actual[path] != original[path]} == set(CONTROL_PATHS)
unchanged = [[path, actual[path]] for path in sorted(actual) if path not in CONTROL_PATHS]
assert unchanged == [[path, original[path]] for path in sorted(original) if path not in CONTROL_PATHS]
unchanged_digest = hashlib.sha256(json.dumps(unchanged, ensure_ascii=True,
    separators=(',', ':')).encode('ascii')).hexdigest()
assert unchanged_digest == CONFIG['noncontrol_source_map_sha256']

# Reconstruct the exact owner workflow from C. Existing nineteen step bodies,
# triggers, permissions and native gates survive; the finite changes are explicit.
owner_original = subprocess.check_output(['git', 'show', source + ':' + WORKFLOW_PATH], cwd=root).decode('utf-8')
owner_expected = transform_workflow(owner_original,
    expected_cases=CONFIG['cohort_cases'],
    expected_python=CONFIG['installed_python_files'],
    expected_files=CONFIG['production_files'])
owner_actual = source_bytes(root / WORKFLOW_PATH).decode('utf-8')
assert owner_actual == owner_expected
assert len(owner_actual.encode('utf-8')) < 500000

prefixes = ('carr-library/src/carr_library/', 'carr-library/bootstrap/')
production = {path: digest for path, digest in actual.items() if path.startswith(prefixes)}
assert len(production) == CONFIG['production_files']
assert sum(path.endswith('.py') for path in production) == CONFIG['production_python_files']
product_files = {}
for relative, expected in sorted(production.items()):
    raw = source_bytes(root / relative)
    assert blob(raw) == expected, relative
    product_files[relative] = {'blob': expected, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}

pin_prefixes = prefixes + ('carr-library/scripts/', 'carr-library/tests/', 'carr-library/packaging/')
pin_suffixes = ('.py', '.json', '.lock', '.toml', '.in', '.c', '.h', '.rc', '.cmd', '.sql', '.txt')
pins = {path: digest for path, digest in actual.items()
        if path in CONTROL_PATHS or path in ('carr-library/pyproject.toml', 'carr-library/MANIFEST.in')
        or (path.startswith(pin_prefixes) and path.endswith(pin_suffixes))}
assert len(pins) == CONFIG['source_pin_count']
for relative, expected in sorted(pins.items()):
    raw = source_bytes(root / relative)
    assert blob(raw) == expected, relative
    if relative.endswith('.py'):
        compile(raw, relative, 'exec', dont_inherit=True)
assert not git('status', '--porcelain', '--untracked-files=no')
record = {
    'schema': 'resonance.owner-focused-source/1', 'status': 'SOURCE_BOUND',
    'producer_commit': current, 'producer_tree': git('rev-parse', 'HEAD^{tree}'),
    'composed_parent': source, 'composed_tree': CONFIG['source_tree'],
    'source_parents': CONFIG['source_parents'], 'product_tree': CONFIG['product_tree'],
    'integration_base': {'commit': INTEGRATION_BASE, 'tree': INTEGRATION_TREE,
                         'parents': list(INTEGRATION_PARENTS)},
    'source_successor_delta': successor_delta,
    'previous_owner': previous_owner, 'previous_qualified_product': previous_product,
    'observed_ci_correction_delta': correction_delta,
    'control_paths': list(CONTROL_PATHS), 'source_pins': pins,
    'production_files': product_files, 'production_count': len(product_files),
    'production_python_count': CONFIG['production_python_files'],
    'installed_python_files': CONFIG['installed_python_files'],
    'noncontrol_source_files': len(unchanged), 'noncontrol_source_map_sha256': unchanged_digest,
    'owner_original_workflow': {'blob': original[WORKFLOW_PATH], 'bytes': len(owner_original.encode('utf-8')),
        'sha256': hashlib.sha256(owner_original.encode('utf-8')).hexdigest()},
    'owner_control_workflow': {'blob': actual[WORKFLOW_PATH], 'bytes': len(owner_actual.encode('utf-8')),
        'sha256': hashlib.sha256(owner_actual.encode('utf-8')).hexdigest()},
    'preserved_original_steps': 19, 'original_workflow_inverse': 'EXACT',
    'focused_modules': 69, 'focused_expected_cases': CONFIG['cohort_cases'],
    'original_module_deadline_seconds': 600, 'original_module_log_limit_bytes': 16777216,
    'historical_execution': 'NOT_TRANSFERRED', 'current_native_execution': 'NOT_RUN',
    'python': sys.version, 'platform': platform.platform(),
}
raw = (json.dumps(record, sort_keys=True, indent=2) + '\n').encode('utf-8')
assert len(raw) <= 2 * 1024 * 1024
destination = output / 'focused-source-binding.json'
with destination.open('xb', buffering=0) as stream:
    assert stream.write(raw) == len(raw)
    stream.flush()
    os.fsync(stream.fileno())
assert source_bytes(destination) == raw
print(json.dumps({key: value for key, value in record.items()
                  if key not in ('production_files', 'source_pins')}, sort_keys=True))
'@
$binding | python -I -B -X utf8 -
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
