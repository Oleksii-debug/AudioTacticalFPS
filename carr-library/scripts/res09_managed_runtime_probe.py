#!/usr/bin/env python3
"""Opt-in qualification of the product-owned local MADLAD setup and lifecycle.

Setup downloads only the product's pinned public files after --allow-download.
Run uses only synthetic input and requires --allow-loopback. The existing full
RES09 fixture stays unchanged; the additional two-request restart job has its
own counters and evidence. No linguistic, human or distribution PASS is issued.
"""
import argparse
from copy import deepcopy
from dataclasses import asdict
import json
from pathlib import Path
import re
import socket
import sys
import threading
from time import monotonic

import res09_local_runtime_probe as original


def write(path, value):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def source_modules():
    from carr_library.assistant import (translation_setup, translation_runtime,
                                        translation_assets, madlad_core)
    from carr_library import native_runtime, native_file_metadata, runtime_settings
    modules = (translation_setup, translation_runtime, translation_assets, madlad_core,
               native_runtime, native_file_metadata, runtime_settings)
    result = {module.__name__: original.digest(Path(module.__file__).read_bytes()) for module in modules}
    result['translation_worker'] = original.digest(
        translation_setup.PRODUCT_FILES['worker.py'].read_bytes())
    result['res09_managed_runtime_probe'] = original.digest(Path(__file__).read_bytes())
    return result


def setup(library_root, runtime_root, output, port, source_sha):
    from carr_library.application import LibraryApp
    from carr_library.assistant.translation_runtime import ManagedTranslation, provider_profile
    from carr_library.assistant.translation_setup import plan, ENGINE
    from carr_library.operations import ResourceBroker
    library_root, runtime_root, output = (path.absolute() for path in (library_root, runtime_root, output))
    original.require(not library_root.exists() and not runtime_root.exists(),
                     'Qualification needs new isolated library and runtime folders.')
    original.require(re.fullmatch('[0-9a-f]{40}', source_sha) is not None, 'An exact source commit is required.')
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    original.require(not (output / 'managed-setup.json').exists(), 'Do not overwrite previous setup evidence.')
    app = LibraryApp(library_root)
    manager = ManagedTranslation(app.root)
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
                  neural_execution='NOT_RUN', known_professional_quality='FAIL',
                  human_review='NOT_RUN', distribution='NOT_CLEARED')
    write(output / 'runtime-manifest-before.json', json.loads(manifest.path.read_text(encoding='utf-8')))
    write(output / 'managed-setup.json', record)
    (output / 'model-notice.md').write_bytes((runtime_root / 'model/README.md').read_bytes())
    return record


def owned_start(manager, identity, bundle_root, phase):
    health = manager.start(identity)
    process = manager._process
    original.require(process is not None and process.poll() is None, 'No live owned translator process.')
    original.require(manager.health() == health, 'Health changed after startup.')
    if bundle_root is not None:
        from res09_windows_runtime_modules import observe_windows_worker_modules
        native = observe_windows_worker_modules(process, bundle_root, phase=phase)
    else:
        native = {'status': 'NOT_REQUESTED', 'platform': sys.platform}
    record = dict(phase=phase, pid=process.pid, health=health, native_runtime=native)
    print('owned translator ready:', phase, 'pid', process.pid, flush=True)
    return record


def owned_stop(manager, port, phase):
    from carr_library.operations import ResourceBroker
    process = manager._process
    original.require(process is not None, 'Stop has no owned process.')
    started = monotonic()
    manager.stop()
    original.require(process.poll() is not None and not manager.running, 'Owned native cleanup did not finish.')
    original.require(ResourceBroker.for_app(manager.root).snapshot()['leases'] == [], 'Stop leaked a resource lease.')
    with socket.socket() as connection:
        connection.settimeout(2)
        original.require(connection.connect_ex(('127.0.0.1', port)) != 0, 'Stopped port still accepts connections.')
    return dict(phase=phase, pid=process.pid, status='STOPPED', port_closed=True,
                leases_released=True, elapsed_seconds=round(monotonic() - started, 3))


def restart_job(manager, profile, manifest, bundle_root):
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
        started = owned_start(replacement, profile.id, bundle_root, 'resume')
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


def run(library_root, output, *, bundle_root=None):
    from carr_library.assistant.translation_runtime import ManagedTranslation, provider_profile
    from carr_library.assistant.translation_setup import ENGINE, plan
    library_root, output = library_root.absolute(), output.absolute()
    prepared = json.loads((output / 'managed-setup.json').read_text(encoding='utf-8'))
    original.require(prepared['schema'] == 'res09-managed-setup/1'
                     and prepared['status'] == 'SETUP_PASS'
                     and prepared['library_root'] == str(library_root), 'Setup evidence does not name this library.')
    original.require(prepared['module_sha256'] == source_modules(), 'Product/probe source changed after setup.')
    manager = ManagedTranslation(library_root)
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
        first = owned_start(manager, profile.id, bundle_root, 'full-fixture')
        fixture = original.run(selected.endpoint, selected.model, output / 'probe', quality_review=True)
        original.require(fixture['status'] == 'APPLICATION_PATH_PASS', 'The unchanged full fixture did not pass.')
        restart = restart_job(manager, profile, manifest, bundle_root)
        manifest.verify(require_complete=True, require_unlinked=True)
        final_manifest = json.loads(manifest.path.read_text(encoding='utf-8'))
        original.require(initial_manifest == final_manifest, 'Runtime files or identity changed during inference.')
        write(output / 'runtime-manifest-after.json', final_manifest)
        write(output / 'managed-restart-job.json', restart)
        report = dict(schema='res09-managed-runtime/1', status='MANAGED_RUNTIME_PASS',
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
    prepare.add_argument('--port', type=int, default=5091)
    prepare.add_argument('--allow-download', action='store_true', required=True)
    execute = phases.add_parser('run')
    execute.add_argument('--library-root', type=Path, required=True)
    execute.add_argument('--output', type=Path, required=True)
    execute.add_argument('--bundle-root', type=Path,
                         help='Require actual Windows loaded-DLL proof from this verified private bundle.')
    execute.add_argument('--allow-loopback', action='store_true', required=True)
    args = parser.parse_args(argv)
    if args.phase == 'setup':
        result = setup(args.library_root, args.runtime_root, args.output, args.port, args.source_sha)
    else:
        result = run(args.library_root, args.output, bundle_root=args.bundle_root)
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
