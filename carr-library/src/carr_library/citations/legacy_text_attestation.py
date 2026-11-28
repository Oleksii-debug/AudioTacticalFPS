"""Exact original-byte attestation for released large strict TXT quotations."""
from ..ingest.historical_text import CONFIG, prove_segment
from ..ingest.streamed_text import check_cancelled
from .anchors import Identity, Locator


def historical_text_attestor(db, workspace, resolve_original, *, cancelled=lambda: False):
    """Use current authorized retained paths; historical config grants no scope."""
    if not isinstance(workspace, str) or not workspace.strip() or not callable(resolve_original):
        raise ValueError('A workspace and authorized original resolver are required.')

    def attest(identity, locator, raw_sha256):
        check_cancelled(cancelled)
        if (not db.in_transaction or db.execute('PRAGMA read_uncommitted').fetchone()[0]
                or not isinstance(identity, Identity) or identity.workspace != workspace
                or not isinstance(locator, Locator) or locator.kind != 'logical_segment'):
            return False
        row = db.execute(
            'SELECT r.config,a.mime,a.size,(SELECT count(*) FROM page p WHERE p.revision=r.id) '
            'FROM revision r JOIN sealed s ON s.revision=r.id '
            'JOIN catalog_asset a ON a.digest=r.asset '
            'WHERE r.workspace=? AND r.edition=? AND r.asset=? AND r.id=?',
            (workspace, identity.edition_id, identity.asset_sha256, identity.revision)).fetchone()
        if row is None or row[0] != CONFIG or row[1] != 'text/plain':
            return False
        try:
            path = resolve_original(identity)
            return prove_segment(path, expected_digest=identity.asset_sha256,
                expected_size=row[2], expected_count=row[3], ordinal=locator.index,
                raw_sha256=raw_sha256, cancelled=cancelled)
        except InterruptedError:
            raise
        except (OSError, LookupError, ValueError, RuntimeError):
            return False

    return attest
