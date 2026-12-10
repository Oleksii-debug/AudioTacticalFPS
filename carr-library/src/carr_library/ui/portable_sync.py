"""Keyboard-first portable snapshots without changing the open data folder.

The modeless window owns one worker. Passwords are operation arguments, never
window/controller state, and exception details never cross the worker boundary.
Listed history is untrusted; only an independently entered transfer code can
authorize inspection or restoration through SyncService.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Event
import os
import re


SCOPE = ('All libraries in this data folder, including archived libraries. '
         'Save open changes before publishing. Only data supported by the current '
         'backup format is included; inspect its warnings before restoring.')


class InputError(ValueError):
    """A fixed, nonsecret message safe to present to the user."""


def _path(value, label):
    if not isinstance(value, (str, Path)) or not str(value).strip():
        raise InputError(f'Enter the {label}.')
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise InputError(f'Choose an absolute local path for the {label}.')
    # Preserve a terminal symlink so the new-destination preflight can reject
    # it, including a dangling link. The service performs authoritative checks.
    return Path(os.path.abspath(path))


def _token(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-fA-F]{64}', value.strip()):
        raise InputError('Enter the complete 64-character transfer code obtained separately from the snapshot folder.')
    return value.strip().lower()


def _text(value, password=None):
    value = str(value)
    if password:
        value = value.replace(password, '[redacted]')
    return ''.join(char for char in value if char in '\n\t' or ord(char) >= 32)


def _redact(value, password):
    if isinstance(value, str):
        return _text(value, password)
    if isinstance(value, dict):
        return {key: _redact(item, password) for key, item in value.items()
                if key not in ('password', 'passphrase', 'secret', 'key')}
    if isinstance(value, (tuple, list)):
        return [_redact(item, password) for item in value]
    return value


def _failure(error):
    # Do not interpolate exception messages, paths, reprs or tracebacks: provider
    # and filesystem exceptions can contain a password supplied as an argument.
    if isinstance(error, FileExistsError):
        return 'The destination already exists. Choose a new folder; existing files were not approved for replacement.'
    if isinstance(error, FileNotFoundError):
        return 'A required folder or snapshot file is missing. Check the folder and refresh snapshot history.'
    if isinstance(error, PermissionError):
        return 'The operation could not access a required file. Check folder permissions and available storage.'
    if type(error).__name__ == 'CryptoUnavailable':
        return 'Password encryption is unavailable in this installation. No unencrypted fallback was requested.'
    if type(error).__name__ == 'SyncConflict':
        return ('The snapshot histories differ. Refresh and inspect the portable history; restore its '
                'verified snapshot into a new folder or publish to a separate empty snapshot folder.')
    return ('The operation could not be confirmed. Check the folder, transfer code and password. '
            'Check snapshot history or the restore destination before retrying: an output may already exist.')


@dataclass(frozen=True)
class _Outcome:
    value: object = None
    error: str | None = None
    cancelled: bool = False
    recovery: dict | None = None


def _recovery(error, password):
    from ..sync.service import SyncPublishedError, SyncRestoredError
    if isinstance(error, SyncPublishedError):
        return dict(kind='published', receipt=_redact(error.receipt, password))
    if isinstance(error, SyncRestoredError):
        return dict(kind='restored', destination=_text(error.destination, password),
                    token=_text(error.token, password))
    return None


class _Secret:
    """Release the only queued credential reference even when startup fails."""
    def __init__(self, value):
        self.value = value

    def take(self):
        value, self.value = self.value, None
        return value


class PortableSyncController:
    def __init__(self, frame, view, *, service=None, executor=None, dispatch=None):
        self.frame, self.view = frame, view
        self.tr = _sync_translator(frame)
        self.app = frame.library
        self.identity = self._identity()
        if service is None:
            from ..sync.service import SyncService
            service = SyncService(self.app)
        self.service = service
        self.executor = executor or ThreadPoolExecutor(max_workers=1, thread_name_prefix='portable-snapshot')
        if dispatch is None:
            import wx
            dispatch = wx.CallAfter
        self.dispatch = dispatch
        self.cancel_event = Event()
        self.alive, self.running, self.closing = True, False, False
        self.epoch = 0
        self.history, self.history_folder, self.expected_head = (), None, None
        self.inspection, self.inspected_input = None, None

    def _identity(self):
        app = self.frame.library
        return tuple(getattr(app, name, None) for name in ('root', 'database', 'assets_dir'))

    def _same_scope(self):
        return (self.alive and self.frame.library is self.app
                and self._identity() == self.identity and not getattr(self.frame, '_closing', False))

    def _cancelled(self):
        return self.cancel_event.is_set() or not self._same_scope()

    def _ready(self):
        if not self._same_scope():
            raise InputError('The open data folder changed. Close this window and open portable snapshots again.')
        if self.running or self.closing:
            raise InputError('Wait for the snapshot operation to finish, or cancel it.')

    def _error(self, error):
        if self.alive:
            self.view.report(self.tr(str(error) if isinstance(error, InputError) else _failure(error)), focus=True)

    def _clear_inspection(self):
        self.inspection, self.inspected_input = None, None
        if self.alive:
            self.view.show_preview('', verified=False)

    def inputs_changed(self, *, folder=False):
        if not self.alive:
            return
        self.epoch += 1
        self._clear_inspection()
        if folder:
            self.history, self.history_folder, self.expected_head = (), None, None
            self.view.show_history(())
        if self.running:
            self.cancel_event.set()
            self.view.report(self.tr('Inputs changed. Cancelling the previous operation; verify the current inputs again.'))

    def _status(self, epoch, message):
        if self._same_scope() and self.running and self.epoch == epoch and not self.cancel_event.is_set():
            self.view.report(_progress_text(message, self.tr))

    def _start(self, kind, operation, complete, password=None):
        self._ready()
        self._clear_inspection()
        self.running = True
        self.cancel_event.clear()
        self.epoch += 1
        epoch = self.epoch
        secret = _Secret(password)
        password = None
        self.view.set_busy(True)
        self.view.report(self.tr({'list': 'Loading unverified snapshot history…',
                          'publish': 'Publishing a snapshot of the current data folder…',
                          'inspect': 'Verifying the independently entered transfer code…',
                          'restore': 'Restoring into the new folder…'}[kind]), focus=True)

        def worker():
            credential = secret.take()
            try:
                if self._cancelled() or self.epoch != epoch:
                    return _Outcome(cancelled=True)

                def status(message):
                    safe = ' '.join(_text(message, credential).split())[:1000]
                    self.dispatch(self._status, epoch, safe)

                value = operation(credential, status)
                return _Outcome(value=_redact(value, credential))
            except Exception as error:
                return _Outcome(error=_failure(error), cancelled=(
                    self._cancelled() or isinstance(error, InterruptedError)),
                    recovery=_recovery(error, credential))
            finally:
                credential = None
                secret.take()

        def returned(future):
            try:
                outcome = future.result()
            except BaseException:
                # Future.result() re-raises worker exits, including SystemExit and
                # KeyboardInterrupt. Settle the modeless window on the UI thread
                # even if no normal worker outcome exists; never echo the exception.
                outcome = _Outcome(error='The snapshot worker stopped unexpectedly. Check history before retrying.')
            try:
                self.dispatch(self._complete, epoch, kind, outcome, complete)
            except RuntimeError:
                # A terminating wx application may no longer accept CallAfter.
                pass

        try:
            self.executor.submit(worker).add_done_callback(returned)
        except Exception:
            secret.take()
            self._complete(epoch, kind, _Outcome(error='The snapshot worker could not start.'), complete)

    def _complete(self, epoch, kind, outcome, complete):
        self.running = False
        if not self.alive:
            return
        if self.closing:
            self.dispose()
            self.view.close_window()
            return
        self.view.set_busy(False)
        if not self._same_scope() or self.epoch != epoch:
            self.view.report(self.tr('The data folder or inputs changed. Results were not displayed; check snapshot history before retrying.'), focus=True)
            return
        if outcome.recovery is not None:
            self.history_folder = None
            try:
                recovery = outcome.recovery
                if recovery['kind'] == 'published' and kind == 'publish':
                    receipt = recovery['receipt']
                    token = _token(receipt['token'])
                    if _token(receipt['id']) != token or receipt.get('head') != token:
                        raise ValueError('recovery receipt')
                    text = self.tr("Snapshot files were published, but local portable history was not saved.\nTransfer code: {token}\n\nKeep this code separately. Verify this snapshot and restore it into a new folder before publishing further changes.", token=token)
                elif recovery['kind'] == 'restored' and kind == 'restore':
                    token = _token(recovery['token'])
                    destination = _path(recovery['destination'], 'restored folder')
                    text = self.tr("A restored library exists, but its final completion check failed.\nDestination: {destination}\nTransfer code: {token}\n\nThe open data folder has not changed. Keep the code and inspect the restored folder before attempting another transfer.", destination=destination, token=token)
                else:
                    raise ValueError('recovery operation')
                self.view.show_preview(text, verified=False)
                self.view.report(self.tr('Output exists. Review the recovery receipt before retrying.'), focus=True)
            except Exception:
                self.view.report(self.tr('An output exists, but its recovery receipt could not be displayed. Check the snapshot folder or destination before retrying.'), focus=True)
            return
        if outcome.cancelled or (self.cancel_event.is_set() and kind in ('list', 'inspect')):
            self.view.report(self.tr('Operation cancelled. No verification preview was accepted; refresh history before retrying.'), focus=True)
            if kind == 'publish':
                self.history_folder = None
            return
        if outcome.error:
            if kind == 'publish':
                self.history_folder = None
            self.view.report(self.tr(outcome.error), focus=True)
            return
        try:
            complete(outcome.value)
            if self.cancel_event.is_set():
                self.view.report(self.tr('The operation completed before cancellation took effect. Review its receipt below.'), focus=True)
        except Exception:
            self._clear_inspection()
            self.history_folder = None
            self.view.report(self.tr('The operation returned an unsupported receipt. Verify the output before retrying.'), focus=True)

    def refresh(self, folder):
        try:
            self._ready()
            folder = _path(folder, 'snapshot folder')
            self.history, self.history_folder, self.expected_head = (), None, None
            self.view.show_history(())

            def complete(rows):
                if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                    raise ValueError('history shape')
                if rows and (any(type(row.get('head')) is not bool for row in rows)
                             or sum(row['head'] for row in rows) > 1):
                    raise ValueError('history head')
                ids = [_token(row['id']) for row in rows]
                if len(ids) != len(set(ids)):
                    raise ValueError('duplicate history')
                self.history = tuple(dict(row) for row in rows)
                self.history_folder = folder
                self.expected_head = next((row['id'] for row in rows if row['head']), None)
                self.view.show_history(tuple(history_label(row, self.tr) for row in rows))
                self.view.report(self.tr('{count} snapshot(s) listed. History is unverified; enter a separately obtained transfer code to verify or restore.', count=len(rows)))

            self._start('list', lambda password, status: self.service.list(folder), complete)
        except Exception as error:
            self._error(error)

    def publish(self, folder, label, *, password=None, confirmed=False):
        try:
            self._ready()
            folder = _path(folder, 'snapshot folder')
            if not confirmed:
                raise InputError('Confirm the complete data-folder backup scope before publishing.')
            if self.history_folder != folder:
                raise InputError('Refresh this snapshot folder before publishing, so history conflicts can be checked.')
            if not isinstance(label, str) or not 1 <= len(label.strip()) <= 200:
                raise InputError('Enter a snapshot label of 1 to 200 characters.')
            label, head = label.strip(), self.expected_head

            def complete(receipt):
                snapshot = _token(receipt['id'])
                token = _token(receipt['token'])
                if receipt.get('head') != snapshot or type(receipt.get('encrypted')) is not bool:
                    raise ValueError('publication receipt')
                self.expected_head = snapshot
                self.view.show_preview(self.tr("Snapshot published. Keep this transfer code separately from the snapshot folder.\nTransfer code: {token}\nSnapshot: {snapshot}\nEncrypted: {encrypted}\nScope: {scope}\n{receipt_message}",
                    token=token, snapshot=snapshot, encrypted=self.tr('Yes' if receipt['encrypted'] else 'No'),
                    scope=_scope_text(receipt, self.tr), receipt_message=_text(receipt.get('message', ''))), verified=False)
                self.view.report(self.tr('Snapshot published. Its transfer code is displayed for manual copying; nothing was placed on the clipboard.'), focus=True)

            self._start('publish', lambda secret, status: self.service.publish(folder, label, head,
                password=secret, cancelled=self._cancelled, content_cancelled=self._cancelled,
                on_status=status), complete, password)
        except Exception as error:
            self._error(error)
        finally:
            password = None

    def verify(self, folder, token, *, password=None):
        try:
            self._ready()
            folder, token = _path(folder, 'snapshot folder'), _token(token)

            def complete(receipt):
                if (not isinstance(receipt, dict) or receipt.get('verified') is not True
                        or receipt.get('restore_mode') != 'new-folder-only'
                        or _token(receipt['token']) != token or _token(receipt['id']) != token
                        or type(receipt.get('encrypted')) is not bool):
                    raise ValueError('inspection receipt')
                self.inspection, self.inspected_input = dict(receipt), (folder, token)
                self.view.show_preview(inspection_text(receipt, self.tr), verified=True)
                self.view.report(self.tr('Snapshot verified against the entered transfer code. Review its scope and warnings, then choose a new restore folder.'), focus=True)

            self._start('inspect', lambda secret, status: self.service.inspect(folder, token,
                password=secret, cancelled=self._cancelled, content_cancelled=self._cancelled,
                on_status=status), complete, password)
        except Exception as error:
            self._error(error)
        finally:
            password = None

    def restore_preview(self, folder, token, destination):
        self._ready()
        folder, token = _path(folder, 'snapshot folder'), _token(token)
        if self.inspection is None or self.inspected_input != (folder, token):
            raise InputError('Verify this snapshot folder and transfer code before restoring.')
        destination = _path(destination, 'new restore folder')
        if destination.exists() or destination.is_symlink():
            raise InputError('The restore folder already exists. Choose a new folder; existing content will not be replaced.')
        if not destination.parent.is_dir():
            raise InputError('The parent of the new restore folder must already exist.')
        resolved = destination.resolve(strict=False)
        if any(resolved.is_relative_to(root.resolve()) for root in (folder, Path(self.app.root))):
            raise InputError('Choose a restore folder outside the open data folder and snapshot folder.')
        return (inspection_text(self.inspection, self.tr) + self.tr("\n\nRestore destination: {destination}\nConflict check: this folder does not exist. The service checks again before publishing.\nThe current library data folder and open notebook will stay open.", destination=destination))

    def restore(self, folder, token, destination, *, password=None, confirmed=False):
        try:
            self.restore_preview(folder, token, destination)
            if not confirmed:
                raise InputError('Confirm the verified snapshot and new destination before restoring.')
            folder, token = _path(folder, 'snapshot folder'), _token(token)
            destination = _path(destination, 'new restore folder')

            def complete(receipt):
                if (receipt.get('verified') is not True or _token(receipt['token']) != token
                        or _path(receipt['destination'], 'restored folder') != destination):
                    raise ValueError('restore receipt')
                self.view.show_preview(self.tr("Restore completed and verified.\nDestination: {destination}\nTransfer code: {token}\nThe open data folder has not changed. Open the restored folder explicitly when ready.\n{receipt_message}", destination=destination, token=token,
                    receipt_message=_text(receipt.get('message', ''))), verified=False)
                self.view.report(self.tr('Restore completed into the new folder. The current library and notebook remain open.'), focus=True)

            self._start('restore', lambda secret, status: self.service.restore(folder, token, destination,
                password=secret, cancelled=self._cancelled, content_cancelled=self._cancelled,
                on_status=status), complete, password)
        except Exception as error:
            self._error(error)
        finally:
            password = None

    def cancel(self):
        if self.alive and self.running:
            self.cancel_event.set()
            self.view.report(self.tr('Cancellation requested. Waiting for the current safe stopping point…'), focus=True)

    def request_close(self):
        if self.running:
            self.closing = True
            self.cancel()
            return False
        return True

    def dispose(self):
        if not self.alive:
            return
        self.alive = False
        self.cancel_event.set()
        self.inspection, self.inspected_input = None, None
        self.executor.shutdown(wait=False, cancel_futures=False)


def _identity_text(message, **values):
    return message.format(**values) if values else message


def history_label(row, tr=_identity_text):
    encryption = {True: 'encrypted', False: 'unencrypted'}.get(row.get('encrypted'), 'encryption unknown')
    return ' | '.join(' '.join(_text(value).split()) for value in (
        row.get('label') or tr('Snapshot'), row.get('created_at', ''), row['id'], tr(encryption),
        tr('current head' if row.get('head') is True else 'not the current head'), tr('unverified history')))


def inspection_text(receipt, tr=_identity_text):
    libraries = '\n'.join('• ' + _text(name) for name in receipt.get('libraries', ())) or tr('(none listed)')
    warnings = '\n'.join('• ' + _text(item) for item in receipt.get('warnings', ())) or tr('None reported by this backup format.')
    return tr("Verified snapshot: {snapshot}\nScope: {scope}\nEncrypted: {encrypted}\nSchema version: {schema}\nFiles: {files}; bytes: {bytes}\nBackup checksum: {checksum}\n\nLibraries:\n{libraries}\n\nBackup warnings and exclusions:\n{warnings}\n\nRestore mode: new folder only. Existing data is never approved for replacement.",
              snapshot=receipt['id'], scope=_scope_text(receipt, tr),
              encrypted=tr('Yes' if receipt['encrypted'] else 'No'),
              schema=receipt.get('schema_version', tr('Unknown')), files=receipt.get('files', tr('Unknown')),
              bytes=receipt.get('bytes', tr('Unknown')), checksum=receipt.get('backup_checksum', tr('Unknown')),
              libraries=libraries, warnings=warnings)


_SYNC_DIALOG_UK = {
    'Snapshot password': 'Пароль знімка',
    'Enter a password of at least 12 characters and confirm it. Keep it separately; it cannot be recovered.': 'Введіть пароль щонайменше з 12 символів і підтвердьте його. Зберігайте пароль окремо: відновити його неможливо.',
    'Enter the snapshot password. It is used only for this operation.': 'Введіть пароль знімка. Він використовується лише для цієї операції.',
    'Leave blank for an unencrypted snapshot.': 'Для незашифрованого знімка залиште поле порожнім.',
    'Password': 'Пароль',
    'Confirm password': 'Підтвердження пароля',
    'Password for this operation only': 'Пароль лише для цієї операції',
    'Confirm password for this operation only': 'Підтвердження пароля лише для цієї операції',
    'Use 12 or more characters, at most 1024 UTF-8 bytes, and matching confirmation.': 'Введіть щонайменше 12 символів, не більше 1024 байтів UTF-8, та однакове підтвердження.',
    'Check the password': 'Перевірте пароль',
    'Enter the required snapshot password.': 'Введіть обов’язковий пароль знімка.',
    'Publish all saved libraries in this data folder?': 'Опублікувати всі збережені бібліотеки в цій папці даних?',
    'Restore the verified snapshot into a new folder?': 'Відновити перевірений знімок у нову папку?',
    'Choose a local snapshot folder': 'Виберіть локальну папку знімків',
    'Choose the parent; type a new folder name afterwards': 'Виберіть батьківську папку, потім введіть назву нової папки',
    'Yes': 'Так',
    'No': 'Ні',
    "All libraries in this data folder": "Усі бібліотеки в цій папці даних",
    "All libraries in the published data folder": "Усі бібліотеки в опублікованій папці даних",
    "Encrypting the checkpoint in private local staging.": "Шифрування контрольної точки у приватній локальній тимчасовій папці.",
    "Creating a checked backup of all libraries in this data folder.": "Створення перевіреної резервної копії всіх бібліотек у цій папці даних.",
    "Authenticating the existing encrypted transfer before resuming.": "Автентифікація наявного зашифрованого перенесення перед продовженням.",
    "Authenticating and decrypting the selected checkpoint locally.": "Локальна автентифікація та розшифрування вибраної контрольної точки.",
    "Verifying database, originals, citations and backup identities.": "Перевірка бази даних, оригіналів, цитат та ідентичності резервної копії.",
    "Restoring the checked checkpoint to the new data folder.": "Відновлення перевіреної контрольної точки в нову папку даних.",
    "Preparing portable snapshot: {done} of {total} entries.": "Підготовка переносного знімка: {done} із {total} записів.",
    "Checking portable snapshot: {done} of {total} files.": "Перевірка переносного знімка: {done} із {total} файлів.",
    "Publishing checkpoint: {done} of {total} bytes; {reused} verified chunks reused.": "Публікація контрольної точки: {done} із {total} байтів; повторно використано перевірених блоків: {reused}.",
    "Portable library snapshots": "Переносні знімки бібліотеки",
    "Data folder: {root}\n{scope}": "Папка даних: {root}\n{scope}",
    "All libraries in this data folder, including archived libraries. Save open changes before publishing. Only data supported by the current backup format is included; inspect its warnings before restoring.": "Усі бібліотеки в цій папці даних, зокрема архівовані. Збережіть відкриті зміни перед публікацією. Включено лише дані, підтримувані поточним форматом резервної копії; перевірте його попередження перед відновленням.",
    "Complete data-folder backup scope": "Повний обсяг резервної копії папки даних",
    "Snapshot folder (local portable history)": "Папка знімків (локальна історія перенесення)",
    "Choose snapshot folder…": "Вибрати папку знімків…",
    "Unverified snapshot history; the entered transfer code chooses the snapshot.": "Неперевірена історія знімків; знімок вибирається за введеним кодом перенесення.",
    "Unverified snapshot history": "Неперевірена історія знімків",
    "Label for a new snapshot": "Назва нового знімка",
    "Encrypt a new snapshot with an operation-only password": "Зашифрувати новий знімок паролем лише для цієї операції",
    "Transfer code obtained separately (64 hexadecimal characters)": "Код перенесення, отриманий окремо (64 шістнадцяткові символи)",
    "New restore folder (must not exist)": "Нова папка відновлення (не повинна існувати)",
    "Choose restore parent folder…": "Вибрати батьківську папку відновлення…",
    "Refresh history": "Оновити історію",
    "Publish snapshot…": "Опублікувати знімок…",
    "Verify code…": "Перевірити код…",
    "Restore to new folder…": "Відновити в нову папку…",
    "Cancel operation": "Скасувати операцію",
    "Close": "Закрити",
    "Verified preview or transfer receipt": "Перевірений попередній перегляд або квитанція перенесення",
    "Verified snapshot preview and transfer receipt": "Перевірений перегляд знімка та квитанція перенесення",
    "Portable snapshot operation status": "Стан операції перенесення знімка",
    "Choose a snapshot folder and refresh its history. No network service is used.": "Виберіть папку знімків та оновіть її історію. Мережеві служби не використовуються.",
    "Source: {root}\nSnapshot folder: {folder}\n\n{scope}": "Джерело: {root}\nПапка знімків: {folder}\n\n{scope}",
    "Inputs changed. Cancelling the previous operation; verify the current inputs again.": "Вхідні дані змінено. Попередню операцію скасовують; перевірте поточні дані знову.",
    "Loading unverified snapshot history…": "Завантаження неперевіреної історії знімків…",
    "Publishing a snapshot of the current data folder…": "Публікація знімка поточної папки даних…",
    "Verifying the independently entered transfer code…": "Перевірка введеного окремо коду перенесення…",
    "Restoring into the new folder…": "Відновлення в нову папку…",
    "The snapshot worker stopped unexpectedly. Check history before retrying.": "Обробник знімків несподівано зупинився. Перевірте історію перед повторною спробою.",
    "The snapshot worker could not start.": "Не вдалося запустити обробник знімків.",
    "The data folder or inputs changed. Results were not displayed; check snapshot history before retrying.": "Папка даних або вхідні дані змінилися. Результати не показано; перевірте історію знімків перед повторною спробою.",
    "Output exists. Review the recovery receipt before retrying.": "Результат існує. Перегляньте квитанцію відновлення перед повторною спробою.",
    "An output exists, but its recovery receipt could not be displayed. Check the snapshot folder or destination before retrying.": "Результат існує, але не вдалося показати квитанцію відновлення. Перевірте папку знімків або призначення перед повторною спробою.",
    "Operation cancelled. No verification preview was accepted; refresh history before retrying.": "Операцію скасовано. Перевірений перегляд не прийнято; оновіть історію перед повторною спробою.",
    "The operation completed before cancellation took effect. Review its receipt below.": "Операція завершилася до скасування. Перегляньте її квитанцію нижче.",
    "The operation returned an unsupported receipt. Verify the output before retrying.": "Операція повернула непідтримувану квитанцію. Перевірте результат перед повторною спробою.",
    "{count} snapshot(s) listed. History is unverified; enter a separately obtained transfer code to verify or restore.": "У списку знімків: {count}. Історію не перевірено; для перевірки або відновлення введіть код перенесення, отриманий окремо.",
    "Snapshot published. Its transfer code is displayed for manual copying; nothing was placed on the clipboard.": "Знімок опубліковано. Код перенесення показано для ручного копіювання; до буфера обміну нічого не додано.",
    "Snapshot verified against the entered transfer code. Review its scope and warnings, then choose a new restore folder.": "Знімок перевірено за введеним кодом перенесення. Перегляньте обсяг і попередження, а потім виберіть нову папку відновлення.",
    "Restore completed into the new folder. The current library and notebook remain open.": "Відновлення в нову папку завершено. Поточна бібліотека та нотатник залишаються відкритими.",
    "Cancellation requested. Waiting for the current safe stopping point…": "Надіслано запит на скасування. Очікування безпечної точки зупинки…",
    "The open data folder changed. Close this window and open portable snapshots again.": "Відкрита папка даних змінилася. Закрийте це вікно й знову відкрийте переносні знімки.",
    "Wait for the snapshot operation to finish, or cancel it.": "Дочекайтеся завершення операції зі знімком або скасуйте її.",
    "Enter the complete 64-character transfer code obtained separately from the snapshot folder.": "Введіть повний 64-символьний код перенесення, отриманий окремо від папки знімків.",
    "Confirm the complete data-folder backup scope before publishing.": "Підтвердьте повний обсяг резервної копії папки даних перед публікацією.",
    "Refresh this snapshot folder before publishing, so history conflicts can be checked.": "Оновіть цю папку знімків перед публікацією, щоб перевірити конфлікти історії.",
    "Enter a snapshot label of 1 to 200 characters.": "Введіть назву знімка від 1 до 200 символів.",
    "Verify this snapshot folder and transfer code before restoring.": "Перевірте цю папку знімків і код перенесення перед відновленням.",
    "The restore folder already exists. Choose a new folder; existing content will not be replaced.": "Папка відновлення вже існує. Виберіть нову папку; наявний вміст не буде замінено.",
    "The parent of the new restore folder must already exist.": "Батьківська папка нової папки відновлення має вже існувати.",
    "Choose a restore folder outside the open data folder and snapshot folder.": "Виберіть папку відновлення за межами відкритої папки даних і папки знімків.",
    "Confirm the verified snapshot and new destination before restoring.": "Підтвердьте перевірений знімок і нове призначення перед відновленням.",
    "Snapshot options changed while the dialog was open. Review them again.": "Параметри знімка змінилися, поки діалог був відкритий. Перевірте їх знову.",
    "The destination already exists. Choose a new folder; existing files were not approved for replacement.": "Призначення вже існує. Виберіть нову папку; заміну наявних файлів не дозволено.",
    "A required folder or snapshot file is missing. Check the folder and refresh snapshot history.": "Бракує необхідної папки або файла знімка. Перевірте папку та оновіть історію знімків.",
    "The operation could not access a required file. Check folder permissions and available storage.": "Не вдалося отримати доступ до необхідного файла. Перевірте дозволи папки та доступне місце.",
    "Password encryption is unavailable in this installation. No unencrypted fallback was requested.": "Шифрування паролем недоступне в цій інсталяції. Перехід до незашифрованого режиму не запитано.",
    "The snapshot histories differ. Refresh and inspect the portable history; restore its verified snapshot into a new folder or publish to a separate empty snapshot folder.": "Історії знімків відрізняються. Оновіть та перевірте історію перенесення; відновіть її перевірений знімок у нову папку або опублікуйте в окрему порожню папку знімків.",
    "The operation could not be confirmed. Check the folder, transfer code and password. Check snapshot history or the restore destination before retrying: an output may already exist.": "Не вдалося підтвердити операцію. Перевірте папку, код перенесення та пароль. Перед повторною спробою перевірте історію знімків або призначення відновлення: результат уже може існувати.",
    "The previous snapshot operation is stopping. Open portable snapshots again when it finishes.": "Попередня операція зі знімком зупиняється. Відкрийте переносні знімки знову після її завершення.",
    "The portable snapshot window could not open. Check this installation before retrying.": "Не вдалося відкрити вікно переносних знімків. Перевірте цю інсталяцію перед повторною спробою.",
    "Enter the snapshot folder.": "Введіть папку знімків.",
    "Enter the new restore folder.": "Введіть нову папку відновлення.",
    "Enter the restored folder.": "Введіть відновлену папку.",
    "Choose an absolute local path for the snapshot folder.": "Виберіть абсолютний локальний шлях до папки знімків.",
    "Choose an absolute local path for the new restore folder.": "Виберіть абсолютний локальний шлях до нової папки відновлення.",
    "Choose an absolute local path for the restored folder.": "Виберіть абсолютний локальний шлях до відновленої папки.",
    "Snapshot": "Знімок",
    "encrypted": "зашифровано",
    "unencrypted": "не зашифровано",
    "encryption unknown": "шифрування невідоме",
    "current head": "поточний останній знімок",
    "not the current head": "не поточний останній знімок",
    "unverified history": "неперевірена історія",
    "(none listed)": "(у списку немає)",
    "None reported by this backup format.": "Цей формат резервної копії не повідомив попереджень.",
    "Unknown": "Невідомо",
    "Verified snapshot: {snapshot}\nScope: {scope}\nEncrypted: {encrypted}\nSchema version: {schema}\nFiles: {files}; bytes: {bytes}\nBackup checksum: {checksum}\n\nLibraries:\n{libraries}\n\nBackup warnings and exclusions:\n{warnings}\n\nRestore mode: new folder only. Existing data is never approved for replacement.": "Перевірений знімок: {snapshot}\nОбсяг: {scope}\nЗашифровано: {encrypted}\nВерсія схеми: {schema}\nФайлів: {files}; байтів: {bytes}\nКонтрольна сума резервної копії: {checksum}\n\nБібліотеки:\n{libraries}\n\nПопередження та винятки резервної копії:\n{warnings}\n\nРежим відновлення: лише нова папка. Заміна наявних даних ніколи не дозволяється.",
    "\n\nRestore destination: {destination}\nConflict check: this folder does not exist. The service checks again before publishing.\nThe current library data folder and open notebook will stay open.": "\n\nПризначення відновлення: {destination}\nПеревірка конфлікту: ця папка не існує. Служба перевірить це знову перед публікацією.\nПоточна папка даних бібліотеки й відкритий нотатник залишаться відкритими.",
    "Snapshot published. Keep this transfer code separately from the snapshot folder.\nTransfer code: {token}\nSnapshot: {snapshot}\nEncrypted: {encrypted}\nScope: {scope}\n{receipt_message}": "Знімок опубліковано. Зберігайте цей код перенесення окремо від папки знімків.\nКод перенесення: {token}\nЗнімок: {snapshot}\nЗашифровано: {encrypted}\nОбсяг: {scope}\n{receipt_message}",
    "Restore completed and verified.\nDestination: {destination}\nTransfer code: {token}\nThe open data folder has not changed. Open the restored folder explicitly when ready.\n{receipt_message}": "Відновлення завершено й перевірено.\nПризначення: {destination}\nКод перенесення: {token}\nВідкрита папка даних не змінилася. Коли будете готові, відкрийте відновлену папку явно.\n{receipt_message}",
    "Snapshot files were published, but local portable history was not saved.\nTransfer code: {token}\n\nKeep this code separately. Verify this snapshot and restore it into a new folder before publishing further changes.": "Файли знімка опубліковано, але локальну історію перенесення не збережено.\nКод перенесення: {token}\n\nЗберігайте цей код окремо. Перевірте знімок і відновіть його в нову папку перед публікацією подальших змін.",
    "A restored library exists, but its final completion check failed.\nDestination: {destination}\nTransfer code: {token}\n\nThe open data folder has not changed. Keep the code and inspect the restored folder before attempting another transfer.": "Відновлена бібліотека існує, але її кінцева перевірка не пройшла.\nПризначення: {destination}\nКод перенесення: {token}\n\nВідкрита папка даних не змінилася. Зберігайте код і перевірте відновлену папку перед наступною спробою перенесення.",
}


def _progress_text(message, tr):
    # Only the existing fixed progress protocol is formatted. Unexpected provider
    # diagnostics have already been redacted; never interpret their braces.
    for pattern, template in (
        (r'Preparing portable snapshot: (?P<done>[0-9]+) of (?P<total>[0-9]+) entries\.',
         'Preparing portable snapshot: {done} of {total} entries.'),
        (r'Checking portable snapshot: (?P<done>[0-9]+) of (?P<total>[0-9]+) files\.',
         'Checking portable snapshot: {done} of {total} files.'),
        (r'Publishing checkpoint: (?P<done>[0-9]+) of (?P<total>[0-9]+) bytes; (?P<reused>[0-9]+) verified chunks reused\.',
         'Publishing checkpoint: {done} of {total} bytes; {reused} verified chunks reused.'),
    ):
        match = re.fullmatch(pattern, message)
        if match:
            return tr(template, **match.groupdict())
    return tr(message)


def _scope_text(receipt, tr):
    scope = _text(receipt.get('scope', SCOPE))
    if scope in (SCOPE, 'All libraries in this data folder', 'All libraries in the published data folder'):
        return tr(scope)
    return scope


def _sync_translator(parent):
    from .studio_dialog_language import dialog_translator
    return dialog_translator(parent, _SYNC_DIALOG_UK)




class NativeSyncDialogs:
    def password(self, parent, *, publish=False, required=False):
        import wx
        from .studio_dialog_language import dialog_translator
        from .research_actions import localize_dialog_buttons

        tr = dialog_translator(parent, _SYNC_DIALOG_UK)
        dialog = wx.Dialog(parent, title=tr('Snapshot password'), size=(560, 300))
        fields = []
        try:
            layout = wx.BoxSizer(wx.VERTICAL)
            instruction = (tr('Enter a password of at least 12 characters and confirm it. Keep it separately; it cannot be recovered.')
                           if publish else tr('Enter the snapshot password. It is used only for this operation.') +
                           ('' if required else ' ' + tr('Leave blank for an unencrypted snapshot.')))
            label = wx.StaticText(dialog, label=instruction)
            label.Wrap(510)
            layout.Add(label, 0, wx.EXPAND | wx.ALL, 10)
            for caption in (('Password', 'Confirm password') if publish else ('Password',)):
                layout.Add(wx.StaticText(dialog, label=tr(caption)), 0, wx.LEFT | wx.TOP, 10)
                field = wx.TextCtrl(dialog, style=wx.TE_PASSWORD)
                field.SetName(tr(caption + ' for this operation only'))
                layout.Add(field, 0, wx.EXPAND | wx.ALL, 10)
                fields.append(field)
            layout.Add(dialog.CreateStdDialogButtonSizer(wx.OK | wx.CANCEL), 0, wx.ALIGN_RIGHT | wx.ALL, 10)
            dialog.SetSizer(layout)
            if tr('Snapshot password') != 'Snapshot password':
                localize_dialog_buttons(dialog, parent, wx)
            dialog.SetAffirmativeId(wx.ID_OK)
            dialog.SetEscapeId(wx.ID_CANCEL)
            fields[0].SetFocus()
            while dialog.ShowModal() == wx.ID_OK:
                password = fields[0].GetValue()
                if publish and (len(password) < 12 or len(password.encode('utf-8')) > 1024
                                or password != fields[1].GetValue()):
                    wx.MessageBox(tr('Use 12 or more characters, at most 1024 UTF-8 bytes, and matching confirmation.'),
                                  tr('Check the password'), wx.OK | wx.ICON_INFORMATION, dialog)
                    password = None
                    fields[0].SetFocus()
                    continue
                if required and not password:
                    wx.MessageBox(tr('Enter the required snapshot password.'),
                                  tr('Check the password'), wx.OK | wx.ICON_INFORMATION, dialog)
                    fields[0].SetFocus()
                    continue
                return True, password or None
            return False, None
        finally:
            for field in fields:
                try:
                    field.ChangeValue('')
                except RuntimeError:
                    pass
            try:
                dialog.Destroy()
            except RuntimeError:
                pass

    def confirm(self, parent, title, message):
        import wx
        from .studio_dialog_language import dialog_translator

        tr = dialog_translator(parent, _SYNC_DIALOG_UK)
        dialog = wx.MessageDialog(parent, message, tr(title), wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION)
        try:
            if tr('Yes') != 'Yes':
                dialog.SetYesNoLabels(tr('Yes'), tr('No'))
            return dialog.ShowModal() == wx.ID_YES
        finally:
            dialog.Destroy()

    def folder(self, parent, title):
        import wx
        from .studio_dialog_language import dialog_translator

        tr = dialog_translator(parent, _SYNC_DIALOG_UK)
        dialog = wx.DirDialog(parent, tr(title))
        try:
            return dialog.GetPath() if dialog.ShowModal() == wx.ID_OK else None
        finally:
            dialog.Destroy()


class NativePortableSync:
    def __init__(self, frame, *, on_closed=lambda window: None, dialogs=None, service=None):
        import wx
        self.frame, self.dialogs, self.on_closed = frame, dialogs or NativeSyncDialogs(), on_closed
        tr = _sync_translator(frame)
        self.return_focus = wx.Window.FindFocus()
        self.window = wx.Dialog(frame, title=tr('Portable library snapshots'), size=(880, 800),
                                style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
        # Keep this modeless operation and its modal confirmations in one locale.
        # A newly opened window captures the frame's new interface language.
        self.window.ui_language = getattr(frame, 'ui_language', 'en')
        self._window_alive, self._notified = True, False
        self.window.SetMinSize((660, 650))
        layout = wx.BoxSizer(wx.VERTICAL)
        layout.Add(wx.StaticText(self.window, label=tr('Complete data-folder backup scope')),
                   0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        scope = wx.TextCtrl(self.window, value=tr('Data folder: {root}\n{scope}', root=frame.library.root, scope=tr(SCOPE)),
                            style=wx.TE_MULTILINE | wx.TE_READONLY)
        scope.SetName(tr('Complete data-folder backup scope'))
        layout.Add(scope, 0, wx.EXPAND | wx.ALL, 8)
        self.folder = self._field(layout, tr('Snapshot folder (local portable history)'))
        self.browse = wx.Button(self.window, label=tr('Choose snapshot folder…'))
        self.browse.SetName(tr('Choose snapshot folder…'))
        self.browse.Bind(wx.EVT_BUTTON, self._browse)
        layout.Add(self.browse, 0, wx.LEFT | wx.BOTTOM, 8)
        layout.Add(wx.StaticText(self.window, label=tr('Unverified snapshot history; the entered transfer code chooses the snapshot.')),
                   0, wx.LEFT | wx.RIGHT, 8)
        self.history = wx.ListBox(self.window, size=(-1, 85))
        self.history.SetName(tr('Unverified snapshot history'))
        layout.Add(self.history, 1, wx.EXPAND | wx.ALL, 8)
        self.label = self._field(layout, tr('Label for a new snapshot'))
        self.encrypt = wx.CheckBox(self.window, label=tr('Encrypt a new snapshot with an operation-only password'))
        self.encrypt.SetName(tr('Encrypt a new snapshot with an operation-only password'))
        layout.Add(self.encrypt, 0, wx.EXPAND | wx.LEFT | wx.RIGHT, 8)
        self.token = self._field(layout, tr('Transfer code obtained separately (64 hexadecimal characters)'))
        self.destination = self._field(layout, tr('New restore folder (must not exist)'))
        self.parent_button = wx.Button(self.window, label=tr('Choose restore parent folder…'))
        self.parent_button.SetName(tr('Choose restore parent folder…'))
        self.parent_button.Bind(wx.EVT_BUTTON, self._destination_parent)
        layout.Add(self.parent_button, 0, wx.LEFT | wx.BOTTOM, 8)
        buttons = wx.GridSizer(cols=3, vgap=6, hgap=6)
        self.refresh_button = self._button(buttons, tr('Refresh history'), self._refresh)
        self.publish_button = self._button(buttons, tr('Publish snapshot…'), self._publish)
        self.verify_button = self._button(buttons, tr('Verify code…'), self._verify)
        self.restore_button = self._button(buttons, tr('Restore to new folder…'), self._restore)
        self.cancel_button = self._button(buttons, tr('Cancel operation'), lambda event: self.controller.cancel())
        self.close_button = self._button(buttons, tr('Close'), self._close, wx.ID_CLOSE)
        layout.Add(buttons, 0, wx.EXPAND | wx.ALL, 8)
        layout.Add(wx.StaticText(self.window, label=tr('Verified snapshot preview and transfer receipt')), 0, wx.LEFT | wx.RIGHT, 8)
        self.preview = wx.TextCtrl(self.window, style=wx.TE_MULTILINE | wx.TE_READONLY)
        self.preview.SetName(tr('Verified snapshot preview and transfer receipt'))
        layout.Add(self.preview, 2, wx.EXPAND | wx.ALL, 8)
        layout.Add(wx.StaticText(self.window, label=tr('Portable snapshot operation status')),
                   0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        self.status = wx.TextCtrl(self.window, style=wx.TE_MULTILINE | wx.TE_READONLY, size=(-1, 58))
        self.status.SetName(tr('Portable snapshot operation status'))
        layout.Add(self.status, 0, wx.EXPAND | wx.ALL, 8)
        self.window.SetSizer(layout)
        self.window.SetEscapeId(wx.ID_CLOSE)
        self.window.Bind(wx.EVT_CLOSE, self._close)
        self.window.Bind(wx.EVT_WINDOW_DESTROY, self._destroyed)
        self.controller = None
        try:
            self.controller = PortableSyncController(frame, self, service=service)
        except Exception:
            self._window_alive = False
            self.window.Destroy()
            raise
        self.folder.Bind(wx.EVT_TEXT, lambda event: self.controller.inputs_changed(folder=True))
        self.token.Bind(wx.EVT_TEXT, lambda event: self.controller.inputs_changed())
        self.set_busy(False)
        self.report(tr('Choose a snapshot folder and refresh its history. No network service is used.'))

    def _field(self, layout, label):
        import wx
        layout.Add(wx.StaticText(self.window, label=label), 0, wx.LEFT | wx.RIGHT | wx.TOP, 8)
        field = wx.TextCtrl(self.window)
        field.SetName(label)
        layout.Add(field, 0, wx.EXPAND | wx.LEFT | wx.RIGHT | wx.BOTTOM, 8)
        return field

    def _button(self, layout, label, handler, identifier=-1):
        import wx
        button = wx.Button(self.window, id=identifier, label=label)
        button.SetName(label)
        button.Bind(wx.EVT_BUTTON, handler)
        layout.Add(button, 0, wx.EXPAND)
        return button

    def show(self):
        if self._window_alive:
            self.window.Show()
            self.window.Raise()
            self.folder.SetFocus()

    def _browse(self, event=None):
        path = self.dialogs.folder(self.window, 'Choose a local snapshot folder')
        if self._window_alive and path is not None:
            self.folder.SetValue(path)
            self.folder.SetFocus()

    def _destination_parent(self, event=None):
        path = self.dialogs.folder(self.window, 'Choose the parent; type a new folder name afterwards')
        if self._window_alive and path is not None:
            self.destination.SetValue(str(Path(path) / 'Restored library'))
            self.destination.SetFocus()

    def _refresh(self, event=None):
        if self._window_alive:
            self.controller.refresh(self.folder.GetValue())

    def _same_inputs(self, expected):
        if not self._window_alive:
            return False
        self.controller._ready()
        if any(control.GetValue() != value for control, value in expected):
            raise InputError('Snapshot options changed while the dialog was open. Review them again.')
        return True

    def _publish(self, event=None):
        if not self._window_alive:
            return
        password = None
        try:
            folder, label = self.folder.GetValue(), self.label.GetValue()
            encrypted = self.encrypt.GetValue()
            expected = ((self.folder, folder), (self.label, label), (self.encrypt, encrypted))
            self.controller._ready()
            if self.controller.history_folder != _path(folder, 'snapshot folder'):
                raise InputError('Refresh this snapshot folder before publishing, so history conflicts can be checked.')
            confirmed = self.dialogs.confirm(self.window, 'Publish all saved libraries in this data folder?',
                self.controller.tr('Source: {root}\nSnapshot folder: {folder}\n\n{scope}', root=self.controller.app.root, folder=folder, scope=self.controller.tr(SCOPE)))
            if not confirmed or not self._same_inputs(expected):
                return
            accepted, password = (self.dialogs.password(self.window, publish=True)
                                  if encrypted else (True, None))
            if accepted and self._same_inputs(expected):
                self.controller.publish(folder, label, password=password, confirmed=True)
        except Exception as error:
            self.controller._error(error)
        finally:
            password = None

    def _verify(self, event=None):
        if not self._window_alive:
            return
        password = None
        try:
            folder, token = self.folder.GetValue(), self.token.GetValue()
            self.controller._ready()
            _path(folder, 'snapshot folder')
            _token(token)
            accepted, password = self.dialogs.password(self.window)
            if accepted and self._same_inputs(((self.folder, folder), (self.token, token))):
                self.controller.verify(folder, token, password=password)
        except Exception as error:
            self.controller._error(error)
        finally:
            password = None

    def _restore(self, event=None):
        if not self._window_alive:
            return
        folder, token, destination = (field.GetValue() for field in (self.folder, self.token, self.destination))
        try:
            preview = self.controller.restore_preview(folder, token, destination)
            encrypted = self.controller.inspection['encrypted']
            if not self.dialogs.confirm(self.window, 'Restore the verified snapshot into a new folder?', preview):
                return
            expected = ((self.folder, folder), (self.token, token), (self.destination, destination))
            if not self._same_inputs(expected):
                return
            accepted, password = (self.dialogs.password(self.window, required=True)
                                  if encrypted else (True, None))
            try:
                if accepted and self._same_inputs(expected):
                    self.controller.restore(folder, token, destination, password=password, confirmed=True)
            finally:
                password = None
        except Exception as error:
            self.controller._error(error)

    def set_busy(self, busy):
        if not self._window_alive:
            return
        states = [(control, not busy) for control in (
            self.folder, self.browse, self.history, self.label, self.encrypt, self.token,
            self.destination, self.parent_button, self.refresh_button, self.publish_button,
            self.verify_button)]
        states.extend(((self.restore_button, not busy and self.controller.inspection is not None),
                       (self.cancel_button, busy)))
        losing_focus = any(not enabled and control.HasFocus() for control, enabled in states)
        for control, enabled in states:
            if enabled:
                control.Enable(True)
        if losing_focus:
            self.status.SetFocus()
        for control, enabled in states:
            if not enabled:
                control.Enable(False)

    def show_history(self, rows):
        if self._window_alive:
            self.history.Set(list(rows))

    def show_preview(self, text, *, verified):
        if self._window_alive:
            self.preview.ChangeValue(text)
            enabled = verified and not self.controller.running
            if not enabled and self.restore_button.HasFocus():
                self.status.SetFocus()
            self.restore_button.Enable(enabled)

    def report(self, text, *, focus=False):
        if self._window_alive:
            self.status.ChangeValue(text)
            if focus:
                self.status.SetFocus()

    def _close(self, event=None):
        if not self._window_alive:
            return
        if self.controller.request_close():
            self.close_window()
        elif event is not None and hasattr(event, 'CanVeto'):
            if event.CanVeto():
                event.Veto()
            else:
                self.close_window()

    def close_window(self):
        self.controller.dispose()
        if self._window_alive:
            self._window_alive = False
            self.window.Destroy()
        self._notify_closed()

    def _notify_closed(self):
        if not self._notified:
            self._notified = True
            self.on_closed(self)
            frame = getattr(self, 'frame', None)
            if frame is not None and not getattr(frame, '_closing', False):
                try:
                    target = getattr(self, 'return_focus', None)
                    if not target or target.IsBeingDeleted():
                        target = getattr(frame, 'choice', None)
                    if target and not target.IsBeingDeleted():
                        target.SetFocus()
                except RuntimeError:
                    # The parent or old notebook may have been destroyed too.
                    pass

    def _destroyed(self, event):
        if event.GetEventObject() is self.window:
            self._window_alive = False
            if self.controller is not None:
                self.controller.dispose()
            self._notify_closed()
        event.Skip()


class PortableSyncActions:
    def __init__(self, frame):
        self.frame, self.window = frame, None

    def open(self, event=None):
        if getattr(self.frame, '_closing', False):
            return
        if self.window is not None and self.window._window_alive:
            if self.window.controller._same_scope():
                self.window.show()
                return
            if not self.window.controller.request_close():
                self.frame.report(_sync_translator(self.frame)('The previous snapshot operation is stopping. Open portable snapshots again when it finishes.'))
                return
            self.window.close_window()
        try:
            self.window = NativePortableSync(self.frame, on_closed=self._closed)
            self.window.show()
        except Exception:
            self.frame.report(_sync_translator(self.frame)('The portable snapshot window could not open. Check this installation before retrying.'))

    def _closed(self, window):
        if self.window is window:
            self.window = None


def install_portable_sync_actions(frame):
    import wx
    from .command_registry import CommandSpec
    from .keyboard_settings import register_menu_command
    if getattr(frame, 'portable_sync_actions', None) is not None:
        return frame.portable_sync_actions
    for index in range(frame.menu_bar.GetMenuCount()):
        if frame.menu_bar.GetMenuLabel(index).replace('&', '') == 'Library':
            actions = PortableSyncActions(frame)
            menu = frame.menu_bar.GetMenu(index)
            item = menu.Append(wx.ID_ANY, 'Portable snapshots and transfer…')
            frame.Bind(wx.EVT_MENU, actions.open, item)
            register_menu_command(frame,
                CommandSpec('library.portable_snapshots', 'Portable snapshots and transfer', 'main'), item)
            frame.portable_sync_actions = actions
            return actions
    raise ValueError('The Library menu is required for portable snapshots.')
