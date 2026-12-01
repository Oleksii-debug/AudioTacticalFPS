from types import SimpleNamespace
import json
import pytest
from res09_madlad_diagnostic import infer, request, EOS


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
