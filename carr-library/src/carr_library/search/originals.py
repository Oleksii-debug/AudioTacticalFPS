"""Current original-source proof held only for one public search-page call.

Returned quotation handles are granted after a fresh full original hash,
current active catalog validation, all-source identity sweep and DB epoch check.
Only bounded immutable TXT bytes may be reused inside this one operation.
"""
from dataclasses import dataclass
from pathlib import Path

from ..backup_files import local_path, regular
from ..citations.anchors import Identity

MAX_IDENTITIES = 101
MAX_CAPTURE_BYTES = 64 * 1024**2


def _stamp(path):
    path = local_path(path, exists=True)
    value = regular(path)
    parent = regular(path.parent, directory=True)
    return ((value.st_dev, value.st_ino, value.st_mode, value.st_nlink, value.st_size,
             value.st_mtime_ns, value.st_ctime_ns, getattr(value, 'st_file_attributes', 0)),
            (parent.st_dev, parent.st_ino, parent.st_mode,
             getattr(parent, 'st_file_attributes', 0)))


@dataclass
class _Original:
    identity: Identity
    path: Path
    mime: str
    size: int
    stamp: tuple
    data: bytes | None = None


class PageOriginals:
    """No cross-call cache, native process, descriptor or source authority."""
    def __init__(self, app, workspace, resources):
        self.app, self.workspace = app, workspace
        self.binding = self._binding(app)
        self.limit = min(resources.memory_bytes // 8, MAX_CAPTURE_BYTES)
        self.bytes = 0
        self.closed = False
        self.originals = {}
        self.paths = {}

    @staticmethod
    def _binding(app):
        return app.root, app.database, app.assets_dir, app.assets.root, id(app.assets)

    def _check(self, cancelled):
        if cancelled():
            raise InterruptedError('Source verification cancelled.')
        if self.closed or self._binding(self.app) != self.binding:
            raise ValueError('The source-page owner changed.')

    def register(self, db, identity, *, cancelled, checked_assets=None):
        self._check(cancelled)
        if type(identity) is not Identity or identity.workspace != self.workspace:
            raise ValueError('The source is outside the current search page.')
        checked = self.paths if checked_assets is None else checked_assets
        path, mime, size = self.app._retained_source(
            db, self.workspace, identity, checked_assets=checked, cancelled=cancelled)
        path = Path(path)
        stamp = _stamp(path)
        found = self.originals.get(identity)
        if found is None:
            if len(self.originals) >= MAX_IDENTITIES:
                raise ValueError('The source-page identity allowance was exceeded.')
            found = _Original(identity, path, mime, size, stamp)
            self.originals[identity] = found
        elif (found.path, found.mime, found.size, found.stamp) != (path, mime, size, stamp):
            raise ValueError('An original changed during this search page.')
        self.paths[(identity.asset_sha256, mime, size)] = path
        self._check(cancelled)
        return found

    def resolve_bytes(self, db, identity, *, cancelled):
        found = self.register(db, identity, cancelled=cancelled)
        if found.data is not None:
            return found.data
        value = self.app._asset_bytes(db, self.workspace, identity, cancelled=cancelled)
        if _stamp(found.path) != found.stamp:
            raise ValueError('An original changed during source capture.')
        if found.mime == 'text/plain' and len(value) <= self.limit - self.bytes:
            found.data = value
            self.bytes += len(value)
        self._check(cancelled)
        return value

    def resolve_path(self, db, identity, *, cancelled):
        # The existing streamed/PDF attestor still owns its complete source read.
        return self.register(db, identity, cancelled=cancelled).path

    def validate(self, owner, epoch, budget):
        self._check(budget.stopped)
        with self.app.read(self.workspace, budget=budget) as db:
            for found in self.originals.values():
                self._check(budget.stopped)
                identity = found.identity
                if db.execute(
                        'SELECT 1 FROM active a JOIN revision r ON r.id=a.revision '
                        'AND r.workspace=a.workspace AND r.edition=a.edition '
                        'JOIN sealed s ON s.revision=r.id '
                        'WHERE a.workspace=? AND a.edition=? AND a.revision=? AND r.asset=? '
                        'AND EXISTS(SELECT 1 FROM page p WHERE p.revision=r.id) LIMIT 1',
                        (self.workspace, identity.edition_id, identity.revision,
                         identity.asset_sha256)).fetchone() is None:
                    raise ValueError('A returned source is no longer the current sealed revision.')
                if _stamp(found.path) != found.stamp:
                    raise ValueError('An original changed before source-page publication.')
                path, mime, size = self.app._retained_source(
                    db, self.workspace, identity, cancelled=budget.stopped)
                if ((Path(path), mime, size) != (found.path, found.mime, found.size)
                        or _stamp(found.path) != found.stamp):
                    raise ValueError('An original changed during final verification.')
        # A later source hash can overlap a mutation of an earlier verified one.
        for found in self.originals.values():
            self._check(budget.stopped)
            if _stamp(found.path) != found.stamp:
                raise ValueError('An original changed during the final source sweep.')
        self._check(budget.stopped)
        owner.check(self.app, epoch)

    def close(self):
        self.closed = True
        self.originals.clear()
        self.paths.clear()
        self.bytes = 0
