"""Explicitly reviewed union of two verified backups into a new library.

No live catalog is opened writable. Immutable identities never move. Editable
conflicts require a first/second decision, with losing versions authenticated in
inert history. The existing complete-backup and restore producers validate and
publish the assembled graph; their authority exclusions remain in force.
"""
from contextlib import closing, contextmanager
from hashlib import sha256
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from . import backup_merge_catalog as catalog
from . import backup_merge_pending as pending
from . import library_backup as backup
from . import pending_backup
from .application import LibraryApp
from .audio.jobs import _close_stage_resource, file_identity, sha256_file
from .audio.media_conversion import _cancellation_queries
from .backup_capacity import capacity
from .backup_files import local_path, optional_present, regular
from .backup_merge_history import canonical, check_stop, copy_checked, write_history
from .ingest.bundle import _unique_object
from .storage.revisions import Storage, CURRENT_SCHEMA_VERSION

_HEX = re.compile(r'[0-9a-f]{64}\Z')


def _arguments(first, first_sha256, second, second_sha256, destination, capacity_profile):
    capacity(capacity_profile)
    if any(not isinstance(value, str) or not _HEX.fullmatch(value)
           for value in (first_sha256, second_sha256)):
        raise ValueError('Two independently retained complete-backup SHA256 values are required.')
    inputs = tuple(local_path(path, exists=True) for path in (first, second))
    for path in inputs:
        regular(path, directory=True)
    target = backup._destination(destination, inputs[0])
    backup._destination(target, inputs[1])
    return inputs, target


@contextmanager
def _prepared(inputs, hashes, destination, capacity_profile, cancelled, content_cancelled, *, completion=None):
    def cleanup(value):
        try:
            value.cleanup()
        except OSError as error:
            # A committed complete library must never be reported as an
            # uncommitted failure merely because its private staging remains.
            if completion is not None and completion.get('receipt') is not None:
                completion['receipt'].update(staging_cleanup_pending=True,
                    retained_temporary_directory=value.name)
            else:
                error.add_note('Retained merge staging directory: ' + value.name)
                raise
    with _close_stage_resource(TemporaryDirectory(prefix='.carr-merge-', dir=destination.parent),
            label='Backup merge private staging directory', close=cleanup) as temporary:
        stage = Path(temporary.name)
        merged = stage / 'merged'
        roots, manifests = [], []
        for index, (source, checksum) in enumerate(zip(inputs, hashes)):
            check_stop(cancelled)
            root = stage / ('first' if index == 0 else 'second')
            backup.restore_backup(source, root, checksum, cancelled=cancelled,
                                  content_cancelled=content_cancelled,
                                  _pending_destination=merged)
            manifest = backup._read_manifest(source, checksum, cancelled=cancelled)
            if manifest.get('capacity_profile') is not None and capacity_profile is None:
                raise ValueError('Choose the named large-source-v1 capacity for these backups.')
            # Only these private verified copies use the canonical upgrade path.
            with closing(Storage(root / 'library.sqlite', schema_version=CURRENT_SCHEMA_VERSION)) as storage:
                storage.db.set_progress_handler(lambda: int(bool(cancelled())), 10000)
                try:
                    storage.check()
                finally:
                    storage.db.set_progress_handler(None, 0)
            roots.append(root)
            manifests.append(manifest)
        yield stage, merged, roots, manifests


def component_owner(name):
    """Closed ownership map for every current canonical backup producer.

    Coupled documents are chosen together. The complete-backup validators still
    prove cross-producer references against the exact assembled catalog.
    """
    parts = name.split('/')
    if parts[0] in ('audio-projects', 'transcription-jobs', 'remote-transcription-jobs') and len(parts) >= 3:
        return '/'.join(parts[:2])
    if parts[0] == 'media-conversion-jobs':
        return '/'.join(parts[:2])
    if parts[0] == 'narration-projects':
        return parts[0] + '/' + parts[1].split('.')[0]
    if parts[0] == 'narration-imports' or parts[:2] == ['state', 'speech']:
        # A saved speech session and its exact imported source are inseparable.
        return 'narration-imports-and-speech-sessions'
    if parts[:2] == ['state', 'assistant']:
        if len(parts) == 4 and parts[2] == 'templates':
            return name
        return '/'.join(parts[:2]) + '/' + parts[2].split('.')[0]
    if parts[:2] == ['state', 'translation']:
        return '/'.join(parts[:2]) + '/' + parts[2].split('.')[0]
    if backup._recording_path(name):
        # A completed WAV and its receipt are one choice; unfinished captures
        # retain their whole canonical staging-directory owner.
        identity = parts[3].rsplit('.', 1)[0] if len(parts) == 4 else parts[3]
        return '/'.join((*parts[:3], identity))
    if parts[:3] in (['state', 'studio', 'voice-profiles'], ['state', 'audio', 'books']):
        return '/'.join(parts[:3])
    if parts[:2] in (['state', 'historical-backups'], ['state', 'merge-history'],
                     ['state', 'legacy-transcription']):
        return '/'.join(parts[:3])
    if parts[:2] == ['state', 'transcription-imports']:
        return '/'.join(parts[:2])
    if parts[:2] == ['state', 'provider-jobs']:
        from .provider_job_backup import is_state_path
        if is_state_path(name):
            # The singleton history index binds plans and both result forms.
            # A user must choose this complete graph, never individual files.
            return 'state/provider-jobs'
    if parts[:2] == ['state', 'operations'] or backup._reader_path(name):
        return name
    if parts[0] == 'import-requests':
        return 'import-request/' + parts[-1].split('.')[0]
    if parts[0] == 'import-batches':
        return name
    # A new producer needs an explicit ownership decision, never a generic copy.
    raise ValueError('No typed merge ownership is registered for: ' + name)


def _logical_pending(name, value, binding):
    """Normalize only the exact location fields rebound by restore_pending."""
    value = json.loads(canonical(value))
    value['data_dir'] = '<merged-library>'
    prefix = str(binding / 'originals')
    def retained(path):
        if isinstance(path, str) and Path(path).parent == Path(prefix):
            return '<merged-library>/originals/' + Path(path).name
        return path
    if name.startswith('import-requests/') and '/reviews/' not in name:
        value['source'] = retained(value['source'])
    elif name.startswith('import-batches/'):
        for row in value['rows']:
            if row['manifest'] is not None:
                row['source'] = retained(row['source'])
            row['duplicate_of'] = retained(row['duplicate_of'])
    return value


def _inventory(root, binding, cancelled):
    result = {}
    inventory = backup._sidecar_inventory(root, backup.MAX_SIDECAR_FILES,
                                         backup.MAX_SIDECAR_BYTES, cancelled)
    for name, identity in inventory.items():
        check_stop(cancelled)
        result[name] = backup._copy_sidecar(root, name, None, identity, cancelled)
    for name in pending_backup._inventory(root, cancelled=cancelled):
        check_stop(cancelled)
        path = root / name
        info = regular(path)
        entry = {'path': name, 'size_bytes': info.st_size,
                 'sha256': sha256_file(path, cancelled=cancelled, expected_identity=file_identity(info))}
        if '/reviews/' not in name:
            value = pending_backup._decode(pending_backup._read(path, pending_backup.MAX_PAYLOAD,
                                                               cancelled=cancelled))
            entry['logical_sha256'] = sha256(canonical(_logical_pending(name, value, binding))).hexdigest()
        result[name] = entry
    return dict(sorted(result.items()))


def _groups(inventory):
    grouped = {}
    for name, entry in inventory.items():
        grouped.setdefault(component_owner(name), {})[name] = entry
    return grouped


def _group_identity(files):
    # Rebound pending records have stable logical identities across private
    # preview/apply stages. Every actual copy still checks its original bytes.
    return sha256(canonical({name: row.get('logical_sha256', row['sha256'])
                            for name, row in files.items()})).hexdigest()


def _json(path):
    return json.loads(pending_backup._read(path, backup.MAX_SIDECAR_JSON_BYTES),
        object_pairs_hook=_unique_object,
        parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Non-finite merge document.')))


def _immutable_component(name, first, second, binding):
    """Return a reason only for explicitly owned immutable definitions."""
    if name.startswith('state/provider-jobs/'):
        from .provider_history import HISTORY, MAX_HISTORY_BYTES, validate_history
        if name.endswith('.plan.json'):
            return 'The same provider operation has contradictory review or result identity.'
        # A partial raw/decoded file without an accepted receipt is diagnostic
        # history, not an immutable completed result. Both input graphs already
        # passed their producer validator; compare accepted receipts below and
        # preserve any other differing bytes through the whole-graph choice.
        if name == 'state/provider-jobs/' + HISTORY:
            def rows(path):
                value = validate_history(pending_backup._read(path, MAX_HISTORY_BYTES))
                return {row['context']['operation']: row for row in value['operations']}
            left, right = rows(first), rows(second)
            for operation in left.keys() & right.keys():
                a, b = left[operation], right[operation]
                if (a['context_sha256'] != b['context_sha256']
                        or a['receipt'] is not None and b['receipt'] is not None
                        and a['receipt'] != b['receipt']):
                    return 'The same provider operation has contradictory review or result identity.'
        return None
    if ((name.startswith(('transcription-jobs/', 'remote-transcription-jobs/'))
            and name.endswith(('/job.json', '/definition.json')))
            or name.startswith('media-conversion-jobs/') and name.endswith('/definition.json')):
        return 'The same job identity has different immutable definitions.'
    if name.startswith(('state/historical-backups/', 'state/merge-history/')):
        return 'The same authenticated archive identity has different bytes.'
    fields = ()
    if re.fullmatch(r'state/assistant/[0-9a-f]{32}\.json', name):
        fields = ('schema', 'id', 'plan', 'plan_sha256', 'created', 'data_dir')
    elif re.fullmatch(r'state/translation/[0-9a-f]{32}\.json', name):
        fields = ('schema', 'id', 'library_root', 'ledger_identity', 'created', 'profile',
            'source_text', 'source_sha256', 'source_language', 'target_language', 'structure',
            'glossary', 'background', 'approval', 'allocations')
    elif re.fullmatch(r'narration-projects/[0-9a-f]{32}(?:\.draft)?\.json', name):
        fields = ('id', 'original_text', 'original_sha256', 'source_location', 'original_path', 'legacy_origin')
    elif name.startswith('import-requests/') and '/reviews/' not in name:
        fields = ('version', 'request_id', 'workspace', 'source', 'metadata', 'config', 'source_profile')
    elif name.startswith('import-batches/'):
        fields = ('version', 'batch_id', 'workspace', 'config', 'collections')
    if not fields:
        return None
    left, right = _json(first), _json(second)
    if name.startswith(('import-requests/', 'import-batches/')):
        left = _logical_pending(name, left, binding)
        right = _logical_pending(name, right, binding)
    if any(left.get(field) != right.get(field) for field in fields):
        return 'The same saved identity has contradictory immutable source or approval fields.'
    if name.startswith('import-requests/'):
        if any(left.get(field) is not None and right.get(field) is not None
               and left[field] != right[field] for field in ('asset_sha256', 'job', 'expected_manifest')):
            return 'The same import request has contradictory retained-source or journal identity.'
    elif name.startswith('import-batches/'):
        rows = {row['row_id']: row for row in left['rows']}
        for row in right['rows']:
            other = rows.get(row['row_id'])
            if other is not None and any(other.get(field) != row.get(field)
                    for field in ('row_id', 'source', 'work_id', 'edition_id', 'request_id')):
                return 'The same batch row has contradictory immutable source identity.'
    return None


def _component_display(owner, root, files):
    kind, name = 'Saved component', owner
    candidate = None
    if owner.startswith('audio-projects/'):
        kind, candidate = 'Audio project', owner + '/studio/project.json'
    elif owner.startswith('narration-projects/'):
        kind, candidate = 'Reading copy', owner + '.json'
    elif owner.startswith('state/assistant/') and '/templates/' not in owner:
        kind, candidate = 'Assistant plan', owner + '.json'
    elif owner.startswith('state/translation/'):
        kind, candidate = 'Translation', owner + '.json'
    elif owner.startswith('import-request/'):
        kind, candidate = 'Import request', 'import-requests/' + owner.split('/')[-1] + '.json'
    elif owner.startswith('import-batches/'):
        kind, candidate = 'Import queue', owner
    elif owner.startswith(('transcription-jobs/', 'remote-transcription-jobs/')):
        kind = 'Transcription job'
    elif owner == 'state/studio/voice-profiles':
        kind = 'Voice profiles'
    elif owner == 'state/audio/books':
        kind = 'Book reading plans'
    elif owner == 'api-preferences.json':
        kind = 'Library settings'
    elif owner == 'state/provider-jobs':
        kind = 'Provider task history'
    if candidate is not None and candidate in files:
        value = _json(root / candidate)
        name = (value.get('title') or (value.get('metadata') or {}).get('title')
                or (value.get('plan') or {}).get('summary') or owner)
        if not isinstance(name, str):
            name = owner
    return {'display_type': kind, 'display_name': name}



def _component_preview(roots, binding, inventories, cancelled):
    groups = [_groups(inventory) for inventory in inventories]
    conflicts, blockers, summary = [], [], []
    for owner in sorted(set(groups[0]) | set(groups[1])):
        check_stop(cancelled)
        first, second = (group.get(owner, {}) for group in groups)
        identities = [_group_identity(files) if files else None for files in (first, second)]
        summary.append({'owner': owner, 'first': len(first), 'second': len(second),
                        'first_sha256': identities[0], 'second_sha256': identities[1]})
        if not first or not second or identities[0] == identities[1]:
            continue
        def display(files, root):
            value = {'files': list(files)[:100], 'file_count': len(files), 'truncated': len(files) > 100}
            if owner == 'api-preferences.json':
                # The canonical bounded validator exposes only inert choices.
                # Show what differs before the user chooses the retained copy.
                maximum, validate = backup._SIMPLE_SIDECARS[owner]
                origin, projects = validate(pending_backup._read(root / owner, maximum))
                value['provider_preferences'] = {'library_root': origin,
                    'projects': {scope: prefs.to_dict() for scope, prefs in projects}}
            elif owner == 'state/provider-jobs':
                from .provider_history import HISTORY, MAX_HISTORY_BYTES, validate_history
                name = owner + '/' + HISTORY
                rows = (validate_history(pending_backup._read(root / name, MAX_HISTORY_BYTES))['operations']
                        if name in files else [])
                value['provider_history'] = {'operation_count': len(rows),
                    'complete_result_count': sum(row['receipt'] is not None for row in rows),
                    'operations': [{'operation': row['context']['operation'],
                        'capability': row['context']['request']['capability'],
                        'model': row['context']['profile']['model'],
                        'state': row['recorded_state']} for row in rows[:100]],
                    'truncated': len(rows) > 100}
            return value
        item = {'id': catalog.conflict_id('component', owner, ()), 'kind': 'component',
            'label': owner, 'first_sha256': identities[0], 'second_sha256': identities[1],
            'first_preview': display(first, roots[0]), 'second_preview': display(second, roots[1]),
            **_component_display(owner, roots[0], first)}
        reason = None
        for name in first.keys() & second.keys():
            if first[name].get('logical_sha256', first[name]['sha256']) != second[name].get('logical_sha256', second[name]['sha256']):
                reason = _immutable_component(name, roots[0] / name, roots[1] / name, binding)
                if reason:
                    break
        (blockers if reason else conflicts).append(dict(item, reason=reason) if reason else item)
    return {'conflicts': conflicts, 'blockers': blockers, 'components': summary}, groups


def _review(inputs, hashes, destination, capacity_profile, roots, binding, cancelled):
    catalog_plan = catalog.preview(*(root / 'library.sqlite' for root in roots), cancelled=cancelled)
    journal_plan = pending.preview(*(pending.ensure_journal(root) for root in roots), cancelled=cancelled)
    inventories = [_inventory(root, binding, cancelled) for root in roots]
    component_plan, groups = _component_preview(roots, binding, inventories, cancelled)
    conflicts = catalog_plan['conflicts'] + journal_plan['conflicts'] + component_plan['conflicts']
    blockers = catalog_plan['blockers'] + journal_plan['blockers'] + component_plan['blockers']
    if len(conflicts) + len(blockers) > catalog.MAX_CONFLICTS:
        raise ValueError('Too many conflicts for one explicit merge review.')
    value = {'kind': 'carr-backup-merge-review', 'version': 1,
        'inputs': [{'path': str(path), 'manifest_sha256': digest} for path, digest in zip(inputs, hashes)],
        'destination': str(destination), 'capacity_profile': capacity_profile,
        'catalog': catalog_plan, 'pending': journal_plan, 'components': component_plan['components'],
        'conflicts': conflicts, 'blockers': blockers,
        'rules': {'absence': 'retain', 'immutable_identity': 'refuse-contradiction',
                  'page_rowid': 'new-local-search-surrogate-preserving-revision-and-locator',
                  'editable_conflict': 'explicit-choice-with-authenticated-history',
                  'publication': 'new-destination-complete-graph-only',
                  'credentials_and_execution_authority': 'excluded-or-inert-original-binding'}}
    value['review_sha256'] = sha256(canonical(value)).hexdigest()
    return value, groups


def preview_merge(first, first_sha256, second, second_sha256, destination, *,
                  capacity_profile=None, cancelled=lambda: False, content_cancelled=None):
    """Verify both backups and return explicit conflicts; publish nothing."""
    inputs, destination = _arguments(first, first_sha256, second, second_sha256, destination, capacity_profile)
    hashes = (first_sha256, second_sha256)
    cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
    with _prepared(inputs, hashes, destination, capacity_profile, cancelled,
                   content_cancelled) as (_, binding, roots, _):
        review, _ = _review(inputs, hashes, destination, capacity_profile, roots, binding, cancelled)
        return review


def _copy_assets(roots, manifests, destination, cancelled):
    entries = {}
    for root, manifest in zip(roots, manifests):
        rows = list(manifest['assets']) + list((manifest.get('pending') or {}).get('assets', ()))
        for row in rows:
            check_stop(cancelled)
            name = row['filename']
            previous = entries.get(name)
            if previous is not None:
                if (previous['size_bytes'], previous['sha256']) != (row['size_bytes'], row['sha256']):
                    raise ValueError('Contradictory immutable retained original identity.')
                continue
            copy_checked(root / 'originals' / name, destination / 'originals' / name, row, cancelled=cancelled)
            entries[name] = row


def _copy_components(roots, groups, destination, decisions, cancelled):
    losing = []
    for owner in sorted(set(groups[0]) | set(groups[1])):
        check_stop(cancelled)
        first, second = (group.get(owner, {}) for group in groups)
        conflict = bool(first and second and _group_identity(first) != _group_identity(second))
        choice = decisions[catalog.conflict_id('component', owner, ())] if conflict else ('first' if first else 'second')
        chosen = 0 if choice == 'first' else 1
        files = first if chosen == 0 else second
        for name, entry in files.items():
            copy_checked(roots[chosen] / name, destination / name, entry, cancelled=cancelled)
        if conflict:
            other = 1 - chosen
            for name, entry in (second if chosen == 0 else first).items():
                losing.append((name, 'first' if other == 0 else 'second', 'component', roots[other] / name, entry))
    return losing


def merge_backups(first, first_sha256, second, second_sha256, destination, *,
                   review_sha256, decisions, capacity_profile=None, cancelled=lambda: False,
                   content_cancelled=None):
    """Reverify the exact review and publish one complete new merged library."""
    inputs, destination = _arguments(first, first_sha256, second, second_sha256, destination, capacity_profile)
    if not isinstance(review_sha256, str) or not _HEX.fullmatch(review_sha256) or type(decisions) is not dict:
        raise ValueError('A retained merge review and an explicit conflict decision map are required.')
    # Callbacks and concurrent UI changes may still mutate the caller-owned map.
    # The reviewed operation must use the exact choices submitted at entry.
    decisions = dict(decisions)
    hashes = (first_sha256, second_sha256)
    cancelled, content_cancelled = _cancellation_queries(cancelled, content_cancelled)
    completion = {}
    with _prepared(inputs, hashes, destination, capacity_profile, cancelled, content_cancelled,
                   completion=completion) as (stage, merged, roots, manifests):
        review, groups = _review(inputs, hashes, destination, capacity_profile, roots, merged, cancelled)
        if review['review_sha256'] != review_sha256:
            raise ValueError('The selected inputs or merge review changed. Review them again.')
        if review['blockers']:
            raise ValueError('Contradictory immutable identities prevent this merge. Review the listed conflicts.')
        required = {row['id'] for row in review['conflicts']}
        if set(decisions) != required or any(choice not in ('first', 'second') for choice in decisions.values()):
            raise ValueError('Choose explicitly between first and second for every listed conflict.')
        check_stop(cancelled)
        merged.mkdir(mode=0o700)
        history_directory = stage / 'losing-records'
        losing = catalog.merge(*(root / 'library.sqlite' for root in roots), merged / 'library.sqlite',
            decisions, history_directory=history_directory, cancelled=cancelled)
        losing.extend(pending.merge(*(root / 'imports.sqlite' for root in roots), merged / 'imports.sqlite',
            decisions, history_directory=history_directory, cancelled=cancelled))
        _copy_assets(roots, manifests, merged, cancelled)
        losing.extend(_copy_components(roots, groups, merged, decisions, cancelled))
        for index, (source, checksum) in enumerate(zip(inputs, hashes)):
            info = regular(source / 'manifest.json')
            losing.append(('manifest.json', 'first' if index == 0 else 'second', 'source-manifest',
                source / 'manifest.json', {'size_bytes': info.st_size, 'sha256': checksum}))
        history = write_history(merged, hashes, review_sha256, decisions, losing, cancelled=cancelled)
        check_stop(cancelled)
        app = LibraryApp(merged)
        verified = stage / 'complete-merged-backup'
        digest = backup.create_backup(app, verified, capacity_profile=capacity_profile,
            cancelled=cancelled, content_cancelled=content_cancelled)
        backup.verify_backup(verified, digest, cancelled=cancelled, content_cancelled=content_cancelled)
        # No user-visible destination exists before the canonical typed graph
        # and all source snapshots have passed the same complete-backup gate.
        restored = backup.restore_backup(verified, destination, digest,
            cancelled=cancelled, content_cancelled=content_cancelled)
        receipt = {'kind': 'carr-backup-merge-receipt', 'version': 1, 'root': str(restored),
            'input_manifest_sha256': list(hashes), 'review_sha256': review_sha256,
            'decisions': dict(decisions), 'history_sha256': history,
            'merged_manifest_sha256': digest, 'verified': True,
            'credentials_copied': False, 'execution_resumed': False}
        completion['receipt'] = receipt
        return receipt
