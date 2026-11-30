"""Synthetic byte-identity checks, not ASR inference."""
from hashlib import sha256
import json
import sys
from types import ModuleType, SimpleNamespace

import pytest

from scripts import supplied_asr_v43_bridge as bridge


@pytest.mark.parametrize('mode,headers,format', [
    ('separate', False, 'txt'), ('separate', False, 'srt'),
    ('separate', False, 'vtt'), ('separate', False, 'json'),
    ('one_per_folder', False, 'txt'), ('one_per_folder', True, 'txt'),
    ('one_whole_job', False, 'txt'), ('one_whole_job', True, 'txt'),
])
def test_verified_output_identity_survives_only_unchanged_bytes(tmp_path, mode, headers, format):
    results = tmp_path / 'results'
    base = results / 'input-0001' / 'sample'
    base.parent.mkdir(parents=True)
    item = {'path': str(tmp_path / 'source.wav'), 'relative': 'source.wav', 'group': 'input-0001'}
    settings = {'language': 'auto', 'output_mode': mode, 'include_headers': headers,
                **{'output_' + f: f == format for f in bridge.FORMATS}}
    meta = {'source': item['path'], 'relative': item['relative'], 'group': item['group'],
            'settings': settings, 'selected_language': 'auto', 'detected_language': 'uk',
            'v43_attempt': 'original', 'v43_attempt_no': 1, 'text': 'Привіт world',
            'segments': [{'start': 0.0, 'end': 1.0, 'text': 'Привіт world'}], 'duration': 2}
    meta_path = tmp_path / 'meta.json'
    meta_path.write_text(json.dumps(meta), encoding='utf-8')
    worker = SimpleNamespace(meta_path=lambda _: meta_path, output_base=lambda _: base, results_dir=results)
    srt = '1\n00:00:00,000 --> 00:00:01,000\nПривіт world\n'
    vtt = 'WEBVTT\n\n00:00:00.000 --> 00:00:01.000\nПривіт world\n'
    supplied = {'normalize_text': str.strip, 'segments_to_srt': lambda _: srt,
                'segments_to_vtt': lambda _: vtt}
    target = base.with_suffix('.' + format)
    if format == 'txt' and mode != 'separate':
        target = results / ('ALL_TRANSCRIPTS.txt' if mode == 'one_whole_job' else 'input-0001.txt')
    text = {'txt': 'Привіт world\n', 'srt': srt, 'vtt': vtt, 'json': json.dumps(meta)}[format]
    if headers:
        title = ('input-0001 / ' if mode == 'one_whole_job' else '') + 'source.wav'
        text = '### ' + title + '\n' + text
    raw = text.replace('\n', '\r\n').encode('utf-8')
    target.write_bytes(raw)
    selected = bridge.selected_outputs(worker, supplied, [item], settings, {'input-0001': [0]}, tmp_path)
    assert selected == {target: ([0], sha256(raw).hexdigest())}
    _, digest = selected[target]
    assert bridge.checked_output_bytes(target, digest) == raw
    # Same-length changed bytes would formerly receive a new completion hash.
    target.write_bytes(raw.replace(b'world', b'WORLD'))
    assert target.stat().st_size == len(raw)
    with pytest.raises(ValueError, match='changed after format verification'):
        bridge.checked_output_bytes(target, digest)


def test_verified_worker_executes_retained_bytes_and_preserves_context(tmp_path):
    source = tmp_path / 'supplied_v43.py'
    source.write_text('import sys\nfrom dataclasses import dataclass\n@dataclass\nclass Record:\n    x: int\nresult = (Record(7).x, __name__, __file__, __package__, __spec__, sys.argv[0])\n', encoding='utf-8')
    verified = bridge.bounded_bytes(source, 512 * 1024)
    source.write_text('raise RuntimeError("unverified replacement")\n', encoding='utf-8')
    old_argv = sys.argv[:]
    old_module = sys.modules.get('resonance_private_v43')
    values = bridge.execute_verified_source(source, verified)
    assert values['result'] == (7, 'resonance_private_v43', str(source), '', None, str(source))
    assert sys.argv == old_argv
    assert sys.modules.get('resonance_private_v43') is old_module


@pytest.mark.parametrize('data,exception', [(b'raise RuntimeError("test")', RuntimeError), (b'if', SyntaxError)])
def test_verified_worker_restores_existing_module_on_failure(tmp_path, monkeypatch, data, exception):
    previous = ModuleType('resonance_private_v43')
    monkeypatch.setitem(sys.modules, previous.__name__, previous)
    old_argv = sys.argv[:]
    with pytest.raises(exception):
        bridge.execute_verified_source(tmp_path / 'worker.py', data)
    assert sys.modules[previous.__name__] is previous
    assert sys.argv == old_argv


def test_verified_output_rejects_removed_file(tmp_path):
    source = tmp_path / 'output.txt'
    source.write_bytes(b'valid')
    digest = sha256(source.read_bytes()).hexdigest()
    source.unlink()
    with pytest.raises(FileNotFoundError):
        bridge.checked_output_bytes(source, digest)
