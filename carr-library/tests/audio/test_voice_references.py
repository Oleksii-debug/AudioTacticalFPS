"""Real PCM/typed-state regressions; no engine or acoustic qualification."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
from types import SimpleNamespace
import threading
import wave

import pytest

from carr_library.audio import voice_references as references
from carr_library.durable_state import encode
from carr_library.audio.recording import RecordingService, RecordingOptions
from carr_library.audio.playback import PlaybackStatus
from carr_library.audio.cleanup import AudioCleanupPending

NOW = datetime(2026, 11, 28, 12, 0, 0, tzinfo=timezone.utc)
PACKAGE = {'engine': 'holos', 'id': 'reviewed-speaker', 'version': '1.0.0',
           'manifest_sha256': 'a' * 64}
ROOT_SHA = 'b' * 64


def consent(**changes):
    value = {'speaker': 'Consenting reference speaker', 'authority': 'self',
             'rights_basis': 'Explicit local test permission for this synthetic fixture.',
             'uses': ['prepare', 'synthesize', 'export'],
             'issued_utc': '2026-11-28T11:00:00Z',
             'expires_utc': '2026-11-28T13:00:00Z', 'attested': True}
    value.update(changes)
    return value


def pcm(path, *, channels=1, rate=16000, samples=None, width=2):
    samples = [0] * 80 + [1000] * 80 + [32767] + [0] * 80 if samples is None else samples
    with wave.open(str(path), 'wb') as output:
        output.setnchannels(channels)
        output.setsampwidth(width)
        output.setframerate(rate)
        if width == 2:
            output.writeframes(struct.pack('<' + 'h' * (len(samples) * channels),
                                          *(sample for sample in samples for _ in range(channels))))
        else:
            output.writeframes(bytes([128]) * len(samples) * channels)
    return path


@pytest.fixture(autouse=True)
def private_machine_admission(tmp_path, monkeypatch):
    from carr_library.audio import voice_runtime_guard
    directory = tmp_path / 'machine-admission'
    monkeypatch.setattr(voice_runtime_guard, '_state_home',
                        lambda: references.checked_directory(directory, create=True))
    return directory


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setattr(references, '_now', lambda: NOW)
    root = tmp_path / 'library'
    root.mkdir()
    return references.VoiceReferenceService(root)


def prepared(service, tmp_path, **options):
    path = pcm(tmp_path / ('input-' + str(len(tuple(tmp_path.iterdir()))) + '.wav'))
    return service.prepare_import(path, name='Reviewed local reference', consent=consent(),
                                  threshold_dbfs=-40, minimum_seconds=.002, **options)


def bind(service, row, package=PACKAGE):
    with service.authorization(row['id'], 'bind', expected_sha256=row['document_sha256'],
                               package=package, writing=True) as grant:
        value = grant.bind_package(package=package, profile_id='c' * 32,
            runtime_manifest_sha256='d' * 64, runtime_root_sha256=ROOT_SHA)
        assert grant.document_sha256 == value['document_sha256']
    return value


@pytest.mark.parametrize('channels', [1, 2])
def test_reference_preparation_copies_and_measures_actual_pcm_without_running_an_engine(service, tmp_path, monkeypatch, channels):
    from carr_library.runtime_settings import EngineProfileStore
    from carr_library.audio import player
    def forbidden(*args, **kwargs):
        raise AssertionError('Reference preparation must not start discovery, playback or a model.')
    monkeypatch.setattr(EngineProfileStore, 'admit', forbidden)
    monkeypatch.setattr(RecordingService, '_runtime', forbidden)
    monkeypatch.setattr(player, 'WavePlayer', forbidden)
    source = pcm(tmp_path / 'original.wav', channels=channels)
    before = source.read_bytes()
    result = service.prepare_import(source, name='My reviewed reference', consent=consent(),
        threshold_dbfs=-40, minimum_seconds=.002)
    assert source.read_bytes() == before
    assert Path(result['path']).read_bytes() == before
    assert Path(result['path']) != source
    assert result['audio']['sha256'] == hashlib.sha256(before).hexdigest()
    assert result['audio']['channels'] == channels
    assert result['audio']['frames'] == 241
    assert result['inspection']['peak']['clipped'] is True
    assert result['inspection']['silence']['interval_count'] == 2
    assert result['inspection']['silence']['intervals'] == [
        {'start_frame': 0, 'end_frame': 80, 'frames': 80},
        {'start_frame': 161, 'end_frame': 241, 'frames': 80}]
    assert result['status'] == 'PREPARED_REFERENCE'
    assert result['preparation'] == 'REFERENCE_PREPARED_ONLY'
    assert result['runtime_admission'] == 'NOT_CHECKED'
    assert result['cloning_quality'] == 'NOT_QUALIFIED'
    assert result['package_binding'] is None
    assert service.get(result['id']) == result
    assert service.list()[0]['audio_verified'] is False


@pytest.mark.parametrize('changes', [
    {'attested': False},
    {'authority': 'unknown'},
    {'speaker': ''},
    {'rights_basis': ''},
    {'uses': ['synthesize']},
    {'uses': ['prepare', 'prepare']},
    {'uses': ['prepare', 'arbitrary-network-use']},
    {'issued_utc': '2026-11-28T12:00:01Z'},
    {'expires_utc': '2026-11-28T12:00:00Z'},
    {'expires_utc': '2026-11-28T10:00:00Z'},
    {'expires_utc': '2026-11-28T13:00:00+00:00'},
])
def test_reference_preparation_requires_explicit_current_closed_consent(service, tmp_path, changes):
    source = pcm(tmp_path / 'source.wav')
    with pytest.raises((ValueError, references.ReferenceAuthorizationError)):
        service.prepare_import(source, name='Review', consent=consent(**changes),
                               threshold_dbfs=-40, minimum_seconds=.002)
    assert not service.directory.exists()
    assert source.exists()


@pytest.mark.parametrize('kind', ['not-wave', 'empty', '8-bit', 'oversized'])
def test_reference_preparation_refuses_invalid_or_unbounded_pcm(service, tmp_path, monkeypatch, kind):
    source = tmp_path / 'source.wav'
    if kind == 'not-wave':
        source.write_bytes(b'not PCM')
    elif kind == 'empty':
        pcm(source, samples=[])
    elif kind == '8-bit':
        pcm(source, width=1)
    else:
        pcm(source)
        monkeypatch.setattr(references, 'MAX_REFERENCE_BYTES', source.stat().st_size - 1)
    with pytest.raises(ValueError):
        service.prepare_import(source, name='Review', consent=consent(),
                               threshold_dbfs=-40, minimum_seconds=.002)
    assert service.list() == ()
    assert not tuple(service.directory.glob('.pending-*')) if service.directory.exists() else True


@pytest.mark.parametrize('mode', ['cancel', 'source-change'])
def test_reference_preparation_refuses_cancelled_or_changed_source_before_publication(service, tmp_path, mode):
    source = pcm(tmp_path / 'source.wav')
    cancelled = threading.Event()
    called = []
    def observe(message):
        if called:
            return
        called.append(message)
        if mode == 'cancel':
            cancelled.set()
        else:
            source.write_bytes(source.read_bytes()[:-2] + b'\x01\x00')
    with pytest.raises((InterruptedError, OSError, ValueError, RuntimeError)):
        service.prepare_import(source, name='Review', consent=consent(),
            threshold_dbfs=-40, minimum_seconds=.002,
            cancelled=cancelled.is_set, on_status=observe)
    assert called
    assert service.list() == ()
    assert not tuple(service.directory.glob('.pending-*'))


@pytest.mark.parametrize('outcome', ['owned-sync-failure', 'foreign-sync-failure', 'foreign-return'])
def test_reference_publication_receipt_requires_the_same_owned_stage_directory(
        service, tmp_path, monkeypatch, outcome):
    original = references.publish_noreplace
    observed = {}
    def publication(stage, destination, **kwargs):
        expected = stage.stat().st_dev, stage.stat().st_ino
        original(stage, destination, **kwargs)
        if outcome.startswith('foreign'):
            displaced = tmp_path / 'displaced-owned-stage'
            destination.rename(displaced)
            shutil.copytree(displaced, destination)
            assert (destination.stat().st_dev, destination.stat().st_ino) != expected
            observed['displaced'] = displaced
        observed['destination'] = destination
        observed['bytes'] = {item.name: item.read_bytes() for item in destination.iterdir()}
        if outcome != 'foreign-return':
            raise OSError('directory durability failed after the selected publication seam')
    monkeypatch.setattr(references, 'publish_noreplace', publication)
    if outcome == 'owned-sync-failure':
        with pytest.raises(references.VoiceReferenceCommittedError) as raised:
            prepared(service, tmp_path)
        result = raised.value.result
        assert result['status'] == 'PREPARED_REFERENCE'
        assert service.get(result['id'])['document_sha256'] == result['document_sha256']
    else:
        expected_error = OSError if outcome == 'foreign-sync-failure' else RuntimeError
        with pytest.raises(expected_error) as raised:
            prepared(service, tmp_path)
        assert not isinstance(raised.value, references.VoiceReferenceCommittedError)
        assert not hasattr(raised.value, 'committed_result')
        assert observed['displaced'].is_dir()
    assert {item.name: item.read_bytes() for item in observed['destination'].iterdir()} == observed['bytes']
    assert not tuple(service.directory.glob('.pending-reference-*'))


def retained_recording(service):
    store = RecordingService(service.root)
    identity = 'e' * 32
    source = pcm(store.root / (identity + '.wav'))
    options = RecordingOptions(max_seconds=1, sample_rate=16000, channels=1, max_bytes=65536)
    audio = RecordingService._audio(source, options, lambda: False)
    receipt = {'schema': 'carr-recording/1', 'id': identity, 'filename': source.name,
               'title': 'Existing capture', 'created': '2026-11-28T11:00:00Z',
               'source': {'kind': 'microphone', 'backend': 'dshow', 'device_id': 'f' * 64,
                          'name': 'Synthetic receipt fixture'},
               'ffmpeg_sha256': '1' * 64, 'audio': audio,
               'limits': {'max_seconds': 1, 'sample_rate': 16000, 'channels': 1, 'max_bytes': 65536},
               'completion': 'stopped'}
    raw = json.dumps(receipt, ensure_ascii=False, indent=3).encode('utf-8') + b'\n'
    receipt_path = store.root / (identity + '.json')
    receipt_path.write_bytes(raw)
    return store, identity, source, audio, receipt_path, raw


def test_existing_recording_receipt_is_verified_and_bound_by_its_actual_raw_hash(service, tmp_path, monkeypatch):
    store, identity, source, audio, receipt_path, raw = retained_recording(service)
    monkeypatch.setattr(RecordingService, '_runtime', lambda *args, **kwargs: pytest.fail('no microphone/runtime'))
    before_audio = source.read_bytes()
    result = service.prepare_recording(identity, name='Reference from saved recording',
        consent=consent(), threshold_dbfs=-40, minimum_seconds=.002)
    assert result['origin'] == {'kind': 'recording', 'recording_id': identity,
        'receipt_sha256': hashlib.sha256(raw).hexdigest(), 'source_sha256': audio['sha256']}
    assert source.read_bytes() == before_audio
    assert receipt_path.read_bytes() == raw
    assert Path(result['path']).read_bytes() == before_audio


@pytest.mark.parametrize('signal_type', [KeyboardInterrupt, SystemExit])
def test_recording_receipt_teardown_preserves_a_prepared_result_on_control_signal(
        service, tmp_path, monkeypatch, signal_type):
    _, identity, source, audio, receipt_path, raw = retained_recording(service)
    original = references.verified_reader
    @contextmanager
    def interrupted_close(path, **kwargs):
        with original(path, **kwargs) as stream:
            yield stream
        if Path(path) == receipt_path:
            raise signal_type('recording reader closed after the reference was published')
    monkeypatch.setattr(references, 'verified_reader', interrupted_close)
    with pytest.raises(signal_type) as raised:
        service.prepare_recording(identity, name='Committed before the signal',
            consent=consent(), threshold_dbfs=-40, minimum_seconds=.002)
    result = raised.value.committed_result
    assert result['status'] == 'PREPARED_REFERENCE'
    assert result['audio']['sha256'] == audio['sha256']
    assert result['origin']['receipt_sha256'] == hashlib.sha256(raw).hexdigest()
    assert service.get(result['id'])['document_sha256'] == result['document_sha256']
    assert Path(result['path']).read_bytes() == source.read_bytes()
    assert receipt_path.read_bytes() == raw


def test_reference_remeasurement_is_read_only_and_reports_selected_criteria(service, tmp_path):
    row = prepared(service, tmp_path)
    path = service.directory / row['id'] / 'review.json'
    before = path.read_bytes()
    result = service.review(row['id'], expected_sha256=row['document_sha256'],
                            threshold_dbfs=-80, minimum_seconds=.1)
    assert result['inspection_is_saved'] is False
    assert result['inspection']['silence']['criteria']['minimum_seconds'] == .1
    assert result['inspection']['silence']['interval_count'] == 0
    assert result['document_sha256'] == row['document_sha256']
    assert path.read_bytes() == before


@pytest.mark.parametrize('scope', ['synthesize', 'export'])
def test_missing_selected_use_denies_package_use_without_falling_back(service, tmp_path, scope):
    row = prepared(service, tmp_path)
    row = service.renew_consent(row['id'], expected_sha256=row['document_sha256'],
                               consent=consent(uses=['prepare']))
    row = bind(service, row)
    with pytest.raises(references.ReferenceAuthorizationError, match='does not permit'):
        with service.authorization(row['id'], scope, expected_sha256=row['document_sha256'],
                                   package=PACKAGE):
            pytest.fail('A denied use was admitted.')


def test_expiry_is_inclusive_and_the_held_authorization_stops_at_the_exact_boundary(service, tmp_path, monkeypatch):
    row = bind(service, prepared(service, tmp_path))
    before = datetime(2026, 11, 28, 12, 59, 59, tzinfo=timezone.utc)
    monkeypatch.setattr(references, '_now', lambda: before)
    with service.authorization(row['id'], 'synthesize',
            expected_sha256=row['document_sha256'], package=PACKAGE) as grant:
        assert grant.assert_active('synthesize', PACKAGE)
        monkeypatch.setattr(references, '_now', lambda: before + timedelta(seconds=1))
        assert grant.stopped() is True
        with pytest.raises(references.ReferenceAuthorizationError, match='expired'):
            grant.assert_active('synthesize', PACKAGE)
    with pytest.raises(references.ReferenceAuthorizationError, match='expired'):
        with service.authorization(row['id'], 'synthesize',
                expected_sha256=row['document_sha256'], package=PACKAGE):
            pytest.fail('An expired grant was admitted.')


def test_renewal_invalidates_the_old_snapshot_and_does_not_mint_runtime_admission(service, tmp_path):
    row = bind(service, prepared(service, tmp_path))
    renewed = service.renew_consent(row['id'], expected_sha256=row['document_sha256'],
                                   consent=consent(expires_utc=None))
    assert renewed['document_sha256'] != row['document_sha256']
    assert renewed['revision'] == row['revision'] + 1
    assert renewed['runtime_admission'] == 'NOT_CHECKED'
    with pytest.raises(references.ReferenceAuthorizationError, match='snapshot changed'):
        with service.authorization(row['id'], 'synthesize',
                expected_sha256=row['document_sha256'], package=PACKAGE):
            pytest.fail('A stale trusted pointer was admitted.')
    with service.authorization(row['id'], 'synthesize',
            expected_sha256=renewed['document_sha256'], package=PACKAGE):
        pass


@pytest.mark.parametrize('operation', ['renew', 'revoke', 'bind'])
def test_bound_mutation_denies_old_machine_admission_before_publishing_portable_json(
        service, tmp_path, monkeypatch, operation):
    from carr_library.audio import voice_runtime_guard
    row = bind(service, prepared(service, tmp_path))
    path = service.directory / row['id'] / 'review.json'
    original_invalidate = voice_runtime_guard.invalidate_reference_admission
    original_write = references.atomic_json
    events = []
    def invalidated(root, root_identity, reference_id):
        assert root == service.root and root_identity == service.root_identity
        assert reference_id == row['id']
        assert hashlib.sha256(path.read_bytes()).hexdigest() == row['document_sha256']
        result = original_invalidate(root, root_identity, reference_id)
        events.append('denied')
        return result
    def published(selected, value, **kwargs):
        assert selected == path and events == ['denied']
        events.append('publish')
        return original_write(selected, value, **kwargs)
    monkeypatch.setattr(voice_runtime_guard, 'invalidate_reference_admission', invalidated)
    monkeypatch.setattr(references, 'atomic_json', published)
    if operation == 'renew':
        result = service.renew_consent(row['id'], expected_sha256=row['document_sha256'],
                                       consent=consent(expires_utc=None))
    elif operation == 'revoke':
        result = service.request_revocation(row['id'], expected_sha256=row['document_sha256'],
                                             reason='Withdraw current local admission')
    else:
        result = bind(service, row)
    assert events == ['denied', 'publish']
    assert result['document_sha256'] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert path.read_bytes() == encode(json.loads(path.read_bytes()))


def test_failure_to_invalidate_machine_admission_prevents_portable_consent_rewrite(service, tmp_path, monkeypatch):
    from carr_library.audio import voice_runtime_guard
    row = bind(service, prepared(service, tmp_path))
    path = service.directory / row['id'] / 'review.json'
    before = path.read_bytes()
    def refused(*args):
        raise PermissionError('machine-local admission remains unreadable')
    monkeypatch.setattr(voice_runtime_guard, 'invalidate_reference_admission', refused)
    monkeypatch.setattr(references, 'atomic_json', lambda *args, **kwargs: pytest.fail('published before denial'))
    with pytest.raises(PermissionError, match='machine-local admission'):
        service.request_revocation(row['id'], expected_sha256=row['document_sha256'], reason='Withdraw')
    assert path.read_bytes() == before
    assert service.get(row['id'])['document_sha256'] == row['document_sha256']


def test_explicit_same_package_version_switch_updates_only_the_reviewed_host_binding(service, tmp_path):
    row = bind(service, prepared(service, tmp_path))
    next_package = {**PACKAGE, 'version': '2.0.0', 'manifest_sha256': '2' * 64}
    with service.authorization(row['id'], 'activate', expected_sha256=row['document_sha256'],
                               package=next_package, writing=True) as grant:
        updated = grant.bind_package(package=next_package, profile_id='3' * 32,
                                    runtime_manifest_sha256='4' * 64, runtime_root_sha256=ROOT_SHA)
    assert updated['package_binding']['package'] == next_package
    assert updated['audio'] == row['audio']
    assert updated['consent'] == row['consent']
    assert updated['runtime_admission'] == 'NOT_CHECKED'
    with pytest.raises(references.ReferenceAuthorizationError):
        with service.authorization(row['id'], 'synthesize',
                expected_sha256=updated['document_sha256'], package=PACKAGE):
            pytest.fail('The old version was substituted.')
    foreign = {**next_package, 'id': 'another-speaker'}
    with pytest.raises(references.ReferenceAuthorizationError, match='different owner package'):
        with service.authorization(row['id'], 'bind',
                expected_sha256=updated['document_sha256'], package=foreign, writing=True):
            pytest.fail('A different owner profile was substituted.')


@pytest.mark.parametrize('invalid_kind', ['unissued', 'different-runtime'])
def test_bound_revocation_is_pending_and_requires_the_exact_confirmed_owner_receipt(service, tmp_path, monkeypatch, invalid_kind):
    from carr_library.audio import voice_package_maintenance
    row = bind(service, prepared(service, tmp_path))
    pending = service.request_revocation(row['id'], expected_sha256=row['document_sha256'],
                                         reason='Speaker withdrew this permission.')
    assert pending['status'] == 'REVOCATION_PENDING'
    assert pending['revocation']['completed_utc'] is None
    with pytest.raises(references.ReferenceAuthorizationError):
        with service.authorization(row['id'], 'synthesize',
                expected_sha256=pending['document_sha256'], package=PACKAGE):
            pytest.fail('Pending revocation still admitted synthesis.')
    actual = SimpleNamespace(runtime_root_sha256=ROOT_SHA)
    foreign = SimpleNamespace(runtime_root_sha256='0' * 64)
    # The package bridge's sealed receipt construction is covered by its own
    # real-owner tests. This host test preserves the exact acceptance boundary.
    monkeypatch.setattr(voice_package_maintenance, 'is_confirmed_deactivation',
                        lambda receipt, package: (receipt is actual or receipt is foreign) and package == PACKAGE)
    with service.authorization(row['id'], 'deactivate',
            expected_sha256=pending['document_sha256'], package=PACKAGE, writing=True) as grant:
        with pytest.raises(references.ReferenceAuthorizationError):
            grant.complete_revocation(package=PACKAGE,
                receipt=object() if invalid_kind == 'unissued' else foreign)
        completed = grant.complete_revocation(package=PACKAGE, receipt=actual)
    assert completed['status'] == 'REVOKED'
    assert completed['revocation']['completed_utc'] == '2026-11-28T12:00:00Z'
    with pytest.raises(references.ReferenceAuthorizationError, match='cannot be revived'):
        service.renew_consent(row['id'], expected_sha256=completed['document_sha256'], consent=consent())


def test_unbound_reference_can_revoke_and_delete_only_its_owned_copy_and_statement(service, tmp_path):
    source = pcm(tmp_path / 'personal-original.wav')
    original = source.read_bytes()
    row = service.prepare_import(source, name='Private reference', consent=consent(),
                                 threshold_dbfs=-40, minimum_seconds=.002)
    with pytest.raises(references.ReferenceAuthorizationError, match='Complete runtime revocation'):
        service.delete_reference(row['id'], expected_sha256=row['document_sha256'])
    revoked = service.request_revocation(row['id'], expected_sha256=row['document_sha256'],
                                         reason='Remove the prepared local reference.')
    assert revoked['status'] == 'REVOKED'
    deleted = service.delete_reference(row['id'], expected_sha256=revoked['document_sha256'])
    assert deleted['status'] == 'DELETED' and deleted['path'] is None
    assert deleted['name'] == 'Deleted reference'
    assert deleted['consent'] is deleted['origin'] is deleted['inspection'] is None
    assert not Path(row['path']).exists()
    assert source.read_bytes() == original
    raw = (service.directory / row['id'] / 'review.json').read_text('utf-8')
    assert 'Consenting reference speaker' not in raw
    assert 'Private reference' not in raw
    assert 'personal-original.wav' not in raw
    assert service.get(row['id'], verify_audio=False) == deleted


def test_failed_pcm_deletion_retains_pending_state_and_retries_without_reviving_consent(service, tmp_path, monkeypatch):
    row = prepared(service, tmp_path)
    row = service.request_revocation(row['id'], expected_sha256=row['document_sha256'], reason='Delete')
    original = Path.unlink
    failures = []
    def denied(path, *args, **kwargs):
        if path.name == 'reference.wav' and not failures:
            failures.append(str(path))
            raise PermissionError('fixture refuses the selected owned deletion')
        return original(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'unlink', denied)
    with pytest.raises(references.VoiceReferenceCommittedError) as raised:
        service.delete_reference(row['id'], expected_sha256=row['document_sha256'])
    assert raised.value.result['status'] == 'DELETION_PENDING'
    pending = service.get(row['id'])
    assert pending['status'] == 'DELETION_PENDING' and pending['consent'] is None
    assert (service.directory / row['id'] / 'reference.wav').exists()
    deleted = service.delete_reference(row['id'], expected_sha256=pending['document_sha256'])
    assert deleted['status'] == 'DELETED'
    assert not (service.directory / row['id'] / 'reference.wav').exists()


@pytest.mark.parametrize('operation', ['prepare', 'renew', 'revoke', 'delete'])
def test_outer_lock_release_failure_preserves_the_last_durable_reference_result(service, tmp_path, monkeypatch, operation):
    row = None if operation == 'prepare' else prepared(service, tmp_path)
    if operation == 'delete':
        row = service.request_revocation(row['id'], expected_sha256=row['document_sha256'], reason='Delete')
    original = service._lock
    @contextmanager
    def failure(*args, **kwargs):
        with original(*args, **kwargs):
            yield
        raise OSError('actual namespace release boundary fixture')
    monkeypatch.setattr(service, '_lock', failure)
    with pytest.raises(references.VoiceReferenceCommittedError) as raised:
        if operation == 'prepare':
            prepared(service, tmp_path)
        elif operation == 'renew':
            service.renew_consent(row['id'], expected_sha256=row['document_sha256'],
                                  consent=consent(expires_utc=None))
        elif operation == 'revoke':
            service.request_revocation(row['id'], expected_sha256=row['document_sha256'], reason='Withdraw')
        else:
            service.delete_reference(row['id'], expected_sha256=row['document_sha256'])
    monkeypatch.setattr(service, '_lock', original)
    observed = service.get(raised.value.result['id'])
    assert observed['document_sha256'] == raised.value.result['document_sha256']
    assert observed['status'] == raised.value.result['status']


@pytest.mark.parametrize('failure', ['body', 'release'])
def test_binding_context_preserves_the_committed_document_if_later_owner_or_release_fails(
        service, tmp_path, monkeypatch, failure):
    row = prepared(service, tmp_path)
    original = service._lock
    if failure == 'release':
        @contextmanager
        def refused_release(*args, **kwargs):
            with original(*args, **kwargs):
                yield
            raise OSError('namespace release after the actual binding')
        monkeypatch.setattr(service, '_lock', refused_release)
    with pytest.raises(references.VoiceReferenceCommittedError) as raised:
        with service.authorization(row['id'], 'bind', expected_sha256=row['document_sha256'],
                                   package=PACKAGE, writing=True) as grant:
            committed = grant.bind_package(package=PACKAGE, profile_id='c' * 32,
                runtime_manifest_sha256='d' * 64, runtime_root_sha256=ROOT_SHA)
            if failure == 'body':
                raise RuntimeError('later package operation needs explicit recovery')
    monkeypatch.setattr(service, '_lock', original)
    assert raised.value.result == committed
    assert service.get(row['id'])['document_sha256'] == committed['document_sha256']
    assert service.get(row['id'])['package_binding']['package'] == PACKAGE


def test_post_publication_verification_failure_preserves_the_saved_consent_receipt(service, tmp_path, monkeypatch):
    row = prepared(service, tmp_path)
    original_write, original_load = references.atomic_json, service._load
    written = []
    def write(path, value, **kwargs):
        result = original_write(path, value, **kwargs)
        written.append(True)
        return result
    def unreadable(identity):
        if written:
            raise PermissionError('post-commit verification cannot reopen')
        return original_load(identity)
    monkeypatch.setattr(references, 'atomic_json', write)
    monkeypatch.setattr(service, '_load', unreadable)
    with pytest.raises(references.VoiceReferenceCommittedError) as raised:
        service.renew_consent(row['id'], expected_sha256=row['document_sha256'],
                              consent=consent(expires_utc=None))
    monkeypatch.setattr(service, '_load', original_load)
    assert service.get(row['id'])['document_sha256'] == raised.value.result['document_sha256']


def test_a_held_consent_refuses_concurrent_revocation_until_its_existing_use_finishes(service, tmp_path):
    row = prepared(service, tmp_path)
    with service.authorization(row['id'], 'preview', expected_sha256=row['document_sha256'],
                               package=None) as grant:
        with pytest.raises(RuntimeError, match='already being changed'):
            service.request_revocation(row['id'], expected_sha256=row['document_sha256'], reason='Withdraw')
        assert grant.record['state'] == 'active'
    revoked = service.request_revocation(row['id'], expected_sha256=row['document_sha256'], reason='Withdraw')
    assert revoked['status'] == 'REVOKED'


def test_grouped_read_authorizations_share_one_lock_but_validate_each_exact_snapshot(service, tmp_path):
    first = bind(service, prepared(service, tmp_path))
    second_package = {**PACKAGE, 'id': 'second-speaker'}
    second = bind(service, prepared(service, tmp_path), second_package)
    requests = [{'reference_id': first['id'], 'action': 'synthesize',
                 'expected_sha256': first['document_sha256'], 'package': PACKAGE},
                {'reference_id': second['id'], 'action': 'synthesize',
                 'expected_sha256': second['document_sha256'], 'package': second_package}]
    with references.authorize_reference_group(service.root, requests,
            expected_root_identity=service.root_identity) as group:
        assert len(group['authorizations']) == 2 and group['denied'] == ()
        for grant in group['authorizations']:
            assert grant.assert_active(grant.action, grant.package)
    requests[1]['expected_sha256'] = '0' * 64
    with references.authorize_reference_group(service.root, requests) as group:
        assert [grant.reference_id for grant in group['authorizations']] == [first['id']]
        assert [row['reference_id'] for row in group['denied']] == [second['id']]


@pytest.mark.parametrize('fault', ['json', 'pcm', 'cancel'])
def test_group_does_not_hide_corrupt_pcm_metadata_or_cancellation_as_a_denied_voice(service, tmp_path, fault):
    row = bind(service, prepared(service, tmp_path))
    if fault == 'json':
        (service.directory / row['id'] / 'review.json').write_bytes(b'{broken')
    elif fault == 'pcm':
        Path(row['path']).unlink()
    requests = [{'reference_id': row['id'], 'action': 'synthesize',
                 'expected_sha256': row['document_sha256'], 'package': PACKAGE}]
    with pytest.raises((ValueError, InterruptedError)):
        with references.authorize_reference_group(service.root, requests,
                                                  cancelled=lambda: fault == 'cancel'):
            pytest.fail('Malformed or cancelled state was silently filtered.')


@pytest.mark.parametrize('target', ['pcm', 'metadata'])
def test_hardlinked_retained_reference_data_is_refused(service, tmp_path, target):
    row = prepared(service, tmp_path)
    path = Path(row['path']) if target == 'pcm' else service.directory / row['id'] / 'review.json'
    os.link(path, tmp_path / ('alias-' + target))
    with pytest.raises(ValueError, match='hard-link'):
        service.get(row['id'])


@pytest.mark.parametrize('budget', ['count', 'bytes'])
def test_preparation_checks_existing_typed_inventory_before_another_copy(service, tmp_path, monkeypatch, budget):
    row = prepared(service, tmp_path)
    if budget == 'count':
        monkeypatch.setattr(references, 'MAX_REFERENCES', 1)
    else:
        monkeypatch.setattr(references, 'MAX_TOTAL_REFERENCE_BYTES', row['audio']['size_bytes'])
    with pytest.raises(ValueError, match='budget'):
        prepared(service, tmp_path)
    assert len(service.list()) == 1
    assert not tuple(service.directory.glob('.pending-*'))


def test_namespace_enumeration_stops_at_the_finite_limit_before_sorting(service, tmp_path, monkeypatch):
    prepared(service, tmp_path)
    original = references.os.scandir
    consumed = []
    class Entries:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def __iter__(self):
            for number in range(10000):
                consumed.append(number)
                if number > references.MAX_REFERENCES + 1:
                    pytest.fail('Unbounded namespace traversal')
                yield SimpleNamespace(name=f'{number:032x}')
    def scan(path):
        return Entries() if Path(path) == service.directory else original(path)
    monkeypatch.setattr(references.os, 'scandir', scan)
    with pytest.raises(ValueError, match='count'):
        service.list()
    assert len(consumed) == references.MAX_REFERENCES + 2


def test_reference_child_enumeration_refuses_the_third_entry_without_full_materialization(service, tmp_path, monkeypatch):
    row = prepared(service, tmp_path)
    original = references.os.scandir
    consumed = []
    directory = service.directory / row['id']
    class Entries:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def __iter__(self):
            for name in ('review.json', 'reference.wav', 'unexpected', 'must-not-read'):
                consumed.append(name)
                if name == 'must-not-read':
                    pytest.fail('Unbounded child traversal')
                yield SimpleNamespace(name=name)
    monkeypatch.setattr(references.os, 'scandir',
                        lambda path: Entries() if Path(path) == directory else original(path))
    with pytest.raises(ValueError, match='Unexpected'):
        service.list()
    assert consumed == ['review.json', 'reference.wav', 'unexpected']


def test_foreign_root_identity_and_unissued_authorization_are_refused(service, tmp_path):
    row = prepared(service, tmp_path)
    with pytest.raises(ValueError, match='identity changed'):
        references.VoiceReferenceService(service.root,
            expected_root_identity=(service.root_identity[0], service.root_identity[1] + 1))
    with pytest.raises(TypeError, match='current voice reference service'):
        references.ReferenceAuthorization(service, row['id'], 'preview',
            expected_sha256=row['document_sha256'], package=None, writing=False,
            cancelled=lambda: False)


def test_failed_authorization_entry_cannot_be_reused_as_an_active_token(service, tmp_path):
    row = prepared(service, tmp_path)
    grant = service.authorization(row['id'], 'preview', expected_sha256='0' * 64, package=None)
    with pytest.raises(references.ReferenceAuthorizationError):
        grant.__enter__()
    with pytest.raises(RuntimeError, match='not active'):
        grant.verify_current()
    with pytest.raises(RuntimeError, match='cannot be reused'):
        grant.__enter__()


@pytest.mark.parametrize('state,available,expected', [
    ('completed', True, 'COMPLETED'), ('error', True, 'ERROR'),
    ('unavailable', True, 'UNAVAILABLE'), ('stopped', False, 'UNAVAILABLE'),
])
def test_explicit_preview_uses_the_current_player_and_closes_before_releasing_owned_pcm(
        service, tmp_path, monkeypatch, state, available, expected):
    from carr_library.audio import player as player_module
    row = prepared(service, tmp_path)
    events = []
    class Player:
        def __init__(self, *, progress_hub=None):
            self.available = available
            events.append('created')
        def play(self, path):
            assert Path(path) != Path(row['path'])
            assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == row['audio']['sha256']
            with pytest.raises(RuntimeError):
                service.request_revocation(row['id'], expected_sha256=row['document_sha256'], reason='busy')
            events.append('played')
        def status(self):
            return PlaybackStatus(state=state, total_frames=row['audio']['frames'],
                                  sample_rate=16000, channels=1)
        def close(self):
            assert tuple(service.directory.glob('.pending-preview-*'))
            events.append('closed')
    monkeypatch.setattr(player_module, 'WavePlayer', Player)
    result = service.preview(row['id'], expected_sha256=row['document_sha256'],
                             on_status=lambda message: (_ for _ in ()).throw(RuntimeError('observer')))
    assert result['status'] == expected
    assert result['cleanup'] == 'CONFIRMED'
    assert result['audio_sha256'] == row['audio']['sha256']
    assert events == (['created', 'played', 'closed'] if available else ['created', 'closed'])
    assert not tuple(service.directory.glob('.pending-preview-*'))
    assert service.get(row['id'])['document_sha256'] == row['document_sha256']


def test_preview_cancel_is_observed_and_closes_the_same_player(service, tmp_path, monkeypatch):
    from carr_library.audio import player as player_module
    row = prepared(service, tmp_path)
    started, closed = [], []
    class Player:
        available = True
        def __init__(self, **kwargs):
            pass
        def play(self, path):
            started.append(str(path))
        def status(self):
            return PlaybackStatus(state='playing')
        def close(self):
            closed.append(True)
    monkeypatch.setattr(player_module, 'WavePlayer', Player)
    result = service.preview(row['id'], expected_sha256=row['document_sha256'],
                             cancelled=lambda: bool(started))
    assert result['status'] == 'CANCELLED'
    assert len(started) == len(closed) == 1
    assert not tuple(service.directory.glob('.pending-preview-*'))


def test_preview_refuses_changed_private_copy_before_any_player_can_start(service, tmp_path, monkeypatch):
    from carr_library.audio import player as player_module
    row = prepared(service, tmp_path)
    original = references.publish_new
    def changed(source, destination, **kwargs):
        result = original(source, destination, **kwargs)
        Path(destination).write_bytes(Path(destination).read_bytes()[:-2] + b'\x01\x00')
        return result
    monkeypatch.setattr(references, 'publish_new', changed)
    monkeypatch.setattr(player_module, 'WavePlayer', lambda **kwargs: pytest.fail('changed PCM must not play'))
    with pytest.raises(ValueError, match='private preview differs'):
        service.preview(row['id'], expected_sha256=row['document_sha256'])
    assert not tuple(service.directory.glob('.pending-preview-*'))
    assert service.get(row['id'])['audio']['sha256'] == row['audio']['sha256']


def test_preview_pending_cleanup_retains_the_exact_input_and_consent_lock_until_owner_settles(service, tmp_path, monkeypatch):
    from carr_library.audio import player as player_module
    row = prepared(service, tmp_path)
    release, callbacks_finished = threading.Event(), threading.Event()
    owners, attempts = [], []
    class Player:
        available = True
        def __init__(self, **kwargs):
            self.native = SimpleNamespace(monitor_quiescent=False)
            owners.append(self)
        def play(self, path):
            self.path = Path(path)
        def status(self):
            return PlaybackStatus(state='completed')
        def close(self):
            attempts.append(self)
            if not release.is_set():
                raise RuntimeError('actual selected player still owns the device')
            self.native.monitor_quiescent = True
    monkeypatch.setattr(player_module, 'WavePlayer', Player)
    pending = None
    try:
        with pytest.raises(AudioCleanupPending) as raised:
            service.preview(row['id'], expected_sha256=row['document_sha256'])
        pending = raised.value
        pending.cleanup_owner.add_quiescent_callback(callbacks_finished.set)
        assert not pending.cleanup_owner.quiescent
        assert owners[0].path.exists()
        with pytest.raises(RuntimeError, match='already being changed'):
            service.request_revocation(row['id'], expected_sha256=row['document_sha256'], reason='still playing')
    finally:
        release.set()
        if pending is not None:
            pending.cleanup_owner.close()
            assert callbacks_finished.wait(3)
            assert pending.cleanup_owner.quiescent
    assert attempts and all(owner is owners[0] for owner in attempts)
    assert not tuple(service.directory.glob('.pending-preview-*'))
    assert service.request_revocation(row['id'], expected_sha256=row['document_sha256'], reason='after cleanup')['status'] == 'REVOKED'


@pytest.mark.parametrize('signal_type', [KeyboardInterrupt, SystemExit])
def test_authorization_teardown_preserves_the_original_signal_and_committed_binding(
        service, tmp_path, monkeypatch, signal_type):
    row = prepared(service, tmp_path)
    original = service._lock
    signal = signal_type('actual held authorization release fixture')
    @contextmanager
    def interrupted_release(*args, **kwargs):
        with original(*args, **kwargs):
            yield
        raise signal
    monkeypatch.setattr(service, '_lock', interrupted_release)
    with pytest.raises(signal_type) as raised:
        with service.authorization(row['id'], 'bind', expected_sha256=row['document_sha256'],
                                   package=PACKAGE, writing=True) as grant:
            committed = grant.bind_package(package=PACKAGE, profile_id='c' * 32,
                runtime_manifest_sha256='d' * 64, runtime_root_sha256=ROOT_SHA)
    assert raised.value is signal
    assert raised.value.committed_result == committed
    monkeypatch.setattr(service, '_lock', original)
    assert service.get(row['id'])['document_sha256'] == committed['document_sha256']
    with pytest.raises(RuntimeError, match='not active'):
        grant.verify_current()
    with service.authorization(row['id'], 'synthesize',
            expected_sha256=committed['document_sha256'], package=PACKAGE) as fresh:
        assert fresh.assert_active('synthesize', PACKAGE)
