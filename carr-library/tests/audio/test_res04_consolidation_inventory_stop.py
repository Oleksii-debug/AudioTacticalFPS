"""Consolidation inventory never acknowledges Stop at its outer boundaries."""
from contextlib import contextmanager

import pytest
from carr_library.audio import clip_consolidation as consolidation
from carr_library.audio.jobs import RenderCancelled


@pytest.mark.parametrize('layout', ['empty', 'ordinary', 'receipt'])
@pytest.mark.parametrize('boundary', ['entry', 'directory', 'scan_close'])
def test_inventory_stop_at_outer_boundaries(tmp_path, monkeypatch, layout, boundary):
    if layout == 'ordinary':
        (tmp_path / 'draft.txt').write_text('synthetic', encoding='utf-8')
    elif layout == 'receipt':
        (tmp_path / ('clip-consolidation-' + 'a' * 64 + '.json')).write_text('{}', encoding='utf-8')
    stopped = boundary == 'entry'
    calls = []
    original_directory = consolidation.checked_directory
    original_scandir = consolidation.os.scandir

    def directory(path):
        nonlocal stopped
        calls.append('directory')
        result = original_directory(path)
        if boundary == 'directory':
            stopped = True
        return result

    @contextmanager
    def scan(path):
        nonlocal stopped
        calls.append('scan')
        with original_scandir(path) as entries:
            yield entries
        if boundary == 'scan_close':
            stopped = True

    def verify(*args, **kwargs):
        calls.append('verify')
        return {'synthetic': True}

    monkeypatch.setattr(consolidation, 'checked_directory', directory)
    monkeypatch.setattr(consolidation.os, 'scandir', scan)
    monkeypatch.setattr(consolidation, 'verify_receipt', verify)
    with pytest.raises(RenderCancelled):
        consolidation.retained_receipts(tmp_path, cancelled=lambda: stopped)
    if boundary == 'entry':
        assert calls == []
    elif boundary == 'directory':
        assert calls == ['directory']
    else:
        assert calls == ['directory', 'scan'] + (['verify'] if layout == 'receipt' else [])


@pytest.mark.parametrize('layout', ['empty', 'ordinary', 'receipt'])
def test_inventory_unchanged_without_stop(tmp_path, monkeypatch, layout):
    expected = {}
    if layout == 'ordinary':
        (tmp_path / 'draft.txt').write_text('synthetic', encoding='utf-8')
    elif layout == 'receipt':
        receipt = tmp_path / ('clip-consolidation-' + 'a' * 64 + '.json')
        receipt.write_text('{}', encoding='utf-8')
        expected[receipt.name] = (receipt, {'synthetic': True})
    monkeypatch.setattr(consolidation, 'verify_receipt', lambda *args, **kwargs: {'synthetic': True})
    assert consolidation.retained_receipts(tmp_path) == expected


@pytest.mark.parametrize('rate', consolidation.SAMPLE_RATES)
@pytest.mark.parametrize('boundary', ['entry', 'directory', 'lock', 'none'])
def test_consolidation_admission_stop(tmp_path, monkeypatch, rate, boundary):
    """Stop before project inspection/lock or before admitting the worker."""
    stopped = boundary == 'entry'
    calls = []
    result = object()
    original_directory = consolidation.checked_directory
    original_lock = consolidation.project_lock

    def directory(path):
        nonlocal stopped
        calls.append('directory')
        value = original_directory(path)
        if boundary == 'directory':
            stopped = True
        return value

    @contextmanager
    def lock(path):
        nonlocal stopped
        calls.append('lock')
        with original_lock(path):
            try:
                if boundary == 'lock':
                    stopped = True
                yield
            finally:
                calls.append('unlock')

    def worker(*args, **kwargs):
        calls.append('worker')
        return result

    monkeypatch.setattr(consolidation, 'checked_directory', directory)
    monkeypatch.setattr(consolidation, 'project_lock', lock)
    monkeypatch.setattr(consolidation, '_consolidate', worker)

    def run():
        return consolidation.consolidate_clips(
            tmp_path, consolidation.Clip('first', 'first.wav'),
            consolidation.Clip('second', 'second.wav'), ffmpeg='unused',
            sample_rate=rate, cancelled=lambda: stopped)

    if boundary == 'none':
        assert run() is result
        assert calls == ['directory', 'lock', 'worker', 'unlock']
    else:
        with pytest.raises(RenderCancelled):
            run()
        assert calls == {'entry': [], 'directory': ['directory'],
                         'lock': ['directory', 'lock', 'unlock']}[boundary]
    assert (tmp_path / '.render.lock').exists() == (boundary in ('lock', 'none'))
    assert not (tmp_path / 'cache').exists()
