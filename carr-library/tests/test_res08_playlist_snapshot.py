"""RES-08: test selection snapshot before expensive inspection and bounded numbers."""
import importlib
import os
import pytest
from pathlib import Path

player = importlib.import_module(os.environ.get('RES08_PLAYER_MODULE', 'carr_library.audio.player'))

@pytest.fixture
def p(monkeypatch):
    obj = player.WavePlayer.__new__(player.WavePlayer)
    obj._queue = ('existing',)
    obj.playlist_index = 0
    obj._path, obj._duration = Path('old.wav'), 10
    obj._ab, obj.segments = (1, 2), ((1, 'old'),)
    obj._sleep_deadline = 50
    obj._clock = lambda: 10.0
    obj._stops = 0
    def stop():
        obj._stops += 1
    monkeypatch.setattr(obj, 'stop', stop, raising=False)
    monkeypatch.setattr(obj, '_check_current_recording', lambda: None, raising=False)
    # Native state is intentionally not used; numeric rejection happens before it.
    return obj

@pytest.mark.parametrize('operation', ['set_playlist', 'enqueue'])
@pytest.mark.parametrize('mutation', ['append', 'remove', 'replace', 'reverse', 'clear', 'overflow'])
def test_original_selection_is_fixed(p, monkeypatch, operation, mutation):
    paths = ['one.wav', 'two.wav', 'three.wav']
    original = tuple(paths)
    calls = []
    def inspect(path):
        calls.append(path)
        if len(calls) == 1:
            if mutation == 'append': paths.append('extra.wav')
            elif mutation == 'remove': paths.pop(1)
            elif mutation == 'replace': paths[1] = 'replacement.wav'
            elif mutation == 'reverse': paths.reverse()
            elif mutation == 'clear': paths.clear()
            elif mutation == 'overflow': paths.extend(['extra.wav'] * 256)
        return path
    monkeypatch.setattr(player, '_queue_item', inspect, raising=False)
    getattr(p, operation)(paths)
    assert tuple(calls) == original
    assert p._queue == (('existing',) if operation == 'enqueue' else ()) + original
    assert p._stops == (operation == 'set_playlist')

@pytest.mark.parametrize('operation', ['set_playlist', 'enqueue'])
def test_missing_file_is_atomic(p, monkeypatch, operation):
    def inspect(path):
        if path == 'missing.wav': raise FileNotFoundError(path)
        return path
    monkeypatch.setattr(player, '_queue_item', inspect, raising=False)
    with pytest.raises(FileNotFoundError): getattr(p, operation)(['valid.wav', 'missing.wav'])
    assert p._queue == ('existing',)
    assert p.playlist_index == 0
    assert p._stops == 0
    assert p._ab == (1, 2)

@pytest.mark.parametrize('operation,count', [('set_playlist',257), ('enqueue',256)])
def test_limit_before_io(p, monkeypatch, operation, count):
    def inspect(path): pytest.fail('must not inspect oversized selection')
    monkeypatch.setattr(player, '_queue_item', inspect, raising=False)
    with pytest.raises(ValueError): getattr(p, operation)(['x.wav'] * count)
    assert p._queue == ('existing',)
    assert p._stops == 0

@pytest.mark.parametrize('value', [10**1000, -10**1000, float('nan'), float('inf'), -float('inf'), True, 0, -1, 604801], ids=['huge','negative-huge','nan','inf','negative-inf','bool','zero','negative','above-max'])
def test_timer_rejects_bad_number(p, value):
    with pytest.raises(ValueError): p.set_sleep_timer(value)
    assert p._sleep_deadline == 50

@pytest.mark.parametrize('start,end', [(0,10**1000),(-10**1000,1),(float('nan'),1),(0,float('inf')),(True,2),(1,1),(2,1)], ids=['huge','negative-huge','nan','inf','bool','empty','inverted'])
def test_loop_rejects_bad_number(p, start, end):
    with pytest.raises(ValueError): p.set_ab_loop(start,end)
    assert p._ab == (1,2)

@pytest.mark.parametrize('value', [1, 60, 604800])
def test_valid_timer(p,value):
    p.set_sleep_timer(value)
    assert p._sleep_deadline == 10+value
    p.set_sleep_timer(None)
    assert p._sleep_deadline is None
