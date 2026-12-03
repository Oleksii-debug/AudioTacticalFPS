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
import xml.etree.ElementTree as ET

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
        'tests/ui/test_res13_main_menu_caption_coverage.py',
    ),
    'loopback': (
        'tests/packaging/test_local_model_setup.py',
        'tests/packaging/test_local_qwen3_setup.py',
    ),
}
MIXED = (
    'tests/ui/test_keyboard_labels.py',
    'tests/ui/test_main_menu_language.py',
)
PLATFORM_MANIFEST_SHA256 = '1fc7a3bc8af71da0125464310d5d02b75e5a3fa239d266e2606fcf8925c458aa'
PLATFORM_MANIFEST = CONTROL / 'carr-library/tests/res09_qwen3_installed_platform_cases.json'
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
    modules = [path for group in GROUPS.values() for path in group] + list(MIXED)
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


def platform_inventory():
    raw = PLATFORM_MANIFEST.read_bytes()
    require(len(raw) <= 64 * 1024 and hashlib.sha256(raw).hexdigest() == PLATFORM_MANIFEST_SHA256,
            'The exact native-platform obligation manifest changed.')
    manifest = json.loads(raw)
    require(manifest.get('schema') == 1
            and manifest.get('kind') == 'qwen3-installed-exact-platform-obligations'
            and manifest.get('product') == PRODUCT
            and manifest.get('groups', {}).get('mixed') == list(MIXED),
            'The native-platform product or module identity changed.')
    contract = manifest['mixed_platform']
    nodes = contract['node_ids']
    require(len(nodes) == len(set(nodes)) == 39
            and all(any(node.startswith(suite + '::') for suite in MIXED) for node in nodes),
            'The full39 native/portable node inventory changed.')
    require(contract['linux']['expected_passed'] == 37
            and contract['linux']['expected_skipped'] == 2
            and len(contract['linux']['expected_skip_ids']) == 2
            and set(contract['linux']['expected_skip_ids']) == set(contract['linux']['expected_skip_reasons'])
            and contract['windows'] == dict(expected_skip_ids=[], expected_skip_reasons={},
                                            expected_passed=39, expected_skipped=0),
            'The explicit platform obligations changed.')
    return manifest


def platform_name():
    require(sys.platform in ('linux', 'win32'), 'Only the reviewed Linux/Windows platforms are admitted.')
    return 'windows' if sys.platform == 'win32' else 'linux'


def file_observation(path, maximum=MAX_LOG):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= maximum,
            'An original source evidence file is absent, aliased or oversized.')
    raw = path.read_bytes()
    require(len(raw) <= maximum, 'An original source evidence file grew beyond its bound.')
    return raw, dict(path=path.name, bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())


def validate_mixed_junit(raw, suite, platform_name, manifest, returncode):
    """Admit only the complete, reviewed native-platform obligations."""
    if type(returncode) is not int or returncode != 0:
        raise AssertionError("The complete mixed module did not exit successfully.")
    if type(raw) is not bytes or not raw or len(raw) > 256 * 1024:
        raise AssertionError("The original mixed JUnit is absent or exceeds its bound.")
    contract = manifest["mixed_platform"]
    if platform_name not in ("linux", "windows") or suite not in manifest["groups"]["mixed"]:
        raise AssertionError("Unexpected platform-obligation scope.")
    expected = {node for node in contract["node_ids"] if node.startswith(suite + "::")}
    skipped = set(contract[platform_name]["expected_skip_ids"]) & expected
    root = ET.fromstring(raw)
    if root.tag not in ("testsuites", "testsuite"):
        raise AssertionError("Unexpected JUnit document.")
    if any(True for _ in root.iter("failure")) or any(True for _ in root.iter("error")):
        raise AssertionError("A mixed-platform case failed or errored.")
    rows = []
    classname = suite[:-3].replace("/", ".")
    for case in root.iter("testcase"):
        if case.get("classname") != classname or not case.get("name"):
            raise AssertionError("A mixed case has the wrong source identity.")
        node = suite + "::" + case.attrib["name"]
        skips = case.findall("skipped")
        if len(skips) > 1 or any(item.get("type") != "pytest.skip" for item in skips):
            raise AssertionError("XFAIL or malformed skip evidence is not a platform obligation.")
        rows.append(dict(nodeid=node, status="SKIPPED" if skips else "PASSED",
                         skip_reason=skips[0].get("message", "") if skips else None))
    if (len(rows) != len(expected) or len({row["nodeid"] for row in rows}) != len(rows)
            or {row["nodeid"] for row in rows} != expected):
        raise AssertionError("The complete mixed module omitted, duplicated or added a node.")
    if {row["nodeid"] for row in rows if row["status"] == "SKIPPED"} != skipped:
        raise AssertionError("The actual native-platform skip set differs from the reviewed set.")
    for row in rows:
        if row["status"] == "SKIPPED" and row["skip_reason"] != contract[platform_name]["expected_skip_reasons"][row["nodeid"]]:
            raise AssertionError("The exact native-platform skip reason changed.")
    return dict(status="PASS", suite=suite, passed=len(rows) - len(skipped),
                failed=0, skipped=len(skipped), pytest_exit=returncode, node_results=rows)

def run_mixed_worker(project, evidence, manifest, report, index):
    """Use the shipped runner's offline child and native-family owner unchanged."""
    suite = manifest["groups"]["mixed"][index]
    report["required_suites"] = [suite]
    report["network_scope"] = "OFFLINE"
    path = project / "scripts/ci_check.py"
    spec = importlib.util.spec_from_file_location("_qwen3_installed_required_runner", path)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    if runner.ROOT.resolve(strict=True) != project:
        raise AssertionError("Required-process runner has the wrong source root.")
    environment = dict(os.environ)
    for name in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH", "CARR_CI_ALLOW_LOOPBACK"):
        environment.pop(name, None)
    environment.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
                       PYTHONPATH=os.pathsep.join((str(project / "src"), str(project))),
                       PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1",
                       ORT_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_TELEMETRY="1",
                       HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", DO_NOT_TRACK="1")
    junit = evidence / ("mixed-" + str(index) + "-junit.xml")
    temporary = evidence / ("mixed-" + str(index) + "-pytest")
    if junit.exists() or temporary.exists():
        raise AssertionError("Each complete mixed module requires fresh evidence paths.")
    command = [sys.executable, "-B", "-X", "utf8", "-c",
               "REQUIRE_ALL_COLLECTED = True\n" + runner.PYTEST_CHILD,
               "offline", "source", str(project), "-o", "addopts=",
               "-o", "xfail_strict=true", "-o", "faulthandler_timeout=120",
               "-o", "junit_family=xunit2", "-vv", "--durations=5",
               "--junitxml", str(junit), "--basetemp", str(temporary),
               "--", str(project / suite)]
    report["command"] = command
    # The original helper retains its private output spools and native family
    # until settlement, including an exited leader and surviving descendants.
    returncode = runner._run_test_process(command, env=environment, cwd=project)
    report["pytest_exit"] = returncode
    if junit.stat().st_size > 256 * 1024:
        raise AssertionError("Original mixed JUnit exceeds its read bound.")
    raw = junit.read_bytes()
    report["junit"] = dict(path=junit.name, bytes=len(raw),
                           sha256=hashlib.sha256(raw).hexdigest())
    row = validate_mixed_junit(raw, suite, platform_name(), manifest, returncode)
    report["module_results"] = [row]
    report.update(status="PASS", modules=1, passed=row["passed"], failed=0,
                  skipped=row["skipped"])


def mixed_worker_main(product, evidence, control_commit, index):
    report = dict(schema=1, phase='mixed-worker', status='FAIL', index=index,
                  application_build_install='NOT_RUN', model_download='NOT_RUN')
    primary = None
    try:
        report['identity_before'] = identity(product, control_commit)
        run_mixed_worker(product / 'carr-library', evidence, platform_inventory(), report, index)
    except BaseException as error:
        primary = error
    finally:
        try:
            report['identity_after'] = identity(product, control_commit)
            require(report['identity_after'] == report.get('identity_before'),
                    'The mixed-worker source changed during execution.')
        except BaseException as error:
            primary = retain(primary, error, 'Mixed-worker source identity')
        if primary is not None:
            report.update(status='FAIL', error=type(primary).__name__ + ': ' + str(primary),
                          notes=list(getattr(primary, '__notes__', ())))
        try:
            with (evidence / ('mixed-' + str(index) + '-worker.json')).open('x', encoding='utf-8', newline='\n') as stream:
                json.dump(report, stream, ensure_ascii=True, indent=2, allow_nan=False)
                stream.write('\n')
            print('QWEN3_INSTALLED_MIXED_WORKER ' + json.dumps(report, ensure_ascii=True, allow_nan=False), flush=True)
        except BaseException as error:
            primary = retain(primary, error, 'Mixed-worker evidence')
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return 0


def verify_mixed_record(evidence, manifest, before, worker):
    index, suite = worker['index'], worker['suite']
    raw, observed = file_observation(evidence / ('mixed-' + str(index) + '.log'))
    require(observed == worker['log'] and worker['exit_code'] == 0,
            'The original mixed-worker log or process result changed.')
    raw, observed = file_observation(evidence / ('mixed-' + str(index) + '-worker.json'), 256 * 1024)
    require(observed == worker['receipt'], 'The original mixed-worker receipt changed.')
    child = json.loads(raw)
    require(child.get('status') == 'PASS' and child.get('phase') == 'mixed-worker'
            and child.get('index') == index and child.get('required_suites') == [suite]
            and child.get('identity_before') == before and child.get('identity_after') == before,
            'The complete mixed worker or exact source identity failed.')
    raw, observed = file_observation(evidence / ('mixed-' + str(index) + '-junit.xml'), 256 * 1024)
    require(child.get('junit') == observed, 'Original mixed JUnit changed after worker admission.')
    row = validate_mixed_junit(raw, suite, platform_name(), manifest, child.get('pytest_exit'))
    require(child.get('module_results') == [row], 'The worker verdict differs from complete original JUnit.')
    return row


def run_mixed(product, evidence, control_commit, before):
    manifest = platform_inventory()
    report = dict(status='FAIL', required_modules=list(MIXED), network_scope='OFFLINE',
                  workers=[], results=[])
    primary = None
    for index, suite in enumerate(MIXED):
        worker = dict(index=index, suite=suite, status='FAIL')
        report['workers'].append(worker)
        try:
            require(identity(product, control_commit) == before, 'Source changed before a complete mixed worker.')
            command = [str(Path(sys.executable).absolute()), '-I', '-B', '-X', 'utf8',
                       str(Path(__file__).resolve()), '--product', str(product),
                       '--control-commit', control_commit, '--evidence', str(evidence),
                       '--mixed-suite', str(index)]
            worker['command'] = command
            log = evidence / ('mixed-' + str(index) + '.log')
            # The child uses the unchanged runner's complete-module offline
            # policy,600-second native-family owner and settled output spools.
            # No outer subprocess deadline can unwind that retained owner.
            with log.open('xb') as stream:
                result = subprocess.run(command, cwd=product / 'carr-library',
                    stdout=stream, stderr=subprocess.STDOUT, check=False)
            worker['exit_code'] = result.returncode
            raw, worker['log'] = file_observation(log)
            sys.stdout.buffer.write(raw)
            sys.stdout.buffer.flush()
            _, worker['receipt'] = file_observation(evidence / ('mixed-' + str(index) + '-worker.json'), 256 * 1024)
            row = verify_mixed_record(evidence, manifest, before, worker)
            require(identity(product, control_commit) == before, 'Source changed during a complete mixed worker.')
            report['results'].append(row)
            worker['status'] = 'PASS'
        except BaseException as error:
            worker['error'] = type(error).__name__ + ': ' + str(error)
            primary = retain(primary, error, 'Complete mixed module ' + suite)
            if isinstance(error, (KeyboardInterrupt, SystemExit)):
                break
    expected = manifest['mixed_platform'][platform_name()]
    report.update(passed=sum(r['passed'] for r in report['results']),
                  skipped=sum(r['skipped'] for r in report['results']),
                  expected_skip_ids=expected['expected_skip_ids'],
                  expected_skip_reasons=expected['expected_skip_reasons'])
    if primary is None:
        try:
            require(len(report['results']) == 2 and report['passed'] == expected['expected_passed']
                    and report['skipped'] == expected['expected_skipped'],
                    'Complete mixed-platform obligations did not finish.')
            report['status'] = 'PASS'
        except BaseException as error:
            primary = error
    return report, primary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--product', required=True, type=Path)
    parser.add_argument('--control-commit', required=True)
    parser.add_argument('--evidence', required=True, type=Path)
    parser.add_argument('--mixed-suite', type=int, choices=(0, 1))
    args = parser.parse_args(argv)
    product, evidence = args.product.resolve(strict=True), args.evidence.resolve(strict=True)
    require(not product.is_relative_to(CONTROL) and not CONTROL.is_relative_to(product),
            'Use separate product and control checkouts.')
    require(not any(evidence.is_relative_to(root) or root.is_relative_to(evidence)
                    for root in (product, CONTROL)), 'Evidence must remain outside both checkouts.')
    if args.mixed_suite is not None:
        return mixed_worker_main(product, evidence, args.control_commit, args.mixed_suite)
    report = dict(schema=1, kind='qwen3-installed-source-qualification', status='FAIL',
                  product_expected=PRODUCT, modules_expected={**GROUPS, 'mixed': MIXED}, groups={},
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
        if not isinstance(primary, (KeyboardInterrupt, SystemExit)):
            mixed, failure = run_mixed(product, evidence, args.control_commit, report['identity_before'])
            report['groups']['mixed'] = mixed
            if failure is not None:
                primary = retain(primary, failure, 'Mixed native-platform group')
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
        manifest = platform_inventory()
        mixed = report['groups']['mixed']
        mixed_rows = [verify_mixed_record(evidence, manifest, report['identity_before'], row)
                      for row in mixed['workers']]
        require(mixed['status'] == 'PASS' and mixed_rows == mixed['results'],
                'Final mixed-platform evidence changed.')
        complete.extend(mixed_rows)
        expected = manifest['mixed_platform'][platform_name()]
        require(sum(row['skipped'] for row in complete) == expected['expected_skipped'],
                'An unreviewed skip entered final acceptance.')
        require(len(complete) == 8 and len({row['suite'] for row in complete}) == 8,
                'The complete source inventory did not finish.')
        report.update(status='PASS', modules=8, passed=sum(r['passed'] for r in complete),
                      failed=0, skipped=expected['expected_skipped'],
                      platform_skip_obligations=expected, strict_groups_skipped=0)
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
