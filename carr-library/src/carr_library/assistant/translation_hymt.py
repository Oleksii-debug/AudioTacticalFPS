"""Hy-MT3 / llama.cpp b6100 translation protocol for exact local jobs.

Model bytes and process ownership are admitted by the installed companion owner.
This adapter binds each reviewed request to the official single-user prompt and
validates the complete native completion before a checkpoint accepts its text.
"""
from collections import Counter
import json
import re

ADAPTER = 'hymt3-local-translation'
MODEL = 'hy-mt3-7b-q4_k_m'
PROTOCOL = 'hymt3-translation-native-mixed/1'
MAX_PROMPT_TOKENS = 2048
MAX_OUTPUT_TOKENS = 4096
CONTEXT_TOKENS = 8192
MAX_RESPONSE = 1024 * 1024
BOS, ASSISTANT, EOS, SECOND_EOS = 127958, 127962, 127960, 127967
SECOND_STOP = '<|extra_5|>'
SAMPLERS = ('penalties', 'temperature', 'top_k', 'top_p')
_RESPONSE_FIELDS = ('index', 'content', 'model', 'prompt', 'stop', 'stop_type',
                    'stopping_word', 'truncated', 'tokens_evaluated',
                    'tokens_predicted', 'generation_settings')
_CONTROL = re.compile(r'<\|[^\r\n]*?\|>')
_IDENTIFIER = re.compile(r'(?<![\w-])[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)+(?![\w-])')
_NAMES = {'en': 'English', 'uk': 'Ukrainian'}
_INSTRUCTION = (
    'Translate the following text into {target}. Note that you should only '
    'output the translated result without any additional explanation:\n\n'
)


def languages():
    """Supported adapter directions; no language detection is inferred."""
    return [{'language': 'en', 'name': 'English', 'targets': ['uk']},
            {'language': 'uk', 'name': 'Українська', 'targets': ['en']}]


def instruction(text, source, target):
    if (type(source) is not str or type(target) is not str
            or source not in _NAMES or target not in _NAMES or source == target):
        raise ValueError('Select explicit English and Ukrainian in opposite directions; detection is unavailable.')
    if (type(text) is not str or not text.strip() or '\x00' in text or _CONTROL.search(text)):
        raise ValueError('The selected Hy-MT3 text is empty or contains reserved model control tokens.')
    text.encode('utf-8', errors='strict')
    return _INSTRUCTION.format(target=_NAMES[target]) + text


def wire(text, source, target):
    content = instruction(text, source, target)
    # The UTF-8 bound leaves room for all special tokens and the separate output
    # allowance. Native evaluated-token counts and the full prompt are checked.
    if len(content.encode('utf-8')) + 64 > MAX_PROMPT_TOKENS:
        raise ValueError('The Hy-MT3 translation segment exceeds its input token allowance.')
    # A first numeric token suppresses llama.cpp's automatic BOS insertion.
    return {'model': MODEL, 'prompt': [BOS, content, ASSISTANT], 'stream': False,
            'temperature': 0.7, 'seed': 42, 'top_k': 20, 'top_p': 0.6, 'min_p': 0.0,
            'repeat_penalty': 1.05, 'repeat_last_n': -1, 'samplers': list(SAMPLERS),
            'n_predict': MAX_OUTPUT_TOKENS, 'cache_prompt': True, 'ignore_eos': False,
            'stop': [SECOND_STOP], 'preserved_tokens': [SECOND_STOP],
            'response_fields': list(_RESPONSE_FIELDS)}


def rendered_prompt(body):
    prompt = body.get('prompt')
    if (type(prompt) is not list or len(prompt) != 3
            or type(prompt[0]) is not int or prompt[0] != BOS
            or type(prompt[1]) is not str
            or type(prompt[2]) is not int or prompt[2] != ASSISTANT):
        raise ValueError('The exact single-user Hy-MT3 prompt shape changed.')
    return '<|startoftext|>' + prompt[1] + '<|extra_0|>'


def special_token_request():
    return {'content': '<|startoftext|><|extra_0|><|eos|><|extra_5|>',
            'add_special': False, 'parse_special': True, 'with_pieces': False}


def validate_special_tokens(value):
    if (type(value) is not dict or set(value) != {'tokens'}
            or type(value['tokens']) is not list
            or any(type(token) is not int for token in value['tokens'])
            or value['tokens'] != [BOS, ASSISTANT, EOS, SECOND_EOS]):
        raise ValueError('The loaded Hy-MT3 template or ending token IDs differ.')


def split_text(value):
    """Preserve every source character and keep boundary whitespace literal."""
    if type(value) is not str or not value:
        raise ValueError('Choose nonempty translation text.')
    value.encode('utf-8', errors='strict')
    parts, start = [], 0
    while start < len(value):
        if value[start].isspace():
            end = start + 1
            while end < len(value) and value[end].isspace():
                end += 1
            parts.append(value[start:end])
            start = end
            continue
        low, high = start + 1, min(len(value), start + MAX_PROMPT_TOKENS)
        while low <= high:
            middle = (low + high) // 2
            # Ukrainian is the longer target name; this bound fits both directions.
            size = len(instruction(value[start:middle], 'en', 'uk').encode('utf-8')) + 64
            if size <= MAX_PROMPT_TOKENS:
                low = middle + 1
            else:
                high = middle - 1
        end = high
        if end < len(value):
            boundary = max((index for index in range(start + (end - start) // 2, end)
                            if value[index].isspace()), default=-1)
            if boundary > start:
                end = boundary
        while end > start and value[end - 1].isspace():
            end -= 1
        if end <= start:
            raise ValueError('The Hy-MT3 translation segment cannot fit its input allowance.')
        wire(value[start:end], 'en', 'uk')
        parts.append(value[start:end])
        start = end
    return tuple(parts)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate Hy-MT3 response field.')
        result[key] = value
    return result


def _decode(raw):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_RESPONSE:
        raise ValueError('The Hy-MT3 response exceeds its byte allowance.')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=_unique,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Non-finite response.')))


def response(raw, *, operation, text='', source='auto', target='en'):
    value = _decode(raw)
    if operation == 'languages':
        # Declarations are compatibility checks. They cannot attest model bytes.
        if (type(value) is not dict or set(value) != {'models', 'object', 'data'}
                or value['object'] != 'list' or type(value['data']) is not list
                or len(value['data']) != 1 or type(value['models']) is not list
                or len(value['models']) != 1):
            raise ValueError('The local server did not declare the selected Hy-MT3 model.')
        summary = value['models'][0]
        if (type(summary) is not dict or summary.get('name') != MODEL
                or summary.get('model') != MODEL or summary.get('type') != 'model'
                or summary.get('capabilities') != ['completion']
                or type(summary.get('details')) is not dict
                or summary['details'].get('format') != 'gguf'):
            raise ValueError('The local model declarations disagree with the selected Hy-MT3 runtime.')
        model = value['data'][0]
        if (type(model) is not dict or model.get('id') != MODEL or model.get('object') != 'model'
                or model.get('owned_by') != 'llamacpp' or type(model.get('meta')) is not dict
                or type(model['meta'].get('n_ctx_train')) is not int
                or model['meta']['n_ctx_train'] < CONTEXT_TOKENS):
            raise ValueError('The selected Hy-MT3 runtime is not ready or declares an incompatible context.')
        return {'languages': languages()}
    if operation != 'text':
        raise ValueError('Unsupported Hy-MT3 translation operation.')
    body = wire(text, source, target)
    ended = ((value.get('stop_type'), value.get('stopping_word')) in
             (('eos', ''), ('word', SECOND_STOP))) if type(value) is dict else False
    if (type(value) is not dict or set(value) != set(_RESPONSE_FIELDS)
            or value['model'] != MODEL or type(value['index']) is not int or value['index'] != 0
            or value['truncated'] is not False or value['stop'] is not True or not ended
            or value['prompt'] != rendered_prompt(body)):
        raise ValueError('The local response lacks a complete untruncated Hy-MT3 source and output receipt.')
    counts = value['tokens_evaluated'], value['tokens_predicted']
    if (any(type(item) is not int for item in counts)
            or not 0 < counts[0] <= MAX_PROMPT_TOKENS
            or not 0 < counts[1] <= MAX_OUTPUT_TOKENS or sum(counts) > CONTEXT_TOKENS):
        raise ValueError('The Hy-MT3 response exceeded its input or output allowance.')
    settings = value['generation_settings']
    expected = {'max_tokens': MAX_OUTPUT_TOKENS, 'n_predict': MAX_OUTPUT_TOKENS,
                'seed': 42, 'top_k': 20, 'temperature': 0.7, 'top_p': 0.6, 'min_p': 0.0,
                'repeat_penalty': 1.05, 'repeat_last_n': CONTEXT_TOKENS,
                'samplers': list(SAMPLERS), 'preserved_tokens': [SECOND_EOS],
                'ignore_eos': False, 'stream': False, 'stop': [SECOND_STOP]}
    if type(settings) is not dict:
        raise ValueError('The Hy-MT3 response lacks generation settings.')
    for key, wanted in expected.items():
        actual = settings.get(key)
        valid = (type(actual) in (int, float) and abs(actual - wanted) < 0.000001
                 if type(wanted) is float else type(actual) is type(wanted) and actual == wanted)
        if not valid:
            raise ValueError('The Hy-MT3 response changed its generation settings.')
    output = value['content']
    if (type(output) is not str or not output.strip() or '\x00' in output or _CONTROL.search(output)):
        raise ValueError('The Hy-MT3 translation must be one nonempty plain-text result.')
    output.encode('utf-8', errors='strict')
    def identifiers(fragment):
        return Counter(token for token in _IDENTIFIER.findall(fragment)
                       if '_' in token or any(char.isdigit() for char in token))
    if identifiers(text) != identifiers(output):
        raise ValueError('The Hy-MT3 result changed an exact source identifier; no result was accepted.')
    return {'text': output, 'detected_source': None}
