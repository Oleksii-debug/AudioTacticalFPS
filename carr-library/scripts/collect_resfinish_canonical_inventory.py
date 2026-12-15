"""Collect the exact installed-bulk selectors without executing their tests.

Receipts bind source, actual pytest node IDs and a verified first-party wheel.
COLLECTED_ONLY is inventory evidence, never installed or model qualification.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
import traceback
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
NATIVE_SOURCE_MODULE = 'tests/conversion/test_selected_adapters_native.py'
SOURCE_MODULES = (
    'tests/assistant/test_res09_chunk_separators.py',
    'tests/assistant/test_res09_export_folder_binding.py',
    'tests/audio/test_omnivoice_output_authority.py',
    'tests/audio/test_omnivoice_runtime_union.py',
    'tests/audio/test_res03_receipt_provenance.py',
    NATIVE_SOURCE_MODULE,
    'tests/extract/test_res10_region_inventory.py',
    'tests/ingest/test_res12_catalog_commit_receipt.py',
    'tests/ingest/test_res12_sqlite_commit_death.py',
    'tests/packaging/test_full_bundle_evidence.py',
    'tests/packaging/test_installed_bulk_qualification.py',
    'tests/reader/test_context_admission.py',
    'tests/reader/test_reader_boundaries.py',
    'tests/reader/test_res02_fragment_admission.py',
    'tests/test_res06_studio_defaults.py',
    'tests/test_res10_scan_control_signal.py',
    'tests/ui/test_audio_native_probe_policy.py',
    'tests/ui/test_res01_reference_review_ui.py',
    'tests/ui/test_res11_empty_ranked_guidance.py',
    'tests/ui/test_res13_cancel_feedback.py',
    'tests/ui/test_res13_dynamic_menu_registration.py',
)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git(*arguments):
    return subprocess.check_output(
        ['git', '--no-replace-objects', '-C', str(ROOT.parent), *arguments],
        text=True, timeout=30).strip()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def source_identity(expected):
    require(re.fullmatch('[0-9a-f]{40}', expected) is not None, 'Use an exact source commit.')
    require(git('rev-parse', 'HEAD') == expected, 'The checkout differs from the selected source.')
    git('diff', '--exit-code', 'HEAD', '--')
    return {'source_commit': expected, 'source_tree': git('rev-parse', 'HEAD^{tree}')}


def wheel_inventory(wheel, source):
    verifier = load('canonical_source_wheel', ROOT / 'packaging/source_wheel.py')
    proof = verifier.verify_application_wheel(wheel, ROOT.parent, source)
    with wheel.open('rb') as stream:
        raw = stream.read(verifier.MAX_WHEEL + 1)
    require(len(raw) <= verifier.MAX_WHEEL and hashlib.sha256(raw).hexdigest() == proof['wheel_sha256'],
            'The verified wheel changed before its Python inventory was counted.')
    ci = load('canonical_inventory_ci', ROOT / 'scripts/ci_check.py')
    namespace = {}
    exec(compile(ci.INSTALLED_IDENTITY, str(ROOT / 'scripts/ci_check.py'), 'exec'), namespace)
    members = {}
    with tempfile.TemporaryDirectory(prefix='resfinish-wheel-inventory-') as temporary:
        target = Path(temporary)
        with ZipFile(io.BytesIO(raw)) as archive:
            for name in archive.namelist():
                if name.endswith('.py') and name.startswith(('carr_library/', 'bootstrap/')):
                    payload = archive.read(name)
                    path = target / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(payload)
                    members[name] = hashlib.sha256(payload).hexdigest()
        count = namespace['verify_packaged_python'](ROOT, {
            name: target / name for name in ('carr_library', 'bootstrap')})
    require(type(count) is int and count > 0 and count == len(members),
            'The exact first-party Python inventory is empty or inconsistent.')
    return {**proof, 'python_files': count, 'python_members_sha256': members,
            'installation': 'NOT_RUN'}


class CollectionLedger:
    def __init__(self):
        self.nodeids = []
        self.adverse = []
        self.deselected = []
        self.executed_reports = 0

    def pytest_collection_finish(self, session):
        self.nodeids = [item.nodeid for item in session.items]

    def pytest_collectreport(self, report):
        if report.failed or report.skipped:
            self.adverse.append({'nodeid': report.nodeid, 'outcome': report.outcome,
                                 'reason': str(report.longrepr)})

    def pytest_deselected(self, items):
        self.deselected.extend(item.nodeid for item in items)

    def pytest_runtest_logreport(self, report):
        self.executed_reports += 1

    def pytest_keyboard_interrupt(self, excinfo):
        self.adverse.append({'outcome': 'interrupted', 'reason': str(excinfo.value)})

    def pytest_internalerror(self, excrepr, excinfo):
        self.adverse.append({'outcome': 'internal_error', 'reason': str(excrepr)})


def selected_by(selector, nodeid):
    return nodeid == selector or nodeid.startswith(selector + '::') or nodeid.startswith(selector + '[')


def collect(cohort, receipt):
    controller = load('canonical_inventory_controller', ROOT / 'scripts/installed_bulk_qualification.py')
    plans = controller.partition([*controller.ORIGINAL_OPTIONS, *controller.BASE_SELECTORS])
    occurrences = plans[cohort]
    selectors = [selector for _, selector in occurrences]
    all_selectors = [selector for _, selector in sorted(plans['A'] + plans['B'])]
    require(len(all_selectors) == 243, 'The complete selector union changed.')
    repeated = {name: count for name, count in Counter(all_selectors).items() if count > 1}
    require(len(repeated) == 2 and set(repeated.values()) == {2},
            'The two retained original selector repetitions changed.')
    receipt.update(cohort=cohort, selector_occurrences=[list(row) for row in occurrences],
                   full_selector_sha256=hashlib.sha256(('\n'.join(all_selectors) + '\n').encode()).hexdigest(),
                   retained_selector_repetitions=repeated)
    for key in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH', 'PYTHONHOME'):
        os.environ.pop(key, None)
    os.environ['PYTEST_DISABLE_PLUGIN_AUTOLOAD'] = '1'
    sys.path[:0] = [str(ROOT / 'src'), str(ROOT)]
    import bootstrap
    import carr_library
    import pytest
    require(pytest.__version__ == '9.0.2', 'Use the retained exact pytest collection semantics.')
    origins = {name: str(Path(module.__file__).resolve())
               for name, module in (('carr_library', carr_library), ('bootstrap', bootstrap))}
    require(Path(origins['carr_library']) == ROOT / 'src/carr_library/__init__.py'
            and Path(origins['bootstrap']) == ROOT / 'bootstrap/__init__.py',
            'The collector imported a different application source.')
    # Keep every original policy and selector occurrence. Only omit the runtime
    # JUnit destination, and add collect-only; pytest's ordinary file-argument
    # deduplication remains unchanged, with both repetitions retained above.
    options = [value for value in controller.ORIGINAL_OPTIONS if not value.startswith('--junitxml=')]
    arguments = [*options, '--collect-only', '-q', *selectors]
    ledger = CollectionLedger()
    status = int(pytest.main(arguments, plugins=[ledger]))
    receipt.update(pytest_version=pytest.__version__, pytest_exit=status, pytest_arguments=arguments,
                   application_origins=origins, nodeids=ledger.nodeids, collection_adverse=ledger.adverse,
                   deselected=ledger.deselected, executed_reports=ledger.executed_reports,
                   collected_cases=len(ledger.nodeids))
    require(status == 0 and ledger.nodeids and not ledger.adverse and not ledger.deselected
            and ledger.executed_reports == 0, 'Collection was incomplete or executed tests.')
    require(len(set(ledger.nodeids)) == len(ledger.nodeids), 'Collected node IDs are not unique.')
    coverage = [{'index': index, 'selector': selector,
                 'collected_cases': sum(selected_by(selector, nodeid) for nodeid in ledger.nodeids)}
                for index, selector in occurrences]
    receipt['selector_coverage'] = coverage
    require(all(row['collected_cases'] > 0 for row in coverage), 'A selected occurrence collected no cases.')
    require(all(any(selected_by(selector, nodeid) for selector in selectors) for nodeid in ledger.nodeids),
            'Collection expanded beyond its exact selector cohort.')
    receipt['nodeids_sha256'] = hashlib.sha256(('\n'.join(ledger.nodeids) + '\n').encode()).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--wheel', type=Path, required=True)
    parser.add_argument('--cohort', choices=('A', 'B'), required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    require(Path.cwd().resolve() == ROOT, 'Run the collector from the exact source project.')
    require(not args.output.exists(), 'Refusing to overwrite an existing collection receipt.')
    receipt = {'schema': 'resonance-canonical-carry-collection/1', 'status': 'REFUSED',
               'platform': sys.platform, 'platform_description': platform.platform(), 'python': sys.version,
               'test_execution': 'NOT_RUN', 'installed_qualification': 'NOT_CLAIMED',
               'model_inference': 'NOT_RUN', 'full_installer': 'NOT_RUN'}
    status = 2
    try:
        receipt.update(source_identity(args.source_commit))
        receipt['wheel'] = wheel_inventory(args.wheel.resolve(strict=True), args.source_commit)
        collect(args.cohort, receipt)
        require(source_identity(args.source_commit)['source_tree'] == receipt['source_tree'],
                'The selected source changed during collection.')
        receipt['status'] = 'COLLECTED_ONLY'
        status = 0
    except BaseException as exc:
        receipt['error'] = ''.join(traceback.format_exception(exc))
        print(receipt['error'], file=sys.stderr, flush=True)
    finally:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open('x', encoding='utf-8') as stream:
            json.dump(receipt, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
    print(json.dumps({key: receipt[key] for key in ('status', 'platform', 'source_commit', 'collected_cases')
                      if key in receipt}), flush=True)
    return status


if __name__ == '__main__':
    raise SystemExit(main())
