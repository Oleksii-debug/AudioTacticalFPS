"""The publication contract must be stricter than the encoder's byte limit."""
import pytest
from carr_library.audio import media_conversion as store
from test_res08_queue_budget import record
from test_res08_queue_resume import scenario
from test_res08_retained_work import stale

@pytest.mark.parametrize('existing', [0, 1, 2])
@pytest.mark.parametrize('orphan_bytes', [0, 1234])
@pytest.mark.parametrize('delta', [0, 1, 4096])
def test_oversized_receipt_never_published(tmp_path, monkeypatch, existing, orphan_bytes, delta):
    s = scenario(tmp_path, monkeypatch, count=existing+1, existing=existing)
    orphan = stale(s.job, 0, orphan_bytes) if orphan_bytes else None
    old = {p: p.read_bytes() for p in (s.job/'results').rglob('*') if p.is_file()}
    def converted(job, definition, row, stage, ffmpeg, *, cancelled, budget):
        name = store.output_name(row)
        return dict(path=name, codec='pcm_s16le', sample_rate=48000, channels=1,
                    pcm_bits=16, decoded_frames=1,
                    **record(stage / name, budget.max_output_bytes+delta))
    monkeypatch.setattr(store.media_worker, 'convert_item', converted)
    with pytest.raises(ValueError, match='remaining job disk allowance'):
        s.service.run(s.job.name)
    assert s.state['completed'] == existing and s.state['status'] == 'failed'
    assert len(store.verified_results(s.job, s.definition)) == existing
    assert {p: p.read_bytes() for p in (s.job/'results').rglob('*') if p.is_file()} == old
    assert set(s.job.glob('.work-*')) == ({orphan.parent} if orphan else set())
    if orphan:
        assert orphan.stat().st_size == orphan_bytes

@pytest.mark.parametrize('existing', [0, 1, 2])
@pytest.mark.parametrize('orphan_bytes', [0, 1234])
def test_one_byte_below_limit_can_reopen(tmp_path, monkeypatch, existing, orphan_bytes):
    s = scenario(tmp_path, monkeypatch, count=existing+1, existing=existing)
    if orphan_bytes:
        stale(s.job, 0, orphan_bytes)
    def converted(job, definition, row, stage, ffmpeg, *, cancelled, budget):
        name = store.output_name(row)
        return dict(path=name, codec='pcm_s16le', sample_rate=48000, channels=1,
                    pcm_bits=16, decoded_frames=1,
                    **record(stage / name, budget.max_output_bytes-1))
    monkeypatch.setattr(store.media_worker, 'convert_item', converted)
    assert s.service.run(s.job.name)['completed'] == existing+1
    assert s.state['status'] == 'complete'
    assert len(store.verified_results(s.job, s.definition)) == existing+1
