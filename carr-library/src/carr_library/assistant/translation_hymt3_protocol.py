"""Prospective Hy-MT3 token-vector protocol; no provider/default registration.

The official Hy-MT3 default translation instruction is rendered with the
pinned single-user template. Native tokenization is requested without automatic
special tokens; completion receives only the admitted complete token vector.
Only source text and target language enter the rendered prompt.
"""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
import math
import re
import struct

FAMILY = 'hymt3-7b-q8_0-public-prospective'
PROTOCOL = 'hymt3-native-tokens/1'
HOST, PORT = '127.0.0.1', 18095
ORIGIN = 'http://127.0.0.1:18095'
CONTEXT_TOKENS = 2048
MAX_INPUT_TOKENS = 1280
MAX_OUTPUT_TOKENS = 768
MAX_RESPONSE = 1024 * 1024
NAMES = {'en': 'English', 'uk': 'Ukrainian'}
CONTROL_IDS = {'<|startoftext|>': 127958, '<|eos|>': 127960,
               '<|extra_0|>': 127962, '<|extra_4|>': 127966}
CONTROL_PIECES = tuple(CONTROL_IDS)
# The exact inspected tokenizer_config.json declares all209 contiguous IDs
# below as special. Only the official initial/final markers may enter input.
SPECIAL_TOKEN_FIRST, SPECIAL_TOKEN_LAST = 127957, 128165
VOCABULARY_SIZE = 128167
SAMPLING = {
    'temperature': 0.7, 'seed': 42, 'top_k': 20, 'top_p': 0.6,
    'min_p': 0.0, 'repeat_penalty': 1.05, 'presence_penalty': 0.0,
    'frequency_penalty': 0.0, 'repeat_last_n': CONTEXT_TOKENS,
}
BASELINE_RECIPE = 'hymt3-readme-hf-dual-eos-absent-eom-v1'
RECIPE_IDS = (BASELINE_RECIPE,)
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
    # No glossary, example, case ID, reference, system role, thinking prefix,
    # source-language guess or whitespace normalization enters the instruction.
    return (
        '<|startoftext|>'
        f'Translate the following text into {NAMES[target]}. Note that you should '
        f'only output the translated result without any additional explanation:\n\n'
        + text + '<|extra_0|>'
    )


def tokenize_request(text, source, target):
    return {'content': prompt(text, source, target), 'add_special': False,
            'parse_special': True, 'with_pieces': False}


def sampling_for(recipe=BASELINE_RECIPE):
    if type(recipe) is not str or recipe not in RECIPE_IDS:
        raise ValueError('Select one explicit fixed Hy-MT3 evaluation recipe.')
    return dict(SAMPLING)


def recipe_label(recipe):
    sampling_for(recipe)
    return 'Hy3 README sampling + HF dual-EOS via absent-EOM mapping'


def request(ids, metadata, *, recipe=BASELINE_RECIPE):
    sampling = sampling_for(recipe)
    admitted = admit_ids(ids, metadata)
    return {'model': FAMILY, 'prompt': list(admitted),
            'stream': False, **sampling, 'n_predict': MAX_OUTPUT_TOKENS,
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
        raise ValueError('The native declarations do not match the fixed Hy-MT3 alias.')
    meta = entry['meta']
    if (type(meta.get('n_vocab')) is not int or meta['n_vocab'] != VOCABULARY_SIZE
            or type(meta.get('n_embd')) is not int or meta['n_embd'] != 4096
            or type(meta.get('vocab_type')) is not int or meta['vocab_type'] != 2
            or type(meta.get('n_ctx_train')) is not int
            or meta['n_ctx_train'] < CONTEXT_TOKENS):
        raise ValueError('The native tokenizer/context is incompatible with the selected dense BPE model.')
    return value


def admit_ids(ids, metadata):
    if (type(metadata) is not dict or type(metadata.get('vocabulary_size')) is not int
            or metadata['vocabulary_size'] != VOCABULARY_SIZE
            or type(metadata.get('control_ids')) is not dict
            or set(metadata['control_ids']) != set(CONTROL_PIECES)):
        raise ValueError('Require the actual fixed model vocabulary and complete control IDs.')
    control = metadata['control_ids']
    if (any(type(value) is not int or not 0 <= value < VOCABULARY_SIZE
            for value in control.values())
            or control != CONTROL_IDS):
        raise ValueError('The model control-token identities are invalid or ambiguous.')
    raw_special = metadata.get('raw_special_token_ids')
    named = metadata.get('named_runtime_tokens')
    if (type(raw_special) is not list
            or any(type(token) is not int or not 0 <= token < VOCABULARY_SIZE for token in raw_special)
            or raw_special != sorted(set(raw_special))
            or not set(range(SPECIAL_TOKEN_FIRST, SPECIAL_TOKEN_LAST + 1)).issubset(raw_special)
            or type(named) is not dict or len(named) > 64
            or any(type(piece) is not str or type(token) is not int
                   or not 0 <= token < VOCABULARY_SIZE for piece, token in named.items())):
        raise ValueError('The complete actual raw-special/role inventory is required.')
    forbidden = set(raw_special) | set(named.values())
    if (type(ids) is not list or not 2 < len(ids) <= MAX_INPUT_TOKENS
            or any(type(token) is not int or not 0 <= token < VOCABULARY_SIZE
                   for token in ids)):
        raise ValueError('The actual token vector exceeds its allowance or contains invalid IDs.')
    bos, turn = control['<|startoftext|>'], control['<|extra_0|>']
    if (ids[0] != bos or ids[-1] != turn or ids.count(bos) != 1
            or ids.count(turn) != 1
            or any(SPECIAL_TOKEN_FIRST <= token <= SPECIAL_TOKEN_LAST or token in forbidden
                   for token in ids[1:-1])):
        raise ValueError('The tokenizer did not preserve exactly the one complete official user turn.')
    return list(ids)


def admit_tokens(raw, metadata):
    value = decode(raw)
    if type(value) is not dict or set(value) != {'tokens'}:
        raise ValueError('The tokenizer did not return its complete fixed-format token list.')
    return admit_ids(value['tokens'], metadata)


def identifiers(text):
    return Counter(token for token in IDENTIFIER.findall(text)
                   if '_' in token or any(char.isdigit() for char in token))


def response(raw, body, metadata, source_text, source, target, *, recipe=BASELINE_RECIPE):
    sampling = sampling_for(recipe)
    if type(body) is not dict:
        raise ValueError('Require the complete original completion request.')
    ids = admit_ids(body.get('prompt'), metadata)
    expected_body = request(ids, metadata, recipe=recipe)
    if (set(body) != set(expected_body)
            or any(type(body[key]) is not type(expected_body[key])
                   or body[key] != expected_body[key] for key in expected_body)):
        raise ValueError('The original completion request changed its fixed protocol.')
    rendered = prompt(source_text, source, target)
    value = decode(raw)
    if (type(value) is not dict or set(value) != set(RESPONSE_FIELDS)
            or value['model'] != FAMILY or type(value['index']) is not int or value['index'] != 0
            or value['truncated'] is not False or value['stop'] is not True
            or value['stop_type'] != 'eos' or value['stopping_word'] != ''
            or value['prompt'] != rendered
            or type(value['content']) is not str):
        raise ValueError('The native result is not a complete exact-prompt Hy-MT3 completion.')
    evaluated, predicted = value['tokens_evaluated'], value['tokens_predicted']
    settings, timings = value['generation_settings'], value['timings']
    expected = {'max_tokens': MAX_OUTPUT_TOKENS, 'seed': sampling['seed'],
                'top_k': sampling['top_k'], 'repeat_last_n': sampling['repeat_last_n'],
                'ignore_eos': False, 'stream': False, 'stop': []}
    def same_float(key):
        actual, fixed = settings.get(key), sampling[key]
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
    timing_fields = {'prompt_n', 'prompt_ms', 'prompt_per_token_ms', 'prompt_per_second',
                     'predicted_n', 'predicted_ms', 'predicted_per_token_ms', 'predicted_per_second'}
    if (set(timings) != timing_fields
            or type(timings['prompt_n']) is not int or timings['prompt_n'] != evaluated
            or type(timings['predicted_n']) is not int or timings['predicted_n'] != predicted
            or any(type(timings[key]) not in (int, float) or not math.isfinite(timings[key])
                   or timings[key] < 0 for key in timing_fields - {'prompt_n', 'predicted_n'})):
        raise ValueError('The native timing receipt is incomplete, invalid or inconsistent.')
    output = plain(value['content'])
    if identifiers(source_text) != identifiers(output):
        raise ValueError('The result changed an exact source identifier.')
    return output
