#!/usr/bin/env python3
"""Actual Windows installed-wheel MADLAD setup, owned lifecycle and application path.

Setup downloads only the product's pinned public files after --allow-download.
Run uses only synthetic input and requires --allow-loopback. The existing full
RES09 fixture stays unchanged; the additional two-request restart job has its
own counters and evidence. No linguistic, human or distribution PASS is issued.
"""
import argparse
import ctypes
import hashlib
import importlib.util
import inspect
import os
from copy import deepcopy
from dataclasses import asdict
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
from time import monotonic

GIB = 1024 ** 3
PROBE_BLOB = '48dfc841f65baae52cedc31f51641d00eeddbe2f'
QUALITY_BLOB = '38e65befbed5872258cb8a0da12fa882f98d9a25'


def _load_script(name, blob):
    path = Path(__file__).resolve().with_name(name + '.py')
    raw = path.read_bytes()
    actual = hashlib.sha1(b'blob ' + str(len(raw)).encode() + b'\0' + raw).hexdigest()
    if actual != blob:
        raise ValueError('The unchanged acceptance source differs: ' + name)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    exec(compile(raw, str(path), 'exec'), module.__dict__)
    return module


quality_cases = _load_script('res09_quality_cases', QUALITY_BLOB)
original = _load_script('res09_local_runtime_probe', PROBE_BLOB)


def sha(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def installed_admission(source_root):
    """Bind this controller and every installed Python file to the event source."""
    original.require(sys.platform == 'win32' and ctypes.sizeof(ctypes.c_void_p) == 8
                     and sys.version_info[:2] == (3, 11) and sys.flags.isolated
                     and sys.dont_write_bytecode,
                     'Use Windows x64 CPython 3.11 with -I -B from the installed controller.')
    source_root = source_root.resolve(strict=True)
    original.require(Path(__file__).resolve() == source_root / 'scripts/qualify_windows_managed_translation.py',
                     'The qualification helper is outside the exact source checkout.')
    source_sha = subprocess.check_output(['git', '-C', str(source_root), 'rev-parse', 'HEAD'],
                                         text=True, timeout=10).strip()
    source_tree = subprocess.check_output(['git', '-C', str(source_root), 'rev-parse', 'HEAD^{tree}'],
                                          text=True, timeout=10).strip()
    original.require(re.fullmatch('[0-9a-f]{40}', source_sha) is not None
                     and source_sha == os.environ.get('GITHUB_SHA'),
                     'The source checkout differs from the exact workflow event.')
    import carr_library, bootstrap
    policy_path = source_root / 'scripts/ci_check.py'
    spec = importlib.util.spec_from_file_location('_res09_installed_policy', policy_path)
    policy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(policy)
    identity = {}
    exec(policy.INSTALLED_IDENTITY, identity)
    count = identity['verify_packaged_python'](source_root, {
        'carr_library': Path(carr_library.__file__).resolve().parent,
        'bootstrap': Path(bootstrap.__file__).resolve().parent})
    installed = Path(sys.prefix).resolve() / 'Lib/site-packages'
    modules = ('carr_library.application', 'carr_library.providers',
        'carr_library.runtime_settings', 'carr_library.native_runtime',
        'carr_library.audio.model_manifest', 'carr_library.audio.capture_process',
        'carr_library.assistant.translation_setup', 'carr_library.assistant.translation_runtime',
        'carr_library.assistant.translation_assets', 'carr_library.assistant.translation_worker',
        'carr_library.assistant.madlad_core', 'carr_library.assistant.translation',
        'carr_library.assistant.translation_local', 'carr_library.assistant.translation_state',
        'carr_library.assistant.translation_structure', 'carr_library.assistant.translation_literals')
    origins = {}
    for name in modules:
        module = __import__(name, fromlist=['__file__'])
        actual = Path(inspect.getfile(module)).resolve(strict=True)
        expected = source_root / 'src' / actual.relative_to(installed)
        original.require(actual.is_relative_to(installed / 'carr_library')
                         and expected.is_file() and sha(actual) == sha(expected),
                         'A production import is not the exact installed application: ' + name)
        origins[name] = {'path': str(actual), 'sha256': sha(actual)}
    original.require(not any(Path(entry).absolute() == source_root / 'src'
                             for entry in sys.path if entry),
                     'The source package shadows the installed application.')
    from carr_library.assistant import translation_setup, translation_runtime
    original.require(translation_setup.MEMORY_BYTES == 6 * GIB
                     and translation_setup.plan()['memory_allowance_bytes'] == 6 * GIB
                     and translation_runtime.STARTUP_SECONDS == 180,
                     'The reviewed model memory/startup contract differs.')
    return {'status': 'PASS', 'source_commit': source_sha, 'source_tree': source_tree,
            'python': str(Path(sys.executable).resolve()), 'python_sha256': sha(sys.executable),
            'worker_interpreter': str(translation_setup.worker_interpreter_path()),
            'worker_interpreter_sha256': sha(translation_setup.worker_interpreter_path()),
            'verified_installed_python_files': count, 'origins': origins,
            'probe_git_blob': PROBE_BLOB, 'quality_cases_git_blob': QUALITY_BLOB,
            'application_origin': 'installed-wheel',
            'standard_exe_installed_product': 'NOT_RUN'}


def verify_egress(path, admission):
    evidence = json.loads(path.read_text(encoding='utf-8-sig'))
    expected = {os.path.normcase(str(Path(value).resolve(strict=True)))
                for value in (admission['python'], admission['worker_interpreter'])}
    rules, probes = evidence.get('rules', []), evidence.get('negative_probes', [])
    actual = lambda rows: {os.path.normcase(str(Path(row['program']).resolve(strict=True))) for row in rows}
    original.require(evidence.get('schema') == 'res09-windows-program-egress/1'
                     and evidence.get('status') == 'ENFORCED' and len(expected) == 2
                     and len(rules) == len(probes) == 2
                     and actual(rules) == actual(probes) == expected
                     and all(row['enabled'] is True and row['action'] == 'Block'
                             and row['direction'] == 'Outbound' for row in rules)
                     and all(row['status'] == 'DENIED' and row['exit_code'] == 0 for row in probes),
                     'The exact controller and worker need active outbound rules and denied probes.')
    return {'status': 'ENFORCED', 'sha256': sha(path), 'rules': rules,
            'negative_probes': probes,
            'scope': 'Two exact executable rules; not a machine-wide network sandbox'}


def write(path, value):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def _module_paths(pid):
    """Read a bounded module snapshot through the documented Windows PSAPI."""
    from ctypes import wintypes

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    psapi = ctypes.WinDLL('psapi', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    psapi.EnumProcessModulesEx.argtypes = [
        wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE), wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), wintypes.DWORD,
    ]
    psapi.EnumProcessModulesEx.restype = wintypes.BOOL
    psapi.GetModuleFileNameExW.argtypes = [
        wintypes.HANDLE, wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD,
    ]
    psapi.GetModuleFileNameExW.restype = wintypes.DWORD
    # PROCESS_QUERY_INFORMATION | PROCESS_VM_READ. Never request write access.
    handle = kernel.OpenProcess(0x0400 | 0x0010, False, pid)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        modules = (wintypes.HMODULE * 4096)()
        needed = wintypes.DWORD()
        if not psapi.EnumProcessModulesEx(
                handle, modules, ctypes.sizeof(modules), ctypes.byref(needed), 0x03):
            raise ctypes.WinError(ctypes.get_last_error())
        width = ctypes.sizeof(wintypes.HMODULE)
        if not 0 < needed.value <= ctypes.sizeof(modules) or needed.value % width:
            raise RuntimeError('The Windows module snapshot is incomplete or oversized.')
        paths = []
        for module in modules[:needed.value // width]:
            buffer = ctypes.create_unicode_buffer(32768)
            length = psapi.GetModuleFileNameExW(handle, module, buffer, len(buffer))
            if not 0 < length < len(buffer) - 1:
                raise RuntimeError('A Windows module path could not be read completely.')
            paths.append(Path(buffer.value))
        return paths
    finally:
        if not kernel.CloseHandle(handle):
            raise ctypes.WinError(ctypes.get_last_error())


def observe_worker(process, manifest, *, phase):
    """Use the existing read-only PSAPI snapshot on the live owned process."""
    original.require(process is not None and process.poll() is None,
                     'Native module evidence requires the live owned worker.')
    paths = _module_paths(process.pid)
    expected_python = Path(manifest.settings['worker_interpreter']).resolve(strict=True)
    observed_python = [path.resolve(strict=True) for path in paths
                       if path.name.casefold() == expected_python.name.casefold()
                       and path.resolve(strict=True) == expected_python]
    original.require(len(observed_python) == 1
                     and sha(observed_python[0]) == manifest.settings['worker_interpreter_sha256'],
                     'The actual worker image differs from the reviewed base interpreter.')
    site = manifest.root.resolve(strict=True) / 'site'
    entries = dict(manifest.files)
    records = {}
    for package, prefix in (('ctranslate2', '_ext'), ('sentencepiece', '_sentencepiece')):
        found = [path.resolve(strict=True) for path in paths
                 if path.name.startswith(prefix) and path.suffix.casefold() == '.pyd'
                 and path.resolve(strict=True).parent == site / package]
        original.require(len(found) == 1, 'The real inference extension is missing or ambiguous: ' + package)
        path = found[0]
        relative = path.relative_to(manifest.root.resolve(strict=True)).as_posix()
        original.require(entries.get(relative) == sha(path)
                         and path == manifest.asset(relative),
                         'An inference extension is outside the exact admitted wheel inventory.')
        records[package] = {'path': str(path), 'manifest_path': relative, 'sha256': sha(path)}
    original.require(process.poll() is None, 'The owned worker exited during native observation.')
    return {'schema': 'res09-windows-worker-origins/1', 'status': 'PASS', 'phase': phase,
            'pid': process.pid, 'worker_interpreter': str(observed_python[0]),
            'worker_interpreter_sha256': sha(observed_python[0]),
            'observer': 'EnumProcessModulesEx/GetModuleFileNameExW', 'extensions': records,
            'manifest_sha256': manifest.manifest_sha256}


def source_modules():
    from carr_library.assistant import (translation_setup, translation_runtime,
                                        translation_assets, madlad_core)
    from carr_library import native_runtime, native_file_metadata, runtime_settings
    modules = (translation_setup, translation_runtime, translation_assets, madlad_core,
               native_runtime, native_file_metadata, runtime_settings)
    result = {module.__name__: original.digest(Path(module.__file__).read_bytes()) for module in modules}
    result['translation_worker'] = original.digest(
        translation_setup.PRODUCT_FILES['worker.py'].read_bytes())
    result['qualify_windows_managed_translation'] = original.digest(Path(__file__).read_bytes())
    return result


def setup(library_root, runtime_root, output, port, source_sha, *, admission):
    from carr_library.application import LibraryApp
    from carr_library.assistant.translation_runtime import ManagedTranslation, provider_profile
    from carr_library.assistant.translation_setup import plan, ENGINE
    from carr_library.operations import ResourceBroker, ResourceLimits
    library_root, runtime_root, output = (path.absolute() for path in (library_root, runtime_root, output))
    original.require(not library_root.exists() and not runtime_root.exists(),
                     'Qualification needs new isolated library and runtime folders.')
    original.require(re.fullmatch('[0-9a-f]{40}', source_sha) is not None, 'An exact source commit is required.')
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    original.require(not (output / 'managed-setup.json').exists(), 'Do not overwrite previous setup evidence.')
    app = LibraryApp(library_root)
    broker = ResourceBroker.for_app(app.root)
    broker.configure(ResourceLimits(cpu_slots=2, memory_bytes=8 * GIB))
    manager = ManagedTranslation(app.root, broker=broker)
    approved = plan(port)
    last = {}
    def progress(name, current, total):
        boundary = current // (64 * 1024 ** 2)
        if last.get(name) != boundary or current == total:
            print('download', name, current, '/', total, flush=True)
            last[name] = boundary
    started = monotonic()
    profile = manager.setup(runtime_root, approved, approved=True, progress=progress)
    reviewed = manager.engines.admit(profile.id, engine=ENGINE)
    manifest = reviewed.manifest
    selected = provider_profile(profile, manifest)
    original.require(not manager.running, 'Setup must not automatically start inference.')
    original.require(ResourceBroker.for_app(app.root).snapshot()['leases'] == [], 'Setup leaked a resource lease.')
    original.require(selected in manager.providers.profiles(), 'Setup did not persist the provider connection.')
    record = dict(schema='res09-managed-setup/1', status='SETUP_PASS', source_commit=source_sha,
                  library_root=str(library_root), runtime_root=str(runtime_root),
                  profile=asdict(profile), provider_fingerprint=selected.fingerprint,
                  manifest_sha256=manifest.manifest_sha256, approved_plan=approved,
                  module_sha256=source_modules(), elapsed_seconds=round(monotonic() - started, 3),
                  installed_admission=admission, resource_policy=broker.snapshot()['limits'],
                  resource_policy_sha256=sha(broker.policy_path),
                  neural_execution='NOT_RUN', known_professional_quality='FAIL',
                  human_review='NOT_RUN', distribution='NOT_CLEARED')
    write(output / 'runtime-manifest-before.json', json.loads(manifest.path.read_text(encoding='utf-8')))
    write(output / 'managed-setup.json', record)
    (output / 'model-notice.md').write_bytes((runtime_root / 'model/README.md').read_bytes())
    return record


def owned_start(manager, identity, manifest, phase):
    from carr_library.operations import ResourceBroker
    health = manager.start(identity)
    process = manager._process
    original.require(process is not None and process.poll() is None, 'No live owned translator process.')
    original.require(manager.health() == health, 'Health changed after startup.')
    owned = dict(manager._identity)
    original.require(owned['pid'] == process.pid
                     and owned['manifest_sha256'] == manifest.manifest_sha256
                     and health['manifest_sha256'] == manifest.manifest_sha256
                     and re.fullmatch('[0-9a-f]{32}', owned['nonce']) is not None,
                     'The ready identity does not bind this owned process and manifest.')
    snapshot = ResourceBroker.for_app(manager.root).snapshot()
    original.require(len(snapshot['leases']) == 1 and snapshot['usage']['memory_bytes'] == 6 * GIB
                     and snapshot['limits']['memory_bytes'] == 8 * GIB,
                     'The live model did not retain its full reviewed six-GiB reservation.')
    native = observe_worker(process, manifest, phase=phase)
    record = dict(phase=phase, pid=process.pid, health=health, identity=owned,
                  native_runtime=native, resources=snapshot)
    print('owned translator ready:', phase, 'pid', process.pid, flush=True)
    return record

def owned_stop(manager, port, phase):
    from carr_library.operations import ResourceBroker
    process = manager._process
    original.require(process is not None, 'Stop has no owned process.')
    started = monotonic()
    owned = dict(manager._identity)
    manager.stop()
    original.require(process.poll() is not None and not manager.running
                     and getattr(process, '_carr_family_quiescent', False) is True,
                     'Owned native family cleanup did not finish.')
    original.require(ResourceBroker.for_app(manager.root).snapshot()['leases'] == [], 'Stop leaked a resource lease.')
    with socket.socket() as connection:
        connection.settimeout(2)
        original.require(connection.connect_ex(('127.0.0.1', port)) != 0, 'Stopped port still accepts connections.')
    return dict(phase=phase, pid=process.pid, status='STOPPED', port_closed=True,
                identity=owned, native_family_quiescent=True, exit_code=process.poll(),
                leases_released=True, elapsed_seconds=round(monotonic() - started, 3))


def restart_job(manager, profile, manifest):
    from carr_library.assistant.translation_runtime import ManagedTranslation, provider_profile
    from carr_library.assistant.translation import TranslationService, language_approval, translation_approval
    from carr_library.providers import BudgetLedger, DirectTransport, ProfileStore, ProviderGateway
    selected = provider_profile(profile, manifest)
    vault = original.NoCredentials()
    transport = original.CountedTransport(DirectTransport(), selected)
    def reopen():
        return TranslationService(manager.root, profiles=ProfileStore(manager.root / 'api-connections.json', vault),
            gateway=ProviderGateway(BudgetLedger(manager.root / 'api-operations.sqlite'), vault=vault,
                                    transport=transport))
    service = reopen()
    original.require(service.list() == (), 'The owned qualification library must start with no translation jobs.')
    service.refresh_languages(selected, approval=language_approval(selected))
    text = 'This small synthetic paragraph checks a saved receipt.\n\nThe second paragraph checks a restarted local translator.'
    approval = translation_approval(selected, text, 'en', 'uk', 0)
    identity = service.submit(selected, text, 'en', 'uk', approval=approval)
    before = deepcopy(service.jobs.load(identity))
    stop = threading.Event()
    paused = service.resume(identity, cancelled=stop.is_set, progress=lambda *_: stop.set())
    accepted = deepcopy(service.jobs.load(identity)['receipts'])
    original.require(paused['status'] == 'paused' and transport.calls == ['GET', 'POST']
                     and len(accepted) == 1 and accepted[0]['operation_id'] is not None,
                     'Expected one accepted provider receipt before the owned server restart.')
    stopped = owned_stop(manager, manifest.settings['port'], 'durable-pause')
    replacement = ManagedTranslation(manager.root)
    try:
        original.require(replacement.engines.snapshot().profile(profile.id) == profile,
                         'Restart changed the persisted engine profile.')
        started = owned_start(replacement, profile.id, manifest, 'resume')
        original.require(started['identity']['nonce'] != stopped['identity']['nonce'],
                         'Restart reused the old owned startup identity.')
        service = reopen()
        original.require(service.resume(identity)['status'] == 'complete', 'The actual restarted job did not finish.')
        job = service.jobs.load(identity)
        operations = service.gateway.ledger.report(identity)
        original.require(job['source_text'] == text and job['approval'] == before['approval']
                         and job['profile'] == before['profile']
                         and job['receipts'][:1] == accepted, 'Restart altered the original job or accepted receipt.')
        original.require(transport.calls == ['GET', 'POST', 'POST'] and len(operations) == 2
                         and all(row['state'] == 'complete' for row in operations),
                         'The restart job did not make exactly two complete provider attempts.')
        calls = list(transport.calls)
        original.require(service.resume(identity)['status'] == 'complete' and transport.calls == calls
                         and service.gateway.ledger.report(identity) == operations,
                         'Completed resume repeated a request or changed the ledger.')
        original.require(selected in replacement.providers.profiles(), 'Restart rewrote the provider connection.')
        return dict(status='RESTART_RESUME_PASS', source_sha256=original.digest(text.encode('utf-8')),
                    job=job, operations=operations, calls=calls, accepted_before_restart=accepted,
                    stopped=stopped, restarted=started,
                    wire_response_sha256=[row[0] for row in transport.translation_responses],
                    final_stop=owned_stop(replacement, manifest.settings['port'], 'complete'))
    finally:
        replacement.stop()


def run(library_root, output, *, admission, egress):
    from carr_library.assistant.translation_runtime import ManagedTranslation, provider_profile
    from carr_library.assistant.translation_setup import ENGINE, plan
    library_root, output = library_root.absolute(), output.absolute()
    prepared = json.loads((output / 'managed-setup.json').read_text(encoding='utf-8'))
    original.require(prepared['schema'] == 'res09-managed-setup/1'
                     and prepared['status'] == 'SETUP_PASS'
                     and prepared['library_root'] == str(library_root), 'Setup evidence does not name this library.')
    original.require(prepared['module_sha256'] == source_modules()
                     and prepared['installed_admission'] == admission,
                     'Product/probe source or installed interpreter changed after setup.')
    manager = ManagedTranslation(library_root)
    from carr_library.operations import ResourceBroker
    policy = ResourceBroker.for_app(library_root)
    original.require(policy.limits.memory_bytes == 8 * GIB
                     and sha(policy.policy_path) == prepared['resource_policy_sha256'],
                     'The explicitly configured qualification resource policy changed.')
    profile = manager.engines.snapshot().profile(prepared['profile']['id'])
    original.require(asdict(profile) == prepared['profile'], 'The persisted runtime profile changed after setup.')
    manifest = manager.engines.admit(profile.id, engine=ENGINE).manifest
    selected = provider_profile(profile, manifest)
    original.require(manifest.manifest_sha256 == prepared['manifest_sha256']
                     and selected.fingerprint == prepared['provider_fingerprint']
                     and plan(manifest.settings['port']) == prepared['approved_plan'],
                     'The runtime, provider or fixed download plan changed after explicit setup.')
    initial_manifest = json.loads((output / 'runtime-manifest-before.json').read_text(encoding='utf-8'))
    started = monotonic()
    try:
        first = owned_start(manager, profile.id, manifest, 'full-fixture')
        fixture = original.run(selected.endpoint, selected.model, output / 'probe', quality_review=True)
        original.require(fixture['status'] == 'APPLICATION_PATH_PASS', 'The unchanged full fixture did not pass.')
        original.require([row['direction'] for row in fixture['directions']] == ['en-uk', 'uk-en']
                         and all(set(row['files']) == original.FILES
                                 and row['quality_review']['cases'] == 32
                                 for row in fixture['directions']),
                         'The unchanged full bilingual fixture omitted quality cases or exports.')
        restart = restart_job(manager, profile, manifest)
        manifest.verify(require_complete=True, require_unlinked=True)
        final_manifest = json.loads(manifest.path.read_text(encoding='utf-8'))
        original.require(initial_manifest == final_manifest, 'Runtime files or identity changed during inference.')
        original.require(sha(policy.policy_path) == prepared['resource_policy_sha256']
                         and policy.snapshot()['leases'] == [],
                         'Runtime qualification changed the saved policy or retained resources.')
        write(output / 'runtime-manifest-after.json', final_manifest)
        write(output / 'managed-restart-job.json', restart)
        report = dict(schema='res09-windows-managed-runtime/1', status='MANAGED_RUNTIME_PASS',
                      installed_admission=admission, native_program_egress=egress,
                      resource_policy_sha256=prepared['resource_policy_sha256'],
                      actual_windows_model='PASS', full_quality_cases=64, derivative_exports=12,
                      source_and_receipt_preservation='PASS', durable_restart_no_replay='PASS',
                      standard_exe_installed_product='NOT_RUN',
                      source_commit=prepared['source_commit'], module_sha256=source_modules(),
                      runtime_manifest_sha256=manifest.manifest_sha256, profile_id=profile.id,
                      first_start=first, restart_job='managed-restart-job.json',
                      restart_job_sha256=original.digest((output / 'managed-restart-job.json').read_bytes()),
                      full_fixture='probe/runtime-evidence.json',
                      full_fixture_sha256=original.digest((output / 'probe/runtime-evidence.json').read_bytes()),
                      full_fixture_posts={row['direction']: row['posts'] for row in fixture['directions']},
                      separate_restart_job_posts=2,
                      elapsed_seconds=round(monotonic() - started, 3),
                      in_flight_stop='SOURCE_PROCESS_TEST_ONLY_UNCERTAIN_NO_REPLAY',
                      linguistic_quality='NOT_REVIEWED_THIS_RUN', known_professional_quality='FAIL',
                      human_review='NOT_RUN', distribution='NOT_CLEARED', nvda='NOT_RUN')
        write(output / 'managed-runtime.json', report)
        return report
    except BaseException as error:
        write(output / 'managed-runtime-failure.json', {'status': 'FAIL', 'error_type': type(error).__name__,
                                                       'message': str(error)})
        raise
    finally:
        manager.stop()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    phases = parser.add_subparsers(dest='phase', required=True)
    prepare = phases.add_parser('setup')
    prepare.add_argument('--library-root', type=Path, required=True)
    prepare.add_argument('--runtime-root', type=Path, required=True)
    prepare.add_argument('--output', type=Path, required=True)
    prepare.add_argument('--source-sha', required=True)
    prepare.add_argument('--source-root', type=Path, required=True)
    prepare.add_argument('--port', type=int, default=5091)
    prepare.add_argument('--allow-download', action='store_true', required=True)
    execute = phases.add_parser('run')
    execute.add_argument('--library-root', type=Path, required=True)
    execute.add_argument('--output', type=Path, required=True)
    execute.add_argument('--source-root', type=Path, required=True)
    execute.add_argument('--egress', type=Path, required=True)
    execute.add_argument('--allow-loopback', action='store_true', required=True)
    args = parser.parse_args(argv)
    admission = installed_admission(args.source_root)
    if args.phase == 'setup':
        original.require(args.source_sha == admission['source_commit'], 'Setup source identity differs.')
        result = setup(args.library_root, args.runtime_root, args.output, args.port, args.source_sha,
                       admission=admission)
    else:
        result = run(args.library_root, args.output, admission=admission,
                     egress=verify_egress(args.egress, admission))
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
