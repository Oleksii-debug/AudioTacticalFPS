"""Bind the renderer's verified receipt to the assistant's durable receipt."""
import re

from .models import local_path
from ..audio.jobs import file_identity, regular_file


def bind_render_receipts(result, expected, scope, cancelled, collect):
    """Verify one inventory without silently rebasing it to changed output bytes.

    Capture identities before collection and recheck after it. This narrows the
    handoff window; it does not claim an atomic snapshot of multiple files.
    """
    def check():
        if cancelled():
            raise InterruptedError('Assistant renderer receipt verification stopped.')

    check()
    paths = result.get('artifacts')
    if (type(expected) is not list or not expected or len(expected) > scope.max_files
            or not isinstance(paths, (tuple, list)) or len(paths) != len(expected)):
        raise ValueError('The renderer receipt inventory is invalid.')
    if scope.output_root is None:
        raise PermissionError('Choose the approved renderer output directory.')
    root = local_path(scope.output_root)
    snapshots, seen = [], set()
    total = 0
    for value, row in zip(paths, expected):
        check()
        if (type(value) is not str or type(row) is not dict
                or set(row) != {'path', 'size', 'sha256'}
                or row['path'] != value or type(row['size']) is not int or row['size'] < 0
                or type(row['sha256']) is not str or re.fullmatch('[0-9a-f]{64}', row['sha256']) is None):
            raise ValueError('The renderer receipt inventory is invalid.')
        path = local_path(value)
        if not path.is_relative_to(root):
            raise PermissionError('A renderer receipt is outside the approved output directory.')
        if path in seen:
            raise ValueError('The renderer receipt repeats an artifact path.')
        seen.add(path)
        info = regular_file(path)
        if info.st_size != row['size']:
            raise PermissionError('An audio artifact changed after renderer verification.')
        total += info.st_size
        if total > scope.max_bytes:
            raise ValueError('Rendered artifacts exceed the approved byte budget.')
        snapshots.append((path, file_identity(info)))
    actual = collect(result, scope, cancelled)
    if actual != expected:
        raise PermissionError('An audio artifact changed after renderer verification.')
    for path, identity in snapshots:
        check()
        if file_identity(regular_file(path)) != identity:
            raise PermissionError('An audio artifact changed during assistant receipt verification.')
    check()
    # The cancellation callback is external code: it can invalidate an earlier
    # snapshot, even when it returns False. Finish with a metadata-only pass
    # that does not invoke it again. This remains a non-atomic boundary check.
    for path, identity in snapshots:
        if file_identity(regular_file(path)) != identity:
            raise PermissionError('An audio artifact changed during assistant receipt verification.')
    return actual
