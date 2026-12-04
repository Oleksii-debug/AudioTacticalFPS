"""The last verification callback must not authorize a stale cache hit."""
import os

import pytest

from carr_library.audio import ffmpeg, jobs

from tests.audio.test_res12_quarantine_inventory import KEY, make_cache


@pytest.mark.parametrize('change', ['wav', 'receipt', 'new_companion', 'removed_receipt', 'stop'])
def test_final_callback_cannot_admit_stale_chunk(tmp_path, monkeypatch, change):
    cache, wav, receipt, mid = make_cache(tmp_path, corrupt=False)
    state = {'format_checked': False, 'last_stat': False, 'changed': False}
    before = {}
    actual_wav_info = ffmpeg.wav_info
    actual_regular = jobs.regular_file

    def inspect_wav(*args, **kwargs):
        result = actual_wav_info(*args, **kwargs)
        state['format_checked'] = True
        return result

    def regular(path):
        result = actual_regular(path)
        # Only the final WAV stat occurs after the format check for a
        # valid chunk with no companions.
        if path == wav and state['format_checked']:
            state['last_stat'] = True
        return result

    def cancelled():
        if not state['last_stat'] or state['changed']:
            return False
        state['changed'] = True
        if change in ('wav', 'receipt'):
            target = wav if change == 'wav' else receipt
            replacement = tmp_path / 'replacement'
            replacement.write_bytes(b'X' * target.stat().st_size)
            os.replace(replacement, target)
        elif change == 'new_companion':
            mid.write_bytes(b'new uncommitted companion')
        elif change == 'removed_receipt':
            receipt.unlink()
        before.update({p: p.read_bytes() for p in (wav, receipt, mid) if p.exists()})
        return change == 'stop'

    monkeypatch.setattr(ffmpeg, 'wav_info', inspect_wav)
    monkeypatch.setattr(jobs, 'regular_file', regular)
    cache.cancelled = cancelled
    if change == 'stop':
        with pytest.raises(jobs.RenderCancelled):
            cache.get(KEY)
    else:
        with pytest.raises(RuntimeError, match='changed during verification'):
            cache.get(KEY)
    assert state['changed']
    assert {p: p.read_bytes() for p in (wav, receipt, mid) if p.exists()} == before
    assert not (cache.root / 'quarantine').exists()
