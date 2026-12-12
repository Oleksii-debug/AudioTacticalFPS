"""Fixed Hy-MT3 source-only translation protocol; qualification is a separate lock."""
from __future__ import annotations

from hashlib import sha1, sha256
import json
import math
from pathlib import PurePosixPath
import re
import stat

MODEL_REPOSITORY = 'tencent/Hy-MT3-7B-GGUF'
MODEL_REVISION = '4447cb3fa166b0a9b7219fe942a7fa979ac46423'
MODEL_NAME = 'Hy-MT3-7B-Q8_0.gguf'
MODEL_BYTES = 8725748608
MODEL_SHA256 = 'f116ef733c802630375183ba5f6c8f92506f2d354ed708f5b2b9efb7cf621849'
RUNTIME_NAME = 'llama-b12774-bin-win-cpu-x64.zip'
RUNTIME_BYTES = 25288075
RUNTIME_SHA256 = '44b70b20f3374eec3d16a002beceefef33cc3565678caeb3eea5f6cacba61836'
RUNTIME_SOURCE = '171527522610996f5f0acf12334e185156ca8f44'
RUNTIME_LICENSE_SHA256 = '94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d'
RUNTIME_LICENSE_GIT = 'e7dca554bcb802f98408383a864404e3aa4eacca'
CORPUS_SHA256 = 'fd9a38663fd671b240f606bba54e192ff633ede17a1d8052da71e4ae3bd0ea39'
CORPUS_BYTES = 55741
ALIAS = 'hy-mt3-7b-q8_0-llama-cpu-1'
CONTEXT = 8192
MAX_OUTPUT = 4096
SEED = 20261203
# HF generation applies repetition processors, then temperature/top-k/top-p.
# This explicit chain avoids llama.cpp's additional min_p/default samplers.
SETTINGS = {
    'seed': SEED, 'temperature': 0.7, 'top_p': 0.6, 'top_k': 20,
    'repeat_penalty': 1.05, 'repeat_last_n': CONTEXT,
    'samplers': ['penalties', 'temperature', 'top_k', 'top_p'],
    'min_p': 0.0, 'typical_p': 1.0, 'dynatemp_range': 0.0,
    'presence_penalty': 0.0, 'frequency_penalty': 0.0,
    'dry_multiplier': 0.0, 'xtc_probability': 0.0, 'mirostat': 0,
    'ignore_eos': False, 'stream': False, 'n_predict': MAX_OUTPUT,
}
COMPLETION_FIELDS = {
    'index', 'content', 'tokens', 'id_slot', 'stop', 'model',
    'tokens_predicted', 'tokens_evaluated', 'generation_settings',
    'prompt', 'has_new_line', 'truncated', 'stop_type', 'stopping_word',
    'tokens_cached', 'timings',
}
MAX_JSON = 2 * 1024**2
MAX_TEXT = 128 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def blob_id(raw):
    return sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'Duplicate JSON object key.')
        result[key] = value
    return result


def strict_json(raw, maximum=MAX_JSON):
    require(type(raw) is bytes and 0 < len(raw) <= maximum, 'JSON byte bound.')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Nonfinite JSON.')))


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=True, indent=2, allow_nan=False) + '\n').encode('utf-8')


def user_prompt(source, direction):
    require(type(source) is str and source and '\0' not in source
            and len(source.encode('utf-8')) <= 16384, 'Invalid source text.')
    require(direction in ('en-uk', 'uk-en'), 'Unsupported explicit translation direction.')
    target = 'Ukrainian' if direction == 'en-uk' else 'English'
    return ('Translate the following text into ' + target
            + '. Note that you should only output the translated result without any additional explanation:\n\n'
            + source)


def template_request(source, direction):
    return {'messages': [{'role': 'user', 'content': user_prompt(source, direction)}],
            'add_generation_prompt': True}


def rendered_prompt(value, source, direction):
    require(type(value) is dict and set(value) == {'prompt'}, 'Invalid template response.')
    prompt = value['prompt']
    require(type(prompt) is str and 0 < len(prompt.encode('utf-8')) <= MAX_TEXT
            and prompt.count(user_prompt(source, direction)) == 1,
            'The actual model template did not retain exactly the one source-only message.')
    return prompt


# Explicit opt-in background is a different wire contract. The source-only
# prompt, template and request identities remain byte-for-byte unchanged.
CONTEXT_ROUTE = '/translate-context'
MAX_BACKGROUND_BYTES = 2048
_CONTEXT_MARKERS = ('[Background Information]', '[Source Text]')


def context_user_prompt(source, direction, background):
    user_prompt(source, direction)  # Keep the existing source/direction admission.
    require(type(background) is str and bool(background.strip())
            and 0 < len(background.encode('utf-8')) <= MAX_BACKGROUND_BYTES
            and all(ord(c) >= 32 or c in '\t\r\n' for c in background)
            and not any(marker in background for marker in _CONTEXT_MARKERS)
            and '<|' not in background, 'Invalid explicit translation background.')
    require(not any(marker in source for marker in _CONTEXT_MARKERS),
            'Source contains a reserved contextual delimiter.')
    target = 'Ukrainian' if direction == 'en-uk' else 'English'
    return ('[Background Information]\n' + background
            + '\nPlease translate the following text into ' + target
            + ', taking the provided background information into consideration.\n'
            + '[Source Text]\n' + source)


def context_template_request(source, direction, background):
    return {'messages': [{'role': 'user', 'content': context_user_prompt(source, direction, background)}],
            'add_generation_prompt': True}


def rendered_context_prompt(value, source, direction, background):
    require(type(value) is dict and set(value) == {'prompt'}, 'Invalid template response.')
    prompt = value['prompt']
    message = context_user_prompt(source, direction, background)
    require(type(prompt) is str and 0 < len(prompt.encode('utf-8')) <= MAX_TEXT
            and prompt.count(message) == 1, 'The template did not retain the exact contextual message.')
    return prompt


TERMINOLOGY_ROUTE = '/translate-terminology-v1'

def validate_terminology(source, terms):
    """Exact, bounded, nonoverlapping phrase hints for one source fragment."""
    if type(terms) is not tuple or not 1 <= len(terms) <= 8:
        raise ValueError('Choose one to eight explicit terminology pairs.')
    spans = []
    for pair in terms:
        if type(pair) is not tuple or len(pair) != 2:
            raise ValueError('Each terminology pair must contain two strings.')
        left, right = pair
        for term in pair:
            if (type(term) is not str or not term or term != term.strip()
                    or not term.isprintable() or len(term.encode('utf-8')) > 160
                    or any(marker in term for marker in ('[Background Information]', '[Source Text]', '<|', ' translates to '))):
                raise ValueError('Invalid bounded terminology phrase.')
        start = source.find(left)
        if start < 0 or source.find(left, start + 1) >= 0 or len(left) >= len(source) // 2:
            raise ValueError('Use a unique, source-proven phrase, not a complete reference.')
        end = start + len(left)
        if any(start < b and a < end for a, b in spans):
            raise ValueError('Use nonoverlapping terminology phrases.')
        spans.append((start, end))
    if len(json.dumps(terms, ensure_ascii=False, separators=(',', ':')).encode('utf-8')) > 2048:
        raise ValueError('Terminology exceeds its UTF-8 allowance.')


def terminology_user_prompt(source, direction, terms):
    user_prompt(source, direction)
    require(not any(marker in source for marker in (*_CONTEXT_MARKERS, '<|')),
            'Source contains a reserved terminology delimiter.')
    validate_terminology(source, terms)
    target = 'Ukrainian' if direction == 'en-uk' else 'English'
    return ('Reference the following translations:\n'
            + '\n'.join(a + ' translates to ' + b for a, b in terms)
            + '\n\nTranslate the following text into ' + target
            + '. Note that you must ONLY output the translated result without any additional explanation:\n\n'
            + source)


def terminology_template_request(source, direction, terms):
    return {'messages': [{'role': 'user', 'content': terminology_user_prompt(source, direction, terms)}],
            'add_generation_prompt': True}


def rendered_terminology_prompt(value, source, direction, terms):
    require(type(value) is dict and set(value) == {'prompt'}, 'Invalid template response.')
    prompt = value['prompt']
    message = terminology_user_prompt(source, direction, terms)
    require(type(prompt) is str and 0 < len(prompt.encode('utf-8')) <= MAX_TEXT
            and prompt.count(message) == 1, 'The template did not retain the exact terminology message.')
    return prompt


def token_ids(value):
    require(type(value) is dict and set(value) == {'tokens'}, 'Invalid tokenizer response.')
    ids = value['tokens']
    require(type(ids) is list and 0 < len(ids) <= CONTEXT - MAX_OUTPUT
            and all(type(item) is int and 0 <= item < 2**31 for item in ids),
            'The complete prompt and fixed 4096 output budget must fit without truncation.')
    return ids


def completion_request(ids):
    token_ids({'tokens': ids})
    return {**SETTINGS, 'samplers': list(SETTINGS['samplers']), 'prompt': list(ids),
            'cache_prompt': False, 'return_tokens': True,
            'stop': [], 'n_cmpl': 1, 'id_slot': 0}


def _number_same(actual, expected):
    if type(expected) in (int, float) and type(expected) is not bool:
        return type(actual) in (int, float) and math.isfinite(actual) and math.isclose(
            actual, expected, rel_tol=1e-6, abs_tol=1e-7)
    return type(actual) is type(expected) and actual == expected


def complete_response(value, ids):
    require(type(value) is dict and set(value) == COMPLETION_FIELDS,
            'Incomplete or unexpected native completion response.')
    require(value['index'] == 0 and type(value['index']) is int
            and value['id_slot'] == 0 and type(value['id_slot']) is int
            and value['model'] == ALIAS, 'Wrong local translator completion identity.')
    require(value['stop'] is True and value['stop_type'] == 'eos'
            and value['truncated'] is False and value['stopping_word'] == '',
            'The actual generation did not end at EOS without truncation.')
    require(type(value['tokens_evaluated']) is int and value['tokens_evaluated'] == len(ids)
            and type(value['tokens_predicted']) is int
            and 0 < value['tokens_predicted'] < MAX_OUTPUT,
            'Native token accounting exceeds the admitted complete context.')
    require(type(value['tokens']) is list
            and len(value['tokens']) <= value['tokens_predicted']
            and all(type(item) is int and 0 <= item < 2**31 for item in value['tokens']),
            'Invalid generated token evidence.')
    settings = value['generation_settings']
    require(type(settings) is dict and all(
        key in settings and _number_same(settings[key], expected)
        for key, expected in SETTINGS.items()), 'Actual generation settings changed.')
    require(settings.get('max_tokens') == MAX_OUTPUT and type(settings.get('max_tokens')) is int,
            'Native maximum output budget changed.')
    text = value['content']
    require(type(text) is str and bool(text.strip()) and '\0' not in text
            and len(text.encode('utf-8')) <= MAX_TEXT, 'Invalid or empty model output.')
    require(type(value['prompt']) is str and len(value['prompt'].encode('utf-8')) <= MAX_TEXT
            and type(value['has_new_line']) is bool and type(value['timings']) is dict
            and type(value['tokens_cached']) is int and value['tokens_cached'] >= 0,
            'Invalid retained native completion evidence.')
    # Deliberately retain the raw text, including terminology/grammar/refusals.
    # No trimming, post-editing, reference match or automatic quality promotion.
    return text


def portable_name(name):
    require(type(name) is str and name and '\\' not in name and ':' not in name
            and '\0' not in name and not name.startswith('/'), 'Unsafe archive path.')
    path = PurePosixPath(name)
    require(str(path) == name and len(path.parts) <= 12 and len(name) <= 240,
            'Noncanonical archive path.')
    for part in path.parts:
        require(part not in ('.', '..') and part == part.rstrip(' .')
                and not re.search(r'[\x00-\x1f<>:"|?*]', part)
                and not re.fullmatch(r'(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?', part),
                'Nonportable archive path.')
    return path


def archive_members(archive):
    members = archive.infolist()
    require(0 < len(members) <= 1024, 'Native archive entry bound.')
    seen, files, total = set(), [], 0
    for info in members:
        name = info.filename[:-1] if info.is_dir() else info.filename
        path = portable_name(name)
        key = str(path).casefold()
        require(key not in seen, 'Duplicate or case-aliased native archive entry.')
        seen.add(key)
        kind = stat.S_IFMT(info.external_attr >> 16)
        require(not info.flag_bits & 1 and kind in (0, stat.S_IFREG, stat.S_IFDIR)
                and not (info.external_attr & 0x400), 'Special/encrypted native archive entry.')
        if info.is_dir():
            require(kind in (0, stat.S_IFDIR) and info.file_size == 0, 'Invalid archive directory.')
            continue
        require(kind in (0, stat.S_IFREG) and 0 <= info.file_size <= 128 * 1024**2,
                'Native archive file bound.')
        total += info.file_size
        require(total <= 512 * 1024**2, 'Native archive expanded byte bound.')
        files.append(info)
    require(sum(PurePosixPath(info.filename).name == 'llama-server.exe' for info in files) == 1,
            'The exact native archive must contain one server executable.')
    # Also reject file/ancestor aliases, without depending on archive entry order.
    file_keys = {info.filename.casefold() for info in files}
    for info in members:
        path = PurePosixPath(info.filename.rstrip('/'))
        require(not any(str(parent).casefold() in file_keys
                        for parent in path.parents if str(parent) != '.'),
                'Archive file shadows a directory.')
    return files


def metadata_identity(raw, raw_files):
    document = strict_json(raw)
    require(document.get('id') == MODEL_REPOSITORY and document.get('sha') == MODEL_REVISION,
            'Official model metadata revision mismatch.')
    siblings = document.get('siblings')
    require(type(siblings) is list and len(siblings) <= 256, 'Model metadata inventory bound.')
    selected = {}
    for row in siblings:
        require(type(row) is dict and type(row.get('rfilename')) is str, 'Invalid official file row.')
        name = row['rfilename']
        require(name not in selected, 'Duplicate official metadata row.')
        selected[name] = row
    model = selected.get(MODEL_NAME, {})
    lfs = model.get('lfs', {})
    require(model.get('size') == MODEL_BYTES and lfs.get('size') == MODEL_BYTES
            and lfs.get('sha256') == MODEL_SHA256, 'Official immutable weight identity changed.')
    require(set(raw_files) == {'README.md', 'LICENSE.txt'}, 'Original model notices missing.')
    result = {}
    for name, data in raw_files.items():
        row = selected.get(name, {})
        require(type(row.get('size')) is int and 0 < row['size'] <= 512 * 1024
                and len(data) == row['size'] and blob_id(data) == row.get('blobId'),
                'Immutable notice differs from official Git bytes.')
        data.decode('utf-8')
        result[name] = {'bytes': len(data), 'sha256': digest(data), 'git_blob': blob_id(data)}
    return result
