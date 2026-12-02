"""Exercise real OS locks and SQLite; transport/vault are synthetic, never paid."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from carr_library.providers import BudgetLedger, JobApproval, ProviderError, ProviderGateway, ProviderProfile, ProviderRequest

REPLY = b'{"choices":[{"message":{"content":"synthetic response"}}]}'


def inputs(job='job'):
    profile = ProviderProfile('local', 'Local', 'openai-compatible', 'http://127.0.0.1:8080/v1', 'test-model', ('llm',), local=True)
    request = ProviderRequest('llm', 'Synthetic text')
    approval = JobApproval(job, profile.fingerprint, (request.fingerprint(profile),), max_calls=1, allow_loopback=True)
    return profile, request, approval


def perform(gateway, operation='first', job='job', **kw):
    profile, request, approval = inputs(job)
    return gateway.perform(profile, request, approval=approval, operation_id=operation, estimated_micros=0, **kw)


@pytest.mark.parametrize('mutation', ['reconcile', 'cancel', 'finish', 'uncertain'])
def test_active_operation_cannot_be_reconciled_or_finalized_by_another_client(tmp_path, mutation):
    ledger = BudgetLedger(tmp_path / 'ledger.sqlite')
    other = BudgetLedger(ledger.path)
    entered, release = threading.Event(), threading.Event()
    calls = []

    def post(*args, **kwargs):
        calls.append(True)
        entered.set()
        assert release.wait(5)
        return REPLY

    gateway = ProviderGateway(ledger, transport=SimpleNamespace(post=post))
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(perform, gateway)
        try:
            assert entered.wait(5)
            with pytest.raises(ProviderError):
                if mutation == 'reconcile':
                    other.reconcile_no_charge('first', confirmed=True)
                elif mutation == 'cancel':
                    other.cancel_before_send('first')
                elif mutation == 'finish':
                    other.finish('first', output_sha256='a' * 64)
                else:
                    other.finish('first')
            assert other.report('job')[0]['state'] == 'reserved'
            with pytest.raises(ProviderError):
                perform(gateway, 'second')
            assert calls == [True]
        finally:
            release.set()
        assert future.result(timeout=5) == REPLY
    assert ledger.report('job')[0]['state'] == 'complete'


def test_independent_jobs_do_not_share_operation_lock(tmp_path):
    ledger = BudgetLedger(tmp_path / 'ledger.sqlite')
    entered, release = threading.Event(), threading.Event()

    def blocked(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return REPLY

    first = ProviderGateway(ledger, transport=SimpleNamespace(post=blocked))
    second = ProviderGateway(BudgetLedger(ledger.path), transport=SimpleNamespace(post=lambda *a, **k: REPLY))
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(perform, first)
        try:
            assert entered.wait(5)
            assert perform(second, 'second', 'another-job') == REPLY
        finally:
            release.set()
        assert future.result(timeout=5) == REPLY


CHILD = """import os, sys
from pathlib import Path
from types import SimpleNamespace
from carr_library.providers import BudgetLedger, JobApproval, ProviderGateway, ProviderProfile, ProviderRequest
ledger = BudgetLedger(sys.argv[1])
profile = ProviderProfile('local', 'Local', 'openai-compatible', 'http://127.0.0.1:8080/v1', 'test-model', ('llm',), local=True)
request = ProviderRequest('llm', 'Synthetic text')
approval = JobApproval('job', profile.fingerprint, (request.fingerprint(profile),), max_calls=1, allow_loopback=True)
def post(*args, **kwargs):
    if len(sys.argv) == 2:
        os._exit(0)
    Path(sys.argv[2]).touch()
    if sys.stdin.read(1) != 'x':
        raise RuntimeError('No release signal')
    return b'{"choices":[{"message":{"content":"synthetic response"}}]}'
gateway = ProviderGateway(ledger, transport=SimpleNamespace(post=post))
gateway.perform(profile, request, approval=approval, operation_id='first', estimated_micros=0)
"""


def child_env():
    return dict(os.environ, PYTHONPATH=os.pathsep.join(str(p) for p in sys.path if p))


def test_process_exit_releases_lock_but_keeps_reservation_until_confirmation(tmp_path):
    path = tmp_path / 'ledger.sqlite'
    ledger = BudgetLedger(path)
    subprocess.run([sys.executable, '-c', CHILD, str(path)], env=child_env(), check=True, timeout=15)
    ledger = BudgetLedger(path)
    assert ledger.report('job')[0]['state'] == 'reserved'
    with pytest.raises(ProviderError):
        ledger.reconcile_no_charge('first', confirmed=False)
    ledger.reconcile_no_charge('first', confirmed=True)
    gateway = ProviderGateway(ledger, transport=SimpleNamespace(post=lambda *a, **k: REPLY))
    with pytest.raises(ProviderError):
        perform(gateway)
    assert perform(gateway, 'second') == REPLY
    assert [row['state'] for row in ledger.report('job')] == ['reconciled_no_charge', 'complete']


def test_live_child_cannot_be_reconciled_by_parent(tmp_path):
    path = tmp_path / 'ledger.sqlite'
    ledger = BudgetLedger(path)
    ready = tmp_path / 'child-ready'
    child = subprocess.Popen([sys.executable, '-c', CHILD, str(path), str(ready)],
                             env=child_env(), stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 10
        while not ready.exists() and child.poll() is None and time.monotonic() < deadline:
            time.sleep(0.01)
        assert ready.exists(), 'Child must enter the synthetic transport.'
        with pytest.raises(ProviderError):
            ledger.reconcile_no_charge('first', confirmed=True)
        assert ledger.report('job')[0]['state'] == 'reserved'
    finally:
        try:
            _, stderr = child.communicate(input=b'x', timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
            _, stderr = child.communicate()
        assert child.returncode == 0, stderr.decode(errors='replace')
    assert ledger.report('job')[0]['state'] == 'complete'


def test_unsent_cancellation_releases_guard_and_exact_operation_can_retry(tmp_path):
    ledger = BudgetLedger(tmp_path / 'ledger.sqlite')
    calls = []
    gateway = ProviderGateway(ledger, transport=SimpleNamespace(post=lambda *a, **k: calls.append(True) or REPLY))
    events = iter([False, True])
    with pytest.raises(ProviderError):
        perform(gateway, cancelled=lambda: next(events))
    assert ledger.report('job')[0]['state'] == 'cancelled_before_send'
    assert calls == []
    assert perform(gateway) == REPLY
    assert calls == [True]


def test_hardlinked_ledger_is_not_admitted_to_dispatch(tmp_path):
    ledger = BudgetLedger(tmp_path / 'ledger.sqlite')
    try:
        os.link(ledger.path, tmp_path / 'alias.sqlite')
    except OSError:
        pytest.skip('Hard links unavailable in this environment')
    calls = []
    gateway = ProviderGateway(ledger, transport=SimpleNamespace(post=lambda *a, **k: calls.append(True) or REPLY))
    with pytest.raises(ProviderError):
        perform(gateway)
    assert calls == []
    assert ledger.report('job') == []


def test_redirected_operation_lock_is_rejected_without_touching_target(tmp_path):
    ledger = BudgetLedger(tmp_path / 'ledger.sqlite')
    info = ledger.path.stat()
    raw = json.dumps([info.st_dev, info.st_ino, 'first'], ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    marker = tmp_path / ('.provider-active-' + hashlib.sha256(raw).hexdigest() + '.lock')
    target = tmp_path / 'unrelated.txt'
    target.write_bytes(b'unchanged synthetic sentinel')
    try:
        marker.symlink_to(target)
    except OSError:
        pytest.skip('Symbolic links unavailable in this environment')
    calls = []
    gateway = ProviderGateway(ledger, transport=SimpleNamespace(post=lambda *a, **k: calls.append(True) or REPLY))
    with pytest.raises(ProviderError):
        perform(gateway)
    assert target.read_bytes() == b'unchanged synthetic sentinel'
    assert calls == []
    assert ledger.report('job') == []
