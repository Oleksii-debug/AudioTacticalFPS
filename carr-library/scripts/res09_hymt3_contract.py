"""Fixed public Hy-MT3 diagnostic protocol. No product adapter or quality verdict."""
from __future__ import annotations

from collections import Counter
from hashlib import sha1, sha256
import json
import math
from pathlib import PurePosixPath
import re
import stat

MODEL_REPOSITORY = 'tencent/Hy-MT3-1.8B-GGUF'
MODEL_REVISION = '02969629feae5b30a9c084179517a5de188f8862'
MODEL_NAME = 'Hy-MT3-1.8B-Q8_0.gguf'
MODEL_BYTES = 1908528448
MODEL_SHA256 = '03e246991a57d31fe01ac203331e032eabd327ffd0098e570411b811f6119af8'
RUNTIME_NAME = 'llama-b12774-bin-win-cpu-x64.zip'
RUNTIME_BYTES = 25288075
RUNTIME_SHA256 = '44b70b20f3374eec3d16a002beceefef33cc3565678caeb3eea5f6cacba61836'
RUNTIME_SOURCE = '171527522610996f5f0acf12334e185156ca8f44'
RUNTIME_LICENSE_SHA256 = '94f29bbed6a22c35b992c5c6ebf0e7c92f13b836b90f36f461c9cf2f0f1d010d'
RUNTIME_LICENSE_GIT = 'e7dca554bcb802f98408383a864404e3aa4eacca'
CORPUS_SHA256 = 'fd9a38663fd671b240f606bba54e192ff633ede17a1d8052da71e4ae3bd0ea39'
CORPUS_BYTES = 55741
ALIAS = 'hy-mt3-1.8b-q8_0-diagnostic'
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


def frozen_cases(raw):
    require(len(raw) == CORPUS_BYTES and digest(raw) == CORPUS_SHA256,
            'The entire pre-output 96-case corpus must remain unchanged.')
    document = strict_json(raw)
    require(document['schema'] == 'resonance.hy-mt3-public-cases/1'
            and document['frozen_before_model_execution'] is True
            and document['source_only_prompt'] is True, 'Wrong corpus contract.')
    rows = document['cases']
    require(type(rows) is list and len(rows) == 96, 'Exactly 96 cases are required.')
    keys, counts = set(), Counter()
    for row in rows:
        require(type(row) is dict and set(row) == {
            'population', 'id', 'direction', 'source', 'reference',
            'source_sha256', 'reference_sha256', 'checklist'}, 'Case fields changed.')
        key = (row['population'], row['id'], row['direction'])
        require(key not in keys and row['direction'] in ('en-uk', 'uk-en'), 'Case identity changed.')
        keys.add(key)
        counts[row['population']] += 1
        counts[row['direction']] += 1
        for field in ('source', 'reference'):
            text = row[field]
            require(type(text) is str and text and '\0' not in text
                    and len(text.encode('utf-8')) <= 16384
                    and digest(text.encode('utf-8')) == row[field + '_sha256'],
                    'Source or reference bytes changed.')
        require(type(row['checklist']) is str, 'Invalid review-only checklist.')
    require(counts == {'frozen64': 64, 'holdout16': 16, 'fresh16': 16,
                       'en-uk': 48, 'uk-en': 48}, 'Corpus populations changed.')
    return rows


def user_prompt(source, direction):
    require(type(source) is str and source and '\0' not in source
            and len(source.encode('utf-8')) <= 16384, 'Invalid source text.')
    require(direction in ('en-uk', 'uk-en'), 'Unsupported diagnostic direction.')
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
            and value['model'] == ALIAS, 'Wrong diagnostic completion identity.')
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
