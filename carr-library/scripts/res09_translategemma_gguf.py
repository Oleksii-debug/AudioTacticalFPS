"""Bounded stdlib-only GGUF metadata admission after whole-file authentication.

No tensor is executed or deserialized. The caller retains the authenticated
reader throughout this inspection and all later native process settlement.
"""
from __future__ import annotations

from hashlib import sha256
import math
import struct

import res09_translategemma_protocol as wire

MAX_HEADER = 64 * 1024**2
MAX_STRING = 512 * 1024
MAX_KEYS = 512
MAX_ARRAY = 400_000
MAX_TENSORS = 8192
FORMATS = {0: 'B', 1: 'b', 2: 'H', 3: 'h', 4: 'I', 5: 'i',
           6: 'f', 7: 'B', 10: 'Q', 11: 'q', 12: 'd'}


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
            if key == 'tokenizer.ggml.tokens' and value in wire.CONTROL_PIECES:
                if value in control:
                    raise ValueError('A GGUF control token occurs at multiple vocabulary IDs.')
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
    reader.stream.seek(0)
    return {'schema': 'res09-translategemma-gguf-observation/1',
            'architecture': metadata.get('general.architecture'), 'tensor_count': tensors,
            'metadata_count': count, 'metadata_bytes': data_start,
            'vocabulary_size': vocabulary_size, 'control_ids': control,
            'add_bos_token': metadata.get('tokenizer.ggml.add_bos_token'),
            'add_eos_token': metadata.get('tokenizer.ggml.add_eos_token'),
            'metadata': metadata, 'arrays': arrays,
            'tensor_directory_sha256': wire.digest(wire.encode(tensor_rows)),
            'embedded_template_sha256': (wire.digest(template.encode('utf-8'))
                                         if type(template) is str else None),
            'embedded_template_execution': 'NEVER',
            'tensor_execution': 'NOT_RUN'}


def admit(observed):
    if type(observed) is not dict or observed.get('schema') != 'res09-translategemma-gguf-observation/1':
        raise ValueError('Invalid retained GGUF observation.')
    metadata, control = observed.get('metadata'), observed.get('control_ids')
    if type(metadata) is not dict or type(control) is not dict:
        raise ValueError('The actual metadata/control inventory is missing.')
    template = metadata.get('tokenizer.chat_template')
    if (metadata.get('general.architecture') != 'gemma3'
            or type(metadata.get('gemma3.block_count')) is not int
            or metadata['gemma3.block_count'] != 62
            or metadata.get('tokenizer.ggml.model') != 'llama'
            or type(metadata.get('gemma3.context_length')) is not int
            or metadata['gemma3.context_length'] < wire.CONTEXT_TOKENS
            or set(control) != set(wire.CONTROL_PIECES)
            or len(set(control.values())) != len(control)
            or type(template) is not str or not template or '\x00' in template
            or metadata.get('tokenizer.ggml.add_space_prefix') is not False
            or metadata.get('tokenizer.ggml.add_bos_token') is not True
            or metadata.get('tokenizer.ggml.add_eos_token') is not False
            or type(metadata.get('tokenizer.ggml.bos_token_id')) is not int
            or metadata['tokenizer.ggml.bos_token_id'] != control['<bos>']
            or type(metadata.get('tokenizer.ggml.eos_token_id')) is not int
            or metadata['tokenizer.ggml.eos_token_id'] not in
               (control['<eos>'], control['<end_of_turn>'])):
        raise ValueError('The actual GGUF does not match the prospective Gemma3 27B/tokenizer contract.')
    if (type(observed.get('vocabulary_size')) is not int
            or not 4 <= observed['vocabulary_size'] <= MAX_ARRAY
            or any(type(value) is not int or not 0 <= value < observed['vocabulary_size']
                   for value in control.values())
            or observed.get('add_bos_token') is not True
            or observed.get('add_eos_token') is not False
            or observed.get('embedded_template_sha256') != wire.digest(template.encode('utf-8'))):
        raise ValueError('The GGUF observation was changed or is internally inconsistent.')
    return observed
