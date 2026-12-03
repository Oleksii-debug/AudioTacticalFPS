"""Contract tests for the diagnostic-only beam override; no model downloads."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

_spec = importlib.util.spec_from_file_location(
    'reviewed_decoding_comparison', Path(__file__).with_name('res09_decoding_compare.py'))
comparison = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(comparison)


class Model:
    def __init__(self, error=None):
        self.calls = []
        self.error = error
        self.result = [SimpleNamespace(hypotheses=[['literal-model-output', '</s>']])]

    def translate_batch(self, sources, **options):
        self.calls.append((sources, options))
        if self.error is not None:
            raise self.error
        return self.result


def contract():
    return dict(beam_size=2, max_input_length=0, max_decoding_length=64, return_end_token=True)


@pytest.mark.parametrize('beam', [2, 4])
def test_override_preserves_input_output_identity_and_every_other_option(tmp_path, beam):
    native = Model()
    wrapper = comparison.BeamAdapter(native, beam, tmp_path / 'trace.jsonl')
    tokens = [['<2uk>', 'word', '</s>']]
    options = contract()
    result = wrapper.translate_batch(tokens, **options)
    assert result is native.result
    assert native.calls[0][0] is tokens
    assert native.calls[0][1] == dict(options, beam_size=beam)
    assert options == contract()
    rows = comparison.trace(tmp_path / 'trace.jsonl')
    assert [row['event'] for row in rows] == ['start', 'returned']
    assert rows[0]['requested'] == options
    assert rows[0]['effective'] == dict(options, beam_size=beam)
    assert rows[0]['source_tokens_sha256'] == comparison.digest(comparison.encoded(tokens[0]))


@pytest.mark.parametrize('change', [
    {'beam_size': 1}, {'max_input_length': 256}, {'return_end_token': False},
    {'max_decoding_length': 65}, {'sampling_topk': 4},
])
def test_other_generation_change_is_rejected_before_native_inference(tmp_path, change):
    native = Model()
    wrapper = comparison.BeamAdapter(native, 4, tmp_path / 'trace.jsonl')
    with pytest.raises(RuntimeError, match='option besides beam_size'):
        wrapper.translate_batch([['<2uk>', 'word', '</s>']], **(contract() | change))
    assert native.calls == []
    assert not (tmp_path / 'trace.jsonl').exists()


@pytest.mark.parametrize('beam', [1, 3, 8, True, '4'])
def test_no_undeclared_variants(tmp_path, beam):
    with pytest.raises(RuntimeError, match='Undeclared beam'):
        comparison.BeamAdapter(Model(), beam, tmp_path / 'trace.jsonl')


@pytest.mark.parametrize('length', [3, 64, 256])
def test_current_dynamic_output_budget_is_preserved(tmp_path, length):
    native = Model()
    wrapper = comparison.BeamAdapter(native, 4, tmp_path / 'trace.jsonl')
    options = contract() | {'max_decoding_length': min(768, max(64, 3 * length))}
    wrapper.translate_batch([['token'] * length], **options)
    assert native.calls[0][1]['max_decoding_length'] == options['max_decoding_length']
    assert native.calls[0][1]['max_input_length'] == 0
    assert native.calls[0][1]['return_end_token'] is True


def test_native_failure_is_preserved_without_retry_or_reference_substitution(tmp_path):
    error = RuntimeError('native failure')
    native = Model(error)
    wrapper = comparison.BeamAdapter(native, 4, tmp_path / 'trace.jsonl')
    with pytest.raises(RuntimeError) as observed:
        wrapper.translate_batch([['<2uk>', 'word', '</s>']], **contract())
    assert observed.value is error
    assert len(native.calls) == 1
    assert [row['event'] for row in comparison.trace(tmp_path / 'trace.jsonl')] == ['start', 'error']


def test_ui_selection_keeps_existing_exact_values_and_predeclared_order(tmp_path):
    for number, (relative, variable) in enumerate(comparison.LABELS):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        pairs = {
            'Short.': 'Короткий підпис.',
            'This template requires an existing field named {name}.': 'Цей шаблон має поле {name}.',
            ' This leading-space sentence must remain excluded.': 'Це речення починається з пропуску.',
        }
        eligible = []
        for index in range(6):
            en = 'Existing source sentence number %d in file %d is unchanged.' % (index, number)
            uk = 'Наявне речення номер %d у файлі %d залишається без змін.' % (index, number)
            pairs[en] = uk
            eligible.append((en, uk))
        path.write_text(variable + ' = ' + repr(pairs) + '\n', encoding='utf-8')
    result = comparison.ui_controls(tmp_path)
    assert len(result) == 8
    assert [row['id'] for row in result] == ['UI%02d' % number for number in range(1, 9)]
    for row in result:
        source = comparison.literal(tmp_path / row['path'], dict(comparison.LABELS)[row['path']])
        assert source[row['en']] == row['uk']
        assert row['en_sha256'] == comparison.digest(row['en'].encode())
        assert row['uk_sha256'] == comparison.digest(row['uk'].encode())
    assert ['number %d' % index in result[index]['en'] for index in range(4)] == [True] * 4
    assert ['number %d' % index in result[index + 4]['en'] for index in range(4)] == [True] * 4


def test_http_helper_uses_stdlib_client_and_preserves_explicit_wire_payload(monkeypatch):
    observed = {}
    class Connection:
        def __init__(self, host, port, *, timeout):
            observed['connection'] = (host, port, timeout)
        def request(self, method, path, body, headers):
            observed['request'] = (method, path, body, headers)
        def getresponse(self):
            return SimpleNamespace(status=200, read=lambda limit: b'{"translatedText":"literal output"}')
        def close(self):
            observed['closed'] = True
    monkeypatch.setattr(comparison.http_client, 'HTTPConnection', Connection)
    payload = dict(q='Unchanged public source.', source='en', target='uk', format='text')
    value, raw = comparison.http('POST', payload)
    assert observed['connection'] == ('127.0.0.1', comparison.PORT, 600)
    method, path, body, headers = observed['request']
    assert (method, path) == ('POST', '/translate')
    assert json.loads(body) == payload
    assert headers == {'Content-Type': 'application/json'}
    assert value == {'translatedText': 'literal output'}
    assert raw == b'{"translatedText":"literal output"}'
    assert observed['closed'] is True
