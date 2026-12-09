"""One actual saved ASR/Hy-MT3/Piper/OCR graph restored across operating systems.

Windows produces the existing real-engine qualification and retains its exact
complete snapshot. Linux receives only the data artifact and uses ordinary
restoration/read/export services with runtime and provider calls forbidden.
No private worker, model weights, credentials or application installation.
"""
from dataclasses import asdict
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
import sys

import pytest

from carr_library import transcription_service
from carr_library.application import LibraryApp
from carr_library.assistant.translation import TranslationService
from carr_library.audio import capture_process
from carr_library.audio.models import canonical
from carr_library.ingest import worker
from carr_library.library_backup import DATABASE, restore_backup, verify_backup
from carr_library.providers import DirectTransport
from carr_library.runtime_settings import EngineProfileStore
from carr_library.sync.service import SyncService
from carr_library.transcription_service import TranscriptionService
from carr_library.ui.audio_studio import StudioController
from tests.storage.test_backup_unified_audio import combined
from tests.storage.test_res12_full_graph_crash_replay import assert_restore_crash
from tests.storage.test_res12_real_complete_graph import graph, sidecar_hashes
from tests.storage.test_res12_real_ocr_replay import _receipt
from qualification.res12.qualify_hymt_piper_graph import (
    local_bridge, test_hymt_piper_ocr_same_library_restore as _actual_hymt_graph,
)
from qualification.res12.qualify_public_piper_graph import _output_receipts
from qualification.res12.qualify_saved_asr_graph import (
    digest, receive_saved_jobs, verify_received_jobs,
)

PASSWORD = 'Synthetic protected complete graph 2026 Ω'
CASES = ('v1-direct', 'v1-protected', 'v2-direct', 'v2-protected')
PRESERVED_PRODUCER = 'e749913c3bca7f6d1a540f064dfd33747efd3198'
PRESERVED_PROTECTED = {
    'v1-protected': '64c973f1a13c9a1ad24347569795b64e9fd0c3eee587aced9dd0019ad96b09af',
    'v2-protected': '7afd441ab4cac1704d5b04c1efea31512f5c75e9112626046faefd935a518b2b',
}


def _graph_digest(database):
    return sha256(repr(graph(database)).encode('utf-8')).hexdigest()


def _bundle_receipt(bundle):
    raw = (bundle / 'receipt.json').read_bytes()
    assert sha256(raw).hexdigest() == (bundle / 'receipt.sha256').read_text(encoding='ascii').strip()
    receipt = json.loads(raw)
    assert receipt['schema'] == 'res12-actual-portable-graph/1' and receipt['status'] == 'PASS'
    assert receipt['case'] in CASES and receipt['route'] in ('direct', 'protected')
    return raw, receipt


def recover_protected_transport(source, destination, temporary):
    """Recover omitted receipt bytes only from the same authenticated archive.

    The first Actions upload omitted hidden .receipts files. Its two direct
    cases remain transport-incomplete. The two protected cases retain the exact
    files inside their encrypted payload; no receipt or manifest is regenerated.
    """
    source, destination, temporary = map(Path, (source, destination, temporary))
    raw, receipt = _bundle_receipt(source)
    assert receipt['case'] in PRESERVED_PROTECTED and receipt['route'] == 'protected'
    assert sha256(raw).hexdigest() == PRESERVED_PROTECTED[receipt['case']]
    assert receipt['product_source'] == PRESERVED_PRODUCER and receipt['source_os'] == 'Windows'
    assert receipt['original_absent'] and not Path(receipt['original_root']).exists()
    shutil.copytree(source, destination, copy_function=shutil.copyfile)
    backup = destination / 'backup'
    manifest = json.loads((backup / 'manifest.json').read_bytes())
    missing = []
    for row in manifest['sidecars']:
        parts = row['path'].split('/')
        assert all(part not in ('', '.', '..') for part in parts) and '\\' not in row['path']
        path = backup / 'sidecars' / row['path']
        if path.exists():
            assert not path.is_symlink() and path.is_file()
            assert path.stat().st_size == row['size_bytes'] and digest(path) == row['sha256']
        else:
            assert parts[0] == 'transcription-jobs' and '.receipts' in parts and parts[-1].endswith('.json')
            missing.append(row)
    assert len(missing) == 1, 'Only the independently pinned hidden legacy receipt may be recovered'
    temporary.mkdir(parents=True, exist_ok=False)
    control = LibraryApp(temporary / 'control-library')
    sync = SyncService(control)
    token = receipt['evidence']['audio_ocr']['snapshot']['protected_token']
    protected = source / 'protected'
    assert sync.inspect(protected, token, PASSWORD)['verified']
    retained = temporary / 'protected-source'
    assert sync.restore(protected, token, retained, PASSWORD)['verified']
    assert not list(sync.cache_root.glob('read-*'))
    assert sidecar_hashes(retained, manifest) == {row['path']: row['sha256'] for row in manifest['sidecars']}
    assert _graph_digest(retained / DATABASE) == receipt['database_graph_sha256']
    for row in missing:
        original = retained / row['path']
        assert original.stat().st_size == row['size_bytes'] and digest(original) == row['sha256']
        target = backup / 'sidecars' / row['path']
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(original, target)
    verify_backup(backup, receipt['backup_checksum'])
    assert (destination / 'receipt.json').read_bytes() == raw
    print('PORTABLE_TRANSPORT_RECOVERY: ' + json.dumps(dict(
        capture_case=receipt['case'], producer_source=PRESERVED_PRODUCER,
        receipt_sha256=sha256(raw).hexdigest(), backup_checksum=receipt['backup_checksum'],
        recovered=missing, source='same original authenticated protected snapshot',
        manifest_changed=False, receipt_regenerated=False, inference_calls=0,
        exact_sidecars=len(manifest['sidecars']), status='PASS'), sort_keys=True), flush=True)
    return destination


@contextmanager
def _retained_reads(monkeypatch, pdf_sha256):
    """Forbid inference while admitting only the actual PDF read attestation."""
    original_invoke = worker._invoke
    original_start = capture_process.start_owned_process
    attempts, renders = [], []

    def forbidden(*args, **kwargs):
        attempts.append('forbidden inference or provider work')
        pytest.fail('A restored complete graph must not repeat inference, OCR or provider work.')

    def render_only(message, **options):
        if (type(message) is not dict or set(message) != {'action', 'source', 'sha256', 'physical', 'timeout'}
                or message['action'] != 'render' or message['sha256'] != pdf_sha256
                or type(message['physical']) is not int or message['physical'] != 1
                or message['timeout'] != 30 or digest(Path(message['source'])) != pdf_sha256):
            forbidden()

        def render_process(command, *args, **kwargs):
            bootstrap = ("import sys,runpy; sys.path[:0]=sys.argv[1:]; "
                         "runpy.run_module('carr_library.ingest.worker',run_name='__main__')")
            roots = [str(Path(worker.__file__).resolve().parents[2])]
            if (Path(roots[0]).parent / 'bootstrap/vendor/cairn_extractors/hasher.py').is_file():
                roots.append(str(Path(roots[0]).parent))
            expected = [sys.executable, '-I', '-B', '-X', 'utf8', '-c', bootstrap, *roots]
            if args or command != expected or 'stdin_file' not in kwargs:
                forbidden()
            stream = kwargs['stdin_file']
            position = stream.tell()
            supplied = stream.read(1024 * 1024)
            stream.seek(position)
            if json.loads(supplied) != message:
                forbidden()
            return original_start(command, **kwargs)

        with monkeypatch.context() as render_patch:
            render_patch.setattr(capture_process, 'start_owned_process', render_process)
            result = original_invoke(message, **options)
        renders.append(dict(action='render', sha256=pdf_sha256, physical=1))
        return result

    with monkeypatch.context() as patch:
        patch.setattr(transcription_service, 'review_runtime', forbidden)
        patch.setattr(TranscriptionService, 'run', forbidden)
        patch.setattr(worker, '_invoke', render_only)
        patch.setattr(DirectTransport, 'post', forbidden)
        patch.setattr(DirectTransport, 'get', forbidden)
        patch.setattr(capture_process, 'start_owned_process', forbidden)
        yield renders
        assert attempts == []


def capture_bundle(tmp_path, original_root, route, evidence, asr, exports, destination):
    """Retain the already verified snapshot without changing any graph bytes."""
    backup = tmp_path / 'complete-graph-backup'
    checksum = evidence['audio_ocr']['snapshot']['backup_checksum']
    verify_backup(backup, checksum)
    original = backup / 'sidecars/audio-projects' / ('7' * 32) / 'studio/project.json'
    version = json.loads(original.read_bytes())['version']
    case = 'v' + str(version) + '-' + route
    assert case in CASES and not original_root.exists()
    target = destination / case
    target.mkdir(parents=True, exist_ok=False)
    shutil.copytree(backup, target / 'backup', copy_function=shutil.copyfile)
    verify_backup(target / 'backup', checksum)
    if route == 'protected':
        shutil.copytree(tmp_path / 'protected-portable', target / 'protected',
                        copy_function=shutil.copyfile)
    value = dict(schema='res12-actual-portable-graph/1', status='PASS', case=case,
        route=route, source_os=platform.system(), product_source=os.environ['RES12_TESTED_SHA'],
        original_root=str(original_root), original_absent=True,
        backup_checksum=checksum, database_graph_sha256=_graph_digest(backup / DATABASE),
        evidence=evidence, asr=asr, asr_exports=exports)
    raw = (json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode('utf-8')
    (target / 'receipt.json').write_bytes(raw)
    pin = sha256(raw).hexdigest()
    (target / 'receipt.sha256').write_text(pin + '\n', encoding='ascii')
    print('PORTABLE_GRAPH_CAPTURE: ' + json.dumps(dict(case=case, status='PASS',
        receipt_sha256=pin, backup_checksum=checksum, source_os=platform.system(),
        saved_actual_asr_outputs=sum(row['output_count'] for row in asr['receipts'].values()),
        actual_translation_calls=evidence['translation']['actual_translation_calls'],
        actual_piper_calls=evidence['audio_ocr']['actual_piper_calls'],
        original_absent=True), sort_keys=True), flush=True)
    return target


def replay_bundle(bundle, tmp_path, monkeypatch, *, require_windows_source=True, restore_route=None):
    """Read exact retained data with no old root, executable, permission or model."""
    bundle = Path(bundle)
    raw, receipt = _bundle_receipt(bundle)
    route = receipt['route'] if restore_route is None else restore_route
    assert route in ('direct', 'protected')
    if require_windows_source:
        assert receipt['source_os'] == 'Windows' and platform.system() == 'Linux'
    assert receipt['original_absent'] and not Path(receipt['original_root']).exists()
    checksum = receipt['backup_checksum']
    backup = bundle / 'backup'
    verify_backup(backup, checksum)
    manifest = json.loads((backup / 'manifest.json').read_bytes())
    expected = sidecar_hashes(backup / 'sidecars', manifest)
    assert expected == {entry['path']: entry['sha256'] for entry in manifest['sidecars']}
    assert _graph_digest(backup / DATABASE) == receipt['database_graph_sha256']
    assert_restore_crash(backup, checksum, tmp_path,
                         'claim' if route == 'direct' else 'database')
    target = tmp_path / 'new-library'
    if route == 'direct':
        restore_backup(backup, target, checksum)
    else:
        control = LibraryApp(tmp_path / 'independent-control-library')
        sync = SyncService(control)
        token = receipt['evidence']['audio_ocr']['snapshot']['protected_token']
        assert sync.inspect(bundle / 'protected', token, PASSWORD)['verified']
        assert sync.restore(bundle / 'protected', token, target, PASSWORD)['verified']
        assert not list(sync.cache_root.glob('read-*'))
    reopened = LibraryApp(target)
    assert _graph_digest(reopened.database) == receipt['database_graph_sha256']
    assert sidecar_hashes(target, manifest) == expected
    assert all(digest(target / 'originals' / path.name) == digest(path)
               for path in (backup / 'originals').iterdir())
    assert not (target / 'api-connections.json').exists()
    assert not (target / 'api-operations.sqlite').exists()
    profiles = EngineProfileStore(target)
    assert profiles.snapshot().profiles == () and not profiles.path.exists()

    audio = receipt['evidence']['audio_ocr']
    translation = receipt['evidence']['translation']
    with _retained_reads(monkeypatch, audio['original_scan_sha256']) as pdf_renders:
        asr_exports = verify_received_jobs(target, receipt['asr'], tmp_path / 'asr-after')
        assert asr_exports == receipt['asr_exports']
        resumed = reopened.resume_import(audio['workspace'], audio['request'])
        assert resumed['state'] == 'complete' and resumed['id'] == audio['final_id']
        assert list(map(list, _receipt(reopened, audio['workspace'], audio['request']))) == audio['ocr_receipt']
        assert pdf_renders == [], 'Completed OCR resume must not launch even a read-only renderer'
        hit, = reopened.search(audio['workspace'], audio['token'])
        assert hit.verified and hit.quote == audio['quote']
        assert len(pdf_renders) == 1, 'Citation verification must execute its actual read-only PDF attestation'
        assert any(digest(path) == audio['original_scan_sha256'] for path in (target / 'originals').iterdir())

        service = TranslationService(target)
        assert service.jobs.load(translation['complete']) == translation['complete_receipt']
        assert service.jobs.load(translation['partial']) == translation['partial_receipt']
        assert service.resume(translation['complete'])['status'] == 'complete'
        with pytest.raises(PermissionError, match='moved/restored'):
            service.resume(translation['partial'])
        assert service.jobs.load(translation['partial']) == translation['partial_receipt']
        assert service.gateway.ledger.report(translation['complete']) == []
        assert service.gateway.ledger.report(translation['partial']) == []
        exports = tmp_path / 'translation-after'
        assert service.export(translation['complete'], exports)['status'] == 'complete'
        assert {path.name: digest(path) for path in exports.iterdir()} == translation['exports']

        studio = StudioController(private_root=target)
        studio.open(target / audio['project'])
        assert studio.script == audio['script']
        assert canonical(asdict(studio.plan())) == canonical(audio['plan'])
        assert digest(studio.project_path) == audio['project_sha256']
        assert all(digest(target / name) == pin for name, pin in audio['outputs'].items())
    # Actual local decoding proves Linux reads the retained encoded programme;
    # it does not call a voice engine or regenerate any output.
    binary = Path(os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg') or '/missing-ffmpeg')
    render = audio['render']
    result = dict(render, output=str(target / render['output']),
        subtitles=str(target / render['subtitles']), stems=[str(target / p) for p in render['stems']])
    assert _output_receipts(result, target, binary) == audio['outputs']
    assert sidecar_hashes(target, manifest) == expected
    assert not profiles.path.exists() and not (target / 'api-connections.json').exists()
    verify_backup(backup, checksum)
    replay_case = receipt['case'].rsplit('-', 1)[0] + '-' + route
    print('PORTABLE_GRAPH_REPLAY: ' + json.dumps(dict(case=replay_case, status='PASS',
        capture_case=receipt['case'], restore_route=route,
        producer_source=receipt['product_source'], consumer_source=os.environ['RES12_TESTED_SHA'],
        source_os=receipt['source_os'], restored_os=platform.system(),
        receipt_sha256=sha256(raw).hexdigest(), backup_checksum=checksum,
        exact_sidecars=len(expected), saved_asr_outputs=sum(
            row['output_count'] for row in receipt['asr']['receipts'].values()),
        retained_translation_and_speakers='PASS', actual_audio_decode='PASS',
        restored_asr_calls=0, restored_translation_calls=0, restored_synthesis_calls=0,
        restored_ocr_calls=0, runtime_activation='REFUSED', original_absent=True,
        read_only_pdf_render_calls=len(pdf_renders),
        fresh_asr_inference='NOT_RUN'), sort_keys=True), flush=True)


@pytest.mark.parametrize('route', ['direct', 'protected'])
def test_produce_complete_actual_portable_graph(combined, tmp_path, monkeypatch, route, local_bridge):
    app, *_ = combined
    archive = Path(os.environ['CARR_RES12_SAVED_ASR_ARCHIVE']).resolve(strict=True)
    asr = receive_saved_jobs(archive, os.environ['CARR_RES12_SAVED_ASR_SHA256'], app.root)
    exports = verify_received_jobs(app.root, asr, tmp_path / 'asr-before')
    receipts = []
    def before_restore(backup, checksum):
        assert_restore_crash(backup, checksum, tmp_path, 'claim' if route == 'direct' else 'database')
    _actual_hymt_graph(combined, tmp_path, monkeypatch, route, local_bridge,
                       before_restore=before_restore, capture=receipts.append)
    assert len(receipts) == 1 and not app.root.exists()
    evidence = receipts[0]
    with monkeypatch.context() as patch:
        patch.setattr(transcription_service, 'review_runtime', lambda *args, **kwargs: pytest.fail('ASR runtime admission'))
        patch.setattr(TranscriptionService, 'run', lambda *args, **kwargs: pytest.fail('ASR repeated inference'))
        assert verify_received_jobs(tmp_path / 'new-library', asr, tmp_path / 'asr-after',
            permitted_profile_ids=(evidence['audio_ocr']['readmitted_profile_id'],)) == exports
    bundle = capture_bundle(tmp_path, app.root, route, evidence, asr, exports,
                            Path(os.environ['CARR_RES12_PORTABLE_OUTPUT']).resolve())
    # Repeat ordinary restoration from the captured artifact after the old root
    # has been detached, now also on the producing operating system. This uses
    # the exact same model-free service assertions as the later Linux job.
    independent = tmp_path / 'independent-data-replay'
    independent.mkdir()
    replay_bundle(bundle, independent, monkeypatch, require_windows_source=False)


@pytest.mark.parametrize('case', CASES)
def test_replay_complete_actual_portable_graph(case, tmp_path, monkeypatch):
    replay_bundle(Path(os.environ['CARR_RES12_PORTABLE_INPUT']) / case, tmp_path, monkeypatch)


@pytest.fixture(scope='session')
def preserved_bundles(tmp_path_factory):
    root = tmp_path_factory.mktemp('preserved-public-graphs')
    source = Path(os.environ['CARR_RES12_PORTABLE_INPUT'])
    return {case: recover_protected_transport(source / case, root / case, root / (case + '-recovery'))
            for case in PRESERVED_PROTECTED}


@pytest.mark.parametrize('capture_case', tuple(PRESERVED_PROTECTED))
@pytest.mark.parametrize('route', ('direct', 'protected'))
def test_preserved_data_transport_routes(capture_case, route, preserved_bundles, tmp_path, monkeypatch):
    assert platform.system() in ('Windows', 'Linux')
    replay_bundle(preserved_bundles[capture_case], tmp_path, monkeypatch,
                  require_windows_source=platform.system() == 'Linux', restore_route=route)
