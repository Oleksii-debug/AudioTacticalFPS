"""One opt-in, documented ElevenLabs transcription wire contract.

Adapted from the reviewed PR173 scribe_v2 protocol to the current gateway.
https://elevenlabs.io/docs/api-reference/speech-to-text/convert
https://elevenlabs.io/docs/overview/models (reviewed 2026-12-09)
No network, credential lookup, model download or account discovery at import.
"""
from dataclasses import dataclass
from hashlib import sha256
from html import unescape
import json
import math
import os
from pathlib import Path
import re

from .audio.jobs import file_identity, regular_file, verified_reader
from .audio.model_manifest import local_path

CAPABILITY = 'stt'
PROVIDER = 'elevenlabs'
MODEL = 'scribe_v2'
ENDPOINT = 'https://api.elevenlabs.io/v1'
ROUTE = '/speech-to-text?enable_logging=true'
PROTOCOL = 'elevenlabs-stt-v1'
MAX_INPUT_BYTES = 24 * 1024**2
MAX_RESPONSE_BYTES = 8 * 1024**2
MAX_WORDS = 10000
MAX_TEXT_CHARACTERS = 100000
SUFFIXES = frozenset(('.wav', '.flac', '.mp3', '.m4a', '.ogg', '.opus',
                     '.aac', '.wma', '.webm', '.mp4', '.mkv'))
RETENTION = ('The selected recording is sent to ElevenLabs under your own account. '
             'Normal provider logging and retention apply; enterprise zero retention is not enabled. '
             'The local estimate is a reservation, not the actual bill or a provider billing cap.')


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def _stop(cancelled):
    if cancelled():
        raise InterruptedError('Selected audio verification was stopped.')


def read_audio(path, *, expected=None, cancelled=lambda: False):
    """Retain the exact selected bytes through the current native read lease."""
    from .assistant.models import is_nonlocal_path
    _stop(cancelled)
    if is_nonlocal_path(path):
        raise ValueError('Choose an explicitly selected local recording.')
    selected = local_path(path)
    suffix = selected.suffix.lower()
    before = regular_file(selected)
    if before.st_nlink != 1 or suffix not in SUFFIXES or not 0 < before.st_size <= MAX_INPUT_BYTES:
        raise ValueError('Choose an ordinary, unlinked local audio or video file up to 24 MiB.')
    identity = file_identity(before)
    chunks, size, digest = [], 0, sha256()
    with verified_reader(selected, expected_identity=identity) as stream:
        while size < before.st_size:
            _stop(cancelled)
            block = stream.read(min(1024**2, before.st_size - size))
            if not block:
                raise ValueError('The selected recording was truncated.')
            size += len(block)
            digest.update(block)
            chunks.append(block)
        _stop(cancelled)
        if stream.read(1) or file_identity(os.fstat(stream.fileno())) != identity:
            raise ValueError('The selected recording changed during verification.')
    _stop(cancelled)
    if regular_file(local_path(selected)).st_nlink != 1:
        raise ValueError('The selected recording acquired another hard-link name.')
    receipt = {'sha256': digest.hexdigest(), 'size_bytes': size, 'suffix': suffix}
    if expected is not None and (type(expected) is not dict or canonical(expected) != canonical(receipt)):
        raise ValueError('The selected recording differs from its reviewed bytes.')
    return selected, receipt, b''.join(chunks)


@dataclass(frozen=True, repr=False)
class SpeechToTextRequest:
    """Immutable captured audio; neither a source path nor credentials go on wire."""
    audio: bytes
    suffix: str
    language: str = 'auto'

    @property
    def capability(self):
        return CAPABILITY

    def __post_init__(self):
        if type(self.audio) is not bytes or not 0 < len(self.audio) <= MAX_INPUT_BYTES:
            raise ValueError('Transcription requires bounded captured audio bytes.')
        if type(self.suffix) is not str or self.suffix not in SUFFIXES:
            raise ValueError('Choose a supported recording format.')
        if type(self.language) is not str or not re.fullmatch('auto|[a-z]{2,3}', self.language):
            raise ValueError('Choose auto or an ISO 639-1/3 language code.')

    def metadata(self):
        self.__post_init__()
        fields = {'model_id': MODEL, 'timestamps_granularity': 'word',
                  'diarize': False, 'tag_audio_events': False, 'use_multi_channel': False,
                  'webhook': False, 'no_verbatim': False, 'use_speaker_library': False,
                  'detect_speaker_roles': False, 'infer_speaker_names': False,
                  'file_format': 'other'}
        if self.language != 'auto':
            fields['language_code'] = self.language
        return {'schema': PROTOCOL, 'audio': {'sha256': sha256(self.audio).hexdigest(),
            'size_bytes': len(self.audio), 'suffix': self.suffix}, 'fields': fields,
            'enable_logging': True}

    def fingerprint(self, profile):
        return sha256(canonical({'profile': profile.fingerprint,
                                 'request': self.metadata()})).hexdigest()


def require_profile(profile):
    if (profile.provider != PROVIDER or profile.model != MODEL or profile.capabilities != (CAPABILITY,)
            or profile.local or profile.endpoint != ENDPOINT):
        raise ValueError('Choose the dedicated ElevenLabs scribe_v2 transcription profile.')


def multipart(request):
    """Only fixed documented fields and a generic filename; never arbitrary URLs."""
    if type(request) is not SpeechToTextRequest:
        raise ValueError('A typed captured audio request is required.')
    body = request.metadata()
    marker = ('----resonance-stt-' + sha256(canonical(body)).hexdigest()).encode('ascii')
    if marker in request.audio:
        raise ValueError('The recording conflicts with the reviewed multipart framing.')
    chunks = []
    for name, value in sorted(body['fields'].items()):
        encoded = ('true' if value is True else 'false' if value is False else value).encode('ascii')
        chunks.extend((b'--' + marker + b'\r\n',
            b'Content-Disposition: form-data; name="' + name.encode('ascii') + b'"\r\n\r\n',
            encoded, b'\r\n'))
    chunks.extend((b'--' + marker + b'\r\n',
        b'Content-Disposition: form-data; name="file"; filename="selected-audio' + request.suffix.encode('ascii') + b'"\r\n',
        b'Content-Type: application/octet-stream\r\n\r\n', request.audio,
        b'\r\n--' + marker + b'--\r\n'))
    raw = b''.join(chunks)
    if len(raw) > MAX_INPUT_BYTES + 16384:
        raise ValueError('The recording exceeds its multipart allowance.')
    return raw, 'multipart/form-data; boundary=' + marker.decode('ascii')


def response(raw, *, secret=None):
    """Accept bounded synchronous text and word timing as inert provider data."""
    from .providers import ProviderError, _unique_json
    try:
        if type(raw) is not bytes or not 0 < len(raw) <= MAX_RESPONSE_BYTES:
            raise ValueError
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_json,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        pending, count = [value], 0
        while pending:
            item = pending.pop()
            count += 1
            if count > 200000:
                raise ValueError
            if isinstance(item, str):
                item.encode('utf-8', errors='strict')
                if '\x00' in item:
                    raise ValueError
                if secret:
                    candidate = item
                    for _ in range(5):
                        if secret in candidate:
                            raise ValueError
                        decoded = unescape(candidate)
                        if decoded == candidate:
                            break
                        candidate = decoded
                    else:
                        raise ValueError
            elif isinstance(item, dict):
                pending.extend(item.keys())
                pending.extend(item.values())
            elif isinstance(item, list):
                pending.extend(item)
        if type(value) is not dict or not {'language_code', 'language_probability', 'text', 'words'} <= value.keys():
            raise ValueError
        if any(value.get(name) not in (None, [], {}) for name in (
                'transcripts', 'additional_formats', 'entities', 'edited_transcript', 'speaker_names')):
            raise ValueError
        if value.get('channel_index') is not None:
            raise ValueError
        language, probability, text = value['language_code'], value['language_probability'], value['text']
        if (type(language) is not str or not re.fullmatch('[a-z]{2,3}', language)
                or type(probability) not in (int, float) or not math.isfinite(probability) or not 0 <= probability <= 1
                or type(text) is not str or len(text) > MAX_TEXT_CHARACTERS
                or len(text.encode('utf-8')) > 2 * 1024**2):
            raise ValueError
        rows = value['words']
        if type(rows) is not list or len(rows) > MAX_WORDS * 2:
            raise ValueError
        words, previous, finish = [], 0.0, 0.0
        for row in rows:
            if (type(row) is not dict or row.get('type') not in ('word', 'spacing')
                    or type(row.get('text')) is not str or len(row['text']) > 4096
                    or row.get('channel_index') is not None):
                raise ValueError
            token = row['text']
            if row['type'] == 'spacing':
                if not token or not token.isspace():
                    raise ValueError
                continue
            start, end = row.get('start'), row.get('end')
            if (type(start) not in (int, float) or type(end) not in (int, float)
                    or not math.isfinite(start) or not math.isfinite(end)
                    or start < previous or not 0 <= start <= end <= 30 * 86400 or not token.strip()):
                raise ValueError
            previous, finish = float(start), max(finish, float(end))
            words.append({'start': float(start), 'end': float(end), 'text': token})
        if len(words) > MAX_WORDS or bool(text.strip()) != bool(words):
            raise ValueError
        duration = value.get('audio_duration_secs')
        duration_basis = 'provider-reported audio duration'
        if duration is None:
            duration, duration_basis = finish, 'last provider word; source duration not independently measured'
        if type(duration) not in (int, float) or not math.isfinite(duration) or not finish <= duration <= 30 * 86400:
            raise ValueError
        reference = value.get('transcription_id')
        if reference is not None and (type(reference) is not str or not re.fullmatch('[A-Za-z0-9_.:-]{1,256}', reference)):
            raise ValueError
        return {'schema': 'carr-remote-transcript/1', 'text': text, 'language': language,
            'language_probability': float(probability), 'words': words, 'duration': float(duration),
            'duration_basis': duration_basis, 'provider_transcript_id': reference,
            'timestamp_source': 'provider reported; not independently aligned'}
    except (ValueError, TypeError, OverflowError, UnicodeError, RecursionError, KeyError):
        raise ProviderError('Unsupported transcription response; no transcript was accepted.') from None
