"""Explicit remote transcription through the existing provider, vault and ledger.

Only immutable, reviewed PCM-WAV bytes are sent. This module does not discover
credentials, record audio, run an inference engine, retry, or create a job store.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from html import unescape
import json
import math
import os
from pathlib import Path
import re
from time import monotonic
import uuid

from .audio.jobs import file_identity, regular_file, verified_reader
from .operations._state import local_path, regular
from .operations.broker import ResourceBroker
from .operations.models import ResourceRequest
from .providers import (AudioTranscriptionRequest, ProviderError, ProviderProfile,
                        MAX_TRANSCRIPTION_AUDIO, MAX_TRANSCRIPTION_RESPONSE,
                        _json, _unique_json)
from .research.export_file import _destination, _filename


MAX_TRANSCRIPTION_WORDS = 50000
MAX_TRANSCRIPTION_TEXT = 1024 * 1024


def decode_transcription_response(request, raw, *, secret=None, cancelled=lambda: False):
    """Accept one bounded synchronous transcript; timings are provider estimates.

    Provider strings are data only. Unknown command/URL/export variants cannot
    become output, and credential reflection is rejected before ledger success.
    """
    if (type(request) is not AudioTranscriptionRequest or type(raw) is not bytes
            or not 0 < len(raw) <= MAX_TRANSCRIPTION_RESPONSE):
        raise ProviderError('Invalid or oversized transcription response.')
    try:
        if cancelled():
            raise InterruptedError('Transcription review cancelled.')
        decoded = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_json,
                             parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if type(decoded) is not dict:
            raise ValueError
        required = {'language_code', 'language_probability', 'text', 'words'}
        optional = {'channel_index', 'additional_formats', 'transcription_id', 'entities',
                    'audio_duration_secs', 'edited_transcript'}
        if not required <= set(decoded) or set(decoded) - required - optional:
            raise ValueError
        if secret:
            probe = _json(decoded).decode('utf-8')
            for _ in range(5):
                if secret in probe:
                    raise ProviderError('Provider returned credential material; no response was saved.')
                following = unescape(probe)
                if following == probe:
                    break
                probe = following
            else:
                raise ValueError
        for name in ('channel_index', 'edited_transcript'):
            if decoded.get(name) is not None:
                raise ValueError
        for name in ('additional_formats', 'entities'):
            if decoded.get(name) not in (None, []):
                raise ValueError

        def plain(value, maximum, *, empty=False):
            if (type(value) is not str or '\x00' in value
                    or len(value.encode('utf-8', errors='strict')) > maximum
                    or (not empty and not value)):
                raise ValueError
            return value

        def finite(value, low, high):
            if type(value) not in (int, float) or not low <= value <= high or not math.isfinite(value):
                raise ValueError
            return value

        language = plain(decoded['language_code'], 3)
        if not re.fullmatch(r'[a-z]{2,3}', language):
            raise ValueError
        probability = finite(decoded['language_probability'], 0, 1)
        text = plain(decoded['text'], MAX_TRANSCRIPTION_TEXT, empty=True)
        duration = request._info.seconds
        reported_duration = decoded.get('audio_duration_secs')
        if reported_duration is not None:
            finite(reported_duration, 0, duration)
        identity = decoded.get('transcription_id')
        if identity is not None and not re.fullmatch(r'[A-Za-z0-9_-]{1,200}', plain(identity, 200)):
            raise ValueError
        if type(decoded['words']) is not list or len(decoded['words']) > MAX_TRANSCRIPTION_WORDS:
            raise ValueError
        words, previous_start, previous_end, total_text = [], 0, 0, 0
        for index, item in enumerate(decoded['words']):
            if index % 128 == 0 and cancelled():
                raise InterruptedError('Transcription review cancelled.')
            if (type(item) is not dict or not {'text', 'type'} <= set(item)
                    or set(item) - {'text', 'type', 'start', 'end', 'speaker_id',
                                    'logprob', 'characters', 'channel_index'}):
                raise ValueError
            word = plain(item['text'], 16384)
            total_text += len(word.encode('utf-8'))
            if total_text > MAX_TRANSCRIPTION_TEXT or item['type'] not in ('word', 'spacing', 'audio_event'):
                raise ValueError
            if item.get('characters') not in (None, []) or item.get('channel_index') is not None:
                raise ValueError
            start, end = item.get('start'), item.get('end')
            if start is None or end is None:
                if item['type'] != 'spacing' or start is not None or end is not None:
                    raise ValueError
            else:
                finite(start, 0, duration)
                finite(end, start, duration)
                if start < previous_start or end < previous_end:
                    raise ValueError
                previous_start, previous_end = start, end
            speaker = item.get('speaker_id')
            if speaker is not None and not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', plain(speaker, 100)):
                raise ValueError
            logprob = item.get('logprob')
            if logprob is not None:
                finite(logprob, -1e300, 0)
            words.append({'text': word, 'type': item['type'], 'start': start, 'end': end,
                          'speaker_id': speaker, 'logprob': logprob})
        if (text and not words) or (not text and words):
            raise ValueError
        if cancelled():
            raise InterruptedError('Transcription review cancelled.')
        return {'text': text, 'language_code': language,
                'language_probability': probability, 'words': words,
                'transcription_id': identity, 'audio_duration_secs': reported_duration}
    except ProviderError:
        raise
    except (ValueError, TypeError, KeyError, IndexError, UnicodeError, RecursionError, OverflowError):
        raise ProviderError('Unsupported transcription response; no transcript was accepted.') from None


def transcription_result(profile, request, raw):
    decoded = decode_transcription_response(request, raw)
    return _json({
        'schema': 'carr-provider-transcription/1', 'status': 'complete',
        'provider': profile.provider, 'endpoint': profile.endpoint,
        'profile_fingerprint': profile.fingerprint, 'requested_model': profile.model,
        'model_attestation': 'not supplied by this endpoint',
        'request_fingerprint': request.fingerprint(profile), 'source': request.source,
        'requested_language': request.language, 'response_sha256': sha256(raw).hexdigest(),
        'transcript': decoded,
        'notice': 'Provider-generated derivative. Review text, detected language and estimated word times against the exact source. This is not authenticated quotation evidence.',
    })


@dataclass(frozen=True)
class TranscriptionPreview:
    path: Path
    source_identity: tuple
    source_sha256: str
    source_bytes: int
    sample_rate: int
    channels: int
    frames: int
    language: str
    profile_fingerprint: str
    request_fingerprint: str

    @classmethod
    def captured(cls, path, identity, request, profile):
        source = request.source
        return cls(path, identity, source['sha256'], source['bytes'], source['sample_rate'],
                   source['channels'], source['frames'], request.language,
                   profile.fingerprint, request.fingerprint(profile))

    @property
    def seconds(self):
        return self.frames / self.sample_rate


class TranscriptionService:
    """The current ConnectionsController still owns billing and recoverable export."""
    def __init__(self, controller, *, broker=None):
        self.controller = controller
        self.root = local_path(controller.root, exists=True)
        info = regular(self.root, directory=True)
        self.root_identity = (info.st_dev, info.st_ino)
        self.broker = broker

    def _current(self, profile):
        if (local_path(self.controller.root, exists=True) != self.root
                or local_path(self.controller.store.path, exists=True)
                    != self.root / 'api-connections.json'):
            raise ProviderError('The current library changed. Review the audio task again.')
        info = regular(local_path(self.root, exists=True), directory=True)
        if (info.st_dev, info.st_ino) != self.root_identity:
            raise ProviderError('The current library changed. Review the audio task again.')
        if (type(profile) is not ProviderProfile or profile.provider != 'elevenlabs'
                or profile.capabilities != ('stt',)):
            raise ProviderError('Select a saved, explicit transcription profile.')
        saved = next((item for item in self.controller.store.profiles() if item.id == profile.id), None)
        if saved is None or saved.fingerprint != profile.fingerprint:
            raise ProviderError('The selected profile changed. Review the audio task again.')

    @contextmanager
    def _admitted(self, profile, *, output=None, timeout=180, operation_id=None, cancelled, guard):
        if type(timeout) not in (int, float) or not 0 < timeout <= 180 or not math.isfinite(timeout):
            raise ValueError('Choose a transcription operation budget from zero to 180 seconds.')
        started, lease = monotonic(), None
        def outside_lease():
            if cancelled():
                raise InterruptedError('Transcription cancelled before completion.')
            if monotonic() - started > timeout:
                raise TimeoutError('Transcription exceeded its elapsed-time budget.')
            guard()
            self._current(profile)
            return False
        def check():
            outside_lease()
            if lease is not None:
                lease.checkpoint()
            return False
        check()
        request = ResourceRequest(cpu_slots=1, memory_bytes=256 * 1024 * 1024,
            disk_bytes=16 * 1024 * 1024 if output is not None else 0,
            disk_path=output.parent if output is not None else None)
        broker = self.broker or ResourceBroker.for_app(self.root, cancelled=outside_lease)
        if (broker.root != self.root / 'runtime' / 'resources'
                or broker.policy_path != self.root / 'state' / 'operations' / 'resources.json'):
            raise ProviderError('Transcription requires the current library resource policy.')
        with broker.reserve(request, operation_id=operation_id or 'provider-stt:' + uuid.uuid4().hex,
                cancelled=outside_lease, timeout=min(60, timeout),
                run_timeout=timeout) as current:
            lease = current
            check()
            yield check

    @staticmethod
    def _capture(path, language, check, *, expected=None):
        path = Path(path).absolute()
        before = file_identity(regular_file(path))
        if expected is not None and before != expected:
            raise ProviderError('The selected audio changed. Review it again before any request.')
        if not 1 <= before[2] <= MAX_TRANSCRIPTION_AUDIO:
            raise ProviderError('Select one PCM16 WAV file of at most 32 MiB.')
        chunks, received = [], 0
        with verified_reader(path, expected_identity=before) as stream:
            while True:
                check()
                block = stream.read(min(128 * 1024, MAX_TRANSCRIPTION_AUDIO + 1 - received))
                if not block:
                    break
                received += len(block)
                if received > MAX_TRANSCRIPTION_AUDIO:
                    raise ProviderError('The selected audio exceeds its byte budget.')
                chunks.append(block)
            check()
            if received != before[2]:
                raise ProviderError('The selected audio changed during review.')
            request = AudioTranscriptionRequest(b''.join(chunks), language)
            check()
        return path, before, request

    def inspect(self, profile, path, *, language='auto', cancelled=lambda: False, guard=lambda: None):
        """Hash and validate on the existing worker; no credential or request is used."""
        with self._admitted(profile, timeout=60, cancelled=cancelled, guard=guard) as check:
            path, identity, request = self._capture(path, language, check)
            return TranscriptionPreview.captured(path, identity, request, profile)

    def run(self, profile, preview, output, *, approved=False, estimate_micros=None,
            cancelled=lambda: False, guard=lambda: None):
        if approved is not True or type(preview) is not TranscriptionPreview:
            raise ProviderError('Approve the exact reviewed audio, language, model and estimate.')
        if profile.fingerprint != preview.profile_fingerprint:
            raise ProviderError('The transcription profile changed after review.')
        requested = Path(output).absolute()
        _filename(requested.name)
        destination, _, previous = _destination(requested, self.root)
        if previous is not None:
            raise FileExistsError('Choose a new transcript output file.')
        operation = uuid.uuid4().hex
        with self._admitted(profile, output=destination, operation_id='provider:' + operation,
                            cancelled=cancelled, guard=guard) as check:
            path, identity, request = self._capture(
                preview.path, preview.language, check, expected=preview.source_identity)
            if (request.fingerprint(profile) != preview.request_fingerprint
                    or request.audio_sha256 != preview.source_sha256
                    or request.source != {'sha256': preview.source_sha256,
                        'bytes': preview.source_bytes, 'format': 'pcm16-wav',
                        'sample_rate': preview.sample_rate, 'channels': preview.channels,
                        'frames': preview.frames}):
                raise ProviderError('The selected audio or settings changed after review.')
            # The provider receives this immutable copy, never a file reopened by
            # a socket sender. Check the selected path until create-only commit.
            def current():
                check()
                if file_identity(regular_file(path)) != identity:
                    raise ProviderError('The selected audio changed after approval.')
                return False
            current()
            return self.controller.run(profile, request, destination, approved=True,
                estimate_micros=estimate_micros, cancelled=current, source_guard=current,
                operation_id=operation)
