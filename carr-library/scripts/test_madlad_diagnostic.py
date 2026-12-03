from types import SimpleNamespace
import json
import pytest
from res09_madlad_diagnostic import (infer, request, segments, EOS,
                                    MAX_SEGMENT_CHARS, MAX_SEGMENT_TOKENS, NllbCodec)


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
    monkeypatch.setattr('res09_madlad_diagnostic.MAX_OUTPUT_TOKENS', 2)
    with pytest.raises(RuntimeError, match='aggregate output token allowance'):
        infer(Tokenizer(), Model(), 'A complete sentence. ' * 30, 'en', 'uk')


class NllbTokenizerFixture:
    """No model execution: model-language boundaries use distinct integer IDs."""
    eos_token = EOS
    legacy_behaviour = False
    additional_special_tokens = ('eng_Latn', 'ukr_Cyrl', 'fra_Latn')
    unk_token_id = 0

    def __init__(self):
        self.tokens = ['<unk>', EOS, *self.additional_special_tokens]
        self.src_lang = 'eng_Latn'
        self.calls = []

    def convert_tokens_to_ids(self, tokens):
        if isinstance(tokens, list):
            return [self.convert_tokens_to_ids(token) for token in tokens]
        return self.tokens.index(tokens) if tokens in self.tokens else self.unk_token_id

    def convert_ids_to_tokens(self, ids):
        if isinstance(ids, list):
            return [self.convert_ids_to_tokens(value) for value in ids]
        return self.tokens[ids]

    def encode(self, text, *, add_special_tokens, truncation):
        self.calls.append((text, add_special_tokens, truncation, self.src_lang))
        words = text.split()
        for token in words:
            if token not in self.tokens:
                self.tokens.append(token)
        return self.convert_tokens_to_ids([self.src_lang, *words, EOS])

    def decode(self, ids, *, skip_special_tokens, clean_up_tokenization_spaces):
        assert skip_special_tokens is False and clean_up_tokenization_spaces is False
        return ' '.join(self.convert_ids_to_tokens(ids))


@pytest.mark.parametrize('source,target,prefix,output_prefix', [
    ('en', 'uk', 'eng_Latn', 'ukr_Cyrl'),
    ('uk', 'en', 'ukr_Cyrl', 'eng_Latn'),
])
def test_nllb_preserves_exact_explicit_language_boundaries(source, target, prefix, output_prefix):
    tokenizer = NllbTokenizerFixture()
    tokenizer.tokens.append('translated')
    model = Model([output_prefix, 'translated', EOS])
    result = infer(NllbCodec(tokenizer), model, 'Olena 17', source, target)
    assert result[0] == 'translated'
    tokens, options = model.calls[0]
    assert tokens == [[prefix, 'Olena', '17', EOS]]
    assert options['target_prefix'] == [[output_prefix]]
    assert options['max_input_length'] == 0 and options['return_end_token'] is True
    assert all(call == ('Olena 17', True, False, prefix) for call in tokenizer.calls)


@pytest.mark.parametrize('change', ['legacy', 'missing', 'unknown_id'])
def test_nllb_refuses_legacy_or_missing_language_contract(change):
    tokenizer = NllbTokenizerFixture()
    if change == 'legacy':
        tokenizer.legacy_behaviour = True
    elif change == 'missing':
        tokenizer.additional_special_tokens = ('eng_Latn', 'fra_Latn')
    else:
        tokenizer.tokens.remove('ukr_Cyrl')
    with pytest.raises(ValueError):
        NllbCodec(tokenizer)


@pytest.mark.parametrize('control', ['fra_Latn', EOS])
def test_nllb_rejects_late_source_controls_before_any_model_call(control):
    tokenizer, model = NllbTokenizerFixture(), Model()
    text = 'An ordinary sentence. ' * 20 + control + ' later'
    with pytest.raises(ValueError, match='source boundary'):
        infer(NllbCodec(tokenizer), model, text, 'en', 'uk')
    assert model.calls == []


@pytest.mark.parametrize('output', [
    ['eng_Latn', 'translated', EOS],
    ['translated', EOS],
    ['ukr_Cyrl', 'fra_Latn', 'translated', EOS],
])
def test_nllb_rejects_missing_wrong_or_injected_output_language(output):
    tokenizer = NllbTokenizerFixture()
    tokenizer.tokens.append('translated')
    with pytest.raises(RuntimeError):
        infer(NllbCodec(tokenizer), Model(output), 'Olena 17', 'en', 'uk')


def test_nllb_full_wire_source_keeps_the_existing_per_segment_limits():
    tokenizer = NllbTokenizerFixture()
    tokenizer.tokens.append('translated')
    model = Model(['ukr_Cyrl', 'translated', EOS])
    text = ('The sample contains 17 observations. Kyiv is named in the source. ' * 80)[:4498]
    codec = NllbCodec(tokenizer)
    output, _, _ = infer(codec, model, text, 'en', 'uk')
    units = segments(text)
    assert ''.join(fragment for _, fragment in units) == text
    assert len(model.calls) == sum(not literal for literal, _ in units) > 20
    assert all(1 < len(call[0][0]) <= MAX_SEGMENT_TOKENS for call in model.calls)
    assert all(call[1]['max_decoding_length'] <= 768 for call in model.calls)
    assert all(call[1]['target_prefix'] == [['ukr_Cyrl']] for call in model.calls)
    assert output == ''.join(fragment if literal else 'translated' for literal, fragment in units)
    assert tokenizer.calls[0] == (text, True, False, 'eng_Latn')


@pytest.mark.parametrize('source,target', [('auto', 'uk'), ('en', 'en'), ('en', 'zz')])
def test_nllb_rejects_unsupported_direction_without_inference(source, target):
    tokenizer, model = NllbTokenizerFixture(), Model()
    with pytest.raises(ValueError):
        infer(NllbCodec(tokenizer), model, 'Olena 17', source, target)
    assert tokenizer.calls == [] and model.calls == []
