"""Synthetic worker metadata admission, not recognition or diarization."""
import copy
import json
from types import SimpleNamespace

import pytest
from scripts import supplied_asr_v43_bridge as bridge


@pytest.fixture
def job(tmp_path):
    results = tmp_path / 'results'
    base = results / 'input-0001' / 'зразок'
    base.parent.mkdir(parents=True)
    item = {'path': str(tmp_path / 'зразок.wav'), 'relative': 'зразок.wav', 'group': 'input-0001'}
    settings = {'language': 'auto', 'output_mode': 'separate', 'include_headers': False,
                'beam_size': 5, **{'output_' + f: f == 'json' for f in bridge.FORMATS}}
    meta = {'source': item['path'], 'relative': item['relative'], 'group': item['group'],
            'settings': copy.deepcopy(settings), 'selected_language': 'auto', 'detected_language': 'uk',
            'v43_attempt': 'original', 'v43_attempt_no': 1, 'text': 'Привіт world', 'duration': 2,
            'segments': [{'start': 0.0, 'end': 1.0, 'text': 'Привіт world'}]}
    path, target = tmp_path / 'meta.json', base.with_suffix('.json')
    worker = SimpleNamespace(meta_path=lambda _: path, output_base=lambda _: base, results_dir=results)
    supplied = {'normalize_text': str.strip}

    def run(raw=None, output=None):
        data = json.dumps(meta, ensure_ascii=True).encode('utf-8') if raw is None else raw
        path.write_bytes(data)
        target.write_bytes(data if output is None else output)
        return bridge.selected_outputs(worker, supplied, [item], settings, {'input-0001': [0]}, tmp_path)

    return SimpleNamespace(meta=meta, run=run, path=path, target=target, root=tmp_path)


@pytest.mark.parametrize('which', ['metadata', 'export'])
@pytest.mark.parametrize('kind', ['duplicate', 'nested_duplicate', 'utf16', 'utf32', 'bom', 'nan', 'infinity', 'surrogate'])
def test_ambiguous_worker_json_is_rejected(job, which, kind):
    good = json.dumps(job.meta, ensure_ascii=True)
    bad = {
        'duplicate': good.replace('"duration": 2', '"duration": 9, "duration": 2'),
        'nested_duplicate': good.replace('"beam_size": 5', '"beam_size": 6, "beam_size": 5'),
        'nan': good[:-1] + ', "unused": NaN}',
        'infinity': good[:-1] + ', "unused": 1e999}',
        'surrogate': good[:-1] + ', "unused": "\\ud800"}',
    }.get(kind, good)
    raw = bad.encode({'utf16': 'utf-16', 'utf32': 'utf-32', 'bom': 'utf-8-sig'}.get(kind, 'utf-8'))
    # Use the same parsed value on both sides for unknown fields so that this
    # tests admission rather than a mismatch between two unrelated objects.
    if kind in ('nan', 'infinity', 'surrogate'):
        job.meta.update(json.loads(bad))
    with pytest.raises(ValueError):
        if which == 'metadata':
            job.run(raw=raw)
        else:
            job.run(output=raw)


@pytest.mark.parametrize('field,value', [('v43_attempt_no', True), ('v43_attempt_no', 1.0),
                                        ('beam_size', 5.0), ('include_headers', 0), ('output_json', 1)])
def test_numeric_aliases_do_not_match_worker_settings(job, field, value):
    if field == 'v43_attempt_no':
        job.meta[field] = value
    else:
        job.meta['settings'][field] = value
    with pytest.raises(ValueError):
        job.run()


@pytest.mark.parametrize('field,value', [('v43_attempt_no', True), ('duration', 2.0)])
def test_export_does_not_change_json_types(job, field, value):
    altered = {**job.meta, field: value}
    with pytest.raises(ValueError, match='JSON export'):
        job.run(output=json.dumps(altered).encode('utf-8'))


@pytest.mark.parametrize('field', ['duration', 'start', 'end'])
def test_unrepresentably_large_integer_is_a_validation_error(job, field):
    target = job.meta if field == 'duration' else job.meta['segments'][0]
    target[field] = 10 ** 400
    with pytest.raises(ValueError):
        job.run()


@pytest.mark.parametrize('bad', [None, {}, 'bad'])
def test_non_array_segment_list_is_rejected(bad):
    with pytest.raises(ValueError):
        bridge.verified_segments({'detected_language': 'uk', 'duration': 2, 'segments': bad},
                                 {'language': 'auto'})


def test_stop_arrives_during_large_segment_review(job, monkeypatch):
    job.meta['segments'] *= 200
    checks = []
    original = bridge.ensure_active

    def check(root):
        checks.append(root)
        if len(checks) == 4:
            (root / 'stop.flag').touch()
        original(root)

    monkeypatch.setattr(bridge, 'ensure_active', check)
    with pytest.raises(InterruptedError):
        job.run()
    assert len(checks) == 4
    assert (job.root / 'stop.flag').is_file()


@pytest.mark.parametrize('language,text', [('uk', 'Їжак і п’ять'), ('en', 'English 123'), ('uk', 'Привіт world')])
def test_valid_unicode_and_json_whitespace(job, language, text):
    job.meta.update(detected_language=language, text=text)
    job.meta['segments'][0]['text'] = text
    expected = json.dumps(job.meta, ensure_ascii=False, indent=2).encode('utf-8')
    assert job.target in job.run(output=expected)
    assert job.target.read_bytes() == expected


def test_empty_recognition_is_valid(job):
    job.meta.update(text='', segments=[])
    assert job.target in job.run()
