"""Opt-in actual Windows model graph plus genuine saved supplied-ASR recovery.

No supplied worker, runtime or model is redistributed. The pinned historical
completion is revalidated as retained data in the same actual Hy-MT3/Piper/OCR
library, then that exact portable graph is replayed with every model stopped.
"""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

import pytest

from carr_library.providers import HYMT_CONTEXT_MODEL
from carr_library.ui.audio_studio import StudioController
from scripts.qualification.res12 import qualify_hymt_piper_graph as hymt
from scripts.qualification.res12 import retained_model_graph as retained
from tests.storage.test_backup_unified_audio import combined


@pytest.fixture
def owned_translation(tmp_path):
    assert sys.platform == 'win32' and sys.version_info[:3] == (3, 11, 18)
    manifest = Path(os.environ['CARR_RES12_HYMT_MANIFEST']).resolve(strict=True)
    identity = retained.digest(manifest.read_bytes())
    directory = tmp_path / 'owned-hymt-bridge'
    directory.mkdir()
    challenge = secrets.token_hex(32)
    stopped = None
    with (directory / 'bridge.log').open('x', encoding='utf-8') as log:
        proc = subprocess.Popen([sys.executable, '-B', '-X', 'utf8', str(Path(hymt.__file__).resolve()),
            '--worker', str(manifest), str(directory), challenge], stdout=log, stderr=subprocess.STDOUT)

        def stop():
            nonlocal stopped
            if stopped is not None:
                assert proc.poll() == 0
                return stopped
            (directory / 'stop').write_text('stop\n', encoding='utf-8')
            assert proc.wait(timeout=90) == 0
            assert (directory / 'stopped').read_text(encoding='utf-8') == 'PASS'
            assert retained.digest(manifest.read_bytes()) == identity
            stopped = dict(status='PASS', owned_family_stopped=True, manifest_sha256=identity,
                           timing='before interrupted restore publication')
            return stopped

        try:
            deadline = time.monotonic() + 600
            ready = directory / 'ready.json'
            while not ready.exists():
                assert proc.poll() is None and time.monotonic() < deadline, 'Bridge failed to become ready'
                time.sleep(.2)
            info = json.loads(ready.read_text(encoding='utf-8'))
            assert info['challenge'] == challenge and info['bridge_pid'] == info['worker_pid']
            assert info['worker_pid'] == proc.pid or info['worker_parent_pid'] == proc.pid
            assert info['family'] == hymt.FAMILY == HYMT_CONTEXT_MODEL
            assert info['model_sha256'] == hymt.WEIGHTS and info['source_lock_sha256'] == hymt.LOCK
            assert info['manifest_sha256'] == identity and info['api_weight_attestation'] is False
            assert info['wire_revision'] == 'explicit-context/1'
            assert info['endpoint'].startswith('http://127.0.0.1:') and proc.poll() is None
            yield info, stop
        finally:
            try:
                stop()
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=30)


@pytest.mark.parametrize('route', ['direct', 'protected'])
def test_retained_asr_actual_hymt_piper_ocr_graph(combined, tmp_path, monkeypatch,
                                               route, owned_translation):
    piper = hymt.load_module('res12_retained_public_piper',
        Path(__file__).with_name('qualify_public_piper_graph.py'))
    app, studio_root, page, *_ = combined
    saved_version = json.loads((studio_root / 'studio/project.json').read_bytes())['version']
    case = f'v{saved_version}-{route}'
    directory = Path(os.environ['CARR_RES12_RETAINED_RESULTS']) / 'graphs' / case
    assert case in retained.CASES and not directory.exists()
    asr = retained.admit_asr(app.root)
    info, stop = owned_translation
    identity, unfinished, complete, partial, hashes, calls, count, source, target = hymt.create_actual_translation(
        app, page.location.workspace, info, route, tmp_path)
    actual = dict(identity=identity, unfinished=unfinished, complete=complete, partial=partial,
                  hashes=hashes, actual_calls=count, source=source, target=target,
                  responses=calls, model_sha256=hymt.WEIGHTS, source_lock_sha256=hymt.LOCK)
    captured = {}

    def audio_snapshot(current, result):
        assert current is app and result['status'] == 'complete'
        output = Path(result['output']).relative_to(app.root)
        assert output.parts[0] == 'audio-projects'
        project = Path(*output.parts[:2]) / 'studio/project.json'
        studio = StudioController(private_root=app.root)
        studio.open(app.root / project)
        captured['audio'] = dict(
            hashes=piper._output_receipts(result, app.root, Path(os.environ['CARR_FFMPEG'])),
            project=project.as_posix(), master=(output.parent / 'master.wav').as_posix(),
            frames=result['frames'], run_key=result['run_key'],
            plan_sha256=retained.digest(retained.json_bytes(studio.plan().to_dict())))

    def before_restore(backup, checksum):
        shutdown = stop()
        assert len(calls) == count
        captured['metadata'] = retained.capture(app, combined, backup, checksum, directory,
            route, actual, captured['audio'], shutdown)
        assert captured['metadata']['asr'] == retained.normalized(asr)

    # All pre-existing actual Piper/OCR and complete typed-graph assertions stay.
    piper.qualify_public_graph(combined, tmp_path, monkeypatch, route,
        before_snapshot=audio_snapshot, before_restore=before_restore)
    assert not app.root.exists() and len(calls) == count
    retained.retain_portable(tmp_path, directory, captured['metadata'])
    result = retained.replay(directory, tmp_path / 'shared-replayed-library', monkeypatch)
    assert len(calls) == count and stop()['owned_family_stopped']
    result.update(platform='win32', actual_translation_calls=count, actual_piper_calls=2,
                  actual_ocr_language='eng' if route == 'direct' else 'ukr',
                  model_shutdown='PASS', source_detached=True,
                  supplied_asr='genuine historical 640b completion; no fresh inference')
    retained.write(directory / 'windows-result.json', result)
    print('RETAINED_MODEL_GRAPH: ' + json.dumps(result, ensure_ascii=False), flush=True)
