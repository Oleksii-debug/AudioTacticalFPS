"""Studio master navigation must be validated before replacing active audio.

Uses a real synthetic WAV and the shared WavePlayer API; the device boundary
is a double, and the Studio handler is executed without importing wx.
"""
import ast
import hashlib
import struct
from pathlib import Path
from types import MethodType, SimpleNamespace
import wave

import pytest
from carr_library.audio import player as player_module
from carr_library.audio.player import WavePlayer
from carr_library.audio.playback_devices import PlaybackDevice
from carr_library.ui.studio_labels import studio_text

RATES = (8000, 16000, 22050, 24000, 44100, 48000, 96000)


class NativeDouble:
    def __init__(self):
        self.calls = []
        self.fail = False
        self.mode = 'playing'

    def play(self, path, **kwargs):
        self.calls.append((path, kwargs))
        if self.fail:
            raise ValueError('controlled device rejection')


def recording(path, rate, channels, frames):
    with wave.open(str(path), 'wb') as stream:
        stream.setparams((channels, 2, rate, frames, 'NONE', 'not compressed'))
        stream.writeframes(b'\x11\x00' * frames * channels)
    return path


def snapshot(player):
    return (player._queue, player.playlist_index, player.path,
            player.duration_seconds, player._device_id, player._ab,
            player.segments, player._auto_advance, player._sleep_deadline,
            player._ended, player._end_seconds)


@pytest.fixture
def handler():
    source = Path(player_module.__file__).parents[1] / 'ui' / 'audio_studio.py'
    tree = ast.parse(source.read_text(encoding='utf-8'), filename=str(source))
    method, = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
               and node.name == '_play_after_progress']
    # Keep the real localized status publication when isolating the handler
    # from wx. The helper is part of the production method's namespace.
    helper, = [node for node in tree.body if isinstance(node, ast.FunctionDef)
               and node.name == '_studio_text']
    binding, = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
                and node.name == '_selected_playback_binding']
    module = ast.Module(body=[helper, method, binding], type_ignores=[])
    namespace = {'Path': Path, 'studio_text': studio_text, '__package__': 'carr_library.ui'}
    exec(compile(module, str(source), 'exec'), namespace)
    def invoke(dialog):
        dialog._selected_playback_binding = MethodType(namespace[binding.name], dialog)
        return namespace[method.name](dialog)

    return invoke


@pytest.fixture(params=RATES)
def rate(request):
    return request.param


@pytest.fixture(params=(1, 2))
def channels(request):
    return request.param


@pytest.fixture
def active(tmp_path, monkeypatch, rate, channels):
    monkeypatch.setattr(player_module, 'os', SimpleNamespace(name='posix'), raising=False)
    player = WavePlayer()
    native = NativeDouble()
    player.native = native
    first = recording(tmp_path / 'попередній.wav', rate, channels, 80)
    target = recording(tmp_path / 'master.wav', rate, channels, 64)
    player.play(first, device_id=3)
    player.set_segments([(0, 'Previous chapter')])
    player._ab, player._sleep_deadline = (0, 1 / rate), 42.0
    before = snapshot(player)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    return player, native, target, before, digest


def studio(player, result, *, dirty=False, selection=1, language='en'):
    events = []
    messages = []

    def message(text, **kwargs):
        events.append('message')
        messages.append((text, kwargs))
    explicit = PlaybackDevice(7, 'Synthetic output', 'synthetic-interface-7', 1, 2, 3, 2)
    dialog = SimpleNamespace(controller=SimpleNamespace(result=result), editing_dirty=dirty,
        playback=player, playback_device=SimpleNamespace(GetSelection=lambda: selection),
        playback_device_ids=[None, explicit.index], playback_device_bindings=[None, explicit],
        _last_playback_error='previous',
        parent=SimpleNamespace(ui_language=language), messages=messages,
        _refresh_playback_choices=lambda: events.append('choices'),
        refresh_playback=lambda: events.append('status'),
        _message=message,
        _error=lambda exc: events.append(exc))
    return dialog, events


def result_for(target):
    return {'output': str(target), 'chapters': [{'start_frame': 0, 'title': 'Розділ'}],
            'playback_markers': [{'frame': 1, 'label': 'Реакція'}]}


@pytest.mark.parametrize('bad', ('chapter-end', 'chapter-negative', 'chapter-bool', 'chapter-float',
    'chapter-empty', 'chapter-null', 'chapter-nul', 'marker-end', 'marker-negative',
    'marker-bool', 'marker-float', 'marker-empty', 'marker-null', 'marker-nul', 'marker-missing'))
def test_invalid_studio_navigation_preserves_existing_audio(active, handler, bad):
    player, native, target, before, digest = active
    result = result_for(target)
    chapter, marker = result['chapters'][0], result['playback_markers'][0]
    row = chapter if bad.startswith('chapter') else marker
    field = 'start_frame' if row is chapter else 'frame'
    label = 'title' if row is chapter else 'label'
    case = bad.split('-')[1]
    if case in ('end', 'negative', 'bool', 'float'):
        row[field] = {'end': 64, 'negative': -1, 'bool': True, 'float': 1.5}[case]
    elif case == 'missing':
        del row[label]
    else:
        row[label] = {'empty': ' ', 'null': None, 'nul': 'a\x00b'}[case]
    dialog, events = studio(player, result)
    handler(dialog)
    assert len(native.calls) == 1, 'invalid metadata interrupted the old recording'
    assert snapshot(player) == before
    assert len(events) == 1 and isinstance(events[0], (ValueError, KeyError))
    assert dialog._last_playback_error == 'previous'
    assert hashlib.sha256(target.read_bytes()).hexdigest() == digest


@pytest.mark.parametrize('output', ('wav', 'mp3', 'no-chapters', 'shared-frame', 'last-frame', 'long-title', 'literal-marker', 'long-marker'))
@pytest.mark.parametrize('language', ('en', 'uk'))
def test_valid_studio_navigation_starts_once(active, handler, rate, output, language):
    player, native, target, before, digest = active
    result = result_for(target)
    prefix = 'Маркер: ' if language == 'uk' else 'Marker: '
    expected = ((0.0, 'Розділ'), (1 / rate, prefix + 'Реакція'))
    if output == 'mp3':
        result['output'] = str(target.with_suffix('.mp3'))
    elif output == 'no-chapters':
        result['chapters'] = []
        expected = ()
    elif output == 'shared-frame':
        result['chapters'].append({'start_frame': 0, 'title': 'Друга глава'})
        result['playback_markers'][0]['frame'] = 0
        expected = ((0.0, 'Розділ — Друга глава — ' + prefix + 'Реакція'),)
    elif output == 'last-frame':
        result['playback_markers'][0]['frame'] = 63
        expected = ((0.0, 'Розділ'), (63 / rate, prefix + 'Реакція'))
    elif output == 'long-title':
        result['chapters'][0]['title'] = 'а' * 550
        expected = ((0.0, 'а' * 500), (1 / rate, prefix + 'Реакція'))
    elif output == 'literal-marker':
        result['playback_markers'][0]['label'] = 'Marker: {title} — Реакція'
        expected = ((0.0, 'Розділ'), (1 / rate, prefix + 'Marker: {title} — Реакція'))
    elif output == 'long-marker':
        result['playback_markers'][0]['label'] = 'ї' * 550
        expected = ((0.0, 'Розділ'), (1 / rate, (prefix + 'ї' * 550)[:500]))
    dialog, events = studio(player, result, language=language)
    handler(dialog)
    assert events == ['choices', 'status', 'message']
    expected_message = (
        'Починається відтворення готової майстер-доріжки. Використовуйте паузу, продовження, часові елементи керування або зупинку.'
        if language == 'uk' else
        'Starting the rendered master. Use Pause / resume, timeline controls or Stop playback.'
    )
    assert dialog.messages == [(expected_message, {'focus': True})]
    assert dialog._last_playback_error is None
    assert len(native.calls) == 2 and native.calls[-1][0] == target
    assert native.calls[-1][1]['device_id'] is dialog.playback_device_bindings[1]
    assert native.calls[-1][1]['device_id'].index == 7
    assert player.segments == expected
    assert player.playlist == (target,) and player.playlist_index == 0
    assert player._ab is None
    assert hashlib.sha256(target.read_bytes()).hexdigest() == digest


@pytest.mark.parametrize('bad', (None, {}, [(0, 'A'), (0, 'B')], [(2, 'A'), (1, 'B')],
    [(64, 'A')], [(-1, 'A')], [(True, 'A')], [(0.0, 'A')], [(0, '')],
    [(0, 'x' * 501)], [(0, 'a\x00b')], [(0,)], [(0, 1)]))
def test_direct_frame_contract_is_atomic(active, bad):
    player, native, target, before, digest = active
    with pytest.raises(ValueError):
        player.play(target, segment_frames=bad)
    assert len(native.calls) == 1 and snapshot(player) == before


def test_segment_limit_preflight(active):
    player, native, target, before, digest = active
    with pytest.raises(ValueError, match='bounded'):
        player.play(target, segment_frames=[(0, 'A')] * (player.MAX_SEGMENTS + 1))
    assert len(native.calls) == 1 and snapshot(player) == before


def test_backend_rejection_does_not_publish_new_navigation(active):
    player, native, target, before, digest = active
    native.fail = True
    with pytest.raises(ValueError, match='controlled device rejection'):
        player.play(target, segment_frames=[(0, 'New')], device_id=7)
    assert len(native.calls) == 2 and snapshot(player) == before


@pytest.mark.parametrize('mode', ('missing-result', 'dirty', 'missing-master', 'invalid-device'))
def test_studio_guard_prevents_device_call(active, handler, mode):
    player, native, target, before, digest = active
    result = None if mode == 'missing-result' else result_for(target)
    if mode == 'missing-master':
        result['output'] = str(target.parent / 'absent' / 'master.mp3')
    dialog, events = studio(player, result, dirty=mode == 'dirty',
                            selection=-1 if mode == 'invalid-device' else 1)
    handler(dialog)
    assert len(native.calls) == 1 and snapshot(player) == before
    assert len(events) == 1 and isinstance(events[0], Exception)
    assert not isinstance(events[0], AttributeError)
    if mode == 'invalid-device':
        assert isinstance(events[0], ValueError)
        assert str(events[0]) == 'Choose an available playback output.'


def rf64(path, rate, channels, frames):
    data = b'\x11\x00' * frames * channels
    ds64 = struct.pack('<4sIQQQI', b'ds64', 28, 72 + len(data), len(data), frames, 0)
    fmt = struct.pack('<4sIHHIIHH', b'fmt ', 16, 1, channels, rate,
                      rate * channels * 2, channels * 2, 16)
    path.write_bytes(b'RF64\xff\xff\xff\xffWAVE' + ds64 + fmt
                     + b'data\xff\xff\xff\xff' + data)
    return path


@pytest.mark.parametrize('frames', (1, 2, 17, 10001))
def test_exact_rf64_frame_navigation(active, rate, channels, frames):
    player, native, target, before, digest = active
    target = rf64(target.parent / 'великий.wav', rate, channels, frames)
    pairs = [(0, 'Opening')] if frames == 1 else [(0, 'Opening'), (frames - 1, 'Last')]
    player.play(target, segment_frames=pairs)
    assert player.segments == tuple((frame / rate, title) for frame, title in pairs)
    assert len(native.calls) == 2 and native.calls[-1][0] == target
    assert player.duration_seconds == frames / rate


@pytest.mark.parametrize('kind', ('truncated', 'empty', 'invalid-rf64'))
def test_corrupt_master_keeps_old_selection(active, handler, rate, channels, kind):
    player, native, target, before, digest = active
    if kind == 'truncated':
        target.write_bytes(target.read_bytes()[:-1])
    elif kind == 'empty':
        recording(target, rate, channels, 0)
    else:
        rf64(target, rate, channels, 64)
        data = bytearray(target.read_bytes()); data[36:44] = struct.pack('<Q', 1)
        target.write_bytes(data)
    dialog, events = studio(player, result_for(target))
    handler(dialog)
    assert len(native.calls) == 1 and snapshot(player) == before
    assert len(events) == 1 and isinstance(events[0], Exception)
    assert not isinstance(events[0], AttributeError)


def test_invalid_navigation_does_not_halt_ffplay(active, monkeypatch):
    player, native, target, before, digest = active
    player.native = None
    calls = []
    monkeypatch.setattr(player, '_halt', lambda: calls.append('halt'), raising=False)
    monkeypatch.setattr(player_module.shutil, 'which', lambda _: '/fake/ffplay')
    monkeypatch.setattr(player_module.subprocess, 'Popen', lambda *a, **k: calls.append('spawn'))
    with pytest.raises(ValueError):
        player.play(target, segment_frames=[(64, 'Outside')])
    assert calls == [] and snapshot(player) == before
