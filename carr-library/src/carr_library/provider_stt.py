"""One explicitly reviewed PCM selection through the existing optional gateway.

This module contains no local recognition engine, account discovery, network
client or implicit execution permission. The original WAV is never modified;
only a canonical PCM copy, without file metadata or its original name, is sent.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
from html import unescape
import io
import json
import math
from pathlib import Path
import re
import wave


MODEL = 'scribe_v2'
MAX_AUDIO_BYTES = 16 * 1024 * 1024
MAX_MULTIPART_BYTES = MAX_AUDIO_BYTES + 8192
MAX_STT_RESPONSE = 4 * 1024 * 1024
MAX_RESULT_BYTES = 4 * MAX_STT_RESPONSE
REQUEST_SCHEMA = 'resonance.elevenlabs-selected-pcm/1'
RESULT_SCHEMA = 'resonance.optional-stt-result/1'
CONTENT_TYPE_PREFIX = 'multipart/form-data; boundary=resonance-stt-'


def _error(message):
    from .providers import ProviderError
    return ProviderError(message)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def _pcm_copy(raw):
    """Admit bounded PCM and strip RIFF metadata without interpreting it."""
    if type(raw) is not bytes or not 44 <= len(raw) <= MAX_AUDIO_BYTES:
        raise _error('Choose one PCM WAV file of at most 16 MiB.')
    try:
        with wave.open(io.BytesIO(raw), 'rb') as reader:
            channels, width, rate, frames, compression, _ = reader.getparams()
            if (compression != 'NONE' or channels not in (1, 2) or width not in (1, 2, 3, 4)
                    or not 8000 <= rate <= 192000 or not rate / 10 <= frames <= rate * 600
                    or frames * channels * width > MAX_AUDIO_BYTES - 44):
                raise ValueError
            pcm = reader.readframes(frames)
            if len(pcm) != frames * channels * width or reader.readframes(1):
                raise ValueError
        output = io.BytesIO()
        with wave.open(output, 'wb') as writer:
            writer.setnchannels(channels)
            writer.setsampwidth(width)
            writer.setframerate(rate)
            writer.writeframes(pcm)
        return output.getvalue(), {'channels': channels, 'sample_width': width,
                                   'sample_rate': rate, 'frames': frames}
    except (ValueError, EOFError, wave.Error, OverflowError):
        raise _error('Choose an intact mono or stereo PCM WAV, from 0.1 to 600 seconds.') from None


@dataclass(frozen=True)
class SpeechToTextRequest:
    source_audio: bytes = field(repr=False)
    language_code: str = 'auto'
    _audio: bytes = field(init=False, repr=False)
    _geometry: tuple[int, int, int, int] = field(init=False, repr=False)

    def __post_init__(self):
        if (type(self.language_code) is not str or self.language_code != 'auto'
                and re.fullmatch('[a-z]{2,3}', self.language_code) is None):
            raise _error('Choose auto detection or a two/three-letter language code.')
        audio, geometry = _pcm_copy(self.source_audio)
        object.__setattr__(self, '_audio', audio)
        object.__setattr__(self, '_geometry', tuple(geometry.values()))

    @property
    def capability(self):
        return 'stt'

    @property
    def audio(self):
        return self._audio

    @property
    def source_sha256(self):
        return sha256(self.source_audio).hexdigest()

    @property
    def audio_sha256(self):
        return sha256(self.audio).hexdigest()

    @property
    def geometry(self):
        return dict(zip(('channels', 'sample_width', 'sample_rate', 'frames'), self._geometry))

    @property
    def duration_seconds(self):
        return self._geometry[3] / self._geometry[2]

    def fingerprint(self, profile):
        return sha256(_json({'schema': REQUEST_SCHEMA, 'profile': profile.fingerprint,
            'source_sha256': self.source_sha256, 'audio_sha256': self.audio_sha256,
            'audio_bytes': len(self.audio), 'language_code': self.language_code,
            'geometry': self.geometry})).hexdigest()


@dataclass(frozen=True)
class AudioSelection:
    path: Path
    identity: tuple
    request: SpeechToTextRequest = field(repr=False)

    def recheck(self, *, cancelled=lambda: False):
        from .audio.jobs import sha256_file
        try:
            current = sha256_file(self.path, expected_identity=self.identity, cancelled=cancelled)
        except (OSError, ValueError, RuntimeError):
            raise _error('The selected audio changed or is unavailable. Select and review it again.') from None
        if current != self.request.source_sha256:
            raise _error('The selected audio changed. Select and review it again.')


def capture_audio(path, *, language_code='auto', cancelled=lambda: False):
    """Read exactly one explicitly selected regular local file, without egress."""
    from .audio.jobs import file_identity, regular_file, verified_reader
    try:
        selected = Path(path).absolute()
        info = regular_file(selected)
        if selected.suffix.lower() != '.wav' or not 44 <= info.st_size <= MAX_AUDIO_BYTES:
            raise ValueError
        identity = file_identity(info)
        with verified_reader(selected, expected_identity=identity) as reader:
            blocks, remaining = [], info.st_size
            while remaining:
                if cancelled():
                    raise _error('Audio selection cancelled; no request was sent.')
                block = reader.read(min(65536, remaining))
                if not block:
                    raise ValueError
                blocks.append(block)
                remaining -= len(block)
            if reader.read(1):
                raise ValueError
        if cancelled():
            raise _error('Audio selection cancelled; no request was sent.')
        request = SpeechToTextRequest(b''.join(blocks), language_code)
        return AudioSelection(selected, identity, request)
    except (OSError, ValueError, RuntimeError) as exc:
        from .providers import ProviderError
        if isinstance(exc, ProviderError):
            raise
        raise _error('Choose one intact local PCM WAV file of at most 16 MiB.') from None


def validate_profile(profile):
    if (profile.provider != 'elevenlabs' or profile.local or profile.model != MODEL
            or profile.capabilities != ('stt',)):
        raise _error('Choose the dedicated ElevenLabs Scribe v2 speech-recognition profile.')


def multipart_request(profile, request):
    validate_profile(profile)
    if type(request) is not SpeechToTextRequest:
        raise _error('Review one typed audio selection for speech recognition.')
    boundary = 'resonance-stt-' + request.fingerprint(profile)[:48]
    if boundary.encode('ascii') in request.audio:
        raise _error('The audio cannot be represented by this bounded multipart request.')
    fields = [('model_id', MODEL), ('file_format', 'other'), ('tag_audio_events', 'false'),
              ('timestamps_granularity', 'none'), ('diarize', 'false'), ('webhook', 'false'),
              ('use_multi_channel', 'false'), ('no_verbatim', 'false')]
    if request.language_code != 'auto':
        fields.append(('language_code', request.language_code))
    chunks = []
    for name, value in fields:
        chunks.append(('--' + boundary + '\r\nContent-Disposition: form-data; name="' + name
                       + '"\r\n\r\n' + value + '\r\n').encode('ascii'))
    chunks.extend([('--' + boundary + '\r\nContent-Disposition: form-data; name="file"; '
                   'filename="selection.wav"\r\nContent-Type: audio/wav\r\n\r\n').encode('ascii'),
                   request.audio, ('\r\n--' + boundary + '--\r\n').encode('ascii')])
    payload = b''.join(chunks)
    if len(payload) > MAX_MULTIPART_BYTES:
        raise _error('The selected audio exceeds its multipart request budget.')
    return '/speech-to-text', payload, 'multipart/form-data; boundary=' + boundary


def decode_response(raw, *, secret=None):
    """Validate text and every retained field before completing the shared ledger."""
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_STT_RESPONSE:
        raise _error('The speech-recognition response exceeds its bounded JSON budget.')
    from .providers import _unique_json
    nodes = 0
    def inspect(value, depth=0):
        nonlocal nodes
        nodes += 1
        if depth > 32 or nodes > 100000:
            raise ValueError
        if isinstance(value, str):
            value.encode('utf-8', errors='strict')
            if '\x00' in value or any(ord(c) < 32 and c not in '\t\r\n' for c in value):
                raise ValueError
            if secret:
                probe = value
                for _ in range(5):
                    if secret in probe:
                        raise ValueError
                    decoded = unescape(probe)
                    if decoded == probe:
                        break
                    probe = decoded
                else:
                    raise ValueError
        elif isinstance(value, dict):
            for key, item in value.items():
                inspect(key, depth + 1)
                inspect(item, depth + 1)
        elif isinstance(value, list):
            for item in value:
                inspect(item, depth + 1)
        elif isinstance(value, float) and not math.isfinite(value):
            raise ValueError
    try:
        result = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_json,
            parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if (type(result) is not dict or type(result.get('text')) is not str
                or len(result['text'].encode('utf-8')) > MAX_STT_RESPONSE // 2
                or type(result.get('language_code')) is not str
                or re.fullmatch('[a-z]{2,3}', result['language_code']) is None
                or type(result.get('language_probability')) not in (int, float)
                or not math.isfinite(result['language_probability'])
                or not 0 <= result['language_probability'] <= 1
                or 'words' in result and type(result['words']) is not list
                or any(name in result for name in ('transcripts', 'webhook_id', 'webhook'))):
            raise ValueError
        inspect(result)
        return result
    except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        raise _error('Unsupported speech-recognition response; no transcript was accepted.') from None


def result_document(profile, request, raw, *, operation_id, job_id, estimated_micros, mode):
    result = decode_response(raw)
    document = _json({'schema': RESULT_SCHEMA, 'transcript': result['text'],
        'detected_language': result['language_code'], 'language_probability': result['language_probability'],
        'source': {'original_sha256': request.source_sha256, 'original_bytes': len(request.source_audio),
                   'transmitted_sha256': request.audio_sha256, 'transmitted_bytes': len(request.audio),
                   'format': 'PCM WAV without original file metadata', **request.geometry},
        'provider': {'id': profile.provider, 'model': profile.model, 'endpoint': profile.endpoint,
                     'profile_fingerprint': profile.fingerprint, 'request_schema': REQUEST_SCHEMA},
        'operation': {'id': operation_id, 'job_id': job_id, 'request_sha256': request.fingerprint(profile),
                      'estimated_micros': estimated_micros, 'currency': 'USD', 'billed_cost': 'unknown',
                      'mode': mode, 'execution_authority': 'historical record only; no permission to replay'},
        'response_sha256': sha256(raw).hexdigest(), 'provider_response_utf8': raw.decode('utf-8'),
        'limitations': ['Machine transcript; review against the original audio.',
                        'No timing, speaker identity or linguistic quality qualification.']}) + b'\n'
    if len(document) > MAX_RESULT_BYTES:
        raise _error('The transcript record exceeds its bounded output budget.')
    return document


def load_result(path):
    """Read an inert saved result offline; this never restores execution authority."""
    from .security._files import json_value, read_bytes
    try:
        raw = read_bytes(path, MAX_RESULT_BYTES)
        value = json_value(raw, maximum=MAX_RESULT_BYTES)
        expected = {'schema', 'transcript', 'detected_language', 'language_probability', 'source',
                    'provider', 'operation', 'response_sha256', 'provider_response_utf8', 'limitations'}
        if type(value) is not dict or set(value) != expected or value['schema'] != RESULT_SCHEMA:
            raise ValueError
        response = value['provider_response_utf8'].encode('utf-8', errors='strict')
        decoded = decode_response(response)
        if (sha256(response).hexdigest() != value['response_sha256']
                or value['transcript'] != decoded['text']
                or value['detected_language'] != decoded['language_code']
                or value['language_probability'] != decoded['language_probability']):
            raise ValueError
        provider, operation, source = value['provider'], value['operation'], value['source']
        if (type(provider) is not dict or set(provider) != {'id', 'model', 'endpoint', 'profile_fingerprint', 'request_schema'}
                or provider['id'] != 'elevenlabs' or provider['model'] != MODEL
                or provider['endpoint'] not in ('https://api.elevenlabs.io/v1', 'https://api.elevenlabs.io:443/v1',
                                               'https://api.elevenlabs.io/v1/', 'https://api.elevenlabs.io:443/v1/')
                or provider['request_schema'] != REQUEST_SCHEMA
                or type(operation) is not dict or set(operation) != {'id', 'job_id', 'request_sha256',
                    'estimated_micros', 'currency', 'billed_cost', 'mode', 'execution_authority'}
                or operation['currency'] != 'USD' or operation['billed_cost'] != 'unknown'
                or operation['mode'] not in ('APPROVED_REMOTE', 'HYBRID')
                or type(operation['estimated_micros']) is not int or not 0 <= operation['estimated_micros'] <= 10**12
                or operation['execution_authority'] != 'historical record only; no permission to replay'
                or any(type(operation[key]) is not str or re.fullmatch('[a-zA-Z0-9_-]{1,100}', operation[key]) is None
                       for key in ('id', 'job_id'))
                or type(source) is not dict or set(source) != {'original_sha256', 'original_bytes',
                    'transmitted_sha256', 'transmitted_bytes', 'format', 'channels', 'sample_width', 'sample_rate', 'frames'}
                or source['format'] != 'PCM WAV without original file metadata'):
            raise ValueError
        for digest in (provider['profile_fingerprint'], operation['request_sha256'],
                       source['original_sha256'], source['transmitted_sha256']):
            if type(digest) is not str or re.fullmatch('[0-9a-f]{64}', digest) is None:
                raise ValueError
        for key in ('original_bytes', 'transmitted_bytes', 'channels', 'sample_width', 'sample_rate', 'frames'):
            if type(source[key]) is not int:
                raise ValueError
        if (not 44 <= source['original_bytes'] <= MAX_AUDIO_BYTES
                or not 44 <= source['transmitted_bytes'] <= MAX_AUDIO_BYTES
                or source['channels'] not in (1, 2) or source['sample_width'] not in (1, 2, 3, 4)
                or not 8000 <= source['sample_rate'] <= 192000
                or not source['sample_rate'] / 10 <= source['frames'] <= source['sample_rate'] * 600
                or source['transmitted_bytes'] != 44 + source['frames'] * source['channels'] * source['sample_width']):
            raise ValueError
        if value['limitations'] != ['Machine transcript; review against the original audio.',
                                   'No timing, speaker identity or linguistic quality qualification.']:
            raise ValueError
        return value
    except (OSError, ValueError, TypeError, UnicodeError, KeyError, AttributeError, RecursionError, OverflowError):
        raise _error('The saved transcript record is invalid or changed. No provider request was made.') from None
