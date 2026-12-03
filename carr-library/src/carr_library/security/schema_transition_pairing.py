"""Pair authenticated B program bytes with the retained genuine-V5 data copy.

The immutable record is a cross-process binding, not a publisher signature.
Only the later coordinator may act on it while retaining both real owners.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re

from .. import managed_installation as protocol
from ..ingest.writer_guard import exclusive_writer
from ..library_backup import verify_backup
from ._files import TrustError, directory, read_bytes
from .managed_installation import WindowsManagedSetupAdapter, setup_receipt
from .schema_transition import _database_identity
from .schema_transition_data import PreparedTransitionData, _publish_record, _review_binding
from .schema_transition_package import require_verified_transition_package
from .schema_transition_records import _inputs, _separate
from .schema_transition_snapshot import backup_profile_manifest
from .updates import _cancel


@dataclass(frozen=True)
class PairedTransition:
    """Retained record identity; deliberately not executable update authority."""
    path: Path
    sha256: str


def create_pairing(admitted, prepared, program_root, update_work, *,
                   proof_sha256, wrapper_sha256, adapter,
                   installation_owner, writer_owner, cancelled=lambda: False):
    _cancel(cancelled)
    require_verified_transition_package(admitted)
    if (type(prepared) is not PreparedTransitionData
            or not isinstance(adapter, WindowsManagedSetupAdapter)
            or installation_owner is None or writer_owner is None):
        raise TrustError('Pairing requires the actual prepared data and both retained owners.')
    program, work = directory(program_root), directory(update_work)
    live, data_work = directory(prepared.live_root), directory(prepared.work_root)
    _separate(program, work, live, data_work)
    token = data_work.name.removeprefix('.resonance-schema-')
    if (not re.fullmatch('[0-9a-f]{32}', token)
            or data_work != live.parent / ('.resonance-schema-' + token)):
        raise TrustError('Pairing requires the exact prepared data sibling.')
    previous = directory(program.parent / ('.resonance-previous-' + token))
    stage = directory(work / ('stage-' + token))
    expected = _review_binding(admitted.review, live)
    if (prepared.backup_root != data_work / 'backup-v5'
            or prepared.staged_root != data_work / 'staged-data'):
        raise TrustError('Prepared transition paths changed.')
    with adapter.maintenance.installation_lease(program, exclusive=True, owner=installation_owner), \
            exclusive_writer(live, owner=writer_owner):
        if _database_identity(live, capacity_profile=admitted.review.capacity_profile) != admitted.review.library.file_identity:
            raise TrustError('The live catalog changed before program/data pairing.')
        original = adapter.verify_current(program)
        bridge = adapter.maintenance.bundle(program / 'app', original['bundle_sha256'],
                                             allow_installed=True)
        if bridge['source_commit'] != admitted.review.bridge_source_commit:
            raise TrustError('The installed A is not the exact signed schema5 bridge source.')
        receipt = setup_receipt(stage, admitted.package.release)
        raw_receipt = read_bytes(stage / 'setup-build.json', 128 * 1024)
        proof = protocol.decode_proof(
            read_bytes(previous / protocol.PROOF_FILE, protocol.MAX_PROOF), proof_sha256)
        protocol.require_binding(proof, program, receipt['bundle_manifest_sha256'],
                                 receipt['setup_sha256'])
        if (proof['transaction'] != token
                or proof['old'] != {key: original[key] for key in
                                    ('bundle_sha256', 'setup_sha256', 'owner_sha256')}):
            raise TrustError('Program capture and data preparation belong to different transactions.')
        adapter._read_wrapper(program, previous / 'wrapper', wrapper_sha256)
        def check():
            _cancel(cancelled)
            writer_owner.check(live)
            installation_owner.check(program, True)

        selected_manifest = backup_profile_manifest(prepared.backup_root,
            prepared.backup_manifest_sha256, check,
            capacity_profile=admitted.review.capacity_profile)
        manifest = verify_backup(prepared.backup_root, prepared.backup_manifest_sha256,
                                 cancelled=cancelled)
        if manifest != selected_manifest:
            raise TrustError('The paired backup changed after selected-profile admission.')
        if manifest['schema_version'] != 5 or manifest['schema_fingerprint'] != expected['source_fingerprint']:
            raise TrustError('Pairing requires the verified pre-B canonical V5 backup.')
        check()
        value = dict(schema=1, kind='carr-managed-schema-pairing', phase='PREPARED_V5_ONLY',
            transaction=token, program_root=str(program), update_work=str(work), live_root=str(live),
            prepared=dict(file='prepared.json', sha256=prepared.preparation_manifest_sha256),
            program_proof=dict(file=protocol.PROOF_FILE, sha256=proof_sha256),
            wrapper_sha256=wrapper_sha256,
            setup_receipt=dict(file='setup-build.json', sha256=sha256(raw_receipt).hexdigest()),
            binding=expected)
        digest = _publish_record(data_work, 'pairing.json', value)
        path = data_work / 'pairing.json'
        loaded = _inputs(program, path, digest)
        if (loaded['pairing'] != value
                or loaded['prepared']['backup']['manifest_sha256'] != prepared.backup_manifest_sha256
                or loaded['intent']['source_database']['sha256'] != admitted.review.library.database_sha256
                or loaded['intent']['source_database']['bytes'] != admitted.review.library.database_bytes
                or loaded['intent']['source_database']['identity'] != list(admitted.review.library.file_identity)):
            raise TrustError('The completed pairing differs from the retained preparation.')
        check()
        return PairedTransition(path, digest)
