"""Explicit, bounded file transcription for an OpenAI-compatible endpoint.

No file is read and no request is sent merely by importing this module. The
caller snapshots one selected local file before reviewing consent. Only those
immutable bytes, an anonymous extension-bearing filename and the selected
model are uploaded. Neither local paths nor library contents enter the wire.

Wire contract reviewed 2026-12-09:
https://developers.openai.com/api/reference/resources/audio/subresources/transcriptions/methods/create
https://developers.openai.com/api/docs/guides/speech-to-text
"""
from __future__ import annotations

from dataclasses import dataclass, field
from hashlib import sha256
from html import unescape
import json
import math
from pathlib import Path
import re
from typing import ClassVar

from .providers import ProviderError, _digest, _unique_json
from .security._files import read_bytes


# The documented file maximum is 25 MB. This conservative decimal limit is
# independent of the existing 512 KiB JSON task limit and includes no overhead.
MAX_TRANSCRIPTION_AUDIO = 25_000_000
MAX_TRANSCRIPTION_REQUEST = MAX_TRANSCRIPTION_AUDIO + 4096
MAX_TRANSCRIPTION_RESPONSE = 4 * 1024 * 1024
AUDIO_TYPES = {
    'flac': 'audio/flac', 'mp3': 'audio/mpeg', 'mp4': 'audio/mp4',
    'mpeg': 'audio/mpeg', 'mpga': 'audio/mpeg', 'm4a': 'audio/mp4',
    'ogg': 'audio/ogg', 'wav': 'audio/wav', 'webm': 'audio/webm',
}
_FIELD = re.compile(r'[a-z_]{1,40}(?:\[\])?\Z')
_FILENAME = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9._-]{0,98}\.[a-z0-9]{1,8}\Z')
_MIME = re.compile(r'[a-z0-9.+-]+/[a-z0-9.+-]+\Z')


def multipart_upload(profile, request_fingerprint, fields, files):
    """Build a stable, bounded multipart body for an already typed request.

    This is encoding only: it grants no permission, accesses no credential and
    never transmits. The gateway still binds the exact typed request/profile
    to a durable approval before invoking its transport. Callers use fixed
    anonymous filenames and explicit MIME types, never a user's local path.
    """
    if (not isinstance(request_fingerprint, str)
            or not re.fullmatch('[0-9a-f]{64}', request_fingerprint)
            or type(fields) is not tuple or type(files) is not tuple
            or not 1 <= len(files) <= 10 or len(fields) > 10):
        raise ProviderError('Invalid bounded file-upload request.')
    boundary = 'resonance-upload-' + request_fingerprint[:48]
    marker = boundary.encode('ascii')
    chunks = []
    total_audio = 0
    names = set()
    for pair in fields:
        if (type(pair) is not tuple or len(pair) != 2 or type(pair[0]) is not str
                or not _FIELD.fullmatch(pair[0]) or pair[0] in names
                or type(pair[1]) is not str):
            raise ProviderError('Invalid file-upload field.')
        name, value = pair
        names.add(name)
        try:
            encoded = value.encode('utf-8', errors='strict')
        except UnicodeError:
            raise ProviderError('Invalid file-upload text.') from None
        if len(encoded) > 2048 or b'\x00' in encoded or marker in encoded:
            raise ProviderError('File-upload text exceeds its safe resource budget.')
        chunks.extend((b'--' + marker + b'\r\n',
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode('ascii'),
            encoded, b'\r\n'))
    for item in files:
        if (type(item) is not tuple or len(item) != 4
                or any(type(value) is not str for value in item[:3])):
            raise ProviderError('Invalid file-upload part.')
        name, filename, mime, raw = item
        if (not _FIELD.fullmatch(name) or name in names
                or not _FILENAME.fullmatch(filename) or not _MIME.fullmatch(mime)
                or type(raw) is not bytes or not raw or marker in raw):
            raise ProviderError('Invalid file-upload part or multipart boundary collision.')
        total_audio += len(raw)
        if total_audio > MAX_TRANSCRIPTION_AUDIO:
            raise ProviderError('Selected files exceed the 25,000,000-byte upload limit.')
        chunks.extend((b'--' + marker + b'\r\n',
            (f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
             f'Content-Type: {mime}\r\n\r\n').encode('ascii'), raw, b'\r\n'))
    chunks.append(b'--' + marker + b'--\r\n')
    if sum(map(len, chunks)) > MAX_TRANSCRIPTION_REQUEST:
        raise ProviderError('The file upload exceeds its multipart resource budget.')
    return b''.join(chunks), 'multipart/form-data; boundary=' + boundary


@dataclass(frozen=True)
class TranscriptionRequest:
    """Immutable selected bytes; private audio is never included in repr/hash logs."""
    audio: bytes = field(repr=False)
    format: str
    capability: ClassVar[str] = 'stt'

    def __post_init__(self):
        if (type(self.audio) is not bytes or not 0 < len(self.audio) <= MAX_TRANSCRIPTION_AUDIO
                or type(self.format) is not str or self.format not in AUDIO_TYPES):
            raise ProviderError('Choose supported audio of 1 to 25,000,000 bytes for transcription.')

    @classmethod
    def from_path(cls, path):
        try:
            path = Path(path)
            suffix = path.suffix.lower().lstrip('.')
            if suffix not in AUDIO_TYPES:
                raise ValueError
            raw = read_bytes(path, maximum=MAX_TRANSCRIPTION_AUDIO)
        except (OSError, ValueError, TypeError):
            raise ProviderError('Choose one unchanged, ordinary local audio file in a supported format, at most 25,000,000 bytes.') from None
        return cls(raw, suffix)

    @property
    def size_bytes(self):
        return len(self.audio)

    @property
    def audio_sha256(self):
        return sha256(self.audio).hexdigest()

    def fingerprint(self, profile):
        return _digest({'schema': 'carr-file-transcription/1',
            'profile': profile.fingerprint, 'capability': self.capability,
            'format': self.format, 'audio_sha256': self.audio_sha256,
            'size_bytes': self.size_bytes, 'response_format': 'json', 'stream': False})

    def wire(self, profile):
        if profile.provider != 'openai-compatible' or self.capability not in profile.capabilities:
            raise ProviderError('Select a file-transcription profile for this audio request.')
        return multipart_upload(profile, self.fingerprint(profile),
            (('model', profile.model), ('response_format', 'json'), ('stream', 'false')),
            (('file', 'audio.' + self.format, AUDIO_TYPES[self.format], self.audio),))


def decode_transcription_response(raw, *, secret=None):
    """Return only a complete JSON text result; an empty no-speech result is valid.

    Known metadata (languages, usage, logprobs) and compatible extra fields are
    retained in the raw ledger hash, never executed or substituted for text.
    Inspect the entire result before accepting it so a credential echoed in
    metadata cannot become a successful persisted response.
    """
    try:
        if type(raw) is not bytes or not 0 < len(raw) <= MAX_TRANSCRIPTION_RESPONSE:
            raise ValueError
        result = json.loads(raw.decode('utf-8', errors='strict'), object_pairs_hook=_unique_json,
                            parse_constant=lambda value: (_ for _ in ()).throw(ValueError()))
        if (type(result) is not dict or type(result.get('text')) is not str
                or result.get('error') is not None
                or result.get('type') in ('transcript.text.delta', 'transcript.text.segment')
                or ('finish_reason' in result and result['finish_reason'] != 'stop')):
            raise ValueError
        pending = [result]
        while pending:
            value = pending.pop()
            if isinstance(value, str):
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
            elif isinstance(value, dict):
                pending.extend(value.keys())
                pending.extend(value.values())
            elif isinstance(value, list):
                pending.extend(value)
            elif isinstance(value, float) and not math.isfinite(value):
                raise ValueError
        return result['text']
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise ProviderError('Unsupported transcription response; no transcript was accepted.') from None


def decoded_transcription_sha256(text):
    return _digest({'schema': 'carr-decoded-transcription/1', 'text': text})
