"""Exercise queue admission/recovery without allocating the physical disk to exhaustion."""
from contextlib import contextmanager
import errno
import hashlib
import json
from types import SimpleNamespace

import pytest
from carr_library.audio import media_conversion as store
from test_res08_queue_budget import fixture, completed, record


def scenario(tmp_path, monkeypatch, *, count=3, existing=1, acknowledged=None):
    job, definition = fixture(tmp_path, count)
    definition['allowance'].update(timeout_seconds=30, threads=1)
    original_budget = definition['allowance']['disk_bytes'] - store.metadata_reserve(definition) - sum(
        row['bytes'] for row in definition['inputs'])
    receipts = [completed(job, definition, i, 100000) for i in range(1, existing+1)]
    state = dict(schema='carr-media-job/1', id=job.name, definition_sha256=store.digest(definition),
                 status='cancelled', completed=existing if acknowledged is None else acknowledged,
                 total=count, updated='2026-11-30T00:00:00Z', run_id=None, message='Stopped')
    (job/'job.json').write_text(json.dumps(state), encoding='utf-8')
    service = object.__new__(store.MediaConversionService)
    service.ffmpeg = None
    service._job = lambda _: job
    service._current = lambda: None
    monkeypatch.setattr(store, 'read_definition', lambda _: definition)
    @contextmanager
    def lock(*args, **kwargs):
        yield
    monkeypatch.setattr(store, 'project_lock', lock)
    def save(job, definition, status, count, run_id, message):
        state.update(status=status, completed=count, run_id=run_id, message=message)
        (job/'job.json').write_text(json.dumps(state), encoding='utf-8')
    service._save = save
    admission, calls = [], []
    remaining = original_budget - 100000 * existing
    available = [remaining]
    def fake_convert(job, definition, row, stage, ffmpeg, *, cancelled, budget):
        store.media_worker.check(cancelled)
        calls.append(row['index'])
        name = store.output_name(row)
        return dict(path=name, codec='pcm_s16le', sample_rate=48000, channels=1, pcm_bits=16,
                    decoded_frames=1, **record(stage / name, 10000))
    monkeypatch.setattr(store.media_worker, 'convert_item', fake_convert, raising=False)
    @contextmanager
    def admit(operation_id, *, cancelled, cpu=1, disk=0, disk_path=None):
        store.media_worker.check(cancelled)
        admission.append(disk)
        if disk > available[0]:
            raise OSError(errno.ENOSPC, 'Synthetic capacity limit')
        yield SimpleNamespace(checkpoint=lambda: None)
    service._admission = admit
    return SimpleNamespace(job=job, definition=definition, service=service, state=state,
        admission=admission, calls=calls, remaining=remaining, original_budget=original_budget,
        available=available, receipts=receipts, convert=fake_convert)


@pytest.mark.parametrize('existing', [1, 2])
@pytest.mark.parametrize('stale', [False, True])
def test_resume_only_reserves_unspent_capacity(tmp_path, monkeypatch, existing, stale):
    s = scenario(tmp_path, monkeypatch, existing=existing, acknowledged=0 if stale else existing)
    old = [(p, p.stat().st_ino, hashlib.sha256(p.read_bytes()).hexdigest())
           for p in (s.job/'results').rglob('*.wav')]
    assert s.service.run(s.job.name)['completed'] == 3
    assert s.admission == [0, s.remaining]
    assert s.calls == list(range(existing+1, 4))
    assert all(p.stat().st_ino == ino and hashlib.sha256(p.read_bytes()).hexdigest() == sha
               for p, ino, sha in old)
    assert s.state['status']=='complete' and not list(s.job.glob('.work-*'))


def test_complete_batch_needs_no_new_disk_reservation(tmp_path, monkeypatch):
    s = scenario(tmp_path, monkeypatch, existing=3)
    s.available[0] = 0
    assert s.service.run(s.job.name)['status']=='complete'
    assert s.admission == [0, 0] and s.calls == []


def test_fresh_batch_keeps_original_disk_budget(tmp_path, monkeypatch):
    s = scenario(tmp_path, monkeypatch, existing=0)
    assert s.service.run(s.job.name)['completed'] == 3
    assert s.admission == [0, s.original_budget]
    assert s.calls == [1, 2, 3]


def test_missing_acknowledged_result_rejected_before_disk_reserve(tmp_path, monkeypatch):
    s = scenario(tmp_path, monkeypatch, existing=0, acknowledged=1)
    with pytest.raises(ValueError, match='acknowledged'):
        s.service.run(s.job.name)
    assert s.admission == [0] and s.calls == []


def test_inventory_change_between_leases_refused(tmp_path, monkeypatch):
    s = scenario(tmp_path, monkeypatch)
    s.available[0] = s.original_budget
    original = s.service._admission
    @contextmanager
    def changed(*args, **kwargs):
        with original(*args, **kwargs) as lease:
            if kwargs.get('disk', 0):
                completed(s.job, s.definition, 2, 10000)
            yield lease
    s.service._admission = changed
    with pytest.raises(ValueError, match='inventory changed'):
        s.service.run(s.job.name)
    assert s.calls == [] and s.state['completed'] == 1


def test_enospc_after_first_publication_and_retry(tmp_path, monkeypatch):
    s = scenario(tmp_path, monkeypatch, existing=0)
    def injected(job, definition, row, stage, ffmpeg, **kwargs):
        if row['index']==2:
            (stage/'partial').write_bytes(b'partial')
            raise OSError(errno.ENOSPC, 'Injected write failure')
        return s.convert(job, definition, row, stage, ffmpeg, **kwargs)
    monkeypatch.setattr(store.media_worker, 'convert_item', injected)
    with pytest.raises(OSError) as exc:
        s.service.run(s.job.name)
    assert exc.value.errno==errno.ENOSPC
    assert s.state['completed']==1 and s.state['status']=='failed'
    assert not list(s.job.glob('.work-*'))
    first = next((s.job/'results/000001').glob('*.wav'))
    before = first.stat().st_ino, first.read_bytes()
    s.available[0] -= first.stat().st_size
    monkeypatch.setattr(store.media_worker, 'convert_item', s.convert)
    assert s.service.run(s.job.name)['completed']==3
    assert s.calls==[1,2,3] and (first.stat().st_ino, first.read_bytes())==before
