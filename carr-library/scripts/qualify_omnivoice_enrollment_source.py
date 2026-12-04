"""Verify six complete OmniVoice enrollment source modules without building the app."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import traceback

CONTROL = Path(__file__).resolve().parents[1]
MANIFEST = CONTROL / 'tests/omnivoice_enrollment_source_cases.json'
CHECKED = ('src', 'bootstrap', 'scripts', 'tests', 'packaging', 'pyproject.toml',
           'docs/reference/kx47/studio-fixture')
VERDICT = re.compile(
    r'^(PASS|FAIL): ((?:tests|scripts/qualification|docs/reference)/[^\s:]+\.py): '
    r'junit_passed=(\d+), failed=(\d+), skipped=(\d+), pytest_exit=(-?\d+), '
    r'elapsed_seconds=([0-9.]+)\r?$', re.MULTILINE)


def git(project, *arguments):
    return subprocess.check_output(['git', '--no-replace-objects', *arguments],
        cwd=project, timeout=30, text=True, encoding='utf-8').strip()


def blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def identity(project, manifest, control_commit):
    observed = dict(commit=git(project, 'rev-parse', 'HEAD'),
        tree=git(project, 'rev-parse', 'HEAD^{tree}'),
        source_tree=git(project, 'rev-parse', 'HEAD:carr-library/src'),
        bootstrap_tree=git(project, 'rev-parse', 'HEAD:carr-library/bootstrap'),
        ci_check_blob=blob((project / 'scripts/ci_check.py').read_bytes()))
    if observed != manifest['product'] or git(CONTROL, 'rev-parse', 'HEAD') != control_commit:
        raise ValueError('Source/controller identity differs from the explicit qualification input.')
    for root in (project, CONTROL):
        if git(root, 'status', '--porcelain=v1', '--untracked-files=all',
               '--ignored=matching', '--', *CHECKED):
            raise ValueError('The executable source inventory contains changed or extra files.')
    for row in manifest['modules'] + manifest['compile_files']:
        path = project / row['path']
        raw = path.read_bytes()
        if blob(raw) != row['git_blob_sha1']:
            raise ValueError('A complete source file differs from its pinned bytes: ' + row['path'])
        compile(raw, str(path), 'exec')
    return dict(product=observed, control_commit=control_commit,
        control_tree=git(CONTROL, 'rev-parse', 'HEAD^{tree}'),
        manifest_sha256=hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        driver_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--control-commit', required=True)
    args = parser.parse_args()
    project = args.project.resolve(strict=True)
    evidence = args.evidence.resolve(strict=True)
    manifest = json.loads(MANIFEST.read_text(encoding='utf-8'))
    expected = {row['path']: row['cases'] for row in manifest['modules']}
    if (manifest['schema'] != 1 or manifest['kind'] != 'resonance-omnivoice-enrollment-source-qualification'
            or len(manifest['modules']) != len(expected) or len(expected) != 6
            or sorted(expected.values()) != [18, 22, 42, 51, 70, 119]
            or manifest['cases'] != sum(expected.values()) or manifest['cases'] != 322
            or len(manifest['compile_files']) != 17):
        raise ValueError('The complete six-module source inventory changed.')
    record = dict(schema=1, kind=manifest['kind'], status='FAIL',
        started_at=datetime.now(timezone.utc).isoformat(), scope=manifest['scope'],
        required_suites=expected, application_build='NOT_RUN', application_install='NOT_RUN',
        model_execution='NOT_RUN', native_gui_acceptance='NOT_RUN', full_product_qualification='NOT_RUN')
    first = None
    try:
        record['identity_before'] = identity(project, manifest, args.control_commit)
        if (platform.python_implementation() != 'CPython' or sys.version_info[:3] != (3, 11, 18)
                or not sys.flags.isolated or not sys.dont_write_bytecode or not sys.flags.utf8_mode
                or sys.prefix == sys.base_prefix):
            raise ValueError('Use the exact isolated CPython3.11.18 source-test environment.')
        for name in ('universal-research-library', 'carr-library'):
            try:
                metadata.distribution(name)
            except metadata.PackageNotFoundError:
                continue
            raise ValueError('The application distribution is installed: ' + name)
        sys.path[:0] = [str(project / 'src'), str(project)]
        from carr_library.audio import omnivoice_avx2_setup, omnivoice_avx2_languages, model_manifest
        from carr_library.ui import omnivoice_toolkit_dialog, kx47_omnivoice_dialog
        origins = {}
        for module in (omnivoice_avx2_setup, omnivoice_avx2_languages, model_manifest,
                       omnivoice_toolkit_dialog, kx47_omnivoice_dialog):
            path = Path(module.__file__).resolve(strict=True)
            relative = 'src/' + module.__name__.replace('.', '/') + '.py'
            if path != (project / relative).resolve(strict=True):
                raise ValueError('An enrollment service/dialog resolved outside the selected source.')
            origins[module.__name__] = dict(path=relative,
                sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        record['runtime'] = dict(python=sys.version, application_distribution='ABSENT',
            source_origins=origins)
        command = [sys.executable, '-I', '-B', '-X', 'utf8',
            str(project / 'scripts/ci_check.py'), '--jobs', '2', *expected]
        record['command'] = command
        log = evidence / 'enrollment-original.log'
        with log.open('xb') as output:
            result = subprocess.run(command, cwd=project, env=dict(os.environ),
                stdout=output, stderr=subprocess.STDOUT, check=False)
        if log.stat().st_size > 64 * 1024**2:
            raise ValueError('The original source log exceeds its evidence read bound.')
        raw = log.read_bytes()
        record['original_log'] = dict(path=log.name, bytes=len(raw),
            sha256=hashlib.sha256(raw).hexdigest())
        record['exit_code'] = result.returncode
        print(raw.decode('utf-8', errors='replace'), end='', flush=True)
        rows = [dict(status=x[0], path=x[1], passed=int(x[2]), failed=int(x[3]),
            skipped=int(x[4]), pytest_exit=int(x[5])) for x in VERDICT.findall(raw.decode('utf-8'))]
        record['module_results'] = rows
        if (result.returncode != 0 or len(rows) != len(expected)
                or {row['path'] for row in rows} != set(expected)
                or any(row['status'] != 'PASS' or row['passed'] != expected[row['path']]
                    or row['failed'] != 0 or row['skipped'] != 0 or row['pytest_exit'] != 0
                    for row in rows)):
            raise ValueError('Every complete source module must pass every case without skips.')
        record['status'] = 'PASS'
    except BaseException as error:
        first = error
        record['error'] = dict(type=type(error).__name__, message=str(error))
        record['traceback'] = traceback.format_exc()
    finally:
        try:
            record['identity_after'] = identity(project, manifest, args.control_commit)
        except BaseException as error:
            record['status'] = 'FAIL'
            record['identity_error'] = dict(type=type(error).__name__, message=str(error))
            if first is None:
                first = error
            else:
                first.add_note('Final source identity also failed: ' + str(error))
        record['finished_at'] = datetime.now(timezone.utc).isoformat()
        with (evidence / 'enrollment-source.json').open('x', encoding='utf-8', newline='\n') as output:
            json.dump(record, output, ensure_ascii=True, indent=2)
            output.write('\n')
        print('OMNIVOICE_ENROLLMENT_SOURCE ' + json.dumps(record, ensure_ascii=True), flush=True)
    if first is not None:
        raise first.with_traceback(first.__traceback__)


if __name__ == '__main__':
    main()
