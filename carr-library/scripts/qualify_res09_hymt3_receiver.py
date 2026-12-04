"""Exact source-first Hy-MT3 qualification; native selection remains separately gated.

Only the explicit Windows native phase may acquire fixed public inputs. Every
source phase uses complete unittest modules and the existing owned-family helper.
"""
from __future__ import annotations

import argparse
import ast
import base64
from datetime import datetime, timezone
import hashlib
import importlib
import importlib.metadata as metadata
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import re
import struct
import sys
from time import monotonic
import unittest

CONTROL = Path(__file__).resolve().parents[2]
MANIFEST = CONTROL / 'carr-library/tests/res09_hymt3_prospective_cases.json'
PRODUCT = '75d4627b800cc0f7119f0f2502f70cd2b807fa20'
PRODUCT_TREE = 'cd689bd2e97574d2799fb43bac8a802de7345eaf'
SOURCE_TREE = '832bfac916a5b0eb40007cdb0031b9f9670eab10'
BOOTSTRAP_TREE = 'f0122ae5349f55ccf39137ca85961e230bfc2212'
CI_BLOB = '426cb9191f1a84710b2c0a5d4ddcad3766617e61'
MAX_FILE = 4 * 1024**2
MAX_LOG = 4 * 1024**2
GROUPS = ('oracles', 'common', 'loopback')
COUNTS = {'oracles': 10, 'common': 73, 'loopback': 11}
CONTROL_TEST = 'carr-library/tests/packaging/test_hymt3_receiver.py'
CONTROL_SCRIPT = 'carr-library/scripts/qualify_res09_hymt3_receiver.py'


RECIPE_ID = 'hymt3-readme-hf-dual-eos-absent-eom-v1'
BASELINE_RECIPE = RECIPE_ID


def expected_recipe():
    return {'id': RECIPE_ID,
        'label': 'Hy3 README sampling + HF dual-EOS via absent-EOM mapping',
        'sampling': {'temperature': 0.7, 'seed': 42, 'top_k': 20, 'top_p': 0.6,
            'min_p': 0.0, 'repeat_penalty': 1.05, 'presence_penalty': 0.0,
            'frequency_penalty': 0.0, 'repeat_last_n': 2048},
        'default_recipe': BASELINE_RECIPE,
        'baseline_source_lock_sha256': '286a5de22bcf37ab47efccd59a637035f36d4bdb18e1b21b8b97f3458ce5f135',
        'input': {'path': 'carr-library/packaging/hymt3-qualification/evaluation-recipes.json',
            'bytes': 769, 'sha256': '478e6e23fcdd996c607e9f48e1fbeb57da32a9964037541708936e9005da227f'},
        'quality_acceptance': 'NOT_ACCEPTED'}


def require(value, message):
    if not value:
        raise AssertionError(message)


def retain(first, later, label):
    if first is None:
        return later
    if first is not later:
        try:
            first.add_note(label + ': ' + type(later).__name__ + ': ' + str(later)[:2048])
        except BaseException:
            pass
    return first


def error_record(error):
    try:
        message = str(error)[:4096]
    except BaseException as later:
        retain(error, later, 'Original error formatting')
        message = 'Original message unavailable'
    notes = getattr(error, '__notes__', ())
    return {'type': type(error).__name__, 'message': message,
            'notes': [note[:4096] for note in notes if type(note) is str][:32]
                     if isinstance(notes, (list, tuple)) else []}


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def gitblob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def read(path, maximum=MAX_FILE):
    before = path.stat()
    require(path.is_file() and not path.is_symlink() and before.st_nlink == 1
            and not getattr(before, 'st_file_attributes', 0) & 0x400
            and before.st_size <= maximum, 'Source evidence must be one bounded plain file.')
    stream, primary, raw = None, None, None
    try:
        stream = path.open('rb')
        raw = stream.read(maximum + 1)
        require(len(raw) == before.st_size and len(raw) <= maximum,
                'The original bounded file changed while read.')
        after = path.stat()
        require((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
                (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
                'The original bounded file identity changed.')
    except BaseException as error:
        primary = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                primary = retain(primary, error, 'Original reader close')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return raw


def file_row(path, maximum=MAX_FILE):
    raw = read(path, maximum)
    return raw, {'bytes': len(raw), 'sha256': digest(raw)}


def save(path, value):
    raw = json.dumps(value, ensure_ascii=True, indent=2, allow_nan=False).encode('utf-8') + b'\n'
    stream, primary = None, None
    try:
        stream = path.open('xb')
        require(stream.write(raw) == len(raw), 'Incomplete original receiver evidence write.')
        stream.flush()
    except BaseException as error:
        primary = error
    finally:
        if stream is not None:
            try:
                stream.close()
            except BaseException as error:
                primary = retain(primary, error, 'Original evidence writer close')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def inventory():
    raw, observed = file_row(MANIFEST, 128 * 1024)
    value = json.loads(raw)
    require(value.get('schema') == 'res09-hymt3-prospective-source/1', 'Wrong source manifest.')
    expected = {'commit': PRODUCT, 'tree': PRODUCT_TREE, 'source_tree': SOURCE_TREE,
                'bootstrap_tree': BOOTSTRAP_TREE, 'ci_check_blob': CI_BLOB}
    require(value.get('product') == expected, 'The immutable prospective source changed.')
    require(value.get('counts') == {'oracles': 10, 'common': 73, 'loopback': 11,
                'product_methods': 84, 'all_methods': 94, 'product_modules': 5,
                'controller_modules': 1, 'linux': 94, 'windows': 94},
            'The complete source counts changed.')
    require(value.get('evaluation_recipe') == expected_recipe(),
            'The explicit Hy3 README sampling/absent-EOM recipe changed.')
    groups, modules = value.get('groups'), value.get('modules')
    require(type(groups) is dict and set(groups) == set(GROUPS)
            and type(modules) is dict, 'The source groups are incomplete.')
    expected_groups = {
        'oracles': [CONTROL_TEST],
        'common': ['carr-library/tests/packaging/test_res09_hymt3_protocol.py',
                   'carr-library/tests/test_res09_hymt3_model.py',
                   'carr-library/tests/packaging/test_res09_hymt3_source_qualification.py',
                   'carr-library/tests/packaging/test_res09_hymt3_recipes.py'],
        'loopback': ['carr-library/tests/loopback/test_hymt3_native_protocol.py']}
    require(groups == expected_groups and set(modules) == set(sum(groups.values(), [])),
            'A complete source module was removed, duplicated or replaced.')
    for group, paths in groups.items():
        count = 0
        for path in paths:
            row = modules[path]
            require(type(row) is dict and set(row) == {'checkout', 'ids'}
                    and row['checkout'] == ('control' if group == 'oracles' else 'product')
                    and type(row['ids']) is list and row['ids'] == sorted(set(row['ids']))
                    and all(type(node) is str and re.fullmatch(
                        r'[A-Za-z][A-Za-z0-9_]*\.test_[a-z0-9_]+', node) for node in row['ids']),
                    'The exact whole-module method list changed shape.')
            count += len(row['ids'])
        require(count == COUNTS[group], 'The exact source group count changed.')
    files = value.get('product_files')
    require(type(files) is dict and len(files) == 37
            and all(type(path) is str and path.startswith('carr-library/')
                    and type(blob) is str and re.fullmatch('[0-9a-f]{40}', blob)
                    for path, blob in files.items()),
            'The compiled product/dependency source inventory is incomplete.')
    require(value.get('compiled_product') == [path for path in files if path.endswith('.py')]
            and value.get('compiled_control') == [CONTROL_SCRIPT, CONTROL_TEST],
            'The complete compile inventory changed.')
    require(value.get('runtime') == {'python': '3.11.18', 'bits': 64,
                'dependency': 'filelock==3.29.0', 'per_module_seconds': 600,
                'network_policy_blob': CI_BLOB},
            'The isolated source runtime or ownership budget changed.')
    return value, observed


def complete_methods(raw):
    value = ast.parse(raw)
    ids = []
    for item in value.body:
        if isinstance(item, ast.ClassDef):
            for method in item.body:
                if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)) and method.name.startswith('test_'):
                    ids.append(item.name + '.' + method.name)
    return sorted(ids)


def compile_inputs(product, manifest):
    observed = {}
    for relative, expected in manifest['product_files'].items():
        path = product / relative
        raw = read(path)
        require(gitblob(raw) == expected, 'A selected product input changed: ' + relative)
        observed['product/' + relative] = {'bytes': len(raw), 'sha256': digest(raw), 'blob': expected}
        if relative.endswith('.py'):
            compile(raw, str(path), 'exec')
    for relative in manifest['compiled_control']:
        path = CONTROL / relative
        raw = read(path)
        compile(raw, str(path), 'exec')
        observed['control/' + relative] = {'bytes': len(raw), 'sha256': digest(raw), 'blob': gitblob(raw)}
    for relative, row in manifest['modules'].items():
        root = CONTROL if row['checkout'] == 'control' else product
        require(complete_methods(read(root / relative)) == row['ids'],
                'The complete source method declarations differ from the exact manifest.')
    return observed


def module_from_file(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    require(spec is not None and spec.loader is not None, 'Cannot load the exact source module.')
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def load_owner(product, manifest):
    # Compilation and exact input blobs are checked before any selected code import.
    compile_inputs(product, manifest)
    scripts = product / 'carr-library/scripts'
    for name in ('res09_hymt3_assets', 'res09_hymt3_protocol', 'res09_hymt3_gguf', 'res09_hymt3_model'):
        existing = sys.modules.get(name)
        if existing is not None:
            require(Path(existing.__file__).resolve(strict=True) == scripts / (name + '.py'),
                    'A qualification helper was imported from another checkout.')
    sys.path.insert(0, str(scripts))
    owner = module_from_file('_hymt3_selected_owner', scripts / 'qualify_res09_hymt3_source.py')
    require(Path(owner.__file__).resolve(strict=True) == scripts / 'qualify_res09_hymt3_source.py',
            'The owner did not come from the immutable prospective source.')
    return owner


def identity(product, control_commit, manifest, owner):
    require(re.fullmatch('[0-9a-f]{40}', control_commit)
            and owner.git(CONTROL, 'rev-parse', 'HEAD') == control_commit,
            'The receiver checkout differs from its actual immutable selection.')
    root, observed = owner.admitted_source(product, PRODUCT)
    require(root == product and observed['tree'] == PRODUCT_TREE,
            'The prospective product tree differs from its reviewed identity.')
    require(not owner.git(CONTROL, 'status', '--porcelain=v1', '--untracked-files=all',
            '--ignored=matching', '--', 'carr-library', '.github/workflows'),
            'Control source contains changed, extra or ignored files.')
    compiled = compile_inputs(product, manifest)
    for relative in manifest['compiled_control']:
        require(owner.git(CONTROL, 'rev-parse', 'HEAD:' + relative) ==
                compiled['control/' + relative]['blob'], 'Loaded control bytes differ from Git.')
    require(owner.git(CONTROL, 'rev-parse', 'HEAD:carr-library/tests/res09_hymt3_prospective_cases.json')
            == gitblob(read(MANIFEST)), 'The source case manifest differs from Git.')
    return {'product': observed, 'control_commit': control_commit,
            'control_tree': owner.git(CONTROL, 'rev-parse', 'HEAD^{tree}'),
            'compiled_inputs': compiled}


def runtime(product, owner, *, first=True):
    require(sys.implementation.name == 'cpython' and sys.version_info[:3] == (3, 11, 18)
            and struct.calcsize('P') == 8 and sys.prefix != sys.base_prefix
            and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            'Use exact isolated CPython3.11.18 x64 venv with -I -B -X utf8.')
    distributions = sorted(({'name': row.metadata['Name'], 'version': row.version}
                           for row in metadata.distributions()), key=lambda row: row['name'].casefold())
    names = {row['name'].casefold().replace('_', '-') for row in distributions}
    require(names <= {'filelock', 'pip', 'setuptools'} and metadata.version('filelock') == '3.29.0',
            'Only the exact required filelock wheel and venv packaging tools are admitted.')
    for name in ('universal-research-library', 'carr-library'):
        require(not list(metadata.distributions(name=name)), 'The application must remain uninstalled.')
    if first:
        for family in ('carr_library', 'bootstrap'):
            require(not any(name == family or name.startswith(family + '.') for name in sys.modules)
                    and importlib.util.find_spec(family) is None,
                    'An ambient application package preceded actual source admission.')
    owner.load_setup(product)
    import filelock
    require(Path(filelock.__file__).resolve(strict=True).is_relative_to(Path(sys.prefix).resolve(strict=True)),
            'The required dependency came from outside the isolated environment.')
    return {'python': sys.version, 'executable': str(Path(sys.executable).absolute()),
            'prefix': sys.prefix, 'base_prefix': sys.base_prefix,
            'application_distribution': 'ABSENT', 'dependencies': distributions,
            'filelock_origin': str(Path(filelock.__file__).resolve(strict=True)),
            'source_origins': owner.loaded_origins(product)}


def node_id(test):
    return '.'.join(test.id().split('.')[-2:])


class ExactResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.started, self.events = [], {}

    def startTest(self, test):
        key = node_id(test)
        self.started.append(key)
        self.events.setdefault(key, [])
        super().startTest(test)

    def _record(self, test, status):
        self.events.setdefault(node_id(test), []).append(status)

    def addSuccess(self, test):
        self._record(test, 'PASS')
        super().addSuccess(test)

    def addFailure(self, test, error):
        self._record(test, 'FAIL')
        super().addFailure(test, error)

    def addError(self, test, error):
        self._record(test, 'ERROR')
        super().addError(test, error)

    def addSkip(self, test, reason):
        self._record(test, 'SKIP')
        super().addSkip(test, reason)

    def addExpectedFailure(self, test, error):
        self._record(test, 'XFAIL')
        super().addExpectedFailure(test, error)

    def addUnexpectedSuccess(self, test):
        self._record(test, 'XPASS')
        super().addUnexpectedSuccess(test)

    def addSubTest(self, test, subtest, error):
        if error is not None:
            self._record(test, 'SUBTEST_FAIL')
        super().addSubTest(test, subtest, error)


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def execute_module(path, expected, *, stream=None):
    # Called for an admitted full file by the child; inert oracles exercise this
    # same function against ordinary finite temporary unittest modules.
    raw = read(path)
    compile(raw, str(path), 'exec')
    module = module_from_file('_hymt3_required_suite', path)
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromModule(module)
    selected = [node_id(test) for test in flatten(suite)]
    require(not loader.errors and selected == expected
            and suite.countTestCases() == len(expected),
            'The actual whole-module collection differs from its required method IDs.')
    began = monotonic()
    result = unittest.TextTestRunner(stream=sys.stderr if stream is None else stream,
                                    verbosity=2, resultclass=ExactResult).run(suite)
    rows = [{'id': key, 'status': 'PASS' if result.events.get(key) == ['PASS'] else 'FAIL',
             'events': result.events.get(key, [])} for key in result.started]
    return {'selected_ids': selected, 'nodes': rows, 'tests_run': result.testsRun,
            'failures': len(result.failures), 'errors': len(result.errors), 'skips': len(result.skipped),
            'expected_failures': len(result.expectedFailures), 'unexpected_successes': len(result.unexpectedSuccesses),
            'seconds': monotonic() - began}


def verify_result(value, expected):
    require(type(value) is dict and value.get('selected_ids') == expected
            and value.get('tests_run') == len(expected)
            and all(type(value.get(key)) is int and value[key] == 0 for key in
                    ('failures', 'errors', 'skips', 'expected_failures', 'unexpected_successes'))
            and type(value.get('seconds')) in (int, float) and math.isfinite(value['seconds'])
            and value['seconds'] >= 0, 'A required full source module failed, skipped or changed inventory.')
    rows = value.get('nodes')
    require(type(rows) is list and [row.get('id') for row in rows] == expected
            and all(row == {'id': key, 'status': 'PASS', 'events': ['PASS']}
                    for row, key in zip(rows, expected, strict=True)),
            'Every original method needs one genuine pass, without replacement or omission.')
    return rows


def source_child(product, manifest, group, relative, owner, report):
    require(group in GROUPS and relative in manifest['groups'][group], 'An undeclared source child was selected.')
    report['runtime_before'] = runtime(product, owner)
    ci = module_from_file('_hymt3_network_policy', product / 'carr-library/scripts/ci_check.py')
    require(ci.SUITE_TIMEOUT_SECONDS == 600, 'The existing source owner budget changed.')
    mode = 'numeric-loopback' if group == 'loopback' else 'offline'
    sys.argv.insert(1, mode)
    # Exact existing current-product audit hook; no foreign hosts in source tests.
    exec(compile(ci.NETWORK_POLICY, str(product / 'carr-library/scripts/ci_check.py') + ':NETWORK_POLICY', 'exec'),
         {'__name__': '_hymt3_required_network'})
    selected = CONTROL if group == 'oracles' else product
    report['network_scope'] = mode
    report['module'] = relative
    report['result'] = execute_module(selected / relative, manifest['modules'][relative]['ids'])
    verify_result(report['result'], manifest['modules'][relative]['ids'])
    report['runtime_after'] = runtime(product, owner, first=False)
    require(report['runtime_after']['dependencies'] == report['runtime_before']['dependencies'],
            'The isolated dependency inventory changed during a source module.')
    report['status'] = 'PASS'


def check_child(folder, relative, group, manifest, expected_identity):
    record_path = folder / 'child.json'
    record_raw = read(record_path)
    row = json.loads(record_raw)
    expected = manifest['modules'][relative]['ids']
    require(row.get('schema') == 'res09-hymt3-receiver/1' and row.get('phase') == 'child'
            and row.get('status') == 'PASS' and row.get('module') == relative
            and row.get('identity_before') == expected_identity
            and row.get('identity_after') == expected_identity
            and row.get('network_scope') == ('numeric-loopback' if group == 'loopback' else 'offline'),
            'The actual source child lacks unchanged-source completion.')
    nodes = verify_result(row.get('result'), expected)
    process = json.loads(read(folder / 'required.process.json'))
    require(process.get('status') == 'PASS' and type(process.get('returncode')) is int
            and process['returncode'] == 0 and type(process.get('pid')) is int and process['pid'] > 0
            and process.get('owned_family_settled') is True,
            'A source family did not pass and positively settle.')
    logs = {}
    for kind in ('stdout', 'stderr'):
        raw, observed = file_row(folder / ('required.' + kind + '.log'), MAX_LOG)
        require(process.get(kind) == observed, 'An original source log changed after settlement.')
        logs[kind] = observed
    return {'module': relative, 'passed': len(nodes), 'nodes': nodes,
            'receipt': {'bytes': len(record_raw), 'sha256': digest(record_raw)},
            'logs': logs, 'process_sha256': digest(read(folder / 'required.process.json')),
            'seconds': row['result']['seconds']}


def emit_original(path, label, maximum=MAX_LOG, *, expected=None):
    raw, observed = file_row(path, maximum)
    require(expected is None or observed == expected, 'The pinned original evidence changed before framing.')
    print('HYMT3_SOURCE_ORIGINAL ' + json.dumps({'kind': 'begin', 'path': label, **observed},
          ensure_ascii=True), flush=True)
    for index, offset in enumerate(range(0, len(raw), 6144)):
        print('HYMT3_SOURCE_ORIGINAL ' + json.dumps({'kind': 'data', 'path': label, 'index': index,
              'base64': base64.b64encode(raw[offset:offset + 6144]).decode('ascii')},
              ensure_ascii=True), flush=True)
    print('HYMT3_SOURCE_ORIGINAL ' + json.dumps({'kind': 'end', 'path': label, **observed},
          ensure_ascii=True), flush=True)


def run_group(product, evidence, control_commit, group, manifest, owner, report):
    report['module_results'] = []
    primary = None
    for index, relative in enumerate(manifest['groups'][group]):
        folder = evidence / (group + '-' + str(index).zfill(2))
        failure = None
        argv = [str(owner.source_client_python()), '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
                '--phase', 'child', '--group', group, '--module', relative,
                '--product', str(product), '--control-commit', control_commit, '--evidence', str(folder)]
        try:
            folder.mkdir(mode=0o700)
            owner.run_command(argv, folder, 'required', 600, env=owner.environment(folder))
            report['module_results'].append(check_child(folder, relative, group, manifest, report['identity_before']))
        except BaseException as error:
            failure = error
        finally:
            for name in ('required.stdout.log', 'required.stderr.log', 'required.process.json', 'child.json'):
                try:
                    path = folder / name
                    if path.exists():
                        emit_original(path, folder.name + '/' + name)
                except BaseException as error:
                    failure = retain(failure, error, 'Original source child evidence')
        if failure is not None:
            primary = retain(primary, failure, 'Another complete source module')
            if not isinstance(failure, Exception):
                break
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    require(sum(row['passed'] for row in report['module_results']) == COUNTS[group],
            'The complete source group did not run every method.')
    report.update(status='PASS', passed=COUNTS[group], failed=0, skipped=0)


def finalize(evidence, manifest, report):
    records, modules = {}, []
    for phase in ('identity', *GROUPS):
        row = json.loads(read(evidence / (phase + '.json')))
        require(row.get('schema') == 'res09-hymt3-receiver/1' and row.get('phase') == phase
                and row.get('status') == 'PASS'
                and row.get('identity_before') == report['identity_before']
                and row.get('identity_after') == report['identity_before'],
                'A required complete unchanged-source phase did not pass.')
        records[phase] = 'PASS'
        if phase == 'identity':
            continue
        checked = [check_child(evidence / (phase + '-' + str(index).zfill(2)), relative,
                               phase, manifest, report['identity_before'])
                   for index, relative in enumerate(manifest['groups'][phase])]
        require(row.get('module_results') == checked and row.get('passed') == COUNTS[phase],
                'A retained phase differs from its original whole-module receipts and logs.')
        modules.extend(checked)
    require(len(modules) == 6 and sum(row['passed'] for row in modules) == 94,
            'All84 complete Hy3 product and10 receiver contracts are mandatory.')
    report.update(status='PASS', phases=records, module_results=modules,
                  totals={'modules': 6, 'passed': 94, 'failed': 0, 'skipped': 0,
                          'product_methods': 84, 'controller_methods': 10})


def expected_native_source():
    return dict(commit=PRODUCT, tree=PRODUCT_TREE, clean=True,
        application_installed=False, application_source_tree=SOURCE_TREE,
        base_product='75ffb29717a42551e1d248a17be595ac572446fc')


def native_contract(qualification, provenance, files, probe, lock, metadata_raw, snapshots, *, model):
    expected_source = expected_native_source()
    recipe = expected_recipe()
    require(qualification.get('schema') == 'res09-hymt3-source-qualification/1'
            and qualification.get('status') == 'SOURCE_NATIVE_PROTOCOL_PASS'
            and qualification.get('native_protocol') == 'PASS'
            and qualification.get('quality_acceptance') == 'NOT_ACCEPTED'
            and qualification.get('linguistic_quality') == 'NOT_REVIEWED'
            and qualification.get('source') == expected_source
            and qualification.get('model') == lock['model']
            and lock['sampling'] == recipe['sampling']
            and qualification.get('sampling') == recipe['sampling']
            and qualification.get('evaluation_recipe') == recipe
            and qualification.get('prompt') == lock['prompt']
            and qualification.get('retained_inputs_reverified_after_family_settlement') is True,
            'The actual native result lacks exact source/model/protocol/settlement admission.')
    require(qualification.get('original_pair_frames') == dict(frozen64=64, previous16=16, fresh16=16)
            and (qualification.get('frozen_cases'), qualification.get('previous_cases'),
                 qualification.get('fresh_cases')) == (64, 16, 16),
            'The actual unchanged historical 96-case inventory is incomplete.')
    for key in ('server_process', 'probe_process'):
        process = qualification.get(key, {})
        require(type(process.get('pid')) is int and process['pid'] > 0
                and process.get('owned_family_settled') is True,
                'A native/probe owner did not positively settle.')
    require(qualification['probe_process'].get('status') == 'PASS'
            and type(qualification['probe_process'].get('returncode')) is int
            and qualification['probe_process']['returncode'] == 0,
            'The actual protocol child failed.')
    require(files.get('evaluation-recipe-input.json') == {
                key: recipe['input'][key] for key in ('bytes', 'sha256')},
            'The exact original recipe input is absent or changed.')
    require(provenance == dict(qualification=qualification, files=files),
            'Original files differ from the actual emitted provenance.')
    expected = {(direction, prefix + str(i).zfill(3))
                for direction in ('en-uk', 'uk-en')
                for prefix, count in (('Q', 32), ('H', 8), ('T', 8))
                for i in range(1, count + 1)}
    rows = probe.get('cases', [])
    require(probe.get('status') == 'NATIVE_PROTOCOL_PASS' and probe.get('source_commit') == PRODUCT
            and probe.get('evaluation_recipe') == recipe
            and probe.get('quality_acceptance') == 'NOT_ACCEPTED'
            and len(rows) == 96 and len({(r.get('direction'), r.get('id')) for r in rows}) == 96
            and {(r.get('direction'), r.get('id')) for r in rows} == expected,
            'The retained original 96 directional outputs changed inventory.')
    for row in rows:
        require(row.get('recipe_id') == RECIPE_ID
                and row.get('requested_sampling') == recipe['sampling']
                and type(row.get('observed_sampling')) is dict
                and set(row['observed_sampling']) == set(recipe['sampling'])
                and all(type(row['observed_sampling'][key]) in (int, float)
                        and math.isfinite(row['observed_sampling'][key])
                        and row['observed_sampling'][key] in (value, struct.unpack('<f', struct.pack('<f', value))[0])
                        for key, value in recipe['sampling'].items())
                and all(type(row['observed_sampling'][key]) is int
                        for key in ('seed', 'top_k', 'repeat_last_n')),
                'An original result lost the exact selected/observed Hy3 recipe.')
        require(row.get('response_admitted') is True
                and type(row.get('source')) is str and type(row.get('derivative')) is str
                and row.get('source_sha256') == digest(row['source'].encode('utf-8'))
                and row.get('derivative_sha256') == digest(row['derivative'].encode('utf-8'))
                and row.get('quality_acceptance') == 'NOT_ACCEPTED',
                'An original output is missing, changed or falsely qualified.')
    # Post-settlement re-admission of the exact original metadata file. The
    # live owner already inspected its authenticated retained model stream;
    # this receiver cannot use caller JSON to authorize or start a runtime.
    require(type(metadata_raw) is bytes and 0 < len(metadata_raw) <= MAX_FILE,
            'The complete original model observation is required.')
    metadata_row = {'bytes': len(metadata_raw), 'sha256': digest(metadata_raw)}
    require(qualification.get('gguf_metadata') == metadata_row
            and files.get('metadata/gguf.json') == metadata_row,
            'The original full-vocabulary observation is detached from closed provenance.')
    observation = json.loads(metadata_raw)
    expected_plan = model.effective_tokens(observation)
    token_plan = qualification.get('effective_native_token_plan')
    require(model.same(token_plan, expected_plan),
            'The original full-scan absent-EOM plan or preserved native roles changed.')
    expected_paths = {f'readiness/{stem}.{kind}.log'
                      for stem in ('loaded-tokens', 'loaded-tokens-after')
                      for kind in ('stderr', 'stdout')}
    require(type(snapshots) is dict and set(snapshots) == expected_paths,
            'Both complete original loaded-token snapshots are mandatory.')
    for stem, observed in (
            ('loaded-tokens', qualification.get('server', {}).get('effective_loaded_tokens')),
            ('loaded-tokens-after', qualification.get('effective_loaded_tokens_after_settlement'))):
        raw, rows = {}, {}
        for kind in ('stderr', 'stdout'):
            path = f'readiness/{stem}.{kind}.log'
            original = snapshots[path]
            require(type(original) is bytes and len(original) <= MAX_LOG,
                    'An original native snapshot exceeds its unchanged byte allowance.')
            raw[kind] = original
            rows[kind] = {'bytes': len(original), 'sha256': digest(original)}
            require(files.get(path) == rows[kind],
                    'A raw native snapshot differs from the closed original inventory.')
        checked = model.loaded_tokens(raw['stderr'] + b'\n' + raw['stdout'], expected_plan)
        expected_loaded = dict(checked,
            snapshot_files=[stem + '.stderr.log', stem + '.stdout.log'],
            combined_snapshot_separator='one LF between original stderr and stdout',
            stderr=rows['stderr'], stdout=rows['stdout'])
        require(model.same(observed, expected_loaded),
                'Actual raw print_info must match before requests and after settlement.')
    require(qualification.get('runtime') == {'release': lock['runtime']['release'],
                'source_commit': lock['runtime']['revision'],
                'archive': lock['runtime']['archive'], 'files': lock['runtime']['files']}
            and qualification.get('original_metadata_and_notices') == lock['originals']
            and qualification.get('accepted_metadata_proof') == lock['inspection']
            and qualification.get('accepted_inert_header_proof') == lock['inert_header']
            and qualification.get('explicit_termination_recipe') == lock['termination']
            and qualification.get('installed_runtime') == 'NOT_RUN'
            and qualification.get('provider_registration') == 'NOT_RUN',
            'The actual runtime archive/member/metadata provenance changed.')


def retain_native_originals(owner, evidence, destination, argv, expected_process, lock, report):
    """Only a settled exact owner can hand closed originals to parent stdout."""
    process_path = evidence / 'native-command.process.json'
    process_raw, process_row = file_row(process_path)
    process = owner.models.decode(process_raw)
    require(type(expected_process) is dict and process == expected_process
            and type(process) is dict and process.get('command') == argv
            and type(process.get('pid')) is int and process['pid'] > 0
            and process.get('owned_family_settled') is True
            and process.get('status') in ('PASS', 'FAIL')
            and (process.get('returncode') is None or type(process['returncode']) is int)
            and (process['status'] != 'PASS' or process.get('returncode') == 0),
            'Original native evidence requires the exact positively settled owner receipt.')
    expected_source = expected_native_source()
    retained = {'schema': 'res09-hymt3-parent-framing/1', 'status': 'FAIL',
                'owner_process': process_row, 'source': expected_source,
                'quality_acceptance': 'NOT_ACCEPTED'}
    report['original_evidence_transport'] = retained
    primary, authoritative, provenance, provenance_row = None, False, None, None
    stdout = None
    # Neither original child logs nor native files are emitted before the
    # actual owner receipt above proves whole-family settlement.
    try:
        emit_original(process_path, 'native-command.process.json', expected=process_row)
    except BaseException as error:
        primary = error
    for kind in ('stdout', 'stderr'):
        try:
            raw, observed = file_row(evidence / ('native-command.' + kind + '.log'), MAX_LOG)
            require(process.get(kind) == observed,
                    'The original native owner log changed after positive settlement.')
            report['native_' + kind] = observed
            if kind == 'stdout':
                stdout = raw
            if sys.stdout.buffer.write(raw) != len(raw):
                raise OSError('The original native owner log was not written completely.')
            sys.stdout.buffer.flush()
        except BaseException as error:
            primary = retain(primary, error, 'Original native owner output')
    authority_error = None
    try:
        require(stdout is not None, 'The closed native owner stdout authority is unavailable.')
        prefix = owner.EVIDENCE_AUTHORITY_PREFIX.encode('ascii')
        rows = [line for line in stdout.splitlines(keepends=True) if line.startswith(prefix)]
        require(len(rows) == 1 and len(rows[0]) <= 16384 and rows[0].endswith(b'\n'),
                'One complete bounded parent evidence authority is required.')
        authority = owner.models.decode(rows[0][len(prefix):])
        require(type(authority) is dict and set(authority) ==
                {'schema', 'mode', 'source', 'status', 'quality', 'provenance', 'files', 'bytes'}
                and authority.get('schema') == 'res09-hymt3-parent-evidence/1'
                and authority.get('mode') == 'parent-owned-framing'
                and authority.get('quality') == 'NOT_ACCEPTED'
                and authority.get('source') == expected_source
                and authority['source'].get('clean') is True
                and authority['source'].get('application_installed') is False
                and type(authority.get('files')) is int
                and 0 < authority['files'] <= owner.MAX_EVIDENCE_FILES
                and type(authority.get('bytes')) is int
                and 0 < authority['bytes'] <= owner.MAX_EVIDENCE_TOTAL,
                'The closed original evidence authority has the wrong source, mode or bounds.')
        provenance_raw, provenance_row = file_row(destination / 'provenance.json', owner.MAX_EVIDENCE_FILE)
        require(authority.get('provenance') == provenance_row
                and type(authority['provenance'].get('bytes')) is int,
                'The reopened original provenance differs from the closed child authority.')
        provenance = owner.models.decode(provenance_raw)
        require(type(provenance) is dict and set(provenance) == {'qualification', 'files'},
                'The original provenance is not the complete unchanged publication.')
        require(owner.evidence_authority(destination, provenance) == authority,
                'The actual closed provenance and file bounds differ from their original authority.')
        qualification_raw, qualification_row = file_row(destination / 'qualification.json', owner.MAX_EVIDENCE_FILE)
        qualification = owner.models.decode(qualification_raw)
        files = owner.collect_evidence(destination, lock)
        require(provenance['qualification'] == qualification and provenance['files'] == files
                and files.get('qualification.json') == qualification_row
                and qualification.get('schema') == 'res09-hymt3-source-qualification/1'
                and qualification.get('source') == expected_source
                and qualification.get('quality_acceptance') == 'NOT_ACCEPTED'
                and authority.get('status') == qualification.get('status'),
                'The source-bound original qualification or complete native inventory changed.')
        authoritative = True
        retained.update(authority=authority, original_files=files,
                        original_qualification=qualification_row, mode='closed-child-authority')
    except BaseException as error:
        authority_error = error
        primary = retain(primary, error, 'Closed original native evidence authority')
    if not authoritative:
        # Preserve available closed public files even when the original child
        # failed before publication. This derived retention envelope is visibly
        # partial; it never replaces an original qualification/provenance file.
        try:
            files = owner.collect_evidence(destination, lock)
            provenance = {'qualification': {'source': expected_source,
                'status': 'PARTIAL_ORIGINALS_NOT_ACCEPTED'}, 'files': files}
            provenance_row = None
            retained.update(mode='partial-parent-retention', original_files=files,
                            authority_error=error_record(authority_error))
        except BaseException as error:
            primary = retain(primary, error, 'Available closed partial native evidence')
            provenance = None
    if authoritative:
        try:
            counts = owner.emit_original_pairs(destination, provenance['qualification'])
            require(counts == provenance['qualification'].get('original_pair_frames'),
                    'Original source/output pair counts changed after parent handoff.')
            print('HYMT3_QUALIFIED_SOURCE_PROVENANCE ' + json.dumps(provenance, ensure_ascii=True), flush=True)
        except BaseException as error:
            primary = retain(primary, error, 'Original native pairs and provenance')
    if provenance is not None:
        try:
            owner.emit_original_evidence(destination, provenance, provenance_row=provenance_row)
        except BaseException as error:
            primary = retain(primary, error, 'Parent-owned original native evidence framing')
    if primary is not None:
        retained['error'] = error_record(primary)
        raise primary.with_traceback(primary.__traceback__)
    retained['status'] = 'ORIGINALS_FRAMED'
    return retained


def run_native(product, evidence, destination, manifest, owner, report):
    # Actual original receipts/logs, not workflow outcome labels, admit this phase.
    finalize(evidence, manifest, report)
    report.update(status='FAIL', source_only=False, model_download='ATTEMPTED',
                  model_inference='NOT_RUN', quality_acceptance='NOT_ACCEPTED')
    require(os.name == 'nt', 'The fixed native runtime is Windows x64 only.')
    report['runtime'] = runtime(product, owner)
    destination = destination.resolve()
    require(not destination.exists() and not destination.is_symlink()
            and not any(destination.is_relative_to(root) or root.is_relative_to(destination)
                        for root in (product, CONTROL, evidence)),
            'Native evidence must be fresh and separate from all source/control evidence.')
    lock, lock_raw = owner.models.load_lock(product)
    report['source_lock_sha256'] = digest(lock_raw)
    selected, _ = owner.models.load_recipe(product, RECIPE_ID)
    require(selected == expected_recipe(), 'The actual pinned recipe differs from this explicit Hy3 source qualification.')
    report['evaluation_recipe'] = selected
    argv = owner.command(owner.source_client_python(), product, 'qualify_res09_hymt3_source.py',
        '--product', product, '--source-commit', PRODUCT, '--output', destination,
        '--allow-public-models', '--allow-loopback', '--recipe', RECIPE_ID, '--parent-evidence')
    primary = None
    process = {}
    report['native_process'] = process
    try:
        owner.run_command(argv, evidence, 'native-command',
            owner.TOTAL_SECONDS + 60, env=owner.environment(evidence), record=process)
        qualification = owner.models.decode(owner.bounded_read(destination / 'qualification.json'))
        provenance = owner.models.decode(owner.bounded_read(destination / 'provenance.json'))
        probe = owner.models.decode(owner.bounded_read(destination / 'probe/runtime-evidence.json'))
        files = owner.collect_evidence(destination, lock)
        metadata_raw = owner.bounded_read(destination / 'metadata/gguf.json')
        snapshots = {f'readiness/{stem}.{kind}.log': owner.bounded_read(
            destination / 'readiness' / (stem + '.' + kind + '.log'), owner.MAX_LOG)
            for stem in ('loaded-tokens', 'loaded-tokens-after') for kind in ('stderr', 'stdout')}
        native_contract(qualification, provenance, files, probe, lock, metadata_raw, snapshots, model=owner.gguf)
        require(qualification['source_lock_sha256'] == report['source_lock_sha256'],
                'The actual input lock changed during native handoff.')
        report.update(status='PASS', model_inference='NATIVE_PROTOCOL_PASS',
                      native_qualification=qualification, original_files=files,
                      linguistic_quality='NOT_REVIEWED', quality_acceptance='NOT_ACCEPTED')
    except BaseException as error:
        primary = error
    finally:
        try:
            retain_native_originals(owner, evidence, destination, argv, process, lock, report)
        except BaseException as error:
            primary = retain(primary, error, 'Settled native original evidence handoff')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', choices=('identity', *GROUPS, 'child', 'final', 'native'), required=True)
    parser.add_argument('--product', type=Path, required=True)
    parser.add_argument('--control-commit', required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--group', choices=GROUPS)
    parser.add_argument('--module')
    parser.add_argument('--native-output', type=Path)
    args = parser.parse_args(argv)
    product, evidence = args.product.resolve(strict=True), args.evidence.resolve(strict=True)
    require(not any(evidence.is_relative_to(root) or root.is_relative_to(evidence)
                    for root in (product, CONTROL))
            and not product.is_relative_to(CONTROL) and not CONTROL.is_relative_to(product),
            'Keep product, control and evidence roots separate.')
    manifest, owner = None, None
    report = {'schema': 'res09-hymt3-receiver/1', 'phase': args.phase, 'status': 'FAIL',
              'started_at': datetime.now(timezone.utc).isoformat(),
              'source_only': True, 'application_build_install': 'NOT_RUN',
              'model_download': 'NOT_RUN', 'model_inference': 'NOT_RUN',
              'linguistic_quality': 'NOT_REVIEWED', 'quality_acceptance': 'NOT_ACCEPTED'}
    primary = None
    try:
        manifest, observed = inventory()
        report['manifest'] = observed
        report['evaluation_recipe'] = manifest['evaluation_recipe']
        owner = load_owner(product, manifest)
        report['identity_before'] = identity(product, args.control_commit, manifest, owner)
        if args.phase == 'identity':
            report['runtime'] = runtime(product, owner)
            report['status'] = 'PASS'
        elif args.phase == 'child':
            source_child(product, manifest, args.group, args.module, owner, report)
        elif args.phase == 'final':
            finalize(evidence, manifest, report)
        elif args.phase == 'native':
            require(args.native_output is not None, 'Native output requires a separate explicit path.')
            run_native(product, evidence, args.native_output, manifest, owner, report)
        else:
            # Import the genuine setup dependency before the existing family
            # owner; tests themselves still run only in bounded fresh children.
            report['runtime'] = runtime(product, owner)
            run_group(product, evidence, args.control_commit, args.phase, manifest, owner, report)
    except BaseException as error:
        primary = error
    finally:
        try:
            if owner is not None:
                report['identity_after'] = identity(product, args.control_commit, manifest, owner)
                require(report['identity_after'] == report.get('identity_before'),
                        'Actual immutable source changed during the phase.')
                report['loaded_source_origins'] = owner.loaded_origins(product)
        except BaseException as error:
            primary = retain(primary, error, 'Final source identity')
        if primary is not None:
            report['status'] = 'FAIL'
            report['error'] = error_record(primary)
        try:
            report['finished_at'] = datetime.now(timezone.utc).isoformat()
            target = evidence / (args.phase + '.json')
            save(target, report)
            emit_original(target, target.name)
            print('HYMT3_SOURCE_PHASE ' + json.dumps({'phase': args.phase, 'status': report['status'],
                  'passed': report.get('passed'), 'totals': report.get('totals'),
                  'quality_acceptance': 'NOT_ACCEPTED'}, ensure_ascii=True), flush=True)
        except BaseException as error:
            primary = retain(primary, error, 'Final original phase evidence')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
