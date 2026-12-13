"""D15-B: opt-in real supplied ASR in the actual Hy-MT3/Piper/OCR graph.

Only run on an explicitly authorized, network-isolated LOCAL Windows
development environment, with the supplied ASR runtime already reviewed.
Do not upload the working tree, temporary library, raw logs or receipts:
absolute private runtime paths can be retained as inert provenance.
No model download, private runtime copying or app installation here.
"""
from hashlib import sha256
from multiprocessing import get_context
import os
from pathlib import Path
import subprocess

import pytest

if (os.environ.get('GITHUB_ACTIONS', '').lower() == 'true'
        or os.environ.get('CARR_RES12_AUTHORIZED_ASR_LOCAL_ONLY') != '1'):
    raise RuntimeError('This opt-in gate requires an explicitly authorized local-only runner.')

from carr_library import library_backup, transcription_service
from carr_library.application import LibraryApp
from carr_library.audio import capture_process
from carr_library.audio.model_manifest import LocalModelManifest
from carr_library.transcription_service import TranscriptionService, review_runtime
from scripts.qualification.res12.qualify_hymt_piper_graph import (
    local_bridge, qualify_hymt_graph,
)
from tests.storage.test_backup_unified_audio import combined
from tests.storage.test_res12_full_graph_crash_replay import _restore_child


def sha(path):
    with path.open('rb') as stream:
        return sha256(stream.read()).hexdigest()


def output_inventory(receipt):
    root = Path(receipt['results_root'])
    rows = {}
    for row in receipt['outputs']:
        path = root / row['path']
        assert path.stat().st_size == row['bytes'] > 0
        assert sha(path) == row['sha256']
        key = (row['format'], tuple(row['source_indexes']))
        assert key not in rows
        rows[key] = (row['path'], row['bytes'], row['sha256'])
    assert set(rows) == {(kind, (i,)) for kind in ('txt', 'srt', 'vtt', 'json')
                         for i in range(2)}
    for key, (name, _, _) in rows.items():
        if key[0] == 'txt':
            assert (root / name).read_text(encoding='utf-8-sig').strip()
    return rows


@pytest.fixture(scope='session')
def approved_asr():
    manifest = Path(os.environ['CARR_RES12_AUTHORIZED_ASR_MANIFEST']).resolve(strict=True)
    identity = os.environ['CARR_RES12_AUTHORIZED_ASR_MANIFEST_SHA256']
    declared = LocalModelManifest.load(manifest, engine='supplied-whisper',
                                       expected_sha256=identity)
    settings = {'model': declared.settings['model'], 'language': 'uk', 'device': 'cpu',
                'compute_type': 'int8', 'parallel_files': 1, 'output_mode': 'separate',
                'output_txt': True, 'output_srt': True, 'output_vtt': True,
                'output_json': True}
    runtime = review_runtime(manifest, settings, expected_sha256=identity)
    assert runtime.manifest.manifest_sha256 == identity
    return manifest, identity, runtime.settings, runtime.model_sha256


@pytest.mark.parametrize('route', ['direct', 'protected'])
def test_local_supplied_asr_hymt_piper_ocr_crash_graph(
        combined, tmp_path, monkeypatch, route, approved_asr, local_bridge):
    manifest, identity, settings, model_identity = approved_asr
    retained = {}
    app = combined[0]
    assert not manifest.is_relative_to(app.root), 'Do not place private runtime in backup root.'

    def before_snapshot(library, result):
        assert library is app and not retained
        folder = Path(result['output']).parent
        chapters = [folder / ('chapter-%06d.wav' % i) for i in (1, 2)]
        source_hashes = [sha(path) for path in chapters]
        service = TranscriptionService(library.root)
        job = service.prepare(chapters, manifest, settings,
                              expected_manifest_sha256=identity,
                              title='D15-B synthetic authored speech')
        definition = service.definition(job)
        assert [row['sha256'] for row in definition['inputs']] == source_hashes
        accepted = service.run(job, manifest, timeout=1800)
        assert accepted['runtime_current_verified'] is True
        assert accepted['runtime_manifest_sha256'] == identity
        assert accepted['model_sha256'] == model_identity
        assert accepted['input_count'] == 2 and accepted['output_count'] == 8
        retained.update(job=job, definition=definition, accepted=accepted,
                        inventory=output_inventory(accepted), chapters=chapters)

    def crash_before_restore(backup, digest):
        # The existing process-death oracle executes real plain-backup restore.
        # For protected cases, the subsequent recovery uses the encrypted route;
        # this does NOT claim an interruption inside the encrypted decoder.
        boundary = 'claim' if route == 'direct' else 'database'
        interrupted = tmp_path / 'actual-asr-interrupted-root'
        proc = get_context('spawn').Process(target=_restore_child,
            args=(str(backup), str(interrupted), digest, boundary))
        proc.start()
        try:
            proc.join(180)
            assert not proc.is_alive() and proc.exitcode == 73
        finally:
            if proc.is_alive():
                proc.kill()
                proc.join(10)
            proc.close()
        assert (interrupted / library_backup.INCOMPLETE).is_file()
        with pytest.raises(ValueError, match='restore is incomplete'):
            LibraryApp(interrupted)
        library_backup.verify_backup(backup, digest)
        assert not (tmp_path / 'new-library').exists()

    qualify_hymt_graph(combined, tmp_path, monkeypatch, route, local_bridge,
                       before_snapshot=before_snapshot, before_restore=crash_before_restore)
    assert retained and not app.root.exists()
    assert all(not path.exists() for path in retained['chapters'])
    before = retained['accepted']
    target = tmp_path / 'new-library'
    restored = TranscriptionService(target)

    def forbidden(*args, **kwargs):
        pytest.fail('A saved transcript must not review or launch the supplied runtime.')

    with monkeypatch.context() as patch:
        patch.setattr(transcription_service, 'review_runtime', forbidden)
        patch.setattr(capture_process, 'start_owned_process', forbidden)
        patch.setattr(subprocess, 'Popen', forbidden)
        assert restored.definition(retained['job']) == retained['definition']
        after = restored.completed(retained['job'])
        assert after['historical'] is True and after['runtime_current_verified'] is False
        for key in ('run_id', 'completion_sha256', 'job_config_sha256',
                    'runtime_manifest_sha256', 'model_sha256', 'input_count',
                    'output_count', 'output_settings', 'outputs'):
            assert after[key] == before[key]
        assert output_inventory(after) == retained['inventory']
        for key, (name, _, _) in retained['inventory'].items():
            if key[0] == 'txt':
                # Use read_bytes here: preserve CRLF, not text-mode newline conversion.
                raw = (Path(after['results_root']) / name).read_bytes().decode('utf-8-sig')
                assert restored.reading_copy(retained['job'], name).original_text == raw
    assert sha(manifest) == identity
    print('LOCAL_ASR_GRAPH: ' + route + ' PASS; 2 input recordings, 8 exact exports, '
          '0 restored worker launches, actual plain-backup process death; '
          'ASR acoustic quality and NVDA NOT_RUN', flush=True)
