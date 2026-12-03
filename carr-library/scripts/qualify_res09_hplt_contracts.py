"""Execute the four complete HPLT source-contract modules; never acquire weights."""
from __future__ import annotations

import argparse
from hashlib import sha1, sha256
import importlib
import importlib.metadata as metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

PRODUCT = '8138ec057754fca3bb67f5ed5871f85230788396'
PRODUCT_TREE = 'e503a1bad1586e19eacebbf9c023e32081db2676'
PRODUCT_SOURCE = '0b27803b2fce1f5b19f05d207a040ceb7c72d724'
BOOTSTRAP_SOURCE = 'f0122ae5349f55ccf39137ca85961e230bfc2212'
CI_BLOB = '889d7f304b532f5a2d97a91b92f55e72a642527a'
CONTROL = Path(__file__).resolve().parents[2]
SOURCE_PATHS = ('src', 'bootstrap', 'packaging', 'scripts', 'tests', 'pyproject.toml')
SUITES = {
    'tests/packaging/test_res09_hplt_models.py': 12,
    'tests/assistant/test_res09_hplt_worker.py': 7,
    'tests/packaging/test_res09_hplt_source_qualification.py': 6,
    'tests/assistant/test_res09_hplt_application_probe.py': 3,
}
VERDICT = re.compile(
    r'^(PASS|FAIL): (tests/[^:]+): junit_passed=(\d+), failed=(\d+), '
    r'skipped=(\d+), pytest_exit=(-?\d+), elapsed_seconds=([0-9.]+)\r?$',
    re.MULTILINE)
MAX_LOG = 4 * 1024**2


def require(value, message):
    if not value:
        raise ValueError(message)


def git(root, *arguments):
    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    env.update(GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0')
    raw = subprocess.check_output(
        ['git', '--no-replace-objects', '-c', 'core.fsmonitor=false', '-C', str(root), *arguments],
        env=env, timeout=30)
    require(len(raw) <= 8 * 1024**2, 'Source identity exceeds its finite bound.')
    return raw.decode('utf-8').strip()


def checked_file(root, relative):
    path = root / relative
    require(path.is_file() and not path.is_symlink(), 'A selected source file is not plain.')
    raw = path.read_bytes()
    blob = sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()
    require(git(root, 'rev-parse', 'HEAD:' + relative) == blob,
            'Source file differs from its exact committed bytes: ' + relative)
    return dict(git_blob=blob, bytes=len(raw), sha256=sha256(raw).hexdigest())


def identity(root, commit, *, product=False):
    require(re.fullmatch('[0-9a-f]{40}', commit) is not None
            and git(root, 'rev-parse', 'HEAD') == commit, 'An exact immutable checkout is required.')
    tree = git(root, 'rev-parse', 'HEAD^{tree}')
    source = git(root, 'rev-parse', 'HEAD:carr-library/src')
    bootstrap = git(root, 'rev-parse', 'HEAD:carr-library/bootstrap')
    if product:
        require((commit, tree, source, bootstrap) ==
                (PRODUCT, PRODUCT_TREE, PRODUCT_SOURCE, BOOTSTRAP_SOURCE),
                'The selected HPLT source candidate changed.')
    require(not git(root, 'status', '--porcelain=v1', '--untracked-files=all',
                    '--ignored=matching', '--',
                    *('carr-library/' + name for name in SOURCE_PATHS)),
            'Executable source contains changed, extra or ignored files.')
    return dict(commit=commit, tree=tree, source_tree=source,
                bootstrap_tree=bootstrap, executable_inventory='CLEAN')


def absent_application():
    for family in ('carr_library', 'bootstrap'):
        require(not any(name == family or name.startswith(family + '.') for name in sys.modules)
                and importlib.util.find_spec(family) is None,
                'No ambient application package may precede source admission.')
    for distribution in ('universal-research-library', 'carr-library'):
        require(not list(metadata.distributions(name=distribution)),
                'The application distribution must remain uninstalled.')


def verdicts(raw):
    require(type(raw) is bytes and len(raw) <= MAX_LOG, 'Source output exceeds its byte allowance.')
    text = raw.decode('utf-8')
    matches = VERDICT.findall(text)
    rows = [dict(status=m[0], suite=m[1], passed=int(m[2]), failed=int(m[3]),
                 skipped=int(m[4]), pytest_exit=int(m[5]), seconds=float(m[6])) for m in matches]
    require(len(rows) == len(SUITES) and {row['suite'] for row in rows} == set(SUITES),
            'A complete required module verdict is missing or duplicated.')
    require(all(row['status'] == 'PASS' and row['passed'] == SUITES[row['suite']]
                and row['failed'] == row['skipped'] == row['pytest_exit'] == 0
                and math.isfinite(row['seconds']) and row['seconds'] >= 0 for row in rows),
            'All 28 collected source contracts must pass without failures or skips.')
    return rows


def save(path, value):
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=True, indent=2, allow_nan=False)
        stream.write('\n')


def run(args):
    require(sys.implementation.name == 'cpython' and sys.version_info[:3] == (3, 11, 18)
            and struct.calcsize('P') == 8 and sys.flags.isolated
            and sys.dont_write_bytecode and sys.flags.utf8_mode,
            'Use exact CPython3.11.18 x64 with -I -B -X utf8.')
    product = args.product.resolve(strict=True)
    control = CONTROL.resolve(strict=True)
    require(not product.is_relative_to(control) and not control.is_relative_to(product),
            'Use separate exact product and control checkouts.')
    before = dict(product=identity(product, PRODUCT, product=True),
                  control=identity(control, args.control_commit))
    absent_application()
    checked_file(control, 'carr-library/scripts/qualify_res09_hplt_contracts.py')
    source_files = {relative: checked_file(product, relative) for relative in (
        'carr-library/scripts/ci_check.py', 'carr-library/scripts/res09_hplt_models.py',
        'carr-library/scripts/qualify_res09_hplt_source.py',
        'carr-library/packaging/hplt-qualification/source-lock.json',
        'carr-library/packaging/hplt-qualification/runtime-cp311.lock',
        *('carr-library/' + name for name in SUITES))}
    require(source_files['carr-library/scripts/ci_check.py']['git_blob'] == CI_BLOB,
            'The existing strict source runner changed.')
    output = args.output.absolute()
    require(not os.path.lexists(output) and output.parent.is_dir()
            and '..' not in output.parts
            and not any(output.is_relative_to(root) or root.is_relative_to(output)
                        for root in (control, product)), 'Choose new separate source evidence.')
    output.mkdir(mode=0o700)
    report = dict(schema='res09-hplt-source-contracts/1', status='FAIL', source_only=True,
                  identity_before=before, source_files=source_files,
                  model_download='NOT_RUN', conversion='NOT_RUN', inference='NOT_RUN',
                  linguistic_quality='NOT_REVIEWED', application_build_install='NOT_RUN')
    first, tooling = None, None
    try:
        sys.path.insert(0, str(product / 'carr-library/scripts'))
        models = importlib.import_module('res09_hplt_models')
        tooling = importlib.import_module('qualify_res09_hplt_source')
        for name, module in (('res09_hplt_models', models),
                             ('qualify_res09_hplt_source', tooling)):
            require(Path(module.__file__).resolve() == product / 'carr-library/scripts' / (name + '.py'),
                    'The imported source controller is outside the selected checkout.')
        tooling.admitted_source(product, PRODUCT)
        tooling.load_setup(product)
        report['runtime'] = models.runtime_info()
        report['dependencies'] = sorted((dict(name=row.metadata['Name'], version=row.version)
            for row in metadata.distributions()), key=lambda row: row['name'].casefold())
        env = tooling.environment(output)
        env.update(PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1',
                   PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
        command = tooling.command(tooling.source_client_python(), product, 'ci_check.py',
                                  '--jobs', '2', *SUITES)
        report['invocation'] = dict(command=command,
            environment={name: env[name] for name in (
                'PYTHONDONTWRITEBYTECODE', 'PYTHONUTF8', 'PYTEST_DISABLE_PLUGIN_AUTOLOAD')},
            per_suite_seconds=600, whole_runner_seconds=1350)
        try:
            report['process'] = tooling.run_command(command, output, 'source-contracts',
                                                    1350, env=env)
        except BaseException as error:
            first = error
        raw_path = output / 'source-contracts.stdout.log'
        if raw_path.is_file():
            report['raw_stdout'] = models.file_row(raw_path, maximum=MAX_LOG, allow_empty=True)
            raw = raw_path.read_bytes()
            try:
                report['module_results'] = verdicts(raw)
            except BaseException as error:
                first = models.retain(first, error, 'Required source verdicts')
            # Preserve the complete original output even if its strict verdict failed.
            sys.stdout.buffer.write(raw)
            sys.stdout.buffer.flush()
        else:
            first = models.retain(first, RuntimeError('The actual strict-runner log is missing.'),
                                  'Required source evidence')
        if first is None:
            require(report['process']['returncode'] == 0, 'The actual strict runner did not exit zero.')
            report['totals'] = dict(modules=4, passed=28, failed=0, skipped=0)
            report['status'] = 'PASS'
    except BaseException as error:
        if first is None:
            first = error
        elif first is not error:
            first.add_note('Additional source qualification failure: ' + repr(error))
    finally:
        try:
            report['identity_after'] = dict(product=identity(product, PRODUCT, product=True),
                                           control=identity(control, args.control_commit))
            require(report['identity_after'] == before, 'Source identity changed during contracts.')
            if tooling is not None:
                report['loaded_product_origins'] = tooling.loaded_origins(product)
            require(not list(metadata.distributions(name='universal-research-library')),
                    'An application distribution appeared during the source contracts.')
        except BaseException as error:
            if first is None:
                first = error
            else:
                first.add_note('Final source admission also failed: ' + repr(error))
        if first is not None:
            report['status'] = 'FAIL'
            report['error'] = dict(type=type(first).__name__, message=str(first),
                                  notes=list(getattr(first, '__notes__', ())))
        try:
            save(output / 'source-qualification.json', report)
        except BaseException as error:
            if first is None:
                first = error
            else:
                first.add_note('Final source receipt also failed: ' + repr(error))
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    print(json.dumps(dict(status='PASS', source_only=True, modules=4, passed=28,
                          failed=0, skipped=0, model_download='NOT_RUN'), ensure_ascii=True), flush=True)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product', required=True, type=Path)
    parser.add_argument('--control-commit', required=True)
    parser.add_argument('--output', required=True, type=Path)
    run(parser.parse_args(argv))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
