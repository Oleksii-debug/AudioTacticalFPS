"""Fixed Hy-MT3 native admission after authenticated inert GGUF observation.

The unchanged c49a parser owns geometry. This adapter scans every vocabulary
entry from the same borrowed reader and applies the explicitly reviewed absent
EOM mapping. It never changes the GGUF, imports a runtime or executes a tensor.
"""
from __future__ import annotations

from hashlib import sha256
import json
import math
import re
import struct

from . import translation_hymt3_gguf as inert

MODEL_BYTES = 8725748608
MODEL_SHA256 = 'f116ef733c802630375183ba5f6c8f92506f2d354ed708f5b2b9efb7cf621849'
HEADER_SHA256 = '2005e270ece3c66aa400ef8de7a42e5294d7cbccf1677df264d009a0a9b7f087'
DIRECTORY_SHA256 = '83920c590a80e2da0a5da97c558a4f6a3efb911adb1235f6b2af448b28b23d5e'
HEADER_BYTES = 7519104
RAW_PROOF = '7c90921ad6f6f63fbb6dddcc002ae29d83e143b2'
ROOT_INERT_ACCEPTANCE = '3b2147045f9c0bea3cdbb85dc8c7026d4006e042'
EOM_OVERRIDE = 'tokenizer.ggml.eom_token_id=int:127967'
RECIPE_LABEL = 'Hy3 README sampling + HF dual-EOS via absent-EOM mapping'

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

EXPECTED_METADATA = json.loads(r'''{"general.architecture":"hunyuan-dense","general.basename":"Hy-MT3","general.file_type":7,"general.name":"Hy MT3 7B","general.quantization_version":2,"general.sampling.penalty_repeat":1.0499999523162842,"general.sampling.temp":0.699999988079071,"general.sampling.top_k":20,"general.sampling.top_p":0.800000011920929,"general.size_label":"7B","general.type":"model","hunyuan-dense.attention.head_count":32,"hunyuan-dense.attention.head_count_kv":8,"hunyuan-dense.attention.key_length":128,"hunyuan-dense.attention.layer_norm_rms_epsilon":0.000009999999747378752,"hunyuan-dense.attention.value_length":128,"hunyuan-dense.block_count":32,"hunyuan-dense.context_length":262144,"hunyuan-dense.embedding_length":4096,"hunyuan-dense.feed_forward_length":14336,"hunyuan-dense.rope.freq_base":11158840,"hunyuan-dense.rope.scaling.factor":1,"hunyuan-dense.rope.scaling.original_context_length":262144,"hunyuan-dense.rope.scaling.type":"none","tokenizer.chat_template":"{% set ns = namespace(has_head=true) %}{% set loop_messages = messages %}{% for message in loop_messages %}{% set content = message['content'] %}{% if loop.index0 == 0 %}{% if content == '' %}{% set ns.has_head = false %}{% elif message['role'] == 'system' %}{% set content = '<|startoftext|>' + content + '<|extra_4|>' %}{% endif %}{% endif %}{% if message['role'] == 'user' %}{% if loop.index0 == 1 and ns.has_head %}{% set content = content + '<|extra_0|>' %}{% else %}{% set content = '<|startoftext|>' + content + '<|extra_0|>' %}{% endif %}{% elif message['role'] == 'assistant' %}{% set content = content + '<|eos|>' %}{% endif %}{{ content }}{% endfor %}","tokenizer.ggml.add_bos_token":false,"tokenizer.ggml.add_eos_token":false,"tokenizer.ggml.bos_token_id":127958,"tokenizer.ggml.clean_spaces":true,"tokenizer.ggml.eos_token_id":127960,"tokenizer.ggml.eot_token_id":127960,"tokenizer.ggml.model":"gpt2","tokenizer.ggml.padding_token_id":127961,"tokenizer.ggml.pre":"hunyuan","tokenizer.ggml.seperator_token_id":127962}''')
EXPECTED_SCALAR_TYPES = json.loads(r'''{"general.architecture":8,"general.basename":8,"general.file_type":4,"general.name":8,"general.quantization_version":4,"general.sampling.penalty_repeat":6,"general.sampling.temp":6,"general.sampling.top_k":5,"general.sampling.top_p":6,"general.size_label":8,"general.type":8,"hunyuan-dense.attention.head_count":4,"hunyuan-dense.attention.head_count_kv":4,"hunyuan-dense.attention.key_length":4,"hunyuan-dense.attention.layer_norm_rms_epsilon":6,"hunyuan-dense.attention.value_length":4,"hunyuan-dense.block_count":4,"hunyuan-dense.context_length":4,"hunyuan-dense.embedding_length":4,"hunyuan-dense.feed_forward_length":4,"hunyuan-dense.rope.freq_base":6,"hunyuan-dense.rope.scaling.factor":6,"hunyuan-dense.rope.scaling.original_context_length":4,"hunyuan-dense.rope.scaling.type":8,"tokenizer.chat_template":8,"tokenizer.ggml.add_bos_token":7,"tokenizer.ggml.add_eos_token":7,"tokenizer.ggml.bos_token_id":4,"tokenizer.ggml.clean_spaces":7,"tokenizer.ggml.eos_token_id":4,"tokenizer.ggml.eot_token_id":4,"tokenizer.ggml.model":8,"tokenizer.ggml.padding_token_id":4,"tokenizer.ggml.pre":8,"tokenizer.ggml.seperator_token_id":4}''')
EXPECTED_ARRAYS = json.loads(r'''{"tokenizer.ggml.merges":{"count":264306,"element_type":8,"observed_jsonl_sha256":"aa36635e0c57b928cf356c111d5b9742497b3b22285093956ca885081f53c3c6","raw_values_bytes":4882343,"raw_values_offset":2614762,"raw_values_sha256":"1b18720f316f5cf37e64956aeaa63b149895006d3f155f3ee1e46b52e2f21d78"},"tokenizer.ggml.token_type":{"count":128167,"element_type":5,"observed_jsonl_sha256":"e9dd92c18656c79a9f14dea7a7d6b8b54ed6781186f6e058d5225c7aba4f78d4","raw_values_bytes":512668,"raw_values_offset":2102049,"raw_values_sha256":"2bf78ed86da59c0fe56fdacffd0cdf4c577b9abf2839a27715a44a720f96d293"},"tokenizer.ggml.tokens":{"count":128167,"element_type":8,"observed_jsonl_sha256":"1d1c78344e207d2a34c3521458b758dcbd4c91072f0a9f45e3496e1cb59f39b1","raw_values_bytes":2100808,"raw_values_offset":1192,"raw_values_sha256":"0cd9df8065228d1ab5023f6f765f405bb90ef090af84e379a5b18c32abc91a44"}}''')
for _key, _kind in EXPECTED_SCALAR_TYPES.items():
    if _kind in (6, 12):
        EXPECTED_METADATA[_key] = float(EXPECTED_METADATA[_key])
FIXED_DECLARED_ROLES = {
    'bos': {'id': 127958, 'piece': '<|startoftext|>'},
    'eos': {'id': 127960, 'piece': '<|eos|>'},
    'eot': {'id': 127960, 'piece': '<|eos|>'},
}
CONTROL_IDS = {piece: ACTUAL_PIECES[piece] for piece in
               ('<|startoftext|>', '<|eos|>', '<|extra_0|>', '<|extra_4|>')}


def require(value, message):
    if not value:
        raise ValueError(message)


def same(actual, expected):
    """Unlike Python ==, never equate bool/int or int/float identities."""
    if type(actual) is not type(expected):
        return False
    if type(expected) is dict:
        return set(actual) == set(expected) and all(same(actual[k], v) for k, v in expected.items())
    if type(expected) is list:
        return len(actual) == len(expected) and all(same(a, b) for a, b in zip(actual, expected))
    return actual == expected


def checkpoint(cancelled):
    if cancelled():
        raise InterruptedError('Hy-MT3 vocabulary admission cancelled.')


def expected_tensors():
    result = {'output_norm.weight': ([4096], 0),
              'token_embd.weight': ([4096, 128167], 30)}
    layout = (
        ('attn_q.weight', [4096, 4096], 8), ('attn_k.weight', [4096, 1024], 30),
        ('attn_v.weight', [4096, 1024], 30), ('attn_output.weight', [4096, 4096], 8),
        ('attn_norm.weight', [4096], 0), ('attn_q_norm.weight', [128], 0),
        ('attn_k_norm.weight', [128], 0), ('ffn_norm.weight', [4096], 0),
        ('ffn_up.weight', [4096, 14336], 8), ('ffn_gate.weight', [4096, 14336], 8),
        ('ffn_down.weight', [14336, 4096], 8),
    )
    for i in range(32):
        for suffix, dimensions, kind in layout:
            result[f'blk.{i}.{suffix}'] = (dimensions, kind)
    return result


def admit_header(observed):
    require(type(observed) is dict, 'Require the complete fixed inert header.')
    for key, value in {
        'schema': 'resonance-hymt3-inert-gguf-observation/1',
        'gguf_version': 3, 'file_bytes': MODEL_BYTES, 'metadata_bytes': HEADER_BYTES,
        'architecture': 'hunyuan-dense', 'tensor_count': 354, 'metadata_count': 38,
        'vocabulary_size': 128167, 'header_sha256': HEADER_SHA256,
        'tensor_directory_sha256': DIRECTORY_SHA256, 'alignment': 32,
        'output_weight_declared': False, 'token_embedding_declared': True,
        'b6099_contiguous_directory': True, 'header_rewritten': False,
        'role_overrides': [], 'native_effective_eog': 'NOT_OBSERVED',
        'embedded_template_execution': 'NEVER', 'tensor_execution': 'NOT_RUN',
        'embedded_template_sha256': TEMPLATE_SHA256,
    }.items():
        require(same(observed.get(key), value), 'The authenticated fixed header changed: ' + key)
    require(same(observed.get('metadata'), EXPECTED_METADATA)
            and same(observed.get('scalar_types'), EXPECTED_SCALAR_TYPES)
            and same(observed.get('arrays'), EXPECTED_ARRAYS),
            'Actual metadata/scalar types/array identities differ from the accepted original.')
    # All209 HF-declared controls were compared to this exact GGUF in the inert
    # original. Retain every row, including extra_5, rather than just four markers.
    first = ('<|endoftext|>', '<|startoftext|>', '<|bos|>', '<|eos|>', '<|pad|>')
    controls = [dict(id=127957 + i, piece=first[i] if i < 5 else f'<|extra_{i - 5}|>',
                     token_type=3) for i in range(209)]
    require(same(observed.get('all209_control_observations'), controls),
            'The complete actual209 control identities changed.')
    roles = {}
    for role in inert.ROLE_NAMES:
        key = 'tokenizer.ggml.' + role + '_token_id'
        if key in EXPECTED_METADATA:
            token = EXPECTED_METADATA[key]
            roles[role] = dict(declaration='DECLARED', id=token,
                              piece=controls[token - 127957]['piece'], scalar_type=4, token_type=3)
        else:
            roles[role] = dict(declaration='ABSENT')
    require(same(observed.get('declared_runtime_roles'), roles),
            'An original native token role changed, including the required absent EOM.')
    rows = observed.get('tensor_directory')
    require(type(rows) is list and len(rows) == 354, 'The entire354-tensor directory is required.')
    wanted, seen, compact, end = expected_tensors(), set(), [], 0
    for index, row in enumerate(rows):
        require(type(row) is dict and row.get('name') in wanted and row['name'] not in seen,
                'A tensor name is missing, duplicated or unexpected.')
        name = row['name']
        dimensions, kind = wanted[name]
        require(same(row.get('dimensions'), dimensions) and same(row.get('type'), kind),
                'A fixed native tensor shape or type changed.')
        elements = math.prod(dimensions)
        type_name, block_elements, block_bytes = inert.LAYOUTS[kind]
        storage = elements // block_elements * block_bytes
        padded = (storage + 31) // 32 * 32
        expected = dict(index=index, name=name, type=kind, type_name=type_name,
            dimensions=dimensions, elements=elements, block_elements=block_elements,
            block_bytes=block_bytes, offset=end, absolute_offset=HEADER_BYTES + end,
            storage_bytes=storage, padded_bytes=padded, alignment_padding_bytes=padded - storage,
            b6099_expected_offset=end, b6099_contiguous_offset=True)
        require(same(row, expected), 'A complete tensor row/contiguous byte interval changed.')
        compact.append(dict(name=name, shape=dimensions, type=kind, offset=end))
        end += padded
        seen.add(name)
    require(seen == set(wanted) and HEADER_BYTES + end == MODEL_BYTES
            and sha256(inert.encode(compact)).hexdigest() == DIRECTORY_SHA256,
            'The complete original tensor-directory identity or file accounting changed.')
    require(same(observed.get('byte_accounting'), dict(file_bytes=MODEL_BYTES,
        header_bytes=HEADER_BYTES, tensor_storage_bytes=end, tensor_alignment_padding_bytes=0,
        inter_tensor_gap_bytes=0, inter_tensor_gaps=[], trailing_bytes=0, reconciled=True)),
        'The fixed complete file accounting changed.')
    return observed


def read_array(stream, row, *, cancelled=lambda: False):
    """Re-read one complete bounded array; preserve caller ownership and position."""
    require(type(row) is dict and type(row.get('raw_values_offset')) is int
            and type(row.get('raw_values_bytes')) is int
            and 0 <= row['raw_values_offset'] <= inert.MAX_HEADER
            and 0 <= row['raw_values_bytes'] <= inert.MAX_HEADER - row['raw_values_offset']
            and type(row.get('count')) is int and 0 <= row['count'] <= inert.MAX_ARRAY
            and type(row.get('element_type')) is int and row['element_type'] in (4, 5, 8),
            'A complete vocabulary-array range is invalid.')
    first, values, raw_digest, canonical, count = None, [], sha256(), sha256(), 0
    checkpoint(cancelled)
    original_position = stream.tell()
    def read(length):
        nonlocal count
        checkpoint(cancelled)
        require(type(length) is int and 0 <= length <= row['raw_values_bytes'] - count,
                'The vocabulary read would leave its fixed array interval.')
        block = stream.read(length)
        checkpoint(cancelled)
        require(type(block) is bytes and len(block) == length, 'Truncated vocabulary array.')
        raw_digest.update(block)
        count += length
        return block
    try:
        stream.seek(row['raw_values_offset'])
        for _ in range(row['count']):
            if row['element_type'] == 8:
                length = struct.unpack('<Q', read(8))[0]
                require(length <= inert.MAX_STRING, 'An actual vocabulary string is too long.')
                value = read(length).decode('utf-8', errors='strict')
            else:
                value = struct.unpack('<I' if row['element_type'] == 4 else '<i', read(4))[0]
            values.append(value)
            canonical.update(inert.encode(value) + b'\n')
        checkpoint(cancelled)
        require(count == row['raw_values_bytes']
                and raw_digest.hexdigest() == row.get('raw_values_sha256')
                and canonical.hexdigest() == row.get('observed_jsonl_sha256'),
                'The re-read complete vocabulary array differs from the original header.')
    except BaseException as error:
        first = error
    try:
        stream.seek(original_position)
    except BaseException as error:
        first = inert.retain(first, error, 'Borrowed vocabulary-reader position restore')
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    return values


def scan_vocabulary(stream, observed, *, cancelled=lambda: False):
    admit_header(observed)
    arrays = observed['arrays']
    vocabulary = read_array(stream, arrays['tokenizer.ggml.tokens'], cancelled=cancelled)
    types = read_array(stream, arrays['tokenizer.ggml.token_type'], cancelled=cancelled)
    require(len(vocabulary) == len(types) == 128167, 'The complete vocabulary/type lengths changed.')
    seen, named, special, empty = set(), {}, [], []
    for token, (piece, kind) in enumerate(zip(vocabulary, types)):
        checkpoint(cancelled)
        require(type(piece) is str and '\x00' not in piece
                and type(kind) is int and 0 <= kind <= 6, 'Invalid native vocabulary entry.')
        effective_piece = piece or f'[EMPTY_{token}]'  # Exact b6099 empty-token handling.
        require(effective_piece not in seen, 'Duplicate effective native vocabulary strings.')
        seen.add(effective_piece)
        if not piece:
            empty.append(token)
        if piece in OBSERVED_PIECES:
            named[piece] = token
        if kind in (2, 3, 4):  # Raw UNKNOWN/CONTROL/USER_DEFINED; later native heuristics are separate.
            special.append(token)
    checkpoint(cancelled)
    return dict(schema='res09-hymt3-whole-vocabulary-scan/1', complete=True,
        entries=len(vocabulary), unique_effective_pieces=len(seen),
        arrays={key: dict(arrays[key]) for key in
                ('tokenizer.ggml.tokens', 'tokenizer.ggml.token_type')},
        named_runtime_tokens=named, raw_special_token_ids=special, empty_token_ids=empty,
        native_rules_commit='25726898e855ec6dffba227f2233a63c57184036')


def inspect(stream, file_size, *, cancelled=lambda: False):
    first, result = None, None
    try:
        checkpoint(cancelled)
        result = inert.inspect(stream, file_size, cancelled=cancelled)
        admit_header(result)
        scan = scan_vocabulary(stream, result, cancelled=cancelled)
        result.update(control_ids=dict(CONTROL_IDS), named_runtime_tokens=scan['named_runtime_tokens'],
                      raw_special_token_ids=scan['raw_special_token_ids'], complete_vocabulary_scan=scan)
        admit(result)
        checkpoint(cancelled)
    except BaseException as error:
        first = error
    try:
        stream.seek(0)
    except BaseException as error:
        first = inert.retain(first, error, 'Borrowed Hy-MT3 model-reader rewind')
    if first is not None:
        raise first.with_traceback(first.__traceback__)
    return result


def admit(observed):
    admit_header(observed)
    named, scan = observed.get('named_runtime_tokens'), observed.get('complete_vocabulary_scan')
    require(type(named) is dict and type(scan) is dict, 'The complete native vocabulary scan is required.')
    require(same(observed.get('control_ids'), CONTROL_IDS)
            and all(type(token) is int and named.get(piece) == token
                    for piece, token in ACTUAL_PIECES.items())
            and all(type(piece) is str and piece in OBSERVED_PIECES
                    and type(token) is int and 0 <= token < 128167 for piece, token in named.items())
            and len(set(named.values())) == len(named), 'The complete named token identities changed.')
    special, empty = observed.get('raw_special_token_ids'), scan.get('empty_token_ids')
    for ids in (special, empty):
        require(type(ids) is list and all(type(i) is int and 0 <= i < 128167 for i in ids)
                and ids == sorted(set(ids)), 'A complete native token-class inventory is invalid.')
    require(set(range(127957, 128166)).issubset(special),
            'An original HF special token disappeared from the raw special inventory.')
    require(same(scan, dict(schema='res09-hymt3-whole-vocabulary-scan/1', complete=True,
        entries=128167, unique_effective_pieces=128167,
        arrays={key: dict(EXPECTED_ARRAYS[key]) for key in
                ('tokenizer.ggml.tokens', 'tokenizer.ggml.token_type')},
        named_runtime_tokens=named, raw_special_token_ids=special, empty_token_ids=empty,
        native_rules_commit='25726898e855ec6dffba227f2233a63c57184036')),
        'The complete vocabulary scan is absent, partial or detached from its raw array identities.')
    return observed


def effective_tokens(observed):
    """Add the second HF termination ID to a proven absent native EOM role."""
    admit(observed)
    named = observed['named_runtime_tokens']
    roles = {role: dict(row) for role, row in FIXED_DECLARED_ROLES.items()}
    for role, pieces in ROLE_TEXT.items():
        if role in roles:
            continue
        matches = [dict(id=token, piece=piece) for piece, token in named.items() if piece in pieces]
        require(len(matches) <= 1, 'A native unordered role heuristic would be ambiguous.')
        if matches:
            roles[role] = matches[0]
    require('eom' not in roles, 'An existing declared or automatically discovered EOM cannot be replaced.')
    def eog(current):
        result = {token: piece for piece, token in named.items() if piece in EOG_TEXT}
        for role in ('eos', 'eot', 'eom', 'fim_pad', 'fim_rep', 'fim_sep'):
            if role in current:
                row = current[role]
                require(row['id'] not in result or result[row['id']] == row['piece'],
                        'An effective EOG ID has conflicting strings.')
                result[row['id']] = row['piece']
        if all(piece in named for piece in ('<|return|>', '<|call|>', '<|end|>')):
            result.pop(named['<|end|>'], None)  # Exact b6099 native exception.
        return [dict(id=token, piece=result[token]) for token in sorted(result)]
    before = eog(roles)
    roles['eom'] = dict(id=127967, piece='<|extra_5|>')
    after = eog(roles)
    require(all(roles[key] == FIXED_DECLARED_ROLES[key] for key in ('bos', 'eos', 'eot'))
            and all(row in after for row in before)
            and dict(id=127967, piece='<|extra_5|>') in after
            and dict(id=127957, piece='<|endoftext|>') in after,
            'The explicit EOM mapping lost an original native role or EOG token.')
    return dict(schema='res09-hymt3-effective-native-tokens/1', recipe=RECIPE_LABEL,
        original_declared_roles=observed['declared_runtime_roles'],
        effective_roles={role: roles.get(role) for role in ('bos', 'eos', 'eot', 'eom')},
        native_eog_before_override=before, effective_eog=after, argv_overrides=[EOM_OVERRIDE],
        role_mapping=dict(key='tokenizer.ggml.eom_token_id', original_eom='ABSENT',
            effective_eom=dict(roles['eom']), preserved_bos=dict(roles['bos']),
            preserved_eos=dict(roles['eos']), preserved_eot=dict(roles['eot']),
            hf_generation_eos_ids=[127960, 127967]),
        tokenizer=dict(declared_pre='hunyuan', effective_pre_enum_by_pinned_source='HUNYUAN',
            declared_clean_spaces=True, effective_clean_spaces_by_pinned_source=False,
            effective_clean_spaces_runtime_observation='NOT_EXPOSED_BY_PRINT_INFO',
            declared_add_bos=False, declared_add_eos=False, hf_tokenizer_equivalence='NOT_CLAIMED'),
        native_eog_is_hf_exact_set=False, header_rewritten=False,
        loaded_observation='REQUIRED_BEFORE_FIRST_REQUEST_AND_AFTER_FAMILY_SETTLEMENT')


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
            'original_log_sha256': sha256(raw).hexdigest(), 'original_log_bytes': len(raw),
            'authority': 'actual owned b6099 print_info effective loaded vocabulary'}
