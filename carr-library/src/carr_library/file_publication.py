"""Atomic no-replace publication shared by local artifact producers.

Callers validate their own paths and finish writing the private staging tree.
These primitives only perform the no-replace rename. Returning marks the commit
point; callers record that fact before attempting directory fsync or callbacks.
"""
import ctypes
import errno
import os
import sys


def publish_directory_no_replace(stage, destination):
    """Publish a complete tree without replacing even an empty destination.

    Fail closed where the operating system has no supported exclusive rename.
    No durability operation follows the rename here, so errors cannot hide a
    successful commit. The caller separately syncs the destination's parent.
    """
    # Normalize PathLike inputs before applying the same NUL contract on
    # Windows and POSIX; os.fspath performs no filesystem access.
    stage_path = os.fspath(stage)
    destination_path = os.fspath(destination)
    if any(
        ('\x00' in path) if isinstance(path, str) else (b'\x00' in path)
        for path in (stage_path, destination_path)
    ):
        raise ValueError('embedded null byte')
    if os.name == 'nt':
        # Windows rename is exclusive for both files and directories.
        os.rename(stage_path, destination_path)
        return
    # ctypes c_char_p would silently truncate an embedded NUL. Reject it
    # before either native rename can observe a different path.
    stage_bytes = os.fsencode(stage_path)
    destination_bytes = os.fsencode(destination_path)
    library = ctypes.CDLL(None, use_errno=True)
    if sys.platform.startswith('linux'):
        operation = getattr(library, 'renameat2', None)
        if operation is None:
            raise RuntimeError('Atomic no-replace directory publication is unavailable.')
        operation.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
                              ctypes.c_char_p, ctypes.c_uint]
        operation.restype = ctypes.c_int
        failed = operation(-100, stage_bytes, -100, destination_bytes, 1)
    elif sys.platform == 'darwin':
        operation = getattr(library, 'renamex_np', None)
        if operation is None:
            raise RuntimeError('Atomic no-replace directory publication is unavailable.')
        operation.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
        operation.restype = ctypes.c_int
        failed = operation(stage_bytes, destination_bytes, 4)
    else:
        raise RuntimeError('Atomic no-replace directory publication is unavailable on this platform.')
    if failed:
        code = ctypes.get_errno()
        if code in (errno.EEXIST, errno.ENOTEMPTY):
            raise FileExistsError('The destination already exists.')
        raise OSError(code, 'Atomic directory publication failed.')


def publish_file_no_replace(stage, destination):
    """Publish a complete staged file with the same exclusive rename primitive.

    Callers must stage on the destination filesystem and validate their paths.
    Returning is the commit point, as for directory publication.
    """
    return publish_directory_no_replace(stage, destination)
