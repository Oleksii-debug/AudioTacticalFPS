"""D15-B real public ASR/Qwen/Piper/OCR graph with actual restore process death.

Four complete typed graphs: direct/protected restore and both existing library
formats. Runtime preparation is separate; all inference uses numeric loopback
or local files. No claim about the owner's private worker, linguistic quality,
physical power interruption or NVDA follows from this qualification.
"""
from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import json
from multiprocessing import get_context
import os
from pathlib import Path
import subprocess
import sys
import time
from threading import Event
import urllib.request

import pytest

from carr_library import library_backup, transcription_service
from carr_library.application import LibraryApp
from carr_library.assistant.state import canonical
from carr_library.assistant.translation import TranslationService, language_approval, translation_approval
from carr_library.assistant.translation_qwen import ADAPTER, MODEL, CONTEXT_TOKENS, MAX_OUTPUT_TOKENS
from carr_library.assistant.translation_state import job_parts
from carr_library.assistant.translation_structure import capture_library, source_text
from carr_library.audio import capture_process
from carr_library.audio.engines import PiperEngine
from carr_library.audio.model_manifest import offline_environment
from carr_library.ingest import worker as ingest_worker
from carr_library.providers import BudgetLedger, DirectTransport, ProviderGateway, ProviderProfile, ProfileStore
from carr_library.sync.service import SyncService
from carr_library.transcription_service import TranscriptionService, review_runtime
from scripts.qualification.res12.qualify_public_piper_graph import qualify_public_graph
from tests.storage.test_backup_unified_audio import combined
from tests.storage.test_res12_full_graph_crash_replay import _restore_child
from tests.storage import test_res12_real_complete_graph as complete_graph

ROOT = Path(__file__).resolve().parents[3]
RESTORE_GUARDS = ('asr-runtime-review', 'asr-worker', 'provider-post', 'provider-get',
                  'piper-synthesis', 'ocr-worker', 'owned-child-start', 'subprocess-popen')


def sha(path):
    with Path(path).open('rb') as stream:
        return __import__('hashlib').file_digest(stream, 'sha256').hexdigest()


def digest(raw):
    return sha256(raw).hexdigest()


def verify_restored_export(before, after, hashes, historical_hashes):
    """Require the captured originals and the exact precomputed restored bytes."""
    assert {path.name: sha(path) for path in before.iterdir()} == hashes
    assert {path.name: sha(path) for path in after.iterdir()} == historical_hashes


def asr_storage_evidence(definition, accepted, restored, before_outputs, after_outputs):
    """Retain exact public storage identities without absolute runner paths."""
    fields = ('protocol', 'run_id', 'completion_sha256', 'job_config_sha256',
              'runtime_manifest_sha256', 'model_sha256', 'input_count',
              'output_count', 'output_settings')

    def inventory(rows):
        return [dict(format=kind, source_indexes=list(indexes), path=name,
                     bytes=size, sha256=checksum)
                for (kind, indexes), (name, size, checksum) in sorted(rows.items())]

    return dict(job_id=definition['id'],
        definition_sha256=digest(canonical(definition).encode('utf-8')),
        retained_inputs=[dict(index=index, path=row['path'], bytes=row['bytes'], sha256=row['sha256'])
                         for index, row in enumerate(definition['inputs'])],
        completion_before={key: accepted[key] for key in fields},
        completion_after={key: restored[key] for key in fields},
        outputs_before=inventory(before_outputs), outputs_after=inventory(after_outputs),
        before_runtime_current_verified=accepted['runtime_current_verified'],
        after_runtime_current_verified=restored['runtime_current_verified'],
        restored_historical=restored['historical'], private_supplied_worker='NOT_RUN')


def _guard_receipt(path, observation):
    """A refused call or deliberate death must leave a flushed complete record."""
    if path is None:
        return
    path = Path(path)
    pending = path.with_suffix(path.suffix + '.pending')
    with pending.open('x', encoding='utf-8', newline='\n') as stream:
        json.dump(observation, stream, sort_keys=True)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(pending, path)


@contextmanager
def no_neural_execution(phase, *, evidence_path=None):
    """Observe actual restore entry points, including otherwise swallowed calls.

    Only the restore operation is enclosed here. The complete graph's deliberate
    pending TXT import and independent FFmpeg validation still run afterwards.
    The process-wide launch guards also cover locally imported service aliases.
    """
    observation = {'phase': phase, 'pid': os.getpid(), 'status': 'ARMED',
                   'guards': list(RESTORE_GUARDS), 'attempts': []}
    targets = ((transcription_service, 'review_runtime'), (TranscriptionService, 'run'),
               (DirectTransport, 'post'), (DirectTransport, 'get'),
               (PiperEngine, 'synthesize'), (ingest_worker, '_invoke'),
               (capture_process, 'start_owned_process'), (subprocess, 'Popen'))
    with pytest.MonkeyPatch.context() as patch:
        for label, (owner, name) in zip(RESTORE_GUARDS, targets, strict=True):
            def refuse(*args, _label=label, **kwargs):
                observation['attempts'].append(_label)
                observation['status'] = 'REFUSED'
                _guard_receipt(evidence_path, observation)
                raise AssertionError('Restore attempted forbidden neural work: ' + _label)
            patch.setattr(owner, name, refuse)
        _guard_receipt(evidence_path, observation)
        try:
            yield observation
        finally:
            assert not observation['attempts'], 'Restore suppressed forbidden neural work: ' + repr(observation['attempts'])
    observation['status'] = 'PASS'
    _guard_receipt(evidence_path, observation)


def observed_restore(operation, phase, observations, *args, **kwargs):
    with no_neural_execution(phase) as observation:
        result = operation(*args, **kwargs)
    observations.append(observation)
    return result


def observe_graph_restores(monkeypatch, observations):
    direct, protected = complete_graph.restore_backup, SyncService.restore
    def direct_restore(*args, **kwargs):
        return observed_restore(direct, 'direct-restore', observations, *args, **kwargs)
    def protected_restore(owner, *args, **kwargs):
        return observed_restore(protected, 'protected-restore', observations, owner, *args, **kwargs)
    monkeypatch.setattr(complete_graph, 'restore_backup', direct_restore)
    monkeypatch.setattr(SyncService, 'restore', protected_restore)


def guarded_restore_child(source, destination, checksum, boundary, evidence_path):
    """Reuse the real death injection while retaining an armed zero-call lease."""
    destination = Path(destination)
    expected = destination if boundary == 'claim' else destination / library_backup.DATABASE
    with no_neural_execution('crash-child', evidence_path=evidence_path) as observation:
        publish = library_backup.file_jobs.publish_noreplace
        def observed_publication(source, target, **kwargs):
            result = publish(source, target, **kwargs)
            if Path(target) == expected:
                observation.update(status='CRASH_BOUNDARY_REACHED', boundary=boundary)
                _guard_receipt(evidence_path, observation)
            return result
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(library_backup.file_jobs, 'publish_noreplace', observed_publication)
            _restore_child(source, str(destination), checksum, boundary)
        raise AssertionError('The real restore child returned without abrupt death')


class NoVault:
    def get(self, *args):
        pytest.fail('A public local graph must not read credentials')
    def put(self, *args):
        pytest.fail('A public local graph must not write credentials')
    def delete(self, *args):
        pytest.fail('A public local graph must not delete credentials')


@pytest.fixture(scope='session')
def local_qwen(tmp_path_factory):
    server = Path(os.environ['CARR_RES12_QWEN_SERVER']).resolve(strict=True)
    model = Path(os.environ['CARR_RES12_QWEN_MODEL']).resolve(strict=True)
    lock = json.loads((ROOT / 'packaging/qwen-setup/source-lock.json').read_bytes())
    for name, pin in lock['model']['files'].items():
        selected = model.with_name(name)
        assert selected.stat().st_size == pin['bytes'] and sha(selected) == pin['sha256']
    server_hash = sha(server)
    endpoint = 'http://127.0.0.1:18089'
    folder = tmp_path_factory.mktemp('res12-public-qwen')
    environment = offline_environment()
    if os.name != 'nt':
        environment['LD_LIBRARY_PATH'] = str(server.parent)
    with (folder / 'server.log').open('xb') as output:
        process = capture_process.start_owned_process([
            str(server), '--host', '127.0.0.1', '--port', '18089',
            '--model', str(model), '--alias', MODEL, '--ctx-size', str(CONTEXT_TOKENS),
            '--threads', '2', '--n-gpu-layers', '0', '--temp', '0',
            '--seed', '42', '--n-predict', str(MAX_OUTPUT_TOKENS)],
            stdout=output, stderr=output, cwd=folder, env=environment)
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            deadline = time.monotonic() + 180
            while True:
                assert process.poll() is None, (folder / 'server.log').read_text(encoding='utf-8')[-6000:]
                try:
                    with opener.open(endpoint + '/health', timeout=2) as response:
                        if response.status == 200:
                            break
                except (OSError, ValueError):
                    pass
                assert time.monotonic() < deadline, 'The pinned local Qwen runtime did not become ready'
                time.sleep(.2)
            yield {'endpoint': endpoint, 'server_sha256': server_hash,
                   'model_revision': lock['model']['revision'], 'model_files': lock['model']['files']}
        finally:
            capture_process.stop_owned_process(process)
            # This server sees only the fixed public qualification paragraphs.
            # Retain its real outcome when the gateway correctly masks errors.
            print('PUBLIC_QWEN_SERVER_DIAGNOSTIC: ' + (folder / 'server.log').read_text(
                encoding='utf-8', errors='replace')[-16000:], flush=True)
        assert process.poll() is not None
    assert sha(server) == server_hash
    for name, pin in lock['model']['files'].items():
        assert sha(model.with_name(name)) == pin['sha256']


@pytest.fixture(scope='session')
def approved_asr():
    manifest = Path(os.environ['CARR_RES12_PUBLIC_ASR_MANIFEST']).resolve(strict=True)
    identity = os.environ['CARR_RES12_PUBLIC_ASR_MANIFEST_SHA256']
    settings = {'model': 'small', 'language': 'uk', 'device': 'cpu', 'compute_type': 'int8',
        'parallel_files': 1, 'output_mode': 'separate', 'vad_filter': False,
        'condition_on_previous_text': False,
        'output_txt': True, 'output_srt': True, 'output_vtt': True, 'output_json': True}
    runtime = review_runtime(manifest, settings, expected_sha256=identity)
    assert runtime.manifest.model_id == 'qualification-public-faster-whisper-small'
    return manifest, identity, runtime.settings, runtime.model_sha256


def output_inventory(receipt):
    root = Path(receipt['results_root'])
    rows = {}
    for row in receipt['outputs']:
        path = root / row['path']
        assert path.stat().st_size == row['bytes'] > 0 and sha(path) == row['sha256']
        key = (row['format'], tuple(row['source_indexes']))
        assert key not in rows
        rows[key] = (row['path'], row['bytes'], row['sha256'])
        if row['format'] == 'txt':
            assert path.read_text(encoding='utf-8-sig').strip()
        if row['format'] == 'json':
            actual = json.loads(path.read_bytes())
            assert actual['segments'] and all(s['text'].strip() for s in actual['segments'])
            assert actual['public_model_inference']['engine'] == 'faster-whisper'
            assert actual['public_model_inference']['private_supplied_worker'] == 'NOT_RUN'
    assert set(rows) == {(kind, (i,)) for kind in ('txt', 'srt', 'vtt', 'json') for i in range(2)}
    return rows


def actual_translation(app, workspace, info, route, tmp_path):
    source, target, original = (
        ('en', 'uk', 'The archive preserves the original document.\n\nThe reader checks the saved citation.')
        if route == 'direct' else
        ('uk', 'en', 'Архів зберігає первинний документ.\n\nЧитач перевіряє збережену цитату.'))
    book = app.add_text(workspace, 'Public local translation source', original)
    structure = capture_library(app, [{'workspace': workspace, 'edition': book['edition'],
        'kind': 'document', 'first': 1, 'last': None}], markdown=True)
    value = source_text(structure)
    assert value == original
    calls = []

    class ObservedTransport(DirectTransport):
        def post(self, profile, route, payload, headers, **options):
            assert profile.endpoint == info['endpoint'] and route == '/completion' and not headers
            body = json.loads(payload)
            text = json.loads(body['prompt'].split('<|im_start|>user\n', 1)[1]
                              .split('<|im_end|>\n', 1)[0])['source_text']
            try:
                raw = super().post(profile, route, payload, headers, **options)
            except Exception as exc:
                print('PUBLIC_QWEN_TRANSPORT_DIAGNOSTIC: ' + json.dumps({
                    'exception': type(exc).__name__, 'message': str(exc)},
                    ensure_ascii=False), flush=True)
                raise
            print('PUBLIC_QWEN_RESPONSE_DIAGNOSTIC: ' + raw.decode('utf-8'), flush=True)
            translated = json.loads(json.loads(raw)['content'])['translation']
            calls.append((text, digest(raw), translated))
            return raw

    vault = NoVault()
    profiles = ProfileStore(app.root / 'api-connections.json', vault)
    selected = profiles.save(ProviderProfile('res12-public-qwen', 'Reviewed public local Qwen',
        ADAPTER, info['endpoint'], MODEL, ('translation',), local=True))
    gateway = ProviderGateway(BudgetLedger(app.root / 'api-operations.sqlite'),
        vault=vault, transport=ObservedTransport())
    service = TranslationService(app.root, profiles=profiles, gateway=gateway)
    service.refresh_languages(selected, approval=language_approval(selected))
    preview = service.preview(selected, value, source, target, structure=structure)
    assert preview['calls'] >= 2 and not calls
    def submit():
        return service.submit(selected, value, source, target,
            approval=translation_approval(selected, value, source, target, 0, structure=structure),
            structure=structure, expected_language_catalog_sha256=preview['language_catalog_sha256'])
    identity = submit()
    parts, mask = job_parts(service.jobs.load(identity))
    remote = [i for i, flag in enumerate(mask) if flag]
    stop = Event()
    def progress(done, total, message):
        if done >= remote[0] + 1:
            stop.set()
    assert service.resume(identity, cancelled=stop.is_set, progress=progress)['status'] == 'paused'
    prefix = service.jobs.load(identity)
    assert len(calls) == 1 and prefix['pending'] is None
    service = TranslationService(app.root, profiles=profiles, gateway=gateway)
    assert service.resume(identity)['status'] == 'complete'
    complete = service.jobs.load(identity)
    assert complete['receipts'][:len(prefix['receipts'])] == prefix['receipts']
    assert len(calls) == len(remote)
    for index, (input_text, response_hash, text) in zip(remote, calls, strict=True):
        receipt = complete['receipts'][index]
        assert input_text == parts[index]
        assert receipt['response_sha256'] == response_hash and receipt['text'] == text and text.strip()
    ledger = gateway.ledger.report(identity)
    assert len(ledger) == len(remote) and len({row['id'] for row in ledger}) == len(remote)
    assert all(row['state'] == 'complete' and row['estimate_micros'] == 0 for row in ledger)
    unfinished = submit()
    stop.clear()
    assert service.resume(unfinished, cancelled=stop.is_set, progress=progress)['status'] == 'paused'
    partial = service.jobs.load(unfinished)
    assert len(calls) == len(remote) + 1 and partial['pending'] is None
    out = tmp_path / 'actual-translation-before'
    assert service.export(identity, out)['status'] == 'complete'
    assert (out / 'original.txt').read_bytes() == original.encode('utf-8')
    hashes = {p.name: sha(p) for p in out.iterdir()}
    marker = 'translation-provenance.json'
    payloads = {'original.txt', 'translated.txt', 'bilingual.txt',
                'translation.narration.json', 'structured-bilingual.html',
                'structured-translation.json'}
    assert set(hashes) == payloads | {marker}
    provenance = json.loads((out / marker).read_bytes())
    assert provenance['files'] == {name: hashes[name] for name in payloads}
    assert any(row['operation_id'] is not None for row in complete['receipts'])
    assert all(row['operation_id'] is None or 'decoded_sha256' in row for row in complete['receipts'])
    assert provenance['chunks'] == [{key: value for key, value in row.items() if key != 'text'}
                                    for row in complete['receipts']]
    assert provenance['job_id'] == complete['id']
    assert provenance['source_sha256'] == complete['source_sha256']
    assert provenance['decoded_receipt_evidence'] == [
        'literal' if row['operation_id'] is None else 'ledger-bound'
        for row in complete['receipts']]
    # A backup retains exact receipts, not live provider execution authority.
    # Require all six content payloads and every other provenance field to stay
    # byte-identical; only this explicit authority declaration must change.
    historical_provenance = dict(provenance, decoded_receipt_evidence=[
        'literal' if row['operation_id'] is None else 'checkpoint-only'
        for row in complete['receipts']])
    historical_hashes = dict(hashes)
    historical_hashes[marker] = digest((canonical(historical_provenance) + '\n').encode('utf-8'))
    return (identity, unfinished, complete, partial, hashes, historical_hashes,
            calls, len(calls), source, target)


@pytest.mark.parametrize('route', ['direct', 'protected'])
def test_real_public_neural_complete_graph(combined, tmp_path, monkeypatch, route, approved_asr, local_qwen):
    app, _, page, *_ = combined
    manifest, manifest_identity, settings, model_identity = approved_asr
    assert not manifest.is_relative_to(app.root)
    (identity, unfinished, complete, partial, hashes, historical_hashes,
     calls, before, source, target_language) = actual_translation(
         app, page.location.workspace, local_qwen, route, tmp_path)
    retained = {}

    def before_snapshot(library, result):
        assert library is app and not retained
        folder = Path(result['output']).parent
        chapters = [folder / ('chapter-%06d.wav' % i) for i in (1, 2)]
        service = TranscriptionService(library.root)
        job = service.prepare(chapters, manifest, settings,
            expected_manifest_sha256=manifest_identity, title='D15-B public generated speech')
        definition = service.definition(job)
        assert [row['sha256'] for row in definition['inputs']] == [sha(path) for path in chapters]
        accepted = service.run(job, manifest, timeout=600)
        assert accepted['runtime_current_verified'] is True
        assert accepted['runtime_manifest_sha256'] == manifest_identity
        assert accepted['model_sha256'] == model_identity
        assert accepted['input_count'] == 2 and accepted['output_count'] == 8
        retained.update(job=job, definition=definition, accepted=accepted,
                        inventory=output_inventory(accepted), chapters=chapters)

    def before_restore(backup, checksum):
        boundary = 'claim' if route == 'direct' else 'database'
        interrupted = tmp_path / 'public-neural-interrupted-root'
        guard_path = tmp_path / 'crash-neural-guard.json'
        process = get_context('spawn').Process(target=guarded_restore_child,
            args=(str(backup), str(interrupted), checksum, boundary, str(guard_path)))
        process.start()
        try:
            process.join(180)
            assert not process.is_alive() and process.exitcode == 73
            child_guard = json.loads(guard_path.read_text(encoding='utf-8'))
            assert child_guard == {'phase': 'crash-child', 'pid': process.pid,
                'status': 'CRASH_BOUNDARY_REACHED', 'boundary': boundary,
                'guards': list(RESTORE_GUARDS), 'attempts': []}
            retained['crash_guard'] = child_guard
        finally:
            if process.is_alive():
                process.kill()
                process.join(10)
            process.close()
        assert (interrupted / library_backup.INCOMPLETE).is_file()
        with pytest.raises(ValueError, match='restore is incomplete'):
            LibraryApp(interrupted)
        library_backup.verify_backup(backup, checksum)
        retained['crash_boundary'] = boundary
        # Arm only after initial inference, immediately before the existing
        # graph enters its actual direct or protected restoration. Preserve its
        # later intentional queued import and read-only encoder verification.
        retained['restore_guards'] = observations = []
        observe_graph_restores(monkeypatch, observations)

    qualify_public_graph(combined, tmp_path, monkeypatch, route,
        before_snapshot=before_snapshot, before_restore=before_restore)
    assert retained and not app.root.exists() and all(not p.exists() for p in retained['chapters'])
    assert retained['restore_guards'] == [{'phase': route + '-restore', 'pid': os.getpid(),
        'status': 'PASS', 'guards': list(RESTORE_GUARDS), 'attempts': []}]
    restored_root = tmp_path / 'new-library'
    assert not (restored_root / 'api-connections.json').exists()

    def forbidden(*args, **kwargs):
        pytest.fail('Historical graph replay must not contact a provider, review a runtime or launch a worker')

    with monkeypatch.context() as patch:
        patch.setattr(DirectTransport, 'post', forbidden)
        patch.setattr(DirectTransport, 'get', forbidden)
        patch.setattr(transcription_service, 'review_runtime', forbidden)
        patch.setattr(capture_process, 'start_owned_process', forbidden)
        patch.setattr(subprocess, 'Popen', forbidden)
        restored = TranslationService(restored_root)
        assert restored.jobs.load(identity) == complete and restored.jobs.load(unfinished) == partial
        assert restored.resume(identity)['status'] == 'complete'
        with pytest.raises(PermissionError, match='moved/restored'):
            restored.resume(unfinished)
        assert restored.jobs.load(unfinished) == partial
        assert restored.gateway.ledger.report(identity) == restored.gateway.ledger.report(unfinished) == []
        out = tmp_path / 'actual-translation-after'
        assert restored.export(identity, out)['status'] == 'complete'
        verify_restored_export(tmp_path / 'actual-translation-before', out, hashes, historical_hashes)
        assert len(calls) == before
        assert restored.jobs.load(identity) == complete and restored.jobs.load(unfinished) == partial
        transcript = TranscriptionService(restored_root)
        assert transcript.definition(retained['job']) == retained['definition']
        after = transcript.completed(retained['job'])
        assert after['historical'] is True and after['runtime_current_verified'] is False
        for key in ('run_id', 'completion_sha256', 'job_config_sha256', 'runtime_manifest_sha256',
                    'model_sha256', 'input_count', 'output_count', 'output_settings', 'outputs'):
            assert after[key] == retained['accepted'][key]
        restored_inventory = output_inventory(after)
        assert restored_inventory == retained['inventory']
        asr_storage = asr_storage_evidence(retained['definition'], retained['accepted'], after,
                                          retained['inventory'], restored_inventory)
        for (kind, _), (name, _, _) in retained['inventory'].items():
            if kind == 'txt':
                raw = (Path(after['results_root']) / name).read_bytes().decode('utf-8-sig')
                assert transcript.reading_copy(retained['job'], name).original_text == raw
    assert sha(manifest) == manifest_identity
    print('PUBLIC_NEURAL_COMPLETE_GRAPH: ' + json.dumps({
        'route': route, 'actual_asr_inputs': 2, 'actual_asr_exports': 8,
        'asr_storage': asr_storage,
        'asr_manifest_sha256': manifest_identity, 'asr_model_sha256': model_identity,
        'actual_translation_calls': before, 'translation_direction': source + '-' + target_language,
        'qwen_server_sha256': local_qwen['server_sha256'],
        'qwen_model_revision': local_qwen['model_revision'],
        'exact_translation_export': hashes,
        'exact_restored_translation_export': historical_hashes,
        'restored_translation_authority': 'checkpoint-only; provider execution not transferred',
        'actual_piper_calls': 2,
        'actual_restore_process_exit': 73, 'plain_restore_crash_boundary': retained['crash_boundary'],
        'restore_neural_guards': {'crash': retained['crash_guard'], 'completed': retained['restore_guards']},
        'protected_decoder_process_death': 'NOT_RUN', 'restored_asr_launches': 0,
        'restored_translation_calls': 0, 'restored_piper_calls': 0,
        'old_root_detached': True, 'moved_permissions_refused': True,
        'private_supplied_worker': 'NOT_RUN', 'language_quality': 'NOT_RUN',
        'native_nvda': 'NOT_RUN', 'physical_power_cut': 'NOT_RUN'}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    # A real file entry point is required by multiprocessing's Windows/POSIX
    # spawn bootstrap. Running pytest from stdin would leave '<stdin>' as the
    # child main path and fail before reaching the actual restore boundary.
    from scripts.ci_check import NETWORK_POLICY
    exec(NETWORK_POLICY, {})
    raise SystemExit(pytest.main(['-q', '-s', '--import-mode=importlib',
                                 *sys.argv[1:], str(Path(__file__).resolve())]))
