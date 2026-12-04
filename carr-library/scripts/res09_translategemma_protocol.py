"""Frozen prospective TranslateGemma protocol; no provider/default registration.

The text instruction follows Figure 3 of arXiv:2601.09012v3 and the
TranslateGemma one-user text template. Native b6000 adds one BOS itself.
Only the requested source text and the two language codes enter the prompt.
"""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
import math
import re
import struct

FAMILY = 'translategemma-27b-it-i1-iq3_xxs-public-prospective'
PROTOCOL = 'translategemma-native-text/1'
HOST, PORT = '127.0.0.1', 18095
ORIGIN = 'http://127.0.0.1:18095'
CONTEXT_TOKENS = 2048
MAX_INPUT_TOKENS = 1280
MAX_OUTPUT_TOKENS = 768
MAX_RESPONSE = 1024 * 1024
NAMES = {'en': 'English', 'uk': 'Ukrainian'}
CONTROL_PIECES = ('<bos>', '<eos>', '<start_of_turn>', '<end_of_turn>')
SAMPLING = {
    'temperature': 0.0, 'seed': 42, 'top_k': 0, 'top_p': 1.0,
    'min_p': 0.0, 'repeat_penalty': 1.0, 'presence_penalty': 0.0,
    'frequency_penalty': 0.0, 'repeat_last_n': 0,
}
RESPONSE_FIELDS = (
    'index', 'content', 'model', 'prompt', 'stop', 'stop_type',
    'stopping_word', 'truncated', 'tokens_evaluated', 'tokens_predicted',
    'generation_settings', 'timings',
)
IDENTIFIER = re.compile(r'(?<![\w-])[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)+(?![\w-])')
SPECIAL = re.compile(r'<(?:\|[^>\r\n]{0,128}\|>|/?(?:bos|eos|pad|unk|mask|start_of_turn|end_of_turn|start_of_image|image|audio)[^>\r\n]{0,64}>)')


def digest(raw):
    return sha256(raw).hexdigest()


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError('Duplicate protocol JSON key.')
        result[key] = value
    return result


def decode(raw):
    if not isinstance(raw, bytes) or len(raw) > MAX_RESPONSE:
        raise ValueError('Protocol JSON exceeds the fixed byte allowance.')
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
            parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite JSON.')))
        def visit(item):
            if type(item) is float and not math.isfinite(item):
                raise ValueError('Nonfinite JSON number.')
            if type(item) is str:
                item.encode('utf-8', errors='strict')
            elif type(item) is list:
                for child in item:
                    visit(child)
            elif type(item) is dict:
                for key, child in item.items():
                    visit(key)
                    visit(child)
        visit(value)
        return value
    except (RecursionError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError('Invalid bounded UTF-8 protocol JSON.') from exc


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False,
                      separators=(',', ':')).encode('utf-8')


def plain(text):
    if (type(text) is not str or not text.strip() or '\x00' in text
            or SPECIAL.search(text) or any(ord(c) < 32 and c not in '\n\r\t' for c in text)
            or len(text.encode('utf-8')) > 16 * 1024):
        raise ValueError('Translation input/output is not bounded plain text.')
    return text


def prompt(text, source, target):
    plain(text)
    if source not in NAMES or target not in NAMES or source == target:
        raise ValueError('This frozen experiment admits only explicit EN/UK directions.')
    left, right = NAMES[source], NAMES[target]
    # Official template trims the content but supplies no system role, JSON
    # grammar, glossary, example, case ID, reference, or "thinking" prefix.
    return (
        '<start_of_turn>user\n'
        f'You are a professional {left} ({source}) to {right} ({target}) translator. '
        f'Your goal is to accurately convey the meaning and nuances of the original '
        f'{left} text while adhering to {right} grammar, vocabulary, and cultural sensitivities.\n'
        f'Produce only the {right} translation, without any additional explanations or '
        f'commentary. Please translate the following {left} text into {right}:\n\n\n'
        + text.strip() + '<end_of_turn>\n<start_of_turn>model\n'
    )


def request(text, source, target):
    return {'model': FAMILY, 'prompt': prompt(text, source, target),
            'stream': False, **SAMPLING, 'n_predict': MAX_OUTPUT_TOKENS,
            'cache_prompt': False, 'ignore_eos': False, 'stop': [],
            'response_fields': list(RESPONSE_FIELDS)}


def model_declaration(raw):
    value = decode(raw)
    if (type(value) is not dict or set(value) != {'models', 'object', 'data'}
            or value['object'] != 'list'
            or type(value['models']) is not list or len(value['models']) != 1
            or type(value['data']) is not list or len(value['data']) != 1):
        raise ValueError('The native server did not declare exactly one selected model.')
    summary, entry = value['models'][0], value['data'][0]
    if (type(summary) is not dict or summary.get('name') != FAMILY
            or summary.get('model') != FAMILY or summary.get('type') != 'model'
            or summary.get('capabilities') != ['completion']
            or type(summary.get('details')) is not dict
            or summary['details'].get('format') != 'gguf'
            or type(entry) is not dict or entry.get('id') != FAMILY
            or entry.get('object') != 'model' or entry.get('owned_by') != 'llamacpp'
            or type(entry.get('meta')) is not dict):
        raise ValueError('The native declarations do not match the fixed TranslateGemma alias.')
    meta = entry['meta']
    if (type(meta.get('vocab_type')) is not int or meta['vocab_type'] != 1
            or type(meta.get('n_ctx_train')) is not int
            or meta['n_ctx_train'] < CONTEXT_TOKENS):
        raise ValueError('The native tokenizer/context is incompatible with the selected Gemma model.')
    return value


def token_ids(raw, vocabulary_size):
    value = decode(raw)
    if type(value) is not dict or set(value) != {'tokens'} or type(value['tokens']) is not list:
        raise ValueError('The tokenizer did not return its complete fixed-format token list.')
    ids = value['tokens']
    if (not 0 < len(ids) <= MAX_INPUT_TOKENS
            or any(type(token) is not int or not 0 <= token < vocabulary_size for token in ids)):
        raise ValueError('The tokenizer exceeds the input allowance or returns an invalid token.')
    return ids


def admit_tokens(raw_with, raw_without, metadata):
    ids = token_ids(raw_with, metadata['vocabulary_size'])
    without = token_ids(raw_without, metadata['vocabulary_size'])
    control = metadata['control_ids']
    bos, eos = control['<bos>'], control['<eos>']
    start, end = control['<start_of_turn>'], control['<end_of_turn>']
    if (ids != [bos] + without or ids.count(bos) != 1 or bos in without
            or eos in ids or ids.count(start) != 2 or ids.count(end) != 1
            or ids[1] != start or not ids.index(start, 2) > ids.index(end)
            or metadata['add_bos_token'] is not True or metadata['add_eos_token'] is not False):
        raise ValueError('The actual tokenizer did not preserve exactly one BOS and the two Gemma turns.')
    return ids


def identifiers(text):
    return Counter(token for token in IDENTIFIER.findall(text)
                   if '_' in token or any(char.isdigit() for char in token))


def response(raw, body, ids, source_text):
    value = decode(raw)
    if (type(value) is not dict or set(value) != set(RESPONSE_FIELDS)
            or value['model'] != FAMILY or type(value['index']) is not int or value['index'] != 0
            or value['truncated'] is not False or value['stop'] is not True
            or value['stop_type'] != 'eos' or value['stopping_word'] != ''
            or value['prompt'] != '<bos>' + body['prompt']
            or type(value['content']) is not str):
        raise ValueError('The native result is not a complete exact-prompt Gemma completion.')
    evaluated, predicted = value['tokens_evaluated'], value['tokens_predicted']
    settings, timings = value['generation_settings'], value['timings']
    expected = {'max_tokens': MAX_OUTPUT_TOKENS, 'seed': SAMPLING['seed'],
                'top_k': SAMPLING['top_k'], 'repeat_last_n': SAMPLING['repeat_last_n'],
                'ignore_eos': False, 'stream': False, 'stop': []}
    def same_float(key):
        actual, fixed = settings.get(key), SAMPLING[key]
        return (type(actual) in (int, float)
                and actual in (fixed, struct.unpack('<f', struct.pack('<f', fixed))[0])
                and math.isfinite(actual))
    if (type(evaluated) is not int or evaluated != len(ids)
            or type(predicted) is not int or not 0 < predicted <= MAX_OUTPUT_TOKENS
            or evaluated + predicted > CONTEXT_TOKENS or type(settings) is not dict
            or any(settings.get(key) != item for key, item in expected.items())
            or any(type(settings.get(key)) is not int
                   for key in ('max_tokens', 'seed', 'top_k', 'repeat_last_n'))
            or settings.get('ignore_eos') is not False or settings.get('stream') is not False
            or not all(same_float(key) for key in ('temperature', 'top_p', 'min_p',
                       'repeat_penalty', 'presence_penalty', 'frequency_penalty'))
            or type(timings) is not dict):
        raise ValueError('The completion changed the fixed sampling, token or timing contract.')
    for key, item in timings.items():
        if type(item) in (int, float) and (item < 0 or (type(item) is float and not math.isfinite(item))):
            raise ValueError('The native timing receipt is invalid.')
    output = plain(value['content'])
    if identifiers(source_text) != identifiers(output):
        raise ValueError('The result changed an exact source identifier.')
    return output
