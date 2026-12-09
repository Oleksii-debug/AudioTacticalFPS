"""Bounded, consent-bound audio uploads for the existing provider gateway.

No provider request is made here. Public wire contracts reviewed 2026-12-09:
https://elevenlabs.io/docs/api-reference/voices/ivc/create
https://developers.openai.com/api/reference/resources/audio/subresources/transcriptions/methods/create
The ElevenLabs SDK uses repeated ``files`` multipart parts. This adapter does
not perform verification, library-voice substitution, or a follow-up synthesis.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
from html import unescape
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
import struct
import wave


AUDIO_CAPABILITIES = frozenset(('voice_cloning', 'transcription'))
VOICE_CLONING_MODEL = 'instant-voice-cloning'
MAX_AUDIO_BYTES = 20 * 1024 * 1024
MAX_AUDIO_FILES = 5
MAX_AUDIO_REQUEST = MAX_AUDIO_BYTES + 64 * 1024
MAX_AUDIO_RESPONSE = 4 * 1024 * 1024
_VOICE_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,199}')
_UPLOAD_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,80}\.wav')


def audio_adapter_manifest():
    """Versioned supported contract, separate from vendor execution evidence."""
    return {'schema': 'carr-provider-audio-adapters/1', 'formats': ['PCM WAV'],
        'sample_rates': {'minimum': 8000, 'maximum': 192000}, 'channels': [1, 2],
        'sample_width_bytes': [1, 2, 3, 4], 'maximum_files': MAX_AUDIO_FILES,
        'maximum_audio_bytes': MAX_AUDIO_BYTES, 'maximum_response_bytes': MAX_AUDIO_RESPONSE,
        'rights_confirmation_required': True, 'exact_transfer_approval_required': True,
        'immutable_sample_inventory': True, 'local_paths_in_wire': False,
        'automatic_retry': False, 'automatic_provider_fallback': False,
        'cancellation': 'bounded existing transport; sent or unknown requests retain their reservation',
        'profiles_and_spending_authority_in_portable_backup': False,
        'adapters': {
            'voice_cloning': {'provider': 'elevenlabs', 'model': VOICE_CLONING_MODEL,
                'method': 'POST', 'route': '/voices/add', 'result': 'JSON voice registration receipt',
                'verification_may_be_required': True, 'automatic_synthesis': False,
                'schema_source': 'https://elevenlabs.io/docs/api-reference/voices/ivc/create'},
            'transcription': {'provider': 'openai-compatible', 'method': 'POST',
                'route': '/audio/transcriptions', 'maximum_files': 1,
                'response_format': 'json', 'language_hint': 'two-letter ISO 639-1 or empty for detection',
                'result': 'JSON transcript; empty text is a completed no-speech result',
                'schema_source': 'https://developers.openai.com/api/reference/resources/audio/subresources/transcriptions/methods/create'}},
        'live_vendor_execution': 'separate authorized acceptance; never inferred from controlled tests'}


class AudioRequestError(ValueError):
    """Fixed, user-readable audio contract refusal without input paths or bytes."""


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def _plain(value, *, maximum=200, empty=False):
    if (type(value) is not str or len(value) > maximum
            or (not empty and not value.strip())
            or any(ord(char) < 32 or 0x7f <= ord(char) <= 0x9f
                   or 0xd800 <= ord(char) <= 0xdfff or char in '\u2028\u2029'
                   for char in value)):
        raise AudioRequestError('Use bounded plain text for the audio task.')
    value.encode('utf-8', errors='strict')


def _wave_info(data):
    if (type(data) is not bytes or not 44 <= len(data) <= MAX_AUDIO_BYTES
            or data[:4] != b'RIFF' or data[8:12] != b'WAVE'
            or struct.unpack('<I', data[4:8])[0] + 8 != len(data)):
        raise AudioRequestError('Choose a complete PCM WAV file within the 20 MiB audio limit.')
    try:
        with wave.open(BytesIO(data), 'rb') as stream:
            channels, width, rate, frames, compression, _ = stream.getparams()
            if (channels not in (1, 2) or width not in (1, 2, 3, 4)
                    or not 8000 <= rate <= 192000 or frames <= 0
                    or compression != 'NONE'):
                raise ValueError
            # Inspect the complete declared data, including a partial trailing
            # frame. Header-only, truncated and zero-duration audio is refused.
            payload = stream.readframes(frames + 1)
            if len(payload) != frames * channels * width:
                raise ValueError
            return frames, rate, channels, width
    except (wave.Error, EOFError, ValueError, OverflowError, struct.error):
        raise AudioRequestError('Choose a complete PCM WAV with one or two channels and positive duration.') from None


@dataclass(frozen=True)
class AudioSample:
    """An immutable reviewed upload; no local path or reusable file permission."""
    name: str
    data: bytes = field(repr=False)
    frames: int = field(init=False)
    sample_rate: int = field(init=False)
    channels: int = field(init=False)
    sample_width: int = field(init=False, repr=False)

    def __post_init__(self):
        if type(self.name) is not str or not _UPLOAD_NAME.fullmatch(self.name):
            raise AudioRequestError('Use a simple WAV upload name without a path.')
        values = _wave_info(self.data)
        for key, value in zip(('frames', 'sample_rate', 'channels', 'sample_width'), values):
            object.__setattr__(self, key, value)

    @property
    def inventory(self):
        return {'name': self.name, 'bytes': len(self.data),
                'sha256': sha256(self.data).hexdigest(), 'frames': self.frames,
                'sample_rate': self.sample_rate, 'channels': self.channels,
                'duration_seconds': self.frames / self.sample_rate}


def read_audio_samples(paths, *, cancelled=lambda: False):
    """Read exact selected local files once, before the final transfer review."""
    from .audio.jobs import verified_reader
    if type(paths) not in (list, tuple) or not 1 <= len(paths) <= MAX_AUDIO_FILES:
        raise AudioRequestError('Select one to five PCM WAV files, at most 20 MiB in total.')
    samples, total = [], 0
    for index, value in enumerate(paths, 1):
        if cancelled():
            raise AudioRequestError('Audio selection cancelled before transmission.')
        path = Path(value)
        if path.suffix.lower() != '.wav':
            raise AudioRequestError('This audio upload supports PCM WAV files only.')
        try:
            with verified_reader(path) as stream:
                size = os.fstat(stream.fileno()).st_size
                if not 44 <= size <= MAX_AUDIO_BYTES - total:
                    raise AudioRequestError('Selected audio exceeds the 20 MiB total limit.')
                chunks, remaining = [], size
                while remaining:
                    if cancelled():
                        raise AudioRequestError('Audio selection cancelled before transmission.')
                    block = stream.read(min(65536, remaining))
                    if not block:
                        raise ValueError
                    chunks.append(block)
                    remaining -= len(block)
                if stream.read(1):
                    raise ValueError
                data = b''.join(chunks)
        except AudioRequestError:
            raise
        except (OSError, ValueError, RuntimeError):
            raise AudioRequestError('The selected local audio changed or could not be read safely.') from None
        if cancelled():
            raise AudioRequestError('Audio selection cancelled before transmission.')
        samples.append(AudioSample(f'sample-{index:03d}.wav', data))
        total += len(data)
    return tuple(samples)


@dataclass(frozen=True)
class ProviderAudioRequest:
    capability: str
    samples: tuple[AudioSample, ...] = field(repr=False)
    rights_confirmed: bool
    name: str = ''
    language: str = ''

    def __post_init__(self):
        if type(self.capability) is not str or self.capability not in AUDIO_CAPABILITIES:
            raise AudioRequestError('Choose voice registration or speech transcription.')
        if self.rights_confirmed is not True:
            raise AudioRequestError('Confirm permission to process and upload the selected audio and voice.')
        if (type(self.samples) is not tuple or not 1 <= len(self.samples) <= MAX_AUDIO_FILES
                or any(type(sample) is not AudioSample for sample in self.samples)
                or sum(len(sample.data) for sample in self.samples) > MAX_AUDIO_BYTES
                or len({sample.name for sample in self.samples}) != len(self.samples)):
            raise AudioRequestError('Select distinct WAV uploads within the file and byte limits.')
        if self.capability == 'voice_cloning':
            _plain(self.name)
            if self.language != '':
                raise AudioRequestError('A source-language hint only applies to transcription.')
        else:
            if len(self.samples) != 1 or self.name != '':
                raise AudioRequestError('Transcription requires exactly one WAV file and no voice name.')
            if type(self.language) is not str or (self.language and not re.fullmatch('[a-z]{2}', self.language)):
                raise AudioRequestError('Choose a two-letter ISO 639-1 language code or leave it empty for detection.')

    @property
    def inventory(self):
        return tuple(sample.inventory for sample in self.samples)

    def fingerprint(self, profile):
        return sha256(_json({'schema': 'carr-provider-audio-task/1',
            'profile': profile.fingerprint, 'capability': self.capability,
            'samples': self.inventory, 'rights_confirmed': self.rights_confirmed,
            'name': self.name, 'language': self.language})).hexdigest()


def audio_wire(profile, request):
    """Return the one documented route, deterministic multipart bytes and type."""
    if type(request) is not ProviderAudioRequest:
        raise AudioRequestError('Use an exact typed audio upload request.')
    if request.capability == 'voice_cloning':
        if (profile.provider != 'elevenlabs' or profile.local
                or profile.capabilities != ('voice_cloning',)
                or profile.model != VOICE_CLONING_MODEL):
            raise AudioRequestError('Select the dedicated ElevenLabs instant voice registration profile.')
        route, fields, file_field = '/voices/add', (('name', request.name),
                                                   ('remove_background_noise', 'false')), 'files'
    else:
        if profile.provider != 'openai-compatible' or profile.capabilities != ('transcription',):
            raise AudioRequestError('Select the dedicated compatible transcription profile.')
        route, fields, file_field = '/audio/transcriptions', (
            ('model', profile.model), ('response_format', 'json')), 'file'
        if request.language:
            fields += (('language', request.language),)
    boundary = 'carr-audio-' + request.fingerprint(profile)[:48]
    marker = ('\r\n--' + boundary).encode('ascii')
    if any(marker in sample.data for sample in request.samples):
        raise AudioRequestError('The audio cannot be framed unambiguously for this reviewed task.')
    chunks = []
    for key, value in fields:
        chunks.extend((('--' + boundary + '\r\n').encode('ascii'),
            f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode('ascii'),
            value.encode('utf-8'), b'\r\n'))
    for sample in request.samples:
        chunks.extend((('--' + boundary + '\r\n').encode('ascii'),
            (f'Content-Disposition: form-data; name="{file_field}"; filename="{sample.name}"\r\n'
             'Content-Type: audio/wav\r\n\r\n').encode('ascii'), sample.data, b'\r\n'))
    chunks.append(('--' + boundary + '--\r\n').encode('ascii'))
    raw = b''.join(chunks)
    if len(raw) > MAX_AUDIO_REQUEST:
        raise AudioRequestError('The reviewed audio request exceeds its byte limit.')
    return route, raw, 'multipart/form-data; boundary=' + boundary


def decode_audio_response(request, raw, *, secret=None):
    """Admit bounded JSON, including every field's credential-reflection check."""
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError
            result[key] = value
        return result

    def inspect(value, depth=0):
        if depth > 16:
            raise ValueError
        if type(value) is str:
            value.encode('utf-8', errors='strict')
            if '\x00' in value:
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
        elif type(value) is dict:
            for key, item in value.items():
                inspect(key, depth + 1)
                inspect(item, depth + 1)
        elif type(value) is list:
            for item in value:
                inspect(item, depth + 1)
        elif type(value) is float and not math.isfinite(value):
            raise ValueError

    try:
        if type(request) is not ProviderAudioRequest or type(raw) is not bytes or not 0 < len(raw) <= MAX_AUDIO_RESPONSE:
            raise ValueError
        decoded = json.loads(raw.decode('utf-8'), object_pairs_hook=unique,
            parse_constant=lambda value: (_ for _ in ()).throw(ValueError()))
        if type(decoded) is not dict:
            raise ValueError
        inspect(decoded)
        if request.capability == 'voice_cloning':
            if (not {'voice_id', 'requires_verification'} <= set(decoded)
                    or set(decoded) - {'voice_id', 'requires_verification', 'library_voice_match'}
                    or type(decoded['voice_id']) is not str or not _VOICE_ID.fullmatch(decoded['voice_id'])
                    or type(decoded['requires_verification']) is not bool):
                raise ValueError
            match = decoded.get('library_voice_match')
            if match is not None and (type(match) is not dict
                    or set(match) != {'library_voice_id', 'public_owner_id'}
                    or any(type(value) is not str or not _VOICE_ID.fullmatch(value) for value in match.values())
                    or decoded['requires_verification'] is not True):
                raise ValueError
        else:
            if (type(decoded.get('text')) is not str
                    or set(decoded) - {'text', 'usage', 'logprobs', 'languages'}):
                raise ValueError
            # Empty text is a valid completed no-speech result, not a reason to
            # release the reservation or repeat a possibly charged request.
            languages = decoded.get('languages')
            if languages is not None and (type(languages) is not list or len(languages) > 64
                    or any(type(row) is not dict or set(row) != {'code'}
                           or type(row['code']) is not str
                           or not re.fullmatch(r'[a-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,3}', row['code'])
                           for row in languages)):
                raise ValueError
            usage = decoded.get('usage')
            if usage is not None:
                if type(usage) is not dict:
                    raise ValueError
                if usage.get('type') == 'duration':
                    if (set(usage) != {'type', 'seconds'} or type(usage['seconds']) not in (int, float)
                            or usage['seconds'] < 0 or not math.isfinite(usage['seconds'])):
                        raise ValueError
                elif usage.get('type') == 'tokens':
                    required = {'type', 'input_tokens', 'output_tokens', 'total_tokens'}
                    if (not required <= set(usage) or set(usage) - required - {'input_token_details'}
                            or any(type(usage[key]) is not int or usage[key] < 0
                                   for key in ('input_tokens', 'output_tokens', 'total_tokens'))
                            or usage['total_tokens'] != usage['input_tokens'] + usage['output_tokens']):
                        raise ValueError
                    details = usage.get('input_token_details')
                    if details is not None and (type(details) is not dict
                            or set(details) - {'audio_tokens', 'text_tokens'}
                            or any(type(value) is not int or not 0 <= value <= usage['input_tokens']
                                   for value in details.values())):
                        raise ValueError
                else:
                    raise ValueError
            logprobs = decoded.get('logprobs')
            if logprobs is not None and (type(logprobs) is not list or len(logprobs) > 100000
                    or any(type(row) is not dict or set(row) - {'token', 'bytes', 'logprob'}
                           or (row.get('token') is not None and type(row['token']) is not str)
                           or (row.get('logprob') is not None and (
                               type(row['logprob']) not in (int, float) or row['logprob'] > 0))
                           or (row.get('bytes') is not None and (
                               type(row['bytes']) is not list or len(row['bytes']) > 1000
                               or any(type(value) not in (int, float) or not 0 <= value <= 255
                                      or int(value) != value for value in row['bytes'])))
                           for row in logprobs)):
                raise ValueError
        return decoded
    except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError, KeyError):
        raise AudioRequestError('Unsupported or incomplete audio provider response; no result was accepted.') from None
