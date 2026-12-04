"""Bounded stdlib-only GGUF metadata admission after whole-file authentication.

No tensor is executed or deserialized. The caller retains the authenticated
reader throughout this inspection and all later native process settlement.
"""
from __future__ import annotations

from hashlib import sha256
import math
import re
import struct

import res09_hymt2_protocol as wire

MAX_HEADER = 64 * 1024**2
MAX_STRING = 512 * 1024
MAX_KEYS = 512
MAX_ARRAY = 400_000
MAX_TENSORS = 8192
FORMATS = {0: 'B', 1: 'b', 2: 'H', 3: 'h', 4: 'I', 5: 'i',
           6: 'f', 7: 'B', 10: 'Q', 11: 'q', 12: 'd'}


# Exact b6099 llama-vocab.cpp text rules; entries are read from the whole model.
EOG_TEXT = frozenset(('<|eot_id|>', '<|im_end|>', '<|end|>', '<|return|>', '<|call|>',
    '<end_of_turn>', '<|endoftext|>', '<|eom_id|>', '<EOT>', '_<EOT>',
    '<|end_of_text|>', '<end_of_utterance>'))
ROLE_TEXT = {
    'eot': frozenset(('<|eot_id|>', '<|im_end|>', '<|end|>', '<end_of_turn>',
        '<|endoftext|>', '<EOT>', '_<EOT>', '<｜end▁of▁sentence｜>', '<end_of_utterance>')),
    'eom': frozenset(('<|eom_id|>',)),
    'fim_pad': frozenset(('<|fim_pad|>', '<fim-pad>', '<fim_pad>', '<PAD>')),
    'fim_rep': frozenset(('<|fim_repo|>', '<|repo_name|>', '<fim-repo>', '<REPO>', '<reponame>')),
    'fim_sep': frozenset(('<|file_sep|>',)),
}
ROLE_KEYS = {name: 'tokenizer.ggml.' + name + '_token_id'
             for name in ('bos', 'eos', 'eot', 'eom', 'fim_pad', 'fim_rep', 'fim_sep')}
ACTUAL_PIECES = {'<|startoftext|>': 127958, '<|eos|>': 127960,
                '<|extra_0|>': 127962, '<|extra_4|>': 127966,
                '<|endoftext|>': 127957, '<|extra_5|>': 127967}
OBSERVED_PIECES = frozenset(ACTUAL_PIECES) | EOG_TEXT | frozenset().union(*ROLE_TEXT.values())
TEMPLATE_SHA256 = '788ac16c5d7bfefc28655928ad524c8f378a44cb24d24fb125d6a5859b167677'
# Exact raw roles observed in the whole-file-authenticated fixed Q8_0 artifact.
# Only the loaded EOS is corrected; its declared EOT is never replaced.
FIXED_DECLARED_ROLES = {
    'bos': {'id': 127958, 'piece': '<|startoftext|>'},
    'eos': {'id': 3, 'piece': '$'},
    'eot': {'id': 127960, 'piece': '<|eos|>'},
}
EOS_OVERRIDE = 'tokenizer.ggml.eos_token_id=int:127967'


class Reader:
    def __init__(self, stream, file_size, cancelled):
        if type(file_size) is not int or file_size < 24:
            raise ValueError('Invalid authenticated GGUF size.')
        self.stream, self.size, self.cancelled, self.position = stream, file_size, cancelled, 0
        stream.seek(0)

    def read(self, length):
        if self.cancelled():
            raise InterruptedError('GGUF metadata observation cancelled.')
        if (type(length) is not int or length < 0 or self.position + length > self.size
                or self.position + length > MAX_HEADER):
            raise ValueError('GGUF metadata exceeds its authenticated/header bound.')
        raw = self.stream.read(length)
        if len(raw) != length:
            raise ValueError('Truncated GGUF metadata.')
        self.position += length
        return raw

    def number(self, code):
        return struct.unpack('<' + code, self.read(struct.calcsize('<' + code)))[0]

    def string(self, maximum=MAX_STRING):
        length = self.number('Q')
        if length > maximum:
            raise ValueError('An inert GGUF string exceeds its byte allowance.')
        try:
            return self.read(length).decode('utf-8', errors='strict')
        except UnicodeError as exc:
            raise ValueError('GGUF metadata contains invalid UTF-8.') from exc

    def scalar(self, kind):
        if kind == 8:
            return self.string()
        if kind not in FORMATS:
            raise ValueError('Unsupported GGUF scalar type.')
        result = self.number(FORMATS[kind])
        if kind == 7:
            if result not in (0, 1):
                raise ValueError('Noncanonical GGUF boolean.')
            return bool(result)
        if kind in (6, 12) and not math.isfinite(result):
            raise ValueError('Nonfinite GGUF metadata.')
        return result


def inspect(stream, file_size, *, cancelled=lambda: False):
    reader = Reader(stream, file_size, cancelled)
    if reader.read(4) != b'GGUF' or reader.number('I') != 3:
        raise ValueError('The admitted model is not a supported little-endian GGUF v3 file.')
    tensors, count = reader.number('Q'), reader.number('Q')
    if not 0 < tensors <= MAX_TENSORS or not 0 < count <= MAX_KEYS:
        raise ValueError('The GGUF metadata/tensor inventory exceeds its allowance.')
    metadata, arrays, control, vocabulary_size = {}, {}, {}, None
    vocabulary, named_tokens = [], {}
    for _ in range(count):
        key = reader.string(256)
        if not key or '\x00' in key or key in metadata or key in arrays:
            raise ValueError('Duplicate or invalid GGUF metadata key.')
        kind = reader.number('I')
        if kind != 9:
            metadata[key] = reader.scalar(kind)
            continue
        element, length = reader.number('I'), reader.number('Q')
        if element == 9 or element not in (*FORMATS, 8) or length > MAX_ARRAY:
            raise ValueError('Unsupported or oversized GGUF metadata array.')
        digest = sha256()
        if key == 'tokenizer.ggml.tokens' and (element != 8 or not 4 <= length <= MAX_ARRAY):
            raise ValueError('The actual tokenizer vocabulary is not a bounded string array.')
        for index in range(length):
            value = reader.scalar(element)
            # Canonical inert observation; this is not the original asset hash.
            digest.update(wire.encode(value))
            digest.update(b'\n')
            if key == 'tokenizer.ggml.tokens':
                vocabulary.append(value)
                if value in OBSERVED_PIECES:
                    if value in named_tokens:
                        raise ValueError('A native control/EOG token occurs at multiple vocabulary IDs.')
                    named_tokens[value] = index
                if value in wire.CONTROL_PIECES:
                    control[value] = index
        arrays[key] = {'element_type': element, 'count': length,
                       'observed_jsonl_sha256': digest.hexdigest()}
        if key == 'tokenizer.ggml.tokens':
            vocabulary_size = length
    # Parse the bounded tensor directory without reading or executing tensor data.
    names, tensor_rows = set(), []
    for _ in range(tensors):
        name = reader.string(256)
        dimensions = reader.number('I')
        if not name or name in names or '\x00' in name or not 1 <= dimensions <= 4:
            raise ValueError('Invalid GGUF tensor directory identity or shape.')
        names.add(name)
        shape = [reader.number('Q') for _ in range(dimensions)]
        kind, offset = reader.number('I'), reader.number('Q')
        if any(not 0 < axis <= 2**32 for axis in shape) or offset >= file_size:
            raise ValueError('GGUF tensor shape or offset exceeds the authenticated file.')
        tensor_rows.append({'name': name, 'shape': shape, 'type': kind, 'offset': offset})
    alignment = metadata.get('general.alignment', 32)
    if type(alignment) is not int or not 1 <= alignment <= 4096 or alignment & (alignment - 1):
        raise ValueError('Invalid GGUF alignment.')
    data_start = (reader.position + alignment - 1) // alignment * alignment
    if data_start >= file_size or any(row['offset'] % alignment or
                                     data_start + row['offset'] >= file_size for row in tensor_rows):
        raise ValueError('GGUF tensor offsets do not fit the authenticated payload.')
    template = metadata.get('tokenizer.chat_template')
    declared = {}
    for role, key in ROLE_KEYS.items():
        if key in metadata:
            token = metadata[key]
            declared[role] = {'id': token, 'piece': vocabulary[token] if
                type(token) is int and 0 <= token < len(vocabulary) else None}
    reader.stream.seek(0)
    return {'schema': 'res09-hymt2-gguf-observation/1',
            'architecture': metadata.get('general.architecture'), 'tensor_count': tensors,
            'metadata_count': count, 'metadata_bytes': data_start,
            'vocabulary_size': vocabulary_size, 'control_ids': control,
            'named_runtime_tokens': named_tokens, 'declared_runtime_roles': declared,
            'add_bos_token': metadata.get('tokenizer.ggml.add_bos_token'),
            'add_eos_token': metadata.get('tokenizer.ggml.add_eos_token'),
            'metadata': metadata, 'arrays': arrays,
            'tensor_directory_sha256': wire.digest(wire.encode(tensor_rows)),
            'qk_norm_tensors': sorted(name for name in names if re.fullmatch(
                r'blk\.[0-9]+\.attn_[qk]_norm\.weight', name)),
            'kv_tensors': sorted(name for name in names if re.fullmatch(
                r'blk\.[0-9]+\.attn_[kv]\.weight', name)),
            'embedded_template_sha256': (wire.digest(template.encode('utf-8'))
                                         if type(template) is str else None),
            'embedded_template_execution': 'NEVER',
            'tensor_execution': 'NOT_RUN'}



def admit(observed):
    if type(observed) is not dict or observed.get('schema') != 'res09-hymt2-gguf-observation/1':
        raise ValueError('Invalid retained Hy-MT2 GGUF observation.')
    metadata, control = observed.get('metadata'), observed.get('control_ids')
    named = observed.get('named_runtime_tokens')
    if any(type(value) is not dict for value in (metadata, control, named)):
        raise ValueError('The actual header/vocabulary/control inventory is missing.')
    expected = {'general.architecture': 'hunyuan-dense', 'general.file_type': 7,
        'hunyuan-dense.block_count': 32, 'hunyuan-dense.embedding_length': 4096,
        'hunyuan-dense.feed_forward_length': 14336, 'hunyuan-dense.attention.head_count': 32,
        'hunyuan-dense.attention.head_count_kv': 8, 'hunyuan-dense.context_length': 262144,
        'tokenizer.ggml.model': 'gpt2', 'tokenizer.ggml.bos_token_id': 127958,
        'tokenizer.ggml.eos_token_id': 3, 'tokenizer.ggml.eot_token_id': 127960}
    if any(type(metadata.get(key)) is not type(value) or metadata[key] != value
           for key, value in expected.items()):
        raise ValueError('The actual dense Q8_0 header differs from the fixed artifact and pinned official architecture.')
    if (type(observed.get('vocabulary_size')) is not int
            or observed['vocabulary_size'] != 128167
            or control != {piece: ACTUAL_PIECES[piece] for piece in wire.CONTROL_PIECES}
            or any(type(value) is not int for value in control.values())
            or any(type(named.get(piece)) is not int or named[piece] != token
                   for piece, token in ACTUAL_PIECES.items())
            or any(type(piece) is not str or piece not in OBSERVED_PIECES
                   or type(token) is not int or not 0 <= token < 128167
                   for piece, token in named.items())
            or len(set(named.values())) != len(named)):
        raise ValueError('The authenticated GGUF token IDs differ from original official metadata.')
    template = metadata.get('tokenizer.chat_template')
    if (type(template) is not str or wire.digest(template.encode('utf-8')) != TEMPLATE_SHA256
            or observed.get('embedded_template_sha256') != TEMPLATE_SHA256):
        raise ValueError('The exact original official chat template is not present in the GGUF.')
    for key in ('tokenizer.ggml.add_bos_token', 'tokenizer.ggml.add_eos_token'):
        if key in metadata and type(metadata[key]) is not bool:
            raise ValueError('A native automatic-special-token declaration is not boolean.')
    for key in ('hunyuan-dense.attention.key_length', 'hunyuan-dense.attention.value_length'):
        if key in metadata and (type(metadata[key]) is not int or metadata[key] != 128):
            raise ValueError('A native attention head dimension differs from the official configuration.')
    for key, pattern in (('qk_norm_tensors', 'blk.{i}.attn_{role}_norm.weight'),
                         ('kv_tensors', 'blk.{i}.attn_{role}.weight')):
        roles = 'qk' if key == 'qk_norm_tensors' else 'kv'
        wanted = sorted(pattern.format(i=i, role=role) for i in range(32) for role in roles)
        if observed.get(key) != wanted:
            raise ValueError('Actual Q/K normalization or unshared K/V layer tensors are incomplete.')
    declared = observed.get('declared_runtime_roles')
    if type(declared) is not dict or set(declared) != {r for r, key in ROLE_KEYS.items() if key in metadata}:
        raise ValueError('A declared native special-token role was omitted or added.')
    for role, row in declared.items():
        if (type(row) is not dict or set(row) != {'id', 'piece'}
                or type(row['id']) is not int or not 0 <= row['id'] < 128167
                or row['id'] != metadata[ROLE_KEYS[role]]
                or type(row['piece']) is not str or not row['piece'] or '\x00' in row['piece']):
            raise ValueError('A declared native token ID lacks its actual vocabulary string.')
    if declared != FIXED_DECLARED_ROLES:
        raise ValueError('The fixed raw BOS/EOS/EOT bindings changed or another native role was declared.')
    return observed


def effective_tokens(observed):
    """Keep exact raw roles, correcting only loaded EOS for this fixed artifact."""
    admit(observed)
    named, declared = observed['named_runtime_tokens'], observed['declared_runtime_roles']
    roles = {role: dict(row) for role, row in declared.items()}
    for role, pieces in ROLE_TEXT.items():
        if role in roles:
            continue
        matches = [{'id': token, 'piece': piece} for piece, token in named.items() if piece in pieces]
        if len(matches) > 1:
            raise ValueError('The native unordered special-role heuristic would be ambiguous.')
        if matches:
            roles[role] = matches[0]
    def end_tokens(current):
        result = {token: piece for piece, token in named.items() if piece in EOG_TEXT}
        for role in ('eos', 'eot', 'eom', 'fim_pad', 'fim_rep', 'fim_sep'):
            if role in current:
                row = current[role]
                if row['id'] in result and result[row['id']] != row['piece']:
                    raise ValueError('A native EOG ID has inconsistent vocabulary strings.')
                result[row['id']] = row['piece']
        # Exact pinned GPT-OSS exception, only if the actual vocabulary contains both.
        if '<|return|>' in named and '<|call|>' in named and '<|end|>' in named:
            result.pop(named['<|end|>'], None)
        return result
    before = end_tokens(roles)
    # The raw fixed artifact incorrectly declares ordinary '$' as EOS. Preserve
    # its existing EOT=<|eos|> and use EOS for generation_config's second stop ID.
    overrides = [EOS_OVERRIDE]
    roles['eos'] = {'id': 127967, 'piece': '<|extra_5|>'}
    effective = end_tokens(roles)
    if (effective.get(127960) != '<|eos|>' or effective.get(127967) != '<|extra_5|>'
            or 3 in effective or roles['eot'] != declared['eot']):
        raise ValueError('The corrected native EOG set or preserved original EOT is inconsistent.')
    return {'schema': 'res09-hymt2-effective-native-tokens/1',
        'original_declared_roles': declared,
        'effective_roles': {role: roles.get(role) for role in ('bos', 'eos', 'eot', 'eom')},
        'native_eog_before_override': [{'id': token, 'piece': before[token]} for token in sorted(before)],
        'effective_eog': [{'id': token, 'piece': effective[token]} for token in sorted(effective)],
        'argv_overrides': overrides,
        'role_correction': {'key': 'tokenizer.ggml.eos_token_id',
            'original_eos': dict(declared['eos']), 'effective_eos': dict(roles['eos']),
            'preserved_eot': dict(declared['eot']), 'base_config_eos_id': 127960,
            'generation_config_eos_ids': [127960, 127967]},
        'source': 'fixed observed artifact roles, b6099 role/EOG rules and original generation_config.json',
        'header_rewritten': False, 'loaded_observation': 'REQUIRED_BEFORE_FIRST_REQUEST'}


def loaded_tokens(raw, expected):
    """Admit effective print_info lines, never the raw metadata dump."""
    if type(raw) is not bytes or len(raw) > 2 * 4 * 1024**2 + 1:
        raise ValueError('The retained native token log exceeds its fixed allowance.')
    roles, eog = {}, []
    for line in raw.splitlines():
        match = re.search(br"\bprint_info: (BOS|EOS|EOT|EOM|EOG) token\s+=\s+([0-9]+) '([^'\r\n]+)'$", line)
        if not match:
            continue
        role, token, piece = (match.group(1).decode('ascii').lower(), int(match.group(2)),
                              match.group(3).decode('utf-8', errors='strict'))
        row = {'id': token, 'piece': piece}
        if role == 'eog':
            if row in eog or any(item['id'] == token for item in eog):
                raise ValueError('A loaded native EOG identity is duplicated.')
            eog.append(row)
        elif role in roles:
            raise ValueError('A loaded native special-token role is duplicated.')
        else:
            roles[role] = row
    wanted_roles = {role: row for role, row in expected['effective_roles'].items() if row is not None}
    if roles != wanted_roles or sorted(eog, key=lambda row: row['id']) != expected['effective_eog']:
        raise ValueError('Actual loaded native BOS/EOS/EOT/EOM/EOG differ from the admitted effective token plan.')
    return {'roles': roles, 'eog': sorted(eog, key=lambda row: row['id']),
            'original_log_sha256': wire.digest(raw), 'original_log_bytes': len(raw),
            'authority': 'actual owned b6099 print_info effective loaded vocabulary'}
