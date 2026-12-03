"""Actual installed translator setup and ordinary TranslationService qualification.

Only the selected installed application, shipped helper and original public
assets are used. The existing application probe and its fixtures are unchanged.
This file does not install the main application or configure a firewall.
"""
from __future__ import annotations

import argparse
import ast
from contextlib import ExitStack
import ctypes
from ctypes import wintypes
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
import types

import carr_library
import bootstrap
from carr_library.audio.jobs import checked_directory, verified_reader
from carr_library.installation_lease import installed_entrypoint, plain
from carr_library.native_checks import _manifest

FAMILY = 'hy-mt3-7b-q8_0-llama-cpu-1'
PROBE_BLOB = 'c6c5faec1c7f6764eb4936ea4bdb346f8aedf9a1'
HELPER = 'tools/hymt3-setup/setup_local_translation.py'
MAX_SOURCE = 256 * 1024**2
GIT = shutil.which('git')


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def git_blob(raw):
    return hashlib.sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def read(path, maximum=32 * 1024**2):
    info = plain(path)
    require(0 <= info.st_size <= maximum, 'An input exceeds its fixed byte allowance.')
    with verified_reader(path) as stream:
        raw = stream.read(maximum + 1)
    require(len(raw) == info.st_size, 'An input changed while reading.')
    return raw


def git(product, *arguments):
    require(GIT is not None, 'Git is required for the exact source readback.')
    env = dict(os.environ, GIT_NO_REPLACE_OBJECTS='1', GIT_NO_LAZY_FETCH='1',
               GIT_TERMINAL_PROMPT='0')
    result = subprocess.run([GIT, '-c', 'core.fsmonitor=false', '-C', str(product),
                             *arguments], env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, timeout=60)
    require(result.returncode == 0 and len(result.stdout) <= 8 * 1024**2
            and len(result.stderr) <= 128 * 1024, 'The exact source read failed.')
    return result.stdout


def source_identity(product, commit, tree):
    require(re.fullmatch('[0-9a-f]{40}', commit) and re.fullmatch('[0-9a-f]{40}', tree),
            'An exact public application commit and tree are required.')
    require(git(product, 'rev-parse', 'HEAD').decode().strip() == commit
            and git(product, 'rev-parse', 'HEAD^{tree}').decode().strip() == tree,
            'The source checkout is not the requested immutable application.')
    chosen = ('carr-library/src/carr_library', 'carr-library/bootstrap',
              'carr-library/pyproject.toml', 'carr-library/scripts/ci_check.py',
              'carr-library/scripts/res09_local_runtime_probe.py')
    raw = git(product, 'ls-tree', '-r', '-z', '--full-tree', commit, '--', *chosen)
    files, total = {}, 0
    for entry in raw.split(b'\0'):
        if not entry:
            continue
        metadata, name = entry.split(b'\t', 1)
        mode, kind, oid = metadata.decode('ascii').split()
        name = name.decode('utf-8')
        require(mode == '100644' and kind == 'blob'
                and name not in files and '..' not in Path(name).parts,
                'The source inventory has an unsupported file.')
        if not name.endswith(('.py', '.toml')):
            continue
        payload = read(product / name)
        total += len(payload)
        require(total <= MAX_SOURCE and len(files) < 10000 and git_blob(payload) == oid,
                'Tracked source bytes changed.')
        files[name] = {'git_blob': oid, 'bytes': len(payload), 'sha256': digest(payload)}
    require(files.get('carr-library/scripts/res09_local_runtime_probe.py', {}).get('git_blob')
            == PROBE_BLOB, 'The existing ordinary application probe differs.')
    return files


def load_bytes(name, path, raw):
    module = types.ModuleType(name)
    module.__file__ = str(path)
    exec(compile(raw, str(path), 'exec'), module.__dict__)
    return module


def installed_identity(bundle, product, commit, tree, manifest_sha256):
    require(sys.platform == 'win32' and sys.version_info[:3] == (3, 11, 18)
            and ctypes.sizeof(ctypes.c_void_p) == 8,
            'Use the actual installed Windows x64 CPython3.11.18 interpreter.')
    environment = (bundle / '.venv').resolve(strict=True)
    require(Path(sys.prefix).resolve(strict=True) == environment
            and Path(sys.base_prefix).resolve(strict=True) == (bundle / 'runtime').resolve(strict=True)
            and Path(sys.executable).resolve(strict=True)
                == (environment / 'Scripts/python.exe').resolve(strict=True),
            'The probe is not running from the selected real installation.')
    purelib = environment / 'Lib/site-packages'
    selected = {}
    for name, package in (('carr_library', carr_library), ('bootstrap', bootstrap)):
        selected[name] = Path(package.__file__).resolve(strict=True).parent
        require(selected[name].is_relative_to(purelib), 'A source package shadowed the installation.')
    plain(environment / '.installation-complete')
    manifest_raw = read(bundle / 'bundle-manifest.json', 16 * 1024**2)
    require(digest(manifest_raw) == manifest_sha256, 'The received bundle manifest changed.')
    manifest = _manifest(bundle)
    require(manifest.get('source_commit') == commit and manifest.get('source_tree') == tree,
            'The installed bundle belongs to another application source.')
    runner = read(product / 'carr-library/scripts/ci_check.py')
    assignments = {}
    for node in ast.parse(runner.decode('utf-8')).body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == 'INSTALLED_IDENTITY':
                    assignments[target.id] = ast.literal_eval(node.value)
    require(set(assignments) == {'INSTALLED_IDENTITY'}, 'The installed-byte verifier is missing.')
    verifier = {}
    exec(compile(assignments['INSTALLED_IDENTITY'], '<existing installed identity>', 'exec'), verifier)
    count = verifier['verify_packaged_python'](product / 'carr-library', selected)
    require(type(count) is int and count > 0, 'No installed application files were checked.')
    return manifest, {'python_files': count, 'prefix': str(environment),
                      'base_prefix': str(Path(sys.base_prefix)),
                      'carr_library': str(selected['carr_library']),
                      'bootstrap': str(selected['bootstrap']),
                      'bundle_manifest_sha256': manifest_sha256}


def hold_helper(held, bundle, manifest):
    from carr_library.installed_setup import TRANSLATOR_REQUIRED
    prefix = 'tools/hymt3-setup/'
    selected = {name: value for name, value in manifest['files'].items()
                if name.startswith(prefix) or name in ('SetupLocalTranslator.cmd', 'StartLocalTranslator.cmd')}
    require(set(TRANSLATOR_REQUIRED) <= set(selected) and len(selected) == 7,
            'The complete seven-file shipped translator closure is required.')
    remaining, contents = 8 * 1024**2, {}
    for name, expected in selected.items():
        info = plain(bundle / name)
        require(0 < info.st_size <= remaining, 'A shipped translator support file is oversized.')
        stream = held.enter_context(verified_reader(bundle / name))
        raw = stream.read(info.st_size + 1)
        require(len(raw) == info.st_size and digest(raw) == expected,
                'A shipped translator helper differs from the received bundle.')
        remaining -= len(raw)
        contents[name] = raw
    helper = load_bytes('resonance_installed_translation_setup', bundle / HELPER, contents[HELPER])
    lock, _, _ = helper.inputs()
    helper._qualified(lock)
    require(lock['family'] == FAMILY and lock['qualification']['machine_translation'] is True
            and lock['qualification']['review_required'] is True,
            'The reviewed machine-translation profile is required.')
    return helper, {name: digest(raw) for name, raw in contents.items()}


def loaded_origins(prefix):
    rows = {}
    for name, module in tuple(sys.modules.items()):
        if name in ('carr_library', 'bootstrap') or name.startswith(('carr_library.', 'bootstrap.')):
            filename = getattr(module, '__file__', None)
            if filename is not None:
                path = Path(filename).resolve(strict=True)
                require(path.is_relative_to(prefix / 'Lib/site-packages'),
                        'An application module escaped the installed package roots.')
                rows[name] = {'path': str(path), 'sha256': digest(read(path))}
    return rows


class NativeObservation:
    def __init__(self, pid, expected_image):
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.QueryFullProcessImageNameW.argtypes = (
            wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
        self.kernel.QueryFullProcessImageNameW.restype = wintypes.BOOL
        self.kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        self.kernel.WaitForSingleObject.restype = wintypes.DWORD
        self.kernel.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        self.kernel.GetExitCodeProcess.restype = wintypes.BOOL
        self.kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.kernel.CloseHandle.restype = wintypes.BOOL
        self.handle = self.kernel.OpenProcess(0x100000 | 0x1000, False, pid)
        require(bool(self.handle), 'Cannot retain the actual native process handle.')
        try:
            size = wintypes.DWORD(32768)
            text = ctypes.create_unicode_buffer(size.value)
            require(self.kernel.QueryFullProcessImageNameW(self.handle, 0, text, ctypes.byref(size)),
                    'Cannot read the actual native executable image.')
            require(Path(text.value).resolve(strict=True) == expected_image,
                    'Ready belongs to a different native executable.')
            require(self.kernel.WaitForSingleObject(self.handle, 0) == 0x102,
                    'The native process exited before application qualification.')
        except BaseException:
            self.kernel.CloseHandle(self.handle)
            self.handle = None
            raise
        self.pid = pid

    def settled(self):
        require(self.kernel.WaitForSingleObject(self.handle, 30000) == 0,
                'The observed owned native process did not stop.')
        code = wintypes.DWORD()
        require(self.kernel.GetExitCodeProcess(self.handle, ctypes.byref(code)),
                'Cannot read the actual post-stop native status.')
        return {'pid': self.pid, 'stopped': True, 'returncode_after_owned_stop': code.value}

    def close(self):
        if self.handle is not None:
            require(self.kernel.CloseHandle(self.handle), 'Cannot close the native observation handle.')
            self.handle = None


def qualify(helper, manifest_path, product, evidence):
    observer_path = Path(__file__).with_name('res09_installed_hymt3_observer.py')
    observer_raw = read(observer_path)
    require(digest(observer_raw) == 'ec510f7e8e7d41367a53f1a865c6963f1c484e43d13e7e65d3d1db870998435c',
            'The qualification-only observer changed.')
    observer_module = load_bytes('resonance_installed_hymt3_observer', observer_path, observer_raw)
    observer = observer_module.Observation(evidence / 'diagnostics')
    observer.install_helper(helper)
    stopped, ready, finished = threading.Event(), threading.Event(), threading.Event()
    ready_rows, bridge_results, bridge_errors = [], [], []
    def on_ready(value):
        ready_rows.append(dict(value))
        observer.event('bridge_ready', value=dict(value))
        ready.set()
    def bridge():
        try:
            bridge_results.append(helper.run(manifest_path, cancelled=stopped.is_set, on_ready=on_ready))
        except BaseException as error:
            bridge_errors.append((error, stopped.is_set()))
        finally:
            finished.set()
    thread = threading.Thread(target=bridge, name='owned-installed-translator-qualification')
    observed, primary, result = None, None, {}
    thread.start()
    try:
        deadline = time.monotonic() + 600
        while not ready.wait(.1):
            if finished.is_set():
                raise RuntimeError('The shipped start did not become ready: '
                                   + repr(bridge_errors[:1]))
            if time.monotonic() >= deadline:
                raise TimeoutError('The shipped translator did not become ready within600seconds.')
        require(len(ready_rows) == 1 and ready_rows[0]['bridge_pid'] == os.getpid()
                and ready_rows[0]['family'] == FAMILY
                and ready_rows[0]['api_weight_attestation'] is False,
                'The actual owned bridge identity differs.')
        selected = json.loads(read(manifest_path))
        executables = [manifest_path.parent / name for name in selected['files']
                       if name.startswith('native/') and Path(name).name == 'llama-server.exe']
        require(len(executables) == 1, 'The prepared inventory has no unique actual native server.')
        observed = NativeObservation(ready_rows[0]['native_pid'], executables[0].resolve(strict=True))
        path = product / 'carr-library/scripts/res09_local_runtime_probe.py'
        raw = read(path)
        require(git_blob(raw) == PROBE_BLOB, 'The unchanged application probe differs.')
        probe = load_bytes('resonance_existing_local_translation_probe', path, raw)
        observer.install_probe(probe)
        report = probe.run(ready_rows[0]['endpoint'], FAMILY, evidence / 'ordinary-application')
        require(report['status'] == 'APPLICATION_PATH_PASS'
                and [row['direction'] for row in report['directions']] == ['en-uk', 'uk-en']
                and all(row['accepted_before_resume'] == 1 and len(row['files']) == 6
                        for row in report['directions']),
                'The ordinary save/reopen/export evidence is incomplete.')
        result.update(ready=ready_rows[0], ordinary_application=report)
    except BaseException as error:
        primary = error
    finally:
        stopped.set()
        thread.join(timeout=60)
        try:
            require(not thread.is_alive() and finished.is_set(),
                    'The shipped bridge thread did not settle.')
            require(observed is not None, 'No actual native process was observed.')
            result['native_after_stop'] = observed.settled()
            if bridge_errors:
                require(len(bridge_errors) == 1 and not bridge_results,
                        'The shipped bridge reported contradictory shutdown outcomes.')
                error, after_stop = bridge_errors[0]
                if not (after_stop and type(error) is InterruptedError
                        and str(error) == 'The local translator was stopped.'
                        and not getattr(error, '__notes__', ())
                        and error.__cause__ is None):
                    raise error
                result['bridge_shutdown'] = {
                    'status': 'EXPECTED_STOP_INTERRUPTION',
                    'error': type(error).__name__ + ': ' + str(error),
                    'stop_requested_before_error_observed': True,
                    'native_settled_by_retained_handle': True}
            else:
                require(bridge_results == [{'status': 'STOPPED', 'owned_family_stopped': True,
                                            'registered': False}],
                        'The shipped bridge did not confirm its owned family stopped.')
                result['bridge_shutdown'] = bridge_results[0]
        except BaseException as error:
            if primary is None:
                primary = error
            else:
                primary.add_note('Translator cleanup/readback: ' + repr(error))
        finally:
            if observed is not None:
                try:
                    observed.close()
                except BaseException as error:
                    if primary is None:
                        primary = error
                    else:
                        primary.add_note('Native observation close: ' + repr(error))
        try:
            observer.finish(helper, ready=ready_rows, partial_result=result,
                            bridge_errors=bridge_errors, primary=primary)
        except BaseException as error:
            if primary is None:
                primary = error
            else:
                primary.add_note('Diagnostic retention: ' + repr(error))
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return result


@installed_entrypoint
def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('prepare', 'qualify'))
    parser.add_argument('--bundle', required=True, type=Path)
    parser.add_argument('--product', required=True, type=Path)
    parser.add_argument('--source-commit', required=True)
    parser.add_argument('--source-tree', required=True)
    parser.add_argument('--bundle-manifest-sha256', required=True)
    parser.add_argument('--probe-sha256', required=True)
    parser.add_argument('--evidence', required=True, type=Path)
    parser.add_argument('--assets', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--manifest', type=Path)
    parser.add_argument('--accept-licenses', action='store_true')
    parser.add_argument('--allow-loopback', action='store_true')
    args = parser.parse_args(argv)
    require(digest(read(Path(__file__))) == args.probe_sha256, 'The reviewed receiver probe changed.')
    bundle, product = args.bundle.resolve(strict=True), args.product.resolve(strict=True)
    evidence = args.evidence.absolute()
    require(not evidence.exists() and not evidence.is_relative_to(bundle)
            and not evidence.is_relative_to(product), 'Use a new external evidence folder.')
    before = source_identity(product, args.source_commit, args.source_tree)
    manifest, identity = installed_identity(bundle, product, args.source_commit, args.source_tree,
                                             args.bundle_manifest_sha256)
    report = {'schema': 'resonance.installed-local-translator-qualification/1',
        'status': 'FAIL', 'mode': args.mode, 'source_commit': args.source_commit,
        'source_tree': args.source_tree, 'installed': identity,
        'scope': 'Actual shipped helper and ordinary installed application; not a new language-quality verdict.',
        'source_before_sha256': digest(json.dumps(before, sort_keys=True).encode()),
        'error': None, 'firewall': 'EXTERNAL_QUALIFICATION_WRAPPER_REQUIRED'}
    primary = None
    checked_directory(evidence.parent, create=True)
    evidence.mkdir(mode=0o700)
    try:
        with ExitStack() as held:
            helper, support = hold_helper(held, bundle, manifest)
            report['shipped_helper_sha256'] = support
            if args.mode == 'prepare':
                require(args.accept_licenses and args.assets is not None and args.output is not None
                        and args.manifest is None, 'Explicit offline originals, new output and consent are required.')
                report['preparation'] = helper.prepare(args.output, assets=args.assets)
                require(report['preparation']['status'] == 'PREPARED'
                        and report['preparation']['family'] == FAMILY,
                        'Actual shipped preparation did not finish.')
            else:
                require(args.allow_loopback and args.manifest is not None
                        and args.assets is None and args.output is None,
                        'Qualification requires a prepared manifest and explicit numeric loopback.')
                report['application'] = qualify(helper, args.manifest.resolve(strict=True), product, evidence)
            report['loaded_installed_modules'] = loaded_origins(Path(sys.prefix).resolve(strict=True))
            report['status'] = 'PASS'
    except BaseException as error:
        primary = error
        report['error'] = type(error).__name__ + ': ' + str(error)
    finally:
        try:
            after = source_identity(product, args.source_commit, args.source_tree)
            require(after == before, 'The exact source changed during installed qualification.')
            after_manifest, after_identity = installed_identity(
                bundle, product, args.source_commit, args.source_tree, args.bundle_manifest_sha256)
            require(after_manifest == manifest and after_identity == identity,
                    'The installed application changed during qualification.')
            report['source_after_equal'] = True
        except BaseException as error:
            report['status'] = 'FAIL'
            report['readback_error'] = type(error).__name__ + ': ' + str(error)
            if primary is None:
                primary = error
            else:
                primary.add_note(report['readback_error'])
        if primary is not None:
            report['status'] = 'FAIL'
        with (evidence / 'acceptance.json').open('x', encoding='utf-8', newline='\n') as stream:
            json.dump(report, stream, ensure_ascii=True, indent=2, allow_nan=False)
            stream.write('\n')
    print(json.dumps({key: report.get(key) for key in ('status', 'mode', 'source_commit', 'error',
                                                     'readback_error')}, ensure_ascii=True), flush=True)
    if primary is not None:
        raise primary.with_traceback(primary.__traceback__)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
