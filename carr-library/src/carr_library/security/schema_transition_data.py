"""Prepare genuine V5 recovery bytes and a separate V5 data root for B health.

This is a reversible preparation step, not publisher admission, a live schema
migration, program activation or a rollback coordinator. B must later open only
the separate staged root using its ordinary writer guard. The live-root writer
owner remains in the caller throughout; no token crosses a process boundary.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile, TemporaryDirectory

from ..application import LibraryApp
from ..backup_capacity import capacity
from ..ingest.writer_guard import exclusive_writer
from ..library_backup import create_backup, restore_backup, verify_backup
from ..storage import revisions
from ..storage.schema_identity import expected_schema_fingerprint
from ._files import TrustError, directory, json_bytes, sync_directory
from .schema_transition import (
    ApplicationTargetReview, DESTINATION_FINGERPRINT, LibrarySchemaObservation,
    MIGRATION, SOURCE_FINGERPRINT, SchemaTransitionReview, _notes, _observe_library)
from .schema_transition_snapshot import backup_profile_manifest
from .updates import _cancel, relative_path


@dataclass(frozen=True)
class PreparedTransitionData:
    """Bound preparation bytes only; no authority to publish or replace data."""
    work_root: Path
    live_root: Path
    backup_root: Path
    backup_manifest_sha256: str
    staged_root: Path
    preparation_manifest_sha256: str


def _review_binding(review, root):
    if (type(review) is not SchemaTransitionReview
            or type(review.application) is not ApplicationTargetReview
            or type(review.library) is not LibrarySchemaObservation
            or review.migration != MIGRATION
            or type(review.source_schema) is not int or review.source_schema != 5
            or type(review.destination_schema) is not int or review.destination_schema != 6
            or review.source_fingerprint != SOURCE_FINGERPRINT
            or review.destination_fingerprint != DESTINATION_FINGERPRINT
            or review.library.root != root or type(review.library.schema) is not int
            or review.library.schema != 5
            or review.library.fingerprint != SOURCE_FINGERPRINT):
        raise TrustError('A matching fixed schema5-to6 review is required for preparation.')
    relative_path(review.plan_target)
    if (type(review.plan_sha256) is not str or not re.fullmatch('[0-9a-f]{64}', review.plan_sha256)
            or type(review.bridge_source_commit) is not str
            or not re.fullmatch('[0-9a-f]{40}', review.bridge_source_commit)
            or type(review.bridge_build) is not int or review.bridge_build <= 0):
        raise TrustError('The transition review has an invalid build or plan binding.')
    application = review.application
    relative_path(application.target)
    if (type(application.data_schema) is not int or application.data_schema != 6
            or type(application.build) is not int or application.build <= review.bridge_build
            or type(application.length) is not int or not 0 < application.length <= 16 * 1024**3
            or type(application.sha256) is not str or not re.fullmatch('[0-9a-f]{64}', application.sha256)
            or type(application.source_commit) is not str
            or not re.fullmatch('[0-9a-f]{40}', application.source_commit)
            or type(application.version) is not str
            or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9.+_-]{0,63}', application.version)
            or any(type(value) is not str or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9._-]{0,127}', value)
                   for value in (review.product, review.channel))):
        raise TrustError('The reviewed application binding is invalid.')
    _notes(application.notes)
    capacity(review.capacity_profile)
    return dict(plan_target=review.plan_target, plan_sha256=review.plan_sha256,
        product=review.product, channel=review.channel, migration=review.migration,
        bridge_source_commit=review.bridge_source_commit, bridge_build=review.bridge_build,
        source_schema=5, source_fingerprint=SOURCE_FINGERPRINT,
        destination_schema=6, destination_fingerprint=DESTINATION_FINGERPRINT,
        application=asdict(review.application), capacity_profile=review.capacity_profile)


def _record_failure(primary, stage, error):
    if primary is None:
        return error
    if error is not primary:
        primary.add_note(f'Additionally, {stage} failed: {type(error).__name__}: {error}')
    return primary


def _publish_record(root, name, value):
    """Publish a new record; every write, cleanup and durability failure fails.

    A visible record left by a failed attempt is retained recovery input, never
    a completed preparation receipt. Preserve the first exception and append
    cleanup failures as notes instead of replacing its cause.
    """
    raw = json_bytes(value)
    if len(raw) > 16 * 1024:
        raise TrustError('Transition preparation record exceeds its byte budget.')
    target = root / name
    stream = temporary = None
    primary = None
    try:
        stream = NamedTemporaryFile(prefix='.record-', dir=root, delete=False)
        temporary = Path(stream.name)
        if stream.write(raw) != len(raw):
            raise OSError('Incomplete transition record write.')
        stream.flush()
        os.fsync(stream.fileno())
    except BaseException as error:
        primary = error
    if stream is not None:
        try:
            # Close before linking or unlinking, including on Windows.
            stream.close()
        except BaseException as error:
            primary = _record_failure(primary, 'closing the record stream', error)
    if primary is None:
        try:
            # Atomic no-replace publication; never overwrite an existing record.
            os.link(temporary, target)
        except BaseException as error:
            primary = error
    if temporary is not None:
        try:
            temporary.unlink(missing_ok=True)
        except BaseException as error:
            primary = _record_failure(primary, 'removing the record temporary', error)
        try:
            # Attempt directory durability even after unlink/link failure: a
            # completed link or retained temporary may already be visible.
            sync_directory(root)
        except BaseException as error:
            primary = _record_failure(primary, 'syncing the record directory', error)
    if primary is not None:
        raise primary
    return sha256(raw).hexdigest()


def prepare_transition_data(app, review, work_root, *, writer_owner, cancelled=lambda: False):
    """Retain a checked pre-B backup and restore a new, isolated V5 health root.

    The caller provides a fresh same-parent .resonance-schema-<32 hex> work path,
    so a later journal can bind it before preparation. Failed preparation keeps
    only these newly owned artifacts for reviewed cleanup; it does not replace
    live research payloads or the data directory. Existing guards may establish
    their empty mutex files. Missing prepared.json means incomplete.
    """
    _cancel(cancelled)
    if (type(app) is not LibraryApp or type(revisions.CURRENT_SCHEMA_VERSION) is not int
            or revisions.CURRENT_SCHEMA_VERSION != 5
            or set(revisions.SCHEMAS) != {1, 2, 3, 4, 5}
            or expected_schema_fingerprint(5) != SOURCE_FINGERPRINT):
        raise TrustError('Data preparation requires the genuine canonical schema5 application.')
    if writer_owner is None:
        raise TrustError('Retain the actual live-root writer owner through preparation.')
    root = directory(app.root)
    if app.database != root / 'library.sqlite' or app.assets_dir != root / 'originals':
        raise TrustError('The selected application data paths changed.')
    binding = _review_binding(review, root)
    work = Path(work_root).absolute()
    parent = directory(work.parent)
    if parent != root.parent or not re.fullmatch(r'\.resonance-schema-[0-9a-f]{32}', work.name):
        raise TrustError('Use a fresh owned transition work directory beside the live library.')
    if os.path.lexists(work):
        raise FileExistsError(work)
    with exclusive_writer(root, owner=writer_owner):
        # Observing an independent byte copy never constructs B or invokes its
        # backup API. The original must still equal the explicit prior review.
        with TemporaryDirectory(prefix='.transition-observation-', dir=parent) as temporary:
            observed = _observe_library(root, Path(temporary) / 'source.sqlite', cancelled,
                                        capacity_profile=review.capacity_profile)
        if observed != review.library:
            raise TrustError('The live library changed after transition review.')
        _cancel(cancelled)
        work.mkdir(mode=0o700)
        if work.stat().st_dev != root.stat().st_dev:
            raise TrustError('Transition data staging must share the live data filesystem.')
        intent = dict(schema=1, kind='carr-schema-transition-data-intent',
            transaction=work.name.removeprefix('.resonance-schema-'),
            live_root=str(root), binding=binding,
            source_database=dict(bytes=observed.database_bytes,
                                 sha256=observed.database_sha256,
                                 identity=list(observed.file_identity)))
        intent_digest = _publish_record(work, 'intent.json', intent)
        _cancel(cancelled)
        backup = work / 'backup-v5'
        digest = create_backup(app, backup, writer_owner=writer_owner, cancelled=cancelled,
                               capacity_profile=review.capacity_profile)
        writer_owner.check(root)
        _cancel(cancelled)
        selected_manifest = backup_profile_manifest(backup, digest, lambda: _cancel(cancelled),
                                                    capacity_profile=review.capacity_profile)
        if verify_backup(backup, digest, cancelled=cancelled) != selected_manifest:
            raise TrustError('The complete backup changed after its selected-profile admission.')
        staged = restore_backup(backup, work / 'staged-data', digest, cancelled=cancelled)
        _cancel(cancelled)
        # The restored copy is still V5. Only a later authenticated B health
        # process may migrate this separate root using its normal writer guard.
        with TemporaryDirectory(prefix='.transition-observation-', dir=work) as temporary:
            base = Path(temporary)
            current = _observe_library(root, base / 'live.sqlite', cancelled,
                                       capacity_profile=review.capacity_profile)
            staged_observation = _observe_library(staged, base / 'staged.sqlite', cancelled,
                                                  capacity_profile=review.capacity_profile)
        if current != observed:
            raise TrustError('The live library changed during transition data preparation.')
        writer_owner.check(root)
        record = dict(schema=1, kind='carr-prepared-schema-transition-data',
            status='PREPARED_V5_ONLY', transaction=intent['transaction'],
            intent_sha256=intent_digest, live_root=str(root),
            backup=dict(directory='backup-v5', manifest_sha256=digest),
            staged=dict(directory='staged-data', schema=5, fingerprint=SOURCE_FINGERPRINT,
                        database_sha256=staged_observation.database_sha256,
                        database_bytes=staged_observation.database_bytes))
        _cancel(cancelled)
        prepared_digest = _publish_record(work, 'prepared.json', record)
        return PreparedTransitionData(work, root, backup, digest, staged, prepared_digest)
