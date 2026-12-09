"""Exact source composition: CLI + durable job + real contextual bridge + pinned native model.

Only synthetic documents. The old prepared runtime remains unchanged; patched bridge
source is loaded in a separate process after the original inventory is admitted.
This is component qualification, not an installed product or quality verdict.
"""
import argparse
from contextlib import redirect_stdout
from hashlib import sha256
import importlib.util
import io
import json
import os
import secrets
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Event
import time

FAMILY = 'hy-mt3-7b-q8_0-llama-cpu-1'
WEIGHTS = 'f116ef733c802630375183ba5f6c8f92506f2d354ed708f5b2b9efb7cf621849'
LOCK = '18a5563388cb5f07fe5c211493d2969b023997ef8de6ef5bb034d80278409e51'
GATEWAY = '65a4cb3afca04355afaab9cea5ae9f26377ef696'
CLI_BLOB = '992513d48987219c8c7d9da3217e0037804decc3'
WIRE_HASHES = {
    'resonance_hymt3_protocol': 'cb1f439798aca2527d5eda00fc557a879c746fda4b3605f3888864b1d85fd54c',
    'resonance_hymt3_bridge': 'aa147082177b65af131eef4402b506dff9d94612441b6191cf58fc636c660784',
}
CASES = (
    ('en', 'uk',
     'The spring broke in spring, not in winter.\n\nThe children saw the cranes near the construction site.',
     'The first sentence concerns a mechanical component and the season; the second refers to heavy construction machinery, not birds.'),
    ('uk', 'en',
     'Майстер замінив кран на кухні, а не на будівництві.\n\nВін знайшов ключ від дверей біля джерела.',
     'The first object controls water in a kitchen; the second opens a door and the location is a natural water source.'),
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(value):
    return sha256(value).hexdigest()


def json_file(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def source_identity(path):
    raw = path.read_bytes()
    return {'bytes': len(raw), 'sha256': digest(raw)}


def bridge_worker(args):
    # Isolate canonical setup dependencies from the gateway's app source.
    project = args.canonical / 'carr-library'
    sys.path[:0] = [str(project / 'src'), str(project)]
    spec = importlib.util.spec_from_file_location('context_setup', project / 'packaging/setup_local_translation.py')
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    helper._windows()
    lock, _, _ = helper.inputs()
    names = ('resonance_hymt3_protocol', 'resonance_hymt3_bridge')
    support = {name: args.wire / 'carr-library/packaging/hymt3-setup' / (name + '.py') for name in names}
    raw = {name: path.read_bytes() for name, path in support.items()}
    reviewed = {name: source_identity(path) for name, path in support.items()}
    require(all(reviewed[name]['sha256'] == WIRE_HASHES[name] and
                reviewed[name]['sha256'] != lock['support'][name + '.py']['sha256'] for name in names),
            'Both contextual source files must be the reviewed patch postimages.')
    protocol, bridge = (helper._module(name, raw[name]) for name in names)
    require(protocol.CONTEXT_ROUTE == '/translate-context', 'Wrong contextual route.')
    def ready(info):
        target = args.output / 'ready.json'
        tmp = target.with_suffix('.tmp')
        json_file(tmp, {**info, 'diagnostic_source_support': reviewed,
                        'worker_pid': os.getpid(), 'worker_parent_pid': os.getppid(),
                        'challenge': args.challenge})
        os.replace(tmp, target)
    try:
        with helper.verified_runtime(args.manifest, cancelled=args.stop_file.exists) as (root, value, identity):
            executables = [root / name for name in value['files']
                           if name.startswith('native/') and Path(name).name == 'llama-server.exe']
            require(len(executables) == 1, 'Expected one pinned native server.')
            with tempfile.TemporaryDirectory(prefix='res09-context-native-') as temporary:
                result = bridge.serve(protocol, executables[0],
                    root / lock['assets']['model']['destination'], Path(temporary),
                    port=value['port'], cancelled=args.stop_file.exists, on_ready=ready, identity=identity)
            require(result == {'status': 'STOPPED', 'owned_family_stopped': True, 'registered': False},
                    'Native stop not confirmed.')
    except InterruptedError as exc:
        require(args.stop_file.exists() and str(exc) == 'The local translator was stopped.'
                and not getattr(exc, '__notes__', ()) and exc.__cause__ is None,
                'Unexpected native interruption.')
    json_file(args.output / 'bridge-stop.json', {'status': 'STOPPED', 'owned_family_stopped': True})


def exercise(args, info, local):
    project = args.gateway / 'carr-library'
    # Source-only isolated entry: the existing ingest code imports bootstrap
    # from the project root, not from the src package.
    sys.path[:0] = [str(project / 'src'), str(project)]
    from carr_library import translation_cli as cli
    from carr_library.application import LibraryApp
    from carr_library.assistant.translation import TranslationService, language_approval
    from carr_library.assistant.translation_state import HYMT_CONTEXT_SCHEMA, job_parts, rendered_translation
    from carr_library.providers import (BudgetLedger, DirectTransport, ProviderGateway,
                                        ProviderProfile, ProfileStore, HYMT_CONTEXT_MODEL)
    require(HYMT_CONTEXT_MODEL == FAMILY, 'Wrong gateway model alias.')
    calls = []
    class NoVault:
        def get(self, *a): raise AssertionError('No credential lookup.')
        def put(self, *a): raise AssertionError('No credential write.')
        def delete(self, *a): raise AssertionError('No credential delete.')

    class ObservedTransport(DirectTransport):
        def post(self, profile, route, payload, headers, **kwargs):
            require(profile.endpoint == info['endpoint'] and route == '/translate-context' and not headers,
                    'Unexpected endpoint, route or credential headers.')
            body = json.loads(payload)
            require(set(body) == {'q','source','target','format','background'} and body['format'] == 'text',
                    'Unexpected contextual request.')
            raw = super().post(profile, route, payload, headers, **kwargs)
            calls.append({'body': body, 'request_sha256': digest(payload),
                          'response_sha256': digest(raw), 'response_hex': raw.hex()})
            return raw

    app = LibraryApp(local / 'library')
    vault = NoVault()
    profiles = ProfileStore(app.root / 'api-connections.json', vault)
    profile = profiles.save(ProviderProfile(id='context-local', name='Hy-MT3 synthetic qualification',
                provider='libretranslate-local', endpoint=info['endpoint'], model=FAMILY,
                capabilities=('translation',), local=True))
    gateway = ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'),
                              vault=vault, transport=ObservedTransport())
    def new_service():
        return TranslationService(app.root, profiles=profiles, gateway=gateway)
    service = new_service()
    service.refresh_languages(profile, approval=language_approval(profile))
    def invoke(service, command, *params, expected=0):
        stream = io.StringIO()
        with redirect_stdout(stream):
            code = cli.main.__wrapped__(['--data-dir', str(app.root), command, *params],
                                       service_factory=lambda _: service)
        result = json.loads(stream.getvalue())
        require(code == expected, 'Unexpected CLI result: ' + repr(result))
        return result

    summaries = []
    for source, target, original, background in CASES:
        start = len(calls)
        input_file, context_file = local / (source + '.txt'), local / (source + '-context.txt')
        input_file.write_bytes(original.encode('utf-8'))
        context_file.write_bytes(background.encode('utf-8'))
        common = ('--profile', profile.id, '--input', str(input_file), '--source', source,
                  '--target', target, '--budget-micros', '0', '--background-file', str(context_file))
        preview = invoke(service, 'preview', *common)
        require(preview['schema'] == 'carr-translation-review/2'
                and preview['background_sha256'] == digest(background.encode('utf-8'))
                and preview['background'] == background and len(calls) == start,
                'Preview failed to bind exact context without inference.')
        approved = ('--approve-profile', profile.fingerprint, '--approve-preview',
                    preview['review_sha256'], '--approve-transfer')
        context_file.write_bytes(b'Changed context.')
        refused = invoke(service, 'queue', *common, *approved, expected=1)
        require(refused['status'] == 'error' and 'Preview and approve' in refused['message']
                and len(calls) == start, 'Changed context was not refused before inference.')
        context_file.write_bytes(background.encode('utf-8'))
        queued = invoke(service, 'queue', *common, *approved)
        require(queued['status'] == 'queued' and len(calls) == start, 'Queue unexpectedly executed.')
        jobid = queued['id']
        initial = service.jobs.load(jobid)
        parts, mask = job_parts(initial)
        remote = [index for index, value in enumerate(mask) if value]
        require(initial['schema'] == HYMT_CONTEXT_SCHEMA and initial['source_text'] == original
                and initial['background'] == background and 2 <= len(remote) <= 8,
                'Unexpected initial contextual checkpoint or chunk count.')
        require(initial['approval']['max_calls'] == len(remote), 'Unexpected approval count.')
        stop = Event()
        def progress(completed, total, message):
            if completed >= remote[0] + 1:
                stop.set()
        result = service.resume(jobid, cancelled=stop.is_set, progress=progress,
                                expected_job_sha256=queued['job_sha256'])
        require(result['status'] == 'paused' and len(calls) == start + 1, 'Expected one real call before pause.')
        paused = service.jobs.load(jobid)
        json_file(args.output / (source + '-paused.json'), paused)
        require(len(paused['receipts']) == remote[0] + 1 and paused['pending'] is None,
                'Expected a durable accepted prefix without an uncertain request.')
        service = new_service()
        inspected = invoke(service, 'inspect', '--job', jobid)
        require(inspected['background_sha256'] == digest(background.encode('utf-8')),
                'Reopened context identity changed.')
        result = invoke(service, 'run', '--job', jobid, '--allow-network',
                        '--approve-job-sha256', inspected['job_sha256'])
        require(result['status'] == 'complete', 'Real contextual job did not complete.')
        finished = service.jobs.load(jobid)
        require(finished['receipts'][:len(paused['receipts'])] == paused['receipts']
                and len(calls) - start == len(remote), 'Accepted prefix was changed or replayed.')
        ledger = gateway.ledger.report(jobid)
        require(len(ledger) == len(remote) and len({row['id'] for row in ledger}) == len(remote)
                and all(row['estimate_micros'] == 0 and row['state'] == 'complete' for row in ledger),
                'Unexpected ledger reservation or duplicate.')
        actual = calls[start:]
        for index, wire in zip(remote, actual):
            row = finished['receipts'][index]
            require(wire['body'] == {'q':parts[index],'source':source,'target':target,'format':'text',
                    'background':background} and wire['response_sha256'] == row['response_sha256']
                    and json.loads(bytes.fromhex(wire['response_hex']))['translatedText'] == row['text'],
                    'Wire/receipt binding failed.')
        export = args.output / ('export-' + source)
        invoke(service, 'export', '--job', jobid, '--destination', str(export))
        manifest = json.loads((export / 'translation-provenance.json').read_text(encoding='utf-8'))
        require((export / 'original.txt').read_bytes() == original.encode('utf-8')
                and manifest['schema'] == 'carr-translation-export/5'
                and manifest['background_sha256'] == digest(background.encode('utf-8'))
                and 'background' not in manifest and bool(rendered_translation(finished).strip()),
                'Original, derivative or context lineage failed.')
        require(all(digest((export / name).read_bytes()) == expected for name, expected in manifest['files'].items()),
                'Export hash mismatch.')
        json_file(args.output / (source + '-complete.json'), finished)
        json_file(args.output / (source + '-ledger.json'), ledger)
        json_file(args.output / (source + '-wire.json'), actual)
        before = len(calls)
        require(service.resume(jobid)['status'] == 'complete' and len(calls) == before,
                'Completed job unexpectedly replayed.')
        summaries.append({'direction': source + '-' + target, 'calls': len(remote),
                          'prefix_receipts': len(paused['receipts']), 'export_files': len(manifest['files']) + 1})
    json_file(args.output / 'summary.json', {'status': 'SOURCE_COMPOSITION_EXECUTED', 'gateway': GATEWAY,
              'cli_blob': CLI_BLOB, 'directions': summaries, 'quality': 'NOT_RUN',
              'installed_product': False, 'native_keyboard_nvda': 'NOT_RUN'})


def validate_ready(info, launcher_pid, challenge):
    # Windows venv python.exe can be a redirector: the interpreter is its
    # direct child, not necessarily the PID returned by Popen. The native
    # bridge has already verified the listening socket belongs to itself.
    require(type(info.get('worker_pid')) is int and info['worker_pid'] > 0
            and info.get('bridge_pid') == info['worker_pid']
            and (info['worker_pid'] == launcher_pid or info.get('worker_parent_pid') == launcher_pid)
            and info.get('challenge') == challenge,
            'Unexpected bridge process lineage: launcher=%r worker=%r parent=%r' %
            (launcher_pid, info.get('worker_pid'), info.get('worker_parent_pid')))
    require(info['family'] == FAMILY and info['model_sha256'] == WEIGHTS
            and info['source_lock_sha256'] == LOCK and info['api_weight_attestation'] is False
            and info['endpoint'].startswith('http://127.0.0.1:'),
            'Unexpected native model or endpoint identity.')
    require({k: v['sha256'] for k, v in info['diagnostic_source_support'].items()} == WIRE_HASHES,
            'Unexpected patched bridge identity.')


def parent(args):
    require(args.allow_loopback and not args.output.exists(), 'Explicit loopback and new evidence directory required.')
    args.output.mkdir()
    with tempfile.TemporaryDirectory(prefix='res09-context-app-', dir=args.output.parent.parent) as temp:
        local = Path(temp)
        args.stop_file = local / 'stop.txt'
        challenge = secrets.token_hex(32)
        with (args.output / 'bridge.log.txt').open('x', encoding='utf-8') as log:
            command = [sys.executable, '-I', '-B', '-X', 'utf8', str(Path(__file__).resolve()),
                       '--bridge-worker', '--canonical', str(args.canonical), '--wire', str(args.wire),
                       '--gateway', str(args.gateway), '--manifest', str(args.manifest), '--output', str(args.output),
                       '--stop-file', str(args.stop_file), '--challenge', challenge]
            child = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
            primary = None
            try:
                ready = args.output / 'ready.json'
                deadline = time.monotonic() + 600
                while not ready.exists():
                    require(child.poll() is None and time.monotonic() < deadline, 'Native bridge did not become ready.')
                    time.sleep(.2)
                info = json.loads(ready.read_text(encoding='utf-8'))
                validate_ready(info, child.pid, challenge)
                require(child.poll() is None, 'Bridge launcher exited after readiness.')
                json_file(args.output / 'launcher.json', {'launcher_pid': child.pid,
                          'worker_pid': info['worker_pid'], 'worker_parent_pid': info['worker_parent_pid']})
                exercise(args, info, local)
            except BaseException as exc:
                primary = exc
            finally:
                args.stop_file.write_text('stop\n', encoding='utf-8')
                try:
                    code = child.wait(timeout=90)
                    require(code == 0 and (args.output / 'bridge-stop.json').exists(), 'Native bridge stop failed.')
                except BaseException as exc:
                    if child.poll() is None:
                        child.terminate()
                        child.wait(timeout=30)
                    if primary is None:
                        primary = exc
                    else:
                        primary.add_note('Native cleanup failed: ' + repr(exc))
            if primary is not None:
                raise primary.with_traceback(primary.__traceback__)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('canonical','wire','gateway','manifest','output'):
        parser.add_argument('--' + key, required=True, type=Path)
    parser.add_argument('--allow-loopback', action='store_true')
    parser.add_argument('--bridge-worker', action='store_true')
    parser.add_argument('--stop-file', type=Path)
    parser.add_argument('--challenge')
    args = parser.parse_args()
    if args.bridge_worker:
        require(args.stop_file is not None and args.challenge is not None and len(args.challenge) == 64,
                'Owned worker stop marker and challenge required.')
        bridge_worker(args)
    else:
        parent(args)


if __name__ == '__main__':
    main()
