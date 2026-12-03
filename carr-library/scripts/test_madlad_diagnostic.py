from types import SimpleNamespace
import json
import pytest
from res09_madlad_diagnostic import (infer, request, segments, EOS,
                                    MAX_SEGMENT_CHARS, MAX_SEGMENT_TOKENS)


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


@pytest.mark.parametrize('raw', [b'{}', b'null', b'{"q":1,"q":2}', b'NaN', b'\xff', b'x'*65537],
                         ids=('empty-object', 'null', 'duplicate-key', 'non-json-nan',
                              'invalid-utf8', 'oversized-wire'))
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


@pytest.mark.parametrize('q', [
    'Short sentence.', '  First sentence.\t\r\nДругий абзац.  ',
    'é🙂 你好世界 abc\u00a0def\u202fghi ' * 60,
    'A' * 200 + ' ' + 'B' * 200,
    ('The sample contains 17 observations. Kyiv is named in the source; '
     'the technical term resonance must remain consistent. ' * 60)[:4498],
])
def test_internal_segments_cover_full_wire_request_once(q):
    rows = segments(q)
    assert ''.join(fragment for _, fragment in rows) == q
    assert all(fragment and (not fragment.strip() if literal else
               len(fragment) <= MAX_SEGMENT_CHARS and fragment == fragment.strip())
               for literal, fragment in rows)


def test_full_4498_character_request_uses_bounded_internal_inference():
    q = ('The sample contains 17 observations. Kyiv is named in the source; '
         'the technical term resonance must remain consistent. ' * 60)[:4498]
    model = Model()
    raw = wire(q=q)
    original = request(raw)
    output, source_tokens, output_tokens = infer(Tokenizer(), model, *original)
    units = [text for literal, text in segments(q) if not literal]
    assert len(q) == 4498 and len(units) > 20
    assert len(model.calls) == len(units) == output_tokens
    assert source_tokens == sum(len(call[0][0]) for call in model.calls)
    assert all(len(call[0][0]) <= MAX_SEGMENT_TOKENS for call in model.calls)
    assert all(call[1]['max_input_length'] == 0 for call in model.calls)
    expected = ''.join(text if literal else 'translated' for literal, text in segments(q))
    assert output == expected
    assert request(raw) == original  # No rewrite of the accepted wire source.


def test_internal_segmentation_rejects_late_source_controls_before_any_inference():
    q = 'A normal sentence. ' * 20 + '<2en> invalid later marker'
    model = Model()
    with pytest.raises(ValueError, match='ambiguous target marker'):
        infer(Tokenizer(), model, q, 'en', 'uk')
    assert model.calls == []


def test_unbroken_oversized_token_is_not_truncated():
    model = Model()
    with pytest.raises(ValueError, match='unbroken token'):
        infer(Tokenizer(), model, 'a' * 201, 'en', 'uk')
    assert model.calls == []


def test_internal_token_budget_is_checked_before_inference():
    class DenseTokenizer(Tokenizer):
        def encode(self, text, *, out_type):
            return ['<2uk>'] + ['piece'] * MAX_SEGMENT_TOKENS
    model = Model()
    with pytest.raises(ValueError, match='segment token allowance'):
        infer(DenseTokenizer(), model, 'short', 'en', 'uk')
    assert model.calls == []


@pytest.mark.parametrize('stop_before', [True, False])
def test_client_stop_prevents_later_inference_units(stop_before):
    model = Model()
    with pytest.raises(InterruptedError, match='client disconnected'):
        infer(Tokenizer(), model, 'A complete sentence. ' * 30, 'en', 'uk',
              cancelled=lambda: stop_before or bool(model.calls))
    assert len(model.calls) == (0 if stop_before else 1)


def test_late_missing_eos_returns_no_partial_translation():
    class IncompleteModel(Model):
        def translate_batch(self, tokens, **kwargs):
            if self.calls:
                self.output = ['unfinished']
            return super().translate_batch(tokens, **kwargs)
    model = IncompleteModel()
    with pytest.raises(RuntimeError, match='reach EOS'):
        infer(Tokenizer(), model, 'A complete sentence. ' * 30, 'en', 'uk')
    assert len(model.calls) == 2


def test_combined_output_budget_is_not_reset_for_each_internal_unit(monkeypatch):
    monkeypatch.setattr('res09_madlad_diagnostic.core.MAX_OUTPUT_TOKENS', 2)
    with pytest.raises(RuntimeError, match='aggregate output token allowance'):
        infer(Tokenizer(), Model(), 'A complete sentence. ' * 30, 'en', 'uk')
