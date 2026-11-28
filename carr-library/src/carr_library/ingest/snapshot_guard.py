"""Short native admission barrier for current request and batch owners.

Individual guards still own the complete request/batch operation. Admission
takes this barrier only until that individual guard is acquired. A complete
snapshot holds it while probing every individual guard and copying state, so
idle probes can close promptly without allowing a new cooperating owner.
"""
from contextlib import contextmanager
import os
import threading

from ..backup_files import local_path, regular
from ..operations._locks import NativeLock


def _directory_identity(info):
    return (info.st_dev, info.st_ino, info.st_mode,
            getattr(info, 'st_file_attributes', 0))


def _file_identity(info):
    return (*_directory_identity(info), info.st_nlink)


@contextmanager
def import_admission(root):
    """Yield a fresh guard; no thread, process or across-call borrowing."""
    root = local_path(root, exists=True)
    identity = _directory_identity(regular(root, directory=True))
    pid, thread = os.getpid(), threading.get_ident()
    lock = NativeLock(root / '.import-admission.lock')
    if not lock.acquire():
        raise ValueError('An import or complete snapshot is already running; retry admission.')
    try:
        leaf = _file_identity(regular(lock.path))

        def check():
            if (os.getpid() != pid or threading.get_ident() != thread
                    or not lock.held
                    or local_path(root, exists=True) != root
                    or _directory_identity(regular(root, directory=True)) != identity
                    or _file_identity(regular(lock.path)) != leaf
                    or _file_identity(os.fstat(lock.lock._context.lock_file_fd)) != leaf):
                raise ValueError('The import admission owner or local directory changed.')

        check()
        yield check
        check()
    finally:
        lock.release()
