"""One capture's held strict-TXT original and bounded segment-hash index.

The owner never survives its context or replaces fresh page/catalog authority.
Ordinary reading and other extraction adapters retain their existing path.
"""
from contextlib import ExitStack, contextmanager
import os

from ..audio.jobs import file_identity, regular_file, verified_reader
from ..citations.anchors import Identity, Locator, digest
from ..citations.text_attestation import CONFIG, MAX_BYTES, MAX_SEGMENTS, _source_segments
from ..native_file_metadata import stream_change_time


class _CaptureOriginal:
    def __init__(self, library, workspace, cancelled, stack):
        self.library, self.workspace = library, workspace
        self.cancelled, self.stack = cancelled, stack
        self.active = True
        self.path = self.stream = self.identity = self.native = None
        self.asset = self.mime = self.size = None
        self.segments = None

    def _unchanged(self):
        if not self.active:
            raise ValueError('The reading-source capture has ended.')
        if self.stream is None:
            return
        # A cached catalog path alone cannot detect an alternate retained name,
        # hard links, timestamp-restored writes, or replacement of its inode.
        paths = [path for path in self.library.assets._paths(self.asset)
                 if os.path.lexists(path)]
        current = regular_file(self.path)
        opened = os.fstat(self.stream.fileno())
        if (paths != [self.path] or self.library.assets.root != self.path.parent
                or current.st_nlink != 1 or opened.st_nlink != 1
                or file_identity(current) != self.identity
                or file_identity(opened) != self.identity
                or stream_change_time(self.stream) != self.native):
            raise ValueError('The retained reading original changed during capture.')

    def check(self, cancelled=None):
        # A callback may run user events and change a source. Verify after it,
        # before consuming a cached result; a stopped callback starts no I/O.
        callback = self.cancelled if cancelled is None else cancelled
        if callback():
            raise InterruptedError('Reading-source capture cancelled.')
        self._unchanged()

    def stopped(self):
        self.check()
        return False

    def bind(self, library, workspace, cancelled):
        if not self.active or library is not self.library or workspace != self.workspace:
            raise ValueError('A capture owner belongs only to its selected library.')

        def stopped():
            self.check(cancelled)
            return False

        return stopped

    def retained_source(self, db, identity, *, cancelled):
        self.check(cancelled)
        cache = (None if self.stream is None else
                 {(self.asset, self.mime, self.size): self.path})
        # This existing entry point still checks workspace, edition, catalog
        # MIME/size and profile in this page's fresh authorized transaction.
        path, mime, size = self.library._retained_source(
            db, self.workspace, identity, checked_assets=cache, cancelled=cancelled)
        self.check(cancelled)
        if self.stream is not None:
            if (identity.asset_sha256, path, mime, size) != (self.asset, self.path, self.mime, self.size):
                raise ValueError('The retained reading original changed during capture.')
            return path, mime, size
        row = db.execute('SELECT r.config FROM revision r JOIN sealed s ON s.revision=r.id '
            'WHERE r.workspace=? AND r.edition=? AND r.id=? AND r.asset=?',
            (self.workspace, identity.edition_id, identity.revision, identity.asset_sha256)).fetchone()
        self.check(cancelled)
        if mime != 'text/plain' or row is None or row[0] != CONFIG:
            return path, mime, size
        if not 0 < size <= MAX_BYTES:
            raise ValueError('The strict reading original exceeds its byte budget.')
        before = regular_file(path)
        if before.st_nlink != 1 or before.st_size != size:
            raise ValueError('The retained reading original changed before capture.')
        self.check(cancelled)
        identity_before = file_identity(before)
        stream = self.stack.enter_context(verified_reader(path, expected_identity=identity_before))
        self.path, self.stream, self.identity = path, stream, identity_before
        self.asset, self.mime, self.size = identity.asset_sha256, mime, size
        self.native = stream_change_time(stream)
        self.check(cancelled)
        blocks, remaining = [], size
        while remaining:
            self.check(cancelled)
            block = stream.read(min(1024 * 1024, remaining))
            if not block:
                raise ValueError('The retained reading original was truncated during capture.')
            blocks.append(block)
            remaining -= len(block)
        self.check(cancelled)
        if stream.read(1):
            raise ValueError('The retained reading original grew during capture.')
        segments = _source_segments(b''.join(blocks), self.asset)
        self.check(cancelled)
        if segments is None or not 1 <= len(segments) <= MAX_SEGMENTS:
            raise ValueError('The retained strict-text original failed independent verification.')
        hashes = []
        for segment in segments:
            self.check(cancelled)
            hashes.append(digest(segment))
        self.segments = tuple(hashes)
        self.check(cancelled)
        return path, mime, size

    def attest(self, db, identity, locator, raw_sha256, *, cancelled):
        """Reuse only original-derived hashes; recheck current DB authority."""
        self.check(cancelled)
        if self.stream is None:
            return None
        if (not db.in_transaction or db.execute('PRAGMA read_uncommitted').fetchone()[0]
                or not isinstance(identity, Identity) or identity.workspace != self.workspace
                or identity.asset_sha256 != self.asset or not isinstance(locator, Locator)
                or locator.kind != 'logical_segment' or locator.verified
                or locator.index > MAX_SEGMENTS):
            return False
        # As in the ordinary strict attestor, a count/config/identity mismatch
        # cannot become verification. Printed labels keep the ordinary guard's
        # no-approval behavior, even when the underlying TXT bytes are valid.
        row = db.execute('SELECT r.config,(SELECT count(*) FROM page p WHERE p.revision=r.id) '
            'FROM revision r JOIN sealed s ON s.revision=r.id '
            'WHERE r.workspace=? AND r.edition=? AND r.asset=? AND r.id=?',
            (self.workspace, identity.edition_id, self.asset, identity.revision)).fetchone()
        self.check(cancelled)
        return (row is not None and row[0] == CONFIG and row[1] == len(self.segments)
                and 1 <= locator.index <= len(self.segments)
                and self.segments[locator.index - 1] == raw_sha256)


@contextmanager
def capture_original(library, workspace, *, cancelled):
    """Keep verification local to one capture or one final revalidation."""
    with ExitStack() as stack:
        owner = _CaptureOriginal(library, workspace, cancelled, stack)
        try:
            owner.check()
            yield owner
            owner.check()
        finally:
            owner.active = False
            # The stack owns the stream through its normal freshness check and
            # cleanup, including cancellation or any failed page/attestation.
    # Closing the verified reader can spend the last part of the shared
    # allowance or deliver Stop/revocation. Settle only a successful close;
    # do not replace an earlier operation or cleanup error.
    if cancelled():
        raise InterruptedError('Reading-source capture cancelled.')
