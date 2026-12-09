"""Passive, typed remote-transcript snapshots; never credentials or consent.

A whole job owns its recording, frozen request and result. Restoring these
files does not restore a provider profile, ledger reservation or send authority.
"""
from contextlib import contextmanager, ExitStack
from datetime import datetime
from hashlib import sha256
import os
from pathlib import Path, PurePosixPath
import re

from .audio import jobs
from .audio.model_manifest import local_path
from .backup_files import optional_present
from .provider_stt import (ENDPOINT, MODEL, PROVIDER, PROTOCOL, SUFFIXES,
    MAX_INPUT_BYTES, MAX_RESPONSE_BYTES, SpeechToTextRequest, canonical, read_audio, response)

DIRECTORY = 'remote-transcription-jobs'
JOB_SCHEMA = 'carr-remote-transcription-job/1'
STATE_SCHEMA = 'carr-remote-transcription-state/1'
RECEIPT_SCHEMA = 'carr-remote-transcription-receipt/1'
MAX_JOBS = 1000
MAX_JOB_BYTES = 64 * 1024**2
MAX_SNAPSHOT_BYTES = 16 * 1024**3
MAX_METADATA = 16384
_ID = re.compile('[0-9a-f]{32}\\Z')
_HASH = re.compile('[0-9a-f]{64}\\Z')
RESULT_FILES = ('provider-response.json', 'transcript.json', 'transcript.txt', 'receipt.json')


def stopped(cancelled):
    if cancelled():
        raise InterruptedError('Remote transcript operation stopped; retained data remains available.')


def _fields(value, names):
    if type(value) is not dict or set(value) != set(names):
        raise ValueError('Remote transcript record has unknown or missing fields.')


def _hash(value):
    if type(value) is not str or not _HASH.fullmatch(value):
        raise ValueError('Invalid remote transcript content identity.')
    return value


def _time(value):
    if type(value) is not str or len(value) > 64:
        raise ValueError('Invalid remote transcript timestamp.')
    try:
        if datetime.fromisoformat(value).utcoffset() is None:
            raise ValueError
    except (ValueError, OverflowError):
        raise ValueError('Invalid remote transcript timestamp.') from None


def regular(path):
    info = jobs.regular_file(local_path(path))
    if info.st_nlink != 1:
        raise ValueError('Remote transcript files must not have hard-link aliases.')
    return info


def read_bytes(path, maximum, *, cancelled=lambda: False):
    stopped(cancelled)
    info = regular(path)
    if not 0 <= info.st_size <= maximum:
        raise ValueError('Remote transcript file exceeds its byte allowance.')
    blocks, remaining = [], info.st_size
    with jobs.verified_reader(path, expected_identity=jobs.file_identity(info)) as stream:
        while remaining:
            stopped(cancelled)
            block = stream.read(min(1024**2, remaining))
            if not block:
                raise ValueError('Remote transcript file was truncated.')
            blocks.append(block)
            remaining -= len(block)
        stopped(cancelled)
        if stream.read(1):
            raise ValueError('Remote transcript file grew during verification.')
    stopped(cancelled)
    return b''.join(blocks)


def validate_definition(value, identity):
    _fields(value, ('schema', 'id', 'created', 'title', 'origin_root', 'profile',
        'profile_fingerprint', 'request', 'source_provenance', 'estimate_micros',
        'budget_micros', 'currency', 'mode'))
    if (value['schema'] != JOB_SCHEMA or value['id'] != identity
            or type(identity) is not str or not _ID.fullmatch(identity)):
        raise ValueError('Invalid remote transcript job identity.')
    _time(value['created'])
    title = value['title']
    if type(title) is not str or not title.strip() or len(title) > 200 or any(ord(c) < 32 for c in title):
        raise ValueError('Choose a bounded plain-text transcript title.')
    canonical(value)
    from .reader.narration import _original_path
    _original_path(value['origin_root'])
    _fields(value['source_provenance'], ('path', 'audio'))
    _original_path(value['source_provenance']['path'])
    profile = value['profile']
    _fields(profile, ('id', 'name', 'provider', 'endpoint', 'model', 'capabilities'))
    if type(profile['capabilities']) is not list:
        raise ValueError('Invalid retained remote transcription capabilities.')
    from .providers import ProviderProfile
    ProviderProfile(**{**profile, 'capabilities': tuple(profile['capabilities']),
                       'credential_ref': None, 'local': False})
    if (profile['provider'] != PROVIDER or profile['endpoint'] != ENDPOINT
            or profile['model'] != MODEL or profile['capabilities'] != ['stt']):
        raise ValueError('Unsupported retained remote transcription profile.')
    _hash(value['profile_fingerprint'])
    for key in ('estimate_micros', 'budget_micros'):
        if type(value[key]) is not int or not 1 <= value[key] <= 10**12:
            raise ValueError('Review a positive bounded remote cost reservation.')
    if (value['estimate_micros'] > value['budget_micros']
            or type(value['currency']) is not str or not re.fullmatch('[A-Z]{3}', value['currency'])
            or value['mode'] not in ('LOCAL_ONLY', 'APPROVED_REMOTE', 'HYBRID')):
        raise ValueError('Invalid remote cost or network mode review.')
    request = value['request']
    _fields(request, ('schema', 'audio', 'fields', 'enable_logging'))
    _fields(request['audio'], ('sha256', 'size_bytes', 'suffix'))
    audio = request['audio']
    if (request['schema'] != PROTOCOL or request['enable_logging'] is not True
            or audio['suffix'] not in SUFFIXES or type(audio['size_bytes']) is not int
            or not 0 < audio['size_bytes'] <= MAX_INPUT_BYTES):
        raise ValueError('Invalid retained selected recording.')
    _hash(audio['sha256'])
    if canonical(value['source_provenance']['audio']) != canonical(audio):
        raise ValueError('The retained recording and its original provenance disagree.')
    if type(request['fields']) is not dict:
        raise ValueError('Invalid retained transcription fields.')
    return value


def read_definition(job, *, cancelled=lambda: False):
    job = jobs.checked_directory(job)
    raw = read_bytes(job / 'job.json', MAX_METADATA, cancelled=cancelled)
    value = jobs.decode_json_bytes(raw)
    validate_definition(value, job.name)
    expected = value['request']['audio']
    _, _, audio = read_audio(job / ('source' + expected['suffix']), expected=expected, cancelled=cancelled)
    request = SpeechToTextRequest(audio, expected['suffix'], value['request']['fields'].get('language_code', 'auto'))
    if canonical(request.metadata()) != canonical(value['request']):
        raise ValueError('The retained request changed beyond its reviewed fields.')
    if read_bytes(job / 'job.json', MAX_METADATA, cancelled=cancelled) != raw:
        raise ValueError('The remote transcript definition changed during verification.')
    return value, request, sha256(canonical(value)).hexdigest()


def validate_status(value, identity, definition_sha):
    _fields(value, ('schema', 'id', 'job_sha256', 'state', 'updated', 'reason'))
    if (value['schema'] != STATE_SCHEMA or value['id'] != identity
            or value['job_sha256'] != definition_sha
            or value['state'] not in ('prepared', 'dispatching', 'attention', 'complete')
            or value['reason'] not in ('none', 'stopped_before_send', 'uncertain_charge',
                                     'retained_result', 'publication_attention')):
        raise ValueError('Invalid remote transcription state.')
    _time(value['updated'])
    return value


def verify_result(job, definition=None, request=None, definition_sha=None, *, cancelled=lambda: False):
    if definition is None:
        definition, request, definition_sha = read_definition(job, cancelled=cancelled)
    result = jobs.checked_directory(Path(job) / 'result')
    if {entry.name for entry in result.iterdir()} != set(RESULT_FILES):
        raise ValueError('Remote transcription result inventory changed.')
    raw = read_bytes(result / 'provider-response.json', MAX_RESPONSE_BYTES, cancelled=cancelled)
    transcript = response(raw)
    encoded = canonical(transcript) + b'\n'
    text = transcript['text'].encode('utf-8')
    if (read_bytes(result / 'transcript.json', MAX_RESPONSE_BYTES, cancelled=cancelled) != encoded
            or read_bytes(result / 'transcript.txt', 2 * 1024**2, cancelled=cancelled) != text):
        raise ValueError('Remote transcript derivatives differ from the retained provider response.')
    envelope = jobs.decode_json_bytes(read_bytes(result / 'receipt.json', MAX_METADATA, cancelled=cancelled))
    _fields(envelope, ('schema', 'payload', 'sha256'))
    payload = envelope['payload']
    _fields(payload, ('job_sha256', 'profile_fingerprint', 'request_sha256', 'raw_response_sha256',
        'transcript_sha256', 'text_sha256', 'input', 'estimated_micros', 'currency', 'provider_charge', 'completed'))
    _time(payload['completed'])
    expected = {'job_sha256': definition_sha, 'profile_fingerprint': definition['profile_fingerprint'],
        'request_sha256': sha256(canonical({'profile': definition['profile_fingerprint'],
                                          'request': request.metadata()})).hexdigest(),
        'raw_response_sha256': sha256(raw).hexdigest(), 'transcript_sha256': sha256(encoded).hexdigest(),
        'text_sha256': sha256(text).hexdigest(), 'input': definition['request']['audio'],
        'estimated_micros': definition['estimate_micros'], 'currency': definition['currency'],
        'provider_charge': 'unknown; estimate is not an actual bill', 'completed': payload['completed']}
    if (envelope['schema'] != RECEIPT_SCHEMA or canonical(payload) != canonical(expected)
            or envelope['sha256'] != sha256(canonical(payload)).hexdigest()):
        raise ValueError('The remote transcript provenance no longer binds its exact request and result.')
    stopped(cancelled)
    return {'definition': definition, 'receipt': envelope, 'transcript': transcript,
            'result_root': str(result), 'historical': True, 'send_authority': False}


def _split(relative):
    if type(relative) is not str or '\\' in relative:
        return None
    path = PurePosixPath(relative)
    if (len(path.parts) not in (3, 4) or path.parts[0] != DIRECTORY
            or not _ID.fullmatch(path.parts[1]) or str(path) != relative):
        return None
    tail = path.parts[2:]
    return path.parts[1], tail


def is_state_path(relative):
    split = _split(relative)
    if split is None:
        return False
    _, tail = split
    return ((len(tail) == 1 and (tail[0] in ('job.json', 'status.json')
             or tail[0].startswith('source') and tail[0][len('source'):] in SUFFIXES))
            or len(tail) == 2 and tail[0] == 'result' and tail[1] in RESULT_FILES)


def state_limit(relative):
    if not is_state_path(relative):
        raise ValueError('Unknown remote transcript snapshot path.')
    name = PurePosixPath(relative).name
    return (MAX_INPUT_BYTES if name.startswith('source') else 2 * 1024**2 if name == 'transcript.txt'
            else MAX_RESPONSE_BYTES if name in ('provider-response.json', 'transcript.json') else MAX_METADATA)


def allows_empty(relative):
    return is_state_path(relative) and relative.endswith('/result/transcript.txt')


def _children(path, maximum):
    jobs.checked_directory(path)
    result = []
    with os.scandir(path) as iterator:
        for entry in iterator:
            if len(result) >= maximum:
                raise ValueError('Remote transcription namespace exceeds its entry allowance.')
            result.append(Path(entry.path))
    return sorted(result)


def state_paths(root, *, cancelled=lambda: False):
    root = Path(root)
    namespace = root / DIRECTORY
    if not optional_present(namespace):
        return ()
    paths, total, count = [], 0, 0
    for job in _children(namespace, MAX_JOBS + 1):
        stopped(cancelled)
        if job.name == '.render.lock':
            regular(job)
            continue
        if re.fullmatch(r'\.stt-job-[A-Za-z0-9_-]{1,128}', job.name):
            jobs.checked_directory(job)
            continue
        if not _ID.fullmatch(job.name):
            raise ValueError('Unexpected remote transcription job namespace.')
        count += 1
        if count > MAX_JOBS:
            raise ValueError('Too many retained remote transcription jobs.')
        job_bytes = 0
        for child in _children(job, 16):
            stopped(cancelled)
            if child.name == '.render.lock':
                regular(child)
                continue
            if child.name.startswith('.checkpoint-') and re.fullmatch(r'\.checkpoint-[A-Za-z0-9_-]{1,128}', child.name):
                regular(child)
                continue
            if child.name.startswith('.stt-result-') and re.fullmatch(r'\.stt-result-[A-Za-z0-9_-]{1,128}', child.name):
                jobs.checked_directory(child)
                continue
            members = _children(child, len(RESULT_FILES)) if child.name == 'result' else (child,)
            for path in members:
                relative = path.relative_to(root).as_posix()
                if not is_state_path(relative):
                    raise ValueError('Unexpected remote transcription snapshot member.')
                info = regular(path)
                if not (0 if allows_empty(relative) else 1) <= info.st_size <= state_limit(relative):
                    raise ValueError('Remote transcription snapshot member exceeds its byte allowance.')
                job_bytes += info.st_size
                paths.append(path)
        if job_bytes > MAX_JOB_BYTES:
            raise ValueError('Remote transcript job exceeds its snapshot allowance.')
        total += job_bytes
        if total > MAX_SNAPSHOT_BYTES:
            raise ValueError('Remote transcripts exceed their aggregate snapshot allowance.')
    stopped(cancelled)
    return tuple(sorted(paths))


@contextmanager
def snapshot_guard(root, *, cancelled=lambda: False):
    namespace = Path(root) / DIRECTORY
    if not optional_present(namespace):
        yield
        return
    with jobs.project_lock(namespace), ExitStack() as stack:
        before = state_paths(root, cancelled=cancelled)
        for identity in sorted({_split(path.relative_to(root).as_posix())[0] for path in before}):
            stopped(cancelled)
            stack.enter_context(jobs.project_lock(namespace / identity))
        yield
        if state_paths(root, cancelled=cancelled) != before:
            raise ValueError('Remote transcript inventory changed during its snapshot.')


def validate_state_tree(db, root, *, cancelled=lambda: False):
    paths = state_paths(root, cancelled=cancelled)
    for identity in sorted({_split(path.relative_to(root).as_posix())[0] for path in paths}):
        stopped(cancelled)
        job = Path(root) / DIRECTORY / identity
        definition, request, digest = read_definition(job, cancelled=cancelled)
        status = jobs.decode_json_bytes(read_bytes(job / 'status.json', MAX_METADATA, cancelled=cancelled))
        validate_status(status, identity, digest)
        has_result = optional_present(job / 'result')
        if status['state'] == 'complete' and not has_result:
            raise ValueError('The completed remote transcript lost its retained result.')
        if has_result:
            verify_result(job, definition, request, digest, cancelled=cancelled)
        expected = {'job.json', 'status.json', 'source' + definition['request']['audio']['suffix']}
        if has_result:
            expected.update('result/' + name for name in RESULT_FILES)
        if {path.relative_to(job).as_posix() for path in paths if path.is_relative_to(job)} != expected:
            raise ValueError('The remote transcription job contains undeclared or missing retained files.')
    stopped(cancelled)
