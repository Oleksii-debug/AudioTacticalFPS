"""Integrity checks for the public bridge, using generated transcript files."""
from hashlib import sha256
import json
import os
import sys
from types import SimpleNamespace

import pytest

from scripts import supplied_asr_v43_bridge as bridge


@pytest.mark.skipif(os.name != 'nt', reason='Windows open-destination replacement semantics')
def test_worker_progress_replaces_the_snapshot_after_a_reader_releases_it(tmp_path, monkeypatch):
    target = tmp_path / 'job_status.json'
    target.write_bytes(b'{"done":0}')
    with target.open('rb') as reader:
        def release(_seconds):
            assert reader.read() == b'{"done":0}'
            reader.close()

        monkeypatch.setattr(bridge, 'sleep', release)
        digest = bridge.publish_json(target, {'done': 1})
        assert reader.closed
    raw = target.read_bytes()
    assert json.loads(raw) == {'done': 1}
    assert digest == sha256(raw).hexdigest()
    assert list(tmp_path.iterdir()) == [target]


def test_bridge_uses_only_the_retained_input_and_checks_the_bytes(tmp_path):
    root = tmp_path / 'inputs' / 'group'
    root.mkdir(parents=True)
    path = root / 'audio.wav'
    path.write_bytes(b'known test bytes')
    row = {'path': str(path), 'root': str(root), 'relative': path.name,
           'bytes': path.stat().st_size, 'sha256': sha256(path.read_bytes()).hexdigest()}
    bridge.verify_input(row, tmp_path)
    with pytest.raises(ValueError, match='outside'):
        bridge.verify_input({**row, 'relative': '../audio.wav'}, tmp_path)
    path.write_bytes(b'changed fixture!')
    assert path.stat().st_size == row['bytes']
    with pytest.raises(ValueError, match='selected bytes'):
        bridge.verify_input(row, tmp_path)


def test_worker_acknowledges_only_a_verified_stop_marker(tmp_path, monkeypatch):
    def interrupted(job):
        raise InterruptedError('Interrupted')

    monkeypatch.setattr(sys, 'argv', ['worker', '--job-dir', str(tmp_path)])
    monkeypatch.setattr(bridge, 'run', interrupted)
    with pytest.raises(InterruptedError):
        bridge.main()
    (tmp_path / 'stop.flag').touch()
    assert bridge.main() == 130
    (tmp_path / 'stop.flag').write_bytes(b'invalid control')
    with pytest.raises(ValueError, match='must be empty'):
        bridge.main()


def test_bridge_accepts_empty_recognition_but_rejects_inconsistent_requested_exports(tmp_path):
    target = tmp_path / 'results' / 'input-0001'
    target.mkdir(parents=True)
    meta_path, base = tmp_path / 'cache.json', target / 'sample'
    item = {'path': str(tmp_path / 'source.wav'), 'relative': 'source.wav', 'group': target.name}
    settings = {'language': 'uk', 'output_mode': 'separate', 'include_headers': False,
                'output_txt': True, 'output_json': True, 'output_srt': False, 'output_vtt': False}
    meta = {'source': item['path'], 'relative': item['relative'], 'group': item['group'],
            'settings': settings, 'selected_language': 'uk', 'detected_language': 'uk',
            'v43_attempt': 'original', 'v43_attempt_no': 1, 'text': '', 'segments': [], 'duration': 2}
    worker = SimpleNamespace(meta_path=lambda _: meta_path, output_base=lambda _: base, results_dir=target.parent)
    supplied = {'normalize_text': str.strip}
    raw = json.dumps(meta)
    meta_path.write_text(raw, encoding='utf-8')
    base.with_suffix('.json').write_text(raw, encoding='utf-8')
    outputs = bridge.selected_outputs(worker, supplied, [item], settings, {target.name: [0]}, tmp_path)
    assert outputs == {
        base.with_suffix('.txt'): ([0], sha256(b'').hexdigest()),
        base.with_suffix('.json'): ([0], sha256(raw.encode('utf-8')).hexdigest()),
    }
    assert base.with_suffix('.txt').read_bytes() == b''
    base.with_suffix('.json').write_text('{}', encoding='utf-8')
    with pytest.raises(ValueError, match='JSON export'):
        bridge.selected_outputs(worker, supplied, [item], settings, {target.name: [0]}, tmp_path)


@pytest.mark.parametrize('start,end', [(0.1, float('nan')), (-1, 0.2), (0.1, 7)])
def test_bridge_rejects_invalid_segment_times(start, end):
    data = {'detected_language': 'uk', 'duration': 2,
            'segments': [{'start': start, 'end': end, 'text': 'Тест.'}]}
    with pytest.raises(ValueError, match='timing'):
        bridge.verified_segments(data, {'language': 'uk'})


@pytest.mark.parametrize('text', [
    'WEBVTT\n\n',
    'WEBVTT\n\n00:00:00.000 --> 00:00:00.001\nПривіт world\n',
    'WEBVTT\n\ncue-1\n00:00.000 --> 00:00.001 align:start\nHello\n',
    'WEBVTT\n\n00:00:00.000 --> 00:00:01.000\n00:00:00.000 --> 00:00:00.000\n',
    'WEBVTT\n\n00:59:59.999 --> 01:00:00.000\nHi\n',
    'WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nOne\n\n00:00:00.500 --> 00:00:02.000\nTwo\n',
])
def test_supplied_vtt_accepts_positive_serialized_cues(text):
    bridge.verify_vtt_cue_durations(text, lambda: None)


@pytest.mark.parametrize('start,end', [
    ('00:00:00.000', '00:00:00.000'),
    ('00:00:01.000', '00:00:00.999'),
    ('00:59.999', '00:00:59.999'),
])
@pytest.mark.parametrize('prefix', ['', '00:00.000 --> 00:00.001\nFirst\n\n'])
def test_supplied_vtt_rejects_nonpositive_serialized_cues(start, end, prefix):
    text = f'WEBVTT\n\n{prefix}{start} --> {end}\nПривіт\n'
    with pytest.raises(ValueError, match='nonpositive serialized duration'):
        bridge.verify_vtt_cue_durations(text, lambda: None)


def test_supplied_vtt_checks_cancellation_while_reading_cues():
    calls = 0

    def check_active():
        nonlocal calls
        calls += 1
        if calls == 3:
            raise InterruptedError('cancelled')

    text = 'WEBVTT\n\n' + '00:00.000 --> 00:01.000\nWord\n\n' * 100
    with pytest.raises(InterruptedError, match='cancelled'):
        bridge.verify_vtt_cue_durations(text, check_active)
    assert calls == 3


@pytest.mark.parametrize('start,end,vtt,valid', [
    (0.0, 0.0, '00:00:00.000 --> 00:00:00.000', False),
    (0.0001, 0.0002, '00:00:00.000 --> 00:00:00.000', False),
    (0.0, 0.001, '00:00:00.000 --> 00:00:00.001', True),
])
def test_supplied_vtt_independent_gate_before_receipt(tmp_path, start, end, vtt, valid):
    target = tmp_path / 'results' / 'input-0001'
    target.mkdir(parents=True)
    meta_path, base = tmp_path / 'cache.json', target / 'sample'
    item = {'path': str(tmp_path / 'source.wav'), 'relative': 'source.wav', 'group': target.name}
    settings = {'language': 'uk', 'output_mode': 'separate', 'include_headers': False,
                'output_txt': False, 'output_json': True, 'output_srt': False, 'output_vtt': True}
    meta = {'source': item['path'], 'relative': item['relative'], 'group': item['group'],
            'settings': settings, 'selected_language': 'uk', 'detected_language': 'uk',
            'v43_attempt': 'original', 'v43_attempt_no': 1, 'text': 'Тест.',
            'segments': [{'start': start, 'end': end, 'text': 'Тест.'}], 'duration': 2}
    worker = SimpleNamespace(meta_path=lambda _: meta_path, output_base=lambda _: base, results_dir=target.parent)
    rendered = f'WEBVTT\n\n{vtt}\nТест.\n'
    supplied = {'normalize_text': str.strip, 'segments_to_vtt': lambda _: rendered}
    raw = json.dumps(meta).encode('utf-8')
    meta_path.write_bytes(raw)
    base.with_suffix('.json').write_bytes(raw)
    vtt_path = base.with_suffix('.vtt')
    vtt_path.write_bytes(rendered.encode('utf-8'))
    if valid:
        outputs = bridge.selected_outputs(worker, supplied, [item], settings, {target.name: [0]}, tmp_path)
        assert outputs[vtt_path] == ([0], sha256(vtt_path.read_bytes()).hexdigest())
    else:
        with pytest.raises(ValueError, match='nonpositive serialized duration'):
            bridge.selected_outputs(worker, supplied, [item], settings, {target.name: [0]}, tmp_path)
    assert meta_path.read_bytes() == raw
    assert vtt_path.read_bytes() == rendered.encode('utf-8')
    # The same retained timing metadata remains admissible without VTT.
    settings['output_vtt'] = False
    raw = json.dumps(meta).encode('utf-8')
    meta_path.write_bytes(raw)
    base.with_suffix('.json').write_bytes(raw)
    assert bridge.selected_outputs(worker, supplied, [item], settings, {target.name: [0]}, tmp_path) == {
        base.with_suffix('.json'): ([0], sha256(raw).hexdigest()),
    }


@pytest.mark.parametrize('text', [
    '', '\n',
    '1\n00:00:00,000 --> 00:00:00,001\nПривіт world\n',
    '1\n00:00:00,000 --> 00:00:01,000\n00:00:00,000 --> 00:00:00,000\n',
    '1\n99:59:59,999 --> 100:00:00,000\nHi\n',
    '1\n00:00:00,000 --> 00:00:01,000\nOne\n\n2\n00:00:00,500 --> 00:00:02,000\nTwo\n',
])
def test_supplied_srt_accepts_positive_serialized_cues(text):
    bridge.verify_srt_cue_durations(text, lambda: None)


@pytest.mark.parametrize('text', [
    '1\n00:00:00,000 --> 00:00:00,000\nПривіт\n',
    '1\n00:00:01,000 --> 00:00:00,999\nHi\n',
    '1\n00:00:00,000 --> 00:00:00,001\nOne\n\n2\n00:00:02,000 --> 00:00:02,000\nTwo\n',
    '1\n', '1\n\n', '1\nnot a time\n',
    '1\n00:00:60,000 --> 00:01:01,000\nInvalid\n',
    '00:00:00,000 --> 00:00:00,001\nMissing index\n',
])
def test_supplied_srt_rejects_bad_serialized_cues(text):
    with pytest.raises(ValueError, match='SubRip'):
        bridge.verify_srt_cue_durations(text, lambda: None)


def test_supplied_srt_checks_cancellation_while_reading_cues():
    calls = 0

    def check_active():
        nonlocal calls
        calls += 1
        if calls == 3:
            raise InterruptedError('cancelled')

    text = '1\n00:00:00,000 --> 00:00:01,000\nWord\n\n' * 100
    with pytest.raises(InterruptedError, match='cancelled'):
        bridge.verify_srt_cue_durations(text, check_active)
    assert calls == 3


@pytest.mark.parametrize('start,end,srt,valid', [
    (0.0, 0.0, '00:00:00,000 --> 00:00:00,000', False),
    (0.0001, 0.0002, '00:00:00,000 --> 00:00:00,000', False),
    (0.0, 0.001, '00:00:00,000 --> 00:00:00,001', True),
])
@pytest.mark.parametrize('newline', ['\n', '\r\n'])
def test_supplied_srt_independent_gate_before_receipt(tmp_path, start, end, srt, valid, newline):
    target = tmp_path / 'results' / 'input-0001'
    target.mkdir(parents=True)
    meta_path, base = tmp_path / 'cache.json', target / 'sample'
    item = {'path': str(tmp_path / 'source.wav'), 'relative': 'source.wav', 'group': target.name}
    settings = {'language': 'uk', 'output_mode': 'separate', 'include_headers': False,
                'output_txt': False, 'output_json': True, 'output_srt': True, 'output_vtt': False}
    meta = {'source': item['path'], 'relative': item['relative'], 'group': item['group'],
            'settings': settings, 'selected_language': 'uk', 'detected_language': 'uk',
            'v43_attempt': 'original', 'v43_attempt_no': 1, 'text': 'Тест.',
            'segments': [{'start': start, 'end': end, 'text': 'Тест.'}], 'duration': 2}
    worker = SimpleNamespace(meta_path=lambda _: meta_path, output_base=lambda _: base, results_dir=target.parent)
    rendered = f'1\n{srt}\nТест.\n'
    supplied = {'normalize_text': str.strip, 'segments_to_srt': lambda _: rendered}
    raw = json.dumps(meta).encode('utf-8')
    meta_path.write_bytes(raw)
    base.with_suffix('.json').write_bytes(raw)
    srt_path = base.with_suffix('.srt')
    srt_path.write_bytes(rendered.replace('\n', newline).encode('utf-8'))
    if valid:
        outputs = bridge.selected_outputs(worker, supplied, [item], settings, {target.name: [0]}, tmp_path)
        assert outputs[srt_path] == ([0], sha256(srt_path.read_bytes()).hexdigest())
    else:
        with pytest.raises(ValueError, match='nonpositive serialized duration'):
            bridge.selected_outputs(worker, supplied, [item], settings, {target.name: [0]}, tmp_path)
    assert meta_path.read_bytes() == raw
    assert srt_path.read_bytes() == rendered.replace('\n', newline).encode('utf-8')
    # The same retained timing metadata remains admissible without SRT.
    settings['output_srt'] = False
    raw = json.dumps(meta).encode('utf-8')
    meta_path.write_bytes(raw)
    base.with_suffix('.json').write_bytes(raw)
    assert bridge.selected_outputs(worker, supplied, [item], settings, {target.name: [0]}, tmp_path) == {
        base.with_suffix('.json'): ([0], sha256(raw).hexdigest()),
    }


def cue(fmt, number, start, end, text):
    def stamp(ms):
        h, rem = divmod(ms, 3600000)
        m, rem = divmod(rem, 60000)
        s, frac = divmod(rem, 1000)
        sep = ',' if fmt == 'srt' else '.'
        return f'{h:02d}:{m:02d}:{s:02d}{sep}{frac:03d}'
    return f'{number}\n{stamp(start)} --> {stamp(end)}\n{text}\n\n'


def render(fmt, rows):
    return ('WEBVTT\n\n' if fmt == 'vtt' else '') + ''.join(
        cue(fmt, n, *row) for n, row in enumerate(rows, 1))


@pytest.mark.parametrize('fmt', ['srt', 'vtt'])
@pytest.mark.parametrize('case', ['shift-start', 'shift-end', 'missing', 'extra', 'blank', 'ok', 'one-ms', 'silence', 'blank-segment', 'multiline'])
def test_visible_cue_binding(tmp_path, fmt, case):
    root = tmp_path / 'results'
    root.mkdir()
    base, meta_path = root / 'sample', tmp_path / 'cache.json'
    item = {'path': str(tmp_path / 'source.wav'), 'relative': 'source.wav', 'group': 'input-0001'}
    settings = {'language': 'auto', 'output_mode': 'separate', 'include_headers': False,
                'output_txt': False, 'output_json': True, 'output_srt': fmt == 'srt', 'output_vtt': fmt == 'vtt'}
    segments = [{'start': .1, 'end': .8, 'text': 'Привіт'}, {'start': .5, 'end': 1.2, 'text': 'world'}]
    rows = [(100, 800, 'Привіт'), (500, 1200, 'world')]
    error = None
    if case == 'shift-start':
        rows[0] = (102, 800, 'Привіт')
        error = 'checked segment timing'
    elif case == 'shift-end':
        rows[1] = (500, 1198, 'world')
        error = 'checked segment timing'
    elif case == 'missing':
        rows.pop()
        error = 'missing a visible cue'
    elif case == 'extra':
        rows.append((1300, 1500, 'extra'))
        error = 'extra visible cue'
    elif case == 'blank':
        rows[1] = (500, 1200, '  ')
        error = 'missing a visible cue'
    elif case == 'one-ms':
        rows[0] = (101, 799, 'Привіт')
    elif case == 'silence':
        segments = []
        rows = []
    elif case == 'blank-segment':
        segments.insert(1, {'start': .3, 'end': .4, 'text': ' '})
        rows.insert(1, (300, 400, ' '))
    elif case == 'multiline':
        segments[0]['text'] = 'Привіт друже'
        rows[0] = (100, 800, 'Привіт\nдруже')
    meta = {'source': item['path'], 'relative': item['relative'], 'group': item['group'],
            'settings': settings, 'selected_language': 'auto', 'detected_language': 'uk',
            'v43_attempt': 'original', 'v43_attempt_no': 1, 'duration': 2,
            'segments': segments, 'text': ' '.join(s['text'] for s in segments)}
    raw = json.dumps(meta, ensure_ascii=False).encode('utf-8')
    meta_path.write_bytes(raw)
    base.with_suffix('.json').write_bytes(raw)
    path = base.with_suffix('.' + fmt)
    rendered = render(fmt, rows)
    data = rendered.replace('\n', '\r\n').encode('utf-8')
    path.write_bytes(data)
    worker = SimpleNamespace(meta_path=lambda _: meta_path, output_base=lambda _: base, results_dir=root)
    supplied = {'normalize_text': str.strip, 'segments_to_' + fmt: lambda _: rendered}
    def select():
        return bridge.selected_outputs(worker, supplied, [item], settings, {item['group']: [0]}, tmp_path)
    if error:
        with pytest.raises(ValueError, match=error):
            select()
    else:
        assert select()[path] == ([0], sha256(data).hexdigest())
    assert meta_path.read_bytes() == raw
    assert path.read_bytes() == data
    settings['output_' + fmt] = False
    raw = json.dumps(meta, ensure_ascii=False).encode('utf-8')
    meta_path.write_bytes(raw)
    base.with_suffix('.json').write_bytes(raw)
    assert select() == {base.with_suffix('.json'): ([0], sha256(raw).hexdigest())}


@pytest.mark.parametrize('fmt', ['srt', 'vtt'])
@pytest.mark.parametrize('case', ['substitute', 'swap', 'truncate', 'append', 'case', 'punctuation', 'multiline-tail', 'whitespace', 'eof-truncate', 'eof-ok'])
def test_visible_cue_text_binding(tmp_path, fmt, case):
    root = tmp_path / 'results'
    root.mkdir()
    base, meta_path = root / 'sample', tmp_path / 'cache.json'
    item = {'path': str(tmp_path / 'source.wav'), 'relative': 'source.wav', 'group': 'input-0001'}
    settings = {'language': 'auto', 'output_mode': 'separate', 'include_headers': False,
                'output_txt': False, 'output_json': True, 'output_srt': fmt == 'srt', 'output_vtt': fmt == 'vtt'}
    segments = [{'start': .1, 'end': .8, 'text': 'Привіт'}, {'start': .5, 'end': 1.2, 'text': 'world'}]
    rows = [(100, 800, 'Привіт'), (500, 1200, 'world')]
    error = None
    if case == 'substitute':
        rows[0] = (100, 800, 'Бувай')
    elif case == 'swap':
        rows = [(100, 800, 'world'), (500, 1200, 'Привіт')]
    elif case == 'truncate':
        segments[0]['text'] = 'Привіт друже'
    elif case == 'append':
        rows[1] = (500, 1200, 'world again')
    elif case == 'case':
        rows[1] = (500, 1200, 'World')
    elif case == 'punctuation':
        rows[1] = (500, 1200, 'world!')
    elif case == 'multiline-tail':
        rows[0] = (100, 800, 'Привіт\nwrong')
    elif case == 'whitespace':
        segments[0]['text'] = 'Привіт друже'
        rows[0] = (100, 800, '  Привіт\nдруже  ')
    elif case == 'eof-truncate':
        segments[1]['text'] = 'world again'
    if case not in ('whitespace', 'eof-ok'):
        error = 'checked segment text'
    meta = {'source': item['path'], 'relative': item['relative'], 'group': item['group'],
            'settings': settings, 'selected_language': 'auto', 'detected_language': 'uk',
            'v43_attempt': 'original', 'v43_attempt_no': 1, 'duration': 2,
            'segments': segments, 'text': ' '.join(s['text'] for s in segments)}
    raw = json.dumps(meta, ensure_ascii=False).encode('utf-8')
    meta_path.write_bytes(raw)
    base.with_suffix('.json').write_bytes(raw)
    path = base.with_suffix('.' + fmt)
    rendered = render(fmt, rows)
    if case.startswith('eof-'):
        rendered = rendered.rstrip('\n')
    data = rendered.replace('\n', '\r\n').encode('utf-8')
    path.write_bytes(data)
    worker = SimpleNamespace(meta_path=lambda _: meta_path, output_base=lambda _: base, results_dir=root)
    supplied = {'normalize_text': str.strip, 'segments_to_' + fmt: lambda _: rendered}
    def select():
        return bridge.selected_outputs(worker, supplied, [item], settings, {item['group']: [0]}, tmp_path)
    if error:
        with pytest.raises(ValueError, match=error):
            select()
    else:
        assert select()[path] == ([0], sha256(data).hexdigest())
    assert meta_path.read_bytes() == raw
    assert path.read_bytes() == data
    settings['output_' + fmt] = False
    raw = json.dumps(meta, ensure_ascii=False).encode('utf-8')
    meta_path.write_bytes(raw)
    base.with_suffix('.json').write_bytes(raw)
    assert select() == {base.with_suffix('.json'): ([0], sha256(raw).hexdigest())}
