from pathlib import Path

import pytest

from carr_library.audio import jobs
from tests.audio.test_book_plans import library
from tests.audio.test_res03_book_error_receipts import (
    prepare, observe_exports, fail_native_lock, assert_accepted,
)


def test_prior_receipt_not_reused_by_current_batch_stop_callback(library, tmp_path, monkeypatch):
    s = prepare(library, tmp_path)
    plan = s.plans[0]
    failure = OSError('Repeated stop callback failure')
    _, _, audio = s.books.managed.paths(plan.job_id(1))
    with monkeypatch.context() as first:
        accepted = observe_exports(first)
        fail_native_lock(first, audio / '.render.lock', failure, admitted=lambda: bool(accepted))
        with pytest.raises(OSError) as caught:
            s.books.run(plan.id, s.output, approval=s.ready.books[0].fingerprint)
        assert caught.value is failure
        assert_accepted(failure, [(plan.id, 1)])

    destination = tmp_path / 'new-batch-output'
    destination.mkdir()
    reviewed = s.batches.review(s.batch, (destination,), plans=tuple(s.plans))
    native_open = jobs.os.open
    native_lock_entered = []
    lock = library[0].root / 'runtime' / 'book-batches' / s.batch.id / '.render.lock'
    def open_file(path, *args, **kwargs):
        descriptor = native_open(path, *args, **kwargs)
        if Path(path) == lock:
            native_lock_entered.append(True)
        return descriptor
    def cancelled():
        if native_lock_entered:
            raise failure
        return False
    monkeypatch.setattr(jobs.os, 'open', open_file)
    before_calls = len(s.engine.calls)
    with pytest.raises(OSError) as caught:
        s.batches.run(s.batch.id, (destination,), approval=reviewed.fingerprint, cancelled=cancelled)
    assert caught.value is failure
    assert len(s.engine.calls) == before_calls
    assert list(destination.iterdir()) == []
    assert not hasattr(failure, 'book_audio_receipts')
