"""Inert selected-audio fixtures; no key, model, service or network is discovered."""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path

from carr_library.providers import ProfileStore, ProviderProfile
from carr_library.transcription_service import TranscriptionService
from carr_library import transcription_remote as remote

TOKEN = 'SYNTHETIC-REMOTE-STT-SECRET-DO-NOT-RETAIN'
AUDIO = b'RIFF synthetic selected recording; no acoustic inference is claimed.\x00'
RESPONSE_VALUE = {
    'language_code': 'uk', 'language_probability': 0.97, 'text': 'Вітаю, світе!',
    'words': [
        {'type': 'word', 'text': 'Вітаю,', 'start': 0.0, 'end': 0.4},
        {'type': 'spacing', 'text': ' '},
        {'type': 'word', 'text': 'світе!', 'start': 0.4, 'end': 1.0},
    ],
    'audio_duration_secs': 1.25, 'transcription_id': 'synthetic:1',
}
RESPONSE = json.dumps(RESPONSE_VALUE, ensure_ascii=False).encode('utf-8')


class MemoryVault:
    def __init__(self):
        self.values, self.reads = {}, []

    def put(self, reference, binding, secret):
        self.values[reference, binding] = secret

    def get(self, reference, binding):
        self.reads.append((reference, binding))
        return self.values[reference, binding]

    def delete(self, reference, binding):
        self.values.pop((reference, binding), None)


class RecordingTransport:
    def __init__(self, response=RESPONSE, error=None):
        self.response, self.error, self.calls = response, error, []

    def post(self, profile, route, payload, headers, **options):
        self.calls.append((profile, route, payload, dict(headers), dict(options)))
        if self.error is not None:
            raise self.error
        return self.response


@dataclass
class Prepared:
    root: Path
    source: Path
    profile: ProviderProfile
    vault: MemoryVault
    service: TranscriptionService

    def prepare(self):
        return self.service.prepare_remote(self.source, self.profile, language='uk',
                                            title='Синтетичний перевірений запис')


def environment(tmp_path):
    root = tmp_path / 'library'
    root.mkdir()
    source = tmp_path / 'Приватне джерело ü.wav'
    source.write_bytes(AUDIO)
    vault = MemoryVault()
    store = ProfileStore(root / 'api-connections.json', vault)
    profile = store.save(ProviderProfile('remote-stt', 'Synthetic account',
        'elevenlabs', 'https://api.elevenlabs.io/v1', 'scribe_v2', ('transcription',)),
        secret=TOKEN)
    return Prepared(root, source, profile, vault, TranscriptionService(root))


def request_for(source, *, language='uk'):
    raw = source.read_bytes()
    return remote.TranscriptionRequest(sha256(raw).hexdigest(), len(raw), source.suffix.lower(), language)


def passive_completed(prepared, identity, *, complete=True):
    """Build retained data through real Gateway/ledger and local publication APIs."""
    from dataclasses import asdict, replace
    from datetime import datetime, timezone
    from carr_library.audio.jobs import checked_directory
    from carr_library.providers import BudgetLedger, ProviderGateway
    review = prepared.service.review_remote(identity, estimated_micros=12500)
    definition = prepared.service.definition(identity)
    profile, request = remote.definition_binding(definition)
    approved = datetime.now(timezone.utc)
    # One historical anchor; cap the existing review without extending it.
    review = replace(review, expires_at=min(review.expires_at,
        approved.timestamp() + remote.MAX_REVIEW_SECONDS))
    attempt = dict(schema=remote.ATTEMPT_SCHEMA, job_id=identity,
        operation_id=review.operation_id, definition_sha256=review.definition_sha256,
        profile_fingerprint=review.profile_fingerprint, request_sha256=review.request_sha256,
        estimate_micros=review.estimate_micros, currency='USD',
        approval_sha256=remote.fingerprint(asdict(review.approval())),
        approved_utc=approved.isoformat(), review_expires_at=review.expires_at)
    job = prepared.service._job(identity)
    remote.write_new(job / 'remote-attempt.json', remote.canonical(attempt) + b'\n')
    ledger = BudgetLedger(prepared.root / 'api-operations.sqlite')
    transport = RecordingTransport()
    raw = ProviderGateway(ledger, vault=prepared.vault, transport=transport).perform(
        profile, request, approval=review.approval(), operation_id=review.operation_id,
        estimated_micros=review.estimate_micros,
        upload=remote.AudioUpload(job / definition['inputs'][0]['path']),
        review_expires_at=review.expires_at)
    call = checked_directory(job / 'remote-call', create=True)
    remote.write_new(call / 'response.json', raw)
    usage = dict(schema=remote.USAGE_SCHEMA, operation=ledger.report(identity)[0],
                 billing='actual provider charge unknown')
    remote.write_new(call / 'usage.json', remote.canonical(usage) + b'\n')
    summary = prepared.service.recover_remote(identity) if complete else None
    return summary, transport, review
