"""Exact saved-model data shared by native Windows and engine-free Linux replay.

The ASR bytes are a reviewed historical supplied-worker completion, never a
replacement worker or a fresh inference claim. All other actual model data is
produced by the existing opt-in Windows qualification before this snapshot.
"""
from contextlib import closing
from dataclasses import asdict
from hashlib import sha256
import json
from multiprocessing import get_context
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import shutil
import sqlite3
import stat
import subprocess
import sys
from tempfile import gettempdir
import zipfile

import pytest

from carr_library import library_backup
from carr_library.application import LibraryApp
from carr_library.assistant import AssistantService
from carr_library.assistant.translation import TranslationService
from carr_library.audio import media_backup, media_conversion
from carr_library.audio import capture_process
from carr_library.audio.jobs import file_identity, regular_file, verified_reader
from carr_library.audio.engines import VoiceRegistry
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.voice_profiles import VoiceProfileStore, ManagedVoiceEngine
from carr_library.ingest import worker
from carr_library.providers import DirectTransport
from carr_library.reader.narration import NarrationStore
from carr_library.reader.reading_state import ReadingState
from carr_library.runtime_settings import EngineProfileStore
from carr_library.sync.service import SyncService
from carr_library.transcription_backup import state_paths, verify_saved_completion
from carr_library.transcription_service import TranscriptionService
from carr_library.transcription_state import read_definition
from carr_library.ui.audio_studio import StudioController
from tests.audio.test_res12_media_graph import JOB as MEDIA
from tests.storage.test_res12_full_graph_crash_replay import _restore_child
from tests.storage.test_res12_real_complete_graph import graph, sidecar_hashes
from tests.storage.test_res12_real_ocr_replay import _receipt

ROOT = Path(__file__).resolve().parents[3]
ASR = '491859a552d243688b54f5c6e696efa3'
PACKET_SHA256 = '0f21293b0ffba6e54be8edaa72216e6f383bd3bc3af0491405992fa0a184de31'
COMPLETION_SHA256 = '5adeffc125132efdcbfe0aa3a74e0288d4844ab57d6f3b647f46e451d1d714ad'
MODEL_SHA256 = '991518d3e6b6b081d77cbfa5ff6d3e144975b60dbbbc0e88ea0b05b1edb5ccae'
PASSWORD = 'Synthetic protected complete graph 2026 Ω'
CASES = ('v1-direct', 'v1-protected', 'v2-direct', 'v2-protected')
EXPORT_FILES = frozenset({'original.txt', 'translated.txt', 'bilingual.txt',
    'translation.narration.json', 'structured-translation.json', 'structured-bilingual.html'})
PROVENANCE = 'translation-provenance.json'


def digest(raw):
    return sha256(raw).hexdigest()


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8') + b'\n'


def normalized(value):
    return json.loads(json_bytes(value))


def owned(root, relative):
    assert type(relative) is str and relative and '\\' not in relative
    name = PurePosixPath(relative)
    assert not name.is_absolute() and not PureWindowsPath(relative).drive
    assert name.as_posix() == relative and not any(part in ('', '.', '..') for part in name.parts)
    path = root
    assert not root.is_symlink()
    for part in name.parts:
        path = path / part
        assert not path.is_symlink()
    assert path.resolve().is_relative_to(root.resolve())
    return path


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write(json_bytes(value))


def packet():
    """Admit only the exact reviewed public packet, before writing any member."""
    path = ROOT / 'tests/fixtures/res12_retained_asr_uk.zip'
    raw = path.read_bytes()
    assert len(raw) == 462433 and digest(raw) == PACKET_SHA256
    with zipfile.ZipFile(path) as archive:
        rows = archive.infolist()
        assert len(rows) == 22 and len({row.filename for row in rows}) == 22
        assert sum(row.file_size for row in rows) < 1024 * 1024
        for row in rows:
            name = PurePosixPath(row.filename)
            assert not row.is_dir() and not name.is_absolute()
            assert '..' not in name.parts and '\\' not in row.filename
            assert name.as_posix() == row.filename
            assert not stat.S_ISLNK(row.external_attr >> 16)
        provenance = json.loads(archive.read('PROVENANCE.json'))
        assert provenance['review'] == 'PUBLIC_SYNTHETIC_DATA_REVIEW_PASS'
        assert provenance['original_inference']['source_commit'] == '640b0d7c30dbd33ead7c583a6c2b2ae923225bbc'
        assert provenance['original_inference']['completion_sha256'] == COMPLETION_SHA256
        assert provenance['original_inference']['model_sha256'] == MODEL_SHA256
        assert provenance['original_inference']['qualification_status'] == 'PASS'
        files = provenance['files']
        assert len(files) == 20 and sum(row['bytes'] for row in files) == 775309
        assert set(archive.namelist()) == {row['path'] for row in files} | {
            'PROVENANCE.json', 'provenance/corroborating-corpus-manifest.json'}
        admitted = {}
        for row in files:
            assert row['path'].startswith('transcription-jobs/' + ASR + '/')
            data = archive.read(row['path'])
            assert len(data) == row['bytes'] and digest(data) == row['sha256']
            admitted[row['path']] = data
        corpus = archive.read('provenance/corroborating-corpus-manifest.json')
        assert digest(corpus) == provenance['independent_audio_provenance']['corpus_manifest_sha256']
        assert all(row['sha256'] == row['corpus_row']['sha256'] for row in provenance['inputs'])
    return provenance, admitted


def verify_asr(root):
    provenance, admitted = packet()
    expected = {name: digest(raw) for name, raw in admitted.items()}
    retained = {path.relative_to(root).as_posix(): digest(path.read_bytes())
                for path in state_paths(root) if ASR in path.parts}
    assert retained == expected
    job = root / 'transcription-jobs' / ASR
    receipt = verify_saved_completion(job, read_definition(job))
    assert receipt['historical'] is True and receipt['runtime_current_verified'] is False
    assert receipt['input_count'] == 3 and receipt['output_count'] == 12
    assert receipt['completion_sha256'] == COMPLETION_SHA256
    assert receipt['model_sha256'] == MODEL_SHA256
    service = TranscriptionService(root)
    assert service.completed(ASR) == receipt
    for row in receipt['outputs']:
        selected = Path(receipt['results_root']) / row['path']
        assert digest(selected.read_bytes()) == row['sha256']
        reading = service.reading_copy(ASR, row['path'])
        assert reading.original_text == selected.read_text(encoding='utf-8-sig')
        assert reading.current_text == reading.original_text
    stable = {key: value for key, value in receipt.items() if key not in ('job_root', 'results_root')}
    return dict(status='PASS', packet_sha256=PACKET_SHA256, receipt=stable,
                durable_files=20, durable_bytes=775309, exact_hashes=expected,
                original_inference=provenance['original_inference'], fresh_inference_calls=0)


def admit_asr(root):
    _, files = packet()
    assert not (root / 'transcription-jobs' / ASR).exists()
    for name, raw in files.items():
        path = root.joinpath(*PurePosixPath(name).parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(raw)
    return verify_asr(root)


def verify_restored_export(before, after, complete, expected_hashes):
    """Admit only the documented live-ledger -> checkpoint-only field change."""
    assert set(expected_hashes) == EXPORT_FILES | {PROVENANCE}
    original = {path.name: path.read_bytes() for path in before.iterdir()}
    restored = {path.name: path.read_bytes() for path in after.iterdir()}
    assert set(original) == set(restored) == set(expected_hashes)
    assert {name: digest(raw) for name, raw in original.items()} == expected_hashes
    assert all(restored[name] == original[name] for name in EXPORT_FILES)
    report = json.loads(original[PROVENANCE])
    receipts = complete['receipts']
    assert receipts and any(row['operation_id'] is not None for row in receipts)
    assert all(row['operation_id'] is None or 'decoded_sha256' in row for row in receipts)
    live = ['literal' if row['operation_id'] is None else 'ledger-bound' for row in receipts]
    offline = ['literal' if row['operation_id'] is None else 'checkpoint-only' for row in receipts]
    assert report['decoded_receipt_evidence'] == live
    assert report['chunks'] == [{key: value for key, value in row.items() if key != 'text'}
                                for row in receipts]
    assert report['job_id'] == complete['id'] and report['source_sha256'] == complete['source_sha256']
    assert report['files'] == {name: expected_hashes[name] for name in EXPORT_FILES}
    expected = dict(report, decoded_receipt_evidence=offline)
    assert restored[PROVENANCE] == json_bytes(expected)
    return dict(status='PASS', changed_field='decoded_receipt_evidence',
                before_evidence=live, after_evidence=offline,
                before_sha256=expected_hashes[PROVENANCE], after_sha256=digest(restored[PROVENANCE]),
                provider_ledger_restored=False, unchanged_files=report['files'])


def capture(app, combined, backup, checksum, directory, route, actual, audio, stopped):
    """Retain only the canonical portable allowlist and public receipts."""
    assert directory.name in CASES and not directory.exists()
    directory.mkdir(parents=True)
    library_backup.verify_backup(backup, checksum)
    shutil.copytree(backup, directory / 'backup')
    library_backup.verify_backup(directory / 'backup', checksum)
    _, studio_root, page, bookmark, reading, draft = combined
    workspace = page.location.workspace
    service = TranslationService(app.root)
    jobs = {identity: service.jobs.load(identity) for identity in service.jobs.identities()}
    assert len(jobs) == 5 and actual['identity'] in jobs and actual['unfinished'] in jobs
    exports = {}
    (directory / 'before').mkdir()
    # Use the original live gateway for the actual job; the default service uses
    # the same durable ledger, so every exported completed receipt remains bound.
    for identity, job in jobs.items():
        if job['status'] == 'complete':
            out = directory / 'before' / identity
            assert service.export(identity, out)['status'] == 'complete'
            exports[identity] = {path.name: digest(path.read_bytes()) for path in out.iterdir()}
    assert len(exports) == 2
    assert jobs[actual['identity']] == actual['complete']
    assert jobs[actual['unfinished']] == actual['partial']
    assert exports[actual['identity']] == actual['hashes']
    token = 'Railway' if route == 'direct' else 'Залізниця'
    requests = [row for row in app.import_requests(workspace) if row['state'] == 'complete']
    assert len(requests) == 1
    request = requests[0]['request_id']
    hit, = app.search(workspace, token)
    assert hit.verified
    with closing(sqlite3.connect(app.database)) as db:
        references = db.execute('SELECT DISTINCT workspace,topic FROM research_evidence').fetchall()
    assert len(references) == 1
    evidence = [{'workspace': w, 'topic': t, 'items': [asdict(item) for item in app.evidence(w, t)]}
                for w, t in references]
    batches = app.import_batches(workspace)
    assert len(batches) == 1
    manifest = json.loads((backup / 'manifest.json').read_bytes())
    data = dict(schema='resonance-retained-model-graph/1', case=directory.name, route=route,
        backup_sha256=checksum, graph_sha256=digest(repr(graph(app.database)).encode('utf-8')),
        workspace=workspace, location=asdict(page.location), bookmark=asdict(bookmark),
        reading=asdict(reading), draft=asdict(draft), studio=studio_root.relative_to(app.root).as_posix(),
        evidence=evidence, batches=normalized(batches),
        voice_profiles=VoiceProfileStore(app.root).snapshot().profiles,
        assistant_jobs=AssistantService(app).store.identities(),
        translation_jobs=jobs, translation_exports=exports, actual_translation=actual,
        audio=audio, model_shutdown=stopped, asr=verify_asr(app.root),
        ocr=dict(request=request, token=token, quote=hit.quote,
                 receipt=_receipt(app, workspace, request)),
        media_definition=media_conversion.read_definition(app.root / media_backup.DIRECTORY / MEDIA),
        sidecars=sidecar_hashes(backup / 'sidecars', manifest),
        originals={path.name: digest(path.read_bytes()) for path in (backup / 'originals').iterdir()},
        source_modules={path.relative_to(ROOT).as_posix(): digest(path.read_bytes())
                        for path in sorted((ROOT / 'src').rglob('*.py'))})
    assert data['model_shutdown']['owned_family_stopped'] is True
    assert len(data['sidecars']) > 45 and len(data['voice_profiles']) == 1
    assert not any(name == 'api-connections.json' or name.startswith('api-operations.sqlite')
                   for name in data['sidecars'])
    return normalized(data)


def retain_portable(tmp_path, directory, metadata):
    if metadata['route'] == 'protected':
        folder = tmp_path / 'protected-portable'
        reader = SyncService(LibraryApp(tmp_path / 'portable-receipt-reader'))
        receipts = reader.list(folder)
        assert len(receipts) == 1
        token = receipts[0]['id']
        assert reader.inspect(folder, token, PASSWORD)['verified']
        shutil.copytree(folder, directory / 'portable')
        metadata['portable_token'] = token
        metadata['portable_hashes'] = {path.relative_to(folder).as_posix(): digest(path.read_bytes())
                                      for path in sorted(folder.rglob('*')) if path.is_file()}
    write(directory / 'receipt.json', metadata)


def abrupt_restore(backup, destination, checksum, boundary):
    process = get_context('spawn').Process(target=_restore_child,
        args=(str(backup), str(destination), checksum, boundary))
    process.start()
    try:
        process.join(120)
        assert not process.is_alive(), 'Restore did not reach actual publication boundary'
        assert process.exitcode == 73
    finally:
        if process.is_alive():
            process.kill()
            process.join(10)
        process.close()
    assert (destination / library_backup.INCOMPLETE).is_file()
    with pytest.raises(ValueError, match='restore is incomplete'):
        LibraryApp(destination)
    library_backup.verify_backup(backup, checksum)


def replay(directory, destination, monkeypatch):
    """The same actual payload, real interrupted restore and checks on both OSes."""
    metadata = json.loads((directory / 'receipt.json').read_bytes())
    assert metadata['schema'] == 'resonance-retained-model-graph/1'
    assert metadata['case'] == directory.name and directory.name in CASES
    assert {path.relative_to(ROOT).as_posix(): digest(path.read_bytes())
            for path in sorted((ROOT / 'src').rglob('*.py'))} == metadata['source_modules'], \
        'Production source differs from actual graph'
    for name in metadata['source_modules']:
        owned(ROOT, name)
    backup, checksum = directory / 'backup', metadata['backup_sha256']
    manifest = library_backup.verify_backup(backup, checksum)
    # The verifier's public result is not a manifest; retain the exact signed bytes.
    manifest = json.loads((backup / 'manifest.json').read_bytes())
    assert sidecar_hashes(backup / 'sidecars', manifest) == metadata['sidecars']
    boundary = 'claim' if metadata['route'] == 'direct' else 'database'
    abrupt_restore(backup, destination.with_name(destination.name + '-interrupted'), checksum, boundary)
    def forbidden(*args, **kwargs):
        pytest.fail('A restored retained graph must not launch inference, OCR or provider requests')

    # Re-attesting a saved OCR quotation renders the original PDF page. This is
    # ordinary source verification, not OCR or model inference. Admit only the
    # exact saved PDF/page/renderer fingerprint through the existing owned child.
    with closing(sqlite3.connect((backup / 'library.sqlite').as_uri() + '?mode=ro', uri=True)) as db:
        reviews = db.execute('SELECT r.asset,v.physical,v.renderer,v.render_sha256 '
            'FROM source_page_review v JOIN revision r ON r.workspace=v.workspace '
            'AND r.edition=v.edition AND r.id=v.revision WHERE v.active=1').fetchall()
    admitted_renders = {(asset, physical): {'renderer': renderer, 'fingerprint': fingerprint}
                        for asset, physical, renderer, fingerprint in reviews}
    assert len(admitted_renders) == 1
    for (asset, _physical) in admitted_renders:
        assert metadata['originals'][asset + '.pdf'] == asset
        assert digest(owned(backup / 'originals', asset + '.pdf').read_bytes()) == asset
    render_calls = []
    render_invoke = worker._invoke
    original_start = capture_process.start_owned_process
    original_popen = subprocess.Popen
    package_root = Path(worker.__file__).resolve().parents[2]
    roots = [str(package_root)]
    if (package_root.parent / 'bootstrap/vendor/cairn_extractors/hasher.py').is_file():
        roots.append(str(package_root.parent))
    bootstrap = ("import sys,runpy; sys.path[:0]=sys.argv[1:]; "
                 "runpy.run_module('carr_library.ingest.worker',run_name='__main__')")
    command = [sys.executable, '-I', '-B', '-X', 'utf8', '-c', bootstrap, *roots]

    def render_only(message, **options):
        assert type(message) is dict and set(message) == {'action', 'source', 'sha256', 'physical', 'timeout'}
        assert message['action'] == 'render' and message['timeout'] == options['timeout'] == 30
        assert set(options) == {'timeout', 'cancelled'} and callable(options['cancelled'])
        assert type(message['physical']) is int and type(message['sha256']) is str
        expected = admitted_renders[(message['sha256'], message['physical'])]
        source = Path(message['source'])
        assert source.name == 'page-source.pdf' and source.parent.name.startswith('carr-review-')
        assert source.parent.parent.resolve() == Path(gettempdir()).resolve()
        identity = file_identity(regular_file(source))
        with verified_reader(source, expected_identity=identity) as held:
            assert digest(held.read()) == message['sha256']
            starts = []

            def checked_start(args, **kw):
                assert args == command and set(kw) == {'stdin_file', 'stdout', 'stderr', 'env'}
                stream = kw['stdin_file']
                assert stream.tell() == 0
                raw = stream.read()
                assert raw == worker.canonical(message).encode('utf-8')
                stream.seek(0)
                assert all(stat.S_ISREG(os.fstat(kw[key].fileno()).st_mode) for key in ('stdin_file', 'stdout', 'stderr'))
                starts.append(message['sha256'])
                with monkeypatch.context() as native:
                    native.setattr(subprocess, 'Popen', original_popen)
                    return original_start(args, **kw)

            with monkeypatch.context() as native:
                native.setattr(capture_process, 'start_owned_process', checked_start)
                result = render_invoke(message, **options)
            assert starts == [message['sha256']] and result == expected
            assert file_identity(regular_file(source)) == identity
            held.seek(0)
            assert digest(held.read()) == message['sha256']
        render_calls.append(dict(source_sha256=message['sha256'], physical=message['physical'], **expected))
        return result

    def guards(patch):
        patch.setattr(DirectTransport, 'post', forbidden)
        patch.setattr(DirectTransport, 'get', forbidden)
        patch.setattr(TranscriptionService, 'run', forbidden)
        patch.setattr(worker, '_invoke', render_only)
        patch.setattr(capture_process, 'start_owned_process', forbidden)
        patch.setattr(subprocess, 'Popen', forbidden)

    with monkeypatch.context() as restore_patch:
        guards(restore_patch)
        if metadata['route'] == 'protected':
            portable = directory / 'portable'
            assert {path.relative_to(portable).as_posix(): digest(path.read_bytes())
                    for path in portable.rglob('*') if path.is_file()} == metadata['portable_hashes']
            for name in metadata['portable_hashes']:
                owned(portable, name)
            reader = SyncService(LibraryApp(destination.with_name(destination.name + '-reader')))
            assert reader.inspect(portable, metadata['portable_token'], PASSWORD)['verified']
            assert reader.restore(portable, metadata['portable_token'], destination, PASSWORD)['verified']
            assert not list(reader.cache_root.glob('read-*'))
        else:
            library_backup.restore_backup(backup, destination, checksum)
        app = LibraryApp(destination)
    assert digest(repr(graph(app.database)).encode('utf-8')) == metadata['graph_sha256']
    assert sidecar_hashes(destination, manifest) == metadata['sidecars']
    assert all(digest(owned(destination / 'originals', name).read_bytes()) == value
               for name, value in metadata['originals'].items())
    assert not (destination / 'api-connections.json').exists()
    assert not (destination / 'api-operations.sqlite').exists()
    assert EngineProfileStore(destination).snapshot().profiles == ()
    assert not EngineProfileStore(destination).path.exists()
    voices = VoiceProfileStore(destination)
    assert normalized(voices.snapshot().profiles) == metadata['voice_profiles']
    assert voices._bindings() == {} and not voices.activation_path.exists()
    assert ManagedVoiceEngine(voices, VoiceRegistry(())).voices() == ()

    with monkeypatch.context() as patch:
        guards(patch)
        assert verify_asr(destination) == metadata['asr']
        service = TranslationService(destination)
        transitions = {}
        exports = destination.parent / (destination.name + '-exports')
        exports.mkdir()
        assert set(service.jobs.identities()) == set(metadata['translation_jobs'])
        for identity, expected in metadata['translation_jobs'].items():
            assert service.jobs.load(identity) == expected
            if expected['status'] == 'complete':
                assert service.resume(identity)['status'] == 'complete'
                after = exports / identity
                assert service.export(identity, after)['status'] == 'complete'
                transitions[identity] = verify_restored_export(directory / 'before' / identity,
                    after, expected, metadata['translation_exports'][identity])
            else:
                with pytest.raises(PermissionError, match='moved/restored'):
                    service.resume(identity)
            assert service.jobs.load(identity) == expected
            assert service.gateway.ledger.report(identity) == []
        with closing(sqlite3.connect(destination / 'api-operations.sqlite')) as ledger:
            assert ledger.execute('SELECT COUNT(*) FROM operation').fetchone() == (0,)
            assert ledger.execute('SELECT COUNT(*) FROM approval').fetchone() == (0,)
        ocr = metadata['ocr']
        assert app.resume_import(metadata['workspace'], ocr['request'])['state'] == 'complete'
        assert normalized(_receipt(app, metadata['workspace'], ocr['request'])) == ocr['receipt']
        hit, = app.search(metadata['workspace'], ocr['token'])
        assert hit.verified and hit.quote == ocr['quote']
        for row in metadata['evidence']:
            assert normalized([asdict(item) for item in app.evidence(row['workspace'], row['topic'])]) == row['items']
        reading = ReadingState(destination)
        assert asdict(reading.resume(metadata['workspace'], metadata['location']['edition'])) == metadata['location']
        assert normalized([asdict(row) for row in reading.bookmarks(metadata['workspace'], metadata['location']['edition'])]) == [metadata['bookmark']]
        assert normalized(asdict(NarrationStore(destination).load(metadata['reading']['id'])[0])) == metadata['reading']
        assert normalized(asdict(NarrationStore(destination).load(metadata['draft']['id'], draft=True)[0])) == metadata['draft']
        studio = StudioController(private_root=destination)
        studio.open(owned(destination, metadata['studio']) / 'studio/project.json')
        studio.recover()
        assert studio.script == 'A separate spoken reading copy.'
        assert studio.output_dir == destination / metadata['studio'] / 'audio'
        audio = metadata['audio']
        assert all(digest(owned(destination, name).read_bytes()) == value for name, value in audio['hashes'].items())
        master = wav_info(owned(destination, audio['master']))
        assert (master.frames, master.rate, master.channels) == (audio['frames'], 24000, 2)
        actual_studio = StudioController(private_root=destination)
        actual_studio.open(owned(destination, audio['project']))
        assert digest(json_bytes(actual_studio.plan().to_dict())) == audio['plan_sha256']
        assert actual_studio.output_dir.is_relative_to(destination)
        assistant = AssistantService(app)
        assert set(assistant.store.identities()) == set(metadata['assistant_jobs'])
        for identity in metadata['assistant_jobs']:
            assert assistant.get(identity).status == 'attention'
            with pytest.raises(PermissionError, match='review and submit'):
                assistant.resume(identity)
        media_backup.validate_state_tree(None, destination)
        media = destination / media_backup.DIRECTORY / MEDIA
        definition = media_conversion.read_definition(media)
        assert definition == metadata['media_definition']
        assert [row['index'] for row in media_conversion.verified_results(media, definition)] == [1, 2]
        assert not (media / '.work-abcdefgh').exists()
        for batch in metadata['batches']:
            restored = app.import_batch(metadata['workspace'], batch['batch_id'])
            assert restored['counts']['queued'] == 1
            source = Path(restored['rows'][0]['source'])
            assert source.parent == app.assets_dir
            assert source.read_bytes() == b'Unfinished unique queued source.'
    # The original full-graph suite also resumes its explicitly queued plain
    # text import. Permit only that one retained text worker, never model/OCR
    # execution, and retain every completion/idempotence assertion on Linux.
    invocations = []
    original_invoke = worker._invoke

    def plain_text_only(message, **options):
        source = Path(message['source'])
        assert Path(message['data_dir']) == destination
        assert source.parent == app.assets_dir and source.suffix == '.txt'
        assert source.read_bytes() == b'Unfinished unique queued source.'
        invocations.append(message['request_id'])
        return original_invoke(message, **options)

    with monkeypatch.context() as patch:
        patch.setattr(DirectTransport, 'post', forbidden)
        patch.setattr(DirectTransport, 'get', forbidden)
        patch.setattr(TranscriptionService, 'run', forbidden)
        patch.setattr(worker, '_invoke', plain_text_only)
        for batch in metadata['batches']:
            imported = app.run_import_batch(metadata['workspace'], batch['batch_id'])
            assert imported['state'] == 'complete' and imported['counts']['complete'] == 1, imported
            assert len(app.search(metadata['workspace'], 'Unfinished')) == 1
            reopened = LibraryApp(destination)
            assert reopened.run_import_batch(metadata['workspace'], batch['batch_id'])['counts']['complete'] == 1
            assert len(reopened.search(metadata['workspace'], 'Unfinished')) == 1
        assert len(invocations) == len(metadata['batches']) == 1
    rebackup = destination.parent / (destination.name + '-rebackup')
    with monkeypatch.context() as patch:
        guards(patch)
        library_backup.verify_backup(rebackup, library_backup.create_backup(LibraryApp(destination), rebackup))
    assert render_calls and all((row['source_sha256'], row['physical']) in admitted_renders for row in render_calls)
    assert not (destination / 'api-connections.json').exists()
    assert sidecar_hashes(backup / 'sidecars', manifest) == metadata['sidecars']
    library_backup.verify_backup(backup, checksum)
    return dict(status='PASS', case=metadata['case'], abrupt_exit=73, boundary=boundary,
        canonical_backup_sha256=checksum, asr_completion_sha256=COMPLETION_SHA256,
        actual_asr_saved_inputs=3, actual_asr_saved_outputs=12,
        restored_asr_inference_calls=0, restored_translation_calls=0,
        restored_synthesis_calls=0, restored_ocr_calls=0,
        retained_pdf_page_verification='PASS', retained_pdf_render_calls=render_calls,
        full_typed_graph='PASS', historical_asr='PASS', moved_permissions='PASS',
        exact_audio='PASS', exact_citations='PASS', translation_provenance=transitions,
        model_runtime_permission_restored=False, actual_translation_model='Hy-MT3',
        linguistic_quality='NOT_REVIEWED', human_listening='NOT_RUN', physical_power_cut='NOT_RUN')
