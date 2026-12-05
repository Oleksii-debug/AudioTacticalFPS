"""Observe exact Windows pytest collections; this never qualifies execution.

The focused cohort and installed-bulk selector occurrences are read from their
existing controllers. Stale case totals are recorded as references, not used as
new acceptance thresholds. Every successful observation is COLLECTION_ONLY.
"""
from __future__ import annotations

import argparse
import base64
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import gzip
import hashlib
import importlib.metadata as metadata
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import struct
import subprocess
import sys
import time
import tomllib


REPO = Path(__file__).resolve().parents[2]
PROJECT = REPO / 'carr-library'
MAX_BYTES = 16 * 1024 * 1024
MAX_ARTIFACT_BYTES = 64 * 1024 * 1024
MAX_LOG_ENVELOPE = 1024 * 1024
WORKERS = 2
GROUPS = ('test', 'desktop', 'sync', 'trusted-client', 'ocr-language-detection')
# Resolve the three ranged test-only requirements to the already qualified
# receiver versions; all exact project pins (including NumPy 2.3.5) remain.
TEST_RANGE_PINS = ('beautifulsoup4==4.15.0', 'openpyxl==3.1.5', 'packaging==26.4')
BUILD_PINS = ('setuptools==84.2.1', 'wheel==0.48.0')


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def encoded(value):
    return (json.dumps(value, ensure_ascii=True, separators=(',', ':')) + '\n').encode('ascii')


def write_json(path, value):
    raw = encoded(value)
    require(len(raw) <= MAX_BYTES, 'Collection evidence exceeded its finite byte bound.')
    with path.open('xb') as stream:
        stream.write(raw)


def blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def requirements(project=PROJECT):
    config = tomllib.loads((Path(project) / 'pyproject.toml').read_text(encoding='utf-8'))['project']
    result = list(config['dependencies'])
    for group in GROUPS:
        result.extend(config['optional-dependencies'][group])
    return list(dict.fromkeys([*result, *TEST_RANGE_PINS, *BUILD_PINS]))


def git(*arguments):
    result = subprocess.run(['git', *arguments], cwd=REPO, check=True,
                            capture_output=True, timeout=60)
    require(len(result.stdout) <= MAX_BYTES and len(result.stderr) <= MAX_BYTES,
            'Source identity output exceeded its finite bound.')
    return result.stdout


def source_identity():
    head = git('rev-parse', 'HEAD').decode('ascii').strip()
    require(re.fullmatch(r'[0-9a-f]{40}', head) and head == os.environ.get('GITHUB_SHA'),
            'The checkout must equal the exact event commit.')
    require(not git('status', '--porcelain', '--untracked-files=no'),
            'Collection requires a clean tracked source tree.')
    tree = {}
    for entry in git('ls-tree', '-r', '-z', 'HEAD').split(b'\0'):
        if not entry:
            continue
        header, name = entry.split(b'\t', 1)
        mode, kind, identity = header.decode('ascii').split()
        tree[name.decode('utf-8')] = {'mode': mode, 'kind': kind, 'blob': identity}
    return {'commit': head, 'tree': git('rev-parse', 'HEAD^{tree}').decode('ascii').strip(),
            'product_tree': git('rev-parse', 'HEAD:carr-library').decode('ascii').strip()}, tree


def exact_files(tree, paths):
    result = {}
    for relative in sorted(set(paths)):
        path = REPO / relative
        selected = tree.get(relative)
        require(selected is not None and selected['mode'] in ('100644', '100755')
                and selected['kind'] == 'blob' and path.is_file() and not path.is_symlink()
                and path.resolve(strict=True).is_relative_to(REPO),
                'Missing or nonordinary tracked collection input: ' + relative)
        require(path.stat().st_size <= MAX_BYTES, 'Oversized collection input: ' + relative)
        raw = path.read_bytes()
        require(blob(raw) == selected['blob'], 'Collection input differs from HEAD: ' + relative)
        result[relative] = {'blob': selected['blob'], 'sha256': hashlib.sha256(raw).hexdigest(),
                            'size_bytes': len(raw)}
    return result


def load_tool(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def dependencies():
    from packaging.requirements import Requirement
    requested = requirements()
    for text in requested:
        item = Requirement(text)
        if item.marker is None or item.marker.evaluate():
            require(item.specifier.contains(metadata.version(item.name), prereleases=True),
                    'Installed dependency differs from the declared collection requirement: ' + text)
    try:
        metadata.distribution('universal-research-library')
    except metadata.PackageNotFoundError:
        pass
    else:
        raise RuntimeError('Source inventory must not use an installed application distribution.')
    installed = sorted(({'name': item.metadata['Name'], 'version': item.version}
                        for item in metadata.distributions()),
                       key=lambda item: (item['name'].casefold(), item['version']))
    require(len(installed) <= 512, 'Unexpectedly large collection dependency inventory.')
    return {'requested': requested, 'installed': installed, 'application_distribution': 'ABSENT'}


COLLECTION_CHILD = r'''
import contextlib
import hashlib
import importlib
import importlib.metadata as metadata
import io
import json
from pathlib import Path
import sys

project, plan_path, report_path = (Path(sys.argv.pop(1)).resolve(strict=True),
                                  Path(sys.argv.pop(1)), Path(sys.argv.pop(1)))
limit = 16 * 1024 * 1024
if plan_path.stat().st_size > limit:
    raise SystemExit('Oversized collection plan')
plan = json.loads(plan_path.read_bytes())
sys.path[:0] = [str(project / 'src'), str(project)]
origins = {}
for name, relative in (('carr_library', 'src/carr_library'), ('bootstrap', 'bootstrap')):
    package = importlib.import_module(name)
    expected = (project / relative).resolve(strict=True)
    if (Path(package.__file__).resolve(strict=True).parent != expected
            or [Path(path).resolve(strict=True) for path in package.__path__] != [expected]):
        raise SystemExit('Unexpected source package origin: ' + name)
    origins[name] = str(expected)
try:
    metadata.distribution('universal-research-library')
except metadata.PackageNotFoundError:
    pass
else:
    raise SystemExit('Installed application metadata is forbidden in source collection')

def checked_modules():
    for relative, expected in plan['module_blobs'].items():
        path = project / relative
        if path.is_symlink() or path.stat().st_size > limit:
            raise RuntimeError('Nonordinary or oversized selected module')
        raw = path.read_bytes()
        actual = hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()
        if actual != expected:
            raise RuntimeError('Selected module bytes differ from the event tree: ' + relative)

checked_modules()
import pytest

class BoundedCapture(io.StringIO):
    def __init__(self):
        super().__init__()
        self.bytes_written = 0
    def write(self, text):
        self.bytes_written += len(text.encode('utf-8', errors='replace'))
        if self.bytes_written > limit:
            raise RuntimeError('Collection console output exceeded its byte bound')
        return super().write(text)

class ObserveCollection:
    def __init__(self):
        self.nodes, self.adverse = [], []
        self.execution_events = 0
        self.finished = False
    def reject(self, reason):
        if len(self.adverse) < 128:
            self.adverse.append(str(reason)[:4096])
    def pytest_collectreport(self, report):
        if report.failed or report.skipped:
            self.reject('Collection failure or skip: ' + str(report.longrepr))
    def pytest_deselected(self, items):
        if items:
            self.reject('Unexpected deselection: ' + str(len(items)))
    def pytest_collection_finish(self, session):
        if not session.config.option.collectonly:
            self.reject('Collection-only option was removed')
        if len(session.items) > 50000:
            raise RuntimeError('Collection item count exceeded its finite bound')
        self.nodes = [item.nodeid for item in session.items]
        if any(not isinstance(node, str) or not node or len(node.encode('utf-8')) > 65536
               for node in self.nodes):
            self.reject('Invalid or oversized collected node identity')
        if len(json.dumps(self.nodes, ensure_ascii=True).encode('ascii')) > limit // 2:
            raise RuntimeError('Collection node identities exceeded their byte bound')
        self.finished = True
    @pytest.hookimpl(tryfirst=True)
    def pytest_runtest_protocol(self, item, nextitem):
        self.execution_events += 1
        self.reject('Test execution was attempted during collection')
        raise RuntimeError('Collection observer refuses test execution')
    def pytest_runtest_logreport(self, report):
        self.execution_events += 1
        self.reject('Test execution report received during collection')

observer = ObserveCollection()
output, errors = BoundedCapture(), BoundedCapture()
exception = None
try:
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
        exit_code = int(pytest.main(plan['pytest_arguments'], plugins=[observer]))
except BaseException as exc:
    exit_code = 1
    exception = type(exc).__name__ + ': ' + str(exc)[:4096]
    observer.reject(exception)
checked_modules()
valid = (exit_code == 0 and observer.finished and bool(observer.nodes)
         and not observer.adverse and observer.execution_events == 0)
streams = {}
for name, stream in (('stdout', output), ('stderr', errors)):
    raw = stream.getvalue().encode('utf-8', errors='replace')
    streams[name] = {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
    if not valid:
        streams[name]['tail'] = raw[-8192:].decode('utf-8', errors='replace')
record = {'status': 'COLLECTION_ONLY' if valid else 'FAIL', 'plan_id': plan['id'],
          'exit_code': exit_code, 'collection_finished': observer.finished,
          'collected': len(observer.nodes), 'nodeids': observer.nodes,
          'adverse': observer.adverse, 'execution_events': observer.execution_events,
          'package_origins': origins, 'streams': streams}
raw = (json.dumps(record, ensure_ascii=True, separators=(',', ':')) + '\n').encode('ascii')
if len(raw) > limit:
    raise SystemExit('Collection report exceeded its byte bound')
with report_path.open('xb') as stream:
    stream.write(raw)
raise SystemExit(0 if valid else 1)
'''


def collect(plan, output, driver):
    plan_path = output / (plan['id'] + '-plan.json')
    report_path = output / (plan['id'] + '-collection.json')
    write_json(plan_path, plan)
    environment = dict(os.environ)
    for key in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH', 'CARR_CI_ALLOW_LOOPBACK'):
        environment.pop(key, None)
    environment.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', PYTHONDONTWRITEBYTECODE='1',
        PYTHONUTF8='1', ORT_DISABLE_TELEMETRY='1', HF_HUB_OFFLINE='1',
        HF_HUB_DISABLE_TELEMETRY='1', HF_HUB_DISABLE_IMPLICIT_TOKEN='1',
        TRANSFORMERS_OFFLINE='1', DO_NOT_TRACK='1', OPENBLAS_NUM_THREADS='1', OMP_NUM_THREADS='1')
    started = time.monotonic()
    returncode = driver._run_test_process(
        [sys.executable, '-I', '-B', '-X', 'utf8', '-c', driver.NETWORK_POLICY + COLLECTION_CHILD,
         'offline', str(PROJECT), str(plan_path), str(report_path)],
        env=environment, cwd=PROJECT, timeout=600)
    require(report_path.is_file() and report_path.stat().st_size <= MAX_BYTES,
            'Missing or oversized collection report: ' + plan['id'])
    result = json.loads(report_path.read_bytes())
    result.update(selector_occurrences=plan['selector_occurrences'],
                  pytest_arguments=plan['pytest_arguments'], module_blobs=plan['module_blobs'],
                  elapsed_seconds=round(time.monotonic() - started, 3))
    require(result['plan_id'] == plan['id'] and result['collected'] == len(result['nodeids']),
            'Collection record does not bind its exact plan.')
    if (returncode != 0 or result['status'] != 'COLLECTION_ONLY'
            or result['execution_events'] != 0 or result['adverse']):
        result['status'] = 'FAIL'
        return result
    require(result['collected'] > 0, 'An explicit collection plan selected no cases.')
    for node in result['nodeids']:
        require(any(node == selector or node.startswith(selector + '::') or node.startswith(selector + '[')
                    for _, selector in plan['selector_occurrences']),
                'A collected item lies outside the explicit selectors: ' + node[:300])
    for _, selector in plan['selector_occurrences']:
        require(any(node == selector or node.startswith(selector + '::') or node.startswith(selector + '[')
                    for node in result['nodeids']),
                'An explicit selector collected no matching item: ' + selector)
    print('COLLECTION_ONLY ' + plan['id'] + ': ' + str(result['collected']) + ' collected', flush=True)
    return result


def nodes_hash(nodes):
    return hashlib.sha256(json.dumps(sorted(nodes), ensure_ascii=True,
                                    separators=(',', ':')).encode('ascii')).hexdigest()


def emit_log_copy(path):
    raw = path.read_bytes()
    compressed = gzip.compress(raw, mtime=0)
    value = base64.b64encode(compressed).decode('ascii')
    require(len(value) <= MAX_LOG_ENVELOPE, 'Compressed collection evidence exceeds its log bound.')
    print('BEGIN_RESONANCE_SOURCE_INVENTORY_GZIP_BASE64', flush=True)
    print(json.dumps({'file': path.name, 'raw_bytes': len(raw),
                      'raw_sha256': hashlib.sha256(raw).hexdigest(),
                      'gzip_bytes': len(compressed),
                      'gzip_sha256': hashlib.sha256(compressed).hexdigest()}, sort_keys=True), flush=True)
    for start in range(0, len(value), 120):
        print(value[start:start + 120])
    print('END_RESONANCE_SOURCE_INVENTORY_GZIP_BASE64', flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    require(sys.platform == 'win32' and sys.implementation.name == 'cpython'
            and sys.version_info[:2] == (3, 11) and struct.calcsize('P') == 8,
            'This observer requires native Windows x64 CPython 3.11.')
    require(sys.flags.isolated and sys.dont_write_bytecode,
            'Invoke the collection observer with -I -B.')
    temporary = Path(os.environ['RUNNER_TEMP']).resolve(strict=True)
    output = args.output.resolve()
    require(output.is_relative_to(temporary) and output != temporary and not output.exists(),
            'Use an absent owned collection directory under RUNNER_TEMP.')
    output.mkdir()
    report = {'schema': 'resonance.final-source-collection/1', 'status': 'FAIL',
              'mode': 'source', 'execution_qualified': False, 'model_execution': 'NOT_RUN',
              'installed_acceptance': 'NOT_RUN', 'workers': WORKERS,
              'child_deadline_seconds': 600, 'child_log_limit_bytes': MAX_BYTES,
              'python': sys.version, 'platform': platform.platform(),
              'sys_platform': sys.platform, 'implementation': sys.implementation.name,
              'python_version': list(sys.version_info[:3]), 'pointer_bits': struct.calcsize('P') * 8,
              'records': [], 'errors': []}
    try:
        before, tree = source_identity()
        report['source'] = before
        report['source_commit'] = before['commit']
        report['source_tree'] = before['tree']
        tool_paths = ['.github/scripts/collect_final_source_inventory.py',
                      '.github/workflows/resonance-source-inventory.yml',
                      '.github/scripts/run_canonical_focused_cohort.py',
                      'carr-library/scripts/installed_bulk_qualification.py',
                      'carr-library/scripts/ci_check.py', 'carr-library/pyproject.toml']
        exact_files(tree, tool_paths)
        focused = load_tool('_inventory_focused', REPO / tool_paths[2])
        bulk = load_tool('_inventory_bulk', REPO / tool_paths[3])
        driver = load_tool('_inventory_ci', REPO / tool_paths[4])
        require(driver.ROOT == PROJECT and driver.SUITE_TIMEOUT_SECONDS == 600
                and driver.PROCESS_LOG_LIMIT_BYTES == MAX_BYTES,
                'The original required-suite process owner or limits changed.')
        modules = list(focused.MODULES)
        require(len(modules) == len(set(modules)) == 69 and len(focused.KNOWN_COUNTS) == 36
                and set(focused.KNOWN_COUNTS) <= set(modules)
                and len(focused.SEVEN_MODULES) == 7 and len(focused.FINAL_REGRESSION_MODULES) == 4,
                'The complete original focused cohort must remain selected.')
        original_arguments = [*bulk.ORIGINAL_OPTIONS, *bulk.BASE_SELECTORS]
        partitions = bulk.partition(original_arguments)
        bulk_occurrences = sorted(partitions['A'] + partitions['B'])
        original = [*bulk.BASE_SELECTORS, *bulk.CONTENTS_SUITES]
        require(bulk_occurrences == list(enumerate([*original, *bulk.FINAL_ADDITIONAL_SUITES]))
                and len(original) == 242 and [s for _, s in partitions['B']] == list(bulk.WORKER_B),
                'Bulk selector occurrence order or the six-module partition changed.')
        junit = [option for option in bulk.ORIGINAL_OPTIONS if option.startswith('--junitxml=')]
        require(len(junit) == 1, 'Expected exactly one original bulk JUnit output option.')
        bulk_options = [option for option in bulk.ORIGINAL_OPTIONS if option not in junit]
        selected = [*modules, *(selector.split('::', 1)[0] for _, selector in bulk_occurrences)]
        for module in selected:
            require(re.fullmatch(r'tests/[A-Za-z0-9_/]+\.py', module)
                    and '..' not in Path(module).parts, 'Invalid selected source module.')
        # A later control rebind must compare all production and pytest inputs,
        # not merely accept caller-supplied counts for matching test filenames.
        configuration_names = {'pyproject.toml', 'pytest.ini', '.pytest.ini',
                               'tox.ini', 'setup.cfg', 'conftest.py'}
        source_inputs = [relative for relative in tree
                         if relative.startswith(('carr-library/src/carr_library/',
                                                 'carr-library/bootstrap/'))
                         or Path(relative).name in configuration_names]
        all_files = exact_files(tree, [*source_inputs, *tool_paths,
                                      *('carr-library/' + module for module in selected)])
        report['files'] = all_files
        report['source_input_blobs'] = {relative: item['blob'] for relative, item in all_files.items()}
        report['source_module_blobs'] = {module: all_files['carr-library/' + module]['blob']
                                         for module in dict.fromkeys(selected)}
        report['dependencies'] = dependencies()
        plans = []
        for index, module in enumerate(modules):
            plans.append({'id': 'focused-' + str(index).zfill(3), 'group': 'focused',
                'selector_occurrences': [[index, module]],
                'pytest_arguments': ['-o', 'addopts=', '-o', 'xfail_strict=true', '--collect-only', module],
                'module_blobs': {module: all_files['carr-library/' + module]['blob']}})
        for name in ('A', 'B'):
            selectors = [selector for _, selector in partitions[name]]
            plans.append({'id': 'bulk-' + name, 'group': 'bulk',
                'selector_occurrences': partitions[name],
                'pytest_arguments': [*bulk_options, '--collect-only', *selectors],
                'module_blobs': {module: all_files['carr-library/' + module]['blob']
                                 for module in dict.fromkeys(selector.split('::', 1)[0] for selector in selectors)}})
        with ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix='collection-only') as executor:
            futures = {executor.submit(collect, plan, output, driver): plan['id'] for plan in plans}
            for future in as_completed(futures):
                try:
                    report['records'].append(future.result())
                except Exception as exc:
                    report['errors'].append({'plan_id': futures[future],
                                             'error': type(exc).__name__ + ': ' + str(exc)[:4096]})
        report['records'].sort(key=lambda row: row['plan_id'])
        require(not report['errors'] and len(report['records']) == 71
                and all(row['status'] == 'COLLECTION_ONLY' for row in report['records']),
                'Every focused module and both complete bulk workers must be observed.')
        by_id = {row['plan_id']: row for row in report['records']}
        by_module = {module: by_id['focused-' + str(index).zfill(3)] for index, module in enumerate(modules)}
        focused_nodes = [node for module in modules for node in by_module[module]['nodeids']]
        require(len(focused_nodes) == len(set(focused_nodes)), 'The focused cohort contains duplicate identities.')
        require(set(focused.EXPECTED_SKIPS) <= set(focused_nodes), 'A historical focused skip identity was lost.')
        seven = [node for module in focused.SEVEN_MODULES for node in by_module[module]['nodeids']]
        final = [node for module in focused.FINAL_REGRESSION_MODULES for node in by_module[module]['nodeids']]
        report['focused'] = {'module_order': modules, 'collected': len(focused_nodes),
            'total': len(focused_nodes),
            'module_counts': {module: by_module[module]['collected'] for module in modules},
            'sorted_node_sha256': nodes_hash(focused_nodes),
            'known_counts': {module: by_module[module]['collected'] for module in focused.KNOWN_COUNTS},
            'historical_known_counts': focused.KNOWN_COUNTS,
            'seven_audio_modules': list(focused.SEVEN_MODULES), 'seven_audio_collected': len(seven),
            'seven_audio_sorted_node_sha256': nodes_hash(seven),
            'seven_audio': {'count': len(seven), 'node_sha256': nodes_hash(seven)},
            'four_final_modules': list(focused.FINAL_REGRESSION_MODULES), 'four_final_collected': len(final),
            'four_final_sorted_node_sha256': nodes_hash(final),
            'final_regression': {'count': len(final), 'node_sha256': nodes_hash(final)},
            'node_ids': focused_nodes,
            'historical_skip_identities_collected': focused.EXPECTED_SKIPS}
        bulk_nodes = [node for name in ('A', 'B') for node in by_id['bulk-' + name]['nodeids']]
        duplicates = {node: count for node, count in Counter(bulk_nodes).items() if count > 1}
        report['bulk'] = {'original_arguments': original_arguments, 'removed_junit_option': junit[0],
            'original_selector_occurrences': len(original), 'selector_occurrences': bulk_occurrences,
            'total_selector_occurrences': len(bulk_occurrences),
            'unique_selectors': len(set(selector for _, selector in bulk_occurrences)),
            'unique_modules': len(set(selector.split('::', 1)[0] for _, selector in bulk_occurrences)),
            'worker_counts': {name: by_id['bulk-' + name]['collected'] for name in ('A', 'B')},
            'collected': len(bulk_nodes), 'total': len(bulk_nodes), 'unique_nodeids': len(set(bulk_nodes)),
            'duplicate_nodeids': duplicates, 'sorted_node_sha256': nodes_hash(bulk_nodes),
            'original_options_preserved_except_junit': True}
        for name in ('A', 'B'):
            row = by_id['bulk-' + name]
            report['bulk'][name] = {'count': row['collected'], 'node_ids': row['nodeids'],
                                    'occurrences': row['selector_occurrences'],
                                    'selectors': [selector for _, selector in row['selector_occurrences']]}
        after, final_tree = source_identity()
        require(before == after and exact_files(final_tree, all_files) == all_files,
                'Source identity changed during collection.')
        report['status'] = 'COLLECTION_ONLY'
    except Exception as exc:
        report['errors'].append({'error': type(exc).__name__ + ': ' + str(exc)[:4096]})
    path = output / 'final-source-inventory.json'
    write_json(path, report)
    files = list(output.iterdir())
    require(len(files) <= 144 and all(p.is_file() and p.stat().st_size <= MAX_BYTES for p in files)
            and sum(p.stat().st_size for p in files) <= MAX_ARTIFACT_BYTES,
            'The collection artifact exceeds its finite file/byte allowance.')
    emit_log_copy(path)
    print(report['status'] + ': execution and installed qualification remain NOT_RUN.', flush=True)
    return 0 if report['status'] == 'COLLECTION_ONLY' else 1


if __name__ == '__main__':
    raise SystemExit(main())
