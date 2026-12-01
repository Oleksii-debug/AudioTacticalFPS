"""An interrupted batch must not spend its already occupied staging bytes again."""
from contextlib import contextmanager
from pathlib import Path

import pytest
from carr_library.audio import media_conversion as store
from test_res08_queue_resume import scenario


def stale(job, index, size):
    directory = job / f'.work-old{index:05d}'
    directory.mkdir()
    payload = directory / 'partial.wav'
    payload.write_bytes(b'x' * size)
    return payload


@pytest.mark.parametrize('existing', [0, 1, 2])
@pytest.mark.parametrize('sizes', [(1,), (65536,), (1234, 5678), (0,)])
def test_retained_stages_reduce_admission_and_item_budget(tmp_path, monkeypatch, existing, sizes):
    s = scenario(tmp_path, monkeypatch, existing=existing)
    paths = [stale(s.job, i, size) for i, size in enumerate(sizes)]
    wanted = s.remaining - sum(sizes)
    budgets = []
    def converted(job, definition, row, stage, ffmpeg, *, cancelled, budget):
        budgets.append(budget.max_output_bytes)
        return s.convert(job, definition, row, stage, ffmpeg, cancelled=cancelled, budget=budget)
    monkeypatch.setattr(store.media_worker, 'convert_item', converted)
    assert s.service.run(s.job.name)['completed'] == 3
    assert s.admission == [0, wanted]
    assert budgets == [wanted - 10000 * i for i in range(3 - existing)]
    assert all(p.read_bytes() == b'x' * n for p, n in zip(paths, sizes))
    assert set(s.job.glob('.work-*')) == {p.parent for p in paths}


@pytest.mark.parametrize('delta', [0, 1, -4095, 65536])
def test_exhausted_staging_allowance_refuses_new_work(tmp_path, monkeypatch, delta):
    s = scenario(tmp_path, monkeypatch)
    p = stale(s.job, 0, s.remaining + delta)
    with pytest.raises(ValueError, match='remaining job disk allowance'):
        s.service.run(s.job.name)
    assert s.admission == [0] and s.calls == []
    assert p.stat().st_size == s.remaining + delta
    assert s.state['completed'] == 1 and s.state['status'] == 'failed'


def test_staging_growth_during_admission_refuses_conversion(tmp_path, monkeypatch):
    s = scenario(tmp_path, monkeypatch)
    p = stale(s.job, 0, 1000)
    original = s.service._admission
    @contextmanager
    def changed(*args, **kwargs):
        with original(*args, **kwargs) as lease:
            if kwargs.get('disk', 0):
                p.write_bytes(b'y' * 1001)
            yield lease
    s.service._admission = changed
    with pytest.raises(ValueError, match='stages changed during resource admission'):
        s.service.run(s.job.name)
    assert s.calls == [] and p.read_bytes() == b'y' * 1001


def test_staging_growth_between_items_preserves_published_prefix(tmp_path, monkeypatch):
    s = scenario(tmp_path, monkeypatch, existing=0)
    p = stale(s.job, 0, 1000)
    def progress(done, total, state):
        if done == 1 and state == 'Verified an audio result':
            p.write_bytes(b'y' * 2000)
    with pytest.raises(ValueError, match='stages changed before conversion'):
        s.service.run(s.job.name, progress=progress)
    assert s.calls == [1] and s.state['completed'] == 1
    assert len(store.verified_results(s.job, s.definition)) == 1
    assert p.read_bytes() == b'y' * 2000


def test_growth_during_conversion_prevents_publication(tmp_path, monkeypatch):
    s = scenario(tmp_path, monkeypatch, existing=0)
    p = stale(s.job, 0, 1000)
    def convert(*args, **kwargs):
        result = s.convert(*args, **kwargs)
        p.write_bytes(b'y' * 2000)
        return result
    monkeypatch.setattr(store.media_worker, 'convert_item', convert)
    with pytest.raises(ValueError, match='stages changed during conversion'):
        s.service.run(s.job.name)
    assert s.calls == [1] and s.state['completed'] == 0
    assert not list((s.job / 'results').iterdir())
    assert list(s.job.glob('.work-*')) == [p.parent]
    assert p.read_bytes() == b'y' * 2000


def test_completed_job_needs_no_new_reservation_even_with_orphan(tmp_path, monkeypatch):
    s = scenario(tmp_path, monkeypatch, existing=3)
    p = stale(s.job, 0, s.remaining + 1)
    assert s.service.run(s.job.name)['status'] == 'complete'
    assert s.admission == [0, 0] and s.calls == []
    assert p.exists()


def test_nested_stage_and_active_exclusion(tmp_path):
    p = stale(tmp_path, 0, 19)
    nested = p.parent / 'nested'
    nested.mkdir()
    (nested / 'verification.wav').write_bytes(b'z' * 29)
    active = stale(tmp_path, 1, 71)
    assert store._retained_work_bytes(tmp_path, cancelled=lambda: False) == 119
    assert store._retained_work_bytes(tmp_path, cancelled=lambda: False, active=active.parent) == 48
    assert active.exists()


def test_cancelled_scan_never_accesses_directory(tmp_path):
    with pytest.raises(InterruptedError):
        store._retained_work_bytes(tmp_path / 'absent', cancelled=lambda: True)


def test_late_cancel_scan_does_not_report_success(tmp_path, monkeypatch):
    p = stale(tmp_path, 0, 1000)
    stopped = False
    original = store.storage_bytes
    def count(*args, **kwargs):
        nonlocal stopped
        value = original(*args, **kwargs)
        stopped = True
        return value
    monkeypatch.setattr(store, 'storage_bytes', count)
    with pytest.raises(InterruptedError):
        store._retained_work_bytes(tmp_path, cancelled=lambda: stopped)
    assert p.exists()


def test_work_prefix_regular_file_is_rejected(tmp_path):
    path = tmp_path / '.work-notdir'
    path.write_bytes(b'preserve')
    with pytest.raises(ValueError):
        store._retained_work_bytes(tmp_path, cancelled=lambda: False)
    assert path.read_bytes() == b'preserve'


def test_work_prefix_symlink_is_rejected(tmp_path):
    outside = tmp_path / 'outside'
    outside.mkdir()
    (outside / 'keep').write_bytes(b'keep')
    try:
        (tmp_path / '.work-link').symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('directory symlink unavailable')
    with pytest.raises(ValueError):
        store._retained_work_bytes(tmp_path, cancelled=lambda: False)
    assert (outside / 'keep').read_bytes() == b'keep'


def test_root_inventory_is_bounded(tmp_path, monkeypatch):
    stale(tmp_path, 0, 1)
    stale(tmp_path, 1, 1)
    monkeypatch.setattr(store, 'MAX_FILES', 1)
    with pytest.raises(ValueError, match='entry allowance'):
        store._retained_work_bytes(tmp_path, cancelled=lambda: False)
