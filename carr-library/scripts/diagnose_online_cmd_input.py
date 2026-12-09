"""Observe Windows CMD stdin transport; never build, install or accept a product.

Eleven bounded cases compare direct Python with five batch preludes using either
inherited input or explicit CMD redirection. Expected EOF is retained as a case
failure while the remaining independent cases continue with settled ownership.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time


PROJECT = Path(__file__).resolve().parents[1]
INPUT = b'YES\r\n\r\n'
CASE_SECONDS = 10
TOTAL_SECONDS = 180
PRELUDES = (
    ('no_chcp_no_cd', ()),
    ('cd_only', ('cd /d "%~dp0"',)),
    ('chcp_only', ('chcp 65001 >nul',)),
    ('chcp_cd', ('chcp 65001 >nul', 'cd /d "%~dp0"')),
    ('chcp_nul_cd', ('chcp 65001 >nul <nul', 'cd /d "%~dp0"')),
)
CHILD = r'''
import json, os, sys

def info():
    result = {'is_none': sys.stdin is None}
    for name, operation in (
        ('seekable', lambda: sys.stdin.seekable()),
        ('tell', lambda: sys.stdin.tell()),
        ('buffer_tell', lambda: sys.stdin.buffer.tell()),
        ('fd_offset', lambda: os.lseek(sys.stdin.fileno(), 0, os.SEEK_CUR)),
        ('fd_size', lambda: os.fstat(sys.stdin.fileno()).st_size),
        ('isatty', lambda: sys.stdin.isatty()),
        ('encoding', lambda: sys.stdin.encoding),
    ):
        try:
            result[name] = operation()
        except Exception as error:
            result[name] = {'error': type(error).__name__, 'message': str(error)}
    return result

print('STDIN_BEFORE=' + json.dumps(info(), sort_keys=True), flush=True)
try:
    received = input('CONSENT: ')
except Exception as error:
    print('\nINPUT_ERROR=' + json.dumps({'type': type(error).__name__, 'message': str(error)}), flush=True)
    print('STDIN_AFTER=' + json.dumps(info(), sort_keys=True), flush=True)
    raise
print('\nRECEIVED=' + json.dumps(received), flush=True)
print('STDIN_AFTER=' + json.dumps(info(), sort_keys=True), flush=True)
'''


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def retained_bytes(path, maximum, support):
    expected = support.digest(path, maximum)
    with path.open('rb') as stream:
        raw = stream.read(maximum + 1)
    support.require(len(raw) == expected['bytes']
                    and hashlib.sha256(raw).hexdigest() == expected['sha256'],
                    'Diagnostic evidence changed while reading: ' + str(path))
    return raw, expected


def observations(raw):
    result = {}
    for line in raw.decode('utf-8', errors='replace').splitlines():
        name, separator, value = line.partition('=')
        if separator and name in ('STDIN_BEFORE', 'STDIN_AFTER', 'RECEIVED', 'INPUT_ERROR'):
            if name in result:
                raise ValueError('The child repeated a diagnostic observation.')
            result[name] = json.loads(value)
    return result


def run_case(identity, prelude, redirected, args, support, probe, owner, deadline):
    work = args.work / identity
    evidence = args.evidence / identity
    work.mkdir()
    evidence.mkdir()
    child = work / 'read_input.py'
    child.write_text(CHILD, encoding='utf-8', newline='\n')
    incoming = evidence / 'transport.stdin'
    if prelude is None:
        command = [sys.executable, '-I', '-B', '-X', 'utf8', str(child)]
    else:
        batch = ['@echo off', 'setlocal', *prelude,
                 '"' + sys.executable + '" -I -B -X utf8 "%~dp0read_input.py" %*',
                 'set "INPUT_MATRIX_EXIT=%ERRORLEVEL%"', 'pause', 'exit /b %INPUT_MATRIX_EXIT%']
        (work / 'SetupOnThisPC.cmd').write_bytes(('\r\n'.join(batch) + '\r\n').encode('utf-8'))
        command = probe.setup_command(Path(os.environ['SystemRoot']) / 'System32/cmd.exe',
                                      work / 'unused-output', incoming)
        if not redirected:
            command = command[:-2]
    outcome = dict(case=identity, prelude=None if prelude is None else list(prelude),
                   transport='cmd_file_redirection' if redirected else 'stdin_file',
                   command=command, status='FAIL', product_acceptance='NOT_CLAIMED')
    try:
        outcome['owner'] = support.run_owned(command, work, evidence, 'transport',
            CASE_SECONDS, deadline, owner, input_bytes=INPUT)
    except Exception as error:
        outcome['process_error'] = support.error_details(error)
        record = evidence / 'transport.owner.json'
        if record.exists():
            raw, _metadata = retained_bytes(record, support.MAX_JSON, support)
            outcome['owner'] = json.loads(raw)
    # Do not continue into another case when a prior native family is unsettled.
    row = outcome.get('owner', {})
    outcome['family_settled'] = row.get('family_quiescent') is True
    outcome['input'] = probe.verify_input(incoming, INPUT, support)
    raw, outcome['stdout'] = retained_bytes(evidence / 'transport.stdout.log', support.MAX_LOG, support)
    _errors, outcome['stderr'] = retained_bytes(evidence / 'transport.stderr.log', support.MAX_LOG, support)
    try:
        outcome['observations'] = observations(raw)
    except (ValueError, TypeError) as error:
        outcome['observation_error'] = support.error_details(error)
    observed = outcome.get('observations', {})
    if (row.get('status') == 'PASS' and row.get('returncode') == 0
            and outcome['family_settled'] and observed.get('RECEIVED') == 'YES'
            and 'INPUT_ERROR' not in observed):
        outcome['status'] = 'PASS_INPUT_TRANSPORT_ONLY'
    support.write_json(evidence / 'case.json', outcome)
    print(json.dumps({key: outcome.get(key) for key in (
        'case', 'transport', 'status', 'family_settled', 'observations', 'process_error')},
        sort_keys=True), flush=True)
    support.require(outcome['family_settled'], 'The diagnostic native family is not confirmed quiescent.')
    return outcome


def diagnose(args):
    support = load('input_matrix_existing_owner', PROJECT / 'scripts/qualify_owner_setup_cmd.py')
    probe = load('input_matrix_existing_probe', PROJECT / 'scripts/qualify_deferred_owner_setup.py')
    support.require(sys.platform == 'win32' and sys.version_info[:2] == (3, 11),
                    'Run this diagnostic on actual Windows Python 3.11.')
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=PROJECT, text=True).strip()
    support.require(commit == args.source_commit, 'The checkout differs from the diagnostic source.')
    tree = subprocess.check_output(['git', 'rev-parse', 'HEAD^{tree}'], cwd=PROJECT, text=True).strip()
    args.work = support.local(args.work, exists=False)
    args.evidence = support.local(args.evidence, exists=False)
    support.require(not args.work.is_relative_to(args.evidence)
                    and not args.evidence.is_relative_to(args.work),
                    'Use separate fresh work and evidence directories.')
    args.work.mkdir()
    args.evidence.mkdir()
    owner = importlib.import_module('carr_library.audio.capture_process')
    support.require(Path(owner.__file__).resolve() == PROJECT / 'src/carr_library/audio/capture_process.py',
                    'The diagnostic did not load the current source process controller.')
    source_files = ('scripts/diagnose_online_cmd_input.py', 'scripts/qualify_owner_setup_cmd.py',
                    'scripts/qualify_deferred_owner_setup.py',
                    'src/carr_library/audio/capture_process.py', 'src/carr_library/audio/windows_job.py')
    source = {name: support.digest(PROJECT / name, 2 * support.CHUNK) for name in source_files}
    started = time.monotonic()
    deadline = started + TOTAL_SECONDS
    report = dict(schema=1, status='DIAGNOSTIC_INCOMPLETE', source_commit=commit, source_tree=tree,
                  source_files=source, expected_input={'bytes': len(INPUT), 'sha256': hashlib.sha256(INPUT).hexdigest()},
                  case_seconds=CASE_SECONDS, overall_seconds=TOTAL_SECONDS,
                  product_acceptance='NOT_CLAIMED', installation='NOT_RUN', downloads='NOT_RUN', cases=[])
    failure = None
    try:
        cases = [('direct_python', None, False)]
        cases.extend((name + ('_redirected' if redirect else '_inherited'), prelude, redirect)
                     for name, prelude in PRELUDES for redirect in (False, True))
        for identity, prelude, redirected in cases:
            support.require(time.monotonic() < deadline, 'The complete diagnostic exceeded its 180-second budget.')
            report['cases'].append(run_case(identity, prelude, redirected, args,
                                           support, probe, owner, deadline))
        support.require(len(report['cases']) == 11, 'The complete eleven-case matrix was not observed.')
        support.require(time.monotonic() <= deadline, 'The complete diagnostic exceeded its 180-second budget.')
        support.require(source == {name: support.digest(PROJECT / name, 2 * support.CHUNK)
                                   for name in source_files}, 'A diagnostic or process-controller source changed.')
        report['status'] = 'DIAGNOSTIC_COMPLETE'
    except BaseException as error:
        failure = error
        report['error'] = support.error_details(error)
    finally:
        report['elapsed_seconds'] = time.monotonic() - started
        report['input_pass_count'] = sum(case['status'] == 'PASS_INPUT_TRANSPORT_ONLY' for case in report['cases'])
        report['input_fail_count'] = len(report['cases']) - report['input_pass_count']
        support.write_json(args.evidence / 'matrix.json', report)
    print(json.dumps({key: report[key] for key in ('status', 'input_pass_count', 'input_fail_count',
                                                 'elapsed_seconds', 'product_acceptance')}, sort_keys=True))
    if failure is not None:
        raise failure
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--source-commit', required=True)
    diagnose(parser.parse_args(argv))


if __name__ == '__main__':
    main()
