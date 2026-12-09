"""Real saved ASR bytes survive an actual interrupted restore on both routes."""
from multiprocessing import get_context
from pathlib import Path
import shutil

import pytest

from carr_library.application import LibraryApp
from carr_library.library_backup import create_backup, restore_backup, verify_backup, INCOMPLETE
from carr_library.sync.service import SyncService
from carr_library.transcription_service import TranscriptionService
from .actual_supplied_asr_fixture import (
    JOB_ID, install_completed_data, assert_completed_data, no_original_access_or_execution)
from .test_res12_full_graph_crash_replay import _restore_child


@pytest.mark.parametrize('boundary,route', [('claim', 'direct'), ('database', 'protected')])
def test_real_supplied_asr_survives_abrupt_restore_and_reopen(tmp_path, boundary, route):
    app = LibraryApp(tmp_path / 'library')
    install_completed_data(app.root)
    backup = tmp_path / 'backup'
    digest = create_backup(app, backup)
    interrupted = tmp_path / 'interrupted'
    process = get_context('spawn').Process(target=_restore_child,
        args=(str(backup), str(interrupted), digest, boundary))
    process.start()
    try:
        process.join(120)
        assert not process.is_alive()
        assert process.exitcode == 73
    finally:
        if process.is_alive():
            process.kill()
            process.join(10)
        process.close()
    assert (interrupted / INCOMPLETE).is_file()
    with pytest.raises(ValueError, match='restore is incomplete'):
        LibraryApp(interrupted)
    verify_backup(backup, digest)
    target = tmp_path / 'restored'
    if route == 'protected':
        sync = SyncService(app)
        portable = tmp_path / 'protected-portable'
        password = 'Synthetic actual-ASR recovery 2026 Ω'
        published = sync.publish(portable, 'Actual ASR data', None, password)
        assert published['encrypted']
        assert sync.restore(portable, published['token'], target, password)['verified']
        assert not list(sync.cache_root.glob('read-*'))
    else:
        restore_backup(backup, target, digest)
    shutil.rmtree(app.root)
    assert not app.root.exists()
    reopened = LibraryApp(target)
    assert_completed_data(reopened.root)
    second = tmp_path / 'rebackup'
    verify_backup(second, create_backup(reopened, second))
    assert_completed_data(LibraryApp(target).root)


@pytest.mark.parametrize('member', [
    'inputs/root-0/chapter-000001.wav',
    'results/211e392a014b4cfe818e9f27659ff61e/input-0001/chapter-000002.txt',
    'logs/completion-v1.json', 'job_config.json'])
def test_product_refuses_changed_real_completed_data(tmp_path, member):
    app = LibraryApp(tmp_path / 'library')
    install_completed_data(app.root)
    path = app.root / 'transcription-jobs' / JOB_ID / Path(member)
    raw = path.read_bytes()
    path.write_bytes(raw + b' ')
    with no_original_access_or_execution(), pytest.raises(ValueError):
        TranscriptionService(app.root).completed(JOB_ID)
