"""Native entry to the existing canonical backup repository service.

The shared frame owns the worker, cancellation and progress. A captured library
object and root remain authoritative across queued work and late callbacks.
"""
from datetime import datetime
from pathlib import Path

from .. import incremental_backup as repository
from .backup_dialog_labels import backup_translator
from .backup_capacity import backup_dialog_lifetime, backup_dialog_error

ACTIONS = (
    ('init', 'Initialize a new local repository'),
    ('create', 'Create snapshot of all libraries and retained inputs'),
    ('list', 'List completed snapshot identities (payloads not verified)'),
    ('verify', 'Verify a snapshot using a separately saved SHA256'),
    ('materialize', 'Export a snapshot as an ordinary full backup'),
    ('restore', 'Restore a snapshot to a new library folder'),
)
COMMAND_ID = 'library.incremental_backup'


def _directory(frame, title):
    import wx
    translate = backup_translator(frame)
    dialog = wx.DirDialog(frame, translate(title), style=wx.DD_DIR_MUST_EXIST)
    with backup_dialog_lifetime(dialog, translate):
        return Path(dialog.GetPath()) if dialog.ShowModal() == wx.ID_OK else None


def _text(frame, title, message, value=''):
    import wx
    translate = backup_translator(frame)
    title = translate(title)
    dialog = wx.TextEntryDialog(frame, translate(message), title, value, style=wx.OK | wx.CANCEL)
    with backup_dialog_lifetime(dialog, translate):
        dialog.SetName(title)
        return dialog.GetValue() if dialog.ShowModal() == wx.ID_OK else None


def _action(frame):
    import wx
    translate = backup_translator(frame)
    dialog = wx.SingleChoiceDialog(frame,
        translate('Choose one operation. Repositories are local and created only by Initialize. '
        'Repositories contain readable backup data. The separate Portable snapshots workflow '
        'supports password-encrypted copies. Every restore verifies the complete library backup.'),
        translate('Incremental backup repository'), [translate(label) for _, label in ACTIONS])
    with backup_dialog_lifetime(dialog, translate):
        dialog.SetName(translate('Incremental backup action'))
        if dialog.ShowModal() != wx.ID_OK:
            return None
        selected = dialog.GetSelection()
        if type(selected) is not int or not 0 <= selected < len(ACTIONS):
            raise ValueError('Choose an explicit incremental backup action.')
        return ACTIONS[selected][0]


def _new_folder(frame, title, default, admitted=lambda: True):
    parent = _directory(frame, title)
    if parent is None or not admitted():
        return None
    name = _text(frame, 'New folder name',
                 'Enter one new folder name. Existing folders and their data are never overwritten.', default)
    if name is None or not admitted():
        return None
    name = name.strip()
    parsed = repository._name(name)
    if len(parsed.parts) != 1:
        raise ValueError('Choose one new folder name, not a path.')
    return parent / name


def _result_text(command, result, translate=None):
    if translate is None:
        translate = backup_translator(None)
    if not isinstance(command, str) or command not in dict(ACTIONS):
        raise ValueError(translate('Choose an explicit incremental backup action.'))
    if command == 'list':
        lines = [translate('These are committed descriptor identities, not a verification of their payloads.'),
                 translate('Keep each snapshot SHA256 separately from the repository.'),
                 translate('Unmarked interrupted reservations are not completed snapshots.'), '']
        for row in result:
            lines += [row['created_at'], translate('Snapshot SHA256: ') + row['snapshot_sha256'],
                      translate('Full backup manifest SHA256: ') + row['backup_manifest_sha256'],
                      translate('Files: {files}; bytes: {size}', files=row['files'], size=row['payload_bytes']), '']
        if any(row.get('older_history_unavailable') for row in result):
            lines.append(translate('Older parent metadata is unavailable. A separately saved child token still restores that full snapshot.'))
        if not result:
            lines.append(translate('No completed snapshots are present.'))
        return '\n'.join(lines)
    if command == 'init':
        return (translate('Local backup repository created:\n') + result['path'] +
                translate('\n\nChoose Create snapshot to save data. Initialization alone does not back up a library.'))
    lines = []
    if command == 'create':
        lines += [translate('Snapshot published.'), translate('Snapshot SHA256: ') + result['snapshot_sha256'],
                  translate('Full backup manifest SHA256: ') + result['backup_manifest_sha256'],
                  translate('New chunks: {count} ({size} bytes).', count=result['new_chunks'], size=result['new_bytes']),
                  translate('Reused chunks: {count} ({size} bytes).', count=result['reused_chunks'], size=result['reused_bytes']),
                  translate('Keep both checksums separately. Every retained payload was read and verified.'),
                  translate('Includes the same typed state and retained inputs as the complete-library backup. '
                  'Unmanaged external files and credentials are excluded.')]
    elif command == 'verify':
        lines += [translate('All snapshot payloads and the complete library backup were verified.'),
                  translate('Snapshot SHA256: ') + result['snapshot_sha256'],
                  translate('Full backup manifest SHA256: ') + result['backup_manifest_sha256']]
    elif command == 'materialize':
        lines += [translate('Ordinary full backup published:\n') + result['path'],
                  translate('Keep its manifest checksum separately:\n') + result['backup_manifest_sha256']]
    else:
        lines += [translate('Library backup restored:\n') + result['path'],
                  translate('Open it explicitly through Library, Open existing library folder.'),
                  translate('Restoration does not resume imports, contact providers or open old Studio outputs.')]
    if result.get('lock_cleanup_pending'):
        lines.append(translate('The snapshot was saved; its repository writer lock needs cleanup before another publication.'))
    if result.get('resource_cleanup_pending'):
        lines.append(translate('The snapshot was saved; its resource reservation needs review before another operation.'))
    if result.get('staging_cleanup_pending'):
        lines += [translate('The operation completed, but its temporary verification copy could not be removed.'),
                  translate('Retained temporary folder: ') + result['retained_temporary_directory']]
    if result.get('durability_confirmed') is False:
        lines.append(translate('The snapshot or full backup was published, but disk synchronization did not confirm durability. '
                     'Keep its identity and verify it before relying on it.'))
    return '\n\n'.join(lines)


def show_incremental_backup(frame, event=None):
    if getattr(frame, '_closing', False):
        return
    translate = backup_translator(frame)
    if getattr(frame, '_incremental_backup_prompt_active', False):
        return
    if getattr(frame, 'working', False):
        frame.report(translate('An operation is already running. Wait or choose Cancel current operation.'))
        return
    library = frame.library
    root = Path(library.root)

    request = object()
    delivered = False

    def scope_current():
        return (not getattr(frame, '_closing', False) and frame.library is library
                and Path(library.root) == root)

    def current():
        return scope_current() and getattr(frame, '_incremental_backup_request', None) is request

    def admitted():
        return scope_current() and not getattr(frame, 'working', False)

    def can_present():
        return current() and not getattr(frame, 'working', False)

    def stopped():
        # Pure session/Stop reads also remain safe inside media content fences.
        return not current() or frame.cancel_event.is_set()

    frame._incremental_backup_prompt_active = True
    try:
        command = _action(frame)
        if command is None or not admitted():
            return
        if not isinstance(command, str) or command not in dict(ACTIONS):
            raise ValueError('Choose an explicit incremental backup action.')
        if command == 'init':
            selected = _new_folder(frame, 'Choose a parent folder outside the library', 'Resonance-backups', admitted)
            if selected is None or not admitted():
                return
            operation = lambda: repository.initialize_repository(selected, cancelled=stopped)
        else:
            selected = _directory(frame, 'Select an existing incremental backup repository')
            if selected is None or not admitted():
                return
            if command == 'create':
                parent = _text(frame, 'Optional parent snapshot',
                    'Paste a separately saved predecessor SHA256, or leave empty for an independent first snapshot. '
                    'For a nonempty repository this must match its current snapshot. The predecessor is fully verified; each new snapshot restores independently.')
                if parent is None or not admitted():
                    return
                parent = parent.strip() or None
                if parent is not None:
                    repository._digest(parent)
                operation = lambda: repository.create_snapshot(library, selected, parent=parent,
                                                                cancelled=stopped, content_cancelled=stopped)
            elif command == 'list':
                operation = lambda: repository.list_snapshots(selected, cancelled=stopped)
            else:
                checksum = _text(frame, 'Independently saved snapshot SHA256',
                    'Paste the snapshot SHA256 retained separately when it was created. '
                    'A listing alone does not establish trust in a changed repository.')
                if checksum is None or not admitted():
                    return
                checksum = checksum.strip()
                repository._digest(checksum)
                if command == 'verify':
                    operation = lambda: repository.verify_snapshot(selected, checksum, cancelled=stopped,
                                                                     content_cancelled=stopped)
                else:
                    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
                    destination = _new_folder(frame, 'Choose a parent folder for the new destination',
                        ('Resonance-full-backup-' if command == 'materialize' else 'Resonance-restored-') + stamp, admitted)
                    if destination is None or not admitted():
                        return
                    if command == 'materialize':
                        operation = lambda: repository.materialize_snapshot(selected, checksum, destination,
                                                                             cancelled=stopped, content_cancelled=stopped)
                    else:
                        operation = lambda: repository.restore_snapshot(selected, checksum, destination,
                                                                        cancelled=stopped, content_cancelled=stopped)
        if not admitted():
            return

        def work():
            if stopped():
                raise InterruptedError(translate('The selected library closed or changed before backup execution.'))
            return operation()

        def done(result):
            nonlocal delivered
            if delivered:
                return
            delivered = True
            # Finishing the desktop job restores native controls before delivering
            # its result. A new command can be admitted during that boundary.
            # Late Cancel alone never revokes an already returned receipt.
            if not can_present():
                return
            previous = frame._incremental_backup_prompt_active
            frame._incremental_backup_prompt_active = True
            try:
                result_translate = backup_translator(frame)
                title = result_translate('Incremental backup result')
                receipt = _result_text(command, result, result_translate)
                if not can_present():
                    return
                try:
                    from .desktop_app import show_text
                    show_text(frame, title, receipt)
                except Exception as error:
                    if can_present():
                        # Publication already happened. Retain the identity in
                        # accessible status rather than implying a retry is needed.
                        from .progress_labels import caption
                        diagnostic = caption(getattr(frame, 'ui_language', 'en'),
                            '{title}: result returned, but its display failed: {error}').format(
                                title=title, error=backup_dialog_error(error))
                        frame.report(receipt + '\n\n' + diagnostic)
            finally:
                frame._incremental_backup_prompt_active = previous

        frame._incremental_backup_request = request
        return frame.run_job(dict(ACTIONS)[command], work, done)
    except (OSError, ValueError, RuntimeError) as exc:
        if scope_current():
            current_translate = backup_translator(frame)
            frame.report('\n'.join((current_translate(str(exc)), *getattr(exc, '__notes__', ()))))
    finally:
        frame._incremental_backup_prompt_active = False


def install_incremental_backup(frame):
    import wx
    from .command_registry import CommandSpec
    from .keyboard_settings import register_menu_command
    index = frame.menu_bar.FindMenu('Library')
    if index == wx.NOT_FOUND:
        raise ValueError('The Library menu is required for incremental backups.')
    menu = frame.menu_bar.GetMenu(index)
    item = menu.Append(wx.ID_ANY, 'Incremental backup repository...')
    frame.Bind(wx.EVT_MENU, lambda event: show_incremental_backup(frame, event), item)
    register_menu_command(frame, CommandSpec(COMMAND_ID, 'Incremental backup repository', 'main', ''), item)
    return item
