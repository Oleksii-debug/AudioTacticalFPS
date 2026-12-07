"""Real Windows backup commands over synthetic local libraries.

The default gate still requires installed-wheel imports. Explicit --source-only
requires an exact clean Git commit and attests every imported application module.
Actual action/hash/name dialogs, the shared worker, full repository roundtrips
and readable result focus are retained. System folder selections are fixture
paths. This is not physical keyboard, NVDA, removable-media or power-loss proof.
"""
import argparse
from hashlib import sha1, sha256
import importlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import traceback
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
from unittest.mock import patch


SOURCE_MODULES = (
    'carr_library', 'carr_library.application', 'carr_library.library_backup',
    'carr_library.backup_capacity', 'carr_library.pending_backup',
    'carr_library.incremental_backup', 'carr_library.incremental_backup_cli',
    'carr_library.sync.vault', 'carr_library.file_publication',
    'carr_library.ui.incremental_backup_dialog', 'carr_library.ui.backup_capacity',
    'carr_library.ui.backup_dialog_labels', 'carr_library.ui.studio_dialog_language',
    'carr_library.ui.desktop_app',
)
INSTALLED_MODULES = (
    'carr_library.incremental_backup', 'carr_library.incremental_backup_cli',
    'carr_library.sync.vault', 'carr_library.file_publication',
    'carr_library.ui.incremental_backup_dialog',
)
LEGACY_CHECKS = (
    'shared command registry and real native menu dispatch',
    'actual action and checksum/name dialogs; readable result focus',
    'two canonical snapshots with reused chunks and explicit parent token',
    'native complete verification, ordinary full export and new-root restore',
    'actual original quotations survive restored data',
    'native action/hash cancellation has no new publication',
    'restoration leaves the existing library active',
)
ACTION_UK = (
    'Створити нове локальне сховище',
    'Створити знімок усіх бібліотек і збережених вхідних даних',
    'Перелік завершених знімків (вміст не перевірено)',
    'Перевірити знімок за окремо збереженою SHA256',
    'Експортувати знімок як звичайну повну резервну копію',
    'Відновити знімок у нову папку бібліотеки',
)
TEXT_TITLES = {
    'en': ('New folder name', 'Optional parent snapshot', 'Independently saved snapshot SHA256'),
    'uk': ('Назва нової папки', 'Необов’язковий попередній знімок', 'Незалежно збережена SHA256 знімка'),
}


def _git(project, *arguments):
    return subprocess.check_output(['git', '-C', str(project), *arguments])


def _blob(raw):
    return sha1(b'blob ' + str(len(raw)).encode('ascii') + b'\0' + raw).hexdigest()


def source_checkout(source_root, expected_commit):
    """Bind source execution before importing application code or starting wx."""
    if not isinstance(expected_commit, str) or not re.fullmatch('[0-9a-f]{40}', expected_commit):
        raise ValueError('Source-only execution requires the complete expected Git commit.')
    source = Path(source_root).resolve(strict=True)
    project = source.parent
    repository = Path(_git(project, 'rev-parse', '--show-toplevel').decode().strip()).resolve()
    actual = _git(project, 'rev-parse', 'HEAD').decode().strip()
    if actual != expected_commit:
        raise AssertionError('Source checkout differs from the expected commit.')
    product = project.relative_to(repository).as_posix()
    if _git(project, 'status', '--porcelain', '--untracked-files=no', '--', '.'):
        raise AssertionError('Source checkout has tracked changes.')
    entries = _git(repository, 'ls-tree', '-r', actual, '--', product).decode().splitlines()
    inventory = {}
    for entry in entries:
        metadata, name = entry.split('\t', 1)
        mode, kind, identity = metadata.split()
        if kind == 'blob' and mode in ('100644', '100755'):
            inventory[name] = identity
    script = Path(__file__).resolve(strict=True)
    if script != project / 'scripts/windows_incremental_backup_smoke.py':
        raise AssertionError('Source probe must come from the exact source checkout.')
    script_name = script.relative_to(repository).as_posix()
    if _blob(script.read_bytes()) != inventory.get(script_name):
        raise AssertionError('Native probe differs from its committed bytes.')
    return {'source': source, 'project': project, 'repository': repository,
            'commit': actual, 'tree': _git(project, 'rev-parse', 'HEAD^{tree}').decode().strip(),
            'inventory': inventory, 'script_sha256': sha256(script.read_bytes()).hexdigest()}


def source_module_proof(context, names):
    records = {}
    for name in sorted(set(names)):
        module = sys.modules.get(name)
        if module is None:
            raise AssertionError('Expected application module is absent: ' + name)
        if not getattr(module, '__file__', None):
            expected = context['source'] / Path(*name.split('.'))
            locations = tuple(Path(value).resolve(strict=True)
                              for value in getattr(module, '__path__', ()))
            prefix = expected.relative_to(context['repository']).as_posix() + '/'
            if (locations != (expected,) or not expected.is_dir()
                    or not any(path.startswith(prefix) for path in context['inventory'])):
                raise AssertionError('Application namespace is outside the exact source checkout: ' + name)
            records[name] = {'kind': 'namespace-package',
                             'path': expected.relative_to(context['project']).as_posix()}
            continue
        path = Path(module.__file__).resolve(strict=True)
        if not path.is_relative_to(context['source'] / 'carr_library') or path.suffix != '.py':
            raise AssertionError('Application module is outside the exact source checkout: ' + name)
        relative = path.relative_to(context['repository']).as_posix()
        raw = path.read_bytes()
        if _blob(raw) != context['inventory'].get(relative):
            raise AssertionError('Imported application file differs from its committed bytes: ' + name)
        records[name] = {'kind': 'python-source', 'path': path.relative_to(context['project']).as_posix(),
                         'sha256': sha256(raw).hexdigest(), 'git_blob': _blob(raw)}
    return records


def _installed_origins(source_root):
    origins = {}
    for name in INSTALLED_MODULES:
        module = importlib.import_module(name)
        installed = Path(module.__file__).resolve(strict=True)
        expected = source_root / Path(*name.split('.')).with_suffix('.py')
        if installed.is_relative_to(source_root.resolve()) or not installed.is_relative_to(Path(sys.prefix).resolve()):
            raise AssertionError('Native backup probe must import the installed wheel: ' + name)
        checksum = sha256(installed.read_bytes()).hexdigest()
        assert checksum == sha256(expected.read_bytes()).hexdigest(), 'Installed source differs: ' + name
        origins[name] = checksum
    return origins


def _post_guard_button(wx, dialog, button_id):
    """Queue one real button command; never synchronously nest modal handlers."""
    assert dialog and dialog.IsModal() and not dialog.IsBeingDeleted(), (
        'Native guard lost its modal dialog before button dispatch')
    button = dialog.FindWindowById(button_id)
    assert button is not None and button.IsEnabled(), 'Native guard button unavailable'
    event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
    event.SetEventObject(button)
    assert dialog.IsModal(), 'Native guard lost modal state while preparing button'
    wx.PostEvent(button, event)


def _exercise_language(app, native_loop, language, result, *, extended):
    result['active_language'] = language
    result['active_phase'] = 'create library and native frame'
    import wx
    from carr_library.application import LibraryApp
    from carr_library.progress import ProgressPreferences, save_preferences
    from carr_library.ui.desktop_app import DesktopFrame
    from carr_library.ui import incremental_backup_dialog as ui
    from carr_library.ui import backup_capacity
    from carr_library.library_backup import verify_backup

    def phrase(english, ukrainian):
        return ukrainian if language == 'uk' else english

    def check(identity, condition):
        label = language + ': ' + identity if extended else identity
        if not condition:
            raise AssertionError(label)
        assert label not in result['checks'], 'Duplicate native check identity'
        result['checks'].append(label)
        result['last_completed_check'] = label

    def descendants(parent):
        for child in parent.GetChildren():
            yield child
            yield from descendants(child)

    def click(button):
        assert button is not None and button.IsEnabled()
        event = wx.CommandEvent(wx.EVT_BUTTON.typeId, button.GetId())
        event.SetEventObject(button)
        assert button.GetEventHandler().ProcessEvent(event)

    def wait_for(predicate, message, seconds=60):
        deadline = monotonic() + seconds
        while not predicate():
            if monotonic() >= deadline:
                raise TimeoutError(message)
            app.Yield()
            app.ProcessPendingEvents()
            native_loop.ProcessIdle()
            wx.MilliSleep(10)

    with TemporaryDirectory(prefix='carr-native-incremental-' + language + '-') as folder:
        root = Path(folder)
        library = LibraryApp(root / 'library')
        workspace = library.create_workspace('Native incremental backup')
        library.add_text(workspace, 'Перший оригінал', 'Railway original: Україна.')
        save_preferences(library.root, ProgressPreferences(muted=True))
        frame = DesktopFrame(library, ui_language=language)
        app.SetTopWindow(frame)
        frame.Show()
        app.Yield()
        owned_dialogs = []

        def remember_dialog(dialog):
            if not any(previous is dialog for previous in owned_dialogs):
                owned_dialogs.append(dialog)

        def settle_dialogs():
            wait_for(lambda: all(not bool(dialog) for dialog in owned_dialogs),
                     'Native backup dialogs did not destroy their windows', seconds=5)

        def dialogs():
            return [window for window in wx.GetTopLevelWindows()
                    if isinstance(window, wx.Dialog) and window and not window.IsBeingDeleted()
                    and window.IsShown() and window.GetParent() is frame]

        def active_modals():
            # Dispatch only to a currently modal dialog, but keep the broader
            # visible-window inventory for the leak and reentrancy assertions.
            return [dialog for dialog in dialogs() if dialog.IsModal()]

        def close_modals():
            for dialog in active_modals():
                if dialog.IsModal():
                    dialog.EndModal(wx.ID_CANCEL)

        def inspect_action(dialog):
            remember_dialog(dialog)
            assert dialog.GetTitle() == phrase('Incremental backup repository', 'Сховище інкрементних резервних копій')
            assert dialog.GetName() == phrase('Incremental backup action', 'Дія інкрементного резервного копіювання')
            lists = [control for control in descendants(dialog) if isinstance(control, wx.ListBox)]
            assert len(lists) == 1
            expected = ACTION_UK if language == 'uk' else tuple(label for _, label in ui.ACTIONS)
            assert tuple(lists[0].GetStrings()) == expected
            return lists[0]

        def inspect_text(dialog):
            remember_dialog(dialog)
            assert dialog.GetTitle() in TEXT_TITLES[language]
            assert dialog.GetName() == dialog.GetTitle()

        try:
            binding = frame.keyboard_commands.bindings[ui.COMMAND_ID]
            item = binding.item
            assert frame.keyboard_commands.registry.get(ui.COMMAND_ID).command_id == ui.COMMAND_ID
            assert item.GetItemLabel().replace('&', '').split('\t', 1)[0] == phrase(
                'Incremental backup repository...', 'Сховище інкрементних резервних копій...')

            def dispatch():
                event = wx.CommandEvent(wx.EVT_MENU.typeId, item.GetId())
                event.SetEventObject(frame)
                assert frame.GetEventHandler().ProcessEvent(event)

            def command(action, folders=(), texts=(), *, cancel_action=False):
                result['active_phase'] = f'command {action}, cancel_action={cancel_action}'
                paths, values = list(folders), list(texts)
                completed, errors, output, timers = [], [], [], []
                seen_action, seen_texts = [], []
                deadline = monotonic() + 60
                def visit():
                    try:
                        if monotonic() >= deadline:
                            raise TimeoutError('Incremental native command did not complete.')
                        active = active_modals()
                        if active:
                            dialog = active[-1]
                            if isinstance(dialog, wx.SingleChoiceDialog):
                                if not seen_action:
                                    seen_action.append(True)
                                    inspect_action(dialog)
                                    if cancel_action:
                                        click(dialog.FindWindowById(wx.ID_CANCEL))
                                        completed.append(True)
                                    else:
                                        dialog.SetSelection(action)
                                        click(dialog.FindWindowById(wx.ID_OK))
                            elif isinstance(dialog, wx.TextEntryDialog):
                                if dialog.GetId() not in seen_texts:
                                    seen_texts.append(dialog.GetId())
                                    inspect_text(dialog)
                                    assert values, 'Unexpected native text prompt'
                                    value = values.pop(0)
                                    if value is None:
                                        click(dialog.FindWindowById(wx.ID_CANCEL))
                                        completed.append(True)
                                    else:
                                        dialog.SetValue(value)
                                        assert dialog.GetValue() == value
                                        click(dialog.FindWindowById(wx.ID_OK))
                            elif dialog.GetTitle() == phrase('Incremental backup result', 'Результат інкрементного резервного копіювання'):
                                remember_dialog(dialog)
                                readers = [control for control in descendants(dialog)
                                           if isinstance(control, wx.TextCtrl)
                                           and control.GetName() == dialog.GetTitle()]
                                assert len(readers) == 1 and not readers[0].IsEditable()
                                assert wx.Window.FindFocus() is readers[0], 'Native result is not focused for reading'
                                output.append(readers[0].GetValue())
                                click(dialog.FindWindowById(wx.ID_CANCEL))
                                completed.append(True)
                            else:
                                raise AssertionError('Unexpected native backup dialog: ' + dialog.GetTitle())
                        if not completed:
                            timers.append(wx.CallLater(25, visit))
                    except BaseException as exc:
                        errors.append(exc)
                        completed.append(False)
                        frame.cancel_event.set()
                        close_modals()
                def selected_folder(parent, title):
                    assert parent is frame and paths, 'Unexpected folder selection'
                    return paths.pop(0)
                with patch.object(ui, '_directory', side_effect=selected_folder):
                    timers.append(wx.CallLater(25, visit))
                    try:
                        dispatch()
                        wait_for(lambda: bool(completed), 'Native backup modal did not finish')
                        wait_for(lambda: not frame.working, 'Native backup worker did not finish')
                    finally:
                        for timer in timers:
                            timer.Stop()
                        close_modals()
                if errors:
                    raise errors[0]
                assert completed == [True] and not paths and not values
                settle_dialogs()
                assert not dialogs(), 'Native backup dialog was retained after completion'
                return output[0] if output else None

            repository = root / 'Знімки'
            assert command(0, [root], ['Знімки']).startswith(phrase(
                'Local backup repository created', 'Локальне сховище резервних копій створено'))
            first_text = command(1, [repository], [''])
            token_label = phrase('Snapshot SHA256: ', 'SHA256 знімка: ')
            first = re.search(re.escape(token_label) + r'([0-9a-f]{64})', first_text).group(1)
            library.add_text(workspace, 'Другий оригінал', 'Railway second native revision.')
            second_text = command(1, [repository], [first])
            second = re.search(re.escape(token_label) + r'([0-9a-f]{64})', second_text).group(1)
            assert first != second and phrase('Reused chunks:', 'Повторно використаних блоків:') in second_text
            assert phrase('were verified', 'перевірено') in command(3, [repository], [second])
            listing = command(2, [repository])
            assert first in listing and second in listing and phrase('not a verification', 'не підтвердження перевірки') in listing
            command(4, [repository, root], [second, 'ordinary-full'])
            manifest = sha256((root / 'ordinary-full/manifest.json').read_bytes()).hexdigest()
            assert verify_backup(root / 'ordinary-full', manifest)['version'] in (1, 2, 3, 4, 5)
            command(5, [repository, root], [second, 'restored'])
            recovered = LibraryApp(root / 'restored')
            assert len(recovered.search(workspace, 'Railway')) == 2
            assert frame.library is library, 'Backup restoration silently switched the active library'
            before = (repository / 'head.json').read_bytes()
            assert command(0, cancel_action=True) is None
            assert command(3, [repository], [None]) is None
            assert (repository / 'head.json').read_bytes() == before
            for identity in LEGACY_CHECKS:
                check(identity, True)

            if extended:
                # Keep real wx controls and native OK dispatch. Only a forbidden
                # worker submission is replaced, so a failed guard cannot write.
                def guard_case(stage, change):
                    result['active_phase'] = f'admission {stage}/{change}'
                    errors, timers, stages = [], [], []
                    action_dialog = []
                    original = (frame.library, library.root, frame.working, frame._closing)
                    deadline = monotonic() + 5
                    def invalidate():
                        if change == 'replacement':
                            frame.library = LibraryApp(library.root)
                        elif change == 'root':
                            library.root = root / 'other-library'
                        elif change == 'working':
                            frame.working = True
                        elif change == 'closing':
                            frame._closing = True
                        else:
                            raise AssertionError('Unknown native scope mutation')
                    def visit():
                        try:
                            if monotonic() >= deadline:
                                raise TimeoutError('Native guard modal exceeded five seconds.')
                            active = active_modals()
                            if not active:
                                timers.append(wx.CallLater(25, visit))
                                return
                            dialog = active[-1]
                            # The queued OK may not have been delivered yet. Wait for
                            # the next actual dialog, without posting another click.
                            if action_dialog and dialog is action_dialog[0]:
                                timers.append(wx.CallLater(25, visit))
                                return
                            if isinstance(dialog, wx.SingleChoiceDialog):
                                assert not stages
                                stages.append('action')
                                action_dialog.append(dialog)
                                control = inspect_action(dialog)
                                if change == 'negative':
                                    # SingleChoiceDialog.SetSelection(-1) is invalid.
                                    # The real ListBox accepts NOT_FOUND; native OK
                                    # copies that actual selection into the dialog.
                                    control.SetSelection(wx.NOT_FOUND)
                                    assert control.GetSelection() == wx.NOT_FOUND
                                else:
                                    dialog.SetSelection(3)
                                if change == 'reentrant':
                                    dispatch()
                                    assert len(dialogs()) == 1
                                    _post_guard_button(wx, dialog, wx.ID_CANCEL)
                                    return
                                if stage == 'action' and change != 'negative':
                                    invalidate()
                                _post_guard_button(wx, dialog, wx.ID_OK)
                            elif isinstance(dialog, wx.TextEntryDialog):
                                assert stages == ['action'] and stage == 'checksum'
                                stages.append('checksum')
                                inspect_text(dialog)
                                dialog.SetValue(second)
                                assert dialog.GetValue() == second
                                invalidate()
                                _post_guard_button(wx, dialog, wx.ID_OK)
                            else:
                                raise AssertionError('Unexpected native guard prompt')
                            if stage == 'checksum' and stages == ['action']:
                                timers.append(wx.CallLater(25, visit))
                        except BaseException as error:
                            errors.append(error)
                            close_modals()
                    def selected_folder(parent, title):
                        assert parent is frame and stage == 'checksum'
                        return repository
                    watchdog = wx.CallLater(5000, lambda: (errors.append(
                        TimeoutError('Native guard did not settle.')), close_modals()))
                    with patch.object(ui, '_directory', side_effect=selected_folder) as folders, patch.object(
                            frame, 'run_job', side_effect=AssertionError('Rejected native route scheduled work')) as jobs:
                        timers.append(wx.CallLater(25, visit))
                        try:
                            dispatch()
                        finally:
                            watchdog.Stop()
                            for timer in timers:
                                timer.Stop()
                            close_modals()
                            frame.library, library.root, frame.working, frame._closing = original
                        if errors:
                            raise errors[0]
                        assert jobs.call_count == 0
                        assert folders.call_count == (1 if stage == 'checksum' else 0)
                    assert stages == (['action', 'checksum'] if stage == 'checksum' else ['action'])
                    assert not getattr(frame, '_incremental_backup_prompt_active', False)
                    if change == 'negative':
                        assert frame.status.GetValue() == phrase('Choose an explicit incremental backup action.',
                            'Виберіть конкретну дію інкрементного резервного копіювання.')
                    settle_dialogs()
                    assert not dialogs()
                    assert (repository / 'head.json').read_bytes() == before
                    check('native admission ' + stage + '/' + change, True)

                for stage in ('action', 'checksum'):
                    for change in ('replacement', 'root', 'working', 'closing'):
                        guard_case(stage, change)
                guard_case('action', 'negative')
                guard_case('action', 'reentrant')

                for selection in (0, 1, None):
                    result['active_phase'] = f'capacity {selection}'
                    errors, seen = [], []
                    def choose_capacity():
                        try:
                            active = active_modals()
                            assert len(active) == 1
                            dialog = active[0]
                            remember_dialog(dialog)
                            assert isinstance(dialog, wx.SingleChoiceDialog)
                            assert dialog.GetTitle() == phrase('Complete-backup capacity', 'Місткість повної резервної копії')
                            controls = [control for control in descendants(dialog) if isinstance(control, wx.ListBox)]
                            assert len(controls) == 1 and controls[0].GetCount() == 2
                            assert phrase('512 MiB', '512 МіБ') in controls[0].GetString(0)
                            assert 'large-source-v1' in controls[0].GetString(1)
                            seen.append(True)
                            if selection is None:
                                click(dialog.FindWindowById(wx.ID_CANCEL))
                            else:
                                dialog.SetSelection(selection)
                                click(dialog.FindWindowById(wx.ID_OK))
                        except BaseException as error:
                            errors.append(error)
                            close_modals()
                    watchdog = wx.CallLater(5000, lambda: (errors.append(
                        TimeoutError('Native capacity modal did not settle.')), close_modals()))
                    scheduled = wx.CallLater(25, choose_capacity)
                    try:
                        actual = backup_capacity.choose_backup_capacity(frame)
                    finally:
                        watchdog.Stop()
                        scheduled.Stop()
                        close_modals()
                    if errors:
                        raise errors[0]
                    expected = (False, None) if selection is None else (True, None if selection == 0 else 'large-source-v1')
                    assert actual == expected and seen == [True]
                    settle_dialogs()
                    assert not dialogs()
                    check('native capacity ' + ('cancel' if selection is None else str(selection)), True)
                check('all modal windows destroyed', bool(owned_dialogs)
                      and all(not bool(dialog) for dialog in owned_dialogs) and not dialogs())
        finally:
            result['cleanup_phase'] = 'close frame and settle worker'
            frame.cancel_event.set()
            close_modals()
            if frame.working:
                wait_for(lambda: not frame.working, 'Closing native backup worker')
            settle_dialogs()
            executor = frame.executor
            frame.Close()
            wait_for(lambda: not bool(frame), 'Native backup frame did not close', seconds=10)
            # The operation is already settled. Join the now-idle shared worker
            # before the synthetic library is removed; the outer watchdog is
            # still active if an unexpected shutdown defect prevents joining.
            executor.shutdown(wait=True, cancel_futures=True)
            result.pop('cleanup_phase', None)
        if extended:
            check('frame destroyed after worker settlement', not bool(frame))
    if extended:
        check('synthetic temporary library removed', not root.exists())


def run_native(args, result, context):
    if not args.native or sys.platform != 'win32':
        raise RuntimeError('The native incremental backup gate requires actual Windows.')
    import wx
    if wx.Platform != '__WXMSW__':
        raise RuntimeError('The native incremental backup gate requires actual Windows wx.')
    result.update(python=sys.version, platform=platform.platform(), wx_version=wx.version())
    if context is not None:
        for name in SOURCE_MODULES:
            importlib.import_module(name)
        result['source_files_before'] = source_module_proof(context, SOURCE_MODULES)
    else:
        result['origins'] = _installed_origins(args.source_root)
    app = wx.App(False)
    # The source gate deliberately destroys a frame and opens another in the
    # same wx application. Do not exit the event loop on the first frame's close.
    app.SetExitOnFrameDelete(False)
    native_loop = wx.GUIEventLoop()
    activation = wx.EventLoopActivator(native_loop)
    languages = (args.language,) if args.language else (('en', 'uk') if args.source_only else ('en',))
    for language in languages:
        _exercise_language(app, native_loop, language, result, extended=args.source_only)
        app.ProcessPendingEvents()
        native_loop.ProcessIdle()
    if context is not None:
        names = [name for name in sys.modules if name == 'carr_library' or name.startswith('carr_library.')]
        result['source_files_after'] = source_module_proof(context, names)
        repeated = source_checkout(args.source_root, args.expected_source_commit)
        assert repeated['tree'] == context['tree']
        for name, record in result['source_files_before'].items():
            assert result['source_files_after'][name] == record


def _write_result(args, result):
    payload = (json.dumps(result, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(payload)
    sys.stdout.buffer.write(payload)
    sys.stdout.buffer.flush()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-root', type=Path, default=Path(__file__).resolve().parents[1] / 'src')
    parser.add_argument('--native', action='store_true')
    parser.add_argument('--source-only', action='store_true')
    parser.add_argument('--expected-source-commit')
    parser.add_argument('--language', choices=('en', 'uk'), help='Run one locale in isolation; default source gate still runs both.')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args(argv)
    if bool(args.expected_source_commit) != args.source_only:
        parser.error('--source-only and --expected-source-commit must be supplied together.')
    if args.language and not args.source_only:
        parser.error('--language requires --source-only.')
    result = {'schema': 'resonance-incremental-backup-native/2', 'status': 'FAIL', 'checks': [],
              'mode': 'source-only' if args.source_only else 'installed-wheel',
              'manual_nvda': 'NOT_RUN', 'physical_keyboard': 'NOT_RUN', 'physical_media': 'NOT_RUN',
              'power_loss': 'NOT_RUN', 'folder_picker': 'fixture selection; system picker not automated'}
    finished = Event()
    def watchdog():
        if not finished.wait(240):
            _write_result(args, dict(result, status='FAIL', error={
                'type': 'TimeoutError', 'message': 'Native backup probe exceeded its 240-second watchdog.'}))
            os._exit(124)
    Thread(target=watchdog, daemon=True, name='backup-native-watchdog').start()
    handle = None
    try:
        context = source_checkout(args.source_root, args.expected_source_commit) if args.source_only else None
        if context is not None:
            result.update(source_commit=context['commit'], source_tree=context['tree'],
                          script_sha256=context['script_sha256'], installed_package='NOT_RUN')
            sys.path.insert(0, str(context['source']))
            loaded = [name for name in sys.modules
                      if name == 'carr_library' or name.startswith('carr_library.')]
            source_module_proof(context, loaded)
        from carr_library.native_runtime import activate_bundled_runtime
        handle = activate_bundled_runtime()
        run_native(args, result, context)
        result['status'] = 'PASS'
        result.pop('active_language', None)
        result.pop('active_phase', None)
    except Exception as error:
        result['error'] = {'type': type(error).__name__, 'message': str(error),
                           'traceback': traceback.format_exc()}
    finally:
        if handle is not None:
            try:
                handle.close()
            except Exception as error:
                result['status'] = 'FAIL'
                result['cleanup_error'] = {'type': type(error).__name__, 'message': str(error)}
        finished.set()
        _write_result(args, result)
    return 0 if result['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
