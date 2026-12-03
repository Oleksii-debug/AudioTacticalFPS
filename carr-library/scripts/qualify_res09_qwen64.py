"""Run 64 public Qwen translations from 32 pairs against one owned pinned runtime.

No application installation, distribution build, credentials or private library
are used. APPLICATION_PATH_PASS is deliberately not a linguistic quality verdict.
"""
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
import subprocess
import sys
from threading import Event
from time import monotonic
from types import SimpleNamespace

PRODUCT_COMMIT = '151c05e14ad5a0a75da7a3286c5ba9804e9cb3e1'
PRODUCT_TREE = '8c323afbca5249e9065c9db45b605db93c450c3b'
PRODUCT_SOURCE = '40a55a68e9c79778dbc0ba639e64a004b87e3378'
DIRECTIONS = ('en-uk', 'uk-en')
MAX_INFERENCE_SECONDS = 7200
MAX_EVIDENCE_BYTES = 128 * 1024**2
SOURCE_MODULES = (
    'tests/packaging/test_local_model_setup.py',
    'tests/loopback/test_translation_qwen_adapter.py',
    'tests/assistant/test_res09_quality_cases.py',
    'tests/assistant/test_res09_quality_capture.py',
    'tests/assistant/test_res09_quality_literal_slices.py',
)
LOOPBACK_MODULES = frozenset(SOURCE_MODULES[:2])
SOURCE_PATHS = ('src', 'bootstrap', 'packaging', 'scripts', 'tests', 'pyproject.toml')
SUITE_VERDICT = re.compile(
    r'(PASS|FAIL): (tests/[^:]+): junit_passed=(\d+), failed=(\d+), '
    r'skipped=(\d+), pytest_exit=(\d+), elapsed_seconds=([0-9.]+)')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def save(path, value):
    with path.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def git(root, *arguments):
    return subprocess.check_output(
        ['git', '-C', str(root), *arguments], text=True, encoding='utf-8').strip()


def source_identity(root, commit, *, product=False):
    root = root.resolve(strict=True)
    require(bool(re.fullmatch('[0-9a-f]{40}', commit)), 'An immutable source commit is required.')
    require(git(root, 'rev-parse', 'HEAD') == commit, 'Source checkout identity changed.')
    tree = git(root, 'rev-parse', 'HEAD^{tree}')
    if product:
        require((commit, tree) == (PRODUCT_COMMIT, PRODUCT_TREE), 'Wrong selected product source.')
        require(git(root, 'rev-parse', 'HEAD:carr-library/src') == PRODUCT_SOURCE,
                'Product implementation tree changed.')
    paths = tuple('carr-library/' + part for part in SOURCE_PATHS)
    require(not git(root, 'status', '--porcelain=v1', '--untracked-files=all', '--ignored',
                    '--', *paths), 'Executable source includes changed, extra or ignored files.')
    require(not list(metadata.distributions(name='universal-research-library')),
            'The application must remain uninstalled.')
    return dict(commit=commit, tree=tree, clean=True, application_installed=False)


def checked_file(root, path):
    path = path.resolve(strict=True)
    relative = path.relative_to(root).as_posix()
    raw = path.read_bytes()
    blob = sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()
    require(git(root, 'rev-parse', 'HEAD:' + relative) == blob,
            'Imported source bytes differ from Git: ' + relative)
    return digest(raw)


def bind_imports(product):
    """Admit only exact source packages; never adopt an installed application."""
    app = product / 'carr-library'
    for name in ('carr_library', 'bootstrap'):
        require(name not in sys.modules and importlib.util.find_spec(name) is None,
                'An ambient application package was present before source admission.')
    sys.path[:0] = [str(app / 'src'), str(app), str(app / 'scripts')]


def loaded_origins(product):
    prefixes = {'carr_library': product / 'carr-library/src/carr_library',
                'bootstrap': product / 'carr-library/bootstrap'}
    result = {}
    for name, module in tuple(sys.modules.items()):
        package = next((key for key in prefixes if name == key or name.startswith(key + '.')), None)
        if package is None:
            continue
        expected = prefixes[package]
        filename = getattr(module, '__file__', None)
        if filename is None:
            wanted = expected.joinpath(*name.split('.')[1:]).resolve(strict=True)
            paths = tuple(Path(p).resolve(strict=True) for p in getattr(module, '__path__', ()))
            require(paths == (wanted,), 'Namespace origin differs from exact source: ' + name)
            require(git(product, 'cat-file', '-t', 'HEAD:' + wanted.relative_to(product).as_posix()) == 'tree',
                    'Namespace directory is outside the committed inventory.')
            result[name] = dict(namespace=str(wanted.relative_to(product)))
        else:
            path = Path(filename).resolve(strict=True)
            require(path.is_relative_to(expected), 'Loaded application module is outside selected source.')
            result[name] = dict(path=path.relative_to(product).as_posix(),
                                sha256=checked_file(product, path))
    return result


def read_json(path, maximum=8 * 1024**2):
    require(path.is_file() and not path.is_symlink(), 'Evidence must be a regular file.')
    raw = path.read_bytes()
    require(0 < len(raw) <= maximum, 'Evidence exceeded its byte bound.')
    return raw, json.loads(raw)


def verify_corpus(output, quality, *, endpoint, protocol, model):
    """Recheck the complete exported corpus and every retained wire response."""
    _, report = read_json(output / 'runtime-evidence.json')
    require(report.get('schema') == 'res09-qwen-runtime-probe/1'
            and report.get('status') == 'APPLICATION_PATH_PASS'
            and report.get('source_commit') == PRODUCT_COMMIT
            and report.get('endpoint') == endpoint and report.get('protocol') == protocol
            and report.get('model_alias') == model
            and report.get('model_identity') == 'NOT_ATTESTED_BY_API'
            and report.get('linguistic_quality') == 'NOT_REVIEWED',
            'The actual full-corpus probe did not pass its execution contract.')
    rows = report.get('directions')
    require(type(rows) is list and [r.get('direction') for r in rows] == list(DIRECTIONS),
            'Both complete directions must execute exactly once.')
    require(len(quality.CASES) == 32, 'The frozen public corpus inventory changed.')
    observed = []
    for row in rows:
        direction = row['direction']
        language = direction.split('-')[0]
        folder = output / direction
        require(row.get('status') == 'APPLICATION_PATH_PASS' and type(row.get('cases')) is int
                and row['cases'] == 32, 'A four-case or partial run cannot qualify the full corpus.')
        require(type(row.get('seconds')) in (int, float) and math.isfinite(row['seconds'])
                and row['seconds'] >= 0, 'Missing actual elapsed time.')
        require(type(row.get('accepted_before_reopen')) is int and row['accepted_before_reopen'] > 0,
                'No real durable response was accepted before reopening.')
        original = quality.render_cases(language).encode('utf-8')
        require((folder / 'export/original.txt').read_bytes() == original
                and row.get('source_sha256') == digest(original), 'The frozen original changed.')
        _, document = read_json(folder / 'export/structured-translation.json')
        require(type(document.get('documents')) is list and len(document['documents']) == 1,
                'Unexpected exported document inventory.')
        sections = document['documents'][0]['sections']
        require(''.join(section['text'] for section in sections).encode('utf-8') == original,
                'Exported source sections do not match the frozen corpus.')
        require(''.join(section['translated'] for section in sections).encode('utf-8')
                == (folder / 'export/translated.txt').read_bytes(),
                'The translated export differs from its source-bound sections.')
        review_raw, review = read_json(folder / 'quality-review.json')
        require(digest(review_raw) == row.get('review_sha256'), 'The review bytes changed.')
        require(review == quality.collect_review(sections, language),
                'The retained review is not the complete source-bound actual output.')
        require([case['id'] for case in review['cases']] == [case[0] for case in quality.CASES],
                'The review omitted, duplicated or reordered a frozen case.')
        calls = row.get('calls')
        require(type(calls) is list and len(calls) > 1
                and calls[0].get('method') == 'GET' and calls[0].get('route') == '/v1/models',
                'Missing actual model declaration response.')
        require(type(row.get('translation_posts')) is int
                and row['translation_posts'] == len(calls) - 1, 'Incomplete actual request inventory.')
        expected_files = {'response-' + str(i) + '.json' for i in range(1, len(calls) + 1)}
        require({path.name for path in folder.glob('response-*.json')} == expected_files,
                'Raw response inventory differs from the observed calls.')
        for index, call in enumerate(calls, 1):
            raw, response = read_json(folder / ('response-' + str(index) + '.json'), 1024 * 1024)
            require(digest(raw) == call.get('response_sha256'), 'A raw model response changed.')
            if index > 1:
                require(call.get('method') == 'POST' and call.get('route') == '/completion'
                        and re.fullmatch('[0-9a-f]{64}', call.get('request_sha256', ''))
                        and re.fullmatch('[0-9a-f]{64}', call.get('source_sha256', '')),
                        'A translation call is not bound to its actual request and source.')
                require(all(type(response.get(name)) is int and response[name] > 0
                            for name in ('tokens_evaluated', 'tokens_predicted')),
                        'The original native token counts were not retained.')
        observed.append(dict(direction=direction, cases=32, translation_posts=len(calls) - 1,
                             seconds=row['seconds'], review_sha256=digest(review_raw)))
    return dict(status='APPLICATION_PATH_PASS', cases=64, directions=observed,
                linguistic_quality='NOT_REVIEWED', semantic_review='NOT_RUN', fluency_review='NOT_RUN')


def evidence_inventory(root):
    result, total = {}, 0
    for path in sorted(root.rglob('*')):
        require(not path.is_symlink(), 'Evidence must not contain aliases.')
        if path.is_dir():
            continue
        require(path.is_file(), 'Unexpected evidence entry.')
        raw = path.read_bytes()
        total += len(raw)
        require(len(result) < 4096 and total <= MAX_EVIDENCE_BYTES, 'Evidence inventory exceeded its bound.')
        result[path.relative_to(root).as_posix()] = dict(bytes=len(raw), sha256=digest(raw))
    return result


def run_owned_corpus(setup, invoke, report, runtime):
    """Retain both child and server ownership through every callback failure."""
    from carr_library.audio.capture_process import wait_for_cleanup
    from carr_library.audio.capture_types import AudioCleanupPending
    stopped = Event()
    entered = False
    callback_failure = None
    def ready(info):
        nonlocal entered, callback_failure
        try:
            require(not entered, 'The owned server callback ran more than once.')
            entered = True
            require(type(info.get('pid')) is int and info['pid'] > 0
                    and info.get('endpoint') == setup.ENDPOINT
                    and info.get('model_alias') == setup.MODEL
                    and info.get('source_lock_sha256') == setup.LOCK_SHA256,
                    'The runtime owner differs from the exact prepared runtime.')
            report['owned_server'] = info
            invoke()
        except BaseException as error:
            callback_failure = error
            if isinstance(error, AudioCleanupPending):
                # This operation worker must not release the server/runtime
                # scopes while its actual corpus child still owns resources.
                try:
                    wait_for_cleanup(error)
                except BaseException as secondary:
                    error.add_note('Corpus cleanup wait also reported: ' + str(secondary))
            raise
        finally:
            stopped.set()
    try:
        result = setup.run(runtime / setup.MANIFEST, cancelled=stopped.is_set, on_ready=ready,
            diagnostics=lambda raw: (Path(report['output']) / 'owned-server.log').write_bytes(raw))
    except BaseException as secondary:
        if callback_failure is not None and secondary is not callback_failure:
            callback_failure.add_note('Server cleanup or diagnostics also failed: ' + str(secondary))
            raise callback_failure from secondary
        raise
    if callback_failure is not None:
        raise callback_failure
    require(entered and stopped.is_set() and result == dict(
        status='STOPPED', endpoint=setup.ENDPOINT, owned_family_stopped=True),
        'The pinned native server family did not complete and settle.')
    report['shutdown'] = result


def run_worker(args, product, control):
    import res09_qwen_runtime_probe as probe
    import res09_quality_cases as quality
    from carr_library.assistant import translation_qwen
    for module in (probe, quality, sys.modules['res09_local_runtime_probe']):
        checked_file(product, Path(module.__file__))
    try:
        result = probe.run(SimpleNamespace(product=product, source_commit=PRODUCT_COMMIT,
            origin='http://127.0.0.1:18089', output=args.output, direction='both', case=None,
            allow_loopback=True))
        require(result['status'] == 'APPLICATION_PATH_PASS', 'Full-corpus execution did not complete.')
        summary = verify_corpus(args.output, quality, endpoint='http://127.0.0.1:18089',
            protocol=translation_qwen.PROTOCOL, model=translation_qwen.MODEL)
        origins = loaded_origins(product)
        source_identity(product, PRODUCT_COMMIT, product=True)
        source_identity(control, args.control_commit)
        save(args.output / 'worker-result.json', dict(summary=summary, module_origins=origins))
        print(json.dumps(summary, ensure_ascii=True))
    except BaseException as error:
        if args.output.is_dir():
            try:
                save(args.output / 'worker-error.json', dict(type=type(error).__name__, message=str(error)))
            except BaseException as secondary:
                error.add_note('Worker error record also failed: ' + str(secondary))
        raise


def run_runtime(args, product, control):
    require(sys.platform == 'win32' and sys.version_info[:3] == (3, 11, 18)
            and args.allow_public_runtime, 'This lane requires explicit pinned Windows public-runtime preparation.')
    require(args.runtime is not None, 'An independent new runtime directory is required.')
    runtime = args.runtime.resolve()
    require(not runtime.exists() and runtime != args.output
            and not any(runtime.is_relative_to(root) or root.is_relative_to(runtime)
                        for root in (product, control, args.output)),
            'The runtime must be new and separate from source and evidence.')
    args.output.mkdir(parents=True, exist_ok=False)
    report = dict(schema='res09-qwen64-source-runtime/1', status='FAIL', output=str(args.output),
        source_commit=PRODUCT_COMMIT, source_tree=PRODUCT_SOURCE, product_tree=PRODUCT_TREE,
        control_commit=args.control_commit, python=sys.version, platform=sys.platform,
        application_installed=False, application_build='NOT_RUN', installed_desktop='NOT_RUN',
        nvda='NOT_RUN', server_egress='NOT_OS_SANDBOXED', linguistic_quality='NOT_REVIEWED')
    started, failure = monotonic(), None
    try:
        path = product / 'carr-library/packaging/setup_local_model.py'
        report['setup_sha256'] = checked_file(product, path)
        spec = importlib.util.spec_from_file_location('res09_qwen64_existing_setup', path)
        setup = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(setup)
        lock, raw = setup.inputs()
        report['source_lock_sha256'] = digest(raw)
        report['public_runtime_plan'] = setup.plan()
        save(args.output / 'source-lock.json', lock)
        before = monotonic()
        report['preparation'] = setup.prepare(runtime)
        report['preparation_seconds'] = round(monotonic() - before, 3)
        manifest = (runtime / setup.MANIFEST).read_bytes()
        (args.output / 'runtime-manifest.json').write_bytes(manifest)
        report['runtime_manifest_sha256'] = digest(manifest)
        from carr_library.audio.capture_process import run_process
        from carr_library.audio.capture_types import AudioBudget
        def invoke():
            command = [sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
                'worker', '--product', str(product), '--control-commit', args.control_commit,
                '--output', str(args.output / 'corpus')]
            save(args.output / 'worker-invocation.json', dict(command=command,
                timeout_seconds=MAX_INFERENCE_SECONDS, owned_tree=True))
            result = run_process(command, owned_tree=True, allow_failure=True,
                budget=AudioBudget(timeout=MAX_INFERENCE_SECONDS, max_output_bytes=MAX_EVIDENCE_BYTES,
                    max_log_bytes=8 * 1024**2, reserve_disk_bytes=256 * 1024**2,
                    max_staging_files=4096), watch=(args.output / 'corpus',))
            (args.output / 'worker.stdout').write_bytes(result.stdout)
            (args.output / 'worker.stderr').write_bytes(result.stderr)
            report['worker'] = dict(exit_code=result.returncode, seconds=result.elapsed,
                                  family_settled=True)
            require(result.returncode == 0, 'The actual full-corpus worker failed; retain all raw outputs.')
        run_owned_corpus(setup, invoke, report, runtime)
        import res09_quality_cases as quality
        from carr_library.assistant import translation_qwen
        report['corpus'] = verify_corpus(args.output / 'corpus', quality, endpoint=setup.ENDPOINT,
            protocol=translation_qwen.PROTOCOL, model=setup.MODEL)
        report['module_origins'] = loaded_origins(product)
        source_identity(product, PRODUCT_COMMIT, product=True)
        source_identity(control, args.control_commit)
        report['status'] = 'APPLICATION_PATH_PASS'
    except BaseException as error:
        failure = error
    report['seconds'] = round(monotonic() - started, 3)
    finish_report(args.output, report, failure)


def finish_report(output, report, failure=None):
    """Retain the first execution failure even when evidence finalization fails."""
    try:
        report['files'] = evidence_inventory(output)
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note('Evidence inventory also failed: ' + str(error))
    if failure is not None:
        report['status'] = 'FAIL'
        report['error'] = dict(type=type(failure).__name__, message=str(failure),
                               notes=getattr(failure, '__notes__', []))
    try:
        save(output / 'qualification.json', report)
    except BaseException as error:
        if failure is None:
            failure = error
        else:
            failure.add_note('Qualification record also failed: ' + str(error))
    if failure is not None:
        raise failure


def source_verdict(text):
    rows = SUITE_VERDICT.findall(text)
    require(len(rows) == len(SOURCE_MODULES)
            and {r[1] for r in rows} == set(SOURCE_MODULES), 'Source gate omitted or repeated a complete module.')
    require(all(r[0] == 'PASS' and int(r[2]) > 0 and r[3:6] == ('0', '0', '0') for r in rows),
            'Source gate contains a failure, skip, empty suite or nonzero exit.')
    return dict(modules=len(rows), passed=sum(int(r[2]) for r in rows), failed=0, skipped=0)


def run_source(args, product, control):
    args.output.mkdir(parents=True, exist_ok=False)
    report = dict(status='FAIL', source_commit=PRODUCT_COMMIT, control_commit=args.control_commit)
    failure = None
    try:
        tests = control / 'carr-library/tests/assistant/test_res09_qwen64_receiver.py'
        test_command = [sys.executable, '-I', '-B', '-X', 'utf8', str(tests), '--product', str(product)]
        test = subprocess.run(test_command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=180, check=False)
        (args.output / 'receiver-contracts.log').write_bytes(test.stdout)
        print(test.stdout.decode('utf-8', errors='replace'), end='')
        require(test.returncode == 0, 'Receiver source contracts failed.')
        environment = dict(os.environ)
        for name in ('PYTEST_ADDOPTS', 'PYTEST_PLUGINS', 'PYTHONPATH', 'CARR_CI_ALLOW_LOOPBACK'):
            environment.pop(name, None)
        environment.update(PYTHONDONTWRITEBYTECODE='1', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
        commands, output = [], bytearray()
        for loopback in (False, True):
            modules = tuple(path for path in SOURCE_MODULES if (path in LOOPBACK_MODULES) == loopback)
            command = [sys.executable, '-I', '-B', '-X', 'utf8',
                str(product / 'carr-library/scripts/ci_check.py'), '--jobs', '2',
                *(['--allow-loopback'] if loopback else []), *modules]
            commands.append(command)
        save(args.output / 'invocation.json', dict(commands=commands,
            cwd=str(product / 'carr-library'), receiver_contract_command=test_command))
        for index, command in enumerate(commands):
            result = subprocess.run(command, cwd=product / 'carr-library', env=environment,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    timeout=420, check=False)
            (args.output / ('source-contracts-' + str(index) + '.log')).write_bytes(result.stdout)
            output.extend(result.stdout)
            print(result.stdout.decode('utf-8', errors='replace'), end='')
            require(result.returncode == 0, 'The existing complete source contract gate failed.')
        report['source'] = source_verdict(output.decode('utf-8'))
        source_identity(product, PRODUCT_COMMIT, product=True)
        source_identity(control, args.control_commit)
        report['status'] = 'PASS'
    except BaseException as error:
        failure = error
    finish_report(args.output, report, failure)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=('source', 'runtime', 'worker'))
    parser.add_argument('--product', type=Path, required=True)
    parser.add_argument('--control-commit', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--runtime', type=Path)
    parser.add_argument('--allow-public-runtime', action='store_true')
    args = parser.parse_args(argv)
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            'Invoke this source receiver with -I -B -X utf8.')
    product = args.product.resolve(strict=True)
    control = Path(__file__).resolve().parents[2]
    args.output = args.output.resolve()
    require(product != control and not any(
        args.output.is_relative_to(root) or root.is_relative_to(args.output) for root in (product, control)),
        'Use separate product, control and evidence directories.')
    source_identity(product, PRODUCT_COMMIT, product=True)
    source_identity(control, args.control_commit)
    checked_file(control, Path(__file__))
    bind_imports(product)
    if args.phase == 'source':
        run_source(args, product, control)
    elif args.phase == 'runtime':
        run_runtime(args, product, control)
    else:
        require(args.runtime is None and not args.allow_public_runtime,
                'The probe worker cannot prepare or adopt a runtime.')
        run_worker(args, product, control)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
