"""Crash-safe local checkpoints and content-addressed audio cache."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import stat
import sys
import tempfile
import uuid

from ..native_file_metadata import identity_timestamp_ns
from .paths import filename_component


class RenderCancelled(RuntimeError):
    """The current step stopped; previously sealed chunks remain reusable."""


def check_cancelled(cancelled):
    if cancelled():
        raise RenderCancelled('Audio production cancelled. Completed chunks are retained for resume.')


def _windows_drive_type(anchor):
    drive_type = ctypes.WinDLL('kernel32', use_last_error=True).GetDriveTypeW
    drive_type.argtypes, drive_type.restype = [ctypes.c_wchar_p], ctypes.c_uint
    return drive_type(str(anchor))


def checked_directory(path, *, create=False):
    if str(path).startswith(('\\\\', '//')):
        raise ValueError('Audio projects must use local paths, without network shares.')
    path = Path(path).absolute()
    if str(path).startswith(('\\\\', '//')) or any(':' in part for part in path.parts[1:]):
        raise ValueError('Audio projects must use local paths, without network shares or alternate streams.')
    for name in path.parts[1:]:
        filename_component(name)
    if sys.platform == 'win32' and _windows_drive_type(path.anchor) == 4:
        raise ValueError('Audio projects must use local paths, without mapped network drives.')
    for parent in (*reversed(path.parents), path):
        if parent.is_symlink():
            raise ValueError('Audio project paths cannot contain symbolic links.')
        if parent.exists() and getattr(parent.lstat(), 'st_file_attributes', 0) & 0x400:
            raise ValueError('Audio project paths cannot contain reparse points.')
        if parent.exists() and not parent.is_dir():
            raise ValueError('Expected a project directory.')
    if create:
        path.mkdir(parents=True, exist_ok=True)
    if not path.is_dir():
        raise ValueError('The project directory does not exist.')
    return path.resolve()


def regular_file(path):
    path = Path(path)
    filename_component(path.name)
    checked_directory(path.parent)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or path.is_symlink() or getattr(info, 'st_file_attributes', 0) & 0x400:
        raise ValueError('Expected a regular local audio file.')
    return info


def file_identity(info):
    """Bind validation to the bytes inspected, including same-size replacements."""
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, identity_timestamp_ns(info))


@contextmanager
def verified_reader(path, *, expected_identity=None, expected_change_time=None):
    from ..native_file_metadata import stream_change_time
    before = file_identity(regular_file(path))
    if expected_identity is not None and before != expected_identity:
        raise RuntimeError('An audio input changed after it was validated. Restart the production.')
    with _close_stage_resource(_open_payload_file(Path(path)), label='Payload reader') as stream:
        if file_identity(os.fstat(stream.fileno())) != before:
            raise RuntimeError('An audio input changed while it was being opened.')
        native_before = stream_change_time(stream)
        if expected_change_time is not None and native_before != expected_change_time:
            raise RuntimeError('An audio input changed before its content was opened.')
        yield stream
        if (stream_change_time(stream) != native_before
                or file_identity(os.fstat(stream.fileno())) != before
                or file_identity(regular_file(path)) != before):
            raise RuntimeError('An audio input changed while it was being read. Restart the production.')


def sha256_file(path, *, cancelled=lambda: False, expected_identity=None, expected_change_time=None):
    check_cancelled(cancelled)
    with verified_reader(path, expected_identity=expected_identity,
                         expected_change_time=expected_change_time) as stream:
        # A later fstat must not enlarge an already admitted read allowance.
        size = expected_identity[2] if expected_identity is not None else os.fstat(stream.fileno()).st_size
        result = _sha256_stream(stream, size, cancelled=cancelled)
    check_cancelled(cancelled)
    return result


def _sha256_stream(stream, size, *, cancelled=lambda: False):
    """Hash exactly the admitted bytes, with a single trailing-byte sentinel."""
    if type(size) is not int or size < 0:
        raise ValueError('Invalid audio input byte allowance.')
    result = hashlib.sha256()
    remaining = size
    while remaining:
        check_cancelled(cancelled)
        block = stream.read(min(1024 * 1024, remaining))
        if not block:
            raise RuntimeError('An audio input was truncated during verification.')
        result.update(block)
        remaining -= len(block)
    # Preserve the primary Stop at the old post-payload boundary before any
    # newly introduced EOF probe can fail or block.
    check_cancelled(cancelled)
    if stream.read(1):
        raise RuntimeError('An audio input changed size during verification.')
    check_cancelled(cancelled)
    return result.hexdigest()


def _windows_descriptor(path, access, *, directory=False, share=0x7):
    """Own one noninheritable native descriptor without following a reparse point."""
    import ctypes
    from ctypes import wintypes
    import msvcrt

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                       ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    close = kernel.CloseHandle
    close.argtypes, close.restype = (wintypes.HANDLE,), wintypes.BOOL
    flags = 0x00200000 | (0x02000000 if directory else 0)
    handle = create(str(path), access, share, None, 3, flags, None)
    if handle == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        descriptor = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        close(handle)
        raise
    try:
        os.set_inheritable(descriptor, False)
        return descriptor
    except BaseException:
        with _close_stage_resource(descriptor, label='Windows native descriptor', close=os.close):
            raise


def _open_posix_regular(path):
    """Reject a substituted FIFO or symlink without blocking during open."""
    flags = os.O_RDONLY | os.O_NONBLOCK | getattr(os, 'O_NOFOLLOW', 0)
    descriptor = os.open(path, flags)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise ValueError('Expected a regular local audio file.')
        return os.fdopen(descriptor, 'rb')
    except BaseException:
        with _close_stage_resource(descriptor, label='POSIX input descriptor', close=os.close):
            raise


def _open_json_file(path):
    """Share deletion with the atomic publisher while retaining one snapshot."""
    if os.name != 'nt':
        return _open_posix_regular(path)
    # GENERIC_READ; FILE_SHARE_READ | WRITE | DELETE. No write/delete access.
    descriptor = _windows_descriptor(path, 0x80000000)
    try:
        return os.fdopen(descriptor, 'rb')
    except BaseException:
        with _close_stage_resource(descriptor, label='JSON input descriptor', close=os.close):
            raise


def _open_payload_file(path):
    """Hold immutable audio bytes against Windows writers and renames.

    Native metadata alone cannot prove that a same-size write did not occur:
    filesystem timestamps may be deferred or have insufficient resolution.
    Keep ordinary shared readers, but refuse existing and subsequent writers
    for the complete validation/read interval. JSON snapshots intentionally use
    their separate atomic-publication sharing contract above.
    """
    if os.name != 'nt':
        return _open_posix_regular(path)
    descriptor = _windows_descriptor(path, 0x80000000, share=0x1)
    try:
        return os.fdopen(descriptor, 'rb')
    except BaseException:
        with _close_stage_resource(descriptor, label='Payload input descriptor', close=os.close):
            raise


def read_json_bytes(path, *, limit=65536):
    """Retain one bounded mutable JSON snapshot while atomic writers may publish.

    Callers choose their own strict decoder. Immutable payloads and exact-path
    approvals must keep verified_reader or their current identity checks.
    """
    if type(limit) is not int or limit < 1:
        raise ValueError('Invalid checkpoint size limit.')
    path = Path(path)
    # Atomic state writers may replace the name while this reader retains a
    # complete prior snapshot. Audio payload readers keep their stricter
    # verified_reader path/identity contract.
    for _ in range(8):
        before = regular_file(path)
        if before.st_nlink != 1:
            raise ValueError('JSON state cannot have hard-link aliases.')
        if before.st_size > limit:
            raise ValueError('Audio project manifest is too large.')
        with _close_stage_resource(_open_json_file(path), label='JSON snapshot reader') as stream:
            opened = os.fstat(stream.fileno())
            if (not stat.S_ISREG(opened.st_mode) or opened.st_nlink > 1
                    or getattr(opened, 'st_file_attributes', 0) & 0x400):
                raise ValueError('JSON state must be a regular local file without links.')
            if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
                continue
            # Recheck all path components before consuming the bound handle;
            # a normal atomic replacement may now have a different inode.
            if regular_file(path).st_nlink != 1:
                raise ValueError('JSON state cannot have hard-link aliases.')
            if opened.st_size > limit:
                raise ValueError('Audio project manifest is too large.')
            data = stream.read(opened.st_size + 1)
            if len(data) > limit:
                raise ValueError('Audio project manifest is too large.')
            after = os.fstat(stream.fileno())
            if (not stat.S_ISREG(after.st_mode) or after.st_nlink > 1
                    or getattr(after, 'st_file_attributes', 0) & 0x400):
                raise ValueError('JSON state must be a regular local file without links.')
            if (len(data) != opened.st_size
                    or (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
                    != (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns)
                    or (after.st_nlink == opened.st_nlink and after.st_ctime_ns != opened.st_ctime_ns)):
                raise ValueError('JSON state changed in place while reading; retry the operation.')
        break
    else:
        raise ValueError('JSON state changed repeatedly while opening; retry the operation.')

    return data


def read_json(path, *, limit=65536):
    """Read at most the declared budget, rejecting ambiguous JSON objects."""
    return decode_json_bytes(read_json_bytes(path, limit=limit))


def decode_json_bytes(data):
    """Decode an already bounded snapshot with the shared strict JSON rules."""

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('Duplicate audio project field.')
            result[key] = value
        return result

    def constant(value):
        raise ValueError('Nonfinite audio project value.')

    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            constant(value)
        return number

    try:
        return json.loads(data.decode('utf-8'), object_pairs_hook=unique,
                          parse_constant=constant, parse_float=finite_float)
    except RecursionError as exc:
        raise ValueError('Audio project JSON is nested too deeply.') from exc


def _sync_directory(path):
    if os.name == 'posix':
        descriptor = os.open(path, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
        with _close_stage_resource(descriptor, label='Audio directory descriptor', close=os.close):
            os.fsync(descriptor)


def _json_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False).encode('utf-8')


def _replacement_identity(info):
    return (*file_identity(info), info.st_mode, info.st_nlink)


def _replace_json_windows(source, destination, source_identity, directory_identity, unchanged):
    """Use one native rename, retaining the source and destination-directory handles."""
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    rename = kernel.SetFileInformationByHandle
    rename.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    rename.restype = wintypes.BOOL
    # Traverse/read attributes; do not share directory deletion. Keep this pin
    # and its identity checks even though the Win32 request uses an absolute path.
    directory_fd = _windows_descriptor(destination.parent, 0xA0, directory=True, share=0x3)
    with _close_stage_resource(directory_fd, label='JSON publication directory descriptor', close=os.close):
        directory_info = os.fstat(directory_fd)
        if (not stat.S_ISDIR(directory_info.st_mode)
                or getattr(directory_info, 'st_file_attributes', 0) & 0x400
                or (directory_info.st_dev, directory_info.st_ino) != directory_identity):
            raise ValueError('JSON publication directory changed while opening.')
        # GENERIC_READ | DELETE; rename needs DELETE on the owned staging file.
        source_fd = _windows_descriptor(source, 0x80010000)
        with _close_stage_resource(source_fd, label='JSON publication source descriptor', close=os.close):
            info = os.fstat(source_fd)
            if (not stat.S_ISREG(info.st_mode)
                    or getattr(info, 'st_file_attributes', 0) & 0x400
                    or _replacement_identity(info) != source_identity):
                raise ValueError('JSON staging file changed while opening.')
            unchanged()
            encoded = str(destination).encode('utf-16-le')

            class RenameInfo(ctypes.Structure):
                _fields_ = [('Flags', ctypes.c_uint32), ('RootDirectory', ctypes.c_void_p),
                            ('FileNameLength', ctypes.c_uint32),
                            ('FileName', ctypes.c_uint16 * (len(encoded) // 2 + 1))]

            request = RenameInfo()
            request.Flags = 0x3  # REPLACE_IF_EXISTS | POSIX_SEMANTICS
            # SetFileInformationByHandle's Win32 wrapper needs the absolute-name
            # form. A non-null relative RootDirectory is accepted by the native
            # NT API, but can be rejected here with ERROR_INVALID_PARAMETER.
            request.RootDirectory = None
            request.FileNameLength = len(encoded)
            ctypes.memmove(ctypes.addressof(request) + RenameInfo.FileName.offset,
                           encoded, len(encoded))
            # FileRenameInfoEx=22 is required: MoveFileExW (os.replace) rejects
            # open destinations even when their readers share deletion.
            # Microsoft contract: https://learn.microsoft.com/windows-hardware/
            # drivers/ddi/ntifs/ns-ntifs-_file_rename_information
            if not rename(msvcrt.get_osfhandle(source_fd), 22,
                          ctypes.byref(request), ctypes.sizeof(request)):
                error = ctypes.get_last_error()
                if error not in (1, 50, 87, 120):
                    raise ctypes.WinError(error)
                # Older filesystems may not support this information class.
                # Retry only the ordinary atomic primitive after proving that
                # neither file nor its directory changed; never unlink first.
                unchanged()
                try:
                    os.replace(source, destination)
                except OSError as exc:
                    exc.add_note(f'Native JSON rename was unavailable (WinError {error}); '
                                 'the unchanged atomic fallback also failed.')
                    raise


def _json_target_identity(path):
    try:
        info = regular_file(path)
    except FileNotFoundError:
        return None
    if info.st_nlink != 1:
        raise ValueError('JSON destination cannot have hard-link aliases.')
    return _replacement_identity(info)


def replace_json_file(source, destination, *, expected_stage_identity=None,
                      expected_parent_identity=None, expected_target_identity=...,
                      guard=None):
    """Atomically publish a flushed JSON staging file in the same local directory.

    Callers retain their existing state writer lock and fsync the staged bytes.
    This function does not grant overwrite authority or remove a destination
    before publication. Read-only, linked and replaced inputs remain errors.
    """
    if guard is not None:
        if not callable(guard):
            raise ValueError('A JSON publication guard must be callable.')
        guard()
    source, destination = Path(source).absolute(), Path(destination).absolute()
    parent = checked_directory(destination.parent)
    if source == destination or source.parent != parent or destination.parent != parent:
        raise ValueError('JSON staging and destination must share one local directory.')
    source_info = regular_file(source)
    if source_info.st_nlink != 1:
        raise ValueError('JSON staging file cannot have hard-link aliases.')
    source_identity = _replacement_identity(source_info)
    parent_info = parent.lstat()
    directory_identity = (parent_info.st_dev, parent_info.st_ino)
    if expected_stage_identity is not None and source_identity != expected_stage_identity:
        raise ValueError('JSON publication stage changed before replacement.')
    if expected_parent_identity is not None and directory_identity != expected_parent_identity:
        raise ValueError('JSON publication parent changed before replacement.')

    before_target = _json_target_identity(destination)
    # Ellipsis leaves target selection to this publisher; None binds absence.
    if expected_target_identity is not ... and before_target != expected_target_identity:
        raise ValueError('JSON publication target changed before replacement.')

    def unchanged():
        checked_directory(parent)
        info = parent.lstat()
        if ((info.st_dev, info.st_ino) != directory_identity
                or _replacement_identity(regular_file(source)) != source_identity
                or _json_target_identity(destination) != before_target):
            raise ValueError('JSON publication paths changed before replacement.')
        if guard is not None:
            guard()

    unchanged()
    if os.name == 'nt':
        _replace_json_windows(source, destination, source_identity, directory_identity, unchanged)
    else:
        os.replace(source, destination)
    published = regular_file(destination)
    # Rename may update ctime; content size/mtime and the retained inode cannot
    # change. An unconfirmed publication is never returned as a successful save.
    if ((published.st_dev, published.st_ino, published.st_size, published.st_mtime_ns)
            != source_identity[:4] or published.st_nlink != 1):
        raise ValueError('JSON publication identity changed during replacement.')


def _admit_json_stage(stage, owner, encoded):
    """Bind a closed stage to its writer and verify the exact encoded bytes."""
    info = regular_file(stage)
    if (info.st_dev, info.st_ino) != owner or info.st_size != len(encoded):
        raise ValueError('JSON publication stage changed after writing.')
    with verified_reader(stage, expected_identity=file_identity(info)) as stream:
        for offset in range(0, len(encoded), 1024 * 1024):
            block = encoded[offset:offset + 1024 * 1024]
            if stream.read(len(block)) != block:
                raise ValueError('JSON publication bytes changed after writing.')
        if stream.read(1):
            raise ValueError('JSON publication bytes changed after writing.')
    return _replacement_identity(info)


@contextmanager
def _close_stage_resource(resource, *, label, close=None, close_errors=(OSError,), cleanup_failure_check=None):
    """Close exactly once, preserving primary errors and checking late Stop."""
    primary = None
    try:
        yield resource
    except BaseException as error:
        primary = error
        raise
    finally:
        cleanup = None
        try:
            if close is None:
                resource.close()
            else:
                close(resource)
        except close_errors as failure:
            cleanup = failure

        detail = (f'errno={cleanup.errno}' if isinstance(cleanup, OSError)
                  else type(cleanup).__name__) if cleanup is not None else None
        note = None if cleanup is None else f'{label} close also failed ({detail}).'

        # Stop can arrive while close() runs. Check after both successful and
        # failed close even when an ordinary operation error is already active.
        # An existing process-control or cancellation primary remains authoritative.
        if cleanup_failure_check is not None and (
                primary is None or not isinstance(
                    primary, (KeyboardInterrupt, SystemExit, GeneratorExit, InterruptedError))):
            try:
                cleanup_failure_check()
            except BaseException as cancellation:
                if note is not None and cancellation is not cleanup:
                    cancellation.add_note(note)
                if primary is not None and cancellation is not primary:
                    cancellation.add_note(
                        f'{label} operation also failed ({type(primary).__name__}).'
                    )
                raise

        if cleanup is not None:
            if primary is None:
                raise cleanup
            if cleanup is not primary:
                primary.add_note(note)


def atomic_json(path, value, *, guard=None, limit=None, create_only=False):
    """Publish JSON; create_only never replaces a previously published record.

    An optional guard raises on revoked pre-commit authority.
    """
    if limit is not None and (type(limit) is not int or limit < 1):
        raise ValueError('Invalid checkpoint size limit.')
    if guard is not None:
        if not callable(guard):
            raise ValueError('A JSON publication guard must be callable.')
        guard()
    path = Path(path)
    parent = checked_directory(path.parent)
    # Staging uses the checked canonical directory. Windows can expand an
    # existing 8.3 parent alias without changing that directory's identity.
    path = parent / path.name
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError('Unsafe checkpoint path.')
    target_identity = _json_target_identity(path)
    if create_only and target_identity is not None:
        raise FileExistsError(f'Checkpoint already exists: {path.name}')
    encoded = _json_bytes(value)
    if limit is not None and len(encoded) > limit:
        raise ValueError('Audio project manifest is too large.')
    if guard is not None:
        guard()
    parent_info = parent.lstat()
    parent_identity = (parent_info.st_dev, parent_info.st_ino)
    descriptor, name = tempfile.mkstemp(prefix='.checkpoint-', dir=parent)
    stage = Path(name)
    owner = None
    primary = None
    try:
        # Keep descriptor ownership outside fdopen, including when wrapping fails.
        with _close_stage_resource(descriptor, label='Staging descriptor', close=os.close):
            info = os.fstat(descriptor)
            owner = (info.st_dev, info.st_ino)
            with _close_stage_resource(os.fdopen(descriptor, 'wb', closefd=False),
                    label='Staging stream') as stream:
                if guard is not None:
                    guard()
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
        if guard is not None:
            guard()
        admitted = _admit_json_stage(stage, owner, encoded)
        checks = dict(expected_stage_identity=admitted,
                      expected_parent_identity=parent_identity,
                      expected_target_identity=target_identity)
        if guard is not None:
            checks['guard'] = guard
        if create_only:
            # Immutable receipts must not inherit mutable checkpoint overwrite
            # authority, including when a competitor appears after staging.
            def admit_guard():
                if guard is not None:
                    guard()
                return False

            publish_noreplace(stage, path, cancelled=admit_guard,
                              expected_stage_identity=admitted,
                              expected_parent_identity=parent_identity)
            # Rename can legitimately change ctime, but not the encoded
            # receipt, its ownership or the admitted parent directory.
            # Directory sync may return after an external same-size edit.
            published = regular_file(path)
            if (file_identity(published)[:4] != admitted[:4]
                    or published.st_nlink != 1):
                raise ValueError('JSON publication identity changed during creation.')
            confirmed = _admit_json_stage(path, owner, encoded)
            final_parent = checked_directory(path.parent).lstat()
            if (confirmed != _replacement_identity(published)
                    or _replacement_identity(regular_file(path)) != confirmed
                    or (final_parent.st_dev, final_parent.st_ino) != parent_identity):
                raise ValueError('JSON publication identity changed during creation.')
        else:
            replace_json_file(name, path, **checks)
            _sync_directory(parent)
    except BaseException as error:
        primary = error
        raise
    finally:
        _finish_owned_stage(stage, owner, parent_identity, primary)


def publish_noreplace(source, destination, *, cancelled=lambda: False,
                      expected_stage_identity=None, expected_parent_identity=None):
    """Move a complete local stage atomically without replacing any destination.

    Windows rename refuses distinct existing targets, but same-file aliases
    need explicit admission. Linux needs RENAME_NOREPLACE, including for empty
    destination directories. A directory-sync error can occur after the move.
    """
    if not callable(cancelled):
        raise ValueError('An audio publication cancellation callback is required.')
    check_cancelled(cancelled)
    source, destination = Path(source), Path(destination)

    def require_absent_destination():
        try:
            destination.lstat()
        except FileNotFoundError:
            return
        raise FileExistsError(f'Audio output already exists: {destination}')

    def parent_identity(path):
        info = checked_directory(path).lstat()
        return info.st_dev, info.st_ino

    source_parent = parent_identity(source.parent)
    destination_parent = parent_identity(destination.parent)
    if expected_parent_identity is not None and destination_parent != expected_parent_identity:
        raise ValueError('Publication parent changed before admission.')
    require_absent_destination()
    directory = source.is_dir()

    def stage_identity():
        info = checked_directory(source).lstat() if directory else regular_file(source)
        return _replacement_identity(info)

    admitted = stage_identity()
    if expected_stage_identity is not None and admitted != expected_stage_identity:
        raise ValueError('Publication stage changed before admission.')
    if directory:
        _sync_directory(source)
    else:
        # Windows CRT rejects fsync on read-only file descriptors. Stages are
        # writable; immutable/read-only inputs use publish_new's private copy.
        with _close_stage_resource(source.open('r+b'), label='Publication stage flush') as stream:
            if _replacement_identity(os.fstat(stream.fileno())) != admitted:
                raise ValueError('Publication stage changed while opening.')
            os.fsync(stream.fileno())
            if _replacement_identity(os.fstat(stream.fileno())) != admitted:
                raise ValueError('Publication stage changed during flush.')
    # Stop can run a callback after the flush. Re-admit the selected stage and
    # both parent directories afterwards, before exposing anything at the target.
    check_cancelled(cancelled)
    if (parent_identity(source.parent) != source_parent
            or parent_identity(destination.parent) != destination_parent):
        raise ValueError('Publication paths changed before commit.')
    require_absent_destination()
    if stage_identity() != admitted:
        raise ValueError('Publication paths changed before commit.')
    if os.name == 'nt':
        os.rename(source, destination)
        # Native same-file success can be a no-op. It cannot grant ownership
        # of an existing destination or permission to remove either name.
        try:
            remaining = source.lstat()
        except FileNotFoundError:
            pass
        else:
            if (remaining.st_dev, remaining.st_ino) == admitted[:2]:
                raise FileExistsError(f'Audio publication did not move its stage: {destination}')
    elif sys.platform.startswith('linux'):
        library = ctypes.CDLL(None, use_errno=True)
        rename = getattr(library, 'renameat2', None)
        if rename is None:
            raise RuntimeError('This runtime does not support atomic no-replace publication.')
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        if rename(-100, os.fsencode(source), -100, os.fsencode(destination), 1):
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error), str(destination))
    else:
        raise RuntimeError('Atomic audio publication currently supports Windows and Linux.')
    _sync_directory(destination.parent)
    if source.parent != destination.parent:
        _sync_directory(source.parent)


def _discard_owned_stage(stage, owner, parent_identity):
    """Never unlink a replacement stage or a path in a substituted directory."""
    if owner is None:
        return
    try:
        parent = checked_directory(stage.parent).lstat()
        if (parent.st_dev, parent.st_ino) != parent_identity:
            return
        info = regular_file(stage)
    except (FileNotFoundError, ValueError):
        return
    if (info.st_dev, info.st_ino) == owner and info.st_nlink == 1:
        stage.unlink(missing_ok=True)


def _finish_owned_stage(stage, owner, parent_identity, primary):
    """Keep the operation error primary if owned-stage cleanup also fails."""
    try:
        _discard_owned_stage(stage, owner, parent_identity)
    except OSError as cleanup:
        if primary is None:
            raise
        primary.add_note(f'Staging cleanup also failed (errno={cleanup.errno}); an owned temporary file may remain.')


def publish_new(source, destination, *, cancelled=lambda: False, expected_identity=None):
    """Publish an independent, durable copy without altering a source or output.

    Copy in bounded blocks to a private writable stage. Exporting a cache chunk
    must not leave a shared inode that an editor can modify through the export.
    Return the staging object's owner and parent identity for an optional
    later ownership-checked rollback. A failed publication returns no receipt.
    """
    check_cancelled(cancelled)
    source, destination = Path(source), Path(destination)
    parent = checked_directory(destination.parent)
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(f'Audio output already exists: {destination.name}')
    parent_info = parent.lstat()
    parent_identity = (parent_info.st_dev, parent_info.st_ino)
    check_cancelled(cancelled)
    current_parent = checked_directory(parent).lstat()
    if (current_parent.st_dev, current_parent.st_ino) != parent_identity:
        raise ValueError('Publication parent changed before staging.')
    descriptor, name = tempfile.mkstemp(prefix='.publish-', dir=parent)
    stage = Path(name)
    owner = None
    copied_digest = hashlib.sha256()
    primary = None
    try:
        # Keep descriptor ownership outside fdopen, including when wrapping fails.
        with _close_stage_resource(descriptor, label='Staging descriptor', close=os.close):
            info = os.fstat(descriptor)
            owner = (info.st_dev, info.st_ino)
            with _close_stage_resource(os.fdopen(descriptor, 'wb', closefd=False),
                    label='Staging stream') as target:
                check_cancelled(cancelled)
                with verified_reader(source, expected_identity=expected_identity) as stream:
                    expected_size = remaining = os.fstat(stream.fileno()).st_size
                    while remaining:
                        check_cancelled(cancelled)
                        block = stream.read(min(1024 * 1024, remaining))
                        if not block:
                            raise RuntimeError('An audio input was truncated during publication.')
                        target.write(block)
                        copied_digest.update(block)
                        remaining -= len(block)
                target.flush()
                os.fsync(target.fileno())
                if os.fstat(target.fileno()).st_size != expected_size:
                    raise ValueError('Publication copy size changed during flush.')
        # Windows can defer the last-write timestamp until close. Bind the
        # closed path to our open descriptor before recording its full identity.
        info = regular_file(stage)
        if (info.st_dev, info.st_ino) != owner or info.st_size != expected_size:
            raise ValueError('Publication copy changed before admission.')
        admitted = _replacement_identity(info)
        def validate_stage():
            current_parent = checked_directory(parent).lstat()
            if (current_parent.st_dev, current_parent.st_ino) != parent_identity:
                raise ValueError('Publication parent changed before digest verification.')
            if _replacement_identity(regular_file(stage)) != admitted:
                raise ValueError('Publication stage changed before digest verification.')

        check_cancelled(cancelled)
        validate_stage()
        try:
            actual_digest = sha256_file(stage, cancelled=cancelled, expected_identity=file_identity(info))
        except RenderCancelled:
            raise
        except RuntimeError:
            # Preserve the publisher's path-conflict contract when a Stop
            # callback changed the stage during the protected digest read.
            validate_stage()
            raise
        if actual_digest != copied_digest.hexdigest():
            raise ValueError('Publication copy digest changed during verification.')
        publish_noreplace(stage, destination, cancelled=cancelled,
                          expected_stage_identity=admitted,
                          expected_parent_identity=parent_identity)
    except BaseException as error:
        primary = error
        raise
    finally:
        _finish_owned_stage(stage, owner, parent_identity, primary)
    return owner, parent_identity


def storage_bytes(root, *, cancelled=lambda: False):
    """Count actual project storage, including quarantine and unfinished stages.

    Links are counted themselves, never followed outside the selected root.
    Counting each hardlink is conservative for projects from older versions.
    Bind queued directories to their identities and re-admit them after Stop
    callbacks before opening or inspecting entries. This is not a filesystem
    snapshot: ordinary concurrent creation/removal of files is still possible.
    """
    def stamp(info):
        if not info.st_ino:
            raise ValueError('Audio storage directory identity is unavailable.')
        return info.st_dev, info.st_ino

    def admit(directory, expected=None, *, parents=None):
        before = directory.lstat()
        try:
            if parents is None:
                checked_directory(directory)
            else:
                # The absolute POSIX path has already passed checked_directory.
                # Recheck every ancestor after callbacks without repeated path
                # parsing, resolve() or follow-symlink stat calls. Windows and
                # relative paths retain the full admission route.
                for parent in parents:
                    info = parent.lstat()
                    if (not stat.S_ISDIR(info.st_mode)
                            or getattr(info, 'st_file_attributes', 0) & 0x400):
                        raise ValueError('Audio storage directory changed during accounting.')
        except ValueError:
            # Retain tolerance for a private stage that disappears during
            # admission, not for an existing link or substituted directory.
            directory.lstat()
            raise
        current = directory.lstat()
        if (not stat.S_ISDIR(current.st_mode)
                or getattr(current, 'st_file_attributes', 0) & 0x400
                or stamp(before) != stamp(current)
                or (expected is not None and stamp(current) != expected)):
            raise ValueError('Audio storage directory changed during accounting.')
        return stamp(current)

    root = Path(root)
    pending, total = [(root, None)], 0
    root_identity = None
    root_parents = None
    while pending:
        check_cancelled(cancelled)
        directory, expected = pending.pop()
        try:
            identity = admit(directory, expected)
            parents = (tuple(reversed(directory.parents))
                       if os.name == 'posix' and directory.is_absolute() else None)
            if directory == root:
                root_identity, root_parents = identity, parents
            check_cancelled(cancelled)
            admit(directory, identity, parents=parents)
            entries = os.scandir(directory)
        except FileNotFoundError:
            continue  # A subprocess may have just removed its private stage.
        with _close_stage_resource(entries, label='Audio storage inventory') as entries:
            for entry in entries:
                check_cancelled(cancelled)
                try:
                    admit(directory, identity, parents=parents)
                except FileNotFoundError:
                    break  # A disappearing stage contributes no further entries.
                try:
                    info = entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue
                if stat.S_ISDIR(info.st_mode) and not getattr(info, 'st_file_attributes', 0) & 0x400:
                    child = Path(entry.path)
                    # On Windows DirEntry.stat() may report zero for st_dev
                    # and st_ino. Bind the queued directory using a real path
                    # lstat via admit(), not the incomplete enumeration stat.
                    try:
                        child_identity = stamp(info) if info.st_ino else admit(child)
                    except FileNotFoundError:
                        continue
                    pending.append((child, child_identity))
                else:
                    total += info.st_size
        try:
            admit(directory, identity, parents=parents)
        except FileNotFoundError:
            pass
    check_cancelled(cancelled)
    if root_identity is not None:
        try:
            admit(root, root_identity, parents=root_parents)
        except FileNotFoundError:
            pass
    return total


@contextmanager
def project_lock(root, *, lock_name='.render.lock'):
    """One native process lock; callers select only a checked local basename."""
    filename_component(lock_name)
    if not lock_name.startswith('.') or not lock_name.endswith('.lock') or len(lock_name) > 128:
        raise ValueError('A native project lock needs a bounded local .lock basename.')
    root = checked_directory(root, create=True)
    path = root / lock_name

    def lock_identity(info):
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not info.st_ino
                or getattr(info, 'st_file_attributes', 0) & 0x400):
            raise ValueError('Render lock must be a regular, unlinked local file.')
        return info.st_dev, info.st_ino

    root_info = root.lstat()
    root_identity = root_info.st_dev, root_info.st_ino
    if not root_info.st_ino or not stat.S_ISDIR(root_info.st_mode):
        raise ValueError('Render lock root identity is unavailable.')
    try:
        existing = lock_identity(path.lstat())
    except FileNotFoundError:
        existing = None

    def require_bound(descriptor):
        current_root = root.lstat()
        if (checked_directory(root) != root
                or (current_root.st_dev, current_root.st_ino) != root_identity):
            raise RuntimeError('Render lock root changed during acquisition.')
        identity = lock_identity(os.fstat(descriptor))
        if (lock_identity(path.lstat()) != identity
                or (existing is not None and existing != identity)):
            raise RuntimeError('Render lock changed during acquisition.')

    descriptor = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0)
                         | getattr(os, 'O_NONBLOCK', 0), 0o600)
    with _close_stage_resource(descriptor, label='Project lock descriptor', close=os.close):
        require_bound(descriptor)
        os.lseek(descriptor, 0, os.SEEK_SET)
        try:
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError('Another render is already using this project. Try again when it finishes.') from exc
        require_bound(descriptor)
        # A contending or substituted descriptor must never receive the marker.
        # Windows byte-range locks can extend beyond EOF.
        if os.fstat(descriptor).st_size == 0:
            os.write(descriptor, b'0')
        require_bound(descriptor)
        yield root


def _needs_final_cache_digest():
    """Native Windows timestamps can coincide for distinct payload bytes."""
    return os.name == 'nt'


class ChunkCache:
    def __init__(self, root, *, cancelled=lambda: False, disk_budget_bytes=32 * 1024 ** 3, budget_root=None):
        if type(disk_budget_bytes) is not int or disk_budget_bytes < 0:
            raise ValueError('Invalid audio disk budget.')
        check_cancelled(cancelled)
        self.root = checked_directory(root, create=True)
        check_cancelled(cancelled)
        self.cancelled = cancelled
        self.disk_budget_bytes = disk_budget_bytes
        self.budget_root = checked_directory(budget_root) if budget_root is not None else self.root
        self.used = self._retained_bytes()

    def _retained_bytes(self):
        """Count the full selected project, including retained corrupt payloads."""
        return storage_bytes(self.budget_root, cancelled=self.cancelled)

    @staticmethod
    def _key(key):
        if not isinstance(key, str) or len(key) != 64 or any(c not in '0123456789abcdef' for c in key):
            raise ValueError('Invalid chunk identity.')
        return key

    @staticmethod
    def _directory_binding(path):
        info = checked_directory(path).lstat()
        return info.st_dev, info.st_ino

    def _require_directory_binding(self, path, expected):
        try:
            current = self._directory_binding(path)
        except (OSError, ValueError) as exc:
            raise RuntimeError('Audio cache directory changed; retry.') from exc
        if current != expected:
            raise RuntimeError('Audio cache directory changed; retry.')

    def reserve(self, expected_bytes):
        root_binding = self._directory_binding(self.root)
        budget_binding = self._directory_binding(self.budget_root)

        def require_scope():
            self._require_directory_binding(self.root, root_binding)
            self._require_directory_binding(self.budget_root, budget_binding)

        check_cancelled(self.cancelled)
        require_scope()
        if type(expected_bytes) is not int or expected_bytes < 0:
            raise ValueError('Invalid audio disk estimate.')
        self.used = self._retained_bytes()
        check_cancelled(self.cancelled)
        require_scope()
        if self.used + expected_bytes > self.disk_budget_bytes:
            raise RuntimeError('The project disk budget would be exceeded. Increase the budget or use smaller outputs.')
        free_bytes = shutil.disk_usage(self.root).free
        check_cancelled(self.cancelled)
        require_scope()
        if free_bytes < expected_bytes + 16 * 1024 ** 2:
            raise OSError('There is not enough free space to finish this audio step.')

    def get(self, key):
        key = self._key(key)
        audio, meta = self.root / (key + '.wav'), self.root / (key + '.json')
        paths = (audio, meta, self.root / (key + '.mid'), self.root / (key + '.music.json'))
        root_binding = self._directory_binding(self.root)
        check_cancelled(self.cancelled)
        def entry_snapshot(path):
            self._require_directory_binding(self.root, root_binding)
            # lstat also binds dangling links and distinguishes a missing
            # component from an inaccessible one. Never follow a bad link.
            try:
                entry = path.lstat()
            except FileNotFoundError:
                return None
            identity = file_identity(entry)
            attributes = getattr(entry, 'st_file_attributes', 0)
            native_time = None
            # A Windows stat identity may retain its creation time and mtime
            # after an in-place write. Bind every ordinary cache member to its
            # native change time before any receipt or payload verification.
            # Invalid links/reparse points remain inert quarantine candidates.
            if os.name == 'nt' and stat.S_ISREG(entry.st_mode) and not attributes & 0x400:
                from ..native_file_metadata import stream_change_time
                with verified_reader(path, expected_identity=identity) as stream:
                    native_time = stream_change_time(stream)
            return (identity, entry.st_mode, entry.st_nlink, attributes, native_time)

        def require_empty_inventory():
            # A Stop callback can dispatch a publisher. Do not authorize a new
            # render using a stale cache miss, even for an incomplete receipt.
            if any(entry_snapshot(path) is not None for path in paths):
                raise RuntimeError('A cached audio component changed during verification; retry.')

        admitted = {path: entry_snapshot(path) for path in paths}
        if not any(value is not None for value in admitted.values()):
            check_cancelled(self.cancelled)
            require_empty_inventory()
            return None
        try:
            check_cancelled(self.cancelled)
            identities = {meta: file_identity(regular_file(meta))}
            check_cancelled(self.cancelled)
            info = read_json(meta, limit=65536)
            check_cancelled(self.cancelled)
            if (not isinstance(info, dict) or type(info.get('schema_version')) is not int
                    or info['schema_version'] != 1 or info.get('key') != key):
                raise ValueError('Invalid chunk checkpoint.')
            if any(type(info.get(field)) is not int or info[field] <= 0
                   for field in ('size', 'frames', 'sample_rate', 'channels')):
                raise ValueError('Invalid chunk checkpoint dimensions.')
            audio_identity = identities[audio] = file_identity(regular_file(audio))
            if (audio_identity[2] != info['size']
                    or sha256_file(audio, cancelled=self.cancelled, expected_identity=audio_identity) != info['sha256']):
                raise ValueError('Audio chunk checksum mismatch.')
            from .ffmpeg import wav_info
            current = wav_info(audio)
            check_cancelled(self.cancelled)
            if (current.frames, current.rate, current.channels) != (info['frames'], info['sample_rate'], info['channels']):
                raise ValueError('Audio chunk format mismatch.')
            companions = info.get('companions', [])
            if not isinstance(companions, list):
                raise ValueError('Invalid audio companion inventory.')
            seen = set()
            for companion in companions:
                if not isinstance(companion, dict):
                    raise ValueError('Invalid audio companion record.')
                name = companion['name']
                if name not in (key + '.mid', key + '.music.json') or name in seen:
                    raise ValueError('Invalid audio companion path.')
                seen.add(name)
                if type(companion.get('size')) is not int or companion['size'] < 0:
                    raise ValueError('Invalid audio companion size.')
                path = self.root / name
                identity = identities[path] = file_identity(regular_file(path))
                if (identity[2] != companion['size']
                        or sha256_file(path, cancelled=self.cancelled, expected_identity=identity) != companion['sha256']):
                    raise ValueError('Audio companion checksum mismatch.')
            if any((path.exists() or path.is_symlink()) and path.name not in seen
                   for path in paths[2:]):
                raise ValueError('Uncommitted audio companion.')
            check_cancelled(self.cancelled)
            # All components must still be the admitted snapshots. A WAV format
            # check or later companion hash can outlive an earlier byte check.
            for path, identity in identities.items():
                check_cancelled(self.cancelled)
                try:
                    current_identity = file_identity(regular_file(path))
                except (OSError, ValueError) as exc:
                    check_cancelled(self.cancelled)
                    raise RuntimeError('A cached audio component changed during verification; retry.') from exc
                check_cancelled(self.cancelled)
                if current_identity != identity:
                    raise RuntimeError('A cached audio component changed during verification; retry.')
            # The last Stop callback may have dispatched another operation.
            # Recheck the entire admitted inventory, including absent
            # companions, after every callback and before returning a hit.
            if any(entry_snapshot(path) != admitted[path] for path in paths):
                raise RuntimeError('A cached audio component changed during verification; retry.')
            if _needs_final_cache_digest():
                # Keep at most four immutable read leases for this one cache
                # key. Timestamps can coincide after a late NTFS write even
                # when the first verified reader itself was protected.
                # All caller callbacks are complete before this phase.
                try:
                    with ExitStack() as held:
                        for path, identity in identities.items():
                            held.enter_context(verified_reader(path, expected_identity=identity))
                        if _json_bytes(read_json(meta, limit=65536)) != _json_bytes(info):
                            raise RuntimeError('A cached audio component changed during verification; retry.')
                        if sha256_file(audio, expected_identity=identities[audio]) != info['sha256']:
                            raise RuntimeError('A cached audio component changed during verification; retry.')
                        for companion in companions:
                            path = self.root / companion['name']
                            if sha256_file(path, expected_identity=identities[path]) != companion['sha256']:
                                raise RuntimeError('A cached audio component changed during verification; retry.')
                        if any(entry_snapshot(path) != admitted[path] for path in paths):
                            raise RuntimeError('A cached audio component changed during verification; retry.')
                except (FileNotFoundError, ValueError, KeyError, TypeError) as exc:
                    # An initially admitted member changed or became
                    # unreadable. Never quarantine a newly observed version.
                    raise RuntimeError('A cached audio component changed during verification; retry.') from exc
            return audio, info
        except (ValueError, OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
            # Stop or an unreadable component is not proof of corruption.
            check_cancelled(self.cancelled)
            # A missing receipt/payload can identify interrupted publication.
            # Other I/O errors (sharing, permissions, device failures) must
            # preserve the original cache and let the caller retry verification.
            if isinstance(exc, OSError) and not isinstance(exc, FileNotFoundError):
                raise
            # A corrupt receipt or payload describes the inventory we
            # admitted, not a replacement published during verification.
            # Preflight the complete inventory before moving any component.
            check_cancelled(self.cancelled)
            if any(entry_snapshot(path) != admitted[path] for path in paths):
                raise RuntimeError('A cached audio component changed during verification; retry.') from exc
            quarantine = checked_directory(self.root / 'quarantine', create=True)
            if any(entry_snapshot(path) != admitted[path] for path in paths):
                raise RuntimeError('A cached audio component changed during quarantine; retry.') from exc
            for path in paths:
                if entry_snapshot(path) != admitted[path]:
                    raise RuntimeError('A cached audio component changed during quarantine; retry.') from exc
                if admitted[path] is not None:
                    # Move a bad link itself; never read or erase its target.
                    path.rename(quarantine / (path.name + '.' + uuid.uuid4().hex))
            # Corruption may change a file's size. Retaining it never releases
            # its storage allowance, either now or after the next restart.
            self.used = self._retained_bytes()
            # Accounting also probes Stop, so a newly published chunk must
            # not be hidden behind the miss for the quarantined inventory.
            require_empty_inventory()
            return None

    def seal(self, key, source, *, provenance=None, companions=()):
        root_binding = self._directory_binding(self.root)
        budget_binding = self._directory_binding(self.budget_root)

        def require_scope():
            self._require_directory_binding(self.root, root_binding)
            self._require_directory_binding(self.budget_root, budget_binding)

        def scoped_cancelled():
            stopped = self.cancelled()
            if not stopped:
                require_scope()
            return stopped

        check_cancelled(scoped_cancelled)
        key = self._key(key)
        receipt = self.root / (key + '.json')
        # Do not publish payloads against a checkpoint we did not create.
        try:
            receipt.lstat()
        except FileNotFoundError:
            pass
        else:
            raise FileExistsError(f'Checkpoint already exists: {receipt.name}')
        source = Path(source)
        from .ffmpeg import wav_info
        source_identity = file_identity(regular_file(source))
        check_cancelled(scoped_cancelled)
        info = wav_info(source)
        check_cancelled(scoped_cancelled)
        size = source_identity[2]
        prepared, seen, payload_size = [], set(), size
        for suffix in companions:
            check_cancelled(scoped_cancelled)
            if suffix not in ('.mid', '.music.json') or suffix in seen:
                raise ValueError('Unsupported or duplicate music companion.')
            seen.add(suffix)
            path = source.with_suffix(suffix)
            identity = file_identity(regular_file(path))
            prepared.append((path, key + suffix, identity))
            payload_size += identity[2]
        self.reserve(payload_size)
        require_scope()
        checksum = sha256_file(source, cancelled=scoped_cancelled, expected_identity=source_identity)
        target = self.root / (key + '.wav')
        metadata = {'schema_version': 1, 'key': key, 'sha256': checksum, 'size': size,
                    'sample_rate': info.rate, 'channels': info.channels, 'frames': info.frames,
                    'provenance': provenance or {}, 'companions': []}
        for path, name, identity in prepared:
            metadata['companions'].append({'name': name, 'size': identity[2],
                'sha256': sha256_file(path, cancelled=scoped_cancelled, expected_identity=identity)})
        check_cancelled(scoped_cancelled)
        metadata_size = len(_json_bytes(metadata))
        check_cancelled(scoped_cancelled)
        if metadata_size > 65536:
            raise ValueError('Oversized chunk checkpoint.')
        # Reserve every copied companion and exactly the checkpoint bytes before
        # exposing any new payload; quarantine never releases storage allowance.
        self.reserve(payload_size + metadata_size)
        require_scope()
        published = []
        inventory = {}
        inventory_conflict = False
        expected = {target: (size, checksum)}
        expected.update({self.root / item['name']: (item['size'], item['sha256'])
                         for item in metadata['companions']})
        possible = (target, self.root / (key + '.mid'),
                    self.root / (key + '.music.json'))

        def snapshot(path, ownership):
            from ..native_file_metadata import stream_change_time
            owner, parent_identity = ownership
            parent = checked_directory(path.parent).lstat()
            info = regular_file(path)
            if ((parent.st_dev, parent.st_ino) != parent_identity
                    or (info.st_dev, info.st_ino) != owner
                    or info.st_nlink != 1):
                raise RuntimeError('Published audio inventory changed; retry.')
            with verified_reader(path, expected_identity=file_identity(info)) as stream:
                native_time = stream_change_time(stream)
            return (_replacement_identity(info), native_time)

        def require_inventory():
            nonlocal inventory_conflict
            try:
                require_scope()
                for path, ownership in published:
                    if snapshot(path, ownership) != inventory[path]:
                        raise RuntimeError('Published audio inventory changed; retry.')
                for path in possible:
                    if path not in expected:
                        try:
                            path.lstat()
                        except FileNotFoundError:
                            continue
                        raise RuntimeError('Unexpected published audio companion; retry.')
            except (OSError, ValueError, RuntimeError):
                inventory_conflict = True
                raise

        def guard():
            check_cancelled(scoped_cancelled)
            require_inventory()

        try:
            for path, name, identity in prepared:
                check_cancelled(scoped_cancelled)
                destination = self.root / name
                ownership = publish_new(path, destination, cancelled=scoped_cancelled, expected_identity=identity)
                published.append((destination, ownership))
            check_cancelled(scoped_cancelled)
            ownership = publish_new(source, target, cancelled=scoped_cancelled, expected_identity=source_identity)
            published.append((target, ownership))
            check_cancelled(scoped_cancelled)
            # Verify the actual destinations, not only the original/staging
            # bytes. A callback or another publisher may have changed a path
            # after publish_new returned. Retain the whole conflicting set
            # for ordinary recovery rather than deleting a modified inode.
            try:
                for path, ownership in published:
                    admitted = snapshot(path, ownership)
                    wanted_size, wanted_hash = expected[path]
                    if (admitted[0][2] != wanted_size
                            or sha256_file(path, cancelled=scoped_cancelled,
                                           expected_identity=admitted[0][:5]) != wanted_hash
                            or snapshot(path, ownership) != admitted):
                        raise RuntimeError('Published audio inventory checksum changed; retry.')
                    inventory[path] = admitted
            except RenderCancelled:
                raise
            except (OSError, ValueError, RuntimeError):
                inventory_conflict = True
                raise
            guard()
            atomic_json(receipt, metadata, create_only=True, guard=guard)
            # Do not report a successful seal if a native publication hook
            # changed the payload during the receipt rename itself.
            require_inventory()
        except Exception as primary:
            # A directory-sync or identity error can follow the receipt rename.
            # Never destroy the payload of a possibly published receipt. The
            # next get() verifies all bytes; this call still reports failure.
            retain = inventory_conflict
            # Stop or a payload publication failure may precede our own
            # receipt attempt but follow an independent receipt publication.
            if published:
                try:
                    receipt.lstat()
                except FileNotFoundError:
                    pass
                except OSError:
                    retain = True
                else:
                    retain = True
            if not retain:
                for path, ownership in published:
                    # Do not infer ownership by stat'ing the destination after
                    # publication: it may already be a replacement. Reuse the
                    # original staging owner and its admitted parent instead.
                    if ownership is None:
                        continue
                    owner, parent_identity = ownership
                    if owner is None or not owner[1] or not parent_identity[1]:
                        continue
                    # Ownership alone is not authority to delete an in-place
                    # edit. Stop can arrive before the first full admission,
                    # or just after a later snapshot. Inspect without invoking
                    # the revoked operation callback; preserve uncertainty.
                    try:
                        current = snapshot(path, ownership)
                        if path in inventory:
                            if current != inventory[path]:
                                continue
                        else:
                            wanted_size, wanted_hash = expected[path]
                            if (current[0][2] != wanted_size
                                    or sha256_file(path, expected_identity=current[0][:5]) != wanted_hash
                                    or snapshot(path, ownership) != current):
                                continue
                    except (OSError, ValueError, RuntimeError) as inspection:
                        primary.add_note('Audio chunk rollback admission failed: ' + type(inspection).__name__)
                        continue
                    try:
                        _discard_owned_stage(path, owner, parent_identity)
                    except OSError as cleanup:
                        primary.add_note(f'Audio chunk rollback also failed (errno={cleanup.errno}); an uncommitted component may remain.')
            # Attempt accounting even when the original error was Stop or
            # rollback failed. The next reserve() measures storage again.
            try:
                self.used = storage_bytes(self.budget_root)
            except Exception as accounting:
                primary.add_note('Audio chunk storage accounting also failed: ' + type(accounting).__name__)
            raise
        self.used = storage_bytes(self.budget_root)
        require_scope()
        return target, metadata
