"""Contract tests with fake tokenizers/models; no linguistic quality claim."""
from types import SimpleNamespace
import json
import pytest

from carr_library.assistant import translation_worker as worker


class Model:
    def __init__(self, output=None):
        self.output = output
        self.calls = []

    def translate_batch(self, batches, **options):
        self.calls.append((batches, options))
        output = batches[0] if self.output is None else self.output
        return [SimpleNamespace(hypotheses=[output])]


class Direction:
    source, target = 'en', 'uk'

    def __init__(self, model=None, *, characters=False):
        self.translator = model or Model()
        self.characters = characters

    def encode(self, text):
        return tuple((list(text) if self.characters else text.split()) + [worker.EOS])

    def decode(self, tokens):
        return ('' if self.characters else ' ').join(tokens)


def wire(**overrides):
    return json.dumps(dict(q='test', source='en', target='uk', format='text') | overrides).encode()


@pytest.mark.parametrize('overrides', [
    dict(source='auto'), dict(target='en'), dict(target='zz'), dict(format='html'),
    dict(q=''), dict(q=' ' * 10), dict(q='x' * 4501), dict(q=42), dict(q='\x00'),
    dict(q='\ud800'), dict(extra=True), dict(target=[]), dict(source=False),
])
def test_invalid_request(overrides):
    with pytest.raises((ValueError, UnicodeError)):
        worker.request(wire(**overrides))


@pytest.mark.parametrize('raw', [b'{}', b'null', b'{"q":1,"q":2}', b'NaN', b'\xff', b'x' * 65537],
                         ids=['empty-object', 'null', 'duplicate', 'nonfinite', 'invalid-utf8', 'over-limit'])
def test_invalid_wire(raw):
    with pytest.raises((ValueError, UnicodeError)):
        worker.request(raw)


@pytest.mark.parametrize('source,target', [('en', 'uk'), ('uk', 'en')])
def test_complete_explicit_request(source, target):
    assert worker.request(wire(source=source, target=target, q='name 17')) == ('name 17', source, target)


@pytest.mark.parametrize('output', [[], ['x'], [worker.EOS], [worker.EOS, 'x', worker.EOS], ['\x00', worker.EOS]])
def test_incomplete_native_result_is_refused(output):
    with pytest.raises(RuntimeError):
        worker.infer(Direction(Model(output)), 'name')


def test_native_token_cap_has_no_partial_receipt():
    with pytest.raises(RuntimeError, match='output boundary'):
        worker.infer(Direction(Model(['x'] * 64 + [worker.EOS])), 'name')


def long_source():
    return ('One source sentence has 17 words. Another keeps the order. ' * 100)[:4500]


def test_complete_long_source_keeps_all_native_tokens_in_order():
    value, direction = long_source(), Direction()
    translated, _, _ = worker.infer(direction, value)
    assert translated == value
    assert len(direction.translator.calls) > 1
    assert [token for batch, _ in direction.translator.calls for token in batch[0][:-1]] == value.split()
    assert all(len(batch[0]) <= worker.MAX_SEGMENT_TOKENS for batch, _ in direction.translator.calls)
    assert all(options['max_input_length'] == 0 and options['return_end_token']
               for _, options in direction.translator.calls)


def test_dense_unicode_spans_preserve_every_character():
    value = ('А\u0301бвгґдеєжзиіїйклмнопрстуфхцчшщьюя' * 100)[:3000]
    direction = Direction(characters=True)
    translated, _, _ = worker.infer(direction, value)
    assert translated == value
    assert ''.join(token for batch, _ in direction.translator.calls for token in batch[0][:-1]) == value
    assert all(len(batch[0]) <= worker.MAX_SEGMENT_TOKENS for batch, _ in direction.translator.calls)


@pytest.mark.parametrize('fault', ['drop', 'reorder', 'duplicate', 'drop-whitespace', 'drop-token'])
def test_all_source_spans_are_verified_before_inference(monkeypatch, fault):
    value, direction = 'One complete sentence. \n\t' * 40, Direction()
    spans = list(worker.source_spans(direction.encode, value))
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
        spans[0] = start, end, tokens[1:]
    monkeypatch.setattr(worker, 'source_spans', lambda *args: tuple(spans))
    with pytest.raises(RuntimeError):
        worker.infer(direction, value)
    assert not direction.translator.calls


@pytest.mark.parametrize('fault', ['missing-eos', 'at-cap'])
def test_later_failure_cannot_publish_earlier_partial_output(capsys, fault):
    class Broken(Model):
        def translate_batch(self, batches, **options):
            value = super().translate_batch(batches, **options)
            if len(self.calls) == 2:
                return [SimpleNamespace(hypotheses=[
                    ['unfinished'] if fault == 'missing-eos'
                    else ['x'] * options['max_decoding_length'] + [worker.EOS]])]
            return value
    model = Broken()
    with pytest.raises(RuntimeError):
        worker.infer(Direction(model), long_source())
    phases = [json.loads(line)['phase'] for line in capsys.readouterr().err.splitlines()]
    assert phases.count('segment_start') == 2
    assert phases.count('segment_complete') == 1
    assert 'request_complete' not in phases


def test_complete_output_allowance_is_bounded(capsys):
    model = Model(['x' * 100000, worker.EOS])
    with pytest.raises(RuntimeError, match='complete response allowance'):
        worker.infer(Direction(model), long_source())
    assert 'request_complete' not in capsys.readouterr().err


def test_segment_count_is_bounded_before_native_work(monkeypatch):
    monkeypatch.setattr(worker, 'MAX_NATIVE_SEGMENTS', 1)
    direction = Direction()
    with pytest.raises(RuntimeError, match='segment count'):
        worker.infer(direction, long_source())
    assert not direction.translator.calls


def test_telemetry_contains_counts_but_never_source(capsys):
    worker.infer(Direction(), 'NeverLogThisSourceToken 17.')
    captured = capsys.readouterr()
    assert not captured.out
    assert 'NeverLogThisSourceToken' not in captured.err
    assert [json.loads(line)['phase'] for line in captured.err.splitlines()] == [
        'request_ready', 'segment_start', 'segment_complete', 'request_complete']


@pytest.mark.parametrize('target,expected', [
    ('uk', ('>>ukr<<', 'word', '</s>')), ('en', ('word', '</s>')),
])
def test_marian_target_marker_is_not_encoded_as_prose(target, expected):
    direction = worker.MarianDirection.__new__(worker.MarianDirection)
    direction.marker = '>>ukr<<' if target == 'uk' else None
    direction.source_vocabulary = frozenset({'word', '</s>', '>>ukr<<'})
    calls = []
    def encode(text, *, out_type):
        calls.append((text, out_type))
        return ['word']
    direction.source_sp = SimpleNamespace(encode=encode)
    assert direction.encode('source') == expected
    assert calls == [('source', str)]


@pytest.mark.parametrize('token', ['</s>', '<pad>', '<s>', '<unk>', '>>rus<<', 'unlisted'])
def test_marian_refuses_ambiguous_or_unknown_source_tokens(token):
    direction = worker.MarianDirection.__new__(worker.MarianDirection)
    direction.marker = '>>ukr<<'
    direction.source_vocabulary = frozenset({'word', '</s>', '<pad>', '<s>', '<unk>', '>>rus<<'})
    direction.source_sp = SimpleNamespace(encode=lambda *args, **kwargs: [token])
    with pytest.raises(ValueError):
        direction.encode('source')


def test_marian_decode_uses_only_target_tokenizer():
    direction = worker.MarianDirection.__new__(worker.MarianDirection)
    direction.target_vocabulary = frozenset({'target'})
    direction.target_sp = SimpleNamespace(decode=lambda tokens: 'Target output')
    direction.source_sp = SimpleNamespace(decode=lambda tokens: pytest.fail('source tokenizer used to decode'))
    assert direction.decode(['target']) == 'Target output'
    with pytest.raises(RuntimeError):
        direction.decode(['<unk>'])


def test_vocabulary_rejects_ambiguous_authority(tmp_path):
    (tmp_path / 'source_vocabulary.json').write_text('["word","</s>"]')
    (tmp_path / 'shared_vocabulary.json').write_text('["word","</s>"]')
    with pytest.raises(ValueError, match='ambiguous'):
        worker.vocabulary(tmp_path, 'source')


@pytest.mark.parametrize('raw', (b'', b'a' * 32, b'a' * 32 + b'\nextra', b'G' * 32 + b'\n'))
def test_owned_startup_refuses_missing_or_malformed_private_stdin(monkeypatch, raw):
    import io
    monkeypatch.setattr(worker.sys, 'stdin', SimpleNamespace(buffer=io.BytesIO(raw)))
    monkeypatch.setattr(worker, 'restrict_worker', lambda: pytest.fail('invalid secret passed admission'))
    monkeypatch.setattr(worker, 'serve', lambda *a, **k: pytest.fail('invalid secret reached server'))
    with pytest.raises(SystemExit) as stopped:
        worker.main(['--en-uk', 'en-model', '--uk-en', 'uk-model', '--ready-token-stdin'])
    assert stopped.value.code == 2


def test_owned_startup_reads_identity_from_private_stdin_without_argument_secret(monkeypatch):
    import io
    secret = 'a' * 32
    calls = []
    monkeypatch.setattr(worker.sys, 'stdin', SimpleNamespace(buffer=io.BytesIO((secret + '\n').encode())))
    monkeypatch.setattr(worker, 'restrict_worker', lambda: None)
    monkeypatch.setattr(worker, 'serve', lambda *a, **k: calls.append((a, k)))
    arguments = ['--en-uk', 'en-model', '--uk-en', 'uk-model', '--ready-token-stdin']
    worker.main(arguments)
    assert calls[0][1] == dict(ready_token=secret, threads=4)
    assert secret not in arguments
