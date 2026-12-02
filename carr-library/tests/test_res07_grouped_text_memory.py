"""Synthetic grouped-text verification, no private worker or real inference."""
from hashlib import sha256
from itertools import product
from pathlib import Path
import importlib.util
import json
import weakref

import pytest

spec = importlib.util.spec_from_file_location(
    'res07_grouped_bridge', Path(__file__).resolve().parents[1] / 'scripts' / 'supplied_asr_v43_bridge.py')
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


CASES = ('', ' ', '\t\n', 'Привіт', 'English', '  a  ', 'b\n\nc', '\u00a0ї\u2003')


def expected(texts, items, headers, whole):
    parts = []
    for text, item in zip(texts, items):
        if not text:
            continue
        if headers:
            title = (item['group'] + ' / ' if whole else '') + item['relative']
            text = '### ' + title + '\n' + text
        parts.append(text)
    return '\n\n'.join(parts).strip() + ('\n' if parts else '')


@pytest.mark.parametrize('texts', list(product(CASES, repeat=2)))
@pytest.mark.parametrize('headers,whole', [(False, False), (False, True), (True, False), (True, True)])
def test_streamed_digest_matches_existing_group_contract(tmp_path, texts, headers, whole):
    items = [dict(group='input-0001', relative='a.wav'),
             dict(group='input-0002', relative='ї.wav')]
    accumulator = bridge._GroupedTextExpectation()
    for text, item in zip(texts, items):
        accumulator.add(text, item, {'include_headers': headers}, whole=whole)
    want = expected(texts, items, headers, whole)
    target = tmp_path / 'group.txt'
    # Windows line endings are explicitly supported by the existing bridge.
    raw = want.replace('\n', '\r\n').encode('utf-8')
    target.write_bytes(raw)
    assert accumulator.verify(target, tmp_path) == sha256(raw).hexdigest()
    target.write_bytes(raw + b'x')
    with pytest.raises(ValueError, match='differs'):
        accumulator.verify(target, tmp_path)


def test_byte_limit_counts_unicode_and_interior_whitespace(tmp_path, monkeypatch):
    monkeypatch.setattr(bridge, 'MAX_RESULT_BYTES', 8)
    item = {'group': 'a', 'relative': 'a.wav'}
    settings = {'include_headers': False}
    accumulator = bridge._GroupedTextExpectation()
    accumulator.add('їїї', item, settings, whole=True)
    target = tmp_path / 'group.txt'
    target.write_bytes('їїї\n'.encode('utf-8'))
    assert accumulator.verify(target, tmp_path) == sha256(target.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match='byte allowance'):
        accumulator.add('x', item, settings, whole=True)


def test_trailing_whitespace_does_not_spuriously_exceed_final_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(bridge, 'MAX_RESULT_BYTES', 8)
    accumulator = bridge._GroupedTextExpectation()
    accumulator.add('a' + ' ' * 128, {}, {'include_headers': False}, whole=True)
    target = tmp_path / 'group.txt'
    target.write_bytes(b'a\n')
    assert accumulator.verify(target, tmp_path) == sha256(b'a\n').hexdigest()
    with pytest.raises(ValueError, match='byte allowance'):
        accumulator.add('b', {}, {'include_headers': False}, whole=True)


def test_cancellation_before_and_after_read(tmp_path, monkeypatch):
    accumulator = bridge._GroupedTextExpectation()
    target = tmp_path / 'group.txt'
    target.write_bytes(b'')
    for cancel_at in (1, 2):
        calls = []
        def stop(job):
            calls.append(job)
            if len(calls) == cancel_at:
                raise InterruptedError('cancelled')
        monkeypatch.setattr(bridge, 'ensure_active', stop)
        with pytest.raises(InterruptedError, match='cancelled'):
            accumulator.verify(target, tmp_path)
        assert len(calls) == cancel_at


@pytest.mark.parametrize('mode', ['separate', 'one_per_folder', 'one_whole_job'])
@pytest.mark.parametrize('headers', [False, True])
@pytest.mark.parametrize('output_txt', [False, True])
def test_selected_outputs_releases_text_and_preserves_input_coverage(tmp_path, mode, headers, output_txt):
    settings = {'language': 'auto', 'output_mode': mode, 'include_headers': headers,
                'output_txt': output_txt, 'output_json': True,
                'output_srt': False, 'output_vtt': False}
    groups = {'input-0001': [0, 3], 'input-0002': [1, 4], 'input-0003': [2, 5]}
    texts = ['Привіт', 'English', '', '  world  ', 'їжак', '']
    items = [dict(path=str(tmp_path / f'{i}.wav'), relative=f'{i}.wav',
                  group=f'input-{i % 3 + 1:04d}') for i in range(len(texts))]

    class Worker:
        results_dir = tmp_path / 'results'

        def meta_path(self, item):
            return tmp_path / (item['relative'] + '.metadata')

        def output_base(self, item):
            return self.results_dir / item['group'] / item['relative']

    worker = Worker()
    expected_paths = {}
    for i, (item, text) in enumerate(zip(items, texts)):
        metadata = dict(source=item['path'], relative=item['relative'], group=item['group'],
                        settings=settings, selected_language='auto', detected_language='uk',
                        v43_attempt='original', v43_attempt_no=1, text=text,
                        duration=1, segments=[dict(start=0, end=1, text=text)] if text else [])
        raw = json.dumps(metadata, ensure_ascii=False).encode('utf-8')
        worker.meta_path(item).write_bytes(raw)
        base = worker.output_base(item)
        base.parent.mkdir(parents=True, exist_ok=True)
        base.with_suffix('.json').write_bytes(raw)
        expected_paths[base.with_suffix('.json')] = [i]
        if output_txt and mode == 'separate':
            target = base.with_suffix('.txt')
            if text.strip():
                target.write_bytes((text.strip() + '\n').encode('utf-8'))
            expected_paths[target] = [i]
    if output_txt and mode != 'separate':
        for name, indices in (groups.items() if mode == 'one_per_folder' else
                              [('ALL_TRANSCRIPTS', list(range(len(items))))]):
            target = worker.results_dir / (name + '.txt')
            target.write_bytes(expected([texts[i].strip() for i in indices],
                                        [items[i] for i in indices], headers,
                                        mode == 'one_whole_job').encode('utf-8'))
            expected_paths[target] = indices

    class TrackedText(str):
        pass

    refs = []

    def normalize(text):
        # The previous iteration may still have its local variable alive,
        # but earlier per-input strings must not accumulate in a batch list.
        assert sum(ref() is not None for ref in refs) <= 1
        value = TrackedText(text.strip())
        refs.append(weakref.ref(value))
        return value

    selected = bridge.selected_outputs(worker, {'normalize_text': normalize}, items, settings, groups, tmp_path)
    assert set(selected) == set(expected_paths)
    for path, indices in expected_paths.items():
        actual = selected[path]
        # The assembled bridge also pins the verified bytes for publication.
        if isinstance(actual, tuple):
            assert actual == (indices, sha256(path.read_bytes()).hexdigest())
        else:
            assert actual == indices
    assert all(ref() is None for ref in refs)


def test_actual_stop_marker_rejects_group_verification(tmp_path):
    accumulator = bridge._GroupedTextExpectation()
    target = tmp_path / 'group.txt'
    target.write_bytes(b'')
    (tmp_path / 'stop.flag').touch()
    with pytest.raises(InterruptedError, match='stopped'):
        accumulator.verify(target, tmp_path)
