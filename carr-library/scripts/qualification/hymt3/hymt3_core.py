"""Fixed Hy-MT3 native translation protocol; stdlib only, no model acquisition.

The application uses its unchanged LibreTranslate-compatible local provider.
This module binds the separate native engine, plain official prompt, complete
token framing and one fixed sampling recipe. It never retries a completion or
repairs a model's answer.
"""
import hashlib
import json
import math
from pathlib import Path
import re
import struct

ENGINE = 'hymt3-llama-cpu'
PROTOCOL = 'hymt3-7b-translation/1'
REVISION = 'hy-mt3-7b-q8_0-f116ef73-b12774-v1'
HOST, PORT, NATIVE_PORT = '127.0.0.1', 18091, 18092
CONTEXT_TOKENS, OUTPUT_TOKENS = 8192, 4096
MAX_TEXT_CHARS, MAX_RESPONSE_BYTES = 5000, 2 * 1024 * 1024
MODEL = {
    'repository': 'tencent/Hy-MT3-7B-GGUF',
    'revision': '4447cb3fa166b0a9b7219fe942a7fa979ac46423',
    'file': 'Hy-MT3-7B-Q8_0.gguf',
    'bytes': 8725748608,
    'sha256': 'f116ef733c802630375183ba5f6c8f92506f2d354ed708f5b2b9efb7cf621849',
}
NATIVE = {
    'repository': 'ggml-org/llama.cpp',
    'commit': '171527522610996f5f0acf12334e185156ca8f44',
    'tag': 'b12774',
    'archive': 'llama-b12774-bin-win-cpu-x64.zip',
    'archive_bytes': 25288075,
    'archive_sha256': '44b70b20f3374eec3d16a002beceefef33cc3565678caeb3eea5f6cacba61836',
    'executable': 'native/llama-server.exe',
}
CHAT_TEMPLATE = "{% set ns = namespace(has_head=true) %}{% set loop_messages = messages %}{% for message in loop_messages %}{% set content = message['content'] %}{% if loop.index0 == 0 %}{% if content == '' %}{% set ns.has_head = false %}{% elif message['role'] == 'system' %}{% set content = '<|startoftext|>' + content + '<|extra_4|>' %}{% endif %}{% endif %}{% if message['role'] == 'user' %}{% if loop.index0 == 1 and ns.has_head %}{% set content = content + '<|extra_0|>' %}{% else %}{% set content = '<|startoftext|>' + content + '<|extra_0|>' %}{% endif %}{% elif message['role'] == 'assistant' %}{% set content = content + '<|eos|>' %}{% endif %}{{ content }}{% endfor %}"
CHAT_TEMPLATE_SHA256 = '788ac16c5d7bfefc28655928ad524c8f378a44cb24d24fb125d6a5859b167677'
CATALOG = [
    {'code': 'en', 'name': 'English', 'targets': ['uk']},
    {'code': 'uk', 'name': 'Ukrainian', 'targets': ['en']},
]
LANGUAGES = {'en': 'English', 'uk': 'Ukrainian'}
BOS, EOS, VOCAB = 127958, 127960, 128167
START, ANSWER, END = '<|startoftext|>', '<|extra_0|>', '<|eos|>'
SAMPLERS = ['penalties', 'temperature', 'top_k', 'top_p']

# Native JSON rejects repeat_last_n=-1. The entire admitted context is 8192,
# so 8192 covers all input and generated history without a hidden 64-token
# repetition window. The only active samplers run in this declared order.
RECIPE = {
    'seed': 42, 'temperature': 0.7, 'top_p': 0.6, 'top_k': 20,
    'repeat_penalty': 1.05, 'repeat_last_n': CONTEXT_TOKENS,
    'min_p': 0.0, 'typical_p': 1.0, 'top_n_sigma': -1.0,
    'dynatemp_range': 0.0, 'dynatemp_exponent': 1.0,
    'presence_penalty': 0.0, 'frequency_penalty': 0.0,
    'dry_multiplier': 0.0, 'xtc_probability': 0.0,
    'mirostat': 0, 'adaptive_target': -1.0,
    'n_predict': OUTPUT_TOKENS, 'n_keep': 0, 'n_discard': 0,
    'n_probs': 0, 'min_keep': 0,
    'stream': False, 'ignore_eos': False, 'backend_sampling': False,
    'grammar': '', 'logit_bias': [], 'stop': [],
    'samplers': SAMPLERS,
}


class ProtocolError(ValueError):
    """A fixed local protocol was not fulfilled; never contains response text."""


def _unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ProtocolError('Duplicate native protocol field.')
        value[key] = item
    return value


def decode(raw, maximum=MAX_RESPONSE_BYTES):
    if type(raw) is not bytes or not 0 < len(raw) <= maximum:
        raise ProtocolError('Native JSON exceeds its byte allowance.')
    try:
        return json.loads(raw.decode('utf-8', errors='strict'),
            object_pairs_hook=_unique,
            parse_constant=lambda value: (_ for _ in ()).throw(
                ProtocolError('Non-finite native JSON.')))
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ProtocolError('Invalid native JSON.') from None


def encoded(value):
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(',', ':'), allow_nan=False).encode('utf-8')
    except (TypeError, ValueError, UnicodeError, RecursionError):
        raise ProtocolError('Invalid protocol value.') from None


def source_request(value):
    if (type(value) is not dict or set(value) != {'q', 'source', 'target'}
            or type(value.get('source')) is not str
            or type(value.get('target')) is not str
            or (value['source'], value['target']) not in (('en', 'uk'), ('uk', 'en'))):
        raise ProtocolError('Choose the exact English/Ukrainian direction.')
    text = value['q']
    if (type(text) is not str or not text.strip() or len(text) > MAX_TEXT_CHARS
            or any(ord(char) < 32 and char not in '\t\r\n' for char in text)):
        raise ProtocolError('Choose a bounded, nonempty translation fragment.')
    try:
        text.encode('utf-8', errors='strict')
    except UnicodeError:
        raise ProtocolError('Invalid source Unicode.') from None
    return text, value['source'], value['target']


def user_prompt(text, source, target):
    source_request({'q': text, 'source': source, 'target': target})
    # The official default English task instruction, with the full target name.
    # Source text remains byte-for-byte after the two newlines; no added system,
    # task-specific hint, JSON wrapper, normalization or answer correction.
    return ('Translate the following text into ' + LANGUAGES[target]
            + '. Note that you should only output the translated result'
            + ' without any additional explanation:\n\n' + text)


def rendered_prompt(text, source, target):
    return START + user_prompt(text, source, target) + ANSWER


def _token(value):
    return type(value) is int and 0 <= value < VOCAB


def token_pieces(value, expected):
    if type(value) is not dict or set(value) != {'tokens'} or type(value['tokens']) is not list:
        raise ProtocolError('Invalid native tokenization shape.')
    if not 0 < len(value['tokens']) <= CONTEXT_TOKENS:
        raise ProtocolError('Native tokenization exceeds its allowance.')
    pieces, tokens = bytearray(), []
    for row in value['tokens']:
        if type(row) is not dict or set(row) != {'id', 'piece'} or not _token(row['id']):
            raise ProtocolError('Invalid native token identity.')
        piece = row['piece']
        if type(piece) is str:
            try:
                raw = piece.encode('utf-8', errors='strict')
            except UnicodeError:
                raise ProtocolError('Invalid native token bytes.') from None
        elif (type(piece) is list and 0 < len(piece) <= 4 * MAX_TEXT_CHARS + 4096
              and all(type(item) is int and 0 <= item <= 255 for item in piece)):
            raw = bytes(piece)
        else:
            raise ProtocolError('Invalid native token piece.')
        if len(pieces) + len(raw) > 4 * MAX_TEXT_CHARS + 4096:
            raise ProtocolError('Native token pieces exceed their allowance.')
        pieces.extend(raw)
        tokens.append(row['id'])
    if bytes(pieces) != expected.encode('utf-8'):
        raise ProtocolError('Native tokenizer changed source bytes.')
    return tokens


def control_tokens(value):
    tokens = token_pieces(value, START + ANSWER + END)
    if (len(tokens) != 3 or tokens[0] != BOS or tokens[2] != EOS
            or tokens[1] in (BOS, EOS) or len(set(tokens)) != 3):
        raise ProtocolError('Native control token identity changed.')
    rows = value['tokens']
    if [row['piece'] for row in rows] != [START, ANSWER, END]:
        raise ProtocolError('Native control token framing changed.')
    return tokens[1]


def framed_tokens(value, content, answer_id):
    if not _token(answer_id) or answer_id in (BOS, EOS):
        raise ProtocolError('Invalid admitted assistant token.')
    tokens = token_pieces(value, content)
    if any(token in (BOS, EOS, answer_id) for token in tokens):
        raise ProtocolError('Source text was interpreted as a control token.')
    result = [BOS, *tokens, answer_id]
    # Keep the full 4096 output allowance and one spare context position.
    if len(result) + OUTPUT_TOKENS >= CONTEXT_TOKENS:
        raise ProtocolError('Complete source and output do not fit the context.')
    return result


def completion_request(tokens):
    if (type(tokens) is not list or not 2 < len(tokens) < CONTEXT_TOKENS - OUTPUT_TOKENS
            or not all(_token(token) for token in tokens) or tokens[0] != BOS):
        raise ProtocolError('Invalid admitted complete prompt tokens.')
    body = json.loads(encoded(RECIPE))
    body.update(prompt=list(tokens), model=REVISION, id_slot=0,
                n_cmpl=1, cache_prompt=False, n_cache_reuse=0,
                return_tokens=True, t_max_predict_ms=0, lora=[])
    return body


def _same_number(actual, expected):
    if type(expected) is int:
        return type(actual) is int and actual == expected
    if type(expected) is float:
        native = struct.unpack('<f', struct.pack('<f', expected))[0]
        return type(actual) in (int, float) and math.isfinite(actual) and actual == native
    return type(actual) is type(expected) and actual == expected


def sampling_receipt(value):
    if type(value) is not dict:
        raise ProtocolError('Native generation settings are missing.')
    for key, expected in RECIPE.items():
        if key not in value or not _same_number(value[key], expected):
            raise ProtocolError('Native generation recipe differs from the admitted recipe.')
    if value.get('max_tokens') != OUTPUT_TOKENS or type(value.get('max_tokens')) is not int:
        raise ProtocolError('Native output allowance changed.')
    if value.get('lora') != [] or value.get('generation_prompt') != '':
        raise ProtocolError('Native generation contains an unrequested override.')


def completion_result(value, *, text, source, target, prompt_tokens):
    if type(value) is not dict:
        raise ProtocolError('Native completion must contain one result.')
    if (value.get('stop') is not True or value.get('truncated') is not False
            or value.get('stop_type') != 'eos' or value.get('stopping_word') != ''
            or value.get('model') != REVISION
            or type(value.get('index')) is not int or value['index'] != 0
            or type(value.get('id_slot')) is not int or value['id_slot'] != 0
            or value.get('prompt') != rendered_prompt(text, source, target)):
        raise ProtocolError('Native completion did not preserve its exact source or stop identity.')
    if (type(value.get('tokens_evaluated')) is not int
            or value['tokens_evaluated'] != len(prompt_tokens)):
        raise ProtocolError('Native completion did not evaluate the complete source.')
    tokens = value.get('tokens')
    predicted = value.get('tokens_predicted')
    if (type(tokens) is not list or not 1 < len(tokens) <= OUTPUT_TOKENS
            or not all(_token(token) for token in tokens)
            or tokens[-1] != EOS or EOS in tokens[:-1]
            or type(predicted) is not int or predicted != len(tokens)
            or len(prompt_tokens) + predicted > CONTEXT_TOKENS):
        raise ProtocolError('Native completion did not finish with one real EOS.')
    content = value.get('content')
    if (type(content) is not str or not content.strip() or '\x00' in content
            or len(content) > 200000):
        raise ProtocolError('Native translation is empty or exceeds its allowance.')
    try:
        content.encode('utf-8', errors='strict')
    except UnicodeError:
        raise ProtocolError('Invalid translated Unicode.') from None
    sampling_receipt(value.get('generation_settings'))
    return content, list(tokens[:-1])


def native_admission(props, models, model_path):
    if type(props) is not dict or type(models) is not dict:
        raise ProtocolError('Native identity is missing.')
    build = props.get('build_info')
    match = re.fullmatch(r'b12774-([0-9a-f]{7,40})', build) if type(build) is str else None
    if match is None or not NATIVE['commit'].startswith(match.group(1)):
        raise ProtocolError('The native build identity changed.')
    settings = props.get('default_generation_settings')
    if (props.get('chat_template') != CHAT_TEMPLATE
            or props.get('bos_token') != START or props.get('eos_token') != END
            or props.get('model_alias') != REVISION
            or type(props.get('total_slots')) is not int or props['total_slots'] != 1
            or type(settings) is not dict
            or type(settings.get('n_ctx')) is not int or settings['n_ctx'] != CONTEXT_TOKENS
            or props.get('modalities') != {'vision': False, 'video': False, 'audio': False}
            or any(props.get(key) is not False for key in
                   ('endpoint_props', 'endpoint_slots', 'endpoint_metrics',
                    'ui', 'cors_proxy_enabled', 'is_sleeping'))):
        raise ProtocolError('Native context, template or endpoint settings changed.')
    try:
        actual = Path(props['model_path']).resolve(strict=True)
        expected = Path(model_path).resolve(strict=True)
    except (KeyError, TypeError, OSError, RuntimeError):
        raise ProtocolError('Native model path is unavailable.') from None
    if actual != expected:
        raise ProtocolError('Native model path differs from the held model.')
    data = models.get('data')
    if models.get('object') != 'list' or type(data) is not list or len(data) != 1:
        raise ProtocolError('Native model catalogue changed.')
    row = data[0]
    if (type(row) is not dict or row.get('id') != REVISION
            or row.get('object') != 'model' or row.get('owned_by') != 'llamacpp'
            or row.get('architecture') != {'input_modalities': ['text'], 'output_modalities': ['text']}):
        raise ProtocolError('Native model identity changed.')
    meta = row.get('meta')
    if type(meta) is not dict:
        raise ProtocolError('Native architecture metadata is missing.')
    for key, expected in {'n_ctx': CONTEXT_TOKENS, 'n_vocab': VOCAB, 'n_embd': 4096}.items():
        if type(meta.get(key)) is not int or meta[key] != expected:
            raise ProtocolError('Native architecture dimensions changed.')
    return {'build_info': build, 'model': REVISION, 'context_tokens': CONTEXT_TOKENS,
            'template_sha256': CHAT_TEMPLATE_SHA256, 'native_api_weight_attestation': False}


def admit(call, model_path):
    identity = native_admission(call('GET', '/props', None),
                                call('GET', '/v1/models', None), model_path)
    controls = call('POST', '/tokenize', {
        'content': START + ANSWER + END, 'add_special': False,
        'parse_special': True, 'with_pieces': True})
    answer_id = control_tokens(controls)
    fixed = 'Hy-MT3 template admission.'
    rendered = call('POST', '/apply-template', {
        'messages': [{'role': 'user', 'content': fixed}]})
    if type(rendered) is not dict or rendered != {'prompt': START + fixed + ANSWER}:
        raise ProtocolError('The native template did not render the exact one-user frame.')
    return answer_id, identity


def translate(call, value, *, answer_id, cancelled=lambda: False):
    text, source, target = source_request(value)
    if cancelled():
        raise InterruptedError('Translation cancelled before native work.')
    content = user_prompt(text, source, target)
    preflight = call('POST', '/tokenize', {
        'content': content, 'add_special': False, 'parse_special': False,
        'with_pieces': True})
    tokens = framed_tokens(preflight, content, answer_id)
    if cancelled():
        raise InterruptedError('Translation cancelled before inference.')
    body = completion_request(tokens)
    # Exactly one inference request. A malformed response never triggers repair,
    # another seed, a fallback prompt or a second model call.
    value = call('POST', '/completion', body)
    result, output_tokens = completion_result(value, text=text, source=source,
                                               target=target, prompt_tokens=tokens)
    if cancelled():
        raise InterruptedError('Translation cancelled after inference.')
    decoded = call('POST', '/detokenize', {'tokens': output_tokens})
    if type(decoded) is not dict or decoded != {'content': result}:
        raise ProtocolError('Native output token bytes differ from the translation.')
    if cancelled():
        raise InterruptedError('Translation cancelled before publication.')
    return result
