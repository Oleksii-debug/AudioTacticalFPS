from types import SimpleNamespace
import json
import pytest
from res09_madlad_diagnostic import infer, request, EOS
import res09_madlad_diagnostic as diagnostic


class Tokenizer:
    def unk_id(self): return 0
    def piece_to_id(self, token): return 0 if token == 'unknown' else 1
    def encode(self, text, *, out_type):
        return text.split()
    def decode(self, tokens): return ' '.join(tokens)


class Model:
    def __init__(self, output=None):
        self.output = ['translated', EOS] if output is None else output
        self.calls = []
    def translate_batch(self, tokens, **kwargs):
        self.calls.append((tokens, kwargs))
        return [SimpleNamespace(hypotheses=[self.output])]


def wire(**overrides):
    return json.dumps(dict(q='test', source='en', target='uk', format='text') | overrides).encode()


@pytest.mark.parametrize('overrides', [dict(source='auto'),dict(target='en'),dict(target='zz'),dict(format='html'),dict(q=''),dict(q=' '*10),dict(q='x'*4501),dict(q=42),dict(q='\x00'),dict(q='\ud800'),dict(extra=True),dict(target=[]),dict(source=False)])
def test_invalid_requests(overrides):
    with pytest.raises((ValueError, UnicodeError)):
        request(wire(**overrides))


@pytest.mark.parametrize('raw', [b'{}', b'null', b'{"q":1,"q":2}', b'NaN', b'\xff', b'x'*65537])
def test_invalid_wire(raw):
    with pytest.raises((ValueError, UnicodeError)):
        request(raw)


@pytest.mark.parametrize('source,target', [('en','uk'),('uk','en')])
def test_no_truncation_and_target_prefix(source,target):
    q='name 17'
    assert request(wire(source=source,target=target,q=q)) == (q,source,target)
    model=Model()
    assert infer(Tokenizer(), model, q, source, target) == ('translated',4,1)
    tokens, kwargs=model.calls[0]
    assert tokens == [['<2'+target+'>','name','17',EOS]]
    assert kwargs['max_input_length']==0 and kwargs['return_end_token'] is True


@pytest.mark.parametrize('output', [[], ['x'], [EOS], [EOS,'x',EOS], ['\x00',EOS]])
def test_no_incomplete_receipt(output):
    with pytest.raises(RuntimeError):
        infer(Tokenizer(),Model(output),'name','en','uk')


@pytest.mark.parametrize('text', ['<2uk> name','<2en> name','<2de> name','x <2zh> y','x </s> y','a '*4096])
def test_reject_invalid_source_tokens(text):
    model=Model()
    with pytest.raises(ValueError):
        infer(Tokenizer(),model,text,'en','uk')
    assert not model.calls


def test_output_at_token_cap_is_not_accepted():
    with pytest.raises(RuntimeError, match='output boundary'):
        infer(Tokenizer(), Model(['x']*64 + [EOS]), 'name', 'en', 'uk')


class EchoModel(Model):
    def translate_batch(self, tokens, **kwargs):
        self.calls.append((tokens, kwargs))
        return [SimpleNamespace(hypotheses=[tokens[0][1:]])]


class CharacterTokenizer(Tokenizer):
    def encode(self, text, *, out_type):
        marker, original = text.split(' ', 1)
        return [marker] + list(original)

    def decode(self, tokens):
        return ''.join(tokens)


def long_source():
    return ('One source sentence has 17 words. Another keeps the order. ' * 100)[:4500]


def test_complete_wire_request_is_segmented_without_dropping_or_reordering():
    q = long_source()
    assert len(q) == 4500
    assert request(wire(q=q)) == (q, 'en', 'uk')
    model = EchoModel()
    output, _, _ = infer(Tokenizer(), model, q, 'en', 'uk')
    assert output == q
    assert len(model.calls) > 1
    assert [token for batch, _ in model.calls for token in batch[0][1:-1]] == q.split()
    assert all(len(batch[0]) <= diagnostic.MAX_SEGMENT_TOKENS for batch, _ in model.calls)
    assert all(options['max_input_length'] == 0 and options['return_end_token']
               for _, options in model.calls)


def test_dense_unicode_spans_keep_every_character_and_respect_native_token_budget():
    q = ('А\u0301бвгґдеєжзиіїйклмнопрстуфхцчшщьюя' * 100)[:3000]
    sp, model = CharacterTokenizer(), EchoModel()
    output, _, _ = infer(sp, model, q, 'uk', 'en')
    assert output == q
    assert len(model.calls) > 1
    assert ''.join(token for batch, _ in model.calls for token in batch[0][1:-1]) == q
    assert all(len(batch[0]) <= diagnostic.MAX_SEGMENT_TOKENS for batch, _ in model.calls)


@pytest.mark.parametrize('fault', ['drop', 'reorder', 'duplicate', 'drop-whitespace', 'drop-token'])
def test_all_source_spans_are_preflighted_before_native_work(monkeypatch, fault):
    q = 'One complete sentence. \n\t' * 40
    sp, model = Tokenizer(), Model()
    spans = list(diagnostic.source_spans(sp, q, '<2uk>'))
    if fault == 'drop':
        spans.pop(0)
    elif fault == 'reorder':
        spans[0], spans[1] = spans[1], spans[0]
    elif fault == 'duplicate':
        spans.insert(1, spans[0])
    elif fault == 'drop-whitespace':
        spans.pop(next(i for i, (_, _, tokens) in enumerate(spans) if tokens is None))
    else:
        start, end, tokens = spans[0]
        spans[0] = (start, end, tokens[:1] + tokens[2:])
    monkeypatch.setattr(diagnostic, 'source_spans', lambda *args: tuple(spans))
    with pytest.raises(RuntimeError):
        infer(sp, model, q, 'en', 'uk')
    assert not model.calls


@pytest.mark.parametrize('failure', ['missing-eos', 'at-decoding-cap'])
def test_later_native_failure_cannot_publish_partial_success(capsys, failure):
    class FailingModel(EchoModel):
        def translate_batch(self, tokens, **kwargs):
            result = super().translate_batch(tokens, **kwargs)
            if len(self.calls) == 2:
                output = (['unfinished'] if failure == 'missing-eos'
                          else ['x'] * kwargs['max_decoding_length'] + [EOS])
                return [SimpleNamespace(hypotheses=[output])]
            return result

    model = FailingModel()
    with pytest.raises(RuntimeError):
        infer(Tokenizer(), model, long_source(), 'en', 'uk')
    assert len(model.calls) == 2
    phases = [json.loads(line)['phase'] for line in capsys.readouterr().out.splitlines()]
    assert phases.count('segment_start') == 2
    assert phases.count('segment_complete') == 1
    assert 'request_complete' not in phases


def test_output_allowance_applies_to_the_complete_reassembled_response(capsys):
    model = Model(['x' * 100000, EOS])
    with pytest.raises(RuntimeError, match='complete response allowance'):
        infer(Tokenizer(), model, long_source(), 'en', 'uk')
    assert len(model.calls) == 2
    assert 'request_complete' not in capsys.readouterr().out


def test_native_segment_count_is_bounded_before_first_call(monkeypatch):
    monkeypatch.setattr(diagnostic, 'MAX_NATIVE_SEGMENTS', 1)
    model = Model()
    with pytest.raises(RuntimeError, match='segment count'):
        infer(Tokenizer(), model, long_source(), 'en', 'uk')
    assert not model.calls


def test_flushed_start_telemetry_precedes_native_call_and_contains_no_text(capsys):
    observed = []

    class ObservedModel(EchoModel):
        def translate_batch(self, tokens, **kwargs):
            observed.extend(json.loads(line) for line in capsys.readouterr().out.splitlines())
            assert observed[-1]['phase'] == 'segment_start'
            assert observed[-1]['input_tokens'] == len(tokens[0])
            assert observed[-1]['decoding_limit'] == kwargs['max_decoding_length']
            return super().translate_batch(tokens, **kwargs)

    text = 'NeverLogThisSourceToken 17.'
    infer(Tokenizer(), ObservedModel(), text, 'en', 'uk')
    observed.extend(json.loads(line) for line in capsys.readouterr().out.splitlines())
    assert [row['phase'] for row in observed] == [
        'request_ready', 'segment_start', 'segment_complete', 'request_complete']
    assert all('monotonic_seconds' in row for row in observed)
    assert 'NeverLogThisSourceToken' not in json.dumps(observed)
