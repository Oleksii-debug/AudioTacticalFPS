"""Typed, retained remote transcription over the current provider and job owners.

Only one explicitly reviewed local audio file is uploaded. This module supplies
data contracts and text rendering; the current TranscriptionService owns jobs,
the current ProviderGateway owns paid requests, and capture_process owns children.
"""
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
from time import time

from .audio.jobs import verified_reader
from .audio.model_manifest import local_path

MODEL = 'scribe_v2'
PROTOCOL = 'elevenlabs-stt-v1'
JOB_SCHEMA = 'carr-remote-transcription-job/1'
TRANSCRIPT_SCHEMA = 'carr-remote-transcript/1'
ATTEMPT_SCHEMA = 'carr-remote-transcription-attempt/1'
USAGE_SCHEMA = 'carr-remote-transcription-usage/1'
COMPLETION_SCHEMA = 'carr-remote-transcription-completion/1'
MAX_INPUT_BYTES = 24 * 1024**2
MAX_RESPONSE_BYTES = 8 * 1024**2
MAX_TEXT_CHARACTERS = 100000
MAX_WORDS = 10000
MAX_REVIEW_SECONDS = 300
MAX_CALL_SECONDS = 120
SUFFIXES = frozenset(('.wav', '.flac', '.mp3', '.m4a', '.ogg', '.opus',
                      '.aac', '.wma', '.webm', '.mp4', '.mkv'))
RETENTION = ('The selected recording is sent to ElevenLabs under your account. '
             'Normal service retention applies; enterprise zero-retention is not enabled. '
             'The estimate is a local reservation, not a provider-enforced price cap. '
             'Language coverage and transcript quality have not been independently qualified.')
_HASH = re.compile(r'[0-9a-f]{64}\Z')
_ID = re.compile(r'[0-9a-f]{32}\Z')


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def fingerprint(value):
    return sha256(canonical(value)).hexdigest()


def _fields(value, names, label):
    if type(value) is not dict or set(value) != set(names):
        raise ValueError('Invalid ' + label + ' fields.')
    return value


def _hash(value):
    if type(value) is not str or not _HASH.fullmatch(value):
        raise ValueError('Invalid remote transcription content identity.')
    return value


def _id(value):
    if type(value) is not str or not _ID.fullmatch(value):
        raise ValueError('Invalid remote transcription operation identity.')
    return value


def _stop(cancelled):
    if cancelled():
        raise InterruptedError('Remote transcription stopped; review any possible charge before retrying.')


def review_current(expires_at):
    now = time()
    if (type(expires_at) not in (int, float) or not math.isfinite(expires_at)
            or not now < expires_at <= now + MAX_REVIEW_SECONDS):
        raise ValueError('The explicit audio-upload review expired; review this exact job again.')


def profile_for_transcription(profile):
    from .providers import ProviderProfile
    if (type(profile) is not ProviderProfile or profile.provider != 'elevenlabs'
            or profile.capabilities != ('transcription',) or profile.model != MODEL
            or profile.local):
        raise ValueError('Choose a dedicated ElevenLabs scribe_v2 transcription profile.')
    return profile


@dataclass(frozen=True)
class TranscriptionRequest:
    """Only portable audio identity and reviewed options enter its fingerprint."""
    sha256: str
    size_bytes: int
    suffix: str
    language: str = 'auto'

    def __post_init__(self):
        _hash(self.sha256)
        if (type(self.size_bytes) is not int or not 0 < self.size_bytes <= MAX_INPUT_BYTES
                or type(self.suffix) is not str or self.suffix not in SUFFIXES):
            raise ValueError('Choose one supported recording of at most 24 MiB.')
        if type(self.language) is not str or not re.fullmatch(r'auto|[a-z]{2,3}', self.language):
            raise ValueError('Choose auto or an explicit ISO-639-1/3 language code.')

    @property
    def capability(self):
        return 'transcription'

    @property
    def audio(self):
        return dict(sha256=self.sha256, size_bytes=self.size_bytes, suffix=self.suffix)

    def payload(self):
        fields = dict(model_id=MODEL, timestamps_granularity='word', diarize=False,
                      tag_audio_events=False, use_multi_channel=False, webhook=False,
                      no_verbatim=False, use_speaker_library=False,
                      detect_speaker_roles=False, file_format='other')
        if self.language != 'auto':
            fields['language_code'] = self.language
        return dict(schema=PROTOCOL, audio=self.audio, fields=fields, enable_logging=True)

    def fingerprint(self, profile):
        profile_for_transcription(profile)
        return fingerprint(dict(profile=profile.fingerprint, request=self.payload()))

    @classmethod
    def from_payload(cls, value):
        _fields(value, ('schema', 'audio', 'fields', 'enable_logging'), 'transcription request')
        audio = _fields(value['audio'], ('sha256', 'size_bytes', 'suffix'), 'audio identity')
        fields = value['fields']
        if type(fields) is not dict:
            raise ValueError('Invalid transcription options.')
        result = cls(**audio, language=fields.get('language_code', 'auto'))
        if value != result.payload():
            raise ValueError('The saved transcription options differ from the supported reviewed request.')
        return result


@dataclass(frozen=True)
class AudioUpload:
    """The local path is never serialized into multipart headers or approval data."""
    path: Path

    def read(self, expected, *, cancelled=lambda: False):
        from .transcription_state import regular
        _stop(cancelled)
        path = local_path(self.path)
        before = regular(path)
        if (path.suffix.lower() != expected['suffix'] or before.st_size != expected['size_bytes']
                or not 0 < before.st_size <= MAX_INPUT_BYTES):
            raise ValueError('The retained recording differs from the reviewed audio identity.')
        blocks, total, digest = [], 0, sha256()
        with verified_reader(path) as stream:
            if os.fstat(stream.fileno()).st_nlink != 1:
                raise ValueError('The selected recording has a hard-link alias.')
            while True:
                _stop(cancelled)
                block = stream.read(min(1024**2, before.st_size - total + 1))
                if not block:
                    break
                total += len(block)
                if total > before.st_size:
                    raise ValueError('The selected recording grew during its verified read.')
                digest.update(block)
                blocks.append(block)
            _stop(cancelled)
            if os.fstat(stream.fileno()).st_nlink != 1:
                raise ValueError('The selected recording acquired a hard-link alias.')
        regular(path)
        if total != expected['size_bytes'] or digest.hexdigest() != expected['sha256']:
            raise ValueError('The retained recording bytes differ from this exact approval.')
        return b''.join(blocks)


def multipart(request, upload, *, cancelled=lambda: False):
    if type(request) is not TranscriptionRequest or type(upload) is not AudioUpload:
        raise ValueError('A typed request and explicit retained audio upload are required.')
    body = request.payload()
    raw = upload.read(request.audio, cancelled=cancelled)
    marker = ('----carr-stt-' + fingerprint(body)).encode('ascii')
    if marker in raw:
        raise ValueError('The selected recording conflicts with its reviewed multipart framing.')
    chunks = []
    for name, value in sorted(body['fields'].items()):
        encoded = ('true' if value is True else 'false' if value is False else value).encode('ascii')
        chunks.extend((b'--' + marker + b'\r\n',
            b'Content-Disposition: form-data; name="' + name.encode('ascii') + b'"\r\n\r\n',
            encoded, b'\r\n'))
    filename = ('selected-audio' + request.suffix).encode('ascii')
    chunks.extend((b'--' + marker + b'\r\n',
        b'Content-Disposition: form-data; name="file"; filename="' + filename + b'"\r\n',
        b'Content-Type: application/octet-stream\r\n\r\n', raw, b'\r\n--' + marker + b'--\r\n'))
    result = b''.join(chunks)
    _stop(cancelled)
    if len(result) > MAX_INPUT_BYTES + 16384:
        raise ValueError('The upload exceeds its finite multipart byte allowance.')
    return result, 'multipart/form-data; boundary=' + marker.decode('ascii')


def decode_response(raw):
    """Accept documented synchronous text and bounded provider word timestamps."""
    from .providers import _unique_json
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_RESPONSE_BYTES:
        raise ValueError('The remote transcript exceeds its response allowance.')
    try:
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_json,
            parse_constant=lambda token: (_ for _ in ()).throw(ValueError('Nonfinite transcript value.')))
    except (RecursionError, UnicodeError, ValueError):
        raise ValueError('The provider did not return bounded unambiguous UTF-8 JSON.') from None
    if type(value) is not dict or not {'language_code', 'language_probability', 'text', 'words'} <= value.keys():
        raise ValueError('The provider did not return a synchronous timestamped transcript.')
    if any(value.get(name) not in (None, [], {}) for name in (
            'transcripts', 'additional_formats', 'entities', 'edited_transcript')):
        raise ValueError('The provider returned unrequested multichannel, exported or edited content.')
    if value.get('channel_index') is not None:
        raise ValueError('The request did not authorize a separate channel transcript.')
    language, probability, text = value['language_code'], value['language_probability'], value['text']
    if (type(language) is not str or not re.fullmatch(r'[a-z]{2,3}', language)
            or type(probability) not in (int, float) or not math.isfinite(probability) or not 0 <= probability <= 1
            or type(text) is not str or '\x00' in text or len(text) > MAX_TEXT_CHARACTERS
            or len(text.encode('utf-8')) > 2 * 1024**2):
        raise ValueError('The provider returned an invalid language or transcript.')
    rows = value['words']
    if type(rows) is not list or len(rows) > MAX_WORDS * 2:
        raise ValueError('The transcript exceeds its bounded token allowance.')
    words, previous, finish = [], 0.0, 0.0
    for row in rows:
        if type(row) is not dict or row.get('type') not in ('word', 'spacing'):
            raise ValueError('The provider returned an unrequested audio-event or invalid word.')
        token = row.get('text')
        if type(token) is not str or '\x00' in token or len(token) > 4096 or row.get('channel_index') is not None:
            raise ValueError('The provider returned an invalid or multichannel word.')
        if row['type'] == 'spacing':
            if not token or not token.isspace():
                raise ValueError('A spacing token contains transcript content.')
            continue
        start, end = row.get('start'), row.get('end')
        if (type(start) not in (int, float) or type(end) not in (int, float)
                or not math.isfinite(start) or not math.isfinite(end)
                or start < previous or not 0 <= start <= end <= 30 * 86400 or not token.strip()):
            raise ValueError('The provider omitted or contradicted its word timestamps.')
        previous, finish = float(start), max(finish, float(end))
        words.append(dict(start=float(start), end=float(end), text=token.strip()))
    if len(words) > MAX_WORDS or bool(text.strip()) != bool(words):
        raise ValueError('The transcript and bounded word timeline are incomplete.')
    duration = value.get('audio_duration_secs')
    basis = 'provider reported audio duration'
    if duration is None:
        duration, basis = finish, 'end of provider word timeline; source duration not measured'
    if (type(duration) not in (int, float) or not math.isfinite(duration)
            or not finish <= duration <= 30 * 86400):
        raise ValueError('The provider returned an inconsistent audio duration.')
    reference = value.get('transcription_id')
    if reference is not None and (type(reference) is not str or not re.fullmatch(r'[A-Za-z0-9_.:-]{1,256}', reference)):
        raise ValueError('The provider returned an invalid transcript reference.')
    return dict(schema=TRANSCRIPT_SCHEMA, language=language, probability=float(probability),
        text=text, words=words, duration=float(duration), duration_basis=basis,
        provider_transcript_id=reference, provider_text_sha256=sha256(text.encode('utf-8')).hexdigest(),
        timestamp_source='provider reported; not independently aligned',
        quality='NOT_QUALIFIED')


def rendered_outputs(raw):
    from html import escape
    transcript = decode_response(raw)

    def stamp(seconds, separator):
        milliseconds = int(round(seconds * 1000))
        hours, remainder = divmod(milliseconds, 3600000)
        minutes, remainder = divmod(remainder, 60000)
        second, milliseconds = divmod(remainder, 1000)
        return f'{hours:02d}:{minutes:02d}:{second:02d}{separator}{milliseconds:03d}'

    srt, vtt = [], ['WEBVTT', '']
    for index, word in enumerate(transcript['words'], 1):
        # Each exact word is its own cue; these timings are provider observations,
        # not independently measured alignment or regenerated transcript text.
        text = escape(word['text'].replace('\r', ' ').replace('\n', ' ').replace('-->', '→'), quote=False)
        srt.extend((str(index), stamp(word['start'], ',') + ' --> ' + stamp(word['end'], ','), text, ''))
        vtt.extend((stamp(word['start'], '.') + ' --> ' + stamp(word['end'], '.'), text, ''))
    return {
        'transcript.txt': (transcript['text'] + ('\n' if transcript['text'] else '')).encode('utf-8'),
        'transcript.srt': '\n'.join(srt).encode('utf-8'),
        'transcript.vtt': '\n'.join(vtt).encode('utf-8'),
        'transcript.json': canonical(transcript) + b'\n',
    }


@dataclass(frozen=True)
class RemoteReview:
    """An in-memory exact review; no instance is restored from a saved job."""
    job_id: str
    operation_id: str
    definition_sha256: str
    profile_fingerprint: str
    request_sha256: str
    estimate_micros: int
    expires_at: float
    library_identity: tuple
    namespace_identity: tuple
    job_identity: tuple

    def __post_init__(self):
        _id(self.job_id)
        _id(self.operation_id)
        for value in (self.definition_sha256, self.profile_fingerprint, self.request_sha256):
            _hash(value)
        if type(self.estimate_micros) is not int or not 0 <= self.estimate_micros <= 10000 * 1000000:
            raise ValueError('Review an explicit USD estimate from zero to 10000.')
        if type(self.expires_at) not in (int, float) or not math.isfinite(self.expires_at):
            raise ValueError('Invalid audio-upload review expiry.')
        for identity in (self.library_identity, self.namespace_identity, self.job_identity):
            if type(identity) is not tuple or len(identity) != 2 or any(type(n) is not int or n < 0 for n in identity):
                raise ValueError('Invalid reviewed local directory identity.')

    def approval(self):
        from .providers import JobApproval
        return JobApproval(self.job_id, self.profile_fingerprint, (self.request_sha256,),
            budget_micros=self.estimate_micros, max_calls=1, currency='USD', mode='APPROVED_REMOTE')


def profile_snapshot(profile):
    profile_for_transcription(profile)
    value = asdict(profile)
    value['capabilities'] = list(profile.capabilities)
    return value


def definition_binding(value):
    """Additional checks after the current state's common retained-input checks."""
    from .providers import ProviderProfile
    profile = profile_for_transcription(ProviderProfile.from_dict(value['profile']))
    request = TranscriptionRequest.from_payload(value['request'])
    if len(value['inputs']) != 1:
        raise ValueError('Remote transcription reviews one retained recording per request.')
    row = value['inputs'][0]
    if request.audio != dict(sha256=row['sha256'], size_bytes=row['bytes'],
                             suffix=Path(row['path']).suffix.lower()):
        raise ValueError('The remote request differs from its retained audio inventory.')
    return profile, request


def validate_attempt(value, definition):
    from datetime import datetime
    from .providers import JobApproval
    _fields(value, ('schema', 'job_id', 'operation_id', 'definition_sha256',
        'profile_fingerprint', 'request_sha256', 'estimate_micros', 'currency',
        'approval_sha256', 'approved_utc', 'review_expires_at'), 'remote attempt')
    profile, request = definition_binding(definition)
    if (value['schema'] != ATTEMPT_SCHEMA or value['job_id'] != definition['id']
            or value['definition_sha256'] != fingerprint(definition)
            or value['profile_fingerprint'] != profile.fingerprint
            or value['request_sha256'] != request.fingerprint(profile)
            or value['currency'] != 'USD'):
        raise ValueError('The retained attempt is not bound to this exact job and provider.')
    _id(value['operation_id'])
    estimate, expires = value['estimate_micros'], value['review_expires_at']
    if (type(estimate) is not int or not 0 <= estimate <= 10000 * 1000000
            or type(expires) not in (int, float) or not math.isfinite(expires) or expires <= 0):
        raise ValueError('Invalid historical estimate or review time.')
    if type(value['approved_utc']) is not str or len(value['approved_utc']) > 64:
        raise ValueError('Invalid historical review timestamp.')
    try:
        approved = datetime.fromisoformat(value['approved_utc'])
        if approved.utcoffset() is None or not approved.timestamp() < expires <= approved.timestamp() + MAX_REVIEW_SECONDS:
            raise ValueError
    except (ValueError, OverflowError, OSError):
        raise ValueError('Invalid historical review timestamp or finite approval interval.') from None
    approval = JobApproval(definition['id'], profile.fingerprint, (request.fingerprint(profile),),
        budget_micros=estimate, max_calls=1, currency='USD', mode='APPROVED_REMOTE')
    if value['approval_sha256'] != fingerprint(asdict(approval)):
        raise ValueError('The historical approval digest differs from its exact call reservation.')
    return value


def validate_usage(value, attempt, response_sha256):
    _fields(value, ('schema', 'operation', 'billing'), 'remote usage receipt')
    row = _fields(value['operation'], ('id', 'job', 'request_hash', 'estimate_micros',
                                       'state', 'output_sha256'), 'recorded provider operation')
    if (value['schema'] != USAGE_SCHEMA or value['billing'] != 'actual provider charge unknown'
            or row != dict(id=attempt['operation_id'], job=attempt['job_id'],
                           request_hash=attempt['request_sha256'], estimate_micros=attempt['estimate_micros'],
                           state='complete', output_sha256=response_sha256)):
        raise ValueError('A complete exact provider usage receipt is required before text publication.')
    return value


def completion_value(definition, attempt, response, usage):
    validate_attempt(attempt, definition)
    response_hash = sha256(response).hexdigest()
    validate_usage(usage, attempt, response_hash)
    outputs = rendered_outputs(response)
    return dict(schema=COMPLETION_SCHEMA, protocol=PROTOCOL, job_id=definition['id'],
        operation_id=attempt['operation_id'], definition_sha256=fingerprint(definition),
        attempt_sha256=fingerprint(attempt), usage_sha256=fingerprint(usage),
        response_sha256=response_hash, profile_fingerprint=attempt['profile_fingerprint'],
        request_sha256=attempt['request_sha256'], results_path='results/remote-v1',
        outputs=[dict(path=name, format=Path(name).suffix[1:], bytes=len(raw), sha256=sha256(raw).hexdigest())
                 for name, raw in sorted(outputs.items())],
        authority='retained data only; a saved receipt never authorizes another upload',
        quality='NOT_QUALIFIED', billing='actual provider charge unknown')


def read_record(path, *, maximum):
    from .audio.jobs import read_json
    from .transcription_state import regular
    if regular(path).st_size > maximum:
        raise ValueError('A remote transcription record exceeds its byte allowance.')
    return read_json(path, limit=maximum)


def read_response(path, *, cancelled=lambda: False):
    from .transcription_state import regular
    _stop(cancelled)
    before = regular(path)
    if not 0 < before.st_size <= MAX_RESPONSE_BYTES:
        raise ValueError('The retained provider response exceeds its byte allowance.')
    with verified_reader(path) as stream:
        raw = stream.read(MAX_RESPONSE_BYTES + 1)
        _stop(cancelled)
    regular(path)
    if len(raw) != before.st_size:
        raise ValueError('The retained provider response changed while reading.')
    decode_response(raw)
    return raw


def remote_state_path(tail):
    """The current backup owner calls this only for its bounded relative names."""
    parts = tail.parts
    if len(parts) == 1 and parts[0] in ('remote-attempt.json', 'remote-completion.json'):
        return True
    if parts == ('remote-call', 'response.json') or parts == ('remote-call', 'usage.json'):
        return True
    return len(parts) == 3 and parts[:2] == ('results', 'remote-v1') and parts[2] in (
        'transcript.txt', 'transcript.srt', 'transcript.vtt', 'transcript.json')


def _validate_retained(job, definition, files, *, cancelled=lambda: False, require_complete=False):
    """Validate passive retained files; no profile lookup, ledger or network call."""
    from .transcription_state import regular
    definition_binding(definition)
    required = {'job.json', *(row['path'] for row in definition['inputs'])}
    if not required <= files.keys():
        raise ValueError('A remote transcription definition or retained input is missing.')
    allowed = required | {'remote-attempt.json', 'remote-completion.json',
        'remote-call/response.json', 'remote-call/usage.json',
        *(('results/remote-v1/' + name) for name in (
            'transcript.txt', 'transcript.srt', 'transcript.vtt', 'transcript.json'))}
    selected = {}
    for name, (path, info) in files.items():
        _stop(cancelled)
        if name in ('.render.lock', 'logs/.worker-v5.lock', 'pause.flag', 'stop.flag'):
            if info.st_nlink != 1 or info.st_size > 16:
                raise ValueError('A remote transcription control file is malformed.')
            continue
        if name not in allowed or info.st_nlink != 1:
            raise ValueError('An unknown or aliased file remains in a remote transcription job.')
        maximum = MAX_INPUT_BYTES if name in required - {'job.json'} else (
            MAX_RESPONSE_BYTES if name == 'remote-call/response.json' else 16 * 1024**2)
        empty_allowed = name in ('results/remote-v1/transcript.txt', 'results/remote-v1/transcript.srt')
        if not (0 if empty_allowed else 1) <= info.st_size <= maximum:
            raise ValueError('A remote transcription file exceeds its type-specific byte allowance.')
        selected[name] = path, info
    has_attempt = 'remote-attempt.json' in selected
    call_names = {'remote-call/response.json', 'remote-call/usage.json'}
    result_names = {name for name in allowed if name.startswith('results/')}
    if not has_attempt:
        if set(selected) != required or require_complete:
            raise ValueError('No reviewed remote transcription attempt is retained.')
        return selected, None
    attempt = validate_attempt(read_record(job / 'remote-attempt.json', maximum=65536), definition)
    has_call = bool(call_names & selected.keys())
    if not has_call:
        if set(selected) - required - {'remote-attempt.json'} or require_complete:
            raise ValueError('No complete retained provider response is available; review possible billing.')
        return selected, None
    if not call_names <= selected.keys():
        raise ValueError('The retained remote response and usage receipt are incomplete.')
    raw = read_response(job / 'remote-call/response.json', cancelled=cancelled)
    usage = read_record(job / 'remote-call/usage.json', maximum=65536)
    expected = completion_value(definition, attempt, raw, usage)
    rendered = rendered_outputs(raw)
    present_results = result_names & selected.keys()
    if present_results and present_results != result_names:
        raise ValueError('The published remote text directory is incomplete.')
    for name in sorted(present_results):
        _stop(cancelled)
        path = job / name
        expected_raw = rendered[Path(name).name]
        with verified_reader(path) as stream:
            actual = stream.read(len(expected_raw) + 1)
        regular(path)
        if actual != expected_raw:
            raise ValueError('A retained transcript differs from its exact recorded provider response.')
    complete = 'remote-completion.json' in selected
    if complete:
        if present_results != result_names or read_record(job / 'remote-completion.json', maximum=65536) != expected:
            raise ValueError('The remote completion does not bind its exact current retained files.')
    elif require_complete:
        raise ValueError('The response is retained but text publication needs explicit local recovery.')
    return selected, expected if complete else None


def directory_identity(path):
    from .audio.jobs import checked_directory
    info = checked_directory(path).lstat()
    return info.st_dev, info.st_ino


def validate_retained(job, definition, files, *, cancelled=lambda: False, require_complete=False):
    from .audio.jobs import file_identity
    from .transcription_backup import _walk
    from .transcription_state import read_definition, regular
    job = Path(job)
    directories = {job, *job.parents}
    for path, _ in files.values():
        directories.update(parent for parent in path.parents if parent == job or parent.is_relative_to(job))
    captured = {path: directory_identity(path) for path in directories}
    snapshots = {name: (*file_identity(info), info.st_mode, info.st_nlink)
                 for name, (_, info) in files.items()}
    result = _validate_retained(job, definition, files, cancelled=cancelled, require_complete=require_complete)
    if read_definition(job, cancelled=cancelled) != definition:
        raise ValueError('The retained remote definition changed during verification.')
    after = _walk(job, cancelled=cancelled)
    if set(after) != set(files):
        raise ValueError('The retained remote file inventory changed during verification.')
    for name, (path, _) in after.items():
        _stop(cancelled)
        info = regular(path)
        if (*file_identity(info), info.st_mode, info.st_nlink) != snapshots[name]:
            raise ValueError('A retained remote transcription file changed during verification.')
    if any(directory_identity(path) != expected for path, expected in captured.items()):
        raise ValueError('The retained remote transcription directory scope changed.')
    return result


def write_new(path, raw, *, cancelled=lambda: False):
    """Publish new data through the current no-replace owner; never overwrite."""
    import tempfile
    from .audio.jobs import checked_directory, publish_noreplace
    path = Path(path)
    parent = checked_directory(path.parent)
    expected = directory_identity(parent)
    if type(raw) is not bytes or len(raw) > 16 * 1024**2:
        raise ValueError('Remote transcription publication exceeds its byte allowance.')
    descriptor, name = tempfile.mkstemp(prefix='.publish-', dir=parent)
    stage = Path(name)
    stage_identity = None
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stage_identity = os.fstat(stream.fileno()).st_dev, os.fstat(stream.fileno()).st_ino
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        _stop(cancelled)
        if directory_identity(parent) != expected:
            raise ValueError('The remote transcription publication parent changed.')
        publish_noreplace(stage, path, cancelled=cancelled)
    finally:
        if os.path.lexists(stage):
            from .transcription_state import regular
            info = regular(stage)
            if directory_identity(parent) != expected or (info.st_dev, info.st_ino) != stage_identity:
                raise ValueError('The owned remote publication stage changed; preserve it for review.')
            stage.unlink()


def saved_summary(job, definition, *, cancelled=lambda: False):
    from .transcription_backup import _walk
    from .audio.model_manifest import digest_file
    files = _walk(job, cancelled=cancelled)
    _, complete = validate_retained(job, definition, files, cancelled=cancelled, require_complete=True)
    return dict(protocol=PROTOCOL, job_id=definition['id'], run_id=complete['operation_id'],
        job_root=str(job), results_root=str(Path(job) / complete['results_path']),
        completion_sha256=digest_file(Path(job) / 'remote-completion.json', max_bytes=65536, cancelled=cancelled),
        definition_sha256=complete['definition_sha256'], profile_fingerprint=complete['profile_fingerprint'],
        request_sha256=complete['request_sha256'], input_count=1, output_count=len(complete['outputs']),
        outputs=[dict(row) for row in complete['outputs']], historical=True,
        provider_current_verified=False, quality='NOT_QUALIFIED',
        billing=complete['billing'], requires_new_upload_review=True)


def current_profiles(root):
    """Reuse ProfileStore while holding its exact ordinary non-secret bytes."""
    from .providers import ProfileStore, MAX_REQUEST, _unique_json
    from .transcription_state import regular
    path = Path(root) / 'api-connections.json'
    if not os.path.lexists(path):
        return ()
    info = regular(path)
    if not 0 < info.st_size <= MAX_REQUEST:
        raise ValueError('The current provider profile inventory exceeds its byte allowance.')
    with verified_reader(path) as stream:
        raw = stream.read(MAX_REQUEST + 1)
        snapshot = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_json,
            parse_constant=lambda value: (_ for _ in ()).throw(ValueError('Nonfinite profile value.')))
        profiles = ProfileStore(path).profiles()
        if (type(snapshot) is not dict or set(snapshot) != {'version', 'profiles'}
                or snapshot['version'] != 1
                or json.loads(canonical(dict(version=1, profiles=[asdict(row) for row in profiles]))) != snapshot):
            raise ValueError('The provider profile inventory changed or is ambiguous.')
    regular(path)
    return tuple(profile for profile in profiles if profile.capabilities == ('transcription',))


def current_profile(root, identity):
    profile = next((row for row in current_profiles(root) if row.id == identity), None)
    if profile is None or not profile.credential_ref:
        raise ValueError('Connect the exact transcription profile in AI and API connections first.')
    return profile_for_transcription(profile)


def admission_request(definition, job):
    from .operations import ResourceRequest
    definition_binding(definition)
    # A conservative declared allowance covers the bounded immutable input,
    # multipart copies, JSON response and four local text renderings.
    return ResourceRequest(cpu_slots=1, memory_bytes=192 * 1024**2,
                           disk_path=job, disk_bytes=64 * 1024**2)
