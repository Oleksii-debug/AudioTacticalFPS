"""Qualification file admission; not an OS sandbox or parent-directory seal."""
import os
import stat


def ordinary(info):
    return (stat.S_ISREG(info.st_mode)
            and not (getattr(info, 'st_file_attributes', 0) & 0x400))


def _opener(path, flags):
    # A FIFO substituted after lstat must not block opening indefinitely.
    return os.open(path, flags | getattr(os, 'O_NONBLOCK', 0)
                   | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0))


def open_observation(path):
    """Open for immediate descriptor identity validation by the caller."""
    return open(path, 'rb', opener=_opener)
