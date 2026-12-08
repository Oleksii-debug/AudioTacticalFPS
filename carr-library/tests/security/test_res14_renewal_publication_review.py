"""Renewal publication uncertainty preserves the durable admission barrier."""
import pytest

from carr_library.security import _files, entitlements, refresh
from .test_res14_signed_refresh_composition import (
    client, Authority, PROTECTED, REFERENCE,
)
from .test_res14_refresh_exclusion import settle


@pytest.mark.parametrize('phase', ['pending', 'current', 'unreadable'])
@pytest.mark.parametrize('late_cancel', [False, True])
def test_publication_failure_blocks_retry_unless_prior_sequence_is_readable(
        client, monkeypatch, phase, late_cancel):
    reopen, sign, anchor, old, now, _ = client
    store = reopen()
    received = []
    def respond(request):
        raw = sign(2, request_nonce=request.nonce)
        received.append(raw)
        return raw

    authority = Authority(respond)
    worker = refresh.RefreshWorker(store, authority, REFERENCE, profile_id='test',
                                   clock=lambda: now[0], jitter=lambda: .5)
    prior = dict(version=1, failures=2, next_attempt=now[0]-1, review=False)
    worker._save(prior)
    write = entitlements.atomic_write
    read = store.current

    def fail_write(path, raw):
        if path == (store.pending_path if phase == 'pending' else store.current_path):
            if late_cancel:
                worker.cancel_current()
            raise OSError('SYNTHETIC-PRIVATE-DIAGNOSTIC')
        return write(path, raw)

    def fail_read():
        if phase == 'unreadable' and received:
            raise OSError('SYNTHETIC-PRIVATE-DIAGNOSTIC')
        return read()

    with monkeypatch.context() as patch:
        patch.setattr(entitlements, 'atomic_write', fail_write)
        patch.setattr(store, 'current', fail_read)
        assert worker.tick(manual=True)
        settle(worker)

    assert len(authority.requests) == 1
    assert 'SYNTHETIC-PRIVATE-DIAGNOSTIC' not in worker.message
    schedule = _files.json_value(worker.path.read_bytes(), maximum=2048)
    if phase == 'pending':
        assert anchor.load().sequence == 1
        assert reopen().current_path.read_bytes() == old
        assert reopen().current().sequence == 1
        assert not schedule['review']
        if late_cancel:
            assert schedule == prior
        else:
            assert schedule['failures'] == 3 and schedule['next_attempt'] > now[0]
    else:
        assert anchor.load().sequence == 2
        assert schedule['review'] and schedule['next_attempt'] == 0
        assert 'publication requires explicit review' in worker.message
        assert reopen().current().sequence == 2
        assert reopen().current_path.read_bytes() == received[0]
        assert not reopen().pending_path.exists()
        next_authority = Authority(lambda req: sign(3, request_nonce=req.nonce))
        restarted = refresh.RefreshWorker(reopen(), next_authority, REFERENCE,
                                          profile_id='test', clock=lambda: now[0])
        assert not restarted.tick(manual=True)
        assert not next_authority.requests
        assert all(reopen().status().permits(action) for action in PROTECTED)
        restarted.acknowledge_review()
        assert restarted.tick(manual=True)
        settle(restarted)
        assert len(next_authority.requests) == 1
        assert reopen().current().sequence == 3
        restarted.close()
    assert all(reopen().status().permits(action) for action in PROTECTED)
    worker.close()
