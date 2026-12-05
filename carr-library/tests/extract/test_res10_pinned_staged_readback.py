"""Bounded staged model readback with real disk fault injection, no private assets."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

import pytest
from carr_library.extract import pinned_tessdata as pinned


@pytest.fixture
def model_set(tmp_path, monkeypatch):
    src = tmp_path / 'моделі-ľ'
    src.mkdir()
    data = {'eng': b'english-model', 'ukr': b'ukrainian-model', 'osd': b'osd-model'}
    pins = {lang: (len(raw), sha256(raw).hexdigest()) for lang, raw in data.items()}
    for lang, raw in data.items():
        (src / (lang + '.traineddata')).write_bytes(raw)
    monkeypatch.setattr(pinned, 'MODELS', {lang: pins[lang] for lang in ('eng', 'ukr')})
    monkeypatch.setattr(pinned, 'OSD_MODEL', pins['osd'])
    return src, data, pins


@pytest.mark.parametrize('osd', [False, True])
@pytest.mark.parametrize('damage', ['flip', 'truncate', 'append', 'remove'])
def test_refuses_corrupt_staged_bytes_after_writer_closes(tmp_path, monkeypatch, model_set, osd, damage):
    src, data, _ = model_set
    dest = tmp_path / 'перевірені-ľ'
    selected = 'osd' if osd else 'eng+ukr'
    victim = dest / ('osd.traineddata' if osd else 'eng.traineddata')
    real_open = Path.open

    @contextmanager
    def corrupt_writer(path, *args, **kwargs):
        with real_open(path, *args, **kwargs) as stream:
            yield stream
        raw = data['osd' if osd else 'eng']
        if damage == 'remove':
            path.unlink()
        else:
            broken = {'flip': bytes([raw[0] ^ 1]) + raw[1:],
                      'truncate': raw[:-1], 'append': raw + b'!'}[damage]
            with real_open(path, 'wb') as stream:
                stream.write(broken)

    def patched_open(path, *args, **kwargs):
        if path == victim and args == ('xb',):
            return corrupt_writer(path, *args, **kwargs)
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'open', patched_open)
    with pytest.raises((OSError, ValueError)):
        pinned.stage_pinned_models(f'List of available languages in "{src}" (3):',
                                   selected, dest, lambda: 10, osd=osd)
    assert all((src / (lang + '.traineddata')).read_bytes() == raw for lang, raw in data.items())


@pytest.mark.parametrize('osd', [False, True])
def test_readback_preserves_order_and_actual_bytes(tmp_path, model_set, osd):
    src, data, pins = model_set
    dest = tmp_path / 'verified'
    selected = 'osd' if osd else 'ukr+eng'
    args, proof = pinned.stage_pinned_models(f'List of available languages in "{src}" (3):',
                                           selected, dest, lambda: 10, osd=osd)
    assert args == ['--tessdata-dir', str(dest), '--oem', '0' if osd else '1']
    assert list(proof['model_sha256']) == selected.split('+')
    for lang in selected.split('+'):
        assert (dest / (lang + '.traineddata')).read_bytes() == data[lang]
        assert proof['model_sha256'][lang] == pins[lang][1]


def test_cancelled_during_readback_never_admits_model(tmp_path, monkeypatch, model_set):
    src, data, _ = model_set
    dest = tmp_path / 'verified'
    target = dest / 'eng.traineddata'
    real_open = Path.open
    reading = False

    def spy_open(path, *args, **kwargs):
        nonlocal reading
        if path == target and args == ('rb',):
            reading = True
        return real_open(path, *args, **kwargs)

    def remaining():
        if reading:
            raise InterruptedError('synthetic cancellation during readback')
        return 10

    monkeypatch.setattr(Path, 'open', spy_open)
    with pytest.raises(InterruptedError, match='synthetic cancellation'):
        pinned.stage_pinned_models(f'List of available languages in "{src}" (3):',
                                   'eng', dest, remaining)
    assert (src / 'eng.traineddata').read_bytes() == data['eng']
