"""D15-B: one complete graph, actual OCR/FFmpeg and abrupt restore process death.

Synthetic voice/ASR/translation peers are explicitly not neural inference.
No physical power interruption or NVDA acceptance is implied.
"""
from hashlib import sha256
from multiprocessing import get_context
import os
from pathlib import Path
import shutil

import pytest

from carr_library import library_backup
from carr_library.application import LibraryApp
from carr_library.extract.page_ocr import Config
from carr_library.ingest import worker
from carr_library.ui.audio_studio import StudioController
from tests.audio.test_production import ToneEngine
from .test_backup_unified_audio import combined
from .test_res12_real_complete_graph import _check_complete_graph
from .test_res12_real_ocr_replay import _make_scan, _receipt


def _restore_child(source, destination, digest, boundary):
    """Kill the real restore after publication of the marked root or database."""
    destination = Path(destination)
    original = library_backup.file_jobs.publish_noreplace

    def publish(source, target, **kwargs):
        result = original(source, target, **kwargs)
        if Path(target) == (destination if boundary == 'claim'
                            else destination / library_backup.DATABASE):
            os._exit(73)
        return result

    library_backup.file_jobs.publish_noreplace = publish
    library_backup.restore_backup(source, destination, digest)
    os._exit(74)


def assert_restore_crash(backup, digest, tmp_path, boundary):
    interrupted = tmp_path / 'interrupted-root'
    process = get_context('spawn').Process(target=_restore_child,
        args=(str(backup), str(interrupted), digest, boundary))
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
    assert (interrupted / library_backup.INCOMPLETE).is_file()
    with pytest.raises(ValueError, match='restore is incomplete'):
        LibraryApp(interrupted)
    library_backup.verify_backup(backup, digest)
    assert not (tmp_path / 'new-library').exists()


@pytest.mark.parametrize('boundary,route', [('claim', 'direct'), ('database', 'protected')])
def test_complete_graph_actual_ocr_render_and_crash(combined, tmp_path, monkeypatch,
                                                    boundary, route):
    app, _, page, *_ = combined
    workspace = page.location.workspace
    scan = tmp_path / 'actual-ocr.pdf'
    language, phrase, token = (
        ('eng', 'Railway backup source', 'Railway') if boundary == 'claim'
        else ('ukr', 'Залізниця архів джерело', 'Залізниця'))
    _make_scan(scan, language, phrase)
    scan_bytes = scan.read_bytes()
    pending = app.import_file(workspace, scan, config=Config(languages=language))
    assert pending['state'] == 'quarantined', pending
    request = pending['request_id']
    review = app.pending_review(workspace, request)
    assert token in review['raw_text']
    app.confirm_import_review(workspace, request, 'Synthetic test reviewer',
                              confirmed=True, expected_checksum=review['checksum'])
    final = app.resume_import(workspace, request)
    assert final['state'] == 'complete'
    receipt = _receipt(app, workspace, request)
    assert len(receipt) == 1
    hit, = app.search(workspace, token)
    assert hit.verified
    scan.unlink()

    binary = Path(os.environ.get('CARR_FFMPEG') or shutil.which('ffmpeg') or '/missing-ffmpeg')
    assert binary.is_file(), 'Actual local FFmpeg required'
    engine = ToneEngine()
    studio = StudioController(private_root=app.root, registry=engine, ffmpeg=binary)
    script = '[output format=mp3 sample_rate=8000 stems=true]\nAlice: Alpha.\n[pause 0.6]\nBob: Beta.'
    studio.new(script, title='D15-B actual encoded master', input_kind='script')
    studio.save_in_library()
    project = studio.project_path.relative_to(app.root)
    result = studio.render()
    assert result['status'] == 'complete'
    assert engine.calls == ['Alpha.', 'Beta.']
    encoded = Path(result['output'])
    master = encoded.parent / 'master.wav'
    paths = [encoded, master, Path(result['subtitles']), *map(Path, result['stems'])]
    hashes = {p.relative_to(app.root): sha256(p.read_bytes()).hexdigest() for p in paths}
    assert len(hashes) >= 5

    def crash(backup, digest):
        assert_restore_crash(backup, digest, tmp_path, boundary)

    _check_complete_graph(combined, tmp_path, route, before_restore=crash)
    # The existing graph check verifies the complete typed snapshot, archived
    # ASR/translation receipts, voice profiles, citations and disabled grants.
    # Now make the old data root physically unavailable, not merely unused.
    app.root.rename(tmp_path / 'detached-original-library')
    assert not app.root.exists()
    target = tmp_path / 'new-library'
    reopened = LibraryApp(target)
    with monkeypatch.context() as patch:
        patch.setattr(worker, '_invoke', lambda *args, **kwargs:
                      pytest.fail('Accepted OCR receipt must not launch OCR or import'))
        replay = reopened.resume_import(workspace, request)
    assert replay['state'] == 'complete' and replay['id'] == final['id']
    assert _receipt(reopened, workspace, request) == receipt
    again, = reopened.search(workspace, token)
    assert again.verified and again.quote == hit.quote
    assert any(p.is_file() and p.read_bytes() == scan_bytes
               for p in (target / 'originals').iterdir())

    fresh_engine = ToneEngine()
    restored = StudioController(private_root=target, registry=fresh_engine, ffmpeg=binary)
    restored.open(target / project)
    assert restored.script == script
    assert {p: sha256((target / p).read_bytes()).hexdigest() for p in hashes} == hashes
    replayed = restored.render()
    assert replayed['status'] == 'complete'
    assert replayed['run_key'] == result['run_key']
    assert not fresh_engine.calls, 'Accepted audio must not synthesize again'
    assert Path(replayed['output']) == target / encoded.relative_to(app.root)
    assert {p: sha256((target / p).read_bytes()).hexdigest() for p in hashes} == hashes
    assert not app.root.exists()
