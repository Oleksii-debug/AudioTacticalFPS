"""Exercise the real owner startup CMD with its separately prepared MiniLM.

Run with the installed interpreter and -I -B -X utf8 after the calling Windows
workflow enforces its outbound firewall rules. The existing qualified-application
checkout supplies installation/RECORD/source admission. All research text and
data created here are synthetic and live in a fresh RUNNER_TEMP directory.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import runpy
import sys
from tempfile import TemporaryDirectory


QUERY = 'How did trains link manufacturing towns?'
ORIGINAL = 'Залізниця з’єднувала промислові міста.'
BOOTSTRAP = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _qualification_tools(checkout):
    """Reuse the selected application's existing installed acceptance guards."""
    desktop = runpy.run_path(str(checkout / 'scripts/windows_installed_desktop_smoke.py'))
    origin = runpy.run_path(str(checkout / 'scripts/windows_automatic_ocr_smoke.py'))
    ci = runpy.run_path(str(checkout / 'scripts/ci_check.py'))
    identity = {}
    exec(compile(ci['INSTALLED_IDENTITY'], str(checkout / 'scripts/ci_check.py'), 'exec'), identity)
    return desktop['admit'], origin['_installed_package_root'], identity['verify_packaged_python']


def _admit_installed(bundle, commit, checkout):
    admit, installed_root, verify_python = _qualification_tools(checkout)
    admitted, manifest_sha256 = admit(argparse.Namespace(bundle=bundle, source_commit=commit))
    require(admitted == bundle, 'Installed desktop admission selected another bundle.')
    application = importlib.import_module('carr_library')
    package = installed_root(importlib.metadata.distributions(), application.__file__, checkout)
    site = bundle / '.venv/Lib/site-packages'
    require(package == site / 'carr_library',
            'The wheel record belongs to another installed environment.')
    bootstrap = importlib.import_module('bootstrap')
    bootstrap_root = Path(bootstrap.__file__).resolve(strict=True).parent
    require(bootstrap_root == site / 'bootstrap'
            and tuple(Path(path).resolve(strict=True) for path in bootstrap.__path__) == (bootstrap_root,),
            'The bootstrap package belongs to another installed environment.')
    try:
        verify_python(checkout, {'carr_library': package, 'bootstrap': bootstrap_root})
    except SystemExit as error:
        # ci_check's refusal is a failed semantic gate with its original reason.
        raise AssertionError(str(error)) from error
    return package, {'manifest_sha256': manifest_sha256}


def _verify_import_records(package, hashes):
    """Require the selected wheel to own every imported application file."""
    owners = []
    for distribution in importlib.metadata.distributions():
        members = tuple(distribution.files or ())
        if any(str(member).replace('\\', '/') == 'carr_library/__init__.py'
               and Path(distribution.locate_file(member)).resolve() == package / '__init__.py'
               for member in members):
            owners.append((distribution, members))
    require(len(owners) == 1, 'Exactly one wheel RECORD must own the installed application.')
    distribution, members = owners[0]
    records = {}
    for member in members:
        relative = str(member).replace('\\', '/')
        if relative.split('/', 1)[0] in ('carr_library', 'bootstrap'):
            require(relative not in records, 'Duplicate installed application RECORD row: ' + relative)
            records[relative] = member
    for name, digest in hashes.items():
        actual = Path(sys.modules[name].__file__).resolve(strict=True)
        member = records.get(actual.relative_to(package.parent).as_posix())
        require(member is not None and Path(distribution.locate_file(member)).resolve(strict=True) == actual,
                'The wheel RECORD does not own the imported application module: ' + name)
        raw = actual.read_bytes()
        encoded = base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).rstrip(b'=').decode('ascii')
        require(sha(raw) == digest and type(member.size) is int and member.size == len(raw)
                and member.hash is not None and member.hash.mode == 'sha256' and member.hash.value == encoded,
                'Installed module differs from its wheel RECORD or selected source: ' + name)


def _installed_modules(package, checkout, *, required=()):
    """Bind every imported application module, including namespace packages."""
    hashes = {}
    for name, module in tuple(sys.modules.items()):
        if name != 'carr_library' and not name.startswith('carr_library.'):
            continue
        relative = Path(*name.split('.')[1:])
        if hasattr(module, '__path__'):
            require(tuple(Path(path).resolve(strict=True) for path in module.__path__)
                    == (package / relative,),
                    'Application package search path is outside the installed wheel: ' + name)
        filename = getattr(module, '__file__', None)
        if filename is None:
            require(hasattr(module, '__path__'), 'Application module has no installed origin: ' + name)
            continue
        relative = relative / '__init__.py' if hasattr(module, '__path__') else relative.with_suffix('.py')
        actual = Path(filename).resolve(strict=True)
        require(actual == package / relative,
                'Module is outside the installed wheel: ' + name)
        digest = sha(actual.read_bytes())
        require(digest == sha((checkout / 'src/carr_library' / relative).read_bytes()),
                'Installed module differs from the selected application: ' + name)
        hashes[name] = digest
    require(set(required).issubset(hashes), 'A required installed application module was not executed.')
    _verify_import_records(package, hashes)
    return hashes


def exercise(receipt_path):
    require(sys.flags.isolated and sys.dont_write_bytecode and sys.flags.utf8_mode,
            'Run the installed interpreter with -I -B -X utf8.')
    from carr_library.audio.jobs import read_json, verified_reader

    def read(path, limit):
        with verified_reader(path) as stream:
            raw = stream.read(limit + 1)
        require(len(raw) <= limit, 'A qualification input exceeds its byte limit.')
        return raw

    receipt_raw = read(receipt_path, 1024 * 1024)
    receipt = read_json(receipt_path, limit=1024 * 1024)
    require(receipt.get('status') == 'INSTALLED', 'A completed owner installation is required.')
    commit = receipt.get('source_commit')
    require(isinstance(commit, str) and re.fullmatch(r'[0-9a-f]{40}', commit),
            'The owner receipt must bind an exact application commit.')
    expected_commit = os.environ.get('APPLICATION_SHA')
    require(expected_commit is None or expected_commit == commit,
            'The owner receipt differs from the selected application commit.')
    workspace = os.environ.get('GITHUB_WORKSPACE')
    temporary = os.environ.get('RUNNER_TEMP')
    require(workspace and temporary, 'Use the existing Windows qualification workspace.')
    checkout = (Path(workspace) / 'qualified-application/carr-library').resolve(strict=True)
    temporary = Path(temporary).resolve(strict=True)
    output = Path(receipt['output']).resolve(strict=True)
    bundle = Path(receipt['installed_bundle']).resolve(strict=True)
    require(bundle == output / 'bundle',
            'The owner receipt must name the exact nested installed bundle.')
    require(not temporary.is_relative_to(bundle), 'Synthetic data must be outside the installation.')
    admit = _admit_installed
    modules = _installed_modules
    package, binding = admit(bundle, commit, checkout)
    require(binding['manifest_sha256'] == receipt['installed_manifest_sha256'],
            'The owner receipt names another installed manifest.')
    modules(package, checkout)

    verifier = runpy.run_path(str(checkout / 'packaging/install_windows.py'))
    manifest_raw = read(bundle / 'bundle-manifest.json', verifier['MAX_MANIFEST'])
    manifest = verifier['_manifest'](bundle, manifest_raw)
    require(manifest.get('bundled_model') is False and not (bundle / 'models').exists(),
            'The reviewed core must remain model-free; the model is a separate sibling.')
    verifier['verify'](bundle, manifest_bytes=manifest_raw)
    launcher = Path(receipt['launcher']).resolve(strict=True)
    require(launcher.parent == output.parent and launcher.suffix.casefold() == '.cmd',
            'Use the external owner startup CMD beside this installation.')
    launcher_raw = read(launcher, 64 * 1024)
    require(sha(launcher_raw) == receipt['launcher_sha256'], 'The owner startup CMD changed.')
    semantic = receipt.get('semantic', {})
    require(semantic.get('status') == 'PASS' and semantic.get('inference') == 'PASS',
            'The owner setup did not complete its actual model preparation check.')
    model = Path(semantic['directory']).resolve(strict=True)
    model_manifest = Path(semantic['manifest']).resolve(strict=True)
    require(model.name == 'minilm' and model.parent.parent == output.parent
            and model_manifest.parent == model.parent and not model.is_relative_to(bundle),
            'The prepared model and manifest must remain outside the sealed bundle.')
    require(not temporary.is_relative_to(model.parent),
            'Synthetic data must be outside the prepared model.')
    model_raw = read(model_manifest, 64 * 1024)
    require(sha(model_raw) == semantic['manifest_sha256'], 'The prepared model manifest changed.')
    owner = runpy.run_path(str(BOOTSTRAP / 'packaging/setup_owner.py'))
    require(launcher_raw == owner['_model_launcher'](output, model.parent, bundle_subdirectory='bundle'),
            'The actual startup CMD differs from the reviewed owner launch contract.')
    require(read(bundle / 'ResearchLibrary.cmd', 64 * 1024)
            == (checkout / 'packaging/ResearchLibrary.cmd').read_bytes(),
            'The sealed launcher differs from the selected application source.')

    from carr_library.native_runtime import activate_bundled_runtime
    native_handle = activate_bundled_runtime(bundle_root=bundle)
    require(native_handle is not None, 'The installed native supplement was not activated.')
    try:
        from carr_library.application import LibraryApp
        from carr_library.audio.capture_process import run_process
        from carr_library.audio.capture_types import AudioBudget
        from carr_library.offline_policy import OFFLINE_ENV
        from carr_library.semantic import APPROVED_MANIFEST, verify_model_bundle
        importlib.import_module('carr_library.__main__')
        require(semantic['revision'] == APPROVED_MANIFEST['revision'] and semantic['files'] == 9,
                'The owner receipt selects another model revision.')
        verify_model_bundle(model, model_manifest)
        require(all(os.environ.get(key) == value for key, value in OFFLINE_ENV.items()),
                'The installed process did not enforce its offline model policy.')
        required = ('carr_library.__main__', 'carr_library.application', 'carr_library.semantic',
                    'carr_library.native_runtime', 'carr_library.audio.capture_process')
        modules(package, checkout, required=required)
        system_root = os.environ.get('SystemRoot')
        require(system_root, 'The native Windows command interpreter is unavailable.')
        cmd = (Path(system_root) / 'System32/cmd.exe').resolve(strict=True)

        with TemporaryDirectory(prefix='owner semantic probe ', dir=temporary) as directory:
            work = Path(directory)
            data = work / 'Бібліотека зі змістовим пошуком'
            app = LibraryApp(data)
            selected = app.create_workspace('Research')
            foreign = app.create_workspace('Foreign')
            source = app.add_text(selected, 'Railway', ORIGINAL, edition='1924')
            app.add_text(selected, 'Botany', 'Botanists studied flowers in a garden.')
            app.add_text(foreign, 'Excluded', 'Trains linked manufacturing towns in another library.')
            environment = {key: value for key, value in os.environ.items()
                           if not key.upper().startswith(('PYTHON', 'CARR_', 'HF_'))}
            environment.update(OFFLINE_ENV)
            environment.update(HF_HUB_DISABLE_IMPLICIT_TOKEN='1', HF_HOME=str(work / 'model-cache'))
            def batch_argument(value):
                value = str(value)
                require(not any(c in value for c in '"\r\n\0'),
                        'The fixed CI launcher arguments contain unsafe CMD text.')
                return '"' + value.replace('%', '%%') + '"'

            command = [str(launcher), '--data-dir', str(data), '--search', QUERY,
                       '--workspace', selected, '--search-mode', 'semantic',
                       '--edition-id', source['edition']]
            # cmd /c receives only a fixed ASCII token. Quote rich arguments in
            # a private batch file, then transfer to the actual owner CMD without CALL.
            shim_text = '@echo off\r\nsetlocal DisableDelayedExpansion\r\nchcp 65001 >nul\r\n'
            shim_text += ' '.join(batch_argument(value) for value in command) + '\r\n'
            (work / 'probe.cmd').write_bytes(shim_text.encode('utf-8'))
            arguments = [str(cmd), '/d', '/c', 'probe.cmd']
            completed = run_process(arguments, cwd=work, env=environment,
                                    budget=AudioBudget(timeout=180, max_log_bytes=1024 * 1024),
                                    owned_tree=True)
            require(completed.returncode == 0, 'The actual owner startup CMD failed.')
            result = json.loads(completed.stdout.decode('utf-8-sig'))
            require(result.get('query') == QUERY and result.get('mode') == 'semantic',
                    'The actual startup CMD did not perform the requested semantic search.')
            require(result.get('notices') == [], 'The actual startup fell back or reported a model failure.')
            libraries = result.get('libraries')
            require(isinstance(libraries, list) and len(libraries) == 1
                    and libraries[0]['id'] == selected, 'The search included another library.')
            hits = libraries[0]['results']
            require(len(hits) == 1, 'The selected original source was not returned exactly once.')
            hit = hits[0]
            require(hit['quote'] == ORIGINAL and hit['verified'] is True
                    and hit['edition_id'] == source['edition'] and 'MiniLM' in hit['reason'],
                    'The owner startup did not return a verified actual MiniLM result.')
            observed = {'query': QUERY, 'quote': hit['quote'], 'reason': hit['reason'],
                        'verified': hit['verified'], 'selected_edition_only': True,
                        'stdout_sha256': sha(completed.stdout), 'stderr_sha256': sha(completed.stderr),
                        'elapsed_seconds': completed.elapsed}

        require(read(receipt_path, 1024 * 1024) == receipt_raw, 'The owner receipt changed during the probe.')
        require(read(launcher, 64 * 1024) == launcher_raw, 'The external startup CMD changed during use.')
        require(read(bundle / 'bundle-manifest.json', verifier['MAX_MANIFEST']) == manifest_raw,
                'The sealed manifest changed during semantic startup.')
        require(not (bundle / 'models').exists(), 'Semantic startup added an unannounced bundled model.')
        verifier['verify'](bundle, manifest_bytes=manifest_raw)
        require(read(model_manifest, 64 * 1024) == model_raw, 'The external model manifest changed.')
        verify_model_bundle(model, model_manifest)
        final_package, final_binding = admit(bundle, commit, checkout)
        require(final_package == package and final_binding == binding, 'The installed source binding changed.')
        origins = modules(package, checkout, required=required)
        return {'schema': 1, 'status': 'PASS', 'source_commit': commit,
                'bundle_manifest_sha256': sha(manifest_raw), 'launcher_sha256': sha(launcher_raw),
                'model_manifest_sha256': sha(model_raw), 'model_revision': APPROVED_MANIFEST['revision'],
                'installed_module_sha256': origins, 'installed_record_and_source': 'PASS',
                'actual_outer_cmd': 'PASS', 'actual_semantic_inference': 'PASS',
                'sealed_bundle_unchanged': True, 'bundled_model': False,
                'external_model_unchanged': True, 'offline_environment': dict(OFFLINE_ENV),
                'observed': observed, 'nvda': 'NOT_RUN', 'physical_listening': 'NOT_RUN'}
    finally:
        native_handle.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--receipt', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    args = parser.parse_args(argv)
    if sys.platform != 'win32':
        result = {'schema': 1, 'status': 'NOT_RUN', 'reason': 'Actual Windows is required.'}
        code = 77
    else:
        try:
            result = exercise(args.receipt.resolve(strict=True))
            code = 0
        except Exception as error:
            result = {'schema': 1, 'status': 'FAIL', 'error_type': type(error).__name__,
                      'error': str(error), 'nvda': 'NOT_RUN'}
            code = 1
    args.report.parent.mkdir(parents=True, exist_ok=True)
    with args.report.open('xb') as stream:
        stream.write((json.dumps(result, indent=2, ensure_ascii=True) + '\n').encode('utf-8'))
    print(json.dumps(result, ensure_ascii=True), flush=True)
    return code


if __name__ == '__main__':
    raise SystemExit(main())
