"""Typed translation checkpoints on the shared native publication protocol.

This namespace is separate from assistant tool plans. Archived approvals retain
their original library/profile/ledger bindings; loading a backup never rebinds
remote permission. Pure validators are shared with complete backup/restore.
"""
from collections import OrderedDict
from contextlib import ExitStack, contextmanager
from datetime import datetime
from hashlib import sha256
import os
from pathlib import Path, PureWindowsPath
from threading import Lock
from types import BuiltinFunctionType, FunctionType
from ..backup_files import optional_present
import re

from .models import canonical, local_path, text
from .state import (atomic_json, now, read_bytes, read_json, regular,
                    snapshot_job_guard, state_write_guard, _job_guard)
from .validation import decode_state_json
from ..ingest.writer_guard import exclusive_writer
from ..providers import (GoogleTranslationRequest, JobApproval, ProviderProfile,
                         GOOGLE_TRANSLATION_ENDPOINT, GOOGLE_TRANSLATION_PROVIDERS, TRANSLATION_PROVIDERS,
                         LOCAL_TRANSLATION_PROVIDER, QWEN_TRANSLATION_PROVIDER, QWEN3_TRANSLATION_PROVIDER,
                         decode_translation_response,
                         google_v3_parent, translation_request)

DIRECTORY = 'state/translation'
MAX_JOBS = 1000
MAX_CACHES = 100
MAX_JOB_BYTES = 64 * 1024 * 1024
MAX_CACHE_BYTES = 1024 * 1024
MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024
MAX_SOURCE_CHARACTERS = 2_000_000
MAX_OUTPUT_CHARACTERS = 8_000_000
SCHEMA = 'carr-translation-job/1'
CACHE_SCHEMA = 'carr-translation-languages/1'
ADVANCED_SCHEMA = 'carr-translation-job/2'
STRUCTURED_SCHEMA = 'carr-translation-job/3'
LOCAL_SCHEMA = 'carr-translation-job/4'
QWEN_SCHEMA = 'carr-translation-job/5'
LEGACY_QWEN3_SCHEMA = 'carr-translation-job/6'
QWEN3_SCHEMA = 'carr-translation-job/7'
LOCAL_CACHE_SCHEMA = 'carr-translation-languages/3'
QWEN_CACHE_SCHEMA = 'carr-translation-languages/4'
LEGACY_QWEN3_CACHE_SCHEMA = 'carr-translation-languages/5'
QWEN3_CACHE_SCHEMA = 'carr-translation-languages/6'
ADVANCED_CACHE_SCHEMA = 'carr-translation-languages/2'
_JOB = re.compile(r'([0-9a-f]{32})\.json')
_CACHE = re.compile(r'languages-([a-zA-Z0-9_-]{1,100})\.json')
_TRANSIENT = re.compile(
    r'(?:\.state\.lock|[0-9a-f]{32}\.lock|'
    r'\.(?:[0-9a-f]{32}|languages-[a-zA-Z0-9_-]{1,100})\.json\.[0-9a-f]{32}\.tmp)')
_HEX = re.compile(r'[0-9a-f]{64}')
_LANGUAGE = re.compile(r'[a-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,3}')
_ADVANCED_LANGUAGE = re.compile(r'[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8}){0,3}')


def text_hash(value):
    return sha256(value.encode('utf-8', errors='strict')).hexdigest()


def split_text(value, limit=4500):
    """Bounded Unicode chunks retain every original space and line ending."""
    text(value, 'selected translation text', maximum=MAX_SOURCE_CHARACTERS)
    if type(limit) is not int or not 100 <= limit <= 5000:
        raise ValueError('Invalid translation chunk size.')
    parts, start = [], 0
    while start < len(value):
        end = min(start + limit, len(value))
        if end < len(value):
            boundary = max(value.rfind('\n', start + limit // 2, end),
                           value.rfind(' ', start + limit // 2, end))
            if boundary >= 0:
                end = boundary + 1
        parts.append(value[start:end])
        start = end
    return tuple(parts)


# These exact model labels bind the fixed v1 request geometry in saved profiles,
# approvals and jobs. Each model keeps its own identity. Future sizing changes
# need another label; retain this algorithm for already saved work.
GEMMA4_TRANSLATION_MODEL = 'gemma4-12b-qat-q4_0-29d0977-translation-v1'
MADLAD7_TRANSLATION_MODEL = 'madlad7b-mt-bt-int8_float32-3a41f00-translation-v1'
TRANSLATEGEMMA12_TRANSLATION_MODEL = 'translategemma-12b-q6_k-41d7c8a-translation-v1'
_LOSSLESS_1000_TRANSLATION_MODELS = (
    GEMMA4_TRANSLATION_MODEL, MADLAD7_TRANSLATION_MODEL, TRANSLATEGEMMA12_TRANSLATION_MODEL)
_GEMMA4_SOURCE_LIMIT = 1000
_GEMMA4_GAP = re.compile(r'\s+')
_GEMMA4_ABBREVIATIONS = frozenset((
    'mr', 'mrs', 'ms', 'dr', 'prof', 'sr', 'jr', 'st', 'etc', 'vs', 'no',
    'fig', 'vol', 'pp', 'inc', 'ltd', 'ім', 'вул', 'буд', 'кв', 'ст', 'рр',
    'тис', 'млн', 'млрд', 'грн', 'коп', 'див', 'напр', 'обл', 'рай', 'пл',
    'пров', 'просп', 'акад', 'проф', 'доц'))


def _gemma4_sentence_end(value, start, end):
    while end > start and value[end - 1] in '"\'”’»)]}':
        end -= 1
    if end <= start or value[end - 1] not in '.!?…':
        return False
    if value[end - 1] != '.' or value[max(start, end - 3):end] == '...':
        return True
    # Conservatively avoid common abbreviations and dotted/one-letter initials.
    # Only a bounded tail is examined; this is a boundary preference, not a
    # claim to parse every language's sentences.
    match = re.search(r'([\w.]+)\.$', value[max(start, end - 40):end])
    if match is None:
        return True
    token = match.group(1).casefold()
    initials = token.split('.')
    return not (token in _GEMMA4_ABBREVIATIONS
                or all(len(item) == 1 and item.isalpha() for item in initials))


def split_gemma4_v1_text(value):
    """Lossless fixed-size prose; prefer sentence gaps, then whole-word gaps.

    Boundary whitespace is an unchanged literal part, never a model request.
    A sentence longer than the limit uses whole-word gaps. An unbroken prose
    span over the limit refuses before approval instead of truncating a word.
    """
    text(value, 'selected translation text', maximum=MAX_SOURCE_CHARACTERS)
    parts, start = [], 0
    while start < len(value):
        leading = _GEMMA4_GAP.match(value, start)
        if leading is not None:
            stop = leading.end()
            while start < stop:
                end = min(start + _GEMMA4_SOURCE_LIMIT, stop)
                parts.append(value[start:end])
                start = end
            continue
        end = min(start + _GEMMA4_SOURCE_LIMIT, len(value))
        if end < len(value):
            sentence = None
            fallback = end if value[end].isspace() else None
            for gap in _GEMMA4_GAP.finditer(value, start, end):
                boundary = gap.start()
                if boundary <= start:
                    continue
                fallback = max(fallback or boundary, boundary)
                whitespace = gap.group().replace('\r\n', '\n').replace('\r', '\n')
                if (whitespace.count('\n') >= 2 or '\u2029' in whitespace
                        or _gemma4_sentence_end(value, start, boundary)):
                    sentence = boundary
            end = sentence if sentence is not None else fallback
            if end is None:
                raise ValueError('An unbroken translation span exceeds the 1000-character model limit.')
        # Preserve trailing whitespace separately even on the final request.
        end = start + len(value[start:end].rstrip())
        if end <= start:
            raise ValueError('The bounded translation source has no complete text span.')
        parts.append(value[start:end])
        start = end
    if ''.join(parts) != value:
        raise ValueError('The bounded translation source did not retain its exact text.')
    return tuple(parts)


def allocations(parts, budget_micros, *, mask=None):
    mask = tuple(bool(part.strip()) for part in parts) if mask is None else tuple(mask)
    if len(mask) != len(parts) or any(type(item) is not bool for item in mask):
        raise ValueError('Invalid exact translation request inventory.')
    calls = sum(mask)
    if type(budget_micros) is not int or not 0 <= budget_micros <= 10**12 or not calls:
        raise ValueError('An explicit bounded translation budget is required.')
    each, extra = divmod(budget_micros, calls)
    result, index = [], 0
    for remote in mask:
        if remote:
            result.append(each + (1 if index < extra else 0))
            index += 1
        else:
            result.append(None)
    return result


def is_advanced_job(value):
    return (value.get('schema') == ADVANCED_SCHEMA
            or value.get('schema') == STRUCTURED_SCHEMA
            and type(value.get('profile')) is dict
            and value['profile'].get('provider') == 'google-translation-v3')


def job_parts(value):
    from .translation_structure import parts_and_mask
    profile = value.get('profile')
    return parts_and_mask(value['source_text'], value.get('structure'),
                          splitter=profile_splitter(
                              profile.get('provider') if type(profile) is dict else None,
                              profile.get('model') if type(profile) is dict else None))


def profile_splitter(provider, model=None):
    if provider == QWEN3_TRANSLATION_PROVIDER:
        from .translation_qwen3 import split_text as qwen3_split_text
        return qwen3_split_text
    if provider == QWEN_TRANSLATION_PROVIDER:
        from .translation_qwen import split_text as qwen_split_text
        return qwen_split_text
    if provider == LOCAL_TRANSLATION_PROVIDER and model in _LOSSLESS_1000_TRANSLATION_MODELS:
        return split_gemma4_v1_text
    return None




# Cache only immutable Qwen derivations, never jobs, receipts or validation verdicts.
# The byte weight conservatively includes Unicode storage and per-part overhead.
_QWEN_PLAN_ENTRIES = 4
_QWEN_PLAN_BYTES = 8 * 1024 * 1024
_QWEN_PLANS = OrderedDict()
_QWEN_PLANS_BYTES = 0
_QWEN_PLANS_LOCK = Lock()


def _plain_plan_value(value):
    if type(value) in (str, int, bool, type(None)):
        return True
    if type(value) in (list, tuple):
        return all(_plain_plan_value(item) for item in value)
    if type(value) is dict:
        return all(type(key) is str and _plain_plan_value(item)
                   for key, item in value.items())
    return False


def _plan_default_identity(value):
    if value is dict:
        return 'builtin-type', dict  # dataclasses.asdict(dict_factory=dict)
    if type(value) in (str, int, bool, type(None)):
        return type(value), value
    if type(value) is tuple:
        items = tuple(_plan_default_identity(item) for item in value)
        if all(item is not None for item in items):
            return tuple, items
    return None


def _plan_function_identity(function):
    # Replaced functions invalidate the derivation. Mutable closures/defaults
    # take the uncached path instead of becoming hidden cache dependencies.
    if not isinstance(function, (FunctionType, BuiltinFunctionType, type)):
        return None
    closure = getattr(function, '__closure__', None)
    # Frozen dataclass __init__ captures only the built-in object type.
    if closure and any(cell.cell_contents is not object for cell in closure):
        return None
    positional = getattr(function, '__defaults__', None) or ()
    keywords = getattr(function, '__kwdefaults__', None) or {}
    if type(positional) is not tuple or type(keywords) is not dict:
        return None
    defaults = tuple(_plan_default_identity(item) for item in positional)
    if (any(item is None for item in defaults)
            or any(type(name) is not str or _plan_default_identity(item) is None
                   for name, item in keywords.items())):
        return None
    named = tuple((name, _plan_default_identity(item))
                  for name, item in sorted(keywords.items()))
    return function, getattr(function, '__code__', None), defaults, named


def _qwen_plan_key(value, profile, glossary):
    from .. import providers
    from . import translation_structure as structure
    if profile.provider == QWEN3_TRANSLATION_PROVIDER:
        from . import translation_qwen3 as adapter
        request_type = providers.Qwen3TranslationRequest
        request_wire = providers._qwen3_translation_wire
    elif profile.provider == QWEN_TRANSLATION_PROVIDER:
        from . import translation_qwen as adapter
        request_type = providers.QwenTranslationRequest
        request_wire = providers._qwen_translation_wire
    else:
        return None
    inputs = {name: value[name] for name in (
        'source_text', 'structure', 'profile', 'source_language', 'target_language')}
    inputs['glossary'] = glossary
    settings = {name: getattr(adapter, name) for name in (
        'ADAPTER', 'MODEL', 'PROTOCOL', 'MAX_PROMPT_TOKENS',
        'MAX_OUTPUT_TOKENS', 'CONTEXT_TOKENS', 'MAX_RESPONSE',
        '_SYSTEM', '_NAMES', '_RESPONSE_FIELDS')}
    if type(adapter._CONTROL) is not type(_HEX):
        return None
    settings['control_pattern'] = (adapter._CONTROL.pattern, adapter._CONTROL.flags)
    settings['provider_ids'] = (providers.QWEN_TRANSLATION_PROVIDER,
                               providers.QWEN3_TRANSLATION_PROVIDER)
    if not _plain_plan_value(inputs) or not _plain_plan_value(settings):
        return None
    functions = (
        adapter.messages, adapter.rendered_prompt, adapter.wire, adapter.split_text,
        adapter._json, translation_request, providers.translation_request,
        ProviderProfile, providers.ProviderProfile,
        request_type, request_type.__init__, request_type.__post_init__,
        request_type.fingerprint, request_wire, providers._digest, providers._json,
        providers.asdict, providers.sha256, providers.json.dumps,
        ProviderProfile.fingerprint.fget, ProviderProfile.from_dict.__func__,
        job_parts, profile_splitter, split_text, structure.parts_and_mask,
        structure.section_parts, canonical)
    identities = tuple(_plan_function_identity(function) for function in functions)
    if any(identity is None for identity in identities):
        return None
    key = canonical(inputs), canonical(settings), identities
    return key if 4 * (len(key[0]) + len(key[1])) <= _QWEN_PLAN_BYTES else None


def _build_qwen_plan(value, profile, glossary):
    parts, mask = job_parts(value)
    hashes = tuple(
        translation_request(profile, part, value['source_language'],
                            value['target_language'], glossary=glossary).fingerprint(profile)
        if remote else None for part, remote in zip(parts, mask))
    return tuple(parts), tuple(mask), hashes


def _qwen_plan(value, profile, glossary):
    global _QWEN_PLANS_BYTES
    key = _qwen_plan_key(value, profile, glossary)
    if key is not None:
        with _QWEN_PLANS_LOCK:
            cached = _QWEN_PLANS.get(key)
            if cached is not None:
                _QWEN_PLANS.move_to_end(key)
                return cached[0]
        # Derive from this immutable key's private copy, not a caller-owned
        # structure/profile dictionary that could change during construction.
        snapshot = decode_state_json(key[0].encode('utf-8'))
        result = _build_qwen_plan(snapshot, ProviderProfile.from_dict(snapshot['profile']), glossary)
        if (not len(result[0]) == len(result[1]) == len(result[2])
                or any(type(part) is not str for part in result[0])
                or any(type(remote) is not bool for remote in result[1])
                or any(item is not None and (type(item) is not str or not _HEX.fullmatch(item))
                       for item in result[2])):
            return result
        weight = (4096 + 4 * (len(key[0]) + len(key[1]) + sum(map(len, result[0])))
                  + 256 * len(result[0]) + 64 * sum(result[1]))
        # A concurrent protocol replacement cannot populate an older key.
        if weight <= _QWEN_PLAN_BYTES and _qwen_plan_key(value, profile, glossary) == key:
            with _QWEN_PLANS_LOCK:
                previous = _QWEN_PLANS.pop(key, None)
                if previous is not None:
                    _QWEN_PLANS_BYTES -= previous[1]
                while _QWEN_PLANS and (
                        len(_QWEN_PLANS) >= _QWEN_PLAN_ENTRIES
                        or _QWEN_PLANS_BYTES + weight > _QWEN_PLAN_BYTES):
                    _, old = _QWEN_PLANS.popitem(last=False)
                    _QWEN_PLANS_BYTES -= old[1]
                if _QWEN_PLAN_ENTRIES > 0:
                    _QWEN_PLANS[key] = result, weight
                    _QWEN_PLANS_BYTES += weight
        return result
    return _build_qwen_plan(value, profile, glossary)


def _legacy_qwen3_plan(value, profile):
    """Read-only protocol/1 hashes; never reconstruct executable authority."""
    from .translation_qwen3 import messages, rendered_prompt
    parts, mask = job_parts(value)
    hashes = []
    for part, remote in zip(parts, mask):
        if not remote:
            hashes.append(None)
            continue
        # Only the sampler changed. Freeze every old wire key/value here;
        # current executable wire additions cannot relabel historical receipts.
        prompt = rendered_prompt(messages(part, value['source_language'], value['target_language']))
        if len(prompt.encode('utf-8')) + 64 > 2048:
            raise ValueError('The historical Qwen3 source exceeds its input allowance.')
        body = {'model': 'qwen3-4b-instruct-2507-q8_0', 'prompt': prompt, 'stream': False,
                'temperature': 0, 'seed': 42, 'top_k': 1, 'top_p': 1, 'min_p': 0,
                'repeat_penalty': 1, 'n_predict': 1536,
                'cache_prompt': False, 'ignore_eos': False, 'stop': [],
                'response_fields': ['index', 'content', 'model', 'prompt', 'stop', 'stop_type',
                    'stopping_word', 'truncated', 'tokens_evaluated',
                    'tokens_predicted', 'generation_settings'],
                'json_schema': {'type': 'object',
                    'properties': {'translation': {'type': 'string', 'minLength': 1}},
                    'required': ['translation'], 'additionalProperties': False}}
        request = {'text': part, 'source': value['source_language'],
                   'target': value['target_language'], 'operation': 'text'}
        hashes.append(text_hash(canonical({
            'profile': profile.fingerprint, 'request': request,
            'protocol': 'qwen3-2507-translation-native-chatml/1',
            'route': '/completion', 'body': body})))
    return tuple(parts), tuple(mask), tuple(hashes)


def _hash(value):
    if not isinstance(value, str) or not _HEX.fullmatch(value):
        raise ValueError('Invalid translation content hash.')


def _stamp(value):
    if not isinstance(value, str) or len(value) > 64:
        raise ValueError('Invalid translation checkpoint timestamp.')
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError
    except ValueError:
        raise ValueError('Invalid translation checkpoint timestamp.') from None


def approval_from_dict(value):
    if (type(value) is not dict or set(value) != set(JobApproval.__dataclass_fields__)
            or type(value.get('request_hashes')) is not list):
        raise ValueError('Invalid translation approval.')
    try:
        return JobApproval(**{**value, 'request_hashes': tuple(value['request_hashes'])})
    except (TypeError, ValueError):
        raise ValueError('Invalid translation approval.') from None


def validate_translation_job(value, *, identity=None):
    if type(value) is not dict:
        raise ValueError('Invalid typed translation checkpoint.')
    advanced = is_advanced_job(value)
    local = value.get('schema') in (LOCAL_SCHEMA, QWEN_SCHEMA, LEGACY_QWEN3_SCHEMA, QWEN3_SCHEMA)
    structured = value.get('schema') in (STRUCTURED_SCHEMA, LOCAL_SCHEMA, QWEN_SCHEMA, LEGACY_QWEN3_SCHEMA, QWEN3_SCHEMA)
    keys = {'schema', 'id', 'library_root', 'ledger_identity', 'created', 'updated', 'status',
            'profile', 'title', 'source_text', 'source_sha256', 'source_language',
            'target_language', 'language_catalog_sha256', 'approval', 'allocations',
            'receipts', 'pending'}
    if advanced or structured:
        keys.add('glossary')
    if structured:
        keys.add('structure')
    if (set(value) != keys or value['schema'] not in (SCHEMA, ADVANCED_SCHEMA, STRUCTURED_SCHEMA, LOCAL_SCHEMA, QWEN_SCHEMA, LEGACY_QWEN3_SCHEMA, QWEN3_SCHEMA)
            or not isinstance(value['id'], str) or not re.fullmatch('[0-9a-f]{32}', value['id'])
            or (identity is not None and value['id'] != identity)):
        raise ValueError('Invalid typed translation checkpoint.')
    root = text(value['library_root'], 'translation library binding', maximum=8192)
    if not (Path(root).is_absolute() or PureWindowsPath(root).is_absolute()) or '://' in root or root.startswith(('\\\\', '//')):
        raise ValueError('Invalid translation library binding.')
    binding = value['ledger_identity']
    if (type(binding) is not list or len(binding) != 2
            or any(type(part) is not int or not 0 <= part < 2**128 for part in binding)):
        raise ValueError('Invalid translation ledger binding.')
    _stamp(value['created'])
    _stamp(value['updated'])
    if value['status'] not in ('queued', 'running', 'paused', 'attention', 'complete'):
        raise ValueError('Invalid translation checkpoint status.')
    text(value['title'], 'translation title', maximum=512)
    if structured:
        from .translation_structure import validate_structure
        validate_structure(value['structure'], value['source_text'])
    qwen = value['schema'] in (QWEN_SCHEMA, LEGACY_QWEN3_SCHEMA, QWEN3_SCHEMA)
    if not qwen:
        parts, mask = job_parts(value)
    if value['source_sha256'] != text_hash(value['source_text']):
        raise ValueError('The immutable translation source failed its hash check.')
    _hash(value['language_catalog_sha256'])
    try:
        profile = ProviderProfile.from_dict(value['profile'])
    except (TypeError, ValueError):
        raise ValueError('Invalid translation profile binding.') from None
    expected_provider = (QWEN3_TRANSLATION_PROVIDER if value['schema'] in (LEGACY_QWEN3_SCHEMA, QWEN3_SCHEMA) else
                         QWEN_TRANSLATION_PROVIDER if value['schema'] == QWEN_SCHEMA else
                         LOCAL_TRANSLATION_PROVIDER if local else
                         'google-translation-v3' if advanced else 'google-translation-v2')
    if profile.provider != expected_provider or (not local and not profile.credential_ref):
        raise ValueError('Translation must bind the connected provider declared by its checkpoint version.')
    glossary = value['glossary'] if advanced else ''
    if structured and not advanced and value['glossary'] != '':
        raise ValueError('Basic v2 does not support an Advanced glossary.')
    if qwen:
        parts, mask, part_hashes = (_legacy_qwen3_plan(value, profile)
            if value['schema'] == LEGACY_QWEN3_SCHEMA else _qwen_plan(value, profile, glossary))
        request_hashes = tuple(item for item in part_hashes if item is not None)
    else:
        requests = [translation_request(profile, part, value['source_language'], value['target_language'], glossary=glossary)
                    for part, remote in zip(parts, mask) if remote]
        request_hashes = tuple(request.fingerprint(profile) for request in requests)
    approval = approval_from_dict(value['approval'])
    if (approval.job_id != value['id'] or approval.profile_fingerprint != profile.fingerprint
            or approval.request_hashes != request_hashes
            or approval.max_calls != len(request_hashes) or approval.currency != 'USD'
            or approval.mode != ('LOCAL_ONLY' if local else 'APPROVED_REMOTE')
            or approval.allow_loopback is not local or local and approval.budget_micros != 0):
        raise ValueError('Translation approval does not match the exact profile, source, languages and call count.')
    if (type(value['allocations']) is not list
            or any(item is not None and type(item) is not int for item in value['allocations'])
            or value['allocations'] != allocations(parts, approval.budget_micros, mask=mask)):
        raise ValueError('Translation reservations do not match the approved integer budget.')
    receipts = value['receipts']
    if type(receipts) is not list or len(receipts) > len(parts):
        raise ValueError('Invalid translation receipt inventory.')
    output_size = 0
    receipt_keys = {'index', 'source_sha256', 'text', 'translation_sha256',
                    'detected_source', 'operation_id', 'request_hash', 'response_sha256'}
    if advanced:
        receipt_keys.update(('reported_model', 'glossary'))
    for index, row in enumerate(receipts):
        if type(row) is not dict or set(row) != receipt_keys or type(row['index']) is not int or row['index'] != index:
            raise ValueError('Invalid translation receipt order.')
        translated = text(row['text'], 'accepted translation text', maximum=200000, empty=True)
        if (row['source_sha256'] != text_hash(parts[index])
                or row['translation_sha256'] != text_hash(translated)):
            raise ValueError('An accepted translation chunk failed its content check.')
        output_size += len(translated)
        if output_size > MAX_OUTPUT_CHARACTERS:
            raise ValueError('Translation output exceeds its storage budget.')
        if mask[index]:
            expected_hash = (part_hashes[index] if qwen else translation_request(
                profile, parts[index], value['source_language'],
                value['target_language'], glossary=glossary).fingerprint(profile))
            if (not translated.strip() or row['operation_id'] != value['id'] + '_' + str(index)
                    or row['request_hash'] != expected_hash):
                raise ValueError('A translation receipt does not match its approved request.')
            _hash(row['response_sha256'])
            language_pattern = _ADVANCED_LANGUAGE if advanced or local else _LANGUAGE
            if row['detected_source'] is not None and (
                    not isinstance(row['detected_source'], str) or not language_pattern.fullmatch(row['detected_source'])):
                raise ValueError('Invalid detected source language.')
            if local and ((value['source_language'] == 'auto') != (row['detected_source'] is not None)):
                raise ValueError('The local receipt must match the explicitly selected detection mode.')
            if local and row['detected_source'] is not None and (
                    row['detected_source'].casefold() == 'auto'
                    or row['detected_source'].casefold() == value['target_language'].casefold()):
                raise ValueError('The local receipt does not identify a distinct detected source language.')
            if advanced and (row['reported_model'] != google_v3_parent(profile.endpoint) + '/models/' + profile.model
                             or row['glossary'] != glossary):
                raise ValueError('The saved Advanced v3 result does not match its selected model and glossary.')
        elif (translated != parts[index] or any(row[key] is not None for key in (
                'detected_source', 'operation_id', 'request_hash', 'response_sha256'))):
            raise ValueError('Whitespace and literal structure must be preserved without a provider request.')
        elif advanced and (row['reported_model'] is not None or row['glossary'] is not None):
            raise ValueError('Whitespace cannot claim an Advanced v3 provider result.')
    pending = value['pending']
    if pending is not None:
        if (type(pending) is not dict or set(pending) != {'index', 'operation_id'}
                or type(pending['index']) is not int or pending['index'] != len(receipts)
                or len(receipts) >= len(parts) or not mask[len(receipts)]
                or pending['operation_id'] != value['id'] + '_' + str(len(receipts))):
            raise ValueError('Invalid translation request intent.')
    if value['status'] == 'complete' and (len(receipts) != len(parts) or pending is not None):
        raise ValueError('A complete translation needs every accepted chunk.')
    if value['status'] == 'queued' and (receipts or pending is not None):
        raise ValueError('A queued translation cannot contain previous requests.')
    return value


def validate_language_cache(value, *, profile_id=None):
    keys = {'schema', 'profile_id', 'profile_fingerprint', 'endpoint', 'model', 'fetched_at',
            'languages', 'languages_sha256', 'operation_id', 'request_hash', 'response_sha256'}
    if (type(value) is not dict or set(value) != keys
            or value['schema'] not in (CACHE_SCHEMA, ADVANCED_CACHE_SCHEMA, LOCAL_CACHE_SCHEMA, QWEN_CACHE_SCHEMA, LEGACY_QWEN3_CACHE_SCHEMA, QWEN3_CACHE_SCHEMA)
            or not isinstance(value['profile_id'], str)
            or not re.fullmatch('[a-zA-Z0-9_-]{1,100}', value['profile_id'])
            or (profile_id is not None and value['profile_id'] != profile_id)
            or not isinstance(value['operation_id'], str)
            or not re.fullmatch('[0-9a-f]{32}', value['operation_id'])):
        raise ValueError('Invalid translation language cache.')
    advanced = value['schema'] == ADVANCED_CACHE_SCHEMA
    local = value['schema'] in (LOCAL_CACHE_SCHEMA, QWEN_CACHE_SCHEMA, LEGACY_QWEN3_CACHE_SCHEMA, QWEN3_CACHE_SCHEMA)
    if not advanced and not local and (value['endpoint'] != GOOGLE_TRANSLATION_ENDPOINT or value['model'] != 'nmt'):
        raise ValueError('Invalid Basic v2 language-cache endpoint or model.')
    _stamp(value['fetched_at'])
    for field in ('profile_fingerprint', 'languages_sha256', 'request_hash', 'response_sha256'):
        _hash(value[field])
    if value['schema'] in (LEGACY_QWEN3_CACHE_SCHEMA, QWEN3_CACHE_SCHEMA):
        from .translation_qwen3 import languages
        ProviderProfile(value['profile_id'], 'Historical Qwen3 adapter directions',
            QWEN3_TRANSLATION_PROVIDER, value['endpoint'], value['model'], ('translation',), local=True)
        parsed = languages()
    elif value['schema'] == QWEN_CACHE_SCHEMA:
        from .translation_qwen import languages
        ProviderProfile(value['profile_id'], 'Historical Qwen adapter directions',
            QWEN_TRANSLATION_PROVIDER, value['endpoint'], value['model'], ('translation',), local=True)
        parsed = languages()
    elif local:
        from .translation_local import validate_languages
        # Shape validation does not discover or start a historical endpoint.
        ProviderProfile(value['profile_id'], 'Historical local language inventory',
            LOCAL_TRANSLATION_PROVIDER, value['endpoint'], value['model'], ('translation',), local=True)
        parsed = validate_languages(value['languages'])
    elif advanced:
        # This is a pure shape check, not a reconstructed account or permission.
        profile = ProviderProfile(value['profile_id'], 'Historical language inventory',
                                  'google-translation-v3', value['endpoint'], value['model'], ('translation',))
        rows = value['languages']
        if (type(rows) is not list or not 1 <= len(rows) <= 1000
                or any(type(row) is not dict or set(row) != {'language', 'name', 'source', 'target'} for row in rows)):
            raise ValueError('Invalid Advanced v3 directional language inventory.')
        raw = canonical({'languages': [
            {'languageCode': row['language'], 'displayName': row['name'],
             'supportSource': row['source'], 'supportTarget': row['target']} for row in rows]}).encode('utf-8')
        parsed = decode_translation_response(translation_request(profile, operation='languages'),
                                             raw, profile=profile)['languages']
    else:
        raw = canonical({'data': {'languages': value['languages']}}).encode('utf-8')
        parsed = decode_translation_response(GoogleTranslationRequest(operation='languages'), raw)['languages']
    if parsed != value['languages'] or text_hash(canonical(parsed)) != value['languages_sha256']:
        raise ValueError('Translation language cache failed its content check.')
    return value


def is_state_path(relative):
    if not isinstance(relative, str) or not relative.startswith(DIRECTORY + '/'):
        return False
    name = relative[len(DIRECTORY) + 1:]
    return bool(_JOB.fullmatch(name) or _CACHE.fullmatch(name))


def state_limit(relative):
    if not is_state_path(relative):
        raise ValueError('Unsupported translation backup sidecar.')
    return MAX_CACHE_BYTES if _CACHE.fullmatch(relative.rsplit('/', 1)[-1]) else MAX_JOB_BYTES


def validate_state_document(name, raw):
    if not isinstance(raw, bytes):
        raise ValueError('Translation checkpoint bytes are required.')
    job, cache = _JOB.fullmatch(name), _CACHE.fullmatch(name)
    if not (job or cache) or not 0 < len(raw) <= (MAX_JOB_BYTES if job else MAX_CACHE_BYTES):
        raise ValueError('Invalid translation checkpoint filename or size.')
    value = decode_state_json(raw)
    return (validate_translation_job(value, identity=job[1]) if job
            else validate_language_cache(value, profile_id=cache[1]))


def state_paths(root, *, cancelled=lambda: False):
    """Read-only inventory under the caller's application/state snapshot guards."""
    if cancelled():
        raise InterruptedError('Translation snapshot cancelled.')
    root = Path(root)
    folder = root
    for part in DIRECTORY.split('/'):
        if cancelled():
            raise InterruptedError('Translation snapshot cancelled.')
        folder = folder / part
        if not optional_present(folder):
            if cancelled():
                raise InterruptedError('Translation snapshot cancelled.')
            return ()
        local_path(folder)
        if not folder.is_dir():
            raise ValueError('Translation state needs ordinary local directories.')
    paths, jobs, caches, size = [], 0, 0, 0
    with os.scandir(folder) as entries:
        for count, entry in enumerate(entries, 1):
            if cancelled():
                raise InterruptedError('Translation snapshot cancelled.')
            if count > (MAX_JOBS + MAX_CACHES) * 4 + 16:
                raise ValueError('Translation checkpoint directory exceeds its entry budget.')
            path = Path(entry.path)
            info = regular(path)
            if _TRANSIENT.fullmatch(entry.name):
                continue
            relative = path.relative_to(root).as_posix()
            if not is_state_path(relative) or not 0 < info.st_size <= state_limit(relative):
                raise ValueError('Unexpected or oversized translation checkpoint.')
            jobs += bool(_JOB.fullmatch(entry.name))
            caches += bool(_CACHE.fullmatch(entry.name))
            size += info.st_size
            if jobs > MAX_JOBS or caches > MAX_CACHES or size > MAX_SNAPSHOT_BYTES:
                raise ValueError('Translation checkpoints exceed their snapshot budget.')
            paths.append(path)
    if cancelled():
        raise InterruptedError('Translation snapshot cancelled.')
    return tuple(sorted(paths))


@contextmanager
def snapshot_guard(root, *, cancelled=lambda: False):
    """Caller already holds app writer; never reacquire it from a backup."""
    def check():
        if cancelled():
            raise InterruptedError('Translation snapshot cancelled.')

    check()
    directory = Path(root) / DIRECTORY
    present = optional_present(directory)
    check()
    if not present:
        yield
        return
    check()
    local_path(directory)
    check()
    with state_write_guard(directory), ExitStack() as stack:
        check()
        paths = state_paths(root, cancelled=cancelled)
        for path in paths:
            check()
            if _JOB.fullmatch(path.name):
                stack.enter_context(snapshot_job_guard(directory, path.stem))
                check()
        check()
        yield


def validate_state_tree(db, root, *, cancelled=lambda: False):
    """Validate plain selected text and exact historical structured lineage."""
    from .translation_structure import validate_historical_sources
    for path in state_paths(root, cancelled=cancelled):
        if cancelled():
            raise InterruptedError('Translation snapshot cancelled.')
        relative = path.relative_to(root).as_posix()
        raw = read_bytes(path, maximum=state_limit(relative))
        if cancelled():
            raise InterruptedError('Translation snapshot cancelled.')
        value = validate_state_document(path.name, raw)
        if cancelled():
            raise InterruptedError('Translation snapshot cancelled.')
        if value.get('schema') in (STRUCTURED_SCHEMA, LOCAL_SCHEMA, QWEN_SCHEMA, LEGACY_QWEN3_SCHEMA, QWEN3_SCHEMA):
            validate_historical_sources(db, value['structure'], cancelled=cancelled)
    if cancelled():
        raise InterruptedError('Translation snapshot cancelled.')


class TranslationStore:
    def __init__(self, root):
        self.root = local_path(root)
        if not self.root.is_dir():
            raise ValueError('Choose an existing local library directory.')
        self.directory = local_path(self.root / DIRECTORY, must_exist=False)
        with exclusive_writer(self.root):
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            local_path(self.directory)

    def path(self, identity):
        if not isinstance(identity, str) or not re.fullmatch('[0-9a-f]{32}', identity):
            raise ValueError('Invalid translation job identity.')
        return self.directory / (identity + '.json')

    def cache_path(self, profile):
        if not isinstance(profile, ProviderProfile) or profile.provider not in TRANSLATION_PROVIDERS:
            raise ValueError('Choose a local, Google Basic v2 or Advanced v3 translation profile.')
        return self.directory / ('languages-' + profile.id + '.json')

    def load(self, identity):
        path = self.path(identity)
        return validate_state_document(path.name, read_bytes(path, maximum=MAX_JOB_BYTES))

    def save(self, value, *, new=False):
        if value.get('schema') == LEGACY_QWEN3_SCHEMA:
            raise ValueError('The previous Qwen3 recipe is read-only. Review a new translation job.')
        value['updated'] = now()
        validate_translation_job(value)
        self._publish(self.path(value['id']), value, new=new)

    def save_cache(self, profile, value, *, before_publish=None):
        path = self.cache_path(profile)
        validate_language_cache(value, profile_id=profile.id)
        schema = (QWEN3_CACHE_SCHEMA if profile.provider == QWEN3_TRANSLATION_PROVIDER else
                  QWEN_CACHE_SCHEMA if profile.provider == QWEN_TRANSLATION_PROVIDER else
                  LOCAL_CACHE_SCHEMA if profile.provider == LOCAL_TRANSLATION_PROVIDER else
                  ADVANCED_CACHE_SCHEMA if profile.provider == 'google-translation-v3' else CACHE_SCHEMA)
        if (value['schema'] != schema or value['profile_fingerprint'] != profile.fingerprint
                or value['endpoint'] != profile.endpoint or value['model'] != profile.model
                or value['request_hash'] != translation_request(
                    profile, operation='languages').fingerprint(profile)):
            raise ValueError('Language inventory must match the exact selected profile and request.')
        self._publish(path, value, before_publish=before_publish)

    def _publish(self, path, value, *, new=False, before_publish=None):
        payload = (canonical(value) + '\n').encode('utf-8')
        relative = path.relative_to(self.root).as_posix()
        if len(payload) > state_limit(relative):
            raise ValueError('Translation checkpoint exceeds its file budget.')
        with exclusive_writer(self.root), state_write_guard(self.directory):
            paths = state_paths(self.root)
            if new and path.exists():
                raise FileExistsError('This translation job already exists.')
            new_inventory = [item for item in paths if item != path]
            if sum(item.stat().st_size for item in new_inventory) + len(payload) > MAX_SNAPSHOT_BYTES:
                raise ValueError('Translation checkpoints exceed their snapshot budget.')
            jobs = sum(bool(_JOB.fullmatch(item.name)) for item in new_inventory) + bool(_JOB.fullmatch(path.name))
            caches = sum(bool(_CACHE.fullmatch(item.name)) for item in new_inventory) + bool(_CACHE.fullmatch(path.name))
            if jobs > MAX_JOBS or caches > MAX_CACHES:
                raise ValueError('Too many saved translation checkpoints.')
            # The profile store uses the same application writer. Validate the
            # live admission only after acquiring it, immediately before commit.
            if before_publish is not None:
                before_publish()
            atomic_json(path, value)

    def lock(self, identity):
        self.path(identity)
        return _job_guard(self.directory, identity)

    def identities(self):
        with state_write_guard(self.directory):
            return tuple(path.stem for path in state_paths(self.root) if _JOB.fullmatch(path.name))
