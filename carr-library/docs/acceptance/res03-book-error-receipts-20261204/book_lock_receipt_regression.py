from pathlib import Path
import json

import pytest
from carr_library.audio import book_audio, book_batch, jobs
from tests.audio.test_book_plans import library
from tests.audio.test_book_batch import prepared


def test_actual_book_publication_receipt_survives_native_lock_cleanup(library, tmp_path, monkeypatch):
    books, batches, engine, plans, batch, outputs, ready = prepared(library, tmp_path)
    plan = plans[0]
    _, _, audio = books.managed.paths(plan.job_id(1))
    selected_lock = str(audio / '.render.lock')
    published = []
    real_export = book_audio.export_part
    real_close = jobs.os.close

    def export(*args, **kwargs):
        value = real_export(*args, **kwargs)
        published.append(value)
        return value

    def close(descriptor):
        try:
            path = jobs.os.readlink('/proc/self/fd/' + str(descriptor))
        except OSError:
            path = None
        real_close(descriptor)
        if path == selected_lock and published:
            raise OSError('Injected native lock cleanup acknowledgement failure')

    monkeypatch.setattr(book_audio, 'export_part', export)
    monkeypatch.setattr(jobs.os, 'close', close)
    with pytest.raises(OSError, match='native lock cleanup') as failure:
        books.run(plan.id, outputs[0], approval=ready.books[0].fingerprint)
    assert len(published) == 1 and published[0]['status'] == 'complete'
    destination = Path(published[0]['destination'])
    assert (destination / 'complete.json').is_file()
    assert (destination / 'master.wav').stat().st_size > 44
    assert hasattr(failure.value, 'book_audio_receipts'), 'Acknowledged export was lost after native lock cleanup failed'
    assert len(failure.value.book_audio_receipts) == 1
    assert failure.value.book_audio_receipts[0]['items'][0]['destination'] == str(destination)
    assert failure.value.book_audio_receipts[0]['items'][0]['status'] == 'complete'
    print(json.dumps({'actual': 'same cleanup error carries its acknowledged export receipt',
                      'visible_publication': True, 'receipt_status': published[0]['status'],
                      'audio_bytes': (destination / 'master.wav').stat().st_size,
                      'engine_calls': len(engine.calls)}, sort_keys=True))
