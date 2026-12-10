"""Typed translation checkpoints on the shared native publication protocol.

This namespace is separate from assistant tool plans. Archived approvals retain
their original library/profile/ledger bindings; loading a backup never rebinds
remote permission. Pure validators are shared with complete backup/restore.
"""
from contextlib import ExitStack, contextmanager
from datetime import datetime
from hashlib import sha256
import os
from pathlib import Path, PureWindowsPath
from ..backup_files import optional_present
import re

from .models import canonical, local_path, text
from .state import (atomic_json, now, read_bytes, read_json, regular,
                    snapshot_job_guard, state_write_guard, _job_guard)
from .validation import decode_state_json
from ..ingest.writer_guard import exclusive_writer
from ..providers import (GoogleTranslationRequest, JobApproval, ProviderProfile,
                         GOOGLE_TRANSLATION_ENDPOINT, GOOGLE_TRANSLATION_PROVIDERS, TRANSLATION_PROVIDERS,
                         LOCAL_TRANSLATION_PROVIDER, QWEN_TRANSLATION_PROVIDER,
                         decode_translation_response, decoded_translation_sha256,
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
QWEN_LEGACY_SCHEMA = 'carr-translation-job/5'
# Published /6 and /7 checkpoints keep their approved identifier-only
# partitions. New URL-aware jobs use the canonical unshared /8 schema.
QWEN_SHARED_SCHEMA = 'carr-translation-job/6'
QWEN_IDENTIFIER_SCHEMA = QWEN_SHARED_SCHEMA
QWEN_CANONICAL_SCHEMA = 'carr-translation-job/7'
QWEN_IDENTIFIER_SCHEMAS = (QWEN_IDENTIFIER_SCHEMA, QWEN_CANONICAL_SCHEMA)
QWEN_SCHEMA = 'carr-translation-job/8'
QWEN_SCHEMAS = (QWEN_LEGACY_SCHEMA, *QWEN_IDENTIFIER_SCHEMAS, QWEN_SCHEMA)
# Separate development lines used version 6 for Qwen and Hy-MT3. Preserve
# both historical formats through their exact provider/model binding. /7 is
# also shared with canonical Qwen; never reinterpret or rewrite old receipts.
HYMT_LEGACY_SCHEMA = 'carr-translation-job/6'
HYMT_SCHEMA = 'carr-translation-job/7'
HYMT_SCHEMAS = (HYMT_LEGACY_SCHEMA, HYMT_SCHEMA)
# Context schemas are separate from historical source-only Hy-MT3 jobs.
HYMT_CONTEXT_SCHEMA = 'carr-translation-job/10'
HYMT_NEW_CONTEXT_SCHEMA = 'carr-translation-job/11'
HYMT_CONTEXT_SCHEMAS = (HYMT_CONTEXT_SCHEMA, HYMT_NEW_CONTEXT_SCHEMA)
HYMT_TERMINOLOGY_SCHEMA = 'carr-translation-job/12'
HYMT_MODEL = 'hy-mt3-7b-q8_0-llama-cpu-1'
HYMT_CHUNK_BYTES = 512
LOCAL_CACHE_SCHEMA = 'carr-translation-languages/3'
QWEN_CACHE_SCHEMA = 'carr-translation-languages/4'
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
    return parts_and_mask(value['source_text'], value.get('structure'),
                          splitter=job_splitter(value))


def job_section_boundaries(value, *, cancelled=lambda: False):
    """Exact section starts, including literal inter-document separators."""
    from .translation_structure import section_parts
    if cancelled():
        raise InterruptedError('Translation document validation cancelled.')
    boundaries = set()
    document = value.get('structure')
    if document is not None:
        splitter = job_splitter(value)
        cursor = 0
        for index, item in enumerate(document['documents']):
            if cancelled():
                raise InterruptedError('Translation document validation cancelled.')
            if index:
                boundaries.add(cursor)
                cursor += 1  # The retained literal separator between documents.
            for section in item['sections']:
                if cancelled():
                    raise InterruptedError('Translation document validation cancelled.')
                boundaries.add(cursor)
                cursor += len(section_parts(section, splitter=splitter))
    return frozenset(boundaries)


def translation_chunk_boundaries(value, *, cancelled=lambda: False):
    """Preserve the canonical helper name and its mutable-set return contract."""
    return set(job_section_boundaries(value, cancelled=cancelled))


def output_increment(parts, receipts, index, result, boundaries):
    """Count the same derivative seam as the final renderer, without allocation."""
    from .translation_structure import missing_chunk_separator
    size = len(result)
    if index and index not in boundaries:
        size += len(missing_chunk_separator(parts[index - 1], parts[index],
                                           receipts[index - 1]['text'], result))
    return size


def rendered_translation(value, *, cancelled=lambda: False):
    """Assemble a validated checkpoint's accepted prefix without changing it."""
    from .translation_structure import join_translation_chunks
    if cancelled():
        raise InterruptedError('Translation document validation cancelled.')
    parts, _ = job_parts(value)
    receipts = value['receipts']
    if len(receipts) > len(parts):
        raise ValueError('The translated chunk inventory does not match its source.')
    boundaries = job_section_boundaries(value, cancelled=cancelled)
    return join_translation_chunks(parts[:len(receipts)], [row['text'] for row in receipts],
                                   boundaries=boundaries, cancelled=cancelled)


_HYMT_SENTENCE_END = re.compile(r'[.!?…][»”’"\')\]]*(?=\s)')
_HYMT_SENTENCE_ABBR = re.compile(r'(?:\b(?:Mr|Mrs|Ms|Dr|Prof|St|No|vs|etc|e\.g|i\.e|Fig|Eq|Vol|pp|Rev|Inc|Ltd|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec|т\.д|т\.п|ім|вул|проф|р|м|рис|табл|ст|напр|див|обл|тис|млн|грн|ред|акад|доц|ін)|\b[^\W\d_])\.$', re.IGNORECASE)
_HYMT_SENTENCE_OPENERS = '«“‘"\'(['


def _hymt_sentence_end(value, start, end):
    sample = value[start:min(len(value), end+1)]
    candidates = []
    for match in _HYMT_SENTENCE_END.finditer(sample):
        boundary = start + match.end()
        if boundary > end or boundary < start+(end-start)//2:
            continue
        prefix = sample[:match.end()].rstrip('»”’"\')]')
        if prefix.endswith('.') and _HYMT_SENTENCE_ABBR.search(prefix):
            continue
        # A punctuation mark followed by a lowercase reporting clause or
        # a dialogue dash/comma is not positive evidence of a sentence seam.
        # Look past whitespace even when it crosses the 512-byte window.
        # Bound the lookahead; no full-tail slicing or quadratic scans.
        following = value[boundary:boundary+64].lstrip()
        following = following.lstrip(_HYMT_SENTENCE_OPENERS).lstrip()
        if not following or not following[0].isupper():
            continue
        candidates.append(boundary)
    return candidates[-1] if candidates else None


def _hymt_split_text(value, *, sentence_boundaries=False):
    """Keep historical UTF-8 boundaries unless a new checkpoint opts in."""
    text(value, 'selected translation text', maximum=MAX_SOURCE_CHARACTERS, empty=True)
    if not value:
        raise ValueError('Choose nonempty translation text.')
    parts, start = [], 0
    while start < len(value):
        end, size = start, 0
        whitespace = value[start].isspace()
        while end < len(value):
            if whitespace and not value[end].isspace():
                break
            width = len(value[end].encode('utf-8'))
            if size + width > HYMT_CHUNK_BYTES:
                break
            size += width
            end += 1
        if not whitespace:
            if end < len(value):
                boundary = _hymt_sentence_end(value, start, end) if sentence_boundaries else None
                if boundary is None:
                    boundary = max((index for index in range(start + (end - start) // 2, end)
                                    if value[index].isspace()), default=-1)
                if boundary > start:
                    end = boundary
            while end > start and value[end - 1].isspace():
                end -= 1
        parts.append(value[start:end])
        start = end
    return tuple(parts)


def _hymt_sentence_split_text(value):
    return _hymt_split_text(value, sentence_boundaries=True)


def profile_splitter(provider, model=None, *, schema=None):
    if schema in (*HYMT_CONTEXT_SCHEMAS, HYMT_TERMINOLOGY_SCHEMA):
        if provider != LOCAL_TRANSLATION_PROVIDER or model not in (None, HYMT_MODEL):
            raise ValueError('Explicit context requires the local Hy-MT3 translator.')
        return (_hymt_sentence_split_text if schema in (HYMT_NEW_CONTEXT_SCHEMA, HYMT_TERMINOLOGY_SCHEMA)
                else _hymt_split_text)
    if provider == LOCAL_TRANSLATION_PROVIDER and model == HYMT_MODEL:
        if schema not in (None, *HYMT_SCHEMAS):
            raise ValueError('The selected Hy-MT3 checkpoint version is not supported.')
        return _hymt_split_text
    if schema == QWEN_SCHEMA and provider != QWEN_TRANSLATION_PROVIDER:
        raise ValueError('The selected Qwen checkpoint version requires the Qwen provider.')
    if provider == QWEN_TRANSLATION_PROVIDER:
        from .translation_qwen import split_text as qwen_split_text, legacy_split_text, identifier_split_text
        if schema == QWEN_LEGACY_SCHEMA:
            return legacy_split_text
        if schema in QWEN_IDENTIFIER_SCHEMAS:
            return identifier_split_text
        if schema not in (None, QWEN_SCHEMA):
            raise ValueError('The selected Qwen checkpoint version is not supported.')
        return qwen_split_text
    return None


def is_hymt_job(value):
    profile = value.get('profile')
    return (value.get('schema') in (*HYMT_CONTEXT_SCHEMAS, HYMT_TERMINOLOGY_SCHEMA)
            or value.get('schema') in HYMT_SCHEMAS
            and type(profile) is dict
            and profile.get('provider') == LOCAL_TRANSLATION_PROVIDER
            and profile.get('model') == HYMT_MODEL)


def job_splitter(value):
    # The persisted version owns request boundaries. A historical schema4 Hy
    # label must never reinterpret approvals, accepted receipts or exports.
    if value.get('schema') in (*HYMT_CONTEXT_SCHEMAS, HYMT_TERMINOLOGY_SCHEMA):
        profile = value.get('profile')
        if type(profile) is not dict or profile.get('model') != HYMT_MODEL:
            raise ValueError('Explicit context requires the exact local Hy-MT3 model.')
        return profile_splitter(profile.get('provider'), profile.get('model'), schema=value['schema'])
    if is_hymt_job(value):
        return _hymt_split_text
    profile = value.get('profile')
    provider = profile.get('provider') if type(profile) is dict else None
    if value.get('schema') in HYMT_SCHEMAS and provider != QWEN_TRANSLATION_PROVIDER:
        if provider != LOCAL_TRANSLATION_PROVIDER or profile.get('model') != HYMT_MODEL:
            raise ValueError('The selected Hy checkpoint must bind its exact local model.')
        return _hymt_split_text
    # Do not pass a historical local model to profile_splitter: a /4 Hy job
    # retains the original generic partition alongside the later Hy policies.
    return profile_splitter(provider, schema=value.get('schema'))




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


def terminology_inventory(parts, mask, inventory):
    """JSON-shaped reviewed terms, indexed by exact persisted chunk inventory."""
    if (type(inventory) is not list or len(inventory) != len(parts)
            or len(mask) != len(parts) or not any(item is not None for item in inventory)):
        raise ValueError('Choose an exact per-chunk terminology inventory.')
    result = []
    for part, remote, item in zip(parts, mask, inventory):
        if item is None:
            result.append(None)
            continue
        if (not remote or type(item) is not list or not 1 <= len(item) <= 8
                or any(type(pair) is not list or len(pair) != 2 for pair in item)):
            raise ValueError('Invalid reviewed terminology chunk.')
        from ..providers import validate_terminology
        terms = tuple(tuple(pair) for pair in item)
        validate_terminology(part, terms)
        result.append([list(pair) for pair in terms])
    return result


def job_request_options(job, index):
    if job.get('schema') == HYMT_TERMINOLOGY_SCHEMA:
        item = job['terminology'][index]
        return {'terms': None if item is None else tuple(tuple(pair) for pair in item)}
    return {'background': job.get('background')}


def validate_translation_job(value, *, identity=None):
    if type(value) is not dict:
        raise ValueError('Invalid typed translation checkpoint.')
    advanced = is_advanced_job(value)
    contextual = value.get('schema') in HYMT_CONTEXT_SCHEMAS
    terminological = value.get('schema') == HYMT_TERMINOLOGY_SCHEMA
    local = value.get('schema') in (LOCAL_SCHEMA, *QWEN_SCHEMAS, HYMT_SCHEMA, *HYMT_CONTEXT_SCHEMAS, HYMT_TERMINOLOGY_SCHEMA)
    structured = value.get('schema') in (STRUCTURED_SCHEMA, LOCAL_SCHEMA, *QWEN_SCHEMAS, HYMT_SCHEMA, *HYMT_CONTEXT_SCHEMAS, HYMT_TERMINOLOGY_SCHEMA)
    keys = {'schema', 'id', 'library_root', 'ledger_identity', 'created', 'updated', 'status',
            'profile', 'title', 'source_text', 'source_sha256', 'source_language',
            'target_language', 'language_catalog_sha256', 'approval', 'allocations',
            'receipts', 'pending'}
    if advanced or structured:
        keys.add('glossary')
    if structured:
        keys.add('structure')
    if contextual:
        keys.add('background')
    if terminological:
        keys.add('terminology')
    if (set(value) != keys or value['schema'] not in (SCHEMA, ADVANCED_SCHEMA, STRUCTURED_SCHEMA, LOCAL_SCHEMA, *QWEN_SCHEMAS, HYMT_SCHEMA, *HYMT_CONTEXT_SCHEMAS, HYMT_TERMINOLOGY_SCHEMA)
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
    parts, mask = job_parts(value)
    if value['source_sha256'] != text_hash(value['source_text']):
        raise ValueError('The immutable translation source failed its hash check.')
    _hash(value['language_catalog_sha256'])
    try:
        profile = ProviderProfile.from_dict(value['profile'])
    except (TypeError, ValueError):
        raise ValueError('Invalid translation profile binding.') from None
    hymt = is_hymt_job(value)
    expected_provider = (LOCAL_TRANSLATION_PROVIDER if hymt else
                         QWEN_TRANSLATION_PROVIDER if value['schema'] in QWEN_SCHEMAS else
                         LOCAL_TRANSLATION_PROVIDER if local else
                         'google-translation-v3' if advanced else 'google-translation-v2')
    if (profile.provider != expected_provider or (not local and not profile.credential_ref)
            or hymt and profile.model != HYMT_MODEL):
        raise ValueError('Translation must bind the connected provider declared by its checkpoint version.')
    glossary = value['glossary'] if advanced else ''
    if structured and not advanced and value['glossary'] != '':
        raise ValueError('Basic v2 does not support an Advanced glossary.')
    if contextual and type(value['background']) is not str:
        raise ValueError('A contextual translation must retain its exact explicit background.')
    if terminological:
        terminology_inventory(parts, mask, value['terminology'])
    # Reuse only pure request identities inside this fresh validation call.
    # Every ordered part and receipt is still checked, including duplicates.
    # Do not use caller-defined hashing/equality before typed request admission.
    request_hashes_by_text, part_request_hashes = {}, []
    for index, (part, remote) in enumerate(zip(parts, mask)):
        if not remote:
            part_request_hashes.append(None)
            continue
        options = job_request_options(value, index)
        # Equal source text can have different explicitly reviewed meanings.
        cache_key = (part, options.get('terms')) if type(part) is str else None
        if cache_key is not None and cache_key in request_hashes_by_text:
            fingerprint = request_hashes_by_text[cache_key]
        else:
            request = translation_request(profile, part, value['source_language'],
                                          value['target_language'], glossary=glossary, **options)
            fingerprint = request.fingerprint(profile)
            if cache_key is not None:
                request_hashes_by_text[cache_key] = fingerprint
        part_request_hashes.append(fingerprint)
    request_hashes = tuple(digest for digest in part_request_hashes if digest is not None)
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
    boundaries = job_section_boundaries(value)
    receipt_keys = {'index', 'source_sha256', 'text', 'translation_sha256',
                    'detected_source', 'operation_id', 'request_hash', 'response_sha256'}
    if advanced:
        receipt_keys.update(('reported_model', 'glossary'))
    for index, row in enumerate(receipts):
        if (type(row) is not dict or (set(row) != receipt_keys
                and (not mask[index] or set(row) != receipt_keys | {'decoded_sha256'}))
                or type(row['index']) is not int or row['index'] != index):
            raise ValueError('Invalid translation receipt order.')
        # Qwen keeps a contiguous whitespace run as one literal receipt. Its
        # bound is the exact validated source chunk, not the provider output cap.
        raw_text = row['text']
        if not mask[index] and type(raw_text) is str and len(raw_text) > len(parts[index]):
            raise ValueError('Whitespace and literal structure must be preserved without a provider request.')
        maximum = 200000 if mask[index] else len(parts[index])
        translated = text(raw_text, 'accepted translation text', maximum=maximum, empty=True)
        if (row['source_sha256'] != text_hash(parts[index])
                or row['translation_sha256'] != text_hash(translated)):
            raise ValueError('An accepted translation chunk failed its content check.')
        output_size += output_increment(parts, receipts, index, translated, boundaries)
        if output_size > MAX_OUTPUT_CHARACTERS:
            raise ValueError('Translation output exceeds its storage budget.')
        if mask[index]:
            if (not translated.strip() or row['operation_id'] != value['id'] + '_' + str(index)
                    or row['request_hash'] != part_request_hashes[index]):
                raise ValueError('A translation receipt does not match its approved request.')
            _hash(row['response_sha256'])
            language_pattern = _ADVANCED_LANGUAGE if advanced or local else _LANGUAGE
            if row['detected_source'] is not None and (
                    not isinstance(row['detected_source'], str) or not language_pattern.fullmatch(row['detected_source'])):
                raise ValueError('Invalid detected source language.')
            if ('decoded_sha256' in row and row['decoded_sha256'] !=
                    decoded_translation_sha256(translated, row['detected_source'])):
                raise ValueError('Invalid decoded translation evidence.')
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
            or value['schema'] not in (CACHE_SCHEMA, ADVANCED_CACHE_SCHEMA, LOCAL_CACHE_SCHEMA, QWEN_CACHE_SCHEMA)
            or not isinstance(value['profile_id'], str)
            or not re.fullmatch('[a-zA-Z0-9_-]{1,100}', value['profile_id'])
            or (profile_id is not None and value['profile_id'] != profile_id)
            or not isinstance(value['operation_id'], str)
            or not re.fullmatch('[0-9a-f]{32}', value['operation_id'])):
        raise ValueError('Invalid translation language cache.')
    advanced = value['schema'] == ADVANCED_CACHE_SCHEMA
    local = value['schema'] in (LOCAL_CACHE_SCHEMA, QWEN_CACHE_SCHEMA)
    if not advanced and not local and (value['endpoint'] != GOOGLE_TRANSLATION_ENDPOINT or value['model'] != 'nmt'):
        raise ValueError('Invalid Basic v2 language-cache endpoint or model.')
    _stamp(value['fetched_at'])
    for field in ('profile_fingerprint', 'languages_sha256', 'request_hash', 'response_sha256'):
        _hash(value[field])
    if value['schema'] == QWEN_CACHE_SCHEMA:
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
        if value.get('schema') in (STRUCTURED_SCHEMA, LOCAL_SCHEMA, *QWEN_SCHEMAS, HYMT_SCHEMA, *HYMT_CONTEXT_SCHEMAS, HYMT_TERMINOLOGY_SCHEMA):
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
        value['updated'] = now()
        validate_translation_job(value)
        self._publish(self.path(value['id']), value, new=new)

    def save_cache(self, profile, value, *, before_publish=None):
        path = self.cache_path(profile)
        validate_language_cache(value, profile_id=profile.id)
        schema = (QWEN_CACHE_SCHEMA if profile.provider == QWEN_TRANSLATION_PROVIDER else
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
