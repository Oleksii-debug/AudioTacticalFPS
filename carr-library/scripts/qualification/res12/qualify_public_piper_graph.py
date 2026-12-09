"""Opt-in D15-B qualification with actual public local Piper and OCR.

Runs the existing complete typed graph for both direct and encrypted portable
restore. ASR and translation in that graph remain synthetic, not real neural
inference. The caller must prepare the pinned public runtime and enforce offline
execution. This is intentionally outside ordinary unit-test discovery.
"""
from pathlib import Path
import json
import os
import shutil
import subprocess
from dataclasses import asdict

import pytest

from qualify_piper_studio import ObservedRegistry, sha
from carr_library.application import LibraryApp
from carr_library.audio.engines import EngineUnavailable
from carr_library.audio.ffmpeg import wav_info
from carr_library.audio.model_manifest import LocalModelManifest
from carr_library.extract.page_ocr import Config
from carr_library.ingest import worker
from carr_library.runtime_settings import EngineProfileStore, configured_voice_registry
from carr_library.ui.audio_studio import StudioController
from tests.storage.test_backup_unified_audio import combined
from tests.storage.test_res12_real_complete_graph import _check_complete_graph
from tests.storage.test_res12_real_ocr_replay import _make_scan, _receipt


def _output_receipts(result, root, binary):
    assert result['status'] == 'complete'
    encoded = Path(result['output'])
    folder = encoded.parent
    assert encoded.suffix == '.mp3'
    master = wav_info(folder / 'master.wav')
    assert (master.frames, master.rate, master.channels) == (result['frames'], 24000, 2)
    assert master.frames > 0
    decoded = subprocess.run(
        [str(binary), '-nostdin', '-v', 'error', '-xerror',
         '-protocol_whitelist', 'file', '-f', 'mp3', '-i', str(encoded),
         '-map', '0:a:0', '-vn', '-sn', '-dn', '-f', 's16le', '-acodec', 'pcm_s16le', 'pipe:1'],
        check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60).stdout
    assert len(decoded) == master.frames * master.channels * 2
    for stem in result['stems']:
        info = wav_info(stem)
        assert (info.frames, info.rate, info.channels) == (master.frames, master.rate, master.channels)
    assert len(result['stems']) >= 2
    files = {}
    for row in result['files']:
        name = Path(row['name'])
        assert len(name.parts) == 1 and not name.is_absolute()
        path = folder / name
        assert path.stat().st_size == row['size'] and sha(path) == row['sha256']
        files[path.relative_to(root).as_posix()] = row['sha256']
    for path in (encoded, folder / 'master.wav', Path(result['subtitles']),
                 *map(Path, result['stems'])):
        assert path.relative_to(root).as_posix() in files
    return files


@pytest.mark.parametrize('route', ['direct', 'protected'])
def test_public_piper_and_ocr_in_complete_library(combined, tmp_path, monkeypatch, route,
                                                 *, before_restore=None, capture=None):
    app, _, page, *_ = combined
    workspace = page.location.workspace
    model_path = Path(os.environ['CARR_RES12_PUBLIC_PIPER_MANIFEST']).resolve(strict=True)
    binary = Path(os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg') or '/missing-ffmpeg').resolve(strict=True)
    manifest = LocalModelManifest.load(model_path, engine='piper')
    inventory = manifest.verify(require_complete=True)
    profile = EngineProfileStore(app.root).register(
        model_path, name='Reviewed public Ukrainian Piper', expected_sha256=manifest.manifest_sha256)
    registry = ObservedRegistry(configured_voice_registry(app.root, ffmpeg=binary))
    voices = sorted((voice for voice in registry.voices(refresh=True)
                     if voice.engine == 'local-' + profile.id), key=lambda voice: voice.id)
    assert len(voices) == 3 and all(v.languages == ('uk-UA',) and v.available for v in voices)

    # Real OCR in the same graph as the two actual local Piper speakers.
    scan = tmp_path / 'public-ocr.pdf'
    language, phrase, token = (
        ('eng', 'Railway backup source', 'Railway') if route == 'direct'
        else ('ukr', 'Залізниця архів джерело', 'Залізниця'))
    _make_scan(scan, language, phrase)
    original_scan_hash = sha(scan)
    pending = app.import_file(workspace, scan, config=Config(languages=language))
    assert pending['state'] == 'quarantined', pending
    request = pending['request_id']
    review = app.pending_review(workspace, request)
    assert token in review['raw_text']
    app.confirm_import_review(workspace, request, 'Synthetic test reviewer',
                              confirmed=True, expected_checksum=review['checksum'])
    final = app.resume_import(workspace, request)
    assert final['state'] == 'complete'
    ocr_receipt = _receipt(app, workspace, request)
    assert len(ocr_receipt) == 1
    hit, = app.search(workspace, token)
    assert hit.verified
    scan.unlink()

    script = (
        '[output format=mp3 sample_rate=24000 stems=true disk_budget_mb=512]\n'
        f'[role Lada voice={voices[0].id} language=uk-UA pan=left]\n'
        f'[role Mykyta voice={voices[1].id} language=uk-UA pan=right]\n'
        '# Перша глава\n'
        'Lada: Чи збережемо ми цей запис після відновлення бібліотеки?\n'
        '# Друга глава\n'
        'Mykyta: Так, кожна репліка залишиться окремою і доступною.\n')
    studio = StudioController(private_root=app.root, registry=registry, ffmpeg=binary)
    studio.new(script, title='D15-B public Piper restored graph', input_kind='script')
    studio.configure(voice=voices[0].id, language='uk-UA')
    studio.save_in_library()
    project = studio.project_path.relative_to(app.root)
    project_hash = sha(studio.project_path)
    result = studio.render()
    assert [row['voice'] for row in registry.calls] == [voices[0].id, voices[1].id]
    hashes = _output_receipts(result, app.root, binary)
    assert sha(studio.project_path) == project_hash

    # Reuse the complete existing typed graph checks; do not weaken the
    # historical ASR, translation, research, import or credential assertions.
    snapshot = _check_complete_graph(combined, tmp_path, route, before_restore=before_restore)
    app.root.rename(tmp_path / 'detached-original-library')
    assert not app.root.exists()
    target = tmp_path / 'new-library'
    reopened = LibraryApp(target)
    assert sha(target / project) == project_hash
    assert all(sha(target / name) == digest for name, digest in hashes.items())

    with monkeypatch.context() as patch:
        patch.setattr(worker, '_invoke', lambda *args, **kwargs:
                      pytest.fail('Accepted OCR receipt must not launch OCR or import'))
        replay = reopened.resume_import(workspace, request)
    assert replay['state'] == 'complete' and replay['id'] == final['id']
    assert _receipt(reopened, workspace, request) == ocr_receipt
    again, = reopened.search(workspace, token)
    assert again.verified and again.quote == hit.quote
    assert any(p.is_file() and sha(p) == original_scan_hash for p in (target / 'originals').iterdir())

    # A backup must not automatically grant the executable/model registration.
    restored_store = EngineProfileStore(target)
    assert not restored_store.path.exists()
    assert restored_store.snapshot().profiles == ()
    inactive = ObservedRegistry(configured_voice_registry(target, ffmpeg=binary))
    assert 'local-' + profile.id not in inactive.engines
    denied = tmp_path / 'unapproved.wav'
    with pytest.raises(EngineUnavailable, match='No substitute was used'):
        inactive.synthesize('Не дозволено.', denied, voice=voices[0].id, language='uk-UA')
    assert not denied.exists() and not inactive.calls

    # Explicit same-manifest re-admission, exact original stable voice IDs.
    new_profile = restored_store.register(model_path, name=profile.name,
                                           expected_sha256=manifest.manifest_sha256)
    assert new_profile.id == profile.id and new_profile.manifest_sha256 == profile.manifest_sha256
    restored_registry = ObservedRegistry(configured_voice_registry(target, ffmpeg=binary))
    new_voices = sorted((voice for voice in restored_registry.voices(refresh=True)
                         if voice.engine == 'local-' + new_profile.id), key=lambda voice: voice.id)
    assert [voice.id for voice in new_voices] == [voice.id for voice in voices]
    restored = StudioController(private_root=target, registry=restored_registry, ffmpeg=binary)
    restored.open(target / project)
    assert restored.script == script
    assert restored.plan() == studio.plan()
    accepted = restored.render()
    assert accepted['run_key'] == result['run_key']
    assert not restored_registry.calls, 'Restored exact scene must not synthesize again'
    assert _output_receipts(accepted, target, binary) == hashes
    assert sha(target / project) == project_hash
    assert not app.root.exists()
    assert manifest.verify(require_complete=True) == inventory
    print('PUBLIC_PIPER_COMPLETE_GRAPH: ' + json.dumps({
        'route': route, 'actual_piper_calls': len(registry.calls),
        'restored_synthesis_calls': len(restored_registry.calls),
        'actual_ocr_language': language, 'ocr_replay': 'PASS',
        'explicit_readmission': 'PASS', 'unauthorized_synthesis_refused': 'PASS',
        'manifest_sha256': manifest.manifest_sha256,
        'master_frames': accepted['frames'], 'output_sha256': hashes,
        'asr_model': 'NOT_RUN', 'translation_model': 'NOT_RUN',
        'human_listening': 'NOT_RUN', 'native_nvda': 'NOT_RUN',
    }, ensure_ascii=False), flush=True)
    if capture is not None:
        capture(dict(snapshot=snapshot, project=project.as_posix(), project_sha256=project_hash,
            script=script, plan=asdict(studio.plan()), outputs=hashes,
            frames=result['frames'], manifest_sha256=manifest.manifest_sha256,
            readmitted_profile_id=new_profile.id,
            render=dict(status=result['status'], frames=result['frames'], files=result['files'],
                output=Path(result['output']).relative_to(app.root).as_posix(),
                subtitles=Path(result['subtitles']).relative_to(app.root).as_posix(),
                stems=[Path(path).relative_to(app.root).as_posix() for path in result['stems']]),
            workspace=workspace, request=request, final_id=final['id'],
            ocr_receipt=ocr_receipt, token=token, quote=hit.quote,
            original_scan_sha256=original_scan_hash, actual_piper_calls=len(registry.calls),
            restored_synthesis_calls=len(restored_registry.calls)))
