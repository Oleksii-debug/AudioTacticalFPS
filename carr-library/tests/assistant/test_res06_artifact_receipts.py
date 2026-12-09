"""Assistant artifact receipt and no-repeat verification regressions.

Uses the actual service methods, ordinary files and a small persistent store
fixture; no model, cloud calls, voice synthesis or UI are needed.
"""
from contextlib import nullcontext
from hashlib import sha256
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from carr_library.assistant.models import Plan, Scope, Step
from carr_library.assistant.service import AssistantService
from carr_library.audio import jobs


@pytest.fixture
def setup(tmp_path):
    private = tmp_path / 'private'
    private.mkdir()
    output = tmp_path / 'output'
    output.mkdir()
    service = AssistantService.__new__(AssistantService)
    service.app = SimpleNamespace(root=private)
    return service, Scope(output_root=output, max_bytes=1024**3), output, private


def collect(setup, items, *, scope=None, cancelled=lambda: False, content_cancelled=None):
    service, selected, _, _ = setup
    return service._artifacts({'artifacts': items}, scope or selected, cancelled,
                              content_cancelled=content_cancelled)


def create(root, name='master.wav', data=b'original bytes'):
    path = root / name
    path.write_bytes(data)
    return path


def stop_during_final_read(monkeypatch, stop):
    """Use actual bounded file reads; trigger Stop after the first final block."""
    opened, hashed = jobs._open_payload_file, jobs.sha256_file
    observed = {'hashes': 0, 'reads': []}

    class Reader:
        def __init__(self, stream):
            self.stream = stream
        def __getattr__(self, name):
            return getattr(self.stream, name)
        def read(self, size=-1):
            raw = self.stream.read(size)
            if observed['hashes'] == 2:
                observed['reads'].append(size)
                stop()
            return raw

    def hash_file(*args, **kwargs):
        observed['hashes'] += 1
        return hashed(*args, **kwargs)

    monkeypatch.setattr(jobs, '_open_payload_file', lambda path: Reader(opened(path)))
    monkeypatch.setattr(jobs, 'sha256_file', hash_file)
    return observed


@pytest.mark.parametrize('representation', ['string', 'path', 'path-object', 'tuple', 'unicode', 'empty-file', 'nested'])
def test_valid_receipt(setup, representation):
    _, _, output, _ = setup
    name = 'Голос — сцена ①.wav' if representation == 'unicode' else 'master.wav'
    if representation == 'nested':
        output = output / 'renders'
        output.mkdir()
    data = b'' if representation == 'empty-file' else b'RIFF test bytes'
    path = create(output, name, data)
    items = ([path] if representation == 'path' else
             [{'path': str(path)}] if representation == 'path-object' else
             (str(path),) if representation == 'tuple' else [str(path)])
    assert collect(setup, items) == [{'path': str(path), 'size': len(data), 'sha256': sha256(data).hexdigest()}]


def test_distinct_hardlink_artifacts_remain_supported(setup):
    _, _, output, _ = setup
    master = create(output)
    stem = output / 'stem.wav'
    try:
        os.link(master, stem)
    except OSError:
        pytest.skip('Test filesystem does not support hard links.')
    records = collect(setup, [str(master), str(stem)])
    assert len(records) == 2
    assert records[0]['sha256'] == records[1]['sha256']
    assert records[0]['path'] != records[1]['path']


def test_no_artifacts_without_output_scope(setup):
    assert collect(setup, [], scope=Scope()) == []


def test_absent_artifact_field_is_empty(setup):
    service, scope, _, _ = setup
    assert service._artifacts({'rendered': False}, scope, lambda: False) == []


@pytest.mark.parametrize('invalid', [None, [], 42, 'not a result', ()], ids=['null','array','integer','string','tuple'])
def test_reject_non_object_tool_result(setup, invalid):
    service, scope, _, _ = setup
    with pytest.raises(ValueError):
        service._artifacts(invalid, scope, lambda: False)


@pytest.mark.parametrize('invalid', [None, {}, 'master.wav', 1, True], ids=['null','object','string','integer','boolean'])
def test_reject_non_sequence_inventory(setup, invalid):
    with pytest.raises(ValueError):
        collect(setup, invalid)


@pytest.mark.parametrize('invalid', [None, True, 17, 1.5, [], {}, {'path': None}, {'path': []}, {'path': 1}, ''],
                         ids=['null','boolean','integer','float','array','missing-path','null-path','array-path','integer-path','blank-path'])
def test_reject_invalid_artifact_item(setup, invalid):
    with pytest.raises(ValueError):
        collect(setup, [invalid])


@pytest.mark.parametrize('representation', ['same-string','mixed-path','receipt-object','dot-alias','parent-alias'])
def test_reject_repeated_canonical_path(setup, representation):
    _, _, output, _ = setup
    path = create(output)
    (output / 'sub').mkdir()
    second = {'same-string': str(path), 'mixed-path': path, 'receipt-object': {'path': str(path)},
              'dot-alias': str(output) + '/./' + path.name,
              'parent-alias': str(output / 'sub' / '..' / path.name)}[representation]
    with pytest.raises(ValueError, match='repeat'):
        collect(setup, [str(path), second])


@pytest.mark.parametrize('location', ['sibling','private','private-nested','no-output','output-is-directory','missing'])
def test_reject_invalid_output_locations(setup, location):
    _, scope, output, private = setup
    expected = (PermissionError, ValueError, OSError)
    if location == 'sibling':
        path = create(output.parent, 'outside.wav')
    elif location == 'private':
        scope = Scope(output_root=output.parent)
        path = create(private, 'private.wav')
        expected = PermissionError
    elif location == 'private-nested':
        scope = Scope(output_root=output.parent)
        nested = private / 'state'
        nested.mkdir()
        path = create(nested, 'receipt.json')
        expected = PermissionError
    elif location == 'no-output':
        scope = Scope()
        path = create(output)
    elif location == 'output-is-directory':
        path = output
    else:
        path = output / 'missing.wav'
    with pytest.raises(expected):
        collect(setup, [str(path)], scope=scope)


@pytest.mark.parametrize('kind', ['file-link','directory-link'])
def test_reject_symbolic_alias(setup, kind):
    _, _, output, private = setup
    original = create(private)
    link = output / 'link'
    try:
        if kind == 'file-link':
            link.symlink_to(original)
        else:
            link.symlink_to(private, target_is_directory=True)
            link = link / original.name
    except OSError:
        pytest.skip('Symbolic links are unavailable in this test profile.')
    with pytest.raises(ValueError):
        collect(setup, [str(link)])


@pytest.mark.parametrize('condition', ['exact-byte-limit','one-byte-over','cumulative-over','file-count-over','exact-file-count'])
def test_artifact_budgets(setup, condition):
    _, _, output, _ = setup
    one = create(output, 'one.wav', b'1234')
    two = create(output, 'two.wav', b'12345')
    if condition == 'exact-byte-limit':
        assert collect(setup, [str(one)], scope=Scope(output_root=output, max_bytes=4))[0]['size'] == 4
    elif condition == 'one-byte-over':
        with pytest.raises(ValueError):
            collect(setup, [str(one)], scope=Scope(output_root=output, max_bytes=3))
    elif condition == 'cumulative-over':
        with pytest.raises(ValueError):
            collect(setup, [str(one), str(two)], scope=Scope(output_root=output, max_bytes=8))
    elif condition == 'file-count-over':
        with pytest.raises(ValueError):
            collect(setup, [str(one), str(two)], scope=Scope(output_root=output, max_files=1))
    else:
        assert len(collect(setup, [str(one), str(two)], scope=Scope(output_root=output, max_files=2))) == 2


@pytest.mark.parametrize('mutation', ['replace-same-size','grow','truncate','overwrite-restored-mtime'])
def test_bind_budget_and_digest_to_one_file_identity(setup, monkeypatch, mutation):
    _, _, output, _ = setup
    path = create(output, data=b'1234')
    real = jobs.regular_file
    changed = False

    if mutation == 'overwrite-restored-mtime' and os.name != 'nt':
        # Exercise Windows creation-time stat semantics on POSIX too. Native
        # Windows keeps its actual path/descriptor ChangeTime queries below.
        from carr_library import native_file_metadata
        monkeypatch.setattr(jobs, 'identity_timestamp_ns', lambda info: 1)
        monkeypatch.setattr(native_file_metadata, 'path_change_time',
                            lambda path: 1 + int(changed), raising=False)
        monkeypatch.setattr(native_file_metadata, 'stream_change_time',
                            lambda stream: 1 + int(changed))

    def mutate_after_first_stat(candidate):
        nonlocal changed
        info = real(candidate)
        if Path(candidate) == path and not changed:
            changed = True
            if mutation == 'replace-same-size':
                replacement = create(output, 'replacement.wav', b'4321')
                os.replace(replacement, path)
            elif mutation == 'grow':
                path.write_bytes(b'123456789')
            elif mutation == 'truncate':
                path.write_bytes(b'1')
            else:
                path.write_bytes(b'4321')
                os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
        return info

    monkeypatch.setattr(jobs, 'regular_file', mutate_after_first_stat)
    with pytest.raises((RuntimeError, ValueError)):
        collect(setup, [str(path)], scope=Scope(output_root=output, max_bytes=4))
    assert changed

    if mutation == 'overwrite-restored-mtime':
        if os.name == 'nt':
            # Native ChangeTime can coincide. The actual Windows read authority
            # must already exclude a writer at the first budget-stat boundary.
            from carr_library import native_file_metadata
            path.write_bytes(b'1234')
            changed = False
            with monkeypatch.context() as fixed:
                fixed.setattr(jobs, 'identity_timestamp_ns', lambda info: 1)
                fixed.setattr(native_file_metadata, 'path_change_time', lambda path: 1)
                fixed.setattr(native_file_metadata, 'stream_change_time', lambda stream: 1)
                with pytest.raises((RuntimeError, ValueError)):
                    collect(setup, [str(path)], scope=Scope(output_root=output, max_bytes=4))
                assert changed
                assert path.read_bytes() == b'1234'

        # A final Stop query can mutate a file after its digest was returned.
        # Keep the original file identity and byte budget unchanged here too.
        monkeypatch.setattr(jobs, 'regular_file', real)
        changed = False
        digest_returned = False
        original_digest = jobs.sha256_file

        def finish_digest(*args, **kwargs):
            nonlocal digest_returned
            result = original_digest(*args, **kwargs)
            digest_returned = True
            return result

        def mutate_at_final_stop():
            nonlocal changed
            if digest_returned and not changed:
                before = path.stat()
                path.write_bytes(b'5678')
                os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
                changed = True
            return False

        monkeypatch.setattr(jobs, 'sha256_file', finish_digest)
        with pytest.raises(PermissionError, match='changed before acceptance'):
            collect(setup, [str(path)], cancelled=mutate_at_final_stop)
        assert changed

        # A final receipt must bind actual bytes even if every ordinary/native
        # timestamp is unchanged. Keep the real mutation and both earlier cases.
        from carr_library import native_file_metadata
        monkeypatch.setattr(jobs, 'identity_timestamp_ns', lambda info: 1)
        monkeypatch.setattr(native_file_metadata, 'path_change_time', lambda path: 1)
        monkeypatch.setattr(native_file_metadata, 'stream_change_time', lambda stream: 1)
        path.write_bytes(b'1234')
        changed = digest_returned = False
        with pytest.raises(PermissionError, match='changed before acceptance'):
            collect(setup, [str(path)], scope=Scope(output_root=output, max_bytes=4),
                    cancelled=mutate_at_final_stop)
        assert changed
        assert path.read_bytes() == b'5678'


@pytest.mark.parametrize('kind', ['no-files','empty-file','nonempty','two-files'])
def test_cancelled_verification_even_without_payload_bytes(setup, monkeypatch, kind):
    _, _, output, _ = setup
    items = [] if kind == 'no-files' else [str(create(output, data=b'' if kind == 'empty-file' else b'content'))]
    if kind == 'two-files':
        items.append(str(create(output, 'stem.wav')))
    with pytest.raises(InterruptedError):
        collect(setup, items, cancelled=lambda: True)

    if kind == 'nonempty':
        from threading import Event
        path = create(output, data=b'x' * (2 * 1024**2 + 3))
        for mode in ('direct-event', 'explicit-pure-query'):
            event = Event()
            with monkeypatch.context() as patch:
                observed = stop_during_final_read(patch, event.set)
                observer_calls = []
                def observer():
                    observer_calls.append(observed['hashes'])
                    return False
                options = ({'cancelled': event.is_set} if mode == 'direct-event' else
                           {'cancelled': observer, 'content_cancelled': event.is_set})
                with pytest.raises(InterruptedError, match='artifact verification was stopped'):
                    collect(setup, [str(path)], **options)
                assert observed['hashes'] == 2
                assert observed['reads'] == [1024**2]
                assert all(number < 2 for number in observer_calls)
                assert path.stat().st_size == 2 * 1024**2 + 3


class StoreFixture:
    """Persistent fixture only; real JobStore validation is a separate suite."""
    def __init__(self, path):
        self.path = path
        self.command = 'run'
    def lock(self, identity):
        return nullcontext()
    def control(self, identity):
        return self.command
    def clear_control(self, identity):
        self.command = 'run'
    def save(self, record):
        self.path.write_text(json.dumps(record), encoding='utf-8')
    def load(self):
        return json.loads(self.path.read_text(encoding='utf-8'))


def job_fixture(setup, *, prior='complete', pending=False):
    service, scope, output, private = setup
    path = create(output)
    result = {'artifacts': collect(setup, [str(path)]), 'output': str(path)}
    checkpoint = {'status': prior, 'intent': {}, 'result': result, 'message': ''}
    steps = [checkpoint]
    plan_steps = [Step('audio.produce', {'text': 'Test'})]
    if pending:
        steps.append({'status': 'pending', 'intent': {}, 'result': None, 'message': ''})
        plan_steps.append(Step('audio.produce', {'text': 'Next'}))
    plan = Plan(scope, tuple(plan_steps))
    store = StoreFixture(private / 'checkpoint.json')
    store.save({'id': '0'*32, 'status': 'complete' if prior == 'complete' and not pending else 'failed',
                'workspace': None, 'message': '', 'steps': steps})
    service.store = store
    service._load = lambda identity: (store.load(), plan)
    calls = []

    def execute(step, scope, record, checkpoint, persist, cancelled, progress, index):
        calls.append(index)
        target = path if index == 0 else create(output, 'next.wav')
        if not target.exists():
            create(output)
        return {'artifacts': [str(target)], 'output': str(target)}

    service._execute = execute
    return service, store, path, result, calls


@pytest.mark.parametrize('mutation', ['replace','delete','truncate','same-size','grow'])
def test_repeated_resume_never_dispatches_changed_completed_artifact(setup, mutation):
    service, store, path, receipt, calls = job_fixture(setup, pending=True)
    original = path.read_bytes()
    if mutation == 'delete':
        path.unlink()
    elif mutation == 'replace':
        other = create(path.parent, 'replace.wav', b'changed')
        os.replace(other, path)
    elif mutation == 'same-size':
        path.write_bytes(b'x' * len(original))
    elif mutation == 'grow':
        path.write_bytes(original + b'new')
    else:
        path.write_bytes(original[:1])
    reports = [service.resume('0'*32) for _ in range(3)]
    saved = store.load()
    assert calls == []
    assert [r.status for r in reports] == ['attention'] * 3
    assert saved['steps'][0]['status'] == 'complete'
    assert saved['steps'][0]['result'] == receipt
    assert saved['steps'][1]['status'] == 'pending'
    # Restoring the exact bytes unblocks only the unfinished step.
    path.write_bytes(original)
    report = service.resume('0'*32)
    assert report.status == 'complete'
    assert calls == [1]


@pytest.mark.parametrize('control', ['pause','cancel','external'])
def test_interruption_inside_completed_verification_preserves_receipt(setup, monkeypatch, control):
    service, store, path, receipt, calls = job_fixture(setup, pending=True)
    original = service._verify_completed
    fired = False

    def interrupt(*args, **kwargs):
        nonlocal fired
        if not fired:
            fired = True
            if control != 'external':
                store.command = control
            raise InterruptedError('Injected stop during completed verification.')
        return original(*args, **kwargs)

    service._verify_completed = interrupt
    first = service.run('0'*32)
    snapshot = store.load()
    second = service.resume('0'*32)
    assert first.status == ('cancelled' if control == 'cancel' else 'paused')
    assert snapshot['steps'][0]['status'] == 'complete'
    assert snapshot['steps'][0]['result'] == receipt
    assert second.status == 'complete'
    assert calls == [1]

    # The actual new final content read must observe the existing durable
    # pause/cancel and direct Event query without dispatching completed work.
    from threading import Event
    event = Event()
    def stop_final():
        if control == 'external':
            event.set()
        else:
            store.command = control
    observed = stop_during_final_read(monkeypatch, stop_final)
    report = service.run('0'*32, cancelled=event.is_set)
    assert report.status == ('cancelled' if control == 'cancel' else 'paused')
    assert observed['hashes'] == 2
    assert observed['reads'] == [len(path.read_bytes())]
    assert store.load()['steps'][0]['status'] == 'complete'
    assert store.load()['steps'][0]['result'] == receipt
    assert calls == [1]


@pytest.mark.parametrize('pending', [False, True], ids=['single','followed-by-pending'])
def test_legacy_failed_receipt_verified_without_redispatch(setup, pending):
    service, store, _, receipt, calls = job_fixture(setup, prior='failed', pending=pending)
    report = service.resume('0'*32)
    assert report.status == 'complete'
    assert store.load()['steps'][0]['result'] == receipt
    assert calls == ([1] if pending else [])


def test_changed_legacy_failed_receipt_never_dispatches(setup):
    service, store, path, receipt, calls = job_fixture(setup, prior='failed')
    path.write_bytes(b'changed')
    for _ in range(2):
        assert service.resume('0'*32).status == 'attention'
    assert store.load()['steps'][0]['result'] == receipt
    assert calls == []


@pytest.mark.parametrize('prior', ['pending', 'running'])
def test_unfinished_checkpoint_with_result_is_not_dispatched(setup, prior):
    service, store, _, receipt, calls = job_fixture(setup, prior=prior)
    for _ in range(2):
        assert service.resume('0'*32).status == 'attention'
    assert store.load()['steps'][0]['result'] == receipt
    assert store.load()['steps'][0]['status'] == prior
    assert calls == []


def test_successful_completed_verification_never_dispatches(setup):
    service, store, _, receipt, calls = job_fixture(setup)
    assert service.run('0'*32).status == 'complete'
    assert service.resume('0'*32).status == 'complete'
    assert store.load()['steps'][0]['result'] == receipt
    assert calls == []


def test_native_helper_cancellation_does_not_invalidate_completed_receipt(setup):
    service, store, _, receipt, calls = job_fixture(setup, pending=True)
    original = service._verify_completed
    fired = False

    def native_stop(*args, **kwargs):
        nonlocal fired
        if not fired:
            fired = True
            store.command = 'pause'
            raise jobs.RenderCancelled('Synthetic native helper stop.')
        return original(*args, **kwargs)

    service._verify_completed = native_stop
    first = service.run('0'*32)
    snapshot = store.load()
    second = service.resume('0'*32)
    assert first.status == 'paused'
    assert snapshot['steps'][0]['status'] == 'complete'
    assert snapshot['steps'][0]['result'] == receipt
    assert second.status == 'complete'
    assert calls == [1]
