"""Qualify the delivered FULL reader classifier, without installing anything.

Run with the selected bundle's Python -I -B. The unchanged historical 158 and
365 assertion oracles run against the installed package and real py3langid.
A separate -I -S process receives a byte-verified copy of the installed app and
filelock only, so absence of both classifiers is real, not an import mock. Its
synthetic PCM proves reader control flow, never a voice, playback or NVDA.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import importlib.metadata as metadata
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import traceback


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'scripts/fixtures/res02-langid-clauses-20261207.json'
FIXTURE_SHA256 = 'c779f7a60aeedea4737485ca2d37dcfc80f86381bd1490d873deefc69e89fa38'
MODEL_SHA256 = 'f4f4a2c3465ca1f081541037f9cac23021d68151c2f709c55ae5eedfca522963'
SCOPE = 'INSTALLED_FULL_READER_CLASSIFIER'
NETWORK_EVENTS = {'socket.connect', 'socket.getaddrinfo', 'socket.gethostbyname',
                  'socket.gethostbyaddr', 'socket.sendto', 'socket.sendmsg'}
INPUTS = (
    'scripts/windows_installed_reader_classifier.py',
    'scripts/res02_full_classifier_probe.py',
    'scripts/res02_full_reader_session_probe.py',
    'scripts/fixtures/res02-langid-clauses-20261207.json',
    'scripts/windows_automatic_ocr_smoke.py',
    'packaging/install_windows.py',
    'packaging/windows-semantic-roots.in',
    'packaging/windows-semantic-cp311.lock',
    'packaging/windows-semantic-sbom.cdx.json',
)
NEGATIVE_CHECKS = (
    'langid absent', 'py3langid absent', 'numpy absent',
    'py3langid distribution absent', 'installed filelock retained', 'actionable missing classifier',
    'missing classifier not cached', 'automatic session refuses missing classifier',
    'missing classifier makes no PCM request', 'missing classifier retains cursor',
    'missing classifier leaves no current PCM', 'explicit voice still renders',
    'explicit voice exact source', 'explicit voice advances only after completion',
    'explicit voice PCM removed', 'explicit voice needs no classifier',
)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def write_report(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def load_script(name):
    spec = importlib.util.spec_from_file_location('_res02_' + Path(name).stem, ROOT / name)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def network_guard():
    attempted = []

    class NetworkForbidden(RuntimeError):
        pass

    def deny(event, args):
        if event in NETWORK_EVENTS:
            attempted.append(event)
            raise NetworkForbidden('Network forbidden during installed classifier acceptance.')

    sys.addaudithook(deny)
    # These are intercepted before DNS or the operating-system connect call.
    def direct_connect():
        with socket.socket() as handle:
            handle.connect(('127.0.0.1', 9))

    for operation in (lambda: socket.getaddrinfo('localhost', 9), direct_connect):
        try:
            operation()
        except NetworkForbidden:
            pass
        else:
            raise AssertionError('The offline guard did not reject a network operation.')
    attempted.clear()
    return attempted


def git(*args):
    return subprocess.check_output(['git', '--no-replace-objects', *args], cwd=ROOT,
                                   timeout=15, text=True,
                                   env=dict(os.environ, GIT_NO_LAZY_FETCH='1',
                                            GIT_TERMINAL_PROMPT='0', GIT_ALLOW_PROTOCOL='')).strip()


def source_inputs(source):
    result = {}
    for name in INPUTS:
        path = ROOT / name
        expected = git('rev-parse', f'{source}:carr-library/{name}')
        require(git('hash-object', '--no-filters', str(path)) == expected,
                'Qualification input differs from the exact source: ' + name)
        result[name] = {'git_blob': expected, 'sha256': digest(path)}
    require(digest(FIXTURE) == FIXTURE_SHA256, 'The frozen historical corpus changed.')
    return result


def unchanged_application(source):
    # A committed qualifier may be added after a bundle was built. Admit that
    # inexpensive reuse only when every application/dependency byte is still
    # exactly the bundle's source; keep both Git identities in the receipt.
    git('diff', '--exit-code', source, '--', 'src', 'bootstrap', 'pyproject.toml',
        'packaging/windows-semantic-roots.in', 'packaging/windows-semantic-cp311.lock',
        'packaging/windows-semantic-sbom.cdx.json')


def verify_profile(bundle, manifest):
    """Bind the actual installed classifier to the reviewed FULL delivery files."""
    sbom = bundle / 'runtime-sbom.cdx.json'
    install = bundle / 'install.lock'
    require(digest(sbom) == manifest['files'].get('runtime-sbom.cdx.json') ==
            digest(ROOT / 'packaging/windows-semantic-sbom.cdx.json'),
            'The installed bundle does not carry the reviewed FULL SBOM.')
    require(digest(install) == manifest['files'].get('install.lock'),
            'The installed dependency lock differs from the bundle manifest.')
    full_lock = (ROOT / 'packaging/windows-semantic-cp311.lock').read_text('utf-8')
    roots = (ROOT / 'packaging/windows-semantic-roots.in').read_text('utf-8')
    installed_lock = install.read_text('utf-8')
    components = json.loads(sbom.read_text('utf-8'))['components']
    versions = {}
    for name, version in (('py3langid', '0.4.0'), ('numpy', '2.3.5'), ('filelock', '3.29.0')):
        require(re.search(r'^' + name + '==' + re.escape(version) + r'\s*$', roots, re.M),
                'The FULL roots do not select ' + name)
        require(any(row.get('name') == name and row.get('version') == version for row in components),
                'The FULL SBOM does not select ' + name)
        line = re.search(r'^' + name + '==' + re.escape(version) +
                         r' --hash=sha256:([a-f0-9]{64})$', installed_lock, re.M)
        block = re.search(r'^' + name + '==' + re.escape(version) +
                          r'(?=\s|$).*?(?=^[A-Za-z0-9_.-]+==|\Z)', full_lock, re.M | re.S)
        require(line is not None and block is not None and line[1] in
                re.findall(r'--hash=sha256:([a-f0-9]{64})', block[0]),
                'The actual installed wheel is outside the reviewed FULL lock: ' + name)
        distribution = metadata.distribution(name)
        require(distribution.version == version, 'The installed version differs: ' + name)
        actual = Path(distribution.locate_file(name + '/__init__.py')).resolve(strict=True)
        require(actual.is_relative_to(bundle / '.venv/Lib/site-packages'),
                'The selected dependency is outside this installed environment: ' + name)
        spec = importlib.util.find_spec(name)
        require(spec is not None and Path(spec.origin).resolve(strict=True) == actual,
                'A different module shadows the installed dependency: ' + name)
        versions[name] = {'version': version, 'wheel_sha256': line[1], 'origin': str(actual)}
    require(importlib.util.find_spec('langid') is None, 'Legacy LangID must be absent in FULL.')
    require('CARR_OCR_LANGUAGE_DETECTOR_DIR' not in os.environ,
            'The installed detector must not be overridden by an external asset directory.')
    return {'name': 'FULL', 'versions': versions, 'sbom_sha256': digest(sbom),
            'install_lock_sha256': digest(install), 'legacy_langid': 'ABSENT'}


def installed_origins(package_root):
    hashes = {}
    for name, module in tuple(sys.modules.items()):
        if name != 'carr_library' and not name.startswith('carr_library.'):
            continue
        relative = Path(*name.split('.')[1:])
        filename = getattr(module, '__file__', None)
        if filename is None:
            require([Path(p).resolve() for p in module.__path__] == [package_root / relative],
                    'Namespace outside the admitted package: ' + name)
            continue
        relative = relative / '__init__.py' if hasattr(module, '__path__') else relative.with_suffix('.py')
        actual = Path(filename).resolve(strict=True)
        require(actual == package_root / relative, 'Module outside the admitted package: ' + name)
        require(digest(actual) == digest(ROOT / 'src/carr_library' / relative),
                'Executed installed module differs from the exact source: ' + name)
        hashes[name] = digest(actual)
    return hashes


def snapshot_tree(root):
    files, size = {}, 0
    for path in sorted(root.rglob('*')):
        require(not path.is_symlink() and path.resolve().is_relative_to(root.resolve()),
                'The isolated classifier control does not admit links.')
        if path.is_file() and '__pycache__' not in path.parts:
            size += path.stat().st_size
            require(size <= 128 * 1024 ** 2 and len(files) < 12000,
                    'The copied application exceeds its qualification bound.')
            files[path.relative_to(root).as_posix()] = digest(path)
    return files


def negative_control(copy_root, report_path):
    """Execute real missing-component behavior using copied installed bytes."""
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode,
            'The missing-component child requires -I -S -B.')
    require(not any('site-packages' in str(path).lower() for path in sys.path),
            'The no-site child retained an installed dependency search path.')
    require(not any(name == 'carr_library' or name.startswith('carr_library.') for name in sys.modules),
            'The negative child already loaded application code.')
    before = snapshot_tree(copy_root)
    require(set(p.split('/')[0] for p in before) ==
            {'carr_library', 'filelock', 'filelock-3.29.0.dist-info'},
            'The isolated control may contain only the installed app and filelock.')
    sys.path.insert(0, str(copy_root))
    attempted = network_guard()
    checks = []

    def check(label, condition):
        require(condition, label)
        checks.append(label)

    for name in ('langid', 'py3langid', 'numpy'):
        check(name + ' absent', importlib.util.find_spec(name) is None)
    try:
        metadata.distribution('py3langid')
    except metadata.PackageNotFoundError:
        check('py3langid distribution absent', True)
    else:
        raise AssertionError('A classifier distribution remained discoverable.')
    check('installed filelock retained', metadata.version('filelock') == '3.29.0')
    oracle = load_script('scripts/res02_full_reader_session_probe.py')
    routing = oracle.language_routing
    source = json.loads(FIXTURE.read_text('utf-8'))['records'][0]['mixed_source']
    missing = 'Automatic language switching needs the local LangID component. '
    missing += 'Use an explicitly selected voice to continue reading.'
    try:
        routing.detect_language(source)
    except ValueError as exc:
        check('actionable missing classifier', str(exc) == missing)
    else:
        raise AssertionError('The absent classifier was silently substituted.')
    check('missing classifier not cached', routing._ranker.cache_info().currsize == 0)
    with tempfile.TemporaryDirectory(prefix='res02-missing-session-') as name:
        root = Path(name)
        engine = oracle.SyntheticEngine()
        session = oracle.SpeechSession(root, source, oracle.SpeechSettings('fixture:en', 'en'),
            oracle.SpeechSelection(0, len(source)), registry=engine,
            language_voices=(oracle.SpeechSettings('fixture:uk', 'uk'),), temporary_parent=root)
        try:
            try:
                session.render_next()
            except ValueError as exc:
                check('automatic session refuses missing classifier', str(exc) == missing)
            else:
                raise AssertionError('Automatic reading silently synthesized without its classifier.')
            check('missing classifier makes no PCM request', engine.calls == [])
            check('missing classifier retains cursor', session.cursor == 0)
            check('missing classifier leaves no current PCM', session.current is None)
        finally:
            session.close()
        explicit_source = 'The reader preserves the original document and exact reading position.'
        session = oracle.SpeechSession(root, explicit_source, oracle.SpeechSettings('fixture:en', 'en'),
            oracle.SpeechSelection(0, len(explicit_source)), registry=engine, temporary_parent=root)
        try:
            utterance = session.render_next()
            check('explicit voice still renders', (utterance.frames, utterance.sample_rate) == (800, 8000))
            check('explicit voice exact source', len(engine.calls) == 1 and engine.calls[0][0] == explicit_source)
            session.release(completed=True)
            check('explicit voice advances only after completion', session.cursor == len(explicit_source))
            check('explicit voice PCM removed', not utterance.path.exists())
            check('explicit voice needs no classifier', routing._ranker.cache_info().currsize == 0)
        finally:
            session.close()
    require(tuple(checks) == NEGATIVE_CHECKS, 'The complete missing-component scenario did not run.')
    origins = installed_origins(copy_root / 'carr_library')
    require(snapshot_tree(copy_root) == before, 'The copied installed inputs changed during the negative control.')
    require(not attempted, 'The offline negative control attempted network access.')
    report = {'status': 'PASS', 'scope': 'COPIED_INSTALLED_APPLICATION_MISSING_CLASSIFIER',
              'check_names': checks, 'checks': len(checks), 'copied_files': before,
              'executed_modules': origins, 'synthetic_pcm_only': True, 'ranker_mocks': False}
    write_report(report_path, report)
    return report


def validate_results(classifier, session, negative):
    require(classifier == {'checks': 158, 'passed': 158, 'failures': []},
            'The complete original 158 classifier assertions did not pass.')
    require(session == {'checks': 365, 'passed': 365, 'synthetic_pcm_only': True},
            'The complete original 365 reader-session assertions did not pass.')
    require(negative.get('status') == 'PASS' and negative.get('scope') ==
            'COPIED_INSTALLED_APPLICATION_MISSING_CLASSIFIER' and
            tuple(negative.get('check_names', ())) == NEGATIVE_CHECKS and
            negative.get('checks') == len(NEGATIVE_CHECKS) and negative.get('ranker_mocks') is False,
            'The real offline missing-component control did not pass.')


def qualify(args, report):
    require(os.name == 'nt' and sys.version_info[:2] == (3, 11),
            'Installed acceptance requires native Windows CPython 3.11.')
    require(sys.flags.isolated and sys.dont_write_bytecode and not sys.flags.optimize,
            'Use installed Python -I -B without disabling assertions.')
    bundle = args.bundle.resolve(strict=True)
    require(Path(sys.executable).resolve(strict=True) == (bundle / '.venv/Scripts/python.exe').resolve(strict=True),
            'Use the selected installed interpreter.')
    require(Path(sys.prefix).resolve(strict=True) == (bundle / '.venv').resolve(strict=True),
            'The interpreter prefix differs from the selected installed environment.')
    require((bundle / '.venv/.installation-complete').is_file(), 'The bundle is not fully installed.')
    probe_commit = args.probe_commit or args.source_commit
    require(re.fullmatch('[a-f0-9]{40}', args.source_commit) is not None and
            re.fullmatch('[a-f0-9]{40}', probe_commit) is not None and git('rev-parse', 'HEAD') == probe_commit,
            'Choose exact application and qualifier commits; checkout HEAD must be the qualifier.')
    unchanged_application(args.source_commit)
    inputs = source_inputs(probe_commit)
    verifier = load_script('packaging/install_windows.py')
    raw = verifier._read_metadata(bundle, bundle / 'bundle-manifest.json', verifier.MAX_MANIFEST)
    manifest = verifier._manifest(bundle, raw)
    require(manifest.get('source_commit') == args.source_commit and
            manifest.get('source_tree') == git('rev-parse', args.source_commit + '^{tree}'),
            'The bundle source and tree differ from the selected checkout.')
    report.update(source_commit=args.source_commit, source_tree=manifest['source_tree'],
                  probe_commit=probe_commit, probe_tree=git('rev-parse', 'HEAD^{tree}'),
                  bundle_manifest_sha256=sha256(raw).hexdigest(), inputs=inputs)
    attempted = network_guard()
    report['profile'] = verify_profile(bundle, manifest)
    import carr_library
    origin = load_script('scripts/windows_automatic_ocr_smoke.py')
    root = origin._installed_package_root(metadata.distributions(), carr_library.__file__, ROOT)
    require(root == bundle / '.venv/Lib/site-packages/carr_library', 'The package is outside this bundle.')
    before = snapshot_tree(root)
    inventory = json.loads((root / 'extract/ocr-language-detector.json').read_text('utf-8'))
    require(inventory['files']['py3langid/data/model.npz.xz']['sha256'] == MODEL_SHA256 and
            digest(root / 'extract/ocr-language-detector.json') ==
            digest(ROOT / 'src/carr_library/extract/ocr-language-detector.json'),
            'The installed classifier inventory differs from the reviewed source.')
    detector_dist = metadata.distribution('py3langid')
    detector_paths = {name: Path(detector_dist.locate_file(name)).resolve(strict=True)
                      for name in inventory['files']}
    detector_before = {name: digest(path) for name, path in detector_paths.items()}
    require(detector_before == {name: pin['sha256'] for name, pin in inventory['files'].items()},
            'The installed classifier differs from the pinned model and implementation.')
    report['detector_files'] = detector_before
    report['classifier'] = load_script('scripts/res02_full_classifier_probe.py').main(root, FIXTURE)
    report['reader_session'] = load_script('scripts/res02_full_reader_session_probe.py').main(FIXTURE)
    report['executed_modules'] = installed_origins(root)
    for name in ('carr_library.reader.language_routing', 'carr_library.reader.live_speech',
                 'carr_library.extract.language_detection'):
        require(name in report['executed_modules'], 'Required installed production code was not executed: ' + name)
    filelock_dist = metadata.distribution('filelock')
    filelock_root = Path(filelock_dist.locate_file('filelock')).resolve(strict=True)
    filelock_metadata = Path(filelock_dist.locate_file('filelock-3.29.0.dist-info')).resolve(strict=True)
    require(filelock_metadata.is_relative_to(bundle / '.venv/Lib/site-packages'),
            'The filelock distribution metadata is outside this installation.')
    filelock_before = snapshot_tree(filelock_root)
    metadata_before = snapshot_tree(filelock_metadata)
    with tempfile.TemporaryDirectory(prefix='res02-installed-missing-') as temporary:
        isolated = Path(temporary) / 'packages'
        isolated.mkdir()
        for package in (root, filelock_root, filelock_metadata):
            shutil.copytree(package, isolated / package.name, ignore=shutil.ignore_patterns('__pycache__'))
        expected = {**{'carr_library/' + name: value for name, value in before.items()},
                    **{'filelock/' + name: value for name, value in filelock_before.items()},
                    **{'filelock-3.29.0.dist-info/' + name: value for name, value in metadata_before.items()}}
        require(snapshot_tree(isolated) == expected, 'The isolated control differs from installed bytes.')
        negative_path = Path(temporary) / 'negative.json'
        command = [sys.executable, '-I', '-S', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
                   '--negative-copy', str(isolated), '--report', str(negative_path)]
        process = subprocess.run(command, timeout=60, capture_output=True, text=True, encoding='utf-8')
        print(process.stdout, end='', flush=True)
        print(process.stderr, end='', file=sys.stderr, flush=True)
        require(process.returncode == 0, 'The actual missing-component child failed.')
        negative = json.loads(negative_path.read_text('utf-8'))
        require(negative.get('copied_files') == expected, 'The negative child tested different application bytes.')
        # Keep the executed module identities, without duplicating thousands of copy hashes.
        negative.pop('copied_files')
        report['missing_component'] = negative
    validate_results(report['classifier'], report['reader_session'], report['missing_component'])
    require(snapshot_tree(root) == before and snapshot_tree(filelock_root) == filelock_before and
            snapshot_tree(filelock_metadata) == metadata_before,
            'The installed application or dependency changed during qualification.')
    require({name: digest(path) for name, path in detector_paths.items()} == detector_before,
            'The installed detector changed during qualification.')
    require(digest(bundle / 'bundle-manifest.json') == report['bundle_manifest_sha256'],
            'The bundle manifest changed during qualification.')
    require(source_inputs(probe_commit) == inputs, 'Qualification inputs changed during execution.')
    unchanged_application(args.source_commit)
    require(not attempted, 'The installed classifier attempted network access.')
    report.update(status='PASS', model_sha256=MODEL_SHA256, offline_audit='PASS',
                  installed_inputs_unchanged=True, ranker_mocks=False,
                  actual_classifier=True, actual_reader_session=True, synthetic_pcm_only=True,
                  acoustic_quality='NOT_RUN', native_playback='NOT_RUN', physical_keyboard='NOT_RUN', nvda='NOT_RUN')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path)
    parser.add_argument('--source-commit')
    parser.add_argument('--probe-commit', help='Exact qualifier HEAD; defaults to the bundle source commit.')
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--negative-copy', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.negative_copy:
        negative_control(args.negative_copy.resolve(strict=True), args.report)
        return 0
    require(args.bundle is not None and args.source_commit is not None, 'Supply --bundle and --source-commit.')
    report = {'schema': 1, 'scope': SCOPE, 'status': 'FAIL'}
    try:
        qualify(args, report)
    except Exception:
        report['error'] = traceback.format_exc()
    write_report(args.report, report)
    print(json.dumps({key: report[key] for key in ('scope', 'status')}), flush=True)
    if report['status'] != 'PASS':
        print(report.get('error', 'Qualification failed.'), file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
