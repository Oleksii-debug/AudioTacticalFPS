"""Verify the exact installed Qwen3 setup candidate from source on both OS."""
from __future__ import annotations
import argparse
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
import hashlib

CONTROL = Path(__file__).resolve().parents[2]
PRODUCT = {
    'commit': '6cf0458934c856c0bd3d58b5414b0bf4c8645c8f',
    'tree': 'ea05cd5d766f4890828bd5425b9eecd074634f8d',
    'source_tree': '61ec275a0345288eab99e6610eda2311896acddb',
    'bootstrap_tree': 'f0122ae5349f55ccf39137ca85961e230bfc2212',
    'ci_check_blob': '07e93045143508fd8b3a6cb39c17913b98573daa',
}
GROUPS = {
    'common': (
        'tests/packaging/test_windows_bundle.py',
        'tests/test_installed_setup.py',
        'tests/ui/test_engine_settings.py',
        'tests/ui/test_keyboard_labels.py',
        'tests/ui/test_main_menu_language.py',
        'tests/ui/test_res13_main_menu_caption_coverage.py',
    ),
    'loopback': (
        'tests/packaging/test_local_model_setup.py',
        'tests/packaging/test_local_qwen3_setup.py',
    ),
}
VERDICT = re.compile(
    r'^(PASS|FAIL): (tests/[^\s:]+\.py): junit_passed=(\d+), failed=(\d+), '
    r'skipped=(\d+), pytest_exit=(-?\d+), elapsed_seconds=([0-9.]+)\r?$',
    re.MULTILINE)
MAX_LOG = 64 * 1024**2
EXECUTABLE = ('src', 'bootstrap', 'scripts', 'tests', 'packaging', 'pyproject.toml')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def retain(primary, later, label):
    if primary is None:
        return later
    if primary is not later:
        primary.add_note(label + ': ' + type(later).__name__ + ': ' + str(later))
    return primary


def git(root, *arguments):
    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    env.update(GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0')
    raw = subprocess.check_output(
        ['git', '--no-replace-objects', '-c', 'core.fsmonitor=false', '-C', str(root), *arguments],
        env=env, timeout=30)
    require(len(raw) <= 8 * 1024**2, 'Source identity exceeded its bound.')
    return raw.decode('utf-8').strip()


def identity(product, control_commit):
    require(sys.implementation.name == 'cpython' and sys.version_info[:3] == (3, 11, 18)
            and struct.calcsize('P') == 8 and sys.prefix != sys.base_prefix
            and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            'Use isolated CPython3.11.18 x64 venv with -I -B -X utf8.')
    for name in ('universal-research-library', 'carr-library'):
        require(not list(metadata.distributions(name=name)), 'The application must remain uninstalled.')
    for name in ('carr_library', 'bootstrap'):
        require(importlib.util.find_spec(name) is None, 'Ambient application source is not admitted.')
    require(re.fullmatch('[0-9a-f]{40}', control_commit)
            and git(CONTROL, 'rev-parse', 'HEAD') == control_commit,
            'The control commit changed.')
    observed = dict(commit=git(product, 'rev-parse', 'HEAD'),
                    tree=git(product, 'rev-parse', 'HEAD^{tree}'),
                    source_tree=git(product, 'rev-parse', 'HEAD:carr-library/src'),
                    bootstrap_tree=git(product, 'rev-parse', 'HEAD:carr-library/bootstrap'),
                    ci_check_blob=git(product, 'hash-object', 'carr-library/scripts/ci_check.py'))
    require(observed == PRODUCT, 'The exact product source changed.')
    for root in (product, CONTROL):
        require(not git(root, 'status', '--porcelain=v1', '--untracked-files=all',
                        '--ignored=matching', '--', *('carr-library/' + p for p in EXECUTABLE)),
                'Executable source has changed, extra or ignored files.')
    modules = [path for group in GROUPS.values() for path in group]
    require(len(modules) == len(set(modules)) == 8, 'The eight complete source modules changed.')
    for path in modules:
        selected = product / 'carr-library' / path
        require(selected.is_file() and not selected.is_symlink()
                and selected.resolve(strict=True).is_relative_to(product),
                'A complete source module is absent or aliased.')
    return dict(product=observed, control_commit=control_commit,
                control_tree=git(CONTROL, 'rev-parse', 'HEAD^{tree}'))


def verdicts(raw, expected):
    rows = [dict(status=r[0], suite=r[1], passed=int(r[2]), failed=int(r[3]),
                 skipped=int(r[4]), pytest_exit=int(r[5]), seconds=float(r[6]))
            for r in VERDICT.findall(raw.decode('utf-8'))]
    require(len(rows) == len(expected) and sorted(r['suite'] for r in rows) == sorted(expected),
            'A required complete module verdict is missing, duplicated or replaced.')
    require(all(r['status'] == 'PASS' and r['passed'] > 0
                and r['failed'] == r['skipped'] == r['pytest_exit'] == 0
                and math.isfinite(r['seconds']) and r['seconds'] >= 0 for r in rows),
            'All complete modules must pass without failures or skips.')
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product', required=True, type=Path)
    parser.add_argument('--control-commit', required=True)
    parser.add_argument('--evidence', required=True, type=Path)
    args = parser.parse_args(argv)
    product, evidence = args.product.resolve(strict=True), args.evidence.resolve(strict=True)
    require(not product.is_relative_to(CONTROL) and not CONTROL.is_relative_to(product),
            'Use separate product and control checkouts.')
    require(not any(evidence.is_relative_to(root) or root.is_relative_to(evidence)
                    for root in (product, CONTROL)), 'Evidence must remain outside both checkouts.')
    report = dict(schema=1, kind='qwen3-installed-source-qualification', status='FAIL',
                  product_expected=PRODUCT, modules_expected=GROUPS, groups={},
                  application_build_install='NOT_RUN', model_download='NOT_RUN',
                  model_inference='NOT_RUN', quality_acceptance='NOT_ACCEPTED')
    primary = None
    try:
        report['identity_before'] = identity(product, args.control_commit)
        report['python'] = sys.version
        env = dict(os.environ)
        for name in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH', 'CARR_CI_ALLOW_LOOPBACK'):
            env.pop(name, None)
        env.update(PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1',
                   PYTEST_DISABLE_PLUGIN_AUTOLOAD='1', HF_HUB_OFFLINE='1',
                   TRANSFORMERS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1',
                   ORT_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1')
        for group, modules in GROUPS.items():
            record = dict(status='FAIL', required_modules=list(modules))
            report['groups'][group] = record
            try:
                require(identity(product, args.control_commit) == report['identity_before'],
                        'Source changed before a complete group.')
                command = [str(Path(sys.executable).absolute()), '-I', '-B', '-X', 'utf8',
                           str(product / 'carr-library/scripts/ci_check.py'), '--jobs', '2']
                if group == 'loopback':
                    command.append('--allow-loopback')
                command.extend(modules)
                record['command'] = command
                log = evidence / (group + '.log')
                with log.open('xb') as stream:
                    # ci_check owns each actual family through settlement and
                    # keeps its established per-module limits.
                    result = subprocess.run(command, cwd=product / 'carr-library',
                        env=env, stdout=stream, stderr=subprocess.STDOUT, check=False)
                require(log.stat().st_size <= MAX_LOG, 'Source log exceeded its bound.')
                raw = log.read_bytes()
                require(len(raw) <= MAX_LOG, 'Source log grew beyond its bound.')
                record['log'] = dict(path=log.name, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
                sys.stdout.buffer.write(raw)
                sys.stdout.buffer.flush()
                record['exit_code'] = result.returncode
                record['results'] = verdicts(raw, modules)
                require(type(result.returncode) is int and result.returncode == 0,
                        'The unchanged runner returned nonzero.')
                require(identity(product, args.control_commit) == report['identity_before'],
                        'Source changed during a complete group.')
                record['status'] = 'PASS'
            except BaseException as error:
                record['error'] = type(error).__name__ + ': ' + str(error)
                primary = retain(primary, error, 'Source group ' + group)
                if isinstance(error, (KeyboardInterrupt, SystemExit)):
                    break
        if primary is not None:
            raise primary
        complete = []
        for group, modules in GROUPS.items():
            record = report['groups'][group]
            raw = (evidence / (group + '.log')).read_bytes()
            require(len(raw) <= MAX_LOG and record['log'] == dict(path=group + '.log',
                    bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest()),
                    'An original source log changed.')
            rows = verdicts(raw, modules)
            require(rows == record['results'] and record['status'] == 'PASS',
                    'The final source verdict differs from its original log.')
            complete.extend(rows)
        require(len(complete) == 8, 'The complete source inventory did not finish.')
        report.update(status='PASS', modules=8, passed=sum(r['passed'] for r in complete),
                      failed=0, skipped=0)
    except BaseException as error:
        primary = retain(primary, error, 'Source qualification')
    finally:
        try:
            report['identity_after'] = identity(product, args.control_commit)
            require(report['identity_after'] == report.get('identity_before'),
                    'Source changed during qualification.')
        except BaseException as error:
            primary = retain(primary, error, 'Final source identity')
        if primary is not None:
            report.update(status='FAIL', error=dict(type=type(primary).__name__, message=str(primary),
                          notes=list(getattr(primary, '__notes__', ()))))
        try:
            with (evidence / 'qualification.json').open('x', encoding='utf-8', newline='\n') as stream:
                json.dump(report, stream, ensure_ascii=True, indent=2, allow_nan=False)
                stream.write('\n')
            print('QWEN3_INSTALLED_SOURCE_VERDICT ' + json.dumps(report, ensure_ascii=True,
                  allow_nan=False), flush=True)
        except BaseException as error:
            primary = retain(primary, error, 'Source evidence')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
