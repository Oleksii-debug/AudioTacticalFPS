"""One approved Hy3 machine-draft intent, with two exact private wire originals.

This module does not start a server, discover a runtime or approve meaning.
The caller owns the fixed runtime and one provider-ledger reservation. Originals
remain base64 bytes even when a response is malformed or incomplete.
"""
from __future__ import annotations

import base64
import binascii
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import PurePosixPath, PureWindowsPath
import re

from . import translation_hymt3_protocol as wire

PROVIDER = 'hymt3-local-draft'
ENGINE = 'hymt3-draft'
MODEL = wire.FAMILY
PROTOCOL = wire.PROTOCOL
ORIGIN = wire.ORIGIN
RECIPE = wire.BASELINE_RECIPE
JOURNAL_SCHEMA = 'carr-hymt3-wire-journal/1'
LANGUAGE_SCHEMA = 'carr-hymt3-adapter-languages/1'
MAX_REQUEST_BYTES = 512 * 1024
MAX_JOURNAL_BYTES = 4 * 1024 * 1024
# Existing transport reads at most one sentinel byte beyond its accepted cap.
# Preserve that rejected observation; completed replies still cap at 1 MiB.
MAX_OBSERVED_BODY_BYTES = wire.MAX_RESPONSE + 1
MAX_SEGMENT_BYTES = 512
SHA256 = re.compile(r'[0-9a-f]{64}')
RUNTIME_FIELDS = frozenset(('id', 'name', 'engine', 'manifest_path',
                            'manifest_sha256', 'enabled'))
JOURNAL_FIELDS = frozenset((
    'schema', 'protocol', 'recipe', 'profile_sha256', 'request_sha256',
    'runtime', 'runtime_sha256', 'metadata', 'source_sha256',
    'source_language', 'target_language', 'tokenize_request',
    'tokenize_response', 'tokenize_complete', 'completion_request',
    'completion_response', 'completion_complete', 'phase', 'failure'))
PHASES = frozenset(('intent', 'tokenize-observed', 'completion-intent',
                    'completion-observed', 'complete'))
BODY_FIELDS = frozenset(('encoding', 'bytes', 'sha256', 'body'))


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def _hash(value):
    if type(value) is not str or SHA256.fullmatch(value) is None:
        raise ValueError('An exact lowercase SHA-256 binding is required.')
    return value


def runtime_binding(value):
    """Pure historical shape check; it never authorizes a stored path to run."""
    if type(value) is not dict or set(value) != RUNTIME_FIELDS:
        raise ValueError('Require the complete locally registered Hy3 runtime binding.')
    if (type(value['id']) is not str or re.fullmatch('[0-9a-f]{32}', value['id']) is None
            or value['engine'] != ENGINE or value['enabled'] is not True
            or type(value['name']) is not str or not value['name'].strip()
            or len(value['name']) > 128
            or any(ord(c) < 32 or 127 <= ord(c) < 160 for c in value['name'])):
        raise ValueError('The Hy3 runtime registration is disabled or invalid.')
    _hash(value['manifest_sha256'])
    path = value['manifest_path']
    if (type(path) is not str or not 1 <= len(path) <= 8192
            or '\x00' in path or '://' in path or path.startswith(('\\\\', '//'))
            or not (PureWindowsPath(path).is_absolute() or PurePosixPath(path).is_absolute())
            or '..' in PureWindowsPath(path).parts or '..' in PurePosixPath(path).parts):
        raise ValueError('The historical runtime binding requires an absolute local manifest path.')
    path.encode('utf-8', errors='strict')
    value['name'].encode('utf-8', errors='strict')
    return deepcopy(value)


def runtime_digest(value):
    return sha256(canonical(runtime_binding(value))).hexdigest()


def metadata_projection(value):
    """Copy the actual same-reader scan subset required by the wire contract."""
    keys = ('vocabulary_size', 'control_ids', 'raw_special_token_ids',
            'named_runtime_tokens')
    if type(value) is not dict or any(key not in value for key in keys):
        raise ValueError('Require the actual admitted tokenizer metadata.')
    result = {key: deepcopy(value[key]) for key in keys}
    # This is the fixed, authenticated model's complete observed control set.
    expected_named = {**wire.CONTROL_IDS, '<|endoftext|>': 127957,
                      '<|extra_5|>': 127967}
    if (type(result['vocabulary_size']) is not int
            or result['vocabulary_size'] != wire.VOCABULARY_SIZE
            or type(result['control_ids']) is not dict
            or result['control_ids'] != wire.CONTROL_IDS
            or any(type(item) is not int for item in result['control_ids'].values())
            or type(result['raw_special_token_ids']) is not list
            or result['raw_special_token_ids'] != list(range(127957, 128166))
            or any(type(item) is not int for item in result['raw_special_token_ids'])
            or type(result['named_runtime_tokens']) is not dict
            or result['named_runtime_tokens'] != expected_named
            or any(type(item) is not int for item in result['named_runtime_tokens'].values())):
        raise ValueError('The runtime tokenizer metadata differs from the fixed Hy3 model.')
    return result


def languages():
    return [
        {'language': 'en', 'name': 'English', 'source': True,
         'target': True, 'targets': ['uk']},
        {'language': 'uk', 'name': 'Українська', 'source': True,
         'target': True, 'targets': ['en']},
    ]


def language_response():
    """A shipped adapter declaration, not discovery or model-quality evidence."""
    return canonical({'schema': LANGUAGE_SCHEMA, 'protocol': PROTOCOL,
                      'recipe': RECIPE, 'model': MODEL, 'languages': languages()})


def decode_languages(raw):
    if type(raw) is not bytes or raw != language_response():
        raise ValueError('The fixed Hy3 adapter language declaration changed.')
    return {'languages': languages()}


def intent(text, source, target, runtime_sha256):
    _hash(runtime_sha256)
    return {'protocol': PROTOCOL, 'recipe': RECIPE, 'model': MODEL,
            'runtime_sha256': runtime_sha256, 'tokenize_route': '/tokenize',
            'tokenize_request': wire.tokenize_request(text, source, target),
            'completion_route': '/completion',
            'completion_derivation': 'exact-admitted-token-vector',
            'source_language': source, 'target_language': target}


def split_text(value):
    """Conservative byte planning; only native tokenization admits completion.

    All original code points and boundary whitespace are retained. This bound
    is not a throughput guarantee or proof that long paragraphs translate well.
    """
    if type(value) is not str or not value:
        raise ValueError('Choose nonempty translation text.')
    if ('\x00' in value or wire.SPECIAL.search(value)
            or any(ord(c) < 32 and c not in '\r\n\t' for c in value)):
        raise ValueError('The selected Hy3 source contains reserved controls.')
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
        low, high = start + 1, min(len(value), start + MAX_SEGMENT_BYTES)
        while low <= high:
            middle = (low + high) // 2
            if len(value[start:middle].encode('utf-8')) <= MAX_SEGMENT_BYTES:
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
            raise ValueError('The Hy3 source segment cannot fit its byte allowance.')
        wire.tokenize_request(value[start:end], 'en', 'uk')
        parts.append(value[start:end])
        start = end
    return tuple(parts)


def pack(raw, *, maximum):
    if type(raw) is not bytes or not 0 <= len(raw) <= maximum:
        raise ValueError('An original wire body exceeds its fixed byte allowance.')
    return {'encoding': 'base64', 'bytes': len(raw),
            'sha256': sha256(raw).hexdigest(),
            'body': base64.b64encode(raw).decode('ascii')}


def unpack(value, *, maximum):
    if (type(value) is not dict or set(value) != BODY_FIELDS
            or value['encoding'] != 'base64' or type(value['bytes']) is not int
            or not 0 <= value['bytes'] <= maximum or type(value['body']) is not str
            or len(value['body']) > 4 * ((maximum + 2) // 3)):
        raise ValueError('Invalid bounded original wire body.')
    _hash(value['sha256'])
    try:
        raw = base64.b64decode(value['body'], validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError('Invalid canonical base64 original.') from exc
    if (len(raw) != value['bytes'] or sha256(raw).hexdigest() != value['sha256']
            or base64.b64encode(raw).decode('ascii') != value['body']):
        raise ValueError('An original wire body changed.')
    return raw


def new_journal(*, profile_sha256, request_sha256, binding, metadata,
                text, source, target):
    binding = runtime_binding(binding)
    value = {'schema': JOURNAL_SCHEMA, 'protocol': PROTOCOL, 'recipe': RECIPE,
        'profile_sha256': _hash(profile_sha256), 'request_sha256': _hash(request_sha256),
        'runtime': binding, 'runtime_sha256': runtime_digest(binding),
        'metadata': metadata_projection(metadata),
        'source_sha256': sha256(text.encode('utf-8')).hexdigest(),
        'source_language': source, 'target_language': target,
        'tokenize_request': pack(wire.encode(wire.tokenize_request(text, source, target)),
                                 maximum=MAX_REQUEST_BYTES),
        'tokenize_response': None, 'tokenize_complete': False,
        'completion_request': None, 'completion_response': None,
        'completion_complete': False, 'phase': 'intent', 'failure': None}
    validate_journal(value, text=text, source=source, target=target)
    return value


def validate_journal(value, *, text, source, target, complete=False):
    if (type(value) is not dict or set(value) != JOURNAL_FIELDS
            or value['schema'] != JOURNAL_SCHEMA or value['protocol'] != PROTOCOL
            or value['recipe'] != RECIPE or value['phase'] not in PHASES
            or type(value['tokenize_complete']) is not bool
            or type(value['completion_complete']) is not bool):
        raise ValueError('Invalid Hy3 private wire-journal schema.')
    if len(canonical(value)) > MAX_JOURNAL_BYTES:
        raise ValueError('The Hy3 wire journal exceeds its encoded byte allowance.')
    _hash(value['profile_sha256'])
    _hash(value['request_sha256'])
    if (value['runtime_sha256'] != runtime_digest(value['runtime'])
            or value['source_sha256'] != sha256(text.encode('utf-8')).hexdigest()
            or (value['source_language'], value['target_language']) != (source, target)):
        raise ValueError('The private wire journal changed its approved source or runtime.')
    metadata = metadata_projection(value['metadata'])
    first_request = unpack(value['tokenize_request'], maximum=MAX_REQUEST_BYTES)
    if first_request != wire.encode(wire.tokenize_request(text, source, target)):
        raise ValueError('The retained tokenizer request is not the exact source-only prompt.')
    first = (None if value['tokenize_response'] is None else
             unpack(value['tokenize_response'], maximum=MAX_OBSERVED_BODY_BYTES))
    second_request = (None if value['completion_request'] is None else
                      unpack(value['completion_request'], maximum=MAX_REQUEST_BYTES))
    second = (None if value['completion_response'] is None else
              unpack(value['completion_response'], maximum=MAX_OBSERVED_BODY_BYTES))
    if (value['tokenize_complete'] and (first is None or len(first) > wire.MAX_RESPONSE)
            or value['completion_complete'] and (second is None or len(second) > wire.MAX_RESPONSE)):
        raise ValueError('A wire completion claim requires its bounded original body.')
    if second_request is not None:
        if first is None or not value['tokenize_complete']:
            raise ValueError('Completion needs the complete original tokenizer response.')
        ids = wire.admit_tokens(first, metadata)
        if second_request != wire.encode(wire.request(ids, metadata)):
            raise ValueError('The retained completion request changed its actual token vector.')
    elif second is not None or value['completion_complete']:
        raise ValueError('A completion response requires the exact admitted second request.')
    if value['failure'] is not None:
        failure = value['failure']
        if (type(failure) is not dict or set(failure) != {'type'}
                or type(failure['type']) is not str
                or re.fullmatch('[A-Za-z_][A-Za-z0-9_]{0,159}', failure['type']) is None):
            raise ValueError('Invalid bounded failure type; raw exception text is not a wire receipt.')
    phase = value['phase']
    if ((phase == 'intent' and (first is not None or second_request is not None))
            or (phase == 'tokenize-observed' and (first is None or second_request is not None))
            or (phase == 'completion-intent' and (second_request is None or second is not None))
            or (phase in ('completion-observed', 'complete') and second is None)):
        raise ValueError('The wire-journal phase contradicts its retained originals.')
    if complete or phase == 'complete':
        if (phase != 'complete' or value['failure'] is not None
                or not value['tokenize_complete'] or not value['completion_complete']):
            raise ValueError('The two-wire logical operation is incomplete.')
        return wire.response(second, wire.decode(second_request), metadata, text, source, target)
    return value


def encoded_journal(value):
    raw = canonical(value)
    if len(raw) > MAX_JOURNAL_BYTES:
        raise ValueError('The Hy3 wire journal exceeds its encoded byte allowance.')
    return raw


def padded_journal(value):
    """Reserve exact journal bytes inside the existing locked JSON accounting.

    canonical({'wire': value, 'padding': padding}) is always MAX_JOURNAL_BYTES
    plus the fixed 22 ASCII bytes of its envelope. No padding is model input.
    """
    raw = encoded_journal(value)
    return {'wire': deepcopy(value), 'padding': '0' * (MAX_JOURNAL_BYTES - len(raw))}


def validate_padding(value):
    if type(value) is not dict or set(value) != {'wire', 'padding'}:
        raise ValueError('Invalid internal wire reservation.')
    raw = encoded_journal(value['wire'])
    padding = value['padding']
    if (type(padding) is not str or len(padding) != MAX_JOURNAL_BYTES - len(raw)
            or padding.strip('0')):
        raise ValueError('The internal wire reservation changed its exact encoded capacity.')
    return value['wire']


def _secondary(primary, later, label):
    try:
        primary.add_note(label + ': ' + type(later).__name__)
    except BaseException:
        pass
    return primary


def two_wire(*, profile_sha256, request_sha256, binding, metadata, text,
             source, target, exchange, retain, checkpoint=lambda: None):
    """Run the exact two-body protocol inside the caller's ONE ledger guard.

    exchange(route, bytes, observe=callback) must report its observed response
    bytes once, including partial failures. retain receives a private snapshot.
    A failed retention stops before the next send; no response is regenerated.
    The caller keeps the runtime and all inputs owned until family settlement.
    """
    if not all(callable(item) for item in (exchange, retain, checkpoint)):
        raise TypeError('The owned exchange, durable journal and checkpoint are required.')
    journal = new_journal(profile_sha256=profile_sha256,
        request_sha256=request_sha256, binding=binding, metadata=metadata,
        text=text, source=source, target=target)

    def save():
        validate_journal(journal, text=text, source=source, target=target)
        retain(deepcopy(journal))

    def call(route, request_key, response_key, complete_key, phase):
        checkpoint()
        seen = []
        def observe(raw, complete):
            if seen or type(complete) is not bool:
                raise ValueError('Require exactly one typed response-body observation.')
            seen.append(True)
            journal[response_key] = pack(raw, maximum=MAX_OBSERVED_BODY_BYTES)
            journal[complete_key] = complete
            journal['phase'] = phase
            save()
        result = exchange(route, unpack(journal[request_key], maximum=MAX_REQUEST_BYTES),
                          observe=observe)
        checkpoint()
        if (len(seen) != 1 or journal[complete_key] is not True
                or type(result) is not bytes
                or result != unpack(journal[response_key], maximum=MAX_OBSERVED_BODY_BYTES)):
            raise ValueError('The exchange result lacks its exact complete durable body.')
        return result

    try:
        checkpoint()
        save()
        first = call('/tokenize', 'tokenize_request', 'tokenize_response',
                     'tokenize_complete', 'tokenize-observed')
        ids = wire.admit_tokens(first, journal['metadata'])
        journal['completion_request'] = pack(
            wire.encode(wire.request(ids, journal['metadata'])), maximum=MAX_REQUEST_BYTES)
        journal['phase'] = 'completion-intent'
        save()  # Exact first response and second request precede the second send.
        second = call('/completion', 'completion_request', 'completion_response',
                      'completion_complete', 'completion-observed')
        wire.response(second, wire.decode(unpack(journal['completion_request'],
            maximum=MAX_REQUEST_BYTES)), journal['metadata'], text, source, target)
        journal['phase'] = 'complete'
        save()  # Original complete reply is durable before the caller settles its ledger.
        checkpoint()
        return encoded_journal(journal)
    except BaseException as primary:
        journal['failure'] = {'type': type(primary).__name__}
        # A late checkpoint failure must not leave a completed-phase claim.
        if journal['phase'] == 'complete':
            journal['phase'] = 'completion-observed'
        try:
            save()
        except BaseException as later:
            _secondary(primary, later, 'Could not retain the original Hy3 failure')
        raise


def decode_journal(raw, *, text, source, target, profile_sha256, request_sha256):
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_JOURNAL_BYTES:
        raise ValueError('The complete private wire journal exceeds its byte allowance.')
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=wire.unique,
            parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Nonfinite journal.')))
    except (RecursionError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError('Invalid private wire-journal JSON.') from exc
    if canonical(value) != raw:
        raise ValueError('The private journal changed its exact canonical encoding.')
    output = validate_journal(value, text=text, source=source, target=target, complete=True)
    if (value['profile_sha256'] != _hash(profile_sha256)
            or value['request_sha256'] != _hash(request_sha256)):
        raise ValueError('The complete private journal belongs to another approved operation.')
    return {'text': output, 'detected_source': None, 'originals': value}


class GatewayContext:
    """Internal bridge from a live runtime owner to the typed gateway.

    Constructing this object is not runtime admission. The production runtime
    owner supplies checkpoint only after its complete held-file/loaded-role
    admission and keeps it active until positive process-family settlement.
    Tests may supply an explicit inert checkpoint; user state cannot do so.
    """
    def __init__(self, binding, metadata, checkpoint):
        if not callable(checkpoint):
            raise TypeError('Require the live owner checkpoint.')
        self._binding = canonical(runtime_binding(binding))
        self._metadata = canonical(metadata_projection(metadata))
        self._checkpoint = checkpoint
        self._active = True

    @property
    def binding(self):
        return json.loads(self._binding)

    @property
    def metadata(self):
        return json.loads(self._metadata)

    def check(self, profile, request):
        if (not self._active or profile.provider != PROVIDER
                or profile.id != self.binding['id']
                or profile.endpoint != ORIGIN or profile.model != MODEL
                or profile.local is not True or profile.credential_ref is not None
                or profile.capabilities != ('translation',)
                or request.operation != 'text'
                or request.runtime_sha256 != sha256(self._binding).hexdigest()):
            raise PermissionError('The Hy3 request does not match the currently owned runtime.')
        self._checkpoint()

    def invalidate(self):
        self._active = False
